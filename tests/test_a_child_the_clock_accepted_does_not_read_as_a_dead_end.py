"""The frontier's "this wait can never end" guard, at the three edges where it was wrong.

The guard exists because a delivered parent over an ESCALATED child polls for ever: the AND over
the children (Thm 1) can never be satisfied and nothing said so. It was installed asking
`not passed(k) and k.state in TERMINAL_STATES` over `get_children`, and that spelling is wrong in
three directions at once:

* **AUTO_PASS.** `passed` refuses the timeout close, which the canon counts AS acceptance
  (§16.14) and which the PASS gate itself accepts. So a child accepted by the clock was
  reported as "settled WITHOUT passing", and the run was told to FAIL the parent and re-decompose —
  over a graph whose very next PASS the engine accepts. A guard that mints a destructive instruction
  on a healthy graph is worse than the stall it replaced.
* **Tombstones.** `get_children` includes ABANDONED, which has LEFT the decomposition (§15.1 keeps
  it as provenance). One cancelled child turned a live `validate` step into "stuck, FAIL the parent"
  — while an independent verdict was mid-flight.
* **A finished root.** The same strict predicate decided whether a run is COMPLETE, so a root closed
  by the clock was answered `stuck: true`, "the block is structural", with `blocked_by: []` and no
  signal any party could send.

And the guard was asked in an order that let work in flight hide a stranded node — the in-flight
test is a property of Del (`state in (EXECUTING, REWORKING)` and the roster calls the assignee an
executor), not of anything running.

Controls, each breaking one thing: put `passed` back in `_never_passes` and the first two cases go
red; read `get_children` there and the tombstone case does; put `passed` back in
`_frontier_terminal` and the finished-root case does; ask `in_flight_nodes()` before
`stranded_nodes()` and the masking case does.
"""
import pytest

from gfso import tools as T
from gfso.core.types import AgentId, CriterionMapping, DoneReason, State, TaskId
from gfso.engine import Engine
from tests.support import criterion, make_engine, REGISTER, head_step


@pytest.fixture
def engine():
    e = make_engine()
    e.start()
    try:
        yield e
    finally:
        e.stop()


def _split(engine, parent, kids, crit="c"):
    """`parent`'s split admitted whole (§11.5): kid i covers `{crit}{i}`, the register its decomposer's (§9.2)."""
    T.decompose(engine, parent, [{"task_id": k, "spec": {"description": k, "criteria": [criterion("x", "x d")]},
                                  "assignee": "worker", "covers": [f"{crit}{i}"]} for i, k in enumerate(kids)],
                accepted_risks=REGISTER)
    engine.wait_idle()


def _graph(engine, kids=("k1",)):
    """root with `kids` beneath it, each covering one of root's criteria."""
    T.create_task(engine, "root", {"description": "root",
                                   "criteria": [criterion(f"c{i}", f"c{i} d")
                                                for i, _ in enumerate(kids)]}, assignee="boss")
    _split(engine, "root", kids)


def _close(engine, node_id, reason):
    """Put a node into DONE with the given reason, the way its own settlement would."""
    t = engine._graph.get_task(TaskId(node_id))
    t.state, t.done_reason = State.DONE, reason
    engine._graph.save_task(t)


def test_a_child_accepted_by_the_clock_is_not_a_dead_end(engine: Engine):
    _graph(engine)
    _close(engine, "k1", DoneReason.AUTO_PASS)
    engine.wait_idle()

    assert engine.frontier._never_passes(TaskId("root")) == [], \
        "a child the clock accepted still satisfies its parent's AND (§16.14)"
    answer = head_step(engine)
    assert not (answer.get("stuck") and "settled WITHOUT passing" in answer.get("directive", "")), \
        f"the guard fired over an accepted child: {answer.get('directive')}"


def test_an_escalated_child_is_a_wait_on_the_issuer_not_a_dead_end(engine: Engine):
    """ESCALATED stops the parent just as hard, but it is NOT the dead end the guard names.

    ESCALATED left `TERMINAL_STATES`: it is the issuer's waiting state, symmetric to OFFERED, and it
    admits three acts (§12.5) — re-ASSIGN through a revision (including one carrying only
    `max_iterations`), the universal CANCEL that cascades the live subtree, and its own TIMEOUT,
    which closes the task and never drifts to PASS. So `_never_passes` — whose sentence is "this
    child can never satisfy the parent's AND, settle the parent NEGATIVE" — must not claim it: the
    node is one revision away from running, and "settled WITHOUT passing" there prescribed
    FAIL-and-re-decompose over live work.

    What the frontier owes instead is the SOMEONE and his moves. A state whose meaning is "a person
    must decide" that names no act is what sent a measured run to build a second root beside the
    dead one; so the child is still named as a node the graph cannot move past — whether or not
    something else is actionable — and what it `opens_with` is the issuer's three acts,
    `Engine.issuer_moves_on`, not "a terminal node is not reopened and takes no revision".

    CONTROL: put ESCALATED back into `TERMINAL_STATES` and the first assertion goes red; let the
    stranded entry fall back to the re-decompose sentence and the rest does.
    """
    _graph(engine)
    t = engine._graph.get_task(TaskId("k1"))
    t.state, t.done_reason = State.ESCALATED, DoneReason.FAIL
    engine._graph.save_task(t)
    engine.wait_idle()

    assert engine.frontier._never_passes(TaskId("root")) == [], \
        "ESCALATED is a wait on the issuer, not a settlement — it is not a node that can never pass"

    answer = engine.next_steps()
    stranded = {s["task_id"]: s for s in answer.get("stranded") or []}
    assert "k1" in stranded, f"the node the graph cannot move past is not named: {answer}"
    opens = stranded["k1"]["opens_with"]
    assert opens == engine.issuer_moves_on(TaskId("k1")), opens
    assert "is not reopened" not in opens, opens
    for act in ("revise", "max_iterations", "CANCEL"):
        assert act in opens, f"the issuer's act '{act}' is not named: {opens}"


def test_a_cancelled_child_left_the_decomposition_and_does_not_block_it(engine: Engine):
    _graph(engine, kids=("k1", "k2"))
    for node in ("k1", "k2"):
        _close(engine, node, DoneReason.PASS)
    t = engine._graph.get_task(TaskId("k2"))
    t.state, t.done_reason = State.ABANDONED, None
    engine._graph.save_task(t)
    engine.wait_idle()

    assert engine.frontier._never_passes(TaskId("root")) == [], \
        "an ABANDONED tombstone is provenance (§15.1), not an unsatisfied conjunct"


def test_a_root_closed_by_the_clock_is_complete_and_says_how(engine: Engine):
    risks = REGISTER
    T.create_task(engine, "root", {"description": "root",
                                   "criteria": [criterion("c", "c d")],
                                   "accepted_risks": risks}, assignee="boss")
    engine.wait_idle()
    _close(engine, "root", DoneReason.AUTO_PASS)
    engine.wait_idle()

    answer = head_step(engine, TaskId("root"))
    assert answer.get("complete") is True, answer.get("directive")
    assert not answer.get("stuck")
    # …and it does not pass the close off as an earned one.
    assert "root" in (answer.get("auto_accepted") or []) or answer.get("closed_by") or \
        "auto" in repr(answer).lower(), f"the closure's provenance is not reported: {answer}"


def test_work_in_flight_does_not_hide_a_stranded_node(engine: Engine):
    """A node the graph cannot move past must not be masked by work that is running.

    The shape that produced it live: root -> mid -> {g1 PASS, g2 ESCALATED}, with root and mid in
    EXECUTING and the roster calling their assignee an executor. `mid` can never close on its own,
    and the in-flight branch — whose test is `state in (EXECUTING, REWORKING)` plus a roster kind,
    i.e. a property of Del — answered `stuck: false`, "poll again in a minute".

    What changed with §12.5: g2 is no longer a DEAD end but a node waiting for its ISSUER, so
    the right answer is not "stuck" — it is a STEP, on g2, naming the decision he owes. The masking
    is what this test guards, and masking a live decision is the same defect as masking a dead node:
    either way the reader is told to poll while the graph waits on someone."""
    T.create_task(engine, "root", {"description": "root",
                                   "criteria": [criterion("c", "c d")]}, assignee="boss")
    T.decompose(engine, "root", [{"task_id": "mid", "spec": {"description": "mid",
                                  "criteria": [criterion("m0", "m0 d"), criterion("m1", "m1 d")]},
                                  "assignee": "worker", "covers": ["c"]}], accepted_risks=REGISTER)
    _split(engine, "mid", ("g1", "g2"), crit="m")

    _close(engine, "g1", DoneReason.PASS)
    g2 = engine._graph.get_task(TaskId("g2"))
    g2.state, g2.done_reason = State.ESCALATED, DoneReason.FAIL
    engine._graph.save_task(g2)
    for node in ("root", "mid"):
        t = engine._graph.get_task(TaskId(node))
        t.state = State.EXECUTING
        engine._graph.save_task(t)
    engine.workforce.publish_roster({"worker": "llm-executor", "boss": "llm-executor"})
    engine.wait_idle()

    answer = engine.next_steps()
    steps = {s["task_id"]: s for s in (answer.get("steps") or [])}
    assert "g2" in steps, f"the node the graph waits on is not surfaced at all: {answer}"
    assert str(steps["g2"]["action"]) == "revise", steps["g2"]
    # …its issuer, `worker`, a machine on the roster: the decision is named as that role's, made by the system (§10.4)
    assert "worker's, a machine's role" in steps["g2"]["directive"], steps["g2"]
    # …and it is still named among what the graph cannot move past, for a reader scanning that list.
    assert any(x["task_id"] == "g2" for x in (answer.get("stranded") or [])), answer


def test_a_tombstone_does_not_pre_empt_work_in_flight(engine: Engine):
    """Cancellation is an ORDINARY event and must not turn every later poll into "stuck".

    `stranded_nodes()` names ABANDONED nodes too, and asking it before the in-flight branch made a
    single tombstone — a child refused after the goal was revised, which `engine/loop.py`'s own
    comment records happening four at a time — answer `stuck: true` for the rest of the run, with
    the destructive advice to re-decompose around a node somebody had deliberately cancelled, while
    an independent verdict was mid-flight.

    The shape is the live one: one child delivered with a validator already claimed on it (so it offers
    no step and IS in flight), one child passed, one cancelled. Canon v4.1: a cancelled child whose criterion
    nobody else covers is a hole flagged on its decomposer's plan (§12.10) — a step, so the question would not
    arise; the tombstone here left the split by its re-decomposition, which handed its criterion on (§11.5).

    CONTROL: let the pre-emption test read `stranded` instead of `_blocking` and this goes red.
    """
    _graph(engine, kids=("k1", "k2", "k3"))
    T.signal(engine, "root", "ACCEPT", "boss")          # root is at work, so it offers no step
    T.signal(engine, "k1", "ACCEPT", "worker")
    T.signal(engine, "k1", "DELIVER", "worker", result="out")
    engine.wait_idle()
    assert engine._graph.get_task(TaskId("k1")).state is State.VALIDATING
    claim = engine.claims.begin_validation(TaskId("k1"))       # a validator is running on this delivery
    assert claim is not None
    k2 = engine._graph.get_task(TaskId("k2"))
    engine.decompose_task(TaskId("root"), [(k2.id, k2.spec, AgentId("worker"))],      # cancelled, covering nothing now
                          [CriterionMapping(c, TaskId(k)) for c, k in (("c0", "k1"), ("c1", "k2"), ("c2", "k2"))],
                          drops=(TaskId("k3"),))
    T.signal(engine, "k3", "CONFIRM_CANCEL", "worker")
    engine.wait_idle()
    assert engine._graph.get_task(TaskId("k3")).state is State.ABANDONED
    _close(engine, "k2", DoneReason.PASS)
    engine.wait_idle()

    answer = engine.next_steps()
    assert not answer.get("steps"), f"a step exists, so the pre-emption question does not arise: {answer}"
    assert not answer.get("stuck"),         f"a tombstone was read as a node the graph cannot move past: {answer.get('directive')}"
    assert answer.get("in_flight"), f"the validator that IS running was not reported: {answer}"

    # …AND WHEN NOTHING IS IN FLIGHT EITHER, the tombstone still must not be the answer. The first
    # repair put the reading only on the pre-emption test, so `blocked_by` and the directive beside
    # it went on naming the cancelled node and prescribing a re-decomposition around it.
    engine.claims.end_validation(claim)
    quiet = engine.next_steps()
    assert "k3" not in (quiet.get("blocked_by") or []),         f"a tombstone was named as what the graph is blocked by: {quiet}"
    assert "ABANDONED" not in (quiet.get("directive") or ""), quiet.get("directive")
