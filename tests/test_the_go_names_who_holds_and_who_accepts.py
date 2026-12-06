"""The go names who holds the goal and its parts and who accepts it (docs/notes/MODE_ON_THE_NODE.md, step 2): a root's
issuer is the goal's issuer (§10.1), the person or the system party acting for him at the autonomous level (§10.4), and
"autonomy is a per-task, per-role property, not a global mode" — so the same go writes the same holders and the same
acceptor whatever mode a project recorded. Who accepts a running goal moves by the person's own act, logged where it
moved, never by a switch of the mode. No depth boundary: a node's parts are its holder's, Del(parent), unless a machine
holds it — then one of the project's other executors, a seam (§10.3) — and SEMI's holder does his goal's work himself
if he so chooses. A machine answers by its own kind (step 6), so the system accepts a goal under any record or none.

The plan is given whole, the planner cut off: what is under test is the engine's record of the go, not a plan.

CONTROLS (each run, each red): drop the go's `issuer` from `_held_as_the_mode_says` → the first; let `goal_issuer_refusal`
refuse the system party with no mode record, or admit it at a root the person holds → the second; drop the move from `tools.reassign`'s `issuer` → the third;
call `_hand_over` from `set_mode` again → the fourth; read the parent's depth in `Engine.del_at` (a SEMI boundary of 1)
→ the fifth; restore `held_plan_node_refusal` in `validation._rules` → the sixth."""
from __future__ import annotations

import json

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.config import PERSON, STANDING, SYSTEM
from gfso.core.types import AgentId, Mode, TaskId
from gfso.core.graph.model import issuer_moves_key
from tests.support import REGISTER, criterion
from tests.test_a_mode_holds_on_a_subtree import _call as _signed
from tests.test_an_agent_works_under_its_own_name import AGENT
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from tests.test_the_mode_decides_who_holds_what import _engine

ROOT = TaskId("root")


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the system's planner was asked")
    monkeypatch.setattr(TL._planning, "author", refuse)
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: type("NoModel", (), {"calls": []})())


def _go(e, **names) -> dict:
    """The person's go on a plan given whole."""
    return _signed(STANDING, "auto_decompose", e, GOAL, spec=_plan(), **names)


def _refused(out: dict, match: str) -> None:
    assert out.get("refused") and match in out.get("error", ""), out


def _written(e) -> tuple:
    kids = e.graph.get_active_children(ROOT)
    return str(e.graph.get_task(ROOT).assignee), tuple(sorted({str(k.assignee) for k in kids})), str(e.graph.issuer_of(ROOT))


@pytest.mark.parametrize("names", [{"assignee": "engineering", "executor": "engineering", "issuer": PERSON},
                                   {"assignee": "engineering", "executor": "exec-1", "issuer": PERSON},
                                   {"assignee": "exec-1", "executor": "exec-2", "issuer": PERSON}])
def test_one_go_writes_the_same_holders_and_acceptor_under_every_old_record(names):
    """Solo under the agent's own name, the agent's top over a machine's parts, a machine's goal the person accepts."""
    seen = {}
    for mode in (None, Mode.SOLO, Mode.SEMI, Mode.AUTO):
        e = _engine(mode)
        out = _go(e, **names)
        assert not out.get("error") and not out.get("refused"), (mode, out)
        seen[mode] = _written(e)
        e.stop()
    want = (names["assignee"], (names["executor"],), names["issuer"])
    assert set(seen.values()) == {want}, seen


@pytest.mark.parametrize("mode", [None, Mode.AUTO])
def test_the_system_accepts_a_goal_under_any_record_but_never_one_the_person_holds(mode):
    e = _engine(mode)
    _refused(_go(e, assignee=PERSON, issuer=SYSTEM), "holds himself")
    assert e.graph.get_task(ROOT) is None, "nothing is built on a go the system may not accept"
    assert not _go(e, assignee="exec-1", issuer=SYSTEM).get("error") and _written(e)[2] == SYSTEM
    e.stop()


def test_who_accepts_a_running_goal_moves_by_the_persons_act_there_and_back():
    e = _engine(Mode.AUTO)
    _go(e, assignee="exec-1", issuer=SYSTEM)
    assert _signed(AGENT, "reassign", e, "root", issuer=PERSON).get("refused") and str(e.graph.issuer_of(ROOT)) == SYSTEM
    for to in (PERSON, SYSTEM):
        out = _signed(STANDING, "reassign", e, "root", issuer=to)
        assert not out.get("error") and str(e.graph.issuer_of(ROOT)) == to, out
    moves = [(m["from"], m["to"], m["by"]) for m in json.loads(e.graph.setting(issuer_moves_key(ROOT)) or "[]")]
    assert moves == [(SYSTEM, PERSON, PERSON), (PERSON, SYSTEM, PERSON)], moves
    assert str(e.graph.get_task(ROOT).assignee) == "exec-1", "the goal's holder stays; only who accepts it moved"
    e.stop()
    e = _engine()                        # …with no record alike, the system's moves made by its own kind
    _go(e, assignee="engineering", issuer=PERSON)
    out = _signed(STANDING, "reassign", e, "root", issuer=SYSTEM)
    assert not out.get("error") and str(e.graph.issuer_of(ROOT)) == SYSTEM, out
    e.stop()


@pytest.mark.parametrize("old, new, issuer", [(Mode.AUTO, Mode.SOLO, SYSTEM), (Mode.SOLO, Mode.AUTO, PERSON)])
def test_a_switch_of_the_mode_moves_no_goals_acceptor(old, new, issuer):
    e = _engine(old)
    _go(e, assignee="exec-1", executor="exec-2", issuer=issuer)
    e.set_mode(new, None, AgentId(PERSON))
    assert str(e.graph.issuer_of(ROOT)) == issuer and not e.graph.setting(issuer_moves_key(ROOT))
    e.stop()


def test_a_parts_holder_is_its_parents_whatever_its_depth():
    """A goal's parts are its holder's by default under any record — SEMI's old default to the system is gone: the go
    names a machine where it means one; below, an agent's part is split to the agent, a machine's to another executor —
    at depth 2 as at depth 5. The depth boundary is gone, and a boundary is refused."""
    e = _engine(Mode.SEMI)
    e.set_mode(Mode.SEMI, 2, AgentId(PERSON))
    assert "boundary" not in e.mode(), "a boundary is taken and let go, never recorded"
    _go(e, assignee="engineering")
    assert _written(e)[1] == ("engineering",), "the goal's parts are its holder's by default, whatever the record"
    T.reassign(e, "root.core", "exec-1")
    T.reassign(e, "root.io", "engineering")
    parent = "root.io"
    for depth in range(2, 6):
        kid = f"{parent}.d{depth}"
        out = T.decompose(e, parent, [{"task_id": kid, "spec": {"description": kid, "criteria": [criterion("k")]},
                                       "covers": [c.name for c in e.graph.get_task(TaskId(parent)).spec.criteria]}],
                          accepted_risks=REGISTER, agent="engineering")
        assert not (isinstance(out, dict) and out.get("error")), out
        assert str(e.graph.get_task(TaskId(kid)).assignee) == "engineering", (depth, out)
        parent = kid
    assert str(e.del_for(TaskId("root.core"))) == "exec-2", "a machine's part goes to another of the executors"
    e.stop()


def test_semis_holder_works_his_goal_himself():
    e = _engine(Mode.SEMI)
    T.create_task(e, "root", {"description": "the goal", "criteria": [criterion("g")]})
    for sig in ("ACCEPT", "DELIVER"):
        out = _signed(STANDING, "signal", e, "root", sig, **({"result": "done"} if sig == "DELIVER" else {}))
        e.wait_idle()
        assert not out.get("error") and not out.get("refused"), out
    assert e.graph.get_state(ROOT).name == "VALIDATING"
    e.stop()
