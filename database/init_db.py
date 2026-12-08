"""
database/init_db.py — Database schema initialization and safe additive migrations.

Creates all SQLAlchemy tables inside the Flask application context and applies
non-destructive schema upgrades when extending existing SQLite databases.
"""

import os
import sys
from pathlib import Path
from sqlalchemy import text

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from models import db  # noqa: E402


def _add_missing_columns(table_name: str, column_ddls: list[tuple[str, str]]) -> None:
    existing_cols = {
        row[1]
        for row in db.session.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
    }
    if not existing_cols:
        return

    changed = False
    for col_name, ddl in column_ddls:
        if col_name not in existing_cols:
            db.session.execute(text(ddl))
            changed = True
    if changed:
        db.session.commit()


def _upgrade_workflows_check_constraint_if_needed() -> None:
    """Safely rebuild `workflows` if its CHECK constraint lacks 'REJECTED'."""
    row = db.session.execute(
        text("SELECT sql FROM sqlite_master WHERE type='table' AND name='workflows'")
    ).fetchone()
    if not row or not row[0] or "'REJECTED'" in row[0]:
        return

    db.session.execute(text("PRAGMA foreign_keys=OFF"))
    db.session.execute(
        text(
            """
            CREATE TABLE workflows_new (
                id INTEGER NOT NULL PRIMARY KEY,
                workflow_id VARCHAR(64) NOT NULL UNIQUE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
                original_request TEXT NOT NULL,
                intent_name VARCHAR(120) NOT NULL,
                workflow_json JSON NOT NULL,
                status VARCHAR(32) NOT NULL CHECK (status IN ('READY_FOR_APPROVAL', 'NEEDS_CLARIFICATION', 'INVALID', 'APPROVED', 'REJECTED', 'EXECUTED', 'FAILED')),
                risk_level VARCHAR(16) NOT NULL CHECK (risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
                version INTEGER NOT NULL DEFAULT 1,
                approved_by_user_id INTEGER REFERENCES users(id) ON DELETE RESTRICT,
                approved_at DATETIME,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL
            )
            """
        )
    )
    db.session.execute(
        text(
            """
            INSERT INTO workflows_new (
                id, workflow_id, user_id, original_request, intent_name, workflow_json,
                status, risk_level, version, approved_by_user_id, approved_at, created_at, updated_at
            )
            SELECT
                id, workflow_id, user_id, original_request, intent_name, workflow_json,
                status, risk_level, version, approved_by_user_id, approved_at, created_at, updated_at
            FROM workflows
            """
        )
    )
    db.session.execute(text("DROP TABLE workflows"))
    db.session.execute(text("ALTER TABLE workflows_new RENAME TO workflows"))
    db.session.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_workflows_workflow_id ON workflows (workflow_id)"))
    db.session.execute(text("CREATE INDEX IF NOT EXISTS ix_workflows_user_id ON workflows (user_id)"))
    db.session.execute(text("CREATE INDEX IF NOT EXISTS ix_workflows_intent_name ON workflows (intent_name)"))
    db.session.execute(text("CREATE INDEX IF NOT EXISTS ix_workflows_status ON workflows (status)"))
    db.session.execute(text("CREATE INDEX IF NOT EXISTS ix_workflows_created_at ON workflows (created_at)"))
    db.session.execute(text("CREATE INDEX IF NOT EXISTS ix_workflows_user_created ON workflows (user_id, created_at)"))
    db.session.commit()
    db.session.execute(text("PRAGMA foreign_keys=ON"))


def _apply_safe_sqlite_migrations() -> None:
    """Safely add new columns to existing SQLite tables without data loss."""
    _add_missing_columns(
        "workflows",
        [
            ("version", "ALTER TABLE workflows ADD COLUMN version INTEGER NOT NULL DEFAULT 1"),
            ("approved_by_user_id", "ALTER TABLE workflows ADD COLUMN approved_by_user_id INTEGER"),
            ("approved_at", "ALTER TABLE workflows ADD COLUMN approved_at DATETIME"),
        ],
    )
    _upgrade_workflows_check_constraint_if_needed()

    _add_missing_columns(
        "audit_logs",
        [
            ("audit_uuid", "ALTER TABLE audit_logs ADD COLUMN audit_uuid VARCHAR(64)"),
            ("workflow_id", "ALTER TABLE audit_logs ADD COLUMN workflow_id VARCHAR(64)"),
            ("extracted_parameters", "ALTER TABLE audit_logs ADD COLUMN extracted_parameters JSON"),
            ("permission_status", "ALTER TABLE audit_logs ADD COLUMN permission_status VARCHAR(32) NOT NULL DEFAULT 'PENDING'"),
            ("approval_status", "ALTER TABLE audit_logs ADD COLUMN approval_status VARCHAR(32) NOT NULL DEFAULT 'PENDING'"),
            ("execution_status", "ALTER TABLE audit_logs ADD COLUMN execution_status VARCHAR(32) NOT NULL DEFAULT 'NOT_STARTED'"),
            ("verification_status", "ALTER TABLE audit_logs ADD COLUMN verification_status VARCHAR(32) NOT NULL DEFAULT 'PENDING'"),
            ("ui_update_status", "ALTER TABLE audit_logs ADD COLUMN ui_update_status VARCHAR(32) NOT NULL DEFAULT 'PENDING'"),
            ("action_summary", "ALTER TABLE audit_logs ADD COLUMN action_summary TEXT"),
            ("result_count", "ALTER TABLE audit_logs ADD COLUMN result_count INTEGER"),
            ("ip_address", "ALTER TABLE audit_logs ADD COLUMN ip_address VARCHAR(64)"),
            ("timeline_events", "ALTER TABLE audit_logs ADD COLUMN timeline_events JSON"),
            ("completed_at", "ALTER TABLE audit_logs ADD COLUMN completed_at DATETIME"),
        ],
    )


def init_database(app=None) -> None:
    """Create all registered database tables inside the Flask app context."""
    if app is None:
        from app import create_app

        app = create_app(initialize_db=False)

    with app.app_context():
        db_dir = app.config.get("DATABASE_DIR")
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        os.makedirs(app.instance_path, exist_ok=True)
        db.create_all()
        _apply_safe_sqlite_migrations()


if __name__ == "__main__":
    init_database()
    print("Database tables initialized successfully.")
