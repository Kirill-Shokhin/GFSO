"""The go on a plan file its issuer handed in whole admits the plan: the Level-2 review covers what the system's planner
writes (the author, 2026-12-04: the plan given whole is E3's input; the planner's quality is not checked there). A file
the planner wrote is that product: it lands over the review it carries, what that leaves open answered by the goal's
person. Nothing else is exempt: a split made after the go, a part added, meets its own review.

CONTROL: review a handed-in file at the go (`_the_landings_readers` without `_admitted_by_its_go`) → the handed-in tests
are red; admit every file by its go (`given = plan is not None`) → the planner's file with a finding lands unanswered."""
from __future__ import annotations

import pytest

from gfso import tools as T
from gfso import tools_llm as TL
from gfso.core.graph.review import read_stamp
from gfso.core.types import AgentId, Mode, TaskId
from gfso.critic import runner as R
from gfso.decompose import artifact as A
from gfso.engine.validation import DraftUnreviewed, admitted_over_its_review
from tests.support import splits_before_the_draft_gate
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from tests.test_a_solo_chat_writes_its_own_plan_and_the_person_gives_the_go import ASKED, _filled, no_model  # noqa: F401
from tests.test_a_solo_chat_writes_its_own_plan_and_the_person_gives_the_go import _engine as _chat_engine
from tests.test_the_mode_decides_who_holds_what import _admit, _engine, _goal, _kid


@pytest.fixture(autouse=True)
def _gate_on(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    monkeypatch.setattr(R, "heard_obligations", lambda *a: ())        # …the go's words ask nothing beyond the plan


def _go_under_the_kid(review: dict, by_the_system: bool, monkeypatch, said: str = "", mode=None):
    """A graph holding `kid`, made as before the gate (its setup is not this file's subject), and the go on a plan file
    for `kid`'s split."""
    e = _engine(mode)
    with monkeypatch.context() as m:
        splits_before_the_draft_gate(m)
        _goal(e)
    text = A.render(GOAL, _plan(), review)
    if by_the_system:
        TL._planning.mark_reviewed(text)                # …as `plan` records the review it ran over this very text
    out = TL.auto_decompose(e, plan=text, root_id="kid", user_said=said)
    g = e.graph
    return e, g, g.get_task(TaskId("root")), g.get_task(TaskId("kid")), out


def _stands(e, node) -> bool:
    """Is every part of `node`'s split issued over its review, nothing of it held?"""
    kids = e.graph.get_active_children(TaskId(node))
    return bool(kids) and all(admitted_over_its_review(e.graph, k) and e.execution_blocked_by(k.id) is None
                              for k in kids)


def test_a_reviewed_file_lands_its_plan_over_its_own_review(monkeypatch):
    e, g, root, kid, out = _go_under_the_kid({"by": "m", "gate_passed": True, "semantic_covered": True}, True,
                                             monkeypatch)
    assert _stands(e, "kid"), out
    rec = e.get_critique(kid.id)
    assert rec["read_stamp"] == read_stamp(g, g.get_task(kid.id)) and g.get_task(kid.id).verified, \
        "the file's review is the split's, current over it as landed"


def test_a_part_added_after_the_go_meets_its_own_review(monkeypatch):
    """The review read the splits the file held; a part added after the go is a split it never read — refused until its
    own review stands (11-15 handoffs: the go turned L2 off for later splits)."""
    e, g, root, kid, _ = _go_under_the_kid({"by": "m", "gate_passed": True, "semantic_covered": True}, True,
                                           monkeypatch)
    out = T.create_task(e, task_id="kid.late", parent_id="kid", covers=[kid.spec.criteria[0].name],
                        spec={"name": "late part", "description": "added after the go",
                              "criteria": [{"name": "l1", "description": "late part holds",
                                            "check": [{"behaviour": "it holds", "command": "./late_test",
                                                       "expect": "OK"}]}]})
    assert "review_decomposition(task_id=kid, draft=true)" in out["error"] and g.get_task(TaskId("kid.late")) is None, out


#: a review whose checker found the parts do not secure `counts`
_FOUND = {"by": "m", "gate_passed": True, "semantic_covered": False,
          "criteria_verdicts": [{"criterion": "counts", "verdict": "insufficient", "why": "no part pins the count"}]}


#: the record of a file with no planner's `[review]`, and of one carrying it whose text the planner's review no longer reads
_HIS, _CHANGED = "not written by the system's planner", "carries a planner's review that did not read this text"


@pytest.mark.parametrize("review,whose", [({}, _HIS), ({"by": "me", "gate_passed": True}, _CHANGED), (_FOUND, _CHANGED)],
                         ids=["no-review", "a-review-line-is-no-review", "a-review-with-findings"])
def test_a_handed_in_plan_file_lands_by_its_go(monkeypatch, review, whose):
    """The go on a plan file the system's planner did not write admits it, whatever review the file carries or lacks: the
    plan is its issuer's, given whole. What it admits is said on the record, his words with it — and a file carrying a
    `[review]` that did not read its text is said to carry it, never to be or not to be the planner's: the line proves
    no authorship. CONTROL: pass `changed=False` in `_the_landings_readers` → the two marked cases
    are red."""
    e, g, root, kid, out = _go_under_the_kid(review, False, monkeypatch, said="go, contact will show it")
    assert _stands(e, "kid"), out
    said = e.get_critique(kid.id)["disputes"]["no verdict"]
    assert "given whole by its issuer" in said["why"] and whose in said["why"], said
    assert "go, contact will show it" in said["why"] and ((_HIS in said["why"]) is (whose == _HIS)), said


def test_the_planners_file_its_issuer_edited_is_recorded_as_his_change(monkeypatch):
    """The planner wrote and reviewed the file, then its issuer edited it: the review read another text, so his go
    admits it as his, and the record says the review it carries did not read this text, claiming no authorship."""
    e = _engine(None)
    with monkeypatch.context() as m:
        splits_before_the_draft_gate(m)
        _goal(e)
    text = A.render(GOAL, _plan(), {"by": "m", "gate_passed": True, "semantic_covered": True})
    TL._planning.mark_reviewed(text)
    edited = text.replace("opens files and stdin", "opens files, and stdin when none is named", 1)
    assert edited != text and not TL.reviewed(edited)
    out = TL.auto_decompose(e, plan=edited, root_id="kid")
    assert _stands(e, "kid"), out
    why = e.get_critique(TaskId("kid"))["disputes"]["no verdict"]["why"]
    assert _CHANGED in why and _HIS not in why, why


def test_the_planners_file_with_a_finding_waits_for_the_persons_answer(monkeypatch):
    """The planner's own file is what Level 2 checks: under AUTO its open finding is not admitted by the go, nor answered
    by the machine — it goes to the goal's person, and his answer lands the plan with no new authoring."""
    e, g, root, kid, out = _go_under_the_kid(_FOUND, True, monkeypatch, said="go", mode=Mode.AUTO)
    assert out.get("held") and out["open_findings"] == ["counts"] and not _stands(e, "kid"), out
    assert "tell the person" in out["say"] and e.drafts_review("kid").get("persons"), out
    T.dispute_finding(e, "kid", "counts", "the io part's check counts the bytes it opens", "user", draft=True)
    out = TL.auto_decompose(e, root_id="kid", land=True)
    assert _stands(e, "kid"), out
    assert e.get_critique(kid.id)["disputes"]["counts"]["by"] == "user"


def test_the_persons_own_plan_lands_by_his_go_in_any_mode(no_model):
    """No mode decides it: his agent's plan, given whole, is admitted by his go, no model asked."""
    e = _chat_engine(Mode.SOLO)
    out = TL.auto_decompose(e, plan=_filled(TL.plan(e, ASKED)["text"]), user_said="go")
    assert e.graph.get_task(TaskId(out["root_id"])) is not None and not out.get("held"), out


def test_a_move_that_changes_no_split_leaves_the_review_standing(monkeypatch):
    """Who executes a part is no part of what the review read (`review.review_read`)."""
    e, g, root, kid, _ = _go_under_the_kid({"by": "m", "gate_passed": True, "semantic_covered": True}, True,
                                           monkeypatch)
    e.reassign(TaskId("kid.core"), AgentId("exec-2"))
    assert g.get_task(TaskId("kid.core")).assignee == "exec-2" and g.get_task(kid.id).verified


def _crit(name, what):
    return {"name": name, "description": what, "check": [{"behaviour": what, "command": f"./{name}_test", "expect": "OK"}]}
