"""A model call the system makes for a check is bounded on the time this process ran, and one its bound ended says so.

Measured 2026-12-08 (Kernel-Power 507): an L2 checker's call spanned a 3361 s Modern Standby, was ended 3 s after the wake
with 0 tokens, and was summarised «no checker verdict · checker done · this call 3366s», its stored cause «the checker
gave no reply that could be read» — the cap had been spent by the sleep, and no line named the bound. A machine's wait
ages only on the time the system ran it (§12.13, `model.visit_age`); a call's cap is such a wait, so every cap reads
`clock.awake`: the time the system ran by the project clock's own rule (`model.nobody_ran`).
CONTROLS: `Running` counting a step nobody ran, or by a threshold of its own; `_Cap`'s timer firing without reading
the clock again; `stat_line` reading every call of a reused llm; `_not_measured` or the validator's record without `what_cut`, a cap counted no refusal, a pass reading an earlier one's calls; a wire wait the
wall ended taken as the cap's → a test here fails."""
from __future__ import annotations

import socket
import sys
import threading
import time
import types

import gfso.core.graph.model as M
from gfso.adapters import clock
from gfso.adapters.children import run_printing
from gfso.adapters.execution import LocalExecution
from gfso.adapters.llm import headless as H
from gfso.adapters.llm.chat import ChatProvider, OpenAIWire
from gfso.adapters.llm.stats import TIMED_OUT, stat_line
from gfso.core.types import TaskId
from gfso.critic.runner import _not_measured
import gfso.validate as VAL
from tests.support import held_awake, hold_a_credential, until
from tests.test_validate_result import _delivered_node, _eng

SILENT = [sys.executable, "-c", "import time; time.sleep(60)"]
CAPPED = {"stop_reason": TIMED_OUT, "ended": TIMED_OUT, "cap_s": 900, "duration_ms": 3366000}
ANSWERED = {"stop_reason": "end_turn", "ended": "answered", "duration_ms": 5000, "output_tokens": 400}


class _Ends:
    def __init__(self):
        self.ended = threading.Event()

    def end(self, proc):
        self.ended.set()


# ── the clock: the time the system ran, by the one rule (`model.nobody_ran`) ──────────────────────────────────────


def test_a_frozen_stretch_is_no_running_time():
    """The base clock jumps 3361 s between two ticks — the process frozen through a standby —: none of it is counted;
    the steps it ran in it counts whole, a slow tick's included. Driven by the real ticker over an injected base."""
    base = [0.0]
    run = clock.Running(base=lambda: base[0], tick=0.02)
    try:
        for step in (0.5, 0.5, 100.0, 0.5):           # …a tick late by 100 s is still a tick (`NO_TICK_S`)
            base[0] += step
            time.sleep(0.06)
        assert abs(run() - 101.5) < 1e-9, run()
        base[0] += 3361                               # …frozen: nothing read the clock until the wake
        time.sleep(0.1)
        assert abs(run() - 101.5) < 1e-9, run()
    finally:
        run.stop()


def test_the_caps_clock_and_the_projects_read_one_rule(monkeypatch):
    """What the project's clock calls time nobody ran (`NO_TICK_S`) is what a cap's clock calls so: one rule, moved in
    one place."""
    monkeypatch.setattr(M, "NO_TICK_S", 2.0)
    base = [0.0]
    run = clock.Running(base=lambda: base[0], tick=None)
    base[0] += 3.0
    assert run() == 0.0 and M.nobody_ran(3.0)
    base[0] += 1.5
    assert run() == 1.5 and not M.nobody_ran(1.5)


def test_the_running_clock_is_the_wall_where_nothing_freezes():
    """On this machine, unfrozen: the clock every cap reads runs as the wall does."""
    a, w = clock.awake(), time.monotonic()
    time.sleep(2)
    ran, wall = clock.awake() - a, time.monotonic() - w
    assert abs(ran - wall) < 0.2, (ran, wall)


def test_a_sleep_of_the_machine_spends_no_cap(monkeypatch):
    """The wall passes while the process does not run (running time held): the cap does not fire; the running time it
    was given passes: it does."""
    at, ends = held_awake(monkeypatch), _Ends()
    cap = H._Cap(ends, None, time.monotonic(), 1)
    try:
        assert not ends.ended.wait(2.5), "a cap fired over time the process did not run"
        assert not cap.fired
        at[0] += 1                                   # …the process runs the cap's one second
        assert until(lambda: ends.ended.is_set(), within=10), "the cap did not fire over the running time it was given"
        assert cap.fired
    finally:
        cap.cancel()


def test_a_commands_wait_the_wall_ended_is_waited_anew(monkeypatch):
    """A check's command bounded at 1 s runs 3 s of wall while the process runs none (a standby): its bound is not
    spent, so it is waited out, not ended."""
    held_awake(monkeypatch)
    r = run_printing([sys.executable, "-c", "import time; time.sleep(3); print('ran')"], timeout=1)
    assert r.returncode == 0 and "ran" in r.stdout, r


# ── a call its cap ended says which bound, wherever it is read ─────────────────────────────────────────────────


def test_a_call_its_cap_ended_names_the_bound(monkeypatch, tmp_path):
    """A silent child at a 2 s cap: its record says the cap ended it, and the line every door prints says which."""
    hold_a_credential(monkeypatch, tmp_path)
    started = LocalExecution.popen
    monkeypatch.setattr(LocalExecution, "popen", lambda self, args, **kw: started(self, SILENT, **kw))
    llm = H.ClaudeCodeProvider(timeout=2)
    llm._cmd = "claude"
    assert llm.complete("anything") == ""
    rec = llm.calls[-1]
    assert rec["stop_reason"] == TIMED_OUT and rec["cap_s"] == 2, rec
    assert stat_line(llm).startswith("bound hit: 2 s cap"), stat_line(llm)


def test_a_capped_call_is_named_among_the_readings_own_calls():
    """Among the calls of the reading a line reports (`since`), whichever was capped; a later stage of a reused llm,
    reporting its own call, is not said to have hit an earlier stage's bound."""
    llm = types.SimpleNamespace(calls=[dict(CAPPED), dict(ANSWERED)])
    assert stat_line(llm, since=0).startswith("bound hit: 900 s cap"), stat_line(llm, since=0)
    assert stat_line(llm).startswith("done"), stat_line(llm)
    assert stat_line(llm, since=1).startswith("done"), stat_line(llm, since=1)


def test_the_stored_review_names_the_bound():
    """A review round its checker's cap ended keeps that as its cause: `get_review` reads it there."""
    llm = types.SimpleNamespace(calls=[dict(CAPPED)])
    said = _not_measured({}, types.SimpleNamespace(semantic_findings=None), llm, 0)
    assert said["cause"] == "bound hit: 900 s cap", said


class _CappedValidator:
    """A validator whose run its cap ended — as the CLI books one (`torn` False) or an API wire's loop (`torn` True)."""
    def __init__(self, torn: bool):
        self.calls, self._torn = [], torn

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        self.calls.append({"duration_ms": 3600000, "stop_reason": TIMED_OUT, "cap_s": 3600, "transport_torn": self._torn,
                           "ended": "cut" if self._torn else TIMED_OUT})
        return ""

    def tag_last(self, stage):
        self.calls[-1]["stage"] = stage


def test_a_validator_its_cap_ended_names_the_bound_and_counts_as_any_run():
    """Its kept record names the bound, and it counts toward the one re-ask as any run that decided nothing: the third
    ask is refused, no model run — uncounted, a capped validator was asked again every hour until VALIDATING's bound."""
    for torn in (False, True):
        e = _eng()
        _delivered_node(e)
        llm = _CappedValidator(torn)
        for _ in range(2):
            out = VAL.validate_result(e, "n1", _llm=llm)
            assert out["verdict"] is None and out["verdict_defects"].startswith("bound hit: 3600 s cap"), out
        rec = e.refused_report_for_this_delivery(TaskId("n1"))
        assert rec["defects"].startswith("bound hit: 3600 s cap") and rec["refusals"] == 2, rec
        VAL.validate_result(e, "n1", _llm=llm)
        assert len(llm.calls) == 2, "a third run was asked of a delivery whose two asks were spent"
        e.stop()


def test_a_scope_pass_reads_only_its_own_calls():
    """One llm carries every pass of a scope: a pass whose report did not parse is told by its own calls, never by an
    earlier pass's capped one."""
    e = _eng()
    _delivered_node(e)
    llm = _CappedValidator(False)
    llm.calls.append(dict(CAPPED))                    # …an earlier pass's call, its cap hit
    llm.run_agent = lambda *a, **k: (llm.calls.append(dict(ANSWERED)), "no report here")[1]
    out = VAL.validate_result(e, "n1", _llm=llm)
    assert out["verdict"] is None and not out["verdict_defects"].startswith("bound hit"), out
    e.stop()


def _wire(monkeypatch, post, timeout=600):
    monkeypatch.setattr(OpenAIWire, "_post", post)
    return ChatProvider(OpenAIWire("http://127.0.0.1:9", "m", context_window=8000), "m", timeout=timeout)


def test_a_wire_wait_the_wall_ended_is_asked_again_for_what_is_left(monkeypatch):
    """A socket's wait is the wall's: a standby in it ends it at the wake with the running cap barely spent. The turn is
    asked again for what is left, and the call is no cap's."""
    held_awake(monkeypatch)                           # …the process runs no time: a standby
    asked = []

    def post(self, body, timeout):
        asked.append(timeout)
        if len(asked) == 1:
            raise socket.timeout("timed out")
        return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {}}
    llm = _wire(monkeypatch, post)
    assert llm.complete("u") == "ok" and len(asked) == 2 and asked[1] == 600, asked
    assert llm.calls[-1]["stop_reason"] != TIMED_OUT and "cap_s" not in llm.calls[-1], llm.calls[-1]


def test_a_wire_wait_the_running_clock_spent_is_the_caps(monkeypatch, tmp_path):
    """Its wait run out on the running clock — the cap spent —: the call is the cap's, in an agent's run and in a
    one-shot alike, and its line names the bound."""
    at = held_awake(monkeypatch)

    def post(self, body, timeout):
        at[0] += timeout                              # …the process ran the whole wait
        raise socket.timeout("timed out")
    llm = _wire(monkeypatch, post, timeout=2)
    llm.run_agent("s", "u", ("Read",), cwd=str(tmp_path), timeout=2)
    llm.complete("u")
    for rec in llm.calls:
        assert rec["stop_reason"] == TIMED_OUT and rec["cap_s"] == 2, rec
    assert stat_line(llm).startswith("bound hit: 2 s cap"), stat_line(llm)
