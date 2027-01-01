"""Unified FastAPI backend serving both REST APIs and the 24-page Owner Dashboard SPA."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.agents.orchestrator import CompanyPlatform
from backend.approval.engine import Denied
from backend.auth.service import AuthError, AuthService, Principal
from backend.budget.controller import BudgetExceeded
from backend.config import BASE_DIR, Settings, settings as default_settings
from backend.database import BaseStore, COLLECTIONS, create_store, gen_id, now_iso

FRONTEND_DIR = BASE_DIR / "frontend"


class TaskCreateBody(BaseModel):
    agent_id: str
    action: str
    title: str
    description: str = ""
    scope: dict[str, Any] = Field(default_factory=dict)
    priority: str = "medium"
    project_id: str = ""
    estimated_cost_usd: float = 0.0


class CeoForwardBody(BaseModel):
    ceo_notes: str = ""
    priority: str | None = None


class OwnerDecisionBody(BaseModel):
    decision: str  # approve | reject | changes
    owner_notes: str = ""
    ttl_seconds: int | None = None


class ExecuteTaskBody(BaseModel):
    approval_id: str


class AgentControlBody(BaseModel):
    paused: bool | None = None
    disabled: bool | None = None
    system_instructions: str | None = None


class PermissionUpdateBody(BaseModel):
    allowed_actions: list[str]


class EmergencyStopBody(BaseModel):
    reason: str = "Owner Emergency Stop"


class GlobalPauseBody(BaseModel):
    paused: bool


class MessageBody(BaseModel):
    from_agent: str
    to_agent: str
    message: str
    task_id: str = ""
    channel: str = "internal"


class MemoryWriteBody(BaseModel):
    agent_id: str = "ceo"
    scope: str = "company"
    key: str
    content: str
    tags: list[str] = Field(default_factory=list)


class ModelConfigBody(BaseModel):
    default_provider: str | None = None
    default_model: str | None = None
    fallback_provider: str | None = None
    fallback_model: str | None = None
    agent_override: dict[str, str] | None = None


class BudgetConfigBody(BaseModel):
    monthly_limit_usd: float
    daily_limit_usd: float
    hard_stop_enabled: bool = True


class SettingsUpdateBody(BaseModel):
    company_name: str | None = None
    timezone: str | None = None
    primary_market: str | None = None
    default_approval_ttl_seconds: int | None = None


class GenericRecordBody(BaseModel):
    data: dict[str, Any]


def create_app(custom_settings: Settings | None = None, custom_store: BaseStore | None = None) -> FastAPI:
    cfg = custom_settings or default_settings
    cfg.validate()
    store = custom_store or create_store(
        backend=cfg.database_backend,
        local_path=cfg.local_db_path,
        project_id=cfg.google_cloud_project,
        database_id=cfg.firestore_database_id,
    )
    auth = AuthService(cfg)
    platform = CompanyPlatform(store, cfg)

    app = FastAPI(title="AI Company Management Platform", version="1.0.0")
    app.state.platform = platform
    app.state.auth = auth
    app.state.settings = cfg

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response

    def get_principal(authorization: str | None = Header(default=None)) -> Principal:
        try:
            return auth.verify_bearer(authorization)
        except AuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    def require_owner(principal: Principal = Depends(get_principal)) -> Principal:
        try:
            auth.require_owner(principal)
            return principal
        except AuthError as exc:
            platform.audit.record(
                principal.uid,
                "unauthorized",
                "owner_endpoint_blocked",
                severity="critical",
                details={"role": principal.role},
            )
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    # === Public Health & Auth Boot ===
    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "service": "ai-company-platform",
            "runtime": cfg.public_runtime_status(),
            "collections": len(COLLECTIONS),
            "agents": 8,
        }

    @app.post("/api/auth/local-login")
    def local_login():
        if cfg.auth_mode != "local_dev" or cfg.is_cloud_run:
            raise HTTPException(status_code=403, detail="Local preview login is disabled in production.")
        token = auth.issue_local_owner_token()
        platform.audit.record(cfg.owner_uid, "owner", "local_owner_session_issued", "auth", severity="info")
        return {
            "token": token,
            "user": {
                "uid": cfg.owner_uid,
                "email": cfg.owner_email,
                "name": cfg.owner_name,
                "role": "owner",
                "is_owner": True,
                "auth_mode": "local_dev",
            },
            "runtime": cfg.public_runtime_status(),
        }

    @app.get("/api/auth/me")
    def auth_me(principal: Principal = Depends(get_principal)):
        return {
            "uid": principal.uid,
            "email": principal.email,
            "name": principal.name,
            "role": principal.role,
            "is_owner": principal.is_owner,
            "auth_mode": principal.auth_mode,
        }

    # === Dashboard Overview ===
    @app.get("/api/dashboard/overview")
    def overview(principal: Principal = Depends(require_owner)):
        tasks = store.list("tasks", limit=500)
        approvals = store.list("approvals", limit=500)
        bugs = store.list("bug_reports", limit=500)
        tests = store.list("test_results", limit=500)
        notifs = platform.notify.list_all(unread_only=True, limit=50)
        agents = platform.list_agents_enriched()
        ctrl = platform.approval.get_control_state()
        budget = platform.budget.summary()
        return {
            "runtime": cfg.public_runtime_status(),
            "control_state": ctrl,
            "kpis": {
                "total_agents": len(agents),
                "connected_agents": sum(1 for a in agents if a["model_config"]["connected"]),
                "paused_agents": sum(1 for a in agents if a["effective_status"] in {"paused", "disabled", "stopped"}),
                "pending_ceo_review": sum(1 for t in tasks if t.get("status") == "with_ceo"),
                "pending_owner_approvals": sum(1 for t in tasks if t.get("status") == "with_owner"),
                "approved_ready": sum(1 for t in tasks if t.get("status") == "approved"),
                "completed_tasks": sum(1 for t in tasks if t.get("status") == "completed"),
                "active_approvals": sum(1 for a in approvals if a.get("status") == "active" and not a.get("used")),
                "open_bugs": sum(1 for b in bugs if b.get("status") in {"open", "triaged", "in_progress"}),
                "tests_pass": sum(1 for t in tests if t.get("result") == "PASS"),
                "tests_fail": sum(1 for t in tests if t.get("result") == "FAIL"),
                "unread_notifications": len(notifs),
                "monthly_spend_usd": budget["monthly_spend_usd"],
                "monthly_limit_usd": budget["monthly_limit_usd"],
            },
            "agents": agents,
            "pending_owner_tasks": [t for t in tasks if t.get("status") == "with_owner"],
            "pending_ceo_tasks": [t for t in tasks if t.get("status") == "with_ceo"],
            "approved_tasks": [t for t in tasks if t.get("status") == "approved"],
            "recent_logs": platform.audit.list_recent(limit=12),
            "collection_stats": store.collection_stats(),
        }

    # === Global Owner Controls ===
    @app.post("/api/control/pause-all")
    def pause_all(body: GlobalPauseBody, principal: Principal = Depends(require_owner)):
        state = platform.approval.set_global_pause(principal.uid, principal.is_owner, body.paused)
        platform.notify.push(
            "All Agents Paused" if body.paused else "Agents Resumed",
            f"Owner toggled global pause to {body.paused}.",
            category="security",
            severity="warning",
        )
        return {"control_state": state}

    @app.post("/api/control/emergency-stop")
    def emergency_stop(body: EmergencyStopBody, principal: Principal = Depends(require_owner)):
        res = platform.approval.emergency_stop(principal.uid, principal.is_owner, reason=body.reason)
        platform.notify.push(
            "EMERGENCY STOP ACTIVATED",
            f"{res['invalidated_approvals']} unused approval(s) permanently revoked.",
            category="security",
            severity="critical",
        )
        return res

    @app.post("/api/control/resume")
    def resume_system(principal: Principal = Depends(require_owner)):
        state = platform.approval.resume_system(principal.uid, principal.is_owner)
        platform.notify.push(
            "System Resumed",
            "Previous revoked approvals remain invalid and cannot be reused.",
            category="security",
            severity="info",
        )
        return {"control_state": state}

    # === Agents ===
    @app.get("/api/agents")
    def list_agents(principal: Principal = Depends(require_owner)):
        return {"agents": platform.list_agents_enriched()}

    @app.get("/api/agents/{agent_id}")
    def get_agent(agent_id: str, principal: Principal = Depends(require_owner)):
        try:
            return platform.get_agent_detail(agent_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.patch("/api/agents/{agent_id}")
    def update_agent(agent_id: str, body: AgentControlBody, principal: Principal = Depends(require_owner)):
        if not store.get("agents", agent_id):
            raise HTTPException(status_code=404, detail="Agent not found.")
        patch: dict[str, Any] = {}
        if body.paused is not None:
            patch["paused"] = body.paused
        if body.disabled is not None:
            patch["disabled"] = body.disabled
        if body.system_instructions is not None:
            patch["system_instructions"] = body.system_instructions.strip()
        if not patch:
            raise HTTPException(status_code=400, detail="No valid update fields supplied.")
        updated = store.update("agents", agent_id, patch)
        platform.audit.record(principal.uid, "owner", "agent_updated", agent_id, details=patch)
        return {"agent": updated}

    @app.put("/api/agents/{agent_id}/permissions")
    def update_permissions(agent_id: str, body: PermissionUpdateBody, principal: Principal = Depends(require_owner)):
        if not store.get("agent_permissions", agent_id):
            raise HTTPException(status_code=404, detail="Agent permissions record not found.")
        # Hard-lock forbidden privilege escalation actions even from accidental UI edits.
        from backend.approval.engine import AGENT_ALLOWED_ACTIONS, NEVER_ALLOWED_AGENT_ACTIONS

        ceiling = AGENT_ALLOWED_ACTIONS.get(agent_id, set())
        sanitized = [a for a in body.allowed_actions if a in ceiling and a not in NEVER_ALLOWED_AGENT_ACTIONS]
        updated = store.update("agent_permissions", agent_id, {"allowed_actions": sanitized})
        platform.audit.record(principal.uid, "owner", "permissions_updated", agent_id, severity="warning", details={"allowed_actions": sanitized})
        return {"permissions": updated}

    # === Tasks & Strict Approval Flow ===
    @app.get("/api/tasks")
    def list_tasks(status: str | None = None, agent_id: str | None = None, principal: Principal = Depends(require_owner)):
        filters: dict[str, Any] = {}
        if status:
            filters["status"] = status
        if agent_id:
            filters["agent_id"] = agent_id
        return {"tasks": store.list("tasks", filters=filters or None, limit=500)}

    @app.post("/api/tasks")
    def create_task(body: TaskCreateBody, principal: Principal = Depends(get_principal)):
        try:
            task = platform.approval.request_task(
                agent_id=body.agent_id,
                action=body.action,
                title=body.title,
                scope=body.scope,
                priority=body.priority,
                project_id=body.project_id,
                description=body.description,
                estimated_cost_usd=body.estimated_cost_usd,
            )
            store.set(
                "conversations",
                gen_id("MSG"),
                {
                    "from_agent": body.agent_id,
                    "to_agent": "ceo",
                    "task_id": task["id"],
                    "channel": "agent_to_ceo",
                    "message": f"New task request submitted: {task['title']} ({body.action}).",
                    "created_at": now_iso(),
                },
            )
            return {"task": task}
        except Denied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/api/tasks/{task_id}/ceo-forward")
    def ceo_forward(task_id: str, body: CeoForwardBody, principal: Principal = Depends(require_owner)):
        try:
            updated = platform.approval.ceo_forward("ceo", task_id, ceo_notes=body.ceo_notes, priority=body.priority)
            platform.notify.push(
                f"Approval Needed: {updated['title']}",
                f"AI CEO forwarded {task_id} ({updated['agent_id']} / {updated['action']}).",
                category="approval",
                severity="warning",
                ref_id=task_id,
            )
            return {"task": updated}
        except Denied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/api/tasks/{task_id}/ceo-return")
    def ceo_return(task_id: str, body: CeoForwardBody, principal: Principal = Depends(require_owner)):
        try:
            return {"task": platform.approval.ceo_return_to_agent("ceo", task_id, body.ceo_notes or "Returned by CEO.")}
        except Denied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/api/tasks/{task_id}/decide")
    def owner_decide(task_id: str, body: OwnerDecisionBody, principal: Principal = Depends(require_owner)):
        try:
            result = platform.approval.decide(
                caller_uid=principal.uid,
                caller_is_owner=principal.is_owner,
                task_id=task_id,
                decision=body.decision,
                owner_notes=body.owner_notes,
                ttl_seconds=body.ttl_seconds,
            )
            return result
        except Denied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/api/tasks/{task_id}/execute")
    def execute_task(task_id: str, body: ExecuteTaskBody, principal: Principal = Depends(require_owner)):
        try:
            return platform.execute_approved_task(task_id, body.approval_id)
        except Denied as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except BudgetExceeded as exc:
            raise HTTPException(status_code=402, detail=str(exc)) from exc

    @app.get("/api/approvals")
    def list_approvals(principal: Principal = Depends(require_owner)):
        return {
            "approvals": store.list("approvals", limit=500),
            "pending_owner_tasks": store.list("tasks", filters={"status": "with_owner"}, limit=200),
            "pending_ceo_tasks": store.list("tasks", filters={"status": "with_ceo"}, limit=200),
            "approved_tasks": store.list("tasks", filters={"status": "approved"}, limit=200),
        }

    # === Communications ===
    @app.get("/api/conversations")
    def list_conversations(principal: Principal = Depends(require_owner)):
        return {"conversations": store.list("conversations", limit=300)}

    @app.post("/api/conversations")
    def send_conversation(body: MessageBody, principal: Principal = Depends(require_owner)):
        mid = gen_id("MSG")
        rec = store.set(
            "conversations",
            mid,
            {
                "id": mid,
                "from_agent": body.from_agent,
                "to_agent": body.to_agent,
                "task_id": body.task_id,
                "channel": body.channel,
                "message": body.message.strip(),
                "created_at": now_iso(),
            },
        )
        platform.audit.record(principal.uid, "owner", "message_logged", mid, details={"to": body.to_agent})
        return {"message": rec}

    # === Memory ===
    @app.get("/api/memory")
    def list_memory(agent_id: str | None = None, scope: str | None = None, principal: Principal = Depends(require_owner)):
        if agent_id:
            return {"memory": platform.memory.list_for_agent(agent_id, scope=scope)}
        return {"memory": platform.memory.list_company(scope=scope)}

    @app.post("/api/memory")
    def write_memory(body: MemoryWriteBody, principal: Principal = Depends(require_owner)):
        rec = platform.memory.write(body.agent_id, body.scope, body.key, body.content, tags=body.tags, source=principal.uid)
        platform.audit.record(principal.uid, "owner", "memory_saved", rec["id"])
        return {"memory": rec}

    @app.delete("/api/memory/{mem_id}")
    def delete_memory(mem_id: str, principal: Principal = Depends(require_owner)):
        ok = platform.memory.delete(mem_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Memory entry not found.")
        return {"deleted": True}

    # === AI Models & API Usage ===
    @app.get("/api/models")
    def get_models(principal: Principal = Depends(require_owner)):
        return {"config": platform.models.get_config(), "usage": store.list("api_usage", limit=200)}

    @app.put("/api/models")
    def update_models(body: ModelConfigBody, principal: Principal = Depends(require_owner)):
        updated = platform.models.update_config(
            actor_uid=principal.uid,
            default_provider=body.default_provider,
            default_model=body.default_model,
            fallback_provider=body.fallback_provider,
            fallback_model=body.fallback_model,
            agent_override=body.agent_override,
        )
        return {"config": updated}

    # === Finance & Budget ===
    @app.get("/api/budget")
    def get_budget(principal: Principal = Depends(require_owner)):
        return {
            "summary": platform.budget.summary(),
            "invoices": store.list("invoices", limit=200),
            "payments": store.list("payment_records", limit=200),
        }

    @app.put("/api/budget")
    def update_budget(body: BudgetConfigBody, principal: Principal = Depends(require_owner)):
        try:
            updated = platform.budget.update_config(
                actor_uid=principal.uid,
                monthly_limit_usd=body.monthly_limit_usd,
                daily_limit_usd=body.daily_limit_usd,
                hard_stop_enabled=body.hard_stop_enabled,
            )
            return {"config": updated}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # === Reports, Logs, Notifications, Files, Security, Backups ===
    @app.get("/api/reports")
    def list_reports(report_type: str | None = None, agent_id: str | None = None, principal: Principal = Depends(require_owner)):
        filters: dict[str, Any] = {}
        if report_type:
            filters["report_type"] = report_type
        if agent_id:
            filters["agent_id"] = agent_id
        return {"reports": store.list("reports", filters=filters or None, limit=200)}

    @app.post("/api/reports/daily-summary")
    def create_daily_summary(principal: Principal = Depends(require_owner)):
        return {"report": platform.reports.generate_daily_summary()}

    @app.get("/api/logs")
    def list_logs(severity: str | None = None, actor: str | None = None, limit: int = 200, principal: Principal = Depends(require_owner)):
        return {"logs": platform.audit.list_recent(limit=limit, severity=severity, actor=actor)}

    @app.get("/api/notifications")
    def list_notifications(unread_only: bool = False, principal: Principal = Depends(require_owner)):
        return {"notifications": platform.notify.list_all(unread_only=unread_only)}

    @app.post("/api/notifications/{nid}/read")
    def read_notification(nid: str, principal: Principal = Depends(require_owner)):
        return {"notification": platform.notify.mark_read(nid)}

    @app.post("/api/notifications/read-all")
    def read_all_notifications(principal: Principal = Depends(require_owner)):
        return {"marked_read": platform.notify.mark_all_read()}

    @app.get("/api/files")
    def list_files(principal: Principal = Depends(require_owner)):
        return {"files": platform.files.list_files()}

    @app.get("/api/security")
    def security_overview(principal: Principal = Depends(require_owner)):
        return {
            "runtime": cfg.public_runtime_status(),
            "control_state": platform.approval.get_control_state(),
            "permissions": store.list("agent_permissions", limit=50),
            "critical_events": platform.audit.list_recent(limit=50, severity="critical"),
            "firestore_rules_summary": "Owner read-only; all client writes denied (allow write: if false).",
            "invariants": [
                {"name": "Identity from verified token only", "enforced": True},
                {"name": "CEO gate mandatory before Owner decision", "enforced": True},
                {"name": "Single-use SHA-256 scoped approvals", "enforced": True},
                {"name": "Emergency Stop revokes all unused approvals", "enforced": True},
                {"name": "Zero agent self-approval or self-elevation", "enforced": True},
                {"name": "API keys server-side only (never in frontend)", "enforced": True},
                {"name": "External comms gated by ENABLE_EXTERNAL_COMMS", "enforced": not cfg.enable_external_comms},
                {"name": "Deployments gated by ENABLE_DEPLOYMENTS", "enforced": not cfg.enable_deployments},
                {"name": "Payments gated by ENABLE_PAYMENTS", "enforced": not cfg.enable_payments},
            ],
        }

    @app.get("/api/backups")
    def list_backups(principal: Principal = Depends(require_owner)):
        return {"backups": platform.backup.list_snapshots()}

    @app.post("/api/backups")
    def create_backup(principal: Principal = Depends(require_owner)):
        return {"backup": platform.backup.create_snapshot(principal.uid)}

    # === Settings ===
    @app.get("/api/settings")
    def get_settings(principal: Principal = Depends(require_owner)):
        return {
            "company_profile": store.get("system_settings", "company_profile") or {},
            "control_state": platform.approval.get_control_state(),
            "runtime": cfg.public_runtime_status(),
            "collection_stats": store.collection_stats(),
        }

    @app.put("/api/settings")
    def update_settings(body: SettingsUpdateBody, principal: Principal = Depends(require_owner)):
        patch: dict[str, Any] = {}
        if body.company_name is not None:
            patch["company_name"] = body.company_name.strip()
        if body.timezone is not None:
            patch["timezone"] = body.timezone.strip()
        if body.primary_market is not None:
            patch["primary_market"] = body.primary_market.strip()
        if patch:
            store.update("system_settings", "company_profile", patch)
        if body.default_approval_ttl_seconds is not None:
            ttl = max(60, min(86400 * 7, int(body.default_approval_ttl_seconds)))
            store.update("system_settings", "control_state", {"default_approval_ttl_seconds": ttl})
        platform.audit.record(principal.uid, "owner", "settings_updated", "system_settings", details=patch)
        return {"company_profile": store.get("system_settings", "company_profile")}

    # === Domain Collections (Projects, Bugs, Tests, Clients, Leads, Proposals) ===
    ALLOWED_DOMAIN_COLLECTIONS = {
        "projects": "PRJ",
        "bug_reports": "BUG",
        "test_results": "TST",
        "clients": "CLI",
        "leads": "LED",
        "proposals": "PRP",
        "invoices": "INV",
    }

    @app.get("/api/collections/{col_name}")
    def list_domain_collection(col_name: str, principal: Principal = Depends(require_owner)):
        if col_name not in ALLOWED_DOMAIN_COLLECTIONS:
            raise HTTPException(status_code=404, detail="Unsupported collection endpoint.")
        return {"items": store.list(col_name, limit=300)}

    @app.post("/api/collections/{col_name}")
    def create_domain_record(col_name: str, body: GenericRecordBody, principal: Principal = Depends(require_owner)):
        if col_name not in ALLOWED_DOMAIN_COLLECTIONS:
            raise HTTPException(status_code=404, detail="Unsupported collection endpoint.")
        prefix = ALLOWED_DOMAIN_COLLECTIONS[col_name]
        doc_id = gen_id(prefix)
        data = {k: v for k, v in body.data.items() if k not in {"id", "owner", "role", "is_owner"}}
        # Proposals created via CRM are strictly internal drafts unless approved & sent via ApprovalEngine.
        if col_name == "proposals":
            data["sent"] = False
            data.setdefault("status", "draft")
        rec = store.set(col_name, doc_id, data)
        platform.audit.record(principal.uid, "owner", f"{col_name}_created", doc_id)
        return {"item": rec}

    @app.patch("/api/collections/{col_name}/{doc_id}")
    def update_domain_record(col_name: str, doc_id: str, body: GenericRecordBody, principal: Principal = Depends(require_owner)):
        if col_name not in ALLOWED_DOMAIN_COLLECTIONS:
            raise HTTPException(status_code=404, detail="Unsupported collection endpoint.")
        if not store.get(col_name, doc_id):
            raise HTTPException(status_code=404, detail="Record not found.")
        data = {k: v for k, v in body.data.items() if k not in {"id", "sent", "owner", "role"}}
        rec = store.update(col_name, doc_id, data)
        platform.audit.record(principal.uid, "owner", f"{col_name}_updated", doc_id)
        return {"item": rec}

    # === Static SPA Frontend ===
    if FRONTEND_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        candidate = (FRONTEND_DIR / full_path).resolve()
        if full_path and candidate.is_file() and str(candidate).startswith(str(FRONTEND_DIR.resolve())):
            return FileResponse(str(candidate))
        index = FRONTEND_DIR / "index.html"
        if index.is_file():
            return FileResponse(str(index))
        return JSONResponse({"message": "Frontend not built yet."})

    return app


app = create_app()
