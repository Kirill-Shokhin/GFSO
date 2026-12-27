"""The answer to a CANCEL, and to the CONFIRM_CANCEL that settles it, names a parent's criterion as uncovered only where
no other child of the split maps it. It read the cancelled child's own mappings and never the others': on the graph of
this repository's own work (2026-12-10) a child was cancelled two minutes after it was entered, and both answers said it
«uncovers dir_decomposer» while eight live children of the same parent mapped that criterion — a repair named for a hole
that was not there. A passed child's coverage counts (CHECK-1 reads the split's mappings, §12.6); one abandoned, or
itself being cancelled, is no cover.

CONTROL: read the cancelled child's mappings alone and every test here goes red."""
from __future__ import annotations

import gfso.tools as T
from gfso.core.types import State, TaskId
from gfso.mcp.text import CONSEQUENCES
from tests.engines import _engine
from tests.support import criterion
from tests.test_known_gaps_from_live_use import REGISTER, _root


def _split(covers: dict):
    """`root` over c1 and c2, split into children mapped as `covers` says."""
    e = _engine()
    _root(e, (criterion("c2", "the other thing"),))
    out = T.decompose(e, "root", [{"task_id": k, "assignee": "worker", "covers": cs,
                                   "spec": {"description": k, "criteria": [criterion("k", "K")]}}
                                  for k, cs in covers.items()], accepted_risks=REGISTER)
    assert not T.is_refusal(out) and len(e.graph.get_active_children(TaskId("root"))) == len(covers), out
    return e


def _cancelled(e, kid: str) -> tuple:
    """(what the CANCEL says is at stake, what the CONFIRM_CANCEL says is lost) for `kid`."""
    asked = T.signal(e, kid, "CANCEL", "user", reason="the measurement refuted its premise")
    done = T.signal(e, kid, "CONFIRM_CANCEL", "worker", in_flight="nothing built")
    assert (asked["state"], done["state"]) == ("CANCELLING", "ABANDONED"), (asked, done)
    return asked.get("coverage_at_stake"), done.get("coverage_lost")


def test_one_of_nine_children_mapped_to_a_criterion_uncovers_nothing():
    e = _split({**{f"kid{i}": ["c1"] for i in range(9)}, "other": ["c2"]})
    assert _cancelled(e, "kid0") == (None, None)
    assert not [h for h in T.list_holes(e) if "c1" in str(h)], "the split has no hole, and the answer named one"
    e.stop()


def test_only_the_criterion_no_other_child_maps_is_named():
    e = _split({"kid1": ["c1", "c2"], "kid2": ["c1"]})
    for said in _cancelled(e, "kid1"):
        assert said["criteria_it_carried"] == ["c2"] and said["children_left"] == ["kid2"], said
        assert "uncovers: root/c2 · lift: map_criterion(" in CONSEQUENCES["coverage_lost"](said, {})
    e.stop()


def test_a_passed_childs_coverage_counts():
    e = _split({"kid1": ["c1"], "kid2": ["c1"], "other": ["c2"]})
    kid2 = e.graph.get_task(TaskId("kid2"))
    kid2.state = State.DONE
    e.graph.save_task(kid2)
    assert _cancelled(e, "kid1") == (None, None)
    e.stop()


def test_the_last_child_mapped_to_it_uncovers_it_once_the_others_are_abandoned():
    e = _split({"kid1": ["c1"], "kid2": ["c1"], "kid3": ["c1"], "other": ["c2"]})
    assert _cancelled(e, "kid2") == _cancelled(e, "kid1") == (None, None)
    assert [s["criteria_it_carried"] for s in _cancelled(e, "kid3")] == [["c1"], ["c1"]]
    e.stop()


def test_a_child_on_its_own_way_out_is_no_cover_for_another():
    """Two coverers cancelled before either settles: the second CANCEL is the last word before the point of no return."""
    e = _split({"kid1": ["c1"], "kid2": ["c1"], "other": ["c2"]})
    assert "coverage_at_stake" not in T.signal(e, "kid1", "CANCEL", "user", reason="dropped")
    said = T.signal(e, "kid2", "CANCEL", "user", reason="dropped")["coverage_at_stake"]
    assert said["criteria_it_carried"] == ["c1"] and said["children_left"] == ["other"], said
    e.stop()
