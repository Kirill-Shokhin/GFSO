"""A part's reading on a review record stamps what its obligations are decided over — the split's pool
(`review.deciders`) — by digest: the texts stand once, in the review's `read`. A split of N parts is a record of O(pool),
not O(N·pool).

RED before: each part's entry held the whole pool with its texts and pins (measured 12-10: 40 parts over a pool of 255
criteria, a 9.75 MB review record).

CONTROL: stamp `now[i]["criteria"]` with the texts in `runner._parts_undecided` → its first assertions; read a
record's stamps without `digested` in `_parts_standing` → its last."""
import json

import pytest

from gfso.core.graph.review import draft_record_key
from gfso.core.types import TaskId
from gfso.engine.validation import DraftUnreviewed
from tests.support import criterion
from tests.test_a_split_is_admitted_over_its_answered_review import (RISKS, _decompose, _review, engine,  # noqa: F401
                                                                     _gate_on)
from tests.test_l2_converges import RECHECK, Reader, _record, ob, still

N = 4


def _kids():
    return [{"task_id": f"k{n}", "assignee": "bob", "covers": ["g1", "g2"],
             "spec": {"description": f"part {n}", "accepted_risks": RISKS,
                      "criteria": [criterion(f"c{n}", f"criterion c{n} of part {n}, its distinctive words")]}}
            for n in range(N)]


def _round(e, monkeypatch, reader):
    with pytest.raises(DraftUnreviewed):
        _decompose(e, *_kids())
    _review(e, monkeypatch, reader)
    return _record(e)


def _reader():
    return Reader({"gaps": [ob("it logs its errors")]}, [still(("1", "unprobed_condition"))])


def _texts(read: dict, part: str, name: str):
    """The text and pins of `part`'s pool entry `name` (its own bare, another's `node/criterion`) in `read`."""
    n, _, c = name.rpartition("/")
    return (read["criteria"] if (n or part) == read["node"] else read["children"][n or part]["criteria"])[c]


def test_a_review_of_n_parts_holds_each_pool_criterion_once(engine, monkeypatch, _gate_on):
    rec = _round(engine, monkeypatch, _reader())
    assert len(rec["parts_obligations"]) == N
    assert not [p["part"] for p in rec["parts_obligations"] if "distinctive words" in json.dumps(p["criteria"])], (
        "a part's entry holds the pool's texts")
    flat = json.dumps(rec)
    assert all(flat.count(f"criterion c{n} of part {n}") == 1 for n in range(N)), "a pool criterion's text is copied"
    # …and a record written before, each pool entry its text and pins, reads as one stamped by digest
    store, key = engine._graph._storage, TaskId(draft_record_key(engine.drafts.held(TaskId("root"))))
    for p in rec["parts_obligations"]:
        p["criteria"] = {c: _texts(rec["read"], p["part"], c) for c in p["criteria"]}
    store.store_critique(key, json.dumps(rec))
    r = _reader()
    _round(engine, monkeypatch, r)
    assert not [p for p in r.prompts if RECHECK in p], "an unchanged pool stamped by its texts re-asked the open list"
