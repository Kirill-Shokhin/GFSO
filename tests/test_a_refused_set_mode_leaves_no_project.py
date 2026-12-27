"""A refused `set_mode` on a name nobody made leaves no project behind, on every door: the mode is chosen before the
plan, so `set_mode` may bring a project into existence (`PROJECT_CREATING_VERBS`) — but a refusal (no validator, no
executor yet) made one anyway, an empty graph listed among the person's projects, one per name tried."""
import asyncio

from fastapi.testclient import TestClient

from gfso.api.server import create_app
from gfso.mcp.server import _bind
from gfso.runtime import ProjectRegistry
from gfso import config, signin, tools_llm as TL
from tests.support import a_repository


def _reg(monkeypatch, tmp_path):
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    monkeypatch.setenv("GFSO_STORAGE", "memory")
    return ProjectRegistry()


def _stop(reg):
    for e in list(reg._engines.values()):
        e.stop()


def test_a_refused_set_mode_leaves_no_project_on_the_http_door(monkeypatch, tmp_path):
    reg = _reg(monkeypatch, tmp_path)
    try:
        with TestClient(create_app(reg.engine(), registry=reg)) as c:
            out = c.post("/api/run/set_mode?project=never_made", json={"mode": "auto"}).json()
            assert out.get("refused"), out
            assert "never_made" not in c.get("/api/projects").json()["projects"]
        assert not (tmp_path / "never_made.db").exists()
    finally:
        _stop(reg)


def test_a_refused_set_mode_leaves_no_project_on_the_mcp_door(monkeypatch, tmp_path):
    reg = _reg(monkeypatch, tmp_path)
    try:
        out = asyncio.run(_bind(reg, TL.TOOLS["set_mode"])(mode="auto", project="never_made"))
        assert out.get("refused"), out
        assert "never_made" not in reg.list()["projects"]
        assert not (tmp_path / "never_made.db").exists()
    finally:
        _stop(reg)


def test_a_read_on_the_mcp_door_makes_no_project(monkeypatch, tmp_path):
    """The same door made the project any verb named — a read included, one project per typo — where the HTTP door
    refuses an unknown name to every verb that does not author."""
    reg = _reg(monkeypatch, tmp_path)
    try:
        out = asyncio.run(_bind(reg, TL.TOOLS["get_graph"])(project="typo_read"))
        assert out.get("refused") and "no such project" in out["error"], out
        assert "typo_read" not in reg.list()["projects"]
    finally:
        _stop(reg)


def test_an_accepted_set_mode_still_makes_the_project(monkeypatch, tmp_path):
    """The pair: the same door, staffed, makes the project — the refusal is what leaves none."""
    reg = _reg(monkeypatch, tmp_path)
    try:
        a_repository(tmp_path)            # …a repository, as every directory a role is named in
        with TestClient(create_app(reg.engine(), registry=reg)) as c:
            for a, k in (("p-val", "llm-validator"), ("p-exec-1", "llm-executor"), ("p-exec-2", "llm-executor")):
                c.post("/api/run/register_agent?project=made", json={"agent_id": a, "kind": k, "workdir": str(tmp_path)})
            out = c.post("/api/run/set_mode?project=made", json={"system_model": "claude-haiku-5-5"}).json()
            assert out["settings"]["system_model"] == "claude-haiku-5-5", out
            assert "made" in c.get("/api/projects").json()["projects"]
    finally:
        _stop(reg)


def test_an_unsigned_call_that_would_make_a_project_is_refused_for_its_signature(monkeypatch, tmp_path):
    """Signed by no one, a call naming a project nobody made is refused for what it lacks, with the ways to sign, on
    both doors, and makes none, not for the length of the call; a read of such a name still says there is no such project. CONTROL: the missing project
    answered to every unsigned call — «A read does not create one», said of a `register_agent` (live, 2026-12-27); the
    project made and unmade behind the refusal."""
    reg = _reg(monkeypatch, tmp_path)
    opened, real = [], reg._opened
    monkeypatch.setattr(reg, "_opened", lambda name: opened.append(name) or real(name))
    try:
        with TestClient(create_app(reg.engine(), registry=reg), base_url="http://127.0.0.1:8000") as c:
            c.headers.clear()
            monkeypatch.setattr("gfso.signin._resolved", lambda *_: signin.BARE)
            r = c.post("/api/run/register_agent?project=unmade", json={"agent_id": "p-val", "kind": "llm-validator"})
            read = c.post("/api/run/get_graph?project=unmade", json={})
        assert read.status_code == 404 and "no project named 'unmade'" in read.json()["detail"], read.text
        token = config.CALLER.set(signin.UNTAKEN)
        try:
            mcp = asyncio.run(_bind(reg, TL.TOOLS["register_agent"])(agent_id="p-val", kind="llm-validator",
                                                                     project="unmade"))
        finally:
            config.CALLER.reset(token)
        assert r.status_code == 422, r.text
        for out in (r.json(), mcp):
            assert out.get("refused") and "`register_agent` is a move" in out["error"], out
            assert "signed by no one" in out["error"] and "act_as(name=<name>)" in out["error"], out
            assert "no project" not in out["error"] and "no such project" not in out["error"], out
        assert "GFSO_TOKEN" in r.json()["error"], r.text
        assert "unmade" not in reg.list()["projects"] and "unmade" not in opened, opened
    finally:
        _stop(reg)
