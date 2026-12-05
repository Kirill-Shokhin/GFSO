"""The bridge a session speaks through: what it keeps so a reconnect lands on a LIVE session."""
import socket
import threading
import time
from types import SimpleNamespace

import anyio
import pytest
import uvicorn
from mcp import ClientSession
from mcp.server.fastmcp import FastMCP

from gfso.mcp import protocol as P
from gfso.mcp import connect as C
from tests.support import held_clock, until



def test_the_bridge_keeps_the_handshake_so_a_reconnect_has_a_live_session():
    """The reconnect existed and a whole agent-door run still died on "Session terminated".

    A reconnect opens a FRESH upstream session, and the client never sends its handshake again — it
    believes it is already initialized. So the new session was never initialized and every call
    through it failed exactly like the dead one it had just replaced (measured 2026-08-21: an entire
    run driven from the CLI mirror instead, because the agent door answered nothing for fifty
    minutes). What opens a session is kept, and replayed."""

    class _Root:
        def __init__(self, method):
            self.method = method

    class _Msg:
        def __init__(self, method):
            self.root = _Root(method)

    C._HANDSHAKE.clear()
    C._remember_handshake(_Msg("tools/call"))
    assert C._HANDSHAKE == []                      # …ordinary traffic is not a handshake
    init = _Msg("initialize")
    C._remember_handshake(init)
    C._remember_handshake(_Msg("notifications/initialized"))
    assert [m.root.method for m in C._HANDSHAKE] == ["initialize", "notifications/initialized"]
    C._remember_handshake(_Msg("initialize"))      # …a second one replaces, never appends
    assert [m.root.method for m in C._HANDSHAKE] == ["initialize"]
    C._HANDSHAKE.clear()


def test_the_bridge_reads_a_requests_id_and_bounds_its_wait():
    """Two calls of the two simplest verbs in the product ate a whole session — 30 minutes each.

    The dead-session detector fires only when the server ANSWERS; after a restart the upstream can
    instead go quiet, and the client then waits out its own idle timeout (Claude Code: 1800s) with no
    progress, no error, and no way to tell "working hard" from "will never answer". Measured on the
    agent door 2026-08-22, while the same server answered HTTP in 70 ms. The bridge now times what it
    forwards and breaks — which is the rebuild-and-replay path it already has."""
    class _Msg:
        def __init__(self, rid):
            self.message = type("M", (), {"root": type("R", (), {"id": rid})()})()

    assert C._request_id(_Msg(7)) == 7
    assert C._request_id(object()) is None                # a notification carries no id

    # …and the cap is well under any client's idle timeout: the point is a legible failure
    assert 0 < C._CALL_TIMEOUT_S <= 300


def _quick_bridge(monkeypatch):
    """The bridge's clocks, in fractions of a second."""
    monkeypatch.setattr(C, "_CALL_TIMEOUT_S", 0.3)
    monkeypatch.setattr(C, "_ALIVE_WAIT_S", 0.5)
    monkeypatch.setattr(C, "_WATCH_EVERY_S", 0.05)


def test_a_session_that_answers_nothing_breaks_the_watch(monkeypatch):
    """The silence the watch exists for stays a break: asked once, and no answer."""
    _quick_bridge(monkeypatch)
    asked = []

    async def ask():
        asked.append(1)

    async def go():
        await C._watch_unanswered({"call": time.monotonic()}, anyio, ask, {}, None)

    with pytest.raises(ConnectionError):
        anyio.run(go)
    assert len(asked) == 1


def test_a_verb_longer_than_the_watch_is_answered_once_through_the_real_bridge(monkeypatch):
    """A live session keeps its long call: the verb runs ONCE, its answer arrives, and the bridge's own question never
    reaches the client. Broken on silence, a `plan` over 180 s came back "not answered", was sent again and paid again,
    each 204 s (rehearsal, 2026-11-03); the progress said to clear it carries no id and cleared nothing."""
    # …the bridge's clock held: the call's age passes the session's question and its wait only when moved here
    clock, seen, watch, release = held_clock(monkeypatch, C), {"ticks": 0}, C._watch_unanswered, threading.Event()
    monkeypatch.setattr(C, "_WATCH_EVERY_S", 0.05)

    async def watching(pending, anyio_, ask, alive, late):       # …its `alive` read, its ticks counted
        async def sleep(s):
            seen["ticks"] += 1
            await anyio_.sleep(s)
        seen["alive"] = alive
        await watch(pending, SimpleNamespace(sleep=sleep), ask, alive, late)
    monkeypatch.setattr(C, "_watch_unanswered", watching)
    ran = []
    server = FastMCP("slow", host="127.0.0.1", port=0)

    @server.tool()
    async def slow() -> str:      # off the server's loop, as a verb of the product is (`_bind`)
        ran.append(1)
        await anyio.to_thread.run_sync(release.wait, 60)
        return "done"

    def drive():
        """The call outlives the question: the session asked and answering, then the question's own wait passed — a
        watch that read the call's age past the session's answer breaks the leg two ticks later."""
        until(lambda: ran)
        clock[0] += C._CALL_TIMEOUT_S + 1
        until(lambda: "at" in seen.get("alive", {}))
        clock[0] += C._ALIVE_WAIT_S + 1
        t = seen["ticks"]
        until(lambda: seen["ticks"] >= t + 2)
        release.set()

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    web = uvicorn.Server(uvicorn.Config(server.streamable_http_app(), port=port, log_level="error"))
    threading.Thread(target=web.run, daemon=True).start()
    until(lambda: web.started)
    threading.Thread(target=drive, daemon=True).start()

    async def go():
        to_bridge, from_client = anyio.create_memory_object_stream(16)
        to_client, from_bridge = anyio.create_memory_object_stream(16)
        async with anyio.create_task_group() as tg:
            tg.start_soon(C._relay, f"http://127.0.0.1:{port}/mcp", from_client, to_client)
            async with ClientSession(from_bridge, to_bridge) as session:
                await session.initialize()
                out = await session.call_tool("slow")
            tg.cancel_scope.cancel()
        return out

    try:
        out = anyio.run(go)
    finally:
        web.should_exit = True
    assert out.content[0].text == "done" and not out.isError
    assert len(ran) == 1


def test_a_call_past_the_ceiling_is_answered_on_a_live_session(monkeypatch):
    """A verb that never returns on a session that answers: the wait ends with a word, under the client's own ceiling,
    the leg left standing for the rest (critic: unbounded after the question to the session was added)."""
    _quick_bridge(monkeypatch)
    monkeypatch.setattr(C, "_CALL_CEILING_S", 0.4)
    pending, alive, late, box = {"call": time.monotonic()}, {}, [], {}

    async def ask():
        alive["at"] = time.monotonic()

    async def past(rid):
        late.append(rid)
        pending.pop(rid)
        box["scope"].cancel()

    async def go():
        with anyio.move_on_after(60) as box["scope"]:
            await C._watch_unanswered(pending, anyio, ask, alive, past)

    anyio.run(go)
    assert late == ["call"]


#: what a fresh agent of either kind must read before its first call
_BOTH = ("auto_decompose(plan=path)", "its `say` asks",
         "never ask its value in chat", "protocol(section)",
         # …and where the agent finds what stands behind the product when the person asks (the author, 11-15)
         "https://github.com/Kirill-Shokhin/GFSO/tree/main/docs", "THEORY.md", "applied_gfso_v4_en.md", "Lean 4",
         "never route around a rule", "You speak for GFSO", "canon(section)",
         # …and the one rule a host executor rests on, which stood under the cut (critic, 11-15)
         "the person's choice, made on their page", "never make it yourself")
#: what one kind's agent must read and the other's must not: a wake or a shell it lacks, it would act on
_ONLY = {"code": ("gfso wait project=<project>", "`gfso setup --by-the-person`; never on a tool's prompt", "git init",
                  "`path` if none"),
         "chat": ("are theirs, in a terminal", "gfso setup --desktop", "the person opens `path`",
                  "hand the turn back to the person")}


@pytest.mark.parametrize("kind", sorted(_ONLY))
def test_the_whole_path_stands_where_the_client_does_not_cut_the_instructions(kind):
    """Claude Code cut the server's instructions at 4096 characters ("never dec… [truncated]"): the link at the go, the
    wait and the report of the end stood past it, and no fresh agent read them (critic, measured). Each kind's text is
    whole under the cut, and holds nothing its client cannot do (the author, 2026-11-15)."""
    seen = P.BY_KIND[kind]
    # …4096 whether the client counts characters or UTF-8 bytes, a little short of it
    assert len(seen) <= 4080 and len(seen.encode("utf-8")) <= 4080, (len(seen), len(seen.encode("utf-8")))
    for said in _BOTH + _ONLY[kind]:
        assert said in seen, said
    for said in _ONLY["chat" if kind == "code" else "code"] + ("<!--", "If your session has no shell", "never waiting"):
        assert said not in seen, said
