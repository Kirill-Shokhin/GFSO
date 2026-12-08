"""A held split sent again with a child's sentence removed: the review of the new draft lists no obligation read from
that sentence, and an answer to a finding whose text stands is kept.

Measured on the dev graph (2026-12-08): a split's admission held for its review was re-sent with one part's sentence
removed, and the review of the new draft still listed the obligation read from it. The question whether the new text
still states it split two «no» to one «yes», the part's fresh reading did not restate it, and it was held open, asked
again, under a rule that only a unanimous «no» ends it. Its sender had no truthful lift (§12.16 (ii)): the sentence was
gone, `not_demanded` is the person's alone, and the `decided_by` witness found no pin refusing a falsifier of a sentence
that no longer exists. So a majority «no» the fresh reading does not answer ends it — one rule for a part's finding and
a goal's (`runner._still_stated`).

CONTROL: «no» by unanimity in `_still_stated` (`2 * no > len(vs)` → `no == len(vs)`) → the first test."""
import json
import re

import pytest

import gfso.tools as T
from gfso.engine.validation import DraftUnreviewed
from tests.support import criterion
from tests.test_a_split_is_admitted_over_its_answered_review import RISKS, _decompose, _review
from tests.test_an_obligation_leaves_with_the_text_it_was_read_from import Decider
from tests.test_l2_converges import RECHECK, ROOT, _gate_on, _record, engine, ob  # noqa: F401

LOGS, SUM = "it logs its errors", "it prints a summary"
OLD, NEW = "part 1. It logs its errors. It exits 0.", "part 1. It exits 0."
READ = {"gaps": [ob(LOGS), ob("it exits 0"), ob(SUM, part="k2")]}
EXITS = {"gaps": [ob("it exits 0"), ob(SUM, part="k2")]}
GONE, ANSWERED = f"undecided: [k1] {LOGS}", f"undecided: [k2] {SUM}"


class Two(Decider):
    """The checker port whose deciding call leaves open exactly `LOGS` (k1) and `SUM` (k2)."""

    def complete(self, prompt, context=None, **kw):
        if RECHECK not in prompt:
            return super().complete(prompt, context, **kw)
        self.prompts.append(prompt)
        self.calls.append({"cost_usd": 0.0})
        listed = re.findall(r"^(\d+)\. (.*)$", prompt.split(RECHECK, 1)[1], re.M)
        hit = lambda o: LOGS in o or SUM in o
        return json.dumps({"decided": [n for n, o in listed if not hit(o)],
                           "open": [{"n": n, "admits": "no pin runs it", "kind": "unprobed_condition"}
                                    for n, o in listed if hit(o)]})


def _sent(e, monkeypatch, d1, reader) -> list:
    """The split of k1 (`d1`) and k2 sent, held for its review, reviewed by `reader`: what the draft leaves open."""
    kid = lambda i, d, cov: {"task_id": f"k{i}", "assignee": "bob", "covers": cov,
                             "spec": {"description": d, "accepted_risks": RISKS, "criteria": [criterion(f"c{i}")]}}
    with pytest.raises(DraftUnreviewed):
        _decompose(e, kid(1, d1, ["g1", "g2"]), kid(2, "part 2. It prints a summary.", ["g2"]))
    _review(e, monkeypatch, reader)
    return e.open_l2_findings(ROOT, draft=True)


@pytest.fixture
def answered(engine, monkeypatch):
    """The first draft reviewed, both findings open, k2's answered."""
    assert sorted(_sent(engine, monkeypatch, OLD, Two(READ))) == [GONE, ANSWERED]
    T.dispute_finding(engine, "root", ANSWERED, "contact decides it: the summary is read at k2's validation",
                      agent="user", draft=True)
    return engine


def _votes(*vs):
    it = iter(vs)
    return lambda o: next(it)


def test_a_split_vote_on_a_removed_sentence_ends_it_and_the_standing_answer_stays(answered, monkeypatch):
    assert _sent(answered, monkeypatch, NEW, Two(EXITS, stated=_votes(False, True, False))) == [], \
        "the new draft's review listed an obligation read from a sentence it no longer carries"
    rec = _record(answered)
    assert {g["obligation"]: g["why"] for g in rec["ended"]} == {
        f"[k1] {LOGS}": "its text no longer states it: 2 of 3 readings and the fresh reading"}
    assert ANSWERED in rec["disputes"], "the answer to a finding whose text stands was dropped"


def test_a_majority_still_stating_it_keeps_it_open(answered, monkeypatch):
    assert _sent(answered, monkeypatch, NEW, Two(EXITS, stated=_votes(True, False, True))) == [GONE]
    assert ANSWERED in _record(answered)["disputes"]
