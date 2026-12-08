"""
services/workflow_planner.py — Main Intelligent Workflow Planner service.

Coordinates Intent Engine parsing, workflow step construction, DAG dependency
resolution, validation, serialization, clarification revision updates, and safe
persistence without executing any academic operations.
"""

from flask import has_app_context
from sqlalchemy.exc import SQLAlchemyError

from models import Workflow, db
from services.audit_service import record_clarification_audit, record_planning_audit
from services.clarification_engine import build_clarification_details
from services.context_manager import clear_pending_clarification, save_intent_context
from services.entity_extractor import extract_entities
from services.entity_resolver import resolve_entities_from_db
from services.intent_classifier import classify_intent
from services.intent_engine import _build_intent_analysis, _clean_public_parameters, parse_intent
from services.intent_validator import validate_intent
from services.parameter_extractor import extract_parameters
from services.workflow_builder import build_workflow_steps
from services.workflow_serializer import generate_workflow_id, serialize_workflow
from services.workflow_validator import validate_workflow


def _sanitize_for_storage(workflow_payload: dict) -> dict:
    """Strip transient resolved DB records before persisting workflow JSON."""
    return {
        "workflow_id": workflow_payload["workflow_id"],
        "version": workflow_payload.get("version", 1),
        "original_request": workflow_payload["original_request"],
        "intent": workflow_payload["intent"],
        "confidence": workflow_payload.get("confidence", 0.0),
        "confidence_level": workflow_payload.get("confidence_level", "LOW"),
        "intent_analysis": workflow_payload.get("intent_analysis") or {},
        "status": workflow_payload["status"],
        "risk_level": workflow_payload["risk_level"],
        "steps": workflow_payload["steps"],
        "execution_order": workflow_payload["execution_order"],
        "parallel_groups": workflow_payload["parallel_groups"],
        "required_permissions": workflow_payload["required_permissions"],
        "requires_approval": workflow_payload["requires_approval"],
        "entities": workflow_payload["entities"],
        "parameters": workflow_payload["parameters"],
        "conditions": workflow_payload["conditions"],
        "logical_operator": workflow_payload["logical_operator"],
        "missing_parameters": workflow_payload.get("missing_parameters", []),
        "clarification_question": workflow_payload.get("clarification_question"),
        "clarification_options": workflow_payload.get("clarification_options", []),
    }


def _persist_workflow(workflow_payload: dict, user_id: int) -> str:
    """
    Persist a workflow plan (READY_FOR_APPROVAL or NEEDS_CLARIFICATION) safely,
    avoiding duplicate identical plans for the same user.
    """
    status = workflow_payload["status"]
    existing = (
        Workflow.query.filter_by(
            user_id=user_id,
            original_request=workflow_payload["original_request"],
            intent_name=workflow_payload["intent"],
            status=status,
        )
        .order_by(Workflow.created_at.desc())
        .first()
    )
    if existing is not None and existing.workflow_json.get("steps") == workflow_payload["steps"]:
        return existing.workflow_id

    try:
        stored_json = _sanitize_for_storage(workflow_payload)
        record = Workflow(
            workflow_id=workflow_payload["workflow_id"],
            user_id=user_id,
            original_request=workflow_payload["original_request"],
            intent_name=workflow_payload["intent"],
            workflow_json=stored_json,
            status=status,
            risk_level=workflow_payload["risk_level"],
        )
        db.session.add(record)
        db.session.commit()
        return record.workflow_id
    except SQLAlchemyError:
        db.session.rollback()
        raise


def plan_workflow(
    user_request: str,
    user_id: int | None = None,
    persist: bool = True,
) -> dict:
    """
    End-to-end planning pipeline:
        Natural Language Request -> Intent Engine -> Builder -> DAG Resolver ->
        Validator -> Serializer -> Optional DB Persistence (never executed).
    """
    intent_result = parse_intent(user_request, user_id=user_id)
    workflow_id = generate_workflow_id()

    # Do not build executable steps if intent parsing failed or needs clarification
    if not intent_result.get("success"):
        validation = {
            "valid": False,
            "errors": [],
            "execution_order": [],
            "parallel_groups": [],
            "required_permissions": [],
            "risk_level": "LOW",
            "requires_approval": False,
        }
        payload = serialize_workflow(workflow_id, intent_result, [], validation)

        persisted_id = None
        should_persist_clarification = (
            persist
            and user_id is not None
            and has_app_context()
            and payload["status"] == "NEEDS_CLARIFICATION"
            and payload["intent"] != "UNKNOWN"
            and not payload["validation_errors"]
        )
        if should_persist_clarification:
            persisted_id = _persist_workflow(payload, user_id=user_id)
            payload["workflow_id"] = persisted_id

        if persist and user_id is not None and has_app_context():
            record_planning_audit(
                user_id=user_id,
                original_request=user_request,
                workflow_payload=payload,
                persisted_workflow_id=persisted_id,
            )
        return payload

    steps = build_workflow_steps(intent_result)
    validation = validate_workflow(intent_result, steps)
    payload = serialize_workflow(workflow_id, intent_result, steps, validation)

    persisted_id = None
    if persist and payload["success"] and user_id is not None and has_app_context():
        persisted_id = _persist_workflow(payload, user_id=user_id)
        payload["workflow_id"] = persisted_id

    if persist and user_id is not None and has_app_context():
        record_planning_audit(
            user_id=user_id,
            original_request=user_request,
            workflow_payload=payload,
            persisted_workflow_id=persisted_id,
        )

    return payload


def clarify_workflow(
    workflow_id: str,
    user_id: int,
    response_text: str | None = None,
    selected_option: dict | None = None,
) -> tuple[dict, int]:
    """
    Update an existing `NEEDS_CLARIFICATION` workflow using the user's answer or
    interactive clarification option while preserving previously extracted parameters.
    """
    record, err = get_workflow_record(workflow_id, user_id)
    if err == "NOT_FOUND":
        return {"success": False, "error": "Workflow not found."}, 404
    if err == "FORBIDDEN":
        return {"success": False, "error": "Access denied for this workflow."}, 403
    if record.status != "NEEDS_CLARIFICATION":
        return {
            "success": False,
            "error": f"Workflow in status '{record.status}' does not require clarification.",
        }, 400

    wf_json = dict(record.workflow_json or {})
    prev_request = record.original_request or ""
    prev_entities = dict(wf_json.get("entities") or {})
    prev_params = dict(wf_json.get("parameters") or {})

    opt = selected_option if isinstance(selected_option, dict) else {}
    reply = (response_text or "").strip()

    if opt.get("replace_request") and opt.get("append_text"):
        combined_text = str(opt["append_text"]).strip()
        clear_pending_clarification(user_id)
        intent_result = parse_intent(combined_text, user_id=user_id, _skip_clarification_merge=True)
    else:
        append_part = reply or str(opt.get("append_text") or "").strip()
        combined_text = f"{prev_request} {append_part}".strip() if append_part else prev_request

        # Extract any newly provided entities/parameters from the clarification reply
        new_entities = extract_entities(append_part) if append_part else {}
        merged_entities = {**prev_entities, **new_entities, **(opt.get("patch_entities") or {})}

        resolution = resolve_entities_from_db(combined_text, merged_entities)
        for key, val in resolution.get("enriched_entities", {}).items():
            merged_entities.setdefault(key, val)

        raw_params = extract_parameters(combined_text, entities=merged_entities)
        # Preserve previous non-conflicting numeric/format/date parameters
        for pk, pv in prev_params.items():
            raw_params.setdefault(pk, pv)
        for pk, pv in (opt.get("patch_parameters") or {}).items():
            raw_params[pk] = pv

        # Reclassify using merged entities & parameters, keeping original intent if reply was short
        classification = classify_intent(combined_text, entities=merged_entities, parameters=raw_params)
        intent_name = classification["intent"]
        if intent_name == "UNKNOWN" and record.intent_name and record.intent_name != "UNKNOWN":
            intent_name = record.intent_name
            confidence = 0.88
            confidence_level = "HIGH"
            is_uncertain = False
        else:
            confidence = max(classification["confidence"], 0.85 if intent_name == record.intent_name else classification["confidence"])
            confidence_level = "HIGH" if confidence >= 0.75 else ("MEDIUM" if confidence >= 0.60 else "LOW")
            is_uncertain = confidence < 0.60

        validation = validate_intent(
            original_request=combined_text,
            intent_name=intent_name,
            confidence=confidence,
            entities=merged_entities,
            parameters=raw_params,
            resolution=resolution,
            context_result={"context_used": True, "unresolved_reference": False},
        )
        conditions = list(raw_params.get("_conditions", []))
        public_params = _clean_public_parameters(raw_params, merged_entities)
        clar_meta = build_clarification_details(
            intent_name=intent_name,
            missing_parameters=validation["missing_parameters"],
            entities=merged_entities,
            parameters=public_params,
            resolution=resolution,
            needs_clarification=validation["needs_clarification"],
            clarification_question=validation["clarification_question"],
            confidence=confidence,
        )
        intent_result = {
            "success": validation["success"],
            "original_request": combined_text,
            "intent": intent_name,
            "confidence": confidence,
            "confidence_level": confidence_level,
            "uncertainty_blocked": bool(is_uncertain and not validation["success"]),
            "entities": merged_entities,
            "resolved_entities": resolution["resolved_entities"],
            "conditions": conditions,
            "logical_operator": raw_params.get("_logical_operator"),
            "parameters": public_params,
            "intent_analysis": _build_intent_analysis(intent_name, merged_entities, public_params, conditions),
            "missing_parameters": validation["missing_parameters"],
            "needs_clarification": validation["needs_clarification"],
            "clarification_question": validation["clarification_question"],
            "clarification_options": clar_meta["clarification_options"],
            "clarification_field": clar_meta["clarification_field"],
            "validation_errors": validation["validation_errors"],
            "ambiguities": validation["ambiguities"],
            "defaults_used": validation["defaults_used"],
            "context_used": True,
            "context_summary": f"Clarified workflow {record.workflow_id} (preserved prior parameters).",
        }
        if validation["success"]:
            clear_pending_clarification(user_id)
            save_intent_context(
                user_id=user_id,
                intent=intent_name,
                entities=merged_entities,
                resolved_entities=resolution["resolved_entities"],
                conditions=conditions,
                parameters=public_params,
            )

    next_version = (record.version or 1) + 1
    if intent_result.get("success"):
        steps = build_workflow_steps(intent_result)
        wf_val = validate_workflow(intent_result, steps)
    else:
        steps = []
        wf_val = {
            "valid": False,
            "errors": [],
            "execution_order": [],
            "parallel_groups": [],
            "required_permissions": [],
            "risk_level": "LOW",
            "requires_approval": False,
        }

    payload = serialize_workflow(record.workflow_id, intent_result, steps, wf_val, version=next_version)
    payload["clarified_from_version"] = record.version or 1

    try:
        record.original_request = payload["original_request"]
        record.intent_name = payload["intent"]
        record.status = payload["status"]
        record.risk_level = payload["risk_level"]
        record.version = next_version
        record.workflow_json = _sanitize_for_storage(payload)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        return {"success": False, "error": "Unable to update workflow with clarification."}, 500

    record_clarification_audit(
        workflow_id=record.workflow_id,
        user_id=user_id,
        workflow_payload=payload,
        clarification_reply=(reply or opt.get("label") or opt.get("append_text") or "option selected"),
    )

    code = 400 if (payload["validation_errors"] and not payload["needs_clarification"]) else 200
    return payload, code


def get_workflow_record(workflow_id: str, user_id: int) -> tuple[Workflow | None, str | None]:
    """
    Fetch a stored Workflow by `workflow_id` enforcing strict user isolation.

    Returns (Workflow, None) on success, (None, 'NOT_FOUND'), or (None, 'FORBIDDEN').
    """
    cleaned = (workflow_id or "").strip()
    if not cleaned:
        return None, "NOT_FOUND"

    record = Workflow.query.filter_by(workflow_id=cleaned).first()
    if record is None:
        return None, "NOT_FOUND"
    if record.user_id != user_id:
        return None, "FORBIDDEN"
    return record, None
