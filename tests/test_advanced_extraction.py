"""
tests/test_advanced_extraction.py — Automated tests for STEP 5 Advanced Entity
& Parameter Extraction Engine (12 required scenarios + logical/context tests).
"""

import os
import re
import tempfile
import unittest
from pathlib import Path

from app import create_app
from database.init_db import init_database
from database.seed import seed_database
from models import Student, Subject, db
from services.intent_engine import parse_intent


class AdvancedExtractionTestCase(unittest.TestCase):
    """Covers DB entity resolution, multi-conditions, operators, dates, and context."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_step5.db"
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

    def test_01_through_09_core_extraction_scenarios(self) -> None:
        with self.app.app_context():
            # TEST 1: "Find CSE students in semester 5."
            t1 = parse_intent("Find CSE students in semester 5.")
            self.assertTrue(t1["success"])
            self.assertEqual(t1["entities"]["branch"], "CSE")
            self.assertEqual(t1["entities"]["semester"], 5)

            # TEST 2: "Show students with attendance under 75 percent."
            t2 = parse_intent("Show students with attendance under 75 percent.")
            self.assertTrue(t2["success"])
            self.assertEqual(t2["parameters"]["attendance_threshold"], 75)
            self.assertEqual(t2["parameters"]["comparison_operator"], "<")
            self.assertEqual(t2["conditions"][0]["raw_expression"], "under 75 percent")

            # TEST 3: "Find students with marks below 40 and attendance below 75%."
            t3 = parse_intent("Find students with marks below 40 and attendance below 75%.")
            self.assertTrue(t3["success"])
            self.assertEqual(t3["logical_operator"], "AND")
            self.assertEqual(t3["parameters"]["marks_threshold"], 40)
            self.assertEqual(t3["parameters"]["attendance_threshold"], 75)
            fields = {c["field"]: c for c in t3["conditions"]}
            self.assertEqual(fields["marks_obtained"]["operator"], "<")
            self.assertEqual(fields["marks_obtained"]["value"], 40)
            self.assertEqual(fields["attendance_percentage"]["operator"], "<")
            self.assertEqual(fields["attendance_percentage"]["value"], 75)

            # TEST 4: "Show students with attendance between 60 and 80."
            t4 = parse_intent("Show students with attendance between 60 and 80.")
            self.assertTrue(t4["success"])
            self.assertEqual(t4["parameters"]["comparison_operator"], "BETWEEN")
            self.assertEqual(t4["parameters"]["attendance_min"], 60)
            self.assertEqual(t4["parameters"]["attendance_max"], 80)
            self.assertEqual(t4["conditions"][0]["operator"], "BETWEEN")

            # TEST 5: "Show Rahul's marks." (1 match in seeded DB: Rahul Mishra 1IF22CS005)
            t5 = parse_intent("Show Rahul's marks.")
            self.assertTrue(t5["success"])
            self.assertEqual(t5["intent"], "VIEW_STUDENT_MARKS")
            self.assertEqual(t5["entities"]["student_name"], "Rahul")
            self.assertEqual(len(t5["resolved_entities"]["students"]), 1)
            self.assertEqual(t5["resolved_entities"]["students"][0]["usn"], "1IF22CS005")

            # TEST 6: "Find students who failed more than two subjects."
            t6 = parse_intent("Find students who failed more than two subjects.")
            self.assertTrue(t6["success"])
            self.assertEqual(t6["intent"], "FIND_FAILED_STUDENTS")
            self.assertEqual(t6["parameters"]["failed_subject_count"], 2)
            self.assertEqual(t6["parameters"]["comparison_operator"], ">")

            # TEST 7: "Generate last month's PDF attendance report."
            t7 = parse_intent("Generate last month's PDF attendance report.")
            self.assertTrue(t7["success"])
            self.assertEqual(t7["intent"], "GENERATE_ATTENDANCE_REPORT")
            self.assertEqual(t7["parameters"]["report_format"], "pdf")
            self.assertEqual(t7["parameters"]["date_range"], "last_month")

            # TEST 8: "Show Computer Networks attendance." (resolves BCS502 in DB)
            t8 = parse_intent("Show Computer Networks attendance.")
            self.assertTrue(t8["success"])
            self.assertEqual(len(t8["resolved_entities"]["subjects"]), 1)
            self.assertEqual(t8["resolved_entities"]["subjects"][0]["subject_code"], "BCS502")
            self.assertEqual(t8["entities"]["subject_code"], "BCS502")

            # TEST 9: "Find students with attendance above 100%." -> Validation error
            t9 = parse_intent("Find students with attendance above 100%.")
            self.assertFalse(t9["success"])
            self.assertTrue(len(t9["validation_errors"]) > 0)

    def test_10_context_aware_extraction_and_user_isolation(self) -> None:
        self._login(self.client, "admin@intentflow.edu", "admin123")

        # Without prior context, "Show those students with low attendance." requests clarification
        no_ctx = self.client.post(
            "/api/intent/parse",
            json={"message": "Show those students with low attendance."},
        ).get_json()
        self.assertFalse(no_ctx["success"])
        self.assertTrue(no_ctx["needs_clarification"])

        # Turn 1: establish context ("5th semester CSE students")
        turn1 = self.client.post(
            "/api/intent/parse",
            json={"message": "Show 5th semester CSE students."},
        ).get_json()
        self.assertTrue(turn1["success"])

        # Turn 2: follow-up using "those"
        turn2 = self.client.post(
            "/api/intent/parse",
            json={"message": "Now filter those with attendance below 75%."},
        ).get_json()
        self.assertTrue(turn2["success"])
        self.assertTrue(turn2["context_used"])
        self.assertEqual(turn2["entities"]["semester"], 5)
        self.assertEqual(turn2["entities"]["branch"], "CSE")
        self.assertEqual(turn2["parameters"]["attendance_threshold"], 75)

        # User isolation check: a second authenticated user must NOT inherit user 1's context
        second_client = self.app.test_client()
        self._login(second_client, "superadmin@intentflow.edu", "superadmin123")
        isolated = second_client.post(
            "/api/intent/parse",
            json={"message": "Show those students with low attendance."},
        ).get_json()
        self.assertFalse(isolated["success"])
        self.assertTrue(isolated["needs_clarification"])

        # Reset context endpoint clears user 1's context
        reset_resp = self.client.post("/api/intent/context/reset", json={})
        self.assertEqual(reset_resp.status_code, 200)
        after_reset = self.client.post(
            "/api/intent/parse",
            json={"message": "Show those students with low attendance."},
        ).get_json()
        self.assertFalse(after_reset["success"])
        self.assertTrue(after_reset["needs_clarification"])

    def test_11_and_12_disambiguation_for_duplicate_student_and_subject_names(self) -> None:
        with self.app.app_context():
            # TEST 11: Add a second Rahul -> disambiguation requested
            db.session.add(
                Student(
                    usn="1IF23CS091",
                    name="Rahul Verma",
                    branch="CSE",
                    semester=5,
                    section="B",
                    email="rahul.verma@student.intentflow.edu",
                )
            )
            # TEST 12: Add a second subject containing "Computer Networks" -> disambiguation requested
            db.session.add(
                Subject(
                    subject_code="BCS609",
                    subject_name="Advanced Computer Networks",
                    semester=6,
                    branch="CSE",
                    credits=3,
                )
            )
            db.session.commit()

            dup_student = parse_intent("Show Rahul's marks.")
            self.assertFalse(dup_student["success"])
            self.assertTrue(dup_student["needs_clarification"])
            self.assertEqual(len(dup_student["resolved_entities"]["students"]), 2)
            self.assertTrue(len(dup_student["ambiguities"]) > 0)

            dup_subject = parse_intent("Show subject 'Computer Networks' attendance.")
            self.assertFalse(dup_subject["success"])
            self.assertTrue(dup_subject["needs_clarification"])
            self.assertEqual(len(dup_subject["resolved_entities"]["subjects"]), 2)
            self.assertTrue(len(dup_subject["ambiguities"]) > 0)

    def test_13_logical_operators_or_not_between_and_subject_fail(self) -> None:
        with self.app.app_context():
            # OR condition
            or_res = parse_intent("Find students with marks below 40 or attendance below 75%.")
            self.assertTrue(or_res["success"])
            self.assertEqual(or_res["logical_operator"], "OR")

            # NOT condition (single negated condition -> logical_operator == "NOT")
            not_single = parse_intent("Show students not in section A.")
            self.assertTrue(not_single["success"])
            self.assertEqual(not_single["logical_operator"], "NOT")
            self.assertTrue(not_single["conditions"][0].get("negated"))

            # Combined AND + negated condition
            not_res = parse_intent("Show 5th semester CSE students not in section A.")
            self.assertTrue(not_res["success"])
            self.assertEqual(not_res["logical_operator"], "AND")
            sec_conds = [c for c in not_res["conditions"] if c["field"] == "section"]
            self.assertTrue(sec_conds and sec_conds[0].get("negated"))

            # Subject fail extraction: "Find students who failed Mathematics."
            math_fail = parse_intent("Find students who failed Mathematics.")
            self.assertTrue(math_fail["success"])
            self.assertEqual(math_fail["intent"], "FIND_FAILED_STUDENTS")
            self.assertEqual(math_fail["entities"]["subject_name"], "Mathematics")
            self.assertEqual(math_fail["entities"]["result_status"], "FAIL")

            # Custom date range & exact limit
            custom_date = parse_intent(
                "Generate a CSV attendance report from 2026-01-01 to 2026-01-31 for students with attendance below 75%."
            )
            self.assertTrue(custom_date["success"])
            self.assertEqual(custom_date["parameters"]["report_format"], "csv")
            self.assertEqual(custom_date["parameters"]["date_range"], "custom")
            self.assertEqual(custom_date["parameters"]["date_from"], "2026-01-01")
            self.assertEqual(custom_date["parameters"]["date_to"], "2026-01-31")


if __name__ == "__main__":
    unittest.main()
