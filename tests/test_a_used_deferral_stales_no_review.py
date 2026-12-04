"""A parent's Level-2 review reads each child's declared deferral (`review_read`). When the deferred split was made, the
child's own split re-recorded its session fit with no `after`, the parent's read moved, and its review went stale though
its split had not changed — every plan using `split_after` paid one review of the parent per deferred split landed, a
system-reviewed plan file's included (critic over 242791d8)."""
from __future__ import annotations

import pytest


from gfso import tools_llm as TL
from gfso.core.graph.mutations import review_current
from gfso.core.graph.review import read_stamp
from gfso.core.types import TaskId
from gfso.decompose import artifact as A
from gfso.decompose.build import _record_the_session_fit
from tests.support import splits_before_the_draft_gate
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from tests.test_the_mode_decides_who_holds_what import _engine, _goal


@pytest.fixture(autouse=True)
def _gate_on(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")


def _deferred_go(monkeypatch):
    e = _engine()
    with monkeypatch.context() as m:      # …the graph it lands in, made as before the gate: not this file's subject
        splits_before_the_draft_gate(m)
        _goal(e)
    p = _plan()
    p["subtasks"][1].update({"fits_one_session": False,
                             "split_after": {"after": ["core"], "why": "io's split depends on how core counts"}})
    # …a review as `plan` writes one (`planning._REVIEW_KEYS`): its verdict with it — one with none is no verdict, and
    # the go answers only what was named to the person, never a silence
    text = A.render(GOAL, p, {"by": "m", "gate_passed": True, "semantic_covered": True})
    TL._planning.mark_reviewed(text)
    TL.auto_decompose(e, plan=text, root_id="kid")
    return e, e.graph


def test_the_deferred_split_landing_leaves_its_parents_review_standing(monkeypatch):
    e, g = _deferred_go(monkeypatch)
    kid = g.get_task(TaskId("kid"))
    before = read_stamp(g, kid)
    assert review_current(g, kid), "the plan lands on its file's review"
    # …the record the build writes when io's own split is made (`build._record_the_session_fit`, its whole)
    _record_the_session_fit(e, {"whole_volume": "~900", "whole_fits_one_session": False, "subtasks": []},
                            TaskId("kid.io"), lambda c: c)
    assert read_stamp(g, g.get_task(TaskId("kid"))) == before, "the parent's read moved on a used deferral"
    assert review_current(g, g.get_task(TaskId("kid")))


def test_the_parents_plan_clearing_the_deferral_still_moves_its_read(monkeypatch):
    e, g = _deferred_go(monkeypatch)
    before = read_stamp(g, g.get_task(TaskId("kid")))
    e.record_session_fit(TaskId("kid.io"), "~80 lines", True)          # …the parent's plan listing io, no deferral now
    assert read_stamp(g, g.get_task(TaskId("kid"))) != before
