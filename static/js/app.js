/* ==========================================================================
   IntentFlow — Client-Side UI & REST API Integration
   ========================================================================== */

document.addEventListener("DOMContentLoaded", () => {
    // 1. Mobile sidebar drawer controls
    const sidebar = document.getElementById("appSidebar");
    const backdrop = document.getElementById("sidebarBackdrop");
    const toggleBtn = document.getElementById("sidebarToggleBtn");
    const closeBtn = document.getElementById("sidebarCloseBtn");

    function closeSidebar() {
        if (sidebar) sidebar.classList.remove("show");
        if (backdrop) backdrop.classList.remove("show");
    }

    if (toggleBtn && sidebar && backdrop) {
        toggleBtn.addEventListener("click", () => {
            sidebar.classList.add("show");
            backdrop.classList.add("show");
        });
    }

    if (closeBtn) closeBtn.addEventListener("click", closeSidebar);
    if (backdrop) backdrop.addEventListener("click", closeSidebar);

    // 2. Password visibility toggle on the login page
    const togglePasswordBtn = document.getElementById("togglePasswordBtn");
    const passwordInput = document.getElementById("password");
    if (togglePasswordBtn && passwordInput) {
        togglePasswordBtn.addEventListener("click", () => {
            const isHidden = passwordInput.type === "password";
            passwordInput.type = isHidden ? "text" : "password";
            togglePasswordBtn.innerHTML = isHidden
                ? '<i class="bi bi-eye-slash"></i>'
                : '<i class="bi bi-eye"></i>';
        });
    }

    // 3. Honest notice for upcoming modules (Reports, Audit Trail, Intent Engine)
    const noticeArea = document.getElementById("moduleNoticeArea");
    document.querySelectorAll(".nav-link-upcoming").forEach((link) => {
        link.addEventListener("click", (event) => {
            const targetHref = link.getAttribute("href");
            if (targetHref === "#") {
                event.preventDefault();
            }
            closeSidebar();

            if (!noticeArea) return;
            const moduleName = link.dataset.upcoming || "This module";
            noticeArea.innerHTML = `
                <div class="alert alert-info alert-dismissible fade show small" role="alert">
                    <strong>${moduleName}</strong> will be enabled in the next phase.
                    <button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Close"></button>
                </div>
            `;
        });
    });

    // 4. Intent Console is handled by static/js/intent_console.js on dashboard.html

    // 5. Shared API Fetch Helper with CSRF Header & Loading State
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    const csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";

    function showAlert(containerId, message, type = "danger") {
        const container = document.getElementById(containerId);
        if (!container) return;
        container.innerHTML = `
            <div class="alert alert-${type} alert-dismissible fade show small py-2" role="alert">
                ${message}
                <button type="button" class="btn-close btn-close-sm" data-bs-dismiss="alert" aria-label="Close"></button>
            </div>
        `;
    }

    function setButtonLoading(button, isLoading, loadingText = "Saving...") {
        if (!button) return;
        if (isLoading) {
            button.dataset.originalHtml = button.innerHTML;
            button.disabled = true;
            button.innerHTML = `<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>${loadingText}`;
        } else {
            button.disabled = false;
            if (button.dataset.originalHtml) {
                button.innerHTML = button.dataset.originalHtml;
            }
        }
    }

    async function apiRequest(url, method, payload = null) {
        const options = {
            method,
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": csrfToken,
            },
        };
        if (payload !== null) {
            options.body = JSON.stringify(payload);
        }
        const response = await fetch(url, options);
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(data.error || `Request failed (${response.status})`);
        }
        return data;
    }

    // 6. Shared Delete Confirmation Modal
    let pendingDeleteEndpoint = null;
    const confirmDeleteModalEl = document.getElementById("confirmDeleteModal");
    const confirmDeleteModal = confirmDeleteModalEl
        ? new bootstrap.Modal(confirmDeleteModalEl)
        : null;
    const deleteTargetLabel = document.getElementById("deleteTargetLabel");
    const confirmDeleteBtn = document.getElementById("confirmDeleteBtn");

    document.querySelectorAll(".delete-record-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            pendingDeleteEndpoint = btn.dataset.endpoint;
            if (deleteTargetLabel) {
                deleteTargetLabel.textContent = btn.dataset.label || "this record";
            }
            if (confirmDeleteModal) confirmDeleteModal.show();
        });
    });

    if (confirmDeleteBtn) {
        confirmDeleteBtn.addEventListener("click", async () => {
            if (!pendingDeleteEndpoint) return;
            setButtonLoading(confirmDeleteBtn, true, "Deleting...");
            try {
                await apiRequest(pendingDeleteEndpoint, "DELETE");
                window.location.reload();
            } catch (err) {
                if (confirmDeleteModal) confirmDeleteModal.hide();
                showAlert("crudAlertContainer", err.message, "danger");
            } finally {
                setButtonLoading(confirmDeleteBtn, false);
            }
        });
    }

    // 7. Student Management Modal
    const studentModalEl = document.getElementById("studentModal");
    const studentModal = studentModalEl ? new bootstrap.Modal(studentModalEl) : null;
    const studentForm = document.getElementById("studentForm");
    const addStudentBtn = document.getElementById("addStudentBtn");

    if (addStudentBtn && studentForm) {
        addStudentBtn.addEventListener("click", () => {
            document.getElementById("studentModalLabel").textContent = "Add Student";
            document.getElementById("studentId").value = "";
            document.getElementById("studentModalAlert").innerHTML = "";
            studentForm.reset();
            document.getElementById("studentBranch").value = "CSE";
            document.getElementById("studentSemester").value = "5";
            document.getElementById("studentSection").value = "A";
        });
    }

    document.querySelectorAll(".edit-student-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            document.getElementById("studentModalLabel").textContent = "Edit Student";
            document.getElementById("studentModalAlert").innerHTML = "";
            document.getElementById("studentId").value = btn.dataset.id;
            document.getElementById("studentUsn").value = btn.dataset.usn;
            document.getElementById("studentName").value = btn.dataset.name;
            document.getElementById("studentBranch").value = btn.dataset.branch;
            document.getElementById("studentSemester").value = btn.dataset.semester;
            document.getElementById("studentSection").value = btn.dataset.section;
            document.getElementById("studentEmail").value = btn.dataset.email;
            document.getElementById("studentPhone").value = btn.dataset.phone;
            if (studentModal) studentModal.show();
        });
    });

    if (studentForm) {
        studentForm.addEventListener("submit", async (event) => {
            event.preventDefault();
            const id = document.getElementById("studentId").value;
            const saveBtn = document.getElementById("studentSaveBtn");
            const payload = {
                usn: document.getElementById("studentUsn").value.trim(),
                name: document.getElementById("studentName").value.trim(),
                branch: document.getElementById("studentBranch").value.trim(),
                semester: Number(document.getElementById("studentSemester").value),
                section: document.getElementById("studentSection").value.trim(),
                email: document.getElementById("studentEmail").value.trim(),
                phone: document.getElementById("studentPhone").value.trim(),
            };
            setButtonLoading(saveBtn, true);
            try {
                const url = id ? `/api/students/${id}` : "/api/students";
                await apiRequest(url, id ? "PUT" : "POST", payload);
                window.location.reload();
            } catch (err) {
                showAlert("studentModalAlert", err.message, "danger");
            } finally {
                setButtonLoading(saveBtn, false);
            }
        });
    }

    // 8. Subject Management Modal
    const subjectModalEl = document.getElementById("subjectModal");
    const subjectModal = subjectModalEl ? new bootstrap.Modal(subjectModalEl) : null;
    const subjectForm = document.getElementById("subjectForm");
    const addSubjectBtn = document.getElementById("addSubjectBtn");

    if (addSubjectBtn && subjectForm) {
        addSubjectBtn.addEventListener("click", () => {
            document.getElementById("subjectModalLabel").textContent = "Add Subject";
            document.getElementById("subjectId").value = "";
            document.getElementById("subjectModalAlert").innerHTML = "";
            subjectForm.reset();
            document.getElementById("subjectBranch").value = "CSE";
            document.getElementById("subjectSemester").value = "5";
            document.getElementById("subjectCredits").value = "4";
        });
    }

    document.querySelectorAll(".edit-subject-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            document.getElementById("subjectModalLabel").textContent = "Edit Subject";
            document.getElementById("subjectModalAlert").innerHTML = "";
            document.getElementById("subjectId").value = btn.dataset.id;
            document.getElementById("subjectCode").value = btn.dataset.code;
            document.getElementById("subjectName").value = btn.dataset.name;
            document.getElementById("subjectBranch").value = btn.dataset.branch;
            document.getElementById("subjectSemester").value = btn.dataset.semester;
            document.getElementById("subjectCredits").value = btn.dataset.credits;
            if (subjectModal) subjectModal.show();
        });
    });

    if (subjectForm) {
        subjectForm.addEventListener("submit", async (event) => {
            event.preventDefault();
            const id = document.getElementById("subjectId").value;
            const saveBtn = document.getElementById("subjectSaveBtn");
            const payload = {
                subject_code: document.getElementById("subjectCode").value.trim(),
                subject_name: document.getElementById("subjectName").value.trim(),
                branch: document.getElementById("subjectBranch").value.trim(),
                semester: Number(document.getElementById("subjectSemester").value),
                credits: Number(document.getElementById("subjectCredits").value),
            };
            setButtonLoading(saveBtn, true);
            try {
                const url = id ? `/api/subjects/${id}` : "/api/subjects";
                await apiRequest(url, id ? "PUT" : "POST", payload);
                window.location.reload();
            } catch (err) {
                showAlert("subjectModalAlert", err.message, "danger");
            } finally {
                setButtonLoading(saveBtn, false);
            }
        });
    }

    // 9. Marks Management Modal
    const markModalEl = document.getElementById("markModal");
    const markModal = markModalEl ? new bootstrap.Modal(markModalEl) : null;
    const markForm = document.getElementById("markForm");
    const addMarkBtn = document.getElementById("addMarkBtn");

    if (addMarkBtn && markForm) {
        addMarkBtn.addEventListener("click", () => {
            document.getElementById("markModalLabel").textContent = "Add Marks";
            document.getElementById("markId").value = "";
            document.getElementById("markModalAlert").innerHTML = "";
            markForm.reset();
            document.getElementById("markStudentId").disabled = false;
            document.getElementById("markSubjectId").disabled = false;
            document.getElementById("markMax").value = "100";
        });
    }

    document.querySelectorAll(".edit-mark-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            document.getElementById("markModalLabel").textContent = "Update Marks";
            document.getElementById("markModalAlert").innerHTML = "";
            document.getElementById("markId").value = btn.dataset.id;
            document.getElementById("markStudentId").value = btn.dataset.studentId;
            document.getElementById("markSubjectId").value = btn.dataset.subjectId;
            document.getElementById("markStudentId").disabled = true;
            document.getElementById("markSubjectId").disabled = true;
            document.getElementById("markObtained").value = btn.dataset.obtained;
            document.getElementById("markMax").value = btn.dataset.max;
            if (markModal) markModal.show();
        });
    });

    if (markForm) {
        markForm.addEventListener("submit", async (event) => {
            event.preventDefault();
            const id = document.getElementById("markId").value;
            const saveBtn = document.getElementById("markSaveBtn");
            const payload = id
                ? {
                    marks_obtained: Number(document.getElementById("markObtained").value),
                    max_marks: Number(document.getElementById("markMax").value),
                }
                : {
                    student_id: Number(document.getElementById("markStudentId").value),
                    subject_id: Number(document.getElementById("markSubjectId").value),
                    marks_obtained: Number(document.getElementById("markObtained").value),
                    max_marks: Number(document.getElementById("markMax").value),
                };
            setButtonLoading(saveBtn, true);
            try {
                const url = id ? `/api/marks/${id}` : "/api/marks";
                await apiRequest(url, id ? "PUT" : "POST", payload);
                window.location.reload();
            } catch (err) {
                showAlert("markModalAlert", err.message, "danger");
            } finally {
                setButtonLoading(saveBtn, false);
            }
        });
    }

    // 10. Attendance Management Modal
    const attendanceModalEl = document.getElementById("attendanceModal");
    const attendanceModal = attendanceModalEl ? new bootstrap.Modal(attendanceModalEl) : null;
    const attendanceForm = document.getElementById("attendanceForm");
    const addAttendanceBtn = document.getElementById("addAttendanceBtn");

    if (addAttendanceBtn && attendanceForm) {
        addAttendanceBtn.addEventListener("click", () => {
            document.getElementById("attendanceModalLabel").textContent = "Add Attendance";
            document.getElementById("attendanceId").value = "";
            document.getElementById("attendanceModalAlert").innerHTML = "";
            attendanceForm.reset();
            document.getElementById("attendanceStudentId").disabled = false;
            document.getElementById("attendanceSubjectId").disabled = false;
        });
    }

    document.querySelectorAll(".edit-attendance-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            document.getElementById("attendanceModalLabel").textContent = "Update Attendance";
            document.getElementById("attendanceModalAlert").innerHTML = "";
            document.getElementById("attendanceId").value = btn.dataset.id;
            document.getElementById("attendanceStudentId").value = btn.dataset.studentId;
            document.getElementById("attendanceSubjectId").value = btn.dataset.subjectId;
            document.getElementById("attendanceStudentId").disabled = true;
            document.getElementById("attendanceSubjectId").disabled = true;
            document.getElementById("attendanceHeld").value = btn.dataset.held;
            document.getElementById("attendanceAttended").value = btn.dataset.attended;
            if (attendanceModal) attendanceModal.show();
        });
    });

    if (attendanceForm) {
        attendanceForm.addEventListener("submit", async (event) => {
            event.preventDefault();
            const id = document.getElementById("attendanceId").value;
            const saveBtn = document.getElementById("attendanceSaveBtn");
            const payload = id
                ? {
                    classes_held: Number(document.getElementById("attendanceHeld").value),
                    classes_attended: Number(document.getElementById("attendanceAttended").value),
                }
                : {
                    student_id: Number(document.getElementById("attendanceStudentId").value),
                    subject_id: Number(document.getElementById("attendanceSubjectId").value),
                    classes_held: Number(document.getElementById("attendanceHeld").value),
                    classes_attended: Number(document.getElementById("attendanceAttended").value),
                };
            setButtonLoading(saveBtn, true);
            try {
                const url = id ? `/api/attendance/${id}` : "/api/attendance";
                await apiRequest(url, id ? "PUT" : "POST", payload);
                window.location.reload();
            } catch (err) {
                showAlert("attendanceModalAlert", err.message, "danger");
            } finally {
                setButtonLoading(saveBtn, false);
            }
        });
    }
});
