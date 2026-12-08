"""
services/entity_resolver.py — Database-aware entity resolution using SQLAlchemy ORM.

Resolves student names/USNs and subject names/codes against the existing
SQLite tables without inventing records, leaking unrelated personal data,
or executing mutations.
"""

import re
from flask import has_app_context
from sqlalchemy import or_

from models import Student, Subject


def _safe_student_dict(student: Student) -> dict:
    """Return minimal, non-sensitive student identity metadata."""
    return {
        "id": student.id,
        "usn": student.usn,
        "name": student.name,
        "branch": student.branch,
        "semester": student.semester,
        "section": student.section,
    }


def _safe_subject_dict(subject: Subject) -> dict:
    """Return minimal subject metadata."""
    return {
        "id": subject.id,
        "subject_code": subject.subject_code,
        "subject_name": subject.subject_name,
        "semester": subject.semester,
        "branch": subject.branch,
        "credits": subject.credits,
    }


def resolve_entities_from_db(raw_text: str, entities: dict) -> dict:
    """
    Resolve extracted student and subject references against SQLite tables.

    Returns:
        {
            "resolved_entities": {"students": [...], "subjects": [...]},
            "ambiguities": [...],
            "disambiguation_question": str | None,
            "enriched_entities": {...}
        }
    """
    resolved_students: list[dict] = []
    resolved_subjects: list[dict] = []
    ambiguities: list[str] = []
    disambiguation_question: str | None = None
    enriched_entities: dict = {}

    if not has_app_context():
        return {
            "resolved_entities": {"students": [], "subjects": []},
            "ambiguities": [],
            "disambiguation_question": None,
            "enriched_entities": {},
        }

    # 1. Resolve Student by USN or Student Name
    usn = entities.get("usn")
    student_name = entities.get("student_name")

    if usn:
        student = Student.query.filter_by(usn=usn.strip().upper()).first()
        if student is not None:
            resolved_students.append(_safe_student_dict(student))
    elif student_name:
        cleaned_name = student_name.strip()
        pattern = f"%{cleaned_name}%"
        matches = (
            Student.query.filter(
                or_(
                    Student.name.ilike(pattern),
                    Student.usn.ilike(pattern),
                )
            )
            .order_by(Student.usn.asc())
            .all()
        )
        if len(matches) == 1:
            resolved_students.append(_safe_student_dict(matches[0]))
        elif len(matches) > 1:
            resolved_students = [_safe_student_dict(m) for m in matches]
            options = ", ".join(f"{m.name} ({m.usn})" for m in matches[:5])
            ambiguities.append(
                f"Multiple students matched '{cleaned_name}': {options}."
            )
            disambiguation_question = (
                f"Multiple students match '{cleaned_name}' ({options}). "
                "Please specify the exact student USN or full name."
            )
        else:
            ambiguities.append(f"No student record found matching '{cleaned_name}'.")

    # 2. Resolve Subject by Subject Code, Subject Name, or DB Phrase Scan
    subject_code = entities.get("subject_code")
    subject_name = entities.get("subject_name")

    if subject_code:
        subject = Subject.query.filter_by(subject_code=subject_code.strip().upper()).first()
        if subject is not None:
            resolved_subjects.append(_safe_subject_dict(subject))
    else:
        all_subjects = Subject.query.order_by(Subject.subject_code.asc()).all()
        matched_subjects: list[Subject] = []

        if subject_name:
            needle = subject_name.strip().lower()
            matched_subjects = [
                sub
                for sub in all_subjects
                if needle in sub.subject_name.lower() or sub.subject_code.lower() == needle
            ]
        else:
            # Scan normalized request text for known subject names (longest match first)
            lower_text = (raw_text or "").lower()
            exact_hits = [
                sub for sub in all_subjects if sub.subject_name.lower() in lower_text
            ]
            if exact_hits:
                matched_subjects = exact_hits
            else:
                # Check meaningful multi-word or single-word subject tokens (e.g., "Machine Learning", "Networks")
                for sub in all_subjects:
                    words = [
                        w
                        for w in re.findall(r"[a-z0-9]+", sub.subject_name.lower())
                        if len(w) >= 4 and w not in {"and", "with", "system", "systems"}
                    ]
                    # Match if at least two distinct subject words appear or a strong phrase appears
                    if len(words) >= 2 and sum(1 for w in words if re.search(rf"\b{re.escape(w)}\b", lower_text)) >= 2:
                        matched_subjects.append(sub)

        if len(matched_subjects) == 1:
            sub = matched_subjects[0]
            resolved_subjects.append(_safe_subject_dict(sub))
            if "subject_code" not in entities:
                enriched_entities["subject_code"] = sub.subject_code
            if "subject_name" not in entities:
                enriched_entities["subject_name"] = sub.subject_name
        elif len(matched_subjects) > 1:
            resolved_subjects = [_safe_subject_dict(s) for s in matched_subjects]
            options = ", ".join(
                f"{s.subject_code} ({s.subject_name})" for s in matched_subjects[:5]
            )
            query_label = subject_name or "the requested subject"
            ambiguities.append(f"Multiple subjects matched '{query_label}': {options}.")
            if disambiguation_question is None:
                disambiguation_question = (
                    f"Multiple subjects match '{query_label}' ({options}). "
                    "Please specify the exact subject code."
                )

    return {
        "resolved_entities": {
            "students": resolved_students,
            "subjects": resolved_subjects,
        },
        "ambiguities": ambiguities,
        "disambiguation_question": disambiguation_question,
        "enriched_entities": enriched_entities,
    }
