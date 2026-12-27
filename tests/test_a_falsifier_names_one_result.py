"""A falsifier names one result: a clause whose `admits` joins alternative outcomes («X, or Y») is not told apart — a
split giving one is split again, the retry told which falsifier joined them, and left unsplit, the finding open with its
why, if it persists; a stored record carrying one is split again before any witness reads it, and a witness over it holds
no claim. A state named by a set of words («the file is missing or empty») stays one result.

Live (2026-12-07): a split gave one clause, «The finding is lifted, or refused a lift, on a witness made before the fix
over other clauses.» The witness answered that it «does not say which of lift or refusal happened», so no pin could
refute it though the pinned test ran each outcome as its own case; three rounds of rewording the pin did not close it.
A criterion is decided by a finite predicate on ONE result (§1.3, §9): a falsifier of two outcomes is two falsifiers.

CONTROL (each red alone):
- `review._JOINS` matching nothing → every test here but the set's and the ask's;
- `_JOINS` matching any «or» → `test_a_state_named_by_a_set_is_one_result`;
- the retry not told the joined falsifier (`RETOLD[EITHER]` dropped) → `test_a_split_that_keeps_joining_…`;
- the ask without its sentence → `test_the_split_is_told_a_falsifier_names_one_result`."""
import gfso.critic.runner as R
from tests.test_a_held_finding_closes_by_a_judge_of_its_own import _decided_by
from tests.test_a_split_is_admitted_over_its_answered_review import engine, _gate_on  # noqa: F401
from tests.test_a_witness_over_repeated_falsifiers_holds_no_claim import _witnessed_unrefuted
from tests.test_l2_converges import ROOT, Reader, _record
from tests.test_the_falsifiers_a_witness_reads_are_told_apart import (HELD, KEY, Splitter, _held, _left_open, _stored,
                                                                      _witness_round)

LIVE = "The finding is lifted, or refused a lift, on a witness made before the fix over other clauses."
JOINED = [{"clause": "A finding witnessed before the fix is lifted or refused by its own rule", "admits": LIVE}]
APART = [{"clause": "A finding witnessed before the fix over other clauses is lifted",
          "admits": "The finding is lifted on a witness made before the fix over other clauses"},
         {"clause": "A claim over it is refused where the witness was over clauses told apart",
          "admits": "The finding is refused a lift on a witness made over clauses told apart"}]
#: …and what its round held it on beyond that clause, as the split tells it
HELD_ON = {"clause": "a run of it", "admits": "nothing runs it", "of": "2"}
GAPS = {"gaps": [{**HELD["gaps"][0], "clauses": JOINED}]}


def _shown_joined(r) -> list:
    return [p for p in r.prompts if R.WITNESS_MARK in p and "lifted, or refused" in p.split(R.WITNESS_MARK, 1)[1]]


def test_a_falsifier_joining_alternative_outcomes_is_not_told_apart():
    assert R._clauses_of({"clauses": JOINED}) == [], "a falsifier of two outcomes was taken as one"
    for a in ("It errors; or it hangs", "Either it exits 0 or it prints nothing", "Файл принят, или отклонён",
              "It is lifted - or refused"):
        assert R._clauses_of({"clauses": [{"clause": "c", "admits": a}]}) == [], a
    assert R._clauses_of({"clauses": APART}) == APART


def test_a_state_named_by_a_set_is_one_result():
    one = [{"clause": "It writes the report", "admits": "The report file is missing or empty"}]
    assert R._clauses_of({"clauses": one}) == one, "one failing state was split as two outcomes"


def test_the_retry_offers_a_list_of_one_state_a_way_to_stand():
    """The retry agrees with the ask: one state named by a list is kept whole, said without the stop before its «or» —
    else a list the ask told it to keep whole («missing, empty, or malformed») could never be split to the detector."""
    told = R.RETOLD[R.EITHER][1]
    assert "clause each" in told and "no comma" in told
    whole = [{"clause": "It reads the row", "admits": "A row with a missing, empty or malformed id is accepted"}]
    assert R._clauses_of({"clauses": whole}) == whole


def test_the_live_split_is_split_again_before_the_witness(engine, monkeypatch):
    _held(engine, monkeypatch, gaps=GAPS)
    r = Splitter(GAPS, [_decided_by("c1b")], answers=[JOINED, [{**c, "of": "1"} for c in APART] + [HELD_ON]])
    out, split = _witness_round(engine, monkeypatch, r)
    assert not _shown_joined(r), "the witness was shown a falsifier of two outcomes"
    assert len(split) == 2 and f"{R.RETOLD[R.EITHER][0]}: {LIVE}" in split[1], "the retry was not told what joined"
    assert out == [] and _record(engine)["closed"][0]["told"] == [*APART, {k: HELD_ON[k] for k in ("clause", "admits")}]


def test_a_split_that_keeps_joining_alternatives_leaves_the_finding_open(engine, monkeypatch):
    split = _left_open(engine, monkeypatch, [JOINED], R.EITHER)
    assert all(f"{R.RETOLD[R.EITHER][0]}: {LIVE}; {R.RETOLD[R.EITHER][1]}" in p for p in split[1:])


def test_a_stored_record_whose_falsifier_joins_alternatives_is_split_again(engine, monkeypatch):
    _held(engine, monkeypatch, gaps=GAPS, raw=True)
    assert _stored(engine)["clauses"] == JOINED
    r = Reader(GAPS, [_decided_by("c1b")])
    out, split = _witness_round(engine, monkeypatch, r)
    assert split and not _shown_joined(r), "the stored clause reached the witness unsplit"
    assert out == [] and _record(engine)["closed"][0]["told"] == [
        {"clause": f"the whole of {k}", "admits": f"it breaks {k}"} for k in (1, 2)]


def test_a_witness_over_a_joined_falsifier_holds_no_claim(engine, monkeypatch):
    _witnessed_unrefuted(engine, monkeypatch, GAPS)
    assert "claim" in engine._answer_of(ROOT, _record(engine), KEY, "decided_by", ["c1b"], None, "exec-1"), \
        "a witness that could not say which outcome a pin refuses was held against the claim"


def test_the_split_is_told_a_falsifier_names_one_result(engine, monkeypatch):
    _held(engine, monkeypatch)
    _, split = _witness_round(engine, monkeypatch, Reader(HELD, [_decided_by("c1b")]))
    assert "ONE result: alternative outcomes («X, or Y»" in split[0] and "are two clauses" in split[0]
