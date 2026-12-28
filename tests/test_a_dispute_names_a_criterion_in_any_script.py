"""A dispute questions the criteria it names, in whatever script they are named: words read as Latin letters alone, every
Russian criterion was questioned by any dispute — seven of seven in user-path-20261228-171541, all open to a re-pin.

CONTROLS: split the words on `[^a-z0-9]+` — every criterion is questioned and an undisputed one leaves the part; return
`_named` alone from `questioned` — a true dispute naming one inflected questions nothing."""
from __future__ import annotations

import gfso.tools as T
from gfso import issuer as I
from gfso.core.types import State, TaskId
from tests.disputes import FIXED, LOWER, OTHER, ROOT, W, answer, contract, disputed, words
from tests.engines import _admit, _engine, _kid
from tests.support import criterion


def test_only_what_it_names_is_questioned():
    e = disputed()
    assert I.questioned(e, e.graph.get_task(ROOT)) == {W}
    was = contract(e)
    out = answer(e, words(OTHER, "", FIXED))
    assert "which the dispute does not question" in out["why"] and "REJECT" not in out["why"] and I.TO_HIM in out["why"], out
    assert contract(e) == was
    e.stop()


def test_one_named_inflected_is_not_lost():
    """Whole words are compared: where none is recognised, all are questioned, and the true dispute has its answer."""
    e = disputed(reason="В критерии о выводе строчных букв закреплённая проверка неверна")
    assert I.questioned(e, e.graph.get_task(ROOT)) == {W, OTHER}
    assert answer(e, words(OTHER, "", FIXED))["status"] == "accepted"
    assert contract(e)[1][2] == [FIXED["command"]] != [LOWER["command"]]
    e.stop()


def test_a_part_loses_no_criterion_the_dispute_did_not_name():
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]}, assignee="exec-1")
    _admit(e, "root", _kid("kid", ["g"], criterion("Разбор строк", "R"), criterion("Вывод отчёта", "V")))
    kid = TaskId("kid")
    who = str(e.graph.get_task(kid).assignee)
    assert T.signal(e, kid, "ACCEPT", who)["accepted"]
    assert T.signal(e, kid, "CHALLENGE", who, reason="«Разбор строк» невыполним")["accepted"]
    e.wait_idle()
    out = answer(e, criterion("Разбор строк", "R, как можно"), node=kid, by="exec-1")
    assert out["status"] == "would_narrow" and out["dropped"] == ["Вывод отчёта"], out
    assert e.graph.get_state(kid) == State.CHALLENGED
    e.stop()
