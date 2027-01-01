"""Strict Server-Side Owner Approval Engine.

Preserves and extends every invariant from the reference approval.py, now backed
by persistent atomic transactions across tasks, approvals, agents, system_settings,
and activity_logs collections.

Workflow:
    Agent -> CEO Review & Forward -> Owner Decision -> Transactional Verification
          -> Agent Execution -> Report -> CEO -> Owner
"""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Callable

from backend.audit.logger import AuditLogger
from backend.database import BaseStore, gen_id, now_iso

# Canonical per-agent maximum action allowlist.
# No agent can ever request or be approved for an action outside its allowlist.
AGENT_ALLOWED_ACTIONS: dict[str, set[str]] = {
    "ceo": {"report", "coordinate", "review", "forward_approval", "assign_approved"},
    "idea": {"research", "generate_idea", "score_idea", "report"},
    "planner": {"plan", "design_schema", "define_api", "create_task_plan", "report"},
    "developer": {"write_code", "build", "fix_bug", "submit_test", "deploy", "report"},
    "tester": {"test", "regression_test", "report"},
    "bughunter": {"analyze", "file_bug", "verify_fix", "report"},
    "sales": {"research_leads", "draft", "prepare_proposal", "send_external", "report"},
    "research": {"research", "analyze_market", "compare_competitors", "report"},
}

# Actions requiring explicit secondary feature flag / elevated Owner caution.
HIGH_RISK_ACTIONS: set[str] = {"deploy", "send_external", "payment", "delete_data", "modify_permissions"}

# Actions NEVER allowed for any agent autonomously.
NEVER_ALLOWED_AGENT_ACTIONS: set[str] = {"approve_task", "modify_permissions", "emergency_stop", "change_budget", "read_secrets"}


class Denied(Exception):
    """Raised whenever an authorization, scope, state, or policy rule blocks an action."""


def scope_digest(scope: dict[str, Any]) -> str:
    canonical = json.dumps(scope, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ApprovalEngine:
    def __init__(
        self,
        store: BaseStore,
        owner_uid: str,
        audit: AuditLogger,
        clock: Callable[[], float] = time.time,
        default_ttl: int = 3600,
    ):
        self.store = store
        self.owner_uid = owner_uid
        self.audit = audit
        self.clock = clock
        self.default_ttl = default_ttl
        self._ensure_control_state()

    def _ensure_control_state(self) -> None:
        if not self.store.get("system_settings", "control_state"):
            self.store.set(
                "system_settings",
                "control_state",
                {
                    "stopped": False,
                    "all_paused": False,
                    "stop_reason": "",
                    "stopped_at": None,
                    "stopped_by": None,
                    "default_approval_ttl_seconds": self.default_ttl,
                },
            )

    def get_control_state(self) -> dict[str, Any]:
        return self.store.get("system_settings", "control_state") or {
            "stopped": False,
            "all_paused": False,
            "default_approval_ttl_seconds": self.default_ttl,
        }

    def _require_owner(self, uid: str, is_owner: bool) -> None:
        if not is_owner or uid != self.owner_uid:
            self.audit.record(uid or "unknown", "unauthorized", "owner_gate_denied", severity="critical")
            raise Denied("Owner authority required.")

    def request_task(
        self,
        agent_id: str,
        action: str,
        title: str,
        scope: dict[str, Any],
        priority: str = "medium",
        project_id: str = "",
        description: str = "",
        estimated_cost_usd: float = 0.0,
    ) -> dict[str, Any]:
        """Step 1: Agent submits a task request. Lands strictly in status='with_ceo'."""
        if action in NEVER_ALLOWED_AGENT_ACTIONS:
            self.audit.record(agent_id, "agent", "forbidden_action_blocked", action, severity="critical")
            raise Denied(f"Action '{action}' is permanently prohibited for agents.")
        allowed = AGENT_ALLOWED_ACTIONS.get(agent_id)
        if not allowed or action not in allowed:
            self.audit.record(agent_id, "agent", "unauthorized_action_request", action, severity="warning")
            raise Denied(f"Action '{action}' is not allowed for agent '{agent_id}'.")

        perm = self.store.get("agent_permissions", agent_id)
        if perm and action not in set(perm.get("allowed_actions", [])):
            self.audit.record(agent_id, "agent", "permission_revoked_block", action, severity="warning")
            raise Denied(f"Permission '{action}' is currently revoked for agent '{agent_id}'.")

        task_id = gen_id("T")
        risk_level = "critical" if action in HIGH_RISK_ACTIONS else ("high" if estimated_cost_usd > 1.0 else "standard")
        task = {
            "id": task_id,
            "agent_id": agent_id,
            "action": action,
            "title": title.strip() or f"{agent_id}: {action}",
            "description": description.strip(),
            "scope": scope,
            "scope_digest": scope_digest(scope),
            "shown_action": f"[{agent_id}] {action} — {json.dumps(scope, sort_keys=True)}",
            "priority": priority,
            "risk_level": risk_level,
            "project_id": project_id,
            "estimated_cost_usd": round(float(estimated_cost_usd), 4),
            "status": "with_ceo",
            "ceo_notes": "",
            "owner_notes": "",
            "approval_id": None,
            "result": None,
            "error": None,
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
        self.store.set("tasks", task_id, task)
        self.audit.record(agent_id, "agent", "task_requested", task_id, details={"action": action, "risk_level": risk_level})
        return task

    def ceo_forward(self, caller_agent: str, task_id: str, ceo_notes: str = "", priority: str | None = None) -> dict[str, Any]:
        """Step 2: Only AI CEO may review and forward a 'with_ceo' task to the Owner."""
        if caller_agent != "ceo":
            self.audit.record(caller_agent, "unauthorized", "ceo_bypass_attempt", task_id, severity="critical")
            raise Denied("Only the AI CEO can forward task requests to the Owner.")

        def _tx(tx):
            task = tx.get("tasks", task_id)
            if not task:
                raise Denied(f"Task '{task_id}' not found.")
            if task["status"] != "with_ceo":
                raise Denied(f"Task '{task_id}' is in status '{task['status']}', expected 'with_ceo'.")
            patch: dict[str, Any] = {
                "status": "with_owner",
                "ceo_notes": ceo_notes or "Reviewed by AI CEO and escalated to Owner for explicit authorization.",
                "forwarded_at": now_iso(),
            }
            if priority:
                patch["priority"] = priority
            return tx.update("tasks", task_id, patch)

        updated = self.store.run_transaction(_tx)
        self.audit.record("ceo", "agent", "task_forwarded_to_owner", task_id, details={"notes": updated["ceo_notes"]})
        return updated

    def ceo_return_to_agent(self, caller_agent: str, task_id: str, reason: str) -> dict[str, Any]:
        if caller_agent != "ceo":
            raise Denied("Only the AI CEO can return tasks at the CEO gate.")

        def _tx(tx):
            task = tx.get("tasks", task_id)
            if not task or task["status"] != "with_ceo":
                raise Denied("Task not awaiting CEO review.")
            return tx.update("tasks", task_id, {"status": "changes_requested", "ceo_notes": reason})

        updated = self.store.run_transaction(_tx)
        self.audit.record("ceo", "agent", "task_returned_by_ceo", task_id, details={"reason": reason})
        return updated

    def decide(
        self,
        caller_uid: str,
        caller_is_owner: bool,
        task_id: str,
        decision: str,
        owner_notes: str = "",
        ttl_seconds: int | None = None,
    ) -> dict[str, Any]:
        """Step 3: Strictly Owner-only decision (approve | reject | changes)."""
        self._require_owner(caller_uid, caller_is_owner)
        if decision not in {"approve", "reject", "changes"}:
            raise Denied(f"Invalid decision '{decision}'. Must be approve, reject, or changes.")

        ttl = int(ttl_seconds or self.get_control_state().get("default_approval_ttl_seconds") or self.default_ttl)
        if ttl <= 0 or ttl > 86400 * 7:
            raise Denied("Approval TTL must be between 1 second and 7 days.")

        def _tx(tx):
            ctrl = tx.get("system_settings", "control_state") or {}
            if decision == "approve" and ctrl.get("stopped"):
                raise Denied("Emergency Stop is active. Resume system before approving tasks.")

            task = tx.get("tasks", task_id)
            if not task:
                raise Denied(f"Task '{task_id}' not found.")
            if task["status"] != "with_owner":
                # Explicitly prevents skipping the CEO gate or double-deciding!
                raise Denied(f"Task '{task_id}' is '{task['status']}', not awaiting Owner decision ('with_owner').")

            now_epoch = self.clock()
            if decision != "approve":
                new_status = "rejected" if decision == "reject" else "changes_requested"
                updated_task = tx.update(
                    "tasks",
                    task_id,
                    {"status": new_status, "owner_notes": owner_notes, "decided_at": now_iso(), "decided_by": caller_uid},
                )
                return {"task": updated_task, "approval": None}

            approval_id = gen_id("A")
            approval = {
                "id": approval_id,
                "task_id": task_id,
                "agent_id": task["agent_id"],
                "action": task["action"],
                "scope_digest": task["scope_digest"],
                "shown_action": task["shown_action"],
                "status": "active",
                "used": False,
                "approved_by": caller_uid,
                "owner_notes": owner_notes,
                "created_at": now_iso(),
                "expires_epoch": now_epoch + ttl,
                "expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_epoch + ttl)),
                "ttl_seconds": ttl,
            }
            tx.set("approvals", approval_id, approval)
            updated_task = tx.update(
                "tasks",
                task_id,
                {
                    "status": "approved",
                    "approval_id": approval_id,
                    "owner_notes": owner_notes,
                    "decided_at": now_iso(),
                    "decided_by": caller_uid,
                },
            )
            return {"task": updated_task, "approval": approval}

        result = self.store.run_transaction(_tx)
        self.audit.record(
            caller_uid,
            "owner",
            f"owner_decision_{decision}",
            task_id,
            severity="info" if decision == "approve" else "warning",
            details={"approval_id": result["approval"]["id"] if result["approval"] else None, "notes": owner_notes},
        )
        return result

    def authorize_execution(
        self,
        agent_id: str,
        task_id: str,
        approval_id: str,
        action: str,
        scope: dict[str, Any],
    ) -> dict[str, Any]:
        """Step 4: Atomic single-use check called immediately BEFORE executing any task."""
        digest = scope_digest(scope)
        now_epoch = self.clock()

        def _tx(tx):
            ctrl = tx.get("system_settings", "control_state") or {}
            if ctrl.get("stopped"):
                raise Denied("System is under Emergency Stop.")
            if ctrl.get("all_paused"):
                raise Denied("All agents are globally paused by the Owner.")

            agent = tx.get("agents", agent_id)
            if agent and (agent.get("paused") or agent.get("disabled")):
                raise Denied(f"Agent '{agent_id}' is paused or disabled.")

            approval = tx.get("approvals", approval_id)
            task = tx.get("tasks", task_id)
            if not approval or not task:
                raise Denied("Valid approval and task record required.")
            if approval["task_id"] != task_id:
                raise Denied("Approval ID does not belong to this Task ID.")
            if approval.get("used") or approval.get("status") != "active":
                raise Denied("Approval has already been used or invalidated.")
            if now_epoch >= float(approval.get("expires_epoch", 0)):
                tx.update("approvals", approval_id, {"status": "expired", "used": True})
                raise Denied("Approval has expired.")

            if (
                task["agent_id"] != agent_id
                or task["action"] != action
                or task["scope_digest"] != digest
                or approval["agent_id"] != agent_id
                or approval["action"] != action
                or approval["scope_digest"] != digest
            ):
                raise Denied("Requested execution falls outside approved agent, action, or scope.")

            # Atomically consume single-use approval BEFORE execution proceeds.
            updated_approval = tx.update(
                "approvals",
                approval_id,
                {"used": True, "status": "consumed", "consumed_at": now_iso()},
            )
            updated_task = tx.update(
                "tasks",
                task_id,
                {"status": "executing", "started_at": now_iso()},
            )
            return {"task": updated_task, "approval": updated_approval}

        try:
            res = self.store.run_transaction(_tx)
        except Denied as exc:
            self.audit.record(agent_id, "agent", "execution_authorization_denied", f"{task_id}/{approval_id}", severity="critical", details={"reason": str(exc)})
            raise

        self.audit.record(agent_id, "agent", "execution_authorized", task_id, details={"approval_id": approval_id, "action": action})
        return res

    def emergency_stop(self, caller_uid: str, caller_is_owner: bool, reason: str = "Owner Emergency Stop") -> dict[str, Any]:
        """Immediately halt all operations and permanently invalidate ALL unused approvals."""
        self._require_owner(caller_uid, caller_is_owner)

        def _tx(tx):
            state = tx.update(
                "system_settings",
                "control_state",
                {
                    "stopped": True,
                    "all_paused": True,
                    "stop_reason": reason,
                    "stopped_at": now_iso(),
                    "stopped_by": caller_uid,
                },
            )
            invalidated = 0
            for app in tx.list("approvals"):
                if not app.get("used") or app.get("status") == "active":
                    tx.update("approvals", app["id"], {"used": True, "status": "revoked_by_stop"})
                    invalidated += 1
            for t in tx.list("tasks"):
                if t.get("status") in {"with_ceo", "with_owner", "approved"}:
                    tx.update("tasks", t["id"], {"status": "cancelled_by_stop"})
            return {"control_state": state, "invalidated_approvals": invalidated}

        res = self.store.run_transaction(_tx)
        self.audit.record(caller_uid, "owner", "emergency_stop", "*", severity="critical", details={"reason": reason, "invalidated_approvals": res["invalidated_approvals"]})
        return res

    def resume_system(self, caller_uid: str, caller_is_owner: bool) -> dict[str, Any]:
        """Resume operations — previously revoked approvals are NEVER revived."""
        self._require_owner(caller_uid, caller_is_owner)
        state = self.store.update(
            "system_settings",
            "control_state",
            {"stopped": False, "all_paused": False, "stop_reason": "", "resumed_at": now_iso()},
        )
        self.audit.record(caller_uid, "owner", "system_resumed", "*", severity="warning")
        return state

    def set_global_pause(self, caller_uid: str, caller_is_owner: bool, paused: bool) -> dict[str, Any]:
        self._require_owner(caller_uid, caller_is_owner)
        state = self.store.update("system_settings", "control_state", {"all_paused": paused})
        self.audit.record(caller_uid, "owner", "global_pause" if paused else "global_resume", "*", severity="warning")
        return state
