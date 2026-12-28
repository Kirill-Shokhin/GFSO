"""An executor that FAILED its own delivery closed the node DONE, with a recorded verdict of PASS.

§11.2 puts a WORD in `self_validation` -- the executor's own verdict -- and §10.3 rests an internal
node's completion on it. The human door has always insisted on that word (`_self_check_verdict` raises
on anything else). The delegated door took a free string and asked a different question: is it empty.
Every non-empty answer became PASS.

Probed directly on 2026-09-05, before the fix: `FAIL` -> DONE/PASS. `the tests do not pass` -> DONE/PASS.
`checked` -> DONE/PASS. Only the empty string was refused. One field, two doors, two contracts -- and
the delegated one could hear good news only.
"""
from __future__ import annotations

import pathlib
import tempfile

import pytest

import gfso.tools as T
from gfso.core.types import Verdict
from gfso.roster import publish_the_workforce
from tests.support import handed_in, criterion, make_engine, REGISTER
from tests.test_delegate import _agents

_RISK = REGISTER


@pytest.fixture(autouse=True)
def _no_plan_gate(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def _delivered(said):
    """An INTERNAL node (Del == its parent's) delivered with `said` as its self-check."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    agents = _agents(pathlib.Path(tempfile.mkdtemp()), ("exec-1", "llm-executor"))
    publish_the_workforce(e, agents.list())
    T.create_task(e, "par", {"description": "p", "criteria": [criterion("g", "G")]}, assignee="exec-1")
    T.decompose(e, "par", [{"task_id": "kid", "spec": {"description": "w", "criteria": [criterion("k", "K")]},
                            "assignee": "exec-1", "covers": ["g"]}], accepted_risks=_RISK)
    T.signal(e, "kid", "ACCEPT", "exec-1")
    handed_in(e, "kid", "exec-1", {"status": "delivered", "summary": "did it", "self_validation": said})
    out = (e.graph.get_state("kid").name, (e.get_exec_verdict("kid") or {}).get("verdict"))
    e.stop()
    return out


def test_a_self_reported_FAIL_does_not_close_the_node():
    state, recorded = _delivered("FAIL")
    assert state != "DONE", "the executor failed its own work and the node completed anyway"
    assert recorded == Verdict.FAIL, recorded


def test_a_self_reported_PASS_still_closes_it():
    """The control. §10.3 is why this path exists at all: without it a subtree delegated to one
    role deadlocks, nothing independent fires (correctly) and nothing signs."""
    assert _delivered("PASS") == ("DONE", Verdict.PASS)


@pytest.mark.parametrize("said", ["PASS - all green", "the tests do not pass", "checked", "looks fine", ""])
def test_prose_decides_nothing_and_nothing_is_guessed(said):
    """⊥ is not a pass (§2.3), and it is not a fail either: prose is refused in the call, where its session says the word
    instead; with none the node waits for its issuer. Nothing here reads intent out of prose."""
    state, recorded = _delivered(said)
    assert (state, recorded) == ("EXECUTING" if said else "VALIDATING", None), (said, state, recorded)
