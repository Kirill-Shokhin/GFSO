"""An answer that was not read is the absence of a value (⊥, §2.3), never «not stated»: of the clauses no check refuses,
the authoring cuts from a criterion only those the model said, readably, the person's words do not state. A reply names a
clause by its number in the list or by the clause's own text; one it gave no answer for is asked once more, alone, and
then stays as written, the residue saying so. Measured: a third of haiku's replies put the clause's text in `n`, and each
«stated» in them cut what the person had asked for, unsaid.

CONTROL (`_Agreement._stated`, `_clauses_of`): the text no longer matched → the first test; matched by inclusion → the
one of a clause inside another; no second call → those of a silent reply; `is not False` → `is True` → the same; the
residue's line dropped → the same; the second call listing every clause → the unmentioned one's; «no» never cutting →
the explicit one's and the numbers'; «yes» read before «no» → the one answered both ways."""
import pytest

import gfso.decompose as D
from gfso.critic.runner import criterion_digest
from gfso.decompose.loop import AGREE_SCHEMA
from tests.support import make_engine
from tests.test_a_plans_author_is_told_each_rule_as_it_runs import READ_AGAIN

PINNED = "counts match wc"
A, B = "lines are sorted", "lines are sorted by name"
WORDS = "ship wc"
CHECK = {"behaviour": "the counts match", "command": "./wc2 a", "expect": "1"}


class Scripted:
    """The authoring's model: no contradiction, and `replies` in turn to whether the person's words state the clauses."""

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def complete_structured(self, system, user, schema):
        if schema is AGREE_SCHEMA:
            return {"contradictions": []}
        self.asked.append(user)
        return self.replies.pop(0)


def _items(**stated):
    return {"items": [{"n": n, "stated": v} for n, v in stated.items()]}


def _numbers(*stated):
    return _items(**{str(i): v for i, v in enumerate(stated, 1)})


def _listed(prompt):
    """The clauses a call was asked of, as listed."""
    return [x for x in prompt.split("# CLAUSES\n", 1)[1].splitlines() if ". clause: " in x]


@pytest.fixture
def checked(monkeypatch):
    """(the description, the agreement, its model) after a criterion saying PINNED, A and B — no check of it refusing A
    or B — is checked, the model answering `replies`."""
    crit = {"name": "rc1", "description": f"{PINNED}; {A}; {B}", "asked": WORDS, "check": [CHECK]}
    monkeypatch.setattr(D, "unpinned_clauses", lambda *a: {criterion_digest(D._criterion(crit)): [
        {"clause": c, "admits": f"breaks: {c}", "pinned": c == PINNED} for c in (PINNED, A, B)]})
    e = make_engine()

    def run(*replies):
        llm = Scripted(*replies)
        agree = D._Agreement(llm, e, "root", WORDS, True, False)
        return agree.check({"root_criteria": [crit], "subtasks": []})["root_criteria"][0]["description"], agree, llm
    return run


def _unread(agree):
    """The clauses the residue says got no answer."""
    return [c for c in (A, B) if any(f"«{c}»" in r and "gave no answer" in r for r in agree.residue())]


def test_a_reply_naming_the_clause_by_its_text_keeps_it(checked):
    said, agree, llm = checked(_items(**{A: True, f" {B} ": True}))
    assert said == f"{PINNED}; {A}; {B}" and len(llm.asked) == 1 and _unread(agree) == []
    assert len(agree.repair()) == 2, "each is the person's, handed to the repair to pin"


@pytest.mark.parametrize("silent", [{}, {"items": []}], ids=["no-object", "no-items"])
def test_a_reply_with_no_answer_is_asked_once_more_then_the_clauses_stay_and_it_is_said(checked, silent):
    said, agree, llm = checked(silent, silent)
    assert said == f"{PINNED}; {A}; {B}" and [len(_listed(p)) for p in llm.asked] == [2, 2]
    assert _unread(agree) == [A, B]
    assert agree.repair() == [], "no repair is told the person asks what nobody read"


def test_a_clause_a_reply_leaves_out_is_asked_once_more_alone(checked):
    said, agree, llm = checked(_numbers(False), {})
    assert said == f"{PINNED}; {B}" and _unread(agree) == [B]
    assert [_listed(p) for p in llm.asked] == [[f"1. clause: {A}", f"2. clause: {B}"], [f"1. clause: {B}"]]


@pytest.mark.parametrize("second, left", [(True, f"{PINNED}; {A}; {B}"), (False, f"{PINNED}; {A}")])
def test_the_second_answer_is_the_clauses_answer(checked, second, left):
    said, agree, llm = checked(_numbers(True), _numbers(second))
    assert said == left and len(llm.asked) == 2 and _unread(agree) == []


@pytest.mark.parametrize("quoted, other", [(A, B), (B, A)])
def test_a_reply_quoting_one_clause_answers_no_other(checked, quoted, other):
    said, agree, llm = checked(_items(**{quoted: False}), {})
    assert said == f"{PINNED}; {other}" and _unread(agree) == [other]
    assert _listed(llm.asked[1]) == [f"1. clause: {other}"]


def test_a_clause_said_not_stated_is_cut(checked):
    said, agree, llm = checked(_numbers(False, False))
    assert said == PINNED and len(llm.asked) == 1 and agree.residue() == []


def test_a_clause_answered_both_ways_is_not_cut(checked):
    said, agree, llm = checked({"items": [{"n": "1", "stated": True}, {"n": A, "stated": False}, {"n": "2", "stated": False}]})
    assert said == f"{PINNED}; {A}" and len(llm.asked) == 1


def test_a_reply_by_numbers_is_read_in_one_call(checked):
    said, agree, llm = checked(_numbers(True, False))
    assert llm.asked == [f"# THE PERSON'S WORDS\n{WORDS}\n\n# CLAUSES\n1. clause: {A}\n2. clause: {B}"]
    line = (f"root / criterion rc1: its description states «{A}», which the person's words ask, and no check of it refuses "
            f"it — a result that breaks: {A} passes every check of it")
    assert said == f"{PINNED}; {A}" and agree.residue() == [line + " — the repair did not pin it: read at contact (§8.3)"]
    assert agree.repair() == [f"{line}. Pin a check of it that refuses that result. {READ_AGAIN}"]
