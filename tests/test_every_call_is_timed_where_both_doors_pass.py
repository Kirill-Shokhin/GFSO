"""Every call either door serves leaves one record — its verb or route, project, signer, start, and where its time went:
blocked on the engine, the verb's work, the answer. A `signal` took 7-25 s that no record explained (12-04): the server
kept no time of a call. The record is taken where every call enters the app, `/mcp` included, and the table is bounded.
Durations are the server's own; nothing here asserts a wall-clock threshold, only presence and order."""
import json
import socket
import threading
import time
import urllib.request

import anyio
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from gfso import calls, config, signin
from gfso.mcp import server as MS
from gfso.adapters.llm.stub import StubLLM
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.api.server import create_app
from tests.support import make_engine

SPEC = {"description": "a stream", "criteria": [
    {"name": "accepted", "description": "the author accepts it",
     "check": [{"behaviour": "the result holds", "command": "the author reads the result", "expect": "he accepts it"}]}]}


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path / "data"))   # …a home of each test's own: the writer follows it
    e = make_engine(SqliteStorage(str(tmp_path / "p.db")), llm=StubLLM())
    e.project_name = "timed"
    e.start()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    web = uvicorn.Server(uvicorn.Config(create_app(e, with_mcp=True), port=port, log_level="error"))
    threading.Thread(target=web.run, daemon=True).start()
    while not web.started:
        time.sleep(0.02)
    yield e, f"http://127.0.0.1:{port}", {"Authorization": f"Bearer {signin.issue('engineering')[1]}"}
    web.should_exit = True
    e.stop()


def _mcp(base, cred, verb, args):
    async def go():
        async with streamablehttp_client(f"{base}/mcp", headers={config.CLIENT_HEADER: "code", **cred}) as (r, w, _), \
                ClientSession(r, w) as s:
            await s.initialize()
            return await s.call_tool(verb, args)
    return anyio.run(go)


def _http(base, cred, path, body=None):
    req = urllib.request.Request(base + path, headers={**cred, "Content-Type": "application/json"},
                                 data=None if body is None else json.dumps(body).encode())
    return json.loads(urllib.request.urlopen(req).read())


def _since(t):
    calls.flushed()
    return [r for r in calls.rows() if r["ts"] >= t]


def test_a_call_through_each_door_leaves_its_record(server):
    e, base, cred = server
    t = time.time()
    assert not _mcp(base, cred, "create_task", {"task_id": "n1", "spec": SPEC, "assignee": "engineering"}).isError
    _http(base, cred, "/api/run/get_task", {"task_id": "n1"})
    _http(base, cred, "/api/tools")
    rs = _since(t)
    assert [r["verb"] for r in rs].count("create_task") == [r["verb"] for r in rs].count("get_task") == 1, rs
    got = {(r["door"], r["verb"]): r for r in rs}
    made, read, route = got[("mcp", "create_task")], got[("http", "get_task")], got[("http", "GET /api/tools")]
    for r in (made, read):
        assert r["signer"] == "engineering" and r["project"] == "timed", r
        assert r["status"] == 200 and t <= r["ts"] <= time.time(), r
        assert 0 <= r["wait"] and 0 <= r["work"] and 0 <= r["answer"], r
        assert r["wait"] + r["work"] + r["answer"] <= r["total"], r
    assert route["work"] is None and route["answer"] is None and route["total"] >= route["wait"] >= 0, route
    assert "create_task" in calls.report() and "GET /api/tools" in calls.report()


def test_the_wait_for_the_engines_lock_is_its_own(server, tmp_path):
    """A read while another thread holds the storage, a signal while the engine's loop is held: each call's wait."""
    e, base, cred = server
    _mcp(base, cred, "create_task", {"task_id": "n1", "spec": SPEC, "assignee": "engineering"})
    e.wait_idle()
    for hold, call in ((e._storage._one_write, lambda: _http(base, cred, "/api/run/get_task", {"task_id": "n1"})),
                       (e._act, lambda: _http(base, cred, "/api/run/signal", {"task_id": "n1", "signal": "ACCEPT"}))):
        t, held = time.time(), threading.Event()

        def holder():
            with hold:
                held.set()
                time.sleep(0.3)
        threading.Thread(target=holder).start()
        held.wait()
        call()
        r = _since(t)[-1]
        assert 0 < r["wait"] <= r["total"], r


def test_the_record_is_bounded(server, monkeypatch):
    e, base, cred = server
    monkeypatch.setattr(calls, "KEEP", 3)
    for _ in range(6):
        _http(base, cred, "/api/run/get_graph", {})
    calls.flushed()
    assert len(calls.rows(hours=24 * 365)) == 3


def test_the_replys_reads_of_the_engine_are_work_not_answer(server, monkeypatch):
    """The MCP door's reply carries what it reads off the engine after the verb returned — a chat client's news, the
    frontier's digest: engine work, not the answer's serialising."""
    e, base, cred = server
    news = MS._with_news

    def slow(*a, **k):
        time.sleep(0.3)
        return news(*a, **k)
    monkeypatch.setattr(MS, "_with_news", slow)
    t = time.time()
    assert not _mcp(base, cred, "get_graph", {}).isError
    r = next(r for r in _since(t) if r["verb"] == "get_graph")
    assert r["answer"] < r["work"] <= r["total"], r
