"""
services/database_service.py — Reusable ORM query and persistence helpers.

Provides validated, SQL-injection-safe SQLAlchemy ORM helpers for querying
academic records and recording audit trails. Designed for direct reuse by
the future Intent Engine and Workflow Executor.
"""

from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

from models import Attendance, AuditLog, Mark, Student, Subject, User, db


def get_student_by_usn(usn: str) -> Student | None:
    """Return a single Student by USN (case-insensitive), or None."""
    cleaned = (usn or "").strip().upper()
    if not cleaned:
        return None
    return Student.query.filter_by(usn=cleaned).first()


def get_students_by_semester(semester: int) -> list[Student]:
    """Return all students enrolled in the given semester."""
    if not isinstance(semester, int) or semester < 1 or semester > 8:
        raise ValueError("semester must be an integer between 1 and 8.")
    return (
        Student.query.filter_by(semester=semester)
        .order_by(Student.usn.asc())
        .all()
    )


def get_students_by_branch(branch: str) -> list[Student]:
    """Return all students belonging to a department/branch."""
    cleaned = (branch or "").strip().upper()
    if not cleaned:
        raise ValueError("branch cannot be empty.")
    return (
        Student.query.filter_by(branch=cleaned)
        .order_by(Student.semester.asc(), Student.usn.asc())
        .all()
    )


def get_students_filtered(
    branch: str | None = None,
    semester: int | None = None,
    section: str | None = None,
) -> list[Student]:
    """Return students matching optional branch, semester, and section filters."""
    query = Student.query
    if branch:
        query = query.filter_by(branch=branch.strip().upper())
    if semester is not None:
        if not isinstance(semester, int) or semester < 1 or semester > 8:
            raise ValueError("semester must be an integer between 1 and 8.")
        query = query.filter_by(semester=semester)
    if section:
        query = query.filter_by(section=section.strip().upper())
    return query.order_by(Student.semester.asc(), Student.usn.asc()).all()


def get_subjects_by_semester(semester: int, branch: str | None = None) -> list[Subject]:
    """Return subjects for a semester, optionally filtered by branch."""
    if not isinstance(semester, int) or semester < 1 or semester > 8:
        raise ValueError("semester must be an integer between 1 and 8.")
    query = Subject.query.filter_by(semester=semester)
    if branch:
        query = query.filter_by(branch=branch.strip().upper())
    return query.order_by(Subject.subject_code.asc()).all()


def get_marks_for_student(student_id: int) -> list[Mark]:
    """Return all Mark records for the given student ID."""
    if not isinstance(student_id, int) or student_id <= 0:
        raise ValueError("student_id must be a positive integer.")
    return (
        Mark.query.filter_by(student_id=student_id)
        .join(Subject)
        .order_by(Subject.subject_code.asc())
        .all()
    )


def get_attendance_for_student(student_id: int) -> list[Attendance]:
    """Return all Attendance records for the given student ID."""
    if not isinstance(student_id, int) or student_id <= 0:
        raise ValueError("student_id must be a positive integer.")
    return (
        Attendance.query.filter_by(student_id=student_id)
        .join(Subject)
        .order_by(Subject.subject_code.asc())
        .all()
    )


def get_failed_subjects_for_student(
    student_id: int, passing_percentage: float | None = None
) -> list[dict]:
    """Return subjects where the student scored below the passing threshold."""
    marks = get_marks_for_student(student_id)
    failed = []
    for record in marks:
        if not record.is_passed(passing_percentage):
            failed.append(
                {
                    "subject_code": record.subject.subject_code,
                    "subject_name": record.subject.subject_name,
                    "marks_obtained": record.marks_obtained,
                    "max_marks": record.max_marks,
                    "percentage": record.percentage,
                }
            )
    return failed


def get_students_with_attendance_below(
    threshold: float,
    branch: str | None = None,
    semester: int | None = None,
) -> list[dict]:
    """
    Return students whose average or subject-level attendance is below `threshold` (%).

    Uses aggregate attendance across the student's recorded subjects so
    queries like "5th semester CSE students with attendance below 75%" are
    accurate and deterministic.
    """
    if threshold < 0 or threshold > 100:
        raise ValueError("threshold must be between 0 and 100.")

    query = (
        db.session.query(
            Student,
            func.avg(Attendance.percentage).label("avg_attendance"),
        )
        .join(Attendance, Student.id == Attendance.student_id)
        .group_by(Student.id)
    )

    if branch:
        query = query.filter(Student.branch == branch.strip().upper())
    if semester is not None:
        if not isinstance(semester, int) or semester < 1 or semester > 8:
            raise ValueError("semester must be an integer between 1 and 8.")
        query = query.filter(Student.semester == semester)

    rows = (
        query.having(func.avg(Attendance.percentage) < threshold)
        .order_by(func.avg(Attendance.percentage).asc(), Student.usn.asc())
        .all()
    )

    return [
        {
            "id": student.id,
            "usn": student.usn,
            "name": student.name,
            "branch": student.branch,
            "semester": student.semester,
            "section": student.section,
            "average_attendance": round(float(avg_att), 2),
        }
        for student, avg_att in rows
    ]


def create_audit_log(
    user_id: int,
    original_request: str,
    detected_intent: str | None = None,
    generated_workflow: dict | list | None = None,
    executed_actions: dict | list | None = None,
    status: str = "PENDING",
    error_message: str | None = None,
) -> AuditLog:
    """Persist a structured AuditLog entry with safe transaction error handling."""
    try:
        log = AuditLog(
            user_id=user_id,
            original_request=original_request,
            detected_intent=detected_intent,
            generated_workflow=generated_workflow,
            executed_actions=executed_actions,
            status=status,
            error_message=error_message,
        )
        db.session.add(log)
        db.session.commit()
        return log
    except SQLAlchemyError:
        db.session.rollback()
        raise


def get_database_summary() -> dict[str, int]:
    """Return real row counts for all core tables in the database."""
    return {
        "users": User.query.count(),
        "students": Student.query.count(),
        "subjects": Subject.query.count(),
        "marks": Mark.query.count(),
        "attendance": Attendance.query.count(),
        "audit_logs": AuditLog.query.count(),
    }
