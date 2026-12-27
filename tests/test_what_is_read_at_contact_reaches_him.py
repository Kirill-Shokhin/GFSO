"""What no check decides and nothing gates on is the person's to judge on the result, so he is told it (§8.3: read at
contact, and he is the reader there). It stands in ONE list, `residue`, on the record of the node — the goal's reading's,
its parts', and the clauses of an atomic goal's own criteria no pin refuses — and reaches him at each place he reads: the
plan's answer and its page, the go's answer, the round after his note, the end. It was lost on the way: the authoring's
reading was rebuilt from its open list alone; a go's words filed as a further case of a check were kept under
`goal_reading` and overwritten as it landed; a split's file dropped its own.

Telling opens no gate: a demand no check decides still refuses the go, a leaf's and a split's.

CONTROLS (each run, each red): the reading taken without its residue (`the_authorings_reading`) → the later round's; only
the first round stored (`record_goal_reading`) → the same; `_flat` without the criteria's clauses → its test; a
go's residue left under `goal_reading` (`words_decided`) → the go's words' tests; residue landed at a leaf alone
(`_the_files_review`) → the split's; each place's line taken out → that place's test."""
from __future__ import annotations

import copy
import json

import pytest

import gfso.decompose as D
import gfso.mcp.server as S
from gfso import tools as T, tools_llm as TL
from gfso.core.graph.model import LANDED
from gfso.core.types import AgentId, TaskId
from gfso.critic import runner as R
from gfso.decompose import artifact as A, planning
from tests.engines import _engine
from tests.support import numbered_words, spec, words_read
from tests.test_an_atomic_goals_words_are_read_once import GOAL as COUNT, _leaf
from tests.test_every_clause_of_a_written_criterion_has_its_pin import (Model, _criteria, Y, e as graph)  # noqa: F401
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan

ROOT = TaskId("root")
LISTED = "AS ITS READING NAMED THEM"
CASE = {"obligation": "the counts hold on any directory", "admits": "a wrong count on a directory of links"}
TOLD = "theirs to judge on the result"


class Reader:
    """A model reading CASE (and `more`) out of the first sentence of what it is asked of, and filing it as a further case
    of what a check runs; every other question answered with nothing found."""
    _model, stage_hint, on_tick, parallel_safe = "fake", "", None, False

    def __init__(self, *more, kind="further_instance", n=None):
        self.gaps, self.kind, self.n, self.calls = [CASE, *more], kind, n, []

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        if numbered_words(prompt):
            return json.dumps(words_read(prompt, self.gaps))
        if LISTED in prompt:
            listed = [x.split(".")[0] for x in prompt.split(LISTED, 1)[1].splitlines() if x[:1].isdigit()]
            return json.dumps({"decided": [], "open": [
                {"n": k if self.n is None else self.n, "admits": CASE["admits"], **({"kind": self.kind} if self.kind else {})}
                for k in listed]})
        return json.dumps({"verdict": "atomic", "why": "one script", "gaps": [], "items": [], "results": [], "contradictions": [],
                           "criteria": [{"criterion": c, "verdict": "sufficient", "why": "read"}
                                        for c in ("counts", "errors") if c in prompt], "conflicts": []})

    def complete_structured(self, system, user, schema):
        self.calls.append({"cost_usd": 0.0})
        return {"contradictions": []}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


def _said(gs) -> list:
    return [g["obligation"] for g in gs or ()]


def _planned(monkeypatch, shape, goal, llm):
    """The plan file the system writes for `goal`, its author folding `shape`."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    monkeypatch.setattr(R, "SUFFICIENCY_READINGS", 1)
    monkeypatch.setattr(D, "default_llm", lambda *a, **k: llm)
    monkeypatch.setattr(planning, "llm_factory", lambda *a, **k: llm)
    monkeypatch.setattr(D, "decompose_spec", lambda *a, **k: copy.deepcopy(shape))
    monkeypatch.setattr(D, "audit_fix", lambda *a, **k: {})
    return planning.author(goal, "m")


@pytest.mark.parametrize("shape, goal", [(_leaf, COUNT), (_plan, GOAL)], ids=["leaf", "split"])
def test_the_authorings_residue_reaches_the_file_and_what_is_said_of_it(monkeypatch, shape, goal):
    text = _planned(monkeypatch, shape(), goal, Reader())
    review = A.parse(text)["review"]
    assert _said(review["residue"]) == _said(review["goal_reading"]["residue"]) == [CASE["obligation"]], review
    assert not review.get("undecided_obligations")
    out = TL._plan_written(text)
    assert TOLD in out["say"] and CASE["obligation"] in out["say"] and CASE["obligation"] in out["at_contact"][0]


def test_the_page_is_given_it(monkeypatch):
    text = _planned(monkeypatch, _leaf(), COUNT, Reader())
    e = _engine()
    TL._shown(e, TL._plan_written(text))
    (line,) = TL.written_plan(e.project_name, e)["at_contact"]
    assert line == (f"the review found a check of «{CASE['obligation']}» and a further case it found no check of; "
                    f"in the review's words: «{CASE['admits']}»")
    e.stop()


def test_a_later_authoring_round_is_the_reading_kept():
    e = _engine()
    e.assign_task(ROOT, spec("the goal", "c1"), AgentId("user"))
    e.wait_idle()
    task = e.graph.get_task(ROOT)
    first, later = R._Reading([CASE]), R._Reading()
    first.whole = later.whole = (CASE,)
    later.residue, later.closed = ({"obligation": "r", "admits": "x"},), ({**CASE, "by": ["c1"]},)
    R.record_goal_reading(e, task, first)
    R.record_goal_reading(e, task, later)
    rec = R._prior_review(e, task)
    assert (_said(rec["undecided_obligations"]), _said(rec["residue"]), _said(rec["closed"])) == ([], ["r"], [CASE["obligation"]])
    # …and it is that reading the root lands over, whole, no model asked
    landed = R.the_authorings_reading(rec)(e, ROOT, None)
    assert landed.semantic_covered and landed.goal_reading == rec["goal_reading"]
    assert _said(landed.residue) == ["r"] and _said(landed.closed) == [CASE["obligation"]] and "[residue" in landed.semantic_findings
    e.stop()


def test_an_atomic_goals_unpinned_clause_is_on_the_graphs_record(graph):  # noqa: F811
    assert "error" not in T.create_task(graph, "root", {"description": GOAL, "criteria": _criteria()})
    for _ in range(2):          # …and once, however many reviews read it
        R.review_decomposition(graph, ROOT, llm=Model())
        assert _said(graph.get_critique(ROOT)["residue"]) == [f"criterion counts: {Y}"]


def _go(monkeypatch, shape, review=None, said="", llm=None, **kw):
    """The go on a reviewed file of `shape`, with the person's words `said` read by `llm`."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: llm)
    e = _engine()
    text = A.render(GOAL, shape, {"by": "m", "gate_passed": True, "semantic_covered": True, "goal_reading": {
        "read": ["goal1"], "sentences": [], "open": [], "residue": [], "closed": []}, "goal_obligations": [], **(review or {})})
    TL._planning.mark_reviewed(text)
    return e, TL.auto_decompose(e, plan=text, user_said=said, **kw)


LEAF = {**_plan(), "subtasks": [], "mappings": [], "deps": []}


@pytest.mark.parametrize("shape", [LEAF, _plan()], ids=["leaf", "split"])
def test_a_gos_words_read_at_contact_land_and_are_told(monkeypatch, shape):
    e, out = _go(monkeypatch, shape, said="Sort stably.", llm=Reader())
    assert not out.get("error") and not out.get("held"), out
    rec = e.get_critique(ROOT)
    assert _said(rec["residue"]) == _said(rec["goal_reading"]["residue"]) == [CASE["obligation"]] and not rec["undecided_obligations"]
    assert "[residue" in rec["semantic_findings"]
    assert CASE["obligation"] in out["at_contact"][0]
    told = S._with_ui_link("auto_decompose", dict(out), "p", e)
    assert TOLD in told["say"] and CASE["obligation"] in told["say"], told["say"]
    e.stop()


@pytest.mark.parametrize("shape", [LEAF, _plan()], ids=["leaf", "split"])
def test_the_files_own_residue_lands_with_its_root(monkeypatch, shape):
    part = [{"obligation": "[core] it holds on any input", "admits": "b", "kind": "further_instance", "part": "core"}] * bool(shape["subtasks"])
    e, out = _go(monkeypatch, shape, {"residue": [{**CASE, "kind": "further_instance"}, *part]})
    want = [CASE["obligation"], *_said(part)]
    assert _said(e.get_critique(ROOT)["residue"]) == want and len(out["at_contact"]) == len(want), out
    e.stop()


def test_the_end_says_what_no_check_decided(monkeypatch):
    e, _ = _go(monkeypatch, LEAF, {"residue": [{**CASE, "kind": "further_instance"}]})
    end = lambda: S._with_ui_link("next_steps", {"complete": True, **e.frontier._how_this_closed(ROOT)}, "p", e).get("say", "")
    assert CASE["obligation"] in end(), "a run whose result landed nowhere"
    e.graph.store_setting(LANDED, json.dumps({"branch": "gfso/p/accepted"}))
    assert TOLD in end() and CASE["obligation"] in end() and "gfso/p/accepted" in end()
    assert "say" not in S._with_ui_link("next_steps", {"complete": False}, "p", e)
    e.stop()


def test_the_round_after_a_note_is_shown_it_and_owes_nothing_for_it(monkeypatch):
    handed = []
    llm = Reader()
    monkeypatch.setattr(D, "default_llm", lambda *a, **k: llm)
    monkeypatch.setattr(planning, "llm_factory", lambda *a, **k: llm)
    monkeypatch.setattr(D, "repaired_before_build", lambda spec, *a, **k: spec)
    monkeypatch.setattr(D, "refine_with", lambda e, g, rid, a, llm, findings, **k: (handed.append(findings), (False, None, []))[1])
    monkeypatch.setattr(planning, "extract_spec", lambda *a, **k: copy.deepcopy(_plan()))
    planning.refine(A.render(GOAL, _plan(), {"by": "m", "gate_passed": True, "residue": [{**CASE, "kind": "further_instance"}]}), "", "m")
    head, _, listed = handed[0].partition("# READ AT CONTACT")
    assert CASE["obligation"] in listed and CASE["obligation"] not in head and "nothing is owed" in listed
    # …headed by what is true of every sort listed: a check of a further case runs
    assert listed.startswith(" (the plan's review): nothing is owed for what it says of these — the customer judges them on "
                             "the result\n- "), listed


@pytest.mark.parametrize("n", ["1", "без внешних зависимостей", "no third-party packages", ""],
                         ids=["its number", "his words", "the other language", "nothing"])
@pytest.mark.parametrize("shape", [LEAF, _plan()], ids=["leaf", "split"])
def test_a_real_demand_at_the_go_is_refused_not_told_away(monkeypatch, shape, n):
    e, out = _go(monkeypatch, shape, said="Без внешних зависимостей.", llm=Reader(kind=None, n=n))
    assert out["root_id"] is None and out["held_by_the_go"] and e.graph.get_task(ROOT) is None, out
    e.stop()
