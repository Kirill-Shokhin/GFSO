"""One call, one answer under any mode record (docs/notes/MODE_ON_THE_NODE.md, step 2 and corrections 1, 6, 7). Who
accepts a new goal, by default, is one rule: the person (`user`) — the system party acting for him only by AUTO's
default (correction 6) — and never the agent that holds it (§10.3: a public node's issuer is never its executor). The
go on a goal the person accepts is his act, refused to any other signer whatever the record; on a goal the system
accepts for him, a connection under its own name gives it — so an agent runs its own task through AUTO (measured on
:8000 2026-12-05: its `set_mode` was refused). The system accepts a goal wherever a mode record stands, since there it
makes the goal's moves (`system_mover`) — after a switch out of AUTO too —, and nowhere with none.

CONTROLS (each run, each red): self-assign with no record a goal the person sets for another name in
`tools.the_goals_issuer` → the first; drop the gate from `create_task` → the second; drop the go's gate on a goal the
person accepts for the no-record case → the third; refuse the system's acceptance outside AUTO in
`goal_issuer_refusal` → the fourth; restore `_named_under_a_mode` at the door → the fifth."""
from __future__ import annotations

import anyio
import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso import issuer as I
from gfso.config import PERSON, STANDING, SYSTEM
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from gfso.engine.validation import REPLAN, USERS_PLAN_AT_KEY, users_criteria, users_plan, users_split
from gfso.inflight import flight
from gfso.delegate import Dispatcher
from tests.engines import old_record
from tests.support import a_repository, criterion
from tests.test_a_connection_signs_as_its_principal import _call as _door_call, door  # noqa: F401  (the door fixture)
from tests.test_a_mode_holds_on_a_subtree import _call as _signed
from tests.test_an_agent_works_under_its_own_name import AGENT
from tests.test_delegate import _agents
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from tests.engines import _engine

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
    (correction 1, §10.3); the same answer with an earlier build's record as with none."""
    seen = {}
    for mode in (None, "solo", "semi", "auto"):
        if verb == "create_task" and mode == "auto":
            continue                            # …under AUTO no hand makes a node: the mode's lock, step 6
        e = _engine(mode)
        out = (_signed(STANDING, "create_task", e, "root", {"description": "the goal", "criteria": [criterion("g")]},
                       assignee="engineering") if verb == "create_task" else _go(e, assignee="engineering"))
        assert not out.get("error") and not out.get("refused"), (mode, out)
        assert str(e.graph.get_task(ROOT).assignee) == "engineering"
        seen[mode] = str(e.graph.issuer_of(ROOT))
        e.stop()
    assert set(seen.values()) == {PERSON}, seen          # …no record decides who accepts it


@pytest.mark.parametrize("mode", (None, "solo", "semi"))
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
    for mode in (None, "solo", "semi"):
        e = _engine(mode)
        out = _go(e, AGENT, **names)
        seen[mode] = _answer(out)
        assert e.graph.get_task(ROOT) is None or seen[mode] == "admitted", (mode, out)
        e.stop()
    assert set(seen.values()) == {"refused"}, seen
    e = _engine()          # …and on a goal the system accepts for him, the agent's go is its own to give
    assert _answer(_go(e, AGENT, **{**names, "issuer": SYSTEM})) == "admitted"
    e.stop()


@pytest.mark.parametrize("mode", [None, "solo", "semi", "auto"])
def test_the_system_accepts_a_goal_and_makes_its_moves_under_any_record_or_none(mode, tmp_path):
    """Named by the go, moved to it by the person's act, or left by a switch out of AUTO: one answer, and the system
    makes the goal's moves there by its own kind — with no record too (docs/notes/MODE_ON_THE_NODE.md step 6)."""
    agents = _agents(tmp_path, ("exec-1", "llm-executor"), ("exec-2", "llm-executor"), ("val-1", "llm-validator"))
    for route in ("go", "act", "switch") if mode is not None else ("go", "act"):
        e = _engine("auto" if route == "switch" else mode)
        out = _go(e, assignee="exec-1", executor="exec-2", **({"issuer": SYSTEM} if route == "go" else
                                                               {"issuer": PERSON} if route == "act" else {}))
        assert not out.get("error"), (route, out)
        if route == "act":
            assert not T.reassign(e, "root", issuer=SYSTEM).get("error")
        if route == "switch":
            old_record(e, mode)
        assert str(e.graph.issuer_of(ROOT)) == SYSTEM, route
        d = Dispatcher(e, agents, poll=30, runner=lambda *a, **k: None, validator_runner=lambda *a, **k: None)
        assert d._issuer_is_automated(ROOT) and I.system_mover(e, agents.list(), ROOT, "escalation") == SYSTEM, route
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
    plan = _plan()      # …over a real repository the go runs new checks over the base: «exits 1» stated whole, as
    plan["root_criteria"][1]["check"][0]["exact"] = True     # the base's 127 holds it only as a part (its witness bar)
    err, text = anyio.run(_door_call, url, "engineering", "auto_decompose", {"request": GOAL, "spec": plan,
                                                                              "assignee": "p-exec-1"})
    assert not err and "refused" not in text and e.graph.get_task(ROOT) is not None, text
    root = e.graph.get_task(ROOT)
    assert str(e.graph.issuer_of(ROOT)) == SYSTEM and str(root.assignee) != "engineering" != str(e.graph.issuer_of(ROOT))
    _refused = _signed(AGENT, "reassign", e, "root", issuer=PERSON)
    assert _refused.get("refused") and str(e.graph.issuer_of(ROOT)) == SYSTEM, _refused


@pytest.mark.parametrize("route", ["go", "switch"])
@pytest.mark.parametrize("mode", ["solo", "semi", "auto"])
def test_a_goal_the_system_accepts_is_guarded_under_every_record(mode, route):
    """Wherever the system accepts the person's goal — the go naming it, or a switch out of AUTO leaving it so — the
    system moving for him may only add to its criteria and never cancels it: the guard reads the goal's issuer, not
    the record (docs/notes/MODE_ON_THE_NODE.md step 5; correction 6)."""
    e = _engine("auto" if route == "switch" else mode)
    out = _go(e, assignee="exec-1", executor="exec-2", **({"issuer": SYSTEM} if route == "go" else {}))
    assert not out.get("error"), out
    if route == "switch":
        old_record(e, mode)
    root = e.graph.get_task(ROOT)
    assert str(e.graph.issuer_of(ROOT)) == SYSTEM and users_criteria(e.graph, root)
    assert "cancel" not in I.moves_for(e, root, "escalation"), "the system may cancel the person's goal"
    e.stop()


@pytest.mark.parametrize("mode", ["solo", "semi", "auto"])
def test_a_plan_he_handed_in_keeps_its_cut_wherever_a_machine_holds_it(mode):
    """The plan's guard is against the machine that would re-cut it: a plan the person handed in for a goal he accepts
    himself, held by an executor, keeps its cut and its parts' criteria, and the system's issuer on a part never
    cancels it — under every record."""
    e = _engine(mode)
    e.workforce.publish_roster({"exec-1": "llm-executor", "exec-2": "llm-executor"})
    out = _go(e, assignee="exec-1", executor="exec-2", issuer=PERSON)
    assert not out.get("error"), out
    root = e.graph.get_task(ROOT)
    assert str(e.graph.issuer_of(ROOT)) == PERSON and users_plan(e.graph) and users_split(e.graph, root)
    for part in e.graph.get_active_children(ROOT):
        assert users_criteria(e.graph, part) and "cancel" not in I.moves_for(e, part, "escalation"), part.id
    e.stop()



# --- a block only his new cut ends: his corrected plan or its cut handed to the system, never his words alone

class _Holder:
    """The goal's machine holder, asked: what it is told, and an answer that moves nothing."""
    def __init__(self):
        self.prompts, self.calls = [], []

    def complete(self, prompt, context=""):
        self.prompts.append(prompt)
        self.calls.append({"duration_ms": 1, "output_tokens": 1})
        return '```json\n{"move": "block", "justification": "j", "reason": "the holder cannot go on"}\n```'

    def tag_last(self, stage):
        self.calls[-1]["stage"] = stage


def _verbs(holder=None):
    return I.Verbs(llm=lambda *a, **k: holder or _Holder(), busy=flight, review=None, refine=None)


def _his_plan(mode):
    """The person's plan for a goal he accepts, held by exec-1 and split by exec-2, every node at work."""
    e = _engine(mode)
    e.workforce.publish_roster({"exec-1": "llm-executor", "exec-2": "llm-executor"})
    assert not _go(e, assignee="exec-1", executor="exec-2", issuer=PERSON).get("error")
    e.wait_idle()
    for t in sorted(e.all_tasks(), key=lambda t: len(str(t.id))):
        if e.graph.get_state(t.id) == State.OFFERED:
            e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=t.id, source=t.assignee))
            e.wait_idle()
    return e


def _cut_refuted(e, holder=None):
    """Contact refutes its cut (a cycle its checks closed); the holder's repair says only the person re-plans it."""
    e.add_dependency(TaskId("root.io"), TaskId("root.core"), discovered=True, glue="its check runs through io")
    e.wait_idle()
    assert (ROOT, "repair") in I.open_questions(e), I.open_questions(e)
    out = I.settle(e, _agents_of(e), ROOT, "repair", "exec-1", _verbs(holder))
    assert e.graph.get_state(ROOT) == State.BLOCKED, out
    return out


def _his_plan_blocked(mode):
    e = _his_plan(mode)
    assert _cut_refuted(e).get("move") == "block"
    return e


def _agents_of(e):
    return {"exec-1": 1, "exec-2": 1}


def _corrected():
    p = _plan()
    p["subtasks"][0]["criteria"][0]["description"] = "counts bytes, by its own test only"
    return p


WORDS = "core's check runs on its own test, not through io: carry the split on as cut"


def _his_words(e, node="root"):
    return _signed(STANDING, "signal", e, node, "RESOLVE_BLOCK", "user", external=True, action=WORDS)


@pytest.mark.parametrize("mode", ["solo", "semi", "auto"])
def test_his_corrected_plan_answers_the_block_on_the_goal_he_accepts(mode):
    """The block's way out — a corrected plan — is his wherever the plan is his to cut, not only where the system
    accepts the goal; once it is in, his RESOLVE_BLOCK lifts the block."""
    e = _his_plan_blocked(mode)
    out = _signed(STANDING, "auto_decompose", e, spec=_corrected())
    assert _answer(out) == "admitted", out
    assert e.graph.get_task(TaskId("root.core")).spec.criteria[0].description == "counts bytes, by its own test only"
    assert _answer(_his_words(e)) == "admitted" and e.graph.get_state(ROOT) == State.EXECUTING
    e.stop()


@pytest.mark.parametrize("mode", ["solo", "semi", "auto"])
def test_his_words_alone_do_not_lift_the_block_on_his_cut(mode):
    """Words are no plan: his RESOLVE_BLOCK with words alone is refused — logged with them —, the reply names the two
    acts that land, and the block stands, nothing asked of the machine."""
    e = _his_plan_blocked(mode)
    out = _his_words(e)
    assert _answer(out) == "refused", out
    assert REPLAN in out["error"], out
    assert "open_plan=true" in REPLAN and "`auto_decompose` with `spec`" in REPLAN
    assert e.graph.get_state(ROOT) == State.BLOCKED
    said = [x for x in e.audit_log(ROOT) if x.signal == Signal.RESOLVE_BLOCK]
    assert said and said[-1].rejected and said[-1].action == WORDS, said
    e.stop()


@pytest.mark.parametrize("mode", ["solo", "semi", "auto"])
def test_the_cut_handed_to_the_system_is_its_to_repair(mode, monkeypatch):
    """His plan handed in open over the standing goal hands its cut to the system: his lift lands, and the holder's
    repair is asked, not the same block again."""
    patched = type("Repairer", (), {"calls": [], "complete_structured": lambda self, *a: {}})
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: patched())
    e = _his_plan_blocked(mode)
    assert _answer(_signed(STANDING, "auto_decompose", e, spec=_plan(), open_plan=True)) == "admitted"
    assert not users_split(e.graph, e.graph.get_task(ROOT))
    assert _answer(_his_words(e)) == "admitted"
    holder = _Holder()
    out = I.settle(e, _agents_of(e), ROOT, "repair", "exec-1", _verbs(holder))
    assert holder.prompts and "only the user re-plans" not in str(out.get("why")), out
    e.stop()


@pytest.mark.parametrize("mode", ["solo", "semi", "auto"])
def test_his_words_on_another_block_do_not_open_his_cut(mode):
    """A block on another subject answered in words lifts as before; contact refuting his cut later blocks the goal on
    it, the holder never asked to re-cut (critic over 521d3bf2, 1)."""
    e = _his_plan(mode)
    e.send_signal_sync(SignalData(signal=Signal.BLOCK, task_id=ROOT, source=AgentId("exec-1"), reason="no API key"))
    e.wait_idle()
    assert _answer(_signed(STANDING, "signal", e, "root", "RESOLVE_BLOCK", "user", external=True,
                           action="the key is in FETCH_KEY")) == "admitted"
    assert e.graph.get_state(ROOT) == State.EXECUTING
    holder = _Holder()
    out = _cut_refuted(e, holder)
    assert out.get("move") == "block" and "only the user re-plans" in str(out.get("why")) and not holder.prompts, out
    e.stop()


def _left_undecided(e) -> None:
    """The part `root.core` delivered, its validator finding its first criterion not decidable as written."""
    part = e.graph.get_task(TaskId("root.core"))
    for sig, more in ((Signal.ACCEPT, {}), (Signal.DELIVER, {"result": "done"})):
        e.send_signal_sync(SignalData(signal=sig, task_id=part.id, source=part.assignee, **more))
    e.wait_idle()
    assert e.graph.get_state(part.id) == State.VALIDATING
    e.record_rejected_report(part.id, "NOT ASKED AGAIN", [
        {"criterion": c.name, "verdict": "not_decidable" if c is part.spec.criteria[0] else "pass", "evidence": "names nothing to observe"}
        for c in part.spec.criteria])


@pytest.mark.parametrize("question", ["escalation", "dispute"])
@pytest.mark.parametrize("mode", ["solo", "semi", "auto"])
def test_a_part_of_his_plan_only_he_rewrites_blocks_until_his_plan(mode, question, monkeypatch):
    """A part's criterion its validator cannot decide as written, or a check a closed plan cannot answer the dispute
    of: up as the holder's block on the goal, which his words alone do not lift — they ran it back into the same
    block, round after round (critic over 521d3bf2, 2 and 3)."""
    e = _his_plan(mode)
    monkeypatch.setattr(I, "_still_open", lambda *a: True)
    if question == "escalation":
        _left_undecided(e)
    monkeypatch.setattr(I, "issuer_turn", lambda *a, **k: {"status": "unparsed"})
    out = I.settle(e, _agents_of(e), TaskId("root.core"), question, "exec-1", _verbs())
    assert out.get("move") == "block" and e.graph.get_state(ROOT) == State.BLOCKED, out
    for _ in range(2):
        assert _answer(_his_words(e)) == "refused" and e.graph.get_state(ROOT) == State.BLOCKED
    assert _answer(_signed(STANDING, "auto_decompose", e, spec=_corrected())) == "admitted"
    assert _answer(_his_words(e)) == "admitted" and e.graph.get_state(ROOT) == State.EXECUTING
    assert REPLAN in I._his_way(e.graph.get_task(TaskId("root.core")))
    assert "edit_criteria(task_id=root" in I._his_way(e.graph.get_task(ROOT))
    e.stop()


@pytest.mark.parametrize("question", ["escalation", "dispute"])
def test_a_block_on_his_plan_under_the_systems_acceptance_is_his_at_once(question, monkeypatch):
    """AUTO's default, the system accepting the goal for him: the block his plan's part sends up is his at once — no
    model of the system's asked on it — and no machine's lift ends it, its re-issue of the goal as it stands included
    (critic over 19bae14b, 1)."""
    e = _engine()
    e.workforce.publish_roster({"exec-1": "llm-executor", "exec-2": "llm-executor"})
    assert not _go(e, assignee="exec-1", executor="exec-2").get("error") and str(e.graph.issuer_of(ROOT)) == SYSTEM
    e.wait_idle()
    for t in sorted(e.all_tasks(), key=lambda t: len(str(t.id))):
        if e.graph.get_state(t.id) == State.OFFERED:
            e.send_signal_sync(I.SignalData(signal=Signal.ACCEPT, task_id=t.id, source=t.assignee))
            e.wait_idle()
    monkeypatch.setattr(I, "_still_open", lambda *a: True)
    if question == "escalation":
        _left_undecided(e)
    monkeypatch.setattr(I, "issuer_turn", lambda *a, **k: {"status": "unparsed"})
    out = I.settle(e, _agents_of(e), TaskId("root.core"), question, "exec-1", _verbs())
    assert out.get("move") == "block" and e.graph.get_state(ROOT) == State.BLOCKED, out
    assert e.held_above(ROOT) and e.mover("root", "issuer") is None, "the system's model would be asked on his plan"
    root = e.graph.get_task(ROOT)
    for sig, kw in ((Signal.ASSIGN, {"assignee": root.assignee, "spec": root.spec}),
                    (Signal.RESOLVE_BLOCK, {"external": True, "action": "confirm"}),
                    (Signal.CANCEL, {"reason": "the goal cannot go on"})):
        ok, why = I._signalled(e, ROOT, sig, SYSTEM, **kw)
        assert not ok and REPLAN in why and e.graph.get_state(ROOT) == State.BLOCKED, (sig, why)
    e.stop()


@pytest.mark.parametrize("mode", ["solo", "semi", "auto"])
def test_his_cut_handed_to_the_system_is_his_to_close_again(mode, monkeypatch):
    """A goal he accepts himself: his cut handed to the system open is not handed for good — his closed plan after it
    is admitted, and closes the cut again (critic over 19bae14b, 2)."""
    patched = type("Repairer", (), {"calls": [], "complete_structured": lambda self, *a: {}})
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: patched())
    e = _his_plan(mode)
    assert _answer(_signed(STANDING, "auto_decompose", e, spec=_plan(), open_plan=True)) == "admitted"
    assert not users_split(e.graph, e.graph.get_task(ROOT))
    out = _signed(STANDING, "auto_decompose", e, spec=_corrected())
    assert _answer(out) == "admitted", out
    assert users_split(e.graph, e.graph.get_task(ROOT))
    e.stop()


@pytest.mark.parametrize("holder", ["exec-1", AGENT], ids=["stranger", "holder"])
@pytest.mark.parametrize("open_plan", [False, True], ids=["closed", "open"])
@pytest.mark.parametrize("mode", [None, "solo", "semi", "auto"])
def test_only_the_person_re_cuts_his_standing_goal(mode, open_plan, holder, monkeypatch):
    """A new cut of a standing goal carrying his plan — closed, or open to the system — is his alone: an agent under its
    own name, a stranger to the goal or its very holder, is refused, nothing of his plan moved; his own is taken
    (critic over b7abbd57)."""
    patched = type("Repairer", (), {"calls": [], "complete_structured": lambda self, *a: {}})
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: patched())
    e = _engine(mode)
    e.workforce.publish_roster({"exec-1": "llm-executor", "exec-2": "llm-executor"})
    assert not _go(e, assignee=holder, executor="exec-2", issuer=PERSON).get("error")
    e.wait_idle()
    cut = lambda: ({str(t.id) for t in e.all_tasks()}, users_split(e.graph, e.graph.get_task(ROOT)),
                   e.graph._storage.get_setting(USERS_PLAN_AT_KEY))
    was, dropped = cut(), _plan()
    dropped["subtasks"].pop(1)
    dropped["deps"], dropped["mappings"] = [], [{"criterion": c["name"], "child_id": "core"}
                                                for c in dropped["root_criteria"]]
    out = _signed(AGENT, "auto_decompose", e, spec=dropped, open_plan=open_plan)
    assert _answer(out) == "refused" and cut() == was, (holder, out)
    assert _answer(_signed(STANDING, "auto_decompose", e, spec=_corrected(), open_plan=open_plan)) == "admitted"
    e.stop()


@pytest.mark.parametrize("mode", ["solo", "semi", "auto"])
def test_a_goal_the_person_holds_himself_is_never_guarded_as_the_systems(mode):
    """The guard reads the goal's own root (docs/notes/MODE_ON_THE_NODE.md step 5), and a root the person holds himself
    is his own to accept (§10.1): one an old record's switch left the system as its issuer is not a goal the system
    accepts for him — its criteria and its cut his to change, the system cancelling nothing of his on its account. (Two
    goals in one graph the canon has not: a project has exactly one root, and the door refuses a second.)"""
    e = _engine(mode)
    e.workforce.publish_roster({"exec-1": "llm-executor", "exec-2": "llm-executor"})
    assert not (out := _go(e, assignee=PERSON, executor="exec-1", issuer=PERSON)).get("error"), out
    e._storage.store_setting(f"issuer:{ROOT}", SYSTEM)                # …as an old record's switch left it
    root = e.graph.get_task(ROOT)
    assert str(root.assignee) == PERSON and str(e.graph.issuer_of(ROOT)) == SYSTEM
    assert not users_criteria(e.graph, root), "his own goal read as one the system accepts for him"
    e.stop()
