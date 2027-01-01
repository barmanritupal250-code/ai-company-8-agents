"""Owner Notification Engine tracking alerts, approval requests, and read state."""
from __future__ import annotations

from typing import Any

from backend.database import BaseStore, gen_id, now_iso


class NotificationEngine:
    def __init__(self, store: BaseStore):
        self.store = store

    def push(
        self,
        title: str,
        message: str,
        category: str = "system",  # approval | security | error | report | budget | system
        severity: str = "info",  # info | warning | critical | success
        ref_id: str = "",
    ) -> dict[str, Any]:
        nid = gen_id("NTF")
        return self.store.set(
            "notifications",
            nid,
            {
                "id": nid,
                "title": title,
                "message": message,
                "category": category,
                "severity": severity,
                "ref_id": ref_id,
                "read": False,
                "created_at": now_iso(),
            },
        )

    def mark_read(self, notification_id: str) -> dict[str, Any]:
        return self.store.update("notifications", notification_id, {"read": True, "read_at": now_iso()})

    def mark_all_read(self) -> int:
        count = 0
        for n in self.store.list("notifications", filters={"read": False}, limit=1000):
            self.store.update("notifications", n["id"], {"read": True, "read_at": now_iso()})
            count += 1
        return count

    def list_all(self, unread_only: bool = False, limit: int = 100) -> list[dict[str, Any]]:
        filters = {"read": False} if unread_only else None
        return self.store.list("notifications", filters=filters, limit=limit)
