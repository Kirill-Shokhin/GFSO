"""Where a repair or a fold removes a criterion of a part and takes the sentence stating it out of that part's description,
the person's words twice read as not stating it, the sentence is gone from the written plan and no criterion that comes back
brings it: words no criterion carries secure nothing (§2.4), and left there they were the finding that held the go of a
two-part plan, five times of nine (2026-12-29). A sentence the repair leaves stands, with its finding: no text is searched
for it. Numbers are those of `docs/notes/GO_HOLDS_DESIGN.md` §8.

CONTROL (each run, each red): no `described` at the fold → the fold's; after the build → the later repair's; over what the rounds
take back → the refused one's; the second reading dropped → every count of two; the empty text not named → 29."""
import pytest

import gfso.decompose as D
from gfso.decompose.cuts import CUT, KEPT
from tests.test_his_demand_is_not_cut_from_a_part import (COUNTS, LIB, LIBRARY, MIXED, NOT, STATED, asked, cut, drafted, filed,  # noqa: F401
                                                          folded, kept, patched, plans, said, core)
from tests.test_the_go_only_adds_to_the_plan import _probe

UNASKED, GONE = {LIBRARY: NOT, COUNTS: NOT}, [("core", LIBRARY[:-1])]


def _left(p, text=COUNTS, criteria=("c1",)):
    """The part says `text` and holds `criteria`; its sentence is listed as cut, and nothing read from it is open."""
    assert (said(p), [c["name"] for c in core(p)["criteria"]], cut(p)) == (text, list(criteria), GONE)
    assert KEPT not in p["review"] and not p["review"]["undecided_obligations"], p["review"]


def test_24_a_repairs_removed_criterion_leaves_with_its_sentence(plans):
    plan = drafted(LIB)
    p, llm, _ = plans.author(plan, UNASKED, patched(plan, COUNTS, ("library",)))
    assert "criterion library" in llm.told[0][0], "the case itself: sent for removal as not asked"
    _left(p)
    assert asked(llm) == [[LIBRARY[:-1]]] * 2


def test_24_a_folds_too(plans):
    plan = drafted(LIB)
    p, llm, _ = plans.refine(filed(plan), UNASKED, folded(plan, COUNTS, ("library",)))
    _left(p)
    assert len(llm.read) == 2


def test_a_repair_after_the_build_is_held_to_it_too(plans, monkeypatch):
    plan, found = drafted({**LIB, "asked": "counts lines"}), iter([["a hole"]])
    monkeypatch.setattr(D, "_problems", lambda *a: next(found, []))
    p, llm, _ = plans.author(plan, UNASKED, patched(plan, COUNTS, ("library",)))
    assert llm.told == [["a hole"]] and len(llm.read) == 2
    _left(p)


@pytest.mark.parametrize("read, stands", [(STATED, True), (NOT, False)], ids=["stated", "not stated"])
def test_17_a_criterion_that_comes_back_brings_no_sentence(plans, read, stands):
    """The last repair removes it beside what was refused, and the end of the rounds gives it back."""
    refused = {**LIB, "name": "bad", "description": "never swaps", "asked": "counts lines", "check": [_probe("cat {inputs}/none.txt")]}
    plan = drafted(LIB, refused)
    p, llm, text = plans.author(plan, {LIBRARY: read}, {}, patched(plan, COUNTS, ("library",)))
    assert any("library comes back" in x for x in p["review"]["taken_back"]), "the case itself"
    if stands:
        assert said(p) == f"{COUNTS} {LIBRARY}" and kept(p, text) == [LIBRARY[:-1]] and not cut(p)
    else:
        _left(p, criteria=("c1", "library"))
    assert set(p["review"].get(CUT, [{}])[0]) <= {"part", "sentence", "forbade"}, "the list says only what left the description"


USAGE = {**LIB, "name": "cli-errors-and-usage", "description": "Errors exit 1 with a stderr message and no traceback. No argument "
         "or more than one argument exits 2 with usage mentioning quoting on stderr. Importing calc.__main__ is silent."}


@pytest.mark.parametrize("criterion, sentence", [(USAGE, MIXED), (LIB, LIBRARY)], ids=["23 half his", "25 its own words"])
@pytest.mark.parametrize("again", [False, True], ids=["removed by name", "given again with it"])
@pytest.mark.parametrize("by_fold", [False, True], ids=["a repair", "a fold"])
def test_a_sentence_the_repair_leaves_stands_with_its_finding_unread(plans, criterion, sentence, again, by_fold):
    plan, admits = drafted(criterion, says=(COUNTS, sentence)), {sentence: "work of another kind"}
    answer = (folded if by_fold else patched)(plan, f"{COUNTS} {sentence}" if again else None, (criterion["name"],))
    if not again:
        answer.pop("update_subtasks", None), answer.pop("subtasks", None)
    p, llm, _ = (plans.refine(filed(plan), {sentence: NOT}, answer, finds=admits) if by_fold else
                 plans.author(plan, {sentence: NOT}, answer, finds=admits))
    assert [c["name"] for c in core(p)["criteria"]] == ["c1"] and said(p) == f"{COUNTS} {sentence}"
    assert llm.read == [] and not cut(p)
    assert [(g["part"], g["stated_by"]) for g in p["review"]["undecided_obligations"]] == [("root.core", sentence[:-1])]


def test_a_criterion_the_rounds_take_back_leaves_its_sentence_standing(plans):
    p, llm, _ = plans.author(drafted({**LIB, "check": [_probe("cat {inputs}/none.txt")]}), UNASKED)
    assert any("library leaves" in x for x in p["review"]["taken_back"]) and said(p) == f"{COUNTS} {LIBRARY}" and llm.read == []


def test_one_of_the_demands_strung_in_a_sentence_leaves_alone(plans):
    plan = drafted(LIB, says=("Counts bytes; uses the standard library only; exits 1 on a missing file.",))
    p, llm, _ = plans.author(plan, {"uses the standard library only": NOT},
                             patched(plan, "Counts bytes; exits 1 on a missing file.", ("library",)))
    assert said(p) == "Counts bytes; exits 1 on a missing file." and asked(llm) == [["uses the standard library only"]] * 2


def test_29_a_part_that_said_only_that_is_described_by_its_name(plans):
    plan = drafted(LIB, says=(LIBRARY,))
    p, _, _ = plans.author(plan, UNASKED, patched(plan, "", ("library",)))
    _left(p, "counting")
