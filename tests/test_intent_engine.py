"""
tests/test_intent_engine.py — Automated test suite for STEP 4 Intent Engine & APIs.
"""

import os
import re
import tempfile
import unittest
from pathlib import Path

from app import create_app
from database.init_db import init_database
from database.seed import seed_database
from models import Student, db
from services.intent_engine import parse_intent
from services.intent_registry import SUPPORTED_INTENTS


class IntentEngineTestCase(unittest.TestCase):
    """Covers all 10 required NLP test scenarios, variations, errors, and API auth."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_step4.db"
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
        match = re.search(r'name="csrf_token"\s+value="([^"]+)"', get_resp.get_data(as_text=True))
        self.assertIsNotNone(match)
        self.client.post(
            "/login",
            data={
                "identifier": "admin@intentflow.edu",
                "password": "admin123",
                "csrf_token": match.group(1),
            },
        )

    def _assert_schema(self, res: dict) -> None:
        required_keys = {
            "success",
            "original_request",
            "intent",
            "confidence",
            "entities",
            "parameters",
            "missing_parameters",
            "needs_clarification",
            "clarification_question",
            "validation_errors",
        }
        self.assertTrue(required_keys.issubset(res.keys()))

    def test_01_registry_has_at_least_15_intents(self) -> None:
        self.assertGreaterEqual(len(SUPPORTED_INTENTS), 15)

    def test_02_required_10_scenarios(self) -> None:
        with self.app.app_context():
            # TEST 1: "Show 5th semester CSE students."
            t1 = parse_intent("Show 5th semester CSE students.")
            self._assert_schema(t1)
            self.assertTrue(t1["success"])
            self.assertIn(t1["intent"], {"SEARCH_STUDENTS", "FILTER_STUDENTS"})
            self.assertEqual(t1["entities"]["semester"], 5)
            self.assertEqual(t1["entities"]["branch"], "CSE")

            # TEST 2: "Show students with attendance below 75%."
            t2 = parse_intent("Show students with attendance below 75%.")
            self._assert_schema(t2)
            self.assertTrue(t2["success"])
            self.assertEqual(t2["intent"], "FILTER_ATTENDANCE")
            self.assertEqual(t2["parameters"]["attendance_threshold"], 75)
            self.assertEqual(t2["parameters"]["comparison_operator"], "<")

            # TEST 3: "Find students who failed more than two subjects."
            t3 = parse_intent("Find students who failed more than two subjects.")
            self._assert_schema(t3)
            self.assertTrue(t3["success"])
            self.assertEqual(t3["intent"], "FIND_FAILED_STUDENTS")
            self.assertEqual(t3["parameters"]["failed_subject_count"], 2)
            self.assertEqual(t3["parameters"]["comparison_operator"], ">")

            # TEST 4: "Generate a PDF attendance report."
            t4 = parse_intent("Generate a PDF attendance report.")
            self._assert_schema(t4)
            self.assertEqual(t4["intent"], "GENERATE_ATTENDANCE_REPORT")
            self.assertEqual(t4["parameters"]["report_format"], "pdf")
            self.assertTrue(t4["needs_clarification"])
            self.assertIsNotNone(t4["clarification_question"])

            # TEST 5: "Show marks of student 1RV23CS001."
            t5 = parse_intent("Show marks of student 1RV23CS001.")
            self._assert_schema(t5)
            self.assertTrue(t5["success"])
            self.assertEqual(t5["intent"], "VIEW_STUDENT_MARKS")
            self.assertEqual(t5["entities"]["usn"], "1RV23CS001")

            # TEST 6: "Open the dashboard."
            t6 = parse_intent("Open the dashboard.")
            self._assert_schema(t6)
            self.assertTrue(t6["success"])
            self.assertIn(t6["intent"], {"NAVIGATE_TO_PAGE", "SHOW_DASHBOARD"})

            # TEST 7: Empty request
            t7 = parse_intent("   ")
            self._assert_schema(t7)
            self.assertFalse(t7["success"])
            self.assertTrue(len(t7["validation_errors"]) > 0)

            # TEST 8: "Show students with attendance below 150%."
            t8 = parse_intent("Show students with attendance below 150%.")
            self._assert_schema(t8)
            self.assertFalse(t8["success"])
            self.assertTrue(len(t8["validation_errors"]) > 0)

            # TEST 9: "Show student marks."
            t9 = parse_intent("Show student marks.")
            self._assert_schema(t9)
            self.assertFalse(t9["success"])
            self.assertEqual(t9["intent"], "VIEW_STUDENT_MARKS")
            self.assertTrue(t9["needs_clarification"])
            self.assertIn("USN", t9["clarification_question"])

            # TEST 10: "Find students whose attendance is under 75 percent."
            t10 = parse_intent("Find students whose attendance is under 75 percent.")
            self._assert_schema(t10)
            self.assertTrue(t10["success"])
            self.assertEqual(t10["intent"], "FILTER_ATTENDANCE")
            self.assertEqual(t10["parameters"]["attendance_threshold"], 75)
            self.assertEqual(t10["parameters"]["comparison_operator"], "<")

    def test_03_natural_language_variations_and_edge_cases(self) -> None:
        with self.app.app_context():
            # Wording variations for attendance
            for phrase in (
                "List students having attendance under 75.",
                "Show 5th semester CSE students with attendance below 75%",
            ):
                res = parse_intent(phrase)
                self.assertTrue(res["success"])
                self.assertEqual(res["intent"], "FILTER_ATTENDANCE")
                self.assertEqual(res["parameters"]["attendance_threshold"], 75)

            # Low attendance default handling
            low = parse_intent("Who has low attendance?")
            self.assertTrue(low["success"])
            self.assertEqual(low["intent"], "FIND_LOW_ATTENDANCE")
            self.assertEqual(low["parameters"]["attendance_threshold"], 75)
            self.assertTrue(len(low["defaults_used"]) > 0)

            # Complete PDF report with threshold
            rep = parse_intent("Generate a PDF report of students with attendance below 75%.")
            self.assertTrue(rep["success"])
            self.assertEqual(rep["intent"], "GENERATE_ATTENDANCE_REPORT")
            self.assertEqual(rep["parameters"]["report_format"], "pdf")
            self.assertEqual(rep["parameters"]["attendance_threshold"], 75)

            # Invalid semester (> 8)
            bad_sem = parse_intent("Show 9th semester CSE students.")
            self.assertFalse(bad_sem["success"])
            self.assertTrue(len(bad_sem["validation_errors"]) > 0)

            # Conflicting conditions
            conflict = parse_intent("Show students with attendance above 80% and below 60%.")
            self.assertFalse(conflict["success"])
            self.assertTrue(len(conflict["validation_errors"]) > 0)

            # Unsupported request
            unknown = parse_intent("What is the weather in Tokyo tomorrow?")
            self.assertFalse(unknown["success"])
            self.assertEqual(unknown["intent"], "UNKNOWN")
            self.assertLess(unknown["confidence"], 0.35)

    def test_04_intent_api_authentication_and_no_db_mutation(self) -> None:
        # Unauthenticated rejected with 401
        unauth = self.client.post("/api/intent/parse", json={"message": "Open dashboard"})
        self.assertEqual(unauth.status_code, 401)
        unauth_list = self.client.get("/api/intent/supported-intents")
        self.assertEqual(unauth_list.status_code, 401)

        self._login()

        # Supported intents catalog
        sup = self.client.get("/api/intent/supported-intents")
        self.assertEqual(sup.status_code, 200)
        self.assertGreaterEqual(sup.get_json()["count"], 16)

        # Empty message rejected with 400
        empty = self.client.post("/api/intent/parse", json={"message": ""})
        self.assertEqual(empty.status_code, 400)
        self.assertFalse(empty.get_json()["success"])

        # Valid parse succeeds and does not mutate database
        with self.app.app_context():
            before_students = Student.query.count()

        ok_resp = self.client.post(
            "/api/intent/parse",
            json={"message": "Show 5th semester CSE students with attendance below 75%"},
        )
        self.assertEqual(ok_resp.status_code, 200)
        body = ok_resp.get_json()
        self.assertTrue(body["success"])
        self.assertEqual(body["intent"], "FILTER_ATTENDANCE")
        self.assertEqual(body["entities"], {"semester": 5, "branch": "CSE"})
        self.assertEqual(
            body["parameters"],
            {"attendance_threshold": 75, "comparison_operator": "<"},
        )

        with self.app.app_context():
            self.assertEqual(Student.query.count(), before_students)


if __name__ == "__main__":
    unittest.main()
