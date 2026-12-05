"""Multi-project registry: a project = one GOAL — one rooted TREE in its OWN DB file, physically
isolated
(cross-project Dep unrepresentable by construction). It read "one graph (forest)" while a
project could hold several parentless nodes; it holds exactly one, because the root carries the goal's
criteria and V(root) is the goal's verdict, so a second root is a second verdict with no rule
composing them. Verbs route per-call via `project` or follow
the ACTIVE project; back-compat: default project = the env-configured engine, nothing changes."""
import asyncio
import inspect
import os
import sqlite3
import threading as th
import time
from datetime import datetime

import anyio
import pytest

from fastapi.testclient import TestClient

from gfso.api.server import create_app, _start_reaper
from gfso.mcp.server import create_server, _bind
from gfso.runtime import ProjectRegistry
from gfso.core.types import AgentId, Mode, State, TaskId
from gfso.delegate import _DISPATCHERS
from gfso import tools as T, tools_llm as TL
from gfso.config import CALLER, STANDING
from gfso.adapters.llm.stub import StubLLM
from tests.support import a_repository, criterion, make_engine, until
from gfso.mcp import server as S


def _reg(monkeypatch, tmp_path):
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    monkeypatch.setenv("GFSO_STORAGE", "memory")   # default project in-memory for test speed
    return ProjectRegistry()


def _mk(engine, tid):
    T.create_task(engine, tid, {"description": tid, "criteria": [criterion("a", "A")]}, "x")


def test_projects_are_isolated_graphs(monkeypatch, tmp_path):
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GFSO_STORAGE", raising=False)  # named projects: real sqlite files
    reg = ProjectRegistry()                            # default project never materialized here
    a, b = reg.engine("proj_a"), reg.engine("proj_b")
    _mk(a, "t1")
    assert a.graph.get_task(T.TaskId("t1")) is not None
    assert b.graph.get_task(T.TaskId("t1")) is None          # physical isolation
    assert (tmp_path / "proj_a.db").exists() and (tmp_path / "proj_b.db").exists()
    # same name → same engine (cached, one owner per process)
    assert reg.engine("proj_a") is a
    a.stop(); b.stop()


def test_active_project_switch_and_list(monkeypatch, tmp_path):
    reg = _reg(monkeypatch, tmp_path)
    assert reg.active == "default"
    default_eng = reg.engine()
    eng_a = reg.use("alpha")
    assert reg.active == "alpha" and reg.engine() is eng_a and reg.engine() is not default_eng
    lst = reg.list()
    assert lst["active"] == "alpha" and "default" in lst["projects"] and "alpha" in lst["projects"]
    default_eng.stop(); eng_a.stop()


def test_registry_fires_on_create_hook_for_new_projects(monkeypatch, tmp_path):
    """A new project is an EVENT, not a poll target: the registry calls its `_on_create` hook once per
    genuinely-new project — the server broadcasts that so every UI refreshes its project list live (no reload)."""
    reg = _reg(monkeypatch, tmp_path)
    created = []
    reg._on_create = created.append
    reg.engine("alpha"); reg.engine("alpha")               # second access is cached → no duplicate event
    reg.use("beta")
    assert created == ["alpha", "beta"]                    # exactly one event per newly created project


def test_bad_project_name_rejected(monkeypatch, tmp_path):
    reg = _reg(monkeypatch, tmp_path)
    for bad in ("../evil", "a b", "x" * 65, ""):
        with pytest.raises(ValueError):
            reg.use(bad) if bad else reg.use("../also")


def _call(w, *a, **kw):
    """Drive a bound MCP tool the way the SDK does: it is a coroutine now, because a synchronous
    tool is awaited INLINE on the event loop and one blocking verb froze the whole server."""
    async def served():
        """…under the principal its door resolves: a local client with no credential, the standing agent."""
        token = CALLER.set(STANDING)
        try:
            return await w(*a, **kw)
        finally:
            CALLER.reset(token)
    return anyio.run(served)


def test_mcp_bind_gains_project_param_and_routes(monkeypatch, tmp_path):
    reg = _reg(monkeypatch, tmp_path)
    w = _bind(reg, T.get_task)
    params = inspect.signature(w).parameters
    assert "project" in params and params["project"].default is None
    _mk(reg.engine("p1"), "n1")
    assert _call(w, "n1", project="p1")["id"] == "n1"         # explicit per-call routing
    assert "p1" in _call(w, "n1").get("error", "")           # no project chosen yet — told which exist
    reg.use("p1")
    assert _call(w, "n1")["id"] == "n1"                        # follows the active switch
    for e in list(reg._engines.values()):
        e.stop()


def test_mcp_bind_project_param_with_var_keyword(monkeypatch, tmp_path):
    """A tool with a VAR_KEYWORD — the injected `project` must precede it or the signature is invalid
    (this crashed the whole MCP server on startup with -32000, live 2026-07-03; `signal` has since
    moved to explicit params — a transport bug: **payload never decodes over the MCP schema — but the
    binding invariant stays locked here on a synthetic tool)."""
    reg = _reg(monkeypatch, tmp_path)

    def varkw_tool(engine, task_id: str, **payload) -> dict:
        return {"task_id": task_id, "n": len(payload)}

    w = _bind(reg, varkw_tool)                          # must not raise
    kinds = [p.kind for p in inspect.signature(w).parameters.values()]
    assert kinds.index(inspect.Parameter.KEYWORD_ONLY) < kinds.index(inspect.Parameter.VAR_KEYWORD)
    # the REAL signal verb, as the door binds it (`tools_llm.TOOLS`): `source` is signed by the call's credential
    # (impersonation impossible over this door) and gone from the signature; payload params route intact
    ws = _bind(reg, TL.TOOLS["signal"])
    assert "source" not in inspect.signature(ws).parameters
    T.create_task(reg.engine("pk"), "s1", {"description": "mine",
                                           "criteria": [criterion("a", "A")]})  # Del=agent
    assert _call(ws, "s1", "ACCEPT", project="pk")["state"] == "EXECUTING"
    assert _call(ws, "s1", "DELIVER", result="paths…", project="pk")["state"] == "VALIDATING"
    # a node delegated to someone else does NOT move on the agent's signal (FSM: source ≠ Del).
    # Its own project: `pk` already has its root, and a project has exactly one.
    _mk(reg.engine("pk2"), "his")                       # Del="x"
    assert _call(ws, "his", "ACCEPT", project="pk2")["accepted"] is False
    for e in list(reg._engines.values()):
        e.stop()


def test_create_server_with_registry_builds_all_tools(monkeypatch, tmp_path):
    """The whole-server smoke that would have caught the -32000 startup crash."""
    pytest.importorskip("mcp")
    reg = _reg(monkeypatch, tmp_path)
    listed = asyncio.run(create_server(reg).list_tools())
    tools = {t.name for t in listed}
    assert {"signal", "use_project", "list_projects", "delete_project", "auto_decompose",
            "validate_result", "register_agent", "list_agents"} <= tools
    # signal's payload is EXPLICIT typed params on the wire (a **payload never decodes over MCP —
    # DELIVER results silently vanished, observed live 2026-07-03); `source` is PINNED off the wire
    sig_props = next(t for t in listed if t.name == "signal").inputSchema["properties"]
    assert {"result", "failed_criteria", "reason",
            "blocker_task_id", "blocker_task_ids"} <= set(sig_props)
    assert "source" not in sig_props                    # the agent's door signs as the agent, always
    for e in list(reg._engines.values()):
        e.stop()


def test_api_projects_endpoints(monkeypatch, tmp_path):
    reg = _reg(monkeypatch, tmp_path)
    app = create_app(reg.engine(), registry=reg)
    with TestClient(app) as c:
        d = c.get("/api/projects").json()
        assert d["active"] == "default"
        assert c.post("/api/projects/use", json={"name": "beta"}).json()["active"] == "beta"
        _mk(reg.engine(), "in_beta")                    # active engine = beta now
        assert c.get("/api/tasks/in_beta").json()["id"] == "in_beta"   # UI follows the switch
        assert c.post("/api/projects/use", json={"name": "../evil"}).status_code == 422
    for e in list(reg._engines.values()):
        e.stop()


def test_delete_project_full_cycle(monkeypatch, tmp_path):
    """The deletion verb: a LOADED sqlite project is stopped, its connection CLOSED (Windows keeps
    the file locked until then — the historical reason deletion needed a verb at all) and its file
    removed; refusals guard `default` and the ACTIVE project (switch away first); the registry-list
    hook fires so UIs refresh; a cold file-only project (engine never loaded) deletes too."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GFSO_DB_PATH", str(tmp_path / "gfso_default.db"))
    monkeypatch.delenv("GFSO_STORAGE", raising=False)      # named projects: real sqlite files
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    reg = ProjectRegistry()
    _mk(reg.engine("victim"), "t1")
    assert (tmp_path / "victim.db").exists()
    with pytest.raises(ValueError):
        reg.delete("default")                              # env-configured engine — no file to own
    reg.use("victim")
    with pytest.raises(ValueError):
        reg.delete("victim")                               # ACTIVE — the misclick guard
    reg.use("default")
    with pytest.raises(ValueError, match="CANCEL"):
        reg.delete("victim")                               # its work is issued and not ended (§12.6)
    v = reg.engine("victim")
    t = v.graph.get_task(TaskId("t1"))
    t.state = State.ABANDONED
    v._graph.save_task(t)
    events = []
    reg._on_create = events.append
    out = reg.delete("victim")
    assert "victim" not in out["projects"]
    assert not (tmp_path / "victim.db").exists()           # connection closed → unlink succeeded
    assert events == ["victim"]                            # UI project lists refresh on delete too
    (tmp_path / "ghost.db").write_bytes(b"")               # cold project: file exists, engine never loaded
    reg.delete("ghost")
    assert not (tmp_path / "ghost.db").exists()
    for e in list(reg._engines.values()):
        e.stop()


def test_api_delete_project(monkeypatch, tmp_path):
    reg = _reg(monkeypatch, tmp_path)
    app = create_app(reg.engine(), registry=reg)
    with TestClient(app) as c:
        c.post("/api/projects/use", json={"name": "beta"})
        assert c.delete("/api/projects/beta").status_code == 422       # active — refused
        c.post("/api/projects/use", json={"name": "default"})
        assert "beta" not in c.delete("/api/projects/beta").json()["projects"]
        assert c.delete("/api/projects/default").status_code == 422    # default — refused
    for e in list(reg._engines.values()):
        e.stop()


def test_single_project_backcompat(monkeypatch):
    """A bare Engine (no registry): /api/projects degrades gracefully, MCP _bind adds no param."""
    e = make_engine(llm=StubLLM(), validate_signals=True)
    e.start()
    assert "project" not in inspect.signature(_bind(e, T.get_task)).parameters
    with TestClient(create_app(e)) as c:
        # `total` rides along on the single-project answer too: one shape for one question, whether
        # or not there is a registry behind it (the filter arrived with the ~350-name blob).
        assert c.get("/api/projects").json() == {"active": "default", "projects": ["default"],
                                                 "total": 1}
        assert c.post("/api/projects/use", json={"name": "x"}).status_code == 400
    e.stop()


def test_api_per_tab_project_scope(monkeypatch, tmp_path):
    """Two browser TABS = two projects at once: ?project= on any /api call (and the WS url) scopes THAT
    request to that project's engine — no global switching needed."""
    reg = _reg(monkeypatch, tmp_path)
    _mk(reg.engine("tab_a"), "in_a")
    _mk(reg.engine("tab_b"), "in_b")
    app = create_app(reg.engine(), registry=reg)
    with TestClient(app) as c:
        a = {t["id"] for t in c.get("/api/tasks?project=tab_a").json()}
        b = {t["id"] for t in c.get("/api/tasks?project=tab_b").json()}
        assert a == {"in_a"} and b == {"in_b"}
        assert c.get("/api/tasks").json() == []          # no param → the active (default) project
    for e in list(reg._engines.values()):
        e.stop()


def test_mcp_session_scoped_project_resolution(monkeypatch, tmp_path):
    """One shared server, several agent sessions: each session's use_project sets ITS default —
    resolution precedence = explicit `project` param → the session's project → the global active."""
    reg = _reg(monkeypatch, tmp_path)
    res = S._resolver(reg)

    class _Ctx:                                          # the shape _session_key reads
        def __init__(self):
            class RC: session = object()
            self.request_context = RC()

    s1, s2 = _Ctx(), _Ctx()
    S._SESSION_PROJECTS[S._session_key(s1)] = "sess_one"
    _mk(res(None, s1), "t_one")                          # lands in sess_one
    assert res(None, s1).graph.get_task(T.TaskId("t_one")) is not None
    with pytest.raises(ValueError, match="sess_one"):     # s2 named none, the fallback is `default`: told, not defaulted
        res(None, s2)
    assert res("sess_one", s2).graph.get_task(T.TaskId("t_one")) is not None  # explicit param outranks
    monkeypatch.setenv("GFSO_PROJECT", "default")        # a deployment that says `default` is heard
    assert res(None, s2).graph.get_task(T.TaskId("t_one")) is None      # s2 → global active (default)
    for e in list(reg._engines.values()):
        e.stop()


def test_lease_lifecycle_and_reaper(monkeypatch, tmp_path):
    """The shared server mirrors its sessions: leases renew via heartbeats; once ANY lease existed
    and the last one expires/drops, the reaper fires the exit; /api/shutdown = the manual `gfso down`."""
    reg = _reg(monkeypatch, tmp_path)
    app = create_app(reg.engine(), registry=reg)
    exited = []
    app.state.exit_fn = lambda: exited.append(True)

    class _Read(dict):
        """The leases, counting the reaper's passes over them."""
        passes = 0

        def items(self):
            if "_loop" in th.current_thread().name:
                _Read.passes += 1
            return super().items()
    app.state.leases = _Read()
    passed = lambda n: until(lambda: _Read.passes >= n)
    # …a grace far past a loaded machine's gap between two heartbeats: a lease kept alive is never read as expired
    _start_reaper(app, grace=30, interval=0.05)
    with TestClient(app) as c:
        passed(2)
        assert not exited                                      # no lease ever → never reaps (UI-only use)
        assert c.post("/api/lease", json={"id": "s1"}).json()["sessions"] == 1
        passed(_Read.passes + 2)                               # …a whole pass of the reaper over the live lease
        c.post("/api/lease", json={"id": "s1"})               # heartbeat keeps it alive
        passed(_Read.passes + 2)
        assert not exited
        c.delete("/api/lease/s1")                              # last session gone
        until(lambda: exited)
        assert exited                                          # server exits itself
        # manual shutdown endpoint (gfso down)
        exited.clear()
        assert c.post("/api/shutdown").json()["ok"] is True
        until(lambda: exited)
        assert exited
    for e in list(reg._engines.values()):
        e.stop()


def test_projects_are_listed_newest_first_with_their_stamps(tmp_path, monkeypatch):
    """Alphabetical order made the picker useless the moment the installation had a history: 271
    projects from finished runs and probes, with the live one 69th — a list that cannot show you what
    you are working on. Recency is the fact a picker needs, and the database's own mtime already
    carries it, so nothing new is tracked and nothing has to be DELETED to make the list readable
    (those files are the provenance of past measurements)."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    # …and the default project's file of its own: the suite's shared one is written by any test just before, and
    # ranked above these on CI (red on every leg of backup/0.4.0, green where it happened to be older)
    monkeypatch.setenv("GFSO_DB_PATH", str(tmp_path / "gfso.db"))
    for name in ("old_run", "middle_run", "new_run"):
        (tmp_path / f"{name}.db").write_bytes(b"")
        time.sleep(0.01)
    now = time.time()
    os.utime(tmp_path / "old_run.db", (now - 900, now - 900))
    os.utime(tmp_path / "middle_run.db", (now - 300, now - 300))

    listing = ProjectRegistry(data_dir=str(tmp_path)).list()
    assert listing["projects"][:3] == ["new_run", "middle_run", "old_run"]
    assert listing["last_active"]["new_run"] >= listing["last_active"]["old_run"]


def test_a_project_written_through_its_wal_is_listed_as_recent(tmp_path, monkeypatch):
    """A WAL-mode database takes its writes in `-wal` until a checkpoint, so the file's own stamp is
    the last CHECKPOINT: a project worked in all afternoon was listed from two weeks earlier, below a
    hundred finished probes (2026-09-24). An empty WAL is not a write — a read-only open makes one."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GFSO_DB_PATH", str(tmp_path / "gfso.db"))    # the default's own file, as above
    now = time.time()
    for name, age in (("worked_today", 900), ("merely_looked_at", 300)):
        (tmp_path / f"{name}.db").write_bytes(b"")
        os.utime(tmp_path / f"{name}.db", (now - age, now - age))
    (tmp_path / "worked_today.db-wal").write_bytes(b"frames")
    (tmp_path / "merely_looked_at.db-wal").write_bytes(b"")
    os.utime(tmp_path / "merely_looked_at.db-wal", (now + 60, now + 60))
    assert ProjectRegistry().list()["projects"][:2] == ["worked_today", "merely_looked_at"]


def test_the_project_list_says_where_each_root_stands(monkeypatch, tmp_path):
    """A picker of bare names could not say which project is finished — each had to be opened. The
    root answers it, read from the engine when the project is loaded and PEEKED at on disk when it
    is not (building its engine would start its dispatcher), and the peek leaves nothing behind."""
    reg = _reg(monkeypatch, tmp_path)
    monkeypatch.delenv("GFSO_STORAGE")                  # named projects: real sqlite files
    for n in ("loaded", "closed"):
        _mk(reg.engine(n), "root")
    reg.engine("bare")
    _closed(reg, "closed")
    app = create_app(reg.engine(), registry=reg)
    with TestClient(app) as c:
        about = c.get("/api/projects").json()["about"]
    root = {n: about[n] and about[n]["goal"] for n in about}
    assert root["closed"]["state"] == root["loaded"]["state"] == "OFFERED"
    assert root["loaded"]["name"] is None and root["loaded"]["started"]
    assert root["bare"] is None
    assert "closed" not in reg._engines, "listing a project built its engine"
    assert not list(tmp_path.glob("closed.db-*")), "the peek left WAL files beside a closed project"
    for e in list(reg._engines.values()):
        e.stop()


def _closed(reg, name):
    eng = reg._engines.pop(name)
    _DISPATCHERS.pop(id(eng)).stop()         # …left running, it polled the closed database, and said so, to the suite's end
    eng.stop()
    eng._graph._storage.close()


def _stamp_log(path, launched, rows):
    """Set a project file's goal launched `launched` seconds ago, and its log to `rows` of (seconds ago,
    source) — the time of each act."""
    at = lambda ago: datetime.fromtimestamp(time.time() - ago).isoformat()
    with sqlite3.connect(path) as c:
        c.execute("UPDATE tasks SET created_at = ? WHERE parent_id IS NULL", (at(launched),))
        c.execute("DELETE FROM audit_log")
        for ago, source in rows:
            c.execute("INSERT INTO audit_log (ts, task_id, signal, source) VALUES (?, 'root', 'X', ?)",
                      (at(ago), source))


def test_a_project_is_listed_by_when_it_was_worked_in_not_when_it_was_looked_at(monkeypatch, tmp_path):
    """The list put old runs on top (the author, 2026-10-24: «в топе списка сейчас вообще старый мусор»):
    loading a project's engine — a read of it on the shared server — rewrites its file and lapses what
    its deadlines owe, so by the file's stamp the projects LOOKED at today rose above the ones worked
    in. The list goes by the last act of a party or a model call; a log of lapses alone still dates it."""
    reg = _reg(monkeypatch, tmp_path)
    monkeypatch.delenv("GFSO_STORAGE")
    monkeypatch.setenv("GFSO_DB_PATH", str(tmp_path / "gfso.db"))   # `default` is not another test's file
    for n in ("worked", "looked", "clock_only"):
        _mk(reg.engine(n), "root")
        _closed(reg, n)
    _stamp_log(str(tmp_path / "worked.db"), 3600, [(600, "user")])
    _stamp_log(str(tmp_path / "looked.db"), 30 * 86400, [(3 * 86400, "user"), (5, None)])
    _stamp_log(str(tmp_path / "clock_only.db"), 40 * 86400, [(5 * 86400, None)])
    now = time.time()
    for n, age in (("looked", 0), ("worked", 3600), ("clock_only", 60 * 86400)):
        os.utime(tmp_path / f"{n}.db", (now - age, now - age))
    listing = ProjectRegistry().list()
    assert listing["projects"] == ["worked", "looked", "clock_only", "default"]
    assert abs(now - 3 * 86400 - listing["last_active"]["looked"]) < 5
    assert abs(now - 5 * 86400 - listing["last_active"]["clock_only"]) < 5


def test_use_project_takes_the_word_every_other_verb_uses():
    """Every verb spells it `project`; this one alone wanted `name`.

    Measured 2026-08-21 through the MCP door: a caller passing `project=` — as they had on every
    other call in the session — lost a round to a validation error, for a difference nobody could
    infer. Both spellings work now, and asking with neither says which words it takes."""
    reg = ProjectRegistry(default_storage="memory", default_llm="stub", seed=False)
    srv = create_server(reg)
    use = next(t for t in srv._tool_manager.list_tools() if t.name == "use_project")
    params = set(use.parameters.get("properties", {}))
    assert {"name", "project"} <= params


def test_entering_a_project_says_the_move_the_graph_waits_on():
    """An agent on claude-sonnet-5-5, told to run the work through a gfso project, switched into the empty project,
    heard only a project list back, and did the whole task outside the graph — its "done" a chat line no verdict
    stands behind (GB_coreutils_tmlowg001, 2026-10-09). Entering a project is a move like a signal, and its reply
    carries the next one, from the same reader the signals use (`tools.next_for`).

    CONTROL: return `_brief(...)` alone from `use_project` and this goes red."""
    reg = ProjectRegistry(default_storage="memory", default_llm="stub", seed=False)
    use = next(t for t in create_server(reg)._tool_manager.list_tools() if t.name == "use_project")
    empty = use.fn(project="fresh")
    assert empty["active"] == "fresh" and empty["mode"] is None
    # the mode before the plan: who holds the work is the user's choice, asked first
    assert empty["next"].index("set_mode") < empty["next"].index("auto_decompose"), empty["next"]
    reg.engine("fresh").set_mode(Mode.SOLO, None, AgentId("user"))
    chosen = use.fn(project="fresh")
    assert chosen["mode"]["mode"] == "solo" and "set_mode" not in chosen["next"] and "auto_decompose" in chosen["next"]
    T.create_task(reg.engine("fresh"), "root", {"description": "a goal", "criteria": [criterion("c1", "holds")]},
                  assignee="user")
    reg.engine("fresh").wait_idle()
    staged = use.fn(project="fresh")
    assert staged["next"] and "auto_decompose" not in staged["next"], "the reply names the graph as it now stands"
    for e in list(reg._engines.values()):
        e.stop()


def test_entering_a_finished_project_does_not_hear_its_own_work_finished(monkeypatch):
    """"Execution finished" answers a signal about work just done; said to one entering the project it is about a
    goal that is not theirs, and reads as a done no verdict of theirs stands behind (critic, 2026-10-09)."""
    reg = ProjectRegistry(default_storage="memory", default_llm="stub", seed=False)
    e = reg.engine("old")
    monkeypatch.setattr(e, "next_steps", lambda *a, **k: {"complete": True,
                                                         "directive": "COMPLETE — root 'r' is DONE/PASS. Execution finished."})
    entered = T.next_for(e, "user", entering=True)["next"]
    assert entered.startswith("this project's graph is finished") and "A new goal is a fresh project" in entered
    assert T.next_for(e, "user", about="r")["next"].startswith("COMPLETE"), "a signal's reply is unchanged"
    e.stop()


def test_the_project_list_can_be_asked_a_question_instead_of_downloaded(monkeypatch, tmp_path):
    """"Does my project exist" cost ~350 names and a full `last_active` map — several thousand tokens
    for a yes/no. The list is the picker's data AND an agent's lookup, and only the picker wants all
    of it: nothing here deleted a name (those files are the provenance of past measurements), the
    door just learned to answer the narrow question narrowly. `active` survives every filter — a
    caller must always be able to see where it is standing, including when the filter excludes it."""
    reg = _reg(monkeypatch, tmp_path)
    for n in ("alpha_one", "alpha_two", "beta_one"):
        reg.engine(n)
    app = create_app(reg.engine(), registry=reg)
    with TestClient(app) as c:
        d = c.get("/api/projects?prefix=alpha").json()
        assert set(d["projects"]) == {"alpha_one", "alpha_two"}
        assert set(d["last_active"]) == set(d["projects"])       # the map follows the page, not the disk
        assert d["active"] == "default"                          # present though `default` was filtered out
        assert d["total"] == 2                                   # what MATCHED, before any cap
        capped = c.get("/api/projects?limit=2").json()
        assert len(capped["projects"]) == 2 and capped["total"] == 4   # …so "2 of 4" is sayable
        assert len(c.get("/api/projects?limit=0").json()["projects"]) == 4   # the cap is liftable
    for e in list(reg._engines.values()):
        e.stop()


def test_a_scoped_act_names_the_scope_it_was_given(monkeypatch, tmp_path):
    """The `?project=` a caller passes is echoed back by the act, so a typo is visible in the answer
    rather than in somebody else's graph a day later (see `test_every_act_names_the_project_it_acted_on`
    for the ambient-fallback half of the same defect)."""
    reg = _reg(monkeypatch, tmp_path)
    app = create_app(reg.engine(), registry=reg)
    with TestClient(app) as c:
        out = c.post("/api/run/create_task?project=tab_a",
                     json={"task_id": "n", "spec": {"description": "x"}, "assignee": "dev"}).json()
        assert out["project"] == "tab_a"
        # the body spelling of the same parameter answers the same way
        out = c.post("/api/run/create_task",
                     json={"project": "tab_b", "task_id": "n", "spec": {"description": "x"},
                           "assignee": "dev"}).json()
        assert out["project"] == "tab_b"
    for e in list(reg._engines.values()):
        e.stop()


def test_the_mode_is_set_before_the_plan_on_every_door(monkeypatch, tmp_path):
    """The mode is the user's choice made BEFORE the plan (ORCHESTRATOR: `set_mode`, then `plan`), and once a
    project has work in it a change needs the user's own words. The MCP door creates a project on
    `use_project`; the HTTP and CLI doors answered `set_mode` on a new name with "no such project", so a
    caller there could set a mode only AFTER authoring — measured 2026-09-27: the E3 harness's solo arm
    never started (`use_project` is not on the HTTP door, `set_mode` 404)."""
    reg = _reg(monkeypatch, tmp_path)
    app = create_app(reg.engine(), registry=reg)
    a_repository(tmp_path)                # …a repository, as every directory a role is named in
    with TestClient(app) as c:
        refused = c.post("/api/run/set_mode?project=fresh_one", json={"mode": "solo"}).json()
        assert refused.get("refused") and "validator" in refused["error"], refused   # observed in every mode
        c.post("/api/run/register_agent?project=fresh_one",
               json={"agent_id": "fresh-val", "kind": "llm-validator", "workdir": str(tmp_path)})
        # …and solo DISPATCHES by default: the holder's nodes run in a session of this project's executor
        refused = c.post("/api/run/set_mode?project=fresh_one", json={"mode": "solo"}).json()
        assert refused.get("refused") and "dispatch" in refused["error"], refused
        c.post("/api/run/register_agent?project=fresh_one",
               json={"agent_id": "fresh-exec", "kind": "llm-executor", "workdir": str(tmp_path)})
        out = c.post("/api/run/set_mode?project=fresh_one", json={"mode": "solo"}).json()
        assert (out.get("mode"), out.get("perform"), out.get("hands")) == ("solo", "dispatch", "fresh-exec"), out
        assert "fresh_one" in c.get("/api/projects").json()["projects"]
    for e in list(reg._engines.values()):
        e.stop()


def test_a_session_that_names_no_project_is_told_the_projects_where_none_was_ever_chosen(monkeypatch, tmp_path):
    """An AUTO customer told its project by name called `get_graph` and `auto_decompose` without it; the server
    answered "No mode set" from the empty default and built the plan where nothing executes
    (GB_sql_database_tmwpw7028, 2026-10-15). Where nobody ever chose a project and others exist, the
    unnamed session is refused with their names, `default` among the ways out; a project switched to stands, and
    switching to `default` does not latch the question shut for every later session."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    monkeypatch.delenv("GFSO_STORAGE", raising=False)
    reg = ProjectRegistry()
    reg.engine("gb-row").stop()
    res = S._resolver(reg)
    with pytest.raises(ValueError, match="gb-row"):
        res()
    assert res("gb-row") is reg.engine("gb-row"), "a named project resolves as before"
    reg.use("default")
    with pytest.raises(ValueError, match="`default` included"):
        res()
    reg.use("gb-row")
    assert res() is reg.engine("gb-row"), "a project switched to is where an unnamed session lands"


def test_a_project_opened_by_many_reads_at_once_gets_one_engine(monkeypatch, tmp_path):
    """A page opening a project fires its first reads at once. Each built its own engine — its own dispatcher — over
    the same file and ran the store's migrations twice: all but one answered 500 "duplicate column name", and the page
    drew no graph until reloaded (2026-10-25)."""
    reg = _reg(monkeypatch, tmp_path)
    monkeypatch.delenv("GFSO_STORAGE")
    _mk(reg.engine("old"), "root")
    _closed(reg, "old")
    with sqlite3.connect(str(tmp_path / "old.db")) as c:      # a file from before the newest columns
        c.execute("ALTER TABLE llm_usage DROP COLUMN peak_context")
    go, got, errs = th.Barrier(8), [], []

    def open_it():
        go.wait()
        try:
            got.append(reg.engine("old"))
        except Exception as e:
            errs.append(e)
    ts = [th.Thread(target=open_it) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errs, errs[:1]
    assert len({id(e) for e in got}) == 1, "one engine per project"
    for e in list(reg._engines.values()):
        e.stop()
