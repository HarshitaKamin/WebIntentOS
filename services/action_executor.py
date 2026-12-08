"""
services/action_executor.py — Executes predefined, registered workflow actions
against the real SQLite database via SQLAlchemy ORM.

Arbitrary code execution and dynamic raw SQL are strictly prohibited.
"""

from datetime import datetime, timezone
from models import Attendance, Mark, Student, Subject, db
from services.academic_service import (
    get_attendance_category,
    get_passing_threshold,
    get_student_profile,
)
from services.execution_context import ExecutionContext


class UnsupportedActionError(ValueError):
    """Raised when a workflow attempts to run an unsupported or blocked action."""


def _compare(value: float, operator: str, target: float | None, params: dict) -> bool:
    if operator == "<":
        return value < float(target)
    if operator == "<=":
        return value <= float(target)
    if operator == ">":
        return value > float(target)
    if operator == ">=":
        return value >= float(target)
    if operator == "=":
        return value == float(target)
    if operator == "BETWEEN":
        lo = float(params.get("attendance_min", params.get("marks_min", 0)))
        hi = float(params.get("attendance_max", params.get("marks_max", 100)))
        return lo <= value <= hi
    return True


def _serialize_safe_student(st: Student) -> dict:
    return {
        "id": st.id,
        "usn": st.usn,
        "name": st.name,
        "branch": st.branch,
        "semester": st.semester,
        "section": st.section,
    }


def _upstream_student_ids(dep_outputs: dict, context: ExecutionContext) -> list[int] | None:
    """Resolve upstream student IDs if a student filter/search step already ran."""
    for key in ("filtered_students", "matched_students", "student_records"):
        rows = dep_outputs.get(key)
        if rows is None:
            rows = context.get_output(key)
        if isinstance(rows, list):
            return [r["id"] for r in rows if "id" in r]
    return None


def _execute_fetch_students(params: dict, _deps: dict, context: ExecutionContext) -> list[dict]:
    query = Student.query
    if params.get("branch"):
        query = query.filter_by(branch=str(params["branch"]).strip().upper())
    if params.get("semester") is not None:
        query = query.filter_by(semester=int(params["semester"]))
    if params.get("section"):
        query = query.filter_by(section=str(params["section"]).strip().upper())
    rows = query.order_by(Student.semester.asc(), Student.usn.asc()).limit(context.max_rows).all()
    return [_serialize_safe_student(s) for s in rows]


def _execute_search_student(params: dict, _deps: dict, context: ExecutionContext) -> list[dict]:
    query = Student.query
    usn = (params.get("usn") or "").strip().upper()
    name = (params.get("student_name") or "").strip()
    if usn:
        query = query.filter_by(usn=usn)
    elif name:
        query = query.filter(Student.name.ilike(f"%{name}%"))
    if params.get("branch"):
        query = query.filter_by(branch=str(params["branch"]).strip().upper())
    if params.get("semester") is not None:
        query = query.filter_by(semester=int(params["semester"]))
    rows = query.order_by(Student.usn.asc()).limit(context.max_rows).all()
    return [_serialize_safe_student(s) for s in rows]


def _execute_filter_students(params: dict, deps: dict, context: ExecutionContext) -> list[dict]:
    records = deps.get("student_records")
    if records is None:
        records = context.get_output("student_records")
    if records is None:
        records = _execute_fetch_students(params, deps, context)

    sem = params.get("semester")
    branch = params.get("branch")
    section = params.get("section")
    neg_sec = params.get("negated_section")

    filtered = []
    for row in records:
        if sem is not None and row.get("semester") != int(sem):
            continue
        if branch and row.get("branch") != str(branch).upper():
            continue
        if section and row.get("section") != str(section).upper():
            continue
        if neg_sec and row.get("section") == str(neg_sec).upper():
            continue
        filtered.append(row)
    return filtered


def _execute_get_student_profile(params: dict, deps: dict, _context: ExecutionContext) -> dict:
    matched = deps.get("matched_students") or []
    student_id = matched[0]["id"] if matched else None
    if student_id is None and params.get("usn"):
        st = Student.query.filter_by(usn=str(params["usn"]).strip().upper()).first()
        student_id = st.id if st else None
    if student_id is None:
        raise ValueError("No matching student found to load profile.")

    profile = get_student_profile(student_id)
    # Strip sensitive personal contact fields in console summary
    safe_student = {
        k: v
        for k, v in profile["student"].items()
        if k in {"id", "usn", "name", "branch", "semester", "section"}
    }
    profile["student"] = safe_student
    return profile


def _execute_fetch_subjects(params: dict, _deps: dict, context: ExecutionContext) -> list[dict]:
    query = Subject.query
    if params.get("semester") is not None:
        query = query.filter_by(semester=int(params["semester"]))
    if params.get("branch"):
        query = query.filter_by(branch=str(params["branch"]).strip().upper())
    rows = query.order_by(Subject.semester.asc(), Subject.subject_code.asc()).limit(context.max_rows).all()
    return [
        {
            "id": s.id,
            "subject_code": s.subject_code,
            "subject_name": s.subject_name,
            "semester": s.semester,
            "branch": s.branch,
            "credits": s.credits,
        }
        for s in rows
    ]


def _execute_search_subjects(params: dict, deps: dict, context: ExecutionContext) -> list[dict]:
    records = deps.get("subject_records") or context.get_output("subject_records") or []
    sem = params.get("semester")
    branch = params.get("branch")
    code = (params.get("subject_code") or "").strip().upper()
    name = (params.get("subject_name") or "").strip().lower()

    results = []
    for sub in records:
        if sem is not None and sub.get("semester") != int(sem):
            continue
        if branch and sub.get("branch") != str(branch).upper():
            continue
        if code and sub.get("subject_code") != code:
            continue
        if name and name not in sub.get("subject_name", "").lower():
            continue
        results.append(sub)
    return results


def _execute_get_subject_details(params: dict, deps: dict, context: ExecutionContext) -> dict:
    matches = _execute_search_subjects(params, deps, context)
    if not matches:
        raise ValueError("No matching subject found.")
    return matches[0]


def _execute_fetch_marks(params: dict, deps: dict, context: ExecutionContext) -> list[dict]:
    query = Mark.query.join(Student).join(Subject)
    student_ids = _upstream_student_ids(deps, context)
    if student_ids is not None:
        if not student_ids:
            return []
        query = query.filter(Mark.student_id.in_(student_ids))
    if params.get("usn"):
        query = query.filter(Student.usn == str(params["usn"]).strip().upper())
    if params.get("subject_code"):
        query = query.filter(Subject.subject_code == str(params["subject_code"]).strip().upper())
    if params.get("semester") is not None:
        query = query.filter(Student.semester == int(params["semester"]))

    threshold = get_passing_threshold()
    rows = query.order_by(Student.usn.asc(), Subject.subject_code.asc()).limit(context.max_rows).all()
    return [
        {
            "id": m.student_id,
            "mark_id": m.id,
            "usn": m.student.usn,
            "name": m.student.name,
            "branch": m.student.branch,
            "semester": m.student.semester,
            "section": m.student.section,
            "subject_code": m.subject.subject_code,
            "subject_name": m.subject.subject_name,
            "subject": f"{m.subject.subject_code} - {m.subject.subject_name}",
            "marks_obtained": round(float(m.marks_obtained), 2),
            "max_marks": round(float(m.max_marks), 2),
            "percentage": m.percentage,
            "passed": m.is_passed(threshold),
            "status": "Pass" if m.is_passed(threshold) else "Fail",
        }
        for m in rows
    ]


def _execute_calculate_performance(params: dict, deps: dict, context: ExecutionContext) -> list[dict]:
    marks_rows = deps.get("marks_records") or context.get_output("marks_records") or []
    grouped: dict[int, dict] = {}
    for row in marks_rows:
        sid = row["id"]
        bucket = grouped.setdefault(
            sid,
            {
                "id": sid,
                "usn": row["usn"],
                "name": row["name"],
                "branch": row["branch"],
                "semester": row["semester"],
                "section": row["section"],
                "subjects_evaluated": 0,
                "failed_count": 0,
                "failed_subjects": [],
                "_pct_sum": 0.0,
                "_obtained_sum": 0.0,
                "_max_sum": 0.0,
            },
        )
        bucket["subjects_evaluated"] += 1
        bucket["_pct_sum"] += float(row["percentage"])
        bucket["_obtained_sum"] += float(row["marks_obtained"])
        bucket["_max_sum"] += float(row["max_marks"])
        if not row["passed"]:
            bucket["failed_count"] += 1
            bucket["failed_subjects"].append(row["subject_code"])

    summary = []
    for b in grouped.values():
        avg_pct = round(b["_pct_sum"] / b["subjects_evaluated"], 2) if b["subjects_evaluated"] else 0.0
        summary.append(
            {
                "id": b["id"],
                "usn": b["usn"],
                "name": b["name"],
                "branch": b["branch"],
                "semester": b["semester"],
                "section": b["section"],
                "subject": f"Overall ({b['subjects_evaluated']} subjects)",
                "subjects_evaluated": b["subjects_evaluated"],
                "average_marks": avg_pct,
                "percentage": avg_pct,
                "marks_obtained": round(b["_obtained_sum"], 2),
                "max_marks": round(b["_max_sum"], 2),
                "failed_count": b["failed_count"],
                "failed_subjects": ", ".join(b["failed_subjects"]) if b["failed_subjects"] else "None",
                "status": "Pass" if b["failed_count"] == 0 else "Fail",
            }
        )
    return sorted(summary, key=lambda r: r["usn"])


def _execute_filter_marks(params: dict, deps: dict, context: ExecutionContext) -> list[dict]:
    # Prefer subject-level records when filtering a specific subject, otherwise student summary
    raw_marks = deps.get("marks_records") or context.get_output("marks_records") or []
    perf_rows = deps.get("performance_summary") or context.get_output("performance_summary")

    subject_code = (params.get("subject_code") or "").strip().upper()
    if subject_code:
        source_rows = [r for r in raw_marks if r.get("subject_code") == subject_code]
    elif perf_rows is not None:
        source_rows = perf_rows
    else:
        source_rows = _execute_calculate_performance({}, {"marks_records": raw_marks}, context)

    op = params.get("comparison_operator")
    thresh = params.get("marks_threshold")
    if thresh is None and op != "BETWEEN":
        return source_rows

    op = op or "<"
    return [
        r
        for r in source_rows
        if _compare(float(r.get("percentage", r.get("marks_obtained", 0.0))), op, thresh, params)
    ]


def _execute_find_failed_students(params: dict, deps: dict, context: ExecutionContext) -> list[dict]:
    perf_rows = deps.get("performance_summary") or context.get_output("performance_summary") or []
    raw_marks = context.get_output("marks_records") or []

    subject_code = (params.get("subject_code") or "").strip().upper()
    subject_name = (params.get("subject_name") or "").strip().lower()
    if subject_code or subject_name:
        failed_ids = {
            r["id"]
            for r in raw_marks
            if not r["passed"]
            and (
                (subject_code and r["subject_code"] == subject_code)
                or (subject_name and subject_name in r["subject_name"].lower())
            )
        }
        return [r for r in perf_rows if r["id"] in failed_ids]

    op = params.get("comparison_operator", ">=")
    count_target = params.get("failed_subject_count", 1)
    return [
        r
        for r in perf_rows
        if _compare(float(r.get("failed_count", 0)), op, float(count_target), params)
    ]


def _execute_fetch_attendance(params: dict, deps: dict, context: ExecutionContext) -> list[dict]:
    query = Attendance.query.join(Student).join(Subject)
    student_ids = _upstream_student_ids(deps, context)
    if student_ids is not None:
        if not student_ids:
            return []
        query = query.filter(Attendance.student_id.in_(student_ids))
    if params.get("usn"):
        query = query.filter(Student.usn == str(params["usn"]).strip().upper())
    if params.get("subject_code"):
        query = query.filter(Subject.subject_code == str(params["subject_code"]).strip().upper())
    if params.get("semester") is not None:
        query = query.filter(Student.semester == int(params["semester"]))

    rows = query.order_by(Student.usn.asc(), Subject.subject_code.asc()).limit(context.max_rows).all()
    return [
        {
            "id": a.student_id,
            "attendance_id": a.id,
            "usn": a.student.usn,
            "name": a.student.name,
            "branch": a.student.branch,
            "semester": a.student.semester,
            "section": a.student.section,
            "subject_code": a.subject.subject_code,
            "subject_name": a.subject.subject_name,
            "subject": f"{a.subject.subject_code} - {a.subject.subject_name}",
            "classes_held": a.classes_held,
            "classes_attended": a.classes_attended,
            "total_classes": a.classes_held,
            "attended_classes": a.classes_attended,
            "attendance_percentage": round(float(a.percentage), 2),
            "status": get_attendance_category(float(a.percentage)),
        }
        for a in rows
    ]


def _aggregate_student_attendance(records: list[dict]) -> list[dict]:
    grouped: dict[int, dict] = {}
    for row in records:
        sid = row["id"]
        bucket = grouped.setdefault(
            sid,
            {
                "id": sid,
                "usn": row["usn"],
                "name": row["name"],
                "branch": row["branch"],
                "semester": row["semester"],
                "section": row["section"],
                "_pct_sum": 0.0,
                "_held_sum": 0,
                "_att_sum": 0,
                "_count": 0,
            },
        )
        bucket["_pct_sum"] += float(row["attendance_percentage"])
        bucket["_held_sum"] += int(row.get("classes_held", 0))
        bucket["_att_sum"] += int(row.get("classes_attended", 0))
        bucket["_count"] += 1

    aggregated = []
    for b in grouped.values():
        avg = round(b["_pct_sum"] / b["_count"], 2) if b["_count"] else 0.0
        aggregated.append(
            {
                "id": b["id"],
                "usn": b["usn"],
                "name": b["name"],
                "branch": b["branch"],
                "semester": b["semester"],
                "section": b["section"],
                "total_classes": b["_held_sum"],
                "attended_classes": b["_att_sum"],
                "attendance_percentage": avg,
                "status": get_attendance_category(avg),
                "subjects_tracked": b["_count"],
            }
        )
    return sorted(aggregated, key=lambda r: (r["attendance_percentage"], r["usn"]))


def _execute_filter_attendance(params: dict, deps: dict, context: ExecutionContext) -> list[dict]:
    records = deps.get("attendance_records") or context.get_output("attendance_records") or []
    subject_code = (params.get("subject_code") or "").strip().upper()
    subject_name = (params.get("subject_name") or "").strip().lower()

    if subject_code or subject_name:
        source = [
            r
            for r in records
            if (not subject_code or r["subject_code"] == subject_code)
            and (not subject_name or subject_name in r["subject_name"].lower())
        ]
    else:
        source = _aggregate_student_attendance(records)

    op = params.get("comparison_operator")
    thresh = params.get("attendance_threshold")
    if thresh is None and op != "BETWEEN":
        return source

    op = op or "<"
    return [
        r
        for r in source
        if _compare(float(r["attendance_percentage"]), op, thresh, params)
    ]


def _execute_find_low_attendance(params: dict, deps: dict, context: ExecutionContext) -> list[dict]:
    records = deps.get("attendance_records") or context.get_output("attendance_records") or []
    aggregated = _aggregate_student_attendance(records)
    thresh = float(params.get("attendance_threshold", 75.0))
    op = params.get("comparison_operator", "<")
    return [
        r
        for r in aggregated
        if _compare(float(r["attendance_percentage"]), op, thresh, params)
    ]


def _execute_calculate_attendance(_params: dict, deps: dict, context: ExecutionContext) -> list[dict]:
    # Preserve upstream filtered cohort if present
    for key in ("filtered_attendance", "low_attendance_students"):
        if key in deps and isinstance(deps[key], list):
            return deps[key]
    records = deps.get("attendance_records") or context.get_output("attendance_records") or []
    return _aggregate_student_attendance(records)


def _execute_filter_results(params: dict, deps: dict, _context: ExecutionContext) -> list[dict]:
    logical_op = (params.get("logical_operator") or "AND").upper()
    limit = params.get("limit")

    att_rows = deps.get("filtered_attendance")
    mk_rows = deps.get("filtered_marks")
    fail_rows = deps.get("failed_students")

    if att_rows is not None and mk_rows is not None:
        att_map = {r["id"]: r for r in att_rows}
        mk_map = {r["id"]: r for r in mk_rows}
        if logical_op == "OR":
            all_ids = sorted(set(att_map.keys()) | set(mk_map.keys()))
        else:
            all_ids = sorted(set(att_map.keys()) & set(mk_map.keys()))

        merged = []
        for sid in all_ids:
            base = dict(att_map.get(sid) or mk_map.get(sid) or {})
            if sid in att_map:
                base["attendance_percentage"] = att_map[sid]["attendance_percentage"]
                base["attendance_status"] = att_map[sid].get("status")
            if sid in mk_map:
                base["average_marks"] = mk_map[sid].get("average_marks", mk_map[sid].get("marks_obtained"))
                base["marks_status"] = mk_map[sid].get("status")
            merged.append(base)
        return merged[: int(limit)] if limit else merged

    if fail_rows is not None:
        return fail_rows[: int(limit)] if limit else fail_rows

    # Fallback to first list dependency
    for val in deps.values():
        if isinstance(val, list):
            return val[: int(limit)] if limit else val
    return []


def _enrich_student_rows(rows: list[dict]) -> list[dict]:
    """Attach real SQLite attendance percentage and academic pass/fail status."""
    student_ids = [r["id"] for r in rows if "id" in r]
    if not student_ids:
        return rows

    from sqlalchemy import func

    att_avgs = dict(
        db.session.query(Attendance.student_id, func.avg(Attendance.percentage))
        .filter(Attendance.student_id.in_(student_ids))
        .group_by(Attendance.student_id)
        .all()
    )
    threshold = get_passing_threshold()
    marks_rows = Mark.query.filter(Mark.student_id.in_(student_ids)).all()
    marks_by_sid: dict[int, list[Mark]] = {}
    for m in marks_rows:
        marks_by_sid.setdefault(m.student_id, []).append(m)

    enriched = []
    for r in rows:
        sid = r.get("id")
        copy_row = dict(r)
        if sid in att_avgs and att_avgs[sid] is not None:
            copy_row.setdefault("attendance_percentage", round(float(att_avgs[sid]), 2))
        else:
            copy_row.setdefault("attendance_percentage", None)

        s_marks = marks_by_sid.get(sid, [])
        if not s_marks:
            copy_row.setdefault("academic_status", "No Marks")
        elif any(not m.is_passed(threshold) for m in s_marks):
            copy_row.setdefault("academic_status", "Fail")
        else:
            copy_row.setdefault("academic_status", "Pass")
        enriched.append(copy_row)
    return enriched


def _execute_aggregate_semester_performance(_params: dict, deps: dict, context: ExecutionContext) -> list[dict]:
    marks_rows = deps.get("marks_records") or context.get_output("marks_records") or []
    att_rows = deps.get("attendance_records") or context.get_output("attendance_records") or []

    sem_buckets: dict[int, dict] = {}
    student_pass_tracker: dict[tuple[int, int], bool] = {}

    for row in marks_rows:
        sem = int(row.get("semester") or 0)
        b = sem_buckets.setdefault(
            sem,
            {
                "semester": sem,
                "branch": row.get("branch", "CSE"),
                "students": set(),
                "_marks_pct_sum": 0.0,
                "_marks_count": 0,
                "_att_pct_sum": 0.0,
                "_att_count": 0,
                "failed_subjects": 0,
            },
        )
        sid = row["id"]
        b["students"].add(sid)
        b["_marks_pct_sum"] += float(row.get("percentage", 0.0))
        b["_marks_count"] += 1
        if not row.get("passed", True):
            b["failed_subjects"] += 1
            student_pass_tracker[(sem, sid)] = False
        else:
            student_pass_tracker.setdefault((sem, sid), True)

    for row in att_rows:
        sem = int(row.get("semester") or 0)
        b = sem_buckets.setdefault(
            sem,
            {
                "semester": sem,
                "branch": row.get("branch", "CSE"),
                "students": set(),
                "_marks_pct_sum": 0.0,
                "_marks_count": 0,
                "_att_pct_sum": 0.0,
                "_att_count": 0,
                "failed_subjects": 0,
            },
        )
        b["students"].add(row["id"])
        b["_att_pct_sum"] += float(row.get("attendance_percentage", 0.0))
        b["_att_count"] += 1

    # Count students with average attendance < 75% per semester
    stu_att_per_sem: dict[tuple[int, int], list[float]] = {}
    for row in att_rows:
        sem = int(row.get("semester") or 0)
        stu_att_per_sem.setdefault((sem, row["id"]), []).append(float(row.get("attendance_percentage", 0.0)))

    results = []
    for sem in sorted(sem_buckets.keys()):
        b = sem_buckets[sem]
        student_count = len(b["students"])
        avg_marks = round(b["_marks_pct_sum"] / b["_marks_count"], 2) if b["_marks_count"] else 0.0
        avg_att = round(b["_att_pct_sum"] / b["_att_count"], 2) if b["_att_count"] else 0.0
        passed_students = sum(1 for (s, _sid), passed in student_pass_tracker.items() if s == sem and passed)
        failed_students = sum(1 for (s, _sid), passed in student_pass_tracker.items() if s == sem and not passed)
        low_att_count = sum(
            1
            for (s, _sid), pcts in stu_att_per_sem.items()
            if s == sem and pcts and (sum(pcts) / len(pcts)) < 75.0
        )
        pass_rate = round((passed_students / student_count) * 100, 1) if student_count else 0.0
        results.append(
            {
                "semester": sem,
                "semester_label": f"Semester {sem}",
                "branch": b["branch"],
                "total_students": student_count,
                "average_marks": avg_marks,
                "average_attendance": avg_att,
                "passed_students": passed_students,
                "failed_students": failed_students,
                "low_attendance_students": low_att_count,
                "pass_rate": pass_rate,
                "status": "Good Standing" if pass_rate >= 70.0 and avg_att >= 75.0 else "Needs Attention",
            }
        )
    return results


def _execute_compare_attendance_marks(_params: dict, deps: dict, context: ExecutionContext) -> list[dict]:
    perf_rows = deps.get("performance_summary") or context.get_output("performance_summary") or []
    att_rows = deps.get("attendance_summary") or context.get_output("attendance_summary") or []

    perf_map = {r["id"]: r for r in perf_rows}
    att_map = {r["id"]: r for r in att_rows}
    all_ids = sorted(set(perf_map.keys()) | set(att_map.keys()))

    comparison = []
    for sid in all_ids:
        p = perf_map.get(sid) or {}
        a = att_map.get(sid) or {}
        base = p or a
        att_pct = a.get("attendance_percentage")
        avg_mk = p.get("average_marks")
        att_ok = (att_pct is not None) and float(att_pct) >= 75.0
        mk_ok = (avg_mk is not None) and int(p.get("failed_count", 0)) == 0

        if att_ok and mk_ok:
            cohort = "High Attendance & Passing Marks"
        elif (not att_ok) and (not mk_ok):
            cohort = "Low Attendance & At-Risk Marks"
        elif att_ok and (not mk_ok):
            cohort = "Good Attendance / Academic Risk"
        else:
            cohort = "Low Attendance / Passing Marks"

        comparison.append(
            {
                "id": sid,
                "usn": base.get("usn"),
                "name": base.get("name"),
                "branch": base.get("branch"),
                "semester": base.get("semester"),
                "section": base.get("section"),
                "attendance_percentage": att_pct if att_pct is not None else 0.0,
                "average_marks": avg_mk if avg_mk is not None else 0.0,
                "failed_count": p.get("failed_count", 0),
                "attendance_status": a.get("status", "N/A"),
                "academic_status": p.get("status", "No Marks"),
                "correlation_cohort": cohort,
                "status": "Pass" if mk_ok and att_ok else "At Risk",
            }
        )
    return sorted(comparison, key=lambda r: (r["semester"], r["usn"] or ""))


def _execute_prepare_results(params: dict, deps: dict, context: ExecutionContext) -> dict:
    limit = params.get("limit")
    intent = (context.workflow_json or {}).get("intent", "")

    # Handle single profile or subject detail dictionary
    for key in ("student_profile", "subject_details"):
        if key in deps and isinstance(deps[key], dict):
            return {
                "result_type": key,
                "record": deps[key],
                "rows": [deps[key]["student"]] if key == "student_profile" else [deps[key]],
                "total_count": 1,
            }

    # For single-student marks or attendance view, show subject-wise rows
    if intent == "VIEW_STUDENT_MARKS" and isinstance(context.get_output("marks_records"), list):
        rows = context.get_output("marks_records")
        if limit:
            rows = rows[: int(limit)]
        return {
            "result_type": "table",
            "rows": rows,
            "total_count": len(rows),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    if intent == "VIEW_STUDENT_ATTENDANCE" and isinstance(context.get_output("attendance_records"), list):
        rows = context.get_output("attendance_records")
        if limit:
            rows = rows[: int(limit)]
        return {
            "result_type": "table",
            "rows": rows,
            "total_count": len(rows),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    rows: list[dict] = []
    source_key = ""
    for key in (
        "semester_performance_rows",
        "attendance_marks_comparison",
        "filtered_results",
        "attendance_summary",
        "low_attendance_students",
        "filtered_attendance",
        "failed_students",
        "filtered_marks",
        "performance_summary",
        "filtered_students",
        "matched_students",
        "student_records",
        "filtered_subjects",
        "subject_records",
    ):
        if key in deps and isinstance(deps[key], list):
            rows = deps[key]
            source_key = key
            break

    if source_key in {"filtered_students", "matched_students", "student_records"}:
        rows = _enrich_student_rows(rows)

    if limit:
        rows = rows[: int(limit)]

    return {
        "result_type": "table",
        "rows": rows,
        "total_count": len(rows),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def _execute_prepare_report(report_kind: str, params: dict, deps: dict, _context: ExecutionContext) -> dict:
    rows: list[dict] = []
    for val in deps.values():
        if isinstance(val, list):
            rows = val
            break
    if report_kind == "attendance" and any("classes_held" in r for r in rows):
        rows = _aggregate_student_attendance(rows)

    return {
        "report_type": report_kind,
        "filters": params,
        "rows": rows,
        "total_count": len(rows),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def _execute_export_artifact(fmt: str, _params: dict, deps: dict, _context: ExecutionContext) -> dict:
    dataset = {}
    for val in deps.values():
        if isinstance(val, dict) and "rows" in val:
            dataset = val
            break
    rows = dataset.get("rows", [])
    return {
        "format": fmt,
        "report_type": dataset.get("report_type", "academic"),
        "row_count": len(rows),
        "rows": rows,
        "status": f"{fmt.upper()} dataset ready ({len(rows)} rows)",
    }


NAVIGATION_ROUTES: dict[str, str] = {
    "OPEN_DASHBOARD": "/dashboard",
    "OPEN_STUDENTS": "/students",
    "OPEN_SUBJECTS": "/subjects",
    "OPEN_MARKS": "/marks",
    "OPEN_ATTENDANCE": "/attendance",
    "OPEN_REPORTS": "/dashboard#intent-console",
}


def execute_registered_action(
    action_name: str,
    step: dict,
    context: ExecutionContext,
) -> tuple[str, object]:
    """
    Dispatch a validated, registered action name to its real service handler.

    Returns `(output_key, output_value)`.
    """
    params = step.get("parameters") or {}
    deps = context.get_dependency_outputs(step.get("depends_on") or [])
    expected_output = step.get("expected_output") or "output"

    if action_name in NAVIGATION_ROUTES:
        return expected_output, {
            "result_type": "navigation",
            "route": NAVIGATION_ROUTES[action_name],
            "label": action_name.replace("OPEN_", "").title(),
            "rows": [],
            "total_count": 0,
        }

    handlers = {
        "FETCH_STUDENTS": (_execute_fetch_students, "student_records"),
        "SEARCH_STUDENT": (_execute_search_student, "matched_students"),
        "FILTER_STUDENTS": (_execute_filter_students, "filtered_students"),
        "GET_STUDENT_PROFILE": (_execute_get_student_profile, "student_profile"),
        "FETCH_SUBJECTS": (_execute_fetch_subjects, "subject_records"),
        "SEARCH_SUBJECTS": (_execute_search_subjects, "filtered_subjects"),
        "GET_SUBJECT_DETAILS": (_execute_get_subject_details, "subject_details"),
        "FETCH_MARKS": (_execute_fetch_marks, "marks_records"),
        "CALCULATE_PERFORMANCE": (_execute_calculate_performance, "performance_summary"),
        "FILTER_MARKS": (_execute_filter_marks, "filtered_marks"),
        "FIND_FAILED_STUDENTS": (_execute_find_failed_students, "failed_students"),
        "FETCH_ATTENDANCE": (_execute_fetch_attendance, "attendance_records"),
        "FILTER_ATTENDANCE": (_execute_filter_attendance, "filtered_attendance"),
        "FIND_LOW_ATTENDANCE": (_execute_find_low_attendance, "low_attendance_students"),
        "CALCULATE_ATTENDANCE": (_execute_calculate_attendance, "attendance_summary"),
        "FILTER_RESULTS": (_execute_filter_results, "filtered_results"),
        "AGGREGATE_SEMESTER_PERFORMANCE": (_execute_aggregate_semester_performance, "semester_performance_rows"),
        "COMPARE_ATTENDANCE_MARKS": (_execute_compare_attendance_marks, "attendance_marks_comparison"),
        "PREPARE_RESULTS": (_execute_prepare_results, "ui_result_payload"),
        "PREPARE_STUDENT_REPORT": (
            lambda p, d, c: _execute_prepare_report("student", p, d, c),
            "student_report_dataset",
        ),
        "PREPARE_MARKS_REPORT": (
            lambda p, d, c: _execute_prepare_report("marks", p, d, c),
            "marks_report_dataset",
        ),
        "PREPARE_ATTENDANCE_REPORT": (
            lambda p, d, c: _execute_prepare_report("attendance", p, d, c),
            "attendance_report_dataset",
        ),
        "EXPORT_PDF": (
            lambda p, d, c: _execute_export_artifact("pdf", p, d, c),
            "pdf_artifact",
        ),
        "EXPORT_CSV": (
            lambda p, d, c: _execute_export_artifact("csv", p, d, c),
            "csv_artifact",
        ),
    }

    if action_name not in handlers:
        raise UnsupportedActionError(
            f"Action '{action_name}' is not supported for automated execution and has been blocked."
        )

    handler_fn, output_key = handlers[action_name]
    result = handler_fn(params, deps, context)
    return output_key, result
