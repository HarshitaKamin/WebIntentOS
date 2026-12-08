"""
routes/api_routes.py — Authenticated, role-protected JSON REST APIs.

Exposes CRUD and query endpoints for Students, Subjects, Marks, and Attendance.
"""

from flask import Blueprint, current_app, g, jsonify, request
from sqlalchemy.exc import SQLAlchemyError

from routes import admin_required, login_required
from services.academic_service import (
    ConflictError,
    NotFoundError,
    ValidationError,
    create_attendance,
    create_mark,
    create_student,
    create_subject,
    delete_student,
    delete_subject,
    get_dashboard_analytics,
    get_passing_threshold,
    get_student_profile,
    list_attendance,
    list_marks,
    list_students,
    list_subjects,
    serialize_attendance,
    serialize_mark,
    serialize_student,
    serialize_subject,
    update_attendance,
    update_mark,
    update_student,
    update_subject,
)

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _json_payload() -> dict:
    """Safely extract JSON body or raise ValidationError."""
    payload = request.get_json(silent=True)
    if payload is None or not isinstance(payload, dict):
        raise ValidationError("Request body must be valid JSON.")
    return payload


def _optional_int_arg(name: str) -> int | None:
    raw = request.args.get(name, "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise ValidationError(f"Query parameter '{name}' must be an integer.") from exc


def _pagination_meta(pagination) -> dict:
    return {
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_prev": pagination.has_prev,
        "has_next": pagination.has_next,
    }


def _handle_service_error(exc: Exception):
    if isinstance(exc, ValidationError):
        return jsonify({"error": str(exc)}), 400
    if isinstance(exc, NotFoundError):
        return jsonify({"error": str(exc)}), 404
    if isinstance(exc, ConflictError):
        return jsonify({"error": str(exc)}), 409
    if isinstance(exc, SQLAlchemyError):
        return jsonify({"error": "A database error occurred."}), 500
    return jsonify({"error": "Unexpected server error."}), 500


# ---------------------------------------------------------------------------
# Student REST APIs
# ---------------------------------------------------------------------------

@api_bp.route("/students", methods=["GET"])
@login_required
@admin_required
def api_list_students():
    """Return paginated, filtered list of students."""
    try:
        search = request.args.get("search", "").strip() or None
        semester = _optional_int_arg("semester")
        branch = request.args.get("branch", "").strip() or None
        section = request.args.get("section", "").strip() or None
        page = _optional_int_arg("page") or 1
        per_page = _optional_int_arg("per_page") or current_app.config.get("DEFAULT_PAGE_SIZE", 10)

        pagination = list_students(
            search=search,
            semester=semester,
            branch=branch,
            section=section,
            page=page,
            per_page=per_page,
        )
        return jsonify(
            {
                "items": [serialize_student(s) for s in pagination.items],
                "pagination": _pagination_meta(pagination),
            }
        ), 200
    except Exception as exc:
        return _handle_service_error(exc)


@api_bp.route("/students/<int:student_id>", methods=["GET"])
@login_required
@admin_required
def api_get_student(student_id: int):
    """Return full student details, marks, attendance, and performance summary."""
    try:
        profile = get_student_profile(student_id)
        return jsonify(profile), 200
    except Exception as exc:
        return _handle_service_error(exc)


@api_bp.route("/students", methods=["POST"])
@login_required
@admin_required
def api_create_student():
    """Create a new student record."""
    try:
        student = create_student(_json_payload())
        return jsonify(
            {
                "message": "Student created successfully.",
                "item": serialize_student(student),
            }
        ), 201
    except Exception as exc:
        return _handle_service_error(exc)


@api_bp.route("/students/<int:student_id>", methods=["PUT"])
@login_required
@admin_required
def api_update_student(student_id: int):
    """Update an existing student record."""
    try:
        student = update_student(student_id, _json_payload())
        return jsonify(
            {
                "message": "Student updated successfully.",
                "item": serialize_student(student),
            }
        ), 200
    except Exception as exc:
        return _handle_service_error(exc)


@api_bp.route("/students/<int:student_id>", methods=["DELETE"])
@login_required
@admin_required
def api_delete_student(student_id: int):
    """Delete a student record and cascading academic records."""
    try:
        delete_student(student_id)
        return jsonify({"message": "Student deleted successfully."}), 200
    except Exception as exc:
        return _handle_service_error(exc)


# ---------------------------------------------------------------------------
# Subject REST APIs
# ---------------------------------------------------------------------------

@api_bp.route("/subjects", methods=["GET"])
@login_required
@admin_required
def api_list_subjects():
    """Return paginated, filtered list of subjects."""
    try:
        search = request.args.get("search", "").strip() or None
        semester = _optional_int_arg("semester")
        branch = request.args.get("branch", "").strip() or None
        page = _optional_int_arg("page") or 1
        per_page = _optional_int_arg("per_page") or current_app.config.get("DEFAULT_PAGE_SIZE", 10)

        pagination = list_subjects(
            search=search,
            semester=semester,
            branch=branch,
            page=page,
            per_page=per_page,
        )
        return jsonify(
            {
                "items": [serialize_subject(s) for s in pagination.items],
                "pagination": _pagination_meta(pagination),
            }
        ), 200
    except Exception as exc:
        return _handle_service_error(exc)


@api_bp.route("/subjects", methods=["POST"])
@login_required
@admin_required
def api_create_subject():
    """Create a new subject."""
    try:
        subject = create_subject(_json_payload())
        return jsonify(
            {
                "message": "Subject created successfully.",
                "item": serialize_subject(subject),
            }
        ), 201
    except Exception as exc:
        return _handle_service_error(exc)


@api_bp.route("/subjects/<int:subject_id>", methods=["PUT"])
@login_required
@admin_required
def api_update_subject(subject_id: int):
    """Update an existing subject."""
    try:
        subject = update_subject(subject_id, _json_payload())
        return jsonify(
            {
                "message": "Subject updated successfully.",
                "item": serialize_subject(subject),
            }
        ), 200
    except Exception as exc:
        return _handle_service_error(exc)


@api_bp.route("/subjects/<int:subject_id>", methods=["DELETE"])
@login_required
@admin_required
def api_delete_subject(subject_id: int):
    """Delete a subject."""
    try:
        delete_subject(subject_id)
        return jsonify({"message": "Subject deleted successfully."}), 200
    except Exception as exc:
        return _handle_service_error(exc)


# ---------------------------------------------------------------------------
# Marks REST APIs
# ---------------------------------------------------------------------------

@api_bp.route("/marks", methods=["GET"])
@login_required
@admin_required
def api_list_marks():
    """Return paginated marks with optional USN, subject, semester, and pass/fail filters."""
    try:
        usn = request.args.get("usn", "").strip() or None
        subject_id = _optional_int_arg("subject_id")
        semester = _optional_int_arg("semester")
        status = request.args.get("status", "").strip() or None
        page = _optional_int_arg("page") or 1
        per_page = _optional_int_arg("per_page") or current_app.config.get("DEFAULT_PAGE_SIZE", 10)

        threshold = get_passing_threshold()
        pagination = list_marks(
            search_usn=usn,
            subject_id=subject_id,
            semester=semester,
            status=status,
            page=page,
            per_page=per_page,
        )
        return jsonify(
            {
                "items": [serialize_mark(m, threshold) for m in pagination.items],
                "passing_threshold": threshold,
                "pagination": _pagination_meta(pagination),
            }
        ), 200
    except Exception as exc:
        return _handle_service_error(exc)


@api_bp.route("/marks", methods=["POST"])
@login_required
@admin_required
def api_create_mark():
    """Create a new student-subject marks record."""
    try:
        mark = create_mark(_json_payload())
        return jsonify(
            {
                "message": "Marks recorded successfully.",
                "item": serialize_mark(mark),
            }
        ), 201
    except Exception as exc:
        return _handle_service_error(exc)


@api_bp.route("/marks/<int:mark_id>", methods=["PUT"])
@login_required
@admin_required
def api_update_mark(mark_id: int):
    """Update an existing marks record."""
    try:
        mark = update_mark(mark_id, _json_payload())
        return jsonify(
            {
                "message": "Marks updated successfully.",
                "item": serialize_mark(mark),
            }
        ), 200
    except Exception as exc:
        return _handle_service_error(exc)


# ---------------------------------------------------------------------------
# Attendance REST APIs
# ---------------------------------------------------------------------------

@api_bp.route("/attendance", methods=["GET"])
@login_required
@admin_required
def api_list_attendance():
    """Return paginated attendance records with USN, subject, semester, and status filters."""
    try:
        usn = request.args.get("usn", "").strip() or None
        subject_id = _optional_int_arg("subject_id")
        semester = _optional_int_arg("semester")
        category = request.args.get("category", "").strip() or None
        below_75 = request.args.get("below_75", "").lower() in {"1", "true", "yes"}
        page = _optional_int_arg("page") or 1
        per_page = _optional_int_arg("per_page") or current_app.config.get("DEFAULT_PAGE_SIZE", 10)

        pagination = list_attendance(
            search_usn=usn,
            subject_id=subject_id,
            semester=semester,
            category=category,
            below_75=below_75,
            page=page,
            per_page=per_page,
        )
        return jsonify(
            {
                "items": [serialize_attendance(a) for a in pagination.items],
                "pagination": _pagination_meta(pagination),
            }
        ), 200
    except Exception as exc:
        return _handle_service_error(exc)


@api_bp.route("/attendance", methods=["POST"])
@login_required
@admin_required
def api_create_attendance():
    """Create a new student-subject attendance record."""
    try:
        record = create_attendance(_json_payload())
        return jsonify(
            {
                "message": "Attendance recorded successfully.",
                "item": serialize_attendance(record),
            }
        ), 201
    except Exception as exc:
        return _handle_service_error(exc)


@api_bp.route("/attendance/<int:attendance_id>", methods=["PUT"])
@login_required
@admin_required
def api_update_attendance(attendance_id: int):
    """Update an existing attendance record and recalculate percentage."""
    try:
        record = update_attendance(attendance_id, _json_payload())
        return jsonify(
            {
                "message": "Attendance updated successfully.",
                "item": serialize_attendance(record),
            }
        ), 200
    except Exception as exc:
        return _handle_service_error(exc)


@api_bp.route("/dashboard/analytics", methods=["GET"])
@login_required
@admin_required
def api_dashboard_analytics():
    """Return live database-backed dashboard metrics and chart datasets."""
    return jsonify(get_dashboard_analytics(g.current_user)), 200
