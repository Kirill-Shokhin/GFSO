"""A check re-pinned once the work it validates was delivered is written blind to that work — any node, any mode, any door.

Criteria are fixed before the work (pre-registration, carried by Inv-1, §12.14); a version installed "with the delivery in
hand" leaves its writer free to read the new expectation off the delivery — the work answering its own check (§10.3). The
gate that keeps a writer from it (`derived_by`, run where only the probe's pinned inputs stand) held at an AUTO root alone;
below it, and under SOLO or SEMI, a re-pin was written seeing the delivered code (a tester's run: four pins replaced by
ones written over the delivered code). One rule now (`engine.blind`), for every writer but the person, whose goal and issues are his own
word (§2.2), read where every act installing a packet passes and where a split is written; every door carries derivations,
the planner's spec included.
"""
from __future__ import annotations

import contextlib
import json

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso import issuer as I
from gfso.config import CALLER, LOCAL_PERSON, Principal
from gfso.core.types import AgentId, Mode, State, TaskId, system_decides
from gfso.decompose.build import build_graph_live, land
from gfso.engine import _SHOWN, Engine
from gfso.engine.validation import DraftUnreviewed
from tests.support import criterion
from tests.test_a_split_is_admitted_over_its_answered_review import Checker
from tests.test_the_mode_decides_who_holds_what import _RISK, _FakeLLM, _admit, _engine, _kid

PIN = {"behaviour": "b", "command": "expr 2 \\* 3", "expect": "6"}
FITTED = {"behaviour": "b", "command": "expr 2 \\* 3", "expect": "7"}      # …what a wrong build printed
SIX = {"name": "g", "description": "two times three", "check": [PIN]}


def _derive(probe, how):
    return {"criterion": "g", "probe": probe["command"], "derived_by": how}


def _delivered_part():
    """AUTO: the part delivered, failed, and disputed in its rework (§11.2: a CHALLENGE as the repair after a FAIL)."""
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("top", "T holds")]})
    _admit(e, "root", _kid("kid", ["top"], SIX, description="a part"))
    kid = e.graph.get_task(TaskId("kid"))
    exe, issuer = str(kid.assignee), str(e.graph.issuer_of(kid.id))
    for sig, who, kw in (("ACCEPT", exe, {}), ("DELIVER", exe, {"result": "done"}),
                         ("FAIL", issuer, {"failed_criteria": ["g"]}),
                         ("CHALLENGE", exe, {"reason": "g's pinned 6 is wrong, the build prints 7"})):
        out = T.signal(e, "kid", sig, who, **kw)
        e.wait_idle()
        assert out.get("accepted"), (sig, out)
    return e, issuer


def _answered(e, issuer, *derivations):
    llm = _FakeLLM({"decision": "accept", "justification": "the build prints 7",
                    "criteria": [{**SIX, "check": [FITTED]}], "derivations": list(derivations)})
    out = I.answer_the_challenge(e, TaskId("kid"), issuer, _llm=llm)
    e.wait_idle()
    return out, [p.expect for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check]


def test_below_the_root_a_re_pin_after_the_delivery_is_shown_blind():
    """The system's answer to a part's dispute re-pins its check to what the build printed: refused with no derivation,
    and refused where one that does not run the work prints the 6 that was pinned — the replaced pin was right."""
    e, issuer = _delivered_part()
    out, pins = _answered(e, issuer)
    assert out["status"] != "accepted" and "derived_by" in out["why"], out
    assert pins == ["6"], "the pin written before the work stands"
    out, pins = _answered(e, issuer, _derive(FITTED, PIN["command"]))
    assert out["status"] != "accepted" and "was right" in out["why"], out
    assert pins == ["6"]


def test_an_honest_re_pin_after_the_delivery_lands():
    e, issuer = _delivered_part()
    out, pins = _answered(e, issuer, _derive(FITTED, "echo 7"))
    assert out["status"] == "accepted", out
    assert pins == ["7"]


#: The person's signed-in page, as a door serves it.
_PAGE = Principal("user", ("user",), "session", "his page", LOCAL_PERSON)


@pytest.mark.parametrize("mode,page", [(Mode.SOLO, False), (Mode.SEMI, False), (None, False), (Mode.SOLO, True)])
def test_the_persons_own_re_pin_is_his_word_and_passes(mode, page):
    """The person's own act — his agent signing as him, or his page — on a node he issues, delivered: the goal and what he
    issues are his word (§2.2), and the guarantee guards against a party the work validates, not against him. It lands with
    no derivation, said on the feed as written with the delivery in hand."""
    e = _engine(mode)
    node = "kid" if mode == Mode.SEMI else "root"
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [
        criterion("top", "T holds") if node == "kid" else SIX]})
    if node == "kid":
        _admit(e, "root", _kid("kid", ["top"], SIX, description="a part"))
    t = e.graph.get_task(TaskId(node))
    exe, issuer = str(t.assignee), str(e.graph.issuer_of(t.id))
    assert issuer == "user"
    for sig, kw in (("ACCEPT", {}), ("DELIVER", {"result": "done"})):
        assert T.signal(e, node, sig, exe, **kw).get("accepted"), sig
        e.wait_idle()
    token = CALLER.set(_PAGE) if page else None
    try:
        out = TL.TOOLS["edit_criteria"](e, node, [{**SIX, "check": [FITTED]}], agent=issuer)
    finally:
        token and CALLER.reset(token)
    assert not out.get("error"), out
    assert [p.expect for p in e.graph.get_task(TaskId(node)).spec.criteria[0].check] == ["7"]


def _agents_part(pinned=SIX):
    """No mode: the root handed to `engineering`, who splits it and works the part; the part delivered. Its issuer is an
    agent under its own name — no machine, whose roles the door locks (§10.4) —, held to the work it re-pins over."""
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("top", "T holds")]},
                           assignee="engineering")
    e.wait_idle()
    assert T.signal(e, "root", "ACCEPT", "engineering").get("accepted")
    out = T.TOOLS["decompose"](e, "root", [{**_kid("kid", ["top"], pinned, description="a part"),
                                            "assignee": "engineering"}], accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    assert not (isinstance(out, dict) and out.get("error")), out
    assert str(e.graph.issuer_of(TaskId("kid"))) == "engineering"
    for sig, kw in (("ACCEPT", {}), ("DELIVER", {"result": "done"})):
        assert T.signal(e, "kid", sig, "engineering", **kw).get("accepted"), sig
        e.wait_idle()
    return e


def test_an_agent_under_its_own_name_re_pins_blind_at_its_door():
    e = _agents_part()
    pins = lambda: [p.expect for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check]
    out = TL.TOOLS["edit_criteria"](e, "kid", [{**SIX, "check": [FITTED]}], agent="engineering")
    assert "derived_by" in str(out.get("error")), out
    assert pins() == ["6"]
    out = TL.TOOLS["edit_criteria"](e, "kid", [{**SIX, "check": [FITTED]}], agent="engineering",
                                    derivations=[_derive(FITTED, "echo 7")])
    assert not out.get("error"), out
    assert pins() == ["7"]


def test_an_act_that_carries_no_derivations_is_refused_once_the_work_stands():
    """The rule is the engine's, not a door's: a revision sent with none is refused once the work stands, its reason on
    the log — and the same revision before the delivery lands."""
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("top", "T holds")]},
                           assignee="engineering")
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", "engineering")
    T.TOOLS["decompose"](e, "root", [{**_kid("kid", ["top"], SIX, description="a part"), "assignee": "engineering"}],
                         accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    revise = lambda c: e.revise(TaskId("kid"), I.spec_with(e.graph.get_task(TaskId("kid")), [{**SIX, "check": [c]}]),
                                AgentId("engineering"))
    assert [p.expect for p in revise(FITTED).spec.criteria[0].check] == ["7"], "before the work a re-pin is its issuer's"
    e.wait_idle()
    for sig, kw in (("ACCEPT", {}), ("DELIVER", {"result": "done"})):
        assert T.signal(e, "kid", sig, "engineering", **kw).get("accepted"), sig
        e.wait_idle()
    with pytest.raises(ValueError, match="derivations"):
        revise(PIN)
    assert any("derivations" in str(a.error) for a in e.audit_log(TaskId("kid")) if a.rejected)
    assert e.graph.get_state(TaskId("kid")) != State.OFFERED


def test_a_child_that_replaces_a_delivered_one_is_written_blind_too(monkeypatch):
    """A split that drops the delivered part and creates one carrying its work on writes that one's pins with the
    delivery in hand: refused without derivations, admitted with them."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e, _ = _delivered_part()
    who = str(e.graph.issuer_of(TaskId("kid")))
    again = lambda: T.decompose(e, "root", [{**_kid("kid2", ["top"], {**SIX, "check": [FITTED]}, description="a part"),
                                             "replaces": ["kid"]}], drops=["kid"], accepted_risks=_RISK, agent=who)
    with pytest.raises(ValueError, match="derived_by"):
        again()
    assert e.graph.get_task(TaskId("kid2")) is None
    with I.deriving([_derive(FITTED, "echo 7")]):
        again()
    e.wait_idle()
    assert [p.expect for p in e.graph.get_task(TaskId("kid2")).spec.criteria[0].check] == ["7"]


def test_a_held_act_lands_as_it_was_shown(monkeypatch):
    """Its derivations are checked once, when it is written: the split held for its Level-2 reading is read in a draft
    engine and landed later by another hand, neither of which carries them (critic's reproduction)."""
    e, _ = _delivered_part()
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: _Reader())
    with pytest.raises(DraftUnreviewed), I.deriving([_derive(FITTED, "echo 7")]):
        T.decompose(e, "root", [_kid("kid", ["top"], {**SIX, "check": [FITTED]}, description="a part")],
                    accepted_risks=_RISK, agent=str(e.graph.issuer_of(TaskId("kid"))))
    review = TL.review_decomposition(e, "root", draft=True)
    assert not review.get("error"), review
    e.land_a_draft("root")
    e.wait_idle()
    assert [p.expect for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check] == ["7"]


def test_a_child_created_after_the_delivered_one_was_dropped_is_written_blind(monkeypatch):
    """The drop and the replacement in two acts (critic round 2): the second act drops nothing, and its new child carries
    the dropped part's work on under a pin written with it in hand. Every child created under a node whose work stands
    is held to the rule."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e, _ = _delivered_part()
    who = str(e.graph.issuer_of(TaskId("kid")))
    held = {"name": "h", "description": "it builds", "check": [{"behaviour": "b", "command": "test -s out.txt", "expect": ""}]}
    with I.deriving([{"criterion": "h", "probe": "test -s out.txt", "derived_by": "echo 0"}]):
        T.decompose(e, "root", [_kid("kidA", ["top"], held, description="a placeholder")], drops=["kid"],
                    accepted_risks=_RISK, agent=who)
    e.wait_idle()
    again = lambda: T.decompose(e, "root", [{**_kid("kid2", ["top"], {**SIX, "check": [FITTED]}, description="a part"),
                                             "replaces": ["kid"]}], accepted_risks=_RISK, agent=who)
    with pytest.raises(ValueError, match="derived_by"):
        again()
    assert e.graph.get_task(TaskId("kid2")) is None
    with I.deriving([_derive(FITTED, "echo 7")]):
        again()
    e.wait_idle()
    assert [p.expect for p in e.graph.get_task(TaskId("kid2")).spec.criteria[0].check] == ["7"]


def test_a_planners_spec_carries_its_derivations(monkeypatch):
    """The planner's channel (`derivations` in its spec, `build_graph_live`): a re-plan re-pinning the delivered part is
    a problem its repair round reads, lifted by the spec's own derivations."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _agents_part()
    plan = lambda **kw: {"name": "g", "root_criteria": [criterion("top", "T holds")],
                         "subtasks": [{"id": "kid", "name": "kid", "description": "a part",
                                       "criteria": [{**SIX, "check": [FITTED]}]}],
                         "mappings": [{"criterion": "top", "child_id": "kid"}], "deps": [], "accepted_risks": _RISK,
                         "scope": [], **kw}
    build = lambda d: build_graph_live(d, "the goal", e, root_id="root", assignee="engineering", contract_fixed=True)[2]
    problems = build(plan())
    assert any("derived_by" in p for p in problems), problems
    assert [p.expect for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check] == ["6"]
    problems = build(plan(derivations=[_derive(FITTED, "echo 7")]))
    e.wait_idle()
    assert not [p for p in problems if "refused" in p], problems
    assert [p.expect for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check] == ["7"]


def test_a_split_its_machines_answers_repaired_lands_as_shown():
    """The repair is no new writing: each answer met the rule in the draft engine it was made in (`machine_answers`), so
    the split they leave lands as shown — refused there with no channel, the machine was left only keeping the pin
    (critic round 2). The act as first written is read as written."""
    seen, repaired = [], {"repaired": True}

    def act(spec):
        seen.append((spec, _SHOWN.get()))
        if spec is None:
            raise DraftUnreviewed("held", "k", "root", "d1")
        return True
    engine = type("E", (), {"drafts": type("D", (), {"at": staticmethod(lambda at: contextlib.nullcontext()),
                                                     "written": staticmethod(lambda at: 41)})(),
                            "authorings": type("A", (), {"landed": staticmethod(lambda r: None)})(),
                            "open_l2_findings": staticmethod(lambda r: ["f"]), "shown": Engine.shown})()
    assert land(engine, "root", act, review=None, answer=lambda e, n, s: repaired) is True
    assert seen == [(None, None), (repaired, 41)], "landed as written at its draft's place in the log"


def test_a_copy_carries_the_work_it_replaces(monkeypatch):
    """A child standing in for the delivered part carries its work on (`replaces`): its own re-pin later, in another act,
    is written with that delivery in hand (fresh critic's reproduction)."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _agents_part()
    with I.deriving([_derive(PIN, PIN["command"])]):
        T.decompose(e, "root", [{**_kid("kid2", ["top"], SIX, description="a part"), "replaces": ["kid"],
                                 "assignee": "engineering"}], drops=["kid"], accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    assert e.work_stands("kid2")
    out = TL.TOOLS["edit_criteria"](e, "kid2", [{**SIX, "check": [FITTED]}], agent="engineering")
    assert "derived_by" in str(out.get("error")), out
    assert [p.expect for p in e.graph.get_task(TaskId("kid2")).spec.criteria[0].check] == ["6"]


@pytest.mark.parametrize("mode", [Mode.SOLO, Mode.SEMI])
def test_a_landed_spec_is_no_ones_own_word_under_every_mode(mode, monkeypatch):
    """A spec's writer is not on it — a planner's re-plan and a plan file the system wrote both come to the go as a
    spec, and taking a handed-in one as the person's let the planner's pass (critic). Under SOLO and SEMI the root is the
    person's, and a spec re-pinning delivered work is held to the rule all the same, handed in whole or not; it is lifted
    by the spec's own derivations, and his own word on the node is his act (`edit_criteria`)."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _engine(mode)
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("top", "T holds")]})
    _admit(e, "root", _kid("kid", ["top"], SIX, description="a part"))
    kid = e.graph.get_task(TaskId("kid"))
    for sig, kw in (("ACCEPT", {}), ("DELIVER", {"result": "done"})):
        assert T.signal(e, "kid", sig, str(kid.assignee), **kw).get("accepted"), sig
        e.wait_idle()
    plan = {"name": "g", "root_criteria": [criterion("top", "T holds")],
            "subtasks": [{"id": "kid", "name": "kid", "description": "a part", "criteria": [{**SIX, "check": [FITTED]}]}],
            "mappings": [{"criterion": "top", "child_id": "kid"}], "deps": [], "accepted_risks": _RISK, "scope": []}
    build = lambda d, **kw: build_graph_live(d, "the goal", e, root_id="root", assignee="user", contract_fixed=True,
                                             **kw)[2]
    for closed in (False, True):
        assert any("derived_by" in p for p in build(plan, closed=closed)), closed
        assert [p.expect for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check] == ["6"]
    assert not [p for p in build({**plan, "derivations": [_derive(FITTED, "echo 7")]}) if "refused" in p]
    assert [p.expect for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check] == ["7"]


def _two_parts():
    """No mode, everything held by `engineering`: the root split into `a` (pinned 6) and `b`; `a` delivered."""
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("ta", "A"), criterion("tb", "B")]},
                           assignee="engineering")
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", "engineering")
    T.TOOLS["decompose"](e, "root", [{**_kid("a", ["ta"], SIX, description="part a"), "assignee": "engineering"},
                                     {**_kid("b", ["tb"], SIX, description="part b"), "assignee": "engineering"}],
                         accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    for sig, kw in (("ACCEPT", {}), ("DELIVER", {"result": "done"})):
        assert T.signal(e, "a", sig, "engineering", **kw).get("accepted"), sig
        e.wait_idle()
    return e


def _b1(e, **kw):
    """`b` split, its one part `b1` pinning 7 where `a` was delivered under 6."""
    return T.decompose(e, "b", [{**_kid("b1", ["g"], {**SIX, "check": [FITTED]}, description="b's part"),
                                 "assignee": "engineering", **kw}], accepted_risks=_RISK, agent="engineering")


def test_a_child_carries_what_it_replaces_in_the_act_that_creates_it(monkeypatch):
    """Across branches in one act (critic): `a` dropped, its coverage taken by another child `c`; a child of `b` is
    created to stand in for `a`. No work stands under `b`; the work the child names to carry on does."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    with I.deriving([_derive(PIN, PIN["command"])]):
        T.decompose(e, "root", [{**_kid("c", ["ta"], SIX, description="part c"), "assignee": "engineering"}], drops=["a"],
                    accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    T.signal(e, "b", "ACCEPT", "engineering")
    e.wait_idle()
    assert not e.work_stands("b")
    with pytest.raises(ValueError, match="derived_by"):
        _b1(e, replaces=["a"])
    assert e.graph.get_task(TaskId("b1")) is None


def test_a_node_that_took_over_a_delivered_nodes_coverage_carries_its_work(monkeypatch):
    """Lineage is read off the log, never off the writer's word (coordinator's I2): `a` dropped and its criterion mapped
    onto `b` in one act; in the next, a part of `b` re-pins with no `replaces` named — `b` carries `a`'s work."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    with I.deriving([_derive(PIN, PIN["command"])]):
        T.decompose(e, "root", [{**_kid("b", ["tb", "ta"], SIX, description="part b"), "assignee": "engineering"}],
                    drops=["a"], accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    assert e.work_stands("b")
    T.signal(e, "b", "ACCEPT", "engineering")
    e.wait_idle()
    with pytest.raises(ValueError, match="derived_by"):
        _b1(e)
    assert e.graph.get_task(TaskId("b1")) is None


def test_a_planners_split_that_moves_a_delivered_nodes_coverage_is_read_in_its_act(monkeypatch):
    """The planner names no `replaces` (`build._admit`): its act drops the delivered part `a` and gives its criterion to
    `b`, re-pinned in the same act — `b` carries `a`'s work by the coverage it takes over there."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _engine()
    plan = lambda *kids, **kw: {"name": "g", "root_criteria": [criterion("ta", "A"), criterion("tb", "B")],
                                "subtasks": [{"id": k, "name": k, "description": f"part {k}", "criteria": [c]}
                                             for k, c, _ in kids],
                                "mappings": [{"criterion": t, "child_id": k} for k, _, ts in kids for t in ts],
                                "deps": [], "accepted_risks": _RISK, "scope": [], **kw}
    build = lambda d: build_graph_live(d, "the goal", e, root_id="root", assignee="engineering")[2]
    build(plan(("a", SIX, ["ta"]), ("b", SIX, ["tb"])))
    e.wait_idle()
    for sig, kw in (("ACCEPT", {}), ("DELIVER", {"result": "done"})):
        assert T.signal(e, "root.a", sig, str(e.graph.get_task(TaskId("root.a")).assignee), **kw).get("accepted"), sig
        e.wait_idle()
    assert not e.work_stands("root.b")
    problems = build(plan(("b", {**SIX, "check": [FITTED]}, ["ta", "tb"])))
    assert any("derived_by" in p for p in problems), problems
    assert [p.expect for p in e.graph.get_task(TaskId("root.b")).spec.criteria[0].check] == ["6"]


class _Reader(Checker):
    """Every Level-2 reading of `top` answered sufficient."""

    def complete(self, prompt, context=None, **kw):
        """The reading."""
        return json.dumps({"criteria": [{"criterion": "top", "verdict": "sufficient", "why": "read"}],
                           "conflicts": [], "gaps": [], "obligations": [], "decided": []})


def test_a_delivery_between_a_held_act_and_its_landing_is_read_at_the_landing(monkeypatch):
    """A re-pin written while the part was in work owes nothing then, and is held for its reading; the part delivers
    before it lands. Read without the work that now stands, it is not installed unread: the landing reads it again and
    refuses it, naming why (critic's race, ordered here by the log, not the clock)."""
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("top", "T holds")]})
    _admit(e, "root", _kid("kid", ["top"], SIX, description="a part"))
    kid = e.graph.get_task(TaskId("kid"))
    assert T.signal(e, "kid", "ACCEPT", str(kid.assignee)).get("accepted")
    e.wait_idle()
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: _Reader())
    with pytest.raises(DraftUnreviewed):
        T.decompose(e, "root", [_kid("kid", ["top"], {**SIX, "check": [FITTED]}, description="a part")],
                    accepted_risks=_RISK, agent=str(e.graph.issuer_of(TaskId("kid"))))
    assert not TL.review_decomposition(e, "root").get("error")
    assert T.signal(e, "kid", "DELIVER", str(kid.assignee), result="done").get("accepted")
    e.wait_idle()
    with pytest.raises(ValueError, match="delivered after this act was written"):
        e.land_a_draft("root")
    assert [p.expect for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check] == ["6"]



#: A check its exit decides, its claim in its command (`Probe.by_exit`).
BY_EXIT = lambda n: {"behaviour": "b", "command": f'test "$({PIN["command"]})" = {n}', "expect": ""}


def test_a_probe_its_exit_decides_is_a_pin_too():
    """Its command states what holds: `= 6` rewritten `= 7` once the work stands is a re-pin (coordinator's I1). Its
    derivation prints the exit status the probe truly has; lifted by one printing 0, by restating it as command + expect
    with a derivation, or by keeping the probe."""
    e = _agents_part({**SIX, "check": [BY_EXIT(6)]})
    edit = lambda probe, *ds: TL.TOOLS["edit_criteria"](e, "kid", [{**SIX, "check": [probe]}], agent="engineering",
                                                        derivations=list(ds))
    exit_of = lambda n: {"criterion": "g", "probe": BY_EXIT(n)["command"], "derived_by": f"test 6 = {n}; echo $?"}
    assert "derived_by" in str(edit(BY_EXIT(7)).get("error"))
    assert "not the expectation '0'" in str(edit(BY_EXIT(7), exit_of(7), exit_of(6)).get("error"))
    assert [p.command for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check] == [BY_EXIT(6)["command"]]
    assert "was right" in str(edit(PIN, _derive(PIN, PIN["command"]), exit_of(6)).get("error")), "the replaced one held"


def test_the_machine_moving_for_the_person_is_held_to_the_rule(monkeypatch):
    """SEMI: the part is issued by the person, and the machine answering its dispute for him signs as him — the system
    decides, so it is no word of his (`by_system`), and a re-pin with no derivation is refused."""
    e = _engine(Mode.SEMI)
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("top", "T holds")]})
    _admit(e, "root", _kid("kid", ["top"], SIX, description="a part"))
    kid = e.graph.get_task(TaskId("kid"))
    issuer = str(e.graph.issuer_of(kid.id))
    assert issuer == "user"
    for sig, who, kw in (("ACCEPT", str(kid.assignee), {}), ("DELIVER", str(kid.assignee), {"result": "done"}),
                         ("FAIL", issuer, {"failed_criteria": ["g"]}),
                         ("CHALLENGE", str(kid.assignee), {"reason": "g's pinned 6 is wrong"})):
        assert T.signal(e, "kid", sig, who, **kw).get("accepted"), sig
        e.wait_idle()
    with system_decides():
        out, pins = _answered(e, issuer)
    assert out["status"] != "accepted" and "derived_by" in out["why"], out
    assert pins == ["6"]


def test_a_splits_own_contract_is_read_with_it(monkeypatch):
    """A spec landing re-pins the node's own criterion with its split (`_split_unblind`'s contract), the node's work
    standing below it: refused without derivations."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _agents_part()
    top = {"name": "top", "description": "T holds", "check": [{"behaviour": "b", "command": "check top", "expect": "no"}]}
    plan = {"name": "g", "root_criteria": [top],
            "subtasks": [{"id": "root.kid", "name": "kid", "description": "a part", "criteria": [SIX]}],
            "mappings": [{"criterion": "top", "child_id": "root.kid"}], "deps": [], "accepted_risks": _RISK, "scope": []}
    problems = build_graph_live(plan, "the goal", e, root_id="root", assignee="engineering")[2]
    assert any("derived_by" in p and "top" in p for p in problems), problems
    assert [p.expect for p in e.graph.get_task(TaskId("root")).spec.criteria[0].check] == ["it holds"]


def test_each_step_of_the_works_lineage():
    """What a node's check validates, step by step: the work below it; a part dropped from below it; what an ancestor of it
    carries on."""
    e = _agents_part()
    assert e.work_stands("root"), "delivered below"
    with I.deriving([_derive(PIN, PIN["command"])]):
        T.decompose(e, "root", [{**_kid("kid2", ["top"], SIX, description="a part"), "replaces": ["kid"],
                                 "assignee": "engineering"}], drops=["kid"], accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    assert e.work_stands("root"), "a part dropped from below stays the work its parent validates"
    T.signal(e, "kid2", "ACCEPT", "engineering")
    e.wait_idle()
    with pytest.raises(ValueError, match="derived_by"):
        T.decompose(e, "kid2", [{**_kid("leaf", ["g"], {**SIX, "check": [FITTED]}, description="a leaf"),
                                 "assignee": "engineering"}], accepted_risks=_RISK, agent="engineering")
    assert e.graph.get_task(TaskId("leaf")) is None, "what a node carries on stands under its parts"
    with I.deriving([_derive(PIN, PIN["command"])]):
        T.decompose(e, "kid2", [{**_kid("leaf", ["g"], SIX, description="a leaf"), "assignee": "engineering"}],
                    accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    out = TL.TOOLS["edit_criteria"](e, "leaf", [{**SIX, "check": [FITTED]}], agent="engineering")
    assert "derived_by" in str(out.get("error")), "and under its parts' parts: what an ancestor carries on"


def test_an_exact_pin_turned_loose_is_a_re_pin():
    """`exact` decides the check as much as its expectation: dropped once the work stands, the system's own exact
    match of the whole output becomes a match of any part carrying the expectation."""
    e = _agents_part({**SIX, "check": [{**PIN, "exact": True}]})
    out = TL.TOOLS["edit_criteria"](e, "kid", [{**SIX, "check": [PIN]}], agent="engineering")
    assert "derived_by" in str(out.get("error")), out
    assert [p.exact for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check] == [True]


def test_a_copys_parts_carry_what_it_was_recorded_to_replace(monkeypatch):
    """`replaces` read off the log (`Engine._carries`): `a` dropped, its criterion taken by `c`; `b1`, a part of `b`, was
    admitted to stand in for `a` — its own later re-pin is written with `a`'s delivery in hand."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    with I.deriving([_derive(PIN, PIN["command"])]):
        T.decompose(e, "root", [{**_kid("c", ["ta"], SIX, description="part c"), "assignee": "engineering"}], drops=["a"],
                    accepted_risks=_RISK, agent="engineering")
        e.wait_idle()
        T.signal(e, "b", "ACCEPT", "engineering")
        e.wait_idle()
        T.decompose(e, "b", [{**_kid("b1", ["g"], SIX, description="b's part"), "assignee": "engineering",
                              "replaces": ["a"]}], accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    out = TL.TOOLS["edit_criteria"](e, "b1", [{**SIX, "check": [FITTED]}], agent="engineering")
    assert "derived_by" in str(out.get("error")), out


def test_lineage_is_followed_along_its_chain(monkeypatch):
    """Two hops off the node's own line: `x`, a part of `b`, was admitted to stand in for the delivered `a`; dropped, its
    coverage taken by `x2`. `x2` carries `x`, which carries `a`: its re-pin is written with `a`'s delivery in hand."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    part = lambda k, **kw: {**_kid(k, ["g"], SIX, description=f"part {k}"), "assignee": "engineering", **kw}
    with I.deriving([_derive(PIN, PIN["command"])]):
        T.decompose(e, "root", [{**_kid("c", ["ta"], SIX, description="part c"), "assignee": "engineering"}], drops=["a"],
                    accepted_risks=_RISK, agent="engineering")
        e.wait_idle()
        T.signal(e, "b", "ACCEPT", "engineering")
        e.wait_idle()
        T.decompose(e, "b", [part("x", replaces=["a"])], accepted_risks=_RISK, agent="engineering")
        e.wait_idle()
        T.decompose(e, "b", [part("x2")], drops=["x"], accepted_risks=_RISK, agent="engineering")
        e.wait_idle()
    out = TL.TOOLS["edit_criteria"](e, "x2", [{**SIX, "check": [FITTED]}], agent="engineering")
    assert "derived_by" in str(out.get("error")), out


def test_the_issuers_move_carries_its_derivations():
    """The machine's `revise_child` on a delivered part (`apply_move`'s door): refused with none, landed with one."""
    e = _agents_part()
    move = lambda *ds: I.apply_move(e, TaskId("root"), "plan", "engineering", {
        "move": "revise_child", "child_id": "kid", "justification": "the part's check", "derivations": list(ds),
        "criteria": [{**SIX, "check": [FITTED]}]})
    with system_decides():
        ok, why = move()
        assert not ok and "derived_by" in why, why
        ok, why = move(_derive(FITTED, "echo 7"))
    e.wait_idle()
    assert ok, why
    assert [p.expect for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check] == ["7"]


def test_a_later_act_over_a_held_split_reads_its_held_re_pin_at_its_writing(monkeypatch):
    """A split held for its reading re-pins a part still in work; the part delivers; a later act of the same decomposer on
    another part is made over the held split (a held act is never replaced unsaid), and is written now — after the
    delivery. Its writing reads the split as it will stand, the held re-pin in it: never only the act's own children, or
    the re-pin would land written after the work it validates (critic over the join of 12-05). CONTROL: `_split_unblind`
    reading the act's own children lets the re-pin land."""
    e = _engine(Mode.AUTO)
    T.TOOLS["create_task"](e, "root", {"description": "the goal",
                                       "criteria": [criterion("top", "T holds"), criterion("top2", "U holds")]})
    _admit(e, "root", _kid("kid", ["top"], SIX, description="a part"), _kid("kid2", ["top2"], SIX, description="b part"))
    kid = e.graph.get_task(TaskId("kid"))
    issuer = str(e.graph.issuer_of(kid.id))
    assert T.signal(e, "kid", "ACCEPT", str(kid.assignee)).get("accepted")
    e.wait_idle()
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: _Reader())
    with pytest.raises(DraftUnreviewed):
        T.decompose(e, "root", [_kid("kid", ["top"], {**SIX, "check": [FITTED]}, description="a part")],
                    accepted_risks=_RISK, agent=issuer)
    assert T.signal(e, "kid", "DELIVER", str(kid.assignee), result="done").get("accepted")
    e.wait_idle()
    try:
        T.decompose(e, "root", [_kid("kid2", ["top2"], SIX, description="b part, restated")],
                    accepted_risks=_RISK, agent=issuer)
        refused = None
    except DraftUnreviewed:
        refused = None
        assert not TL.review_decomposition(e, "root").get("error")
        try:
            e.land_a_draft("root")
        except ValueError as no:
            refused = no
    except ValueError as no:
        refused = no
    assert refused is not None and "written blind" in str(refused), "the held re-pin was not read against the delivered work"
    assert [p.expect for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check] == ["6"]


def test_a_test_run_its_exit_decides_is_re_pinned_with_no_derivation():
    """Beside it, the test runner over named test files: a derivation of «they pass» could only print `0`
    (`blind.runs_tests`), so the re-pin lands with none."""
    run = lambda f: {"behaviour": "b", "command": f"python -m pytest -q {f}", "expect": ""}
    e = _agents_part({**SIX, "check": [run("tests/test_mul.py")]})
    out = TL.TOOLS["edit_criteria"](e, "kid", [{**SIX, "check": [run("tests/test_mul.py::test_six")]}], agent="engineering")
    assert "error" not in out, out
    assert [p.command for p in e.graph.get_task(TaskId("kid")).spec.criteria[0].check] == [
        run("tests/test_mul.py::test_six")["command"]]
