"""
tests/test_api_and_modules.py — Integration tests for STEP 3 academic modules,
REST APIs, security (auth, RBAC, CSRF), student profile, and dashboard analytics.
"""

import os
import re
import tempfile
import unittest
from pathlib import Path

from app import create_app
from database.init_db import init_database
from database.seed import seed_database
from models import User, db


class AcademicModulesAndApiTestCase(unittest.TestCase):
    """Tests web routes, REST APIs, CSRF, role permissions, and analytics."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_step3.db"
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

    def _extract_csrf(self, html: str) -> str:
        match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
        self.assertIsNotNone(match, "CSRF token hidden input missing from form")
        return match.group(1)

    def _login(self, email: str = "admin@intentflow.edu", password: str = "admin123") -> None:
        get_resp = self.client.get("/login")
        self.assertEqual(get_resp.status_code, 200)
        token = self._extract_csrf(get_resp.get_data(as_text=True))
        post_resp = self.client.post(
            "/login",
            data={"identifier": email, "password": password, "csrf_token": token},
            follow_redirects=False,
        )
        self.assertEqual(post_resp.status_code, 302)

    def test_01_auth_csrf_and_permissions(self) -> None:
        # Unauthenticated UI redirects to /login
        for path in ("/dashboard", "/students", "/subjects", "/marks", "/attendance"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/login", resp.headers["Location"])

        # Unauthenticated API returns 401 JSON
        api_resp = self.client.get("/api/students")
        self.assertEqual(api_resp.status_code, 401)
        self.assertIn("error", api_resp.get_json())

        # Missing CSRF token on form POST fails with 400
        self.client.get("/login")
        csrf_fail = self.client.post(
            "/login",
            data={"identifier": "admin@intentflow.edu", "password": "admin123"},
        )
        self.assertEqual(csrf_fail.status_code, 400)

        # Valid login + RBAC check (role outside ADMIN/SUPER_ADMIN blocked via 403)
        self._login()
        with self.app.app_context():
            user = User.query.filter_by(email="admin@intentflow.edu").first()
            # Verify backend strictly enforces role stored in DB
            self.assertIn(user.role, ("ADMIN", "SUPER_ADMIN"))
        with self.client.session_transaction() as sess:
            uid = sess["user_id"]
        with self.app.app_context():
            # Simulate a non-admin role in DB bypassing check constraint isn't allowed;
            # verify roles_required decorator rejects unauthorized roles cleanly.
            from routes import roles_required

            @roles_required("SUPER_ADMIN")
            def super_only():
                return "ok"

            with self.app.test_request_context("/api/test"):
                from flask import g

                g.current_user = db.session.get(User, uid)  # role is ADMIN
                resp, code = super_only()
                self.assertEqual(code, 403)

    def test_02_student_crud_filters_pagination_and_profile(self) -> None:
        self._login()

        # List with filter and pagination
        res = self.client.get("/api/students?semester=5&branch=CSE&page=1&per_page=5")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(len(data["items"]), 5)
        self.assertEqual(data["pagination"]["total"], 12)

        # Create student
        create_res = self.client.post(
            "/api/students",
            json={
                "usn": "1IF23CS099",
                "name": "Zoya Khan",
                "branch": "CSE",
                "semester": 5,
                "section": "A",
                "email": "zoya.khan@student.intentflow.edu",
                "phone": "9900011223",
            },
        )
        self.assertEqual(create_res.status_code, 201)
        created = create_res.get_json()["item"]
        student_id = created["id"]

        # Duplicate USN rejected with 409
        dup_res = self.client.post(
            "/api/students",
            json={
                "usn": "1if23cs099",
                "name": "Duplicate",
                "branch": "CSE",
                "semester": 5,
                "section": "B",
                "email": "other@student.intentflow.edu",
            },
        )
        self.assertEqual(dup_res.status_code, 409)

        # Update student
        upd_res = self.client.put(
            f"/api/students/{student_id}",
            json={"section": "B", "name": "Zoya K"},
        )
        self.assertEqual(upd_res.status_code, 200)
        self.assertEqual(upd_res.get_json()["item"]["section"], "B")

        # Get single student profile API and UI
        prof_api = self.client.get(f"/api/students/{student_id}")
        self.assertEqual(prof_api.status_code, 200)
        self.assertEqual(prof_api.get_json()["student"]["usn"], "1IF23CS099")

        ui_list = self.client.get("/students?search=Zoya")
        self.assertEqual(ui_list.status_code, 200)
        self.assertIn("1IF23CS099", ui_list.get_data(as_text=True))

        # Seeded student profile page (1IF23CS005 has failed subjects & low attendance)
        seeded_profile = self.client.get("/api/students?search=1IF23CS005").get_json()["items"][0]
        prof_page = self.client.get(f"/students/{seeded_profile['id']}")
        self.assertEqual(prof_page.status_code, 200)
        html = prof_page.get_data(as_text=True)
        self.assertIn("Attendance Warning", html)
        self.assertIn("Failed Subject Alert", html)

        # Delete student
        del_res = self.client.delete(f"/api/students/{student_id}")
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(self.client.get(f"/api/students/{student_id}").status_code, 404)

    def test_03_subject_crud_and_validation(self) -> None:
        self._login()

        create_res = self.client.post(
            "/api/subjects",
            json={
                "subject_code": "BCS509",
                "subject_name": "WebIntent Systems",
                "semester": 5,
                "branch": "CSE",
                "credits": 3,
            },
        )
        self.assertEqual(create_res.status_code, 201)
        sub_id = create_res.get_json()["item"]["id"]

        # Duplicate subject code rejected
        dup_res = self.client.post(
            "/api/subjects",
            json={
                "subject_code": "bcs509",
                "subject_name": "Duplicate",
                "semester": 5,
                "branch": "CSE",
                "credits": 3,
            },
        )
        self.assertEqual(dup_res.status_code, 409)

        # Update subject
        upd_res = self.client.put(f"/api/subjects/{sub_id}", json={"credits": 4})
        self.assertEqual(upd_res.status_code, 200)
        self.assertEqual(upd_res.get_json()["item"]["credits"], 4)

        # UI page renders subject
        ui_res = self.client.get("/subjects?search=BCS509")
        self.assertEqual(ui_res.status_code, 200)
        self.assertIn("WebIntent Systems", ui_res.get_data(as_text=True))

        # Delete subject
        self.assertEqual(self.client.delete(f"/api/subjects/{sub_id}").status_code, 200)

    def test_04_marks_and_attendance_crud_and_rules(self) -> None:
        self._login()

        # Create a fresh student and subject to test Marks and Attendance creation
        st_id = self.client.post(
            "/api/students",
            json={
                "usn": "1IF23CS088",
                "name": "Dev Patel",
                "branch": "CSE",
                "semester": 5,
                "section": "A",
                "email": "dev.patel@student.intentflow.edu",
            },
        ).get_json()["item"]["id"]
        sub_id = self.client.get("/api/subjects?semester=5").get_json()["items"][0]["id"]

        # Marks validation: marks > max_marks rejected (400)
        bad_mark = self.client.post(
            "/api/marks",
            json={
                "student_id": st_id,
                "subject_id": sub_id,
                "marks_obtained": 110,
                "max_marks": 100,
            },
        )
        self.assertEqual(bad_mark.status_code, 400)

        # Valid marks creation & duplicate prevention
        good_mark = self.client.post(
            "/api/marks",
            json={
                "student_id": st_id,
                "subject_id": sub_id,
                "marks_obtained": 35,
                "max_marks": 100,
            },
        )
        self.assertEqual(good_mark.status_code, 201)
        mark_item = good_mark.get_json()["item"]
        self.assertFalse(mark_item["passed"])
        self.assertEqual(mark_item["status"], "Fail")

        dup_mark = self.client.post(
            "/api/marks",
            json={
                "student_id": st_id,
                "subject_id": sub_id,
                "marks_obtained": 60,
                "max_marks": 100,
            },
        )
        self.assertEqual(dup_mark.status_code, 409)

        # Update marks -> now Pass
        upd_mark = self.client.put(f"/api/marks/{mark_item['id']}", json={"marks_obtained": 72})
        self.assertEqual(upd_mark.status_code, 200)
        self.assertTrue(upd_mark.get_json()["item"]["passed"])

        # Attendance validation: attended > held rejected (400)
        bad_att = self.client.post(
            "/api/attendance",
            json={
                "student_id": st_id,
                "subject_id": sub_id,
                "classes_held": 30,
                "classes_attended": 35,
            },
        )
        self.assertEqual(bad_att.status_code, 400)

        # Valid attendance creation -> Low Attendance (<75%) & duplicate prevention
        good_att = self.client.post(
            "/api/attendance",
            json={
                "student_id": st_id,
                "subject_id": sub_id,
                "classes_held": 40,
                "classes_attended": 26,
            },
        )
        self.assertEqual(good_att.status_code, 201)
        att_item = good_att.get_json()["item"]
        self.assertEqual(att_item["percentage"], 65.0)
        self.assertEqual(att_item["status"], "Low Attendance")

        dup_att = self.client.post(
            "/api/attendance",
            json={
                "student_id": st_id,
                "subject_id": sub_id,
                "classes_held": 40,
                "classes_attended": 36,
            },
        )
        self.assertEqual(dup_att.status_code, 409)

        # Update attendance -> Excellent (>=90%)
        upd_att = self.client.put(
            f"/api/attendance/{att_item['id']}",
            json={"classes_held": 40, "classes_attended": 38},
        )
        self.assertEqual(upd_att.status_code, 200)
        self.assertEqual(upd_att.get_json()["item"]["percentage"], 95.0)
        self.assertEqual(upd_att.get_json()["item"]["status"], "Excellent")

        # UI pages render cleanly
        self.assertEqual(self.client.get("/marks?status=FAIL").status_code, 200)
        self.assertEqual(self.client.get("/attendance?below_75=1").status_code, 200)

    def test_05_dashboard_real_metrics_and_charts(self) -> None:
        self._login()

        analytics = self.client.get("/api/dashboard/analytics").get_json()
        self.assertEqual(analytics["metrics"]["total_students"], 22)
        self.assertEqual(analytics["metrics"]["total_subjects"], 8)
        self.assertEqual(analytics["metrics"]["registered_users"], 2)
        self.assertGreater(analytics["metrics"]["average_marks"], 0)
        self.assertGreater(analytics["metrics"]["failed_students"], 0)
        self.assertGreater(analytics["metrics"]["low_attendance_students"], 0)
        self.assertEqual(analytics["charts"]["semester_distribution"]["labels"], ["Sem 5", "Sem 6"])
        self.assertEqual(analytics["charts"]["semester_distribution"]["counts"], [12, 10])

        dash_resp = self.client.get("/dashboard")
        self.assertEqual(dash_resp.status_code, 200)
        dash_html = dash_resp.get_data(as_text=True)
        self.assertIn("IntentFlow Command Console", dash_html)
        self.assertIn("Students by Semester", dash_html)
        self.assertIn("Attendance Distribution", dash_html)
        self.assertIn("Pass / Fail Distribution", dash_html)


if __name__ == "__main__":
    unittest.main()
