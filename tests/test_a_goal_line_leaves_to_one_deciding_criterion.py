"""A line of the goal that carries a demand of the person's leaves because the demand stands elsewhere only where both questions name the
same standing criterion, the admission takes a check of it, and the witness finds that check to refuse the result that breaks the line.

CONTROLS (each run, each red): `settled` less the one name or less the witness; `refused` less the criterion's standing or its taken checks."""
import json
import re

import pytest

from experiments.e5_two_questions import questions as Q
from gfso.critic.runner import WITNESS_MARK
from tests.test_a_text_leaves_only_on_both_questions import NOTE, Scripted, criterion, first, line, plan, second, settled, standing

LINE = criterion("sum", "prints the sum of the column", "./sum one.csv", "./sum two.csv")
ELSE = criterion("total", "the total is printed", "./total three.csv")
BREAKS = "prints 0 for every column"


def over(one="total", two="total", goal=(ELSE,), refuses=True, **more):
    """What is settled of LINE's words where each question names a criterion, the witness finding each check to refuse it or none."""
    seen = []

    def reply(system, user):
        assert WITNESS_MARK in user, system
        seen.append(user)
        return json.dumps({"results": [{"n": "1", "fails": re.findall(r"^- (P\d+):", user, re.M) if refuses else [], "clause": "it"}]})
    at, model = standing(plan("Reads a file", goal=list(goal))), Scripted(reply)
    got = settled(line(LINE), first(stands_in=one, **more), second(stands_in=two, result=BREAKS, **more), at, lambda *a: at.refused(model, *a))
    return got, seen


def test_it_leaves_where_both_name_it_and_its_check_refuses_the_broken_line():
    got, (seen,) = over()
    assert (got.leaves, got.result) == (True, BREAKS)
    assert BREAKS in seen and "./total three.csv" in seen and "./sum" not in seen, "its checks alone, on the result that breaks the line"


REFUSED = criterion("total", "the total is printed", "echo ok")     # …a check the admission refuses
KEPT = {
    "two names": (dict(two="other"), Q.APART, 0),
    "the first alone names one": (dict(two=""), Q.APART, 0),
    "the second alone names one": (dict(one=""), Q.APART, 0),
    "the criterion does not stand": (dict(goal=()), Q.NOT_REFUSED, 0),
    "two stand under the name": (dict(goal=(ELSE, ELSE)), Q.NOT_REFUSED, 0),
    "the admission takes no check of it": (dict(goal=(REFUSED,)), Q.NOT_REFUSED, 0),
    "the witness finds the result to pass": (dict(refuses=False), Q.NOT_REFUSED, 1),
}


@pytest.mark.parametrize("how, why, asked", KEPT.values(), ids=KEPT)
def test_it_stays(how, why, asked):
    got, seen = over(**how)
    assert (got.leaves, got.why, len(seen)) == (False, why, asked)


def test_the_admission_refuses_what_this_file_says_it_refuses():
    assert Q.refusal(REFUSED, REFUSED["check"][0]) and not Q.refusal(ELSE, ELSE["check"][0])


def test_a_refused_check_beside_a_taken_one_is_not_put_to_the_witness():
    both = {**ELSE, "check": [*REFUSED["check"], *ELSE["check"]]}
    got, (seen,) = over(goal=(both,))
    assert got.leaves and "echo ok" not in seen


def test_a_line_that_is_the_plans_own_needs_no_criterion():
    got, seen = over("", "")
    assert got.leaves and not seen


def test_a_demand_left_in_a_changed_line_needs_the_criterion():
    """No part says it: what a goal's line leaves behind is asked where a criterion decides it, or nowhere."""
    more = {"remains": [{"demand": "prints the sum", "stated_by": ""}], "withdrawn": [{"words": "Print the sum", "gives_up": "of the column"}]}
    assert over(**more)[0].leaves
    got, seen = over("", "", **more)
    assert (got.leaves, got.why, seen) == (False, Q.LEFT_OVER, []) and got.findings[0]["write_anew"] == ["prints the sum"]


def test_what_each_question_is_sent_of_a_line():
    """Of a line of the goal the first question does not say that standing elsewhere changes nothing, and the second asks to break it."""
    one, two = (Q.text_of(x, True) for x in (Q.FIRST, Q.SECOND))
    assert "elsewhere too changes nothing" not in one and "elsewhere too changes nothing" in Q.text_of(Q.FIRST, False)
    assert "The result breaks the line." in two and "breaks the line" not in Q.text_of(Q.SECOND, False)
    assert all("`stands_in`" in x for x in (one, two)) and "stands_in" in json.dumps(Q.schema_of(Q.FIRST, True))
    assert "[goal]" not in one + two and "stands_in" not in Q.text_of(Q.FIRST, False) + json.dumps(Q.schema_of(Q.FIRST, False))


def test_a_silent_witness_keeps_it():
    at = standing(plan("Reads a file", goal=[ELSE]), NOTE)
    assert not at.refused(Scripted(lambda *_: "no json here"), "total", BREAKS)
