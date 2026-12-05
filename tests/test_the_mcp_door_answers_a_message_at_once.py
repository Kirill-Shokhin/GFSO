"""A message to the MCP door is answered by its handler at once, signed by one resolve of its credential. The call record
(`gfso calls`) showed every message answered first with a 307 (`/mcp` → `/mcp/`) and its credential resolved three
times — once on the redirect, twice on the message (the door's layer, then the verb's wrapper again) — each resolve
asking the OS who owns the connection's other end: most of a signal's time at the door was the door's own."""
import time

import anyio
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from gfso import config, signin
from tests.test_every_call_is_timed_where_both_doors_pass import _since, server  # noqa: F401 — the fixture

N = 5


def _messages(base, cred, path):
    """`N` verbs sent over one session at `path`, each answered."""
    async def go():
        async with streamablehttp_client(base + path, headers={config.CLIENT_HEADER: "code", **cred}) as (r, w, _), \
                ClientSession(r, w) as s:
            await s.initialize()
            for _ in range(N):
                assert not (await s.call_tool("get_graph", {})).isError
    anyio.run(go)


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
def test_each_message_is_answered_by_the_handler_signed_by_one_resolve(server, monkeypatch, path):  # noqa: F811
    e, base, cred = server
    asked, ours = [], signin.peer_is_ours
    monkeypatch.setattr(signin, "peer_is_ours", lambda *a: asked.append(a) or ours(*a))
    t = time.time()
    _messages(base, cred, path)
    rs = [r for r in _since(t) if r["door"] == "mcp"]
    assert [r["status"] for r in rs if r["status"] in (307, 308)] == [], rs   # …no redirect, either spelling
    assert sum(r["verb"] == "get_graph" for r in rs) == N, rs
    # …and the OS asked once per connection (`signin._of_peer`): this client closes each message's stream at its answer,
    # before the stream's end, so its pool keeps no connection and every message arrives on a new one
    assert len(asked) == len(set(asked)) <= len(rs), (asked, len(rs))
