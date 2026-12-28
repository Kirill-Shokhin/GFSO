"""A question the machine issuer left to the person is his step wherever he reads it: whose it is, the dispute whole, the text
proposed and his moves (§12.4, §12.13), in CHALLENGED and, its bound passed, in ESCALATED.

user-path-20261228-171541: the frontier told him to keep waiting, then that the dispute was his agent's to close.

CONTROLS: `his_to_make` read off the issuer alone — the step is the system's; `asked_of_him` answering "" — it names no
question; the dispute cut at 400 characters — its end is not shown."""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso import issuer as I
from gfso.config import SYSTEM
from gfso.core.types import State
from tests.disputes import (ADDED, ASKED, CANNOT, FIXED, GOAL, LOWER, MIN, OLD, OTHER, ROOT, TEXT, W, answer, as_the_person,
                            challenge, contract, disputed, he_signs, his_step, lapse, words)
from tests.engines import HOLDER, _Roster

PROPOSED = f"«{W}», now «{TEXT}», would read «{MIN}»"


def test_the_step_is_his_with_the_dispute_the_proposal_and_his_moves():
    whole = CANNOT + ". " + "Подробно. " * 80 + "Конец спора"
    e = disputed(reason=whole)
    before = his_step(e)
    assert not before["mine"] and "keep waiting" in before["directive"]
    answer(e, words(W, MIN, OLD))
    step = his_step(e)
    assert step["mine"] and step["persons"], step
    for said in ("This is the person's to answer", PROPOSED, "Конец спора", "ACCEPT_CHALLENGE", "REJECT_CHALLENGE", "CANCEL"):
        assert said in step["directive"], (said, step["directive"])
    assert "keep waiting" not in step["directive"]
    e.stop()


def test_he_accepts_and_the_text_is_installed():
    e = disputed()
    answer(e, words(W, MIN, OLD))
    he_signs(e, "ACCEPT_CHALLENGE", new_spec={"description": GOAL, "criteria": [
        words(W, MIN, OLD), words(OTHER, "Ни одной заглавной буквы.", LOWER)]}, justification="да")
    assert contract(e)[0][1] == MIN and e.graph.get_state(ROOT) == State.OFFERED
    assert not e.asked_of_him(ROOT)
    e.stop()


def test_silent_he_is_asked_it_still_once_the_bound_passed():
    """Cell 27: the decision is the same question; its closing by silence brings no verdict (§12.5)."""
    e = disputed()
    answer(e, words(W, MIN, OLD))
    lapse(e)
    step = his_step(e)
    assert step["mine"] and step["persons"] and PROPOSED in step["directive"], step
    assert (ROOT, "escalation") not in I.open_questions(e)
    e.stop()


def test_a_re_issue_put_to_him_is_shown_on_the_escalated_step():
    """Cell 31."""
    e = disputed()
    lapse(e)
    I._reassign(e, e.graph.get_task(ROOT), SYSTEM, {"criteria": [words(W, MIN, OLD)]}, "w", None)
    step = his_step(e)
    assert step["mine"] and step["persons"] and PROPOSED in step["directive"], step
    e.stop()


def test_a_verdict_awaited_stays_the_systems():
    """The control: what the machine may still sign is no question of his."""
    e = disputed()
    assert T.signal(e, "root", "REJECT_CHALLENGE", SYSTEM, justification="it holds")["accepted"]
    assert T.signal(e, "root", "DELIVER", "exec-1", result="r")["accepted"]
    e.wait_idle()
    assert as_the_person(e.his_to_make, ROOT) is False and as_the_person(e.persons_verdict, ROOT) == ""
    e.stop()


@pytest.mark.parametrize("issuer", ["user", HOLDER])
def test_a_dispute_the_machine_does_not_issue_is_answered_whole_by_its_issuer(issuer):
    """Cells 1-6, the controls: the person's own root and an agent's — no machine moves there, and each answer lands as it
    was signed: a check, a text with a check, a rejection."""
    e = disputed(issuer=issuer)
    assert str(e.graph.issuer_of(ROOT)) == issuer and I.system_mover(e, _Roster(), ROOT, "dispute") is None
    for text, checks in ((TEXT, (OLD, ADDED)), (MIN, (OLD, ADDED, FIXED))):
        out = T.signal(e, "root", "ACCEPT_CHALLENGE", issuer, justification="y", new_spec={"description": GOAL, "criteria": [
            words(W, text, *checks), words(OTHER, "Ни одной заглавной буквы.", LOWER)]})
        e.wait_idle()
        assert out["accepted"] and contract(e)[0] == (W, text, [p["command"] for p in checks]), out
        assert e.graph.get_state(ROOT) == State.OFFERED
        challenge(e)
    was = contract(e)
    assert T.signal(e, "root", "REJECT_CHALLENGE", issuer, justification="it holds")["accepted"]
    e.wait_idle()
    assert contract(e) == was and e.graph.get_state(ROOT) == State.EXECUTING
    e.stop()


@pytest.mark.parametrize("asked,consent,back", [(None, True, State.EXECUTING), (ASKED, True, State.EXECUTING),
                                                (ASKED, False, State.OFFERED)])
def test_the_machine_may_still_reject_a_dispute(asked, consent, back):
    """Cells 10, 13, 18, 22 and 24's rejection, the controls: the contract stands, the wait it interrupted with it (§12.4)."""
    e = disputed(asked=asked, consent=consent)
    was = contract(e)
    assert answer(e, decision="reject")["status"] == "rejected"
    assert contract(e) == was and e.graph.get_state(ROOT) == back
    e.stop()
