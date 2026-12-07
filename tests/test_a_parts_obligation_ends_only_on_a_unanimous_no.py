"""A part's finding whose text moved is settled by the question of that text only where the readings agree.

Asked whether a part's rewritten text still states a finding (`_still_stated`), three readings decide it as they decide
a goal's: only a unanimous «no» ends it, only a unanimous «yes» stamps it with the new text. Split, it is settled by
the part's fresh reading — read anyway, the part's text having moved: one that reading restates is stamped with the
current text; one it does not keeps its own stamp, is asked again next round, and its unsettled rounds are counted and
named on the review from the second. One «yes» of three restamping it, a finding whose sentence was removed was kept
for good: on the new text, it was never asked again (removed sentences read F,F,T and T,F,T by a real model). The
fresh reading is the net under a unanimous «no» too: one it restates stays under its key with what it carried, so the
witness still runs over it; ended and returned as a new finding, a deciding call that read it decided closed it with
no witness (critic's probe over f6cdfd10).

CONTROL (`runner._still_stated`, `_carried`, `_stamped`): one «yes» enough (`all` → `any` for True) → the split-vote and
second-round tests; a split vote never sent to the fresh reading (`again` dropped) → the restated test; a split vote
stamped with the new text → the split-vote test; no unsettled round counted → the second-round test; a unanimous «no»
the fresh reading restates ended (`_asked_of_its_text` without `_restated`) or dropped (`_carried` without `again`) →
the false-no test."""
import gfso.critic.runner as R
from tests.test_an_obligation_leaves_with_the_text_it_was_read_from import (EXITS, KEY, LOGS, OLD, READ,  # noqa: F401
                                                                            Decider, _ended, _first, _held)
from tests.test_l2_converges import Reader, _gate_on, _kid, _record, _round, engine  # noqa: F401

NEW = "part 1. It exits 0."


def _votes(*vs):
    it = iter(vs)
    return lambda o: next(it)


def _asked(r):
    return [p for p in r.prompts if R.STATED_MARK in p]


def test_a_split_vote_keeps_its_old_stamp_and_is_asked_again(engine, monkeypatch):
    _first(engine, monkeypatch)
    assert _round(engine, monkeypatch, _kid(NEW), Decider(EXITS, stated=_votes(False, False, True))) == [KEY]
    held = _held(engine)
    assert held["read_from"] == R._part_text("k1", OLD, []), "one «yes» of three moved it onto the new text"
    assert held["unsettled"] == 1 and not _ended(engine)


def test_a_second_split_round_asks_it_again_and_names_it(engine, monkeypatch):
    _first(engine, monkeypatch)
    _round(engine, monkeypatch, _kid(NEW), Decider(EXITS, stated=_votes(False, False, True)))
    r = Decider(EXITS, stated=_votes(True, False, True))
    assert _round(engine, monkeypatch, _kid(NEW), r) == [KEY]
    assert len(_asked(r)) == 3, "a finding left on its old text was not asked again"
    assert _held(engine)["unsettled"] == 2 and _held(engine)["read_from"] == R._part_text("k1", OLD, [])
    assert (f"[asked again — the readings split 2 rounds on whether the text it was read from still states it; it ends "
            f"only on a unanimous no] [k1] {LOGS}") in _record(engine)["semantic_findings"]


def test_a_split_vote_then_a_unanimous_no_ends_it(engine, monkeypatch):
    _first(engine, monkeypatch)
    _round(engine, monkeypatch, _kid(NEW), Decider(EXITS, stated=_votes(True, False, True)))
    assert _round(engine, monkeypatch, _kid(NEW), Decider(EXITS, stated=lambda o: False)) == []
    assert f"[k1] {LOGS}" in _ended(engine), "a removed sentence's finding was kept for good"


def test_a_split_vote_the_fresh_reading_restates_is_stamped_with_the_current_text(engine, monkeypatch):
    _first(engine, monkeypatch)
    now = "part 1, now on stderr. It logs its errors. It exits 0."
    assert _round(engine, monkeypatch, _kid(now), Decider(READ, stated=_votes(False, True, False))) == [KEY]
    held = _held(engine)
    assert held["read_from"] == R._part_text("k1", now, []) and "unsettled" not in held, \
        "a split vote the fresh reading restates was left on its old text"


def test_a_false_no_the_fresh_reading_restates_keeps_its_key_and_its_witness(engine, monkeypatch):
    _first(engine, monkeypatch)
    now = "part 1, now on stderr. It logs its errors. It exits 0."
    r = Reader(READ, decide=[{"decided": ["1", "2"], "open": []}], witness=[], stated=lambda o: False)
    assert _round(engine, monkeypatch, _kid(now), r) == [KEY], "read decided, it closed with no witness"
    assert not _ended(engine), "a finding the fresh reading restates was ended"
    assert any(R.WITNESS_MARK in p for p in r.prompts), "no witness ran over a finding it carried"
    assert _held(engine)["read_from"] == R._part_text("k1", now, [])
