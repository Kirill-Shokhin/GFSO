"""An act held at the bar (`Engine._over_its_review`) is never replaced UNSAID by a later act of its party and kind on the
same node. A split's held draft is a value — the whole split as it will stand (§11.5: the split "changes only by a
re-admission, the battery running over the split as it will then stand") — and every act of its decomposer a function on
it (`admission.made_over`): read against it, so what only the draft carries can be withdrawn, kept as the admission that
makes it (`as_act`), what it changed of the held one named by one structural diff of the two values (`flat`). A packet's
act takes the held one's place (§11.3: a packet is installed whole), every packet door editing its one field over the
version its party holds (`Engine.packet_of`), what it changed named. An act made over a held one that needs no review
lands where the act carries all of it. A held act leaves by landing at ONE event, the successful write of the act made
over it or of it as posed (`Engine._landing`) — never read back off the graph, which does not show all an act states. Refused is only a landing that would undo
what was installed after the hold (`over`, carried from the held act); no other party's act alters, replaces or lets go
what a party holds. Measured 2026-12-05 on the live dev graph: a split adding a child was held, two `map_criterion` calls
each replaced it with their own mapping, and the child vanished unsaid.

CONTROLS (each red, then restored): the act made over the standing split, not the held value; no structural diff;
another party signing; the part naming the graph's contract; a re-named child's value built apart from a standing one;
the let-go decided by the review key alone, or by the split read back as a value; the bar's pass not registered for its
write; a refused row read as landed; the landing unread for what it would undo; a version's `over` taken from the
graph at each act; a child's `over` reset on the whole child; the packet doors over the graph; the justification no item
of a version; the version, part and admission sections each removed; the goal's edges in the version's slot;
`map_criterion` reading the graph's children; `unmap` not read against the value; no `ended` record, or none on
`get_review`; `over` the contract alone; a door stating the default executor its caller left out; a restatement of the
standing packet passing beside the held one; exits overwritten in their slot; the bound exit unrecorded; a root read as
landed whatever made it; the root's creation and the goal's edges each outside the section."""
import dataclasses
import threading
from types import SimpleNamespace
from datetime import datetime, timedelta

import pytest

import gfso.engine as E
import gfso.engine.acts as AC
import gfso.engine.admission as A
import gfso.engine.drafts as D
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from gfso.engine.admission import SPLIT_DRAFT, VERSION_DRAFT, ROOT_DRAFT, the_drafts_review
from gfso.engine.undecided import Undecided
from gfso.engine.validation import AdmissionRefused, DraftUnreviewed
from gfso import issuer as I
from gfso.config import CALLER
from tests.support import criterion, make_engine
from tests.test_a_split_is_admitted_over_its_answered_review import (Checker, RISKS, ROOT, _decompose, _kid, _review,
                                                                     _two, engine, _gate_on)  # noqa: F401


def _held(e, act):
    with pytest.raises(DraftUnreviewed) as no:
        act()
    return no.value


def _split(e) -> tuple:
    """(children, {child: criteria}) of the split admission held on the root."""
    at = next(i for i in e.drafts.ids(ROOT) if "#split#" in i)
    with e.drafts.at(at):
        kind, args, *_ = e.draft(ROOT)
    assert kind == SPLIT_DRAFT
    return {str(c[0]): c[1] for c in args[1]}, {k: set(v) for k, v in args[2].items()}


def _map(e, child, crit):
    return lambda: e.map_criterion(ROOT, {child: (crit,)})


def _k3(desc="part 3", covers=("g2",)):
    k = _kid("3", "user")
    k["spec"]["description"], k["covers"] = desc, list(covers)
    return k


# === 1. a split's act composes with the admission held ===

def test_a_mapping_composes_with_a_held_split_and_lands_whole(engine, monkeypatch):
    """The measured defect: the child held stays, the mapping joins it; landed, both stand."""
    _two(engine, monkeypatch)
    _held(engine, lambda: _decompose(engine, _k3()))
    _held(engine, _map(engine, "k2", "g1"))
    kids, covers = _split(engine)
    assert "k3" in kids and "g1" in covers["k2"] and "g2" in covers["k3"], (kids, covers)
    _review(engine, monkeypatch, Checker())
    engine.land_a_draft(ROOT)
    engine.wait_idle()
    root = engine.graph.get_task(ROOT)
    assert engine.graph.get_task(TaskId("k3")) is not None
    assert {("g1", "k2"), ("g2", "k3")} <= {(m.criterion_name, str(m.child_id)) for m in root.criterion_mappings}


def test_a_split_held_then_a_decompose_built_over_the_graph_composes(engine, monkeypatch):
    """A mapping held, then a `decompose` whose whole coverage was read off the graph: the held pair is kept."""
    _two(engine, monkeypatch)
    _held(engine, _map(engine, "k2", "g1"))
    _held(engine, lambda: _decompose(engine, _k3()))
    kids, covers = _split(engine)
    assert "k3" in kids and "g1" in covers["k2"], (kids, covers)


# === 2. the same item: the later statement over the held one, nothing of the held one lost ===

def test_the_same_child_and_the_same_criterion_carry_both_statements_same_item(engine, monkeypatch):
    _two(engine, monkeypatch)
    _held(engine, lambda: _decompose(engine, _k3()))
    _held(engine, lambda: _decompose(engine, _k3("part 3, said better", ("g1",))))
    kids, covers = _split(engine)
    assert kids["k3"].description == "part 3, said better", "the later statement of the same child"
    assert covers["k3"] >= {"g1", "g2"}, "the held pair and the later one"


def test_a_versions_restatement_of_the_same_item_takes_the_held_ones_place_same_item(engine):
    spec = engine.graph.get_task(ROOT).spec
    _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal A"), AgentId("user")))
    _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal B"), AgentId("user")))
    assert engine.draft(ROOT)[1][2].description == "goal B"


def test_a_version_restating_the_held_ones_items_wins_and_says_each_same_item(engine):
    """A version read off the graph, not the draft: its statement stands, and the answer names what of the held one it
    changed."""
    spec = engine.graph.get_task(ROOT).spec
    _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal A"), AgentId("user")))
    g2 = dataclasses.replace(spec.criteria[1], description="g2, said otherwise")
    other = dataclasses.replace(spec, criteria=(spec.criteria[0], g2))
    no = _held(engine, lambda: engine.revise(ROOT, other, AgentId("user")))
    assert "description changed" in no.composed and "criterion g2 changed" in no.composed, no.composed
    assert engine.draft(ROOT)[1][2] == other


def test_a_held_versions_author_drops_his_own_criterion_said_same_item(engine):
    spec = engine.graph.get_task(ROOT).spec
    _held(engine, lambda: engine.revise(ROOT, _g3(dataclasses.replace(spec, description="goal A")), AgentId("user")))
    no = _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal A"), AgentId("user")))
    assert "criterion g3 dropped" in no.composed, no.composed
    assert [c.name for c in engine.draft(ROOT)[1][2].criteria] == ["g1", "g2"]


def test_a_restated_childs_contract_names_what_of_the_held_one_it_dropped_same_item(engine, monkeypatch):
    _two(engine, monkeypatch)
    k3 = _k3()
    k3["spec"]["criteria"].append(criterion("c3b"))
    _held(engine, lambda: _decompose(engine, k3))
    no = _held(engine, lambda: _decompose(engine, _k3()))
    assert "children k3 contract criterion c3b dropped" in no.composed, no.composed
    assert [c.name for c in _split(engine)[0]["k3"].criteria] == ["c3"]


# === 3. the answer says it composed and what the draft now holds ===

def test_the_answer_of_an_act_that_composed_says_what_the_draft_holds_answer_says(engine, monkeypatch):
    _two(engine, monkeypatch)
    _held(engine, lambda: _decompose(engine, _k3()))
    out = TL.TOOLS["map_criterion"](engine, parent_id="root", child_id="k2", criterion_name="g1")
    assert out.get("held") and "k3" in out["composed"] and "g1→k2" in out["composed"], out
    assert "Made over root#split#" in out["reason"], out
    assert any("made over root#split#" in str(r) for r in engine.pipeline_log()), "and on the record"


# === 4. two acts of one party sent at once: one draft carrying both ===

def test_acts_sent_at_once_leave_one_draft_carrying_every_one_at_once(engine, monkeypatch):
    _two(engine, monkeypatch)
    k4 = _kid("4", "user")
    k4["covers"] = ["g2"]
    raised = _at_once(engine, monkeypatch, [lambda: _decompose(engine, _k3()), lambda: _decompose(engine, k4),
                                            _map(engine, "k2", "g1")])
    assert len(raised) == 3
    kids, covers = _split(engine)
    assert {"k3", "k4"} <= set(kids) and "g1" in covers["k2"], (kids, covers)


# === 5. every kind, and two parties' acts are two drafts ===

def test_a_roots_creation_held_is_made_over_by_its_posers_next_every_kind(monkeypatch):
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    try:
        spec = lambda *cs: {"description": "the goal", "accepted_risks": RISKS, "criteria": [criterion(c) for c in cs]}
        assert T.create_task(e, "root", spec("g1", "g2"), "user").get("held")
        out = T.create_task(e, "root", spec("g1"), "user")
        assert out.get("held") and "criterion g2 dropped" in out["composed"], out
        assert e.draft(ROOT)[0] == ROOT_DRAFT and {c.name for c in e.draft(ROOT)[1][1].criteria} == {"g1"}
    finally:
        e.stop()


def test_a_register_composes_with_a_held_split_every_kind(engine, monkeypatch):
    _two(engine, monkeypatch)
    _held(engine, lambda: _decompose(engine, _k3()))
    _held(engine, lambda: T.edit_accepted_risks(engine, "root", [{**RISKS[0], "item": "another fixture"}, RISKS[1]],
                                                agent="user"))
    at = next(i for i in engine.drafts.ids(ROOT) if "#split#" in i)
    with engine.drafts.at(at):
        _, args, act, _ = engine.draft(ROOT)
    assert "k3" in {str(c[0]) for c in args[1]} and "another fixture" in {n.item for n in act["register"].items}


def test_two_parties_acts_are_two_drafts_every_kind(engine, monkeypatch):
    """The split is its decomposer's act, the version its issuer's: neither is made over the other (`Drafts.keep`)."""
    _two(engine, monkeypatch)
    _held(engine, lambda: _decompose(engine, _k3()))
    spec = engine.graph.get_task(ROOT).spec
    no = _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal A"), AgentId("user")))
    assert not no.composed
    kinds = {i: engine.drafts._all()[i]["kind"] for i in engine.drafts.ids(ROOT)}
    assert sorted(kinds.values()) == sorted([SPLIT_DRAFT, VERSION_DRAFT]), kinds
    assert "k3" in _split(engine)[0]


# === 6. a held act leaves only by landing, by its node's end or by its bound — each on the record ===

def test_a_landed_act_is_on_the_record_with_who_and_why_lands(engine, monkeypatch):
    _held(engine, lambda: _decompose(engine, _kid("1", "user")))
    at = engine.drafts.held(ROOT)
    _review(engine, monkeypatch, Checker())
    engine.land_a_draft(ROOT)
    engine.wait_idle()
    rec = _last(engine.drafts.ended(ROOT), at)
    assert rec["ended"].startswith("landed") and rec["ended_by"] and rec["kind"] == SPLIT_DRAFT, rec
    assert at not in engine.drafts.ids(ROOT)


def test_a_held_act_leaves_unlanded_by_its_nodes_cancellation_on_the_record_lands_or_bound(engine):
    """A held act leaves by landing, by its node's settlement or cancellation, or by its bound (§11.5): its node
    cancelled, it is on the record with the system as who and the node's state as why."""
    _held(engine, lambda: _decompose(engine, _kid("1", "user")))
    at = engine.drafts.held(ROOT)
    engine.send_signal_sync(SignalData(signal=Signal.CANCEL, task_id=ROOT, source=AgentId("user"), reason="not needed"))
    engine.wait_idle()
    assert engine.graph.get_state(ROOT) == State.CANCELLING and engine.drafts.ids(ROOT) == []
    rec = _last(engine.drafts.ended(ROOT), at)
    assert rec["ended"] == "its node is CANCELLING" and rec["ended_by"] == "system", rec


def test_a_roots_creation_past_its_bound_is_no_longer_held_and_named_lapsed_bound(monkeypatch):
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    try:
        assert T.create_task(e, "root", {"description": "the goal", "accepted_risks": RISKS,
                                         "criteria": [criterion("g1")]}, "user").get("held")
        at = e.drafts.held(ROOT)
        rec = e.drafts._all()[at]
        now = D.project_now(e.graph)
        monkeypatch.setattr(D, "project_now", lambda g: now + timedelta(days=3650))
        assert e.drafts.ids(ROOT) == [] and e.drafts.lapsed() == ["root"]
        assert _last(e.drafts.ended(ROOT), at) == {**_last(e.drafts.ended(ROOT), at), "ended": D.BOUND, "ended_by": "system"}
        assert rec["until"] and rec["by"] == "user"
    finally:
        e.stop()


# === reverse: a version that alone would pass is made over the held one, and a landing undoes nothing installed after ===

def _g3(spec):
    g3 = T._spec_from({"description": "-", "criteria": [criterion("g3")]}).criteria[0]
    return dataclasses.replace(spec, criteria=(*spec.criteria, g3))


def test_a_version_only_adding_a_criterion_is_made_over_the_held_one_reverse(engine, monkeypatch):
    """Alone it passes (a criterion added reopens nothing, `reads_less`); with its party's version held it is made over
    that one, never installed beside it — what it changes of it said; landing, what it states stands."""
    spec = engine.graph.get_task(ROOT).spec
    _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal A"), AgentId("user")))
    no = _held(engine, lambda: engine.revise(ROOT, _g3(spec), AgentId("user")))
    assert "description changed" in no.composed, no.composed
    assert [c.name for c in engine.graph.get_task(ROOT).spec.criteria] == ["g1", "g2"], "nothing installed beside it"
    _held(engine, lambda: engine.revise(ROOT, _g3(dataclasses.replace(spec, description="goal A")), AgentId("user")))
    _review(engine, monkeypatch, Checker())
    engine.land_a_draft(ROOT)
    engine.wait_idle()
    root = engine.graph.get_task(ROOT).spec
    assert root.description == "goal A" and [c.name for c in root.criteria] == ["g1", "g2", "g3"]


def test_a_held_versions_landing_over_a_later_version_is_refused_naming_it_reverse_refused_naming(engine, monkeypatch):
    """A version installed while it was held — here with the gate off — is no part of it: landing would put g3 out
    unsaid, so the landing is refused naming it."""
    spec = engine.graph.get_task(ROOT).spec
    _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal A"), AgentId("user")))
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    engine.revise(ROOT, _g3(spec), AgentId("user"))
    engine.wait_idle()
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    _review(engine, monkeypatch, Checker())
    with pytest.raises(ValueError) as no:
        engine.land_a_draft(ROOT)
    said = str(no.value)
    assert "root#packet#user on root does not land" in said, "the held draft named"
    assert "criterion g3 (added after it was held, absent from the held act)" in said, "the item it would undo"
    assert "by the same act sent again as it should stand" in said, "the lift"
    root = engine.graph.get_task(ROOT).spec
    assert root.description == "the goal" and [c.name for c in root.criteria] == ["g1", "g2", "g3"]


def test_a_covers_only_reassign_of_a_part_carries_its_held_contract_reverse(engine, monkeypatch):
    """A re-ASSIGN naming no contract names the one the held admission carries, not the graph's."""
    _two(engine, monkeypatch)
    k2 = _kid("2", "user")
    k2["spec"]["description"] = "part 2 v2"
    _held(engine, lambda: _decompose(engine, k2))
    _held(engine, lambda: engine.signalled(SignalData(signal=Signal.ASSIGN, task_id=TaskId("k2"), source=AgentId("user"),
                                                      covers=("g1",))))
    kids, covers = _split(engine)
    assert kids["k2"].description == "part 2 v2" and "g1" in covers["k2"], (kids, covers)


def test_a_split_landing_over_a_later_child_revision_is_refused_naming_it_reverse_refused_naming(engine, monkeypatch):
    _two(engine, monkeypatch)
    k2 = _kid("2", "user")
    k2["spec"]["description"] = "part 2 v2"
    _held(engine, lambda: _decompose(engine, k2))
    now = engine.graph.get_task(TaskId("k2")).spec
    c2b = T._spec_from({"description": "-", "criteria": [criterion("c2b")]}).criteria[0]
    engine.revise(TaskId("k2"), dataclasses.replace(now, criteria=(*now.criteria, c2b)), AgentId("user"))
    engine.wait_idle()
    _review(engine, monkeypatch, Checker())
    with pytest.raises(ValueError) as no:
        engine.land_a_draft(ROOT)
    said = str(no.value)
    assert "root#split#user on root does not land" in said and "by the same act sent again" in said, said
    assert "k2: contract criterion c2b (added after it was held, absent from the held act)" in said, said
    assert [c.name for c in engine.graph.get_task(TaskId("k2")).spec.criteria] == ["c2", "c2b"]
    # …the lift it names: the act sent again as it should stand, over what stands now
    k2["spec"]["criteria"].append(criterion("c2b"))
    _held(engine, lambda: _decompose(engine, k2))
    _review(engine, monkeypatch, Checker())
    engine.land_a_draft(ROOT)
    engine.wait_idle()
    k = engine.graph.get_task(TaskId("k2")).spec
    assert k.description == "part 2 v2" and [c.name for c in k.criteria] == ["c2", "c2b"]


def test_a_deadline_only_reassign_is_made_over_the_held_version_reverse(engine):
    spec, at = engine.graph.get_task(ROOT).spec, D.project_now(engine.graph) + timedelta(days=30)
    _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal A"), AgentId("user")))
    no = _held(engine, lambda: engine.revise(ROOT, spec, AgentId("user"), deadline=at))      # …its packet as it stands
    assert engine.draft(ROOT)[2]["deadline"] == at and "description changed" in no.composed, no.composed


def _last(ended: list, at: str) -> dict:
    """The last exit of the act held as `at`."""
    return [r for r in ended if r["draft"] == at][-1]


def _ended(e, node="root") -> dict:
    """The exit records of the acts held on `node`, as `get_review` reads them."""
    return {r["draft"]: r for r in T.get_review(e, node).get("drafts_ended", ())}


def test_its_author_withdraws_his_held_child_and_the_held_act_is_let_go_on_the_record_withdraw(engine, monkeypatch):
    _two(engine, monkeypatch)
    _held(engine, lambda: _decompose(engine, _k3()))
    at = engine.drafts.held(ROOT)
    out = TL.TOOLS["decompose"](engine, parent_id="root", children=[], drops=["k3"])
    assert not (isinstance(out, dict) and out.get("refused")), out
    assert engine.drafts.ids(ROOT) == [] and engine.graph.get_task(TaskId("k3")) is None
    rec = _ended(engine)[at]
    assert rec["ended"].startswith("landed") and "children k3" in rec["composed"], rec


def test_its_author_withdraws_his_held_pair_by_unmap_withdraw(engine, monkeypatch):
    _two(engine, monkeypatch)
    _held(engine, _map(engine, "k2", "g1"))
    at = engine.drafts.held(ROOT)
    out = TL.TOOLS["decompose"](engine, parent_id="root", children=[], unmap=[{"criterion_name": "g1", "child_id": "k2"}])
    assert not (isinstance(out, dict) and out.get("refused")), out
    assert "mappings k2 g1 dropped" in _ended(engine)[at]["composed"]
    assert ("g1", "k2") not in {(m.criterion_name, str(m.child_id)) for m in engine.graph.get_task(ROOT).criterion_mappings}


def test_a_reassign_composed_into_a_held_split_lands_when_the_rest_is_withdrawn_withdraw(engine, monkeypatch):
    """Critic repro A: what a review does not read (a child's executor) is still the split's — the withdrawal of the
    held child leaves it, and it lands."""
    _two(engine, monkeypatch)
    _held(engine, lambda: _decompose(engine, _k3()))
    no = _held(engine, lambda: engine.signalled(SignalData(signal=Signal.ASSIGN, task_id=TaskId("k2"),
                                                           source=AgentId("user"), assignee=AgentId("bob"), covers=("g2",))))
    assert "children k2 executor changed" in no.composed, no.composed
    T.decompose(engine, "root", [], drops=["k3"], agent="user")
    engine.wait_idle()
    assert str(engine.graph.get_task(TaskId("k2")).assignee) == "bob" and engine.drafts.ids(ROOT) == []


def test_a_reassign_over_a_held_drop_of_its_child_is_sent_withdraw(engine, monkeypatch):
    """Critic repro B: a re-ASSIGN of the child a held act drops names it again — the drop withdrawn, said on the
    record, and the re-ASSIGN sent."""
    _two(engine, monkeypatch)
    _held(engine, lambda: T.decompose(engine, "root", [], drops=["k2"], agent="user"))
    at = engine.drafts.held(ROOT)
    engine.signalled(SignalData(signal=Signal.ASSIGN, task_id=TaskId("k2"), source=AgentId("user"),
                                assignee=AgentId("bob"), covers=("g2",)))
    engine.wait_idle()
    assert str(engine.graph.get_task(TaskId("k2")).assignee) == "bob"
    assert "drops k2 dropped" in _ended(engine)[at]["composed"]


def test_every_field_of_the_split_it_changes_is_named_same_item(engine, monkeypatch):
    """The register, the rework bound and a child's edges are the split's too: each change of the held one is named."""
    _two(engine, monkeypatch)
    k3 = _k3()
    k3["deps"] = [{"from": "k1", "glue": "k3 reads what k1 prints"}]
    _held(engine, lambda: T.decompose(engine, "root", [k3], max_iterations=5, agent="user",
                                      accepted_risks=[{**RISKS[0], "item": "another fixture"}, RISKS[1]]))
    k3["deps"] = [{"from": "k2", "glue": "k3 reads what k2 prints"}]
    no = _held(engine, lambda: T.decompose(engine, "root", [k3], max_iterations=7, agent="user",
                                           accepted_risks=[{**RISKS[0], "item": "a third fixture"}, RISKS[1]]))
    said = no.composed
    assert "max_iterations changed" in said and "register risk another fixture dropped" in said, said
    assert "deps k3 the edge k1→k3 dropped" in said, said


def test_a_held_drop_named_again_by_a_reassign_is_said_same_item(engine, monkeypatch):
    _two(engine, monkeypatch)
    _held(engine, lambda: T.decompose(engine, "root", [_k3()], drops=["k2"], agent="user"))
    no = _held(engine, lambda: engine.signalled(SignalData(signal=Signal.ASSIGN, task_id=TaskId("k2"),
                                                           source=AgentId("user"), covers=("g2",))))
    assert "drops k2 dropped" in no.composed, no.composed


def test_a_covers_only_reassign_reads_the_held_contract_in_the_section_that_keeps_at_once(engine, monkeypatch):
    """A restatement landing between the part's read and its keeping is what it is made over."""
    _two(engine, monkeypatch)
    k2 = _kid("2", "user")
    k2["spec"]["description"] = "part 2 v2"
    _held(engine, lambda: _decompose(engine, k2))
    first, original = [True], E.Engine._split_over_its_review

    def meanwhile(self, *a, **kw):
        if first.pop() if first else False:
            k2["spec"]["description"] = "part 2 v3"
            _held(self, lambda: _decompose(self, k2))
        return original(self, *a, **kw)
    monkeypatch.setattr(E.Engine, "_split_over_its_review", meanwhile)
    _held(engine, lambda: engine.signalled(SignalData(signal=Signal.ASSIGN, task_id=TaskId("k2"), source=AgentId("user"),
                                                      covers=("g1",))))
    kids, covers = _split(engine)
    assert kids["k2"].description == "part 2 v3" and "g1" in covers["k2"], (kids, covers)


def test_a_held_dispute_answer_replaced_by_a_plain_revision_is_named_same_item(engine):
    """A version held as the dispute's answer (ACCEPT_CHALLENGE, its justification) taken over by a plain revision: the
    signal and the justification it replaces are named."""
    engine.send_signal_sync(SignalData(signal=Signal.CHALLENGE, task_id=ROOT, source=AgentId("user"), reason="g2 is unclear"))
    engine.wait_idle()
    spec = engine.graph.get_task(ROOT).spec
    _held(engine, lambda: engine.signalled(SignalData(
        signal=Signal.ACCEPT_CHALLENGE, task_id=ROOT, source=AgentId("user"), justification="g2 said again",
        new_spec=dataclasses.replace(spec, description="goal A"))))
    no = _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal B"), AgentId("user")))
    assert "signal changed" in no.composed and "justification dropped" in no.composed, no.composed


# === another party's act never alters, replaces or lets go what a party holds ===

@pytest.mark.parametrize("act", ["drop", "map", "child"])
def test_another_partys_act_leaves_the_held_draft_as_it_was_other_party(engine, monkeypatch, act):
    _two(engine, monkeypatch)
    _held(engine, lambda: _decompose(engine, _k3()))
    before = engine.drafts._all()[engine.drafts.held(ROOT)]
    token = CALLER.set(SimpleNamespace(name="eve", signs_as=("eve",), via="token", a_page=False, how="a token", lift=None))
    try:
        with pytest.raises(ValueError, match="does not sign as"):
            {"drop": lambda: T.decompose(engine, "root", [], drops=["k3"], agent="eve"),
             "map": _map(engine, "k2", "g1"),
             "child": lambda: _decompose(engine, _k3("part 3 by eve"))}[act]()
    finally:
        CALLER.reset(token)
    assert engine.drafts._all()[engine.drafts.held(ROOT)] == before


# === a held act leaves: its node settled, its node cancelled, a machine's move that no longer lands ===

def _held_on_k2(engine, monkeypatch):
    """k2's own split held (its executor decomposes it), its id."""
    _two(engine, monkeypatch)
    engine.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("k2"), source=AgentId("user")))
    engine.wait_idle()
    kid = {"task_id": "k21", "assignee": "user", "covers": ["c2"],
           "spec": {"description": "part 2.1", "accepted_risks": RISKS, "criteria": [criterion("c21")]}}
    _held(engine, lambda: T.decompose(engine, "k2", [kid], accepted_risks=RISKS, agent="user"))
    return engine.drafts.held(TaskId("k2"))


def test_a_held_act_leaves_when_its_node_settled_on_the_record_settled(engine, monkeypatch):
    at = _held_on_k2(engine, monkeypatch)
    for sig in (Signal.CANCEL, Signal.CONFIRM_CANCEL):
        engine.send_signal_sync(SignalData(signal=sig, task_id=TaskId("k2"), source=AgentId("user"), reason="not needed"))
    engine.wait_idle()
    assert engine.graph.get_state(TaskId("k2")) == State.ABANDONED and engine.drafts.ids(TaskId("k2")) == []
    rec = _last(engine.drafts.ended(TaskId("k2")), at)
    assert rec["ended"] == "its node is ABANDONED" and rec["ended_by"] == "system", rec


def test_a_held_act_leaves_when_its_node_is_cancelled_on_the_record_cancel(engine, monkeypatch):
    at = _held_on_k2(engine, monkeypatch)
    engine.send_signal_sync(SignalData(signal=Signal.CANCEL, task_id=TaskId("k2"), source=AgentId("user"), reason="no"))
    engine.wait_idle()
    assert engine.drafts.ids(TaskId("k2")) == []
    rec = _last(engine.drafts.ended(TaskId("k2")), at)
    assert rec["ended"] == "its node is CANCELLING" and rec["ended_by"] == "system", rec


def test_a_machines_held_move_that_no_longer_lands_is_dropped_on_the_record_dropped(engine, monkeypatch):
    """The person was asked to answer a held version; once answered it cannot land — a later version installed under it
    — and the issuer lets it go: by the system, with its cause."""
    spec = engine.graph.get_task(ROOT).spec
    _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal A"), AgentId("user")))
    at = engine.drafts.held(ROOT)
    _review(engine, monkeypatch, Checker())
    engine.asks_the_person(ROOT)
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    engine.revise(ROOT, _g3(spec), AgentId("user"))
    engine.wait_idle()
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    assert I._its_persons(engine, ROOT) is None and engine.drafts.ids(ROOT) == []
    rec = _last(engine.drafts.ended(ROOT), at)
    assert rec["ended"].startswith("it no longer lands: ") and "criterion g3" in rec["ended"], rec
    assert rec["ended_by"] == "system"


# === at the tool doors: each answers composed naming what of the held act it changed, or refused naming the lift ===

def _door(name, **kw):
    return lambda e: TL.TOOLS[name](e, **kw)


def test_the_measured_defect_two_map_criterion_calls_over_a_held_child_door(engine, monkeypatch):
    """The live measurement of 2026-12-05: a split adding a child held, then two `map_criterion` calls on that node —
    the child survives, and each answer says what the draft holds."""
    _two(engine, monkeypatch)
    assert TL.TOOLS["decompose"](engine, parent_id="root", children=[_k3()], accepted_risks=RISKS)["held"]
    outs = [TL.TOOLS["map_criterion"](engine, parent_id="root", child_id=k, criterion_name="g1") for k in ("k2", "k3")]
    for out in outs:
        assert out.get("held") and "children k3" in out["composed"], out
    kids, covers = _split(engine)
    assert "k3" in kids and "g1" in covers["k2"] and "g1" in covers["k3"], (kids, covers)


@pytest.mark.parametrize("door, said", [
    (_door("decompose", parent_id="root", children=[_k3("part 3, said better")], accepted_risks=RISKS),
     "children k3 contract description changed"),
    (_door("edit_accepted_risks", task_id="root", accepted_risks=[{**RISKS[0], "item": "another fixture"}, RISKS[1]]),
     "register risk fixture dropped"),
    (_door("map_criterion", parent_id="root", child_id="k2", criterion_name="g1"), "it now holds children k3"),
])
def test_a_split_door_over_a_held_split_answers_what_it_changed_door(engine, monkeypatch, door, said):
    _two(engine, monkeypatch)
    TL.TOOLS["decompose"](engine, parent_id="root", children=[_k3()], accepted_risks=RISKS)
    out = door(engine)
    assert out.get("held") and said in out["composed"], out


def test_the_revise_and_signal_doors_over_a_held_version_answer_what_they_changed_door(engine):
    goal = lambda d: {"description": d, "accepted_risks": RISKS, "criteria": [criterion("g1"), criterion("g2")]}
    assert TL.TOOLS["revise"](engine, task_id="root", spec=goal("goal A"), agent="user").get("held")
    out = TL.TOOLS["revise"](engine, task_id="root", spec=goal("goal B"), agent="user")
    assert out.get("held") and "description changed" in out["composed"], out
    TL.TOOLS["signal"](engine, task_id="root", signal="CHALLENGE", source="user", reason="g2 is unclear")
    engine.wait_idle()
    out = TL.TOOLS["signal"](engine, task_id="root", signal="ACCEPT_CHALLENGE", source="user",
                             justification="g2 said again", new_spec=goal("goal C"))
    assert out.get("held") and "signal changed" in out["composed"] and "description changed" in out["composed"], out


def test_a_landing_door_over_what_was_installed_after_the_hold_is_refused_naming_it_door(engine, monkeypatch):
    spec = engine.graph.get_task(ROOT).spec
    _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal A"), AgentId("user")))
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    engine.revise(ROOT, _g3(spec), AgentId("user"))
    engine.wait_idle()
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    _review(engine, monkeypatch, Checker())
    out = TL.TOOLS["auto_decompose"](engine, root_id="root", land=True)
    said = str(out.get("error") or out.get("reason") or out)
    assert out.get("refused") or out.get("error"), out
    assert "root#packet#user" in said and "criterion g3" in said and "same act sent again" in said, out


# === what was installed after the hold is never undone unsaid: `over` carried from the held act ===

def test_the_same_version_sent_again_over_a_later_install_is_refused_naming_it_reverse_refused_naming(engine, monkeypatch):
    """Critic (2a): re-sent, the held version keeps what it was held over — landing it would put g3 out."""
    spec = engine.graph.get_task(ROOT).spec
    goal_a = dataclasses.replace(spec, description="goal A")
    _held(engine, lambda: engine.revise(ROOT, goal_a, AgentId("user")))
    _review(engine, monkeypatch, Checker())
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    engine.revise(ROOT, _g3(spec), AgentId("user"))
    engine.wait_idle()
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    out = TL.TOOLS["revise"](engine, task_id="root", agent="user", spec={
        "description": "goal A", "accepted_risks": RISKS, "criteria": [criterion("g1"), criterion("g2")]})
    said = str(out.get("error"))
    assert out.get("refused") and "root#packet#user" in said and "criterion g3 (added after it was held" in said, out
    assert [c.name for c in engine.graph.get_task(ROOT).spec.criteria] == ["g1", "g2", "g3"]


def test_an_executor_only_restatement_keeps_what_the_child_was_held_over_reverse_refused_naming(engine, monkeypatch):
    """Critic (2b): a restatement that leaves the child's contract as held keeps its hold-time contract (`over`)."""
    _two(engine, monkeypatch)
    k2 = _kid("2", "user")
    k2["spec"]["description"] = "part 2 v2"
    _held(engine, lambda: _decompose(engine, k2))
    now = engine.graph.get_task(TaskId("k2")).spec
    c2b = T._spec_from({"description": "-", "criteria": [criterion("c2b")]}).criteria[0]
    engine.revise(TaskId("k2"), dataclasses.replace(now, criteria=(*now.criteria, c2b)), AgentId("user"))
    engine.wait_idle()
    _held(engine, lambda: _decompose(engine, {**k2, "assignee": "bob"}))
    _review(engine, monkeypatch, Checker())
    with pytest.raises(ValueError) as no:
        engine.land_a_draft(ROOT)
    assert "k2: contract criterion c2b (added after it was held" in str(no.value), str(no.value)
    assert [c.name for c in engine.graph.get_task(TaskId("k2")).spec.criteria] == ["c2", "c2b"]


# === every packet door edits one field over the version its party holds ===

@pytest.mark.parametrize("door", [
    lambda e: TL.TOOLS["edit_criteria"](e, task_id="root", agent="user", criteria=[criterion("g1"), {
        **criterion("g2"), "description": "g2, said otherwise"}]),
    lambda e: TL.TOOLS["edit_accepted_risks"](e, task_id="root", agent="user",
                                              accepted_risks=[{**RISKS[0], "item": "another fixture"}, RISKS[1]]),
    lambda e: TL.TOOLS["edit_scope"](e, task_id="root", agent="user", scope=["no network"]),
    lambda e: e.reassign(ROOT, AgentId("bob")),
], ids=["edit_criteria", "edit_accepted_risks", "edit_scope", "reassign"])
def test_a_packet_door_edits_over_the_held_version_same_item(engine, door):
    """Critic (3): the door's one field is edited over the version its party holds, not over the graph's packet."""
    spec = engine.graph.get_task(ROOT).spec
    _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal A"), AgentId("user")))
    try:
        out = door(engine)
    except DraftUnreviewed as no:
        out = {"composed": no.composed}
    assert "description changed" not in str(out.get("composed")), out
    assert engine.draft(ROOT)[1][2].description == "goal A"


# === acts sent at once: the section that reads, composes and keeps what is held is one ===

class _Contended:
    """The engine's lock, saying when a second thread waits on it."""

    def __init__(self, lock, other):
        self.lock, self.other = lock, other

    def acquire(self, blocking=True, timeout=-1):
        if self.lock.acquire(False):
            return True
        self.other.set()
        return self.lock.acquire(blocking, timeout)

    def release(self):
        self.lock.release()

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *_):
        self.release()


def _at_once(engine, monkeypatch, acts) -> list:
    """What each of `acts`, sent at once, answers it composed, where it was held. The first to come to keep its draft waits there until another comes to keep too (it read
    what is held outside one section) or waits on the section — so a missing section is met every time, with no clock
    deciding it."""
    other, first, raised, keep = threading.Event(), [], [], D.Drafts.keep
    engine._splits = E.Waited(_Contended(engine._splits._lock, other))

    def keeping(self, *a, **kw):
        me = threading.current_thread()
        if me.name.startswith("at-once"):
            if not first:
                first.append(me)
                other.wait(30)
            elif me is not first[0]:
                other.set()
        return keep(self, *a, **kw)
    monkeypatch.setattr(D.Drafts, "keep", keeping)
    gate = threading.Barrier(len(acts))

    def run(act):
        gate.wait()
        try:
            out = act()
        except DraftUnreviewed as no:
            out = {"held": True, "composed": no.composed}
        if isinstance(out, dict) and out.get("held"):
            raised.append(out.get("composed", ""))
    threads = [threading.Thread(target=run, args=(a,), name=f"at-once-{i}") for i, a in enumerate(acts)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    return raised


def test_two_versions_at_once_the_later_is_made_over_the_earlier_at_once(engine, monkeypatch):
    spec = engine.graph.get_task(ROOT).spec
    raised = _at_once(engine, monkeypatch, [
        lambda d=d: engine.revise(ROOT, dataclasses.replace(spec, description=d), AgentId("user")) for d in ("A", "B")])
    first, later = sorted(raised, key=bool)
    assert not first and "description changed" in later, raised


def test_two_parts_at_once_both_are_in_the_draft_at_once(engine, monkeypatch):
    _two(engine, monkeypatch)
    k1 = engine.graph.get_task(TaskId("k1")).spec
    raised = _at_once(engine, monkeypatch, [
        lambda: engine.signalled(SignalData(signal=Signal.ASSIGN, task_id=TaskId("k2"), source=AgentId("user"),
                                            covers=("g1",))),
        lambda: engine.signalled(SignalData(signal=Signal.ASSIGN, task_id=TaskId("k1"), source=AgentId("user"),
                                            spec=dataclasses.replace(k1, description="part 1, said better"),
                                            covers=("g1",)))])
    assert len(raised) == 2
    kids, covers = _split(engine)
    assert "g1" in covers["k2"] and kids["k1"].description == "part 1, said better", (kids, covers)


def test_the_goals_edges_are_held_apart_from_its_version_every_kind(engine):
    """Critic (6): a goal's Dep edges and its version are two acts, each in its own slot (`Drafts.id`)."""
    assert len({engine.drafts.id(ROOT, k, "user") for k in (D.EDGES, VERSION_DRAFT, SPLIT_DRAFT)}) == 3


def test_a_part_act_keeps_what_the_held_split_adds_that_its_own_signal_cannot_land_withdraw(engine, monkeypatch):
    """The part's re-ASSIGN withdraws the held drop of its child — what a review reads is the split that stands — yet
    the held act also moves k1 to bob, which that signal does not carry: kept, never let go unsaid."""
    _two(engine, monkeypatch)
    _held(engine, lambda: T.decompose(engine, "root", [_kid("1", "bob")], drops=["k2"], agent="user"))
    no = _held(engine, lambda: engine.signalled(SignalData(signal=Signal.ASSIGN, task_id=TaskId("k2"),
                                                           source=AgentId("user"), covers=("g2",))))
    assert "drops k2 dropped" in no.composed and _split(engine)[0]["k1"], no.composed


# === the last round: every field of what is held is the party's, and every act of his is made over it ===

def _v2(**more) -> dict:
    """k2 restated with a new contract, its executor named only where `more` names it."""
    return {"task_id": "k2", "covers": ["g2"], **more,
            "spec": {"description": "part 2 v2", "accepted_risks": RISKS, "criteria": [criterion("c2")]}}


@pytest.mark.parametrize("named", [{}, {"assignee": "user"}], ids=["unstated", "stated"])
def test_a_landing_never_undoes_a_reassign_installed_after_the_hold_reverse_refused_naming(engine, monkeypatch, named):
    """Critic (I1): what a landing must not undo is every field of the child as it stood at the hold — its executor too."""
    _two(engine, monkeypatch)
    _held(engine, lambda: _decompose(engine, _v2(**named)))
    engine.reassign(TaskId("k2"), AgentId("bob"))
    engine.wait_idle()
    _review(engine, monkeypatch, Checker())
    out = TL.TOOLS["auto_decompose"](engine, root_id="root", land=True)
    said = str(out.get("error") or out.get("reason") or out)
    assert "k2: executor (changed after it was held, as it was in the held act)" in said, out
    assert str(engine.graph.get_task(TaskId("k2")).assignee) == "bob"


def test_an_executor_left_out_is_unstated_and_kept_same_item(engine, monkeypatch):
    """Critic (I2): a door never states what its caller did not name — k2's executor stays bob."""
    _two(engine, monkeypatch)
    engine.reassign(TaskId("k2"), AgentId("bob"))
    engine.wait_idle()
    no = _held(engine, lambda: _decompose(engine, _v2()))
    assert engine.split_as_it_will_stand(engine.graph.get_task(ROOT))["children"]["k2"]["executor"] == "bob"
    assert "executor" not in no.composed, no.composed


def test_the_packet_that_stands_restated_over_a_held_version_takes_its_place_said_same_item(engine):
    """Critic (I3): restating the packet that stands is an act of the party too — made over the held one, said, held."""
    spec = engine.graph.get_task(ROOT).spec
    _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal A"), AgentId("user")))
    no = _held(engine, lambda: engine.revise(ROOT, spec, AgentId("user")))
    assert "description changed" in no.composed, no.composed
    assert engine.drafts.ids(ROOT) and engine.draft(ROOT)[1][2] == spec, "held, not read as landed"


def test_an_exit_is_never_erased_by_a_new_hold_in_its_slot_lands(engine, monkeypatch):
    """Critic (I4): exit records are appended — a new hold in the same slot keeps the last one's."""
    _held(engine, lambda: _decompose(engine, _kid("1", "user")))
    at = engine.drafts.held(ROOT)
    _review(engine, monkeypatch, Checker())
    engine.land_a_draft(ROOT)
    engine.wait_idle()
    _held(engine, lambda: _decompose(engine, _kid("1", "user"), _kid("2", "user")))
    assert engine.drafts.held(ROOT) == at and _ended(engine)[at]["ended"].startswith("landed"), _ended(engine)
    _review(engine, monkeypatch, Checker())
    engine.land_a_draft(ROOT)
    engine.wait_idle()
    assert [r["draft"] for r in engine.drafts.ended(ROOT) if r["draft"] == at] == [at, at], "both exits on the record"


def test_a_root_made_by_another_act_ends_the_held_creation_saying_so_lands(monkeypatch):
    """Critic (I4): a held creation is read as landed only where the root stands as it states it."""
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    try:
        goal = lambda d: {"description": d, "accepted_risks": RISKS, "criteria": [criterion("g1")]}
        assert T.create_task(e, "root", goal("goal A"), "user").get("held")
        at = e.drafts.held(ROOT)
        monkeypatch.setenv("GFSO_L2_GATE", "0")
        T.create_task(e, "root", goal("goal B"), "user")
        e.wait_idle()
        assert e.drafts.ids(ROOT) == []
        assert _last(e.drafts.ended(ROOT), at)["ended"] == "its node was made by another act"
    finally:
        e.stop()


def test_two_root_creations_at_once_the_later_is_made_over_the_earlier_at_once(monkeypatch):
    """Critic (I5): the root's creation is composed in the one section too."""
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    try:
        goal = lambda d: {"description": d, "accepted_risks": RISKS, "criteria": [criterion("g1")]}
        said = _at_once(e, monkeypatch, [lambda d=d: T.create_task(e, "root", goal(d), "user") for d in ("A", "B")])
        assert sorted(map(bool, said)) == [False, True] and "description changed" in max(said), said
    finally:
        e.stop()


def test_two_goal_edges_at_once_the_later_is_made_over_the_earlier_at_once(engine, monkeypatch):
    """Critic (I5): the goal's own edges are composed in the one section too."""
    _two(engine, monkeypatch)
    said = _at_once(engine, monkeypatch, [lambda k=k: T.add_dependency(engine, k, "root", glue=f"the goal reads {k}",
                                                                       agent="user") for k in ("k1", "k2")])
    assert sorted(map(bool, said)) == [False, True] and "the edge" in max(said), said


# === a held act leaves only once what it states is written: a refusal after the bar keeps it ===

def test_a_version_sent_again_and_refused_after_its_bar_stays_held_lands(engine, monkeypatch):
    """Final critic: re-sent over its answered review, a version refused at its write (a deadline already passed) is
    still held — never recorded as landed, its review never handed to the node."""
    spec = engine.graph.get_task(ROOT).spec
    goal = {"description": "goal A", "accepted_risks": RISKS, "criteria": [criterion("g1"), criterion("g2")]}
    assert TL.TOOLS["revise"](engine, task_id="root", spec=goal, agent="user").get("held")
    at = engine.drafts.held(ROOT)
    _review(engine, monkeypatch, Checker())
    out = TL.TOOLS["revise"](engine, task_id="root", spec=goal, agent="user", deadline="2000-01-01T00:00:00")
    assert out.get("refused") or out.get("error"), out
    assert engine.drafts.ids(ROOT) == [at] and not [r for r in engine.drafts.ended(ROOT) if r["kind"] == VERSION_DRAFT]
    assert engine.graph.get_task(ROOT).spec == spec


def test_a_split_act_over_a_held_one_refused_at_its_write_stays_held_lands(engine, monkeypatch):
    """Final critic: the act made over a held split that needs no review is held until it is written — its write
    refused (here the re-ASSIGN it sends), what it states stays held, nothing recorded as landed."""
    _two(engine, monkeypatch)
    _held(engine, lambda: _decompose(engine, _k3()))
    _held(engine, lambda: engine.signalled(SignalData(signal=Signal.ASSIGN, task_id=TaskId("k2"), source=AgentId("user"),
                                                      assignee=AgentId("bob"), covers=("g2",))))
    at, landed = engine.drafts.held(ROOT), E.Engine._landed

    def refused(self, sd):
        if str(sd.task_id) == "k2":
            raise ValueError("k2's re-ASSIGN refused at its write")
        return landed(self, sd)
    monkeypatch.setattr(E.Engine, "_landed", refused)
    was = len(engine.drafts.ended(ROOT))
    with pytest.raises(ValueError, match="refused at its write"):
        T.decompose(engine, "root", [], drops=["k3"], agent="user")
    assert engine.drafts.ids(ROOT) == [at] and len(engine.drafts.ended(ROOT)) == was, engine.drafts.ended(ROOT)
    assert engine.split_as_it_will_stand(engine.graph.get_task(ROOT))["children"]["k2"]["executor"] == "bob"


# === a held act leaves at the one event that states it landed: its write succeeded — never a value read back ===

@pytest.mark.parametrize("how", ["land_a_draft", "sent_again"])
def test_a_split_held_with_its_rework_bound_leaves_once_written_lands(engine, monkeypatch, how):
    """Critic over 52d70fe2 (1): a split carrying `max_iterations`, which the standing split does not read back, leaves
    once it is written — by its landing, or by the same call sent again."""
    _two(engine, monkeypatch)
    act = lambda: T.decompose(engine, "root", [_k3()], accepted_risks=RISKS, max_iterations=5, agent="user")
    _held(engine, act)
    at = engine.drafts.held(ROOT)
    _review(engine, monkeypatch, Checker())
    engine.land_a_draft(ROOT) if how == "land_a_draft" else act()
    engine.wait_idle()
    assert engine.graph.get_task(TaskId("k3")) is not None
    assert engine.drafts.ids(ROOT) == [] and _last(engine.drafts.ended(ROOT), at)["ended"].startswith("landed")


def test_a_version_made_over_a_held_one_leaves_once_sent_again_and_written_lands(engine, monkeypatch):
    """Critic over 52d70fe2 (2): a version restating the standing packet with a deadline, made over a held goal, is held;
    sent again over its answered review and installed, it leaves on the record."""
    spec, due = engine.graph.get_task(ROOT).spec, datetime.now().replace(microsecond=0) + timedelta(days=30)
    _held(engine, lambda: engine.revise(ROOT, dataclasses.replace(spec, description="goal A"), AgentId("user")))
    at = engine.drafts.held(ROOT)
    _held(engine, lambda: engine.revise(ROOT, spec, AgentId("user"), deadline=due))
    _review(engine, monkeypatch, Checker())
    engine.revise(ROOT, spec, AgentId("user"), deadline=due)
    engine.wait_idle()
    assert engine.graph.get_task(ROOT).deadline == due
    assert engine.drafts.ids(ROOT) == [] and _last(engine.drafts.ended(ROOT), at)["ended"].startswith("landed")


@pytest.mark.parametrize("drop", ["root", "nobody", "k3"])
def test_a_wrong_drop_over_a_held_split_is_refused_by_the_admission_withdraw(engine, monkeypatch, drop):
    """Critic over 52d70fe2 (3): with a split held, a drop of what is no child of the split — the node itself, no node,
    or (`k3`) a child only the held act names, which leaves it — goes to the admission; the wrong ones it refuses."""
    _two(engine, monkeypatch)
    _held(engine, lambda: _decompose(engine, _k3()))
    if drop == "k3":
        T.decompose(engine, "root", [], drops=[drop], agent="user")
        assert engine.drafts.ids(ROOT) == []
        return
    with pytest.raises(AdmissionRefused, match="§11.5") as no:
        T.decompose(engine, "root", [], drops=[drop], agent="user")
    assert not isinstance(no.value, DraftUnreviewed), str(no.value)
    assert "k3" in engine.split_as_it_will_stand(engine.graph.get_task(ROOT))["children"]


def test_a_split_written_whole_with_a_drops_cancel_unknown_leaves_held_no_longer_lands(engine, monkeypatch):
    """Critic over 6499b5d2 (1): an admission whose every write stands, a dropped child's CANCEL not on the log within
    the wait (`Undecided.whole`), is written — the held act leaves; held on, every later act carried its drop and was
    refused."""
    _two(engine, monkeypatch)
    _held(engine, lambda: T.decompose(engine, "root", [], drops=["k2"], agent="user"))
    at = engine.drafts.held(ROOT)
    _review(engine, monkeypatch, Checker())
    cancel = A.cancel_the_dropped
    monkeypatch.setattr(A, "cancel_the_dropped", lambda *a: [*cancel(*a), Undecided("k2's CANCEL is not on the log yet",
                                                                                     True, "k2")])
    with pytest.raises(Undecided) as no:
        engine.land_a_draft(ROOT)
    assert no.value.whole
    engine.wait_idle()
    assert engine.drafts.ids(ROOT) == [] and _last(engine.drafts.ended(ROOT), at)["ended"].startswith("landed")


def test_a_roots_creation_read_while_it_lands_is_landed_not_ended_lands(monkeypatch):
    """Critic over 6499b5d2 (2): a read of the held acts between the root entering the graph and its ASSIGN's row
    reaching its sender ends nothing — the creation leaves as landed, its reading the root's own."""
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    try:
        goal = {"description": "the goal", "accepted_risks": RISKS, "criteria": [criterion("g1"), criterion("g2")]}
        assert T.create_task(e, "root", goal, "user").get("held")
        at = e.drafts.held(ROOT)
        _review(e, monkeypatch, Checker())
        land = AC.Act.land

        def read_then_land(self, entry):
            e.drafts.ids()                   # …a reader in the window: next_step, the issuer, `lapsed`
            land(self, entry)
        monkeypatch.setattr(AC.Act, "land", read_then_land)
        T.create_task(e, "root", goal, "user")
        e.wait_idle()
        assert e.graph.get_task(ROOT) is not None and e.drafts.ids(ROOT) == []
        assert _last(e.drafts.ended(ROOT), at)["ended"].startswith("landed"), e.drafts.ended(ROOT)
        assert the_drafts_review(e._storage, at) == {}
    finally:
        e.stop()


def test_a_resend_joined_to_its_first_leaves_nothing_in_flight_and_a_later_hold_ends_lands(engine, monkeypatch):
    """Critic over 9d8415ce: the same version sent twice at once, the second joined to the first, leaves no landing in
    flight once the move is known — and a later hold in the slot still ends at its node's cancellation."""
    spec = engine.graph.get_task(ROOT).spec
    goal = lambda d: dataclasses.replace(spec, description=d)
    _held(engine, lambda: engine.revise(ROOT, goal("goal A"), AgentId("user")))
    _review(engine, monkeypatch, Checker())
    go, take = threading.Event(), AC.Act.take
    monkeypatch.setattr(AC.Act, "take", lambda self: go.wait(30) and take(self))
    threads = [threading.Thread(target=lambda: engine.revise(ROOT, goal("goal A"), AgentId("user"))) for _ in range(2)]
    for t in threads:
        t.start()
    for _ in range(300):
        if len(engine.drafts.landing) == 2:
            break
        threading.Event().wait(0.05)
    go.set()
    for t in threads:
        t.join(30)
    engine.wait_idle()
    assert engine.graph.get_task(ROOT).spec.description == "goal A" and engine.drafts.landing == [], engine.drafts.landing
    _held(engine, lambda: engine.revise(ROOT, goal("goal B"), AgentId("user")))
    engine.send_signal_sync(SignalData(signal=Signal.CANCEL, task_id=ROOT, source=AgentId("user"), reason="not needed"))
    engine.wait_idle()
    assert engine.graph.get_state(ROOT) == State.CANCELLING and engine.drafts.ids(ROOT) == []
