"""In-memory StoragePort implementation."""
from __future__ import annotations

import copy
import threading
from typing import Optional

from gfso.core.types import (
    TaskId, Task, CheckResult, Recommendation, DepEdge,
    StoragePort, TERMINAL_STATES,
)
from gfso.config import PIPELINE_PAGE, USAGE_PAGE, Waited


class MemoryStorage(StoragePort):
    """Every node read is the reader's own, as `SqliteStorage` hands them: answered with the node kept, a writer setting fields
    on it moved the version a validation had read under it. And under one lock, as there: a writer's read and its write are one
    step (`one_write`), or a field set while the engine moves the node is put back by the older copy it moved."""

    def __init__(self):
        self._lock = self._one_write = Waited(threading.RLock())
        self._tasks: dict[TaskId, Task] = {}
        self._children: dict[TaskId, list[TaskId]] = {}
        self._parent: dict[TaskId, TaskId] = {}
        self._check_results: dict[TaskId, list[CheckResult]] = {}
        self._recommendations: dict[TaskId, Recommendation] = {}
        self._dep_edges: list[DepEdge] = []
        self._critiques: dict[TaskId, str] = {}
        self._settings: dict[str, str] = {}
        self._exec_verdicts: dict[TaskId, str] = {}
        self._usage: list[dict] = []
        self._deliver_results: dict[TaskId, str] = {}
        self._pipeline: list[dict] = []
        self._audit_rows: list[dict] = []

    def saved_together(self):
        """`StoragePort.saved_together`: its lock held throughout, so what is read inside is of one moment."""
        return self._lock

    def swap_settings(self, change) -> None:
        with self._lock:
            super().swap_settings(change)

    def get_task(self, task_id: TaskId) -> Optional[Task]:
        with self._lock:
            return copy.copy(t) if (t := self._tasks.get(task_id)) is not None else None

    def save_task(self, task: Task) -> None:
        with self._lock:
            self._tasks[task.id] = copy.copy(task)
            if task.parent_id is not None:
                self._parent[task.id] = task.parent_id
                self._children.setdefault(task.parent_id, [])
                if task.id not in self._children[task.parent_id]:
                    self._children[task.parent_id].append(task.id)

    def get_all_tasks(self) -> list[Task]:
        with self._lock:
            return [copy.copy(t) for t in self._tasks.values()]

    def task_view(self) -> dict:
        with self._lock:
            return {str(i): t for i, t in self._tasks.items()}

    def get_children(self, task_id: TaskId) -> list[Task]:
        with self._lock:
            return [copy.copy(self._tasks[cid]) for cid in self._children.get(task_id, []) if cid in self._tasks]

    def get_parent(self, task_id: TaskId) -> Optional[Task]:
        with self._lock:
            return self.get_task(up) if (up := self._parent.get(task_id)) is not None else None

    def get_active_tasks(self) -> list[Task]:
        with self._lock:
            return [copy.copy(t) for t in self._tasks.values() if t.state not in TERMINAL_STATES]

    def get_check_results(self, task_id: TaskId) -> list[CheckResult]:
        return self._check_results.get(task_id, [])

    def store_check_results(self, task_id: TaskId, results: list[CheckResult]) -> None:
        self._check_results[task_id] = results

    def get_recommendation(self, task_id: TaskId) -> Optional[Recommendation]:
        return self._recommendations.get(task_id)

    def store_recommendation(self, task_id: TaskId, rec: Recommendation) -> None:
        self._recommendations[task_id] = rec

    def store_critique(self, task_id: TaskId, critique_json: str) -> None:
        self._critiques[task_id] = critique_json

    def get_critique(self, task_id: TaskId) -> Optional[str]:
        return self._critiques.get(task_id)

    def critiques_under(self, prefix: str) -> dict:
        return {str(k): v for k, v in self._critiques.items() if str(k).startswith(prefix)}

    def store_setting(self, key: str, value: str) -> None:
        self._settings[key] = value

    def get_setting(self, key: str) -> Optional[str]:
        return self._settings.get(key)

    def store_exec_verdict(self, task_id: TaskId, verdict_json: str) -> None:
        self._exec_verdicts[task_id] = verdict_json

    def get_exec_verdict(self, task_id: TaskId):
        return self._exec_verdicts.get(task_id)

    def store_deliver_result(self, task_id: TaskId, result: str) -> None:
        self._deliver_results[task_id] = result

    def get_deliver_result(self, task_id: TaskId):
        return self._deliver_results.get(task_id)

    def log_pipeline(self, ts: str, source: str, message: str) -> None:
        self._pipeline.append({"ts": ts, "source": source, "message": message})
        del self._pipeline[:-10000]  # same pragmatic cap as sqlite

    def get_pipeline(self, limit: int = PIPELINE_PAGE, about: str = "") -> list[dict]:
        return [r for r in self._pipeline if r["message"].startswith(about)][-limit:]

    def log_usage(self, row: dict) -> None:
        self._usage.append(dict(row))
        del self._usage[:-20000]

    def get_usage(self, limit: int = USAGE_PAGE) -> list[dict]:
        return list(self._usage[-limit:])

    def add_dep_edge(self, edge: DepEdge) -> None:
        self._dep_edges.append(edge)

    def remove_dep_edge(self, edge: DepEdge) -> None:
        if edge in self._dep_edges:
            self._dep_edges.remove(edge)

    def get_dep_edges(self) -> list[DepEdge]:
        return list(self._dep_edges)

    # --- the MANDATORY append-only signal log (Thm 11/Inv-7: state = fold(log)) ---
    # In-memory is this adapter's declared MEDIUM, not a contract degradation: the log is complete
    # and replayable for the process lifetime, exactly as ephemeral as every other record it holds.

    def append_audit(self, row: dict) -> None:
        self._audit_rows.append(dict(row))

    def load_audit(self) -> list[dict]:
        return [dict(r) for r in self._audit_rows]
