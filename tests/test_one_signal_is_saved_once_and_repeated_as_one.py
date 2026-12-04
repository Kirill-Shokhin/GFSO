"""Where the engine's one answer to a move and a session's moves by the same verb meet: a move's state and row are saved
together or neither is anywhere, one list of undecided moves serves the doors and the system's senders, and an executor's
repeat is the move that stands — in its own version alone.

CONTROLS: keep the row in memory before the commit (`AuditLog.record`) → a failed commit leaves it there; read a state
moved off the log without `_off_the_log` → a memory store's move is told by its state; enter a system sender's move in no
list → a session's repeat makes a second row; refuse by the place before the undecided move is asked → it is not joined;
ask `standing` with no version → an old session's words are answered by the new version's row."""
from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

import gfso.delegate as D
import gfso.reports as R
import gfso.sessions as S
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.adapters import worktrees as W
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from gfso.engine.acts import SUPERSEDED, Act, Acts
from tests.cli_stand import git, moves, project, revise
from tests.support import signalled, LIMIT, HeldStep, REGISTER, criterion, make_engine, until
from tests.test_a_chat_delivery_is_the_tree_it_handed_in import _commit, _in_chat, _repo, _take

ROOT = TaskId("root")
SAID = {"result": "r", "self_validation": "PASS"}


@pytest.fixture
def sq(tmp_path):
    e = make_engine(SqliteStorage(str(tmp_path / "g.db")), validate_signals=True, state_timeout=0)
    e.start()
    T.create_task(e, "root", {"description": "w", "accepted_risks": REGISTER, "criteria": [criterion("g", "G holds")]},
                  assignee="exec-1")
    yield e
    e.stop()


@pytest.fixture
def worked(tmp_path):
    e, agents, _ = project(tmp_path)
    yield e, _place(e, agents)
    e.stop()


def _place(e, agents=None, ws=None):
    task = e.graph.get_task(ROOT)
    _, unjoined, ws = S._enter_workspace(e, agents, task, [task])
    return R.SessionPlace(e, "root", "exec-1", ws, S.generation_of_task(task), unjoined)


def _commit_fails(store, monkeypatch, after=lambda: None):
    """The store's COMMIT of a write that held a row of the log fails, as a full disk's does."""
    store = store._s                  # …under the engine's own watch of the plan (`PlanWatch`)
    real, rows = store._conn, []

    class Conn:
        def __getattr__(self, name):
            return getattr(real, name)

        def commit(self):
            if rows:
                rows.clear(), after()
                raise OSError("disk full")
            real.commit()
    append = store.append_audit
    monkeypatch.setattr(store, "append_audit", lambda row: (append(row), rows.append(row))[0])
    monkeypatch.setattr(store, "_conn", Conn())


def _nowhere(e, log):
    store = e.graph._storage
    assert len(e.audit_log()) == len(store.load_audit()) == log
    assert len(e.audit_log(ROOT)) == len([r for r in store.load_audit() if r["task_id"] == "root"])
    assert e.graph.get_state(ROOT).name == "OFFERED" and not store._conn.in_transaction
    assert store._conn.execute("SELECT state FROM tasks WHERE id='root'").fetchone()[0] == "OFFERED"


def test_a_failed_commit_leaves_neither_row_nor_state_in_memory_or_on_disk(sq, monkeypatch):
    log, seen, heard = len(sq.audit_log()), [], []
    sq.on_transition(lambda *_: heard.append(1))
    with monkeypatch.context() as m:
        _commit_fails(sq.graph._storage, m, lambda: seen.append(len(sq.audit_log())))
        out = T.signal(sq, "root", "ACCEPT", "exec-1")
    assert seen == [log], (out, "the row reached the store, and no reader saw it before its commit")
    assert out["undecided"] and out["accepted"] is None and out["state"] == "OFFERED" and not heard, out
    _nowhere(sq, log)
    out = T.signal(sq, "root", "ACCEPT", "exec-1")
    assert out["accepted"] and "already" not in out, out
    assert len(sq.audit_log()) == len(sq.graph._storage.load_audit()) == log + 1


def test_a_plan_change_undone_is_not_told_and_the_same_one_saved_is(sq, monkeypatch):
    told = lambda: sum("the plan changed" in m for m in lines)
    lines, real = [], sq._events.emit_info
    monkeypatch.setattr(sq._events, "emit_info", lambda kind, msg, *a, **k: (lines.append(msg), real(kind, msg, *a, **k))[1])
    again = lambda: sq.send_signal_sync(SignalData(
        signal=Signal.ASSIGN, task_id=ROOT, spec=sq.graph.get_task(ROOT).spec, source=sq.graph.issuer_of(ROOT),
        assignee=AgentId("exec-2")))
    with monkeypatch.context() as m:
        _commit_fails(sq.graph._storage, m)
        assert again() is None
    assert told() == 0 and str(sq.graph.get_task(ROOT).assignee) == "exec-1"
    assert not again().rejected and told() >= 1 and str(sq.graph.get_task(ROOT).assignee) == "exec-2"


@pytest.mark.parametrize("where", ["append_audit", "record"])
def test_where_state_and_row_are_one_write_no_node_moves_off_the_log(sq, monkeypatch, where):
    log = len(sq.audit_log())
    with monkeypatch.context() as m:
        m.setattr(sq._audit if where == "record" else sq.graph._storage, where, lambda *a: 1 / 0)
        out = T.signal(sq, "root", "ACCEPT", "exec-1")
    assert out["undecided"] and "Send it again" in out["why"] and "stands on no row" not in out["why"], out
    _nowhere(sq, log)
    assert T.signal(sq, "root", "ACCEPT", "exec-1")["accepted"]


def _waiting_out(e, monkeypatch, name: str) -> threading.Event:
    """Set once the thread `name` waits another's move out (`waited_out`): its waiting read on state, not on a pause."""
    at, real = threading.Event(), e.waited_out
    monkeypatch.setattr(e, "waited_out", lambda *a: (threading.current_thread().name == name and at.set(), real(*a))[1])
    return at


def test_a_system_senders_and_a_sessions_undecided_moves_are_one_list(worked, monkeypatch):
    e, place = worked
    held, got = HeldStep(e, lambda sd: sd.signal == Signal.CHALLENGE, monkeypatch), []
    sender = threading.Thread(target=lambda: got.append(e.send_signal_sync(
        SignalData(signal=Signal.CHALLENGE, task_id=ROOT, source=AgentId("exec-1"), reason="defect"))))
    sender.start()
    assert held.reached.wait(60)
    calls = R.SessionCalls(place)
    same = calls("signal", {"signal": "CHALLENGE", "reason": "defect"})
    other = calls("signal", {"signal": "BLOCK", "reason": "x"})
    assert same["undecided"] and same["sent"] is True and other["sent"] is False, (same, other)
    waits = _waiting_out(e, monkeypatch, "patient")
    patient = threading.Thread(target=lambda: got.append(
        R.move(e, "root", Signal.CHALLENGE, "exec-1", place, reason="defect")), name="patient")
    patient.start()
    assert until(lambda: waits.is_set() or not patient.is_alive(), within=LIMIT)
    assert waits.is_set() and patient.is_alive(), "a sender no client waits on waits the first one's outcome out"
    held.release()
    sender.join(LIMIT), patient.join(LIMIT)
    assert len(got) == 2 and len(moves(e, signal="CHALLENGE")) == 1
    assert next(g for g in got if isinstance(g, dict))["accepted"] is True
    assert len([a for a in e.audit_log(ROOT) if a.signal == Signal.CHALLENGE]) == 1


def test_a_system_sender_whose_earlier_twin_is_withdrawn_sends_its_own(worked, monkeypatch):
    e, place = worked
    twin = SignalData(signal=Signal.CHALLENGE, task_id=ROOT, source=AgentId("exec-1"), reason="defect", act=Act())
    e._undecided.beside(twin)
    got, waits = [], _waiting_out(e, monkeypatch, "patient")
    t = threading.Thread(target=lambda: got.append(R.move(e, "root", Signal.CHALLENGE, "exec-1", place, reason="defect")),
                         name="patient")
    t.start()
    assert until(lambda: waits.is_set() or not t.is_alive(), within=LIMIT)
    assert waits.is_set() and t.is_alive()
    twin.act.withdraw()
    t.join(LIMIT)
    assert got[0]["accepted"] is True and "already" not in got[0] and len(moves(e, signal="CHALLENGE")) == 1


@pytest.mark.parametrize("by", ["session", "text"])
def test_an_executors_repeated_deliver_is_answered_already_with_the_commit_that_stands(worked, monkeypatch, by):
    e, place = worked
    at = place.workspace[1]
    calls = R.SessionCalls(place)

    def deliver():
        return (calls("signal", {"signal": "DELIVER", **SAID}) if by == "session" else
                R.move(e, "root", Signal.DELIVER, "exec-1", place, **SAID))
    assert deliver()["accepted"]
    (entry,), log = moves(e), len(e.audit_log())
    (Path(at) / "more.txt").write_text("more\n")
    git(at, "add", "-A")
    git(at, "commit", "-q", "-m", "past the delivery")
    assert W.head(at) != entry.commit
    monkeypatch.setattr(W, "commit_all", lambda *a, **k: pytest.fail("committed"))
    out = deliver()
    assert out["accepted"] is True and out["already"] and entry.commit[:12] in out["delivered"], out
    assert len(e.audit_log()) == log and e.delivered(ROOT)[1] == entry.commit


def test_a_place_that_refuses_a_new_delivery_hides_no_undecided_one(worked, monkeypatch):
    e, place = worked
    held, calls = HeldStep(e, lambda sd: sd.signal == Signal.DELIVER, monkeypatch), R.SessionCalls(place)
    deliver = lambda **kw: calls("signal", {"signal": "DELIVER", **SAID, **kw}, ("make",) if kw or calls._acts else ())
    assert deliver()["sent"] is True
    again = deliver()
    assert again.get("undecided") and again["sent"] is True and "error" not in again, again
    held.release()
    assert len(moves(e)) == 1 and deliver()["already"]


def test_a_place_that_refuses_a_new_delivery_sends_none(worked):
    e, place = worked
    log = len(e.audit_log())
    out = R.SessionCalls(place)("signal", {"signal": "DELIVER", **SAID}, ("make",))
    assert out["accepted"] is False and "still running (make)" in out["error"] and "undecided" not in out, out
    assert len(e.audit_log()) == log


def test_words_said_under_another_version_repeat_nothing_of_this_one(worked):
    e, place = worked
    old = place.started_on
    revise(e)
    assert T.signal(e, "root", "ACCEPT", "exec-1")["accepted"] and T.signal(e, "root", "DELIVER", "exec-1", **SAID)["accepted"]
    log, now = len(e.audit_log()), e.graph.generation_of(ROOT)
    out = T.signal(e, "root", "DELIVER", "exec-1", _act=Act(under=now), **SAID)
    assert out["accepted"] and out["already"] and len(e.audit_log()) == log, out
    out = R.move(e, "root", Signal.DELIVER, "exec-1", place, **SAID)      # …its place says so, and nothing is written
    assert out["accepted"] is False and out["error"] == SUPERSEDED and len(e.audit_log()) == log, out
    out = T.signal(e, "root", "DELIVER", "exec-1", _act=Act(under=old), **SAID)
    assert out["accepted"] is False and SUPERSEDED in out["error"] and "already" not in out, out
    assert e.audit_log()[-1].rejected and len(moves(e)) == 1


def test_words_said_under_another_version_join_no_move_of_this_one(worked):
    e, place = worked
    sd = lambda under: SignalData(signal=Signal.BLOCK, task_id=ROOT, source=AgentId("exec-1"), reason="r", act=Act(under=under))
    revise(e)
    acts, first = Acts(e.graph), sd(e.graph.generation_of(ROOT))
    ask = lambda move: acts.enter(move, lambda _sd: None)
    assert ask(first) == (None, False, None)
    assert ask(sd(None)) == ask(sd(e.graph.generation_of(ROOT))) == (first, True, None)
    assert ask(sd(place.started_on)) == (first, False, None)


def test_a_move_under_another_version_is_in_no_list(worked, monkeypatch):
    """Sent to its refusal by the step, it is never there to be joined, nor told to wait for one of this version."""
    e, place = worked
    revise(e)
    listed = []
    monkeypatch.setattr(e._undecided, "enter", lambda *a: listed.append(a) or pytest.fail("listed"))
    out = T.signal(e, "root", "BLOCK", "exec-1", reason="r", _act=Act(under=place.started_on))
    assert out["accepted"] is False and SUPERSEDED in out["error"] and not listed, out


def test_a_session_whose_node_is_back_in_work_meanwhile_lands_no_delivery_without_a_commit(worked, monkeypatch):
    """A FAIL lands between the place's reading and the send: the delivery that read no commit is not sent."""
    e, place = worked
    place.started_on = None
    assert R.move(e, "root", Signal.DELIVER, "exec-1", place, **SAID)["accepted"]
    real = e.signalled

    def failed_meanwhile(sd, act=None):
        e.graph.update_task(ROOT, state=State.REWORKING)
        return real(sd, act)
    monkeypatch.setattr(e, "signalled", failed_meanwhile)
    log = len(e.audit_log())
    out = R.move(e, "root", Signal.DELIVER, "exec-1", place, **{**SAID, "result": "another"})
    assert out["accepted"] is False and "VALIDATING" in out["error"], out
    assert [(a.signal, a.rejected) for a in e.audit_log()[log:]] == [(Signal.DELIVER, True)], "its refusal is on the log"


def test_a_session_out_of_the_work_is_refused_on_the_log_once_its_place_unread(worked, monkeypatch):
    e, place = worked
    assert R.move(e, "root", Signal.BLOCK, "exec-1", place, reason="r")["accepted"]
    monkeypatch.setattr(W, "commit_all", lambda *a, **k: pytest.fail("committed"))
    asked, real = [], R.SessionPlace.__call__
    monkeypatch.setattr(R.SessionPlace, "__call__", lambda self, sig: (asked.append(sig), real(self, sig))[1])
    log = len(e.audit_log())
    out = R.SessionCalls(place)("signal", {"signal": "DELIVER", **SAID})
    assert out["accepted"] is False and "BLOCKED" in out["error"] and asked == ["DELIVER"], out
    assert [(a.signal, a.rejected) for a in e.audit_log()[log:]] == [(Signal.DELIVER, True)]


def test_a_move_its_caller_fixed_is_one_pass_whatever_opens_the_work(worked, monkeypatch):
    """Its Act is spent by the first pass: read anew with it, the move would be answered by that one's refusal for ever."""
    e, place = worked
    assert R.move(e, "root", Signal.BLOCK, "exec-1", place, reason="r")["accepted"]
    passes, real = [], TL._signal_once

    def opened(*a, **kw):
        passes.append(1)
        assert len(passes) < 3, "asked for ever"
        out = real(*a, **kw)
        e.graph.update_task(ROOT, state=State.EXECUTING)
        return out
    monkeypatch.setattr(TL, "_signal_once", opened)
    assert R.move(e, "root", Signal.DELIVER, "exec-1", place, **SAID)["accepted"] is False and passes == [1]


def _lost(e, monkeypatch, losing):
    """Each move of `losing`, in order, is withdrawn instead of sent — the engine never took it."""
    real = e.signalled

    def signalled(sd, act=None):
        if losing and sd.signal == losing[0]:
            losing.pop(0)
            act.withdraw()
            return act
        return real(sd, act)
    monkeypatch.setattr(e, "signalled", signalled)


def test_a_round_whose_accept_was_lost_starts_no_session_and_is_made_again(tmp_path, monkeypatch):
    """Its ACCEPT lost twice, its next one landing: the round is made again at each loss, and parked at none."""
    monkeypatch.setattr(D, "TORN_DELAY_S", 0)
    e, agents, _ = project(tmp_path)
    revise(e)
    ran = []

    class Text:
        calls = []

        def run_agent(self, *a, cwd=None, **kw):
            ran.append(e.graph.get_state(ROOT).name)
            return signalled(self, {"status": "delivered", "summary": "r", "self_validation": "PASS"})

        def tag_last(self, stage):
            pass
    losing = [Signal.ACCEPT, Signal.ACCEPT]      # …twice: no retry of the node is spent on either
    _lost(e, monkeypatch, losing)
    d = D.Dispatcher(e, agents, poll=30, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=Text()),
                     validator_runner=lambda *a, **k: None)
    until(lambda: (d.dispatch_once(), moves(e))[1], within=LIMIT)
    assert len(moves(e)) == 1 and not losing and ran == ["EXECUTING"], ran
    assert not e.parking.is_execution_parked(e.graph.get_task(ROOT))
    d.stop()
    e.stop()


def test_a_chat_naming_a_folder_inside_its_tree_is_refused_not_read_as_the_tree(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setattr("gfso.delegate.Dispatcher._validate_queued", lambda *a, **k: None)
    repo = _repo(tmp_path)
    e = _in_chat(tmp_path, repo)
    _take(e, repo)
    (repo / "sub").mkdir()
    (repo / "sub" / "f.txt").write_text("v1\n")
    _commit(repo, "sub/f.txt")
    log = len(e.audit_log())
    out = TL.TOOLS["signal"](e, "root", "DELIVER", "user", place=str(repo / "sub"), **SAID)
    assert out["accepted"] is False and "not the top of a git work tree" in out["error"] and len(e.audit_log()) == log, out
    e.stop()
