"""«Record verdict» is drawn on his page exactly where the check of the delivery waits on him: `my_record.asks_him` of the
node's read, the engine's word, over the buttons `panel.js` draws from what the page is served.

He keeps the check himself, or the delivery was left to him undecided and his record is the verdict the gate reads. While the
validator is still to answer, once it has decided, where the gate refuses his record (a human or an `external` agent
executes) and past VALIDATING's bound his act is the signature alone («я же не валидатор?», 12-02).

CONTROLS (run): `check_waits_on` asking though his PASS is taken — decided by the validator; `record_waits` unread — while it
runs; the panel back to `is_the_verdict` — the validator still to answer. Every other cell of it:
test_every_move_the_person_is_offered_is_one_the_door_takes."""
from __future__ import annotations

import json

import pytest

import gfso.tools as T
from gfso import tools_llm as TL
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import AgentId, State
from gfso.signin import PAGE
from tests.test_a_seam_he_issues_is_checked_by_the_validator import (CONSOLE, HUMAN, SEAM, _as, _delivers, _home,  # noqa: F401
                                                                     _issued)
from tests.test_the_pages_moves_as_the_canon_has_them import run as in_node
from tests.undecided import KA, ROOT, Run, held_by, kept, reissue, report

READS = ["mixed case was not probed"]


def _page(e, act, *a, **kw):
    """`act` as his signed-in page makes it."""
    with _as(PAGE):
        return act(*a, **kw)


def _mine(e, tid="root") -> dict:
    """`my_record` as his page is served it."""
    return _page(e, T.task_read, e, tid)["my_record"]


def _drawn(tmp_path, e, tid="root") -> tuple:
    """The buttons `actions()` draws on his page over what the engine serves of the node, and its text."""
    d, acts, steps, vr = (_page(e, T.task_read, e, tid), _page(e, T.available_actions, e, tid, "*"),
                          _page(e, T.next_steps, e)["steps"], _page(e, TL.TOOLS["get_verdict"], e, tid))
    d, acts, steps, vr = (json.dumps(x, default=str) for x in (d, acts, [s for s in steps if s["task_id"] == tid], vr))
    html = in_node(tmp_path, f"""const {{S}} = await import(page('state.js')); const {{actions}} = await import(page('panel.js'));
S.me = {{name: 'user', signs_as: ['user'], names: ['user']}}; S.mySteps = new Map([[{json.dumps(tid)}, {steps}]]);
const d = {d}; S.tasks = [d]; const html = actions({{d, acts: {acts}, vr: {vr}}});
say([[...html.matchAll(/<button[^>]*>([^<]*)</g)].map(m => m[1]), html]);""")
    return tuple(html)


def _goal(tmp_path, *answer, holder=None) -> Run:
    """His goal delivered, by a machine or by `holder`'s kind, and validated with `answer`; left to him where it is undecided."""
    run = Run(tmp_path, KA, part=False, goal=held_by("colleague", holder) if holder else None, deliver=not holder)
    if holder:
        run.delivered_by_hand("colleague")
    run.machine(reissue(kept(KA)))
    if answer:
        run.validated(report(ka=answer[0]))
        run.swept()
    return run


def _records(e) -> None:
    """His verdict PASS, recorded on his page."""
    (at,) = (probe_id("ka", p) for p in e.graph.get_task(ROOT).spec.criteria[0].check)
    out = _page(e, TL.TOOLS["record_verdict"], e, "root", "PASS",
                observed={"ka": {"note": "ran it: printed 1", "ran": [at], "held": [at]}})
    assert out.get("recorded"), out
    e.wait_idle()


def _signs(e) -> bool:
    """His PASS on his page: taken?"""
    out = _page(e, TL.TOOLS["signal"], e, "root", "PASS")
    e.wait_idle()
    return bool(out.get("accepted"))


def test_the_validator_still_to_answer(tmp_path):
    run = _goal(tmp_path)
    assert _mine(run.e) == {"is_the_verdict": True, "asks_him": False, "checks_it_himself": False, "decided_by": "validator"}
    assert "Record verdict" not in _drawn(tmp_path, run.e)[0]
    _records(run.e)
    assert _signs(run.e), "…and recorded all the same, it is the verdict"
    run.e.stop()


def test_while_the_validator_runs_no_record_of_his_is_taken(tmp_path):
    """The hand door waits for the instrument at work on the delivery, and his page is told the same."""
    run = _goal(tmp_path)
    claim = run.e.claims.begin_validation(ROOT)
    assert claim and not _mine(run.e)["is_the_verdict"]
    assert _page(run.e, TL.TOOLS["record_verdict"], run.e, "root", "PASS", observed={"ka": "ran it: printed 1"}).get("validation_in_flight")
    run.e.claims.end_validation(claim)
    assert _mine(run.e)["is_the_verdict"]
    run.e.stop()


def test_left_to_him_undecided(tmp_path):
    run = _goal(tmp_path, READS)
    with _as(CONSOLE):
        theirs = T.task_read(run.e, "root")["my_record"]
    assert not theirs["is_the_verdict"] and not theirs["asks_him"], "another agent's record decides nothing here"
    assert _mine(run.e) == {"is_the_verdict": True, "asks_him": True, "checks_it_himself": False, "decided_by": "user"}
    drawn, _ = _drawn(tmp_path, run.e)
    assert "Record verdict" in drawn and "Pass" not in drawn, drawn
    _records(run.e)
    assert _mine(run.e) == {"is_the_verdict": True, "asks_him": False, "checks_it_himself": False, "decided_by": "user"}
    drawn, html = _drawn(tmp_path, run.e)
    assert "Pass" in drawn and "Record verdict" not in drawn, drawn
    assert "The validator observed this delivery" not in html, "his own record is not the validator's"
    assert _signs(run.e) and run.state() == State.DONE
    run.e.stop()


def test_a_seam_he_checks_himself(tmp_path):
    e, _ = _issued(tmp_path, checker=None, holder=HUMAN)
    _delivers(e, holder=HUMAN)
    assert _mine(e, SEAM)["asks_him"] and "Record verdict" in _drawn(tmp_path, e, SEAM)[0]
    e.stop()


def test_a_goal_he_executes_himself_takes_no_record_of_his(tmp_path):
    """Verifier ≠ executor (§10.3): the record's own door refuses it, and nothing offers it."""
    def his(e):
        """A goal he holds and issues, its check given the validator."""
        T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [KA]}, assignee="user")
    run = Run(tmp_path, KA, part=False, goal=his, deliver=False)
    run.delivered_by_hand("user")
    assert run.state() == State.VALIDATING
    mine = _mine(run.e)
    assert not mine["is_the_verdict"] and not mine["asks_him"], mine
    assert "record_verdict" not in {m.verb for m in run.e.undecided_lifts(ROOT)}
    assert not _page(run.e, TL.TOOLS["record_verdict"], run.e, "root", "PASS", observed={"ka": "ran it: printed 1"}).get("recorded")
    run.e.stop()


@pytest.mark.parametrize("kind", ["human", "external"])
def test_left_to_him_where_the_gate_refuses_his_record(tmp_path, kind):
    run = _goal(tmp_path, READS, holder=kind)
    assert run.e.left_to_him(ROOT)
    assert _mine(run.e) == {"is_the_verdict": False, "asks_him": False, "checks_it_himself": False, "decided_by": "validator"}
    assert "Record verdict" not in _drawn(tmp_path, run.e)[0]
    _records(run.e)
    assert not _signs(run.e)
    run.e.stop()


def test_past_the_bound(tmp_path):
    run = _goal(tmp_path, READS)
    run.lapse()
    assert run.state() == State.ESCALATED and run.e.left_to_him(ROOT)
    assert not _mine(run.e)["asks_him"] and "Record verdict" not in _drawn(tmp_path, run.e)[0]
    run.e.stop()


@pytest.mark.parametrize("word", ["PASS", "FAIL"])
def test_decided_by_the_validator(tmp_path, word):
    run = _goal(tmp_path)
    if word == "PASS":
        assert run.validated(report(ka="pass"))
    else:
        run.e.record_exec_verdict(ROOT, "FAIL", ["ka"], "val-1")
    assert run.state() == State.VALIDATING and run.e.current_exec_verdict(ROOT)["verdict"] == word
    mine = _mine(run.e)
    assert not mine["asks_him"] and mine["is_the_verdict"] is (word == "PASS") and mine["decided_by"] == "validator", mine
    assert "Record verdict" not in _drawn(tmp_path, run.e)[0]
    run.e.stop()


def test_a_party_named_to_check_it_decides(tmp_path):
    """Named while he accepted the goal himself, before he handed its acceptance to the system: his PASS reads that party's
    record."""
    run = _goal(tmp_path)
    run.e.workforce.publish_roster({**run.e.workforce.roster(), "outside": "external"})
    run.e.hand_the_goal(ROOT, "user", "user")
    run.e.set_checker(ROOT, "outside", AgentId("user"), "they check it", True)
    run.e.hand_the_goal(ROOT, "system", "user")
    assert run.e.checker(ROOT) == "outside"
    assert _mine(run.e) == {"is_the_verdict": False, "asks_him": False, "checks_it_himself": False, "decided_by": "outside"}
    _records(run.e)
    assert not _signs(run.e)
    run.e.stop()
