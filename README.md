# AI Company Management Platform (8-Agent Enterprise Command Center)

One integrated full-stack web application uniting **1 Owner Dashboard**, **1 AI CEO**, **7 specialized AI agents**, **1 centralized FastAPI backend**, **1 transactional approval engine**, and **23 structured Firestore-compatible collections**.

> **Current Runtime Mode (Local Safe Mode):**
> This build runs locally with a persistent atomic JSON store (`data/company_db.json`) so every workflow, permission boundary, audit log, and UI page works immediately without incurring cloud charges or connecting paid APIs.
> - **Cloud Firestore:** Adapter ready (`FirestoreStore`) — not connected until Owner approves cloud setup.
> - **Google Sign-In:** Verifier ready (`verify_google_token`) — running explicit `local_dev` Owner session locally (automatically disabled on Cloud Run when `K_SERVICE` is set).
> - **AI Model APIs:** Multi-provider adapter ready (`AIModelManager`) — reports `unconfigured` when server-side API keys are absent. Never fakes live connections or invents market statistics.

## Strict Authorization Workflow

```text
Agent Request -> AI CEO Review & Forward -> Owner Approval Center
    -> [Approve (scoped, single-use, TTL) | Reject | Request Changes]
    -> Server-Side Transactional Approval Verification (agent + action + SHA-256 scope + expiry + not paused/stopped + budget)
    -> Agent Execution -> Report -> AI CEO Summary -> Owner
```

Every rule is enforced in server-side Python code (`backend/approval/engine.py` and `backend/auth/service.py`), never solely in prompts or UI buttons.

## Directory Structure

```text
ai-company/
├── ARCHITECTURE.md
├── README.md
├── Dockerfile
├── requirements.txt
├── .env.example
├── .gitignore
├── .gcloudignore
├── firestore.rules
├── firebase-blueprint.json
├── backend/
│   ├── __init__.py
│   ├── config.py              # Environment config, Cloud Run safety guards
│   ├── database.py            # 23 collections: LocalStore (atomic) + FirestoreStore
│   ├── audit/
│   │   ├── __init__.py
│   │   └── logger.py          # Immutable audit trail & activity logging
│   ├── auth/
│   │   ├── __init__.py
│   │   └── service.py         # Google ID token verifier, local owner token, RBAC
│   ├── approval/
│   │   ├── __init__.py
│   │   └── engine.py          # Strict single-use scoped ApprovalEngine + CEO gate
│   ├── budget/
│   │   ├── __init__.py
│   │   └── controller.py      # Budget limits, spend tracking, hard-stop guard
│   ├── models/
│   │   ├── __init__.py
│   │   └── manager.py         # Multi-provider AI Model Manager + fallback + cost tracker
│   ├── memory/
│   │   ├── __init__.py
│   │   └── manager.py         # Unified short-term & long-term company memory
│   ├── notify/
│   │   ├── __init__.py
│   │   └── engine.py          # Owner notifications & daily summary generator
│   ├── files/
│   │   ├── __init__.py
│   │   └── manager.py         # Sandboxed workspace file metadata & version manager
│   ├── reports/
│   │   ├── __init__.py
│   │   └── generator.py       # CEO, executive, testing, bug, market & daily reports
│   ├── backup/
│   │   ├── __init__.py
│   │   └── manager.py         # Safe snapshot backup & restore verification
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── base.py            # BaseAgent contract, permissions, state tracking
│   │   ├── registry.py        # All 8 agents (CEO, Idea, Planner, Dev, Tester, BugHunter, Sales, Research)
│   │   ├── orchestrator.py    # Agent coordination, task lifecycle, emergency stop
│   │   └── specialized.py     # Modular execution handlers for each of the 8 agents
│   └── main.py                # Unified FastAPI app (REST API + static frontend SPA)
├── frontend/
│   ├── index.html             # Single integrated SPA shell (mobile-first / Redmi 13 ready)
│   ├── styles.css             # Dark navy enterprise command center design system
│   ├── app.js                 # Router, state manager, API client, 24 page renderers
│   └── pages.js               # Specialized workspace & domain center renderers
└── tests/
    └── test_platform.py       # End-to-end tests: auth, approval, RBAC, API, emergency stop, audit
```

## Quick Start (Local Safe Mode)

```bash
cd /home/antigravity/ai-company
python3 -m uvicorn backend.main:app --host 127.0.0.1 --port 8080
```

## Running Tests

```bash
cd /home/antigravity/ai-company
python3 -m unittest discover -s tests -v
```
