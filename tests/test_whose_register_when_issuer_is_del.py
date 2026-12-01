"""Where the node's issuer is its own Del — a self-issued root, every decomposed node under SOLO — both registers are his:
the packet's pre-filled ACCEPTED_RISKS with its STD-3 components (§10.1, the issuer's) and the split's register (§9.2,
"its decomposer Del(t)'s statement about his own split … a pre-filled one is task data, not the split's register").
Inferred from the caller, his every `edit_accepted_risks` wrote the split's, and `revise` refuses an emptied list by
design, so the packet's could be emptied by no move of his (§12.16 (ii)); following the refusal's advice wrote the
packet's pre-fill into the split's register (critic, 12-02). Naming `register` reaches either; omitted, his role decides.

CONTROL: let `register="packet"` reach `admit_register`, or route his untargeted call to the packet — and these go red.
"""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso import config, tools_llm as D
from gfso.core.types import TaskId, register_of
from tests.support import DENIAL_ENTRY, REGISTER, criterion
from tests.test_the_mode_decides_who_holds_what import _engine

_PREFILL = {"item": "the host restarts mid-run", "predictability": "EXTRAORDINARY", "p": 0.01,
            "impact": "the run resumes", "justification": "no precedent here", "invalidation_condition": "one occurs",
            "component": "comp-A"}
_OTHER = {**_PREFILL, "item": "the disk fills", "component": None}


def _self_issued_split():
    """A root the user issues to himself, pre-filled with a register grouped by comp-A, split by him with his own."""
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "goal", "criteria": [criterion("a", "A")],
                                       "accepted_risks": [_PREFILL], "risk_components": ["comp-A"]})
    T.decompose(e, "root", [{"task_id": "root.k", "spec": {"description": "k", "criteria": [criterion("k1", "K")]},
                             "assignee": "user", "covers": ["a"]}], accepted_risks=REGISTER, agent="user")
    e.wait_idle()
    root = e.graph.get_task(TaskId("root"))
    assert str(e.graph.issuer_of(root.id)) == "user" == root.assignee and register_of(root).items, root
    return e


def _both(e):
    """(the packet's pre-fill with its components, the split's register with its)."""
    t = e.graph.get_task(TaskId("root"))
    return ((tuple(n.item for n in t.spec.accepted_risks), tuple(t.spec.risk_components)),
            (tuple(n.item for n in register_of(t).items), tuple(register_of(t).components)))


def test_he_empties_the_packets_pre_fill_and_its_components_and_the_split_keeps_its_register():
    e = _self_issued_split()
    _, split = _both(e)
    out = T.edit_accepted_risks(e, "root", [], agent="user", risk_components=[], register="packet")
    e.wait_idle()
    assert not out.get("refused") and "pre-filled" in out["written_as"], out
    assert _both(e) == (((), ()), split)
    e.stop()


def test_he_edits_the_splits_register_and_the_packet_keeps_its_pre_fill():
    e = _self_issued_split()
    packet, _ = _both(e)
    out = T.edit_accepted_risks(e, "root", [_OTHER, DENIAL_ENTRY], agent="user", register="split")
    e.wait_idle()
    assert "split's register" in out["written_as"], out
    assert _both(e)[0] == packet and _OTHER["item"] in _both(e)[1][0]
    e.stop()


def test_a_call_naming_neither_writes_the_splits_register_as_his_role_decides_and_leaves_the_packet():
    e = _self_issued_split()
    packet, _ = _both(e)
    out = T.edit_accepted_risks(e, "root", [_OTHER, DENIAL_ENTRY], agent="user")
    e.wait_idle()
    assert "split's register" in out["written_as"], out
    assert _both(e)[0] == packet and _OTHER["item"] in _both(e)[1][0]
    e.stop()


def test_a_register_named_that_the_caller_does_not_hold_is_refused_by_its_own_check():
    """Naming the target picks the act, never the role: `register="packet"` from the Del of a node issued by another is
    still the issuer's revision, refused to him."""
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "goal", "criteria": [criterion("a", "A")]})
    T.decompose(e, "root", [{"task_id": "root.k", "spec": {"description": "k", "criteria": [criterion("k1", "K")]},
                             "assignee": "exec-1", "covers": ["a"]}], accepted_risks=REGISTER, agent="user")
    e.wait_idle()
    with pytest.raises(ValueError, match="not the issuer of root.k"):
        T.edit_accepted_risks(e, "root.k", [_OTHER], agent="exec-1", register="packet")
    assert not e.graph.get_task(TaskId("root.k")).spec.accepted_risks
    e.stop()


def test_at_the_door_the_named_register_decides_who_signs():
    """The door's signer (`moves.door_role`) read the register off the Del alone: on a node a person executes, the issuer's
    `register="packet"` was refused at the door as the Del's move, and the Del's refused by the engine as not the issuer
    — no signer could reach the pre-fill (critic over c9b2c68e). Named, the register keys the signer: the packet's is
    its issuer's (§10.1), the split's its Del's (§9.2)."""
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "goal", "criteria": [criterion("a", "A")]})
    T.decompose(e, "root", [{"task_id": "root.k", "assignee": "bob", "covers": ["a"],
                             "spec": {"description": "k", "criteria": [criterion("k1", "K")],
                                      "accepted_risks": [_PREFILL], "risk_components": ["comp-A"]}}],
                accepted_risks=REGISTER, agent="user")
    e.wait_idle()
    token = config.CALLER.set(config.STANDING)
    try:
        bobs = D.TOOLS["edit_accepted_risks"](e, "root.k", [], agent="bob", risk_components=[], register="packet")
        assert bobs.get("refused") or bobs.get("error"), bobs
        out = D.TOOLS["edit_accepted_risks"](e, "root.k", [], agent="user", risk_components=[], register="packet",
                                             user_said="drop that risk, it no longer applies")
        e.wait_idle()
    finally:
        config.CALLER.reset(token)
    assert not (out.get("refused") or out.get("error")), out
    k = e.graph.get_task(TaskId("root.k"))
    assert not k.spec.accepted_risks and not k.spec.risk_components, k.spec
    e.stop()
