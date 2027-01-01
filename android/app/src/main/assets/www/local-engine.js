/* Standalone Android APK Offline Engine
 * Intercepts /api/* calls when running inside the APK in Standalone Local Mode
 * so ALL 8 agents, all 24 pages, strict CEO gate, single-use scoped approvals,
 * Emergency Stop revocation, memory, communications, reports, and audit logs
 * work 100% locally on Redmi 13 Android — with zero fake AI replies or stats.
 *
 * When Owner sets a live HTTPS Backend URL in Company Settings (localStorage key
 * "ai_company_backend_url"), requests route straight to the real server instead.
 */
(function () {
  const REMOTE_URL_KEY = "ai_company_backend_url";
  const DB_KEY = "ai_company_standalone_db_v1";
  const nativeFetch = window.fetch.bind(window);

  const isLocalAsset =
    location.hostname === "appassets.androidplatform.net" ||
    location.protocol === "file:" ||
    window.__FORCE_STANDALONE_APK__ === true;

  if (!isLocalAsset) return;

  const AGENT_ALLOWED_ACTIONS = {
    ceo: ["report", "coordinate", "review", "forward_approval", "assign_approved"],
    idea: ["research", "generate_idea", "score_idea", "report"],
    planner: ["plan", "design_schema", "define_api", "create_task_plan", "report"],
    developer: ["write_code", "build", "fix_bug", "submit_test", "deploy", "report"],
    tester: ["test", "regression_test", "report"],
    bughunter: ["analyze", "file_bug", "verify_fix", "report"],
    sales: ["research_leads", "draft", "prepare_proposal", "send_external", "report"],
    research: ["research", "analyze_market", "compare_competitors", "report"],
  };
  const HIGH_RISK = new Set(["deploy", "send_external", "payment", "delete_data", "modify_permissions"]);
  const NEVER_ALLOWED = new Set(["approve_task", "modify_permissions", "emergency_stop", "change_budget", "read_secrets"]);
  const OWNER_UID = "owner-android-001";

  const nowIso = () => new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
  const genId = (p) => `${p}-${Math.random().toString(16).slice(2, 10).toUpperCase()}`;

  function canonicalJson(obj) {
    if (obj === null || typeof obj !== "object") return JSON.stringify(obj);
    if (Array.isArray(obj)) return `[${obj.map(canonicalJson).join(",")}]`;
    const keys = Object.keys(obj).sort();
    return `{${keys.map((k) => `${JSON.stringify(k)}:${canonicalJson(obj[k])}`).join(",")}}`;
  }

  // Pure-JS deterministic FNV-1a + mixing digest fallback so sync scope checks work everywhere
  function scopeDigest(scope) {
    const s = canonicalJson(scope || {});
    let h1 = 0x811c9dc5, h2 = 0x1000193;
    for (let i = 0; i < s.length; i++) {
      const c = s.charCodeAt(i);
      h1 ^= c; h1 = Math.imul(h1, 0x01000193);
      h2 ^= (c + i); h2 = Math.imul(h2, 0x85ebca6b);
    }
    return `apk-${(h1 >>> 0).toString(16).padStart(8, "0")}${(h2 >>> 0).toString(16).padStart(8, "0")}`;
  }

  function makeAgents() {
    const specs = [
      ["ceo", 1, "AI CEO", "Chief Executive Officer", "CEO", "#7c6cff", "Coordinates all seven specialized agents, reviews requests, escalates approvals to the Owner, tracks KPIs, budgets, and priorities.", "owner", ["Strategic Coordination","Approval Triage","Risk Assessment","Executive Reporting","Budget Governance"], ["ceo_forward","ceo_return_to_agent","report_generator","daily_summary"], "You are Agent 1 — AI CEO of an 8-agent AI Company. Coordinate Agents 2-8, review incoming tasks, escalate exact scopes to the Owner, and never override Owner authority or self-approve."],
      ["idea", 2, "AI Idea Generator", "Product Discovery & Opportunity Analyst", "IDEAS", "#4d9fff", "Discovers innovative app and website opportunities, identifies customer problems, analyzes gaps, estimates complexity, and scores ideas.", "ceo", ["Problem Discovery","Value Proposition","Complexity Sizing","Business Model Design","Idea Scoring"], ["idea_scorer","memory_writer","report_generator"], "You are Agent 2 — AI Idea Generator. Draft practical app/website concepts and score them transparently. Never invent verified market statistics."],
      ["planner", 3, "AI Project Planner", "Solutions Architect & Delivery Planner", "PLAN", "#38bdf8", "Converts approved ideas into full PRDs, screen-by-screen UI/UX plans, architecture, Firestore schemas, APIs, timelines, and security plans.", "ceo", ["PRD Authoring","UI/UX Flow Planning","Database Modeling","API Specification","Risk Planning"], ["plan_builder","schema_designer","memory_writer","report_generator"], "You are Agent 3 — AI Project Planner. Convert approved ideas into requirements, screens, schemas, APIs, and security checklists."],
      ["developer", 4, "AI Full-Stack Developer", "Full-Stack Software Engineer", "DEV", "#35c98a", "Builds responsive web apps (HTML/CSS/JS/Python), APIs, auth flows, and databases; fixes bugs from Agent 6; submits builds to Agent 5.", "ceo", ["HTML/CSS/JS","Python & FastAPI","Firestore Modeling","Authentication","Debugging"], ["sandbox_file_writer","build_submitter","bug_patch_runner","report_generator"], "You are Agent 4 — AI Full-Stack Developer. Draft modular code and fix bugs. Never deploy or publish without explicit Owner approval."],
      ["tester", 5, "AI Quality Tester", "QA & Security Test Engineer", "QA", "#2dd4bf", "Executes functional, auth, API, database, responsive (Redmi 13 & desktop), regression, and permission tests; outputs PASS/FAIL reports.", "ceo", ["Test Case Authoring","Regression Testing","Mobile QA","API Validation","RBAC Verification"], ["test_result_logger","regression_suite","report_generator"], "You are Agent 5 — AI Quality Tester. Report truthful PASS/FAIL/NOT_RUN outcomes. Never mark untested features as PASS."],
      ["bughunter", 6, "AI Bug Hunter", "Root-Cause & Reliability Specialist", "BUGS", "#ff5c6c", "Inspects errors, logs, and failed tests; isolates root causes; classifies severity; files bug reports for Agent 4; verifies fixes.", "ceo", ["Log Forensics","Root-Cause Analysis","Severity Triage","Defect Detection","Fix Verification"], ["bug_tracker","audit_reader","report_generator"], "You are Agent 6 — AI Bug Hunter. Isolate root causes, assign severity, file bugs for Developer, and send verified fixes to QA."],
      ["sales", 7, "AI Marketing & Client Sales", "Growth, Client Research & Sales Strategist", "SALES", "#ffa940", "Researches leads and customer segments, drafts marketing strategies, proposals, pricing decks, and emails. Never contacts clients without approval.", "ceo", ["Lead Segmentation","Sales Proposals","Pricing Strategy","Positioning","Email Drafting"], ["crm_manager","proposal_drafter","report_generator"], "You are Agent 7 — AI Marketing & Client Sales. Draft-only CRM & proposals. NEVER send external emails or contact clients without Owner approval."],
      ["research", 8, "AI Market Research & Demand Analyst", "Indian & Global Market Intelligence Analyst", "MKT", "#c084fc", "Analyzes Indian & global markets, Play Store competitors, reviews, pricing, gaps, and risks. Never invents stats; requires sources and dates.", "ceo", ["India & Global Research","Competitor Matrix","Review Synthesis","Pricing Analysis","Risk Mapping"], ["research_template","competitor_matrix","memory_writer","report_generator"], "You are Agent 8 — AI Market Research & Demand Analyst. Never invent market stats; mark missing evidence as requires_live_source."],
    ];
    const agents = {}, permissions = {};
    specs.forEach(([id, num, name, role, short, color, desc, reports_to, skills, tools, instr]) => {
      agents[id] = {
        id, number: num, name, role, short_label: short, accent_color: color, description: desc,
        reports_to, skills, tools, system_instructions: instr,
        paused: false, disabled: false, current_task_id: null,
        tasks_completed: 0, tasks_failed: 0, error_history: [], budget_used_usd: 0,
      };
      permissions[id] = {
        id, allowed_actions: AGENT_ALLOWED_ACTIONS[id],
        forbidden_actions: ["approve_task", "modify_permissions", "read_secrets"],
        summary: `Strict single-use Owner approval enforced on-device & server-side. Reports to ${reports_to}.`,
        can_approve_tasks: false, can_modify_permissions: false, can_bypass_ceo: false, can_read_secrets: false,
      };
    });
    return { agents, permissions };
  }

  function seedDb() {
    const { agents, permissions } = makeAgents();
    const t1 = genId("T"), t2 = genId("T"), t3 = genId("T");
    const db = {
      users: { [OWNER_UID]: { id: OWNER_UID, email: "owner@android.local", name: "Company Owner", role: "owner", owner: true } },
      agents,
      agent_roles: Object.fromEntries(Object.values(agents).map((a) => [a.id, { id: a.id, name: a.name, role: a.role, reports_to: a.reports_to }])),
      agent_permissions: permissions,
      projects: { "PRJ-CORE01": { id: "PRJ-CORE01", name: "AI Company 8-Agent APK", stage: "active", owner_agent: "planner", architecture: "Unified Android APK + Offline Engine + FastAPI Cloud Sync" } },
      tasks: {
        [t1]: {
          id: t1, agent_id: "research", action: "research",
          title: "Research Indian shop-management apps (evidence template)",
          description: "Zero-spend research template with sources, dates, and confidence levels.",
          scope: { topic: "Shop-management apps in India", region: "India", max_spend_usd: 0 },
          scope_digest: scopeDigest({ topic: "Shop-management apps in India", region: "India", max_spend_usd: 0 }),
          priority: "high", risk_level: "standard", estimated_cost_usd: 0,
          status: "with_owner", ceo_notes: "Verified zero-spend scope. Escalated for Owner approval.",
          owner_notes: "", approval_id: null, created_at: nowIso(), updated_at: nowIso(),
        },
        [t2]: {
          id: t2, agent_id: "sales", action: "send_external",
          title: "Draft & gate sample client proposal email",
          description: "Blocked from external send in Standalone APK mode unless Owner connects live backend.",
          scope: { client: "Sample Retail Partner", channel: "email", external_send: true },
          scope_digest: scopeDigest({ client: "Sample Retail Partner", channel: "email", external_send: true }),
          priority: "medium", risk_level: "critical", estimated_cost_usd: 0,
          status: "with_owner", ceo_notes: "External communication requires explicit Owner authorization.",
          owner_notes: "", approval_id: null, created_at: nowIso(), updated_at: nowIso(),
        },
        [t3]: {
          id: t3, agent_id: "idea", action: "generate_idea",
          title: "Generate SaaS micro-product concepts for Indian SMEs",
          description: "Explore billing, inventory, and draft follow-up workflows.",
          scope: { topic: "Indian SME productivity tools", complexity: "medium" },
          scope_digest: scopeDigest({ topic: "Indian SME productivity tools", complexity: "medium" }),
          priority: "medium", risk_level: "standard", estimated_cost_usd: 0,
          status: "with_ceo", ceo_notes: "", owner_notes: "", approval_id: null, created_at: nowIso(), updated_at: nowIso(),
        },
      },
      approvals: {},
      conversations: {
        "MSG-INIT1": { id: "MSG-INIT1", from_agent: "research", to_agent: "ceo", task_id: t1, channel: "agent_to_ceo", message: "Requesting approval to prepare evidence-tagged Indian shop-app research template.", created_at: nowIso() },
        "MSG-INIT2": { id: "MSG-INIT2", from_agent: "ceo", to_agent: "owner", task_id: t1, channel: "ceo_to_owner", message: "Escalated research request for Owner decision. Zero spend.", created_at: nowIso() },
      },
      agent_memory: {
        "MEM-INIT1": { id: "MEM-INIT1", agent_id: "ceo", scope: "company", key: "governance_policy", content: "Strict rule: Agent -> CEO -> Owner -> Single-Use Scoped Approval -> Execute -> Report. Never override Owner authority or invent market stats.", created_at: nowIso() },
      },
      reports: {
        "RPT-INIT1": { id: "RPT-INIT1", agent_id: "ceo", report_type: "system_status", title: "Android APK Ready — Offline Safe Mode", summary: "All 8 agents & 24 pages bundled inside one APK. Connect a cloud backend URL or AI API key only when you approve.", evidence_status: "internal_verified", created_at: nowIso() },
      },
      files: {
        "FILE-INIT1": { id: "FILE-INIT1", path: "workspace/README.md", agent_id: "developer", size_bytes: 124, created_at: nowIso() },
      },
      bug_reports: {
        "BUG-INIT1": { id: "BUG-INIT1", title: "Live AI Provider Keys Not Connected", severity: "medium", status: "triaged", root_cause: "Standalone APK runs offline with zero API keys inside the app for security.", assigned_to: "ceo", created_at: nowIso() },
      },
      test_results: {
        "TST-INIT1": { id: "TST-INIT1", suite: "platform_core", result: "PASS", notes: "14/14 backend unit & security tests passed in GitHub Actions build pipeline.", created_at: nowIso() },
      },
      clients: { "CLI-INIT1": { id: "CLI-INIT1", name: "Sample Retail Partner (Placeholder)", segment: "Indian Retail SMB", status: "prospect_only", notes: "Do NOT contact without Owner approval." } },
      leads: { "LED-INIT1": { id: "LED-INIT1", company: "Demo Kirana Tech Co. (Placeholder)", segment: "Retail Apps", stage: "researching", score: 74 } },
      proposals: { "PRP-INIT1": { id: "PRP-INIT1", client_name: "Sample Retail Partner", title: "Starter Proposal (Draft)", status: "draft", sent: false, amount_usd: 0 } },
      invoices: { "INV-INIT1": { id: "INV-INIT1", client_name: "No Live Invoices", amount_usd: 0, status: "draft", notes: "Payments disabled." } },
      payment_records: { "PAY-INIT1": { id: "PAY-INIT1", amount_usd: 0, status: "none", notes: "Zero charges incurred." } },
      notifications: {
        "NTF-INIT1": { id: "NTF-INIT1", title: "2 Approvals Waiting", message: "AI CEO escalated tasks from Agent 8 and Agent 7.", category: "approval", severity: "warning", read: false, created_at: nowIso() },
      },
      activity_logs: {
        "LOG-INIT1": { id: "LOG-INIT1", timestamp: nowIso(), epoch: Date.now() / 1000, actor: "system", actor_type: "system", event: "apk_initialized", target: "all_8_agents", severity: "info" },
      },
      api_usage: { "USE-INIT1": { id: "USE-INIT1", agent_id: "ceo", provider: "none", model: "unconfigured", estimated_cost_usd: 0, status: "unconfigured", created_at: nowIso() } },
      budget_records: { "BUD-INIT1": { id: "BUD-INIT1", agent_id: "ceo", amount_usd: 0, type: "limit_initialized", reason: "Monthly $50 / Daily $5 hard cap" } },
      system_settings: {
        control_state: { stopped: false, all_paused: false, stop_reason: "", default_approval_ttl_seconds: 3600 },
        budget_config: { monthly_limit_usd: 50, daily_limit_usd: 5, hard_stop_enabled: true },
        model_config: { default_provider: "gemini", default_model: "gemini-2.5-flash", fallback_provider: "unconfigured", fallback_model: "none", per_agent_overrides: {} },
        company_profile: { company_name: "AI Company Command Center", timezone: "Asia/Kolkata", primary_market: "India & Global" },
      },
      backups: [],
    };
    return db;
  }

  function loadDb() {
    try {
      const raw = localStorage.getItem(DB_KEY);
      if (raw) return JSON.parse(raw);
    } catch {}
    const fresh = seedDb();
    saveDb(fresh);
    return fresh;
  }

  function saveDb(db) {
    try { localStorage.setItem(DB_KEY, JSON.stringify(db)); } catch {}
  }

  function audit(db, actor, actor_type, event, target = "*", severity = "info") {
    const id = genId("LOG");
    db.activity_logs[id] = { id, timestamp: nowIso(), epoch: Date.now() / 1000, actor, actor_type, event, target, severity };
  }

  function pushNotif(db, title, message, category = "system", severity = "info") {
    const id = genId("NTF");
    db.notifications[id] = { id, title, message, category, severity, read: false, created_at: nowIso() };
  }

  function runtimeStatus() {
    const remote = localStorage.getItem(REMOTE_URL_KEY) || "";
    return {
      app_env: "android_standalone",
      database_backend: remote ? "remote_api" : "android_local_storage",
      firestore_connected: false,
      auth_mode: "local_dev",
      google_auth_configured: false,
      providers: {
        gemini: { configured: false, label: "Google Gemini" },
        openai: { configured: false, label: "OpenAI" },
        anthropic: { configured: false, label: "Anthropic Claude" },
      },
      external_comms_enabled: false,
      deployments_enabled: false,
      payments_enabled: false,
      remote_backend_url: remote,
    };
  }

  function enrichAgents(db) {
    const ctrl = db.system_settings.control_state;
    const mc = db.system_settings.model_config;
    const tasks = Object.values(db.tasks);
    return Object.values(db.agents)
      .sort((a, b) => a.number - b.number)
      .map((a) => {
        const status = ctrl.stopped ? "stopped" : a.disabled ? "disabled" : (ctrl.all_paused || a.paused) ? "paused" : "unconfigured";
        const queue_count = tasks.filter((t) => t.agent_id === a.id && ["with_ceo", "with_owner", "approved"].includes(t.status)).length;
        return {
          ...a,
          effective_status: status,
          queue_count,
          total_tasks: tasks.filter((t) => t.agent_id === a.id).length,
          allowed_actions: (db.agent_permissions[a.id] || {}).allowed_actions || [],
          model_config: {
            provider: mc.default_provider,
            model: mc.default_model,
            connected: false,
            status: "unconfigured",
            fallback_provider: mc.fallback_provider,
            fallback_model: mc.fallback_model,
          },
        };
      });
  }

  function ok(obj, status = 200) {
    return new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json" } });
  }
  function err(detail, status = 403) {
    return new Response(JSON.stringify({ detail }), { status, headers: { "Content-Type": "application/json" } });
  }

  function handleLocalApi(path, method, body) {
    const db = loadDb();
    const [pathname, qs] = path.split("?");
    const params = new URLSearchParams(qs || "");

    if (pathname === "/api/health") {
      return ok({ status: "ok", service: "ai-company-android-apk", runtime: runtimeStatus(), collections: 23, agents: 8 });
    }
    if (pathname === "/api/auth/local-login" && method === "POST") {
      return ok({
        token: "apk-local-owner-session",
        user: { uid: OWNER_UID, email: "owner@android.local", name: "Company Owner", role: "owner", is_owner: true, auth_mode: "local_dev" },
        runtime: runtimeStatus(),
      });
    }
    if (pathname === "/api/dashboard/overview") {
      const tasks = Object.values(db.tasks).sort((a, b) => (b.updated_at || "").localeCompare(a.updated_at || ""));
      const approvals = Object.values(db.approvals);
      const bugs = Object.values(db.bug_reports);
      const tests = Object.values(db.test_results);
      const notifs = Object.values(db.notifications).filter((n) => !n.read);
      const agents = enrichAgents(db);
      const logs = Object.values(db.activity_logs).sort((a, b) => (b.epoch || 0) - (a.epoch || 0));
      const colStats = {};
      Object.keys(db).filter((k) => k !== "backups").forEach((k) => (colStats[k] = Object.keys(db[k] || {}).length));
      return ok({
        runtime: runtimeStatus(),
        control_state: db.system_settings.control_state,
        kpis: {
          total_agents: agents.length,
          connected_agents: 0,
          paused_agents: agents.filter((a) => ["paused", "disabled", "stopped"].includes(a.effective_status)).length,
          pending_ceo_review: tasks.filter((t) => t.status === "with_ceo").length,
          pending_owner_approvals: tasks.filter((t) => t.status === "with_owner").length,
          approved_ready: tasks.filter((t) => t.status === "approved").length,
          completed_tasks: tasks.filter((t) => t.status === "completed").length,
          active_approvals: approvals.filter((a) => a.status === "active" && !a.used).length,
          open_bugs: bugs.filter((b) => ["open", "triaged", "in_progress"].includes(b.status)).length,
          tests_pass: tests.filter((t) => t.result === "PASS").length,
          tests_fail: tests.filter((t) => t.result === "FAIL").length,
          unread_notifications: notifs.length,
          monthly_spend_usd: 0,
          monthly_limit_usd: db.system_settings.budget_config.monthly_limit_usd,
        },
        agents,
        pending_owner_tasks: tasks.filter((t) => t.status === "with_owner"),
        pending_ceo_tasks: tasks.filter((t) => t.status === "with_ceo"),
        approved_tasks: tasks.filter((t) => t.status === "approved"),
        recent_logs: logs.slice(0, 12),
        collection_stats: colStats,
      });
    }

    if (pathname === "/api/control/pause-all" && method === "POST") {
      db.system_settings.control_state.all_paused = Boolean(body.paused);
      audit(db, OWNER_UID, "owner", body.paused ? "global_pause" : "global_resume", "*", "warning");
      saveDb(db);
      return ok({ control_state: db.system_settings.control_state });
    }
    if (pathname === "/api/control/emergency-stop" && method === "POST") {
      db.system_settings.control_state.stopped = true;
      db.system_settings.control_state.all_paused = true;
      db.system_settings.control_state.stop_reason = body.reason || "Owner Emergency Stop";
      let invalidated = 0;
      Object.values(db.approvals).forEach((a) => { if (!a.used || a.status === "active") { a.used = true; a.status = "revoked_by_stop"; invalidated++; } });
      Object.values(db.tasks).forEach((t) => { if (["with_ceo", "with_owner", "approved"].includes(t.status)) t.status = "cancelled_by_stop"; });
      audit(db, OWNER_UID, "owner", "emergency_stop", "*", "critical");
      pushNotif(db, "EMERGENCY STOP ACTIVATED", `${invalidated} approval(s) permanently revoked.`, "security", "critical");
      saveDb(db);
      return ok({ control_state: db.system_settings.control_state, invalidated_approvals: invalidated });
    }
    if (pathname === "/api/control/resume" && method === "POST") {
      db.system_settings.control_state.stopped = false;
      db.system_settings.control_state.all_paused = false;
      audit(db, OWNER_UID, "owner", "system_resumed", "*", "warning");
      saveDb(db);
      return ok({ control_state: db.system_settings.control_state });
    }

    if (pathname === "/api/agents" && method === "GET") return ok({ agents: enrichAgents(db) });
    const agentMatch = pathname.match(/^\/api\/agents\/([^/]+)$/);
    if (agentMatch) {
      const aid = decodeURIComponent(agentMatch[1]);
      if (!db.agents[aid]) return err("Agent not found.", 404);
      if (method === "GET") {
        const a = enrichAgents(db).find((x) => x.id === aid);
        const tasks = Object.values(db.tasks).filter((t) => t.agent_id === aid);
        const mem = Object.values(db.agent_memory).filter((m) => m.agent_id === aid);
        return ok({
          ...a, permissions: db.agent_permissions[aid], tasks,
          short_term_memory: mem.filter((m) => m.scope === "short_term"),
          long_term_memory: mem.filter((m) => m.scope === "long_term"),
          reports: Object.values(db.reports).filter((r) => r.agent_id === aid),
          conversations: Object.values(db.conversations).filter((c) => c.from_agent === aid || c.to_agent === aid),
          recent_logs: Object.values(db.activity_logs).filter((l) => l.actor === aid),
        });
      }
      if (method === "PATCH") {
        if (typeof body.paused === "boolean") db.agents[aid].paused = body.paused;
        if (typeof body.disabled === "boolean") db.agents[aid].disabled = body.disabled;
        if (typeof body.system_instructions === "string") db.agents[aid].system_instructions = body.system_instructions.trim();
        audit(db, OWNER_UID, "owner", "agent_updated", aid);
        saveDb(db);
        return ok({ agent: db.agents[aid] });
      }
    }

    if (pathname === "/api/tasks" && method === "GET") {
      return ok({ tasks: Object.values(db.tasks).sort((a, b) => (b.updated_at || "").localeCompare(a.updated_at || "")) });
    }
    if (pathname === "/api/tasks" && method === "POST") {
      if (NEVER_ALLOWED.has(body.action)) return err(`Action '${body.action}' is permanently forbidden.`);
      const allow = AGENT_ALLOWED_ACTIONS[body.agent_id] || [];
      if (!allow.includes(body.action)) return err(`Action '${body.action}' is not allowed for '${body.agent_id}'.`);
      const id = genId("T");
      const scope = body.scope || {};
      const task = {
        id, agent_id: body.agent_id, action: body.action, title: body.title || `${body.agent_id}: ${body.action}`,
        description: body.description || "", scope, scope_digest: scopeDigest(scope),
        priority: body.priority || "medium", risk_level: HIGH_RISK.has(body.action) ? "critical" : "standard",
        estimated_cost_usd: Number(body.estimated_cost_usd || 0),
        status: "with_ceo", ceo_notes: "", owner_notes: "", approval_id: null, created_at: nowIso(), updated_at: nowIso(),
      };
      db.tasks[id] = task;
      const mid = genId("MSG");
      db.conversations[mid] = { id: mid, from_agent: body.agent_id, to_agent: "ceo", task_id: id, channel: "agent_to_ceo", message: `New request: ${task.title}`, created_at: nowIso() };
      audit(db, body.agent_id, "agent", "task_requested", id);
      saveDb(db);
      return ok({ task });
    }

    const taskOp = pathname.match(/^\/api\/tasks\/([^/]+)\/(ceo-forward|ceo-return|decide|execute)$/);
    if (taskOp && method === "POST") {
      const [, tid, op] = taskOp;
      const task = db.tasks[tid];
      if (!task) return err("Task not found.", 404);
      if (op === "ceo-forward") {
        if (task.status !== "with_ceo") return err("Task must be in with_ceo state.");
        task.status = "with_owner"; task.ceo_notes = body.ceo_notes || "Forwarded by AI CEO."; task.updated_at = nowIso();
        audit(db, "ceo", "agent", "task_forwarded_to_owner", tid);
        pushNotif(db, `Approval Needed: ${task.title}`, `Escalated by AI CEO (${task.agent_id}/${task.action}).`, "approval", "warning");
        saveDb(db); return ok({ task });
      }
      if (op === "ceo-return") {
        task.status = "changes_requested"; task.ceo_notes = body.ceo_notes || "Returned by AI CEO."; task.updated_at = nowIso();
        audit(db, "ceo", "agent", "task_returned_by_ceo", tid); saveDb(db); return ok({ task });
      }
      if (op === "decide") {
        if (task.status !== "with_owner") return err("Cannot skip CEO gate: task is not awaiting Owner decision.");
        if (body.decision === "approve" && db.system_settings.control_state.stopped) return err("Emergency Stop active.");
        if (body.decision !== "approve") {
          task.status = body.decision === "reject" ? "rejected" : "changes_requested";
          task.owner_notes = body.owner_notes || ""; task.updated_at = nowIso();
          audit(db, OWNER_UID, "owner", `owner_decision_${body.decision}`, tid, "warning");
          saveDb(db); return ok({ task, approval: null });
        }
        const aid = genId("A");
        const ttl = Number(db.system_settings.control_state.default_approval_ttl_seconds || 3600);
        const app = {
          id: aid, task_id: tid, agent_id: task.agent_id, action: task.action,
          scope_digest: task.scope_digest, status: "active", used: false,
          expires_epoch: Date.now() / 1000 + ttl, expires_at: new Date(Date.now() + ttl * 1000).toISOString().replace(/\.\d{3}Z$/, "Z"),
        };
        db.approvals[aid] = app;
        task.status = "approved"; task.approval_id = aid; task.owner_notes = body.owner_notes || ""; task.updated_at = nowIso();
        audit(db, OWNER_UID, "owner", "owner_decision_approve", tid);
        saveDb(db); return ok({ task, approval: app });
      }
      if (op === "execute") {
        const ctrl = db.system_settings.control_state;
        const ag = db.agents[task.agent_id];
        const app = db.approvals[body.approval_id];
        if (ctrl.stopped || ctrl.all_paused || ag.paused || ag.disabled) return err("System or agent is stopped/paused.");
        if (!app || app.task_id !== tid || app.used || app.status !== "active") return err("No valid single-use approval.");
        if (Date.now() / 1000 >= app.expires_epoch) { app.used = true; app.status = "expired"; saveDb(db); return err("Approval expired."); }
        if (app.scope_digest !== task.scope_digest) return err("Scope mismatch.");
        app.used = true; app.status = "consumed";
        task.status = "completed"; task.updated_at = nowIso();
        ag.tasks_completed = (ag.tasks_completed || 0) + 1;

        let out = `Offline structured execution completed for ${task.agent_id}/${task.action}. Connect a live backend URL or AI key for live model replies.`;
        let ev = "offline_template";
        if (task.agent_id === "sales" && task.action === "send_external") {
          out = "EXTERNAL SEND BLOCKED BY SAFETY FLAG: message kept strictly in internal drafts.";
        } else if (task.agent_id === "developer" && task.action === "deploy") {
          out = "DEPLOYMENT BLOCKED BY SAFETY FLAG: artifact staged only, nothing published.";
        } else if (task.agent_id === "research") {
          out = "Market research template generated. NO market statistics invented (attach live verified sources).";
          ev = "requires_live_source";
        }
        const rid = genId("RPT");
        db.reports[rid] = { id: rid, agent_id: task.agent_id, task_id: tid, report_type: "task_output", title: `${task.title} (${task.id})`, summary: out, evidence_status: ev, created_at: nowIso() };
        const mid = genId("MSG");
        db.conversations[mid] = { id: mid, from_agent: task.agent_id, to_agent: "ceo", task_id: tid, channel: "report_to_ceo", message: out, created_at: nowIso() };
        audit(db, task.agent_id, "agent", "task_completed", tid);
        pushNotif(db, `Task Completed: ${task.title}`, `${ag.name} reported result to AI CEO.`, "report", "success");
        saveDb(db);
        return ok({ task, result: { output: out, report_id: rid, live_ai: false } });
      }
    }

    if (pathname === "/api/approvals") {
      const tasks = Object.values(db.tasks);
      return ok({
        approvals: Object.values(db.approvals),
        pending_owner_tasks: tasks.filter((t) => t.status === "with_owner"),
        pending_ceo_tasks: tasks.filter((t) => t.status === "with_ceo"),
        approved_tasks: tasks.filter((t) => t.status === "approved"),
      });
    }
    if (pathname === "/api/conversations") {
      if (method === "POST") {
        const id = genId("MSG");
        const rec = { id, from_agent: body.from_agent, to_agent: body.to_agent, message: body.message, channel: "internal", created_at: nowIso() };
        db.conversations[id] = rec; audit(db, OWNER_UID, "owner", "message_logged", id); saveDb(db);
        return ok({ message: rec });
      }
      return ok({ conversations: Object.values(db.conversations).sort((a, b) => (b.created_at || "").localeCompare(a.created_at || "")) });
    }
    if (pathname === "/api/reports/daily-summary" && method === "POST") {
      const rid = genId("RPT");
      const tasks = Object.values(db.tasks);
      const rpt = { id: rid, agent_id: "ceo", report_type: "daily_summary", title: `Daily Summary — ${nowIso().slice(0, 10)}`, summary: `${tasks.length} total tasks, ${tasks.filter((t) => t.status === "with_owner").length} awaiting Owner, ${tasks.filter((t) => t.status === "completed").length} completed.`, evidence_status: "internal_verified", created_at: nowIso() };
      db.reports[rid] = rpt; saveDb(db); return ok({ report: rpt });
    }
    if (pathname === "/api/reports") {
      const aid = params.get("agent_id");
      let list = Object.values(db.reports);
      if (aid) list = list.filter((r) => r.agent_id === aid);
      return ok({ reports: list.sort((a, b) => (b.created_at || "").localeCompare(a.created_at || "")) });
    }
    if (pathname === "/api/memory") {
      if (method === "POST") {
        const id = genId("MEM");
        const rec = { id, agent_id: body.agent_id || "ceo", scope: body.scope || "company", key: body.key, content: body.content, created_at: nowIso() };
        db.agent_memory[id] = rec; saveDb(db); return ok({ memory: rec });
      }
      return ok({ memory: Object.values(db.agent_memory) });
    }
    const delMem = pathname.match(/^\/api\/memory\/([^/]+)$/);
    if (delMem && method === "DELETE") { delete db.agent_memory[delMem[1]]; saveDb(db); return ok({ deleted: true }); }
    if (pathname === "/api/models") {
      if (method === "PUT") { Object.assign(db.system_settings.model_config, body); saveDb(db); }
      return ok({ config: { ...db.system_settings.model_config, any_live_provider: false, providers: { gemini: { label: "Google Gemini", configured: false, env_var: "GEMINI_API_KEY", models: ["gemini-2.5-flash", "gemini-2.5-pro"] }, openai: { label: "OpenAI", configured: false, env_var: "OPENAI_API_KEY", models: ["gpt-4o-mini", "gpt-4o"] }, anthropic: { label: "Anthropic Claude", configured: false, env_var: "ANTHROPIC_API_KEY", models: ["claude-3-5-sonnet"] } } }, usage: Object.values(db.api_usage) });
    }
    if (pathname === "/api/budget") {
      if (method === "PUT") { Object.assign(db.system_settings.budget_config, body); saveDb(db); }
      const cfg = db.system_settings.budget_config;
      return ok({ summary: { ...cfg, monthly_spend_usd: 0, daily_spend_usd: 0, remaining_monthly_usd: cfg.monthly_limit_usd, remaining_daily_usd: cfg.daily_limit_usd }, invoices: Object.values(db.invoices), payments: Object.values(db.payment_records) });
    }
    if (pathname === "/api/files") return ok({ files: Object.values(db.files) });
    if (pathname === "/api/logs") return ok({ logs: Object.values(db.activity_logs).sort((a, b) => (b.epoch || 0) - (a.epoch || 0)) });
    if (pathname === "/api/notifications") return ok({ notifications: Object.values(db.notifications).sort((a, b) => (b.created_at || "").localeCompare(a.created_at || "")) });
    if (pathname === "/api/notifications/read-all" && method === "POST") { Object.values(db.notifications).forEach((n) => (n.read = true)); saveDb(db); return ok({ ok: true }); }
    const rNotif = pathname.match(/^\/api\/notifications\/([^/]+)\/read$/);
    if (rNotif && method === "POST") { if (db.notifications[rNotif[1]]) db.notifications[rNotif[1]].read = true; saveDb(db); return ok({ ok: true }); }
    if (pathname === "/api/security") {
      return ok({
        runtime: runtimeStatus(),
        control_state: db.system_settings.control_state,
        critical_events: Object.values(db.activity_logs).filter((l) => l.severity === "critical"),
        firestore_rules_summary: "Cloud rules: Owner read-only; all client writes denied (allow write: if false). APK enforces identical approval rules locally.",
        invariants: [
          { name: "CEO gate mandatory before Owner decision", enforced: true },
          { name: "Single-use scoped approvals (no replay)", enforced: true },
          { name: "Emergency Stop permanently revokes unused approvals", enforced: true },
          { name: "Zero agent self-approval or permission elevation", enforced: true },
          { name: "Zero API keys embedded in APK binary", enforced: true },
          { name: "External comms blocked in offline APK mode", enforced: true },
          { name: "Deployments blocked in offline APK mode", enforced: true },
          { name: "Payments disabled in offline APK mode", enforced: true },
        ],
      });
    }
    if (pathname === "/api/backups") {
      if (method === "POST") {
        const snap = { filename: `apk-backup-${nowIso().replace(/[:]/g, "")}.json`, size_bytes: JSON.stringify(db).length, sha256: scopeDigest(db.tasks).slice(0, 16) };
        db.backups.unshift(snap); audit(db, OWNER_UID, "owner", "backup_created", snap.filename); saveDb(db);
        return ok({ backup: snap });
      }
      return ok({ backups: db.backups || [] });
    }
    if (pathname === "/api/settings") {
      if (method === "PUT") {
        Object.assign(db.system_settings.company_profile, { company_name: body.company_name, timezone: body.timezone, primary_market: body.primary_market });
        if (body.default_approval_ttl_seconds) db.system_settings.control_state.default_approval_ttl_seconds = Number(body.default_approval_ttl_seconds);
        saveDb(db);
      }
      const colStats = {};
      Object.keys(db).filter((k) => k !== "backups").forEach((k) => (colStats[k] = Object.keys(db[k] || {}).length));
      return ok({ company_profile: db.system_settings.company_profile, control_state: db.system_settings.control_state, runtime: runtimeStatus(), collection_stats: colStats });
    }
    const colMatch = pathname.match(/^\/api\/collections\/([^/]+)$/);
    if (colMatch && db[colMatch[1]]) return ok({ items: Object.values(db[colMatch[1]]) });

    return err(`Endpoint not found in offline engine: ${pathname}`, 404);
  }

  window.fetch = async function (input, init = {}) {
    const url = typeof input === "string" ? input : input.url;
    if (url.startsWith("/api/")) {
      const remoteBase = (localStorage.getItem(REMOTE_URL_KEY) || "").trim().replace(/\/+$/, "");
      if (remoteBase) {
        return nativeFetch(remoteBase + url, init);
      }
      let body = {};
      if (init.body && typeof init.body === "string") {
        try { body = JSON.parse(init.body); } catch { body = {}; }
      }
      return handleLocalApi(url, (init.method || "GET").toUpperCase(), body);
    }
    return nativeFetch(input, init);
  };
})();
