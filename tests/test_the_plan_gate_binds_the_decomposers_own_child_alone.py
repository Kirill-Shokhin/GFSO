"""The plan gate (a current Level-2 review before work is admitted) binds the child the decomposer executes himself, never
the issuer's answer on another executor's child.

The audit of 2026-11-28 (K1): the gate keyed on the SENDER being the decomposer, and the issuer is always the decomposer,
so his REJECT_CHALLENGE on any child — another executor's, before consent too — was refused for a review that child's
party cannot run: a false CHALLENGE became a free veto (§11.4), against CHALLENGED → EXECUTING ∨ OFFERED (§12.4) and
§12.16 (ii). Read off the child's executor, the refusal binds only whoever can lift it.

CONTROL: key the gate on the sender again → the first test stays CHALLENGED; drop the gate → the second ACCEPTs."""
import pytest

from tests.support import splits_before_the_draft_gate

from gfso.core.types import AgentId, CriterionMapping, Signal, SignalData, State, TaskId
from tests.support import REGISTER_SPLIT, make_engine, spec

ROOT, KID = TaskId("root"), TaskId("kid")


@pytest.fixture(autouse=True)
def _l2_on(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")


def _split(executor: str):
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    e.assign_task(ROOT, spec("goal", "c1"), AgentId("user"))
    e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=ROOT, source=AgentId("user")))
    e.decompose_task(ROOT, [(KID, spec("part", "k1"), AgentId(executor))], [CriterionMapping("c1", KID)],
                     register=REGISTER_SPLIT)
    e.wait_idle()
    return e


def _send(e, signal, source, **kw):
    r = e.send_signal_sync(SignalData(signal=signal, task_id=KID, source=AgentId(source), **kw))
    e.wait_idle()
    return r


def test_the_issuer_rejects_a_challenge_on_another_executors_child_with_no_review():
    e = _split("bob")
    _send(e, Signal.ACCEPT, "bob")
    _send(e, Signal.CHALLENGE, "bob", reason="k1 is ambiguous")
    r = _send(e, Signal.REJECT_CHALLENGE, "user", justification="k1 is clear")
    assert e.graph.get_task(KID).state == State.EXECUTING, r and r.error
    e.stop()


def test_the_decomposers_own_child_still_waits_on_the_review():
    e = _split("user")
    r = _send(e, Signal.ACCEPT, "user")
    assert e.graph.get_task(KID).state == State.OFFERED and "Level-2" in str(r and r.error), r and r.error
    e.stop()


@pytest.fixture(autouse=True)
def _splits_before_the_draft_gate(monkeypatch):
    """This file reads the hold over a split admitted before its draft's review gated the admission."""
    splits_before_the_draft_gate(monkeypatch)
