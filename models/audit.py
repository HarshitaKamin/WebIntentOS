"""
models/audit.py — Comprehensive AuditLog model for IntentFlow workflow lifecycle.
"""

from datetime import datetime, timezone
import uuid
from sqlalchemy.orm import validates

from models import db

VALID_AUDIT_STATUSES = ("SUCCESS", "FAILED", "BLOCKED", "PENDING")


def _generate_audit_uuid() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"AUD-{stamp}-{uuid.uuid4().hex[:8].upper()}"


class AuditLog(db.Model):
    """Records user intentions, workflows, permissions, approvals, executions, and verification."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        db.CheckConstraint(
            "status IN ('SUCCESS', 'FAILED', 'BLOCKED', 'PENDING')",
            name="ck_audit_logs_valid_status",
        ),
        db.Index("ix_audit_logs_user_created", "user_id", "created_at"),
        db.Index("ix_audit_logs_workflow_created", "workflow_id", "created_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    audit_uuid = db.Column(
        db.String(64),
        unique=True,
        nullable=False,
        default=_generate_audit_uuid,
        index=True,
    )
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    workflow_id = db.Column(
        db.String(64),
        db.ForeignKey("workflows.workflow_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    original_request = db.Column(db.Text, nullable=False)
    detected_intent = db.Column(db.String(120), nullable=True, index=True)
    extracted_parameters = db.Column(db.JSON, nullable=True)
    generated_workflow = db.Column(db.JSON, nullable=True)
    executed_actions = db.Column(db.JSON, nullable=True)
    permission_status = db.Column(db.String(32), nullable=False, default="PENDING", index=True)
    approval_status = db.Column(db.String(32), nullable=False, default="PENDING", index=True)
    execution_status = db.Column(db.String(32), nullable=False, default="NOT_STARTED", index=True)
    verification_status = db.Column(db.String(32), nullable=False, default="PENDING", index=True)
    ui_update_status = db.Column(db.String(32), nullable=False, default="PENDING")
    action_summary = db.Column(db.Text, nullable=True)
    result_count = db.Column(db.Integer, nullable=True)
    status = db.Column(db.String(20), nullable=False, default="PENDING", index=True)
    error_message = db.Column(db.Text, nullable=True)
    ip_address = db.Column(db.String(64), nullable=True)
    timeline_events = db.Column(db.JSON, nullable=True)
    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )
    completed_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", back_populates="audit_logs")
    workflow = db.relationship("Workflow", back_populates="audit_logs")

    @property
    def original_instruction(self) -> str:
        """Alias matching STEP 9 naming convention."""
        return self.original_request

    @validates("original_request")
    def _validate_request(self, _key: str, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("original_request cannot be empty.")
        return cleaned

    @validates("status")
    def _validate_status(self, _key: str, value: str) -> str:
        normalized = (value or "PENDING").strip().upper()
        if normalized not in VALID_AUDIT_STATUSES:
            raise ValueError(
                f"Invalid audit status '{value}'. Must be one of {VALID_AUDIT_STATUSES}."
            )
        return normalized

    def __repr__(self) -> str:
        return f"<AuditLog {self.audit_uuid} user={self.user_id} status={self.status}>"
