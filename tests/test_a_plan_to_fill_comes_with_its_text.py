"""Where the agent holds the work in its own chat, `auto_decompose` of a request leaves the plan to it
(`tools_llm.yours_to_write`): its `say` tells it to fill `text`. The agents' door read that answer as a work's and
printed «accepted» and no text — the agent told to fill a file it was never shown, and told its plan was accepted. The
door's answer holds the text whole, and no outcome «accepted». The verbs run for real through the MCP door; no model."""
from __future__ import annotations

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

import gfso.tools_llm as TL
from gfso import signin
from gfso.mcp.server import create_server
from tests.engines import CHAT, _chat, its_plan

ASKED = "Build ./wc2: it prints the number of lines it reads."


@pytest.fixture
def no_model(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the system's planner was asked")
    monkeypatch.setattr(TL._planning, "author", refuse)
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: type("NoModel", (), {"calls": []})())
    # …the door's connection is the agent's own, the one that works in its chat
    monkeypatch.setattr(signin, "local_principal", lambda **k: CHAT)


def _at_the_door(e, verb: str, args: dict) -> str:
    async def call():
        async with create_connected_server_and_client_session(create_server(e)._mcp_server) as c:
            return "".join(x.text for x in (await c.call_tool(verb, args)).content)
    return anyio.run(call)


def test_the_plan_to_fill_is_in_the_doors_answer_and_nothing_is_accepted(no_model):
    e = _chat()
    said = _at_the_door(e, "auto_decompose", {"request": ASKED})
    assert "Fill `text`" in said, said                      # …its `say` tells the agent to fill the text
    text = its_plan(_chat(), ASKED)["text"]                 # …the very file the verb hands over
    assert text.strip() and text.strip() in said, said
    assert "accepted" not in said.replace("accepted_risks", ""), said
    assert not e.all_tasks(), "nothing was built of a plan left to fill"


def test_the_answer_of_plan_at_the_door_holds_the_same_text(no_model):
    """The `plan` verb's own answer, at the same door, holds the same file: either route shows what is to be filled."""
    said = _at_the_door(_chat(), "plan", {"request": ASKED})
    assert its_plan(_chat(), ASKED)["text"].strip() in said and "accepted" not in said.replace("accepted_risks", ""), said
