"""An authoring verb whose packet the engine did not take in time, is on, or failed at answers undecided, as `signal` does
(§12.11, §12.16: no refusal where nothing refused), at every door; and one stopped among its writes says which stand.
Measured 2026-12-03: it answered `refused` with a text saying it was not a refusal, and a second call made a second copy.

CONTROL: raise `Undecided` as a ValueError, send a repeat beside the packet it repeats, or leave a withdrawn split's
record standing — and these fail."""
from __future__ import annotations

import asyncio
import json
import threading

import pytest
from fastapi.testclient import TestClient

import gfso.delegate as DG
import gfso.driver as driver
import gfso.engine.loop as loop
import gfso.issuer as I
import gfso.tools as T
import gfso.tools_llm as TL
import gfso.validate as VAL
from gfso.api.server import create_app
from gfso.core.graph.model import admission_key, drops_key
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from gfso.engine.undecided import Undecided
from gfso.mcp.server import _bind
from tests import test_a_cycle_closed_by_checks_keeps_the_work as C
from tests import test_a_re_issued_dependency_does_not_stall_the_plan as P
from tests import test_one_session_carries_a_scope as S
from tests.support import HeldStep as _HeldStep, REGISTER, criterion, make_engine

CRIT = [criterion("f", "c")]
GATES = []


class HeldStep(_HeldStep):
    """…its gate open at the end of a test that failed holding it."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        GATES.append(self.gate)


def _node(_n, **kw):
    return {"description": _n, "criteria": [criterion(f"c_{_n}", _n)], **kw}


def _kid(name, **kw):
    return {"task_id": f"root.{name}", "spec": _node(name), "assignee": "user", "covers": ["f"], **kw}


@pytest.fixture
def bare(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    yield e
    while GATES:
        GATES.pop().set()
    e.stop()


@pytest.fixture
def e(bare):
    T.create_task(bare, "root", {"description": "x", "accepted_risks": REGISTER, "criteria": CRIT}, assignee="user")
    assert T.signal(bare, "root", "ACCEPT", "user")["accepted"]
    return bare


def _two(e):
    out = T.decompose(e, "root", [_kid("a"), _kid("b")], accepted_risks=REGISTER)
    assert isinstance(out, list), out
    e.wait_idle()


def _reads(e):
    _two(e)
    T.add_dependency(e, "root.a", "root.b", glue="g", check=[dict(criterion("z", "z")["check"][0])], agent="user")


def _dropped(e):
    _two(e)
    T.signal(e, "root.b", "CANCEL", "user", reason="r")
    assert T.signal(e, "root.b", "CONFIRM_CANCEL", "user", in_flight="none")["accepted"]


#: verb: (what stands before it, its call, the node its packet is of)
VERBS = {
    "create_task": (_two, dict(task_id="root.c", spec=_node("c"), assignee="user", parent_id="root", covers=["f"], agent="user"), "root.c"),
    "decompose": (lambda e: None, dict(parent_id="root", children=[_kid("a")], accepted_risks=REGISTER, agent="user"), "root.a"),
    "revise": (_two, dict(task_id="root.a", spec=_node("a", name="A", accepted_risks=[], scope=["s"]), agent="user"), "root.a"),
    "edit_criteria": (_two, dict(task_id="root.a", criteria=[criterion("c_a", "said anew")], agent="user"), "root.a"),
    "edit_accepted_risks": (_two, dict(task_id="root.a", accepted_risks=REGISTER, agent="user", register="packet"), "root.a"),
    "edit_scope": (_two, dict(task_id="root.a", scope=["out"], agent="user"), "root.a"),
    "reassign": (_two, dict(task_id="root.a", assignee="another", agent="user"), "root.a"),
    "reopen": (_dropped, dict(task_id="root.b", agent="user"), "root.b"),
    "add_dependency": (_two, dict(from_id="root.a", to_id="root.b", glue="g", agent="user",
                                  check=[dict(criterion("z", "z")["check"][0])]), "root.b"),
    "remove_dependency": (_reads, dict(from_id="root.a", to_id="root.b", agent="user"), "root.b"),
}


def _busy(e, monkeypatch):
    """The engine at a neighbour's step: nothing sent meanwhile is taken."""
    held = HeldStep(e, lambda sd: sd.task_id == "another", monkeypatch)
    e.send_signal(SignalData(signal=Signal.CANCEL, task_id=TaskId("another"), source=AgentId("user")))
    return held


def _undecided(out, sent, node=None):
    assert isinstance(out, dict) and out.get("undecided") is True and out["accepted"] is None and out["sent"] is sent, out
    assert not T.is_refusal(out) and not {"error", "refused", "unexpected"} & set(out) and out["why"], out
    assert node is None or out["task_id"] == node, out
    return out


def _said(how, out):
    want = {"withdrawn": "send it again", "held": "with the engine", "failed": "step failed"}[how]
    assert want in out["why"] and (how != "held" or "send it again" not in out["why"]), out


@pytest.mark.parametrize("how", ["withdrawn", "held", "failed"])
@pytest.mark.parametrize("verb", VERBS)
def test_every_authoring_verb_answers_undecided(e, monkeypatch, verb, how):
    before, kw, node = VERBS[verb]
    before(e)
    rows = len(e.audit_log())
    with monkeypatch.context() as m:
        held = None
        if how == "failed":
            m.setattr(loop, "transition", lambda *a: 1 / 0)
        else:
            held = _busy(e, m) if how == "withdrawn" else HeldStep(e, lambda sd: sd.task_id == node, m)
        out = TL.TOOLS[verb](e, **kw)
        if held:
            held.release()
    _said(how, _undecided(out, how != "withdrawn", node))
    landed = [a for a in e.audit_log()[rows:] if a.task_id == node and not a.rejected]
    assert len(landed) == (how == "held"), (landed, out)
    if how == "withdrawn":
        again = TL.TOOLS[verb](e, **kw)
        assert not T.is_refusal(again) and not (isinstance(again, dict) and again.get("undecided")), again


def test_a_roots_creation_is_undecided_and_names_the_id_it_made(bare, monkeypatch):
    held = HeldStep(bare, lambda sd: True, monkeypatch)
    out = _undecided(TL.TOOLS["create_task"](bare, spec=_node("r"), assignee="user"), True)
    held.release()
    assert [str(t.id) for t in bare.all_tasks()] == [out["task_id"]] and out["task_id"] in out["why"]


def test_the_go_is_undecided(bare, monkeypatch):
    monkeypatch.setattr(TL, "decompose_into",
                        lambda engine, *a, **k: engine.assign_task(TaskId("root"), T._spec_from(_node("r")), AgentId("user")))
    monkeypatch.setattr(loop, "transition", lambda *a: 1 / 0)
    bare.workforce.publish_executor_pool({"exec-1": None})      # …an executor to hold the goal its planner writes
    _undecided(TL.SYSTEM_TOOLS["auto_decompose"](bare, request="do it"), True, "root")


@pytest.mark.parametrize("verb, kw", [
    ("revise", dict(task_id="root", spec={"description": "x"}, agent="user")),
    ("edit_criteria", dict(task_id="root", criteria=CRIT, agent="a-stranger")),
    ("create_task", dict(task_id="root", spec=_node("r"), agent="user")),
    ("create_task", dict(task_id="k", spec=_node("k"), parent_id="nowhere", agent="user")),
    ("decompose", dict(parent_id="root", children=[_kid("a", covers=[])], accepted_risks=REGISTER, agent="user")),
    ("reopen", dict(task_id="root", agent="user"))])
def test_a_refusal_stays_a_refusal(e, verb, kw):
    out = TL.TOOLS[verb](e, **kw)
    assert T.is_refusal(out) and "undecided" not in out, out


# === the doors ===

def _http(e, verb, kw):
    r = TestClient(create_app(e)).post(f"/api/run/{verb}", json=kw)      # …no lifespan: its end would stop the held engine
    assert r.status_code == 200, (r.status_code, r.text)
    return r.json()


def _mcp(e, verb, kw):
    return asyncio.run(_bind(e, TL.TOOLS[verb])(**{k: v for k, v in kw.items() if k != "agent"}))


@pytest.mark.parametrize("door", [_http, _mcp])
@pytest.mark.parametrize("verb", ["create_task", "decompose", "revise", "edit_criteria"])
@pytest.mark.parametrize("how", ["withdrawn", "held"])
def test_the_doors_carry_it(e, monkeypatch, door, verb, how):
    before, kw, node = VERBS[verb]
    before(e)
    held = _busy(e, monkeypatch) if how == "withdrawn" else HeldStep(e, lambda sd: sd.task_id == node, monkeypatch)
    try:
        out = door(e, verb, kw)
    finally:
        held.release()
    _undecided(out, how == "held", node)


@pytest.mark.parametrize("served", [True, False])
@pytest.mark.parametrize("verb", ["create_task", "decompose", "revise", "edit_criteria"])
def test_the_command_line_exits_75(e, monkeypatch, capsys, verb, served):
    before, kw, node = VERBS[verb]
    before(e)
    if served:
        monkeypatch.setattr(driver, "_through_server", lambda name, fn, pos, k, project: _http(e, name, k))
    else:
        monkeypatch.setattr(driver, "_through_server", lambda *a: None)
        monkeypatch.setattr(driver, "build_engine_from_env", lambda **k: e)
        monkeypatch.setattr(driver.signin, "local_principal", lambda: None)
        monkeypatch.setattr(e, "wait_idle", lambda *a: None)
    held = _busy(e, monkeypatch)
    code = driver.run([verb, *(f"{k}={v if isinstance(v, str) else json.dumps(v)}" for k, v in kw.items())])
    held.gate.set()
    assert code == 75, capsys.readouterr().out


# === an act of several writes ===

def _split_stopped_at(e, monkeypatch, node, **kw):
    held = HeldStep(e, lambda sd: sd.task_id == node, monkeypatch)
    gives_up = e._answered
    monkeypatch.setattr(e, "_answered", lambda act, timeout: act.ended.wait(1) or gives_up(act, timeout))
    out = TL.TOOLS["decompose"](e, "root", [_kid("a"), _kid("b"), _kid("c")], accepted_risks=REGISTER, agent="user", **kw)
    return held, out


def test_a_split_stopped_in_the_middle_says_what_stands_and_its_repeat_makes_no_copy(e, monkeypatch):
    with monkeypatch.context() as m:
        held, out = _split_stopped_at(e, m, "root.b")
        _undecided(out, True, "root.b")
        assert out["stands"] == ["root.a, issued"] and out["not_made"][0] == "root.c" and "register" in out["not_made"][-1]
        assert "root.a, issued" in out["why"] and "root.c" in out["why"] and "same task ids" in out["why"], out
        held.release()
    assert e.graph.get_task(TaskId("root.c")) is None
    again = TL.TOOLS["decompose"](e, "root", [_kid("a"), _kid("b"), _kid("c")], accepted_risks=REGISTER, agent="user")
    assert isinstance(again, list), again
    e.wait_idle()
    assert sorted(str(t.id) for t in e.graph.get_active_children(TaskId("root"))) == ["root.a", "root.b", "root.c"]
    assert [len([a for a in e.audit_log(TaskId(k)) if not a.rejected]) for k in ("root.a", "root.b", "root.c")] == [1, 1, 1]
    assert e.graph.get_task(TaskId("root")).register.items


def test_a_split_whose_first_child_was_withdrawn_leaves_nothing(e, monkeypatch):
    with monkeypatch.context() as m:
        held = _busy(e, m)
        out = _undecided(TL.TOOLS["decompose"](e, "root", [_kid("a"), _kid("b", deps=[{"from": "root.a", "glue": "g"}])],
                                               accepted_risks=REGISTER, agent="user"), False, "root.a")
        held.release()
    assert out["stands"] == [] and out["not_made"] == ["what this call names of the split"], out
    assert json.loads(e.graph._storage.get_critique(admission_key("root")) or "[]") == []
    assert not e.graph.get_active_children(TaskId("root")) and not e.graph._storage.get_dep_edges()


def _drop(e):
    return TL.TOOLS["decompose"](e, "root", [], drops=["root.b"], accepted_risks=REGISTER, agent="user")


def _cancels(e, accepted=True):
    return [a for a in e.audit_log(TaskId("root.b")) if a.signal == Signal.CANCEL and a.rejected != accepted]


@pytest.mark.parametrize("taken", [True, False])
def test_a_dropped_childs_cancel_lands_at_its_own_pace_and_the_answer_says_so(e, monkeypatch, taken):
    _two(e)
    with monkeypatch.context() as m:
        held = HeldStep(e, lambda sd: sd.signal == Signal.CANCEL, m) if taken else _busy(e, m)
        out = _undecided(_drop(e), True, "root.b")
        assert "split, whole, without root.b" in out["stands"][0] and not out["not_made"], out
        assert "CANCEL of root.b is with the engine" in out["why"], out
        _undecided(_drop(e), True, "root.b")           # …the same drop again waits for that CANCEL: no second one
        held.release()
    e.wait_idle()
    assert e.graph.get_state(TaskId("root.b")) == State.CANCELLING
    assert len(_cancels(e)) == 1 and not _cancels(e, accepted=False)
    assert T.is_refusal(_drop(e))


def _failed_drop(e, monkeypatch):
    _two(e)
    real = loop.transition
    with monkeypatch.context() as m:
        m.setattr(loop, "transition", lambda st, sd, *a: 1 / 0 if sd.signal == Signal.CANCEL else real(st, sd, *a))
        out = _undecided(_drop(e), True, "root.b")
    assert "split, whole" in out["stands"][0] and "step failed" in out["why"], out
    assert e.graph.get_state(TaskId("root.b")) == State.OFFERED


@pytest.mark.parametrize("by", ["signal", "drop"])
def test_a_dropped_child_whose_cancel_never_landed_leaves_its_issuer_a_move(e, monkeypatch, by):
    _failed_drop(e, monkeypatch)
    assert "CANCEL" in T.available_actions(e, "root.b", agent="user")["actions"]
    if by == "signal":
        assert T.signal(e, "root.b", "CANCEL", "user", reason="r")["accepted"]
    else:
        assert isinstance(_drop(e), list)
    e.wait_idle()
    assert e.graph.get_state(TaskId("root.b")) == State.CANCELLING and len(_cancels(e)) == 1
    assert len(json.loads(e.graph._storage.get_critique(drops_key("root")))) == 1


@pytest.mark.parametrize("systems", [True, False])
def test_the_system_sends_again_the_cancel_of_a_child_its_re_admission_dropped(e, monkeypatch, systems):
    _failed_drop(e, monkeypatch)
    monkeypatch.setattr(DG, "system_issues", lambda *a: systems)
    DG.cancel_dropped(e, {})
    DG.cancel_dropped(e, {})
    e.wait_idle()
    assert [a.by_system for a in _cancels(e)] == [True] * systems and not _cancels(e, accepted=False)


def test_a_stopping_engines_cancel_is_said_as_not_known(e, monkeypatch):
    _two(e)
    held = _busy(e, monkeypatch)
    assert held.reached.wait(60)
    e._stop.set()
    out = _undecided(_drop(e), True, "root.b")
    held.gate.set()
    assert "its engine is stopping" in out["why"] and "will not be" not in out["why"] and "drops" in out["why"], out


def test_what_a_drop_replaces_is_handed_over_though_its_cancel_is_not_known(e, monkeypatch):
    _two(e)
    held = HeldStep(e, lambda sd: sd.signal == Signal.CANCEL, monkeypatch)
    real = e._answered
    monkeypatch.setattr(e, "_answered", lambda act, timeout: act.ended.wait(1) or real(act, timeout))
    out = TL.TOOLS["decompose"](e, "root", [{**_kid("b2"), "replaces": ["root.b"]}], drops=["root.b"],
                                accepted_risks=REGISTER, agent="user")
    held.release()
    _undecided(out, True, "root.b")
    assert e.replaced_by(TaskId("root.b")) == ["root.b2"]


def test_a_child_whose_first_step_failed_leaves_no_edge_to_a_node_never_made(e, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(loop, "transition", lambda *a: 1 / 0)
        _undecided(TL.TOOLS["decompose"](e, "root", [_kid("a"), _kid("b", deps=[{"from": "root.a", "glue": "g"}])],
                                         accepted_risks=REGISTER, agent="user"), True, "root.a")
    assert not e.graph._storage.get_dep_edges() and e.graph.get_task(TaskId("root.a")) is None


def test_a_childs_creation_says_what_the_same_call_does(e, monkeypatch):
    before, kw, node = VERBS["create_task"]
    before(e)
    held = HeldStep(e, lambda sd: sd.task_id == node, monkeypatch)
    out = _undecided(TL.TOOLS["create_task"](e, **kw), True, node)
    held.release()
    assert out["not_made"] == [] and "makes what is missing" not in out["why"], out
    assert "refused as of a node that exists" in out["why"], out
    assert T.is_refusal(TL.TOOLS["create_task"](e, **kw))


@pytest.mark.parametrize("mapped", [True, False])
def test_coverage_is_not_made_only_where_no_assign_carries_it(e, monkeypatch, mapped):
    held, out = _split_stopped_at(e, monkeypatch, "root.a") if not mapped else (None, None)
    if mapped:
        _two(e)
        T.edit_criteria(e, "root", [*CRIT, criterion("g", "more")], agent="user")
        e.wait_idle()
        held = HeldStep(e, lambda sd: sd.task_id == "root.c", monkeypatch)
        out = TL.TOOLS["decompose"](e, "root", [_kid("c")], agent="user", accepted_risks=REGISTER,
                                    mappings=[{"criterion_name": "g", "child_id": "root.a"}])
    held.release()
    _undecided(out, True)
    assert any("coverage" in x for x in out["not_made"]) is mapped, out


def test_an_edge_the_packet_did_not_reach_is_said(e, monkeypatch):
    _two(e)
    with monkeypatch.context() as m:
        held = HeldStep(e, lambda sd: sd.task_id == "root.b", m)
        out = TL.TOOLS["revise"](e, "root.b", {**_node("b", name="B", accepted_risks=[], scope=["s"]), "criteria": [
            criterion("c_b", "b"), {"name": "dep__a", "description": "g", "depends_on": "root.a"}]}, agent="user")
        held.release()
    _undecided(out, True, "root.b")
    assert out["not_made"] == ["the declared edge root.a → root.b"], out


def test_the_same_packet_sent_again_waits_for_the_first(e, monkeypatch):
    _two(e)
    before, kw, node = VERBS["edit_criteria"]
    rows = len(e.audit_log(TaskId(node)))
    held = HeldStep(e, lambda sd: sd.task_id == node, monkeypatch)
    _undecided(TL.TOOLS["edit_criteria"](e, **kw), True, node)
    _undecided(TL.TOOLS["edit_criteria"](e, **kw), True, node)
    held.release()
    assert len(e.audit_log(TaskId(node))) == rows + 1


def test_a_revision_that_lands_late_settles_what_it_settles(e, monkeypatch):
    _two(e)
    settled, done = [], threading.Event()
    monkeypatch.setattr(e, "_settled_revision", lambda tid: (settled.append(tid), done.set()))
    held = HeldStep(e, lambda sd: sd.task_id == "root.a", monkeypatch)
    _undecided(TL.TOOLS["revise"](e, **VERBS["revise"][1]), True, "root.a")
    assert not settled
    held.release()
    assert done.wait(60) and settled == ["root.a"]


# === the system's own callers ===

def test_the_machine_issuer_hears_undecided_and_acts_on_no_refusal(e, monkeypatch):
    _two(e)
    e.emit_info = lambda src, msg, *a, **k: said.append(msg)
    said = []
    held = _busy(e, monkeypatch)
    monkeypatch.setattr(I, "moves_for", lambda *a: ("revise_child",))
    move = {"move": "revise_child", "child_id": "root.a", "justification": "w",
            "criteria": [criterion("c_a", "a"), criterion("more", "m")]}
    with pytest.raises(Undecided):
        I.apply_move(e, TaskId("root"), "repair", "user", move)

    class Agents(dict):
        def list(self):
            return self
    ledger, over, ended = {}, threading.Event(), set()
    monkeypatch.setattr(I, "_watched", lambda *a: [(TaskId("root"), "repair")])
    monkeypatch.setattr(I, "system_mover", lambda *a: "user")
    monkeypatch.setattr(I, "open_questions", lambda e: [(TaskId("root"), "repair")])
    asked = []
    monkeypatch.setattr(I, "settle", lambda *a: (asked.append(1), I.apply_move(e, TaskId("root"), "repair", "user", move))[1])
    I.answer_open_questions(e, Agents(), lambda k: True, lambda *a, **k: over.set(), threading.Semaphore(), None, ledger,
                            ended=ended)
    assert over.wait(60)
    held.release()
    assert asked == [1] and not ended and [n for _w, _at, n in ledger.values()] == [0], ledger
    assert any("not known yet" in s for s in said) and not any("REFUSED" in s or "FAILED" in s or "moved nothing" in s for s in said), said


def test_a_refine_that_is_undecided_is_no_refine_that_applied(e, monkeypatch):
    verbs = type("V", (), {"refine": staticmethod(lambda engine, node: {"undecided": True, "sent": True, "why": "w"})})
    monkeypatch.setattr(I, "held_by_a_holder", lambda *a: False)
    with pytest.raises(Undecided, match="w"):
        I._refine(e, e.graph.get_task(TaskId("root")), "user", {}, "", verbs)


def test_the_reopen_sweep_hears_undecided(e, monkeypatch):
    _dropped(e)
    said = []
    row = type("R", (), {"open": True, "at": e.graph.get_task(TaskId("root.b")), "node": "root.b"})
    monkeypatch.setattr(DG, "refuted_reading", lambda *a: [row])
    monkeypatch.setattr(DG, "refuted_passes", lambda *a: [])
    monkeypatch.setattr(DG, "reopen_is_the_systems", lambda *a: True)
    monkeypatch.setattr(e, "emit_info", lambda src, msg, *a, **k: said.append(msg))
    held = HeldStep(e, lambda sd: sd.task_id == "root.b", monkeypatch)
    DG.reopen_refuted_passes(e, {})
    DG.reopen_refuted_passes(e, {})
    held.release()
    assert len(said) == 2 and all("not known yet" in s and "refused —" not in s for s in said), said
    assert e.graph.get_task(TaskId("root.b")).reopens == 1 and len(
        [a for a in e.audit_log(TaskId("root.b")) if a.signal == Signal.ASSIGN]) == 2


def _unknown_once(e, monkeypatch, verb):
    """`e.<verb>` ends undecided, its packet withdrawn, the first time."""
    real, met = getattr(e, verb), []
    monkeypatch.setattr(e, verb, lambda *a, **k: real(*a, **k) if met else (met.append(1), (_ for _ in ()).throw(
        Undecided("w", False, str(a[0]))))[1])


def test_a_split_off_repeated_finds_the_sibling_it_made(monkeypatch):
    e, root = C._cycle()
    _unknown_once(e, monkeypatch, "revise")
    with pytest.raises(Undecided, match="root.preproc_whole, issued"):
        I.apply_move(e, root.id, "repair", str(root.assignee), C._move())
    ok, why = I.apply_move(e, root.id, "repair", str(root.assignee), C._move(child={"name": "another"}))
    e.wait_idle()
    assert ok, why
    assert sorted(str(k.id) for k in e.graph.get_active_children(root.id)) == ["root.a", "root.b", "root.preproc_whole"]
    assert [c.name for c in e.graph.get_task(TaskId("root.a")).spec.criteria] == ["macros"]
    e.stop()


def test_a_split_off_takes_no_part_that_only_carries_the_same_check(monkeypatch):
    e, root = C._cycle()
    ran = [c for c in T.get_task(e, "root.a")["criteria"] if c["name"] in C._move()["items"]]
    out = T.decompose(e, "root", [{"task_id": "root.c", "covers": ["g"], "assignee": "exec-2",
                                   "spec": {"name": "c", "criteria": ran}}])
    assert "error" not in str(out), out
    e.wait_idle()
    ok, why = I.apply_move(e, root.id, "repair", str(root.assignee), C._move())
    e.wait_idle()
    assert ok, why
    assert {str(k.id) for k in e.graph.get_active_children(root.id)} == {
        "root.a", "root.b", "root.c", "root.preproc_whole"}
    e.stop()


@pytest.mark.parametrize("verb", ["add_dependency", "revise"])
@pytest.mark.parametrize("name", ["lexer", "tokens"])
def test_a_promotion_repeated_finds_the_producer_it_made(monkeypatch, verb, name):
    e = P._plan()
    for sig in ("ACCEPT", "BLOCK"):
        T.signal(e, "root.x", sig, "w", reason="no lexer")
    e.wait_idle()
    _unknown_once(e, monkeypatch, verb)
    x = lambda: e.graph.get_task(TaskId("root.x"))
    lexer = lambda n: {"child": {"name": n, "description": "d", "criteria": [criterion("l1", "it lexes")]}}
    if verb == "revise":
        # …the edge's own deadline re-issues the blocked node before the second write: kept blocked, the second is met
        monkeypatch.setattr(e, "add_dependency", lambda *a, **k: None)
    with pytest.raises(Undecided, match="root.lexer, issued"):
        I._promote(e, x(), "lead", lexer("lexer"), "w", None)
    ok, why = I._promote(e, x(), "lead", lexer(name), "w", None)
    assert ok, why
    assert sorted(str(k.id) for k in e.graph.get_active_children(TaskId("root"))) == ["root.lexer", "root.x", "root.y"]
    e.stop()


def test_an_added_child_repeated_makes_no_second(monkeypatch):
    e = P._plan()
    root = e.graph.get_task(TaskId("root"))
    kid = {"child": {"name": "z", "criteria": [criterion("z1", "Z")], "covers": ["a"]}}
    assert I._add_child(e, root, "lead", kid, "w", None)[0]
    ok, why = I._add_child(e, e.graph.get_task(TaskId("root")), "lead", kid, "w", None)
    assert not ok and "root.z exists" in why
    assert len(e.graph.get_active_children(TaskId("root"))) == 3
    e.stop()


def _scope_delivered(tmp_path):
    e, agents = S._project(tmp_path)
    S._drive(e, S._dispatcher(e, agents, S._LLM(S._delivered("root.a", "root.b", "root")), S._NeverAnswers(), []),
             lambda: e.graph.get_state(TaskId("root")) == State.VALIDATING, rounds=40)
    return e, agents


def test_a_re_presentation_not_known_yet_leaves_its_node_waiting_and_the_scope_is_signed_on(tmp_path, monkeypatch):
    e, _ = _scope_delivered(tmp_path)
    e.record_exec_verdict(TaskId("root.a"), "FAIL", ["a_ok"], "val-1", per_criterion=[S._entry("root.a", "a_ok", "fail")],
                          require_probe=True)
    assert DG._signal(e, TaskId("root.a"), Signal.FAIL, "exec-1", failed_criteria=("a_ok",), reason="r")
    _unknown_once(e, monkeypatch, "revise")
    said = VAL._sign_scope(e, e.graph.get_task(TaskId("root")), {
        "root.b": {"verdict": "PASS", "failed_criteria": []}}, "val-1", True)
    e.wait_idle()
    assert said == "rejected" and e.graph.get_state(TaskId("root.b")) == State.VALIDATING
    assert any("not known yet" in r["message"] for r in e.pipeline_log())
    VAL._sign_scope(e, e.graph.get_task(TaskId("root")), {"root.b": {"verdict": "PASS", "failed_criteria": []}}, "val-1", True)
    e.wait_idle()
    assert e.graph.get_state(TaskId("root.b")) == State.OFFERED
    e.stop()


def test_a_pass_held_by_a_part_outside_hears_undecided(e, monkeypatch):
    t = e.graph.get_task(TaskId("root"))
    _unknown_once(e, monkeypatch, "revise")
    assert VAL._represent(e, t, "user", {"root.late"}) is None


def test_a_hand_over_not_known_yet_moves_the_other_splits_and_says_what_it_left(e, monkeypatch):
    """Two replaced nodes of two splits: the first's re-admission is not known, the second's still runs."""
    tasks = {k: type("N", (), {"parent_id": TaskId(p), "state": State.EXECUTING, "id": TaskId(k)})()
             for p, k in (("root.p", "k1"), ("root.q", "k2"), ("", "root.p"), ("", "root.q"))}
    eng = type("E", (), {"graph": type("G", (), {"get_task": staticmethod(lambda i: tasks[str(i)])})(),
                         "record_replacement": lambda *a: None, "replaces": lambda *a: []})()
    ran = []
    monkeypatch.setattr(T, "_repointed", lambda *a: [{"task_id": f"reader-of-{a[1].id}"}])
    monkeypatch.setattr(T, "_readers", lambda *a: [])

    def _made(engine, home, moved):
        ran.append(home)
        if home == "root.p":
            raise Undecided("w", False, "reader-of-root.p")
    monkeypatch.setattr(T, "decompose", _made)
    with pytest.raises(Undecided) as u:
        T._hand_over(eng, type("N", (), {"id": TaskId("root")})(), {"k1": "c1", "k2": "c2"})
    assert ran == ["root.p", "root.q"] and "reader-of-root.p of root.p's split" in u.value.why
