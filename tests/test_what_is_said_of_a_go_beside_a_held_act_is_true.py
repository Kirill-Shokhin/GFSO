"""What is said of a go kept beside a held act is true of the act it is said of: two parties' acts held on one part have each
its own step, a withdrawal says nothing landed, a step offers the lifts its door takes, and an answered finding is listed
where it ended, ending only where the later go had to wait for the answer.

CONTROLS (each run, each red): ask `held_before` of the node, not of the act (`Engine.held_before`, `tools._held_step`) → the
first party's step; offer every lift where nothing is held (`tools._held_step`) → the go whose wait is over; list no ended
finding (`critic.runner.review_draft`) → `get_review`; land for whoever asks (`tools_llm._lands_a_held_act`) → another's
landing; end an answered finding at every replacement (`Engine._keeps`) → the same parts reworded."""
from __future__ import annotations

import pytest

from gfso.config import STANDING
from gfso.decompose import planning as P
from tests.test_an_agents_go_starts_a_plan_with_parts import AGENT, door, gate_on, the_file  # noqa: F401
from tests.test_a_go_given_again_is_held_on_the_plan_it_is_given_on import READ, WHY, gap, refused_by_its_checks, short
from tests.test_a_stopped_go_landed_later_builds_its_own_plan import OPEN_A, a_node, built, held, node, split  # noqa: F401

A, B = (lambda: the_file(OPEN_A, split("A", "a1", "a2"))), (lambda: the_file(READ, split("B", "b1", "b2")))


@pytest.fixture
def kid(monkeypatch):
    at = a_node(monkeypatch, "kid")
    yield at
    at[0].stop()


def by_agent(e):
    """The part handed to the agent: (his go on it, his step and any other's by whose it is, as he reads them)."""
    door(STANDING, "reassign", e, "kid", "engineering")
    return lambda **kw: door(AGENT, "auto_decompose", e, root_id="kid", **kw)


def steps(e, reader) -> dict:
    return {s["performed_by"]: s for s in door(reader, "next_steps", e)["steps"] if "open_findings" in s}


def test_a_later_go_taken_back_says_nothing_landed_in_the_first_ones_place(held):
    e, on, go, answer, stands = held
    answer()
    conflict = short(conflicts=[{"between": ["b1", "b2"], "why": "both write f"}])
    later = the_file(conflict, split("B", "b1", "b2"))
    assert go(plan=later).get("held")
    out = go(withdraw=True)
    said, = out["ended"]
    assert out.get("withdrawn") and not stands() and "landed" not in said, out
    assert str(P.kept(A())) in said and f"replaced by its author's go on {P.kept(later)}" in said, said


@pytest.mark.parametrize("later", ["stopped", "waiting"])
def test_each_partys_step_is_of_his_own_act(monkeypatch, kid, later):
    e, _, go, *_ = kid
    assert go(plan=A()).get("held")
    his = by_agent(e)
    assert his(plan=the_file(OPEN_A, split("A2", "c1", "c2"))).get("held")
    refused_by_its_checks(monkeypatch, his, B()) if later == "stopped" else his(plan=B())
    for reader in (STANDING, AGENT):
        persons, agents = (steps(e, reader)[who] for who in ("user", "engineering"))
        assert (persons["over_held"], sorted(persons["lifts"])) == (False, ["answer", "land", "review", "withdraw"]), persons
        assert "held there before it" not in persons["directive"] and persons["open_findings"] == ["g"], persons
        assert (agents["over_held"], sorted(agents["lifts"])) == (True, ["answer", "land", "review", "withdraw_held"]), agents
        assert "held there before it" in agents["directive"], agents


def test_a_go_whose_wait_was_taken_back_offers_only_what_its_door_takes(kid):
    e, on, go, _, stands = kid
    go(plan=A())
    assert go(plan=B()).get("held") and go(withdraw=True).get("withdrawn")
    it = steps(e, STANDING)["user"]
    assert it["awaits"] == "answered" and it["call"] in it["lifts"].values() and it["lifts"], it
    for lift in it["lifts"].values():
        said = {"why": WHY} if lift["verb"] == "dispute_finding" else {}
        out = door(STANDING, lift["verb"], e, **{k: v for k, v in lift.items() if k != "verb"}, **said)
        assert not out.get("error"), (lift, out)
    assert stands() == built(on, "b1", "b2")


def test_the_answered_finding_is_listed_where_it_ended(kid):
    e, on, go, _, stands = kid
    go(plan=the_file(short(undecided_obligations=[gap("a header")]), split("A", "a1", "a2")))
    door(STANDING, "dispute_finding", e, on, "undecided: a header", WHY, draft=True, kind="not_demanded", cites="Make g hold")
    assert not go(plan=B()).get("error") and stands() == built(on, "b1", "b2")
    gone, = door(STANDING, "get_review", e, on)["review"]["ended"]
    assert gone["obligation"] == "a header" and gone["why"].startswith("answered"), gone


@pytest.mark.parametrize("answered", [True, False], ids=["answered", "open"])
def test_another_partys_landing_is_refused_naming_whose_the_held_act_is(monkeypatch, kid, answered):
    e, on, _, _, stands = kid
    his = by_agent(e)
    his(plan=A())
    if answered:
        door(AGENT, "dispute_finding", e, on, "g", WHY, draft=True)
    refused_by_its_checks(monkeypatch, his, B())
    out = door(STANDING, "auto_decompose", e, root_id=on, land=True)
    assert "the act held on kid is engineering's to land" in out["error"] and not out.get("held") and not stands(), out


def test_an_answered_finding_ends_only_where_the_later_go_waited_for_the_answer(kid):
    """A plan of the held one's very parts waits on nothing: an answer given of a part's text is asked again of its new one."""
    e, on, go, _, stands = kid
    key = "undecided: a footer"
    go(plan=the_file(short(undecided_obligations=[gap("a footer", part="kid.a1")]), split("A", "a1", "a2")))
    door(STANDING, "dispute_finding", e, on, key, WHY, draft=True, kind="not_demanded", cites="Make g hold")
    out = go(plan=the_file(READ, split("B", "a1", "a2")))
    assert out.get("held") and out["open_findings"] == [key] and "re-asked because" in out["error"] and not stands(), out
