# IntentFlow — WebIntentOS: Speaker Notes (Slides 1–15)

**Recommended Total Presentation Time:** 6–8 minutes (~25–35 seconds per slide)

---

### SLIDE 1 — TITLE (~20s)
> "Good afternoon, judges. We are presenting **IntentFlow — WebIntentOS**, built for SpectoV National Hackathon Challenge **SNH-WD-05: Intent-Based Web Navigation**. IntentFlow turns natural-language administrative goals directly into governed, verifiable, and auditable web workflows — truly turning user intent into action."

### SLIDE 2 — THE PROBLEM (~30s)
> "Enterprise and academic web portals suffer from deep menu hierarchies. To answer a simple compliance question — like identifying 5th semester CSE students with low attendance — administrators click through dashboards, student directories, attendance views, manual filters, and spreadsheets. Standard chatbots aren't safe either: they either hallucinate responses or bypass permissions. There is a clear gap between natural-language convenience and governed execution."

### SLIDE 3 — OUR SOLUTION (~30s)
> "IntentFlow bridges this gap with an intent-native architecture. A user states their goal in plain English. Rather than executing arbitrary code or raw SQL, IntentFlow translates the goal through five disciplined stages: **Intent Understanding**, **Workflow Generation**, **Permission-Checked Execution**, **Result Verification**, and **Dynamic UI Rendering**. Every single action comes from a curated registry of 35 safe operations."

### SLIDE 4 — KEY INNOVATIONS (~40s)
> "Six engineering innovations make IntentFlow judge-ready. First, hybrid intent understanding across 18 academic and navigation intents with confidence gating. Second, database-aware entity and multi-condition parameter extraction with an interactive clarification engine. Third, permission-aware DAG workflow planning using Kahn's topological sort. Fourth, self-correcting execution with safe failure analysis and step-level retry. Fifth, zero-reload dynamic UI rendering with sorting, filtering, pagination, and CSV/PDF export. Sixth, an immutable lifecycle audit trail."

### SLIDE 5 — SYSTEM ARCHITECTURE (~35s)
> "Here is our end-to-end 12-stage architecture as built in our Flask codebase. Requests flow from the frontend Intent Console through NLP intent detection, entity and parameter extraction, backend RBAC validation, DAG planning, human approval, controlled ORM execution, invariant result verification, dynamic UI updates, and finally immutable audit recording across 8 indexed SQLite models."

### SLIDE 6 — TECHNOLOGY STACK (~25s)
> "Every layer uses proven, lightweight technologies actually running in our repository: Bootstrap 5.3, ES6 JavaScript, and Chart.js 4 on the frontend; Python 3.11, Flask 3.1, Flask-SQLAlchemy 3.1, and ReportLab for PDF exports on the backend; SQLite with foreign-key enforcement; Werkzeug PBKDF2 hashing and CSRF protection for security; and 42 automated `unittest` cases."

### SLIDE 7 — CORE INTENT ENGINE (~35s)
> "Let's look inside the Intent Engine using a real query: *'Find 5th semester CSE students whose attendance is below 75%.'* Our engine normalizes the phrasing, resolves branch `CSE` and semester `5`, extracts the numeric threshold `75%` and operator `Less than (<)`, assigns `FILTER_ATTENDANCE` with `0.95 HIGH` confidence, and detects an uncertainty guard so low-confidence or ambiguous queries — like *'Show students with low marks'* — trigger interactive clarification instead of guessing."

### SLIDE 8 — INTELLIGENT WORKFLOW PLANNER (~35s)
> "Once validated, the Workflow Planner converts extracted parameters into an ordered Directed Acyclic Graph. For our attendance query, it builds a five-step plan: fetch students, filter by CSE Semester 5, fetch attendance records, filter below 75%, and prepare UI results — plus post-step invariant verification. If a query combines marks and attendance, Kahn's resolver groups independent branches to plan cleanly and flags high-risk mutations before any data is touched."

### SLIDE 9 — SECURITY & PERMISSION VALIDATION (~35s)
> "Security is enforced strictly on the backend, never trusted from the browser. Unauthenticated API calls return `401`. Roles are split between `ADMIN` and `SUPER_ADMIN` — for instance, `ADMIN` is blocked with `403` from destructive student deletion or another user's workflows. Workflows require explicit approval bound to the user ID before execution, all SQL runs via parameterized SQLAlchemy ORM queries, and audit records block `PUT`, `PATCH`, and `DELETE` requests with `403`."

### SLIDE 10 — DYNAMIC INTERFACE (~30s)
> "These are genuine screenshots captured directly from our running application. You can see the Command Console with its live 9-stage status tracker, the structured Intent and DAG Preview showing confidence and risk badges, the dynamically rendered Attendance table with inline search, sorting, and pagination, and our dedicated Judge Demo Mode."

### SLIDE 11 — LIVE WORKING DEMONSTRATION (~40s)
> "Walking through our live demo step by step: when an administrator enters *'Find 5th semester CSE students whose attendance is below 75%'*, the console parses `FILTER_ATTENDANCE` at 95% confidence, checks `students.read` and `attendance.read`, plans 5 DAG steps, pauses for explicit approval, executes against our 22 seeded SQLite student records, verifies all 5 matching students fall below 75%, updates the live table, and writes the verified `AuditLog` entry."

### SLIDE 12 — JUDGE DEMO MODE (~30s)
> "To make evaluation effortless, we built a dedicated **Judge Demo Mode** at `/demo` without bypassing authentication or RBAC. Judges see the signed-in role's exact backend permissions and can trigger six real-DB scenarios — Attendance Governance, Academic Risk, Cohort Analytics, Marks Filtering, Verified PDF/CSV Export, and Attendance-vs-Marks Correlation — using either **Interactive Approval** or **One-Click Run**."

### SLIDE 13 — TESTING & SECURITY RESULTS (~35s)
> "All functionality is backed by real verification: running `python -m unittest discover -s tests -v` passes **42 out of 42 tests** with 0 failures and 0 warnings across 11 modular test suites. Our security suite explicitly verifies authentication gates, RBAC role boundaries, SQL injection payloads (`DROP TABLE` and tautologies leaving all 22 students intact), immutable audit records, and spreadsheet formula injection neutralization on CSV exports."

### SLIDE 14 — FUTURE SCOPE & IMPACT (~30s)
> "Looking ahead beyond today's implemented platform, IntentFlow's `BaseIntentLLMProvider` hook is ready for external LLM adapters and multilingual intent understanding, and the Action Registry can expand to enterprise ERP, CRM, or banking APIs. Across universities, enterprise administration, and financial operations, intent-based navigation eliminates multi-screen friction while keeping human approval and compliance at the core."

### SLIDE 15 — THANK YOU (~15s)
> "Thank you, judges. IntentFlow — WebIntentOS turns user intent into verified, auditable action. We welcome your questions and would be glad to run any live scenario in Judge Demo Mode."
