"""What the authoring path pays for, once: findings in hand are not searched for again, a structured answer cut at the
output limit is asked for SHORTER (the same request hits the same limit), and a carried obligation's argument is
written once however many rounds carry it (AUTO haiku coreutils, 2026-10-11/12)."""
import json
import threading
import time as _t

import pytest

import gfso.decompose as D
from gfso.adapters.llm.headless import ClaudeCodeProvider
from gfso.adapters.llm.stats import fan, readings
from gfso.adapters.llm.structured import RETRY_SHORTER, RETRY_SUFFIX
from gfso.core.types.ports import LLMProviderPort
from gfso.critic import runner as R
from tests.support import make_engine, spec
from gfso.core.types import AgentId, TaskId


def test_given_findings_skip_the_search(monkeypatch):
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    try:
        e.assign_task(TaskId("root"), spec("goal", "c1"), AgentId("user"))
        e.wait_idle()
        searched, folded = [], []
        monkeypatch.setattr(D, "search", lambda *a, **k: searched.append(1) or "found")
        monkeypatch.setattr(D, "audit_fold", lambda llm, req, state, holes, **k: folded.append(holes) or {})
        D._refine_round(e, "goal", "root", "user", object(), findings="the listed obligations")
        D._refine_round(e, "goal", "root", "user", object())
    finally:
        e.stop()
    assert searched == [1], "only the round with no findings searched"
    assert folded == ["the listed obligations", "found"]


def _llm_answering(*outs):
    llm = ClaudeCodeProvider.__new__(ClaudeCodeProvider)
    llm.calls, asked, it = [], [], iter(outs)

    def _call(system, user, **k):
        text, stop = next(it)
        asked.append(user)
        llm._book({"stop_reason": stop})
        return text
    llm._call = _call
    return llm, asked


def test_an_answer_cut_at_the_limit_is_asked_for_shorter():
    schema = {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]}
    llm, asked = _llm_answering(('```json\n{"a": "x', "max_tokens"), ('```json\n{"a": "x"}\n```', "end_turn"))
    assert llm.complete_structured("s", "u", schema) == {"a": "x"}
    assert asked[1].endswith(RETRY_SHORTER)
    llm, asked = _llm_answering(("not json", "end_turn"), ('```json\n{"a": "x"}\n```', "end_turn"))
    llm.complete_structured("s", "u", schema)
    assert RETRY_SUFFIX in asked[1] and RETRY_SHORTER not in asked[1], "an answer that was not cut is asked again as before"


def test_a_carried_obligation_says_its_argument_once(monkeypatch):
    monkeypatch.setattr(R, "parse_structured", lambda *a, **k: {"decided": []})

    class _LLM:
        def complete(self, prompt, context=""):
            return "{}"

    task = type("T", (), {"id": TaskId("root"),
                          "spec": type("S", (), {"description": "g", "criteria": ()})()})()
    rows = ({"obligation": "it sorts", "admits": "an unsorted result"},)
    for _ in range(4):
        rows = R._still_undecided(None, task, _LLM(), rows)
    assert rows[0]["admits"].count("RE-CHECKED") == 1
    assert rows[0]["admits"].endswith("an unsorted result")


def test_independent_readings_run_at_once_and_each_call_carries_its_stage():
    """Three readings of one question are independent; serially the authoring paid them back to back (~100 s, twice
    per plan). On a provider that may be called at once they overlap, and every call made is labelled with the stage."""
    class _P(LLMProviderPort):
        parallel_safe = True

        def __init__(self):
            self.calls, self.live, self.peak, self._l = [], 0, 0, threading.Lock()
            self.meet = threading.Barrier(3, timeout=30)    # …all three inside at once, however late a thread starts

        def complete(self, prompt, context=None):
            with self._l:
                self.live += 1
                self.peak = max(self.peak, self.live)
            if self.parallel_safe:
                self.meet.wait()
            else:
                _t.sleep(0.05)
            with self._l:
                self.live -= 1
                self.calls.append({"stage": None})
            return "x"

    p = _P()
    assert readings(p, 3, lambda: p.complete("q"), "undecided-obligations") == ["x"] * 3
    assert p.peak == 3
    assert [c["stage"] for c in p.calls] == ["undecided-obligations"] * 3
    p.parallel_safe = False
    p.peak = 0
    readings(p, 3, lambda: p.complete("q"), "s")
    assert p.peak == 1, "a provider that does not say so is read one at a time"


def test_a_fan_wider_than_the_sessions_bound_runs_within_it(monkeypatch):
    """A fan is as wide as what it is given — one call per criterion of a plan — and the machine and the account are
    bounded to `max_sessions`: twelve calls under a bound of three never stand more than three at once, all answered."""
    class _P(LLMProviderPort):
        parallel_safe = True

        def __init__(self):
            self.calls, self.live, self.peak, self._l = [], 0, 0, threading.Lock()

        def complete(self, prompt, context=None):
            with self._l:
                self.live += 1
                self.peak = max(self.peak, self.live)
            _t.sleep(0.02)
            with self._l:
                self.live -= 1
                self.calls.append({"stage": None})
            return prompt

    monkeypatch.setenv("GFSO_MAX_SESSIONS", "3")
    p = _P()
    assert fan(p, range(12), lambda i: p.complete(i), "s") == list(range(12))
    assert 1 < p.peak <= 3 and [c["stage"] for c in p.calls] == ["s"] * 12


def test_a_fan_inside_a_fans_item_runs_within_the_one_bound(monkeypatch):
    """Two questions asked at once, one of them a fan of its own, under a bound of two: never a third call live — each
    waits for a third to stand beside it, and none does. CONTROL: a semaphore of its own for each fan → three stand."""
    class _P(LLMProviderPort):
        parallel_safe = True

        def __init__(self):
            self.live, self._l, self.third = 0, threading.Lock(), threading.Event()

        def complete(self, prompt, context=None):
            with self._l:
                self.live += 1
                if self.live > 2:
                    self.third.set()
            self.third.wait(0.3)
            with self._l:
                self.live -= 1
            return prompt

    monkeypatch.setenv("GFSO_MAX_SESSIONS", "2")
    p = _P()
    inner = lambda: fan(p, range(4), p.complete, "s")
    assert fan(p, (lambda: p.complete("beside"), inner), lambda ask: ask(), "s") == ["beside", [0, 1, 2, 3]]
    assert not p.third.is_set()


def test_a_fan_whose_call_raises_labels_the_calls_it_made():
    class _P(LLMProviderPort):
        def __init__(self, at_once):
            self.calls, self.parallel_safe = [{"stage": "before"}], at_once

        def complete(self, prompt, context=None):
            self.calls.append({})
            if prompt:
                raise ValueError(prompt)

    for at_once in (True, False):
        p = _P(at_once)
        with pytest.raises(ValueError):
            fan(p, (0, 1), p.complete, "s")
        assert [c["stage"] for c in p.calls] == ["before", "s", "s"]
