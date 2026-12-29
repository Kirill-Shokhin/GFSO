"""One sent move and its own outcome (`Act`), and the moves of each node not yet known (`Acts`).

An answer read off the log by (node, signal) was another move's: its sender was told "refused" of a move that then
landed, and "accepted" of one the log refused (measured 2026-12-03)."""
from __future__ import annotations

import dataclasses
import hashlib
import logging
import threading
import time
from typing import Callable, Optional

from gfso.core.graph import Graph
from gfso.core.protocol.fsm import available_signals
from gfso.core.types import Signal, SignalData, State

from .audit import AuditEntry, AuditLog, VERSION_INSTALLING

log = logging.getLogger(__name__)

#: how long a door's call waits for its move before it answers that the move is undecided
ANSWER_S = 5.0
#: …and a move of the system's own, whose sender no client waits on
SYSTEM_ANSWER_S = 60.0

#: why a move made under a version no longer in force is refused
SUPERSEDED = "the contract was revised while this session worked: its version is superseded, and nothing of it is handed in"

#: what a system's sender says of a move with no row on the log yet: it stays in the queue, and no one sends it twice
NO_ROW_YET = ("its outcome is not on the log: the engine has not taken it yet and lands it when it does, or its step "
              "failed (the server log says which) — not a refusal")

#: who carried a move and when, never what it says: no part of "the same move". An ACCEPT's commit is where the work
#: started and a DELIVER's the one it hands in, both read by the system at each call: what a sender says of a commit is
#: what it names (`Act.named`)
_CARRIED = {"act", "by_system", "via", "visit", "bound", "ran"}
_READ_BY_THE_SYSTEM = {Signal.ACCEPT: {"artifact", "commit", "repository"},
                       Signal.DELIVER: {"artifact", "commit", "repository"}}

#: entered by a later move — a last FAIL, a lapse, a CANCEL — these void what was consented or delivered before it; an
#: ABANDONED node passed through one of them
_TAKEN_BACK = {State.ESCALATED, State.CANCELLING}


def move_of(sd: SignalData) -> str:
    """What `sd` says, as one id: node, signal, signer and content — and, after a colon, the place or commit an ACCEPT's
    or a DELIVER's sender names: the log's word that a start was its sender's (`past._first`). Two calls of one id are
    one move repeated (`repeats`)."""
    left = _CARRIED | _READ_BY_THE_SYSTEM.get(sd.signal, set())
    short = lambda said: hashlib.sha256(said.encode()).hexdigest()[:24]
    words = short(repr([(f.name, getattr(sd, f.name)) for f in dataclasses.fields(sd) if f.name not in left]))
    return f"{words}:{short(sd.act.named)}" if sd.signal in _READ_BY_THE_SYSTEM and sd.act and sd.act.named else words


def repeats(sd: SignalData, move: Optional[str], commit: Optional[str]) -> bool:
    """Is `sd` the move `move` that carried `commit`? The same words, and no other commit: its sender names none, or
    names it as it did there, or by another name of that commit."""
    (words, _, named), (were, _, was) = move_of(sd).partition(":"), (move or "").partition(":")
    return words == were and (named in ("", was) or sd.commit is not None and sd.commit == commit)


def of_another_version(sd: SignalData, graph: Graph) -> bool:
    """Was the move made under a version no longer in force? Decided in its step, where no revision slips in between."""
    return (sd.act is not None and sd.act.under is not None
            and tuple(graph.generation_of(sd.task_id)) != sd.act.under)


def standing(audit: AuditLog, sd: SignalData) -> Optional[AuditEntry]:
    """The log's accepted entry of this very move while it still stands: on the version in force, and the node has not
    since stood where the signal is admitted again — there a repeat is a new move (a DELIVER after a FAIL) —, nor where
    the work was taken back."""
    for e in reversed(audit.get_entries(sd.task_id)):
        if e.rejected:
            continue
        if sd.signal in available_signals(e.new_state):
            return None
        if repeats(sd, e.move, e.commit):
            return e
        if e.signal == sd.signal or e.signal in VERSION_INSTALLING or e.new_state in _TAKEN_BACK:
            return None
    return None


@dataclasses.dataclass(frozen=True)
class Outcome:
    """What became of a move, whole: a reader takes one (`Act.outcome`) and answers from it alone."""
    known: bool = True
    entry: Optional[AuditEntry] = None        # its row of the log; none: the engine passed it over (no such node)…
    failed: bool = False                      # …or its step raised
    withdrawn: bool = False                   # …or it was taken back before the engine took it, and never will land
    repeated: bool = False                    # the row is an earlier call's: this one sent nothing
    earlier: Optional[SignalData] = None      # …nor this one: another move of its node is undecided
    barred: Optional[dict] = None             # …nor this one: its door holds it back, the answer's fields

    @property
    def undecided(self) -> bool:
        """Does no row of the log say what became of it?"""
        return self.entry is None and (self.failed or self.withdrawn or self.earlier is not None or not self.known)

    @property
    def accepted(self) -> bool:
        """Is it on the log, accepted?"""
        return self.entry is not None and not self.entry.rejected


_PENDING = Outcome(known=False)


class Act:
    """One move on its way: taken by the engine's step, or withdrawn by its sender, never both — a withdrawn move never
    lands. Its outcome is set once and whole, under one lock, and only then are its waiters woken (`_end`). `patient`: the
    system's own, whose sender no client waits on (`SYSTEM_ANSWER_S`) — once sent it is never taken back; `under`: the
    node's generation the move was made under — on any other it is refused; `session`: the record of the session that made
    it, whose stream is not read to its end (`unread`)."""

    def __init__(self, named: str = "", patient: bool = False, under: Optional[tuple] = None,
                 session: Optional[dict] = None):
        self.named = named                        # the place or commit its sender names for an ACCEPT or a DELIVER
        self.barred: Optional[dict] = None        # why it cannot be sent, the answer's fields: it may only repeat another
        self.patient, self.under = patient, tuple(under) if under is not None else None
        self.session = session
        self.sent = False                         # it is in the engine's queue
        self.taken_at: Optional[float] = None     # the `perf_counter` its step began at (`take`)
        self.reported = False                     # a tech report of its having left no row is filed
        self.known, self.ended = threading.Event(), threading.Event()
        self._outcome, self._taken, self._lock, self._then = _PENDING, False, threading.Lock(), []

    @property
    def outcome(self) -> Outcome:
        """What is known of it now: one snapshot."""
        return self._outcome

    def _end(self, outcome: Outcome, sender: bool = False) -> None:
        """Its outcome, once: the first stands. `sender`: nothing where the engine took the move, or it is the system's own
        and sent: no one sends that one again, and taken back it was lost for good."""
        with self._lock:
            if self._outcome.known or sender and (self._taken or self.patient and self.sent):
                return
            self._outcome, todo, self._then = outcome, self._then, []
            self.known.set()
        for follow in todo:
            self._followed(follow)
        if sender:
            self.ended.set()

    def _followed(self, follow: Callable[[bool], None]) -> None:
        try:
            follow(self._outcome.accepted and not self._outcome.repeated)
        except Exception:                         # …what follows an outcome never changes it
            log.exception("what follows a move's outcome raised")

    @property
    def taken(self) -> bool:
        """Did the engine take it?"""
        with self._lock:
            return self._taken

    def take(self) -> bool:
        """The engine's, as its step begins: False where the sender withdrew it."""
        with self._lock:
            self._taken, self.taken_at = not self._outcome.known, time.perf_counter()
            return self._taken

    def land(self, entry: AuditEntry) -> None:
        """Its row is on the log — before any listener hears of it."""
        self._end(Outcome(entry=entry))

    def end(self, failed: bool = False) -> None:
        """Its step is over, listeners included; `failed`: it raised."""
        self._end(Outcome(failed=failed))
        self.ended.set()

    def withdraw(self) -> None:
        """The sender's: it will not land. Nothing where the engine took it already, or it stays (`patient`)."""
        self._end(Outcome(withdrawn=True), sender=True)

    def answered(self, outcome: Outcome) -> "Act":
        """This call sent nothing, and `outcome` says why."""
        self._end(outcome, sender=True)
        return self

    def then(self, follow: Callable[[bool], None]) -> None:
        """Call `follow(landed)` — did this very call's move land? — once its outcome is known, when its sender waits no longer, too. Called in the
        engine's own step: it waits on nothing."""
        with self._lock:
            if not self._outcome.known:
                self._then.append(follow)
                return
        self._followed(follow)


class Acts:
    """The moves of each node sent and not known yet, whoever sent them, so that a door's repeat joins its own and
    another is told of it. Only a move that is sent is here: its checks and its entry are one step under one lock."""

    def __init__(self, graph: Graph):
        self._graph, self._open, self._lock = graph, {}, threading.Lock()

    def beside(self, sd: SignalData) -> None:
        """`sd` entered, whatever else is undecided: the system's own sender sends."""
        with self._lock:
            self._enter(sd, self._held(sd), self._version(sd))

    def enter(self, sd: SignalData, sends_nothing: Callable[[SignalData], Optional[Outcome]], beside: bool = False):
        """(the move its node is undecided on, is it the same move under the same version, None) — or, with none, or
        `beside` another, (None, False, why `sd` sends nothing), or `sd` entered and (None, False, None)."""
        with self._lock:
            held, version = self._held(sd), self._version(sd)
            same = next((m for m, v in held if v == version and repeats(sd, move_of(m), m.commit)), None)
            if same is not None or held and not beside:
                return same or held[0][0], same is not None, None
            if (why := sends_nothing(sd)) is None:
                self._enter(sd, held, version)
            return None, False, why

    def of_the_systems(self, task_id) -> bool:
        """Is a move of the system's own on this node with the engine, its outcome not known yet?"""
        with self._lock:
            return any(m.act.patient and not m.act.known.is_set() for m, _ in self._open.get(task_id, ()))

    def _held(self, sd: SignalData) -> list:
        return [(m, v) for m, v in self._open.get(sd.task_id, ()) if not m.act.known.is_set()]

    def _enter(self, sd: SignalData, held: list, version) -> None:
        self._open[sd.task_id] = [*held, (sd, version)]

    def _version(self, sd: SignalData):
        return self._graph.generation_of(sd.task_id)[-1] if sd.act.under is None else sd.act.under[-1]
