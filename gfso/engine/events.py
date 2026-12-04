"""Event/callback system for engine observers."""
from __future__ import annotations

import json
import logging
from typing import Callable

from gfso.core.types import State, Signal, TaskId

log = logging.getLogger(__name__)

# Callback signatures
TransitionCallback = Callable[[TaskId, State, State, Signal], None]
ErrorCallback = Callable[[TaskId, Signal, Exception], None]
RejectCallback = Callable[[TaskId, Signal, State], None]
InfoCallback = Callable[[str, str], None]  # (source, message) — pipeline progress, not graph state


def emit_cb(engine, source: str, progress: Callable[[str], None] | None = None) -> Callable[[str], None]:
    """One observation callback for the LLM-run verbs (review_decomposition / validate_result / auto_decompose /
    run_executor): emit_info to the UI strip — never breaking the caller — plus the optional
    transport fan-out (MCP progress). Four verbs used to hand-roll this identically."""
    def _cb(msg: str) -> None:
        try:
            engine.emit_info(source, msg)
        # this callback IS the observation fan-out — the strip must never break the verb it narrates
        except Exception:
            pass
        if progress is not None:
            progress(msg)
    return _cb


def whole(text) -> str:
    """`text` as every store, file and answer can hold it: half of a surrogate pair as its escape."""
    return str(text).encode("utf-8", "backslashreplace").decode("utf-8")


def quoted(text, most: int = 400) -> str:
    """What a session wrote, or a text that holds it, as it stands inside a sentence of the system's: quoted, its length
    bounded."""
    return whole(json.dumps(str(text)[:most], ensure_ascii=False))


class EventBus:
    """Who to tell when the graph moves — subscriptions in, emissions out.

    A CALLBACK MAY NOT BREAK THE PROTOCOL. Every emission swallows what its subscribers raise and
    logs it: observation is presentation, and a UI socket that died must not roll back a transition
    the log has already recorded (Inv-7). That is why the `emit_*` methods look defensive and the
    `on_*` methods do not — the asymmetry is the rule, not an oversight.
    """

    def __init__(self):
        self._on_transition: list[TransitionCallback] = []
        self._on_error: list[ErrorCallback] = []
        self._on_reject: list[RejectCallback] = []
        self._on_info: list[InfoCallback] = []

    def on_transition(self, callback: TransitionCallback) -> None:
        """Subscribe to state changes: `cb(task_id, old, new, signal)`."""
        self._on_transition.append(callback)

    def on_error(self, callback: ErrorCallback) -> None:
        """Subscribe to errors raised while handling a signal: `cb(task_id, signal, exc)`."""
        self._on_error.append(callback)

    def off(self, *callbacks) -> None:
        """Unsubscribe each of `callbacks` from whatever it was subscribed to — a one-shot listener's end."""
        for hooks in (self._on_transition, self._on_error, self._on_reject, self._on_info):
            hooks[:] = [cb for cb in hooks if cb not in callbacks]

    def on_reject(self, callback: RejectCallback) -> None:
        """Subscribe to REFUSED signals — the FSM said no: `cb(task_id, signal, state)`."""
        self._on_reject.append(callback)

    def on_info(self, callback: InfoCallback) -> None:
        """Subscribe to the observation stream a long verb writes: `cb(source, message)`."""
        self._on_info.append(callback)

    def emit_transition(self, task_id: TaskId, old_state: State, new_state: State, signal: Signal) -> None:
        """Tell every subscriber the node moved. Their failures are logged, never raised."""
        for cb in self._on_transition:
            try:
                cb(task_id, old_state, new_state, signal)
            except Exception:
                log.exception(f"callback error in on_transition for {task_id}")

    def emit_error(self, task_id: TaskId, signal: Signal, error: Exception) -> None:
        """Tell every subscriber a signal raised. Their failures are logged, never raised."""
        for cb in self._on_error:
            try:
                cb(task_id, signal, error)
            except Exception:
                log.exception(f"callback error in on_error for {task_id}")

    def emit_reject(self, task_id: TaskId, signal: Signal, state: State) -> None:
        """Tell every subscriber a signal was refused. Their failures are logged, never raised."""
        for cb in self._on_reject:
            try:
                cb(task_id, signal, state)
            except Exception:
                log.exception(f"callback error in on_reject for {task_id}")

    def emit_info(self, source: str, message: str) -> None:
        """Pipeline progress (e.g. the decompose stages) — presentation events for live observers
        (the UI status strip), NOT graph mutations."""
        for cb in self._on_info:
            try:
                cb(source, message)
            except Exception:
                log.exception(f"callback error in on_info from {source}")


#: the fields of a node that are its plan — the contract, its holder, its split's mapping and register — and not its
#: progress (state, rounds, verdict flags), which the transition already tells
_PLAN_FIELDS = ("spec", "parent_id", "assignee", "deadline", "max_iterations", "register", "criterion_mappings",
                "risk_mappings")


def _plan_of(task) -> str | None:
    return None if task is None else repr(tuple(getattr(task, f, None) for f in _PLAN_FIELDS))


class PlanWatch:
    """The storage the engine writes through, telling open pages when the PLAN's record moved — the one place every
    change to it passes, whichever verb or loop step made it: a node's plan fields differ from what was last written,
    or a Dep edge was written or dropped. A state change alone says nothing here (its transition does), and a write
    that leaves the plan as it was says nothing either. The line is broadcast, not logged: it is a cue to re-read, said
    once the write is saved — one undone says nothing, and the same write sent again is told."""

    def __init__(self, storage, bus: EventBus):
        self._s, self._bus, self._seen = storage, bus, {}

    def __getattr__(self, name):
        return getattr(self._s, name)

    def save_task(self, task) -> None:
        key = str(task.id)
        if key not in self._seen:          # first write this process sees: what the store held is the baseline
            self._seen[key] = _plan_of(self._s.get_task(task.id))
        self._s.save_task(task)
        self._written(key, _plan_of(task))

    def update_task(self, task_id, **fields):
        """`StoragePort.update_task`, told like any write of the plan."""
        key = str(task_id)
        self._seen.setdefault(key, _plan_of(self._s.get_task(task_id)))
        task = self._s.update_task(task_id, **fields)
        self._written(key, _plan_of(task))
        return task

    def _written(self, key: str, now) -> None:
        def _told():
            if self._seen[key] != now:
                self._seen[key] = now
                self._bus.emit_info("graph", f"{key}: the plan changed")
        self._s.once_saved(_told)

    def add_dep_edge(self, edge) -> None:
        self._s.add_dep_edge(edge)
        self._s.once_saved(lambda: self._bus.emit_info("graph", f"{edge.to_id}: a dependency record changed"))

    def remove_dep_edge(self, edge) -> None:
        self._s.remove_dep_edge(edge)
        self._s.once_saved(lambda: self._bus.emit_info("graph", f"{edge.to_id}: a dependency record changed"))
