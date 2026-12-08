"""
tests/test_dynamic_ui_and_step8.py — Integration tests for STEP 8 Dynamic UI
payloads, intent-based component routing, report export, and dashboard integration.
"""

import os
import re
import tempfile
import unittest
from pathlib import Path

from app import create_app
from database.init_db import init_database
from database.seed import seed_database
from models import db


class DynamicUIStep8TestCase(unittest.TestCase):
    """Covers all 6 required STEP 8 scenarios, exports, and UI shell rendering."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_step8.db"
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

    def _login(self) -> None:
        get_resp = self.client.get("/login")
        match = re.search(
            r'name="csrf_token"\s+value="([^"]+)"',
            get_resp.get_data(as_text=True),
        )
        self.assertIsNotNone(match)
        self.client.post(
            "/login",
            data={
                "identifier": "admin@intentflow.edu",
                "password": "admin123",
                "csrf_token": match.group(1),
            },
        )

    def _run_e2e(self, message: str) -> dict:
        plan_res = self.client.post("/api/workflow/plan", json={"message": message})
        self.assertEqual(plan_res.status_code, 200)
        wf_id = plan_res.get_json()["workflow_id"]
        app_res = self.client.post(f"/api/workflow/approve/{wf_id}", json={"confirm": True})
        self.assertEqual(app_res.status_code, 200)
        exe_res = self.client.post(f"/api/workflow/execute/{wf_id}", json={})
        return exe_res.get_json(), exe_res.status_code

    def test_01_attendance_results_component(self) -> None:
        self._login()
        # TEST 1: Find 5th semester CSE students whose attendance is below 75%.
        data, code = self._run_e2e(
            "Find 5th semester CSE students whose attendance is below 75%."
        )
        self.assertEqual(code, 200)
        self.assertTrue(data["success"])
        fr = data["final_results"]
        self.assertTrue(fr["verified"])
        self.assertEqual(fr["ui_component"], "attendance_table")
        self.assertGreater(fr["total_count"], 0)
        for row in fr["rows"]:
            self.assertEqual(row["semester"], 5)
            self.assertEqual(row["branch"], "CSE")
            self.assertLess(row["attendance_percentage"], 75.0)
            self.assertIn("total_classes", row)
            self.assertIn("attended_classes", row)
            self.assertEqual(row["status"], "Low Attendance")

    def test_02_marks_results_component(self) -> None:
        self._login()
        # TEST 2: Find students whose marks are below 40%.
        data, code = self._run_e2e("Find students whose marks are below 40%.")
        self.assertEqual(code, 200)
        self.assertTrue(data["success"])
        fr = data["final_results"]
        self.assertTrue(fr["verified"])
        self.assertEqual(fr["ui_component"], "marks_table")
        self.assertGreater(fr["total_count"], 0)
        for row in fr["rows"]:
            self.assertLess(row["percentage"], 40.0)
            self.assertIn("marks_obtained", row)
            self.assertIn("max_marks", row)
            self.assertEqual(row["status"], "Fail")

    def test_03_student_results_component(self) -> None:
        self._login()
        # TEST 3: Show all students in the 5th semester.
        data, code = self._run_e2e("Show all students in the 5th semester.")
        self.assertEqual(code, 200)
        self.assertTrue(data["success"])
        fr = data["final_results"]
        self.assertTrue(fr["verified"])
        self.assertEqual(fr["ui_component"], "student_table")
        self.assertEqual(fr["total_count"], 12)
        for row in fr["rows"]:
            self.assertEqual(row["semester"], 5)
            self.assertIn("attendance_percentage", row)
            self.assertIn("academic_status", row)

    def test_04_specific_student_lookup_profile(self) -> None:
        self._login()
        # TEST 4: Search for a specific student.
        data, code = self._run_e2e("Show profile of student 1IF23CS001.")
        self.assertEqual(code, 200)
        fr = data["final_results"]
        self.assertTrue(fr["verified"])
        self.assertEqual(fr["ui_component"], "student_profile")
        self.assertEqual(fr["record"]["student"]["usn"], "1IF23CS001")
        self.assertGreater(len(fr["record"]["marks"]), 0)
        self.assertGreater(len(fr["record"]["attendance"]), 0)

    def test_05_empty_database_results_handled(self) -> None:
        self._login()
        # TEST 5: Query returning 0 verified results
        data, code = self._run_e2e("Find students with attendance below 5%.")
        self.assertEqual(code, 200)
        self.assertTrue(data["success"])
        fr = data["final_results"]
        self.assertTrue(fr["verified"])
        self.assertEqual(fr["total_count"], 0)
        self.assertEqual(fr["rows"], [])

    def test_06_backend_error_handling_report_exports_and_dashboard_ui(self) -> None:
        self._login()

        # TEST 6: Backend error / unapproved workflow blocked
        plan_res = self.client.post(
            "/api/workflow/plan",
            json={"message": "Find students with attendance below 75%."},
        ).get_json()
        bad_exec = self.client.post(f"/api/workflow/execute/{plan_res['workflow_id']}", json={})
        self.assertEqual(bad_exec.status_code, 403)
        self.assertFalse(bad_exec.get_json()["success"])

        # Report generation + real CSV & PDF download endpoints
        rep_data, rep_code = self._run_e2e(
            "Generate a PDF report of students with attendance below 75%."
        )
        self.assertEqual(rep_code, 200)
        self.assertEqual(rep_data["final_results"]["ui_component"], "report_preview")
        exec_id = rep_data["execution_id"]

        csv_resp = self.client.get(f"/api/workflow/execution/{exec_id}/export?format=csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp.content_type)
        self.assertIn("1IF23CS", csv_resp.get_data(as_text=True))

        pdf_resp = self.client.get(f"/api/workflow/execution/{exec_id}/export?format=pdf")
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertIn("application/pdf", pdf_resp.content_type)
        self.assertTrue(pdf_resp.get_data().startswith(b"%PDF"))

        # Dashboard renders STEP 8 dynamic UI elements
        dash_html = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn("intent_console.js", dash_html)
        self.assertIn('id="consoleStateBadge"', dash_html)
        self.assertIn('id="resetWorkflowBtn"', dash_html)
        self.assertIn('data-live-stage="ui_update"', dash_html)


if __name__ == "__main__":
    unittest.main()
