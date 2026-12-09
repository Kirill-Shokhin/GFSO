"""A name is held per project, never across the server (the author, #108: «занятие имени идёт на проект а не на всю
систему … у меня на проекте рдл есть держатель юзера»). Del is one party per node (§2.6) and projects share no node, so
the one conflict is another live console holding the same name in the same project: a console's taking holds it in
each project it works in, the first time it does, and keeps them all; where another holds it, it reads and every move
is refused with the way in — a token's name alike. The check stands where each door settles the call's graph."""
import contextlib
import uuid

import anyio
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from starlette.testclient import TestClient

from gfso import config, signin, tools as T
from gfso.api.server import create_app
from gfso.core.types import TaskId
from gfso.mcp.server import create_server
from gfso.runtime import ProjectRegistry
from tests.support import said_back
from tests.test_a_connection_signs_as_its_principal import HUMAN, _serve, bearer

HELD = "held in project {} by another console"


async def _call(url, headers, verb, args):
    async with streamablehttp_client(url, headers={config.CLIENT_HEADER: "code", **headers}) as (r, w, _), \
            ClientSession(r, w) as s:
        await s.initialize()
        out = await s.call_tool(verb, args)
    return said_back("".join(getattr(c, "text", "") for c in out.content))     # …the door's answer is text


@pytest.fixture
def three(monkeypatch, tmp_path):
    """A server of three projects — `rdl`, `dev`, `probe` — and the rdl console, holding `user` and working in rdl."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    live = []
    monkeypatch.setattr(signin, "LIVE_LEASES", lambda: list(live))
    reg = ProjectRegistry()
    srv = create_server(reg)
    srv.settings.streamable_http_path = "/mcp"
    web, url = _serve(srv.streamable_http_app())

    def console():
        lease = uuid.uuid4().hex
        live.append(lease)
        return lease

    def go(who, verb, **a):
        headers = {config.LEASE_HEADER: who} if isinstance(who, str) else who
        return anyio.run(_call, url, headers, verb, a)

    rdl = console()
    assert go(rdl, "act_as", name="user").get("signs_as") == "user"
    for p in ("dev", "probe", "rdl"):
        reg.engine(p)
    try:
        yield reg, go, console, live
    finally:
        web.should_exit = True
        for p in ("rdl", "dev", "probe", "default"):
            with contextlib.suppress(Exception):
                reg.engine(p, create=False).stop()


def _make(reg, go, who, project, tid):
    """`who`'s create_task in `project`: (whether it landed, its answer)."""
    out = go(who, "create_task", task_id=tid, spec={"description": "a goal", "criteria": [HUMAN]}, project=project)
    e = reg.engine(project, create=False)
    e.wait_idle()
    return e.graph.get_task(TaskId(tid)) is not None, out


def _take(reg, go, who, project, tid, signal="ACCEPT"):
    """`who`'s `signal` in `project` on `tid`, a goal the person set for engq — a goal he sets for another name is his to
    start, so the moves engq's signer makes are on it: (whether it moved the node, its answer)."""
    e = reg.engine(project, create=False)
    if e.graph.get_task(TaskId(tid)) is None:
        T.create_task(e, tid, {"description": "a goal", "criteria": [HUMAN]}, assignee="engq")
        e.wait_idle()
    was = e.graph.get_state(TaskId(tid))
    out = go(who, "signal", task_id=tid, signal=signal, project=project, **({"result": "done"} if signal == "DELIVER" else {}))
    e.wait_idle()
    return e.graph.get_state(TaskId(tid)) != was, out


def test_a_second_console_takes_the_persons_name_and_works_where_the_first_does_not(three):
    """#108's own case: the rdl console holds `user` and works in rdl; a stream console takes `user` with no project
    named and works in dev and probe — switching keeps the name; in rdl it reads and signs nothing, and the rdl console
    alike in dev; once the stream console has ended, dev is the rdl console's to work in. CONTROL: a server-wide holding
    — the stream console's `act_as('user')` refused (red on 3a283e76)."""
    reg, go, console, live = three
    rdl = live[0]
    assert _make(reg, go, rdl, "rdl", "r1")[0]
    reg.use("rdl")          # …the server's active project the one held: a log-in naming none takes none (critic)
    dev = console()
    took = go(dev, "act_as", name="user")
    assert took.get("signs_as") == "user" and took.get("projects") is None, took
    assert _make(reg, go, dev, "dev", "d1")[0] and _make(reg, go, dev, "probe", "p1")[0]
    assert go(dev, "act_as").get("projects") == "dev, probe"
    landed, out = _make(reg, go, dev, "rdl", "r2")
    assert not landed and HELD.format("rdl") in str(out), out
    landed, out = _make(reg, go, rdl, "dev", "d2")
    assert not landed and HELD.format("dev") in str(out), out
    live.remove(dev)
    out = go(rdl, "create_task", task_id="d3", spec={"description": "a goal", "criteria": [HUMAN]}, project="dev")
    assert "by another console" not in str(out) and "already has its root" in str(out), out   # …signed: the verb's own no


def test_a_fresh_session_lands_where_its_console_last_worked_and_reads_where_another_holds_the_name(three):
    """A call naming no project from a fresh session (a `/clear`) lands in the project its console last worked in, never
    the server's active one; in a project another console holds the name in it reads, and its deletion is refused
    without the project being reached. CONTROL: the check unmade at the resolver — the rdl move lands."""
    reg, go, console, live = three
    assert _make(reg, go, live[0], "rdl", "r0")[0]
    dev = console()
    go(dev, "act_as", name="user")
    assert _make(reg, go, dev, "dev", "x0")[0]
    landed, out = _make(reg, go, dev, "rdl", "x1")
    assert not landed and HELD.format("rdl") in str(out), out
    assert "r0" in str(go(dev, "get_graph", project="rdl")), "a read refused"
    assert HELD.format("rdl") in str(go(dev, "delete_project", project="rdl")) and reg.exists("rdl")
    assert _make(reg, go, dev, "probe", "q0")[0] and "x0" in str(go(dev, "get_graph", project="dev"))
    reg.use("rdl")          # …dev, probe, dev: a fresh session lands where it worked last, not where it came first
    out = go(dev, "get_task", task_id="x0")
    assert out["raw"].startswith("x0 · "), out    # …x0 is dev's alone, the server's active project rdl
    go(dev, "get_graph", project="typo")        # …a typo read: no project a fresh session lands in, nor makes
    go(dev, "create_task", task_id="t9", spec={"description": "a goal", "criteria": [HUMAN]})
    assert not reg.exists("typo")
    reg.engine("gone")
    go(dev, "get_graph", project="gone")        # …where it last worked, deleted since: no session makes it again
    reg.delete("gone")
    go(dev, "create_task", task_id="t8", spec={"description": "a goal", "criteria": [HUMAN]})
    assert not reg.exists("gone")
    go(dev, "use_project", project="fresh")              # …a project made is one it works in from its making
    assert "fresh" in go(dev, "act_as").get("projects", "")


def test_one_project_holds_a_name_by_one_live_console(three):
    """Taking `user` in a project another live console holds it in is refused (§2.6), naming the way through; in a
    project nobody holds it, taken. CONTROL: the per-project check absent — both hold it in rdl."""
    reg, go, console, live = three
    assert _make(reg, go, live[0], "rdl", "r0")[0]
    out = go(console(), "act_as", name="user", project="rdl")
    assert out.get("refused") and "held by another connection in rdl" in out["error"] and "§2.6" in out["error"], out
    assert go(console(), "act_as", name="user", project="dev").get("projects") == "dev"


def test_act_as_naming_a_project_not_made_holds_nothing_there(three):
    """A typo is no project: `act_as(name, project='nope')` takes the name and reaches no project, nor makes one; a log-in
    again reaches none either. CONTROL: the named project reached as given; the log-in's own lookup reaching."""
    reg, go, console, _ = three
    one = console()
    out = go(one, "act_as", name="user", project="nope")
    assert out.get("signs_as") == "user" and out.get("projects") is None and not reg.exists("nope"), out
    reg.use("probe")        # …nor does logging in again reach the server's active project
    assert go(one, "act_as", name="user").get("projects") is None


def test_a_token_signs_its_name_but_where_a_console_holds_it(three):
    """A console launched with a name's token signs it in every project but one where a console holds that name: one
    signer a project. CONTROL: a token never checked — its dev move lands."""
    reg, go, console, _ = three
    signin.own("engq")
    held = console()
    assert go(held, "act_as", name="engq").get("signs_as") == "engq"
    assert _take(reg, go, held, "dev", "t0")[0]
    landed, out = _take(reg, go, bearer("engq"), "dev", "t0", "DELIVER")
    assert not landed and HELD.format("dev") in str(out), out
    assert _take(reg, go, bearer("engq"), "probe", "t2")[0]


def test_the_http_door_checks_the_project_its_call_opens(three):
    """A console's shell call with its lease (`gfso run …`) moves where its console may, and is refused in a project
    another console holds its name in — a verb and a project's deletion alike. CONTROL: `/api/run` unchecked — the rdl
    verb lands."""
    reg, go, console, live = three
    assert _make(reg, go, live[0], "rdl", "r0")[0]
    dev = console()
    go(dev, "act_as", name="user")
    c = TestClient(create_app(reg.engine("dev", create=False), registry=reg), base_url="http://127.0.0.1",
                   headers={config.LEASE_HEADER: dev})
    c.cookies.clear()
    spec = {"task_id": "h1", "spec": {"description": "a goal", "criteria": [HUMAN]}}
    out = c.post("/api/run/create_task?project=rdl", json={**spec, "parent_id": "r0", "covers": ["accepted"]})
    reg.engine("rdl", create=False).wait_idle()
    assert reg.engine("rdl", create=False).graph.get_task(TaskId("h1")) is None and HELD.format("rdl") in out.text, \
        out.text
    assert c.delete("/api/projects/rdl").status_code == 403 and reg.exists("rdl")
    assert c.post("/api/projects/use", json={"name": "rdl"}).status_code == 403
    assert HELD.format("rdl") in c.get("/api/steps?project=rdl").json().get("refused", ""), "the hook read as held"
    c.post("/api/run/create_task?project=dev", json={**spec, "task_id": "h2"})
    reg.engine("dev", create=False).wait_idle()
    assert reg.engine("dev", create=False).graph.get_task(TaskId("h2")) is not None
