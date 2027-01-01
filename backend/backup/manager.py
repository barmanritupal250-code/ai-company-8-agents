"""Safe JSON snapshot backup & integrity verification manager."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from backend.audit.logger import AuditLogger
from backend.database import BaseStore


class BackupManager:
    def __init__(self, store: BaseStore, backup_dir: Path, audit: AuditLogger):
        self.store = store
        self.backup_dir = backup_dir
        self.audit = audit
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def create_snapshot(self, actor_uid: str) -> dict[str, Any]:
        snapshot = self.store.export_snapshot()
        ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        fname = f"backup-{ts}.json"
        raw = json.dumps(snapshot, indent=2, sort_keys=True)
        path = self.backup_dir / fname
        path.write_text(raw, encoding="utf-8")
        checksum = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        meta = {
            "filename": fname,
            "size_bytes": len(raw.encode("utf-8")),
            "sha256": checksum,
            "collections": len(snapshot),
            "created_at": ts,
        }
        self.audit.record(actor_uid, "owner", "backup_created", fname, details=meta)
        return meta

    def list_snapshots(self) -> list[dict[str, Any]]:
        snaps = []
        for p in sorted(self.backup_dir.glob("backup-*.json"), reverse=True):
            raw = p.read_bytes()
            snaps.append(
                {
                    "filename": p.name,
                    "size_bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest()[:16],
                }
            )
        return snaps
