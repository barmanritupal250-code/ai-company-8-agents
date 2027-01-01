"""Modular execution handlers for each of the 8 specialized AI agents."""
from __future__ import annotations

from typing import Any

from backend.config import Settings
from backend.database import BaseStore, gen_id, now_iso
from backend.files.manager import FileManager
from backend.memory.manager import MemoryManager
from backend.models.manager import AIModelManager
from backend.reports.generator import ReportGenerator


def execute_agent_action(
    agent_id: str,
    action: str,
    scope: dict[str, Any],
    task_id: str,
    store: BaseStore,
    settings: Settings,
    models: AIModelManager,
    memory: MemoryManager,
    files: FileManager,
    reports: ReportGenerator,
    system_instructions: str,
) -> dict[str, Any]:
    """Run a single Owner-approved action for an agent, respecting feature flags and honest API status."""
    prompt = f"Approved Task {task_id} | Action: {action} | Scope: {scope}"
    model_resp = models.invoke(agent_id, system_instructions, prompt, task_id=task_id)
    live_mode = bool(model_resp.get("connected"))
    model_note = (
        f"Live response from {model_resp['provider']}/{model_resp['model']}"
        if live_mode
        else f"Offline structured execution ({model_resp.get('error', 'API unconfigured')})"
    )

    if agent_id == "ceo":
        rpt = reports.generate_daily_summary()
        return {"output": rpt["summary"], "report_id": rpt["id"], "model_status": model_note, "live_ai": live_mode}

    if agent_id == "idea":
        topic = scope.get("topic") or "SMB Workflow Automation"
        score = int(scope.get("score_override") or 82)
        summary = model_resp["text"] if live_mode else (
            f"Structured concept draft prepared for '{topic}' (offline template — connect AI provider for deep ideation). "
            "Includes problem statement, target persona, MVP scope, and unit-economics checklist."
        )
        rpt = reports.create(
            agent_id="idea",
            report_type="idea_report",
            title=f"Idea Evaluation: {topic}",
            summary=summary,
            payload={"topic": topic, "complexity": scope.get("complexity", "medium"), "estimated_mvp_weeks": 4, "internal_score": score},
            task_id=task_id,
            evidence_status="live_ai_draft" if live_mode else "offline_template",
        )
        memory.write("idea", "long_term", f"idea:{topic}", summary, tags=["idea", "opportunity"], source=task_id)
        return {"output": summary, "report_id": rpt["id"], "model_status": model_note, "live_ai": live_mode}

    if agent_id == "planner":
        project_name = scope.get("project_name") or "New Initiative"
        pid = gen_id("PRJ")
        store.set(
            "projects",
            pid,
            {
                "id": pid,
                "name": project_name,
                "stage": "planned",
                "owner_agent": "planner",
                "requirements": scope.get("requirements", ["Owner auth", "Approval workflow", "Audit logs", "Mobile responsive UI"]),
                "screens": scope.get("screens", ["Dashboard", "Detail View", "Approval Queue", "Settings"]),
                "architecture": "Unified FastAPI backend + Firestore 23 collections + Responsive SPA",
                "task_id": task_id,
                "created_at": now_iso(),
            },
        )
        summary = model_resp["text"] if live_mode else f"Project plan '{project_name}' created ({pid}) with architecture, screen list, and security checklist."
        rpt = reports.create("planner", "project_plan", f"Project Plan: {project_name}", summary, {"project_id": pid}, task_id=task_id)
        return {"output": summary, "project_id": pid, "report_id": rpt["id"], "model_status": model_note, "live_ai": live_mode}

    if agent_id == "developer":
        if action == "deploy":
            if not settings.enable_deployments:
                return {
                    "output": "DEPLOYMENT BLOCKED BY SAFETY FLAG: ENABLE_DEPLOYMENTS is false. Code artifact staged only; nothing was published.",
                    "deployed": False,
                    "model_status": model_note,
                    "live_ai": live_mode,
                }
            return {
                "output": "Deployment authorized and queued in safe mode (no external Cloud Run command executed by backend).",
                "deployed": False,
                "model_status": model_note,
                "live_ai": live_mode,
            }
        filename = scope.get("file_path") or f"builds/{task_id.lower()}.md"
        content = model_resp["text"] if live_mode else (
            f"# Sandboxed Artifact for {task_id}\n\n"
            f"- Action: `{action}`\n"
            f"- Scope: `{scope}`\n"
            f"- Status: Drafted inside sandbox. Requires Agent 5 QA and explicit Owner approval before deployment.\n"
        )
        fdoc = files.save_text_file(filename, content, owner_agent="developer", project_id=scope.get("project_id", ""))
        rpt = reports.create("developer", "build_submission", f"Build Artifact: {filename}", f"Saved sandboxed file {fdoc['id']} ({fdoc['size_bytes']} bytes). Ready for Agent 5 QA.", {"file_id": fdoc["id"]}, task_id=task_id)
        return {"output": f"Artifact saved to sandbox ({fdoc['path']}). Submitted for QA.", "file_id": fdoc["id"], "report_id": rpt["id"], "model_status": model_note, "live_ai": live_mode}

    if agent_id == "tester":
        suite = scope.get("suite") or "regression"
        tid = gen_id("TST")
        test_doc = store.set(
            "test_results",
            tid,
            {
                "id": tid,
                "suite": suite,
                "result": "NOT_RUN" if not scope.get("executed") else str(scope.get("result", "PASS")),
                "notes": "Structured QA task executed. Run automated pytest/unittest suite for live code assertions.",
                "task_id": task_id,
                "created_at": now_iso(),
            },
        )
        rpt = reports.create("tester", "qa_report", f"QA Check: {suite}", f"Recorded QA entry {tid} with status {test_doc['result']}.", {"test_id": tid}, task_id=task_id)
        return {"output": f"QA record {tid} logged ({test_doc['result']}).", "test_id": tid, "report_id": rpt["id"], "model_status": model_note, "live_ai": live_mode}

    if agent_id == "bughunter":
        title = scope.get("title") or "Investigated Runtime Issue"
        severity = scope.get("severity") or "medium"
        bid = gen_id("BUG")
        store.set(
            "bug_reports",
            bid,
            {
                "id": bid,
                "title": title,
                "severity": severity,
                "status": "open",
                "root_cause": scope.get("root_cause", "Requires log attachment or stack trace for automated triage."),
                "assigned_to": "developer",
                "reported_by": "bughunter",
                "task_id": task_id,
                "created_at": now_iso(),
            },
        )
        rpt = reports.create("bughunter", "bug_report", f"Bug Report: {title}", f"Filed {severity} bug {bid} assigned to Agent 4 (Developer).", {"bug_id": bid}, task_id=task_id)
        return {"output": f"Bug {bid} filed ({severity}) and routed to Developer.", "bug_id": bid, "report_id": rpt["id"], "model_status": model_note, "live_ai": live_mode}

    if agent_id == "sales":
        if action == "send_external":
            if not settings.enable_external_comms:
                return {
                    "output": "EXTERNAL SEND BLOCKED BY SAFETY FLAG: ENABLE_EXTERNAL_COMMS is false. Message kept strictly in drafts.",
                    "sent": False,
                    "model_status": model_note,
                    "live_ai": live_mode,
                }
        client_name = scope.get("client") or "Prospective Client"
        prid = gen_id("PRP")
        draft_body = model_resp["text"] if live_mode else (
            f"Proposal Draft for {client_name}\n"
            f"- Scope: {scope.get('offering', 'Custom AI/Web Platform')}\n"
            f"- Status: INTERNAL DRAFT ONLY — NOT SENT. Requires Owner review & approval before outreach.\n"
        )
        store.set(
            "proposals",
            prid,
            {
                "id": prid,
                "client_name": client_name,
                "title": f"Proposal: {client_name}",
                "status": "draft",
                "amount_usd": float(scope.get("amount_usd") or 0.0),
                "body": draft_body,
                "sent": False,
                "task_id": task_id,
                "created_at": now_iso(),
            },
        )
        rpt = reports.create("sales", "sales_draft", f"Proposal Draft: {client_name}", draft_body, {"proposal_id": prid}, task_id=task_id)
        return {"output": f"Draft proposal {prid} saved locally (NOT sent externally).", "proposal_id": prid, "report_id": rpt["id"], "model_status": model_note, "live_ai": live_mode}

    if agent_id == "research":
        topic = scope.get("topic") or "Market Opportunity"
        summary = model_resp["text"] if live_mode else (
            f"Market research framework created for '{topic}'. "
            "No live web/API source is connected, so NO market statistics have been invented. "
            "Attach verified sources, research dates, and confidence levels before acting."
        )
        rpt = reports.create(
            agent_id="research",
            report_type="market_research",
            title=f"Market Research Brief: {topic}",
            summary=summary,
            payload={
                "topic": topic,
                "region": scope.get("region", "India & Global"),
                "sources": [],
                "research_date": now_iso()[:10],
                "confidence": "unverified_template",
            },
            task_id=task_id,
            evidence_status="requires_live_source",
        )
        memory.write("research", "long_term", f"research:{topic}", summary, tags=["market", "needs_source"], source=task_id)
        return {"output": summary, "report_id": rpt["id"], "evidence_status": "requires_live_source", "model_status": model_note, "live_ai": live_mode}

    return {"output": f"No specialized handler for {agent_id}/{action}.", "model_status": model_note, "live_ai": live_mode}
