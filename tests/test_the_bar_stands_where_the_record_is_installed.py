"""The bar stands where a split's record or a root's packet is installed (`Engine._over_its_review`), so every act that
changes what a Level-2 review reads passes it, whichever door it came by; what waits there is its author's, kept apart from
every other act, and its findings are answered by whoever decomposes or issues, or his person (§9.7, §11.5, §12.16).

CONTROL: drop `_packet_over_its_review` from `_refuse_before_the_queue` → the signals' tests are red; drop
`carried_findings` from `review_decomposition` → the edit's tests; key a draft by its node alone (`Drafts.id`) → the
separate-acts tests; drop `answers_for` from `dispute_review_finding` → the stranger's; return the dispute's answer past
`land_the_machines_move` → the disputed root's."""
import dataclasses
import json
from types import SimpleNamespace

import pytest

import gfso.critic.runner as R

import gfso.tools as T
import gfso.tools_llm as TL
from gfso import issuer as I
from gfso.config import CALLER
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from gfso.engine.validation import DraftUnreviewed
from tests.support import words_asked, words_read, criterion, make_engine
from tests.test_a_split_is_admitted_over_its_answered_review import (Checker, RISKS, ROOT, _a_mapping, _accept, _admitted,
                                                                     _decompose, _kid, _review, _revised, _two,
                                                                     engine, _gate_on)  # noqa: F401
from tests.test_every_authoring_lands_through_the_gate import _engine as _project

WHY = "k1's pinned check reads the very output this criterion names"


# === every door: what is no admission meets the same bar ===

def test_a_root_posed_by_a_bare_signal_is_read_as_any(monkeypatch):
    """RED on 68003baa: an ASSIGN sent as a signal created the root unread."""
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    spec = T._spec_from({"description": "the goal", "criteria": [criterion("g1"), criterion("g2")]})
    sd = SignalData(signal=Signal.ASSIGN, task_id=ROOT, source=AgentId("user"), assignee=AgentId("user"), spec=spec)
    with pytest.raises(DraftUnreviewed):
        e.signalled(sd)
    assert e.graph.get_task(ROOT) is None
    _review(e, monkeypatch, Checker())
    e.signalled(sd)
    e.wait_idle()
    assert e.graph.get_task(ROOT) is not None and e.draft(ROOT) is None
    e.stop()


def test_a_child_returned_to_its_split_by_a_reopen_meets_the_bar(engine, monkeypatch):
    """A dropped part's reopen changes the split as a new child does. RED on 68003baa: it went in unread."""
    _two(engine, monkeypatch)
    engine.send_signal_sync(SignalData(signal=Signal.CANCEL, task_id=TaskId("k2"), source=AgentId("user"), reason="not needed"))
    engine.send_signal_sync(SignalData(signal=Signal.CONFIRM_CANCEL, task_id=TaskId("k2"), source=AgentId("user"), reason="done"))
    engine.wait_idle()
    assert engine.graph.get_state(TaskId("k2")) == State.ABANDONED
    assert engine.reopen_refusal(TaskId("k2")) is None
    with pytest.raises(DraftUnreviewed):
        engine.reopen(TaskId("k2"), AgentId("user"))
    assert engine.graph.get_state(TaskId("k2")) == State.ABANDONED


@pytest.mark.parametrize("remove", [False, True])
def test_a_dependency_waits_for_its_review_and_its_answer_says_what_is_true(engine, monkeypatch, remove):
    """RED on 68003baa: the edge went in unread, and the answer told its author to review it afterwards."""
    _two(engine, monkeypatch)
    act = lambda: T.add_dependency(engine, "k1", "k2", glue="k2 reads what k1 prints", agent="user")
    edges = lambda: {(str(d.from_id), str(d.to_id)) for d in engine.graph.declared_edges(TaskId("k2"))}
    for made in ([act] if not remove else [act, lambda: T.remove_dependency(engine, "k1", "k2", agent="user")]):
        was = edges()
        with pytest.raises(DraftUnreviewed):
            made()
        assert edges() == was
        _review(engine, monkeypatch, Checker())
        out = made()
        assert out["ok"] and edges() != was and "plan_verdict_staled" not in out, out
        assert engine.execution_blocked_by(TaskId("k1")) is None
    assert "admitted to execution until" not in (T.remove_dependency.__doc__ or "")


def test_a_childs_plain_revision_stays_free(engine, monkeypatch):
    """§12.10. CONTROL: gate a re-ASSIGN of a standing child → red."""
    _two(engine, monkeypatch)
    k1 = engine.graph.get_task(TaskId("k1"))
    engine.revise(k1.id, dataclasses.replace(k1.spec, description="part 1, said better"), AgentId("user"))
    assert engine.graph.get_task(TaskId("k1")).spec.description == "part 1, said better"


# === a changed draft keeps its findings and its answers ===

def test_an_edit_elsewhere_wipes_no_finding_and_no_answer(engine, monkeypatch):
    """g1 is read over k1 alone: a part added for g2 answers nothing of it. RED on 68003baa: a checker that now said
    «sufficient» of everything emptied the list."""
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1"))
    _review(engine, monkeypatch, Checker("insufficient"))
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1"), _kid("2"))
    _review(engine, monkeypatch, Checker())
    assert engine.open_l2_findings(ROOT, draft=True) == ["g1"], "g2's read moved and was read again; g1's stands"
    T.dispute_finding(engine, "root", "g1", WHY, agent="user", draft=True)
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1"), _kid("2"), _kid("3"))
    _review(engine, monkeypatch, Checker("insufficient"))
    assert engine.open_l2_findings(ROOT, draft=True) == [] and "g1" in engine.drafts_review(ROOT)["disputes"], "its answer stands too"


def test_only_the_changed_part_is_read_again(engine, monkeypatch):
    class Seeing(Checker):
        """Keeps what the parts' reading was shown."""
        seen: list = []

        def complete(self, prompt, context=None, **kw):
            if "# ITS PARTS" in prompt:
                self.seen.append([k for k in ("k1", "k2") if f"## PART {k}" in prompt])
            return super().complete(prompt, context, **kw)
    for kids in ((_kid("1"),), (_kid("1"), _kid("2"))):
        with pytest.raises(DraftUnreviewed):
            _decompose(engine, *kids)
        _review(engine, monkeypatch, Seeing())
    n = R.SUFFICIENCY_READINGS        # …each review's readings, unioned, show the parts it reads and no other
    assert Seeing.seen == [["k1"]] * n + [["k2"]] * n


# === whose: a draft is its author's and its act's ===

def _as(name: str):
    return SimpleNamespace(name=name, signs_as=(name,), via="token", a_page=False, how="a token", lift=None)


@pytest.fixture
def caller():
    """The party of the call being served."""
    tokens = []
    yield lambda name: tokens.append(CALLER.set(_as(name)))
    for t in reversed(tokens):
        CALLER.reset(t)


def test_a_strangers_act_is_refused_and_keeps_nothing(engine, monkeypatch, caller):
    """RED on 68003baa: it replaced the draft its decomposer had answered."""
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1"))
    _review(engine, monkeypatch, Checker())
    caller("mallory")
    with pytest.raises(ValueError, match="nothing is kept"):
        _decompose(engine, _kid("1"), _kid("2"))
    assert engine.open_l2_findings(ROOT, draft=True) == [] and len(engine.drafts.ids()) == 1


def test_a_split_and_a_version_of_the_root_wait_apart(engine, monkeypatch):
    """RED on 68003baa: the version took the split's place."""
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1"))
    with pytest.raises(DraftUnreviewed):
        engine.revise(ROOT, _revised(engine), AgentId("user"))
    assert len(engine.drafts.ids(ROOT)) == 2
    _review(engine, monkeypatch, Checker())          # …the latest: the version
    assert engine.land_a_draft(ROOT) == "a root's version"
    engine.wait_idle()
    assert engine.graph.get_task(ROOT).spec.description == "another goal" and len(engine.drafts.ids(ROOT)) == 1
    assert engine.draft(ROOT)[0] == "a split's admission"


def test_two_goals_posed_with_no_id_are_two(monkeypatch):
    """RED on 68003baa: the second took the first's id and replaced it."""
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    one, two = (T.create_task(e, "", {"description": d, "criteria": [criterion("g1")]}) for d in ("one goal", "another"))
    assert one["task_id"] != two["task_id"] and len(e.drafts.ids()) == 2
    assert {e.drafts.get(o["task_id"])[1][1].description for o in (one, two)} == {"one goal", "another"}
    e.stop()


def test_only_whoever_decomposes_or_his_person_answers(engine, monkeypatch):
    """With no mode set too. RED on 68003baa: anyone's dispute was taken."""
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1"))
    _review(engine, monkeypatch, Checker("insufficient"))
    with pytest.raises(ValueError, match="to answer, or his person's"):
        engine.dispute_review_finding(ROOT, "g1", WHY, AgentId("bob"), draft=True)
    assert engine.open_l2_findings(ROOT, draft=True) == ["g1", "g2"]
    engine.dispute_review_finding(ROOT, "g1", WHY, AgentId("user"), draft=True)
    assert engine.open_l2_findings(ROOT, draft=True) == ["g2"]


# === a disputed AUTO root: the machine issuer's own version lands, or its person is asked ===

class RootReader(Checker):
    """The reading of a root's words: `gap`, where one is given, undecided."""

    def __init__(self, gap=""):
        super().__init__()
        self.gap = gap

    def complete(self, prompt, context=None, **kw):
        if words_asked(prompt) and self.gap:
            return json.dumps(words_read(prompt, [{"obligation": self.gap, "admits": "a run without it"}]))
        if "AS ITS READING NAMED THEM" in prompt:
            return '{"decided": [], "open": [{"n": "1", "admits": "a run without it"}]}'
        return super().complete(prompt, context, **kw)


def _disputed(monkeypatch, gap=""):
    e = _project("auto")
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    T.create_task(e, "root", {"description": "the goal", "accepted_risks": RISKS, "criteria": [criterion("g1")]}, "exec-1")
    e.wait_idle()
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e.send_signal_sync(SignalData(signal=Signal.CHALLENGE, task_id=ROOT, source=AgentId("exec-1"), reason="g1 is wrong"))
    e.wait_idle()
    spec = dataclasses.replace(e.graph.get_task(ROOT).spec, description="the goal, as it was meant")
    monkeypatch.setattr(I, "_accepted_spec", lambda *a: spec)
    monkeypatch.setattr(I, "_no_decision", lambda *a: "")
    monkeypatch.setattr(I, "off_the_goal", lambda *a: "")
    asked = []
    monkeypatch.setattr(I, "_ask", lambda *a, **k: asked.append(1) or (
        {"decision": "accept", "criteria": [criterion("g1")], "justification": "the words were wrong"}, None))
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: RootReader(gap))
    e.issuer_verbs = I.Verbs(llm=None, busy=None, review=lambda en, n: TL.review_decomposition(en, n), refine=None)
    return e, asked


def _turn(e):
    return I.issuer_turn(e, ROOT, "dispute", str(e.graph.issuer_of(ROOT)), e.issuer_verbs)


def test_a_machine_issuers_answer_to_a_disputed_root_lands_over_its_own_reading(monkeypatch):
    """RED on 68003baa: the held answer was never read, and the next turn asked the model again."""
    e, asked = _disputed(monkeypatch)
    out = _turn(e)
    e.wait_idle()
    assert out["status"] == "applied" and asked == [1], (out, asked)
    assert e.graph.get_task(ROOT).spec.description == "the goal, as it was meant" and not e.drafts.ids()
    e.stop()


def test_what_the_machine_could_not_answer_is_its_persons_under_auto(monkeypatch):
    """RED on 68003baa: nothing moved until the deadline — no step, and his door shut."""
    e, asked = _disputed(monkeypatch, gap="it reports its result")
    assert _turn(e)["status"] != "applied"
    step = next(s for s in T.next_steps(e)["steps"] if s.get("held"))
    assert step["mine"] and step["open_findings"] == ["undecided: (goal1.1) it reports its result"], step
    assert I._its_persons(e, ROOT)["status"] == "unproductive", "the machine asks nothing while he has it"
    out = TL.TOOLS["dispute_finding"](e, task_id="root", criterion=step["open_findings"][0],
                                      why="g1's pinned check prints the result it names", draft=True)
    assert not out.get("error"), out
    assert I._its_persons(e, ROOT)["status"] == "applied"
    e.wait_idle()
    assert e.graph.get_task(ROOT).spec.description == "the goal, as it was meant" and not e.drafts.ids()
    e.stop()


def test_a_held_step_says_what_is_missing(engine, monkeypatch):
    monkeypatch.setenv("GFSO_AGENT_ID", "user")
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1"))
    said = lambda: next(s for s in T.next_steps(engine, actor="user")["steps"] if s.get("held"))["directive"]
    assert "no review has read it" in said() and "review_decomposition(task_id=root, draft=true)" in said()
    _review(engine, monkeypatch, Checker("insufficient"))
    assert "unanswered in its review: g1; g2" in said() and "land=true" in said()


# === critic 3 over c3759071: the parent side, and edges a version writes ===

def test_a_childs_criterion_that_reads_a_producer_meets_its_parents_bar(engine, monkeypatch):
    """A child's revision is free, but a new `depends_on` in it writes a Dep edge of the split. RED on c3759071: the
    edge went in unread."""
    _two(engine, monkeypatch)
    k2 = engine.graph.get_task(TaskId("k2"))
    reads = dataclasses.replace(k2.spec, criteria=k2.spec.criteria + (dataclasses.replace(
        k2.spec.criteria[0], name="reads_k1", description="reads what k1 prints", depends_on=TaskId("k1")),))
    edge = lambda: ("k1", "k2") in {(str(d.from_id), str(d.to_id)) for d in engine.graph.dep_edges()}
    with pytest.raises((DraftUnreviewed, ValueError)):
        engine.revise(k2.id, reads, AgentId("user"))
    engine.wait_idle()
    assert not edge() and "reads_k1" not in {c.name for c in engine.graph.get_task(k2.id).spec.criteria}
    _review(engine, monkeypatch, Checker())
    engine.land_a_draft(ROOT)
    engine.wait_idle()
    assert edge() and engine.execution_blocked_by(TaskId("k1")) is None


def test_a_roots_goal_revised_over_its_split_is_read_with_the_split(engine, monkeypatch):
    """RED on c3759071: the version was read as a goal alone, and the parts started under a goal no review had read
    with them."""
    _two(engine, monkeypatch)
    with pytest.raises(DraftUnreviewed):
        engine.revise(ROOT, _revised(engine), AgentId("user"))
    seen = Checker()
    _review(engine, monkeypatch, seen)
    rec = engine.drafts_review(ROOT)
    assert {v["criterion"] for v in rec["criteria_verdicts"]} == {"g1", "g2"}, rec
    engine.land_a_draft(ROOT)
    engine.wait_idle()
    assert engine.graph.get_task(ROOT).spec.description == "another goal"
    assert engine.open_l2_findings(ROOT, draft=True) == [] and engine.execution_blocked_by(TaskId("k1")) is None


class C1(Checker):
    """Every reading of k1's split: its one criterion carried."""

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        return json.dumps({"criteria": [{"criterion": "c1", "verdict": "sufficient", "why": "read"}], "conflicts": [],
                           "gaps": [], "decided": [], "obligations": []})


def test_a_middle_nodes_own_contract_passes_its_own_splits_bar(engine, monkeypatch):
    """A node's contract is the right side of its split's entailment (§9.6). RED on c3759071: revised, its own split ran
    under it unread."""
    _two(engine, monkeypatch)
    _accept(engine, TaskId("k1"))
    kid = lambda i: {"task_id": f"k1.{i}", "assignee": "user", "covers": ["c1"],
                     "spec": {"description": f"piece {i}", "accepted_risks": RISKS, "criteria": [criterion(f"p{i}")]}}
    with pytest.raises(DraftUnreviewed):
        T.decompose(engine, "k1", [kid("a")], accepted_risks=RISKS, agent="user")
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: C1())
    TL.review_decomposition(engine, "k1", draft=True)
    T.decompose(engine, "k1", [kid("a")], accepted_risks=RISKS, agent="user")
    engine.wait_idle()
    k1 = engine.graph.get_task(TaskId("k1"))
    with pytest.raises(DraftUnreviewed):
        engine.revise(k1.id, dataclasses.replace(k1.spec, description="part 1, now another thing"), AgentId("user"))
    assert engine.graph.get_task(TaskId("k1")).spec.description == "part 1"
    assert engine.graph.get_task(ROOT).verified, "the parent's review stays: a child's revision re-admits nothing there"


def test_a_roots_edge_onto_another_goal_passes_the_bar(monkeypatch):
    """RED on c3759071: a root's dependency was written past it."""
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    e._storage.store_setting("l2_gate", "0")
    for r in ("root", "other"):
        T.create_task(e, r, {"description": r, "criteria": [criterion("g1")]}, "user")
    e._storage.store_setting("l2_gate", "1")
    edge = lambda: ("other", "root") in {(str(d.from_id), str(d.to_id)) for d in e.graph.dep_edges()}
    with pytest.raises(DraftUnreviewed):
        e.add_dependency(TaskId("other"), ROOT, glue="root reads other's result", agent=AgentId("user"))
    assert not edge()
    _review(e, monkeypatch, Checker())
    e.land_a_draft(ROOT)
    assert edge()
    e.stop()
