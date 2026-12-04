"""A call its client cancels while the verb runs ends as cancelled, and the session keeps serving: the verb's worker
thread shielded the await, the wrapper returned as if answered, the SDK answered a second time and its assertion
("Request already responded to") ended the whole session — every call in flight lost, the bridge saying the server
restarted (a tester's run, 2026-11-13; reproduced here before the fix)."""
import threading

import anyio
import mcp.types as t
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from gfso.mcp.server import _bind
from tests.support import make_engine


ENTERED, RELEASED, RETURNED = threading.Event(), threading.Event(), threading.Event()


def slow_verb(engine) -> dict:
    """Runs until the client's cancel has been answered, then answers late."""
    ENTERED.set()
    RELEASED.wait(60)
    RETURNED.set()
    return {"late": True}


def quick_verb(engine) -> dict:
    """Answers at once."""
    return {"ok": True}


def test_a_cancelled_call_ends_and_the_next_call_is_served():
    e = make_engine()
    srv = FastMCP("p")
    srv.add_tool(_bind(e, slow_verb), name="slow")
    srv.add_tool(_bind(e, quick_verb), name="quick")
    got = {}

    async def main():
        async with create_connected_server_and_client_session(srv._mcp_server, raise_exceptions=False) as c:
            async def call_slow():
                try:
                    await c.send_request(t.ClientRequest(t.CallToolRequest(
                        params=t.CallToolRequestParams(name="slow", arguments={}))), t.CallToolResult)
                except Exception as ex:
                    got["slow"] = str(ex)
            async with anyio.create_task_group() as tg:
                tg.start_soon(call_slow)
                await anyio.to_thread.run_sync(ENTERED.wait, 60)
                await c.send_notification(t.ClientNotification(t.CancelledNotification(
                    params=t.CancelledNotificationParams(requestId=c._request_id - 1, reason="moved"))))
                with anyio.fail_after(60):
                    while "slow" not in got:
                        await anyio.sleep(0.02)
            RELEASED.set()                          # …the verb answers after its cancel: the second answer that killed
            await anyio.to_thread.run_sync(RETURNED.wait, 60)
            await anyio.sleep(0.4)                  # …the session, given its turn to do so; later only says it surer
            with anyio.fail_after(60):
                got["quick"] = (await c.call_tool("quick", {})).content[0].text
    try:
        anyio.run(main)
    finally:
        e.stop()
    assert "cancelled" in got.get("slow", "") and '"ok": true' in got.get("quick", "")
