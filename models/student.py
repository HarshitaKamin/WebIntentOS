"""
models/student.py — Student entity model and academic relationships.
"""

from datetime import datetime, timezone
from sqlalchemy.orm import validates

from models import db


class Student(db.Model):
    """Represents an enrolled student in the academic platform."""

    __tablename__ = "students"
    __table_args__ = (
        db.Index("ix_students_branch_semester", "branch", "semester"),
        db.CheckConstraint("semester >= 1 AND semester <= 8", name="ck_students_semester_range"),
    )

    id = db.Column(db.Integer, primary_key=True)
    usn = db.Column(db.String(32), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    branch = db.Column(db.String(32), nullable=False, index=True)
    semester = db.Column(db.Integer, nullable=False, index=True)
    section = db.Column(db.String(16), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    phone = db.Column(db.String(20), nullable=True)
    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    marks = db.relationship(
        "Mark",
        back_populates="student",
        cascade="all, delete-orphan",
        lazy="select",
    )
    attendance_records = db.relationship(
        "Attendance",
        back_populates="student",
        cascade="all, delete-orphan",
        lazy="select",
    )

    @validates("usn")
    def _validate_usn(self, _key: str, value: str) -> str:
        cleaned = (value or "").strip().upper()
        if not cleaned:
            raise ValueError("Student USN is required.")
        return cleaned

    @validates("name")
    def _validate_name(self, _key: str, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("Student name is required.")
        return cleaned

    @validates("branch")
    def _validate_branch(self, _key: str, value: str) -> str:
        cleaned = (value or "").strip().upper()
        if not cleaned:
            raise ValueError("Student branch is required.")
        return cleaned

    @validates("semester")
    def _validate_semester(self, _key: str, value: int) -> int:
        if value is None or not isinstance(value, int) or value < 1 or value > 8:
            raise ValueError("Semester must be an integer between 1 and 8.")
        return value

    @validates("section")
    def _validate_section(self, _key: str, value: str) -> str:
        cleaned = (value or "").strip().upper()
        if not cleaned:
            raise ValueError("Student section is required.")
        return cleaned

    @validates("email")
    def _validate_email(self, _key: str, value: str) -> str:
        cleaned = (value or "").strip().lower()
        if not cleaned or "@" not in cleaned:
            raise ValueError("A valid student email address is required.")
        return cleaned

    @validates("phone")
    def _validate_phone(self, _key: str, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    def __repr__(self) -> str:
        return f"<Student {self.usn} - {self.name} (Sem {self.semester} {self.branch})>"
