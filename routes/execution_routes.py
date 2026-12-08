"""
routes/execution_routes.py — Authenticated REST APIs for workflow approval,
execution, step monitoring, cancellation, and execution history.
"""

import csv
import io
from flask import Blueprint, Response, g, jsonify, request
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from models import WorkflowExecution
from routes import admin_required, login_required
from services.execution_monitor import serialize_execution
from services.workflow_executor import (
    approve_workflow,
    cancel_execution,
    execute_workflow,
    reject_workflow,
    retry_execution,
)

execution_bp = Blueprint("execution_api", __name__, url_prefix="/api/workflow")


@execution_bp.route("/approve/<string:workflow_id>", methods=["POST"])
@login_required
@admin_required
def api_approve_workflow(workflow_id: str):
    """Approve a planned workflow bound to the authenticated user."""
    payload = request.get_json(silent=True)
    if payload is not None and not isinstance(payload, dict):
        return jsonify({"success": False, "error": "Invalid JSON body."}), 400
    payload = payload or {}

    confirm = bool(payload.get("confirm", True))
    confirm_destructive = bool(payload.get("confirm_destructive", False))

    try:
        result, code = approve_workflow(
            workflow_id=workflow_id,
            user=g.current_user,
            confirm=confirm,
            confirm_destructive=confirm_destructive,
        )
        return jsonify(result), code
    except Exception:
        return jsonify({"success": False, "error": "Unable to approve workflow."}), 500


@execution_bp.route("/reject/<string:workflow_id>", methods=["POST"])
@login_required
@admin_required
def api_reject_workflow(workflow_id: str):
    """Reject a planned workflow and record the rejection in AuditLog."""
    payload = request.get_json(silent=True) or {}
    reason = (payload.get("reason") or "").strip() or None
    try:
        result, code = reject_workflow(
            workflow_id=workflow_id,
            user=g.current_user,
            reason=reason,
        )
        return jsonify(result), code
    except Exception:
        return jsonify({"success": False, "error": "Unable to reject workflow."}), 500


@execution_bp.route("/execute/<string:workflow_id>", methods=["POST"])
@login_required
@admin_required
def api_execute_workflow(workflow_id: str):
    """Execute an approved workflow plan against the real database."""
    payload = request.get_json(silent=True)
    if payload is not None and not isinstance(payload, dict):
        return jsonify({"success": False, "error": "Invalid JSON body."}), 400
    payload = payload or {}

    idempotency_key = payload.get("idempotency_key")
    if idempotency_key is not None:
        idempotency_key = str(idempotency_key).strip()[:128] or None

    try:
        result, code = execute_workflow(
            workflow_id=workflow_id,
            user=g.current_user,
            idempotency_key=idempotency_key,
        )
        return jsonify(result), code
    except Exception:
        return jsonify(
            {
                "success": False,
                "status": "FAILED",
                "error": "Unexpected error while executing workflow.",
            }
        ), 500


@execution_bp.route("/execution/<string:execution_id>", methods=["GET"])
@login_required
@admin_required
def api_get_execution(execution_id: str):
    """Fetch execution details and step summary owned by the current user."""
    rec = WorkflowExecution.query.filter_by(execution_id=execution_id).first()
    if rec is None:
        return jsonify({"error": "Execution not found."}), 404
    if rec.user_id != g.current_user.id:
        return jsonify({"error": "Access denied for this execution."}), 403

    return jsonify(serialize_execution(rec, include_steps=True)), 200


@execution_bp.route("/execution/<string:execution_id>/steps", methods=["GET"])
@login_required
@admin_required
def api_get_execution_steps(execution_id: str):
    """Fetch ordered step statuses for an execution owned by the current user."""
    rec = WorkflowExecution.query.filter_by(execution_id=execution_id).first()
    if rec is None:
        return jsonify({"error": "Execution not found."}), 404
    if rec.user_id != g.current_user.id:
        return jsonify({"error": "Access denied for this execution."}), 403

    data = serialize_execution(rec, include_steps=True)
    wf_rec = rec.workflow
    summary = data.get("execution_summary") or {}
    exec_st = data["status"]
    pipeline_stages = [
        {"key": "intent_detection", "label": "Intent Detection", "status": "SUCCESS"},
        {"key": "entity_extraction", "label": "Entity Extraction", "status": "SUCCESS"},
        {
            "key": "permission_validation",
            "label": "Permission Validation",
            "status": "BLOCKED" if exec_st == "BLOCKED" else "SUCCESS",
        },
        {"key": "workflow_planning", "label": "Workflow Planning", "status": "SUCCESS"},
        {
            "key": "approval",
            "label": "Approval",
            "status": "SUCCESS" if (wf_rec and wf_rec.approved_by_user_id) else "BLOCKED",
        },
        {
            "key": "execution",
            "label": "Execution",
            "status": (
                "SUCCESS"
                if exec_st == "COMPLETED"
                else ("RUNNING" if exec_st == "RUNNING" else ("BLOCKED" if exec_st == "BLOCKED" else "FAILED"))
            ),
        },
        {
            "key": "verification",
            "label": "Verification",
            "status": "SUCCESS" if summary.get("verified") else ("PENDING" if exec_st == "RUNNING" else "FAILED"),
        },
        {
            "key": "ui_update",
            "label": "UI Update",
            "status": "SUCCESS" if summary.get("verified") else ("PENDING" if exec_st == "RUNNING" else "FAILED"),
        },
        {
            "key": "audit_recording",
            "label": "Audit Recording",
            "status": "PENDING" if exec_st == "RUNNING" else "SUCCESS",
        },
    ]
    return jsonify(
        {
            "execution_id": rec.execution_id,
            "status": rec.status,
            "steps": data["steps"],
            "pipeline_stages": pipeline_stages,
            "failure_analysis": summary.get("failure_analysis"),
        }
    ), 200


@execution_bp.route("/retry/<string:execution_id>", methods=["POST"])
@login_required
@admin_required
def api_retry_execution(execution_id: str):
    """Retry failed/skipped steps of an owned failed execution."""
    payload = request.get_json(silent=True)
    if payload is not None and not isinstance(payload, dict):
        return jsonify({"success": False, "error": "Invalid JSON body."}), 400
    payload = payload or {}

    idempotency_key = payload.get("idempotency_key")
    if idempotency_key is not None:
        idempotency_key = str(idempotency_key).strip()[:128] or None

    try:
        result, code = retry_execution(
            execution_id=execution_id,
            user=g.current_user,
            idempotency_key=idempotency_key,
        )
        return jsonify(result), code
    except Exception:
        return jsonify(
            {
                "success": False,
                "status": "FAILED",
                "error": "Unable to retry workflow execution safely.",
            }
        ), 500


@execution_bp.route("/cancel/<string:execution_id>", methods=["POST"])
@login_required
@admin_required
def api_cancel_execution(execution_id: str):
    """Cancel a running or pending workflow execution."""
    try:
        result, code = cancel_execution(execution_id, g.current_user.id)
        return jsonify(result), code
    except Exception:
        return jsonify({"success": False, "error": "Unable to cancel execution."}), 500


@execution_bp.route("/executions", methods=["GET"])
@login_required
@admin_required
def api_list_executions():
    """Return paginated execution history for the current authenticated user."""
    page = max(1, request.args.get("page", 1, type=int))
    per_page = min(50, max(1, request.args.get("per_page", 10, type=int)))

    pagination = (
        WorkflowExecution.query.filter_by(user_id=g.current_user.id)
        .order_by(WorkflowExecution.created_at.desc())
        .paginate(page=page, per_page=per_page, error_out=False)
    )
    return jsonify(
        {
            "items": [serialize_execution(e, include_steps=False) for e in pagination.items],
            "pagination": {
                "page": pagination.page,
                "per_page": pagination.per_page,
                "total": pagination.total,
                "pages": pagination.pages,
            },
        }
    ), 200


@execution_bp.route("/execution/<string:execution_id>/export", methods=["GET"])
@login_required
@admin_required
def api_export_execution_report(execution_id: str):
    """Export verified execution results as downloadable CSV or PDF."""
    rec = WorkflowExecution.query.filter_by(execution_id=execution_id).first()
    if rec is None:
        return jsonify({"error": "Execution not found."}), 404
    if rec.user_id != g.current_user.id:
        return jsonify({"error": "Access denied for this execution."}), 403
    if rec.status != "COMPLETED" or not (rec.execution_summary or {}).get("verified"):
        return jsonify({"error": "Only verified completed executions can be exported."}), 400

    fmt = (request.args.get("format") or "csv").strip().lower()
    if fmt not in {"csv", "pdf"}:
        return jsonify({"error": "Unsupported export format. Use 'csv' or 'pdf'."}), 400

    final_results = (rec.execution_summary or {}).get("final_results") or {}
    rows = final_results.get("rows") or []

    if fmt == "csv":
        buf = io.StringIO()
        if rows:
            headers = [k for k in rows[0].keys() if k not in {"id", "mark_id", "attendance_id"}]
            writer = csv.DictWriter(buf, fieldnames=headers, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        else:
            buf.write("No matching records\n")
        return Response(
            buf.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={execution_id}.csv"},
        )

    # PDF generation using reportlab
    pdf_buf = io.BytesIO()
    pdf = canvas.Canvas(pdf_buf, pagesize=letter)
    width, height = letter
    y = height - 50
    pdf.setFont("Helvetica-Bold", 13)
    pdf.drawString(40, y, f"IntentFlow Verified Report — {execution_id}")
    y -= 20
    pdf.setFont("Helvetica", 9)
    pdf.drawString(40, y, f"Total verified records: {len(rows)}")
    y -= 24

    if not rows:
        pdf.drawString(40, y, "No matching records found.")
    else:
        headers = [k for k in rows[0].keys() if k not in {"id", "mark_id", "attendance_id"}][:6]
        pdf.setFont("Helvetica-Bold", 8)
        pdf.drawString(40, y, " | ".join(h.upper() for h in headers))
        y -= 14
        pdf.setFont("Helvetica", 8)
        for row in rows[:45]:
            if y < 50:
                pdf.showPage()
                y = height - 50
                pdf.setFont("Helvetica", 8)
            line = " | ".join(str(row.get(h, ""))[:22] for h in headers)
            pdf.drawString(40, y, line)
            y -= 13

    pdf.save()
    pdf_buf.seek(0)
    return Response(
        pdf_buf.getvalue(),
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={execution_id}.pdf"},
    )
