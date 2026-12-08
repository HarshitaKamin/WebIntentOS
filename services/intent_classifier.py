"""
services/intent_classifier.py — Hybrid rule-based + optional LLM intent classifier.

Produces a ranked intent prediction and a calibrated confidence score without
relying solely on exact keyword equality. Includes a clean optional LLM provider
interface that stays inactive unless explicitly configured.
"""

from abc import ABC, abstractmethod
import os
import re

from services.intent_registry import SUPPORTED_INTENTS


class BaseIntentLLMProvider(ABC):
    """Configurable interface for an optional external LLM intent classifier."""

    @abstractmethod
    def classify(self, normalized_text: str, entities: dict, parameters: dict) -> dict | None:
        """Return {'intent': str, 'confidence': float} or None if unavailable."""


class NullIntentLLMProvider(BaseIntentLLMProvider):
    """Default provider when no external LLM API key is configured."""

    def classify(self, normalized_text: str, entities: dict, parameters: dict) -> dict | None:
        return None


def get_llm_provider() -> BaseIntentLLMProvider:
    """Return configured LLM provider, or NullIntentLLMProvider by default."""
    provider_name = (os.environ.get("INTENT_LLM_PROVIDER") or "").strip().lower()
    api_key = (os.environ.get("INTENT_LLM_API_KEY") or "").strip()
    if not provider_name or not api_key:
        return NullIntentLLMProvider()
    # Placeholder hook: external SDK adapters can be registered here later
    return NullIntentLLMProvider()


def normalize_text(text: str) -> str:
    """Normalize user input for deterministic linguistic analysis."""
    cleaned = (text or "").strip().lower()
    cleaned = cleaned.replace("percent", "%")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


def classify_intent(
    text: str,
    entities: dict,
    parameters: dict,
    llm_provider: BaseIntentLLMProvider | None = None,
) -> dict:
    """
    Score all registered intents using linguistic signals, extracted entities,
    and extracted parameters. Returns intent, calibrated confidence, and provider.
    """
    norm = normalize_text(text)
    if not norm:
        return {"intent": "UNKNOWN", "confidence": 0.0, "provider": "hybrid-rule-engine"}

    scores: dict[str, float] = {name: 0.0 for name in SUPPORTED_INTENTS}

    has_report_verb = bool(re.search(r"\b(generate|export|download|create|prepare)\b", norm))
    has_report_noun = bool(re.search(r"\b(report|reports|pdf|csv|summary\s+sheet)\b", norm))
    has_report = has_report_verb or has_report_noun or ("report_format" in parameters)

    has_nav_verb = bool(re.search(r"\b(open|go\s+to|navigate|switch\s+to|take\s+me\s+to|visit)\b", norm))
    has_search_verb = bool(re.search(r"\b(search|find|lookup|look\s+up|identify|spot)\b", norm))
    has_filter_verb = bool(re.search(r"\b(filter|list|show|display|get|fetch|who|which|give)\b", norm))
    has_view_verb = bool(re.search(r"\b(view|show|open|check|get|see|details|profile)\b", norm))

    has_student_word = bool(re.search(r"\bstudents?\b", norm))
    has_plural_students = bool(re.search(r"\bstudents\b", norm))
    has_subject_word = bool(re.search(r"\b(subjects?|courses?|papers?)\b", norm))
    has_marks_word = bool(re.search(r"\b(marks|score|scored|scores|scoring|grade|grades|result|results|performance)\b", norm))
    has_attendance_word = bool(re.search(r"\b(attendance|present|absent|classes|attended|defaulter|defaulters|shortage)\b", norm))
    has_fail_word = bool(re.search(r"\b(fail|failed|failing|backlog|backlogs|arrear|arrears|not\s+passed|didn't\s+pass|did\s+not\s+pass)\b", norm))
    has_low_word = bool(re.search(r"\b(low|shortage|short|poor|insufficient|defaulter|defaulters|weak|lagging)\b", norm))
    has_dashboard_word = bool(re.search(r"\b(dashboard|home|overview)\b", norm))
    has_compare_word = bool(re.search(r"\b(compare|comparison|versus|vs\.?|correlation|correlate|against|alongside)\b", norm))
    has_semester_wise = bool(re.search(r"\b(semester[\s\-]+wise|sem[\s\-]+wise|by\s+semester|across\s+semesters|each\s+semester|per\s+semester)\b", norm))

    has_student_identity = ("usn" in entities) or ("student_name" in entities)
    has_subject_identity = ("subject_code" in entities) or ("subject_name" in entities)
    has_student_filters = any(k in entities for k in ("semester", "branch", "section"))

    # --- Dashboard / Navigation ---
    if has_dashboard_word and not (has_marks_word or has_attendance_word or has_report):
        scores["SHOW_DASHBOARD"] += 0.85
        if has_nav_verb:
            scores["SHOW_DASHBOARD"] += 0.10

    if has_nav_verb and "target_page" in entities and entities["target_page"] != "dashboard":
        if not (has_report or "attendance_threshold" in parameters or "marks_threshold" in parameters or has_student_identity):
            scores["NAVIGATE_TO_PAGE"] += 0.86

    # --- Semester-wise Performance & Attendance-vs-Marks Comparison ---
    if (has_compare_word or (has_attendance_word and has_marks_word and not ("attendance_threshold" in parameters or "marks_threshold" in parameters))) and not has_report:
        if has_attendance_word and has_marks_word:
            scores["COMPARE_ATTENDANCE_AND_MARKS"] += 0.90
            if has_compare_word:
                scores["COMPARE_ATTENDANCE_AND_MARKS"] += 0.06

    if has_semester_wise and (has_marks_word or has_attendance_word or has_student_word) and not has_report:
        scores["VIEW_SEMESTER_PERFORMANCE"] += 0.94
        if has_marks_word:
            scores["VIEW_SEMESTER_PERFORMANCE"] += 0.04

    # --- Report Generation Intents ---
    if has_report:
        if has_attendance_word or "attendance_threshold" in parameters:
            scores["GENERATE_ATTENDANCE_REPORT"] += 0.88
            if "report_format" in parameters:
                scores["GENERATE_ATTENDANCE_REPORT"] += 0.08
        elif has_marks_word or has_fail_word or "marks_threshold" in parameters:
            scores["GENERATE_MARKS_REPORT"] += 0.88
            if "report_format" in parameters:
                scores["GENERATE_MARKS_REPORT"] += 0.08
        elif has_student_word or has_student_identity or has_student_filters:
            scores["GENERATE_STUDENT_REPORT"] += 0.84
            if "report_format" in parameters:
                scores["GENERATE_STUDENT_REPORT"] += 0.08

    # --- Attendance Intents ---
    if has_attendance_word and not has_report:
        if has_student_identity and not ("attendance_threshold" in parameters or "attendance_min" in parameters or has_low_word):
            scores["VIEW_STUDENT_ATTENDANCE"] += 0.88
            if has_view_verb:
                scores["VIEW_STUDENT_ATTENDANCE"] += 0.07
        elif "attendance_threshold" in parameters or "attendance_min" in parameters or has_subject_identity:
            scores["FILTER_ATTENDANCE"] += 0.88
            if "comparison_operator" in parameters or has_subject_identity:
                scores["FILTER_ATTENDANCE"] += 0.06
            if has_student_filters:
                scores["FILTER_ATTENDANCE"] += 0.03
        elif has_low_word:
            scores["FIND_LOW_ATTENDANCE"] += 0.86
            if has_filter_verb or has_search_verb:
                scores["FIND_LOW_ATTENDANCE"] += 0.06
        elif has_student_word or has_student_filters:
            scores["FILTER_ATTENDANCE"] += 0.72

    # --- Marks & Failed Student Intents ---
    if (has_marks_word or has_fail_word) and not has_report:
        if has_fail_word or "failed_subject_count" in parameters:
            scores["FIND_FAILED_STUDENTS"] += 0.86
            if "failed_subject_count" in parameters:
                scores["FIND_FAILED_STUDENTS"] += 0.08
            if has_student_filters or has_subject_identity:
                scores["FIND_FAILED_STUDENTS"] += 0.03
        elif "marks_threshold" in parameters or "marks_min" in parameters:
            scores["FILTER_MARKS"] += 0.88
            if "comparison_operator" in parameters:
                scores["FILTER_MARKS"] += 0.06
        elif has_student_identity:
            scores["VIEW_STUDENT_MARKS"] += 0.90
            if has_view_verb:
                scores["VIEW_STUDENT_MARKS"] += 0.05
        elif has_plural_students and (has_low_word or has_student_filters):
            # e.g. "Show students with low marks." -> cohort filter (clarifies semester/threshold)
            scores["FILTER_MARKS"] += 0.84
        elif has_student_word:
            scores["VIEW_STUDENT_MARKS"] += 0.78
        elif has_subject_identity or has_student_filters or has_low_word:
            scores["FILTER_MARKS"] += 0.80

    # --- Subject Intents ---
    if has_subject_word and not (has_marks_word or has_attendance_word or has_fail_word or has_report):
        if has_subject_identity and not (has_student_filters and not has_view_verb):
            scores["VIEW_SUBJECT"] += 0.84
        elif has_search_verb or has_filter_verb or has_student_filters:
            scores["SEARCH_SUBJECTS"] += 0.82
            if has_student_filters:
                scores["SEARCH_SUBJECTS"] += 0.06
    elif "subject_code" in entities and not (has_marks_word or has_attendance_word or has_report):
        scores["VIEW_SUBJECT"] += 0.80

    # --- Student Directory / Profile Intents ---
    if (has_student_word or has_student_identity) and not (
        has_marks_word or has_attendance_word or has_fail_word or has_report or has_subject_word
    ):
        if has_student_identity:
            if re.search(r"\b(profile|view|details|open)\b", norm):
                scores["VIEW_STUDENT"] += 0.88
            elif has_search_verb:
                scores["SEARCH_STUDENTS"] += 0.86
            else:
                scores["VIEW_STUDENT"] += 0.82
        elif has_student_filters:
            scores["FILTER_STUDENTS"] += 0.85
            if has_filter_verb:
                scores["FILTER_STUDENTS"] += 0.07
        elif has_search_verb or has_filter_verb:
            scores["SEARCH_STUDENTS"] += 0.78

    # Rank intents
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    best_intent, best_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0

    # Optional external LLM fallback/assist when rule confidence is low and provider exists
    provider_used = "hybrid-rule-engine"
    if best_score < 0.40:
        provider = llm_provider or get_llm_provider()
        llm_guess = provider.classify(norm, entities, parameters)
        if llm_guess and llm_guess.get("intent") in SUPPORTED_INTENTS:
            conf = round(min(float(llm_guess.get("confidence", 0.5)), 0.95), 2)
            return {
                "intent": llm_guess["intent"],
                "confidence": conf,
                "confidence_level": "HIGH" if conf >= 0.75 else ("MEDIUM" if conf >= 0.60 else "LOW"),
                "is_uncertain": conf < 0.60,
                "alternatives": [],
                "provider": "configured-llm-provider",
            }

    if best_score < 0.35:
        return {
            "intent": "UNKNOWN",
            "confidence": round(best_score, 2),
            "confidence_level": "LOW",
            "is_uncertain": True,
            "alternatives": [],
            "provider": provider_used,
        }

    # Calibrate confidence based on rule score + margin over second best
    margin = max(0.0, best_score - second_score)
    calibrated = round(min(0.98, best_score * 0.92 + min(margin, 0.25) * 0.25), 2)
    confidence_level = "HIGH" if calibrated >= 0.75 else ("MEDIUM" if calibrated >= 0.60 else "LOW")
    alternatives = [
        {"intent": name, "confidence": round(min(0.95, sc * 0.9), 2)}
        for name, sc in ranked[:3]
        if sc >= 0.35 and name != best_intent
    ]
    return {
        "intent": best_intent,
        "confidence": calibrated,
        "confidence_level": confidence_level,
        "is_uncertain": calibrated < 0.60,
        "alternatives": alternatives,
        "provider": provider_used,
    }
