"""
services/context_manager.py — Per-user session conversation context manager.

Maintains structured context across follow-up turns within the same authenticated
user session (e.g., "Show 5th semester CSE students." -> "Now filter those with
attendance below 75%." or "What about 6th semester?", as well as clarification
replies such as "Show students with low marks." -> "5th semester").
"""

import re
from flask import has_request_context, session

CONTEXT_ENTITY_KEYS = ("branch", "semester", "section", "usn", "student_name", "subject_code", "subject_name")

GROUP_REFERENCE_PATTERN = re.compile(
    r"\b(those\s+students|these\s+students|those|them|same\s+students|same\s+group|same\s+semester|same\s+branch|that\s+group)\b",
    flags=re.IGNORECASE,
)

SINGLE_STUDENT_REFERENCE_PATTERN = re.compile(
    r"\b(that\s+student|this\s+student|his|her|their)\b",
    flags=re.IGNORECASE,
)

FOLLOW_UP_PATTERN = re.compile(
    r"^\s*(?:what\s+about|how\s+about|and\s+(?:in|for)|only\s+(?:in|for)|same\s+for|now\s+(?:show|filter|check)|filter\s+by)\b",
    flags=re.IGNORECASE,
)


def _session_key(user_id: int | str | None) -> str:
    uid = "anonymous" if user_id is None else str(user_id)
    return f"intent_context_{uid}"


def _clarification_key(user_id: int | str | None) -> str:
    uid = "anonymous" if user_id is None else str(user_id)
    return f"intent_clarification_{uid}"


def get_intent_context(user_id: int | None) -> dict | None:
    """Return the stored structured context for the current authenticated user."""
    if not has_request_context() or user_id is None:
        return None
    ctx = session.get(_session_key(user_id))
    return dict(ctx) if isinstance(ctx, dict) else None


def reset_intent_context(user_id: int | None) -> None:
    """Clear stored intent and clarification context for the given user."""
    if not has_request_context() or user_id is None:
        return
    session.pop(_session_key(user_id), None)
    session.pop(_clarification_key(user_id), None)
    session.modified = True


def save_pending_clarification(
    user_id: int | None,
    original_request: str,
    intent: str,
    entities: dict,
    parameters: dict,
    missing_parameters: list[str],
) -> None:
    """Persist pending clarification details so short user answers retain prior intent/entities."""
    if not has_request_context() or user_id is None:
        return
    if intent == "UNKNOWN":
        return
    session[_clarification_key(user_id)] = {
        "original_request": original_request,
        "intent": intent,
        "entities": dict(entities or {}),
        "parameters": dict(parameters or {}),
        "missing_parameters": list(missing_parameters or []),
    }
    session.modified = True


def get_pending_clarification(user_id: int | None) -> dict | None:
    if not has_request_context() or user_id is None:
        return None
    val = session.get(_clarification_key(user_id))
    return dict(val) if isinstance(val, dict) else None


def clear_pending_clarification(user_id: int | None) -> None:
    if not has_request_context() or user_id is None:
        return
    session.pop(_clarification_key(user_id), None)
    session.modified = True


def save_intent_context(
    user_id: int | None,
    intent: str,
    entities: dict,
    resolved_entities: dict,
    conditions: list[dict],
    parameters: dict | None = None,
) -> None:
    """Persist structured context after a successful intent parse."""
    if not has_request_context() or user_id is None:
        return
    if intent in {"UNKNOWN", "SHOW_DASHBOARD", "NAVIGATE_TO_PAGE"}:
        return

    stored_entities = {k: entities[k] for k in CONTEXT_ENTITY_KEYS if k in entities}
    students = resolved_entities.get("students") or []
    subjects = resolved_entities.get("subjects") or []

    # Preserve single resolved student USN/name for follow-ups like "Show his attendance"
    if len(students) == 1:
        stored_entities.setdefault("usn", students[0]["usn"])
        stored_entities.setdefault("student_name", students[0]["name"])

    session[_session_key(user_id)] = {
        "last_intent": intent,
        "entities": stored_entities,
        "parameters": dict(parameters or {}),
        "resolved_students": students[:10],
        "resolved_subjects": subjects[:5],
        "conditions": conditions,
    }
    session.pop(_clarification_key(user_id), None)
    session.modified = True


def apply_context_references(
    raw_text: str,
    entities: dict,
    user_id: int | None,
) -> dict:
    """
    Resolve conversational references ("those", "them", "that student", "his/her",
    or "what about 6th semester") and active clarification replies from session context
    without overriding explicit new entities.
    """
    text = (raw_text or "").strip()
    has_group_ref = bool(GROUP_REFERENCE_PATTERN.search(text))
    has_single_ref = bool(SINGLE_STUDENT_REFERENCE_PATTERN.search(text))
    has_follow_up = bool(FOLLOW_UP_PATTERN.search(text))

    # 1. Check if the user is answering a pending clarification question directly
    pending = get_pending_clarification(user_id)
    if pending and not has_group_ref and not has_single_ref:
        lower = text.lower()
        looks_like_short_reply = (
            len(text.split()) <= 6
            and not re.search(r"\b(weather|dashboard|flight|pizza)\b", lower)
            and bool(
                any(k in entities for k in ("semester", "branch", "section", "usn", "student_name", "subject_code", "subject_name"))
                or re.search(r"\b(all|below|above|under|over|<|>|%|percent|marks|attendance)\b", lower)
            )
        )
        if looks_like_short_reply:
            merged = dict(pending.get("entities") or {})
            merged.update(entities)
            return {
                "entities": merged,
                "context_used": True,
                "context_summary": f"Applied clarification response to '{pending.get('original_request', '')}'.",
                "unresolved_reference": False,
                "clarification_base": pending,
            }

    if not has_group_ref and not has_single_ref and not has_follow_up:
        return {
            "entities": entities,
            "context_used": False,
            "context_summary": None,
            "unresolved_reference": False,
        }

    ctx = get_intent_context(user_id)
    if not ctx or not ctx.get("entities"):
        # Unresolved "those"/"that student" without prior context triggers clarification;
        # a leading "What about ..." with no prior context passes through cleanly.
        return {
            "entities": entities,
            "context_used": False,
            "context_summary": None,
            "unresolved_reference": (has_group_ref or has_single_ref),
        }

    prior_entities: dict = ctx["entities"]
    merged = dict(entities)
    inherited_parts: list[str] = []

    if has_single_ref:
        for key in ("usn", "student_name"):
            if key not in merged and key in prior_entities:
                merged[key] = prior_entities[key]
                inherited_parts.append(f"{key}={prior_entities[key]}")

    if has_group_ref or has_follow_up:
        for key in ("branch", "semester", "section"):
            if key not in merged and key in prior_entities:
                merged[key] = prior_entities[key]
                inherited_parts.append(f"{key}={prior_entities[key]}")

    if not inherited_parts:
        if has_single_ref and not ("usn" in prior_entities or "student_name" in prior_entities):
            return {
                "entities": merged,
                "context_used": False,
                "context_summary": None,
                "unresolved_reference": True,
            }
        # Even if follow-up overrode entities (e.g. "What about 6th semester?"), inherit prior intent hint
        if has_follow_up and ctx.get("last_intent"):
            return {
                "entities": merged,
                "context_used": True,
                "context_summary": f"Follow-up context from previous intent ({ctx['last_intent']}).",
                "unresolved_reference": False,
                "prior_intent": ctx["last_intent"],
                "prior_parameters": ctx.get("parameters") or {},
            }
        return {
            "entities": merged,
            "context_used": False,
            "context_summary": None,
            "unresolved_reference": False,
        }

    return {
        "entities": merged,
        "context_used": True,
        "context_summary": "Inherited from previous turn: " + ", ".join(inherited_parts),
        "unresolved_reference": False,
        "prior_intent": ctx.get("last_intent") if has_follow_up else None,
        "prior_parameters": ctx.get("parameters") if has_follow_up else {},
    }
