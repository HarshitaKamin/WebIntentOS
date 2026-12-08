"""
services/clarification_engine.py — Intelligent Clarification Engine (STEP 11).

Identifies missing parameters or ambiguities, generates interactive clarification
options grounded in real database records, and updates existing workflows while
preserving previously extracted entities, parameters, and conditions.
"""

from flask import has_app_context
from models import Student, Subject


def _sample_student_options(limit: int = 4) -> list[dict]:
    if not has_app_context():
        return []
    students = Student.query.order_by(Student.semester.asc(), Student.usn.asc()).limit(limit).all()
    return [
        {
            "option_id": f"student_{st.usn}",
            "label": f"{st.name} ({st.usn} · Sem {st.semester} {st.branch})",
            "append_text": st.usn,
            "patch_entities": {"usn": st.usn, "student_name": st.name},
            "patch_parameters": {},
        }
        for st in students
    ]


def _sample_subject_options(limit: int = 4) -> list[dict]:
    if not has_app_context():
        return []
    subjects = Subject.query.order_by(Subject.semester.asc(), Subject.subject_code.asc()).limit(limit).all()
    return [
        {
            "option_id": f"subject_{sub.subject_code}",
            "label": f"{sub.subject_code} — {sub.subject_name}",
            "append_text": sub.subject_code,
            "patch_entities": {"subject_code": sub.subject_code, "subject_name": sub.subject_name},
            "patch_parameters": {},
        }
        for sub in subjects
    ]


def build_clarification_details(
    intent_name: str,
    missing_parameters: list[str],
    entities: dict,
    parameters: dict,
    resolution: dict | None,
    needs_clarification: bool,
    clarification_question: str | None,
    confidence: float = 1.0,
) -> dict:
    """
    Generate interactive clarification options & metadata when an instruction
    is ambiguous, incomplete, or has low classification confidence.
    """
    if not needs_clarification:
        return {
            "clarification_options": [],
            "clarification_field": None,
        }

    # 1. Database disambiguation (multiple matching students or subjects)
    if resolution:
        resolved = resolution.get("resolved_entities") or {}
        students = resolved.get("students") or []
        if len(students) > 1 and resolution.get("disambiguation_question"):
            options = [
                {
                    "option_id": f"pick_{st['usn']}",
                    "label": f"{st['name']} ({st['usn']} · Sem {st['semester']} {st['branch']})",
                    "append_text": st["usn"],
                    "patch_entities": {"usn": st["usn"], "student_name": st["name"]},
                    "patch_parameters": {},
                }
                for st in students[:6]
            ]
            return {
                "clarification_options": options,
                "clarification_field": "usn",
            }

        subjects = resolved.get("subjects") or []
        if len(subjects) > 1 and resolution.get("disambiguation_question"):
            options = [
                {
                    "option_id": f"pick_{sub['subject_code']}",
                    "label": f"{sub['subject_code']} — {sub['subject_name']}",
                    "append_text": sub["subject_code"],
                    "patch_entities": {"subject_code": sub["subject_code"], "subject_name": sub["subject_name"]},
                    "patch_parameters": {},
                }
                for sub in subjects[:6]
            ]
            return {
                "clarification_options": options,
                "clarification_field": "subject_code",
            }

    # 2. Intent-specific missing parameters
    if intent_name == "FILTER_MARKS":
        options = [
            {
                "option_id": "sem5_marks_50",
                "label": "5th Semester (Marks < 50%)",
                "append_text": "in 5th semester with marks below 50%",
                "patch_entities": {"semester": 5},
                "patch_parameters": {"marks_threshold": 50, "comparison_operator": "<"},
            },
            {
                "option_id": "sem6_marks_50",
                "label": "6th Semester (Marks < 50%)",
                "append_text": "in 6th semester with marks below 50%",
                "patch_entities": {"semester": 6},
                "patch_parameters": {"marks_threshold": 50, "comparison_operator": "<"},
            },
            {
                "option_id": "all_sem_marks_40",
                "label": "All Semesters (Marks < 40%)",
                "append_text": "with marks below 40% across all semesters",
                "patch_entities": {},
                "patch_parameters": {"marks_threshold": 40, "comparison_operator": "<"},
            },
        ]
        return {"clarification_options": options, "clarification_field": "semester"}

    if intent_name in {"VIEW_STUDENT", "VIEW_STUDENT_MARKS", "VIEW_STUDENT_ATTENDANCE"}:
        return {
            "clarification_options": _sample_student_options(4),
            "clarification_field": "usn",
        }

    if intent_name == "VIEW_SUBJECT":
        return {
            "clarification_options": _sample_subject_options(4),
            "clarification_field": "subject_code",
        }

    if intent_name == "FILTER_ATTENDANCE":
        return {
            "clarification_options": [
                {
                    "option_id": "att_lt_75",
                    "label": "Below 75% Attendance",
                    "append_text": "below 75%",
                    "patch_entities": {},
                    "patch_parameters": {"attendance_threshold": 75, "comparison_operator": "<"},
                },
                {
                    "option_id": "att_lt_65",
                    "label": "Critical (< 65% Attendance)",
                    "append_text": "below 65%",
                    "patch_entities": {},
                    "patch_parameters": {"attendance_threshold": 65, "comparison_operator": "<"},
                },
                {
                    "option_id": "att_gt_90",
                    "label": "Excellent (>= 90% Attendance)",
                    "append_text": "at least 90%",
                    "patch_entities": {},
                    "patch_parameters": {"attendance_threshold": 90, "comparison_operator": ">="},
                },
            ],
            "clarification_field": "attendance_threshold",
        }

    if intent_name == "FILTER_STUDENTS":
        return {
            "clarification_options": [
                {
                    "option_id": "sem5_cse",
                    "label": "5th Semester CSE",
                    "append_text": "in 5th semester CSE",
                    "patch_entities": {"semester": 5, "branch": "CSE"},
                    "patch_parameters": {},
                },
                {
                    "option_id": "sem6_cse",
                    "label": "6th Semester CSE",
                    "append_text": "in 6th semester CSE",
                    "patch_entities": {"semester": 6, "branch": "CSE"},
                    "patch_parameters": {},
                },
                {
                    "option_id": "sec_a",
                    "label": "Section A",
                    "append_text": "in section A",
                    "patch_entities": {"section": "A"},
                    "patch_parameters": {},
                },
            ],
            "clarification_field": "semester",
        }

    if intent_name in {"GENERATE_ATTENDANCE_REPORT", "GENERATE_MARKS_REPORT", "GENERATE_STUDENT_REPORT"}:
        fmt = parameters.get("report_format", "pdf")
        options = [
            {
                "option_id": "scope_all",
                "label": f"All Students ({fmt.upper()})",
                "append_text": "for all students",
                "patch_entities": {},
                "patch_parameters": {"scope_all": True},
            },
            {
                "option_id": "scope_sem5",
                "label": f"5th Semester CSE ({fmt.upper()})",
                "append_text": "for 5th semester CSE students",
                "patch_entities": {"semester": 5, "branch": "CSE"},
                "patch_parameters": {},
            },
            {
                "option_id": "scope_sem6",
                "label": f"6th Semester CSE ({fmt.upper()})",
                "append_text": "for 6th semester CSE students",
                "patch_entities": {"semester": 6, "branch": "CSE"},
                "patch_parameters": {},
            },
        ]
        if intent_name == "GENERATE_ATTENDANCE_REPORT":
            options.append(
                {
                    "option_id": "scope_att_75",
                    "label": "Attendance Below 75%",
                    "append_text": "of students with attendance below 75%",
                    "patch_entities": {},
                    "patch_parameters": {"attendance_threshold": 75, "comparison_operator": "<"},
                }
            )
        elif intent_name == "GENERATE_MARKS_REPORT":
            options.append(
                {
                    "option_id": "scope_failed",
                    "label": "Failed Students Only",
                    "append_text": "for failed students",
                    "patch_entities": {"result_status": "FAIL"},
                    "patch_parameters": {},
                }
            )
        return {"clarification_options": options, "clarification_field": "scope"}

    # Fallback suggestions for UNKNOWN / low-confidence instructions
    return {
        "clarification_options": [
            {
                "option_id": "suggest_att75",
                "label": "Attendance below 75%",
                "append_text": "Find students with attendance below 75%.",
                "replace_request": True,
            },
            {
                "option_id": "suggest_sem_perf",
                "label": "Semester-wise performance",
                "append_text": "Show semester-wise student performance.",
                "replace_request": True,
            },
            {
                "option_id": "suggest_compare",
                "label": "Compare attendance & marks",
                "append_text": "Compare attendance and marks.",
                "replace_request": True,
            },
        ],
        "clarification_field": "instruction",
    }
