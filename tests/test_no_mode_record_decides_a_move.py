"""NO MODE RECORD DECIDES A MOVE (docs/notes/MODE_ON_THE_NODE.md steps 8, 7, 6): the engine's own readings that decide
the system's moves — who makes an issuer's or a split's move unasked (`issuer.system_mover`), whether the clock holds
(`time_holds`), whether the person's word stands beside a move (`guards_his_word`, `validation.persons_node`), who signs
a verdict (`holder_signs`), whether the validator observes a delivery (`observed_here`), who a node's lock is on
(`mode_holder`), who a new part goes to (`Engine.del_for`) and which parts a machine's PASS closes a whole without
(`parts_outside_the_delivery`) — read the same in a graph with the project's old record and without it.

A census beside the twin test of the verbs (`test_one_call_one_answer_with_or_without_the_mode_record`): a verb's answer
can agree while a reading under it parts — a reading's difference shows only where some call reaches it in some state.
CONTROL: put back any of those readings' mode reads (the no-record gate of `system_mover`, AUTO in `time_holds`, the
record in `guards_his_word` or `persons_node`, the record in `del_at` or `parts_outside_the_delivery`) and a test here
goes red.

NOT YET (the note's step 10, read off the record still): whether the system's planner writes a plan (`holds_its_work` →
`Engine.mode_at` → `project_mode`, read by `plan` and around the go), the in-chat scope readings (`scope_at`,
`mode_scopes`, `mode_at`, none under a record; `del_for` reads `scope_at` first), the person's words gate
(`persons_words`, `project_mode(Engine.graph) is None`), the empty graph's directive and the page's opening (`frontier`,
`tools_llm._shown`), the project list's `starts_sessions` and the goal's own default holder under AUTO."""
from __future__ import annotations
from gfso.engine.validation import project_mode

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso import issuer as I
from gfso.config import CALLER, PERSON, STANDING, SYSTEM
from gfso.core.graph.model import time_holds
from gfso.core.types import State, TaskId
from gfso.engine.validation import persons_node
from tests.support import REGISTER, criterion, instrument_passes, make_engine
from tests.test_a_mode_holds_on_a_subtree import _as
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from tests.engines import _engine

#: each record with the goal its go shapes — the twin test's, and the person's own goal held by himself
SHAPES = {"solo": {"assignee": "engineering", "executor": "engineering", "issuer": PERSON},
          "semi": {"assignee": "engineering", "executor": "exec-1", "issuer": PERSON},
          "auto": {"assignee": "exec-1", "executor": "exec-2", "issuer": SYSTEM},
          "own": {"assignee": PERSON, "executor": PERSON}}
QUESTIONS = ("escalation", "dispute", "repair", "unread", "block")


class _Roster:
    """The dispatcher's registry as `system_mover` reads it: the project's executors."""
    def get(self, name):
        return {"kind": "llm-executor"} if name in ("exec-1", "exec-2") else None


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a model was asked")
    monkeypatch.setattr(TL._planning, "author", refuse)
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: type("NoModel", (), {"calls": []})())


def _twins(shape):
    """The graph the shape's go builds under its record (SOLO for the person's own goal), twice; the second without it."""
    out = []
    for _ in range(2):
        e = _engine("solo" if shape == "own" else shape)
        with _as(STANDING):
            got = TL.TOOLS["auto_decompose"](e, GOAL, spec=_plan(), **SHAPES[shape])
        assert not got.get("error") and not got.get("refused"), got
        e.wait_idle()
        out.append(e)
    out[1]._storage._settings.pop("mode")
    assert project_mode(out[1].graph) is None
    return out


def _readings(e) -> dict:
    """Every reading that decides a move, over every node."""
    g, out = e.graph, {"time_holds": time_holds(e.graph)}
    for t in g.all_tasks():
        n = str(t.id)
        out[n] = {"mover": {q: I.system_mover(e, _Roster(), t.id, q) for q in QUESTIONS},
                  "his_word": e.guards_his_word(t.id), "persons_node": persons_node(g, t),
                  "holder_signs": e.holder_signs(t.id), "observed": e.observed_here(t.id),
                  "lock": {r: e.mode_holder(n, r) for r in ("issuer", "split")}, "del": str(e.del_for(t.id))}
    tok = CALLER.set(STANDING)                       # …and through a door, where his word is read too
    try:
        out["his_word_at_a_door"] = {str(t.id): e.guards_his_word(t.id) for t in g.all_tasks()}
    finally:
        CALLER.reset(tok)
    return out


@pytest.mark.parametrize("shape", list(SHAPES), ids=str)
def test_every_reading_that_decides_a_move_is_one_with_or_without_the_record(shape):
    a, b = _twins(shape)
    try:
        x, y = _readings(a), _readings(b)
        assert x == y, {k: (x[k], y.get(k)) for k in x if x[k] != y.get(k)}
    finally:
        a.stop()
        b.stop()


def test_a_machines_pass_reads_a_part_settled_after_the_wholes_delivery_with_no_record():
    """§11.3: what a PASS accepts is the commit the DELIVER recorded, which holds no part settled after it (Thm 1) — so
    a machine's PASS on the whole reads that part as outside its delivery, under no record as under AUTO."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.workforce.publish_executor_pool({"exec-1": None, "exec-2": None})
    try:
        T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g", "G")],
                                  "accepted_risks": REGISTER}, assignee="exec-1")
        e.wait_idle()
        T.signal(e, "root", "ACCEPT", "exec-1")
        T.decompose(e, "root", [{"task_id": "p", "covers": ["g"], "assignee": "exec-2",
                                 "spec": {"description": "p", "criteria": [criterion("k", "K")]}}],
                    accepted_risks=REGISTER, agent="exec-1")
        e.wait_idle()
        T.signal(e, "p", "ACCEPT", "exec-2")
        T.signal(e, "p", "DELIVER", "exec-2", result="p built")
        T.signal(e, "root", "DELIVER", "exec-1", result="root built over p")
        e.wait_idle()
        assert project_mode(e.graph) is None and e.parts_outside_the_delivery(e.graph.get_task(TaskId("root"))) == {"p"}
        instrument_passes(e, TaskId("p"))
        T.signal(e, "p", "PASS", "exec-1")
        e.wait_idle()
        assert e.graph.get_state(TaskId("p")) == State.DONE
        assert e.parts_outside_the_delivery(e.graph.get_task(TaskId("root"))) == {"p"}, \
            "a part settled after the whole's DELIVER is outside the commit that DELIVER recorded"
    finally:
        e.stop()


def test_a_pass_on_a_whole_the_system_issues_is_its_signature_whoever_sends_it():
    """The person signing as the system party on the goal it accepts signs the system's PASS: a part settled after the
    whole's DELIVER is outside that delivery, and the whole is not closed over it (§11.3, Thm 1).
    CONTROL: read the signer off the sender alone in `_pass_rules` and the PASS goes through."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.workforce.publish_executor_pool({"exec-1": None, "exec-2": None})
    try:
        T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g", "G")],
                                  "accepted_risks": REGISTER}, assignee="exec-1", agent=SYSTEM)
        e.wait_idle()
        assert str(e.graph.issuer_of(TaskId("root"))) == SYSTEM
        T.signal(e, "root", "ACCEPT", "exec-1")
        T.decompose(e, "root", [{"task_id": "p", "covers": ["g"], "assignee": "exec-2",
                                 "spec": {"description": "p", "criteria": [criterion("k", "K")]}}],
                    accepted_risks=REGISTER, agent="exec-1")
        e.wait_idle()
        T.signal(e, "p", "ACCEPT", "exec-2")
        T.signal(e, "p", "DELIVER", "exec-2", result="p built")
        T.signal(e, "root", "DELIVER", "exec-1", result="root built over p")
        e.wait_idle()
        instrument_passes(e, TaskId("p"))
        T.signal(e, "p", "PASS", "exec-1")
        e.wait_idle()
        assert e.graph.get_state(TaskId("p")) == State.DONE
        instrument_passes(e, TaskId("root"))
        got = T.signal(e, "root", "PASS", PERSON)
        e.wait_idle()
        assert e.graph.get_state(TaskId("root")) != State.DONE, got
        assert "signs no whole over an active part" in str(got), got
    finally:
        e.stop()
