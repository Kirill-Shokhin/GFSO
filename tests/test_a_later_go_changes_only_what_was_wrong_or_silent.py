"""WHAT A LATER GO OVER A HELD ONE LEAVES, CELL BY CELL. Before a go's checks stopping it was kept beside the act held there, a
part of a standing goal built the held plan where the later go was landed, or built nothing and said nothing where it was
given: those cells alone changed. `before` states what the engine at 76252941 did in each, `now` the two named changes; every
other cell is as it was — nothing held or refused there is released, and nothing built there is held.

CONTROLS (each run, each red): keep the act by `Drafts.pick` (`build.authoring`) → the landings on a part; let the go wait on
an act its plan holds every part of (`Engine.waits_on_the_held`) → the unread reviews of the same split; wait on no act →
the silent cells; ask again what was answered before the later go took the place (`critic.runner._without_the_answered`) → the
answered part's finding; take any party's act for the giver's (`Engine.go_slot`) → the other party's."""
from __future__ import annotations

import pytest

from gfso import tools_llm as TL
from gfso.config import STANDING
from gfso.core.graph.review import NO_VERDICT
from gfso.core.types import TaskId
from gfso.decompose import planning as P
from tests.engines import _engine
from tests.test_an_agents_go_starts_a_plan_with_parts import AGENT, door, gate_on, parts, the_file  # noqa: F401
from tests.test_every_authoring_lands_through_the_gate import Checker
from tests.test_a_go_given_again_is_held_on_the_plan_it_is_given_on import (READ, WHY, gap, refused_by_its_checks, short,
                                                                            wanting)
from tests.test_a_stopped_go_landed_later_builds_its_own_plan import UNREAD, split, standing_goal

#: {what A's review left: (that review, the key it is answered by)}
FOUND = {
    "a criterion": (short(criteria_verdicts=wanting("nothing pins how they meet")), "g"),
    "a part's text": (short(undecided_obligations=[gap("a footer", part="a1")]), "undecided: a footer"),
    "the goal": (short(undecided_obligations=[gap("a header")]), "undecided: a header"),
    "a conflict": (short(conflicts=[{"between": ["a1", "a2"], "why": "both write f"}]), "conflict: a1, a2 — both write f"),
    "unread": (UNREAD, NO_VERDICT),
}
#: {B's parts beside A's a1, a2: (whose text they carry, their ids)}
PARTS = {"the same split": ("A", ("a1", "a2")), "the same ids": ("B", ("a1", "a2")), "one shared": ("B", ("a1", "b2")),
         "others": ("B", ("b1", "b2"))}
NODES = {"a part": "kid", "a goal": "root"}
GIVERS = {"a person": STANDING, "an agent": AGENT}
#: how B comes, and whether its checks stopped it before
ENTRIES = {"given": False, "given again": True, "landed": True}
ANSWERED = ["never", "before B", "after B"]
#: B as its review read it, or its text changed since, so that its go alone admits it and a landing reads it anew
HOW = ["reviewed", "handed in"]

HELD_ON_A, BUILT_A, BUILT_B, SILENT = "held on A's finding", "A's parts built", "B's parts built", "nothing built, nothing said"


def before(node: str, found: str, ids: str, answered: bool, entry: str, how: str) -> str:
    """The outcome at 76252941."""
    if node == "a goal":
        # …a plan with no review of its own, admitted by its go, leaves what A's found standing; a landing reads the plan anew,
        # and the goal's own finding stands while the goal does
        stands = found != "unread" and (entry != "landed" or found == "the goal")
        return HELD_ON_A if how == "handed in" and stands and not answered else BUILT_B
    if entry == "landed":
        return BUILT_A if answered else HELD_ON_A
    if ids in ("one shared", "others"):
        return SILENT
    return BUILT_B if answered or found == "unread" else HELD_ON_A


def now(was: str, answered: bool) -> str:
    """Where it was wrong — A built under a go on B — B is built; where it was silent, the go says what it waits on, or is built."""
    return BUILT_B if was == BUILT_A or was == SILENT and answered else HELD_ON_A if was == SILENT else was


@pytest.mark.parametrize("giver", GIVERS)
@pytest.mark.parametrize("node", NODES)
@pytest.mark.parametrize("found", FOUND)
@pytest.mark.parametrize("ids", PARTS)
@pytest.mark.parametrize("entry", ENTRIES)
def test_each_cell_is_as_it_was_but_the_wrong_and_the_silent(monkeypatch, giver, node, found, ids, entry):
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker(names=("g",)))
    got, want = {}, {}
    for answered in ANSWERED if ENTRIES[entry] else ANSWERED[:2]:
        for how in HOW:
            took, got[answered, how] = outcome(monkeypatch, giver, node, found, ids, entry, answered, how)
            want[answered, how] = now(before(node, found, ids, took, entry, how), took)
    assert got == want


def outcome(monkeypatch, giver, node, found, ids, entry, answered, how) -> tuple:
    """(did the door take the giver's answer to A's finding?, what came of B) — A held, B given or stopped, by one giver."""
    who, on, (review, key), (tag, kids) = GIVERS[giver], NODES[node], FOUND[found], PARTS[ids]
    e, took = _engine(), False
    if on == "kid":
        standing_goal(monkeypatch, e)
        if who is AGENT:
            door(STANDING, "reassign", e, "kid", "engineering")
    named = dict(assignee="engineering", issuer="system") if who is AGENT and on == "root" else {}
    go = lambda **kw: door(who, "auto_decompose", e, root_id=on, **kw, **({} if "land" in kw else named))

    def answer() -> bool:
        said = dict(kind="not_demanded", cites="Make g hold") if key.startswith("undecided") else {}
        return not door(who, "dispute_finding", e, on, key, WHY, draft=True, **said).get("error")
    a, b = the_file(review, split("A", "a1", "a2")), the_file(READ, split(tag, *kids))
    b = b.replace(f" of {tag}", f" of {tag}, as he wrote it", 1) if how == "handed in" else b
    assert go(plan=a).get("held")
    if answered == "before B":
        took = answer()
    if ENTRIES[entry]:
        refused_by_its_checks(monkeypatch, go, b)
    if answered == "after B":
        took = answer()
    out = go(land=True) if entry == "landed" else go(plan=b)
    stands = {str(k.id): k.spec.description for k in parts(e, on)} if e.graph.get_task(TaskId(on)) else {}
    kept = e.authorings.kept_record(on).get("build", {}).get("plan")
    e.stop()
    if stands:
        # …A's text and B's are one where B is the same split: told apart where B was written by hand
        mine = {f"{on}.{i}": f"{i} of {tag}" for i in kids}
        ours = list(stands) == list(mine) and all(stands[i].startswith(t) for i, t in mine.items())
        return took, BUILT_B if ours and (how == "reviewed" or any("as he wrote it" in d for d in stands.values())) else BUILT_A
    if not out.get("error"):
        return took, SILENT
    left = out.get("open_findings") or ([NO_VERDICT] if NO_VERDICT in out["error"] else [])
    assert out.get("held") and left == [key], out
    if on == "kid" and ids in ("one shared", "others") or entry == "landed" and on == "kid":
        # …said aloud: the finding, whose it is, and both lifts
        assert str(P.kept(a)) in out["error"] and {"answer", "withdraw_held"} <= set(out["lifts"]) and kept == str(P.kept(b)), out
    return took, HELD_ON_A


@pytest.mark.parametrize("answered", [True, False], ids=["answered", "open"])
@pytest.mark.parametrize("entry", ENTRIES)
@pytest.mark.parametrize("first,second", [("a person", "an agent"), ("an agent", "a person")])
def test_another_partys_held_act_is_none_of_this_gos(monkeypatch, first, second, entry, answered):
    """The part handed on while A is held: B is built by its go, a landing is refused while A stands there, and A stays its
    party's to the end — as at 76252941. B's step says nothing of A as its own; A's holder keeps his."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker(names=("g",)))
    e, names = _engine(), {"a person": "user", "an agent": "engineering"}
    standing_goal(monkeypatch, e)
    go = lambda who, **kw: door(GIVERS[who], "auto_decompose", e, root_id="kid", **kw)
    door(STANDING, "reassign", e, "kid", names[first])
    a, b = the_file(FOUND["a criterion"][0], split("A", "a1", "a2")), the_file(READ, split("B", "b1", "b2"))
    assert go(first, plan=a).get("held")
    if answered:
        door(GIVERS[first], "dispute_finding", e, "kid", "g", WHY, draft=True)
    door(STANDING, "reassign", e, "kid", names[second])
    if ENTRIES[entry]:
        refused_by_its_checks(monkeypatch, lambda plan: go(second, plan=plan), b)
        for reader in GIVERS:
            steps = {s["performed_by"]: s for s in door(GIVERS[reader], "next_steps", e)["steps"] if "open_findings" in s}
            his, theirs = steps[names[second]], steps[names[first]]
            told = lambda s: (s["open_findings"], s["plan"], s["go_plan"], s["over_held"], s["awaits"], sorted(s["lifts"]))
            assert told(his) == ([], str(P.kept(b)), str(P.kept(b)), False, "a new plan", ["again"]), his
            assert his["lifts"]["again"]["plan"] == str(P.kept(b)) and his["call"] == his["lifts"]["again"]
            assert told(theirs)[:5] == ([] if answered else ["g"], str(P.kept(a)), str(P.kept(a)), False,
                                        "answered" if answered else "answers to 1"), theirs
            assert his["mine"] == (reader == second) and theirs["mine"] == (reader == first)
    out = go(second, land=True) if entry == "landed" else go(second, plan=b)
    stands = {k.spec.description for k in parts(e, "kid")}
    assert (out.get("error") and not stands and names[first] in out["error"]) if entry == "landed" else (
        stands == {"b1 of B", "b2 of B"}), (out, stands)
    assert e.drafts.ids("kid") == [f"kid#split#{names[first]}"] and not any("replaced" in r["ended"] for r in e.drafts.ended())
    assert (e.authorings.kept_record("kid") != {}) == (entry == "landed")
    e.stop()


def test_on_a_goal_another_partys_go_is_refused_and_the_step_is_the_held_gos(monkeypatch):
    e = _engine()
    a, b = the_file(FOUND["a criterion"][0], split("A", "a1", "a2")), the_file(READ, split("B", "b1", "b2"))
    assert door(STANDING, "auto_decompose", e, plan=a).get("held")
    out = door(AGENT, "auto_decompose", e, plan=b, assignee="engineering", issuer="system")
    step, = [s for s in door(AGENT, "next_steps", e)["steps"] if "open_findings" in s]
    e.stop()
    assert "the goal on root is user's" in out["error"], out
    assert (step["performed_by"], step["mine"], step["open_findings"], step["plan"], step["go_plan"], step["over_held"], step["awaits"],
            sorted(step["lifts"])) == ("user", False, ["g"], str(P.kept(a)), str(P.kept(a)), False, "answers to 1",
                                       ["answer", "land", "review", "withdraw"]), step
