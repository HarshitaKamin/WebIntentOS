"""
services/result_verifier.py — Post-action output & domain invariant verifier.

Verifies that every executed step produced the expected output structure and
satisfies filter conditions before reporting success.
"""

from typing import Any

from services.execution_context import ExecutionContext


def _matches_comparison(value: float, operator: str, target: Any, step_params: dict) -> bool:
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
        lo = float(step_params.get("attendance_min", step_params.get("marks_min", 0)))
        hi = float(step_params.get("attendance_max", step_params.get("marks_max", 100)))
        return lo <= value <= hi
    return True


def verify_step_result(
    step: dict,
    output_key: str,
    output_value: Any,
    _context: ExecutionContext,
) -> dict:
    """
    Validate expected output presence, schema type, and condition invariants.
    Returns `{"verified": bool, "checked_count": int, "message": str}`.
    """
    action_name = step.get("action", "")
    params = step.get("parameters") or {}

    if output_value is None:
        return {
            "verified": False,
            "checked_count": 0,
            "message": f"Step {action_name} produced no output for '{output_key}'.",
        }

    # Schema checks
    if action_name in {
        "GET_STUDENT_PROFILE",
        "GET_SUBJECT_DETAILS",
        "PREPARE_RESULTS",
        "PREPARE_STUDENT_REPORT",
        "PREPARE_MARKS_REPORT",
        "PREPARE_ATTENDANCE_REPORT",
        "EXPORT_PDF",
        "EXPORT_CSV",
        "OPEN_DASHBOARD",
        "OPEN_STUDENTS",
        "OPEN_SUBJECTS",
        "OPEN_MARKS",
        "OPEN_ATTENDANCE",
        "OPEN_REPORTS",
    }:
        if not isinstance(output_value, dict):
            return {
                "verified": False,
                "checked_count": 0,
                "message": f"Expected dictionary output from {action_name}.",
            }
        count = len(output_value.get("rows", [])) if "rows" in output_value else 1
        return {
            "verified": True,
            "checked_count": count,
            "message": f"Verified {action_name} output schema.",
        }

    if not isinstance(output_value, list):
        return {
            "verified": False,
            "checked_count": 0,
            "message": f"Expected list output from {action_name}.",
        }

    # Domain invariant checks
    if action_name in {"FILTER_ATTENDANCE", "FIND_LOW_ATTENDANCE"}:
        op = params.get("comparison_operator", "<")
        thresh = params.get("attendance_threshold")
        if thresh is not None or op == "BETWEEN":
            for row in output_value:
                pct = float(row.get("attendance_percentage", row.get("percentage", 0.0)))
                if not _matches_comparison(pct, op, thresh, params):
                    return {
                        "verified": False,
                        "checked_count": len(output_value),
                        "message": (
                            f"Verification failed: record {row.get('usn')} has attendance "
                            f"{pct}%, violating '{op} {thresh}'."
                        ),
                    }

    elif action_name == "FILTER_MARKS":
        op = params.get("comparison_operator", "<")
        thresh = params.get("marks_threshold")
        if thresh is not None or op == "BETWEEN":
            for row in output_value:
                score = float(row.get("percentage", row.get("marks_obtained", 0.0)))
                if not _matches_comparison(score, op, thresh, params):
                    return {
                        "verified": False,
                        "checked_count": len(output_value),
                        "message": (
                            f"Verification failed: record {row.get('usn')} has marks "
                            f"{score}%, violating '{op} {thresh}'."
                        ),
                    }

    elif action_name == "FIND_FAILED_STUDENTS":
        op = params.get("comparison_operator", ">=")
        count_target = params.get("failed_subject_count", 1)
        for row in output_value:
            fc = float(row.get("failed_count", 0))
            if not _matches_comparison(fc, op, count_target, params):
                return {
                    "verified": False,
                    "checked_count": len(output_value),
                    "message": (
                        f"Verification failed: student {row.get('usn')} has {fc} failed subjects, "
                        f"violating '{op} {count_target}'."
                    ),
                }

    elif action_name == "FILTER_STUDENTS":
        sem = params.get("semester")
        branch = params.get("branch")
        sec = params.get("section")
        neg_sec = params.get("negated_section")
        for row in output_value:
            if sem is not None and row.get("semester") != sem:
                return {
                    "verified": False,
                    "checked_count": len(output_value),
                    "message": f"Verification failed: student {row.get('usn')} semester mismatch.",
                }
            if branch and row.get("branch") != branch:
                return {
                    "verified": False,
                    "checked_count": len(output_value),
                    "message": f"Verification failed: student {row.get('usn')} branch mismatch.",
                }
            if sec and row.get("section") != sec:
                return {
                    "verified": False,
                    "checked_count": len(output_value),
                    "message": f"Verification failed: student {row.get('usn')} section mismatch.",
                }
            if neg_sec and row.get("section") == neg_sec:
                return {
                    "verified": False,
                    "checked_count": len(output_value),
                    "message": f"Verification failed: student {row.get('usn')} violates NOT section {neg_sec}.",
                }

    return {
        "verified": True,
        "checked_count": len(output_value),
        "message": f"Verified {len(output_value)} record(s) from {action_name}.",
    }
