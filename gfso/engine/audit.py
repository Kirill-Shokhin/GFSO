"""Audit trail — signal log for Thm 11 (structural transparency)."""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Optional

from gfso.core.types import State, Signal, TaskId, AgentId, state_named


@dataclass(frozen=True)
class AuditEntry:
    timestamp: datetime
    task_id: TaskId
    signal: Signal
    old_state: Optional[State]
    new_state: Optional[State]
    effects: tuple[str, ...]  # effect type names
    rejected: bool = False
    error: Optional[str] = None
    # SignalData payload — who decided and why (Thm 11, §11.6 structural transparency)
    source: Optional[AgentId] = None
    reason: Optional[str] = None
    justification: Optional[str] = None
    result: Optional[str] = None
    failed_criteria: tuple[str, ...] = ()
    action: Optional[str] = None
    in_flight: Optional[str] = None  # CONFIRM_CANCEL: executor's in-flight state at cancellation (Thm 11, §11.6)
    # THE CONTRACT THIS SIGNAL SET (ASSIGN only) — Inv-1/Inv-7: "every re-ASSIGN appends a VERSION
    # to the append-only log … past versions live in the log". They did not: the row carried the
    # revision EVENT and no spec, and `tasks.revisions` is a counter, so a contract overwritten by a
    # revision was gone. Measured 2026-08-20: one session's `create_task` replaced another's live
    # root, and nothing anywhere could say what the original had been.
    spec: Optional[str] = None       # JSON of the spec this ASSIGN installed
    # …AND WHY IT WAS REVISED. A re-ASSIGN's reason is signal data logged with it, not a packet field (§11.3); its
    # typed cause (§15.4) landed only on the node's metric flags, so the log — Thm 11's record — never said it.
    revision_reason: Optional[str] = None
    # …AND WHAT A DELIVER HANDED OVER, by identity: re-handing the same files is no new attempt at the work
    artifact: Optional[str] = None
    commit: Optional[str] = None                   # …and the commit that carried it
    repository: Optional[str] = None               # …and the repository a chat's DELIVER recorded it in
    self_validation: Optional[str] = None          # …and its sender's own verdict on it (§11.2)
    build: Optional[str] = None                    # …and how it is built: what its validator runs before any check
    # …and the criteria its sender names its change serving; None: a DELIVER logged before a delivery named them
    serves: Optional[tuple[str, ...]] = None
    # …AND WHO DECIDED, where that is not the signer: the system made this issuer move, whoever it signed as (§10.1; a
    # verdict's signature is an issuer move, §10.2). A row written before this column says nothing, and reads False.
    by_system: bool = False
    # …AND THE CREDENTIAL THE SIGNER CAME THROUGH (`session`, a token's id, `default`): locally every credential is the one
    # person's, so this, not the name, tells his click on the page from his console's move. None: no door's call.
    via: Optional[str] = None
    bound: Optional[str] = None    # a TIMEOUT's bound that fired (§12.2); a row written before this column says nothing
    move: Optional[str] = None     # which move it is (`acts.move_of`): a repeat of it is known by this
    # …AND, AN ACCEPT'S, HOW THE VERSION IT BINDS IS PERFORMED: {execution (None: this host), workdir, by, hands}, `by` who
    # made it, `chat`, `session` or `system`. None: another row's, or one from before the column
    ran: Optional[dict] = None


class AuditLog:
    """The append-only signal log (Thm 11/Inv-7). With a storage that implements the audit methods
    (SqliteStorage), every entry is PERSISTED on record and the log HYDRATES on construction —
    the trail survives a restart (state = fold(log) needs the log to outlive the process; it was
    in-memory only, and a restarted server had no history at all). A storage without the methods
    (MemoryStorage) keeps the old in-memory behavior — consistent with its own ephemerality."""

    def __init__(self, storage=None):
        self._entries: list[AuditEntry] = []
        # …and each node's entries beside them: one node's history read by scanning the whole log, at every node a
        # question walks, was the quadratic of a large graph's every answer (measured 2026-11-18)
        self._by_task: dict[str, list[AuditEntry]] = {}
        self._places: dict[str, list[int]] = {}         # …and where each of them stands in the log
        self._storage = storage if (storage is not None and hasattr(storage, "append_audit")) else None
        if self._storage is not None:
            for e in map(self._from_row, self._storage.load_audit()):
                self._keep(e)

    def _keep(self, entry: AuditEntry) -> None:
        self._places.setdefault(str(entry.task_id), []).append(len(self._entries))
        self._entries.append(entry)
        self._by_task.setdefault(str(entry.task_id), []).append(entry)

    def record(self, entry: AuditEntry) -> None:
        """Append one entry — the only way this log grows. History is never rewritten (Inv-7); a
        correction is a new entry, which is what makes `state = fold(log)` checkable. Stored first: a row the storage
        did not take, or did not commit, is on no log, here neither."""
        if self._storage is None:
            return self._keep(entry)
        with self._storage.one_write:       # …one step for what is kept till a write: kept over the log before it, it stood
            self._storage.append_audit(self._to_row(entry))
            self._storage.once_saved(lambda: self._keep(entry))

    def get_entries(self, task_id: TaskId | None = None) -> list[AuditEntry]:
        """The log, whole or for one node, oldest first."""
        if task_id is None:
            return list(self._entries)
        return list(self._by_task.get(str(task_id), ()))

    def placed(self, task_id: TaskId) -> list[tuple[int, AuditEntry]]:
        """`task_id`'s entries with where each stands in the log, oldest first: its history in the log's order without
        the whole log scanned — at every node a frontier walks, that scan was its quadratic (measured 2026-12-08)."""
        n = len(self._entries)     # …a place is named a moment before its entry stands there
        return [(i, self._entries[i]) for i in self._places.get(str(task_id), ()) if i < n]

    def last_at(self, task_id: TaskId, *, signal: Signal | None = None,
                new_state: State | None = None) -> int:
        """Where in the log the last accepted entry on `task_id` matching stands, or -1.

        "Did this happen after that" is a question about the LOG's order, which is the protocol's
        (Inv-7) — never about the clock: two stamps inside one coarse Windows tick tie, and the rework
        gate called a child that PASSED after its parent's FAIL "untouched since the FAIL"."""
        for i in reversed(self._places.get(str(task_id), ())):
            # …a place is named a moment before its entry stands there
            e = self._entries[i] if i < len(self._entries) else None
            if (e is not None and not e.rejected and (signal is None or e.signal == signal)
                    and (new_state is None or e.new_state == new_state)):
                return i
        return -1

    def first_at(self, task_id: TaskId, *, signal: Signal | None = None) -> int:
        """Where in the log the first accepted entry on `task_id` matching stands, or -1."""
        for i in self._places.get(str(task_id), ()):
            e = self._entries[i] if i < len(self._entries) else None
            if e is not None and not e.rejected and (signal is None or e.signal == signal):
                return i
        return -1

    def occupied_since(self, task_id: TaskId, at: int) -> set:
        """The states `task_id` stood in from log position `at` on: the one it was in at `at`, and every one it entered
        after — "a consumer in work after the result's PASS" (§12.14) asked of the log, not of the standing state."""
        out, before = set(), None
        for i, e in self.placed(task_id):
            if e.rejected or e.new_state is None:
                continue
            if i <= at:
                before = e.new_state
            else:
                out.add(e.new_state)
        return out | ({before} if before is not None else set())

    def __len__(self) -> int:
        return len(self._entries)

    @staticmethod
    def _to_row(e: AuditEntry) -> dict:
        return {
            "ts": e.timestamp.isoformat(), "task_id": str(e.task_id), "signal": e.signal.name,
            "old_state": e.old_state.name if e.old_state else None,
            "new_state": e.new_state.name if e.new_state else None,
            "effects": list(e.effects), "rejected": e.rejected, "error": e.error,
            "source": str(e.source) if e.source else None, "reason": e.reason,
            "justification": e.justification, "result": e.result,
            "failed_criteria": list(e.failed_criteria), "action": e.action,
            "in_flight": e.in_flight, "spec": e.spec, "revision_reason": e.revision_reason,
            "artifact": e.artifact, "commit": e.commit,
            "repository": e.repository, "build": e.build,
            "serves": None if e.serves is None else json.dumps(list(e.serves)), "by_system": e.by_system, "via": e.via,
            "bound": e.bound, "move": e.move, "self_validation": e.self_validation,
            "ran": None if e.ran is None else json.dumps(e.ran),
        }

    @staticmethod
    def _from_row(r: dict) -> AuditEntry:
        return AuditEntry(
            timestamp=datetime.fromisoformat(r["ts"]), task_id=TaskId(r["task_id"]),
            signal=Signal[r["signal"]],
            old_state=state_named(r["old_state"]) if r.get("old_state") else None,
            new_state=state_named(r["new_state"]) if r.get("new_state") else None,
            effects=tuple(r.get("effects") or ()), rejected=bool(r.get("rejected")),
            error=r.get("error"),
            source=AgentId(r["source"]) if r.get("source") else None,
            reason=r.get("reason"), justification=r.get("justification"), result=r.get("result"),
            failed_criteria=tuple(r.get("failed_criteria") or ()), action=r.get("action"),
            in_flight=r.get("in_flight"), spec=r.get("spec"), revision_reason=r.get("revision_reason"),
            artifact=r.get("artifact"),
            commit=r.get("commit"), repository=r.get("repository"), build=r.get("build"),
            serves=None if r.get("serves") is None else tuple(json.loads(r["serves"])), by_system=bool(r.get("by_system")),
            via=r.get("via"), bound=r.get("bound"), move=r.get("move"),
            self_validation=r.get("self_validation"), ran=json.loads(r["ran"]) if r.get("ran") else None,
        )


#: The accepted signals that install a packet version: the first ASSIGN, a re-ASSIGN (a revision),
#: a REOPEN (a re-ASSIGN out of a terminal), and ACCEPT_CHALLENGE. Entering OFFERED is NOT the
#: mark: a pre-consent REJECT_CHALLENGE returns the node there and installs nothing.
VERSION_INSTALLING = frozenset({Signal.ASSIGN, Signal.ACCEPT_CHALLENGE})


def on_current_version(entries: list[AuditEntry]) -> list[AuditEntry]:
    """The accepted entries logged after the latest version-installing event, oldest first — the version that stands."""
    tail: list[AuditEntry] = []
    for e in reversed(entries):
        if e.rejected:
            continue
        if e.signal in VERSION_INSTALLING:
            break
        tail.append(e)
    return tail[::-1]


def _on_current_version(entries: list[AuditEntry], signal: Signal) -> bool:
    """Is `signal` logged (accepted) after the latest version-installing event? Oldest first."""
    return any(e.signal == signal for e in on_current_version(entries))


def consented_on_current_version(entries: list[AuditEntry]) -> bool:
    """Has the executor ACCEPTed the packet version that stands? Read from the log, where consent
    is recorded (Inv-7); the node carries no attribute for it that could drift from the record."""
    return _on_current_version(entries, Signal.ACCEPT)


#: how the system's own re-ASSIGN of a node as it stands, its session's move not read clean, begins its reason (§11.3)
RE_ISSUED = "re-issued as it stands: "


def re_issued(e: AuditEntry) -> bool:
    """Is this row such a re-ASSIGN, the system's?"""
    return e.signal == Signal.ASSIGN and e.by_system and (e.reason or "").startswith(RE_ISSUED)


def stands_re_issued(entries: list[AuditEntry]) -> bool:
    """Did such a re-ASSIGN install the version that stands? A contract or an executor changed since, or anyone else's
    re-issue, is a version of its own."""
    return (last := next((e for e in reversed(entries) if not e.rejected and e.signal in VERSION_INSTALLING), None)) \
        is not None and re_issued(last)


def contract_of(e: AuditEntry) -> Optional[dict]:
    """The contract a version-installing row put in force, the packet's bounds and executor aside."""
    said = json.loads(e.spec) if e.spec else None
    return said and {k: v for k, v in said.items() if k not in _BOUNDS}


_BOUNDS = ("assignee", "deadline", "deadline_supplied", "max_iterations")


def begun_afresh(entries: list[AuditEntry], since: int) -> bool:
    """Did anyone but the system install a version of this node past the log's place `since`, or the system one with
    another contract?"""
    was = None
    for i, e in enumerate(entries):
        if e.rejected or e.signal not in VERSION_INSTALLING:
            continue
        if i >= since and (not e.by_system or contract_of(e) != was):
            return True
        was = contract_of(e)
    return False


def failed_on_current_version(entries: list[AuditEntry]) -> bool:
    """Has a FAIL been handed down on the packet version that stands — is its holder reworking,
    whatever the state is called? A rejected challenge or a resolved block returns a reworking node
    to EXECUTING, and the refusal it is working against has not gone anywhere."""
    return _on_current_version(entries, Signal.FAIL)


def rejected_on_current_version(entries: list[AuditEntry]) -> list[tuple[str, str]]:
    """[(the challenge's reason, the issuer's justification)] for every CHALLENGE its issuer REJECTED on the packet
    version that stands, oldest first. A rejection answers its question and leaves the contract as written (§11.3,
    §12.4); the one who asked must be able to read the answer, or he asks again."""
    out, asked = [], None
    for e in on_current_version(entries):
        if e.signal == Signal.CHALLENGE:
            asked = e.reason
        elif e.signal == Signal.REJECT_CHALLENGE:
            out.append((asked or "", e.justification or ""))
            asked = None
    return out


def standing_block(entries: list[AuditEntry]) -> Optional[AuditEntry]:
    """The BLOCK one node's log leaves unanswered — it stands BLOCKED, or ESCALATED by that wait's lapse (§12.4) —, or
    None. Oldest first."""
    block = None
    for e in entries:
        block = block if e.rejected else _block_after(e, block)
    return block


def _block_after(e: AuditEntry, block: Optional[AuditEntry]) -> Optional[AuditEntry]:
    """The block that stands once the accepted `e` is logged over the one standing before it."""
    if e.signal == Signal.BLOCK:
        return e
    return block if e.signal == Signal.TIMEOUT and e.new_state == State.ESCALATED else None


@dataclass(frozen=True)
class BlockAnswer:
    """The words that ended one BLOCK of `task_id`, as logged."""
    task_id: str
    asked: str
    answer: str
    by: str
    reissue: bool = False       # …of a re-ASSIGN, which adjudicates the block only as far as they state it (§11.3)
    later: tuple[str, ...] = () # who blocked after it, from its hearer up to `task_id`: no answer to those blocks
    reissued: bool = False      # a version of its packet was installed after it

    @property
    def how(self) -> str:
        """What its issuer did with the words."""
        return "re-issued it with the words" if self.reissue else "answered"


def _words_of(e: AuditEntry) -> str:
    """The answering party's words on an entry that ended a block (a RESOLVE_BLOCK's action, the reason of either move,
    §11.3); "" where it said none. The dispatcher's own lift is told by its whole row — the bare `confirm`, no
    credential, no reason —: a party's `confirm` came through a door (`via`), a machine issuer's carries its reason. The
    system's re-issue of an unread move (`re_issued`) answers no block."""
    if e.signal not in (Signal.RESOLVE_BLOCK, Signal.ASSIGN) or re_issued(e):
        return ""
    rest = [w for w in (e.reason, e.justification) if w]
    lift = e.action == "confirm" and e.via is None and not rest
    return "\n".join(dict.fromkeys(w for w in (None if lift else e.action, *rest) if w))


def block_answers_heard(entries: list[AuditEntry], chain: list[str]) -> list[BlockAnswer]:
    """For `chain[0]`, a node with the nodes above it nearest first: the last answer in words of each that reached it —
    one given while it stood blocked itself (its own, or an answer above). Read in the log's one order (Inv-7): a node
    not yet there, or not blocked then, heard nothing. A later block by any node it came down through, `chain[0]` and the
    answered one included, is one it does not answer, whoever lifted that block wordless; a block above is not in its way."""
    me, standing, out = chain[0], {}, {}
    for e in entries:
        if e.rejected or (tid := str(e.task_id)) not in chain:
            continue
        was, heard = standing.get(tid), standing.get(me) is not None
        standing[tid] = _block_after(e, was)
        if e.signal == Signal.BLOCK:
            for t in (t for t in chain[chain.index(tid):] if t in out):
                out[t] = replace(out[t], later=tuple(dict.fromkeys((*out[t].later, tid))))
        if tid in out and e.signal in VERSION_INSTALLING:
            out[tid] = replace(out[tid], reissued=True)
        if was is not None and heard and (said := _words_of(e)):
            out[tid] = BlockAnswer(tid, was.reason or "", said, str(e.source or ""), e.signal == Signal.ASSIGN)
    return [out[t] for t in chain if t in out]


def resolved_on_current_version(entries: list[AuditEntry]) -> bool:
    """Has a block of this node already been resolved under the packet version that stands?"""
    return _on_current_version(entries, Signal.RESOLVE_BLOCK)
