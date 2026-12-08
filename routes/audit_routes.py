"""
routes/audit_routes.py — Audit Trail UI pages and RBAC-protected REST APIs.
"""

from flask import Blueprint, Response, abort, current_app, g, jsonify, render_template, request

from models import AuditLog, db
from routes import admin_required, login_required
from services.audit_service import (
    can_view_audit_record,
    export_audit_csv,
    get_audit_stats,
    list_audit_logs,
    serialize_audit_log,
)

audit_bp = Blueprint("audit", __name__)


def _extract_audit_filters() -> dict:
    return {
        "date_from": request.args.get("date_from", "").strip(),
        "date_to": request.args.get("date_to", "").strip(),
        "username": request.args.get("username", "").strip(),
        "workflow_id": request.args.get("workflow_id", "").strip(),
        "intent": request.args.get("intent", "").strip(),
        "status": request.args.get("status", "").strip(),
        "approval_status": request.args.get("approval_status", "").strip(),
        "execution_status": request.args.get("execution_status", "").strip(),
        "search": request.args.get("search", "").strip(),
    }


# ---------------------------------------------------------------------------
# Web UI Pages
# ---------------------------------------------------------------------------

@audit_bp.route("/audit")
@login_required
@admin_required
def audit_page():
    """Render the Audit Trail Dashboard with real DB statistics and filters."""
    filters = _extract_audit_filters()
    sort_by = request.args.get("sort_by", "created_at").strip()
    sort_dir = request.args.get("sort_dir", "desc").strip().lower()
    page = max(1, request.args.get("page", 1, type=int))
    per_page = current_app.config.get("DEFAULT_PAGE_SIZE", 15)

    stats = get_audit_stats(g.current_user)
    pagination = list_audit_logs(
        user=g.current_user,
        filters=filters,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        per_page=per_page,
    )
    records = [serialize_audit_log(r, include_details=False) for r in pagination.items]

    return render_template(
        "audit.html",
        active_page="audit",
        stats=stats,
        records=records,
        pagination=pagination,
        current_filters={**filters, "sort_by": sort_by, "sort_dir": sort_dir},
    )


@audit_bp.route("/audit/<int:audit_id>")
@login_required
@admin_required
def audit_detail_page(audit_id: int):
    """Render the chronological Audit Detail & Timeline view."""
    record = db.session.get(AuditLog, audit_id)
    if record is None:
        abort(404)
    if not can_view_audit_record(record, g.current_user):
        abort(403)

    detail = serialize_audit_log(record, include_details=True)
    return render_template(
        "audit_detail.html",
        active_page="audit",
        audit=detail,
    )


# ---------------------------------------------------------------------------
# Audit REST APIs
# ---------------------------------------------------------------------------

@audit_bp.route("/api/audit", methods=["GET"])
@login_required
@admin_required
def api_list_audit():
    """Return paginated, filtered, sorted audit history JSON."""
    filters = _extract_audit_filters()
    sort_by = request.args.get("sort_by", "created_at").strip()
    sort_dir = request.args.get("sort_dir", "desc").strip().lower()
    page = max(1, request.args.get("page", 1, type=int))
    per_page = min(100, max(1, request.args.get("per_page", 15, type=int)))

    pagination = list_audit_logs(
        user=g.current_user,
        filters=filters,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        per_page=per_page,
    )
    return jsonify(
        {
            "items": [serialize_audit_log(r, include_details=False) for r in pagination.items],
            "pagination": {
                "page": pagination.page,
                "per_page": pagination.per_page,
                "total": pagination.total,
                "pages": pagination.pages,
                "has_prev": pagination.has_prev,
                "has_next": pagination.has_next,
            },
        }
    ), 200


@audit_bp.route("/api/audit/<int:audit_id>", methods=["GET"])
@login_required
@admin_required
def api_get_audit_detail(audit_id: int):
    """Return full details and timeline events for a single audit record."""
    record = db.session.get(AuditLog, audit_id)
    if record is None:
        return jsonify({"error": "Audit record not found."}), 404
    if not can_view_audit_record(record, g.current_user):
        return jsonify({"error": "Access denied for this audit record."}), 403
    return jsonify(serialize_audit_log(record, include_details=True)), 200


@audit_bp.route("/api/audit/<int:audit_id>", methods=["PUT", "PATCH", "DELETE"])
@login_required
def api_immutable_audit_guard(audit_id: int):
    """Explicitly block any attempt to modify or delete audit history."""
    return jsonify(
        {
            "error": "Audit records are immutable and cannot be modified or deleted.",
            "audit_id": audit_id,
        }
    ), 403


@audit_bp.route("/api/audit/stats", methods=["GET"])
@login_required
@admin_required
def api_audit_stats():
    """Return real DB-computed audit metrics scoped to the authenticated user role."""
    return jsonify(get_audit_stats(g.current_user)), 200


@audit_bp.route("/api/audit/workflow/<string:workflow_id>", methods=["GET"])
@login_required
@admin_required
def api_audit_by_workflow(workflow_id: str):
    """Return all authorized audit events linked to `workflow_id`."""
    rows = (
        AuditLog.query.filter_by(workflow_id=workflow_id)
        .order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
        .all()
    )
    if not rows:
        return jsonify({"error": "No audit records found for this workflow."}), 404

    authorized = [r for r in rows if can_view_audit_record(r, g.current_user)]
    if not authorized:
        return jsonify({"error": "Access denied for this workflow's audit records."}), 403

    return jsonify(
        {
            "workflow_id": workflow_id,
            "count": len(authorized),
            "items": [serialize_audit_log(r, include_details=True) for r in authorized],
        }
    ), 200


@audit_bp.route("/api/audit/export", methods=["GET"])
@login_required
@admin_required
def api_export_audit_csv():
    """Export filtered, role-authorized audit records as CSV (excluding secrets)."""
    filters = _extract_audit_filters()
    csv_text = export_audit_csv(g.current_user, filters=filters)
    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=intentflow_audit_trail.csv"},
    )
