"""A revision installs a packet version (§12.3 Inv-1); it does not move the split, which changes only by a re-admission
(§11.5). A pair onto a child out of the plan stays as the last admission fixed it: the battery reads the active children
alone (§12.6), and R′'s consumption test reads the pair (§12.14). Pruned by the revision, a deadline moved on the parent
read its cancelled child as "mapped to no criterion" — consumed — and refused the reopen the canon admits.

A pair onto a criterion the version removed goes with it: the child left covering nothing is CHECK-1b's dangling cover,
flagged and not refused (§12.10)."""
from datetime import timedelta

import pytest

from gfso.core.types import AgentId, CriterionMapping, CriticVerdict, Signal, SignalData, State, TaskId
from gfso.critic.runner import _already_decided, _criterion_stamps
from tests.support import make_engine, spec, REGISTER_SPLIT


@pytest.fixture
def engine():
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    yield e
    e.stop()


def _send(e, *signals):
    for sd in signals:
        e.send_signal(sd)
        e.wait_idle()


def _pairs(e, tid="root"):
    return {(m.criterion_name, str(m.child_id)) for m in e.graph.get_task(TaskId(tid)).criterion_mappings}


def _checks(e, tid="root"):
    return {c.check_name: c for c in e.get_checks(TaskId(tid))}


def _split_with_one_abandoned(e, *criteria):
    """root over a→rc, b→rd, c→re (as many as `criteria` name); c cancelled and settled ABANDONED."""
    kids = ("a", "b", "c")[:len(criteria)]
    e.assign_task(TaskId("root"), spec("root goal", *criteria), AgentId("pm"))
    e.wait_idle()
    e.decompose_task(TaskId("root"), [(TaskId(k), spec(k, f"{k}c"), AgentId("w")) for k in kids],
                     criterion_mappings=[CriterionMapping(c, TaskId(k)) for c, k in zip(criteria, kids)],
                     register=REGISTER_SPLIT)
    e.wait_idle()
    _send(e, SignalData(signal=Signal.ACCEPT, task_id=TaskId("c"), source=AgentId("w")),
          SignalData(signal=Signal.CANCEL, task_id=TaskId("c"), source=AgentId("pm")),
          SignalData(signal=Signal.CONFIRM_CANCEL, task_id=TaskId("c"), source=AgentId("w")))
    assert e.graph.get_state(TaskId("c")) == State.ABANDONED


def _revise_root(e, new_spec=None, deadline=None):
    root = e.graph.get_task(TaskId("root"))
    e.revise(TaskId("root"), new_spec or root.spec, e.graph.issuer_of(TaskId("root")), deadline=deadline)
    e.wait_idle()
    _send(e, SignalData(signal=Signal.ACCEPT, task_id=TaskId("root"), source=AgentId("pm")))


def test_a_deadline_revision_keeps_the_cancelled_childs_pair_and_consumes_nothing(engine):
    _split_with_one_abandoned(engine, "rc", "rd", "re")
    _revise_root(engine, deadline=engine.graph.get_task(TaskId("root")).deadline + timedelta(days=1))
    assert ("re", "c") in _pairs(engine)
    assert not engine.graph.is_consumed(engine.graph.get_task(TaskId("c")))


def test_the_reopen_the_finality_gate_admits_is_admitted_after_the_revision(engine):
    _split_with_one_abandoned(engine, "rc", "rd", "re")
    _revise_root(engine, deadline=engine.graph.get_task(TaskId("root")).deadline + timedelta(days=1))
    assert engine.reopen_refusal(TaskId("c")) is None
    engine.reopen(TaskId("c"), AgentId("pm"))
    assert engine.graph.get_state(TaskId("c")) == State.OFFERED


def test_check_1_reads_no_cover_off_the_abandoned_child(engine):
    """The kept pair is history, not coverage: CHECK-1 over the active children names `re` uncovered — a hole the
    decomposer fills — and no invalid mapping a re-admission alone could clear."""
    _split_with_one_abandoned(engine, "rc", "rd", "re")
    _revise_root(engine, deadline=engine.graph.get_task(TaskId("root")).deadline + timedelta(days=1))
    c1 = _checks(engine)["CHECK-1:coverage"]
    assert not c1.passed and "uncovered criteria: re" in c1.details and "invalid" not in c1.details
    engine.map_criterion(TaskId("root"), {"a": ["re"]})
    engine.wait_idle()
    assert _checks(engine)["CHECK-1:coverage"].passed


def test_a_revision_removing_a_criterion_flags_its_dangling_cover(engine):
    """`rd` removed: its pair goes with it and b, covering nothing, is CHECK-1b's flag (§12.10) — the revision stands,
    the abandoned child's pair onto a criterion the version keeps stays."""
    _split_with_one_abandoned(engine, "rc", "rd", "re")
    _revise_root(engine, new_spec=spec("root goal", "rc", "re"))
    assert _pairs(engine) == {("rc", "a"), ("re", "c")}
    assert engine.graph.get_state(TaskId("root")) == State.EXECUTING
    checks = _checks(engine)
    assert not checks["CHECK-1b:no_orphan"].passed and "b" in checks["CHECK-1b:no_orphan"].details
    assert "uncovered criteria: re" in checks["CHECK-1:coverage"].details


def test_the_review_reads_no_cover_off_the_abandoned_child(engine):
    """The Level-2 readers read the standing split too: `re` covered by c and d, c cancelled, a deadline revised — the
    criterion's stamp names d alone, so a `sufficient` stamped over c and d is not carried, and the checker's
    projection names `re → d`, never the tombstone (FM-1.a through a kept pair)."""
    engine.assign_task(TaskId("root"), spec("root goal", "rc", "re"), AgentId("pm"))
    engine.wait_idle()
    engine.decompose_task(TaskId("root"), [(TaskId(k), spec(k, f"{k}c"), AgentId("w")) for k in ("a", "c", "d")],
                          criterion_mappings=[CriterionMapping("rc", TaskId("a")), CriterionMapping("re", TaskId("c")),
                                              CriterionMapping("re", TaskId("d"))], register=REGISTER_SPLIT)
    engine.wait_idle()
    root = lambda: engine.graph.get_task(TaskId("root"))
    prior = {"criteria_stamps": _criterion_stamps(engine, root()),
             "criteria_verdicts": [{"criterion": "re", "verdict": CriticVerdict.SUFFICIENT}]}
    _send(engine, SignalData(signal=Signal.ACCEPT, task_id=TaskId("c"), source=AgentId("w")),
          SignalData(signal=Signal.CANCEL, task_id=TaskId("c"), source=AgentId("pm")),
          SignalData(signal=Signal.CONFIRM_CANCEL, task_id=TaskId("c"), source=AgentId("w")))
    _revise_root(engine, deadline=root().deadline + timedelta(days=1))
    assert ("re", "c") in _pairs(engine)
    assert "re" not in _already_decided(prior, root(), engine)
    assert _criterion_stamps(engine, root())["re"][1] == ["d"]
    text = engine.project(TaskId("root"))
    assert "- **re** → d\n" in text, text
