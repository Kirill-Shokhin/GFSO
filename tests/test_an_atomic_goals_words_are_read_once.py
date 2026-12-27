"""An atomic goal's words are read once per plan: the authoring reads the goal's obligations, stores that reading as the
node's record, and the plan's review re-checks it while the goal's text stands — never mines the same words again.
Measured 12-09: at a leaf the goal was mined three times (the authoring, its decision, the review), ~2 min of a
small utility's plan."""
import json

import gfso.decompose as D
from gfso.critic import runner as R
from gfso.decompose import artifact, planning
from tests.support import words_asked, words_read

GOAL = "Write exts: python exts.py DIR prints how many files of each extension DIR holds."
OBLIGATION = {"obligation": "prints a count per extension", "admits": "prints nothing",
              "kind": "unprobed_condition",
              "clauses": [{"clause": "a count per extension", "admits": "prints no count"}]}


class Counting:
    """Every model call answered; the goal's obligation readings counted."""
    _model, stage_hint, on_tick, parallel_safe = "fake", "", None, False

    def __init__(self):
        self.calls, self.reads = [], 0

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        if words_asked(prompt):
            self.reads += 1
            return json.dumps(words_read(prompt, [OBLIGATION]))
        if "THE GOAL'S OBLIGATIONS, AS ITS READING NAMED THEM" in prompt:
            return json.dumps({"decided": [], "open": [{"n": "1", "admits": "prints nothing", "kind": "unprobed_condition"}]})
        return json.dumps({"verdict": "atomic", "why": "one script", "gaps": [], "items": [], "results": [],
                           "contradictions": [], "criteria": []})

    def complete_structured(self, system, user, schema):
        self.calls.append({"cost_usd": 0.0})
        return {"contradictions": []}

    def __getattr__(self, name):
        return lambda *a, **k: None


def _leaf():
    return {"name": "exts", "root_criteria": [{"name": "runs", "description": "the script runs", "asked": "python exts.py DIR",
                                               "check": [{"behaviour": "runs", "command": "python exts.py .", "expect": ""}]}],
            "subtasks": [], "mappings": [], "deps": [], "accepted_risks": []}


def test_the_plan_of_an_atomic_goal_reads_its_words_once(monkeypatch):
    """One reading is one sample here (`SUFFICIENCY_READINGS` 1): the authoring's; the review re-checks it."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    monkeypatch.setattr(R, "SUFFICIENCY_READINGS", 1)
    llm = Counting()
    monkeypatch.setattr(D, "default_llm", lambda *a, **k: llm)
    monkeypatch.setattr(planning, "llm_factory", lambda *a, **k: llm)
    monkeypatch.setattr(D, "decompose_spec", lambda *a, **k: _leaf())
    monkeypatch.setattr(D, "audit_fix", lambda *a, **k: {})
    review = artifact.parse(planning.author(GOAL, "m"))["review"]
    assert llm.reads == 1, f"the goal's words were read {llm.reads} times"
    assert [g["obligation"] for g in review["undecided_obligations"]] == [OBLIGATION["obligation"]]

