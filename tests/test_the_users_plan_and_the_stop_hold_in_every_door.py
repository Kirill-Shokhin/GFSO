"""A plan the user handed in is theirs at every node, and a stop starts nothing — at every door (critic over f622997).

Under AUTO a node of the user's plan takes additions only, as the root's goal does: a re-issued contract keeps its
criteria, an accepted dispute below the root re-pins nothing (a part's expected output re-pinned to what the build
printed contradicted the root's own, GB_sql_database_tne9fg736), and `promote` adds no child to the user's split. A
session that waited for its slot starts nothing once the run is stopped, so `stopped` is not read while one is still to
come; the plan review and the scope validation are in flight for every reader; and a stop the system sets names the
user's way out."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import gfso.delegate as D
from gfso import issuer as I, tools as T, tools_llm as TL
from gfso.core.types import Mode, Signal, SignalData, State, TaskId
from gfso.delegate import Dispatcher
from gfso.engine.validation import users_criteria, users_plan
from gfso.inflight import in_flight
from tests.support import criterion
from tests.test_delegate import _agents
from tests.test_the_mode_decides_who_holds_what import _FakeLLM, _admit, _engine, _kid
import gfso.validate as VAL


def _users_part():
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]})
    _admit(e, "root", _kid("root.part", ["g"], criterion("k", "K holds")))
    return e, e.graph.get_task(TaskId("root.part"))


def test_a_plan_handed_in_open_is_a_draft_not_the_users_plan(monkeypatch):
    """`open_plan` hands a spec in as a draft the system may repair (the run that polishes a plan); without it the plan
    is the user's. The author, 2026-10-25: «пока план полируется оставлять открытым возможность менять»."""
    def built(engine, request, root_id, **kw):
        T.TOOLS["create_task"](engine, root_id, {"description": "the goal", "criteria": [criterion("g", "G holds")]})
        return SimpleNamespace(root_id=TaskId(root_id), holes=[], stats={}, d_md="", undecided_obligations=[], note="")
    monkeypatch.setattr(TL, "decompose_into", built)
    for open_plan, users in ((False, True), (True, False)):
        e = _engine(Mode.AUTO)
        TL.auto_decompose(e, "the goal", spec={"name": "p"}, open_plan=open_plan)
        assert users_plan(e.graph) is users, (open_plan, users_plan(e.graph))


def test_a_reissued_contract_of_the_users_part_keeps_its_criteria():
    e, part = _users_part()
    loose = [{"name": "k", "description": "K, loosened", "check": [
        {"behaviour": "b", "command": "test -d . && echo 0", "expect": "0"}]}]
    assert I.spec_with(part, loose, additions_only=False).criteria[0].description == "K, loosened"
    e.give_users_plan("root")
    assert users_criteria(e.graph, part), "every node of the user's plan is the user's"
    spec = I.spec_with(part, loose, additions_only=users_criteria(e.graph, part))
    assert spec.criteria[0].description == "K holds", "the system adds to the user's part, never rewrites it"
    e.stop()


def test_promote_is_not_offered_into_the_users_plan():
    e, part = _users_part()
    assert "promote" in I.moves_for(e, part, "external")
    e.give_users_plan("root")
    assert "promote" not in I.moves_for(e, part, "external")
    e.stop()


def test_the_system_never_cuts_the_users_plan_a_cancel_there_stops_the_run():
    """The other half of `promote`'s rule: the system may add to the user's plan, never cut it. An issuer cancelled a
    part whose offer lapsed while its producer worked (GB_c_compiler_tnj930660); with no `cancel` at all a part that
    really cannot be carried churned to its deadlines (critic over f96e6f8, D). So `cancel` stays offered and STOPS the
    run with the issuer's reason; no Dep is dropped and nothing is promoted."""
    e, part = _users_part()
    e.give_users_plan("root")
    for question in I.QUESTIONS:
        moves = I.moves_for(e, part, question)
        assert "drop_dependency" not in moves and "promote" not in moves, (question, moves)
    assert "cancel" in I.moves_for(e, part, "escalation")
    assert "cancel" not in I.moves_for(e, e.graph.get_task(TaskId("root")), "escalation"), "the AUTO root: the user's"
    state = part.state
    ok, why = I._cancel(e, part, "exec-1", {}, "the parser cannot meet k on this input set", None)
    assert ok and e.stops.paused() and "cannot be carried" in e.stops.paused()["why"] and "the parser cannot meet k" in why
    assert e.graph.get_task(TaskId("root.part")).state == state, "no CANCEL was signalled: the plan is untouched"
    e.stop()


def test_the_issuer_is_told_a_cancel_on_the_users_plan_stops_the_run():
    e, part = _users_part()
    e.give_users_plan("root")
    assert "STOPS the whole run" in I.issuer_context(e, part.id, "escalation")
    e.stop()


def test_a_session_waiting_for_its_slot_starts_nothing_once_stopped(tmp_path):
    e, _ = _users_part()
    d = Dispatcher(e, _agents(tmp_path, ("exec-1", "llm-executor")), max_concurrent=1)
    d._seen.add("b#round")
    d._cap.opening.acquire()                      # a holds the one slot
    ran, stopped = [], []

    def b():
        with d._slot(d._cap.opening, "b#round") as go:
            (ran if go else stopped).append(1)
    t = threading.Thread(target=b)
    t.start()
    time.sleep(0.2)
    assert not ran, "b waits for the slot"
    TL.TOOLS["stop_project"](e, why="w", by="u")
    d._cap.opening.release()                      # a finished
    t.join(60)
    assert not ran and stopped, "b started nothing after the stop"
    assert "b#round" not in d._seen, "its claim is free: the start dispatches it again"
    assert TL.run_state(e)["state"] == "stopped"
    d._cap.opening.acquire()                      # the slot came back
    d._cap.opening.release()
    e.stop()


def test_the_plan_review_and_the_scope_validation_are_in_flight(monkeypatch):
    e, _ = _users_part()
    assert D.ISSUER_VERBS.review is not TL.review_decomposition
    seen = D._in_flight_as("review_decomposition", lambda engine, node: [w["verb"] for w in in_flight()])(e, "root")
    assert seen == ["review_decomposition"]
    got = []
    monkeypatch.setattr(VAL, "_which_instrument_validates", lambda *a: "val-1")
    monkeypatch.setattr(VAL, "_standing_verdicts", lambda *a: {})
    monkeypatch.setattr(VAL, "validator_workdir", lambda *a, **k: ".")
    monkeypatch.setattr(e, "scope_members", lambda tid: [SimpleNamespace(id="root.part",
                                                                         state=SimpleNamespace(name="VALIDATING"))])
    monkeypatch.setattr(VAL, "validate_scope", lambda *a, **k: got.append([w["verb"] for w in in_flight()])
                        or {"inflight": True})
    VAL.auto_validate_scope(e, TaskId("root"), SimpleNamespace(get=lambda a: {}))
    assert got == [["validate_scope"]]
    e.stop()


def test_a_stop_the_system_sets_names_the_users_way_out(monkeypatch):
    e, _ = _users_part()
    e.give_users_plan("root")
    monkeypatch.setattr(I, "_still_open", lambda *a: True)
    I.settle(e, None, TaskId("root"), "repair", "exec-1", verbs=None)
    why = e.stops.paused()["why"]
    assert "auto_decompose" in why and "set_mode" in why and "start_project" in why, why
    e.stop()


def test_a_stop_names_the_refutation_that_stands(monkeypatch):
    """A stop on the plan's ORDER printed the q_D wording («FAILED on criteria its children cover») — the generic ask
    — while what stood was a dependency against the order (GB_sql_database_tng5od544, 05:42): the user re-plans from
    this line, so it says what contact refuted."""
    e, _ = _users_part()
    e.give_users_plan("root")
    monkeypatch.setattr(I, "_still_open", lambda *a: True)
    monkeypatch.setattr(e, "decomposition_refuted", lambda t: None)
    monkeypatch.setattr(e, "dep_order_refuted", lambda t: "root.select_core waits on root.joins — the plan's order is "
                                                          "refuted by contact; reshape the split")
    I.settle(e, None, TaskId("root"), "repair", "exec-1", verbs=None)
    why = e.stops.paused()["why"]
    assert "root.select_core waits on root.joins" in why and "children cover" not in why, why
    e.stop()


def test_a_stop_over_a_cancelled_producer_names_it(monkeypatch):
    """The third way a repair is owed — a child waiting on a producer that was cancelled — refutes neither the split nor
    its order, and its stop printed the q_D wording again (critic over ad639bc)."""
    e, _ = _users_part()
    e.give_users_plan("root")
    monkeypatch.setattr(I, "_still_open", lambda *a: True)
    for refuted in ("decomposition_refuted", "dep_order_refuted"):
        monkeypatch.setattr(e, refuted, lambda t: None)
    monkeypatch.setattr(I, "_cancelled_producers", lambda engine, k: ["root.gone"] if str(k.id) == "root.part" else [])
    I.settle(e, None, TaskId("root"), "repair", "exec-1", verbs=None)
    why = e.stops.paused()["why"]
    assert "root.part waits on root.gone, cancelled" in why and "children cover" not in why, why
    e.stop()


def test_an_accepted_dispute_does_not_re_pin_a_check_of_the_users_part():
    """Below the root of the user's plan an accepted dispute may only add: re-pinned to what a build printed, a part's
    expected output contradicted the root's and the root failed on it to the ceiling (GB_sql_database_tne9fg736 09:30)."""
    e, part = _users_part()
    e.give_users_plan("root")
    ex = str(part.assignee)
    T.signal(e, "root.part", "ACCEPT", ex)
    T.signal(e, "root.part", "CHALLENGE", ex, reason="criterion k: its check expects the wrong output")
    e.wait_idle()
    (p,) = e.graph.get_task(TaskId("root.part")).spec.criteria[0].check
    llm = _FakeLLM({"decision": "accept", "justification": "the build prints 1", "criteria": [
        {"name": "k", "description": "K holds", "check": [{"behaviour": p.behaviour, "command": p.command,
                                                           "expect": "what the build printed"}]}]})
    out = I.answer_the_challenge(e, TaskId("root.part"), str(e.graph.issuer_of(TaskId("root.part"))), _llm=llm)
    assert out["status"] != "accepted", out
    assert e.graph.get_task(TaskId("root.part")).spec.criteria[0].check[0].expect == p.expect
    e.stop()


def test_a_cancel_on_the_users_plan_takes_over_a_stop_the_system_would_lift():
    """A stop by the account's limit lifts by itself; skipped behind it, the issuer's verdict that the plan cannot be
    carried was lost with the lift (critic over bc5fca4)."""
    e, part = _users_part()
    e.give_users_plan("root")
    e.stops.pause("system", "the account's limit", until=time.time() + 3600)
    I._cancel(e, part, "exec-1", {}, "k cannot be met", None)
    assert "cannot be carried" in e.stops.paused()["why"] and "until" not in e.stops.paused()
    e.stop()


def test_a_part_whose_offer_lapsed_is_continued_never_cancelled():
    """GB_c_compiler_tnj930660: parts' offers lapsed while their producer worked and the issuer cancelled one — on the
    user's plan the run's stop. A lapse is an abstention recorded without its reason (§12.9) and shows nothing
    infeasible: the engine reads the route off the log, offers no `cancel` there, and the packet says why."""
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]})
    _admit(e, "root", _kid("root.a", ["g"], criterion("ka", "A holds")),
           _kid("root.b", ["g"], criterion("kb", "B holds"), {"name": "dep__a", "description": "a's result",
                                                               "depends_on": "root.a"}))
    e.give_users_plan("root")
    b = e.graph.get_task(TaskId("root.b"))
    assert b.state == State.OFFERED
    e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=b.id, visit=(b.state, b.state_entered_at)))
    b = e.graph.get_task(TaskId("root.b"))
    assert b.state == State.ESCALATED
    assert "cancel" not in I.moves_for(e, b, "escalation") and "reassign" in I.moves_for(e, b, "escalation")
    assert "its contract never started" in I.issuer_context(e, b.id, "escalation")
    # …read off how it ENTERED the decision: a producer passing while the issuer's turn waited changes nothing about the
    # lapse (critic over 2d7a0e5)
    e.graph.get_task(TaskId("root.a")).state = State.DONE
    assert "cancel" not in I.moves_for(e, b, "escalation")
    e.stop()
