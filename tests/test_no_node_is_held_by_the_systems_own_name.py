"""Del of a part is its issuer's to set (§10.1): under a node the person or an agent holds, the holder names any
participant — but a participant is one who executes (§10.4), and the system's own names (`SYSTEMS_OWN`: the system
party, the liveness watch) execute nothing. A node held under one would have no executor's move in any state (§12.13),
so the packet is refused where it lands, whoever issues it, under any record, a re-ASSIGN included.

CONTROL (run, red): let `validation.no_holder_refusal` answer None → every case."""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso.config import SYSTEM, WATCH
from gfso.core.types import Mode, TaskId
from tests.support import REGISTER, criterion
from tests.test_the_mode_decides_who_holds_what import _engine


def _refused(verb, *a, **kw) -> bool:
    try:
        out = verb(*a, **kw)
    except ValueError:
        return True
    return isinstance(out, dict) and bool(out.get("error") or out.get("refused"))


@pytest.mark.parametrize("name", [SYSTEM, WATCH])
@pytest.mark.parametrize("mode", [None, Mode.SOLO, Mode.SEMI])
def test_a_part_held_under_the_systems_own_name_is_refused(mode, name):
    e = _engine(mode)
    T.create_task(e, "root", {"description": "the goal", "criteria": [criterion("g")]})
    assert _refused(T.decompose, e, "root", [{"task_id": "part", "spec": {"description": "a part", "criteria": [
        criterion("p")]}, "covers": ["g"], "assignee": name}], accepted_risks=REGISTER), mode
    e.wait_idle()
    assert e.graph.get_task(TaskId("part")) is None
    T.decompose(e, "root", [{"task_id": "part", "spec": {"description": "a part", "criteria": [criterion("p")]},
                             "covers": ["g"], "assignee": "exec-1"}], accepted_risks=REGISTER)
    e.wait_idle()
    assert _refused(T.reassign, e, "part", name) and str(e.graph.get_task(TaskId("part")).assignee) == "exec-1"
    e.stop()
