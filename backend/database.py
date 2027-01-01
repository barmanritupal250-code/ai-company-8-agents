"""Centralized Database Layer supporting all 23 Firestore-compatible collections.

Provides:
- LocalStore: Thread-safe, atomic JSON file persistence with transaction locks for local dev/testing.
- FirestoreStore: Google Cloud Firestore adapter using Admin SDK transactions (active when configured).
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

COLLECTIONS: tuple[str, ...] = (
    "users",
    "agents",
    "agent_roles",
    "agent_permissions",
    "projects",
    "tasks",
    "approvals",
    "conversations",
    "agent_memory",
    "reports",
    "files",
    "bug_reports",
    "test_results",
    "clients",
    "leads",
    "proposals",
    "invoices",
    "payment_records",
    "notifications",
    "activity_logs",
    "api_usage",
    "budget_records",
    "system_settings",
)


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def gen_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


class BaseStore:
    backend_name: str = "base"

    def get(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    def set(self, collection: str, doc_id: str, data: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def update(self, collection: str, doc_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def delete(self, collection: str, doc_id: str) -> bool:
        raise NotImplementedError

    def list(self, collection: str, filters: dict[str, Any] | None = None, limit: int = 500) -> list[dict[str, Any]]:
        raise NotImplementedError

    def count(self, collection: str, filters: dict[str, Any] | None = None) -> int:
        return len(self.list(collection, filters=filters, limit=10000))

    def run_transaction(self, fn: Callable[[Any], Any]) -> Any:
        raise NotImplementedError

    def export_snapshot(self) -> dict[str, Any]:
        return {col: {d["id"]: d for d in self.list(col, limit=10000)} for col in COLLECTIONS}

    def collection_stats(self) -> dict[str, int]:
        return {col: self.count(col) for col in COLLECTIONS}


class _LocalTx:
    """Transaction handle executed while holding LocalStore's RLock."""

    def __init__(self, store: "LocalStore"):
        self._store = store

    def get(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        self._store._check_col(collection)
        doc = self._store._data[collection].get(doc_id)
        return copy.deepcopy(doc) if doc is not None else None

    def set(self, collection: str, doc_id: str, data: dict[str, Any]) -> dict[str, Any]:
        self._store._check_col(collection)
        record = copy.deepcopy(data)
        record["id"] = doc_id
        record.setdefault("created_at", now_iso())
        record["updated_at"] = now_iso()
        self._store._data[collection][doc_id] = record
        return copy.deepcopy(record)

    def update(self, collection: str, doc_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        self._store._check_col(collection)
        if doc_id not in self._store._data[collection]:
            raise KeyError(f"{collection}/{doc_id} not found")
        cur = self._store._data[collection][doc_id]
        cur.update(copy.deepcopy(patch))
        cur["id"] = doc_id
        cur["updated_at"] = now_iso()
        return copy.deepcopy(cur)

    def list(self, collection: str) -> list[dict[str, Any]]:
        self._store._check_col(collection)
        return copy.deepcopy(list(self._store._data[collection].values()))


class LocalStore(BaseStore):
    """Atomic, RLock-synchronized local JSON store mirroring Firestore collections."""

    backend_name = "local"

    def __init__(self, path: Path | str | None = None):
        self._lock = threading.RLock()
        self._path = Path(path) if path else None
        self._data: dict[str, dict[str, dict[str, Any]]] = {c: {} for c in COLLECTIONS}
        if self._path and self._path.exists():
            self._load()

    def _check_col(self, collection: str) -> None:
        if collection not in COLLECTIONS:
            raise ValueError(f"Unknown collection: {collection}")

    def _load(self) -> None:
        assert self._path is not None
        raw = json.loads(self._path.read_text(encoding="utf-8"))
        for col in COLLECTIONS:
            bucket = raw.get(col, {})
            if isinstance(bucket, dict):
                self._data[col] = bucket

    def _persist(self) -> None:
        if not self._path:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self._data, indent=2, sort_keys=True)
        fd, tmp = tempfile.mkstemp(dir=str(self._path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp, self._path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def get(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        with self._lock:
            self._check_col(collection)
            doc = self._data[collection].get(doc_id)
            return copy.deepcopy(doc) if doc is not None else None

    def set(self, collection: str, doc_id: str, data: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            tx = _LocalTx(self)
            res = tx.set(collection, doc_id, data)
            self._persist()
            return res

    def update(self, collection: str, doc_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            tx = _LocalTx(self)
            res = tx.update(collection, doc_id, patch)
            self._persist()
            return res

    def delete(self, collection: str, doc_id: str) -> bool:
        with self._lock:
            self._check_col(collection)
            existed = doc_id in self._data[collection]
            if existed:
                del self._data[collection][doc_id]
                self._persist()
            return existed

    def list(self, collection: str, filters: dict[str, Any] | None = None, limit: int = 500) -> list[dict[str, Any]]:
        with self._lock:
            self._check_col(collection)
            items = list(self._data[collection].values())
            if filters:
                items = [d for d in items if all(d.get(k) == v for k, v in filters.items())]
            items.sort(key=lambda d: d.get("updated_at") or d.get("created_at") or "", reverse=True)
            return copy.deepcopy(items[:limit])

    def run_transaction(self, fn: Callable[[_LocalTx], Any]) -> Any:
        with self._lock:
            snapshot = copy.deepcopy(self._data)
            try:
                tx = _LocalTx(self)
                result = fn(tx)
                self._persist()
                return result
            except Exception:
                self._data = snapshot
                raise

    @contextmanager
    def atomic(self) -> Iterator[_LocalTx]:
        with self._lock:
            snapshot = copy.deepcopy(self._data)
            try:
                yield _LocalTx(self)
                self._persist()
            except Exception:
                self._data = snapshot
                raise


class FirestoreStore(BaseStore):
    """Production Google Cloud Firestore adapter using server-side Admin credentials."""

    backend_name = "firestore"

    def __init__(self, project_id: str, database_id: str):
        try:
            from google.cloud import firestore  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "google-cloud-firestore is not installed. Run only after Owner approves cloud setup."
            ) from exc
        self._firestore = firestore
        self._client = firestore.Client(project=project_id or None, database=database_id)

    def _check_col(self, collection: str) -> None:
        if collection not in COLLECTIONS:
            raise ValueError(f"Unknown collection: {collection}")

    def get(self, collection: str, doc_id: str) -> dict[str, Any] | None:
        self._check_col(collection)
        snap = self._client.collection(collection).document(doc_id).get()
        return {"id": snap.id, **snap.to_dict()} if snap.exists else None

    def set(self, collection: str, doc_id: str, data: dict[str, Any]) -> dict[str, Any]:
        self._check_col(collection)
        rec = {**data, "id": doc_id, "updated_at": now_iso()}
        rec.setdefault("created_at", now_iso())
        self._client.collection(collection).document(doc_id).set(rec)
        return rec

    def update(self, collection: str, doc_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        self._check_col(collection)
        ref = self._client.collection(collection).document(doc_id)
        data = {**patch, "id": doc_id, "updated_at": now_iso()}
        ref.update(data)
        snap = ref.get()
        return {"id": snap.id, **snap.to_dict()}

    def delete(self, collection: str, doc_id: str) -> bool:
        self._check_col(collection)
        ref = self._client.collection(collection).document(doc_id)
        if not ref.get().exists:
            return False
        ref.delete()
        return True

    def list(self, collection: str, filters: dict[str, Any] | None = None, limit: int = 500) -> list[dict[str, Any]]:
        self._check_col(collection)
        query = self._client.collection(collection)
        if filters:
            for k, v in filters.items():
                query = query.where(k, "==", v)
        docs = [{"id": s.id, **s.to_dict()} for s in query.limit(limit).stream()]
        docs.sort(key=lambda d: d.get("updated_at") or d.get("created_at") or "", reverse=True)
        return docs

    def run_transaction(self, fn: Callable[[Any], Any]) -> Any:
        firestore = self._firestore
        client = self._client

        class _FsTx:
            def __init__(self, tx):
                self._tx = tx

            def get(self, collection: str, doc_id: str) -> dict[str, Any] | None:
                snap = client.collection(collection).document(doc_id).get(transaction=self._tx)
                return {"id": snap.id, **snap.to_dict()} if snap.exists else None

            def set(self, collection: str, doc_id: str, data: dict[str, Any]) -> dict[str, Any]:
                rec = {**data, "id": doc_id, "updated_at": now_iso()}
                rec.setdefault("created_at", now_iso())
                self._tx.set(client.collection(collection).document(doc_id), rec)
                return rec

            def update(self, collection: str, doc_id: str, patch: dict[str, Any]) -> dict[str, Any]:
                rec = {**patch, "id": doc_id, "updated_at": now_iso()}
                self._tx.update(client.collection(collection).document(doc_id), rec)
                return rec

            def list(self, collection: str) -> list[dict[str, Any]]:
                return [{"id": s.id, **s.to_dict()} for s in client.collection(collection).stream(transaction=self._tx)]

        @firestore.transactional
        def _wrapped(tx):
            return fn(_FsTx(tx))

        return _wrapped(client.transaction())


def create_store(backend: str, local_path: Path | None = None, project_id: str = "", database_id: str = "ai-company-db") -> BaseStore:
    if backend == "firestore":
        return FirestoreStore(project_id=project_id, database_id=database_id)
    return LocalStore(path=local_path)
