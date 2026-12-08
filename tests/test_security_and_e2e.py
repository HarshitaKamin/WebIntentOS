"""
tests/test_security_and_e2e.py — STEP 10 Final Integration, Security,
Reliability, and Hackathon Demo End-to-End Test Suite.
"""

import os
import re
import tempfile
import unittest
from pathlib import Path

from app import create_app
from database.init_db import init_database
from database.seed import seed_database
from models import AuditLog, Student, db


class SecurityAndEndToEndTestCase(unittest.TestCase):
    """Verifies E2E Hackathon demo, SQLi safety, headers, cookies, and reliability."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_step10.db"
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

    def _login(self, email: str = "admin@intentflow.edu", password: str = "admin123") -> None:
        get_resp = self.client.get("/login")
        match = re.search(
            r'name="csrf_token"\s+value="([^"]+)"',
            get_resp.get_data(as_text=True),
        )
        self.assertIsNotNone(match)
        resp = self.client.post(
            "/login",
            data={
                "identifier": email,
                "password": password,
                "csrf_token": match.group(1),
            },
        )
        self.assertEqual(resp.status_code, 302)

    def test_01_hackathon_demo_full_e2e_and_no_duplicate_audits(self) -> None:
        self._login()
        demo_goal = "Find 5th semester CSE students whose attendance is below 75%."

        # 1. Plan (and re-plan same prompt -> must NOT duplicate audit or workflow rows)
        plan1 = self.client.post("/api/workflow/plan", json={"message": demo_goal})
        self.assertEqual(plan1.status_code, 200)
        p1 = plan1.get_json()
        self.assertTrue(p1["success"])
        self.assertEqual(p1["intent"], "FILTER_ATTENDANCE")
        self.assertEqual(p1["entities"], {"semester": 5, "branch": "CSE"})
        self.assertEqual(p1["parameters"]["attendance_threshold"], 75)
        self.assertEqual(p1["parameters"]["comparison_operator"], "<")
        wf_id = p1["workflow_id"]

        plan2 = self.client.post("/api/workflow/plan", json={"message": demo_goal})
        self.assertEqual(plan2.get_json()["workflow_id"], wf_id)

        # 2. Approve twice -> must NOT duplicate approval event
        self.assertEqual(
            self.client.post(f"/api/workflow/approve/{wf_id}", json={"confirm": True}).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(f"/api/workflow/approve/{wf_id}", json={"confirm": True}).status_code,
            200,
        )

        # 3. Execute twice -> second call prevented cleanly without duplicate execution
        exe1 = self.client.post(f"/api/workflow/execute/{wf_id}", json={}).get_json()
        self.assertTrue(exe1["success"])
        self.assertEqual(exe1["status"], "COMPLETED")
        self.assertTrue(exe1["final_results"]["verified"])
        self.assertEqual(exe1["final_results"]["ui_component"], "attendance_table")
        self.assertEqual(exe1["final_results"]["total_count"], 5)
        for row in exe1["final_results"]["rows"]:
            self.assertEqual(row["semester"], 5)
            self.assertEqual(row["branch"], "CSE")
            self.assertLess(row["attendance_percentage"], 75.0)

        exe2 = self.client.post(f"/api/workflow/execute/{wf_id}", json={}).get_json()
        self.assertTrue(exe2["duplicate_prevented"])

        # 4. Exactly 1 AuditLog record with complete timeline
        audits = self.client.get(f"/api/audit/workflow/{wf_id}").get_json()
        self.assertEqual(audits["count"], 1)
        audit_item = audits["items"][0]
        self.assertEqual(audit_item["status"], "SUCCESS")
        self.assertEqual(audit_item["result_count"], 5)
        stages = [e["stage"] for e in audit_item["timeline_events"]]
        self.assertIn("GOAL_SUBMITTED", stages)
        self.assertIn("APPROVAL", stages)
        self.assertIn("VERIFICATION", stages)
        self.assertIn("UI_UPDATE", stages)
        self.assertIn("AUDIT_COMPLETION", stages)

    def test_02_security_headers_cookies_sqli_and_csv_formula_neutralization(self) -> None:
        # Security headers on unauthenticated login response
        login_resp = self.client.get("/login")
        self.assertEqual(login_resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(login_resp.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertEqual(login_resp.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")
        self.assertTrue(self.app.config["SESSION_COOKIE_HTTPONLY"])
        self.assertEqual(self.app.config["SESSION_COOKIE_SAMESITE"], "Lax")

        # Unauthorized access checks across all protected API groups
        for ep in (
            "/api/students",
            "/api/subjects",
            "/api/marks",
            "/api/attendance",
            "/api/intent/supported-intents",
            "/api/workflow/supported-actions",
            "/api/workflow/executions",
            "/api/audit",
            "/api/audit/stats",
            "/api/audit/export",
        ):
            self.assertEqual(self.client.get(ep).status_code, 401, f"Expected 401 for {ep}")

        self._login()

        # SQL injection payloads in student search & natural language engine
        sqli_payloads = [
            "'; DROP TABLE students; --",
            "1IF23CS001' OR '1'='1",
            "Show student ' OR 1=1 --",
        ]
        for payload in sqli_payloads:
            api_search = self.client.get(f"/api/students?search={payload}")
            self.assertEqual(api_search.status_code, 200)
            self.assertEqual(api_search.get_json()["items"], [])
            self.client.post("/api/workflow/plan", json={"message": payload})

        with self.app.app_context():
            self.assertEqual(Student.query.count(), 22)

        # CSV formula injection neutralization in audit export
        self.client.post("/api/workflow/plan", json={"message": "=CMD('calc')"})
        csv_resp = self.client.get("/api/audit/export")
        self.assertEqual(csv_resp.status_code, 200)
        csv_text = csv_resp.get_data(as_text=True)
        self.assertIn("'=CMD('calc')", csv_text)
        self.assertNotIn("password_hash", csv_text)
        self.assertNotIn("admin123", csv_text)

        # JSON 404 handler on unknown API endpoint (no HTML traceback)
        not_found = self.client.get("/api/nonexistent-endpoint")
        self.assertEqual(not_found.status_code, 404)
        self.assertEqual(not_found.get_json()["error"], "Resource not found.")


if __name__ == "__main__":
    unittest.main()
