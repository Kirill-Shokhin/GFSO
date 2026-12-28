"""A split's admission (§11.5) — the decomposer's act on his own node, outside the twelve signals and logged.

Over the graph and its store alone, so a host embedding the core with no `Engine` performs the same act the engine
does: the split AS IT WILL STAND is built once (`will_stand` → `Split`), the Syntactic battery reads it before anything
is written (`refuse_unless_syntactic`), and the writes apply it — the children's ASSIGNs (the protocol's own signals)
in `Split.issue` order, the node's mappings set to `Split.node`'s, the split's register (`admit_register`).
"""
from __future__ import annotations

import dataclasses
import json
from datetime import datetime
from typing import Optional

from gfso.core.graph import Graph
from gfso.core.graph.model import (project_max_iterations, admission_key, dep_scope, drops_key, non_leaf_ids, on_the_wall, parent_waits, project_now,
                                   register_log_key, retires_key, unmaps_key)
from gfso.core.graph.mutations import InvariantViolation, Schedule, declare, one_per_pair, producers_of
from gfso.core.protocol.procedure import admission_defects
from gfso.core.handlers.structural import run_structural
from gfso.core.types import (TERMINAL_STATES, AgentId, CriterionMapping, DepEdge, Register, RiskMapping, Signal, SignalData,
                             Spec, State, Task, TaskId, seams_apart, settled_positive)

from gfso.core.graph.review import HEARD_ON, SIGNED, digest, draft_record_key, signs, split_read

from .loop import refresh_checks
from .undecided import Undecided, amid
from .validation import AdmissionRefused, hole_kind, issuing_condition, no_live_deadline, unmapped


@dataclasses.dataclass(frozen=True)
class Split:
    """The split AS IT WILL STAND once this admission's writes apply — the one object the battery reads and the writes
    apply. Checked over one description and written from others, the act was refused after it had written (a mapping
    counted and never stored, a contract revised before a refused admission, a re-issued child's old Dep edge read as
    standing — critic r8)."""
    node: Task          # its contract, its mappings onto the children below, its register
    children: tuple     # the active children, each with the contract this act gives it
    edges: tuple        # the Dep pairs of the node's scope, a named child's declared ones as this act declares them
    deadlines: dict     # the standing deadlines CHECK-3 reads
    issue: tuple        # the ids this act ASSIGNs, producers before their consumers
    drops: tuple        # the children it leaves out
    declared: dict      # child → the declared edges into it this act writes (§15.1), whole, where it writes them


def declared_by(children: list[tuple], deps: Optional[dict] = None) -> dict:
    """{named child: the declared edges into it this act writes, whole} — those `deps` gives it (child → edges), with
    those its spec's `depends_on` entries declare (`seams_apart`); a child whose spec the caller wrote in the wire's
    form gets its edges from it, as when they were its criteria. A child neither names keeps the edges it has."""
    out = {}
    for cid, spec, *_ in children:
        kept, carried = seams_apart(spec, cid)
        if (given := (deps or {}).get(str(cid))) is not None or kept is not spec:
            out[str(cid)] = one_per_pair(tuple(given or ()) + carried)
    return out


def reads_of(graph: Graph, declared: dict, cid, spec) -> tuple:
    """The producers a child named by the act reads as the split will stand (`producers_of`)."""
    return producers_of(spec, declared[str(cid)] if str(cid) in declared else graph.declared_edges(cid))


def _bare(children: list[tuple]) -> list[tuple]:
    """The children with their specs read as contracts — no entry that only declares an edge (`seams_apart`)."""
    return [(cid, seams_apart(spec, cid)[0], *rest) for cid, spec, *rest in children]


def will_stand(graph: Graph, parent, children: list[tuple], covers: dict, register: Optional[Register] = None,
               replace: bool = False, drops: tuple = (), contract=None, deps: Optional[dict] = None,
               risks: Optional[dict] = None) -> Split:
    """The split this admission leaves: its active children without the `drops`, the named `children`
    (`(id, spec, assignee, …)`) re-issued or created with the edges `declared_by` gives them, the node under its new
    `contract` where one is given, mapped by `covers` (child → criteria) — onto the standing pairs, or replacing them —
    only onto its criteria and its active children, its risk nodes as `risks` (child → components) names them — a child
    named there has exactly those, the others keep theirs — and carrying `register` where one is given."""
    declared, children = declared_by(children, deps), _bare(children)
    out = {str(d) for d in drops}
    mine = {str(k.id): k for k in graph.get_active_children(parent.id) if str(k.id) not in out}
    for cid, spec, assignee, *_ in children:
        was = mine.get(str(cid))
        mine[str(cid)] = (dataclasses.replace(was, spec=spec, assignee=assignee) if was is not None else
                          Task(id=TaskId(str(cid)), spec=spec, assignee=assignee, parent_id=parent.id))
    spec = contract if contract is not None else parent.spec
    names = {c.name for c in spec.criteria}
    # a standing pair goes with its criterion or its child, as a re-authoring prunes it; a pair this act declares
    # stands as declared, so the battery names the one onto no criterion or no child (CHECK-1's invalid mapping)
    kept = () if replace else tuple(m for m in parent.criterion_mappings
                                    if m.criterion_name in names and str(m.child_id) in mine)
    added = tuple(CriterionMapping(c, TaskId(str(cid))) for cid, cs in covers.items() for c in cs)
    pairs = {(m.criterion_name, str(m.child_id)): m for m in kept + added}
    # …a child's risk nodes as this act names them, a re-admission versioning the split as its mappings do; one goes
    # with its child, not with its component, which a later register may name (admitted apart, `admit_register`) —
    # a pair onto one the register lacks covers nothing CHECK-5 reads
    risks = {str(k): tuple(v) for k, v in (risks or {}).items()}
    nodes = (tuple(m for m in parent.risk_mappings if str(m.child_id) not in risks)
             + tuple(RiskMapping(c, TaskId(k)) for k, cs in risks.items() for c in cs))
    node = dataclasses.replace(parent, spec=spec, criterion_mappings=tuple(pairs.values()),
                               register=register if register is not None else parent.register,
                               risk_mappings=tuple(dict.fromkeys(m for m in nodes if str(m.child_id) in mine)))
    named = {str(c[0]) for c in children}
    scoped, deadlines = dep_scope(graph, parent.id)
    edges = ({(str(e.from_id), str(e.to_id)) for e in scoped
              if str(e.to_id) not in out and (e.discovered or str(e.to_id) not in named)}
             | {(p, cid) for cid in named for p in reads_of(graph, declared, cid, mine[cid].spec)})
    return Split(node, tuple(mine.values()), tuple(sorted(edges)), deadlines,
                 _producers_first([str(c[0]) for c in children], edges), tuple(drops), declared)


def _producers_first(ids: list, edges) -> tuple:
    """The issue order: a child after every producer this act re-issues with it. Issued one ASSIGN at a time in the
    caller's order, a consumer's new edge met its producer's OLD one and the signal gate refused a phantom cycle
    mid-issue (critic r8). Producers first, every edge a new contract meets runs into a node already re-issued or one
    this act does not touch, so it is an edge of the split as it will stand, which the battery found acyclic."""
    left, done = list(ids), []
    while left:
        ready = [i for i in left if not {a for a, b in edges if b == i and a in left}] or left[:1]
        done += ready
        left = [i for i in left if i not in ready]
    return tuple(done)


def refuse_unless_syntactic(graph: Graph, parent, children: list[tuple], covers: dict,
                            register: Optional[Register] = None, replace: bool = False, drops: tuple = (),
                            contract=None, check: bool = True, deps: Optional[dict] = None,
                            risks: Optional[dict] = None) -> Split:
    """§11.5: "a split is admitted to execution only if it passes [the Syntactic level], save what no act of its
    decomposer lifts, which is reported rather than gated". The battery runs over the split as it WILL stand
    (`will_stand`) before anything of the act is written, and the act then writes THAT split (`Split`). It sat on each
    child's ACCEPT instead, a refusal its executor could not lift under any delegation (§12.16 (ii); sync audit,
    corner 9). What breaks a split admitted clean — a revision of the contract, a child cancelled — is a flag on the
    decomposer's plan (§12.10), never a hold on work already issued. `check=False`: the object without the battery
    (an engine whose signal validation is off gates no plan)."""
    split = will_stand(graph, parent, children, covers, register, replace, drops, contract, deps, risks)
    kids = list(split.children)
    holes = () if not check else tuple(
        f"{c.check_name}: {c.details}"
        for c in run_structural(split.node, kids, list(split.edges), non_leaf_ids(graph, kids), split.deadlines)
        if not c.passed and not c.skipped and hole_kind(c.check_name) == "gate")
    if holes:
        raise AdmissionRefused(f"the split of {parent.id} as it would stand fails the Syntactic level (§11.5): "
                               + "; ".join(holes) + " — send it whole in one `decompose` (`covers`, `accepted_risks`, "
                               "`drops`); a standing child named unchanged keeps its contract and its work", holes)
    return split


def named_unchanged(graph: Graph, parent, child: tuple) -> bool:
    """Does this act name a standing child of `parent` with its contract as it stands — its packet (§10.1), executor
    and deadline (when one is named)? Such a child is part of the split as it will stand and is not re-issued: a
    re-admission changes the split, a revision changes a child's contract (§11.5, §12.10), and re-ASSIGNing it re-offered
    work in progress, dropped its delivery and reopened a passed child (critic r14). The criteria it covers are no part
    of it: "a split maps each child to the criteria of t it is responsible for" (§2.4) — a remap is the split's
    (critic r15). An ABANDONED child stands in no split (§12.6): named, it returns to one — a reopen (§12.14), issued."""
    cid, spec, assignee, *rest = child
    t = graph.get_task(TaskId(str(cid)))
    return (t is not None and t.state != State.ABANDONED and str(t.parent_id) == str(parent.id) and t.spec == spec
            and str(t.assignee) == str(assignee) and (not rest or rest[0] is None or rest[0] == t.deadline))


def refuse_what_the_act_cannot_take(graph: Graph, parent, children: list[tuple], reopen_refusal, drops: tuple = (),
                                    register: Optional[Register] = None) -> None:
    """Everything the admission names, classified BEFORE the first write (§11.5: whole or nothing). The node: an
    admission is its decomposer's while it is live and not closing (§12.7). A named child: an active one is re-issued,
    an unknown id created; one that has LEFT the split — dropped, being cancelled, or a terminal R′ will not reopen
    (`reopen_refusal`, §12.14) — or that is ANOTHER node's child (D is a forest, §15.3: ASSIGN on its id would re-author
    that other split) cannot be taken by this act. A drop: only an active child not yet terminal (§11.5). A register:
    only where a split will stand (§9.2, a leaf's is vacuous). Read one at a time inside the act, each of these was
    refused after the act had written (critic r7, r9)."""
    holes = []
    if parent.state in (State.IDLE, State.CANCELLING) or parent.state in TERMINAL_STATES:
        holes.append(f"{parent.id} is {parent.state.name}: a split is admitted while its node is issued, live and not "
                     f"closing (§12.7)")
    active = {str(k.id) for k in graph.get_active_children(parent.id)}
    for cid, *_ in children:
        t = graph.get_task(TaskId(str(cid)))
        if t is None:
            continue
        mine = str(t.parent_id) == str(parent.id)
        # out of the active set and not settled = dropped by an earlier re-admission, or being cancelled (§12.6)
        # …a passed child named as it stands stays where it stands: only a CHANGED one is a reopen (§12.14)
        why = (None if t.state == State.DONE and named_unchanged(graph, parent, (cid, *_)) else
               reopen_refusal(t.id) if t.state in TERMINAL_STATES else
               f"{cid} was dropped by an earlier re-admission or is being cancelled"
               if str(t.id) not in active or t.state == State.CANCELLING else None)
        if not mine:
            holes.append(f"{cid} is {t.parent_id or 'a root'}'s, not {parent.id}'s — a node has one parent (§15.3); "
                         f"a child of this split takes an id of its own")
        elif why:
            holes.append(f"{why} — it has left this split; a child that replaces it takes a new id")
    named, again = {str(c[0]) for c in children}, {str(k.id) for k in dropped_alive(graph, parent.id)}
    for d in drops:
        t = graph.get_task(TaskId(str(d)))
        if t is None or str(d) not in active | again or t.state in TERMINAL_STATES:
            holes.append(f"{d} is not an active, unsettled child of {parent.id}: a re-admission drops only those (§11.5)")
        elif str(d) in named:
            holes.append(f"{d} is both named and dropped by this act — the split as it will stand either has it or not")
    if register is not None and not (active - {str(d) for d in drops}) | named:
        holes.append(f"no split of {parent.id} will stand, and a leaf's register is vacuous (§9.2) — the register is "
                     f"admitted with the split it qualifies")
    if holes:
        raise AdmissionRefused(f"the admission of {parent.id}'s split cannot take what it names (§11.5): "
                               + "; ".join(holes), tuple(holes))


def dropped_alive(graph: Graph, parent_id) -> list[Task]:
    """The children an earlier re-admission dropped whose CANCEL never landed: out of the split and open, so to be named
    in `drops` again — it sends that CANCEL, and nothing else of the act is new."""
    active = {str(k.id) for k in graph.get_active_children(parent_id)}
    return [k for k in graph.get_children(parent_id)
            if str(k.id) not in active and k.state != State.CANCELLING and k.state not in TERMINAL_STATES]


def refuse_a_d_cycle(graph: Graph, task_id, parent_id) -> None:
    """D is a DAG (§15.3: "a cycle → infinite recursion → an A1 violation"). CHECK-2 sees one
    split at a time; the ancestor chain is only visible here, so the edge that would CLOSE a
    cycle is refused at the door rather than reported after the fact — a self-parented node was
    accepted through `create_task` and then owned itself, which no later check can undo (its own
    children query returns itself, and the AND gate would wait on it forever)."""
    if not parent_id:
        return
    if str(parent_id) == str(task_id):
        raise ValueError(f"{task_id} cannot be its own parent — D must be a DAG (§15.3)")
    seen, cur = {str(task_id)}, graph.get_task(parent_id)
    while cur is not None:
        if str(cur.id) in seen:
            raise ValueError(
                f"parent {parent_id} is a descendant of {task_id} — this edge would close a "
                f"cycle in the decomposition graph, and D must be a DAG (§15.3)")
        seen.add(str(cur.id))
        cur = graph.get_task(cur.parent_id) if cur.parent_id else None


def refuse_a_contract_that_pins_nothing(graph: Graph, task_id, spec) -> None:
    """A packet is admitted only if every criterion carries the procedure that decides it (A1).

    The requirement is the product's operationalization of A1 (§2 types a criterion as a
    DECIDABLE predicate, and an intention is not one) under Inv-1's pre-registration: written
    before the work it is a claim, written after it a description of whatever got built. It sits
    on the ISSUER's own act because of §12.16's conformance clause — a refusal must be liftable by
    the refused party's own moves, and the executor cannot author the contract he is offered.
    Until v4.1 it refused his ACCEPT instead, which is the same demand addressed to the one
    party who cannot meet it."""
    # …ON A CONTRACT BEING INSTALLED. A re-ASSIGN that keeps the criteria re-presents the contract in force
    # (§12.10), which was admitted on its own terms; refusing it under a probe rule added since leaves its issuer
    # only a rewrite of the probes — a move the machine issuer re-presenting a delivery does not make, so the
    # node waited in VALIDATING for a move nobody would make (§12.16 (ii)).
    standing = graph.get_task(task_id)
    if spec is None or (standing is not None and standing.spec.criteria == spec.criteria):
        return
    if defects := admission_defects(spec.criteria):
        raise ValueError(f"{task_id} cannot be assigned: " + "; ".join(defects))


def deadlines_the_act_sets(graph: Graph, parent, children: list[tuple], declared: Optional[dict] = None) -> dict:
    """§11.5: the admission gates the deadlines IT sets — a child's not inside a live parent's (item (6)), and a Dep
    crossing CHECK-3 reads where some choice of them orders every edge; the decomposer lifts both by his own choice.
    Where no choice orders them all — an end fixed, or the parent's deadline in the way — nothing is refused: the
    crossings stand as CHECK-3's flag for the issuers whose deadlines bound the choice. Returns the defaults
    `Schedule` chose for the children typing none (§2.5) — the deadlines this admission sets beside the typed ones."""
    now = project_now(graph)
    # THE ACT: every child this admission gives a version — a re-issued one too, standing on its own deadline, typed
    # as it was or, where supplied, re-chosen if it no longer fits (critic r2 over F3: left out, a re-issued child's
    # new Dep was invisible to the writer)
    act, typed, whose = {}, {}, {}
    for cid, spec, whose[str(cid)], *rest in children:
        cid, t, given = str(cid), graph.get_task(cid), (rest[0] if rest else None)
        stands = t.deadline if t is not None and t.deadline is not None and t.deadline > now and not given else None
        # …a supplied one stands only for the performer it was chosen for (`project_deadline_s`)
        same = t is not None and (whose[cid] is None or str(whose[cid]) == str(t.assignee))
        act[cid] = (given or (stands if stands and not t.deadline_supplied else None),
                    reads_of(graph, declared or {}, cid, spec),
                    stands if stands and t.deadline_supplied and same else None)
        if given:
            typed[cid] = given
    if spent := [cid for cid, dl in typed.items() if dl <= now]:
        # the whole admission, before any child is issued — refused one ASSIGN at a time, the split stood half-made
        raise ValueError(f"{', '.join(spent)}: a deadline already passed — a task is given out with a live deadline, "
                         f"one still ahead (§2.5)")
    if parent.deadline is not None and parent.deadline > now:
        for cid, dl in typed.items():
            if dl >= parent.deadline:
                raise ValueError(f"{cid}'s deadline {on_the_wall(graph, dl):%Y-%m-%d %H:%M} is not inside its parent "
                                 f"{parent.id}'s ({on_the_wall(graph, parent.deadline):%Y-%m-%d %H:%M}) — a child that may finish when its parent is "
                                 f"due cannot compose into it (§11.5, item (6)); give one before it")
    sched = Schedule(graph, parent, act, whose=whose)
    defaults = sched.defaults()
    # A STANDING DEADLINE STAYS unless the order this act leaves crosses it — a producer due at or after it, a consumer
    # at or before it, or the parent's bound (item (6)): a deadline is a packet field, so moving it is a version, made
    # only where forced. Re-chosen whenever the writer would pick another value, a cut edge re-issued the consumer at
    # work and moved its deadline EARLIER (critic over a39bb52, q2)
    at = lambda y: defaults.get(y) or act[y][0] or act[y][2] if y in act else sched.standing(y)
    due = parent.deadline if parent.deadline is not None and parent.deadline > now else None
    for c, (_d, _r, keep) in act.items():
        if keep is not None and c in defaults and (due is None or keep < due) \
                and all(not (pd := at(p)) or pd < keep for p in sched.reads[c]) \
                and all(not (cd := at(k)) or keep < cd for k in sched.read_by[c]):
            defaults[c] = keep
    # A CHILD ITS ASSIGN WILL CARRY NO DEADLINE FOR asks the packet gate's own question here, new or re-issued: a
    # re-issued one whose deadline has lapsed under a parent leaving no default was refused mid-act (critic r10)
    for c in (c for c, (d, _r, _k) in act.items() if d is None and not defaults.get(c)):
        t = graph.get_task(c)
        if why := no_live_deadline(graph, t, None if t is not None else parent.id):
            raise ValueError(f"{c} types no deadline: {why}")
    sets = {**{c: d for c, (d, _r, _k) in act.items() if d}, **{c: d for c, d in defaults.items() if d}}
    # the choice is of "the deadlines the admission sets, its unissued children's" (§11.5): an issued child's stands
    # fixed — its re-issue is a revision, whose crossing is a flag (§12.10), at this door as at `add_dependency`
    issued = {c for c in act if graph.get_task(c) is not None}
    free = Schedule(graph, parent, {c: ((sets.get(c) if c in issued else None), r, None)
                                          for c, (_d, r, _k) in act.items()}, whose=whose)
    dl = lambda tid: sets.get(tid) or free.standing(tid)
    # gated "where some such choice orders every edge" (§11.5): the system, the deadlines it sets freed, not each
    # edge — bounded by the parent only while its deadline is ahead; the defaults are ordered wherever an order
    # with a margin of lead exists, so the decomposer types the rest
    crossed = [(p, c) for c in sets for p in act[c][1] if (pd := dl(p)) and pd >= sets[c]]
    if crossed and free.orderable():
        p, c = crossed[0]
        raise ValueError(f"{c} depends on {p}, whose deadline {on_the_wall(graph, dl(p)):%Y-%m-%d %H:%M} is not "
                         f"before {c}'s {on_the_wall(graph, sets[c]):%Y-%m-%d %H:%M} — a consumer cannot be due before its producer (CHECK-3, §11.5); "
                         f"order the deadlines this split sets")
    return {c: d for c, d in defaults.items() if d and d != act[c][2]}   # a re-issued child that still fits rides as is


def _refuse_ids_alike(graph: Graph, children: list) -> None:
    """Two ids a file system's case merges are one node's temp and session on a Windows server: a sibling read another's file with no edge
    between them, and the second's session crashed (critic, ran). Refused before anything stands: the plan is the one to rename."""
    seen = {str(t.id).casefold(): str(t.id) for t in graph.all_tasks()}
    for child in children:
        name = str(child[0])
        if seen.setdefault(name.casefold(), name) != name:
            raise ValueError(f"{name} and {seen[name.casefold()]} differ only by case: a node's id must differ from another's by more")


def as_drafted(graph: Graph, parent, children: list[tuple], covers: Optional[dict] = None, replace: bool = False,
               register: Optional[Register] = None, drops: tuple = (), contract=None, deps: Optional[dict] = None,
               risks: Optional[dict] = None, **_) -> Split:
    """The split an act names, as it will stand (`will_stand`), off the act's own arguments."""
    return will_stand(graph, parent, children, {str(k): tuple(v) for k, v in (covers or {}).items()}, register, replace,
                      drops, seams_apart(contract, parent.id)[0], deps, risks)


_NONE = object()


def items_of(x) -> dict:
    """What a stated value is made of, item by item: a contract's fields and its criteria by name, a register's entries
    and components, a set of edges, components or pairs."""
    if isinstance(x, Spec):
        return {**{f.name: getattr(x, f.name) for f in dataclasses.fields(x) if f.name != "criteria"},
                **{("criterion", c.name): c for c in x.criteria}}
    if isinstance(x, dict):
        return x
    if isinstance(x, Register):
        return {**{("risk", n.item): n for n in x.items}, **{("component", c): c for c in x.components}}
    return {y: y for y in x or ()}


def said(item) -> str:
    """An item of a stated value (`items_of`, `flat`), named."""
    if isinstance(item, DepEdge):
        return f"the edge {item.from_id}→{item.to_id}"
    if isinstance(item, tuple):
        return " ".join(map(said, item if item[:1] != ("act",) else item[1:]))
    return str(item)


def _at_first_lacking(k, other: dict):
    """An item's path cut at its first level under its section that `other` lacks: a child, not each field of its
    contract."""
    has = {*other, *(j[:i] for j in other if isinstance(j, tuple) for i in range(2, len(j)))}
    return next((k[:i] for i in range(2, len(k)) if k[:i] not in has), k) if isinstance(k, tuple) else k


def changes(held, later) -> list[str]:
    """What `later`, a whole value, does to `held`: each item of it changed, and each it dropped named at the first
    level of its path `later` lacks."""
    h, l = items_of(held), items_of(later)
    gone = dict.fromkeys(k if k in l else _at_first_lacking(k, l) for k in h if h[k] != l.get(k, _NONE))
    return [f"{said(k)} {'changed' if k in l else 'dropped'}" for k in gone]


def added(held, later) -> list[str]:
    """What `later`, a whole value, adds to `held`: each item it states that `held` does not, named at the first level
    of its path `held` lacks."""
    h, l = items_of(held), items_of(later)
    return [f"{said(k)} added" for k in dict.fromkeys(_at_first_lacking(k, h) for k in l if k not in h)]


def dropped(base, held, later) -> list:
    """The items `held` changed of `base` that `later`, stating the same value whole, carries as `base` had them."""
    b, h, l = map(items_of, (base, held, later))
    return [k for k in dict.fromkeys([*h, *b]) if h.get(k, _NONE) != b.get(k, _NONE) == l.get(k, _NONE)]


def flat(x, at: tuple = ()) -> dict:
    """{path: leaf} of a value, every field down to its items (`items_of`) — what one structural diff reads."""
    if isinstance(x, (dict, Spec, Register)):
        return {k: v for key, y in items_of(x).items() for k, v in flat(y, (*at, key)).items()}
    if isinstance(x, tuple) and not isinstance(x, DepEdge):     # …an item a record (a scope's), by its whole text
        return {(*at, json.dumps(y, sort_keys=True, default=str) if isinstance(y, (dict, list)) else y): True for y in x}
    return {at: x}


def child_value(t: Task) -> dict:
    """A child as the split carries it: its contract, executor, deadline — its rework bound as it stands."""
    return {"contract": t.spec, "executor": str(t.assignee) if t.assignee else None, "deadline": t.deadline,
            "max_iterations": None}


def split_value(graph: Graph, parent) -> dict:
    """The split that stands on `parent`, whole: what an act of its decomposer is a function on (`made_over`)."""
    kids = graph.get_active_children(parent.id)
    return {"children": {str(k.id): child_value(k) for k in kids},
            "mappings": {str(k.id): tuple(m.criterion_name for m in parent.criterion_mappings if m.child_id == k.id)
                         for k in kids},
            "deps": {str(k.id): tuple(graph.declared_edges(k.id)) for k in kids},
            "risks": {str(k.id): tuple(m.component for m in parent.risk_mappings if m.child_id == k.id) for k in kids},
            "drops": (), "register": parent.register, "contract": parent.spec, "max_iterations": None}


def made_over(graph: Graph, value: dict, args: tuple, act: dict) -> dict:
    """The split as it will stand once the act `args`, `act` is made over `value` — the one that stands, or the one its
    decomposer holds at the bar (§11.5: the split "changes only by a re-admission, the battery running over the split as
    it will then stand"). What the act names is read against `value`, so what stands only in a held draft can be dropped
    or unmapped by its author; a child it names with no contract keeps the one `value` gives it."""
    v = {k: dict(x) if isinstance(x, dict) else x for k, x in value.items()}
    v["children"], v["mappings"] = {k: dict(c) for k, c in v["children"].items()}, dict(v["mappings"])
    if both := {str(c[0]) for c in args[1]} & set(map(str, act.get("drops") or ())):
        raise AdmissionRefused(f"{', '.join(sorted(both))}: both named and dropped by this act — the split as it will "
                               f"stand either has it or not", tuple(sorted(both)))
    for d in map(str, act.get("drops") or ()):
        if d not in v["children"] or graph.get_task(TaskId(d)) is not None:
            v["drops"] = tuple(dict.fromkeys((*v["drops"], d)))
        for field in ("children", "mappings", "deps", "risks"):
            v[field].pop(d, None)
    _, kids, covers = args
    stood = lambda cid: (t := graph.get_task(TaskId(cid))) and child_value(t)
    kids = [(str(c[0]), c[1] or (v["children"].get(str(c[0])) or stood(str(c[0])) or {}).get("contract"), *c[2:])
            for c in kids]
    for cid, spec, assignee, *rest in kids:
        was = v["children"].get(cid) or stood(cid) or {}
        v["children"][cid] = {"contract": seams_apart(spec, cid)[0],
                              "executor": str(assignee) if assignee else was.get("executor"),
                              "deadline": rest[0] if rest and rest[0] is not None else was.get("deadline"),
                              "max_iterations": rest[1] if rest[1:] and rest[1] is not None else was.get("max_iterations")}
        v["drops"] = tuple(d for d in v["drops"] if d != cid)
        for field in ("mappings", "deps", "risks"):
            v[field].setdefault(cid, ())
    v["deps"].update(declared_by(kids, act.get("deps")))
    v["risks"].update({str(k): tuple(c) for k, c in (act.get("risks") or {}).items()})
    named = {str(k): tuple(c) for k, c in (covers or {}).items()}
    v["mappings"] = {k: (named.get(k, ()) if act.get("replace") else tuple(dict.fromkeys((*ns, *named.get(k, ())))))
                     for k, ns in v["mappings"].items()}
    for c, k in act.get("unmap") or ():
        if c not in v["mappings"].get(str(k), ()):
            raise ValueError(f"`unmap` names {c} → {k}, a pair the split of {args[0]} as it will stand does not carry")
        v["mappings"][str(k)] = tuple(n for n in v["mappings"][str(k)] if n != c)
    for k in ("register", "contract", "max_iterations"):
        if act.get(k) is not None:
            v[k] = act[k]
    return v


def as_act(graph: Graph, parent, value: dict) -> tuple[tuple, dict]:
    """The admission that makes `value` of the split that stands: every child it names otherwise, its whole coverage,
    its drops, and each whole value it changes."""
    s = split_value(graph, parent)
    moved = lambda f, k: value[f].get(k, ()) != s[f].get(k, ())
    kids = [k for k, c in value["children"].items()
            if c != s["children"].get(k) or any(moved(f, k) for f in ("deps", "risks"))]
    return (parent.id, [(k, *value["children"][k].values()) for k in kids], dict(value["mappings"])), {
        "replace": True, "drops": value["drops"], "max_iterations": value["max_iterations"],
        **{f: value[f] if value[f] != s[f] else None for f in ("register", "contract")},
        **{f: {k: value[f][k] for k in kids if moved(f, k)} or None for f in ("deps", "risks")}}
def split_key(graph: Graph, split: Split) -> str:
    """A split as it will stand, as its review reads it (`review.split_read`) — who executes a child and by when are no
    part of it. Of the OUTCOME, not of the act: an act whose ASSIGN came back undecided names the same draft when it is
    made again over what of it stands, so its review is met and the act is finished."""
    return digest(split_read(graph, split.node, split.children, split.declared))


def standing_key(graph: Graph, parent) -> str:
    """`split_key` of the split that stands."""
    return split_key(graph, will_stand(graph, parent, [], {}))


#: what is kept to be answered (`Engine.draft`): a split's admission, a root's creation, a version of a standing root
SPLIT_DRAFT, ROOT_DRAFT, VERSION_DRAFT = "a split's admission", "a root's creation", "a root's version"
#: the setting of a graph a draft is written in over the project (`critic.runner.drafting`): its acts are the draft,
#: which its own review reads — not gated there, the gate is the landing's
DRAFTING = "drafting"


def the_drafts_review(storage, draft) -> dict:
    """The record of the review of the draft `draft` (`Drafts.id`, `review.draft_record_key`), or {}."""
    return json.loads(storage.get_critique(TaskId(draft_record_key(draft))) or "null") or {}


def took_the_drafts_review(storage, node, draft) -> None:
    """The draft landed, its review is the node's own record now — the draft's own let go —, and what the act that
    landed signed of it is recorded (`review.signs`): one record for every act a review bars — a split's admission, a
    root's creation, a version —, the node path's closings having had none (critic over L2_CLOSING_DESIGN)."""
    if rec := the_drafts_review(storage, draft):
        storage.store_critique(TaskId(str(node)), json.dumps(rec))
        storage.store_critique(TaskId(draft_record_key(draft)), "")
        signed = signs(rec)
        if signed["closed"] or signed["answered"]:
            log_ = json.loads(storage.get_critique(TaskId(f"{SIGNED}{node}")) or "[]")
            storage.store_critique(TaskId(f"{SIGNED}{node}"), json.dumps(
                [*log_, {"draft": str(draft), **signed, "ts": datetime.now().isoformat(sep=" ", timespec="seconds")}]))


def root_key(graph: Graph, task_id, spec, words=(), split=None) -> str:
    """A root as its creation names it, with the person's words recorded over it and those the act itself carries
    (`words`, a held version's: `Drafts.keep`) — what its reading reads. Each by its act and text, as an earlier build
    recorded it: when and under which id it was said moves no reading; the goal's own text is the spec's. `split`: the one
    it is posed with, read with it."""
    said = [{k: v for k, v in h.items() if k not in ("id", "at", "pending", "over")}
            for h in [*json.loads(graph.setting(f"{HEARD_ON}{task_id}") or "[]"), *words] if h["act"] != "goal"]
    return digest([ROOT_DRAFT, str(task_id), spec, json.dumps(said) if said else None, *([split] if split else [])])


def reads_less(old, new) -> bool:
    """Does a root's new contract need its reading again — its goal changed, or a criterion changed or gone? One that
    only adds criteria to the same goal leaves no obligation open its reading had closed."""
    goal = lambda x: (x.description, x.scope)
    return goal(new) != goal(old) or bool(set(old.criteria) - set(new.criteria))


def admit(graph: Graph, storage, log_at, parent_id, children: list[tuple], covers: Optional[dict] = None, *,
          replace: bool = False, register: Optional[Register] = None, drops: tuple = (), contract=None,
          max_iterations: Optional[int] = None, send, revise=None, reopen_refusal=None, check: bool = True,
          deps: Optional[dict] = None, risks: Optional[dict] = None, retire: tuple = (), bar=lambda split: {}) -> Split:
    """A split's admission (§11.5) — ONE act for every door: the engine's `decompose_task`, a child created into a
    split, and a host embedding the core with no `Engine`. Whole or nothing: everything the act names is classified
    and every refusal read BEFORE the first write, over the split as it will stand (`Split`); then the writes apply
    that split — the node's contract (`revise`, the issuer's act), its declared E_Dep edges (§15.1), the children's
    ASSIGNs (`send`, the protocol's own signals) producers first, the node's coverage, the drops, the register.
    Assembled once per door, the act was refused after it had written five rounds in a row (critics r5–r10).

    `children`: (id, spec, assignee[, deadline]) — created, or re-issued under its id. `deps`: child → the declared
    edges into it, whole (`declared_by`). `covers`: child → criteria; `replace` = those are the node's WHOLE coverage,
    else they add to the standing pairs. `risks`: child → the components it is the risk node for, its whole set in this
    act; a child it does not name keeps its own — the split's, never written into a child's packet (§11.5). `log_at()`: the
    log's length now, where the act's records stand in it. `bar(split)`: the last refusal before the first write — is the
    split as it will stand reviewed and answered (`Engine._over_its_review`) —, what it returns kept in the act's record."""
    parent = graph.get_task(TaskId(str(parent_id)))
    if parent is None:
        raise ValueError(f"parent {parent_id} not found")
    covers = {str(k): tuple(v) for k, v in (covers or {}).items()}
    declared, children = declared_by(children, deps), _bare(children)
    _refuse_ids_alike(graph, children)
    contract, carried = seams_apart(contract, parent.id)
    if contract is not None and contract != parent.spec and revise is None:
        raise ValueError(f"{parent.id}'s contract changes with its split, and only its issuer revises it (§10.1)")
    before = (set(parent.criterion_mappings), parent.register, parent.spec)
    fresh = tuple(d for d in drops if str(d) not in {str(k.id) for k in dropped_alive(graph, parent.id)})
    defaults = _refuse_before_writing(graph, parent, children, reopen_refusal, drops, register, declared,
                                      contract or parent.spec, carried)
    split = refuse_unless_syntactic(graph, parent, children, covers, register, replace, drops, contract, check,
                                    declared, risks)
    retired_now, over = settled_retired(graph, parent, split, retire), bar(split)
    # …read before the act writes: what its parts stood at. Admitted while a validation of the node is in flight too: that
    # run reads the parts' procedure its claim named when it began (`ValidationClaim.parts`), so the unmap drops nothing
    # it observed — and a wait is no move of the decomposer's that could lift a refusal (§12.16 (ii))
    unmapped_now = settled_unmapped(graph, parent, split)
    revised = [f"{parent.id}'s new contract"] if contract is not None and contract != parent.spec else []
    if revised:
        with amid(left=["the split"]):
            revise(contract)                                # the act's first write: refused, nothing stands
    log_was, edges_were = storage.get_critique(admission_key(parent.id)), storage.get_dep_edges()
    record_admission(storage, log_at(), parent.id, split, over)
    moved = declare(graph, [e for es in split.declared.values() for e in es] + list(carried), replacing=split.declared)
    # …a standing child named as it stands is re-issued only where the deadline the engine supplied it must move
    issued = {str(c[0]): c for c in children if not named_unchanged(graph, parent, c)
              or (str(c[0]) in defaults and graph.get_task(TaskId(str(c[0]))).deadline_supplied)}
    landed: list = []
    try:
        _issue(graph, send, parent, issued, split.issue, covers, defaults, max_iterations, landed)
    except InvariantViolation:
        # …the parent settled between the read above and the ASSIGN's own step: under it nothing is owed (§12.7), and
        # an act none of whose children stands leaves no record of them. One that stands keeps its admission, and the
        # half-split is said as any other refusal met here
        if landed or (why := issuing_condition(graph.get_task(parent.id), parent.id)) is None:
            raise
        _take_back(storage, parent.id, log_was, edges_were)
        raise ValueError(why) from None
    except Undecided as u:
        # …withdrawn, or its step failed and made no node, and it was the first: none of the act stands
        if not landed and (not u.sent or u.failed and graph.get_task(TaskId(u.task_id)) is None):
            _take_back(storage, parent.id, log_was, edges_were)
            raise u.amid(revised, ["what this call names of the split"])
        refresh_checks(graph, parent.id, stale_review=True)
        raise _half_issued(u, revised, landed, [c for c in split.issue if c in issued], moved, parent, {
            "the coverage no ASSIGN of it carries": _uncarried(parent, split, issued, covers),
            "the register": register is not None, "the drops": fresh})
    _write_the_splits_own(graph, storage, log_at, parent, split, {unmaps_key: unmapped_now, retires_key: retired_now},
                          fresh, register)
    unknown = cancel_the_dropped(graph, send, parent, drops)
    _the_review_after(graph, storage, parent.id, over, bool(issued or fresh or moved), before)
    _say_unknown(unknown, parent, drops)
    return split


def _say_unknown(unknown: list[Undecided], parent, drops: tuple) -> None:
    """A re-admission that stands, its dropped children's CANCELs not all known yet: raised as that."""
    if not unknown:
        return
    u = unknown[0]
    u.said, u.whole = ". ".join(x.said for x in unknown), True
    raise u.amid([f"{parent.id}'s split, whole, without {', '.join(map(str, drops))}"],
                  then="The split drops them already. One that `get_task` still shows neither CANCELLING nor settled: name "
                       "it in `drops` again, or `signal(task_id=<id>, signal=CANCEL)` — a CANCEL still with the engine gets no second")


def _uncarried(parent, split: Split, issued: dict, covers: dict) -> bool:
    """Does the act change coverage that no ASSIGN of its own carries?"""
    was, now = ({(m.criterion_name, str(m.child_id)) for m in t.criterion_mappings} for t in (parent, split.node))
    return (set(parent.risk_mappings) != set(split.node.risk_mappings)
            or bool((was ^ now) - {(c, k) for k in issued for c in covers.get(k, ())}))


def _write_the_splits_own(graph: Graph, storage, log_at, parent, split: Split, lifted: dict, drops: tuple,
                          register: Optional[Register]) -> None:
    """What of the split no child's ASSIGN carries: its coverage whole, its unmaps and retired checks (`lifted`, by the
    key each is recorded under) and drops, its register."""
    node = graph.get_task(parent.id)
    if ((set(node.criterion_mappings), set(node.risk_mappings))
            != (set(split.node.criterion_mappings), set(split.node.risk_mappings))):
        # a pair onto a child this act does not issue — standing unchanged, or settled — is the split's too (§2.4);
        # a risk node is the split's alone, written here and by no child's ASSIGN (§9.4, §11.5)
        graph.update_task(parent.id, criterion_mappings=tuple(split.node.criterion_mappings),
                          risk_mappings=split.node.risk_mappings)
    for under, rows in lifted.items():
        record_unmaps(storage, log_at(), parent, rows, under)
    record_drops(storage, log_at(), parent.id, drops)
    if register is not None:     # the split's register rides its admission (§9.2), and the battery has read it
        admit_register(graph, storage, log_at(), parent.id, register, AgentId(parent.assignee), validate=False)


def _half_issued(u: Undecided, revised: list, landed: list, issue: list, moved, parent, after: dict) -> Undecided:
    """An admission stopped among its ASSIGNs: what of it stands and what does not — `after`, by name, where the act
    writes it once they have landed."""
    return u.amid(revised + [f"{c}, issued" for c in landed] + [f"{parent.id}'s declared edges"] * bool(moved),
                  [c for c in issue if c not in landed and c != u.task_id]
                  + [f"what this act names of {what}" for what, named in after.items() if named],
                  "The same call with the same task ids makes what is missing and no second copy: a child that stands "
                  "as it is named is not issued again")


def cancel_the_dropped(graph: Graph, send, parent, drops: tuple) -> list[Undecided]:
    """The dropped children's CANCELs; those not known yet, the split standing without them all the same."""
    unknown = []
    for d in (d for d in drops if graph.get_state(TaskId(str(d))) != State.CANCELLING):
        try:
            send(SignalData(signal=Signal.CANCEL, task_id=TaskId(str(d)), source=parent.assignee,
                            reason=f"the re-decomposition of '{parent.id}' no longer contains this child (§11.5)"))
        except Undecided as u:
            unknown.append(u)
    return unknown


def _the_review_after(graph: Graph, storage, parent_id, over: dict, moved: bool, before: tuple) -> None:
    """The node's review as the admission leaves it: the draft's, where it was admitted over one — current while what it
    read stands as the draft said (`retire_if_moved`); else staled where the act moved what it read."""
    reviewed = "draft" in over
    if reviewed:
        took_the_drafts_review(storage, parent_id, over["draft"])
        graph.update_task(parent_id, verified=True)
    node = graph.get_task(parent_id)
    # …a re-admission that changes nothing — no child issued or dropped, the node's contract, coverage and register as
    # they were — leaves the plan the review read, and its verdict, standing (critic r15)
    refresh_checks(graph, parent_id, stale_review=reviewed or moved
                   or before != (set(node.criterion_mappings), node.register, node.spec))


def _take_back(storage, parent_id, log_was, edges_were: list) -> None:
    """The admission's record and its declared edges as they stood before an act none of whose children was issued."""
    storage.store_critique(admission_key(parent_id), log_was or "[]")
    now = storage.get_dep_edges()
    for e in (e for e in now if e not in edges_were):
        storage.remove_dep_edge(e)
    for e in (e for e in edges_were if e not in now):
        storage.add_dep_edge(e)


def _refuse_before_writing(graph: Graph, parent, children: list[tuple], reopen_refusal, drops: tuple,
                           register, declared: dict, contract=None, carried: tuple = ()) -> dict:
    """Every refusal the act holds, read before it writes anything; returns the deadlines it sets (§2.5). A standing
    child named unchanged is not issued, so what is read of a child being given out — its pinned procedure, its
    deadline still ahead — is not read of it (critic r15: a passed child named with its spent deadline refused the act);
    the edges the act declares into it are read all the same."""
    refuse_what_the_act_cannot_take(graph, parent, children, reopen_refusal or _settled, drops, register)
    changed = [c for c in children if not named_unchanged(graph, parent, c)]
    for cid, spec, *_ in changed:
        refuse_a_d_cycle(graph, cid, parent.id)
        if why := issuing_condition(parent, cid):
            raise ValueError(why)
        refuse_a_contract_that_pins_nothing(graph, cid, spec)
    moved = [c for c in children if c not in changed and str(c[0]) in declared]
    # …the node's own contract among them, where it is re-authored with the split: its edges are this act's too
    node = [(parent.id, contract)] if carried else []
    refuse_a_dep_cycle(graph, changed + moved + node, drops,
                       {**declared, **({str(parent.id): tuple(graph.declared_edges(parent.id)) + carried} if carried else {})},
                       parent.id)
    # …and a standing child whose edges alone move is in the act whose deadlines it orders (§2.7): re-issued where the
    # deadline the engine supplied it no longer fits, as any version whose packet field moves (`admit`)
    live = [c for c in moved if graph.get_state(TaskId(str(c[0]))) not in TERMINAL_STATES]
    return deadlines_the_act_sets(graph, parent, changed + live, declared)


def refuse_a_dep_cycle(graph: Graph, children: list[tuple], drops: tuple = (), declared: Optional[dict] = None,
                       parent_id=None) -> None:
    """CHECK-2's Dep clause over the WHOLE graph as the act will leave it (§9.5: "CHECK-2 holds of the whole graph"):
    every adopted edge, a named child's declared ones as the act declares them, a dropped child's gone. Read inside
    the parent's subtree alone, a re-issued child closing a cycle through another branch passed the battery and was
    refused at its ASSIGN mid-act (critic r11); read before the battery as a plain error, a ring among the authored
    children ended the authoring instead of reaching its repair loop."""
    named = {str(c[0]): reads_of(graph, declared or {}, c[0], c[1]) for c in children}
    out = {str(d) for d in drops}
    below: dict = {}
    for a, b in ({(str(e.from_id), str(e.to_id)) for e in graph.dep_edges(adopted=True)
                  if str(e.to_id) not in out and (e.discovered or str(e.to_id) not in named)}
                 | {(p, cid) for cid, ps in named.items() for p in ps}
                 # …and a parent's wait on its parts: a Dep closing a ring through it is a wait no order ends
                 | {(str(e.from_id), str(e.to_id)) for e in parent_waits(graph) if str(e.from_id) not in out}
                 | ({(cid, str(parent_id)) for cid in named if cid != str(parent_id)} if parent_id is not None else set())):
        below.setdefault(a, set()).add(b)

    def ring(x) -> str:
        """The shortest ring following the edges out of x back to x ("x → … → x"), or ""."""
        prev, todo = {}, sorted(below.get(x, ()))
        prev.update({y: x for y in todo})
        while todo:
            y = todo.pop(0)
            if y == x:
                path = [x]
                while (y := prev[y]) != x:
                    path.append(y)
                return " → ".join([x] + path[:0:-1] + [x]) if len(path) > 1 else f"{x} → {x}"
            for z in sorted(below.get(y, ())):
                if z not in prev:
                    prev[z] = y
                    todo.append(z)
        return ""
    if cyc := {x: r for x in sorted(named) if (r := ring(x))}:
        raise AdmissionRefused("; ".join(f"{x} would close a Dep cycle ({r})" for x, r in cyc.items())
                               + " (CHECK-2, §9.5): a consumer waits for its producer and a parent for its parts, so "
                                 "one edge on the ring is backwards",
                               tuple(f"CHECK-2: {x} would close a Dep cycle ({r}) — one edge on the ring is backwards"
                                     for x, r in cyc.items()))


def _settled(task_id) -> str:
    return f"{task_id} is settled"


def _issue(graph: Graph, send, parent, by_id: dict, order: tuple, covers: dict, defaults: dict,
           max_iterations, landed: list) -> None:
    """The admitted split's ASSIGNs, producers first (`Split.issue`), of the children `by_id` holds — a standing child
    named unchanged is not among them; each taken joins `landed`. Every refusal the gate holds was read before the act; one
    met here anyway is a defect of that reading, said aloud rather than left as a silent half-split."""
    for cid in (c for c in order if c in by_id):
        child_id, spec, assignee, *rest = by_id[cid]
        deadline = rest[0] if rest else None
        # …the child's own rework bound where the act names one (a merged child keeps its members'), else the act's;
        # a NEW child unnamed takes the project's, a standing one re-issued keeps its own (None = keep: an issuer's
        # raised forecast is not undone by a re-admission — critic)
        bound = ((rest[1] if len(rest) > 1 else None) or max_iterations
                 or (project_max_iterations(graph) if graph.get_task(TaskId(str(child_id))) is None else None))
        supplied = deadline is None and defaults.get(cid) is not None
        entry = send(SignalData(
            signal=Signal.ASSIGN, task_id=TaskId(str(child_id)), spec=spec, source=parent.assignee,
            assignee=assignee, parent_id=parent.id, deadline=defaults[cid] if supplied else deadline,
            deadline_supplied=supplied, covers=tuple(covers.get(cid, ())),
            # the rework bound is a term of the CONTRACT (§12.3), chosen by whoever issues the node
            **({"max_iterations": bound} if bound else {})))
        if entry is not None and entry.rejected:
            raise InvariantViolation(f"the admission of {parent.id}'s split passed its gate and its ASSIGN of {cid} "
                                     f"was refused — a refusal the admission did not read: {entry.error}")
        landed.append(cid)


def record_admission(storage, log_at: int, parent_id: TaskId, split: Split, over: dict = {}) -> None:
    """The admission is a logged act of its own (§11.5); a child enters a split only by one (`child_not_admitted`).
    `over`: the answered review it was admitted over (`Engine._over_its_review`), part of its record (§11.5: "flags and
    checks — is its admission")."""
    key = admission_key(parent_id)
    log_ = json.loads(storage.get_critique(key) or "[]")
    log_.append({"log_at": log_at, "children": [str(k.id) for k in split.children], "issued": list(split.issue),
                 "drops": [str(d) for d in split.drops],
                 "deps": {k: [[str(e.from_id), e.glue] for e in es] for k, es in split.declared.items()},
                 "mappings": [[m.criterion_name, str(m.child_id)] for m in split.node.criterion_mappings],
                 "risk_mappings": [[m.component, str(m.child_id)] for m in split.node.risk_mappings],
                 **over})
    storage.store_critique(key, json.dumps(log_))


def settled_unmapped(graph: Graph, parent, split: Split) -> list[dict]:
    """The settled parts this act leaves mapped to nothing under a criterion the node keeps, each as `unmapped` reads it.
    Such a part stays DONE and is consumed (§12.14, :1374), and its checks leave the node's procedure — the lift owed
    where its check resolves on no tree, and the 2026-10-04 escape where later work broke it: the same act to the engine,
    told apart only by the record its signer reads (Thm 11). A pair gone with its criterion is the contract's revision,
    `claim_drift`'s `dropped`; a live child left unmapped is CHECK-1b's orphan, refused by the battery."""
    names = {c.name for c in split.node.spec.criteria}
    return [unmapped(graph, graph.audit, parent, m)
            for m in sorted(set(parent.criterion_mappings) - set(split.node.criterion_mappings),
                            key=lambda m: (m.criterion_name, str(m.child_id)))
            if m.criterion_name in names and settled_positive(graph.get_task(m.child_id))]


def record_unmaps(storage, log_at: int, parent, rows: list[dict], under=unmaps_key) -> None:
    """Each unmap of a settled part — or check of one retired (`retires_key`) —, recorded with the act and signed by it:
    the split's decomposer, Del(parent) — the re-admission is his act (§11.5, :1121), waiting on nobody's consent; his
    lever is his signature at the seam (§10.2)."""
    if rows:
        key = under(parent.id)
        at = datetime.now().isoformat(sep=" ", timespec="seconds")
        storage.store_critique(key, json.dumps(json.loads(storage.get_critique(key) or "[]") + [
            {**r, "by": str(parent.assignee), "at": at, "log_at": log_at} for r in rows]))


def settled_retired(graph: Graph, parent, split: Split, retire: tuple) -> list[dict]:
    """Each (criterion, part, check, reason) this act retires: one pinned check of a settled part leaving the node's
    procedure under that criterion, the pair kept mapped and the part's other checks running (`validation.retired`) — read
    as `unmapped` reads the part's checks, the part's own spelling (`get_task`'s `probe_ids`) or the whole's. Refused,
    naming why, where the pair does not stand in the split as it will stand, the part is not settled, the check is not
    one it pins, or no reason is given: a check no longer run is read with its reason (Thm 11)."""
    mapped, rows = {(m.criterion_name, str(m.child_id)) for m in split.node.criterion_mappings}, []
    for name, cid, check, why in retire:
        at = f"`unmap` retiring {check} of {cid} under {name}"
        part = graph.get_task(TaskId(cid))
        if (name, cid) not in mapped:
            raise ValueError(f"{at}: the split of {parent.id} as it will stand does not map {cid} to {name} — a check is "
                             f"retired from a pair that stands")
        if part is None or not settled_positive(part):
            raise ValueError(f"{at}: {cid} is not settled ({part.state.name if part else 'not issued'}) — a part at work "
                             f"is held to every check of its own validation; only a settled part's check leaves its "
                             f"whole's re-run")
        pins = {c["check"]: c for c in unmapped(graph, graph.audit, parent, CriterionMapping(name, part.id))["checks"]}
        if (got := pins.get(f"{cid}/{check}") or pins.get(check)) is None:
            raise ValueError(f"{at}: {cid} pins no such check — its checks: "
                             f"{', '.join(sorted(k.removeprefix(f'{cid}/') for k in pins)) or 'none'}")
        if not str(why or "").strip():
            raise ValueError(f"{at}: no `reason` — a check no longer run is carried by every PASS over {parent.id} with "
                             f"why (Thm 11)")
        rows.append({"criterion": name, "part": cid, **got, "why": str(why).strip()})
    return rows


def record_drops(storage, log_at: int, parent_id: TaskId, drops: tuple) -> None:
    """The children this re-admission leaves out, recorded with the act (§11.5) — out of the plan from here (§12.6);
    their CANCELs follow, each settling at its own pace."""
    if drops:
        log_ = json.loads(storage.get_critique(drops_key(parent_id)) or "[]")
        log_ += [{"child": str(d), "log_at": log_at} for d in drops]
        storage.store_critique(drops_key(parent_id), json.dumps(log_))


def admit_register(graph: Graph, storage, log_at: int, task_id: TaskId, register: Register, agent: AgentId,
                   validate: bool = True, bar=lambda split: {}) -> Task:
    """The split's register admitted with it (§11.5) — by Del(t), while the node is issued, live and not closing
    (§12.7), no revision and no re-offer: the register is the split's attribute, not a packet field (§9.2). A new
    version is a re-admission — "the split … and its register — changes only by a re-admission, the battery running
    over the split as it will then stand" — so the battery reads it first (`validate`), a refusal its decomposer lifts
    himself. Each version is recorded with its author, time and place in the signal log (Thm 11)."""
    t = graph.get_task(task_id)
    if t is None:
        raise ValueError(f"task {task_id} not found")
    if str(agent) != str(t.assignee):
        raise ValueError(f"the register of {task_id}'s split is its decomposer's — {t.assignee}, its Del — to "
                         f"write, not {agent}'s (§9.2); its issuer's word on risks is the packet's pre-filled "
                         f"ACCEPTED_RISKS, a revision (§10.1)")
    if t.state in (State.IDLE, State.CANCELLING) or t.state in TERMINAL_STATES:
        raise ValueError(f"{task_id} is {t.state.name}: a split is admitted on a node issued, live and not closing "
                         f"(§11.5, §12.7)")
    if not graph.get_active_children(task_id):
        raise ValueError(f"{task_id} has no split: a leaf's register is vacuous (§9.2) — the register is admitted "
                         f"with the split it qualifies (`decompose(parent_id=<parent_id>, children=<children>, accepted_risks=<accepted_risks>)`); the executor's word on a "
                         f"leaf's risks is no register, and its issuer's is the packet's pre-fill")
    over = {}
    if validate:
        split = refuse_unless_syntactic(graph, t, [], {}, register)
        over = bar(split)
        record_admission(storage, log_at, t.id, split, over)
    before = (set(t.criterion_mappings), t.register, t.spec)
    t = graph.update_task(t.id, register=Register(tuple(register.items), tuple(register.components)))
    key = register_log_key(task_id)
    log_ = json.loads(storage.get_critique(key) or "[]")
    log_.append({"at": datetime.now().isoformat(timespec="seconds"), "by": str(agent), "log_at": log_at,
                 "items": [n.to_dict() for n in t.register.items], "components": list(t.register.components)})
    storage.store_critique(key, json.dumps(log_))
    if validate:
        _the_review_after(graph, storage, task_id, over, False, before)
        t = graph.get_task(task_id)
    return t
