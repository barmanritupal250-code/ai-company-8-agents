"""Sandboxed workspace file metadata & version manager (blocks path traversal)."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from backend.database import BaseStore, gen_id, now_iso


class FileManager:
    def __init__(self, store: BaseStore, root_dir: Path):
        self.store = store
        self.root_dir = root_dir.resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, rel_path: str) -> Path:
        clean = rel_path.replace("\\", "/").lstrip("/")
        if not clean or ".." in clean.split("/"):
            raise ValueError("Invalid file path: traversal is strictly forbidden.")
        resolved = (self.root_dir / clean).resolve()
        if not str(resolved).startswith(str(self.root_dir)):
            raise ValueError("File path escapes sandbox root.")
        return resolved

    def save_text_file(self, rel_path: str, content: str, owner_agent: str, project_id: str = "") -> dict[str, Any]:
        target = self._safe_path(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        sha = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
        fid = gen_id("FILE")
        return self.store.set(
            "files",
            fid,
            {
                "id": fid,
                "path": rel_path.replace("\\", "/").lstrip("/"),
                "project_id": project_id,
                "agent_id": owner_agent,
                "size_bytes": len(content.encode("utf-8")),
                "sha256_short": sha,
                "storage": "sandbox_local",
                "created_at": now_iso(),
            },
        )

    def list_files(self, project_id: str | None = None) -> list[dict[str, Any]]:
        filters = {"project_id": project_id} if project_id else None
        return self.store.list("files", filters=filters, limit=200)
