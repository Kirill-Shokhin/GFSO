"""On the person's goal the machine issuer may take back wording of the system's own for his whole sentence, and for nothing
else: the words a criterion quotes (`asked`) are an anchor, a fragment dropping the negation or the condition it stood
under — 226 of the 228 usable quotes of the stored goals are one. What the change loses is his Level-2 reading's to hear.

CONTROLS: return the quote in `_systems_wording` for the sentences that hold it — each fragment lands; drop any of its
conditions — the case named by it lands; drop `drafts_its_person_answers` from the CHALLENGED step — he is told to keep
waiting for himself."""
from __future__ import annotations

import json

import pytest

from gfso import issuer as I
from gfso.core.graph.review import draft_record_key
from gfso.core.types import State, TaskId
from tests.disputes import (ADDED, ASKED, FIXED, GOAL, HIS, MIN, OLD, ROOT, TEXT, W, answer, as_the_person,
                            asked_of_the_person, contract, disputed, gate_on, his_step, words)

STOPS = "Стоп-слова не считать."


def _put_back(e) -> "str | None":
    task = e.graph.get_task(ROOT)
    return I._systems_wording(e, task, task.spec.criteria[0])


@pytest.mark.parametrize("checks", [(OLD,), (OLD, ADDED), (FIXED,)], ids=["alone", "with a check", "with a corrected one"])
def test_his_sentence_stands_in_place_of_the_systems_wording(checks, monkeypatch):
    """Cell 16."""
    gate_on(monkeypatch)
    e = disputed()
    assert answer(e, words(W, HIS, *checks))["status"] == "accepted"
    assert contract(e)[0] == (W, HIS, [p["command"] for p in checks]) and e.graph.get_state(ROOT) == State.OFFERED
    e.stop()


def test_a_text_nobody_asked_for_is_the_systems_to_word(monkeypatch):
    """Cell 19; never to drop: left out, it is kept."""
    gate_on(monkeypatch)
    e = disputed(asked="")
    assert answer(e, words(W, MIN, OLD))["status"] == "accepted"
    assert [n for n, *_ in contract(e)] == [W, "Вывод строчными буквами"] and contract(e)[0][1] == MIN
    e.stop()


@pytest.mark.parametrize("goal,text,asked,whole", [
    ("Утилита никогда не удаляет исходный файл.", "Файл остаётся на месте.", "удаляет исходный файл",
     "Утилита никогда не удаляет исходный файл."),
    ("Печатает отчёт. Если файла нет, завершается с кодом 1.", "При отсутствии файла код 1.", "завершается с кодом 1",
     "Если файла нет, завершается с кодом 1."),
    ("Печатает файлы без подкаталогов. Всё.", "Без вложенных.", "«без подкаталогов»", "Печатает файлы без подкаталогов."),
], ids=["negation", "condition", "quotes round the quote"])
def test_what_is_put_back_is_the_whole_sentence_never_the_fragment(goal, text, asked, whole, monkeypatch):
    gate_on(monkeypatch)
    e = disputed(goal=goal, text=text, asked=asked)
    was = contract(e)
    assert _put_back(e) == whole
    asked_of_the_person(e, answer(e, words(W, asked, OLD)), was, f"would read «{asked}»")
    e.stop()


def test_a_quote_two_of_his_sentences_hold_puts_both_back(monkeypatch):
    gate_on(monkeypatch)
    second = "Когда файл пуст, печатает N самых частых слов как пустой список."
    e = disputed(goal=f"{HIS} {STOPS} {second}")
    assert _put_back(e) == f"{HIS} {second}"
    e.stop()


@pytest.mark.parametrize("case", [dict(asked=None), dict(text=ASKED), dict(asked="печатает все слова"),
                                  dict(asked=f"{ASKED} … печатаются строчными буквами")],
                         ids=["no quote on record", "his words already", "words he never said", "pieces of two sentences"])
def test_a_text_with_no_sentence_of_his_to_give_way_to_is_his(case, monkeypatch):
    gate_on(monkeypatch)
    e = disputed(**case)
    was = contract(e)
    assert _put_back(e) is None
    asked_of_the_person(e, answer(e, words(W, HIS, OLD)), was, f"would read «{HIS}»")
    e.stop()


def test_a_text_of_the_plan_he_handed_in_is_his(monkeypatch):
    gate_on(monkeypatch)
    e = disputed()
    assert _put_back(e) == HIS
    e.give_users_plan("root")
    assert _put_back(e) is None
    e.stop()


def test_what_his_reading_finds_lost_is_asked_of_him_and_the_dispute_step_yields(monkeypatch):
    """Over the real gate: the answer is held for its review, and what that finds is his — beside a step saying the system
    answers the dispute by itself, he waited on himself."""
    e = disputed()
    was = contract(e)
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    out = answer(e, words(W, HIS, OLD))
    assert out["status"] == "refused" and contract(e) == was and e.graph.get_state(ROOT) == State.CHALLENGED, out
    (at,) = e.drafts.ids(ROOT)
    assert "keep waiting" in str(as_the_person(I._tools.next_steps, e)["steps"])
    assert answer(e, words(W, HIS, OLD))["status"] == "refused" and not e.held_above(ROOT), "held for its review, not barred"
    with e.drafts.at(at):
        e._storage.store_critique(TaskId(draft_record_key(at)), json.dumps({
            "draft_key": e.draft_key(ROOT), "measured": True, "semantic_covered": False, "goal_obligations": [],
            "undecided_obligations": [{"obligation": "the words are ranked", "admits": "any N words"}]}))
        e.asks_the_person(ROOT)
    step = his_step(e)
    assert step["mine"] and step["persons"] and "the words are ranked" in step["directive"], step
    assert not e.asked_of_him(ROOT)
    assert "keep waiting" not in str(as_the_person(I._tools.next_steps, e))
    e.stop()
