"""A client that lived through its server's restart lists the new server's tools, not the ones it read at connect.

The bridge reconnects and replays the client's handshake, and dropped the new session's answer — rightly, the client
has one — and with it the only news that the tools had changed. Measured 2026-12: after an upgrade a client kept the old
schema of `dispute_finding` and could not make the move the new server's refusal named (`kind`, `decided_by`, `cites`).
"""
import anyio
from mcp import ClientSession, types
from mcp.server.fastmcp import FastMCP

from gfso.mcp import connect as C
from tests.test_a_connection_signs_as_its_principal import _serve


def _server(tool: str):
    srv = FastMCP(tool, host="127.0.0.1", port=0)
    srv.add_tool(lambda: tool, name=tool)
    return _serve(srv.streamable_http_app())


def _through_a_restart(monkeypatch):
    """One client session through the bridge: connected to the server before the upgrade, its leg then rebuilt onto the
    one after it. Returns (the initialize result the client saw, its listing before, told, its listing after)."""
    monkeypatch.setattr(C, "_HANDSHAKE", [])
    (old, old_url), (new, new_url) = _server("before"), _server("after")

    async def go():
        to_bridge, from_client = anyio.create_memory_object_stream(16)
        to_client, from_bridge = anyio.create_memory_object_stream(16)
        told, first = anyio.Event(), anyio.CancelScope()

        async def hear(m):
            if isinstance(m, types.ServerNotification) and isinstance(m.root, types.ToolListChangedNotification):
                told.set()

        async def legs():
            with first:
                await C._relay(old_url, from_client, to_client)
            await C._relay(new_url, from_client, to_client)

        async with anyio.create_task_group() as tg:
            tg.start_soon(legs)
            async with ClientSession(from_bridge, to_bridge, message_handler=hear) as session:
                init = await session.initialize()
                before = [t.name for t in (await session.list_tools()).tools]
                first.cancel()                                  # the server behind the bridge is another one now
                with anyio.move_on_after(10):
                    await told.wait()
                after = [t.name for t in (await session.list_tools()).tools]
            tg.cancel_scope.cancel()
        return init, before, told.is_set(), after
    try:
        return anyio.run(go)
    finally:
        old.should_exit = new.should_exit = True


def test_the_initialize_result_the_client_sees_declares_the_tool_list_can_change(monkeypatch):
    init, *_ = _through_a_restart(monkeypatch)
    assert init.capabilities.tools and init.capabilities.tools.listChanged is True, init.capabilities


def test_after_a_reconnect_the_client_is_told_the_tools_changed_and_lists_the_new_servers(monkeypatch):
    _, before, told, after = _through_a_restart(monkeypatch)
    assert before == ["before"]
    assert told, "no notifications/tools/list_changed reached the client after the bridge reconnected"
    assert after == ["after"]
