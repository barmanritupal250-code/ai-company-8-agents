"""Report generator storing executive, agent, QA, bug, research, and daily summaries."""
from __future__ import annotations

from typing import Any

from backend.database import BaseStore, gen_id, now_iso


class ReportGenerator:
    def __init__(self, store: BaseStore):
        self.store = store

    def create(
        self,
        agent_id: str,
        report_type: str,
        title: str,
        summary: str,
        payload: dict[str, Any] | None = None,
        task_id: str = "",
        evidence_status: str = "internal_verified",
    ) -> dict[str, Any]:
        rid = gen_id("RPT")
        rec = {
            "id": rid,
            "agent_id": agent_id,
            "task_id": task_id,
            "report_type": report_type,
            "title": title,
            "summary": summary,
            "payload": payload or {},
            "evidence_status": evidence_status,
            "created_at": now_iso(),
        }
        return self.store.set("reports", rid, rec)

    def generate_daily_summary(self) -> dict[str, Any]:
        tasks = self.store.list("tasks", limit=1000)
        approvals = self.store.list("approvals", limit=1000)
        bugs = self.store.list("bug_reports", limit=1000)
        tests = self.store.list("test_results", limit=1000)
        logs = self.store.list("activity_logs", limit=1000)

        payload = {
            "tasks_total": len(tasks),
            "tasks_with_ceo": sum(1 for t in tasks if t.get("status") == "with_ceo"),
            "tasks_with_owner": sum(1 for t in tasks if t.get("status") == "with_owner"),
            "tasks_completed": sum(1 for t in tasks if t.get("status") == "completed"),
            "approvals_active": sum(1 for a in approvals if a.get("status") == "active" and not a.get("used")),
            "bugs_open": sum(1 for b in bugs if b.get("status") in {"open", "triaged", "in_progress"}),
            "tests_passed": sum(1 for t in tests if t.get("result") == "PASS"),
            "tests_failed": sum(1 for t in tests if t.get("result") == "FAIL"),
            "audit_events": len(logs),
        }
        summary = (
            f"Daily Summary: {payload['tasks_total']} tasks ({payload['tasks_with_owner']} awaiting Owner, "
            f"{payload['tasks_with_ceo']} with CEO, {payload['tasks_completed']} completed). "
            f"{payload['bugs_open']} open bugs. Tests: {payload['tests_passed']} PASS / {payload['tests_failed']} FAIL."
        )
        return self.create(
            agent_id="ceo",
            report_type="daily_summary",
            title=f"Daily Activity Summary — {now_iso()[:10]}",
            summary=summary,
            payload=payload,
        )
