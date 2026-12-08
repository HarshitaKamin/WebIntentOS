"""
services/execution_logger.py — Immutable audit trail writer for workflow executions.
"""

from models import AuditLog
from services.audit_service import record_execution_lifecycle


def record_execution_audit(
    user_id: int,
    original_request: str,
    detected_intent: str,
    workflow_id: str,
    execution_id: str | None,
    approval_info: dict,
    step_logs: list[dict],
    verification_summary: list[dict],
    audit_status: str,
    execution_status: str = "COMPLETED",
    result_count: int | None = None,
    error_message: str | None = None,
) -> AuditLog | None:
    """Delegate execution audit persistence to centralized `audit_service`."""
    return record_execution_lifecycle(
        user_id=user_id,
        original_request=original_request,
        detected_intent=detected_intent,
        workflow_id=workflow_id,
        execution_id=execution_id,
        approval_info=approval_info,
        step_logs=step_logs,
        verification_summary=verification_summary,
        audit_status=audit_status,
        execution_status=execution_status,
        result_count=result_count,
        error_message=error_message,
    )
