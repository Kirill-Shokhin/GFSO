"""One call, one answer under any mode record (docs/notes/MODE_ON_THE_NODE.md, step 2 and corrections 1, 6, 7). Who
accepts a new goal, by default, is one rule: the person (`user`) — the system party acting for him only by AUTO's
default (correction 6) — and never the agent that holds it (§10.3: a public node's issuer is never its executor). The
go on a goal the person accepts is his act, refused to any other signer whatever the record; on a goal the system
accepts for him, a connection under its own name gives it — so an agent runs its own task through AUTO (measured on
:8000 2026-12-05: its `set_mode` was refused). The system accepts a goal wherever a mode record stands, since there it
makes the goal's moves (`system_mover`) — after a switch out of AUTO too —, and nowhere with none.

CONTROLS (each run, each red): self-assign with no record a goal the person sets for another name in
`tools._the_goals_issuer` → the first; drop the gate from `create_task` → the second; drop the go's gate on a goal the
person accepts for the no-record case → the third; refuse the system's acceptance outside AUTO in
`goal_issuer_refusal` → the fourth; restore `_named_under_a_mode` at the door → the fifth."""
from __future__ import annotations

import anyio
import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso import issuer as I
from gfso.config import PERSON, STANDING, SYSTEM
from gfso.core.types import AgentId, Mode, TaskId
from gfso.delegate import Dispatcher
from tests.support import a_repository, criterion
from tests.test_a_connection_signs_as_its_principal import _call as _door_call, door  # noqa: F401  (the door fixture)
from tests.test_a_mode_holds_on_a_subtree import _call as _signed
from tests.test_an_agent_works_under_its_own_name import AGENT
from tests.test_delegate import _agents
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from tests.test_the_mode_decides_who_holds_what import _engine

ROOT = TaskId("root")


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the system's planner was asked")
    monkeypatch.setattr(TL._planning, "author", refuse)
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: type("NoModel", (), {"calls": []})())


def _go(e, who=STANDING, **names) -> dict:
    return _signed(who, "auto_decompose", e, GOAL, spec=_plan(), **names)


def _answer(out: dict) -> str:
    return "refused" if out.get("refused") or out.get("error") else "admitted"


@pytest.mark.parametrize("verb", ["create_task", "auto_decompose"])
def test_a_goal_the_person_sets_for_an_agent_is_his_to_accept_under_every_record(verb):
    """By hand or by the go, the person names an agent the goal's holder: he accepts it — never the agent, its executor
    (correction 1, §10.3) —, the system for him only by AUTO's default; the same answer with no record as with one."""
    seen = {}
    for mode in (None, Mode.SOLO, Mode.SEMI, Mode.AUTO):
        if verb == "create_task" and mode == Mode.AUTO:
            continue                            # …under AUTO no hand makes a node: the mode's lock, step 6
        e = _engine(mode)
        out = (_signed(STANDING, "create_task", e, "root", {"description": "the goal", "criteria": [criterion("g")]},
                       assignee="engineering") if verb == "create_task" else _go(e, assignee="engineering"))
        assert not out.get("error") and not out.get("refused"), (mode, out)
        assert str(e.graph.get_task(ROOT).assignee) == "engineering"
        seen[mode] = str(e.graph.issuer_of(ROOT))
        e.stop()
    assert seen == {m: (SYSTEM if m == Mode.AUTO else PERSON) for m in seen}, seen


@pytest.mark.parametrize("mode", (None, Mode.SOLO, Mode.SEMI))
def test_an_agents_hand_made_goal_meets_the_gos_gate(mode):
    """The agent starting by hand a goal the person would accept is refused as its go is — one answer by every verb —,
    nothing built; the person's own start of the same goal for it is taken, he its acceptor."""
    e = _engine(mode)
    spec = {"description": "the goal", "criteria": [criterion("g")]}
    out = _signed(AGENT, "create_task", e, "root", spec)
    assert _answer(out) == "refused" == _answer(_go(e, AGENT)) and e.graph.get_task(ROOT) is None, out
    assert "the go is the person's" in out.get("error", ""), out
    mine = _signed(AGENT, "create_task", e, "root", spec, assignee=PERSON)    # …a goal the person holds himself, too
    assert _answer(mine) == "refused" == _answer(_go(e, AGENT, assignee=PERSON)) and e.graph.get_task(ROOT) is None, mine
    assert not _signed(STANDING, "create_task", e, "root", spec, assignee="engineering").get("error")
    assert str(e.graph.issuer_of(ROOT)) == PERSON
    e.stop()


@pytest.mark.parametrize("names", [{"assignee": "engineering", "executor": "engineering", "issuer": PERSON},
                                   {"assignee": "engineering", "executor": "exec-1", "issuer": PERSON},
                                   {"assignee": "engineering", "executor": "exec-1"}])
def test_the_agents_go_on_a_goal_the_person_accepts_is_refused_under_every_record(names):
    seen = {}
    for mode in (None, Mode.SOLO, Mode.SEMI):
        e = _engine(mode)
        out = _go(e, AGENT, **names)
        seen[mode] = _answer(out)
        assert e.graph.get_task(ROOT) is None or seen[mode] == "admitted", (mode, out)
        e.stop()
    assert set(seen.values()) == {"refused"}, seen
    e = _engine(Mode.AUTO)
    assert _answer(_go(e, AGENT, **names)) == ("refused" if names.get("issuer") == PERSON else "admitted")
    e.stop()


@pytest.mark.parametrize("mode", [Mode.SOLO, Mode.SEMI, Mode.AUTO])
def test_the_system_accepts_a_goal_wherever_a_mode_record_has_it_move(mode, tmp_path):
    """Named by the go, moved to it by the person's act, or left by a switch out of AUTO: one answer, and the system
    makes the goal's moves there; with no record it is refused by every route."""
    agents = _agents(tmp_path, ("exec-1", "llm-executor"), ("exec-2", "llm-executor"), ("val-1", "llm-validator"))
    for route in ("go", "act", "switch"):
        e = _engine(Mode.AUTO if route == "switch" else mode)
        out = _go(e, assignee="exec-1", executor="exec-2", **({"issuer": SYSTEM} if route == "go" else
                                                               {"issuer": PERSON} if route == "act" else {}))
        assert not out.get("error"), (route, out)
        if route == "act":
            assert not T.reassign(e, "root", issuer=SYSTEM).get("error")
        if route == "switch":
            e.set_mode(mode, None, AgentId(PERSON))
        assert str(e.graph.issuer_of(ROOT)) == SYSTEM, route
        d = Dispatcher(e, agents, poll=30, runner=lambda *a, **k: None, validator_runner=lambda *a, **k: None)
        assert d._issuer_is_automated(ROOT) and I.system_mover(e, agents.list(), ROOT, "escalation") == SYSTEM, route
        e.stop()
    e = _engine()
    assert _answer(_go(e, assignee="exec-1", issuer=SYSTEM)) == "refused" and e.graph.get_task(ROOT) is None
    _go(e, assignee="exec-1", issuer=PERSON)
    with pytest.raises(ValueError, match="mode record"):
        T.reassign(e, "root", issuer=SYSTEM)
    e.stop()


def test_an_agent_runs_its_own_task_through_auto(door, tmp_path):
    """At the door, under its own name: it sets AUTO on a fresh project and gives the go; the system accepts the goal for
    the person, `user` stays the person, and the agent is neither the goal's acceptor nor `user`."""
    e, url = door
    w = a_repository(tmp_path / "w")
    for n in (1, 2):
        err, text = anyio.run(_door_call, url, "engineering", "register_agent",
                              {"agent_id": f"p-exec-{n}", "kind": "llm-executor", "workdir": str(w)})
        assert not err and "refused" not in text, text
    err, text = anyio.run(_door_call, url, "engineering", "set_mode", {"mode": "auto", "workdir": str(w)})
    assert not err and "refused" not in text, text
    err, text = anyio.run(_door_call, url, "engineering", "auto_decompose", {"request": GOAL, "spec": _plan()})
    assert not err and "refused" not in text and e.graph.get_task(ROOT) is not None, text
    root = e.graph.get_task(ROOT)
    assert str(e.graph.issuer_of(ROOT)) == SYSTEM and str(root.assignee) != "engineering" != str(e.graph.issuer_of(ROOT))
    _refused = _signed(AGENT, "reassign", e, "root", issuer=PERSON)
    assert _refused.get("refused") and str(e.graph.issuer_of(ROOT)) == SYSTEM, _refused


@pytest.mark.parametrize("route", ["go", "switch"])
@pytest.mark.parametrize("mode", [Mode.SOLO, Mode.SEMI, Mode.AUTO])
def test_a_goal_the_system_accepts_is_guarded_under_every_record(mode, route):
    """Wherever the system accepts the person's goal — the go naming it, or a switch out of AUTO leaving it so — the
    system moving for him may only add to its criteria and never cancels it: the guard reads the goal's issuer, not
    the record (docs/notes/MODE_ON_THE_NODE.md step 5; correction 6)."""
    from gfso.engine.validation import users_criteria
    e = _engine(Mode.AUTO if route == "switch" else mode)
    out = _go(e, assignee="exec-1", executor="exec-2", **({"issuer": SYSTEM} if route == "go" else {}))
    assert not out.get("error"), out
    if route == "switch":
        e.set_mode(mode, None, AgentId(PERSON))
    root = e.graph.get_task(ROOT)
    assert str(e.graph.issuer_of(ROOT)) == SYSTEM and users_criteria(e.graph, root)
    assert "cancel" not in I.moves_for(e, root, "escalation"), "the system may cancel the person's goal"
    e.stop()


@pytest.mark.parametrize("mode", [Mode.SOLO, Mode.SEMI, Mode.AUTO])
def test_a_plan_he_handed_in_keeps_its_cut_wherever_a_machine_holds_it(mode):
    """The plan's guard is against the machine that would re-cut it: a plan the person handed in for a goal he accepts
    himself, held by an executor, keeps its cut and its parts' criteria, and the system's issuer on a part never
    cancels it — under every record."""
    from gfso.engine.validation import users_criteria, users_plan, users_split
    e = _engine(mode)
    e.workforce.publish_roster({"exec-1": "llm-executor", "exec-2": "llm-executor"})
    out = _go(e, assignee="exec-1", executor="exec-2", issuer=PERSON)
    assert not out.get("error"), out
    root = e.graph.get_task(ROOT)
    assert str(e.graph.issuer_of(ROOT)) == PERSON and users_plan(e.graph) and users_split(e.graph, root)
    for part in e.graph.get_active_children(ROOT):
        assert users_criteria(e.graph, part) and "cancel" not in I.moves_for(e, part, "escalation"), part.id
    e.stop()
