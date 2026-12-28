"""The end of the path (docs/notes/MODE_ON_THE_NODE.md, §7): "autonomy is a per-task, per-role property, not a global
mode" (§10.4) — so the same call gets the same answer in a graph with the project's old mode record and in the same graph
without it. Every verb of the door and `next_steps` is compared, signed by the person, his agent under its own name and a
machine; only `set_mode` and the answer's `mode` field are set aside. A moving call is compared by its answer and by what
it wrote: the nodes and the log.

`OWED` is what the steps of the note have yet to translate, each line the step that owes it: there a difference is
expected (xfail, not strict — a call may agree before its step). A step that translates a reading deletes its lines and
adds the scenario its reading needs; at step 10 `OWED` is empty. Every call not owed is due. A verb's answer can agree
while a reading under it parts, so a mode read put back where it was translated turns red this test or the census of the
readings beside it (`test_no_mode_record_decides_a_move`), each such put-back run once and seen red.

Beside the comparison, the answers themselves (critic, 12-03, point 7): who accepts the goal, whose move each node waits
on, whether its delivery needs a check not its executor's — the canon's, in both twins.

The graph is built by the go under the record, as the record's own goal shapes it, then the twin loses the record:
what is compared is the reading of the record, not the go (step 2 has its own test)."""
from __future__ import annotations

import json
import re

import pytest

import gfso.tools_llm as TL
from gfso.config import PERSON, STANDING, SYSTEM, Principal
from gfso.core.types import TaskId
from tests.test_a_mode_holds_on_a_subtree import _as
from tests.test_an_agent_works_under_its_own_name import AGENT
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from gfso.decompose import artifact as A
from tests.engines import _engine, old_record
from tests.support import written

#: {step: [(a pattern of the call's id, the records it is owed under)]} — what each step has yet to translate
OWED: dict = {}

MACHINE = Principal("exec-1", ("exec-1",), "tok-exec", "token")
SIGNERS = {"person": STANDING, "agent": AGENT, "machine": MACHINE}
#: each record with the goal its go shapes: who holds the goal, who its parts, who accepts it
SHAPES = {"solo": {"assignee": "engineering", "executor": "engineering", "issuer": PERSON},
          "semi": {"assignee": "engineering", "executor": "exec-1", "issuer": PERSON},
          "auto": {"assignee": "exec-1", "executor": "exec-2", "issuer": SYSTEM}}
NODES = ("root", "root.core", "root.io")
ROOT = TaskId("root")


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a model was asked")
    monkeypatch.setattr(TL._planning, "author", refuse)
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: type("NoModel", (), {"calls": []})())


def _reads() -> list:
    """(verb, signer, args, kwargs) of every reading verb, over every node and every signer that asks it."""
    per_node = ("get_task", "project", "get_checks", "get_review", "get_verdict", "probe_inputs", "claim_drift")
    out = [(v, s, (n,), {}) for v in per_node for n in NODES for s in ("person",)]
    out += [("available_actions", s, (n,), {}) for n in NODES for s in SIGNERS]
    out += [(v, s, (), {}) for v in ("next_steps", "next_step") for s in SIGNERS]
    out += [(v, "person", (), {}) for v in ("get_graph", "list_holes", "get_dependencies", "metrics", "tech_reports",
                                            "list_agents")]
    return out


def _acts() -> list:
    """(verb, signer, args, kwargs) of every moving verb, each on a fresh pair — signed by whoever might make it."""
    sig = lambda node, s, kind, **kw: [("signal", s, (node, kind), kw)]
    out = []
    for n in NODES:
        for s in SIGNERS:
            out += sig(n, s, "ACCEPT")
            out += sig(n, s, "BLOCK", reason="it cannot go on")
            out += sig(n, s, "CHALLENGE", reason="criterion is wrong")
            out += [("reopen", s, (n,), {}), ("set_checker", s, (n,), {}),
                    ("revise", s, (n,), {"spec": {"description": f"{n} again"}, "reason": "clearer"}),
                    ("reassign", s, (n,), {"assignee": "exec-2"}),
                    ("dispute_finding", s, (n,), {"criterion": "c1", "why": "it holds"}),
                    ("record_verdict", s, (n,), {"verdict": "PASS"})]
        out += [("tech_report", "machine", ("stuck here",), {"task_id": n})]
    out += [("reassign", s, ("root",), {"issuer": to}) for s in ("person", "agent") for to in (PERSON, SYSTEM)]
    out += [("create_task", s, ("t2",), {"spec": {"description": "another goal", "criteria": [
        {"name": "x", "description": "x holds", "check": [{"behaviour": "x", "command": "true", "expect": ""}]}]}})
        for s in SIGNERS]
    out += [("stop_project", "person", ("enough",), {}), ("start_project", "person", (), {})]
    return out


def _pair(record) -> tuple:
    """The graph the record's go shapes, twice; the second without the record."""
    twins = []
    for _ in range(2):
        e = _engine(record)
        if SHAPES[record]["assignee"] == AGENT.name:
            e.performs_in_chat(AGENT.name)         # …the person's agent works in its own chat, its own fact
        with _as(STANDING):
            out = TL.TOOLS["auto_decompose"](e, GOAL, spec=_plan(), **SHAPES[record])
        assert not out.get("error") and not out.get("refused"), out
        e.wait_idle()
        twins.append(e)
    twins[1]._storage._settings.pop("mode")
    return tuple(twins)


_STAMP = re.compile(r"\d{4}-\d\d-\d\dT[\d:.+]+|\b\d+(\.\d+)?\s?(s|ms|seconds?)\b")


def _norm(x):
    """The answer with its `mode` field and its clock readings set aside."""
    if isinstance(x, dict):
        return {k: _norm(v) for k, v in x.items() if k != "mode" and k not in ("at", "since", "elapsed", "age_s")}
    if isinstance(x, (list, tuple)):
        return [_norm(v) for v in x]
    if isinstance(x, str):
        return _STAMP.sub("<t>", x)
    return x


def _answer(e, verb, signer, a, kw):
    with _as(SIGNERS[signer]):
        try:
            out = TL.TOOLS[verb](e, *a, **kw)
        except Exception as x:                       # a refusal raised is an answer too
            out = {"raised": type(x).__name__, "why": str(x)}
    e.wait_idle()
    return _norm(json.loads(json.dumps(out, default=str)))


def _left(e) -> dict:
    """What the act left: each node — its state, holder, issuer, contract — and the log's moves, refused ones too. The
    graph's reads are compared by the reads' own test: here only what the act wrote."""
    g = e.graph
    return {"nodes": {str(t.id): (t.state.name, str(t.assignee), str(g.issuer_of(t.id)), t.spec.description,
                                  sorted(c.name for c in t.spec.criteria)) for t in g.all_tasks()},
            "log": [(str(x.task_id), str(x.signal), str(x.source), x.rejected, _norm(x.error or ""))
                    for x in e._audit.get_entries()]}


def _owed(call_id: str, record) -> int:
    """The step that owes this call under this record, or 0: due."""
    return next((step for step, lines in sorted(OWED.items()) for pat, records in lines
                 if record in records and re.search(pat, call_id)), 0)


def _id(c):
    verb, s, a, kw = c
    return "-".join([verb, s, *map(str, a), *(f"{k}={v}" for k, v in kw.items() if k != "spec")])


def _apart(x, y) -> str:
    """Where two answers part, for the reader of a red."""
    xs, ys = json.dumps(x, sort_keys=True), json.dumps(y, sort_keys=True)
    i = next((i for i, (p, q) in enumerate(zip(xs, ys)) if p != q), min(len(xs), len(ys)))
    return f"\n with the record: …{xs[max(0, i - 200):i + 300]}\n without it:      …{ys[max(0, i - 200):i + 300]}"


READS, ACTS = _reads(), _acts()


@pytest.mark.parametrize("record", list(SHAPES), ids=str)
def test_every_read_gets_one_answer_with_or_without_the_record(record):
    """The reads leave the graph as they found it: one pair answers them all (an engine lives within its test)."""
    a, b = _pair(record)
    try:
        apart = {_id(c): _apart(x, y) for c in READS if (x := _answer(a, *c)) != (y := _answer(b, *c))}
    finally:
        a.stop()
        b.stop()
    due = {k: v for k, v in apart.items() if not _owed(k, record)}
    assert not due, "".join(f"\n{k}:{v}" for k, v in due.items())
    if apart:
        pytest.xfail(f"not yet translated: {sorted(apart)}")


@pytest.mark.parametrize("record", list(SHAPES), ids=str)
@pytest.mark.parametrize("call", ACTS, ids=_id)
def test_every_act_gets_one_answer_and_leaves_one_graph_with_or_without_the_record(record, call, request):
    if step := _owed(_id(call), record):
        request.applymarker(pytest.mark.xfail(reason=f"owed by step {step}", strict=False))
    a, b = _pair(record)
    try:
        x, y = (_answer(a, *call), _left(a)), (_answer(b, *call), _left(b))
    finally:
        a.stop()
        b.stop()
    assert x == y, _apart(x, y)


@pytest.mark.parametrize("record", list(SHAPES), ids=str)
def test_who_accepts_whose_move_and_which_check_are_the_canons_in_both_twins(record):
    """The goal accepted by the issuer its go named (§10.1); each offered node the move of its Del alone (§12.13: OFFERED
    is the executor's); a seam's delivery checked by someone not its executor, an internal node by its own (§10.3)."""
    want = SHAPES[record]
    for e in _pair(record):
        try:
            g = e.graph
            assert str(g.issuer_of(TaskId("root"))) == want["issuer"]
            with _as(STANDING):
                for who in {want["assignee"], want["executor"], PERSON}:
                    for s in TL.TOOLS["next_steps"](e, actor=who)["steps"]:
                        assert s["mine"] == (who == s["assignee"] == s["performed_by"]), (who, s)
            for t in g.all_tasks():
                assert (e.checker(t.id) != "self") == g.is_public(t), (str(t.id), e.checker(t.id))
        finally:
            e.stop()


@pytest.mark.parametrize("record", list(SHAPES), ids=str)
def test_who_plans_who_holds_whether_a_start_runs_and_who_works_in_a_chat_is_one_answer(record, monkeypatch):
    """The plan verb, the go's holder and acceptor, whether a start starts the system's sessions, and whether the goal
    is worked in a chat — asked of twins built by the same calls, one carrying an earlier build's record and one not."""
    monkeypatch.setattr(TL._planning, "author", lambda *a, **k: A.render(GOAL, _plan()))
    monkeypatch.setattr(TL, "checks_over_the_base", lambda *a, **k: {})

    def asked(with_record: bool) -> dict:
        e = _engine()
        if with_record:
            old_record(e, record)
        e.performs_in_chat(AGENT.name)
        with _as(AGENT):
            its_own = bool(TL.plan(e, GOAL).get("yours"))
        with _as(STANDING):
            out = TL.auto_decompose(e, plan=written(TL.plan, e, GOAL)["path"])
        assert not out.get("error") and not out.get("refused"), out
        e.wait_idle()
        root = e.graph.get_task(ROOT)
        got = {"the chat's plan is its own": its_own, "holder": str(root.assignee),
               "acceptor": str(e.graph.issuer_of(ROOT)), "the system carries it": e.system_carries_work(),
               "worked in a chat": TL.holds_its_work(e, ROOT)}
        e.stop()
        return got
    assert asked(True) == asked(False) == {"the chat's plan is its own": True, "holder": "exec-1", "acceptor": SYSTEM,
                                           "the system carries it": True, "worked in a chat": False}
