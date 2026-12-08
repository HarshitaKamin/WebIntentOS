"""
services/academic_service.py — Validated CRUD, analytics, and profile services.

Handles all database-backed operations for Students, Subjects, Marks,
Attendance, Student Profiles, and Dashboard Analytics.
"""

from flask import current_app, has_app_context
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from models import Attendance, AuditLog, Mark, Student, Subject, User, Workflow, WorkflowExecution, db


class ValidationError(ValueError):
    """Raised when incoming payload fails domain validation."""


class NotFoundError(LookupError):
    """Raised when a requested record does not exist."""


class ConflictError(ValueError):
    """Raised when a uniqueness constraint (e.g., duplicate USN) is violated."""


def get_passing_threshold() -> float:
    """Return the configured passing marks percentage (default 40.0%)."""
    if has_app_context():
        return float(current_app.config.get("PASSING_MARKS_PERCENTAGE", 40.0))
    return 40.0


def get_attendance_category(percentage: float) -> str:
    """Categorize attendance percentage into demonstration status buckets."""
    if percentage >= 90.0:
        return "Excellent"
    if percentage >= 75.0:
        return "Good"
    return "Low Attendance"


def _parse_int(value, field_name: str, minimum: int | None = None, maximum: int | None = None) -> int:
    """Parse and range-check an integer parameter."""
    if value is None or str(value).strip() == "":
        raise ValidationError(f"{field_name} is required.")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{field_name} must be a valid integer.") from exc

    if minimum is not None and parsed < minimum:
        raise ValidationError(f"{field_name} must be at least {minimum}.")
    if maximum is not None and parsed > maximum:
        raise ValidationError(f"{field_name} must be at most {maximum}.")
    return parsed


def _parse_float(value, field_name: str, minimum: float | None = None) -> float:
    """Parse and range-check a numeric float parameter."""
    if value is None or str(value).strip() == "":
        raise ValidationError(f"{field_name} is required.")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{field_name} must be a valid number.") from exc

    if minimum is not None and parsed < minimum:
        raise ValidationError(f"{field_name} cannot be less than {minimum}.")
    return parsed


# ---------------------------------------------------------------------------
# Serialization Helpers
# ---------------------------------------------------------------------------

def serialize_student(student: Student) -> dict:
    """Serialize a Student ORM instance into JSON-safe dictionary form."""
    return {
        "id": student.id,
        "usn": student.usn,
        "name": student.name,
        "branch": student.branch,
        "semester": student.semester,
        "section": student.section,
        "email": student.email,
        "phone": student.phone,
        "created_at": student.created_at.isoformat() if student.created_at else None,
    }


def serialize_subject(subject: Subject) -> dict:
    """Serialize a Subject ORM instance into JSON-safe dictionary form."""
    return {
        "id": subject.id,
        "subject_code": subject.subject_code,
        "subject_name": subject.subject_name,
        "semester": subject.semester,
        "branch": subject.branch,
        "credits": subject.credits,
    }


def serialize_mark(mark: Mark, passing_threshold: float | None = None) -> dict:
    """Serialize a Mark record with computed percentage and pass/fail status."""
    threshold = passing_threshold if passing_threshold is not None else get_passing_threshold()
    passed = mark.is_passed(threshold)
    return {
        "id": mark.id,
        "student_id": mark.student_id,
        "subject_id": mark.subject_id,
        "student_usn": mark.student.usn if mark.student else None,
        "student_name": mark.student.name if mark.student else None,
        "semester": mark.student.semester if mark.student else None,
        "subject_code": mark.subject.subject_code if mark.subject else None,
        "subject_name": mark.subject.subject_name if mark.subject else None,
        "marks_obtained": round(float(mark.marks_obtained), 2),
        "max_marks": round(float(mark.max_marks), 2),
        "percentage": mark.percentage,
        "passed": passed,
        "status": "Pass" if passed else "Fail",
        "created_at": mark.created_at.isoformat() if mark.created_at else None,
    }


def serialize_attendance(record: Attendance) -> dict:
    """Serialize an Attendance record with computed status category."""
    pct = round(float(record.percentage), 2)
    return {
        "id": record.id,
        "student_id": record.student_id,
        "subject_id": record.subject_id,
        "student_usn": record.student.usn if record.student else None,
        "student_name": record.student.name if record.student else None,
        "semester": record.student.semester if record.student else None,
        "subject_code": record.subject.subject_code if record.subject else None,
        "subject_name": record.subject.subject_name if record.subject else None,
        "classes_held": record.classes_held,
        "classes_attended": record.classes_attended,
        "percentage": pct,
        "status": get_attendance_category(pct),
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
    }


# ---------------------------------------------------------------------------
# Student CRUD & Queries
# ---------------------------------------------------------------------------

def list_students(
    search: str | None = None,
    semester: int | None = None,
    branch: str | None = None,
    section: str | None = None,
    page: int = 1,
    per_page: int = 10,
):
    """Return a Flask-SQLAlchemy pagination object of filtered students."""
    query = Student.query

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Student.name.ilike(term),
                Student.usn.ilike(term),
                Student.email.ilike(term),
            )
        )
    if semester is not None:
        query = query.filter(Student.semester == semester)
    if branch and branch.strip():
        query = query.filter(Student.branch == branch.strip().upper())
    if section and section.strip():
        query = query.filter(Student.section == section.strip().upper())

    return query.order_by(Student.semester.asc(), Student.usn.asc()).paginate(
        page=max(1, page),
        per_page=max(1, min(per_page, 100)),
        error_out=False,
    )


def get_student_filter_options() -> dict[str, list]:
    """Return distinct branches, semesters, and sections currently in the database."""
    branches = [r[0] for r in db.session.query(Student.branch).distinct().order_by(Student.branch).all()]
    semesters = [r[0] for r in db.session.query(Student.semester).distinct().order_by(Student.semester).all()]
    sections = [r[0] for r in db.session.query(Student.section).distinct().order_by(Student.section).all()]
    return {"branches": branches, "semesters": semesters, "sections": sections}


def create_student(data: dict) -> Student:
    """Validate and insert a new Student record, preventing duplicate USN/email."""
    usn = (data.get("usn") or "").strip().upper()
    name = (data.get("name") or "").strip()
    branch = (data.get("branch") or "").strip().upper()
    section = (data.get("section") or "").strip().upper()
    email = (data.get("email") or "").strip().lower()
    phone = (data.get("phone") or "").strip() or None
    semester = _parse_int(data.get("semester"), "Semester", minimum=1, maximum=8)

    if not usn:
        raise ValidationError("USN is required.")
    if not name:
        raise ValidationError("Student name is required.")
    if not branch:
        raise ValidationError("Branch is required.")
    if not section:
        raise ValidationError("Section is required.")
    if not email or "@" not in email:
        raise ValidationError("A valid email address is required.")

    if Student.query.filter_by(usn=usn).first():
        raise ConflictError(f"A student with USN '{usn}' already exists.")
    if Student.query.filter_by(email=email).first():
        raise ConflictError(f"A student with email '{email}' already exists.")

    try:
        student = Student(
            usn=usn,
            name=name,
            branch=branch,
            semester=semester,
            section=section,
            email=email,
            phone=phone,
        )
        db.session.add(student)
        db.session.commit()
        return student
    except IntegrityError as exc:
        db.session.rollback()
        raise ConflictError("Student USN or email already exists.") from exc
    except SQLAlchemyError:
        db.session.rollback()
        raise


def update_student(student_id: int, data: dict) -> Student:
    """Update an existing Student record with duplicate and field checks."""
    student = db.session.get(Student, student_id)
    if student is None:
        raise NotFoundError("Student not found.")

    usn = (data.get("usn") if "usn" in data else student.usn) or ""
    usn = usn.strip().upper()
    name = (data.get("name") if "name" in data else student.name) or ""
    name = name.strip()
    branch = (data.get("branch") if "branch" in data else student.branch) or ""
    branch = branch.strip().upper()
    section = (data.get("section") if "section" in data else student.section) or ""
    section = section.strip().upper()
    email = (data.get("email") if "email" in data else student.email) or ""
    email = email.strip().lower()
    phone = data.get("phone", student.phone)
    phone = (phone or "").strip() or None
    semester = _parse_int(
        data.get("semester", student.semester), "Semester", minimum=1, maximum=8
    )

    if not usn or not name or not branch or not section or "@" not in email:
        raise ValidationError("All required student fields must be valid.")

    dup_usn = Student.query.filter(Student.usn == usn, Student.id != student_id).first()
    if dup_usn:
        raise ConflictError(f"Another student with USN '{usn}' already exists.")
    dup_email = Student.query.filter(Student.email == email, Student.id != student_id).first()
    if dup_email:
        raise ConflictError(f"Another student with email '{email}' already exists.")

    try:
        student.usn = usn
        student.name = name
        student.branch = branch
        student.semester = semester
        student.section = section
        student.email = email
        student.phone = phone
        db.session.commit()
        return student
    except IntegrityError as exc:
        db.session.rollback()
        raise ConflictError("Duplicate USN or email.") from exc
    except SQLAlchemyError:
        db.session.rollback()
        raise


def delete_student(student_id: int) -> None:
    """Delete a student and cascade-remove their marks and attendance records."""
    student = db.session.get(Student, student_id)
    if student is None:
        raise NotFoundError("Student not found.")
    try:
        db.session.delete(student)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        raise


def get_student_profile(student_id: int) -> dict:
    """Build complete academic profile data for a single student."""
    student = db.session.get(Student, student_id)
    if student is None:
        raise NotFoundError("Student not found.")

    threshold = get_passing_threshold()
    subjects = (
        Subject.query.filter_by(semester=student.semester, branch=student.branch)
        .order_by(Subject.subject_code.asc())
        .all()
    )

    marks_records = (
        Mark.query.filter_by(student_id=student.id)
        .join(Subject)
        .order_by(Subject.subject_code.asc())
        .all()
    )
    attendance_records = (
        Attendance.query.filter_by(student_id=student.id)
        .join(Subject)
        .order_by(Subject.subject_code.asc())
        .all()
    )

    serialized_marks = [serialize_mark(m, threshold) for m in marks_records]
    serialized_attendance = [serialize_attendance(a) for a in attendance_records]

    failed_subjects = [m for m in serialized_marks if not m["passed"]]
    attendance_warnings = [a for a in serialized_attendance if a["percentage"] < 75.0]

    avg_marks = (
        round(sum(m["percentage"] for m in serialized_marks) / len(serialized_marks), 2)
        if serialized_marks
        else None
    )
    avg_attendance = (
        round(sum(a["percentage"] for a in serialized_attendance) / len(serialized_attendance), 2)
        if serialized_attendance
        else None
    )

    return {
        "student": serialize_student(student),
        "subjects": [serialize_subject(s) for s in subjects],
        "marks": serialized_marks,
        "attendance": serialized_attendance,
        "failed_subjects": failed_subjects,
        "attendance_warnings": attendance_warnings,
        "passing_threshold": threshold,
        "overall": {
            "average_marks": avg_marks,
            "average_attendance": avg_attendance,
            "attendance_status": (
                get_attendance_category(avg_attendance)
                if avg_attendance is not None
                else "No Records"
            ),
            "total_subjects_evaluated": len(serialized_marks),
            "failed_count": len(failed_subjects),
            "academic_status": (
                "No Marks"
                if not serialized_marks
                else ("Fail" if failed_subjects else "Pass")
            ),
        },
    }


# ---------------------------------------------------------------------------
# Subject CRUD & Queries
# ---------------------------------------------------------------------------

def list_subjects(
    search: str | None = None,
    semester: int | None = None,
    branch: str | None = None,
    page: int = 1,
    per_page: int = 10,
):
    """Return paginated Subject records matching search/filter parameters."""
    query = Subject.query

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Subject.subject_code.ilike(term),
                Subject.subject_name.ilike(term),
            )
        )
    if semester is not None:
        query = query.filter(Subject.semester == semester)
    if branch and branch.strip():
        query = query.filter(Subject.branch == branch.strip().upper())

    return query.order_by(Subject.semester.asc(), Subject.subject_code.asc()).paginate(
        page=max(1, page),
        per_page=max(1, min(per_page, 100)),
        error_out=False,
    )


def create_subject(data: dict) -> Subject:
    """Validate and insert a new Subject, preventing duplicate subject codes."""
    code = (data.get("subject_code") or "").strip().upper()
    name = (data.get("subject_name") or "").strip()
    branch = (data.get("branch") or "").strip().upper()
    semester = _parse_int(data.get("semester"), "Semester", minimum=1, maximum=8)
    credits = _parse_int(data.get("credits", 4), "Credits", minimum=1, maximum=20)

    if not code:
        raise ValidationError("Subject code is required.")
    if not name:
        raise ValidationError("Subject name is required.")
    if not branch:
        raise ValidationError("Branch is required.")

    if Subject.query.filter_by(subject_code=code).first():
        raise ConflictError(f"Subject code '{code}' already exists.")

    try:
        subject = Subject(
            subject_code=code,
            subject_name=name,
            semester=semester,
            branch=branch,
            credits=credits,
        )
        db.session.add(subject)
        db.session.commit()
        return subject
    except IntegrityError as exc:
        db.session.rollback()
        raise ConflictError(f"Subject code '{code}' already exists.") from exc
    except SQLAlchemyError:
        db.session.rollback()
        raise


def update_subject(subject_id: int, data: dict) -> Subject:
    """Update an existing Subject record."""
    subject = db.session.get(Subject, subject_id)
    if subject is None:
        raise NotFoundError("Subject not found.")

    code = (data.get("subject_code") if "subject_code" in data else subject.subject_code) or ""
    code = code.strip().upper()
    name = (data.get("subject_name") if "subject_name" in data else subject.subject_name) or ""
    name = name.strip()
    branch = (data.get("branch") if "branch" in data else subject.branch) or ""
    branch = branch.strip().upper()
    semester = _parse_int(
        data.get("semester", subject.semester), "Semester", minimum=1, maximum=8
    )
    credits = _parse_int(
        data.get("credits", subject.credits), "Credits", minimum=1, maximum=20
    )

    if not code or not name or not branch:
        raise ValidationError("Subject code, name, and branch are required.")

    dup = Subject.query.filter(Subject.subject_code == code, Subject.id != subject_id).first()
    if dup:
        raise ConflictError(f"Another subject with code '{code}' already exists.")

    try:
        subject.subject_code = code
        subject.subject_name = name
        subject.branch = branch
        subject.semester = semester
        subject.credits = credits
        db.session.commit()
        return subject
    except IntegrityError as exc:
        db.session.rollback()
        raise ConflictError("Duplicate subject code.") from exc
    except SQLAlchemyError:
        db.session.rollback()
        raise


def delete_subject(subject_id: int) -> None:
    """Delete a Subject record."""
    subject = db.session.get(Subject, subject_id)
    if subject is None:
        raise NotFoundError("Subject not found.")
    try:
        db.session.delete(subject)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        raise


# ---------------------------------------------------------------------------
# Marks CRUD & Queries
# ---------------------------------------------------------------------------

def list_marks(
    search_usn: str | None = None,
    subject_id: int | None = None,
    semester: int | None = None,
    status: str | None = None,
    page: int = 1,
    per_page: int = 10,
):
    """Return paginated Mark records with optional USN, subject, semester, and pass/fail filters."""
    threshold = get_passing_threshold()
    query = Mark.query.join(Student).join(Subject)

    if search_usn and search_usn.strip():
        term = f"%{search_usn.strip()}%"
        query = query.filter(
            or_(Student.usn.ilike(term), Student.name.ilike(term))
        )
    if subject_id is not None:
        query = query.filter(Mark.subject_id == subject_id)
    if semester is not None:
        query = query.filter(Student.semester == semester)
    if status and status.strip().upper() in {"PASS", "FAIL"}:
        ratio_expr = (Mark.marks_obtained / Mark.max_marks) * 100.0
        if status.strip().upper() == "PASS":
            query = query.filter(ratio_expr >= threshold)
        else:
            query = query.filter(ratio_expr < threshold)

    return query.order_by(Student.usn.asc(), Subject.subject_code.asc()).paginate(
        page=max(1, page),
        per_page=max(1, min(per_page, 100)),
        error_out=False,
    )


def create_mark(data: dict) -> Mark:
    """Validate and insert a Mark record, preventing duplicate student-subject pairs."""
    student_id = _parse_int(data.get("student_id"), "Student", minimum=1)
    subject_id = _parse_int(data.get("subject_id"), "Subject", minimum=1)
    max_marks = _parse_float(data.get("max_marks", 100.0), "Maximum marks", minimum=0.01)
    marks_obtained = _parse_float(data.get("marks_obtained"), "Marks obtained", minimum=0.0)

    if marks_obtained > max_marks:
        raise ValidationError("Marks obtained cannot exceed maximum marks.")

    if db.session.get(Student, student_id) is None:
        raise NotFoundError("Selected student does not exist.")
    if db.session.get(Subject, subject_id) is None:
        raise NotFoundError("Selected subject does not exist.")

    existing = Mark.query.filter_by(student_id=student_id, subject_id=subject_id).first()
    if existing:
        raise ConflictError("Marks record already exists for this student and subject.")

    try:
        mark = Mark(
            student_id=student_id,
            subject_id=subject_id,
            marks_obtained=marks_obtained,
            max_marks=max_marks,
        )
        db.session.add(mark)
        db.session.commit()
        return mark
    except IntegrityError as exc:
        db.session.rollback()
        raise ConflictError("Duplicate marks record for student and subject.") from exc
    except SQLAlchemyError:
        db.session.rollback()
        raise


def update_mark(mark_id: int, data: dict) -> Mark:
    """Update marks_obtained and/or max_marks for an existing Mark record."""
    mark = db.session.get(Mark, mark_id)
    if mark is None:
        raise NotFoundError("Marks record not found.")

    max_marks = _parse_float(
        data.get("max_marks", mark.max_marks), "Maximum marks", minimum=0.01
    )
    marks_obtained = _parse_float(
        data.get("marks_obtained", mark.marks_obtained), "Marks obtained", minimum=0.0
    )

    if marks_obtained > max_marks:
        raise ValidationError("Marks obtained cannot exceed maximum marks.")

    try:
        mark.max_marks = max_marks
        mark.marks_obtained = marks_obtained
        db.session.commit()
        return mark
    except SQLAlchemyError:
        db.session.rollback()
        raise


# ---------------------------------------------------------------------------
# Attendance CRUD & Queries
# ---------------------------------------------------------------------------

def list_attendance(
    search_usn: str | None = None,
    subject_id: int | None = None,
    semester: int | None = None,
    category: str | None = None,
    below_75: bool = False,
    page: int = 1,
    per_page: int = 10,
):
    """Return paginated Attendance records with filtering options."""
    query = Attendance.query.join(Student).join(Subject)

    if search_usn and search_usn.strip():
        term = f"%{search_usn.strip()}%"
        query = query.filter(
            or_(Student.usn.ilike(term), Student.name.ilike(term))
        )
    if subject_id is not None:
        query = query.filter(Attendance.subject_id == subject_id)
    if semester is not None:
        query = query.filter(Student.semester == semester)
    if below_75:
        query = query.filter(Attendance.percentage < 75.0)
    elif category and category.strip():
        cat = category.strip().lower()
        if cat == "excellent":
            query = query.filter(Attendance.percentage >= 90.0)
        elif cat == "good":
            query = query.filter(Attendance.percentage >= 75.0, Attendance.percentage < 90.0)
        elif cat in {"low", "low attendance"}:
            query = query.filter(Attendance.percentage < 75.0)

    return query.order_by(Attendance.percentage.asc(), Student.usn.asc()).paginate(
        page=max(1, page),
        per_page=max(1, min(per_page, 100)),
        error_out=False,
    )


def create_attendance(data: dict) -> Attendance:
    """Validate and insert an Attendance record with automatic percentage calculation."""
    student_id = _parse_int(data.get("student_id"), "Student", minimum=1)
    subject_id = _parse_int(data.get("subject_id"), "Subject", minimum=1)
    classes_held = _parse_int(data.get("classes_held"), "Classes held", minimum=0)
    classes_attended = _parse_int(data.get("classes_attended"), "Classes attended", minimum=0)

    if classes_attended > classes_held:
        raise ValidationError("Classes attended cannot exceed classes held.")

    if db.session.get(Student, student_id) is None:
        raise NotFoundError("Selected student does not exist.")
    if db.session.get(Subject, subject_id) is None:
        raise NotFoundError("Selected subject does not exist.")

    existing = Attendance.query.filter_by(student_id=student_id, subject_id=subject_id).first()
    if existing:
        raise ConflictError("Attendance record already exists for this student and subject.")

    try:
        record = Attendance(
            student_id=student_id,
            subject_id=subject_id,
            classes_held=classes_held,
            classes_attended=classes_attended,
        )
        db.session.add(record)
        db.session.commit()
        return record
    except IntegrityError as exc:
        db.session.rollback()
        raise ConflictError("Duplicate attendance record for student and subject.") from exc
    except SQLAlchemyError:
        db.session.rollback()
        raise


def update_attendance(attendance_id: int, data: dict) -> Attendance:
    """Update classes held/attended and automatically recalculate percentage."""
    record = db.session.get(Attendance, attendance_id)
    if record is None:
        raise NotFoundError("Attendance record not found.")

    classes_held = _parse_int(
        data.get("classes_held", record.classes_held), "Classes held", minimum=0
    )
    classes_attended = _parse_int(
        data.get("classes_attended", record.classes_attended), "Classes attended", minimum=0
    )

    if classes_attended > classes_held:
        raise ValidationError("Classes attended cannot exceed classes held.")

    try:
        record.classes_held = classes_held
        record.classes_attended = classes_attended
        record.recalculate_percentage()
        db.session.commit()
        return record
    except SQLAlchemyError:
        db.session.rollback()
        raise


# ---------------------------------------------------------------------------
# Dashboard Analytics (100% DB-backed)
# ---------------------------------------------------------------------------

def get_dashboard_analytics(user: User | None = None) -> dict:
    """Compute real-time summary metrics, workflow stats, and chart datasets from SQLite."""
    threshold = get_passing_threshold()

    total_students = Student.query.count()
    total_subjects = Subject.query.count()
    registered_users = User.query.count()

    avg_marks_raw = db.session.query(
        func.avg((Mark.marks_obtained / Mark.max_marks) * 100.0)
    ).scalar()
    average_marks = round(float(avg_marks_raw), 2) if avg_marks_raw is not None else 0.0

    # Distinct students who failed at least one subject
    failed_student_ids = {
        row[0]
        for row in db.session.query(Mark.student_id)
        .filter(((Mark.marks_obtained / Mark.max_marks) * 100.0) < threshold)
        .distinct()
        .all()
    }
    evaluated_student_ids = {
        row[0] for row in db.session.query(Mark.student_id).distinct().all()
    }
    passed_students_count = len(evaluated_student_ids - failed_student_ids)
    failed_students_count = len(failed_student_ids)

    # Attendance distribution across students (by average attendance percentage)
    student_avg_attendance = (
        db.session.query(
            Attendance.student_id,
            func.avg(Attendance.percentage).label("avg_pct"),
        )
        .group_by(Attendance.student_id)
        .all()
    )
    excellent_count = 0
    good_count = 0
    low_attendance_count = 0
    for _sid, avg_pct in student_avg_attendance:
        pct = float(avg_pct)
        if pct >= 90.0:
            excellent_count += 1
        elif pct >= 75.0:
            good_count += 1
        else:
            low_attendance_count += 1

    # Student distribution by semester
    sem_rows = (
        db.session.query(Student.semester, func.count(Student.id))
        .group_by(Student.semester)
        .order_by(Student.semester.asc())
        .all()
    )
    semester_labels = [f"Sem {sem}" for sem, _cnt in sem_rows]
    semester_counts = [cnt for _sem, cnt in sem_rows]

    # Workflow execution & audit statistics (RBAC-scoped)
    is_super = user is not None and user.role == "SUPER_ADMIN"
    wf_query = Workflow.query
    exec_query = WorkflowExecution.query
    audit_query = AuditLog.query
    if user is not None and not is_super:
        wf_query = wf_query.filter_by(user_id=user.id)
        exec_query = exec_query.filter_by(user_id=user.id)
        audit_query = audit_query.filter_by(user_id=user.id)

    total_workflows = wf_query.count()
    total_executions = exec_query.count()
    completed_executions = exec_query.filter_by(status="COMPLETED").count()
    failed_executions = exec_query.filter(
        WorkflowExecution.status.in_(["FAILED", "PARTIALLY_COMPLETED", "BLOCKED"])
    ).count()
    success_rate = round((completed_executions / total_executions) * 100.0, 1) if total_executions else 0.0
    failure_rate = round((failed_executions / total_executions) * 100.0, 1) if total_executions else 0.0

    # Top intent usage statistics from AuditLog
    intent_rows = (
        audit_query.with_entities(AuditLog.detected_intent, func.count(AuditLog.id))
        .group_by(AuditLog.detected_intent)
        .order_by(func.count(AuditLog.id).desc())
        .limit(6)
        .all()
    )
    intent_labels = [row[0] for row in intent_rows]
    intent_counts = [row[1] for row in intent_rows]

    # Recent audit activities
    recent_audits = audit_query.order_by(AuditLog.created_at.desc()).limit(6).all()
    recent_activities = [
        {
            "id": log.id,
            "audit_uuid": log.audit_uuid,
            "workflow_id": log.workflow_id,
            "intent": log.detected_intent,
            "instruction": log.original_request,
            "status": log.status,
            "execution_status": log.execution_status,
            "result_count": log.result_count,
            "user_email": log.user.email if log.user else "System",
            "created_at": log.created_at.strftime("%Y-%m-%d %H:%M:%S") if log.created_at else "",
        }
        for log in recent_audits
    ]

    return {
        "metrics": {
            "total_students": total_students,
            "total_subjects": total_subjects,
            "average_marks": average_marks,
            "failed_students": failed_students_count,
            "low_attendance_students": low_attendance_count,
            "registered_users": registered_users,
            "passing_threshold": threshold,
            "total_workflows": total_workflows,
            "total_executions": total_executions,
            "completed_executions": completed_executions,
            "failed_executions": failed_executions,
            "success_rate": success_rate,
            "failure_rate": failure_rate,
        },
        "charts": {
            "semester_distribution": {
                "labels": semester_labels,
                "counts": semester_counts,
            },
            "attendance_distribution": {
                "labels": ["Excellent (>=90%)", "Good (75%-89%)", "Low (<75%)"],
                "counts": [excellent_count, good_count, low_attendance_count],
            },
            "pass_fail_distribution": {
                "labels": ["Passed All Subjects", "Failed >=1 Subject"],
                "counts": [passed_students_count, failed_students_count],
            },
            "intent_usage": {
                "labels": intent_labels,
                "counts": intent_counts,
            },
            "execution_outcomes": {
                "labels": ["Succeeded", "Failed / Blocked"],
                "counts": [completed_executions, failed_executions],
            },
        },
        "recent_activities": recent_activities,
    }
