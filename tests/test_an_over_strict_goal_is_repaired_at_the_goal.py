"""A finding that the parts do not secure a goal criterion closes where a repair changes that criterion, the change stands, and
the result the finding names is read to pass every check left of it or written into the goal since — a demand the criteria
make beyond what the goal needs lies in them, not in the split (§6.7, §14.2). A check that fails it, one the reading cannot
tell or leaves out, and no answer, each leave it open.

Histories: G12, G1a, G1b, G1d of the design's list. The plan and its scripted model here serve the other files of the node.

CONTROLS (each run, each red): `OVER_STRICT` left out of either round's findings; `passes_each` read as passed where a check is
missing or «cannot tell»; `answered` ending a finding on the cut alone; the checks written since left out of what it is read
over; an ended finding not named in its cut's entry; the review's later «sufficient» taken for the end."""
from __future__ import annotations

import copy
import json
import re

import pytest

import gfso.decompose as D
from gfso import tools_llm as TL
from gfso.critic import passes as PASS, runner as R
from gfso.decompose import artifact as A, planning
from gfso.decompose.loop import AUDIT_SCHEMA_PATCH, FOLD_SCHEMA
from tests.support import numbered_words, words_read
from tests.test_an_atomic_goals_words_are_read_once import OBLIGATION
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan, _probe

GAP = "core prints its columns unaligned and every criterion of it passes"
RESULT = "a table whose columns do not line up"
ASKED = "It counts lines"
ALIGN = {"behaviour": "columns are aligned", "command": "./wc2 a | ./aligned", "expect": "yes"}
#: …the same check as the admission refuses it: a pipe decided by its exit code alone
REFUSED = {**ALIGN, "expect": ""}
WC = _plan()["root_criteria"][0]["check"][0]


#: how a reader of his words is shown his notes, and anyone else's
HIS_NOTES, OTHERS = "THEIR LATER NOTES", "NOTES NOT RECORDED AS THEIRS"


def crit(name, words, *checks) -> dict:
    return {"name": name, "description": words, "asked": ASKED, "check": copy.deepcopy(list(checks))}


COLUMNS, COUNTS = crit("columns", "columns line up", ALIGN), crit("counts", "counts match wc", WC)
ERRORS = {**_plan()["root_criteria"][1], "asked": "a missing file exits 1"}
STRICT = crit("counts", "counts match wc", WC, ALIGN)


def plan_of(*crits, parts=True, broken=False) -> dict:
    """A plan of the goal `crits` beside `errors`, each of them mapped to the part `core`; `broken`: a part's criterion pins no
    check, so repair rounds run before the build whatever the goal is like; no `parts`: one node."""
    plan = _plan()
    for k in plan["subtasks"]:
        k["criteria"] = [{**c, "asked": ASKED} for c in k["criteria"]]
    plan["root_criteria"] = [*copy.deepcopy(list(crits)), copy.deepcopy(ERRORS)]
    plan["mappings"] = [{"criterion": c["name"], "child_id": "core"} for c in crits] + [{"criterion": "errors", "child_id": "io"}]
    if broken:
        plan["subtasks"][0]["criteria"][0]["check"] = []
    return plan if parts else {**plan, "subtasks": [], "mappings": [], "deps": []}


def mended() -> list:
    """The parts of `plan_of`, whole: what the last repair round gives, so the rounds end."""
    return plan_of()["subtasks"]


def fold(*crits, drop=(), **more) -> dict:
    """A fold that gives each of `crits` anew under its name, and removes `drop`."""
    return {"remove_root_criteria_names": [*(c["name"] for c in crits), *drop], "add_root_criteria": copy.deepcopy(list(crits)), **more}


def turns(*values):
    """A reader of the goal's taken lines, reading by reading: True or False of every line shown, both for a reply that answers
    both ways, None for no answer. One reading more than `values` is an error: no history reads more than it says."""
    left = list(values)

    def answer(user):
        assert left, "a reading more than the history makes"
        v = left.pop(0)
        return None if v is None else {"items": [{"n": n, "stated": x, "admits": RESULT, "his_words": ASKED if x else ""}
                                                 for n in rows_of(user) for x in (v if isinstance(v, tuple) else (v,))]}
    answer.left = left
    return answer


def rows_of(user: str) -> dict:
    """{number: the line in question} of a reading of taken lines, as it was shown."""
    text = user.split("# CLAUSES\n", 1)[1]
    return {n: (re.search(r"the clause «(.*?)» of its words", row) or re.search(r"⟦(.*?)⟧", row, re.S))[1]
            for n, row in re.findall(r"^(\d+)\. clause: (.*?)(?=^\d+\. clause: |\Z)", text, re.M | re.S)}


def standing(user: str) -> str:
    """The goal as a reading was shown it would stand, without what is marked as deciding nothing."""
    goal = user.split("# THE GOAL'S CRITERIA AS THEY WOULD STAND", 1)[1].split("\n# CLAUSES")[0].split("\n# THE FILES")[0]
    return "\n".join(x for x in goal.splitlines() if "decides nothing" not in x)


def perfect(**his):
    """A reader that is never wrong: a line states what is his — one of `his`, {a word of it: the command that demands it} —
    where it names it and no check of the goal that would stand demands it."""
    def answer(user):
        at = standing(user)
        return {"items": [{"n": n, "stated": any((word in line or cmd in line) and f"`{cmd}`" not in at for word, cmd in his.items()),
                           "admits": ""} for n, line in rows_of(user).items()]}
    return answer


BOTH_HIS = perfect(columns=ALIGN["command"], counts=WC["command"])


class Model:
    """The planning's model, scripted. Its review names each criterion of `gaps_in` as not secured by the parts, for GAP; it answers each fold from
    `folds`, each repair from `fixes`, a reading of the goal's taken lines with `cut`, whether his words state a clause with
    `clause`, and whether a result passes a check with `passes`; what it was asked of each is kept."""
    _model, stage_hint, on_tick, parallel_safe = "fake", "", None, False

    def __init__(self, folds=(), fixes=(), cut=None, gaps_in=(), passes="fails", clause=False, gaps=()):
        self.calls, self.told, self.cuts_read, self.fixed, self.passed, self.clauses_read = [], [], [], [], [], []
        self.folds, self.fixes, self.cut, self.gaps_in, self.passes = list(folds), list(fixes), cut or turns(), gaps_in, passes
        self.clause, self.gaps = clause, gaps

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        if "DECOMPOSITION LEVEL UNDER CHECK" in prompt:
            names = re.findall(r"^- \*\*(.+?)\*\*:", prompt.split("## Acceptance criteria", 1)[1].split("## Subtasks")[0], re.M)
            return json.dumps({"criteria": [{"criterion": n, "verdict": "insufficient" if n in self.gaps_in else "sufficient", "why": GAP}
                                            for n in names], "conflicts": [], "deferrals": []})
        if numbered_words(prompt):
            return json.dumps(words_read(prompt, self.gaps))
        if "AS ITS READING NAMED THEM" in prompt:
            return json.dumps({"decided": [], "open": [{"n": "1", "admits": "prints nothing", "kind": "unprobed_condition"}]})
        return json.dumps({"verdict": "atomic", "why": "one", "gaps": [], "items": [], "results": [], "criteria": []})

    def complete_structured(self, system, user, schema):
        self.calls.append({"cost_usd": 0.0})
        if schema is FOLD_SCHEMA:
            self.told.append(user)
            return copy.deepcopy(self.folds.pop(0)) if self.folds else {}
        if schema is AUDIT_SCHEMA_PATCH:
            self.fixed.append(user)
            return copy.deepcopy(self.fixes.pop(0)) if self.fixes else {}
        if schema is D.CUT_SCHEMA:
            self.cuts_read.append(user)
            return self.cut(user) or {}
        if schema is PASS.SCHEMA:
            self.passed.append(user)
            said = self.passes(user) if callable(self.passes) else self.passes
            return {"checks": [{"n": n, "answer": said} for n in re.findall(r"^(\d+)\. pinned check", user, re.M)]} if isinstance(said, str) else said or {}
        if schema is D.STATED_SCHEMA:
            asked = re.findall(r"^(\d+)\. clause: (.*)$", user, re.M)
            self.clauses_read += [c for _, c in asked]
            return {"items": [{"n": n, "stated": self.clause(c) if callable(self.clause) else self.clause} for n, c in asked]}
        return {"contradictions": [], "items": [], "add_criteria": []}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


def review(*names) -> dict:
    """A plan file's review that found the parts do not secure the criteria `names`, for GAP."""
    return {"by": "m", "gate_passed": True, "semantic_covered": not names,
            "semantic_findings": "\n".join(f"[insufficient] {n} — {GAP}" for n in names),
            "criteria_verdicts": [{"criterion": n, "verdict": "insufficient", "why": GAP} for n in names]}


@pytest.fixture
def scripted(monkeypatch, tmp_path):
    """`llm` put in every model's place, the plan files kept in this test's directory, the Level-2 gate on as a server has it."""
    monkeypatch.setattr(R, "CHECKER_READINGS", 1)
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    monkeypatch.setattr(planning, "data_dir", lambda: tmp_path)

    def put(llm, drafted=None):
        monkeypatch.setattr(D, "default_llm", lambda *a, **k: llm)
        monkeypatch.setattr(planning, "llm_factory", lambda *a, **k: llm)
        monkeypatch.setattr(D, "decompose_spec", lambda *a, **k: copy.deepcopy(drafted))
        return llm
    return put


@pytest.fixture
def author(scripted):
    """The text of the file of a first authoring that drafts `drafted`."""
    def run(llm, drafted):
        scripted(llm, drafted)
        return planning.author(GOAL, "m")
    return run


@pytest.fixture
def refine(scripted, monkeypatch):
    """The text of the file after one round of a note over a plan file — `held`, its text or its plan with `found` its review's
    open criteria —, the note the person's own where `his`."""
    def run(llm, held, found=(), note="see to it", his=False):
        scripted(llm)
        monkeypatch.setattr(planning, "signed_by_the_person", lambda: his)
        return planning.refine(held if isinstance(held, str) else A.render(GOAL, held, review(*found)), note, "m")
    return run


def goal_of(text: str) -> dict:
    """{name: its text line by line} of the goal's criteria in a plan's file."""
    return {c["name"]: D.goal_cuts.said_of(c) for c in A.parse(text)["spec"]["root_criteria"]}


def said_of(c: dict) -> list:
    return D.goal_cuts.said_of(c)


def cuts_in(text: str) -> list:
    return A.parse(text)["review"].get("goal_cuts") or []


def kept_in(text: str) -> list:
    return A.parse(text)["review"].get("goal_kept") or []


def held(text: str) -> dict:
    """What holds the go of the file, as the go reads it."""
    planning.mark_reviewed(text)
    return TL.holds_the_go(text)


def answer_of(text: str) -> str:
    return A.parse(text)["notes"][-1]["answer"]


# ── the histories ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_round_is_told_the_criterion_may_be_the_one_to_change(refine, author):
    llm = Model()
    refine(llm, plan_of(STRICT), ["counts"])
    assert f"[insufficient] counts — {GAP}" in llm.told[0] and "at the PARTS" in llm.told[0] and "change THAT criterion" in llm.told[0]
    # …and the authoring's own round, its interim review naming the criterion
    llm = Model(gaps_in=["counts"], gaps=[OBLIGATION])
    author(llm, plan_of(STRICT))
    assert any("change THAT criterion" in t and GAP in t for t in llm.told)


def test_a_cut_that_stands_ends_the_finding_where_its_result_passes_every_check_left(refine):
    """G1a, G12."""
    llm = Model([fold(COUNTS)], cut=turns(False, False), passes=PASS.PASSES)
    text = refine(llm, plan_of(STRICT), ["counts"])
    assert goal_of(text)["counts"] == said_of(COUNTS) and held(text) == {} and "NOT REPAIRED" not in answer_of(text)
    (asked,) = llm.passed
    assert GAP in asked and f"`{WC['command']}`" in asked and "./aligned" not in asked, "the result, and the checks left alone"
    (entry,) = cuts_in(text)
    assert GAP in entry["no_longer_checked"] and {"criterion": "counts", "child_id": "core"} in A.parse(text)["spec"]["mappings"]


@pytest.mark.parametrize("said", [PASS.FAILS, PASS.CANNOT_TELL, None, {"checks": []}, {"checks": [{"n": "9", "answer": "passes"}]},
                                  {"checks": [{"n": "1", "answer": "passes"}, {"n": "1", "answer": "fails"}]}],
                         ids=["fails", "cannot tell", "silent", "left out", "another's", "both ways"])
def test_where_one_check_left_is_not_read_as_passed_it_stays_open(refine, said):
    """G1a with one check the reading cannot tell; the later review says «sufficient» of the whole."""
    text = refine(Model([fold(COUNTS)], cut=turns(False, False), passes=said), plan_of(STRICT), ["counts"])
    assert held(text) == {"counts": GAP} and GAP not in cuts_in(text)[0]["no_longer_checked"]
    assert "NOT REPAIRED" in answer_of(text)


def test_of_two_checks_left_one_not_passed_leaves_it_open(refine):
    more = crit("counts", "counts match wc", WC, _probe("./wc2 b", "2"), ALIGN)
    said = lambda user: {"checks": [{"n": "1", "answer": "passes"}, *([{"n": "2", "answer": "cannot tell"}] if "2. pinned" in user else [])]}
    text = refine(Model([fold(crit("counts", "counts match wc", *more["check"][:2]))], cut=turns(False, False), passes=said),
                  plan_of(more), ["counts"])
    assert held(text) == {"counts": GAP}


@pytest.mark.parametrize("said, comes_to", [
    ({1: "passes", 2: "passes"}, "passes"), ({1: "passes", 2: "fails"}, "fails"), ({1: "passes", 2: "cannot tell"}, "cannot tell"), ({1: "passes"}, None)],
    ids=["each", "one fails", "one cannot be told", "one left out"])
def test_a_criterion_passes_only_where_each_check_of_it_does(said, comes_to):
    """The reading itself, as its callers have it: every check of a criterion is shown, and a criterion with none passes nothing."""
    asked = []
    llm = type("Reader", (), {"complete_structured": lambda self, system, user, schema: (asked.append(user), {"checks": [
        {"n": str(n), "answer": a} for n, a in said.items()] if len(asked) == 1 else []})[1]})()
    assert PASS.passes_each(llm, RESULT, [D._criterion(STRICT)]) == ({0: comes_to} if comes_to else {})
    assert WC["command"] in asked[0] and ALIGN["command"] in asked[0]
    assert PASS.passes_each(llm, RESULT, [D._criterion(crit("w", "words"))]).get(0) != "passes"


def test_a_criterion_cut_whole_leaves_nothing_to_read_the_result_over(refine):
    llm = Model([fold(drop=["columns"])], cut=turns(False, False))
    text = refine(llm, plan_of(COLUMNS, COUNTS), ["columns"])
    assert held(text) == {} and llm.passed == [] and GAP in cuts_in(text)[0]["no_longer_checked"]


def test_with_the_cut_put_back_it_stays_open(refine):
    """G1a, its last sentence."""
    llm = Model([fold(COUNTS)], cut=turns(True), passes=PASS.PASSES)
    text = refine(llm, plan_of(STRICT), ["counts"])
    assert held(text) == {"counts": GAP} and llm.passed == [] and cuts_in(text) == []


@pytest.mark.parametrize("his", [True, False], ids=["his own", "another's"])
def test_his_note_that_withdraws_the_demand_ends_it_through_the_cut(refine, his):
    """G1b."""
    llm = Model([fold(COUNTS)], cut=lambda user: turns("need not line up" not in user.split("NOT RECORDED AS THEIRS")[0])(user), passes=PASS.PASSES)
    text = refine(llm, plan_of(STRICT), ["counts"], "the columns need not line up", his)
    assert held(text) == ({} if his else {"counts": GAP}) and bool(cuts_in(text)) is his


def test_the_same_demand_written_in_other_words_ends_nothing(refine):
    """G1d: its words and its check are both new, truthfully read as giving nothing up; the check written since still fails it."""
    again = crit("counts", "the table's columns line up and match wc", {**ALIGN, "command": "./wc2 a > t; ./aligned t"}, WC)
    llm = Model([fold(again)], cut=turns(False, False), passes=lambda user: PASS.FAILS if "./aligned t" in user else PASS.PASSES)
    text = refine(llm, plan_of(STRICT), ["counts"])
    assert held(text) == {"counts": GAP} and "./aligned t" in llm.passed[0]


def test_a_repair_at_the_parts_is_the_reviews_to_read_as_before(refine):
    core = mended()[0]
    core["criteria"].append(crit("c2", "columns", _probe("./core_aligned", "yes")))
    text = refine(Model([{**fold(COUNTS), "update_subtasks": [core]}], cut=turns(True)), plan_of(STRICT), ["counts"])
    assert held(text) == {} and "NOT REPAIRED" not in answer_of(text)
