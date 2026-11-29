"""The go on a plan file whose review the system ran turns the Level-2 gate off under that plan alone. It turned the gate
off for the whole project (`set_settings(l2_gate=0)`), so on a shared graph one split's go changed the gate of every
other goal in it (s20g1; docs/notes/STREAM_PLAN_IN_FORMAT.md G5). A file its customer wrote carries no review: its
split is gated as any other."""
from __future__ import annotations

import json

import pytest

from gfso import tools as T
from gfso import tools_llm as TL
from gfso.core.graph.model import REVIEWED_IN_FILE_KEY
from gfso.core.types import AgentId, Mode, TaskId
from gfso.decompose import artifact as A
from gfso.engine.validation import l2_gate_on
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from tests.test_a_solo_chat_writes_its_own_plan_and_the_person_gives_the_go import ASKED, _filled, no_model  # noqa: F401
from tests.test_a_solo_chat_writes_its_own_plan_and_the_person_gives_the_go import _engine as _chat_engine
from tests.test_the_mode_decides_who_holds_what import _admit, _engine, _goal, _kid


@pytest.fixture(autouse=True)
def _gate_on(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")


def _go_under_the_kid(review: dict, by_the_system: bool):
    e = _engine()
    _goal(e)
    text = A.render(GOAL, _plan(), review)
    if by_the_system:
        TL._planning.mark_reviewed(text)                # …as `plan` records the review it ran over this very text
    TL.auto_decompose(e, plan=text, root_id="kid")
    g = e.graph
    return e, g, g.get_task(TaskId("root")), g.get_task(TaskId("kid"))


def test_a_reviewed_file_turns_the_gate_off_under_its_own_plan_alone():
    e, g, root, kid = _go_under_the_kid({"by": "m", "gate_passed": True}, True)
    assert g.get_active_children(kid.id), "the file's plan stands under the kid"
    assert not l2_gate_on(g, kid) and not l2_gate_on(g, g.get_active_children(kid.id)[0])
    assert l2_gate_on(g, root), "the other plan of the graph keeps its gate"
    assert g.setting("l2_gate") != "0", "the project's own switch is untouched"


def test_a_split_changed_after_the_go_is_gated_again():
    """The review read the splits the file held; a part added after the go (a repair, a split after contact) is a split it
    never read, and passed ungated under the whole plan (11-15 handoffs: the plan file's go turned L2 off for later
    splits)."""
    e, g, root, kid = _go_under_the_kid({"by": "m", "gate_passed": True}, True)
    crit = kid.spec.criteria[0].name
    made = T.create_task(e, task_id="kid.late", parent_id="kid", covers=[crit],
                  spec={"name": "late part", "description": "added after the go",
                        "criteria": [{"name": "l1", "description": "late part holds",
                                      "check": [{"behaviour": "it holds", "command": "./late_test", "expect": "OK"}]}]})
    late = g.get_task(TaskId("kid.late"))
    assert late is not None, made
    assert late in g.get_active_children(kid.id)
    assert l2_gate_on(g, kid), "the split changed after the go keeps no ungated review"
    assert l2_gate_on(g, late), "a node the file never held is gated"
    other = next(c for c in g.get_active_children(kid.id) if str(c.id) != "kid.late")
    assert not l2_gate_on(g, other), "a part the file held, unchanged, stands on its review"


def test_a_file_with_no_review_is_gated_as_any_split():
    e, g, root, kid = _go_under_the_kid({}, False)
    assert l2_gate_on(g, kid)


def test_a_review_line_in_the_file_is_no_review():
    """`[review] by = …` in the agent's own file turned the gate off: only the system's own record of its review counts."""
    e, g, root, kid = _go_under_the_kid({"by": "me", "gate_passed": True}, False)
    assert l2_gate_on(g, kid)


def _crit(name, what):
    return {"name": name, "description": what, "check": [{"behaviour": what, "command": f"./{name}_test", "expect": "OK"}]}


def test_a_repair_naming_the_same_parts_with_new_contracts_is_gated_again():
    """A re-admission naming the same children, their contracts rewritten, is a split the file's review never read
    (critic over f25c1593: compared by child ids alone it stayed ungated)."""
    e, g, root, kid = _go_under_the_kid({"by": "m", "gate_passed": True}, True)
    crits = [c.name for c in kid.spec.criteria]
    _admit(e, "kid", _kid("kid.core", crits, _crit("c1", "counts bytes"), _crit("cnew", "a new obligation")),
           _kid("kid.io", crits, _crit("i9", "something else entirely")))
    assert sorted(str(c.id) for c in g.get_active_children(kid.id)) == ["kid.core", "kid.io"]
    assert l2_gate_on(g, g.get_task(kid.id)), "the rewritten split stands on no review"


def test_the_persons_own_plan_keeps_their_agents_later_splits_theirs(no_model):
    """In solo in_chat the plan's review is the person's own reading of their own agent's plan: a split that agent makes
    after the go is theirs as well, never held for the system's model (tools_llm `_built_from_a_file`)."""
    e = _chat_engine(Mode.SOLO)
    out = TL.auto_decompose(e, plan=_filled(TL.plan(e, ASKED)["text"]), user_said="go")
    g, rid = e.graph, out["root_id"]
    assert TL.holds_its_work(e, rid)
    crits = [c.name for c in g.get_task(TaskId(rid)).spec.criteria]
    _admit(e, rid, _kid("a", crits, _crit("a1", "a holds")), _kid("b", crits[:1], _crit("b1", "b holds")))
    assert not l2_gate_on(g, g.get_task(TaskId(rid)))


def test_a_record_of_the_older_form_outlives_the_next_go():
    """A go on another goal rewrote the record and dropped the roots an older record held (critic over f25c1593)."""
    e, g, root, kid = _go_under_the_kid({"by": "m", "gate_passed": True}, True)
    e._storage.store_setting(REVIEWED_IN_FILE_KEY, json.dumps(["root"]))
    assert not l2_gate_on(g, root)
    e.reviewed_in_its_file("kid")
    assert not l2_gate_on(g, root), "the older record's root still stands on its review"
    assert "kid" in json.loads(g.setting(REVIEWED_IN_FILE_KEY))["splits"], "the new go recorded its own splits"


def test_a_move_that_changes_no_split_leaves_the_review_standing():
    """Who executes a part is no part of what the review read (`review.review_read`): a reassignment mid-run re-gated a
    plan built from a file and held both its parts on a review of the system's model (critic over 8f175c3d)."""
    e, g, root, kid = _go_under_the_kid({"by": "m", "gate_passed": True}, True)
    e.reassign(TaskId("kid.core"), AgentId("exec-2"))
    assert g.get_task(TaskId("kid.core")).assignee == "exec-2"
    assert not l2_gate_on(g, g.get_task(kid.id))
