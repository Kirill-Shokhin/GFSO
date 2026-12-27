"""The author of a leaf's plan is shown what the plan is then decided against (§8.3 FM-1.f): every obligation the readings
of the person's words joined to, each with every clause any of them gave, under it. What is numbered — owed a criterion —
stays one reading's list, in its own words, so what is shown asks no criterion more and no call more.

`three_readings_of_a_small_request.json`: one request's obligations as two plans' records held them, dealt to the three
readings they were joined from, and the clause each plan was left open on."""
import json
import re
from pathlib import Path

import pytest

from gfso.core.types import TaskId
from gfso.critic.runner import REST
from gfso.decompose import decompose_into, loop as L
from tests.support import lines_asked, make_engine, numbered_words, words_read

STORED = json.loads((Path(__file__).parent / "fixtures" / "three_readings_of_a_small_request.json").read_text(encoding="utf-8"))
REQUEST, RECORDS = STORED["request"], STORED["records"]
stored = pytest.mark.parametrize("record", RECORDS.values(), ids=RECORDS)


class Author:
    """A model that reads the person's words as `readings` say, in turn — every sentence but those of `split` a demand, one
    of these only where that reading names something on it —, answers each of the `owed` numbered obligations by a criterion
    of its own, each clause of it pinned, and finds every line decided; `asked`, each call's question by its kind."""
    def __init__(self, readings, owed, split=()):
        self.readings, self.owed, self.split, self.asked = list(readings), owed, split, []

    def complete(self, prompt, context=""):
        kind = next(k for k, begins in {"leaf": "# ATOMICITY CHECKER", "read": "You read ONE node's goal", "clauses": "You split",
                                        "witness": "You run a stated result", "decide": "You assess whether"}.items()
                    if context.startswith(begins))
        self.asked.append((kind, prompt))
        return json.dumps({
            "leaf": lambda: {"verdict": "atomic", "why": "w", "fits_one_session": True},
            "read": lambda: words_read(prompt, self.readings.pop(0), demand={
                s: "" for s in numbered_words(prompt).values() if s not in self.split}),
            "clauses": lambda: {"items": [{"n": str(n), "clauses": [{"clause": f"c{n}", "admits": f"not c{n}"}]}
                                          for n in range(1, self.owed + 1)]},
            "witness": lambda: {"results": [{"n": "1", "fails": ["P1"], "clause": "expect"}]},
            "decide": lambda: {"decided": [n for own in lines_asked(prompt) for n in own]}}[kind]())

    def complete_structured(self, system, user, schema):
        if "contradictions" in schema["properties"]:
            self.asked.append(("agree", user))
            return {"contradictions": []}
        self.asked.append(("fold", user))
        return {"name": "Exts", "add_root_criteria": [
            {"name": f"c{n}", "description": f"c{n}", "asked": REQUEST, "obligations": [n],
             "check": [{"behaviour": f"c{n}", "command": "./prog", "expect": "1"}]} for n in range(1, self.owed + 1)]}

    def of(self, kind):
        return [q for k, q in self.asked if k == kind]


def _planned(readings, owed, request=REQUEST, split=()):
    """(the author, the criteria its plan landed with) of a whole plan writing."""
    author, e = Author(readings, owed, split), make_engine()
    decompose_into(e, request, llm=author)
    root = e.graph.get_task(TaskId("root"))
    e.stop()
    return author, [c.name for c in root.spec.criteria]


def _shown(fold: str) -> dict:
    """{obligation: its clauses} as the author's prompt lists them, numbered or not."""
    listed = fold.partition("# THE GOAL'S OBLIGATIONS")[2].partition("# THIS GOAL IS A LEAF")[0]
    return {words: re.findall(r"^  clause: (.*)$", under, re.M)
            for words, under in re.findall(r"^(?:\d+\.|-) (.*)\n((?:  .*\n?)*)", listed, re.M)}


def _decided(prompt: str) -> dict:
    """{obligation: the clauses it is asked by} of the deciding call's list."""
    groups = prompt.partition("AS ITS READING NAMED THEM\n")[2].partition("\n\nEach numbered line")[0].split("\n\n")
    lines = [[re.sub(r"^(?:## |\d+\. )", "", x) for x in g.splitlines()] for g in groups]
    return {own[0]: [c for c in own[1:] if c != REST] for own in lines}


def _numbered(fold: str) -> int:
    return len(re.findall(r"^\d+\. .*\n  breaks it: ", fold, re.M))


@stored
def test_every_obligation_the_plan_is_decided_against_was_shown_to_its_author_with_its_clauses(record):
    author, _ = _planned(record["readings"], len(record["readings"][0]))
    (fold,), (decide,) = author.of("fold"), author.of("decide")
    shown, asked = _shown(fold), _decided(decide)
    assert shown == asked, "each obligation, and each clause under its own"
    assert record["left_open"] in sum(asked.values(), [])


@stored
def test_what_is_shown_owes_no_criterion_more_and_asks_no_call_more(record):
    author, criteria = _planned(record["readings"], owed := len(record["readings"][0]))
    assert _numbered(author.of("fold")[0]) == owed and criteria == [f"c{n}" for n in range(1, owed + 1)]
    assert [k for k, _ in author.asked] == ["leaf", "read", "read", "read", "fold", "leaf", "agree", "clauses",
                                           *["witness"] * owed, "decide"]


COUNTS, EXITS = "It counts the lines of a file.", "It exits 1 on a missing file."


def _gap(words, sentence, clause):
    return {"obligation": words, "admits": f"not {words}", "sentence": sentence, "clauses": [{"clause": clause, "admits": f"not {clause}"}]}


def test_a_numbered_obligation_another_reading_said_in_other_words_has_that_readings_clauses_too():
    # …the reading whose list is numbered is not the one whose wording the join kept
    readings = [[_gap("counts the lines of a file", COUNTS, "an empty file has 0")],
                [_gap("counts the lines of the file", COUNTS, "the last line counts"), _gap("exits 1 on a missing file", EXITS, "exit 1")],
                []]
    author, _ = _planned(readings, 2, f"{COUNTS}\n{EXITS}")
    fold = author.of("fold")[0]
    joined = "counts the lines of a file"
    assert _decided(author.of("decide")[0]) == {joined: ["an empty file has 0", "the last line counts"],
                                                "exits 1 on a missing file": ["exit 1"]}
    assert _shown(fold) == {"counts the lines of the file": [joined, "an empty file has 0", "the last line counts"],
                            "exits 1 on a missing file": ["exit 1"]}, "in its own words, the joined ones under it"
    assert _numbered(fold) == 2 and L.BESIDE not in fold, "nothing is left beside the two"


def test_what_the_readings_split_on_is_shown_whole_and_said_to_be_owed_nothing():
    readings = [[_gap("counts the lines of a file", COUNTS, "every line"), _gap("exits 1 on a missing file", EXITS, "exit 1")],
                [_gap("prints a message naming the path", EXITS, "names the path")], []]
    author, _ = _planned(readings, 2, f"{COUNTS}\n{EXITS}", split=(EXITS,))
    fold = author.of("fold")[0]
    assert _shown(fold) == _decided(author.of("decide")[0]) and len(_shown(fold)) == 3
    owed, numbered, beside = fold.split(L.WELCOME)
    assert "counts the lines of a file" in owed
    assert "2. exits 1 on a missing file" in numbered and "- prints a message naming the path" in beside


MISSING = "On a missing file it prints a message naming the path and exits with code 1."
COUNT, EXIT, PRINT = [{"obligation": words, "admits": f"not {words}", "sentence": on} for words, on in [
    ("counts the lines of a file", COUNTS), ("exits with code 1 when the file is missing", MISSING),
    ("prints a message when the file is missing", MISSING)]]


@pytest.mark.parametrize("readings, owed", [([[COUNT, EXIT, PRINT], [], []], 3), ([[EXIT], [COUNT, PRINT], []], 2)],
                         ids=["one-reading-names-both", "the-numbered-one-joined-to-anothers"])
def test_two_duties_the_join_takes_for_one_are_both_shown(readings, owed):
    author, _ = _planned(readings, owed, f"{COUNTS}\n{MISSING}")
    fold = author.of("fold")[0]
    assert PRINT["obligation"] not in author.of("decide")[0], "the join kept the other duty's words alone"
    assert {EXIT["obligation"], PRINT["obligation"]} <= {*_shown(fold), *sum(_shown(fold).values(), [])}
    assert re.search(rf"^\d+\. {PRINT['obligation']}\n  breaks it: {PRINT['admits']}$", fold, re.M), "a line keeps its own words"
    assert _numbered(fold) == owed


@pytest.mark.parametrize("rule", [
    "The plan is decided clause by clause: the checks that answer a line refuse a result that breaks any one `clause` under it.",
    "# THE SAME WORDS AS OTHER READINGS NAMED THEM — the plan is decided against these too\n",
    "They carry no number: `obligations` names none of them.",
    "Where one asks more than the numbered line it restates, the pinned checks of a criterion that answers that line refuse "
    "that too.",
    "One that no numbered line restates is answered by a criterion that names the numbered line closest to it."],
    ids=["by-clause", "decided-too", "no-number", "asks-more", "restates-none"])
def test_the_author_is_told_how_what_it_is_shown_is_answered(rule):
    author, _ = _planned((record := RECORDS["the argument"])["readings"], len(record["readings"][0]))
    assert rule in author.of("fold")[0]
