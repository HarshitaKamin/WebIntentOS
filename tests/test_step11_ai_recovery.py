"""
tests/test_step11_ai_recovery.py — Comprehensive automated tests for STEP 11:
- Advanced Intent Understanding & multi-phrasing equivalence
- Intelligent Clarification Engine & workflow version updates
- Multi-turn follow-up context
- Self-Correcting Workflow Retry Engine & duplicate retry prevention
- Real-time 9-stage status visualization API & UI
- Permission enforcement & audit integrity
- All 6 Advanced Demo Scenarios against seeded SQLite records
"""

import os
import re
import tempfile
import unittest
from pathlib import Path

from app import create_app
from database.init_db import init_database
from database.seed import seed_database
from models import AuditLog, User, Workflow, WorkflowExecution, db
from services.intent_engine import parse_intent
from services.recovery_engine import sanitize_error_message
from services.workflow_executor import approve_workflow, execute_workflow, retry_execution


class Step11AIRecoveryTestCase(unittest.TestCase):
    """Covers all STEP 11 intelligence, clarification, recovery, and demo scenarios."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_step11.db"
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

    def _run_e2e(self, message: str) -> dict:
        plan_res = self.client.post("/api/workflow/plan", json={"message": message})
        self.assertEqual(plan_res.status_code, 200)
        plan = plan_res.get_json()
        self.assertTrue(plan["success"], msg=f"Plan failed for '{message}': {plan}")
        wf_id = plan["workflow_id"]

        app_res = self.client.post(f"/api/workflow/approve/{wf_id}", json={"confirm": True})
        self.assertEqual(app_res.status_code, 200)

        exe_res = self.client.post(f"/api/workflow/execute/{wf_id}", json={})
        self.assertEqual(exe_res.status_code, 200)
        return exe_res.get_json()

    def test_01_varied_expressions_intent_analysis_and_uncertainty_guard(self) -> None:
        with self.app.app_context():
            att_phrases = [
                "Find students with attendance below 75%.",
                "List students whose attendance is under 75 percent.",
                "Show students not meeting 75% attendance.",
            ]
            for phrase in att_phrases:
                parsed = parse_intent(phrase)
                self.assertTrue(parsed["success"], msg=phrase)
                self.assertEqual(parsed["intent"], "FILTER_ATTENDANCE")
                self.assertGreaterEqual(parsed["confidence"], 0.75)
                self.assertEqual(parsed["confidence_level"], "HIGH")
                self.assertEqual(parsed["parameters"]["attendance_threshold"], 75)
                self.assertIn("goal", parsed["intent_analysis"])
                self.assertIn("expected_result", parsed["intent_analysis"])

            fail_phrases = [
                "Find students who failed more than two subjects.",
                "List students having backlogs more than 2 subjects.",
            ]
            for phrase in fail_phrases:
                parsed = parse_intent(phrase)
                self.assertTrue(parsed["success"], msg=phrase)
                self.assertEqual(parsed["intent"], "FIND_FAILED_STUDENTS")
                self.assertGreaterEqual(parsed["confidence"], 0.75)

            # Uncertain / nonsense request must NEVER plan executable steps
            uncertain = parse_intent("Maybe check cafeteria menu timing?")
            self.assertFalse(uncertain["success"])
            self.assertTrue(uncertain["uncertainty_blocked"])

    def test_02_clarification_engine_preserves_params_and_updates_original_workflow(self) -> None:
        self._login()

        # Ambiguous instruction: "Show students with low marks."
        amb_res = self.client.post(
            "/api/workflow/plan",
            json={"message": "Show students with low marks."},
        )
        self.assertEqual(amb_res.status_code, 200)
        amb_data = amb_res.get_json()
        self.assertFalse(amb_data["success"])
        self.assertEqual(amb_data["status"], "NEEDS_CLARIFICATION")
        self.assertEqual(amb_data["intent"], "FILTER_MARKS")
        self.assertTrue(amb_data["needs_clarification"])
        self.assertIn("semester", amb_data["clarification_question"].lower())
        self.assertTrue(len(amb_data["clarification_options"]) >= 2)
        wf_id = amb_data["workflow_id"]

        # Interactive clarification option updates the SAME workflow ID
        clar_res = self.client.post(
            f"/api/workflow/clarify/{wf_id}",
            json={"response": "5th semester"},
        )
        self.assertEqual(clar_res.status_code, 200)
        clar_data = clar_res.get_json()
        self.assertTrue(clar_data["success"])
        self.assertEqual(clar_data["workflow_id"], wf_id)
        self.assertEqual(clar_data["version"], 2)
        self.assertEqual(clar_data["status"], "READY_FOR_APPROVAL")
        self.assertEqual(clar_data["entities"]["semester"], 5)
        self.assertEqual(clar_data["parameters"]["marks_threshold"], 50)

        # Updated workflow approves and executes cleanly against seeded DB
        self.assertEqual(
            self.client.post(f"/api/workflow/approve/{wf_id}", json={"confirm": True}).status_code,
            200,
        )
        exe_data = self.client.post(f"/api/workflow/execute/{wf_id}", json={}).get_json()
        self.assertTrue(exe_data["success"])
        self.assertGreater(exe_data["final_results"]["total_count"], 0)
        for row in exe_data["final_results"]["rows"]:
            self.assertEqual(row["semester"], 5)
            self.assertLess(row["average_marks"], 50.0)

        # Also test preserving previously extracted branch/format across PDF report clarification
        rep_amb = self.client.post(
            "/api/workflow/plan",
            json={"message": "Generate a CSV attendance report."},
        ).get_json()
        self.assertTrue(rep_amb["needs_clarification"])
        self.assertEqual(rep_amb["parameters"]["report_format"], "csv")
        rep_wf_id = rep_amb["workflow_id"]

        rep_clar = self.client.post(
            f"/api/workflow/clarify/{rep_wf_id}",
            json={"response": "5th semester CSE"},
        ).get_json()
        self.assertTrue(rep_clar["success"])
        self.assertEqual(rep_clar["workflow_id"], rep_wf_id)
        self.assertEqual(rep_clar["parameters"]["report_format"], "csv")
        self.assertEqual(rep_clar["entities"]["semester"], 5)
        self.assertEqual(rep_clar["entities"]["branch"], "CSE")

    def test_03_followup_conversation_context(self) -> None:
        self._login()

        # Turn 1: establish CSE 5th sem context
        t1 = self.client.post(
            "/api/intent/parse",
            json={"message": "Show 5th semester CSE students."},
        ).get_json()
        self.assertTrue(t1["success"])

        # Turn 2: follow-up changing semester while preserving branch & intent
        t2 = self.client.post(
            "/api/intent/parse",
            json={"message": "What about 6th semester?"},
        ).get_json()
        self.assertTrue(t2["success"])
        self.assertTrue(t2["context_used"])
        self.assertEqual(t2["entities"]["semester"], 6)
        self.assertEqual(t2["entities"]["branch"], "CSE")
        self.assertEqual(t2["intent"], "FILTER_STUDENTS")

        # Turn 3: follow-up filtering those students by attendance
        t3 = self.client.post(
            "/api/intent/parse",
            json={"message": "Filter those with attendance below 75%."},
        ).get_json()
        self.assertTrue(t3["success"])
        self.assertTrue(t3["context_used"])
        self.assertEqual(t3["entities"]["semester"], 6)
        self.assertEqual(t3["entities"]["branch"], "CSE")
        self.assertEqual(t3["intent"], "FILTER_ATTENDANCE")

    def test_04_self_correcting_retry_error_analysis_and_duplicate_prevention(self) -> None:
        self._login()
        plan = self.client.post(
            "/api/workflow/plan",
            json={"message": "Show 5th semester CSE students."},
        ).get_json()
        wf_id = plan["workflow_id"]

        with self.app.app_context():
            admin_user = User.query.filter_by(email="admin@intentflow.edu").first()
            approve_workflow(wf_id, admin_user, confirm=True)

            from services.action_executor import execute_registered_action

            # Fail deliberately on STEP-002 (after STEP-001 FETCH_STUDENTS succeeds)
            def fail_step2_runner(action_name, step_def, context):
                if step_def.get("step_id") == "STEP-002":
                    raise RuntimeError(
                        'Traceback (most recent call last): File "C:/secret/app.py", line 99: transient read error'
                    )
                return execute_registered_action(action_name, step_def, context)

            fail_res, fail_code = execute_workflow(wf_id, admin_user, step_runner=fail_step2_runner)
            self.assertEqual(fail_code, 500)
            self.assertEqual(fail_res["status"], "PARTIALLY_COMPLETED")
            failed_exec_id = fail_res["execution_id"]
            failed_audit_id = fail_res["audit_id"]

            # Safe error analysis: failed step identified, stack trace/path stripped, retryable suggested
            fa = fail_res["failure_analysis"]
            self.assertEqual(fa["error_category"], "EXECUTION_FAILURE")
            self.assertEqual(fa["failed_step"]["step_id"], "STEP-002")
            self.assertTrue(fa["retryable"])
            self.assertNotIn("Traceback", fail_res["error"])
            self.assertNotIn("C:/secret", fail_res["error"])
            self.assertTrue(
                any(s["action_type"] == "retry_execution" for s in fa["recovery_strategies"])
            )

            # Retry failed steps via API -> resumes from STEP-002, reuses STEP-001
            retry_resp = self.client.post(
                f"/api/workflow/retry/{failed_exec_id}",
                json={"idempotency_key": "retry-key-1"},
            )
            self.assertEqual(retry_resp.status_code, 200)
            retry_data = retry_resp.get_json()
            self.assertTrue(retry_data["success"])
            self.assertEqual(retry_data["status"], "COMPLETED")
            self.assertEqual(retry_data["workflow_id"], wf_id)
            self.assertEqual(retry_data["retry_of_execution_id"], failed_exec_id)
            self.assertEqual(retry_data["resumed_from_step"], "STEP-002")
            self.assertIn("STEP-001", retry_data["reused_steps"])
            self.assertEqual(retry_data["final_results"]["total_count"], 12)

            # Duplicate retry prevention: retrying same execution again must not re-run
            dup_retry = self.client.post(f"/api/workflow/retry/{failed_exec_id}", json={})
            self.assertEqual(dup_retry.status_code, 200)
            dup_data = dup_retry.get_json()
            self.assertTrue(dup_data.get("duplicate_prevented"))
            self.assertEqual(WorkflowExecution.query.filter_by(workflow_id=wf_id).count(), 2)

            # Original failed AuditLog preserved untouched alongside new retry audit log
            orig_audit = db.session.get(AuditLog, failed_audit_id)
            self.assertEqual(orig_audit.status, "FAILED")
            self.assertEqual(orig_audit.execution_status, "PARTIALLY_COMPLETED")
            self.assertEqual(AuditLog.query.filter_by(workflow_id=wf_id).count(), 2)

            # Test missing-record safe error classification helper
            sanitized = sanitize_error_message(
                'Traceback (most recent call last):\n  File "app.py", line 10\nNo matching student found.'
            )
            self.assertNotIn("Traceback", sanitized)
            self.assertIn("No matching student", sanitized)

    def test_05_realtime_stages_permissions_and_all_six_demo_scenarios(self) -> None:
        # Unauthenticated rejected
        self.assertEqual(
            self.client.post("/api/workflow/clarify/WF-NONE", json={"response": "sem 5"}).status_code,
            401,
        )
        self.assertEqual(
            self.client.post("/api/workflow/retry/EXE-NONE", json={}).status_code,
            401,
        )

        self._login(self.client, "admin@intentflow.edu", "admin123")

        # Execute all 6 required STEP 11 Demo Scenarios against real seeded DB records:
        # 1. Attendance below 75%
        s1 = self._run_e2e("Find students with attendance below 75%.")
        self.assertGreater(s1["final_results"]["total_count"], 0)
        for row in s1["final_results"]["rows"]:
            self.assertLess(row["attendance_percentage"], 75.0)

        # 2. Failed more than two subjects
        s2 = self._run_e2e("Find students who failed more than two subjects.")
        self.assertEqual(s2["final_results"]["total_count"], 4)

        # 3. Semester-wise student performance
        s3 = self._run_e2e("Show semester-wise student performance.")
        self.assertEqual(s3["final_results"]["ui_component"], "semester_performance_table")
        self.assertEqual(s3["final_results"]["total_count"], 2)  # Sem 5 & Sem 6 in seed DB
        sems = {r["semester"]: r for r in s3["final_results"]["rows"]}
        self.assertEqual(sems[5]["total_students"], 12)
        self.assertEqual(sems[6]["total_students"], 10)

        # 4. Marks below specified threshold
        s4 = self._run_e2e("Find students with marks below 50.")
        self.assertGreater(s4["final_results"]["total_count"], 0)
        for row in s4["final_results"]["rows"]:
            self.assertLess(row["average_marks"], 50.0)

        # 5. Generate academic performance report
        s5 = self._run_e2e("Generate academic performance report as PDF.")
        self.assertEqual(s5["final_results"]["ui_component"], "report_preview")
        self.assertEqual(s5["final_results"]["format"], "pdf")
        self.assertEqual(s5["final_results"]["row_count"], 22)

        # 6. Compare attendance and marks
        s6 = self._run_e2e("Compare attendance and marks.")
        self.assertEqual(s6["final_results"]["ui_component"], "comparison_table")
        self.assertEqual(s6["final_results"]["total_count"], 22)
        self.assertIn("correlation_cohort", s6["final_results"]["rows"][0])

        # Verify 9-stage real-time visualization endpoint
        exec_id = s6["execution_id"]
        steps_res = self.client.get(f"/api/workflow/execution/{exec_id}/steps").get_json()
        stages = steps_res["pipeline_stages"]
        self.assertEqual(len(stages), 9)
        self.assertTrue(all(st["status"] == "SUCCESS" for st in stages))

        # Cross-user ownership enforcement on clarify & retry
        super_client = self.app.test_client()
        self._login(super_client, "superadmin@intentflow.edu", "superadmin123")
        amb = super_client.post(
            "/api/workflow/plan",
            json={"message": "Show students with low marks."},
        ).get_json()
        self.assertEqual(
            self.client.post(
                f"/api/workflow/clarify/{amb['workflow_id']}",
                json={"response": "5th semester"},
            ).status_code,
            403,
        )
        self.assertEqual(
            super_client.post(f"/api/workflow/retry/{exec_id}", json={}).status_code,
            403,
        )

        # Dashboard renders 9-stage visualization & all 6 demo buttons
        dash_html = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn("9. Audit Recording", dash_html)
        self.assertIn("Compare attendance and marks.", dash_html)
        self.assertIn("Show semester-wise student performance.", dash_html)


if __name__ == "__main__":
    unittest.main()
