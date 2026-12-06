"""Under AUTO the root's issuer is the system party (§10.4), and it signs the recorded verdict over the written criteria:
V is the AND of the written ones (§2.3), so nothing outside them holds the signature (DESIGN §6: `outside_holding`
removed with the validator's `outside`). The hand-over of a held auto seam to the person existed only for such finds,
and went with them: a live project's `handed:` record, written before, is history — read by nothing, crashing nothing.

CONTROL: make `project_state_bound` or `issuer_kind` read the `handed:` record again → the history test.
"""
from __future__ import annotations

import json

import pytest

import gfso.tools as T
from gfso.config import SYSTEM
from gfso.core.graph.model import generation_of_task
from gfso.core.types import Mode, State, TaskId
from gfso.validate import auto_validate
from tests.support import REGISTER, criterion, instrument_passes
from tests.test_delegate import _agents
from tests.test_the_mode_decides_who_holds_what import _engine

ROOT = TaskId("root")
ROLES = (("exec-1", "llm-executor"), ("exec-2", "llm-executor"), ("val-1", "llm-validator"))


@pytest.fixture(autouse=True)
def _no_gate(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    monkeypatch.delenv("GFSO_VALIDATE_INTERNAL", raising=False)


def _validated(tmp_path, handed: bool = False):
    """An auto root, delivered and checked by the instrument — where `handed`, with a
    hand-over record on its current generation as the removed mechanism wrote it — and the system's validation over it."""
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "root", "criteria": [criterion("g", "G holds")],
                                       "accepted_risks": REGISTER})
    e.wait_idle()
    assert str(e.graph.issuer_of(ROOT)) == SYSTEM
    T.signal(e, "root", "ACCEPT", "exec-1")
    T.signal(e, "root", "DELIVER", "exec-1", result="count written")
    e.wait_idle()
    e._graph.authorized_validators = {"val-1"}
    instrument_passes(e, ROOT, validator="val-1", tools_used={"Bash": 1})
    if handed:
        e._storage.store_setting(f"handed:{ROOT}", json.dumps({
            "generation": list(generation_of_task(e.graph.get_task(ROOT))), "rows": ["a find"], "why": "old"}))
        assert e.mover("root", "issuer") == SYSTEM, "the old record still takes the move from the system"
    out = auto_validate(e, ROOT, _agents(tmp_path, *ROLES))
    e.wait_idle()
    return e, out


@pytest.mark.parametrize("handed", [False, True], ids=["fresh", "a handed record as history"])
def test_the_system_signs_its_auto_root_over_the_written_criteria(tmp_path, handed):
    e, out = _validated(tmp_path, handed)
    assert out == "pass" and e.graph.get_state(ROOT) == State.DONE, out
    # …the goal's issuer moves still the system's, read off its issuer, the old record taking none (a second goal was
    # never built here — a project has one root — and only the mode answered SYSTEM for a node that does not exist)
    assert e.mover("root", "issuer") == SYSTEM and e.stops.paused() is None
    e.stop()
