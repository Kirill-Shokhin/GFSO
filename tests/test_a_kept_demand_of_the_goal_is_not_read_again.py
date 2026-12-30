"""A demand of the goal kept as stated, or because the readings differed, is on record by the person's words and the line, and is
not read again while those words are the same: read afresh at each try, one «not stated» in several let it go, and a finding
that stays open has the planner try again. A note of his is new words; a silence is no answer and records nothing.

Histories: G1, G3, G4, G7, G10, G43, GF1, GF2, GF3, GF5 of the design's list.

CONTROLS (each run, each red): the record not asked before a reading; the record keyed without his words; silence recorded; the
clause rule reading a recorded clause; a «not stated» used again for a later try; another's note taken for new words."""
from __future__ import annotations

import copy
import itertools
import random

import pytest

import gfso.decompose as D
from gfso.critic.runner import criterion_digest
from gfso.decompose import goal_cuts as G
from tests.engines import _engine
from tests.test_a_goals_cut_never_goes_below_his_words import BOTH, DROP, clauses, names, why_kept
from tests.test_an_over_strict_goal_is_repaired_at_the_goal import (  # noqa: F401 — the fixtures
    COLUMNS, COUNTS, GAP, WC, Model, author, crit, cuts_in, fold, goal_of, held, mended, plan_of, refine, scripted, turns)
from tests.test_the_go_only_adds_to_the_plan import GOAL, _probe


def test_the_same_cut_tried_again_in_one_authoring_makes_no_reading(author):
    """G1: the second round removes the criterion again."""
    llm = Model(fixes=[DROP, {**DROP, "subtasks": mended()}], cut=turns(True))
    text = author(llm, plan_of(COLUMNS, COUNTS, broken=True))
    assert names(text) == ["columns", "counts", "errors"] and cuts_in(text) == [] and why_kept(text) == {G.STATED}


def test_the_repair_after_the_fold_tries_it_again(refine):
    """G3: the fold's cut is given back; the fold also left `errors` unmapped, so a repair over the built plan follows."""
    first = {**DROP, "remove_mappings": [{"criterion": "errors", "child_id": "io"}]}
    llm = Model([first], fixes=[DROP, {**DROP, "mappings": BOTH["mappings"]}, {**DROP, "mappings": BOTH["mappings"]}], cut=turns(True))
    text = refine(llm, BOTH, ["columns"])
    assert llm.fixed and "columns" in names(text) and held(text) == {"columns": GAP} and cuts_in(text) == []


@pytest.mark.parametrize("again", [False, True], ids=["dropped by a repair", "asked by the rule again"])
def test_a_clause_the_rule_kept_as_his_is_not_read_again(author, monkeypatch, again):
    """G4: read as his by the clause rule, then taken by a repair, or its criterion written anew with it."""
    his = "its columns line up"
    clauses(monkeypatch, [his])
    was = crit("counts", f"counts match wc; {his}", WC)
    change = {**was, "check": [WC, _probe("./wc2 b", "2")]} if again else COUNTS
    llm = Model(fixes=[{"root_criteria": [change]}, {}], cut=turns(), clause=lambda c: llm.clauses_read.count(his) < 2)
    text = author(llm, plan_of(was))
    assert goal_of(text)["counts"][0] == f"counts match wc; {his}" and llm.clauses_read == [his] and cuts_in(text) == []


@pytest.mark.parametrize("his, now, stands", [
    ("exits 1", "counts match wc; exits 10", False), ("its columns line up", "counts match wc; it is not needed that its columns line up", False),
    ("exits 1", "counts match wc; prints exits 1", False), ("exits 1", "exits 1, counts match wc", True), ("exits 1", "Counts match wc. exits 1.", True)],
    ids=["the start of another", "inside a longer one", "its end", "beside a comma", "a sentence of its own"])
def test_a_recorded_clause_stands_only_where_a_whole_clause_is_it(his, now, stands):
    """Inside another it is taken, and its record keeps it with no reading; whole, it stands and only the words are read."""
    was = {**LEFT, "root_criteria": [crit("counts", f"counts match wc; {his}", WC)]}
    cuts = G.GoalCuts(goal=was)
    cuts.keep(G.clause(his), "counts", G.STATED, GOAL)
    llm = Model(cut=turns(*((False, False) if stands else ())))
    out = D._Agreement(llm, _engine(), "root", GOAL, True, False, goal=cuts).goal_held(was, {**was, "root_criteria": [crit("counts", now, WC)]})
    assert out["root_criteria"][0]["description"] == (now if stands else f"counts match wc; {his}") and llm.cut.left == []


@pytest.mark.parametrize("said, stays", [((False, False), False), ((False, True), True)], ids=["not asked", "the readings differ"])
def test_a_note_of_his_has_it_read_anew(refine, said, stays):
    """G7: the note is about something else, and all his words are read."""
    first = refine(Model([DROP], cut=turns(True)), BOTH)
    llm = Model([DROP], cut=turns(*said))
    text = refine(llm, first, note="count bytes too", his=True)
    assert ("columns" in names(text)) is stays and llm.cut.left == [] and "count bytes too" in llm.cuts_read[0]
    if not stays:
        assert all(G.STATED in g["kept_before"] and "before their later note" in g["kept_before"] for g in cuts_in(text)[0]["gone"])
    # …the note sent again after another is new words too
    text = refine(third := Model([DROP], cut=turns(True)), text, note="count bytes too", his=True)
    assert third.cut.left == ([] if stays else [True])


def test_a_line_written_again_has_its_own_two_readings(refine):
    """G10."""
    text = refine(Model([DROP], cut=turns(False, False)), BOTH)
    text = refine(Model([{**fold(COLUMNS), "add_mappings": [{"criterion": "columns", "child_id": "core"}]}]), text)
    assert "columns" in names(text) and cuts_in(text) == []
    text = refine(llm := Model([DROP], cut=turns(True)), text)
    assert "columns" in names(text) and llm.cut.left == []


def test_after_a_silence_the_next_try_asks_again(refine):
    """G43."""
    first = refine(Model([DROP], cut=turns(None, None, None)), BOTH)
    assert why_kept(first) == {G.NO_ANSWER}
    text = refine(llm := Model([DROP], cut=turns(False, False)), first)
    assert "columns" not in names(text) and llm.cut.left == [] and [e["criterion"] for e in cuts_in(text)] == ["columns"]
    assert all("kept_before" not in g for g in cuts_in(text)[0]["gone"])


def test_an_entry_says_a_reading_had_kept_it_though_a_silence_came_between(refine):
    text = refine(Model([DROP], cut=turns(True)), BOTH)
    text = refine(Model([DROP], cut=turns(None, None, None)), text, note="count bytes too", his=True)
    assert why_kept(text) == {G.NO_ANSWER}
    text = refine(Model([DROP], cut=turns(False, False)), text)
    assert all(G.STATED in g["kept_before"] for g in cuts_in(text)[0]["gone"])


# ── the generated families ────────────────────────────────────────────────────────────────────────────────────────

#: what one try's reader says, reading by reading, and what it comes to
SAYS = {"stated": (True,), "divided": (False, True), "silent": (None, None, None), "no": (False, False)}
LEFT = {"root_criteria": [COLUMNS, COUNTS], "subtasks": [], "mappings": []}
CUT = {**LEFT, "root_criteria": [COUNTS]}
ORDERS = [o for k in (1, 2, 3) for o in itertools.product(SAYS, repeat=k)]


def tried(order, engine, notes=(), again=False):
    """The same line cut once for each of `order`, a note before the tries `notes` names ({try: is it his}); `again`: a repair
    writes the line anew where it left. [(the readings made, does the line stand, the reason it is kept for)] by try."""
    cuts, spec, out, said = G.GoalCuts(goal=LEFT), LEFT, [], []
    for i, says in enumerate(order):
        if i in dict(notes):
            said.append({"note": f"note {i}", "his": dict(notes)[i]})
            cuts.said = G.Said(said)
        if not any(c["name"] == "columns" for c in spec["root_criteria"]):
            if not again:
                break
            spec = LEFT
        llm = Model(cut=lambda user, left=list(SAYS[says]): turns(left.pop(0))(user))
        spec = D._Agreement(llm, engine, "root", GOAL, True, False, goal=cuts).goal_held(spec, CUT)
        out.append((len(llm.cuts_read), any(c["name"] == "columns" for c in spec["root_criteria"]), next((k["why"] for k in cuts.kept), None)))
    return out


def expected(order, fresh=lambda i: False, again=False):
    """What the design says of the same tries: `fresh(i)`, do new words of his stand before try `i`?"""
    record, out = None, []
    for i, says in enumerate(order):
        record = None if fresh(i) else record
        if record:
            out.append((0, True, record))
        elif says == "silent":
            out.append((3, True, G.NO_ANSWER))
        elif says == "no":
            out.append((2, False, None))
            if not again:
                break
        else:
            record = G.STATED if says == "stated" else G.DIFFER
            out.append((1 if says == "stated" else 2, True, record))
    return out


def test_tries_of_one_line_in_every_order():
    """GF1."""
    engine = _engine()
    assert len(ORDERS) == 84
    for order in ORDERS:
        assert tried(order, engine) == expected(order), order


def test_tries_after_it_left_and_was_written_again():
    """GF2."""
    engine = _engine()
    for order in (o for o in ORDERS if o[0] == "no"):
        assert tried(order, engine, again=True) == expected(order, again=True), order


@pytest.mark.parametrize("his", [True, False], ids=["his", "another's"])
@pytest.mark.parametrize("at", [(1,), (2,), (1, 2)])
def test_tries_with_a_note_between(his, at):
    """GF3."""
    engine = _engine()
    for order in ORDERS:
        assert tried(order, engine, [(i, his) for i in at]) == expected(order, lambda i: his and i in at), order


def test_trying_more_often_makes_a_wrong_release_no_likelier():
    """GF5: a reader wrong in a tenth of its readings; his demand leaves in about a hundredth of the runs, however often tried."""
    engine, rates = _engine(), []
    for k in (1, 2, 3, 4):
        r, lost = random.Random(1), 0
        for _ in range(4000):
            cuts, spec = G.GoalCuts(goal=LEFT), LEFT
            agree = D._Agreement(Model(cut=lambda u: turns(r.random() >= .1)(u)), engine, "root", GOAL, True, False, goal=cuts)
            for _ in range(k):
                spec = agree.goal_held(spec, CUT)
            lost += spec["root_criteria"] == CUT["root_criteria"]
        rates.append(lost / 4000)
    assert max(rates) < .02 and rates[-1] - rates[0] < .005, rates
