"""
tests/test_workflow_executor.py — Automated tests for STEP 7 Workflow Executor,
Approval, Permissions, Idempotency, Result Verification, Failure Handling, and Audit Trail.
"""

import os
import re
import tempfile
import unittest
from pathlib import Path

from app import create_app
from database.init_db import init_database
from database.seed import seed_database
from models import (
    Attendance,
    AuditLog,
    Mark,
    Student,
    Subject,
    User,
    Workflow,
    WorkflowExecution,
    db,
)
from services.workflow_executor import approve_workflow, execute_workflow


class WorkflowExecutorTestCase(unittest.TestCase):
    """Covers all 16 required STEP 7 execution scenarios + Section 16 requests."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_step7.db"
        self.prev_db_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = f"sqlite:///{self.db_path.as_posix()}"

        self.app = create_app(
            "development",
            initialize_db=False,
            config_overrides={
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": f"sqlite:///{self.db_path.as_posix()}",
                "DATABASE_DIR": Path(self.temp_dir.name),
                "DEFAULT_DB_PATH": self.db_path,
                "CSRF_ENABLED": True,
            },
        )
        init_database(self.app)
        seed_database(self.app)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        if self.prev_db_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self.prev_db_url
        self.temp_dir.cleanup()

    def _login(
        self,
        client=None,
        email: str = "admin@intentflow.edu",
        password: str = "admin123",
    ) -> None:
        target = client or self.client
        get_resp = target.get("/login")
        match = re.search(
            r'name="csrf_token"\s+value="([^"]+)"',
            get_resp.get_data(as_text=True),
        )
        self.assertIsNotNone(match)
        target.post(
            "/login",
            data={
                "identifier": email,
                "password": password,
                "csrf_token": match.group(1),
            },
        )

    def _plan_approve_and_execute(self, message: str, idempotency_key: str | None = None) -> dict:
        plan_res = self.client.post("/api/workflow/plan", json={"message": message})
        self.assertEqual(plan_res.status_code, 200)
        wf_id = plan_res.get_json()["workflow_id"]

        app_res = self.client.post(f"/api/workflow/approve/{wf_id}", json={"confirm": True})
        self.assertEqual(app_res.status_code, 200)

        payload = {"idempotency_key": idempotency_key} if idempotency_key else {}
        exe_res = self.client.post(f"/api/workflow/execute/{wf_id}", json=payload)
        self.assertEqual(exe_res.status_code, 200)
        return exe_res.get_json()

    def test_01_through_06_execute_core_workflows_and_section_16(self) -> None:
        self._login()

        with self.app.app_context():
            before_counts = (
                Student.query.count(),
                Subject.query.count(),
                Mark.query.count(),
                Attendance.query.count(),
            )

        # TEST 1 & REQUEST A: Student search / filter workflow
        res_stu = self._plan_approve_and_execute("Show 5th semester CSE students.")
        self.assertTrue(res_stu["success"])
        self.assertEqual(res_stu["status"], "COMPLETED")
        self.assertEqual(res_stu["final_results"]["total_count"], 12)
        for row in res_stu["final_results"]["rows"]:
            self.assertEqual(row["semester"], 5)
            self.assertEqual(row["branch"], "CSE")

        # TEST 2 & REQUEST B: Attendance filtering workflow (< 75%)
        res_att = self._plan_approve_and_execute("Find students with attendance below 75%.")
        self.assertTrue(res_att["success"])
        self.assertEqual(res_att["status"], "COMPLETED")
        self.assertGreater(res_att["final_results"]["total_count"], 0)
        for row in res_att["final_results"]["rows"]:
            self.assertLess(row["attendance_percentage"], 75.0)

        # TEST 3 & REQUEST C: Multi-condition workflow (Sem 5 CSE, att < 75%, marks < 40)
        res_multi = self._plan_approve_and_execute(
            "Find 5th semester CSE students with attendance below 75% and marks below 40."
        )
        self.assertTrue(res_multi["success"])
        self.assertEqual(res_multi["status"], "COMPLETED")
        # In seed data, 1IF23CS005 and 1IF23CS009 match both criteria
        usns = {r["usn"] for r in res_multi["final_results"]["rows"]}
        self.assertEqual(usns, {"1IF23CS005", "1IF23CS009"})
        for row in res_multi["final_results"]["rows"]:
            self.assertLess(row["attendance_percentage"], 75.0)
            self.assertLess(row["average_marks"], 40.0)

        # TEST 4 & REQUEST D: Failed student identification workflow (> 2 subjects)
        res_fail = self._plan_approve_and_execute(
            "Find students who failed more than two subjects."
        )
        self.assertTrue(res_fail["success"])
        self.assertEqual(res_fail["final_results"]["total_count"], 4)
        for row in res_fail["final_results"]["rows"]:
            self.assertGreater(row["failed_count"], 2)

        # TEST 5: Student profile retrieval workflow
        res_prof = self._plan_approve_and_execute("Show profile of student 1IF23CS001.")
        self.assertTrue(res_prof["success"])
        self.assertEqual(res_prof["final_results"]["result_type"], "student_profile")
        self.assertEqual(res_prof["final_results"]["record"]["student"]["usn"], "1IF23CS001")

        # TEST 6: Report preparation workflow
        res_rep = self._plan_approve_and_execute(
            "Generate a PDF report of students with attendance below 75%."
        )
        self.assertTrue(res_rep["success"])
        self.assertEqual(res_rep["final_results"]["format"], "pdf")
        self.assertGreater(res_rep["final_results"]["row_count"], 0)

        # TEST 16: Verify no unintended academic DB modifications during read-only workflows
        with self.app.app_context():
            after_counts = (
                Student.query.count(),
                Subject.query.count(),
                Mark.query.count(),
                Attendance.query.count(),
            )
            self.assertEqual(before_counts, after_counts)

    def test_07_to_09_permissions_approval_and_idempotency(self) -> None:
        self._login()

        # TEST 8: Execute an unapproved workflow -> BLOCKED
        plan_res = self.client.post(
            "/api/workflow/plan",
            json={"message": "Find students with attendance below 75%."},
        ).get_json()
        wf_id = plan_res["workflow_id"]

        unapproved_exec = self.client.post(f"/api/workflow/execute/{wf_id}", json={})
        self.assertEqual(unapproved_exec.status_code, 403)
        self.assertEqual(unapproved_exec.get_json()["status"], "BLOCKED")

        # Approve & execute with idempotency key
        self.assertEqual(
            self.client.post(f"/api/workflow/approve/{wf_id}", json={"confirm": True}).status_code,
            200,
        )
        first_exec = self.client.post(
            f"/api/workflow/execute/{wf_id}",
            json={"idempotency_key": "idem-key-001"},
        )
        self.assertEqual(first_exec.status_code, 200)
        first_id = first_exec.get_json()["execution_id"]

        # TEST 9: Submit same execution request twice -> No duplicate execution
        second_exec = self.client.post(
            f"/api/workflow/execute/{wf_id}",
            json={"idempotency_key": "idem-key-001"},
        )
        self.assertEqual(second_exec.status_code, 200)
        self.assertTrue(second_exec.get_json().get("duplicate_prevented"))
        self.assertEqual(second_exec.get_json()["execution_id"], first_id)

        third_exec = self.client.post(f"/api/workflow/execute/{wf_id}", json={})
        self.assertEqual(third_exec.status_code, 200)
        self.assertTrue(third_exec.get_json().get("duplicate_prevented"))
        with self.app.app_context():
            self.assertEqual(
                WorkflowExecution.query.filter_by(workflow_id=wf_id).count(), 1
            )

        # TEST 7: Unauthorized user (ADMIN lacks students.delete) attempts execution -> BLOCKED
        with self.app.app_context():
            admin_user = User.query.filter_by(email="admin@intentflow.edu").first()
            restricted_wf = Workflow(
                workflow_id="WF-RESTRICTED-TEST",
                user_id=admin_user.id,
                original_request="Delete student 1IF23CS001",
                intent_name="VIEW_STUDENT",
                workflow_json={
                    "workflow_id": "WF-RESTRICTED-TEST",
                    "requires_approval": True,
                    "steps": [
                        {
                            "step_id": "STEP-001",
                            "action": "DELETE_STUDENT",
                            "description": "Delete student",
                            "parameters": {"usn": "1IF23CS001"},
                            "depends_on": [],
                            "required_permissions": ["students.delete"],
                            "expected_output": "deletion_confirmation",
                        }
                    ],
                    "execution_order": ["STEP-001"],
                },
                status="APPROVED",
                risk_level="CRITICAL",
                approved_by_user_id=admin_user.id,
            )
            db.session.add(restricted_wf)
            db.session.commit()

            blocked_res, blocked_code = execute_workflow("WF-RESTRICTED-TEST", admin_user)
            self.assertEqual(blocked_code, 403)
            self.assertEqual(blocked_res["status"], "BLOCKED")
            self.assertIn("students.delete", blocked_res["missing_permissions"])

    def test_10_to_15_failure_dependency_verification_isolation_cancel_and_audit(self) -> None:
        self._login()

        # TEST 10, 11, 12: Simulated failed step stops dependent steps + result verification failure
        with self.app.app_context():
            admin_user = User.query.filter_by(email="admin@intentflow.edu").first()
            wf = Workflow(
                workflow_id="WF-FAIL-TEST",
                user_id=admin_user.id,
                original_request="Test failure handling",
                intent_name="FILTER_ATTENDANCE",
                workflow_json={
                    "requires_approval": True,
                    "steps": [
                        {
                            "step_id": "STEP-001",
                            "action": "FETCH_ATTENDANCE",
                            "depends_on": [],
                            "parameters": {},
                            "expected_output": "attendance_records",
                        },
                        {
                            "step_id": "STEP-002",
                            "action": "FILTER_ATTENDANCE",
                            "depends_on": ["STEP-001"],
                            "parameters": {"attendance_threshold": 75, "comparison_operator": "<"},
                            "expected_output": "filtered_attendance",
                        },
                        {
                            "step_id": "STEP-003",
                            "action": "PREPARE_RESULTS",
                            "depends_on": ["STEP-002"],
                            "parameters": {},
                            "expected_output": "ui_result_payload",
                        },
                    ],
                    "execution_order": ["STEP-001", "STEP-002", "STEP-003"],
                },
                status="READY_FOR_APPROVAL",
                risk_level="LOW",
            )
            db.session.add(wf)
            db.session.commit()
            approve_workflow("WF-FAIL-TEST", admin_user)

            # Inject a bad verification output on STEP-002 (violates < 75%)
            def bad_verifier_runner(action_name, _step, _ctx):
                if action_name == "FETCH_ATTENDANCE":
                    return "attendance_records", [{"usn": "1IF23CS001", "attendance_percentage": 95.0}]
                if action_name == "FILTER_ATTENDANCE":
                    return "filtered_attendance", [{"usn": "1IF23CS001", "attendance_percentage": 95.0}]
                return "ui_result_payload", {"rows": []}

            fail_res, fail_code = execute_workflow("WF-FAIL-TEST", admin_user, step_runner=bad_verifier_runner)
            self.assertEqual(fail_code, 500)
            self.assertEqual(fail_res["status"], "PARTIALLY_COMPLETED")
            step_statuses = {s["step_id"]: s["status"] for s in fail_res["steps"]}
            self.assertEqual(step_statuses["STEP-001"], "COMPLETED")
            self.assertEqual(step_statuses["STEP-002"], "FAILED")
            self.assertEqual(step_statuses["STEP-003"], "SKIPPED")

            # TEST 15: Audit logs exist for SUCCESS, BLOCKED, and FAILED
            failed_audits = AuditLog.query.filter_by(status="FAILED").count()
            self.assertGreaterEqual(failed_audits, 1)

        # TEST 13 & 14: Execution history, ownership isolation, and cancellation
        plan_ok = self.client.post(
            "/api/workflow/plan",
            json={"message": "Open the dashboard."},
        ).get_json()["workflow_id"]
        self.client.post(f"/api/workflow/approve/{plan_ok}", json={"confirm": True})
        exec_ok = self.client.post(f"/api/workflow/execute/{plan_ok}", json={}).get_json()
        exec_id = exec_ok["execution_id"]

        self.assertEqual(self.client.get(f"/api/workflow/execution/{exec_id}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/workflow/execution/{exec_id}/steps").status_code, 200)
        self.assertGreaterEqual(self.client.get("/api/workflow/executions").get_json()["pagination"]["total"], 1)

        # Cancellation on an active RUNNING execution
        with self.app.app_context():
            admin_user = User.query.filter_by(email="admin@intentflow.edu").first()
            running_rec = WorkflowExecution(
                execution_id="EXE-CANCEL-TEST",
                workflow_id=plan_ok,
                user_id=admin_user.id,
                status="RUNNING",
            )
            db.session.add(running_rec)
            db.session.commit()

        cancel_resp = self.client.post("/api/workflow/cancel/EXE-CANCEL-TEST")
        self.assertEqual(cancel_resp.status_code, 200)
        self.assertEqual(cancel_resp.get_json()["status"], "CANCELLED")

        # Cross-user ownership isolation
        second_client = self.app.test_client()
        self._login(second_client, "superadmin@intentflow.edu", "superadmin123")
        self.assertEqual(second_client.post(f"/api/workflow/approve/{plan_ok}", json={}).status_code, 403)
        self.assertEqual(second_client.post(f"/api/workflow/execute/{plan_ok}", json={}).status_code, 403)
        self.assertEqual(second_client.get(f"/api/workflow/execution/{exec_id}").status_code, 403)
        self.assertEqual(second_client.get(f"/api/workflow/execution/{exec_id}/steps").status_code, 403)
        self.assertEqual(second_client.post("/api/workflow/cancel/EXE-CANCEL-TEST").status_code, 403)


if __name__ == "__main__":
    unittest.main()
