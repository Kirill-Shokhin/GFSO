"""The step of a kept go says which plan the go was given on (`go_plan`, null on a plain request), beside the file the held
findings are of (`plan`): where his later go was stopped over a held one the two differ, and a page that had `plan` alone
showed the one plan for the other's go.

An act made by hand over the held one after the later go is what `land=true` makes: the step is that act's, and the go it
takes the place of is named in the answer, the feed and the record.

`over_held` says the held act is no go of this step's, in every shape, its withdrawal then under `withdraw_held`; where the later
go waits on that act's review, `awaits` says what of it is missing.

CONTROLS (each run, each red): name the held findings' file as `go_plan` → a go stopped over a held one; leave it out where
the go was on a request → the request's step; read an act made since as the one the go was kept beside
(`Engine.beside_the_kept`), or let the go leave with no exit (`drafts.never_held`) → the act by hand."""
from __future__ import annotations

import copy

import pytest

from gfso import tools_llm as TL
from gfso.config import STANDING
from gfso.decompose import planning as P
from tests.support import criterion
from tests.test_an_agents_go_starts_a_plan_with_parts import GOAL, SPLIT, door, gate_on, the_file  # noqa: F401
from tests.test_a_go_given_again_is_held_on_the_plan_it_is_given_on import READ, refused_by_its_checks
from tests.test_a_stopped_go_landed_later_builds_its_own_plan import OPEN_A, built, by_hand, node, split  # noqa: F401

A, B = (lambda: the_file(OPEN_A, split("A", "a1", "a2"))), (lambda: the_file(READ, split("B", "b1", "b2")))


@pytest.fixture
def at(node):
    """(the person's go on the node, his answer to `g`, the node's step)."""
    e, on, go, answer, _ = node

    def step() -> dict:
        """The kept go's step, the same wherever the frontier is read."""
        mine = lambda out: next(s for s in out["steps"] if s["task_id"] == on and "open_findings" in s)
        it, same = mine(door(STANDING, "next_steps", e)), mine(TL.held_steps(e))
        assert "go_plan" in it and all(it[k] == same[k] for k in ("go_plan", "over_held")), it
        return it
    return go, answer, step


def file(text: str) -> str:
    return str(P.kept(text))


def request(go) -> None:
    """A go on a plain request, its plan written then, held on `g`."""
    assert go(request=GOAL, spec=copy.deepcopy(SPLIT), open_plan=True).get("held")


def test_a_held_go_is_of_the_plan_its_findings_are_of(at):
    go, _, step = at
    go(plan=A())
    assert (step()["plan"], step()["go_plan"]) == (file(A()), file(A()))


def test_a_go_stopped_alone_is_of_its_own_plan_whatever_is_written_after(monkeypatch, at):
    go, _, step = at
    refused_by_its_checks(monkeypatch, go, B())
    P.kept(the_file(READ, split("B repaired", "b1", "b2")))
    assert (step()["plan"], step()["go_plan"]) == (file(B()), file(B()))


@pytest.mark.parametrize("answered", ["never", "before the later go", "after it"])
def test_a_go_stopped_over_a_held_one_is_told_apart_from_it(monkeypatch, at, answered):
    go, answer, step = at
    go(plan=A())
    if answered == "before the later go":
        answer()
    refused_by_its_checks(monkeypatch, go, B())
    if answered == "after it":
        answer()
    assert step()["open_findings"] == (["g"] if answered == "never" else [])
    assert (step()["plan"], step()["go_plan"]) == (file(A()), file(B()))


def test_a_go_on_a_request_has_none_and_one_stopped_over_it_its_own(monkeypatch, at):
    go, _, step = at
    request(go)
    assert step()["go_plan"] is None and "plan" not in step()
    refused_by_its_checks(monkeypatch, go, B())
    assert step()["go_plan"] == file(B()) and "plan" not in step()


def test_a_request_stopped_over_a_held_plan_has_none(monkeypatch, at):
    go, _, step = at
    go(plan=A())
    refused_by_its_checks(monkeypatch, lambda plan: go(request=GOAL, spec=copy.deepcopy(SPLIT), open_plan=True), None)
    assert step()["go_plan"] is None and step()["plan"] == file(A())


WITHDRAWN = {"verb": "auto_decompose", "withdraw": True}


def told(it) -> tuple:
    """What a page tells a step's go and its findings apart by."""
    lift = lambda k: k in it["lifts"] and {k: v for k, v in it["lifts"][k].items() if k != "root_id"} == WITHDRAWN
    return it["over_held"], lift("withdraw_held"), lift("withdraw"), it["awaits"]


@pytest.mark.parametrize("answered", [True, False], ids=["answered", "open"])
@pytest.mark.parametrize("second", ["a plan", "a request"])
@pytest.mark.parametrize("first", ["a plan", "a request", "by hand"])
def test_a_go_its_checks_did_not_stop_waits_and_its_step_says_so(monkeypatch, at, node, first, second, answered):
    """On a part of a standing goal; on a goal not standing it takes the held one's place."""
    (e, on, *_), (go, answer, step) = node, at
    if on == "root":
        pytest.skip("a goal not standing holds one go alone")
    if first == "by hand":
        by_hand(e, on)
    else:
        go(plan=A()) if first == "a plan" else request(go)
    out = go(plan=B()) if second == "a plan" else go(request=GOAL, spec=split("B", "b1", "b2"), open_plan=True)
    waits = "review" if first == "by hand" else "answers to 1"
    assert out.get("held") and "withdraw_held" in out["lifts"] and told(step()) == (True, True, False, waits), (out, step())
    assert (step().get("plan"), step()["go_plan"]) == (file(A()) if first == "a plan" else None, file(B()) if second == "a plan" else None)
    if answered:
        if first == "by hand":
            door(STANDING, "review_decomposition", e, on, draft=True)
        answer()
        assert told(step()) == (True, True, False, "answered") and step()["call"]["land"], step()
        assert "a check can" not in step()["directive"] and "every finding is answered" in step()["directive"]


@pytest.mark.parametrize("second", ["a plan", "a request"])
@pytest.mark.parametrize("first", ["nothing", "a plan", "a request", "by hand"])
def test_the_step_says_whose_the_held_findings_are(monkeypatch, node, at, first, second):
    (e, on, *_), (go, answer, step) = node, at
    part = on == "kid"
    if first == "by hand" and not part:
        pytest.skip("a goal not standing has no split to hold by hand")
    if first == "a plan":
        go(plan=A())
    elif first == "a request":
        request(go)
    elif first == "by hand":
        by_hand(e, on)
    if first in ("a plan", "a request"):
        assert told(step()) == (False, False, True, "answers to 1")
    refused_by_its_checks(monkeypatch, go if second == "a plan" else lambda plan: go(
        request=GOAL, spec=split("B", "b1", "b2"), open_plan=True), B())
    over = first != "nothing"
    waits = ("review" if first == "by hand" else "answers to 1") if over and part else "a new plan"
    assert told(step()) == (over, over, not over, waits), step()


@pytest.mark.parametrize("end", ["landed", "withdrawn"])
@pytest.mark.parametrize("later", ["stopped", "waiting"])
def test_an_act_by_hand_over_the_held_one_after_the_later_go_is_what_the_step_says_lands(monkeypatch, node, at, later, end):
    (e, on, _, _, stands), (go, answer, step) = node, at
    if on == "root":
        pytest.skip("a goal not standing has no split to hold by hand")
    go(plan=A())
    refused_by_its_checks(monkeypatch, go, B()) if later == "stopped" else go(plan=B())
    door(STANDING, "create_task", e, task_id="h1", parent_id=on, assignee="user", covers=["g"], spec={
        "name": "h1", "description": "h1 by hand", "criteria": [criterion("h1_ok", "h1 holds")]})
    his = lambda: (told(step()), step()["go_plan"], step().get("plan"), step()["open_findings"])
    assert his() == ((False, False, True, "review"), None, None, []), step()
    door(STANDING, "review_decomposition", e, on, draft=True)
    assert his() == ((False, False, True, "answers to 1"), None, None, ["g"]), step()
    answer()
    assert his() == ((False, False, True, "answered"), None, None, []) and step()["call"]["land"], step()
    assert file(B()) in step()["directive"], step()
    if end == "withdrawn":
        assert go(withdraw=True).get("withdrawn") and step()["go_plan"] == file(B())
        assert step()["awaits"] == ("answered" if later == "waiting" else "a new plan"), step()
        assert not go(land=True).get("error") and stands() == built(on, "b1", "b2")
        return
    feed, say = [], e.emit_info
    monkeypatch.setattr(e, "emit_info", lambda kind, said, *a, **k: (feed.append(said), say(kind, said, *a, **k))[1])
    out = go(land=True)
    assert set(stands()) == {"h1", f"{on}.a1", f"{on}.a2"} and not e.authorings.kept, out
    gone, = out["ended"]
    assert file(B()) in gone and any("replaced by" in x and file(B()) in x for x in feed), (gone, feed)
    exits = [(r["ended"].split(":")[0], r.get("go_on")) for r in e.drafts.ended(on)]
    assert exits == [("replaced by the act landed on its node", file(B())), ("landed", None)], exits
