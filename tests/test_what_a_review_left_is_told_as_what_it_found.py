"""What a plan's review left is told to the person as what the review FOUND, each sort by its own sentence. One sentence
stood for all of it — «No check decides N thing(s) of what they asked» —, false of a further case (a check of it runs),
unread of an obligation the checker never answered for, and a claim about whose words a criterion's clause holds.

The plans under `fixtures/plans` are files the system wrote for one request, their reviews as recorded:
`criterion_clauses_unnamed` with no criterion named beside its clauses, `colon_in_a_criterions_name` with none beside one
whose name holds a colon, `further_case` with one open obligation and one further case, `criterion_clause` with its named.

CONTROLS (each run, each red): `_told` without its unanswered sentence, its further case or its clause → that sort's test;
the kind read as any kind → `unprobed_condition`'s; a name split off the text at its first colon → the colon's; `admits` led
by «what it says could pass» → the undecided's; what an earlier reading named dropped from an unanswered one → its test; the
note's rest counted from another number → the count's; its cut taken out or moved → the cut's; the silent uncounted
(`undecided_count`) → the plan's answer's."""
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
        f"a clause of the plan's criterion, «{COUNTS}: Учитываются только записи, не являющиеся каталогами.»; the review found "
        "no check of that criterion that decides it; in the review's words: «Каталог с именем `logs.d` учтён как файл под ключом `d`»",
        f"a clause of the plan's criterion, «{COUNTS}: Содержимое подкаталогов не учитывается.»; the review found "
        "no check of that criterion that decides it; in the review's words: «Файл, лежащий внутри подкаталога, учтён в счётчиках»"]),
    ("criterion_clause", [
        "the plan's criterion «Prints per-extension file counts for the given directory» states «The program prints exactly "
        "one line for each extension.»; the review found no check of that criterion that decides it; in the "
        "review's words: «Output in which one extension has two or more lines while the others have one each»"])])
def test_a_criterions_clause_is_told_as_the_plans_criterions(plan, told):
    assert at_contact(_review(plan))["at_contact"] == told


def test_a_criterions_name_is_never_guessed_from_the_text():
    (g,) = _review("colon_in_a_criterions_name")["residue"]
    name, clause = "Равные счета: по алфавиту расширений", "Алфавитный порядок задаётся лексикографически по строке расширения."
    assert _lines(g)[0].startswith(f"a clause of the plan's criterion, «{name}: {clause}»; the review found no check")
    assert _lines({**g, "criterion": name})[0].startswith(f"the plan's criterion «{name}» states «{clause}»; the review found")


def test_a_further_case_is_told_beside_the_check_that_runs():
    (line,) = at_contact(_review("further_case"))["at_contact"]
    assert line.startswith("the review found a check of «Counts only the files directly in the directory, without "
                           "subdirectories.» and a further case it found no check of; in the review's words: «Subdirectories "
                           "are not counted")
    assert "data.txt" in line and "RE-CHECKED" not in line


def test_an_obligation_left_undecided_is_told_as_not_found_decided():
    (g,) = _review("further_case")["undecided_obligations"]
    for kind in ("", "unprobed_condition"):         # …an open one, whatever kind it is held as, is no further case
        (line,) = _lines({**g, "kind": kind})
        assert line.startswith(f"the review found no check that decides «{ARGUMENT}»; in the review's words: «Runs as")
        assert "sys.argv[-1]" in line


def test_what_the_review_said_is_called_no_result():
    """Its words here say what no check runs, and name nothing that passes: `python` typed as he typed it is right."""
    (g,) = _review("colon_in_a_criterions_name")["undecided_obligations"]
    assert _lines(g) == [
        "the review found no check that decides «The tool is run as `python exts.py КАТАЛОГ`, taking the directory as its "
        "argument.»; in the review's words: «Запуск командой `python exts.py КАТАЛОГ`: все пины запускают `python3 exts.py "
        "$T`, поэтому команда `python` из формулировки не проверяется ни одним пином. Аргумент-каталог пины проверяют»"]


def test_an_obligation_with_no_usable_answer_is_told_so_with_what_was_known():
    (g,) = _review("further_case")["undecided_obligations"]
    (case,) = _review("further_case")["residue"]
    fresh = {"obligation": ARGUMENT, "admits": "it needs another invocation"}
    silent = R._undecided_now(fresh, {1: ARGUMENT}, {1: []}, [1], False)        # …read, its one line twice left unanswered
    for unread, known in ((R._not_rechecked(g, "the checker did not answer"), g["first_reading"].rstrip(".")),
                          (silent, fresh["admits"])):
        assert _lines(unread) == [
            f"the review has no usable answer for «{ARGUMENT}» this round; in the review's words: «{known}»"]
    assert _lines(R._not_rechecked(case, "the checker did not answer"))[0].startswith(
        f"the review has no usable answer for «{case['obligation']}» this round; ")
    assert _lines(R._not_rechecked({"obligation": "o"}, "the checker did not answer")) == [
        "the review has no usable answer for «o» this round"]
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
        shown = len(re.findall(r"\(\d\) the (?:plan's criterion|review)|\(\d\) a clause of", note))
        assert len(out["at_contact"]) == n == int(note.split()[0]) == shown + int(more[1] if more else 0), note
    assert at_contact({"residue": []}) == {} == at_contact(None)


def test_the_note_cuts_a_long_text_and_the_line_holds_it_whole():
    words, admits = "w" * 201, "a" * 201
    for g in ({}, {"criterion": "c", "kind": R.FURTHER}, {"kind": R.FURTHER}, {"rechecked": False, "first_reading": admits}):
        out = at_contact({"residue": [{"obligation": words, "admits": admits, **g}]})
        assert f"«{words}»" in out["at_contact"][0] and f"«{admits}»" in out["at_contact"][0]
        assert f"«{words[:200]}…»" in out["at_contact_note"] and f"«{admits[:200]}…»" in out["at_contact_note"]
    whole = at_contact({"residue": [{"obligation": words[:200], "admits": admits[:200]}]})
    assert "…" not in whole["at_contact_note"]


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
    assert "the review left 2 thing(s) the goal asks undecided, 1 of them with no usable answer this round;" in said
