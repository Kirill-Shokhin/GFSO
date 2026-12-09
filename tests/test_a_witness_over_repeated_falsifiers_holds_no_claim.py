"""A witness over repeated falsifiers holds no claim: a stored witness whose clauses repeat a falsifier counts as no
witness — a claim naming the finding's criteria is kept as a claim, and the next review splits the finding again and
runs the witness over clauses told apart.

A record witnessed before the split was guarded (dir_operational/fx_exts, 2026-12-07: five clauses read «Not scored»)
named its pins `unrefuted_by`; held against the machine's `decided_by`, it refused the claim, and the draft unchanged,
no review ran the witness again — no truthful lift (§12.16 (ii)).

CONTROL (each red alone):
- `review.unrefuted_by` reading the record's names whatever its clauses → the claim and the lift tests;
- `_parts_standing` asking nothing over a claimed finding → the lift test;
- the record's clauses told apart → refused as before (`test_a_witness_over_clauses_told_apart_still_refuses`)."""
import pytest

import gfso.critic.runner as R
import gfso.tools as T
from gfso.core.graph.review import finding_pool
from tests.test_a_held_finding_closes_by_a_judge_of_its_own import GROWN, _decided_by
from tests.test_a_split_is_admitted_over_its_answered_review import engine, _gate_on  # noqa: F401
from tests.test_l2_converges import CLAUSES, ROOT, WITNESS, Reader, _kid, _record, _review, _round, still
from tests.test_the_falsifiers_a_witness_reads_are_told_apart import HELD, KEY, SAME, _stored, told

TOLD = {"gaps": [{**HELD["gaps"][0], "clauses": SAME[1:]}]}


def _witnessed_unrefuted(engine, monkeypatch, gaps=HELD):
    """The finding held, then witnessed with no pin refusing — its clauses kept as `gaps` gave them, told apart or not."""
    with monkeypatch.context() as m:
        m.setattr(R, "_clauses_of", R._said)
        assert _round(engine, monkeypatch, _kid(), Reader(gaps, [still(("1", "unprobed_condition"))])) == [KEY]
        assert _round(engine, monkeypatch, _kid(*GROWN), Reader(gaps, [_decided_by("c1b")], witness=[])) == [KEY]
    g = _stored(engine)
    assert g["unrefuted_by"] == ["c1", "c1b", "g1", "g2"] and g["clauses"] == gaps["gaps"][0]["clauses"]
    return g


def test_a_machine_claim_over_a_witness_of_repeated_falsifiers_is_kept(engine, monkeypatch):
    _witnessed_unrefuted(engine, monkeypatch)
    assert "claim" in engine._answer_of(ROOT, _record(engine), KEY, "decided_by", ["c1b"], None, "exec-1"), \
        "a witness over one falsifier repeated was held against the claim"


def test_the_next_review_splits_the_claimed_finding_and_witnesses_it(engine, monkeypatch):
    before = {c["admits"] for c in _witnessed_unrefuted(engine, monkeypatch)["clauses"]}
    assert T.dispute_finding(engine, "root", KEY, "c1b scores each check", agent="user", kind="decided_by",
                             decided_by=["c1b"], draft=True).get("claimed") == KEY
    r = Reader(HELD, [still(("1", "unprobed_condition"))])
    _review(engine, monkeypatch, r)
    shown = [p.split(WITNESS, 1)[1] for p in r.prompts if WITNESS in p]
    assert [p for p in r.prompts if CLAUSES in p], "the finding was not split again"
    assert shown and all(told([ln.split(". ", 1)[1] for ln in s.splitlines() if ln[:1].isdigit()]) for s in shown)
    assert engine.open_l2_findings(ROOT, draft=True) == [], "the claim was never heard"
    closed = _record(engine)["closed"][0]
    assert closed["claimed_by"] == "owner"
    # …lifted on this round's witness alone: the clauses it closed over are the falsifiers that witness was shown
    ran = {ln.split(". ", 1)[1] for s in shown for ln in s.splitlines() if ln[:1].isdigit()}
    closed_over = {w["admits"] for w in closed["witness"]}
    assert closed_over <= ran and not closed_over & before, "lifted on a witness other than this round's"


def test_a_witness_over_clauses_told_apart_still_refuses(engine, monkeypatch):
    _witnessed_unrefuted(engine, monkeypatch, TOLD)
    with pytest.raises(ValueError, match="a machine does not hold its claim against it"):
        engine._answer_of(ROOT, _record(engine), KEY, "decided_by", ["c1b"], None, "exec-1",
                          pool=finding_pool(_record(engine), KEY)[1])
