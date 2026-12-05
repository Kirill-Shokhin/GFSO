"""A store over another that it never writes: a draft admitted and reviewed over the project as it stands (§11.5: "a
split may be drafted and the battery run over the draft before issue"), the project untouched."""
from __future__ import annotations

import copy
from typing import Optional

from gfso.config import USAGE_PAGE
from gfso.core.types import StoragePort, TaskId

from .memory import MemoryStorage


class Overlay(MemoryStorage):
    """`base`'s nodes, edges and log copied in; its records and settings read through until written here."""

    def __init__(self, base: StoragePort):
        super().__init__()
        self._base = base
        for t in base.get_all_tasks():
            self.save_task(copy.copy(t))        # a write here sets fields on its own copy, never on base's node
        self._dep_edges = list(base.get_dep_edges())
        self._audit_rows = base.load_audit()

    def get_check_results(self, task_id: TaskId) -> list:
        return self._check_results[task_id] if task_id in self._check_results else self._base.get_check_results(task_id)

    def get_critique(self, task_id: TaskId) -> Optional[str]:
        return self._critiques[task_id] if task_id in self._critiques else self._base.get_critique(task_id)

    def written(self, task_id: TaskId) -> Optional[str]:
        """The record written HERE under `task_id`, or None."""
        return self._critiques.get(task_id)

    def critiques_under(self, prefix: str) -> dict:
        return {**self._base.critiques_under(prefix), **super().critiques_under(prefix)}

    def get_setting(self, key: str) -> Optional[str]:
        return self._settings[key] if key in self._settings else self._base.get_setting(key)

    def get_reading(self, key: str) -> Optional[str]:
        return self._settings[key] if key in self._settings else self._base.get_reading(key)

    def get_exec_verdict(self, task_id: TaskId):
        return self._exec_verdicts.get(task_id) or self._base.get_exec_verdict(task_id)

    def log_usage(self, row: dict) -> None:
        """What a model call over the draft cost is the project's spend (`Engine.record_llm_usage`): its ledger keeps it."""
        self._base.log_usage(row)

    def get_usage(self, limit: int = USAGE_PAGE) -> list[dict]:
        return self._base.get_usage(limit)

    def get_deliver_result(self, task_id: TaskId):
        return self._deliver_results.get(task_id) or self._base.get_deliver_result(task_id)
