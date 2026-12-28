"""A session's accepted move is settled on only once its session's stream is read to its end: till then, and after it was
found not the session's own word, no PASS, no ACCEPT_CHALLENGE and no validation of it lands from any door, a move queued
in that window included, and what a BLOCK records of other nodes waits. A stream never read clean leaves the move to its
issuer alone: no Start and no timeout ends it; a machine issuer re-issues the node itself.

CONTROLS: drop the rule from `validation._rules` → a PASS closes the node, an ACCEPT_CHALLENGE changes its contract; ask
it at the door (`signal`) instead → the queued PASS lands; drop it from `_refuse_validation` → a validator starts; leave
`unread.keep` out of the step → every test here; keep a mark past the next move (`keep`) → the re-issue's PASS is refused;
let a Start drop the marks → `no_start_takes_it`; let a TIMEOUT drop them (`keep`) → `a_timeout_leaves_it`; make a BLOCK's
records at once (`_waits_to_be_read`) or never (`read_clean`) → the BLOCK tests; close none of a lapsed block's → the
lapsed one; read the held BLOCK's reason (`cycle_waits`, `_refine_round`) → their tests; drop the "unread" question or its
answer (`settle`) → the machine issuer's; ask a held node's own question (`open_questions`) → the contained tests; drop the
frontier's held step, `block_clears_itself`'s or `_blocked_by`'s rule → the named wait's; drop the scope's check → the scope's;
say "the server ended" of everything → the causes; stop the project on a fault of the system's → the node's own hold; let it repeat free (`round`) → the repeated fault's;
read the repeat from memory (`stands_re_issued`) → its restart; count it over another's version → the human's and the
contract's; say the re-issue's reason as a block's answer (`_words_of`) → its own; put the stop after the note → the sweep's."""
from __future__ import annotations

import json
import threading

import pytest

import gfso.decompose as D
import gfso.issuer as I
import gfso.reports as R
import gfso.sessions as S
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.graph.review import review_read
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from gfso.delegate import Dispatcher
from gfso.engine import unread as U
from gfso.engine.audit import block_answers_heard
from gfso.validate import validate_result
from tests.cli_stand import DELIVER, moves, project, ran, recorded, stand  # noqa: F401 — a fixture
from tests.support import LIMIT, REGISTER, criterion, dispatch_and_wait, instrument_passes, make_engine, quiet, until
from tests.test_a_contained_session_signs_only_its_own_moves import _late
from tests.test_one_session_carries_a_scope import _project as _scope

ROOT = TaskId("root")
CHALLENGE = {"signal": "CHALLENGE", "reason": "g cannot hold"}
SPEC = {"name": "n", "description": "another contract", "scope": [], "accepted_risks": REGISTER,
        "criteria": [criterion("g", "G holds otherwise")]}
COMMANDS = [{"seq": 1, "run": "c", "argv": ["-c", "make"]}]


def _recorded_pass(e, tid="root"):
    """A validator's verdict on the delivery that stands."""
    instrument_passes(e, TaskId(tid), validator="val-1")


def _issuer(e, tid=ROOT):
    return str(e.graph.issuer_of(tid))


def _run(e, agents, stand_, call, during=lambda: None, tid=ROOT):
    """One round whose session makes `call`, then `during()` while its process lives."""
    llm, _, state = stand_

    def model(cli):
        yield from ran(cli)
        out = yield from cli.call(call)
        assert out["accepted"] is True, out
        during()
        yield from cli.result("done")
    state["script"] = model
    return S.run_executor(e, tid, "exec-1", agents, _llm=llm)


def _settling(e, call):
    """The sender's answer to the move that would settle on the session's."""
    if call["signal"] == "DELIVER":
        return T.signal(e, "root", "PASS", _issuer(e))
    return T.signal(e, "root", "ACCEPT_CHALLENGE", _issuer(e), justification="right", new_spec=SPEC)


def _validated(e, calls):
    class LLM:
        runs_agents = True

        def run_agent(self, *a, **k):
            calls.append(1)
            return ""
    return validate_result(e, "root", _llm=LLM())


@pytest.mark.parametrize("call", [DELIVER, CHALLENGE], ids=["PASS", "ACCEPT_CHALLENGE"])
@pytest.mark.parametrize("window", ["live", "stopped", "restarted"])
def test_nothing_settles_on_an_untrusted_move_and_no_start_takes_it(tmp_path, stand, monkeypatch, call, window):
    recorded(monkeypatch, _late(COMMANDS))
    e, agents, _ = project(tmp_path)
    outs, contract = [], e.graph.get_task(ROOT).spec

    def settles():
        e.wait_idle()
        if call is DELIVER and not e.current_exec_verdict(ROOT):
            _recorded_pass(e)
        outs.append(_settling(e, call))
    _run(e, agents, stand, call, settles if window == "live" else lambda: None)
    if window == "restarted":
        e.stop()
        e = make_engine(e.graph._storage, validate_signals=True, state_timeout=0)
        e.start()
    if window != "live":
        settles()
    assert outs[0]["accepted"] is False and e.graph.get_task(ROOT).spec == contract, outs
    assert "session" in outs[0]["error"] and "re-ASSIGN" in outs[0]["error"], outs[0]
    assert ("time cap" in outs[0]["error"]) is (window == "live") and "start_project" not in outs[0]["error"], outs[0]
    stop = e.stops.paused()
    assert stop and f"root: {call['signal']}" in stop["why"]
    TL.start_project(e, by="user")
    assert e.stops.paused() is None and _settling(e, call)["accepted"] is False, "a Start lifts the stop, no more"
    e.stop()


@pytest.mark.parametrize("who", ["user", "agent"])
@pytest.mark.parametrize("call", [DELIVER, CHALLENGE], ids=["PASS", "ACCEPT_CHALLENGE"])
def test_whoever_issues_the_node(tmp_path, stand, monkeypatch, call, who):
    recorded(monkeypatch, _late(COMMANDS))
    e, agents, _ = project(tmp_path, issuer=who)
    assert _issuer(e) == who
    outs = []

    def settles():
        e.wait_idle()
        if call is DELIVER:
            _recorded_pass(e)
        outs.append(_settling(e, call))
    _run(e, agents, stand, call, settles)
    settles()
    assert [o["accepted"] for o in outs] == [False, False] and all("session" in o["error"] for o in outs), outs
    e.stop()


@pytest.mark.parametrize("window", ["live", "stopped"])
def test_no_validator_starts_on_it(tmp_path, stand, monkeypatch, window):
    recorded(monkeypatch, _late(COMMANDS))
    e, agents, _ = project(tmp_path)
    started, outs = [], []
    during = lambda: (e.wait_idle(), outs.append(_validated(e, started)))
    _run(e, agents, stand, DELIVER, during if window == "live" else lambda: None)
    if window == "stopped":
        during()
    assert not started and "not validating root yet" in outs[0]["error"] and "session" in outs[0]["error"], outs
    e.stop()


def test_a_pass_queued_in_the_window_is_refused_in_the_step(tmp_path, stand, monkeypatch):
    """Sent before the DELIVER landed — no door has anything to refuse yet —, decided after it."""
    recorded(monkeypatch, _late(COMMANDS))
    e, agents, _ = project(tmp_path)
    sent = []

    def lands(tid, old, new, signal):
        if signal == Signal.DELIVER and not sent:
            sent.append(1)
            _recorded_pass(e)
            e._queue.put(SignalData(signal=Signal.PASS, task_id=ROOT, source=AgentId(_issuer(e))))
    e.on_transition(lands)
    _run(e, agents, stand, DELIVER, e.wait_idle)
    assert sent and e.graph.get_state(ROOT) == State.VALIDATING and not moves(e, "root", "PASS")
    assert [x for x in e.audit_log(ROOT) if x.rejected and x.signal == Signal.PASS]
    e.stop()


ENDS = {"FAIL": (DELIVER, lambda e: T.signal(e, "root", "FAIL", _issuer(e), failed_criteria=["g"], reason="g is red"), State.REWORKING),
        "CANCEL": (DELIVER, lambda e: T.signal(e, "root", "CANCEL", _issuer(e), reason="off"), State.CANCELLING),
        "ASSIGN": (DELIVER, lambda e: T.reassign(e, "root", "exec-1") and {"accepted": True}, State.OFFERED),
        "REJECT_CHALLENGE": (CHALLENGE, lambda e: T.signal(e, "root", "REJECT_CHALLENGE", _issuer(e), justification="it stands"),
                             State.EXECUTING),
        "RESOLVE_BLOCK": ({"signal": "BLOCK", "reason": "no key"}, lambda e: T.signal(e, "root", "RESOLVE_BLOCK", _issuer(e),
                                                                                      external=True), State.EXECUTING)}


@pytest.mark.parametrize("window", ["live", "stopped"])
@pytest.mark.parametrize("move", ENDS)
def test_the_issuers_own_move_is_admitted_and_leaves_no_mark(tmp_path, stand, monkeypatch, move, window):
    recorded(monkeypatch, _late(COMMANDS))
    e, agents, _ = project(tmp_path)
    call, ends, state = ENDS[move]
    outs = []
    during = lambda: (e.wait_idle(), outs.append(ends(e)), e.wait_idle())
    _run(e, agents, stand, call, during if window == "live" else lambda: None)
    if window == "stopped":
        during()
    assert outs[0]["accepted"] is True and e.graph.get_state(ROOT) == state, outs
    assert "root" not in json.loads(e.graph.setting("unread_streams") or "{}")
    if window == "live":
        assert "root: " not in (e.stops.paused() or {}).get("why", ""), "no move of that session stands any more"
    if move == "ASSIGN":
        e.stops.resume("user")
        assert T.signal(e, "root", "ACCEPT", "exec-1")["accepted"]
        assert T.signal(e, "root", "DELIVER", "exec-1", result="ran g: it holds")["accepted"]
        _recorded_pass(e)
        assert T.signal(e, "root", "PASS", _issuer(e))["accepted"] is True
    e.stop()


def test_a_second_move_of_the_session_after_its_issuers_answer_waits_too(tmp_path, stand, monkeypatch):
    recorded(monkeypatch, _late(COMMANDS))
    e, agents, _ = project(tmp_path)
    llm, _, state = stand

    def model(cli):
        yield from ran(cli)
        yield from cli.call(ENDS["RESOLVE_BLOCK"][0])
        e.wait_idle()
        assert ENDS["RESOLVE_BLOCK"][1](e)["accepted"]
        out = yield from cli.call(DELIVER)
        assert out["accepted"] is True, out
        yield from cli.result("done")
    state["script"] = model
    S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)
    _recorded_pass(e)
    assert T.signal(e, "root", "PASS", _issuer(e))["accepted"] is False
    e.stop()


def test_control_a_stream_read_clean_loses_nothing(tmp_path, stand, monkeypatch):
    recorded(monkeypatch, COMMANDS)
    e, agents, _ = project(tmp_path)
    _run(e, agents, stand, DELIVER)
    _recorded_pass(e)
    assert T.signal(e, "root", "PASS", _issuer(e))["accepted"] is True and e.stops.paused() is None
    e.stop()


@pytest.mark.parametrize("trusted", [True, False])
def test_under_a_live_dispatcher(tmp_path, stand, monkeypatch, trusted):
    """Its loop and its bus really started: the node closes, or is validated, only where the stream was read clean."""
    recorded(monkeypatch, COMMANDS if trusted else _late(COMMANDS))
    e, agents, _ = project(tmp_path, validator=True)
    llm, started, state = stand
    validated, seen = [], []

    def model(cli):
        yield from ran(cli)
        yield from cli.call(DELIVER)
        e.wait_idle()
        # …the loop's own decision, taken here while the stream is unread: nothing started, no validation claimed
        seen.append((d.dispatch_once(), list(validated), e.claims.validation_in_flight(ROOT)))
        yield from cli.result("done")
    state["script"] = model
    d = Dispatcher(e, agents, poll=0.1, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=llm),
                   validator_runner=lambda en, t, *a, **k: validated.append(str(t)) or "recorded")
    d.start()
    assert until(lambda: validated if trusted else e.stops.paused(), within=LIMIT)
    d.stop()
    assert until(lambda: quiet(d), within=LIMIT)
    assert seen == [([], [], False)] and validated == (["root"] if trusted else []) and bool(e.stops.paused()) is not trusted
    assert len(started) == 1
    e.stop()


# --- the stop says what is so ---------------------------------------------------------------------------------------

def test_a_fault_of_the_systems_after_an_accepted_move_is_that_nodes(tmp_path, stand, monkeypatch):
    recorded(monkeypatch, COMMANDS)
    e, agents, _ = project(tmp_path, validator=True)
    validated = []
    llm, started, state = stand
    real = e.record_llm_usage
    monkeypatch.setattr(e, "record_llm_usage", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("the ledger is gone")))

    def model(cli):
        yield from ran(cli)
        yield from cli.call(DELIVER)
        yield from cli.result("done")
    state["script"] = model
    d = Dispatcher(e, agents, poll=30, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=llm),
                   validator_runner=lambda en, t, *a, **k: validated.append(t) or "recorded")
    dispatch_and_wait(d, e, lambda: len(started))
    monkeypatch.setattr(e, "record_llm_usage", real)
    assert not [x for x in d.dispatch_once() if x.startswith("validate")] and not validated
    assert moves(e) and e.stops.paused() is None, e.stops.paused()
    assert any("the ledger is gone" in r["text"] for r in e.tech_reports())
    _recorded_pass(e)
    out = T.signal(e, "root", "PASS", _issuer(e))
    assert out["accepted"] is False and "the system failed" in out["error"] and "server" not in out["error"], out
    step = next(s for s in T.next_steps(e, actor="user")["steps"] if s["task_id"] == "root")["directive"]
    assert "the system failed" in step and "re-ASSIGN" in step, step
    d.stop()
    e.stop()


@pytest.mark.parametrize("first", ["its own stop", "a person's stop"])
def test_one_stop_names_every_such_move_and_one_start_lifts_them(tmp_path, stand, monkeypatch, first):
    recorded(monkeypatch, _late(COMMANDS))
    e, agents, _ = project(tmp_path, parent=2)
    assert T.signal(e, "root.b", "ACCEPT", "exec-1")["accepted"]
    d = Dispatcher(e, agents, poll=30, runner=lambda *a: {}, validator_runner=lambda *a, **k: "recorded")
    if first == "a person's stop":
        e.stops.pause("user", "a break")
    _run(e, agents, stand, DELIVER, tid=TaskId("root.a"))
    _run(e, agents, stand, DELIVER, tid=TaskId("root.b"))
    d.dispatch_once()
    stop = e.stops.paused()
    assert "root.a: DELIVER" in stop["why"] and "root.b: DELIVER" in stop["why"] and "server" not in stop["why"], stop
    if first == "a person's stop":
        assert stop["by"] == "user" and stop["why"].startswith("a break"), stop
    TL.start_project(e, by="user")
    d.dispatch_once()
    e.wait_idle()
    assert e.stops.paused() is None, e.stops.paused()
    d.stop()
    e.stop()


def test_another_dispatcher_lets_a_live_session_be(tmp_path, stand, monkeypatch):
    recorded(monkeypatch, COMMANDS)
    e, agents, _ = project(tmp_path)
    other = Dispatcher(e, agents, poll=30, runner=lambda *a: {}, validator_runner=lambda *a, **k: "recorded")
    stops = []
    _run(e, agents, stand, DELIVER, lambda: (e.wait_idle(), other.dispatch_once(), stops.append(e.stops.paused())))
    assert stops == [None] and e.stops.paused() is None
    other.stop()
    e.stop()


@pytest.mark.parametrize("by, cause", [("a server gone", "the server that ran it ended"), ("a round ended here", "its round ended")])
def test_the_cause_said_is_the_true_one(tmp_path, stand, monkeypatch, by, cause):
    recorded(monkeypatch, COMMANDS)
    e, agents, _ = project(tmp_path)
    monkeypatch.setattr(S, "_by_the_log", lambda *a: {"status": "delivered"})
    if by == "a server gone":
        monkeypatch.setattr(R, "THIS_PROCESS", [999_999_999, 1.0])
        _run(e, agents, stand, DELIVER)
        monkeypatch.undo()
    else:
        _run(e, agents, stand, DELIVER)
    Dispatcher(e, agents, poll=30, runner=lambda *a: {}).dispatch_once()
    assert cause in e.stops.paused()["why"], e.stops.paused()
    e.stop()


# --- what nests too deep ----------------------------------------------------------------------------------------------

def _nested(n):
    return json.loads("[" * n + "]" * n)


@pytest.mark.parametrize("where", ["an argument", "the request's id", "past the parser"])
def test_a_request_nested_too_deep_is_refused_and_its_session_goes_on(tmp_path, stand, where):
    e, agents, _ = project(tmp_path)
    llm, started, state = stand

    def model(cli):
        rid, line = cli.asks({**DELIVER, "result": "x"})
        ev = json.loads(line)
        if where == "an argument":
            ev["request"]["message"]["params"]["arguments"]["result"] = _nested(400)
        elif where == "the request's id":
            ev["request"]["message"]["id"] = _nested(400)
        line = json.dumps(ev) + "\n"
        if where == "past the parser":
            line = line.replace('"result": "x"', '"result": ' + "[" * 100_000 + "]" * 100_000)
        yield line
        got = cli.answers.get(timeout=LIMIT)
        assert got["request_id"] == rid and "nests at most" in json.dumps(got), got
        out = yield from cli.call(DELIVER)
        assert out["accepted"] is True, out
        yield from cli.result("done")
    state["script"] = model
    assert S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)["status"] == "delivered"
    e.stop()


# --- what its BLOCK records of other nodes waits ----------------------------------------------------------------------

BLOCK_B = {"signal": "BLOCK", "reason": "a needs it: a_ok", "blocker_task_ids": ["root.b"]}


def _blocked(tmp_path, stand_, monkeypatch, before=lambda e: None, during=lambda e: None, read=False, call=BLOCK_B):
    """`root.a` BLOCKs from a session whose stream is not read clean (`read`: is)."""
    recorded(monkeypatch, COMMANDS if read else _late(COMMANDS))
    e, agents, _ = project(tmp_path, parent=2)
    assert T.signal(e, "root.b", "ACCEPT", "exec-1")["accepted"]
    before(e)
    e.wait_idle()
    _run(e, agents, stand_, call, lambda: (e.wait_idle(), during(e)), tid=TaskId("root.a"))
    e.wait_idle()
    return e


def _a_ring(e):
    """a needs b and b needs a, both confirmed: the split's order is refuted (§15.5)."""
    for frm, to in (("root.a", "root.b"), ("root.b", "root.a")):
        e.add_dependency(TaskId(frm), TaskId(to), discovered=True, glue="met")


def _edges(e):
    return [(str(x.from_id), str(x.to_id), x.provisional, x.closed) for x in e.graph._storage.get_dep_edges()]


def test_f1_an_untrusted_block_over_a_confirmed_record_leaves_the_splits_question(tmp_path, stand, monkeypatch):
    seen = []
    look = lambda e: seen.append((_edges(e), dict(I.open_questions(e)).get(ROOT), e.dep_order_refuted(ROOT)))
    e = _blocked(tmp_path, stand, monkeypatch, lambda e: (_a_ring(e), look(e)), look)
    look(e)
    assert seen[0] == seen[1] == seen[2] and seen[0][1] == "repair" and seen[0][2], seen
    e.stop()


@pytest.mark.parametrize("read", [True, False])
def test_a_blocks_records_are_made_as_its_stream_is_read_clean(tmp_path, stand, monkeypatch, read):
    live = []
    e = _blocked(tmp_path, stand, monkeypatch, during=lambda e: live.append(_edges(e)), read=read)
    assert live == [[]] and _edges(e) == ([("root.b", "root.a", True, False)] if read else [])
    if not read:
        T.signal(e, "root.a", "RESOLVE_BLOCK", "exec-1", external=True)
        assert _edges(e) == [] and not U.marks(e.graph), "its issuer ended it first: never made"
    e.stop()


def test_a_block_that_lapsed_meanwhile_leaves_its_record_closed(tmp_path, stand, monkeypatch):
    e = _blocked(tmp_path, stand, monkeypatch, read=True, during=lambda e: _lapse(e, "root.a"))
    assert _edges(e) == [("root.b", "root.a", False, True)]
    e.stop()


def test_a_cut_is_not_chosen_by_an_unread_blocks_words(tmp_path, stand, monkeypatch):
    """Its order refuted by confirmed records, the reasons of its earlier blocks are read and the last one's is not."""
    e = _blocked(tmp_path, stand, monkeypatch, _a_ring)
    waits = lambda: I.cycle_waits(e, e.graph.get_task(ROOT), e.graph.get_task(TaskId("root.a")))[1]
    assert "a_ok" not in set().union(*waits().values()) and ("root.b", "root.a") in waits(), waits()
    _lapse(e, "root.a")
    assert "a_ok" not in set().union(*waits().values()), waits()
    e.stop()


def test_a_refine_round_is_not_shown_an_unread_blocks_reason(tmp_path, stand, monkeypatch):
    for read in (False, True):
        e = _blocked(tmp_path / str(read), stand, monkeypatch, read=read)
        views = []
        monkeypatch.setattr(D, "search", lambda llm, request, view: views.append(view) or D.COVERED)
        D._refine_round(e, "the goal", "root", "exec-1", None)
        assert ("a needs it: a_ok" in views[0]) is read
        e.stop()


def test_a_scopes_one_validation_waits_for_each_members_move(tmp_path):
    e, agents = _scope(tmp_path)
    ran_ = []
    for t in e.all_tasks():
        t.state = State.VALIDATING
        e.graph.save_task(t)
    mark = {"executor": "exec-1", "move": "DELIVER", "session": "s", "process": [1, 1.0], "cap": 1, "blockers": [], "glue": ""}
    e.graph.store_setting(U.KEY, json.dumps({"root.a": mark}))
    d = Dispatcher(e, agents, poll=30, runner=lambda *a: {}, scope_validator=lambda *a, **k: ran_.append(1) or "recorded")
    said = []
    d._dispatch_scopes(said)
    assert not said, said
    e.graph.store_setting(U.KEY, "{}")
    d._dispatch_scopes(said)
    assert said == ["validate-scope:root"], said
    d.stop()
    e.stop()


# --- who ends it --------------------------------------------------------------------------------------------------------

def _lapse(e, tid="root"):
    e._queue.put(SignalData(signal=Signal.TIMEOUT, task_id=TaskId(tid), bound="state:x"))
    e.wait_idle()


def _held(tmp_path, stand_, monkeypatch, call=DELIVER, **kw):
    recorded(monkeypatch, _late(COMMANDS))
    e, agents, _ = project(tmp_path, **kw)
    _run(e, agents, stand_, call)
    TL.start_project(e, by="user")
    assert e.stops.paused() is None
    return e, agents


@pytest.mark.parametrize("call", [DELIVER, CHALLENGE, {"signal": "BLOCK", "reason": "no key"}], ids=["DELIVER", "CHALLENGE", "BLOCK"])
def test_f2_a_timeout_leaves_it_and_the_issuer_is_told(tmp_path, stand, monkeypatch, call):
    e, _ = _held(tmp_path, stand, monkeypatch, call, issuer="user")
    _lapse(e)
    assert e.graph.get_state(ROOT) == State.ESCALATED and U.marks(e.graph)["root"]["move"] == call["signal"]
    told = "not taken as that session's own word"
    assert told in I.issuer_context(e, ROOT, "escalation") and told in e.issuer_moves_on("root")
    assert told in next(s for s in T.next_steps(e, actor="user")["steps"] if s["task_id"] == "root")["directive"]
    assert dict(I.open_questions(e))[ROOT] == "escalation", "his to decide (Inv-8)"
    T.revise(e, "root", deadline="2099-01-01T00:00:00", agent="user")
    assert e.graph.get_state(ROOT) == State.OFFERED and not U.marks(e.graph)
    e.stop()


def test_the_mark_goes_with_a_node_its_bounds_close(tmp_path, stand, monkeypatch):
    e, _ = _held(tmp_path, stand, monkeypatch)
    for _ in "abc":
        assert U.marks(e.graph)
        _lapse(e)
    assert e.graph.get_state(ROOT) == State.ABANDONED and not U.marks(e.graph)
    e.stop()


@pytest.mark.parametrize("call", [DELIVER, CHALLENGE, {"signal": "BLOCK", "reason": "no key"}], ids=["DELIVER", "CHALLENGE", "BLOCK"])
def test_f3_a_held_node_names_the_wait_its_cause_and_the_lift_to_its_issuer(tmp_path, stand, monkeypatch, call):
    """With no stop standing too, at each read; while its session runs, a wait."""
    live = []
    recorded(monkeypatch, _late(COMMANDS))
    e, agents, _ = project(tmp_path, issuer="user")
    _run(e, agents, stand, call, lambda: (e.wait_idle(), live.append(T.next_steps(e, actor="user"))))
    assert "time cap" in next(w for w in live[0]["waiting"] if w["task_id"] == "root")["opens_with"], live
    TL.start_project(e, by="user")
    step = next(s for s in T.next_steps(e, actor="user")["steps"] if s["task_id"] == "root")
    for word in (call["signal"], "not taken as that session's own word", "re-ASSIGN", "CANCEL"):
        assert word in step["directive"], step
    assert step["mine"] is True and "WAITING" not in step["directive"]
    if call["signal"] == "BLOCK":
        assert "re-ASSIGN" in json.dumps(T.get_task(e, "root")["blocked_by"])
    e.stop()


def test_f3_a_held_block_over_a_confirmed_record_of_anothers_open_work_is_no_wait_of_the_graphs(tmp_path, stand, monkeypatch):
    e = _blocked(tmp_path, stand, monkeypatch, lambda e: (
        e.add_dependency(TaskId("root.b"), TaskId("root.a"), discovered=True, glue="met"), T.reassign(e, "root.b", "exec-2")))
    TL.start_project(e, by="exec-1")
    step = next(s for s in T.next_steps(e, actor="exec-1")["steps"] if s["task_id"] == "root.a")["directive"]
    assert "NOTHING IS SETTLED" in step and "naming root.b" in step and "WAITING" not in step, step
    assert not e.block_clears_itself(e.graph.get_task(TaskId("root.a")))
    e.stop()


@pytest.mark.parametrize("mode", [None, "auto"], ids=["an internal node", "an AUTO root"])
@pytest.mark.parametrize("call", [DELIVER, CHALLENGE, {"signal": "BLOCK", "reason": "no key"}], ids=["DELIVER", "CHALLENGE", "BLOCK"])
def test_a_machine_issuer_re_issues_it_itself_and_the_redelivery_is_validated(tmp_path, stand, monkeypatch, call, mode):
    """Nothing under the stop; after a Start its packet is offered as it stands, no model asked, and a clean session's
    delivery is settled on as any."""
    recorded(monkeypatch, _late(COMMANDS))
    e, agents, _ = project(tmp_path, mode=mode, parent=mode is None)
    tid = ROOT if mode else TaskId("root.a")
    _run(e, agents, stand, call, tid=tid)
    spec, asked = e.graph.get_task(tid).spec, []
    monkeypatch.setattr(I, "_ask", lambda *a, **k: asked.append(1))
    d = Dispatcher(e, agents, poll=30, runner=lambda *a: {"status": "stale"})
    sweep = lambda: I.answer_open_questions(e, agents, d._claim, d._release_after_answer, d._cap.closing, None, {})
    d.dispatch_once()
    assert U.marks(e.graph) and e.stops.paused(), "nothing under the stop"
    TL.start_project(e, by="user")
    assert dict(I.open_questions(e))[tid] == "unread" and str(tid) in sweep()
    assert until(lambda: not U.marks(e.graph), within=LIMIT)
    e.wait_idle()
    assert e.graph.get_state(tid) == State.OFFERED and not asked and e.graph.get_task(tid).spec == spec
    assert not U.marks(e.graph) and dict(I.open_questions(e)).get(tid) != "unread"
    assert T.signal(e, str(tid), "ACCEPT", "exec-1")["accepted"]
    recorded(monkeypatch, COMMANDS)
    _run(e, agents, stand, DELIVER, tid=tid)
    e.wait_idle()
    assert not U.marks(e.graph) and e.graph.get_state(tid) == (State.VALIDATING if mode else State.DONE)
    d.stop()
    e.stop()


def test_a_machine_issuer_re_issues_a_dead_sessions_move_only_once_the_project_stopped_on_it(tmp_path, stand, monkeypatch):
    """Every reader says that session is gone at once; the move that answers it waits for the person's stop. CONTROL: asked
    of what is read, not of what is noted (`open_questions`) — re-issued with nobody told."""
    recorded(monkeypatch, COMMANDS)
    e, agents, _ = project(tmp_path, mode="auto")
    monkeypatch.setattr(S, "_by_the_log", lambda *a: {"status": "delivered"})
    monkeypatch.setattr(R, "THIS_PROCESS", [999_999_999, 1.0])
    _run(e, agents, stand, DELIVER)
    monkeypatch.undo()
    assert U.blocker(e.graph, ROOT)["ended"] and I.open_questions(e) == []
    d = Dispatcher(e, agents, poll=30, runner=lambda *a: {})
    d.dispatch_once()
    assert e.stops.paused() and I.open_questions(e) == [(ROOT, "unread")]
    d.stop()
    e.stop()


def test_a_persons_issuer_moves_are_not_made_for_him(tmp_path, stand, monkeypatch):
    e, agents = _held(tmp_path, stand, monkeypatch, issuer="user")
    d = Dispatcher(e, agents, poll=30, runner=lambda *a: {}, validator_runner=lambda *a, **k: "recorded")
    d.dispatch_once()
    assert until(lambda: quiet(d), within=LIMIT)
    assert e.graph.get_state(ROOT) == State.VALIDATING and U.marks(e.graph)
    d.stop()
    e.stop()


# --- a fault of the system's that repeats ------------------------------------------------------------------------------

def _unreadable(monkeypatch, state, call=DELIVER):
    """Each session of a node makes `call`, and the system fails to read each one's end."""
    def model(cli):
        yield from ran(cli)
        out = yield from cli.call(call)
        assert out["accepted"] is True, out
        yield from cli.result("done")
    state["script"] = model
    monkeypatch.setattr(S, "_by_the_log", lambda *a: (_ for _ in ()).throw(RuntimeError("the log is unreadable")))


def _live(e, agents, llm):
    d = Dispatcher(e, agents, poll=0.1, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=llm),
                   validator_runner=lambda *a, **k: "recorded")
    d.start()
    return d


def _until_stopped(e, d, started, n):
    """The sessions so far once the project stops and all `d` began has run out — or once there are more than `n`."""
    assert until(lambda: e.stops.paused() or len(started) > n, within=LIMIT)
    assert until(lambda: quiet(d), within=LIMIT)
    return len(started)


@pytest.mark.parametrize("mode", [None, "auto"], ids=["no mode", "AUTO"])
@pytest.mark.parametrize("call", [DELIVER, CHALLENGE, {"signal": "BLOCK", "reason": "no key"}], ids=["DELIVER", "CHALLENGE", "BLOCK"])
def test_a_fault_that_repeats_stops_for_a_person_and_each_start_buys_one_round(tmp_path, stand, monkeypatch, mode, call):
    llm, started, state = stand
    e, agents, _ = project(tmp_path, mode=mode, parent=mode is None)
    tid = "root" if mode else "root.a"
    _unreadable(monkeypatch, state, call)
    d = _live(e, agents, llm)
    assert _until_stopped(e, d, started, 2) == 2 and e.stops.held_for_a_person(), len(started)
    assert f"{tid}: {call['signal']}" in e.stops.paused()["why"] and "the system failed" in e.stops.paused()["why"]
    TL.start_project(e, by="user")
    assert _until_stopped(e, d, started, 3) == 3 and e.stops.held_for_a_person(), len(started)
    d.stop()
    e.stop()


@pytest.mark.parametrize("mode", [None, "auto"], ids=["no mode", "AUTO"])
def test_a_restart_between_the_faults_is_no_first_one_again(tmp_path, stand, monkeypatch, mode):
    """The free round taken, its re-issue on the log, the server started anew, and the next fault stops."""
    llm, started, state = stand
    e, agents, _ = project(tmp_path, mode=mode, parent=mode is None)
    tid = ROOT if mode else TaskId("root.a")
    _unreadable(monkeypatch, state)
    with pytest.raises(RuntimeError):
        S.run_executor(e, tid, "exec-1", agents, _llm=llm)
    assert e.stops.paused() is None and len(started) == 1
    d = Dispatcher(e, agents, poll=30, runner=lambda *a: {"status": "stale"})
    I.answer_open_questions(e, agents, d._claim, d._release_after_answer, d._cap.closing, None, {})
    assert until(lambda: e.graph.get_state(tid) == State.OFFERED, within=LIMIT)
    e.wait_idle()
    d.stop()
    e.stop()
    e = make_engine(e.graph._storage, validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    row = e.audit_log(tid)[-1]
    assert row.signal == Signal.ASSIGN and "the system failed" in row.reason and row.by_system
    d = _live(e, agents, llm)
    assert _until_stopped(e, d, started, 2) == 2 and e.stops.held_for_a_person(), len(started)
    d.stop()
    e.stop()


@pytest.mark.parametrize("fresh", ["its contract", "a person's re-issue", "its executor", "the same"])
def test_a_version_the_system_did_not_re_issue_starts_afresh(tmp_path, stand, monkeypatch, fresh):
    llm, started, state = stand
    e, agents, base = project(tmp_path)
    agents.register("exec-2", "llm-executor", workdir=str(base), project="p")
    _unreadable(monkeypatch, state)
    with pytest.raises(RuntimeError):
        S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)
    I.settle(e, agents, ROOT, "unread", _issuer(e), None)
    who = "exec-2" if fresh == "its executor" else "exec-1"
    if fresh == "its contract":
        T.revise(e, "root", SPEC, agent=_issuer(e))
    elif fresh != "the same":
        T.reassign(e, "root", who)
    e.wait_idle()
    assert T.signal(e, "root", "ACCEPT", who)["accepted"]
    with pytest.raises(RuntimeError):
        S.run_executor(e, ROOT, who, agents, _llm=llm)
    assert len(started) == 2 and bool(e.stops.paused()) is (fresh == "the same"), e.stops.paused()
    assert U.marks(e.graph)["root"]["ended"]
    e.stop()


def test_a_re_issue_is_no_answer_to_the_block_it_re_issues(tmp_path, stand, monkeypatch):
    llm, _, state = stand
    e, agents, _ = project(tmp_path)
    _unreadable(monkeypatch, state, {"signal": "BLOCK", "reason": "no key"})
    with pytest.raises(RuntimeError):
        S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)
    I.settle(e, agents, ROOT, "unread", _issuer(e), None)
    assert block_answers_heard(e.audit_log(), ["root"]) == []
    e.stop()


def test_no_sweep_re_issues_between_the_fault_and_its_stop(tmp_path, stand, monkeypatch):
    """A sweep that met the move as held the moment it is so, the stop not yet written, re-issues nothing."""
    llm, started, state = stand
    recorded(monkeypatch, _late(COMMANDS))
    e, agents, _ = project(tmp_path)
    real, met, threads, asking = U.note, [], [], threading.Event()
    stopped = e.stops.paused_with_its_moves
    monkeypatch.setattr(e.stops, "paused_with_its_moves", lambda: (asking.set(), stopped())[1])

    def note(*a, **k):
        out = real(*a, **k)
        t = threading.Thread(target=lambda: met.append(I.settle(e, agents, ROOT, "unread", _issuer(e), None)))
        t.start()
        threads.append(t)
        # …the sweep has met the move held and asks whether the stop is written: its answer waits on the stop's lock
        assert until(lambda: asking.is_set() or not t.is_alive(), within=LIMIT)
        return out
    monkeypatch.setattr(U, "note", note)
    _run(e, agents, stand, DELIVER)
    [t.join(LIMIT) for t in threads]
    assert met == [{"status": "gone"}] and e.stops.paused() and e.graph.get_state(ROOT) == State.VALIDATING, met
    e.stop()


def test_a_move_not_read_clean_is_not_offered_to_be_signed_anyway(tmp_path, stand, monkeypatch):
    recorded(monkeypatch, _late(COMMANDS))
    e, agents, _ = project(tmp_path, parent=True)
    _run(e, agents, stand, DELIVER, tid=TaskId("root.a"))
    assert TL.unchecked_self_pass(e, TaskId("root.a"), "exec-1") == ""
    out = TL.signal(e, "root.a", "PASS", "exec-1")
    assert out["accepted"] is False and "confirm_needed" not in out and "session" in out["error"], out
    e.stop()
