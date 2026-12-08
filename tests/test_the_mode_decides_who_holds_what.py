"""The MODE is the user's one choice of who holds which nodes — and a lock, not a default.

SOLO: the user-agent holds everything. SEMI: it holds the goal, the system its parts. AUTO: the system holds every
node, the root included, and the user-agent is the goal's customer — the root's ISSUER — who does not intervene. What a
mode decides is a default the go may override (docs/notes/MODE_ON_THE_NODE.md): no depth boundary — below the go each
node's parts are its holder's, a machine's going to another executor — and the doors refuse a move the mode gave to the
system.
"""
from __future__ import annotations

import contextlib
import dataclasses as _dc
import json
import threading

import pytest

from tests.support import splits_before_the_draft_gate

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.config import SYSTEM
from gfso import issuer as I
from gfso.decompose.build import build_graph_live
from gfso.delegate import ISSUER_VERBS
from gfso.decompose.extract import extract_spec
from gfso.sessions import run_consent
from gfso.roster import AgentRegistry
from gfso.core.protocol.procedure import probe_id
from gfso.engine.validation import fits_one_session
from gfso.core.handlers.structural import risks_naming_own_criteria
from gfso.core.types import register_of, AgentId, Criteria, Mode, Probe, Register, Signal, SignalData, State, TaskId
from tests.support import (first_step, signalled, issuer_sweep, DENIAL_ENTRY, criterion, instrument_passes, make_engine, REGISTER,
                           held_monotonic)

_RISK = REGISTER


def _engine(mode=None, boundary=None):
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    e.workforce.publish_executor_pool({"exec-1": "p", "exec-2": "p", "elsewhere": "other-project"})
    if mode is not None:
        e.set_mode(mode, boundary, AgentId("user"))
    return e


def _kid(task_id, covers, *criteria, description=""):
    """A child as `decompose` takes it: its contract and the parent criteria it carries."""
    return {"task_id": task_id, "covers": list(covers),
            "spec": {"description": description or task_id, "criteria": list(criteria)}}


def _admit(e, parent, *kids):
    """The split admitted whole (§11.5), its register written with it by its decomposer (§9.2)."""
    out = T.TOOLS["decompose"](e, parent, list(kids), accepted_risks=_RISK)
    e.wait_idle()
    return out


def _goal(e, kid_holder=None):
    """…the part held as its go names it (`kid_holder`), else by the default: its parent's holder's, or another
    executor under a machine's (`Engine.del_at`) — never by a record."""
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]})
    _admit(e, "root", {**_kid("kid", ["g"], criterion("k", "K holds"), description="a part"),
                       **({"assignee": kid_holder} if kid_holder else {})})
    return e.graph.get_task(TaskId("root")), e.graph.get_task(TaskId("kid"))


#: `h`'s pin (`pinned("h")`) shown without the work.
_DERIVED_H = {"criterion": "h", "probe": "check h", "derived_by": "echo it holds"}


def _uncarried(e, issuer):
    """A plan question the canon's way: the admitted root revised by its plan's issuer to add `h`, which no child
    carries — a hole after admission is a flag on the plan (§12.10), never a refused admission (§11.5). Under AUTO its
    pin is derived without the work (`off_the_goal`)."""
    ok, why = I.apply_move(e, TaskId("root"), "plan", issuer, {"move": "add_criterion", "justification": "goal",
                                                                "criteria": [criterion("h", "H holds")],
                                                                "derivations": [_DERIVED_H]})
    assert ok, why
    e.wait_idle()


def test_with_no_mode_nothing_changes():
    e = _engine()
    root, kid = _goal(e)
    assert (str(root.assignee), str(kid.assignee)) == ("user", "user")
    assert str(e.graph.issuer_of(TaskId("root"))) == "user"


def test_auto_hands_every_node_to_the_system_and_keeps_the_customer_as_the_roots_issuer():
    """…the root's issuer is the system party acting for the customer (§10.4's autonomous level), never its executor."""
    e = _engine(Mode.AUTO)
    root, kid = _goal(e)
    assert str(root.assignee) == "exec-1"
    assert str(kid.assignee) == "exec-2", "a child under its own parent's executor would have no seam"
    assert str(e.graph.issuer_of(TaskId("root"))) == SYSTEM, \
        "the root's executor would be its own issuer — answering its own disputes (§10.3)"
    assert "elsewhere" not in {str(a) for a in e.workforce.executor_pool()}, "another project's executor"


def test_auto_refuses_the_customers_moves_below_the_goal():
    e = _engine(Mode.AUTO)
    _goal(e)
    out = TL.TOOLS["edit_criteria"](e, "kid", [criterion("k", "K, easier")])
    assert out.get("error") and "machine's role" in out["error"], out      # …the role's, not a mode's (§10.4)
    # the refusal must not hand the customer the mode as ITS way out: measured live, the AUTO customer
    # read "To take control back, set_mode(...)", switched the mode itself and held the project
    assert "set_mode" not in out["error"] and "ask" in out["error"], out
    out = TL.TOOLS["signal"](e, "kid", "CANCEL", "user", reason="I changed my mind")
    assert out.get("error") and "machine's role" in out["error"], "the customer's own signal is a move on the work"


def test_semi_leaves_the_holder_its_issuer_moves_and_takes_the_childrens_splits():
    e = _engine(Mode.SEMI)
    root, kid = _goal(e, "exec-1")              # …the go hands the part to a machine: no record does
    assert (str(root.assignee), str(kid.assignee)) == ("user", "exec-1")
    # the child's CONTRACT is the holder's (it is the child's issuer) …
    out = TL.TOOLS["edit_criteria"](e, "kid", [criterion("k", "K, stated sharper")])
    assert not out.get("error") or "machine's role" not in str(out.get("error")), out
    # … its SPLIT is its executor's, the system's
    out = TL.TOOLS["create_task"](e, "grandkid", {"description": "deeper",
                                                  "criteria": [criterion("x", "X")]}, parent_id="kid")
    assert out.get("error") and "machine's role" in out["error"], out


def test_a_name_that_breaks_a_machines_seam_is_refused_not_obeyed():
    """Under a node the system holds, its parts go to another of the project's executors — never the person, never the
    parent's own Del: an executor under itself would verify its own work (§10.3). A person's or an agent's node is
    split as its holder names, whatever the depth."""
    e = _engine(Mode.AUTO)
    root, kid = _goal(e)
    assert (str(root.assignee), str(kid.assignee)) == ("exec-1", "exec-2")
    for name in ("user", "exec-2"):
        with pytest.raises(ValueError, match="exec-1"):
            T.del_by_mode(e, "kid", name)
    assert str(T.del_by_mode(e, "kid", None)) == "exec-1"
    solo = _engine(Mode.SOLO)
    _goal(solo)
    assert str(T.del_by_mode(solo, "kid", "exec-2")) == "exec-2" and str(T.del_by_mode(solo, "kid", None)) == "user"


class _FakeLLM:
    def __init__(self, payload):
        self._text = "```json\n" + json.dumps(payload) + "\n```"
        self.calls, self.packets = [], []

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        self.packets.append(user)
        self.calls.append({"duration_ms": 1, "output_tokens": 1})
        return signalled(self, self._text)

    def complete(self, prompt, context=""):
        return self.run_agent(context, prompt, ())

    def tag_last(self, stage):
        self.calls[-1]["stage"] = stage


def test_under_auto_the_system_answers_the_roots_questions_and_may_not_narrow_its_criteria():
    e = _engine(Mode.AUTO)
    root, _ = _goal(e)
    assert I.system_mover(e, _Roster(), TaskId("root"), "escalation") == SYSTEM, \
        "under AUTO the system moves for the customer"
    spec = I.spec_with(root, [{"name": "g", "description": "G, loosened", "check": [
        {"behaviour": "b", "command": "test -d . && echo 0", "expect": "0"}]}])
    assert I.narrowing_at_the_root(e, root, spec), "a reworded root criterion is a narrowed contract"
    kept = I.spec_with(root, [{"name": c.name, "description": c.description,
                               "check": [{"behaviour": p.behaviour, "command": p.command,
                                          "expect": p.expect} for p in c.check]}
                              for c in root.spec.criteria]
                       + [{"name": "extra", "description": "E", "check": [
                           {"behaviour": "b", "command": "test -d . && echo 0", "expect": "0"}]}])
    assert I.narrowing_at_the_root(e, root, kept) is None, "adding to the goal is allowed"


def test_under_auto_an_accepted_dispute_re_pins_a_root_probe_and_keeps_the_users_words():
    """The root's probe of «Comment handling» expected 5 tokens where its own text gives 6; the machine issuer accepted
    with the probe corrected eight times, the answer was cut to additions and read as «changed nothing», and the root
    closed by count (AUTO haiku sql_database, 2026-10-14). The text is the user's word; the probe is the issuer's."""
    e = _engine(Mode.AUTO)
    two = {"name": "h", "description": "H holds", "check": criterion("h")["check"] * 2}
    two["check"] = [{**p, "command": f"{p['command']} # {i}"} for i, p in enumerate(two["check"])]
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds"), two]})
    _admit(e, "root", _kid("kid", ["g", "h"], criterion("k", "K holds"), description="a part"))
    stored_h = [p.command for p in e.graph.get_task("root").spec.criteria[1].check]
    T.signal(e, "root", "ACCEPT", "exec-1")
    T.signal(e, "root", "CHALLENGE", "exec-1", reason="g's pinned probe expects what g's own text refutes")
    e.wait_idle()
    probe = {"behaviour": "b", "command": "test -d . && echo 6", "expect": "6"}
    llm = _FakeLLM({"decision": "accept", "justification": "the probe's expected output contradicts g's text",
                    "criteria": [{"name": "g", "description": "G, loosened", "check": [probe]},
                                 {"name": "h", "description": "H holds", "check": [probe]}],
                    # the 6 the user's own text gives, computed without the work (`underived_at_the_root`)
                    "derivations": [{"criterion": "g", "probe": probe["command"], "derived_by": "expr 2 \\* 3"},
                                    {"criterion": "g", "probe": "check g", "derived_by": "expr 2 \\* 3"}]})
    out = I.answer_the_challenge(e, TaskId("root"), "user", _llm=llm)
    e.wait_idle()
    t = e.graph.get_task("root")
    assert out["status"] == "accepted", out
    assert t.state == State.OFFERED, "the corrected contract is re-consented (Inv-1)"
    g, h = t.spec.criteria[:2]
    assert [p.command for p in g.check] == [probe["command"]], "the disputed probe was re-pinned"
    assert g.description == "G holds", "the user's word stands, whatever the answer says"
    assert [p.command for p in h.check] == stored_h, "a criterion nobody disputed keeps its probes"
    # a re-issue answers no dispute: it re-pins nothing at the root
    ok, why = I._reassign(e, t, "user", {"criteria": [{"name": "g", "description": "G holds", "check": [
        {"behaviour": "b", "command": "test -d . && echo ok", "expect": "ok"}]}]}, "re-issue", None)
    assert [p.command for p in e.graph.get_task("root").spec.criteria[0].check] == [probe["command"]], (ok, why)


def test_a_challenge_after_a_fail_questions_the_criteria_that_fail_cited():
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [
        criterion("Comment handling in lexical analysis", "comments skipped"), criterion("other", "O")]})
    _admit(e, "root", _kid("kid", ["Comment handling in lexical analysis", "other"], criterion("k", "K")))
    T.signal(e, "root", "ACCEPT", "exec-1")
    T.signal(e, "root", "DELIVER", "exec-1", result="r")
    T.signal(e, "root", "FAIL", "user", failed_criteria=["Comment handling in lexical analysis"])
    T.signal(e, "root", "CHALLENGE", "exec-1", reason="the comment handling probe contradicts the lexer's")
    e.wait_idle()
    assert I.questioned(e, e.graph.get_task("root")) == {"Comment handling in lexical analysis"}


def test_under_semi_the_holder_keeps_its_discretion():
    e = _engine(Mode.SEMI)
    _goal(e, "exec-1")
    assert I.system_mover(e, _Roster(), TaskId("kid"), "dispute") is None, \
        "the child's issuer is the holder; answering its dispute is the holder's move"
    assert I.system_mover(e, _Roster(), TaskId("kid"), "repair") == "exec-1", \
        "the child's split is its executor's"


def test_no_re_issue_out_of_escalated_is_counted_at_the_auto_root(monkeypatch):
    """§12.15 Φ3: "ESCALATED's re-ASSIGN unmakes no settlement and is not counted: a counter there would, exhausted, leave
    the owner of a live goal only CANCEL or silence". The AUTO root included: each version ends by its deadline and the
    bounds (Φ2), spend by the account's limit. A contract changing only the date stands at every visit, and the issuer is
    never told a count."""
    e = _engine(Mode.AUTO)
    _goal(e)
    monkeypatch.setattr(I, "seam_keeping_executor", lambda engine, task, other: task.assignee)
    for n in range(4):
        root = e.graph.get_task(TaskId("root"))
        ok, why = I._reassign(e, root, str(e.graph.issuer_of(root.id)), {"extend_hours": 24}, "more time", None)
        assert ok, (n, why)
    monkeypatch.setattr(I, "_still_open", lambda *a: True)          # the node stands ESCALATED
    asked = []
    monkeypatch.setattr(I, "issuer_turn", lambda *a, refusal="", **k: asked.append(refusal) or {"status": "applied"})
    I.settle(e, _Roster(), TaskId("root"), "escalation", "exec-1", verbs=None)
    assert asked and "none reached a verdict" not in asked[0], asked


def test_the_issuers_questions_are_answered_from_contact_and_the_splits_are_not(monkeypatch, tmp_path):
    """What failed or what blocks is a fact of the workspace, so the issuer's questions — the dispute, the escalation,
    the external block, the parked node — are asked where the node's work is; the split's questions are the
    executor's planning over the map and are asked as before."""
    e = _engine(Mode.AUTO)
    _goal(e)
    monkeypatch.setattr(I, "_still_open", lambda *a: True)
    asked = []
    monkeypatch.setattr(I, "issuer_turn", lambda *a, where=None, **k: asked.append(where) or {"status": "applied"})
    verbs = I.Verbs(llm=None, busy=lambda *a: contextlib.nullcontext(), review=None, refine=None,
                    place=lambda engine, agents, node: str(tmp_path))
    for q in ("dispute", "escalation", "external", "parked", "repair"):
        I.settle(e, _Roster(), TaskId("kid"), q, "exec-1", verbs=verbs)
    assert asked == [str(tmp_path)] * 4 + [None], asked


def test_a_system_held_parent_gives_its_own_consent(tmp_path):
    e = _engine(Mode.AUTO)
    _goal(e)
    assert e.graph.get_state(TaskId("root")) == State.OFFERED
    roster = _Roster()
    roster._ids = {k: {**v, "workdir": str(tmp_path)} for k, v in roster._ids.items()}   # …no repository: its consent makes no place
    out = run_consent(e, TaskId("root"), "exec-1", roster,
                      _llm=_FakeLLM({"decision": "accept", "reason": "the split carries it"}))
    e.wait_idle()
    assert out["status"] == "accepted", out
    assert e.graph.get_state(TaskId("root")) == State.EXECUTING


def test_with_no_mode_the_system_answers_none_of_the_persons_disputes():
    """Not at a seam he issues — Del names the role's holder, and the system holds none there (§10.1) — nor at a node
    its own issuer executes, which has no counterparty to its dispute (§10.3)."""
    e = _engine()
    _goal(e)
    _admit(e, "root", {**_kid("seam", ["g"], criterion("s", "S holds")), "assignee": "exec-1"})
    assert I.system_mover(e, _Roster(), TaskId("seam"), "dispute") is None, "the system answered the person's dispute"
    assert I.system_mover(e, _Roster(), TaskId("kid"), "dispute") is None, "the system answered its holder's own dispute"
    assert I.system_mover(e, _Roster(), TaskId("seam"), "escalation") is None,         "a solo user's escalation is theirs to decide; the system must not write or close their contract"


def test_a_switched_and_restored_mode_leaves_a_different_record():
    e = _engine(Mode.AUTO)
    first = e.mode()
    e.set_mode(Mode.SOLO, None, AgentId("user"))
    e.set_mode(Mode.AUTO, None, AgentId("user"))
    assert e.mode() != first and e.mode()["seq"] == first["seq"] + 2


def test_a_restated_criterion_keeps_what_the_answer_did_not_speak_to():
    e = _engine()
    root, _ = _goal(e)
    glued = _dc.replace(root.spec, criteria=root.spec.criteria + (
        _dc.replace(root.spec.criteria[0], name="dep__x", depends_on=TaskId("kid")),))
    task = _dc.replace(root, spec=glued)
    spec = I.spec_with(task, [{"name": "g", "description": "G, restated", "check": [
        {"behaviour": "b", "command": "test -d . && echo 0", "expect": "0"}]}])
    assert [c.name for c in spec.criteria] == ["g", "dep__x"], "the Dep glue would be severed silently"


def test_one_node_is_asked_one_question_at_a_time():
    e = _engine(Mode.AUTO)
    _goal(e)
    nodes = [str(n) for n, _ in I.open_questions(e)]
    assert len(nodes) == len(set(nodes))


def test_a_review_that_left_no_verdict_is_not_progress(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")                          # the gate this question is about
    e = _engine(Mode.AUTO)
    _goal(e)
    e.wait_idle()
    assert not e.split_holes(TaskId("root")), "precondition: only the Level-2 verdict is missing"
    assert (TaskId("root"), "plan") in I.open_questions(e), "the plan gate holds the children"
    verbs = I.Verbs(llm=None, busy=None, review=lambda engine, node: {}, refine=None)
    with pytest.raises(I.Unavailable):
        # neither progress nor the issuer's failure: the model layer did not answer, and the node is
        # asked again later, uncounted (a rate limit must not close a goal)
        I.settle(e, _Roster(), TaskId("root"), "plan", "exec-1", verbs)


def test_a_restated_probe_keeps_its_pinned_inputs():
    e = _engine()
    root, _ = _goal(e)
    c = root.spec.criteria[0]
    pinned = _dc.replace(c, check=(_dc.replace(c.check[0], inputs=(("in.txt", "x"),)),))
    task = _dc.replace(root, spec=_dc.replace(root.spec, criteria=(pinned,)))
    p = pinned.check[0]
    spec = I.spec_with(task, [{"name": c.name, "description": "restated", "check": [
        {"behaviour": p.behaviour, "command": p.command, "expect": p.expect}]}])
    assert spec.criteria[0].check[0].inputs == (("in.txt", "x"),), "the corpus would be dropped"


def test_with_no_mode_a_registered_issuers_node_is_not_the_systems_to_decide():
    e = _engine()
    _goal(e)
    assert I.system_mover(e, _Roster(), TaskId("root"), "plan") is None
    assert I.system_mover(e, _Roster(), TaskId("root"), "escalation") is None


class _Roster:
    """The two registered executors of this project, as the dispatcher's roster answers."""
    _ids = {"exec-1": {"kind": "llm-executor", "project": "p", "workdir": "."},
            "exec-2": {"kind": "llm-executor", "project": "p", "workdir": "."}}

    def get(self, agent_id):
        return self._ids.get(str(agent_id))

    def list(self):
        return dict(self._ids)


def test_the_decomposer_challenges_a_defect_of_its_own_packet_to_the_packets_issuer():
    """§11.5, §9.7: a plan-gate defect sourced in the node's OWN contract is no split's to repair — the decomposer's
    report of it is a CHALLENGE to the packet's issuer. A system-held parent had no such move between its consent
    and its delivery round: its plan question offered split moves and a dispute of the finding only."""
    e = _engine(Mode.AUTO)
    _goal(e)
    _admit(e, "kid", _kid("kid.a", ["k"], criterion("a", "A holds")))
    kid = TaskId("kid")
    mover = I.system_mover(e, _Roster(), kid, "plan")
    assert mover == str(e.graph.get_task(kid).assignee), "the plan question is the node's executor's"
    assert I.apply_move(e, kid, "plan", mover, {"move": "challenge", "justification": ""})[0] is False, \
        "a challenge names what is defective"
    ok, why = I.apply_move(e, kid, "plan", mover, {"move": "challenge", "items": ["k"],
                                                   "justification": "k cannot be decided by any procedure"})
    assert ok, why
    e.wait_idle()
    assert e.graph.get_task(kid).state == State.CHALLENGED
    assert (e.challenge_reason(kid) or "").startswith("[k] ")
    assert dict(I.open_questions(e)).get(kid) == "dispute", "the packet's issuer now owes the answer"
    assert I.system_mover(e, _Roster(), kid, "dispute") == str(e.graph.issuer_of(kid)) != mover


def test_a_rejected_challenge_is_seen_and_spends_the_plans_budget():
    """Rejected, the challenge returns the node to the same findings: unseen by the next plan turn and ending the plan
    episode, it was raised again without end where the issuer is a holder no machine budget bounds (critic, 2026-10-07:
    14 rounds, nothing spent)."""
    e = _engine(Mode.AUTO)
    _goal(e)
    _admit(e, "kid", _kid("kid.a", ["k"], criterion("a", "A holds")))
    kid = TaskId("kid")
    mover = I.system_mover(e, _Roster(), kid, "plan")
    assert I.apply_move(e, kid, "plan", mover, {"move": "challenge", "items": ["k"],
                                                "justification": "k cannot be decided"})[0]
    e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.REJECT_CHALLENGE, task_id=kid,
                                  source=AgentId(str(e.graph.issuer_of(kid))), justification="k is decided by its probe"))
    e.wait_idle()
    ctx = I.issuer_context(e, kid, "plan")
    assert "k cannot be decided" in ctx and "k is decided by its probe" in ctx
    I.apply_move(e, kid, "plan", mover, {"move": "challenge", "items": ["k"], "justification": "second try"})
    e.wait_idle()
    issuer = str(e.graph.issuer_of(kid))
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT_CHALLENGE, task_id=kid, source=AgentId(issuer),
                                  new_spec=e.graph.get_task(kid).spec))
    e.wait_idle()
    assert "REJECTED" not in I.issuer_context(e, kid, "plan"), "an answered, re-versioned contract is no longer that one"


def test_the_issuers_context_builds_on_a_real_tree_for_every_question():
    """The context read a field no Spec has (`mappings`) — on any node with a parent or children it
    raised before the model was ever called, so no machine issuer answered in a real graph."""
    e = _engine(Mode.AUTO)
    _goal(e)
    e.wait_idle()
    for node in ("root", "kid"):
        for q in I.QUESTIONS:
            assert "# The question" in I.issuer_context(e, TaskId(node), q)


def test_a_question_whose_answers_keep_failing_is_asked_rarely_never_muted(tmp_path):
    """A model call that does not complete is not the issuer's decision and closes nothing. Muting the
    node after a count of such settles latched on its generation: an outage of under an hour silenced
    every later question — a dispute, an escalation — and the node's bounds then cancelled the goal.
    The wait doubles up to a cap instead; after it passes, the node is asked again."""
    e, agents = _auto_goal(tmp_path)
    task = e.graph.get_task(TaskId("root"))
    q = next(q for t, q in I.open_questions(e) if str(t) == "root")
    gen = f"root#{task.iteration}#{task.reopens}#{q}"   # the ledger keys a node version AND its question
    asked = []

    def claim(key):
        asked.append(key)
        return False                      # never run: the test is about whether it is ASKED

    I.answer_open_questions(e, agents, claim, None, None, None, {gen: (50, 0.0, 0)})
    assert asked == ["q:root"], "however many settles failed, the question is asked once its wait passed"
    assert I.backoff(50) == I.MAX_BACKOFF_S and I.backoff(0) == I.BACKOFF_S


def _sweeps(e, agents, settles, monkeypatch):
    """Run one sweep per scripted settle outcome, each past the backoff the last one left; return the ledger."""
    script = iter(settles)
    monkeypatch.setattr(I, "settle", lambda *a, **k: next(script))
    ledger, cap = {}, threading.Semaphore(1)
    for _ in settles:
        issuer_sweep(e, agents, lambda k: True, lambda *a, **k: None, cap, None, ledger)
        e.wait_idle()
        ledger.update({g: (w, 0.0, n) for g, (w, _, n) in ledger.items()})
    return ledger


def _auto_goal(tmp_path):
    e = _engine(Mode.AUTO)
    _goal(e)
    _uncarried(e, str(e.graph.issuer_of(TaskId("kid"))))
    agents = AgentRegistry(path=str(tmp_path / "agents.json"))
    agents.register("exec-1", "llm-executor", workdir=str(tmp_path))
    return e, agents


def test_no_count_of_answers_closes_a_node_its_clock_does(tmp_path, monkeypatch):
    """The machine issuer CANCELled a node — the AUTO root, the user's live goal — after three settles that moved
    nothing or twelve answers to one question; on GB_sql_database (2026-10-14/15) every such close hid the engine's
    own refusals of a correct move. §12.15 Φ3: "the counters are not finiteness devices" — a node no answer moves is
    asked again after its backoff and ends by its clock (Φ1/Φ2), never by a count."""
    e, agents = _auto_goal(tmp_path)
    state = e.graph.get_state(TaskId("root"))
    for st in ("unproductive", "refused", "unparsed", "unavailable"):
        ledger = _sweeps(e, agents, [{"status": st}] * 15, monkeypatch)
        assert e.graph.get_state(TaskId("root")) == state, f"{st} answers closed the node"
    assert max(w for w, _, _ in ledger.values()) == 15, "a settle no model answered backs the question off"
    fix, dispute = {"status": "applied", "kind": "fix"}, {"status": "applied", "kind": "fix", "move": "dispute"}
    _sweeps(e, agents, [fix, dispute] * 15, monkeypatch)
    assert e.graph.get_state(TaskId("root")) == state, "applied answers closed the node"


def _served(e, agents, settles, monkeypatch, closes_after=(), waits=None, settle=None):
    """Sweep once per scripted settle, the clock never moving; return how many were served. The answers whose index
    is in `closes_after` close their question (its plan episode ends): the read after them finds it gone, the next
    sweep open again (a child re-issued). With `waits`, the clock moves past each wait and the wait each answer left
    is appended there."""
    script, reads, real = iter(settles), {"left": 0}, I.open_questions
    monkeypatch.setattr(I, "settle", settle or (lambda *a, **k: next(script)))

    def questions(eng):
        reads["left"] -= 1
        return [] if reads["left"] == 0 else real(eng)      # the sweep's own read first, the answer's second
    monkeypatch.setattr(I, "open_questions", questions)
    ledger, cap, served = {}, threading.Semaphore(1), []
    now = held_monotonic(monkeypatch, I) if waits is not None else None
    for k in range(len(settles)):
        reads["left"] = 2 if len(served) in closes_after else -1
        served += issuer_sweep(e, agents, lambda key: True, lambda *a, **kw: None, cap, None, ledger)
        if waits is not None:
            waits.append(max(0, round(max(nb for _, nb, _ in ledger.values()) - now)))
            ledger.update({g: (w, 0.0, n) for g, (w, _, n) in ledger.items()})
    return len(served)


def test_an_answer_that_leaves_its_question_open_waits_past_the_free_count(tmp_path, monkeypatch):
    """A question its own answer brings straight back was asked at the model's latency for a whole version once no
    count closed it (critic, 2026-10-15: 200 settles in 200 sweeps). Past FREE_ANSWERS such an answer waits; nothing
    closes."""
    e, agents = _auto_goal(tmp_path)
    fix = {"status": "applied", "kind": "fix"}
    assert _served(e, agents, [fix] * (I.FREE_ANSWERS + 5), monkeypatch) == I.FREE_ANSWERS + 1
    assert e.graph.get_state(TaskId("root")) != State.CANCELLING


def test_an_answer_that_came_and_moved_nothing_is_not_backed_off_as_a_failed_transport(tmp_path, monkeypatch):
    """A refusal names its own correction; backed off as a transport that failed, the next answer waited 2, 4, 8, 16,
    32 min — an AUTO root's dispute sat CHALLENGED 81 min, 62 of them idle (GB_sql_database_tmvpo1976). An answer that
    came paces at the model's latency (PACE_S) while free; past FREE_ANSWERS it waits; a settle no model answered still
    doubles."""
    e, agents = _auto_goal(tmp_path)
    waits = []
    _served(e, agents, [{"status": "refused"}] * (I.FREE_ANSWERS + 2), monkeypatch, waits=waits)
    assert set(waits[:I.FREE_ANSWERS]) == {I.PACE_S}, waits
    assert waits[I.FREE_ANSWERS] > I.PACE_S and waits[I.FREE_ANSWERS + 1] > waits[I.FREE_ANSWERS], waits
    waits = []
    _served(e, agents, [{"status": "unavailable"}] * 3, monkeypatch, waits=waits)
    assert waits == [I.BACKOFF_S, 2 * I.BACKOFF_S, 4 * I.BACKOFF_S], waits
    assert e.graph.get_state(TaskId("root")) != State.CANCELLING


def test_a_converging_plan_is_never_slowed(tmp_path, monkeypatch):
    """The rate counted every applied answer per node and never reset: a plan converging over episodes, its reviews
    and its disputes, waited 14–26 h in the critic's replay (2026-10-15). Reviews and disputes are not counted, and a
    question that closed starts the count over."""
    e, agents = _auto_goal(tmp_path)
    fix, review = {"status": "applied", "kind": "fix"}, {"status": "applied", "kind": "review"}
    dispute = dict(fix, move="dispute")
    n = I.FREE_ANSWERS                    # as many fixes as one episode takes free, a review and a dispute after each
    assert _served(e, agents, [fix, review, dispute] * n, monkeypatch) == 3 * n, "reviews and disputes were counted"
    per_episode = [fix] * (I.FREE_ANSWERS - 1) + [review]
    closes = {k * I.FREE_ANSWERS + I.FREE_ANSWERS - 1 for k in range(3)}
    assert _served(e, agents, per_episode * 3, monkeypatch, closes) == 3 * I.FREE_ANSWERS, "a closed question kept its count"
    # …and past the free count the pace lies ONCE per fix and its read, after the read (the read is owed at once,
    # GB_c_compiler_tnl51c552): as the engine does it, a fix stales the review and the review makes it current; a
    # dispute waits nothing
    due = {"now": False}
    script = iter([fix] * (I.FREE_ANSWERS + 1) + [review, dispute])

    def settle(*a, **k):
        out = next(script)
        due["now"] = out is fix
        return out
    monkeypatch.setattr(I, "review_due", lambda en, tid: due["now"])
    waits = []
    _served(e, agents, [None] * (I.FREE_ANSWERS + 3), monkeypatch, waits=waits, settle=settle)
    assert waits[-3] <= 0 and waits[-2] > 0 and waits[-1] == 0, ("the pace was not laid once, after the read", waits[-3:])

def test_the_machine_issuer_may_not_dispute_a_finding_already_disputed():
    """A dispute of a finding already disputed closes nothing; uncounted, it could be paid for without end."""
    e = _engine(Mode.AUTO)
    root, kid = _goal(e)
    e._graph._storage.store_critique(TaskId("root"), json.dumps({
        "semantic_covered": False, "criteria_verdicts": [{"criterion": "g", "verdict": "sufficient"}],
        "conflicts": [{"between": ["kid", "root"], "why": "f1"}, {"between": ["kid", "root"], "why": "f2"}]}))
    r = e._graph.get_task(TaskId("root"))
    r.verified = True
    e._graph.save_task(r)
    (first, *_) = e.open_l2_findings(TaskId("root"), draft=True)
    assert I.apply_move(e, TaskId("root"), "plan", "user", {"move": "dispute", "criterion": first,
                                                              "justification": "wrong"})[0]
    done, why = I.apply_move(e, TaskId("root"), "plan", "user", {"move": "dispute", "criterion": first,
                                                                   "justification": "wrong again"})
    assert not done and "already disputed" in why, why


def test_a_finding_already_disputed_is_not_disputed_again_under_another_spelling():
    """Two findings that differ only by a dash: the issuer's own near-match and the engine's exact match
    were two rules for one key, and a disputed key passed both — the dispute "applied" every time, open
    findings unchanged, nothing counted (critic round 7). One resolver: a disputed finding is refused."""
    e = _engine(Mode.AUTO)
    _goal(e)
    e._graph._storage.store_critique(TaskId("root"), json.dumps({
        "semantic_covered": False, "criteria_verdicts": [{"criterion": "g", "verdict": "sufficient"}],
        "conflicts": [{"between": ["kid", "root"], "why": "writes x-y"},
                      {"between": ["kid", "root"], "why": "writes x—y"}]}))
    r = e._graph.get_task(TaskId("root"))
    r.verified = True
    e._graph.save_task(r)
    f1, f2 = e.open_l2_findings(TaskId("root"), draft=True)
    assert I.apply_move(e, TaskId("root"), "plan", "user", {"move": "dispute", "criterion": f1,
                                                              "justification": "wrong"})[0]
    done, why = I.apply_move(e, TaskId("root"), "plan", "user", {"move": "dispute", "criterion": f1,
                                                                   "justification": "wrong again"})
    assert not done and "already disputed" in why, why
    assert e.open_l2_findings(TaskId("root"), draft=True) == [f2], "the other finding took a dispute written for this one"


def test_a_reassign_the_mode_refuses_names_a_lift_the_caller_can_make():
    """`reassign` takes a name it cannot leave out, and the refusal told it to leave the name out
    (critic round 10). It names the executors the machine's seam admits."""
    e = _engine(Mode.AUTO)
    _goal(e)
    with pytest.raises(ValueError, match="exec-2"):
        T.reassign(e, "kid", "user")


def test_the_plan_question_carries_what_holders_decided_on_and_not_what_they_did_not():
    """Measured against a holder on one graph (2026-09-25, one plan decision, 4 forks): asked what the decision
    rested on, it named the review's findings WITH reasons and the children's whole contracts — the context gave
    keys and names — and did not use the deadline or the rework count; a repair still reads what failed."""
    e = _engine(Mode.AUTO)
    _goal(e)
    ctx = I.issuer_context(e, TaskId("root"), "plan")
    assert "K holds" in ctx, "the child's criterion text"
    assert "no current review of this version of the plan" in ctx, "⊥ printed as none"
    assert "deadline" not in ctx and "rework" not in ctx and "# What happened" not in ctx
    assert "# The goal" not in ctx, "a root's goal is its own description"
    e._graph._storage.store_critique(TaskId("root"), json.dumps({
        "semantic_covered": False, "criteria_verdicts": [{"criterion": "g", "verdict": "insufficient",
                                                          "why": "K does not entail G"}]}))
    r = e._graph.get_task(TaskId("root"))
    r.verified = True
    e._graph.save_task(r)
    assert "`g` — K does not entail G" in I.issuer_context(e, TaskId("root"), "plan")
    assert "rework" in I.issuer_context(e, TaskId("kid"), "escalation"), "the escalation still reads the trail"
    assert "# What happened" in I.issuer_context(e, TaskId("root"), "repair"), "a repair reads what failed"


def _run_child(e, kid):
    """The system's executor takes, delivers and has the child passed on an independent verdict."""
    who = str(e.graph.get_task(TaskId(kid)).assignee)
    for s, kw in ((Signal.ACCEPT, {}), (Signal.DELIVER, {"result": "done"})):
        e.send_signal_sync(SignalData(signal=s, task_id=TaskId(kid), source=AgentId(who), **kw))
        e.wait_idle()
    instrument_passes(e, TaskId(kid))
    TL.TOOLS["signal"](e, kid, "PASS", str(e.graph.issuer_of(TaskId(kid))))
    e.wait_idle()


def test_the_machine_issuer_can_reshape_a_split_whose_children_need_each_other(monkeypatch):
    """Measured live (AUTO json_parser): a child BLOCKed on a sibling that already depended on it, the Dep cycle
    froze every sibling, and the issuer's only moves added to a child — it restated one unchanged, refused, and
    looped. The canon's re-decomposition drops the issued child (§11.5) and covers around it."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "the goal",
                                       "criteria": [criterion("g", "G holds"), criterion("h", "H holds")]})
    _admit(e, "root", _kid("a", ["g"], criterion("ka", "A holds")),
           _kid("b", ["h"], criterion("kb", "B holds"), criterion("dep__a", "reads a's result", depends_on="a")))
    wa, wb = (str(e.graph.get_task(TaskId(k)).assignee) for k in ("a", "b"))
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("a"), source=AgentId(wa)))
    e.send_signal_sync(SignalData(signal=Signal.BLOCK, task_id=TaskId("a"), source=AgentId(wa), reason="needs b",
                                  blocker_task_ids=(TaskId("b"),)))
    e.wait_idle()
    # the BLOCK's record is provisional, not an edge of E_Dep (§15.5): the plan is not frozen over it — the
    # split's issuer is asked to repair its ORDER, which contact refuted
    assert not any("cycle" in h.details for h in e.split_holes(TaskId("root")))
    assert (TaskId("a"), "external") in I.open_questions(e)
    assert "`a` needs `b`" in I.issuer_context(e, TaskId("a"), "external")
    issuer = str(e.graph.issuer_of(TaskId("b")))
    ok, why = I.apply_move(e, TaskId("root"), "repair", issuer, {"move": "revise_child", "child_id": "b",
                           "criteria": [criterion("kb", "B holds")], "justification": "drop the loop"})
    assert not ok and "drop_child" in why, why
    assert I.apply_move(e, TaskId("root"), "repair", issuer, {"move": "drop_child", "child_id": "b",
                        "justification": "a and b need each other"})[0]
    e.send_signal_sync(SignalData(signal=Signal.CONFIRM_CANCEL, task_id=TaskId("b"), source=AgentId(wb)))
    e.wait_idle()
    ok, why = I.apply_move(e, TaskId("root"), "plan", issuer, {"move": "add_child", "justification": "b, no loop",
                           "child": {"name": "b", "description": "b", "criteria": [criterion("kb", "B holds")],
                                     "covers": ["h"]}})
    assert ok, why
    rb = e.graph.get_task(TaskId("root.b"))
    assert I.apply_move(e, TaskId("root"), "plan", issuer, {"move": "drop_child", "child_id": "root.b",
                        "justification": "cut wrong again"})[0]
    e.send_signal_sync(SignalData(signal=Signal.CONFIRM_CANCEL, task_id=TaskId("root.b"),
                                  source=AgentId(str(rb.assignee))))
    e.wait_idle()
    ok, why = I.apply_move(e, TaskId("root"), "plan", issuer, {"move": "add_child", "justification": "again",
                           "child": {"name": "b", "description": "b", "criteria": [criterion("kb", "B holds")],
                                     "covers": ["h"]}})
    assert ok and e.graph.get_task(TaskId("root.b_2")) is not None, why   # a dropped child's id does not block the name
    # the re-admission covering around the dropped child carried no mapping onto it (§12.6: out of the plan)
    assert e.split_holes(TaskId("root")) == []
    assert ("h", "root.b") not in {(m.criterion_name, str(m.child_id))
                                   for m in e.graph.get_task(TaskId("root")).criterion_mappings}
    assert not I.apply_move(e, TaskId("root"), "plan", issuer, {"move": "drop_child", "child_id": "b",
                            "justification": "again"})[0], "a settled child stays in the split"


def test_a_reshape_never_dissolves_the_split(monkeypatch):
    """Dropping every child turned the root into a leaf its own executor then worked whole (critic round 19)."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "the goal",
                                       "criteria": [criterion("g", "G holds"), criterion("h", "H holds")]})
    _admit(e, "root", *(_kid(k, [c], criterion(f"k{k}", "it holds")) for k, c in (("a", "g"), ("b", "h"))))
    issuer = str(e.graph.issuer_of(TaskId("a")))
    assert I.apply_move(e, TaskId("root"), "plan", issuer, {"move": "drop_child", "child_id": "a",
                        "justification": "reshape"})[0]
    ok, why = I.apply_move(e, TaskId("root"), "plan", issuer, {"move": "drop_child", "child_id": "b",
                           "justification": "and the other"})
    assert not ok and "last active child" in why, why


def test_a_replacement_named_like_a_drop_still_closing_takes_a_fresh_id(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "the goal",
                                       "criteria": [criterion("g", "G holds"), criterion("h", "H holds")]})
    _admit(e, "root", *(_kid(k, [c], criterion("k" + k[-1], "it holds"))
                        for k, c in (("root.a", "g"), ("root.b", "h"))))
    issuer = str(e.graph.issuer_of(TaskId("root.a")))
    assert I.apply_move(e, TaskId("root"), "plan", issuer, {"move": "drop_child", "child_id": "root.b",
                        "justification": "reshape"})[0]
    assert e.graph.get_state(TaskId("root.b")) == State.CANCELLING
    ok, why = I.apply_move(e, TaskId("root"), "plan", issuer, {"move": "add_child", "justification": "again",
                           "child": {"name": "b", "description": "b", "criteria": [criterion("kb", "B holds")],
                                     "covers": ["h"]}})
    assert ok and e.graph.get_task(TaskId("root.b_2")) is not None, why


def test_a_child_the_issuer_adds_declares_the_siblings_it_reads(monkeypatch):
    """A machine-added child that checks its siblings' work could not write the Dep (Ch. 2) and could only
    BLOCK on them — measured live, the BLOCKs closed a cycle and froze the plan."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]})
    _admit(e, "root", _kid("root.a", ["g"], criterion("ka", "A holds"), description="a"))
    issuer = str(e.graph.issuer_of(TaskId("root.a")))
    _uncarried(e, issuer)                                  # the hole the new child covers
    bad, why = I.apply_move(e, TaskId("root"), "plan", issuer, {"move": "add_child", "justification": "whole",
                            "child": {"name": "guard", "description": "checks the whole", "reads": ["root.zz"],
                                      "criteria": [criterion("kg", "the whole holds")], "covers": ["h"]}})
    assert not bad and "not an active child" in why
    ok, why = I.apply_move(e, TaskId("root"), "plan", issuer, {"move": "add_child", "justification": "whole",
                           "child": {"name": "guard", "description": "checks the whole", "reads": ["root.a"],
                                     "criteria": [criterion("kg", "the whole holds")], "covers": ["h"]}})
    assert ok, why
    assert ("root.a", "root.guard") in {(str(d.from_id), str(d.to_id)) for d in e.get_dependencies()
                                        if not d.provisional}


def test_the_issuers_answer_language_is_pinned_to_the_users_own_sentence():
    """"The language the goal is written in" left it to inference: an English goal got a German plan answer, and
    German criteria in the user's goal. The instruction quotes the user's opening sentence instead."""
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "Build the parser. Then the rest.",
                                       "criteria": [criterion("g", "G holds")]})
    _admit(e, "root", _kid("kid", ["g"], criterion("k", "K holds"), description="a part"))
    ctx = I.issuer_context(e, TaskId("kid"), "escalation")
    assert "same language as this sentence the user wrote: «Build the parser.»" in ctx


def test_the_issuer_maps_a_new_criterion_to_the_child_that_already_carries_it(monkeypatch):
    """After an add_criterion the issuer had no move to map an existing child: it restated the child, was
    refused, and looped (measured live)."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _engine(Mode.AUTO)
    _goal(e)
    issuer = str(e.graph.issuer_of(TaskId("kid")))
    _uncarried(e, issuer)
    assert any("h" in x.details for x in e.split_holes(TaskId("root")))
    ok, why = I.apply_move(e, TaskId("root"), "plan", issuer, {"move": "revise_child", "child_id": "kid",
                           "covers": ["h"], "justification": "kid decides h already"})
    assert ok, why
    e.wait_idle()
    assert e.split_holes(TaskId("root")) == []


def test_the_system_can_take_a_criterion_naming_entry_out_of_the_splits_own_register():
    """A CHECK-4 hole on the root's register — an entry naming the root's own criterion — had no plan move that
    reaches it: the machine answered `revise_child` eighteen times and ran out (AUTO json_parser, 2026-09-27).
    `drop_risk` removes such entries and nothing else: adding would narrow the user's goal at an AUTO root.
    Canon v4.1 §11.5: the split's register "changes only by a re-admission", so no door now writes such an entry into
    an admitted split — the hole is a row written BEHIND that gate, as an older build left it, and `drop_risk`'s own
    write is a re-admission the battery passes once the entry is out."""
    e = _engine(Mode.AUTO)
    good = {"item": "a host kills the process mid-parse", "predictability": "EXTRAORDINARY",
            "justification": "no precedent here", "invalidation_condition": "one occurs", "p": 0.01,
            "impact": "the parse is retried"}
    _goal(e)
    t = e._graph.get_task(TaskId("root"))      # behind the gate: the entry naming `g` in the split's own register
    t.register = Register(T._accepted_risks_from([good, {"item": "g may fail on deep input",
                                                         "predictability": "EXTRAORDINARY"}, DENIAL_ENTRY]))
    e._graph.save_task(t)
    e._recompute_checks(TaskId("root"))
    assert any(h["check"].startswith("CHECK-4") for h in T.list_holes(e)["holes"])
    root = e.graph.get_task(TaskId("root"))
    assert "g may fail on deep input" in I.issuer_context(e, TaskId("root"), "plan")     # in view, root included
    assert not I.MOVES["drop_risk"](e, root, "exec-1", {"items": [good["item"]]}, "", None)[0]   # not flagged
    ok, why = I.MOVES["drop_risk"](e, root, "exec-1", {"items": ["g may fail on deep input"]}, "why", None)
    assert ok, why
    assert [n.item for n in register_of(e.graph.get_task(TaskId("root"))).items if not n.denial] == [good["item"]]
    assert not any(h["check"].startswith("CHECK-4") for h in T.list_holes(e)["holes"])


def _split(fits: bool, whole: bool = True) -> dict:
    kid = lambda i: {"id": i, "name": i, "description": i, "volume": "~150 lines, 4 checks",
                     "fits_one_session": fits,
                     "criteria": [criterion(f"{i}_ok", f"{i} holds")]}
    return {"name": "g", "root_criteria": [criterion("g", "G holds")], "subtasks": [kid("a"), kid("b")],
            "mappings": [{"criterion": "g", "child_id": "a"}, {"criterion": "g", "child_id": "b"}],
            "deps": [], "accepted_risks": _RISK, "scope": [],
            "whole_volume": "~300 lines, 9 checks", "whole_fits_one_session": whole}


def test_under_auto_a_split_one_session_carries_stays_with_its_executor_and_the_seam_is_at_its_top():
    """κ bounds executing and checking (§3.7); below it the executor presents one result (§10.3). A split the
    decomposer estimated to fit one session of the executor keeps the parent's Del — no seam, no validation and
    no wait per piece — and the same goal as a leaf of a larger plan would get the same answer. The judgement
    is kept beside the contract and read back by a refine round."""
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "accepted_risks": _RISK,
                                       "criteria": [criterion("g", "G holds")]})
    e.wait_idle()
    build_graph_live(_split(True), "the goal", e, assignee=str(e.graph.get_task(TaskId("root")).assignee))
    kids = e.graph.get_active_children(TaskId("root"))
    assert {str(k.assignee) for k in kids} == {str(e.graph.get_task(TaskId("root")).assignee)}
    assert fits_one_session(e.graph, TaskId("root"))
    assert not e.observed_here(kids[0].id) and e.observed_here(TaskId("root"))
    got = extract_spec(e)
    assert got["whole_fits_one_session"] is True and got["subtasks"][0]["fits_one_session"] is True


def test_under_auto_a_split_past_one_session_puts_a_seam_on_every_piece():
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "accepted_risks": _RISK,
                                       "criteria": [criterion("g", "G holds")]})
    e.wait_idle()
    root_del = str(e.graph.get_task(TaskId("root")).assignee)
    build_graph_live(_split(True, whole=False), "the goal", e, assignee=root_del)
    kids = e.graph.get_active_children(TaskId("root"))
    assert all(str(k.assignee) != root_del for k in kids)
    assert all(e.observed_here(k.id) for k in kids)


def test_a_register_entry_naming_a_new_criterion_is_reported_not_a_hole(monkeypatch):
    """C9-MOVES after K8: the issuer adds criterion `h` while the split's register already names `h`. The one hole is
    coverage (CHECK-1); the entry naming `h` is reported by CHECK-4, not refused — a risk to the outcome a criterion
    states names it (§9.4), and no entry retires a criterion, which the verdict door refuses (Inv-2, §9.2). So
    `add_child` alone lifts the hole, and `drop_risk` stays an available move."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _engine(Mode.AUTO)
    _goal(e)
    names_h = {"item": "h may misbehave on empty input", "predictability": "EXTRAORDINARY",
               "justification": "no precedent here", "invalidation_condition": "one occurs", "p": 0.01,
               "impact": "a retry"}
    T.TOOLS["decompose"](e, "root", [_kid("a", ["g"], criterion("ka", "A holds"))],
                         accepted_risks=_RISK + [names_h])
    e.wait_idle()
    root = e.graph.get_task(TaskId("root"))
    actor = str(root.assignee)
    assert I.MOVES["add_criterion"](e, root, actor, {"criteria": [criterion("h", "H holds")],
                                                       "derivations": [_DERIVED_H]}, "the goal grew", None)[0]
    e.wait_idle()
    holes = {h["check"].split(":")[0] for h in T.list_holes(e, "root")["holes"]}
    assert holes == {"CHECK-1"}, holes
    root = e.graph.get_task(TaskId("root"))
    child = {"name": "h part", "description": "carries h", "criteria": [criterion("kh", "H part holds")], "covers": ["h"]}
    ok, why = I.MOVES["add_child"](e, root, actor, {"child": child}, "cover h", None)
    assert ok, why
    e.wait_idle()
    assert not T.list_holes(e, "root")["holes"]
    root = e.graph.get_task(TaskId("root"))
    assert names_h["item"] in risks_naming_own_criteria(root)
    ok, why = I.MOVES["drop_risk"](e, root, actor, {"items": [names_h["item"]]}, "names h", None)
    assert ok, why
    e.stop()


def test_a_dispute_rejected_without_contact_is_not_a_reason_to_close_the_node(tmp_path):
    """A rejection whose run used no shell is refused — and is not one of the answers that close a node: the dispute
    is not adjudicated yet. Counted as unproductive, three such sweeps cancelled the node whose challenge nobody had
    run (critic over session a597fc08) — `head`'s end, sooner."""
    e = _engine(Mode.AUTO)
    _goal(e)
    agents = AgentRegistry(path=str(tmp_path / "agents.json"))
    for a in ("exec-1", "exec-2"):
        agents.register(a, "llm-executor", workdir=str(tmp_path))
    ex = str(e.graph.get_task(TaskId("kid")).assignee)
    T.signal(e, "kid", "ACCEPT", ex)
    T.signal(e, "kid", "CHALLENGE", ex, reason="criterion k: the oracle prints its own path")
    e.wait_idle()

    class _NoShell:
        def __init__(self):
            self.calls, self.last_tool_calls = [], {}

        def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
            self.calls.append({})
            self.last_tool_calls = {"Read": 1}
            return '```json\n{"decision": "reject", "justification": "gnulib strips the directory"}\n```'

        def tag_last(self, stage):
            pass

    verbs = I.Verbs(llm=lambda m: _NoShell(), busy=lambda *a: contextlib.nullcontext(), review=None, refine=None,
                    place=lambda engine, agents, node: str(tmp_path))
    ledger, cap = {}, threading.Semaphore(1)
    for _ in range(4):
        issuer_sweep(e, agents, lambda k: True, lambda *a, **k: None, cap, verbs, ledger)
        e.wait_idle()
        ledger.update({g: (w, 0.0, n) for g, (w, _, n) in ledger.items()})     # past the backoff
    assert e.graph.get_state(TaskId("kid")) == State.CHALLENGED, "the dispute still stands, the node is not closed"


def test_a_child_the_issuer_added_is_found_under_the_name_it_gave():
    """The machine issuer added `root_parser_executor_memory`, stored as `root.root_parser_executor_memory`, then named it
    back without the prefix and was refused twice — "not a child of root" — until the root closed by count
    (GB_sql_database_tmwsep280, 2026-10-15)."""
    e = _engine(Mode.AUTO)
    _goal(e)
    ok, why = I.apply_move(e, TaskId("root"), "plan", "exec-1", {"move": "add_child", "justification": "j", "child": {
        "name": "root_mem", "description": "memory", "covers": ["g"], "criteria": [criterion("m", "M holds")]}})
    assert ok, why
    e.wait_idle()
    assert e.graph.get_task(TaskId("root.root_mem")) is not None
    ok, why = I.apply_move(e, TaskId("root"), "plan", "exec-1",
                           {"move": "drop_child", "justification": "j", "child_id": "root_mem"})
    assert ok, why


def test_a_name_dropped_and_added_again_finds_the_live_child():
    e = _engine(Mode.AUTO)
    _goal(e)
    add = lambda: I.apply_move(e, TaskId("root"), "plan", "exec-1", {"move": "add_child", "justification": "j", "child": {
        "name": "a", "description": "a part", "covers": ["g"], "criteria": [criterion("m", "M holds")]}})
    assert add()[0]
    e.wait_idle()
    assert I.apply_move(e, TaskId("root"), "plan", "exec-1", {"move": "drop_child", "justification": "j", "child_id": "a"})[0]
    e.wait_idle()
    assert add()[0]
    e.wait_idle()
    assert I._child_ref(e, e.graph.get_task(TaskId("root")), "a") == "root.a_2"


def test_a_new_child_reads_a_sibling_named_without_its_parent():
    """`reads: [D1, D2, D3]` for `root.D1`… was "not an active child of root" and, with two more such answers, closed the
    root by count (GB_sql_database_tmx1h7240, 2026-10-15)."""
    e = _engine(Mode.AUTO)
    _goal(e)
    add = lambda child: I.apply_move(e, TaskId("root"), "plan", "exec-1",
                                     {"move": "add_child", "justification": "j", "child": child})
    assert add({"name": "part2", "description": "a part", "covers": ["g"], "criteria": [criterion("p", "P")]})[0]
    e.wait_idle()
    ok, why = add({"name": "glue", "description": "reads the part", "covers": ["g"], "reads": ["part2"],
                   "criteria": [criterion("r", "R holds")]})
    assert ok, why


@pytest.mark.parametrize("drop", [["root.D3", "root.d4", "root.D5"], []])
def test_a_sibling_the_same_act_adds_is_read_under_the_id_it_will_have(drop, monkeypatch):
    """The machine issuer's reshape dropped root.D3/d4/D5 and added `D3_Parser`, `D4_ExpressionEvaluator`, `D5_Executor`,
    the last reading `root.D3_Parser` — stored `root.d3_parser`, so the answer was refused on one letter's case
    (GB_sql_database_tmx1h7240, 2026-10-15). Read as the sibling it names — never as the old `root.D3` beside it."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]})
    kids = []
    for tid, name in [("root.D1", "Lexer"), ("root.D2", "Storage"), ("root.D3", "Parser — SQL to AST"),
                      ("root.d4", "D4"), ("root.D5", "Executor")]:
        k = _kid(tid, ["g"], criterion("k" + tid[-1], tid + " holds"))
        k["spec"]["name"] = name
        kids.append(k)
    _admit(e, "root", *kids)
    root = e.graph.get_task(TaskId("root"))
    new = lambda name, reads: {"name": name, "description": name, "covers": ["g"], "reads": reads,
                               "criteria": [criterion("c_" + name, name + " holds")]}
    ok, why = I.MOVES["reshape"](e, root, str(root.assignee), {"drop": drop, "children": [
        new("D3_Parser", ["root.D1"]), new("D4_ExpressionEvaluator", []),
        new("D5_Executor", ["root.D3_Parser", "root.D2"])]}, "j", None)
    assert ok, why
    e.wait_idle()
    deps = [str(x.from_id) for x in e.graph.declared_edges(TaskId("root.d5_executor"))]
    assert sorted(deps) == ["root.D2", "root.d3_parser"], deps
    e.stop()


def test_the_machines_own_split_is_not_refused_as_the_customers_move(tmp_path, monkeypatch):
    """Bound to the door registry, the issuer's `refine` went through AUTO's customer lock: a part whose split was owed
    ("does not fit one session") was refused on every attempt, silently, and sat OFFERED to its timeout, 2 h 35 min
    (AUTO haiku coreutils, GB_coreutils_tn73sy660, root.tr). The split is the system's move here, not the customer's."""
    e, agents = _auto_goal(tmp_path)
    seen = {}
    monkeypatch.setitem(TL.SYSTEM_TOOLS, "auto_decompose", lambda engine, **kw: seen.update(kw) or {"ok": True})
    out = ISSUER_VERBS.refine(e, "kid")
    assert "customer" not in str(out) and seen.get("root_id") == "kid", out


def test_an_obligation_is_disputed_below_the_root_only_by_naming_a_check_that_stands():
    """A reason naming no check closed an unprobed requirement on a model's word (critic over the residue's move); one
    naming a check is a claim the next review's witness hears, never a discharge on its word
    (docs/notes/L2_CLOSING_DESIGN.md)."""
    e = _engine(Mode.AUTO)
    root, kid = _goal(e)
    k = e._graph.get_task(kid.id)
    probe = Probe("reads", "cat a", "a")
    k.spec = _dc.replace(k.spec, criteria=(Criteria("reads", "reads a", check=(probe,)), *k.spec.criteria))
    k.verified = True
    e._graph.save_task(k)
    e._graph._storage.store_critique(k.id, json.dumps({
        "semantic_covered": False, "undecided_obligations": [{"obligation": "no shelling out", "admits": "a disguise"}]}))
    move = {"move": "dispute", "criterion": "undecided: no shelling out"}
    done, why = I.apply_move(e, k.id, "plan", "user", {**move, "justification": "residue of NO_SUCH_CHECK"})
    assert not done and "naming the pinned check" in why, why
    assert I.apply_move(e, k.id, "plan", "user", {**move, "justification": f"residue of {probe_id('reads', probe)}"})[0]
    assert e.open_l2_findings(k.id, draft=True) == ["undecided: no shelling out"], "a claim discharged on the machine's word"
    assert e.get_critique(k.id)["claims"]["undecided: no shelling out"]["by"] == ["reads"]


@pytest.fixture(autouse=True)
def _splits_before_the_draft_gate(monkeypatch):
    """This file reads the hold over a split admitted before its draft's review gated the admission."""
    splits_before_the_draft_gate(monkeypatch)
