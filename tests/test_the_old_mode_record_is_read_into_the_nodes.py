"""THE OLD MODE RECORD IS READ INTO THE NODES (docs/notes/MODE_ON_THE_NODE.md step 4; second critic, point 4): what an
earlier build left the project's record to answer — who accepts an AUTO goal, whose hands perform a consented node, and
whether `user` was the person or his agent — becomes the nodes' own, at every start and by a pass over the projects
nobody opens. Once each: a second reading moves nothing, and the person's later act is never undone. The translated
project goes on without the record."""
from __future__ import annotations
from tests.engines import old_record

import json

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso import old_records
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.config import SYSTEM
from gfso.core.graph.model import perform_key, root_issuer_key
from gfso.core.types import AgentId, State, TaskId
from gfso.engine import MODE_RECORD_READ, SYSTEM_PARTY_READ
from gfso.engine.validation import hands_at
from tests.support import REGISTER, criterion, make_engine
from tests.test_the_auto_roots_issuer_is_the_system_party import _opened

ROOT = TaskId("root")
SPEC = {"description": "the goal", "criteria": [criterion("g", "G holds")], "accepted_risks": REGISTER}
KEYS = ("mode", SYSTEM_PARTY_READ, MODE_RECORD_READ)


@pytest.fixture(autouse=True)
def _no_l2(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def _as_an_earlier_build_left_it(e):
    """Its consents with no hands of their own, and neither reading done: its first start by this build is to come."""
    for t in e.graph.all_tasks():
        e._storage.store_setting(perform_key(t.id), "")
    for k in (SYSTEM_PARTY_READ, MODE_RECORD_READ):
        e._storage.store_setting(k, "")
    e.stop()


def _dispatched(storage=None):
    """A SOLO project whose record dispatched the person's agent, `user` then, to exec-1: its goal consented to."""
    e = _opened(storage or make_engine()._storage)
    old_record(e, "solo", hands="exec-1")
    T.create_task(e, "root", SPEC)
    e.wait_idle()
    assert TL.TOOLS["signal"](e, "root", "ACCEPT", "user").get("accepted")
    _as_an_earlier_build_left_it(e)
    return e


def _settings(e) -> dict:
    return {k: e._storage.get_setting(k) for k in (perform_key(ROOT), root_issuer_key(ROOT), f"issuer_moves:{ROOT}")}


def test_a_consent_the_record_dispatched_keeps_its_hands_once_the_record_is_gone():
    e = _dispatched()
    assert hands_at(e.graph, e.graph.get_task(ROOT)) is None, "a record unread decides nothing"
    e = _opened(e._storage)
    assert json.loads(e._storage.get_setting(perform_key(ROOT)))["hands"] == "exec-1"
    e._storage.store_setting("mode", "")
    assert hands_at(e.graph, e.graph.get_task(ROOT)) == "exec-1", "the record gone, the node lost its hands"
    e.stop()


def test_a_second_reading_moves_nothing_and_never_undoes_the_persons_later_act():
    e = _opened(_dispatched()._storage)
    before = _settings(e)
    TL.TOOLS["signal"](e, "root", "ACCEPT", "user")          # …a repeat: nothing new
    e.stop()
    e = _opened(e._storage)
    assert _settings(e) == before
    e._storage.store_setting(perform_key(ROOT), json.dumps({"hands": None, "on": [0, 0]}))   # …his own choice since
    e.stop()
    e = _opened(e._storage)
    assert hands_at(e.graph, e.graph.get_task(ROOT)) is None, "a reading undid the choice made after it"
    e.stop()


def test_the_person_is_asked_once_whose_the_nodes_held_under_his_name_are():
    e = _dispatched()
    said = e.read_the_old_mode_record()
    assert any("held under your name" in x and "root" in x for x in said), said
    assert e.read_the_old_mode_record() == [], "asked again"


def test_a_project_with_no_record_reads_nothing():
    e = _opened(make_engine()._storage)
    T.create_task(e, "root", SPEC)
    e.wait_idle()
    _as_an_earlier_build_left_it(e)
    e = _opened(e._storage)
    assert e._storage.get_setting(perform_key(ROOT)) in (None, "")
    e.stop()


def _a_closed_auto_project(path):
    """An AUTO project an earlier build wrote to `path` and nobody opened since: its root's issuer the person's name."""
    storage = SqliteStorage(str(path))
    e = make_engine(storage)
    e.start()
    old_record(e, "auto")
    e._storage.store_setting(root_issuer_key(ROOT), "user")
    e.assign_task(ROOT, T._spec_from(SPEC), AgentId("exec-1"))
    e.wait_idle()
    for k in (SYSTEM_PARTY_READ, MODE_RECORD_READ):
        e._storage.store_setting(k, "")
    e.stop()
    storage.close()


def test_the_pass_reads_every_closed_project_keeps_a_copy_and_scans_to_none_left(tmp_path):
    _a_closed_auto_project(tmp_path / "p.db")
    _a_closed_auto_project(tmp_path / "q.db")
    (tmp_path / "notes.db").write_bytes(b"not a graph")
    assert [old_records.pending(f) for f in sorted(tmp_path.glob("*.db"))] == [False, True, True]
    out = old_records.read_them(tmp_path)
    assert sorted(out) == ["p.db", "q.db"] and all(isinstance(v, list) for v in out.values()), out
    assert not any(old_records.pending(f) for f in tmp_path.glob("*.db")), "the scan is not at zero"
    assert (tmp_path / f"p.db{old_records.BEFORE}").exists()
    before = SqliteStorage(str(tmp_path / f"p.db{old_records.BEFORE}"))
    assert before.get_setting(root_issuer_key(ROOT)) == "user", "the copy is not the file as it was"
    before.close()
    storage = SqliteStorage(str(tmp_path / "p.db"))
    assert storage.get_setting(root_issuer_key(ROOT)) == SYSTEM
    assert any("issuer is system" in r["message"] for r in storage.get_pipeline()), "nothing on its log"
    storage.close()
    assert old_records.read_them(tmp_path) == {}, "a second pass moved something"


def test_a_translated_auto_project_goes_on_without_its_record(tmp_path):
    _a_closed_auto_project(tmp_path / "p.db")
    old_records.read_them(tmp_path)
    storage = SqliteStorage(str(tmp_path / "p.db"))
    storage.store_setting("mode", "")
    e = make_engine(storage)
    assert str(e.graph.issuer_of(ROOT)) == SYSTEM, "who accepts the goal went with the record"
    storage.close()


def test_a_dispatched_record_hands_its_hands_to_every_live_node_of_the_standing_agent_and_no_ended_one():
    """The reading carries the record's hands onto what it still decided: each live node the standing agent holds,
    consented or not; a node already ended is left as it closed."""
    e = _opened(make_engine()._storage)
    old_record(e, "solo", hands="exec-1")
    T.create_task(e, "root", SPEC)
    T.TOOLS["decompose"](e, "root", [{"task_id": "root.a", "covers": [SPEC["criteria"][0]["name"]], "spec": {
        "description": "a part", "criteria": [criterion("a", "A holds")]}}], accepted_risks=REGISTER)
    e.wait_idle()
    ended = e.graph.get_task(TaskId("root.a"))
    ended.state = State.ABANDONED                 # …as an earlier build closed it
    e.graph.save_task(ended)
    _as_an_earlier_build_left_it(e)
    e = _opened(e._storage)
    assert hands_at(e.graph, e.graph.get_task(ROOT)) == "exec-1", "a live node not yet consented to"
    assert not e._storage.get_setting(perform_key(TaskId("root.a"))), "an ended node"
