"""A session that was CUT mid-flight is not a session that answered badly: an executor's or a scope's cut call is
redialled within its own small, spaced budget, and the node's one retry is kept for a second answer. A validator's
cut call is the one ⊥ rule's (`validate.after_no_verdict`): started, no value — the one re-ask on the delivery,
`tests/test_the_one_bottom_rule.py`.

Measured on a paid run (2026-09-06, `database_engine`): a call ran fifteen minutes, came back with 232 tokens and cost
$0.00 — a transport that stopped, read as "the report did not parse". What tells them apart is an observation (the
provider sees the stream end with no result event), not an inference from the text's shape.
"""
from __future__ import annotations

import time

import gfso.tools as T
from gfso import delegate as D
from gfso.delegate import Dispatcher
from tests.support import committed, criterion, make_engine, REGISTER
from tests.test_delegate import _agents

_RISK = REGISTER


def _a_delivery(e, at=None):
    T.create_task(e, "par", {"description": "parent",
                             "criteria": [criterion("g", "G")],
                             "accepted_risks": _RISK}, assignee="a-human")
    T.decompose(e, "par", [{"task_id": "kid", "spec": {"description": "the work",
                             "criteria": [criterion("k", "K")]}, "assignee": "exec-1", "covers": ["g"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "exec-1")
    T.signal(e, "kid", "DELIVER", "exec-1", result="did it", _recorded=committed(at) if at else None)


def _an_offer(e):
    T.create_task(e, "par", {"description": "parent", "criteria": [criterion("g", "G")], "accepted_risks": _RISK},
                  assignee="a-human")
    T.decompose(e, "par", [{"task_id": "kid", "spec": {"description": "the work", "criteria": [criterion("k", "K")]},
                            "assignee": "exec-1", "covers": ["g"]}], accepted_risks=REGISTER)


def test_an_executors_cut_call_is_redialled_after_its_spacing_not_parked(tmp_path):
    """A session cut by "API Error: 403" was retried at once, cut again four seconds later and parked; its issuer's
    reassign 15 min on broke the scope and re-armed the plan's gate (GB_coreutils_tn5q9r220). A cut executor call is
    redialled within TORN_REDIALS, spaced; the control — a report that came and did not parse — still parks."""
    for cut, want_parked in ((True, False), (False, True)):
        e = make_engine(validate_signals=True, state_timeout=0)
        e.start()
        agents = _agents(tmp_path, ("exec-1", "llm-executor"), ("val-1", "llm-validator"))
        _an_offer(e)
        said = []
        e.emit_info = lambda src, msg, _s=said: _s.append(msg)
        d = Dispatcher(e, agents, runner=lambda *a, _c=cut: {"status": "unparsed", "cut": _c})
        # each pass runs the executor on a thread; passes go on until one of the two outcomes is recorded, so the
        # outcome is read when it happened, not after a fixed sleep a loaded machine can outlast
        is_parked = lambda: "kid" in {str(x) for x in e.parking.parked_executions()}
        end = time.monotonic() + 30
        while not (is_parked() or any("redialled in" in m for m in said)) and time.monotonic() < end:
            d.dispatch_once()
            time.sleep(0.05)
        parked = is_parked()
        e.stop()
        assert parked == want_parked, (cut, said)
        assert cut == any(f"redialled in {D.TORN_DELAY_S}s" in m for m in said), said


def test_the_issuers_contact_runs_only_where_it_can(monkeypatch, tmp_path):
    """A registered workdir that is not there made the issuer's run return nothing — `Unavailable`, uncounted, asked
    again for ever; a transport without agent runs (`generic`) failed every issuer turn. Neither is a place for contact,
    and the question is then asked as before contact existed (critic over session a597fc08)."""
    gone = tmp_path / "gone"
    monkeypatch.setattr(D, "validator_workdir", lambda engine, agents, node: str(gone))
    assert D._contact_place(None, None, "n") is None
    monkeypatch.setattr(D, "validator_workdir", lambda engine, agents, node: str(tmp_path))
    assert D._contact_place(None, None, "n") == str(tmp_path)
    monkeypatch.setattr(D, "provider", lambda: "generic")
    assert D._contact_place(None, None, "n") is None
