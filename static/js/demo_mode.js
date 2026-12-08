/* ==========================================================================
   IntentFlow — Judge Demo Mode Controller (STEP 12)
   Executes all 6 scenarios via authenticated /api/workflow endpoints without
   bypassing RBAC permissions, user approval, or verification.
   ========================================================================== */

document.addEventListener("DOMContentLoaded", () => {
    const workspace = document.getElementById("judgeDemoWorkspace");
    if (!workspace) return;

    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    const csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";
    const permsEl = document.getElementById("demoUserPermsJson");
    const userPerms = new Set(permsEl ? JSON.parse(permsEl.textContent) : []);

    const STAGES = [
        { key: "intent", num: 1, title: "Intent Detection", desc: "Classify goal & confidence" },
        { key: "entities", num: 2, title: "Entity Extraction", desc: "Extract params & DB entities" },
        { key: "permissions", num: 3, title: "Permission Check", desc: "Validate role permissions" },
        { key: "planning", num: 4, title: "Workflow Planning", desc: "Build DAG dependencies" },
        { key: "approval", num: 5, title: "Approval", desc: "Bind user authorization" },
        { key: "execution", num: 6, title: "Execution", desc: "Run SQLAlchemy actions" },
        { key: "verification", num: 7, title: "Verification", desc: "Check domain invariants" },
        { key: "ui_update", num: 8, title: "UI Update", desc: "Render verified data" },
        { key: "audit", num: 9, title: "Audit Recording", desc: "Log immutable timeline" },
    ];

    let currentPlan = null;

    function esc(val) {
        return String(val ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function nowTime() {
        return new Date().toLocaleTimeString([], { hour12: false });
    }

    function renderStages(stageMap) {
        const grid = document.getElementById("demoPipelineGrid");
        if (!grid) return;
        grid.innerHTML = STAGES.map((st) => {
            const info = stageMap[st.key] || { status: "PENDING", time: "--:--:--" };
            const status = info.status || "PENDING";
            const cls = `stage-${status.toLowerCase()}`;
            return `
                <div class="pipeline-node ${cls}">
                    <div class="d-flex justify-content-between align-items-center gap-1 mb-1">
                        <span class="fw-bold small">${st.num}. ${esc(st.title)}</span>
                        <span class="stage-status-pill">${esc(status)}</span>
                    </div>
                    <div class="text-muted" style="font-size: 0.72rem;">${esc(st.desc)}</div>
                    <div class="font-monospace mt-1" style="font-size: 0.68rem;">${esc(info.time || "--:--:--")}</div>
                </div>
            `;
        }).join("");
    }

    function renderDemoResults(execData) {
        const resEl = document.getElementById("demoResultsContainer");
        if (!resEl) return;
        if (!execData.success) {
            const fa = execData.failure_analysis || {};
            resEl.innerHTML = `
                <div class="alert alert-danger small mb-0">
                    <strong>${esc(fa.error_category || "ERROR")}:</strong> ${esc(fa.friendly_message || execData.error || "Execution failed.")}
                </div>
            `;
            return;
        }
        const finalRes = execData.final_results || {};
        const rows = finalRes.rows || [];
        if (!rows.length) {
            resEl.innerHTML = `<div class="alert alert-light border small mb-0">Verified execution returned 0 matching records.</div>`;
            return;
        }

        const keys = Object.keys(rows[0]).filter((k) => !["id", "mark_id", "attendance_id"].includes(k)).slice(0, 7);
        const thead = keys.map((k) => `<th>${esc(k.replace(/_/g, " ").toUpperCase())}</th>`).join("");
        const tbody = rows
            .slice(0, 12)
            .map((r) => `<tr>${keys.map((k) => `<td>${esc(r[k] ?? "N/A")}</td>`).join("")}</tr>`)
            .join("");

        const exportHtml =
            finalRes.ui_component === "report_preview" && execData.execution_id
                ? `<div class="d-flex gap-2 mb-2">
                        <a href="/api/workflow/execution/${encodeURIComponent(execData.execution_id)}/export?format=csv" class="btn btn-outline-primary btn-sm">Download CSV</a>
                        <a href="/api/workflow/execution/${encodeURIComponent(execData.execution_id)}/export?format=pdf" class="btn btn-primary btn-sm">Download PDF</a>
                   </div>`
                : "";

        resEl.innerHTML = `
            <div class="d-flex justify-content-between align-items-center mb-2">
                <div class="fw-semibold small">Verified Database Results (${rows.length} record${rows.length === 1 ? "" : "s"}${rows.length > 12 ? ", showing top 12" : ""})</div>
                <span class="badge text-bg-success-subtle text-success border border-success-subtle">Verified &amp; Audited</span>
            </div>
            ${exportHtml}
            <div class="table-responsive border rounded bg-white">
                <table class="table table-sm table-hover align-middle mb-0 small">
                    <thead class="table-light"><tr>${thead}</tr></thead>
                    <tbody>${tbody}</tbody>
                </table>
            </div>
        `;
    }

    async function approveAndExecuteCurrent(stageState) {
        if (!currentPlan || !currentPlan.workflow_id) return;
        const wfId = currentPlan.workflow_id;
        const btn = document.getElementById("demoApproveExecBtn");
        if (btn) btn.disabled = true;

        // 5. Approval
        stageState.approval = { status: "RUNNING", time: nowTime() };
        renderStages(stageState);
        const appResp = await fetch(`/api/workflow/approve/${encodeURIComponent(wfId)}`, {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
            body: JSON.stringify({ confirm: true }),
        });
        const appData = await appResp.json();
        if (!appResp.ok || !appData.success) {
            stageState.approval = { status: "BLOCKED", time: nowTime() };
            renderStages(stageState);
            return;
        }
        stageState.approval = { status: "SUCCESS", time: nowTime() };
        stageState.execution = { status: "RUNNING", time: nowTime() };
        renderStages(stageState);

        // 6-9. Execute, Verify, UI Update, Audit
        const exeResp = await fetch(`/api/workflow/execute/${encodeURIComponent(wfId)}`, {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
            body: JSON.stringify({}),
        });
        const exeData = await exeResp.json();

        const stepsEl = document.getElementById("demoStepsContainer");
        if (stepsEl && exeData.steps) {
            stepsEl.innerHTML = exeData.steps
                .map((s) => {
                    const ok = s.status === "COMPLETED";
                    const cls = ok ? "text-bg-success-subtle text-success border border-success-subtle" : "text-bg-danger-subtle text-danger border";
                    return `<span class="badge ${cls} py-1 px-2"><code>${esc(s.step_id)}: ${esc(s.action)}</code> &rarr; <strong>${esc(s.status)}</strong></span>`;
                })
                .join("");
        }

        const auditLink = document.getElementById("demoAuditLink");
        if (auditLink && exeData.audit_id) {
            auditLink.href = `/audit/${encodeURIComponent(exeData.audit_id)}`;
            auditLink.classList.remove("d-none");
        }

        if (exeData.success) {
            stageState.execution = { status: "SUCCESS", time: nowTime() };
            stageState.verification = { status: "SUCCESS", time: nowTime() };
            stageState.ui_update = { status: "SUCCESS", time: nowTime() };
            stageState.audit = { status: "SUCCESS", time: nowTime() };
            document.getElementById("demoActiveStatusBadge").className = "badge text-bg-success-subtle text-success border border-success-subtle";
            document.getElementById("demoActiveStatusBadge").textContent = "COMPLETED";
        } else {
            const blk = exeData.status === "BLOCKED";
            stageState.execution = { status: blk ? "BLOCKED" : "FAILED", time: nowTime() };
            stageState.verification = { status: "FAILED", time: nowTime() };
            stageState.ui_update = { status: "FAILED", time: nowTime() };
            stageState.audit = { status: "SUCCESS", time: nowTime() };
            document.getElementById("demoActiveStatusBadge").className = "badge text-bg-danger-subtle text-danger border border-danger-subtle";
            document.getElementById("demoActiveStatusBadge").textContent = exeData.status || "FAILED";
        }
        renderStages(stageState);
        renderDemoResults(exeData);
    }

    async function runScenario(prompt, title, explanation, autoApprove) {
        workspace.classList.remove("d-none");
        document.getElementById("demoActiveTitle").textContent = title;
        document.getElementById("demoActiveExplanation").textContent = explanation;
        document.getElementById("demoAuditLink").classList.add("d-none");
        document.getElementById("demoResultsContainer").innerHTML = `<div class="p-3 border rounded bg-light small"><span class="spinner-border spinner-border-sm me-2"></span>Planning workflow...</div>`;
        document.getElementById("demoActiveStatusBadge").className = "badge text-bg-primary-subtle text-primary border";
        document.getElementById("demoActiveStatusBadge").textContent = "RUNNING";

        const stageState = {
            intent: { status: "RUNNING", time: nowTime() },
            entities: { status: "RUNNING", time: nowTime() },
        };
        renderStages(stageState);

        const planResp = await fetch("/api/workflow/plan", {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
            body: JSON.stringify({ message: prompt }),
        });
        const plan = await planResp.json();
        currentPlan = plan;

        stageState.intent = { status: plan.intent !== "UNKNOWN" ? "SUCCESS" : "FAILED", time: nowTime() };
        stageState.entities = { status: plan.success ? "SUCCESS" : "FAILED", time: nowTime() };

        const reqPerms = plan.required_permissions || [];
        const allGranted = reqPerms.every((p) => userPerms.has(p));
        stageState.permissions = { status: allGranted ? "SUCCESS" : "BLOCKED", time: nowTime() };
        stageState.planning = { status: plan.success ? "SUCCESS" : "FAILED", time: nowTime() };
        renderStages(stageState);

        document.getElementById("demoIntentInfo").innerHTML = `
            <div><strong>Intent:</strong> <code>${esc(plan.intent)}</code></div>
            <div><strong>Confidence:</strong> ${Math.round((plan.confidence || 0) * 100)}% (${esc(plan.confidence_level || "HIGH")})</div>
            <div><strong>Workflow ID:</strong> <code>${esc(plan.workflow_id)}</code></div>
        `;
        document.getElementById("demoPermissionCheck").innerHTML = reqPerms.length
            ? reqPerms
                  .map((p) => {
                      const ok = userPerms.has(p);
                      return `<div class="${ok ? "text-success" : "text-danger"}"><i class="bi bi-${ok ? "check-circle-fill" : "x-circle-fill"} me-1"></i><code>${esc(p)}</code> &mdash; ${ok ? "GRANTED" : "DENIED"}</div>`;
                  })
                  .join("")
            : '<span class="text-muted">No special permissions required.</span>';

        document.getElementById("demoStepsContainer").innerHTML = (plan.steps || [])
            .map((s) => `<span class="badge text-bg-light border text-dark py-1 px-2"><code>${esc(s.step_id)}: ${esc(s.action)}</code></span>`)
            .join("");

        const approveBtn = document.getElementById("demoApproveExecBtn");
        if (approveBtn) {
            approveBtn.disabled = !(plan.success && allGranted);
            approveBtn.onclick = () => approveAndExecuteCurrent(stageState);
        }

        if (autoApprove && plan.success && allGranted) {
            await approveAndExecuteCurrent(stageState);
        } else {
            document.getElementById("demoActiveStatusBadge").className = "badge text-bg-warning-subtle text-warning-emphasis border";
            document.getElementById("demoActiveStatusBadge").textContent = "AWAITING APPROVAL";
            document.getElementById("demoResultsContainer").innerHTML =
                `<div class="alert alert-info small mb-0">Workflow planned and permissions validated. Click <strong>Approve &amp; Execute Scenario</strong> above to proceed.</div>`;
        }
        workspace.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    document.querySelectorAll(".demo-preview-btn").forEach((btn) => {
        btn.addEventListener("click", () =>
            runScenario(btn.dataset.prompt, btn.dataset.title, btn.dataset.explanation, false)
        );
    });
    document.querySelectorAll(".demo-autorun-btn").forEach((btn) => {
        btn.addEventListener("click", () =>
            runScenario(btn.dataset.prompt, btn.dataset.title, btn.dataset.explanation, true)
        );
    });
});
