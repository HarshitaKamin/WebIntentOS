"""
services/entity_extractor.py — Advanced academic entity extraction from natural language.

Extracts USN, student name (including possessives), branch, semester, section,
subject code/name, result status, and navigation target page.
"""

import re

BRANCH_ALIASES: dict[str, str] = {
    "cse": "CSE",
    "cs": "CSE",
    "computer science": "CSE",
    "computer science and engineering": "CSE",
    "ise": "ISE",
    "information science": "ISE",
    "it": "IT",
    "information technology": "IT",
    "ece": "ECE",
    "electronics": "ECE",
    "electronics and communication": "ECE",
    "eee": "EEE",
    "electrical": "EEE",
    "me": "ME",
    "mechanical": "ME",
    "ce": "CE",
    "civil": "CE",
    "aiml": "AIML",
    "ai&ml": "AIML",
    "ai ml": "AIML",
    "ds": "DS",
    "data science": "DS",
}

ORDINAL_SEMESTERS: dict[str, int] = {
    "first": 1,
    "1st": 1,
    "second": 2,
    "2nd": 2,
    "third": 3,
    "3rd": 3,
    "fourth": 4,
    "4th": 4,
    "fifth": 5,
    "5th": 5,
    "sixth": 6,
    "6th": 6,
    "seventh": 7,
    "7th": 7,
    "eighth": 8,
    "8th": 8,
    "ninth": 9,
    "9th": 9,
    "tenth": 10,
    "10th": 10,
}

PAGE_ALIASES: dict[str, str] = {
    "dashboard": "dashboard",
    "home": "dashboard",
    "overview": "dashboard",
    "students": "students",
    "student": "students",
    "student directory": "students",
    "subjects": "subjects",
    "subject": "subjects",
    "courses": "subjects",
    "marks": "marks",
    "grades": "marks",
    "results": "marks",
    "attendance": "attendance",
    "reports": "reports",
    "audit": "audit",
    "audit trail": "audit",
}

USN_PATTERN = re.compile(r"\b([0-9][A-Za-z]{2}[0-9]{2}[A-Za-z]{2,3}[0-9]{2,3})\b")

SUBJECT_CODE_PATTERN = re.compile(
    r"\b([0-9]{2}[A-Za-z]{2,4}[0-9]{2,3}|[A-Za-z]{2,4}[0-9]{3,4})\b"
)

GENERIC_NON_NAME_WORDS = {
    "all",
    "low",
    "high",
    "failed",
    "fail",
    "passed",
    "pass",
    "student",
    "students",
    "marks",
    "attendance",
    "subject",
    "subjects",
    "semester",
    "sem",
    "branch",
    "section",
    "report",
    "reports",
    "pdf",
    "csv",
    "excel",
    "cse",
    "ise",
    "ece",
    "eee",
    "with",
    "whose",
    "having",
    "below",
    "above",
    "under",
    "over",
    "less",
    "more",
    "greater",
    "at",
    "least",
    "most",
    "between",
    "profile",
    "details",
    "the",
    "a",
    "an",
    "those",
    "these",
    "them",
    "that",
    "this",
    "who",
    "what",
    "show",
    "find",
    "list",
    "get",
    "generate",
    "last",
    "month",
    "today",
    "yesterday",
    "performance",
    "summary",
    "analytics",
    "comparison",
    "wise",
}


def extract_entities(text: str) -> dict:
    """Extract structured academic entities from raw natural-language text."""
    cleaned = (text or "").strip()
    lower = cleaned.lower()
    entities: dict = {}

    # 1. USN
    usn_match = USN_PATTERN.search(cleaned)
    if usn_match:
        entities["usn"] = usn_match.group(1).upper()

    # 2. Subject code (skip if identical to USN)
    for match in SUBJECT_CODE_PATTERN.finditer(cleaned):
        candidate = match.group(1).upper()
        if candidate != entities.get("usn"):
            entities["subject_code"] = candidate
            break

    # 3. Semester
    sem_patterns = [
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s*(?:semester|sem)\b",
        r"\b(?:semester|sem)\s*[-:#]?\s*(\d{1,2})\b",
        r"\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s*(?:semester|sem)\b",
    ]
    for pattern in sem_patterns:
        m = re.search(pattern, lower)
        if m:
            raw_sem = m.group(1)
            if raw_sem.isdigit():
                entities["semester"] = int(raw_sem)
            elif raw_sem in ORDINAL_SEMESTERS:
                entities["semester"] = ORDINAL_SEMESTERS[raw_sem]
            break

    # 4. Branch
    for alias in sorted(BRANCH_ALIASES.keys(), key=len, reverse=True):
        if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", lower):
            entities["branch"] = BRANCH_ALIASES[alias]
            break

    # 5. Section
    sec_match = re.search(
        r"\b(?:section|sec)\s*[-:]?\s*([a-z])\b|\b([a-z])\s+section\b",
        lower,
    )
    if sec_match:
        sec_val = sec_match.group(1) or sec_match.group(2)
        entities["section"] = sec_val.upper()

    # 6. Result status (FAIL / PASS) when explicitly stated
    if re.search(r"\b(fail|failed|failing|backlog|backlogs)\b", lower):
        entities["result_status"] = "FAIL"
    elif re.search(r"\b(passed\s+all|pass\s+students|passed\s+students)\b", lower):
        entities["result_status"] = "PASS"

    # 7. Student name (possessives like "Rahul's", quoted names, or explicit phrasing)
    if "usn" not in entities:
        name_candidate = _extract_person_name(cleaned)
        if name_candidate:
            entities["student_name"] = name_candidate

    # 8. Subject name (explicitly after "subject"/"course" or "failed <SubjectName>")
    if "subject_code" not in entities:
        sub_name = _extract_subject_name(cleaned)
        if sub_name:
            entities["subject_name"] = sub_name

    # 9. Target page (only on explicit navigation phrasing or dashboard/page keywords)
    is_nav_phrase = bool(
        re.search(r"\b(open|go\s+to|navigate(?:\s+to)?|switch\s+to|take\s+me\s+to|visit)\b", lower)
        or re.search(r"\b(dashboard|home|overview)\b", lower)
        or re.search(r"\b(page|module|tab|screen)\b", lower)
    )
    if is_nav_phrase:
        for alias in sorted(PAGE_ALIASES.keys(), key=len, reverse=True):
            if re.search(rf"\b{re.escape(alias)}\b", lower):
                entities["target_page"] = PAGE_ALIASES[alias]
                break

    return entities


def _extract_person_name(text: str) -> str | None:
    """Extract a likely student name from possessive, quoted, or prepositional patterns."""
    # Possessive form: "Show Rahul's marks", "Ananya Rao's attendance"
    possessive = re.search(
        r"\b([A-Za-z][A-Za-z\.]+(?:\s+[A-Za-z][A-Za-z\.]+)?)'s\s+(?:marks|attendance|profile|details|grades|results|report)\b",
        text,
        flags=re.IGNORECASE,
    )
    if possessive:
        cand = _trim_leading_verbs(possessive.group(1).strip())
        if cand and not _is_generic_phrase(cand):
            return cand

    quoted = re.search(r'["\']([A-Za-z][A-Za-z\s\.]{1,50})["\']', text)
    if quoted and "subject" not in text.lower():
        cand = quoted.group(1).strip()
        if not _is_generic_phrase(cand):
            return cand

    patterns = [
        r"\b(?:student|profile\s+of|marks\s+of|marks\s+for|attendance\s+of|attendance\s+for)\s+([A-Za-z][A-Za-z\.]+(?:\s+[A-Za-z][A-Za-z\.]+){0,2})",
        r"\bfor\s+student\s+([A-Za-z][A-Za-z\.]+(?:\s+[A-Za-z][A-Za-z\.]+){0,2})",
    ]
    for pattern in patterns:
        m = re.search(pattern, text, flags=re.IGNORECASE)
        if m:
            cand = _trim_trailing_stop_tokens(m.group(1).strip())
            if cand and not _is_generic_phrase(cand):
                return cand
    return None


def _extract_subject_name(text: str) -> str | None:
    """Extract a subject name when referenced explicitly or after 'failed <Subject>'."""
    patterns = [
        r'\b(?:subject|course)\s+["\']([A-Za-z0-9][A-Za-z0-9\s&\-]{1,60})["\']',
        r"\b(?:subject|course)\s+(?:called|named)?\s*([A-Za-z][A-Za-z0-9\s&\-]{2,45})",
        r"\bfailed\s+(?:in\s+)?([A-Za-z][A-Za-z0-9\s&\-]{2,45})(?:[\.\?\!]|$)",
    ]
    for pattern in patterns:
        m = re.search(pattern, text, flags=re.IGNORECASE)
        if m:
            raw = m.group(1).strip()
            # Reject failed subject count phrases like "more than two subjects"
            if re.search(r"\bsubjects?\b", raw, flags=re.IGNORECASE):
                continue
            cand = _trim_trailing_stop_tokens(raw)
            if cand and not _is_generic_phrase(cand):
                return cand
    return None


def _trim_leading_verbs(phrase: str) -> str:
    leading = {"show", "get", "find", "view", "check", "open", "display", "fetch"}
    tokens = phrase.split()
    while tokens and tokens[0].lower() in leading:
        tokens.pop(0)
    return " ".join(tokens)


def _trim_trailing_stop_tokens(phrase: str) -> str:
    stop_words = {
        "in",
        "with",
        "from",
        "of",
        "semester",
        "sem",
        "branch",
        "section",
        "below",
        "above",
        "under",
        "over",
        "and",
        "or",
    }
    tokens = phrase.split()
    kept = []
    for tok in tokens:
        cleaned = tok.strip(",.?")
        if cleaned.lower() in stop_words:
            break
        kept.append(cleaned)
    return " ".join(kept)


def _is_generic_phrase(phrase: str) -> bool:
    tokens = [t.lower() for t in phrase.split() if t.strip()]
    if not tokens:
        return True
    return all(t in GENERIC_NON_NAME_WORDS for t in tokens)
