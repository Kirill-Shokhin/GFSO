"""A dispute only the person's text can end is put to the person by what the answer asks for, with the text proposed: the
goal's issuer is him (§10.1), the choice of what his goal requires a criterion of it (§2.2), and no count decides it (§12.15 Φ3).

user-path-20261228-171541: nothing was said to him while seven paid turns repeated what the contract refuses.

CONTROLS: drop the replaced-check clause of `_goes_to_him` — a corrected check with a word beside it stops for him at once;
drop its `_told` clauses — the refused answer comes back for ever; drop its `_demands_anew` — a slip over the system's own
check stops for him; read `is_auto_root` in `his_texts` for `users_criteria` — a part of his plan is reworded; drop the
branch of `_reassign` — the escalation is refused without end."""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso import issuer as I
from gfso.config import SYSTEM
from gfso.core.types import State, TaskId
from tests.disputes import (ADDED, ASKED, FIXED, GOAL, HIS, LOWER, MIN, OLD, OTHER, PART, ROOT, TEXT, W, accepting, answer,
                            asked_of_the_person, challenge, check, contract, disputed, gate_on, he_signs, his_step, lapse,
                            part_of_his_plan, refused_whole, settled, words)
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


#: a check of the person's in words, the same check spelled another way, and one that is not kept as it stands
IN_WORDS = {"behaviour": "ровно N слов", "procedure": "Сочти слова вывода: их ровно N"}
EXACT = {**OLD, "exact": True}
RESPELLED = {**OLD, "command": "test -d ./ && echo 1"}
_5 = f"«{W}» would be checked by `{ADDED['command']}`"
_RIGHT = {(W, OLD["command"]): "1", (W, RESPELLED["command"]): "1", (W, ADDED["command"]): "5"}


@pytest.mark.parametrize("delivered", [False, True], ids=["before the work", "after its FAIL"])
@pytest.mark.parametrize("stood,given,said", [
    ((OLD,), accepting(words(W, MIN, RESPELLED, ADDED), words(OTHER, "", {**LOWER, "command": "test -d ./ && echo 7"}), derived=_RIGHT),
     (PROPOSED, _5)),
    ((OLD, check(3)), accepting(words(W, MIN, ADDED), derived=_RIGHT), (PROPOSED, _5)),
    ((IN_WORDS,), accepting(words(W, "", {**IN_WORDS, "procedure": "Сочти слова: их min(N, словарь)"})),
     ("«Сочти слова: их min(N, словарь)»", "in place of «Сочти слова вывода: их ровно N»")),
    ((OLD,), accepting(words(W, "", RESPELLED, ADDED), derived=_RIGHT), (_5,)),
    ((EXACT,), accepting(words(W, "", OLD, ADDED), derived=_RIGHT), (_5,)),
    ((EXACT,), accepting(words(W, "", OLD, ADDED), words(OTHER, "", {**LOWER, "exact": True}), derived=_RIGHT), (_5,)),
    ((OLD,), accepting(words(OTHER, "", LOWER, check(8))), (f"«{OTHER}» would be checked by `{check(8)['command']}`",)),
], ids=["a text, every check spelled anew", "a text, fewer checks", "a check in words", "a right check spelled anew",
        "a right check turned loose", "and one nobody questioned", "one more where nobody questioned"])
def test_no_answer_to_a_dispute_ends_by_a_count(stood, given, said, delivered):
    """The run's own dispute answered for ever in each shape that asks for something of his: told once what bars it, the
    issuer that asks for it again has no more to give, and he is asked with what it proposes. Each came back 24 times, then
    stood on his step with no question."""
    e = disputed(checks=stood, delivered=delivered)
    was = contract(e)
    told = settled(e, given)
    assert len(told) == 2 and I.TO_HIM in told[1], len(told)
    assert contract(e) == was and e.graph.get_state(ROOT) == State.CHALLENGED and e.held_above(ROOT)
    step = his_step(e)
    assert step["mine"] and step["persons"] and "Proposed: " in step["directive"], step
    assert all(s in step["directive"] for s in said), step["directive"]
    e.stop()


@pytest.mark.parametrize("first,then", [
    (accepting(words(W, "", RESPELLED, ADDED), derived=_RIGHT), accepting(words(W, "", check(9), ADDED), derived=_RIGHT)),
    (accepting(words(W, MIN, OLD), words(OTHER, "", check(8))), accepting(words(W, MIN, OLD), words(OTHER, "", check(9), check(8)))),
    (accepting(words(W, MIN, OLD), words(OTHER, "", check(8))), accepting(words(W, MIN, FIXED))),
], ids=["a right check called wrong", "a text beside other checks", "a text beside a corrected check"])
def test_the_same_bar_is_met_again_in_other_words(first, then):
    """What the answer asks for is read, not its wording: each second answer differs from the first."""
    e = disputed()
    was = contract(e)
    assert len(settled(e, first, then)) == 2
    assert contract(e) == was and e.held_above(ROOT) and "Proposed: " in e.asked_of_him(ROOT)
    e.stop()


_REPINNED = words(W, "", FIXED)
_WRONG = {(W, OLD["command"]): "11", (W, FIXED["command"]): "2"}


def _exits_1(answer: dict) -> dict:
    """`answer`, each of its derivations printing what it did and failing."""
    return {**answer, "derivations": [{**d, "derived_by": d["derived_by"] + "; exit 1"} for d in answer["derivations"]]}


@pytest.mark.parametrize("delivered", [False, True], ids=["before the work", "after its FAIL"])
@pytest.mark.parametrize("slip", [
    accepting(_REPINNED), _exits_1(accepting(_REPINNED, derived=_WRONG)),
    accepting(_REPINNED, words(OTHER, "", {**LOWER, "command": "test -d ./ && echo 7"}), derived=_WRONG),
    accepting(_REPINNED, derived={**_WRONG, (W, OLD["command"]): "1"}),
], ids=["no derivation", "a derivation that fails", "a check nobody questioned beside it", "the old check shown right"])
def test_a_slip_over_the_systems_own_check_is_the_machines_however_often_it_is_told(slip, delivered):
    """Nothing in the answer is his — a pin in place of the pin the system wrote —, so the same refusal met again is no word
    of whose it is: asked, he read that only he changes what his goal demands, of a command he never wrote, and where the
    derivation had shown that command right he was not told it."""
    e = disputed(delivered=delivered)
    assert len(settled(e, slip, slip, accepting(_REPINNED, derived=_WRONG))) == 3
    assert e.graph.get_state(ROOT) == State.OFFERED and contract(e)[0] == (W, TEXT, [FIXED["command"]])
    assert not e.held_above(ROOT) and not e.asked_of_him(ROOT)
    e.stop()


def test_a_right_check_called_wrong_is_the_machines_once_it_asks_for_nothing_more():
    """The same bar named over an addition and met by a pin alone: what this answer asks for is read, not what the last did."""
    e = disputed()
    assert len(settled(e, accepting(words(W, "", RESPELLED, ADDED), derived=_RIGHT), accepting(words(W, "", check(9)), derived=_RIGHT),
                       accepting(_REPINNED, derived=_WRONG))) == 3
    assert e.graph.get_state(ROOT) == State.OFFERED and not e.asked_of_him(ROOT)
    e.stop()


_HIS_ALONE = "Only the person changes what their goal demands"


@pytest.mark.parametrize("given,his", [
    ([accepting(_REPINNED), accepting(words(W, "", OLD))], False),
    ([{**accepting(_REPINNED), "decision": "block"}], False),
    ([{**accepting(words(W, "", OLD, ADDED)), "decision": "block"}], True),
    ([{**accepting(words(W, TEXT.rstrip("."), FIXED)), "decision": "block"}], True),
], ids=["nothing changed after a slip", "a check sent up", "one more check sent up", "a text sent up, by its last mark"])
def test_he_is_told_it_is_his_to_change_only_where_it_is(given, his):
    e = disputed()
    assert len(settled(e, *given)) == len(given) and e.held_above(ROOT)
    asked = e.asked_of_him(ROOT)
    assert (_HIS_ALONE in asked) is his and "contract stands as it was" in asked, asked
    assert his or "no move of its own ends it" not in asked, asked
    e.stop()


@pytest.mark.parametrize("text", ["Флаг -N задаёт число слов.", "Флаг -n задаёт число слов", "Флаг –n задаёт число слов."],
                         ids=["case", "the last stop", "a dash"])
def test_a_block_proposes_a_text_by_every_mark_it_changes(text):
    """What an acceptance takes for a copyist's slip is, sent up as a proposal, what is proposed."""
    e = disputed(text="Флаг -n задаёт число слов.")
    was = contract(e)
    asked_of_the_person(e, answer(e, words(W, text, OLD), decision="block"), was, f"would read «{text}»")
    e.stop()


def _continued(*criteria: dict) -> dict:
    """The next contract of a node whose time ran out."""
    return {"move": "reassign", "justification": "time ran out", "extend_hours": 5, "criteria": list(criteria)}


def _lapsed_goal():
    e = disputed()
    assert answer(e, decision="reject")["status"] == "rejected"
    lapse(e)
    return e, ROOT, SYSTEM, (words(W, "Утилита печатает ровно N слов.", OLD), words(W, "", OLD))


def _lapsed_part():
    e, _ = part_of_his_plan()
    lapse(e, PART)
    return e, PART, "exec-1", (criterion("k", "The K does hold"), {**criterion("k", "K holds"), "description": ""})


@pytest.mark.parametrize("lapsed", [_lapsed_goal, _lapsed_part], ids=["the goal", "a part of his plan"])
def test_a_paraphrase_over_a_clock_that_ran_out_is_the_machines_to_take_back(lapsed):
    """No dispute stands behind it, so the text is no part of the question: refused by a bar the next answer lifts, and the
    work goes on under the text as it stood — put to him, a clock and a paraphrase stopped the goal for a new plan."""
    e, node, by, (paraphrase, kept) = lapsed()
    was = contract(e, node)
    told = settled(e, _continued(paraphrase), _continued(kept), node=node, question="escalation", by=by)
    assert len(told) == 2 and I.HIS_TEXT in told[1] and "An empty `description` keeps the text" in told[1]
    assert contract(e, node) == was and e.graph.get_state(node) == State.OFFERED
    assert not e.held_above(ROOT) and e.graph.get_state(ROOT) in (State.OFFERED, State.EXECUTING)
    e.stop()


def test_a_paraphrase_asked_for_again_is_his_to_answer_with_no_new_plan():
    """His RESOLVE_BLOCK continues the part as it stands: no cut is wrong, so none is asked of him, and what he answered is
    not asked of him again before the machine is told."""
    e, node, by, (paraphrase, kept) = _lapsed_part()
    was = contract(e, node)
    assert len(settled(e, _continued(paraphrase), node=node, question="escalation", by=by)) == 2
    assert e.graph.get_state(ROOT) == State.BLOCKED and (ROOT, "external") not in I.open_questions(e)
    step = his_step(e)
    assert step["mine"] and step["persons"] and "would read «The K does hold»" in step["directive"], step
    assert I.REPLAN not in step["directive"] and "RESOLVE_BLOCK" in step["directive"]
    he_signs(e, "RESOLVE_BLOCK", action="continue it as it stands, more time")
    assert e.graph.get_state(ROOT) == State.EXECUTING
    assert len(settled(e, _continued(paraphrase), _continued(kept), node=node, question="escalation", by=by)) == 2
    assert contract(e, node) == was and e.graph.get_state(node) == State.OFFERED
    e.stop()


def test_a_text_the_lapsed_dispute_does_not_question_is_refused_first():
    e = disputed()
    lapse(e)
    was = contract(e)
    told = settled(e, _continued(words(OTHER, "Как угодно.", LOWER)), _continued(), question="escalation")
    assert len(told) == 2 and contract(e) == was and e.graph.get_state(ROOT) == State.OFFERED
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
    (e, who), part = part_of_his_plan(), PART
    assert T.signal(e, part, "CHALLENGE", who, reason="k cannot be met")["accepted"]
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
