"""A go refused leaves the project as it was: no root issued, no part, nothing to start. The root and its split land by two
writes, and a refusal met between them left the goal issued whole: its executor worked it as one piece, the plan's parts
gone, under an answer saying nothing is kept. So a root is posed with its split (`Engine.assign_task`), in every form of
the go: held, it is held whole, on what the review of the two left open, and the split then lands over that same review.
Each finding stays whose it is (§9.7): the split's its executor's or his person's, and no one else's landing takes the
held goal over.

CONTROLS (each run, each red): the root posed with no split → every held go's; its
key read without the split → the next file's; the split's admission taking any review of its root's creation → the
unread split's; the held root landed as its caller's → the agent's landing; its findings its poser's → the open plan's."""
from __future__ import annotations

import pytest

from gfso import tools_llm as TL
from gfso.config import CALLER, STANDING
from gfso.critic import runner as R
from gfso.decompose import artifact as A
from tests.support import written
from tests.engines import _engine
from tests.test_every_authoring_lands_through_the_gate import Checker
from tests.test_an_agents_go_starts_a_plan_with_parts import (AGENT, CLEAN, GOAL, OPEN, ROOT, SPLIT, door, gate_on, mcp, served,  # noqa: F401
                                                              parts, the_file)

OWN = {"obligation": "g holds on an empty input", "admits": "a crash"}
PART = {"part": "root.a", "obligation": "[root.a] a holds twice", "admits": "a second run fails", "carried": True}
CONFLICT = {"between": ["root.a", "root.b"], "why": "both write g"}
UNHEARD = {k: v for k, v in CLEAN.items() if k not in ("semantic_covered", "criteria_verdicts")}
#: what a plan's review may leave open, by the kind of the finding
LEFT = {"a criterion": OPEN, "a conflict": {**CLEAN, "semantic_covered": False, "conflicts": [CONFLICT]},
        "a part's": {**CLEAN, "semantic_covered": False, "undecided_obligations": [PART]},
        "the goal's own": {**CLEAN, "semantic_covered": False, "undecided_obligations": [OWN]},
        "the goal's own and a part's": {**OPEN, "undecided_obligations": [OWN, PART]}, "no verdict": UNHEARD}


def _nothing(e):
    e.wait_idle()
    assert not e.all_tasks() and not e.audit_log(), [(str(x.task_id), x.signal) for x in e.audit_log()]
    e.stop()


@pytest.mark.parametrize("who", [AGENT, STANDING], ids=["agent", "person"])
@pytest.mark.parametrize("left", LEFT)
def test_a_go_held_on_its_review_issues_nothing(who, left):
    e = _engine()
    out = door(who, "auto_decompose", e, plan=the_file(LEFT[left]))
    assert out["refused"] and out["error"], out
    _nothing(e)


def _words(monkeypatch):
    monkeypatch.setattr(R, "words_decided", lambda *a: ({}, (OWN,)))


def _checks(monkeypatch):
    def no(*a, **k):
        raise ValueError("a check can run on no work")
    monkeypatch.setattr(TL, "checks_over_the_base", no)


def _no_place(monkeypatch):
    monkeypatch.setattr(TL, "unvalidatable", lambda *a: [("exec-1", "no repository")])


BARE = {**SPLIT, "subtasks": [{**SPLIT["subtasks"][0], "criteria": []}, SPLIT["subtasks"][1]]}
#: every other refusal a go on a plan file gives: (what the go is given, what it meets, a word of the refusal)
REFUSED = {
    "a goal the person accepts": (dict(issuer="user"), None, "the go is the person's"),
    "another party holds it": (dict(assignee="elsewhere-agent", issuer="system"), None, "does not sign as"),
    "a plan no planner of the system's wrote, for its executor": (dict(plan=A.render("Another g.", SPLIT, {}),
                                                                       assignee="exec-1"), None, "does not sign as"),
    "a request beside the file": (dict(request="another goal"), None, "differs from the goal"),
    "a spec beside the file": (dict(spec=SPLIT, assignee="exec-1"), None, "not both"),
    "an unmapped criterion": (dict(plan={**SPLIT, "mappings": []}), None, "refused as it stands"),
    "a part with no criterion": (dict(plan=BARE), None, ""),
    "a check that cannot run": ({}, _checks, "can run on no work"),
    "words the plan does not carry": (dict(user_said="and on an empty input"), _words, "no criterion of the plan carries"),
    "no place to validate in": ({}, _no_place, "no delivery is validated"),
    "a file that does not read": (dict(plan="format = 3\n"), None, ""),
}


@pytest.mark.parametrize("why", REFUSED)
def test_every_other_refusal_issues_nothing(monkeypatch, why):
    kw, meets, says = REFUSED[why]
    if meets:
        meets(monkeypatch)
    kw = {**kw, "plan": the_file(CLEAN, p) if isinstance(p := kw.get("plan", SPLIT), dict) else p}
    e = _engine()
    out = door(AGENT, "auto_decompose", e, **kw)
    assert out.get("error") and says in out["error"], out
    _nothing(e)


def test_parts_with_one_executor_are_refused_before_the_goal(monkeypatch):
    e = _engine()
    e.workforce.publish_executor_pool({"exec-1": "p"})
    out = door(AGENT, "auto_decompose", e, plan=the_file(CLEAN))
    assert "Register a second executor" in out["error"], out
    _nothing(e)


def test_a_go_while_the_plan_is_written_is_refused():
    e = _engine()
    with e.authorings.holding("root"):
        out = door(AGENT, "auto_decompose", e, plan=the_file(CLEAN))
    assert out.get("error"), out
    _nothing(e)


@pytest.mark.parametrize("again", ["land", "the same go"])
@pytest.mark.parametrize("left", LEFT)
def test_answered_by_the_person_the_goal_and_its_parts_land_as_one(monkeypatch, left, again):
    """What held the go is answered once, on the goal it did not issue, and no model reads the plan again."""
    monkeypatch.setattr(TL, "review_decomposition", lambda *a, **k: pytest.fail("the plan was read again"))
    e, text = _engine(), the_file(LEFT[left])
    held = door(STANDING, "auto_decompose", e, plan=text)
    for key in held["open_findings"] or ["no verdict"]:
        said = door(STANDING, "dispute_finding", e, "root", key, why="contact decides it: the parts are small, the run shows it", draft=True)
        assert not said.get("error"), said
    out = door(STANDING, "auto_decompose", e, **({"root_id": "root", "land": True} if again == "land" else {"plan": text}))
    assert not out.get("error") and [str(k.id) for k in parts(e)] == ["root.a", "root.b"], out
    assert all(d["by"] == "user" for d in e.get_critique(ROOT)["disputes"].values())
    e.stop()


WHY = "contact decides it: the parts are small, the run shows it"


def test_an_agent_neither_answers_nor_lands_what_holds_the_persons_go(served, monkeypatch):
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker(names=("g",)))
    e, call = served
    call(None, "auto_decompose", plan=the_file(OPEN))
    answer = {"task_id": "root", "criterion": "g", "why": WHY, "draft": True}
    for _ in range(2):
        assert "does not sign as user" in call("engineering", "auto_decompose", root_id="root", land=True)
        assert "'engineering' is neither" in call("engineering", "dispute_finding", **answer)
    call("engineering", "review_decomposition", task_id="root", draft=True)     # …nor reads it away
    assert e.open_l2_findings(ROOT, draft=True) == ["g"] and e.drafts.record("root")["party"] == "user"
    assert not e.all_tasks() and not e.audit_log()

    # …and it is still the person's: he answers, and the landing the held go named is taken
    assert "accepted" in call(None, "dispute_finding", **answer)
    said = call(None, "auto_decompose", root_id="root", land=True)
    assert [str(k.id) for k in parts(e)] == ["root.a", "root.b"], said


def test_the_person_takes_back_his_held_go_at_the_door(served):
    e, call = served
    call(None, "auto_decompose", plan=the_file(OPEN))
    said = call(None, "auto_decompose", root_id="root", withdraw=True)
    assert "refused" not in said and not e.drafts.ids() and not e.authorings.kept, said


@pytest.mark.parametrize("who,name,kw", [(STANDING, None, {"assignee": "user"}),
                                         (AGENT, "engineering", {"assignee": "engineering", "issuer": "system"})],
                         ids=["person", "agent"])
def test_a_split_nobody_read_is_not_admitted_on_an_answer_to_another_plan(served, who, name, kw):
    """A goal given as one piece, its go answering that no review read it; then a plan of its parts whose review could not
    be had: that silence is another, and nobody answered it."""
    e, call = served
    call(name, "auto_decompose", plan=A.render(GOAL, {**SPLIT, "subtasks": [], "mappings": [], "accepted_risks": [],
                                                      "whole_fits_one_session": True}, {}), **kw)
    assert e.get_critique(ROOT)["disputes"], "the go answered it"
    said = call(name, "auto_decompose", plan=the_file(UNHEARD))
    assert not parts(e) and "could not be had" in said, said


def test_the_next_file_of_the_same_goal_is_read_anew():
    """Answered on one plan, the goal is not issued over another whose own finding nobody answered."""
    e = _engine()
    door(STANDING, "auto_decompose", e, plan=the_file(OPEN))
    door(STANDING, "dispute_finding", e, "root", "g", why=WHY, draft=True)
    other = {**SPLIT, "subtasks": [{**k, "description": k["description"] + " anew"} for k in SPLIT["subtasks"]]}
    out = door(STANDING, "auto_decompose", e, plan=the_file(LEFT["a conflict"], other))
    assert out["held"] and any(k.startswith("conflict") for k in out["open_findings"]), out
    _nothing(e)


@pytest.mark.parametrize("name", ["engineering", None], ids=["agent", "person"])
def test_an_open_plan_held_on_its_split_issues_nothing(served, monkeypatch, name):
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient", names=("g",)))
    e, call = served
    said = call(name, "auto_decompose", request=GOAL, spec=SPLIT, open_plan=True, assignee="exec-1")
    assert e.open_l2_findings(ROOT, draft=True) == ["g"] and "delete_project" not in said, said
    assert not e.all_tasks() and not e.audit_log()
    assert "'engineering' is neither" in call("engineering", "dispute_finding", task_id="root", criterion="g", why=WHY)


@pytest.mark.parametrize("who", [AGENT, STANDING], ids=["agent", "person"])
def test_a_plain_request_held_on_its_split_issues_nothing(monkeypatch, who):
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient", names=("g",)))
    monkeypatch.setattr(TL._decompose, "decompose_spec", lambda *a, **k: SPLIT)
    monkeypatch.setattr(TL._decompose, "_repaired_before_build", lambda spec, *a, **k: spec)
    e = _engine()
    token = CALLER.set(who)
    try:
        out = written(TL.TOOLS["auto_decompose"], e, GOAL)
    finally:
        CALLER.reset(token)
    assert out["refused"] and out["held"] and out["open_findings"] == ["g"] and "delete_project" not in out["error"], out
    _nothing(e)


def test_a_finding_is_answered_by_whose_it_is():
    """The split's by its executor or his person, the goal's own by who posed it — the machine answers none of those."""
    e = _engine()
    held = door(STANDING, "auto_decompose", e, plan=the_file(LEFT["the goal's own and a part's"]))
    assert [e.whose_finding(ROOT, k) for k in held["open_findings"]] == ["exec-1", "user", "exec-1"], held["open_findings"]
    e.stop()


def test_an_answer_short_of_all_lands_nothing():
    e = _engine()
    door(STANDING, "auto_decompose", e, plan=the_file(LEFT["the goal's own and a part's"]))
    door(STANDING, "dispute_finding", e, "root", "g", why="contact decides it: the parts are small, the run shows it", draft=True)
    assert door(STANDING, "auto_decompose", e, root_id="root", land=True)["held"]
    _nothing(e)


def test_the_lift_named_for_another_partys_split_starts_the_goal():
    e, text = _engine(), A.render("Another g.", SPLIT, {})
    out = door(AGENT, "auto_decompose", e, plan=text, assignee="exec-1")
    assert "assignee='engineering', issuer='system'" in out["error"], out
    out = door(AGENT, "auto_decompose", e, plan=text, assignee="engineering", issuer="system")
    assert not out.get("error") and len(parts(e)) == 2, out
    e.stop()
