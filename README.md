# IntentFlow — WebIntentOS (SNH'26 | Challenge SNH-WD-05)

**IntentFlow** is an intent-native **Smart Academic Management Platform** built for **SNH-WD-05 — WebIntentOS: Intent-Based Web Navigation**.

Rather than functioning as a standalone chatbot, IntentFlow translates natural-language administrative goals into permission-checked, user-approved, verified, and auditable application workflows that update the live UI from SQLite records:

```text
Natural Language Goal
  → Intent Understanding
  → Entity & Parameter Extraction (with DB Resolution & Session Context)
  → Permission Validation
  → DAG Workflow Planning
  → User Approval / Rejection
  → Controlled Workflow Execution
  → Post-Action Result Verification
  → Dynamic Intent-Based UI Update & Report Export
  → Immutable Audit Trail
```

---

## Key Features

- **Landing Page & Architecture Overview (`/` & `/overview`):** Public SaaS landing page explaining IntentFlow (`WebIntentOS — Intent-Based Web Navigation`), the 9-stage workflow lifecycle, RBAC governance, and a **Get Started** flow into `/login`.
- **Role-Based Academic Administration:** Session-authenticated admin portal (`ADMIN`, `SUPER_ADMIN`) with CSRF form protection, HttpOnly/SameSite session cookies, and HTTP security headers.
- **Academic CRUD & Analytics:** Full management interfaces and REST APIs for **Students**, **Subjects**, **Marks**, **Attendance**, and **Student Academic Profiles**, plus a real-time SQLite-backed **Dashboard** with workflow execution KPIs, success/failure rates, intent usage charts, and recent activity feed.
- **Judge Demo Mode (`/demo`):** Authenticated guided showcase presenting all 6 predefined academic scenarios with visible backend RBAC validation, interactive approval, one-click execution, live 9-stage status indicators, verified tables, and audit links.
- **Hybrid AI Intent & Clarification Engine:** 18 registered intents (including semester-wise performance & attendance-vs-marks comparison), multi-phrasing equivalence, goal/constraint/expected-result analysis, confidence calibration with uncertainty guard, interactive clarification options (`POST /api/workflow/clarify/<workflow_id>`), and multi-turn session context.
- **Self-Correcting Workflow Planner & Executor:** Predefined 35-action registry, Kahn's DAG topological dependency resolver, risk classification (`LOW`–`CRITICAL`), backend permission & approval binding, idempotent execution, safe failure diagnostics & recovery strategies, step-level retry (`POST /api/workflow/retry/<execution_id>`), post-action invariant verification, and CSV/PDF report exports.
- **Dynamic Intent Console (9-Stage Live Visualization):** State-driven console (`IDLE` → `PROCESSING` → `WAITING_FOR_APPROVAL` → `EXECUTING` → `VERIFYING` → `COMPLETED` / `NO_RESULTS` / `FAILED`) showing live `PENDING`, `RUNNING`, `SUCCESS`, `FAILED`, `BLOCKED` status badges across all 9 lifecycle stages and intent-specific interactive tables (search, sort, pagination).
- **Intelligent Audit Trail (`/audit`):** Immutable lifecycle audit logs, chronological timeline inspection (`/audit/<id>`), role-scoped RBAC, multi-filter search, and formula-safe CSV export.

---

## Technology Stack

- **Frontend:** HTML5, CSS3, JavaScript (ES6), Bootstrap 5.3, Bootstrap Icons, Chart.js 4
- **Backend:** Python 3.11, Flask 3.1, Flask-SQLAlchemy 3.1, python-dotenv, ReportLab 5
- **Database:** SQLite (`database/intentflow.db`) with foreign-key enforcement (`PRAGMA foreign_keys=ON`) and indexed ORM models

---

## Project Structure

```text
WebIntentOS/
├── app.py                        # Flask app factory, security headers & JSON error handlers
├── config.py                     # Environment, DB, policy, and session cookie configuration
├── requirements.txt              # Python dependencies
├── .env.example                  # Sample environment variables
├── README.md                     # Documentation
│
├── database/
│   ├── init_db.py                # Idempotent table creation & safe SQLite migrations
│   └── seed.py                   # Idempotent academic & admin demo seeder
│
├── models/
│   ├── __init__.py               # SQLAlchemy setup & SQLite FK pragma
│   ├── user.py                   # User model (ADMIN, SUPER_ADMIN)
│   ├── student.py                # Student model
│   ├── subject.py                # Subject model
│   ├── marks.py                  # Mark model with pass-threshold evaluation
│   ├── attendance.py             # Attendance model with auto-percentage calculation
│   ├── workflow.py               # Persisted Workflow plan & approval model
│   ├── execution.py              # WorkflowExecution & WorkflowExecutionStep models
│   └── audit.py                  # Immutable AuditLog model with timeline events
│
├── services/
│   ├── auth_service.py           # Credential authentication & admin seeding
│   ├── database_service.py       # Reusable ORM query helpers
│   ├── academic_service.py       # Academic CRUD, pagination, profiles & analytics
│   ├── intent_registry.py        # 18 supported intents & validation schemas
│   ├── intent_classifier.py      # Hybrid intent classifier, confidence levels & uncertainty gate
│   ├── clarification_engine.py   # Interactive clarification prompts & option generation
│   ├── entity_extractor.py       # Student, subject, branch, semester, section extraction
│   ├── entity_resolver.py        # DB-aware student/subject resolution & disambiguation
│   ├── context_manager.py        # Per-user session context & clarification continuity
│   ├── parameter_extractor.py    # Operators, multi-conditions, dates & report formats
│   ├── intent_validator.py       # Range, conflict, uncertainty & ambiguity validation
│   ├── intent_engine.py          # Main NLP parsing & goal analysis orchestrator
│   ├── workflow_registry.py      # 35 predefined safe workflow actions
│   ├── workflow_builder.py       # Intent-to-DAG step builder
│   ├── dependency_resolver.py    # Kahn's topological sort & cycle detection
│   ├── workflow_validator.py     # Action, schema, permission & risk validator
│   ├── workflow_serializer.py    # Structured workflow JSON serializer
│   ├── workflow_planner.py       # Workflow planning, clarification revision & persistence
│   ├── recovery_engine.py        # Safe error classification & recovery strategy engine
│   ├── execution_context.py      # Isolated per-run intermediate data store
│   ├── execution_validator.py    # Backend RBAC, ownership & approval revalidator
│   ├── action_executor.py        # Registered action handlers wired to SQLAlchemy ORM
│   ├── result_verifier.py        # Post-action output & condition invariant verifier
│   ├── execution_monitor.py      # Step/execution lifecycle persistence & cancellation
│   ├── execution_logger.py       # Execution audit trail bridge
│   ├── workflow_executor.py      # Execution, step-retry recovery, approval & rejection engine
│   └── audit_service.py          # Lifecycle event recorder, RBAC queries, stats & CSV export
│
├── routes/
│   ├── __init__.py               # Blueprint registration, CSRF & RBAC decorators
│   ├── auth_routes.py            # /login, /logout
│   ├── main_routes.py            # /, /overview, /dashboard, /demo (Judge Demo Mode)
│   ├── academic_routes.py        # /students, /students/<id>, /subjects, /marks, /attendance
│   ├── api_routes.py             # Academic CRUD & analytics REST APIs
│   ├── intent_routes.py          # /api/intent/* endpoints
│   ├── workflow_routes.py        # /api/workflow/plan, clarify, supported-actions, status
│   ├── execution_routes.py       # /api/workflow/approve, reject, execute, retry, cancel, export
│   └── audit_routes.py           # /audit, /audit/<id>, /api/audit/*
│
├── templates/                    # Bootstrap 5 Jinja2 templates (including landing.html, demo.html)
├── static/                       # Custom CSS & modular JavaScript (`app.js`, `intent_console.js`, `demo_mode.js`)
└── tests/                        # Unit, integration, security & E2E test suites
```

---

## Installation & Setup

### 1. Create and Activate a Virtual Environment

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure Environment Variables (Optional)

```powershell
Copy-Item .env.example .env
```

If `.env` is omitted, `config.py` uses safe local development defaults and stores SQLite at `database/intentflow.db`.

---

## Database Initialization & Seeding

Initialize all tables (and apply safe additive migrations if upgrading):

```bash
python -m database.init_db
```

Seed the database idempotently (2 admins, 8 CSE subjects across Sem 5–6, 22 CSE students, 88 marks, 88 attendance records):

```bash
python -m database.seed
```

---

## Running & Login Instructions

Start the Flask server:

```bash
python app.py
```

Open **http://127.0.0.1:5000** in your browser and sign in with:

- **ADMIN:** `admin@intentflow.edu` / `admin123`
- **SUPER_ADMIN:** `superadmin@intentflow.edu` / `superadmin123`

---

## API Documentation (Authenticated)

### Academic CRUD & Analytics
- `GET/POST /api/students`, `GET/PUT/DELETE /api/students/<id>`
- `GET/POST /api/subjects`, `PUT/DELETE /api/subjects/<id>`
- `GET/POST /api/marks`, `PUT /api/marks/<id>`
- `GET/POST /api/attendance`, `PUT /api/attendance/<id>`
- `GET /api/dashboard/analytics`

### Intent & Extraction Engine
- `POST /api/intent/parse` — Parse natural-language instruction (`{"message": "..."}`), returning `intent_analysis`, confidence, clarification options & uncertainty flags
- `GET /api/intent/supported-intents` — List 18 supported intents
- `GET /api/intent/context` / `POST /api/intent/context/reset` — Inspect or reset session context

### Workflow Planner & Executor
- `POST /api/workflow/plan` — Generate validated DAG workflow plan (or `NEEDS_CLARIFICATION` with interactive options)
- `POST /api/workflow/clarify/<workflow_id>` — Apply clarification reply/option to update the original workflow while preserving parameters
- `GET /api/workflow/supported-actions` — List 35 predefined actions
- `GET /api/workflow/status/<workflow_id>` / `GET /api/workflow/plan/<workflow_id>`
- `POST /api/workflow/approve/<workflow_id>` / `POST /api/workflow/reject/<workflow_id>`
- `POST /api/workflow/execute/<workflow_id>` / `POST /api/workflow/retry/<execution_id>` / `POST /api/workflow/cancel/<execution_id>`
- `GET /api/workflow/execution/<execution_id>` / `/steps` (9-stage live status + failure diagnostics) / `/export?format=csv|pdf`
- `GET /api/workflow/executions`

### Audit Trail
- `GET /api/audit` — Paginated, searchable, filterable audit logs
- `GET /api/audit/<id>` — Full audit details & chronological timeline (`PUT`/`PATCH`/`DELETE` blocked with `403`)
- `GET /api/audit/stats` — Real DB audit metrics
- `GET /api/audit/workflow/<workflow_id>` — Audit history for one workflow
- `GET /api/audit/export` — Filtered CSV export

---

## Hackathon Demo Walkthrough & Manual Testing

1. Open **[http://127.0.0.1:5000](http://127.0.0.1:5000)** to view the public **IntentFlow — WebIntentOS** Landing Page and click **Get Started**.
2. Sign in using `admin@intentflow.edu` / `admin123` (or `superadmin@intentflow.edu` / `superadmin123`).
3. **Judge Demo Mode (`/demo`)**: Open **Judge Demo Mode** from the sidebar or top header to step through any of the 6 predefined academic scenarios via **Interactive Approval** or **One-Click Run** while watching live RBAC checks and the 9-stage pipeline with timestamps.
4. **Core & Analytics Demo Scenarios** (click any **Demo Scenarios** chip in the Dashboard **Command Console**):
   - *Attendance < 75%*: `"Find students with attendance below 75%."`
   - *Failed > 2 Subjects*: `"Find students who failed more than two subjects."`
   - *Semester Performance*: `"Show semester-wise student performance."`
   - *Marks < 50%*: `"Find students with marks below 50."`
   - *Performance Report*: `"Generate academic performance report as PDF."`
   - *Compare Att. & Marks*: `"Compare attendance and marks."`
3. **Interactive Clarification Demo**: Click **Clarification Demo** (`"Show students with low marks."`) → click **Preview Workflow** → pick **`5th Semester (Marks < 50%)`** or type `"5th semester"` → observe the original workflow update (`Version 2`), then **Approve Workflow** and **Execute Workflow**.
4. **Follow-up Context Test**: Run `"Show 5th semester CSE students."` → then submit `"What about 6th semester?"` → notice `Context Applied` preserves `branch=CSE`.
5. **9-Stage Live Visualization & Audit**: Watch all 9 stages (`Intent Detection` through `Audit Recording`) transition across `PENDING` / `RUNNING` / `SUCCESS` / `FAILED` / `BLOCKED`, then click **View Audit Record** to inspect the immutable audit trail.

---

## Running Automated Tests

```bash
python -m unittest discover -s tests -v
```
