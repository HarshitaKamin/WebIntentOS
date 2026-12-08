"""
services/workflow_executor.py — Controlled lifecycle coordinator for approving,
executing, verifying, cancelling, and auditing workflows.
"""

from datetime import datetime, timezone

from models import User, Workflow, WorkflowExecution, db
from services.action_executor import UnsupportedActionError, execute_registered_action
from services.audit_service import record_approval_decision, record_cancellation_audit
from services.execution_context import ExecutionContext
from services.execution_logger import record_execution_audit
from services.execution_monitor import (
    create_execution_record,
    finalize_execution,
    is_execution_cancelled,
    serialize_execution,
    update_step_status,
)
from services.execution_validator import validate_before_execution
from services.recovery_engine import analyze_execution_failure, sanitize_error_message
from services.result_verifier import verify_step_result


def approve_workflow(
    workflow_id: str,
    user: User,
    confirm: bool = True,
    confirm_destructive: bool = False,
) -> tuple[dict, int]:
    """
    Bind explicit user approval to a specific workflow version.
    """
    record = Workflow.query.filter_by(workflow_id=workflow_id).first()
    if record is None:
        return {"success": False, "error": "Workflow not found."}, 404
    if record.user_id != user.id:
        return {"success": False, "error": "Access denied: workflow belongs to another user."}, 403
    if record.status in {"INVALID", "NEEDS_CLARIFICATION"}:
        return {"success": False, "error": "Invalid or incomplete workflow cannot be approved."}, 400

    if record.risk_level in {"HIGH", "CRITICAL"} and not confirm:
        return {
            "success": False,
            "error": f"{record.risk_level}-risk workflow requires explicit confirmation.",
        }, 400
    if record.risk_level == "CRITICAL" and not confirm_destructive:
        return {
            "success": False,
            "error": "CRITICAL destructive workflow requires explicit destructive confirmation.",
        }, 400

    if record.status == "APPROVED" and record.approved_by_user_id == user.id:
        return {
            "success": True,
            "workflow_id": record.workflow_id,
            "status": record.status,
            "version": record.version,
            "message": "Workflow is already approved.",
        }, 200

    record.status = "APPROVED"
    record.approved_by_user_id = user.id
    record.approved_at = datetime.now(timezone.utc)
    db.session.commit()
    record_approval_decision(record.workflow_id, user, approved=True)

    return {
        "success": True,
        "workflow_id": record.workflow_id,
        "status": record.status,
        "version": record.version,
        "approved_by": user.email,
        "approved_at": record.approved_at.isoformat(),
        "message": "Workflow approved and ready for execution.",
    }, 200


def reject_workflow(
    workflow_id: str,
    user: User,
    reason: str | None = None,
) -> tuple[dict, int]:
    """Reject a planned workflow and record the decision in the audit trail."""
    record = Workflow.query.filter_by(workflow_id=workflow_id).first()
    if record is None:
        return {"success": False, "error": "Workflow not found."}, 404
    if record.user_id != user.id:
        return {"success": False, "error": "Access denied: workflow belongs to another user."}, 403
    if record.status == "EXECUTED":
        return {"success": False, "error": "Already executed workflows cannot be rejected."}, 400

    record.status = "REJECTED"
    db.session.commit()
    audit = record_approval_decision(record.workflow_id, user, approved=False, reason=reason)

    return {
        "success": True,
        "workflow_id": record.workflow_id,
        "status": record.status,
        "audit_id": audit.id if audit else None,
        "message": "Workflow rejected and recorded in audit trail.",
    }, 200


def execute_workflow(
    workflow_id: str,
    user: User,
    idempotency_key: str | None = None,
    step_runner=None,
) -> tuple[dict, int]:
    """
    Execute an approved workflow step-by-step in DAG order, verify results,
    persist execution state, and write an AuditLog entry.
    """
    record = Workflow.query.filter_by(workflow_id=workflow_id).first()
    if record is None:
        return {"success": False, "error": "Workflow not found."}, 404

    if record.user_id != user.id:
        record_execution_audit(
            user_id=user.id,
            original_request=record.original_request,
            detected_intent=record.intent_name,
            workflow_id=record.workflow_id,
            execution_id=None,
            approval_info={"approved": False, "reason": "Ownership mismatch"},
            step_logs=[],
            verification_summary=[],
            audit_status="BLOCKED",
            error_message="Access denied: workflow belongs to a different user.",
        )
        return {"success": False, "status": "BLOCKED", "error": "Access denied: workflow belongs to a different user."}, 403

    # Idempotency check: explicit idempotency key or duplicate submission on already-completed workflow
    if idempotency_key:
        existing_key_exec = WorkflowExecution.query.filter_by(
            workflow_id=record.workflow_id,
            user_id=user.id,
            idempotency_key=idempotency_key,
        ).first()
        if existing_key_exec is not None:
            payload = serialize_execution(existing_key_exec, include_steps=True)
            payload.update({"success": existing_key_exec.status == "COMPLETED", "duplicate_prevented": True})
            return payload, 200

    running_exec = WorkflowExecution.query.filter_by(
        workflow_id=record.workflow_id,
        user_id=user.id,
        status="RUNNING",
    ).first()
    if running_exec is not None:
        return {
            "success": False,
            "status": "BLOCKED",
            "error": "An execution for this workflow is already in progress.",
            "execution_id": running_exec.execution_id,
        }, 409

    if record.status == "EXECUTED":
        existing_done = (
            WorkflowExecution.query.filter_by(
                workflow_id=record.workflow_id,
                user_id=user.id,
                status="COMPLETED",
            )
            .order_by(WorkflowExecution.created_at.desc())
            .first()
        )
        if existing_done is not None:
            payload = serialize_execution(existing_done, include_steps=True)
            payload.update(
                {
                    "success": True,
                    "duplicate_prevented": True,
                    "message": "Duplicate execution prevented: returning completed execution.",
                    "final_results": (existing_done.execution_summary or {}).get("final_results"),
                }
            )
            return payload, 200

    # Pre-execution validation (ownership, approval, permissions, DAG)
    pre_check = validate_before_execution(record, user)
    approval_info = {
        "approved": record.status in {"APPROVED", "EXECUTED", "FAILED"},
        "approved_by_user_id": record.approved_by_user_id,
        "approved_at": record.approved_at.isoformat() if record.approved_at else None,
        "workflow_version": record.version,
    }

    if not pre_check["allowed"]:
        safe_err = sanitize_error_message(pre_check["error"])
        failure_analysis = analyze_execution_failure(
            [],
            safe_err,
            "BLOCKED",
            missing_permissions=pre_check["missing_permissions"],
            intent_name=record.intent_name,
        )
        record_execution_audit(
            user_id=user.id,
            original_request=record.original_request,
            detected_intent=record.intent_name,
            workflow_id=record.workflow_id,
            execution_id=None,
            approval_info=approval_info,
            step_logs=[],
            verification_summary=[],
            audit_status="BLOCKED",
            error_message=safe_err,
        )
        return {
            "success": False,
            "workflow_id": record.workflow_id,
            "status": "BLOCKED",
            "error": failure_analysis["friendly_message"],
            "missing_permissions": pre_check["missing_permissions"],
            "failure_analysis": failure_analysis,
        }, pre_check["http_status"]

    wf_json = record.workflow_json or {}
    steps = wf_json.get("steps") or []
    execution_order = wf_json.get("execution_order") or [s["step_id"] for s in steps]
    step_map = {s["step_id"]: s for s in steps}

    execution = create_execution_record(
        workflow_id=record.workflow_id,
        user_id=user.id,
        steps=steps,
        execution_order=execution_order,
        idempotency_key=idempotency_key,
    )
    context = ExecutionContext(execution.execution_id, user.id, wf_json)
    runner = step_runner or execute_registered_action

    failed_steps: set[str] = set()
    blocked_encountered = False
    completed_count = 0
    step_audit_logs: list[dict] = []
    verification_logs: list[dict] = []
    completed_step_cache: dict[str, dict] = {}
    execution_error: str | None = None

    for step_id in execution_order:
        if is_execution_cancelled(execution.execution_id):
            update_step_status(
                execution.execution_id,
                step_id,
                "SKIPPED",
                error_message="Skipped because execution was cancelled.",
            )
            step_audit_logs.append({"step_id": step_id, "status": "SKIPPED"})
            continue

        step_def = step_map[step_id]
        action_name = step_def.get("action", "")
        deps = step_def.get("depends_on") or []

        # Skip if any upstream dependency failed or was skipped/blocked
        if any(dep in failed_steps for dep in deps):
            failed_steps.add(step_id)
            update_step_status(
                execution.execution_id,
                step_id,
                "SKIPPED",
                error_message="Skipped due to failed upstream dependency.",
            )
            step_audit_logs.append({"step_id": step_id, "action": action_name, "status": "SKIPPED"})
            continue

        update_step_status(execution.execution_id, step_id, "RUNNING")

        try:
            output_key, output_value = runner(action_name, step_def, context)
            verification = verify_step_result(step_def, output_key, output_value, context)
            verification_logs.append({"step_id": step_id, "action": action_name, **verification})

            if not verification["verified"]:
                raise ValueError(verification["message"])

            context.set_step_output(step_id, output_key, output_value)
            completed_step_cache[step_id] = {"key": output_key, "value": output_value}
            out_count = (
                len(output_value)
                if isinstance(output_value, list)
                else (len(output_value.get("rows", [])) if isinstance(output_value, dict) and "rows" in output_value else 1)
            )
            update_step_status(
                execution.execution_id,
                step_id,
                "COMPLETED",
                output_summary={
                    "output_key": output_key,
                    "count": out_count,
                    "verified": True,
                    "verification_message": verification["message"],
                },
            )
            completed_count += 1
            step_audit_logs.append(
                {
                    "step_id": step_id,
                    "action": action_name,
                    "status": "COMPLETED",
                    "count": out_count,
                }
            )

        except UnsupportedActionError as exc:
            blocked_encountered = True
            failed_steps.add(step_id)
            execution_error = sanitize_error_message(str(exc))
            update_step_status(
                execution.execution_id,
                step_id,
                "BLOCKED",
                error_message=execution_error,
            )
            step_audit_logs.append(
                {"step_id": step_id, "action": action_name, "status": "BLOCKED", "error": execution_error}
            )

        except Exception as exc:
            failed_steps.add(step_id)
            execution_error = sanitize_error_message(str(exc))
            update_step_status(
                execution.execution_id,
                step_id,
                "FAILED",
                error_message=execution_error,
            )
            step_audit_logs.append(
                {"step_id": step_id, "action": action_name, "status": "FAILED", "error": execution_error}
            )

    # Extract final formatted payload for UI display
    final_results = _extract_final_ui_results(context, execution_order)
    final_results["intent"] = record.intent_name
    final_results["ui_component"] = _resolve_ui_component(record.intent_name, final_results)

    if is_execution_cancelled(execution.execution_id):
        final_status = "CANCELLED"
        audit_status = "FAILED"
    elif blocked_encountered:
        final_status = "BLOCKED"
        audit_status = "BLOCKED"
    elif failed_steps:
        final_status = "PARTIALLY_COMPLETED" if completed_count > 0 else "FAILED"
        audit_status = "FAILED"
        record.status = "FAILED"
    else:
        final_status = "COMPLETED"
        audit_status = "SUCCESS"
        record.status = "EXECUTED"

    summary = {
        "total_steps": len(execution_order),
        "completed_steps": completed_count,
        "failed_steps": len(failed_steps),
        "verified": audit_status == "SUCCESS",
        "result_count": final_results.get("total_count", 0) if final_results else 0,
        "final_results": final_results,
    }
    failure_analysis = None
    if audit_status != "SUCCESS":
        serialized_steps = serialize_execution(execution, include_steps=True).get("steps", [])
        failure_analysis = analyze_execution_failure(
            serialized_steps,
            execution_error,
            final_status,
            intent_name=record.intent_name,
        )
        summary["failure_analysis"] = failure_analysis
        if final_status in {"FAILED", "PARTIALLY_COMPLETED"} and completed_step_cache:
            summary["_step_outputs"] = completed_step_cache

    final_results["verified"] = audit_status == "SUCCESS"
    finalize_execution(execution, final_status, summary=summary, error_message=execution_error)
    db.session.commit()

    audit_entry = record_execution_audit(
        user_id=user.id,
        original_request=record.original_request,
        detected_intent=record.intent_name,
        workflow_id=record.workflow_id,
        execution_id=execution.execution_id,
        approval_info=approval_info,
        step_logs=step_audit_logs,
        verification_summary=verification_logs,
        audit_status=audit_status,
        execution_status=final_status,
        result_count=summary["result_count"],
        error_message=execution_error,
    )

    response = serialize_execution(execution, include_steps=True)
    response["success"] = final_status == "COMPLETED"
    response["final_results"] = final_results
    response["verification"] = verification_logs
    response["audit_id"] = audit_entry.id if audit_entry else None
    if failure_analysis is not None:
        response["failure_analysis"] = failure_analysis
        response["error"] = failure_analysis["friendly_message"]
    http_code = 200 if final_status == "COMPLETED" else (403 if final_status == "BLOCKED" else 500)
    return response, http_code


def _resolve_ui_component(intent_name: str, final_results: dict) -> str:
    """Map verified execution output and intent to the frontend UI component."""
    rtype = final_results.get("result_type", "table")
    if rtype == "student_profile":
        return "student_profile"
    if rtype == "navigation":
        return "navigation"
    if "format" in final_results and final_results["format"] in {"pdf", "csv"}:
        return "report_preview"
    if intent_name in {"GENERATE_STUDENT_REPORT", "GENERATE_MARKS_REPORT", "GENERATE_ATTENDANCE_REPORT"}:
        return "report_preview"
    if intent_name == "VIEW_SEMESTER_PERFORMANCE":
        return "semester_performance_table"
    if intent_name == "COMPARE_ATTENDANCE_AND_MARKS":
        return "comparison_table"
    if intent_name in {"FILTER_ATTENDANCE", "FIND_LOW_ATTENDANCE", "VIEW_STUDENT_ATTENDANCE"}:
        # Multi-condition attendance + marks combines into student_table/attendance_table
        rows = final_results.get("rows") or []
        if rows and "average_marks" in rows[0] and "attendance_percentage" in rows[0]:
            return "student_table"
        return "attendance_table"
    if intent_name in {"FILTER_MARKS", "VIEW_STUDENT_MARKS"}:
        return "marks_table"
    if intent_name in {"SEARCH_SUBJECTS", "VIEW_SUBJECT"}:
        return "subject_table"
    return "student_table"


def _extract_final_ui_results(context: ExecutionContext, execution_order: list[str]) -> dict:
    """Resolve the final structured results payload from execution context."""
    for key in ("ui_result_payload", "pdf_artifact", "csv_artifact", "navigation_target"):
        val = context.get_output(key)
        if isinstance(val, dict):
            result = dict(val)
            if "total_count" not in result and "row_count" in result:
                result["total_count"] = result["row_count"]
            return result

    # Walk backwards to find last list/dict output
    for step_id in reversed(execution_order):
        item = context.get_step_output(step_id)
        if item is None:
            continue
        _k, val = item
        if isinstance(val, dict):
            return val
        if isinstance(val, list):
            return {"result_type": "table", "rows": val, "total_count": len(val)}

    return {"result_type": "table", "rows": [], "total_count": 0}


def cancel_execution(execution_id: str, user_id: int) -> tuple[dict, int]:
    """Cancel a pending/running execution owned by `user_id`."""
    rec = WorkflowExecution.query.filter_by(execution_id=execution_id).first()
    if rec is None:
        return {"success": False, "error": "Execution not found."}, 404
    if rec.user_id != user_id:
        return {"success": False, "error": "Access denied for this execution."}, 403
    if rec.status in {"COMPLETED", "FAILED", "BLOCKED", "CANCELLED"}:
        return {
            "success": False,
            "error": f"Execution in status '{rec.status}' cannot be cancelled.",
        }, 400

    rec.status = "CANCELLED"
    rec.completed_at = datetime.now(timezone.utc)
    rec.error_message = "Cancelled by user."
    db.session.commit()
    record_cancellation_audit(rec.workflow_id, rec.execution_id, user_id)

    return {
        "success": True,
        "execution_id": rec.execution_id,
        "status": rec.status,
        "message": "Execution cancelled.",
    }, 200


def retry_execution(
    execution_id: str,
    user: User,
    idempotency_key: str | None = None,
    step_runner=None,
) -> tuple[dict, int]:
    """
    Retry failed/skipped steps of a failed workflow execution while preserving
    the original workflow, original execution record, and immutable audit history.
    Prevents duplicate retries once completed.
    """
    orig_exec = WorkflowExecution.query.filter_by(execution_id=execution_id).first()
    if orig_exec is None:
        return {"success": False, "error": "Execution not found."}, 404
    if orig_exec.user_id != user.id:
        return {"success": False, "error": "Access denied for this execution."}, 403

    record = Workflow.query.filter_by(workflow_id=orig_exec.workflow_id).first()
    if record is None:
        return {"success": False, "error": "Associated workflow not found."}, 404

    # Prevent duplicate retries if workflow already completed or idempotency key matched
    if idempotency_key:
        existing_key = WorkflowExecution.query.filter_by(
            workflow_id=record.workflow_id,
            user_id=user.id,
            idempotency_key=idempotency_key,
        ).first()
        if existing_key is not None:
            payload = serialize_execution(existing_key, include_steps=True)
            payload.update(
                {
                    "success": existing_key.status == "COMPLETED",
                    "duplicate_prevented": True,
                    "final_results": (existing_key.execution_summary or {}).get("final_results"),
                }
            )
            return payload, 200

    running_exec = WorkflowExecution.query.filter_by(
        workflow_id=record.workflow_id,
        user_id=user.id,
        status="RUNNING",
    ).first()
    if running_exec is not None:
        return {
            "success": False,
            "status": "BLOCKED",
            "error": "An execution for this workflow is already in progress.",
            "execution_id": running_exec.execution_id,
        }, 409

    existing_completed = (
        WorkflowExecution.query.filter_by(
            workflow_id=record.workflow_id,
            user_id=user.id,
            status="COMPLETED",
        )
        .order_by(WorkflowExecution.created_at.desc())
        .first()
    )
    if orig_exec.status == "COMPLETED" or existing_completed is not None:
        target = existing_completed or orig_exec
        payload = serialize_execution(target, include_steps=True)
        payload.update(
            {
                "success": True,
                "duplicate_prevented": True,
                "message": "Duplicate retry prevented: workflow has already completed successfully.",
                "final_results": (target.execution_summary or {}).get("final_results"),
            }
        )
        return payload, 200

    if orig_exec.status not in {"FAILED", "PARTIALLY_COMPLETED"}:
        return {
            "success": False,
            "status": orig_exec.status,
            "error": f"Execution in status '{orig_exec.status}' cannot be retried automatically.",
        }, 400

    pre_check = validate_before_execution(record, user)
    approval_info = {
        "approved": record.status in {"APPROVED", "EXECUTED", "FAILED"},
        "approved_by_user_id": record.approved_by_user_id,
        "approved_at": record.approved_at.isoformat() if record.approved_at else None,
        "workflow_version": record.version,
        "retry_of_execution_id": orig_exec.execution_id,
    }
    if not pre_check["allowed"]:
        return {
            "success": False,
            "workflow_id": record.workflow_id,
            "status": "BLOCKED",
            "error": sanitize_error_message(pre_check["error"]),
            "missing_permissions": pre_check["missing_permissions"],
        }, pre_check["http_status"]

    wf_json = record.workflow_json or {}
    steps = wf_json.get("steps") or []
    execution_order = wf_json.get("execution_order") or [s["step_id"] for s in steps]
    step_map = {s["step_id"]: s for s in steps}

    # Determine which upstream steps already succeeded in orig_exec
    orig_step_status = {st.step_id: st.status for st in orig_exec.steps}
    cached_outputs = (orig_exec.execution_summary or {}).get("_step_outputs") or {}
    reusable_steps: set[str] = {
        sid
        for sid, st in orig_step_status.items()
        if st == "COMPLETED" and sid in cached_outputs
    }

    retry_exec = create_execution_record(
        workflow_id=record.workflow_id,
        user_id=user.id,
        steps=steps,
        execution_order=execution_order,
        idempotency_key=idempotency_key,
    )
    context = ExecutionContext(retry_exec.execution_id, user.id, wf_json)
    runner = step_runner or execute_registered_action

    failed_steps: set[str] = set()
    blocked_encountered = False
    completed_count = 0
    step_audit_logs: list[dict] = []
    verification_logs: list[dict] = []
    completed_step_cache: dict[str, dict] = {}
    resumed_from_step: str | None = None
    execution_error: str | None = None

    for step_id in execution_order:
        step_def = step_map[step_id]
        action_name = step_def.get("action", "")
        deps = step_def.get("depends_on") or []

        # Reuse cached output for steps that already succeeded in the original run
        if step_id in reusable_steps and not any(dep in failed_steps for dep in deps):
            cached = cached_outputs[step_id]
            context.set_step_output(step_id, cached["key"], cached["value"])
            completed_step_cache[step_id] = cached
            update_step_status(
                retry_exec.execution_id,
                step_id,
                "COMPLETED",
                output_summary={
                    "output_key": cached["key"],
                    "reused_from": orig_exec.execution_id,
                    "verified": True,
                    "verification_message": f"Reused verified output from {orig_exec.execution_id}.",
                },
            )
            completed_count += 1
            step_audit_logs.append(
                {
                    "step_id": step_id,
                    "action": action_name,
                    "status": "COMPLETED",
                    "reused_from": orig_exec.execution_id,
                }
            )
            continue

        if resumed_from_step is None:
            resumed_from_step = step_id

        if any(dep in failed_steps for dep in deps):
            failed_steps.add(step_id)
            update_step_status(
                retry_exec.execution_id,
                step_id,
                "SKIPPED",
                error_message="Skipped due to failed upstream dependency.",
            )
            step_audit_logs.append({"step_id": step_id, "action": action_name, "status": "SKIPPED"})
            continue

        update_step_status(retry_exec.execution_id, step_id, "RUNNING")
        try:
            output_key, output_value = runner(action_name, step_def, context)
            verification = verify_step_result(step_def, output_key, output_value, context)
            verification_logs.append({"step_id": step_id, "action": action_name, **verification})

            if not verification["verified"]:
                raise ValueError(verification["message"])

            context.set_step_output(step_id, output_key, output_value)
            completed_step_cache[step_id] = {"key": output_key, "value": output_value}
            out_count = (
                len(output_value)
                if isinstance(output_value, list)
                else (len(output_value.get("rows", [])) if isinstance(output_value, dict) and "rows" in output_value else 1)
            )
            update_step_status(
                retry_exec.execution_id,
                step_id,
                "COMPLETED",
                output_summary={
                    "output_key": output_key,
                    "count": out_count,
                    "verified": True,
                    "verification_message": verification["message"],
                },
            )
            completed_count += 1
            step_audit_logs.append(
                {
                    "step_id": step_id,
                    "action": action_name,
                    "status": "COMPLETED",
                    "count": out_count,
                    "retried": True,
                }
            )
        except UnsupportedActionError as exc:
            blocked_encountered = True
            failed_steps.add(step_id)
            execution_error = sanitize_error_message(str(exc))
            update_step_status(retry_exec.execution_id, step_id, "BLOCKED", error_message=execution_error)
            step_audit_logs.append(
                {"step_id": step_id, "action": action_name, "status": "BLOCKED", "error": execution_error}
            )
        except Exception as exc:
            failed_steps.add(step_id)
            execution_error = sanitize_error_message(str(exc))
            update_step_status(retry_exec.execution_id, step_id, "FAILED", error_message=execution_error)
            step_audit_logs.append(
                {"step_id": step_id, "action": action_name, "status": "FAILED", "error": execution_error}
            )

    final_results = _extract_final_ui_results(context, execution_order)
    final_results["intent"] = record.intent_name
    final_results["ui_component"] = _resolve_ui_component(record.intent_name, final_results)

    if blocked_encountered:
        final_status = "BLOCKED"
        audit_status = "BLOCKED"
    elif failed_steps:
        final_status = "PARTIALLY_COMPLETED" if completed_count > 0 else "FAILED"
        audit_status = "FAILED"
        record.status = "FAILED"
    else:
        final_status = "COMPLETED"
        audit_status = "SUCCESS"
        record.status = "EXECUTED"

    summary = {
        "total_steps": len(execution_order),
        "completed_steps": completed_count,
        "failed_steps": len(failed_steps),
        "verified": audit_status == "SUCCESS",
        "retry_of_execution_id": orig_exec.execution_id,
        "resumed_from_step": resumed_from_step,
        "reused_steps": sorted(reusable_steps),
        "result_count": final_results.get("total_count", 0) if final_results else 0,
        "final_results": final_results,
    }
    failure_analysis = None
    if audit_status != "SUCCESS":
        serialized_steps = serialize_execution(retry_exec, include_steps=True).get("steps", [])
        failure_analysis = analyze_execution_failure(
            serialized_steps,
            execution_error,
            final_status,
            intent_name=record.intent_name,
        )
        summary["failure_analysis"] = failure_analysis
        if final_status in {"FAILED", "PARTIALLY_COMPLETED"} and completed_step_cache:
            summary["_step_outputs"] = completed_step_cache

    final_results["verified"] = audit_status == "SUCCESS"
    finalize_execution(retry_exec, final_status, summary=summary, error_message=execution_error)
    db.session.commit()

    audit_entry = record_execution_audit(
        user_id=user.id,
        original_request=record.original_request,
        detected_intent=record.intent_name,
        workflow_id=record.workflow_id,
        execution_id=retry_exec.execution_id,
        approval_info=approval_info,
        step_logs=step_audit_logs,
        verification_summary=verification_logs,
        audit_status=audit_status,
        execution_status=final_status,
        result_count=summary["result_count"],
        error_message=execution_error,
    )

    response = serialize_execution(retry_exec, include_steps=True)
    response["success"] = final_status == "COMPLETED"
    response["retry_of_execution_id"] = orig_exec.execution_id
    response["resumed_from_step"] = resumed_from_step
    response["reused_steps"] = sorted(reusable_steps)
    response["final_results"] = final_results
    response["verification"] = verification_logs
    response["audit_id"] = audit_entry.id if audit_entry else None
    if failure_analysis is not None:
        response["failure_analysis"] = failure_analysis
        response["error"] = failure_analysis["friendly_message"]
    http_code = 200 if final_status == "COMPLETED" else (403 if final_status == "BLOCKED" else 500)
    return response, http_code
