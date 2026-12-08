"""
models/marks.py — Student marks model with validation and configurable pass threshold.
"""

from datetime import datetime, timezone
from flask import current_app, has_app_context
from sqlalchemy import event

from models import db


class Mark(db.Model):
    """Represents marks scored by a student in a specific subject."""

    __tablename__ = "marks"
    __table_args__ = (
        db.UniqueConstraint("student_id", "subject_id", name="uq_marks_student_subject"),
        db.CheckConstraint("marks_obtained >= 0", name="ck_marks_non_negative"),
        db.CheckConstraint("max_marks > 0", name="ck_marks_max_positive"),
        db.CheckConstraint("marks_obtained <= max_marks", name="ck_marks_within_max"),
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
    marks_obtained = db.Column(db.Float, nullable=False)
    max_marks = db.Column(db.Float, nullable=False, default=100.0)
    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    student = db.relationship("Student", back_populates="marks")
    subject = db.relationship("Subject", back_populates="marks")

    def validate_scores(self) -> None:
        """Ensure marks_obtained and max_marks satisfy domain rules."""
        if self.max_marks is None or self.max_marks <= 0:
            raise ValueError("max_marks must be greater than 0.")
        if self.marks_obtained is None or self.marks_obtained < 0:
            raise ValueError("marks_obtained cannot be negative.")
        if self.marks_obtained > self.max_marks:
            raise ValueError("marks_obtained cannot exceed max_marks.")

    @property
    def percentage(self) -> float:
        """Return scored percentage rounded to two decimal places."""
        if not self.max_marks or self.max_marks <= 0:
            return 0.0
        return round((self.marks_obtained / self.max_marks) * 100.0, 2)

    def is_passed(self, passing_percentage: float | None = None) -> bool:
        """
        Determine whether this mark meets the configured passing percentage.

        Uses `PASSING_MARKS_PERCENTAGE` from Flask config (default 40.0%) unless
        an explicit threshold is passed.
        """
        if passing_percentage is None:
            if has_app_context():
                passing_percentage = float(
                    current_app.config.get("PASSING_MARKS_PERCENTAGE", 40.0)
                )
            else:
                passing_percentage = 40.0
        return self.percentage >= passing_percentage

    def __repr__(self) -> str:
        return (
            f"<Mark student={self.student_id} subject={self.subject_id} "
            f"{self.marks_obtained}/{self.max_marks}>"
        )


@event.listens_for(Mark, "before_insert")
@event.listens_for(Mark, "before_update")
def _validate_mark_before_write(_mapper, _connection, target: Mark) -> None:
    """Validate marks bounds automatically before any insert or update."""
    target.validate_scores()
