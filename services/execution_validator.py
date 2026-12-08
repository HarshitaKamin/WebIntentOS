"""
services/execution_validator.py — Pre-execution permission, approval, and DAG validation.

Never trusts frontend permission claims; resolves user permissions strictly
from the authenticated User's backend role.
"""

from models import User, Workflow
from services.dependency_resolver import resolve_dependencies
from services.workflow_registry import get_action_definition

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "SUPER_ADMIN": {
        "students.read",
        "students.create",
        "students.update",
        "students.delete",
        "subjects.read",
        "subjects.update",
        "marks.read",
        "marks.update",
        "attendance.read",
        "attendance.update",
        "reports.generate",
        "results.read",
        "navigation.read",
    },
    "ADMIN": {
        "students.read",
        "students.create",
        "students.update",
        "subjects.read",
        "subjects.update",
        "marks.read",
        "marks.update",
        "attendance.read",
        "attendance.update",
        "reports.generate",
        "results.read",
        "navigation.read",
    },
}


def get_user_permissions(user: User | None) -> set[str]:
    """Return the backend-enforced permission set for `user`."""
    if user is None or not user.is_active:
        return set()
    return set(ROLE_PERMISSIONS.get(user.role, set()))


def check_step_permissions(action_name: str, user: User | None) -> tuple[bool, list[str]]:
    """Verify whether `user` holds every permission required by `action_name`."""
    action_def = get_action_definition(action_name)
    if action_def is None:
        return False, [f"unregistered:{action_name}"]
    user_perms = get_user_permissions(user)
    missing = [p for p in action_def.required_permissions if p not in user_perms]
    return len(missing) == 0, missing


def validate_before_execution(workflow_record: Workflow, user: User) -> dict:
    """
    Validate ownership, approval binding, structure, DAG order, and permissions.

    Returns:
        {
            "allowed": bool,
            "blocked": bool,
            "http_status": int,
            "error": str | None,
            "missing_permissions": list[str],
            "permission_decisions": list[dict],
        }
    """
    if workflow_record.user_id != user.id:
        return {
            "allowed": False,
            "blocked": True,
            "http_status": 403,
            "error": "Access denied: workflow belongs to a different user.",
            "missing_permissions": [],
            "permission_decisions": [],
        }

    wf_json = workflow_record.workflow_json or {}
    steps = wf_json.get("steps") or []

    if workflow_record.status in {"INVALID", "NEEDS_CLARIFICATION"} or not steps:
        return {
            "allowed": False,
            "blocked": True,
            "http_status": 400,
            "error": "Workflow is invalid or incomplete and cannot be executed.",
            "missing_permissions": [],
            "permission_decisions": [],
        }

    # Check user permissions across all planned steps first (or before approval/execution)
    all_missing: list[str] = []
    decisions: list[dict] = []
    for step in steps:
        action_name = step.get("action", "")
        ok, missing = check_step_permissions(action_name, user)
        decisions.append(
            {
                "step_id": step.get("step_id"),
                "action": action_name,
                "granted": ok,
                "missing_permissions": missing,
            }
        )
        if not ok:
            all_missing.extend(missing)

    if all_missing:
        unique_missing = sorted(set(all_missing))
        return {
            "allowed": False,
            "blocked": True,
            "http_status": 403,
            "error": f"Execution blocked: missing required permission(s): {', '.join(unique_missing)}.",
            "missing_permissions": unique_missing,
            "permission_decisions": decisions,
        }

    # Verify explicit user approval bound to this workflow & user
    requires_approval = bool(wf_json.get("requires_approval", True))
    if requires_approval and workflow_record.status not in {"APPROVED", "EXECUTED", "FAILED"}:
        return {
            "allowed": False,
            "blocked": True,
            "http_status": 403,
            "error": "Execution blocked: workflow must be explicitly approved before execution.",
            "missing_permissions": [],
            "permission_decisions": decisions,
        }

    if requires_approval and workflow_record.approved_by_user_id != user.id:
        return {
            "allowed": False,
            "blocked": True,
            "http_status": 403,
            "error": "Execution blocked: workflow approval is not bound to the current user.",
            "missing_permissions": [],
            "permission_decisions": decisions,
        }

    # Re-validate DAG order
    dep_check = resolve_dependencies(steps)
    if not dep_check["valid"]:
        return {
            "allowed": False,
            "blocked": True,
            "http_status": 400,
            "error": "; ".join(dep_check["errors"]),
            "missing_permissions": [],
            "permission_decisions": decisions,
        }

    return {
        "allowed": True,
        "blocked": False,
        "http_status": 200,
        "error": None,
        "missing_permissions": [],
        "permission_decisions": decisions,
    }
