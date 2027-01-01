"""A giver's go on another plan, his first one held on a part of a standing goal, states the whole split (§11.5): its parts
are built, or it is refused on what stands open. Composed with the held act, it left that one's parts addressing no
criterion, its admission was refused, and the answer said nothing.

CONTROL (run, red): compose a spec with the held act (`Engine._over_the_held`) → the other parts' go builds nothing and says
nothing; what only the held plan set is built under the later one."""
from __future__ import annotations

import pytest

from gfso.config import STANDING
from gfso.core.types import TaskId
from tests.engines import _engine
from tests.support import criterion
from tests.test_an_agents_go_starts_a_plan_with_parts import door, gate_on, parts, the_file  # noqa: F401
from tests.test_a_go_given_again_is_held_on_the_plan_it_is_given_on import READ, WHY, short
from tests.test_a_stopped_go_landed_later_builds_its_own_plan import IDS, OPEN_A, a_node, built, held, node, split, standing_goal  # noqa: F401

KID = TaskId("kid")


@pytest.mark.parametrize("ids", IDS.values(), ids=IDS)
@pytest.mark.parametrize("answered", [True, False], ids=["the first's finding answered", "open"])
def test_its_parts_are_built_or_it_is_refused_with_the_reason(held, answered, ids):
    e, node, go, answer, stands = held
    if answered:
        answer()
    out = go(plan=the_file(READ, split("B", *ids)))
    if not stands():
        assert not answered and out.get("held") and out["open_findings"] == ["g"] and "left open: g" in out["error"], out
        assert "dispute_finding" in out["error"] and "land=true" in out["error"], out
        answer()
        out = go(land=True)
    assert not out.get("error") and stands() == built(node, *ids), (out, stands())


def test_a_plan_with_a_finding_of_its_own_is_held_on_it(held):
    e, node, go, answer, stands = held
    answer()
    out = go(plan=the_file(short(conflicts=[{"between": ["b1", "b2"], "why": "both write f"}]), split("B", "b1", "b2")))
    assert out.get("held") and out["open_findings"] == ["conflict: b1, b2 — both write f"] and not stands(), out


@pytest.mark.parametrize("ids", IDS.values(), ids=IDS)
def test_its_own_finding_and_the_held_plans_are_both_named_and_each_answered(monkeypatch, ids):
    """On a part: one answered releases neither the other nor the go. A plan of the held one's very parts is held itself,
    what was found of them standing on it; any other waits, the held plan's finding answered first."""
    e, _, go, answer, stands = a_node(monkeypatch, "kid")
    conflict = f"conflict: {', '.join(ids)} — both write f"
    assert go(plan=the_file(OPEN_A, split("A", "a1", "a2"))).get("held")
    out = go(plan=the_file(short(conflicts=[{"between": list(ids), "why": "both write f"}]), split("B", *ids)))
    assert set(out["open_findings"]) == {"g", conflict} and conflict in out["error"] and set(out["lifts"]["answer"]["criterion"]) == (
        {"g", conflict} if ids == IDS["the same parts"] else {"g"}), out
    answer()
    out = go(land=True)
    assert out["open_findings"] == [conflict] and not stands(), out
    answer(conflict)
    assert not go(land=True).get("error") and stands() == built("kid", *ids)
    e.stop()


def test_a_plan_handed_in_is_built_too(held):
    e, node, go, answer, stands = held
    answer()
    out = go(plan=the_file(READ, split("B", "b1", "b2")).replace("b1 of B", "b1 of B, as he wrote it"))
    assert not out.get("error") and list(stands()) == [f"{node}.b1", f"{node}.b2"], (out, stands())


def test_nothing_only_the_held_plan_set_is_built_under_the_later_one(monkeypatch):
    """The held plan adds a criterion to the part it splits; the later one leaves its contract as it stands."""
    e = _engine()
    standing_goal(monkeypatch, e)
    go = lambda **kw: door(STANDING, "auto_decompose", e, root_id="kid", **kw)
    first, was = split("A", "a1", "a2"), e.graph.get_task(KID).spec
    first["root_criteria"].append(criterion("h", "H holds"))
    first["mappings"].append({"criterion": "h", "child_id": "a1"})
    assert go(plan=the_file(OPEN_A, first)).get("held")
    door(STANDING, "dispute_finding", e, "kid", "g", WHY, draft=True)
    out = go(plan=the_file(READ, split("B", "a1", "a2")))
    now, stands = e.graph.get_task(KID).spec, [k.spec.description for k in parts(e, "kid")]
    e.stop()
    assert not out.get("error") and stands == ["a1 of B", "a2 of B"] and now.criteria == was.criteria, (out, now)
