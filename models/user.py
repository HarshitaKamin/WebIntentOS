"""
models/user.py — User account model for authentication and role-based access control.
"""

from datetime import datetime, timezone
from sqlalchemy.orm import validates
from werkzeug.security import check_password_hash, generate_password_hash

from models import db

VALID_USER_ROLES = ("ADMIN", "SUPER_ADMIN")


class User(db.Model):
    """Represents an authenticated platform administrator."""

    __tablename__ = "users"
    __table_args__ = (
        db.CheckConstraint(
            "role IN ('ADMIN', 'SUPER_ADMIN')",
            name="ck_users_valid_role",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(32), nullable=False, default="ADMIN")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    # Preserve audit history even if user management operations occur later
    audit_logs = db.relationship(
        "AuditLog",
        back_populates="user",
        passive_deletes=True,
        lazy="select",
    )
    workflows = db.relationship(
        "Workflow",
        foreign_keys="Workflow.user_id",
        back_populates="user",
        passive_deletes=True,
        lazy="select",
    )
    executions = db.relationship(
        "WorkflowExecution",
        back_populates="user",
        passive_deletes=True,
        lazy="select",
    )

    @validates("name")
    def _validate_name(self, _key: str, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("User name is required.")
        return cleaned

    @validates("email")
    def _validate_email(self, _key: str, value: str) -> str:
        cleaned = (value or "").strip().lower()
        if not cleaned or "@" not in cleaned:
            raise ValueError("A valid email address is required.")
        return cleaned

    @validates("role")
    def _validate_role(self, _key: str, value: str) -> str:
        normalized = (value or "ADMIN").strip().upper()
        if normalized not in VALID_USER_ROLES:
            raise ValueError(f"Invalid role '{value}'. Must be one of {VALID_USER_ROLES}.")
        return normalized

    def set_password(self, raw_password: str) -> None:
        """Hash and store the user's password securely."""
        if not raw_password or not raw_password.strip():
            raise ValueError("Password cannot be empty.")
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        """Verify a plaintext password against the stored hash."""
        if not raw_password or not self.password_hash:
            return False
        return check_password_hash(self.password_hash, raw_password)

    def __repr__(self) -> str:
        return f"<User {self.email} ({self.role})>"
