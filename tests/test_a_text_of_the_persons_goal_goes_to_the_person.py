"""A dispute only the person's text can end is put to the person by what the answer asks for, with the text proposed: the
goal's issuer is him (§10.1), the choice of what his goal requires a criterion of it (§2.2), and no count decides it (§12.15 Φ3).

user-path-20261228-171541: nothing was said to him while seven paid turns repeated what the contract refuses.

CONTROLS: drop the replaced-check clause of `_goes_to_him` — a corrected check with a word beside it stops for him at
once; drop its `_told` clauses — the refused answer comes back for ever; read `is_auto_root` in `his_texts` for
`users_criteria` — a part of his plan is reworded; drop the branch of `_reassign` — the escalation is refused without end."""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso import issuer as I
from gfso.config import SYSTEM
from gfso.core.types import State, TaskId
from tests.disputes import (ADDED, ASKED, FIXED, GOAL, HIS, LOWER, MIN, OLD, OTHER, ROOT, TEXT, W, answer,
                            asked_of_the_person, challenge, contract, disputed, gate_on, he_signs, lapse,
                            refused_whole, words)
from tests.engines import _admit, _engine, _kid
from tests.support import criterion

PROPOSED = f"«{W}», now «{TEXT}», would read «{MIN}»"


@pytest.mark.parametrize("consent", [True, False], ids=["at work", "before consent"])
@pytest.mark.parametrize("asked", [None, ASKED], ids=["his text", "the system's over his quote"])
@pytest.mark.parametrize("checks", [(OLD,), (OLD, ADDED), ()], ids=["the text alone", "with a check", "no check named"])
def test_another_text_of_the_disputed_criterion_is_his_at_once(checks, asked, consent, monkeypatch):
    """Cells 12, 15, 21 and 24: no check is said wrong, so only the text ends it."""
    gate_on(monkeypatch)
    e = disputed(asked=asked, consent=consent)
    was = contract(e)
    asked_of_the_person(e, answer(e, words(W, MIN, *checks)), was, PROPOSED)
    e.stop()


@pytest.mark.parametrize("asked", [None, ASKED])
def test_a_text_asked_for_again_after_the_bar_was_named_is_his(asked, monkeypatch):
    """Cells 9 and 17."""
    gate_on(monkeypatch)
    e = disputed(asked=asked)
    was = contract(e)
    refused_whole(e, answer(e, words(W, MIN, FIXED)), was, I.HIS_TEXT)
    asked_of_the_person(e, answer(e, words(W, MIN, FIXED)), was, PROPOSED, f"`{FIXED['command']}`")
    e.stop()


def test_a_text_the_dispute_does_not_question_is_his_once_the_bar_was_named():
    """Cell 28."""
    e = disputed()
    was = contract(e)
    refused_whole(e, answer(e, words(OTHER, "Как угодно.", LOWER)), was, I.HIS_TEXT)
    asked_of_the_person(e, answer(e, words(OTHER, "Как угодно.", LOWER)), was, "would read «Как угодно.»")
    e.stop()


def test_a_bar_named_on_an_answered_dispute_is_not_named_on_the_next():
    """Read off the standing dispute alone: over a new one the machine is told first, as over any."""
    e = disputed()
    was = contract(e)
    refused_whole(e, answer(e, words(W, MIN, FIXED)), was, I.HIS_TEXT)
    assert answer(e, decision="reject")["status"] == "rejected"
    challenge(e)
    refused_whole(e, answer(e, words(W, MIN, FIXED)), was, I.HIS_TEXT)
    e.stop()


@pytest.mark.parametrize("added,said", [(words(W, "", OLD, ADDED), f"«{W}» would be checked by `{ADDED['command']}`"),
                                        (words("N больше словаря", MIN, ADDED), f"a new criterion «N больше словаря»: «{MIN}»")])
def test_an_addition_sent_again_is_his(added, said):
    """Cells 11, 14 and 20."""
    e = disputed()
    was = contract(e)
    refused_whole(e, answer(e, added), was, I.ONLY_ADDS)
    asked_of_the_person(e, answer(e, added), was, said)
    e.stop()


@pytest.mark.parametrize("first", [words(W, "", OLD), words(W, MIN, FIXED), words(W, "", OLD, ADDED)],
                         ids=["nothing", "a text", "an addition"])
def test_an_acceptance_that_changes_nothing_after_the_bar_is_his(first):
    """Cell 29: it finds the dispute right and has nothing of its own to change, whatever it was told the bar of."""
    e = disputed()
    was = contract(e)
    assert answer(e, first)["status"] not in ("accepted", "users")
    asked_of_the_person(e, answer(e, words(W, "", OLD)), was, "finds its executor's dispute right")
    e.stop()


@pytest.mark.parametrize("texts", [(), (words(W, MIN, OLD),)])
def test_a_block_takes_the_question_up_with_the_text_it_proposes(texts):
    """Cell 23."""
    e = disputed()
    was = contract(e)
    asked_of_the_person(e, answer(e, *texts, decision="block"), was, "оспорено верно", *([PROPOSED] if texts else []))
    e.stop()


def test_his_words_put_back_are_not_walked_further(monkeypatch):
    """Cell 25: the text is his sentence now, so the next dispute over it is his."""
    gate_on(monkeypatch)
    e = disputed()
    assert answer(e, words(W, HIS, OLD))["status"] == "accepted"
    challenge(e)
    was = contract(e)
    asked_of_the_person(e, answer(e, words(W, MIN, OLD)), was, f"now «{HIS}», would read «{MIN}»")
    e.stop()


def test_what_he_answered_is_his_and_the_machine_is_asked_afresh(monkeypatch):
    """Cell 26: his rejection confirms the text as his packet does — put back to the shorter words by the machine, the
    «ровно» he had just confirmed was gone."""
    gate_on(monkeypatch)
    e = disputed()
    was = contract(e)
    asked_of_the_person(e, answer(e, words(W, MIN, OLD)), was, PROPOSED)
    he_signs(e, "REJECT_CHALLENGE", justification="ровно N строк: так и надо")
    challenge(e)
    assert not e.held_above(ROOT) and (ROOT, "dispute") in I.open_questions(e), "a new dispute is the machine's to answer"
    asked_of_the_person(e, answer(e, words(W, HIS, OLD)), was, f"would read «{HIS}»")
    e.stop()


def test_a_text_he_installed_is_his(monkeypatch):
    """Cell 26, his ACCEPT_CHALLENGE: every text of the packet he signed, the one he left as it was included."""
    gate_on(monkeypatch)
    e = disputed()
    his = [{**words(W, "Печатаются ровно N строк.", OLD), "asked": ASKED},
           {**words(OTHER, "Ни одной заглавной буквы.", LOWER), "asked": "строчными буквами"}]
    he_signs(e, "ACCEPT_CHALLENGE", new_spec={"description": GOAL, "criteria": his}, justification="да")
    challenge(e, f"«{W}» и «{OTHER}» невыполнимы вместе")
    was = contract(e)
    task = e.graph.get_task(ROOT)
    assert [I._systems_wording(e, task, c) for c in task.spec.criteria] == [None, None]
    asked_of_the_person(e, answer(e, words(W, HIS, OLD)), was, f"would read «{HIS}»")
    e.stop()


def test_a_text_of_a_part_of_his_plan_blocks_the_goal_with_the_proposal():
    """Cell 30."""
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]}, assignee="exec-1")
    _admit(e, "root", _kid("root.part", ["g"], criterion("k", "K holds")))
    e.give_users_plan("root")
    assert T.signal(e, "root", "ACCEPT", "exec-1")["accepted"]
    part = TaskId("root.part")
    who = str(e.graph.get_task(part).assignee)
    assert T.signal(e, part, "ACCEPT", who)["accepted"] and T.signal(e, part, "CHALLENGE", who, reason="k cannot be met")["accepted"]
    e.wait_idle()
    was = contract(e, part)
    out = answer(e, {**criterion("k", "K, as it can be met")}, node=part, by="exec-1")
    assert out["status"] == "applied" and contract(e, part) == was, out
    assert (e.graph.get_state(ROOT), e.graph.get_state(part)) == (State.BLOCKED, State.CHALLENGED)
    assert "now «K holds», would read «K, as it can be met»" in e.asked_of_him(ROOT)
    e.stop()


def test_a_re_issue_under_another_text_is_his_at_once():
    """Cell 31: refused, it came back for ever, and the refusal's `block` is no move of an escalation at the goal."""
    e = disputed()
    lapse(e)
    was = contract(e)
    ok, why = I._reassign(e, e.graph.get_task(ROOT), SYSTEM, {"criteria": [words(W, MIN, OLD)]}, "w", None)
    assert not ok and PROPOSED in why and contract(e) == was and e.graph.get_state(ROOT) == State.ESCALATED
    assert e.held_above(ROOT) and PROPOSED in e.asked_of_him(ROOT) and (ROOT, "escalation") not in I.open_questions(e)
    e.stop()


def test_his_words_put_back_with_no_reading_to_hear_the_loss_are_his():
    """Cell 32: the Level-2 gate is off here."""
    e = disputed()
    was = contract(e)
    asked_of_the_person(e, answer(e, words(W, HIS, OLD)), was, f"would read «{HIS}»")
    e.stop()


def test_the_machines_own_parts_are_worded_by_it():
    """Cell 33, the control: a node of the system's own plan."""
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]}, assignee="exec-1")
    _admit(e, "root", _kid("kid", ["g"], criterion("k", "K holds")))
    who = str(e.graph.get_task(TaskId("kid")).assignee)
    assert T.signal(e, "kid", "ACCEPT", who)["accepted"] and T.signal(e, "kid", "CHALLENGE", who, reason="k cannot be met")["accepted"]
    e.wait_idle()
    assert answer(e, criterion("k", "K, as it can be met"), node=TaskId("kid"), by="exec-1")["status"] == "accepted"
    assert contract(e, TaskId("kid"))[0][1] == "K, as it can be met"
    e.stop()
