"""An ACCEPTED_RISKS edit means one of two registers: the split's — its decomposer Del(t)'s statement about his own split,
changed only by his admission (§9.2, §11.5) — or the packet's pre-fill — task data, changed only by the issuer's revision
(§10.1, Inv-1). Which one a call means, and who signs it, is ONE rule (`moves.register_meant`): the one named; omitted,
the one the caller signs, the split's first; where he signs neither, the packet's. The door's signer, the register the
verb writes and the signer `available_actions` lists all read it — four places deciding apart left the issuer of a leaf a
person executes refused at the door as its Del's move, and the Del refused by the revision, so no one reached the
packet's pre-fill (§12.16 (ii)).

CONTROL: key the door's "risks" signer off the Del alone again (the old `door_role`), or list one signer for the verb —
and the bob case and the matrix go red.
"""
from __future__ import annotations

import itertools

import pytest

import gfso.tools as T
from gfso import config, tools_llm as D
from gfso.core.types import AgentId, Mode, TaskId, register_of
from tests.support import DENIAL_ENTRY, REGISTER, criterion
from tests.test_the_mode_decides_who_holds_what import _engine

ISSUER = "user"
_PREFILL = {"item": "the host restarts mid-run", "predictability": "EXTRAORDINARY", "p": 0.01,
            "impact": "the run resumes", "justification": "no precedent here", "invalidation_condition": "one occurs"}
_NEW = {**_PREFILL, "item": "the disk fills"}


def _node(kind: str, dl: str):
    """root.k, issued by the user to `dl` with a pre-filled register; for "split", split by `dl` with his own."""
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "goal", "criteria": [criterion("a", "A")]})
    T.decompose(e, "root", [{"task_id": "root.k", "assignee": dl, "covers": ["a"],
                             "spec": {"description": "k", "criteria": [criterion("k1", "K")],
                                      "accepted_risks": [_PREFILL]}}], accepted_risks=REGISTER, agent=ISSUER)
    if kind == "split":
        T.decompose(e, "root.k", [{"task_id": "root.k.a", "covers": ["k1"],
                                   "spec": {"description": "a", "criteria": [criterion("x", "X")]}}],
                    accepted_risks=REGISTER, agent=dl)
    e.wait_idle()
    k = e.graph.get_task(TaskId("root.k"))
    assert str(e.graph.issuer_of(k.id)) == ISSUER and k.assignee == dl
    assert bool(e.graph.get_active_children(k.id)) == (kind == "split")
    return e


def _held(e):
    """(the packet's pre-fill, the split's register) as item texts."""
    k = e.graph.get_task(TaskId("root.k"))
    return tuple(n.item for n in k.spec.accepted_risks), tuple(n.item for n in register_of(k).items)


def _door(e, caller, register, meant="packet"):
    """The edit at the door by `caller`'s own credential — the split's register carries its denial by S (§9.5)."""
    token = config.CALLER.set(config.Principal(caller, (caller,), "token", "a token"))
    try:
        out = D.TOOLS["edit_accepted_risks"](e, "root.k", [_NEW, *([DENIAL_ENTRY] if meant == "split" else [])],
                                             agent=caller, user_said="that risk changed",
                                             **({"register": register} if register else {}))
        e.wait_idle()
        return out
    finally:
        config.CALLER.reset(token)


CASES = [(mode, kind, dl, reg, caller)
         for mode, kind, dl, reg in itertools.product((None, Mode.AUTO, Mode.SEMI), ("leaf", "split"),
                                                      ("bob", "exec-1", ISSUER),
                                                      (None, "packet", "split"))
         for caller in dict.fromkeys((ISSUER, dl))]


@pytest.mark.parametrize("mode,kind,dl,register,caller", CASES)
def test_the_door_the_verb_and_the_list_mean_one_register_with_one_signer(mode, kind, dl, register, caller):
    e = _node(kind, dl)
    if mode is not None:
        e.set_mode(mode, 1 if mode == Mode.SEMI else None, AgentId(ISSUER))
    try:
        # each register the node has, with its own signer — the packet's its issuer's, the split's its Del's (§9.2, §10.1)…
        has = {"packet": ISSUER, **({"split": dl} if kind == "split" else {})}
        # …and THE LIST names those whose door is open: under AUTO the person's alone, under SEMI below its boundary all
        # but a machine's — a machine holds the rest (§10.4)
        listed = T.available_actions(e, "root.k", "*")["registers"]
        assert listed == {r: s for r, s in has.items()
                          if mode is None or s == ISSUER or (mode == Mode.SEMI and s != "exec-1")}, listed
        # …its one signer for a call naming none — the page's interim default (a person Del's split, else the packet's)
        interim = "split" if kind == "split" and dl != "exec-1" else "packet"
        assert T.available_actions(e, "root.k", "*")["moves"].get("edit_accepted_risks") == listed.get(interim)
        # THE RULE: the one named; omitted, the one the caller signs, the split's first; else the packet's
        meant = register or next((r for r in ("split", "packet") if has.get(r) == caller), "packet")
        due = has.get(meant)
        lift = next((r for r, s in listed.items() if s == caller and r != meant), None)
        if register is None:     # …and asked as himself, the list offers the omitted call to its signer alone
            mine = T.available_actions(e, "root.k", caller)
            assert mine["moves"].get("edit_accepted_risks") == (due if due == caller and meant in listed else None),                 mine["moves"]
            assert mine["registers"] == {r: s for r, s in listed.items() if s == caller}
        before = _held(e)
        out = _door(e, caller, register, meant)
        if due is None:          # a leaf has no split: refused — by the verb where the packet's door is open
            assert out.get("error") and ("no split" in out["error"]) == ("packet" in listed), out
        elif due == caller and meant in listed:   # THE DOOR TAKES IT AND THE VERB WRITES THE REGISTER MEANT
            assert not (out.get("refused") or out.get("error")), out
            assert ("split's register" if meant == "split" else "pre-filled") in out["written_as"], out
            packet, split = _held(e)
            assert (_NEW["item"] in (split if meant == "split" else packet)
                    and (packet if meant == "split" else split) == (before[0] if meant == "split" else before[1]))
        else:                    # THE DOOR REFUSES — NAMING THE SIGNER WHERE THE MODE GIVES IT TO ONE, AND THE REGISTER
            assert out.get("error"), out                                       # …WHERE NAMING IT LIFTS THE REFUSAL
            assert meant not in listed or f"'{due}' is" in out["error"], out
        if out.get("error"):     # …every refusal names the register that lifts it, and none its sender cannot reach
            assert lift is None or f'register="{lift}"' in out["error"], out
            assert lift is not None or 'register="' not in out["error"], out
        if not (due == caller and meant in listed):
            assert _held(e) == before
    finally:
        e.stop()


def test_the_issuer_of_a_leaf_a_person_executes_reaches_its_pre_fill_through_the_listed_move():
    """The user issues root.k with a pre-fill to bob, a person: the list names the user for the packet's pre-fill, the
    move it lists posted as listed lands, and the omitted call — as the page posts it — lands too."""
    e = _node("leaf", "bob")
    try:
        acts = T.available_actions(e, "root.k", ISSUER)
        assert acts["moves"].get("edit_accepted_risks") == ISSUER, acts["moves"]
        assert acts["registers"] == {"packet": ISSUER}, acts
        out = _door(e, ISSUER, None)
        assert not (out.get("refused") or out.get("error")) and "pre-filled" in out["written_as"], out
        out = _door(e, ISSUER, *acts["registers"])
        assert not (out.get("refused") or out.get("error")), out
        assert _held(e)[0] == (_NEW["item"],)
        # …and bob's own call is refused naming the user, the pre-fill's signer
        out = _door(e, "bob", None)
        assert out.get("error") and f"'{ISSUER}' is" in out["error"], out
    finally:
        e.stop()


def test_a_leafs_refusal_under_auto_names_no_register_its_sender_cannot_sign():
    """AUTO; root.k split by exec-1, its leaf root.k.a issued by exec-1: the user's `register="split"` on the leaf is
    refused by the mode — the packet's pre-fill is a machine's there — and names no `register="packet"` signed as
    exec-1, which following would only meet the AUTO refusal (§12.16 (ii))."""
    e = _node("split", "exec-1")
    e.set_mode(Mode.AUTO, None, AgentId(ISSUER))
    token = config.CALLER.set(config.Principal(ISSUER, (ISSUER,), "token", "a token"))
    try:
        assert str(e.graph.issuer_of(TaskId("root.k.a"))) == "exec-1"
        assert T.available_actions(e, "root.k.a", ISSUER)["registers"] == {}
        out = D.TOOLS["edit_accepted_risks"](e, "root.k.a", [_NEW], agent=ISSUER, register="split", user_said="x")
        assert out.get("error") and 'register="' not in out["error"], out
    finally:
        config.CALLER.reset(token)
        e.stop()
