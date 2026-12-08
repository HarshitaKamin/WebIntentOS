"""
database/seed.py — Idempotent demonstration data seeder for IntentFlow.

Seeds:
- 2 Admin accounts (1 ADMIN, 1 SUPER_ADMIN)
- 8 CSE subjects across 5th and 6th semesters
- 22 CSE students across 5th and 6th semesters and sections A/B
- Marks across each student's semester subjects (all pass, 1 fail, >2 fails)
- Attendance across each student's semester subjects (>90%, 75-90%, <75%)

Usage:
    python -m database.seed
    python database/seed.py
"""

import sys
from pathlib import Path

# Allow running directly as `python database/seed.py` from project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from flask import current_app  # noqa: E402
from database.init_db import init_database  # noqa: E402
from models import Attendance, Mark, Student, Subject, User, db  # noqa: E402


SUBJECT_FIXTURES = [
    # 5th Semester CSE
    {
        "subject_code": "BCS501",
        "subject_name": "Software Engineering & Project Management",
        "semester": 5,
        "branch": "CSE",
        "credits": 4,
    },
    {
        "subject_code": "BCS502",
        "subject_name": "Computer Networks",
        "semester": 5,
        "branch": "CSE",
        "credits": 4,
    },
    {
        "subject_code": "BCS503",
        "subject_name": "Theory of Computation",
        "semester": 5,
        "branch": "CSE",
        "credits": 4,
    },
    {
        "subject_code": "BCS504",
        "subject_name": "Web Technology & Intent Systems",
        "semester": 5,
        "branch": "CSE",
        "credits": 3,
    },
    # 6th Semester CSE
    {
        "subject_code": "BCS601",
        "subject_name": "Cloud Computing & Distributed Systems",
        "semester": 6,
        "branch": "CSE",
        "credits": 4,
    },
    {
        "subject_code": "BCS602",
        "subject_name": "Machine Learning",
        "semester": 6,
        "branch": "CSE",
        "credits": 4,
    },
    {
        "subject_code": "BCS603",
        "subject_name": "Compiler Design",
        "semester": 6,
        "branch": "CSE",
        "credits": 4,
    },
    {
        "subject_code": "BCS604",
        "subject_name": "Information & Network Security",
        "semester": 6,
        "branch": "CSE",
        "credits": 3,
    },
]

# 22 realistic fictional CSE students across Semesters 5 & 6 and Sections A & B
STUDENT_FIXTURES = [
    # 5th Semester CSE (12 students)
    ("1IF23CS001", "Aarav Sharma", "CSE", 5, "A", "aarav.sharma@student.intentflow.edu", "9845011001"),
    ("1IF23CS002", "Ananya Rao", "CSE", 5, "A", "ananya.rao@student.intentflow.edu", "9845011002"),
    ("1IF23CS003", "Rohan Kulkarni", "CSE", 5, "A", "rohan.kulkarni@student.intentflow.edu", "9845011003"),
    ("1IF23CS004", "Diya Nair", "CSE", 5, "A", "diya.nair@student.intentflow.edu", "9845011004"),
    ("1IF23CS005", "Karthik Hegde", "CSE", 5, "A", "karthik.hegde@student.intentflow.edu", None),
    ("1IF23CS006", "Sneha Iyer", "CSE", 5, "A", "sneha.iyer@student.intentflow.edu", "9845011006"),
    ("1IF23CS007", "Vikram Joshi", "CSE", 5, "B", "vikram.joshi@student.intentflow.edu", "9845011007"),
    ("1IF23CS008", "Meera Deshmukh", "CSE", 5, "B", "meera.deshmukh@student.intentflow.edu", "9845011008"),
    ("1IF23CS009", "Siddharth Verma", "CSE", 5, "B", "siddharth.verma@student.intentflow.edu", None),
    ("1IF23CS010", "Priya Menon", "CSE", 5, "B", "priya.menon@student.intentflow.edu", "9845011010"),
    ("1IF23CS011", "Aditya Patil", "CSE", 5, "B", "aditya.patil@student.intentflow.edu", "9845011011"),
    ("1IF23CS012", "Neha Bansal", "CSE", 5, "B", "neha.bansal@student.intentflow.edu", "9845011012"),
    # 6th Semester CSE (10 students)
    ("1IF22CS001", "Arjun Reddy", "CSE", 6, "A", "arjun.reddy@student.intentflow.edu", "9845022001"),
    ("1IF22CS002", "Kavya Shetty", "CSE", 6, "A", "kavya.shetty@student.intentflow.edu", "9845022002"),
    ("1IF22CS003", "Nikhil Gowda", "CSE", 6, "A", "nikhil.gowda@student.intentflow.edu", None),
    ("1IF22CS004", "Pooja Bhat", "CSE", 6, "A", "pooja.bhat@student.intentflow.edu", "9845022004"),
    ("1IF22CS005", "Rahul Mishra", "CSE", 6, "A", "rahul.mishra@student.intentflow.edu", "9845022005"),
    ("1IF22CS006", "Ishita Kapoor", "CSE", 6, "B", "ishita.kapoor@student.intentflow.edu", "9845022006"),
    ("1IF22CS007", "Tanmay Kulkarni", "CSE", 6, "B", "tanmay.kulkarni@student.intentflow.edu", "9845022007"),
    ("1IF22CS008", "Divya Krishnan", "CSE", 6, "B", "divya.krishnan@student.intentflow.edu", None),
    ("1IF22CS009", "Harshavardhan S", "CSE", 6, "B", "harsha.s@student.intentflow.edu", "9845022009"),
    ("1IF22CS010", "Shruti Chawla", "CSE", 6, "B", "shruti.chawla@student.intentflow.edu", "9845022010"),
]

# Marks profiles per USN (ordered across the 4 semester subjects, max_marks = 100):
# - Passed all subjects
# - Failed 1 subject (< 40)
# - Failed > 2 subjects (3 or 4 subjects < 40)
MARKS_BY_USN = {
    # 5th Sem
    "1IF23CS001": [84, 79, 88, 91],  # All pass
    "1IF23CS002": [92, 89, 85, 94],  # All pass
    "1IF23CS003": [65, 34, 58, 70],  # Failed 1 subject (BCS502)
    "1IF23CS004": [76, 72, 68, 81],  # All pass
    "1IF23CS005": [28, 35, 31, 52],  # Failed 3 subjects (>2)
    "1IF23CS006": [81, 84, 79, 88],  # All pass
    "1IF23CS007": [55, 60, 29, 64],  # Failed 1 subject (BCS503)
    "1IF23CS008": [73, 77, 74, 80],  # All pass
    "1IF23CS009": [22, 31, 26, 36],  # Failed 4 subjects (>2)
    "1IF23CS010": [87, 83, 86, 90],  # All pass
    "1IF23CS011": [48, 52, 46, 33],  # Failed 1 subject (BCS504)
    "1IF23CS012": [69, 74, 71, 78],  # All pass
    # 6th Sem
    "1IF22CS001": [88, 91, 84, 86],  # All pass
    "1IF22CS002": [79, 82, 76, 85],  # All pass
    "1IF22CS003": [54, 36, 61, 59],  # Failed 1 subject (BCS602)
    "1IF22CS004": [90, 87, 92, 89],  # All pass
    "1IF22CS005": [30, 25, 38, 45],  # Failed 3 subjects (>2)
    "1IF22CS006": [72, 75, 69, 77],  # All pass
    "1IF22CS007": [63, 58, 32, 66],  # Failed 1 subject (BCS603)
    "1IF22CS008": [84, 80, 82, 87],  # All pass
    "1IF22CS009": [24, 29, 34, 37],  # Failed 4 subjects (>2)
    "1IF22CS010": [77, 79, 75, 83],  # All pass
}

# Attendance profiles per USN: list of (classes_held, classes_attended) across 4 subjects
# Covers >90%, 75%-90%, and <75% cohorts across both 5th and 6th semesters.
ATTENDANCE_BY_USN = {
    # 5th Sem
    "1IF23CS001": [(40, 38), (40, 37), (40, 38), (36, 34)],  # >90%
    "1IF23CS002": [(40, 39), (40, 38), (40, 39), (36, 35)],  # >90%
    "1IF23CS003": [(40, 26), (40, 24), (40, 27), (36, 23)],  # <75% (60-67.5%)
    "1IF23CS004": [(40, 33), (40, 34), (40, 32), (36, 30)],  # 75%-90%
    "1IF23CS005": [(40, 22), (40, 25), (40, 24), (36, 21)],  # <75%
    "1IF23CS006": [(40, 34), (40, 33), (40, 35), (36, 29)],  # 75%-90%
    "1IF23CS007": [(40, 28), (40, 27), (40, 26), (36, 25)],  # <75%
    "1IF23CS008": [(40, 32), (40, 31), (40, 33), (36, 28)],  # 75%-90%
    "1IF23CS009": [(40, 20), (40, 22), (40, 21), (36, 19)],  # <75%
    "1IF23CS010": [(40, 37), (40, 38), (40, 37), (36, 34)],  # >90%
    "1IF23CS011": [(40, 29), (40, 28), (40, 27), (36, 26)],  # <75%
    "1IF23CS012": [(40, 33), (40, 32), (40, 34), (36, 30)],  # 75%-90%
    # 6th Sem
    "1IF22CS001": [(40, 38), (40, 37), (40, 38), (36, 33)],  # >90%
    "1IF22CS002": [(40, 34), (40, 33), (40, 32), (36, 30)],  # 75%-90%
    "1IF22CS003": [(40, 27), (40, 26), (40, 28), (36, 24)],  # <75%
    "1IF22CS004": [(40, 39), (40, 38), (40, 37), (36, 34)],  # >90%
    "1IF22CS005": [(40, 23), (40, 24), (40, 22), (36, 20)],  # <75%
    "1IF22CS006": [(40, 32), (40, 33), (40, 31), (36, 29)],  # 75%-90%
    "1IF22CS007": [(40, 28), (40, 26), (40, 27), (36, 25)],  # <75%
    "1IF22CS008": [(40, 37), (40, 36), (40, 38), (36, 33)],  # >90%
    "1IF22CS009": [(40, 21), (40, 23), (40, 20), (36, 18)],  # <75%
    "1IF22CS010": [(40, 33), (40, 34), (40, 32), (36, 29)],  # 75%-90%
}


def seed_users() -> dict[str, int]:
    """Ensure default ADMIN and SUPER_ADMIN accounts exist without duplication."""
    accounts = [
        {
            "name": current_app.config.get("DEFAULT_ADMIN_NAME", "Academic Admin"),
            "email": current_app.config["DEFAULT_ADMIN_EMAIL"],
            "password": current_app.config["DEFAULT_ADMIN_PASSWORD"],
            "role": "ADMIN",
        },
        {
            "name": current_app.config.get("DEFAULT_SUPER_ADMIN_NAME", "Platform Super Admin"),
            "email": current_app.config["DEFAULT_SUPER_ADMIN_EMAIL"],
            "password": current_app.config["DEFAULT_SUPER_ADMIN_PASSWORD"],
            "role": "SUPER_ADMIN",
        },
    ]

    inserted = 0
    for account in accounts:
        existing = User.query.filter_by(email=account["email"].strip().lower()).first()
        if existing is not None:
            continue

        user = User(
            name=account["name"],
            email=account["email"],
            role=account["role"],
            is_active=True,
        )
        user.set_password(account["password"])
        db.session.add(user)
        inserted += 1

    db.session.commit()
    return {"inserted": inserted, "total": User.query.count()}


def seed_subjects() -> dict[str, int]:
    """Insert CSE subjects across 5th and 6th semesters idempotently."""
    inserted = 0
    for item in SUBJECT_FIXTURES:
        existing = Subject.query.filter_by(subject_code=item["subject_code"]).first()
        if existing is not None:
            continue
        db.session.add(Subject(**item))
        inserted += 1

    db.session.commit()
    return {"inserted": inserted, "total": Subject.query.count()}


def seed_students() -> dict[str, int]:
    """Insert fictional CSE student records idempotently."""
    inserted = 0
    for usn, name, branch, semester, section, email, phone in STUDENT_FIXTURES:
        existing = Student.query.filter_by(usn=usn).first()
        if existing is not None:
            continue
        db.session.add(
            Student(
                usn=usn,
                name=name,
                branch=branch,
                semester=semester,
                section=section,
                email=email,
                phone=phone,
            )
        )
        inserted += 1

    db.session.commit()
    return {"inserted": inserted, "total": Student.query.count()}


def seed_marks_and_attendance() -> dict[str, int]:
    """Insert marks and attendance for each seeded student across semester subjects."""
    subjects_by_sem: dict[int, list[Subject]] = {
        5: Subject.query.filter_by(semester=5, branch="CSE").order_by(Subject.subject_code).all(),
        6: Subject.query.filter_by(semester=6, branch="CSE").order_by(Subject.subject_code).all(),
    }

    marks_inserted = 0
    attendance_inserted = 0

    students = Student.query.order_by(Student.usn).all()
    for student in students:
        sem_subjects = subjects_by_sem.get(student.semester, [])
        scores = MARKS_BY_USN.get(student.usn, [])
        att_pairs = ATTENDANCE_BY_USN.get(student.usn, [])

        for idx, subject in enumerate(sem_subjects):
            if idx < len(scores):
                existing_mark = Mark.query.filter_by(
                    student_id=student.id, subject_id=subject.id
                ).first()
                if existing_mark is None:
                    db.session.add(
                        Mark(
                            student_id=student.id,
                            subject_id=subject.id,
                            marks_obtained=float(scores[idx]),
                            max_marks=100.0,
                        )
                    )
                    marks_inserted += 1

            if idx < len(att_pairs):
                existing_att = Attendance.query.filter_by(
                    student_id=student.id, subject_id=subject.id
                ).first()
                if existing_att is None:
                    held, attended = att_pairs[idx]
                    db.session.add(
                        Attendance(
                            student_id=student.id,
                            subject_id=subject.id,
                            classes_held=held,
                            classes_attended=attended,
                        )
                    )
                    attendance_inserted += 1

    db.session.commit()
    return {
        "marks_inserted": marks_inserted,
        "marks_total": Mark.query.count(),
        "attendance_inserted": attendance_inserted,
        "attendance_total": Attendance.query.count(),
    }


def seed_database(app=None) -> dict:
    """Initialize schema if needed and run all idempotent seeders."""
    if app is None:
        from app import create_app

        app = create_app(initialize_db=False)

    init_database(app)

    with app.app_context():
        users_stats = seed_users()
        subjects_stats = seed_subjects()
        students_stats = seed_students()
        records_stats = seed_marks_and_attendance()

    return {
        "users": users_stats,
        "subjects": subjects_stats,
        "students": students_stats,
        "marks": {
            "inserted": records_stats["marks_inserted"],
            "total": records_stats["marks_total"],
        },
        "attendance": {
            "inserted": records_stats["attendance_inserted"],
            "total": records_stats["attendance_total"],
        },
    }


if __name__ == "__main__":
    summary = seed_database()
    print("Database seeded successfully:")
    for key, value in summary.items():
        print(f"  - {key}: {value}")
