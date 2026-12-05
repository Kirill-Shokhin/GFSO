"""A console already running takes a stream's name over its own gfso connection (`act_as`), no relaunch: the stream is a
name the person opened and assigned, never a console or a session (DEV_GRAPH_AND_TEAM §1). The name is the console's
(one console is one Del, §2.6): every live connection of it signs as it — a `/clear`, a rebuilt leg, a new bridge, a
pair of bridges —, its bridge's lease the credential; one live console holds a name (Del unique); the taking is
recorded once with who, which name, which console, the connection that took it and when, and every move after it
carries that connection (Thm 11)."""
import contextlib
import json
import os
import sqlite3
import subprocess
import sys
import threading
import uuid

import anyio
import psutil
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from mcp.server.fastmcp import Context, FastMCP
from mcp.shared.memory import create_connected_server_and_client_session
from starlette.testclient import TestClient

import gfso.tools as T
from gfso import config, hold as H, signin
from gfso.api.server import create_app
from gfso.core.types import Signal, TaskId
from gfso.mcp import connect as C, stdio
from gfso.mcp.server import create_server
from gfso.runtime import ProjectRegistry
from tests import test_a_connection_signs_as_its_principal as P
from tests.support import REGISTER, make_engine, said_back
from tests.test_a_connection_signs_as_its_principal import HUMAN, door  # noqa: F401 — the fixture


def _his_seam(e, name):
    """His root, and a seam he issues from it to `name`: a BLOCK of it is his to rule."""
    T.create_task(e, "root", {"description": "his goal", "criteria": [HUMAN]}, assignee="user", agent="user")
    T.decompose(e, "root", [{"task_id": f"root.{name}", "assignee": name, "covers": ["accepted"],
                             "spec": {"description": "a direction", "criteria": [HUMAN]}}],
                accepted_risks=REGISTER, agent="user")
    e.wait_idle()


def _lease():
    return uuid.uuid4().hex


async def _call(url, lease, verb, args):
    async with streamablehttp_client(url, headers={config.CLIENT_HEADER: "code", config.LEASE_HEADER: lease}) as (r, w, _), \
            ClientSession(r, w) as s:
        await s.initialize()
        out = await s.call_tool(verb, args)
    text = "".join(getattr(c, "text", "") for c in out.content)
    return said_back(text)


@pytest.fixture
def go(door, monkeypatch):
    e, url = door
    # …a server whose bridges are known, none live: a holding left by an earlier test is no live connection's
    monkeypatch.setattr(signin, "LIVE_LEASES", lambda: [])
    return e, lambda lease, verb, **a: anyio.run(_call, url, lease, verb, a)


def _him(go):
    """A connection logged in as the person (`act_as('user')`)."""
    lease = _lease()
    assert go(lease, "act_as", name="user").get("signs_as") == "user"
    return lease


def _stream(e, go, name):
    """A node the person assigns to `name`: the stream he opens, from a connection logged in as him."""
    out = go(_him(go), "create_task", task_id=f"{name}-root", spec={"description": "a stream", "criteria": [HUMAN]},
             assignee=name)
    e.wait_idle()
    assert e.graph.get_task(TaskId(f"{name}-root")) is not None, out


def test_a_connection_that_took_no_name_reads_and_signs_nothing(go):
    """Every Claude Code console connects its MCP by itself: a bare agent with access to MCP, not to the system. Taking a
    name is its log-in (the author, 2026-11-21: «взятие имени и есть логининг агента в системе»). CONTROL: an untaken
    connection read as the person (`STANDING` at the MCP door) — its move is accepted."""
    e, go = go
    one = _lease()
    who = go(one, "act_as")
    assert who.get("signs_as") is None and who["kind"] == "none" and "act_as('user')" in who["lift"], who
    out = go(one, "create_task", task_id="n0", spec={"description": "a goal", "criteria": [HUMAN]})
    assert e.graph.get_task(TaskId("n0")) is None and "act_as('user')" in str(out), out   # …the refusal its lift


def test_act_as_user_logs_the_connection_in_as_the_person_and_empty_logs_it_out(go):
    """Locally no token, his own default; one live connection holds his name as any other. CONTROL: `user` reserved at
    `take` — refused; `act_as('')` reading as a no-name read — still logged in."""
    e, go = go
    one = _him(go)
    go(one, "create_task", task_id="n1", spec={"description": "a goal", "criteria": [HUMAN]}, assignee="eng-n1")
    e.wait_idle()
    assert e.graph.get_task(TaskId("n1")) is not None, "his write refused"
    out = go(one, "act_as", name="")
    assert out.get("signs_as") is None and out["kind"] == "none", out
    assert go(one, "act_as").get("signs_as") is None
    assert go(_lease(), "act_as", name="user").get("signs_as") == "user", "his name freed at the log-out"


def test_a_name_owing_a_move_is_left_freely_with_the_moves_named_and_the_fact_recorded(go):
    """Leaving a name is voluntary, as taking it is (the author, 2026-11-21): never refused. Where the name owes moves of
    its own, the first call leaves nothing and logs nothing: a reminder naming them, to confirm (`confirm_needed`);
    confirmed, it leaves, the reply naming them — the next holder picks them up — and the system recording the fact on
    the feed, no one's words; with nothing owed, it leaves at once, no record. CONTROL: no reminder — the first call
    leaves; the advice unsaid or the record unwritten — red; the move named by its action (`accept`) — red."""
    e, go = go
    _his_seam(e, "eng9")
    signin.issue("ui9")
    records = lambda: [r["message"] for r in e.pipeline_log() if "was left by its connection" in r["message"]]  # noqa
    one = _lease()
    assert go(one, "act_as", name="eng9")["name"] == "eng9"
    assert go(one, "act_as", name="").get("signs_as") is None, "an offer binds no one until ACCEPT: leaving owes nothing"
    assert go(one, "act_as", name="eng9")["name"] == "eng9"
    go(one, "signal", task_id="root.eng9", signal="ACCEPT")      # …taken: its DELIVER is owed now
    e.wait_idle()
    ask = go(one, "act_as", name="")
    assert ask["confirm_needed"] and "root.eng9 DELIVER" in ask["reminder"] and "confirm=true" in ask["reminder"], ask
    assert ask.get("signs_as") == "eng9" and not ask.get("refused") and records() == [], "the first call left or logged"
    out = go(one, "act_as", name="", confirm=True)
    assert out.get("signs_as") is None and "root.eng9 DELIVER" in out["advice"] and "next holder" in out["advice"], out
    assert records() == ["eng9 was left by its connection with 1 owed move(s): default/root.eng9 DELIVER"], records()
    assert go(one, "act_as", name="eng9")["name"] == "eng9"
    assert go(one, "act_as", name="ui9")["confirm_needed"]
    out = go(one, "act_as", name="ui9", confirm=True)    # …a log-in under another name leaves it as freely
    assert out.get("signs_as") == "ui9" and "root.eng9 DELIVER" in out["advice"], out
    out = go(one, "act_as", name="")                     # …`ui9` owed nothing
    assert out.get("signs_as") is None and "advice" not in out and len(records()) == 2, (out, records())


def test_a_move_owed_in_any_project_is_read_wherever_the_log_out_is_asked(monkeypatch, tmp_path):
    """A name is held across every project: its move owed in P is named whatever project the call names or resolves
    to — none that exists, another owing nothing, none at all (a session's project is lost at a server restart) — and
    a project that cannot be read is named as unread. CONTROL: the owed moves read in the resolved project alone — no
    advice in the three; an unread project unsaid — red."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    monkeypatch.setattr(signin, "LIVE_LEASES", lambda: [])
    reg = ProjectRegistry()
    srv = create_server(reg)._mcp_server

    async def session(*calls):
        async with create_connected_server_and_client_session(srv) as s:
            return [said_back((await s.call_tool(v, a)).content[0].text) for v, a in calls]
    try:
        anyio.run(session, ("act_as", {"name": "user"}), ("use_project", {"project": "pp"}),
                  ("create_task", {"task_id": "t", "spec": {"description": "a stream", "criteria": [HUMAN]},
                                   "assignee": "engz"}),
                  ("use_project", {"project": "qq"}), ("act_as", {"name": "engz", "project": "pp"}),
                  ("signal", {"task_id": "t", "signal": "ACCEPT", "project": "pp"}))
        reg.engine("pp").wait_idle()
        back = ("act_as", {"name": "engz", "project": "pp"})
        leave = lambda **a: ("act_as", {"name": "", "confirm": True, **a})      # noqa: E731
        nope, _, q, _ = anyio.run(session, leave(project="nope"), back, leave(project="qq"), back)
        (bare,) = anyio.run(session, leave())        # …a fresh session: no project of its own
        for out in (nope, q, bare):
            assert out.get("signs_as") is None and "pp/t DELIVER" in out.get("advice", ""), out
        anyio.run(session, back)
        (tmp_path / "broken.db").write_bytes(b"not a database")
        (broken,) = anyio.run(session, leave())
        assert "broken" in broken.get("advice", ""), broken
    finally:
        signin.let_go(signin.PROCESS_LEASE)
        for n in ("pp", "qq", "default"):
            with contextlib.suppress(Exception):
                reg.engine(n, create=False).stop()


def test_a_lost_holding_frees_nothing_and_leaves_freely(go, monkeypatch):
    """Another connection took the name while this one was silent: what the name owes is that connection's now, and
    leaving the lost holding says nothing of it. CONTROL: a lost holding read as held — the new holder's move advised
    and recorded as this one's leaving."""
    e, go = go
    _stream(e, go, "pz")
    one, two = _lease(), _lease()
    assert go(one, "act_as", name="pz")["name"] == "pz"
    go(one, "signal", task_id="pz-root", signal="ACCEPT")
    e.wait_idle()
    monkeypatch.setattr(signin, "LIVE_LEASES", lambda: [two])          # …its bridge's lease lapsed
    assert go(two, "act_as", name="pz")["name"] == "pz"
    out = go(one, "act_as", name="")
    assert out.get("signs_as") is None and "advice" not in out, out
    assert go(one, "act_as", name="user").get("signs_as") == "user"


def test_a_stdio_servers_connection_is_recorded_under_its_console_so_its_hook_signs_as_its_name(monkeypatch):
    """A standalone `gfso mcp` console: its Stop hook and its shell find the stdio server's own lease as a bridge's is
    found (`stdio.recorded`), and sign as the name it took. CONTROL: the stdio server recording nothing — its hook
    reads as no one, never held."""
    monkeypatch.setattr(signin, "LIVE_LEASES", lambda: [])
    with stdio.recorded(console=psutil.Process()):
        signin.take(signin.PROCESS_LEASE, "user")
        assert _from_a_child() == signin.PROCESS_LEASE
    assert _from_a_child() == "None", "the record outlived the server"
    assert signin.holds(signin.PROCESS_LEASE) is None, "its lease, unrecorded, still a credential of the console"


def test_a_connections_end_keeps_its_consoles_name_and_frees_its_own(monkeypatch):
    """A stdio server's end (`end_connection`): recorded under a console, the name stays the console's for its next
    connection; recorded under none, the connection is its own console and its name goes with it — kept, it would stand
    forever where no lease list is known. CONTROL: an unrecorded connection's name kept past its end — another
    connection is refused it with no list known."""
    monkeypatch.setattr(signin, "LIVE_LEASES", None)                # …pure stdio: no server's lease list
    alone, other = _lease(), _lease()
    signin.take(alone, "user")
    signin.end_connection(alone)
    assert signin.take(other, "user").signs_as == ("user",), "an unrecorded connection's name outlived it"
    signin.let_go(other)
    first, nxt = _lease(), _lease()
    signin.record_console(first, console=psutil.Process())
    signin.take(first, "user")
    signin.end_connection(first)
    signin.record_console(nxt, console=psutil.Process())
    try:
        assert signin.holds(nxt) == "user", "the console's name went with one connection's end"
    finally:
        signin.let_go(nxt)
        signin.forget_console(nxt)


def test_a_recorded_connection_is_alive_while_its_process_is_whatever_the_servers_list_says(monkeypatch):
    """A stdio server beats no `/api/lease`: its liveness is its process's, as a bridge's record says it (one rule).
    Alive, its name is not taken by another connection though the server's list knows no lease of it; gone, it is,
    though no list is known yet. CONTROL: liveness read off the server's list alone — the live holder's name taken;
    the dead one's refused."""
    held, other = _lease(), _lease()
    monkeypatch.setattr(signin, "LIVE_LEASES", lambda: [])          # …the server knows no lease of it
    signin.record_console(held, console=psutil.Process())           # …recorded under this, a live process
    try:
        signin.take(held, "user", project="p")          # …a name is held per project: the conflict is one's
        with pytest.raises(ValueError, match="held by another connection"):
            signin.take(other, "user", project="p")
    finally:
        signin.forget_console(held)
    gone = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        signin.record_console(held, bridge=psutil.Process(gone.pid), console=psutil.Process())
    finally:
        gone.kill()
        gone.wait()
    monkeypatch.setattr(signin, "LIVE_LEASES", None)                # …no list known yet: a server just up
    try:
        assert signin.take(other, "user", project="p").signs_as == ("user",)
    finally:
        signin.forget_console(held)


def test_a_running_console_takes_the_stream_it_was_assigned_and_keeps_it(go):
    e, go = go
    _stream(e, go, "eng1")
    one = _lease()
    assert go(one, "act_as").get("signs_as") is None
    took = go(one, "act_as", name="eng1")
    assert took["name"] == "eng1" and took.get("signs_as") == "eng1", took
    # …a fresh MCP session on the same bridge — a `/clear`, a rebuilt leg — is still the stream
    assert go(one, "act_as")["name"] == "eng1"
    go(one, "signal", task_id="eng1-root", signal="ACCEPT")
    e.wait_idle()
    accepted = [a for a in e.audit_log(TaskId("eng1-root")) if a.signal == Signal.ACCEPT and not a.rejected]
    assert [str(a.source) for a in accepted] == ["eng1"] and accepted[0].via.startswith("as:"), accepted
    # …recorded: who took which name when (Thm 11)
    assert signin._held("SELECT name, person, via FROM holds WHERE lease = ?", signin._hash(one)) == \
        [("eng1", "local", "claim")]


def test_a_second_connection_is_refused_the_name_a_live_one_holds(go, monkeypatch):
    e, go = go
    _stream(e, go, "eng2")
    one, two = _lease(), _lease()
    monkeypatch.setattr(signin, "LIVE_LEASES", lambda: [one, two])
    assert go(one, "act_as", name="eng2")["name"] == "eng2"
    out = go(two, "act_as", name="eng2")
    assert out.get("refused") and "held by another connection" in out["error"] and "§2.6" in out["error"], out
    assert go(two, "act_as").get("signs_as") is None


def test_a_name_whose_holder_is_gone_passes_and_the_old_connection_signs_as_no_one(go, monkeypatch):
    e, go = go
    _stream(e, go, "eng3")
    one, two = _lease(), _lease()
    assert go(one, "act_as", name="eng3")["name"] == "eng3"
    monkeypatch.setattr(signin, "LIVE_LEASES", lambda: [two])          # …its bridge's lease lapsed
    assert go(two, "act_as", name="eng3")["name"] == "eng3"
    back = go(one, "act_as")
    assert back["kind"] == "none" and "another connection took it" in back["lift"], back    # never the person


def test_a_connection_logs_in_again_under_another_name_and_the_first_is_freed(go):
    """The agent erred and the person tells it to change: the same door, another name (the author, 2026-11-21).
    CONTROL: one name for a connection's life — the re-log-in refused."""
    e, go = go
    _stream(e, go, "eng4")
    signin.issue("ui4")                 # …a name issued to him is his to take as well
    one = _lease()
    assert go(one, "act_as", name="ui4")["name"] == "ui4"          # …a name owing nothing: free to leave
    assert go(one, "act_as", name="eng4").get("signs_as") == "eng4"
    assert go(one, "act_as")["name"] == "eng4"
    assert go(_lease(), "act_as", name="ui4")["name"] == "ui4", "the first name stayed held"


@pytest.mark.parametrize("name, why", [("nobody-assigned-me", "not a name of yours"), ("agent", "reserved"),
                                       ("system", "reserved"), ("liveness", "reserved"),
                                       ("x-exec-1", "the system's")])
def test_a_name_the_person_did_not_issue_is_refused(go, name, why):
    _, go = go
    out = go(_lease(), "act_as", name=name)
    assert out.get("refused") and why in out["error"], out


def test_under_protected_the_claim_is_refused_and_the_names_token_takes_it(go, monkeypatch):
    e, go = go
    _stream(e, go, "eng5")
    monkeypatch.setenv("GFSO_PAGE_AUTH", "key")
    one = _lease()
    out = go(one, "act_as", name="eng5")
    assert out.get("refused") and "--protected" in out["error"], out
    out = go(one, "act_as", name="eng5", token=signin.issue("other5")[1])
    assert out.get("refused") and "does not sign as `eng5`" in out["error"], out
    assert go(one, "act_as", name="eng5", token=signin.issue("eng5")[1])["name"] == "eng5"
    his = _lease()
    assert go(his, "act_as", name="user").get("refused"), "his name claimed under --protected"
    assert go(his, "act_as", name="user", token=signin.issue("user")[1]).get("signs_as") == "user"


def test_the_bridge_names_its_lease_on_every_leg(monkeypatch):
    """The relay sends this process's lease, so a rebuilt leg is the same connection."""
    seen = []
    srv = FastMCP("echo", host="127.0.0.1", port=0)

    @srv.tool()
    async def who(ctx: Context) -> str:
        seen.append(ctx.request_context.request.headers.get(config.LEASE_HEADER))
        return "ok"
    web, url = P._serve(srv.streamable_http_app())

    async def once():
        to_bridge, from_client = anyio.create_memory_object_stream(16)
        to_client, from_bridge = anyio.create_memory_object_stream(16)
        async with anyio.create_task_group() as tg:
            tg.start_soon(C._relay, url, from_client, to_client)
            async with ClientSession(from_bridge, to_bridge) as session:
                await session.initialize()
                await session.call_tool("who")
            tg.cancel_scope.cancel()
    try:
        anyio.run(once)
        anyio.run(once)
    finally:
        web.should_exit = True
    assert seen == [C.LEASE, C.LEASE] and len(C.LEASE) == 32


def test_a_claim_stranded_by_protected_is_mended_by_the_names_token(go, monkeypatch):
    e, go = go
    _stream(e, go, "eng6")
    one = _lease()
    assert go(one, "act_as", name="eng6")["name"] == "eng6"
    monkeypatch.setenv("GFSO_PAGE_AUTH", "key")
    assert go(one, "act_as")["kind"] == "none"
    assert go(one, "act_as", name="eng6", token=signin.issue("eng6")[1])["name"] == "eng6"


def test_a_server_just_up_counts_every_holding_live(go, monkeypatch):
    """After a restart the holdings survive and no bridge has beaten yet: none reads lapsed for one lease grace."""
    e, go = go
    _stream(e, go, "engR")
    one, two = _lease(), _lease()
    assert go(one, "act_as", name="engR")["name"] == "engR"
    monkeypatch.setattr(signin, "LIVE_LEASES", None)
    create_app(make_engine())               # …a server restarted: its lease list is empty
    out = go(two, "act_as", name="engR")
    assert out.get("refused") and "held by another connection" in out["error"], out
    assert go(one, "act_as")["name"] == "engR"


def test_a_gfso_call_from_the_consoles_shell_signs_as_its_connections_name(go, tmp_path):
    """One console is one Del: its shell's `gfso` finds its bridge by the parent chain and signs as the name taken."""
    e, go = go
    _stream(e, go, "eng7")
    one = _lease()
    signin.record_console(one, console=psutil.Process())     # …as a bridge does at its start, here under this process
    try:
        assert go(one, "act_as", name="eng7")["name"] == "eng7"
        probe = "from gfso import signin; p = signin.local_principal(); print(p.name, p.via)"
        out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, env=os.environ, timeout=60)
        assert out.stdout.split()[0] == "eng7" and out.stdout.split()[1].startswith("as:"), out
    finally:
        signin.forget_console(one)
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, env=os.environ, timeout=60)
    assert out.stdout.split()[0] == "user", out


_PROBE = "from gfso import signin; print(signin.console_lease())"


def _from_a_child() -> str:
    return subprocess.run([sys.executable, "-c", _PROBE], capture_output=True, text=True, env=os.environ,
                          timeout=60).stdout.strip()


def test_a_console_started_inside_another_is_its_own_the_nearest_record_wins():
    """A `claude` started from a console's shell: its shell's call is the inner console's, never the outer stream's."""
    outer, inner = _lease(), _lease()
    signin.record_console(outer, console=psutil.Process().parent())
    signin.record_console(inner, console=psutil.Process())
    try:
        assert _from_a_child() == inner
    finally:
        signin.forget_console(outer)
        signin.forget_console(inner)


def test_the_record_of_a_bridge_that_is_gone_is_dropped_not_read():
    """A bridge killed past its own cleanup leaves its record: its console's shell signs as no stream of it."""
    dead = _lease()
    gone = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        signin.record_console(dead, bridge=psutil.Process(gone.pid), console=psutil.Process())
    finally:
        gone.kill()
        gone.wait()
    assert list(signin._consoles().glob("*.json")), "recorded"
    assert _from_a_child() == "None"
    assert not (signin._consoles() / f"{signin._hash(dead)[:16]}.json").exists()


# …the name is the console's, not one bridge's: the author, 2026-11-27, «Stop says: seam not held: this console signs as
# no one» in a console that had taken its name — Claude Code gives a running console a new bridge (`/mcp`, a crash) or
# a pair of them, each a new lease


@contextlib.contextmanager
def _procs(n):
    """`n` live processes of this user, standing for a console's bridges or another console; killed after."""
    ps = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"]) for _ in range(n)]
    try:
        yield [psutil.Process(p.pid) for p in ps]
    finally:
        for p in ps:
            p.kill()
            p.wait()


def _end(proc):
    """A bridge gone: Claude Code replaced it, or it crashed."""
    proc.kill()
    proc.wait(30)


def _as_taken_by(lease) -> str:
    return f"as:{signin._hash(lease)[:12]}"


def _accepted_via(e, node) -> list:
    return [(str(a.source), a.via) for a in e.audit_log(TaskId(node)) if a.signal == Signal.ACCEPT and not a.rejected]


def _hook(e, lease):
    """The Stop hook's read (`hold._ask`), its credential the lease of the bridge `console_lease` resolved to."""
    c = TestClient(create_app(e), base_url="http://127.0.0.1:8000")
    c.cookies.clear()
    return lambda project: c.get("/api/steps", headers={config.LEASE_HEADER: lease}).json()


def test_a_console_given_a_new_bridge_signs_as_its_name_and_its_hook_holds_it(go):
    """Claude Code gives a running console a new bridge — `/mcp`, or after a crash —: a new process, a new lease, the
    old one gone. The name is the console's: the new connection signs as it with no new `act_as`, its moves carrying
    the connection that took it, and the Stop hook through it is held on the console's move. CONTROL: the holding kept
    by the taking bridge's lease (ea16ffbc) — the new connection signs as no one and the hook says «seam not held: this
    console signs as no one»."""
    e, go = go
    _stream(e, go, "eng8")
    old, new = _lease(), _lease()
    try:
        with _procs(1) as (bridge,):
            signin.record_console(old, bridge=bridge, console=psutil.Process())
            assert go(old, "act_as", name="eng8")["name"] == "eng8"
            _end(bridge)
        signin.record_console(new, console=psutil.Process())         # …the new bridge, alive as this process is
        assert go(new, "act_as").get("signs_as") == "eng8"
        go(new, "signal", task_id="eng8-root", signal="ACCEPT")
        e.wait_idle()
        assert _accepted_via(e, "eng8-root") == [("eng8", _as_taken_by(old))]
        out = H.decide({}, "default", _hook(e, new))
        assert out.get("decision") == "block" and "eng8-root" in out["reason"], out
    finally:
        signin.forget_console(old)
        signin.forget_console(new)


def test_a_console_with_two_live_bridges_signs_as_its_name_through_either(go):
    """Claude Code can start a pair of bridges for one console: the name taken through one is the console's, so the
    other signs as it, and so does the Stop hook whichever bridge `console_lease` resolves to. CONTROL: the holding per
    lease — the other bridge, and a hook resolved to it, sign as no one."""
    e, go = go
    _stream(e, go, "eng9b")
    one, two = _lease(), _lease()
    with _procs(2) as bridges:
        try:
            for lease, bridge in zip((one, two), bridges):
                signin.record_console(lease, bridge=bridge, console=psutil.Process())
            assert go(one, "act_as", name="eng9b")["name"] == "eng9b"
            assert go(two, "act_as").get("signs_as") == "eng9b"
            for lease in (one, two):
                steps = _hook(e, lease)("default")
                assert steps["signer"] == "eng9b" and not steps.get("unsigned") and not steps.get("refused"), steps
            probe = ("from gfso import signin; l = signin.console_lease(); p = signin.held(l); "
                     "print(l in (%r, %r), p and p.name, p and p.via)" % (one, two))
            out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, env=os.environ,
                                 timeout=60)
            assert out.stdout.split() == ["True", "eng9b", _as_taken_by(one)], out
        finally:
            signin.forget_console(one)
            signin.forget_console(two)


def test_another_console_never_gets_the_name_while_the_first_lives(go):
    """The name is one console's: another console reads as no one and is refused the name while the first lives — its
    bridge replaced, the old one gone, the new one alive; once the first has no live connection the name passes, and
    the first, coming back, signs as no one. CONTROL: liveness by the taking bridge alone (ea16ffbc) — the second
    console takes the name from a console still working under it."""
    e, go = go
    _stream(e, go, "engC")
    old, new, theirs = _lease(), _lease(), _lease()
    with _procs(3) as (bridge, their_bridge, their_console):
        try:
            signin.record_console(old, bridge=bridge, console=psutil.Process())
            signin.record_console(theirs, bridge=their_bridge, console=their_console)
            assert go(old, "act_as", name="engC")["name"] == "engC"
            _end(bridge)
            signin.record_console(new, console=psutil.Process())
            assert go(theirs, "act_as").get("signs_as") is None
            out = go(theirs, "act_as", name="engC")
            assert out.get("refused") and "held by another connection" in out["error"], out
            assert go(new, "act_as").get("signs_as") == "engC"
            signin.forget_console(new)                                # …the first console's last connection ends
            assert go(theirs, "act_as", name="engC")["name"] == "engC"
            signin.record_console(new, console=psutil.Process())
            back = go(new, "act_as")
            assert back["kind"] == "none" and "another connection took it" in back["lift"], back
        finally:
            for lease in (old, new, theirs):
                signin.forget_console(lease)


def test_the_taking_is_recorded_once_with_the_connection_that_took_it(go):
    """The taking is one record — the name, the console, the connection that took it (its digest) and its time —:
    another connection of the console signs, and asks the same name again, writing no taking of its own, and its moves
    carry the taking connection (`as:`). CONTROL: a holding per connection — the second refused the name its console
    holds, or a second record; `as:` the mover's own lease — red."""
    e, go = go
    _stream(e, go, "engD")
    one, two = _lease(), _lease()
    taking = lambda: signin._held("SELECT name, lease, since FROM holds WHERE name = 'engD'")  # noqa: E731
    with _procs(2) as bridges:
        try:
            for lease, bridge in zip((one, two), bridges):
                signin.record_console(lease, bridge=bridge, console=psutil.Process())
            assert go(one, "act_as", name="engD")["name"] == "engD"
            first = taking()
            assert [r[:2] for r in first] == [("engD", signin._hash(one))], first
            out = go(two, "act_as", name="engD")
            assert out.get("name") == "engD", out
            go(two, "signal", task_id="engD-root", signal="ACCEPT")
            e.wait_idle()
            assert taking() == first, "a second taking written"
            assert signin._held("SELECT console FROM holds WHERE name = 'engD'") == \
                [(json.dumps(signin.stamp(psutil.Process())),)], "kept under no console"
            assert _accepted_via(e, "engD-root") == [("engD", _as_taken_by(one))]
        finally:
            signin.forget_console(one)
            signin.forget_console(two)


#: the sign-in state as ea16ffbc made it: holdings by lease, no console
_OLD_STATE = """
    CREATE TABLE names (name TEXT PRIMARY KEY, person TEXT NOT NULL);
    CREATE TABLE sessions (hash TEXT PRIMARY KEY, person TEXT NOT NULL, made REAL NOT NULL, host TEXT);
    CREATE TABLE tokens (hash TEXT PRIMARY KEY, id TEXT NOT NULL, person TEXT NOT NULL, name TEXT NOT NULL,
                         made REAL NOT NULL);
    CREATE TABLE codes (hash TEXT PRIMARY KEY, person TEXT NOT NULL, until REAL NOT NULL);
    CREATE TABLE marks (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE holds (lease TEXT PRIMARY KEY, name TEXT NOT NULL, person TEXT NOT NULL, via TEXT NOT NULL,
                        since REAL NOT NULL, lost REAL);
"""


def test_an_old_state_opens_under_many_at_once_and_its_holdings_keep_working(monkeypatch, tmp_path):
    """A sign-in state from before (holdings by lease) opens under many openers at once, none failing — every console's
    hook, shell and bridge open it after an upgrade —; a holding whose connection's record names a console is read
    under that console, so its new bridge signs as the name the gone one took, and one recorded under none stays its
    own connection's. CONTROL: the console's new bridge signing as no one; an opener failing on the column another
    added."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(signin, "LIVE_LEASES", lambda: [])
    old, own, new = _lease(), _lease(), _lease()
    signin._state().parent.mkdir(parents=True)
    with contextlib.closing(sqlite3.connect(signin._state())) as db, db:
        db.executescript(_OLD_STATE)
        db.executemany("INSERT INTO holds VALUES (?, ?, 'local', 'claim', ?, NULL)",
                       [(signin._hash(old), "olda", 1.0), (signin._hash(own), "ownb", 2.0)])
    try:
        with _procs(1) as (bridge,):
            signin.record_console(old, bridge=bridge, console=psutil.Process())
            _end(bridge)
        signin.record_console(new, console=psutil.Process())
        start, read = threading.Barrier(8), []

        def opener():
            start.wait()
            try:
                p = signin.held(new)
                read.append((p.name, p.via) if p else None)
            except Exception as ex:          # noqa: BLE001 — the failure is what is counted
                read.append(repr(ex))
        threads = [threading.Thread(target=opener) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        assert read == [("olda", _as_taken_by(old))] * 8, read
        assert signin.held(own).signs_as == ("ownb",)
    finally:
        signin.forget_console(old)
        signin.forget_console(new)
