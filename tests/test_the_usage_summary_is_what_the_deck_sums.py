"""The run's sum the page's deck draws — money by kind of session, booked and unpriced counts, the time the work ran —
answered by `usage(summary=true)` from the records the page reads, by the page's own rule (`gfso/web/js/run.js`).

The deck pulled the whole ledger and the narration (976 KB + 1.2 MB, ~3 s on a real project) to sum a handful of
numbers (ui stream, 2026-12-08). The figures below are worked by hand from run.js: a session is a ledger row with a node
and a duration, an attempt moved to the next credential none; an executor's rounds booked in one second are one chain,
laid end to end back from its booking with the time since its spawn line shared among them; the run's time is every
session and log entry merged where no gap over 20 min parts them.

CONTROL: drop the spawn line's share (`gap = 0` in `run_sum._spans`) and the first stretch reads 115 s, not 125 s.
"""
import json
import time
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from gfso import tools as T, tools_llm as TL
from gfso.api.server import create_app
from gfso.core.types import Signal, TaskId
from gfso.engine.audit import AuditEntry
from gfso.inflight import flight, in_flight
from tests.support import REGISTER, criterion, make_engine

B = datetime.now().replace(microsecond=0) - timedelta(hours=10)


def _at(s: float) -> float:
    return (B + timedelta(seconds=s)).timestamp()


def _ms(t: datetime) -> float:
    """A moment as the page reads it: `Date.parse` keeps whole milliseconds."""
    return t.replace(microsecond=t.microsecond // 1000 * 1000).timestamp()


def _logged(e, node: str, s: float) -> None:
    e._audit.record(AuditEntry(timestamp=B + timedelta(seconds=s), task_id=TaskId(node), signal=Signal.DELIVER,
                               old_state=None, new_state=None, effects=(), rejected=True))


@pytest.fixture
def project():
    """root -> {a, b}; two sessions of work ten and eight hours ago: a's executor (two rounds booked together after its
    spawn line) and its unpriced validation; then b's resumed executor round. Beside them a call on no node and an
    attempt moved to the next credential, which the deck counts in neither money nor time."""
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "root", "criteria": [criterion("g", "G")]}, assignee="user")
    T.decompose(e, "root", [{"task_id": k, "spec": {"description": k, "criteria": [criterion("k" + k, k.upper())]},
                             "assignee": "worker", "covers": ["g"]} for k in ("a", "b")], accepted_risks=REGISTER)
    e.wait_idle()
    made = {k: [_ms(x.timestamp) for x in e.audit_log() if k is None or str(x.task_id) == k] for k in (None, "a")}
    e._storage.log_pipeline(str(B), "delegate", "a: executor worker spawned in its place")
    e.record_llm_usage("executor", [
        {"at": _at(60), "duration_ms": 30_000, "cost_usd": 0.10, "input_tokens": 100, "output_tokens": 10},
        {"at": _at(60), "duration_ms": 20_000, "cost_usd": 0.20, "input_tokens": 50, "output_tokens": 5}], TaskId("a"))
    e.record_llm_usage("validator", [{"at": _at(120), "duration_ms": 40_000, "cost_usd": None}], TaskId("a"))
    _logged(e, "a", 125)
    e.record_llm_usage("executor", [{"at": _at(7300), "duration_ms": 100_000, "cost_usd": 0.30, "resumed": True},
                                    {"at": _at(7300), "duration_ms": 5_000, "cost_usd": 5.0, "ended": "moved"}], TaskId("b"))
    e.record_llm_usage("decomposer", [{"at": _at(7000), "duration_ms": 1_000, "cost_usd": 1.0}])
    _logged(e, "b", 7310)
    yield e, {k: max(v) - min(v) for k, v in made.items()}, min(made[None])
    e.stop()


def test_the_summary_is_the_decks_sum_in_a_few_hundred_bytes(project):
    e, made, first = project
    out = TL.TOOLS["usage"](e, summary=True)
    # a's chain: booked at 60 s, 50 s of rounds, spawned at 0 → 5 s shared to each: [0, 35] and [35, 60]; its validation
    # [80, 120]; the log at 125 → 125 s. b's round [7200, 7300], the log at 7310 → 110 s. The graph made now: its own,
    # and the latest moment.
    assert out == {"spent": 0.6, "booked": 4, "unpriced": 1, "worked_s": round(235 + made[None], 3), "worked_from": None,
                   "last_at": round(first + made[None], 3),
                   "by_kind": {"exec": {"calls": 2, "procs": 3, "cost": 0.6, "unpriced": 0, "tokens": 165, "busy": 150_000},
                               "val": {"calls": 1, "procs": 1, "cost": 0.0, "unpriced": 1, "tokens": None, "busy": 40_000}}}
    assert len(json.dumps(out)) < 1024
    with TestClient(create_app(e)) as c:
        assert {k: v for k, v in c.post("/api/run/usage", json={"summary": True}).json().items() if k != "project"} == out
        assert "spent" not in c.get("/api/usage?summary=1").json()     # …one door: the old GET keeps its own answer


def test_a_parts_summary_is_its_own_sessions_only(project):
    e, made, _ = project
    out = TL.TOOLS["usage"](e, summary=True, root_id="a")
    assert (out["spent"], out["booked"], out["unpriced"], set(out["by_kind"])) == (0.3, 3, 1, {"exec", "val"})
    assert out["worked_s"] == round(125 + made["a"], 3)
    assert "error" in TL.TOOLS["usage"](e, summary=True, root_id="nowhere")


def test_a_session_running_now_runs_the_clock(project):
    """A process in flight is a session open until now: the time worked counts from a moment that does not move, and a
    part it does not run in is not running."""
    e, _, first = project
    with flight("delegated_execution", e, "b"):
        out = TL.TOOLS["usage"](e, summary=True)
        since = in_flight()[0]["since"]       # …kept to a tenth of a second: it may stand before the graph was made
        assert abs(out["worked_from"] - (min(first, since) - 235)) < 0.01 and out["worked_s"] >= 235
        assert out["worked_from"] < time.time() and TL.TOOLS["usage"](e, summary=True, root_id="a")["worked_from"] is None
