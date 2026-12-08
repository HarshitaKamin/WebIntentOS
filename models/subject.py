"""
models/subject.py — Academic subject catalog model.
"""

from sqlalchemy.orm import validates

from models import db


class Subject(db.Model):
    """Represents a course/subject taught in a branch and semester."""

    __tablename__ = "subjects"
    __table_args__ = (
        db.Index("ix_subjects_branch_semester", "branch", "semester"),
        db.CheckConstraint("semester >= 1 AND semester <= 8", name="ck_subjects_semester_range"),
        db.CheckConstraint("credits > 0", name="ck_subjects_credits_positive"),
    )

    id = db.Column(db.Integer, primary_key=True)
    subject_code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    subject_name = db.Column(db.String(150), nullable=False)
    semester = db.Column(db.Integer, nullable=False, index=True)
    branch = db.Column(db.String(32), nullable=False, index=True)
    credits = db.Column(db.Integer, nullable=False, default=4)

    marks = db.relationship(
        "Mark",
        back_populates="subject",
        cascade="all, delete-orphan",
        lazy="select",
    )
    attendance_records = db.relationship(
        "Attendance",
        back_populates="subject",
        cascade="all, delete-orphan",
        lazy="select",
    )

    @validates("subject_code")
    def _validate_code(self, _key: str, value: str) -> str:
        cleaned = (value or "").strip().upper()
        if not cleaned:
            raise ValueError("Subject code is required.")
        return cleaned

    @validates("subject_name")
    def _validate_name(self, _key: str, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("Subject name is required.")
        return cleaned

    @validates("branch")
    def _validate_branch(self, _key: str, value: str) -> str:
        cleaned = (value or "").strip().upper()
        if not cleaned:
            raise ValueError("Subject branch is required.")
        return cleaned

    @validates("semester")
    def _validate_semester(self, _key: str, value: int) -> int:
        if value is None or not isinstance(value, int) or value < 1 or value > 8:
            raise ValueError("Subject semester must be an integer between 1 and 8.")
        return value

    @validates("credits")
    def _validate_credits(self, _key: str, value: int) -> int:
        if value is None or not isinstance(value, int) or value <= 0:
            raise ValueError("Subject credits must be a positive integer.")
        return value

    def __repr__(self) -> str:
        return f"<Subject {self.subject_code} - {self.subject_name}>"
