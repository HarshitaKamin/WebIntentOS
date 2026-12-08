"""
routes/__init__.py — Blueprint registration, CSRF protection, and RBAC helpers.
"""

from functools import wraps
import hmac
import secrets
from flask import Flask, abort, current_app, g, jsonify, redirect, request, session, url_for

from services.auth_service import get_user_by_id

AUTHORIZED_ADMIN_ROLES = ("ADMIN", "SUPER_ADMIN")


def get_csrf_token() -> str:
    """Return the per-session CSRF token, creating one if absent."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def _is_api_request() -> bool:
    """Return True when the current request targets the JSON REST API."""
    return request.path.startswith("/api/")


def login_required(view_func):
    """Require an authenticated active user (JSON 401 for APIs, redirect for UI)."""

    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if g.get("current_user") is None:
            if _is_api_request():
                return jsonify({"error": "Authentication required."}), 401
            return redirect(url_for("auth.login"))
        return view_func(*args, **kwargs)

    return wrapped_view


def roles_required(*allowed_roles: str):
    """Enforce backend role-based access control on routes and APIs."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(*args, **kwargs):
            user = g.get("current_user")
            if user is None:
                if _is_api_request():
                    return jsonify({"error": "Authentication required."}), 401
                return redirect(url_for("auth.login"))

            if user.role not in allowed_roles:
                if _is_api_request():
                    return jsonify({"error": "Insufficient permissions for this action."}), 403
                abort(403)

            return view_func(*args, **kwargs)

        return wrapped_view

    return decorator


def admin_required(view_func):
    """Shortcut decorator restricting access to ADMIN and SUPER_ADMIN roles."""
    return roles_required(*AUTHORIZED_ADMIN_ROLES)(view_func)


def register_blueprints(app: Flask) -> None:
    """Attach all application blueprints, CSRF hooks, and request context."""
    from routes.academic_routes import academic_bp
    from routes.api_routes import api_bp
    from routes.audit_routes import audit_bp
    from routes.auth_routes import auth_bp
    from routes.execution_routes import execution_bp
    from routes.intent_routes import intent_bp
    from routes.main_routes import main_bp
    from routes.workflow_routes import workflow_bp

    @app.before_request
    def load_logged_in_user() -> None:
        """Load the authenticated user once per request into `flask.g`."""
        user_id = session.get("user_id")
        g.current_user = get_user_by_id(user_id)

    @app.before_request
    def validate_csrf_for_forms():
        """Validate CSRF tokens on HTML form state-changing requests."""
        if not current_app.config.get("CSRF_ENABLED", True):
            return None
        if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return None
        # Protect all HTML form submissions (and form-encoded posts to APIs);
        # allow standard JSON and bodyless DELETE REST API calls.
        if _is_api_request() and request.mimetype not in {
            "application/x-www-form-urlencoded",
            "multipart/form-data",
        }:
            return None

        session_token = session.get("_csrf_token") or ""
        submitted_token = (
            request.form.get("csrf_token")
            or request.headers.get("X-CSRFToken")
            or ""
        )
        if not session_token or not submitted_token or not hmac.compare_digest(
            session_token, submitted_token
        ):
            if _is_api_request():
                return jsonify({"error": "Invalid or missing CSRF token."}), 400
            abort(400, description="Invalid or missing CSRF token.")
        return None

    @app.context_processor
    def inject_template_globals() -> dict:
        """Expose `current_user` and `csrf_token` helper in every Jinja2 template."""
        return {
            "current_user": g.get("current_user"),
            "csrf_token": get_csrf_token,
        }

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(academic_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(intent_bp)
    app.register_blueprint(workflow_bp)
    app.register_blueprint(execution_bp)
    app.register_blueprint(audit_bp)
