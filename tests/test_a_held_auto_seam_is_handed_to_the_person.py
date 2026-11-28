"""Under AUTO the root's issuer is the system party (§10.4), and the hold an observed find outside the criteria puts on
a seam's PASS (N3) exempted it: the machine has no answering move. Measured: the validator's outside reader named a
defect no criterion covers, the system's run observed it, and the system signed the auto root DONE with the defect
beside it — the place the kit's critic stops the hand-off.

The hand-over (VALIDATOR_AS_CRITIC.md N8′): the system's PASS so held is not sent; that delivery's signature becomes
the person's over the system party — one record per node and generation, read by who makes the issuer's moves
(`Engine.issuer_kind`), the mode's lock (`mode_holder`), whose word the move needs (`persons_node`) and the clock
(`project_state_bound`). No stop of the run: the first build folded the question into the run's one stop record, and
the person's CANCEL left the run stopped for good, a limit's stop over it lost its lift (critic, wip/n8).

CONTROL (each run, each red): return None from `issuer._hand_over` → the first test; drop `handed_over` from
`issuer_kind` → the escalation test; from `mode_holder` → the answer test; from `persons_node` → the his-words test;
from `project_state_bound` → the bound test; drop `issuer != SYSTEM` from `outside_holding` → the first three; drop
`_await_the_outside_run`'s call → the being-observed tests.
"""
from __future__ import annotations

import threading
import time

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.config import PERSON_BOUNDS, SYSTEM
from gfso.core.graph.model import handed_over, project_state_bound
from gfso.core.types import Mode, Signal, SignalData, State, TaskId
from gfso.engine.validation import persons_node
from gfso.engine.verdicts import BEING_OBSERVED, OUTSIDE_RUN, READ_NOT_OBSERVED
from gfso.validate import auto_validate
from tests.support import REGISTER, criterion, instrument_passes
from tests.test_delegate import _agents
from tests.test_the_mode_decides_who_holds_what import _engine

ROOT = TaskId("root")
FIND = "a tar.gz is counted as .gz"
SEEN = "observed: `./count x.tar.gz` printed «.gz 1»"
WHY = "the goal counts by last suffix; a .tar.gz read as .gz is what was asked"
SAID = "подписываю: tar.gz как .gz — это то, что я просил"
ROLES = (("exec-1", "llm-executor"), ("exec-2", "llm-executor"), ("val-1", "llm-validator"))


@pytest.fixture(autouse=True)
def _no_gate(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    monkeypatch.delenv("GFSO_VALIDATE_INTERNAL", raising=False)


def _validated(tmp_path, outside=True, settles=None):
    """An auto root, a second goal beside it, the root delivered and checked by the instrument — its outside row, where
    `outside`, observed by the system's run, or, where `settles`, still being observed by a live outside run that
    settles it so a moment after the system's validation began — and that validation run over it: (engine, outcome)."""
    e = _engine(Mode.AUTO)
    for goal in ("root", "other"):
        T.TOOLS["create_task"](e, goal, {"description": goal, "criteria": [criterion("g", "G holds")],
                                         "accepted_risks": REGISTER})
    e.wait_idle()
    assert str(e.graph.issuer_of(ROOT)) == SYSTEM
    T.signal(e, "root", "ACCEPT", "exec-1")
    T.signal(e, "root", "DELIVER", "exec-1", result="count written")
    e.wait_idle()
    e._graph.authorized_validators = {"val-1"}
    instrument_passes(e, ROOT, validator="val-1", tools_used={"Bash": 1},
                      outside=[{"what": FIND, "evidence": "ran it", "row": 0}] if outside else ())
    if outside:
        e.see_outside(ROOT, {0: SEEN if settles is None else BEING_OBSERVED})
    if settles is not None:
        def _run():
            time.sleep(0.5)
            e.see_outside(ROOT, {0: settles})
        threading.Thread(target=_run, name=f"{OUTSIDE_RUN}root", daemon=True).start()
    out = auto_validate(e, ROOT, _agents(tmp_path, *ROLES))
    e.wait_idle()
    return e, out


def _root(e):
    return e.graph.get_task(ROOT)


def test_the_system_does_not_sign_a_held_auto_root_and_hands_it_to_the_person(tmp_path):
    e, out = _validated(tmp_path)
    assert out == "rejected" and e.graph.get_state(ROOT) == State.VALIDATING, out
    rec = handed_over(e.graph, _root(e))
    assert rec and rec["rows"] == [FIND] and "justification" in rec["why"] and "cancel" in rec["why"], rec
    assert e.stops.paused() is None, "the hand-over stopped the run"
    assert e.issuer_kind(ROOT) == "person" and not e.validated_by_instrument(ROOT)
    e.stop()


def test_the_handed_verdict_waits_on_the_persons_scale(tmp_path):
    e, _ = _validated(tmp_path)
    assert project_state_bound(e.graph, "VALIDATING", _root(e)) == PERSON_BOUNDS["VALIDATING"]
    e.stop()


def test_the_handed_move_is_the_persons_own_word_not_his_agents(tmp_path):
    e, _ = _validated(tmp_path)
    assert persons_node(e.graph, _root(e))
    r = TL.TOOLS["signal"](e, "root", "PASS", "user", justification=WHY)
    assert not r.get("accepted"), "his agent signed over the find in its own words"
    e.stop()


def test_the_persons_answer_on_the_handed_node_is_admitted_and_closes_it(tmp_path):
    e, _ = _validated(tmp_path)
    r = TL.TOOLS["signal"](e, "root", "PASS", "user", user_said=SAID)
    assert not r.get("accepted") and FIND in str(r) and "AUTO" not in str(r.get("error")), r
    r = TL.TOOLS["signal"](e, "root", "PASS", "user", justification=WHY, user_said=SAID)
    assert r.get("accepted"), r
    assert e.graph.get_state(ROOT) == State.DONE and handed_over(e.graph, _root(e)) is None
    e.stop()


def test_the_persons_door_stays_locked_on_the_runs_other_nodes(tmp_path):
    e, _ = _validated(tmp_path)
    assert e.mode_holder("root", "issuer") is None and e.mode_holder("other", "issuer") is not None
    out = TL.TOOLS["signal"](e, "other", "CANCEL", "user", reason="I changed my mind")
    assert out.get("error") and "AUTO" in out["error"], out
    e.stop()


def test_his_cancel_closes_it_and_leaves_no_stop(tmp_path):
    """F1 of the first build: his CANCEL of the handed node left the run's stop standing for good."""
    e, _ = _validated(tmp_path)
    r = TL.TOOLS["signal"](e, "root", "CANCEL", "user", reason="not what I need", user_said="отмени")
    assert r.get("accepted"), r
    assert e.graph.get_state(ROOT) in (State.CANCELLING, State.ABANDONED) and e.stops.paused() is None
    e.stop()


def test_a_system_stop_over_it_lifts_by_its_own_record_and_the_question_stands(tmp_path):
    """F2 of the first build: a limit's stop made over the hand-over took its record, and nothing lifted it."""
    e, _ = _validated(tmp_path)
    e.stops.stop_for_the_limit("the validator", time.time() - 120)
    e.stops.lift_the_system_stop(time.time())
    assert e.stops.paused() is None and handed_over(e.graph, _root(e))
    e.stop()


def test_a_lapse_hands_his_decision_up_and_the_system_makes_no_move_there(tmp_path):
    """§12.10: a re-ASSIGN never answers an open question — the system re-presenting the lapsed delivery would drop it."""
    e, _ = _validated(tmp_path)
    a = _root(e)
    e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=ROOT, visit=(a.state, a.state_entered_at)))
    e.wait_idle()
    t = _root(e)
    assert t.state == State.ESCALATED and handed_over(e.graph, t), t.state
    assert e.issuer_kind(ROOT) == "person" and e.mode_holder("root", "issuer") is None
    assert project_state_bound(e.graph, "ESCALATED", t) == PERSON_BOUNDS["ESCALATED"]
    e.stop()


def test_with_no_holding_row_the_system_signs_as_before(tmp_path):
    e, out = _validated(tmp_path, outside=False)
    assert out == "pass" and e.graph.get_state(ROOT) == State.DONE, out
    assert e.mode_holder("other", "issuer") is not None
    e.stop()


@pytest.mark.parametrize("settles", [SEEN, f"{READ_NOT_OBSERVED}: `./count x.tar.gz` printed «.tgz 1»"])
def test_a_row_still_being_observed_is_decided_on_what_the_run_saw(tmp_path, settles):
    """The system signs right after the record, its outside run still going: the PASS waits for that run, then hands
    over what it observed — or, nothing observed, signs."""
    e, out = _validated(tmp_path, settles=settles)
    if settles == SEEN:
        assert out == "rejected" and handed_over(e.graph, _root(e)), out
    else:
        assert out == "pass" and e.graph.get_state(ROOT) == State.DONE, out
    e.stop()
