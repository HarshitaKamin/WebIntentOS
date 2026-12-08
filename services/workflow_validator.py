"""
services/workflow_validator.py — Workflow completeness, permission, and risk validator.
"""

from services.dependency_resolver import resolve_dependencies
from services.intent_registry import get_intent_definition
from services.workflow_registry import RISK_LEVEL_ORDER, get_action_definition


def validate_workflow(intent_result: dict, steps: list[dict]) -> dict:
    """
    Validate generated workflow steps against the intent, action registry,
    required inputs, DAG dependencies, permission metadata, and risk levels.
    """
    errors: list[str] = []
    intent_name = intent_result.get("intent", "UNKNOWN")

    if intent_name == "UNKNOWN" or get_intent_definition(intent_name) is None:
        errors.append(f"Intent '{intent_name}' is not supported for workflow planning.")

    if not steps:
        errors.append("Workflow must contain at least one action step.")
        return {
            "valid": False,
            "errors": errors,
            "execution_order": [],
            "parallel_groups": [],
            "required_permissions": [],
            "risk_level": "LOW",
            "requires_approval": True,
        }

    all_permissions: set[str] = set()
    highest_risk = "LOW"
    requires_approval = False

    for step in steps:
        sid = step.get("step_id", "UNKNOWN_STEP")
        action_name = step.get("action")
        action_def = get_action_definition(action_name or "")

        if action_def is None:
            errors.append(
                f"Step '{sid}' references unregistered action '{action_name}'."
            )
            continue

        step_params = step.get("parameters")
        if not isinstance(step_params, dict):
            errors.append(f"Step '{sid}' parameters must be a dictionary.")
            step_params = {}

        # Validate required parameters for this action
        for req_param in action_def.required_parameters:
            if req_param not in step_params or step_params[req_param] is None:
                errors.append(
                    f"Step '{sid}' ({action_name}) is missing required parameter '{req_param}'."
                )

        # Validate expected output
        if not step.get("expected_output"):
            errors.append(f"Step '{sid}' ({action_name}) must define an expected_output.")

        # Aggregate permissions and risk
        for perm in action_def.required_permissions:
            all_permissions.add(perm)

        if RISK_LEVEL_ORDER.get(action_def.risk_level, 1) > RISK_LEVEL_ORDER.get(highest_risk, 1):
            highest_risk = action_def.risk_level

        if action_def.requires_approval:
            requires_approval = True

    # Validate DAG dependencies
    dep_result = resolve_dependencies(steps)
    if not dep_result["valid"]:
        errors.extend(dep_result["errors"])

    # Any valid workflow enters READY_FOR_APPROVAL so human/executor approval gating stays consistent
    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "execution_order": dep_result["execution_order"],
        "parallel_groups": dep_result["parallel_groups"],
        "required_permissions": sorted(all_permissions),
        "risk_level": highest_risk,
        "requires_approval": True if requires_approval or len(errors) == 0 else False,
    }
