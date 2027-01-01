"""Central Agent Orchestrator tying together all 8 agents, ApprovalEngine, Memory, Budget, Models, Reports, and Audit."""
from __future__ import annotations

from typing import Any

from backend.agents.registry import AGENT_MAP, AGENT_SPECS
from backend.agents.specialized import execute_agent_action
from backend.approval.engine import ApprovalEngine, Denied
from backend.audit.logger import AuditLogger
from backend.backup.manager import BackupManager
from backend.budget.controller import BudgetController
from backend.config import Settings
from backend.database import BaseStore, gen_id, now_iso
from backend.files.manager import FileManager
from backend.memory.manager import MemoryManager
from backend.models.manager import AIModelManager
from backend.notify.engine import NotificationEngine
from backend.reports.generator import ReportGenerator


class CompanyPlatform:
    """Single centralized service container orchestrating the entire AI company."""

    def __init__(self, store: BaseStore, settings: Settings):
        self.store = store
        self.settings = settings
        self.audit = AuditLogger(store)
        self.budget = BudgetController(
            store,
            self.audit,
            monthly_limit=settings.monthly_budget_limit_usd,
            daily_limit=settings.daily_budget_limit_usd,
        )
        self.models = AIModelManager(store, settings, self.budget, self.audit)
        self.memory = MemoryManager(store)
        self.notify = NotificationEngine(store)
        self.files = FileManager(store, settings.workspace_files_dir)
        self.reports = ReportGenerator(store)
        self.backup = BackupManager(store, settings.backup_dir, self.audit)
        self.approval = ApprovalEngine(
            store=store,
            owner_uid=settings.owner_uid,
            audit=self.audit,
            default_ttl=settings.default_approval_ttl_seconds,
        )
        self._bootstrap_seed()

    def _bootstrap_seed(self) -> None:
        """Seed owner user, all 8 agents/roles/permissions, settings, and clearly labeled starter records."""
        if not self.store.get("users", self.settings.owner_uid):
            self.store.set(
                "users",
                self.settings.owner_uid,
                {
                    "id": self.settings.owner_uid,
                    "email": self.settings.owner_email,
                    "name": self.settings.owner_name,
                    "role": "owner",
                    "owner": True,
                    "status": "active",
                },
            )

        for spec in AGENT_SPECS:
            if not self.store.get("agents", spec.id):
                self.store.set("agents", spec.id, spec.to_agent_doc())
            if not self.store.get("agent_roles", spec.id):
                self.store.set("agent_roles", spec.id, spec.to_role_doc())
            if not self.store.get("agent_permissions", spec.id):
                self.store.set("agent_permissions", spec.id, spec.to_permission_doc())

        if not self.store.get("system_settings", "company_profile"):
            self.store.set(
                "system_settings",
                "company_profile",
                {
                    "company_name": "AI Company Command Center",
                    "timezone": "Asia/Kolkata",
                    "currency": "USD",
                    "primary_market": "India & Global",
                    "owner_authority": "strict_single_use_approval",
                    "data_note": "Local Safe Mode active — connect Cloud Firestore & API keys only after Owner approval.",
                },
            )

        # Seed starter items once so all 24 pages demonstrate real structured state without fake stats.
        if not self.store.list("tasks", limit=1):
            t1 = self.approval.request_task(
                agent_id="research",
                action="research",
                title="Research Indian shop-management apps (evidence template)",
                description="Prepare structured Play Store research template with sources, dates, and confidence fields. Zero spending.",
                scope={"topic": "Shop-management apps in India", "region": "India", "max_spend_usd": 0},
                priority="high",
            )
            self.approval.ceo_forward("ceo", t1["id"], "Verified zero-spend research scope. Escalating for Owner approval.")

            t2 = self.approval.request_task(
                agent_id="sales",
                action="send_external",
                title="Draft & gate sample client proposal email",
                description="External outreach test: strictly blocked unless Owner approves AND ENABLE_EXTERNAL_COMMS is enabled.",
                scope={"client": "Sample Retail Partner", "channel": "email", "external_send": True},
                priority="medium",
            )
            self.approval.ceo_forward("ceo", t2["id"], "External communication requires explicit Owner authorization.")

            t3 = self.approval.request_task(
                agent_id="idea",
                action="generate_idea",
                title="Generate SaaS micro-product concepts for Indian SMEs",
                description="Explore problem-solution ideas for inventory, invoicing, and WhatsApp follow-up drafts.",
                scope={"topic": "Indian SME productivity tools", "complexity": "medium"},
                priority="medium",
            )

            self.notify.push(
                "2 Approvals Awaiting Owner Decision",
                "AI CEO escalated tasks from Agent 8 (Market Research) and Agent 7 (Marketing & Sales).",
                category="approval",
                severity="warning",
                ref_id=t1["id"],
            )
            self.notify.push(
                "AI Provider Keys Not Configured",
                "Server-side API keys (GEMINI_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY) are absent. Platform is running honestly in offline structured mode.",
                category="system",
                severity="info",
            )

            self.store.set(
                "conversations",
                gen_id("MSG"),
                {
                    "from_agent": "research",
                    "to_agent": "ceo",
                    "task_id": t1["id"],
                    "channel": "agent_to_ceo",
                    "message": "Requesting authorization to compile an evidence-tagged market research template for Indian shop-management apps.",
                    "created_at": now_iso(),
                },
            )
            self.store.set(
                "conversations",
                gen_id("MSG"),
                {
                    "from_agent": "ceo",
                    "to_agent": "owner",
                    "task_id": t1["id"],
                    "channel": "ceo_to_owner",
                    "message": "Escalated T-task for Owner decision. No spending or external outreach involved.",
                    "created_at": now_iso(),
                },
            )
            self.store.set(
                "conversations",
                gen_id("MSG"),
                {
                    "from_agent": "idea",
                    "to_agent": "ceo",
                    "task_id": t3["id"],
                    "channel": "agent_to_ceo",
                    "message": "Submitted new concept research request for CEO triage.",
                    "created_at": now_iso(),
                },
            )

            self.memory.write(
                "ceo",
                "company",
                "governance_policy",
                "Strict rule: Agent -> CEO -> Owner -> Single-Use Scoped Approval -> Execute -> Report. Never override Owner authority or invent market statistics.",
                tags=["governance", "security"],
                source="system_bootstrap",
            )
            self.memory.write(
                "research",
                "long_term",
                "evidence_standard",
                "Every market claim must include source reference, date checked, and confidence level (high/medium/low). Mark missing data as 'requires_live_source'.",
                tags=["research", "integrity"],
                source="system_bootstrap",
            )

            self.store.set(
                "projects",
                "PRJ-CORE01",
                {
                    "id": "PRJ-CORE01",
                    "name": "AI Company Command Center v1",
                    "stage": "in_development",
                    "owner_agent": "planner",
                    "requirements": [
                        "8 specialized AI agents under 1 AI CEO",
                        "Strict Owner approval workflow with SHA-256 scope binding",
                        "23 structured Firestore-compatible collections",
                        "Responsive desktop + Redmi 13 Android UI",
                    ],
                    "screens": ["24 Command Center pages"],
                    "architecture": "Unified FastAPI + Atomic LocalStore/FirestoreStore + Vanilla SPA",
                },
            )
            self.store.set(
                "clients",
                "CLI-SAMPLE1",
                {
                    "id": "CLI-SAMPLE1",
                    "name": "Sample Retail Partner (Placeholder)",
                    "segment": "Indian Retail SMB",
                    "status": "prospect_only",
                    "notes": "Placeholder record for CRM workflow testing. Do NOT contact without Owner approval.",
                },
            )
            self.store.set(
                "leads",
                "LED-SAMPLE1",
                {
                    "id": "LED-SAMPLE1",
                    "company": "Demo Kirana Tech Co. (Placeholder)",
                    "segment": "Retail / Billing Apps",
                    "stage": "researching",
                    "score": 74,
                    "source": "internal_template",
                },
            )
            self.store.set(
                "proposals",
                "PRP-SAMPLE1",
                {
                    "id": "PRP-SAMPLE1",
                    "client_name": "Sample Retail Partner (Placeholder)",
                    "title": "Starter Web App Discovery Proposal (Draft)",
                    "status": "draft",
                    "amount_usd": 0.0,
                    "sent": False,
                    "body": "Internal draft only. Not sent externally. Pending Owner review.",
                },
            )
            self.store.set(
                "invoices",
                "INV-SAMPLE1",
                {
                    "id": "INV-SAMPLE1",
                    "client_name": "No Live Invoices Issued",
                    "amount_usd": 0.0,
                    "status": "draft",
                    "notes": "Payments disabled (ENABLE_PAYMENTS=false).",
                },
            )
            self.store.set(
                "payment_records",
                "PAY-INIT01",
                {
                    "id": "PAY-INIT01",
                    "amount_usd": 0.0,
                    "status": "none",
                    "notes": "No paid services or charges incurred.",
                },
            )
            self.store.set(
                "budget_records",
                "BUD-INIT01",
                {
                    "id": "BUD-INIT01",
                    "agent_id": "ceo",
                    "amount_usd": 0.0,
                    "type": "limit_initialized",
                    "reason": f"Monthly cap ${self.settings.monthly_budget_limit_usd:.2f} / Daily cap ${self.settings.daily_budget_limit_usd:.2f}",
                },
            )
            self.store.set(
                "bug_reports",
                "BUG-SAMPLE1",
                {
                    "id": "BUG-SAMPLE1",
                    "title": "Live AI Provider Keys Not Yet Connected",
                    "severity": "medium",
                    "status": "triaged",
                    "root_cause": "Environment variables GEMINI_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY are empty in Local Safe Mode.",
                    "assigned_to": "ceo",
                    "reported_by": "bughunter",
                },
            )
            self.store.set(
                "test_results",
                "TST-INIT01",
                {
                    "id": "TST-INIT01",
                    "suite": "platform_bootstrap",
                    "result": "NOT_RUN",
                    "notes": "Run `python3 -m unittest discover -s tests -v` to record verified automated test results.",
                },
            )
            self.store.set(
                "reports",
                "RPT-INIT01",
                {
                    "id": "RPT-INIT01",
                    "agent_id": "ceo",
                    "report_type": "system_status",
                    "title": "Initial Readiness & Honesty Check",
                    "summary": "All 8 agents registered, 23 collections initialized, strict approval engine active. Cloud Firestore, Google Sign-In, and AI API keys await Owner authorization.",
                    "evidence_status": "internal_verified",
                    "payload": {"collections": 23, "agents": 8, "live_ai": False},
                },
            )
            self.store.set(
                "api_usage",
                "USE-INIT01",
                {
                    "id": "USE-INIT01",
                    "agent_id": "ceo",
                    "provider": "none",
                    "model": "unconfigured",
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "estimated_cost_usd": 0.0,
                    "status": "unconfigured",
                    "note": "Initial zero-spend record.",
                },
            )
            self.files.save_text_file(
                "workspace/README.md",
                "# Sandboxed Agent Workspace\n\nAll files created by Agent 4 stay inside this sandbox until explicitly approved by the Owner.\n",
                owner_agent="developer",
                project_id="PRJ-CORE01",
            )

    def get_agent_detail(self, agent_id: str) -> dict[str, Any]:
        agent = self.store.get("agents", agent_id)
        if not agent:
            raise KeyError(f"Agent '{agent_id}' not found.")
        perms = self.store.get("agent_permissions", agent_id) or {}
        model_info = self.models.resolve_for_agent(agent_id)
        tasks = self.store.list("tasks", filters={"agent_id": agent_id}, limit=100)
        mem = self.memory.list_for_agent(agent_id, limit=100)
        convos = [
            c
            for c in self.store.list("conversations", limit=200)
            if c.get("from_agent") == agent_id or c.get("to_agent") == agent_id
        ]
        rpts = self.store.list("reports", filters={"agent_id": agent_id}, limit=50)
        logs = self.audit.list_recent(limit=50, actor=agent_id)
        ctrl = self.approval.get_control_state()

        if ctrl.get("stopped"):
            effective_status = "stopped"
        elif agent.get("disabled"):
            effective_status = "disabled"
        elif ctrl.get("all_paused") or agent.get("paused"):
            effective_status = "paused"
        elif not model_info["connected"]:
            effective_status = "unconfigured"
        else:
            effective_status = "ready"

        return {
            **agent,
            "effective_status": effective_status,
            "permissions": perms,
            "model_config": model_info,
            "tasks": tasks,
            "queue_count": sum(1 for t in tasks if t.get("status") in {"with_ceo", "with_owner", "approved"}),
            "short_term_memory": [m for m in mem if m.get("scope") == "short_term"],
            "long_term_memory": [m for m in mem if m.get("scope") == "long_term"],
            "conversations": convos[:50],
            "reports": rpts,
            "recent_logs": logs,
        }

    def list_agents_enriched(self) -> list[dict[str, Any]]:
        ctrl = self.approval.get_control_state()
        out = []
        for spec in AGENT_SPECS:
            agent = self.store.get("agents", spec.id) or spec.to_agent_doc()
            model_info = self.models.resolve_for_agent(spec.id)
            perms = self.store.get("agent_permissions", spec.id) or {}
            tasks = self.store.list("tasks", filters={"agent_id": spec.id}, limit=200)
            if ctrl.get("stopped"):
                status = "stopped"
            elif agent.get("disabled"):
                status = "disabled"
            elif ctrl.get("all_paused") or agent.get("paused"):
                status = "paused"
            elif not model_info["connected"]:
                status = "unconfigured"
            else:
                status = "ready"
            out.append(
                {
                    **agent,
                    "effective_status": status,
                    "model_config": model_info,
                    "allowed_actions": perms.get("allowed_actions", []),
                    "queue_count": sum(1 for t in tasks if t.get("status") in {"with_ceo", "with_owner", "approved"}),
                    "total_tasks": len(tasks),
                }
            )
        return out

    def execute_approved_task(self, task_id: str, approval_id: str) -> dict[str, Any]:
        """Authorize via ApprovalEngine (single-use atomic check), check budget, execute, report back to CEO/Owner."""
        task = self.store.get("tasks", task_id)
        if not task:
            raise Denied(f"Task '{task_id}' not found.")

        agent_id = task["agent_id"]
        action = task["action"]
        scope = task["scope"]

        # 1. Strict atomic approval & scope verification.
        self.approval.authorize_execution(agent_id, task_id, approval_id, action, scope)

        # 2. Hard budget check.
        est_cost = float(task.get("estimated_cost_usd", 0.0))
        self.budget.check_allowed(agent_id, est_cost)

        # 3. Execute modular specialized handler.
        agent_doc = self.store.get("agents", agent_id) or {}
        spec = AGENT_MAP[agent_id]
        try:
            self.store.update("agents", agent_id, {"current_task_id": task_id})
            result = execute_agent_action(
                agent_id=agent_id,
                action=action,
                scope=scope,
                task_id=task_id,
                store=self.store,
                settings=self.settings,
                models=self.models,
                memory=self.memory,
                files=self.files,
                reports=self.reports,
                system_instructions=agent_doc.get("system_instructions", spec.system_instructions),
            )
            updated_task = self.store.update(
                "tasks",
                task_id,
                {"status": "completed", "result": result, "completed_at": now_iso()},
            )
            self.store.update(
                "agents",
                agent_id,
                {"current_task_id": None, "tasks_completed": int(agent_doc.get("tasks_completed", 0)) + 1},
            )
            if est_cost > 0:
                self.budget.record_spend(agent_id, est_cost, f"Task {task_id} ({action})", task_id=task_id)

            # Report back: Agent -> CEO -> Owner
            self.store.set(
                "conversations",
                gen_id("MSG"),
                {
                    "from_agent": agent_id,
                    "to_agent": "ceo",
                    "task_id": task_id,
                    "channel": "report_to_ceo",
                    "message": result.get("output", "Task completed."),
                    "created_at": now_iso(),
                },
            )
            self.notify.push(
                f"Task Completed: {task['title']}",
                f"{spec.name} finished {task_id}. Result reported to AI CEO.",
                category="report",
                severity="success",
                ref_id=task_id,
            )
            self.audit.record(agent_id, "agent", "task_completed", task_id, details={"approval_id": approval_id})
            return {"task": updated_task, "result": result}
        except Exception as exc:
            err_msg = str(exc)
            errs = list(agent_doc.get("error_history", []))
            errs.insert(0, {"task_id": task_id, "error": err_msg, "at": now_iso()})
            self.store.update("tasks", task_id, {"status": "failed", "error": err_msg})
            self.store.update(
                "agents",
                agent_id,
                {
                    "current_task_id": None,
                    "tasks_failed": int(agent_doc.get("tasks_failed", 0)) + 1,
                    "error_history": errs[:25],
                },
            )
            self.audit.record(agent_id, "agent", "task_failed", task_id, severity="critical", details={"error": err_msg})
            raise
