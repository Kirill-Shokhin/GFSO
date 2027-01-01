"""A held go taken back takes nothing of its giver's later go on another plan, kept since its checks stopped it (§12.16 (ii):
his own state, his own move): it stands, with what it carried, and lands as it was given. The authoring that would make the
withdrawn act again goes with it, one on the same plan included, and the answer says so.

CONTROLS (each run, each red): let every authoring go with the act (`Engine.withdraw_a_draft`) → the later go; keep every
refused one → the withdrawn plan is built; tell the two goes apart by their files alone (`Engine.held_before`) → one on a
request."""
from __future__ import annotations

import pytest

from gfso.decompose import planning as P
from gfso.mcp.text import work
from tests.test_an_agents_go_starts_a_plan_with_parts import GOAL, gate_on, the_file  # noqa: F401
from tests.test_a_go_given_again_is_held_on_the_plan_it_is_given_on import (ASKED, READ, refused_by_its_checks,
                                                                            the_go_reads)
from tests.test_a_stopped_go_landed_later_builds_its_own_plan import IDS, OPEN_A, built, by_hand, held, node, split  # noqa: F401


@pytest.mark.parametrize("ids", IDS.values(), ids=IDS)
@pytest.mark.parametrize("answered", [True, False], ids=["the first's finding answered", "open"])
def test_the_later_go_stands_and_lands_as_it_was_given(monkeypatch, held, answered, ids):
    the_go_reads(monkeypatch)
    e, node, go, answer, stands = held
    if answered:
        answer()
    text = the_file(READ, split("B", *ids))
    refused_by_its_checks(monkeypatch, lambda **kw: go(**kw, **ASKED), text)
    was = e.authorings.kept_record(node)
    assert go(withdraw=True).get("withdrawn") and not e.drafts.ids()
    assert e.authorings.kept_record(node) == was and was["build"]["plan"] == str(P.kept(text))
    out = go(land=True)
    assert not out.get("error") and stands() == built(node, *ids), (out, stands())
    his = e.get_critique(node)["disputes"]["undecided: a total line"]
    assert (his["why"], his["by"]) == (ASKED["dispute"], "user"), his


def test_the_same_plans_go_leaves_with_it_and_that_is_said(monkeypatch, held):
    """Kept, the plan he took back would be built; given with his words and his reason, it is to be given so again."""
    the_go_reads(monkeypatch)
    e, node, go, answer, stands = held
    text = the_file(OPEN_A, split("A", "a1", "a2"))
    refused_by_its_checks(monkeypatch, lambda **kw: go(**kw, **ASKED), text)
    out = go(withdraw=True)
    assert out.get("withdrawn") and not e.authorings.kept and str(P.kept(text)) in out["ended"][0] and "give that go again" in out["ended"][0], out
    assert out["ended"][0] in work("auto_decompose", out, {}).text() and go(land=True).get("error") and not stands()


@pytest.mark.parametrize("first", ["a request", "by hand", "a plan"])
def test_a_later_go_on_a_request_stands(monkeypatch, node, first):
    e, at, go, answer, stands = node
    if first == "by hand" and at == "root":
        pytest.skip("a goal not standing has no split to hold by hand")
    request = lambda tag, *ids: go(request=f"{GOAL} {tag}", spec=split(tag, *ids), open_plan=True)
    if first == "by hand":
        by_hand(e, at)
    else:
        assert (request("A", "a1", "a2") if first == "a request" else go(plan=the_file(OPEN_A, split("A", "a1", "a2")))).get("held")
    refused_by_its_checks(monkeypatch, lambda plan: request("B", "b1", "b2"), None)
    was = e.authorings.kept_record(at)
    out = go(withdraw=True)
    assert out.get("withdrawn") and "ended" not in out and not e.drafts.ids() and e.authorings.kept_record(at) == was, out
    out = go(land=True)
    assert out["open_findings"] == ["g"] and not stands(), out
    answer()
    assert not go(land=True).get("error") and stands() == built(at, "b1", "b2")
