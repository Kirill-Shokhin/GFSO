"""An obligation read from a part's text stands only while that text is the one it was read from.

A revise that removes the sentence an obligation was read from leaves the obligation nothing to stand on: closing it
would take a pin refusing a falsifier of a sentence that no longer exists, or a claim that it is decided — no truthful
lift (§12.16 (ii)). So a part whose text — its goal or its scope exclusions — was rewritten is read again, and each
finding open on it is ASKED of the new text by name: it stands under its own key, with what it carries, unless every
reading says the text no longer states it — then it ends, listed with why. A part read again for another reason (the
person's words restated) has the same text: nothing is asked, every finding stays. Measured on the dev graph: a part's
«…its check decides it on the landed tree and the live graph.» revised to «…carried whole by this node.» kept «Decided
on the landed tree and the live graph» open two more rounds.

Not by recall: ended where the fresh open-ended reading did not restate it, a finding left over a one-space revise
whose sentence still stood, and a rewording below the fold's threshold lost its key, the claim on it unheard (critic's
probe) — a decomposer could reroll cosmetic revises until a finding was not recalled.

CONTROL (`runner._parts_undecided`, `_still_stated`, `_part_block`): every finding absent → the whitespace, rewording,
one-yes and no-answer tests; the fresh reading's recall instead of the question → those and the first; keep every open
finding of a rewritten part → the first; drop a finding the question kept, unlisted (`_left` keeps it as `lost`) → the
whitespace test; ask every part read afresh, not only one whose text moved → the restated-words test; drop the person's
words from the question → the first; drop the scope lines from the part's block, or build the deciding call's block
without `_part_block` → the scope test."""
import json
import re

import gfso.critic.runner as R
import gfso.tools as T
from tests.test_l2_converges import (PARTS, RECHECK, ROOT, Reader, _gate_on, _kid, _record, _round,  # noqa: F401
                                     engine, ob)

OLD = "part 1. It logs its errors. It exits 0."
LOGS = "it logs its errors"
KEY = f"undecided: [k1] {LOGS}"
READ = {"gaps": [ob(LOGS), ob("it exits 0")]}
EXITS = {"gaps": [ob("it exits 0")]}
YES, NO = (lambda o: True), (lambda o: False)
SAID = "and it prints a summary at the end"


class Decider(Reader):
    """The checker port whose deciding call leaves open exactly the obligation `LOGS`, wherever the list puts it:
    no pin decides it, every other is decided; `stated` answers whether a rewritten part still states a held finding."""

    def __init__(self, parts, stated=None, **kw):
        super().__init__(parts, **kw)
        self.stated = stated

    def complete(self, prompt, context=None, **kw):
        if RECHECK not in prompt:
            return super().complete(prompt, context, **kw)
        self.prompts.append(prompt)
        self.calls.append({"cost_usd": 0.0})
        listed = re.findall(r"^(\d+)\. (.*)$", prompt.split(RECHECK, 1)[1], re.M)
        return json.dumps({"decided": [n for n, o in listed if LOGS not in o],
                           "open": [{"n": n, "admits": "no pin runs it", "kind": "unprobed_condition"}
                                    for n, o in listed if LOGS in o]})


def _first(e, monkeypatch):
    assert _round(e, monkeypatch, _kid(OLD), Decider(READ)) == [KEY]


def _ended(e):
    return {g["obligation"]: g["why"] for g in _record(e).get("ended") or ()}


def test_an_obligation_whose_sentence_is_gone_leaves_the_open_list(engine, monkeypatch):
    _first(engine, monkeypatch)
    engine.hear(ROOT, "go", SAID)
    r = Decider(EXITS, stated=NO)
    assert _round(engine, monkeypatch, _kid("part 1. It exits 0."), r) == []
    assert _ended(engine) == {f"[k1] {LOGS}": "the part's new text no longer states it, judged by 3 readings"}
    asked = [p for p in r.prompts if R.STATED_MARK in p]
    assert len(asked) == 3, "the question was not asked SUFFICIENCY_READINGS times"
    assert all(LOGS in p and "part 1. It exits 0." in p and SAID in p for p in asked), \
        "the question was not shown the finding, the new text and the person's words"


def test_an_obligation_whose_sentence_stands_stays_open_over_a_rewrite(engine, monkeypatch):
    _first(engine, monkeypatch)
    r = Decider(READ, stated=YES)
    assert _round(engine, monkeypatch, _kid("part 1, now on stderr. It logs its errors. It exits 0."), r) == [KEY]


def test_a_whitespace_revise_keeps_what_the_fresh_reading_did_not_recall(engine, monkeypatch):
    _first(engine, monkeypatch)
    spaced = _kid("part 1.  It logs its errors. It exits 0.")
    assert _round(engine, monkeypatch, spaced, Decider(EXITS, stated=YES)) == [KEY]
    assert not _ended(engine)
    assert not [g for g in _record(engine)["undecided_obligations"] if g.get("lost")], "dropped unlisted, kept as lost"


def test_a_rewording_keeps_its_key_and_the_claim_on_it(engine, monkeypatch):
    _first(engine, monkeypatch)
    T.dispute_finding(engine, "root", KEY, "the part's pin c1 prints the error it logs", agent="user",
                      kind="decided_by", decided_by=["c1"])
    r = Decider({"gaps": [ob("errors are written to the log"), ob("it exits 0")]}, stated=YES, witness=[])
    assert _round(engine, monkeypatch, _kid("part 1. Errors are written to the log. It exits 0."), r) == [KEY]
    held = next(g for g in _record(engine)["undecided_obligations"] if g["obligation"] == f"[k1] {LOGS}")
    assert held["first_reading"] == "a result that breaks it"
    assert held["unrefuted_by"] == ["c1"], "the owner's claim on it went unheard"
    assert not _ended(engine)


def test_one_reading_that_still_finds_it_keeps_it(engine, monkeypatch):
    _first(engine, monkeypatch)
    said = iter([False, True, False])
    r = Decider(EXITS, stated=lambda o: next(said))
    assert _round(engine, monkeypatch, _kid("part 1. It exits 0."), r) == [KEY]
    assert not _ended(engine)


def test_a_question_that_did_not_answer_keeps_it(engine, monkeypatch):
    def down(o):
        raise RuntimeError("the provider is down")
    _first(engine, monkeypatch)
    assert _round(engine, monkeypatch, _kid("part 1. It exits 0."), Decider(EXITS, stated=down)) == [KEY]
    assert not _ended(engine)


def test_a_part_whose_text_stands_keeps_its_findings_over_restated_words(engine, monkeypatch):
    _first(engine, monkeypatch)
    monkeypatch.setattr(R, "utterances_above", lambda e, t: ["the goal, restated by the person"])
    r = Decider(EXITS, stated=NO)
    assert _round(engine, monkeypatch, _kid(OLD), r) == [KEY]
    assert [p for p in r.prompts if PARTS in p], "the part was not read again under the restated words"
    assert not [p for p in r.prompts if R.STATED_MARK in p], "a part whose text stands was asked whether it moved"
    assert not _ended(engine)


def test_a_scope_rewrite_is_a_text_change_both_readers_see(engine, monkeypatch):
    _first(engine, monkeypatch)
    scoped = _kid(OLD)
    scoped["spec"]["scope"] = [{"item": "logging its errors", "why_out": "the parent logs"}]
    r = Decider(EXITS, stated=NO)
    assert _round(engine, monkeypatch, scoped, r) == []
    assert f"[k1] {LOGS}" in _ended(engine)
    line = next(ln for p in r.prompts if R.STATED_MARK in p for ln in p.splitlines() if "logging its errors" in ln)
    assert [p for p in r.prompts if PARTS in p and line in p], "the fresh reading and the question read two texts"
    assert [p for p in r.prompts if RECHECK in p and line in p], "the deciding call read another text"
