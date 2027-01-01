"""The acts held at the bar (`Engine._over_its_review`), kept with the project as an authoring is (`Authorings.kept`) — a
restart loses none: each by its node, its act and its author, to be read, answered and landed as it was posed. A split's
admission and a packet's issue are two acts, and no one's act replaces another's."""
from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import enum
import itertools
import json
import time
from datetime import datetime, timedelta
from typing import Optional

from gfso.config import SYSTEM, caller_id
from gfso.core.graph import Graph
from gfso.core.graph.model import project_deadline_s, project_now
from gfso.core.graph.review import draft_record_key
from gfso.core.types import (TERMINAL_STATES, AcceptedRiskItem, Criteria, CriterionMapping, DepEdge, Predictability, Probe, Register,
                             RevisionReason, Spec, State, TaskId)

from .admission import DRAFTING, ROOT_DRAFT, SPLIT_DRAFT, took_the_drafts_review

#: the record a draft is kept under, its node appended
HELD = "held:"
#: the record the exits of the acts held in a slot are appended to, the slot appended — a new hold there erases none
ENDED = "held-ended:"
#: why an act held past its bound left
BOUND = "its bound passed with its reading unanswered: nothing of it was issued"
#: the slot a goal's own Dep edges are held in, apart from its version (`Drafts.id`)
EDGES = "a goal's edges"
_KINDS = {c.__name__: c for c in (AcceptedRiskItem, Criteria, CriterionMapping, DepEdge, Predictability, Probe, Register, RevisionReason, Spec)}


def _written(x):
    """A draft's argument as JSON — what it is of said where JSON does not."""
    if isinstance(x, enum.Enum):
        return {"of": type(x).__name__, "name": x.name}
    if dataclasses.is_dataclass(x):
        return {"of": type(x).__name__, "is": {f.name: _written(getattr(x, f.name)) for f in dataclasses.fields(x)}}
    if isinstance(x, datetime):
        return {"of": "datetime", "at": x.isoformat()}
    if isinstance(x, tuple):
        return {"of": "tuple", "is": [_written(y) for y in x]}
    if isinstance(x, dict):
        return {"of": "dict", "is": [[str(k), _written(v)] for k, v in x.items()]}
    return [_written(y) for y in x] if isinstance(x, list) else x


def _read(x):
    """…and back."""
    if isinstance(x, list):
        return [_read(y) for y in x]
    if not isinstance(x, dict):
        return x
    of, kind = x["of"], _KINDS.get(x["of"])
    if of == "datetime":
        return datetime.fromisoformat(x["at"])
    if kind is not None and issubclass(kind, enum.Enum):
        return kind[x["name"]]
    if kind is not None:
        return kind(**{k: _read(v) for k, v in x["is"].items()})
    return {k: _read(v) for k, v in x["is"]} if of == "dict" else tuple(_read(y) for y in x["is"])


#: the draft a landing or a call is at (`Drafts.at`), where a node holds several
_AT: contextvars.ContextVar = contextvars.ContextVar("gfso_draft_at", default=None)


#: the plan file the landing under way is of (`given_on`), one the system's planner wrote: its review is its own
_ON: contextvars.ContextVar = contextvars.ContextVar("gfso_given_on", default=None)


@contextlib.contextmanager
def given_on(plan: Optional[str]):
    """Every landing here is of the plan file `plan`, which carries its review: another plan's is none of it (`is_of`),
    and a review taken here is recorded as of it (`of`, `critic.runner.review_draft`)."""
    token = _ON.set(plan)
    try:
        yield
    finally:
        _ON.reset(token)


def on() -> Optional[str]:
    """The plan file the landing under way is of (`given_on`), or None."""
    return _ON.get()


#: what the go whose authoring lands here was given on (`made_by`): its plan file, or its request with the plan written of it
_GO: contextvars.ContextVar = contextvars.ContextVar("gfso_go_on", default=None)


@contextlib.contextmanager
def made_by(go_on: Optional[str]):
    """Every act held here is of the go given on `go_on`."""
    token = _GO.set(go_on)
    try:
        yield
    finally:
        _GO.reset(token)


def is_of(rec: dict, key: Optional[str]) -> bool:
    """Does the review `rec` read the draft that leaves `key` — and, where a plan file's landing asks (`given_on`), as
    that plan's: two plans may leave one split, each with what its own review found (§11.5)?"""
    return rec.get("draft_key") == key and _ON.get() in (None, rec.get("of"))


def named(rec: dict) -> str:
    """The held act `rec` as its person knows it: its parts, and what its go was given on."""
    args, act = _read(rec["args"]), _read(rec["act"])
    kids = args[1] if rec["kind"] == SPLIT_DRAFT else (act.get("split") or {}).get("children") or ()
    return rec["kind"] + (f" into {', '.join(str(c[0]) for c in kids)}" if kids else "") + (
        f", his go on {rec['go_on']}" if rec.get("go_on") else ", made by hand")


def replaces(graph: Graph, was: dict, kind: str) -> bool:
    """Does the go landing here (`made_by`) take the place of the held act `was`: another go's, or one made by hand, on a
    node not split yet — its plan states the whole split, where a refine changes the one that stands?"""
    return bool(_GO.get() and was and was["kind"] == kind and was.get("go_on") != _GO.get()
                and not graph.get_active_children(TaskId(was["node"])))


def _exit(graph: Graph, rec: dict, draft: str, why: str, by=None) -> dict:
    """The record `rec`, held as `draft`, as it left: `why` and by whom (the caller, where none is named)."""
    return {**rec, "draft": draft, "ended": why, "ended_by": str(by or caller_id()), "ended_at": project_now(graph).isoformat()}


def never_held(graph: Graph, at: str, kept: dict) -> dict:
    """The exit of the go of the authoring `kept` (`Authorings.keep`), never held itself, whose place the act `at` landed takes."""
    node, by = at.split("#")[0], kept["by"]
    parts = tuple((str(p["id"]),) for p in kept["spec"].get("subtasks") or ())
    return _exit(graph, {"kind": SPLIT_DRAFT, "node": node, "by": by, "party": by, "go_on": kept["build"].get("go_on"),
                         "args": _written((node, parts, {})), "act": _written({})}, at,
                 "replaced by the act landed on its node: nothing of it was issued")


#: which keeping of this process one is — two within one tick of a Windows clock are two
_NTH = itertools.count()


class Drafts:
    """{`id`: the act held}: (kind, args, act, then) as `Engine.draft` keeps one — `then`, what its author writes
    beside it, in memory alone: an authoring's, whose landing names it again."""

    def __init__(self, graph: Graph, storage):
        self._graph, self._storage, self._mem = graph, storage, {}
        #: the held records whose landing is in flight (`Engine._landing`), each by its slot and its keeping (`stamp`):
        #: its write leaves it, no read of it does
        self.landing: list[tuple] = []

    @staticmethod
    def id(node, kind: str, by) -> str:
        """The name `by`'s act of `kind` on `node` is kept under — one split, one packet and one set of the goal's edges to
        an author."""
        return f"{node}#{'split' if kind == SPLIT_DRAFT else 'edges' if kind == EDGES else 'packet'}#{by}"

    @contextlib.contextmanager
    def at(self, draft: Optional[str]):
        """Every read of the node's draft here is of `draft`."""
        token = _AT.set(draft or _AT.get())
        try:
            yield
        finally:
            _AT.reset(token)

    def read(self, node, draft: bool = False):
        """Every read of `node` here is of the act held on it (`held`) where `draft` is asked — its author acting as such —
        else as it reads by default (`pick`)."""
        return self.at(self.held(node) if draft else None)

    def pinned(self, node, kind: str) -> Optional[str]:
        """The draft a landing is at (`at`), where it is `node`'s of that kind: made again, it is the same act."""
        at = _AT.get()
        return at if at is not None and at.startswith(self.id(node, kind, "")) else None

    def keep(self, at: str, node, draft: tuple, by, party, log_at: Optional[int] = None, said: str = "",
             changed: list = (), words: Optional[list] = None) -> str:
        """Keep `draft` on `node` as `at`, the act of `by` in the name of `party`, whose it is to answer, written at the log's
        place `log_at` (None: where it was first) — `said`, all it holds and what it changed of the act held there
        before it, `changed` those changes item by item (`Engine._over`); `words`, what the person said with it — each
        {over, id, act, said}, minted where it lands (`Engine._landed_held`), said by no one where it is withdrawn —, as
        they stood where None. A root not in the graph has no clock, so it is bounded as a kept authoring is, from its
        first keeping (`Authorings.keep`). Returns the act it takes the place of (`replaces`), or "": that one's exit is kept with it
        (`took`), on the record once this one leaves it (`drop`)."""
        was = self._all().get(at, {})
        took, replaced = was.get("took") or [], replaces(self._graph, was, draft[0])
        if replaced:
            took = [*took, _exit(self._graph, {k: v for k, v in was.items() if k != "took"}, at,
                                f"replaced by its author's go on {_GO.get()}: nothing of it was issued")]
        stands = was.get("kind") == draft[0] and not self._past(was)
        until = project_now(self._graph) + timedelta(seconds=project_deadline_s(
            self._graph, draft[1][2] if draft[0] == ROOT_DRAFT else None, by))
        self._mem[at] = draft
        self._storage.store_critique(TaskId(f"{HELD}{at}"), json.dumps(
            {"kind": draft[0], "args": _written(tuple(draft[1])), "act": _written(dict(draft[2])), "by": str(by),
             "node": str(node), "party": str(party), "at": f"{time.time_ns()}-{next(_NTH):09d}",
             "log_at": was.get("log_at", 0) if log_at is None else log_at, **({"go_on": go_on} if (go_on := _GO.get()) else {}),
             **({"took": took} if took else {}),
             **({"composed": said} if said else {}), **({"changed": list(changed)} if changed else {}),
             **({"words": list(kept)} if (kept := was.get("words") if words is None else words) else {}),
             **({"until": was["until"] if stands else until.isoformat()} if draft[0] == ROOT_DRAFT else {})}))
        return named(was) if replaced else ""

    def _all(self) -> dict:
        # …none in a draft engine: it reads the project's records through, and a draft lands nothing
        return {} if self._graph.setting(DRAFTING) else self._graph.kept(("held drafts",), lambda: {
            str(k)[len(HELD):]: json.loads(v) for k, v in self._storage.critiques_under(HELD).items() if v})

    def ended(self, node=None) -> list[dict]:
        """The acts held on `node` — on any, where none is named — that are held no longer, every one: each its record
        with the slot it was held in (`draft`), why it left (`ended`), by whom (`ended_by`) and when."""
        return [r for v in self._storage.critiques_under(ENDED).values() for r in json.loads(v or "[]")
                if node is None or r["node"] == str(node)]

    def ids(self, node=None) -> list[str]:
        """The drafts kept — on `node`, where one is named — that may still be answered: the caller's own first, then the
        latest; the one a landing is at (`at`) before any."""
        all_, me = self._all(), caller_id()
        live = [i for i, r in all_.items() if (node is None or r["node"] == str(node)) and self._live(i, r)]
        return sorted(sorted(live, key=lambda i: all_[i]["at"], reverse=True),
                      key=lambda i: (i != _AT.get(), all_[i]["by"] != me))

    def held(self, node) -> Optional[str]:
        """The act held on `node` its author's acts are of (`ids`): the one named, the caller's own, else the latest."""
        return next(iter(self.ids(node)), None)

    def pick(self, node) -> Optional[str]:
        """The draft a read of `node` is of: the one named (`at`, `read`), or the act that poses a node not standing — else
        None. A held act is the implementation's staging (§11.5), not the node: it is read where it is named."""
        at = _AT.get()
        if at is not None and at.startswith(f"{node}#"):
            return at if at in self.ids(node) else None
        return self.held(node) if self._graph.get_task(TaskId(str(node))) is None else None

    def record(self, node) -> dict:
        """What is stored of the act held on `node` (`held`), or {}."""
        return self._all().get(self.held(node), {})

    def drop(self, draft: Optional[str], why: str, by=None, beside: tuple = ()) -> None:
        """The draft `draft` is kept no longer — its record appended to its slot's exits (`ended`, `_exit`), after those of the
        acts it took the place of (`keep`), and of what was kept `beside` it (`never_held`)."""
        if draft is not None and (raw := self._storage.get_critique(TaskId(f"{HELD}{draft}"))):
            was, rec = json.loads(self._storage.get_critique(TaskId(f"{ENDED}{draft}")) or "[]"), json.loads(raw)
            self._storage.store_critique(TaskId(f"{ENDED}{draft}"), json.dumps(
                [*was, *rec.pop("took", ()), *beside, _exit(self._graph, rec, draft, why, by)]))
            self._storage.store_critique(TaskId(f"{HELD}{draft}"), "")
            # …and its review leaves with it but the answers it carried: the slot's next act is another act, and seeded
            # with the whole record it took a withdrawn act's reading as its own prior
            if rec := json.loads(self._storage.get_critique(TaskId(draft_record_key(draft))) or "null"):
                answers = {k: rec[k] for k in ("disputes", "claims") if rec.get(k)}
                self._storage.store_critique(TaskId(draft_record_key(draft)), json.dumps(
                    {**answers, **({"of": rec["of"]} if rec.get("of") else {})}) if answers else "")
        self._mem.pop(draft, None)

    def stamp(self, at: str) -> tuple:
        """The record held as `at` now: its slot and when it was kept."""
        raw = self._storage.get_critique(TaskId(f"{HELD}{at}"))
        return at, json.loads(raw)["at"] if raw else None

    def _past(self, rec: dict) -> bool:
        return "until" in rec and project_now(self._graph) >= datetime.fromisoformat(rec["until"])

    def landed(self, at: str, by, beside: tuple = ()) -> None:
        """THE EXIT OF A HELD ACT THAT LANDED, one for every kind: the act `at` holds is written — the write of the act made
        over it, or of it as posed, succeeded (`Engine._landing`) —, its review the node's own now (a split's, its
        admission's: `admission._the_review_after`; a goal's edges read with the goal, none apart), and it leaves on the
        record. Never read back off the graph: what an act states is not all a node shows (a rework bound, a deadline)."""
        if raw := self._storage.get_critique(TaskId(f"{HELD}{at}")):
            rec = json.loads(raw)
            if rec["kind"] != SPLIT_DRAFT and _read(rec["args"])[0] != "DEPS":
                took_the_drafts_review(self._storage, rec["node"], at)
            self.drop(at, "landed: the act that states it is written", by, beside)

    def _live(self, at: str, rec: dict) -> bool:
        """May the draft still be answered? One past its bound, or whose node no longer takes it — made by another act, a
        split's node settled, any node cancelling — leaves on the record; one that landed left at its write (`landed`), and
        one whose landing is in flight (`landing`) is ended by no read."""
        if (at, rec["at"]) in self.landing:
            return True
        t = self._graph.get_task(TaskId(rec["node"]))
        if self._past(rec):
            self.drop(at, BOUND, SYSTEM)
            return False
        if t is None:
            return True
        kind = rec["kind"]
        if (kind == ROOT_DRAFT or t.state == State.CANCELLING
                or kind == SPLIT_DRAFT and t.state in TERMINAL_STATES):       # …a settled root's version is its reopening
            self.drop(at, "its node was made by another act" if kind == ROOT_DRAFT else f"its node is {t.state.name}",
                      SYSTEM)
            return False
        return True

    def _read(self, at: str, rec: dict) -> tuple:
        return self._mem.setdefault(at, (rec["kind"], _read(rec["args"]), _read(rec["act"]), None))

    def get(self, node) -> Optional[tuple]:
        """The act held on `node` (`held`), or None."""
        return None if (at := self.held(node)) is None else self._read(at, self._all()[at])

    def written(self, draft: str) -> int:
        """Where in the log the draft `draft` was written — what its writing read (`Engine.shown`)."""
        return self._all().get(draft, {}).get("log_at", 0)

    def node_of(self, draft: str) -> str:
        """The node the draft `draft` is kept on."""
        return self.kept_as(draft)["node"]

    def kept_as(self, draft: str) -> dict:
        """What is stored of the draft `draft`, or {}."""
        return self._all().get(draft, {})

    def words(self, draft: Optional[str] = None) -> list[dict]:
        """What the person said with the act `draft` holds — with every act held, where none is named (`keep`)."""
        return [w for r in (self._all().values() if draft is None else (self.kept_as(draft),)) for w in r.get("words") or ()]

    def stamps(self) -> dict:
        """{draft: when it was kept} — what an act that was held left changed."""
        return {i: r["at"] for i, r in self._all().items()}

    def lapsed(self) -> list[str]:
        """The roots posed whose reading nobody answered in time: nothing of them was issued."""
        self.ids()              # …each held past its bound leaves, on its record
        return list(dict.fromkeys(r["node"] for r in self.ended() if r["ended"] == BOUND))
