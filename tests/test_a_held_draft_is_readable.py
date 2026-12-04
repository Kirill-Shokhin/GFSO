"""An act held for its draft's Level-2 review (`Engine._over_its_review`) is readable where its decomposer reads a review:
`get_review` at the MCP door and the critique route the page reads both carry the draft's own record — its verdicts with
their reasons — beside the live one; and every lift its refusal names exists on the surface that takes it (§12.16 (ii)),
re-sending the same call among them.

RED before: `get_review` answered only the live review; the refusal named the re-send last, as an afterthought."""
import anyio
import pytest
from fastapi.testclient import TestClient
from mcp.shared.memory import create_connected_server_and_client_session

import gfso.tools as T
from gfso.api.server import create_app
from gfso.engine.validation import DraftUnreviewed
from gfso.mcp.server import create_server
from tests.test_a_split_is_admitted_over_its_answered_review import Checker, _decompose, _gate_on, _kid, _review, engine  # noqa: F401

WHY = "read"                 # …the reason `Checker` gives each verdict


@pytest.fixture
def held(engine, monkeypatch):
    """A split held on the root, its draft reviewed `insufficient` on both goal criteria; the refusal of it sent again."""
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1"))
    _review(engine, monkeypatch, Checker("insufficient"))
    with pytest.raises(DraftUnreviewed) as no:
        _decompose(engine, _kid("1"))
    return engine, no.value


def _readable(d: dict) -> None:
    assert d["draft"] and d["draft_key"] and d["current"]
    verdicts = {c["criterion"]: c for c in d["review"]["criteria_verdicts"]}
    assert {k: (c["verdict"], c["why"] == WHY) for k, c in verdicts.items()} == {
        "g1": ("insufficient", True), "g2": ("insufficient", True)}
    assert set(d["open_findings"]) == {"g1", "g2"}


def test_get_review_at_the_mcp_door_reads_the_held_draft(held):
    e, _ = held
    out = T.TOOLS["get_review"](e, "root")
    _readable(out["draft_review"])
    assert out["review"] != out["draft_review"]["review"], "the live review and the draft's, each named"


def test_the_page_route_reads_the_held_draft(held):
    e, _ = held
    r = TestClient(create_app(e)).get("/api/tasks/root/critique")
    assert r.status_code == 200
    _readable(r.json()["draft_review"])


def _schema(e) -> dict:
    async def main():
        async with create_connected_server_and_client_session(create_server(e)._mcp_server) as c:
            return {t.name: set(t.inputSchema["properties"]) for t in (await c.list_tools()).tools}
    return anyio.run(main)


def test_every_lift_a_refusal_names_is_on_the_surface(held):
    e, no = held
    lifts = T.held_for_its_review(e, no)["lifts"]
    schema, index = _schema(e), {t["tool"]: {*t["required"], *t["optional"]}
                                 for t in TestClient(create_app(e)).get("/api/tools").json()["tools"]}
    for lift in lifts.values():
        args = set(lift) - {"verb"}
        assert args <= schema[lift["verb"]], f"MCP: {lift['verb']} lacks {args - schema[lift['verb']]}"
        assert args <= index[lift["verb"]], f"HTTP: {lift['verb']} lacks {args - index[lift['verb']]}"
    assert "land=true" in str(no) and "send this same call again" in str(no), str(no)
