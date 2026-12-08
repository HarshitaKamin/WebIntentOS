"""
services/dependency_resolver.py — Directed Acyclic Graph (DAG) dependency resolver.

Validates step IDs, detects missing or circular dependencies, computes a valid
topological execution order, and identifies independent parallel wavefronts.
"""

from collections import deque


class DependencyError(ValueError):
    """Raised when workflow step dependencies are missing or circular."""


def resolve_dependencies(steps: list[dict]) -> dict:
    """
    Validate and topologically sort workflow steps.

    Returns:
        {
            "valid": bool,
            "execution_order": list[str],
            "parallel_groups": list[list[str]],
            "errors": list[str],
        }
    """
    errors: list[str] = []
    if not steps:
        return {
            "valid": False,
            "execution_order": [],
            "parallel_groups": [],
            "errors": ["Workflow contains no steps."],
        }

    step_ids: list[str] = []
    step_map: dict[str, dict] = {}

    for step in steps:
        sid = step.get("step_id")
        if not sid or not isinstance(sid, str):
            errors.append("Every workflow step must define a valid string step_id.")
            continue
        if sid in step_map:
            errors.append(f"Duplicate step_id '{sid}' detected in workflow.")
            continue
        step_ids.append(sid)
        step_map[sid] = step

    if errors:
        return {
            "valid": False,
            "execution_order": [],
            "parallel_groups": [],
            "errors": errors,
        }

    # Build adjacency list (dep -> dependents) and in-degree counts
    adjacency: dict[str, list[str]] = {sid: [] for sid in step_ids}
    in_degree: dict[str, int] = {sid: 0 for sid in step_ids}

    for sid in step_ids:
        deps = step_map[sid].get("depends_on") or []
        if not isinstance(deps, list):
            errors.append(f"Step '{sid}' depends_on must be a list.")
            continue

        seen_deps: set[str] = set()
        for dep_id in deps:
            if dep_id == sid:
                errors.append(f"Circular self-dependency detected on '{sid}'.")
                continue
            if dep_id not in step_map:
                errors.append(
                    f"Missing dependency '{dep_id}' referenced by '{sid}'."
                )
                continue
            if dep_id in seen_deps:
                continue
            seen_deps.add(dep_id)
            adjacency[dep_id].append(sid)
            in_degree[sid] += 1

    if errors:
        return {
            "valid": False,
            "execution_order": [],
            "parallel_groups": [],
            "errors": errors,
        }

    # Kahn's topological sort grouped by parallelizable wavefront levels
    queue = deque([sid for sid in step_ids if in_degree[sid] == 0])
    execution_order: list[str] = []
    parallel_groups: list[list[str]] = []

    while queue:
        wave = list(queue)
        queue.clear()
        parallel_groups.append(wave)

        for current_id in wave:
            execution_order.append(current_id)
            for dependent_id in adjacency[current_id]:
                in_degree[dependent_id] -= 1
                if in_degree[dependent_id] == 0:
                    queue.append(dependent_id)

    if len(execution_order) != len(step_ids):
        cyclic = [sid for sid in step_ids if sid not in execution_order]
        errors.append(
            f"Circular dependency detected involving steps: {', '.join(cyclic)}."
        )
        return {
            "valid": False,
            "execution_order": [],
            "parallel_groups": [],
            "errors": errors,
        }

    return {
        "valid": True,
        "execution_order": execution_order,
        "parallel_groups": parallel_groups,
        "errors": [],
    }
