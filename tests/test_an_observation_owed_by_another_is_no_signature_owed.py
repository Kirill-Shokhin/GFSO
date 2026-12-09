"""A verdict waiting on an observation only another party can make is not asked of its issuer.

VALIDATING's owner is the issuer, his moves PASS and FAIL (Inv-8, §12.13), and no state leaves its owner only
dishonest moves (Inv-4's reading, clause 3, §12.9). Where his delivery's check left a clause undecided (⊥, §2.3) and he
has carried the observation it waits on up as a BLOCK of his own on the node above (§11.3), a PASS would sign what
nobody observed and a FAIL what nobody refuted: the honest move is the wait, bounded by VALIDATING's clock (§12.2) and
answered by the BLOCK's owner. So the frontier names that wait and whose move it is, never a signature; the stop hook,
reading the frontier, holds no one on it. Without the BLOCK, without the ⊥, or under a BLOCK whose words do not name
the node (`carried_up`), the signature stays his step (§10.3, §11.3).

CONTROLS (run): `Engine.owed_above` returning None — (a), (b), (f), (i) and (j) go red; its ⊥ condition dropped —
(c) does; its BLOCK condition dropped — (d) does; `names` out of `Engine.named_above` — (h) does; the visit's order put
back into it (`carried_up`) — (i) and (j) do; another's PASS not excluded — (g) does; the ⊥ note dropped from the
signature step — (e) does.
"""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso import hold as H
from gfso.core.types import Signal, SignalData, State, TaskId
from tests.support import criterion, instrument_passes
from tests.test_the_mode_decides_who_holds_what import _admit, _engine, _kid

W = TaskId("r.w")
UNOBSERVED = "a signal is answered in under 1 s: unobserved — only the person's own move shows it"


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def _delivered(bottom: bool = True, block: bool = True, about=str(W), before: bool = False):
    """The person's goal `r`, held by `me`; its internal part `r.w` (issuer = executor = `me`) delivered with a
    self-check PASS; then, as asked, an instrument's ⊥ on that delivery and `me`'s BLOCK on `r` naming the
    observation."""
    e = _engine()
    T.TOOLS["create_task"](e, "r", {"description": "the goal", "criteria": [criterion("g", "G holds")]}, assignee="me")
    e.wait_idle()
    assert T.signal(e, "r", "ACCEPT", "me")["accepted"]
    _admit(e, "r", {**_kid(str(W), ["g"], criterion("w1", "a signal is answered in under 1 s")), "assignee": "me"})
    assert T.signal(e, str(W), "ACCEPT", "me")["accepted"]
    if before:
        assert T.signal(e, "r", "BLOCK", "me", reason=f"{W}: «a signal is answered in under 1 s» cannot be observed "
                                                       f"without you")["accepted"]
        return e
    out = T.signal(e, str(W), "DELIVER", "me", self_validation="PASS",
                   result="ran the measure: a signal answered in 420 ms over three moves on a copy")
    assert out["state"] == "VALIDATING", out
    if bottom:
        e.record_rejected_report(W, "1 clause unobserved", per_criterion=[
            {"criterion": "w1", "verdict": "undecidable", "evidence": UNOBSERVED, "observations": [],
             "divergences": []}])
    if block:
        assert T.signal(e, "r", "BLOCK", "me", reason=f"«a signal is answered in under 1 s» on {about} cannot be "
                                                       f"observed without you")["accepted"]
    e.wait_idle()
    return e


def _frontier(e):
    return T._mark_mine(e, e.next_steps(), me="me")


def _steps_on_w(e):
    return [s for s in _frontier(e).get("steps") or () if s.get("task_id") == str(W)]


def test_a_the_issuer_is_not_asked_to_sign_and_the_stop_hook_holds_no_one_on_it():
    e = _delivered()
    assert e.graph.get_state(W).name == "VALIDATING" and e.graph.get_state(TaskId("r")).name == "BLOCKED"
    assert _steps_on_w(e) == [], _steps_on_w(e)
    assert not [s for s in H.own_moves(_frontier(e)) if s.get("task_id") == str(W)]


def test_b_the_wait_is_named_with_its_block_and_whose_move_it_is():
    e = _delivered()
    waits = [w for w in _frontier(e).get("waiting") or () if w.get("task_id") == str(W)]
    assert len(waits) == 1, _frontier(e)
    w = waits[0]
    assert w["kind"] == "blocker" and w["waits_on"] == ["r"], w
    assert "user" in w["why"] and "⊥" in w["why"] and "r" in w["opens_with"], w


def test_c_without_the_bottom_the_self_check_is_still_signed():
    """A BLOCK above about something else holds no signature where the delivery's check decided every clause."""
    steps = _steps_on_w(_delivered(bottom=False))
    assert steps and steps[0]["directive"].startswith("SIGN THE VERDICT"), steps


def test_d_without_the_block_the_signature_stays_his_step():
    steps = _steps_on_w(_delivered(block=False))
    assert steps and steps[0]["directive"].startswith("SIGN THE VERDICT"), steps


def test_h_a_block_above_that_names_another_node_leaves_the_signature():
    """Only a BLOCK whose words name the node carries its wait (`carried_up`): one about something else holds
    nothing."""
    steps = _steps_on_w(_delivered(about="the deck's sum"))
    assert steps and steps[0]["directive"].startswith("SIGN THE VERDICT"), steps


def test_e_the_signature_over_a_self_check_names_the_bottom_beside_it():
    """The self-check is the record the verdict may read (§11.3); an instrument's ⊥ on the same delivery is no verdict
    and does not displace it (§12.2) — but the step says it stands, never «PASS» alone."""
    d = _steps_on_w(_delivered(block=False))[0]["directive"]
    assert "⊥" in d and "w1" in d, d
    assert "⊥" not in _steps_on_w(_delivered(bottom=False, block=False))[0]["directive"]


def test_g_an_observation_made_by_another_is_signed_as_ever():
    """The observation made — another's PASS on the record after the ⊥ — the clause is decided, and his signature is the
    step again though the BLOCK still stands."""
    e = _delivered()
    instrument_passes(e, W)
    steps = _steps_on_w(e)
    assert steps and steps[0]["directive"].startswith("SIGN THE VERDICT"), steps


def test_f_the_issuers_undecided_record_stays_undecided():
    """Criterion 2: his report leaving the clause unobserved stays ⊥ on the record — neither a PASS nor a FAIL."""
    e = _delivered()
    rec = e.refused_report_for_this_delivery(W)
    assert rec and rec["refusals"] == 1 and e.graph.get_state(W).name == "VALIDATING"
    assert not [s for s in _frontier(e).get("steps") or () if s.get("task_id") == str(W)]


def _redelivered_bottom(e):
    """`r.w` delivered again with a self-check PASS, and the same clause left ⊥ on that delivery."""
    assert T.signal(e, str(W), "DELIVER", "me", self_validation="PASS",
                    result="ran the measure: a signal answered in 420 ms over three moves on a copy")["accepted"]
    e.record_rejected_report(W, "1 clause unobserved", per_criterion=[
        {"criterion": "w1", "verdict": "undecidable", "evidence": UNOBSERVED, "observations": [],
         "divergences": []}])
    e.wait_idle()


def test_i_a_block_standing_from_an_earlier_visit_still_carries_the_wait():
    """VALIDATING's bound hands `r.w` to its issuer, who re-presents it unchanged; re-delivered, it is left ⊥ again
    while the BLOCK naming it stands on `r` — which admits no second BLOCK, so only that one can carry the wait."""
    e = _delivered()
    t = e.graph.get_task(W)
    e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=t.id, visit=(t.state, t.state_entered_at)))
    assert e.graph.get_state(W) == State.ESCALATED
    T.revise(e, str(W), agent="me", max_iterations=t.max_iterations)
    assert T.signal(e, str(W), "ACCEPT", "me")["accepted"]
    _redelivered_bottom(e)
    assert e.graph.get_state(W) == State.VALIDATING and e.graph.get_state(TaskId("r")) == State.BLOCKED
    assert _steps_on_w(e) == [] and [w for w in _frontier(e)["waiting"] if w["task_id"] == str(W)]


def test_j_a_block_raised_before_the_delivery_carries_its_wait():
    """The executor, knowing a clause cannot be observed without the person, BLOCKs the node above naming `r.w` while
    still at work on it, then delivers: the ⊥ that follows waits on that BLOCK."""
    e = _delivered(bottom=False, block=False, before=True)
    _redelivered_bottom(e)
    assert e.graph.get_state(W) == State.VALIDATING and e.graph.get_state(TaskId("r")) == State.BLOCKED
    assert _steps_on_w(e) == [] and [w for w in _frontier(e)["waiting"] if w["task_id"] == str(W)]
