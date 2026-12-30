"""A goal authored as a leaf (D(t) = ∅, §2.4) stays one through its repairs, unless a repair splits it in two or more: a
repair's mappings and seams name no part of it and are not taken, nor handed to the next repair as problems, and one part
is the whole — a single child repeating its parent's criteria claims nothing more (§3.7, §8.3). A repair of a leaf wrote
mappings to a part it never wrote, the next repair wrote the part, and a small utility's plan took 95 calls and 22 min."""
import copy

import pytest

import gfso.decompose as D
from gfso.critic.runner import criterion_digest, drafting
from gfso.decompose import decompose_into, loop
from gfso.core.types import TaskId
from tests.support import make_engine
from tests.test_a_leaf_goal_is_planned_without_the_search import LEAF_PATCH, OBLIGATIONS, Planned

REQUEST = "Make a small utility: python exts.py DIR prints how many files of each extension lie in it."
SMALL, ONE = "The solution is small.", "The solution is a single program."


def _crit(name, description, asked, *commands):
    return {"name": name, "description": description, "asked": asked,
            "check": [{"behaviour": c, "command": c, "expect": "1", "exact": True} for c in commands]}


PROGRAM = _crit("small_program", f"{SMALL} {ONE}", "Make a small utility", "wc -l < exts.py")
ARGUMENT = _crit("argument", "Reads its argument.", "python exts.py DIR", "python3 exts.py d")
UNASKED = _crit("empty_dir", "An empty directory prints nothing.", "", "python3 exts.py e")
SINGLE = "ls *.py | wc -l"
#: …what a repair of a leaf is told
LEAF = "THIS GOAL IS A LEAF (D = ∅): it carries no parts, mappings or seams"
#: …what the repair makes of the criteria: the clause no check refused is pinned, the one nobody asked removed by name
FIXED = [_crit("small_program", f"{SMALL} {ONE}", "Make a small utility", SINGLE, "wc -l < exts.py"), ARGUMENT]
CRITERIA = {"root_criteria": FIXED, "remove_root_criteria_names": ["empty_dir"]}


def _part(i, criteria=FIXED):
    return {"id": i, "name": i, "description": i, "criteria": criteria, "volume": "30 lines", "fits_one_session": True,
            "writes": [f"{i}.py"], "runs": []}


def _maps(*to):
    return [{"criterion": c["name"], "child_id": i} for c, i in zip(FIXED, to)]


MAPPED = {**CRITERIA, "mappings": _maps("exts_py", "exts_py")}
ONE_PART = {**MAPPED, "subtasks": [_part("exts_py")]}
TWO_PARTS = {**CRITERIA, "subtasks": [_part("count", FIXED[:1]), _part("read", FIXED[1:])], "mappings": _maps("count", "read"),
             "deps": [{"from": "read", "to": "count", "glue": "the names it read"}],
             "accepted_risks": [{"item": "a file read while it is written", "predictability": "STATISTICAL", "p": 0.05,
                                 "impact": "low", "justification": "rare", "invalidation": "a directory always written"}],
             "denial": {"p": 0.05, "justification": "two plain functions"}}
ENDS = {"subtasks": [_part("exts_py")]}
BY_NUMBER, BY_TEXT, NOT_STATED = ({"items": [{"n": n, "stated": s}]} for n, s in (("1", True), (ONE, True), ("1", False)))


class Scripted:
    """Answers each structured question of an authoring from a script, the repairs in turn; keeps what each repair was told."""
    def __init__(self, stated, *repairs):
        self.stated, self.repairs, self.calls, self.told = stated, list(repairs), [], []

    def complete(self, *a, **k):
        return ""

    def complete_structured(self, prompt, user, schema, *a, **k):
        if prompt == D.AGREE_PROMPT:
            self.calls.append("agree")
            return {"contradictions": []}
        if prompt == D.STATED_PROMPT:
            self.calls.append("stated")
            return self.stated
        if prompt == D.CUT_PROMPT:          # …what the repair takes from the goal is read against his words: not asked
            self.calls.append("cut")
            return {"items": [{"n": str(i), "stated": False} for i in range(1, 4)]}
        self.calls.append("repair")
        self.told.append(user)
        return copy.deepcopy(self.repairs.pop(0)) if self.repairs else {}


def _built(monkeypatch, llm, criteria=(PROGRAM, ARGUMENT, UNASKED), progress=None, written=False):
    """The leaf of `criteria` built with its repairs scripted: (its children, its spec — `written`: as read back off the graph —, its problems)."""
    def clauses(engine, task, llm, criteria, read, stage):
        return {criterion_digest(c): [{"clause": SMALL, "admits": "is long", "pinned": True},
                                      {"clause": ONE, "admits": "is spread over files",
                                       "pinned": any(p.command == SINGLE for p in c.check)}]
                if ONE in c.description else [{"clause": c.description, "admits": "fails", "pinned": True}]
                for _, c in criteria}
    monkeypatch.setattr(D, "unpinned_clauses", clauses)
    spec = {"name": "exts", "root_criteria": copy.deepcopy(list(criteria)), "subtasks": [], "mappings": [],
            "deps": [], "accepted_risks": []}
    with drafting() as e:
        rid, out, problems = D._build_verified(spec, REQUEST, e, "root", "human", llm, progress=progress,
                                               agree=D._Agreement(llm, e, "root", REQUEST, True, False))
        return [str(k.id) for k in e.graph.get_active_children(rid)], (
            D.extract_spec(e, str(rid)) if written else out), problems


@pytest.mark.parametrize("stated, repair, criteria", [
    (BY_NUMBER, CRITERIA, (PROGRAM, ARGUMENT, UNASKED)), (BY_NUMBER, MAPPED, (PROGRAM, ARGUMENT, UNASKED)),
    (BY_TEXT, MAPPED, (PROGRAM, ARGUMENT, UNASKED)), (NOT_STATED, MAPPED, (PROGRAM, ARGUMENT, UNASKED)),
    (BY_TEXT, CRITERIA, (PROGRAM, ARGUMENT))],
    ids=["criteria-only", "mappings-by-number", "mappings-by-text", "mappings-not-stated", "criteria-only-none-unasked"])
def test_a_leaf_repaired_with_mappings_to_no_part_stays_a_leaf_with_one_repair(monkeypatch, stated, repair, criteria):
    llm = Scripted(stated, repair, ENDS)
    kids, spec, problems = _built(monkeypatch, llm, criteria)
    assert (kids, spec["subtasks"], spec["mappings"], problems) == ([], [], [], [])
    assert spec["root_criteria"] == FIXED or stated is NOT_STATED, "the repair's criteria are kept"
    assert SINGLE in [p["command"] for p in spec["root_criteria"][0]["check"]]
    assert "empty_dir" not in [c["name"] for c in spec["root_criteria"]]
    # …two calls more where the repair took a criterion of the goal: whether his words ask it, read twice
    assert llm.calls == ["agree", "stated", "repair", *(["cut"] * 2 if UNASKED in criteria else []), "agree"]


def test_mappings_and_seams_with_no_part_are_not_the_next_repairs_problems(monkeypatch):
    # …a second round there is, the clause left unpinned by the first; what it reads names no part
    first = {"root_criteria": [PROGRAM, ARGUMENT, UNASKED], "mappings": MAPPED["mappings"], "deps": [{"from": "a", "to": "b"}]}
    llm = Scripted(BY_NUMBER, first, MAPPED, ENDS)
    kids, spec, problems = _built(monkeypatch, llm)
    assert len(llm.told) == 2 and not any("exts_py" in t or "no such subtask" in t or "endpoint" in t for t in llm.told)
    assert (kids, spec["mappings"], spec["deps"], problems) == ([], [], [], [])


def test_one_part_a_repair_before_the_build_writes_is_folded_as_at_the_authoring(monkeypatch):
    llm = Scripted(BY_NUMBER, ONE_PART)
    kids, spec, _ = _built(monkeypatch, llm)
    whole = D._one_part_is_the_whole({"root_criteria": FIXED, "subtasks": [_part("exts_py")]})
    assert kids == [] and spec["subtasks"] == [] and llm.calls.count("repair") == 1
    assert [c for c in spec["root_criteria"] if c["name"] != "empty_dir"] == whole["root_criteria"]


def test_one_part_a_repair_after_the_build_writes_is_folded_as_at_the_authoring(monkeypatch):
    # …its first build has a problem, its second none
    told = iter([["the goal is not covered"]])
    monkeypatch.setattr(D, "_problems", lambda *a: next(told, []))
    llm = Scripted(BY_NUMBER, ENDS)
    kids, spec, problems = _built(monkeypatch, llm, FIXED)
    assert "the goal is not covered" in llm.told[0] and LEAF in llm.told[0]
    assert (kids, spec["subtasks"], spec["root_criteria"], problems) == ([], [], FIXED, [])


def test_two_parts_a_repair_writes_are_a_split_with_their_mappings_and_seams(monkeypatch):
    llm = Scripted(BY_NUMBER, TWO_PARTS)
    kids, spec, _ = _built(monkeypatch, llm)
    assert sorted(kids) == ["root.count", "root.read"]
    assert (spec["mappings"], spec["deps"]) == (TWO_PARTS["mappings"], TWO_PARTS["deps"])


UNFILED = _crit("argument", "Reads its argument.", "python exts.py DIR", "python3 {inputs}/none.py d")


@pytest.mark.parametrize("split, mends", [
    ({**TWO_PARTS, "subtasks": [TWO_PARTS["subtasks"][0], _part("read", [UNFILED])]}, {"subtasks": TWO_PARTS["subtasks"]}),
    ({**TWO_PARTS, "mappings": TWO_PARTS["mappings"][:1]}, {"mappings": TWO_PARTS["mappings"]})],
    ids=["a-probe-refused-before-the-build", "a-part-unmapped-after-it"])
def test_a_goal_a_repair_split_is_a_leaf_no_more_for_the_next(monkeypatch, split, mends):
    # …what mends it is a part or a mapping, which a leaf carries none of
    llm = Scripted(BY_NUMBER, split, mends)
    kids, spec, problems = _built(monkeypatch, llm)
    assert [LEAF in t for t in llm.told] == [True, False]
    assert (sorted(kids), spec["mappings"], problems) == (["root.count", "root.read"], TWO_PARTS["mappings"], [])


def test_two_built_parts_a_repair_merges_leave_a_plan_the_go_takes(monkeypatch):
    # …folded into the whole, the one left was gone from the spec while both stood in the graph the plan is written from
    shared = [{**p, "writes": ["exts.py"]} for p in TWO_PARTS["subtasks"]]
    two = {**TWO_PARTS, "subtasks": shared, "deps": []}
    merged = {"subtasks": [{**shared[0], "criteria": FIXED}], "mappings": _maps("count", "count"), "remove_subtask_ids": ["read"]}
    llm = Scripted(BY_NUMBER, two, {"mappings": two["mappings"]}, merged)
    kids, spec, _ = _built(monkeypatch, llm, written=True)
    assert kids == ["root.count"] and [k["id"] for k in spec["subtasks"]] == ["count"]
    assert D.go_refusals(spec, REQUEST) == []


SPLIT_MAPS = {**CRITERIA, "mappings": TWO_PARTS["mappings"]}


def test_an_empty_authoring_whose_repair_wrote_criteria_and_mappings_is_still_owed_its_parts(monkeypatch):
    llm = Scripted(BY_NUMBER, SPLIT_MAPS, TWO_PARTS)
    kids, spec, problems = _built(monkeypatch, llm, ())
    assert "no such subtask id" in llm.told[1] and not any(LEAF in t for t in llm.told)
    assert (sorted(kids), spec["mappings"], problems) == (["root.count", "root.read"], TWO_PARTS["mappings"], [])


@pytest.mark.parametrize("first", [SPLIT_MAPS, {**SPLIT_MAPS, "root_criteria": [*FIXED, UNASKED]}],
                         ids=["then-one-after-the-build", "then-one-before-it"])
def test_an_empty_authoring_left_without_its_parts_says_so(monkeypatch, first):
    llm = Scripted(BY_NUMBER, first, CRITERIA)
    kids, _, problems = _built(monkeypatch, llm, ())
    assert kids == [] and len(llm.told) > 1 and not any(LEAF in t for t in llm.told)
    assert problems == [f"mapping '{m['criterion']}'->{m['child_id']}: no such subtask id" for m in TWO_PARTS["mappings"]]


@pytest.mark.parametrize("repairs, said", [((MAPPED,), "2 mapping(s) with no part to name are not taken"),
                                           ((ONE_PART,), "its one part exts_py is folded into the whole")], ids=["mappings", "one-part"])
def test_what_a_leafs_repair_wrote_and_was_not_taken_is_in_the_log(monkeypatch, repairs, said):
    log = []
    _built(monkeypatch, Scripted(BY_NUMBER, *repairs), progress=log.append)
    assert [m for m in log if "the goal is a leaf" in m] == [f"repair: the goal is a leaf — {said}"]


def test_a_repair_that_writes_criteria_alone_logs_nothing_of_the_leaf(monkeypatch):
    log = []
    _built(monkeypatch, Scripted(BY_NUMBER, CRITERIA), progress=log.append)
    assert log and not any("the goal is a leaf" in m for m in log)


@pytest.mark.parametrize("spec, held", [
    ({"root_criteria": [PROGRAM], "subtasks": []}, True), ({}, False), ({"root_criteria": [PROGRAM], "subtasks": [_part("a")]}, False)],
    ids=["held-as-issued", "empty-authoring", "a-split"])
def test_what_was_not_authored_as_a_leaf_takes_a_repairs_part_and_mappings(monkeypatch, spec, held):
    """CONTROL: a split asked of a node held as issued, and an authoring that came back empty, are owed their parts."""
    monkeypatch.setattr(D, "admission_refusals", lambda sp, *a: [] if sp.get("mappings") else ["refused"])
    llm = Scripted(BY_NUMBER, MAPPED)
    agree = D._Agreement(llm, None, "root", REQUEST, False, held)
    assert D._repaired_before_build(spec, REQUEST, llm, "", None, held, agree)["mappings"] == MAPPED["mappings"]
    assert LEAF not in llm.told[0]


def test_the_repair_of_a_leaf_is_told_it_is_one(monkeypatch):
    llm = Scripted(BY_NUMBER, CRITERIA)
    _built(monkeypatch, llm)
    assert llm.told[0].count(LEAF) == 1


class Whole(Planned):
    """…a whole plan writing whose leaf fold left one criterion quoting nothing, its repairs in turn."""
    def complete_structured(self, system, user, schema):
        if system != loop.AUDIT_PROMPT or "add_root_criteria" in schema["properties"]:
            return super().complete_structured(system, user, schema)
        self.calls.append(("repair", user))
        crits = [{k: v for k, v in c.items() if k != "obligations"} for c in LEAF_PATCH["add_root_criteria"]]
        return [{"root_criteria": crits, "mappings": [{"criterion": c["name"], "child_id": "exts_py"} for c in crits]},
                {"subtasks": [_part("exts_py", crits)]}, {}][min([k for k, _ in self.calls].count("repair"), 3) - 1]


def test_a_whole_plan_writing_whose_repair_names_a_part_is_a_leaf_with_one_repair():
    fold = copy.deepcopy(LEAF_PATCH)
    fold["add_root_criteria"][1]["asked"] = ""
    fake, e = Whole(["atomic", "atomic"], [fold]), make_engine()
    decompose_into(e, "; ".join(o["obligation"] for o in OBLIGATIONS), llm=fake)
    stages = [k for k, _ in fake.calls]
    assert not e.graph.get_active_children(TaskId("root"))
    assert stages.count("repair") == 1 and len(stages) <= 12, stages
    e.stop()
