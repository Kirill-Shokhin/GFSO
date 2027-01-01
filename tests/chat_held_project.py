"""A PROJECT PEOPLE'S CHATS HOLD, ONE OF WHOSE NODES A NAMED EXECUTOR PERFORMS, for the tests of whose its trouble is: the
world of `tests/two_machines.py` — its engine and doors the product's, its container a recorder, no Docker — with the
stand-in CLI of `tests/cli_stand.py` for the performing sessions. `TROUBLES`: each trouble of the one node, by the route it
is met on."""
from __future__ import annotations

import json
import os
import subprocess
from types import SimpleNamespace

import pytest

import gfso.delegate as D
import gfso.reports as R
import gfso.sessions as S
from gfso.adapters.llm import headless as H
from gfso.core.types import AgentId, PlaceUnavailable, RecordUnread, TaskId, system_decides
from gfso.engine import unread
from gfso.engine.audit import RE_ISSUED
from gfso.roster import default_agents
from tests.cli_stand import CLI, DELIVER, ran, stand  # noqa: F401 — a fixture
from tests.support import round_over
from tests.two_machines import B, EXEC, M, N, W, pin, two_repositories, store, world  # noqa: F401 — fixtures

#: the part a registered role holds in the control's project: it waits on `B`, so no session of it starts
X = "root.x"
DOWN = "its daemon does not answer"


def delivers(cli):
    yield from cli.call(DELIVER)
    yield from cli.result("done")


def refused(api_error: str, text: str):
    def script(cli):
        yield from cli.result(text, is_error=True, api_error=api_error, terminal_reason="api_error",
                              usage={"input_tokens": 0, "output_tokens": 0})
    return script


@pytest.fixture
def held(world, stand, monkeypatch):  # noqa: F811
    """`held(machine)`: the world with its root, `B`, `N` and `M` the user's, `N` consented to for the sessions of `EXEC`; `machine` — "holds": one part is `EXEC`'s
    own; "issues": the root is issued by it, and it holds none. What a round of `N` meets is `w.meets`, a
    context of it; `w.scripts` what the model of a node does."""
    w, (_, _, cli) = world, stand
    w.scripts, w.meets, w.began, w.d, w.refuses = {}, None, [], None, None
    w.box.name = "default"
    w.box.agents_refused = lambda: w.refuses
    w.box.unavailable = lambda storage=False: DOWN if w.down else None
    enters, asked = S._enter_workspace, R.SessionPlace._asked

    def up(then):
        """`then`, where the container answers."""
        def run(*a, **k):
            if w.down:
                raise PlaceUnavailable("default", DOWN)
            return then(*a, **k)
        return run
    monkeypatch.setattr(S, "_enter_workspace", up(enters))
    monkeypatch.setattr(R.SessionPlace, "_asked", lambda self, sig: up(asked)(self, sig))

    def session(engine, tid, ex, agents):
        w.began.append(str(tid))
        cli["script"] = w.scripts.get(str(tid), delivers)
        llm = H.ClaudeCodeProvider(execution=w.box)
        llm._cmd = "claude"
        try:
            if str(tid) == N and w.meets is not None:
                w.meets()
            return S.run_executor(engine, tid, ex, agents, _llm=llm)
        finally:
            w.down = False

    def rounds(*nodes, again=False):
        """The dispatcher's passes till a round of each of `nodes` ended; `again`: a server's new dispatcher."""
        if w.d is None or again:
            w.d = D.Dispatcher(w.e, default_agents(), poll=30, runner=session, max_concurrent=1)
        n = {t: w.began.count(t) for t in nodes}
        w.d.dispatch_once()
        for t in nodes:
            round_over(w.d, t, lambda: w.began.count(t) > n[t] or w.e.stops.paused() or w.refuses)
        w.e.wait_idle()
    w.rounds = rounds

    def made(machine=None):
        if machine == "issues":
            w.e.record_root_issuer(TaskId(W), AgentId(EXEC))
        w.goal()
        w.accept(W, perform="chat")
        w.register(EXEC)
        w.split(W, {N: ("user", [pin("C-n")]), M: ("user", [pin("C-m")]), B: ("user", [pin("C-b")]),
                    **({X: (EXEC, [pin("C-x")])} if machine == "holds" else {})})
        if machine == "holds":
            w.ok("add_dependency", B, X, glue="what it is built from")
        w.accept(N, perform=EXEC)
        return w
    yield made
    if w.d is not None:
        w.d.stop()


# ── the troubles of the one node, each met by its real route ────────────────────────────────────────────────────

def _limit(w):
    w.scripts[N] = refused("usage_limit_reached", "You've hit your session limit")
    w.rounds(N)


def _account(w):
    w.scripts[N] = refused("authentication_failed", "Failed to authenticate")
    w.rounds(N)


def _goes_down(w):
    w.down = True


def _down_at_start(w):
    """…as the round makes the place its session works in."""
    w.meets = lambda: _goes_down(w)
    w.rounds(N)


def _dies_at_the_move(w):
    """…under the session's DELIVER, which is answered so; the session then ends by itself."""
    def model(cli):
        _goes_down(w)
        yield from delivers(cli)
    w.scripts[N] = model
    w.rounds(N)


def _dies_under_the_call(w):
    """…as the session's process is started in it."""
    starts = H.subprocess.Popen

    def popen(args, **k):
        if args[0] == "claude" and w.began[-1] == N:
            raise PlaceUnavailable("default", DOWN)
        return starts(args, **k)
    w.mp.setattr(H.subprocess, "Popen", popen)
    w.rounds(N)


def _fails_twice(w):
    """The system's own fault, and the same again after the server was restarted."""
    def boom():
        raise RuntimeError("the store is gone")
    w.meets = boom
    w.rounds(N)
    w.e.parking.unpark_execution(TaskId(N))
    w.rounds(N, again=True)


TROUBLES = {"the account's limit": _limit, "the account refused": _account, "its place down at the start": _down_at_start,
            "its place dead at the move": _dies_at_the_move, "its place dead under the call": _dies_under_the_call,
            "the system's fault twice": _fails_twice}


def _process_outlives_its_stream(w):
    """The DELIVER is accepted, the stream closed, and the process does not end in its time: nothing read it at its end."""
    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("claude", timeout)
    w.mp.setattr(CLI, "wait", wait)

    def model(cli):
        yield from cli.call(DELIVER)
        cli.killed.set()                # …its stream closed with no result
    w.scripts[N] = model
    w.rounds(N)


def _server_died_before_its_end(w):
    """The DELIVER is on the log, and the server that ran its session gone with the stream unread."""
    w.session(N, "DELIVER")
    w.e.graph.store_setting(unread.KEY, json.dumps({N: {
        "executor": "user", "session": "s", "cap": 60, "move": "DELIVER", "blockers": [], "glue": "", "process": [os.getpid(), 1.0]}}))
    w.rounds()


UNREAD = {"its process outlived its stream": _process_outlives_its_stream, "its server died": _server_died_before_its_end}


def forged(w):
    """The session's commands ran past the system's shell: found at its end, its DELIVER already accepted."""
    w.box.commands_of = lambda proc: []

    def model(cli):
        yield from cli.call(DELIVER)
        yield from ran(cli)
        yield from cli.result("done")
    w.scripts[N] = model
    w.rounds(N)


def unreadable_record(w):
    """Its commands' record cannot be read, its place down under it."""
    def commands(proc):
        _goes_down(w)
        raise RecordUnread("the record could not be read")
    w.box.commands_of = commands

    def model(cli):
        yield from ran(cli)
        yield from cli.result("done")
    w.scripts[N] = model
    w.rounds(N)


def unread_again(w):
    """The system's fault as it reads the stream at its end, the DELIVER accepted; the node re-issued by the system as it
    stood, and the same again."""
    w.box.commands_of = lambda proc: (_ for _ in ()).throw(RecordUnread("behind the file"))

    def model(cli):
        yield from cli.call(DELIVER)
        yield from ran(cli)
        yield from cli.result("done")
    w.scripts[N] = model
    w.rounds(N)
    assert w.e.stops.paused() is None, "the first holds its node alone, whoever holds the project"
    with system_decides():
        w.e.revise(TaskId(N), w.e.graph.get_task(TaskId(N)).spec, AgentId("user"),
                     words=RE_ISSUED + "its stream was not read")
    w.e.wait_idle()
    w.accept(N, perform=EXEC)
    w.rounds(N)


def step(w, tid, actor="user") -> dict:
    return next(s for s in w.door("next_steps", actor=actor)["steps"] if s["task_id"] == tid)


def state(w, tid) -> str:
    return w.state(tid).name


def parked(w) -> bool:
    return w.e.parking.is_execution_parked(w.e.graph.get_task(TaskId(N)))
