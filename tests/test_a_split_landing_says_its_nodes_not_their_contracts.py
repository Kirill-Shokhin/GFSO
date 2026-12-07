"""A split landing at the agents' door says each node it made by its id, name, state and assignee — and what the move
says of it besides —; the rest of each node, the contract its caller sent and its stamps, is named by its size and
`get_task`, which answers it whole. A held act's refusal says its directive once.

The person (12-07): «это одна срочная которая мешает работать тебе … ты за два шага слил весь контекст». Measured
2026-12-09 on a split of 90 children, each described at a planner's length: its landing answered 120 KB by `decompose`
(every child's whole record said back) and 58 KB by `auto_decompose(land=true)` (every description); a held
`create_task` said its 1 KB directive twice, as `error` and `reason` (2 KB). Red on 974850da.

Mutation controls: `decompose`/`auto_decompose` dropped from `text.DIGESTS` (the bounds red); `description` kept among
`text.NAMES` (the bound reds); a held act's `reason` said again (the once-check reds);
`replaces`/`readers_of_dropped` put into `text.NODE` (the drop+replace check reds)."""
from __future__ import annotations

import inspect
import json

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

import gfso.mcp.server as S
from gfso import tools as T, tools_llm as TL
from gfso.config import Principal
from gfso.engine.validation import DraftUnreviewed
from gfso.mcp import text as X
from gfso.mcp.server import create_server
from tests.support import DENIAL_ENTRY, criterion, make_engine
from tests.test_a_live_child_moves_under_a_new_level_by_replacement import _copy, _level, tree  # noqa: F401

ME = "user"
N = 40
G = [f"g{i}_holds_over_the_whole_output" for i in range(4)]
RISKS = [{"item": "fixture", "predictability": "extraordinary", "justification": "a", "invalidation_condition": "n",
          "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY]
ON_DRAFT = {"draft": True} if "draft" in inspect.signature(T.dispute_finding).parameters else {}
#: a child described at the length a planner writes one
DESC = "a part of the work, described at a planner's length: " + "the step reads its input and writes its output. " * 10


class Checker:
    """A Level-2 reader answering `verdict` on every criterion of the root's."""
    _model, stage_hint, on_tick = "fake", "", None

    def __init__(self, verdict):
        self.verdict, self.calls = verdict, []

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        return json.dumps({"criteria": [{"criterion": g, "verdict": self.verdict, "why": "read"} for g in G if g in prompt],
                           "conflicts": [], "gaps": [], "obligations": [], "decided": []})

    def __getattr__(self, name):
        return lambda *a, **k: None


def _kids(n):
    return [{"task_id": f"k{i}", "assignee": ME, "covers": [G[i % len(G)]],
             "spec": {"name": f"part {i}", "description": DESC, "accepted_risks": RISKS,
                      "criteria": [criterion(f"c{i}")]}} for i in range(n)]


def _call(e, verb, args) -> str:
    async def go():
        async with create_connected_server_and_client_session(create_server(e)._mcp_server) as c:
            return "".join(x.text for x in (await c.call_tool(verb, args)).content)
    return anyio.run(go)


@pytest.fixture
def held(monkeypatch):
    """A root of four criteria, accepted; a split of N held for its review, the review sufficient."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    monkeypatch.setattr(S, "_principal_of", lambda ctx: Principal(ME, (ME,), "test", "test"))
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("sufficient"))
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    root = lambda: (T.create_task(e, "root", {"description": "the goal", "accepted_risks": RISKS,
                                              "criteria": [criterion(g) for g in G]}, ME), e.wait_idle())
    root()
    TL.review_decomposition(e, "root", **ON_DRAFT)
    root()
    T.signal(e, "root", "ACCEPT", ME)
    e.wait_idle()
    with pytest.raises(DraftUnreviewed):
        T.decompose(e, "root", _kids(N), accepted_risks=RISKS)
    TL.review_decomposition(e, "root", **ON_DRAFT)
    yield e
    e.stop()


@pytest.mark.parametrize("verb, args, bound", [
    ("auto_decompose", {"root_id": "root", "land": True}, 1_000),
    ("decompose", {"parent_id": "root", "children": _kids(N), "accepted_risks": RISKS}, 2_000)])
def test_a_split_landing_names_each_node_and_reads_its_contract_by_get_task(held, verb, args, bound):
    said = _call(held, verb, args)
    held.wait_idle()
    assert len([t for t in held.all_tasks() if str(t.id).startswith("k")]) == N, said[:500]
    assert DESC[:40] not in said, "a child's contract was said back"
    assert len(said) <= bound, len(said)
    assert all(f"k{i}" in said for i in range(N)) and "get_task(task_id=<id>)" in said, said
    if verb == "decompose":
        assert "k7|part 7|OFFERED|user" in said, said
    assert DESC in _call(held, "get_task", {"task_id": "k7"}), "the read named does not answer the contract"


def test_every_field_of_a_nodes_record_is_named_or_said(held):
    """A field `task_out` gains is placed: said as what names the node, or read by `get_task` — never unplaced."""
    _call(held, "auto_decompose", {"root_id": "root", "land": True})
    held.wait_idle()
    for t in (held.graph.get_task("root"), held.graph.get_task("k0")):
        assert set(T.task_out(t, held, plan=True)) <= set(X.NAMES) | X.NODE, t.id


def test_what_a_landing_says_of_a_node_besides_its_record_reaches_the_agent(tree):
    """What a move says of a node that is no field of its record — the node it replaces, the readers a drop left
    waiting, a consumer elsewhere named to its issuer — exists in this answer alone: said, never named away (critic over
    b337fc41: a field put into `NODE` would vanish unread)."""
    dropped = X.answer_text("decompose", _level(tree), {"parent_id": "root"})
    assert "dropped|reads|task_id" in dropped and "root.k2|root.k2|root.k3" in dropped, dropped
    copied = X.answer_text("decompose", _copy(tree), {"parent_id": "root.grp"})
    assert "replaces" in copied and "root.k2" in copied, copied
    assert "task_id|reads|issuer" in copied and "root.b.x|root.k2" in copied, copied


def test_a_held_refusal_says_its_directive_once(held, monkeypatch):
    _call(held, "auto_decompose", {"root_id": "root", "land": True})
    held.wait_idle()
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient"))
    said = _call(held, "create_task", {"task_id": f"k{N}", "parent_id": "root", "covers": [G[0]],
                                       "spec": {"name": "one more", "description": DESC, "accepted_risks": RISKS,
                                                "criteria": [criterion(f"c{N}")]}})
    assert "held: true" in said, said
    assert said.count("a split's admission on root waits") == 1, said
    assert len(said) <= 1_500, len(said)
