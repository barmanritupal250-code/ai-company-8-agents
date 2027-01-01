"""Comprehensive automated tests for the 8-Agent AI Company Platform.

Covers auth, RBAC, agent registration, strict approval invariants, CEO gate,
scope binding, expiry, emergency stop, budget caps, honest AI/market status,
file traversal security, audit logging, and backup snapshots.
"""
from __future__ import annotations

import asyncio
import json
import tempfile
import time
import unittest
from pathlib import Path

from backend.agents.orchestrator import CompanyPlatform
from backend.approval.engine import Denied
from backend.auth.service import AuthError, AuthService
from backend.budget.controller import BudgetExceeded
from backend.config import Settings
from backend.database import COLLECTIONS, LocalStore
from backend.main import create_app


def _make_env(tmp_dir: str, cloud_run: bool = False) -> tuple[Settings, LocalStore, CompanyPlatform]:
    base = Path(tmp_dir)
    settings = Settings(
        app_env="production" if cloud_run else "local_dev",
        is_cloud_run=cloud_run,
        database_backend="local",
        local_db_path=base / "db.json",
        backup_dir=base / "backups",
        workspace_files_dir=base / "files",
        auth_mode="google" if cloud_run else "local_dev",
        owner_uid="owner-test-01",
        owner_email="owner@test.local",
        owner_name="Test Owner",
        local_session_secret="test-secret-key-32-bytes-minimum!!",
        gemini_api_key="",
        openai_api_key="",
        anthropic_api_key="",
        monthly_budget_limit_usd=10.0,
        daily_budget_limit_usd=2.0,
        enable_external_comms=False,
        enable_deployments=False,
        enable_payments=False,
    )
    store = LocalStore(path=settings.local_db_path)
    platform = CompanyPlatform(store, settings)
    return settings, store, platform


async def _asgi_request(app, method: str, path: str, headers: dict | None = None, body: dict | None = None):
    raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
    req_headers = [(b"host", b"testserver")]
    if body is not None:
        req_headers.append((b"content-type", b"application/json"))
        req_headers.append((b"content-length", str(len(raw_body)).encode()))
    for k, v in (headers or {}).items():
        req_headers.append((k.lower().encode(), v.encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path.split("?")[0],
        "raw_path": path.split("?")[0].encode(),
        "query_string": (path.split("?", 1)[1] if "?" in path else "").encode(),
        "headers": req_headers,
    }
    sent = False
    done = asyncio.Event()
    status = 500
    resp_headers = {}
    chunks = []

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        await done.wait()
        return {"type": "http.disconnect"}

    async def send(msg):
        nonlocal status
        if msg["type"] == "http.response.start":
            status = msg["status"]
            for k, v in msg.get("headers", []):
                resp_headers[k.decode().lower()] = v.decode()
        elif msg["type"] == "http.response.body":
            chunks.append(msg.get("body", b""))
            if not msg.get("more_body", False):
                done.set()

    await app(scope, receive, send)
    data = b"".join(chunks).decode("utf-8")
    try:
        parsed = json.loads(data)
    except Exception:
        parsed = data
    return status, resp_headers, parsed


class TestAICompanyPlatform(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.settings, self.store, self.platform = _make_env(self._tmp.name)
        self.auth = AuthService(self.settings)

    def tearDown(self):
        self._tmp.cleanup()

    def test_all_8_agents_and_23_collections_registered(self):
        agents = self.platform.list_agents_enriched()
        self.assertEqual(len(agents), 8)
        ids = {a["id"] for a in agents}
        self.assertEqual(ids, {"ceo", "idea", "planner", "developer", "tester", "bughunter", "sales", "research"})
        stats = self.store.collection_stats()
        self.assertEqual(len(stats), 23)
        self.assertEqual(set(stats.keys()), set(COLLECTIONS))

    def test_owner_auth_and_agent_token_separation(self):
        owner_tok = self.auth.issue_local_owner_token()
        owner_p = self.auth.verify_bearer(f"Bearer {owner_tok}")
        self.assertTrue(owner_p.is_owner)
        self.auth.require_owner(owner_p)

        agent_tok = self.auth.issue_agent_token("developer")
        agent_p = self.auth.verify_bearer(f"Bearer {agent_tok}")
        self.assertFalse(agent_p.is_owner)
        with self.assertRaises(AuthError):
            self.auth.require_owner(agent_p)

        with self.assertRaises(AuthError):
            self.auth.verify_bearer("Bearer local.tampered.sig")

    def test_cloud_run_forbids_local_dev_auth(self):
        bad = Settings(is_cloud_run=True, auth_mode="local_dev")
        with self.assertRaises(RuntimeError):
            bad.validate()

    def test_strict_approval_workflow_and_single_use(self):
        t = self.platform.approval.request_task("idea", "generate_idea", "New idea", {"topic": "Invoices"})
        self.assertEqual(t["status"], "with_ceo")

        # Cannot skip CEO gate!
        with self.assertRaises(Denied):
            self.platform.approval.decide("owner-test-01", True, t["id"], "approve")

        # Non-CEO cannot forward!
        with self.assertRaises(Denied):
            self.platform.approval.ceo_forward("idea", t["id"])

        self.platform.approval.ceo_forward("ceo", t["id"], "Looks safe")

        # Agent cannot self-approve!
        with self.assertRaises(Denied):
            self.platform.approval.decide("idea", False, t["id"], "approve")

        res = self.platform.approval.decide("owner-test-01", True, t["id"], "approve", ttl_seconds=60)
        aid = res["approval"]["id"]
        self.assertTrue(aid.startswith("A-"))

        # Execution succeeds once
        exec_res = self.platform.execute_approved_task(t["id"], aid)
        self.assertEqual(exec_res["task"]["status"], "completed")

        # Replay strictly denied!
        with self.assertRaises(Denied):
            self.platform.approval.authorize_execution("idea", t["id"], aid, "generate_idea", {"topic": "Invoices"})

    def test_scope_agent_action_binding(self):
        t = self.platform.approval.request_task("developer", "build", "Build app", {"repo": "alpha"})
        self.platform.approval.ceo_forward("ceo", t["id"])
        aid = self.platform.approval.decide("owner-test-01", True, t["id"], "approve")["approval"]["id"]

        with self.assertRaises(Denied):
            self.platform.approval.authorize_execution("tester", t["id"], aid, "build", {"repo": "alpha"})
        with self.assertRaises(Denied):
            self.platform.approval.authorize_execution("developer", t["id"], aid, "deploy", {"repo": "alpha"})
        with self.assertRaises(Denied):
            self.platform.approval.authorize_execution("developer", t["id"], aid, "build", {"repo": "beta"})

    def test_approval_expiry(self):
        fake_now = [1000.0]
        self.platform.approval.clock = lambda: fake_now[0]
        t = self.platform.approval.request_task("planner", "plan", "Plan v1", {"name": "v1"})
        self.platform.approval.ceo_forward("ceo", t["id"])
        aid = self.platform.approval.decide("owner-test-01", True, t["id"], "approve", ttl_seconds=30)["approval"]["id"]
        fake_now[0] = 1031.0
        with self.assertRaises(Denied):
            self.platform.approval.authorize_execution("planner", t["id"], aid, "plan", {"name": "v1"})

    def test_rejection_and_changes_workflow(self):
        t = self.platform.approval.request_task("sales", "draft", "Draft pitch", {"client": "Acme"})
        self.platform.approval.ceo_forward("ceo", t["id"])
        out = self.platform.approval.decide("owner-test-01", True, t["id"], "reject", owner_notes="Not aligned")
        self.assertIsNone(out["approval"])
        self.assertEqual(out["task"]["status"], "rejected")

    def test_forbidden_actions_and_external_gates(self):
        # Permanently forbidden actions
        with self.assertRaises(Denied):
            self.platform.approval.request_task("ceo", "approve_task", "Try self approve", {})
        with self.assertRaises(Denied):
            self.platform.approval.request_task("research", "deploy", "Research tries deploy", {})
        with self.assertRaises(Denied):
            self.platform.approval.request_task("sales", "modify_permissions", "Escalate", {})

        # Even if Owner approves, ENABLE_DEPLOYMENTS=false blocks deployment
        t_dep = self.platform.approval.request_task("developer", "deploy", "Deploy test", {"env": "prod"})
        self.platform.approval.ceo_forward("ceo", t_dep["id"])
        aid_dep = self.platform.approval.decide("owner-test-01", True, t_dep["id"], "approve")["approval"]["id"]
        res_dep = self.platform.execute_approved_task(t_dep["id"], aid_dep)
        self.assertFalse(res_dep["result"]["deployed"])

        # Even if Owner approves, ENABLE_EXTERNAL_COMMS=false blocks sending email
        t_msg = self.platform.approval.request_task("sales", "send_external", "Email test", {"to": "a@b.com"})
        self.platform.approval.ceo_forward("ceo", t_msg["id"])
        aid_msg = self.platform.approval.decide("owner-test-01", True, t_msg["id"], "approve")["approval"]["id"]
        res_msg = self.platform.execute_approved_task(t_msg["id"], aid_msg)
        self.assertFalse(res_msg["result"]["sent"])

    def test_emergency_stop_revokes_approvals_permanently(self):
        t = self.platform.approval.request_task("idea", "research", "Market check", {"area": "edtech"})
        self.platform.approval.ceo_forward("ceo", t["id"])
        aid = self.platform.approval.decide("owner-test-01", True, t["id"], "approve")["approval"]["id"]

        stop_res = self.platform.approval.emergency_stop("owner-test-01", True, "Security drill")
        self.assertGreaterEqual(stop_res["invalidated_approvals"], 1)

        # Resume does NOT revive revoked approvals!
        self.platform.approval.resume_system("owner-test-01", True)
        with self.assertRaises(Denied):
            self.platform.approval.authorize_execution("idea", t["id"], aid, "research", {"area": "edtech"})

    def test_honest_ai_and_market_research_no_fabrication(self):
        mcfg = self.platform.models.get_config()
        self.assertFalse(mcfg["any_live_provider"])
        self.assertNotIn("sk-", json.dumps(mcfg))

        t = self.platform.approval.request_task("research", "research", "India Billing Apps", {"topic": "Billing"})
        self.platform.approval.ceo_forward("ceo", t["id"])
        aid = self.platform.approval.decide("owner-test-01", True, t["id"], "approve")["approval"]["id"]
        res = self.platform.execute_approved_task(t["id"], aid)
        self.assertEqual(res["result"]["evidence_status"], "requires_live_source")
        self.assertFalse(res["result"]["live_ai"])

    def test_budget_hard_stop(self):
        self.platform.budget.update_config("owner-test-01", monthly_limit_usd=5.0, daily_limit_usd=1.0, hard_stop_enabled=True)
        with self.assertRaises(BudgetExceeded):
            self.platform.budget.check_allowed("developer", 1.50)

    def test_file_manager_blocks_path_traversal(self):
        with self.assertRaises(ValueError):
            self.platform.files.save_text_file("../../etc/passwd", "nope", "developer")

    def test_backup_snapshot_and_audit_logs(self):
        snap = self.platform.backup.create_snapshot("owner-test-01")
        self.assertEqual(snap["collections"], 23)
        self.assertEqual(len(snap["sha256"]), 64)
        logs = self.platform.audit.list_recent(limit=50)
        self.assertTrue(any(l["event"] == "backup_created" for l in logs))

    def test_http_api_rbac_and_headers(self):
        app = create_app(custom_settings=self.settings, custom_store=self.store)

        async def run_checks():
            # Health is public + has security headers
            st, hdrs, data = await _asgi_request(app, "GET", "/api/health")
            self.assertEqual(st, 200)
            self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
            self.assertEqual(hdrs.get("x-frame-options"), "DENY")
            self.assertEqual(data["agents"], 8)

            # Unauthenticated access rejected
            st, _, _ = await _asgi_request(app, "GET", "/api/dashboard/overview")
            self.assertEqual(st, 401)

            # Local owner login works
            st, _, login = await _asgi_request(app, "POST", "/api/auth/local-login")
            self.assertEqual(st, 200)
            owner_hdr = {"Authorization": f"Bearer {login['token']}"}

            # Owner overview works
            st, _, ov = await _asgi_request(app, "GET", "/api/dashboard/overview", headers=owner_hdr)
            self.assertEqual(st, 200)
            self.assertEqual(ov["kpis"]["total_agents"], 8)

            # Agent token strictly forbidden on Owner endpoints
            agent_tok = app.state.auth.issue_agent_token("sales")
            agent_hdr = {"Authorization": f"Bearer {agent_tok}"}
            st, _, _ = await _asgi_request(app, "POST", "/api/control/emergency-stop", headers=agent_hdr, body={"reason": "hijack"})
            self.assertEqual(st, 403)
            st, _, _ = await _asgi_request(app, "PUT", "/api/agents/sales/permissions", headers=agent_hdr, body={"allowed_actions": ["deploy"]})
            self.assertEqual(st, 403)

            # Frontend SPA HTML served cleanly
            st, _, html = await _asgi_request(app, "GET", "/")
            self.assertEqual(st, 200)
            self.assertIn("AI Company Command Center", html)

            # Audit log captured the blocked hijacks!
            st, _, logs = await _asgi_request(app, "GET", "/api/logs?severity=critical", headers=owner_hdr)
            self.assertEqual(st, 200)
            self.assertTrue(any(l["event"] == "owner_endpoint_blocked" for l in logs["logs"]))

        asyncio.run(run_checks())


if __name__ == "__main__":
    unittest.main()
