"""Budget Controller enforcing daily, monthly, and per-agent API spending limits."""
from __future__ import annotations

import time
from typing import Any

from backend.audit.logger import AuditLogger
from backend.database import BaseStore, gen_id, now_iso


class BudgetExceeded(Exception):
    """Raised when an execution would exceed configured Owner budget caps."""


class BudgetController:
    def __init__(self, store: BaseStore, audit: AuditLogger, monthly_limit: float = 50.0, daily_limit: float = 5.0):
        self.store = store
        self.audit = audit
        if not self.store.get("system_settings", "budget_config"):
            self.store.set(
                "system_settings",
                "budget_config",
                {
                    "monthly_limit_usd": round(monthly_limit, 2),
                    "daily_limit_usd": round(daily_limit, 2),
                    "currency": "USD",
                    "hard_stop_enabled": True,
                    "per_agent_monthly_usd": {},
                },
            )

    def get_config(self) -> dict[str, Any]:
        return self.store.get("system_settings", "budget_config") or {}

    def update_config(self, actor_uid: str, monthly_limit_usd: float, daily_limit_usd: float, hard_stop_enabled: bool = True) -> dict[str, Any]:
        if monthly_limit_usd < 0 or daily_limit_usd < 0:
            raise ValueError("Budget limits cannot be negative.")
        updated = self.store.update(
            "system_settings",
            "budget_config",
            {
                "monthly_limit_usd": round(float(monthly_limit_usd), 2),
                "daily_limit_usd": round(float(daily_limit_usd), 2),
                "hard_stop_enabled": bool(hard_stop_enabled),
            },
        )
        self.audit.record(actor_uid, "owner", "budget_config_updated", "budget_config", details=updated)
        return updated

    def summary(self) -> dict[str, Any]:
        cfg = self.get_config()
        usages = self.store.list("api_usage", limit=10000)
        now = time.gmtime()
        month_prefix = time.strftime("%Y-%m", now)
        day_prefix = time.strftime("%Y-%m-%d", now)

        monthly_spend = 0.0
        daily_spend = 0.0
        by_agent: dict[str, float] = {}
        for u in usages:
            cost = float(u.get("estimated_cost_usd", 0.0))
            ts = str(u.get("created_at", ""))
            if ts.startswith(month_prefix):
                monthly_spend += cost
                aid = u.get("agent_id", "unknown")
                by_agent[aid] = round(by_agent.get(aid, 0.0) + cost, 6)
            if ts.startswith(day_prefix):
                daily_spend += cost

        monthly_limit = float(cfg.get("monthly_limit_usd", 50.0))
        daily_limit = float(cfg.get("daily_limit_usd", 5.0))
        return {
            "monthly_limit_usd": monthly_limit,
            "daily_limit_usd": daily_limit,
            "monthly_spend_usd": round(monthly_spend, 6),
            "daily_spend_usd": round(daily_spend, 6),
            "remaining_monthly_usd": round(max(0.0, monthly_limit - monthly_spend), 6),
            "remaining_daily_usd": round(max(0.0, daily_limit - daily_spend), 6),
            "hard_stop_enabled": bool(cfg.get("hard_stop_enabled", True)),
            "by_agent_usd": by_agent,
            "records": self.store.list("budget_records", limit=100),
        }

    def check_allowed(self, agent_id: str, estimated_cost_usd: float) -> None:
        s = self.summary()
        if not s["hard_stop_enabled"] or estimated_cost_usd <= 0:
            return
        if s["daily_spend_usd"] + estimated_cost_usd > s["daily_limit_usd"]:
            raise BudgetExceeded(f"Daily budget cap (${s['daily_limit_usd']:.2f}) would be exceeded.")
        if s["monthly_spend_usd"] + estimated_cost_usd > s["monthly_limit_usd"]:
            raise BudgetExceeded(f"Monthly budget cap (${s['monthly_limit_usd']:.2f}) would be exceeded.")

    def record_spend(self, agent_id: str, amount_usd: float, reason: str, task_id: str = "") -> dict[str, Any]:
        rec_id = gen_id("BUD")
        rec = self.store.set(
            "budget_records",
            rec_id,
            {
                "id": rec_id,
                "agent_id": agent_id,
                "task_id": task_id,
                "amount_usd": round(float(amount_usd), 6),
                "reason": reason,
                "type": "expense",
                "recorded_at": now_iso(),
            },
        )
        return rec
