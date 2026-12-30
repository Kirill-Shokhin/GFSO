"""A check a repair adds to a part for a sentence of that part's description kept against a repair, its `asked` that sentence
word for word, is not sent for removal as one the request does not ask, while that sentence is recorded as kept — its finding
open or ended: what a repair may neither cut nor pin leaves it no lift (§12.16 (ii)). One for a sentence read as not stated, one that
quotes no kept sentence, one of another part, one at the goal and a criterion's own doubtful clause are sent as before. Numbers are those of
`docs/notes/GO_HOLDS_DESIGN.md` §8.

CONTROL (each run, each red): `_beyond` by the quote alone (no `pins_one`) → every kept one; the exemption by the open list alone → 44; `pins_one` for any node → the goal's of 46; by shared words → 30; the record left by a cut → the later clear one's."""
import pytest

import gfso.decompose as D
from gfso.critic.runner import criterion_digest
from gfso.decompose.cuts import KEPT
from tests.support import make_engine
from tests.test_his_demand_is_not_cut_from_a_part import (BOTH, COUNTS, HIS, LIB, LIBRARY, NOT, OWN, SILENT, STATED, Model, core, cut,  # noqa: F401
                                                          drafted, filed, folded, kept, patched, plans, said, split_in_two)
from tests.test_the_go_only_adds_to_the_plan import GOAL

PINS = {**LIB, "asked": LIBRARY}
REFUSES = {"./lib_test": "standard library"}


def _sent(llm):
    return [x.split(":")[0] for told in llm.told if isinstance(told, list) for x in told if "states nothing the request asks" in x]


@pytest.mark.parametrize("read, sent", [(BOTH, False), (SILENT, False), (STATED, False), ((NOT, STATED), False), (NOT, True)],
                         ids=["read both ways", "6 no answer", "stated", "a no then a yes", "not stated"])
@pytest.mark.parametrize("rounds", [1, 2], ids=["within the authoring", "over the file"])
def test_a_check_that_quotes_the_sentence(plans, read, sent, rounds):
    other = {**LIB, "name": "labels", "description": "escapes every label"}
    plan = drafted(other)
    drop = patched(plan, COUNTS)
    pin = patched(plan, more=[PINS], gone=("labels",))
    pin["subtasks"][0].pop("description")
    if rounds == 1:
        pin["subtasks"][0]["description"] = COUNTS if read == NOT else f"{COUNTS} {LIBRARY}"
        p, llm, _ = plans.author(plan, {LIBRARY: read}, drop, pin)
        assert [c["name"] for c in core(p)["criteria"]] == ["c1", "library"]
        agree = D._Agreement(llm, make_engine(), "root", GOAL, True, False, cuts=D.Cuts(p["review"]))
        assert bool(D._beyond(p["spec"], agree)) is sent
        return
    p, _, text = plans.author(plan, {LIBRARY: read}, patched(plan, COUNTS, ("labels",)))
    assert bool(p["review"].get(KEPT)) is not sent
    p, llm, _ = plans.refine(text, {}, folded(p["spec"], more=[PINS]))
    assert _sent(llm) == ["core / criterion library"] * sent * D.REPAIR_ROUNDS and "library" in [c["name"] for c in core(p)["criteria"]]


def _kept(plans):
    plan = drafted()
    return plans.refine(filed(plan), {LIBRARY: STATED}, folded(plan, COUNTS), finds={})


def test_44_its_check_ends_the_finding_and_is_not_sent_away_when_reworded(plans):
    p, _, text = _kept(plans)
    p, llm, text = plans.refine(text, {}, folded(p["spec"], more=[PINS]), "", finds={}, refuses=REFUSES)
    assert not kept(p, text) and KEPT not in p["review"] and not _sent(llm)
    for note in ("", "print a trailing newline"):
        reworded = {**PINS, "description": f"imports only the standard library {note}"}
        p, llm, text = plans.refine(text, {}, folded(p["spec"], more=[reworded]), note, finds={}, refuses=REFUSES)
        assert not _sent(llm) and reworded["description"] in [c["description"] for c in core(p)["criteria"]]


@pytest.mark.parametrize("asked", ["", "uses the standard library only", "Uses the standard library only, and never swaps", COUNTS],
                         ids=["nothing", "another case", "more than it", "another sentence of the part"])
def test_30_a_check_that_quotes_no_kept_sentence_is_sent_for_removal(plans, asked):
    p, _, text = _kept(plans)
    _, llm, _ = plans.refine(text, {}, folded(p["spec"], more=[{**LIB, "asked": asked}]), "", finds={})
    assert _sent(llm)[:1] == ["core / criterion library"]


CSV = "Reads CSV (utf-8-sig, csv, newline='')."


@pytest.mark.parametrize("asked, sent", [(CSV, True), ("It counts lines", False)], ids=["the kept sentence", "his own words"])
def test_46_nothing_of_a_mixed_sentence_is_pinned_at_the_goal_but_what_quotes_his_words(plans, asked, sent):
    plan = drafted(says=(COUNTS, CSV))
    p, _, text = plans.refine(filed(plan), {CSV: STATED}, folded(plan, COUNTS), finds={})
    pin = {**LIB, "name": "csv", "description": "reads CSV", "asked": CSV}
    fold = {**folded(p["spec"], more=[pin]), "add_root_criteria": [{**pin, "name": "csv_whole", "asked": asked}],
            "add_mappings": [{"criterion": "csv_whole", "child_id": "core"}]}
    p, llm, text = plans.refine(text, {}, fold, "", finds={}, refuses={"./lib_test": "Reads CSV"})
    assert set(_sent(llm)) == ({"root / criterion csv_whole"} if sent else set()) and not kept(p, text)


def test_a_sentence_kept_in_one_part_exempts_no_check_of_another(plans):
    p, _, text = _kept(plans)
    _, llm, _ = plans.refine(text, {}, folded(p["spec"], pid="io", more=[PINS]), "", finds={})
    assert _sent(llm)[:1] == ["io / criterion library"]


@pytest.mark.parametrize("carried", [True, False], ids=["to the part that states it", "to no part"])
def test_a_sentence_kept_in_a_part_since_split_may_still_be_pinned(plans, carried):
    p, _, text = _kept(plans)
    fold = split_in_two(p["spec"], *[LIBRARY] * carried)
    fold["add_subtasks"][1]["criteria"].append(PINS)
    fold |= {"add_root_criteria": [{**PINS, "name": "whole"}], "add_mappings": [*fold["add_mappings"], {"criterion": "whole", "child_id": "bytes"}]}
    p, llm, text = plans.refine(text, OWN, fold, "", finds={})
    assert set(_sent(llm)) == {"root / criterion whole"} and len(p["review"][KEPT]) == 1 and [g["kept"] for g in p["review"]["undecided_obligations"]] == [True]
    p, _, _ = plans.refine(text, {}, {"name": "wc three"}, "", finds={}, refuses=REFUSES)
    assert KEPT not in p["review"], "and its check ends the finding"


def test_a_later_clear_reading_ends_the_exemption(plans):
    """His next words may settle it: twice read as not stated, the sentence is no longer one a repair may pin unasked."""
    p, _, text = _kept(plans)
    p, _, text = plans.refine(text, {LIBRARY: NOT}, folded(p["spec"], COUNTS), "any library will do", finds={}, touched=[True])
    assert cut(p) == [("core", LIBRARY[:-1])] and said(p) == COUNTS
    _, llm, _ = plans.refine(text, {}, folded(p["spec"], more=[PINS]), "", finds={})
    assert _sent(llm)[:1] == ["core / criterion library"]


@pytest.mark.parametrize("read", [BOTH, SILENT, NOT], ids=["read both ways", "no answer", "not stated"])
def test_a_criterions_own_clause_is_no_kept_sentence(monkeypatch, read):
    """What is recorded is a sentence of a part's description: a criterion's doubtful clause exempts none, as before."""
    plan = drafted(LIB)
    monkeypatch.setattr(D, "unpinned_clauses", lambda e, t, llm, crits, *a: {
        criterion_digest(c): [{"clause": c.description, "admits": "x", "pinned": c.name != "library"}] for _, c in crits})
    agree = D._Agreement(Model({LIB["description"]: read}), make_engine(), "root", GOAL, True, False)
    assert [x.split(":")[0] for x in D._beyond(agree.check(plan), agree)] == ["core / criterion library"]
