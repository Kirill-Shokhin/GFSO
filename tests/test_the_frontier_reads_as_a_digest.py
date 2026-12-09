"""The frontier an agent reads puts nothing out of reach, its first read naming the reader's own moves alone.

`next_steps` answered an agent with its JSON: 66 KB for the development graph's opening read against a 12 KB handoff
(2026-12-02); a digest of every section after it still answered 47,604 characters there on 12-09. Since the regulation
of the door's answers (`docs/door_answers.md`) the first read is a line of counts, each move of the reader's once over
the ids it is owed on and his held acts by what they await — the rest counted, each section (`steps`, `held`, `taken`,
`offered`, `waiting`, `person`, `challenge`, `refuted`, `flags`, `others`) its own read. The checks of the whole
digest's own layout (its marks and legend, its waits counted per issuer and direction, its size against the handoff)
went with it; what stands is that nothing the JSON names is out of reach. The JSON the page and every program read is
untouched.

The fixture has the development graph's form: ids five levels deep, a consumer on several producers and a producer
under several consumers, one producer outside the opening's root, a refuted PASS, deadline flags.

Mutation control: a wait dropped turns the reach check red."""
from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from gfso import tools as T, tools_llm as TL
from gfso.api.server import create_app
from gfso.config import caller_id
from gfso.core.types import State, TaskId
from gfso.mcp.text import SECTIONS, answer, answer_text
from tests.support import REGISTER, criterion, declare, make_engine, reviewer_passes

DIRS, AREAS, LEAVES, PRODUCERS = 4, 3, 20, 3
ME = caller_id()     # …the agent at the door holds the work it reads
BASE = "root.engineering"
OUTSIDE = "root.author.a_call_the_person_makes"


def _in(days: float) -> str:
    return (datetime.now() + timedelta(days=days)).isoformat()


def _node(tid, name, crit, covers, deadline, who=ME):
    return {"task_id": tid, "spec": {"name": name, "description": name, "criteria": [criterion(crit, name)]},
            "assignee": who, "covers": [covers], "deadline": deadline}


def _split(e, parent, kids, crit):
    """`parent` taken and split into `kids` ({id: (name, deadline)}), each covering its criterion `crit`."""
    T.signal(e, parent, "ACCEPT", ME)
    T.decompose(e, parent, [_node(k, nm, f"k_{k.replace('.', '_')}", crit, dl) for k, (nm, dl) in kids.items()],
                accepted_risks=REGISTER)
    e.wait_idle()


def _dev_shaped(consumers: int = 5):
    """root → engineering → DIRS directions → AREAS areas → LEAVES leaves. In each area the first PRODUCERS leaves
    produce and the next `consumers` leaves each consume two of them (deadlines before theirs: CHECK-3 flags on the
    area); an area past the first also consumes its direction's first area, and one leaf a node outside engineering.
    The first area's leaves are the reader's, the others another party's; one leaf is in work, one delivered, one
    passed and refuted."""
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"name": "the product", "description": "goal",
                              "criteria": [criterion("eng", "engineering"), criterion("auth", "the author")],
                              "accepted_risks": REGISTER}, assignee=ME, deadline=_in(90))
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", ME)
    T.decompose(e, "root", [_node(BASE, "Engineering", "e", "eng", _in(80)),
                            _node("root.author", "The author's hands", "a", "auth", _in(80))], accepted_risks=REGISTER)
    e.wait_idle()
    _split(e, "root.author", {OUTSIDE: ("A call the person makes", _in(60))}, "a")
    dirs = [f"{BASE}.dir_{i}_the_framework_meets_its_canon" for i in range(DIRS)]
    _split(e, BASE, {d: (f"Direction {i}: the framework meets its canon", _in(70)) for i, d in enumerate(dirs)}, "e")
    for i, d in enumerate(dirs):
        areas = [f"{d}.area_{j}_basic_use_works" for j in range(AREAS)]
        _split(e, d, {a: (f"Area {i}.{j}: basic use works", _in(60)) for j, a in enumerate(areas)},
               f"k_{d.replace('.', '_')}")
        for j, a in enumerate(areas):
            leaves = [f"{a}.leaf_{k}_a_check_is_decided_by_its_exit" for k in range(LEAVES)]
            T.signal(e, a, "ACCEPT", ME)
            T.decompose(e, a, [_node(lf, f"Leaf {i}.{j}.{k}: a check is decided by its exit",
                                     f"k_{lf.replace('.', '_')}", f"k_{a.replace('.', '_')}",
                                     _in(50 if k < PRODUCERS else 40), ME if j == 0 else "w")
                               for k, lf in enumerate(leaves)],
                        accepted_risks=REGISTER)
            e.wait_idle()
            for k in range(PRODUCERS, PRODUCERS + consumers):
                for p in (k % PRODUCERS, (k + 1) % PRODUCERS):
                    declare(e, leaves[p], leaves[k], glue="reads it")
                if j:
                    declare(e, f"{areas[0]}.leaf_0_a_check_is_decided_by_its_exit", leaves[k], glue="reads it")
            if i == j == 0:
                declare(e, OUTSIDE, leaves[PRODUCERS], glue="reads it")
    e.wait_idle()
    for n, tid in enumerate(f"{d}.area_0_basic_use_works.leaf_{LEAVES - 1}_a_check_is_decided_by_its_exit"
                            for d in dirs[:3]):
        T.signal(e, tid, "ACCEPT", ME)
        if n:
            T.signal(e, tid, "DELIVER", ME, result="built it")
        if n == 2:
            reviewer_passes(e, tid, reviewer="validator")
            T.signal(e, tid, "PASS", ME)
            c = e.graph.get_task(tid).spec.criteria[0].name
            e.record_exec_verdict(tid, "FAIL", [c], "instrument", per_criterion=[
                {"criterion": c, "verdict": "fail", "evidence": f"ran `check {c}`: it failed", "behaviours": [f"{c} holds"]}])
        e.wait_idle()
    # …and a whole delivered over children of its own that have not passed: it waits on them
    t = e.graph.get_task(TaskId(f"{dirs[-1]}.area_{AREAS - 1}_basic_use_works"))
    t.state = State.VALIDATING
    e.graph.save_task(t)
    e.wait_idle()
    return e


def _read(e):
    """The opening's read: the JSON the page reads, and what the agent's door answers for the same root."""
    out = TL.next_steps(e, root_id=BASE)
    return out, json.dumps(out, ensure_ascii=False, default=str), answer_text("next_steps", out, {"root_id": BASE})


@pytest.fixture(scope="module")
def graph():
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("GFSO_L2_GATE", "0")
        e = _dev_shaped()
        yield (e, *_read(e))
        e.stop()


def _rel(i: str, base: str = BASE) -> str:
    return "." if i == base else i[len(base) + 1:] if i.startswith(base + ".") else i


def _section(out: dict, name: str, reader: str = ME) -> str:
    return answer("next_steps", out, {"root_id": BASE}, name, reader).text()


def test_the_first_read_names_each_move_of_the_readers_by_its_id(graph):
    e, out, page, text = graph
    mine = [s for s in out["steps"] if s.get("mine") and not T.is_offer(s)]
    ids = answer("next_steps", out, {"root_id": BASE}, "", caller_id()).units["text"]      # …the ids said, as quoted
    assert mine and len(text) <= 300 + 50 * len(mine) + ids, (len(text), text)
    assert all(_rel(s["task_id"]).split(".")[-1] in text for s in mine), text
    assert "says:" not in text and "one call away" not in text, text


def test_nothing_out_of_reach(graph):
    """Every node the JSON says the reader acts on, is offered, waits, or stands flagged or refuted, is named in the
    first read or in the section that answers it; another party's steps are counted."""
    e, out, page, text = graph
    said = text + "".join(_section(out, n) for n in SECTIONS)
    leaf = lambda i: _rel(i).split(".")[-1]
    missing = [s["task_id"] for s in out["steps"] if s.get("mine") and leaf(s["task_id"]) not in said]
    missing += [w["task_id"] for w in out.get("waiting") or () if _rel(w["task_id"]) not in _section(out, "waiting")]
    missing += [r for r in out.get("refuted_passes") or () if leaf(r) not in _section(out, "refuted")]
    assert not missing, missing
    stranger = answer("next_steps", out, {"root_id": BASE}, "", "a_stranger").text()
    assert "others" in stranger and len(stranger) < len(text) + 200, stranger


def test_a_dropped_wait_turns_the_reach_check_red(graph):
    """Mutation control: a wait left out of the section is missed."""
    e, out, page, text = graph
    cut = {**out, "waiting": out["waiting"][1:]}
    w = out["waiting"][0]["task_id"]
    assert _rel(w) + " ←" not in _section(cut, "waiting") and _rel(w) + " ←" in _section(out, "waiting")


def test_a_refusal_stays_what_it_is():
    refused = {"error": "no such project", "refused": True}
    assert answer_text("next_steps", dict(refused), {}) == "refused · no such project"


def test_the_page_reads_the_same_json(graph):
    e, out, page, text = graph
    before = copy.deepcopy(out)
    answer_text("next_steps", out, {"root_id": BASE})
    assert out == before, "the door wrote into the answer it read"
    served = TestClient(create_app(e)).post("/api/run/next_steps", json={"root_id": BASE}).json()
    assert {s["task_id"]: s for s in served["steps"]} == {s["task_id"]: json.loads(json.dumps(s, default=str))
                                                          for s in out["steps"]}
    assert served["waiting"] == json.loads(json.dumps(out["waiting"], default=str))
