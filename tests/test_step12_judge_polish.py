"""
tests/test_step12_judge_polish.py — Automated QA & Judge Readiness Tests (STEP 12):
- Professional Landing Page & Branding
- Authenticated Judge Demo Mode (no auth/RBAC bypass)
- Upgraded Dashboard Workflow & Audit Analytics + RBAC Scoping
- All 6 Predefined Judge Demo Scenarios against SQLite
- All Navigation Routes & Static Assets Health Checks
"""

import html
import os
import re
import tempfile
import unittest
from pathlib import Path

from app import create_app
from database.init_db import init_database
from database.seed import seed_database
from models import db
from routes.main_routes import JUDGE_DEMO_SCENARIOS


class Step12JudgePolishTestCase(unittest.TestCase):
    """Covers STEP 12 landing page, Judge Demo Mode, analytics, branding, and QA checks."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_step12.db"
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

    def test_01_landing_page_branding_and_unauth_demo_protection(self) -> None:
        # Unauthenticated "/" renders professional Landing Page with Get Started -> /login
        landing = self.client.get("/")
        self.assertEqual(landing.status_code, 200)
        html = landing.get_data(as_text=True)
        self.assertIn("IntentFlow", html)
        self.assertIn("Intent-Based Web Navigation", html)
        self.assertIn("Get Started", html)
        self.assertIn("/login", html)
        self.assertIn("9-Stage Workflow Execution Lifecycle", html)

        # Unauthenticated "/demo" is strictly redirected to /login (no auth bypass)
        demo_unauth = self.client.get("/demo", follow_redirects=False)
        self.assertEqual(demo_unauth.status_code, 302)
        self.assertIn("/login", demo_unauth.headers["Location"])

    def test_02_judge_demo_mode_all_scenarios_and_dashboard_analytics(self) -> None:
        self._login(self.client, "admin@intentflow.edu", "admin123")

        # Authenticated "/" redirects to dashboard; "/overview" stays 200
        self.assertEqual(self.client.get("/", follow_redirects=False).status_code, 302)
        self.assertEqual(self.client.get("/overview").status_code, 200)

        # Judge Demo Mode renders all 6 predefined scenarios + ADMIN permission badges
        demo_res = self.client.get("/demo")
        self.assertEqual(demo_res.status_code, 200)
        demo_html = html.unescape(demo_res.get_data(as_text=True))
        self.assertIn("Judge Demo Mode", demo_html)
        self.assertIn("students.read", demo_html)
        self.assertNotIn("students.delete", demo_html)
        self.assertEqual(len(JUDGE_DEMO_SCENARIOS), 6)
        for sc in JUDGE_DEMO_SCENARIOS:
            self.assertIn(sc["title"], demo_html)
            self.assertIn(sc["prompt"], demo_html)

            # Execute every predefined scenario cleanly via authenticated APIs
            p = self.client.post("/api/workflow/plan", json={"message": sc["prompt"]}).get_json()
            self.assertTrue(p["success"], msg=f"Plan failed: {sc['id']}")
            self.assertEqual(p["intent"], sc["expected_intent"])

            a = self.client.post(f"/api/workflow/approve/{p['workflow_id']}", json={"confirm": True})
            self.assertEqual(a.status_code, 200)

            e = self.client.post(f"/api/workflow/execute/{p['workflow_id']}", json={})
            self.assertEqual(e.status_code, 200)
            self.assertTrue(e.get_json()["success"])

        # Dashboard analytics reflects all 6 executed workflows for ADMIN
        analytics = self.client.get("/api/dashboard/analytics").get_json()
        self.assertEqual(analytics["metrics"]["total_workflows"], 6)
        self.assertEqual(analytics["metrics"]["total_executions"], 6)
        self.assertEqual(analytics["metrics"]["completed_executions"], 6)
        self.assertEqual(analytics["metrics"]["success_rate"], 100.0)
        self.assertEqual(len(analytics["recent_activities"]), 6)
        self.assertTrue(len(analytics["charts"]["intent_usage"]["labels"]) >= 5)

        # SUPER_ADMIN sees full dashboard + students.delete permission in Judge Demo Mode
        super_client = self.app.test_client()
        self._login(super_client, "superadmin@intentflow.edu", "superadmin123")
        super_demo_html = super_client.get("/demo").get_data(as_text=True)
        self.assertIn("students.delete", super_demo_html)

        # Verify all core navigation routes & static JS/CSS assets return 200
        for route in (
            "/dashboard",
            "/demo",
            "/overview",
            "/students",
            "/subjects",
            "/marks",
            "/attendance",
            "/audit",
            "/static/css/style.css",
            "/static/js/app.js",
            "/static/js/intent_console.js",
            "/static/js/demo_mode.js",
        ):
            with self.client.get(route) as r:
                self.assertEqual(r.status_code, 200, msg=f"Route failed: {route}")


if __name__ == "__main__":
    unittest.main()
