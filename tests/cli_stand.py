"""A stand-in `claude -p` over its two-way stream-json (`headless._Pipe`): what the model does is a script, run as the
CLI's stdout — each call of a verb a `control_request` the host answers on stdin, the script reading the answer as
the model would. No model, no network: the host side is the real provider (`ClaudeCodeProvider`), its reader, its
pipe and its cap.

The script is a generator over the stand (`CLI`): `out = yield from cli.call({...})`, `yield from
cli.result("text")`, `yield from cli.events(...)`. After its last result the stand waits, as the CLI does with stdin
open, until the host closes stdin or ends the process, a bounded wait — save after a turn whose move on its one node was accepted: that
turn's result ends the process (`headless._read_lines`), and a stand read on past it says so at once, never hanging."""
from __future__ import annotations

import io
import json
import queue
import subprocess
import threading
import uuid
from pathlib import Path

import pytest

import gfso.sessions as S
import gfso.tools as T
from gfso.adapters import children as CH
from gfso.adapters import execution as E
from gfso.adapters.llm import headless as H
from gfso.core.types import AgentId, TaskId
from gfso.decompose.build import build_graph_live
from gfso.roster import AgentRegistry, publish_the_workforce
from tests.engines import old_record
from gfso.workspaces import choose_hands
from tests.support import LIMIT, REGISTER, criterion, hold_a_credential, make_engine, until


class _In(io.StringIO):
    """The CLI's stdin: what the host writes, read line by line — its control responses by request id."""

    def __init__(self, cli):
        super().__init__()
        self.cli, self.lines = cli, []

    def write(self, s):
        for line in s.splitlines():
            if line.strip():
                try:
                    ev = json.loads(line)
                except ValueError:                  # …a prompt written as text, the one-way stream's
                    self.cli.prompts.put(s)
                    return len(s)
                self.lines.append(ev)
                if ev.get("type") == "control_response":
                    self.cli.answers.put(ev["response"])
                elif ev.get("type") == "user":
                    self.cli.prompts.put(ev["message"]["content"])
        return len(s)

    def flush(self):
        pass

    def close(self):
        super().close()


class CLI:
    """One stand-in process: `script(cli)` is its model."""

    def __init__(self, argv, cwd, env, script):
        self.argv, self.cwd, self.env, self.script = argv, Path(cwd), env, script
        self.answers, self.prompts = queue.Queue(), queue.Queue()
        self.stdin = _In(self)
        self.killed = threading.Event()
        self.said: list = []            # (args, ok, text) of each call, as the model read them
        self.prompt = None
        self.failed = None              # what the script's own assertion found
        self.landed = False             # a move of its one node accepted in this process: its turn's result ends it
        self.owed_end = False           # …and that result was streamed
        self.stdout = self._stream()
        self._n = 0

    # --- the process -------------------------------------------------------------------------------------------
    def kill(self):
        self.killed.set()

    def wait(self, timeout=None):
        return 0

    @property
    def alive(self) -> bool:
        return not self.killed.is_set()

    def _line(self, ev) -> str:
        return json.dumps(ev) + "\n"

    def _stream(self):
        self.prompt = self.prompts.get(timeout=LIMIT)
        yield self._line({"type": "system", "subtype": "init", "session_id": "s"})
        ended = False                   # …the last line given was the result that ends this process
        try:
            for line in self.script(self):
                if self.killed.is_set() or ended:
                    break
                ended = self.owed_end
                yield line
        except Exception as e:          # …the provider reads on over a broken stream: the fixture says it
            self.failed = e
            raise
        if ended and not self.killed.is_set():
            self.failed = AssertionError("the turn whose move was accepted ended, and its process was read on past it")
        if ended or self.killed.is_set():
            return
        # …stdin open: the CLI waits for more — until the host closes it or ends the process, and a host that does
        # neither is said, not waited on for good
        if not until(lambda: self.stdin.closed or self.killed.is_set(), within=LIMIT):
            self.failed = AssertionError("after its last result the host neither closed its stdin nor ended it")

    # --- what the model does -----------------------------------------------------------------------------------
    def asks(self, args: dict, rid: str | None = None, verb: str = "signal", method: str = "tools/call",
             subtype: str = "mcp_message", server: str = "gfso") -> tuple:
        """(a control request's id, its line)."""
        self._n += 1
        rid = rid or uuid.uuid4().hex
        return rid, self._line({"type": "control_request", "request_id": rid, "request": {
            "subtype": subtype, "server_name": server, "message": {
                "jsonrpc": "2.0", "id": self._n, "method": method, "params": {"name": verb, "arguments": args}}}})

    def call(self, args: dict, rid: str | None = None, verb: str = "signal"):
        """One call of a verb: its control request, then the system's answer as the model reads it — a dict."""
        rid, line = self.asks(args, rid, verb)
        yield line
        got = until(lambda: self.killed.is_set() or self._answer(rid), within=LIMIT, every=0)
        assert got, "the call was never answered, nor the process ended"
        if got is True:
            return {"interrupted": True}
        res = got["response"]["mcp_response"]
        text = res["result"]["content"][0]["text"] if "result" in res else json.dumps({"error": res["error"]["message"]})
        self.said.append((args, out := json.loads(text)))
        self.landed |= out.get("accepted") is True and "task_id" not in args
        yield from self.events(self.tool_result(text))      # …as the real CLI streams the answer the model reads
        return out

    @staticmethod
    def tool_result(text: str = "") -> dict:
        """The CLI's `user` event carrying a tool's result: the next model request is under way."""
        return {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t", "content": text}]}}

    def result(self, text: str = "done", subtype: str = "success", turns: int = 2, cost: float = 0.01, **kw):
        self.owed_end |= self.landed
        yield self._line({"type": "result", "subtype": subtype, "is_error": subtype != "success", "num_turns": turns,
                          "total_cost_usd": cost, "result": text, "session_id": "s",
                          "usage": {"input_tokens": 1, "output_tokens": 1}, **kw})

    def events(self, *evs):
        for ev in evs:
            yield self._line(ev)

    def _answer(self, rid: str):
        """The system's answer to `rid` if one arrived meanwhile — another's is dropped, as the CLI drops it."""
        try:
            got = self.answers.get(timeout=0.05)
        except queue.Empty:
            return None
        return got if got.get("request_id") == rid else None


@pytest.fixture
def stand(tmp_path, monkeypatch):
    """(provider, the processes started, set the next script). `--session-id` writes the transcript where the real CLI
    keeps it, so `--resume` follows; ending a process kills the stand."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    hold_a_credential(monkeypatch, tmp_path)
    started, state, real = [], {"script": None}, H.subprocess.Popen

    def popen(args, **kw):
        if not isinstance(args, list) or args[0] != "claude":
            return real(args, **kw)
        if "--session-id" in args:
            f = tmp_path / "cfg" / "projects" / "-node-place" / f"{args[args.index('--session-id') + 1]}.jsonl"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("{}\n", encoding="utf-8")
        script = state["script"]
        cli = CLI(args, kw.get("cwd") or ".", kw.get("env") or {}, script.pop(0) if isinstance(script, list) else script)
        started.append(cli)
        return cli

    monkeypatch.setattr(H.subprocess, "Popen", popen)
    monkeypatch.setattr(CH, "adopt", lambda p: p)
    monkeypatch.setattr(CH, "kill_tree", lambda p: p.kill() if isinstance(p, CLI) else None)
    monkeypatch.setattr(CH, "release", lambda p: None)
    real_end = E.LocalExecution.end
    monkeypatch.setattr(E.LocalExecution, "end", lambda self, p: p.kill() if isinstance(p, CLI) else real_end(self, p))
    llm = H.ClaudeCodeProvider()
    llm._cmd = "claude"
    yield llm, started, state
    assert [c.failed for c in started if c.failed] == [], "what the model read was not what its script says"


def git(cwd, *args) -> str:
    """One git command's output."""
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd,
                          capture_output=True, text=True, check=True).stdout.strip()


def project(tmp_path, mode=None, validator=False, parent=False, issuer=""):
    """(engine, roster, the base): a leaf `root` of one registered executor whose workdir is a git repository, accepted
    by its holder — `exec-1`, or the standing agent whose hands it is in a mode that gives the node to it; `parent`: the
    leaf is `root.a`, internal under `exec-1`'s own root (2: beside `root.b`)."""
    (base := tmp_path / "ws").mkdir(parents=True)
    (base / "README").write_text("starter\n")
    for args in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "starter")):
        git(base, *args)
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    agents = AgentRegistry(path=str(tmp_path / "agents.json"))
    agents.register("exec-1", "llm-executor", workdir=str(base), project="p")
    if validator:
        agents.register("val-1", "llm-validator", workdir=str(base), project="p")
    publish_the_workforce(e, agents.list())
    if mode is not None:
        old_record(e, mode, hands="exec-1")
    spec = {"description": "the work", "accepted_risks": REGISTER, "criteria": [criterion("g", "G holds")]}
    who = {} if mode in ("solo", "semi") else {"assignee": "exec-1"}
    if mode is None and not issuer:      # …the person accepts the goal his machine holds; the system only by AUTO's go
        e.record_root_issuer(TaskId("root"), AgentId("user"))
    if parent:
        kids = [{"id": k, "name": k, "description": f"part {k}", "criteria": [criterion(f"{k}_ok", f"{k} holds")]}
                for k in "ab"[:int(parent)]]
        build_graph_live({"name": "g", "root_criteria": [criterion("g", "G holds")], "subtasks": kids,
                          "mappings": [{"criterion": "g", "child_id": k["id"]} for k in kids], "deps": [], "accepted_risks": REGISTER,
                          "scope": []}, "the goal", e,
                         assignee="user" if mode == "semi" else "exec-1")
        e.wait_idle()
    else:
        T.create_task(e, "root", spec, agent=issuer, **who)
    tid = TaskId("root.a" if parent else "root")
    holder = str(e.graph.get_task(tid).assignee)
    if mode in ("solo", "semi"):          # …the standing agent's node performed by its hands, as its ACCEPT chooses
        assert choose_hands(e, tid, "exec-1")[0] is None
    assert T.signal(e, str(tid), "ACCEPT", holder)["accepted"]
    return e, agents, base


def cap_sessions(monkeypatch, cap: int) -> None:
    """Each session's cap `cap` seconds, whole: the place's observation before it takes none of it."""
    monkeypatch.setattr(S, "_session_cap", lambda engine, tasks: cap)
    monkeypatch.setattr(S, "MIN_SESSION_S", 1)
    monkeypatch.setattr(S, "_observed", lambda engine, node_id, tasks, cwd, c, _cb: ({}, c))
    monkeypatch.setattr(S, "_not_there", lambda engine, agents, node_id, members, cwd, c, _cb: ([], c))


DELIVER = {"signal": "DELIVER", "result": "g holds: out.txt says so", "self_validation": "PASS", "build": ""}


def moves(e, tid="root", signal="DELIVER") -> list:
    """The node's accepted `signal`s on the log."""
    return [x for x in e.audit_log(TaskId(tid)) if x.signal.name == signal and not x.rejected]


def ran(cli, tool_id: str = "b1"):
    """A Bash call of the session and its result, no error: a command of it ran."""
    yield from cli.events(
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tool_id, "name": "Bash",
                                                       "input": {"command": "make"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tool_id, "content": "ok",
                                                  "is_error": False}]}})


def recorded(monkeypatch, lines) -> None:
    """The place keeps a record of its sessions' commands, as a container's does: `lines`, read now, a list or a
    function of the process."""
    monkeypatch.setattr(E.LocalExecution, "commands_of", lambda self, p: lines(p) if callable(lines) else lines)
    monkeypatch.setattr(E.LocalExecution, "name", "a place", raising=False)


def revise(e, tid="root") -> None:
    """Its contract revised by its issuer: a new version, offered again."""
    t = e.graph.get_task(TaskId(tid))
    T.revise(e, tid, {"description": "revised", "accepted_risks": REGISTER, "criteria": [criterion("g", "G holds, revised")]},
             agent=str(e.graph.issuer_of(t.id)))
    e.wait_idle()
