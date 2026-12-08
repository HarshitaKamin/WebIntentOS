"""
services/execution_context.py — Isolated runtime context for one workflow execution.

Passes validated intermediate outputs between dependent workflow steps without
sharing mutable state across executions or users.
"""

from typing import Any

MAX_EXECUTION_ROWS = 500


class ExecutionContext:
    """Per-execution isolated state container."""

    def __init__(self, execution_id: str, user_id: int, workflow_json: dict) -> None:
        self.execution_id = execution_id
        self.user_id = user_id
        self.workflow_json = dict(workflow_json or {})
        self._outputs_by_key: dict[str, Any] = {}
        self._outputs_by_step: dict[str, tuple[str, Any]] = {}
        self.max_rows = MAX_EXECUTION_ROWS

    def set_step_output(self, step_id: str, output_key: str, value: Any) -> None:
        """Store step output by both step ID and logical output key."""
        if isinstance(value, list) and len(value) > self.max_rows:
            value = value[: self.max_rows]
        self._outputs_by_key[output_key] = value
        self._outputs_by_step[step_id] = (output_key, value)

    def get_output(self, output_key: str, default: Any = None) -> Any:
        """Retrieve an intermediate output by logical key."""
        return self._outputs_by_key.get(output_key, default)

    def get_step_output(self, step_id: str) -> tuple[str, Any] | None:
        """Retrieve `(output_key, value)` produced by a specific upstream step."""
        return self._outputs_by_step.get(step_id)

    def get_dependency_outputs(self, depends_on: list[str]) -> dict[str, Any]:
        """Collect outputs strictly from declared upstream dependency step IDs."""
        collected: dict[str, Any] = {}
        for dep_id in depends_on or []:
            item = self._outputs_by_step.get(dep_id)
            if item is not None:
                key, val = item
                collected[key] = val
        return collected
