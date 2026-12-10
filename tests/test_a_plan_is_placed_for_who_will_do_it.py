"""A plan file's parts are estimated against the session of the executor that will do them (§3.7: a leaf lies within its
holder's κ): `plan(request)` — the user's path, no executor named — takes the one the go hands the root's
children to, as `auto_decompose` does. Unnamed before, the planner estimated against an unknown agent (critic, 2026-11-11)."""
import pytest

import gfso.tools_llm as TL
from gfso.core.types import AgentId
from tests.support import written
from gfso.config import SYSTEM
from tests.engines import HOLDER, _engine, its_plan


@pytest.fixture
def seen(monkeypatch):
    got = {}
    monkeypatch.setattr(TL._planning, "author", lambda req, model, ex, *a, **k: got.update(executor=ex) or "")
    monkeypatch.setattr(TL, "_plan_written", lambda text: {})
    monkeypatch.setattr(TL, "_PLANNING", {})
    return got


def _staffed(mode):
    e = _engine(mode)
    for a in ("exec-1", "exec-2"):
        e.workforce._executor_sessions[a] = f"claude-haiku-5-5, up to 150 turns ({a})"
    return e


def test_the_plan_is_estimated_against_the_executor_the_go_will_use(seen):
    e = _staffed(None)
    try:
        written(TL.plan, e, "sort a file")
        kid = str(e.del_at(1, e.del_at(0, AgentId(SYSTEM))))
        assert kid in ("exec-1", "exec-2") and seen["executor"] == e.workforce.executor_session(kid) != ""
    finally:
        e.stop()


def test_an_executor_named_by_the_caller_still_decides(seen):
    e = _staffed(None)
    try:
        written(TL.plan, e, "sort a file", executor="exec-2")
        assert seen["executor"] == "claude-haiku-5-5, up to 150 turns (exec-2)"
    finally:
        e.stop()






def test_held_in_its_own_chat_nobody_is_assumed(seen):
    e = _staffed(None)
    try:
        e.performs_in_chat(HOLDER)
        written(its_plan, e, "sort a file", model="claude-haiku-5-5")   # …named: a chat's own plan asks no model
        assert seen["executor"] == ""
    finally:
        e.stop()



