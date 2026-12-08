"""
services/intent_engine.py — Main entry point for the IntentFlow Intent Engine.

Pipeline:
    User Request
    -> Text Normalization
    -> Entity Extraction
    -> Session Context Resolution (follow-ups & clarification continuity)
    -> Database-Aware Entity Resolution
    -> Parameter & Multi-Condition Extraction
    -> Hybrid Intent Classification
    -> Advanced Validation & Disambiguation
    -> Clarification Option Generation
    -> Structured Intent JSON

Note: Parsing never mutates academic records or executes workflows.
"""

from services.clarification_engine import build_clarification_details
from services.context_manager import (
    apply_context_references,
    clear_pending_clarification,
    save_intent_context,
    save_pending_clarification,
)
from services.entity_extractor import extract_entities
from services.entity_resolver import resolve_entities_from_db
from services.intent_classifier import classify_intent, normalize_text
from services.intent_registry import get_intent_definition
from services.intent_validator import validate_intent
from services.parameter_extractor import extract_parameters

EXPECTED_RESULT_MAP: dict[str, str] = {
    "SEARCH_STUDENTS": "Matching student records table",
    "FILTER_STUDENTS": "Filtered student cohort table",
    "VIEW_STUDENT": "Complete student academic profile",
    "FILTER_MARKS": "Filtered student marks performance table",
    "FIND_FAILED_STUDENTS": "List of students with failing subjects",
    "VIEW_SUBJECT": "Curriculum subject specification details",
    "SEARCH_SUBJECTS": "Filtered curriculum subjects table",
    "FILTER_ATTENDANCE": "Filtered student attendance table",
    "FIND_LOW_ATTENDANCE": "Low-attendance cohort summary table",
    "VIEW_STUDENT_MARKS": "Subject-wise marks breakdown for student",
    "VIEW_STUDENT_ATTENDANCE": "Subject-wise attendance breakdown for student",
    "GENERATE_STUDENT_REPORT": "Verified student report (PDF/CSV preview)",
    "GENERATE_MARKS_REPORT": "Verified marks performance report (PDF/CSV preview)",
    "GENERATE_ATTENDANCE_REPORT": "Verified attendance report (PDF/CSV preview)",
    "VIEW_SEMESTER_PERFORMANCE": "Semester-wise academic performance comparison table",
    "COMPARE_ATTENDANCE_AND_MARKS": "Side-by-side attendance vs marks correlation table",
    "NAVIGATE_TO_PAGE": "Verified application module navigation link",
    "SHOW_DASHBOARD": "Administration dashboard overview link",
}


def _clean_public_parameters(raw_params: dict, entities: dict) -> dict:
    """Return user-facing numeric, operator, date, and report parameters."""
    entity_keys = set(entities.keys())
    cleaned: dict = {}
    for key, value in raw_params.items():
        if key.startswith("_") or key in entity_keys:
            continue
        cleaned[key] = value
    return cleaned


def _build_intent_analysis(
    intent_name: str,
    entities: dict,
    parameters: dict,
    conditions: list[dict],
) -> dict:
    """Summarize user goal, constraints, academic filters, and expected output."""
    intent_def = get_intent_definition(intent_name)
    goal = intent_def.description if intent_def else "Clarify or refine academic request"
    filters = {
        k: entities[k]
        for k in ("semester", "branch", "section", "usn", "student_name", "subject_code", "subject_name")
        if k in entities
    }
    for k in ("report_format", "date_range", "limit", "scope_all"):
        if k in parameters:
            filters[k] = parameters[k]

    constraints = []
    for cond in conditions:
        field = cond.get("field")
        if field in {"semester", "branch", "section"}:
            continue
        val = cond.get("value")
        if isinstance(val, list) and len(val) == 2:
            constraints.append(f"{field} BETWEEN {val[0]} and {val[1]}")
        else:
            neg = "NOT " if cond.get("negated") else ""
            constraints.append(f"{neg}{field} {cond.get('operator', '=')} {val}")

    return {
        "goal": goal,
        "constraints": constraints,
        "filters": filters,
        "expected_result": EXPECTED_RESULT_MAP.get(intent_name, "Structured academic response"),
    }


def parse_intent(
    user_request: str,
    user_id: int | None = None,
    _skip_clarification_merge: bool = False,
) -> dict:
    """
    Parse a natural-language administrator instruction into a validated,
    database-aware, multi-condition structured Intent JSON payload.
    """
    original = "" if user_request is None else str(user_request).strip()
    normalized = normalize_text(original)

    if not normalized:
        validation = validate_intent(original, "UNKNOWN", 0.0, {}, {})
        clar_meta = build_clarification_details(
            "UNKNOWN", validation["missing_parameters"], {}, {}, None, True, validation["clarification_question"], 0.0
        )
        return {
            "success": False,
            "original_request": original,
            "intent": "UNKNOWN",
            "confidence": 0.0,
            "confidence_level": "LOW",
            "uncertainty_blocked": True,
            "entities": {},
            "resolved_entities": {"students": [], "subjects": []},
            "conditions": [],
            "logical_operator": None,
            "parameters": {},
            "intent_analysis": _build_intent_analysis("UNKNOWN", {}, {}, []),
            "missing_parameters": validation["missing_parameters"],
            "needs_clarification": validation["needs_clarification"],
            "clarification_question": validation["clarification_question"],
            "clarification_options": clar_meta["clarification_options"],
            "clarification_field": clar_meta["clarification_field"],
            "validation_errors": validation["validation_errors"],
            "ambiguities": [],
            "defaults_used": [],
            "context_used": False,
            "context_summary": None,
            "provider": "hybrid-rule-engine",
        }

    # 1. Extract explicit entities from raw text
    entities = extract_entities(original)

    # 2. Apply conversational context ("those", "them", "what about ...", or pending clarification reply)
    if _skip_clarification_merge:
        context_result = {
            "entities": entities,
            "context_used": False,
            "context_summary": None,
            "unresolved_reference": False,
        }
    else:
        context_result = apply_context_references(original, entities, user_id=user_id)
        entities = context_result["entities"]

    # If replying directly to a pending clarification, merge original request cleanly
    if context_result.get("clarification_base"):
        base = context_result["clarification_base"]
        combined_text = f"{base.get('original_request', '')} {original}".strip()
        clear_pending_clarification(user_id)
        merged_res = parse_intent(combined_text, user_id=user_id, _skip_clarification_merge=True)
        merged_res["context_used"] = True
        merged_res["context_summary"] = context_result.get("context_summary")
        return merged_res

    # 3. Resolve students & subjects against SQLite via SQLAlchemy ORM
    resolution = resolve_entities_from_db(original, entities)
    for key, val in resolution.get("enriched_entities", {}).items():
        entities.setdefault(key, val)

    # 4. Extract numerical parameters, operators, date ranges, and multiple conditions
    raw_parameters = extract_parameters(original, entities=entities)

    # 5. Classify intent
    classification = classify_intent(original, entities=entities, parameters=raw_parameters)
    intent_name = classification["intent"]
    confidence = classification["confidence"]
    confidence_level = classification.get("confidence_level", "HIGH" if confidence >= 0.75 else "MEDIUM")
    is_uncertain = bool(classification.get("is_uncertain", confidence < 0.60))

    # Follow-up intent & parameter inheritance (e.g. "What about 6th semester?" after previous query)
    if intent_name == "UNKNOWN" and context_result.get("prior_intent"):
        intent_name = context_result["prior_intent"]
        prior_params = dict(context_result.get("prior_parameters") or {})
        for pk, pv in prior_params.items():
            raw_parameters.setdefault(pk, pv)
        confidence = 0.84
        confidence_level = "HIGH"
        is_uncertain = False

    # 6. Validate bounds, operators, DB disambiguation, and completeness
    validation = validate_intent(
        original_request=original,
        intent_name=intent_name,
        confidence=confidence,
        entities=entities,
        parameters=raw_parameters,
        resolution=resolution,
        context_result=context_result,
    )

    conditions = list(raw_parameters.get("_conditions", []))
    logical_operator = raw_parameters.get("_logical_operator")
    public_parameters = _clean_public_parameters(raw_parameters, entities)

    # Sync default thresholds into structured conditions
    if (
        intent_name == "FIND_LOW_ATTENDANCE"
        and "attendance_threshold" in public_parameters
        and not any(c.get("field") == "attendance_percentage" for c in conditions)
    ):
        conditions.append(
            {
                "field": "attendance_percentage",
                "operator": public_parameters.get("comparison_operator", "<"),
                "value": public_parameters["attendance_threshold"],
                "raw_expression": "default low attendance (< 75%)",
            }
        )
        if len(conditions) >= 2 and not logical_operator:
            logical_operator = "AND"

    if (
        intent_name == "FILTER_MARKS"
        and "marks_threshold" in public_parameters
        and not any(c.get("field") == "marks_obtained" for c in conditions)
    ):
        conditions.append(
            {
                "field": "marks_obtained",
                "operator": public_parameters.get("comparison_operator", "<"),
                "value": public_parameters["marks_threshold"],
                "raw_expression": f"default low marks (< {public_parameters['marks_threshold']}%)",
            }
        )
        if len(conditions) >= 2 and not logical_operator:
            logical_operator = "AND"

    clar_meta = build_clarification_details(
        intent_name=intent_name,
        missing_parameters=validation["missing_parameters"],
        entities=entities,
        parameters=public_parameters,
        resolution=resolution,
        needs_clarification=validation["needs_clarification"],
        clarification_question=validation["clarification_question"],
        confidence=confidence,
    )

    # 7. Persist session context or pending clarification for follow-up turns
    if validation["success"] and user_id is not None:
        save_intent_context(
            user_id=user_id,
            intent=intent_name,
            entities=entities,
            resolved_entities=resolution["resolved_entities"],
            conditions=conditions,
            parameters=public_parameters,
        )
    elif validation["needs_clarification"] and user_id is not None and intent_name != "UNKNOWN":
        save_pending_clarification(
            user_id=user_id,
            original_request=original,
            intent=intent_name,
            entities=entities,
            parameters=public_parameters,
            missing_parameters=validation["missing_parameters"],
        )

    return {
        "success": validation["success"],
        "original_request": original,
        "intent": intent_name,
        "confidence": confidence,
        "confidence_level": confidence_level,
        "uncertainty_blocked": bool(is_uncertain and not validation["success"]),
        "entities": entities,
        "resolved_entities": resolution["resolved_entities"],
        "conditions": conditions,
        "logical_operator": logical_operator,
        "parameters": public_parameters,
        "intent_analysis": _build_intent_analysis(intent_name, entities, public_parameters, conditions),
        "missing_parameters": validation["missing_parameters"],
        "needs_clarification": validation["needs_clarification"],
        "clarification_question": validation["clarification_question"],
        "clarification_options": clar_meta["clarification_options"],
        "clarification_field": clar_meta["clarification_field"],
        "validation_errors": validation["validation_errors"],
        "ambiguities": validation["ambiguities"],
        "defaults_used": validation["defaults_used"],
        "context_used": context_result["context_used"],
        "context_summary": context_result["context_summary"],
        "provider": classification["provider"],
    }
