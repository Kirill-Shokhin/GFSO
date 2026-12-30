"""At a goal the system accepts for the person and a machine executes, his own PASS stands on his own recorded verdict.

The signature is the issuer's and the check is whoever performs it (§10.2); he is not the goal's executor, so his check
is one a seam's verdict may read (§10.3). His record was taken and his PASS then refused for want of the validator's: he
could not say «fine as it is» of a delivery the validator left undecided. With no verdict of his on that delivery the PASS
stays refused, and his record opens nobody else's signature.

CONTROLS (run): `his_own_check` always False — his PASS; its `signer` unread — the system's; its recorder unread — the
record made in the system's name; `his_to_check` without its executor — the human's goal, without its issuer — his own seam;
`stands_on_his_check` False — the step."""
from __future__ import annotations

import pytest

from gfso import tools as T, tools_llm as TL
from gfso.config import CALLER, SYSTEM, Principal
from gfso.core.protocol.procedure import probe_id, probes_from
from gfso.core.types import AgentId, Criteria, Signal, Spec, State
from gfso.engine.validation import observation_blocker
from tests.disputes import as_the_person
from tests.engines import _engine
from tests.support import committed
from tests.undecided import KA, PART, ROOT, Run, kept, reissue, report

UNOBSERVED = "no appointed observer has observed this delivery"
#: a remark the validator leaves beside its pass: the criterion is undecided, and only he says it does not matter
READS = ["case-sensitivity of «alphabetical» is not stated by the criterion; mixed case was not probed"]


def _goal(tmp_path, undecided: bool = True) -> Run:
    """His goal delivered: its validation left undecided and his to answer, or not run yet."""
    run = Run(tmp_path, KA, part=False)
    run.machine(reissue(kept(KA)))
    if undecided:
        run.validated(report(ka=READS))
        assert run.swept() == 0 and run.e.left_to_him(ROOT)
    return run


def _seen(e) -> dict:
    """What he observed: the pinned check run and seen to hold."""
    (at,) = (probe_id("ka", p) for p in e.graph.get_task(ROOT).spec.criteria[0].check)
    return {"ka": {"note": "ran it: printed 1; mixed case does not matter to me", "ran": [at], "held": [at]}}


def _records(e, **kw) -> None:
    """His verdict PASS through his signed-in door."""
    out = as_the_person(TL.TOOLS["record_verdict"], e, "root", "PASS", observed=_seen(e), **kw)
    assert out.get("recorded"), out
    e.wait_idle()


def _signs(e) -> dict:
    """His PASS signal through the same door."""
    out = as_the_person(TL.TOOLS["signal"], e, "root", "PASS")
    e.wait_idle()
    return out


def _refused(e, out: dict) -> None:
    """That PASS moved nothing, for want of an observation."""
    assert not out["accepted"] and UNOBSERVED in out["error"], out
    assert e.graph.get_state(ROOT) == State.VALIDATING


@pytest.mark.parametrize("undecided", [True, False], ids=["left undecided", "not validated yet"])
def test_his_pass_is_refused_before_his_verdict_and_taken_after_it(tmp_path, undecided):
    run = _goal(tmp_path, undecided)
    out = _signs(run.e)
    _refused(run.e, out)
    assert "record_verdict" in out["error"], "the refusal names the move of his that lifts it"
    _records(run.e)
    assert _signs(run.e)["accepted"] and run.state() == State.DONE
    run.e.stop()


def test_the_step_after_his_verdict_is_his_signature(tmp_path):
    run = _goal(tmp_path)
    offered = run.persons_step()["directive"]
    assert "record the verdict yourself, under the person's name" in offered and "any other name does not accept it" in offered
    _records(run.e)
    step = run.persons_step()
    assert step["mine"] and step.get("persons") and "SIGN THE VERDICT" in step["directive"], step
    assert "the person's own verdict on THIS delivery" in step["directive"] and "validator" not in step["directive"], step
    assert (step["call"]["verb"], step["call"]["signal"]) == ("signal", "PASS"), step["call"]
    assert run.e.refusal_for(ROOT, Signal.PASS) is None
    run.e.stop()


def test_his_verdict_is_his_to_sign_where_nothing_was_left_to_him_in_words(tmp_path):
    """Recorded before any validation ran: no machine left him a question, and the signature is his all the same."""
    run = _goal(tmp_path, undecided=False)
    assert not as_the_person(run.e.his_to_make, ROOT)
    _records(run.e)
    assert as_the_person(run.e.his_to_make, ROOT)
    run.e.stop()


@pytest.mark.parametrize("again", ["the same tree re-presented", "a rework"])
def test_a_verdict_on_an_earlier_delivery_admits_nothing_for_a_later_one(tmp_path, again):
    run = _goal(tmp_path)
    _records(run.e)
    if again == "a rework":
        assert as_the_person(TL.TOOLS["signal"], run.e, "root", "FAIL", failed_criteria=["ka"])["accepted"]
        (tmp_path / "a.py").write_text("x = 2\n")
        tree = committed(tmp_path)
        run.e.wait_idle()
        assert T.signal(run.e, "root", "DELIVER", "exec-1", result="again", _recorded=tree)["accepted"]
    else:
        as_the_person(TL.TOOLS["edit_criteria"], run.e, "root", [{**KA, "description": "A holds, any case"}], agent="user")
        run.e.wait_idle()
        run.deliver()
    run.e.wait_idle()
    assert run.state() == State.VALIDATING
    _refused(run.e, _signs(run.e))
    _records(run.e)
    assert _signs(run.e)["accepted"] and run.state() == State.DONE
    run.e.stop()


def test_his_verdict_opens_no_signature_but_his(tmp_path, monkeypatch):
    """Neither the machine that issues for him nor the executor signs on it, and the system's own passes leave it to him."""
    run = _goal(tmp_path)
    _records(run.e)
    _refused(run.e, T.signal(run.e, "root", "PASS", SYSTEM))
    assert not T.signal(run.e, "root", "PASS", "exec-1")["accepted"]
    d = run.dispatcher(monkeypatch)
    for _ in range(10):
        d.dispatch_once()
        run.e.wait_idle()
    assert run.state() == State.VALIDATING and "PASS" not in run.signals()
    assert _signs(run.e)["accepted"] and run.state() == State.DONE
    run.e.stop()


@pytest.mark.parametrize("who", ["another agent", SYSTEM])
def test_nobody_elses_record_is_his_verdict(tmp_path, who):
    run = _goal(tmp_path)
    if who == SYSTEM:
        assert T.record_verdict(run.e, "root", "PASS", reviewer=SYSTEM, observed=_seen(run.e))["recorded"]
    else:
        token = CALLER.set(Principal("engineering", ("engineering",), "tok-eng", "token"))
        try:
            assert TL.TOOLS["record_verdict"](run.e, "root", "PASS", observed=_seen(run.e))["recorded"]
        finally:
            CALLER.reset(token)
    _refused(run.e, _signs(run.e))
    run.e.stop()


def test_a_fail_the_validator_recorded_is_not_signed_past(tmp_path):
    """An observed divergence is that criterion's value (Inv-2)."""
    run = _goal(tmp_path, undecided=False)
    run.e.record_exec_verdict(ROOT, "FAIL", ["ka"], "val-1")
    as_the_person(TL.TOOLS["record_verdict"], run.e, "root", "PASS", observed=_seen(run.e))
    out = _signs(run.e)
    assert not out["accepted"] and "recorded this delivery FAIL on ka" in out["error"], out
    run.e.stop()


@pytest.mark.parametrize("issuer,holder", [("user", "exec-1"), (SYSTEM, "a-colleague")], ids=["his own seam", "a human's work"])
def test_elsewhere_the_validators_check_is_still_owed(issuer, holder):
    """A seam he issues himself, and a goal no machine executes, keep the check they owe."""
    e = _engine()
    e.workforce.publish_roster({"exec-1": "llm-executor", "val-1": "llm-validator"})
    e.assign_task(ROOT, Spec(description="the goal", criteria=(Criteria("ka", "A holds", check=probes_from(KA)),)),
                  AgentId(holder), issuer=AgentId(issuer))
    for s, kw in (("ACCEPT", {}), ("DELIVER", {"result": "done"})):
        e.wait_idle()
        assert T.signal(e, "root", s, holder, **kw)["accepted"]
    e.wait_idle()
    assert str(e.graph.issuer_of(ROOT)) == issuer
    _records(e)
    _refused(e, _signs(e))
    e.stop()


def test_his_verdict_stands_no_more_once_a_part_is_delivered_again(tmp_path):
    """His record over a part then failed and delivered again is on a result that no longer stands (`record_stands`): neither
    his step nor the gate's reading rests on it, before the part passes or after."""
    run = Run(tmp_path, KA, deliver=False)
    e = run.e
    assert T.signal(e, "root", "ACCEPT", "exec-1")["accepted"]
    e.wait_idle()
    run.deliver()
    assert T.signal(e, "root", "DELIVER", "exec-1", result="r", _recorded=run.tree)["accepted"]
    e.wait_idle()
    ran = {c.name: [probe_id(c.name, p) for p in c.check] for c in e.graph.get_task(ROOT).spec.criteria}
    out = as_the_person(TL.TOOLS["record_verdict"], e, "root", "PASS",
                        observed={k: {"note": "ran it: printed 1", "ran": v, "held": v} for k, v in ran.items()})
    assert out.get("recorded"), out
    root = lambda: e.graph.get_task(ROOT)
    assert observation_blocker(e.graph, root(), e.graph.audit, "user") is None and e.stands_on_his_check(root())
    e.record_exec_verdict(PART, "FAIL", ["ka"], "val-1")
    assert T.signal(e, "root.a", "FAIL", "exec-1", failed_criteria=["ka"])["accepted"]
    e.wait_idle()
    (tmp_path / "a.py").write_text("x = 3\n")
    run.deliver(committed(tmp_path))
    for passed in (False, True):
        if passed:
            assert run.validated(report(ka="pass")) and T.signal(e, "root.a", "PASS", "exec-1")["accepted"]
            e.wait_idle()
        assert (observation_blocker(e.graph, root(), e.graph.audit, "user") or {}).get("kind") == "unobserved"
        assert not e.stands_on_his_check(root()) and not _signs(e)["accepted"]
    e.stop()
