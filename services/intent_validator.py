"""
services/intent_validator.py — Advanced validation and ambiguity resolution.

Validates extracted entities, numeric ranges, operators, logical relationships,
database disambiguation results, and conversational context references.
"""

from flask import current_app, has_app_context

from services.intent_registry import get_intent_definition

VALID_COMPARISON_OPERATORS = {"<", ">", "=", ">=", "<=", "BETWEEN"}
VALID_LOGICAL_OPERATORS = {"AND", "OR", "NOT", None}


def get_default_low_attendance_threshold() -> float:
    """Return configured low-attendance threshold (default 75.0%)."""
    if has_app_context():
        return float(current_app.config.get("DEFAULT_LOW_ATTENDANCE_THRESHOLD", 75.0))
    return 75.0


def get_max_marks_limit() -> float:
    """Return configured maximum marks scale for validation (default 100.0)."""
    if has_app_context():
        return float(current_app.config.get("DEFAULT_MAX_MARKS", 100.0))
    return 100.0


def validate_intent(
    original_request: str,
    intent_name: str,
    confidence: float,
    entities: dict,
    parameters: dict,
    resolution: dict | None = None,
    context_result: dict | None = None,
) -> dict:
    """
    Validate classification, entity/parameter bounds, operator validity,
    conflicts, DB disambiguation, and conversational references.
    """
    validation_errors: list[str] = []
    missing_parameters: list[str] = []
    defaults_used: list[str] = []
    ambiguities: list[str] = list(parameters.get("_ambiguities", []))
    needs_clarification = False
    clarification_question: str | None = None

    cleaned_req = (original_request or "").strip()
    if not cleaned_req:
        return {
            "success": False,
            "missing_parameters": ["message"],
            "needs_clarification": True,
            "clarification_question": "Please enter an academic management instruction.",
            "validation_errors": ["Request message cannot be empty."],
            "defaults_used": [],
            "ambiguities": [],
        }

    # 1. Conflicts detected during multi-condition extraction
    for conflict in parameters.get("_conflicts", []):
        validation_errors.append(conflict)

    # 2. Validate comparison & logical operators
    comp_op = parameters.get("comparison_operator")
    if comp_op is not None and comp_op not in VALID_COMPARISON_OPERATORS:
        validation_errors.append(f"Unsupported comparison operator '{comp_op}'.")

    logical_op = parameters.get("_logical_operator")
    if logical_op not in VALID_LOGICAL_OPERATORS:
        validation_errors.append(f"Unsupported logical operator '{logical_op}'.")

    # 3. Validate numeric ranges (never silently adjust invalid inputs)
    if "semester" in entities:
        sem = entities["semester"]
        if not isinstance(sem, int) or sem < 1 or sem > 8:
            validation_errors.append(
                f"Invalid semester '{sem}'. Semester must be between 1 and 8."
            )

    if "attendance_threshold" in parameters:
        att = parameters["attendance_threshold"]
        if att < 0 or att > 100:
            validation_errors.append(
                f"Invalid attendance threshold '{att}%'. Value must be between 0% and 100%."
            )
        elif comp_op == ">" and att >= 100:
            validation_errors.append(
                "Invalid condition: attendance percentage cannot be greater than 100%."
            )
        elif comp_op == "<" and att <= 0:
            validation_errors.append(
                "Invalid condition: attendance percentage cannot be less than 0%."
            )

    if "attendance_min" in parameters and "attendance_max" in parameters:
        lo, hi = parameters["attendance_min"], parameters["attendance_max"]
        if lo < 0 or hi > 100 or lo > hi:
            validation_errors.append(
                f"Invalid attendance range ({lo}% to {hi}%). Must be within 0% to 100%."
            )

    max_marks_scale = get_max_marks_limit()
    if "marks_threshold" in parameters:
        mk = parameters["marks_threshold"]
        if mk < 0 or mk > max_marks_scale:
            validation_errors.append(
                f"Invalid marks threshold '{mk}'. Value must be between 0 and {int(max_marks_scale)}."
            )
        elif comp_op == ">" and mk >= max_marks_scale:
            validation_errors.append(
                f"Invalid condition: marks cannot exceed maximum marks ({int(max_marks_scale)})."
            )

    if "marks_min" in parameters and "marks_max" in parameters:
        lo, hi = parameters["marks_min"], parameters["marks_max"]
        if lo < 0 or hi > max_marks_scale or lo > hi:
            validation_errors.append(
                f"Invalid marks range ({lo} to {hi}). Must be within 0 to {int(max_marks_scale)}."
            )

    if "failed_subject_count" in parameters:
        cnt = parameters["failed_subject_count"]
        if cnt < 0:
            validation_errors.append("Failed subject count cannot be negative.")

    if "limit" in parameters and parameters["limit"] <= 0:
        validation_errors.append("Student/record limit must be greater than zero.")

    if "date_from" in parameters and "date_to" in parameters:
        if parameters["date_from"] > parameters["date_to"]:
            validation_errors.append("Custom date range start date cannot be after end date.")

    # 4. Conversational reference check
    if context_result and context_result.get("unresolved_reference"):
        ambiguities.append("Conversational reference could not be resolved from current session context.")
        needs_clarification = True
        clarification_question = (
            "Which student or student group are you referring to? "
            "Please run a student/group query first or specify the semester, branch, or USN."
        )

    # 5. Database entity resolution ambiguities (e.g., multiple students named Rahul)
    if resolution:
        for amb in resolution.get("ambiguities", []):
            if amb not in ambiguities:
                ambiguities.append(amb)
        if resolution.get("disambiguation_question") and not needs_clarification:
            needs_clarification = True
            clarification_question = resolution["disambiguation_question"]

    # 6. Mixed AND/OR logical operator ambiguity
    if ambiguities and not clarification_question and any("AND and OR" in a for a in ambiguities):
        needs_clarification = True
        clarification_question = (
            "Your request combines AND and OR conditions. Please clarify how the conditions should be grouped."
        )

    # 7. Unknown / unsupported intent
    if intent_name == "UNKNOWN" or get_intent_definition(intent_name) is None:
        validation_errors.append(
            "Could not map the instruction to a supported academic action."
        )
        return {
            "success": False,
            "missing_parameters": [],
            "needs_clarification": True,
            "clarification_question": (
                "Try asking about students, subjects, marks, attendance, academic reports, "
                "or navigating to a module (e.g., 'Show 5th semester CSE students with attendance below 75%')."
            ),
            "validation_errors": validation_errors,
            "defaults_used": [],
            "ambiguities": ambiguities,
        }

    if validation_errors:
        return {
            "success": False,
            "missing_parameters": [],
            "needs_clarification": False,
            "clarification_question": None,
            "validation_errors": validation_errors,
            "defaults_used": [],
            "ambiguities": ambiguities,
        }

    # 8. Intent-specific completeness rules
    if not needs_clarification:
        if intent_name in {"VIEW_STUDENT", "VIEW_STUDENT_MARKS", "VIEW_STUDENT_ATTENDANCE"}:
            if "usn" not in entities and "student_name" not in entities:
                missing_parameters.append("usn or student_name")
                needs_clarification = True
                clarification_question = "Please provide the student name or USN."

        elif intent_name == "VIEW_SUBJECT":
            if "subject_code" not in entities and "subject_name" not in entities:
                missing_parameters.append("subject_code or subject_name")
                needs_clarification = True
                clarification_question = "Please provide the subject code or subject name."

        elif intent_name == "FILTER_ATTENDANCE":
            has_att_filter = bool(
                "attendance_threshold" in parameters
                or "attendance_min" in parameters
                or "subject_code" in entities
                or "subject_name" in entities
            )
            if not has_att_filter:
                missing_parameters.append("attendance_threshold")
                needs_clarification = True
                clarification_question = (
                    "Please specify an attendance percentage condition (e.g., below 75%) or a subject."
                )

        elif intent_name == "FILTER_MARKS":
            has_marks_scope = bool(
                "marks_threshold" in parameters
                or "marks_min" in parameters
                or "semester" in entities
                or "subject_code" in entities
                or "subject_name" in entities
            )
            if not has_marks_scope:
                missing_parameters.append("semester or marks_threshold")
                needs_clarification = True
                clarification_question = (
                    "Which semester should I consider? You can also specify a marks threshold (e.g., below 50%)."
                )
            elif (
                "marks_threshold" not in parameters
                and "marks_min" not in parameters
                and any(w in cleaned_req.lower() for w in ("low", "poor", "weak"))
            ):
                parameters["marks_threshold"] = 50
                parameters["comparison_operator"] = "<"
                defaults_used.append("Applied default low-marks threshold (< 50%).")

        elif intent_name == "FIND_LOW_ATTENDANCE":
            if "attendance_threshold" not in parameters:
                default_thresh = get_default_low_attendance_threshold()
                parameters["attendance_threshold"] = (
                    int(default_thresh) if float(default_thresh).is_integer() else default_thresh
                )
                parameters["comparison_operator"] = "<"
                defaults_used.append(
                    f"Applied configured default low-attendance threshold (< {parameters['attendance_threshold']}%)."
                )

        elif intent_name == "GENERATE_ATTENDANCE_REPORT":
            if (
                "attendance_threshold" not in parameters
                and "attendance_min" not in parameters
                and any(w in cleaned_req.lower() for w in ("low attendance", "shortage", "defaulter", "defaulters"))
            ):
                default_thresh = get_default_low_attendance_threshold()
                parameters["attendance_threshold"] = (
                    int(default_thresh) if float(default_thresh).is_integer() else default_thresh
                )
                parameters["comparison_operator"] = "<"
                defaults_used.append(
                    f"Applied configured default low-attendance threshold (< {parameters['attendance_threshold']}%)."
                )

            has_scope = bool(
                parameters.get("scope_all")
                or "attendance_threshold" in parameters
                or "attendance_min" in parameters
                or "date_range" in parameters
                or any(k in entities for k in ("semester", "branch", "usn", "subject_code"))
            )
            if not has_scope:
                missing_parameters.append("scope or attendance_threshold")
                needs_clarification = True
                clarification_question = (
                    "Would you like a report for all students or only students below a particular attendance percentage?"
                )

        elif intent_name == "GENERATE_MARKS_REPORT":
            has_scope = bool(
                parameters.get("scope_all")
                or "marks_threshold" in parameters
                or "failed_subject_count" in parameters
                or "date_range" in parameters
                or any(k in entities for k in ("semester", "branch", "usn", "subject_code"))
            )
            if not has_scope:
                missing_parameters.append("scope or marks filter")
                needs_clarification = True
                clarification_question = (
                    "Please specify whether you want a marks report for all students, a specific semester/branch, or failed students."
                )

        elif intent_name == "GENERATE_STUDENT_REPORT":
            has_scope = bool(
                parameters.get("scope_all")
                or "date_range" in parameters
                or any(k in entities for k in ("usn", "student_name", "semester", "branch", "section"))
            )
            if not has_scope:
                missing_parameters.append("student or filter scope")
                needs_clarification = True
                clarification_question = (
                    "Please specify which student (USN/name) or semester/branch to include in the student report."
                )

        elif intent_name == "FILTER_STUDENTS":
            if not any(k in entities for k in ("semester", "branch", "section")):
                missing_parameters.append("semester, branch, or section")
                needs_clarification = True
                clarification_question = (
                    "Please specify at least one filter such as semester, branch, or section."
                )

    # 9. Uncertainty guard: avoid auto-planning low-confidence instructions
    if not validation_errors and not needs_clarification and confidence < 0.60:
        needs_clarification = True
        ambiguities.append(
            f"Low intent confidence ({int(confidence * 100)}%). Clarification required before workflow execution."
        )
        clarification_question = (
            "Your instruction has low confidence. Please clarify or pick one of the suggested options."
        )

    return {
        "success": not validation_errors and not needs_clarification,
        "missing_parameters": missing_parameters,
        "needs_clarification": needs_clarification,
        "clarification_question": clarification_question,
        "validation_errors": validation_errors,
        "defaults_used": defaults_used,
        "ambiguities": ambiguities,
    }
