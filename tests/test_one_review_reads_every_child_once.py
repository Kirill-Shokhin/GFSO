"""One review of a draft reads every child's goal against the person's recorded words in ONE model call per reading
(`SUFFICIENCY_READINGS`, unioned), whatever the number of children (the author: seven children are not seven reads); the parent's own criteria are not read again
at its split — they were read where it was posed: a root's before its issue (docs/notes/L2_AS_THE_ISSUERS_INSTRUMENT.md
v3, §1, §8).

CONTROL: read the parent's goal again in `critique_node` (`_undecided_obligations`) → the split's last test is red;
read each part in a call of its own → the first is red; drop `_root_over_its_review` from `Engine.assign_task` → the
root's tests are red."""
import json

import pytest

import gfso.tools as T
from gfso.config import SUFFICIENCY_READINGS
from gfso.core.types import AgentId, State, TaskId
from gfso.engine.validation import DraftUnreviewed
from tests.support import words_asked, make_engine, words_read
from tests.test_a_split_is_admitted_over_its_answered_review import (Checker, ROOT, _create_root, _decompose, _kid,
                                                                     _review, engine, _gate_on)  # noqa: F401

PARTS = "# ITS PARTS"


class Reader(Checker):
    """…keeping every prompt, and naming one undecided obligation of the part `k3` where it is shown one."""

    def __init__(self):
        super().__init__()
        self.prompts = []

    def complete(self, prompt, context=None, **kw):
        self.prompts.append(prompt)
        if PARTS in prompt:
            self.calls.append({"cost_usd": 0.0})
            last = "k3" if "## PART k3" in prompt else "k1"
            return '{"gaps": [{"part": "%s", "obligation": "it logs its errors", "admits": "silent failure"}]}' % last
        return super().complete(prompt, context, **kw)


def _calls(e, monkeypatch, n: int) -> Reader:
    kids = [_kid(str(i)) for i in range(1, n + 1)]
    with pytest.raises(DraftUnreviewed):
        _decompose(e, *kids)
    _review(e, monkeypatch, reader := Reader())
    return reader


def test_seven_children_are_read_in_one_call(engine, monkeypatch):
    seven = _calls(engine, monkeypatch, 7)
    parts = [p for p in seven.prompts if PARTS in p]
    assert len(parts) == SUFFICIENCY_READINGS and all(f"## PART k{i}" in p for p in parts for i in range(1, 8))
    assert "# THE PERSON'S WORDS\nthe goal" in parts[0]


def test_the_number_of_calls_does_not_follow_the_number_of_children(monkeypatch):
    counts = []
    for n in (1, 7):
        e = next(engine.__wrapped__(monkeypatch))
        counts.append(len(_calls(e, monkeypatch, n).calls))
        e.stop()
    assert counts[0] == counts[1], counts


def test_a_childs_finding_is_named_with_its_part(engine, monkeypatch):
    _calls(engine, monkeypatch, 3)
    assert "undecided: [k3] it logs its errors" in engine.open_l2_findings(ROOT, draft=True)


def test_the_parents_own_criteria_are_not_read_again_at_its_split(engine, monkeypatch):
    engine._storage.store_critique(ROOT, "{}")       # …no reading of it on record: a split reading it would read it now
    reader = _calls(engine, monkeypatch, 2)
    assert not [p for p in reader.prompts if f"# THE NODE: {ROOT}" in p], "the root's goal was read, or re-checked"
    assert engine.graph.get_task(TaskId("k1")) is None


class RootReader(Checker):
    """…naming one obligation of the root's own goal its criteria leave undecided, keeping every prompt."""

    def __init__(self):
        super().__init__()
        self.prompts = []

    def complete(self, prompt, context=None, **kw):
        self.prompts.append(prompt)
        if words_asked(prompt):
            self.calls.append({"cost_usd": 0.0})
            return json.dumps(words_read(prompt, [{"obligation": "it reports its result", "admits": "a silent run"}]))
        return super().complete(prompt, context, **kw)


@pytest.fixture
def bare(monkeypatch):
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    yield e
    e.stop()


def test_a_root_created_directly_is_read_before_its_issue(bare, monkeypatch):
    assert "review_decomposition(task_id=root)" in _create_root(bare)["error"] and bare.graph.get_task(ROOT) is None
    _review(bare, monkeypatch, reader := RootReader())
    assert [p for p in reader.prompts if f"# THE NODE: {ROOT}" in p and "[1] the goal" in p], "its own goal read"
    left = bare.open_l2_findings(ROOT, draft=True)
    assert left == ["undecided: (goal1.1) it reports its result"], left
    assert "left open" in _create_root(bare)["error"]
    T.dispute_finding(bare, "root", left[0], "contact decides it, the run prints what it did", agent="user")
    _create_root(bare)
    assert bare.graph.get_task(ROOT).state == State.OFFERED


def test_a_changed_root_packet_is_read_again(bare, monkeypatch):
    assert "error" in _create_root(bare)
    _review(bare, monkeypatch, Checker())
    out = T.create_task(bare, "root", {"description": "another goal", "criteria": [
        {"name": "g1", "description": "g1", "check": [{"behaviour": "b", "command": "c", "expect": "e"}]}]}, "user")
    assert "no review of this draft stands" in out["error"] and bare.graph.get_task(ROOT) is None
