"""When no model ran, the line says what the tool OBSERVED — and nothing was asked, so nothing is counted.

On 2026-09-05 three paid runs died having spent both of their attempts on a validator that never reached a model at all
-- a roster leftover whose registered directory held none of the delivery -- each announced with a cause reconstructed
from a cost of zero. The line the reader gets is the tool's `error`; and by the one ⊥ rule a run that reached no model
is «not started» (`validate.after_no_verdict`): waited out, counted against no re-ask.
"""
from __future__ import annotations

import gfso.tools as T
from tests.support import criterion, make_engine, REGISTER
from tests.test_delegate import _agents
import gfso.validate as VAL

_RISK = REGISTER


def _a_delivery(e):
    T.create_task(e, "par", {"description": "parent",
                             "criteria": [criterion("g", "G")],
                             "accepted_risks": _RISK}, assignee="a-human")
    T.decompose(e, "par", [{"task_id": "kid", "spec": {"description": "the work",
                             "criteria": [criterion("k", "K")]}, "assignee": "exec-1", "covers": ["g"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "exec-1")
    T.signal(e, "kid", "DELIVER", "exec-1", result="did it")


def test_the_line_says_what_the_tool_OBSERVED(tmp_path, monkeypatch):
    """`validate_result` returns an `error` naming what stopped the validation, and this layer used to
    throw it away and reconstruct a cause from a cost of zero: "it was refused before it started".
    That sentence stood over the three dead runs, and the arm reading the log then wrote a THIRD
    invented cause on top of it. Zero spend is a fact about the money and about nothing else."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    agents = _agents(tmp_path, ("exec-1", "llm-executor"), ("val-1", "llm-validator"))
    T.create_task(e, "n", {"description": "the work",
                           "criteria": [criterion("c", "C")]}, assignee="exec-1")
    T.signal(e, "n", "ACCEPT", "exec-1")
    T.signal(e, "n", "DELIVER", "exec-1", result="did it")

    said: list = []
    monkeypatch.setattr(e, "emit_info", lambda src, msg: said.append(msg))
    _observed = "the validator stands in a directory holding none of this delivery"
    monkeypatch.setattr(VAL, "_validate_with",
                        lambda *a, **k: {"verdict": None, "error": _observed})
    e._graph.authorized_validators = {"val-1"}
    ret = VAL.auto_validate(e, "n", agents)

    assert any(_observed in m for m in said), said
    assert not any("refused before it started" in m for m in said), said
    assert ret == VAL.NOT_STARTED, ret
    e.stop()
