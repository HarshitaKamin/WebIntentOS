"""
app.py — Application entry point for IntentFlow (SNH-WD-05 — WebIntentOS).

Initializes the Flask app, loads configuration, connects SQLAlchemy, initializes
database tables once on startup, and registers modular blueprints.
"""

import os
from flask import Flask, jsonify, render_template, request

from config import config_by_name
from database.init_db import init_database
from models import db
from routes import register_blueprints
from services.auth_service import seed_initial_admin


def create_app(
    config_name: str | None = None,
    initialize_db: bool = True,
    config_overrides: dict | None = None,
) -> Flask:
    """Application factory that configures and returns the Flask instance."""
    env_name = config_name or os.environ.get("FLASK_ENV", "development")
    config_class = config_by_name.get(env_name, config_by_name["development"])

    app = Flask(__name__)
    app.config.from_object(config_class)

    # Re-read DATABASE_URL dynamically so environment overrides apply after import
    if os.environ.get("DATABASE_URL"):
        app.config["SQLALCHEMY_DATABASE_URI"] = os.environ["DATABASE_URL"]

    if config_overrides:
        app.config.update(config_overrides)

    # Ensure the local SQLite database folder exists before SQLAlchemy connects
    os.makedirs(app.config["DATABASE_DIR"], exist_ok=True)

    # Bind SQLAlchemy to this Flask app
    db.init_app(app)

    if initialize_db:
        init_database(app)
        with app.app_context():
            seed_initial_admin()

    # Register modular route blueprints
    register_blueprints(app)

    @app.after_request
    def apply_security_headers(response):
        """Attach baseline defensive HTTP security headers."""
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.errorhandler(403)
    def handle_forbidden(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Access denied."}), 403
        return render_template("login.html"), 403

    @app.errorhandler(404)
    def handle_not_found(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Resource not found."}), 404
        return jsonify({"error": "Page not found."}), 404

    @app.errorhandler(500)
    def handle_internal_error(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Internal server error."}), 500
        return jsonify({"error": "An unexpected error occurred."}), 500

    return app


app = create_app()


if __name__ == "__main__":
    app.run(
        host=app.config["HOST"],
        port=app.config["PORT"],
        debug=app.config["DEBUG"],
    )
