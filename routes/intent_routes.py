"""
routes/intent_routes.py — Authenticated REST APIs for the IntentFlow Intent Engine.

Exposes:
- POST /api/intent/parse
- GET  /api/intent/supported-intents
- GET  /api/intent/context
- POST /api/intent/context/reset

Note: These endpoints only parse, resolve, and validate intents; they never
mutate academic records or execute workflows.
"""

from flask import Blueprint, g, jsonify, request

from routes import admin_required, login_required
from services.context_manager import get_intent_context, reset_intent_context
from services.intent_engine import parse_intent
from services.intent_registry import list_supported_intents

intent_bp = Blueprint("intent_api", __name__, url_prefix="/api/intent")


@intent_bp.route("/parse", methods=["POST"])
@login_required
@admin_required
def api_parse_intent():
    """Parse a natural-language administrator request into a structured intent JSON."""
    payload = request.get_json(silent=True)
    if payload is None or not isinstance(payload, dict):
        return jsonify(
            {
                "success": False,
                "original_request": "",
                "intent": "UNKNOWN",
                "confidence": 0.0,
                "entities": {},
                "resolved_entities": {"students": [], "subjects": []},
                "conditions": [],
                "logical_operator": None,
                "parameters": {},
                "missing_parameters": ["message"],
                "needs_clarification": True,
                "clarification_question": "Request body must be JSON containing a 'message' field.",
                "validation_errors": ["Request body must be valid JSON."],
                "ambiguities": [],
            }
        ), 400

    message = payload.get("message")
    user_id = g.current_user.id if g.get("current_user") else None

    if message is None or not isinstance(message, str) or not message.strip():
        result = parse_intent("", user_id=user_id)
        return jsonify(result), 400

    try:
        result = parse_intent(message, user_id=user_id)
        status_code = 400 if (result["validation_errors"] and not result["needs_clarification"]) else 200
        return jsonify(result), status_code
    except Exception:
        return jsonify(
            {
                "success": False,
                "original_request": message.strip(),
                "intent": "UNKNOWN",
                "confidence": 0.0,
                "entities": {},
                "resolved_entities": {"students": [], "subjects": []},
                "conditions": [],
                "logical_operator": None,
                "parameters": {},
                "missing_parameters": [],
                "needs_clarification": False,
                "clarification_question": None,
                "validation_errors": ["Unable to process the instruction right now."],
                "ambiguities": [],
            }
        ), 500


@intent_bp.route("/supported-intents", methods=["GET"])
@login_required
@admin_required
def api_supported_intents():
    """Return the catalog of supported intents and their parameter schemas."""
    intents = list_supported_intents()
    return jsonify({"count": len(intents), "intents": intents}), 200


@intent_bp.route("/context", methods=["GET"])
@login_required
@admin_required
def api_get_context():
    """Return the current authenticated user's session intent context."""
    user_id = g.current_user.id if g.get("current_user") else None
    ctx = get_intent_context(user_id)
    return jsonify({"has_context": bool(ctx), "context": ctx}), 200


@intent_bp.route("/context/reset", methods=["POST"])
@login_required
@admin_required
def api_reset_context():
    """Clear the current authenticated user's session intent context."""
    user_id = g.current_user.id if g.get("current_user") else None
    reset_intent_context(user_id)
    return jsonify({"success": True, "message": "Session intent context cleared."}), 200
