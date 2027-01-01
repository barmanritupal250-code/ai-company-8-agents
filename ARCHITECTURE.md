# Architecture Blueprint — 8-Agent AI Company Management Platform

## 1. Core Flow & Trust Boundaries

```text
+-------------------------------------------------------------------------+
|                    FRONTEND (Unified SPA — 24 Pages)                    |
|  Owner Browser (Desktop / Redmi 13 Android)                             |
|  - Zero API keys in frontend                                            |
|  - Sends verified Bearer token (Google ID token or local_dev HMAC token)|
+------------------------------------+------------------------------------+
                                     | HTTPS / REST JSON
+------------------------------------v------------------------------------+
|                 CENTRALIZED FASTAPI BACKEND (Port 8080)                 |
|  - AuthMiddleware (verified identity only — never trusts body uid/role) |
|  - ApprovalEngine (single-use, TTL, SHA-256 scope, CEO gate, stop lock) |
|  - BudgetController (daily/monthly/per-agent caps)                      |
|  - AIModelManager (server-side provider adapters + fallback + metering) |
|  - AgentOrchestrator (CEO + 7 modular agents)                           |
|  - MemoryManager, NotificationEngine, FileManager, ReportGenerator      |
|  - AuditLogger (append-only event history)                              |
|  - BackupManager (JSON snapshot export & integrity check)               |
+------------------------------------+------------------------------------+
                                     | Admin SDK / Atomic Transaction
+------------------------------------v------------------------------------+
|          DATABASE (23 Structured Collections — Firestore Schema)        |
|  LocalDev: LocalStore (thread-safe atomic file persistence)             |
|  Cloud:    FirestoreStore (Google Cloud Firestore w/ transactions)      |
|  Rules:    firestore.rules (owner read-only; allow write: if false)     |
+-------------------------------------------------------------------------+
```

## 2. The 23 Collections

`users`, `agents`, `agent_roles`, `agent_permissions`, `projects`, `tasks`,
`approvals`, `conversations`, `agent_memory`, `reports`, `files`, `bug_reports`,
`test_results`, `clients`, `leads`, `proposals`, `invoices`, `payment_records`,
`notifications`, `activity_logs`, `api_usage`, `budget_records`, `system_settings`.

## 3. Agent Authorization Matrix

| Agent ID | Name | Allowed Actions | Forbidden Without Explicit Owner Approval |
| --- | --- | --- | --- |
| `ceo` | AI CEO | `report`, `coordinate`, `review`, `forward_approval`, `assign_approved` | Approving tasks, overriding Owner, changing permissions, spending |
| `idea` | AI Idea Generator | `research`, `generate_idea`, `score_idea`, `report` | Code writes, deployments, external messages, payments |
| `planner` | AI Project Planner | `plan`, `design_schema`, `define_api`, `create_task_plan`, `report` | Code execution, deployments, external messages, payments |
| `developer` | AI Full-Stack Developer | `write_code`, `build`, `fix_bug`, `submit_test`, `deploy`, `report` | Deploying/publishing, unapproved file access, external messages |
| `tester` | AI Quality Tester | `test`, `regression_test`, `report` | Modifying production code, deploying, external messages |
| `bughunter` | AI Bug Hunter | `analyze`, `file_bug`, `verify_fix`, `report` | Deploying, self-closing unverified bugs, external messages |
| `sales` | AI Marketing & Client Sales | `research_leads`, `draft`, `prepare_proposal`, `send_external`, `report` | Sending emails/proposals, contacting clients, invoices/charges |
| `research` | AI Market Research & Demand Analyst | `research`, `analyze_market`, `compare_competitors`, `report` | Inventing statistics, deploying, external messages, payments |

## 4. Security Invariants Enforced Server-Side

1. **Identity integrity:** Caller identity always comes from verified token (Firebase/Google ID token in cloud, HMAC-signed Owner token in local preview). Request bodies never determine `uid` or `owner`.
2. **CEO gate:** Tasks enter `with_ceo`. Even the Owner cannot decide until CEO forwards (`with_owner`) — preventing rogue direct bypasses.
3. **Owner exclusivity:** Only verified `owner` can approve, reject, request changes, pause/resume/disable agents, trigger Emergency Stop, modify budgets, or change model configs.
4. **Atomic single-use approvals:** Approval records bind `(task_id, agent_id, action, sha256(scope), expires_at, used=False)`. Execution marks `used=True` transactionally before side effects.
5. **Emergency Stop irreversibility:** Triggering Emergency Stop sets `stopped=True` AND invalidates every pending/unused approval. Resuming never revives prior approvals.
6. **Zero self-elevation:** No agent can approve its own task, mutate `agent_permissions`, or invoke another agent's restricted tool.
7. **Zero secret leakage:** API keys live strictly in server environment variables / Secret Manager and are never serialized to frontend clients or logs.
