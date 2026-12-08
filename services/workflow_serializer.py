"""
services/workflow_serializer.py — Serializes planned workflows to structured JSON.

Ensures consistent schema output and excludes unnecessary sensitive student
data from persisted workflow metadata.
"""

from datetime import datetime, timezone
import uuid


def generate_workflow_id() -> str:
    """Generate a unique, non-hard-coded workflow identifier."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    suffix = uuid.uuid4().hex[:8].upper()
    return f"WF-{stamp}-{suffix}"


def _sanitize_step(step: dict) -> dict:
    """Return clean public step JSON fields."""
    return {
        "step_id": step["step_id"],
        "action": step["action"],
        "description": step["description"],
        "parameters": step.get("parameters", {}),
        "depends_on": list(step.get("depends_on", [])),
        "required_permissions": list(step.get("required_permissions", [])),
        "expected_output": step.get("expected_output"),
        "risk_level": step.get("risk_level", "LOW"),
        "requires_approval": bool(step.get("requires_approval", False)),
    }


def serialize_workflow(
    workflow_id: str,
    intent_result: dict,
    steps: list[dict],
    validation: dict,
    version: int = 1,
) -> dict:
    """Produce the complete structured workflow JSON payload."""
    is_valid = bool(validation.get("valid"))
    needs_clarification = bool(intent_result.get("needs_clarification"))
    status = (
        "READY_FOR_APPROVAL"
        if is_valid and not needs_clarification
        else ("NEEDS_CLARIFICATION" if needs_clarification else "INVALID")
    )

    return {
        "success": is_valid and not needs_clarification,
        "workflow_id": workflow_id,
        "version": version,
        "original_request": intent_result.get("original_request", ""),
        "intent": intent_result.get("intent", "UNKNOWN"),
        "confidence": intent_result.get("confidence", 0.0),
        "confidence_level": intent_result.get("confidence_level", "LOW"),
        "uncertainty_blocked": bool(intent_result.get("uncertainty_blocked", False)),
        "intent_analysis": intent_result.get("intent_analysis") or {},
        "status": status,
        "risk_level": validation.get("risk_level", "LOW"),
        "steps": [_sanitize_step(s) for s in steps] if is_valid else [],
        "execution_order": validation.get("execution_order", []) if is_valid else [],
        "parallel_groups": validation.get("parallel_groups", []) if is_valid else [],
        "required_permissions": validation.get("required_permissions", []),
        "requires_approval": bool(validation.get("requires_approval", True)),
        "validation_errors": list(validation.get("errors", []))
        + list(intent_result.get("validation_errors", [])),
        "needs_clarification": needs_clarification,
        "clarification_question": intent_result.get("clarification_question"),
        "clarification_options": list(intent_result.get("clarification_options", [])),
        "clarification_field": intent_result.get("clarification_field"),
        "ambiguities": list(intent_result.get("ambiguities", [])),
        "entities": dict(intent_result.get("entities", {})),
        "parameters": dict(intent_result.get("parameters", {})),
        "conditions": list(intent_result.get("conditions", [])),
        "logical_operator": intent_result.get("logical_operator"),
        "context_used": bool(intent_result.get("context_used", False)),
        "context_summary": intent_result.get("context_summary"),
        "resolved_entities": intent_result.get(
            "resolved_entities", {"students": [], "subjects": []}
        ),
        "message": (
            "Workflow generated successfully. Awaiting execution approval."
            if is_valid and not needs_clarification
            else (
                intent_result.get("clarification_question")
                or "Workflow could not be planned due to validation errors."
            )
        ),
    }
