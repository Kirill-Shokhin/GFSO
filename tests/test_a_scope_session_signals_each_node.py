"""A session that carries several nodes signals on each, naming it, and reads the answer in its turn; its round ends once
every one has moved, each DELIVER recording the tree as it stood at that call (§11.3), and the deliveries of one tree are
one validation, one of another tree its own (the author: «любой исполнитель должен сам уметь понимать сдал он в систему
или нет»; §10.3, §11.2, §12.16 ii).

CONTROLS: `_not_so` without its names, its parts or its blockers → that case; `over` ending at the first move → the second
is not served; the place committed once for the scope → the first delivery carries the later file; one pass over all
trees (`validate_scope`) → a validator reads what its delivery did not hold; `held` for one node → the other settles; the ⊥ of
one tree's pass not told (`lost`) → it is asked without end."""
from __future__ import annotations

from pathlib import Path

import pytest

import gfso.reports as R
import gfso.sessions as S
import gfso.tools as T
import gfso.validate as VAL
from gfso.core.types import State, TaskId
from gfso.engine import unread as U
from gfso.packets import HELD, scope_packet
from tests.cli_stand import git, moves, ran, recorded, stand  # noqa: F401 — a fixture
from tests.test_a_move_waits_for_its_sessions_end import COMMANDS, _late
from tests.test_one_session_carries_a_scope import _NODES, _entries, _fenced, _project, _states, _Validator
from tests.test_a_provider_runs_every_role_through_its_wire import provider, wire_server, _no_waits  # noqa: F401

ROOT = TaskId("root")


def _deliver(t) -> dict:
    return {"signal": "DELIVER", "task_id": t, "result": f"{t}: written and checked", "self_validation": "PASS", "build": ""}


def _taken(tmp_path):
    e, agents = _project(tmp_path)
    for t in _NODES:
        assert T.signal(e, t, "ACCEPT", "exec-1")["accepted"]
    return e, agents


def _session(e, agents, stand_, script):
    llm, started, state = stand_
    state["script"] = script
    return S.run_scope_executor(e, ROOT, "exec-1", agents, _llm=llm), started


def _each_from_its_tree(cli):
    """a and b from one tree, the whole from another."""
    (cli.cwd / "parts.txt").write_text("A B\n")
    for t in ("root.a", "root.b"):
        out = yield from cli.call(_deliver(t))
        assert out["accepted"] is True, out
    (cli.cwd / "whole.txt").write_text("W\n")
    out = yield from cli.call(_deliver("root"))
    assert out["accepted"] is True, out
    yield from cli.result("done")


def test_each_delivery_is_the_tree_as_it_stood_at_its_call(tmp_path, stand):
    e, agents = _taken(tmp_path)
    out, started = _session(e, agents, stand, _each_from_its_tree)
    assert out["status"] == "delivered" and len(started) == 1 and not U.marks(e.graph)
    a, b, w = (moves(e, t)[0] for t in ("root.a", "root.b", "root"))
    assert a.artifact == b.artifact != w.artifact
    held = lambda x: set(git(started[0].cwd, "ls-tree", "--name-only", x.commit).split())
    assert "parts.txt" in held(a) and "whole.txt" not in held(a) and "whole.txt" in held(w)
    assert _states(e) == {t: "VALIDATING" for t in _NODES}, "no self-check settles a node of a scope"
    e.stop()


class _Reads(_Validator):
    """A validator noting which files stood where it ran; `silent`: its text decides nothing while that file is there."""
    def __init__(self, e, silent=None):
        super().__init__(e)
        self.saw, self.silent = [], silent

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        self.packets.append(user)
        self.calls.append({"duration_ms": 1, "output_tokens": 1})
        nodes = [t for t in _NODES if f"## Node `{t}`" in user]
        there = {p.name for p in Path(cwd).iterdir()}
        self.saw.append((nodes, "whole.txt" in there))
        if self.silent in nodes:
            return "I could not say."
        return _fenced({"verdict": "PASS", "failed_criteria": [], "per_criterion": [
            x for t in nodes for x in _entries(self._e, self._e.graph.get_task(TaskId(t)))]})


def test_deliveries_of_one_tree_are_one_validation_and_another_tree_its_own(tmp_path, stand):
    e, agents = _taken(tmp_path)
    _session(e, agents, stand, _each_from_its_tree)
    v = _Reads(e)
    out = VAL.validate_scope(e, "root", str(tmp_path), validator="val-1", _llm=v)
    assert sorted(v.saw) == [(["root"], True), (["root.a", "root.b"], False)], v.saw
    assert {t: x["verdict"] for t, x in out["verdicts"].items()} == {t: "PASS" for t in _NODES}, out
    assert not e.claims._val_inflight
    e.stop()


def test_a_scope_of_one_tree_is_one_validation(tmp_path, stand):
    def script(cli):
        (cli.cwd / "all.txt").write_text("A\n")
        for t in ("root.a", "root.b", "root"):
            yield from cli.call(_deliver(t))
        yield from cli.result("done")
    e, agents = _taken(tmp_path)
    _session(e, agents, stand, script)
    v = _Reads(e)
    assert VAL.auto_validate_scope(e, ROOT, agents, _llm=v) == "pass" and len(v.saw) == 1
    e.stop()


def test_a_tree_whose_pass_decides_nothing_is_asked_once_more_and_no_further(tmp_path, stand):
    e, agents = _taken(tmp_path)
    _session(e, agents, stand, _each_from_its_tree)
    v = _Reads(e, silent="root")
    said = [VAL.auto_validate_scope(e, ROOT, agents, _llm=v) for _ in range(4)]
    assert sum("root" in n for n, _ in v.saw) == 2 and sum("root.a" in n for n, _ in v.saw) == 1, (v.saw, said)
    assert said[-1] == VAL.BOTTOM and e.graph.get_state(ROOT) == State.VALIDATING, said
    assert {e.graph.get_state(TaskId(t)) for t in ("root.a", "root.b")} == {State.DONE}
    e.stop()


def test_a_whole_waits_for_its_parts_in_the_call(tmp_path, stand):
    def script(cli):
        (cli.cwd / "f.txt").write_text("f\n")
        out = yield from cli.call(_deliver("root"))
        assert not out["accepted"] and "root.a, root.b" in out["error"], out
        yield from cli.call(_deliver("root.a"))
        out = yield from cli.call(_deliver("root"))
        assert not out["accepted"] and "root.b" in out["error"] and "root.a" not in out["error"], out
        yield from cli.call(_deliver("root.b"))
        out = yield from cli.call(_deliver("root"))
        assert out["accepted"], out
        yield from cli.result("done")
    e, agents = _taken(tmp_path)
    _session(e, agents, stand, script)
    assert _states(e) == {t: "VALIDATING" for t in _NODES}
    e.stop()


@pytest.mark.parametrize("names", ["no node", "another project's", "one already delivered earlier"])
def test_it_moves_only_the_nodes_that_are_its_own(tmp_path, stand, names):
    e, agents = _taken(tmp_path)
    if names == "one already delivered earlier":
        assert T.signal(e, "root.a", "DELIVER", "exec-1", result="earlier", self_validation="PASS")["accepted"]
    call = {**_deliver("root.a"), "task_id": "other"} if names == "another project's" else _deliver("root.a")
    if names == "no node":
        del call["task_id"]

    def script(cli):
        out = yield from cli.call(call)
        assert not out["accepted"] and "`task_id` names one of this session's nodes" in out["error"], out
        yield from cli.result("done")
    n = len(moves(e, "root.a"))
    out, _ = _session(e, agents, stand, script)
    assert out["status"] == "unmoved" and len(moves(e, "root.a")) == n
    e.stop()


@pytest.mark.parametrize("field", ["blocker_task_id", "blocker_task_ids"])
def test_a_block_naming_its_own_scope_is_refused_and_one_outside_it_lands(tmp_path, stand, field):
    def script(cli):
        ids = lambda *x: list(x) if field.endswith("s") else x[0]
        out = yield from cli.call({"signal": "BLOCK", "task_id": "root.b", "reason": "needs a", field: ids("root.a")})
        assert not out["accepted"] and "no blocker" in out["error"] and "root.a" in out["error"], out
        out = yield from cli.call({"signal": "BLOCK", "task_id": "root.b", "reason": "the vendor is down"})
        assert out["accepted"], out
        out = yield from cli.call({"signal": "CHALLENGE", "task_id": "root.a", "reason": "a_ok cannot hold"})
        assert out["accepted"], out
        yield from cli.result("the whole is left")
    e, agents = _taken(tmp_path)
    out, _ = _session(e, agents, stand, script)
    assert _states(e) == {"root": "EXECUTING", "root.a": "CHALLENGED", "root.b": "BLOCKED"} and out["status"] == "challenge"
    assert not [x for x in e.get_dependencies() if x.discovered]
    e.stop()


def test_the_round_ends_once_every_node_has_moved_or_was_revised(tmp_path):
    e, agents = _taken(tmp_path)
    places = [R.SessionPlace(e, t, "exec-1", None, S.generation_of_task(e.graph.get_task(TaskId(t)))) for t in _NODES]
    calls = R.SessionCalls(*places, node=ROOT, inside=_NODES)
    for t in ("root.a", "root.b"):
        assert not calls.over() and calls("signal", {**_deliver(t)})["accepted"]
    assert not calls.over() and set(calls.moved) == {"root.a", "root.b"}
    e.revise(ROOT, e.graph.get_task(ROOT).spec, e.graph.issuer_of(ROOT))
    e.wait_idle()
    assert calls.over() and not calls("signal", _deliver("root"))["accepted"]
    R.RUNNING.discard(calls.session["session"])
    e.stop()


def test_no_move_of_a_session_whose_stream_is_not_its_own_settles(tmp_path, stand, monkeypatch):
    recorded(monkeypatch, _late(COMMANDS))

    def script(cli):
        yield from ran(cli)
        for t in ("root.a", "root.b", "root"):
            out = yield from cli.call(_deliver(t))
            assert out["accepted"], out
        yield from cli.result("done")
    e, agents = _taken(tmp_path)
    out, _ = _session(e, agents, stand, script)
    assert "untrusted" in out and set(U.marks(e.graph)) == set(_NODES)
    assert all(f"{t}: DELIVER" in e.stops.paused()["why"] for t in _NODES)
    assert all(U.blocker(e.graph, TaskId(t))["ended"] for t in _NODES)
    e.stop()


def test_a_fault_of_the_systems_leaves_every_move_of_it_held(tmp_path, stand, monkeypatch):
    e, agents = _taken(tmp_path)
    monkeypatch.setattr(S, "_by_the_log", lambda *a: (_ for _ in ()).throw(RuntimeError("the log is unreadable")))
    with pytest.raises(RuntimeError):
        _session(e, agents, stand, _each_from_its_tree)
    assert set(U.marks(e.graph)) == set(_NODES) and all(r["ended"] for r in U.marks(e.graph).values())
    e.stop()


def test_a_refused_delivery_is_its_calls_answer_and_its_issuers_record_not_the_next_packets(tmp_path, stand):
    read = []

    def script(cli):
        yield from cli.call(_deliver("root.a"))
        read.append((yield from cli.call(_deliver("root"))))
        yield from cli.result("enough")
    e, agents = _taken(tmp_path)
    (tmp_path / "x").write_text("x")
    _session(e, agents, stand, script)

    assert read[0]["accepted"] is False and "root.b" in read[0]["error"], read
    assert any(str(r.get("message")).startswith(f"root: {HELD}") and "root.b" in str(r.get("message"))
               for r in e.pipeline_log()), "the refusal is on the record, for its issuer"
    packet = scope_packet(e, e.graph.get_task(ROOT), S.scope_order(e, e.scope_members(ROOT)), None)
    assert "NOT handed in" not in packet and read[0]["error"] not in packet, packet
    e.stop()


def test_a_tool_loops_scope_session_does_the_same(tmp_path, wire_server):
    url, script, seen = wire_server
    e, agents = _taken(tmp_path)
    script += [{"tools": [("Write", {"file_path": "f.txt", "content": "F"}), ("signal", _deliver("root.a"))]},
               {"tools": [("signal", _deliver("root.b")), ("signal", _deliver("root"))]}]
    out = S.run_scope_executor(e, ROOT, "exec-1", agents, _llm=provider(url))
    assert out["status"] == "delivered" and len(seen) == 2 and _states(e) == {t: "VALIDATING" for t in _NODES}
    e.stop()


def test_only_a_scopes_tool_names_a_node():
    own = lambda named: next(t for t in R.tools_of(R.MOVES, named) if t["name"] == "signal")["inputSchema"]
    assert "task_id" in own(True)["required"] and "task_id" not in own(False)["properties"]
