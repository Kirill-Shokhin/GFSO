"""The decompose/refine guarantees, driven deterministically (FakeLLM, no network):
- TOTAL MONADA: decompose(depth=N) ≡ init (search + fold over the empty state → spec) + build
  through the FSM + (N−1) × refine, where refine applies the SAME operation to the BUILT GRAPH as
  the state (search over the real projection → fold-patch → merge → rebuild as revision);
- early exits: ALREADY-COVERED (searcher) and empty-fold (auditor) — depth = upper bound;
- the ONE textual read of the state is the graph's own projection (Engine.project) — no separate renderer;
- extract_spec is the exact inverse of build (roundtrip); rebuild preserves existing children's Del;
- the build is verified: problems → bounded repair → clean list_holes, or an HONEST residue."""
import json

import pytest

import gfso.decompose as _D
import gfso.tools_llm as _TL

from gfso import decompose as D, tools_llm as T
from gfso.core.types import Verdict, TaskId, AgentId, AcceptedRiskItem, SignalData, Signal, State
from gfso.decompose import decompose_into, decompose_spec, refine, extract_spec
from gfso.issuer import issuer_context
from gfso.decompose.loop import (SEARCH_PROMPT, FOLD_SCHEMA, AGREE_SCHEMA, fold_merge, shape,
                                 SEARCH_FAST, AUDIT_FAST)
from tests.support import criterion as _criterion, instrument_passes, make_engine, pinned, procedure_under


def criterion(name: str, description: str = "", **kw) -> dict:
    """A criterion as the fake model writes it: naming the words of the request ("task") it states, as the real one is
    asked to — one that names none is the system's own, and its repair is a round these sequences do not script."""
    return _criterion(name, description, **{"asked": "task", **kw})


class FakeLLM:
    """Queues per channel; records (kind, user) per call so the loop shape is assertable."""
    def __init__(self, texts, specs):
        self.texts, self.specs, self.calls = list(texts), list(specs), []

    def complete(self, prompt, context=""):
        assert context == SEARCH_PROMPT
        self.calls.append(("search", prompt))
        return self.texts.pop(0) if self.texts else ""

    def complete_structured(self, system, user, schema):
        if schema is AGREE_SCHEMA:
            return {"contradictions": []}
        kind = "fold" if schema is FOLD_SCHEMA else "repair"
        self.calls.append((kind, user))
        return self.specs.pop(0) if self.specs else {}


def _graph_state(mappings=None, accepted_risks=None):
    """The graph-form state after a successful first fold (also the shape build_graph_live consumes)."""
    return {
        "name": "Thing",
        # …AND EVERY CRITERION CARRIES ITS PROCEDURE. The AUDIT schema requires `check` now (A1/§2):
        # a model reply without it is a contract nothing decides, and `build` would land criteria the
        # graph reports as holes — so the fake model emits what the real one is now asked for.
        "root_criteria": [criterion("rc1", "A done"), criterion("rc2", "B done")],
        "subtasks": [
            {"id": "a", "name": "A", "description": "do A", "criteria": [criterion("a1", "A ok")]},
            {"id": "b", "name": "B", "description": "do B", "criteria": [criterion("b1", "B ok")]},
        ],
        "mappings": mappings or [{"criterion": "rc1", "child_id": "a"}, {"criterion": "rc2", "child_id": "b"}],
        "deps": [{"from": "a", "to": "b", "glue": "B reads A's output"}],
        "accepted_risks": accepted_risks or [{"item": "provider outage", "predictability": "STATISTICAL",
                                    "justification": "P<1%", "invalidation": "outage seen",
                                    "p": 0.01, "impact": "the run waits for the provider"}],
        "denial": {"p": 0.1, "justification": "the suite's stated estimate for a fixture split"},
    }


def _init_patch(mappings=None, accepted_risks=None):
    """The round-1 (empty-state) fold: the same content as _graph_state(), expressed as adds."""
    s = _graph_state(mappings=mappings, accepted_risks=accepted_risks)
    return {"name": s["name"], "add_root_criteria": s["root_criteria"], "add_subtasks": s["subtasks"],
            "add_mappings": s["mappings"], "add_deps": s["deps"], "add_accepted_risks": s["accepted_risks"],
            "denial": s["denial"]}


_ADD_C = {"add_subtasks": [{"id": "c", "name": "C", "description": "do C",
                            "criteria": [criterion("c1", "C ok")]}],
          "add_mappings": [{"criterion": "rc2", "child_id": "c"}],
          "add_deps": [{"from": "b", "to": "c", "glue": "C reads B"}]}


def _eng():
    e = make_engine(llm=None, validate_signals=True)
    e.start()
    return e


# === init round (spec-space) ===

def test_init_round_is_one_search_plus_fold_over_empty_state():
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    out = decompose_spec("task", llm=fake)
    assert [k for k, _ in fake.calls] == ["search", "fold"]
    assert "(empty — first round)" in fake.calls[1][1]
    assert out["name"] == "Thing" and {c["id"] for c in out["subtasks"]} == {"a", "b"}


def test_failed_first_fold_returns_empty():
    """An empty round-1 fold (LLM failure) → {} — an honest nothing, not a phantom spec."""
    fake = FakeLLM(texts=["holes1"], specs=[{}])
    assert decompose_spec("task", llm=fake) == {}


def test_result_read_artifact_is_the_projection():
    """d_md = the built root's own projection (Engine.project) — the one canonical read, incl. the
    children's names/criteria and the seams' glue (what the next fold reads)."""
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    assert res.d_md == res.engine.project(TaskId("root"))
    assert "`root.a` — A:" in res.d_md                       # child NAME rides the projection now
    assert "B reads A's output" in res.d_md                  # seam glue present
    assert "Structural checks already run" in res.d_md


def test_fast_rides_init_round_user_content_only():
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    decompose_spec("task", llm=fake, fast=True)
    assert fake.calls[0][1].endswith(SEARCH_FAST) and fake.calls[1][1].endswith(AUDIT_FAST)
    fake2 = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    decompose_spec("task", llm=fake2)
    assert not any("Pace note" in u for _, u in fake2.calls)


# === the total monada: depth>1 = refine over the BUILT graph ===

def test_depth2_refines_over_the_built_graph():
    """decompose_into(depth=2): init+build, then the refine searcher reads the REAL projection and the
    fold applies to the extracted graph state; the rebuild lands the new child in the live engine."""
    fake = FakeLLM(texts=["holes1", "holes2"], specs=[_init_patch(), _ADD_C])
    res = decompose_into(_eng(), "task", root_id="root", depth=2, llm=fake)
    kinds = [k for k, _ in fake.calls]
    assert kinds == ["search", "fold", "search", "fold"]
    # the refine searcher read the graph's REAL projection (checks section is unique to it)
    assert "Structural checks already run" in fake.calls[2][1]
    e = res.engine
    assert e.graph.get_task(TaskId("root.c")) is not None            # fold landed in the LIVE graph
    assert res.holes == []
    assert {c["id"] for c in res.spec["subtasks"]} == {"a", "b", "c"}


def test_refine_already_covered_converges():
    fake = FakeLLM(texts=["holes1", "ALREADY-COVERED\nnothing new"], specs=[_init_patch()])
    res = decompose_into(_eng(), "task", root_id="root", depth=3, llm=fake)
    assert [k for k, _ in fake.calls] == ["search", "fold", "search"]   # no fold, round 3 never runs
    assert res.holes == []


def test_refine_empty_fold_converges():
    fake = FakeLLM(texts=["holes1", "restatements"], specs=[_init_patch(), {}])
    res = decompose_into(_eng(), "task", root_id="root", depth=3, llm=fake)
    assert [k for k, _ in fake.calls] == ["search", "fold", "search", "fold"]
    assert {c["id"] for c in res.spec["subtasks"]} == {"a", "b"}


def test_public_refine_applies_one_iteration_to_existing_graph():
    """refine() = "+1 итерация над тем, что есть": works on an already-built decomposition."""
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    e = res.engine
    fake2 = FakeLLM(texts=["found: C is missing"], specs=[_ADD_C])
    res2 = refine(e, root_id="root", llm=fake2)
    assert e.graph.get_task(TaskId("root.c")) is not None
    assert res2.holes == []
    assert "Structural checks already run" in fake2.calls[0][1]   # searcher saw the real projection


def test_refine_preserves_existing_children_del():
    """A rebuild-as-revision must not stomp an existing child's Del (Inv-1: a Del change is the
    issuer's own act, not a refinement side effect)."""
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    e = res.engine
    e.reassign(TaskId("root.a"), AgentId("bob"))                  # issuer delegates a to bob
    fake2 = FakeLLM(texts=["found: C"], specs=[_ADD_C])
    refine(e, root_id="root", llm=fake2)
    assert e.graph.get_task(TaskId("root.a")).assignee == AgentId("bob")   # Del survived the rebuild
    assert e.graph.get_task(TaskId("root.c")) is not None


def test_one_verb_dispatches_to_refine_on_decomposed_node():
    """decompose_into IS the one verb: on an already-decomposed target it runs refine rounds over
    what exists (no init round; request optional — the node's contract is the request)."""
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    e = res.engine
    fake2 = FakeLLM(texts=["found: C"], specs=[_ADD_C])
    res2 = decompose_into(e, "", root_id="root", depth=1, llm=fake2)     # same verb, no request
    assert [k for k, _ in fake2.calls] == ["search", "fold"]             # refine path, not init
    assert "Structural checks already run" in fake2.calls[0][1]          # over the real projection
    assert e.graph.get_task(TaskId("root.c")) is not None
    assert res2.holes == []


def test_rebuild_preserves_child_own_registers():
    """A child's OWN ACCEPTED_RISKS belongs to the CHILD'S decomposer (§9.2) — a parent-level rebuild
    must not wipe it (same class as Del preservation)."""
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    e = res.engine
    e.edit_accepted_risks(TaskId("root.a"), (AcceptedRiskItem("a-risk"),), AgentId("human"))
    fake2 = FakeLLM(texts=["found: C"], specs=[_ADD_C])
    refine(e, root_id="root", llm=fake2)
    a = e.graph.get_task(TaskId("root.a"))
    assert [n.item for n in a.spec.accepted_risks] == ["a-risk"]              # survived the rebuild


def test_refine_leaves_untouched_children_in_place():
    """Idempotent rebuild: a refine that doesn't touch a child emits ZERO signals for it — an
    EXECUTING child keeps executing (a live graph survives a replan; only changed contracts
    re-negotiate per Inv-1)."""
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    e = res.engine
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("root.a"),
                                  source=AgentId("human")))
    e.wait_idle()
    assert e.graph.get_state(TaskId("root.a")) == State.EXECUTING
    n_signals_a = len(e.audit_log(TaskId("root.a")))
    fake2 = FakeLLM(texts=["found: C"], specs=[_ADD_C])
    refine(e, root_id="root", llm=fake2)
    assert e.graph.get_state(TaskId("root.a")) == State.EXECUTING          # untouched → still executing
    assert len(e.audit_log(TaskId("root.a"))) == n_signals_a         # zero signals on the child
    assert e.graph.get_task(TaskId("root.c")) is not None                  # the change landed


def test_refine_frozen_terminal_children_surface_as_holes():
    """SETTLED work is FROZEN: a fold update targeting a DONE child cannot apply (a terminal node
    admits no revision, §12.3) — the intent must NOT vanish into rejected signals (observed live):
    the searcher sees the frozen list, the unapplied change surfaces as an honest hole, and the
    child's state/audit stay untouched.

    "Settled" is DONE or ABANDONED and no longer ESCALATED, which is the issuer waiting rather than
    the work finishing (§12.5) — a refine round may restructure around such a child, and that is
    the issuer's own second move."""
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    e = res.engine
    # drive root.a to DONE: executor signals by its Del (human), verdict by an authorized validator.
    # The DELIVER carries `self_validation`, which is what the canon asks of an INTERNAL node
    # (§10.3) and what records the verdict this PASS then stands on. It was omitted while a PASS
    # from a roster id closed such a node over no record at all; that hole was closed 2026-09-08,
    # and this setup — which only needs a DONE child to test refine against — reached DONE through it.
    for sig in (Signal.ACCEPT, Signal.DELIVER):
        e.send_signal_sync(SignalData(signal=sig, task_id=TaskId("root.a"), source=AgentId("human"),
                                      result="a done" if sig is Signal.DELIVER else None))
    e._graph.authorized_validators = {"vx"}
    # …and the issuer `human` a machine on the roster: an instrument's signature is the issuer's only there (§10.2)
    e.workforce.publish_roster({"human": "llm-executor", "vx": "llm-validator"})
    # …and the validator RECORDS before it signs, which is what the real one does
    # (`validate._validate_with` → `record_exec_verdict` on both its branches). Omitted, this setup
    # reached DONE through a hole closed 2026-09-08: a PASS from a roster id closed an INTERNAL
    # node over no verdict record at all. The subject of this test is refine over a FROZEN child,
    # so how the child froze is setup — but setup that stands on a defect goes green with it.
    # …AND IT NAMES THE PINNED RUN. A criterion carries the procedure that decides it (A1/§2), so a
    # PASS that does not account for it is demoted to ⊥ — the node would never freeze.
    e.record_exec_verdict(TaskId("root.a"), Verdict.PASS, [], "vx",
                          per_criterion=[{"criterion": "a1", "verdict": "pass",
                                          "evidence": "ran the check for a1; it holds",
                                          "probe": criterion("a1")["check"]}])
    e.send_signal_sync(SignalData(signal=Signal.PASS, task_id=TaskId("root.a"), source=AgentId("vx")))
    e.wait_idle()
    assert e.graph.get_state(TaskId("root.a")) == State.DONE
    n_signals_a = len(e.audit_log(TaskId("root.a")))
    upd_a = {"update_subtasks": [{"id": "a", "name": "A", "description": "do A DIFFERENTLY",
                                  "criteria": [criterion("a1", "A ok"),
                                               criterion("a9", "new obligation")]}]}
    fake2 = FakeLLM(texts=["found: a must also do a9"], specs=[upd_a, {}])   # repair fails → residue
    res2 = refine(e, root_id="root", llm=fake2)
    assert "COMPLETED SUBTASKS — contracts FROZEN" in fake2.calls[0][1]      # searcher saw the freeze
    assert "root.a" in fake2.calls[0][1]
    a = e.graph.get_task(TaskId("root.a"))
    assert a.state == State.DONE and "DIFFERENTLY" not in a.spec.description  # untouched
    assert len(e.audit_log(TaskId("root.a"))) == n_signals_a                  # zero signals emitted
    assert any("settled" in str(h) or "frozen" in str(h) for h in res2.holes)  # honest residue


def test_refine_on_terminal_target_refused():
    """A SETTLED goal is frozen (a terminal admits no revision) — the one verb refuses loudly
    instead of crashing on the root's own re-author, and names `reopen` as the way back.

    An ESCALATED goal is deliberately NOT refused: it is the issuer waiting, and narrowing the
    criteria is his move (§12.5). This refusal used to fire on it too and told him, by name, to
    "start a NEW goal (new root)" — the literal act that broke a measured run, twice."""
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    e = res.engine
    e._graph.authorized_validators = {"vx"}
    # the issuer `human` a machine on the roster: an instrument's signature is the issuer's only there (§10.2)
    e.workforce.publish_roster({"human": "llm-executor", "vx": "llm-validator"})

    def _validated_pass(tid):
        """A seam closes on a RECORD, not on a name. This setup signed as a registered id and
        recorded nothing, which used to be enough — the hole that let two ordinary calls close a
        root that had delivered nothing (audited 2026-09-05). The subject of this test is the
        refusal to refine a terminal node; getting there now takes the validation it always implied."""
        t = e.graph.get_task(TaskId(tid))
        e.record_reviewer_verdict(TaskId(tid), Verdict.PASS, [], reviewer="vx",
                                  observed={c.name: {"note": "ran it, it printed what it should",
                                                     "ran": [p.command for p in procedure_under(e, tid, c)]}
                                            for c in t.spec.criteria})
        instrument_passes(e, TaskId(tid), validator="vx")      # …a machine's seam: the instrument observed it (§10.3)
        e.send_signal_sync(SignalData(signal=Signal.PASS, task_id=TaskId(tid), source=AgentId("vx")))

    for tid in ("root.a", "root.b"):
        for sig in (Signal.ACCEPT, Signal.DELIVER):
            e.send_signal_sync(SignalData(signal=sig, task_id=TaskId(tid), source=AgentId("human"),
                                          result="done" if sig is Signal.DELIVER else None))
        _validated_pass(tid)
    e.send_signal_sync(SignalData(signal=Signal.DELIVER, task_id=TaskId("root"),
                                  source=AgentId("human"), result="aggregate"))
    _validated_pass("root")
    e.wait_idle()
    assert e.graph.get_state(TaskId("root")) == State.DONE
    with pytest.raises(ValueError, match="settled goal is frozen"):
        decompose_into(e, "", root_id="root", llm=FakeLLM(texts=[], specs=[]))
    # …and the refusal points at the act that exists, never at a second root.
    try:
        decompose_into(e, "", root_id="root", llm=FakeLLM(texts=[], specs=[]))
    except ValueError as ex:
        assert "reopen" in str(ex) and "new root" not in str(ex), str(ex)


def test_refine_state_view_carries_blocked_children_with_reasons():
    """Runtime contact feeds the replan: a BLOCKED child + its BLOCK reason must reach the refine
    searcher/auditor (observed live: an inverted Dep direction deadlocked the graph and the fold,
    blind to the block, re-derived the same structure)."""
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    e = res.engine
    # root.b consumes root.a (declared) — but its executor discovers the direction is wrong
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("root.b"),
                                  source=AgentId("human")))
    e.send_signal_sync(SignalData(signal=Signal.BLOCK, task_id=TaskId("root.b"),
                                  source=AgentId("human"),
                                  reason="need A's real output first — the dep direction is inverted"))
    e.wait_idle()
    fake2 = FakeLLM(texts=["ALREADY-COVERED"], specs=[])
    refine(e, root_id="root", llm=fake2)
    view = fake2.calls[0][1]
    assert "BLOCKED SUBTASKS" in view and "root.b" in view
    assert "dep direction is inverted" in view          # the recorded reason reached the fold


def test_refine_note_when_request_ignored():
    """The one-verb dispatch on a decomposed node refines over the node's OWN contract; a caller's
    `request` text must never be swallowed silently — the result carries a loud note (goal changes
    are the revise verb)."""
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    e = res.engine
    fake2 = FakeLLM(texts=["ALREADY-COVERED"], specs=[])
    res2 = decompose_into(e, "ALSO add a linegrep module", root_id="root", llm=fake2)
    assert res2.note and "NOT applied" in res2.note
    fake3 = FakeLLM(texts=["ALREADY-COVERED"], specs=[])
    res3 = decompose_into(e, "", root_id="root", llm=fake3)                   # no request → no note
    assert res3.note is None


def test_fold_removal_unmaps_and_cancels_the_dropped_child():
    """The auditor's removal opinion is RECORDED and VISIBLE, the kill is not its to make: a fold
    remove drops the child's coverage (reconciled on rebuild) → the node surfaces as an unmapped
    hole (non-redundancy guard) for the ISSUER to CANCEL or re-map — it is never destroyed and its
    state is untouched (surface-don't-destroy, the v3.7 revision guard-set)."""
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    e = res.engine
    drop_b = {"remove_subtask_ids": ["b"],
              "add_mappings": [{"criterion": "rc2", "child_id": "a"}]}   # coverage re-homed onto a
    fake2 = FakeLLM(texts=["found: b is ballast"], specs=[drop_b])
    res2 = refine(e, root_id="root", llm=fake2)
    b = e.graph.get_task(TaskId("root.b"))
    # §11.5 (v4.1): a re-decomposition that DROPS an issued child cancels it — the child's contract
    # does not lapse because the plan moved, so the drop travels as the issuer's own CANCEL with its
    # handshake, instead of leaving a node working, unmapped, for a goal nobody aggregates it into.
    assert b is not None and b.state in (State.CANCELLING, State.ABANDONED)
    root = e.graph.get_task(TaskId("root"))
    assert all(m.child_id != TaskId("root.b") for m in root.criterion_mappings)   # unmapped
    assert any("root.b: dropped by the re-decomposition" in str(h) for h in res2.holes), res2.holes   # said, not refused
    assert not any("refused" in str(h) for h in res2.holes), res2.holes


def test_extract_spec_roundtrips_build():
    """extract_spec is the exact inverse of build_graph_live (ids de-namespaced, declared edges back
    to seams, scope strings verbatim)."""
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch()])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    got = extract_spec(res.engine, "root")
    want = _graph_state()
    assert got["name"] == want["name"]
    assert {c["id"] for c in got["subtasks"]} == {"a", "b"}
    a = [c for c in got["subtasks"] if c["id"] == "a"][0]
    assert a["criteria"] == [criterion("a1", "A ok")]                   # a seam is no criterion
    assert got["deps"] == [{"from": "a", "to": "b", "glue": "B reads A's output"}]
    assert sorted((m["criterion"], m["child_id"]) for m in got["mappings"]) == \
        [("rc1", "a"), ("rc2", "b")]
    assert got["accepted_risks"][0]["item"] == "provider outage"
    assert got["accepted_risks"][0]["predictability"] == "STATISTICAL"


def test_the_seam_claims_ride_the_graph():
    """What a part writes, whose code its probes run and what each seam reads come back with the plan, so a refine or a
    repair is checked as the authoring was (the 2026-10-21 seam check ran on first authoring only: a plan read back had
    no files and the check said nothing)."""
    p = _init_patch()
    p["add_subtasks"] = [dict(k, writes=[f"{k['id']}.c"], runs=["a"] if k["id"] == "b" else []) for k in p["add_subtasks"]]
    p["add_deps"] = [dict(d, reads=["a.c"]) for d in p["add_deps"]]
    res = decompose_into(_eng(), "task", root_id="root", llm=FakeLLM(texts=["h"], specs=[p]))
    got = extract_spec(res.engine, "root")
    assert {k["id"]: (k["writes"], k["runs"]) for k in got["subtasks"]} == {"a": (["a.c"], []), "b": (["b.c"], ["a"])}
    assert got["deps"] == [{"from": "a", "to": "b", "glue": "B reads A's output", "reads": ["a.c"]}]


def test_a_revised_part_no_longer_claims_what_its_old_probes_ran(monkeypatch):
    """`runs` speaks of the probes it was written beside; a revision by any door leaves it unsaid, never stale."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    p = _init_patch()
    p["add_subtasks"] = [dict(k, runs=["b"] if k["id"] == "a" else []) for k in p["add_subtasks"]]
    res = decompose_into(_eng(), "task", root_id="root", llm=FakeLLM(texts=["h"], specs=[p]))
    e, a = res.engine, res.engine.graph.get_task(TaskId("root.a"))
    assert e.seam_claim(a.id)["runs"] == ["b"]
    e._revise(a.id, a.spec.__class__(a.spec.description, (a.spec.criteria[0].__class__("a1", "A ok, own driver", check=pinned("a1 own driver")),),
                                     accepted_risks=a.spec.accepted_risks), AgentId("human"))
    e.wait_idle()
    assert "runs" not in e.seam_claim(a.id)


def test_the_issuer_repairing_the_split_reads_its_seam_findings():
    """The check the authoring ran is read again where the split is repaired from contact (the author, 2026-10-22: it
    must reach the plan's rework, not only its first writing)."""
    p = _init_patch()
    p["add_subtasks"] = [dict(k, runs=["b"] if k["id"] == "a" else []) for k in p["add_subtasks"]]
    res = decompose_into(_eng(), "task", root_id="root", llm=FakeLLM(texts=["h"], specs=[p]))
    assert "a's probes run the code of b" in issuer_context(res.engine, TaskId("root"), "plan")


# === fold_merge: deterministic, referentially clean, dedup ===

def test_fold_merge_add_update_remove():
    spec = _graph_state()
    patch = {
        "remove_subtask_ids": ["b"],
        "update_subtasks": [{"id": "a", "name": "A+", "description": "do A better",
                             "criteria": [criterion("a1", "A ok"), criterion("a2", "A edge ok")]}],
        "add_subtasks": [{"id": "c", "name": "C", "description": "do C",
                          "criteria": [criterion("c1", "C ok")]}],
        "add_mappings": [{"criterion": "rc2", "child_id": "c"}],
        "add_deps": [{"from": "a", "to": "c", "glue": "C reads A"}],
    }
    s, ops = fold_merge(spec, patch)
    assert {c["id"] for c in s["subtasks"]} == {"a", "c"}
    assert all(m["child_id"] != "b" for m in s["mappings"])        # removal cleaned b's mapping
    assert all("b" not in (d["from"], d["to"]) for d in s["deps"])  # ...and b's seam
    assert [c for c in s["subtasks"] if c["id"] == "a"][0]["name"] == "A+"
    assert {(d["from"], d["to"]) for d in s["deps"]} == {("a", "c")}
    assert ops


def test_fold_merge_dedup_and_noop():
    spec = _graph_state()
    patch = {"add_subtasks": [dict(spec["subtasks"][0])],
             "add_mappings": [dict(spec["mappings"][0])],
             "add_deps": [dict(spec["deps"][0])],
             "add_accepted_risks": [dict(spec["accepted_risks"][0])],
             "update_subtasks": [dict(spec["subtasks"][1])],       # identical update = no-op
             "name": "Thing"}                                      # same name = no-op
    s, ops = fold_merge(spec, patch)
    assert ops == []
    assert s["subtasks"] == spec["subtasks"] and s["deps"] == spec["deps"]


def test_fold_merge_root_criteria_removal_cleans_mappings():
    spec = _graph_state()
    s, ops = fold_merge(spec, {"remove_root_criteria_names": ["rc1"]})
    assert [c["name"] for c in s["root_criteria"]] == ["rc2"]
    assert all(m["criterion"] != "rc1" for m in s["mappings"])
    assert ops


def test_shape_counts():
    assert shape(_graph_state()) == (2, 1, 4)   # 2 subtasks · 1 seam · 2 root + 2 child criteria


# === build verification (unchanged guarantees) ===

def test_decompose_into_repairs_to_clean():
    bad_mappings = [{"criterion": "rc1_typo", "child_id": "a"}, {"criterion": "rc2", "child_id": "b"}]
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch(mappings=bad_mappings), _graph_state()])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    assert res.holes == []
    repair_user = [u for k, u in fake.calls if k == "repair"][0]
    assert "rc1_typo" in repair_user
    root = res.engine.graph.get_task(TaskId("root"))
    assert {(m.criterion_name, m.child_id) for m in root.criterion_mappings} == \
        {("rc1", TaskId("root.a")), ("rc2", TaskId("root.b"))}


def test_decompose_into_reports_honest_residue():
    bad_mappings = [{"criterion": "rc1_typo", "child_id": "a"}, {"criterion": "rc2", "child_id": "b"}]
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch(mappings=bad_mappings)])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    assert res.holes
    assert any("rc1_typo" in h for h in res.holes)


def test_repair_is_a_field_patch():
    bad_mappings = [{"criterion": "rc1_typo", "child_id": "a"}, {"criterion": "rc2", "child_id": "b"}]
    patch = {"mappings": [{"criterion": "rc1", "child_id": "a"}, {"criterion": "rc2", "child_id": "b"}]}
    fake = FakeLLM(texts=["holes1"], specs=[_init_patch(mappings=bad_mappings), patch])
    res = decompose_into(_eng(), "task", root_id="root", llm=fake)
    assert res.holes == []
    assert len(res.spec["subtasks"]) == 2
    assert res.spec["mappings"][0]["criterion"] == "rc1"


def test_a_silent_provider_is_reported_as_a_provider_fact(monkeypatch):
    """An LLM that never answers must not read as a goal that needs no subtasks.

    The LLM ports return "" / {} on transport failure by contract, so a provider that is unreachable
    or unauthenticated produced a *clean* run — 0 subtasks, 0 holes, "verified" — indistinguishable
    in the result from a goal that is genuinely atomic. That is the first thing a fresh install
    without credentials meets, on the verb it is told to start with.

    The transport is patched at `decompose._default_llm`, not on the Engine: `auto_decompose` builds
    its own from the environment (runtime.llm_factory) and never consults the engine's.
    """
    class Silent:
        """What a dead endpoint looks like through the port: nothing said, nothing recorded."""
        calls = ()

        def complete(self, prompt, context=""):
            return ""

        def complete_structured(self, system, user, schema):
            return {}

    monkeypatch.setattr(D, "_default_llm", lambda model, **_: Silent())
    e = make_engine(llm=Silent(), validate_signals=True)
    e.start()
    out = T.auto_decompose(e, "ship a hello world script", root_id="r", assignee="human")
    assert out["subtasks"] == []
    assert "provider" in out.get("error", "")
    e.stop()


def test_refine_sees_the_open_level_2_findings():
    """A refine straight after a review that left findings open returned the plan unchanged and
    charged for the round.

    The findings are the plan's known defects, in the caller's hand at that exact moment, and the one
    verb whose job is to repair the plan was the only reader that did not get them (measured on the
    agent door 2026-08-22). What the fold DOES with them is its own business — fold them in, or leave
    them for the issuer to dispute in writing — but it must see them."""
    fake = FakeLLM(texts=["holes1", "ALREADY-COVERED"], specs=[_init_patch()])
    e = _eng()
    res = decompose_into(e, "task", root_id="root", depth=1, llm=fake)
    eng = res.engine
    eng._graph._storage.store_critique(TaskId("root"), json.dumps({
        "node_id": "root", "gate_passed": True, "semantic_covered": False,
        "criteria_verdicts": [{"criterion": "c1", "verdict": "insufficient",
                               "why": "the children do not entail it"}],
        "conflicts": [], "undecided_obligations": [{"obligation": "the package imports"}],
        "iteration": 0, "reopens": 0, "revisions": 0,
    }))
    root = eng.graph.get_task(TaskId("root")); root.verified = True; eng._graph.save_task(root)

    fake2 = FakeLLM(texts=["ALREADY-COVERED"], specs=[])
    refine(eng, root_id="root", rounds=1, llm=fake2)
    view = fake2.calls[0][1]
    assert "OPEN LEVEL-2 FINDINGS" in view
    assert "- c1" in view and "undecided: the package imports" in view


def test_a_given_plan_is_built_as_it_stands_with_no_model_call(monkeypatch):
    """ONE plan executed twice is what compares two modes (EVIDENCE_LOG §13.22's pair compared two plans: solo did
    not split, auto decomposed into five nodes). A plan read off one graph builds into another with no
    search, no fold and no authoring call — and reads back as the same plan."""
    src = decompose_into(_eng(), "task", root_id="root", llm=FakeLLM(texts=["h"], specs=[_init_patch()]))
    plan = extract_spec(src.engine, "root")
    silent = FakeLLM(texts=[], specs=[])
    res = decompose_into(_eng(), "task", root_id="root", llm=silent, spec=plan)
    assert silent.calls == [] and not res.holes
    assert extract_spec(res.engine, "root") == plan
    with pytest.raises(ValueError, match="already decomposed"):
        decompose_into(res.engine, "task", root_id="root", llm=silent, spec=plan)


def test_a_given_plan_is_not_refined_whatever_the_depth():
    """"As it stands" holds at every depth: a refine round is a search, and a given plan buys none."""
    src = decompose_into(_eng(), "task", root_id="root", llm=FakeLLM(texts=["h"], specs=[_init_patch()]))
    silent = FakeLLM(texts=[], specs=[])
    decompose_into(_eng(), "task", root_id="root", depth=3, llm=silent, spec=extract_spec(src.engine, "root"))
    assert silent.calls == []


def test_what_the_plan_spent_is_on_the_record_when_the_build_raises(monkeypatch):
    """A build that raised took its calls with it: a row's ledger showed no plan while its author and auditors had
    spent $0.56 (GB_sql_database_tmu9cb784). The spend is drained on every path."""
    class Spent:
        calls = [{"stage": "search-1", "cost_usd": 0.1}]

    def boom(*a, **k):
        raise ValueError("the build refused the split")

    monkeypatch.setattr(_D, "_default_llm", lambda model, **_: Spent())
    monkeypatch.setattr(_TL, "decompose_into", boom)
    e = make_engine()
    e.workforce.publish_executor_pool({"exec-1": None})      # …an executor to hold the goal its planner writes
    seen = []
    monkeypatch.setattr(e, "record_llm_usage", lambda stage, llm, node=None: seen.extend(getattr(llm, "calls", ())))
    with pytest.raises(ValueError):
        _TL.auto_decompose(e, "goal")
    assert seen == Spent.calls


def test_a_fold_naming_the_files_without_their_content_gets_the_content_the_plan_pins():
    """The fold's door of `procedure.with_named_files`: a new subtask re-homing a root probe names its files under
    `{inputs}/<name>` with no bodies (the projection never shows the corpus); the plan's own content is carried."""
    spec = _graph_state()
    spec["root_criteria"][0] = dict(spec["root_criteria"][0], check=[
        {"behaviour": "b", "command": "x < {inputs}/a.sql", "expect": "ok", "inputs": {"a.sql": "SELECT 1;\n"}}])
    name = spec["root_criteria"][0]["name"]
    patch = {"add_subtasks": [{"id": "integ", "name": "integ", "description": "the whole", "criteria": [
        {"name": name, "description": "d", "check": [{"behaviour": "b", "command": "x < {inputs}/a.sql || echo F",
                                                     "expect": "ok", "inputs": {"{inputs}/a.sql": ""}}]}]}]}
    out, _ = fold_merge(spec, patch)
    (p,) = next(k for k in out["subtasks"] if k["id"] == "integ")["criteria"][0]["check"]
    assert p["inputs"] == {"a.sql": "SELECT 1;\n"}, p["inputs"]
