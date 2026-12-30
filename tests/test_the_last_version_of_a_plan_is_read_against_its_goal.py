"""A plan with parts is written to its file after the version it holds was read for whether the parts' criteria secure each
criterion of the goal (§2.4, §9.6 CHECK-7 at its informal end): a repair that costs a part the criterion a goal's rested on
is read after it, and what is left unsecured is named in the file's review.

CONTROLS (each run, each red): the reading taken before the last repair (`planning._review` over the plan as first built);
`criteria_verdicts` left out of `planning._REVIEW_KEYS`; the file written with no review."""
from __future__ import annotations

import copy
import json

import pytest

import gfso.decompose as D
from gfso.critic import runner as R
from gfso.decompose import artifact as A, planning
from tests.support import numbered_words, words_read
from tests.test_an_atomic_goals_words_are_read_once import OBLIGATION, _leaf
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan, _probe

READ, REPAIRED, WRITTEN = "read", "repaired", "written"
SECURES = "counts bytes"            # the part's criterion the goal's `counts` rests on


class Model:
    """The planning's model: it finds `counts` secured where the plan it is shown holds SECURES, names `gaps` in the
    goal's words and closes none; `seen` is the order of what happened."""
    _model, stage_hint, on_tick, parallel_safe = "fake", "", None, False

    def __init__(self, gaps=()):
        self.calls, self.seen, self.gaps = [], [], gaps

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        if "DECOMPOSITION LEVEL UNDER CHECK" in prompt:
            self.seen.append((READ, SECURES in prompt))
            return json.dumps({"criteria": [
                {"criterion": "counts", "verdict": "sufficient" if SECURES in prompt else "insufficient", "why": "no part counts"},
                {"criterion": "errors", "verdict": "sufficient", "why": "io"}], "conflicts": [], "deferrals": []})
        if numbered_words(prompt):
            return json.dumps(words_read(prompt, self.gaps))
        if "AS ITS READING NAMED THEM" in prompt:
            return json.dumps({"decided": [], "open": [{"n": "1", "admits": "prints nothing", "kind": "unprobed_condition"}]})
        return json.dumps({"verdict": "atomic", "why": "one", "gaps": [], "items": [], "results": [], "criteria": []})

    def complete_structured(self, system, user, schema):
        self.calls.append({"cost_usd": 0.0})
        return {"contradictions": [], "items": [], "add_criteria": []}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


@pytest.fixture
def planned(monkeypatch):
    """(the file, the order of its readings, repairs and writing) of a planning whose every fold takes SECURES away."""
    def run(write, shape=_plan, gaps=()):
        llm, render = Model(gaps), A.render
        core = {**_plan()["subtasks"][0], "criteria": [{"name": "c2", "description": "it exists", "check": [_probe("./core_test")]}]}
        monkeypatch.setattr(R, "CHECKER_READINGS", 1)
        monkeypatch.setattr(D, "default_llm", lambda *a, **k: llm)
        monkeypatch.setattr(planning, "llm_factory", lambda *a, **k: llm)
        monkeypatch.setattr(D, "decompose_spec", lambda *a, **k: copy.deepcopy(shape()))
        monkeypatch.setattr(D, "audit_fix", lambda *a, **k: {})
        monkeypatch.setattr(D, "audit_fold", lambda *a, **k: llm.seen.append((REPAIRED,)) or {
            "update_subtasks": [core], "remove_subtask_criteria": [{"child_id": "core", "criterion": "c1"}]})
        monkeypatch.setattr(A, "render", lambda *a, **k: llm.seen.append((WRITTEN,)) or render(*a, **k))
        return A.parse(write(render)), llm.seen
    return run


@pytest.mark.parametrize("write, before", [
    (lambda render: planning.author(GOAL, "m"), [(READ, True)]),
    (lambda render: planning.refine(render(GOAL, _plan(), {"by": "m", "gate_passed": True}), "a note", "m"), []),
], ids=["authored", "refined"])
def test_the_version_the_last_repair_left_is_read_once_and_what_it_leaves_unsecured_is_named(planned, write, before):
    p, seen = planned(write, gaps=[OBLIGATION])
    assert SECURES not in str(p["spec"]["subtasks"]), "the repair took it"
    assert seen == [*before, (REPAIRED,), (READ, False), (WRITTEN,)], seen
    assert {v["criterion"]: v["verdict"] for v in p["review"]["criteria_verdicts"]} == {
        "counts": "insufficient", "errors": "sufficient"}
    assert "[insufficient] counts" in p["review"]["semantic_findings"] and p["review"]["semantic_covered"] is False


def test_a_plan_no_repair_changed_is_read_once(planned):
    p, seen = planned(lambda render: planning.author(GOAL, "m"))
    assert seen == [(READ, True), (WRITTEN,)] and p["review"]["semantic_covered"] is True, seen


def test_a_plan_with_no_parts_is_asked_nothing_of_them(planned):
    _, seen = planned(lambda render: planning.author(GOAL, "m"), _leaf, [OBLIGATION])
    assert seen == [(WRITTEN,)], seen
