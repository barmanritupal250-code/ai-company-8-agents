"""Append-only audit trail writing every security, task, approval, and agent event."""
from __future__ import annotations

import time
from typing import Any

from backend.database import BaseStore, gen_id, now_iso


class AuditLogger:
    def __init__(self, store: BaseStore):
        self.store = store

    def record(
        self,
        actor: str,
        actor_type: str,
        event: str,
        target: str = "",
        severity: str = "info",
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        log_id = gen_id("LOG")
        entry = {
            "id": log_id,
            "timestamp": now_iso(),
            "epoch": time.time(),
            "actor": actor,
            "actor_type": actor_type,  # owner | agent | system | unauthorized
            "event": event,
            "target": target,
            "severity": severity,  # info | warning | critical
            "details": details or {},
        }
        return self.store.set("activity_logs", log_id, entry)

    def list_recent(self, limit: int = 200, severity: str | None = None, actor: str | None = None) -> list[dict[str, Any]]:
        filters: dict[str, Any] = {}
        if severity:
            filters["severity"] = severity
        if actor:
            filters["actor"] = actor
        items = self.store.list("activity_logs", filters=filters or None, limit=limit)
        items.sort(key=lambda d: d.get("epoch", 0), reverse=True)
        return items
