"""Build a CORE graph from a structured decomposition spec THROUGH the FSM (signals) — the SINGLE build path.

Every node enters the graph via a logged ASSIGN (no `_graph.save_task` bypass); each Dep seam is a declared edge
the split's admission writes (§15.1), with its glue — no criterion of its consumer (§2.7).
"""
from __future__ import annotations

import contextlib
import dataclasses
import logging
from typing import Optional

from gfso.derivations import deriving_at
from gfso.engine import AdmissionRefused, DraftUnreviewed, Engine
from gfso.engine.blind import LANDING_A_SPEC
from gfso.engine.drafts import made_by
from gfso.engine.validation import Unread
from gfso.engine.authoring import MOVED, REISSUED
from gfso.engine.undecided import amid
from gfso.config import ROOT_ID, caller_id
from gfso.core.graph.model import signs_as, standing_split
from gfso.engine.validation import depth_of
from gfso.roster import default_agents
from gfso.executions import two_machines
from gfso.workspaces import choose_hands, consent_start
from gfso.core.protocol.procedure import probes_from as _checks_of
from gfso.core.types import (
    Spec, Criteria, AcceptedRiskItem, CriterionMapping, TaskId, AgentId,
    Signal, SignalData, State, Register, register_of, DepEdge, consents_in, seams_apart, system_decides,
)

log = logging.getLogger(__name__)


def _asked_of(c: dict) -> Optional[str]:
    """A spec criterion's `asked` as the graph keeps it: None where its author named none."""
    return None if c.get("asked") is None else str(c["asked"])


def build_graph_live(d: dict, request: str, engine: Engine, root_id: str = ROOT_ID,
                     assignee: str = "human", max_iterations: int | None = None,
                     child_assignee: str | None = None, contract_fixed: bool = False,
                     closed: bool = False) -> tuple[Engine, TaskId, list[str]]:
    """Build the decomposition into a LIVE (started) engine THROUGH the FSM — the canon-faithful counterpart
    to the offline `build_graph`. The root enters via a logged ASSIGN (if absent); the children via
    `decompose_task` (one ASSIGN each), with each Dep seam a declared edge of the same admission (§15.1). Every
    node thus enters the graph by a signal — no `_graph.save_task` bypass.

    Returns (engine, root_id, dropped): `dropped` lists every spec item that could NOT be placed, with its
    reason — nothing is filtered silently; the caller's repair loop feeds these back to the audit.
    Re-running with a corrected spec is safe: an ASSIGN on an existing live node is a REVISION (same id,
    subtree retained, v3.7 §12.3 Inv-1) — wholesale rebuild = wholesale revise.
    `contract_fixed`: the split's author is not the node's issuer, so the node's contract stands as issued (Inv-1)
    and the split maps onto its criteria — the spec's own root criteria are not applied.
    `closed`: the plan is the user's, handed in whole (`decompose_into`), so its split is not the system's decision."""
    rid, A = TaskId(root_id), AgentId(assignee)
    # QUIESCE the dispatcher for the signal burst: the build is not atomic (root ASSIGN → children
    # ASSIGNs land milliseconds apart), and an event-driven dispatcher evaluating the half-built graph
    # races it — observed live: the root spawned as an EXECUTING "leaf" before its children existed,
    # and a consumer spawned before its producer node was created. Dispatch resumes on the settled
    # graph (the counter nests across the repair loop's re-builds; _dispatch_wake pokes the loop).
    # …its writer's `derivations` carried to the blind rule (`engine.blind`), a planner's channel as a mover's is; a
    # spec's writer is not on it, so no spec passes as the person's own word
    with quiesced(engine), engine.authorings.landing(rid) as moved, landing_a_spec(), deriving_at(
            engine, rid, d.get("derivations")):
        eng, rid, dropped, consents = _build_graph_live(
            held_contract(d, engine.graph.get_task(rid)) if contract_fixed else d, request, engine, rid, A,
            max_iterations, AgentId(child_assignee) if child_assignee else None, contract_fixed, closed, moved)
    return eng, rid, dropped + (_consented(engine, rid, consents) if consents is not None else [])


@contextlib.contextmanager
def landing_a_spec():
    """A spec is landed inside (`engine.blind.LANDING_A_SPEC`)."""
    token = LANDING_A_SPEC.set(True)
    try:
        yield
    finally:
        LANDING_A_SPEC.reset(token)


@contextlib.contextmanager
def quiesced(engine: Engine):
    """The dispatcher waits while the graph is written: an authoring is not atomic, and a dispatcher evaluating it
    half-built raced it (a root spawned as a leaf before its children existed). Nested acts count; the last to end
    wakes it (`Dispatcher.start` publishes the wake)."""
    engine._dispatch_quiesce = getattr(engine, "_dispatch_quiesce", 0) + 1
    try:
        yield
    finally:
        engine._dispatch_quiesce = max(0, engine._dispatch_quiesce - 1)
        if not engine._dispatch_quiesce:
            getattr(engine, "_dispatch_wake", lambda: None)()


#: the decomposer's answers a landing takes to meet its draft's review
LANDING_ROUNDS = 4


def land(engine: Engine, root_id, act, review, answer=None, spec=None, keep=None):
    """ONE landing (§11.5) — an authoring's, or a move of the machine's that installs what a review reads — through the
    bar every door meets, over the draft's current review, every finding answered. `act(spec)` lands (`spec` None: the act
    as it was first made) and raises `DraftUnreviewed` where its draft's review is owed; then the draft kept
    (`Engine.draft`, `Drafts.at`) is read by `review(engine, node)` and answered by `answer(engine, node, spec)` — the
    decomposer's own acts (`issuer.machine_answers` where a machine decomposes), returning the spec to land: the same where
    it disputed, a repaired one where it changed the draft; one that answered nothing leaves the question to its person
    (`Engine.asks_the_person`). The budget is its answers (`LANDING_ROUNDS`), never its refusals: a root and its split are
    two drafts, a repair one more. A move landing meanwhile changes the draft, which is read anew, once. A review that
    records nothing raises `Unread`, the act kept (`keep(spec)`) to be read again; `answer` None: the decomposer is a
    party who answers himself, the refusal naming his lift. Only the act itself holds the dispatcher (`build_graph_live`):
    the review and the answers are model calls. Returns what `act` returns."""
    authored = keep is not None
    read, answers, at, keep, repaired = None, 0, None, keep or (lambda s: None), False
    while True:
        try:
            # …a split its answers repaired is no new writing: each answer met the blind rule where it was made (`shown`)
            with engine.drafts.at(at), engine.shown(engine.drafts.written(at)) if repaired else contextlib.nullcontext():
                out = act(spec)
            engine.authorings.landed(root_id)
            if authored:                 # …and what was said of it is said: the go it was given on has taken effect
                engine.mint_pending(root_id)
            return out
        except DraftUnreviewed as no:
            at, held = no.draft, no
            with engine.drafts.at(at):
                keep(spec)                   # …kept from here, whatever ends the landing — a refusal, a silence
        with engine.drafts.at(at):
            if engine.open_l2_findings(root_id) is None and (key := engine.draft_key(root_id)) != read:
                review(engine, str(root_id))
                read = key
                if not engine.drafts_review(root_id):
                    raise Unread(f"the review of {root_id}'s draft recorded nothing: it is read again") from None
                continue
            if answer is None:
                raise held
            answers, left = answers + 1, engine.open_l2_findings(root_id)
            said = answer(engine, str(root_id), spec) if answers <= LANDING_ROUNDS else spec
            if said == spec and engine.open_l2_findings(root_id) == left:
                engine.asks_the_person(root_id)
                raise held
            repaired, spec = repaired or said is not spec, said


def authoring(engine: Engine, request: str, root_id, plan: Optional[str] = None, carried: Optional[dict] = None,
              go_on: Optional[str] = None, **build):
    """(`act`, `keep`) of an authoring's landing (`land`): `build_graph_live` of its spec, and the authoring kept for
    its landing to be made again (`Authorings.kept`), with the act held there, where one is (`Engine.go_slot`): the one its
    landing is at, or the one its checks refused it beside; and the plan file its go was given on (`plan`), with what that go
    carried (`carried`, `tools_llm._the_landings_readers`). `go_on`: what tells that go from another (`drafts.made_by`)."""
    def keep(spec, refused=""):
        """The authoring kept, and the act held beside it."""
        at = engine.go_slot(root_id)
        given = {k: v for k, v in (("plan", plan), ("carried", carried), ("go_on", go_on)) if v}
        engine.authorings.keep(root_id, spec, request, {**build, **given}, caller_id(), refused, at and engine.drafts.stamp(at))
    return made_by(go_on)(lambda spec: build_graph_live(spec, request, engine, root_id=str(root_id), **build)), keep


def under(root_id, cid: str) -> str:
    """A spec's id in the live graph's id space."""
    return cid if cid.startswith(f"{root_id}.") else f"{root_id}.{cid}"


def _children_from_spec(engine, d: dict, ns, existing_kids: set, C, max_iterations):
    """Read the spec's subtasks into (id, spec, actor) triples — and name what was dropped.

    Building the graph is two jobs: deciding WHAT the children are — ids namespaced under
    the root, deps collected per consumer, every unusable item recorded rather than filtered
    in silence — and LANDING them through the FSM. They lived in one body of eighty
    statements, so a reader after either walked both. Returns
    (children, mappings, risks — child → the components its subtask's `covers_risks` names, where it does — deps — child → its declared
    edges, whole — dropped)."""
    ids = {str(c["id"]) for c in d.get("subtasks", [])}
    dropped: list[str] = []  # NOTHING is filtered silently — every dropped item is surfaced (returned + logged)
    deps_by_consumer: dict = {}
    for dep in d.get("deps", []):
        f, t = str(dep.get("from", "")), str(dep.get("to", ""))
        if f == t:
            dropped.append(f"dep {f}->{t}: self-dependency (audit defect)")
            continue
        if f not in ids or t not in ids:
            dropped.append(f"dep {f}->{t}: endpoint not a subtask id")
            continue
        seen = deps_by_consumer.setdefault(t, [])
        if not any(ef == f for ef, _ in seen):               # dedup a repeated (producer→consumer) seam
            seen.append((f, dep.get("glue", "")))

    children = []
    for c in d.get("subtasks", []):
        cid = str(c["id"])
        crit = [Criteria(x["name"], x.get("description", ""), check=_checks_of(x), asked=_asked_of(x),
                         depends_on=TaskId(ns(str(x["depends_on"]))) if x.get("depends_on") else None)
                for x in c.get("criteria", [])]
        # ONE CRITERION PER NAME. A refine re-derives the set, and a name that appears twice — the
        # decomposer restating a criterion, or a seam described differently on two passes —
        # produced a contract carrying both, with contradictory text under one label. Measured on the
        # human door 2026-08-22: `dep__D1_scaffold` twice, one naming a package that had been renamed
        # away and one naming the real one. It is not only confusing: `record_verdict` takes its
        # evidence as a mapping keyed BY CRITERION NAME, so two criteria of one name cannot be
        # validated separately at all — one silently overwrites the other. The last statement wins,
        # which on a re-derivation is the current one.
        _by_name = {}
        for x in crit:
            _by_name[x.name] = x
        crit = list(_by_name.values())
        # a rebuild-as-revision must not stomp what belongs to OTHER authors (Inv-1): the child's Del
        # is the issuer's separate act (a Del change = the q_Del event), and the child's OWN
        # ACCEPTED_RISKS/scope/risk registers belong to the CHILD'S decomposer (§9.2: ACCEPTED_RISKS is authored
        # per-decomposition — «родитель НЕ авторствует ACCEPTED_RISKS детей») — preserve both; `A` and empty
        # registers apply only to NEW children. The subtree itself is retained by revision semantics.
        existing_child = engine.graph.get_task(TaskId(ns(cid)))
        child_actor = AgentId(existing_child.assignee) if existing_child and existing_child.assignee else C
        child_neg = existing_child.spec.accepted_risks if existing_child else ()
        child_scope = existing_child.spec.scope if existing_child else ()
        child_risk = existing_child.spec.risk_components if existing_child else ()
        children.append((TaskId(ns(cid)), Spec(c.get("description", ""), tuple(crit),
                                               accepted_risks=child_neg, risk_components=child_risk,
                                               scope=child_scope, name=c.get("name", "")), child_actor))
    # …and WHICH OF THE PARENT'S RISK COMPONENTS a child is the mitigation for (CHECK-5): the split's claim, its
    # whole set where the subtask names one, so a refine naming none carries what stands and no packet moves (§11.5)
    risks = {ns(str(c["id"])): tuple(c["covers_risks"] or ()) for c in d.get("subtasks", []) if "covers_risks" in c}

    valid = {c["name"] for c in d.get("root_criteria", [])}
    mappings = []
    for m in d.get("mappings", []):
        if m.get("criterion") not in valid:
            dropped.append(f"mapping '{m.get('criterion')}'->{m.get('child_id')}: no such root criterion "
                           f"(audit name drift — coverage will show as a CHECK-1 hole)")
        elif str(m.get("child_id")) not in ids:
            dropped.append(f"mapping '{m.get('criterion')}'->{m.get('child_id')}: no such subtask id")
        else:
            mappings.append(CriterionMapping(m["criterion"], TaskId(ns(str(m["child_id"])))))

    # …a seam the spec does not speak to — from outside the split — stands: the spec's `deps` are its siblings'
    sibs = {ns(i) for i in ids}
    deps = {str(cid): tuple(DepEdge(TaskId(ns(f)), cid, glue=g) for f, g in deps_by_consumer.get(sid, ()))
            + tuple(e for e in engine.graph.declared_edges(cid) if str(e.from_id) not in sibs)
            for cid, sid in ((c[0], str(s["id"])) for c, s in zip(children, d.get("subtasks", [])))}
    return children, mappings, risks, deps, dropped


def _admit(engine, rid, changed, mappings, max_iterations, register, drops, dropped: list, contract=None,
           deps=None, risks=None) -> bool:
    """The admission (§11.5), one act: the root's contract where this round re-authors it, the children it issues, its
    register, its drops. Does the split stand? What refused it, or what it dropped, goes into `dropped` in the spec's
    ids — the repair loop's problems; refused, nothing of it was written, the contract included (critic r8)."""
    try:
        engine.decompose_task(rid, changed, mappings or None, max_iterations, register=register, drops=drops,
                              contract=contract, deps=deps, covers_risks=risks)
        engine.wait_idle()
    except DraftUnreviewed:
        raise           # …the decomposer's own review is owed, not a problem a repair round of the spec could close
    except AdmissionRefused as no:
        dropped += [f"the admission refused the split — {h.replace(f'{rid}.', '')}" for h in no.holes]
        return False
    dropped += [f"child {c}: dropped by the re-decomposition — cancelled, with its subtree" for c in drops]
    return True


def _this_round(engine, rid, changed, mappings, max_iterations, authored: tuple, drops, dropped: list,
                contract, deps: dict, risks: dict) -> bool:
    """ONE ACT: the children, the root's contract and the register this round changes are one re-admission of the
    split (§11.5) — revised first and admitted after, a refused admission left the contract re-authored over the old
    split (critic r8). A root with no split has nothing to admit: its contract is a plain revision. Does it stand?"""
    register = _root_register(engine, rid, authored)
    node = engine.graph.get_task(rid)
    moved = register is not None and register.items != register_of(node).items
    # …AND ITS COVERAGE: the criteria a child covers are the split's (§2.4), so a round that only remaps changes the
    # split and is its re-admission — it was dropped in silence, no child having changed (critic r17)
    remapped = set(mappings or ()) != set(standing_split(engine.graph, node)[0].criterion_mappings) or any(
        set(cs) != {m.component for m in node.risk_mappings if str(m.child_id) == k} for k, cs in risks.items())
    if changed or drops or (engine.graph.get_active_children(rid) and (contract is not None or moved or remapped)):
        return _admit(engine, rid, changed, mappings, max_iterations, register, drops, dropped, contract,
                      {str(c[0]): deps[str(c[0])] for c in changed}, risks)
    if contract is not None:
        engine.revise(rid, contract, engine.graph.issuer_of(rid)); engine.wait_idle()
    return True


@contextlib.contextmanager
def _fits_with_the_draft(engine, d: dict, ns, rid):
    """Where the draft of an act made here is held, the parts' session fits and deferrals kept with it
    (`Engine.draft_then`): they are the plan its parent's review reads (`review.review_read`), written where it is
    read, and after the act where it lands."""
    try:
        yield
    except DraftUnreviewed:
        engine.draft_then(rid, lambda e: _record_the_session_fit(e, d, rid, ns))
        raise


def _the_children_this_split_drops(engine, rid, children) -> tuple:
    """A re-decomposition that drops an ISSUED child cancels it (§11.5).

    The split is the parent's claim about what constitutes it, and a child the new split does not
    contain is no longer part of that claim — but its contract does not lapse because the plan moved
    (§12.13: every live child keeps its owner). Left alone it went on working, unmapped, for a goal
    nobody was aggregating it into: ballast if the new split is right, and paid for either way. So
    the drop travels with the re-admission, which reads the split without it and then sends the
    issuer's own CANCEL, with its cascade and its CONFIRM_CANCEL in-flight report. A TERMINAL child is
    not dropped at all — it stays in the split with its settled verdict (Inv-7), and
    `_children_that_changed` already leaves it frozen."""
    keep = {str(cid) for cid, _, _ in children}
    # …one already being cancelled included: "one already being cancelled [leaves] as the abandoned node it becomes"
    # (§11.5) — left out, it stood in the battery as an orphan only its executor's CONFIRM_CANCEL lifted (critic r7)
    return tuple(c.id for c in engine.graph.get_active_children(TaskId(rid))
                 if str(c.id) not in keep and c.state not in (State.DONE, State.ABANDONED))


def _children_that_changed(engine, rid, children, mappings, dropped: list, deps: dict) -> list:
    """The children whose contract or declared Dep edges actually differ — and which are FROZEN.

    A child already built with the same spec and edges needs nothing — the criteria it covers are the split's (§2.4)
    and ride the admission's mappings; one whose edges alone moved is named to the act, which re-declares them and
    re-issues nothing — and a terminal one admits none at all: the FSM would reject it, so the unapplied change is
    surfaced as a problem rather than lost into a refused signal.
    """
    edges = lambda es: {(str(e.from_id), e.glue) for e in es}
    changed = []
    # …and only a child still IN the split stands unchanged: one that left it (dropped, settled out) is named to the act
    # so the act refuses it as such, not as a mapping onto a missing child (critic r7 P5)
    active = {str(k.id) for k in engine.graph.get_active_children(rid)}
    for cid_t, spec_c, actor in children:
        ex = engine.graph.get_task(cid_t)
        if (ex is not None and ex.spec == spec_c and str(ex.id) in active
                and edges(engine.graph.declared_edges(ex.id)) == edges(deps[str(cid_t)] + seams_apart(spec_c, cid_t)[1])):
            continue
        # COMPLETED work is FROZEN: a terminal node admits no revision (§12.3 — the FSM would reject
        # the re-ASSIGN anyway; observed live: a refine fold updated DONE children and its intent
        # vanished into rejected signals). Surface the unapplied change as a problem instead — the
        # repair loop (or the honest holes residue) routes the new obligation to a NEW subtask.
        # ESCALATED is not here: the node is waiting for its issuer, not finished, and a revision is
        # precisely what it admits (§12.5) — so the change applies rather than being dropped.
        if ex is not None and ex.state in (State.DONE, State.ABANDONED):
            dropped.append(f"child {cid_t}: {ex.state.name} is settled — finished work is frozen, "
                           f"the intended contract change was NOT applied; route new "
                           f"obligations to a NEW subtask (or leave the child as built)")
            continue
        changed.append((cid_t, spec_c, actor))
    return changed


def _keeping_what_moved(existing, contract, moved: dict, changed: list, drops: tuple, mappings: list,
                        dropped: list) -> tuple:
    """(changed, drops, contract) without what something moved while the authoring wrote (`Authorings.landing`): a child
    a move reached, on it or below it, and the node's own contract where one reached the node itself — the move was made
    on the version as it stood, which a plan written before it would revise from under it (Inv-1) —, each standing as
    that move left it, said in `dropped`; a child kept from the drop keeps the criteria it covers (§2.4) too, and the
    split kept under a contract it did not revise maps none of the criteria that revision would have added. A node
    built in this round had nothing move on it."""
    if existing is None:
        return changed, drops, contract
    if contract is not None and (w := moved.get(str(existing.id))) and w[1] == MOVED:
        names = {c.name for c in existing.spec.criteria}
        gone = sorted({m.criterion_name for m in mappings if m.criterion_name not in names})
        mappings[:] = [m for m in mappings if m.criterion_name in names]
        dropped.append(f"{existing.id}: {w[0]} moved it while this authoring wrote — its contract stands as that move "
                       f"left it, and this round did NOT revise it" + (f" (nor mapped the criteria it would have added: "
                                                                       f"{', '.join(gone)})" if gone else ""))
        contract = None
    dropped += [f"child {c}: {moved[c][0]} moved it while this authoring wrote — it stands as that move left it, and this "
                f"round did NOT {'drop' if c in map(str, drops) else 'change'} it: route the change to a NEW subtask, or "
                f"leave it as it stands" for c in sorted({*(str(c[0]) for c in changed), *map(str, drops)}) if c in moved]
    kept = [str(d) for d in drops if str(d) in moved]
    if kept:
        names = {c.name for c in (contract or existing.spec).criteria}
        mappings += [m for m in existing.criterion_mappings if str(m.child_id) in kept and m.criterion_name in names]
    return [c for c in changed if str(c[0]) not in moved], tuple(d for d in drops if str(d) not in kept), contract


def fits_whole(d: dict) -> bool:
    """The decomposer estimated the node AND every piece of it to fit one session of the named executor."""
    return bool(d.get("whole_fits_one_session")) and all(bool(c.get("fits_one_session"))
                                                         for c in d.get("subtasks", []))


def _whose_the_children_are(engine, d: dict, rid: TaskId, parent_del, C, named: bool = True):
    """The executor of the NEW children. Under a node the system holds, a split whose whole the decomposer estimated to
    fit one session of the executor is that executor's own internal work (§10.3, below κ): its children keep the
    parent's Del, so no seam — no validation, no wait — stands on each piece; otherwise none of them is the parent's
    (a refine round used to hand new children the parent's own Del, internal by accident), the default its holder's
    (`Engine.del_at`). A node a person or an agent holds is split as named (`named`), its own Del included, else by
    the same default, under any record or none."""
    machine = engine.system_moves_for(parent_del)
    if machine and fits_whole(d):
        return AgentId(parent_del)
    if str(C) != str(parent_del) or named and not machine:
        return C
    return engine.del_at(depth_of(engine.graph, rid) + 1, AgentId(parent_del)) or C


def _record_the_session_fit(engine, d: dict, rid: TaskId, ns) -> None:
    """Keep the decomposer's count and judgement beside the contract, node by node (`record_session_fit`)."""
    # …but a split of nothing — one part folded back into its whole (`_one_part_is_the_whole`) — makes the node a leaf
    # (§3.7), worked over sessions: kept "over a session", it owed a split no session would start on, and the question
    # came back as one part again (GL_cc_light1, six times)
    if "whole_fits_one_session" in d:
        engine.record_session_fit(rid, str(d.get("whole_volume", "")),
                                  bool(d.get("whole_fits_one_session")) if d.get("subtasks") else None, own_split=True)

    for c in d.get("subtasks", []):
        if "fits_one_session" in c or c.get("split_after"):
            after, cid = c.get("split_after"), TaskId(ns(str(c["id"])))
            try:
                engine.record_session_fit(cid, str(c.get("volume", "")), bool(c.get("fits_one_session")),
                                          {"producers": [ns(str(p)) for p in after.get("after") or ()],
                                           "why": str(after.get("why") or "")} if after else None)
            except ValueError as no:
                # …the split stands admitted by now: a deferral the graph refuses (a producer settled since the spec
                # was read) is taken back to its split owed now, said — raised here, it left the parts after it unrecorded
                engine.record_session_fit(cid, str(c.get("volume", "")), False)
                engine.emit_info("decompose", f"{cid}: its split is owed now, not deferred — {no}")
        # …and what its work touches, so a plan read back for a refine or a repair is checked as it was authored
        reads = {str(x.get("from")): list(x.get("reads") or []) for x in d.get("deps", [])
                 if str(x.get("to")) == str(c.get("id")) and "reads" in x}
        claim = {k: list(c[k] or []) for k in ("writes", "runs") if k in c} | ({"reads": reads} if reads else {})
        if claim:
            engine.record_seam_claim(TaskId(ns(str(c["id"]))), claim)


def held_contract(d: dict, node) -> dict:
    """The spec with the node's contract as ISSUED in place of the one it authored: a split's author who is not the
    node's issuer maps onto the criteria he was given and re-authors none (Inv-1, §10.1) — so the build revises
    nothing on the node, and a mapping onto a name the contract lacks is a CHECK-1 hole the repair loop sees."""
    if node is None:
        return d
    # …ALL of them: CHECK-1 reads every criterion of the node (§9.5), so one left out of the names a mapping may target
    # was a hole no repair round could close (critic r5)
    # …with their checks: issued, a contract pins what decides it, and the plan's own reading of one with none refused
    # every split a holder built from a plan file onto a contract it was given
    return {**d, "root_criteria": [{"name": c.name, "description": c.description,
                                    **({"check": [p.to_dict() for p in c.check]} if c.check else {})}
                                   for c in node.spec.criteria]}


def refined_root_spec(existing: Spec, request: str, criteria: tuple, accepted_risks: tuple,
                     scope: tuple, derived_name: str) -> Spec:
    """The contract a REFINE round writes over an already-decomposed root — one named place.

    The decomposer OWNS the root's criteria: it re-authors them to the derived V-set so the child
    `covers` mappings resolve against real criteria. Everything the decomposer does NOT author is
    carried across, and the list of those is the reason this is a function rather than a literal
    inside the round: it was a hand-built `Spec(...)` in the middle of a 90-line routine, and it
    silently dropped `risk_components` — the fourth POSITIONAL field, never passed, defaulted to
    `()` on every refine.

    The data loss was the smaller half. CHECK-5 (STD-3, §9.4 — a risk node per grouped component)
    quantifies over exactly that tuple, so emptying it does not make the check FAIL, it makes it
    VACUOUS. Probed end to end 2026-09-07: a root with two components reads `CHECK-5 … no children
    to cover 2 risk components` (RED), and one refine later reads `no risk components defined`
    (GREEN) — nothing covered, no child added. A rule true at zero X, and a step that makes the zero.
    """
    return dataclasses.replace(existing, description=existing.description or request, criteria=criteria,
                               accepted_risks=accepted_risks, scope=scope, name=existing.name or derived_name)


def _register_of(d: dict) -> tuple:
    """The split's register as the spec writes it: its risk events, and ONE denial (§9.5) — the schema's top-level
    `denial`, else one written inside the list; a fold round adding the key beside a listed one left two, and CHECK-4
    read "has one" (critic r4)."""
    # The schema is a CALIBRATED artifact: a model answers in the vocabulary it was asked in, and a key the parser
    # does not read returns an EMPTY register silently — a CHECK-4 hole the plan never had. Which is why this key and
    # the one in the prompt schema move together.
    listed = tuple(AcceptedRiskItem.of(n) for n in d.get("accepted_risks", []))
    denials = ((AcceptedRiskItem.denial_of(d["denial"].get("p"), d["denial"].get("justification", "")),)
               if isinstance(d.get("denial"), dict) else ()) + tuple(n for n in listed if n.denial)
    return tuple(n for n in listed if not n.denial) + denials[:1]


def _root_register(engine: Engine, rid: TaskId, register: tuple) -> Optional[Register]:
    """The register this round admits with the root's split: the one it authored, the components standing kept — or
    the one standing, where it authored none."""
    standing = register_of(engine.graph.get_task(rid))
    return Register(tuple(register), standing.components) if register else (standing if standing.items else None)


def _build_graph_live(d: dict, request: str, engine: Engine, rid: TaskId,
                      A: AgentId, max_iterations: int | None = None,
                      C: AgentId | None = None, contract_fixed: bool = False,
                      closed: bool = False, moved: dict | None = None) -> tuple:
    root_id = str(rid)
    moved = moved or {}
    # Whose the ROOT is and whose the WORK is are two questions. `A` answers the first (the root's
    # Del, and so the ISSUER of every child, §10.1); `C` answers the second. They coincide unless a
    # caller asked to delegate the children — which is what a caller passing an executor's id almost
    # always meant, and getting the first when they wanted the second locked one out of their own
    # plan for fifteen minutes (measured 2026-08-21).
    named, C = C is not None, C or A
    root_crit = tuple(Criteria(c["name"], c.get("description", ""), check=_checks_of(c), asked=_asked_of(c))
                      for c in d.get("root_criteria", []))
    scp = tuple(f"{s['item']} — {s['why_out']}" if s.get("why_out") else s["item"]
                for s in d.get("scope", []))  # §9.2 scope-boundary exclusions — objectified on the root
    existing = engine.graph.get_task(rid)
    # …A MOVE MADE WHILE IT WROTE IS KEPT, NOT WRITTEN OVER: the landing reads the split as it stands now (§11.5), and
    # this round's plan was written before that move — a split or packet re-issued meanwhile takes nothing of it
    if (w := moved.get(root_id)) and w[1] == REISSUED:
        return engine, rid, [f"{root_id}: {w[0]} re-issued, re-admitted or cancelled it while this authoring wrote — "
                             f"this round's split did not land over it, and no later round of it runs"], None
    # The ROOT's two acts belong to two parties: re-authoring its contract is its ISSUER's (the goal's
    # issuer, `Graph.issuer_of` — the root's own Del only at a self-assigned root), and ACCEPT is its
    # EXECUTOR's consent. Using A for either would be a foreign actor re-authoring or accepting someone
    # else's root (correctly rejected by the issuer/executor guards).
    root_actor = A if existing is None else AgentId(existing.assignee)
    contract = None   # the root's contract as this round re-authors it — written with the split, never before it
    if existing is not None and not contract_fixed:   # …and only where the split's author is its issuer (`held_contract`)
        # The decomposer OWNS the root's CRITERIA: it re-authors them to the derived V-set, so the child
        # `covers` mappings resolve against real criteria. An issuer's hand-written root criteria are
        # pseudo-criteria (untrusted) — keeping them would strand coverage (CHECK-1 fail). But the human's
        # NAME and DESCRIPTION are their framing of the goal — PRESERVE them (only fall back to the derived
        # text if absent). Re-author is safe: revise retains the subtree (no cascade). IDEMPOTENT: an
        # unchanged contract emits no signal (a refine that didn't touch the root leaves it in place).
        new_spec = refined_root_spec(existing.spec, request, root_crit, existing.spec.accepted_risks, scp,
                                     d.get("name", ""))
        # …BUT AN AUTHORING THAT CAME BACK WITH NO CRITERIA IS NOT A CONTRACT. A model that answered
        # `{}` re-authored a live root to `criteria: []` (seen 2026-09-24 on a stubbed model) — and V
        # over no criteria is vacuously true, so the goal's contract became one nothing can fail. The
        # round authored nothing; the contract that stands is kept.
        if not root_crit and existing.spec.criteria:
            new_spec = existing.spec
        contract = new_spec if new_spec != existing.spec else None
    # Child ids are NAMESPACED under the root: spec ids are LLM-chosen domain words (proration_engine, ...)
    # in a flat global TaskId namespace — two decompositions of similar domains WILL collide, and a colliding
    # ASSIGN is a same-id REVISION of the OTHER tree's node (observed live: cross-tree corruption). Namespacing
    # makes collisions impossible by construction; a repair re-build of the SAME root maps to the same ids =
    # the intended wholesale revision.
    existing_kids = {str(c.id) for c in engine.graph.get_active_children(rid)}

    def ns(cid: str) -> str:
        """Namespace a spec id into the live graph's id space (`<root>.<id>`), so two decompositions
    of different roots cannot collide on `a`."""
        if cid in existing_kids:   # a HAND-built child carries a bare id — a rebuild must be a REVISION
            return cid             # of that node, never a namespaced duplicate (observed live: refine over
                                   # a manual graph doubled the subtree, C1..C9 + root.C1..C9)
        return under(root_id, cid)

    C = _whose_the_children_are(engine, d, rid, root_actor, C, named)
    children, mappings, risks, deps, dropped = _children_from_spec(engine, d, ns, existing_kids, C, max_iterations)
    # IDEMPOTENT REBUILD: an untouched child costs ZERO signals — its live state (EXECUTING, a
    # delivered result, its own registers) survives a parent-level refine; only a child whose contract
    # actually changed is re-ASSIGNed (→ OFFERED: the executor re-consents, Inv-1); coverage is the split's.
    changed = _children_that_changed(engine, rid, children, mappings, dropped, deps)
    drops = _the_children_this_split_drops(engine, rid, children)
    changed, drops, contract = _keeping_what_moved(existing, contract, moved, changed, drops, mappings, dropped)
    if existing is None:        # …his go, posed with its split: held, it is held whole, and nothing of either is issued
        with _fits_with_the_draft(engine, d, ns, rid):
            engine.assign_task(rid, Spec(request, root_crit, (), scope=scp, name=d.get("name", "")), A,
                               max_iterations=max_iterations, split=dict(
                                   children=changed, criterion_mappings=mappings or None, max_iterations=max_iterations,
                                   register=Register(authored) if (authored := _register_of(d)) else None,
                                   deps={str(c[0]): deps[str(c[0])] for c in changed}, covers_risks=risks) if changed else None)
            engine.wait_idle()
    with system_decides(engine.system_admits(root_actor, closed)), amid(
            stands=[f"{rid}, issued"] * (existing is None)):
        with _fits_with_the_draft(engine, d, ns, rid):
            stands = _this_round(engine, rid, changed, mappings, max_iterations, _register_of(d), drops, dropped, contract,
                                 deps, risks)
    if not stands:
        return engine, rid, dropped, None   # nothing of this split stands: no contract, no register, no consent
    _record_the_session_fit(engine, d, rid, ns)
    for item in dropped:
        log.warning(f"build_graph_live dropped: {item}")
    # a decomposed root is being worked on → ACCEPT it so it is EXECUTING (with children), not OFFERED: a
    # parent that still shows 'accept' interleaved with its children confuses the executor's next_step order.
    # …BUT ONLY WHERE THE CALLER IS THE ONE CONSENTING. At a self-assigned root the builder is its
    # executor; where the goal was handed to a system executor, consent is THAT executor's (Inv-1: a
    # version binds its executor only by his ACCEPT), and its own consent round gives it.
    # AFTER the split, not before: the consent is to the goal AS SPLIT, and the engine's rules on it (a
    # held node in SEMI is not taken without a split) see the split that exists — accepted first, a build
    # that proposed no children left a childless root in work, past the rule (critic round 7).
    return engine, rid, dropped, root_actor if _consents(engine, rid, root_actor) else None


def _consents(engine: Engine, rid: TaskId, actor: AgentId) -> bool:
    """Is the root's consent the builder's to give now: OFFERED, and its issuer signing as `actor`?"""
    return engine.graph.get_state(rid) == State.OFFERED and signs_as(engine.graph.issuer_of(rid), actor)


def _consented(engine: Engine, rid: TaskId, actor: AgentId) -> list[str]:
    """The builder's consent to the root as split: its place made OUTSIDE the landing's act — git, a container, whose
    time no one bounds, and which no landing reads off the log —, so no signal of the engine waits behind it; the ACCEPT
    then in an act of its own that the authoring's next landing reads past, only where it is still his to give and on
    the version it split — a root re-issued meanwhile is a version no landing of it read (Inv-1), said, not taken."""
    why, ran = choose_hands(engine, rid, None, by="system")
    if why:
        return [f"{rid}: NOT consented to — {why}"]
    # …NEVER IN A PERSON'S NAME IN A PROJECT OF TWO MACHINES: his consent is what takes a version to his machine, and one sent
    # for him is no reading of it. The node stays offered to him (§12.13), as the answer says (`tools_llm._awaits_his_accept`)
    if ran["hands"] is None and two_machines(engine):
        return []
    with consents_in(rid, ran):
        start = consent_start(engine, default_agents(), engine.graph.get_task(rid))
        with engine.authorings.landing(rid) as moved:
            if (w := moved.get(str(rid))) and w[1] == REISSUED:
                return [f"{rid}: {w[0]} re-issued it while its place was made — this authoring did NOT consent to that "
                        f"version, which none of its landings read"]
            if _consents(engine, rid, actor):
                engine.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=rid, source=actor, **start))
    return []
