"""An undecided validation reaches its issuer within one retry plus his bound, never a loop of paid re-asks.

⊥ is the instrument's (§2.3) and no event of the machine (§12.2): VALIDATING's bound hands the node on. Every move the
canon admits stays admitted — a re-ASSIGN keeping the criteria re-presents the question (§12.10), the machine issuer's
unchanged re-issue included (§12.16 (ii)) —, and the implementation's own check (§10.2) is keyed by what a validation
decides on (`Engine.validation_input`: the delivered tree and its build, the contract, standing findings, parts'
procedures — never the wording of the executor's report, which it writes afresh each session): a run asked of an input
already read and left ⊥, its one re-ask spent, returns the recorded ⊥ with no paid run, and the version loop is bounded
by the deadlines (Φ2), not by a counter or a refusal. A ⊥ that read nothing is the instrument's and buys a fresh run.
At the lapse — over a spent ⊥ or one whose re-ask is still owed — the issuer is told per criterion what was not decided
and why, and every move a surface offers is one its door admits.

CONTROLS: `refused_report_for_this_delivery` without its `reading` branch — (a), (b), (c) and (d) go red; the report
text hashed into `validation_input` — (b) does; its build left out — (c)'s build case does; the reading recorded for a
report that read nothing — (d) does; `undecided_moves` offering `record_verdict` past `reviewer_refused` — (e) at
VALIDATING under SOLO does; `undecided_at_the_lapse` back to `validation_spent` — (f) does.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta

import pytest

from gfso import issuer as I, tools as T
import gfso.validate as VAL
from gfso.core.types import AgentId, Mode, Signal, SignalData, State, TaskId
from gfso.engine import PERSONS_WORDS
from tests.support import committed, criterion
from tests.test_delegate import _agents
from tests.test_the_mode_decides_who_holds_what import _admit, _engine, _kid

UNREACHED = "could not observe it: make fails in the copy, ./prog was never built"
_REPORT = "```json\n" + json.dumps({"per_criterion": [{"criterion": "ka", "verdict": "undecidable",
                                                       "evidence": UNREACHED, "observations": [],
                                                       "divergences": []}]}) + "\n```"
_ROLES = (("exec-1", "llm-executor"), ("exec-2", "llm-executor"), ("val-1", "llm-validator"))
_WORDS = "I check it myself; rewrite it so the delivery can decide it"


class _Validator:
    """A validator answering `answers` in turn, the last repeated — every call one paid run, counted."""

    def __init__(self, *answers):
        self.answers = answers or (_REPORT,)
        self.calls, self.last_tool_calls, self.on_tick, self.stage_hint = [], {}, None, ""

    def run_agent(self, *a, **k):
        self.calls.append({"duration_ms": 1, "output_tokens": 1, "cost_usd": 0.01})
        return self.answers[min(len(self.calls), len(self.answers)) - 1]

    def tag_last(self, stage):
        self.calls[-1]["stage"] = stage


A = TaskId("root.a")


def _deliver(e, tree, said="a.py written", build=None, tid=A):
    a = e.graph.get_task(TaskId(tid))
    T.signal(e, str(tid), "ACCEPT", str(a.assignee))
    out = T.signal(e, str(tid), "DELIVER", str(a.assignee), result=said, build=build, _recorded=tree)
    assert out["state"] == "VALIDATING", out


def _lapse(e, tid=A):
    t = e.graph.get_task(TaskId(tid))
    e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=t.id, visit=(t.state, t.state_entered_at)))
    assert e.graph.get_state(t.id) == State.ESCALATED


def _part(tmp_path, mode):
    """A part delivered on one committed tree by a registered executor: under AUTO the system issues it, under SEMI the
    person does (the part's issuer is the root's holder)."""
    e = _engine(mode)
    agents = _agents(tmp_path, *_ROLES)
    e.workforce.publish_roster(dict(_ROLES))
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]})
    _admit(e, "root", _kid("root.a", ["g"], criterion("ka", "A holds")))
    (tmp_path / "a.py").write_text("x = 1\n")
    tree = committed(tmp_path)
    _deliver(e, tree)
    return e, agents, tree


def _spent(tmp_path, *answers, mode=Mode.AUTO):
    """The part validated by the dispatcher's own path until its ⊥ is recorded — the first ask and its one re-ask —,
    then handed to its issuer by VALIDATING's bound."""
    e, agents, tree = _part(tmp_path, mode)
    v = _Validator(*answers)
    assert [VAL.auto_validate(e, A, agents, _llm=v) for _ in range(2)] == [VAL.ASK_AGAIN, VAL.BOTTOM]
    _lapse(e)
    return e, agents, tree, v


def _re_issued(e, answer):
    """The issuer's re-ASSIGN out of ESCALATED: the machine issuer's answer (`issuer._reassign`), or the person's
    `revise` / `edit_criteria` with his words."""
    a = e.graph.get_task(A)
    who = str(e.graph.issuer_of(a.id))
    if e.mode()["mode"] == Mode.AUTO.value and e.wait_repeats(A) and not answer:
        # …the machine issuer makes no such move again (`Engine.wait_repeats`); the core still admits it (§12.10)
        refused, why = I._reassign(e, a, who, answer, "re-present it", None)
        e.revise(a.id, a.spec, AgentId(who), deadline=datetime.now() + timedelta(days=2))
        return not refused, why
    if e.mode()["mode"] == Mode.AUTO.value:
        return I._reassign(e, a, who, answer, "re-present the unvalidated delivery", None)
    token = PERSONS_WORDS.set(_WORDS)
    try:
        out = (T.TOOLS["edit_criteria"](e, "root.a", answer["criteria"], agent=who) if answer.get("criteria") else
               T.revise(e, "root.a", deadline=(datetime.now() + timedelta(days=2)).isoformat(timespec="seconds"),
                        agent=who)) or {}
    finally:
        PERSONS_WORDS.reset(token)
    return not (out.get("error") or out.get("refused")), out


def _re_presented(e, tree, answer=None, said="a.py written", build=None):
    ok, why = _re_issued(e, answer or {})
    assert ok, why
    assert e.graph.get_state(A) == State.OFFERED
    _deliver(e, tree, said, build)


def _told(e) -> str:
    """What the issuer reads at the lapse: the machine issuer's packet, or the person's moves."""
    return (I.issuer_context(e, "root.a", "escalation") if e.mode()["mode"] == Mode.AUTO.value
            else e.issuer_moves_on(A))


MODES = pytest.mark.parametrize("mode", [Mode.AUTO, Mode.SEMI], ids=["auto", "semi"])


@MODES
def test_a_re_ask_of_the_same_whole_input_pays_no_run_and_the_bound_hands_it_on_with_why(tmp_path, mode):
    """(a) After its one retry, the same delivery and contract re-presented is answered by its recorded ⊥ — no paid
    run — and VALIDATING's bound hands it to the issuer, told per criterion what was not decided and why."""
    e, agents, tree, v = _spent(tmp_path, mode=mode)
    for _ in range(3):
        _re_presented(e, tree)
        assert VAL.auto_validate(e, A, agents, _llm=v) == VAL.BOTTOM
        assert len(v.calls) == 2, v.calls
        _lapse(e)
        text = _told(e)
        assert UNREACHED in text and "not run again" in text and "reworded or not" in text, text[-2000:]
        assert "or re-present it" not in text, text[-2000:]
    e.stop()


@MODES
def test_an_unchanged_re_issue_is_admitted_and_its_reworded_re_delivery_buys_no_run(tmp_path, mode):
    """(b) §12.10, §12.16 (ii): the re-ASSIGN keeping the criteria re-presents the question and is never refused for
    cost; the same tree re-delivered under it buys no paid run however its executor words its report afresh."""
    e, agents, tree, v = _spent(tmp_path, mode=mode)
    for said in ("a.py written, x = 1", "a.py  written"):
        ok, why = _re_issued(e, {})
        assert ok, why
        assert e.graph.get_state(A) == State.OFFERED
        _deliver(e, tree, said)
        assert VAL.auto_validate(e, A, agents, _llm=v) == VAL.BOTTOM
        assert len(v.calls) == 2, v.calls
        _lapse(e)
    e.stop()


@pytest.mark.parametrize("change", ["criterion", "build"])
def test_a_changed_input_buys_a_fresh_run(tmp_path, change):
    """(c) What the validation decides on changed — a rewritten criterion, or a corrected build of the same tree — is an
    input no run has read: its first ask is owed. The unchanged one before it buys none."""
    e, agents, tree, v = _spent(tmp_path)
    _re_presented(e, tree)
    assert VAL.auto_validate(e, A, agents, _llm=v) == VAL.BOTTOM and len(v.calls) == 2, v.calls
    _lapse(e)
    if change == "criterion":
        _re_presented(e, tree, {"criteria": [criterion("ka", "a.py assigns x = 1")]})
    else:
        _re_presented(e, tree, build="python -c 'import a'")
    assert VAL.auto_validate(e, A, agents, _llm=v) == VAL.ASK_AGAIN
    assert len(v.calls) == 3, v.calls
    e.stop()


def test_a_bottom_that_read_nothing_buys_a_fresh_run_then_a_reading_is_kept(tmp_path):
    """(d) Two answers that did not parse read nothing: the re-presentation is run afresh. That run and its retry read
    the input and decide nothing; re-presented again, it buys none."""
    e, agents, tree, v = _spent(tmp_path, "no report here", "nor here", _REPORT)
    assert not e.input_spent(A)
    _re_presented(e, tree)
    assert [VAL.auto_validate(e, A, agents, _llm=v) for _ in range(2)] == [VAL.ASK_AGAIN, VAL.BOTTOM]
    assert len(v.calls) == 4, v.calls
    _lapse(e)
    _re_presented(e, tree)
    assert VAL.auto_validate(e, A, agents, _llm=v) == VAL.BOTTOM
    assert len(v.calls) == 4, v.calls
    e.stop()


# (e), (f) — the person's seam


def _persons(mode, tmp_path, refusals=2, lapse=True):
    """A node the person issues, delivered on a committed tree, its ⊥ recorded: SEMI's part, delivered by a registered
    executor, SOLO's root, his own."""
    if mode == Mode.SEMI:
        e, _, _ = _part(tmp_path, mode)
        tid, crit = "root.a", "ka"
    else:
        e = _engine(mode)
        T.TOOLS["create_task"](e, "n", {"description": "leaf", "criteria": [criterion("ka", "K holds")]})
        (tmp_path / "a.py").write_text("x = 1\n")
        tid, crit = "n", "ka"
        _deliver(e, committed(tmp_path), tid=tid)
    for _ in range(refusals):
        e.record_rejected_report(TaskId(tid), f"undecided: {crit}", [{"criterion": crit, "verdict": "undecidable",
                                                                       "evidence": UNREACHED}])
    if lapse:
        _lapse(e, tid)
    return e, tid


def _offered(e, tid) -> str:
    """Every surface the person's issuer reads: the moves at the lapse, the frontier, get_verdict, and — while the
    delivery waits for its verdict — what a PASS from him is told."""
    v = T.TOOLS["get_verdict"](e, tid)
    said = [e.issuer_moves_on(TaskId(tid)) if e.graph.get_state(TaskId(tid)) == State.ESCALATED else "",
            *(s["directive"] for s in T.next_steps(e)["steps"] if s["task_id"] == tid),
            str(v.get("note") or ""), str((v.get("refused_report") or {}).get("note") or "")]
    if e.graph.get_state(TaskId(tid)) == State.VALIDATING:
        token = PERSONS_WORDS.set(_WORDS)
        try:
            out = T.signal(e, tid, "PASS", str(e.graph.issuer_of(TaskId(tid))))
        finally:
            PERSONS_WORDS.reset(token)
        assert e.graph.get_state(TaskId(tid)) == State.VALIDATING, out
        said.append(json.dumps(out, ensure_ascii=False))
    return " ".join(said)


def _move(e, tid, verb) -> tuple:
    """`verb` made on `tid` by its issuer with the person's words, as the surface asks it sent: (admitted?, answer)."""
    who = str(e.graph.issuer_of(TaskId(tid)))
    token = PERSONS_WORDS.set(_WORDS)
    try:
        if verb == "revise":
            out = T.revise(e, tid, deadline=(datetime.now() + timedelta(days=2)).isoformat(timespec="seconds"),
                           agent=who)
        elif verb == "edit_criteria":
            out = T.TOOLS["edit_criteria"](e, tid, [{"name": "ka", "description": "a.py assigns x = 1"}], agent=who)
        elif verb == "set_checker":
            try:
                e.set_checker(TaskId(tid), "self", AgentId(who), _WORDS, on_his_page=True)
                out = {}
            except ValueError as x:
                out = {"error": str(x)}
        elif verb == "record_verdict":
            out = T.TOOLS["record_verdict"](e, tid, "FAIL", failed_criteria=["ka"], reviewer=who,
                                           observed={"ka": "ran make: it fails, ./prog is never built"})
        elif verb == "signal":
            out = T.signal(e, tid, "CANCEL", who)
        else:
            out = {"error": f"{verb} offered"}
    finally:
        PERSONS_WORDS.reset(token)
    out = out or {}
    return not (out.get("error") or out.get("refused") or out.get("rejected") or out.get("recorded") is False), out


def _every_offered_move_is_admitted(mode, tmp_path, lapse):
    e, tid = _persons(mode, tmp_path, lapse=lapse)
    said = _offered(e, tid) + (e.why_escalated(TaskId(tid)) if lapse else "")
    assert UNREACHED in said and "ka — undecidable" in said, said
    assert "run the validation again" not in said and "validate_result" not in said and "gfso wait" not in said, said
    assert "more time" not in said and "ran out of time" not in said, said
    assert e.input_spent(TaskId(tid)), "a reading of a committed tree spent by its one re-ask"
    assert "re-present it" not in said.replace("then re-present it", ""), said
    verbs = set(re.findall(r"`(\w+)\('", said))
    assert {"edit_criteria", "set_checker", "signal"} <= verbs, verbs
    assert ("record_verdict" in verbs) == (not lapse and mode == Mode.SEMI), verbs
    e.stop()
    for verb in sorted(verbs):
        d = tmp_path / verb
        d.mkdir()
        e, tid = _persons(mode, d, lapse=lapse)
        ok, out = _move(e, tid, verb)
        assert ok, (verb, out)
        e.stop()


PERSONS = pytest.mark.parametrize("mode", [Mode.SEMI, Mode.SOLO], ids=["semi", "solo"])


@PERSONS
def test_every_move_offered_at_the_persons_lapse_is_admitted_by_its_door(mode, tmp_path):
    """(e) At the lapse: told per criterion what was not decided and why — never «ran out of time», never «run it
    again» — and each move named is one its door admits: re-assign the check, rewrite, cancel."""
    _every_offered_move_is_admitted(mode, tmp_path, lapse=True)


@PERSONS
def test_every_move_offered_while_the_spent_delivery_waits_is_admitted_by_its_door(mode, tmp_path):
    """(e) In VALIDATING with the ⊥ recorded: no surface sends him to a validator run or a wait for one, and his own
    record is offered only where its door takes it from him — not on a seam he executes himself (SOLO's root)."""
    _every_offered_move_is_admitted(mode, tmp_path, lapse=False)


def test_a_lapse_before_the_re_ask_is_told_why_not_that_time_ran_out(tmp_path):
    """(f) SOLO: VALIDATING's bound fired with ONE ⊥ on record — its re-ask still owed. The person is told per
    criterion why, offered the re-presentation that buys that re-ask, and never «ran out of time» / «more time»."""
    e, tid = _persons(Mode.SOLO, tmp_path, refusals=1)
    said = e.issuer_moves_on(TaskId(tid))
    assert UNREACHED in said and "ka — undecidable" in said, said
    assert "more time" not in said and f"`revise('{tid}'" in said, said
    assert "ran out of time" not in e.why_escalated(TaskId(tid))
    assert UNREACHED in next(s["directive"] for s in T.next_steps(e)["steps"] if s["task_id"] == tid)
    e.stop()
