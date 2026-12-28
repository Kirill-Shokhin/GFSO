"""A machine issuer's answer to a dispute on the person's goal is installed whole or refused whole (§11.3, §12.16 (ii)).

user-path-20261228-171541: the issuer reworded «ровно N слов» to «min(N, число различных слов)» and pinned a check of that
reading. The text was put back in silence and the check installed, so the contract demanded five words of a file that
has two and refused them; the executor disputed again, and six answers were refused by reasons that named neither the
text nor whose it is.

CONTROLS: put the stored text back in `spec_with` — the rewording is dropped unsaid; compare the texts by `word_normal` —
«N < 5» reads as «N > 5»; drop `adding_to_the_disputed` — the run's first answer lands; drop `_with_the_way_up` from
`_turned_back` — a refusal names no move left."""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso import issuer as I
from gfso.config import SYSTEM
from gfso.core.protocol.invariants import as_demanded
from gfso.core.types import State
from tests.disputes import (ADDED, ASKED, FIXED, HIS, LOWER, MIN, OLD, OTHER, ROOT, TEXT, W, accepting, answer, challenge,
                            check, contract, disputed, gate_on, refused_whole, settled, words)


@pytest.mark.parametrize("asked", [None, ASKED])
def test_another_text_beside_a_corrected_check_is_refused_whole(asked, monkeypatch):
    """Cells 8 and 17: the check may be wrong, so the answer is asked again without the text — his, or the system's own."""
    gate_on(monkeypatch)
    e = disputed(asked=asked)
    was = contract(e)
    refused_whole(e, answer(e, words(W, MIN, FIXED)), was, I.HIS_TEXT)
    assert answer(e, words(W, "", FIXED))["status"] == "accepted"
    assert contract(e)[0] == (W, TEXT, [FIXED["command"]]) and e.graph.get_state(ROOT) == State.OFFERED
    e.stop()


def test_a_text_the_dispute_does_not_question_is_refused_whole():
    """Cell 28."""
    e = disputed()
    was = contract(e)
    refused_whole(e, answer(e, words(OTHER, "Как угодно.", LOWER)), was, I.HIS_TEXT)
    e.stop()


@pytest.mark.parametrize("added", [words(W, "", OLD, ADDED), words("N больше словаря", MIN, ADDED)],
                         ids=["a check beside the text", "the reading as a new criterion"])
@pytest.mark.parametrize("asked", [None, ASKED])
def test_an_addition_to_a_disputed_contract_is_no_answer(added, asked, monkeypatch):
    """Cells 11, 14 and 20 — the run's first answer as the contract took it."""
    gate_on(monkeypatch)
    e = disputed(asked=asked)
    was = contract(e)
    refused_whole(e, answer(e, added), was, I.ONLY_ADDS)
    e.stop()


def test_an_acceptance_that_changes_nothing_is_told_whose_move_is_left(monkeypatch):
    """Cell 29: told only to replace a check, where none is wrong, an issuer sent the same answer four times — and his whole
    sentence, never the words it quotes alone, is what may stand in place of the system's."""
    gate_on(monkeypatch)
    e = disputed()
    was = contract(e)
    out = answer(e, words(W, "", OLD))
    refused_whole(e, out, was, I.NOTHING)
    assert f"«{W}» — «{HIS}»" in out["why"], out["why"]
    e.stop()


def test_an_underived_check_is_refused_with_the_way_up():
    e = disputed()
    was = contract(e)
    refused_whole(e, answer(e, words(W, "", FIXED), shown=False), was, "derivation")
    e.stop()


def test_a_refusal_of_the_engines_own_door_reaches_the_issuer_with_the_way_up():
    """Audits 9 and 14 of the run: once the work stands the engine holds the pin, in words that name no exit."""
    e = disputed()
    assert T.signal(e, "root", "REJECT_CHALLENGE", SYSTEM, justification="it holds")["accepted"]
    assert T.signal(e, "root", "DELIVER", "exec-1", result="r")["accepted"]
    assert T.signal(e, "root", "FAIL", SYSTEM, failed_criteria=[W])["accepted"]
    challenge(e)
    out = answer(e, words(W, "", FIXED), shown=False)
    assert out["status"] == "refused" and "derivation" in out["why"], out
    packet = I.issuer_context(e, ROOT, "dispute", I.refused_on_this_version(e, ROOT, SYSTEM))
    assert "derivation" in packet and f"Where only another text can be met, {I.TO_HIM}." in packet
    assert "Admissible moves: `accept`, `reject`, `block`" in packet
    e.stop()


@pytest.mark.parametrize("copied", ["", "  Печатаются   ровно N слов. ", "Печатаются ровно N слов", "Печатаются ровно N слов;"])
def test_a_text_copied_with_a_slip_is_the_standing_one(copied):
    e = disputed()
    assert answer(e, words(W, copied, FIXED))["status"] == "accepted"
    assert contract(e)[0] == (W, TEXT, [FIXED["command"]])
    e.stop()


def test_a_changed_operator_is_a_changed_text():
    e = disputed(text="Для N > 5 печатается 5.")
    was = contract(e)
    assert answer(e, words(W, "Для N < 5 печатается 5.", OLD))["status"] == "users"
    assert contract(e) == was
    e.stop()


@pytest.mark.parametrize("one,other,same", [
    ("Печатает «слово число».", 'Печатает "слово  число"', True), ("Всё — так", "Все - так", True),
    ("N > 5", "N < 5", False), ("N >= 5", "N > 5", False), ("a + b", "a * b", False), ("1.5 с", "15 с", False),
    ("x != 1", "x = 1", False), ("не печатает", "печатает", False), ("100%", "100", False),
    ("флаг -n", "флаг -N", False), ("Печатает OK", "печатает ok", False), ("Печатает Готово!", "Печатает Готово", False),
    ("Печатает a, b", "Печатает a b", False), ("Разделитель '", 'Разделитель "', False), ("Разделитель .", "Разделитель", False),
    ("Печатает a...", "Печатает a", False)])
def test_what_a_text_demands_keeps_its_words_digits_and_operators(one, other, same):
    assert (as_demanded(one) == as_demanded(other)) is same


@pytest.mark.parametrize("text", ["Флаг -N задаёт число слов.", "Флаг -n, задаёт число слов."], ids=["case", "a comma"])
def test_a_text_changed_by_one_mark_beside_a_corrected_check_is_not_dropped(text):
    """The check landed and the text it was written for stayed «-n», unsaid: the answer taken in part."""
    e = disputed(text="Флаг -n задаёт число слов.")
    was = contract(e)
    refused_whole(e, answer(e, words(W, text, FIXED)), was, I.HIS_TEXT)
    e.stop()


def test_a_refused_repin_beside_another_text_is_told_whose_the_text_is():
    """Both bars in one refusal: told of the checks alone, the issuer carried the text on, turn after turn."""
    e = disputed()
    was = contract(e)
    out = answer(e, words(W, MIN, OLD), words(OTHER, "", check(8)))
    refused_whole(e, out, was, I.HIS_TEXT)
    assert "which the dispute does not question" in out["why"], out
    e.stop()


#: the person's check in words, and what the issuer would read instead
IN_WORDS = {"behaviour": "ровно N слов", "procedure": "Сочти слова вывода: их ровно N"}


@pytest.mark.parametrize("stood,first,then", [
    ((IN_WORDS, OLD), accepting(words(W, "", {**IN_WORDS, "procedure": "Сочти слова: их min(N, словарь)"}, OLD)),
     accepting(words(W, "", IN_WORDS, FIXED), derived={(W, OLD["command"]): "11", (W, FIXED["command"]): "2"})),
    ((OLD,), accepting(words(W, "", FIXED)),
     accepting(words(W, "", FIXED), derived={(W, OLD["command"]): "11", (W, FIXED["command"]): "2"})),
    ((OLD,), accepting(words(W, "", FIXED), words(OTHER, "", check(8)), derived={(W, OLD["command"]): "11", (W, FIXED["command"]): "2"}),
     accepting(words(W, "", FIXED), derived={(W, OLD["command"]): "11", (W, FIXED["command"]): "2"})),
], ids=["a check in words kept", "the derivation given", "the check nobody questioned carried"])
def test_what_a_refusal_of_a_check_asks_is_the_machines_to_do(stood, first, then):
    """Each lifted by the move it names (§12.16 (ii)): the second answer lands, and nobody else is asked."""
    e = disputed(checks=stood)
    assert len(settled(e, first, then)) == 2
    assert e.graph.get_state(ROOT) == State.OFFERED and FIXED["command"] in contract(e)[0][2], contract(e)
    e.stop()


def test_a_corrected_check_alone_is_the_machines():
    """Cells 7 and 11 (the re-pin), the control: what the system may settle it settles, however often it is disputed."""
    e = disputed()
    for corrected in (FIXED, ADDED):
        assert answer(e, words(W, "", corrected))["status"] == "accepted"
        assert contract(e)[0] == (W, TEXT, [corrected["command"]])
        challenge(e)
    e.stop()
