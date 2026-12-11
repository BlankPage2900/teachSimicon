"""Backward-compatible import shim for the earlier misspelled module name."""

from engineering_executor import (
    available_external_tools,
    execute_task,
    get_operation_history,
    record_operation,
)

__all__ = ["available_external_tools", "execute_task", "get_operation_history", "record_operation"]
