"""Unified short-term and long-term memory manager for all 8 agents and company context."""
from __future__ import annotations

from typing import Any

from backend.database import BaseStore, gen_id, now_iso


class MemoryManager:
    def __init__(self, store: BaseStore):
        self.store = store

    def write(
        self,
        agent_id: str,
        scope: str,  # "short_term" | "long_term" | "company"
        key: str,
        content: str,
        tags: list[str] | None = None,
        source: str = "system",
    ) -> dict[str, Any]:
        if scope not in {"short_term", "long_term", "company"}:
            raise ValueError("Memory scope must be short_term, long_term, or company.")
        mid = gen_id("MEM")
        entry = {
            "id": mid,
            "agent_id": agent_id,
            "scope": scope,
            "key": key.strip(),
            "content": content.strip(),
            "tags": tags or [],
            "source": source,
            "created_at": now_iso(),
        }
        return self.store.set("agent_memory", mid, entry)

    def list_for_agent(self, agent_id: str, scope: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        filters: dict[str, Any] = {"agent_id": agent_id}
        if scope:
            filters["scope"] = scope
        return self.store.list("agent_memory", filters=filters, limit=limit)

    def list_company(self, scope: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        filters = {"scope": scope} if scope else None
        return self.store.list("agent_memory", filters=filters, limit=limit)

    def delete(self, mem_id: str) -> bool:
        return self.store.delete("agent_memory", mem_id)
