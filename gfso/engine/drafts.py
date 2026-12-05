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

from gfso.config import caller_id
from gfso.core.graph import Graph
from gfso.core.graph.model import project_deadline_s, project_now
from gfso.core.types import (TERMINAL_STATES, AcceptedRiskItem, Criteria, DepEdge, Predictability, Probe, Register,
                             RevisionReason, Spec, State, TaskId)

from .admission import DRAFTING, ROOT_DRAFT, SPLIT_DRAFT, took_the_drafts_review

#: the record a draft is kept under, its node appended
HELD = "held:"
_KINDS = {c.__name__: c for c in (AcceptedRiskItem, Criteria, DepEdge, Predictability, Probe, Register, RevisionReason, Spec)}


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


#: which keeping of this process one is — two within one tick of a Windows clock are two
_NTH = itertools.count()


class Drafts:
    """{`id`: the act held}: (kind, args, act, then) as `Engine.draft` keeps one — `then`, what its author writes
    beside it, in memory alone: an authoring's, whose landing names it again."""

    def __init__(self, graph: Graph, storage):
        self._graph, self._storage, self._mem = graph, storage, {}

    @staticmethod
    def id(node, kind: str, by) -> str:
        """The name `by`'s act of `kind` on `node` is kept under — one split and one packet to an author."""
        return f"{node}#{'split' if kind == SPLIT_DRAFT else 'packet'}#{by}"

    @contextlib.contextmanager
    def at(self, draft: Optional[str]):
        """Every read of the node's draft here is of `draft`."""
        token = _AT.set(draft or _AT.get())
        try:
            yield
        finally:
            _AT.reset(token)

    def pinned(self, node, kind: str) -> Optional[str]:
        """The draft a landing is at (`at`), where it is `node`'s of that kind: made again, it is the same act."""
        at = _AT.get()
        return at if at is not None and at.startswith(self.id(node, kind, "")) else None

    def keep(self, at: str, node, draft: tuple, by, party, log_at: Optional[int] = None) -> None:
        """Keep `draft` on `node` as `at`, the act of `by` in the name of `party`, whose it is to answer, written at the log's
        place `log_at` (None: where it was first). A root not in the graph has no clock, so it is bounded as a kept
        authoring is, from its first keeping (`Authorings.keep`)."""
        was = self._all().get(at, {})
        stands = was.get("kind") == draft[0] and not self._past(was)
        until = project_now(self._graph) + timedelta(seconds=project_deadline_s(
            self._graph, draft[1][2] if draft[0] == ROOT_DRAFT else None, by))
        self._mem[at] = draft
        self._storage.store_critique(TaskId(f"{HELD}{at}"), json.dumps(
            {"kind": draft[0], "args": _written(tuple(draft[1])), "act": _written(dict(draft[2])), "by": str(by),
             "node": str(node), "party": str(party), "at": f"{time.time_ns()}-{next(_NTH):09d}",
             "log_at": was.get("log_at", 0) if log_at is None else log_at,
             **({"until": was["until"] if stands else until.isoformat()} if draft[0] == ROOT_DRAFT else {})}))

    def _all(self) -> dict:
        # …none in a draft engine: it reads the project's records through, and a draft lands nothing
        return {} if self._graph.setting(DRAFTING) else self._graph.kept(("held drafts",), lambda: {
            str(k)[len(HELD):]: json.loads(v) for k, v in self._storage.critiques_under(HELD).items() if v})

    def ids(self, node=None) -> list[str]:
        """The drafts kept — on `node`, where one is named — that may still be answered: the caller's own first, then the
        latest; the one a landing is at (`at`) before any."""
        all_, me = self._all(), caller_id()
        live = [i for i, r in all_.items() if (node is None or r["node"] == str(node)) and self._live(i, r)]
        return sorted(sorted(live, key=lambda i: all_[i]["at"], reverse=True),
                      key=lambda i: (i != _AT.get(), all_[i]["by"] != me))

    def pick(self, node) -> Optional[str]:
        """The draft on `node` a read without a name is of (`ids`), or None."""
        return next(iter(self.ids(node)), None)

    def record(self, node) -> dict:
        """What is stored of the draft on `node` (`pick`), or {}."""
        return self._all().get(self.pick(node), {})

    def drop(self, draft: Optional[str]) -> None:
        """The draft `draft` is kept no longer."""
        if draft is not None and self._storage.get_critique(TaskId(f"{HELD}{draft}")):
            self._storage.store_critique(TaskId(f"{HELD}{draft}"), "")
        self._mem.pop(draft, None)

    def _past(self, rec: dict) -> bool:
        return "until" in rec and project_now(self._graph) >= datetime.fromisoformat(rec["until"])

    def _live(self, at: str, rec: dict) -> bool:
        """May the draft still be answered? One whose node settled, or whose packet stands — its ASSIGN, come back
        undecided, taken after —, is let go, its reading the node's own."""
        t = self._graph.get_task(TaskId(rec["node"]))
        if t is None or self._past(rec):
            return t is None and not self._past(rec)
        kind, args, *_ = self._read(at, rec)
        landed = kind != SPLIT_DRAFT and args[0] != "DEPS" and args[1 if kind == ROOT_DRAFT else 2] == t.spec
        if landed:               # …read with its split where it has one (`critic.runner.review_draft`): the node's own now
            took_the_drafts_review(self._storage, t.id, at)
        if (landed or kind == ROOT_DRAFT or t.state == State.CANCELLING
                or kind == SPLIT_DRAFT and t.state in TERMINAL_STATES):       # …a settled root's version is its reopening
            self.drop(at)
            return False
        return True

    def _read(self, at: str, rec: dict) -> tuple:
        return self._mem.setdefault(at, (rec["kind"], _read(rec["args"]), _read(rec["act"]), None))

    def get(self, node) -> Optional[tuple]:
        """The act held on `node` (`pick`), or None."""
        return None if (at := self.pick(node)) is None else self._read(at, self._all()[at])

    def written(self, draft: str) -> int:
        """Where in the log the draft `draft` was written — what its writing read (`Engine.shown`)."""
        return self._all().get(draft, {}).get("log_at", 0)

    def node_of(self, draft: str) -> str:
        """The node the draft `draft` is kept on."""
        return self._all()[draft]["node"]

    def stamps(self) -> dict:
        """{draft: when it was kept} — what an act that was held left changed."""
        return {i: r["at"] for i, r in self._all().items()}

    def lapsed(self) -> list[str]:
        """The roots posed whose reading nobody answered in time: nothing of them was issued."""
        return [r["node"] for r in self._all().values() if self._past(r)]
