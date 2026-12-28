"""A NODE A SESSION PERFORMED IN ITS HOLDER'S NAME IS SIGNED BY THE HOLDER (§10.2, §10.3): the session reports, its
self-check stands on the record as the executor's word, and the node waits in VALIDATING, whose move is its issuer's
(§12.13) — here the holder, asked before a PASS over no external check exactly as over a delivery of its own chat."""
from __future__ import annotations

from pathlib import Path

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.config import CALLER, STANDING
from gfso.core.types import Signal, State, TaskId
from gfso.roster import publish_the_workforce
from tests.support import instrument_passes, signalled
from tests.test_a_holder_dispatches_its_work import _LLM, _dispatcher, _pass, _project, _state
from tests.test_how_a_node_is_worked_is_its_accepts import _two_parts

NODE = "root.b"


def _performed(tmp_path, staffed: bool):
    """`root.b`, its holder's own part, consented to with `perform=` and delivered by that executor's session."""
    e, agents = _project(tmp_path, hands=None)
    if not staffed:
        agents.unregister("val-1")
        publish_the_workforce(e, agents.list())
    _two_parts(e)
    assert TL.TOOLS["signal"](e, NODE, "ACCEPT", "user", perform="exec-1").get("accepted")
    _pass(e, _dispatcher(e, agents, [], _LLM()))
    signed = [x for x in e._audit.get_entries() if x.task_id == TaskId(NODE) and not x.rejected]
    assert Signal.DELIVER in {x.signal for x in signed}, "the session delivered nothing"
    return e, {x.signal for x in signed}


def _signs(e, **kw):
    token = CALLER.set(STANDING)
    try:
        return TL.TOOLS["signal"](e, NODE, "PASS", **kw)
    finally:
        CALLER.reset(token)


@pytest.mark.parametrize("staffed", [False, True])
def test_the_sessions_report_settles_nothing_and_the_holder_is_asked(tmp_path, staffed):
    """With a validator registered and none chosen for the node, as with none. CONTROL: `holder_signs` unread in
    `_settle_internal` — DONE with no act of the holder."""
    e, signals = _performed(tmp_path, staffed)
    assert _state(e, NODE) == State.VALIDATING and Signal.PASS not in signals, signals
    rec = e.current_exec_verdict(TaskId(NODE))
    assert (rec["validator"], rec["performed_by"], rec["verdict"]) == ("user", "exec-1", "PASS"), rec
    assert "SELF-REPORTED by exec-1's session in the name of user" in rec["per_criterion"][0]["evidence"], rec
    step = next(s for s in TL.TOOLS["next_steps"](e, actor="user")["steps"] if s["task_id"] == NODE)
    assert step["mine"] and step["directive"].startswith("SIGN THE VERDICT") and "exec-1's unattended session" in step["directive"], step
    out = _signs(e, confirm=True)      # …before it is asked, a `confirm` answers nothing
    assert out.get("confirm_needed") and ("the only check of root.b is the unattended session's own (exec-1); its code "
                                          "has not been run by anyone else") in out["reminder"], out
    assert _state(e, NODE) == State.VALIDATING
    assert _signs(e, confirm=True).get("accepted")
    e.wait_idle()
    assert _state(e, NODE) == State.DONE


def test_over_an_instruments_record_the_holders_pass_is_not_asked_twice(tmp_path):
    e, _ = _performed(tmp_path, staffed=True)
    assert _state(e, NODE) == State.VALIDATING
    instrument_passes(e, TaskId(NODE), validator="val-1")
    assert _signs(e).get("accepted")
    e.wait_idle()
    assert _state(e, NODE) == State.DONE


def test_a_delivery_by_the_holders_own_hand_is_not_the_sessions(tmp_path):
    """The hands chosen, the holder delivers in its chat: the check on the record is its own. CONTROL: the hands read
    without asking whether a session made the move — named the session's."""
    e, _ = _project(tmp_path, hands=None)
    _two_parts(e)
    assert TL.TOOLS["signal"](e, NODE, "ACCEPT", "user", perform="exec-1").get("accepted")
    assert T.signal(e, NODE, "DELIVER", "user", result="written, ran it: root.b holds",
                    self_validation="PASS").get("accepted")
    e.wait_idle()
    assert "performed_by" not in e.current_exec_verdict(TaskId(NODE))
    assert "no external check was made of root.b" in _signs(e)["reminder"]


class _Says(_LLM):
    """A session whose own check of its delivery says `said`."""

    def __init__(self, said):
        super().__init__()
        self.said = said

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        self.calls.append({"duration_ms": 1, "output_tokens": 1})
        return signalled(self, {"status": "delivered", "summary": "written, ran it: b does not hold",
                                "self_validation": self.said})


def test_a_session_that_failed_its_own_delivery_is_shown_failed(tmp_path):
    """CONTROL: the step reading the named criteria alone, which a one-word FAIL has none of — "PASS … then signal PASS";
    the reminder silent on it — it offers to sign over the FAIL."""
    e, agents = _project(tmp_path, hands=None)
    _two_parts(e)
    assert TL.TOOLS["signal"](e, NODE, "ACCEPT", "user", perform="exec-1").get("accepted")
    _pass(e, _dispatcher(e, agents, [], _Says("FAIL")))
    assert e.current_exec_verdict(TaskId(NODE))["verdict"] == "FAIL"
    step = next(s for s in TL.TOOLS["next_steps"](e, actor="user")["steps"] if s["task_id"] == NODE)
    assert "session — FAIL" in step["directive"] and "PASS" not in step["directive"], step["directive"]
    assert step["call"]["signal"] == "FAIL", step["call"]
    said = _signs(e, confirm=True)["reminder"]
    assert "says FAIL" in said and "confirm=true" not in said, said


class _Writes(_LLM):
    """A session that hands in another tree each round."""

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        Path(cwd, "b.txt").write_text(f"round {len(self.calls)}")
        return super().run_agent(system, user, allowed_tools, cwd, timeout)


def test_a_delivery_reworked_is_asked_anew(tmp_path):
    """What he was asked of the last delivery answers nothing of this one. CONTROL: the question kept by the node alone —
    a `confirm` after the rework signs it unasked."""
    e, agents = _project(tmp_path, hands=None)
    _two_parts(e)
    assert TL.TOOLS["signal"](e, NODE, "ACCEPT", "user", perform="exec-1").get("accepted")
    d = _dispatcher(e, agents, [], _Writes())
    _pass(e, d)
    assert _signs(e).get("confirm_needed")
    assert TL.TOOLS["signal"](e, NODE, "FAIL", "user", failed_criteria=["b"], reason="ran it: exit 1").get("accepted")
    _pass(e, d)
    assert _state(e, NODE) == State.VALIDATING
    assert _signs(e, confirm=True).get("confirm_needed") and _state(e, NODE) == State.VALIDATING
