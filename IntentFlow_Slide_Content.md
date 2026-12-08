# IntentFlow — WebIntentOS: Slide Content Blueprint (15 Slides)

**Project:** IntentFlow — WebIntentOS  
**Challenge:** SNH-WD-05 — WebIntentOS: Intent-Based Web Navigation  
**Event:** SpectoV National Hackathon SNH'26  
**Tagline:** *Turning User Intent into Action.*

---

## SLIDE 1 — TITLE
- **Theme:** Dark Navy (`#0F172A`) & Electric Blue (`#2563EB`) hero canvas with custom geometric node-flow emblem
- **Badge:** `SNH-WD-05 | SpectoV National Hackathon SNH'26`
- **Title:** **IntentFlow — WebIntentOS**
- **Subtitle:** Intent-Based Web Navigation
- **Tagline:** *Turning User Intent into Action.*
- **Visual:** Modular node-flow architecture hero graphic (`Goal → Intent → Plan → Verify → UI`)

## SLIDE 2 — THE PROBLEM
- **Title:** Why Traditional Web Navigation Breaks Down
- **Key Pain Points (5 Cards):**
  1. **Too Many Clicks** — Navigating 4–6 screens (Students → Filters → Attendance → Exports) for one task.
  2. **Complex Navigation Structures** — Disconnected modules force users to memorize menu hierarchies.
  3. **Repetitive Manual Operations** — Re-applying semester, branch, and threshold filters repeatedly.
  4. **Multi-Step Task Friction** — Cross-domain queries (attendance + marks + failed counts) cannot run in one flow.
  5. **No Governed Automation** — Standard portals lack safe, auditable intent-to-action execution.
- **Visual Diagram:** Traditional Navigation Bottleneck Flow (`User → Login → Menu → Sub-Page → Manual Filter → Tab Switch → Export → Manual Merge`)

## SLIDE 3 — OUR SOLUTION
- **Title:** IntentFlow: Intent-Native Web Architecture
- **Core Concept:** Administrators express *what* they want in natural language; IntentFlow converts that goal into a permission-validated, user-approved, verified DAG workflow that updates the live UI from SQLite.
- **Pipeline Diagram:**  
  `User Goal` → `Intent Understanding` → `Workflow Generation` → `Controlled Execution` → `Verified Results`
- **Key Differentiation:** Not an unverified chatbot and never executes raw SQL or arbitrary code — only **35 predefined, registered actions**.

## SLIDE 4 — KEY INNOVATIONS
- **Title:** Six Core Architectural Innovations
- **6 Innovation Cards:**
  1. **Natural Language Intent Understanding** — 18 registered academic & navigation intents, confidence scoring, uncertainty guard, and multi-turn session context (`services/intent_engine.py`).
  2. **Advanced Entity & Parameter Extraction** — DB-aware student/subject resolution, operator normalization (`<`, `<=`, `>`, `>=`, `=`, `BETWEEN`), `AND/OR/NOT` logic, and interactive clarification (`services/clarification_engine.py`).
  3. **Permission-Aware Workflow Planning** — Kahn's DAG topological sorting, risk classification (`LOW`–`CRITICAL`), and RBAC permission mapping (`services/workflow_planner.py`).
  4. **Intelligent & Self-Correcting Execution** — Runs registered SQLAlchemy ORM actions, diagnoses failures safely, and retries from failed steps without duplicates (`services/workflow_executor.py`, `services/recovery_engine.py`).
  5. **Dynamic Intent-Based UI Updates** — Automatic table/profile/comparison rendering with search, sorting, pagination, and CSV/PDF export (`static/js/intent_console.js`).
  6. **Immutable Audit Trail** — Append-only lifecycle tracking from instruction submission to UI update with RBAC scoping (`services/audit_service.py`).

## SLIDE 5 — SYSTEM ARCHITECTURE
- **Title:** End-to-End 12-Layer Pipeline Architecture
- **Component Flow Diagram:**
  `User` ↓ `Frontend Interface` ↓ `Natural Language Processing` ↓ `Intent Detection` ↓ `Entity & Parameter Extraction` ↓ `Permission Validation` ↓ `Workflow Planner` ↓ `Workflow Executor` ↓ `Database / Academic APIs` ↓ `Result Verification` ↓ `Dynamic UI Update` ↓ `Audit Trail`
- **4 Boundary Zones:**
  - *Presentation Layer:* Landing UI, Command Console, Judge Demo Mode, Dynamic Result Tables
  - *AI & Planning Layer:* Hybrid Classifier, Clarification Engine, Kahn's DAG Planner
  - *Execution & Governance:* RBAC Validator, Action Executor, Invariant Verifier, Recovery Engine
  - *Data & Audit Layer:* 8 Indexed SQLite Models (`User`, `Student`, `Subject`, `Mark`, `Attendance`, `Workflow`, `WorkflowExecution`, `AuditLog`)

## SLIDE 6 — TECHNOLOGY STACK
- **Title:** Verified Platform Technology Stack
- **6 Categorized Stack Cards (strictly from codebase):**
  - **Frontend:** HTML5, CSS3, JavaScript (ES6), Bootstrap 5.3, Bootstrap Icons, Chart.js 4
  - **Backend:** Python 3.11, Flask 3.1.0, Flask-SQLAlchemy 3.1.1, python-dotenv 1.0.1, ReportLab 5 (PDF generation)
  - **Database:** SQLite (`intentflow.db`) with `PRAGMA foreign_keys=ON`, JSON payload fields & B-tree indexes across 8 ORM models
  - **AI / NLP Logic:** Hybrid rule-based & DB-grounded classifier (`intent_classifier.py`), multi-condition regex extractor, Kahn's topological DAG resolver, optional `BaseIntentLLMProvider` interface
  - **Authentication & Security:** Werkzeug PBKDF2 password hashing, session CSRF tokens, HttpOnly & SameSite cookies, HTTP security headers (`nosniff`, `SAMEORIGIN`), role decorators (`ADMIN` / `SUPER_ADMIN`)
  - **Testing & QA:** Python `unittest` (42 automated tests across 11 suites), Flask test client, CSV formula sanitization

## SLIDE 7 — CORE INTENT ENGINE
- **Title:** Structured Intent Understanding & Parameter Extraction
- **Live Input Example:** `"Find 5th semester CSE students whose attendance is below 75%."`
- **Structured Parse Output:**
  - **Intent:** `FILTER_ATTENDANCE` (Confidence: `0.95` · `HIGH`)
  - **Branch:** `CSE`
  - **Semester:** `5`
  - **Attendance Threshold:** `75%`
  - **Operator:** `Less than (<)`
  - **Logical Operator:** `AND`
- **Built-in Safeguards:** Range validation (`0–100%`), conflict detection, DB disambiguation, uncertainty blocking (`< 60%`), and interactive clarification questions (`clarification_engine.py`).

## SLIDE 8 — INTELLIGENT WORKFLOW PLANNER
- **Title:** Dependency-Aware DAG Workflow Planning
- **Visual Ordered DAG:**
  1. `STEP-001` **Fetch Students** (`FETCH_STUDENTS` · `students.read`)
  2. `STEP-002` **Filter Students** (`FILTER_STUDENTS` · Sem 5, CSE)
  3. `STEP-003` **Fetch Attendance** (`FETCH_ATTENDANCE` · `attendance.read`)
  4. `STEP-004` **Filter Attendance** (`FILTER_ATTENDANCE` · `< 75%`)
  5. `STEP-005` **Prepare Results** (`PREPARE_RESULTS` · format UI table)
  6. **Result Verification & Approval Gate** (`verify_step_result` + `READY_FOR_APPROVAL`)
- **Capabilities:** Parallel branch grouping for multi-condition queries (`marks + attendance`), cycle rejection (`dependency_resolver.py`), and risk level calculation (`LOW` / `MEDIUM` / `HIGH` / `CRITICAL`).

## SLIDE 9 — SECURITY & PERMISSION VALIDATION
- **Title:** Defense-in-Depth Governance & Security Controls
- **7 Security Pillars:**
  1. **Session Authentication:** Active cookie session required across `/api/*` (`401` if unauthenticated).
  2. **Role Model (`ADMIN` vs `SUPER_ADMIN`):** Distinct capability sets enforced strictly server-side (`execution_validator.py`).
  3. **RBAC Action Gating:** `ADMIN` blocked (`403`) from critical mutations (`students.delete`) and cross-user data.
  4. **Pre-Execution Validation:** Ownership, DAG integrity, and backend permissions re-checked before execution.
  5. **Mandatory Approval Binding:** Workflows require explicit administrator approval (`approve_workflow`) bound to `user_id`.
  6. **Parameterized ORM & CSRF:** Zero raw SQL string concatenation; per-session CSRF tokens on forms; HttpOnly/SameSite cookies.
  7. **Immutable Audit Records:** HTTP `PUT`/`PATCH`/`DELETE` on `/api/audit/<id>` blocked (`403`); formula-safe CSV exports.

## SLIDE 10 — DYNAMIC INTERFACE
- **Title:** Dynamic SaaS Workspace & Intent-Driven UI
- **Genuine Screenshots Featured:**
  - `02_dashboard.png` — Administration Dashboard, IntentFlow Command Console, 9-stage live pipeline, and SQLite-backed KPI cards.
  - `03_workflow_preview.png` — Structured Intent, Entities/Parameters, Condition Chips, Risk/Permission Badges, and Ordered DAG Steps.
  - `04_execution_results.png` — Verified Step Progress, Searchable/Sortable/Paginated Results Table (`5 matching records`), and Audit Record link.
  - `06_judge_demo.png` — Dedicated Judge Demo Mode with live RBAC permission matrix & 6 predefined flows.

## SLIDE 11 — LIVE WORKING DEMONSTRATION
- **Title:** End-to-End Walkthrough: Real Seeded Database Execution
- **Query:** `"Find 5th semester CSE students whose attendance is below 75%."`
- **10 Verified Execution Steps:**
  1. User enters natural-language instruction in Command Console.
  2. Intent detected: `FILTER_ATTENDANCE` (`0.95 HIGH`).
  3. Parameters extracted: `branch=CSE`, `semester=5`, `attendance_percentage < 75`.
  4. Permissions checked: `students.read` & `attendance.read` (`GRANTED`).
  5. Workflow generated: `WF-...` (`5` ordered steps, `LOW` risk).
  6. Administrator clicks **Approve Workflow**.
  7. Workflow executes registered SQLAlchemy queries against SQLite (`22` seeded students).
  8. Post-action verifier confirms all `5` returned rows (`1IF23CS003`, `005`, `007`, `009`, `011`) satisfy `< 75%`.
  9. Dynamic UI renders the Attendance Results table without page refresh.
  10. AuditLog records complete chronological timeline (`SUCCESS`).
- **Genuine Screenshots:** `05_console_overview.png` & `04_execution_results.png`.

## SLIDE 12 — JUDGE DEMO MODE
- **Title:** Guided Judge Demo Mode (`/demo`) — Six Real-DB Scenarios
- **6 Scenarios Displayed (Matching `JUDGE_DEMO_SCENARIOS`):**
  1. **Attendance Governance** — `"Find students with attendance below 75%."` (`FILTER_ATTENDANCE`)
  2. **Academic Risk** — `"Find students who failed more than two subjects."` (`FIND_FAILED_STUDENTS`)
  3. **Cohort Analytics** — `"Show semester-wise student performance."` (`VIEW_SEMESTER_PERFORMANCE`)
  4. **Marks Filtering** — `"Find students with marks below 50."` (`FILTER_MARKS`)
  5. **Verified Export** — `"Generate academic performance report as PDF."` (`GENERATE_MARKS_REPORT`)
  6. **Correlation Analysis** — `"Compare attendance and marks."` (`COMPARE_ATTENDANCE_AND_MARKS`)
- **Genuine Screenshots:** `06_judge_demo.png` & `07_judge_demo_active.png` (showing 9-stage `SUCCESS` bar, RBAC check & 9 verified low-attendance records).

## SLIDE 13 — TESTING & SECURITY RESULTS
- **Title:** Verified Automated Testing & Security Audit Results
- **Verified Headline Metrics:**
  - **42 / 42 Automated Tests Passed** (`0` failed, `0` skipped, `40.132s` via `python -m unittest discover -s tests -v`)
  - **11 Dedicated Test Suites** covering DB, APIs, NLP, Extraction, Planning, Execution, Dynamic UI, Audit, Security, Step 11 AI Recovery & Step 12 Judge Polish
- **Real Test Distribution Chart (Matplotlib, generated strictly from verified suite counts):**
  - `test_dynamic_ui_and_step8`: 6 | `test_database`: 5 | `test_api_and_modules`: 5 | `test_step11_ai_recovery`: 5 | `test_intent_engine`: 4 | `test_advanced_extraction`: 4 | `test_workflow_planner`: 3 | `test_workflow_executor`: 3 | `test_audit_trail`: 3 | `test_security_and_e2e`: 2 | `test_step12_judge_polish`: 2
- **Security Checks Verified:**
  - Unauthenticated `/api/*` rejected (`401`); cross-user access & `ADMIN` delete blocked (`403`).
  - SQLi payloads (`'; DROP TABLE students; --`, `' OR '1'='1`) neutralized with all 22 seeded students intact.
  - Immutable `AuditLog` (`PUT`/`PATCH`/`DELETE` → `403`) & spreadsheet formula injection neutralization (`=`, `+`, `-`, `@`).

## SLIDE 14 — FUTURE SCOPE & IMPACT
- **Title:** Future Roadmap & Cross-Industry Impact
- **Clearly Labeled Future Roadmap (Not Yet Implemented):**
  - **External LLM Adapter Integration:** Connect Anthropic/Gemini/OpenAI models to existing `BaseIntentLLMProvider` hook for open-ended reasoning.
  - **Multilingual Intent Recognition:** Support regional and multilingual administrative instructions.
  - **Enterprise API Connectors:** Extend Action Registry beyond SQLite to ERP, LMS, HR, and ERP REST connectors.
  - **Cross-Platform & Adaptive Workflows:** Multi-app orchestration and policy-driven step optimization.
- **High-Impact Domains:**
  - **Education & Universities:** Instant registrar, exam cell, and attendance compliance workflows.
  - **Enterprise Admin:** Governed HR/IT onboarding and policy-checked resource provisioning.
  - **Banking & FinOps:** Audited compliance reporting with mandatory multi-role approvals.
  - **Business Operations:** Natural-language ERP querying with zero unverified SQL exposure.

## SLIDE 15 — THANK YOU
- **Theme:** Dark Navy & Electric Blue closing slide matching Slide 1
- **Title:** **IntentFlow — WebIntentOS**
- **Tagline:** *Turning User Intent into Action.*
- **Event Footer:** `SpectoV National Hackathon SNH'26 | Challenge SNH-WD-05`
- **Quick Live Run Callout:** `python app.py` → `http://127.0.0.1:5000` (`42/42` Tests Verified)
