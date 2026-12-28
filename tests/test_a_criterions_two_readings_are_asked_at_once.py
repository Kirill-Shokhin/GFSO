"""What a criterion's own checks deny and what its words state that no check refuses are two questions of one text, and
neither reads the other's answer: on a provider that may be called so they are asked at once, on any other in order — the
same calls, a failed or refused one meaning what it means alone.

CONTROL: call `_contradictions` and `_clauses_of` in turn in `_Agreement.check` → the tests at once are red; label
the split by «the last call» in `runner._clauses` → the unrecorded split's is; drop
`parallel_safe` from `stats.fan` → the ordered one is; read `calls[-1]` in `complete_structured` → the last is."""
import json
import threading

import pytest

import gfso.decompose as D
from gfso.adapters.llm.base import RecordingProvider, record
from gfso.adapters.llm.structured import RETRY_SHORTER
from gfso.core.types import LLMProviderPort, Stage
from gfso.critic import runner as R
from gfso.decompose.loop import AGREE_SCHEMA
from tests.test_every_clause_of_a_written_criterion_has_its_pin import Author, X, Y, _drafted, e  # noqa: F401

DENIED = {"contradictions": [{"node": "root", "criterion": "rc2", "description_says": "s", "check_requires": "r",
                              "task_says": "t", "task_takes": "open"}]}
AGREE, SPLIT, WITNESS, STATED = "agree", "split", "witness", "stated"


class Failed(Exception):
    pass


class Asked(Author, LLMProviderPort):
    """`Author`, each question by its kind in the order begun and ended; at once, neither of the first two is answered until
    both are asked. `fails` raises there, `refused` answers nothing with the refusal on its record."""

    def __init__(self, at_once=True, fails=None, refused=None):
        super().__init__()
        self.parallel_safe, self.fails, self.refused = at_once, fails, refused
        self.meet, self.said, self.prompts, self.threads = threading.Barrier(2), [], [], set()

    def _asked(self, kind, prompt, nothing, answer):
        first = kind not in self.said
        self.said.append(kind)
        self.prompts.append(prompt)
        self.threads.add(threading.get_ident())
        if self.parallel_safe and first and kind in (AGREE, SPLIT):
            self.meet.wait(timeout=30)
        if kind == self.fails:
            raise Failed(kind)
        self.calls.append({"kind": kind, **({"ended": "unauthorized"} if kind == self.refused else {})})
        self.said.append(f"{kind} answered")
        return nothing if kind == self.refused else answer()

    def complete(self, prompt, context=None, **kw):
        return self._asked(SPLIT if R.CLAUSES_MARK in prompt else WITNESS, prompt, "",
                           lambda: super(Asked, self).complete(prompt, context, **kw))

    def complete_structured(self, system, user, schema):
        return self._asked(AGREE if schema is AGREE_SCHEMA else STATED, user, {}, lambda: DENIED if schema is AGREE_SCHEMA
                           else super(Asked, self).complete_structured(system, user, schema))


class Unspawned(Asked):
    """…whose split fails with nothing on record while the other question still runs: that one answers only once the split
    is asked again."""

    def __init__(self):
        super().__init__(fails=SPLIT)
        self.meet, self.again, self.calls = threading.Barrier(1), threading.Event(), [{"stage": "audit-fold"}]

    def tag_last(self, stage):
        self.calls[-1]["stage"] = stage

    def _asked(self, kind, *a):
        if kind == SPLIT and SPLIT in self.said:
            self.again.set()
        assert kind != AGREE or self.again.wait(timeout=30)
        return super()._asked(kind, *a)


def _checked(e, llm):
    """rc1's description after the check of a plan where it states X;Y, Y pinned by nothing, and the check itself."""
    agree = D._Agreement(llm, e, "root", "ship wc", True, False)
    return agree.check(_drafted("ship wc"))["root_criteria"][0]["description"], agree


def test_the_two_readings_overlap_and_find_what_they_find_in_order(e):
    llm, by_turn = Asked(), Asked(at_once=False)
    (said, agree), (was, before) = _checked(e, llm), _checked(e, by_turn)
    assert {AGREE, SPLIT} == set(llm.said[:2]), llm.said
    assert said == was == X and agree.found == before.found and set(agree.found) == {("root", "rc2")}
    assert agree.clauses == before.clauses and sorted(llm.prompts) == sorted(by_turn.prompts)
    assert {c["stage"] for c in llm.calls} == {c["stage"] for c in by_turn.calls} == {Stage.AUTHORING_AGREE}


def test_a_provider_that_takes_one_call_at_a_time_is_asked_in_order(e):
    _checked(e, llm := Asked(at_once=False))
    assert llm.said[:4] == [AGREE, f"{AGREE} answered", SPLIT, f"{SPLIT} answered"] and llm.said[-2] == STATED
    assert llm.threads == {threading.get_ident()}, "none beside another"
    assert all(b == f"{a} answered" for a, b in zip(llm.said[::2], llm.said[1::2])), llm.said


@pytest.mark.parametrize("kind", [AGREE, STATED])
def test_a_call_that_raises_ends_the_check_as_it_does_in_order(e, kind):
    for at_once in (True, False):
        with pytest.raises(Failed, match=kind):
            _checked(e, Asked(at_once, fails=kind))


@pytest.mark.parametrize("kind, cut, undecided", [(AGREE, True, True), (SPLIT, False, False)])
def test_a_refused_reading_is_no_answer_and_leaves_the_other_its_own(e, kind, cut, undecided):
    said, agree = _checked(e, Asked(refused=kind))
    assert (Y not in said) == cut
    assert (("root", "rc1") in agree.undecided) == undecided and bool(agree.found) != undecided


def test_a_split_that_left_no_record_relabels_no_earlier_call(e):
    _checked(e, llm := Unspawned())
    assert [c["stage"] for c in llm.calls] == ["audit-fold", Stage.AUTHORING_AGREE]


def test_a_structured_answer_is_judged_by_its_own_call_beside_another():
    """Its reply cut at the limit, another call ending after it: asked for shorter still, and marked its own."""
    class Beside(RecordingProvider):
        prompts = []

        def _call(self, system, user):
            self.prompts.append(user)
            self._book(record(stop_reason="max_tokens" if len(self.prompts) == 1 else "end_turn"))
            if len(self.prompts) > 1:
                return json.dumps({"a": "x"})
            (t := threading.Thread(target=lambda: self._book(record(stop_reason="end_turn")))).start()
            t.join()
            return '{"a": "x'
    llm = Beside("m")
    schema = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}
    assert llm.complete_structured("s", "u", schema) == {"a": "x"}
    assert llm.prompts[1].endswith(RETRY_SHORTER) and [bool(c.get("parse_failed")) for c in llm.calls] == [True, False, False]


def test_a_structured_call_that_left_no_record_marks_no_earlier_one():
    """The call before it, on the same thread, is not its own: neither marked unparsed nor read for why it was cut."""
    class Unrecorded(RecordingProvider):
        prompts = []

        def _call(self, system, user):
            self.prompts.append(user)
            return "no json"
    llm = Unrecorded("m")
    llm._book(record(stop_reason="max_tokens"))
    assert llm.complete_structured("s", "u", {"type": "object", "properties": {}, "required": ["a"]}) == {}
    assert "parse_failed" not in llm.calls[0] and not llm.prompts[1].endswith(RETRY_SHORTER)
