"""
services/execution_monitor.py — Execution lifecycle state, step progress, and cancellation.
"""

from datetime import datetime, timezone
import uuid

from models import WorkflowExecution, WorkflowExecutionStep, db


def generate_execution_id() -> str:
    """Generate a unique workflow execution identifier."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"EXE-{stamp}-{uuid.uuid4().hex[:8].upper()}"


def create_execution_record(
    workflow_id: str,
    user_id: int,
    steps: list[dict],
    execution_order: list[str],
    idempotency_key: str | None = None,
) -> WorkflowExecution:
    """Create initial RUNNING execution and PENDING step records."""
    now = datetime.now(timezone.utc)
    exec_id = generate_execution_id()

    execution = WorkflowExecution(
        execution_id=exec_id,
        workflow_id=workflow_id,
        user_id=user_id,
        idempotency_key=idempotency_key,
        status="RUNNING",
        started_at=now,
    )
    db.session.add(execution)

    step_map = {s["step_id"]: s for s in steps}
    for idx, step_id in enumerate(execution_order, start=1):
        step_def = step_map.get(step_id, {})
        db.session.add(
            WorkflowExecutionStep(
                execution_id=exec_id,
                step_id=step_id,
                action_name=step_def.get("action", "UNKNOWN"),
                status="PENDING",
                execution_order=idx,
            )
        )

    db.session.commit()
    return execution


def update_step_status(
    execution_id: str,
    step_id: str,
    status: str,
    output_summary: dict | None = None,
    error_message: str | None = None,
) -> None:
    """Persist updated step status and summary."""
    step_rec = WorkflowExecutionStep.query.filter_by(
        execution_id=execution_id,
        step_id=step_id,
    ).first()
    if step_rec is None:
        return

    now = datetime.now(timezone.utc)
    if status == "RUNNING" and step_rec.started_at is None:
        step_rec.started_at = now
    if status in {"COMPLETED", "FAILED", "SKIPPED", "BLOCKED"}:
        step_rec.completed_at = now

    step_rec.status = status
    if output_summary is not None:
        step_rec.output_summary = output_summary
    if error_message is not None:
        step_rec.error_message = error_message
    db.session.commit()


def is_execution_cancelled(execution_id: str) -> bool:
    """Check whether the execution was cancelled mid-run."""
    db.session.expire_all()
    rec = WorkflowExecution.query.filter_by(execution_id=execution_id).first()
    return rec is not None and rec.status == "CANCELLED"


def finalize_execution(
    execution: WorkflowExecution,
    status: str,
    summary: dict | None = None,
    error_message: str | None = None,
) -> None:
    """Finalize overall execution status, completion timestamp, and summary."""
    execution.status = status
    execution.completed_at = datetime.now(timezone.utc)
    execution.execution_summary = summary
    execution.error_message = error_message
    db.session.commit()


def serialize_execution(execution: WorkflowExecution, include_steps: bool = True) -> dict:
    """Serialize WorkflowExecution and optional step records into JSON."""
    raw_summary = dict(execution.execution_summary) if isinstance(execution.execution_summary, dict) else execution.execution_summary
    if isinstance(raw_summary, dict) and "_step_outputs" in raw_summary:
        raw_summary.pop("_step_outputs", None)
    payload = {
        "execution_id": execution.execution_id,
        "workflow_id": execution.workflow_id,
        "user_id": execution.user_id,
        "status": execution.status,
        "started_at": execution.started_at.isoformat() if execution.started_at else None,
        "completed_at": execution.completed_at.isoformat() if execution.completed_at else None,
        "error_message": execution.error_message,
        "execution_summary": raw_summary,
        "created_at": execution.created_at.isoformat() if execution.created_at else None,
    }
    if include_steps:
        payload["steps"] = [
            {
                "step_id": st.step_id,
                "action": st.action_name,
                "status": st.status,
                "execution_order": st.execution_order,
                "started_at": st.started_at.isoformat() if st.started_at else None,
                "completed_at": st.completed_at.isoformat() if st.completed_at else None,
                "output_summary": st.output_summary,
                "error_message": st.error_message,
            }
            for st in execution.steps
        ]
    return payload
