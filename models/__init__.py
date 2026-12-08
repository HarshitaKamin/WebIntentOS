"""
models/__init__.py — SQLAlchemy database extension, SQLite FK pragma, and model registry.

All ORM models are imported here so Flask-SQLAlchemy registers their metadata
before `db.create_all()` is executed.
"""

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.engine import Engine

db = SQLAlchemy()


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, connection_record) -> None:
    """Enforce foreign-key constraints on every SQLite connection."""
    module_name = type(dbapi_connection).__module__
    if "sqlite3" in module_name:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


from models.user import User  # noqa: E402, F401
from models.student import Student  # noqa: E402, F401
from models.subject import Subject  # noqa: E402, F401
from models.marks import Mark  # noqa: E402, F401
from models.attendance import Attendance  # noqa: E402, F401
from models.audit import AuditLog  # noqa: E402, F401
from models.workflow import Workflow  # noqa: E402, F401
from models.execution import WorkflowExecution, WorkflowExecutionStep  # noqa: E402, F401
