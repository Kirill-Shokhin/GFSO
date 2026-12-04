"""A command the system refused to run beside the agent stops neither the project nor a later hand-in (the author: «ну
пытался агент на месте запустить и ичто? система же не дает этого как раз»); an agent that cannot work reports BLOCK.

CONTROL: read a `beside` line of the record as a refusal of the session (`headless._refusal`) and each is red."""
from __future__ import annotations

import pytest

import gfso.sessions as S
from gfso.adapters import shell
from gfso.core.types import TaskId
from tests.cli_stand import DELIVER, moves, project, ran, recorded, stand  # noqa: F401 — a fixture

ROOT = TaskId("root")
BESIDE = {"seq": 1, "run": "c", "beside": shell.REFUSED}
COMMAND = {"seq": 2, "run": "c", "argv": ["-c", "make"]}


def _refused_bash(cli):
    yield from cli.events(
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "r1", "name": "Bash",
                                                       "input": {"command": "make"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "r1", "content": shell.REFUSED,
                                                  "is_error": True}]}})


@pytest.mark.parametrize("record, works", [([BESIDE], False), ([BESIDE, COMMAND], True), ([COMMAND, BESIDE], True)])
@pytest.mark.parametrize("call", [DELIVER, {"signal": "BLOCK", "reason": "my shell does not run"}])
def test_the_hand_in_after_a_refused_command_is_accepted_and_the_project_runs(tmp_path, stand, monkeypatch, record, works,
                                                                               call):
    llm, started, state = stand
    recorded(monkeypatch, record)
    e, agents, _ = project(tmp_path)

    def model(cli):
        yield from _refused_bash(cli)
        if works:
            yield from ran(cli)
        out = yield from cli.call(call)
        assert out["accepted"] is True, out
        yield from cli.result("done")
    state["script"] = model
    out = S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)
    assert out["status"] in ("delivered", "blocked") and "untrusted" not in out, out
    assert len(moves(e, signal=call["signal"])) == 1 and e.stops.paused() is None
    assert llm.calls[-1]["ended"] == "answered", llm.calls[-1]
    e.stop()


def test_the_attempt_stays_on_the_record(monkeypatch):
    """Refused, and said so: the listener's line is the record's, as before."""
    assert "--beside" in shell.GUARD and "exit 126" in shell.GUARD
