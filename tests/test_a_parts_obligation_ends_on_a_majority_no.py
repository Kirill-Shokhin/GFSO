"""A part's finding whose text moved is settled by the question of that text and the part's fresh reading together.

Asked whether a part's rewritten text still states a finding (`_still_stated`), three readings decide it as they decide
a goal's. Where most of them say «no» and the part's fresh reading — read anyway, its text having moved — does not
restate it, it ends, listed with how many readings said so. Only a unanimous «yes» stamps it with the new text. Where
most say «yes», or the fresh reading restates it, it stands: restated, on the current text; else on its own stamp,
asked again next round, its unsettled rounds counted and named on the review from the second. One «yes» of three
restamping it, a finding whose sentence was removed was kept for good (removed sentences read F,F,T and T,F,T by a real
model); one «yes» of three holding it open, the same finding gated a held split re-sent with the sentence removed, with
no lift its sender had: the sentence gone, `not_demanded` the person's, and a `decided_by` witness finding no pin
refusing a falsifier of a sentence that is gone (§12.16 (ii); dev graph, 2026-12-08). The fresh reading is the net under
a «no» too: one it restates stays under its key with what it carried, so the witness still runs over it; ended and
returned as a new finding, a deciding call that read it decided closed it with no witness (critic's probe over
f6cdfd10).

CONTROL (`runner._still_stated`, `_carried`, `_stamped`): unanimity for «no» (`2 * no > len` → `no == len`) → the
majority-no test; one «yes» enough (`all` → `any` for True) → the majority-yes and second-round tests; a split vote
never sent to the fresh reading (`again` dropped) → the restated test; a split vote stamped with the new text → the
majority-yes test; no unsettled round counted → the second-round test; a «no» the fresh reading restates ended
(`_asked_of_its_text` without `_restated`) or dropped (`_carried` without `again`) → the false-no test."""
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


def test_a_majority_no_the_fresh_reading_does_not_restate_ends_it(engine, monkeypatch):
    _first(engine, monkeypatch)
    assert _round(engine, monkeypatch, _kid(NEW), Decider(EXITS, stated=_votes(False, False, True))) == [], \
        "one «yes» of three held a removed sentence's finding open"
    assert _ended(engine) == {f"[k1] {LOGS}": "its text no longer states it: 2 of 3 readings and the fresh reading"}


def test_a_majority_yes_keeps_its_old_stamp_and_is_asked_again(engine, monkeypatch):
    _first(engine, monkeypatch)
    assert _round(engine, monkeypatch, _kid(NEW), Decider(EXITS, stated=_votes(True, False, True))) == [KEY]
    held = _held(engine)
    assert held["read_from"] == R._part_text("k1", OLD, []), "two «yes» of three moved it onto the new text"
    assert held["unsettled"] == 1 and not _ended(engine)


def test_a_second_split_round_asks_it_again_and_names_it(engine, monkeypatch):
    _first(engine, monkeypatch)
    _round(engine, monkeypatch, _kid(NEW), Decider(EXITS, stated=_votes(True, True, False)))
    r = Decider(EXITS, stated=_votes(True, False, True))
    assert _round(engine, monkeypatch, _kid(NEW), r) == [KEY]
    assert len(_asked(r)) == 3, "a finding left on its old text was not asked again"
    assert _held(engine)["unsettled"] == 2 and _held(engine)["read_from"] == R._part_text("k1", OLD, [])
    assert (f"[asked again — the readings split 2 rounds on whether the text it was read from still states it; it ends "
            f"where most readings say no and the fresh reading does not restate it] [k1] {LOGS}") in _record(engine)["semantic_findings"]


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
