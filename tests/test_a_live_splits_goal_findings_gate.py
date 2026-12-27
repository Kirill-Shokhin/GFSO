"""A split is admitted only over a current review with every finding answered (§11.5) — the findings of the node's own
goal reading among them, whichever door asks (§12.16: one bar for two doors to one effect). A split reviewed as it
stands does not read the goal: its reading is carried on the record, and its open obligations hold the admission as
a fresh reading's would (`runner.review_decomposition`: covered is the record's, not the round's).

RED on cda2d330: `covered` was the split's own findings only, so an open obligation of the goal carried on the record
held nothing — on the live split and on a held split read as drafted alike; the gate opened over it.

CONTROL (each red): drop the line in `review_decomposition` deriving `semantic_covered` from the record's open
obligations → the live and the draft holds; take every obligation of the reading there, closed ones too → the
none-open test's record; count answered findings in `review.open_findings` → the answer test."""
import json

import pytest

import gfso.critic.runner as R
import gfso.tools as T
from gfso.core.graph.review import UNDECIDED
from gfso.core.types import TaskId
from gfso.engine.validation import DraftUnreviewed
from tests.test_a_split_is_admitted_over_its_answered_review import (  # noqa: F401
    ROOT, Checker, _decompose, _gate_on, _kid, _review, _two, engine)

O = {"obligation": "it rolls back a failed write", "admits": "it leaves half a file"}
DONE = {"obligation": "it reads its input", "admits": "it reads nothing", "by": ["g1"]}
KEY = UNDECIDED + O["obligation"]


def _carried(e, open_=(O,), closed=()):
    """The root's goal reading on its record as a reading of the goal left it: `open_` unanswered, `closed` decided."""
    rec = json.loads(e._storage.get_critique(ROOT))
    rec["goal_reading"] = {**rec["goal_reading"], "open": list(open_), "residue": [], "background": [], "closed": list(closed)}
    rec.update(undecided_obligations=list(open_), closed=list(closed))
    e._storage.store_critique(ROOT, json.dumps(rec))


def _live(e):
    """The split reviewed as it stands: what it leaves open, and may its children start."""
    R.review_decomposition(e, ROOT, Checker())
    return e.open_l2_findings(ROOT), e.execution_admitted(ROOT)


def test_an_open_goal_finding_holds_a_live_split(engine, monkeypatch):
    _two(engine, monkeypatch)
    _carried(engine)
    left, admitted = _live(engine)
    assert KEY in left and not admitted, "the gate opened over an unanswered obligation of the node's own goal"


def test_answering_it_lifts_the_hold(engine, monkeypatch):
    _two(engine, monkeypatch)
    _carried(engine)
    _live(engine)
    T.dispute_finding(engine, "root", KEY, "the goal sets no write path", agent="user", kind="not_demanded",
                      cites="the goal")
    assert engine.open_l2_findings(ROOT) == [] and engine.execution_admitted(ROOT)
    assert _live(engine) == ([], True), "the answer did not stand over the next round of the split as it stands"
    # …and the record agrees with the gate: an answered finding holds nothing, so the page must not read «NOT COVERED»
    assert json.loads(engine._storage.get_critique(ROOT))["semantic_covered"] is True


def test_a_split_with_none_open_is_not_held_by_them(engine, monkeypatch):
    _two(engine, monkeypatch)
    _carried(engine, open_=(), closed=(DONE,))
    assert _live(engine) == ([], True)
    # …and the record says covered: the page reads `semantic_covered: false` as «the children may not start»
    assert json.loads(engine._storage.get_critique(ROOT))["semantic_covered"] is True


def test_the_held_split_is_held_by_the_same_findings(engine, monkeypatch):
    """The draft door reads the same bar: the open goal finding holds the held split, its answer lands it."""
    _two(engine, monkeypatch)
    _carried(engine)
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("3", "user"))
    _review(engine, monkeypatch, Checker())
    assert KEY in engine.open_l2_findings(ROOT, draft=True)
    T.dispute_finding(engine, "root", KEY, "the goal sets no write path", agent="user", kind="not_demanded",
                      cites="the goal", draft=True)
    assert engine.open_l2_findings(ROOT, draft=True) == []
    _decompose(engine, _kid("3", "user"))
    assert engine.graph.get_task(TaskId("k3")) is not None
