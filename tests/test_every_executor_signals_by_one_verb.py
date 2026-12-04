"""An executor makes its moves by the same `signal` and the same code behind it in a chat and in a session the system
runs, in solo, semi and auto, on the host and in a container (the author: «ендпоинты должны быть одинаковы в любом режиме
и месте»; §10.4, §11.2).

CONTROLS: sign a session's, or a consent's move by `issuer.signal_ok` → its move is not the verb's;
skip `SessionPlace`'s `_not_handed_in` → an unjoined whole is delivered; drop its `_recorded` → no commit on the record."""
from __future__ import annotations

import inspect
import json
import threading

import pytest

import gfso.reports as R
import gfso.sessions as S
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.adapters import worktrees as W
from gfso.core.types import Mode, TaskId
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.delegate import Dispatcher
from gfso.engine import loop
from tests.cli_stand import DELIVER, git, moves, project, recorded, revise, stand  # noqa: F401 — a fixture
from tests.support import signalled, LIMIT, REGISTER, criterion, dispatch_and_wait, make_engine, until
from tests.test_a_chat_delivery_is_the_tree_it_handed_in import _commit, _in_chat, _repo, _take

ROOT = TaskId("root")


@pytest.fixture
def verb(monkeypatch):
    """Every move that came by the verb's own code: (node, signal, signer)."""
    said, real = [], T.signal

    def spy(engine, task_id, signal, source, **kw):
        said.append((str(task_id), str(signal), str(source)))
        return real(engine, task_id, signal, source, **kw)
    spy.__signature__ = inspect.signature(real)
    monkeypatch.setattr(TL._tools, "signal", spy)
    return said


def _delivers(cli):
    (cli.cwd / "out.txt").write_text("G\n")
    out = yield from cli.call(DELIVER)
    assert out["accepted"] is True, out
    yield from cli.result("done")


@pytest.mark.parametrize("contained", [False, True])
@pytest.mark.parametrize("mode", [None, Mode.SOLO, Mode.SEMI, Mode.AUTO])
def test_a_session_signals_by_the_verb_in_every_mode_and_place(tmp_path, stand, verb, monkeypatch, mode, contained):
    llm, started, state = stand
    if contained:
        recorded(monkeypatch, [])
    e, agents, _ = project(tmp_path, mode, parent=mode == Mode.SEMI)     # …semi: the system executes below its boundary
    tid = TaskId("root.a" if mode == Mode.SEMI else "root")
    holder = str(e.graph.get_task(tid).assignee)
    state["script"], verb[:] = _delivers, []
    assert S.run_executor(e, tid, holder, agents, _llm=llm)["status"] == "delivered"
    assert verb == [(str(tid), "DELIVER", holder)] and len(started) == 1
    (entry,) = moves(e, tid)
    assert entry.commit and str(entry.source) == holder and git(started[0].cwd, "show", f"{entry.commit}:out.txt") == "G"
    assert "--mcp-config" in started[0].argv and "sdk" in started[0].argv[started[0].argv.index("--mcp-config") + 1]
    e.stop()


def test_the_dispatchers_accept_comes_by_the_verb_too(tmp_path, verb):
    e, agents, _ = project(tmp_path)
    revise(e)
    verb.clear()

    class Session:
        calls = []

        def run_agent(self, *a, cwd=None, **kw):
            return signalled(self, {"status": "delivered", "summary": "done", "self_validation": "PASS"})

        def tag_last(self, stage):
            pass
    d = Dispatcher(e, agents, poll=30, runner=lambda en, t, ex, ag: S.run_executor(en, t, ex, ag, _llm=Session()))
    n = len(moves(e))
    dispatch_and_wait(d, e, lambda: len(verb))
    assert [(s, w) for _, s, w in verb] == [("ACCEPT", "exec-1"), ("DELIVER", "exec-1")]
    assert len(moves(e)) == n + 1 and moves(e)[-1].commit and moves(e, signal="ACCEPT")[-1].commit
    d.stop()
    e.stop()


@pytest.mark.parametrize("call", [{"signal": "ACCEPT"}, {"signal": "CHALLENGE", "reason": "why"}], ids=["ACCEPT", "CHALLENGE"])
def test_a_consent_comes_by_the_verb(tmp_path, stand, verb, call):
    llm, _, state = stand
    e, agents, _ = project(tmp_path)
    revise(e)
    verb.clear()

    def model(cli):
        out = yield from cli.call(call)
        assert out["accepted"] is True, out
        yield from cli.result("done")
    state["script"] = model
    S.run_consent(e, ROOT, "exec-1", agents, _llm=llm)
    assert verb == [("root", call["signal"], "exec-1")] and moves(e, signal=call["signal"])
    e.stop()


def test_a_chats_record_and_a_sessions_hold_the_same_fields(tmp_path, stand, verb, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "chat.json"))
    monkeypatch.setattr(Dispatcher, "_validate_queued", lambda *a, **k: None)
    repo = _repo(tmp_path)
    c = _in_chat(tmp_path, repo)
    _take(c, repo)
    (repo / "f.txt").write_text("v1\n")
    _commit(repo, "f.txt")
    assert TL.TOOLS["signal"](c, "root", "DELIVER", "user", result="r", self_validation="PASS", build="")["accepted"]
    llm, _, state = stand
    e, agents, _ = project(tmp_path / "s")
    state["script"] = _delivers
    S.run_executor(e, ROOT, "exec-1", agents, _llm=llm)

    def held(entry):
        return {k for k, v in vars(entry).items() if v not in (None, "", (), False)} - {"via", "repository"}
    assert held(moves(c)[0]) == held(moves(e)[0])
    assert [s for _, s, _ in verb if s == "DELIVER"] == ["DELIVER", "DELIVER"]
    c.stop()
    e.stop()


def test_the_sessions_tool_is_the_verb_cut_to_its_own_words():
    tool = next(t for t in R.tools_of(R.MOVES) if t["name"] == "signal")
    own = set(tool["inputSchema"]["properties"])
    chats = set(inspect.signature(TL.TOOLS["signal"]).parameters)
    assert own < chats and not own & {"task_id", "source", "place", "project"}
    assert set(t["name"] for t in R.tools_of(R.MOVES)) <= set(TL.TOOLS), "no verb but the chat's"


HELD = {"merge": lambda m: m.setattr(W, "merging", lambda *a, **k: True),
        "unjoined": lambda m: m.setattr(R, "still_unjoined", lambda *a: ["root.b"]),
        "nested": lambda m: m.setattr(W, "nested", lambda *a, **k: ["inner"]),
        "unstaged": lambda m: m.setattr(W, "commit_all", lambda *a, **k: (_ for _ in ()).throw(W.NotStaged("no files")))}


@pytest.mark.parametrize("why, said", [("merge", "merge left unfinished"), ("unjoined", "root.b"), ("nested", "inner"),
                                       ("unstaged", "no files"), ("running", "still running (make)"),
                                       ("superseded", "superseded")])
def test_each_refusal_of_a_sessions_place_is_the_verbs_answer_and_signs_nothing(tmp_path, monkeypatch, why, said):
    e, agents, _ = project(tmp_path)
    task = e.graph.get_task(ROOT)
    cwd, unjoined, ws = S._enter_workspace(e, agents, task, [task])
    place = R.SessionPlace(e, "root", "exec-1", ws, S.generation_of_task(task), unjoined)
    place.running = ("make",) if why == "running" else ()
    if why == "superseded":
        revise(e)
    elif why in HELD:
        HELD[why](monkeypatch)
    out = R.move(e, "root", R.Signal.DELIVER, "exec-1", place, result="r", self_validation="PASS")
    assert out["accepted"] is False and said in out["error"], out
    assert not moves(e)
    e.stop()


def test_a_node_the_state_does_not_admit_is_committed_nothing(tmp_path, monkeypatch):
    """§12.4 decides first: a DELIVER it refuses moves no branch of the place."""
    e, agents, _ = project(tmp_path)
    task = e.graph.get_task(ROOT)
    _, unjoined, ws = S._enter_workspace(e, agents, task, [task])
    place = R.SessionPlace(e, "root", "exec-1", ws, None, unjoined)
    assert R.move(e, "root", R.Signal.CHALLENGE, "exec-1", place, reason="defect")["accepted"]
    monkeypatch.setattr(W, "commit_all", lambda *a, **k: pytest.fail("committed"))
    assert R.move(e, "root", R.Signal.DELIVER, "exec-1", place, result="r")["accepted"] is False
    e.stop()


BAD = "half a pair \ud800"


@pytest.mark.parametrize("sig, field, value", [
    ("BLOCK", "reason", {"a": 1}), ("BLOCK", "reason", BAD), ("BLOCK", "blocker_task_id", 7),
    ("BLOCK", "blocker_task_ids", [{"a": 1}]), ("BLOCK", "blocker_task_ids", "root"),
    ("DELIVER", "result", ["x"]), ("DELIVER", "build", BAD), ("DELIVER", "result", BAD)])
@pytest.mark.parametrize("door", ["chat", "session", "core"])
def test_a_field_no_record_can_hold_is_refused_by_name_for_every_caller(tmp_path, monkeypatch, sig, field, value, door):
    e, agents, _ = project(tmp_path)
    n, said = len(e.audit_log()), {**({"reason": "r"} if sig == "BLOCK" else {"result": "r"}), field: value}
    monkeypatch.setattr(W, "commit_all", lambda *a, **k: pytest.fail("committed"))
    if door == "session":
        task = e.graph.get_task(ROOT)
        _, unjoined, ws = S._enter_workspace(e, agents, task, [task])
        out = R.SessionCalls(R.SessionPlace(e, "root", "exec-1", ws, None, unjoined))("signal", {"signal": sig, **said})
    else:
        out = {"chat": TL.signal, "core": T.signal}[door](e, "root", sig, "exec-1", **said)
    assert out["accepted"] is False and f"`{field}`" in out["error"] and "ud800" not in out["error"], out
    assert len(e.audit_log()) == n and e.graph.get_state(ROOT).name == "EXECUTING"
    e.next_steps()
    e.stop()


def test_a_state_and_its_row_are_saved_together_or_neither(tmp_path, monkeypatch):
    e = make_engine(SqliteStorage(str(tmp_path / "g.db")), validate_signals=True, state_timeout=0)
    e.start()
    T.create_task(e, "root", {"description": "w", "accepted_risks": REGISTER, "criteria": [criterion("g", "G holds")]},
                  assignee="exec-1")
    store = e.graph._storage
    monkeypatch.setattr(store, "append_audit", lambda row: (_ for _ in ()).throw(OSError("disk full")))
    out = T.signal(e, "root", "ACCEPT", "exec-1")
    assert not out["accepted"] and e.graph.get_state(ROOT).name == "OFFERED", out
    assert store._conn.execute("SELECT state FROM tasks WHERE id='root'").fetchone()[0] == "OFFERED"
    assert not store._conn.in_transaction
    e.stop()


def test_a_paid_text_hand_in_outlasts_a_stalled_engine(tmp_path, monkeypatch):
    """Its sender waits as every sender of the system's own does, not as a client does."""
    e, agents, _ = project(tmp_path)
    real, at, gate, outs = loop.process_signal, threading.Event(), threading.Event(), []

    def stalls(sd, *a):
        if not at.is_set() and str(sd.task_id) == "elsewhere":
            at.set()
            assert gate.wait(LIMIT)
        return real(sd, *a)
    monkeypatch.setattr(loop, "process_signal", stalls)
    threading.Thread(target=T.signal, args=(e, "elsewhere", "ACCEPT", "x"), daemon=True).start()
    assert at.wait(LIMIT)
    monkeypatch.setattr("gfso.engine.ANSWER_S", 0)       # …a client's window is over the moment it sends
    t = threading.Thread(target=lambda: outs.append(R.move(e, "root", R.Signal.DELIVER, "exec-1", R.SessionPlace(
        e, "root", "exec-1"), result="r", self_validation="PASS")), daemon=True)
    t.start()
    assert until(lambda: e._queue.qsize(), within=LIMIT)    # …its move queued behind the stalled step
    gate.set()
    t.join(LIMIT)
    assert outs and outs[0]["accepted"] is True and len(moves(e)) == 1, outs
    e.stop()
