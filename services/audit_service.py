"""
services/audit_service.py — Centralized, immutable Audit Trail recording,
timeline management, RBAC-scoped querying, statistics, and CSV export.
"""

import csv
from datetime import datetime, time, timezone
import io
from flask import has_request_context, request
from sqlalchemy import func, or_
from sqlalchemy.exc import SQLAlchemyError

from models import AuditLog, User, db
from services.execution_validator import ROLE_PERMISSIONS


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_ip_address() -> str | None:
    if has_request_context():
        return request.remote_addr
    return None


def _make_event(stage: str, status: str, detail: str, extra: dict | None = None) -> dict:
    event = {
        "stage": stage,
        "status": status,
        "timestamp": _utc_iso(),
        "detail": detail,
    }
    if extra:
        event.update(extra)
    return event


def _find_pending_audit_for_workflow(workflow_id: str, user_id: int) -> AuditLog | None:
    """Return the most recent non-finalized AuditLog for `(workflow_id, user_id)`."""
    if not workflow_id:
        return None
    return (
        AuditLog.query.filter_by(workflow_id=workflow_id, user_id=user_id)
        .filter(AuditLog.completed_at.is_(None))
        .order_by(AuditLog.created_at.desc())
        .first()
    )


def record_planning_audit(
    user_id: int,
    original_request: str,
    workflow_payload: dict,
    persisted_workflow_id: str | None = None,
) -> AuditLog | None:
    """
    Record initial lifecycle stages (submission, intent detection, parameter
    extraction, permission validation, and workflow planning).
    """
    user = db.session.get(User, user_id)
    if user is None:
        return None

    wf_id = persisted_workflow_id if persisted_workflow_id else None
    intent = workflow_payload.get("intent") or "UNKNOWN"
    success = bool(workflow_payload.get("success"))
    needs_clar = bool(workflow_payload.get("needs_clarification"))
    val_errors = workflow_payload.get("validation_errors") or []
    req_perms = workflow_payload.get("required_permissions") or []

    # If an active READY_FOR_APPROVAL audit log already exists for a reused workflow ID, reuse it
    if wf_id:
        existing = _find_pending_audit_for_workflow(wf_id, user_id)
        if existing is not None:
            return existing

    user_perms = ROLE_PERMISSIONS.get(user.role, set())
    missing_perms = [p for p in req_perms if p not in user_perms]
    perm_granted = len(missing_perms) == 0

    events: list[dict] = [
        _make_event(
            "GOAL_SUBMITTED",
            "COMPLETED",
            "User submitted natural-language instruction.",
        ),
        _make_event(
            "INTENT_DETECTION",
            "COMPLETED" if intent != "UNKNOWN" else "FAILED",
            f"Detected intent: {intent}",
            {"confidence": workflow_payload.get("confidence", 0.0)},
        ),
        _make_event(
            "PARAMETER_EXTRACTION",
            "FAILED" if (val_errors or needs_clar) and not success else "COMPLETED",
            "Extracted entities, parameters, and conditions.",
        ),
    ]

    if success:
        events.append(
            _make_event(
                "PERMISSION_VALIDATION",
                "COMPLETED" if perm_granted else "BLOCKED",
                "Required permissions granted."
                if perm_granted
                else f"Insufficient permissions: {', '.join(missing_perms)}",
                {"required_permissions": req_perms, "missing_permissions": missing_perms},
            )
        )
        events.append(
            _make_event(
                "WORKFLOW_PLANNING",
                "COMPLETED" if perm_granted else "BLOCKED",
                f"Generated workflow {workflow_payload.get('workflow_id')} ({len(workflow_payload.get('steps', []))} step(s)).",
            )
        )

    perm_status = "GRANTED" if (success and perm_granted) else ("DENIED" if not perm_granted else "PENDING")
    if not success:
        if needs_clar and wf_id:
            overall_status = "PENDING"
            approval_status = "PENDING"
            exec_status = "NOT_STARTED"
            verif_status = "PENDING"
            ui_status = "PENDING"
            completed_at = None
            err_msg = None
            summary = f"Awaiting user clarification: {workflow_payload.get('clarification_question') or 'details needed.'}"
            events.append(
                _make_event(
                    "CLARIFICATION_REQUESTED",
                    "PENDING",
                    workflow_payload.get("clarification_question") or "Clarification needed.",
                )
            )
        else:
            overall_status = "FAILED"
            approval_status = "PENDING"
            exec_status = "NOT_STARTED"
            verif_status = "SKIPPED"
            ui_status = "SKIPPED"
            completed_at = datetime.now(timezone.utc)
            err_msg = "; ".join(val_errors) if val_errors else workflow_payload.get("clarification_question")
            summary = f"Planning stopped ({workflow_payload.get('status', 'INVALID')})."
    elif not perm_granted:
        overall_status = "BLOCKED"
        approval_status = "PENDING"
        exec_status = "BLOCKED"
        verif_status = "SKIPPED"
        ui_status = "SKIPPED"
        completed_at = datetime.now(timezone.utc)
        err_msg = f"Insufficient permissions: {', '.join(missing_perms)}"
        summary = "Workflow blocked due to insufficient permissions."
    else:
        overall_status = "PENDING"
        approval_status = "PENDING"
        exec_status = "NOT_STARTED"
        verif_status = "PENDING"
        ui_status = "PENDING"
        completed_at = None
        err_msg = None
        summary = f"Planned {len(workflow_payload.get('steps', []))} step(s); awaiting approval."

    sanitized_params = {
        "entities": workflow_payload.get("entities") or {},
        "parameters": workflow_payload.get("parameters") or {},
        "conditions": workflow_payload.get("conditions") or [],
        "logical_operator": workflow_payload.get("logical_operator"),
    }
    sanitized_workflow = {
        "workflow_id": workflow_payload.get("workflow_id"),
        "risk_level": workflow_payload.get("risk_level", "LOW"),
        "required_permissions": req_perms,
        "steps": workflow_payload.get("steps") or [],
        "execution_order": workflow_payload.get("execution_order") or [],
    }

    try:
        entry = AuditLog(
            user_id=user_id,
            workflow_id=wf_id,
            original_request=(original_request or "(empty request)").strip(),
            detected_intent=intent,
            extracted_parameters=sanitized_params,
            generated_workflow=sanitized_workflow,
            executed_actions={"steps": [], "verification": []},
            permission_status=perm_status,
            approval_status=approval_status,
            execution_status=exec_status,
            verification_status=verif_status,
            ui_update_status=ui_status,
            action_summary=summary,
            result_count=None,
            status=overall_status,
            error_message=err_msg,
            ip_address=_safe_ip_address(),
            timeline_events=events,
            completed_at=completed_at,
        )
        db.session.add(entry)
        db.session.commit()
        return entry
    except SQLAlchemyError:
        db.session.rollback()
        return None


def record_clarification_audit(
    workflow_id: str,
    user_id: int,
    workflow_payload: dict,
    clarification_reply: str,
) -> AuditLog | None:
    """Update pending AuditLog when user answers a clarification prompt."""
    entry = _find_pending_audit_for_workflow(workflow_id, user_id)
    if entry is None:
        return None
    user = db.session.get(User, user_id)
    if user is None:
        return None

    events = list(entry.timeline_events or [])
    success = bool(workflow_payload.get("success"))
    req_perms = workflow_payload.get("required_permissions") or []
    user_perms = ROLE_PERMISSIONS.get(user.role, set())
    missing_perms = [p for p in req_perms if p not in user_perms]
    perm_granted = len(missing_perms) == 0

    events.append(
        _make_event(
            "CLARIFICATION_RESPONSE",
            "COMPLETED" if success else "PENDING",
            f"User clarified: {clarification_reply}",
        )
    )
    if success:
        events.append(
            _make_event(
                "PERMISSION_VALIDATION",
                "COMPLETED" if perm_granted else "BLOCKED",
                "Required permissions granted."
                if perm_granted
                else f"Insufficient permissions: {', '.join(missing_perms)}",
                {"required_permissions": req_perms, "missing_permissions": missing_perms},
            )
        )
        events.append(
            _make_event(
                "WORKFLOW_PLANNING",
                "COMPLETED" if perm_granted else "BLOCKED",
                f"Updated workflow {workflow_id} v{workflow_payload.get('version', 2)} ({len(workflow_payload.get('steps', []))} step(s)).",
            )
        )

    entry.detected_intent = workflow_payload.get("intent") or entry.detected_intent
    entry.extracted_parameters = {
        "entities": workflow_payload.get("entities") or {},
        "parameters": workflow_payload.get("parameters") or {},
        "conditions": workflow_payload.get("conditions") or [],
        "logical_operator": workflow_payload.get("logical_operator"),
    }
    entry.generated_workflow = {
        "workflow_id": workflow_id,
        "version": workflow_payload.get("version", 2),
        "risk_level": workflow_payload.get("risk_level", "LOW"),
        "required_permissions": req_perms,
        "steps": workflow_payload.get("steps") or [],
        "execution_order": workflow_payload.get("execution_order") or [],
    }
    entry.permission_status = "GRANTED" if (success and perm_granted) else ("DENIED" if not perm_granted else "PENDING")
    if success and perm_granted:
        entry.status = "PENDING"
        entry.action_summary = f"Clarified & planned {len(workflow_payload.get('steps', []))} step(s); awaiting approval."
    elif success and not perm_granted:
        entry.status = "BLOCKED"
        entry.completed_at = datetime.now(timezone.utc)
        entry.error_message = f"Insufficient permissions: {', '.join(missing_perms)}"
        entry.action_summary = "Workflow blocked due to insufficient permissions."
    entry.timeline_events = events
    try:
        db.session.commit()
        return entry
    except SQLAlchemyError:
        db.session.rollback()
        return None


def record_approval_decision(
    workflow_id: str,
    user: User,
    approved: bool,
    reason: str | None = None,
) -> AuditLog | None:
    """Record workflow approval or rejection on the corresponding AuditLog."""
    entry = _find_pending_audit_for_workflow(workflow_id, user.id)
    now = datetime.now(timezone.utc)

    if entry is None:
        from models import Workflow

        wf = Workflow.query.filter_by(workflow_id=workflow_id).first()
        if wf is None:
            return None
        entry = AuditLog(
            user_id=user.id,
            workflow_id=workflow_id,
            original_request=wf.original_request,
            detected_intent=wf.intent_name,
            generated_workflow=wf.workflow_json,
            extracted_parameters={
                "entities": (wf.workflow_json or {}).get("entities", {}),
                "parameters": (wf.workflow_json or {}).get("parameters", {}),
                "conditions": (wf.workflow_json or {}).get("conditions", []),
            },
            permission_status="GRANTED",
            ip_address=_safe_ip_address(),
            timeline_events=[
                _make_event("WORKFLOW_PLANNING", "COMPLETED", f"Loaded workflow {workflow_id}.")
            ],
        )
        db.session.add(entry)

    events = list(entry.timeline_events or [])
    if approved:
        entry.approval_status = "APPROVED"
        entry.action_summary = f"Approved by {user.email}; awaiting execution."
        events.append(
            _make_event("APPROVAL", "COMPLETED", f"Approved by {user.email}.")
        )
        gen = dict(entry.generated_workflow or {})
        gen["approval"] = {
            "approved": True,
            "approved_by": user.email,
            "approved_at": now.isoformat(),
        }
        entry.generated_workflow = gen
    else:
        detail = f"Rejected by {user.email}" + (f": {reason}" if reason else ".")
        entry.approval_status = "REJECTED"
        entry.execution_status = "CANCELLED"
        entry.verification_status = "SKIPPED"
        entry.ui_update_status = "SKIPPED"
        entry.status = "BLOCKED"
        entry.error_message = detail
        entry.action_summary = detail
        entry.completed_at = now
        events.append(_make_event("APPROVAL", "REJECTED", detail))
        events.append(_make_event("AUDIT_COMPLETION", "BLOCKED", "Workflow rejected by user."))

    entry.timeline_events = events
    try:
        db.session.commit()
        return entry
    except SQLAlchemyError:
        db.session.rollback()
        return None


def record_clarification_audit(
    workflow_id: str,
    user_id: int,
    workflow_payload: dict,
    clarification_reply: str,
) -> AuditLog | None:
    """Update pending AuditLog when user answers a clarification prompt."""
    entry = _find_pending_audit_for_workflow(workflow_id, user_id)
    if entry is None:
        return None
    user = db.session.get(User, user_id)
    if user is None:
        return None

    events = list(entry.timeline_events or [])
    success = bool(workflow_payload.get("success"))
    req_perms = workflow_payload.get("required_permissions") or []
    user_perms = ROLE_PERMISSIONS.get(user.role, set())
    missing_perms = [p for p in req_perms if p not in user_perms]
    perm_granted = len(missing_perms) == 0

    events.append(
        _make_event(
            "CLARIFICATION_RESPONSE",
            "COMPLETED" if success else "PENDING",
            f"User clarified: {clarification_reply}",
        )
    )
    if success:
        events.append(
            _make_event(
                "PERMISSION_VALIDATION",
                "COMPLETED" if perm_granted else "BLOCKED",
                "Required permissions granted."
                if perm_granted
                else f"Insufficient permissions: {', '.join(missing_perms)}",
                {"required_permissions": req_perms, "missing_permissions": missing_perms},
            )
        )
        events.append(
            _make_event(
                "WORKFLOW_PLANNING",
                "COMPLETED" if perm_granted else "BLOCKED",
                f"Updated workflow {workflow_id} v{workflow_payload.get('version', 2)} ({len(workflow_payload.get('steps', []))} step(s)).",
            )
        )

    entry.detected_intent = workflow_payload.get("intent") or entry.detected_intent
    entry.extracted_parameters = {
        "entities": workflow_payload.get("entities") or {},
        "parameters": workflow_payload.get("parameters") or {},
        "conditions": workflow_payload.get("conditions") or [],
        "logical_operator": workflow_payload.get("logical_operator"),
    }
    entry.generated_workflow = {
        "workflow_id": workflow_id,
        "version": workflow_payload.get("version", 2),
        "risk_level": workflow_payload.get("risk_level", "LOW"),
        "required_permissions": req_perms,
        "steps": workflow_payload.get("steps") or [],
        "execution_order": workflow_payload.get("execution_order") or [],
    }
    entry.permission_status = "GRANTED" if (success and perm_granted) else ("DENIED" if not perm_granted else "PENDING")
    if success and perm_granted:
        entry.status = "PENDING"
        entry.action_summary = f"Clarified & planned {len(workflow_payload.get('steps', []))} step(s); awaiting approval."
    elif success and not perm_granted:
        entry.status = "BLOCKED"
        entry.completed_at = datetime.now(timezone.utc)
        entry.error_message = f"Insufficient permissions: {', '.join(missing_perms)}"
        entry.action_summary = "Workflow blocked due to insufficient permissions."
    entry.timeline_events = events
    try:
        db.session.commit()
        return entry
    except SQLAlchemyError:
        db.session.rollback()
        return None


def record_execution_lifecycle(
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
    """
    Update or create an AuditLog with execution, verification, and UI update events.
    """
    now = datetime.now(timezone.utc)
    normalized_status = (
        audit_status if audit_status in {"SUCCESS", "FAILED", "BLOCKED", "PENDING"} else "FAILED"
    )
    entry = _find_pending_audit_for_workflow(workflow_id, user_id)

    if entry is None:
        entry = AuditLog(
            user_id=user_id,
            workflow_id=workflow_id if workflow_id and workflow_id.startswith("WF-") else None,
            original_request=original_request or "(empty request)",
            detected_intent=detected_intent,
            generated_workflow={
                "workflow_id": workflow_id,
                "execution_id": execution_id,
                "approval": approval_info,
            },
            ip_address=_safe_ip_address(),
            timeline_events=[],
        )
        # Verify workflow_id actually exists before setting FK
        if workflow_id:
            from models import Workflow

            if Workflow.query.filter_by(workflow_id=workflow_id).first() is None:
                entry.workflow_id = None
        db.session.add(entry)

    events = list(entry.timeline_events or [])
    if execution_id:
        events.append(
            _make_event("EXECUTION_STARTED", "RUNNING", f"Started execution {execution_id}.")
        )
    for st in step_logs:
        events.append(
            _make_event(
                f"ACTION:{st.get('action', st.get('step_id'))}",
                st.get("status", "COMPLETED"),
                f"Step {st.get('step_id')} ({st.get('action', '')}) -> {st.get('status')}",
                {"count": st.get("count")} if "count" in st else None,
            )
        )

    all_verified = bool(verification_summary) and all(v.get("verified") for v in verification_summary)
    if normalized_status == "SUCCESS":
        verif_status = "VERIFIED"
        ui_status = "UPDATED"
        perm_status = "GRANTED"
        approval_status = "APPROVED" if approval_info.get("approved") else "NOT_REQUIRED"
        events.append(
            _make_event(
                "VERIFICATION",
                "COMPLETED",
                f"Verified {len(verification_summary)} step output(s).",
            )
        )
        events.append(
            _make_event(
                "UI_UPDATE",
                "COMPLETED",
                f"Dynamic UI updated with {result_count if result_count is not None else 0} verified record(s).",
            )
        )
    elif normalized_status == "BLOCKED":
        verif_status = "SKIPPED"
        ui_status = "SKIPPED"
        is_perm_err = bool(error_message and "permission" in error_message.lower())
        perm_status = "DENIED" if is_perm_err else "GRANTED"
        approval_status = "APPROVED" if approval_info.get("approved") else "PENDING"
        events.append(
            _make_event(
                "PERMISSION_OR_APPROVAL_CHECK",
                "BLOCKED",
                error_message or "Execution blocked.",
            )
        )
    else:
        verif_status = "FAILED" if (verification_summary and not all_verified) else "SKIPPED"
        ui_status = "FAILED"
        perm_status = "GRANTED"
        approval_status = "APPROVED" if approval_info.get("approved") else "PENDING"
        events.append(
            _make_event("VERIFICATION", verif_status, error_message or "Execution failed.")
        )

    events.append(
        _make_event(
            "AUDIT_COMPLETION",
            normalized_status,
            f"Audit finalized with status {normalized_status}.",
        )
    )

    gen = dict(entry.generated_workflow or {})
    gen.update({"workflow_id": workflow_id, "execution_id": execution_id, "approval": approval_info})
    entry.generated_workflow = gen
    entry.executed_actions = {"steps": step_logs, "verification": verification_summary}
    entry.permission_status = perm_status
    entry.approval_status = approval_status
    entry.execution_status = execution_status
    entry.verification_status = verif_status
    entry.ui_update_status = ui_status
    entry.result_count = result_count
    entry.status = normalized_status
    entry.error_message = error_message
    entry.action_summary = (
        f"Executed {len(step_logs)} step(s); {result_count or 0} verified result(s)."
        if normalized_status == "SUCCESS"
        else (error_message or f"Workflow {normalized_status.lower()}.")
    )
    entry.timeline_events = events
    entry.completed_at = now

    try:
        db.session.commit()
        return entry
    except SQLAlchemyError:
        db.session.rollback()
        return None


def record_clarification_audit(
    workflow_id: str,
    user_id: int,
    workflow_payload: dict,
    clarification_reply: str,
) -> AuditLog | None:
    """Update pending AuditLog when user answers a clarification prompt."""
    entry = _find_pending_audit_for_workflow(workflow_id, user_id)
    if entry is None:
        return None
    user = db.session.get(User, user_id)
    if user is None:
        return None

    events = list(entry.timeline_events or [])
    success = bool(workflow_payload.get("success"))
    req_perms = workflow_payload.get("required_permissions") or []
    user_perms = ROLE_PERMISSIONS.get(user.role, set())
    missing_perms = [p for p in req_perms if p not in user_perms]
    perm_granted = len(missing_perms) == 0

    events.append(
        _make_event(
            "CLARIFICATION_RESPONSE",
            "COMPLETED" if success else "PENDING",
            f"User clarified: {clarification_reply}",
        )
    )
    if success:
        events.append(
            _make_event(
                "PERMISSION_VALIDATION",
                "COMPLETED" if perm_granted else "BLOCKED",
                "Required permissions granted."
                if perm_granted
                else f"Insufficient permissions: {', '.join(missing_perms)}",
                {"required_permissions": req_perms, "missing_permissions": missing_perms},
            )
        )
        events.append(
            _make_event(
                "WORKFLOW_PLANNING",
                "COMPLETED" if perm_granted else "BLOCKED",
                f"Updated workflow {workflow_id} v{workflow_payload.get('version', 2)} ({len(workflow_payload.get('steps', []))} step(s)).",
            )
        )

    entry.detected_intent = workflow_payload.get("intent") or entry.detected_intent
    entry.extracted_parameters = {
        "entities": workflow_payload.get("entities") or {},
        "parameters": workflow_payload.get("parameters") or {},
        "conditions": workflow_payload.get("conditions") or [],
        "logical_operator": workflow_payload.get("logical_operator"),
    }
    entry.generated_workflow = {
        "workflow_id": workflow_id,
        "version": workflow_payload.get("version", 2),
        "risk_level": workflow_payload.get("risk_level", "LOW"),
        "required_permissions": req_perms,
        "steps": workflow_payload.get("steps") or [],
        "execution_order": workflow_payload.get("execution_order") or [],
    }
    entry.permission_status = "GRANTED" if (success and perm_granted) else ("DENIED" if not perm_granted else "PENDING")
    if success and perm_granted:
        entry.status = "PENDING"
        entry.action_summary = f"Clarified & planned {len(workflow_payload.get('steps', []))} step(s); awaiting approval."
    elif success and not perm_granted:
        entry.status = "BLOCKED"
        entry.completed_at = datetime.now(timezone.utc)
        entry.error_message = f"Insufficient permissions: {', '.join(missing_perms)}"
        entry.action_summary = "Workflow blocked due to insufficient permissions."
    entry.timeline_events = events
    try:
        db.session.commit()
        return entry
    except SQLAlchemyError:
        db.session.rollback()
        return None


def record_cancellation_audit(
    workflow_id: str,
    execution_id: str,
    user_id: int,
) -> None:
    """Append cancellation event when an execution is cancelled."""
    entry = _find_pending_audit_for_workflow(workflow_id, user_id)
    if entry is None:
        return
    now = datetime.now(timezone.utc)
    events = list(entry.timeline_events or [])
    events.append(_make_event("EXECUTION_CANCELLED", "CANCELLED", f"Execution {execution_id} cancelled by user."))
    entry.execution_status = "CANCELLED"
    entry.status = "FAILED"
    entry.error_message = "Execution cancelled by user."
    entry.action_summary = "Execution cancelled by user."
    entry.timeline_events = events
    entry.completed_at = now
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()


# ---------------------------------------------------------------------------
# RBAC-Scoped Query, Stats, Detail & CSV Export Helpers
# ---------------------------------------------------------------------------

def _scoped_audit_query(user: User):
    """
    Enforce backend RBAC on audit queries:
    - SUPER_ADMIN: system-wide audit history
    - ADMIN / regular users: only their own permitted audit records
    """
    query = AuditLog.query.join(User, AuditLog.user_id == User.id)
    if user.role != "SUPER_ADMIN":
        query = query.filter(AuditLog.user_id == user.id)
    return query


def can_view_audit_record(record: AuditLog, user: User) -> bool:
    """Verify whether `user` is authorized to view `record`."""
    if user.role == "SUPER_ADMIN":
        return True
    return record.user_id == user.id


def _apply_audit_filters(query, filters: dict):
    date_from = (filters.get("date_from") or "").strip()
    date_to = (filters.get("date_to") or "").strip()
    username = (filters.get("username") or "").strip()
    workflow_id = (filters.get("workflow_id") or "").strip()
    intent = (filters.get("intent") or "").strip()
    status = (filters.get("status") or "").strip().upper()
    approval_status = (filters.get("approval_status") or "").strip().upper()
    execution_status = (filters.get("execution_status") or "").strip().upper()
    search = (filters.get("search") or "").strip()

    if date_from:
        try:
            dt_from = datetime.combine(datetime.fromisoformat(date_from).date(), time.min, tzinfo=timezone.utc)
            query = query.filter(AuditLog.created_at >= dt_from)
        except ValueError:
            pass
    if date_to:
        try:
            dt_to = datetime.combine(datetime.fromisoformat(date_to).date(), time.max, tzinfo=timezone.utc)
            query = query.filter(AuditLog.created_at <= dt_to)
        except ValueError:
            pass
    if username:
        term = f"%{username}%"
        query = query.filter(or_(User.name.ilike(term), User.email.ilike(term)))
    if workflow_id:
        query = query.filter(AuditLog.workflow_id.ilike(f"%{workflow_id}%"))
    if intent:
        query = query.filter(AuditLog.detected_intent == intent.upper())
    if status:
        query = query.filter(AuditLog.status == status)
    if approval_status:
        query = query.filter(AuditLog.approval_status == approval_status)
    if execution_status:
        query = query.filter(AuditLog.execution_status == execution_status)
    if search:
        term = f"%{search}%"
        query = query.filter(
            or_(
                AuditLog.original_request.ilike(term),
                AuditLog.detected_intent.ilike(term),
                AuditLog.workflow_id.ilike(term),
                AuditLog.action_summary.ilike(term),
                AuditLog.audit_uuid.ilike(term),
            )
        )
    return query


def serialize_audit_log(record: AuditLog, include_details: bool = False) -> dict:
    """Serialize an AuditLog record without exposing sensitive secrets/credentials."""
    data = {
        "id": record.id,
        "audit_uuid": record.audit_uuid,
        "user_id": record.user_id,
        "user_name": record.user.name if record.user else None,
        "user_email": record.user.email if record.user else None,
        "user_role": record.user.role if record.user else None,
        "workflow_id": record.workflow_id,
        "original_instruction": record.original_request,
        "detected_intent": record.detected_intent,
        "permission_status": record.permission_status,
        "approval_status": record.approval_status,
        "execution_status": record.execution_status,
        "verification_status": record.verification_status,
        "ui_update_status": record.ui_update_status,
        "action_summary": record.action_summary,
        "result_count": record.result_count,
        "status": record.status,
        "error_message": record.error_message,
        "ip_address": record.ip_address,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "completed_at": record.completed_at.isoformat() if record.completed_at else None,
    }
    if include_details:
        data.update(
            {
                "extracted_parameters": record.extracted_parameters or {},
                "generated_workflow": record.generated_workflow or {},
                "executed_actions": record.executed_actions or {},
                "timeline_events": record.timeline_events or [],
            }
        )
    return data


def list_audit_logs(
    user: User,
    filters: dict | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    per_page: int = 15,
):
    """Return paginated, filtered, sorted AuditLog records authorized for `user`."""
    query = _scoped_audit_query(user)
    if filters:
        query = _apply_audit_filters(query, filters)

    sort_map = {
        "created_at": AuditLog.created_at,
        "status": AuditLog.status,
        "detected_intent": AuditLog.detected_intent,
        "approval_status": AuditLog.approval_status,
        "execution_status": AuditLog.execution_status,
    }
    sort_col = sort_map.get(sort_by, AuditLog.created_at)
    order_expr = sort_col.asc() if sort_dir == "asc" else sort_col.desc()

    return query.order_by(order_expr, AuditLog.id.desc()).paginate(
        page=max(1, page),
        per_page=max(1, min(per_page, 100)),
        error_out=False,
    )


def get_audit_stats(user: User) -> dict:
    """Compute real audit trail dashboard metrics from the database."""
    base = _scoped_audit_query(user)
    total_events = base.count()
    successful_workflows = base.filter(AuditLog.status == "SUCCESS").count()
    failed_workflows = base.filter(AuditLog.status == "FAILED").count()
    blocked_workflows = base.filter(AuditLog.status == "BLOCKED").count()
    pending_approvals = base.filter(AuditLog.approval_status == "PENDING", AuditLog.status == "PENDING").count()

    recent = base.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(5).all()
    distinct_intents = [
        r[0]
        for r in base.with_entities(AuditLog.detected_intent)
        .filter(AuditLog.detected_intent.isnot(None))
        .distinct()
        .order_by(AuditLog.detected_intent.asc())
        .all()
    ]

    return {
        "total_events": total_events,
        "successful_workflows": successful_workflows,
        "failed_workflows": failed_workflows,
        "blocked_workflows": blocked_workflows,
        "pending_approvals": pending_approvals,
        "recent_activities": [serialize_audit_log(r, include_details=False) for r in recent],
        "available_intents": distinct_intents,
    }


def _safe_csv_cell(value) -> str:
    """Neutralize spreadsheet formula injection while preserving plain text."""
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in ("=", "+", "-", "@"):
        return "'" + text
    return text


def export_audit_csv(user: User, filters: dict | None = None) -> str:
    """Generate a filtered CSV export string of authorized audit records."""
    query = _scoped_audit_query(user)
    if filters:
        query = _apply_audit_filters(query, filters)
    rows = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(1000).all()

    buf = io.StringIO()
    fieldnames = [
        "audit_uuid",
        "timestamp",
        "user_name",
        "user_email",
        "workflow_id",
        "original_instruction",
        "detected_intent",
        "permission_status",
        "approval_status",
        "execution_status",
        "verification_status",
        "status",
        "result_count",
        "action_summary",
        "error_message",
    ]
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for r in rows:
        item = serialize_audit_log(r, include_details=False)
        writer.writerow(
            {
                "audit_uuid": _safe_csv_cell(item["audit_uuid"]),
                "timestamp": _safe_csv_cell(item["created_at"]),
                "user_name": _safe_csv_cell(item["user_name"]),
                "user_email": _safe_csv_cell(item["user_email"]),
                "workflow_id": _safe_csv_cell(item["workflow_id"] or ""),
                "original_instruction": _safe_csv_cell(item["original_instruction"]),
                "detected_intent": _safe_csv_cell(item["detected_intent"] or ""),
                "permission_status": _safe_csv_cell(item["permission_status"]),
                "approval_status": _safe_csv_cell(item["approval_status"]),
                "execution_status": _safe_csv_cell(item["execution_status"]),
                "verification_status": _safe_csv_cell(item["verification_status"]),
                "status": _safe_csv_cell(item["status"]),
                "result_count": item["result_count"] if item["result_count"] is not None else "",
                "action_summary": _safe_csv_cell(item["action_summary"] or ""),
                "error_message": _safe_csv_cell(item["error_message"] or ""),
            }
        )
    return buf.getvalue()
