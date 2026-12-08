"""
models/execution.py — Persistent workflow execution and step tracking models.
"""

from datetime import datetime, timezone
from sqlalchemy.orm import validates

from models import db

VALID_EXECUTION_STATUSES = (
    "PENDING",
    "APPROVED",
    "RUNNING",
    "COMPLETED",
    "PARTIALLY_COMPLETED",
    "FAILED",
    "BLOCKED",
    "CANCELLED",
)

VALID_STEP_STATUSES = (
    "PENDING",
    "RUNNING",
    "COMPLETED",
    "FAILED",
    "SKIPPED",
    "BLOCKED",
)


class WorkflowExecution(db.Model):
    """Represents one execution run of an approved Workflow plan."""

    __tablename__ = "workflow_executions"
    __table_args__ = (
        db.CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'RUNNING', 'COMPLETED', "
            "'PARTIALLY_COMPLETED', 'FAILED', 'BLOCKED', 'CANCELLED')",
            name="ck_workflow_executions_valid_status",
        ),
        db.Index("ix_workflow_executions_user_created", "user_id", "created_at"),
    )

    id = db.Column(db.Integer, primary_key=True)
    execution_id = db.Column(db.String(64), unique=True, nullable=False, index=True)
    workflow_id = db.Column(
        db.String(64),
        db.ForeignKey("workflows.workflow_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    idempotency_key = db.Column(db.String(128), nullable=True, index=True)
    status = db.Column(db.String(32), nullable=False, default="PENDING", index=True)
    started_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    error_message = db.Column(db.Text, nullable=True)
    execution_summary = db.Column(db.JSON, nullable=True)
    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )

    workflow = db.relationship("Workflow", back_populates="executions")
    user = db.relationship("User", back_populates="executions")
    steps = db.relationship(
        "WorkflowExecutionStep",
        back_populates="execution",
        cascade="all, delete-orphan",
        order_by="WorkflowExecutionStep.execution_order",
        lazy="select",
    )

    @validates("status")
    def _validate_status(self, _key: str, value: str) -> str:
        normalized = (value or "PENDING").strip().upper()
        if normalized not in VALID_EXECUTION_STATUSES:
            raise ValueError(f"Invalid execution status '{value}'.")
        return normalized

    def __repr__(self) -> str:
        return f"<WorkflowExecution {self.execution_id} ({self.status})>"


class WorkflowExecutionStep(db.Model):
    """Represents the runtime status and verification output of a single step."""

    __tablename__ = "workflow_execution_steps"
    __table_args__ = (
        db.CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'COMPLETED', 'FAILED', 'SKIPPED', 'BLOCKED')",
            name="ck_workflow_execution_steps_valid_status",
        ),
        db.Index("ix_execution_steps_exec_order", "execution_id", "execution_order"),
    )

    id = db.Column(db.Integer, primary_key=True)
    execution_id = db.Column(
        db.String(64),
        db.ForeignKey("workflow_executions.execution_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    step_id = db.Column(db.String(32), nullable=False)
    action_name = db.Column(db.String(64), nullable=False)
    status = db.Column(db.String(32), nullable=False, default="PENDING")
    execution_order = db.Column(db.Integer, nullable=False)
    started_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    output_summary = db.Column(db.JSON, nullable=True)
    error_message = db.Column(db.Text, nullable=True)

    execution = db.relationship("WorkflowExecution", back_populates="steps")

    @validates("status")
    def _validate_status(self, _key: str, value: str) -> str:
        normalized = (value or "PENDING").strip().upper()
        if normalized not in VALID_STEP_STATUSES:
            raise ValueError(f"Invalid step status '{value}'.")
        return normalized

    def __repr__(self) -> str:
        return f"<WorkflowExecutionStep {self.execution_id}:{self.step_id} ({self.status})>"
