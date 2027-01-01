"""Where the person's words now ask otherwise than a sentence, the old sentence is not kept for it; the demand he now makes, where the
plan as the repair leaves it does not state it, is an open finding in his own words.

CONTROLS (each run, each red): `_open` giving nothing; one answer's word taken for both; `states` true of a sentence that stands nowhere or of
the goal's words no check decides; `_alike` left out of `settled`."""
import pytest

from experiments.e5_two_questions import questions as Q
from tests.test_a_text_leaves_only_on_both_questions import NOTE, changed, criterion, first, plan, second, sentence, settled, standing

OLD, NEW, HIS = "On a missing file it exits with code 1", "On a missing file it exits with code 3", "exit with code 3"
OPEN = {"open": HIS, "in_place_of": "code 1"}


def over(left, one=NEW, two=NEW, words=(HIS, HIS), x=OLD):
    return settled(sentence(x), *(f(otherwise=[changed(w, "code 1", by)]) for f, w, by in ((first, words[0], one), (second, words[1], two))),
                   standing(left, NOTE))


def test_the_old_leaves_and_the_new_is_open_in_his_words():
    got = over(plan("Reads a file"), "", "")
    assert got.leaves and got.findings == [OPEN]


@pytest.mark.parametrize("left", [plan(NEW), plan("Reads a file", goal=[criterion("code", NEW, "./run; echo $?")])], ids=["a part", "the goal"])
def test_nothing_is_open_where_the_plan_states_it(left):
    got = over(left)
    assert got.leaves and got.findings == []


def test_a_check_states_it_too():
    left = plan("Reads a file", goal=[criterion("code", "", "./run; test $? = 3")])
    shown = Q.shown(left["root_criteria"][0])[0]
    assert "./run" in shown
    for copy in (shown, shown.removeprefix("- "), "code 0"):
        assert over(left, copy, copy).findings == []


NOT_STATED = {
    "the sentence named stands nowhere": (plan("Reads a file"), NEW, NEW),
    "only the first names it": (plan(NEW), NEW, ""),
    "only the second names it": (plan(NEW), "", NEW),
    "words of the goal no check decides": (plan("Reads a file", goal=[criterion("code", NEW)]), NEW, NEW),
    "a piece of a sentence": (plan(NEW), "exits with code 3", "exits with code 3"),
}


@pytest.mark.parametrize("left, one, two", NOT_STATED.values(), ids=NOT_STATED)
def test_it_is_open_unless_both_name_what_states_it(left, one, two):
    got = over(left, one, two)
    assert got.leaves and got.findings == [OPEN]


TWO = {"note": "Three digits, and code 3.", "his": True}
DIGITS, CODE = changed("Three digits, and code 3", "two digits", "It prints three digits"), changed("Three digits, and code 3")


@pytest.mark.parametrize("of_the_second", ["Three digits, and code 3", "code 3"], ids=["the same words", "a shorter copy"])
def test_what_states_one_demand_of_a_note_states_no_other(of_the_second):
    """The critic's run: of «Three digits, and code 3.» the plan as left states the digits alone; code 3 is open."""
    answers = [f(otherwise=[DIGITS, c]) for f, c in ((first, CODE), (second, {**CODE, "words": of_the_second}))]
    got = settled(sentence("It prints two digits, and exits with code 1"), *answers, standing(plan("It prints three digits"), TWO))
    assert got.leaves and got.findings == [{"open": w, "in_place_of": "code 1"} for w in dict.fromkeys(["Three digits, and code 3", of_the_second])]


def test_a_place_one_answer_passes_over_is_open():
    """Both copy the note's words; the second says only what the digits became."""
    both = {**CODE, "stated_by": "It exits with code 3"}
    got = settled(sentence("It prints two digits, and exits with code 1"), first(otherwise=[DIGITS, both]), second(otherwise=[DIGITS]),
                  standing(plan("It prints three digits", "It exits with code 3"), TWO))
    assert got.findings == [{"open": "Three digits, and code 3", "in_place_of": "code 1"}]


def test_a_place_is_open_where_one_answer_says_it_twice_and_once_unstated():
    got = settled(sentence(OLD), first(otherwise=[changed(HIS, "code 1", NEW)]), second(otherwise=[changed(HIS, "code 1", NEW), changed(HIS, "exits with code 1", "")]),
                  standing(plan(NEW), NOTE))
    assert OPEN in got.findings


def test_an_answer_beside_another_still_names_what_he_now_makes():
    got = settled(sentence(OLD), [first(otherwise=[changed(HIS)]), first("yes", his_words="a missing file")], None, standing(plan("Reads a file"), NOTE))
    assert (got.leaves, got.why, got.findings) == (False, Q.CONTRADICTS, [OPEN])


@pytest.mark.parametrize("one, two", [([changed(HIS)], []), ([], [changed(HIS)]), ([changed(HIS)], [changed("No message is needed there")])],
                         ids=["the first alone", "the second alone", "other words"])
def test_it_stays_where_both_do_not_copy_the_words_and_the_demand_is_open(one, two):
    got = settled(sentence(OLD), first(otherwise=one), second(otherwise=two), standing(plan(NEW), NOTE))
    assert (got.leaves, got.why) == (False, Q.APART) and OPEN in got.findings


def test_what_he_withdrew_is_no_new_demand():
    gone = {"withdrawn": [{"words": "No message is needed there", "gives_up": "prints a message"}]}
    got = settled(sentence("On a missing file it prints a message"), first(**gone), second(**gone), standing(None, NOTE))
    assert got.leaves and got.findings == []


def test_one_kept_for_another_reason_still_leaves_the_new_demand_open():
    got = settled(sentence(OLD), first("yes", his_words="On a missing file", otherwise=[changed(HIS)]), None, standing(plan("Reads a file"), NOTE))
    assert (got.leaves, got.why, got.findings) == (False, Q.HIS, [OPEN])
