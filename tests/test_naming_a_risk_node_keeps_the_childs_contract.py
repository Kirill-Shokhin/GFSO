"""Which child of a split mitigates which risk component (STD-3, §9.4) is the split's claim, its decomposer's, as a
criterion's mapping is — and it rode the child's packet (`Spec.covers_risks`). So a re-admission naming a child already
at work as a component's risk node rewrote that child's contract: re-OFFERED, its consent voided, by an act that
changes only the split (§11.5; §12.10, Inv-1: a child's packet changes only by its issuer's re-ASSIGN, re-consented).
The pairs now stand on the split beside its criterion mappings (`Task.risk_mappings`), and CHECK-5 reads them; a
child's `covers_risks`, where an act gives it, is that child's whole set, so a claim is taken back as it was made.

CONTROLS (each broken once, each went red):
- (a) admission: re-issue a child named unchanged (`named_unchanged` → False), what a claim on the packet forced —
  the child leaves EXECUTING, its revisions move.
- (a)/(b) admission: store the node's pairs as they stood (`risk_mappings=node.risk_mappings`) — the battery read the
  split as it will stand, so the act passes, and the split holds no pair.
- (a)/(b)/(d) CHECK-5: read only the accepted entries (`covered = accepted`) — K uncovered.
- (b) the `decompose` door: drop its `covers_risks` sugar (`risks = {}`) — the first admission is refused for K.
- (c) CHECK-5: count every pair whatever its child (drop `if str(m.child_id) in ids`) — the component covered by a
  pair onto a child out of the split passes.
- (d) the store: skip `_risk_nodes_to_the_split` at open — the old spec's claim is lost, the parent holds no pair.
- (e) the store: run `_seams_to_edges` before it — the spec carrying a bare `dep__` entry is rewritten first, its claim
  dropped unread.
- (f) the store: convert a claim whose parent row is missing — the claim leaves the spec and lands nowhere.
- (g) admission: add a child's named set to its standing pairs instead of replacing them — `[]` takes nothing back.
"""
import json
import sqlite3

import pytest

from gfso import tools as T
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.handlers.structural import check_risk_nodes
from gfso.core.types import (AgentId, Criteria, CriterionMapping, Register, RiskMapping, Signal, SignalData, State,
                             Task, TaskId)
from gfso.engine import AdmissionRefused
from tests.support import REGISTER, REGISTER_ITEMS, criterion, make_engine, spec

ROOT, KID = TaskId("root"), TaskId("kid")


def _split_at_work():
    """root split into one child, the child ACCEPTed and EXECUTING — the probe's setup (audit K9)."""
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    e.assign_task(ROOT, spec("goal", "c1"), AgentId("user")); e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=ROOT, source=AgentId("user"))); e.wait_idle()
    e.decompose_task(ROOT, [(KID, spec("part", "k1"), AgentId("bob"))], [CriterionMapping("c1", KID)],
                     register=Register(REGISTER_ITEMS)); e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=KID, source=AgentId("bob"))); e.wait_idle()
    assert e.graph.get_state(KID) == State.EXECUTING
    return e


def _check5(e):
    return check_risk_nodes(e.graph.get_task(ROOT), e.graph.get_active_children(ROOT))


def _door_split(e, kids: dict):
    """root split through the `decompose` door into `kids` (id → the components it claims), register naming K."""
    e.record_root_issuer(ROOT, AgentId("user"))
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g", "G")]}, assignee="exec-1")
    out = T.decompose(e, "root", [{"task_id": k, "assignee": "exec-2", "covers": ["g"], "spec": {
        "description": f"part {k}", "criteria": [criterion(f"{k}k", "K holds")], "covers_risks": r}}
        for k, r in kids.items()], accepted_risks=REGISTER, risk_components=["K"])
    e.wait_idle()
    assert not any("error" in o for o in out), out


def test_naming_a_child_at_work_as_a_risk_node_leaves_its_contract_and_its_work():
    e = _split_at_work()
    try:
        was = e.graph.get_task(KID)
        e.decompose_task(ROOT, [(KID, was.spec, AgentId("bob"))], None, register=Register(REGISTER_ITEMS, ("K",)),
                         covers_risks={"kid": ["K"]}); e.wait_idle()
        now = e.graph.get_task(KID)
        assert (now.state, now.revisions, now.spec) == (State.EXECUTING, was.revisions, was.spec), (now.state,
                                                                                                    now.revisions)
        assert e.graph.get_task(ROOT).risk_mappings == (RiskMapping("K", KID),)
        assert _check5(e).passed, _check5(e).details
    finally:
        e.stop()


def test_a_new_child_named_a_risk_node_at_its_first_admission_covers_the_component():
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    try:
        _door_split(e, {"m": ["K"]})
        assert e.graph.get_task(ROOT).risk_mappings == (RiskMapping("K", TaskId("m")),)
        assert T.get_task(e, "root")["risk_mappings"] == [{"component": "K", "child_id": "m"}]
        assert _check5(e).passed, _check5(e).details
    finally:
        e.stop()


def test_a_component_nothing_covers_is_still_refused():
    e = _split_at_work()
    try:
        was = e.graph.get_task(KID)
        with pytest.raises(AdmissionRefused, match="CHECK-5"):
            e.decompose_task(ROOT, [(KID, was.spec, AgentId("bob"))], None,
                             register=Register(REGISTER_ITEMS, ("K",)))
        # …and a pair onto a child out of the split covers nothing
        gone = Task(id=TaskId("gone"), spec=was.spec, parent_id=ROOT)
        node = e.graph.get_task(ROOT)
        node.register, node.risk_mappings = Register(REGISTER_ITEMS, ("K",)), (RiskMapping("K", gone.id),)
        assert not check_risk_nodes(node, e.graph.get_active_children(ROOT)).passed
        assert e.graph.get_task(KID).revisions == was.revisions
    finally:
        e.stop()


def test_a_claim_is_taken_back_by_naming_the_child_with_none():
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    try:
        _door_split(e, {"a": ["K"], "b": ["K"]})
        for k in ("a", "b"):
            assert "error" not in T.signal(e, k, "ACCEPT", "exec-2")
        e.wait_idle()
        was = {k: e.graph.get_task(TaskId(k)).revisions for k in ("a", "b")}
        assert "error" not in str(T.decompose(e, "root", [{"task_id": "a", "assignee": "exec-2",
                                                           "spec": {"covers_risks": []}}]))
        e.wait_idle()
        assert e.graph.get_task(ROOT).risk_mappings == (RiskMapping("K", TaskId("b")),)
        assert e.graph.get_state(TaskId("a")) == State.EXECUTING
        with pytest.raises(AdmissionRefused, match="CHECK-5"):
            T.decompose(e, "root", [{"task_id": "b", "assignee": "exec-2", "spec": {"covers_risks": []}}])
        assert e.graph.get_task(ROOT).risk_mappings == (RiskMapping("K", TaskId("b")),)
        assert {k: (e.graph.get_state(TaskId(k)), e.graph.get_task(TaskId(k)).revisions) for k in ("a", "b")} == {
            k: (State.EXECUTING, was[k]) for k in ("a", "b")}
    finally:
        e.stop()


def _old_store(path: str, kid: Task, extra: dict) -> None:
    """A store as an engine before the split's pairs wrote it: the claim in `kid`'s spec, no column for the pairs."""
    s = SqliteStorage(path)
    s.save_task(Task(id=ROOT, spec=spec("goal", "c1"), register=Register(REGISTER_ITEMS, ("K",)),
                     criterion_mappings=(CriterionMapping("c1", KID),)))
    s.save_task(kid)
    s.close()
    c = sqlite3.connect(path)
    raw = json.loads(c.execute("SELECT spec_json FROM tasks WHERE id = 'kid'").fetchone()[0])
    c.execute("UPDATE tasks SET spec_json = ? WHERE id = 'kid'", (json.dumps({**raw, **extra}),))
    c.execute("ALTER TABLE tasks DROP COLUMN risk_mappings_json")
    c.commit(); c.close()


def _stored(path: str):
    """(the kid's spec JSON, the migration's log lines) as the store holds them."""
    c = sqlite3.connect(path)
    try:
        return (json.loads(c.execute("SELECT spec_json FROM tasks WHERE id = 'kid'").fetchone()[0]),
                [m for (m,) in c.execute("SELECT message FROM pipeline_log WHERE source = 'migration'")])
    finally:
        c.close()


def test_a_stored_spec_carrying_the_old_field_is_read_into_its_parents_pairs(tmp_path):
    path = str(tmp_path / "g.db")
    _old_store(path, Task(id=KID, spec=spec("part", "k1"), parent_id=ROOT, assignee=AgentId("bob")),
               {"covers_risks": ["K"]})
    s = SqliteStorage(path)
    root, kid = s.get_task(ROOT), s.get_task(KID)
    assert root.risk_mappings == (RiskMapping("K", KID),)
    assert check_risk_nodes(root, [kid]).passed
    s.close()
    raw, notes = _stored(path)
    assert "covers_risks" not in raw and any("risk node for K" in m for m in notes), notes
    assert SqliteStorage(path).get_task(ROOT).risk_mappings == (RiskMapping("K", KID),), "a second open adds nothing"


def test_a_claim_beside_a_bare_dep_entry_is_read_before_that_entry_moves(tmp_path):
    path = str(tmp_path / "g.db")
    seam = Criteria("dep__root.prod", "the producer's output", depends_on=TaskId("root.prod"))
    kid = spec("part", "k1")
    _old_store(path, Task(id=KID, spec=type(kid)(kid.description, kid.criteria + (seam,), kid.accepted_risks),
                          parent_id=ROOT, assignee=AgentId("bob")), {"covers_risks": ["K"]})
    s = SqliteStorage(path)
    assert s.get_task(ROOT).risk_mappings == (RiskMapping("K", KID),)
    assert "dep__root.prod" not in {c.name for c in s.get_task(KID).spec.criteria}, "the seam migration ran too"
    s.close()


@pytest.mark.parametrize("parent", ["ghost", None])
def test_a_claim_whose_parent_row_is_missing_stays_on_its_spec(tmp_path, parent):
    path = str(tmp_path / "g.db")
    _old_store(path, Task(id=KID, spec=spec("part", "k1"), parent_id=TaskId(parent) if parent else None,
                          assignee=AgentId("bob")), {"covers_risks": ["K"]})
    s = SqliteStorage(path)
    assert all(not t.risk_mappings for t in s.get_all_tasks())
    s.close()
    raw, notes = _stored(path)
    assert raw["covers_risks"] == ["K"]
    assert any("stays on its spec" in m for m in notes) and not any("now the split's own" in m for m in notes), notes
