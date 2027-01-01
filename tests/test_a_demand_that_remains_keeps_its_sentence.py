"""A sentence of which the person's words changed or withdrew a part leaves only where each demand of his left in it is copied by both
questions and stands word for word in a sentence of the same part as the repair leaves it; else it is kept, and its finding
names what must be written anew and what he gave up. A demand said again excuses nothing in any other sentence.

CONTROLS (each run, each red): `_loose` less either condition, `restates` less any of its three, `keeps` less «remains and nothing changed»."""
import pytest

from experiments.e5_two_questions import questions as Q
from tests.test_a_text_leaves_only_on_both_questions import EXITS, NOTE, Scripted, changed, first, plan, second, sentence, settled, standing

MESSAGE, NEW = "prints a message to stderr", "On a missing file it prints a message to stderr, and exits with code 3"
CHANGED = {"otherwise": [changed("exit with code 3", "exits with code 1", NEW)]}
CODE = {"note": "On a missing file exit with code 3, not with code 1.", "his": True}


def left(demand=MESSAGE, by=NEW):
    return {"demand": demand, "stated_by": by}


def over(one, two, *sentences, x=None, note=CODE):
    return settled(x or sentence(EXITS), first(**one), second(**two), standing(plan("Reads a file", *sentences), note))


def test_it_leaves_where_its_other_demand_is_restated():
    got = over({**CHANGED, "remains": [left()]}, {**CHANGED, "remains": [left("a message to stderr")]}, NEW)
    assert got.leaves and not got.findings, "the two copies hold one another"


def test_a_withdrawn_part_is_no_different():
    gone = {"withdrawn": [{"words": "No message is needed there", "gives_up": MESSAGE}], "remains": [left("exits with code 1", "It exits with code 1")]}
    note = {"note": "No message is needed there.", "his": True}
    assert over(gone, gone, "It exits with code 1", note=note).leaves
    got = over(gone, gone, note=note)
    assert (got.leaves, got.findings) == (False, [{"kept": EXITS, "write_anew": ["exits with code 1"], "gave_up": [MESSAGE]}])


NOT_RESTATED = {
    "no sentence named": ((left(by=""),) * 2, (NEW,)),
    "the sentence named stands nowhere": ((left(),) * 2, ("It exits with code 3",)),
    "the sentence named does not say it": ((left(by="It exits with code 3"),) * 2, ("It exits with code 3",)),
    "the demand is no word of the sentence": ((left("prints a line", "It prints a line"),) * 2, ("It prints a line",)),
    "only the first copies it": ((left(), None), (NEW,)),
    "only the second copies it": ((None, left()), (NEW,)),
    "the second names no sentence": ((left(), left(by="")), (NEW,)),
}


@pytest.mark.parametrize("copies, stand", NOT_RESTATED.values(), ids=NOT_RESTATED)
def test_it_stays_where_a_demand_left_in_it_is_not_restated(copies, stand):
    of = lambda r: {**CHANGED, "remains": [r] if r else []}             # noqa: E731
    got = over(of(copies[0]), of(copies[1]), *stand)
    demand = next(r["demand"] for r in copies if r)
    assert (got.leaves, got.why) == (False, Q.LEFT_OVER)
    assert {"kept": EXITS, "write_anew": [demand], "gave_up": ["exits with code 1"]} in got.findings


def test_a_sentence_of_another_part_restates_nothing():
    p = plan("Reads a file")
    p["subtasks"].append({"id": "other", "name": "another", "description": f"{NEW}."})
    answer = {**CHANGED, "remains": [left()]}
    got = settled(sentence(EXITS), first(**answer), second(**answer), standing(p, CODE))
    assert (got.leaves, got.why) == (False, Q.LEFT_OVER)


def test_the_first_alone_names_what_to_write_anew():
    got = settled(sentence(EXITS), first("yes", his_words="print a message to stderr", **CHANGED, remains=[left(by="")]), None, standing(plan(NEW), CODE))
    assert got.why == Q.HIS and got.findings == [{"kept": EXITS, "write_anew": [MESSAGE], "gave_up": ["exits with code 1"]}]


def test_a_demand_said_again_excuses_nothing_where_he_changed_nothing():
    both = {"remains": [left(by=EXITS)]}
    got = over(both, both, EXITS)
    assert (got.leaves, got.why) == (False, Q.CONTRADICTS)


def test_one_question_that_finds_no_change_excuses_nothing():
    """The second lists the demand as left and quotes nothing he changed."""
    got = over({**CHANGED, "remains": [left()]}, {"remains": [left()]}, NEW)
    assert (got.leaves, got.why) == (False, Q.CONTRADICTS)


def test_a_demand_is_not_read_inside_a_longer_one():
    code = {"withdrawn": [{"words": "No message is needed there", "gives_up": MESSAGE}], "remains": [left("exits with code 1", "It exits with code 10")]}
    assert not over(code, code, "It exits with code 10", note=NOTE).leaves


def test_the_second_is_not_asked_where_the_first_finds_a_demand_not_restated():
    fields = {k: v for k, v in first(**CHANGED, remains=[left(by="")]).items() if k != "stands_in"}
    model = Scripted(lambda question, user: [fields])
    got = Q.in_turn(model, [sentence(EXITS)], standing(plan(NEW), CODE))["t"]
    assert (got.leaves, got.why, [q for q, _ in model.asked]) == (False, Q.LEFT_OVER, [Q.FIRST])
