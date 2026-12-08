/* ==========================================================================
   IntentFlow — Dynamic Intent Console, State Machine & Reusable Result Components
   ========================================================================== */

document.addEventListener("DOMContentLoaded", () => {
    const intentForm = document.getElementById("intentConsoleForm");
    const intentInput = document.getElementById("intentGoalInput");
    const intentPreviewBtn = document.getElementById("intentPreviewBtn");
    const intentPreviewPanel = document.getElementById("intentPreviewPanel");
    if (!intentForm || !intentInput || !intentPreviewPanel) return;

    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    const csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";

    // Explicit UI State Machine (IDLE -> PROCESSING -> WAITING_FOR_APPROVAL -> EXECUTING -> VERIFYING -> COMPLETED | NO_RESULTS | FAILED)
    const STATE_META = {
        IDLE: { label: "IDLE", cls: "text-bg-light text-secondary border" },
        PROCESSING: { label: "PROCESSING", cls: "text-bg-info-subtle text-info-emphasis border border-info-subtle" },
        WAITING_FOR_APPROVAL: { label: "WAITING_FOR_APPROVAL", cls: "text-bg-warning-subtle text-warning-emphasis border border-warning-subtle" },
        EXECUTING: { label: "EXECUTING", cls: "text-bg-primary-subtle text-primary border border-primary-subtle" },
        VERIFYING: { label: "VERIFYING", cls: "text-bg-primary-subtle text-primary border border-primary-subtle" },
        COMPLETED: { label: "COMPLETED", cls: "text-bg-success-subtle text-success border border-success-subtle" },
        NO_RESULTS: { label: "NO_RESULTS", cls: "text-bg-secondary-subtle text-secondary border" },
        FAILED: { label: "FAILED", cls: "text-bg-danger-subtle text-danger border border-danger-subtle" },
    };

    const STAGE_KEYS = [
        "intent",
        "entities",
        "permissions",
        "planning",
        "approval",
        "execution",
        "verification",
        "ui_update",
        "audit",
    ];

    const STAGE_STATUS_MAP = {
        pending: { cls: "stage-pending", text: "PENDING", icon: "bi bi-circle stage-icon text-muted" },
        running: { cls: "stage-running", text: "RUNNING", icon: "bi bi-arrow-repeat stage-icon text-primary" },
        active: { cls: "stage-running", text: "RUNNING", icon: "bi bi-arrow-repeat stage-icon text-primary" },
        success: { cls: "stage-success", text: "SUCCESS", icon: "bi bi-check-circle-fill stage-icon text-success" },
        completed: { cls: "stage-success", text: "SUCCESS", icon: "bi bi-check-circle-fill stage-icon text-success" },
        failed: { cls: "stage-failed", text: "FAILED", icon: "bi bi-x-circle-fill stage-icon text-danger" },
        blocked: { cls: "stage-blocked", text: "BLOCKED", icon: "bi bi-shield-exclamation stage-icon text-warning" },
    };

    const OPERATOR_LABELS = {
        "<": "Less than (<)",
        "<=": "At most (<=)",
        ">": "Greater than (>)",
        ">=": "At least (>=)",
        "=": "Equal to (=)",
        "==": "Equal to (=)",
        "BETWEEN": "Between",
        "between": "Between",
    };

    const KEY_LABELS = {
        semester: "Semester",
        branch: "Branch",
        section: "Section",
        usn: "USN",
        student_name: "Student Name",
        subject_code: "Subject Code",
        subject_name: "Subject Name",
        result_status: "Result Status",
        target_page: "Target Page",
        attendance_threshold: "Attendance Threshold",
        attendance_min: "Min Attendance",
        attendance_max: "Max Attendance",
        marks_threshold: "Marks Threshold",
        marks_min: "Min Marks",
        marks_max: "Max Marks",
        failed_subject_count: "Failed Subject Count",
        comparison_operator: "Operator",
        report_format: "Report Format",
        date_range: "Date Range",
        date_from: "Date From",
        date_to: "Date To",
        limit: "Limit",
        scope_all: "Scope",
    };

    const RISK_BADGE_CLASS = {
        LOW: "text-bg-success-subtle text-success border border-success-subtle",
        MEDIUM: "text-bg-warning-subtle text-warning-emphasis border border-warning-subtle",
        HIGH: "text-bg-danger-subtle text-danger border border-danger-subtle",
        CRITICAL: "text-bg-danger text-white",
    };

    // Console Runtime State
    let uiState = "IDLE";
    let activeWorkflow = null;
    let lastClarifyWorkflowId = null;
    let activeExecutionId = null;

    // Interactive Table State (filter, sort, pagination over verified backend rows)
    let tableState = {
        component: "student_table",
        columns: [],
        allRows: [],
        search: "",
        sortKey: null,
        sortDir: "asc",
        page: 1,
        perPage: 10,
        meta: {},
    };

    function escapeHtml(str) {
        return String(str ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function setBtnLoading(button, isLoading, text = "Working...") {
        if (!button) return;
        if (isLoading) {
            button.dataset.origHtml = button.innerHTML;
            button.disabled = true;
            button.innerHTML = `<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>${escapeHtml(text)}`;
        } else {
            button.disabled = false;
            if (button.dataset.origHtml) {
                button.innerHTML = button.dataset.origHtml;
            }
        }
    }

    function setConsoleState(nextState) {
        uiState = nextState;
        const badge = document.getElementById("consoleStateBadge");
        if (badge) {
            const meta = STATE_META[nextState] || STATE_META.IDLE;
            badge.className = `badge ${meta.cls}`;
            badge.textContent = meta.label;
        }
    }

    function updateStageTracker(stageStatuses) {
        const stamp = new Date().toLocaleTimeString([], { hour12: false });
        STAGE_KEYS.forEach((key) => {
            const el = document.querySelector(`[data-live-stage="${key}"]`);
            if (!el) return;
            const raw = String(stageStatuses[key] || "pending").toLowerCase();
            const meta = STAGE_STATUS_MAP[raw] || STAGE_STATUS_MAP.pending;
            el.classList.remove(
                "stage-pending",
                "stage-active",
                "stage-running",
                "stage-completed",
                "stage-success",
                "stage-failed",
                "stage-blocked"
            );
            el.classList.add(meta.cls);
            const iconEl = el.querySelector(".stage-icon");
            if (iconEl) iconEl.className = meta.icon;
            const pillEl = el.querySelector(".stage-status-pill");
            if (pillEl) pillEl.textContent = meta.text;
            const timeEl = el.querySelector(".stage-time");
            if (timeEl) {
                if (raw === "pending") {
                    timeEl.textContent = "--:--:--";
                } else if (timeEl.textContent === "--:--:--" || raw === "running" || raw === "failed" || raw === "blocked" || raw === "success") {
                    timeEl.textContent = stamp;
                }
            }
        });
    }

    function renderSkeleton(targetEl, rows = 4) {
        if (!targetEl) return;
        const lines = Array.from({ length: rows })
            .map(() => '<div class="skeleton-line mb-2"></div>')
            .join("");
        targetEl.innerHTML = `<div class="p-3 border rounded bg-white">${lines}</div>`;
    }

    function formatKeyValues(obj) {
        const entries = Object.entries(obj || {});
        if (!entries.length) return '<span class="text-muted">None</span>';
        return entries
            .map(([key, val]) => {
                const label = KEY_LABELS[key] || key;
                let displayVal = val;
                if (key === "comparison_operator") displayVal = OPERATOR_LABELS[val] || val;
                else if (key === "attendance_threshold" || key === "attendance_min" || key === "attendance_max") displayVal = `${val}%`;
                else if (key === "report_format") displayVal = String(val).toUpperCase();
                else if (key === "scope_all") displayVal = "All Students";
                return `<div class="mb-1"><span class="text-muted">${escapeHtml(label)}:</span> <span class="fw-medium text-dark">${escapeHtml(displayVal)}</span></div>`;
            })
            .join("");
    }

    function formatResolvedStudents(students) {
        if (!students || !students.length) return '<span class="text-muted">No specific student resolved</span>';
        return students
            .map(
                (st) =>
                    `<div class="mb-1"><span class="badge text-bg-light border text-dark">${escapeHtml(st.usn)}</span> <span class="fw-medium">${escapeHtml(st.name)}</span> <span class="text-muted">(${escapeHtml(st.branch)} Sem ${escapeHtml(st.semester)} Sec ${escapeHtml(st.section)})</span></div>`
            )
            .join("");
    }

    function formatResolvedSubjects(subjects) {
        if (!subjects || !subjects.length) return '<span class="text-muted">No specific subject resolved</span>';
        return subjects
            .map(
                (sub) =>
                    `<div class="mb-1"><span class="badge text-bg-light border text-dark">${escapeHtml(sub.subject_code)}</span> <span class="fw-medium">${escapeHtml(sub.subject_name)}</span> <span class="text-muted">(Sem ${escapeHtml(sub.semester)}, ${escapeHtml(sub.credits)} cr)</span></div>`
            )
            .join("");
    }

    function formatConditions(conditions) {
        if (!conditions || !conditions.length) return '<span class="text-muted">No filter conditions extracted</span>';
        return `<div class="d-flex flex-wrap gap-2">${conditions
            .map((c) => {
                const val = Array.isArray(c.value) ? `${c.value[0]} to ${c.value[1]}` : c.value;
                const neg = c.negated ? "NOT " : "";
                const raw = c.raw_expression ? ` <span class="text-muted">(${escapeHtml(c.raw_expression)})</span>` : "";
                return `<span class="badge text-bg-light border text-dark fw-normal py-1 px-2">${neg}<code>${escapeHtml(c.field)}</code> <strong>${escapeHtml(c.operator)}</strong> ${escapeHtml(val)}${raw}</span>`;
            })
            .join("")}</div>`;
    }

    function renderWorkflowSteps(result) {
        const section = document.getElementById("workflowPreviewSection");
        const flowEl = document.getElementById("workflowStepsFlow");
        if (!section || !flowEl) return;

        if (!result.steps || !result.steps.length) {
            section.classList.add("d-none");
            flowEl.innerHTML = "";
            return;
        }

        section.classList.remove("d-none");
        document.getElementById("previewWorkflowId").textContent = result.workflow_id || "";
        document.getElementById("previewWorkflowStatus").textContent = result.status || "READY_FOR_APPROVAL";

        const risk = (result.risk_level || "LOW").toUpperCase();
        document.getElementById("previewRiskBadge").innerHTML =
            `<span class="badge ${RISK_BADGE_CLASS[risk] || RISK_BADGE_CLASS.LOW}">Risk: ${escapeHtml(risk)}</span>`;

        document.getElementById("previewPermissionsList").innerHTML = (result.required_permissions || [])
            .map((p) => `<span class="badge text-bg-light border text-secondary">${escapeHtml(p)}</span>`)
            .join("");

        const stepMap = new Map(result.steps.map((s) => [s.step_id, s]));
        const order = (result.execution_order && result.execution_order.length)
            ? result.execution_order
            : result.steps.map((s) => s.step_id);

        flowEl.innerHTML = order
            .map((stepId, idx) => {
                const step = stepMap.get(stepId);
                if (!step) return "";
                const deps = (step.depends_on && step.depends_on.length) ? step.depends_on.map(escapeHtml).join(", ") : "None (Root)";
                const stepParams = Object.keys(step.parameters || {}).length ? escapeHtml(JSON.stringify(step.parameters)) : "None";
                const stepPerms = (step.required_permissions || []).map(escapeHtml).join(", ");
                const arrowHtml = idx < order.length - 1 ? '<div class="workflow-step-arrow"><i class="bi bi-arrow-down"></i></div>' : "";
                return `
                    <div class="workflow-step-card">
                        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-1">
                            <div class="d-flex align-items-center gap-2">
                                <span class="badge text-bg-dark">${escapeHtml(step.step_id)}</span>
                                <span class="fw-semibold font-monospace small text-primary">${escapeHtml(step.action)}</span>
                            </div>
                            <span class="small text-muted">Output: <code>${escapeHtml(step.expected_output || "")}</code></span>
                        </div>
                        <div class="small text-dark mb-1">${escapeHtml(step.description || "")}</div>
                        <div class="d-flex flex-wrap gap-3 small text-muted">
                            <span>Depends on: <strong>${deps}</strong></span>
                            <span>Permissions: <code>${stepPerms || "none"}</code></span>
                            <span>Params: <code>${stepParams}</code></span>
                        </div>
                    </div>
                    ${arrowHtml}
                `;
            })
            .join("");
    }

    // -----------------------------------------------------------------------
    // Reusable Academic Result Components (STEP 8)
    // -----------------------------------------------------------------------

    function getColumnsForComponent(component, rows) {
        const firstRow = rows[0] || {};
        if (component === "attendance_table") {
            const cols = [
                { key: "name", label: "Student Name" },
                { key: "usn", label: "USN" },
            ];
            if ("subject" in firstRow) cols.push({ key: "subject", label: "Subject" });
            cols.push(
                { key: "total_classes", label: "Total Classes" },
                { key: "attended_classes", label: "Attended Classes" },
                { key: "attendance_percentage", label: "Attendance %" },
                { key: "status", label: "Attendance Status" }
            );
            return cols;
        }
        if (component === "marks_table") {
            return [
                { key: "name", label: "Student Name" },
                { key: "usn", label: "USN" },
                { key: "subject", label: "Subject" },
                { key: "marks_obtained", label: "Marks Obtained" },
                { key: "max_marks", label: "Max Marks" },
                { key: "percentage", label: "Percentage" },
                { key: "status", label: "Pass/Fail Status" },
            ];
        }
        if (component === "subject_table") {
            return [
                { key: "subject_code", label: "Subject Code" },
                { key: "subject_name", label: "Subject Name" },
                { key: "semester", label: "Semester" },
                { key: "branch", label: "Branch" },
                { key: "credits", label: "Credits" },
            ];
        }
        if (component === "semester_performance_table") {
            return [
                { key: "semester_label", label: "Semester" },
                { key: "branch", label: "Branch" },
                { key: "total_students", label: "Students" },
                { key: "average_marks", label: "Avg Marks %" },
                { key: "average_attendance", label: "Avg Attendance %" },
                { key: "passed_students", label: "Passed" },
                { key: "failed_students", label: "Failed" },
                { key: "low_attendance_students", label: "Low Att. (<75%)" },
                { key: "pass_rate", label: "Pass Rate" },
                { key: "status", label: "Standing" },
            ];
        }
        if (component === "comparison_table") {
            return [
                { key: "usn", label: "USN" },
                { key: "name", label: "Student Name" },
                { key: "semester", label: "Sem" },
                { key: "attendance_percentage", label: "Attendance %" },
                { key: "average_marks", label: "Avg Marks %" },
                { key: "failed_count", label: "Failed Subjects" },
                { key: "correlation_cohort", label: "Attendance vs Marks Cohort" },
                { key: "status", label: "Risk Status" },
            ];
        }
        // student_table or report_preview fallback
        const cols = [
            { key: "usn", label: "Student ID (USN)" },
            { key: "name", label: "Student Name" },
            { key: "branch", label: "Branch" },
            { key: "semester", label: "Semester" },
        ];
        if ("attendance_percentage" in firstRow && firstRow.attendance_percentage !== null) {
            cols.push({ key: "attendance_percentage", label: "Attendance %" });
        }
        if ("average_marks" in firstRow) {
            cols.push({ key: "average_marks", label: "Average Marks %" });
        }
        if ("failed_count" in firstRow) {
            cols.push({ key: "failed_count", label: "Failed Subjects" });
        }
        if ("academic_status" in firstRow) {
            cols.push({ key: "academic_status", label: "Academic Status" });
        } else if ("status" in firstRow) {
            cols.push({ key: "status", label: "Academic Status" });
        }
        return cols.filter((c) => Object.prototype.hasOwnProperty.call(firstRow, c.key));
    }

    function formatCell(key, row) {
        const val = row[key];
        if (val === null || val === undefined || val === "") return '<span class="text-muted">N/A</span>';
        if (key === "usn" && row.id) {
            return `<a href="/students/${escapeHtml(row.id)}" class="fw-semibold text-decoration-none">${escapeHtml(val)}</a>`;
        }
        if (key === "attendance_percentage" || key === "average_marks" || key === "average_attendance" || key === "percentage" || key === "pass_rate") {
            return `${escapeHtml(val)}%`;
        }
        if (key === "status" || key === "academic_status") {
            const good = val === "Excellent" || val === "Good" || val === "Pass" || val === "Good Standing";
            const neutral = val === "No Marks";
            const cls = neutral
                ? "text-bg-light text-secondary border"
                : good
                ? "text-bg-success-subtle text-success border border-success-subtle"
                : "text-bg-danger-subtle text-danger border border-danger-subtle";
            return `<span class="badge ${cls}">${escapeHtml(val)}</span>`;
        }
        return escapeHtml(val);
    }

    function renderInteractiveTable(container) {
        const { allRows, columns, search, sortKey, sortDir, page, perPage, component, meta } = tableState;

        // Filter
        const term = search.trim().toLowerCase();
        const filtered = term
            ? allRows.filter((row) =>
                  columns.some((col) => String(row[col.key] ?? "").toLowerCase().includes(term))
              )
            : [...allRows];

        // Sort
        if (sortKey) {
            filtered.sort((a, b) => {
                const av = a[sortKey];
                const bv = b[sortKey];
                const na = Number(av);
                const nb = Number(bv);
                let cmp = 0;
                if (!Number.isNaN(na) && !Number.isNaN(nb) && av !== "" && bv !== "") {
                    cmp = na - nb;
                } else {
                    cmp = String(av ?? "").localeCompare(String(bv ?? ""));
                }
                return sortDir === "asc" ? cmp : -cmp;
            });
        }

        const total = filtered.length;
        const totalPages = Math.max(1, Math.ceil(total / perPage));
        const safePage = Math.min(Math.max(1, page), totalPages);
        tableState.page = safePage;
        const startIdx = (safePage - 1) * perPage;
        const pageRows = filtered.slice(startIdx, startIdx + perPage);

        const reportControlsHtml =
            component === "report_preview" && activeExecutionId
                ? `
                <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 p-3 mb-3 rounded border bg-light">
                    <div>
                        <div class="fw-semibold small">Verified Report Dataset Ready (${escapeHtml(allRows.length)} records)</div>
                        <div class="text-muted small">Format requested: <strong>${escapeHtml((meta.format || "PDF").toUpperCase())}</strong></div>
                    </div>
                    <div class="d-flex gap-2">
                        <a href="/api/workflow/execution/${encodeURIComponent(activeExecutionId)}/export?format=csv" class="btn btn-outline-primary btn-sm">
                            <i class="bi bi-filetype-csv me-1"></i>Export CSV
                        </a>
                        <a href="/api/workflow/execution/${encodeURIComponent(activeExecutionId)}/export?format=pdf" class="btn btn-primary btn-sm">
                            <i class="bi bi-file-earmark-pdf me-1"></i>Export PDF
                        </a>
                    </div>
                </div>`
                : "";

        const headerHtml = columns
            .map((col) => {
                const isSorted = sortKey === col.key;
                const icon = isSorted ? (sortDir === "asc" ? "▲" : "▼") : "↕";
                return `<th class="sortable-th" data-sort-key="${escapeHtml(col.key)}">${escapeHtml(col.label)} <span class="sort-indicator">${icon}</span></th>`;
            })
            .join("");

        const rowsHtml = pageRows.length
            ? pageRows
                  .map(
                      (row) =>
                          `<tr>${columns.map((col) => `<td>${formatCell(col.key, row)}</td>`).join("")}</tr>`
                  )
                  .join("")
            : `<tr><td colspan="${columns.length}" class="text-center py-4 text-muted">No rows match the search filter.</td></tr>`;

        const paginationHtml =
            totalPages > 1
                ? `<div class="d-flex align-items-center justify-content-between pt-2">
                        <span class="small text-muted">Showing ${startIdx + 1}&ndash;${Math.min(startIdx + perPage, total)} of <strong>${total}</strong> matching records</span>
                        <div class="btn-group btn-group-sm">
                            <button type="button" class="btn btn-outline-secondary" id="resultPrevPage" ${safePage <= 1 ? "disabled" : ""}>Prev</button>
                            <span class="btn btn-light disabled">Page ${safePage} / ${totalPages}</span>
                            <button type="button" class="btn btn-outline-secondary" id="resultNextPage" ${safePage >= totalPages ? "disabled" : ""}>Next</button>
                        </div>
                   </div>`
                : `<div class="pt-2 small text-muted">Total matching records: <strong>${total}</strong></div>`;

        container.innerHTML = `
            ${reportControlsHtml}
            <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-2">
                <div class="input-group input-group-sm" style="max-width: 280px;">
                    <span class="input-group-text bg-white"><i class="bi bi-search"></i></span>
                    <input type="text" id="resultSearchInput" class="form-control" placeholder="Filter verified results..." value="${escapeHtml(search)}">
                </div>
                <div class="d-flex align-items-center gap-2 small">
                    <span class="badge text-bg-light border text-dark">Total: ${allRows.length} record(s)</span>
                    <select id="resultPerPageSelect" class="form-select form-select-sm" style="width: auto;">
                        <option value="10" ${perPage === 10 ? "selected" : ""}>10 / page</option>
                        <option value="25" ${perPage === 25 ? "selected" : ""}>25 / page</option>
                        <option value="50" ${perPage === 50 ? "selected" : ""}>50 / page</option>
                    </select>
                </div>
            </div>
            <div class="table-responsive border rounded bg-white">
                <table class="table table-sm table-hover align-middle mb-0 small">
                    <thead class="table-light"><tr>${headerHtml}</tr></thead>
                    <tbody>${rowsHtml}</tbody>
                </table>
            </div>
            ${paginationHtml}
        `;

        // Wire filter, sort, and pagination events
        const searchEl = document.getElementById("resultSearchInput");
        if (searchEl) {
            searchEl.addEventListener("input", (e) => {
                tableState.search = e.target.value;
                tableState.page = 1;
                renderInteractiveTable(container);
                const refocused = document.getElementById("resultSearchInput");
                if (refocused) {
                    refocused.focus();
                    refocused.setSelectionRange(refocused.value.length, refocused.value.length);
                }
            });
        }

        const perPageEl = document.getElementById("resultPerPageSelect");
        if (perPageEl) {
            perPageEl.addEventListener("change", (e) => {
                tableState.perPage = Number(e.target.value) || 10;
                tableState.page = 1;
                renderInteractiveTable(container);
            });
        }

        container.querySelectorAll(".sortable-th").forEach((th) => {
            th.addEventListener("click", () => {
                const key = th.dataset.sortKey;
                if (tableState.sortKey === key) {
                    tableState.sortDir = tableState.sortDir === "asc" ? "desc" : "asc";
                } else {
                    tableState.sortKey = key;
                    tableState.sortDir = "asc";
                }
                renderInteractiveTable(container);
            });
        });

        const prevBtn = document.getElementById("resultPrevPage");
        const nextBtn = document.getElementById("resultNextPage");
        if (prevBtn) {
            prevBtn.addEventListener("click", () => {
                if (tableState.page > 1) {
                    tableState.page -= 1;
                    renderInteractiveTable(container);
                }
            });
        }
        if (nextBtn) {
            nextBtn.addEventListener("click", () => {
                tableState.page += 1;
                renderInteractiveTable(container);
            });
        }
    }

    function renderStudentProfileComponent(container, profile) {
        const st = profile.student || {};
        const overall = profile.overall || {};
        const marks = profile.marks || [];
        const att = profile.attendance || [];

        const warnHtml = (profile.attendance_warnings || []).length
            ? `<div class="alert alert-warning small py-2 mb-2"><strong>Attendance Warning:</strong> ${profile.attendance_warnings.length} subject(s) below 75%.</div>`
            : "";
        const failHtml = (profile.failed_subjects || []).length
            ? `<div class="alert alert-danger small py-2 mb-2"><strong>Failed Subjects:</strong> ${profile.failed_subjects.map((f) => escapeHtml(f.subject_code)).join(", ")}</div>`
            : "";

        container.innerHTML = `
            <div class="border rounded bg-white p-3">
                <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 pb-2 mb-3 border-bottom">
                    <div>
                        <h3 class="h6 fw-bold mb-0">${escapeHtml(st.name)} (${escapeHtml(st.usn)})</h3>
                        <div class="small text-muted">${escapeHtml(st.branch)} &middot; Semester ${escapeHtml(st.semester)} &middot; Section ${escapeHtml(st.section)}</div>
                    </div>
                    <a href="/students/${escapeHtml(st.id)}" class="btn btn-outline-primary btn-sm">Open Full Profile Page</a>
                </div>
                ${warnHtml}
                ${failHtml}
                <div class="row g-2 mb-3 small">
                    <div class="col-sm-4">
                        <div class="p-2 border rounded bg-light">
                            <div class="text-muted">Overall Average Marks</div>
                            <div class="fw-bold fs-6">${overall.average_marks !== null ? `${escapeHtml(overall.average_marks)}%` : "N/A"}</div>
                        </div>
                    </div>
                    <div class="col-sm-4">
                        <div class="p-2 border rounded bg-light">
                            <div class="text-muted">Overall Attendance</div>
                            <div class="fw-bold fs-6">${overall.average_attendance !== null ? `${escapeHtml(overall.average_attendance)}%` : "N/A"}</div>
                        </div>
                    </div>
                    <div class="col-sm-4">
                        <div class="p-2 border rounded bg-light">
                            <div class="text-muted">Academic Status</div>
                            <div class="fw-bold fs-6">${escapeHtml(overall.academic_status || "N/A")} (${escapeHtml(overall.attendance_status || "")})</div>
                        </div>
                    </div>
                </div>
                <div class="row g-3">
                    <div class="col-md-6">
                        <div class="fw-semibold small mb-1">Subject-wise Marks</div>
                        <div class="table-responsive border rounded">
                            <table class="table table-sm mb-0 small">
                                <thead class="table-light"><tr><th>Subject</th><th>Marks</th><th>%</th><th>Status</th></tr></thead>
                                <tbody>
                                    ${marks.map((m) => `<tr><td>${escapeHtml(m.subject_code)}</td><td>${escapeHtml(m.marks_obtained)}/${escapeHtml(m.max_marks)}</td><td>${escapeHtml(m.percentage)}%</td><td>${escapeHtml(m.status)}</td></tr>`).join("")}
                                </tbody>
                            </table>
                        </div>
                    </div>
                    <div class="col-md-6">
                        <div class="fw-semibold small mb-1">Subject-wise Attendance</div>
                        <div class="table-responsive border rounded">
                            <table class="table table-sm mb-0 small">
                                <thead class="table-light"><tr><th>Subject</th><th>Classes</th><th>%</th><th>Status</th></tr></thead>
                                <tbody>
                                    ${att.map((a) => `<tr><td>${escapeHtml(a.subject_code)}</td><td>${escapeHtml(a.classes_attended)}/${escapeHtml(a.classes_held)}</td><td>${escapeHtml(a.percentage)}%</td><td>${escapeHtml(a.status)}</td></tr>`).join("")}
                                </tbody>
                            </table>
                        </div>
                    </div>
                </div>
            </div>
        `;
    }

    function renderVerifiedResults(finalResults) {
        const container = document.getElementById("executionDynamicResults");
        if (!container) return;

        // Strictly refuse to display unverified results
        if (!finalResults || finalResults.verified !== true) {
            setConsoleState("FAILED");
            container.innerHTML = '<div class="alert alert-danger small mb-0">Results could not be verified by the backend verification stage.</div>';
            return;
        }

        const component = finalResults.ui_component || "student_table";

        if (component === "navigation" && finalResults.route) {
            setConsoleState("COMPLETED");
            container.innerHTML = `
                <div class="alert alert-info small mb-0 d-flex align-items-center justify-content-between">
                    <span>Navigation target verified: <strong>${escapeHtml(finalResults.label || finalResults.route)}</strong></span>
                    <a href="${escapeHtml(finalResults.route)}" class="btn btn-primary btn-sm">Open ${escapeHtml(finalResults.label || "Page")}</a>
                </div>
            `;
            return;
        }

        if (component === "student_profile" && finalResults.record) {
            setConsoleState("COMPLETED");
            renderStudentProfileComponent(container, finalResults.record);
            return;
        }

        const rows = finalResults.rows || [];
        if (!rows.length) {
            setConsoleState("NO_RESULTS");
            container.innerHTML = `
                <div class="alert alert-light border small mb-0 d-flex flex-wrap align-items-center justify-content-between gap-2">
                    <span><strong>No Matching Records:</strong> The verified database query returned 0 records for your criteria.</span>
                    <button type="button" class="btn btn-outline-secondary btn-sm" id="emptyResetBtn">Reset Workflow</button>
                </div>
            `;
            const emptyBtn = document.getElementById("emptyResetBtn");
            if (emptyBtn) emptyBtn.addEventListener("click", resetWorkflowConsole);
            return;
        }

        setConsoleState("COMPLETED");
        tableState = {
            component,
            columns: getColumnsForComponent(component, rows),
            allRows: rows,
            search: "",
            sortKey: null,
            sortDir: "asc",
            page: 1,
            perPage: 10,
            meta: finalResults,
        };
        renderInteractiveTable(container);
    }

    function renderExecutionOutcome(execData) {
        const section = document.getElementById("executionResultsSection");
        const execIdEl = document.getElementById("previewExecutionId");
        const statusBadgeEl = document.getElementById("previewExecutionStatusBadge");
        const summaryEl = document.getElementById("previewExecutionSummaryText");
        const stepsEl = document.getElementById("executionStepsProgress");
        if (!section) return;

        section.classList.remove("d-none");
        activeExecutionId = execData.execution_id || null;
        execIdEl.textContent = execData.execution_id || "N/A";

        const st = execData.status || "FAILED";
        const badgeCls =
            st === "COMPLETED"
                ? "text-bg-success-subtle text-success border border-success-subtle"
                : st === "BLOCKED"
                ? "text-bg-warning-subtle text-warning-emphasis border border-warning-subtle"
                : "text-bg-danger-subtle text-danger border border-danger-subtle";
        statusBadgeEl.innerHTML = `<span class="badge ${badgeCls}">${escapeHtml(st)}</span>`;

        const sum = execData.execution_summary || {};
        summaryEl.textContent = sum.total_steps
            ? `${sum.completed_steps || 0}/${sum.total_steps} steps completed | Verified: ${sum.verified ? "Yes" : "No"}`
            : execData.error || execData.error_message || "";

        const auditLink = document.getElementById("viewAuditRecordLink");
        if (auditLink) {
            if (execData.audit_id) {
                auditLink.href = `/audit/${encodeURIComponent(execData.audit_id)}`;
                auditLink.classList.remove("d-none");
            } else {
                auditLink.classList.add("d-none");
            }
        }

        stepsEl.innerHTML = (execData.steps || [])
            .map((step) => {
                const sCls =
                    step.status === "COMPLETED"
                        ? "text-bg-success-subtle text-success border border-success-subtle"
                        : step.status === "BLOCKED"
                        ? "text-bg-warning-subtle text-warning-emphasis border border-warning-subtle"
                        : step.status === "SKIPPED"
                        ? "text-bg-light text-secondary border"
                        : "text-bg-danger-subtle text-danger border border-danger-subtle";
                const doneAt = step.completed_at ? ` · ${escapeHtml(String(step.completed_at).slice(11, 19))}` : "";
                const outInfo =
                    step.output_summary && typeof step.output_summary.count === "number"
                        ? ` (${escapeHtml(step.output_summary.count)} rec)`
                        : "";
                return `<span class="badge ${sCls} fw-normal py-1 px-2" title="${escapeHtml(step.error_message || (step.output_summary && step.output_summary.verification_message) || step.action)}"><code>${escapeHtml(step.step_id)}: ${escapeHtml(step.action)}</code> &mdash; <strong>${escapeHtml(step.status)}</strong>${outInfo}${doneAt}</span>`;
            })
            .join("");

        if (execData.success) {
            updateStageTracker({
                intent: "success",
                entities: "success",
                permissions: "success",
                planning: "success",
                approval: "success",
                execution: "success",
                verification: "success",
                ui_update: "success",
                audit: "success",
            });
            renderVerifiedResults(execData.final_results);
        } else {
            setConsoleState("FAILED");
            const permBlocked = st === "BLOCKED";
            updateStageTracker({
                intent: "success",
                entities: "success",
                permissions: permBlocked ? "blocked" : "success",
                planning: "success",
                approval: "success",
                execution: permBlocked ? "blocked" : "failed",
                verification: "failed",
                ui_update: "failed",
                audit: "success",
            });
            const fa = execData.failure_analysis || {};
            const failedStepHtml = fa.failed_step
                ? `<div class="small mt-1">Failed Step: <code>${escapeHtml(fa.failed_step.step_id)} (${escapeHtml(fa.failed_step.action)})</code></div>`
                : "";
            const strategies = fa.recovery_strategies || [];
            const strategiesHtml = strategies.length
                ? `<div class="d-flex flex-wrap gap-2 mt-2">${strategies
                      .map((s) => {
                          if (s.action_type === "retry_execution" && activeExecutionId) {
                              return `<button type="button" class="btn btn-sm btn-warning fw-medium retry-exec-btn" data-exec-id="${escapeHtml(activeExecutionId)}" title="${escapeHtml(s.description || "")}"><i class="bi bi-arrow-clockwise me-1"></i>${escapeHtml(s.label)}</button>`;
                          }
                          if (s.action_type === "replace_prompt" && s.suggested_prompt) {
                              return `<button type="button" class="btn btn-sm btn-outline-primary recovery-prompt-btn" data-prompt="${escapeHtml(s.suggested_prompt)}" title="${escapeHtml(s.description || "")}">${escapeHtml(s.label)}</button>`;
                          }
                          return `<span class="badge text-bg-light border text-dark py-2 px-2" title="${escapeHtml(s.description || "")}">${escapeHtml(s.label)}</span>`;
                      })
                      .join("")}</div>`
                : "";
            const dynEl = document.getElementById("executionDynamicResults");
            dynEl.innerHTML = `
                <div class="alert alert-danger small mb-0">
                    <div class="fw-semibold">${escapeHtml(fa.error_category || "EXECUTION_ERROR")}: ${escapeHtml(fa.friendly_message || execData.error || execData.error_message || "Execution failed or blocked.")}</div>
                    ${failedStepHtml}
                    ${strategiesHtml}
                </div>
            `;
            dynEl.querySelectorAll(".retry-exec-btn").forEach((btn) => {
                btn.addEventListener("click", () => handleRetryExecution(btn.dataset.execId, btn));
            });
            dynEl.querySelectorAll(".recovery-prompt-btn").forEach((btn) => {
                btn.addEventListener("click", () => {
                    intentInput.value = btn.dataset.prompt || "";
                    intentForm.dispatchEvent(new Event("submit"));
                });
            });
        }
    }

    async function handleRetryExecution(execId, btnEl) {
        if (!execId) return;
        setBtnLoading(btnEl, true, "Retrying...");
        setConsoleState("EXECUTING");
        updateStageTracker({
            intent: "success",
            entities: "success",
            permissions: "success",
            planning: "success",
            approval: "success",
            execution: "running",
            verification: "pending",
            ui_update: "pending",
            audit: "pending",
        });
        try {
            const resp = await fetch(`/api/workflow/retry/${encodeURIComponent(execId)}`, {
                method: "POST",
                headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
                body: JSON.stringify({}),
            });
            const data = await resp.json();
            renderExecutionOutcome(data);
            if (data.success) {
                document.getElementById("previewWorkflowStatus").textContent = "EXECUTED";
                document.getElementById("previewStatusBadge").innerHTML =
                    '<span class="badge text-bg-success-subtle text-success border border-success-subtle">Recovered &amp; Verified</span>';
                document.getElementById("previewEngineStatus").innerHTML =
                    '<strong class="text-success">Failed steps retried, results verified, and dynamic UI updated.</strong>';
                if (executeWorkflowBtn) executeWorkflowBtn.disabled = true;
            }
        } catch (_err) {
            setConsoleState("FAILED");
            document.getElementById("previewEngineStatus").innerHTML =
                '<strong class="text-danger">Unable to reach retry endpoint.</strong>';
        }
    }

    async function submitClarification(payload) {
        if (lastClarifyWorkflowId) {
            setConsoleState("PROCESSING");
            try {
                const resp = await fetch(
                    `/api/workflow/clarify/${encodeURIComponent(lastClarifyWorkflowId)}`,
                    {
                        method: "POST",
                        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
                        body: JSON.stringify(payload),
                    }
                );
                const data = await resp.json();
                renderPlanResponse(data);
                return;
            } catch (_e) {}
        }
        const fallbackMsg =
            (payload.selected_option && payload.selected_option.append_text) ||
            payload.response ||
            "";
        if (fallbackMsg) {
            intentInput.value = fallbackMsg;
            intentForm.dispatchEvent(new Event("submit"));
        }
    }

    function renderPlanResponse(result) {
        intentPreviewPanel.classList.remove("d-none");
        activeWorkflow = result.success ? result : null;
        lastClarifyWorkflowId =
            !result.success && result.needs_clarification && result.workflow_id && result.intent !== "UNKNOWN"
                ? result.workflow_id
                : null;
        activeExecutionId = null;

        const execSection = document.getElementById("executionResultsSection");
        if (execSection) execSection.classList.add("d-none");

        document.getElementById("previewOriginalRequest").textContent = result.original_request || "";
        document.getElementById("previewIntentName").textContent = result.intent || "UNKNOWN";
        const confLevel = result.confidence_level ? ` · ${result.confidence_level}` : "";
        document.getElementById("previewConfidence").textContent =
            typeof result.confidence === "number"
                ? `${Math.round(result.confidence * 100)}% (${result.confidence}${confLevel})`
                : "N/A";
        const goalEl = document.getElementById("previewGoalDetails");
        if (goalEl) {
            const analysis = result.intent_analysis || {};
            goalEl.innerHTML = analysis.goal
                ? `<div class="text-muted">${escapeHtml(analysis.goal)}</div><div class="text-secondary mt-1">Expected: <strong>${escapeHtml(analysis.expected_result || "")}</strong></div>`
                : "";
        }
        document.getElementById("previewEntities").innerHTML = formatKeyValues(result.entities);
        document.getElementById("previewParameters").innerHTML = formatKeyValues(result.parameters);

        const resolved = result.resolved_entities || {};
        document.getElementById("previewResolvedStudents").innerHTML = formatResolvedStudents(resolved.students);
        document.getElementById("previewResolvedSubjects").innerHTML = formatResolvedSubjects(resolved.subjects);
        document.getElementById("previewConditions").innerHTML = formatConditions(result.conditions);

        document.getElementById("previewLogicalOperator").innerHTML = result.logical_operator
            ? `Logical Operator: <span class="badge text-bg-primary-subtle text-primary border border-primary-subtle">${escapeHtml(result.logical_operator)}</span>`
            : '<span class="text-muted">Logical Operator: Single/None</span>';

        document.getElementById("previewContextBadge").innerHTML = result.context_used
            ? `<span class="badge text-bg-info-subtle text-info-emphasis border border-info-subtle" title="${escapeHtml(result.context_summary || "")}">Context Applied</span>`
            : "";

        renderWorkflowSteps(result);

        const approveBtn = document.getElementById("approveWorkflowBtn");
        const rejectBtn = document.getElementById("rejectWorkflowBtn");
        const executeBtn = document.getElementById("executeWorkflowBtn");
        const approvalHint = document.getElementById("workflowApprovalHint");
        if (approveBtn && executeBtn) {
            approveBtn.disabled = !result.success;
            if (rejectBtn) rejectBtn.disabled = !result.success;
            executeBtn.disabled = true;
            if (approvalHint) {
                approvalHint.textContent = "Review steps, permissions, and risk level before approving execution.";
            }
        }

        const badgeEl = document.getElementById("previewStatusBadge");
        const ambBox = document.getElementById("previewAmbiguitiesBox");
        const clarBox = document.getElementById("previewClarificationBox");
        const errBox = document.getElementById("previewErrorsBox");
        const statusEl = document.getElementById("previewEngineStatus");

        ambBox.classList.add("d-none");
        clarBox.classList.add("d-none");
        errBox.classList.add("d-none");

        if (result.ambiguities && result.ambiguities.length) {
            ambBox.classList.remove("d-none");
            document.getElementById("previewAmbiguitiesText").innerHTML =
                `<strong>Ambiguities Detected:</strong> ${result.ambiguities.map(escapeHtml).join(" | ")}`;
        }
        if (result.validation_errors && result.validation_errors.length) {
            errBox.classList.remove("d-none");
            document.getElementById("previewErrorsText").innerHTML =
                `<strong>Validation Error:</strong> ${result.validation_errors.map(escapeHtml).join(" ")}`;
        }
        if (result.needs_clarification && result.clarification_question) {
            clarBox.classList.remove("d-none");
            document.getElementById("previewClarificationText").innerHTML =
                `<strong>Clarification Needed:</strong> ${escapeHtml(result.clarification_question)}`;
            const optsEl = document.getElementById("previewClarificationOptions");
            const opts = result.clarification_options || [];
            if (optsEl) {
                optsEl.innerHTML = opts
                    .map(
                        (opt, i) =>
                            `<button type="button" class="btn btn-sm btn-outline-dark clarification-opt-btn" data-opt-idx="${i}">${escapeHtml(opt.label)}</button>`
                    )
                    .join("");
                optsEl.querySelectorAll(".clarification-opt-btn").forEach((btn) => {
                    btn.addEventListener("click", () => {
                        const opt = opts[Number(btn.dataset.optIdx)];
                        if (opt) submitClarification({ selected_option: opt });
                    });
                });
            }
            const replyInput = document.getElementById("clarificationReplyInput");
            if (replyInput) replyInput.value = "";
        }

        if (result.success) {
            setConsoleState("WAITING_FOR_APPROVAL");
            updateStageTracker({
                intent: "success",
                entities: "success",
                permissions: "success",
                planning: "success",
                approval: "pending",
                execution: "pending",
                verification: "pending",
                ui_update: "pending",
                audit: "pending",
            });
            badgeEl.innerHTML = '<span class="badge text-bg-success-subtle text-success border border-success-subtle">Ready for Approval</span>';
            statusEl.innerHTML = '<strong class="text-success">Workflow generated successfully. Click Approve Workflow to authorize execution.</strong>';
        } else if (result.needs_clarification) {
            setConsoleState("WAITING_FOR_APPROVAL");
            updateStageTracker({
                intent: result.intent && result.intent !== "UNKNOWN" ? "success" : "failed",
                entities: "blocked",
                permissions: "pending",
                planning: "pending",
                approval: "pending",
                execution: "pending",
                verification: "pending",
                ui_update: "pending",
                audit: "pending",
            });
            badgeEl.innerHTML = '<span class="badge text-bg-warning-subtle text-warning-emphasis border border-warning-subtle">Clarification Required</span>';
            statusEl.textContent = "Engine Status: Clarification required before planning a workflow.";
        } else {
            setConsoleState("FAILED");
            updateStageTracker({
                intent: "failed",
                entities: "failed",
                permissions: "pending",
                planning: "pending",
                approval: "pending",
                execution: "pending",
                verification: "pending",
                ui_update: "pending",
                audit: "success",
            });
            badgeEl.innerHTML = '<span class="badge text-bg-danger-subtle text-danger border border-danger-subtle">Validation Failed</span>';
            statusEl.textContent = "Engine Status: Workflow could not be planned due to validation errors.";
        }
    }

    function resetWorkflowConsole() {
        activeWorkflow = null;
        lastClarifyWorkflowId = null;
        activeExecutionId = null;
        intentInput.value = "";
        intentPreviewPanel.classList.add("d-none");
        document.getElementById("workflowPreviewSection")?.classList.add("d-none");
        document.getElementById("executionResultsSection")?.classList.add("d-none");
        setConsoleState("IDLE");
        updateStageTracker({});
        intentInput.focus();
    }

    const clarReplyBtn = document.getElementById("clarificationReplyBtn");
    const clarReplyInput = document.getElementById("clarificationReplyInput");
    if (clarReplyBtn && clarReplyInput) {
        clarReplyBtn.addEventListener("click", () => {
            const val = clarReplyInput.value.trim();
            if (val) submitClarification({ response: val });
        });
        clarReplyInput.addEventListener("keydown", (ev) => {
            if (ev.key === "Enter") {
                ev.preventDefault();
                const val = clarReplyInput.value.trim();
                if (val) submitClarification({ response: val });
            }
        });
    }

    // Bind UI Event Handlers
    const resetWorkflowBtn = document.getElementById("resetWorkflowBtn");
    if (resetWorkflowBtn) {
        resetWorkflowBtn.addEventListener("click", resetWorkflowConsole);
    }

    const resetCtxBtn = document.getElementById("resetIntentContextBtn");
    if (resetCtxBtn) {
        resetCtxBtn.addEventListener("click", async () => {
            try {
                await fetch("/api/intent/context/reset", {
                    method: "POST",
                    headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
                    body: JSON.stringify({}),
                });
                const statusEl = document.getElementById("previewEngineStatus");
                if (statusEl && !intentPreviewPanel.classList.contains("d-none")) {
                    statusEl.textContent = "Session conversation context has been reset.";
                    document.getElementById("previewContextBadge").innerHTML = "";
                }
            } catch (_e) {}
        });
    }

    document.querySelectorAll(".intent-example-btn").forEach((chip) => {
        chip.addEventListener("click", () => {
            intentInput.value = chip.dataset.example || "";
            intentInput.focus();
        });
    });

    intentForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        const message = intentInput.value.trim();

        setConsoleState("PROCESSING");
        intentPreviewPanel.classList.remove("d-none");
        document.getElementById("executionResultsSection")?.classList.add("d-none");
        updateStageTracker({
            intent: "running",
            entities: "running",
            permissions: "pending",
            planning: "pending",
            approval: "pending",
            execution: "pending",
            verification: "pending",
            ui_update: "pending",
            audit: "pending",
        });

        setBtnLoading(intentPreviewBtn, true, "Planning...");
        try {
            const response = await fetch("/api/workflow/plan", {
                method: "POST",
                headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
                body: JSON.stringify({ message }),
            });
            const data = await response.json();
            renderPlanResponse(data);
        } catch (_err) {
            renderPlanResponse({
                success: false,
                original_request: message,
                intent: "UNKNOWN",
                confidence: 0,
                entities: {},
                parameters: {},
                steps: [],
                needs_clarification: false,
                validation_errors: ["Unable to reach the Workflow Planner API."],
            });
        } finally {
            setBtnLoading(intentPreviewBtn, false);
        }
    });

    const approveWorkflowBtn = document.getElementById("approveWorkflowBtn");
    const rejectWorkflowBtn = document.getElementById("rejectWorkflowBtn");
    const executeWorkflowBtn = document.getElementById("executeWorkflowBtn");

    if (rejectWorkflowBtn) {
        rejectWorkflowBtn.addEventListener("click", async () => {
            if (!activeWorkflow || !activeWorkflow.workflow_id) return;
            setBtnLoading(rejectWorkflowBtn, true, "Rejecting...");
            try {
                const resp = await fetch(
                    `/api/workflow/reject/${encodeURIComponent(activeWorkflow.workflow_id)}`,
                    {
                        method: "POST",
                        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
                        body: JSON.stringify({ reason: "Rejected by administrator in console" }),
                    }
                );
                const data = await resp.json();
                if (!resp.ok) throw new Error(data.error || "Rejection failed.");

                setConsoleState("FAILED");
                updateStageTracker({
                    intent: "success",
                    entities: "success",
                    permissions: "success",
                    planning: "success",
                    approval: "blocked",
                    execution: "pending",
                    verification: "pending",
                    ui_update: "pending",
                    audit: "success",
                });
                document.getElementById("previewWorkflowStatus").textContent = "REJECTED";
                document.getElementById("previewStatusBadge").innerHTML =
                    '<span class="badge text-bg-danger-subtle text-danger border border-danger-subtle">Rejected</span>';
                document.getElementById("workflowApprovalHint").textContent =
                    "Workflow rejected and recorded in the Audit Trail.";
                document.getElementById("previewEngineStatus").innerHTML =
                    '<strong class="text-danger">Workflow rejected by user and logged in Audit Trail.</strong>';
                if (approveWorkflowBtn) approveWorkflowBtn.disabled = true;
                if (executeWorkflowBtn) executeWorkflowBtn.disabled = true;
            } catch (err) {
                document.getElementById("previewEngineStatus").innerHTML =
                    `<strong class="text-danger">${escapeHtml(err.message)}</strong>`;
            } finally {
                setBtnLoading(rejectWorkflowBtn, false);
                rejectWorkflowBtn.disabled = true;
            }
        });
    }

    if (approveWorkflowBtn) {
        approveWorkflowBtn.addEventListener("click", async () => {
            if (!activeWorkflow || !activeWorkflow.workflow_id) return;
            setBtnLoading(approveWorkflowBtn, true, "Approving...");
            try {
                const resp = await fetch(
                    `/api/workflow/approve/${encodeURIComponent(activeWorkflow.workflow_id)}`,
                    {
                        method: "POST",
                        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
                        body: JSON.stringify({ confirm: true }),
                    }
                );
                const data = await resp.json();
                if (!resp.ok) throw new Error(data.error || "Approval failed.");

                document.getElementById("previewWorkflowStatus").textContent = data.status || "APPROVED";
                updateStageTracker({
                    intent: "success",
                    entities: "success",
                    permissions: "success",
                    planning: "success",
                    approval: "success",
                    execution: "pending",
                    verification: "pending",
                    ui_update: "pending",
                    audit: "pending",
                });
                document.getElementById("previewStatusBadge").innerHTML =
                    '<span class="badge text-bg-primary-subtle text-primary border border-primary-subtle">Approved</span>';
                document.getElementById("workflowApprovalHint").textContent =
                    "Workflow approved for the current user. Click Execute Workflow to run against the database.";
                document.getElementById("previewEngineStatus").innerHTML =
                    '<strong class="text-primary">Workflow approved. Ready for execution.</strong>';
                if (executeWorkflowBtn) executeWorkflowBtn.disabled = false;
                if (rejectWorkflowBtn) rejectWorkflowBtn.disabled = true;
            } catch (err) {
                setConsoleState("FAILED");
                document.getElementById("previewEngineStatus").innerHTML =
                    `<strong class="text-danger">${escapeHtml(err.message)}</strong>`;
            } finally {
                setBtnLoading(approveWorkflowBtn, false);
                if (executeWorkflowBtn && !executeWorkflowBtn.disabled) {
                    approveWorkflowBtn.disabled = true;
                }
            }
        });
    }

    if (executeWorkflowBtn) {
        executeWorkflowBtn.addEventListener("click", async () => {
            if (!activeWorkflow || !activeWorkflow.workflow_id) return;
            let executedSuccess = false;

            setConsoleState("EXECUTING");
            updateStageTracker({
                intent: "success",
                entities: "success",
                permissions: "success",
                planning: "success",
                approval: "success",
                execution: "running",
                verification: "pending",
                ui_update: "pending",
                audit: "pending",
            });

            const execSection = document.getElementById("executionResultsSection");
            const dynResults = document.getElementById("executionDynamicResults");
            if (execSection) execSection.classList.remove("d-none");
            renderSkeleton(dynResults, 4);

            setBtnLoading(executeWorkflowBtn, true, "Executing...");
            try {
                const response = await fetch(
                    `/api/workflow/execute/${encodeURIComponent(activeWorkflow.workflow_id)}`,
                    {
                        method: "POST",
                        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
                        body: JSON.stringify({}),
                    }
                );
                setConsoleState("VERIFYING");
                const data = await response.json();
                renderExecutionOutcome(data);

                if (data.success) {
                    executedSuccess = true;
                    document.getElementById("previewWorkflowStatus").textContent = "EXECUTED";
                    document.getElementById("previewStatusBadge").innerHTML =
                        '<span class="badge text-bg-success-subtle text-success border border-success-subtle">Executed &amp; Verified</span>';
                    document.getElementById("previewEngineStatus").innerHTML =
                        '<strong class="text-success">Workflow executed, results verified, and dynamic UI updated.</strong>';
                } else {
                    document.getElementById("previewEngineStatus").innerHTML =
                        `<strong class="text-danger">${escapeHtml(data.error || "Execution failed or blocked.")}</strong>`;
                }
            } catch (_err) {
                setConsoleState("FAILED");
                document.getElementById("previewEngineStatus").innerHTML =
                    '<strong class="text-danger">Unable to reach execution endpoint.</strong>';
                if (dynResults) {
                    dynResults.innerHTML = '<div class="alert alert-danger small mb-0">Network or server error while executing workflow.</div>';
                }
            } finally {
                setBtnLoading(executeWorkflowBtn, false);
                if (executedSuccess) {
                    executeWorkflowBtn.disabled = true;
                }
            }
        });
    }
});
