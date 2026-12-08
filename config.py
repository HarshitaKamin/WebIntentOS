"""
config.py — Central configuration for IntentFlow.

Loads environment variables from a `.env` file (if present) and defines
configuration classes for development and production environments.
"""

from datetime import timedelta
import os
from pathlib import Path
from dotenv import load_dotenv

# Base directory of the project (where config.py resides)
BASE_DIR = Path(__file__).resolve().parent

# Load environment variables from .env in the project root
load_dotenv(BASE_DIR / ".env")


class Config:
    """Base configuration shared across all environments."""

    # Secret key used by Flask to sign session cookies and flash messages.
    # Always override SECRET_KEY in your .env file for non-local deployments.
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-intentflow-change-me-in-env")

    # SQLite database stored inside the dedicated `database/` directory
    DATABASE_DIR = BASE_DIR / "database"
    DEFAULT_DB_PATH = DATABASE_DIR / "intentflow.db"

    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        f"sqlite:///{DEFAULT_DB_PATH.as_posix()}",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Configurable academic policy & Intent Engine defaults
    PASSING_MARKS_PERCENTAGE = float(
        os.environ.get("PASSING_MARKS_PERCENTAGE", 40.0)
    )
    DEFAULT_LOW_ATTENDANCE_THRESHOLD = float(
        os.environ.get("DEFAULT_LOW_ATTENDANCE_THRESHOLD", 75.0)
    )
    DEFAULT_MAX_MARKS = float(
        os.environ.get("DEFAULT_MAX_MARKS", 100.0)
    )
    INTENT_LLM_PROVIDER = os.environ.get("INTENT_LLM_PROVIDER", "")
    INTENT_LLM_API_KEY = os.environ.get("INTENT_LLM_API_KEY", "")
    DEFAULT_PAGE_SIZE = int(os.environ.get("DEFAULT_PAGE_SIZE", 10))
    CSRF_ENABLED = os.environ.get("CSRF_ENABLED", "true").lower() in {"1", "true", "yes"}

    # Session Cookie Hardening
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() in {
        "1",
        "true",
        "yes",
    }
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)

    # Application server defaults
    HOST = os.environ.get("FLASK_HOST", "127.0.0.1")
    PORT = int(os.environ.get("FLASK_PORT", 5000))

    # Default initial administrator accounts (seeded if absent)
    DEFAULT_ADMIN_NAME = os.environ.get("DEFAULT_ADMIN_NAME", "Academic Admin")
    DEFAULT_ADMIN_EMAIL = os.environ.get("DEFAULT_ADMIN_EMAIL", "admin@intentflow.edu")
    DEFAULT_ADMIN_PASSWORD = os.environ.get("DEFAULT_ADMIN_PASSWORD", "admin123")

    DEFAULT_SUPER_ADMIN_NAME = os.environ.get(
        "DEFAULT_SUPER_ADMIN_NAME", "Platform Super Admin"
    )
    DEFAULT_SUPER_ADMIN_EMAIL = os.environ.get(
        "DEFAULT_SUPER_ADMIN_EMAIL", "superadmin@intentflow.edu"
    )
    DEFAULT_SUPER_ADMIN_PASSWORD = os.environ.get(
        "DEFAULT_SUPER_ADMIN_PASSWORD", "superadmin123"
    )


class DevelopmentConfig(Config):
    """Configuration for local development."""

    DEBUG = True


class ProductionConfig(Config):
    """Configuration for production deployments."""

    DEBUG = False


config_by_name = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
}
