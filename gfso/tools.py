"""MCP tool layer — the agent's surface over the CORE upper API.

Pure functions `(engine, *args) -> JSON-able dict` so the logic is testable without the MCP transport.
Every AUTHORING tool desugars to the canonical 12-signal FSM (the lower layer is closed: no mutation
bypasses the audited protocol). The tool DOCSTRINGS are the agent's contract — they state, per tool,
which signals it desugars to, so a model never mistakes an authoring op for a new protocol primitive.
"""
from __future__ import annotations

import dataclasses
import json
from collections import Counter
import time
from pathlib import Path
import uuid

from datetime import datetime, timedelta
from typing import Optional, Union

from gfso.core.types import (HOST, INPUTS_TOKEN,
    TaskId, AgentId, Spec, Criteria, AcceptedRiskItem, CriterionMapping, DepEdge, seams_apart,
    SignalData, Signal, Predictability, Action, EXECUTOR_ACTIONS, SPAWNABLE_ACTIONS, Verdict, State,
    RevisionReason, Register, Stage, register_of, settled_positive, passed, TERMINAL_STATES,
)
from gfso.core.graph.metrics import DIAGNOSTIC_MEANS, Q_GRADES, Q_MEANS, alarm, vector
from gfso.core.graph.model import (consent_in_force, door_off_s, on_the_wall, performed_at, persons_over, root_issuer_key,
                                   root_of, signs_as, standing_split)
from gfso.core.graph.mutations import producers_of, readers_index
from gfso.core.protocol.accounting import SETTLED_LEFT_OUT, left_out_checks
from gfso.core.protocol.invariants import PURE_ASSENT, content_words, is_pure_assent, verdict_word
from gfso.core.protocol.procedure import (EVERY_SETTLED, EXIT_DECIDES, admission_defects, materialize_inputs, probe_id,
                                          probes_from as _checks_of)
from gfso.core.protocol.validation import P2P_SIGNALS, Role
from gfso.config import (DEFAULT_PROJECT, PERSON, SYSTEM, data_dir as _data_dir, how_it_is_waited,
                         VERDICT_FIELD_CHARS, VERDICT_RESPONSE_MULTIPLE, refuse_unsigned, unsigned, CALLER, PERSONS_NAMES,
                         caller_id, signed_by_the_person, validate_internal)
from gfso.engine import PERSONS_WORDS, DraftUnreviewed, Engine, second_root_refusal, unread
from gfso.engine.acts import NO_ROW_YET, Act, Outcome
from gfso.engine.admission import SPLIT_DRAFT
from gfso.engine.authoring import WAITS
from gfso.engine.drafts import named
from gfso.engine.validation import l2_gate_on
from gfso.engine.undecided import Undecided, amid, what_is_known
from gfso.core.graph.mutations import review_current
from gfso.core.graph.review import ANSWER_KINDS, NO_VERDICT, asked_again
from gfso.engine.frontier import (OBSERVE, VERDICT, WITHHOLDS, beneath, listing, persons, recovery_said, refuted_reading,
                                  retry_said, said, step_role)
from gfso.engine.frontier import call as move_call_of
from gfso.engine.moves import (CHECKS, DOOR_KEYS, PERSONS_MOVES, READS, REASSIGN, REGISTER_SAID, SIGNERS, Move, door_holder,
                               register_lift,
                               register_meant,
                               registers, role_holder, signal_role, signer_due)
from gfso.engine.validation import (checks_it_himself as _checks_it_himself, depth_of, hands_at,
                                    his_to_check, mode_scopes, party_kind as _party_kind)
from gfso.engine.closures import closure_of, closures, how_closed, verdict_provenance
import functools
import inspect
import logging
from gfso.core.types import AgentsRefused, PlaceUnavailable, RoleLost, TurnOver, PLACE_DOWN, STRUCTURAL


# The verbs that may bring a PROJECT into existence — everything else answers "no such project"
# rather than making one. A read that creates what it reads is how an installation reached 315
# projects, one per typo (measured 2026-08-21). `set_mode` is among them: the mode is chosen BEFORE the
# plan, so on a door with no `use_project` it is the first act on a new project.
PROJECT_CREATING_VERBS = frozenset({"create_task", "auto_decompose", "decompose", "use_project", "set_mode"})

# The verbs that are not about a graph at all: the roster is ONE server-wide file, and asking it to
# name a project made `register_agent` refuse for a project that did not exist yet — while its own
# help says the roster is server-wide. A newcomer hit that as a chicken-and-egg on their first
# command (measured 2026-08-21).
PROJECTLESS_VERBS = frozenset({"register_agent", "unregister_agent", "list_agents", "plan", "refine_plan", "canon"})
#: the verbs whose call may MAKE the project it names, on every door: a read makes none — a projectless read naming a
#: project that does not exist made one per call, and a reader with no name could fill the disk (critic)
MAKES_A_PROJECT = PROJECT_CREATING_VERBS | (PROJECTLESS_VERBS - READS)


def opened_for(verb: str, resolve) -> tuple:
    """(the engine a call of `verb` runs on, whether this call made its project): `resolve(create, wake)` opens it. A
    project that does not exist is made only by a verb that may make one, called by some name: signed by no one it is
    refused for that (`refuse_unsigned`, a ValueError), as on a project that exists, and makes none; any other verb's
    KeyError stands, each door answering it in its own terms. A read (`READS`) starts nothing of the project's
    run (`ProjectRegistry.engine(wake=False)`): it is no act (§11.1). Every door opens a project so, and hands a made one to `kept_if_done`."""
    wake = verb not in READS
    try:
        return resolve(False, wake), False
    except KeyError:
        if verb not in MAKES_A_PROJECT:
            raise
        refuse_unsigned(f"`{verb}`")
        return resolve(True, wake), True


# ── serialization helpers ────────────────────────────────────────────────────

def _predictability_from(raw) -> Optional[Predictability]:
    """STD-2's three categories, named when the caller guesses wrong.

    The scale is a legal term of art (§9.3: Ordinary / Statistical / Extraordinary — how the
    burden of proof for omitting a factor is discharged), and every caller who has not read that
    chapter reaches for the obvious ladder instead. `Predictability[p.upper()]` then raised a bare
    `KeyError`, whose whole message is the offending word in quotes — `'HIGH'`, `'MEDIUM'`, `'LOW'`.
    Three separate agents hit exactly this on 2026-08-20 and each had to grep the enum out of the
    source to continue; a user without the repository simply stops. An error that names the word
    the caller typed and nothing else tells them only what they already know.
    """
    if raw is None or raw == "":
        return None
    try:
        return Predictability[str(raw).upper()]
    except KeyError:
        raise ValueError(
            f"predictability {raw!r} is not one of the three STD-2 categories (§9.3): "
            f"ORDINARY = occurs regularly in the domain, so it belongs in the DECOMPOSITION, not "
            f"in accepted_risks · STATISTICAL = P is estimable and the event is infrequent — "
            f"admissible here WITH a justification · EXTRAORDINARY = no precedent and not derivable "
            f"from known models. It is a burden-of-proof scale, not a high/medium/low one.") from None


def _accepted_risks_from(items: list) -> tuple[AcceptedRiskItem, ...]:
    # predictability verdict (ORDINARY/STATISTICAL/EXTRAORDINARY) is MANDATORY per factor on a decomposed
    # node (CHECK-4 record form, §9.2) — plumbed here so agents can classify; a plain string stays unclassified.
    return tuple(AcceptedRiskItem.of(n, _predictability_from) for n in items)


def _dep_of(c: dict) -> Optional[TaskId]:
    """The producer this criterion consumes — ONE node, or none. On the wire an entry with `depends_on` and no
    `check` declares that Dep edge, its description the glue, and is no criterion (`seams_apart`); with a check it
    is a criterion reading the producer's result, and implies the edge (§2.7).

    One per entry: a list here used to be stored verbatim and surfaced later as a Dep edge whose `from` was a
    list — which crashed the cycle check (`unhashable type: 'list'`) and took down a run mid-flight, four hours in.
    An agent's malformed input must be REFUSED at the door with a sentence it can act on, never accepted into the
    graph to fail somewhere else.
    """
    dep = c.get("depends_on")
    if dep is None or dep == "":
        return None
    if isinstance(dep, (list, tuple, set)):
        raise ValueError(
            f"criterion '{c.get('name')}': depends_on names {len(dep)} producers "
            f"({', '.join(map(str, list(dep)[:4]))}) — a Dep edge has ONE producer (§2.7), so "
            f"declare one per producer you consume (`add_dependency`, or a child's `deps` in `decompose`)")
    if not isinstance(dep, str):
        raise ValueError(f"criterion '{c.get('name')}': depends_on must be a task id, got "
                         f"{type(dep).__name__}")
    return TaskId(dep)


#: Packet fields Inv-1 names that a SPEC dict cannot carry, and what does carry them. A change to
#: any of these is a revision (§12.3), so a caller putting one here has decided something real —
#: and the reader used to drop it without a word. Probed 2026-09-07: a revision passing a new
#: `deadline` was ACCEPTED (the node went to OFFERED, the executor re-consented) and the deadline
#: did not move. A verb that accepts a decision and discards it is worse than one that refuses.
_NOT_IN_A_SPEC = {
    "deadline": "pass it beside the spec, as this call's own `deadline` — `revise(task_id=<task_id>, deadline=<deadline>)`, "
                "or an ACCEPT_CHALLENGE's — which moves it (Inv-1): a spec dict does not",
    "assignee": "pass it beside the spec, as this call's own `assignee`; `revise` has none — there use `reassign`, a Del "
                "change being its own revision (§12.3, counted by q_Del)",
    "del": "use `reassign`",
    "covers_risks": "which child is a component's risk node is the split's claim, not a packet field (§9.4, "
                    "§11.5) — name it on the child in `decompose`",
}


def _spec_from(d: dict) -> Spec:
    if strays := [k for k in _NOT_IN_A_SPEC if k in d]:
        raise ValueError(
            "a spec cannot carry " + ", ".join(f"`{k}` ({_NOT_IN_A_SPEC[k]})" for k in strays)
            + ". Nothing was applied: the rest of this call would have gone through and that field "
              "would have been dropped in silence.")
    crits = tuple(Criteria(c["name"], c.get("description", ""), depends_on=_dep_of(c),
                           check=_checks_of(c), composition=str(c.get("composition", "") or ""),
                           asked=c.get("asked") or None)
                  for c in d.get("criteria", []))
    # `scope` is read here, not only written back in `task_out`: without it the agent's door could
    # not express a scope BOUNDARY at all, and the only place left to put one was the risk register —
    # which CHECK-4 refuses by design (no materialization P ⟹ not a risk, §9.2). With the Syntactic
    # level gating, that was a dead end: the register the gate demands could not legally hold what the
    # agent had to declare.
    return Spec(d.get("description", ""), crits,
                _accepted_risks_from(d.get("accepted_risks", [])),
                risk_components=tuple(d.get("risk_components", ())),
                scope=tuple(d.get("scope", ())),
                name=d.get("name", ""))


def task_out(t, engine: Engine, plan: bool = True, off: Optional[float] = None) -> Optional[dict]:
    """The node as a reader sees it — THE one shaping of a node, every door's (the HTTP door kept a second one, and the
    two drifted: a criterion's `depends_on` on one side only, the rework count and deadline on the other — D-F16). `plan_verified` is about the node's DECOMPOSITION (its Level-2
    review is current), never about the work — it used to be called `verified`, and on a leaf that
    passed its validation it read `verified: false`, which a person correctly took as an alarm about
    the RESULT. A leaf has no plan to verify, so with an engine to ask, the field is simply absent
    there rather than false. `off`: the doors' off time (`door_off_s`), read once by a caller shaping every node."""
    if t is None:
        return None
    wall = lambda at: _on_the_wall(engine, at, off)   # outside, every time is the wall's
    parts_of = engine.parts_procedure(t.id) if engine is not None and t.spec.criteria else {}   # …once a node, not a criterion
    out = {
        "id": t.id, "name": t.spec.name, "description": t.spec.description, "state": t.state.name,
        "assignee": t.assignee, "parent_id": t.parent_id,
        "criteria": [{"name": c.name, "description": c.description,
                      "depends_on": c.depends_on,
                      # …AND THE PROCEDURE IT PINS. Left out, this door's own read-modify-write
                      # pattern DESTROYED it: a caller reads `criteria`, appends one, calls
                      # `edit_criteria` — and every pinned check is gone, the node is refused as
                      # "its own criteria pin no check", and the refusal then asks for the
                      # procedure to be authored NOW, after the work exists, which is the exact
                      # pre-registration defeat this all exists to prevent. The same class the
                      # repo already paid for with `depends_on`.
                      "check": [p.to_dict() for p in (c.check or ())],
                      # …and the person's words it states (`asked`), which a revision carries unless it says others
                      **({"asked": c.asked} if c.asked else {}),
                      # …and each pinned probe's id, in the check's order: a verdict by hand names the probes it ran by
                      # them (`record_verdict` observed {note, ran}), and the page had no way to — a person's PASS on a
                      # seam was refused as "the procedure this criterion PINS was not run" (ui probe, 2026-11-14)
                      "probe_ids": [probe_id(c.name, p) for p in (c.check or ())],
                      # …and the pinned probes of the DONE parts this criterion rests on, which a verdict of the whole
                      # must account for too (`parts_procedure`): a person's PASS on a decomposed node was refused for
                      # them, and the page could not name them (ui critic, 2026-11-14)
                      **({"part_probes": [{"id": probe_id(pc.name, p), "criterion": pc.name, "check": p.behaviour or p.command}
                                          for pc in parts for p in (pc.check or ()) if p.pins]}
                         if (parts := parts_of.get(c.name)) else {}),
                      # …and how many settled checks its landing leaves out, the list in its record alone
                      **({SETTLED_LEFT_OUT: _left_out_said(n, c.name)} if (n := len(left_out_checks(parts_of, c.name))) else {}),
                      # …AND THE COMPOSITION FUNCTION IT DECLARES (§2.4), for the same
                      # read-modify-write reason one line up: a field this door does not serve is a
                      # field the next `edit_criteria` silently drops.
                      "composition": c.composition}
                     for c in t.spec.criteria],
        # …AND THE PRODUCERS IT WAITS FOR, in the form `decompose` takes them: the edges were read off its criteria
        # while they rode there, and a read of the node lost them when they became records of their own (§2.7)
        "deps": [{"from": str(e.from_id), "glue": e.glue} for e in engine.graph.declared_edges(t.id)],
        # THE REGISTER AS RECORDED, not its item texts. `edit_accepted_risks` learned to answer this
        # in full on 2026-08-21 and every OTHER read of a node kept returning bare strings — so a
        # caller who classified a risk STATISTICAL, justified it and named its invalidation
        # condition (the classification CHECK-4 demands, and per §9.2 the only thing that makes an
        # accepted risk auditable) got back the sentence they started from, from `create_task`,
        # `get_task` and the HTTP node read alike. Three independent doors reported it in three
        # waves, each as "I cannot tell whether the rest of it was stored" (2026-09-03/04). The
        # ITEM STAYS FIRST-CLASS under its own key, because prose, the UI and every existing reader
        # use it; what is added is the rest of the record beside it.
        # the SPLIT's register — what CHECK-4/5 read (§9.2); the packet's pre-fill beside it, always: since the register
        # no longer falls back to the packet, a pre-fill shown only beside a register was readable on no other node
        "accepted_risks": [n.item for n in register_of(t).items],
        "accepted_risks_recorded": [n.to_dict() for n in register_of(t).items],
        "prefilled_accepted_risks": [n.to_dict() for n in t.spec.accepted_risks],
        "scope": list(t.spec.scope),
        # STD-3's grouped components and which child is each one's risk node — the record CHECK-5 reads (§9.4).
        # Neither was ever served, so the check's subject was invisible from every door that could have repaired it.
        "risk_components": list(register_of(t).components),
        # …and the packet's own, as its pre-filled register sits beside the split's: a reader that cannot see them cannot
        # send them back, and a whole-contract revision would then remove them (Inv-1, `_would_delete`)
        "packet_risk_components": list(t.spec.risk_components),
        "risk_mappings": [{"component": m.component, "child_id": str(m.child_id)} for m in t.risk_mappings],
        "done_reason": t.done_reason.name if t.done_reason else None,
        "iteration": t.iteration, "max_iterations": t.max_iterations, "reopens": t.reopens,
        "deadline": wall(t.deadline),
        # …and every move of it on the wall a stop's held time made, which no packet version carries
        **({"deadline_moves": moves} if (moves := engine.stops.deadline_moves(t.id)) else {}),
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "state_entered_at": wall(t.state_entered_at),
        "was_challenged": t.was_challenged,
        "criterion_mappings": [{"criterion_name": m.criterion_name, "child_id": str(m.child_id)}
                               for m in t.criterion_mappings],
    }
    # a leaf has no plan to verify, so the field is absent there; read without an engine, a node with no mapping holds no
    # split (the polled list served `plan_verified: false` on every leaf — critic O2)
    if engine.graph.get_active_children(t.id) if plan else t.criterion_mappings:
        out["plan_verified"] = review_current(engine.graph, t)
        # …AND WHETHER THAT LETS THE CHILDREN START, which is the question a reader actually has.
        # `plan_verified: true` means the STRUCTURAL levels are current; a caller read it as "the
        # plan is admitted" while `review_decomposition` was answering `execution_admitted: false`
        # about the same node in the same minute, and only that verb's payload carried the
        # disclaimer (measured on the human door 2026-08-22). Two surfaces, one fact.
        if plan:
            out["execution_admitted"] = engine.execution_admitted(t.id)
            if _open := engine.open_l2_findings(t.id):
                out["l2_open"] = _open
    return out


def one_read(read):
    """`read(engine, …)` asking the store's file its version once (`Engine.one_read`): a whole-graph read asked the file
    whether another writer had moved it before every kept answer. A write of this process lands in it as it happens."""
    @functools.wraps(read)
    def at_one_version(engine, *a, **kw):
        """`read`'s answer, the file's version asked as it opened."""
        with engine.one_read():
            return read(engine, *a, **kw)
    return at_one_version


def _on_the_wall(engine: Engine, at, off: Optional[float]) -> Optional[str]:
    """`at` as the doors write it (`on_the_wall`), by an off time read once for a whole read where one is given: read at
    every stamp, a stale beat asked who carries the work at each — every live node walked, per stamp (36 s for one list
    of 932 nodes)."""
    if not at:
        return None
    return (on_the_wall(engine.graph, at) if off is None else at + timedelta(seconds=off)).isoformat()


def task_summary(t, engine: Engine, off: Optional[float] = None) -> dict:
    """The node as a page draws its graph — `task_out`'s values of the fields drawn, the rest from the node's own read:
    the whole shaping of every node came to 2.8 MB for 932 nodes, nine tenths of it never drawn. Its criteria by name,
    a bare Dep declaration left out as the page counts them (`conjunct`); a root also its goal's words; a root and every
    node with a split the parts its criteria map to (the coverage) — a part opened as its own view is that view's top."""
    root = t.parent_id is None
    return {"id": t.id, "name": t.spec.name, "state": t.state.name, "assignee": t.assignee, "parent_id": t.parent_id,
            "done_reason": t.done_reason.name if t.done_reason else None,
            "state_entered_at": _on_the_wall(engine, t.state_entered_at, off),
            "criteria": [c.name for c in t.spec.criteria if not c.depends_on or c.check],
            **({"description": t.spec.description} if root else {}),
            **({"criterion_mappings": [{"criterion_name": m.criterion_name, "child_id": str(m.child_id)}
                                       for m in t.criterion_mappings]} if root or t.criterion_mappings else {})}


# ── READS ────────────────────────────────────────────────────────────────────

def _blocked_by(engine: Engine, t) -> Optional[dict]:
    """What a BLOCKED node is waiting for, in the node's own answer.

    "clear the blocker, then RESOLVE_BLOCK" — which blocker? `get_task` carried no reason and no
    blocker, `available_actions` listed the signal, and the only full text lived in a discovered Dep
    edge nobody had been pointed at (measured on the human door 2026-08-22). BLOCK records both
    (§11.2): the reason it gave and the nodes it named."""
    if t.state != State.BLOCKED:
        return None
    reason = next((a.reason for a in reversed(engine.audit_log(t.id))
                   if a.signal == Signal.BLOCK and not a.rejected and a.reason), "")
    on = sorted({str(e.from_id) for e in engine.get_dependencies() if str(e.to_id) == str(t.id)
                 and e.discovered})
    if ob := unread.blocker(engine.graph, t.id):
        return {"reason": reason, "waits_on": unread.marks(engine.graph)[str(t.id)]["blockers"],
                "what_now": f"{ob['why']}. {ob['opens_with']}."}
    # …AND "CLEARS BY ITSELF" ONLY WHERE IT DOES (`Engine.block_lifts_itself`): a block naming what cannot
    # finish before it, or held to after an answer, was told to wait for producers that never pass; a person's, to
    # wait for a lift the system never makes of his
    return {"reason": reason or "(the executor named none)", "waits_on": on,
            "what_now": (f"finish {', '.join(on)} — when they pass, the block clears by itself"
                         if on and engine.block_lifts_itself(t) else
                         f"finish {', '.join(on)} — when they pass, its issuer {engine.graph.issuer_of(t.id)} lifts it "
                         f"(RESOLVE_BLOCK, §12.4): the system makes no move of an issuer it does not hold"
                         if on and engine.block_clears_itself(t) else
                         f"no producer finishing clears it: {engine.order_refuted_by(t.id) or 'see the reason'} "
                         f"— its issuer answers it (RESOLVE_BLOCK, a re-ASSIGN, or CANCEL, §12.13)" if on
                         else "clear what the reason names, then RESOLVE_BLOCK (the issuer's signal, §12.4)")}


def _my_record(engine: Engine, t, who: str) -> dict:
    """What `who`'s record_verdict + PASS do at `t`, read off the gates' own answers: whose record the PASS waits on
    (`Engine.checker` — "self" and "independent" are its issuer's, a self-check or his own record; else the validator or
    the named party), his record the verdict exactly where that is he (`signs_as`), and whether he checks it himself
    (`validation.checks_it_himself`), the PASS gate's exemption. A «self» there is not his where he is not the issuer:
    an internal node is its holder's to self-verify. At a goal the system accepts for the person his record is the verdict
    too, and the PASS waits on it once the validation is spent. Whether his record is the verdict is the gate's to answer
    (`Engine.refusal_on_his_record`), and so is `asks_him`: the check of this delivery waits on him (`check_waits_on`)."""
    checker, issuer = engine.checker(t.id), str(engine.graph.issuer_of(t.id) or "")
    by = issuer if checker in ("self", "independent") else checker
    return {"is_the_verdict": engine.refusal_on_his_record(t.id, who) is None, "asks_him": engine.check_waits_on(t.id, who),
            "checks_it_himself": _checks_it_himself(engine.graph, t, who),
            "decided_by": PERSON if his_to_check(engine.graph, t) and engine.validation_spent(t.id) else by}


@one_read
def get_task(engine: Engine, task_id: str, section: str = "") -> Optional[dict]:
    """Read a node as its page shows it before any click: name, state, holder, whose turn, each criterion by name with
    its verdict (✓ pass, ✗ fail, ⊥ none), its parts by state, and who performs it once a consent
    to its version stands. Each part the page opens on a click is its own `section`:
    `spec` (description, deadline, scope), `criteria` (all of them whole with their pinned checks — read this before
    `edit_criteria`), `criteria/<name>`, `criteria/<name>/checks`, `parts`, `deps`, `register`, `history` (the log),
    `history/<n>` (one entry whole), `challenge`, `block`. A criterion of a split names the pinned checks of the DONE
    parts it rests on by id — `<part>/<criterion>#…` —, each check's text read by `get_task(task_id=<part>)`."""
    out = task_read(engine, task_id)
    if "criteria" not in out:
        return out
    out["criteria"] = [{**c, "part_probes": [p["id"] for p in c["part_probes"]]} if c.get("part_probes") else c
                       for c in out["criteria"]]
    if section.startswith(("history", "challenge")):    # …the log, read where it is asked: one line an entry
        out["history"] = [{"at": a.timestamp.isoformat(timespec="minutes"), "signal": a.signal.name,
                           "by": str(a.source or ""), "to": a.new_state.name if a.new_state else None,
                           "refused": a.rejected, "reason": a.reason or a.error, "result": a.result}
                          for a in engine.audit_log(TaskId(task_id))]
    return out


def whose_turn(engine: Engine, t) -> Optional[str]:
    """The party whose move the node's state waits on (§12.13): its holder, whoever's record a delivery owes
    (`_awaiting`), its issuer on a block or a challenge; nobody once it is ended."""
    if t.state in (State.OFFERED, State.EXECUTING, State.REWORKING, State.CANCELLING):
        return str(t.assignee)
    issuer = str(engine.graph.issuer_of(t.id) or "")
    if t.state == State.VALIDATING:
        who = _awaiting(engine, t)
        return issuer if who in (None, "issuer", "verdict") else who
    return issuer if t.state in (State.BLOCKED, State.CHALLENGED) else None


def turn_after(engine: Engine, t) -> Optional[str]:
    """Whose move a node waits on after a move on it, by the rule the frontier names its step by: a delivery owed its
    check's run (`validate_result`, no move of the person's — `frontier.NodeSteps._whose`) waits on the agent that holds
    the work, not on the person — told «turn user», the agent waited on him for a run that was its own (over a3bda3a1)."""
    if t.state == State.VALIDATING and not engine.staffs_his_seam(t.id):     # …his seam with no checker: his to staff
        step = next((s for s in engine.next_steps(t.id).get("steps") or () if s["task_id"] == str(t.id)), {})
        if (step.get("call") or {}).get("verb") == "validate_result" and not step["call"].get("by"):
            return str(t.assignee)
    return whose_turn(engine, t)


def performed(engine: Engine, t) -> Optional[dict]:
    """How the version of `t` in force is performed, None before a consent to it: {mode, by, execution (None: this host),
    from, models} — `auto`, a registered executor's sessions, or `chat`, its holder's own —, as that ACCEPT's row says it,
    what the row does not say left out; `models`, an executor's: what the ledger says sessions on the node ran on since
    the consent in force, never what the role names now — since its time, as a ledger row names no version: a session that
    ended in the consent's own second still counts."""
    if (row := consent_in_force(engine.graph, t)[1]) is None:
        return None
    # …a consent from before the row said it: a registered role's node is its own sessions'
    ran = performed_at(engine.graph, t) or {
        "hands": str(t.assignee) if engine.workforce.kind_of(t.assignee) == "llm-executor" else None}
    hands = ran.get("hands")
    return {"mode": "auto" if hands else "chat", "by": hands or str(t.assignee),
            **({"execution": ran["execution"]} if "execution" in ran else {}), **({"from": row.commit} if row.commit else {}),
            **({"models": engine.models_run(t.id, Stage.EXECUTOR, row.timestamp)} if hands else {})}


@one_read
def task_read(engine: Engine, task_id: str) -> Optional[dict]:
    """`get_task` whole, each part's check spelled out under the criterion it rests on: the page's panel
    (`/api/tasks/{id}`), which lists them to be run."""
    t = engine.graph.get_task(TaskId(task_id))
    if t is None:
        # `null` for a node that is not there made "no such id" and "nothing to say" the same
        # answer — and over HTTP a 200 with an empty body, which reads as success.
        return {"error": f"unknown task {task_id} — check the id, or `project=` if you meant "
                         f"another graph (`get_graph` names this one's tops)"}
    out = {**task_out(t, engine), "checker": engine.checker(t.id)}   # …who checks its deliveries (`set_checker`)
    if first := engine.first_contract(t.id):                         # …and what it was first issued as (Inv-7)
        out["first_contract"] = first
    if how := performed(engine, t):                                  # …and who performs the version in force
        out["performed"] = how
    if said := engine.serves_of(engine, t.id):                      # …and what its executor says its delivery serves
        out["serves"] = said
    if engine.lands(t.id):                                            # …and that its validation is a landing's (`set_runs`)
        out["runs"] = EVERY_SETTLED
    if made := engine.checker_choices(t.id):                         # …and who chose it, when, on what words
        out["checker_chosen"] = made
    if signs_as(engine.graph.issuer_of(t.id), caller_id()) and engine.checker_choosable(t.id):
        out["checker_choices"] = engine.checker_choices_now(t.id)    # …and whom the caller may appoint now
    if unsigned() is None:                                           # …and what the caller's own record will be there
        out["my_record"] = _my_record(engine, t, caller_id())
    if (blocked := _blocked_by(engine, t)):
        out["blocked_by"] = blocked
    # …and the answers that reached it while it stood blocked, whatever state it stands in now
    if heard := engine.block_answers(t.id):
        out["blocks_answered"] = [{"task_id": a.task_id, "blocked": a.asked, "by": a.by, "how": a.how, "answer": a.answer,
                                   "blocked_since": list(a.later), "reissued_since": a.reissued} for a in heard]
    if runs := engine.critiques(t.id):       # …and what its critic found, each run (`critique`)
        now = (engine.delivered(t.id) or (None, None))[1]           # …each saying if the commit it validated is the delivery
        out["critiques"] = [{**r, "current": bool(now) and (r.get("tree") or {}).get("commit") == now} for r in runs]
    # …and the provenance of a move (§11.5: a live child moves by a drop and a copy): what it stands in for, what stands in
    # for it
    out.update({k: v for k, v in (("replaces", engine.replaces(t.id)), ("replaced_by", engine.replaced_by(t.id))) if v})
    # …and what the page shows before any click — whose turn, each criterion's verdict, the parts, which deps are met —
    # derived here once, so the panel and the agents' door read it from one place
    rec = engine.current_exec_verdict(t.id) or {}
    if t.state not in TERMINAL_STATES and (why := engine.stops.held_until_start()):
        out["waits_for_start"] = why
    if why := retry_said(engine, t):
        out["waits_for_retry"] = why
    out.update(turn=whose_turn(engine, t), verdicts={str(p.get("criterion")): str(p.get("verdict"))
                                                     for p in rec.get("per_criterion") or ()},
               parts=[{"id": str(c.id), "state": c.state.name, "assignee": str(c.assignee),
                       "turn": whose_turn(engine, c)} for c in engine.graph.get_active_children(t.id)],
               deps_met={d["from"]: engine.graph.get_state(TaskId(d["from"])) == State.DONE for d in out["deps"]})
    return out


def get_review(engine: Engine, task_id: str) -> dict:
    """The stored L2 review record (review_decomposition's LAST verdict: per-criterion
    sufficient/insufficient/uncertain + conflicts + model + ts) with its freshness: `verified` is
    True while the split it read is not re-admitted — its children, mappings, register, Dep edges — and the node's own
    goal and criteria stand; a child's revision, re-ASSIGN or split does not stale it (§12.10). review=null ⇒ never reviewed. Reading is
    free (no LLM); re-run `review_decomposition` to refresh — or for a second opinion pass a
    stronger model (review_decomposition(model="opus")). An act held on the node for its review (a split, a criteria
    edit) adds `draft_review`: that draft's own record — per-criterion verdicts with reasons, conflicts, its open
    findings, `draft_key` — beside the live `review`, `open_findings` and `execution_admitted`, which read the node as it
    stands. At the agents' door it reads `review · open N of M` and a held act's state; `section=findings` lists the open
    findings by the key `dispute_finding` takes, `section=<path>` any part of the record, `whole=true` those parts."""
    t = engine.graph.get_task(TaskId(task_id))
    if t is None:       # …a root's creation held for its review: the node is that act's, read where its refusal says
        held = held_drafts_review(engine, task_id)
        return {"task_id": task_id, "review": None, "draft_review": held} if held else {"error": f"unknown task {task_id}"}
    # …and the EXACT strings `dispute_finding(criterion=)` accepts for what is still open. The key
    # is not always the finding's own text — a conflict is disputed as "conflict: <a>, <b>" and an
    # undecided obligation as "undecided: <obligation>" — and neither prefix appeared anywhere a
    # reader could see it, so the first dispute of each kind was rejected and the ERROR message was
    # what taught the caller the form (measured on the human door 2026-08-21).
    open_findings, admitted = engine.open_l2_findings(TaskId(task_id)), engine.execution_admitted(t.id)
    _rec = engine.get_critique(TaskId(task_id))
    out = {"task_id": task_id, "verified": (current := review_current(engine.graph, t)),
           "review": _rec,
           # …AND WHAT THE RECORD'S OWN `gate_passed` MEANS, here where a reader comes BACK to check.
           # It names a PRE-condition (the structure was clean enough to run the checker), not a
           # verdict on the plan — and the sentence saying so lived only in `review_decomposition`'s
           # reply, so `get_review` alone read as "gate passed, go" while the children could not
           # start (agent door, 2026-09-02). Same fact, same words, whichever door asks.
           "gate_passed_means": ("Level 0/1 only: the structure was clean enough for the Level-2 "
                                 "checker to run. It is not a verdict on the plan — that is "
                                 "`execution_admitted`, and the two disagree whenever the checker "
                                 "ran and returned findings."),
           "execution_admitted": admitted,
           "open_findings": open_findings,       # null = no current review to be open against
           # …said where null and [] both read as nothing (the agents' door sends no empty field)
           "open": "no current review" if open_findings is None else len(open_findings),
           "dispute_keys": open_findings or [],  # pass one of these verbatim as `criterion`
           }
    # …AND WHY THE LIST IS EMPTY, when it is. A stale review still READS in full — twelve findings,
    # right there — while nothing can be disputed against it, because a dispute answers a CURRENT
    # review. Both documented escapes from the gate then looked closed and neither said so: the
    # tester saw twelve findings beside `dispute_keys: []` and no sentence connecting the two
    # (agent door, 2026-09-02).
    # …AND HOW THE CLOSED ONES WERE CLOSED. A finding leaves the open list two ways — the plan
    # changed, or somebody argued it away — and the summary showed neither, so a gate discharged
    # entirely by argument reads identically to one nobody had to argue with. Both wave-22 testers
    # asked for this line, in the same words, after one of them dismissed eight substantive findings
    # and watched every surface stay green. The disputes were faithfully stored the whole time; they
    # were simply nested where a reader had to already know to look.
    _all = (_rec or {}).get("disputes") or {}
    if _carried := sorted(k for k, d in _all.items() if d.get("carried_from")):
        out["carried_answers"] = _carried      # …an answer to an earlier key the system carried onto this one
    # …and the answers that went with their text, each with what moved: asked again, he is told why
    if _lapsed := asked_again(_rec, open_findings):
        out["answers_lapsed"] = list(_lapsed.values())
    if _disputes := {k: d for k, d in _all.items() if not d.get("carried_from")}:
        out["discharged_by_dispute"] = sorted(_disputes)
        out["discharged_by_dispute_note"] = (
            f"{len(_disputes)} finding(s) of THIS review were closed by argument rather than by "
            f"changing the plan. A dispute is a legitimate discharge — the checker approximates and "
            f"can be wrong (§9.9) — and it is also the discharge nobody re-checks, so it is named "
            f"here rather than only inside the record. The reasons are under `review.disputes`.")
    if _rec and not open_findings and not current:
        out["dispute_keys_note"] = (
            f"the review below is STALE — the decomposition changed after it was made, so its "
            f"findings are about an earlier plan and nothing can be disputed against them. "
            f"`review_decomposition(task_id={task_id})` re-runs it; what is still true comes back.")
    if held := held_drafts_review(engine, task_id):
        out["draft_review"] = held
    # …and each act held here that left, on its record: why, by whom, when (`Drafts.ended`)
    if ended := engine.drafts.ended(task_id):
        out["drafts_ended"] = [{"draft": r["draft"], "kind": r["kind"], "ended": r["ended"], "by": r["ended_by"],
                                "at": r["ended_at"], **({"composed": r["composed"]} if r.get("composed") else {})}
                               for r in ended]
    return out


def held_drafts_review(engine: Engine, task_id: str) -> Optional[dict]:
    """The review of the act held on `task_id` for it (`Engine._over_its_review`) — the caller's own draft first, else
    any —, beside the node's live one: a held act's findings and an `insufficient` verdict's reasons are read here, not
    only in the refusal of the act sent again. `current`: the record reads the draft as it is kept; `open_findings`
    the keys `dispute_finding` takes for it. None where nothing is held."""
    if (at := engine.drafts.held(task_id)) is None:
        return None
    with engine.drafts.at(at):
        return _held_review(engine, task_id, at)


def _held_review(engine: Engine, task_id: str, at: str) -> dict:
    """`held_drafts_review` of the act held as `at`, named (`Drafts.at`)."""
    held, rec, key = engine.drafts.record(task_id), engine.drafts_review(task_id, stale=True), engine.draft_key(task_id)
    return {"draft": at, "kind": held.get("kind"), "by": held.get("by"), "party": held.get("party"),
            "draft_key": key, "current": bool(rec) and rec.get("draft_key") == key,
            "review": rec or None, "open_findings": (left := engine.open_l2_findings(TaskId(task_id))),
            "awaits": awaits(rec, left),
            **({"answers_lapsed": list(why.values())} if (why := asked_again(rec, left)) else {}),
            "lift": engine.lift_of(task_id),
            # …and all it states, where an act was made over another: what the act's own answer names, not says; and
            # what it changed of the act held before it, item by item, what that answer counts where the list is long
            "composed": held.get("composed"), "changed": held.get("changed")}


#: How much a standing verdict is WORTH, said in words, one entry per kind the engine distinguishes.
#: Kept beside the read rather than inside it so the three readings sit next to each other and a
#: fourth kind cannot be added to the engine without this failing to have a word for it.
_INDEPENDENCE = {
    "none": "no verdict is recorded for this node",
    "by_hand": ("asserted by hand: recorded by a party who named themselves, not produced by a "
                "registered instrument — its weight is the observation text beside each criterion "
                "(§10.3 degenerate case)"),
    "self": ("SELF-REPORTED by the node's own executor — not an independent check. §10.3 makes "
             "an INTERNAL node's own report its record, and the guarantee is carried by the "
             "independent validation of the public result ABOVE it, never by this line"),
    "instrument": "produced by an instrument run — a fresh read-only validator that executed the "
                  "criteria — under the name in `validator`, which is not the node's executor",
}

#: …AND WHETHER THAT NAME IS ANYBODY. The sentence above used to say "the REGISTERED instrument",
#: which the record had never checked: a stranger passed `validator="w23http-ghost-instrument"` — a
#: name invented in that call and in no roster — and the read asserted registration about it, with
#: `by_hand: false` beside (HTTP door, wave 23, 2026-09-03). The validation itself was real, so the
#: verdict is not the defect; the CLAIM about who produced it is. The roster is a fact the engine
#: has, so the reading says which of the two it is instead of assuming the better one.
_UNREGISTERED = (" — NOTE: this name is not on the validator roster (`list_agents`), so it is a "
                 "label chosen by whoever asked for the run, not a standing instrument. The run "
                 "was real; who it is attributed to is not established")


def _shorten(text, keep: int, where: str) -> tuple:
    """(text, was_it_trimmed) — the head of `text`, with what was dropped said IN the value.

    A truncation a reader cannot see is worse than the length it saved: it reads as the whole
    field, and a probe's output that stops mid-line reads as a probe that stopped mid-line.
    """
    s = str(text or "")
    if keep <= 0 or len(s) <= keep:      # keep <= 0 = no bound (the human page, `trim=False`)
        return s, False
    return (s[:keep] + f"\n… [{len(s) - keep} more characters — this field was shortened for the "
                       f"read; `get_verdict(task_id=task_id, criterion={where!r})` returns it whole]"), True


def _shorten_into(text, keep: int, trimmed: list, label: str):
    """`_shorten`, with the record of it kept — one call, so the two halves cannot come apart.

    Both defects this exists against were the same shape: a field was shortened and the `shortened`
    line never learned of it, because the caller dropped the second half of the pair (`[0]` on the
    trim, a bare `_shorten` whose flag went nowhere). A truncation the reader is not told about
    reads as the whole value — which is the defect the bound was written to prevent, arrived at
    from the other side.
    """
    out, cut = _shorten(text, keep, label)
    if cut:
        trimmed.append(label)
    return out


def _trim_into(entries, keep: int, trimmed: list, label: str) -> list:
    """`_trim_per_criterion`, with the record kept and the entries' own names carried out."""
    out, cut = _trim_per_criterion(entries, keep)
    trimmed.extend(f"{label}:{n}" for n in cut)
    return out


def _left_out_said(n: int, where: str) -> str:
    """A landing's settled checks left out, by number and where they are listed: hundreds, 143 KB in every answer."""
    return (f"{n} — each by its node and check, with why, in this criterion's entry of its verdict "
            f"(`get_verdict(task_id=task_id, criterion={where!r})`)")


def _trim_per_criterion(entries, keep: int = VERDICT_FIELD_CHARS) -> tuple:
    """Shorten the two bulky prose fields of each entry; never drop an entry. (config.VERDICT_FIELD_CHARS)

    EVERY CRITERION COMES BACK. Dropping entries to fit would make a validated criterion indis-
    tinguishable from one nobody spoke to — ⊥ (§2.3) — which is precisely the defect this surface
    reports on. So the count is preserved and the prose is what gives way.
    """
    out, trimmed = [], []
    for e in entries or ():
        if not isinstance(e, dict):
            out.append(e)
            continue
        name = str(e.get("criterion") or "")
        e2 = dict(e)
        # …WITHOUT INVENTING THE KEY. This wrote `evidence` unconditionally, so an entry that
        # carried none came back with an empty one — an unrequested shape change on a surface
        # whose whole point is that absence and presence must not be confusable (§2.3 is the
        # same distinction one level up: an unspoken criterion is not a passing one).
        if "evidence" in e:
            e2["evidence"], cut = _shorten(e.get("evidence"), keep, name)
            if cut:
                trimmed.append(name)
        if keep > 0 and e.get(SETTLED_LEFT_OUT):
            e2[SETTLED_LEFT_OUT] = _left_out_said(len(e[SETTLED_LEFT_OUT]), name)
        raw = e.get("probe")
        probes = raw if isinstance(raw, (list, tuple)) else ([raw] if isinstance(raw, dict) else None)
        if probes is not None:
            new = []
            # …a validator's row of a run the system made is that run, its own row standing beside it with its id and
            # what decided it: shown once (two rows of each pin, with an empty `output` invented on both, made
            # 1.2–19.5 KB answers of a five-pin verdict — inchat_vs_bare_1205 L3). The record keeps both
            ran = {str(p.get("command") or "").strip() for p in probes if isinstance(p, dict) and p.get("id") and p.get("system_ran")}
            for p in probes:
                if not isinstance(p, dict):
                    new.append(p)
                    continue
                if p.get("system_ran") and not p.get("id") and str(p.get("command") or "").strip() in ran:
                    continue
                p2 = dict(p)
                if str(p.get("output") or ""):        # …without inventing the key, as `evidence` above
                    p2["output"], cut = _shorten(p.get("output"), keep, name)
                    if cut and name not in trimmed:
                        trimmed.append(name)
                else:
                    p2.pop("output", None)
                new.append(p2)
            e2["probe"] = new if isinstance(raw, (list, tuple)) else new[0]
        out.append(e2)
    return out, trimmed


def _what_there_is_to_decide_with(engine: Engine, task_id: str, out: dict,
                                  trimmed: list, keep: int) -> None:
    """The delivery and any REFUSED report — what an issuer validates from when no verdict exists.

    Both were reachable from no door at all: the frontier tells an issuer to "check the deliverable
    against the criteria" and a person validating a delegated node found out what it had done by
    listing the directory (agent door, 2026-08-21); and a node parked on two refused reports asks
    its issuer to decide with the reports nobody could read.

    THIS IS THE PATH THE BOUND WAS WRITTEN FOR, and the reason it lives here rather than beside the
    recorded verdict: the measured incident was three validations that returned NO VERDICT, so
    `rec` is None, `per_criterion` is empty, trimming it trims nothing, and the whole 85 KB arrived
    through exactly these two fields (outside review of this very change, 2026-09-23).
    """
    if (report := engine.deliver_result(TaskId(task_id))):
        # raw executor prose, with no upper bound on it
        out["delivered"] = _shorten_into(report, keep, trimmed, "delivered")
    if (rej := engine.rejected_report(TaskId(task_id))):
        obs = _trim_into(rej.get("per_criterion") or [], keep, trimmed, "refused")
        out["refused_report"] = {
            # THE BIGGEST FIELD ON THIS PATH, and the first repair walked past it: `defects` is
            # the engine's own refusal prose, which enumerates every criterion and every
            # unobserved behaviour, so it grows with criteria x behaviours. The fold cannot save
            # a read from it BY CONSTRUCTION — folding only touches per-criterion lists — so an
            # oversized `defects` destroyed all the diagnosable detail and sailed through anyway
            # (second outside review, 2026-09-23: 200 KB in repro, on the incident path).
            "why_it_is_not_a_verdict": _shorten_into(rej.get("defects"), keep, trimmed,
                                                    "why_it_is_not_a_verdict"),
            "refusals_on_this_node": engine.refusals_on_this_delivery(TaskId(task_id)),   # two = the contract, not the run
            "observed_anyway": obs,
            "ts": rej.get("ts"),
            # …offering only what the doors admit: a run of an input whose ⊥ is recorded is refused (`validation_spent`)
            "note": "this is EVIDENCE, not a verdict: the validator could not decide every criterion, "
                    "and ⊥ is not a pass. "
                    + ("Its ⊥ on this delivery is recorded: no validator runs on it again. "
                       if engine.validation_spent(TaskId(task_id)) else
                       "Its re-ask is still owed (one, by the system). ")
                    + f"{engine.undecided_moves(TaskId(task_id), lead='Read it, then: ')}.",
        }


def _criterion_in_full(engine: Engine, task_id: str, rec, criterion: str) -> dict:
    """ONE criterion's entry, untrimmed — so the bound hides nothing.

    A cap that makes a field unreachable is the same blindness by a smaller number: the reader who
    needs the whole output is exactly the one diagnosing a refusal, which is the case the cap exists
    for. It reaches the REFUSED report too, because when there is no verdict that is where the
    evidence is — and that is the only path the measured incident ran through.
    """
    _rej = (engine.rejected_report(TaskId(task_id)) or {}).get("per_criterion") or []
    _cur = (rec or {}).get("per_criterion") or []
    # …COPIED, not aliased: these are the engine's own stored dicts, and a read surface handing out
    # references into the record is one careless caller away from editing it.
    _pick = (lambda src: [dict(e) for e in src
                          if isinstance(e, dict) and str(e.get("criterion") or "") == criterion])
    named, named_rej = _pick(_cur), _pick(_rej)
    out = {"criterion_in_full": named or None}
    if named_rej:
        out["criterion_in_full_refused_report"] = named_rej
    # …AND IT ANSWERS FOR THE DELIVERY, because the bound's own marker points here for it: a
    # shortened `delivered` says to ask for it by name, and that returned nothing at all with a
    # note reading "the names on this node are none" — the product sending an agent into a dead end
    # down its own instruction. It is checked AFTER the criteria, so a node that really has a
    # criterion called `delivered` still reaches its entry; an earlier version returned first and
    # made that criterion unreachable by name, with nothing saying so.
    if not named and not named_rej and criterion == "delivered":
        if (_report := engine.deliver_result(TaskId(task_id))) is not None:
            return {"criterion_in_full": [{"criterion": "delivered", "delivered": _report}]}
    if not named and not named_rej:
        _all = [str(e.get("criterion")) for src in (_cur, _rej) for e in src if isinstance(e, dict)]
        # …AND THE MISS-NOTE IS BOUNDED LIKE EVERYTHING ELSE. It lists every name on the node, so a
        # TYPO on a 300-criterion node answered with a quarter-megabyte — and it sits under the
        # `criterion_in_full` prefix, which the budget deliberately does not weigh, so nothing
        # downstream would have caught it (fourth outside review, 2026-09-23).
        _names = list(dict.fromkeys(_all))
        _shown, _room = [], _MARKER_CHARS
        for _n in _names:                     # by CHARACTERS: a cap on the COUNT of
            if _room - len(_n) < 0:           # names bounds nothing, names being free text
                break
            _room -= len(_n) + 2
            _shown.append(_n)
        out["criterion_in_full_note"] = (
            f"neither the recorded verdict nor any refused report carries an entry for "
            f"{criterion!r} — the names on this node are " + (", ".join(_shown) or "none")
            + (f" … and {len(_names) - len(_shown)} more" if len(_names) > len(_shown) else ""))
    return out


#: The floors the whole-response shrink will not go below, and the guard on its own loop. A string
#: shorter than this carries no bulk worth taking; a list this short is already a summary.
_SHRINK_STR_FLOOR, _SHRINK_LIST_FLOOR, _SHRINK_PASSES = 300, 8, 200
#: …and how much a MARKER may spend saying what gave way. A marker that grows with the
#: node is the thing it is reporting on.
_MARKER_CHARS = 1200


def _reducible(node, found: list, skip_top=(), skip_ids=frozenset()) -> None:
    """Every leaf of the response that could give way — a long string or a long list, AT ANY DEPTH.

    This is the part three rounds of repair kept getting wrong. Each round bounded the fields it had
    thought of, and each round the bulk arrived through one it had not: `observed_anyway`,
    `delivered`, then `why_it_is_not_a_verdict`. The round after that replaced the enumeration with
    an EXEMPTION list plus a scan of top-level strings — the same enumeration inverted, and it
    missed every list (`failed_criteria`, 441 KB measured), every string nested inside `overruled` /
    `refused_report`, and everything named on the exemption list (`validator`, 200 KB).
    So nothing here knows a field name. It walks the structure it is handed.
    """
    if isinstance(node, dict):
        for k, v in node.items():
            if k in skip_top:
                continue
            if isinstance(v, str) and len(v) > _SHRINK_STR_FLOOR:
                found.append((len(v), node, k, "str"))
            elif isinstance(v, list):
                if id(v) in skip_ids:
                    continue                  # already folded to bare names — not prose
                if len(v) > _SHRINK_LIST_FLOOR:
                    found.append((len(json.dumps(v, default=str)), node, k, "list"))
                _reducible(v, found, skip_ids=skip_ids)
            elif isinstance(v, dict):
                _reducible(v, found, skip_ids=skip_ids)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            if isinstance(v, str) and len(v) > _SHRINK_STR_FLOOR:
                found.append((len(v), node, i, "str"))
            elif isinstance(v, (dict, list)):
                _reducible(v, found, skip_ids=skip_ids)


def _reduce_one(container, key, kind: str) -> bool:
    """Halve one leaf, saying so in its place. False = it could not be made strictly smaller.

    The strictness is the termination proof. A previous version shortened to `max(400, n // 4)` and
    appended a ~130-character marker, so a 400-character floor produced a 530-character value that
    was eligible again on the next pass and became 530 again — a fixed point ABOVE the floor, and
    an infinite loop on the door an agent calls to ask why a validation carried no verdict. Every
    reduction here is checked to have actually shrunk, and the caller stops when one does not.
    """
    cur = container[key]
    if kind == "str":
        target = max(_SHRINK_STR_FLOOR // 2, len(cur) // 2)
        shorter = cur[:target] + f"… [{len(cur) - target} more characters, shortened to fit the read]"
        if len(shorter) >= len(cur):
            return False
        container[key] = shorter
        return True
    n = max(1, len(cur) // 2)
    if n >= len(cur) - 1:
        return False
    container[key] = cur[:n] + [f"… {len(cur) - n} more, dropped to fit the read"]
    return True


def _fold_the_detail(out: dict, task_id: str, budget: int, weigh) -> set:
    """Per-criterion DETAIL folds to the criterion NAMES — the meaningful reduction, done first.

    The names are what tell a reader which entry to ask for, so this gives up the evidence and
    keeps the index. It runs only as far as it is needed: folding all four records unconditionally
    let one oversized field elsewhere destroy every criterion's evidence to make room for itself.

    Returns the ids of the lists it folded, so the blind pass behind it leaves them alone — those
    are bare names now, not prose, and halving them would strand the very route this writes.
    """
    folded_detail, folded_lists = [], set()
    for label, holder, key in (("per_criterion", out, "per_criterion"),
                               ("overruled", out.get("overruled") or {}, "per_criterion"),
                               ("closed_on", out.get("closed_on") or {}, "per_criterion"),
                               ("refused_report", out.get("refused_report") or {}, "observed_anyway")):
        if weigh() <= budget:
            break
        src = holder.get(key)
        if isinstance(src, list) and src:
            names = [str(e.get("criterion")) for e in src if isinstance(e, dict)]
            holder[key] = [{"criterion": n, "folded": True} for n in names]
            folded_lists.add(id(holder[key]))
            folded_detail.append(f"{label} ({len(names)})")
    if folded_detail:
        out["folded_to_fit"] = (
            f"this node's record is larger than one read can carry, so the per-criterion DETAIL of "
            f"{', '.join(folded_detail)} was replaced by the criterion NAMES — their verdicts, "
            f"evidence and probes are not in this response. Read them one at a time with "
            f"`get_verdict(task_id={task_id}, criterion=<name>)`, which is never folded.")
    return folded_lists


def _bound_the_read(out: dict, task_id: str, trimmed: list, keep: int) -> None:
    """Say where prose gave way, and bring the WHOLE response under budget whatever shape it is in.

    Separate from building the record because it is a different operation ON the finished record:
    it has to run last, when every branch that could add bulk has added it. And it may not be a
    list of fields — a per-FIELD bound is not a bound on the response, and every round that named
    the fields leaked through one it had not named.
    """
    # THE MARKER IS BUILT FIRST, BECAUSE IT IS PART OF WHAT THE READ COSTS. It was written after
    # the budget block, and it joins one label PER CRITERION NAME — uncapped in count and in name
    # length — so the measurement never saw the field that grew fastest with the node. Measured on
    # a 200-criterion node with long names: 417 KB out, of which 401 KB was the marker saying the
    # prose had been shortened to fit. A bound enforced on a measurement that excludes its own
    # output is not a bound (sixth outside review, 2026-09-23).
    if trimmed:
        _labels = ", ".join(dict.fromkeys(trimmed))
        out["shortened"] = (
            f"prose was shortened to fit this read (config.VERDICT_FIELD_CHARS): "
            + (_labels if len(_labels) <= _MARKER_CHARS else
               _labels[:_MARKER_CHARS] + f"… and {len(trimmed)} entries in all")
            + f". For one criterion in full: `get_verdict(task_id={task_id}, criterion=<name>)`.")
    if keep <= 0:
        return
    budget = keep * VERDICT_RESPONSE_MULTIPLE
    # …MEASURED WITHOUT THE DRILL-DOWN. `criterion=` is the caller asking for one entry WHOLE,
    # knowing it is long; counting it against the budget would fold everything else as the price of
    # the question, which is the opposite of what the drill-down is for. Everything else counts,
    # including the markers this function writes.
    protect = tuple(k for k in out if isinstance(k, str) and k.startswith("criterion_in_full"))
    weigh = (lambda: len(json.dumps({k: v for k, v in out.items() if k not in protect},
                                    default=str)))
    if weigh() <= budget:
        return
    folded_lists = _fold_the_detail(out, task_id, budget, weigh)
    # …AND THEN THE GUARANTEE, which knows no field names at all — but does know that a list it has
    # already folded to bare names is not prose. The shrink used to halve that list too, so a
    # 200-criterion node came back carrying 8 names while `folded_to_fit` told the reader to ask
    # for the rest BY THOSE NAMES, which were nowhere in the response. That is the ⊥ case
    # `_trim_per_criterion` refuses in as many words — a criterion missing from the list reads
    # exactly like one nobody validated — reintroduced by the pass standing behind it.
    gave_way, last = [], None
    for _ in range(_SHRINK_PASSES):
        size = weigh()
        if size <= budget or (last is not None and size >= last):
            break                             # under budget, or making no progress — never spin
        last = size
        found: list = []
        _reducible(out, found, skip_top=protect, skip_ids=folded_lists)
        if not found:
            break                             # nothing left that may give way
        found.sort(key=lambda f: -f[0])
        _size, container, key, kind = found[0]
        if not _reduce_one(container, key, kind):
            break
        gave_way.append(str(key))
    if gave_way:
        out["over_budget"] = (
            f"this read was still larger than one response can carry, so "
            f"{', '.join(dict.fromkeys(gave_way))} gave way too — each says IN PLACE what was "
            f"dropped, so read those markers rather than the values alone.")
    # …AND IF IT IS STILL OVER, SAY SO, MEASURED WHOLE. A response that goes out over budget while
    # its own markers read "replaced so it fits" tells the reader it fits when it does not, which
    # is the invisible-truncation defect wearing a different hat. The number is the WHOLE response,
    # drill-down included: reporting `weigh()` here understated what the caller actually receives.
    _final = len(json.dumps(out, default=str))
    if weigh() > budget:
        # "AT LEAST", because this sentence is itself part of what the caller receives and cannot
        # count itself. The exact form understated the response by its own length, which is the
        # same species of claim as the marker that says a read fits when it does not.
        out["still_over_budget"] = (
            f"even after that, this read is at least {_final} bytes against a {budget}-byte "
            f"budget: what is left is structure rather than prose. Read one criterion at a time "
            f"(`get_verdict(task_id={task_id}, criterion=<name>)`).")


def _lift_of_bottom(engine: Engine, t, refused) -> Optional[str]:
    """The one move that lifts a ⊥: the first its record offers (`undecided_lifts`); a delivery no report reached, a
    run of the validator; a node never delivered, none."""
    if refused:
        first = engine.undecided_lifts(t.id)[0]
        return move_call(first.verb, task_id=str(t.id), **({"signal": first.signal} if first.signal else {}))
    return move_call("validate_result", task_id=str(t.id)) if t.state == State.VALIDATING else None


def _beside_the_record(engine: Engine, task_id: str) -> dict:
    """At a node whose issuer appointed its checker: who it is, and the records standing beside its verdict of record —
    others', never read as the verdict (`validation.of_record`). {} elsewhere."""
    if not (who := engine.appointee(TaskId(task_id))):
        return {}
    others = [{k: r.get(k) for k in ("validator", "verdict", "failed_criteria", "by_hand", "ts")}
              for r in engine.others_records(TaskId(task_id))]
    whom = {"validator": "the instrument", "self": "its issuer himself"}.get(who, who)
    return {"checker": who, **({"others": others, "others_note": (
        f"records by others than {whom}, whom its issuer appointed to check it: they stand beside its record and do not "
        f"stand for it")} if others else {})}


@one_read
def get_verdict(engine: Engine, task_id: str, criterion: str = "", _trim: bool = True) -> dict:
    """The stored EXECUTION verdict on a node — the validator's LAST report, read back in full:
    PASS/FAIL, `failed_criteria`, and per criterion the probe that was run, what it printed and the
    behaviours it was labelled with. Free (no LLM). This is the counterpart of `get_review` (which
    reads the Level-2 verdict on the PLAN, not on the work).

    Written because the issuer had no way to READ what the validator said: `validate_result` returns its
    report once, to whoever called it, and a person coming back later — or a second agent, or anyone
    signing PASS/FAIL on the node — had the verdict in the database and no verb to reach it, so they
    were left signing on a summary. `verdict: null` = never validated. `undecidable` names the
    criteria whose declared behaviours were never observed — the INSTRUMENT's gaps, not failures of
    the work, and the reason a report can carry no PASS while refuting nothing (§2.3: ⊥ is not a
    verdict).

    The read is BOUNDED (config.VERDICT_FIELD_CHARS): every criterion comes back, while narrated
    evidence, captured probe output and the delivery text are shortened where they are long,
    `shortened` naming which. `criterion=<name>` returns that one entry whole, from the recorded
    verdict AND from a refused report. A rich contract's full record ran past the agent door's own
    cap and the caller got NOTHING — measured on the delegated cell of 2026-09-22, where the agent
    asked this verb why three validations carried no verdict and escalated blind.

    (The bound is not a caller's option. It was spelled `trim` for one round, which put it on the
    agent door's own menu — so the read that exists to keep a response inside the client's cap
    advertised, in its own description, the argument for exceeding it. Underscore-prefixed
    parameters are transport-internal and filtered from every tool surface; the HTTP door serving
    the human page passes `_trim=False`, because a browser has no cap and that panel shows evidence
    in full BY DESIGN — a 300-character cut there was removed by name.)"""
    t = engine.graph.get_task(TaskId(task_id))
    if t is None:
        return {"error": f"unknown task {task_id}"}
    rec = engine.get_exec_verdict(TaskId(task_id))
    _prov = verdict_provenance(engine, TaskId(task_id))
    # 0 = no bound. One spelling of "is this read bounded", used by every branch below.
    _keep = VERDICT_FIELD_CHARS if _trim else 0
    _per_criterion, _trimmed = _trim_per_criterion((rec or {}).get("per_criterion") or [], _keep)
    out = {"task_id": task_id, "state": t.state.name,
           "verdict": (rec or {}).get("verdict"),
           "validator": (rec or {}).get("validator"),   # the ROLE that validated, when one was registered
           # WHAT KIND OF PARTY IT WAS. A record a person asserted at a door where identity is
           # self-declared read back exactly like an instrument's report, so nothing downstream could
           # tell "a validator ran the work" from "someone typed a name" (measured on the CLI door
           # 2026-09-02). The gate cannot close that — FM-3's false PASS is guarded by no structural
           # CHECK (§15.7) — but the record must not present it as more than it is.
           "by_hand": bool((rec or {}).get("by_hand")),
           # THREE KINDS, not two. The middle one — an internal node's own executor stamping its
           # DELIVER (§10.3) — was being reported as an instrument's work while the evidence line
           # beside it read SELF-REPORTED (MCP door, 2026-09-02). The engine owns the distinction,
           # because the dispatcher already had to make exactly it to stop reusing a self-report as
           # an independent verdict.
           "provenance": _prov,
           # …AND THE PRODUCT'S OWN VERB IS NOT "A LABEL SOMEBODY CHOSE". `validate_result` records
           # under that name when no role was passed, and the unregistered caveat was appended to
           # it — telling an integrator that the instrument the product had just run for them was
           # a name of unestablished provenance (HTTP door, wave 27, 2026-09-06). The caveat is for
           # a name a CALLER supplied that no roster carries.
           "independence": (_INDEPENDENCE[_prov]
                            + (_UNREGISTERED
                               if _prov == "instrument"
                               and str((rec or {}).get("validator") or "") != "validate_result"
                               and str((rec or {}).get("validator") or "")
                               not in engine.graph.authorized_validators else "")),
           "validator_model": (rec or {}).get("validator_model"),
           "failed_criteria": (rec or {}).get("failed_criteria") or [],
           "undecidable": [p.get("criterion") for p in ((rec or {}).get("per_criterion") or [])
                           if p.get("verdict") == "undecidable"],
           "per_criterion": _per_criterion,
           # …and WHERE it was validated, so a probe that no longer reproduces is diagnosable rather
           # than mysterious (a rename after the verdict made every stored command unreplayable).
           "workdir": (rec or {}).get("workdir") or "",
           "ts": (rec or {}).get("ts"), **_beside_the_record(engine, task_id)}
    # …AND WHICH PARTS' CHECKS IT NO LONGER RUNS: a PASS read without them reads as wide as one that re-ran all
    if lifted := engine.checks_no_longer_run(TaskId(task_id)):
        out["checks_no_longer_run"] = lifted
    # …AND WHICH PARTS IT PASSED OVER SHOWN FAILING: its issuer's departure from AND, the split's denial its decomposer
    # reads ({criterion: [parts]}, §11.2 PASS)
    if (rec or {}).get("verdict") == Verdict.PASS and (denied := rec.get("parts_not_shown_holding")):
        out["split_denied"] = denied
    if criterion:
        out.update(_criterion_in_full(engine, task_id, rec, criterion))
    # …AND SAY IT WHEN THE STATE AND THE RECORD DISAGREE. A node can stand at PASS while this very
    # record says FAIL: the signature landed before the instrument's verdict did, and the FSM
    # correctly refused that verdict on a node already terminal. Both facts were readable — the state
    # here, the verdict beside it — and nothing put them together, so `status` printed DONE for good
    # (CLI door, 2026-09-02). The engine owns the predicate; q_V has always counted exactly this.
    # …AND WHAT IT ACTUALLY CLOSED ON, when a later record has landed on top. Without this the
    # surface that answers "did anything close without proof" is the one surface that can be
    # rewritten after the close, in the closer's favour (HTTP door, 2026-09-02).
    # …AND A CONTRADICTION INSIDE THE VALIDATION WINDOW, which the read simply did not carry. A second
    # verdict on one delivery replaces the first; when the two DISAGREE, the reader is being handed
    # one half of a disagreement and no sign that there was one (CLI door, wave 24, 2026-09-04: a
    # hand-asserted PASS replaced an instrument's FAIL and every summary surface showed an earned
    # green). Overruling is legitimate — the verdict is the issuer's act (§10.2) — and it is not
    # allowed to be invisible.
    if (_over := engine.overruled_verdict(TaskId(task_id))):
        out["overruled"] = {
            "verdict": _over.get("verdict"), "validator": _over.get("validator"),
            "by_hand": bool(_over.get("by_hand")), "ts": _over.get("ts"),
            "failed_criteria": _over.get("failed_criteria") or [],
            "per_criterion": _trim_into(_over.get("per_criterion") or [], _keep, _trimmed,
                                       "overruled")}
        out["overruled_note"] = (
            f"a {_over.get('verdict')} on THIS delivery by {_over.get('validator')!r} was replaced "
            f"by the record above. Two parties validated one delivery and disagreed; the standing "
            f"verdict is the later one, and this is the one it displaced — weigh both. "
            + ("The displaced verdict came from an INSTRUMENT that ran the criteria; the one "
               "standing over it was asserted by hand, which the engine cannot check for "
               "independence (§15.7)."
               if not _over.get("by_hand") and bool((rec or {}).get("by_hand")) else ""))
    if (_closed_on := engine.closing_verdict(TaskId(task_id))):
        out["closed_on"] = {
            "verdict": _closed_on.get("verdict"), "validator": _closed_on.get("validator"),
            "by_hand": bool(_closed_on.get("by_hand")), "ts": _closed_on.get("ts"),
            "per_criterion": _trim_into(_closed_on.get("per_criterion") or [], _keep, _trimmed,
                                       "closed_on"),
            "note": (f"THIS is the record {task_id} closed on. The verdict above arrived AFTER it "
                     f"and did not close anything — a later record is evidence about the same "
                     f"delivery, never a replacement for the one that was acted on."),
        }
    if (how_closed(engine, TaskId(task_id)) or {}).get("refuted"):    # this node's own: the list walks every node
        out["contradicts_state"] = (
            f"{task_id} is {t.state.name} at PASS, and the verdict above — its CURRENT one — is "
            f"FAIL. The state is showing a signature that landed before this verdict did. This is "
            f"not a green node: " + recovery_said(engine, refuted_reading(engine, [task_id])[0]) + f". {WITHHOLDS}.")
    # A verdict belongs to the delivery it validated. A node that has since been reworked or revised
    # carries a record about an EARLIER artifact, and read as current it is exactly the stale
    # evidence this system exists to refuse.
    # WHICH delivery a record validated, and whether that is the one standing now, is the ENGINE's
    # rule (`current_exec_verdict`) — the frontier asks the same question, and two spellings of it
    # would answer differently the first time either moved.
    gen = engine.VERDICT_GENERATION
    _current = engine.current_exec_verdict(TaskId(task_id)) is not None
    if rec is not None:
        # …AND SAY IT WHEN IT IS CURRENT. Only staleness was ever announced, so "no `stale` field"
        # had to be read as "current" — an absence standing for an assertion, which a reader has to
        # know the convention to decode (measured on the agent door 2026-08-21: "the record doesn't
        # assert it"). The generation it validated is what makes it checkable.
        out["current"] = _current
        out["validated_generation"] = {k: rec.get(k, 0) for k in gen}
        out["node_generation"] = {k: getattr(t, k, 0) for k in gen}
        if not _current:
            # The GENERATION, not the iteration alone: a REOPEN moves `reopens` and a revision moves
            # `revisions`, and neither touches the iteration — so a verdict from before a reopen read
            # as current. Measured 2026-08-20: after a reopen and a fresh delivery, the previous
            # delivery's PASS came back with no mark on it at all.
            out["stale"] = ("this verdict validated an EARLIER delivery — recorded at "
                            + ", ".join(f"{k} {rec.get(k, 0)}" for k in gen)
                            + "; the node now stands at "
                            + ", ".join(f"{k} {getattr(t, k, 0)}" for k in gen)
                            + ". Re-validate before signing on it.")
    if rec is None:
        # …AND "NOT VALIDATED" IS THE WRONG WORD WHEN A REPORT WAS REFUSED. A validator ran, reported,
        # and the engine refused the report as ⊥ (§2.3) — which is a different situation from
        # nobody having looked, and it is the one that needs a decision. The note said the node had
        # not been validated while the refused report sat further down the same object, and a
        # tester polled for fifteen minutes before scrolling into it (agent door, 2026-09-02).
        _ref = engine.rejected_report(TaskId(task_id))
        out.update({"lift": lift} if (lift := _lift_of_bottom(engine, t, _ref)) else {})
        out["note"] = (
            (f"a validator DID report on {task_id} and the engine REFUSED the report as ⊥ — "
             f"{engine.refusals_on_this_delivery(TaskId(task_id))} time(s) on this delivery; see `refused_report` below for what it "
             f"managed to observe. This is not a verdict and never becomes one: "
             + f"its delivery is {engine.undecided_said(TaskId(task_id))} — "
               f"{engine.undecided_moves(TaskId(task_id))}.")
            if _ref else
            (f"no execution verdict recorded for {task_id} — it has not been validated "
             f"(state {t.state.name}). `get_review` reads the verdict on its PLAN."))
        # …AND WHETHER ANYTHING IS STILL COMING. This is the surface the DELIVER reply names ("wait
        # for it — `get_verdict` reads the result"), and it was the one surface that did not know the
        # automatic path had died: an ordinary user polled it every twenty seconds for four minutes
        # while the log had already written "no automatic verdict will arrive", and said plainly that
        # this was where they would have given up (wave 25, 2026-09-05 — asked for as the single
        # change that would have helped them most). The dispatcher parks such a node deliberately;
        # what was missing is that the parking reached the reader.
        if str(task_id) in engine.parking.parked_validations():
            out["automatic_validation"] = "gave up"
            out["note"] += (" AUTOMATIC VALIDATION HAS GIVEN UP on this node: the instrument was run "
                            "and could not produce a verdict, so nothing further will arrive by "
                            "itself (⊥ is not pass, §2.3 — the issuer decides): "
                            f"{engine.undecided_moves(TaskId(task_id))}. Waiting is the one thing "
                            "that will not work.")
    _what_there_is_to_decide_with(engine, task_id, out, _trimmed, _keep)
    _bound_the_read(out, task_id, _trimmed, _keep)
    return {**out, **({"say": theirs} if out.get("verdict") and out["state"] == "VALIDATING"
                      and (theirs := engine.persons_verdict(TaskId(task_id), lines=False)) else {})}


def dispute_finding(engine: Engine, task_id: str, criterion: Union[str, list], why: str, agent: str = "",
                    rests_on: Optional[list] = None, kind: Optional[str] = None, decided_by: Optional[list] = None,
                    cites: Optional[str] = None, draft: bool = False) -> dict:
    """Record why ONE Level-2 finding is wrong — the alternative to fixing the plan (which does not
    discharge a finding: `review_decomposition` must speak again). Execution is
    gated on every finding of the CURRENT review being discharged: either the plan changes (and
    the review is re-run) or the finding is disputed HERE, in writing; a dispute stands over later
    reviews while its finding recurs. The checker is an
    a-priori approximation (§9.9) and can be wrong; what the system refuses is skipping it
    silently. `criterion` = the flagged parent criterion exactly as `get_review` names it (a
    conflict is disputed as "conflict: <a>, <b>", and an obligation the sufficiency check named as
    "undecided: <the obligation, in its own words>"); `why` = the reason the entailment does hold.
    `get_review` hands back the exact strings that are open, under `dispute_keys` — copy one.
    The dispute lives in that review record only — a fresh review requires a fresh dispute.

    `criterion` also takes a LIST when one reason answers several findings — a checker that names one
    obligation in three wordings costs three calls otherwise, and a caller who has written the reason
    once should not write it three times (measured on two doors, 2026-09-02). Each is recorded
    separately, with the same reason, and the reply names what is still open.

    A review that could not be had — the checker refused, raised or unreadable — names no finding: it is run again, or
    answered under the key "no verdict", your reason beside its cause: EXPLORE, contact decides (§9.9). Nothing stands in
    for a review that can be had. Only whoever decomposes the node, or issues the goal, answers — or his person (§9.7).

    An answer to an obligation of the node's goal rests on every criterion its finding was decided over, one to a part's
    on that part's own: a rewrite of any reopens it. `rests_on` narrows it to the children your reason rests on — each by
    its id or the last segment of it, naming one child —, and it then stands while those children do with their criteria
    unchanged; a `decided_by` one rests on the criteria it names, and takes no `rests_on`. A `not_demanded`
    one is the person's judgment of the text its obligation was read from — the node's goal and scope; for a part's,
    the part's goal and scope with his words above the split — and takes no `rests_on`: it stands while that text does,
    over any rewrite of the criteria, a re-split, his words that only add, and goes with it rewritten or where his new
    words are read to state it; the finding then says why (`answers_lapsed`).

    An UNDECIDED obligation (`undecided: …`) is answered by its `kind` (§9.7): `decided_by` with `decided_by=[criteria]`
    — a claim, discharging nothing: the next review runs the falsifier of each of its clauses through those criteria,
    and it closes where every one fails (naming again only criteria that review found to pass, it is your judgment held
    against it, listed for the issuer above) —; or `not_demanded` with `cites`: the words that show the goal does not
    demand it — checked where they are the person's words or the text above you, argued where only your own.

    It answers the review of the node as it stands, whatever act is held on it; `draft=true` answers that act's own
    review (`review_decomposition(draft=true)`)."""
    with engine.drafts.read(task_id, draft):
        return _disputed(engine, task_id, criterion, why, agent, rests_on, kind, decided_by, cites)


def _disputed(engine: Engine, task_id: str, criterion, why: str, agent, rests_on, kind, decided_by, cites) -> dict:
    """The answers `dispute_finding` records, on the review read here (`Drafts.read`)."""
    # A DISPUTE THAT SAYS NOTHING DISCHARGES NOTHING. The Level-2 gate is the product's headline
    # feature and it cost one word per finding to defeat: BOTH stranger doors, independently, opened
    # it with "nah" and "nah, its fine" — eight substantive findings on one, three on the other — and
    # both testers named this verb and asked for the rule `record_verdict` already applies. The
    # checker is an approximation and may be wrong (§9.9); what discharges it is a REASON, and
    # "this is fine, trust me" is the conclusion restated, not a reason for it.
    if _is_pure_assent(why):
        return {"refused": True,
                "error": f"a dispute needs to say WHY the entailment holds — what you wrote "
                         f"({str(why).strip()!r}) restates the conclusion rather than giving a "
                         f"reason for it. Name the criterion or the accepted risk that already "
                         f"decides the obligation, or the reading of the plan the checker missed. "
                         f"The other way is to fix the plan, which needs no argument at all — and "
                         f"takes two steps: the fix discharges nothing by itself, so "
                         f"`review_decomposition` has to speak again before execution is admitted."}
    # …AND A FLOOR ON HOW MUCH IS SAID AT ALL, which the rule above cannot supply. The vocabulary
    # test catches a sentence that only restates the conclusion; it has nothing to say about two
    # characters of noise. Three doors bisected this to the same pair — `"no"` refused, `"xy"`
    # accepted, both two characters — and one of them discharged thirteen findings, including three
    # proofs that a contract was jointly unsatisfiable, with about sixty characters of `"Blue
    # kettle."` and `"zz"` (waves 23–25).
    # Three CONTENT words, deliberately low: the shortest honest dispute in this repository's own
    # suite is "uncertainty is about wording, not entailment", which has exactly three, and a rule
    # that refuses honest work is worse than the hole it closes — measured here on 2026-09-04, when a
    # stricter version of this floor was built, run against the suite, and reverted within a minute.
    # This is a floor on FORM. Filler prose of the right length still passes, and saying otherwise
    # would be the same overclaim the old message made.
    _content = content_words(why)
    if len(_content) < 3:
        return {"refused": True, "words_that_carried_meaning": sorted(_content),
                "error": (f"a dispute has to say something: what you wrote carries "
                          f"{len(_content)} word(s) that are not assent, negation or a restatement "
                          f"of the finding. The checker is an approximation and can be wrong "
                          f"(§9.9) — say WHICH criterion or child already carries the obligation, "
                          f"or which reading of the plan it missed. Fixing the plan discharges a "
                          f"finding with no argument at all.")}
    _keys = [str(c) for c in criterion] if isinstance(criterion, (list, tuple)) else [str(criterion)]
    _how = lambda k: "BY EXPLORE (contact decides)" if k == NO_VERDICT else "BY ARGUMENT"
    if len(_keys) == 1:      # the single-key contract is unchanged: it raises, and the door wraps it
        _out = engine.dispute_review_finding(TaskId(task_id), _keys[0], why, AgentId(agent or caller_id()), rests_on,
                                             kind, decided_by, cites)
        if _out.get("claimed"):
            return _out
        engine.emit_info("dispute", f"{task_id}: Level-2 finding {_keys[0]!r} DISCHARGED {_how(_keys[0])} "
                                    f"by {caller_id()} — the plan did not change. Reason: {why}")
        return _out
    out: dict = {}
    for _k in _keys:
        try:
            out = engine.dispute_review_finding(TaskId(task_id), _k, why, AgentId(agent or caller_id()), rests_on,
                                                kind, decided_by, cites)
            if out.get("claimed"):
                continue
            engine.emit_info("dispute", f"{task_id}: Level-2 finding {_k!r} DISCHARGED {_how(_k)} "
                                        f"by {caller_id()} — the plan did not change. "
                                        f"Reason: {why}")
        except ValueError as ex:
            # In a BATCH the refusal is data, not an exception: the caller needs to know which keys
            # were recorded before it, and a raise carries neither.
            out = {"refused": True, "error": str(ex)}
        if isinstance(out, dict) and (out.get("error") or out.get("refused")):
            # …AND STOP AT THE FIRST ONE THAT DOES NOT LAND. A key that names no open finding is the
            # caller's mistake about THIS review, and disputing the rest under the same reason would
            # bury it: the answer says which key failed and which ones were recorded before it.
            out = dict(out)
            out["disputed_before_this"] = _keys[:_keys.index(_k)]
            return out
    if len(_keys) > 1 and isinstance(out, dict):
        out["disputed"] = _keys
    return out


def project(engine: Engine, task_id: str) -> dict:
    """The read-only projection you REASON over before authoring/validating: goal + subtasks + criteria
    + coverage + seams (Dep) + ACCEPTED_RISKS + already-run structural checks.

    Answers `{task_id, markdown}` — the text is under `markdown`. It used to be a BARE STRING, the
    only verb in the registry that answered one, so a client written against any other verb crashed
    on it (`d.get('markdown')` on a `str`; HTTP door, wave 27, 2026-09-06). Nothing is published yet,
    so the shape is fixed now rather than kept for compatibility with nobody. The node's own read beside it
    (`get_task`): the agents' door answers the node and each of its parts in a line, the markdown by `get_task`'s
    sections."""
    node = get_task(engine, task_id)
    return {**({k: v for k, v in node.items() if k in ("name", "state", "assignee", "turn", "criteria", "verdicts",
                                                       "parts")} if "error" not in node else {}),
            "task_id": str(task_id), "markdown": engine.project(TaskId(task_id))}


def get_checks(engine: Engine, task_id: str) -> list[dict]:
    """(Per-node detail — `list_holes` covers the whole graph at once.) The L0/L1 structural checks (compiler-style: coverage / DAG / anti-mock / sufficiency …)."""
    # `verdict` says the three states apart in one word, because `passed: true, skipped: true` reads
    # as green in a list of ten rows and the skip is the FAIL-OPEN direction. Measured 2026-08-21: a
    # driving agent took a skipped check for a satisfied one and covered for it by hand.
    # `passed` is NULL on a skipped check, not true. Both fields were present with disagreeing
    # implications — `verdict: "skipped"` beside `passed: true` — and a reader keying off the older
    # field counts a check that evaluated nothing as one that was satisfied. That is the fail-OPEN
    # direction, and it is the one this pair must not get wrong.
    # …AND "TRUE OVER NOTHING" IS A THIRD ANSWER. A check whose subject set is empty — no Dep edges
    # to order, no risk components to carry — is a conjunction over ∅: it passes vacuously, and a
    # reader counting green ticks reads it as "the dependencies were checked". Same word at both
    # doors (`met_vacuously`), because the pair `verdict`/`passed` disagreeing is the defect this
    # row was built to close in the first place.
    return [{"check": c.check_name,
             "verdict": ("skipped" if c.skipped
                         else "met_vacuously" if (c.vacuous and c.passed)
                         else "met" if c.passed else "unmet"),
             "passed": None if c.skipped else c.passed,
             "vacuous": bool(c.vacuous) and not c.skipped and bool(c.passed),
             "details": c.details, "skipped": c.skipped}
            for c in engine.get_checks(TaskId(task_id))]


def _self_check_verdict(raw) -> Optional[Verdict]:
    """The executor's own verdict from the DELIVER packet — PASS or FAIL, and nothing else.

    A caller told to "carry `self_validation` in the DELIVER packet" sent their whole self-check
    REPORT there: seven criteria with captured stdout. The field took it, the lookup raised, the
    value became None, the delivery was accepted — and their PASS was refused afterwards for
    carrying no self-check, by the same engine whose message had recommended the field (measured on
    the agent door 2026-08-21). A field that cannot hold what you gave it must say so at the door.
    The evidence belongs in `result`, which is what the validator and the record read."""
    if raw is None or raw == "":
        return None
    if (v := verdict_word(raw)) is not None:
        return v
    raise ValueError(
        f"self_validation is your own VERDICT on this delivery — \"PASS\" or \"FAIL\" (§11.2), not a "
        f"report: got {str(raw)[:60]!r}. What you checked and what it printed goes in `result`, per "
        f"criterion; the word here is what you conclude from it.")


def _coverage_lost_by(engine: Engine, task_id: str) -> Optional[dict]:
    """Which of the PARENT's criteria this node alone was carrying, now that it leaves the split — None where each is
    still carried by another child of it.

    A cancelled child takes its `covers` with it, and the parent's plan quietly becomes a different
    plan: with the last child gone the node reads as a leaf again, so the coverage checks stop
    applying and `list_holes` is empty — structurally correct and, said that way, indistinguishable
    from "nothing changed". Whoever cancelled is the one who has to decide what now carries those
    criteria (walked by hand 2026-08-21).

    Read off the split as it stands without it: its active children, a DONE one included, less any on its own way out.
    Off this node's mappings alone, cancelling one of nine children mapped to a criterion answered that the criterion
    was uncovered (2026-12-10)."""
    parent = engine.graph.get_parent(TaskId(task_id))
    if parent is None:
        return None
    left = {str(c.id) for c in engine.graph.get_active_children(parent.id)
            if str(c.id) != str(task_id) and c.state != State.CANCELLING}
    mapped = {(m.criterion_name, str(m.child_id)) for m in parent.criterion_mappings}
    lost = sorted(c.name for c in parent.spec.criteria
                  if (c.name, str(task_id)) in mapped and not any((c.name, k) in mapped for k in left))
    if not lost:
        return None
    return {"parent_id": str(parent.id), "criteria_it_carried": lost,
            "children_left": sorted(left),
            "what_now": (f"nothing carries {lost} any more — decompose '{parent.id}' again, or execute it "
                         f"directly (with no children it is a leaf, and its criteria are its own work)" if not left else
                         f"{lost} lost the child that covered them — map another child "
                         f"(`map_criterion`) or add one")}


log = logging.getLogger(__name__)


def answering(fn):
    """A verb ANSWERS; it does not raise into a door.

    The three doors are generated from this registry, so an exception is not a polite failure: over
    HTTP it is a 500 with an empty body, over MCP a protocol error, over the CLI a traceback printed
    at a person — and the careful message the engine raised (`predictability 'HIGH' is not one of the
    three STD-2 categories …`) is lost in every one of them. Measured 2026-08-20: `create_task` with
    a string spec and a wrong `predictability` both arrived as bare failures, and a sweep over the
    whole registry then found eleven more verbs that raise on ordinary wrong input.

    The refusals the engine states — ValueError/KeyError/TypeError — become `{error: …}`, which every
    door already knows how to carry. Anything else is still answered rather than thrown, and marked
    `unexpected: true`: a defect in here must be visible as a defect, not disguised as a refusal.
    """
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def _call(*a, **kw):
        # The SHAPE of the call is checked outside the guard on purpose: a missing or unknown
        # argument is not a refusal by the verb, it is a call that never happened, and each door
        # already answers it in its own terms (the HTTP door names the parameter and lists the rest;
        # the CLI names the typo). Swallowing those into `{error: …}` took that away.
        sig.bind(*a, **kw)
        try:
            return fn(*a, **kw)
        except DraftUnreviewed as ex:        # …an act held for its draft's review: the lifts named, as data
            return held_for_its_review(sig.bind(*a, **kw).arguments["engine"], ex)
        except (ValueError, KeyError, TypeError) as ex:
            msg = str(ex) or f"{type(ex).__name__} with no message"
            # `refused` marks THIS path — the verb could not act at all. A verb's own `{error: …}`
            # is a different thing: `signal` reporting `accepted: false` DID interact with the FSM
            # and is a successful call with a negative outcome. The HTTP door reads the marker to
            # choose its status code, which is why it is here rather than guessed from the shape.
            # A KeyError from INSIDE a verb means the caller's payload is missing a key the verb
            # needs — not that it passed an unknown one. The old wording said "unknown key
            # 'task_id'" to someone who had never written `task_id`, and they reverse-engineered
            # three payload shapes by feeding wrong ones and reading which key it named next
            # (measured 2026-08-21, ~40% of that session).
            if isinstance(ex, KeyError):
                msg = (f"the payload is missing a required key: {msg}. `gfso run {fn.__name__} "
                       f"--help` (or the tool's description) gives the shape it expects.")
            return {"error": msg, "refused": True}
        except Undecided as u:
            engine = sig.bind(*a, **kw).arguments.get("engine")
            return u.amid(then=_off_the_log(engine, u.task_id) if u.failed and engine is not None else "").answer()
        except RoleLost as ex:               # …the role back lifts it: refused, nothing of the node spent
            return {"error": str(ex), **({} if isinstance(ex, TurnOver) else {"waiting_on": [ex.place]})}
        except AgentsRefused as ex:          # …no wait lifts it: no stop, its cause said (`STRUCTURAL`)
            return {"error": str(ex), STRUCTURAL: True}
        except PlaceUnavailable as ex:
            # …met outside a model call — a place's file read or written through its execution
            if (engine := sig.bind(*a, **kw).arguments.get("engine")) is not None:
                engine.place_down(ex.place, str(ex))
            return {"error": str(ex) + (f" — {ex.lifts}" if ex.lifts else ""), PLACE_DOWN: [ex.place, ex.why]}
        except Exception as ex:                                   # noqa: BLE001 — see the docstring
            log.exception(f"{getattr(fn, '__name__', 'verb')} failed")
            return {"error": f"{type(ex).__name__}: {ex}", "unexpected": True}
    return _call


def is_refusal(out) -> bool:
    """Did this verb REFUSE the act — the one question both doors ask, asked in one place.

    The answer used to be read differently by each: the CLI counted `error` ∨ `refused` ∨
    `accepted is False`, while the HTTP door looked only for `refused`/`unexpected` — so
    `record_verdict`'s `{"recorded": False, "error": …}` was exit code 1 over one door and HTTP 200
    OK over the other, for the same act (register 2026-08-22, finding 2). The verbs answer in
    several shapes for good reasons (a signal says `accepted`, a record says `recorded`); what may
    not differ is whether the act happened."""
    if not isinstance(out, dict):
        return False
    return bool(out.get("error") or out.get("refused")
                or out.get("accepted") is False or out.get("recorded") is False)


def _gated_out(engine: Engine, t, task_id: str, who: str, acts: list) -> tuple[list, Optional[str]]:
    """The signals the FSM lists but the machine would refuse, removed — each with the machine's own reason
    (`Engine.refusal_for`, the dry run of the gate the loop runs). Six hand mirrors of the engine's rules lived here,
    each added after a live run found the surface offering what the machine then rejected, and each came apart from
    its original at least once (ortho audit, D-F1); asking the machine is the only copy that cannot.

    What stays is what is not a rule: the advice not to DELIVER an aggregate whose parts are open (admissible, and it
    parks the node), and what ASSIGN does on this node — a REOPEN on a settled one, a REVISION on a live one, whose
    door is `revise`.

    Removals first, then context: a note that says "this signal is gone and here is why" is what a caller acts on.
    `withheld` keys the same fact by signal, for anything that has to ASK which signal was taken out."""
    notes: list[str] = []
    asides: list[str] = []
    withheld: dict[str, str] = {}
    for a in list(acts):
        # the lock first: the door refuses by it before the machine is asked, and the machine's reason, naming the
        # holder's own way out, is not the asker's to act on
        if (held := door_holder(engine, "signal", task_id, a)) is not None:
            acts.remove(a)
            notes.append(f"{a} is {held}'s, a machine's role the system moves itself (§10.4): the door refuses it "
                         f"from anyone else, whatever name it is signed with")
            withheld[a] = notes[-1]
        elif (r := engine.refusal_for(TaskId(task_id), Signal[a], None if who == "*" else AgentId(who))) is not None \
                and r.kind != "role":
            acts.remove(a)
            notes.append(f"{a} is refused here: {r.why}")
            withheld[a] = notes[-1]
    if Signal.PASS.name in withheld and "delivery" in engine.checks_running(TaskId(task_id)):
        # not a rule — the timing a signer needs: a signature landing before the instrument's verdict meets that verdict
        # at a node already closed, the graph then showing the two contradicting (`refuted_passes`); only where the
        # instrument is the check — beside a party's or his own, its run is evidence and no wait (`checks_running`)
        asides.append(f"NOTE: an instrument is validating {task_id}'s delivery RIGHT NOW — wait for its verdict "
                      f"before signing: signed first, its verdict arrives at a node already closed and the graph "
                      f"shows them contradicting (`next_steps` reports it as `refuted_passes`). Waiting costs a "
                      f"minute; the other way costs the node.")
    if Signal.DELIVER.name in acts and (_open := engine.joins.open_parts(TaskId(task_id))):
        # A PARENT DELIVERS ITS CHILDREN'S AGGREGATE (Thm 1): delivering while they are open parks it in VALIDATING,
        # where no verdict can be given yet (human door, 2026-08-21: gone from `next_steps` for an hour). The machine
        # admits it (§12.4); what stops is this surface RECOMMENDING it.
        acts.remove(Signal.DELIVER.name)
        notes.append(f"DELIVER is not the move yet: {task_id} aggregates children that have not passed "
                     f"({', '.join(str(c.id) for c in _open)}), and a parent's verdict is the AND over them (Thm 1). "
                     f"Delivering now parks it in VALIDATING — no verdict can be given, and its own PASS is refused. "
                     f"Drive those children first.")
        withheld[Signal.DELIVER.name] = notes[-1]
    if Signal.ASSIGN.name in acts and t.state.name in ("DONE", "ABANDONED"):
        # …WHEN IT IS OPEN, SAY WHAT IT IS: on a finished root the bare word "ASSIGN" reverted DONE to OFFERED, dropped
        # the verdict and spent a reopen (human door, 2026-08-22; a re-delivery and a $0.60 re-validation to recover).
        asides.append(f"ASSIGN on {task_id} is a REOPEN (R′, §12.14), not a no-op: it returns a "
                      f"finished node to OFFERED, its verdict is GONE (re-earned by fresh contact) "
                      f"and one of its {t.max_reopens} reopens is spent. `reopen` is the same act "
                      f"under its own name, and `revise` is it with a new contract."
                      + (f" Here: {_shut}" if (_shut := engine.reopen_refusal(TaskId(task_id))) else ""))
    if Signal.ASSIGN.name in acts and t.state.name not in ("DONE", "ABANDONED", "IDLE"):
        # …AND ON A LIVE NODE, WHICH DOOR PERFORMS IT: a re-ASSIGN is a REVISION (Inv-1) and carries a packet, which
        # `signal` has no parameter for — refused on every reassignable node through that door (probed 2026-09-07).
        asides.append(f"ASSIGN on {task_id} is a REVISION (a re-ASSIGN under the same id, Inv-1): it "
                      f"returns the node to OFFERED with a NEW contract, which the executor then "
                      f"re-consents to. It carries that contract, so `signal` cannot send it — "
                      f"`revise(task_id={task_id}, spec=<the corrected contract>)` is its door for criteria, deadline and "
                      f"accepted_risks; a Del change is `reassign` (its own revision, §12.3, counted "
                      f"by q_Del). Either way a revision does not cascade and the subtree is kept.")
    return acts, ("  ·  ".join(notes + asides) or None), withheld


@one_read
def available_actions(engine: Engine, task_id: str, agent: Optional[str] = None) -> dict:
    """(Rarely needed — next_steps' directive already names the required action.) The protocol signals
    valid in this node's state for the ASKER's role: {actions, state, role, why_none, gate}.
    Defaults to YOU; `agent=<name>` asks as someone else (the human door names its user), and
    `agent="*"` is the any-role view the UI wants. The list is what would actually be ACCEPTED —
    signals the seam gate (§10.3) or the plan gate (§11.5) would refuse are removed, with `gate`
    saying why and what opens them.

    An EMPTY list is an answer, and it used to be given as a bare `[]`. Measured live: a person held
    a node they had just delivered, asked what they could do with it, and got nothing — while
    `signal` on the same node explained in full that a PASS by the node's own executor needs an
    independent verdict first (§10.3). The list was TRUE; the silence around it was the defect. So
    when nothing is open, the reason is said here too, in the same words the signal would use."""
    # WHOEVER IS ASKING, ASKED AS THEMSELVES. With no `agent` this listed every signal open in the
    # state to ANY role — four actions the caller could not perform, and no `why_none` either. The
    # door pins identity for `signal` ("impersonation is impossible") and forgot it here; measured
    # 2026-08-20 through the MCP door. `agent="*"` is the old any-role view, which the UI wants.
    who = caller_id() if agent is None else agent
    acts = [s.name for s in engine.available_actions(TaskId(task_id),
                                                     None if who == "*" else AgentId(who))]
    t = engine.graph.get_task(TaskId(task_id))
    if t is None:
        return {"error": f"unknown task {task_id}"}
    # …and what the SEAM would refuse comes out of the list, with the reason. Listing PASS where the
    # verifier ≠ executor gate rejects it is the same lie in the other direction: the affordance
    # surface must agree with the machine, in both directions (§10.3).
    acts, gate_note, withheld = _gated_out(engine, t, task_id, who, acts)
    asker = None if who == "*" else who
    # …and WHO performs each: the party the engine takes it from, not one a client infers from `perform` and the act
    out = {"task_id": task_id, "state": t.state.name, "actions": acts,
           "performed_by": {a: (engine.mover(task_id, signal_role(a))
                                or str(engine.owner_of(task_id, signal_role(a)) or "")) for a in acts},
           # …and who MAY make it: at an AUTO root the system makes the issuer's moves and the person may (§10.4)
           "may": {a: (door_holder(engine, "signal", task_id, a)
                       or str(engine.owner_of(task_id, signal_role(a)) or "")) for a in acts},
           # …and the structural moves on it with who signs each, as the door checks them (`signer_due`): a page
           # kept its own copy of that rule (ui critic, 2026-11-14). A settled node takes only its way back, a closing
           # none: it admits no issuer move and no split (§12.6, §12.7, §12.13) (an ACCEPTED_RISKS edit naming no
           # register: the one the asker means, `moves.register_meant`)
           "moves": {v: due for v in DOOR_KEYS
                     if (v == "reopen") == (t.state in TERMINAL_STATES)
                     and t.state != State.CANCELLING
                     and door_holder(engine, v, task_id, caller=asker) is None
                     and (due := signer_due(engine, v, task_id, caller=asker)) and who in ("*", due)
                     and (v != "set_checker" or engine.checker_choosable(TaskId(task_id)))},   # …a seam is no choice
           # …and each REGISTER the node has with its own signer — the split's its Del's, the packet's pre-fill its
           # issuer's (§9.2, §10.1): `edit_accepted_risks(register=<key>)`, signed as the value, writes that one
           "registers": {r: s for r, s in registers(engine, task_id).items()
                         if t.state not in (*TERMINAL_STATES, State.CANCELLING) and who in ("*", s)
                         and door_holder(engine, "edit_accepted_risks", task_id, register=r) is None},
           # …and the checks (anyone may run one, §10.2): the name a page session's call of each is signed
           # as where the person owns it — the role's holder, the door's own default (`tools_llm._signed`)
           "checks": {v: h for v in sorted(CHECKS) if (h := role_holder(engine, v, task_id))}}
    # WHOSE the open acts are, where the state is about that and not about the acts. ESCALATED
    # admits CANCEL and ASSIGN — both the ISSUER's — and a list of two signals does not say so; a
    # reader who does not know they are his reads "the node admits things" and keeps polling.
    if t.state == State.ESCALATED:
        out["waiting_on"] = engine.mover(task_id, "issuer") or "issuer"
        out["recovery"] = engine.issuer_moves_on(TaskId(task_id))
    if gate_note:
        out["gate"] = gate_note
    if withheld:
        # The same thing keyed by signal: `gate` is the sentence a person reads, `withheld` is what
        # anything else has to ask — which signal was taken out, and why. Both come from one place,
        # so they cannot say different things.
        out["withheld"] = withheld
    if not acts and gate_note:
        # THE GATE ALREADY SAID IT. When a gate emptied the list, the generic "why nothing is open"
        # below explains the ROLE rules instead — true in general and wrong about this node, which
        # is exactly the sentence a reader acts on (walked by hand 2026-08-21: a consumed child was
        # explained as a seam problem).
        out["why_none"] = gate_note
        return out
    if not acts:
        anyone = [s.name for s in engine.available_actions(TaskId(task_id))]
        role = engine._role_of(AgentId(who), t) if who != "*" else None
        issuer = engine.graph.issuer_of(TaskId(task_id))
        out["role"] = role.name if role is not None else None
        if not anyone:
            out["why_none"] = (f"{who} has no move on {task_id}: nothing is open to ANY role in "
                               f"{t.state.name} — the state is terminal, or the node waits on the "
                               f"system clock. `next_steps` names what the graph is waiting on.")
            # …and for a settled node, WHICH recovery the canon leaves open, since "terminal" alone
            # sent a person hunting through four verbs for one that was not refused (§12.14 gives a
            # different answer for each terminal; walked by hand 2026-08-21).
            if t.state == State.ESCALATED:
                # NOT a settled node, and this used to say it was ("it is not reopened and takes no
                # revision") — the sentence that sent an agent to build a second root. ESCALATED is
                # the issuer's waiting state (§12.5) and the moves are his.
                out["recovery"] = f"'{task_id}' is waiting: {engine.issuer_moves_on(TaskId(task_id))}"
            elif t.state in (State.DONE, State.ABANDONED):
                out["recovery"] = f"'{task_id}' is finished. " + engine.offer(
                    Move("reopen", task_id, f"`reopen(task_id={task_id})` puts it back to OFFERED under its standing "
                                            f"contract (R′, §12.14) unless the graph has CONSUMED it — the refusal "
                                            f"says which gate stopped it", unmade=True),
                    Move("revise", task_id, f"`revise(task_id={task_id}, spec=<the corrected contract>)` reopens it WITH a new contract", unmade=True),
                    sep="; ") + "."
        elif role is None:
            out["why_none"] = (f"{who} holds no role on {task_id}: its executor is "
                               f"{t.assignee or 'nobody'} and its issuer is {issuer}. Each signal "
                               f"belongs to one of those two (§11.2); here {', '.join(anyone)} "
                               f"is/are open to them.")
        else:
            # Both roles on one person is the ordinary solo case, and the role is resolved as
            # EXECUTOR first — so a person who is also the issuer sees nothing at all in VALIDATING
            # and is told nothing about why. The seam rule is the reason, and it is worth stating.
            same = (t.assignee == AgentId(who) and issuer == AgentId(who))
            out["why_none"] = (
                f"{who} is the {role.name.lower()} of {task_id}, and in {t.state.name} the open "
                f"signals ({', '.join(anyone)}) belong to the other side of the seam"
                + (f" — you are BOTH here, and the system still reads you as its executor: a node's "
                   f"own executor cannot sign its verdict (verifier ≠ executor, §10.3). Record an "
                   f"independent one (`record_verdict` with what you observed, or `validate_result`), "
                   f"then signal."
                   if same else
                   # THE OTHER SIDE, named correctly. This said "moves on {issuer}'s signal" for
                   # every role — so a person who WAS the issuer, holding a node whose open signal
                   # belongs to its executor, was told the node waits on themselves. Measured
                   # 2026-08-21 on a CANCELLING node: "dana is the issuer … this one moves on dana's
                   # signal", with the actual other side being `agent`.
                   f". Drive your own nodes; this one moves on "
                   f"{t.assignee if role is Role.ISSUER else issuer}'s signal."))
    return out


def _awaiting(engine: Engine, t) -> Optional[str]:
    """Who the graph is waiting for on this node, when the state name alone does not say.

    `validator` — the instrument is the check and runs on this delivery (`checks_running`) · `issuer` — a
    verdict is on the record and the signal is owed, or he checks it himself · `<party>` — the party its
    issuer appointed to check it, whose record is owed · `verdict` — delivered, nobody validating yet ·
    `executor` — a registered machine holds it. None where the state speaks for itself — as `in_flight_nodes`."""
    if t.state.name == "VALIDATING":
        if "delivery" in engine.checks_running(t.id):
            return "validator"
        if engine.current_exec_verdict(t.id) is not None or (who := engine.appointee(t.id)) == "self":
            return "issuer"
        return "verdict" if engine.instrument_checks(t.id) else who
    if t.state.name in ("EXECUTING", "REWORKING") and engine.workforce.kind_of(t.assignee) == "llm-executor":
        return "executor"
    return None


def _mode_read(engine: Engine) -> None:
    """No project mode is served: who holds a node is its own Del, read on the node (§10.4), and what the person must
    hear of the project is `heard`."""
    return None


def heard(engine: Engine) -> dict:
    """What the person must hear of this project whatever its mode: where its work runs (live, from the roster) and what
    the go recorded — a project with work and no mode, run on this machine, said nothing of it (ui critic, 2026-11-17)."""
    return {"runs_on_host": engine.workforce.runs_on_host(), **at_the_go(engine)}


#: the setting the go records what the person must hear at it under (`tools_llm.recorded_at_the_go`); where the work
#: runs is read live (`Workforce.runs_on_host`), known before the go from the roster
AT_THE_GO = "at_the_go"


def at_the_go(engine: Engine) -> dict:
    """What each goal's go recorded, `by_root`: {root id: {not_imported, goal_as_given, user_said?}} — two parentless
    nodes are two goals (§15.2), and one record per project showed the first goal the second's words (ui). Beside it,
    flat, the latest go's, as the page read it before (kept one release). A record made before roots were told apart is
    its one root's. {} before any go."""
    rec = json.loads(engine.graph.setting(AT_THE_GO) or "{}")
    if rec and "by_root" not in rec:
        roots = [str(t.id) for t in engine.all_tasks() if t.parent_id is None]
        rec = {**rec, "by_root": {roots[0]: rec} if len(roots) == 1 else {}}
    return rec


def record_at_the_go(engine: Engine, root_id, said: dict) -> None:
    """`said` as `root_id`'s go recorded it, beside the other goals' (`at_the_go`)."""
    was = at_the_go(engine).get("by_root") or {}
    engine.graph.store_setting(AT_THE_GO, json.dumps({**said, "by_root": {**was, str(root_id): said}}))


def _parties(engine: Engine, tasks) -> list[dict]:
    """Every party of this graph — each node's holder and each node's issuer — with WHO makes its moves
    (`validation.party_kind`: person, holder, machine): a page offers a person their own name to sign by and
    knows whether the system holds anything here from this, never from a list of its own (ui critic, 2026-11-14)."""
    names = {str(t.assignee) for t in tasks if t.assignee} | {str(i) for t in tasks if (i := engine.graph.issuer_of(t.id))}
    return [{"name": n, "kind": _party_kind(engine.graph, n, engine.workforce.roster())} for n in sorted(names)]


@one_read
def tasks_read(engine: Engine, tasks, summary: bool = False) -> list:
    """`tasks` as a list of them reads: each whole without the plan reads a polled list does not owe (`task_out`, D-F16),
    or as a page draws it (`task_summary`)."""
    off = door_off_s(engine.graph)      # …once a read: a stale beat's answer walks the live nodes (`time_holds`)
    return [task_summary(t, engine, off) if summary else task_out(t, engine, plan=False, off=off) for t in tasks]


def _checkers(engine: Engine, tasks) -> dict:
    """{id: who checks it} of `tasks`, read once between two writes for every reader: what neither the store nor its
    clock decides — the published roster, the installation's own choice — is in the key."""
    staffed, roster = engine.validator_staffed(), engine.graph.roster
    return engine.graph.kept(("checkers", staffed, tuple(sorted((roster or {}).items())), roster is None,
                              validate_internal()), lambda: {t.id: engine.checker(t.id, staffed) for t in tasks})


@one_read
def graph_read(engine: Engine, root_id: Optional[str] = None, depth: Optional[int] = None, drawn: bool = False) -> dict:
    """The graph with no word on what comes next — the page's whole drawing, or with `root_id` what `get_graph` answers
    of that subtree down `depth` levels (all of it at None): its nodes, each with the nodes `beneath` it, the parent edges
    within them, the Dep edges with an end at one of them.

    `drawn`: as the page draws it — a node's closure only where it is drawn (`closure_told`), and only how it closed
    (`how_closed`), its reach and who checks it left to the node's own read (`task_read`), which the panel reads them
    by: asked of all 1069 nodes of the development graph, they were three quarters of this read's work on a cold
    server, and the page drew neither from it."""
    every = engine.all_tasks()
    tasks = beneath(every, root_id)
    if root_id and depth is not None:
        parent = {str(t.id): str(t.parent_id) for t in every if t.parent_id}
        tasks = [t for t in tasks if _levels(parent, str(t.id), str(root_id), depth)]
    inside = {str(t.id) for t in tasks} if root_id else None
    under = _beneath(every) if root_id else None
    # …over every node: the reading is kept for all readers; a node written since `every` is asked on its own
    scopes = engine.graph.kept("scopes", lambda: {t.id: engine.scope_at(t.id) for t in every})
    scope = lambda t: scopes[t.id] if t.id in scopes else engine.scope_at(t.id)
    if drawn:
        closed, who = closures(engine), (lambda t: "self")
        closure = lambda t: c if closure_told(c := closed.get(str(t.id))) else None
    else:
        checkers = _checkers(engine, every)
        closure, who = (lambda t: closure_of(engine, t.id)), (lambda t: checkers.get(t.id) or engine.checker(t.id))
    nodes = [{"id": str(t.id), "name": t.label(), "state": t.state.name,
              "assignee": t.assignee,        # who holds this node — the graph read answered `null` for
                                             # every node while `get_task` named the executor (2026-08-21)
              "done_reason": t.done_reason.name if t.done_reason else None,  # ABANDONED = a tombstone (grey it)
              # …AND WHAT A VALIDATING NODE IS WAITING FOR. "Being validated" and "validated, waiting for
              # your signature" are the same state name and opposite situations: one costs you
              # nothing to wait out, the other waits for YOU. A driver polled `get_graph` for ten
              # minutes on a node whose verdict had been on the record almost the whole time —
              # only `next_steps` said so (measured on the human door 2026-08-22).
              "awaiting": _awaiting(engine, t),
              # …AND HOW A CLOSED NODE CLOSED. `[x]` over an instrument's probes and `[x]` over a
              # name invented in the same command are not the same fact, and the only surfaces that
              # said which were the completion answer's lists — reported when a graph is COMPLETE,
              # i.e. never while there is still work in it (wave 26, 2026-09-06). `null` until the
              # node settles positive: there is nothing to weigh about a node still in flight.
              **({"closure": c} if (c := closure(t)) or not drawn else {}),
              # …and who checks its deliveries where the validator does (a seam, or its issuer's choice); absent, its
              # holder self-verifies
              **({"checker": c} if (c := who(t)) != "self" else {}),
              # …and the mode scope it lies in, by the node he set it at, with the top it lies under (§10.4)
              **({"scope": s["node"], "mode_top": s["top"]} if (s := scope(t)) else {}),
              "parent_id": str(t.parent_id) if t.parent_id else None,
              # …and at a root who issues it (§10.1: the goal's issuer, outside the graph) — below one it is the
              # parent's holder, which the reader has; its kind is `parties`'
              **({"issuer": str(i)} if not t.parent_id and (i := engine.graph.issuer_of(t.id)) else {}),
              **({"beneath": under[str(t.id)]} if under is not None else {})} for t in tasks]
    edges = [{"source": str(t.parent_id), "target": str(t.id), "type": "parent-child"}
             for t in tasks if t.parent_id and (inside is None or str(t.parent_id) in inside)]
    # …a dependency edge saying whether execution FOUND it (a BLOCK's discovery) rather than the plan declaring it
    edges += [{"source": str(d.from_id), "target": str(d.to_id), "type": "dependency", "discovered": d.discovered}
              for d in engine.graph.dep_edges() if inside is None or {str(d.from_id), str(d.to_id)} & inside]
    # …and WHO HOLDS WHAT: the mode is part of the state a reader of the graph is owed — under AUTO the
    # customer reads the work's status here, and a mode changed mid-run is visible where the work is.
    # …NOT THE MOVE IT WAITS ON: that is `next_steps`', and entering a project and every move's reply carry it (`next_for`)
    # — a SOLO-dispatch holder that entered with no move said saw nine nodes OFFERED to it, never heard "ACCEPT; your
    # hands perform it", tried to build them itself without the tools and gave up (GB_coreutils_tmmw26001, 2026-10-09)
    # …and where the accepted result lies, once it has landed: said only in a line of the log, a person who opened the
    # page on a closed goal could not tell where the work was
    landed = engine.graph.setting("landed")
    return {"nodes": nodes, "edges": edges, **the_gate_said(engine), "mode": _mode_read(engine), "scopes": mode_scopes(engine.graph),
            "heard": heard(engine), "parties": _parties(engine, tasks), "landed": json.loads(landed) if landed else None,
            }


@one_read
def get_graph(engine: Engine, root_id: Optional[str] = None, depth: int = 1, whole: bool = False,
              deps: bool = False) -> dict:
    """The node `root_id` and its children — `depth` levels down —: each node by its row (id, name, state, assignee,
    what it awaits, parent) with the count of nodes `beneath` it, the parent edges among them and the Dep edges at them;
    `whole=true` the full subtree, each node's whole record (who checks it, its mode scope, how it closed). With no
    `root_id`, the graph by its counts — nodes per state, Dep edges — and its tops (each root and its children, with the
    nodes beneath each), to ask one of them by. Either way the mode and the gate; the frontier is `next_steps`'.

    `deps=true` answers the Dep edges alone, `{deps, count}` — with `root_id`, those with an end at that node or beneath
    it: every record that still says something, its direction in words (`means`), `glue` the seam's words, `discovered`
    = BLOCK-surfaced rather than declared, `provisional` = a discovery awaiting RESOLVE_BLOCK's answer."""
    if root_id is not None and engine.graph.get_task(TaskId(root_id)) is None:
        return {"error": f"unknown task {root_id} — `get_graph` names this graph's tops"}
    if deps:
        inside = None if root_id is None else {str(t.id) for t in beneath(engine.all_tasks(), root_id)}
        out = [{"source": str(d.from_id), "target": str(d.to_id),
                "means": f"{d.to_id} waits for {d.from_id} — it consumes what {d.from_id} produces",
                "discovered": d.discovered, "provisional": d.provisional, "glue": d.glue}
               for d in engine.graph.dep_edges() if inside is None or {str(d.from_id), str(d.to_id)} & inside]
        return {"deps": out, "count": len(out)}
    if root_id is None:
        return graph_overview(engine)
    out = graph_read(engine, root_id, None if whole else max(int(depth), 0))
    if not whole:
        out["nodes"] = [{**{k: n[k] for k in ROW if k in n}, **({"closure": c} if closure_told(c := n.get("closure")) else {})}
                        for n in out["nodes"]]
    cut = len(out["nodes"]) <= next(n["beneath"] for n in out["nodes"] if n["id"] == str(root_id))
    return {**out, **({"ask": "get_graph(root_id=<id>) for a node shown; depth=<n> deeper, whole=true the subtree"}
                      if cut else {})}


#: a node as a read that navigates says it: the overview's tops, a node's children
ROW = ("id", "name", "state", "assignee", "awaiting", "parent_id", "beneath")


def closure_told(closure: Optional[dict]) -> bool:
    """Is a node's closure said wherever the node is: signed by hand, or contested (refuted, overruled) — the one fact
    of a closed node a reader must not ask a second verb for (`closures_by_hand`); the rest is `get_verdict`'s."""
    return bool(closure) and bool(closure["by_hand"] or closure["refuted"] or closure["overruled"])


def _beneath(every) -> Counter:
    """{id: the count of nodes beneath it}, each node counted at every ancestor in one walk up."""
    under, parent = Counter(), {str(t.id): str(t.parent_id) for t in every if t.parent_id}
    for i in parent:
        while (i := parent.get(i)) is not None:
            under[i] += 1
    return under


def _levels(parent: dict, i: str, root: str, depth: int) -> bool:
    """Is `i` at most `depth` parent edges below `root` (a node of its subtree)?"""
    for _ in range(depth + 1):
        if i == root:
            return True
        i = parent.get(i)
    return False


def graph_overview(engine: Engine) -> dict:
    """The graph as counts, with its tops — each root and its children, by the nodes beneath each — to ask by: what a
    read that names no subtree answers, whatever the graph's size past its top two levels."""
    every = engine.all_tasks()
    tops = [t for t in every if not t.parent_id]
    top_ids, under = {str(t.id) for t in tops}, _beneath(every)
    rows = tops + [t for t in every if t.parent_id and str(t.parent_id) in top_ids]
    landed = engine.graph.setting("landed")
    return {"nodes_total": len(every), "by_state": dict(Counter(t.state.name for t in every)),
            "dependency_edges": len(engine.graph.dep_edges()),
            "tops": [{"id": str(t.id), "name": t.label(), "state": t.state.name, "assignee": t.assignee,
                      "awaiting": _awaiting(engine, t), "parent_id": str(t.parent_id) if t.parent_id else None,
                      "beneath": under[str(t.id)]} for t in rows],
            "ask": "get_graph(root_id=<id>) answers that node and its children, each with the nodes beneath it; "
                   "depth=<n> deeper, whole=true the subtree",
            **the_gate_said(engine), "mode": _mode_read(engine), "scopes": mode_scopes(engine.graph), "heard": heard(engine),
            "landed": json.loads(landed) if landed else None}


def list_holes(engine: Engine, root_id: Optional[str] = None) -> dict:
    """Every UNMET structural check across the whole graph (or the subtree under root_id) — the full gap list.
    Call this AFTER auto_decompose / before driving execution: a decomposed graph may come back with failing
    checks (coverage/glue/ACCEPTED_RISKS/…); this shows them ALL at once. Each says what it does (`kind`): a `gate`
    refuses the admission of a split that carries it, and one opened after admission is yours to repair — the
    children already issued keep working; a `flag` (a deadline crossing along Dep met after the split was
    admitted) is the consumer's issuer's to re-ASSIGN or let run, refusing nothing (§12.10); `advisory` holds
    nothing. Returns [{task_id, name, check, kind, details}];
    an empty list means the plan passes Level 0/1 — which is NOT the Level-2 verdict (`get_review`
    says whether the causal check has spoken).

    Answers `{holes, count}` — the list is under `holes`. It used to be a bare array, so a client
    reading the scope off every other verb's answer crashed on this one (HTTP door, wave 27,
    2026-09-06), and `count: 0` says "clean" in the same breath as the empty list."""
    _holes = engine.graph_holes(TaskId(root_id) if root_id else None)
    return {"holes": _holes, "count": len(_holes)}




def usage(engine: Engine, detail: bool = False) -> dict:
    """What this project's graph COST in model calls: totals and a per-ROLE split (decomposer /
    l2_review / validator / executor / undecided-obligations), and with `detail=true` the calls
    themselves.

    The money lived on ONE door — the HTTP one, as `/api/usage` — so an agent or a person at the
    shell could not ask what a run had cost, and delegated execution in particular was invisible
    (measured on the agent door 2026-08-21: "for a system whose whole pitch is that the graph is the
    truth, the graph cannot tell me what the run cost"). `costed_calls` sits beside `cost_usd`
    because a transport that reports no price contributes zero, and a total that cannot tell "free"
    from "not reported" is the same ⊥-as-zero error the metrics refuse elsewhere."""
    out = engine.usage_totals()
    if detail:
        # WHICH NODE EACH CALL BELONGED TO, under the name every other verb uses. The rows carry it
        # as `node_id`; a reader looking for `task_id` — the word this whole surface speaks — saw
        # nulls and reconstructed the attribution by hand, correlating durations against the log
        # (measured 2026-08-22: "a $2.75 line item with no node attribution is not an accounting").
        out["calls_detail"] = [{**r, "task_id": r.get("node_id") or None}
                               for r in engine.usage_calls()]
        # …and the same split BY NODE, which is the question a bill actually raises.
        by_node: dict = {}
        for r in out["calls_detail"]:
            row = by_node.setdefault(r["task_id"] or "(no node)", {"calls": 0, "cost_usd": 0.0})
            row["calls"] += 1
            row["cost_usd"] = round(row["cost_usd"] + (r.get("cost_usd") or 0.0), 4)
        out["by_node"] = by_node
    out.update(_where_the_money_went(out))
    return out


def _where_the_money_went(out: dict) -> dict:
    """The biggest stage and its share, said rather than left to be divided.

    The per-stage table has been right all along and the reader still has to compute the one number
    the bill actually raises. This is not hypothetical: on 2026-09-05 I read an instrument's
    `usage_inner_agent_only` as a run's total and was out by 3x, on a measurement whose PRE-REGISTERED
    question was the validator's share of spend — with the true split ($2.33 of $3.44, 68% on validation)
    sitting one division away in the same object. A surface whose doctrine is that a metric arrives
    with what it means owes the division too.
    """
    stages = {k: (v.get("cost_usd") or 0.0) for k, v in (out.get("by_stage") or {}).items()}
    total = out.get("cost_usd") or 0.0
    if not stages or total <= 0:
        return {}
    top = max(stages, key=stages.get)
    return {"largest_stage": {
        "stage": top, "cost_usd": round(stages[top], 4),
        "share": round(stages[top] / total, 3),
        "means": f"{stages[top] / total:.0%} of this project's model spend went to `{top}`"
                 f" (${stages[top]:.2f} of ${total:.2f}). The rest is in `by_stage`."}}


@one_read
def metrics(engine: Engine, root_id: Optional[str] = None) -> dict:
    """Self-measuring quality vector Q = (q_T, q_D, q_V, q_Dep, q_Del) of this graph, each with what it MEANS, and the
    count of the nodes each numerator holds; `root_id` names those of them under that node.

    A null is ⊥ — an empty population, not a zero (§15.4): no event of that kind has happened yet, and
    the difference matters when the number is read as a health score. At the agents' door the values alone;
    `section=<path>` reads a part — `means`, `q_T_from`, `grades`."""
    return metrics_named(engine, metrics_read(engine), root_id)


#: the parts of the metrics' answer that list nodes, each a list that grows with the graph; `counted_against`, the
#: union of the two after it, is said by its count alone
METRIC_NODES = {"q_T_from": ("disputed_by_an_executor", "repaired_before_the_work"), "q_V_from": ("later_found_wrong",)}


def metrics_named(engine: Engine, out: dict, root_id: Optional[str]) -> dict:
    """`out`, the metrics' whole answer, its node lists counted — or, under `root_id`, the nodes of each beneath it."""
    if root_id is not None and engine.graph.get_task(TaskId(root_id)) is None:
        return {"error": f"unknown task {root_id} — `get_graph` names this graph's tops"}
    inside = {str(t.id) for t in beneath(engine.all_tasks(), root_id)} if root_id else None
    for part, lists in METRIC_NODES.items():
        if had := out.get(part):
            out = {**out, part: {**had, **({"counted_against": len(had["counted_against"])} if "counted_against" in had
                                           else {}),
                                 **{k: len(had[k]) if inside is None else [i for i in had[k] if i in inside]
                                    for k in lists},
                                 **({"nodes": "metrics(root_id=<id>) names the nodes under <id>"} if inside is None
                                    else {"under": root_id})}}
    return out


@one_read
def metrics_read(engine: Engine) -> dict:
    """`metrics` whole, every numerator's nodes listed: the page's read (`/api/metrics`), which no verb answers."""
    out = engine.metrics()
    # WHAT THE NUMBER IS MADE OF, for the one metric people read as an accusation. A bare `q_T: 0.0`
    # over a graph whose plan was honestly repaired on the gate's findings looks like a failing grade
    # for the person doing the repairing (measured on the human door 2026-08-21); the nodes that
    # contributed the event are the answer to "why", and the reader can check them against the log.
    v = vector(engine.graph)
    # …AND WHICH KIND OF DEFECT EACH WAS. Both members of the canon's numerator are spec defects
    # (§15.4), and they are found at opposite ends: a CHALLENGE is an executor meeting a broken
    # contract while working under it, and a criteria change is one caught before the work — often
    # by this product's own plan gate. A user who closed nine gate findings correctly read a low
    # q_T as a grade on themselves (agent door, 2026-09-02). The number does not move; what it is
    # made of is now legible without a paragraph of self-defence.
    _challenged, _repaired = list(v["challenged"]), list(v["repaired"])
    if _challenged or _repaired:
        out["q_T_from"] = {"contracts_issued": v["issued"],
                           "counted_against": _challenged + _repaired,
                           "disputed_by_an_executor": _challenged,
                           "repaired_before_the_work": _repaired,
                           "note": ("both are spec defects and both count (§15.4). The second kind "
                                    "was caught before anyone executed against it — which is the "
                                    "plan gate doing its job, not a grade on whoever closed it.")}
    # …and the same for q_V, which was the one number with no way to see inside it: a reader watched
    # it go 0.5 then 0.8 with nothing naming WHICH pass had been taken back (measured 2026-08-21).
    if reversed_ := list(v["reversed"]):
        out["q_V_from"] = {"passes": v["passes"], "later_found_wrong": reversed_}
    # BOTH doors serve every number with what it is about — `false_fail_share` runs the
    # OPPOSITE way to every q_* (high is bad) and is the one most easily read backwards.
    # …with how far each can be trusted and which call a person, so no door keeps its own copy of §15.8
    called = alarm(out)
    return {**out, "means": {k: v for k, v in {**Q_MEANS, **DIAGNOSTIC_MEANS}.items() if k in out},
            "grades": {k: g for k, g in Q_GRADES.items() if k in out}, "alarm": called,
            "calls_person": any(called.values())}


# ── AUTHORING (each desugars to the 12-signal FSM — logged, no bypass) ────────

def the_goals_issuer(engine: Engine, held, agent: Optional[str] = None) -> Optional[AgentId]:
    """The issuer a new root records — None only where it is the person's own goal, self-assigned (§10.1). One the
    person SIGNS under another name of his for another is that name's (§15.2; §14: the PM issues, the Tech Lead
    executes — ui critic, 11-14). Otherwise, under any record or none, the goal's issuer (`Engine.goal_issuer`): the
    person, or the system party for him by AUTO's default — never the name that holds it, its executor (§10.3: a public
    node's issuer is never its executor; correction 1 of docs/notes/MODE_ON_THE_NODE.md)."""
    if str(held) in PERSONS_NAMES:
        return None
    if agent and agent != str(held) and signed_by_the_person():
        return AgentId(agent)
    return engine.goal_issuer(held)


def not_the_persons_go(verb: str) -> str:
    """Why `verb`'s start of a goal the person accepts is refused to this call's signer: it is his go (§10.1: the issuer
    forms the packet), given from his page or by his agent logged in as him — one answer by every verb that starts a
    goal."""
    return (f"{verb}: on a goal the person accepts the go is the person's, and this call signs as {caller_id()!r} — it "
            f"is given from his page or by his agent logged in as him: {his_go(verb)}; a goal the system accepts for "
            f"him (`issuer='system'`, a goal a machine holds) is started under your own name")


def his_go(verb: str = "auto_decompose") -> str:
    """The go the person gives on the work his agent holds (§10.1: the goal's issuer's act): sent by him, the agent that
    asks named the goal's holder — then that agent takes its name back to work it."""
    me, call = caller_id(), ("auto_decompose(plan=<its path>, " if verb == "auto_decompose" else f"{verb}(…, ")
    return (f'`act_as("user")`, then `{call}assignee=\'{me}\')` — you named the goal\'s holder —, then '
            f"`act_as('{me}')` to work it")


def admission_of(spec: dict) -> list[str]:
    """What admission would refuse in a contract's criteria, before it is sent — the ladder every ASSIGN runs
    (`admission_defects`), read; a form gating itself on a copy of its first rungs let a hollow `echo ok`
    through (2026-10-24). Pure: no engine, no project, no write."""
    try:
        return admission_defects(seams_apart(_spec_from(spec or {}), "")[0].criteria)   # a seam is the edge it declares
    except (ValueError, TypeError, KeyError) as ex:
        return [str(ex)]


def held_id(engine: Engine, spec, parent_id) -> str:
    """The id a packet posed with none is already held under (`Engine.kept_id`), or ""."""
    return engine.kept_id(_spec_from(spec or {}), parent_id) or "" if spec is None or isinstance(spec, dict) else ""


def create_task(engine: Engine, task_id: str = "", spec: Optional[dict] = None,
                assignee: Optional[str] = None,
                parent_id: Optional[str] = None, deadline: Optional[str] = None,
                covers: Optional[list] = None, agent: str = "") -> Optional[dict]:
    """Create a node. Desugars to ASSIGN (creation IS the ASSIGN effect, logged). `task_id` auto-generated if
    omitted; `deadline` = an ISO-8601 string (completes T=(spec,criteria,deadline), §2). spec =
    {name: short title (≤6 words), description: the full text, criteria: [{name, description}],
    accepted_risks: [{item, predictability, p, impact, justification, invalidation_condition, component?}],
    scope: [str]}.
    `spec.accepted_risks` is the packet's PRE-FILL — risk events the issuer hands down with the task, task data
    (§9.2). The register of a SPLIT is its decomposer's and rides `decompose(accepted_risks=…)`, with the split's
    own {denial: true, p, justification}; CHECK-4 gates the admission on it. Either way an entry is a risk EVENT
    with a materialization probability; a capability the goal deliberately excludes has no such probability
    and goes in `scope` instead. `predictability` is one of exactly three
    (STD-2, §9.3 — a burden-of-proof scale, not high/medium/low): ORDINARY (occurs regularly in the
    domain ⇒ it belongs in the DECOMPOSITION, not here), STATISTICAL (P estimable, event infrequent
    — admissible WITH a justification), EXTRAORDINARY (no precedent, not derivable from known
    models).
    `parent_id` + `covers` ADD ONE CHILD to a split that already stands; `covers` names the parent's criteria
    this child is responsible for (§2.4). A NEW split — a parent's first children — is admitted whole by
    `decompose(parent_id=parent, children=children, accepted_risks=…)`: one child alone carries no split register, so its
    admission is refused (§11.5, CHECK-4).
    `assignee` (Del) defaults to `user` = YOU (this tool surface is the agent's door; the UI is the
    human's and always names its user) — omit it when you will execute the node yourself; name someone
    else ONLY when delegating for real (the FSM then rejects your executor signals on that node)."""

    tid = TaskId(task_id or held_id(engine, spec, parent_id) or uuid.uuid4().hex[:8])
    # CREATING AND REVISING ARE NOT THE SAME CALL. `create_task` desugars to ASSIGN, and ASSIGN on a
    # live node is a revision (canon-legal, Inv-1) — so a verb named CREATE silently replaced an
    # existing contract. Measured 2026-08-20: an agent that believed it was creating a root wrote
    # over another session's RUNNING project — name, description, criteria, accepted risks and scope
    # replaced, its children left hanging under a goal that was never theirs — and the original was
    # unrecoverable, because the log keeps the revision EVENT and not the superseded spec.
    # Revision stays available and stays explicit: `revise` / `edit_criteria` / `reassign`.
    if (_existing := engine.graph.get_task(tid)) is not None:
        return {"error": f"'{tid}' already exists — it is '{_existing.spec.name or tid}' in state "
                         f"{_existing.state.name}, owned by {_existing.assignee or 'nobody'}. "
                         f"`create_task` creates; to CHANGE this node use `revise` (whole contract), "
                         f"`edit_criteria` (its criteria) or `reassign` (its executor) — each is a "
                         f"logged revision under the same id (Inv-1, §12.3). If you meant a "
                         f"different node, give it a different id; if you meant another project, "
                         f"pass `project=` explicitly."}
    # A CONTRACT IS NOT A SENTENCE. `spec` given as a plain string crashed inside the parser and
    # came back as a 500 with no body over HTTP — measured live, and the caller had no way to learn
    # that a node is made of criteria rather than a description. Refused in the verb's own terms.
    if spec is not None and not isinstance(spec, dict):
        return {"error": f"`spec` must be the contract object, not {type(spec).__name__}: "
                         f"{{name, description, criteria: [{{name, description}}], accepted_risks, "
                         f"scope}}. A node is defined by its CRITERIA — what would show it done — "
                         f"and a bare sentence names none. What you passed reads as the "
                         f"`description`; write the criteria that would settle it."}
    # …refused in the verb's own terms rather than as an internal breach
    if not parent_id and (no := second_root_refusal(engine.all_tasks(), tid)):
        return {"error": no}
    dl = _deadline(deadline, engine.graph)
    # The SPEC is parsed outside the guard below: a malformed packet is the caller's own shape
    # error, and its message (which word was not a predictability, say) is the answer — the guard is
    # for the engine's ADMISSION refusals, which are about a well-formed packet.
    _spec = _spec_from(spec or {})
    try:
        _del = engine.del_by_mode(parent_id, assignee)
        if not parent_id and not signed_by_the_person() and engine.goal_issuer(_del) == PERSON:
            raise ValueError(not_the_persons_go("create_task"))        # …the go's own gate, his own goal included
        issuer = None if parent_id else the_goals_issuer(engine, _del, agent)
        issuer = issuer and AgentId(engine.graph.setting(root_issuer_key(tid)) or issuer)   # …one recorded before stands
        t = engine.assign_task(tid, _spec, _del,
                               parent_id=TaskId(parent_id) if parent_id else None, deadline=dl,
                               issuer=issuer,
                               covers=tuple(covers or ()))
    except DraftUnreviewed as ex:
        return {**held_for_its_review(engine, ex), "task_id": str(tid)}
    except ValueError as ex:
        # AN ADMISSION REFUSAL IS AN ANSWER, NOT A CRASH. The engine refuses a packet whose criteria
        # pin no procedure and a child issued under a parent that is settling or settled (§12.7/
        # §12.16); through this door those are ordinary caller mistakes with a way out written in the
        # message, and a traceback is the one shape that hides it — the same reading the one-root
        # refusal above already had.
        return {"error": str(ex)}
    return task_out(t, engine, plan=False)


def held_for_its_review(engine: Engine, no: DraftUnreviewed, land: Optional[dict] = None) -> dict:
    """An act held at the bar (`Engine._over_its_review`), answered as every door's refusal is read — `refused`, its line
    in `reason` — with what lifts it as data (`_lifts`)."""
    with engine.drafts.at(no.draft):
        left = engine.open_l2_findings(TaskId(no.node))
        said = no.args[0]       # …as the engine said it (`frontier.Said`): the agents' door counts the list it carries
        rec = engine.drafts.record(no.node) or {}
        return {"refused": True, "held": True, "error": said, "reason": said, "node": no.node, "draft": no.draft,
                "kind": rec.get("kind"), "until": rec.get("until"),
                "awaits": awaits(engine.drafts_review(no.node), left),
                "draft_key": engine.draft_key(TaskId(no.node)) or no.key, "open_findings": left or [],
                "lifts": _lifts(engine, no.node, land), **({"composed": no.composed} if no.composed else {}),
                **({"changed": no.changed} if no.changed else {})}


def awaits(read, left) -> str:
    """What an act held for its review waits on, by its review `read` and the findings `left` open: the review itself,
    the answers to what it found, or nothing — answered, it lands by its author's move."""
    return (f"answers to {len(left)}" if left else "answered" if left == [] else "the review again" if read
            else "review")


def _asked(engine: Engine, node: str) -> list:
    """What the act held on `node` waits to have answered: its findings open, or that its review could not be had."""
    left = engine.open_l2_findings(TaskId(node))
    return left or ([NO_VERDICT] if left is None and engine.drafts_review(node) else [])


def _his_to_answer(engine: Engine, node: str, who) -> list:
    """What of it (`_asked`) the door takes `who`'s answer to (`Engine.not_his_answer`)."""
    return [k for k in _asked(engine, node) if engine.not_his_answer(node, k, who) is None]


def _lifts(engine: Engine, node: str, land: Optional[dict] = None, who=None) -> dict:
    """What lifts the act held on `node`, each move one the door takes of `who` (the caller, where none is named): its
    review; the answers that are his; and, where the act is his, its withdrawal and its landing once answered — or, an
    answer being another's, his go given again on the plan repaired, in its place. `withdraw_held`: the withdrawal where a
    later go is kept there beside it (`Engine.held_before`), which stays."""
    who, asked = who or caller_id(), _asked(engine, node)
    his, party = _his_to_answer(engine, node, who), engine.drafts.record(node).get("party")
    holds = party is None or engine.answers_for(party, who)
    return {"review": {"verb": "review_decomposition", "task_id": node, "draft": True},
            **({"answer": {"verb": "dispute_finding", "task_id": node, "criterion": his, "draft": True}} if his or not asked else {}),
            **({} if not holds else {"land": land or {"verb": "auto_decompose", "root_id": node, "land": True}} if his == asked
               else _given_again(engine, node)),
            **({"withdraw_held" if engine.held_before(node) else "withdraw": {
                "verb": "auto_decompose", "root_id": node, "withdraw": True}} if holds else {})}


def _given_again(engine: Engine, node: str) -> dict:
    """The go held on `node` as its giver gives it again on a repaired plan, its holder and its acceptor as he named them."""
    build, acceptor = engine.authorings.kept_record(node).get("build"), engine.graph.setting(root_issuer_key(TaskId(node)))
    if not build:
        return {}
    plan = {"plan": "<the repaired plan's file>"} if build.get("plan") else {
        "request": "<the goal>", "spec": "<the plan repaired>", "open_plan": not build.get("closed")}
    named = {} if engine.graph.get_task(TaskId(node)) is not None else {"assignee": build.get("assignee"), **(
        {"issuer": acceptor} if acceptor else {})}
    return {"again": {"verb": "auto_decompose", "root_id": node, **plan, **named}}


def _the_go_again(engine: Engine, node: str) -> dict:
    """The go kept on `node` given again as it was, where no landing of it is open to its giver."""
    again, file = _given_again(engine, node)["again"], engine.authorings.kept_record(node)["build"].get("plan")
    return {"again": {**again, **({"plan": file} if file else {})}}


def advancing(lifts: dict, awaits: str) -> dict:
    """The lift of `lifts` that advances an act awaiting `awaits` — the one its wait names, where it is among them."""
    return lifts.get(ADVANCES.get(awaits.split()[0], "review")) or lifts.get("again") or lifts["review"]


def _deadline(raw, graph=None):
    """An ISO-8601 string into the `datetime` the graph compares, or None — a typed date is the wall's, put on the
    project's clocks (`project_now`); outside, a deadline always reads as the wall's (`task_out`).

    ONE owner, because two verbs feed the same field and only one of them parsed it: `create_task`
    turned the string into a datetime and `decompose` (once it began carrying the field at all)
    would have passed the raw string straight through, so CHECK-3 met `str >= datetime` and RAISED
    inside the structural gate — a crash where a check belongs. A value already a `datetime` is
    returned untouched, which is what the engine's own callers pass. A string with an offset — the page writes
    `toISOString()`, in UTC — is read on this host's clock, as the graph's naive times are: compared aware, the step
    raised and was dropped.
    """
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw
    at = datetime.fromisoformat(str(raw))
    return (at.astimezone().replace(tzinfo=None) if at.tzinfo else at) - timedelta(seconds=door_off_s(graph))


#: a spec's keys as `_spec_from` reads them — each the Spec field of the same name
_SPEC_KEYS = ("description", "criteria", "accepted_risks", "risk_components", "scope", "name")


def _named_spec(engine: Engine, child: dict) -> Spec:
    """A child's spec as this act names it. A standing child's field the caller leaves out stands as it is: a
    re-admission names what changes, and a key left out of a re-listing read as emptied — its packet's pre-fill, say —
    re-issued a child the caller meant to leave alone (critic r15)."""
    spec = _spec_from({k: v for k, v in child["spec"].items() if k != "covers_risks"})   # the split's (`decompose`)
    was = engine.graph.get_task(TaskId(child["task_id"]))
    if was is None:
        return spec
    return dataclasses.replace(spec, **{k: getattr(was.spec, k) for k in _SPEC_KEYS if k not in child["spec"]})


def _replaced(engine: Engine, parent, children: list[dict], drops) -> dict:
    """{dropped id: the child of this act standing in for it}, as the children's `replaces` name them: a child this act
    drops, or any node dropped or cancelled already, wherever it stood — another branch's, or one beneath a node
    dropped with its subtree (§12.6), its subtree rebuilt level by level (§11.5). A live node moves only so (dropped,
    and a new node issued; no act moves a parent), and only by its issuer: refused (ValueError) else."""
    out = {}
    for c in children:
        for d in map(str, c.get("replaces") or ()):
            k = engine.graph.get_task(TaskId(d))
            if k is None:
                raise ValueError(f"`replaces` names {d}: no node of the graph")
            if k.state == State.DONE:
                raise ValueError(f"{d} is settled (DONE): a settled part stays where it closed, no act moves it "
                                 f"(§11.5) — and REOPEN is not a way to move it: it would say work is open that is done")
            if not (d in drops and str(k.parent_id) == str(parent.id) or k.state in (State.CANCELLING, State.ABANDONED)):
                raise ValueError(f"`replaces` names {d}, {k.state.name} under {k.parent_id}: what a child replaces "
                                 f"is one this act `drops`, or one dropped or cancelled already — drop it first")
            if was := engine.replaced_by(k.id):
                raise ValueError(f"{d} is replaced already, by {', '.join(was)}: one node stands in for it")
            if (issuer := str(engine.graph.issuer_of(k.id))) != str(parent.assignee):
                raise ValueError(f"{d} is {issuer}'s contract, its issuer's to re-issue (§10.1): {parent.id}'s split "
                                 f"is {parent.assignee}'s, and a copy of {d} under it is another party's act")
            if d in out:
                raise ValueError(f"`replaces` names {d} on {out[d]} and on {c['task_id']}: one node stands in for it")
            out[d] = str(c["task_id"])
    return out


def resolved(engine: Engine, ref) -> str:
    """What `ref` names now — the engine's one map of a reference onto a copy (`Engine.resolved`)."""
    return engine.resolved(ref)


def _left_out(engine: Engine, c: dict, to, parent_id=None) -> dict:
    """The child `c` with what it leaves out and still reads, for `_read_onto` to map: a standing child keeps its
    stored edges and criteria — filled in only where one reads a node `to` moves, a key left out otherwise standing as
    it is — and a copy given no `deps` keeps the edges of what it `replaces` ("left out, a standing child keeps the
    edges it has", of the node it stands in for) — save an edge that would read the copy itself or a node above it (a
    merge of a producer and its reader, or a move under its own producer): what the copy stands in for is no producer of
    it. Its criteria are its own, as given."""
    if not isinstance(c, dict) or not isinstance(c.get("spec"), dict):
        return c
    was = engine.graph.get_task(TaskId(str(c["task_id"])))
    moves = lambda refs: any(to(r) != str(r) for r in refs)
    if "deps" not in c:
        edges = [{"from": str(e.from_id), "glue": e.glue} for k in ([was.id] if was else c.get("replaces") or ())
                 for e in engine.graph.declared_edges(TaskId(str(k)))]
        if was is None:
            above, n = {str(c["task_id"])}, engine.graph.get_task(TaskId(str(parent_id))) if parent_id else None
            while n is not None:
                above.add(str(n.id))
                n = engine.graph.get_parent(n.id)
            edges = [x for x in edges if to(x["from"]) not in above]
        if edges and (was is None or moves(x["from"] for x in edges)):
            c = {**c, "deps": edges}
    if was is not None and "criteria" not in c["spec"]:
        crits = task_out(was, engine, plan=False)["criteria"]
        if moves(x["depends_on"] for x in crits if x["depends_on"]):
            c = {**c, "spec": {**c["spec"], "criteria": crits}}
    return c


def _read_onto(c: dict, to, once: bool = False) -> dict:
    """The child `c` as `decompose` takes it, each producer its `deps` and its criteria name read through `to`; `once`:
    seams onto one producer collapse to one (consumers re-listed onto a copy)."""
    if isinstance(c.get("deps"), list) and all(isinstance(x, dict) and x.get("from") for x in c["deps"]):
        c = {**c, "deps": [{**x, "from": to(x["from"])} for x in c["deps"]]}
    if not (isinstance(c.get("spec"), dict) and isinstance(c["spec"].get("criteria"), list)):
        return c
    seen, crits = set(), []
    for x in c["spec"]["criteria"]:
        if isinstance(x, dict) and x.get("depends_on"):
            if (dep := to(x["depends_on"])) in seen and once:
                continue
            seen.add(dep)
            x = {**x, "depends_on": dep}
        crits.append(x)
    return {**c, "spec": {**c["spec"], "criteria": crits}}


def _repointed(engine: Engine, parent, replaced: dict, to, leaving=frozenset()) -> list[dict]:
    """Each unsettled child standing in `parent`'s split that consumes one `replaced` takes out, named again in the same
    act with its seams read through `to` — its declared edges and the criteria whose checks read it. Left on the dropped
    producer it waited on a cancelled node and starved, a repair nobody needed. Seams onto one producer collapse to one;
    its deadline and rework bound ride as they stand (`deadlines_the_act_sets` keeps a re-issued child's that still
    fits)."""
    index = readers_index(engine.graph)
    reading = {str(t.id) for d in replaced for t in index.get(str(d), ())}
    return [_read_onto({"task_id": str(k.id), "assignee": str(k.assignee),
                        "deps": [{"from": str(e.from_id), "glue": e.glue} for e in engine.graph.declared_edges(k.id)],
                        "spec": {"criteria": task_out(k, engine, plan=False)["criteria"]}}, to, once=True)
            for k in engine.graph.get_active_children(parent.id) if str(k.id) in reading and str(k.id) not in leaving]


def _readers(engine: Engine, d: str) -> list[tuple]:
    """(node, what it reads) for each live node, not closing, whose declared edges or criteria read `d` or a node of
    its subtree — a drop cancels the subtree with it (§12.6) — looked up in `readers_index`."""
    index = readers_index(engine.graph)
    return [(t, str(x.id)) for x in engine.graph.provenance_subtree(TaskId(d)) for t in index.get(str(x.id), ())]


def _hand_over(engine: Engine, parent, replaced: dict) -> dict:
    """The admitted replacements carry on what they replace: the provenance (`record_replacement`, whence
    `carried_work`, §12.16 (ii)), and —
    a node dropped from the split above — its consumers standing there, re-admitted onto the copy by that split's holder,
    who issued it. A consumer in another branch is its own issuer's revision (§2.7, §12.10): named, never rewritten.
    {copy id: what its reply adds}."""
    out, unknown = {}, None
    for d, cid in replaced.items():
        engine.record_replacement(TaskId(cid), [d])
        out.setdefault(cid, {"replaces": engine.replaces(TaskId(cid))})
    # …each split a replaced node left, re-admitted by its holder — the replaced node's issuer, who admits the copy
    # (`_replaced`); a split closing with it re-admits nothing, its consumers closing too (§12.6)
    homes: dict = {}
    for d, cid in replaced.items():
        if str(home := engine.graph.get_task(TaskId(d)).parent_id) != str(parent.id):
            homes.setdefault(str(home), {})[d] = cid
    for home, up in homes.items():
        h = engine.graph.get_task(TaskId(home))
        if h is None or h.state in (State.CANCELLING, *TERMINAL_STATES):
            continue
        if moved := _repointed(engine, h, up, lambda r: resolved(engine, r)):
            try:
                decompose(engine, home, moved)
            except ValueError as e:
                for cid in up.values():
                    out[cid]["readers_not_moved"] = (f"{', '.join(m['task_id'] for m in moved)} still read what it "
                                                     f"replaces: {e}")
            except Undecided as u:             # …the other splits' readers are moved all the same
                unknown = (unknown or u).amid(left=[f"{', '.join(m['task_id'] for m in moved)} of {home}'s split moved to "
                                                    f"{', '.join(up.values())}, whole"],
                                              then="Read which of them still read what was replaced, and `revise` those")
    if unknown is not None:
        raise unknown
    for d, cid in replaced.items():
        home = engine.graph.get_task(TaskId(d)).parent_id
        if elsewhere := [{"task_id": str(t.id), "reads": r, "issuer": str(engine.graph.issuer_of(t.id))}
                         for t, r in _readers(engine, d) if t.parent_id != home or r != d]:
            out[cid].setdefault("readers_elsewhere", []).extend(elsewhere)
    return out


def _admitted(engine: Engine, parent, replaced: dict, admit) -> tuple[list, dict]:
    """(the children `admit` issued, what the hand-over adds to each) — handed over where the split stands and only a
    dropped child's CANCEL is not known, too: no later call would."""
    made, rest = [], None
    try:
        made = admit()
    except Undecided as u:
        if not u.whole:
            raise
        rest = u
    with amid(stands=[f"{parent.id}'s split, whole"], left=[rest.said] if rest else ()):
        more = _hand_over(engine, parent, replaced)
    if rest is not None:
        raise rest
    return made, more


def decompose(engine: Engine, parent_id: str, children: list[dict],
              mappings: Optional[list[dict]] = None,
              max_iterations: Optional[int] = None,
              accepted_risks: Optional[list] = None, risk_components: Optional[list] = None,
              drops: Optional[list] = None, unmap: Optional[list[dict]] = None, agent: str = "") -> list[dict]:
    """(Manual path — `auto_decompose` is the normal way to structure.) Break a node into children.
    `drops`: ids of live children this re-admission leaves out of the split — out of the plan at once, each cancelled
    with its subtree (§11.5, §12.6); how a split sheds a child its revised contract no longer needs. With `mappings`, `drops`
    or `accepted_risks` the re-admission may name no child (`children=[]`): the children at work are not re-issued.
    A standing child named again keeps every `spec` field left out, and is re-issued only where its contract changes;
    its `spec.accepted_risks` is its packet's pre-fill — `prefilled_accepted_risks` on `get_task`, whose
    `accepted_risks` is the register of the child's own split.
    Desugars to one ASSIGN per child. children: [{task_id, spec, assignee, covers, deadline?, max_iterations?,
    deps?, replaces?}]; an omitted assignee = `user` (you execute it yourself; name someone only to really delegate).
    `deps: [{from, glue}]` — the split's declared Dep edges into that child, whole (§15.1): the producers it waits
    for and what of their result it reads; left out, a standing child keeps the edges it has.
    `replaces: [<id>, …]` — a new child stands in for nodes dropped: by this act's `drops`, or dropped or cancelled
    already anywhere in the graph — another branch's, or beneath a node dropped with its subtree, rebuilt level by level
    (a live node moves only so, §11.5; it never changes parent). The copy carries on their committed work; the
    consumers in the replaced one's split are re-admitted onto the copy in the same act, and re-offered; one in another branch is named in the
    reply (`readers_elsewhere`, with its issuer, whose revision it is); a child of the act reading a node another
    child replaces reads the copy. Refused for a settled child (it stays where it closed; REOPEN is no way to move it),
    one replaced already, and one this node's holder did not issue. A drop nothing replaces yet names in the reply
    the nodes still reading it (`readers_of_dropped`) — to be replaced under the new level next.

    `accepted_risks` (and its STD-3 `risk_components`) is the SPLIT's register, yours as its decomposer (§9.2):
    it rides this admission, no revision of the node; each entry as `edit_accepted_risks` documents it. A child's
    `spec.covers_risks: [<component>, …]` names it the risk node of those components (CHECK-5, §9.4) — the split's
    claim, that child's whole set in this act (`[]` takes its claims back; a child whose spec does not carry the key
    keeps them): a child already at work named so keeps its contract and its work.

    The split is admitted whole (§11.5): every parent criterion MAPPED to the child that delivers it, every child
    covering one, its register given — or the admission is refused and no child is issued. Declare coverage either way: `covers: ["criterion", …]` on
    the child, or the flat `mappings=[{criterion_name, child_id}, …]`. (This text described `covers`
    while the code read only `mappings`, so a decomposition that used it came back successful with
    the mapping silently dropped, and the refusal arrived later as an unexplained coverage failure.)
    What is declared ADDS to the coverage that stands; `unmap=[{criterion_name, child_id}, …]` takes standing pairs
    out. A live child left covering nothing is an orphan and the split is refused (CHECK-1b): drop it instead. A settled
    child left covering nothing stays DONE, is consumed (§12.14), and its pinned checks leave this node's procedure — how
    its decomposer re-decomposes around a settled part whose check resolves on no delivery. Each such unmap is recorded,
    signed by you, read with the part's last re-run on this node's deliveries, and every PASS over the node carries it
    (`get_verdict`'s `checks_no_longer_run`). To stop re-running ONE check of a settled child rather than all of them, name
    it in the entry: `{criterion_name, child_id, check, reason}`, `check` an id this node's `get_task` lists under that
    criterion's `part_probes` (`<child>/…`: the child's own checks, and its settled parts' below it — how a live
    ancestor retires a nested check through a settled child whose own whole is DONE), or the child's own `probe_ids`.
    That check alone leaves this node's procedure under that criterion; the child stays mapped, DONE and as reopenable
    as before, its other checks keep running; recorded with your `reason` and carried the same way, until the child is
    reopened and settled again. Refused for a pair the split does not map, a check the child does not pin, a child not
    settled, or an entry with no reason.

    `user_said`: the person's own words, where a child re-issued here stood blocked and this is their answer to it.
    """
    if not children and not (drops or mappings or unmap or accepted_risks is not None or risk_components is not None):
        # AN EMPTY DECOMPOSITION IS NOT A MAPPING VERB. Called with `children=[]` and a `mappings=`
        # list, this returned `[]` and REPLACED the parent's whole mapping set — five criteria
        # uncovered and three children orphaned, from a call that looked like a no-op. It was the
        # only way the caller had found out of a dangling mapping, which is a different defect, now
        # closed (measured on the human door 2026-08-21).
        return {"error": f"decompose needs children, `mappings`, `drops` or a register: with none it changes no "
                         f"split. `decompose(parent_id={parent_id}, children=[], mappings=[…])` binds existing children to criteria, "
                         f"`drops=[…]` re-admits the split without children it no longer needs — the ones at work "
                         f"untouched either way — and `edit_criteria` re-authors the contract.",
                "refused": True}
    # THE SHAPE, SAID AS A REFUSAL. `children=parser` — a bare string where a list of objects goes —
    # reached the comprehension and came back as `string indices must be integers, not 'str'`: the
    # one refusal in this product that leaks an interpreter error instead of naming the way out
    # (measured on the human door 2026-08-22). Every other door answers with the shape it wanted.
    # Only the SHAPE here — a dict missing a key is a different refusal, and the one already written
    # for it names the key and points at `--help` (it reads better than anything this branch could).
    _bad = ([children] if isinstance(children, (str, bytes))
            else [c for c in children if not isinstance(c, dict)])
    if _bad:
        _shape = ("[{'task_id': <id>, 'spec': {'description': …, 'criteria': "
                  "[{'name': …, 'description': …}]}, 'assignee': <who>, "
                  "'covers': [<parent criterion>]}]")
        return {"error": (f"decompose needs `children` as a LIST OF OBJECTS, one per child: "
                          f"{_shape}. Got: {_bad[0]!r}. On the CLI a nested value is passed as "
                          f"JSON, or from a file with `children=@children.json`."),
                "refused": True}
    # …AND WHAT A CHILD REPLACES, read before anything is written: its consumers standing in this split are named again
    # in the same act, onto it — unless the caller names them itself
    _parent = engine.graph.get_task(TaskId(parent_id))
    replaced = _replaced(engine, _parent, children, {str(d) for d in (drops or ())}) if _parent is not None else {}
    # …AND EVERY PRODUCER A CHILD NAMES IS READ AS WHAT STANDS FOR IT NOW: a node this act replaces, its copy; one an
    # earlier act replaced, the end of its chain (`resolved`) — dependent children moved in one act or in several read
    # each other's copies, not what they left
    to = lambda r: replaced.get(str(r)) or resolved(engine, r)
    children = [_read_onto(_left_out(engine, c, to, parent_id), to) for c in children]
    fresh = {str(c["task_id"]) for c in children if engine.graph.get_task(TaskId(str(c["task_id"]))) is None}
    # …and the consumers standing in this split — the dropped node's own, or copies moved under this level before it
    own = {str(c["task_id"]) for c in children}
    if replaced:
        children = [*children, *(k for k in _repointed(engine, _parent, replaced, to, frozenset(map(str, drops or ())))
                                 if k["task_id"] not in own)]
    # THE DEADLINE RIDES ALONG. `decompose_task` takes `(id, spec, assignee)` OR
    # `(id, spec, assignee, deadline)`, and this always built the three-tuple — so no child created
    # by the product's own decomposition verb could carry one, and CHECK-3 answered
    # `met — "no child deadlines"` on EVERY decomposition the product builds. A check whose subject
    # cannot exist is vacuously true, which is not a check (audited 2026-09-05, F3). The engine's
    # docstring already named the consequence; what was missing was the field reaching it.
    # Its absence stays silent, by the same rule as everywhere else: a plan that declares no
    # deadlines is not thereby defective (`formal/README.md` #6). What changes is that a plan which
    # DECLARES one is no longer quietly stripped of it.
    stands = engine.split_as_it_will_stand(_parent)["children"] if _parent is not None else {}
    kids = [(TaskId(c["task_id"]), _named_spec(engine, c),
             # …an executor left out is unstated: a child of the split as it will stand keeps the one it has
             None if not c.get("assignee") and (stands.get(str(c["task_id"])) or {}).get("executor")
             else engine.del_by_mode(parent_id, c.get("assignee")),
             _deadline(c.get("deadline"), engine.graph), c.get("max_iterations"))
            for c in children]
    declared = [CriterionMapping(name, TaskId(c["task_id"]))
                for c in children for name in (c.get("covers") or ())]
    # …and the components a child is the risk node for, where its spec's `covers_risks` names them, empty included:
    # its whole set in this act, the split's claim, never written into the child's packet (§9.4, §11.5)
    risks = {str(c["task_id"]): c["spec"]["covers_risks"] or () for c in children if "covers_risks" in c["spec"]}
    # THIS VERB ADDS CHILDREN; IT DOES NOT RE-AUTHOR THE PARENT'S COVERAGE: the pairs it names are added to the split as it
    # will stand and `unmap` takes pairs out of it (`admission.made_over`) — read off the graph whole, the coverage this
    # verb sent unmapped what only a held draft carried, and a pair standing only there could not be taken out. Removing a
    # pair is said, never implied by omission: `unmap` (the split's own act, §11.5) or `edit_criteria`.
    maps = [CriterionMapping(m["criterion_name"], TaskId(m["child_id"])) for m in (mappings or [])] + declared
    unmapped = tuple((str(m.get("criterion_name")), str(m.get("child_id"))) for m in unmap or () if not m.get("check"))
    retire = tuple((str(m.get("criterion_name")), str(m.get("child_id")), str(m["check"]), str(m.get("reason") or ""))
                   for m in unmap or () if m.get("check"))
    # The rework bound rides the ASSIGN of every child: §12.4 bounds the DELIVER→FAIL loop and
    # §12.15 states no failure mode pins the number, so it is a term of the CONTRACT chosen per
    # decomposition — not a property of whichever process happens to be serving.
    register = (Register(_accepted_risks_from(accepted_risks or []), tuple(risk_components or ()))
                if accepted_risks is not None or risk_components is not None else None)
    # …each edge names a producer that is a node, or one this act creates; one producer named twice is one edge, its
    # glue the later statement's — as a re-statement across acts reads (`mutations.declare`)
    _named = {str(c["task_id"]) for c in children}
    if _bad := [f"{c['task_id']} ← {x.get('from')!r}" for c in children for x in (c.get("deps") or ())
                if not isinstance(x, dict) or not x.get("from")
                or (str(x["from"]) not in _named and engine.graph.get_task(TaskId(str(x["from"]))) is None)]:
        return {"error": f"`deps` names no producer, or one that is no node of the graph nor of this act: "
                         f"{', '.join(_bad)} — each edge is {{from: <producer id>, glue: <what is read>}}",
                "refused": True}
    deps = {str(c["task_id"]): tuple(DepEdge(TaskId(f), TaskId(str(c["task_id"])), glue=g) for f, g in
                                     {str(x["from"]): str(x.get("glue") or "") for x in c["deps"] or ()}.items())
            for c in children if "deps" in c}
    made, more = _admitted(engine, _parent, replaced, lambda: engine.decompose_task(
        TaskId(parent_id), kids, maps, max_iterations, register=register, unmap=unmapped, retire=retire, whole=False,
        drops=tuple(TaskId(str(d)) for d in (drops or ())), deps=deps or None, covers_risks=risks,
        replaces={c: [d for d, k in replaced.items() if k == c] for c in set(replaced.values())}))
    out = [{**o, **more.get(str(o["id"]), {})} for o in (task_out(t, engine, plan=False) for t in made)]
    # …and a drop no copy replaces yet names who still reads it: the copy that takes them over is the next act's
    # …or a child of this act still names, its chain ending on a node dropped and replaced by none
    dead = [(str(t.id), p) for o in out if (t := engine.graph.get_task(TaskId(str(o["id"])))) is not None
            for p in producers_of(t.spec, engine.graph.declared_edges(t.id))
            if (n := engine.graph.get_task(TaskId(p))) is not None and n.state in (State.CANCELLING, State.ABANDONED)]
    if waiting := [{"dropped": str(d), "reads": r, "task_id": str(t.id), "issuer": str(engine.graph.issuer_of(t.id))}
                   for d in drops or () if str(d) not in replaced for t, r in _readers(engine, str(d))] + [
            {"dropped": p, "reads": p, "task_id": cid, "issuer": str(engine.graph.issuer_of(TaskId(cid)))}
            for cid, p in dead]:
        new = [o for o in out if str(o["id"]) in fresh]
        for o in new:
            o["readers_of_dropped"] = waiting
        out += [] if new else [{"readers_of_dropped": waiting}]
    return out


#: The closed sets a verb's string parameters accept, as DATA — keyed by VERB and parameter, never by
#: parameter alone. The refusals name them perfectly and the docstrings spell them out, but both are
#: prose, so a caller building against the catalogue had to parse English or be refused once per verb
#: (HTTP door, 2026-09-02: a tester silently no-op'd five edits before a refusal told them).
#:
#: Keyed by verb because the same NAME is not the same set: `signal`'s `reason` is free text — why a
#: node is blocked or cancelled — while `revise`'s is the §15.4 causal type. Keying by name alone
#: made the catalogue tell callers that a BLOCK reason must be one of four words, which is exactly
#: the kind of confident falsehood this whole surface exists to stop emitting.
#:
#: Values derived from the enums that enforce them, so a member added to the vocabulary cannot fail
#: to appear here.
_REVISION_REASONS = [r.name.lower() for r in RevisionReason]
_VERDICT_WORDS = [str(Verdict.PASS), str(Verdict.FAIL)]
PARAM_CHOICES = {
    "edit_criteria": {"reason": _REVISION_REASONS},
    "reassign": {"reason": _REVISION_REASONS},
    "revise": {"reason": _REVISION_REASONS},
    "record_verdict": {"verdict": _VERDICT_WORDS},
    "signal": {"self_validation": _VERDICT_WORDS},   # `reason` here is FREE TEXT — see above
    "dispute_finding": {"kind": list(ANSWER_KINDS)},     # …an undecided obligation's answer, by its kind (§9.7)
}


def _reason_from(reason: Optional[str]):
    """§15.4 causal typing at the transport boundary: an optional reason string → RevisionReason.
    Unknown strings are refused loudly (a mistyped reason silently untyped would corrupt q_T/q_Del)."""
    if not reason:
        return None
    try:
        return RevisionReason[reason.upper()]
    except KeyError:
        valid = ", ".join(r.name.lower() for r in RevisionReason)
        raise ValueError(f"unknown revision reason {reason!r} — valid: {valid}")


def _contract_moved_under_you(before, expect_criteria) -> Optional[dict]:
    """Refuse a WHOLESALE replacement written against a contract that has since changed.

    `revise` and `edit_criteria` are read-modify-write by construction: a caller reads the node,
    edits the set it saw, and sends the whole thing back. Nothing checked that the set it saw is
    still the set that is there — so a concurrent author (the dispatcher's own `auto_decompose`
    refining in the background is the ordinary case) has its criteria overwritten by a caller who
    never knew they existed. This is what wave 26's "`project()` truncates the criteria" turned out
    to be when it was probed: the projection showed all seventeen, and five were written between the
    reader's read and their edit (2026-09-06).

    Opt-in, and keyed on the NAMES a caller actually reads: `expect_criteria=[…]` says "these are
    the criteria I saw". No argument = the old behaviour, because a caller authoring a fresh
    contract has nothing to have read.
    """
    if expect_criteria is None or before is None:
        return None
    seen = {str(c.get("name") if isinstance(c, dict) else c) for c in expect_criteria}
    now = {c.name for c in before.spec.criteria}
    if seen == now:
        return None
    _added, _gone = sorted(now - seen), sorted(seen - now)
    return {"refused": True, "contract_moved": True,
            "you_expected": sorted(seen), "it_now_carries": sorted(now),
            **({"added_since_you_read": _added} if _added else {}),
            **({"gone_since_you_read": _gone} if _gone else {}),
            "error": (f"the contract changed after you read it, and this call REPLACES the whole "
                      f"set — sending it would drop "
                      + (f"{', '.join(_added)} (added since)" if _added else "nothing that was added")
                      + (f" and re-add {', '.join(_gone)} (removed since)" if _gone else "")
                      + f". Read the node again, merge what you meant to change into the set it "
                        f"carries now, and re-send with the new `expect_criteria`.")}


_CARRY_THE_REST = ("(unchanged is fine), or the verb that carries one: `edit_criteria`, `edit_accepted_risks`, "
                   "`edit_scope`, `reassign`")


def _would_delete(t, spec: dict, verb: str, rest: str = _CARRY_THE_REST, absent_only: bool = False) -> Optional[dict]:
    """The refusal of a WHOLE contract that omits what the node holds — a key omitted is a key removed. `absent_only`:
    a register or scope sent empty is meant (a dispute's answer dropping an entry has no other act to say it in); the
    criteria never — a packet over none is no contract (§2.2)."""
    if not (_loses := [name for name, key in (("criteria", "criteria"), ("ACCEPTED_RISKS", "accepted_risks"),
                                              ("STD-3 risk_components", "risk_components"), ("scope", "scope"))
                       if getattr(t.spec, key, ())
                       and (key not in spec if absent_only and key != "criteria" else not spec.get(key))]):
        return None
    return {"error": f"this would DELETE {', '.join(_loses)} from {t.id}: {verb} installs the WHOLE contract, a key "
                     f"omitted removed — pass them as `get_task` reads them, the packet's as `prefilled_accepted_"
                     f"risks` and `packet_risk_components` {rest}",
            # `refused` = the verb did not act (the marker the HTTP door reads for its status). A verb's other
            # `{error: …}` answers report an OUTCOME — `signal` reaching the FSM and being told no is a successful
            # call — and stay 200.
            "refused": True, "would_delete": _loses}


def revise(engine: Engine, task_id: str, spec: Optional[dict] = None, agent: str = "",
           reason: Optional[str] = None,
           expect_criteria: Optional[list] = None,
           deadline: Optional[str] = None,
           max_iterations: Optional[int] = None,
           block_sources: Optional[list] = None, block_refuted: bool = False,
           justification: Optional[str] = None) -> Optional[dict]:
    """Revise a node's whole spec. Canon v3.7 Inv-1: a spec change = re-ASSIGN under the SAME id → OFFERED
    (NOT a CANCEL — no cascade, no tombstone; the executor re-ACCEPTs the new contract). The subtree is
    RETAINED (revision ≠ abandonment); if a criteria change strands a child's coverage it shows up as a
    CHECK-1/CHECK-1b failure to resolve.
    `reason` (optional, §15.4): why the revision — spec_defect (criteria were wrong; counts in q_T) |
    scope_expansion (sanctioned §15.4; never counts) | capability_mismatch | other.
    `justification`: why, in your own words — the re-ASSIGN's reason, logged with it (§11.3). Every revision verb takes
    it; none asks for the person's words, recorded beside it where he said them (`user_said`).

    **WHOLE means whole: a key you omit is a key you DELETE.** Passing `{description: …}` alone
    wipes the criteria, the ACCEPTED_RISKS, the scope and every criterion→child mapping — measured
    2026-08-21, where the reply looked like an ordinary success and the loss surfaced later as two
    failing checks. So an omission that would DESTROY something is refused here and named; pass the
    field (even unchanged) to mean it, or use the verb that carries the rest: `edit_criteria`,
    `edit_accepted_risks`, `reassign`. The `name`, a label and no part of the contract, is carried where omitted.

    `expect_criteria=[<the names you read>]` makes the replacement CONDITIONAL: if the contract
    moved between your read and this call — a background `auto_decompose` refining it is the
    ordinary case — the call is refused and names what changed, instead of silently dropping work
    you never saw.

    A revision of a BLOCKED node may answer its block as RESOLVE_BLOCK does (§15.5): `block_sources` = the
    prerequisites you confirm (the rest refuted), `block_refuted=true` = none was a real prerequisite. Unanswered,
    the block's records close and still count in q_Dep."""
    t = engine.graph.get_task(TaskId(task_id))
    if t is None:
        return {"error": f"unknown task {task_id}"}
    if (_moved := _contract_moved_under_you(t, expect_criteria)):
        return _moved
    # A REVISION THAT CHANGES ONLY A NON-SPEC PACKET FIELD NEEDS NO SPEC. The bound and the deadline
    # are packet fields like the criteria (Inv-1), and the issuer of an ESCALATED node most often
    # means exactly one of them — "the forecast was short, take more attempts". Demanding the whole
    # contract back to say that made the move the product ITSELF names unreachable: `revise` had no
    # `max_iterations` at all, and passing it inside `spec` was accepted and did nothing.
    if spec is None:
        if max_iterations is None and deadline is None:
            return {"refused": True,
                    "error": (f"`revise` needs either the new `spec` (the WHOLE contract) or a packet "
                              f"field to change on its own — `max_iterations` or `deadline`. To change "
                              f"one part of the contract and carry the rest, use `edit_criteria` or "
                              f"`edit_accepted_risks`.")}
    if isinstance(spec, dict) and (_loses := _would_delete(t, spec, "`revise`")):
        return _loses
    # spec=None carries the node's OWN contract unchanged — the bound-only revision above; a name omitted is carried, a
    # label is no part of the contract a revision replaces (tr-5: it was wiped, the answer a success)
    return task_out(engine.revise(TaskId(task_id),
                                   _spec_from({"name": t.spec.name, **spec}) if spec is not None
                                   else engine.packet_of(t, agent or caller_id()),
                                   AgentId(agent or caller_id()),
                                   reason=_reason_from(reason), deadline=_deadline(deadline, engine.graph),
                                   max_iterations=max_iterations, block_sources=tuple(block_sources or ()),
                                   block_refuted=block_refuted, said=PERSONS_WORDS.get(), words=justification),
                   engine, plan=False)


def edit_accepted_risks(engine: Engine, task_id: str, accepted_risks: list,
                        agent: str = "", risk_components: Optional[list] = None,
                        register: Optional[str] = None, justification: Optional[str] = None) -> Optional[dict]:
    """Replace a node's ACCEPTED_RISKS (the RISK register: events with a materialization P — a scope
    boundary has no P and belongs in `scope`, via `edit_scope`, not here). Whose word it is decides where it lands:
    the node's Del — its decomposer — writes the SPLIT's register, admitted with the split, no revision (§9.2, §11.5);
    its issuer writes the packet's pre-filled ACCEPTED_RISKS, a revision the executor re-accepts (§10.1, §12.3). Each item:
    {item, predictability: STATISTICAL|EXTRAORDINARY, p: in (0, 1], impact, justification, invalidation_condition,
    component: the STD-3 component it accepts as a group, if any} — every field is mandatory per factor on a
    decomposed node (CHECK-4), and the register carries the split's own denial by S as one more entry:
    {denial: true, p: the recorded refutation rate of comparable splits, else your estimate, justification} (§9.5).
    `risk_components`: the same register's STD-3 components — the grouping its entries accept (§9.4), so this verb is
    theirs too; omitted, they stay as they are, `[]` removes them.
    `register`: "packet" | "split" — which of the two it writes, each still refused to the wrong role. Omitted, the one
    the caller signs, the split's first (`moves.register_meant`, the rule the doors and `available_actions` read); so
    where the caller holds both — the issuer being the node's own Del over a split (a self-issued root, every split
    below a node he holds) — the packet's pre-fill is reached only by naming it (§12.16 (ii)). `available_actions.registers` lists
    each register the node has with its signer."""
    agent = agent or caller_id()
    if (was := engine.graph.get_task(TaskId(task_id))) is None:
        return {"error": f"unknown task {task_id}"}
    items = _accepted_risks_from(accepted_risks)
    comps = None if risk_components is None else tuple(risk_components)
    if register not in (None, "packet", "split"):
        return {"refused": True, "error": f"`register` is \"packet\" or \"split\", not {register!r}"}
    if (meant := register_meant(engine, task_id, agent, register)) is None:
        return {"refused": True, "error": f"'{task_id}' has no split, so no split's register (a leaf's is vacuous, §9.2): "
                                          f"its one register is {REGISTER_SAID['packet']}, "
                                          f"'{registers(engine, task_id)['packet']}''s"
                                          + register_lift(engine, task_id, agent, register)}
    decomposer = meant[0] == "split"
    out = task_out(engine.admit_register(TaskId(task_id), Register(items, register_of(was).components if comps is None
                                                                    else comps), AgentId(agent))
                    if decomposer else engine.edit_accepted_risks(TaskId(task_id), items, AgentId(agent), comps,
                                                                   words=justification),
                   engine, plan=False)
    if isinstance(out, dict):
        # THE REGISTER AS RECORDED, not just the item texts. The node projection carries each risk's
        # `item` alone, so a person who classified one as STATISTICAL with a justification and an
        # invalidation condition — the classification CHECK-4 demands — got back the sentence they
        # started from and no way to see whether the rest of it landed (walked by hand 2026-08-21).
        t = engine.graph.get_task(TaskId(task_id))
        out["accepted_risks_recorded"] = [
            n.to_dict()
            for n in ((register_of(t).items if decomposer else t.spec.accepted_risks) if t is not None else ())]
        out["written_as"] = REGISTER_SAID[meant[0]]
        out = _said_state_change(engine, task_id, was.state if was is not None else None, out)
    return out


def edit_scope(engine: Engine, task_id: str, scope: list, agent: str = "",
               justification: Optional[str] = None) -> Optional[dict]:
    """Replace a node's declared SCOPE BOUNDARIES — capabilities the goal deliberately does NOT
    include — carrying the rest of the spec. RMW over revise.

    §9.2 draws the line this verb exists for: ACCEPTED_RISKS holds uncertain EVENTS with a
    materialization P; a scope boundary has no P (its `estimate` field would be vacuous, breaking
    the roll-up), so it is objectified ON THE GOAL instead — visible in the graph rather than an
    implicit absence. The doctrine was already in the product and pointed two ways: the decomposer
    writes such an exclusion to `scope`, while this door's neighbour told a caller to put it in the
    goal's criteria, and there was no verb that could reach `scope` at all except a wholesale
    `revise`. One concept, one destination, one door.
    """
    agent = agent or caller_id()
    was = engine.graph.get_task(TaskId(task_id))
    if was is None:
        return {"refused": True, "error": f"unknown task {task_id}"}
    if not isinstance(scope, (list, tuple)):
        return {"refused": True,
                "error": "`scope` is a LIST of excluded capabilities (each a line saying what is "
                         "out and why it is safely out), not a " + type(scope).__name__}
    items = tuple(str(x.get("item", "")) + (f" — {x['why_out']}" if x.get("why_out") else "")
                  if isinstance(x, dict) else str(x) for x in scope)
    spec = engine.packet_of(was, agent)     # …made over the version he holds at the bar, as every packet door is
    out = task_out(engine.revise(
        TaskId(task_id),
        dataclasses.replace(spec, scope=items),
        # …typed by what it does: an exclusion lifted widens the work (§15.4 scope_expansion); one added narrows it,
        # which is no expansion — typed so, a revision's cause would be false on the record (§16.9 exc. 7)
        AgentId(agent), reason=_reason_from("scope_expansion" if set(spec.scope) - set(items) and not set(items) - set(spec.scope)
                                            else "other"), words=justification), engine, plan=False)
    if isinstance(out, dict):
        t = engine.graph.get_task(TaskId(task_id))
        out["scope_recorded"] = list(t.spec.scope) if t is not None else []
        out = _said_state_change(engine, task_id, was.state, out)
    return out


def edit_criteria(engine: Engine, task_id: str, criteria: list[dict], agent: str = "",
                  reason: Optional[str] = None, accept_coverage_loss: bool = False,
                  expect_criteria: Optional[list] = None, justification: Optional[str] = None) -> Optional[dict]:
    """Replace a node's criteria, carry the rest. RMW over revise. The node's Dep edges are no criteria and stand
    (`remove_dependency` cuts one); a criterion whose check reads a producer's result names it in `depends_on`.
    `reason` (optional, §15.4): spec_defect = the criteria were WRONG (counts in q_T) |
    scope_expansion = sanctioned growth of the goal (§15.4; never counts) | other.

    A contract change is a REVISION (Inv-1, §12.3): the node re-enters at OFFERED so its executor
    consents to the new contract, and the Level-2 verdict over its OWN split is staled by the edit, its
    parent's not (§12.10). Both are canon, and neither was said — a person watched a node they had just been working go from
    EXECUTING back to OFFERED with nothing in the reply about it (measured 2026-08-21).

    `expect_criteria=[<the names you read>]` makes the replacement CONDITIONAL: the call is refused,
    naming what moved, if the set changed after you read it (read-modify-write with no version check
    is how a concurrent author's criteria get dropped by a caller who never saw them)."""
    # WHO IS ASKING, when they do not say. There is no `whoami` on this door and no default was
    # named anywhere, so a person answered "edit_criteria needs agent" by guessing a name that
    # happened to work (measured 2026-08-21). The caller's standing identity is the answer the
    # agent door has always used; a person naming themselves still overrides it.
    agent = agent or caller_id()
    # …THROUGH THE OWNER OF THE RULE, not a second spelling of it. `TaskId` is a string alias, so
    # `TaskId(["a", "b"])` hands the list straight back: this door accepted the very value
    # `_spec_from` refuses, the DAG check then raised `unhashable type: 'list'` inside the event
    # loop, and the loop died with it (agent door, 2026-09-02 — the project could not be repaired
    # from any verb afterwards, and every one of them blamed the FSM).
    try:
        crits = tuple(Criteria(c["name"], c.get("description", ""), depends_on=_dep_of(c),
                               check=_checks_of(c),
                               composition=str(c.get("composition", "") or ""), asked=c.get("asked") or None)
                      for c in criteria)
    except (ValueError, KeyError, TypeError) as ex:
        return {"refused": True, "error": str(ex)}
    before = engine.graph.get_task(TaskId(task_id))
    if (_moved := _contract_moved_under_you(before, expect_criteria)):
        return _moved
    was = before.state if before is not None else None
    _had = tuple((c.name, c.description) for c in before.spec.criteria) if before is not None else ()
    # …and the COVERAGE as it stands now, copied out. `before` is the live Task the engine mutates in
    # place, so reading its mappings after the call reads the post-edit state and reports no loss.
    _had_map = tuple((m.criterion_name, str(m.child_id))
                     for m in ((before.criterion_mappings or ()) if before is not None else ()))
    # WHAT THE EDIT DROPS IS SAID, AND IT CAN BE PUT BACK: a mapping is the split's (§2.4), so `map_criterion` re-makes
    # it onto any active child, a passed one included — the refusal that stood here ("a finished node's contract
    # cannot take a new `covers`") read the mapping as the child's contract (critic r15). `accept_coverage_loss` is
    # accepted and no longer needed.
    out = task_out(engine.edit_criteria(TaskId(task_id), crits, AgentId(agent),
                                         reason=_reason_from(reason), said=PERSONS_WORDS.get(), words=justification),
                   engine, plan=False)
    # WHAT THIS REPLACED, IN THE REPLY. The verb REPLACES the set — that is its contract — and the
    # answer showed only the new one, so five authored criteria vanished in a call whose reply said
    # nothing about them, with no history verb to recover from: the caller had to invent a contract
    # from the node's description (measured on the human door 2026-08-22). The old set is in the
    # log (Inv-7) and now in the reply, which is where a mistaken call is read.
    # …AND WHAT SURVIVED IS READ OFF THE RESULT, not off the request: computed from what the caller sent, the
    # reply announced a removal that had not happened (CLI door, 2026-09-02).
    _kept = {c.get("name") for c in (out.get("criteria") or ())} if isinstance(out, dict)         else {c["name"] for c in criteria}
    # …AND WHAT THE EDIT LEFT UNCOVERED, in the same breath. Replacing the set dangles every mapping
    # it does not re-name: a caller who added five criteria to a root found — one paid review round
    # later, from a `CHECK-1:coverage` line in a raw body — that all six were unmapped, including the
    # ones they had not touched (agent and HTTP doors, 2026-09-02, five rebuild calls each). The verb
    # that creates the obligation is the one that has to name it, and `map_criterion` already speaks
    # this vocabulary (`still_uncovered`), so the answer is the same word in both places.
    # …AND WHAT COVERAGE THIS CALL DROPPED. A criterion the new set does not name takes its mapping with
    # it — correctly, the criterion is gone — and while `map_criterion` read a `covers` as the child's
    # revision, a mapping onto a terminal child could not be re-made at all (it can now: the mapping is the
    # split's, §2.4 — critic r15). Measured on the MCP door
    # 2026-09-02: a caller replaced ten criteria with one, restored the ten verbatim, and was left
    # with a DONE/PASS root carrying a permanent CHECK-1 coverage failure and no way back. The reply
    # said what was newly uncovered and never that anything had been LOST.
    # Computed from the REQUEST, not from the graph afterwards: the pruning rides the revision's
    # ASSIGN through the event loop, so reading the node back inside this verb sees the mappings
    # still standing and reports no loss at all. What is decidable here and now is the definition —
    # a mapping whose criterion the new set does not name is a mapping that is going.
    _kept_names = {c["name"] for c in criteria}
    _going = [(c, k) for c, k in _had_map if c not in _kept_names]
    _after = engine.graph.get_task(TaskId(task_id))
    if _after is not None and isinstance(out, dict):
        if _lost := sorted(f"{c} -> {k}" for c, k in _going):
            out["coverage_dropped"] = _lost
            out["coverage_dropped_note"] = (
                f"{len(_lost)} criterion→child mapping(s) went with the criteria this call replaced; "
                f"`map_criterion` can re-make them onto the children still in the split, a passed one included.")
        # …over the split as it stands: a pair onto a cancelled child is history the revision keeps (§11.5), no cover
        _covered = {m.criterion_name for m in standing_split(engine.graph, _after)[0].criterion_mappings}
        if _uncovered := [c.name for c in _after.spec.criteria
                          if c.name not in _covered]:
            if engine.graph.get_active_children(TaskId(task_id)):
                out["still_uncovered"] = _uncovered
                out["still_uncovered_note"] = (
                    f"{len(_uncovered)} criterion(s) of this node are covered by no child now — "
                    f"replacing the set dangles the mappings it does not re-name. One `decompose("
                    f"parent_id={task_id}, children=[], mappings=[…])` binds them all (`map_criterion` binds one where it is the "
                    f"only hole); until then CHECK-1 holds the "
                    f"plan and execution is not admitted.")
    if (_gone := [f"{n}: {d}" for n, d in _had if n not in _kept]) and isinstance(out, dict):
        out["removed"] = _gone
        out["removed_note"] = (f"{len(_gone)} criterion(s) are no longer in this contract. "
                               f"`edit_criteria` REPLACES the set — to put one back, include it in "
                               f"the next call; the previous versions stay in the log (Inv-7).")
    return _said_state_change(engine, task_id, was, out)


def _cycle_closed_by(engine: Engine, task_id: str) -> Optional[str]:
    """Did this BLOCK name a producer that already waits on the blocked node — and what that costs.

    The record is PROVISIONAL (§11.3/§15.5): it enters E_Dep only on its issuer's confirmation, and a
    confirmed one that would close a cycle is not adopted. The engine used to run CHECK-2 over it, so the
    parent's plan went red and every sibling froze (human door 2026-08-22; AUTO json_parser 2026-09-25).
    What stays true is that no wait ends this one — so the sender is told, at the signal that found it."""
    if not (order := engine.order_refuted_by(TaskId(task_id))):
        return None
    return (f"this BLOCK names a producer that cannot finish before it: {order}. The record is provisional — "
            f"not an edge of the plan's Dep, so no sibling stops — but no wait resolves it: this node's issuer "
            f"answers the block (refutes what it names, re-issues the node, or closes it), or the split is "
            f"reshaped — or `remove_dependency` drops a declared seam that runs the wrong way.")


def _said_state_change(engine: Engine, task_id: str, was, out: Optional[dict]) -> Optional[dict]:
    """Name a state change the caller did not ask for, on the reply that caused it.

    A revision (Inv-1) sends the node back to OFFERED for its executor's consent, and an edit to a
    node's contract stales the Level-2 verdict over its own split (§9.1). Both are correct and both were silent, so the
    node simply appeared to have moved on its own."""
    if not isinstance(out, dict) or was is None or out.get("state") == was.name:
        return out
    out["state_changed"] = (
        f"{was.name} → {out.get('state')}: a contract change is a REVISION (Inv-1, §12.3), so the "
        f"node re-enters at OFFERED and its executor consents again — signal ACCEPT to put it back "
        f"to work; the subtree is retained.")
    if was.name in ("DONE", "ABANDONED"):
        # …AND WHAT IT COST, when the node was FINISHED. Editing the contract of a settled node is a
        # reopen with a new contract (R′, §12.14): it spends a reopen and its verdict is GONE, to be
        # re-earned by fresh contact. Measured on the human door 2026-08-21 — a passed child was
        # dropped back to OFFERED by an edit, and the recovery cost a plan review, seven disputes, a
        # re-delivery and two validations. `reopen` says this; the edit that does the same did not.
        out["state_changed"] += (
            f" This node was {was.name}: editing a settled contract is a REOPEN with a new one, so "
            f"its verdict is GONE (§12.14 — re-earned by fresh contact, never carried forward) and a "
            f"reopen is spent.")
    if engine.graph.get_active_children(TaskId(task_id)):
        out["state_changed"] += (" The edit also STALES the plan's Level-2 verdict — "
                                 f"review_decomposition(task_id={task_id}) before its children can start "
                                 "(§9.1).")
    return out


def reassign(engine: Engine, task_id: str, assignee: Optional[str] = None,
             reason: Optional[str] = None, agent: str = "", issuer: Optional[str] = None,
             justification: Optional[str] = None) -> Optional[dict]:
    """Change a node's executor (Del). Canon Inv-1 fixes Del at ASSIGN → a change = revision: re-ASSIGN
    (same id) carrying the new executor (the issuer acts; the subtree is retained — no cascade).
    `reason` (optional, §15.4): capability_mismatch = the executor could not do the work (the only Del change
    q_Del counts) | other (load/handoff). The type is the issuer's (§15.6 dial 3): untyped, q_Del does not count it.
    DELEGATING work to a registered executor is `other`: nobody failed at anything, and typing it as
    a capability mismatch would charge q_Del for an ordinary hand-off (measured 2026-08-21 — a caller
    reached for the nearest-looking value and stopped to reason it out).
    `issuer` on a goal's root, with no `assignee`: who ACCEPTS the running goal — `user` (the person) or `system` (the
    system party for him) — moved by the person's own act, logged where it moved: `reassign` on a root is its issuer's
    move, so the door takes it signed by the person alone, the system party's included (`Engine.answers_for`); the
    goal's holder and parts stay (`Engine.hand_the_goal`)."""
    if issuer is not None:
        if assignee is not None:
            raise ValueError("`issuer` moves who accepts the goal, `assignee` who holds a node: one act at a time")
        return engine.hand_the_goal(TaskId(task_id), issuer, caller_id())
    if not assignee:
        raise ValueError("name the node's new executor (`assignee`), or — on a goal's root — who accepts it (`issuer`)")
    was = str(engine.graph.get_task(TaskId(task_id)).assignee or "") if engine.graph.get_task(TaskId(task_id)) else ""
    named = engine.named_checker(TaskId(task_id))
    out = task_out(engine.reassign(TaskId(task_id), AgentId(assignee),
                                    reason=_reason_from(reason), words=justification), engine, plan=False)
    # …AND WHO CHECKS IT, WHERE THE NEW DEL MOVED IT: a named checker made its executor checks nothing of its own (§10.3),
    # and its issuer's appointment stands again once it no longer executes it — said, never silent either way
    if isinstance(out, dict) and (now := engine.named_checker(TaskId(task_id))) != named:
        out["checker"] = (f"{named}'s appointment to check {task_id} lapses while it executes it — its own check is no "
                          f"check (§10.3); {engine.checker(TaskId(task_id))} checks it meanwhile" if now is None else
                          f"{now}'s appointment to check {task_id} stands again: it no longer executes it — its "
                          f"issuer's appointment, changed by `set_checker`")
    # Say what the untyped act counts as, at the moment of the act: q_Del counts a capability mismatch only where its
    # issuer typed one (§15.4, §15.6 dial 3), so an executor that could not do the work, left untyped, goes uncounted.
    if isinstance(out, dict) and reason is None and was and was != str(assignee):
        out["not_counted_in_q_Del"] = (
            f"Del changed {was} → {assignee} with no reason given, so q_Del does not count it: it counts a "
            f"reassignment typed reason='capability_mismatch' — say that if {was} could not do the work; "
            f"a hand-off is reason='other'.")
    return out


def _reopen_gate(engine: Engine, t) -> Optional[dict]:
    """Why the R′ edge is closed on this node — or None when it is open (§12.14).

    Asked by `reopen`, which refuses in these words, and by the affordance surface, which must not
    OFFER the ASSIGN that carries a reopen while the gate is shut. The FSM refuses it either way, in
    the generic words of a guard ("the precondition does not hold"), which is what this exists to
    replace.""" 
    if t.state.name not in ("DONE", "ABANDONED"):
        return {"error": f"{t.id} is {t.state.name} — reopen is for a node that FINISHED "
                         f"(DONE or ABANDONED). A node still in play is moved by its own signals, "
                         f"and its contract by `revise`.",
                "state": t.state.name}
    # WHICH GATE, IN THE ENGINE'S WORDS: the issuing condition (§12.7) and the finality gate (§12.14) are the engine's
    # (`Engine.reopen_refusal`); this verb kept its own copy of both, and `reopen` threw where the engine refused a case
    # the copy did not know (outside review, 2026-09-23; ortho audit, D-F1).
    if why := engine.reopen_refusal(t.id):
        return {"error": why, "consumed": engine.graph.is_consumed(t), "reopens": t.reopens, "max_reopens": t.max_reopens}
    return None


def reopen(engine: Engine, task_id: str, agent: str) -> Optional[dict]:
    """Reopen a DONE/ABANDONED node back to OFFERED under its standing contract (R′, §12.14) — the verdict
    is RE-EARNED by fresh contact, never resurrected. Double-gated by the engine: the node must not be
    CONSUMED since it settled (its parent delivered over it / a Dep-consumer worked on it / a re-admission
    covered around it / the parent's version maps it to nothing — once logged, standing) and reopens must remain (max_reopens, default 1). A consumed terminal is
    finally locked — recover by re-decomposition, not reopen."""
    t = engine.graph.get_task(TaskId(task_id))
    if t is None:
        return {"error": f"unknown task {task_id}"}
    # ASK THE TWO GATES BY NAME, before the FSM refuses the edge without saying which one bit. The
    # engine's generic refusal named the wrong verb ("revise"), offered a three-way disjunction of
    # possible reasons, and — over HTTP — arrived as JSON quoted inside JSON. Measured live: a person
    # could not tell "this node is locked forever" from "you sent it wrong". Each branch here says
    # what is true of THIS node and what the recovery actually is.
    if (shut := _reopen_gate(engine, t)) is not None:
        return shut
    was = t.state.name, (t.done_reason.name if t.done_reason else None)
    out = task_out(t := engine.reopen(TaskId(task_id), AgentId(agent)), engine) or {}
    # SAY WHAT WAS DESTROYED. R′ drops the verdict by design — it is re-earned by fresh contact —
    # but the reply was an undifferentiated task dump, and a person who ran this to SEE whether it
    # would be refused found their finished root back in OFFERED, one reopen spent, with nothing in
    # the answer saying so. Measured 2026-08-20: it cost the run a re-accept, a re-delivery and a
    # paid re-validation to get back where it had been.
    out["reopened"] = (f"{task_id} was {was[0]}"
                       + (f"/{was[1]}" if was[1] else "")
                       + f" and is now OFFERED — that verdict is GONE (§12.14: a reopened node "
                         f"re-earns it by fresh contact, it is never carried forward). Reopens "
                         f"spent: {t.reopens}/{t.max_reopens}. The node must be ACCEPTed, worked and "
                         f"validated again.")
    return out


def add_dependency(engine: Engine, from_id: str, to_id: str, glue: str = "",
                   check: Optional[list] = None, agent: str = "") -> dict:
    """Declare `to_id depends on from_id`'s output — **`from_id` is the PRODUCER, `to_id` the
    CONSUMER**, and the arrow runs producer → consumer: `to_id` is the one that waits.

    The edge is a record of its own, no criterion of the consumer (§2.7): declared by a re-admission of
    the consumer's parent split, over a review of the split with it, every finding answered (§11.5) — until then the
    act is held, as any split's is, and the edge does not stand; the consumer's contract does not change and it is
    not re-offered — unless the deadline the engine supplied it must now come after the producer's, which
    the answer says. Cycle → rejected. `glue` is the anti-mock truth-maker — what the consumer must do
    with the real output, not "depends on it". `check` optionally adds the consumer's own probe of the
    producer's result ([{behaviour, command, expect}]) — a criterion of the consumer, its new version issued by the same act;
    the integration implication itself is the PARENT's claim (§6.5), which is why the edge needs none.

    The direction is worth one sentence because getting it backwards is silent: a person wrote the
    glue "render imports and calls the scan() function delivered by scan", passed them the other way
    round, and made SCAN wait on RENDER — the reply said `ok`, the Level-2 review passed the graph,
    and only `next_steps` (`waits_on`) showed it. So the answer says which way it went.

    A producer dropped and replaced (`decompose` … `replaces`) is read as the node standing in for it now; one dropped
    that nothing replaces is refused."""
    # …A PRODUCER DROPPED AND REPLACED IS READ AS ITS COPY (`resolved`); one nothing replaces delivers nothing to wait on
    asked, from_id = from_id, resolved(engine, from_id)
    if (p := engine.graph.get_task(TaskId(from_id))) is not None and p.state in (State.CANCELLING, State.ABANDONED):
        raise ValueError(f"{from_id} is dropped or cancelled ({p.state.name}) and nothing replaces it: it delivers "
                         f"nothing for {to_id} to wait on — name the node that stands in for it, or issue one "
                         f"(`decompose` with `replaces`)")
    was = _version(engine, to_id)
    engine.add_dependency(TaskId(from_id), TaskId(to_id), glue=glue,
                          check=_checks_of({"check": check}) if check else (), agent=AgentId(agent or caller_id()))
    return {"ok": True, "from": from_id, "to": to_id, **({"read_as": f"{asked} is replaced: the edge stands on {from_id}, which stands in for it"}
                                                       if asked != from_id else {}),
            "declared": f"'{to_id}' now WAITS for '{from_id}' to pass — '{from_id}' produces, "
                        f"'{to_id}' consumes. If that is backwards, `remove_dependency` and swap.",
            **_the_dep_act(engine, to_id, was)}


def remove_dependency(engine: Engine, from_id: str, to_id: str, agent: str = "") -> dict:
    """Drop a dependency: a re-admission of the consumer's parent split without the edge, logged with the act — the
    consumer's contract untouched, unless a criterion of it reads the producer's result through its check, which goes
    with the edge (a new version, by the same act). Either way the split changes, so it is admitted over a review of the
    split without it, every finding answered (§11.5) — until then the act is held and the edge stands; after it nothing
    is held."""
    was = _version(engine, to_id)
    engine.remove_dependency(TaskId(from_id), TaskId(to_id), agent=AgentId(agent or caller_id()))
    return {"ok": True, "removed": f"{from_id} -> {to_id}", **_the_dep_act(engine, to_id, was)}


def _version(engine: Engine, to_id: str) -> Optional[tuple]:
    t = engine.graph.get_task(TaskId(to_id))
    return None if t is None else (t.revisions, t.deadline, [c.name for c in t.spec.criteria])


def _the_dep_act(engine: Engine, to_id: str, was: Optional[tuple]) -> dict:
    """What a declaration's act did beside the edge: the consumer re-issued — a new version, for a criterion that reads
    the producer, or for the deadline the engine supplied it, which had to move along Dep (§2.7)."""
    out, now = {}, _version(engine, to_id)
    if was is not None and now is not None and now[0] != was[0]:
        wall = lambda at: on_the_wall(engine.graph, at).isoformat(timespec="minutes") if at else "none"
        why = (f"its criteria are now {now[2]}" if now[2] != was[2] else
               f"the deadline the engine supplied it had to move along Dep: {wall(was[1])} → {wall(now[1])}")
        out["consumer_reissued"] = f"'{to_id}' was re-issued — {why}; its executor consents to the new version afresh"
    return out


def map_criterion(engine: Engine, parent_id: str, child_id: str, criterion_name: str, agent: str = "") -> Optional[dict]:
    """Bind an EXISTING child to a parent criterion (add/repair the coverage mapping) — a re-admission of the parent's
    split, the child's contract and work untouched, whatever its state. Use this when a child covers a parent criterion
    but wasn't mapped at decompose time, or when a re-authored parent criterion left the coverage short (CHECK-1).
    Several holes at once are bound in one act: `decompose(parent_id=parent, children=[], mappings=[…])`.

    Answers with the BINDING it made and what is still uncovered: echoing the whole parent made eleven
    successive calls indistinguishable from eleven no-ops (measured on the human door 2026-08-21)."""
    # A COVERAGE REPAIR IS A RE-ADMISSION OF THE PARENT'S SPLIT (§11.5): the mapping is the split's (§2.4), no field of
    # the child's packet (§10.1), so the child — working, delivered or passed — keeps its contract and its work. Read as
    # the child's revision it sent a node in VALIDATING back to OFFERED, its delivery and running validation lost
    # (human door, 2026-08-21), and a passed child could never be mapped at all (critic r15).
    try:                    # …onto a child of the split as it will stand, one only its held draft carries included
        parent = engine.map_criterion(TaskId(parent_id), {str(child_id): (criterion_name,)})
    except DraftUnreviewed:
        raise
    except ValueError as ex:
        # …WHOLE OR NOTHING, as any re-admission: with another hole standing, this one binding leaves the split short
        # of the Syntactic level, and the act that lifts both is one `decompose` naming every pair
        return {"error": f"{ex} — to bind several at once: `decompose(parent_id={parent_id}, children=[], mappings=[{{criterion_name, "
                         f"child_id}}, …])`, one re-admission", "refused": True}
    covered = {m.criterion_name for m in parent.criterion_mappings}
    uncovered = [c.name for c in parent.spec.criteria if c.name not in covered]
    return {"mapped": f"{parent_id}.{criterion_name} is covered by {child_id}",
            "criterion": criterion_name, "covered_by": str(child_id), "parent_id": str(parent_id),
            # NAMED FOR WHAT IT IS: the PARENT's criteria that now have a coverer. Read as "what
            # this child covers now" by a tester who then believed one child carried five criteria
            # (MCP door, wave 26, 2026-09-06). `covers_now` stays as an alias for one release.
            "parent_criteria_covered": sorted(covered),
            "covers_now": sorted(covered),   # DEPRECATED alias of the above
            "still_uncovered": uncovered,          # empty = CHECK-1 (coverage) has nothing left to hold
            # …and NOT the whole parent node. Seven calls came to 33.9 KB of echoed criteria text
            # (measured on the human door 2026-08-21) for a verb whose whole answer is which
            # criterion is now carried by which child. `get_task(task_id=<parent>)` is one call away.
            "parent_state": parent.state.name}




def _p2p_signal(signal: str) -> Signal:
    """The signal named, or a refusal — the alphabet is the TWELVE P2P signals and nothing else.

    The door is where the alphabet is closed. Both refusals are here because they are one
    question asked twice: is this a signal an agent may send?
    """
    try:
        sig = Signal[signal]
    except KeyError:
        raise ValueError(f"unknown signal '{signal}' — the alphabet is the 12 P2P signals: "
                         f"{', '.join(s.name for s in P2P_SIGNALS)}")
    if sig not in P2P_SIGNALS:
        # §12.2: the timeout "is not a P2P signal (no agent sends it) but a system mechanism enforcing
        # finiteness". Sent from here it settled a node in VALIDATING by the clock — walking
        # around the AND gate (Thm 1), verifier ≠ executor (§10.3) and Inv-3 in one call, because
        # validation returns early for Role.SYSTEM. The door is where the alphabet is closed; the
        # engine refuses a sourced system signal on its own (gfso/engine/validation.py).
        raise ValueError(
            f"{sig.name} is not a P2P signal — no agent sends it (§12.2); it is the system's "
            f"finiteness trigger (Inv-5), emitted by the deadline monitor alone. Send one of: "
            f"{', '.join(s.name for s in P2P_SIGNALS)}")
    return sig


#: what each argument of `signal` holds: a string, or a list of them
_WORDS = ("task_id", "signal", "source", "self_validation", "reason", "result", "justification", "action", "in_flight",
          "blocker_task_id", "build", "place", "text", "assignee", "cause")
_LISTS = ("blocker_task_ids", "failed_criteria", "serves")


def _storable(v) -> bool:
    try:
        return isinstance(v, str) and v.encode("utf-8") is not None
    except UnicodeEncodeError:            # …half of a surrogate pair: no store and no file holds it
        return False


def ill_typed(said: dict) -> Optional[str]:
    """Why what a call says cannot be put on the record — a field that is no text, or no list of texts, or whose own name
    is none — or None, the bad text never said back. Taken unread, a reason that was a dict was accepted, and every read of
    the graph raised from then on."""
    if not all(map(_storable, said)):
        return "every field's name must be text with no half of a surrogate pair"
    for k, v in said.items():
        if k in _WORDS and not (v is None or _storable(v)):
            return f"`{k}` must be text"
        if k in _LISTS and not (v is None or isinstance(v, (list, tuple)) and all(map(_storable, v))):
            return f"`{k}` must be a list of texts"
    return None


def signal(engine: Engine, task_id: str, signal: str, source: str,
           self_validation: Optional[str] = None,
           reason: Optional[str] = None, result: Optional[str] = None,
           justification: Optional[str] = None, action: Optional[str] = None,
           in_flight: Optional[str] = None, blocker_task_id: Optional[str] = None,
           blocker_task_ids: Optional[list] = None,
           external: bool = False, failed_criteria: Optional[list] = None,
           build: Optional[str] = None, serves: Optional[list] = None, new_spec: Optional[dict] = None,
           deadline: Optional[str] = None, max_iterations: Optional[int] = None, assignee: Optional[str] = None,
           cause: Optional[str] = None,
           _recorded: Optional[tuple] = None, _act: Optional[Act] = None) -> dict:
    """The protocol's signals at their one door (the lifecycle transaction): ACCEPT / DELIVER / PASS / FAIL / BLOCK /
    RESOLVE_BLOCK / CHALLENGE / ACCEPT_CHALLENGE / REJECT_CHALLENGE / CANCEL / CONFIRM_CANCEL — the move a step names
    is made here. A signal is signed by the call's credential. The
    FSM validates the ROLE: executor signals require the node's
    Del == you, issuer signals require the parent's Del == you — a node delegated to someone else only
    moves on THEIR signals. DELIVER carries `result` (paths + how each criterion is met — the
    validator's input) and `build`: the command that builds the result from its committed files — where DELIVER records a
    commit, the validator checks a checkout of it, nothing ignored or untracked, and runs this there before any check (`""` =
    nothing to build; left out: `make` where the tree has a Makefile at its root, else nothing), and `serves`: the names
    of the node's criteria its change serves, shown to its issuer and its validator as its executor's words beside the
    delivery (`[]` = it serves none; left out = not named).
    ACCEPT may carry `perform`: how you perform the version you consent to — `chat` (yourself), or the name of a
    registered executor whose clean session the system starts in your name, you staying Del; left out, your name's
    default. FAIL requires `failed_criteria` (Inv-3). ACCEPT_CHALLENGE carries what you correct in the
    packet, installed by that one act (§11.2, §11.3), the executor asked again: `new_spec` — the WHOLE corrected contract, as
    `revise` takes it —, `deadline`, `max_iterations` (the rework bound), `assignee` (the executor); what it leaves out stands as
    it is. `cause` types why, as a revision's `reason` does (§15.4): spec_defect | scope_expansion | capability_mismatch |
    other. CANCEL opens the two-step abandon handshake (→ CANCELLING);
    the executor settles it with CONFIRM_CANCEL (pass `in_flight` = the state of work at cancellation) →
    ABANDONED. BLOCK on undeclared prerequisites that are EXISTING nodes: pass `blocker_task_ids` with
    EVERY node you actually need (never collapse several blockers into one — each records a provisional
    discovered-Dep edge, feeds q_Dep; `blocker_task_id` = single-blocker shorthand); RESOLVE_BLOCK then
    confirms them (default), re-attributes with the corrected FULL set (`blocker_task_ids` — unlisted
    provisionals retract), or retracts all (`external=true` — no producer node). A CANCEL ending a BLOCKED node
    may carry the same answer (`blocker_task_ids` confirmed, or `external=true` refuted); without one the block's
    records close unanswered and still count in q_Dep (§15.5).

    The alphabet here is the TWELVE P2P signals and nothing else: `TIMEOUT` is the system's finiteness
    trigger (Inv-5), "not a P2P signal (no agent sends it)" — §12.2 — so this door refuses it by name.

    `_recorded`: (tree, commit, repository) the system recorded for a DELIVER, or (None, the HEAD it was taken at, its
    repository) for an ACCEPT — of a chat's work (`tools_llm.signal`), never a caller's. `_act`: the move itself, where its sender has something to do once its outcome
    is known.

    The answer is this very move's outcome on the log (`Engine.signalled`): `accepted` true or false — or null with
    `undecided`, while the log does not say: `sent` true = the engine holds it and the same call waits for it, false =
    it is not on the log and will not be."""
    if why := ill_typed(locals()):
        return {"accepted": False, "refused": True, "error": f"{why}: nothing was sent"}
    sig = _p2p_signal(signal)
    artifact, commit, repository = _recorded if sig in (Signal.DELIVER, Signal.ACCEPT) and _recorded else (None, None, None)
    spec = None
    carried = {k: v for k, v in (("new_spec", new_spec), ("deadline", deadline), ("max_iterations", max_iterations),
                                 ("assignee", assignee), ("cause", cause)) if v not in (None, "")}
    if carried and sig != Signal.ACCEPT_CHALLENGE:
        return {"refused": True, "error": f"{', '.join(f'`{k}`' for k in carried)}: a packet field rides ACCEPT_CHALLENGE "
                                          f"alone (§11.2), not {sig.name} — a contract changed any other way is a revision "
                                          f"(`revise`, `reassign`)"}
    try:
        packet = dict(deadline=_deadline(deadline, engine.graph), revision_reason=_reason_from(cause),
                      max_iterations=max_iterations, assignee=AgentId(assignee) if assignee else None)
    except ValueError as ex:
        return {"refused": True, "error": f"{ex}: nothing was sent"}
    if new_spec is not None:
        if (t := engine.graph.get_task(TaskId(task_id))) is not None and (_loses := _would_delete(
                t, new_spec, "ACCEPT_CHALLENGE's `new_spec`",
                "in `new_spec` (an empty list where you mean none) — a verb changing them beside it is a re-ASSIGN, "
                "which replaces the dispute unanswered", absent_only=True)):
            return _loses
        try:
            spec = _spec_from(new_spec)
        except (KeyError, TypeError, ValueError) as ex:
            return {"refused": True, "error": f"`new_spec` is not a contract: {ex}"}
    try:
        act = engine.signalled(SignalData(
            signal=sig, task_id=TaskId(task_id), source=AgentId(source),
            reason=reason, result=result, artifact=artifact, commit=commit, repository=repository,
            # DELIVER's own field (§11.2). It is what an INTERNAL node's completion rests on — §10.3:
            # such a node self-verifies, its DELIVER carries the self-check, and the guarantee is carried
            # by the validation of the public result above it. The packet had the field, the schema asked
            # for it, and no door let a caller fill it in.
            self_validation=_self_check_verdict(self_validation), build=build,
            serves=tuple(serves) if sig == Signal.DELIVER and serves is not None else None,
            justification=justification, action=action,
            in_flight=in_flight,
            blocker_task_id=TaskId(blocker_task_id) if blocker_task_id else None,
            blocker_task_ids=tuple(TaskId(b) for b in (blocker_task_ids or []) if b),
            external=bool(external), new_spec=spec, **packet,
            failed_criteria=tuple(failed_criteria or ())), _act)
    except DraftUnreviewed as ex:                 # …a root's new version, its reading owed
        return {**held_for_its_review(engine, ex), "accepted": False}
    except ValueError as ex:                      # …refused before the queue (`Engine._refuse_before_the_queue`)
        return {"accepted": False, "state": (st := engine.graph.get_state(TaskId(task_id))) and st.name, "error": str(ex)}
    got = act.outcome                             # …one reading, and the whole answer from it
    st = engine.graph.get_state(TaskId(task_id))
    out = {"accepted": None if got.undecided else got.accepted, "state": st.name if st else None}
    if got.accepted and (t := engine.graph.get_task(TaskId(task_id))) is not None and (who := turn_after(engine, t)):
        out["turn"] = who                         # …whose move the node now waits on
    if got.barred is not None:
        out.update(got.barred)
    elif got.undecided:
        _what_an_UNDECIDED_signal_owes_its_sender(engine, task_id, sig, source, act, got, out)
    elif got.accepted:
        if got.repeated:
            out["already"] = f"{sig.name} stands on the log since {got.entry.timestamp:%Y-%m-%d %H:%M:%S}: nothing was written again"
        if sig == Signal.DELIVER and got.entry.commit and (got.repeated or _act not in (None, act)):
            out["delivered"] = (f"commit {got.entry.commit[:12]}, and it alone: what was committed after it is no part of "
                                f"this delivery")
        _what_an_ACCEPTED_signal_owes_its_sender(engine, task_id, sig, st, source, out)
    else:
        _what_a_REFUSED_signal_owes_its_sender(engine, task_id, sig, got.entry, out)
    return out


# …named once, in the vocabulary (`core.types.enums`). This was the third of three lists that had to
# agree about the same nine words and did not.
_EXECUTOR_ACTIONS = EXECUTOR_ACTIONS


@one_read
def _what_an_ACCEPTED_signal_owes_its_sender(engine: Engine, task_id: str, sig, st, source, out: dict) -> None:
    """Everything the reply to a landed signal must carry besides the new state name.

    Each branch here was measured at a door: a coverage loss learnt one step too late, a node
    shown EXECUTING that provably could not start, a leaf frozen by a rule its executor met four
    round trips later, a delivery whose author could not tell whether a verdict was coming. They
    are independent of each other and of the sending — which is why they live beside it rather
    than inside it — and every one answers the same question: what just became true for the party
    that sent this signal."""
    if st is not None and st.name == "CANCELLING":
        # BEFORE the point of no return, not after. CANCELLING admits only CONFIRM_CANCEL, so by the
        # time the coverage loss was reported the decision had already been made (measured on the
        # human door 2026-08-21: "that is exactly the information I needed one step earlier").
        if (_at_stake := _coverage_lost_by(engine, task_id)):
            out["coverage_at_stake"] = _at_stake
    if st is not None and st.name == "ABANDONED":
        _lost = _coverage_lost_by(engine, task_id)
        if _lost:
            out["coverage_lost"] = _lost
    # …and a PASS signed over a FAIL standing beside the appointed check: an overrule, said to the one who signed it
    if sig == Signal.PASS and (_beside := engine.fails_beside(TaskId(task_id))):
        out["signed_beside"] = _beside
    if sig == Signal.BLOCK and (_red := _cycle_closed_by(engine, task_id)):
        out["plan_order_refuted"] = _red
    # …and a delivery at a seam the person issued with no validator to check it: his PASS waits for one
    if sig in (Signal.ASSIGN, Signal.DELIVER) and (_lift := engine.staffs_his_seam(task_id)):
        out["staff"] = _lift
    # …AND WHAT AN ACCEPTED NODE IS STILL WAITING FOR: §12.4 admits ACCEPT from OFFERED whatever the seams say, and the
    # reply said nothing, so a graph showed EXECUTING for nodes that provably could not start (2026-09-02)
    if sig == Signal.ACCEPT and (_open := engine.unmet_producers(TaskId(task_id))):
        out["cannot_start_yet"] = _open


def observed_by_itself(engine: Engine, t) -> bool:
    """Does the instrument observe this delivery with nobody asking — a holder's, the project having one, or one whose
    issuer chose the validator (`Engine.validator_chosen`), registered or not? Its appointed observation is
    owed (`pass_blocked_by`: a root, a seam, a scope's top — §10.2, §10.3) and none is on the record, and it has not given up on the node (`parking`): the dispatcher takes such a delivery from its
    transition and records its verdict for the holder to sign (`Dispatcher._dispatch_validation`)."""
    return (t is not None and t.state == State.VALIDATING and engine.instrument_checks(t.id)
            and (engine.validator_chosen(t.id) or engine.holder_signs(t.id) and engine.workforce.has_an_instrument())
            and engine.current_exec_verdict(t.id) is None
            and str(t.id) not in engine.parking.parked_validations()
            and (engine.pass_blocked_by(t.id) or {}).get("kind") == "unobserved")


#: the lift of an act held for its review that advances it, by what it awaits (`awaits`)
ADVANCES = {"answered": "land", "answers": "answer"}


def move_call(verb: str, **given) -> str:
    """`verb(k=v, …)` as the door takes it — every argument by its name, the given ones, each other one it requires
    written `<its name>`; a truth as `true`/`false`, a list of keys as `<key>`."""
    fn, pinned = globals().get(verb), SIGNERS.get(verb, ())
    need = [p.name for p in list(inspect.signature(fn).parameters.values())[1:] if p.default is p.empty
            and p.kind == p.POSITIONAL_OR_KEYWORD and p.name not in pinned] if callable(fn) else []
    said = {**{k: "<key>" if isinstance(v, list) else str(v).lower() if isinstance(v, bool) else v
               for k, v in given.items()}, **{k: f"<{k}>" for k in need if k not in given}}
    return f"{verb}({', '.join(f'{k}={v}' for k, v in said.items())})"


def lift_call(lift: dict) -> str:
    """A lift (`_lifts`), or a step's call (`frontier.call`), as the call that makes it (`move_call`) — and whose it is,
    where it is the person's (`by`)."""
    said = move_call(lift["verb"], **{k: v for k, v in lift.items() if k not in ("verb", "by")})
    return f"{said} · {persons(lift['by'])}" if lift.get("by") else said


@one_read
def next_for(engine: Engine, me: Optional[str], entering: bool = False) -> dict:
    """{next}: the move the graph waits on of `me`'s — the first of the frontier that is his, said as the call that
    makes it; else whose the graph waits on; on a graph with no step, what starts it. Carried where the caller always
    reads it, not only in `next_steps` it may never poll: an agent on claude-sonnet-5-5 switched into an empty project,
    heard no next move, and did the whole task outside the graph (GB_coreutils_tmlowg001, 2026-10-09). Asked of the
    whole graph by the frontier's one standard, his first: a node's own subtree answered "Execution finished" while its
    siblings stood open (2026-08-21)."""
    out = next_steps(engine, None, me)
    if out.get("complete"):
        # …said to one ENTERING the project it is about a goal not his, the very "done" no verdict of his stands behind
        return {"next": "this project's graph is finished — " + (out.get("directive") or "its root is settled")
                        + ". A new goal is a fresh project: `use_project(\"<name>\")`, then `plan` and its go."
                if entering else out.get("directive") or "the graph is complete."}
    steps = out.get("steps") or ()
    if mine := next((s for s in steps if s.get("mine") and s.get("call")), None):
        return {"next": lift_call(mine["call"])}
    if whose := sorted({str(s.get("performed_by")) for s in steps}):
        return {"next": f"none of yours: waiting on {', '.join(whose)}"}
    return {"next": out["directive"]} if out.get("directive") else {}


def _off_the_log(engine: Engine, task_id: str) -> str:
    """Where a node's state stands on no row of the log — a step moved it and failed before its row —, what the log does
    hold: the state alone would be read as the move that never reached it. Else ""."""
    last = next((a for a in reversed(engine.audit_log(TaskId(task_id))) if not a.rejected), None)
    st = engine.graph.get_state(TaskId(task_id))
    if last is None or last.new_state == st:
        return ""
    return (f"The log's last accepted move on {task_id} is {last.signal.name} (→ {last.new_state.name}); the state it "
            f"shows, {st.name}, stands on no row and is no record of a move. Its issuer re-issues it")


def _waits_for(earlier: SignalData, source) -> str:
    """Whose undecided move a sender waits for, and how: his own he asks for again; another's, or the system's, he does not."""
    said = f"{earlier.signal.name} on this node is still undecided"
    if not earlier.by_system and earlier.signal in P2P_SIGNALS and str(earlier.source) == str(source):
        if earlier.signal == Signal.ASSIGN:      # …its verb joins only a call of the very same packet (`Engine._landed`)
            return (f"your {said}. Do not call its verb again: a packet that differs makes a second version. "
                    f"Read `get_task` until the contract it shows is yours or the move is gone")
        return f"your {said}. Ask for that one again (the same call waits for it)"
    whose = "the system's" + (f" (signed as {earlier.source})" if earlier.source else "") if earlier.by_system or not earlier.source \
        else f"{earlier.source}'s"
    return f"{whose} {said}, and it is not yours to send. Wait for its outcome (`get_task` shows the state)"


def _what_an_UNDECIDED_signal_owes_its_sender(engine: Engine, task_id: str, sig, source, act: Act, got: Outcome,
                                              out: dict) -> None:
    """The log does not say what became of the move: neither a refusal nor an acceptance, and what to do is named."""
    out.update(undecided=True, sent=not (got.withdrawn or got.earlier), why=(
        f"{sig.name} by {source}: {NO_ROW_YET}" if act.patient and not got.known else
        f"{sig.name} was not sent: {_waits_for(got.earlier, source)}, then send this one" if got.earlier is not None else
        what_is_known(sig.name, got, act.reported, _off_the_log(engine, task_id) or "Send it again",
                      "The same call again waits for this very move — it makes no second one")))


def _what_a_REFUSED_signal_owes_its_sender(engine: Engine, task_id: str, sig, entry, out: dict) -> None:
    """The one shape for "the system answered no", plus the structural gate the sender cannot see."""
    # ONE SHAPE FOR "THE SYSTEM ANSWERED NO". Four places used to author that answer — the FSM's
    # bare `None`, the validation layer's free-form raise, the log's row, and this branch — so
    # the same act came back as a sentence, a silence, or a different sentence depending on which
    # door refused it. `SignalOutcome`/`Refusal` are the record; this is where it is built, and
    # `as_dict` is the wire form every door already speaks (`accepted` / `state` / `error`).
    _outcome = engine.refusal_of(TaskId(task_id), sig, entry)
    out.update(_outcome.as_dict())
    if off := _off_the_log(engine, task_id):
        out["error"] = f"{out.get('error') or ''} {off}".strip()
    # …and the structural gate the executor cannot see from its own side: which CHECK is unmet.
    fails = [f"{c.check_name}: {c.details}" for c in engine.get_checks(TaskId(task_id))
             if not c.passed and not c.skipped]
    if fails:
        out["failing_checks"] = fails


#: the signal a frontier step's move is, where it is one: a split is none
_STEP_SIGNAL = {Action.VALIDATE: Verdict.PASS.value, Action.RESOLVE: Signal.RESOLVE_BLOCK.name,
                Action.REVISE: Signal.ASSIGN.name}


def persons_move(engine: Engine, tid, sig: str) -> bool:
    """Is `sig` on `tid` the person's own move — an issuer's move (`PERSONS_MOVES`) where his word stands
    (`Engine.guards_his_word`), a re-ASSIGN once the node is ESCALATED? The frontier marks its step `persons`; the door
    asks his words for none, and hears those sent (`tools_llm._the_persons_move`)."""
    return sig in PERSONS_MOVES and engine.guards_his_word(tid) and not (
        sig == Signal.ASSIGN.name and engine.graph.get_state(TaskId(str(tid))) != State.ESCALATED)


def _waits_on_others(engine: Engine, t, me: str) -> list[str]:
    """The open producers BLOCKED `t` waits on, where the engine's rule says the block ends with no issuer move
    (`Engine.block_clears_itself`: live producers, its order not refuted, not a repeat on producers passed) and each
    still open is held by someone other than `me` — [] otherwise: then the block is the holder's to answer."""
    if not engine.block_clears_itself(t):
        return []
    open_ = [p for e in engine.graph.dep_edges() if str(e.to_id) == str(t.id)
             if (p := engine.graph.get_task(e.from_id)) is not None and not settled_positive(p)]
    return [] if not open_ or any(str(p.assignee) == str(me) for p in open_) else sorted({str(p.id) for p in open_})


def _named_checkers_wait(engine: Engine, s: dict, t, me: str) -> bool:
    """Is step `s` the wait on the record of the party its issuer named to check `t` — rewritten for `me`: that party's
    move, its check (`record_verdict`), to it; to anyone else, the issuer included, a wait and no move until the record
    lands (Inv-8: the state stays his; this is the wait he is in)? A binding FAIL of its is no wait: his move."""
    if t is None or not str(s.get("directive", "")).startswith(OBSERVE) or not (who := engine.named_checker(t.id)):
        return False
    s.pop("persons", None)
    s.update(parallel_ok=False, **({"performed_by": who, "mine": True, "call": move_call_of(
        "record_verdict", task_id=str(t.id), verdict=VERDICT), "directive": (
        f"CHECK '{t.id}' ({s.get('name', '')}): its issuer appointed you to check this delivery — run each criterion "
        f"and record what you observed, `record_verdict(task_id={t.id}, verdict=PASS, observed={{'<criterion>': 'what you ran and "
        f"what it showed'}})`, or 'FAIL' with `failed_criteria`; his PASS waits on it")} if who == me else {
        "optional": True, "call": None, "directive": (
            f"{OBSERVE} of '{t.id}' waits on {who}'s record — {who} checks it, appointed by its issuer, and no move here "
            f"is anyone else's until it lands (`record_verdict` by {who}); the verdict is signed on it")}))
    return True


def _mark_mine(engine: Engine, out: dict, me: Optional[str] = None) -> dict:
    """Del is LOAD-BEARING on the frontier, not a label: every step carries `mine` (the calling agent is
    the node's executor), and a FOREIGN executor-step's directive is rewritten to hands-off — the FSM
    would reject your executor signals on it anyway (source ≠ Del is a validation error). Foreign steps
    stay VISIBLE (that is the point: you see what the graph waits on).

    VALIDATION IS THE ISSUER'S, NOT THE EXECUTOR'S (§10.1: the issuer forms the task and validates the
    result). SO IS RESOLVE_BLOCK (§11.2 role table): the frontier offered `resolve` to the BLOCKED
    node's own executor, who then read "worker is not issuer for kid" from the FSM — the affordance
    and the machine disagreeing about the same act, found by walking the protocol 2026-08-21. Marking a `validate` step by the node's Del said the opposite: a delegated node waiting
    for its verdict came back `mine: false` to the very agent who owes that verdict, and its directive
    said both "VALIDATE this" and "NOT YOURS" at once. An agent that filters by `mine` — which is what
    the field is for — then skips its own obligation and the graph stops. So for `validate` the owner
    is the node's ISSUER: its parent's executor, or for a root the agent that assigned it.

    WHILE A SERVER'S START HOLDS THE PROJECT a step the system makes by itself waits for Start, and opens with it
    (`_wait_for_start`).
    """
    me = me or caller_id()
    for s in (out.get("steps") or ([out] if out.get("task_id") else [])):
        a = s.get("assignee")
        # …AND THE REVISION ONLY THE ISSUER CAN MAKE: an ESCALATED node (Inv-8: the issuer owns it) and a
        # node whose executor stopped without a signal. Marked by Del, both told their issuer "NOT
        # YOURS" about the one decision only he holds. A REVISE that repairs a node's own split stays
        # its executor's (§11.5: the split is authored by the node's executor).
        _t = engine.graph.get_task(TaskId(s["task_id"])) if s.get("task_id") else None
        role = "issuer" if step_role(engine, _t, s.get("action")) == "issuer" else "split"
        # …THE ENGINE'S RULE, ASKED (`issuer_of`), not a second reading of it. This one read the
        # PARENT alone, so a root — which has none — came back `mine: true` to whoever asked,
        # and the gate then refused their signal because a root's issuer is its own assignee.
        owner = engine.owner_of(s.get("task_id"), role)
        # …AND THE MODE'S LOCK, the one the door refuses by: under AUTO the root's dispute, the system's to answer, was
        # `mine` to the customer the root names its issuer, and the door then refused his ruling (UI stream 2026-10-26)
        held = engine.mover(s.get("task_id"), role)
        s["performed_by"] = by = held or str(owner or "")
        s["mine"] = by == me or not by
        # …AND A MOVE THAT IS THE PERSON'S, where his word stands (`persons_move`): a wait on him,
        # never a console's own move — the hold lets the console stop on it (`gfso.hold`)
        if _t is not None and not held and persons_move(engine, _t.id, _STEP_SIGNAL.get(s.get("action"))):
            s["persons"] = True
        # …AND A BLOCK ON ANOTHER'S OPEN WORK IS A WAIT, not the holder's move: the engine refuses RESOLVE_BLOCK while a
        # blocker stands, and the state's bound hands the decision back at ESCALATED (§12.5) — named the holder's own, it
        # held a console on a question to the person nine stops in a row (2026-11-29)
        if s["mine"] and _t is not None and _t.state == State.BLOCKED and (waits := _waits_on_others(engine, _t, me)):
            s["optional"], s["call"] = True, None
            s["directive"] = (f"WAITING — '{_t.id}' is BLOCKED on {', '.join(waits)}, open and held by others: an honest "
                              f"wait, no move of yours until they pass (then RESOLVE_BLOCK, or the system lifts it where "
                              f"it issues) or the state's bound hands you the decision at ESCALATED (§12.5).")
        if _named_checkers_wait(engine, s, _t, me):
            continue
        # …AND AN OBSERVATION THE PROJECT'S INSTRUMENT MAKES BY ITSELF IS NOT THE HOLDER'S MOVE until it gave up: the
        # dispatcher takes it off the engine's frontier, and said "`validate_result` observes it now" here, a client paid
        # it twice and its `gfso wait` woke with nothing to sign (e2e5 G_3)
        if s["mine"] and str(s.get("directive", "")).startswith(OBSERVE) and observed_by_itself(engine, _t):
            s["optional"], s["parallel_ok"], s["call"] = True, False, None
            s["directive"] = (f"OBSERVED BY ITSELF — '{_t.id}' is the project's validator's to observe, no call of "
                              f"yours; {how_it_is_waited(engine.project_name, 'its verdict is on the record')}")
            continue
        if held and not s["mine"] and (owner == me or not owner):
            s["parallel_ok"] = False
            s["directive"] = said("HELD_BY_MODE" if engine.mode_holder(s["task_id"], role) else "MADE_FOR_HIM",
                                  held=held) + s.get("directive", "")
            continue
        if role == "issuer":
            continue
        # …a leaf's: a taken whole's step is its holder's own choice of the part to start, which no hands perform
        # (they skip a node with children) — told "performed by", the console stopped with the whole owed (critic, 11-23)
        if s["mine"] and (hands := performed_by_hands(engine, s, _t)):
            _performed_step(engine, s, _t, hands)
            continue
        if not s["mine"]:
            # …AND IT IS NOT A STEP TO FAN OUT EITHER. `parallel_ok` is documented as "delegate each
            # to its own executor subagent CONCURRENTLY", and it sat `true` on a node whose own
            # directive in the same object read "NOT YOURS (Del=…) — do NOT execute or signal for
            # it". A driver taking the field literally duplicates work the dispatcher is already
            # doing (measured on the agent door 2026-08-22).
            s["parallel_ok"] = False
        if not s["mine"] and s.get("action") in _EXECUTOR_ACTIONS:
            # WHO that executor IS decides whether waiting means anything. Saying "a human via the
            # UI" about a registered llm-executor made a driving agent report itself blocked on a
            # person for a node that autostarted thirty seconds later (measured 2026-08-20).
            # THIS engine's roster, published downward by the dispatcher (`engine.workforce.roster()`) —
            # never imported from it: this module is the layer below, and `test_layering` holds it.
            _kind = engine.workforce.kind_of(a)
            s["directive"] = (said("NOT_YOURS_MACHINE", holder=a, kind=_kind) if _kind else
                              said("NOT_YOURS_HUMAN", holder=a)) + s.get("directive", "")
    for s in out.get("steps") or ():
        if why := s.get("waits_for_retry"):     # …past whatever the reader's side of the step was said as
            s["directive"] = f"WAITS — {why} | " + s.get("directive", "")
    if engine.stops.held_until_start():
        _wait_for_start(engine, out)
    return out


def _wait_for_start(engine: Engine, out: dict) -> None:
    """Each step of `out` that a session of the system's makes after Start with nobody asking — a move of a party it moves
    for, the work a holder's consent gave to hands, a delivery its validator takes (`Engine.validation_starts`, the
    dispatcher's own rule; a scope's by `observed_by_itself`) — marked `waits_for_start` whoever reads it, its directive
    opening with it."""
    for s in out.get("steps") or ():
        t = engine.graph.get_task(TaskId(s["task_id"]))
        checked = s.get("action") == Action.VALIDATE and (observed_by_itself(engine, t) or engine.validation_starts(t))
        if engine.system_moves_for(s.get("performed_by")) or checked or (
                s.get("action") != Action.ACCEPT and performed_by_hands(engine, s, t)):
            own = checked and not s.get("optional") and not engine.system_moves_for(s.get("performed_by"))
            s["waits_for_start"], s["directive"] = True, said(
                "CHECKED_AFTER_START" if own else "WAITS_FOR_START") + s["directive"]


def _performed_step(engine: Engine, s: dict, t, hands: str) -> None:
    """The step `s` of a node its holder dispatches, as he reads it: consent is his, the work its hands' — told so, or he
    builds the node in his chat —, or, its performer gone, the holder's to lift (`Workforce.performer_lost`)."""
    was = s.get("directive", "")
    if lost := engine.workforce.performer_lost(t):
        s["directive"], s["call"] = f"ITS PERFORMER IS GONE — {lost}. | contract was: {was}", None
        return
    s["directive"] = ((f"ACCEPT it (consent is yours); then {hands} performs it in a clean session in the "
                       f"node's place — do not build it yourself. | contract: ")
                      if s.get("action") == Action.ACCEPT else
                      f"PERFORMED BY {hands} — your consent stands and a clean session of the system does "
                      f"the work and reports in your name; do not build it yourself. Your moves "
                      f"here are the issuer's and the plan's. "
                      f"{how_it_is_waited(engine.project_name, 'a move is yours')} | contract was: "
                      ) + was
    # …and the work its hands do is no move of the holder's until they report: as an observation the
    # instrument makes by itself, not a step its wait wakes on, nor one its stop is held on (`gfso.hold`)
    s["parallel_ok"], s["optional"] = False, s.get("optional") or s.get("action") != Action.ACCEPT
    s["call"] = s.get("call") if s.get("action") == Action.ACCEPT else None


def performed_by_hands(engine: Engine, s: dict, t) -> Optional[str]:
    """The executor whose session performs step `s` by its holder's consent, or None — a leaf's: a taken whole's step is its
    holder's own choice of the part to start, which no hands perform."""
    return hands_at(engine.graph, t) if s.get("action") in SPAWNABLE_ACTIONS and not (
        s.get("action") == Action.EXECUTE and engine.graph.get_active_children(t.id)) else None


#: Words that RESTATE the verdict instead of recording an observation. A PASS already says "pass";
#: an observation whose whole content is another way of saying so has recorded nothing, and §2.3's
#: rule that a verdict with no check behind it is ⊥ does not stop applying because the ⊥ arrived
#: wearing a mapping. Both stranger doors closed a root this way on the same afternoon
#: (2026-09-02) — `"ok"`, `"looks green"`, `"dave says it works"` — and both testers named this,
#: rather than the identity of the reviewer, as the step the product stops one short of.
#:
#: Deliberately NARROW. This is not authentication and cannot be: at a loopback door a person names
#: themselves, and anyone determined to lie can write a sentence. What it refuses is the case where
#: nothing was written down at all, and it makes the deliberate case require a deliberate lie that
#: the record then carries — which is the guarantee §10.3 says the human door actually has.
# The floor on "this text records nothing" lives in the protocol layer, because the ENGINE
# needs it too: a DELIVER self-check is a verdict record (§10.3), and it was accepted at
# any thinness while THIS door refused the same words from a reviewer (wave 26, 2026-09-06).
# Aliased rather than reimplemented — a second spelling of one rule is how the two came apart.
_PURE_ASSENT = PURE_ASSENT
_is_pure_assent = is_pure_assent


def claim_drift(engine: Engine, task_id: str) -> dict:
    """How the node's CLAIM moved between the contract it was authored with and the one it holds
    now — criteria added / dropped / reworded, procedures changed, with the recorded revision
    reasons. Nothing here refuses anything: an agent MAY sharpen a criterion or record what contact
    revealed (a criterion can be a false mock, and only contact shows it), and must never leave the
    plan worse. This is the record that makes the movement readable instead of anecdotal. To an agent's MCP client each
    kind is counted with its first items by name; `section=<kind>` reads its records."""
    return engine.claim_drift(TaskId(task_id))


def probe_inputs(engine: Engine, task_id: str) -> dict:
    """Lay this node's pinned probe inputs down and say where, with each command already resolved.

    A criterion's probe may pin the files it reads, and the SYSTEM writes them — so that nothing the
    executor wrote can stand in for the corpus the issuer pinned. The LLM validator gets them
    written into its packet; whoever validates BY HAND got a command with a literal `{inputs}` in it
    and the only resolution available was to point it at the delivery — which is the very defect the
    pinned corpus exists against, at the door where this project's false passes were measured. Call
    this first, run the commands as returned, and report them as you ran them."""
    t = engine.graph.get_task(TaskId(task_id))
    if t is None:
        return {"error": f"unknown task {task_id}"}
    # under the STATE directory: the home of a source checkout is the repository itself
    # …under its project: a node id names a node in every project, and a deleted project takes its own (`drop_host_files`)
    base = _data_dir() / "probe_inputs" / (engine.project_name or DEFAULT_PROJECT) / f"{task_id}_{int(time.time())}"
    # …the DONE parts' too, each reported under the criterion of this node it rests on (`Engine.parts_procedure`)
    under = [(c.name, c) for c in t.spec.criteria] + [
        (name, pc) for name, pcs in engine.parts_procedure(TaskId(task_id)).items() for pc in pcs]
    try:
        dirs = materialize_inputs([c for _, c in under], base, HOST)     # the state directory: this host's
    except ValueError as ex:
        return {"error": str(ex)}
    if not dirs:
        return {"task_id": task_id, "probes": [],
                "note": "no criterion of this node pins files with its check — every command reads "
                        "the delivered artefact as it stands"}
    return {"task_id": task_id, "probes": [
        {"criterion": name, "id": (pid := probe_id(c.name, p)),
         "command": p.command.replace(INPUTS_TOKEN, dirs[pid].as_posix()),
         "expect": p.expect, **({"decided": EXIT_DECIDES} if p.by_exit else {}), "inputs_dir": dirs[pid].as_posix(),
         "files": [x for x, _ in p.inputs]}
        for name, c in under for p in (c.check or ()) if p.inputs]}


def record_verdict(engine: Engine, task_id: str, verdict: str,
                   failed_criteria: Optional[list] = None, reviewer: Optional[str] = None,
                   observed: Optional[dict] = None) -> dict:
    """Record an INDEPENDENT reviewer's verdict on the node's CURRENT delivery — the human
    counterpart of validate_result (no LLM run): it is what unlocks a self-executed node's PASS
    through the verifier≠executor gate. Per-delivery: a rework stales it. The engine REFUSES a
    reviewer who IS the node's executor (recording a verdict on your own work is the self-stamp
    this system exists to catch); FAIL requires failed_criteria (Inv-3). After recording, the
    issuer still sends PASS / FAIL themselves — this is the evidence record, not the signal.
    On an INTERNAL node (its Del is its parent's) the refusal does NOT apply: §10.3 has such a
    node self-verify, and your own observations ARE the record the canon asks for. Observations that
    name no criterion of the node are kept out of the verdict and named back to you, not refused.
    An entry may carry `divergences: [...]` — what you saw that differs from what the criterion
    states. A criterion carrying one cannot be recorded `pass`: the divergence IS its value, and no
    register entry empties the list (Inv-2, §12.8). What you did not observe is no divergence: list it under
    `unobserved: [...]`, and the criterion is undecided (⊥, §2.3), neither pass nor fail. An entry names the pinned checks it ran (`ran`: ids or commands),
    those it ran and saw HOLD (`held`) and those it ran and saw NOT holding (`failing`) — under a FAILED criterion a
    part's check is credited as holding only by `held`, and a check in words is performed only by `held`; one said
    both (anywhere) is recorded not holding and named back (`contradictory`). Where you check a node you issue yourself, your PASS over a part's check `failing` on the whole
    stands, and the split's denial goes on the record to its decomposer (§11.2)."""
    # SAY WHAT YOU OBSERVED — the same demand the machine door makes, at the grade a person can meet.
    # A validator's report is refused unless every criterion carries a re-runnable probe ("assessment
    # with no re-runnable observation is not evidence"); this door asked for nothing at all, and a
    # PASS with an empty per-criterion list closed a root while every metric read 1.0. Measured
    # 2026-08-20: `reviewer=STAND-IN-not-a-real-reviewer` was accepted without a word of evidence.
    # A person is not asked for commands — they are asked for a SENTENCE per criterion saying what
    # they checked. That is exactly the canon's remaining guarantee where no seam exists (§10.3's
    # degenerate case: making-explicit, plus the log), and it is what the log then carries.
    if observed is not None and not isinstance(observed, dict):
        return {"recorded": False,
                "error": f"`observed` is a mapping from CRITERION NAME to what you checked and what "
                         f"it showed — {{'<criterion>': 'ran X, it printed Y'}} — not "
                         f"{type(observed).__name__}. One line per criterion: the record has to say "
                         f"which criterion each observation settles, or it settles none of them."}
    # THE WORD, WHATEVER CASE IT WAS TYPED IN. `verdict=pass` was refused with "must be PASS or FAIL,
    # got 'pass'" — true, and a rule about capitalisation is not a rule about anything (measured on
    # the human door 2026-08-21). Anything that is NOT one of the two words still refuses, because
    # that is a real disagreement about what is being recorded.
    verdict = str(verdict).strip().upper()
    # WHO RECORDS IS THE CALLER, NOT A WORD THE CALLER MAY LEAVE OUT. The default was "human", so an
    # executor who did not name himself recorded a verdict on his own delivery AS someone else — the
    # refusal of reviewer == executor below compares names, and an omitted name never matched. The
    # misattribution was the default path, not a forgery (found by the theory stream's review of the
    # root seam, 2026-09-24). An omitted reviewer is the door's standing identity, as it is for every
    # other act on this surface (`caller_id`); a person names themselves, as they do with `source`.
    reviewer = reviewer or caller_id()
    _t = engine.graph.get_task(TaskId(task_id))
    # A NODE WITH NO CRITERIA CANNOT BE VALIDATED. V(t) is the conjunction over the node's criteria
    # (§2), and the conjunction over an empty set is vacuously TRUE — so the strongest guard in the
    # product, one observation per criterion, switches itself off when there is nothing to observe.
    # Measured on the HTTP door 2026-09-02: `create_task` with `criteria: []`, then `observed={}`
    # (the exact value refused a minute earlier on a node that had criteria), then PASS. Four
    # seconds from nothing to a green root called "Everything is done".
    # …AND NOT WHILE AN INSTRUMENT IS MID-VALIDATION. The DELIVER reply already tells the caller that
    # "recording your own verdict here would race it" — and nothing was behind that sentence, so the
    # race ran: a hand stamp closed a node 35 seconds before the instrument reported, the instrument's
    # signal was then refused for arriving at a terminal node, and its record landed on top of the
    # one that had done the closing (CLI door, 2026-09-02). Advice with nothing behind it is not a
    # rule; the claim it needs already exists, and this asks it without taking it. Only where the instrument IS the check:
    # where a party or the issuer is appointed, the instrument's record lands beside the verdict and races nothing, and a
    # wait here let anyone re-running the instrument hold the appointed check off (`instrument_checks`).
    if _t is not None and engine.record_waits(TaskId(task_id)):
        return {"recorded": False,
                "error": f"an instrument is validating {task_id} right now — recording a verdict here "
                         f"would race it, and the loser of that race is whichever arrives second: "
                         f"a verdict landing on a node the other one already closed is refused as a "
                         f"signal and kept only as evidence. Wait for it (`get_verdict(task_id={task_id})` "
                         f"shows it when it lands), or validate a different node meanwhile.",
                "validation_in_flight": True}
    if _t is not None and not _t.spec.criteria:
        return {"recorded": False,
                "error": f"{task_id} has no criteria — there is nothing a verdict could be ABOUT. "
                         f"V is the conjunction over a node's criteria (§2), and over an empty set "
                         f"that is vacuously true, which is not a verdict. Give it criteria "
                         f"(`edit_criteria`) and validate those.",
                "criteria": []}
    if verdict == Verdict.PASS and _t is not None:
        _need = [c.name for c in _t.spec.criteria]
        _said = {k for k, v in (observed or {}).items() if str(v).strip()}
        # …AND AN OBSERVATION THAT RESTATES THE VERDICT IS NOT ONE. Treated as unsaid, so the refusal
        # below names it in the same breath as one that was left out entirely — which is what it is.
        _empty = {k for k, v in (observed or {}).items() if _is_pure_assent(v)}
        _said -= _empty
        if (_missing := [c for c in _need if c not in _said]):
            return {"recorded": False,
                    "error": f"a PASS needs to say what was OBSERVED, one line per criterion — "
                             f"nothing recorded for: {', '.join(_missing)}. Pass "
                             f"`observed={{'<criterion>': 'what you checked and what it showed'}}`. "
                             f"The machine door is refused a verdict with no re-runnable probe; this "
                             f"is the same demand at human grade, and it is what the log will carry "
                             f"(§10.3: with no independent seam, the explicit record IS the guarantee)."
                             + (f" {', '.join(sorted(_empty))}: what you wrote restates the verdict "
                                f"rather than recording a check — name the command you ran and what "
                                f"it printed, the file you opened and what was in it, or the number "
                                f"you got. A PASS already says \"pass\"."
                                if _empty else "")}
    # AN EXTRA OBSERVATION IS NOT A DEFECT IN THE REPORT. The integrity rule refuses a report that
    # speaks of something that is not a criterion of this node — because such a report answers
    # another contract — and it is right about the MACHINE validator. A person adding a line about
    # the suite they ran alongside the criteria is not answering another contract, and the round
    # trip it cost them bought nothing: what protects against the real case is the OTHER half of the
    # rule, that every criterion must be spoken for, and that half still stands (agent door,
    # 2026-09-02).
    _known = {c.name for c in _t.spec.criteria} if _t is not None else set()
    _extra = {k: v for k, v in (observed or {}).items() if k not in _known}
    try:
        _both = engine.record_reviewer_verdict(TaskId(task_id), verdict,
                                       list(failed_criteria or []), reviewer,
                                       observed={k: v for k, v in (observed or {}).items()
                                                 if k in _known} or None)
    except ValueError as e:
        return {"recorded": False, "error": str(e)}
    # …AND WHAT NOW. Recording a verdict changes nothing in the graph on its own — the node stays
    # in VALIDATING until someone SIGNALS. The reply said `recorded: true` and stopped, so a person
    # watched a node that had visibly not moved and had to find the next step in a docstring.
    _sig = (str(Verdict.PASS) if verdict == Verdict.PASS
            else f"{Verdict.FAIL} failed_criteria={list(failed_criteria or [])}")
    # AN ACT WITH CONSEQUENCES LEAVES A TRACE IN THE TRAIL A PERSON READS. `/api/audit` is the SIGNAL
    # trail by definition (the 12 P2P signals plus ASSIGN), and this is not a signal — but it is what
    # closes nodes, and a tester grepping for it found nothing while the verb's own help sells
    # durability ("it is what the log will carry"). Measured on the HTTP door 2026-09-02. The
    # observation strip already carries non-signal events, so the fact lands where it is looked for
    # without redefining what the audit IS.
    engine.emit_info("verdict",
                     f"{task_id}: {verdict} ASSERTED BY HAND by {reviewer} — "
                     f"{len(observed or {})} criterion observation(s) on the record. This is a "
                     f"person's word, not an instrument's verdict.")
    # …AND WHAT THIS RECORD JUST DISPLACED. An INSTRUMENT had validated this same delivery and said the
    # opposite; a hand verdict replaced it and the reply answered `recorded: true` with a helpful
    # next step, saying nothing. Measured on the HTTP door (wave 26, 2026-09-06): `validate_result`
    # returned FAIL with a re-runnable probe (`test -f … || echo FILE_ABSENT` printed FILE_ABSENT),
    # a PASS typed under an invented reviewer name replaced it, and the node closed COMPLETE with
    # `q_V: 1.0`. Overruling an instrument is LEGITIMATE — the verdict is the issuer's act (§10.3),
    # and §15.7 says no check can establish that a self-named reviewer is independent — so this
    # refuses nothing. What it does is say it at the moment of the act, to the party doing it, in
    # the reply they are already reading. The engine has carried the displaced verdict all along
    # (`overruled_verdict`); it simply never reached here.
    _displaced = engine.overruled_verdict(TaskId(task_id))
    # …AND WHETHER IT TOOK THE VERDICT'S PLACE. Anyone may check a delivery (§10.2), so a record by a party the issuer
    # did not appoint is kept — beside the verdict of record, which his signature reads (`of_record`). It answered
    # `recorded: true` and "Signal it" while the verdict stayed empty and his PASS was then refused (critic, 2026-12-08).
    _who = engine.appointee(TaskId(task_id))
    # …read off the record that just landed — is it the verdict of record now? —, never off any standing record of the
    # reviewer's: his earlier PASS beside the instrument's check read his FAIL, seated as the verdict, as beside (critic)
    _seated = engine.get_exec_verdict(TaskId(task_id)) or {}
    _beside = _who is not None and not (str(_seated.get("validator")) == str(reviewer)
                                        and str(_seated.get("verdict")) == str(verdict))
    _whose = {"validator": "the instrument's (`validate_result`)",
              "self": f"its issuer's own ({engine.graph.issuer_of(TaskId(task_id))}, self)"}.get(_who, f"{_who}'s")
    return {"recorded": True, "task_id": task_id, "verdict": verdict, "reviewer": reviewer,
            **({"of_record": False,
                "beside": (f"recorded BESIDE the verdict of record, not as it: the check {task_id}'s issuer appointed is "
                           f"{_whose}, and his signature reads that one (§10.2: the check is whoever he appoints, the "
                           f"signature his). Yours is evidence under `others` in `get_verdict(task_id={task_id})`; it unlocks no "
                           f"PASS.")} if _beside else {}),
            "state": _t.state.name if _t is not None else None,
            **({"overruled": _displaced,
                "overruled_note":
                    (f"this record REPLACED an instrument's {_displaced.get('verdict')} on the same "
                     f"delivery. That is yours to do (§10.3 keeps the verdict the issuer's act), and "
                     f"it is the one fact about this node a later reader has to weigh: an instrument "
                     f"ran the criteria and disagreed with you. Both are kept — `get_verdict "
                     f"{task_id}` shows the displaced one beside yours.")} if _displaced else {}),
            **({"kept_out_of_the_record": sorted(_extra),
                "kept_out_note": (f"{len(_extra)} observation(s) name no criterion of this node, so they "
                                  f"are not part of the verdict (§2: the criteria ARE the "
                                  f"obligation) — the verdict itself was recorded.")} if _extra else {}),
            **({"contradictory": _both,
                "contradictory_note": "each was said both `held` and `failing` — one probe is one observation "
                                      "wherever it is cited, so it is recorded as NOT holding."} if _both else {}),
            "next": (f"the node is still {_t.state.name if _t is not None else 'where it was'}: "
                     + ("its issuer checks it himself, his PASS the check and the signature both." if _who == "self"
                        else f"its PASS waits on {_whose} record.") if _beside else
                     f"this is the RECORD, not the move: the node is still "
                     f"{_t.state.name if _t is not None else 'where it was'}. Signal it — "
                     f"`signal(task_id={task_id}, signal={_sig})` signed by <issuer> — and read the record back any time with "
                     f"`get_verdict(task_id={task_id})`.")}


def with_the_kept(engine: Engine, out: dict, root_id: Optional[str], me: str) -> dict:
    """The frontier `out` with what waits for its review: each authoring kept (`Authorings.kept`) and each act held
    (`Engine.draft`), a step of whoever answers it with what is missing, its lifts and its bound, or — a machine's to
    answer, not yet its person's — work under way; and one that lapsed, said. Beside the engine's own frontier: its nodes
    may not be in the graph, and nothing is dispatched on them."""
    steps, working, kept = [], [], engine.authorings.kept
    here = lambda n: n not in engine.authorings.held() and (not root_id or str(root_id) in engine.authorings.lineage(n))
    for node in filter(here, kept):
        t, rec = engine.graph.get_task(TaskId(node)), engine.authorings.kept_record(node)
        if engine.lands_kept(node) is not None:
            working.append(_under_way(node, t, "has its plan written and kept"))
            continue
        by = rec["by"] if t is None or rec["build"].get("closed") else persons_over(t.assignee)
        if engine.made_since(node):             # …what lands is the act made after this go: its step is said below
            continue
        bound = t.deadline if t is not None else datetime.fromisoformat(rec["until"])
        apart = rec.get("refused") and engine.beside_the_kept(node) is None and engine.drafts.held(node) is not None
        with engine.drafts.at(engine.beside_the_kept(node)) if rec.get("refused") else engine.drafts.read(node, True):
            file = rec["build"].get("plan") if apart else engine.held_file(node)
            steps.append(_held_step(
                engine, node, by, me, said("KEPT", id=node), "LANDS_KEPT", bound,
                rec.get("refused", "").replace(WAITS, ""), assignee=rec["build"].get("assignee"), name=rec["request"][:80],
                go_plan=rec["build"].get("plan"), over_held=engine.held_before(node), apart=bool(apart), **({"plan": file} if file else {})))
    for at in engine.drafts.ids():
        with engine.drafts.at(at):
            node = engine.drafts.node_of(at)
            t, rec, read = engine.graph.get_task(TaskId(node)), engine.drafts.record(node), engine.drafts_review(node)
            kept = engine.authorings.kept_record(node)
            # …an authoring's own is said with it; another party's, and one made since a go never held itself, apart
            if kept and (not kept.get("refused") or at == engine.beside_the_kept(node)) or not here(node):
                continue
            since, file = kept and at == engine.made_since(node), rec.get("go_on") if rec.get("go_on") == read.get("of") else None
            machine = engine.workforce.is_system_executor(rec["party"]) or persons_over(rec["party"]) != rec["party"]
            if machine and engine.issuer_verbs is not None and not read.get("persons"):
                working.append(_under_way(node, t, f"has {rec['kind']} held for its review"))
                continue
            bound = datetime.fromisoformat(rec["until"]) if "until" in rec else t and t.deadline
            steps.append(_held_step(engine, node, persons_over(SYSTEM) if machine else rec["by"], me,
                                    said("HELD_ON", kind=rec["kind"].upper(), id=node), "LANDS_SENT", bound,
                                    held=rec["kind"], **({"go_plan": file, "over_held": False} if kept else {}),
                                    **({"plan": file} if kept and file else {})))
            if since and rec["kind"] == SPLIT_DRAFT:
                steps[-1]["directive"] += (f" It was made after the go kept there, given on {kept['build'].get('go_on')}: landed, it "
                                           f"takes that go's place, and nothing of that go is issued.")
    if steps:
        out = {**out, "steps": [*steps, *(out.get("steps") or ())], "stuck": False, "directive": steps[0]["directive"]}
    if working:
        out = {**out, "in_flight": [*(out.get("in_flight") or ()), *working]}
    if lapsed := list(dict.fromkeys([*engine.authorings.lapsed(), *engine.drafts.lapsed()])):
        out = {**out, "lapsed": [f"the plan kept for '{n}' went unanswered past its bound: nothing of it was issued; a new "
                                 f"authoring starts it again" for n in lapsed]}
    return out


def _under_way(node: str, t, what: str) -> dict:
    return {"task_id": node, "state": t.state.name if t is not None else None, "opens_with": "nothing: it lands by itself",
            "why": f"{what} — the system reads its review and answers it"}


def _whose_step(engine: Engine, node: str, poser, me: str) -> str:
    """Whose the step of what is held on `node` is, as `me` reads it: its poser's — who may always take it back — to
    himself, and to all where every answer is his; else one's whose an answer is, the reader where he is one."""
    asked, his = _asked(engine, node), _his_to_answer(engine, node, poser)
    if str(poser) == me or his == asked:
        return str(poser)
    if _his_to_answer(engine, node, me):
        return me
    whose = engine.whose_finding(node, next(k for k in asked if k not in his))
    return str(persons_over(SYSTEM) if engine.system_moves_for(whose) else whose)


def _not_all_his(engine: Engine, node: str, by: str, poser, lifts: dict) -> str:
    """What a held step tells `by` where the answers are not all its poser's: the findings that are his, or whose they
    are, and his own move with the act — to give it again or take it back —, or whose its landing is."""
    his, asked, call = _his_to_answer(engine, node, by), _asked(engine, node), f"get_review(task_id={node})"
    out = said("YOURS_TO_ANSWER", id=node, **listing("; ".join(his), his, call)) if his else said(
        "THEIRS_TO_ANSWER", whose=_whose_step(engine, node, poser, ""), **listing("; ".join(asked), asked, call))
    if asked == [NO_VERDICT]:
        out = said("REVIEW_UNHAD", cause=engine.drafts_review(node).get("cause"), again=lift_call(lifts["review"])) + out
    return out + (said("GIVEN_AGAIN", go=lift_call(lifts["again"]), withdraw=lift_call(lifts["withdraw"])) if "again" in lifts
                  else "Once answered," + said("LANDS_SENT", id=node) if "withdraw" in lifts else said("THEN_ITS_POSER", poser=poser))


def the_held_before(engine: Engine, node: str) -> str:
    """What a go kept on `node` waits on first (`Engine.waits_on_the_held`): the act held there, its findings, and its two
    lifts — its answers, or its withdrawal."""
    left, drafted = engine.open_l2_findings(TaskId(node)), f"dispute_finding(task_id={node}, criterion=<key>, why=<why>, draft=true)"
    return (f"{named(engine.drafts.record(node))}, is held there before it, and "
            + (f"its review left open: {'; '.join(asked_again(engine.drafts_review(node), left).get(k, k) for k in left)}. "
               f"Answer each, `{drafted}`" if left else
               f"its review is unread. `review_decomposition(task_id={node}, draft=true)` reads it"
               + (f", or answer `{drafted.replace('<key>', repr(NO_VERDICT))}`, contact deciding (§9.9)"
                  if engine.drafts_review(node) else ""))
            + f"; or take it back, `auto_decompose(root_id='{node}', withdraw=true)`"
            + (", the later go staying kept" if engine.held_before(node) else ""))


def _held_step(engine: Engine, node: str, by, me: str, what, lands: str, bound, refused: str = "", apart: bool = False,
               **more) -> dict:
    """The step of what is kept on `node` for its review: what it is (`what`), what of it is missing, and how each is
    lifted — its landing said by the template `lands`. `by` gave it: whose the step is, its reader's (`_whose_step`).
    `apart`: what is held there is another party's act, so nothing of it is said as this go's, and none of its lifts is."""
    t = engine.graph.get_task(TaskId(node))
    at = engine.drafts.held(node)
    # …nothing held there — the act a go waited on taken back —, nothing is left to answer or take back: it lands
    left = [] if apart or at is None else engine.open_l2_findings(TaskId(node))
    read = {} if apart else engine.drafts_review(node)
    why = asked_again(read, left)
    first = at is not None and at == engine.waits_on_the_held(node)
    missing = (f"{refused and refused + '. '}Before it lands: {the_held_before(engine, node)}. Then{refused and ', the cause gone,'}"
               if first else
               f"{refused}. Write the plan anew, or, the cause gone," if refused else
               said("REVIEW_UNANSWERED", id=node, **listing("; ".join(why.get(k, k) for k in left), left,
                                                             f"get_review(task_id={node})")) if left else
               "every finding is answered:" if left == [] else
               f"its review could not be had ({read.get('cause')}). Run `review_decomposition(task_id={node}, draft=true)` "
               f"again, or answer "
               f"`dispute_finding(task_id={node}, criterion={NO_VERDICT!r}, why=<why>, draft=true)`: contact decides (§9.9); then" if read else
               said("REVIEW_UNREAD", id=node))
    until, poser = bound and on_the_wall(engine.graph, bound), by
    by = poser if refused or first else _whose_step(engine, node, poser, me)
    lifts = _the_go_again(engine, node) if apart else _lifts(engine, node, who=by)
    lifts = {"land": lifts["land"]} if at is None and not refused else lifts
    how = (f"{refused and refused + '. '}Write the plan anew, or{refused and ', the cause gone'}, give this go again: "
           f"`{lift_call(lifts['again'])}`. An act of {engine.drafts.record(node)['party']}'s is held there, no part of this go: "
           f"while it is, `land=true` is refused.") if apart else missing + said(lands, id=node) if "land" in lifts or refused or first else _not_all_his(engine, node, by, poser, lifts)
    return {"task_id": node, "name": t.label() if t is not None else node, "state": t.state.name if t is not None else None,
            "action": Action.CHECK_PLAN.value, "assignee": str(t.assignee) if t is not None else None, "criteria": [],
            "performed_by": str(by), "mine": str(by) == me, "persons": not engine.workforce.is_system_executor(str(by)),
            "parallel_ok": False, "open_findings": left or [], "lifts": lifts,
            "call": advancing(lifts, aw := "a new plan" if apart or refused and not first else awaits(read, left)),
            "awaits": aw, "until": until and until.isoformat(timespec="minutes"),
            "directive": what + how
                         + (said("UNTIL", until=until.isoformat(timespec="minutes")) if until else ""), **more}


@one_read
def next_steps(engine: Engine, root_id: Optional[str] = None, actor: Optional[str] = None) -> dict:
    """The PARALLEL frontier: EVERY currently actionable node at once, priority-ordered. Steps with
    parallel_ok=true are independent execute-leaves (their Dep producers PASSED). Delegate each you hold to
    its own executor subagent CONCURRENTLY and do the non-parallel steps (accept/validate/rework/resolve/deliver)
    yourself in the returned order; `mine=false` steps are another party's (`performed_by`) — visible
    but hands-off. complete=True only at the root's DONE/PASS. Returns {complete, steps, waiting} — to an agent's MCP
    client as each move of yours once over the ids it is owed on, your held acts by what they await, the rest counted;
    `section=` opens one part: `steps` (each with its name and what its check left unmet), `held`, `taken`, `offered`, `waiting`,
    `person`, `challenge`, `refuted`, `flags`, `others`.
    `actor=<name>` asks as someone else — for a person driving their own graph from the CLI. Answers at once: the one
    wait on a run is the server's (`POST /api/wait`), never a verb's, for a call held for minutes holds its client's
    turn. An offer (an OFFERED node awaiting ACCEPT) is named with its holder, not spelled out: `get_task` holds its
    contract."""
    me = actor or caller_id()
    out = with_the_kept(engine, _mark_mine(engine, engine.next_steps(TaskId(root_id) if root_id else None), actor),
                        root_id, me)
    steps = out.get("steps") or []
    if any(is_offer(s) for s in steps):
        out["steps"] = [_named_offer(engine, s) if is_offer(s) else s for s in steps]
    return {**out, **_taken_by(engine, root_id, me), **the_gate_said(engine)}


#: the states of a node its executor holds taken: consented to and not yet handed in (§12.13, Inv-1: bound by his ACCEPT)
TAKEN = frozenset({State.EXECUTING, State.REWORKING, State.BLOCKED})


def _taken_by(engine: Engine, root_id: Optional[str], me: str) -> dict:
    """`taken`: the statement of every node `me` holds taken under the read — its description and each criterion's text
    with the person's words on it (`asked`): the packet his ACCEPT binds him to (Inv-1, §12.3), what his move works
    from, where a step carries only its name. An offer is not taken: its statement is its holder's to read before
    consenting (`get_task`)."""
    nodes = [t for t in beneath(engine.all_tasks(), root_id) if t.state in TAKEN and str(t.assignee) == me]
    return {"taken": [{"task_id": str(t.id), "name": t.label(), "description": t.spec.description,
                       "criteria": [{"name": c.name, "description": c.description, "asked": c.asked}
                                    for c in t.spec.criteria]} for t in nodes]} if nodes else {}


def the_gate_said(engine: Engine) -> dict:
    """The Level-2 gate's being off, said wherever the project's state is read, in any mode; nothing while it is on."""
    return {} if l2_gate_on(engine.graph) else {"l2_gate": False, "l2_gate_off": (
        "The plan review is OFF for this project: splits and goals start unreviewed, contact alone checks them (§9.9). "
        "`set_mode(l2_gate=true)` turns it on.")}


def is_offer(s: dict) -> bool:
    """A step that only asks its holder's consent to an OFFERED node, with no plan hole, flag or authoring to say over
    it."""
    return (s.get("action") == Action.ACCEPT and s.get("state") == "OFFERED" and not s.get("unmet_checks")
            and not s.get("flags") and not s.get("written_over"))


def _named_offer(engine: Engine, s: dict) -> dict:
    """An offer as the frontier carries it: what, whose, and to its holder how to take it. Spelled out, 243 offers made
    one frontier 271,290 characters, past what a client reads (2026-11-20)."""
    t = engine.graph.get_task(TaskId(s["task_id"]))
    hands = s.get("mine") and hands_at(engine.graph, t)
    how = (f"NOT YOURS — {s.get('performed_by')}'s to take." if not s.get("mine") else
           f"ACCEPT it (consent is yours); then {hands} performs it in a clean session — do not build it yourself. "
           f"`get_task` holds its contract." if hands else
           "TAKE it when you start its work: signal ACCEPT (or CHALLENGE if its spec is wrong). `get_task` holds its "
           "contract.")
    keep = ("task_id", "name", "state", "action", "assignee", "performed_by", "signed_by", "mine", "role", "optional",
            "call")
    if s.get("waits_for_start"):
        how = said("WAITS_FOR_START") + how
    return {**{k: s[k] for k in (*keep, "waits_for_start") if k in s}, "directive": how,
            **({"deadline": t.deadline.isoformat()} if t is not None and t.deadline and not t.deadline_supplied else {})}


def tech_report(engine: Engine, text: str, task_id: Optional[str] = None, actor: Optional[str] = None) -> dict:
    """Rarely: report a defect of the SYSTEM itself (not of the task) that leaves you no honest move. Moves nothing."""
    return {"filed": engine.tech_report(text, "mcp", actor or caller_id(), task_id)}


def tech_reports(engine: Engine, resolved: bool = False) -> dict:
    """The OPEN tech reports filed in this project — {count, resolved_count, reports: [{id, at, node, role, actor,
    addressee, text}]}, oldest first: each from its `actor` to its `addressee`, who can act on it. `resolved=true` lists
    the resolved ones too, each with `resolved_at`, `resolved_by` and `how`."""
    whole = engine.tech_reports(resolved=True)
    still = [r for r in whole if not r.get("resolved_at")]
    return {"count": len(still), "resolved_count": len(whole) - len(still), "reports": whole if resolved is True else still}


def resolve_report(engine: Engine, report_id: str, how: str, actor: Optional[str] = None) -> dict:
    """Resolve a tech report you were sent or wrote (`tech_reports` names each one's `addressee` and `actor`): say `how`
    it was dealt with. It leaves every open count and stays in the log (`tech_reports(resolved=true)`)."""
    out = engine.resolve_report(report_id, how, actor or caller_id())
    return {"error": out} if isinstance(out, str) else {"resolved": out}


# Registry: name -> function — the STRUCTURAL surface (this module is L1: core+engine only).
# The verbs that spawn LLM runs (auto_decompose / validate / validate_result) live in gfso.tools_llm,
# whose TOOLS dict is the COMPLETE transport registry (structural ∪ LLM) the binding layers use.
TOOLS = {
    "get_task": get_task, "project": project, "get_checks": get_checks, "get_graph": get_graph,
    "list_holes": list_holes, "get_review": get_review, "get_verdict": get_verdict,
    "dispute_finding": dispute_finding,
    "available_actions": available_actions, "metrics": metrics,
    "usage": usage,
    "create_task": create_task, "decompose": decompose,
    "revise": revise, "edit_accepted_risks": edit_accepted_risks, "edit_scope": edit_scope,
    "edit_criteria": edit_criteria, "reassign": reassign,
    "reopen": reopen,
    "add_dependency": add_dependency, "remove_dependency": remove_dependency, "map_criterion": map_criterion,
    "signal": signal, "record_verdict": record_verdict, "claim_drift": claim_drift,
    "probe_inputs": probe_inputs,
    "next_steps": next_steps,
    "tech_report": tech_report, "tech_reports": tech_reports, "resolve_report": resolve_report,
}
