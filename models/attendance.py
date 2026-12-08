"""
models/attendance.py — Student attendance model with automatic percentage calculation.
"""

from datetime import datetime, timezone
from sqlalchemy import event

from models import db


class Attendance(db.Model):
    """Represents attendance tracking for a student in a specific subject."""

    __tablename__ = "attendance"
    __table_args__ = (
        db.UniqueConstraint("student_id", "subject_id", name="uq_attendance_student_subject"),
        db.CheckConstraint("classes_held >= 0", name="ck_attendance_held_non_negative"),
        db.CheckConstraint("classes_attended >= 0", name="ck_attendance_attended_non_negative"),
        db.CheckConstraint(
            "classes_attended <= classes_held",
            name="ck_attendance_attended_lte_held",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer,
        db.ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subject_id = db.Column(
        db.Integer,
        db.ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    classes_held = db.Column(db.Integer, nullable=False, default=0)
    classes_attended = db.Column(db.Integer, nullable=False, default=0)
    percentage = db.Column(db.Float, nullable=False, default=0.0)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    student = db.relationship("Student", back_populates="attendance_records")
    subject = db.relationship("Subject", back_populates="attendance_records")

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.recalculate_percentage()

    def recalculate_percentage(self) -> float:
        """Validate class counts and compute attendance percentage safely."""
        held = 0 if self.classes_held is None else int(self.classes_held)
        attended = 0 if self.classes_attended is None else int(self.classes_attended)

        if held < 0:
            raise ValueError("classes_held cannot be negative.")
        if attended < 0:
            raise ValueError("classes_attended cannot be negative.")
        if attended > held:
            raise ValueError("classes_attended cannot exceed classes_held.")

        self.classes_held = held
        self.classes_attended = attended
        self.percentage = round((attended / held) * 100.0, 2) if held > 0 else 0.0
        return self.percentage

    def __repr__(self) -> str:
        return (
            f"<Attendance student={self.student_id} subject={self.subject_id} "
            f"{self.classes_attended}/{self.classes_held} ({self.percentage}%)>"
        )


@event.listens_for(Attendance, "before_insert")
@event.listens_for(Attendance, "before_update")
def _sync_attendance_before_write(_mapper, _connection, target: Attendance) -> None:
    """Ensure percentage is always valid and recalculated before saving."""
    target.recalculate_percentage()
