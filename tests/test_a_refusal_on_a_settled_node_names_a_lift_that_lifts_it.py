"""A re-pin on a settled node is refused only in words naming a move that lifts it (§12.16 (ii)). Two rules bit before the
one that decides: on a CONSUMED node the blind rule (`engine.blind`) refused first, naming «send it again with
derivations» — a move after which R′'s finality gate refuses it anyway (§12.14), and the log carried the wrong reason;
with the project's place down, the derivation could not run and its `PlaceUnavailable` came out bare — «bring the place
back», no move of the writer's, while keeping the pin is one that works."""
import pytest

from gfso import tools as T
from gfso.core.types import AgentId, PlaceUnavailable, State, TaskId, VOLUME
from gfso.derivations import derivation, deriving_at
from gfso.engine.blind import unshown
from gfso.roster import publish_the_workforce
from tests.support import criterion, derivations, make_engine, spec
from tests.test_reopen import _drive_to_done, _parent_child

GONE = "its volume gfso-v is gone: the project's record holds its places there"


def _logged(e, node) -> str:
    return [str(a.error) for a in e.audit_log(TaskId(node)) if a.rejected][-1]


def _place_gone(e):
    e.graph.store_setting(VOLUME + "places", "gfso-v")
    e.stops.probe_the_place_with(lambda p: GONE)


@pytest.fixture
def engine():
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    yield e
    e.stop()


@pytest.mark.parametrize("carries", [False, True], ids=["bare", "with derivations"])
def test_a_consumed_nodes_re_pin_is_refused_by_its_finality(engine, carries):
    _parent_child(engine, deliver_parent=True)
    assert engine.graph.is_consumed(engine.graph.get_task(TaskId("ch")))
    with deriving_at(engine, TaskId("ch"), derivations("c2") if carries else None), \
            pytest.raises(ValueError) as got:
        engine.revise(TaskId("ch"), spec("child goal", "c2"), AgentId("pm"))
    assert "CONSUMED" in str(got.value) and "derivations" not in str(got.value), got.value
    assert "CONSUMED" in _logged(engine, "ch")      # …its named reason, not the guard's generic one
    assert engine.graph.get_state(TaskId("ch")) == State.DONE


def test_a_shut_root_is_refused_before_any_review_holds_it(engine):
    """Its reopens spent under the Level-2 gate: a re-pin goes to no review the finality gate would refuse anyway — refused
    at once, in the gate's own words, on the log, nothing kept."""
    _drive_to_done(engine)
    t = engine.graph.get_task(TaskId("n1"))
    t.reopens = t.max_reopens
    engine.graph.save_task(t)
    engine.graph.store_setting("l2_gate", "1")
    out = T.answering(T.edit_criteria)(engine, "n1", [criterion("c2")], agent="boss")
    assert out.get("refused") and not out.get("held") and "spent" in out["error"], out
    assert "spent" in _logged(engine, "n1")
    assert engine.drafts.pinned(TaskId("n1"), "goal") is None and not engine.open_l2_findings(TaskId("n1"), draft=True)


def test_a_new_pin_over_a_place_down_stops_the_project_and_names_the_pin_kept(engine):
    """ch DONE under a live goal a registered executor holds, the place gone: the issuer's new pin cannot be derived where the
    work runs. The door stops the project for the person, as any place down does, and tells the writer his lifts — keep the
    pin now, or the same act once the place is back, the person's to bring back — and ch stays DONE: an outage is no verdict
    on the act."""
    _parent_child(engine)
    publish_the_workforce(engine, {"pm": {"kind": "llm-executor"}})
    _place_gone(engine)
    with deriving_at(engine, TaskId("ch"), derivations("c2")):
        out = T.answering(T.edit_criteria)(engine, "ch", [criterion("c2")], agent="pm")
    engine.wait_idle()
    assert "keep the pin" in out["error"] and "once the place is back" in out["error"], out
    assert engine.stops.paused(), "no stop for the person"
    assert engine.graph.get_state(TaskId("ch")) == State.DONE


def test_an_internal_writer_still_meets_the_place_down(engine):
    """A planner's landing and the issuer's dispute answer read the outage as an outage, never as a refusal to answer
    otherwise: the engine raises `PlaceUnavailable`, and so does the rule they call directly."""
    _drive_to_done(engine)
    _place_gone(engine)
    with deriving_at(engine, TaskId("n1"), derivations("c2")), pytest.raises(PlaceUnavailable):
        engine.revise(TaskId("n1"), spec("goal", "c2"), AgentId("boss"))
    assert engine.graph.get_state(TaskId("n1")) == State.DONE

    def down():
        raise PlaceUnavailable("box", "down")
    with pytest.raises(PlaceUnavailable):
        unshown(spec("goal").criteria, spec("goal", "c2"), derivation(derivations("c2"), down))
