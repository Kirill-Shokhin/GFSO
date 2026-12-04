"""A model the system's own tool loop runs makes its move by the same `signal`, answered in the turn that called it, as a
CLI's session does (the author: «ендпоинты должны быть одинаковы в любом режиме и месте»; §10.4, §11.2, §12.16 ii).

CONTROLS: `ToolLoop` offering no `serves.tools` → nothing moves; no stop on `over()` → the command after the move runs and
a third turn is asked for; `RoundOver` not raised at its start → a turn is paid for a round the log ended; `checked` not
set → the move is held; a transcript kept past the move → the next session resumes it."""
from __future__ import annotations

from pathlib import Path

import pytest

import gfso.sessions as S
from gfso.adapters.llm.base import RoundOver
from gfso.adapters.llm.toolloop import transcript_path
from gfso.core.types import State, TaskId
from gfso.engine import unread
from tests.cli_stand import DELIVER, moves, project, revise
from tests.test_a_provider_runs_every_role_through_its_wire import provider, wire_server, _no_waits  # noqa: F401

ROOT = TaskId("root")


def _round(e, agents, llm):
    return S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)


def _told(seen) -> list:
    return [m["content"] for m in seen[-1]["body"]["messages"] if m["role"] == "tool"]


def test_its_move_is_on_the_log_and_the_round_ends_there(tmp_path, wire_server):
    url, script, seen = wire_server
    e, agents, _ = project(tmp_path)
    script += [{"tools": [("Write", {"file_path": "out.txt", "content": "G"})]},
               {"tools": [("signal", DELIVER), ("Bash", {"command": "echo late > late.txt"})]},
               {"content": "a turn nobody should ask for"}]
    out = _round(e, agents, provider(url))
    assert out["status"] == "delivered" and e.graph.get_state(ROOT) == State.VALIDATING
    assert moves(e)[0].commit and len(seen) == 2 and not unread.marks(e.graph)
    place = S._enter_workspace(e, agents, e.graph.get_task(ROOT), [e.graph.get_task(ROOT)])[0]
    assert (Path(place) / "out.txt").exists() and not (Path(place) / "late.txt").exists()
    e.stop()


def test_a_refusal_is_read_in_its_turn_and_lifted_by_the_same_session(tmp_path, wire_server):
    url, script, seen = wire_server
    e, agents, _ = project(tmp_path)
    script += [{"tools": [("signal", {"signal": "DELIVER", "result": ""})]}, {"tools": [("signal", DELIVER)]}]
    out = _round(e, agents, provider(url))
    assert out["status"] == "delivered", out
    assert '"accepted": false' in _told(seen)[0] and len(seen) == 2 and len(moves(e)) == 1
    e.stop()


def test_its_text_moves_nothing(tmp_path, wire_server):
    url, script, _ = wire_server
    e, agents, _ = project(tmp_path)
    script.append({"content": '{"status": "delivered", "summary": "s"}'})
    assert _round(e, agents, provider(url))["status"] == "unmoved" and not moves(e)
    e.stop()


def test_no_turn_is_asked_for_a_round_the_log_has_ended(tmp_path, wire_server):
    url, script, seen = wire_server
    e, agents, _ = project(tmp_path)
    task = e.graph.get_task(ROOT)
    llm = provider(url)
    llm.serves = S.SessionCalls(S.SessionPlace(e, ROOT, "exec-1", started_on=S.generation_of_task(task)))
    revise(e)
    with pytest.raises(RoundOver):
        llm.agent_round("s", "u", ("Read",), str(tmp_path), 60, None, "sid")
    assert not seen and not transcript_path(llm.execution, "sid").exists()
    e.stop()


def test_a_round_ended_by_its_turn_cap_is_not_continued_past_its_move(tmp_path, wire_server):
    url, script, _ = wire_server
    e, agents, _ = project(tmp_path)
    llm = provider(url)
    llm.serves = S.SessionCalls(S.SessionPlace(e, ROOT, "exec-1", started_on=S.generation_of_task(e.graph.get_task(ROOT))))
    script.append({"tools": [("signal", DELIVER)]})
    assert llm.agent_round("s", "u", ("Read",), str(tmp_path), 60, 1, "sid") == "" and llm.calls[-1]["ended"] == "answered"
    assert not transcript_path(llm.execution, "sid").exists() and len(moves(e)) == 1
    e.stop()


def test_a_call_it_may_not_make_is_refused_by_the_one_answer(tmp_path, wire_server):
    """Another node, another name: the system's, whoever asks."""
    url, script, seen = wire_server
    e, agents, _ = project(tmp_path)
    script += [{"tools": [("signal", {**DELIVER, "source": "user"}), ("signal", {"signal": "PASS"})]}, {"content": "end"}]
    _round(e, agents, provider(url))
    assert all('"accepted": false' in s for s in _told(seen)) and not moves(e) and not moves(e, signal="PASS")
    e.stop()
