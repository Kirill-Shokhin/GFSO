"""A settled node crosses R′'s edge whether or not the place its project's volumes stand in answers (§12.14). The engine
refused the reopen while the place was down, naming «bring the place back» as the lift — no move of the issuer's, so the
refusal was outside what §12.16 (ii) admits («where the sender can lift the refusal in time by his own admissible,
truthful, work-keeping moves»). Admitted, the reopen is a re-ASSIGN: the old verdict stays on the log (Thm 11), the place
down is the project's stop, and the stop holds the clocks, so the reopened node waits there until the place answers. A
volume gone never answers: the stop's words then say where the landed work is (`Volume.require`)."""
import json
import time

import pytest

import gfso.adapters.execution as X
from gfso import tools as T
from gfso.core.types import AgentId, CriterionMapping, Mode, PlaceUnavailable, Signal, State, TaskId, VOLUME
from tests.support import REGISTER_SPLIT, criterion, make_engine, spec
from tests.test_reopen import _drive_to_done, _parent_child

GONE = "its volume gfso-v is gone: the project's record holds its places there"
VERBS = {
    "reopen": lambda e: T.reopen(e, "n1", "boss"),
    # …its own criterion reworded: a new pin on the delivered n1 is shown by a derivation run in the project's place, gone
    "edit_criteria": lambda e: T.edit_criteria(e, "n1", [criterion("c1", "a reworded check")], agent="boss"),
    "reassign": lambda e: T.reassign(e, "n1", "w2"),
    "signal ASSIGN": lambda e: T.signal(e, "n1", "ASSIGN", "boss"),
}


def _place_gone(e):
    e.graph.store_setting(VOLUME + "places", "gfso-v")
    e.stops.probe_the_place_with(lambda p: GONE)


@pytest.fixture
def engine():
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    yield e
    e.stop()


@pytest.mark.parametrize("verb", VERBS)
def test_every_verb_reopens_over_a_place_gone(engine, verb):
    before = _drive_to_done(engine).reopens
    _place_gone(engine)
    out = VERBS[verb](engine) or {}
    engine.wait_idle()
    after = engine.graph.get_task(TaskId("n1"))
    assert "error" not in out, out
    assert after.state != State.DONE and after.reopens == before + 1, (after.state, after.reopens)


def test_a_re_admission_reissues_a_settled_child_over_a_place_gone(engine):
    _parent_child(engine)
    _place_gone(engine)
    assert engine.refusal_for(TaskId("ch"), Signal.ASSIGN) is None
    engine.decompose_task(TaskId("root"), [(TaskId("ch"), spec("child goal, changed", "cc"), AgentId("w"))],
                          criterion_mappings=[CriterionMapping("rc", TaskId("ch"))], register=REGISTER_SPLIT)
    engine.wait_idle()
    assert engine.graph.get_state(TaskId("ch")) != State.DONE


def test_an_edge_shut_for_good_names_its_own_gate(engine):
    """Reopens spent: its own gate's words, not the place's."""
    _drive_to_done(engine)
    t = engine.graph.get_task(TaskId("n1"))
    t.reopens = t.max_reopens
    engine.graph.save_task(t)
    _place_gone(engine)
    assert "spent" in engine.reopen_refusal(TaskId("n1"))


def test_the_place_down_stop_holds_the_reopened_nodes_clock():
    """What made the refusal look needed — a reopen spent while nothing could work it — is the stop's to hold: where the
    system carries the work (the only place a volume's place is worked), no bound fires under a place-down stop, so the
    reopened node waits in OFFERED until the place answers."""
    e = make_engine(llm=None, check_interval=0.05)
    e.start()
    try:
        e.set_settings({"bounds": json.dumps({"OFFERED": 0.3})}, AgentId("user"))
        _drive_to_done(e)
        e.set_mode(Mode.AUTO, None, AgentId("user"))
        assert e.system_carries_work()
        _place_gone(e)
        e.stops.stop_for_the_place("gfso-v", GONE)
        assert "error" not in (T.reopen(e, "n1", "boss") or {})
        time.sleep(1.2)
        assert e.graph.get_state(TaskId("n1")) == State.OFFERED, "a bound fired under the place-down stop"
    finally:
        e.stop()


def test_a_volume_gone_says_where_the_landed_work_is(tmp_path, monkeypatch):
    """The refusal carried the one pointer a gone volume leaves — the work that landed and the goal taken up anew; the
    refusal is gone, the pointer is the place's own words, read wherever the stop is said."""
    v = X.Volume("gfso-p", "box", tmp_path / "own", tmp_path / "base", "proj")
    v.record = ({VOLUME + "places": v.name}.get, lambda *a: None)
    monkeypatch.setattr(X.Volume, "_labels", staticmethod(lambda name: None))
    with pytest.raises(PlaceUnavailable) as got:
        v.require([f"--mount=type=volume,src={v.name},dst=/p"])
    assert "is gone" in got.value.why and "`gfso/proj/accepted`" in got.value.why and "new goal" in got.value.why
