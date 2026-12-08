"""
services/workflow_builder.py — Converts validated structured intents into ordered
workflow DAG steps using strictly registered actions and dynamic parameters.
"""

from services.workflow_registry import get_action_definition

NAVIGATION_ACTION_MAP: dict[str, str] = {
    "dashboard": "OPEN_DASHBOARD",
    "students": "OPEN_STUDENTS",
    "subjects": "OPEN_SUBJECTS",
    "marks": "OPEN_MARKS",
    "attendance": "OPEN_ATTENDANCE",
    "reports": "OPEN_REPORTS",
}


def _make_step(
    index: int,
    action_name: str,
    parameters: dict | None = None,
    depends_on: list[str] | None = None,
    description_override: str | None = None,
) -> dict:
    """Build one workflow step dictionary using registered action metadata."""
    action_def = get_action_definition(action_name)
    step_id = f"STEP-{index:03d}"
    clean_params = {k: v for k, v in (parameters or {}).items() if v is not None}

    if action_def is None:
        return {
            "step_id": step_id,
            "action": action_name,
            "description": description_override or f"Unregistered action {action_name}",
            "parameters": clean_params,
            "depends_on": list(depends_on or []),
            "required_permissions": [],
            "expected_output": None,
            "risk_level": "UNKNOWN",
            "requires_approval": True,
        }

    return {
        "step_id": step_id,
        "action_id": action_def.action_id,
        "action": action_def.name,
        "description": description_override or action_def.description,
        "parameters": clean_params,
        "depends_on": list(depends_on or []),
        "required_permissions": list(action_def.required_permissions),
        "expected_output": action_def.expected_output,
        "risk_level": action_def.risk_level,
        "requires_approval": action_def.requires_approval,
    }


def _extract_student_filters(entities: dict, conditions: list[dict]) -> dict:
    filters: dict = {}
    for key in ("branch", "semester", "section"):
        if key in entities:
            filters[key] = entities[key]
    for cond in conditions:
        if cond.get("field") == "section" and cond.get("negated"):
            filters["negated_section"] = cond.get("value")
    return filters


def _extract_student_identity(entities: dict) -> dict:
    identity: dict = {}
    for key in ("usn", "student_name"):
        if key in entities:
            identity[key] = entities[key]
    return identity


def _extract_attendance_params(entities: dict, params: dict) -> dict:
    att_params: dict = {}
    for key in (
        "attendance_threshold",
        "attendance_min",
        "attendance_max",
        "comparison_operator",
    ):
        if key in params:
            att_params[key] = params[key]
    for key in ("subject_code", "subject_name"):
        if key in entities:
            att_params[key] = entities[key]
    return att_params


def _extract_marks_params(entities: dict, params: dict) -> dict:
    mk_params: dict = {}
    for key in ("marks_threshold", "marks_min", "marks_max", "comparison_operator"):
        if key in params:
            mk_params[key] = params[key]
    for key in ("subject_code", "subject_name"):
        if key in entities:
            mk_params[key] = entities[key]
    return mk_params


def build_workflow_steps(intent_result: dict) -> list[dict]:
    """
    Build a DAG of workflow steps from a validated `parse_intent()` output.
    """
    intent = intent_result.get("intent", "UNKNOWN")
    entities = intent_result.get("entities") or {}
    params = intent_result.get("parameters") or {}
    conditions = intent_result.get("conditions") or []
    logical_operator = intent_result.get("logical_operator")

    student_filters = _extract_student_filters(entities, conditions)
    student_identity = _extract_student_identity(entities)
    att_params = _extract_attendance_params(entities, params)
    mk_params = _extract_marks_params(entities, params)
    report_format = (params.get("report_format") or "pdf").lower()
    export_action = "EXPORT_CSV" if report_format == "csv" else "EXPORT_PDF"
    limit_param = {"limit": params["limit"]} if "limit" in params else {}

    steps: list[dict] = []
    idx = 1

    def add(action_name: str, step_params: dict | None = None, deps: list[str] | None = None, desc: str | None = None) -> str:
        nonlocal idx
        step = _make_step(idx, action_name, step_params, deps, desc)
        steps.append(step)
        idx += 1
        return step["step_id"]

    # 1. Student Directory & Profile Intents
    if intent == "SEARCH_STUDENTS":
        if student_identity:
            s1 = add("SEARCH_STUDENT", student_identity)
            add("PREPARE_RESULTS", limit_param, [s1])
        else:
            s1 = add("FETCH_STUDENTS", student_filters)
            if student_filters:
                s2 = add("FILTER_STUDENTS", student_filters, [s1])
                add("PREPARE_RESULTS", limit_param, [s2])
            else:
                add("PREPARE_RESULTS", limit_param, [s1])

    elif intent == "FILTER_STUDENTS":
        s1 = add("FETCH_STUDENTS", student_filters)
        s2 = add("FILTER_STUDENTS", student_filters, [s1])
        add("PREPARE_RESULTS", limit_param, [s2])

    elif intent == "VIEW_STUDENT":
        s1 = add("SEARCH_STUDENT", student_identity)
        s2 = add("GET_STUDENT_PROFILE", student_identity, [s1])
        add("PREPARE_RESULTS", {}, [s2])

    # 2. Subject Intents
    elif intent == "SEARCH_SUBJECTS":
        sub_filters = {k: entities[k] for k in ("semester", "branch", "subject_code", "subject_name") if k in entities}
        s1 = add("FETCH_SUBJECTS", {k: entities[k] for k in ("semester", "branch") if k in entities})
        s2 = add("SEARCH_SUBJECTS", sub_filters, [s1])
        add("PREPARE_RESULTS", limit_param, [s2])

    elif intent == "VIEW_SUBJECT":
        sub_identity = {k: entities[k] for k in ("subject_code", "subject_name") if k in entities}
        s1 = add("FETCH_SUBJECTS", {k: entities[k] for k in ("semester", "branch") if k in entities})
        s2 = add("GET_SUBJECT_DETAILS", sub_identity, [s1])
        add("PREPARE_RESULTS", {}, [s2])

    # 3. Marks & Failed Students Intents
    elif intent == "VIEW_STUDENT_MARKS":
        s1 = add("SEARCH_STUDENT", student_identity)
        s2 = add("FETCH_MARKS", student_identity, [s1])
        s3 = add("CALCULATE_PERFORMANCE", {}, [s2])
        add("PREPARE_RESULTS", {}, [s3])

    elif intent == "FILTER_MARKS":
        has_both_att_and_marks = bool(att_params.get("attendance_threshold") or att_params.get("attendance_min"))
        prev_student_step: str | None = None
        if student_filters:
            s_fetch = add("FETCH_STUDENTS", student_filters)
            prev_student_step = add("FILTER_STUDENTS", student_filters, [s_fetch])

        if has_both_att_and_marks:
            # Parallel DAG branches: Marks + Attendance joined by FILTER_RESULTS
            base_dep = [prev_student_step] if prev_student_step else []
            m_fetch = add("FETCH_MARKS", {k: entities[k] for k in ("subject_code", "semester") if k in entities}, base_dep)
            m_filt = add("FILTER_MARKS", mk_params, [m_fetch])
            a_fetch = add("FETCH_ATTENDANCE", {k: entities[k] for k in ("subject_code", "semester") if k in entities}, base_dep)
            a_filt = add("FILTER_ATTENDANCE", att_params, [a_fetch])
            comb = add(
                "FILTER_RESULTS",
                {"logical_operator": logical_operator or "AND", "conditions": conditions},
                [m_filt, a_filt],
            )
            add("PREPARE_RESULTS", limit_param, [comb])
        else:
            deps = [prev_student_step] if prev_student_step else []
            s_mk = add("FETCH_MARKS", {k: entities[k] for k in ("subject_code", "semester") if k in entities}, deps)
            s_perf = add("CALCULATE_PERFORMANCE", {}, [s_mk])
            s_filt = add("FILTER_MARKS", mk_params, [s_perf])
            add("PREPARE_RESULTS", limit_param, [s_filt])

    elif intent == "FIND_FAILED_STUDENTS":
        deps: list[str] = []
        if student_filters:
            s_stu = add("FETCH_STUDENTS", student_filters)
            s_stu_f = add("FILTER_STUDENTS", student_filters, [s_stu])
            deps = [s_stu_f]

        s_mk = add("FETCH_MARKS", {k: entities[k] for k in ("subject_code", "semester") if k in entities}, deps)
        s_perf = add("CALCULATE_PERFORMANCE", {}, [s_mk])
        fail_params = {
            k: params[k]
            for k in ("failed_subject_count", "comparison_operator")
            if k in params
        }
        for k in ("subject_code", "subject_name"):
            if k in entities:
                fail_params[k] = entities[k]
        s_fail = add("FIND_FAILED_STUDENTS", fail_params, [s_perf])
        s_res = add(
            "FILTER_RESULTS",
            {"logical_operator": logical_operator or "AND", "conditions": conditions},
            [s_fail],
        )
        add("PREPARE_RESULTS", limit_param, [s_res])

    # 4. Attendance Intents
    elif intent == "VIEW_STUDENT_ATTENDANCE":
        s1 = add("SEARCH_STUDENT", student_identity)
        s2 = add("FETCH_ATTENDANCE", student_identity, [s1])
        s3 = add("CALCULATE_ATTENDANCE", {}, [s2])
        add("PREPARE_RESULTS", {}, [s3])

    elif intent == "FILTER_ATTENDANCE":
        has_both_marks_and_att = bool(mk_params.get("marks_threshold") or mk_params.get("marks_min"))
        if student_filters:
            s_stu = add("FETCH_STUDENTS", student_filters)
            s_stu_f = add("FILTER_STUDENTS", student_filters, [s_stu])
            if has_both_marks_and_att:
                a_fetch = add("FETCH_ATTENDANCE", {k: entities[k] for k in ("subject_code", "semester") if k in entities}, [s_stu_f])
                a_filt = add("FILTER_ATTENDANCE", att_params, [a_fetch])
                m_fetch = add("FETCH_MARKS", {k: entities[k] for k in ("subject_code", "semester") if k in entities}, [s_stu_f])
                m_filt = add("FILTER_MARKS", mk_params, [m_fetch])
                comb = add(
                    "FILTER_RESULTS",
                    {"logical_operator": logical_operator or "AND", "conditions": conditions},
                    [a_filt, m_filt],
                )
                add("PREPARE_RESULTS", limit_param, [comb])
            else:
                s_att = add("FETCH_ATTENDANCE", {k: entities[k] for k in ("subject_code", "semester") if k in entities}, [s_stu_f])
                s_filt = add("FILTER_ATTENDANCE", att_params, [s_att])
                add("PREPARE_RESULTS", limit_param, [s_filt])
        elif has_both_marks_and_att:
            a_fetch = add("FETCH_ATTENDANCE", {})
            a_filt = add("FILTER_ATTENDANCE", att_params, [a_fetch])
            m_fetch = add("FETCH_MARKS", {})
            m_filt = add("FILTER_MARKS", mk_params, [m_fetch])
            comb = add(
                "FILTER_RESULTS",
                {"logical_operator": logical_operator or "AND", "conditions": conditions},
                [a_filt, m_filt],
            )
            add("PREPARE_RESULTS", limit_param, [comb])
        else:
            s_att = add("FETCH_ATTENDANCE", {k: entities[k] for k in ("subject_code", "subject_name") if k in entities})
            s_filt = add("FILTER_ATTENDANCE", att_params, [s_att])
            s_calc = add("CALCULATE_ATTENDANCE", {}, [s_filt])
            add("PREPARE_RESULTS", limit_param, [s_calc])

    elif intent == "FIND_LOW_ATTENDANCE":
        deps = []
        if student_filters:
            s_stu = add("FETCH_STUDENTS", student_filters)
            s_stu_f = add("FILTER_STUDENTS", student_filters, [s_stu])
            deps = [s_stu_f]
        s_att = add("FETCH_ATTENDANCE", {}, deps)
        s_low = add("FIND_LOW_ATTENDANCE", {**att_params, **student_filters}, [s_att])
        s_calc = add("CALCULATE_ATTENDANCE", {}, [s_low])
        add("PREPARE_RESULTS", limit_param, [s_calc])

    # 5. Report Generation Intents
    elif intent == "GENERATE_STUDENT_REPORT":
        s_stu = add("SEARCH_STUDENT" if student_identity else "FETCH_STUDENTS", {**student_identity, **student_filters})
        prev = s_stu
        if student_filters and not student_identity:
            prev = add("FILTER_STUDENTS", student_filters, [s_stu])
        rep_params = {**student_filters, **({ "date_range": params["date_range"] } if "date_range" in params else {})}
        s_rep = add("PREPARE_STUDENT_REPORT", rep_params, [prev])
        add(export_action, {k: params[k] for k in ("date_range",) if k in params}, [s_rep])

    elif intent == "GENERATE_MARKS_REPORT":
        deps = []
        if student_filters:
            s_stu = add("FETCH_STUDENTS", student_filters)
            s_stu_f = add("FILTER_STUDENTS", student_filters, [s_stu])
            deps = [s_stu_f]
        s_mk = add("FETCH_MARKS", {k: entities[k] for k in ("subject_code", "semester") if k in entities}, deps)
        s_perf = add("CALCULATE_PERFORMANCE", {}, [s_mk])
        prev = s_perf
        if mk_params:
            prev = add("FILTER_MARKS", mk_params, [s_perf])
        elif "failed_subject_count" in params or entities.get("result_status") == "FAIL":
            prev = add("FIND_FAILED_STUDENTS", {k: params[k] for k in ("failed_subject_count", "comparison_operator") if k in params}, [s_perf])
        rep_params = {**student_filters, **({ "date_range": params["date_range"] } if "date_range" in params else {})}
        s_rep = add("PREPARE_MARKS_REPORT", rep_params, [prev])
        add(export_action, {k: params[k] for k in ("date_range",) if k in params}, [s_rep])

    elif intent == "GENERATE_ATTENDANCE_REPORT":
        s_stu = add("FETCH_STUDENTS", student_filters)
        prev = s_stu
        if student_filters:
            prev = add("FILTER_STUDENTS", student_filters, [s_stu])
        s_att = add("FETCH_ATTENDANCE", {k: entities[k] for k in ("subject_code", "semester") if k in entities}, [prev])
        att_prev = s_att
        if att_params:
            att_prev = add("FILTER_ATTENDANCE", att_params, [s_att])
        rep_params = {**att_params, **({ "date_range": params["date_range"] } if "date_range" in params else {})}
        s_rep = add("PREPARE_ATTENDANCE_REPORT", rep_params, [att_prev])
        add(export_action, {k: params[k] for k in ("date_range",) if k in params}, [s_rep])

    # 6. Analytics & Comparison Intents (STEP 11)
    elif intent == "VIEW_SEMESTER_PERFORMANCE":
        deps = []
        if student_filters:
            s_stu = add("FETCH_STUDENTS", student_filters)
            s_stu_f = add("FILTER_STUDENTS", student_filters, [s_stu])
            deps = [s_stu_f]
        s_mk = add("FETCH_MARKS", {k: entities[k] for k in ("semester",) if k in entities}, deps)
        s_att = add("FETCH_ATTENDANCE", {k: entities[k] for k in ("semester",) if k in entities}, deps)
        s_agg = add("AGGREGATE_SEMESTER_PERFORMANCE", student_filters, [s_mk, s_att])
        add("PREPARE_RESULTS", limit_param, [s_agg])

    elif intent == "COMPARE_ATTENDANCE_AND_MARKS":
        deps = []
        if student_filters:
            s_stu = add("FETCH_STUDENTS", student_filters)
            s_stu_f = add("FILTER_STUDENTS", student_filters, [s_stu])
            deps = [s_stu_f]
        s_mk = add("FETCH_MARKS", {k: entities[k] for k in ("semester",) if k in entities}, deps)
        s_perf = add("CALCULATE_PERFORMANCE", {}, [s_mk])
        s_att = add("FETCH_ATTENDANCE", {k: entities[k] for k in ("semester",) if k in entities}, deps)
        s_ca = add("CALCULATE_ATTENDANCE", {}, [s_att])
        s_cmp = add("COMPARE_ATTENDANCE_MARKS", student_filters, [s_perf, s_ca])
        add("PREPARE_RESULTS", limit_param, [s_cmp])

    # 7. Navigation Intents
    elif intent == "SHOW_DASHBOARD":
        add("OPEN_DASHBOARD", {})

    elif intent == "NAVIGATE_TO_PAGE":
        target = (entities.get("target_page") or "dashboard").lower()
        nav_action = NAVIGATION_ACTION_MAP.get(target, "OPEN_DASHBOARD")
        add(nav_action, {"target_page": target})

    return steps
