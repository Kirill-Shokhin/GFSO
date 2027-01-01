"""A go held on a finding of its plan is replaced by its giver's next one, on a plan file whose own review leaves nothing
open: no withdrawal before it, the replaced go's exit on the record. Nothing else of his is let past: the same file sent
again, or a file with a finding of its own, answers what stands open. The held step names the file it holds (`plan`).

CONTROLS (each run, each red): drop `_replaces_the_held` from the go → every old finding holds the clean file; drop
`holds_the_go` from it → a file with a finding of its own replaces; drop its comparison with the held file → the same file
sent again lands; drop `reviewed` → a file handed in replaces; drop `plan` from `authoring`'s `keep` → the step names no file."""
from __future__ import annotations

import copy

import pytest

from gfso import tools as T, tools_llm as TL
from gfso.config import STANDING
from gfso.critic import runner as R
from gfso.decompose import planning as P
from gfso.decompose.build import build_graph_live
from tests.engines import _engine
from tests.support import criterion
from tests.test_every_authoring_lands_through_the_gate import Checker
from tests.test_an_agents_go_starts_a_plan_with_parts import (AGENT, CLEAN, OPEN, ROOT, SPLIT, door, gate_on, parts,  # noqa: F401
                                                              the_file)

GAP = {"obligation": "prints a header", "admits": "no header"}
SHORT = {**CLEAN, "semantic_covered": False}
#: a plan's review by what it was read over
FOUND = {"a criterion": OPEN, "two parts": {**SHORT, "conflicts": [{"between": ["a", "b"], "why": "both write f"}]},
         "the goal": {**SHORT, "undecided_obligations": [GAP]}, "a part": {**SHORT, "undecided_obligations": [{**GAP, "part": "a"}]}}


def _reworded(spec):
    spec["subtasks"][0]["description"] += ", sharpened"


def _criterion_added(spec):
    spec["subtasks"][0]["criteria"].append(criterion("a_meets_b"))


REPAIRS = {"read anew alone": lambda spec: None, "a part reworded": _reworded, "a criterion added": _criterion_added}


def held_on(review) -> tuple:
    """(the engine, the plan file) of the person's go held on what `review` found."""
    e, text = _engine(), the_file(review)
    out = door(STANDING, "auto_decompose", e, plan=text)
    assert out.get("held") and len(out["open_findings"]) == 1, out
    return e, text


@pytest.mark.parametrize("repair", REPAIRS.values(), ids=REPAIRS)
@pytest.mark.parametrize("review", FOUND.values(), ids=FOUND)
def test_his_go_on_the_file_his_note_made_lands(monkeypatch, review, repair):
    e, text = held_on(review)
    was = e.drafts.held(ROOT)

    spec = copy.deepcopy(SPLIT)
    repair(spec)
    monkeypatch.setattr(P._decompose, "refine_with", lambda e, g, rid, a, *_, **k: (
        build_graph_live(spec, g, e, root_id=str(rid), assignee=str(a)), (True, None, []))[1])
    monkeypatch.setattr(P, "_review", lambda *a, **k: dict(CLEAN))
    new = door(STANDING, "refine_plan", e, str(P.kept(text)), "mend it")
    assert "path" in new and new["path"] != str(P.kept(text)), new
    out = door(STANDING, "auto_decompose", e, plan=new["path"])
    assert not out.get("error") and len(parts(e)) == 2, out
    left = [r["ended"] for r in e.drafts.ended(ROOT) if r["draft"] == was]
    assert left[0] == f"replaced by its author's go on {new['path']}: nothing of it was issued", left
    assert not e.drafts.ids() and not e.authorings.kept
    e.stop()


def test_a_file_with_a_finding_of_its_own_replaces_nothing():
    e, _ = held_on(FOUND["the goal"])
    spec = copy.deepcopy(SPLIT)
    _reworded(spec)
    out = door(STANDING, "auto_decompose", e, plan=the_file(OPEN, spec))
    assert out.get("held") and "g" in out["open_findings"] and "undecided: prints a header" in out["open_findings"], out
    assert not e.drafts.ended() and e.graph.get_task(ROOT) is None
    e.stop()


def test_a_file_no_review_of_the_systems_read_replaces_nothing():
    """A file handed in carries no review of its own to leave nothing open."""
    e, _ = held_on(OPEN)
    text = the_file(CLEAN).replace("part b", "part b as he wrote it")
    assert not TL.reviewed(text)
    out = door(STANDING, "auto_decompose", e, plan=text)
    assert out.get("held") and out["open_findings"] == ["g"] and not e.drafts.ended(), out
    e.stop()


def test_the_same_file_sent_again_answers_what_a_review_of_the_held_act_found(monkeypatch):
    """The held act is read where it is held too: what that reading found is no less open for the same file sent again."""
    e, text = _engine(), the_file(CLEAN)
    with monkeypatch.context() as m:                # …held with no reading had of it
        m.setattr(TL, "_the_files_review", lambda *a, **k: lambda engine, node: R.not_had(engine, ROOT, "the checker was away"))
        assert door(STANDING, "auto_decompose", e, plan=text).get("held")
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient", names=("g",)))
    door(STANDING, "review_decomposition", e, "root", draft=True)
    assert e.open_l2_findings(ROOT, draft=True) == ["g"]
    out = door(STANDING, "auto_decompose", e, plan=text)
    assert out.get("held") and out["open_findings"] == ["g"] and not e.drafts.ended(), out
    e.stop()


def test_a_go_its_checks_refuse_leaves_the_held_one(monkeypatch):
    e, _ = held_on(OPEN)
    was = e.drafts.kept_as(e.drafts.held(ROOT))

    def refuse(*a, **k):
        raise ValueError("a check can run on no work")
    monkeypatch.setattr(TL, "checks_over_the_base", refuse)
    out = door(STANDING, "auto_decompose", e, plan=the_file(CLEAN))
    assert "no work" in out["error"] and e.drafts.kept_as(e.drafts.held(ROOT)) == was and not e.drafts.ended(), out
    e.stop()


def test_the_held_step_names_the_plan_file_it_holds():
    e, text = held_on(OPEN)
    for who in (STANDING, AGENT):
        step, = door(who, "next_steps", e)["steps"]
        assert step["plan"] == str(P.kept(text)) and step["awaits"] == "answers to 1", step
    # …the one its page names, and still the one held once an answer or a landing tried it again
    assert step["plan"] == TL.written_plan(e.project_name, e)["path"]
    T.dispute_finding(e, "root", "g", "the parts a and b carry exactly this behaviour", agent="user", draft=True)
    step, = door(STANDING, "next_steps", e)["steps"]
    assert step["plan"] == str(P.kept(text)) and step["awaits"] == "answered", step
    e.stop()
