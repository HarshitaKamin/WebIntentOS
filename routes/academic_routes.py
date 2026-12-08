"""
routes/academic_routes.py — Web UI routes for Students, Subjects, Marks, and Attendance.
"""

from flask import Blueprint, abort, current_app, render_template, request

from models import Student, Subject
from routes import admin_required, login_required
from services.academic_service import (
    NotFoundError,
    get_passing_threshold,
    get_student_filter_options,
    get_student_profile,
    list_attendance,
    list_marks,
    list_students,
    list_subjects,
    serialize_attendance,
    serialize_mark,
)

academic_bp = Blueprint("academic", __name__)


def _parse_int_query(name: str) -> int | None:
    raw = request.args.get(name, "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


@academic_bp.route("/students")
@login_required
@admin_required
def students_page():
    """Render the Student Management interface with search, filters, and pagination."""
    search = request.args.get("search", "").strip()
    semester = _parse_int_query("semester")
    branch = request.args.get("branch", "").strip()
    section = request.args.get("section", "").strip()
    page = _parse_int_query("page") or 1
    per_page = current_app.config.get("DEFAULT_PAGE_SIZE", 10)

    pagination = list_students(
        search=search or None,
        semester=semester,
        branch=branch or None,
        section=section or None,
        page=page,
        per_page=per_page,
    )
    filters = get_student_filter_options()

    return render_template(
        "students.html",
        active_page="students",
        pagination=pagination,
        students=pagination.items,
        filters=filters,
        current_filters={
            "search": search,
            "semester": semester,
            "branch": branch,
            "section": section,
        },
    )


@academic_bp.route("/students/<int:student_id>")
@login_required
@admin_required
def student_profile_page(student_id: int):
    """Render the detailed Student Profile page."""
    try:
        profile = get_student_profile(student_id)
    except NotFoundError:
        abort(404)

    return render_template(
        "student_profile.html",
        active_page="students",
        profile=profile,
    )


@academic_bp.route("/subjects")
@login_required
@admin_required
def subjects_page():
    """Render the Subject Management interface."""
    search = request.args.get("search", "").strip()
    semester = _parse_int_query("semester")
    branch = request.args.get("branch", "").strip()
    page = _parse_int_query("page") or 1
    per_page = current_app.config.get("DEFAULT_PAGE_SIZE", 10)

    pagination = list_subjects(
        search=search or None,
        semester=semester,
        branch=branch or None,
        page=page,
        per_page=per_page,
    )

    all_branches = sorted(
        {s.branch for s in Subject.query.with_entities(Subject.branch).distinct().all()}
    )
    all_semesters = sorted(
        {s.semester for s in Subject.query.with_entities(Subject.semester).distinct().all()}
    )

    return render_template(
        "subjects.html",
        active_page="subjects",
        pagination=pagination,
        subjects=pagination.items,
        branches=all_branches,
        semesters=all_semesters,
        current_filters={
            "search": search,
            "semester": semester,
            "branch": branch,
        },
    )


@academic_bp.route("/marks")
@login_required
@admin_required
def marks_page():
    """Render the Marks Management interface."""
    usn = request.args.get("usn", "").strip()
    subject_id = _parse_int_query("subject_id")
    semester = _parse_int_query("semester")
    status = request.args.get("status", "").strip().upper()
    page = _parse_int_query("page") or 1
    per_page = current_app.config.get("DEFAULT_PAGE_SIZE", 10)

    threshold = get_passing_threshold()
    pagination = list_marks(
        search_usn=usn or None,
        subject_id=subject_id,
        semester=semester,
        status=status or None,
        page=page,
        per_page=per_page,
    )

    rows = [serialize_mark(m, threshold) for m in pagination.items]
    all_students = Student.query.order_by(Student.usn.asc()).all()
    all_subjects = Subject.query.order_by(Subject.semester.asc(), Subject.subject_code.asc()).all()
    semesters = sorted({s.semester for s in all_subjects})

    return render_template(
        "marks.html",
        active_page="marks",
        pagination=pagination,
        rows=rows,
        students=all_students,
        subjects=all_subjects,
        semesters=semesters,
        passing_threshold=threshold,
        current_filters={
            "usn": usn,
            "subject_id": subject_id,
            "semester": semester,
            "status": status,
        },
    )


@academic_bp.route("/attendance")
@login_required
@admin_required
def attendance_page():
    """Render the Attendance Management interface."""
    usn = request.args.get("usn", "").strip()
    subject_id = _parse_int_query("subject_id")
    semester = _parse_int_query("semester")
    category = request.args.get("category", "").strip()
    below_75 = request.args.get("below_75", "") == "1"
    page = _parse_int_query("page") or 1
    per_page = current_app.config.get("DEFAULT_PAGE_SIZE", 10)

    pagination = list_attendance(
        search_usn=usn or None,
        subject_id=subject_id,
        semester=semester,
        category=category or None,
        below_75=below_75,
        page=page,
        per_page=per_page,
    )

    rows = [serialize_attendance(a) for a in pagination.items]
    all_students = Student.query.order_by(Student.usn.asc()).all()
    all_subjects = Subject.query.order_by(Subject.semester.asc(), Subject.subject_code.asc()).all()
    semesters = sorted({s.semester for s in all_subjects})

    return render_template(
        "attendance.html",
        active_page="attendance",
        pagination=pagination,
        rows=rows,
        students=all_students,
        subjects=all_subjects,
        semesters=semesters,
        current_filters={
            "usn": usn,
            "subject_id": subject_id,
            "semester": semester,
            "category": category,
            "below_75": below_75,
        },
    )
