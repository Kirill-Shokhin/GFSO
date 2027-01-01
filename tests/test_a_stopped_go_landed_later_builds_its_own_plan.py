"""A go its checks stopped while an earlier go of its giver's is held is the later one: landed once the cause is gone, its
plan is what stands, or nothing is and the answer says on what (§11.5). Kept naming no act held beside it, it was read on a
standing node as the older authoring, and the held plan landed in its place.

What the held plan's review found stands on a standing node's split: until it is answered, or the held go is taken back, the
later go waits on it. An act a later go takes the place of leaves as replaced, never as landed, and the answer names it.

CONTROLS (each run, each red): keep the act by `Drafts.pick` (`build.authoring`) → every history on a part of a standing
goal; drop `waits_on_the_held` from the landing, or from the go (`decompose_into`) → the
cells by that door; drop `Drafts.replaces` → the exits."""
from __future__ import annotations

import copy

import pytest

from gfso import tools_llm as TL
from gfso.config import STANDING
from gfso.decompose import planning as P
from gfso.mcp.text import work
from tests.engines import _engine
from tests.support import REGISTER, criterion
from tests.test_an_agents_go_starts_a_plan_with_parts import GOAL, SPLIT, door, gate_on, parts, the_file  # noqa: F401
from tests.test_every_authoring_lands_through_the_gate import Checker
from tests.test_a_go_given_again_is_held_on_the_plan_it_is_given_on import READ, WHY, refused_by_its_checks, short, wanting

OPEN_A = short(criteria_verdicts=wanting("nothing pins how they meet"))
#: {how the second plan's parts are named beside the first's a1, a2: its parts}
IDS = {"other parts": ("b1", "b2"), "one part shared": ("a1", "b2"), "the same parts": ("a1", "a2")}


def split(tag: str, *ids) -> dict:
    """A plan of the parts `ids`, each text saying whose plan it is."""
    spec = copy.deepcopy(SPLIT)
    for part, i in zip(spec["subtasks"], ids):
        part.update(id=i, name=i, description=f"{i} of {tag}")
    return {**spec, "mappings": [{"criterion": "g", "child_id": i} for i in ids]}


def standing_goal(monkeypatch, e) -> None:
    """A goal that stands, its parts `kid` and `sib` held by the person."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    spec = {"name": "g", "description": GOAL, "criteria": [criterion("g", "G holds")]}
    door(STANDING, "create_task", e, task_id="root", assignee="user", spec=spec)
    door(STANDING, "decompose", e, "root", [{"task_id": i, "assignee": "user", "spec": {**spec, "name": i}} for i in ("kid", "sib")],
         accepted_risks=REGISTER, mappings=[{"criterion_name": "g", "child_id": i} for i in ("kid", "sib")])
    monkeypatch.setenv("GFSO_L2_GATE", "1")


def a_node(monkeypatch, node: str) -> tuple:
    """(the engine, the node, the giver's go there, his answer to a finding, what stands)."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient", names=("g",)))
    e = _engine()
    if node == "kid":
        standing_goal(monkeypatch, e)

    def answer(key="g"):
        out = door(STANDING, "dispute_finding", e, node, key, WHY, draft=True)
        assert not out.get("error"), out
    return (e, node, lambda **kw: door(STANDING, "auto_decompose", e, root_id=node, **kw), answer,
            lambda: {str(k.id): k.spec.description for k in parts(e, node)})


@pytest.fixture(params=["kid", "root"], ids=["a part of a standing goal", "a goal not yet standing"])
def node(request, monkeypatch):
    """`a_node`, nothing held on it."""
    at = a_node(monkeypatch, request.param)
    yield at
    at[0].stop()


@pytest.fixture
def held(node):
    """`node`, his go on plan A held on `g`."""
    out = node[2](plan=the_file(OPEN_A, split("A", "a1", "a2")))
    assert out.get("held") and out["open_findings"] == ["g"], out
    return node


def by_hand(e, node: str) -> None:
    """His own split of the node, made by hand and held."""
    door(STANDING, "decompose", e, node, [{"task_id": "h1", "assignee": "user", "covers": ["g"], "spec": {
        "name": "h1", "description": "h1 by hand", "criteria": [criterion("h1_ok", "h1 holds")]}}], accepted_risks=REGISTER)
    assert e.drafts.held(node)


def built(node: str, *ids) -> dict:
    """What stands of plan B."""
    return {f"{node}.{i}": f"{i} of B" for i in ids}


@pytest.mark.parametrize("ids", IDS.values(), ids=IDS)
@pytest.mark.parametrize("answered", ["before the later go", "after it", "at the landing"])
def test_the_parts_of_the_later_go_stand(monkeypatch, held, answered, ids):
    e, node, go, answer, stands = held
    if answered == "before the later go":
        answer()
    refused_by_its_checks(monkeypatch, go, the_file(READ, split("B", *ids)))
    if answered == "after it":
        answer()
    out = go(land=True)
    if out.get("error"):            # …the first plan's finding stands by its text on a standing node's split
        assert answered == "at the landing" and out["open_findings"] == ["g"] and "left open: g" in out["error"] and not stands(), out
        answer()
        out = go(land=True)
    assert not out.get("error") and stands() == built(node, *ids), (out, stands())
    assert not e.authorings.kept and not e.drafts.ids()


def test_it_is_held_on_its_own_finding_and_builds_nothing_until_it_is_answered(monkeypatch, held):
    e, node, go, answer, stands = held
    answer()
    conflict = "conflict: b1, b2 — both write f"
    refused_by_its_checks(monkeypatch, go, the_file(short(conflicts=[{"between": ["b1", "b2"], "why": "both write f"}]),
                                                    split("B", "b1", "b2")))
    for _ in range(2):
        out = go(land=True)
        assert out.get("held") and out["open_findings"] == [conflict] and not stands(), out
    answer(conflict)
    assert not go(land=True).get("error") and stands() == built(node, "b1", "b2")


def test_its_cause_standing_still_it_builds_nothing_and_says_why(monkeypatch, held):
    e, node, go, answer, stands = held
    answer()
    text = the_file(READ, split("B", "b1", "b2"))
    refused_by_its_checks(monkeypatch, go, text)
    refused_by_its_checks(monkeypatch, lambda plan: go(land=True), text)
    assert not stands() and not go(land=True).get("error") and stands() == built(node, "b1", "b2")


#: the held plan's review that no reading finished
UNREAD = {**READ, "semantic_covered": None, "semantic_findings": ""}
CELLS = [(OPEN_A, "g", "B", ("a1", "b2")), (OPEN_A, "g", "B", ("b1", "b2")),
         *((review, "no verdict", tag, ids) for review in (UNREAD, {**UNREAD, "unread": ["the parts' texts"]})
           for tag, ids in (("A", ("a1", "a2")), ("B", ("a1", "a2")), ("B", ("a1", "b2")), ("B", ("b1", "b2"))))]


@pytest.mark.parametrize("entry", ["landed", "given once", "given again"])
@pytest.mark.parametrize("lifted", ["answered", "withdrawn"])
@pytest.mark.parametrize("review,key,tag,ids", CELLS)
def test_it_waits_on_what_the_held_plans_review_left(monkeypatch, review, key, tag, ids, lifted, entry):
    """On a part of a standing goal, the held plan's finding unanswered, or its review unread: the later go is not built,
    by whichever door it comes — but a go leaving the very parts an unread review was of, its own review having read them."""
    e, _, go, answer, stands = a_node(monkeypatch, "kid")
    first, text = the_file(review, split("A", "a1", "a2")), the_file(READ, split(tag, *ids))
    assert go(plan=first).get("held")
    enter = (lambda: go(land=True)) if entry == "landed" else lambda: go(plan=text)
    if ids == ("a1", "a2") and entry != "landed":
        if entry == "given again":
            refused_by_its_checks(monkeypatch, go, text)
        assert not enter().get("error") and stands() == {f"kid.{i}": f"{i} of {tag}" for i in ids}
        return e.stop()
    if entry == "given once":
        assert enter().get("held")
    else:
        refused_by_its_checks(monkeypatch, go, text)
    it = next(s for s in door(STANDING, "next_steps", e)["steps"] if s["task_id"] == "kid")
    assert it["awaits"] == ("answers to 1" if key == "g" else "the review again"), it
    for _ in range(2):
        out = enter()
        kept = e.authorings.kept_record("kid")
        assert out.get("held") and not stands() and kept["build"]["plan"] == str(P.kept(text)) and not e.drafts.ended(), out
        for said in (out["error"], it["directive"]):
            assert str(P.kept(first)) in said and "withdraw=true" in said and "dispute_finding" in said and key in said, said
        assert str(P.kept(text)) in out["error"] and out["open_findings"] == (["g"] if key == "g" else []), out
        assert {"answer", "withdraw_held" if first != text else "withdraw"} <= set(out["lifts"]) and out["lifts"] == it["lifts"], out
    answer(key) if lifted == "answered" else go(withdraw=True)
    out = enter()
    assert not out.get("error") and stands() == {f"kid.{i}": f"{i} of {tag}" for i in ids}, (out, stands())
    e.stop()


def exits(e, node: str) -> list:
    return [r["ended"] for r in door(STANDING, "get_review", e, node)["drafts_ended"]]


@pytest.mark.parametrize("how", ["the go itself", "landed later"])
@pytest.mark.parametrize("first", ["a plan", "a request", "by hand"])
def test_what_the_later_go_took_the_place_of_leaves_as_replaced(monkeypatch, node, first, how):
    e, at, go, answer, stands = node
    if first == "by hand" and at == "root":
        pytest.skip("a goal not standing has no split to hold by hand")
    a, text, ids = the_file(OPEN_A, split("A", "a1", "a2")), the_file(READ, split("B", "b1", "b2")), ("a1", "a2")
    if first == "a plan":
        go(plan=a)
    elif first == "a request":
        assert go(request=GOAL, spec=split("A", "a1", "a2"), open_plan=True).get("held")
    else:
        by_hand(e, at)
        door(STANDING, "review_decomposition", e, at, draft=True)
    answer()
    if how == "landed later":
        refused_by_its_checks(monkeypatch, go, text)
    feed, say = [], e.emit_info
    monkeypatch.setattr(e, "emit_info", lambda kind, said, *a, **k: (feed.append(said), say(kind, said, *a, **k))[1])
    out = go(land=True) if how == "landed later" else go(plan=text)
    assert not out.get("error") and stands() == built(at, "b1", "b2"), out
    assert exits(e, at) == [f"replaced by its author's go on {P.kept(text)}: nothing of it was issued",
                            "landed: the act that states it is written"]
    named, = out["ended"]
    assert ("h1" in named and "by hand" in named) if first == "by hand" else all(f"{at}.{i}" in named for i in ids), named
    assert first != "a plan" or str(P.kept(a)) in named, named
    assert any("replaced by" in x for x in feed), feed
    assert named in work("auto_decompose", out, {}).text()


@pytest.mark.parametrize("left", ["landed", "withdrawn"])
def test_while_the_later_go_is_held_itself_the_record_says_nothing_of_either(held, left):
    e, node, go, answer, stands = held
    answer()
    conflict = "conflict: b1, b2 — both write f"
    text = the_file(short(conflicts=[{"between": ["b1", "b2"], "why": "both write f"}]), split("B", "b1", "b2"))
    for _ in range(2):
        out = go(plan=text)
        assert out.get("held") and "ended" not in out and not e.drafts.ended(), out
    if left == "landed":
        answer(conflict)
    out = go(land=True) if left == "landed" else go(withdraw=True)
    assert not out.get("error") and [r["ended"].split()[0].rstrip(":") for r in e.drafts.ended(node)] == ["replaced", left] and len(out["ended"]) == 1, out


def test_the_same_go_given_again_replaces_nothing(held):
    e, node, go, answer, stands = held
    text = the_file(OPEN_A, split("A", "a1", "a2"))
    assert go(plan=text).get("held") and not e.drafts.ended()
    answer()
    out = go(plan=text)
    assert "ended" not in out and exits(e, node) == ["landed: the act that states it is written"], out
