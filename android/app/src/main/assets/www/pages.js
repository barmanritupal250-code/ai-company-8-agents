/* Specialized Page Renderers for all 24 Command Center Views */
(function () {
  const esc = (v) =>
    String(v ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");

  const statusPill = (s) => {
    const val = String(s || "unknown").toLowerCase();
    const map = {
      ready: "pill-ok",
      completed: "pill-ok",
      approved: "pill-ok",
      pass: "pill-ok",
      active: "pill-ok",
      connected: "pill-ok",
      ok: "pill-ok",
      with_owner: "pill-warn",
      with_ceo: "pill-violet",
      pending: "pill-warn",
      paused: "pill-warn",
      triaged: "pill-warn",
      draft: "pill-info",
      executing: "pill-info",
      unconfigured: "pill-muted",
      not_run: "pill-muted",
      disabled: "pill-muted",
      stopped: "pill-err",
      rejected: "pill-err",
      fail: "pill-err",
      failed: "pill-err",
      critical: "pill-err",
      revoked_by_stop: "pill-err",
      cancelled_by_stop: "pill-err",
      expired: "pill-err",
      changes_requested: "pill-warn",
    };
    const cls = map[val] || "pill-info";
    return `<span class="pill ${cls}">${esc(String(s || "unknown").replace(/_/g, " "))}</span>`;
  };

  const renderTable = (captionId, captionText, headers, rowsHtml) => {
    if (!rowsHtml) {
      return `<div class="empty-state">No records yet. Use the action buttons above to create or generate one.</div>`;
    }
    return `
      <div class="table-wrapper" tabindex="0" role="region" aria-labelledby="${captionId}">
        <table>
          <caption id="${captionId}" class="sr-only">${esc(captionText)}</caption>
          <thead><tr>${headers.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>`;
  };

  const taskRowActions = (t, stopped) => {
    if (stopped) return `<span class="pill pill-err">Halted</span>`;
    if (t.status === "with_ceo") {
      return `
        <button type="button" class="btn btn-sm btn-primary" data-ceo-forward="${esc(t.id)}">CEO Forward</button>
        <button type="button" class="btn btn-sm btn-secondary" data-ceo-return="${esc(t.id)}">Return</button>`;
    }
    if (t.status === "with_owner") {
      return `
        <button type="button" class="btn btn-sm btn-success" data-decide="${esc(t.id)}" data-choice="approve">Approve</button>
        <button type="button" class="btn btn-sm btn-warning" data-decide="${esc(t.id)}" data-choice="changes">Changes</button>
        <button type="button" class="btn btn-sm btn-danger" data-decide="${esc(t.id)}" data-choice="reject">Reject</button>`;
    }
    if (t.status === "approved" && t.approval_id) {
      return `<button type="button" class="btn btn-sm btn-primary" data-execute="${esc(t.id)}" data-approval="${esc(t.approval_id)}">Execute Once</button>`;
    }
    return `<span class="pill pill-muted">${esc(t.approval_id || "—")}</span>`;
  };

  const agentCard = (a) => `
    <article class="agent-card">
      <div class="agent-card-top">
        <div class="agent-orb" style="background:${esc(a.accent_color)}">${esc(a.short_label || a.id.toUpperCase())}</div>
        <div class="agent-card-title">
          <h3>#${a.number} ${esc(a.name)}</h3>
          <small>${esc(a.role)}</small>
        </div>
        ${statusPill(a.effective_status)}
      </div>
      <p class="agent-desc">${esc(a.description)}</p>
      <div class="agent-meta-row">
        <span>Model: <code>${esc(a.model_config?.model || "none")}</code></span>
        <span>Queue: <strong>${a.queue_count ?? 0}</strong></span>
        <span>Done: <strong>${a.tasks_completed ?? 0}</strong></span>
      </div>
      <div class="agent-actions">
        <button type="button" class="btn btn-sm btn-primary" data-open-agent="${esc(a.id)}">Workspace</button>
        <button type="button" class="btn btn-sm btn-secondary" data-agent-toggle-pause="${esc(a.id)}" data-val="${a.paused ? "false" : "true"}">${a.paused ? "Resume" : "Pause"}</button>
        <button type="button" class="btn btn-sm ${a.disabled ? "btn-success" : "btn-danger"}" data-agent-toggle-disable="${esc(a.id)}" data-val="${a.disabled ? "false" : "true"}">${a.disabled ? "Enable" : "Disable"}</button>
      </div>
    </article>`;

  window.PageRenderers = {
    esc,
    statusPill,
    renderTable,
    taskRowActions,
    agentCard,

    overview(data) {
      const k = data.kpis;
      const stopped = Boolean(data.control_state?.stopped);
      const pending = data.pending_owner_tasks || [];
      const ceoQ = data.pending_ceo_tasks || [];
      const ready = data.approved_tasks || [];
      return `
        <div class="flow-strip" aria-label="Strict owner approval workflow">
          <span class="flow-step">Agent Request</span><span class="flow-arrow">→</span>
          <span class="flow-step">AI CEO Review</span><span class="flow-arrow">→</span>
          <span class="flow-step" style="border-color:var(--orange);color:var(--orange)">Owner Decision (${k.pending_owner_approvals})</span><span class="flow-arrow">→</span>
          <span class="flow-step">Single-Use Check</span><span class="flow-arrow">→</span>
          <span class="flow-step">Execute</span><span class="flow-arrow">→</span>
          <span class="flow-step">Report</span>
        </div>

        <section class="kpi-grid" aria-label="Company KPIs">
          <div class="kpi-card">
            <span class="kpi-label">Pending Owner Approvals</span>
            <strong class="kpi-value" style="color:var(--orange)">${k.pending_owner_approvals}</strong>
            <span class="kpi-hint">${k.pending_ceo_review} waiting at CEO gate</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Connected AI Models</span>
            <strong class="kpi-value" style="color:${k.connected_agents > 0 ? "var(--green)" : "var(--muted)"}">${k.connected_agents} / ${k.total_agents}</strong>
            <span class="kpi-hint">${k.connected_agents === 0 ? "API keys not configured" : "Live providers active"}</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Approved Ready to Run</span>
            <strong class="kpi-value" style="color:var(--green)">${k.approved_ready}</strong>
            <span class="kpi-hint">${k.completed_tasks} completed total</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Monthly API Spend</span>
            <strong class="kpi-value">$${Number(k.monthly_spend_usd || 0).toFixed(2)}</strong>
            <span class="kpi-hint">Cap: $${Number(k.monthly_limit_usd || 0).toFixed(2)} / mo</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Open Bugs & Alerts</span>
            <strong class="kpi-value" style="color:${k.open_bugs ? "var(--red)" : "var(--green)"}">${k.open_bugs}</strong>
            <span class="kpi-hint">${k.unread_notifications} unread notifications</span>
          </div>
        </section>

        <div class="grid-2">
          <section class="card">
            <div class="card-header">
              <h2>Awaiting Your Approval</h2>
              <button type="button" class="btn btn-sm btn-ghost" data-nav="approvals">Open Approval Center</button>
            </div>
            <div class="row-list">
              ${pending.length ? pending.map((t) => `
                <div class="row-item">
                  <div class="row-main">
                    <strong>${esc(t.title)}</strong>
                    <small><code>${esc(t.id)}</code> · Agent: ${esc(t.agent_id)} · Action: <code>${esc(t.action)}</code> · Risk: ${statusPill(t.risk_level)}</small>
                    <small>CEO Note: ${esc(t.ceo_notes || "Escalated")}</small>
                  </div>
                  <div class="row-actions">${taskRowActions(t, stopped)}</div>
                </div>`).join("") : `<div class="empty-state">No tasks awaiting Owner approval.</div>`}
            </div>
          </section>

          <section class="card">
            <div class="card-header">
              <h2>CEO Queue & Ready Executions</h2>
              <button type="button" class="btn btn-sm btn-ghost" data-nav="ceo">CEO Command Center</button>
            </div>
            <div class="row-list">
              ${[...ready, ...ceoQ].length ? [...ready, ...ceoQ].map((t) => `
                <div class="row-item">
                  <div class="row-main">
                    <strong>${esc(t.title)}</strong>
                    <small><code>${esc(t.id)}</code> · ${esc(t.agent_id)} · ${statusPill(t.status)}</small>
                  </div>
                  <div class="row-actions">${taskRowActions(t, stopped)}</div>
                </div>`).join("") : `<div class="empty-state">CEO queue is clear.</div>`}
            </div>
          </section>
        </div>

        <section class="card">
          <div class="card-header">
            <h2>All 8 Agents Status</h2>
            <button type="button" class="btn btn-sm btn-ghost" data-nav="agents">Manage All</button>
          </div>
          <div class="grid-agents">${(data.agents || []).map(agentCard).join("")}</div>
        </section>

        <section class="card">
          <div class="card-header">
            <h2>Recent Immutable Audit Events</h2>
            <button type="button" class="btn btn-sm btn-ghost" data-nav="logs">Full Audit Log</button>
          </div>
          <div class="row-list">
            ${(data.recent_logs || []).slice(0, 6).map((l) => `
              <div class="row-item">
                <div class="row-main">
                  <strong>${esc(l.event)} <span style="color:var(--subtle);font-weight:400">on ${esc(l.target || "*")}</span></strong>
                  <small>Actor: <code>${esc(l.actor)}</code> (${esc(l.actor_type)}) · ${esc(l.timestamp)}</small>
                </div>
                ${statusPill(l.severity)}
              </div>`).join("")}
          </div>
        </section>`;
    },

    ceo(overview, reports) {
      const stopped = Boolean(overview.control_state?.stopped);
      const ceoTasks = overview.pending_ceo_tasks || [];
      return `
        <div class="grid-2">
          <section class="card">
            <div class="card-header">
              <h2>AI CEO Coordination Desk</h2>
              <button type="button" class="btn btn-sm btn-primary" data-gen-daily="1">Generate Daily Summary</button>
            </div>
            <p class="agent-desc">Agent 1 (AI CEO) coordinates Agents 2–8, triages requests, and escalates exact scopes to you. The CEO <strong>cannot</strong> approve tasks or override your authority.</p>
            <div class="flow-strip" style="margin-top:12px">
              <span class="flow-step">Pending CEO: ${ceoTasks.length}</span>
              <span class="flow-step">With Owner: ${(overview.pending_owner_tasks || []).length}</span>
              <span class="flow-step">Ready: ${(overview.approved_tasks || []).length}</span>
            </div>
            <div class="row-list">
              ${ceoTasks.length ? ceoTasks.map((t) => `
                <div class="row-item">
                  <div class="row-main">
                    <strong>${esc(t.title)}</strong>
                    <small><code>${esc(t.id)}</code> · From: ${esc(t.agent_id)} · Action: <code>${esc(t.action)}</code></small>
                    <small>Scope: <code>${esc(JSON.stringify(t.scope))}</code></small>
                  </div>
                  <div class="row-actions">${taskRowActions(t, stopped)}</div>
                </div>`).join("") : `<div class="empty-state">All incoming requests have been triaged by the AI CEO.</div>`}
            </div>
          </section>
          <section class="card">
            <div class="card-header"><h2>Executive Summaries</h2></div>
            <div class="row-list">
              ${(reports || []).slice(0, 6).map((r) => `
                <div class="row-item">
                  <div class="row-main">
                    <strong>${esc(r.title)}</strong>
                    <small>${esc(r.summary)}</small>
                    <small>${esc(r.created_at)} · ${statusPill(r.evidence_status)}</small>
                  </div>
                </div>`).join("") || `<div class="empty-state">No reports yet.</div>`}
            </div>
          </section>
        </div>`;
    },

    agents(agents) {
      return `
        <section class="card">
          <div class="card-header">
            <h2>8-Agent Organization Roster</h2>
            <span class="pill pill-info">All agents report to AI CEO</span>
          </div>
          <div class="grid-agents">${(agents || []).map(agentCard).join("")}</div>
        </section>`;
    },

    agentWorkspace(detail, allAgents) {
      const m = detail.model_config || {};
      const perms = detail.permissions || {};
      return `
        <div class="subnav" aria-label="Select agent">
          ${(allAgents || []).map((a) => `<button type="button" class="tab-btn ${a.id === detail.id ? "active" : ""}" data-open-agent="${esc(a.id)}">#${a.number} ${esc(a.short_label)}</button>`).join("")}
        </div>
        <section class="card">
          <div class="card-header">
            <div style="display:flex;align-items:center;gap:12px">
              <div class="agent-orb" style="background:${esc(detail.accent_color)}">${esc(detail.short_label)}</div>
              <div>
                <h2>#${detail.number} ${esc(detail.name)}</h2>
                <small style="color:var(--muted)">${esc(detail.role)} · Reports to: ${esc(detail.reports_to)}</small>
              </div>
            </div>
            <div class="row-actions">
              ${statusPill(detail.effective_status)}
              <button type="button" class="btn btn-sm btn-secondary" data-agent-toggle-pause="${esc(detail.id)}" data-val="${detail.paused ? "false" : "true"}">${detail.paused ? "Resume" : "Pause"}</button>
              <button type="button" class="btn btn-sm ${detail.disabled ? "btn-success" : "btn-danger"}" data-agent-toggle-disable="${esc(detail.id)}" data-val="${detail.disabled ? "false" : "true"}">${detail.disabled ? "Enable" : "Disable"}</button>
            </div>
          </div>
          <p class="agent-desc">${esc(detail.description)}</p>
        </section>

        <div class="grid-2">
          <section class="card">
            <div class="card-header"><h3>System Instructions</h3></div>
            <textarea id="ws-instructions" rows="5">${esc(detail.system_instructions)}</textarea>
            <div style="margin-top:8px"><button type="button" class="btn btn-sm btn-primary" data-save-instructions="${esc(detail.id)}">Save Instructions</button></div>
          </section>
          <section class="card">
            <div class="card-header"><h3>Model, Skills & Permissions</h3></div>
            <div class="row-list">
              <div class="row-item"><div class="row-main"><strong>AI Model</strong><small>${esc(m.provider)} / <code>${esc(m.model)}</code> (Fallback: ${esc(m.fallback_provider)}/${esc(m.fallback_model)})</small></div>${statusPill(m.status)}</div>
              <div class="row-item"><div class="row-main"><strong>Skills</strong><div class="chip-list" style="margin-top:5px">${(detail.skills || []).map((s) => `<span class="chip">${esc(s)}</span>`).join("")}</div></div></div>
              <div class="row-item"><div class="row-main"><strong>Tools</strong><div class="chip-list" style="margin-top:5px">${(detail.tools || []).map((s) => `<span class="chip">${esc(s)}</span>`).join("")}</div></div></div>
              <div class="row-item"><div class="row-main"><strong>Allowed Actions</strong><div class="chip-list" style="margin-top:5px">${(perms.allowed_actions || []).map((s) => `<span class="chip">${esc(s)}</span>`).join("")}</div></div></div>
              <div class="row-item"><div class="row-main"><strong>Hard Restrictions</strong><small>${esc(perms.summary)} Self-approval: <strong>NO</strong> · Modify permissions: <strong>NO</strong> · Bypass CEO: <strong>NO</strong></small></div></div>
            </div>
          </section>
        </div>

        <div class="grid-2">
          <section class="card">
            <div class="card-header"><h3>Performance, Budget & Task Queue</h3></div>
            <div class="kpi-grid">
              <div class="kpi-card"><span class="kpi-label">Completed</span><strong class="kpi-value">${detail.tasks_completed ?? 0}</strong></div>
              <div class="kpi-card"><span class="kpi-label">Failed</span><strong class="kpi-value">${detail.tasks_failed ?? 0}</strong></div>
              <div class="kpi-card"><span class="kpi-label">Queued</span><strong class="kpi-value">${detail.queue_count ?? 0}</strong></div>
              <div class="kpi-card"><span class="kpi-label">Budget Used</span><strong class="kpi-value">$${Number(detail.budget_used_usd || 0).toFixed(2)}</strong></div>
            </div>
            <div class="row-list">
              ${(detail.tasks || []).slice(0, 6).map((t) => `<div class="row-item"><div class="row-main"><strong>${esc(t.title)}</strong><small><code>${esc(t.id)}</code> · ${esc(t.action)}</small></div>${statusPill(t.status)}</div>`).join("") || `<div class="empty-state">No task history yet.</div>`}
            </div>
          </section>

          <section class="card">
            <div class="card-header"><h3>Memory, Reports & Errors</h3></div>
            <div class="row-list">
              <div class="row-item"><div class="row-main"><strong>Short-term memory</strong><small>${(detail.short_term_memory || []).length} entries</small></div></div>
              <div class="row-item"><div class="row-main"><strong>Long-term memory</strong><small>${(detail.long_term_memory || []).length} entries</small></div></div>
              <div class="row-item"><div class="row-main"><strong>Error history</strong><small>${(detail.error_history || []).length} errors logged</small></div></div>
              ${(detail.reports || []).slice(0, 3).map((r) => `<div class="row-item"><div class="row-main"><strong>${esc(r.title)}</strong><small>${esc(r.summary)}</small></div></div>`).join("")}
            </div>
          </section>
        </div>`;
    },

    approvals(data, stopped) {
      const pending = data.pending_owner_tasks || [];
      const ready = data.approved_tasks || [];
      const ceoQ = data.pending_ceo_tasks || [];
      const apps = data.approvals || [];
      return `
        <section class="card">
          <div class="card-header">
            <h2>Owner Approval Queue</h2>
            <span class="pill pill-warn">${pending.length} awaiting decision</span>
          </div>
          <p class="agent-desc" style="margin-bottom:10px">Each approval is single-use, time-bounded, and cryptographically bound (SHA-256) to the exact agent, action, and scope.</p>
          <div class="row-list">
            ${pending.length ? pending.map((t) => `
              <div class="row-item">
                <div class="row-main">
                  <strong>${esc(t.title)}</strong>
                  <small>Task <code>${esc(t.id)}</code> · Agent: <strong>${esc(t.agent_id)}</strong> · Action: <code>${esc(t.action)}</code> · Risk: ${statusPill(t.risk_level)}</small>
                  <small>Exact scope: <code>${esc(JSON.stringify(t.scope))}</code></small>
                  <small>CEO review: ${esc(t.ceo_notes || "—")}</small>
                </div>
                <div class="row-actions">${taskRowActions(t, stopped)}</div>
              </div>`).join("") : `<div class="empty-state">No tasks currently awaiting Owner approval.</div>`}
          </div>
        </section>

        <div class="grid-2">
          <section class="card">
            <div class="card-header"><h3>Approved — Ready for Single-Use Execution</h3></div>
            <div class="row-list">
              ${ready.length ? ready.map((t) => `<div class="row-item"><div class="row-main"><strong>${esc(t.title)}</strong><small><code>${esc(t.id)}</code> · Approval <code>${esc(t.approval_id)}</code></small></div><div class="row-actions">${taskRowActions(t, stopped)}</div></div>`).join("") : `<div class="empty-state">None ready.</div>`}
            </div>
          </section>
          <section class="card">
            <div class="card-header"><h3>Waiting at AI CEO Gate</h3></div>
            <div class="row-list">
              ${ceoQ.length ? ceoQ.map((t) => `<div class="row-item"><div class="row-main"><strong>${esc(t.title)}</strong><small><code>${esc(t.id)}</code> · ${esc(t.agent_id)}</small></div><div class="row-actions">${taskRowActions(t, stopped)}</div></div>`).join("") : `<div class="empty-state">CEO queue is clear.</div>`}
            </div>
          </section>
        </div>

        <section class="card">
          <div class="card-header"><h3>Issued Approval Ledger</h3></div>
          ${renderTable(
            "cap-approvals",
            "Approval ledger",
            ["Approval ID", "Task", "Agent", "Action", "Status", "Expires"],
            apps.map((a) => `<tr><th><code>${esc(a.id)}</code></th><td data-label="Task"><code>${esc(a.task_id)}</code></td><td data-label="Agent">${esc(a.agent_id)}</td><td data-label="Action"><code>${esc(a.action)}</code></td><td data-label="Status">${statusPill(a.status)}</td><td data-label="Expires">${esc(a.expires_at)}</td></tr>`).join("")
          )}
        </section>`;
    },

    tasks(tasks, stopped) {
      return `
        <section class="card">
          <div class="card-header">
            <h2>Central Task Management (${(tasks || []).length})</h2>
            <button type="button" class="btn btn-sm btn-primary" data-open-new-task="1">+ New Task Request</button>
          </div>
          ${renderTable(
            "cap-tasks",
            "All tasks",
            ["Task ID", "Title", "Agent", "Action", "Risk", "Status", "Controls"],
            (tasks || []).map((t) => `<tr>
              <th><code>${esc(t.id)}</code></th>
              <td data-label="Title"><strong>${esc(t.title)}</strong><small style="color:var(--muted);display:block">${esc(t.description || "")}</small></td>
              <td data-label="Agent">${esc(t.agent_id)}</td>
              <td data-label="Action"><code>${esc(t.action)}</code></td>
              <td data-label="Risk">${statusPill(t.risk_level)}</td>
              <td data-label="Status">${statusPill(t.status)}</td>
              <td data-label="Controls"><div class="row-actions">${taskRowActions(t, stopped)}</div></td>
            </tr>`).join("")
          )}
        </section>`;
    },

    communications(convos, agents) {
      return `
        <div class="grid-2">
          <section class="card">
            <div class="card-header"><h2>Log Internal Instruction</h2></div>
            <form id="form-msg">
              <label class="field"><span>From</span><select id="msg-from"><option value="owner">Owner</option>${(agents || []).map((a) => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join("")}</select></label>
              <label class="field"><span>To</span><select id="msg-to">${(agents || []).map((a) => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join("")}<option value="owner">Owner</option></select></label>
              <label class="field"><span>Message</span><textarea id="msg-body" rows="3" required placeholder="Internal instruction only — never contacts external clients."></textarea></label>
              <button type="submit" class="btn btn-primary btn-sm">Send Internal Message</button>
            </form>
          </section>
          <section class="card">
            <div class="card-header"><h2>Communication History</h2></div>
            <div class="row-list">
              ${(convos || []).map((c) => `
                <div class="row-item">
                  <div class="row-main">
                    <strong><code>${esc(c.from_agent)}</code> → <code>${esc(c.to_agent)}</code> ${c.task_id ? `<span class="pill pill-muted">${esc(c.task_id)}</span>` : ""}</strong>
                    <small>${esc(c.message)}</small>
                    <small style="color:var(--subtle)">${esc(c.created_at)} · ${esc(c.channel || "internal")}</small>
                  </div>
                </div>`).join("") || `<div class="empty-state">No communications yet.</div>`}
            </div>
          </section>
        </div>`;
    },

    genericCenter(title, desc, agentId, defaultAction, items, headers, rowFn, reports) {
      return `
        <section class="card">
          <div class="card-header">
            <div><h2>${esc(title)}</h2><small style="color:var(--muted)">${esc(desc)}</small></div>
            <button type="button" class="btn btn-sm btn-primary" data-quick-task="${esc(agentId)}" data-quick-action="${esc(defaultAction)}">Request ${esc(defaultAction)} Task</button>
          </div>
          ${renderTable(`cap-${agentId}`, title, headers, (items || []).map(rowFn).join(""))}
        </section>
        <section class="card">
          <div class="card-header"><h3>Agent Reports</h3></div>
          <div class="row-list">
            ${(reports || []).map((r) => `
              <div class="row-item">
                <div class="row-main">
                  <strong>${esc(r.title)}</strong>
                  <small>${esc(r.summary)}</small>
                  <small>${esc(r.created_at)} · ${statusPill(r.evidence_status)}</small>
                </div>
              </div>`).join("") || `<div class="empty-state">No reports filed by this agent yet.</div>`}
          </div>
        </section>`;
    },

    finance(budget) {
      const s = budget.summary || {};
      const mPct = s.monthly_limit_usd > 0 ? Math.min(100, (s.monthly_spend_usd / s.monthly_limit_usd) * 100) : 0;
      const dPct = s.daily_limit_usd > 0 ? Math.min(100, (s.daily_spend_usd / s.daily_limit_usd) * 100) : 0;
      return `
        <section class="kpi-grid">
          <div class="kpi-card"><span class="kpi-label">Monthly Spend</span><strong class="kpi-value">$${Number(s.monthly_spend_usd || 0).toFixed(4)}</strong><div class="progress-track"><div class="progress-fill" style="width:${mPct}%"></div></div><span class="kpi-hint">Limit: $${Number(s.monthly_limit_usd || 0).toFixed(2)}</span></div>
          <div class="kpi-card"><span class="kpi-label">Daily Spend</span><strong class="kpi-value">$${Number(s.daily_spend_usd || 0).toFixed(4)}</strong><div class="progress-track"><div class="progress-fill" style="width:${dPct}%"></div></div><span class="kpi-hint">Limit: $${Number(s.daily_limit_usd || 0).toFixed(2)}</span></div>
          <div class="kpi-card"><span class="kpi-label">Hard Stop Guard</span><strong class="kpi-value" style="color:${s.hard_stop_enabled ? "var(--green)" : "var(--orange)"}">${s.hard_stop_enabled ? "ENABLED" : "OFF"}</strong><span class="kpi-hint">Blocks executions over cap</span></div>
        </section>
        <div class="grid-2">
          <section class="card">
            <div class="card-header"><h2>Update Budget Limits</h2></div>
            <form id="form-budget">
              <div class="form-grid">
                <label class="field"><span>Monthly Cap (USD)</span><input id="bud-month" type="number" step="0.5" min="0" value="${Number(s.monthly_limit_usd || 50)}"></label>
                <label class="field"><span>Daily Cap (USD)</span><input id="bud-day" type="number" step="0.5" min="0" value="${Number(s.daily_limit_usd || 5)}"></label>
              </div>
              <label style="display:flex;align-items:center;gap:8px;margin-bottom:12px"><input id="bud-hard" type="checkbox" ${s.hard_stop_enabled ? "checked" : ""}><span>Enforce hard-stop before executing over budget</span></label>
              <button type="submit" class="btn btn-primary btn-sm">Save Budget Policy</button>
            </form>
          </section>
          <section class="card">
            <div class="card-header"><h2>Invoices & Payment Records</h2></div>
            <div class="row-list">
              ${[...(budget.invoices || []), ...(budget.payments || [])].map((x) => `<div class="row-item"><div class="row-main"><strong><code>${esc(x.id)}</code> · ${esc(x.client_name || x.notes || "Record")}</strong><small>$${Number(x.amount_usd || 0).toFixed(2)} · ${esc(x.notes || "")}</small></div>${statusPill(x.status)}</div>`).join("") || `<div class="empty-state">No invoices or payments.</div>`}
            </div>
          </section>
        </div>`;
    },

    memory(items) {
      return `
        <div class="grid-2">
          <section class="card">
            <div class="card-header"><h2>Add Company Memory Entry</h2></div>
            <form id="form-memory">
              <div class="form-grid">
                <label class="field"><span>Scope</span><select id="mem-scope"><option value="company">Company</option><option value="long_term">Long-Term</option><option value="short_term">Short-Term</option></select></label>
                <label class="field"><span>Agent</span><input id="mem-agent" type="text" value="ceo"></label>
              </div>
              <label class="field"><span>Key</span><input id="mem-key" type="text" required placeholder="e.g., pricing_policy"></label>
              <label class="field"><span>Content</span><textarea id="mem-content" rows="3" required></textarea></label>
              <button type="submit" class="btn btn-primary btn-sm">Save Memory</button>
            </form>
          </section>
          <section class="card">
            <div class="card-header"><h2>Unified Memory Vault (${(items || []).length})</h2></div>
            <div class="row-list">
              ${(items || []).map((m) => `<div class="row-item"><div class="row-main"><strong>${esc(m.key)} ${statusPill(m.scope)}</strong><small>${esc(m.content)}</small><small style="color:var(--subtle)">Agent: ${esc(m.agent_id)} · ${esc(m.created_at)}</small></div><button type="button" class="btn btn-sm btn-danger" data-del-mem="${esc(m.id)}">Delete</button></div>`).join("") || `<div class="empty-state">Memory is empty.</div>`}
            </div>
          </section>
        </div>`;
    },

    models(data) {
      const cfg = data.config || {};
      const providers = cfg.providers || {};
      return `
        <section class="card">
          <div class="card-header">
            <h2>AI Provider Connections</h2>
            ${statusPill(cfg.any_live_provider ? "connected" : "unconfigured")}
          </div>
          <p class="agent-desc" style="margin-bottom:12px">API keys are read <strong>strictly from server-side environment variables</strong>. Keys are never sent to the browser. Unconfigured providers honestly report <code>unconfigured</code>.</p>
          <div class="grid-agents">
            ${Object.entries(providers).map(([k, p]) => `
              <div class="agent-card">
                <div class="agent-card-top">
                  <div class="agent-card-title"><h3>${esc(p.label)}</h3><small>Env var: <code>${esc(p.env_var)}</code></small></div>
                  ${statusPill(p.configured ? "connected" : "unconfigured")}
                </div>
                <div class="chip-list">${(p.models || []).map((m) => `<span class="chip">${esc(m)}</span>`).join("")}</div>
              </div>`).join("")}
          </div>
        </section>
        <div class="grid-2">
          <section class="card">
            <div class="card-header"><h3>Default & Fallback Model Config</h3></div>
            <form id="form-models">
              <div class="form-grid">
                <label class="field"><span>Default Provider</span><select id="mod-def-prov"><option value="gemini" ${cfg.default_provider === "gemini" ? "selected" : ""}>gemini</option><option value="openai" ${cfg.default_provider === "openai" ? "selected" : ""}>openai</option><option value="anthropic" ${cfg.default_provider === "anthropic" ? "selected" : ""}>anthropic</option></select></label>
                <label class="field"><span>Default Model</span><input id="mod-def-name" type="text" value="${esc(cfg.default_model || "gemini-2.5-flash")}"></label>
                <label class="field"><span>Fallback Provider</span><select id="mod-fb-prov"><option value="unconfigured" ${cfg.fallback_provider === "unconfigured" ? "selected" : ""}>unconfigured</option><option value="gemini" ${cfg.fallback_provider === "gemini" ? "selected" : ""}>gemini</option><option value="openai" ${cfg.fallback_provider === "openai" ? "selected" : ""}>openai</option><option value="anthropic" ${cfg.fallback_provider === "anthropic" ? "selected" : ""}>anthropic</option></select></label>
                <label class="field"><span>Fallback Model</span><input id="mod-fb-name" type="text" value="${esc(cfg.fallback_model || "none")}"></label>
              </div>
              <button type="submit" class="btn btn-primary btn-sm">Save Model Config</button>
            </form>
          </section>
          <section class="card">
            <div class="card-header"><h3>Recent API Usage Metering</h3></div>
            ${renderTable(
              "cap-usage",
              "API usage",
              ["Agent", "Provider", "Model", "Status", "Cost"],
              (data.usage || []).slice(0, 15).map((u) => `<tr><th>${esc(u.agent_id)}</th><td data-label="Provider">${esc(u.provider)}</td><td data-label="Model"><code>${esc(u.model)}</code></td><td data-label="Status">${statusPill(u.status)}</td><td data-label="Cost">$${Number(u.estimated_cost_usd || 0).toFixed(6)}</td></tr>`).join("")
            )}
          </section>
        </div>`;
    },

    security(sec) {
      return `
        <div class="grid-2">
          <section class="card">
            <div class="card-header"><h2>Enforced Backend Security Invariants</h2></div>
            <div class="row-list">
              ${(sec.invariants || []).map((inv) => `<div class="row-item"><div class="row-main"><strong>${esc(inv.name)}</strong></div>${inv.enforced ? `<span class="pill pill-ok">Enforced</span>` : `<span class="pill pill-warn">Flag Enabled</span>`}</div>`).join("")}
            </div>
          </section>
          <section class="card">
            <div class="card-header"><h2>Database Rules & Critical Events</h2></div>
            <p class="agent-desc" style="margin-bottom:10px">${esc(sec.firestore_rules_summary)}</p>
            <div class="row-list">
              ${(sec.critical_events || []).slice(0, 8).map((e) => `<div class="row-item"><div class="row-main"><strong>${esc(e.event)}</strong><small>Actor: <code>${esc(e.actor)}</code> · Target: ${esc(e.target)} · ${esc(e.timestamp)}</small></div>${statusPill(e.severity)}</div>`).join("") || `<div class="empty-state">No critical security events recorded.</div>`}
            </div>
          </section>
        </div>`;
    },

    logs(logs) {
      return `
        <section class="card">
          <div class="card-header"><h2>Immutable Activity & Audit Logs (${(logs || []).length})</h2></div>
          ${renderTable(
            "cap-logs",
            "Audit logs",
            ["Time", "Actor", "Event", "Target", "Severity"],
            (logs || []).map((l) => `<tr><th>${esc(l.timestamp)}</th><td data-label="Actor"><code>${esc(l.actor)}</code></td><td data-label="Event">${esc(l.event)}</td><td data-label="Target"><code>${esc(l.target || "*")}</code></td><td data-label="Severity">${statusPill(l.severity)}</td></tr>`).join("")
          )}
        </section>`;
    },

    notifications(notifs) {
      return `
        <section class="card">
          <div class="card-header">
            <h2>Notification Center</h2>
            <button type="button" class="btn btn-sm btn-secondary" data-read-all="1">Mark All Read</button>
          </div>
          <div class="row-list">
            ${(notifs || []).map((n) => `
              <div class="row-item">
                <div class="row-main">
                  <strong>${n.read ? "" : "● "}${esc(n.title)}</strong>
                  <small>${esc(n.message)}</small>
                  <small style="color:var(--subtle)">${esc(n.created_at)} · ${esc(n.category)}</small>
                </div>
                <div class="row-actions">${statusPill(n.severity)}${n.read ? "" : `<button type="button" class="btn btn-sm btn-ghost" data-read-notif="${esc(n.id)}">Mark Read</button>`}</div>
              </div>`).join("") || `<div class="empty-state">No notifications.</div>`}
          </div>
        </section>`;
    },

    settings(data, backups) {
      const p = data.company_profile || {};
      const ctrl = data.control_state || {};
      const cols = data.collection_stats || {};
      return `
        <div class="grid-2">
          <section class="card">
            <div class="card-header"><h2>Company & Approval Settings</h2></div>
            <form id="form-settings">
              <label class="field"><span>Company Name</span><input id="set-name" type="text" value="${esc(p.company_name || "")}"></label>
              <div class="form-grid">
                <label class="field"><span>Timezone</span><input id="set-tz" type="text" value="${esc(p.timezone || "Asia/Kolkata")}"></label>
                <label class="field"><span>Primary Market</span><input id="set-mkt" type="text" value="${esc(p.primary_market || "India & Global")}"></label>
              </div>
              <label class="field"><span>Default Approval TTL (seconds)</span><input id="set-ttl" type="number" min="60" max="604800" value="${Number(ctrl.default_approval_ttl_seconds || 3600)}"></label>
              <button type="submit" class="btn btn-primary btn-sm">Save Settings</button>
            </form>
          </section>
          <section class="card">
            <div class="card-header">
              <h2>Backups & Snapshots</h2>
              <button type="button" class="btn btn-sm btn-primary" data-create-backup="1">Create Backup Now</button>
            </div>
            <div class="row-list">
              ${(backups || []).map((b) => `<div class="row-item"><div class="row-main"><strong><code>${esc(b.filename)}</code></strong><small>${b.size_bytes} bytes · SHA-256: <code>${esc(b.sha256)}</code></small></div></div>`).join("") || `<div class="empty-state">No backup snapshots yet.</div>`}
            </div>
          </section>
        </div>
        <section class="card">
          <div class="card-header"><h2>23 Structured Collections (Active Record Counts)</h2></div>
          <div class="chip-list">
            ${Object.entries(cols).map(([k, v]) => `<span class="chip"><code>${esc(k)}</code>: <strong>${v}</strong></span>`).join("")}
          </div>
        </section>`;
    },
  };
})();
