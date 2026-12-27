"""What a plan's review left is told to the person as what the review FOUND, each sort by its own sentence. One sentence
stood for all of it — «No check decides N thing(s) of what they asked» —, false of a further case (a check of it runs),
unread of an obligation the checker never answered for, and a claim about whose words a criterion's clause holds.

The plans under `fixtures/plans` are files the system wrote for one request, their reviews as recorded:
`criterion_clauses_unnamed` before a clause's criterion was named beside it, `further_case` with one open obligation and
one further case, `criterion_clause` with one clause of its criterion.

CONTROLS (each run, each red): `_told` without its unanswered sentence, its further case or its clause → that sort's test;
the kind read as any kind → `unprobed_condition`'s; the name read off `criterion` alone → the unnamed clauses'; the note's
rest counted from another number → the count's; the silent uncounted (`undecided_count`) → the plan's answer's."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from gfso import tools_llm as TL
from gfso.core.graph.review import at_contact
from gfso.critic import runner as R
from gfso.decompose import artifact as A

PLANS = Path(__file__).parent / "fixtures" / "plans"
COUNTS = "Счёт файлов по расширению без подкаталогов"
ARGUMENT = "The utility takes the directory as its command-line argument: `python exts.py КАТАЛОГ`."


def _text(name: str) -> str:
    return (PLANS / f"{name}.gfso").read_text(encoding="utf-8")


def _review(name: str) -> dict:
    return A.parse(_text(name))["review"]


def _lines(*residue) -> list:
    return at_contact({"residue": residue})["at_contact"]


@pytest.mark.parametrize("plan, told", [
    ("criterion_clauses_unnamed", [
        f"the plan's criterion «{COUNTS}» states «Учитываются только записи, не являющиеся каталогами.»; the review found no "
        "check of that criterion that refuses «Каталог с именем `logs.d` учтён как файл под ключом `d`»",
        f"the plan's criterion «{COUNTS}» states «Содержимое подкаталогов не учитывается.»; the review found no "
        "check of that criterion that refuses «Файл, лежащий внутри подкаталога, учтён в счётчиках»"]),
    ("criterion_clause", [
        "the plan's criterion «Prints per-extension file counts for the given directory» states «The program prints exactly "
        "one line for each extension.»; the review found no check of that criterion that refuses «Output in which one "
        "extension has two or more lines while the others have one each»"])])
def test_a_criterions_clause_is_told_as_the_plans_criterions(plan, told):
    assert at_contact(_review(plan))["at_contact"] == told


def test_a_further_case_is_told_beside_the_check_that_runs():
    (line,) = at_contact(_review("further_case"))["at_contact"]
    assert line.startswith("the review found a check of «Counts only the files directly in the directory, without "
                           "subdirectories.» and a further case it found no check of: «Subdirectories are not counted")
    assert "data.txt" in line and "RE-CHECKED" not in line


def test_an_obligation_left_undecided_is_told_as_not_found_decided():
    (g,) = _review("further_case")["undecided_obligations"]
    for kind in ("", "unprobed_condition"):         # …an open one, whatever kind it is held as, is no further case
        (line,) = _lines({**g, "kind": kind})
        assert line.startswith(f"the review found no check that decides «{ARGUMENT}»; what it says could pass: «Runs as")
        assert "sys.argv[-1]" in line


def test_an_obligation_the_checker_gave_no_answer_for_is_told_so():
    (g,) = _review("further_case")["undecided_obligations"]
    (case,) = _review("further_case")["residue"]
    fresh = {"obligation": ARGUMENT, "admits": "it needs another invocation"}
    silent = R._undecided_now(fresh, {1: ARGUMENT}, {1: []}, [1], False)        # …read, its one line twice left unanswered
    for unread in (R._not_rechecked(g, "the checker did not answer"), silent):
        assert _lines(unread) == [f"the checker gave no answer for «{ARGUMENT}»"]
    assert _lines(R._not_rechecked(case, "the checker did not answer")) == [
        f"the checker gave no answer for «{case['obligation']}»"]
    # …one line of it objected to: the checker answered
    answered = R._undecided_now({**fresh, "clauses": []}, {1: "a", 2: "b"}, {1: [], 2: [{"n": "2", "admits": "z"}]}, [1], False)
    assert _lines(answered)[0].startswith("the review found no check that decides")


def test_the_count_told_is_of_what_is_listed():
    one = _review("further_case")
    left = [*_review("criterion_clauses_unnamed")["residue"], *one["residue"], *one["undecided_obligations"],
            R._not_rechecked(one["residue"][0], "the checker did not answer")]
    for n in range(1, len(left) + 1):
        out = at_contact({"residue": left[:n]})
        note, more = out["at_contact_note"], re.search(r"; and (\d+) more \(`at_contact`\)\.$", out["at_contact_note"])
        shown = len(re.findall(r"\(\d\) the (?:plan's criterion|review found|checker gave)", note))
        assert len(out["at_contact"]) == n == int(note.split()[0]) == shown + int(more[1] if more else 0), note
    assert at_contact({"residue": []}) == {} == at_contact(None)


@pytest.mark.parametrize("plan, open_", [("criterion_clauses_unnamed", 1), ("further_case", 1), ("criterion_clause", 0)])
def test_a_plans_answer_claims_nothing_of_every_check(plan, open_):
    out = TL._plan_written(_text(plan))
    assert f"the review left {open_} thing(s) the goal asks undecided;" in out["say"] and out["at_contact_note"] in out["say"]
    assert not re.search(r"no check decides|of what they asked", out["say"], re.I), out["say"]


def test_a_plans_answer_counts_apart_what_the_checker_did_not_answer():
    doc = A.parse(_text("further_case"))
    unread = R._not_rechecked(doc["review"]["undecided_obligations"][0], "the checker did not answer")
    doc["review"]["undecided_obligations"].append({**unread, "obligation": "another"})
    said = TL._plan_written(A.render(doc["goal"], doc["spec"], doc["review"]))["say"]
    assert "the review left 2 thing(s) the goal asks undecided, 1 of them because the checker gave no answer;" in said
