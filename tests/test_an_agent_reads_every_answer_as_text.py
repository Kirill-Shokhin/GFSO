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
(the empty check red).

What each answer carries is regulated since by its type (`docs/door_answers.md`, 12-09): a node's first read is what its
page shows before a click, a part no first read says is its own call (`section=`), and the frontier never says a taken
node's statement — the tests here that held the opposite (a part named by its size and `whole=true`, the taken
statements said at a session's opening) were changed or removed with it. The layout rules below hold where a record's
part is said by its path (`text.record_section`)."""
from __future__ import annotations


import anyio
import pytest
from fastapi.testclient import TestClient
from mcp.server.fastmcp.utilities.func_metadata import _convert_to_content
from mcp.shared.memory import create_connected_server_and_client_session

from gfso import tools as T, tools_llm as TL
from gfso.api.server import create_app
from gfso.config import caller_id
from gfso.engine import frontier as F
from gfso.mcp import text as X
from gfso.mcp.text import answer, answer_text
from gfso.mcp.server import create_server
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
    return 1 - _content(out) / max(len(said), 1)


def _read(e, verb, args):
    out = TL.TOOLS[verb](e, **args)
    assert not (isinstance(out, dict) and out.get("refused")), out
    return out


@pytest.mark.parametrize("verb,args", READS, ids=[f"{v}-{a.get('task_id', '')}" for v, a in READS])
def test_an_answer_is_said_without_structure_within_the_bound(graph, verb, args):
    out = _read(graph, verb, args)
    said = answer_text(verb, out, args)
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


def test_a_records_part_is_said_a_leaf_a_line_by_its_path_and_a_field_with_no_value_is_not_sent():
    """A record's part read by its path (`text.record_section`): each value on a line under its path, a list of plain
    values by commas, a field with no value not sent — a shell pipe, a Windows path's last backslash and a line that
    begins with `#` stay inside their value."""
    out = {"id": "n1", "none": None, "blank": "", "nothing": [], "empty": {}, "all_empty": {"x": None, "y": []},
           "rows": [{"name": "a", "verdict": "pass", "note": None}, {"name": "b", "command": "cat f | wc -l"}],
           "path": "C:\\dir\\", "tags": ["x", "y"]}
    said = X.record_section("v", out, "", {}).split("\n")
    assert said == ["id: n1", "rows/0/name: a", "rows/0/verdict: pass", "rows/1/name: b", "rows/1/command: cat f | wc -l",
                    "path: C:\\dir\\", "tags: x, y"], said


def test_a_value_the_frontier_does_not_know_is_not_said():
    said = answer_text("next_steps", {"complete": False, "steps": [], "run": {"state": "running"}, "odd": ["a", "b"]},
                       {"root_id": "root"})
    assert "odd" not in said and not any(c in said for c in PUNCT), said


def test_a_part_no_first_read_says_is_its_own_section():
    out = {"q_T": 0.5, "in_work": {f"c{i}": "x" * 50 for i in range(40)}}
    said = answer_text("metrics", out, {"root_id": "p"})
    assert said == "q_T 0.50", said
    assert "x" * 50 in answer_text("metrics", out, {"root_id": "p"}, section="in_work")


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
    assert text.startswith("part a · ") and "{" not in text and '"' not in text, text
    assert not got["review"].isError, got["review"]


def test_the_page_reads_the_same_json(graph):
    page = TestClient(create_app(graph)).post("/api/run/get_task", json={"task_id": "root.a"})
    assert page.status_code == 200 and page.json()["id"] == "root.a" and page.text.startswith("{"), page.text[:200]


def test_a_review_says_whether_there_is_one_to_be_open_against(graph):
    said = answer_text("get_review", _read(graph, "get_review", {"task_id": "root.a"}), {"task_id": "root.a"})
    assert said == "review · none", said


def test_a_review_counts_its_open_findings_and_lists_them_by_their_own_call():
    """The decomposer's move answers the open findings, each by its key (`dispute_finding` takes it verbatim) and its
    kind: listed by `section=findings`, what the review said of one by its record's path; `whole=true` lists those."""
    rec = {"semantic_covered": False, "model": "m", "criteria_verdicts": [
        {"criterion": "g", "verdict": "insufficient", "why": "no child pins g"},
        {"criterion": "h", "verdict": "sufficient", "why": "h is pinned"}],
        "read": {"children": {f"c{i}": "x" * 500 for i in range(40)}}}
    out = {"task_id": "p", "verified": True, "review": rec, "open_findings": ["g"], "open": 1, "dispute_keys": ["g"]}
    said = answer_text("get_review", out, {"task_id": "p"})
    assert said == "review · open 1 of 1", said
    assert "g · insufficient · insufficient: no child pins g" in answer_text("get_review", out, {"task_id": "p"},
                                                                            section="findings").splitlines()
    assert "no child pins g" in answer_text("get_review", out, {"task_id": "p"}, section="review/criteria_verdicts")
    assert "read/children · 40 entries" in answer_text("get_review", out, {"task_id": "p"}, whole=True)


def _step(tid, who, mine=False, directive="", **kw):
    return {"task_id": tid, "name": tid.upper(), "action": "validate", "criteria": ["c"], "mine": mine,
            "performed_by": who, "directive": directive, "call": {"verb": "signal", "task_id": tid, "signal": "PASS"},
            **kw}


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
    steps = answer("next_steps", out, {"root_id": "r"}, "steps", "me").text()
    for tid in ("held", "mine_delivered", "producer"):
        assert f" · {tid} · R.{tid.upper()}" in steps, (tid, steps)
    others = answer("next_steps", out, {"root_id": "r"}, "others", "me").text()
    assert "other's PASS 1: far" in others and "boss's PASS 1: far2" in others and "R.FAR" not in others
    assert "others 2" in answer("next_steps", out, {"root_id": "r"}, "", "me").text(), "another's step was not counted"
