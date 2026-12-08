"""
routes/workflow_routes.py — Authenticated REST APIs for the Workflow Planner.

Exposes:
- POST /api/workflow/plan
- GET  /api/workflow/supported-actions
- GET  /api/workflow/status/<workflow_id>
- GET  /api/workflow/plan/<workflow_id>

Note: These endpoints plan and inspect workflows only; no actions are executed.
"""

from flask import Blueprint, g, jsonify, request

from routes import admin_required, login_required
from services.workflow_planner import clarify_workflow, get_workflow_record, plan_workflow
from services.workflow_registry import list_supported_actions

workflow_bp = Blueprint("workflow_api", __name__, url_prefix="/api/workflow")


@workflow_bp.route("/plan", methods=["POST"])
@login_required
@admin_required
def api_plan_workflow():
    """Parse a natural-language instruction and return a validated workflow plan."""
    payload = request.get_json(silent=True)
    if payload is None or not isinstance(payload, dict):
        return jsonify(
            {
                "success": False,
                "status": "INVALID",
                "steps": [],
                "validation_errors": ["Request body must be valid JSON with a 'message' field."],
            }
        ), 400

    message = payload.get("message")
    user_id = g.current_user.id if g.get("current_user") else None

    if message is None or not isinstance(message, str) or not message.strip():
        result = plan_workflow("", user_id=user_id, persist=False)
        return jsonify(result), 400

    try:
        result = plan_workflow(message, user_id=user_id, persist=True)
        status_code = (
            400
            if (result["validation_errors"] and not result["needs_clarification"])
            else 200
        )
        return jsonify(result), status_code
    except Exception:
        return jsonify(
            {
                "success": False,
                "status": "INVALID",
                "steps": [],
                "validation_errors": ["Unable to generate workflow plan right now."],
            }
        ), 500


@workflow_bp.route("/supported-actions", methods=["GET"])
@login_required
@admin_required
def api_supported_actions():
    """Return the complete registry of predefined workflow actions."""
    actions = list_supported_actions()
    return jsonify({"count": len(actions), "actions": actions}), 200


@workflow_bp.route("/status/<string:workflow_id>", methods=["GET"])
@login_required
@admin_required
def api_workflow_status(workflow_id: str):
    """Return status and risk metadata for a persisted workflow owned by the user."""
    record, err = get_workflow_record(workflow_id, g.current_user.id)
    if err == "NOT_FOUND":
        return jsonify({"error": "Workflow not found."}), 404
    if err == "FORBIDDEN":
        return jsonify({"error": "Access denied for this workflow."}), 403

    return jsonify(
        {
            "workflow_id": record.workflow_id,
            "intent": record.intent_name,
            "status": record.status,
            "risk_level": record.risk_level,
            "created_at": record.created_at.isoformat() if record.created_at else None,
            "updated_at": record.updated_at.isoformat() if record.updated_at else None,
        }
    ), 200


@workflow_bp.route("/plan/<string:workflow_id>", methods=["GET"])
@login_required
@admin_required
def api_get_workflow_plan(workflow_id: str):
    """Return full stored workflow JSON for a persisted workflow owned by the user."""
    record, err = get_workflow_record(workflow_id, g.current_user.id)
    if err == "NOT_FOUND":
        return jsonify({"error": "Workflow not found."}), 404
    if err == "FORBIDDEN":
        return jsonify({"error": "Access denied for this workflow."}), 403

    return jsonify(
        {
            "success": True,
            "workflow_id": record.workflow_id,
            "status": record.status,
            "risk_level": record.risk_level,
            "plan": record.workflow_json,
            "created_at": record.created_at.isoformat() if record.created_at else None,
        }
    ), 200


@workflow_bp.route("/clarify/<string:workflow_id>", methods=["POST"])
@login_required
@admin_required
def api_clarify_workflow(workflow_id: str):
    """Apply a user clarification answer or interactive option to an existing workflow."""
    payload = request.get_json(silent=True)
    if payload is None or not isinstance(payload, dict):
        return jsonify({"success": False, "error": "Request body must be valid JSON."}), 400

    response_text = payload.get("response") or payload.get("message")
    selected_option = payload.get("selected_option")
    if (not response_text or not isinstance(response_text, str) or not response_text.strip()) and not selected_option:
        return jsonify({"success": False, "error": "Provide a clarification 'response' or 'selected_option'."}), 400

    try:
        result, code = clarify_workflow(
            workflow_id=workflow_id,
            user_id=g.current_user.id,
            response_text=response_text,
            selected_option=selected_option,
        )
        return jsonify(result), code
    except Exception:
        return jsonify(
            {
                "success": False,
                "status": "INVALID",
                "steps": [],
                "validation_errors": ["Unable to update workflow clarification right now."],
            }
        ), 500
