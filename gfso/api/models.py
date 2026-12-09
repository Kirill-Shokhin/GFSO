"""Pydantic request/response models for GFSO API."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from gfso.core.types import Signal, State
from gfso.engine.audit import AuditEntry


# === Request models ===
# The authoring/mutation surface is the generic `POST /api/run/<tool>` (body = the tool's kwargs) — the same
# `gfso.tools.TOOLS` that MCP + CLI bind — so there are NO per-verb request models here; only reads are typed.

class ProbeIn(BaseModel):
    behaviour: str = ""
    command: str = ""
    expect: str = ""
    # The files the command reads, pinned with it (`{path: content}`). Served because a read that
    # drops them unpins the corpus on the next write-back: the agent door and storage carry the
    # field, and a door that rebuilds a probe field by field is exactly where it goes missing.
    inputs: dict[str, str] = {}
    exact: bool = False      # `expect` is the whole printed output (`Probe.exact`)
    bound_s: Optional[float] = None     # its issuer's bound on the system's run; None = the default (`Probe.bound_s`)
    procedure: str = ""      # a reader's check in words, never run by the system (`Probe.procedure`)
    mutation: str = ""       # bash under which the check is shown to fail over the base (`Probe.mutation`)


class CriteriaIn(BaseModel):
    name: str
    description: str
    # The pinned decision procedure, served with the criterion. A page that shows a criterion and
    # not what will be run to decide it shows an intention and calls it a contract.
    check: list[ProbeIn] = []
    # …and the composition function CHECK-7 checks the children against (§9.6). Served because the
    # check's own answer now names it: a reader shown "checked under an ASSUMED sum" needs to be able
    # to see, on the criterion, that nothing was declared.
    composition: str = ""


# === Response models ===

class CheckResultOut(BaseModel):
    """One structural check as a reader sees it.

    A SKIPPED CHECK IS NOT A PASSED ONE. `passed` was a bare bool beside `skipped`, so a check the
    battery could not run shipped as `passed=True, skipped=True` — fail-open, and the UI reads
    `passed`. The tool door had already been fixed to send `None` there (`gfso/tools.py`) and this
    door had not, so the same check answered differently depending on which one you came in by.
    `verdict` is the word both doors now say: met · unmet · skipped."""

    check_name: str
    passed: Optional[bool]              # None ⟺ skipped: the check did not run, so it says nothing
    details: str
    skipped: bool
    verdict: str = "met_vacuously"      # met · met_vacuously · unmet · skipped — one word, no bool arithmetic
    #: the check held over an EMPTY subject (no Dep edges, no risk components, no child deadlines):
    #: true, and true of nothing. Carried separately so a surface can say which green is which.
    vacuous: bool = False

    @classmethod
    def of(cls, c) -> "CheckResultOut":
        """From the engine's own `CheckResult` — one place builds this row."""
        _vac = bool(c.vacuous) and not c.skipped and bool(c.passed)
        return cls(check_name=c.check_name, details=c.details, skipped=c.skipped,
                   passed=None if c.skipped else c.passed, vacuous=_vac,
                   verdict=("skipped" if c.skipped else
                            "met_vacuously" if _vac else "met" if c.passed else "unmet"))

class AuditEntryOut(BaseModel):
    timestamp: str
    task_id: str
    signal: str
    old_state: str | None
    new_state: str | None
    effects: list[str]
    rejected: bool
    error: str | None
    source: str | None = None
    reason: str | None = None
    justification: str | None = None
    result: str | None = None
    failed_criteria: list[str] = []
    action: str | None = None
    in_flight: str | None = None  # CONFIRM_CANCEL: executor's in-flight state at cancellation (Thm 11)
    # The contract THIS ASSIGN installed (Inv-1/Inv-7: past versions live in the log). The entry has
    # carried it since a `create_task` replaced another session's live root with nothing able to say
    # what the original had been — but this row did not list it, so the one reader the log exists for
    # could not see the one thing a revision changes.
    spec: str | None = None
    by_system: bool = False  # the system made this issuer move; `source` is who it signed as (§10.1, §10.2, Thm 11)
    via: str | None = None   # the credential `source` signed through: `session`, a token's id, `default`
    bound: str | None = None  # a TIMEOUT's bound that fired: `deadline` or `state:<S>` (§12.2)

class AuditDigestRowOut(BaseModel):
    """A row of `/api/audit?digest=1`: the fields the page's first frame reads, and `pos`, its place in the whole log."""
    pos: int
    timestamp: str
    task_id: str
    signal: str
    source: str | None
    failed_criteria: list[str]
    old_state: str | None
    new_state: str | None

class SuggestCriteriaRequest(BaseModel):
    description: str

class SuggestCriteriaResponse(BaseModel):
    criteria: list[CriteriaIn]


# === Converters (read-side: domain → typed response) ===

def audit_to_out(e: AuditEntry) -> AuditEntryOut:
    """One log entry as the door serves it, `ts` renamed to `timestamp`: the storage spelling and
    the wire spelling are different vocabularies, and a reader looking for `ts` here found nothing
    and reported the time as missing (HTTP door, 2026-09-02)."""
    return AuditEntryOut(
        timestamp=e.timestamp.isoformat(), task_id=e.task_id,
        signal=e.signal.name,
        old_state=e.old_state.name if e.old_state else None,
        new_state=e.new_state.name if e.new_state else None,
        effects=list(e.effects), rejected=e.rejected, error=e.error,
        source=e.source, reason=e.reason, justification=e.justification,
        result=e.result, failed_criteria=list(e.failed_criteria), action=e.action,
        in_flight=e.in_flight, spec=e.spec, by_system=e.by_system, via=e.via, bound=e.bound,
    )


def audit_digest(log: list[AuditEntry]) -> list[dict]:
    """The rows of the log the page's first frame reads, in one pass (gfso/web/js/run.js `rounds`, `inWork`; state.js
    `stateWord`): every accepted DELIVER/PASS/FAIL, each node's last accepted state entry, and its first offer again from a
    state other than IDLE — so the page's readings over them equal its readings over the whole log, at a size that follows
    nodes × rounds. "Last" is the page's order: the stamp to the millisecond it parses, then the place in the log. Each row
    `AuditDigestRowOut`'s fields as plain values: built and checked as models, 0.5 MB of them cost the read 40 of its 60 ms."""
    keep, last, again = set(), {}, {}
    ms = lambda i: (log[i].timestamp.replace(microsecond=log[i].timestamp.microsecond // 1000 * 1000), i)
    for i, e in enumerate(log):
        if e.rejected:
            continue
        if e.signal in (Signal.DELIVER, Signal.PASS, Signal.FAIL):
            keep.add(i)
        if e.new_state:
            if e.task_id not in last or ms(i) > ms(last[e.task_id]):
                last[e.task_id] = i
            if e.new_state == State.OFFERED and e.old_state and e.old_state != State.IDLE:
                again.setdefault(e.task_id, i)
    return [dict(
        pos=i, timestamp=(e := log[i]).timestamp.isoformat(), task_id=str(e.task_id), signal=e.signal.name,
        source=None if e.source is None else str(e.source), failed_criteria=list(e.failed_criteria),
        old_state=e.old_state.name if e.old_state else None,
        new_state=e.new_state.name if e.new_state else None) for i in sorted(keep | {*last.values(), *again.values()})]
