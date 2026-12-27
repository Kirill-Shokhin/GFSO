"""An act held at the bar is the implementation's staging, not an act on the log (§11.5: a split may be drafted and its
battery run over the draft before issue): its author takes it back by his own move, nothing of it issued, its exit on the
record and the feed — no one else's act lets it go (Inv-8, §12.16 (ii)); and the node it waits on is read as it stands
unless the draft is asked for, so the live review is refreshed beside it. Measured 2026-12-06 on a live dev graph: an
`edit_criteria` adding a parent criterion was held, its author no longer wanted it, and no move of his took it back —
landing needed its review, the let-go was months off, a re-send of the standing criteria landed as a revision beside it;
and `review_decomposition` on the node read the draft, writing its findings onto it, the live review unrefreshable.

CONTROLS (each red, then restored): no `withdraw` on the landing verb; withdrawal by any caller; the verb reading the
draft by default."""
import json
from types import SimpleNamespace

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso import issuer as I
from gfso.config import CALLER
from gfso.core.types import AgentId, Signal, SignalData, TaskId
from gfso.engine.admission import the_drafts_review
from gfso.engine.validation import DraftUnreviewed
from tests.engines import old_record
from tests.support import criterion, words_read
from tests.test_a_split_is_admitted_over_its_answered_review import (Checker, RISKS, ROOT, _admitted, _kid, _two,
                                                                     engine, _gate_on)  # noqa: F401

WITHDRAWN = "withdrawn by its author: nothing of it was issued"


def _a_parent_criterion_held(engine, monkeypatch) -> str:
    """The measured act: a criterion added to a node with children, held for its review; its draft."""
    _two(engine, monkeypatch)
    out = TL.TOOLS["edit_criteria"](engine, task_id="root", agent="user",
                                    criteria=[criterion("g1"), criterion("g2"), criterion("g3")])
    assert out.get("held"), out
    return out["draft"]


def test_its_author_withdraws_his_held_act_and_nothing_of_it_is_issued(engine, monkeypatch):
    at = _a_parent_criterion_held(engine, monkeypatch)
    said = []
    monkeypatch.setattr(engine, "emit_info", lambda src, msg, _was=engine.emit_info: (said.append(msg), _was(src, msg)))
    out = TL.TOOLS["auto_decompose"](engine, root_id="root", withdraw=True)
    assert out.get("withdrawn") and not out.get("refused"), out
    assert engine.draft(ROOT) is None
    assert [c.name for c in engine.graph.get_task(ROOT).spec.criteria] == ["g1", "g2"]
    ended = T.get_review(engine, "root")["drafts_ended"]
    assert [(r["draft"], r["by"]) for r in ended if r["ended"] == WITHDRAWN] == [(at, "user")], ended
    assert any(at in m and "withdrawn" in m for m in said), said


def test_no_one_else_withdraws_what_a_party_holds(engine, monkeypatch):
    at = _a_parent_criterion_held(engine, monkeypatch)
    token = CALLER.set(SimpleNamespace(name="eve", signs_as=("eve",), via="token", a_page=False, how="a token", lift=None))
    try:
        out = TL.auto_decompose(engine, root_id="root", withdraw=True)
    finally:
        CALLER.reset(token)
    assert out.get("refused") and "eve" in out["error"], out
    assert engine.drafts.held(ROOT) == at and all(r["ended"] != WITHDRAWN for r in engine.drafts.ended(ROOT))


def test_the_live_review_is_refreshed_beside_a_held_act_and_the_draft_read_when_asked(engine, monkeypatch):
    at = _a_parent_criterion_held(engine, monkeypatch)
    was = engine.get_critique(ROOT)
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker())
    out = TL.review_decomposition(engine, "root")
    assert not out.get("draft"), out
    assert engine.get_critique(ROOT) != was, "the live node's review is written anew"
    assert not the_drafts_review(engine._storage, at), "nothing of the live review is written onto the draft"
    out = TL.review_decomposition(engine, "root", draft=True)
    assert out.get("draft") and the_drafts_review(engine._storage, at).get("draft_key"), out


def test_a_held_acts_lift_names_its_review_and_its_withdrawal(engine, monkeypatch):
    _two(engine, monkeypatch)
    with pytest.raises(DraftUnreviewed) as no:
        T.edit_criteria(engine, "root", [criterion("g1"), criterion("g2"), criterion("g3")], agent="user")
    assert "review_decomposition(task_id=root, draft=true)" in str(no.value) and "withdraw=true" in str(no.value), no.value


def test_get_review_reads_the_live_nodes_findings_beside_a_held_acts(engine, monkeypatch):
    """`open_findings` is the node's as it stands; the held act's are under `draft_review`."""
    _a_parent_criterion_held(engine, monkeypatch)
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker())
    TL.review_decomposition(engine, "root", draft=True)
    out = T.get_review(engine, "root")
    assert out["draft_review"]["open_findings"] != [], out["draft_review"]  # …its g3 unread: no verdict
    assert out["open_findings"] == [] and out["execution_admitted"], out


class _AllThree(Checker):
    """A checker reading g1, g2 and the held act's g3 alike, and the two parts in conflict (read afresh every round)."""

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        names = sorted({n for n in ("g1", "g2", "g3") if n in prompt})
        return json.dumps({"criteria": [{"criterion": n, "verdict": self.verdict, "why": "read"} for n in names],
                           "conflicts": [{"between": ["k1", "k2"], "why": "both write one file"}], "gaps": [],
                           "obligations": [], "decided": []})


WHY = "the mapped child pins exactly this behaviour"


def _both_reviewed(engine, monkeypatch) -> str:
    """A held act and the live node, each reviewed with findings open; the draft."""
    at = _a_parent_criterion_held(engine, monkeypatch)
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: _AllThree("insufficient"))
    TL.review_decomposition(engine, "root")
    TL.review_decomposition(engine, "root", draft=True)
    return at


def test_the_live_findings_are_answered_beside_a_held_act_and_the_drafts_when_asked(engine, monkeypatch):
    at = _both_reviewed(engine, monkeypatch)
    live = T.get_review(engine, "root")["open_findings"]
    assert live and "g3" not in live, live
    T.dispute_finding(engine, "root", live[0], WHY, agent="user")
    assert live[0] in engine.get_critique(ROOT)["disputes"]
    assert live[0] not in (the_drafts_review(engine._storage, at).get("disputes") or {})
    T.dispute_finding(engine, "root", "g3", WHY, agent="user", draft=True)
    assert "g3" in the_drafts_review(engine._storage, at)["disputes"]


def test_every_read_of_the_nodes_findings_is_the_live_nodes_beside_a_held_act(engine, monkeypatch):
    _both_reviewed(engine, monkeypatch)
    live = T.get_review(engine, "root")["open_findings"]
    assert live and "g3" not in live and T.get_task(engine, "root")["l2_open"] == live
    # …the frontier's plan step, where the gate holds a child (`execution_blocked_by` stands in for one it holds)
    monkeypatch.setattr(engine, "execution_blocked_by", lambda tid: {"why": "held", "parent_id": "root", "opens_with": "review"} if str(tid) != "root" else None)
    step = next(s for s in T.next_steps(engine, actor="user")["steps"] if s["task_id"] == "root" and not s.get("held"))
    assert "CLOSE THE PLAN GAPS" in step["directive"] and "g3" not in step["directive"], step


# === the node's owner answers his own node's review while another party's act is held on it ===

class _Reads(Checker):
    """A checker reading every criterion it is shown; the two parts of k1 in conflict once `conflict` is set."""
    conflict = False

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        names = sorted({n for n in ("g1", "g2", "c1", "cx") if f"`{n}`" in prompt or f" {n}" in prompt})
        return json.dumps({"criteria": [{"criterion": n, "verdict": "insufficient" if n == "cx" else self.verdict,
                                         "why": "read"} for n in names],
                           "conflicts": [{"between": ["kk1", "kk2"], "why": "d1: both write one file"}]
                           if _Reads.conflict else [], "gaps": [], "obligations": [], "decided": [], **words_read(prompt)})


def _kk(i: str) -> dict:
    return {"task_id": f"kk{i}", "assignee": "bob", "covers": ["c1"],
            "spec": {"description": f"piece {i}", "accepted_risks": RISKS, "criteria": [criterion(f"cc{i}")]}}


def _bobs_node_beside_the_users_draft(engine, monkeypatch, machine: bool) -> tuple:
    """k1, bob's split admitted, its live review naming d1 open; the user's act adding cx to k1 held, its review naming
    cx. (d1's key, the user's draft)."""
    if machine:
        engine.workforce.is_system_executor = lambda a, _was=engine.workforce.is_system_executor: a == "bob" or _was(a)
    monkeypatch.setattr(_Reads, "conflict", False)
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: _Reads())
    _admitted(engine, monkeypatch, _kid("1", "bob"), _kid("2", "user"))
    engine.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("k1"), source=AgentId("bob")))
    engine.wait_idle()
    split = lambda: T.decompose(engine, "k1", [_kk("1"), _kk("2")], accepted_risks=RISKS, agent="bob")
    with pytest.raises(DraftUnreviewed):
        split()
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: _Reads())
    TL.review_decomposition(engine, "k1", draft=True)
    split()
    engine.wait_idle()
    monkeypatch.setattr(_Reads, "conflict", True)
    TL.review_decomposition(engine, "k1")
    k1 = engine.graph.get_task(TaskId("k1")).spec
    out = TL.TOOLS["edit_criteria"](engine, task_id="k1", agent="user",
                                    criteria=[*({"name": c.name, "description": c.description, "check": [
                                        p.to_dict() for p in c.check]} for c in k1.criteria), criterion("cx")])
    assert out.get("held"), out
    TL.review_decomposition(engine, "k1", draft=True)
    live = T.get_review(engine, "k1")["open_findings"]
    assert len(live) == 1 and "d1" in live[0] and "cx" in T.get_review(engine, "k1")["draft_review"]["open_findings"]
    return live[0], out["draft"]


@pytest.mark.parametrize("machine", [False, True], ids=["person", "machine"])
def test_the_owner_answers_his_nodes_review_beside_anothers_held_act(engine, monkeypatch, machine):
    key, at = _bobs_node_beside_the_users_draft(engine, monkeypatch, machine)
    k1 = TaskId("k1")
    assert engine.open_l2_findings(k1) == [key], "the engine reads the node as it stands"
    assert "cx" in engine.open_l2_findings(k1, draft=True)
    if machine:                         # …the issuer's own readings and its answer
        assert "cx" not in I._gate_findings(engine, k1) and I._left_open(engine, k1, "plan") == 1
        done, why = I._dispute(engine, engine.graph.get_task(k1), "bob", {"criterion": key}, WHY, None)
        assert done, why
    else:
        token = CALLER.set(SimpleNamespace(name="bob", signs_as=("bob",), via="token", a_page=False, how="a token",
                                           lift=None))
        try:
            assert not T.dispute_finding(engine, "k1", key, WHY, agent="bob").get("error")
        finally:
            CALLER.reset(token)
    assert key in engine.get_critique(k1)["disputes"] and engine.open_l2_findings(k1) == []
    assert "cx" in engine.open_l2_findings(k1, draft=True), "the user's act and its review stand as they were"


def test_a_draft_held_opens_no_door_to_the_live_nodes_review(engine, monkeypatch):
    """A draft standing on a machine's node lets its author answer the DRAFT, never the owner's live review: the door's
    lift of what is held applies only to a call naming the draft (Inv-8: the live node moves by its owner alone)."""
    key, _ = _bobs_node_beside_the_users_draft(engine, monkeypatch, True)
    old_record(engine, "auto")
    out = TL.TOOLS["dispute_finding"](engine, task_id="k1", criterion=key, why=WHY)
    assert "error" in out or out.get("refused"), out
    assert key not in ((engine.get_critique(TaskId("k1")) or {}).get("disputes") or {})
