"""
services/parameter_extractor.py — Advanced numerical, operator, date, and
multi-condition extraction engine.
"""

import re

WORD_NUMBERS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}

# Ordered longest/most-specific first to avoid partial substring overlap
OPERATOR_PATTERNS: list[tuple[str, str]] = [
    (r"(?:greater\s+than\s+or\s+equal\s+to|at\s+least|minimum(?:\s+of)?|not\s+less\s+than|>=)", ">="),
    (r"(?:less\s+than\s+or\s+equal\s+to|at\s+most|maximum(?:\s+of)?|no\s+more\s+than|up\s+to|<=)", "<="),
    (r"(?:more\s+than|greater\s+than|above|over|higher\s+than|exceeding|>)", ">"),
    (r"(?:less\s+than|below|under|lower\s+than|fewer\s+than|not\s+meeting|<)", "<"),
    (r"(?:equal\s+to|equals|exactly|=)", "="),
]

NUM_TOKEN = r"(-?\d+(?:\.\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten)"


def _to_number(token: str) -> int | float:
    low = token.strip().lower()
    if low in WORD_NUMBERS:
        return WORD_NUMBERS[low]
    val = float(low)
    return int(val) if val.is_integer() else val


def _extract_numeric_conditions(text: str) -> list[dict]:
    """
    Scan `text` for non-overlapping comparison expressions and classify each
    condition to its target field (`attendance_percentage`, `marks_obtained`,
    `failed_subject_count`, or `student_limit`).
    """
    lower = text.lower()
    matches: list[dict] = []
    consumed_spans: list[tuple[int, int]] = []

    def _overlaps(start: int, end: int) -> bool:
        return any(not (end <= s or start >= e) for s, e in consumed_spans)

    # 1. BETWEEN X and Y
    between_re = re.compile(
        rf"\bbetween\s+{NUM_TOKEN}\s*%?\s*(?:and|to)\s+{NUM_TOKEN}\s*(?:%|percent|marks)?",
        flags=re.IGNORECASE,
    )
    for m in between_re.finditer(lower):
        lo = _to_number(m.group(1))
        hi = _to_number(m.group(2))
        matches.append(
            {
                "start": m.start(),
                "end": m.end(),
                "operator": "BETWEEN",
                "value": [lo, hi],
                "min": lo,
                "max": hi,
                "raw_expression": text[m.start():m.end()].strip(),
            }
        )
        consumed_spans.append((m.start(), m.end()))

    # 2. Single-threshold operators
    for op_pat, op_symbol in OPERATOR_PATTERNS:
        regex = re.compile(
            rf"(?:(?<=\s)|^)(not\s+)?{op_pat}\s+{NUM_TOKEN}\s*(%|percent|marks|subjects?|students?|records?)?",
            flags=re.IGNORECASE,
        )
        for m in regex.finditer(lower):
            if _overlaps(m.start(), m.end()):
                continue
            negated = bool(m.group(1))
            val = _to_number(m.group(2))
            unit = (m.group(3) or "").lower()
            matches.append(
                {
                    "start": m.start(),
                    "end": m.end(),
                    "operator": op_symbol,
                    "value": val,
                    "unit": unit,
                    "negated": negated,
                    "raw_expression": text[m.start():m.end()].strip(),
                }
            )
            consumed_spans.append((m.start(), m.end()))

    # Sort conditions in sentence order
    matches.sort(key=lambda item: item["start"])

    # Assign domain fields using local left/right context around each condition
    resolved: list[dict] = []
    for cond in matches:
        start, end = cond["start"], cond["end"]
        unit = cond.get("unit", "")
        left_ctx = lower[max(0, start - 45):start]
        right_ctx = lower[end:min(len(lower), end + 20)]
        raw_low = cond["raw_expression"].lower()

        if "subject" in unit or re.search(r"\bfail(?:ed|ing)?\b", left_ctx):
            # Distinguish "failed subjects > 2" from "marks < 40"
            if "subject" in unit or re.search(r"\bfail(?:ed|ing)?\s+(?:in\s+)?$", left_ctx):
                field = "failed_subject_count"
            elif re.search(r"\b(marks|score|scored)\b", left_ctx):
                field = "marks_obtained"
            else:
                field = "failed_subject_count"
        elif "student" in unit or "record" in unit:
            field = "student_limit"
        elif "marks" in unit or re.search(r"\b(marks|score|scored|scoring|grade|marks_obtained)\b", left_ctx) and not re.search(r"\battendance\b", left_ctx[max(0, len(left_ctx) - 20):]):
            field = "marks_obtained"
        elif re.search(r"\battendance\b", left_ctx) or re.search(r"\battendance\b", right_ctx):
            field = "attendance_percentage"
        elif "%" in raw_low or "percent" in raw_low:
            if re.search(r"\b(marks|score|scored|scoring)\b", lower):
                field = "marks_obtained"
            else:
                field = "attendance_percentage"
        else:
            # Fallback to global context
            if re.search(r"\battendance\b", lower):
                field = "attendance_percentage"
            elif re.search(r"\b(marks|score|scored|scoring)\b", lower):
                field = "marks_obtained"
            else:
                field = "value"

        # If both attendance and marks exist in left_ctx, pick whichever is closer
        att_pos = left_ctx.rfind("attendance")
        mk_pos = max(left_ctx.rfind("marks"), left_ctx.rfind("score"), left_ctx.rfind("scored"))
        if att_pos != -1 and mk_pos != -1:
            field = "attendance_percentage" if att_pos > mk_pos else "marks_obtained"

        entry = {
            "field": field,
            "operator": cond["operator"],
            "value": cond["value"],
            "raw_expression": cond["raw_expression"],
        }
        if cond["operator"] == "BETWEEN":
            entry["min"] = cond["min"]
            entry["max"] = cond["max"]
        if cond.get("negated"):
            entry["negated"] = True
        resolved.append(entry)

    return resolved


def _extract_date_parameters(lower: str) -> dict:
    """Extract relative or explicit date-range parameters without inventing dates."""
    date_params: dict = {}

    # Custom date range e.g. "from 2026-01-01 to 2026-01-31"
    custom = re.search(
        r"\bfrom\s+(\d{4}-\d{2}-\d{2})\s+to\s+(\d{4}-\d{2}-\d{2})\b",
        lower,
    )
    if custom:
        date_params["date_range"] = "custom"
        date_params["date_from"] = custom.group(1)
        date_params["date_to"] = custom.group(2)
        return date_params

    if re.search(r"\btoday\b", lower):
        date_params["date_range"] = "today"
    elif re.search(r"\byesterday\b", lower):
        date_params["date_range"] = "yesterday"
    elif re.search(r"\bthis\s+month\b", lower):
        date_params["date_range"] = "this_month"
    elif re.search(r"\blast\s+month\b", lower):
        date_params["date_range"] = "last_month"
    elif re.search(r"\bcurrent\s+semester\b", lower):
        date_params["date_range"] = "current_semester"

    return date_params


def _detect_logical_operator(lower: str, conditions_count: int, has_negation: bool) -> tuple[str | None, list[str]]:
    """Determine logical relationship (AND, OR, NOT) and detect ambiguous mixing."""
    ambiguities: list[str] = []
    # Strip "between X and Y" so its internal "and" isn't counted as a boolean join
    cleaned = re.sub(
        rf"\bbetween\s+{NUM_TOKEN}\s*%?\s*(?:and|to)\s+{NUM_TOKEN}\s*(?:%|percent|marks)?",
        " ",
        lower,
        flags=re.IGNORECASE,
    )
    has_and = bool(re.search(r"\band\b", cleaned))
    has_or = bool(re.search(r"\bor\b", cleaned))
    has_not = has_negation or bool(re.search(r"\b(not\s+in|not\s+from|excluding|except|without)\b", cleaned))

    if has_and and has_or and conditions_count >= 2:
        ambiguities.append(
            "Request mixes AND and OR logical operators without grouping. Please clarify condition precedence."
        )
        return "AND", ambiguities

    if has_or and conditions_count >= 2:
        return "OR", ambiguities
    if has_not and conditions_count <= 2:
        return "NOT", ambiguities
    if conditions_count >= 2:
        return "AND", ambiguities
    if has_not:
        return "NOT", ambiguities
    return None, ambiguities


def extract_parameters(text: str, entities: dict | None = None) -> dict:
    """
    Extract structured parameters, normalized operators, multi-condition clauses,
    logical operators, date ranges, and report formats.
    """
    cleaned = (text or "").strip()
    lower = cleaned.lower()
    params: dict = {}
    conditions: list[dict] = []
    conflicts: list[str] = []
    ambiguities: list[str] = []

    # 1. Report format
    if re.search(r"\bpdf\b", lower):
        params["report_format"] = "pdf"
    elif re.search(r"\bcsv\b", lower):
        params["report_format"] = "csv"
    elif re.search(r"\b(excel|xlsx)\b", lower):
        params["report_format"] = "excel"

    # 2. Scope indicator
    if re.search(r"\b(all\s+students|entire\s+class|everyone|all\s+records|all\s+semesters|academic\s+performance\s+reports?)\b", lower):
        params["scope_all"] = True

    # 3. Date range parameters
    params.update(_extract_date_parameters(lower))

    # 4. Top-N / limit shortcut ("top 5 students", "limit 10")
    top_match = re.search(r"\b(?:top|first|limit)\s+(\d+)\s*(?:students?|records?)?\b", lower)
    if top_match:
        params["limit"] = int(top_match.group(1))
        conditions.append(
            {
                "field": "student_limit",
                "operator": "<=",
                "value": params["limit"],
                "raw_expression": top_match.group(0).strip(),
            }
        )

    # 5. Entity equality conditions (semester, branch, section, result_status)
    if entities:
        if "semester" in entities:
            conditions.append(
                {
                    "field": "semester",
                    "operator": "=",
                    "value": entities["semester"],
                    "raw_expression": f"semester {entities['semester']}",
                }
            )
        if "branch" in entities:
            conditions.append(
                {
                    "field": "branch",
                    "operator": "=",
                    "value": entities["branch"],
                    "raw_expression": entities["branch"],
                }
            )
        if "section" in entities:
            sec_neg = bool(re.search(r"\b(not\s+in\s+section|not\s+from\s+section|excluding\s+section)\b", lower))
            cond = {
                "field": "section",
                "operator": "=",
                "value": entities["section"],
                "raw_expression": f"section {entities['section']}",
            }
            if sec_neg:
                cond["negated"] = True
            conditions.append(cond)
        if "result_status" in entities:
            conditions.append(
                {
                    "field": "result_status",
                    "operator": "=",
                    "value": entities["result_status"],
                    "raw_expression": entities["result_status"],
                }
            )

    # 6. Numeric comparison conditions
    numeric_conditions = _extract_numeric_conditions(cleaned)

    # Check same-field conflicts (e.g., two attendance conditions joined by AND)
    field_buckets: dict[str, list[dict]] = {}
    for cond in numeric_conditions:
        field_buckets.setdefault(cond["field"], []).append(cond)
        conditions.append(cond)

    for field_name, bucket in field_buckets.items():
        if len(bucket) > 1 and not re.search(r"\bor\b", lower):
            conflicts.append(
                f"Multiple conflicting conditions detected for '{field_name}'."
            )

    # Populate flat `parameters` dictionary for backward compatibility
    for cond in numeric_conditions:
        field = cond["field"]
        op = cond["operator"]
        params["comparison_operator"] = op

        if field == "attendance_percentage":
            if op == "BETWEEN":
                params["attendance_min"] = cond["min"]
                params["attendance_max"] = cond["max"]
            else:
                params["attendance_threshold"] = cond["value"]
        elif field == "marks_obtained":
            if op == "BETWEEN":
                params["marks_min"] = cond["min"]
                params["marks_max"] = cond["max"]
            else:
                params["marks_threshold"] = cond["value"]
        elif field == "failed_subject_count":
            params["failed_subject_count"] = cond["value"]
        elif field == "student_limit":
            params["limit"] = cond["value"]

    has_negation = any(c.get("negated") for c in conditions)
    logical_op, logic_ambiguities = _detect_logical_operator(
        lower, len(conditions), has_negation
    )
    ambiguities.extend(logic_ambiguities)

    params["_conditions"] = conditions
    if logical_op:
        params["_logical_operator"] = logical_op
    if conflicts:
        params["_conflicts"] = conflicts
    if ambiguities:
        params["_ambiguities"] = ambiguities

    return params
