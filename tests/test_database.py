"""
tests/test_database.py — Comprehensive tests for IntentFlow STEP 2 database layer.
"""

import os
import tempfile
import unittest
from pathlib import Path

from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app import create_app
from database.init_db import init_database
from database.seed import seed_database
from models import Attendance, AuditLog, Mark, Student, Subject, User, db
from services.database_service import (
    create_audit_log,
    get_attendance_for_student,
    get_failed_subjects_for_student,
    get_marks_for_student,
    get_student_by_usn,
    get_students_by_branch,
    get_students_by_semester,
    get_students_with_attendance_below,
)


class DatabaseLayerTestCase(unittest.TestCase):
    """Covers schema creation, constraints, relationships, seeding, and helpers."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_intentflow.db"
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
            },
        )
        init_database(self.app)
        self.ctx = self.app.app_context()
        self.ctx.push()

    def tearDown(self) -> None:
        db.session.remove()
        db.engine.dispose()
        self.ctx.pop()
        if self.prev_db_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = self.prev_db_url
        self.temp_dir.cleanup()

    def test_01_connection_and_table_creation(self) -> None:
        result = db.session.execute(text("SELECT 1")).scalar()
        self.assertEqual(result, 1)

        inspector = inspect(db.engine)
        tables = set(inspector.get_table_names())
        self.assertEqual(
            tables,
            {
                "users",
                "students",
                "subjects",
                "marks",
                "attendance",
                "audit_logs",
                "workflows",
                "workflow_executions",
                "workflow_execution_steps",
            },
        )

    def test_02_user_creation_and_password_hashing(self) -> None:
        admin = User(name="Test Admin", email="testadmin@intentflow.edu", role="ADMIN")
        admin.set_password("StrongPass!123")
        db.session.add(admin)
        db.session.commit()

        fetched = User.query.filter_by(email="testadmin@intentflow.edu").first()
        self.assertIsNotNone(fetched)
        self.assertNotEqual(fetched.password_hash, "StrongPass!123")
        self.assertTrue(fetched.check_password("StrongPass!123"))
        self.assertFalse(fetched.check_password("wrong-password"))
        self.assertEqual(fetched.role, "ADMIN")

    def test_03_student_subject_marks_attendance_and_relationships(self) -> None:
        user = User(name="Auditor", email="auditor@intentflow.edu", role="SUPER_ADMIN")
        user.set_password("secret123")
        student = Student(
            usn="1IF23CS099",
            name="Test Student",
            branch="CSE",
            semester=5,
            section="A",
            email="student99@intentflow.edu",
        )
        subject = Subject(
            subject_code="BCS599",
            subject_name="Distributed Systems",
            semester=5,
            branch="CSE",
            credits=4,
        )
        db.session.add_all([user, student, subject])
        db.session.commit()

        mark = Mark(student_id=student.id, subject_id=subject.id, marks_obtained=35, max_marks=100)
        att = Attendance(student_id=student.id, subject_id=subject.id, classes_held=40, classes_attended=28)
        db.session.add_all([mark, att])
        db.session.commit()

        # Attendance percentage auto-calculation
        self.assertEqual(att.percentage, 70.0)

        # Zero classes handled safely
        zero_subject = Subject(
            subject_code="BCS598",
            subject_name="Elective Lab",
            semester=5,
            branch="CSE",
            credits=2,
        )
        db.session.add(zero_subject)
        db.session.commit()
        zero_att = Attendance(student_id=student.id, subject_id=zero_subject.id, classes_held=0, classes_attended=0)
        db.session.add(zero_att)
        db.session.commit()
        self.assertEqual(zero_att.percentage, 0.0)

        # Foreign-key relationships
        self.assertEqual(len(student.marks), 1)
        self.assertEqual(len(student.attendance_records), 2)
        self.assertEqual(subject.marks[0].student.usn, "1IF23CS099")
        self.assertEqual(subject.attendance_records[0].student.name, "Test Student")

        # Audit log relationship & JSON storage
        log = create_audit_log(
            user_id=user.id,
            original_request="Show 5th semester CSE students with attendance below 75%.",
            detected_intent="FILTER_STUDENTS_ATTENDANCE",
            generated_workflow={"steps": ["query_students", "filter_attendance"]},
            executed_actions=[{"action": "select_students", "count": 1}],
            status="SUCCESS",
        )
        self.assertEqual(log.user.email, "auditor@intentflow.edu")
        self.assertEqual(len(user.audit_logs), 1)

    def test_04_duplicate_and_domain_validations(self) -> None:
        s1 = Student(
            usn="1IF23CS050",
            name="Alice",
            branch="CSE",
            semester=5,
            section="A",
            email="alice@intentflow.edu",
        )
        sub = Subject(
            subject_code="BCS550",
            subject_name="Networks",
            semester=5,
            branch="CSE",
            credits=4,
        )
        db.session.add_all([s1, sub])
        db.session.commit()

        # Duplicate USN prevention
        s_dup = Student(
            usn="1IF23CS050",
            name="Bob",
            branch="CSE",
            semester=5,
            section="B",
            email="bob@intentflow.edu",
        )
        db.session.add(s_dup)
        with self.assertRaises(IntegrityError):
            db.session.commit()
        db.session.rollback()

        # Duplicate marks prevention
        db.session.add(Mark(student_id=s1.id, subject_id=sub.id, marks_obtained=75, max_marks=100))
        db.session.commit()
        db.session.add(Mark(student_id=s1.id, subject_id=sub.id, marks_obtained=80, max_marks=100))
        with self.assertRaises(IntegrityError):
            db.session.commit()
        db.session.rollback()

        # Duplicate attendance prevention
        db.session.add(Attendance(student_id=s1.id, subject_id=sub.id, classes_held=20, classes_attended=18))
        db.session.commit()
        db.session.add(Attendance(student_id=s1.id, subject_id=sub.id, classes_held=20, classes_attended=15))
        with self.assertRaises(IntegrityError):
            db.session.commit()
        db.session.rollback()

        # Invalid marks & attendance bounds
        with self.assertRaises(ValueError):
            bad_mark = Mark(student_id=s1.id, subject_id=sub.id, marks_obtained=105, max_marks=100)
            bad_mark.validate_scores()
        with self.assertRaises(ValueError):
            Attendance(student_id=s1.id, subject_id=sub.id, classes_held=10, classes_attended=12)

    def test_05_seed_idempotency_and_utility_queries(self) -> None:
        first_run = seed_database(self.app)
        self.assertEqual(first_run["users"]["total"], 2)
        self.assertEqual(first_run["subjects"]["total"], 8)
        self.assertEqual(first_run["students"]["total"], 22)
        self.assertEqual(first_run["marks"]["total"], 88)
        self.assertEqual(first_run["attendance"]["total"], 88)

        # Second run must insert 0 new rows
        second_run = seed_database(self.app)
        self.assertEqual(second_run["users"]["inserted"], 0)
        self.assertEqual(second_run["subjects"]["inserted"], 0)
        self.assertEqual(second_run["students"]["inserted"], 0)
        self.assertEqual(second_run["marks"]["inserted"], 0)
        self.assertEqual(second_run["attendance"]["inserted"], 0)

        # Utility helpers
        student = get_student_by_usn("1IF23CS005")
        self.assertIsNotNone(student)
        self.assertEqual(len(get_students_by_semester(5)), 12)
        self.assertEqual(len(get_students_by_branch("CSE")), 22)
        self.assertEqual(len(get_marks_for_student(student.id)), 4)
        self.assertEqual(len(get_attendance_for_student(student.id)), 4)
        self.assertGreater(len(get_failed_subjects_for_student(student.id)), 2)

        low_att = get_students_with_attendance_below(75.0, branch="CSE", semester=5)
        self.assertGreaterEqual(len(low_att), 5)
        for entry in low_att:
            self.assertLess(entry["average_attendance"], 75.0)
            self.assertEqual(entry["semester"], 5)
            self.assertEqual(entry["branch"], "CSE")


if __name__ == "__main__":
    unittest.main()
