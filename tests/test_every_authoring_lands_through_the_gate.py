"""Every authoring lands through the one gate a hand split meets (docs/notes/L2_AUTO_THROUGH_THE_DRAFT.md): written in a
draft over the project, it lands once through `admit`, over its draft's review, every finding answered — a person's agent
calling `auto_decompose` by himself, the system's decomposer under AUTO by its own answers, and a move landing meanwhile
reads the draft anew. Two doors to one effect met two bars before: an authoring was let past the gate (`authored`), and
so was every split the machine made (`system_decides`).

CONTROL: let `_over_its_review` pass an authoring → the person's test is red; skip the machine's answers in
`issuer.machine_answers` → the AUTO tests are red; land without re-reading a moved draft (`build.land`) → its test is red.
A hold is its person's step: drop `with_the_kept` from `tools.next_steps`, keep in memory, drop `_lapsed`'s bound, or let
`lands_kept` answer for a goal's own gap → the held tests are red."""
import json
import re
import threading

import pytest
from fastapi.testclient import TestClient

from gfso.api.server import create_app
import gfso.tools as T
import gfso.tools_llm as TL
from datetime import timedelta

from gfso.core.types import AgentId, State, TaskId, system_decides
from gfso.critic import runner as R
from gfso.decompose import artifact as A
from gfso.decompose.build import authoring, land
from gfso.engine.validation import admitted_over_its_review
from gfso import issuer as I
from gfso.core.graph.review import is_undecided
from gfso.inflight import flight
import gfso.decompose as D
from tests.engines import old_record
from tests.support import words_asked, words_read, criterion, issuer_sweep, make_engine, splits_before_the_draft_gate, first_step
from tests.test_a_re_issued_dependency_does_not_stall_the_plan import _plan as _reissue_plan
from tests.test_an_escalated_node_is_re_decomposed_by_its_issuer import _escalated
from tests.test_a_packet_over_no_criteria_is_not_one import _Model, _PLAN, _Reads
from tests.test_a_split_is_admitted_over_its_answered_review import RISKS
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from tests.engines import _Roster

ROOT = TaskId("root")


class Checker:
    """Every Level-2 reading answered: `verdict` on the plan's root criteria, nothing undecided; counts its calls."""
    _model, stage_hint, on_tick = "fake", "", None

    def __init__(self, verdict="sufficient", names=("counts", "errors")):
        self.verdict, self.calls, self.names = verdict, [], names

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        return json.dumps({"criteria": [{"criterion": n, "verdict": self.verdict, "why": "read"}
                                        for n in self.names if n in prompt],
                           "conflicts": [], "gaps": [], "decided": [], **words_read(prompt)})

    def __getattr__(self, name):
        return lambda *a, **k: None


@pytest.fixture(autouse=True)
def _gate_on(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")


def _engine(mode=None, storage=None):
    e = make_engine(storage, validate_signals=True, state_timeout=0, check_interval=10_000)
    e.start()
    e.project_name = "p"
    e.workforce.publish_executor_pool({"exec-1": "p", "exec-2": "p"})
    if mode is not None:
        old_record(e, mode)
    return e


def _kids(e):
    return e.graph.get_active_children(ROOT)


def test_a_persons_agent_cannot_land_an_authoring_past_the_gate(monkeypatch):
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient"))
    e = _engine()
    out = TL.auto_decompose(e, GOAL, spec=_plan(), assignee="user", open_plan=True)
    assert out.get("held") and "land=true" in out["say"] and not _kids(e), "an authoring landed unreviewed"
    for key in e.open_l2_findings(ROOT, draft=True):
        T.dispute_finding(e, "root", key, "contact decides it: the parts are small", agent="user", draft=True)
    out = TL.auto_decompose(e, root_id="root", land=True)
    assert _kids(e) and all(admitted_over_its_review(e.graph, k) for k in _kids(e)), out
    e.stop()


def test_a_machines_split_meets_the_same_gate_and_nothing_is_explored_for_it(monkeypatch):
    """A plan handed in closed is remade by no model, so its findings are its person's: the machine's blanket EXPLORE is
    gone. RED on 68003baa: it landed, every finding explored."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient"))
    e = _engine()
    out = TL.auto_decompose(e, GOAL, spec=_plan(), open_plan=True, assignee="exec-1")
    assert out.get("held") and not _kids(e), out
    assert not (e.drafts_review("root").get("disputes") or {})
    for key in e.open_l2_findings(ROOT, draft=True):                   # …and his door is open under AUTO, for this alone
        assert not TL.TOOLS["dispute_finding"](e, task_id="root", criterion=key,
                                               why="core's pinned check prints the very counts it compares", draft=True).get("error")
    TL.TOOLS["auto_decompose"](e, root_id="root", land=True)
    assert _kids(e) and all(admitted_over_its_review(e.graph, k) for k in _kids(e))
    e.stop()


def test_a_draft_that_moved_during_the_round_is_read_once_more(monkeypatch):
    """A landing compares drafts by the split they leave: one a move meanwhile changed is another draft, read anew — the
    root's, posed with its split, for the two are read as one and the split's own landing reads nothing again."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker())
    e = _engine()
    reviews = []

    def review(engine, node):
        reviews.append(node)
        TL.review_decomposition(engine, node)
    act, keep = authoring(e, GOAL, "root", assignee="user")

    def moved(spec):
        """The act, over a split that moved after its reading."""
        parts = [{**c, "description": c["description"] + " anew"} for c in spec["subtasks"]]
        return act({**spec, "subtasks": parts} if reviews else spec)
    land(e, "root", moved, review, None, _plan(), keep)
    assert reviews == ["root", "root"], reviews
    assert _kids(e) and all(admitted_over_its_review(e.graph, k) for k in _kids(e))
    e.stop()


class Issuer(Checker):
    """The system's issuer answering the plan question: a dispute of `counts`, with its fact."""

    def complete(self, prompt, context=None, **kw):
        if "# The question:" in prompt:
            self.calls.append({"cost_usd": 0.0})
            return json.dumps({"move": "dispute", "criterion": "counts",
                               "justification": "core's pinned check prints the count counts compares"})
        return super().complete(prompt, context, **kw)


def test_the_machines_own_moves_answer_its_draft_where_it_is_drafted(monkeypatch):
    """Under AUTO, a plan the system may repair: the issuer's plan moves answer the draft in a draft engine over the
    project (`issuer.settle`), their dispute carried onto the draft's record; what they leave open stays open."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient"))
    e = _engine()
    e.issuer_verbs = I.Verbs(llm=lambda *a, **k: Issuer("insufficient"), busy=flight,     # …as its dispatcher publishes
                             review=lambda en, n: TL.review_decomposition(en, n), refine=None)
    out = TL.auto_decompose(e, GOAL, spec=_plan(), open_plan=True, assignee="exec-1")
    said = e.drafts_review("root")["disputes"]
    assert said["counts"]["why"] == "core's pinned check prints the count counts compares", said
    assert e.open_l2_findings(ROOT, draft=True) == ["errors"] and not _kids(e) and out.get("held"), out
    assert e.lands_kept("root") is None and T.next_steps(e)["steps"][0]["open_findings"] == ["errors"]
    e.stop()


# === every held door answers as every refusal is read: `refused`, its line in `reason`, the lifts as data ===

def _held_as_refused(out: dict, node: str):
    assert out.get("refused") is True and out.get("reason"), out
    assert out["node"] == node and out["draft_key"], out
    assert out["lifts"]["review"] == {"verb": "review_decomposition", "task_id": node, "draft": True}, out
    assert out["lifts"]["answer"]["verb"] == "dispute_finding", out


def _root(e) -> dict:
    return TL.TOOLS["create_task"](e, "root", {"description": GOAL, "criteria": _plan()["root_criteria"]}, "user")


def test_a_held_root_create_and_a_held_authoring_answer_refused_with_their_lifts(monkeypatch):
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient"))
    e = _engine()
    _held_as_refused(_root(e), "root")
    authored = TL.auto_decompose(e, GOAL, spec=_plan(), assignee="user", open_plan=True)
    _held_as_refused(authored, "root")
    assert authored["lifts"]["land"] == {"verb": "auto_decompose", "root_id": "root", "land": True}, authored
    e.stop()


def test_a_held_hand_split_answers_refused_with_its_lifts(monkeypatch):
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker())
    e = _engine()
    _root(e)
    TL.review_decomposition(e, "root", draft=True)
    _root(e)
    part = {"description": "a part", "criteria": [{"name": "k", "description": "k", "check": [
        {"behaviour": "b", "command": "c", "expect": "e"}]}]}
    split = TL.TOOLS["decompose"](e, "root", [{"task_id": "k", "assignee": "exec-1", "covers": ["counts", "errors"],
                                               "spec": part}], accepted_risks=RISKS)
    _held_as_refused(split, "root")
    e.stop()


def test_a_go_held_by_its_words_answers_refused_with_the_dispute_input(monkeypatch):
    monkeypatch.setattr(R, "words_decided", lambda *a: ({}, ({"obligation": "it counts empty lines", "admits": "a skip"},)))
    monkeypatch.setattr(TL._planning, "was_reviewed", lambda text: True)
    out = TL.auto_decompose(_engine(), plan=A.render(GOAL, _plan(), {"by": "m", "gate_passed": True}),
                            user_said="and count empty lines")
    assert out.get("refused") is True and "empty lines" in out["reason"], out
    assert "dispute" in out["lifts"]["dispute"] and out["lifts"]["refine"]["verb"] == "refine_plan", out


# === the critic over 6cbab15a: what the machine's answers spend, and what they leave the person ===

class Reviser(Checker):
    """The system's issuer answering the plan question with a repair: `core` revised to carry one criterion more."""

    def complete(self, prompt, context=None, **kw):
        if "# The question:" in prompt:
            self.calls.append({"cost_usd": 0.0})
            core = next(s for s in _plan()["subtasks"] if s["id"] == "core")["criteria"]
            return json.dumps({"move": "revise_child", "child_id": "root.core", "justification": "a count is pinned",
                               "criteria": core + [{"name": "c1b", "description": "counts words", "check": [
                                   {"behaviour": "words", "command": "./words_test", "expect": "OK"}]}]})
        return super().complete(prompt, context, **kw)


def _with_the_machine(monkeypatch, issuer, mode="auto"):
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient"))
    e = _engine(mode)
    e.issuer_verbs = I.Verbs(llm=lambda *a, **k: issuer, busy=flight,
                             review=lambda en, n: TL.review_decomposition(en, n), refine=None)
    return e


class Repaired(Checker):
    """The split's reading: a gap in its first criterion until the part the issuer repairs pins one check more."""

    def complete(self, prompt, context=None, **kw):
        out = json.loads(super().complete(prompt, context, **kw))
        if not any(n in prompt for n in ("c1b", "kl2", "l2")):
            out["criteria"] = [{**v, "verdict": "insufficient" if v["criterion"] == self.names[0] else v["verdict"]}
                               for v in out["criteria"]]
        return json.dumps(out)


def test_under_auto_a_repairing_answer_still_lands_and_nothing_is_handed_to_the_person(monkeypatch):
    """A root and its split are two drafts: counted as refusals, one repair spent the budget and `held` went to the
    user-agent, a root standing with no children — under AUTO nobody intervenes (critic over 6cbab15a, 1)."""
    e = _with_the_machine(monkeypatch, Reviser("insufficient"))
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Repaired())
    out = TL.auto_decompose(e, GOAL, spec=_plan(), open_plan=True, assignee="exec-1")
    assert "held" not in out and not out.get("refused"), out
    assert {"c1", "c1b"} <= {c.name for c in e.graph.get_task(TaskId("root.core")).spec.criteria}, "the repair landed"
    assert _kids(e) and all(admitted_over_its_review(e.graph, k) for k in _kids(e))
    e.stop()


def test_what_the_machine_spends_in_the_draft_is_on_the_projects_ledger(monkeypatch):
    """The issuer's turn runs over the draft (an Overlay): its usage rows were written there and lost (critic, 3)."""
    e = _with_the_machine(monkeypatch, Issuer("insufficient"))
    TL.auto_decompose(e, GOAL, spec=_plan(), open_plan=True, assignee="exec-1")
    assert [r for r in e.usage_calls() if str(r.get("stage")) == "issuer"], e.usage_calls()
    e.stop()


class Reading(_Reads):
    """The plan author and its checker, counting the readings of the root's own goal."""

    def __init__(self, **k):
        super().__init__(**k)
        self.reads = 0

    def complete(self, prompt, context=""):
        self.reads += words_asked(prompt) == "goal" and "# THE NODE: root" in prompt
        return super().complete(prompt, context)


def _reads_of_the_roots_goal(monkeypatch, gate: str) -> int:
    monkeypatch.setenv("GFSO_L2_GATE", gate)
    model = Reading(plans={1: {"name": _PLAN["name"], "add_root_criteria": _PLAN["root_criteria"],
                               "add_subtasks": _PLAN["subtasks"], "add_mappings": _PLAN["mappings"],
                               "add_accepted_risks": _PLAN["accepted_risks"], "denial": _PLAN["denial"]}})
    monkeypatch.setattr(D, "_default_llm", lambda m, **_: model)
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: model)
    e = _engine()
    TL.auto_decompose(e, "ship the spreadsheet engine")
    assert e.graph.get_task(ROOT) is not None
    e.stop()
    return model.reads


def test_the_landing_reads_no_root_goal_its_authoring_read(monkeypatch):
    """The draft's authoring read the root's goal; the landing read it again (critic, 4): its reading is taken, so the
    gate adds no reading of it."""
    assert _reads_of_the_roots_goal(monkeypatch, "1") == _reads_of_the_roots_goal(monkeypatch, "0")


def test_the_dispatcher_is_not_held_while_a_draft_is_reviewed(monkeypatch):
    """The landing held the dispatcher across its review and answers — model calls, contact up to 900 s — and so froze
    the whole project (critic, 5): only the act itself holds it."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker())
    e, held = _engine(), []

    def review(engine, node):
        held.append(getattr(engine, "_dispatch_quiesce", 0))
        TL.review_decomposition(engine, node)
    act, keep = authoring(e, GOAL, "root", assignee="user")
    land(e, "root", act, review, None, _plan(), keep)
    assert held and not any(held), held
    e.stop()


def test_a_held_act_outlives_a_restart(monkeypatch):
    """A held act is kept with the project, as an authoring is: a restart loses neither it nor its review, and the
    answer lands it as it was sent (critic, C). CONTROL: keep it in memory alone → red."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker())
    e = _engine()
    _root(e)
    TL.review_decomposition(e, "root", draft=True)
    _root(e)
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient"))
    part = {"description": "a part", "criteria": [{"name": "k", "description": "k", "check": [
        {"behaviour": "b", "command": "c", "expect": "e"}]}]}
    TL.TOOLS["decompose"](e, "root", [{"task_id": "k", "assignee": "exec-1", "covers": ["counts", "errors"],
                                       "spec": part}], accepted_risks=RISKS)
    TL.review_decomposition(e, "root", draft=True)
    e.stop()
    e = _engine(storage=e._storage)                                 # …what a restart leaves
    for c in ("counts", "errors"):
        e.dispute_review_finding(ROOT, c, "contact decides it, the part is small", AgentId("user"), draft=True)
    out = TL.TOOLS["auto_decompose"](e, root_id="root", land=True)
    assert out.get("landed") and [str(k.id) for k in _kids(e)] == ["k"], out
    assert admitted_over_its_review(e.graph, _kids(e)[0]) and e.draft(ROOT) is None
    e.stop()


def test_a_held_refine_is_no_applied_move(monkeypatch):
    """Under SEMI the machine's `refine` read a held authoring as applied (critic, C)."""
    verbs = I.Verbs(llm=None, busy=flight, review=None,
                    refine=lambda en, n: {"held": True, "refused": True, "error": "held for its review"})
    monkeypatch.setattr(I, "held_by_a_holder", lambda *a: False)
    e = _engine()
    _root(e)
    task = type("T", (), {"id": ROOT, "assignee": "exec-1"})()
    monkeypatch.setattr(e.graph, "get_active_children", lambda *a: [])
    ok, why = I._refine(e, task, "exec-1", {"move": "refine"}, "", verbs)
    assert not ok and "held" in why, why
    e.stop()


class Answers(Checker):
    """The system's issuer answering its question with one move."""

    def __init__(self, move: dict):
        super().__init__()
        self.move = move

    def complete(self, prompt, context=None, **kw):
        if "# The question:" in prompt:
            return json.dumps(self.move)
        return super().complete(prompt, context, **kw)


def _blocked_plan():
    """root → x, y; x BLOCKED on a lexer nobody makes (as `test_a_re_issued_dependency…`)."""
    e = _reissue_plan()
    T.revise(e, "root.x", {"description": "x", "criteria": [criterion("x1", "X")]}, agent="lead",
             deadline=(e.graph.get_task(TaskId("root")).deadline - timedelta(hours=1)).isoformat())
    for sig in ("ACCEPT", "BLOCK"):
        T.signal(e, "root.x", sig, "w", reason="the lexer it parses with does not exist")
    e.wait_idle()
    return e


def _the_gate_on_for(e, monkeypatch, names):
    """From here every split meets its draft's review, read by the doors' review as its dispatcher publishes it."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker(names=names))
    e.issuer_verbs = I.Verbs(llm=None, busy=flight, review=lambda en, n: TL.review_decomposition(en, n), refine=None)


def test_an_escalated_parts_redecomposition_lands_over_its_parents_review(monkeypatch):
    """`redecompose` re-admits the PARENT's split: keyed on the child, the landing found no draft there, the part stayed
    ESCALATED and the model was told to run a review it has no tool for (critic over 6cbab15a, 2)."""
    with monkeypatch.context() as m:
        splits_before_the_draft_gate(m)
        e, part = _escalated()
    _the_gate_on_for(e, monkeypatch, ("g", "h"))
    issuer = str(e.graph.issuer_of(part.id))
    out = I.issuer_turn(e, part.id, "escalation", issuer, _llm=Answers({
        "move": "redecompose", "justification": "too big", "children": [
            {"name": "lexer", "covers": ["g"], "criteria": [criterion("kl", "it lexes")]},
            {"name": "parser", "covers": ["g"], "reads": ["lexer"], "replaces": ["root.part"],
             "criteria": [criterion("kp", "it parses")]}]}))
    e.wait_idle()
    assert out["status"] == "applied", out
    assert e.graph.get_state(part.id) in (State.CANCELLING, State.ABANDONED)
    assert all(admitted_over_its_review(e.graph, e.graph.get_task(TaskId(k))) for k in ("root.lexer", "root.parser"))
    e.stop()


def test_a_promotion_lands_whole_with_its_dep_and_its_re_assign(monkeypatch):
    """`promote` re-admits the parent's split, then declares the Dep and re-ASSIGNs the blocked node: landed by replaying
    the admission alone, both were lost (critic, 2). The move is made again, whole."""
    with monkeypatch.context() as m:
        splits_before_the_draft_gate(m)
        e = _blocked_plan()
    _the_gate_on_for(e, monkeypatch, ("a", "b"))
    lexer = {"name": "lexer", "description": "the lexer x parses with", "criteria": [criterion("l1", "it lexes")]}
    out = I.issuer_turn(e, TaskId("root.x"), "external", "lead",
                        _llm=Answers({"move": "promote", "child": lexer, "justification": "x needs a lexer"}))
    e.wait_idle()
    assert out["status"] == "applied", out
    assert admitted_over_its_review(e.graph, e.graph.get_task(TaskId("root.lexer")))
    assert ("root.lexer", "root.x") in {(str(d.from_id), str(d.to_id)) for d in e.get_dependencies()}
    assert e.graph.get_state(TaskId("root.x")) != State.BLOCKED, "the blocked node was not re-issued"
    e.stop()


# === whoever decomposes answers: ONE machine answer for every machine-made split, in any mode ===

def test_a_machine_split_nothing_holds_is_repaired_not_explored(monkeypatch):
    """A machine's split of a node already in work, its children held by nothing: its review's finding is answered by
    the machine's repair turn, landed — the turn was reached only where a plan question stood open in the draft, so
    here it found the question «gone» and EXPLOREd what L2 exists for (critic over f3f9ef8a)."""
    with monkeypatch.context() as m:
        splits_before_the_draft_gate(m)
        e = _blocked_plan()
    _the_gate_on_for(e, monkeypatch, ("a", "b"))
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Repaired(names=("a", "b")))
    e.issuer_verbs = I.Verbs(llm=lambda *a, **k: LexerReviser("insufficient", ("a", "b"), "l1", "l2"), busy=flight,
                             review=lambda en, n: TL.review_decomposition(en, n), refine=None)
    parent = e.graph.get_task(ROOT)
    lexer = {"name": "lexer", "description": "the lexer", "criteria": [criterion("l1", "it lexes")], "covers": ["a"]}
    ok, why = I.land_the_machines_move(e, ROOT, e.issuer_verbs,
                                       lambda: I._add_child(e, parent, "lead", {"child": lexer}, "a lexer", None))
    e.wait_idle()
    assert ok, why
    assert "l2" in {c.name for c in e.graph.get_task(TaskId("root.lexer")).spec.criteria}, "explored, not repaired"
    e.stop()


def test_a_semi_machine_executors_refine_lands_over_its_own_answers(monkeypatch):
    """Under SEMI the system's refine of a node its machine executor holds is a machine's split: its own moves answer
    its draft, as under AUTO — answered only `mode == AUTO`, it went back to the person as held (critic over 2ceba196)."""
    e = _with_the_machine(monkeypatch, Reviser("insufficient"), "semi")
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Repaired())
    with monkeypatch.context() as m:          # …the node its executor holds, made before (not this test's subject)
        splits_before_the_draft_gate(m)
        made = T.create_task(e, "root", {"description": GOAL, "criteria": _plan()["root_criteria"]})
    assert e.graph.get_task(ROOT) is not None, made
    with system_decides():                    # …the system's refine, as `issuer._refine` makes it
        out = TL.SYSTEM_TOOLS["auto_decompose"](e, root_id="root", spec={**_plan(), "scope": []}, open_plan=True,
                                                author=str(e.graph.get_task(ROOT).assignee))
    assert "held" not in out and not out.get("refused"), out
    assert {"c1", "c1b"} <= {c.name for c in e.graph.get_task(TaskId("root.core")).spec.criteria}, "its own repair"
    e.stop()


class LexerReviser(Checker):
    """The system's issuer answering the plan question over a split by repairing its new part `root.lexer`: its
    criterion `held` kept, `added` added."""

    def __init__(self, verdict, names, held="kl", added="kl2"):
        super().__init__(verdict, names)
        self.held, self.added = held, added

    def complete(self, prompt, context=None, **kw):
        if "# The question:" in prompt:
            return json.dumps({"move": "revise_child", "child_id": "root.lexer", "justification": "lexing is pinned",
                               "criteria": [criterion(self.held, "it lexes"),
                                            criterion(self.added, "it lexes comments")]})
        return super().complete(prompt, context, **kw)


def test_a_machine_moves_split_gets_its_repair_turn_not_an_exploration(monkeypatch):
    """A `redecompose` refused for its draft's review is answered by the same machine turn as an authoring: its finding
    repaired by the issuer's own move in the draft, landed — not explored at once (critic over 2ceba196)."""
    with monkeypatch.context() as m:
        splits_before_the_draft_gate(m)
        e, part = _escalated()
    _the_gate_on_for(e, monkeypatch, ("g", "h"))
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Repaired(names=("g", "h")))
    e.issuer_verbs = I.Verbs(llm=lambda *a, **k: LexerReviser("insufficient", ("g", "h")), busy=flight,
                             review=lambda en, n: TL.review_decomposition(en, n), refine=None)
    out = I.issuer_turn(e, part.id, "escalation", str(e.graph.issuer_of(part.id)), _llm=Answers({
        "move": "redecompose", "justification": "too big", "children": [
            {"name": "lexer", "covers": ["g"], "criteria": [criterion("kl", "it lexes")]},
            {"name": "parser", "covers": ["g"], "reads": ["lexer"], "replaces": ["root.part"],
             "criteria": [criterion("kp", "it parses")]}]}))
    e.wait_idle()
    assert out["status"] == "applied", out
    assert "kl2" in {c.name for c in e.graph.get_task(TaskId("root.lexer")).spec.criteria}, "the repair landed"
    e.stop()


def test_a_promotion_its_answers_repaired_lands_with_its_dep_and_its_re_assign(monkeypatch):
    """Where the machine's answers REPAIR the draft a `promote` made, the repaired split lands — and the rest of the move
    with it: landed by the split alone, the Dep and the re-ASSIGN were lost while it said `applied` (critic over
    674078ec, 2). Reached as every machine-made draft reaches its repair turn: nothing holds this split's children,
    and its findings were explored, never repaired."""
    with monkeypatch.context() as m:
        splits_before_the_draft_gate(m)
        e = _blocked_plan()
    _the_gate_on_for(e, monkeypatch, ("a", "b"))
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Repaired(names=("a", "b")))

    e.issuer_verbs = I.Verbs(llm=lambda *a, **k: LexerReviser("insufficient", ("a", "b"), "l1", "l2"), busy=flight,
                             review=lambda en, n: TL.review_decomposition(en, n), refine=None)
    lexer = {"name": "lexer", "description": "the lexer x parses with", "criteria": [criterion("l1", "it lexes")]}
    out = I.issuer_turn(e, TaskId("root.x"), "external", "lead",
                        _llm=Answers({"move": "promote", "child": lexer, "justification": "x needs a lexer"}))
    e.wait_idle()
    assert out["status"] == "applied", out
    assert "l2" in {c.name for c in e.graph.get_task(TaskId("root.lexer")).spec.criteria}, "the repair did not land"
    assert ("root.lexer", "root.x") in {(str(d.from_id), str(d.to_id)) for d in e.get_dependencies()}, "no Dep"
    assert e.graph.get_state(TaskId("root.x")) != State.BLOCKED, "the blocked node was not re-issued"
    e.stop()


class Silent(Checker):
    """A checker whose every reply is unreadable: a review with no verdict."""

    def complete(self, prompt, context=None, **kw):
        if "# The question:" in prompt:
            return super().complete(prompt, context, **kw)
        self.calls.append({"cost_usd": 0.0})
        return "sorry, I cannot"


def test_a_review_the_machine_cannot_have_is_read_again_then_goes_to_the_person(monkeypatch):
    """No review is not answered at once: the landing is kept and read again BY THE SYSTEM, a root's too. After
    NO_VERDICT_RUNS it is the person's to answer, as everything the machine cannot answer is: the machine never answers it
    itself. RED on c3759071: the machine explored it and the split landed."""
    e = _with_the_machine(monkeypatch, Silent())
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Silent())
    monkeypatch.setattr(I, "backoff", lambda w: 0.0)      # …the rounds are this test's subject, not their wait
    monkeypatch.setattr(I, "PACE_S", 0)
    out = TL.auto_decompose(e, GOAL, spec=_plan(), open_plan=True, assignee="exec-1")
    assert out.get("kept") and "could not be had" in out["reason"] and not _kids(e), out
    assert "read again by the system's issuer" in out["say"], out
    ledger = {}
    for _ in range(3 * I.NO_VERDICT_RUNS):
        issuer_sweep(e, _Roster(), lambda k: True, lambda *a, **k: None, threading.Semaphore(1), e.issuer_verbs,
                     ledger)
    assert not _kids(e) and not (e.drafts_review("root").get("disputes") or {})
    step = next(s for s in T.next_steps(e)["steps"] if s["task_id"] == "root")
    assert step["mine"] and "'no verdict'" in step["directive"], step
    e.stop()


def test_a_review_that_records_nothing_keeps_the_authoring(monkeypatch):
    """A review already running, or one that raised, recorded nothing: the landing keeps the authoring, nothing issued
    and no refusal out of it (critic over 2ceba196)."""
    e = _with_the_machine(monkeypatch, Issuer())
    monkeypatch.setattr(TL, "review_decomposition", lambda *a, **k: {"inflight": True})
    out = TL.auto_decompose(e, GOAL, spec=_plan(), open_plan=True, assignee="exec-1")
    assert out.get("kept") and "recorded nothing" in out["reason"] and not out.get("error"), out
    assert "root" in e.authorings.kept and not _kids(e)
    e.stop()


class PartGap(Checker):
    """A checker naming one undecided obligation of the part `k2`."""

    def complete(self, prompt, context=None, **kw):
        if "# ITS PARTS" in prompt and "## PART k2" in prompt:
            return '{"gaps": [{"part": "k2", "obligation": "it says why", "admits": "a silent part"}]}'
        return super().complete(prompt, context, **kw)


def test_an_abandoned_kept_draft_does_not_take_over_the_nodes_review(monkeypatch):
    """A kept draft's review is its own record: the standing split's review stays as it stands and current; once the
    draft is let go the node reads its own again (critic over 2ceba196)."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker())
    e = _engine()
    _root(e)
    TL.review_decomposition(e, "root", draft=True)
    _root(e)
    kid = {"description": "a part", "criteria": [criterion("k")]}
    TL.TOOLS["decompose"](e, "root", [{"task_id": "k", "assignee": "exec-1", "covers": ["counts", "errors"],
                                       "spec": kid}], accepted_risks=RISKS)
    TL.review_decomposition(e, "root", draft=True)
    TL.TOOLS["decompose"](e, "root", [{"task_id": "k", "assignee": "exec-1", "covers": ["counts", "errors"],
                                       "spec": kid}], accepted_risks=RISKS)
    standing, verified = e.get_critique(ROOT), e.graph.get_task(ROOT).verified
    TL.TOOLS["decompose"](e, "root", [{"task_id": "k2", "assignee": "exec-1", "covers": ["counts"], "spec": kid}],
                          accepted_risks=RISKS)
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: PartGap())
    TL.review_decomposition(e, "root", draft=True)
    assert e.open_l2_findings(ROOT, draft=True) == ["undecided: [k2] it says why"], "the draft's own findings, read while it is kept"
    assert e.get_critique(ROOT) == standing and e.graph.get_task(ROOT).verified is verified, "the draft took it over"
    e.drafts.drop(e.drafts.held(ROOT), "let go by the test")
    assert e.draft(ROOT) is None and e.open_l2_findings(ROOT, draft=True) == [], "a draft let go still reads as the node's"
    e.stop()


# === under AUTO the machine IS the decomposer: its answers go through the same doors, under the same bars, as anyone's
# (critic over fe4c98bc) ===

class CoreGap(Checker):
    """Every reading answered as `Checker` does, the split's naming one obligation of the part `core` no check decides."""

    def complete(self, prompt, context=None, **kw):
        if "# ITS PARTS" in prompt and "## PART root.core" in prompt:
            return '{"gaps": [{"part": "root.core", "obligation": "it counts empty input", "admits": "a crash on it"}]}'
        return super().complete(prompt, context, **kw)


class EachFinding(Checker):
    """The system's issuer disputing, with a fact, the one finding its turn names — `counts` where none is named."""

    def complete(self, prompt, context=None, **kw):
        if "# The question:" in prompt:
            key = prompt.split("ANSWERS ONE FINDING: `", 1)[1].split("`", 1)[0] if "ONE FINDING: `" in prompt else "counts"
            return json.dumps({"move": "dispute", "criterion": key, "justification": f"core's pinned check decides {key}"})
        return super().complete(prompt, context, **kw)


def test_each_finding_gets_its_own_turn(monkeypatch):
    e = _with_the_machine(monkeypatch, EachFinding("insufficient"))
    TL.auto_decompose(e, GOAL, spec=_plan(), open_plan=True, assignee="exec-1")
    said = e.get_critique(ROOT)["disputes"]
    assert set(said) == {"counts", "errors"}, said
    e.stop()


class Counting(Checker):
    """Counts every model call, whoever makes it."""


@pytest.mark.parametrize("mode", [None, "solo", "semi", "auto"])
@pytest.mark.parametrize("given", ["spec", "file"])
def test_a_plan_its_issuer_gives_whole_is_admitted_by_his_go(monkeypatch, mode, given):
    """The Level-2 review covers what the system's planner writes; a plan handed in whole — a closed `spec` or a plan
    file, E3's input — is admitted by the go, in every mode and with none, and no model is asked (the author,
    2026-12-04). RED on 56d99b6f: held for a review."""
    c = Counting("insufficient")
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: c)
    monkeypatch.setattr(R, "words_decided", lambda *a: ({}, ()))
    e = _engine(mode)
    if given == "spec":
        out = TL.auto_decompose(e, GOAL, spec=_plan(), user_said="go")
    else:
        out = TL.auto_decompose(e, plan=A.render(GOAL, _plan(), {}), user_said="go")
    assert _kids(e) and all(admitted_over_its_review(e.graph, k) for k in _kids(e)), out
    assert not c.calls, "a model was asked about a plan its issuer gave"
    assert "given whole by its issuer" in e.get_critique(ROOT)["disputes"]["no verdict"]["why"]
    e.stop()


def test_what_the_systems_planner_authors_is_still_reviewed(monkeypatch):
    """The other way: a plan the system may remake (`open_plan`) is its planner's product, and waits for its review."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient"))
    e = _engine()
    out = TL.auto_decompose(e, GOAL, spec=_plan(), open_plan=True, assignee="user")
    assert out.get("held") and not _kids(e) and e.open_l2_findings(ROOT, draft=True) == ["counts", "errors"], out
    e.stop()


# === a hold is its person's step, stored, bounded; a part's gap of the machine's own split is the machine's alone ===

class GoalGap(Checker):
    """A root's goal read: one obligation no check of its criteria decides, before and after its repairs."""

    def complete(self, prompt, context=None, **kw):
        if "AS ITS READING NAMED THEM" in prompt:
            return '{"decided": [], "open": [{"n": "1", "admits": "a crash on it"}]}'
        if words_asked(prompt):
            return json.dumps(words_read(prompt, [{"obligation": "it counts empty input", "admits": "a crash on it"}]))
        return super().complete(prompt, context, **kw)


def _held_root(monkeypatch, storage=None):
    """Under AUTO: a root's creation held over its goal's own gap."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: GoalGap())
    e = _engine() if storage is None else make_engine(storage, validate_signals=True, state_timeout=0)
    out = TL.auto_decompose(e, GOAL, spec=_plan(), open_plan=True, assignee="exec-1")
    assert e.graph.get_task(ROOT) is None and out.get("held"), out
    return e


def _restarted(e, monkeypatch):
    """A new engine over the same store: what memory held is gone."""
    e.stop()
    again = make_engine(storage=e._storage, validate_signals=True, state_timeout=0, check_interval=10_000)
    again.start()
    again.project_name = "p"
    again.workforce.publish_executor_pool({"exec-1": "p", "exec-2": "p"})   # …as its dispatcher publishes it at start
    return again


def test_a_held_root_is_its_persons_step_at_every_door_and_after_a_restart(monkeypatch):
    e = _restarted(_held_root(monkeypatch), monkeypatch)
    for out in (T.next_steps(e), TL.next_steps(e), TL.held_steps(e)):
        s = out["steps"][0]
        assert s["task_id"] == "root" and s["mine"] and s["persons"], out
        for lift in ("undecided: (goal1.1) it counts empty input", "dispute_finding(task_id=root", "land=true", "Until 20"):
            assert lift in s["directive"], (lift, s["directive"])
    assert first_step(e)["task_id"] == "root"
    assert "1 move(s) are yours" in TL.needs_its_customer(TL.next_steps(e))
    assert T.next_steps(e, actor="someone")["steps"][0]["mine"] is False
    assert I.open_questions(e) == [], "the machine has no answer to it, so it asks none"
    for key in e.open_l2_findings(ROOT, draft=True):
        T.dispute_finding(e, "root", key, "contact decides it: an empty file is counted at the run", draft=True)
    TL.auto_decompose(e, root_id="root", land=True)
    assert _kids(e) and not e.authorings.kept, T.next_steps(e)
    e.stop()


def test_a_held_root_is_bounded_and_its_lapse_is_said(monkeypatch):
    e = _held_root(monkeypatch)
    rec = e.authorings.kept_record("root")
    e.authorings.keep("root", rec["spec"], rec["request"], rec["build"], "user")
    assert e.authorings.kept_record("root")["until"] == rec["until"], "keeping it again moves no bound"
    e._storage.store_critique(TaskId("kept:root"), json.dumps({**rec, "until": "2020-01-01T00:00:00"}))
    out = T.next_steps(e)
    assert not out.get("steps") and "nothing of it was issued" in out["lapsed"][0], out
    assert TL.auto_decompose(e, root_id="root", land=True).get("refused")
    assert TL.auto_decompose(e, GOAL, spec=_plan(), open_plan=True).get("held") and T.next_steps(e)["steps"], "authored anew, held anew"
    e.stop()


class NamesItsCheck(EachFinding):
    """The system's issuer answering an obligation by naming the pinned check that decides it."""

    def complete(self, prompt, context=None, **kw):
        out = super().complete(prompt, context, **kw)
        return out.replace("core's pinned check decides", "core's pinned check c1 decides") if "# The question:" in prompt else out


class CoreGapWitnessed(CoreGap):
    """`CoreGap`, its witness running each falsifier through the checks it is shown and finding every one refused."""

    def complete(self, prompt, context=None, **kw):
        if R.WITNESS_MARK in prompt:
            names = re.findall(r"^- ((?:\[[\w.-]+\] )?[\w.-]+):", prompt.split(R.WITNESS_MARK)[0], re.M)
            n = len(re.findall(r"^\d+\. ", prompt.split(R.WITNESS_MARK)[1], re.M))
            return json.dumps({"results": [{"n": str(i + 1), "fails": names} for i in range(n)]})
        if R.CLAUSES_MARK in prompt:        # …a split it is not about: one clause per finding, told apart
            n = len(re.findall(r"^\d+\. ", prompt.split(R.CLAUSES_MARK)[1], re.M))
            return json.dumps({"items": [{"n": str(i + 1), "clauses": [{"clause": "the whole", "admits": f"it breaks {i}"}]}
                                         for i in range(n)]})
        return super().complete(prompt, context, **kw)


def test_a_parts_gap_of_the_machines_own_split_is_answered_by_its_turn(monkeypatch):
    """…as a claim of the check it names, closed where the witness finds that check refusing its falsifier — never a
    discharge on the machine's word (docs/notes/L2_CLOSING_DESIGN.md)."""
    issuer = NamesItsCheck()
    e = _with_the_machine(monkeypatch, issuer)
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: CoreGapWitnessed())
    out = TL.auto_decompose(e, GOAL, spec=_plan(), open_plan=True, assignee="exec-1")
    assert _kids(e) and not out.get("held"), out
    closed = {g["obligation"]: g for g in e.get_critique(ROOT)["closed"]}["[root.core] it counts empty input"]
    assert (closed["by"], closed["claimed_by"]) == (["c1", "counts", "errors", "i1"], "owner"), closed
    assert not e.authorings.kept and all(s.get("action") != "review" for s in T.next_steps(e)["steps"])
    e.stop()


def test_an_answer_made_before_the_model_layer_cut_the_landing_is_not_asked_again(monkeypatch):
    class Cut(Checker):
        """Answers the first finding; the model layer refuses every later one."""
        turns = []

        def complete(self, prompt, context=None, **kw):
            if "# The question:" in prompt:
                self.turns.append("counts" if "ANSWERS ONE FINDING: `counts`" in prompt else "errors")
                if self.turns[-1] == "errors":
                    raise I.Unavailable("rate limit")
                return json.dumps({"move": "dispute", "criterion": "counts", "justification": "core's check decides counts"})
            return super().complete(prompt, context, **kw)
    e = _with_the_machine(monkeypatch, Cut("insufficient"))
    monkeypatch.setattr(I, "backoff", lambda w: 0.0)
    monkeypatch.setattr(I, "PACE_S", 0)
    TL.auto_decompose(e, GOAL, spec=_plan(), open_plan=True, assignee="exec-1")
    assert "has its plan written and kept" in str(T.next_steps(e).get("in_flight")), T.next_steps(e)
    ledger = {}
    for _ in range(4):
        issuer_sweep(e, _Roster(), lambda k: True, lambda *a, **k: None, threading.Semaphore(1), e.issuer_verbs, ledger)
    assert Cut.turns.count("counts") == 1 and Cut.turns.count("errors") > 1, Cut.turns
    assert e.open_l2_findings(ROOT, draft=True) == ["errors"] and not _kids(e)
    e.stop()


def test_a_go_refused_over_a_check_keeps_the_authoring(monkeypatch):
    """The plan was written and paid for: refused, it is kept as its person's step, no sweep lands it past its refusal, and
    `land` runs its checks again. CONTROL: run the go before `keep` → nothing is kept, red."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker())
    e, bad = _engine(), ["the go is refused: a check of `core` cannot run on any work"]
    monkeypatch.setattr(TL, "checks_over_the_base", lambda *a: (_ for _ in ()).throw(ValueError(bad[0])) if bad else {})
    out = TL.TOOLS["auto_decompose"](e, GOAL, spec=_plan(), assignee="exec-1", executor="exec-2")
    assert "cannot run" in out["error"] and "root" in e.authorings.kept, out
    assert e.lands_kept("root") is None and (ROOT, "plan") not in I.open_questions(e)
    step = next(s for s in T.next_steps(e, actor="user")["steps"] if s["task_id"] == "root")
    assert "cannot run" in step["directive"]
    assert "cannot run" in TL.TOOLS["auto_decompose"](e, root_id="root", land=True)["error"]
    bad.clear()
    TL.TOOLS["auto_decompose"](e, root_id="root", land=True)
    assert _kids(e) and not e.authorings.kept
    e.stop()


def test_the_runtime_shows_the_named_projects_gate():
    """CONTROL: the server's switch in `/api/runtime` → red."""
    e = _engine()
    e._storage.store_setting("l2_gate", "0")
    client = TestClient(create_app(e))
    assert client.get("/api/runtime?project=p").json()["l2_gate"] is False
    assert client.get("/api/runtime").json()["l2_gate"] is True
    e.stop()
