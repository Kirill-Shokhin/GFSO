"""A goal read as one executor's whole is planned without the split search (§3.7, §9.9): its fold reads only the
obligations of its words, each answered by a root criterion and each criterion naming those it answers — asked once more
where it does not; a goal with separable parts takes the full path, and a leaf that turns out to hold parts, or whose
fold asked twice still leaves an obligation unanswered or a criterion on none, is planned once more by it. Only a goal no node holds yet is read so: a node's own split is owed by its parent's estimate, and one leaf reading may not
overturn it."""
import json

import pytest

from gfso.config import SUFFICIENCY_READINGS
from gfso.core.types import TaskId
from gfso.decompose import decompose_into, loop as L
from gfso.engine.validation import split_owed
from tests.support import make_engine, words_read
from tests.test_one_session_carries_a_scope import _project

OBLIGATIONS = [{"obligation": "prints the count", "admits": "prints nothing"},
               {"obligation": "exits 1 on a missing file", "admits": "exits 0"}]


HAND = "Until now it was done by hand."


def _crit(name):
    return {"name": name, "description": name, "asked": name,
            "check": [{"behaviour": name, "command": "./prog", "expect": "1"}]}


def _leaf(*decides):
    """A leaf fold of one criterion per entry, each naming the listed obligation(s) it answers (None: it names none)."""
    names = [o["obligation"] for o in OBLIGATIONS] + [f"extra {n}" for n in range(3)]
    return {"name": "Count", "add_root_criteria": [
        _crit(name) | ({} if n is None else {"obligations": n if isinstance(n, list) else [n]}) for name, n in zip(names, decides)]}


LEAF_PATCH = _leaf(1, 2)
SPLIT_PATCH = {"name": "Two", "add_root_criteria": [_crit("whole")],
               "add_subtasks": [{"id": "a", "name": "A", "description": "a", "criteria": [_crit("a")]}],
               "add_mappings": [{"criterion": "whole", "child_id": "a"}]}


class Fake:
    """Answers each stage by what it asks; records the stage of every call in order."""
    def __init__(self, leaf_verdicts, folds, gaps=OBLIGATIONS, fits=True):
        self.verdicts, self.folds, self.calls = list(leaf_verdicts), list(folds), []
        self.gaps, self.schemas, self.fits = gaps, [], fits

    def complete(self, prompt, context=""):
        if context == L.SEARCH_PROMPT:
            self.calls.append(("search", prompt))
            return "SEARCH FINDING: a seam between reader and counter"
        if context.startswith("# ATOMICITY CHECKER"):
            self.calls.append(("leaf", prompt))
            return json.dumps({"verdict": self.verdicts.pop(0), "why": "w", "fits_one_session": self.fits})
        self.calls.append(("obligations", prompt))
        # …a gap of history is on the sentence of it, which the reading calls background
        return json.dumps(words_read(prompt, [{**g, "sentence": HAND} if g.get("kind") == "background" else g for g in self.gaps],
                                     background={HAND: "history"} if HAND in prompt else {}))

    def complete_structured(self, system, user, schema):
        if "add_root_criteria" not in schema["properties"]:
            return {}
        self.calls.append(("fold", user))
        self.schemas.append(schema)
        return self.folds.pop(0) if self.folds else {}


class Refused(Fake):
    """…whose call number `at` is refused by what stops the project: no answer, the refusal on its record, as an adapter
    leaves it."""
    def __init__(self, at, folds=(LEAF_PATCH, SPLIT_PATCH)):
        super().__init__(["atomic", "atomic"], folds)
        self.at = at

    def _unless_refused(self, answer, nothing):
        if len(self.calls) != self.at:
            return answer
        self.calls.append({"ended": "unauthorized", "error": "no credential of 'claude' is in force"})
        return nothing

    def complete(self, prompt, context=""):
        return self._unless_refused(super().complete(prompt, context), "")

    def complete_structured(self, system, user, schema):
        return self._unless_refused(super().complete_structured(system, user, schema), {})


class Planned(Fake):
    """…through a whole plan writing: what is asked of the plan once it is folded, each question in its own shape — no
    contradiction, every clause pinned, every obligation decided."""
    def complete(self, prompt, context=""):
        if context.startswith("You read ONE node's goal") or context.startswith("# ATOMICITY CHECKER") \
                or context == L.SEARCH_PROMPT:
            return super().complete(prompt, context)
        numbers = [str(n) for n in range(1, len(OBLIGATIONS) + 1)]
        if context.startswith("You split obligations"):
            self.calls.append(("clauses", prompt))
            return json.dumps({"items": [{"n": n, "clauses": [{"clause": o["obligation"], "admits": o["admits"]}]}
                                         for n, o in zip(numbers, OBLIGATIONS)]})
        if context.startswith("You assess whether stated criteria"):
            self.calls.append(("decide", prompt))
            return json.dumps({"decided": numbers})
        raise AssertionError(f"a question this fake does not know: {context[:200]}")

    def complete_structured(self, system, user, schema):
        return ({"contradictions": []} if "contradictions" in schema["properties"]
                else super().complete_structured(system, user, schema))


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
    assert not spec["subtasks"] and not any("obligations" in c for c in spec["root_criteria"])


def test_writing_the_plan_of_a_new_goal_makes_no_search_call():
    # …by the entry plan writing calls, on a project holding no node: that the goal is new is read there, not told
    fake, e = Planned(["atomic", "atomic"], [LEAF_PATCH]), make_engine()
    done = decompose_into(e, "; ".join(o["obligation"] for o in OBLIGATIONS), llm=fake)
    # …his words read before the plan by every reading of the one round, and by none after it
    ahead = ["leaf", *["obligations"] * SUFFICIENCY_READINGS, "fold", "leaf"]
    assert _stages(fake)[:len(ahead)] == ahead and not {"search", "obligations"} & set(_stages(fake)[len(ahead):])
    root = e.graph.get_task(TaskId("root"))
    assert [c.name for c in root.spec.criteria] == [o["obligation"] for o in OBLIGATIONS]
    assert not e.graph.get_active_children(root.id) and not done.undecided_obligations
    e.stop()


@pytest.mark.parametrize("decides", [(1, 2, 1), ([1, 2],), (1.0, 2.0), ("1", "2"), ([1, 2], 2)],
                         ids=["two-on-one-demand", "one-on-two-restating", "floats", "strings", "overlapping"])
def test_a_leaf_answering_every_obligation_by_criteria_that_each_name_one_stands(decides):
    fake = Fake(["atomic", "atomic"], [_leaf(*decides)])
    spec = L.decompose_spec("count the lines of a file", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "obligations", "fold", "leaf"]
    assert len(spec["root_criteria"]) == len(decides)


def test_an_obligation_the_reader_lists_twice_is_answered_by_one_criterion_naming_both():
    fake = Fake(["atomic", "atomic"], [_leaf([1, 3], 2)], [*OBLIGATIONS, OBLIGATIONS[0]])
    spec = L.decompose_spec("count the lines of a file", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "obligations", "fold", "leaf"] and len(spec["root_criteria"]) == 2


UNMET = [((1,), "obligation 2 is answered by no criterion: exits 1 on a missing file"),
         ((1, 1), "obligation 2 is answered by no criterion: exits 1 on a missing file"),
         ((1, 2, None), "criterion 'extra 0' names no listed obligation"),
         ((1, 2, 7), "criterion 'extra 0' names no listed obligation"),
         ((1, 2, True), "criterion 'extra 0' names no listed obligation"),
         ((1, [2, 7]), "criterion 'exits 1 on a missing file' names [7], on no line of the list")]
IDS = ["unanswered", "two-on-one-none-on-the-other", "no-number", "not-listed", "not-a-number", "one-of-two-not-listed"]


@pytest.mark.parametrize("decides, said", UNMET, ids=IDS)
def test_a_leaf_fold_that_leaves_one_unmet_is_asked_once_more_naming_it_and_no_search_is_made(decides, said):
    fake = Fake(["atomic", "atomic"], [_leaf(*decides), LEAF_PATCH])
    spec = L.decompose_spec("count the lines of a file", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "obligations", "fold", "fold", "leaf"]
    assert said in fake.calls[3][1] and said not in fake.calls[2][1]
    assert fake.calls[3][1].count("\n- obligation ") + fake.calls[3][1].count("\n- criterion ") == 1, "only what is unmet"
    assert fake.schemas[1] is fake.schemas[0] and len(spec["root_criteria"]) == 2


@pytest.mark.parametrize("decides, said", UNMET, ids=IDS)
def test_a_leaf_fold_unmet_twice_is_planned_once_more_by_the_full_path(decides, said):
    fake = Fake(["atomic", "atomic"], [_leaf(*decides), _leaf(*decides), SPLIT_PATCH])
    spec = L.decompose_spec("count the lines of a file", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "obligations", "fold", "fold", "search", "fold"]
    assert "THIS GOAL IS A LEAF" not in fake.calls[5][1]
    assert [c["id"] for c in spec["subtasks"]] == ["a"]


def test_a_leaf_fold_may_decide_the_obligations_in_any_order():
    fake = Fake(["atomic", "atomic"], [_leaf(2, 1)])
    spec = L.decompose_spec("count the lines of a file", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "obligations", "fold", "leaf"] and len(spec["root_criteria"]) == 2


def test_a_goal_with_separable_parts_takes_the_full_path():
    fake = Fake(["separable"], [SPLIT_PATCH])
    spec = L.decompose_spec("a reader and a counter", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "search", "obligations", "fold"]
    assert "THIS GOAL IS A LEAF" not in fake.calls[3][1] and "SEARCH FINDING" in fake.calls[3][1]
    assert [c["id"] for c in spec["subtasks"]] == ["a"]


def test_a_goal_of_one_piece_past_one_session_takes_the_full_path():
    fake = Fake(["atomic"], [SPLIT_PATCH], fits=False)
    spec = L.decompose_spec("one long proof", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "search", "obligations", "fold"]
    assert "THIS GOAL IS A LEAF" not in fake.calls[3][1] and "SEARCH FINDING" in fake.calls[3][1]
    assert [c["id"] for c in spec["subtasks"]] == ["a"]


def test_a_leaf_whose_fold_yields_parts_is_planned_once_more_by_the_full_path():
    # …every obligation answered, so the parts alone send it on: the answered check must not stand in for this one
    fake = Fake(["atomic", "atomic"], [{**LEAF_PATCH, "add_subtasks": SPLIT_PATCH["add_subtasks"]}, SPLIT_PATCH])
    spec = L.decompose_spec("count the lines of a file", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "obligations", "fold", "search", "fold"]
    assert "SEARCH FINDING" in fake.calls[4][1] and "THIS GOAL IS A LEAF" not in fake.calls[4][1]
    assert [c["id"] for c in spec["subtasks"]] == ["a"]


def test_a_leaf_whose_criteria_read_separable_is_planned_once_more_by_the_full_path():
    fake = Fake(["atomic", "separable"], [LEAF_PATCH, SPLIT_PATCH])
    spec = L.decompose_spec("count the lines of a file", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "obligations", "fold", "leaf", "search", "fold"]
    assert [c["id"] for c in spec["subtasks"]] == ["a"]


def test_the_leaf_fold_is_asked_that_each_obligation_be_answered_and_each_criterion_say_which():
    fake = Fake(["atomic", "separable"], [LEAF_PATCH, SPLIT_PATCH])
    L.decompose_spec("count the lines of a file", llm=fake, new_goal=True)
    (leaf, full), (asked, full_asked) = fake.schemas, (p for k, p in fake.calls if k == "fold")
    item = leaf["properties"]["add_root_criteria"]["items"]
    assert "obligations" in item["required"] and item["properties"]["obligations"]["items"] == {"type": "integer"}
    assert "`obligations` the number(s)" in asked and "every obligation listed answered by one" in asked
    assert "each root criterion names the obligation(s) it answers" in asked
    assert all(f"{n}. {o['obligation']}\n" in asked for n, o in enumerate(OBLIGATIONS, 1))
    assert "one check may decide several" not in asked and "Author the split" not in asked
    assert full is L.FOLD_SCHEMA and "one check may decide several" in full_asked
    assert all(f"- {o['obligation']}\n" in full_asked for o in OBLIGATIONS)


HISTORY = {"obligation": "it was done by hand until now", "admits": "nothing", "kind": "background"}


@pytest.mark.parametrize("at", [0, 1, 2])
def test_a_sentence_that_obliges_nothing_is_owed_no_criterion(at):
    gaps = [*OBLIGATIONS[:at], HISTORY, *OBLIGATIONS[at:]]
    fake = Fake(["atomic", "atomic"], [LEAF_PATCH], gaps)
    spec = L.decompose_spec(f"count lines\n{HAND}", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "obligations", "fold", "leaf"] and len(spec["root_criteria"]) == 2
    assert HISTORY["obligation"] not in fake.calls[2][1]


def test_a_leaf_with_a_criterion_on_a_sentence_that_obliges_nothing_does_not_stand():
    fake = Fake(["atomic", "atomic"], [_leaf(1, 2, 3), _leaf(1, 2, 3), SPLIT_PATCH], [*OBLIGATIONS, HISTORY])
    spec = L.decompose_spec(f"count lines\n{HAND}", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "obligations", "fold", "fold", "search", "fold"]
    assert [c["id"] for c in spec["subtasks"]] == ["a"] and HISTORY["obligation"] not in fake.calls[5][1]


def test_a_further_instance_is_still_owed_its_criterion_before_any_pin_stands():
    gaps = [OBLIGATIONS[0], OBLIGATIONS[1] | {"kind": "further_instance"}]
    fake = Fake(["atomic", "atomic"], [_leaf(1), LEAF_PATCH], gaps)
    L.decompose_spec("count the lines of a file", llm=fake, new_goal=True)
    assert _stages(fake) == ["leaf", "obligations", "fold", "fold", "leaf"]


@pytest.mark.parametrize("at", [1, 2, 3, 4], ids=["leaf", "obligations", "fold", "closing-leaf"])
def test_a_refused_call_of_the_leaf_path_makes_no_further_model_call(at):
    fake = Refused(at)
    assert L.decompose_spec("count the lines of a file", llm=fake, new_goal=True) == {}
    assert len(fake.calls) == at + 1, "the refused call, its refusal, and nothing asked after it"


def test_a_refused_second_asking_of_the_leaf_fold_makes_no_further_model_call():
    fake = Refused(4, [_leaf(1), LEAF_PATCH, SPLIT_PATCH])
    assert L.decompose_spec("count the lines of a file", llm=fake, new_goal=True) == {}
    assert [c[0] for c in fake.calls[:4]] == ["leaf", "obligations", "fold", "fold"] and len(fake.calls) == 5


def test_a_node_whose_split_is_owed_is_planned_by_the_full_path_with_no_leaf_reading(tmp_path):
    e, _ = _project(tmp_path, fits=False)
    kid = e.graph.get_task(TaskId("root.a"))
    assert split_owed(e._graph, kid), "its parent's plan estimated it past one session"
    fake = Fake(["atomic", "atomic"], [])                     # …a leaf reader that would say "one whole"
    decompose_into(e, "part a", root_id="root.a", llm=fake, author=str(kid.assignee))   # …its empty fold plans nothing
    assert "leaf" not in _stages(fake) and _stages(fake)[:1] == ["search"]
    e.stop()
