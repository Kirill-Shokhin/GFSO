"""A goal read as one executor's whole is planned without the split search (§3.7, §9.9): its fold reads only the
obligations of its words and writes one root criterion per obligation; a goal with separable parts takes the full path,
and a leaf that turns out to hold parts is planned once more by it. Only a goal no node holds yet is read so: a node's own
split is owed by its parent's estimate, and one leaf reading may not overturn it."""
import json

from gfso.core.types import TaskId
from gfso.decompose import decompose_into, loop as L
from gfso.engine.validation import split_owed
from tests.test_one_session_carries_a_scope import _project

OBLIGATIONS = [{"obligation": "prints the count", "admits": "prints nothing"},
               {"obligation": "exits 1 on a missing file", "admits": "exits 0"}]


def _crit(name):
    return {"name": name, "description": name, "asked": name,
            "check": [{"behaviour": name, "command": "./prog", "expect": "1"}]}


LEAF_PATCH = {"name": "Count", "add_root_criteria": [_crit(o["obligation"]) for o in OBLIGATIONS]}
SPLIT_PATCH = {"name": "Two", "add_root_criteria": [_crit("whole")],
               "add_subtasks": [{"id": "a", "name": "A", "description": "a", "criteria": [_crit("a")]}],
               "add_mappings": [{"criterion": "whole", "child_id": "a"}]}


class Fake:
    """Answers each stage by what it asks; records the stage of every call in order."""
    def __init__(self, leaf_verdicts, folds):
        self.verdicts, self.folds, self.calls = list(leaf_verdicts), list(folds), []

    def complete(self, prompt, context=""):
        if context == L.SEARCH_PROMPT:
            self.calls.append(("search", prompt))
            return "SEARCH FINDING: a seam between reader and counter"
        if context.startswith("# ATOMICITY CHECKER"):
            self.calls.append(("leaf", prompt))
            return json.dumps({"verdict": self.verdicts.pop(0), "why": "w", "fits_one_session": True})
        self.calls.append(("obligations", prompt))
        return json.dumps({"gaps": OBLIGATIONS})

    def complete_structured(self, system, user, schema):
        if schema is not L.FOLD_SCHEMA:
            return {}
        self.calls.append(("fold", user))
        return self.folds.pop(0) if self.folds else {}


def _stages(fake):
    return [k for k, _ in fake.calls]


def test_a_leaf_goal_makes_no_search_call_and_its_criteria_are_its_obligations():
    fake = Fake(["atomic", "atomic"], [LEAF_PATCH])
    spec = L.decompose_spec("count the lines of a file", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "obligations", "fold", "leaf"]
    fold = fake.calls[2][1]
    assert "THIS GOAL IS A LEAF" in fold and "SEARCH FINDING" not in fold
    assert all(o["obligation"] in fold for o in OBLIGATIONS)
    assert [c["name"] for c in spec["root_criteria"]] == [o["obligation"] for o in OBLIGATIONS]
    assert not spec["subtasks"]


def test_a_goal_with_separable_parts_takes_the_full_path():
    fake = Fake(["separable"], [SPLIT_PATCH])
    spec = L.decompose_spec("a reader and a counter", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "search", "obligations", "fold"]
    assert "THIS GOAL IS A LEAF" not in fake.calls[3][1] and "SEARCH FINDING" in fake.calls[3][1]
    assert [c["id"] for c in spec["subtasks"]] == ["a"]


def test_a_leaf_whose_fold_yields_parts_is_planned_once_more_by_the_full_path():
    fake = Fake(["atomic"], [SPLIT_PATCH, SPLIT_PATCH])
    spec = L.decompose_spec("count the lines of a file", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "obligations", "fold", "search", "fold"]
    assert "SEARCH FINDING" in fake.calls[4][1] and "THIS GOAL IS A LEAF" not in fake.calls[4][1]
    assert [c["id"] for c in spec["subtasks"]] == ["a"]


def test_a_leaf_whose_criteria_read_separable_is_planned_once_more_by_the_full_path():
    fake = Fake(["atomic", "separable"], [LEAF_PATCH, SPLIT_PATCH])
    spec = L.decompose_spec("count the lines of a file", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "obligations", "fold", "leaf", "search", "fold"]
    assert [c["id"] for c in spec["subtasks"]] == ["a"]


def test_a_node_whose_split_is_owed_is_planned_by_the_full_path_with_no_leaf_reading(tmp_path):
    e, _ = _project(tmp_path, fits=False)
    kid = e.graph.get_task(TaskId("root.a"))
    assert split_owed(e._graph, kid), "its parent's plan estimated it past one session"
    fake = Fake(["atomic", "atomic"], [])                     # …a leaf reader that would say "one whole"
    decompose_into(e, "part a", root_id="root.a", llm=fake, author=str(kid.assignee))   # …its empty fold plans nothing
    assert "leaf" not in _stages(fake) and _stages(fake)[:1] == ["search"]
    e.stop()
