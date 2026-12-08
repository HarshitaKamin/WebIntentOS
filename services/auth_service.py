"""
services/auth_service.py — Authentication helpers and initial user seeding.
"""

from flask import current_app
from models import User, db


def authenticate_user(email: str, password: str) -> User | None:
    """
    Validate credentials against the SQLite `users` table.

    Returns the matching active `User` if email and password are valid, else `None`.
    """
    cleaned = (email or "").strip().lower()
    if not cleaned or not password:
        return None

    user = User.query.filter_by(email=cleaned).first()

    if user is None or not user.is_active:
        return None

    if not user.check_password(password):
        return None

    return user


def get_user_by_id(user_id: int | None) -> User | None:
    """Return an active User by primary key, or None if not found."""
    if user_id is None:
        return None
    user = db.session.get(User, user_id)
    if user is None or not user.is_active:
        return None
    return user


def seed_initial_admin() -> None:
    """
    Create a default ADMIN account if the `users` table is empty.

    This ensures the login page is immediately usable on first startup.
    Full multi-role and academic demo data is seeded via `database/seed.py`.
    """
    if User.query.first() is not None:
        return

    admin = User(
        name=current_app.config["DEFAULT_ADMIN_NAME"],
        email=current_app.config["DEFAULT_ADMIN_EMAIL"],
        role="ADMIN",
        is_active=True,
    )
    admin.set_password(current_app.config["DEFAULT_ADMIN_PASSWORD"])
    db.session.add(admin)
    db.session.commit()
