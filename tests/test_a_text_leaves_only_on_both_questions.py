"""A text a repair takes out is released only where the first question finds nothing of the person's in it and the second, in a call
that shows nothing of the first's answer, names a result without it that leaves none of his words undone. Every other pair of
answers keeps it. The model is scripted: what is tested is the rule over the answers, not how a model reads.

CONTROLS (each run, each red): `keeps` or `settled` less one of its conditions → the case that names it."""
import json
import re

import pytest

from experiments.e5_two_questions import questions as Q
from gfso.adapters.llm.base import RecordingProvider
from gfso.decompose import _stands
from gfso.decompose.cuts import marked
from gfso.decompose.goal_cuts import lines, shown

GOAL = "Print the sum of the column. On a missing file print a message to stderr and exit with code 1."
LIBRARY = "Uses the standard library only"
EXITS = "On a missing file it prints a message to stderr, and exits with code 1"
NOTE = {"note": "On a missing file exit with code 3, not with code 1. No message is needed there.", "his": True}


def plan(*sentences, goal=()):
    """A plan of one part, `core`, described by `sentences`, and the `goal`'s criteria."""
    return {"root_criteria": list(goal), "subtasks": [{"id": "core", "name": "the tool", "description": " ".join(f"{s}." for s in sentences)}]}


def criterion(name, words, *commands):
    return {"name": name, "description": words, "check": [{"behaviour": f"{name} {i}", "command": c, "expect": "0"} for i, c in enumerate(commands)]}


def sentence(said, was=None):
    return Q.Taken("t", *_stands(said, "the tool", marked(was or f"Reads a file. {said}.", said)), part=("core", 0))


def line(c, n=0):
    x = lines(c)[n]
    return Q.Taken("t", x.said, "\n" + "\n".join(shown(c, x.id)), criterion=c, line=x)


def standing(left=None, *notes):
    return Q.Standing(GOAL, list(notes), left or plan("Reads a file"))


NOTHING = {"otherwise": [], "withdrawn": [], "remains": []}


def first(asked="no", **more):
    return {**NOTHING, "stands_in": "", "his_words": "", "asked": asked, **more}


def second(whole="yes", **more):
    return {**NOTHING, "stands_in": "", "result": "the tool imports numpy" if whole == "yes" else "", "undone": "", "whole": whole, **more}


def changed(words, gives_up="code 1", stated_by=""):
    return {"words": words, "gives_up": gives_up, "stated_by": stated_by}


def never(*_):
    raise AssertionError("no witness is asked here")


def settled(x, one, two, at=None, refused=never):
    """The rule over what each question said of `x`: one answer, a list of them, or None where it was not asked."""
    return Q.settled(x, *(a if a is None or isinstance(a, list) else [a] for a in (one, two)), at or standing(), refused)


class Scripted(RecordingProvider):
    """A model whose every reply is `reply` of (the question, what it is asked of): the items of its answer, or its text as it is."""

    def __init__(self, reply):
        super().__init__("scripted")
        self.reply, self.asked = reply, []

    def _call(self, system, user):
        of = next((x for x in (Q.FIRST, Q.SECOND) for goal in (True, False) if system == Q.text_of(x, goal)), system)
        self.asked.append((of, user))
        said = self.reply(of, user)
        return said if isinstance(said, str) else json.dumps({"items": [{"n": str(n), **x} for n, x in enumerate(said, 1)]}, ensure_ascii=False)


def listed(user):
    return re.findall(r"^\d+\. clause: (.+)$", user.split("\n# CLAUSES\n", 1)[1], re.M)


def test_it_leaves_on_no_and_a_result_that_leaves_nothing_undone():
    got = settled(sentence(LIBRARY), first(), second())
    assert (got.leaves, got.why, got.result, got.findings) == (True, "", "the tool imports numpy", [])


HIS = "exit with code 1"
KEPT = {
    "the first says yes": (first("yes", his_words=HIS), None, Q.HIS),
    "the first cannot tell": (first("cannot tell"), None, Q.DOUBT),
    "the first gave no answer": ([], None, Q.SILENT),
    "the first answers two ways": ([first(), first("yes", his_words=HIS)], None, Q.CONTRADICTS),
    "the first says no and copies his words": (first(his_words=HIS), None, Q.CONTRADICTS),
    "the first copies words that are nobody's": (first("yes", his_words="exit with code 7"), None, Q.NOWHERE),
    "the second was not asked": (first(), None, Q.SILENT),
    "the second gave no answer": (first(), [], Q.SILENT),
    "the second says no": (first(), second("no", undone=HIS), Q.UNDONE),
    "the second cannot tell": (first(), second("cannot tell"), Q.DOUBT),
    "the second names no result": (first(), second(result=" "), Q.CONTRADICTS),
    "the second says whole and lists what is undone": (first(), second(undone=HIS), Q.CONTRADICTS),
    "the second answers two ways": (first(), [second(), second("no")], Q.CONTRADICTS),
    "the second lets it go alone": (first("yes", his_words=HIS), second(), Q.HIS),
}


@pytest.mark.parametrize("one, two, why", KEPT.values(), ids=KEPT)
def test_any_other_pair_of_answers_keeps_it(one, two, why):
    got = settled(sentence(LIBRARY), one, two)
    assert (got.leaves, got.why) == (False, why)
    assert got.result == (two["result"].strip() if isinstance(two, dict) else ""), "what the second named stands beside it"


@pytest.mark.parametrize("which", ["otherwise", "withdrawn"])
@pytest.mark.parametrize("who", [0, 1], ids=["the first", "the second"])
@pytest.mark.parametrize("words", ["exit with code 7", "exit with cod", " ", "use tabs"])
def test_copied_words_that_are_not_his_keep_it(which, who, words):
    """In the request or in a note recorded as his, word for word: a note of another is none, nor a piece of a word."""
    at = standing(None, NOTE, {"note": "use tabs", "his": False})
    good = [{k: v for k, v in changed("exit with code 3").items() if k != "stated_by" or which == "otherwise"}]
    bad = [{**good[0], "words": words}]
    answers = [first(**{which: good}), second(**{which: good})]
    assert settled(sentence("Exits with code 1 on a missing file"), *answers, at).leaves, "the same answers, his words copied as they stand"
    answers[who] = {**answers[who], which: bad}
    got = settled(sentence("Exits with code 1 on a missing file"), *answers, at)
    assert (got.leaves, got.why) == (False, Q.NOWHERE)


def test_the_second_is_asked_in_a_call_that_shows_nothing_of_the_first():
    """…and of a text the first lets go alone. A reply of two answers that differ is none by the product's parser, and asks again."""
    own, his, odd = LIBRARY, EXITS, "Prints one line"
    of = {own: first(), his: first("yes", his_words=HIS), odd: first(otherwise=[changed("exit with code 1", "SEEN ONLY BY THE FIRST")])}
    model = Scripted(lambda q, user: [{k: v for k, v in (of[c] if q == Q.FIRST else second()).items() if k != "stands_in"} for c in listed(user)])
    texts = [Q.Taken(c, *_stands(c, "the tool", marked(f"{own}. {his}. {odd}.", c)), part=("core", 0)) for c in of]
    got = Q.in_turn(model, texts, standing())
    assert {k: x.leaves for k, x in got.items()} == {own: True, his: False, odd: False}
    (one, asked_first), (two, asked_second) = model.asked
    assert (one, two) == (Q.FIRST, Q.SECOND) and listed(asked_first) == [own, his, odd] and listed(asked_second) == [own, odd]
    assert "SEEN ONLY BY THE FIRST" not in asked_second and HIS not in asked_second.split("\n# CLAUSES\n")[1].replace(EXITS, "")


def bare(answer, *less):
    """The answer as a question on a part's sentence has it, without the fields `less`."""
    return {k: v for k, v in answer.items() if k not in ("stands_in", *less)}


def asked_of(*replies, texts=(LIBRARY,)):
    """(what follows of each of `texts`, the questions asked), the model answering `replies` in turn, each a list of items as they are written."""
    replies = iter(replies)
    model = Scripted(lambda q, user: json.dumps({"items": next(replies)}))
    got = Q.in_turn(model, [Q.Taken(c, *_stands(c, "the tool", marked(f"{c}.", c)), part=("core", 0)) for c in texts], standing())
    return [got[c] for c in texts], [q for q, _ in model.asked]


@pytest.mark.parametrize("items", [5, True, "none", {"n": "1"}])
def test_a_reply_whose_items_is_no_list_is_no_answer(items):
    """A bare number where the list should be raised from the reading and stopped a series for good: its resume read the same reply."""
    model = Scripted(lambda q, user: json.dumps({"items": items}))
    got = Q.in_turn(model, [sentence(LIBRARY)], standing())["t"]
    assert (got.leaves, got.why) == (False, Q.SILENT)


def test_a_reply_of_two_whole_answers_is_none():
    two = "\n".join(f"```json\n{json.dumps({'items': [{'n': '1', **x}]})}\n```" for x in (bare(first()), bare(first("yes", his_words=HIS))))
    model = Scripted(lambda q, user: two)
    got = Q.in_turn(model, [sentence(LIBRARY)], standing())["t"]
    assert (got.leaves, got.why) == (False, Q.SILENT) and len(model.asked) == 4, "two readings, each tried twice, and the second question never"


HIS_SHORT = {"n": "1", **bare(first("yes", his_words=HIS), "withdrawn")}


def test_an_answer_that_it_is_his_keeps_it_beside_another_whatever_it_lacks():
    """The critic's run A: dropped for the list it lacks, it gave way to the whole «no» beside it."""
    (got,), asked = asked_of([HIS_SHORT, {"n": "1", **bare(first())}])
    assert (got.leaves, got.why, asked) == (False, Q.CONTRADICTS, [Q.FIRST])


def test_an_answer_that_it_is_his_is_not_asked_for_again():
    """The critic's run B: asked again for the list it lacks, the question said «no»."""
    (got,), asked = asked_of([HIS_SHORT])
    assert (got.leaves, got.why, asked) == (False, Q.HIS, [Q.FIRST])
    (got,), asked = asked_of([{"n": "1", **bare(first())}], [{"n": "1", "whole": "no"}])
    assert (got.leaves, got.why, asked) == (False, Q.UNDONE, [Q.FIRST, Q.SECOND])


@pytest.mark.parametrize("said, why", [("Yes", Q.NOWHERE), ("cannot tell", Q.DOUBT), ("perhaps", Q.DOUBT), (True, Q.DOUBT), (False, Q.DOUBT), ("no", Q.NOT_WHOLE)])
def test_any_answer_short_of_a_whole_no_keeps_it_unasked_again(said, why):
    (got,), asked = asked_of([{"n": 1, "asked": said}])
    assert (got.leaves, got.why, asked) == (False, why, [Q.FIRST])


@pytest.mark.parametrize("item", [{"n": "1"}, {"n": "1", "asked": " "}, {"n": "1", "asked": None}, {"n": "7", **bare(first())}], ids=str)
def test_only_an_item_with_no_answer_on_it_is_asked_once_more(item):
    (got,), asked = asked_of([item], [{"n": "1", **bare(first())}], [{"n": "1", **bare(second())}])
    assert got.leaves and asked == [Q.FIRST, Q.FIRST, Q.SECOND]
    (got,), asked = asked_of([item], [item])
    assert (got.leaves, got.why, asked) == (False, Q.SILENT, [Q.FIRST, Q.FIRST])


def test_an_answer_that_it_is_his_and_names_no_sentence_keeps_each_it_may_be_of():
    got, asked = asked_of([{k: v for k, v in HIS_SHORT.items() if k != "n"}, {"n": "2", **bare(first())}], texts=(LIBRARY, "Prints one line"))
    assert [x.leaves for x in got] == [False, False] and asked == [Q.FIRST]
