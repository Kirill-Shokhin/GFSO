"""The subtrees an authoring writes now, held from the call that asked for it to the end of its writing, wherever that
runs: one authoring per node, for a node's split has one writer — another above or below it writes another split, and
each reads the other's landing off the log. Any party's move there lands as any move does, a wait on someone else's act
being no lift of his own (§12.16 (ii)); the system's own parties start nothing there (`inflight.being_rewritten`) — the
machine issuer answered the plan question on a root the authoring was converging on (gb-coreutils-tnq7tv040,
2026-10-30). Each landing of the authoring
reads the log for what moved meanwhile (`landing`) and keeps it rather than rewriting it from a plan written before it —
a scope session started on round 1's nodes while round 2 rebuilt them (GB_coreutils_tn5lhw152, 2026-10-19)."""
from __future__ import annotations

import contextlib
import contextvars
import json
import threading
from datetime import datetime, timedelta
from typing import Optional

from gfso.core.graph import Graph
from gfso.core.graph.model import admission_key, project_deadline_s, project_now, register_log_key
from gfso.core.types import TERMINAL_STATES, Signal, State, TaskId

from .admission import DRAFTING

#: the record an authoring is kept under while its landing waits on its draft's review, its node appended
KEPT = "kept:"

#: why a go its checks did not stop is kept unlanded: an act held there before it waits on its review (`Engine.waits_on_the_held`)
WAITS = "its checks passed, and an act held there before it waits on its review"

#: how a move logged meanwhile reached a node (`Authorings.landing`), weakest first
BELOW, MOVED, REISSUED = range(3)
#: the nodes whose subtree this context writes: it reads its own subtree unheld — the go's answer read its own step
_MINE = contextvars.ContextVar("gfso_authoring_mine", default=frozenset())


class Authorings:
    """{node: handle} of the authorings writing in one engine's graph; a handle names one written past its call."""

    def __init__(self, graph: Graph, audit=None, storage=None, act=contextlib.nullcontext):
        self._graph, self._audit, self._storage, self._act = graph, audit, storage, act
        #: {node: [what of the logs its authoring has read (`_marks`), {node: (move, reach)} it read there]}
        self._lock, self._held, self._read = threading.Lock(), {}, {}

    # === the authorings kept: written, their landing waiting on their draft's review answered (`build.land`) ===

    def keep(self, node, spec, request: str, build: dict, by: str, refused: str = "", act=None) -> None:
        """Keep `node`'s authoring with the project — a restart loses none. One whose node is not in the graph has no
        clock of its own, so its answer is bounded by the deadline the node would have been given, from its first
        keeping: past it nothing lands (`kept`), and that is said (`lapsed`). `refused`: why its go was — a check that can
        run on no work —, or that it waits on an act held there before it (`WAITS`), then its person's to land or write anew, never the sweep's (`Engine.lands_kept`). `act`: the
        held act its landing left (`Drafts.stamp`), what it `makes`."""
        was = self.kept_record(node)
        stands = was and was["request"] == request and not self._lapsed(node, was)
        until = project_now(self._graph) + timedelta(
            seconds=project_deadline_s(self._graph, build.get("assignee"), by))
        self._storage.store_critique(TaskId(f"{KEPT}{node}"), json.dumps(
            {"spec": spec, "request": request, "build": build,
             "by": was["by"] if stands and was["build"].get("go_on") == build.get("go_on") else by,      # …another go is its giver's
             "until": was["until"] if stands else until.isoformat(), **({"refused": refused} if refused else {}),
             **({"act": list(act)} if act else {})},
            default=str))

    def makes(self, node, act: tuple) -> bool:
        """Is `act` (`Drafts.stamp`) the one held act the authoring kept on `node` left — not one made on it since?"""
        return self.kept_record(node).get("act") == list(act)

    def landed(self, node) -> None:
        """`node`'s authoring is no longer kept: it landed, or its author withdrew it (`Engine.withdraw_a_draft`)."""
        if self.kept_record(node):
            self._storage.store_critique(TaskId(f"{KEPT}{node}"), "")

    def kept_record(self, node) -> dict:
        """The authoring kept on `node` as stored, lapsed or not — {} where none is."""
        return json.loads(self._storage.get_critique(TaskId(f"{KEPT}{node}")) or "{}")

    def _all_kept(self) -> dict:
        # …none in a draft engine: it reads the project's records through, and a draft lands nothing; kept until the next
        # write, as the held drafts are (`Drafts._all`): parsed at each ask, a dispatcher pass parsed them 60 times
        return {} if self._graph.setting(DRAFTING) else self._graph.kept(("kept authorings",), lambda: {
            str(k)[len(KEPT):]: json.loads(v) for k, v in self._storage.critiques_under(KEPT).items() if v})

    def _lapsed(self, node, rec: dict) -> bool:
        """Is what is kept on `node` past answering: its node settled, or, not in the graph, past its bound?"""
        t = self._graph.get_task(TaskId(str(node)))
        return (project_now(self._graph) >= datetime.fromisoformat(rec["until"]) if t is None else
                t.state in TERMINAL_STATES or t.state == State.CANCELLING)

    @property
    def kept(self) -> dict:
        """{node: (spec, request, build)} of the authorings whose landing may still be answered."""
        return {n: (r["spec"], r["request"], r["build"]) for n, r in self._all_kept().items() if not self._lapsed(n, r)}

    def lapsed(self) -> list:
        """The nodes not in the graph whose kept authoring nobody answered in time: nothing of it was issued."""
        return [n for n, r in self._all_kept().items()
                if self._graph.get_task(TaskId(n)) is None and self._lapsed(n, r)]

    def lineage(self, node) -> list:
        """`node` and every node above it, nearest first."""
        out, t = [str(node)], self._graph.get_task(TaskId(str(node)))
        while t is not None and t.parent_id:
            out.append(str(t.parent_id))
            t = self._graph.get_task(t.parent_id)
        return out

    def over(self, node) -> Optional[tuple]:
        """(node, handle) of the authoring writing `node` or the nearest node above it, or None; never this context's
        own."""
        line = self.lineage(node)
        with self._lock:
            return next(((n, self._held[n]) for n in line if n in self._held and n not in _MINE.get()), None)

    @staticmethod
    def mine(node) -> bool:
        """Does this context write `node`'s subtree (`writing`)?"""
        return str(node) in _MINE.get()

    @contextlib.contextmanager
    def writing(self, node, held: bool = False):
        """This context writes `node`'s subtree, claimed for it (`take`), and lets it go at its end — `held`: its caller
        lets it go (`let_go`), once that end is recorded where it is read."""
        token = _MINE.set(_MINE.get() | {str(node)})
        try:
            yield
        finally:
            _MINE.reset(token)
            if not held:
                self.let_go(node)

    def held(self) -> dict:
        """{node: handle} of the authorings writing now."""
        with self._lock:
            return dict(self._held)

    def take(self, node, handle: Optional[str] = None) -> Optional[tuple]:
        """Claim `node`'s split for one authoring: None where it is taken, else (node, handle) of the one writing it. One
        above or below writes another split, and reads this one's landings off the log as this one reads its own. What
        the logs hold of the subtree now is what its landings read past (`landing`)."""
        with self._act(), self._lock:      # …read between two acts, never inside an admission or a step
            if (h := self._held.get(str(node), self)) is not self:
                return str(node), h
            self._held[str(node)], self._read[str(node)] = handle, [self._marks(node), {}]
            return None

    def superseded(self, node) -> Optional[str]:
        """The move that re-issued or cancelled the node this context writes, read by its last landing — no later round
        of it lands (`decompose.build`), so none is paid for — or None."""
        n = next((n for n in self.lineage(node) if n in _MINE.get() and n in self._read), None)
        w = self._read[n][1].get(n) if n is not None else None
        return w[0] if w and w[1] == REISSUED else None

    def let_go(self, node) -> None:
        """The authoring of `node` has ended: its subtree is free."""
        with self._lock:
            self._held.pop(str(node), None)
            self._read.pop(str(node), None)

    def _subtree(self, node) -> list:
        """`node` and every node below it, as the graph holds them now."""
        return [str(t.id) for t in self._storage.get_all_tasks() if str(node) in self.lineage(t.id)]

    def _records(self, node) -> tuple:
        """How many admissions of `node`'s split, and versions of its register, are logged (§11.5, Thm 11)."""
        return tuple(len(json.loads(self._storage.get_critique(k(node)) or "[]")) for k in (admission_key,
                                                                                          register_log_key))

    def _marks(self, node) -> tuple:
        """(the signal log's length, {node: `_records`} over `node`'s subtree): where the logs stand."""
        return len(self._audit or ()), {p: self._records(p) for p in self._subtree(node)}

    @contextlib.contextmanager
    def landing(self, node):
        """ONE LANDING of the authoring this context writes over `node`, one act (`Engine.one_act`): what the logs took
        on its subtree since it last read them — any party's signal, by any route, an admission or a register version
        (§11.1, §11.5, Thm 11) — is read, and yielded with all it read before: {node: (the move, how it reached the
        node: `REISSUED` by an ASSIGN, an ACCEPT_CHALLENGE's packet, a CANCEL or a re-admission of its split, `MOVED` by
        any other signal on it, `BELOW` by a move under it)}, the latest of the strongest on every node up to the
        authored one. Its own writes are read past when it ends. Outside an authoring: an act reading nothing."""
        with self._act():
            n = next((n for n in self.lineage(node) if n in _MINE.get() and n in self._read), None)
            if n is None:
                yield {}
                return
            (at, recs), moved = self._read[n]
            sub = self._subtree(n)
            for e in self._audit.get_entries()[at:]:
                if not e.rejected and str(e.task_id) in sub:
                    self._moved(n, moved, str(e.task_id), f"`{e.signal.name}` by {e.source or 'the clock'}",
                                REISSUED if e.signal in (Signal.ASSIGN, Signal.ACCEPT_CHALLENGE, Signal.CANCEL)
                                else MOVED)
            for p in sub:
                if self._records(p) != recs.get(p, (0, 0)):
                    self._moved(n, moved, p, "a re-admission of its split", REISSUED)
            try:
                yield dict(moved)
            finally:
                self._read[n][0] = self._marks(n)

    def _moved(self, n: str, moved: dict, x: str, what: str, how: int) -> None:
        """`what` on `x`, and below every node between it and the authored `n`: the latest of the strongest reach."""
        line = self.lineage(x)
        for y, at in ((y, how if i == 0 else BELOW) for i, y in enumerate(line[:line.index(n) + 1])):
            if at >= (moved.get(y) or ("", -1))[1]:
                moved[y] = (what if y == x else f"{what} on {x}", at)

    @contextlib.contextmanager
    def holding(self, node, handle: Optional[str] = None):
        """`node`'s subtree held for an authoring while the block runs; ValueError where another holds it."""
        if (other := self.take(node, handle)) is not None:
            raise ValueError(f"an authoring is writing {other[0]} now")
        try:
            yield
        finally:
            self.let_go(node)

    @staticmethod
    def _opens(h: Optional[str]) -> str:
        return "nothing: it ends by itself" + (f", `auto_decompose(writing=\"{h}\")` answering it" if h else "")

    def in_flight(self) -> list[dict]:
        """The authorings as `Engine.in_flight_nodes` names work under way."""
        return [{"task_id": n, "state": t.state.name if (t := self._graph.get_task(TaskId(n))) else None,
                 "why": "has its subtree being written — an authoring is running", "opens_with": self._opens(h),
                 **({"writing": h} if h else {})} for n, h in self.held().items()]
