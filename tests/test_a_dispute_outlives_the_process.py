"""An executor's dispute raised where CHALLENGE is inadmissible outlives the process that heard it.

v4.1 admits CHALLENGE from OFFERED, EXECUTING and REWORKING (§12.4). An executor that disputes its contract from any
other state — its delivery already in VALIDATING, the node BLOCKED — sends a CHALLENGE the FSM refuses; the refusal is
on the append-only log with its reason and its signer (Inv-7), and the frontier hands the dispute to the ISSUER, the
party who can change a contract. That hand-off was read from the engine's memory, so a restart lost the dispute and the
issuer's step with it (§11.1: one log; Thm 11: every decision has a record).

What is pinned: the dispute is read back off the log by a new engine over the same storage. A dispute is the executor's
report (§11.3): open from his CHALLENGE refused where CHALLENGE is inadmissible, until the issuer's answering act (a new
version, a CANCEL, a terminal state) or the executor's own first accepted act where CHALLENGE was his channel — a
CHALLENGE there carries it with its two answers (§12.4, §16.12), a DELIVER or BLOCK withdraws it. Refused in CHALLENGED
it is none: the standing CHALLENGE carries it. Every text on the path names the three states v4.1 admits it from.

CONTROLS (each goes red): `contested_reason` read from a dict the dispatcher fills (the restart case); the executor
filter dropped (`..._of_another_party_...`); the refused-state filter dropped (`..._refused_where_it_is_admitted_...`,
`..._while_one_stands_...`); a new version not settling (revise); any accepted entry settling, or none of the
executor's (`..._reworking_...`, `..._resolved_block_...`); terminal states not settling (`[pass]`); the session's mark
dropped (`..._older_dispute`)."""
from __future__ import annotations

import json
from datetime import datetime

import pytest

import gfso.tools as T
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from gfso.delegate import session_mark, session_moved_nothing
from gfso.engine.audit import AuditEntry
from gfso.packets import executor_packet
from gfso.reports import report_into_signals
from tests.support import criterion, make_engine, REGISTER

WHY = "criterion g contradicts the goal's own scope"
N, ISSUER = TaskId("n"), "boss"


class _NoCalls:
    calls: list = []


def _engine(db):
    e = make_engine(SqliteStorage(str(db)), validate_signals=True, state_timeout=0)
    e.start()
    return e


def _ok(out):
    assert "error" not in (out or {}), out


def _to(db, where: str):
    """A node issued by `boss` to `worker`, moved to `where` (EXECUTING, VALIDATING or BLOCKED)."""
    e = _engine(db)
    e.record_root_issuer(N, AgentId(ISSUER))
    _ok(T.create_task(e, "n", {"description": "the work", "accepted_risks": REGISTER,
                               "criteria": [criterion("g", "G holds")]}, assignee="worker", agent=ISSUER))
    _ok(T.signal(e, "n", "ACCEPT", "worker"))
    if where == "VALIDATING":
        _ok(T.signal(e, "n", "DELIVER", "worker", result="out"))
    elif where == "BLOCKED":
        _ok(T.signal(e, "n", "BLOCK", "worker", reason="a tool is missing"))
    e.wait_idle()
    assert e.graph.get_state(N).name == where and str(e.graph.issuer_of(N)) == ISSUER
    return e


def _disputed(db, where: str, said=lambda _s: None):
    """…whose executor then disputes its contract there, through the executor's report."""
    e = _to(db, where)
    report_into_signals(e, N, "worker", e.graph.get_task(N), {"status": "challenge", "reason": WHY},
                        "challenge", _NoCalls(), said)
    e.wait_idle()
    assert e.graph.get_state(N).name == where, "an inadmissible CHALLENGE moves nothing"
    return e


def _shown(e) -> bool:
    """Does the issuer read the dispute — on the record and in the step the frontier hands out?"""
    return e.parking.contested_reason(N) == WHY and WHY in json.dumps(T.next_steps(e))


def _settled(e) -> bool:
    return e.parking.contested_reason(N) is None and WHY not in json.dumps(T.next_steps(e))


def _restarted(e, db):
    e.stop()
    return _engine(db)


@pytest.mark.parametrize("where", ["VALIDATING", "BLOCKED"])
def test_the_issuer_still_sees_it_after_a_restart(tmp_path, where):
    db = tmp_path / "g.db"
    e = _disputed(db, where)
    assert _shown(e)
    e = _restarted(e, db)
    try:
        assert _shown(e), f"a dispute raised in {where} was lost with the process that heard it"
        assert e.parking.with_the_issuer(N) == WHY, "where CHALLENGE is not admitted the dispute is the issuer's alone"
    finally:
        e.stop()


@pytest.mark.parametrize("act", ["revise", "reassign", "cancel", "pass"])
def test_the_issuers_act_or_the_nodes_end_settles_it(tmp_path, act):
    db = tmp_path / "g.db"
    e = _restarted(_disputed(db, "VALIDATING"), db)
    try:
        if act == "pass":
            _ok(T.record_verdict(e, "n", "PASS", reviewer=ISSUER, observed={"g": {"note": "ran the pinned check", "ran": ["check g"]}}))
        _ok(T.revise(e, "n", {"description": "the work, re-scoped", "accepted_risks": REGISTER,
                              "criteria": [criterion("g2", "G as scoped")]}, agent=ISSUER, reason="spec_defect")
            if act == "revise" else T.reassign(e, "n", "worker-2", agent=ISSUER) if act == "reassign"
            else T.signal(e, "n", act.upper(), ISSUER, reason="the dispute holds"))
        e.wait_idle()
        assert e.graph.get_state(N).name != "VALIDATING"
        assert _settled(e)
        e = _restarted(e, db)
        assert e.parking.contested_reason(N) is None, "a settled dispute came back after a restart"
    finally:
        e.stop()


@pytest.mark.parametrize("act", ["CHALLENGE", "DELIVER"])
def test_back_in_reworking_it_stays_open_until_its_executors_first_act_there(tmp_path, act):
    """A FAIL returns the node to REWORKING, where CHALLENGE is admitted: that alone settles nothing — the executor's
    packet asks him to raise it there, the node is not kept from him, and his first act there carries it (a CHALLENGE,
    now with its two answers) or withdraws it (a DELIVER: he had the channel and met the criteria instead)."""
    db = tmp_path / "g.db"
    e = _restarted(_disputed(db, "VALIDATING"), db)
    try:
        _ok(T.signal(e, "n", "FAIL", ISSUER, reason="g does not hold", failed_criteria=["g"]))
        e.wait_idle()
        assert e.graph.get_state(N) == State.REWORKING
        assert _shown(e), "entering a state that admits CHALLENGE settled an unanswered dispute"
        assert e.parking.with_the_issuer(N) is None, "an open dispute kept the node from its executor"
        packet = executor_packet(e, e.graph.get_task(N), None)
        assert WHY in packet and "raise it now as a CHALLENGE" in packet, packet
        assert "nothing will move" not in json.dumps(T.next_steps(e)), "the executor moves it, and is asked to"
        _ok(T.signal(e, "n", act, "worker", reason=WHY, result="out, reworked"))
        e.wait_idle()
        if act == "CHALLENGE":
            assert e.graph.get_state(N) == State.CHALLENGED and e.challenge_reason(N) == WHY
        else:
            assert e.graph.get_state(N) == State.VALIDATING
        # …a CHALLENGE's reason is then the standing challenge's, which the issuer's step shows as such
        assert e.parking.contested_reason(N) is None and (act == "CHALLENGE" or _settled(e)), (
            f"the executor's {act} in REWORKING left the dispute open")
    finally:
        e.stop()


def test_a_resolved_block_leaves_it_open_until_the_executor_raises_it(tmp_path):
    db = tmp_path / "g.db"
    e = _restarted(_disputed(db, "BLOCKED"), db)
    try:
        _ok(T.signal(e, "n", "RESOLVE_BLOCK", ISSUER, reason="the tool is there now"))
        e.wait_idle()
        assert e.graph.get_state(N) == State.EXECUTING
        assert _shown(e) and WHY in executor_packet(e, e.graph.get_task(N), None)
        _ok(T.signal(e, "n", "CHALLENGE", "worker", reason=WHY))
        e.wait_idle()
        assert e.graph.get_state(N) == State.CHALLENGED and e.parking.contested_reason(N) is None
    finally:
        e.stop()


def test_a_challenge_of_another_party_is_no_executors_dispute(tmp_path):
    e = _to(tmp_path / "g.db", "VALIDATING")
    try:
        T.signal(e, "n", "CHALLENGE", ISSUER, reason=WHY)
        e.wait_idle()
        assert [a for a in e.audit_log(N) if a.signal == Signal.CHALLENGE and a.rejected], "the refusal is on the log"
        assert e.parking.contested_reason(N) is None
    finally:
        e.stop()


def test_a_challenge_refused_where_it_is_admitted_is_no_such_dispute(tmp_path):
    """Refused in a state that admits CHALLENGE, it was refused for something else, which its refusal names."""
    e = _to(tmp_path / "g.db", "EXECUTING")
    try:
        # the row as the loop writes a guard's refusal: signer, reason, the state it was sent from
        e.graph.audit.record(AuditEntry(timestamp=datetime.now(), task_id=N, signal=Signal.CHALLENGE,
                                   old_state=State.EXECUTING, new_state=None, effects=(), rejected=True,
                                   error="a guard refused it", source=AgentId("worker"), reason=WHY))
        assert e.parking.contested_reason(N) is None
    finally:
        e.stop()


@pytest.mark.parametrize("where", ["VALIDATING", "BLOCKED"])
def test_every_text_on_the_path_names_the_three_states(tmp_path, where):
    """What the dispatcher says, what the issuer's step says, and the refusal an executor reads at the tool door."""
    said: list[str] = []
    e = _disputed(tmp_path / "g.db", where, said.append)
    try:
        texts = (" ".join(said), json.dumps(T.next_steps(e)), T.signal(e, "n", "CHALLENGE", "worker", reason=WHY)["error"])
    finally:
        e.stop()
    for text in texts:
        assert "OFFERED, EXECUTING and REWORKING" in text, text


def test_a_challenge_refused_while_one_stands_is_carried_by_it(tmp_path):
    """In CHALLENGED the standing CHALLENGE carries the dispute and REJECT_CHALLENGE answers it: a second one refused
    there is no dispute of its own."""
    e = _to(tmp_path / "g.db", "EXECUTING")
    try:
        _ok(T.signal(e, "n", "CHALLENGE", "worker", reason="the first ground"))
        e.wait_idle()
        T.signal(e, "n", "CHALLENGE", "worker", reason=WHY)
        e.wait_idle()
        assert e.graph.get_state(N) == State.CHALLENGED
        assert [a for a in e.audit_log(N) if a.rejected and a.reason == WHY], "the refusal is on the log"
        assert e.parking.contested_reason(N) is None
    finally:
        e.stop()


@pytest.mark.parametrize("where, said", [("BLOCKED", "Your RESOLVE_BLOCK returns it to its executor"),
                                         ("VALIDATING", "Its validation moves the node meanwhile")])
def test_the_issuers_step_says_what_moves_the_node_meanwhile(tmp_path, where, said):
    """Neither wait is held on the dispute: BLOCKED's in-contract exit is the issuer's RESOLVE_BLOCK, VALIDATING's the
    validation — only ESCALATED, where the issuer's decision is the one move, is said as «nothing will move»."""
    e = _disputed(tmp_path / "g.db", where)
    try:
        step = json.dumps(T.next_steps(e))
        assert said in step and "nothing will move" not in step, step
    finally:
        e.stop()


def test_a_session_that_did_nothing_is_not_hidden_by_an_older_dispute(tmp_path):
    """The scope's retry-then-park asks whether the session moved anything: a dispute refused during it is its issuer's
    (no round to give back), one standing from before it is none of its doing (Inv-8)."""
    e = _disputed(tmp_path / "g.db", "VALIDATING")
    try:
        members = [e.graph.get_task(N)]
        assert session_moved_nothing(e, session_mark(e, members)), "a stale dispute hid a session that did nothing"
        mark = session_mark(e, members)
        T.signal(e, "n", "CHALLENGE", "worker", reason=WHY)
        e.wait_idle()
        assert not session_moved_nothing(e, mark), "a dispute the session raised was read as a session that did nothing"
        mark = session_mark(e, members)
        _ok(T.signal(e, "n", "FAIL", ISSUER, reason="g does not hold", failed_criteria=["g"]))
        e.wait_idle()
        assert not session_moved_nothing(e, mark)
    finally:
        e.stop()


def test_a_challenge_refused_after_the_end_is_no_dispute(tmp_path):
    """A CANCEL answers the dispute; a CHALLENGE refused in CANCELLING after it disputes no contract left (§12.6)."""
    e = _disputed(tmp_path / "g.db", "VALIDATING")
    try:
        _ok(T.signal(e, "n", "CANCEL", ISSUER, reason="the dispute holds"))
        e.wait_idle()
        T.signal(e, "n", "CHALLENGE", "worker", reason=WHY)
        e.wait_idle()
        assert e.parking.contested_reason(N) is None and e.parking.with_the_issuer(N) is None
    finally:
        e.stop()


def test_another_partys_move_from_reworking_withdraws_nothing(tmp_path):
    """Only the EXECUTOR's own first act where CHALLENGE was his channel carries or withdraws his dispute: the clock's
    TIMEOUT out of REWORKING is no act of his (§12.2), and the dispute stays before the issuer in ESCALATED."""
    db = tmp_path / "g.db"
    e = _restarted(_disputed(db, "VALIDATING"), db)
    try:
        _ok(T.signal(e, "n", "FAIL", ISSUER, reason="g does not hold", failed_criteria=["g"]))
        e.wait_idle()
        t = e.graph.get_task(N)
        e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=t.id, visit=(t.state, t.state_entered_at)))
        e.wait_idle()
        assert e.graph.get_state(N) == State.ESCALATED
        assert _shown(e) and e.parking.with_the_issuer(N) == WHY, "the clock's move withdrew the executor's dispute"
        assert "nothing will move until you settle it" in json.dumps(T.next_steps(e))
    finally:
        e.stop()
