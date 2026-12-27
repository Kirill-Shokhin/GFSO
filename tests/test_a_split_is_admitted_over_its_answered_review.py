"""A split is admitted (and issued, §11.5) only over a current Level-2 review of exactly its draft, every finding answered
by its decomposer — the gate on his own act (§12.16: "stricter admission, so bounded"), so the executor of a child is
offered nothing before it and nothing is held after it (docs/notes/L2_AS_THE_ISSUERS_INSTRUMENT.md v3, §2).

CONTROL: drop `bar(split)` from `admission.admit` → the first decompose admits, the first test is red."""
import dataclasses
import json

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import AgentId, Criteria, Signal, SignalData, State, TaskId
from gfso.engine.undecided import Undecided
from gfso.engine.validation import DraftUnreviewed
from tests.support import DENIAL_ENTRY, criterion, make_engine, pinned, words_read

ROOT = TaskId("root")
RISKS = [{"item": "fixture", "predictability": "extraordinary", "justification": "a", "invalidation_condition": "n",
          "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY]


class Checker:
    """A model port answering every Level-2 reading: `verdict` on each criterion it is asked about, no undecided
    obligation; counts its calls."""
    _model, stage_hint, on_tick = "fake", "", None

    def __init__(self, verdict="sufficient"):
        self.verdict, self.calls = verdict, []

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        names = sorted({n for n in ("g1", "g2") if n in prompt})
        return json.dumps({"criteria": [{"criterion": n, "verdict": self.verdict, "why": "read"} for n in names],
                           "conflicts": [], "gaps": [], "obligations": [], "decided": [], **words_read(prompt)})

    def __getattr__(self, name):
        return lambda *a, **k: None


@pytest.fixture(autouse=True)
def _gate_on(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")


def _create_root(e) -> dict:
    out = T.create_task(e, "root", {"description": "the goal", "accepted_risks": RISKS,
                                    "criteria": [criterion("g1"), criterion("g2")]}, "user")
    e.wait_idle()
    return out


@pytest.fixture
def engine(monkeypatch):
    """A root created over the reading of its criteria (`Engine._over_its_review`), issued and accepted."""
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    assert "review_decomposition(task_id=root)" in _create_root(e)["error"]
    _review(e, monkeypatch, Checker())
    _create_root(e)
    _accept(e, ROOT)
    yield e
    e.stop()


def _accept(e, tid):
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=tid, source=AgentId("user")))
    e.wait_idle()


def _kid(i: str, who: str = "bob") -> dict:
    return {"task_id": f"k{i}", "assignee": who, "covers": ["g1", "g2"] if i == "1" else ["g2"],
            "spec": {"description": f"part {i}", "accepted_risks": RISKS, "criteria": [criterion(f"c{i}")]}}


def _decompose(e, *kids):
    T.decompose(e, "root", list(kids), accepted_risks=RISKS, agent="user")
    e.wait_idle()


def _review(e, monkeypatch, checker) -> dict:
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: checker)
    return TL.review_decomposition(e, "root", draft=True)


def test_an_unreviewed_draft_is_refused_naming_the_decomposers_lift(engine):
    with pytest.raises(DraftUnreviewed) as no:
        _decompose(engine, _kid("1"))
    assert "review_decomposition(task_id=root, draft=true)" in str(no.value) and "dispute_finding" in str(no.value)
    assert engine.graph.get_task(TaskId("k1")) is None, "the executor was offered a child before its review"


def test_after_the_review_and_its_answers_the_same_call_admits_and_issues(engine, monkeypatch):
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1"))
    out = _review(engine, monkeypatch, Checker("insufficient"))
    assert out["draft"] and set(out["open_findings"]) == {"g1", "g2"}
    with pytest.raises(DraftUnreviewed) as no:
        _decompose(engine, _kid("1"))
    assert "left open: g1; g2" in str(no.value)
    T.dispute_finding(engine, "root", "g1", "c1's pinned check reads the very output g1 names", agent="user", draft=True)
    T.dispute_finding(engine, "root", "g2", "contact decides this one, the part is small and cheap to redo",
                      agent="user", draft=True)
    _decompose(engine, _kid("1"))
    kid, root = engine.graph.get_task(TaskId("k1")), engine.graph.get_task(ROOT)
    assert kid is not None and kid.state == State.OFFERED
    assert root.verified, "the draft's review is the split's once admitted"
    rec = engine.get_critique(ROOT)
    assert set(rec["disputes"]) == {"g1", "g2"} and "explore" not in json.dumps(rec["disputes"])
    assert engine.execution_blocked_by(TaskId("k1")) is None


def test_a_changed_draft_needs_its_own_review(engine, monkeypatch):
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1"))
    _review(engine, monkeypatch, Checker())
    with pytest.raises(DraftUnreviewed) as no:
        _decompose(engine, _kid("1"), _kid("2"))          # a child added: no review of THIS draft stands
    assert "no review of this draft stands" in str(no.value)
    assert engine.graph.get_task(TaskId("k1")) is None and engine.graph.get_task(TaskId("k2")) is None
    _review(engine, monkeypatch, Checker())
    _decompose(engine, _kid("1"), _kid("2"))
    assert engine.graph.get_task(TaskId("k2")).state == State.OFFERED


def test_the_decomposers_own_child_is_admitted_and_never_held(engine, monkeypatch):
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1", "user"))
    _review(engine, monkeypatch, Checker())
    _decompose(engine, _kid("1", "user"))
    _accept(engine, TaskId("k1"))
    assert engine.graph.get_task(TaskId("k1")).state == State.EXECUTING


def _admissions(e):
    return json.loads(e._storage.get_critique(TaskId("admission:root")))


def test_nothing_stands_in_for_a_review(engine):
    """An estimate, and the decomposer's word with no review at all, open nothing (§9.9: EXPLORE where a review cannot be
    had). RED on 68003baa: `no review` admitted the split. CONTROL: answer an unread draft in `dispute_review_finding`."""
    engine.record_session_fit(ROOT, "small", True)
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1", "user"))
    for key in ("no review", "no verdict"):
        with pytest.raises(ValueError):
            engine.dispute_review_finding(ROOT, key, "one evening of my own work, the first run shows more", AgentId("user"), draft=True)
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1", "user"))


def _admitted(engine, monkeypatch, *kids):
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, *kids)
    _review(engine, monkeypatch, Checker())
    _decompose(engine, *kids)


def _two(engine, monkeypatch):
    _admitted(engine, monkeypatch, _kid("1", "user"), _kid("2", "user"))
    assert engine.graph.get_task(ROOT).verified


#: every act that changes a split: a drop, a mapping, the register, a child's contract
def _a_drop(e):
    T.decompose(e, "root", [], drops=["k2"], agent="user")


def _a_mapping(e):
    T.map_criterion(e, "root", "k2", "g1")


def _a_register(e):
    T.edit_accepted_risks(e, "root", [{**RISKS[0], "item": "another fixture"}, DENIAL_ENTRY], agent="user")


def _a_contract(e):
    kid = _kid("2", "user")
    kid["spec"]["criteria"].append(criterion("c2b"))
    T.decompose(e, "root", [kid], agent="user")


def _an_edge(e):
    T.add_dependency(e, "k1", "k2", glue="k2 reads what k1 prints", agent="user")


def _a_checked_edge(e):
    T.add_dependency(e, "k1", "k2", glue="k2 reads what k1 prints", agent="user",
                     check=[{"behaviour": "reads k1", "command": "test -f k1.out", "exit": 0}])


def _covers_on_a_standing_child(e):
    k2 = e.graph.get_task(TaskId("k2"))
    e.assign_task(k2.id, k2.spec, k2.assignee, parent_id=ROOT, covers=("g1",))


@pytest.mark.parametrize("act", [_a_drop, _a_mapping, _a_register, _a_contract, _an_edge, _a_checked_edge,
                                 _covers_on_a_standing_child])
def test_every_re_admission_that_changes_the_split_is_gated(engine, monkeypatch, act):
    """A child's first admission kept it "reviewed" for ever, and a drop, a mapping, a register, a contract went in
    unread. CONTROL: gate new children alone → red, all four."""
    _two(engine, monkeypatch)
    with pytest.raises(DraftUnreviewed):
        act(engine)
    assert len(_admissions(engine)) == 1 and engine.graph.get_task(TaskId("k2")).state == State.OFFERED
    _review(engine, monkeypatch, Checker())
    engine.land_a_draft(ROOT)
    engine.wait_idle()
    assert engine.draft(ROOT) is None and _admissions(engine)[-1]["reviewed"] != _admissions(engine)[0]["reviewed"]
    assert engine.execution_blocked_by(TaskId("k1")) is None


def test_a_re_admission_that_changes_nothing_owes_no_review(engine, monkeypatch):
    _two(engine, monkeypatch)
    _decompose(engine, _kid("1", "user"), _kid("2", "user"))
    assert engine.execution_blocked_by(TaskId("k1")) is None
    engine.reassign(TaskId("k2"), AgentId("bob"))
    engine.wait_idle()
    assert engine.execution_blocked_by(TaskId("k1")) is None and engine.graph.get_task(ROOT).verified


# === an ASSIGN that came back undecided mid-act: the review is kept, the same act made again finishes it ===

def _undecided_at(e, monkeypatch, cid, lands):
    """The ASSIGN of `cid` not known in time — taken after all where `lands` — then the engine as it was."""
    real = e._landed

    def landed(sd):
        if str(sd.task_id) != cid:
            return real(sd)
        if lands:
            real(sd)
        raise Undecided(f"ASSIGN of {cid} is not known", lands, cid)
    monkeypatch.setattr(e, "_landed", landed)
    return lambda: monkeypatch.setattr(e, "_landed", real)


@pytest.mark.parametrize("cid", ["k1", "k2"])
@pytest.mark.parametrize("lands", [False, True])
def test_an_undecided_act_keeps_its_review_and_the_same_act_finishes_it(engine, monkeypatch, cid, lands):
    """CONTROL: key the draft on what stands before the act (a digest of the act over `read_stamp`) → k1's standing
    changes the key and the same act is refused for a review again: red."""
    kids = (_kid("1", "user"), _kid("2", "user"))
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, *kids)
    _review(engine, monkeypatch, Checker("insufficient"))
    T.dispute_finding(engine, "root", ["g1", "g2"], "the pinned checks of the two parts read both outputs", draft=True)
    known = _undecided_at(engine, monkeypatch, cid, lands)
    with pytest.raises(Undecided):
        _decompose(engine, *kids)
    known()
    assert engine.draft(ROOT) is not None and engine.open_l2_findings(ROOT, draft=True) == []
    _decompose(engine, *kids)
    assert {str(k.id) for k in engine.graph.get_active_children(ROOT)} == {"k1", "k2"}
    assert engine.draft(ROOT) is None and set(engine.get_critique(ROOT)["disputes"]) == {"g1", "g2"}
    for k in ("k1", "k2"):
        assert engine.execution_blocked_by(TaskId(k)) is None


def test_an_undecided_root_keeps_its_reading(monkeypatch):
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    _create_root(e)
    _review(e, monkeypatch, Checker())
    for lands in (False, True):
        known = _undecided_at(e, monkeypatch, "root", lands)
        with pytest.raises(Undecided):
            _create_root(e)
        known()
        assert (e.draft(ROOT) is None) is lands
    e.wait_idle()
    assert e.get_critique(ROOT)["goal_read"], "the root landed late, and its reading is its own"
    e.stop()


# === a root's version is read as its creation is ===

def _revised(e):
    spec = e.graph.get_task(ROOT).spec
    return dataclasses.replace(spec, description="another goal", criteria=spec.criteria)


def test_a_roots_goal_revised_is_read_again(engine, monkeypatch):
    """CONTROL: drop the version from `_packet_over_its_review` → red, this and the next."""
    with pytest.raises(DraftUnreviewed):
        engine.revise(ROOT, _revised(engine), AgentId("user"))
    assert engine.graph.get_task(ROOT).spec.description == "the goal"
    _review(engine, monkeypatch, Checker())
    engine.revise(ROOT, _revised(engine), AgentId("user"))
    engine.wait_idle()
    assert engine.graph.get_task(ROOT).spec.description == "another goal" and engine.draft(ROOT) is None


def test_a_criterion_added_to_the_same_goal_reopens_nothing(engine):
    spec = engine.graph.get_task(ROOT).spec
    engine.revise(ROOT, dataclasses.replace(spec, criteria=spec.criteria + (
        Criteria("g3", "more", check=pinned("g3")),)), AgentId("user"))
    assert len(engine.graph.get_task(ROOT).spec.criteria) == 3


def test_a_disputes_answer_does_not_bypass_the_reading(monkeypatch):
    """§12.16: "what an implementation requires of a packet it requires of new_spec"."""
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    _create_root(e)
    _review(e, monkeypatch, Checker())
    _create_root(e)
    e.send_signal_sync(SignalData(signal=Signal.CHALLENGE, task_id=ROOT, source=AgentId("user"), reason="g1 is wrong"))
    e.wait_idle()
    new = {"description": "another goal", "accepted_risks": RISKS, "criteria": [criterion("g1"), criterion("g2")],
           "scope": [], "name": "", "risk_components": []}
    answer = lambda: T.signal(e, "root", "ACCEPT_CHALLENGE", "user", new_spec=new, justification="the goal was wrong")
    out = answer()
    assert out["held"] and out["accepted"] is False and e.graph.get_state(ROOT) == State.CHALLENGED, out
    _review(e, monkeypatch, Checker())
    assert answer()["accepted"] is True
    assert e.graph.get_task(ROOT).spec.description == "another goal"
    e.stop()


# === a held hand act is answerable ===

def test_one_packet_posed_twice_with_no_id_is_one_draft(monkeypatch):
    """CONTROL: a fresh id on each press → two drafts, red."""
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    packet = {"description": "the goal", "criteria": [criterion("g1"), criterion("g2")]}
    first, again = (T.create_task(e, "", packet) for _ in range(2))
    assert first["held"] and first["task_id"] == again["task_id"] and len(e.drafts.ids()) == 1
    e.stop()


def test_a_held_hand_act_is_a_step_with_its_findings_answers_and_landing(engine, monkeypatch):
    """CONTROL: drop `_the_held` from `with_the_kept` → red. `/api/steps` and `gfso wait` read the same frontier."""
    monkeypatch.setenv("GFSO_AGENT_ID", "user")
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1", "user"))
    _review(engine, monkeypatch, Checker("insufficient"))
    for out in (TL.next_steps(engine, actor="user"), TL.held_steps(engine),
                TL.wait_for_the_customer(engine, actor="user", seconds=0)):
        step = next(s for s in out["steps"] if s.get("held"))
        assert step["task_id"] == "root" and step["open_findings"] == ["g1", "g2"], out
        assert step["lifts"]["answer"]["criterion"] == ["g1", "g2"] and step["lifts"]["land"]["land"] is True
        assert step["mine"] and not out.get("stuck")
    assert "needs_you" in out
    T.dispute_finding(engine, "root", ["g1", "g2"], "the pinned check of the part reads both outputs", draft=True)
    landed = TL.TOOLS["auto_decompose"](engine, root_id="root", land=True)
    assert landed.get("landed") and engine.graph.get_task(TaskId("k1")) is not None, landed
    assert not [s for s in TL.next_steps(engine, actor="user")["steps"] if s.get("held")]


def test_the_gates_being_off_is_said_in_any_mode(engine, monkeypatch):
    """CONTROL: drop `the_gate_said` → red."""
    assert "l2_gate_off" not in TL.next_steps(engine)
    engine._storage.store_setting("l2_gate", "0")
    assert TL.next_steps(engine)["l2_gate"] is False
    assert T.get_graph(engine)["l2_gate_off"]


def test_create_task_runs_its_checks_over_the_base(engine, monkeypatch):
    """As `decompose` does (`_its_checks_first`), at the call that admits. CONTROL: leave `create_task` unwrapped → red."""
    seen = []
    monkeypatch.setattr(TL, "checks_over_the_base", lambda e, s, n: seen.append(str(n)) or {})
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    packet = {"description": "the goal", "criteria": [criterion("g1"), criterion("g2")]}
    out = TL.TOOLS["create_task"](e, "root", packet)
    assert out["held"] and not seen, out
    _review(e, monkeypatch, Checker())
    TL.TOOLS["create_task"](e, "root", packet)
    assert seen == ["root"] and e.graph.get_task(ROOT) is not None
    e.stop()


def test_a_child_cancelled_out_of_the_split_holds_the_rest_until_the_review_runs_again(engine, monkeypatch):
    """The issuer's CANCEL is admissible from every state (§12.4), so it is not refused; but the split it leaves met no
    bar, and the parts left start only over a review of it. CONTROL: drop `left_its_review` from the loop → red."""
    _admitted(engine, monkeypatch, _kid("1", "user"), _kid("2", "user"))
    assert engine.execution_blocked_by(TaskId("k1")) is None
    _accept(engine, TaskId("k2"))
    T.signal(engine, "k2", "CANCEL", "user", reason="not needed")
    engine.wait_idle()
    T.signal(engine, "k2", "CONFIRM_CANCEL", "user", in_flight="none")
    engine.wait_idle()
    assert engine.graph.get_state(TaskId("k2")) == State.ABANDONED
    held = engine.execution_blocked_by(TaskId("k1"))
    assert held and held["opens_with"] == "review_decomposition(task_id=root)", held
    _review(engine, monkeypatch, Checker())
    assert engine.execution_blocked_by(TaskId("k1")) is None


class _Silent(Checker):
    """A checker that never answers: the review cannot be had."""

    def complete(self, prompt, context=None, **kw):
        raise RuntimeError("the provider did not answer")


def test_only_a_person_answers_a_review_that_could_not_be_had(monkeypatch):
    """§9.9: EXPLORE in a review's place is a person's call — a machine holder of the split is refused it, as
    `issuer.machine_answers` refrains. CONTROL: drop the machine refusal in `dispute_review_finding` → red."""
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    e.workforce.publish_roster({"exec-1": "llm-executor"})
    e.workforce.publish_executor_pool({"exec-1": e.project_name})
    _create_root(e)
    _review(e, monkeypatch, Checker())
    e.record_root_issuer(ROOT, AgentId("user"))           # …the person accepts the goal his machine holds
    T.create_task(e, "root", {"description": "the goal", "accepted_risks": RISKS,
                              "criteria": [criterion("g1"), criterion("g2")]}, "exec-1")
    e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=ROOT, source=AgentId("exec-1")))
    e.wait_idle()
    with pytest.raises(DraftUnreviewed):
        T.decompose(e, "root", [_kid("1", "exec-1")], accepted_risks=RISKS, agent="exec-1")
    _review(e, monkeypatch, _Silent())
    assert e.open_l2_findings(ROOT, draft=True) is None
    with pytest.raises(ValueError, match="never by a machine"):
        e.dispute_review_finding(ROOT, "no verdict", "contact decides", AgentId("exec-1"), draft=True)
    e.dispute_review_finding(ROOT, "no verdict", "contact decides", AgentId("user"), draft=True)
    assert e.open_l2_findings(ROOT, draft=True) == []
    e.stop()
