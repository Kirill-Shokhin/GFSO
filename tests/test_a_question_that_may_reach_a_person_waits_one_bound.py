"""A dispute, a block and a lapsed node's decision may reach a person whoever holds the node, so each visit has one
bound at every node: CHALLENGED and BLOCKED 180 days, ESCALATED 30 (§12.2 fixes no numbers; the project's own win).

Under the server's day a machine issuer's node was closed before the person its question had to reach came back, and
the bound changed under a wait when its holder did.

CONTROLS: drop `CLIMBING_STATES` from `project_state_bound` — the every-node and the one-visit tests go red; read the
server's bound for them — the server's-variable test goes red; put the project's setting behind them — the project's."""
import dataclasses
from datetime import datetime

import pytest

from gfso import tools as T
from gfso.core.types import AgentId, State, TaskId
from gfso.engine.loop import state_bound_left
from tests.engines import old_record
from tests.support import REGISTER, criterion, make_engine

DAY = 86_400
WANT = {"CHALLENGED": 180 * DAY, "BLOCKED": 180 * DAY, "ESCALATED": 30 * DAY}


@pytest.fixture(autouse=True)
def _a_roster_of_its_own(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))


def _tree(mode):
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    e.workforce.publish_executor_pool({"exec-1": "p", "exec-2": "p"})
    T.create_task(e, "root", {"description": "g", "criteria": [criterion("g", "G")]},
                  "exec-1" if mode == "auto" else None)        # …a machine's goal under AUTO's go, else the person's
    T.TOOLS["decompose"](e, "root", [{"task_id": "kid", "covers": ["g"], "spec": {
        "description": "kid", "criteria": [criterion("k", "K")]}}], accepted_risks=REGISTER)
    e.wait_idle()
    return e


def _left(e, tid, state):
    """The bound the monitor reads for `tid` were it in `state` now."""
    now = datetime.now()
    t = dataclasses.replace(e.graph.get_task(TaskId(tid)), state=State[state], state_entered_at=now)
    return state_bound_left(t, now.timestamp(), e.graph)


@pytest.mark.parametrize("mode", ["solo", "semi", "auto"])
@pytest.mark.parametrize("tid", ["root", "kid"])
def test_every_node_in_every_mode_waits_the_same(mode, tid):
    e = _tree(mode)
    try:
        assert {s: _left(e, tid, s) for s in WANT} == WANT
    finally:
        e.stop()


def test_the_bound_does_not_switch_inside_a_visit():
    """AUTO's part, its mode switched to SEMI and back under the wait: who answers changes, the bound does not."""
    e = _tree("auto")
    try:
        seen = []
        for mode in ("auto", "semi", "auto"):
            old_record(e, mode)
            seen.append(_left(e, "kid", "BLOCKED"))
        assert seen == [180 * DAY] * 3
    finally:
        e.stop()


def test_the_servers_variable_moves_none_of_them(monkeypatch):
    for s in WANT:
        monkeypatch.setenv(f"GFSO_BOUND_{s}", "60")
    e = _tree("auto")
    try:
        assert {s: _left(e, "kid", s) for s in WANT} == WANT
    finally:
        e.stop()


def test_the_projects_own_bound_wins():
    e = _tree("auto")
    try:
        e.graph.store_setting("bounds", '{"BLOCKED": 600}')
        assert _left(e, "kid", "BLOCKED") == 600 and _left(e, "kid", "ESCALATED") == 30 * DAY
    finally:
        e.stop()


def test_the_other_waits_of_a_machine_keep_the_servers():
    e = _tree("auto")
    try:
        assert [_left(e, "kid", s) for s in ("OFFERED", "VALIDATING", "CANCELLING")] == [DAY, 3600, 120]
    finally:
        e.stop()
