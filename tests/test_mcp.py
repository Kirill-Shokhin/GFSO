"""MCP tool layer — logic tested directly (no MCP transport needed)."""
import asyncio
import inspect
import pytest
from gfso.adapters.llm.stub import StubLLM
from gfso import tools as T
from gfso import config, signin, tools_llm as TL, serverctl
from gfso.mcp.server import _bind, _with_ui_link
from gfso.runtime import ProjectRegistry
from tests.support import REGISTER, criterion, make_engine, declare, dep_edges
from fastapi.testclient import TestClient
from gfso.api.server import create_app


class _Checker(StubLLM):
    """A silent L2 checker: a split admitted whole reaches it, and the verb reads its run stats."""
    calls = ()


def _eng():
    e = make_engine(llm=StubLLM(), validate_signals=True)
    e.start()
    return e


def test_agent_loop_through_tools(monkeypatch):
    """The agent's authoring loop driven entirely through the MCP tool functions → JSON-able dicts."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: _Checker())
    e = _eng()
    root = T.create_task(e, "r", {"description": "root", "criteria": [criterion("a", "A")]}, "alice")
    assert root["state"] == "OFFERED" and root["id"] == "r"

    proj = T.project(e, "r")
    # An OBJECT like every other verb — the text under `markdown`. It answered a bare string, the
    # only verb in the registry that did, and a client written against any other one crashed on it
    # (HTTP door, wave 27, 2026-09-06).
    assert isinstance(proj, dict) and "root" in proj["markdown"] and proj["task_id"] == "r"

    kids = T.decompose(e, "r",
                       [{"task_id": "c1", "spec": {"description": "c1", "criteria": [criterion("x", "X")]}, "assignee": "alice"},
                        {"task_id": "c2", "spec": {"description": "c2", "criteria": [criterion("y", "Y")]}, "assignee": "alice"}],
                       [{"criterion_name": "a", "child_id": "c1"}, {"criterion_name": "a", "child_id": "c2"}],
                       accepted_risks=REGISTER)
    assert {k["id"] for k in kids} == {"c1", "c2"}

    # declared dep (criteria-content) + read back derived
    declare(e, "c1", "c2", glue="c2 uses c1 output")
    deps = dep_edges(e)
    assert any(d["source"] == "c1" and d["target"] == "c2" and d["glue"] == "c2 uses c1 output" for d in deps)

    # RMW edits via tools
    T.edit_criteria(e, "c1", [criterion("x2", "tighter")], "alice")
    assert [c["name"] for c in T.get_task(e, "c1")["criteria"]] == ["x2"]
    T.reassign(e, "c2", "bob")
    assert T.get_task(e, "c2")["assignee"] == "bob"

    # lifecycle signal + L2 validate both return JSON-able dicts
    assert T.signal(e, "r", "ACCEPT", "alice")["state"] == "EXECUTING"
    assert isinstance(TL.review_decomposition(e, "r"), dict)
    e.stop()


def test_get_task_exposes_name():
    """get_task returns the short `name` (BUG-4: it was omitted, so the label looked lost across readers)."""
    e = _eng()
    T.create_task(e, "r", {"name": "Root Label", "description": "root", "criteria": [criterion("a", "A")]}, "alice")
    assert T.get_task(e, "r")["name"] == "Root Label"
    e.stop()


def test_signal_rejection_reports_reason():
    """A rejected signal returns WHY + the structural gate, not a silent accepted:false (BUG-3).
    Canon v4.1: a split is admitted whole (§11.5), so the hole is one a revision opens after it — the register cleared.
    Since §11.5 refuses that clearing ("its register — changes only by a re-admission"), the revision is the ISSUER's:
    a criterion added to the admitted root that no child carries, a flagged CHECK-1 hole (§12.10)."""
    e = _eng()
    T.create_task(e, "r", {"description": "root", "criteria": [criterion("a", "A")]}, "alice")
    T.decompose(e, "r", [{"task_id": "k", "spec": {"description": "k", "criteria": [criterion("x", "X")]},
                          "assignee": "alice"}],
                [{"criterion_name": "a", "child_id": "k"}], accepted_risks=REGISTER)
    T.edit_criteria(e, "r", [criterion("a", "A"), criterion("b", "B")], "user")   # its issuer: the person, who set it
    res = T.signal(e, "r", "PASS", "user")             # PASS is invalid in OFFERED
    assert res["accepted"] is False
    assert "error" in res and "PASS" in res["error"]   # names the offending signal / valid set
    assert res.get("failing_checks")                   # surfaces CHECK-1 (`b`, which no child of the split carries)
    e.stop()


def test_list_holes_surfaces_graph_gaps():
    """list_holes aggregates every unmet structural check across the graph — check the decomposer's output
    BEFORE driving signals (a decomposed graph can come back with holes).
    Canon v4.1: the split is admitted whole (§11.5); the hole listed is one its revision opens after admission (§12.10).
    The register cannot be emptied after admission (§11.5: it "changes only by a re-admission"), so the revision is
    the issuer's — a criterion no child carries, CHECK-1, listed beside the register CHECK-4 still does not flag."""
    e = _eng()
    T.create_task(e, "r", {"description": "root", "criteria": [criterion("a", "A")]}, "alice")
    holes = T.list_holes(e)["holes"]
    # A leaf is not gated on the register (§9.2) — and with no holes at all the verb SAYS so rather
    # than returning an empty list a reader cannot tell from a broken call.
    assert not any(h.get("task_id") == "r" and h.get("check", "").startswith("CHECK-4") for h in holes)
    T.decompose(e, "r", [{"task_id": "k", "spec": {"description": "k", "criteria": [criterion("x", "X")]},
                          "assignee": "alice"}],
                [{"criterion_name": "a", "child_id": "k"}], accepted_risks=REGISTER)
    assert not any(h["task_id"] == "r" and h["check"].startswith("CHECK-4") for h in T.list_holes(e)["holes"])
    T.edit_criteria(e, "r", [criterion("a", "A"), criterion("b", "B")], "user")   # its issuer, the person, adds `b`
    holes = T.list_holes(e)["holes"]                 # the admitted root's uncovered criterion → an open hole
    assert any(h["task_id"] == "r" and h["check"].startswith("CHECK-1") and "b" in h["details"] for h in holes)
    assert not any(h["task_id"] == "r" and h["check"].startswith("CHECK-4") for h in holes)
    e.stop()


def test_bind_drops_engine_from_signature():
    """The MCP shell exposes each tool WITHOUT the leading `engine` param (so the SDK infers a clean schema)."""
    e = _eng()
    w = _bind(e, T.create_task)
    params = list(inspect.signature(w).parameters)
    assert "engine" not in params and params[0] == "task_id"
    assert w.__doc__ == T.create_task.__doc__  # description preserved
    e.stop()


def test_tools_registry_complete():
    """Every authoring + read verb is registered for the agent surface — the COMPLETE registry
    is tools_llm.TOOLS (structural ∪ LLM); tools.TOOLS stays the structural subset (layer gate)."""
    for name in ("create_task", "decompose", "auto_decompose", "revise", "edit_accepted_risks", "edit_criteria",
                 "reassign", "add_dependency", "remove_dependency", "map_criterion", "signal",
                 "review_decomposition", "project", "get_task", "next_steps", "get_graph", "list_holes"):
        assert name in TL.TOOLS
    for name in ("auto_decompose", "review_decomposition", "validate_result"):
        assert name not in T.TOOLS                      # the LLM verbs live OFF the structural half


def test_agent_mutation_fires_the_ui_live_event():
    """The 'human watches live' path: a mutation through the MCP tool layer fires the engine's transition
    callback — the same one the UI's /ws/events WebSocket subscribes to — so the agent's actions show in the
    UI as they happen (one shared Engine; unified process)."""
    e = _eng()
    events = []
    e.on_transition(lambda tid, old, new, sig: events.append((str(tid), new.name, sig.name)))
    T.create_task(e, "live", {"description": "x", "criteria": [criterion("a", "A")]}, "alice")
    e.wait_idle()
    assert any(t == "live" and new == "OFFERED" and sig == "ASSIGN" for t, new, sig in events)


def test_unified_mcp_transport_mounts_and_handshakes():
    """With the SDK present: the MCP streamable transport is routed at /mcp over the SAME Engine the UI uses,
    and an `initialize` handshake succeeds. Locks the two integration bugs: `_bind` must resolve string
    annotations (tools.py uses `from __future__ import annotations`) so the SDK can build tool schemas, and
    the handler answers at /mcp itself (not /mcp/mcp, and no redirect: `test_the_mcp_door_answers_a_message_at_once`)."""
    pytest.importorskip("mcp")

    e = _eng()
    T.create_task(e, "shared", {"description": "s", "criteria": [criterion("a", "A")]}, "alice")
    app = create_app(e, with_mcp=True)
    assert any(str(getattr(r, "path", "")) == "/mcp" for r in app.routes)  # routed, not /mcp/mcp
    with TestClient(app) as c:  # 'with' runs the lifespan → session manager
        r = c.post("/mcp",
                   json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "t", "version": "1"}}},
                   headers={"Accept": "application/json, text/event-stream",
                            "Content-Type": "application/json", "Host": "127.0.0.1:8000"})
        assert r.status_code == 200
        assert any(k.lower() == "mcp-session-id" for k in r.headers)
        assert c.get("/api/tasks/shared").json()["id"] == "shared"  # one CORE: UI sees the agent's write


def test_default_assignee_is_the_calling_agent(monkeypatch):
    """Identity is TRANSPORT-derived, zero config: a call signed by a token is its name's — the goal it starts is no
    go of the person's. An omitted assignee of a part is its parent's holder's, whoever calls (his split is his,
    §10.1); an explicit assignee = a real delegation and always wins."""
    e = _eng()
    t = T.create_task(e, "self1", {"description": "x", "criteria": [criterion("a", "A")]})
    assert t["assignee"] == "user"                      # works with NO env at all
    kids = T.decompose(e, "self1", [{"task_id": "k1", "spec": {"description": "k", "criteria": [criterion("x", "X")]}}],
                       [{"criterion_name": "a", "child_id": "k1"}], accepted_risks=REGISTER)
    assert kids[0]["assignee"] == "user"
    # the delegated and the renamed node hang under `self1` — the project's one root
    t2 = T.create_task(e, "other", {"description": "y", "criteria": [criterion("b", "B")]},
                       assignee="bob", parent_id="self1", covers=["a"])
    assert t2["assignee"] == "bob"                       # explicit = real delegation, wins
    token = config.CALLER.set(signin.by_token(signin.issue("claude-main")[1]))   # a console of its own name
    fresh = _eng()
    try:
        t3 = T.create_task(e, "named", {"description": "z", "criteria": [criterion("c", "C")]},
                           parent_id="self1", covers=["a"])
        own = T.create_task(fresh, "own", {"description": "z", "criteria": [criterion("c", "C")]})
    finally:
        config.CALLER.reset(token)
    assert t3["assignee"] == "user", "a part of the person's node is his split, whoever calls (§10.1)"
    assert "signs as 'claude-main'" in own.get("error", ""), "a call signed by a token signs as its name"
    e.stop(), fresh.stop()


def test_entry_verbs_carry_the_local_ui_link():
    """The address of the UI lived only in the agent's INSTRUCTIONS: no tool result carried it, so
    whether the human ever got a link depended on the model remembering one. The verbs that mean
    "I am entering this graph" now answer with it, pointed at the project just acted on (the UI is
    tab-per-project, `?project=`). A link is a convenience, so it never fails a call and never
    reshapes a non-dict result."""
    out = _with_ui_link("use_project", {"active": "e3"})
    assert out["ui"] == f"{serverctl.BASE}/?project=e3"
    assert _with_ui_link("create_task", {"id": "root"}, project="demo")["ui"].endswith("?project=demo")
    assert "ui" in _with_ui_link("create_task", {"id": "root"})          # no project → bare address
    assert _with_ui_link("get_checks", {"x": 1}) == {"x": 1}             # not an entry verb
    assert _with_ui_link("project", "# markdown") == "# markdown"        # non-dict result untouched


def test_a_verb_that_starts_the_work_answers_with_its_projects_link(monkeypatch, tmp_path):
    """The user's agent writes this link in the chat right after the start, so the person only clicks. The verbs that
    start a project's work name its page whichever way the session came to the project: a project it stands in as the
    server's active one, named by no call of its own, got the bare address."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    monkeypatch.setenv("GFSO_STORAGE", "memory")
    reg = ProjectRegistry()
    reg.use("demo")

    def auto_decompose(engine, author=None, plan=None) -> dict:
        return {"root_id": "root"}

    try:
        for fn, kw in ((auto_decompose, {"plan": "p.gfso"}), (TL.TOOLS["start_project"], {})):   # …the go on a plan read
            assert asyncio.run(_bind(reg, fn)(**kw))["ui"] == f"{serverctl.BASE}/?project=demo", fn.__name__
        assert asyncio.run(_bind(reg, auto_decompose)(plan="p.gfso", project="other"))["ui"].endswith("?project=other")
        assert serverctl.BASE.startswith("http")
    finally:
        for e in list(reg._engines.values()):
            e.stop()
