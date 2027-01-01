/* Main SPA Controller — Auth, Router, API Client, Mobile Drawer & Modals */
(function () {
  const P = window.PageRenderers;
  const esc = P.esc;

  const NAV_GROUPS = [
    {
      label: "Command",
      items: [
        { id: "overview", label: "Overview Dashboard", sub: "1 Owner · 1 AI CEO · 7 Specialized Agents" },
        { id: "ceo", label: "CEO Command Center", sub: "Agent 1 coordination & approval escalation" },
        { id: "agents", label: "All Agents", sub: "8 specialized agents under centralized control" },
        { id: "agent-workspace", label: "Individual Agent Workspace", sub: "Instructions, memory, permissions, queue & metrics" },
        { id: "communications", label: "Agent Communication Center", sub: "Internal agent-to-CEO-to-Owner threads" },
      ],
    },
    {
      label: "Governance",
      items: [
        { id: "approvals", label: "Approval Center", sub: "Strict single-use Owner authorization", badgeKey: "pending_owner_approvals" },
        { id: "tasks", label: "Task Management", sub: "Full lifecycle from request to execution" },
      ],
    },
    {
      label: "Product & Engineering",
      items: [
        { id: "ideas", label: "Idea Research Center", sub: "Agent 2 — Opportunities & scoring" },
        { id: "planning", label: "Project Planning Center", sub: "Agent 3 — PRDs, screens & schemas" },
        { id: "development", label: "Development Center", sub: "Agent 4 — Sandboxed code & builds" },
        { id: "testing", label: "Testing Center", sub: "Agent 5 — Functional & security QA" },
        { id: "bugs", label: "Bug Management Center", sub: "Agent 6 — Root cause & severity" },
      ],
    },
    {
      label: "Growth & Market",
      items: [
        { id: "research", label: "Market Research Center", sub: "Agent 8 — Evidence-based India & global research" },
        { id: "marketing", label: "Marketing Center", sub: "Agent 7 — Strategy & drafts only" },
        { id: "clients", label: "Client Management", sub: "Internal CRM — zero unapproved outreach" },
        { id: "sales", label: "Sales Center", sub: "Leads, proposals & draft follow-ups" },
      ],
    },
    {
      label: "Operations & Security",
      items: [
        { id: "finance", label: "Finance and Budget", sub: "Spending caps & hard-stop controls" },
        { id: "reports", label: "Reports Center", sub: "Executive, QA, bug & market reports" },
        { id: "memory", label: "Company Memory", sub: "Short-term, long-term & shared policy memory" },
        { id: "models", label: "API and AI Model Management", sub: "Server-side providers, fallback & metering" },
        { id: "security", label: "Security Center", sub: "Backend invariants & Firestore rules" },
        { id: "logs", label: "Activity Logs", sub: "Immutable audit history" },
        { id: "notifications", label: "Notification Center", sub: "Owner alerts & summaries", badgeKey: "unread_notifications" },
        { id: "settings", label: "Company Settings", sub: "Profile, TTL, backups & 23 collections" },
      ],
    },
  ];

  const ALL_PAGES = NAV_GROUPS.flatMap((g) => g.items);

  const AGENT_ACTIONS = {
    ceo: ["report", "coordinate", "review", "forward_approval", "assign_approved"],
    idea: ["generate_idea", "score_idea", "research", "report"],
    planner: ["plan", "design_schema", "define_api", "create_task_plan", "report"],
    developer: ["write_code", "build", "fix_bug", "submit_test", "deploy", "report"],
    tester: ["test", "regression_test", "report"],
    bughunter: ["analyze", "file_bug", "verify_fix", "report"],
    sales: ["draft", "prepare_proposal", "research_leads", "send_external", "report"],
    research: ["research", "analyze_market", "compare_competitors", "report"],
  };

  const state = {
    token: null,
    user: null,
    runtime: null,
    control: { stopped: false, all_paused: false },
    kpis: {},
    agents: [],
    page: "overview",
    selectedAgent: "ceo",
  };

  const $ = (id) => document.getElementById(id);

  function toast(msg, kind = "info") {
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = msg;
    $("toast-container").appendChild(el);
    setTimeout(() => el.remove(), 4200);
  }

  async function api(path, opts = {}) {
    const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    const res = await fetch(path, { ...opts, headers });
    const text = await res.text();
    let json = {};
    try { json = text ? JSON.parse(text) : {}; } catch { json = { detail: text }; }
    if (!res.ok) {
      throw new Error(json.detail || `Request failed (${res.status})`);
    }
    return json;
  }

  function renderNav() {
    $("sidebar-nav").innerHTML = NAV_GROUPS.map((g) => `
      <div class="nav-group">
        <div class="nav-group-label">${esc(g.label)}</div>
        ${g.items.map((item) => {
          const count = item.badgeKey ? state.kpis[item.badgeKey] || 0 : 0;
          return `<button type="button" class="nav-item ${state.page === item.id ? "active" : ""}" data-nav="${esc(item.id)}">
            <span class="nav-item-main"><span class="nav-item-label">${esc(item.label)}</span></span>
            ${count > 0 ? `<span class="nav-badge">${count}</span>` : ""}
          </button>`;
        }).join("")}
      </div>`).join("");
  }

  function updateChrome() {
    const meta = ALL_PAGES.find((p) => p.id === state.page) || ALL_PAGES[0];
    $("page-title").textContent = meta.label;
    $("page-subtitle").textContent = meta.sub;
    $("owner-name-label").textContent = state.user?.name || "Company Owner";
    $("auth-mode-label").textContent = state.user?.auth_mode === "google" ? "Verified Google Sign-In" : "Local Safe Preview Auth";
    $("btn-pause-all").textContent = state.control.all_paused ? "Resume All" : "Pause All";
    $("stopped-banner").hidden = !state.control.stopped;
    const anyLive = state.runtime && Object.values(state.runtime.providers || {}).some((p) => p.configured);
    const pill = $("runtime-pill");
    if (state.control.stopped) {
      pill.textContent = "EMERGENCY STOPPED";
      pill.className = "status-pill pill-err";
    } else if (anyLive) {
      pill.textContent = "Live AI Connected";
      pill.className = "status-pill pill-ok";
    } else {
      pill.textContent = "Local Safe Mode · No Live API";
      pill.className = "status-pill pill-warn";
    }
    $("mode-banner").hidden = Boolean(anyLive && state.runtime?.firestore_connected);
    renderNav();
  }

  function openDrawer() {
    $("sidebar").classList.add("open");
    $("drawer-backdrop").hidden = false;
    $("menu-btn").setAttribute("aria-expanded", "true");
    $("app-shell").inert = window.innerWidth < 1024;
  }

  function closeDrawer() {
    $("sidebar").classList.remove("open");
    $("drawer-backdrop").hidden = true;
    $("menu-btn").setAttribute("aria-expanded", "false");
    $("app-shell").inert = false;
  }

  function populateTaskModal(presetAgent = null, presetAction = null) {
    const agentSel = $("task-agent");
    agentSel.innerHTML = state.agents.map((a) => `<option value="${esc(a.id)}">#${a.number} ${esc(a.name)}</option>`).join("");
    if (presetAgent) agentSel.value = presetAgent;
    const refreshActions = () => {
      const acts = AGENT_ACTIONS[agentSel.value] || ["report"];
      $("task-action").innerHTML = acts.map((ac) => `<option value="${esc(ac)}">${esc(ac)}</option>`).join("");
      if (presetAction && acts.includes(presetAction)) $("task-action").value = presetAction;
    };
    agentSel.onchange = refreshActions;
    refreshActions();
  }

  async function renderCurrentPage() {
    const view = $("view");
    view.innerHTML = `<div class="loading-card">Loading…</div>`;
    try {
      const ov = await api("/api/dashboard/overview");
      state.runtime = ov.runtime;
      state.control = ov.control_state;
      state.kpis = ov.kpis;
      state.agents = ov.agents;
      updateChrome();
      const stopped = Boolean(state.control.stopped);

      if (state.page === "overview") {
        view.innerHTML = P.overview(ov);
      } else if (state.page === "ceo") {
        const rpts = await api("/api/reports?agent_id=ceo");
        view.innerHTML = P.ceo(ov, rpts.reports);
      } else if (state.page === "agents") {
        view.innerHTML = P.agents(state.agents);
      } else if (state.page === "agent-workspace") {
        const detail = await api(`/api/agents/${encodeURIComponent(state.selectedAgent)}`);
        view.innerHTML = P.agentWorkspace(detail, state.agents);
      } else if (state.page === "approvals") {
        const data = await api("/api/approvals");
        view.innerHTML = P.approvals(data, stopped);
      } else if (state.page === "tasks") {
        const data = await api("/api/tasks");
        view.innerHTML = P.tasks(data.tasks, stopped);
      } else if (state.page === "communications") {
        const data = await api("/api/conversations");
        view.innerHTML = P.communications(data.conversations, state.agents);
      } else if (state.page === "ideas") {
        const r = await api("/api/reports?agent_id=idea");
        view.innerHTML = P.genericCenter(
          "Idea Research Center (Agent 2)",
          "Generate, evaluate, and score new app & website concepts. Reports route to AI CEO.",
          "idea",
          "generate_idea",
          r.reports,
          ["Report ID", "Title", "Evidence", "Created"],
          (x) => `<tr><th><code>${esc(x.id)}</code></th><td data-label="Title"><strong>${esc(x.title)}</strong><small style="color:var(--muted);display:block">${esc(x.summary)}</small></td><td data-label="Evidence">${P.statusPill(x.evidence_status)}</td><td data-label="Created">${esc(x.created_at)}</td></tr>`,
          r.reports
        );
      } else if (state.page === "planning") {
        const [p, r] = await Promise.all([api("/api/collections/projects"), api("/api/reports?agent_id=planner")]);
        view.innerHTML = P.genericCenter(
          "Project Planning Center (Agent 3)",
          "Requirements, UI/UX screen plans, system architecture, Firestore schemas, and API specs.",
          "planner",
          "plan",
          p.items,
          ["Project ID", "Name", "Stage", "Architecture"],
          (x) => `<tr><th><code>${esc(x.id)}</code></th><td data-label="Name"><strong>${esc(x.name)}</strong></td><td data-label="Stage">${P.statusPill(x.stage)}</td><td data-label="Architecture">${esc(x.architecture || "—")}</td></tr>`,
          r.reports
        );
      } else if (state.page === "development") {
        const [f, r] = await Promise.all([api("/api/files"), api("/api/reports?agent_id=developer")]);
        view.innerHTML = P.genericCenter(
          "Development Center (Agent 4)",
          "Sandboxed application files and builds. Deployments strictly require Owner approval.",
          "developer",
          "build",
          f.files,
          ["File ID", "Path", "Agent", "Size"],
          (x) => `<tr><th><code>${esc(x.id)}</code></th><td data-label="Path"><code>${esc(x.path)}</code></td><td data-label="Agent">${esc(x.agent_id)}</td><td data-label="Size">${x.size_bytes} B</td></tr>`,
          r.reports
        );
      } else if (state.page === "testing") {
        const [t, r] = await Promise.all([api("/api/collections/test_results"), api("/api/reports?agent_id=tester")]);
        view.innerHTML = P.genericCenter(
          "Testing Center (Agent 5)",
          "Truthful PASS / FAIL / NOT_RUN test verification records and regression checks.",
          "tester",
          "test",
          t.items,
          ["Test ID", "Suite", "Result", "Notes"],
          (x) => `<tr><th><code>${esc(x.id)}</code></th><td data-label="Suite">${esc(x.suite)}</td><td data-label="Result">${P.statusPill(x.result)}</td><td data-label="Notes">${esc(x.notes || "")}</td></tr>`,
          r.reports
        );
      } else if (state.page === "bugs") {
        const [b, r] = await Promise.all([api("/api/collections/bug_reports"), api("/api/reports?agent_id=bughunter")]);
        view.innerHTML = P.genericCenter(
          "Bug Management Center (Agent 6)",
          "Root-cause analysis, severity classification, Developer routing, and Agent 5 retest tracking.",
          "bughunter",
          "file_bug",
          b.items,
          ["Bug ID", "Title", "Severity", "Status", "Root Cause"],
          (x) => `<tr><th><code>${esc(x.id)}</code></th><td data-label="Title"><strong>${esc(x.title)}</strong></td><td data-label="Severity">${P.statusPill(x.severity)}</td><td data-label="Status">${P.statusPill(x.status)}</td><td data-label="Root Cause">${esc(x.root_cause || "")}</td></tr>`,
          r.reports
        );
      } else if (state.page === "research") {
        const r = await api("/api/reports?agent_id=research");
        view.innerHTML = P.genericCenter(
          "Market Research Center (Agent 8)",
          "Indian & global market intelligence. Never invents stats — requires sources, dates, and confidence levels.",
          "research",
          "research",
          r.reports,
          ["Report ID", "Title", "Evidence", "Created"],
          (x) => `<tr><th><code>${esc(x.id)}</code></th><td data-label="Title"><strong>${esc(x.title)}</strong><small style="color:var(--muted);display:block">${esc(x.summary)}</small></td><td data-label="Evidence">${P.statusPill(x.evidence_status)}</td><td data-label="Created">${esc(x.created_at)}</td></tr>`,
          r.reports
        );
      } else if (state.page === "marketing") {
        const [l, r] = await Promise.all([api("/api/collections/leads"), api("/api/reports?agent_id=sales")]);
        view.innerHTML = P.genericCenter(
          "Marketing Center (Agent 7)",
          "Positioning, segments, and campaign drafts. Zero external sends without Owner approval.",
          "sales",
          "draft",
          l.items,
          ["Lead ID", "Company", "Segment", "Stage", "Score"],
          (x) => `<tr><th><code>${esc(x.id)}</code></th><td data-label="Company">${esc(x.company)}</td><td data-label="Segment">${esc(x.segment)}</td><td data-label="Stage">${P.statusPill(x.stage)}</td><td data-label="Score">${x.score ?? "—"}</td></tr>`,
          r.reports
        );
      } else if (state.page === "clients") {
        const c = await api("/api/collections/clients");
        view.innerHTML = P.genericCenter(
          "Client Management",
          "Centralized CRM records. Outreach is strictly blocked until approved by Owner.",
          "sales",
          "research_leads",
          c.items,
          ["Client ID", "Name", "Segment", "Status", "Notes"],
          (x) => `<tr><th><code>${esc(x.id)}</code></th><td data-label="Name"><strong>${esc(x.name)}</strong></td><td data-label="Segment">${esc(x.segment)}</td><td data-label="Status">${P.statusPill(x.status)}</td><td data-label="Notes">${esc(x.notes || "")}</td></tr>`,
          []
        );
      } else if (state.page === "sales") {
        const p = await api("/api/collections/proposals");
        view.innerHTML = P.genericCenter(
          "Sales Center",
          "Proposals and follow-up drafts. `sent` stays false unless ENABLE_EXTERNAL_COMMS & Owner approval both pass.",
          "sales",
          "prepare_proposal",
          p.items,
          ["Proposal ID", "Client", "Title", "Status", "Sent?"],
          (x) => `<tr><th><code>${esc(x.id)}</code></th><td data-label="Client">${esc(x.client_name)}</td><td data-label="Title">${esc(x.title)}</td><td data-label="Status">${P.statusPill(x.status)}</td><td data-label="Sent?">${x.sent ? P.statusPill("ok") : P.statusPill("draft")}</td></tr>`,
          []
        );
      } else if (state.page === "finance") {
        view.innerHTML = P.finance(await api("/api/budget"));
      } else if (state.page === "reports") {
        const r = await api("/api/reports");
        view.innerHTML = P.genericCenter(
          "Reports Center",
          "All executive, daily summary, QA, bug, idea, sales, and market intelligence reports.",
          "ceo",
          "report",
          r.reports,
          ["Report ID", "Agent", "Type", "Title", "Evidence"],
          (x) => `<tr><th><code>${esc(x.id)}</code></th><td data-label="Agent">${esc(x.agent_id)}</td><td data-label="Type"><code>${esc(x.report_type)}</code></td><td data-label="Title"><strong>${esc(x.title)}</strong><small style="color:var(--muted);display:block">${esc(x.summary)}</small></td><td data-label="Evidence">${P.statusPill(x.evidence_status)}</td></tr>`,
          []
        );
      } else if (state.page === "memory") {
        view.innerHTML = P.memory((await api("/api/memory")).memory);
      } else if (state.page === "models") {
        view.innerHTML = P.models(await api("/api/models"));
      } else if (state.page === "security") {
        view.innerHTML = P.security(await api("/api/security"));
      } else if (state.page === "logs") {
        view.innerHTML = P.logs((await api("/api/logs")).logs);
      } else if (state.page === "notifications") {
        view.innerHTML = P.notifications((await api("/api/notifications")).notifications);
      } else if (state.page === "settings") {
        const [st, bk] = await Promise.all([api("/api/settings"), api("/api/backups")]);
        view.innerHTML = P.settings(st, bk.backups);
      }
    } catch (err) {
      view.innerHTML = `<div class="card"><h2 style="color:var(--red)">Error Loading View</h2><p>${esc(err.message)}</p></div>`;
      toast(err.message, "err");
    }
  }

  function navigate(pageId) {
    state.page = pageId;
    window.location.hash = pageId;
    closeDrawer();
    renderCurrentPage();
  }

  // === Global Event Delegation ===
  document.body.addEventListener("click", async (e) => {
    const navBtn = e.target.closest("[data-nav]");
    if (navBtn) { navigate(navBtn.dataset.nav); return; }

    const openAgent = e.target.closest("[data-open-agent]");
    if (openAgent) {
      state.selectedAgent = openAgent.dataset.openAgent;
      navigate("agent-workspace");
      return;
    }

    const qt = e.target.closest("[data-quick-task]");
    if (qt) {
      populateTaskModal(qt.dataset.quickTask, qt.dataset.quickAction);
      $("dlg-task").showModal();
      return;
    }

    if (e.target.closest("[data-open-new-task]")) {
      populateTaskModal();
      $("dlg-task").showModal();
      return;
    }

    try {
      const fwd = e.target.closest("[data-ceo-forward]");
      if (fwd) {
        await api(`/api/tasks/${fwd.dataset.ceoForward}/ceo-forward`, { method: "POST", body: JSON.stringify({ ceo_notes: "Escalated from CEO Command Center." }) });
        toast("Task forwarded by AI CEO to Owner approval queue.", "ok");
        await renderCurrentPage();
        return;
      }
      const ret = e.target.closest("[data-ceo-return]");
      if (ret) {
        await api(`/api/tasks/${ret.dataset.ceoReturn}/ceo-return`, { method: "POST", body: JSON.stringify({ ceo_notes: "Returned for scope clarification." }) });
        toast("Task returned by AI CEO.", "warn");
        await renderCurrentPage();
        return;
      }
      const dec = e.target.closest("[data-decide]");
      if (dec) {
        const choice = dec.dataset.choice;
        const res = await api(`/api/tasks/${dec.dataset.decide}/decide`, { method: "POST", body: JSON.stringify({ decision: choice, owner_notes: `Owner selected ${choice}.` }) });
        toast(choice === "approve" ? `Approved! Single-use ID: ${res.approval?.id}` : `Task marked ${choice}.`, choice === "approve" ? "ok" : "warn");
        await renderCurrentPage();
        return;
      }
      const exec = e.target.closest("[data-execute]");
      if (exec) {
        const res = await api(`/api/tasks/${exec.dataset.execute}/execute`, { method: "POST", body: JSON.stringify({ approval_id: exec.dataset.approval }) });
        toast(`Executed: ${res.result?.output || "Done"}`, "ok");
        await renderCurrentPage();
        return;
      }
      const tPause = e.target.closest("[data-agent-toggle-pause]");
      if (tPause) {
        const paused = tPause.dataset.val === "true";
        await api(`/api/agents/${tPause.dataset.agentTogglePause}`, { method: "PATCH", body: JSON.stringify({ paused }) });
        toast(`Agent ${paused ? "paused" : "resumed"}.`, "warn");
        await renderCurrentPage();
        return;
      }
      const tDis = e.target.closest("[data-agent-toggle-disable]");
      if (tDis) {
        const disabled = tDis.dataset.val === "true";
        await api(`/api/agents/${tDis.dataset.agentToggleDisable}`, { method: "PATCH", body: JSON.stringify({ disabled }) });
        toast(`Agent ${disabled ? "disabled" : "enabled"}.`, disabled ? "err" : "ok");
        await renderCurrentPage();
        return;
      }
      const saveIns = e.target.closest("[data-save-instructions]");
      if (saveIns) {
        await api(`/api/agents/${saveIns.dataset.saveInstructions}`, { method: "PATCH", body: JSON.stringify({ system_instructions: $("ws-instructions").value }) });
        toast("System instructions saved.", "ok");
        return;
      }
      if (e.target.closest("[data-gen-daily]")) {
        const res = await api("/api/reports/daily-summary", { method: "POST" });
        toast(`Daily summary created (${res.report.id}).`, "ok");
        await renderCurrentPage();
        return;
      }
      const delMem = e.target.closest("[data-del-mem]");
      if (delMem) {
        await api(`/api/memory/${delMem.dataset.delMem}`, { method: "DELETE" });
        toast("Memory entry deleted.", "warn");
        await renderCurrentPage();
        return;
      }
      const rNot = e.target.closest("[data-read-notif]");
      if (rNot) {
        await api(`/api/notifications/${rNot.dataset.readNotif}/read`, { method: "POST" });
        await renderCurrentPage();
        return;
      }
      if (e.target.closest("[data-read-all]")) {
        await api("/api/notifications/read-all", { method: "POST" });
        toast("All notifications marked read.", "ok");
        await renderCurrentPage();
        return;
      }
      if (e.target.closest("[data-create-backup]")) {
        const res = await api("/api/backups", { method: "POST" });
        toast(`Backup saved: ${res.backup.filename}`, "ok");
        await renderCurrentPage();
        return;
      }
    } catch (err) {
      toast(err.message, "err");
    }
  });

  // === Form Submissions ===
  document.body.addEventListener("submit", async (e) => {
    try {
      if (e.target.id === "form-new-task") {
        e.preventDefault();
        let scope = {};
        try { scope = JSON.parse($("task-scope").value || "{}"); } catch { throw new Error("Scope must be valid JSON."); }
        await api("/api/tasks", {
          method: "POST",
          body: JSON.stringify({
            agent_id: $("task-agent").value,
            action: $("task-action").value,
            title: $("task-title").value,
            description: $("task-desc").value,
            priority: $("task-priority").value,
            estimated_cost_usd: Number($("task-cost").value || 0),
            scope,
          }),
        });
        $("dlg-task").close();
        toast("Task submitted to AI CEO gate.", "ok");
        await renderCurrentPage();
      } else if (e.target.id === "form-msg") {
        e.preventDefault();
        await api("/api/conversations", {
          method: "POST",
          body: JSON.stringify({
            from_agent: $("msg-from").value,
            to_agent: $("msg-to").value,
            message: $("msg-body").value,
          }),
        });
        toast("Internal message recorded.", "ok");
        await renderCurrentPage();
      } else if (e.target.id === "form-memory") {
        e.preventDefault();
        await api("/api/memory", {
          method: "POST",
          body: JSON.stringify({
            scope: $("mem-scope").value,
            agent_id: $("mem-agent").value,
            key: $("mem-key").value,
            content: $("mem-content").value,
          }),
        });
        toast("Memory saved.", "ok");
        await renderCurrentPage();
      } else if (e.target.id === "form-models") {
        e.preventDefault();
        await api("/api/models", {
          method: "PUT",
          body: JSON.stringify({
            default_provider: $("mod-def-prov").value,
            default_model: $("mod-def-name").value,
            fallback_provider: $("mod-fb-prov").value,
            fallback_model: $("mod-fb-name").value,
          }),
        });
        toast("Model configuration saved.", "ok");
        await renderCurrentPage();
      } else if (e.target.id === "form-budget") {
        e.preventDefault();
        await api("/api/budget", {
          method: "PUT",
          body: JSON.stringify({
            monthly_limit_usd: Number($("bud-month").value),
            daily_limit_usd: Number($("bud-day").value),
            hard_stop_enabled: $("bud-hard").checked,
          }),
        });
        toast("Budget policy updated.", "ok");
        await renderCurrentPage();
      } else if (e.target.id === "form-settings") {
        e.preventDefault();
        await api("/api/settings", {
          method: "PUT",
          body: JSON.stringify({
            company_name: $("set-name").value,
            timezone: $("set-tz").value,
            primary_market: $("set-mkt").value,
            default_approval_ttl_seconds: Number($("set-ttl").value),
          }),
        });
        toast("Company settings saved.", "ok");
        await renderCurrentPage();
      }
    } catch (err) {
      toast(err.message, "err");
    }
  });

  // === Topbar & Drawer Controls ===
  $("menu-btn").addEventListener("click", openDrawer);
  $("sidebar-close").addEventListener("click", closeDrawer);
  $("drawer-backdrop").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && $("sidebar").classList.contains("open")) closeDrawer();
  });

  $("btn-new-task").addEventListener("click", () => { populateTaskModal(); $("dlg-task").showModal(); });
  $("dlg-task-close").addEventListener("click", () => $("dlg-task").close());
  $("dlg-task-cancel").addEventListener("click", () => $("dlg-task").close());

  $("btn-pause-all").addEventListener("click", async () => {
    try {
      const next = !state.control.all_paused;
      await api("/api/control/pause-all", { method: "POST", body: JSON.stringify({ paused: next }) });
      toast(next ? "All agents paused." : "All agents resumed.", "warn");
      await renderCurrentPage();
    } catch (err) { toast(err.message, "err"); }
  });

  $("btn-emergency-stop").addEventListener("click", () => $("dlg-stop").showModal());
  $("dlg-stop").addEventListener("close", async () => {
    const val = $("dlg-stop").returnValue;
    $("dlg-stop").returnValue = "";
    if (val !== "confirm") return;
    try {
      const res = await api("/api/control/emergency-stop", {
        method: "POST",
        body: JSON.stringify({ reason: $("stop-reason").value || "Owner Emergency Stop" }),
      });
      toast(`EMERGENCY STOP ACTIVE. ${res.invalidated_approvals} approval(s) revoked.`, "err");
      await renderCurrentPage();
    } catch (err) { toast(err.message, "err"); }
  });

  $("btn-resume-system").addEventListener("click", async () => {
    try {
      await api("/api/control/resume", { method: "POST" });
      toast("System resumed. Prior revoked approvals remain invalid.", "ok");
      await renderCurrentPage();
    } catch (err) { toast(err.message, "err"); }
  });

  window.addEventListener("resize", () => { if (window.innerWidth >= 1024) closeDrawer(); });
  window.addEventListener("hashchange", () => {
    const hash = window.location.hash.replace(/^#/, "");
    if (ALL_PAGES.some((p) => p.id === hash) && hash !== state.page) {
      state.page = hash;
      closeDrawer();
      renderCurrentPage();
    }
  });

  // === Boot ===
  async function boot() {
    const hash = window.location.hash.replace(/^#/, "");
    if (ALL_PAGES.some((p) => p.id === hash)) state.page = hash;
    try {
      const health = await api("/api/health");
      state.runtime = health.runtime;
      if (health.runtime.auth_mode === "local_dev") {
        const login = await api("/api/auth/local-login", { method: "POST" });
        state.token = login.token;
        state.user = login.user;
      } else {
        $("view").innerHTML = `<div class="card"><h2>Google Sign-In Required</h2><p>Production mode requires a verified Google ID token. Configure Firebase Web Auth in environment variables.</p></div>`;
        return;
      }
      await renderCurrentPage();
    } catch (err) {
      $("view").innerHTML = `<div class="card"><h2 style="color:var(--red)">Startup Error</h2><p>${esc(err.message)}</p></div>`;
    }
  }

  boot();
})();
