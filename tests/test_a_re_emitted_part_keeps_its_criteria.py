"""A part a repair or a fold writes again keeps each of its criteria the new text leaves out, and a criterion the answer
removes is said by name in the planning's progress. Measured on a live two-part plan (2026-12-28): its parts went from 12
criteria to 6 over the rounds, no line naming one that left, and the go was held on what they had decided."""
import pytest

import gfso.decompose as D
from gfso.decompose.loop import FOLD_SCHEMA, fold_merge
from tests.test_a_part_named_in_a_finding_stays_in_the_plan import RISKS, crit, folded, part, repaired

MEAN, HEADER, REFUSED = crit("mean"), crit("header, first line"), crit("rounds", "cat {inputs}/none.txt")
PINNED = crit("rounds", "./prog --rounds")
REMOVE = {"remove_subtask_criteria": [{"child_id": "stats", "criterion": HEADER["name"]}]}


def plan(third=REFUSED):
    return {"name": "g", "root_criteria": [crit("three lines"), crit("csv")], "accepted_risks": RISKS, "deps": [], "denial": {"p": 0.1, "justification": "j"},
            "subtasks": [part("stats", MEAN, HEADER, third), part("tocsv", crit("numbers"))],
            "mappings": [{"criterion": "three lines", "child_id": "stats"}, {"criterion": "csv", "child_id": "tocsv"}]}


def by_repair(monkeypatch, patch):
    spec, _, said = repaired(monkeypatch, {"subtasks": [part("stats", PINNED)], **patch}, spec=plan())
    return spec, said


def by_fold(monkeypatch, patch):
    again = {**part("stats", crit("rounds", "./prog --rounds 2")), "id": "root.stats"}
    return folded(monkeypatch, plan(PINNED), {"update_subtasks": [again], **{k: [{**x, "child_id": "root.stats"} for x in v]
                                                               for k, v in patch.items()}})


names = lambda spec: sorted(c["name"] for k in spec["subtasks"] if k["id"] == "stats" for c in k["criteria"])
both = pytest.mark.parametrize("by", [by_repair, by_fold])


@both
def test_a_criterion_the_new_text_leaves_out_stays_and_is_said(monkeypatch, by):
    spec, said = by(monkeypatch, {})
    assert names(spec) == ["header, first line", "mean", "rounds"]
    assert next(c for k in spec["subtasks"] for c in k["criteria"] if c["name"] == "rounds")["check"][0]["command"].startswith(
        "./prog --rounds"), "one it writes again is the new one"
    assert any("stats keeps «mean», «header, first line»" in x for x in said), said


@both
def test_a_criterion_the_answer_removes_leaves_and_is_said_by_name(monkeypatch, by):
    spec, said = by(monkeypatch, REMOVE)
    assert names(spec) == ["mean", "rounds"]
    assert any("-V(stats) «header, first line»" in x for x in said), said


@both
def test_a_part_need_not_be_written_again_to_lose_a_criterion(monkeypatch, by):
    out = (D._patched(plan(), REMOVE) if by is by_repair else fold_merge(plan(), REMOVE)[0])
    assert names(out) == ["mean", "rounds"] and names(plan()) == ["header, first line", "mean", "rounds"]


def test_a_root_criterion_leaves_a_fold_or_a_repair_by_name():
    said, remove = [], {"remove_root_criteria_names": ["csv"]}
    D._patched(plan(), remove, progress=said.append)
    assert "«csv»" in said[0] and any("«csv»" in x for x in fold_merge(plan(), remove)[1])


def test_a_new_name_beside_an_old_one_is_two_criteria_and_said():
    """Nothing in the answer tells a rename from an addition but its own removal of the old name: none guessed."""
    said = []
    out = D._patched(plan(), {"root_criteria": [crit("csv by contract")]}, progress=said.append)
    assert [c["name"] for c in out["root_criteria"]] == ["csv by contract", "three lines", "csv"]
    assert "«csv»" in said[0] and "beside the new «csv by contract»" in said[0]


def test_a_fold_that_writes_again_only_what_stands_changes_nothing():
    was = plan()
    out, ops = fold_merge(was, {"update_subtasks": [part("stats", HEADER)]})
    assert ops == [] and out["subtasks"] == was["subtasks"]


def test_a_removed_criterion_whose_new_text_is_refused_comes_back_said(monkeypatch):
    """A rename whose new check no round could pin: the old text stands again, and the progress says so."""
    spec, _, said = repaired(monkeypatch, {}, {"subtasks": [part("stats", PINNED, crit("top", "cat {inputs}/no.txt"))], **REMOVE},
                             spec=plan())
    assert names(spec) == ["header, first line", "mean", "rounds"]
    assert "stats / header, first line comes back" in said[-1], said


def test_the_folds_author_is_told_what_leaves_a_part():
    assert "`remove_subtask_criteria`" in FOLD_SCHEMA["properties"]["update_subtasks"]["description"]
    assert "remove_subtask_criteria" in FOLD_SCHEMA["properties"]
