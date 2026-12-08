"""
tests/test_workflow_planner.py — Automated tests for STEP 6 Workflow Planner,
Action Registry, DAG Dependency Resolver, Validation, Risk, Permissions, and APIs.
"""

import os
import re
import tempfile
import unittest
from pathlib import Path

from app import create_app
from database.init_db import init_database
from database.seed import seed_database
from models import Attendance, Mark, Student, Subject, Workflow, db
from services.dependency_resolver import resolve_dependencies
from services.workflow_planner import plan_workflow
from services.workflow_registry import ACTION_REGISTRY
from services.workflow_validator import validate_workflow


class WorkflowPlannerTestCase(unittest.TestCase):
    """Covers all 17 required STEP 6 workflow planner tests."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_step6.db"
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

    def test_01_registry_and_workflows_across_intents(self) -> None:
        self.assertIn("FETCH_STUDENTS", ACTION_REGISTRY)
        self.assertIn("EXPORT_PDF", ACTION_REGISTRY)
        self.assertIn("OPEN_DASHBOARD", ACTION_REGISTRY)

        with self.app.app_context():
            # 1. Simple student search / filter workflow
            wf_stu = plan_workflow("Show 5th semester CSE students.", persist=False)
            self.assertTrue(wf_stu["success"])
            self.assertEqual(wf_stu["status"], "READY_FOR_APPROVAL")
            self.assertEqual(wf_stu["risk_level"], "LOW")
            self.assertIn("students.read", wf_stu["required_permissions"])
            actions = [s["action"] for s in wf_stu["steps"]]
            self.assertEqual(actions, ["FETCH_STUDENTS", "FILTER_STUDENTS", "PREPARE_RESULTS"])

            # 2. Attendance filtering workflow
            wf_att = plan_workflow("Find students with attendance below 75%.", persist=False)
            self.assertTrue(wf_att["success"])
            self.assertEqual(
                [s["action"] for s in wf_att["steps"]],
                ["FETCH_ATTENDANCE", "FILTER_ATTENDANCE", "CALCULATE_ATTENDANCE", "PREPARE_RESULTS"],
            )

            # 3. Multi-condition academic filtering workflow (parallel DAG branches)
            wf_multi = plan_workflow(
                "Find students with marks below 40 and attendance below 75%.",
                persist=False,
            )
            self.assertTrue(wf_multi["success"])
            multi_actions = [s["action"] for s in wf_multi["steps"]]
            self.assertIn("FETCH_ATTENDANCE", multi_actions)
            self.assertIn("FETCH_MARKS", multi_actions)
            self.assertIn("FILTER_RESULTS", multi_actions)
            self.assertIn("marks.read", wf_multi["required_permissions"])
            self.assertIn("attendance.read", wf_multi["required_permissions"])
            # Confirm independent branches can be grouped in parallel wavefronts
            self.assertTrue(any(len(group) > 1 for group in wf_multi["parallel_groups"]))

            # 4. Failed student identification workflow
            wf_fail = plan_workflow(
                "Show students who failed more than two subjects.",
                persist=False,
            )
            self.assertTrue(wf_fail["success"])
            self.assertEqual(
                [s["action"] for s in wf_fail["steps"]],
                [
                    "FETCH_MARKS",
                    "CALCULATE_PERFORMANCE",
                    "FIND_FAILED_STUDENTS",
                    "FILTER_RESULTS",
                    "PREPARE_RESULTS",
                ],
            )

            # 5. PDF report workflow (MEDIUM risk + approval)
            wf_pdf = plan_workflow(
                "Generate a PDF report of students with attendance below 75%.",
                persist=False,
            )
            self.assertTrue(wf_pdf["success"])
            self.assertEqual(wf_pdf["risk_level"], "MEDIUM")
            self.assertTrue(wf_pdf["requires_approval"])
            self.assertIn("reports.generate", wf_pdf["required_permissions"])
            self.assertEqual(wf_pdf["steps"][-1]["action"], "EXPORT_PDF")

            # 6. CSV report workflow
            wf_csv = plan_workflow(
                "Generate a CSV report of students with attendance below 75%.",
                persist=False,
            )
            self.assertTrue(wf_csv["success"])
            self.assertEqual(wf_csv["risk_level"], "MEDIUM")
            self.assertEqual(wf_csv["steps"][-1]["action"], "EXPORT_CSV")

            # 7. Subject search workflow
            wf_sub = plan_workflow("Show 5th semester CSE subjects.", persist=False)
            self.assertTrue(wf_sub["success"])
            self.assertEqual(
                [s["action"] for s in wf_sub["steps"]],
                ["FETCH_SUBJECTS", "SEARCH_SUBJECTS", "PREPARE_RESULTS"],
            )
            self.assertIn("subjects.read", wf_sub["required_permissions"])

            # 8. Dashboard navigation workflow
            wf_nav = plan_workflow("Open the dashboard.", persist=False)
            self.assertTrue(wf_nav["success"])
            self.assertEqual([s["action"] for s in wf_nav["steps"]], ["OPEN_DASHBOARD"])

    def test_02_missing_params_unsupported_circular_and_invalid_actions(self) -> None:
        with self.app.app_context():
            # 9. Missing parameters -> clarification, no misleading workflow
            missing = plan_workflow("Show student marks.", persist=False)
            self.assertFalse(missing["success"])
            self.assertEqual(missing["status"], "NEEDS_CLARIFICATION")
            self.assertEqual(missing["steps"], [])

            # 10. Unsupported intent
            unsupported = plan_workflow("Book a flight to London.", persist=False)
            self.assertFalse(unsupported["success"])
            self.assertEqual(unsupported["steps"], [])
            self.assertTrue(len(unsupported["validation_errors"]) > 0)

        # 11. Circular dependency detection
        circular_steps = [
            {"step_id": "STEP-001", "action": "FETCH_STUDENTS", "depends_on": ["STEP-002"], "parameters": {}, "expected_output": "x"},
            {"step_id": "STEP-002", "action": "FILTER_STUDENTS", "depends_on": ["STEP-001"], "parameters": {}, "expected_output": "y"},
        ]
        dep_res = resolve_dependencies(circular_steps)
        self.assertFalse(dep_res["valid"])
        self.assertTrue(any("Circular" in err for err in dep_res["errors"]))

        # Missing dependency detection
        missing_dep_steps = [
            {"step_id": "STEP-001", "action": "FETCH_STUDENTS", "depends_on": ["STEP-999"], "parameters": {}, "expected_output": "x"},
        ]
        dep_miss = resolve_dependencies(missing_dep_steps)
        self.assertFalse(dep_miss["valid"])
        self.assertTrue(any("Missing dependency" in err for err in dep_miss["errors"]))

        # 12. Invalid action detection
        invalid_action_steps = [
            {"step_id": "STEP-001", "action": "DROP_ALL_TABLES", "depends_on": [], "parameters": {}, "expected_output": "boom"},
        ]
        val_res = validate_workflow({"intent": "FILTER_STUDENTS"}, invalid_action_steps)
        self.assertFalse(val_res["valid"])
        self.assertTrue(any("unregistered action" in err for err in val_res["errors"]))

        # 13 & 14. Risk classification for HIGH/CRITICAL actions
        critical_steps = [
            {"step_id": "STEP-001", "action": "DELETE_STUDENT", "depends_on": [], "parameters": {"usn": "1IF23CS001"}, "expected_output": "deletion_confirmation"},
        ]
        crit_val = validate_workflow({"intent": "VIEW_STUDENT"}, critical_steps)
        self.assertTrue(crit_val["valid"])
        self.assertEqual(crit_val["risk_level"], "CRITICAL")
        self.assertIn("students.delete", crit_val["required_permissions"])
        self.assertTrue(crit_val["requires_approval"])

    def test_03_api_auth_persistence_retrieval_isolation_and_no_db_mutation(self) -> None:
        # 16. Authentication required
        self.assertEqual(self.client.post("/api/workflow/plan", json={"message": "Open dashboard"}).status_code, 401)
        self.assertEqual(self.client.get("/api/workflow/supported-actions").status_code, 401)
        self.assertEqual(self.client.get("/api/workflow/status/WF-NONE").status_code, 401)
        self.assertEqual(self.client.get("/api/workflow/plan/WF-NONE").status_code, 401)

        self._login(self.client, "admin@intentflow.edu", "admin123")

        # Supported actions API
        actions_res = self.client.get("/api/workflow/supported-actions")
        self.assertEqual(actions_res.status_code, 200)
        self.assertGreaterEqual(actions_res.get_json()["count"], 25)

        # Snapshot academic counts to prove planning does NOT mutate academic data
        with self.app.app_context():
            counts_before = (
                Student.query.count(),
                Subject.query.count(),
                Mark.query.count(),
                Attendance.query.count(),
            )

        # 15. Plan & serialize via API
        plan_res = self.client.post(
            "/api/workflow/plan",
            json={"message": "Generate a PDF report of low attendance students."},
        )
        self.assertEqual(plan_res.status_code, 200)
        body = plan_res.get_json()
        self.assertTrue(body["success"])
        self.assertTrue(body["workflow_id"].startswith("WF-"))
        self.assertEqual(body["status"], "READY_FOR_APPROVAL")
        self.assertEqual(body["risk_level"], "MEDIUM")
        wf_id = body["workflow_id"]

        # Duplicate identical request reuses active plan instead of duplicating rows
        plan_res_2 = self.client.post(
            "/api/workflow/plan",
            json={"message": "Generate a PDF report of low attendance students."},
        )
        self.assertEqual(plan_res_2.get_json()["workflow_id"], wf_id)

        # 17. Retrieve status & full plan
        status_res = self.client.get(f"/api/workflow/status/{wf_id}")
        self.assertEqual(status_res.status_code, 200)
        self.assertEqual(status_res.get_json()["status"], "READY_FOR_APPROVAL")

        get_plan_res = self.client.get(f"/api/workflow/plan/{wf_id}")
        self.assertEqual(get_plan_res.status_code, 200)
        self.assertEqual(get_plan_res.get_json()["plan"]["workflow_id"], wf_id)

        # Missing workflow -> 404
        self.assertEqual(self.client.get("/api/workflow/plan/WF-DOES-NOT-EXIST").status_code, 404)

        # Cross-user isolation -> SUPER_ADMIN cannot read ADMIN's private planned workflow
        second_client = self.app.test_client()
        self._login(second_client, "superadmin@intentflow.edu", "superadmin123")
        self.assertEqual(second_client.get(f"/api/workflow/plan/{wf_id}").status_code, 403)
        self.assertEqual(second_client.get(f"/api/workflow/status/{wf_id}").status_code, 403)

        # Verify zero academic database mutations occurred
        with self.app.app_context():
            counts_after = (
                Student.query.count(),
                Subject.query.count(),
                Mark.query.count(),
                Attendance.query.count(),
            )
            self.assertEqual(counts_before, counts_after)
            self.assertEqual(Workflow.query.filter_by(workflow_id=wf_id).count(), 1)


if __name__ == "__main__":
    unittest.main()
