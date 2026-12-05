"""Every answer the agents' door gives is text: what the caller's move reads, each field named once, nothing that
carries no content — no braces, brackets or quotes of a structure, no key said per item, no field without a value. A part
no move reads (the record a check keeps of what it read) is named by its size and the call that answers it whole. The
HTTP door the page reads keeps its JSON.

The author (12-05): «чтобы оптимизация прошла не только по логическому разделению но и по конечному набору символов
уходящему в каждый запрос … каждый запрос в систему отдает результат без мусора и только о том, о чем спросили …
{} - на мой взгляд мусор в ответе». Measured on the development graph's copy (scratchpad/devgraph/www_1205): the JSON the
door sent carried 17-60 % of characters that are no value and no first naming of a field (get_checks 60 %, get_task
37-42 %, usage 56 %); said as text, on the dev graph every verb measured is at or under 10 % but `usage` (20 %: a dozen short
numbers, each under its name); on the fixture below 0.3-21 % against the JSON's 27-62 % (10-13 % where one prose value is
most of it). The bound, on that fixture, is `NOISE`.

Mutation controls: the SDK's JSON in place of the text (the structure and the bound checks red), an empty field kept
(the empty check red), the asked part said whole (the naming check red)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import anyio
import pytest
from fastapi.testclient import TestClient
from mcp.server.fastmcp.utilities.func_metadata import _convert_to_content
from mcp.shared.memory import create_connected_server_and_client_session

from gfso import tools as T, tools_llm as TL
from gfso.api.server import create_app
from gfso.config import Principal, caller_id
from gfso.engine import frontier as F
from gfso.mcp import text as X
from gfso.mcp.digest import frontier_digest
import gfso.mcp.server as S
from gfso.mcp.server import _an_opening, create_server
from gfso.runtime import ProjectRegistry
from tests.support import REGISTER, criterion, declare, make_engine, reviewer_passes

ME = caller_id()
#: the share of an answer's characters that carry no value and name no field for the first time — at most
NOISE = 0.25
#: what a structure says with that is no value
PUNCT = '{}[]"'


@pytest.fixture(scope="module")
def graph():
    """A root split into two parts, the second reading the first's result; the first delivered and passed."""
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"name": "the goal", "description": "the goal, as the person put it",
                              "criteria": [criterion("g", "the goal holds"), criterion("h", "it stays held")]},
                  assignee=ME)
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", ME)
    T.decompose(e, "root", [{"task_id": f"root.{k}", "covers": [c], "assignee": ME,
                             "spec": {"name": f"part {k}", "description": f"the part {k}",
                                      "criteria": [criterion(k, f"{k} holds")]}} for k, c in (("a", "g"), ("b", "h"))],
                accepted_risks=REGISTER)
    e.wait_idle()
    declare(e, "root.a", "root.b")
    for sig, kw in (("ACCEPT", {}), ("DELIVER", {"result": "a.txt", "self_validation": "PASS"})):
        T.signal(e, "root.a", sig, ME, **kw)
        e.wait_idle()
    reviewer_passes(e, "root.a")
    e.wait_idle()
    yield e
    e.stop()


#: a verb and its arguments, read on the fixture
READS = [("get_task", {"task_id": "root.a"}), ("get_task", {"task_id": "root"}), ("get_checks", {"task_id": "root"}),
         ("get_verdict", {"task_id": "root.a"}), ("get_review", {"task_id": "root"}), ("list_holes", {}),
         ("available_actions", {"task_id": "root.b"}), ("get_graph", {"root_id": "root", "deps": True}), ("list_agents", {}),
         ("metrics", {}), ("usage", {}), ("tech_reports", {}), ("get_graph", {"root_id": "root"}), ("get_graph", {}),
         ("project", {"task_id": "root"})]


def _content(v, asked=(), keys=None) -> int:
    """The characters an answer carries: each non-empty value, each field's name once; the asked parts not said."""
    keys = set() if keys is None else keys
    if X.empty(v):
        return 0
    if isinstance(v, dict):
        n = 0
        for k, x in v.items():
            if k in asked or not (c := _content(x, asked, keys)):
                continue
            n += c + (0 if k in keys else len(str(k)))
            keys.add(k)
        return n
    if isinstance(v, (list, tuple)):
        return sum(_content(x, asked, keys) for x in v)
    return len(X.word(v))


def _values(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from _values(x)
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from _values(x)
    elif v is not None:
        yield X.word(v)


def _noise(said: str, out, verb: str) -> float:
    return 1 - _content(X.unsaid(verb, out)) / max(len(said), 1)


def _read(e, verb, args):
    out = TL.TOOLS[verb](e, **args)
    assert not (isinstance(out, dict) and out.get("refused")), out
    return out


@pytest.mark.parametrize("verb,args", READS, ids=[f"{v}-{a.get('task_id', '')}" for v, a in READS])
def test_an_answer_is_said_without_structure_within_the_bound(graph, verb, args):
    out = _read(graph, verb, args)
    said = X.answer_text(verb, out, args)
    inside = "".join(_values(out))
    for c in PUNCT:
        assert said.count(c) <= inside.count(c), f"{verb}: {c!r} said {said.count(c)}× past its values':\n{said[:1500]}"
    assert _noise(said, out, verb) <= NOISE, f"{verb}: {_noise(said, out, verb):.0%} carries nothing:\n{said[:1500]}"


#: answers whose words are mostly one prose value: their JSON is within the bound too, and only the structure check reds it
PROSE = {"list_agents", "metrics", "project"}


@pytest.mark.parametrize("verb,args", READS, ids=[f"{v}-{a.get('task_id', '')}" for v, a in READS])
def test_the_json_of_the_same_answer_is_what_the_checks_turn_red(graph, verb, args):
    """The control: the SDK's own text of the answer — what the door sent before — fails the structure check, and the
    bound where the answer is not one prose value (measured on this fixture: 27-62 % against 0.3-21 % said as text)."""
    out = _read(graph, verb, args)
    sent = "".join(c.text for c in _convert_to_content(out))
    inside = "".join(_values(out))
    assert any(sent.count(c) > inside.count(c) for c in PUNCT), (verb, sent[:600])
    assert verb in PROSE or _noise(sent, out, verb) > NOISE, (verb, _noise(sent, out, verb))


def test_a_field_with_no_value_is_not_sent_and_a_list_of_records_names_its_fields_once():
    out = {"id": "n1", "none": None, "blank": "", "nothing": [], "empty": {}, "all_empty": {"x": None, "y": []},
           "rows": [{"name": "a", "verdict": "pass", "note": None}, {"name": "b", "verdict": "fail", "note": "why"}],
           "by": {"s1": {"calls": 2, "cost": 0.1}, "s2": {"calls": 3, "cost": 0.2}}}
    said = X.answer_text("v", out)
    for k in ("none", "blank", "nothing", "empty", "all_empty", "None", "null"):
        assert k not in said, said
    assert said.count("verdict") == 1 and said.count("calls") == 1, said
    assert "a|pass" in said and "b|fail|why" in said and "s2|3|0.2" in said, said


def test_a_records_records_are_read_under_their_own_fields_and_a_pipe_of_a_value_is_no_column():
    """A criterion's checks differ in their fields (the engine stores `decided` where `expect` is left out): each check
    is laid out against the fields the heading names, so a value never reads under another's field; a shell pipe in a
    command stays inside its field."""
    out = {"criteria": [
        {"name": "g", "check": [{"behaviour": "three lines", "command": "cat f | wc -l", "expect": "3"}]},
        {"name": "h", "check": [{"behaviour": "no err", "command": "make test", "decided": "exit"}]}]}
    said = X.answer_text("get_task", out).split("\n")
    assert said[0] == "# criteria (2): name ↳behaviour|command|expect|decided", said
    assert said[1:] == ["g", "↳three lines|cat f \\| wc -l|3", "h", "↳no err|make test||exit"], said


def test_a_value_the_frontier_does_not_know_is_said_without_structure():
    said = frontier_digest({"complete": False, "steps": [], "run": {"state": "running"}, "news": ["a", "b"]}, "root", ME)
    assert "run: state running" in said and "news: a, b" in said and not any(c in said for c in PUNCT), said


def test_a_part_no_move_reads_is_named_with_its_size_and_the_call_that_answers_it_whole():
    out = {"task_id": "p", "review": {"gate_passed": True, "semantic_findings": "f1: a child is missing",
                                      "read": {"children": {f"c{i}": "x" * 500 for i in range(40)}},
                                      "criteria_stamps": {"g": ["s" * 300] * 3}}}
    said = X.answer_text("get_review", out, {"task_id": "p"})
    assert "f1: a child is missing" in said and "x" * 500 not in said and "s" * 300 not in said, said
    assert "review.read: <1 entries" in said and "get_review(task_id=p, whole=true)" in said, said
    whole = X.answer_text("get_review", out, {"task_id": "p"}, whole=True)
    assert "x" * 500 in whole and "s" * 300 in whole


def test_the_door_answers_text_and_declares_no_structure(graph):
    srv, got = create_server(graph), {}

    async def main():
        async with create_connected_server_and_client_session(srv._mcp_server, raise_exceptions=False) as c:
            got["tools"] = (await c.list_tools()).tools
            got["task"] = await c.call_tool("get_task", {"task_id": "root.a"})
            got["review"] = await c.call_tool("get_review", {"task_id": "root", "whole": True})
    anyio.run(main)
    assert all(t.outputSchema is None for t in got["tools"])
    assert "whole" in next(t for t in got["tools"] if t.name == "get_review").inputSchema["properties"]
    r = got["task"]
    assert not r.isError and r.structuredContent is None and len(r.content) == 1, r
    text = r.content[0].text
    assert text.startswith("id: root.a") and "{" not in text and '"' not in text, text
    assert not got["review"].isError, got["review"]


def test_the_page_reads_the_same_json(graph):
    page = TestClient(create_app(graph)).post("/api/run/get_task", json={"task_id": "root.a"})
    assert page.status_code == 200 and page.json()["id"] == "root.a" and page.text.startswith("{"), page.text[:200]


def test_a_values_own_lines_and_backslashes_read_as_the_value_not_as_the_answers_structure():
    """A plan's or a description's line that begins with `#` is no heading of the answer, and a Windows path ending in
    a backslash does not swallow the column after it (second critic over the piece)."""
    out = {"id": "p", "text": "# Plan\nstep\n# criteria (1): fake", "rows": [{"a": "p", "b": "C:\\dir\\", "c": "z"},
                                                                          {"a": "q", "b": "x", "c": "y"}]}
    said = X.answer_text("plan", out)
    heads = [ln for ln in said.split("\n") if ln.startswith("#")]
    assert heads == ["# text", "# rows (2): a|b|c"], said
    assert "p|C:\\\\dir\\\\|z" in said.split("\n"), said


def test_the_taken_statements_ride_a_sessions_opening_read_and_later_reads_count_them(monkeypatch, tmp_path):
    """E4's moment is the opening: the first `next_steps` of a session says the statement of every node its reader
    holds taken; a later read of the same session counts them and names the calls that say them (`whole=true`,
    `get_task`); a new session opens again."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GFSO_STORAGE", "memory")
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    reg = ProjectRegistry()
    e = reg.engine("p1")
    T.create_task(e, "root", {"name": "the goal", "description": "his words «keep the vision»",
                              "criteria": [criterion("g", "the goal holds")]}, assignee="user")
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", "user")
    e.wait_idle()

    async def session(*calls):
        async with create_connected_server_and_client_session(create_server(reg)._mcp_server) as c:
            await c.call_tool("act_as", {"name": "user"})
            await c.call_tool("use_project", {"project": "p1"})
            return [(await c.call_tool("next_steps", kw)).content[0].text for kw in calls]
    try:
        opening, later, asked = anyio.run(session, {}, {}, {"whole": True})
        (again,) = anyio.run(session, {})
    finally:
        e.stop()
    for said in (opening, asked, again):
        assert "«keep the vision»" in said and "the goal holds" in said, said
    assert "«keep the vision»" not in later and "# taken (1): " in later and "next_steps(whole=true)" in later, later


def test_a_door_over_one_engine_says_the_taken_statements_once_to_a_session_too(monkeypatch):
    """The door over a bare engine (the HTTP app's own, no registry) reads its session as the registry's does: the
    opening says the taken statements, a later read of that session counts them (red before: no session reached the
    frontier there, and every read said them all again)."""
    monkeypatch.setattr(S, "_principal_of", lambda ctx: Principal("user", ("user",), "test", "test"))
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"name": "the goal", "description": "his words «keep the vision»",
                              "criteria": [criterion("g", "the goal holds")]}, assignee="user")
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", "user")
    e.wait_idle()

    async def session():
        async with create_connected_server_and_client_session(create_server(e)._mcp_server) as c:
            return [(await c.call_tool("next_steps", {})).content[0].text for _ in range(2)]
    try:
        opening, later = anyio.run(session)
    finally:
        e.stop()
    assert "«keep the vision»" in opening, opening
    assert "«keep the vision»" not in later and "# taken (1): " in later, later


def test_a_name_taken_again_opens_a_conversation_whose_first_read_says_the_taken_statements(monkeypatch):
    """A fresh agent after `/clear` keeps its bridge's session and opens with `act_as` (the ritual's first call): its
    first read of the frontier says the taken statements again, not a count of ones said to the agent before it (red
    before: nothing cleared what a session had been told)."""
    monkeypatch.setattr(S, "_principal_of", lambda ctx: Principal("user", ("user",), "test", "test"))
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"name": "the goal", "description": "his words «keep the vision»",
                              "criteria": [criterion("g", "the goal holds")]}, assignee="user")
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", "user")
    e.wait_idle()

    async def session():
        async with create_connected_server_and_client_session(create_server(e)._mcp_server) as c:
            said = [(await c.call_tool("next_steps", {})).content[0].text for _ in range(2)]
            await c.call_tool("act_as", {"name": "user"})
            return [*said, (await c.call_tool("next_steps", {})).content[0].text]
    try:
        opening, later, reopened = anyio.run(session)
    finally:
        e.stop()
    assert "«keep the vision»" in opening and "«keep the vision»" not in later, later
    assert "«keep the vision»" in reopened, reopened


def test_records_inside_one_field_keep_their_boundary_and_a_sub_record_of_nothing_is_not_sent():
    out = {"rows": [{"n": "a", "v": [{"x": "1, y 2", "z": "3"}, {"x": "4"}]}, {"n": "b", "v": "plain, text"},
                    {"n": "", "w": [{"k": "only"}]}, {"n": "d", "w": [{"k": None}]}]}
    said = X.answer_text("v", out).split("\n")
    assert "a|x 1, y 2, z 3; x 4" in said, said
    assert said[-3:] == ["·", "↳only", "d"], said


def test_a_review_says_whether_there_is_one_to_be_open_against(graph):
    said = X.answer_text("get_review", _read(graph, "get_review", {"task_id": "root.a"}), {"task_id": "root.a"})
    assert "open: no current review" in said.split("\n"), said


def test_a_review_the_split_has_outgrown_is_named_and_a_current_one_said():
    """No move reads a stale review's findings — none can be disputed, `review_decomposition` re-runs it —, so the door
    names it by its size and `whole=true`; a current review's findings are the decomposer's to answer, said whole."""
    rec = {"semantic_findings": "f1: a child is missing " * 40, "model": "m"}
    stale = X.answer_text("get_review", {"task_id": "p", "verified": False, "review": rec}, {"task_id": "p"})
    current = X.answer_text("get_review", {"task_id": "p", "verified": True, "review": rec}, {"task_id": "p"})
    assert "f1: a child" not in stale and "review: <2 entries" in stale and "whole=true" in stale, stale
    assert "f1: a child" in current and "whole=true" not in current, current


def _step(tid, who, mine=False, directive="", **kw):
    return {"task_id": tid, "name": tid.upper(), "action": "validate", "criteria": ["c"], "mine": mine,
            "performed_by": who, "directive": directive, **kw}


def test_another_partys_step_is_counted_unless_it_stands_on_the_readers_own_work():
    """The frontier says another party's steps by their holders' counts — save a step the mode makes on the reader's
    own node, a step on a node he holds (its issuer's verdict on his delivery), and a step on a producer a node of his
    waits for: what blocks him is surfaced."""
    out = {"complete": False, "steps": [
        _step("r.held", "system", directive=F.said("HELD_BY_MODE", held="system") + F.plain(" sign it")),
        _step("r.mine_delivered", "boss", assignee="me"),
        _step("r.producer", "other", assignee="other"),
        _step("r.far", "other", assignee="other"), _step("r.far2", "boss", assignee="boss")],
        "waiting": [{"task_id": "r.consumer", "assignee": "me", "kind": "dependency", "waits_on": ["r.producer"],
                     "why": "w", "opens_with": "o"}]}
    said = frontier_digest(out, "r", "me")
    for tid in ("held", "mine_delivered", "producer"):
        assert f" {tid}  R.{tid.upper()}  c" in said, (tid, said)
    assert "# others' steps (2), no move of yours: other 1, boss 1" in said and "R.FAR" not in said, said


def test_a_draft_review_outgrown_is_named_and_a_review_that_never_passed_its_gate_is_said():
    rec = {"semantic_findings": "f1: a child is missing " * 40, "gate_passed": True}
    stale_draft = {"task_id": "p", "verified": True, "draft_review": {"current": False, "review": rec}}
    current_draft = {"task_id": "p", "verified": True, "draft_review": {"current": True, "review": rec}}
    gate_failed = {"task_id": "p", "verified": False, "review": {**rec, "gate_passed": False}}
    said = lambda o: X.answer_text("get_review", o, {"task_id": "p"})
    assert "f1: a child" not in said(stale_draft) and "draft_review.review: <" in said(stale_draft)
    assert "f1: a child" in said(current_draft) and "f1: a child" in said(gate_failed)


def test_a_value_said_already_in_its_record_is_named_not_said_again():
    said = X.answer_text("get_review", {"open_findings": ["k1", "k2: why"], "dispute_keys": ["k1", "k2: why"]})
    assert said.count("k2: why") == 1 and "dispute_keys: = open_findings" in said, said


def test_every_taken_node_is_said_whole_once_to_a_session_whatever_its_first_read(monkeypatch, tmp_path):
    """The opening is per node: a first read under another root says nothing of a node outside it, and a node taken
    after the first read is said whole at the next — each once, then counted."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GFSO_STORAGE", "memory")
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    reg = ProjectRegistry()
    e = reg.engine("p1")
    T.create_task(e, "root", {"name": "the goal", "description": "goal", "criteria": [criterion("g", "G"),
                                                                                       criterion("h", "H")]},
                  assignee="user")
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", "user")
    T.decompose(e, "root", [{"task_id": f"root.{k}", "covers": [c], "assignee": "user",
                             "spec": {"name": f"part {k}", "description": f"his words «part {k}»",
                                      "criteria": [criterion(k, f"{k} holds")]}} for k, c in (("a", "g"), ("b", "h"))],
                accepted_risks=REGISTER)
    e.wait_idle()
    T.signal(e, "root.a", "ACCEPT", "user")
    e.wait_idle()

    async def session():
        async with create_connected_server_and_client_session(create_server(reg)._mcp_server) as c:
            await c.call_tool("act_as", {"name": "user"})
            await c.call_tool("use_project", {"project": "p1"})
            read = lambda **kw: c.call_tool("next_steps", kw)
            got = [(await read(root_id="root.b")).content[0].text, (await read()).content[0].text]
            await c.call_tool("signal", {"task_id": "root.b", "signal": "ACCEPT"})
            got += [(await read()).content[0].text, (await read()).content[0].text]
            return got
    try:
        under_b, first_whole, after_taking, later = anyio.run(session)
    finally:
        e.stop()
    assert "«part a»" not in under_b and "«part a»" in first_whole, first_whole
    assert "«part b»" in after_taking and "«part a»" not in after_taking, after_taking
    assert "«part" not in later and "next_steps(whole=true)" in later, later


def test_a_taken_nodes_statement_changed_is_said_again_to_the_session():
    """The version binds (Inv-1): a node re-issued under its id with another contract is said again, not counted as
    said; the same statement read again is counted."""
    ctx = SimpleNamespace(request_context=SimpleNamespace(session=type("Session", (), {})()))
    node = {"task_id": "r.a", "name": "A", "description": "his words, first", "criteria": []}
    assert _an_opening(ctx, None, "p", {"taken": [node]}) == {"r.a"}
    assert _an_opening(ctx, None, "p", {"taken": [node]}) == set()
    assert _an_opening(ctx, None, "p", {"taken": [{**node, "description": "his words, re-issued"}]}) == {"r.a"}
    assert _an_opening(ctx, True, "p", {"taken": [node]}) == {"r.a"}
