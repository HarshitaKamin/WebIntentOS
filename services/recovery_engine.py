"""
services/recovery_engine.py — Safe Error Analysis & Self-Correcting Workflow Recovery (STEP 11).

Analyzes workflow planning and execution errors without exposing stack traces or
database internals, identifies the failed step, classifies error causes
(permission failure, missing DB record, invalid parameters, runtime failure),
and generates safe alternative recovery strategies.
"""

import re


INTERNAL_NOISE_PATTERNS = (
    re.compile(r"traceback\s*\(most recent call last\):?", flags=re.IGNORECASE),
    re.compile(r'File\s+"[^"]+",\s+line\s+\d+.*'),
    re.compile(r"\(sqlite3\.[^)]+\)"),
    re.compile(r"\[SQL:.*?\]", flags=re.IGNORECASE | re.DOTALL),
)


def sanitize_error_message(raw_error: str | None) -> str:
    """Return a clean, user-safe message with no internal paths or stack traces."""
    text = (raw_error or "An unexpected workflow execution issue occurred.").strip()
    for pat in INTERNAL_NOISE_PATTERNS:
        text = pat.sub("", text).strip()
    if len(text) > 260:
        text = text[:257].rstrip() + "..."
    return text or "Workflow could not complete this operation safely."


def analyze_execution_failure(
    execution_steps: list[dict],
    raw_error: str | None,
    execution_status: str,
    missing_permissions: list[str] | None = None,
    intent_name: str | None = None,
) -> dict:
    """
    Inspect failed steps and error metadata to produce safe diagnostics,
    classification, recovery suggestions, and retry eligibility.
    """
    safe_msg = sanitize_error_message(raw_error)
    low = safe_msg.lower()

    failed_step = None
    skipped_steps: list[str] = []
    for st in execution_steps or []:
        st_status = st.get("status")
        if st_status in {"FAILED", "BLOCKED"} and failed_step is None:
            failed_step = {
                "step_id": st.get("step_id"),
                "action": st.get("action"),
                "status": st_status,
                "error_message": sanitize_error_message(st.get("error_message") or safe_msg),
            }
        elif st_status == "SKIPPED":
            skipped_steps.append(st.get("step_id"))

    missing_perms = list(missing_permissions or [])
    if execution_status == "BLOCKED" and (missing_perms or "permission" in low):
        category = "PERMISSION_DENIED"
        friendly = (
            f"Permission validation blocked this workflow. Missing permission(s): {', '.join(missing_perms)}."
            if missing_perms
            else safe_msg
        )
        retryable = False
        strategies = [
            {
                "strategy_id": "SWITCH_SUPER_ADMIN",
                "label": "Authorize with Super Admin Role",
                "description": "This action requires elevated permissions held by SUPER_ADMIN accounts.",
                "action_type": "info",
            },
            {
                "strategy_id": "READ_ONLY_ALTERNATIVE",
                "label": "Run Read-Only Lookup Instead",
                "description": "Inspect student or academic records using safe read-only queries.",
                "action_type": "replace_prompt",
                "suggested_prompt": "Show 5th semester CSE students.",
            },
        ]
    elif "approval" in low:
        category = "APPROVAL_REQUIRED"
        friendly = "Execution requires explicit administrator approval before running."
        retryable = False
        strategies = [
            {
                "strategy_id": "APPROVE_FIRST",
                "label": "Approve Workflow First",
                "description": "Click Approve Workflow to bind authorization before clicking Execute.",
                "action_type": "info",
            }
        ]
    elif any(k in low for k in ("no matching student", "no matching subject", "not found")):
        category = "MISSING_RECORD"
        friendly = (
            "No matching database record was found for the requested student or subject identifier."
        )
        retryable = False
        alt_prompt = (
            "List all subjects."
            if "subject" in low
            else "Show all 5th semester CSE students."
        )
        strategies = [
            {
                "strategy_id": "BROADEN_DIRECTORY",
                "label": "Browse Directory Instead",
                "description": "List available records to confirm exact USN, name, or subject code.",
                "action_type": "replace_prompt",
                "suggested_prompt": alt_prompt,
            },
            {
                "strategy_id": "VERIFY_IDENTIFIER",
                "label": "Check Input Spelling / USN",
                "description": "Verify the student USN (e.g., 1IF23CS001) or subject code (e.g., BCS502) and re-plan.",
                "action_type": "info",
            },
        ]
    elif "verification failed" in low or "expected" in low:
        category = "VERIFICATION_FAILURE"
        friendly = f"Result verification detected an inconsistent step output ({safe_msg})."
        retryable = True
        strategies = [
            {
                "strategy_id": "RETRY_FAILED_STEP",
                "label": f"Retry Failed Step ({failed_step['step_id']})" if failed_step else "Retry Workflow",
                "description": "Re-run the workflow starting from the failed step while preserving prior completed steps.",
                "action_type": "retry_execution",
            },
            {
                "strategy_id": "REPLAN_WORKFLOW",
                "label": "Reset & Re-plan Query",
                "description": "Re-submit the instruction with explicit filters.",
                "action_type": "info",
            },
        ]
    elif execution_status == "CANCELLED":
        category = "CANCELLED"
        friendly = "Workflow execution was cancelled before completion."
        retryable = False
        strategies = [
            {
                "strategy_id": "NEW_PLAN",
                "label": "Plan New Workflow",
                "description": "Submit your instruction again when ready to run.",
                "action_type": "info",
            }
        ]
    else:
        category = "EXECUTION_FAILURE"
        step_label = (
            f"{failed_step['step_id']} ({failed_step['action']})"
            if failed_step
            else "workflow step"
        )
        friendly = f"Execution failed safely at {step_label}: {safe_msg}"
        retryable = execution_status in {"FAILED", "PARTIALLY_COMPLETED"}
        strategies = []
        if retryable:
            strategies.append(
                {
                    "strategy_id": "RETRY_FAILED_STEP",
                    "label": f"Retry from {failed_step['step_id']}" if failed_step else "Retry Failed Steps",
                    "description": "Resume execution from the failed step without duplicating completed steps.",
                    "action_type": "retry_execution",
                }
            )
        if intent_name:
            strategies.append(
                {
                    "strategy_id": "SIMPLIFY_SCOPE",
                    "label": "Run Simpler Scope",
                    "description": "Try filtering by a single semester or checking attendance/marks separately.",
                    "action_type": "replace_prompt",
                    "suggested_prompt": "Find 5th semester CSE students whose attendance is below 75%.",
                }
            )

    return {
        "error_category": category,
        "friendly_message": friendly,
        "failed_step": failed_step,
        "skipped_steps": skipped_steps,
        "retryable": retryable,
        "recovery_strategies": strategies,
    }
