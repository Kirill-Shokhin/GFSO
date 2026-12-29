"""Signal validation enforcement — L2 wrapper around L1 role rules."""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import replace
from datetime import datetime
from functools import lru_cache
from typing import Optional

from gfso.config import (caller_id, signed_by_the_person, FOR_THE_PERSON, PERSON, PERSONS_NAMES, SYSTEM, SYSTEMS_OWN, flag,
                         reserved_refusal)
from gfso.config import validate_internal as _validate_internal
from gfso.engine.verdicts import criterion_version, observations, refuted_versions


from gfso.core.types import (Signal, SignalData, Stage, State, CriticVerdict, DoneReason, TaskId,
                             TERMINAL_STATES, Verdict, passed, settled_positive)
from gfso.core.protocol.fsm import available_signals, not_admissible_here
from gfso.core.protocol.validation import Role, required_role
from gfso.core.protocol.invariants import (validate_fail_has_criteria, validate_reject_has_justification,
                                           fail_names_this_contract, verdict_word)
from gfso.core.handlers.structural import run_structural
from gfso.core.protocol.procedure import (EVERY_SETTLED, PAST_MEASUREMENT, PROBE_S, Settled, criteria_without_procedure,
                                          left_out, part_criteria, probe_id)
from gfso.core.handlers.constraint import _parse_numeric_bound
from gfso.core.graph import Graph
from gfso.core.graph.mutations import producers_of, review_current, version_deadline
from gfso.core.graph.review import HEARD_ON, SESSION_FIT, open_findings
from gfso.core.graph.model import (chosen_checker, PAUSE_KEY, hands_at, perform_key, performed_at, consented_version, is_its_executor, party_kind, signs_as, USERS_PLAN_KEY, USERS_PLAN_AT_KEY, admission_key, on_the_wall, project_now, coverage_at, coverage_history, standing_split, dep_scope, generation_of_task, non_leaf_ids, stamped_with,
                                   recorded_by_an_appointed_observer, logged_criteria, parent_waits, unmaps_key, retires_key, GENERATION)
from gfso.engine.unread import blocker as unread_blocker
from gfso.engine.audit import VERSION_INSTALLING, on_current_version, standing_block


class ValidationError(Exception):
    pass


class AdmissionRefused(ValueError):
    """A split the Syntactic level refuses at its admission (§11.5) — liftable by its decomposer alone, so a caller
    authoring the split (`auto_decompose`'s repair loop) reads `holes` as its problems instead of dying on them."""

    def __init__(self, message: str, holes: tuple[str, ...]):
        super().__init__(message)
        self.holes = holes


class Unread(RuntimeError):
    """A draft's review that has not spoken yet — it recorded nothing (a review already running, one that raised), or no
    verdict: the act waits, kept, and is read again later. Never a refusal: nothing the act's author did is wrong."""


class DraftUnreviewed(AdmissionRefused):
    """An act no current review of exactly what it leaves covers, or whose review stands unanswered — refused where its
    record is installed, its author's own act, lifted by his own acts (§11.5, §12.16); `node`, what it is an act on,
    `draft`, the act as kept (`Drafts.id`), `key`, what it leaves; `composed`, where it was made over its author's act held
    there, what the kept one now holds; `changed`, what this act changed of it, as its outcome is said."""

    def __init__(self, message: str, key: str, node: str, draft: str, composed: str = "", changed: str = ""):
        super().__init__(message, (message,))
        self.key, self.node, self.draft, self.composed, self.changed = key, str(node), draft, composed, changed


# THE SYNTACTIC LEVEL, whole: §9.5 lists CHECK-1, 1b, 2, 3, 4, 5, 6 at Level 0 and §11.5 states, in
# its own words, that "a decomposition that fails the Syntactic level is not admitted to execution".
# So the gate is the level, not a selection from it.
#
# Four of the seven used to gate and three did not: ACCEPTED_RISKS (4), risk nodes (5) and leaf
# delegation (6) were called "completeness documentation" and only surfaced. The observation behind
# that was real — gating the register bought fabricated entries and `edit_accepted_risks` churn — but
# it is an argument about what an agent does under a rule, not about whether the rule is the canon's,
# and §9.2 settles the object: "a decomposition without the register is incomplete by definition".
# A fabricated register is a q_T defect with a name and an owner; a silently ungated level is neither.
#
# CHECK-1c (anti-mock) is an engineering addition with no canon row, so it stays OUT of the gate: the
# gate is exactly the canon's level, in both directions.
#
# CHECK-3 is out of it too, by §11.5 and §12.10: a deadline crossing gates only the ADMISSION that sets the
# deadlines (`admission.deadlines_the_act_sets`); met afterwards — a revision, a re-issue — it is a
# flag routed to the consumer's issuer, who may re-ASSIGN or let it run. Gating it here refused the consumer's ACCEPT
# and the parent's PASS over deadlines the machine issuer itself wrote, with no move to lift it (sync audit, B-F1).
_EXEC_GATING_CHECKS = ("CHECK-1:", "CHECK-1b", "CHECK-2",
                       "CHECK-4", "CHECK-5", "CHECK-6")


def hole_kind(check_name: str) -> str:
    """What an unmet check does: `gate` — refuses the admission of a split that carries it (§11.5), and after admission
    is the decomposer's to repair, holding no issued work (§12.10); `flag` — a deadline crossing past the admission that
    set the deadlines, along Dep (CHECK-3) or along D (item (6)), for the issuer whose deadline it names to re-ASSIGN or
    let run (§11.5, §12.10); `advisory` — a check
    the canon puts on no level (the anti-mock CHECK-1c). One owner: the frontier's step and `list_holes` read it."""
    return ("gate" if check_name.startswith(_EXEC_GATING_CHECKS) else
            "flag" if check_name.startswith(("CHECK-3", "§4.5(6)")) else "advisory")


def l2_gate_on(graph: "Graph | None" = None) -> bool:
    """Is the Level-2 gate active? `GFSO_L2_GATE=0` opts out — the canon's EXPLORE branch (§9.9): the plan's causal
    verification is bought with contact instead of with c_check. Off is also the honest setting where no checker
    instrument exists at all (a pure-human graph). A project's own choice (`set_mode(l2_gate=)`) holds for it whatever
    the server's switch says: rows of one server differ in it. A plan file the system's planner wrote lands over the
    review it carries (`tools_llm._the_files_review`); one handed in whole is admitted by its go (`_admitted_by_its_go`)."""
    if graph is not None and (v := graph.setting("l2_gate")) is not None:
        return v == "1"
    return flag("GFSO_L2_GATE", True)


def _l2_undischarged(graph: Graph, node) -> Optional[list[str]]:
    """The Level-2 obligations of `node`'s plan that are not yet discharged — where "plan" is its
    decomposition, or, for a childless node, its claim to BE one unit of work (D(t)=∅ is a value of
    D, and the degenerate plan is checked by the same rule; see gfso.critic._critique_leaf).

    `[]` = discharged (a CURRENT review found no gap, or every gap it named carries a recorded
    dispute). `None` = there is NO current verdict at all — never run, staled by an edit, or the
    checker returned nothing readable (fail-CLOSED: "no verdict is never read as clean", the
    checker's own doctrine — §9.1 Level 2 / gfso.critic).

    What is gated is that the check HAPPENED and its findings were DISPOSITIONED — never that the
    checker is right. L2 is an LLM-review APPROXIMATION over the faithfulness axis (§9.9); the
    real Level-2 verdict belongs to contact (q_D). Two exits, and they are NOT symmetric — which is
    what two doors reported as "the obligations are frozen at first reading" (wave 26, 2026-09-06):
    RECORDING why the finding is wrong (`dispute_finding`) discharges it where it stands, while
    CHANGING the plan discharges none: a re-admission of the split leaves `None` here and a child's revision leaves its
    findings open (§12.10), so execution stays shut until a fresh review speaks. That is fail-closed and deliberate — a lowered criterion and an added coverage look
    alike until the checker reads them — but the doors used to promise discharge and deliver a
    re-run, and the refusals now say the two-step shape out loud."""
    if not review_current(graph, node):
        return None                                       # …no review current for THIS version of it
    raw = graph._storage.get_critique(node.id)
    # no/incomplete verdict — fail-closed, save its absence answered EXPLORE (`review.open_findings`)
    # THE NAME OF A FINDING HAS ONE AUTHOR (`core.graph.review.finding_keys`). It had three — this
    # gate, the verb that accepts a dispute, and the delta baseline — and they had to agree byte for
    # byte or a dispute would be refused as "not an open finding" while this gate held the node shut
    # on exactly that finding. Among the kinds named there: the obligations of the node's OWN goal
    # that none of its OWN criteria decides (FM-1.f) — the checker asks whether the CHILDREN carry
    # the parent, that one whether the parent carries the GOAL, and until 2026-08-21 no gate asked
    # it (measured: a regex engine signed off on two root criteria, neither requiring it to match
    # anything, with 21 hidden tests red).
    return open_findings(_decoded(raw) if raw else None)


def execution_admitted(graph: Graph, node) -> bool:
    """May this node's CHILDREN start? — the question every reading surface was answering itself.

    Three spellings existed. `review_decomposition` had it whole; `get_task` read only the Level-2
    findings and skipped the structural level and the gate flag; `get_review` wrote
    `t.verified and not open_findings`, and `not None` is true — so ⊥, the state the checker's own
    doctrine calls "no verdict is never read as clean", came back as ADMITTED.

    Probed 2026-09-07: a node reviewed by a checker whose reply was unreadable answers
    `execution_admitted: True` at both reading doors while the engine, in the same second, refuses
    its child's ACCEPT and explains exactly why. That is the false green on the Level-2 panel — the
    class this product catches for other people — on its own surface, and the surface it appears on
    is the one a person watches.

    Answered here because this is where the refusal is decided: the same three facts, in one place,
    so an affordance cannot come to disagree with the machine.
    """
    if node is None:
        return False
    return not l2_gate_on(graph) or _l2_undischarged(graph, node) == []


def _fail_extension_shrank(old_desc: str, new_desc: str) -> bool:
    """Did a revision LOOSEN this criterion — decidably, on the tier where that is decidable?

    "Adding coverage so that ⋀criteria(children) ⊨ cᵢ" and "lowering cᵢ to what the children already
    deliver" wear the same shape at a re-delivery; what tells them apart is whether cᵢ's fail-extension
    shrank (§1.3: a criterion forbids exactly by having one). In general that is L2 — but on the
    numeric-bound tier it is O(1) arithmetic (§9.6/CHECK-7), and this is that tier: same metric, same
    operator, a bound that now admits strictly more. Anything else returns False — the undecidable
    middle is routed to the checks, never guessed at here.
    """
    old, new = _parse_numeric_bound(old_desc), _parse_numeric_bound(new_desc)
    if not old or not new:
        return False
    (o_metric, o_op, o_val), (n_metric, n_op, n_val) = old, new
    if o_metric != n_metric or o_op != n_op:
        return False
    return n_val > o_val if o_op in ("<", "<=") else n_val < o_val


def version_of(task) -> tuple:
    """The packet version that stands on a node: (reopens, revisions) — what a re-ASSIGN, REOPEN or accepted
    challenge advances (Inv-1); `iteration` counts rounds inside a version, not versions."""
    return (task.reopens, task.revisions) if task is not None else (0, 0)


def session_fit(graph: Graph, task_id) -> Optional[dict]:
    """The decomposer's recorded count and judgement for a node (`Engine.record_session_fit`), or None. Only his: a
    count of equal FAILs is no measure of κ (§3.7), so a `refuted` key an earlier engine stored beside it reads as
    nothing."""
    raw = graph._storage.get_setting(f"{SESSION_FIT}{task_id}")
    try:
        return json.loads(raw) if raw else None
    except (ValueError, TypeError):
        return None


def fits_one_session(graph: Graph, task_id) -> bool:
    """Does one executor session carry this node's whole subtree — build it and check it directly (§3.7)?
    The judgement recorded on the node AND on every active node below it: a part that does not fit makes the
    whole not fit. No judgement is "does not fit", which leaves the seams where they always were."""
    if not (session_fit(graph, task_id) or {}).get("fits"):
        return False
    return all(fits_one_session(graph, c.id) for c in graph.get_active_children(task_id))


def last_admission(graph: Graph, node_id) -> dict:
    """The record of the admission a node's split stands by (`admission.record_admission`), or {}."""
    return (_decoded(graph._storage.get_critique(admission_key(node_id)) or "[]") or [{}])[-1]


@lru_cache(maxsize=512)
def _decoded(record: str):
    """A split's stored record — its admissions, its review — decoded once per its text, for reading only: decoded at
    each child the gate asks, a log of 640 KB was read again for every part of the split — 0.3 s of a page's one read of
    900 nodes (measured 2026-12-05)."""
    return json.loads(record)


def admitted_over_its_review(graph: Graph, task) -> bool:
    """Does this child stand in a split admitted over its draft's answered review (`admission.record_admission`)? After
    such an admission nothing is held (§12.10); a split changed since by an act that met no bar — one admitted before the
    rule, or with the gate off — is read by the ACCEPT-side hold."""
    parent = graph.get_parent(task.id) if task is not None else None
    return parent is not None and bool(last_admission(graph, parent.id).get("reviewed"))


def left_its_review(storage, parent_id, child) -> None:
    """`child` left `parent_id`'s split by a settled cancellation — an act at no bar, the issuer's CANCEL admitted from
    every state (§12.4) — so the admission the split stands by no longer covers it over its review
    (`admitted_over_its_review`): its parts are held until the review runs again over what is left."""
    key = admission_key(parent_id)
    log_ = json.loads(storage.get_critique(key) or "[]")
    if log_ and log_[-1].pop("reviewed", None) is not None:
        log_[-1]["left_its_review"] = str(child)
        storage.store_critique(key, json.dumps(log_))


def within_a_scope(graph: Graph, task) -> bool:
    """Is this node inside one executor session's scope — below the top of the scope it lies in (`scope_top`), every
    node of which is the top's executor's? Then it is that executor's internal work (§10.3, below κ): the scope's one
    validation at its top carries it. A scope broken — a member handed to another executor or performed otherwise than its
    top (`performed_alike`), a Dep leaving and
    re-entering — starts its nodes as their own (`workspaces.session_scope`), and each is validated on its own: read
    off its parent's fit alone, a delivered member waited for a validation nobody would start (tn7a14284, 2026-10-20)."""
    top = scope_top(graph, task)
    return (top is not None and str(top.id) != str(task.id)
            and all(performed_alike(graph, m, top) for m in scope_members(graph, top)))


def performed_alike(graph: Graph, a, b) -> bool:
    """Would one session work both nodes — one Del, by the consent of each the same performer, and both where the one rule of
    where work runs puts them (`executions.placed`, handed down: `Graph.places`), whatever either record says? One consented
    to by nobody yet names no other performer: the session waits for its consent. Compared by Del alone, a part consented to
    for a container was run and validated on this host with its whole, and one kept in chat in the container."""
    x, y = performed_at(graph, a), performed_at(graph, b)
    return str(a.assignee) == str(b.assignee) and (x is None or y is None or x.get("hands") == y.get("hands")) and (
        graph.places is None or graph.places.one_place(a, b))


def scope_top(graph: Graph, task, edges: "list | None" = None):
    """The top of the one-session scope `task` lies in — the highest node above it, through nodes of the same
    Del performed alike (`performed_alike`), whose whole subtree one session of that executor carries and no declared Dep leaves and re-enters — or None
    where `task` is in no such scope of more than one node. Within κ — what one executor session realizes and checks
    (§3.7) — the executor absorbs the structure and presents one result (§10.3); a Del change is a seam and ends the
    walk. A session starts whole, so over a subtree a Dep leaves and re-enters (a member feeding a producer another
    member waits on) it would wait on itself: its nodes start as their own. `edges`: E_Dep, when asked of many."""
    up = [task]
    while ((p := graph.get_parent(up[-1].id)) is not None and performed_alike(graph, p, up[-1])
           and fits_one_session(graph, p.id)):
        up.append(p)
    return next((t for t in reversed(up) if graph.get_active_children(t.id) and fits_one_session(graph, t.id)
                 and _closed_under_dep(graph, t, graph.dep_edges(adopted=True) if edges is None else edges)), None)


def _closed_under_dep(graph: Graph, top, edges: list) -> bool:
    """Does no Dep path out of `top`'s subtree come back into it?"""
    inside = {str(m.id) for m in scope_members(graph, top)}
    below: dict = {}
    for e in edges:
        below.setdefault(str(e.from_id), set()).add(str(e.to_id))
    todo = [y for x in inside for y in below.get(x, ()) if y not in inside]
    seen = set(todo)
    while todo:
        for z in below.get(todo.pop(), ()):
            if z in inside:
                return False
            if z not in seen:
                seen.add(z)
                todo.append(z)
    return True


def scope_members(graph: Graph, top) -> list:
    """The scope's nodes top-down: its top and every active node below it."""
    return [top] + [m for c in graph.get_active_children(top.id) for m in scope_members(graph, c)]


def footing(graph: Graph, task) -> list:
    """What this node's result is built from: every part below it (its result is its subtree's artifact) and
    every producer it consumes (its criteria read that output, Ch. 2's Dep)."""
    return ([m for m in scope_members(graph, task) if str(m.id) != str(task.id)]
            + [p for e in graph.dep_edges(adopted=True) if str(e.to_id) == str(task.id)
               if (p := graph.get_task(TaskId(e.from_id))) is not None])


def landing_key(task_id) -> str:
    """Where its issuer's choices of what a node's validation runs are recorded (`Engine.set_runs`), the latest speaking."""
    return f"runs:{task_id}"


def landing_on(graph: Graph, task) -> Optional[str]:
    """The criterion a landing's settled neighbours are read under — its contract's first: a FAIL names criteria of the
    contract (Inv-3), and the entry says which node's check is red — or None for a node that is no landing."""
    made = json.loads(graph.setting(landing_key(task.id)) or "[]")
    return task.spec.criteria[0].name if made and made[-1]["runs"] == EVERY_SETTLED and task.spec.criteria else None


def parts_procedure(graph: Graph, task, audit) -> dict:
    """{criterion: the pinned procedure of others it rests on} — what a validation of `task` runs over its delivered
    result besides its own procedure (`accounting.unrun_parts`): its settled parts' (`_mapped_procedure`), and for a
    landing (`landing_on`) every settled node's (`landing_procedure`)."""
    out = _mapped_procedure(graph, task, audit)
    if (on := landing_on(graph, task)) and (settled := landing_procedure(graph, task, audit, procedure_with(task, out))):
        out[on] = out.get(on, ()) + settled
    return out


def landing_procedure(graph: Graph, task, audit, own=()) -> tuple:
    """The command checks of every settled node of `task`'s plan, each criterion named `<node>/<criterion>` — what a
    landing's validation runs again on the tree that becomes main. A landing consumes main, and a defect that arose in
    an accepted behaviour because the world moved is read in its consumer's own phases (§8.6, after): seven tests went
    red on main in one day, each landed piece having passed its own checks and nothing having run its neighbours'.

    Read when the validation begins, never listed at authoring: a list misses what settled since, the batch's own pieces
    first. Undelivered directions do not stop the walk, an abandoned branch is out with all under it, a check in words is
    no command. A command left out — retired, its part mapped to nothing, the record of a past measurement — is said by
    node and check (`procedure.left_out`), never dropped. `own`: what this validation runs already. One command over one
    set of inputs carries one bound, the longest any node states or `own`'s, so it runs once (`observe.run_checks`) and
    every node pinning it reads that run."""
    top, key = task, lambda p: (p.command.strip(), p.inputs)
    while (up := graph.get_parent(top.id)) is not None:
        top = up
    kept, out, bound = [], [], {}
    for node, crits, past, off in _settled_under(graph, audit, top):
        for c in crits if node != str(task.id) else ():
            why = {p: past or off.get(probe_id(c.name, p)) or (
                "is left out, the record of a past measurement" if p.command.startswith(PAST_MEASUREMENT) else "")
                for p in c.check if p.command.strip()}
            out += [left_out(node, c.name, p, w) for p, w in why.items() if w]
            if run := tuple(p for p, w in why.items() if not w):
                kept.append(Settled(c.name, c.description, check=run, node=c.node))
    for p in (p for c in kept for p in c.check):
        bound[key(p)] = max(bound.get(key(p), 0), p.bound_s or PROBE_S)
    bound |= {key(p): p.bound_s or PROBE_S for c in own for p in c.check or ()}
    return tuple(replace(c, check=tuple(p if (p.bound_s or PROBE_S) == bound[key(p)] else replace(p, bound_s=bound[key(p)])
                                        for p in c.check)) for c in kept) + tuple(out)


def _settled_under(graph: Graph, audit, t, past: str = "", off: Optional[dict] = None):
    """(node, its criteria as `part_criteria` names them, why the plan moved past it or "", {check: why it is retired})
    for each settled node at or under `t` of the active plan. Past: a settled part mapped to no criterion of its whole —
    its checks left that whole's procedure (§12.14), so no landing brings them back; one under it stands by its own
    mapping. Retired: a check its whole's decomposer took off under every criterion the part is mapped to (`retired`), by
    its id as seen from here — a nested part's carries its path, one node shorter at each step down."""
    off = off or {}
    if settled_positive(t):
        yield str(t.id), part_criteria(t.id, t.spec.criteria), past, off
    gone, names = retired(graph, audit, t), {c.name for c in t.spec.criteria}
    for k in graph.get_active_children(t.id):
        on = [gone.get((m.criterion_name, str(k.id)), {}) for m in t.criterion_mappings
              if m.child_id == k.id and m.criterion_name in names]
        ids = {**off, **{i: f"is left out, retired by {r['by']} ({r['why']})" for i, r in (on[0] if on else {}).items()
                         if all(i in g for g in on)}}
        yield from _settled_under(graph, audit, k, "" if on else f"is left out, {k.id} being mapped to no criterion of {t.id}",
                                  {**ids, **{i.removeprefix(f"{k.id}/"): w for i, w in ids.items()}})


def _mapped_procedure(graph: Graph, task, audit) -> dict:
    """{criterion of the whole: the pinned procedure of each part mapped to it (`part_criteria`)}.

    Only the parts already DONE: a part still in VALIDATING is validated in the same run as its whole — a scope's
    one validation lays parts and whole over one artifact — and runs its procedure there under its own name; one
    DONE was settled before this validation began, on its own earlier delivery, whoever settled it (an internal
    part's self-check, or a clock that validated nothing, is the more reason). Direct parts only: a part that is
    itself a whole had its own parts' procedures demanded at its own validation, over the artifact as it stood
    then — and so, as a DONE part's procedure, its own DONE parts' too: a part's procedure here is the whole of what
    its validation ran (`settled_procedure`), so a rewrite at any depth below is read on this delivery (critic r1,
    2026-10-04: root → mid → leaf, a rewritten leaf closed the root DONE when only mid's probes were demanded)."""
    done = {str(c.id): c for c in graph.get_active_children(task.id) if settled_positive(c)}
    gone, out = retired(graph, audit, task), {}
    for name in dict.fromkeys(m.criterion_name for m in task.criterion_mappings):
        kids = dict.fromkeys(str(m.child_id) for m in task.criterion_mappings
                             if m.criterion_name == name and str(m.child_id) in done)
        if crits := tuple(c for k in kids for c in without(part_criteria(k, settled_procedure(graph, done[k], audit)),
                                                           gone.get((name, k), {}))):
            out[name] = crits
    return out


def without(crits: tuple, ids) -> tuple:
    """`crits` less the probes `ids` names — a part's checks its whole's decomposer retired (`retired`); a criterion
    left pinning nothing leaves with them, as `part_criteria` keeps none."""
    kept = (replace(c, check=tuple(p for p in c.check if probe_id(c.name, p) not in ids)) for c in crits)
    return tuple(c for c in kept if any(p.pins for p in c.check)) if ids else crits


def retired(graph: Graph, audit, t) -> dict:
    """{(criterion, part): {check: the act}} — each settled part's single check a re-admission of `t`'s split retired
    from its procedure (`admission.settled_retired`), standing while the pair stays mapped and the settlement it was made
    over stands: the part reopened and settled again, every one of its checks runs again."""
    pairs, out = {(m.criterion_name, str(m.child_id)) for m in t.criterion_mappings}, {}
    for r in json.loads(graph._storage.get_critique(retires_key(t.id)) or "[]"):
        part = graph.get_task(TaskId(r["part"]))
        if ((r["criterion"], r["part"]) in pairs and part is not None and settled_positive(part)
                and (audit is None or audit.last_at(part.id, new_state=State.DONE) < r["log_at"])):
            out.setdefault((r["criterion"], r["part"]), {})[r["check"]] = r
    return out


def checks_no_longer_run(graph: Graph, audit, task) -> list[dict]:
    """Each settled part's check a re-admission left mapped to nothing, or retired alone, at `task` or anywhere below
    it: what its PASS, and every PASS over it, no longer ran (Thm 11) — {node, criterion, check, command, expect, inputs,
    decided_by, at, why, source, says} (`unmapped_checks`, `retired_checks`), signed by its decomposer, with the part's
    last re-run."""
    return [r for t in graph.subtree(task.id) for r in unmapped_checks(graph, audit, t) + retired_checks(graph, audit, t)]


#: a settled part's last re-run on its whole's delivery, as an unmap's row says it
RERUN_HELD, RERUN_FAILING, RERUN_UNKNOWN, RERUN_NEVER = "held", "failing", "unknown", "never re-run"


def unmapped(graph: Graph, audit, parent, m) -> dict:
    """What leaving the settled part `m.child_id` mapped to nothing takes off `parent`'s procedure under `m.criterion_name`:
    its checks as `parts_procedure` demands them. The act alone — its re-run is read when the row is read
    (`last_rerun`), for the delivery in hand then; its signature is the admission's (`admission.record_unmaps`)."""
    part = graph.get_task(m.child_id)
    return {"criterion": m.criterion_name, "part": str(part.id),
            "checks": [{"check": probe_id(c.name, p), "command": p.command, "expect": p.expect,
                        "inputs": sorted(k for k, _ in p.inputs), **({"procedure": p.procedure} if p.procedure else {})}
                       for c in part_criteria(part.id, settled_procedure(graph, part, audit)) for p in c.check or ()]}


def _standing_unmaps(graph: Graph, t) -> dict:
    """{(criterion, part): the latest unmap act of the pair} for the pairs of `t` still unmapped (`admission.record_unmaps`)."""
    standing = {(m.criterion_name, str(m.child_id)) for m in t.criterion_mappings}
    last = {(r["criterion"], r["part"]): r for r in json.loads(graph._storage.get_critique(unmaps_key(t.id)) or "[]")}
    return {k: r for k, r in last.items() if k not in standing}


def _read_of(rec: dict, part_id: str, ids: list) -> Optional[str]:
    """What one verdict record read of the part's checks `ids`, as its own accounting did over that round's inputs
    directories (`parts_read`): `failing` where any was shown not holding under whatever criterion, `held` where every
    one held, None where it read them neither way. A record from before the reading was kept says `failing` where it
    named the part not shown holding, else `unknown` — it may have run them; nothing says how."""
    if "parts_read" not in rec:
        return RERUN_FAILING if any(part_id in ks for ks in (rec.get("parts_not_shown_holding") or {}).values()) \
            else RERUN_UNKNOWN
    read = {rec["parts_read"].get(i) for i in ids}
    return RERUN_FAILING if RERUN_FAILING in read else RERUN_HELD if ids and read == {RERUN_HELD} else None


def last_rerun(graph: Graph, audit, t, part_id: str, ids: list) -> dict:
    """{rerun, rerun_on_this_delivery, rerun_record}: how `t`'s verdict records (`observations` — every party's, every
    round) read the part's checks `ids`, and the record that reading is taken from, with its stamp.

    On the delivery in hand first: among the decided records that stand for it (`record_stands`, a voided one out) —
    whoever made them, in whatever order they landed — a run showing the part failing wins over one showing it held (a
    contradiction errs toward the FAIL, as `part_credit` does), and either is said «on this delivery». Else the newest
    record that read them at all, of an earlier delivery: «last re-run … not re-run on this delivery». None: `never
    re-run`. Read when the row is read, never frozen at the unmap, and never off the verdict of record alone: each
    stale row the earlier readings left (critics over b1db1bb, a7b9480, a27426f)."""
    now = json.loads(graph._storage.get_exec_verdict(t.id) or "{}")
    stands = lambda rec: (verdict_word(rec.get("verdict")) is not None and record_stands(graph, audit, t, rec)
                          and not (rec.get("ts") == now.get("ts") and verdict_word(now.get("verdict")) is None))
    read = [(rec, got) for rec in reversed(observations(graph._storage, t.id)) if (got := _read_of(rec, part_id, ids))]
    here = [x for x in read if stands(x[0])]
    pick = next((x for want in (RERUN_FAILING, RERUN_HELD, RERUN_UNKNOWN) for x in here if x[1] == want), None)
    rec, got = pick or (read[0] if read else ({}, RERUN_NEVER))
    return {"rerun": got, "rerun_on_this_delivery": pick is not None,
            "rerun_record": {"verdict": str(rec.get("verdict")), "validator": rec.get("validator"), "ts": rec.get("ts"),
                             "log_at": rec.get("log_at"), **{k: rec.get(k, 0) for k in GENERATION}} if rec else None}


def _rerun_says(r: dict, act: str = "unmapped") -> str:
    if r["rerun"] == RERUN_NEVER:
        return ", its check never re-run on the whole's delivery"
    if r["rerun"] == RERUN_UNKNOWN:
        rec = r.get("rerun_record")
        return (", its last re-run unknown (the record predates the reading)"
                + (", on this delivery" if r["rerun_on_this_delivery"] else ", not re-run on this delivery")
                + (f"; the whole's last record: {rec['verdict']} of {rec['ts']} (iteration {rec['iteration']})" if rec else ""))
    if r["rerun_on_this_delivery"]:
        return f" — {act} while failing on this delivery" if r["rerun"] == RERUN_FAILING else ", its check holding on this delivery"
    rec = r["rerun_record"]
    return (f"; last re-run: {r['rerun']} on the whole's delivery of {rec['ts']} (iteration {rec['iteration']}), "
            f"not re-run on this delivery")


def unmapped_checks(graph: Graph, audit, t) -> list[dict]:
    """The checks of the settled parts a re-admission of `t`'s split left mapped to nothing (`admission.record_unmaps`),
    one row each while the pair stays unmapped — mapped again, the check runs again. The latest act per pair speaks, with
    the part's last re-run as the records read now (`last_rerun`)."""
    out = []
    for (name, part), r in _standing_unmaps(graph, t).items():
        rerun = last_rerun(graph, audit, t, part, [c["check"] for c in r["checks"]])
        out += [{"node": str(t.id), "criterion": name, **c, "decided_by": r["by"], "at": r["at"],
                 "why": "re-decomposition: the part maps to no criterion of the split", "source": "unmap", "part": part,
                 **rerun, "says": (f"this settled part's check no longer runs under the criterion {name!r} of {t.id}: its "
                                   f"decomposer {r['by']} left {part} mapped to nothing" + _rerun_says(rerun))}
                for c in r["checks"]]
    return out


def retired_checks(graph: Graph, audit, t) -> list[dict]:
    """The settled parts' single checks a re-admission of `t`'s split retired (`retired`), one row each as
    `unmapped_checks` says an unmap's: the part stays mapped and its other checks run, this one with its reason."""
    out = []
    for (name, part), acts in retired(graph, audit, t).items():
        for check, r in acts.items():
            rerun = last_rerun(graph, audit, t, part, [check])
            out.append({"node": str(t.id), "criterion": name, "part": part, "decided_by": r["by"], "at": r["at"],
                        "source": "retire", **{k: r[k] for k in ("check", "command", "expect", "inputs", "why")},
                        **({"procedure": r["procedure"]} if r.get("procedure") else {}), **rerun,
                        "says": (f"this settled part's check no longer runs under the criterion {name!r} of {t.id}: its "
                                 f"decomposer {r['by']} retired it, {part} staying mapped and its other checks running — "
                                 f"{r['why']}" + _rerun_says(rerun, "retired"))})
    return out


def settled_procedure(graph: Graph, task, audit) -> tuple:
    """Every criterion whose pinned probes a validation of `task` runs over its delivery: its own, then its DONE
    parts' (`_mapped_procedure`) — what a whole above it demands again of it; what a landing ran of its neighbours' is
    no procedure of its own."""
    return procedure_with(task, _mapped_procedure(graph, task, audit))


def procedure_with(task, parts: dict) -> tuple:
    """`task`'s own criteria, then the parts' procedure `parts` names — the node's standing (`settled_procedure`), or
    the one a run ran (`ValidationClaim.parts`)."""
    return tuple(task.spec.criteria) + tuple(c for cs in parts.values() for c in cs)


def delivered_since(audit, task, log_at) -> bool:
    """Was `task` delivered at or after the log's place `log_at` — where a run began, or a record was made?"""
    return (audit is not None and task is not None and isinstance(log_at, int)
            and audit.last_at(task.id, signal=Signal.DELIVER) >= log_at)


def of_this_delivery(audit, task, rec: Optional[dict]) -> bool:
    """Is `rec` about the delivery of `task` that stands now: of its generation, and placed in the log after its DELIVER
    — or, before it, a check of the very tree it handed in (`Engine.validating_before_delivery`)? The generation moves at
    the FAIL: read off it alone, a run begun in rework answered the delivery made while it ran (2026-12-03)."""
    return stamped_with(rec, generation_of_task(task)) and (
        not delivered_since(audit, task, rec.get("log_at"))
        or bool(rec.get("tree")) and rec.get("tree") == delivered_tree(audit, task))


def awaits_its_verdict(audit, task) -> bool:
    """Has `task`'s version in force a delivery no FAIL has answered — awaiting its verdict, or accepted, where a check is
    post-hoc? Else its next DELIVER is what a validation would read. None where the node's wait for a verdict is over with
    none given: its issuer's decision (ESCALATED), its closing (CANCELLING) or closed (ABANDONED). A log holding no DELIVER at all answers nothing: the
    delivery is then the caller's to name (`validate_result`'s `deliverable`)."""
    if task.state in (State.ESCALATED, State.CANCELLING, State.ABANDONED):
        return False
    last = next((e.signal for e in reversed(on_current_version(audit.get_entries(task.id)))
                 if e.signal in (Signal.DELIVER, Signal.FAIL)), None)
    return last == Signal.DELIVER or last_delivery(audit, task) is None


def record_stands(graph: Graph, audit, task, rec: Optional[dict]) -> bool:
    """Does this verdict record stand for the delivery that stands now — THE one question every reader of a
    record asks before deciding on it: the PASS gate, the observation a signature reads, the frontier, reuse.

    Two conditions. It was made on this delivery (`of_this_delivery`). And nothing in the node's footing was
    delivered again or FAILed since it was made: then it is a verdict on a result that no longer stands. Read
    at the surfaces and not at the gate, a SEMI holder's hand PASS on a whole signed over a part's rework that
    broke it (critic, 2026-09-28). "Since" is the log's order (`log_at`, the log's length when the record was
    made), never the clock's: two stamps inside one tick tie. A record a host wrote with only its time is read by
    it, a tie counting as after. With neither, or no log to read, it cannot be dated, and it is read the way that
    cannot turn into a false acceptance: a FAIL stands — it refuses, and an appointed observer's refutation kept on a
    ledger older than the dating must still bind — and a PASS does not, costing only a validation."""
    if not rec or task is None or not of_this_delivery(audit, task, rec):
        return False
    under = footing(graph, task)
    if not under:
        return True
    if_undated = str(rec.get("verdict")) == Verdict.FAIL
    if audit is None:
        return if_undated
    if isinstance(rec.get("log_at"), int):
        return not any(audit.last_at(m.id, signal=s) >= rec["log_at"]
                       for m in under for s in (Signal.DELIVER, Signal.FAIL))
    try:
        at = datetime.fromisoformat(str(rec.get("ts") or ""))
    except ValueError:
        return if_undated
    return not any(a.signal in (Signal.DELIVER, Signal.FAIL) and not a.rejected and a.timestamp >= at
                   for m in under for a in audit.get_entries(m.id))


def stands_as_pass(graph: Graph, audit, task, rec: Optional[dict]) -> bool:
    """A PASS record that stands for the delivery that stands now (`record_stands`)."""
    return bool(rec) and rec.get("verdict") == Verdict.PASS and record_stands(graph, audit, task, rec)


def split_after(graph: Graph, task) -> list[str]:
    """The parts whose results this node's split waits on, as its decomposer named them (`record_session_fit`), or []."""
    return [str(p) for p in ((session_fit(graph, task.id) or {}).get("after") or {}).get("producers") or ()]


def split_waits_on(graph: Graph, task) -> list[str]:
    """The named parts (`split_after`) whose results do not stand yet: until none is left the split is not definable
    — the information determining it is not obtainable (FM-6, §8.6) — so nobody is asked to make it. Read through the
    node's Dep producers as they stand NOW: a named part a repair replaced, dropped or cancelled (no producer of this
    node any more, or abandoned) is no ground left to wait on — waited on, the split was asked of nobody and the node
    sat to its bound (critic: a reshape replacing the parser left the checker OFFERED for good)."""
    now = {str(e.from_id) for e in graph.dep_edges(adopted=True) if str(e.to_id) == str(task.id)}
    return [p for p in split_after(graph, task) if p in now and (t := graph.get_task(TaskId(p))) is not None
            and not settled_positive(t) and t.state != State.ABANDONED]


def deferral_refused(graph: Graph, task_id, after: dict) -> Optional[str]:
    """Why a split may not wait on `after` ({producers, why}), or None. A deferral is FM-6's remedy only where it names
    the work whose result makes the split definable (§8.6): each producer a Dep producer of the node (its criteria
    reference that result, §2.7) and a part of the same split, at least one of them not yet settled — so every further
    deferral waits on work delivered and validated first, and a chain of them cannot grow by splitting alone; a named
    producer already accepted is contact in hand, read by the round with the rest (a repair adding a second producer
    to a standing deferral must not cancel it, critic). A count of links would be no finiteness device (Φ3): the root's
    deadline bounds the chain in time. The lift is the decomposer's own: name such a producer, or split now
    (§12.16 (ii))."""
    named, why = [str(p) for p in after.get("producers") or ()], str(after.get("why") or "").strip()
    parent, into = graph.get_parent(TaskId(task_id)), {str(e.from_id) for e in graph.dep_edges(adopted=True)
                                                        if str(e.to_id) == str(task_id)}
    bad = [p for p in named if p not in into or (t := graph.get_task(TaskId(p))) is None
           or parent is None or graph.get_parent(t.id) is None or str(graph.get_parent(t.id).id) != str(parent.id)
           or t.state == State.ABANDONED]
    open_ = [p for p in named if p not in bad and graph.get_task(TaskId(p)).state != State.DONE]
    if named and why and not bad and open_:
        return None
    return (f"{task_id}'s split may wait only on parts of the same split it consumes (Dep producers of it), at least one"
            f" not in yet, with the reason the split needs them (FM-6's remedy, §8.6) — "
            + (f"{', '.join(bad)} is not such a part" if bad else "it names " + (
                "no reason" if named and not why else "only parts already in" if named else "no part"))
            + f". Name such a producer, or split {task_id} now")


def split_owed(graph: Graph, task) -> Optional[dict]:
    """Why this CHILDLESS node's work is not a leaf's because its plan's author estimated it larger than one session of
    its executor — or None. A node above κ, one executor session (§3.7), is not a leaf (§3.7), and its split is owed:
    authored by its executor as part of performing it (§11.5, deferred decomposition). So the refusal falls on HIS
    act — the DELIVER — whose lift, his own split, is his own move (§12.16 (ii)); on the issuer's PASS only where he
    is the executor too. Refusing the issuer's PASS at a seam would leave its lift with the counterparty.

    Only where a role's holding answers it (`under_a_role`): elsewhere the system makes no split move for a registered
    executor, which has no tool to split with, so the refusal would have no lift at all (§12.16 (ii)) — a node estimated
    too big then parked with nobody's move, where it had been delivered and validated (critic, 2026-09-28)."""
    fit = session_fit(graph, task.id) if task is not None else None
    if (not fit or fit.get("fits") is not False or graph.get_active_children(task.id)
            or not under_a_role(graph, task)):
        return None
    after, waits = fit.get("after") or {}, split_waits_on(graph, task)
    return {"kind": "split_owed", "fails": [],
            "why": ((f"its plan's author deferred its split until {', '.join(split_after(graph, task))} deliver"
                     f" ({after.get('why', '')}) — a split fixed before the information determining it is obtainable is "
                     f"a guess (FM-6, §8.6), so it is made once that result stands; its parts are what get delivered "
                     f"and validated") if after else
                    "its plan's author estimated it larger than one session of its executor"
                    + (f" ({fit.get('volume')})" if fit.get("volume") else "")
                    + " — a node above κ, one executor session (§3.7), is not a leaf (§3.7), and its split is owed "
                      "(§11.5, deferred decomposition): its parts are what get delivered and validated"),
            "opens_with": ((f"nothing yet — once {', '.join(waits)} {'is' if len(waits) == 1 else 'are'} accepted, "
                            if waits else "")
                           + f"its executor splits it — `auto_decompose(root_id='{task.id}')`, or `decompose` "
                           f"on it — and the parts carry its criteria")}


def observed_here(graph: Graph, task) -> bool:
    """Does the instrument observe this delivery? Where a seam's validation stands: a public node (a result
    crossing into another scope, §10.3), and the top of every scope one executor session carries — a node
    whose parent's subtree is not one session's work, internal or not, since past κ the executor's own check
    is no longer a direct contact-check (§3.7). Inside a scope, no: the scope's validation at its top runs
    every criterion inside it, and a validation per piece bought only a wait for each (a 2.6-minute task
    took 39 to 70). `GFSO_VALIDATE_INTERNAL=1` observes every delivery, for measurement. Elsewhere its issuer
    may have chosen the validator (`validator_chosen`). Outside every mode scope it reads as with no scope: what the
    stream asks is taken there, and only a choice starts by itself (`observes_by_itself`)."""
    return owed_observer(graph, task) is not None or validator_chosen(graph, task)


def observes_by_itself(graph: Graph, task) -> bool:
    """Does the instrument observe this delivery without being asked — the dispatcher's validation, the checker read
    "validator"? Where its issuer chose the validator (`validator_chosen`), under a mode or none: the choice is the
    asking, and it is this node's alone. Else where `observed_here`, except outside every mode scope of a project with
    no mode of its own (`outside_the_scopes`): what can be asked there stays askable, and nothing of the scope's starts."""
    return validator_chosen(graph, task) or not outside_the_scopes(graph, task) and observed_here(graph, task)


#: why the validator checks a seam the person issues where it is his checker, in his words
HIS_WORD_ON_THE_SEAM = ("a seam the person issued whose check is the project's validator's — his appointment, or the "
                        "default between him and his own agent in his chat — so before its result is brought to him the "
                        "validator checks it against every criterion, his words' included (the author, 2026-11-20: «на "
                        "шве … должен стоять обязательный … и не даст сказать готово»; 2026-11-23: «издатель назначает "
                        "валидатора и точка»)")
#: the lift where no validator is registered to observe his seams (`Engine.staffs_his_seam`)
STAFF_HIS_SEAMS = ("registering the project's validator makes it observe each delivery by itself — "
                   "`register_agent(agent_id=<project>-val, kind=llm-validator, workdir=<the repository>)`")


def chat_seam(graph: Graph, task) -> bool:
    """Is `task` the seam between the person and his own agent working in his chat — the top of the `in_chat` mode it
    lies under (`held_in_chat`: his root under solo/semi, a scope's top), issued by a name of his?"""
    return (task is not None and held_in_chat(graph, task) and str(scope_at(graph, task)[1].id) == str(task.id)
            and str(graph.issuer_of(task.id) or "") in PERSONS_NAMES)


def his_check(graph: Graph, task) -> Optional[str]:
    """Who checks a node the person issues — "validator", "self", himself, or the party he named (`named_checker`) — or
    None at a node he does not issue.
    His appointment (`set_checker`), at a seam too: the check is the issuer's to make or to appoint, the signature his
    either way (§10.2), and a seam asks only that it is not the executor's (§10.3). Where he appointed none, by who
    executes it: the system's validator over any agent of the system — his own in his chat (`chat_seam`), a registered
    role —, himself over a human, whose work is met in meetings and other repositories: as recorded when the node was
    handed to it (`executed_by_a_human`). The author,
    2026-11-23: «издатель он сам по определению валидатор если не назначил другого … для солоинчат между человеком и им
    по умолчанию должен стоять системный валидатор». None too under AUTO, where his name's moves are the system's
    (`party_kind`) and the mode's validator checks."""
    if task is None or not (chat_seam(graph, task) or his_seam(graph.issuer_of(task.id), task.assignee)):
        return None
    if party_kind(graph, str(graph.issuer_of(task.id)), graph.roster or {}) == "machine":
        return None
    if (made := chosen_checker(graph._storage, task.id)) in CHECKERS:
        return made
    if (who := named_checker(graph, task)) is not None:
        return who
    return "validator" if validator_chosen(graph, task) or not executed_by_a_human(graph, task) else "self"


def checks_it_himself(graph: Graph, task, who) -> bool:
    """Is `who` the person at a node whose check he keeps himself (`his_check` «self») — his word there the check and
    the signature both (§10.2)?"""
    return task is not None and his_check(graph, task) == "self" and str(who or "") in PERSONS_NAMES


def persons_seam(graph: Graph, task) -> bool:
    """Is `task` a seam the person issues to another name — his name its issuer, Del(parent) (§10.1: the role moving
    with a change of Del(parent)), another's its Del (`his_seam`), at any depth, under any mode — whose check is not his own (`his_check`): the validator's, by his
    appointment or its default, or under AUTO the mode's? There the validator observes every delivery, its FAIL binds
    his signature and its observation is owed before it (`owed_observer`, `observation_blocker`), «перед тем как
    принести результат мне». Where he checks it himself his PASS is the check and the signature, and no validator's
    record is owed; where he named a party to check it, that party's record is (`named_checker`). A node the system's
    holder issues below him is the mode's."""
    return (task is not None and his_seam(graph.issuer_of(task.id), task.assignee)
            and his_check(graph, task) in ("validator", None))


def a_human(graph: Graph, name) -> bool:
    """Is `name` a human outside the system NOW — none of the person's names, on the published roster not, working in
    no chat here? Unlisted ids are humans (`roster`); before a roster is published nobody is taken for one by absence
    (`waits_on_a_person`). Read once, at the ASSIGN that hands a node to it (`classify_executor`)."""
    n = str(name or "")
    return (bool(n) and n not in PERSONS_NAMES and graph.roster is not None and n not in graph.roster
            and n not in in_chat_names(graph))


def executes_key(task_id) -> str:
    """Where who executes a node is recorded at each ASSIGN that moved its Del (`classify_executor`)."""
    return f"executes:{task_id}"


def classify_executor(graph: Graph, task, human: Optional[bool] = None) -> None:
    """Record who executes `task` — a human or an agent of the system — at the ASSIGN installing its version, where its
    Del is new: the version's fact, read by every reader of it (`executed_by_a_human`), never the roster at a later
    move, where an unregistration, a connection's `act_as` or a roster not yet published flipped who checks mid-node.
    `human` where the reader already knows it; else read now (`a_human`: with no roster published, an agent)."""
    if task is None or not task.assignee:
        return
    made = json.loads(graph._storage.get_critique(executes_key(task.id)) or "[]")
    if made and made[-1]["assignee"] == str(task.assignee) and (human is None or made[-1]["human"] == human):
        return
    human = a_human(graph, task.assignee) if human is None else human
    made.append({"assignee": str(task.assignee), "human": human})
    graph._storage.store_critique(executes_key(task.id), json.dumps(made))


def an_agent_now(graph: Graph, name) -> bool:
    """Does `name` read as an agent of the system now — on the published roster, or working in a chat here?"""
    return str(name or "") in (graph.roster or {}) or str(name or "") in in_chat_names(graph)


def worked_by_an_agent(graph: Graph, task) -> bool:
    """Does anything show an agent of the system worked `task` — its Del one now (`an_agent_now`), or a session of the
    system's spent on the node (an executor's or its consent, on the usage ledger)?"""
    return an_agent_now(graph, task.assignee) or any(
        str(r.get("node_id") or "") == str(task.id) and r.get("stage") in (Stage.EXECUTOR, Stage.CONSENT)
        for r in graph._storage.get_usage(limit=10 ** 9))


def executed_by_a_human(graph: Graph, task) -> bool:
    """Was `task`'s Del a human when it was handed to it (`classify_executor`), and does it still read as one? One way
    only, and on the record: a human on the record that has since registered or works in a chat is recorded an agent
    of the system then, for good — an unregistration after does not turn the validator off again —, and an agent never
    reads human. A node with no record at all — handed over before records were kept — is classified once, at this
    read: an agent where anything shows one worked it (`worked_by_an_agent`), else a human; before a roster is
    published nothing is written and nobody is a human."""
    if task is None:
        return False
    made = json.loads(graph._storage.get_critique(executes_key(task.id)) or "[]")
    if not made:
        if graph.roster is None:
            return False
        classify_executor(graph, task, human=not worked_by_an_agent(graph, task))
        return executed_by_a_human(graph, task)
    if not (made[-1]["assignee"] == str(task.assignee) and made[-1]["human"]):
        return False
    if an_agent_now(graph, task.assignee):
        classify_executor(graph, task, human=False)
        return False
    return True


class StaleRun(ValueError):
    """A validator run of an earlier round landing at a seam the person issues (`Engine.record_exec_verdict`)."""


def his_to_check(graph: Graph, task) -> bool:
    """Is `task` a goal the system accepts for the person (`is_auto_root`) and a machine executes — where his own check is
    one his signature may read (§10.2: the check is whoever performs it; §10.3: he is not its executor)? Not where a party
    was named to check it (`named_checker`): his PASS reads that party's record."""
    return is_auto_root(graph, task) and _a_machines(graph, task.assignee) and named_checker(graph, task) is None


def his_own_check(graph: Graph, task, rec: dict, signer=None) -> bool:
    """Is `rec`, a hand PASS, the person's own check of such a goal (`his_to_check`)? It opens his signature alone: for any
    other `signer` it is no check. None asks for whoever may sign."""
    return (his_to_check(graph, task) and str(rec.get("validator")) in PERSONS_NAMES
            and (signer is None or str(signer) in PERSONS_NAMES))


def standing_check(graph: Graph, audit, task, tree: Optional[str], decided: bool = False, signer=None) -> Optional[dict]:
    """The check that decides `tree` on `task`, or None where none stands — the one owner every node's DELIVER gate
    (`refailed_tree`), and at a seam the person issues his (`unchecked_at_his_seam`), his PASS gate
    (`observation_standing`, `observation_blocker`) and the frontier read.

    Any FAIL naming the tree under the current packet version decides it, whatever came after — an appointed observer's
    record (the validator's, or his by hand) or a FAIL signal over a delivery of it: a FAIL forces rework, and its
    criteria are the union every such FAIL named. Not a FAIL made before the node's split last moved (`split_moved_at`;
    its FAIL signals dated by the last of them): what decides its criteria on a tree is then another procedure, as under
    a revision. Else the last PASS by ledger position — never `log_at`, which two checks with no signal between share —
    of a validator run of the current generation over a footing that still stands (`record_stands`): a hand PASS of his
    is no check, save for his own signature on a goal the system accepts for him (`his_own_check`, `signer`).
    A record names the tree its run's claim named when it began (`ValidationClaim.tree`). With no tree (a delivery that
    recorded none) only records of the current generation naming none are read: nothing else is about that delivery.
    `decided`: only a FAIL that decided a criterion on the tree — not one its copy or build made (`unjudged`), nor
    a FAIL signal over a tree whose every FAIL record is such."""
    if task is None:
        return None
    issuer = graph.issuer_of(task.id)
    mine = [r for r in observations(graph._storage, task.id)
            if r.get("tree") == tree and (r.get("reopens", 0), r.get("revisions", 0)) == (task.reopens, task.revisions)
            and recorded_by_an_appointed_observer(r, task, issuer) and (tree is not None or of_this_delivery(audit, task, r))]
    fails = [r for r in mine if str(r.get("verdict")) == Verdict.FAIL]
    signed = [f for f in fails_on_this_version(audit, task) if tree is not None and f["tree"] == tree]
    # …nor one whose run held a criterion to a part the split maps there no more (`parts_run`): unmapped while it ran, the
    # tree stood refused under a procedure no longer in force — the same unmap after the FAIL lifted it (critic over
    # 651963ab); its FAIL signals with it, as over a tree no FAIL decided. Read before the split's move by the log: dated
    # after the record, that move took the record first and left the signal standing alone (critic over 507965c2)
    standing = {(m.criterion_name, str(m.child_id)) for m in task.criterion_mappings}
    if gone := [r for r in fails if {(c, k) for c, ks in (r.get("parts_run") or {}).items() for k in ks} - standing]:
        fails = [r for r in fails if r not in gone]
        signed = signed if fails else []
    if (fails or signed) and (moved := split_moved_at(graph, audit, task)) >= 0:
        fails = [r for r in fails if not isinstance(r.get("log_at"), int) or r["log_at"] > moved]
        signed = signed if audit.last_at(task.id, signal=Signal.FAIL) > moved else []
    if decided and fails:
        signed = signed if any(not r.get("unjudged") for r in fails) else []
        fails = [r for r in fails if not r.get("unjudged")]
    fails +=[{"verdict": Verdict.FAIL, "failed_criteria": f["criteria"], "validator": f["by"], "signal": True}
              for f in signed]
    if fails:
        return {**fails[-1], "failed_criteria": list(dict.fromkeys(
            str(c) for r in fails for c in (r.get("failed_criteria") or ["its verdict"])))}
    return next((r for r in reversed(mine) if str(r.get("verdict")) == Verdict.PASS
                 and (not r.get("by_hand") or his_own_check(graph, task, r, signer))
                 and record_stands(graph, audit, task, r)), None)


def split_moved_at(graph: Graph, audit, task) -> int:
    """The log position at which `task`'s split last moved — a re-admission that changed its coverage (§2.4,
    `coverage_history`) or a version installed on one of its parts (§12.3), its making included: the parts' pins its
    criteria carry are then other ones (§8.7) —, or -1. Read against a FAIL, only a move after it counts."""
    if audit is None:
        return -1
    hist = coverage_history(graph._storage, audit, task.id)
    # …an admission keyed (L, -1) stands just before entry L
    return max([k[0] + min(k[1], 0) for (k, c), (_, was) in zip(hist[1:], hist) if c != was]
               + [audit.last_at(k.id, signal=s) for k in graph.get_active_children(task.id) for s in VERSION_INSTALLING],
               default=-1)


def refailed_tree(graph: Graph, task, artifact, audit) -> Optional[str]:
    """Why a DELIVER handing in `artifact` is refused — a FAIL stands on that very tree under the criteria that stand
    (`standing_check`) — or None. V is a function of the delivered result (§2.3; §8.6: true after a move exactly when
    true at it), and DELIVER presents the result as it stands (§11.3): the files a FAIL validated, handed in again, are that
    result, so no validation is bought for them — a second one saying otherwise would be a verdict on nothing new. The
    lifts are the executor's own truthful moves, each keeping the work (§12.16 (ii)): change the result, or CHALLENGE
    the criterion; an issuer's revision installs other criteria and none stands. One rule at every door a DELIVER comes
    through (`_deliver_rules`); a delivery that records no tree is of no known identity and passes. A FAIL that decided
    no criterion on the tree — its copy or build failed, often for the system's own bound (`validate._unchecked`) —
    stands on it against no re-delivery: the next validation builds it again, and a build broken in the tree FAILs
    again."""
    if task is None or not artifact:
        return None
    rec = standing_check(graph, audit, task, artifact, decided=True)
    if rec is None or str(rec.get("verdict")) != Verdict.FAIL:
        return None
    return (f"cannot DELIVER {task.id}: this tree stands failed on {', '.join(rec['failed_criteria'])} under the "
            f"current criteria — these are the very files that FAIL validated, and handing them in again decides nothing "
            f"new. Change the result where it failed (`get_verdict(task_id={task.id})` reads why) and deliver the change"
            + (f" — `validate_result(task_id={task.id})` validates your committed tree before you deliver it"
               if persons_seam(graph, task) else "")
            + "; where the FAIL read a criterion as asking what its words do not state, CHALLENGE it naming the "
              "criterion, that reading and those words")


def owed_observer(graph: Graph, task) -> Optional[str]:
    """Why the instrument observes this node — None where it is not owed there. At a node the person issues, by his
    appointment or its default (`his_check`). Not where its issuer named a party to check it: that party's record is the
    check (`named_checker`)."""
    if persons_seam(graph, task):
        return f"it is {HIS_WORD_ON_THE_SEAM}"
    if his_check(graph, task) == "self" or named_checker(graph, task) is not None:
        return None
    if graph.is_public(task):
        return "it is a seam: its result crosses into another scope (§10.3)"
    if _validate_internal():
        return "this installation observes every delivery (GFSO_VALIDATE_INTERNAL=1)"
    if not (held_in_chat(graph, task) or within_a_scope(graph, task) or _in_ones_chat(graph, task)):
        return "it is the top of a scope no one executor session carries, where the system's validation stands (§3.7)"
    return None


def _in_ones_chat(graph: Graph, task) -> bool:
    """Is this node INTERNAL — Del(child) = Del(parent), issued by its own holder (§10.3)? It self-verifies: an added
    check is the implementation's (§10.2), and who checks it is its issuer's setting on the node (`set_checker`), never
    a mode record nor what kind of party its holder is."""
    return str(graph.issuer_of(task.id)) == str(task.assignee)


#: the nodes whose issuer chose the validator to check them (`Engine.set_checker`)
VALIDATOR_CHOSEN = "validator_chosen"
#: who may check a node without being named: its issuer himself, or the instrument
CHECKERS = ("self", "validator")


def named_checker(graph: Graph, task) -> Optional[str]:
    """The party its issuer named to check this node (`set_checker`) — none of `CHECKERS` — or None. Its record is the
    check his PASS reads (`observation_standing`); the validator does not observe the node by itself (`owed_observer`).
    An appointment lapses where the name became the node's executor (a reassign): its own check is none (§10.3), and the
    default applies."""
    made = chosen_checker(graph._storage, task.id) if task is not None else None
    return made if made is not None and made not in CHECKERS and not _one_party(made, task.assignee) else None


def appointee(graph: Graph, task) -> Optional[str]:
    """Who its issuer appointed to check this node, known before any check (§10.2: the check is whoever he appoints, the
    signature his): the party he named (`named_checker`), "validator" — the instrument —, or "self" — himself —, his
    appointment, or its default by who executes it, at a node the person issues (`his_check`) — the one default his PASS
    gate reads too, with or without a mode. Elsewhere "validator" exactly where the PASS gate waits for it because its
    issuer chose it (`by_his_choice`), its executor's self-report then no verdict of record. None where no one is: an
    internal node self-verifying (a «self» choice there names the default, and an observed FAIL still binds its
    executor, `observation_binds`), a node the canon owes the instrument, a node the system's holder issues — every
    record reads as before the modes."""
    if task is None:
        return None
    if (who := named_checker(graph, task) or his_check(graph, task)) is not None:
        return who
    return "validator" if by_his_choice(graph, task) else None


def by_his_choice(graph: Graph, task) -> bool:
    """Does the PASS gate wait for the validator at a node the person does not issue only because its issuer chose it
    (`observation_blocker`): chosen, and under a mode owed nowhere else (`owed_observer`)? With no mode nothing else
    makes a PASS wait, and the choice does where it was recorded (`set_checker`); a chosen-set setting from before the
    records gates only under a mode, as it did."""
    if chat_seam(graph, task) or his_seam(graph.issuer_of(task.id), task.assignee):
        return False
    if not under_a_role(graph, task):
        return chosen_checker(graph._storage, task.id) == "validator"
    return owed_observer(graph, task) is None and validator_chosen(graph, task)


def by_the_appointee(graph: Graph, task, rec: dict) -> bool:
    """Is `rec` — {validator, by_hand, verdict} — a record of the appointed check (`appointee`): the one the verdict of
    record and the PASS gate both read? The named party's; for "validator" an instrument's run, or the issuer's own FAIL
    (his FAIL needs no check behind it, `standing_check`); for "self" the issuer's own. Anyone else's — an instrument's
    own check where he checks it himself (§10.2: an implementation may run one, at any node), a passer-by's, a named
    party's hand once the validator is appointed — is evidence beside it. With no appointment, every record."""
    if (who := appointee(graph, task)) is None:
        return True
    issuer, by = graph.issuer_of(task.id), str(rec.get("validator"))
    if who == "validator":
        return recorded_by_an_appointed_observer(rec, task, issuer) and (
            not rec.get("by_hand") or str(rec.get("verdict")) == Verdict.FAIL)
    if who == "self":
        return signs_as(issuer, by)
    return by == who


def of_record(graph: Graph, audit, task, rec: dict) -> bool:
    """Is `rec` — {validator, by_hand, verdict, log_at} — THE verdict of record on this node: the stored verdict every
    reader of «the verdict» reads (the PASS gate, the frontier, `get_verdict`, closure and refutation, the closing
    record, q_V)? Where a checker is appointed, the appointee's (`by_the_appointee`), or anyone's whose check began after
    the node settled (a post-hoc check: §15.4's later fail is a check over a COMPLETED node, so a run begun before the
    close and landing after it is not one); anyone else's stands on the ledger beside it (`others_records`). `log_at`:
    where in the log the run's claim began (`ValidationClaim.log_at`); a hand record, now (None). The one carrier every
    write of the stored verdict goes through."""
    if task is None or by_the_appointee(graph, task, rec):
        return True
    began = rec.get("log_at")
    return task.state in TERMINAL_STATES and (began is None or began > audit.last_at(task.id, new_state=task.state))


def of_record_now(graph: Graph, audit, task) -> Optional[dict]:
    """The record `of_record` seats as the verdict on the current delivery as the node stands now — the newest standing
    record of it whose party `of_record` admits —, or None. Read where who checks changes (`Engine.set_checker`): a
    record's place is decided as it lands, so an appointment re-decides it, else the appointee's record kept beside
    stayed off the verdict's place and another's stayed on it. Where the gate those records decide holds a FAIL
    (`observation_standing`: at his seam under the validator any FAIL on the tree decides, whatever came after), the
    newest such FAIL — so the verdict shown and the gate read one record."""
    seated = [r for r in observations(graph._storage, task.id)
              if record_stands(graph, audit, task, r) and of_record(graph, audit, task, r)]
    if observation_standing(graph, task, audit)["fails"]:
        seated = [r for r in seated if str(r.get("verdict")) == Verdict.FAIL] or seated
    return seated[-1] if seated else None


def others_records(graph: Graph, audit, task) -> list:
    """The records standing on the current delivery beside the verdict of record at a node with an appointed checker —
    those `of_record` does not seat — or [] elsewhere."""
    if appointee(graph, task) is None:
        return []
    return [r for r in observations(graph._storage, task.id)
            if record_stands(graph, audit, task, r) and not of_record(graph, audit, task, r)]


def _one_party(a, b) -> bool:
    """Do two names sign as one party — the same name, the person over the system party, or two names of the person?"""
    return signs_as(a, b) or signs_as(b, a) or {str(a), str(b)} <= PERSONS_NAMES


def checker_refused(graph: Graph, task, checker: str) -> Optional[str]:
    """Why its issuer may not appoint `checker` to check `task`, or None — the one rule `set_checker` and the choices
    offered (`checker_choices`) read. `CHECKERS` always; else a party that makes its own moves — the person, a human
    outside the system (`a_human`), a registered `external` agent, a name working in a chat —: never its executor
    (§10.3: at a seam the check is not the executor's), never its issuer under another name ("self" is his), never a
    name the system keeps for its own (`SYSTEMS_OWN`), never a role of the system, which nothing drives to check."""
    if checker in CHECKERS:
        return None
    if checker in SYSTEMS_OWN:
        return f"'{checker}' names {SYSTEMS_OWN[checker]}, no party that checks"
    if _one_party(checker, task.assignee):
        return (f"'{checker}' is {task.id}'s executor: its own check is no check at a seam — verifier ≠ executor "
                f"(§10.3)")
    if _one_party(checker, graph.issuer_of(task.id)):
        return f"'{checker}' is {task.id}'s issuer: his own check is 'self'"
    if (checker in PERSONS_NAMES or a_human(graph, checker) or (graph.roster or {}).get(checker) == "external"
            or checker in in_chat_names(graph)):
        return None
    if checker in (graph.roster or {}):
        return (f"'{checker}' is a role of the system that no one drives to check — appoint `validator` for the "
                f"instrument")
    return f"'{checker}' is no party of this project: the person, a human, an `external` agent or a name in a chat"


def checker_choices(graph: Graph, task) -> list[str]:
    """Who its issuer may appoint to check `task` now: the validator, himself, and every party `checker_refused` admits
    among the names known here — a human outside the system is admitted by name, never listed."""
    return [c for c in ("validator", "self", *sorted({*(graph.roster or {}), *in_chat_names(graph), PERSON}))
            if checker_refused(graph, task, c) is None]


def validator_chosen(graph: Graph, task) -> bool:
    """Did its issuer choose the validator to check this node where it would self-verify? Who checks is his choice and
    the signature his either way (§10.2: the check anyone's, the verdict the issuer's) — as the kit's critic is called
    on a piece of work; the author, 2026-11-20: «решает кто будет валидировать. Если сам то сам и ставит подпись»."""
    if (made := chosen_checker(graph._storage, task.id)) is not None:
        return made == "validator"
    return str(task.id) in json.loads(graph._storage.get_setting(VALIDATOR_CHOSEN) or "[]")


def held_in_chat(graph: Graph, task) -> bool:
    """Is this node the person's agent's own, worked in its chat — `solo`/`semi` performed `in_chat`, its Del the root's?
    That agent is one scope whatever the size: no session of the system carries it, so no κ of one cuts it, and below
    the root's seam its nodes self-verify (§10.3), the root's validation running their pinned checks over the result
    (`parts_procedure`). Read as a scope of sessions, every part of a solo chat's plan was observed apart — a seam at
    every node where the canon has one at the root (the author, 2026-11-20: «У соло все задачи кроме корня без шва»).
    Its scope's top stands for the root (`scope_at`)."""
    at = scope_at(graph, task)
    if at is None or at[0].get("perform") != "in_chat" or at[1] is None:
        return False
    return str(task.assignee or "") == str(at[1].assignee or "")


def observation_binds(graph: Graph, task) -> bool:
    """Does an observed divergence bind the signature on this node? Where its issuer is its executor.

    Whether a refutation binds is the implementation's choice within §12.16 (ii) (§16.13), and (ii) decides
    it. Where the issuer is the executor — an internal node, a self-issued root — the refused party has
    lifts of his own (repair and re-deliver, or revise his own procedure), so the divergence binds: the
    holder does not sign past the system's check. At a seam his only lift would be a revision the executor
    must re-consent to, so binding would leave him none: there the signature reads the latest appointed
    record, and an earlier divergence stands on the ledger as a logged disagreement. Outside every mode scope it binds
    as with no scope: nothing starts there by itself, so every observation there was asked by its stream."""
    return signs_as(graph.issuer_of(task.id), task.assignee)


def displaces_a_refutation(graph: Graph, task, recorder, by_hand) -> bool:
    """May this record stand past an earlier refutation of the same delivery? Only the issuer's own
    observation — by his hand, under his name — and only at a seam: it is the one lift §12.16 (ii) requires
    him to have. A run of the instrument, whatever name it is recorded under, or anyone else's record,
    stands BESIDE the refutation and does not undo it."""
    return (bool(by_hand) and not observation_binds(graph, task)
            and signs_as(graph.issuer_of(task.id), recorder))


def last_delivery(audit, task):
    """The last admitted DELIVER of `task` on the log, or None."""
    return next((e for e in reversed(audit.get_entries(task.id)) if e.signal == Signal.DELIVER and not e.rejected),
                None) if audit is not None and task is not None else None


def delivered_tree(audit, task) -> Optional[str]:
    """The tree the last DELIVER of `task` recorded, or None."""
    return (last := last_delivery(audit, task)) and last.artifact


def delivered_repository(audit, task) -> Optional[str]:
    """The repository the last DELIVER of `task` recorded its commit in, or None."""
    return (last := last_delivery(audit, task)) and last.repository


def observation_standing(graph: Graph, task, audit, tree: Optional[str] = None, signer=None) -> dict:
    """What the APPOINTED observers recorded on the node's CURRENT delivery: {pass, fails}.

    Every record that stands is read (`record_stands`), not the latest (a later record by anyone does not
    unmake an appointed observer's refutation), with the current record included for rows written before
    the ledger existed. Appointed = the instrument, or the node's issuer where he is not its executor
    (`recorded_by_an_appointed_observer`). At a seam the person issues (`persons_seam`) it is the check standing for
    the delivered tree (`standing_check`) — `tree`, else the one the last DELIVER recorded — and nothing else: his hand
    adds a FAIL and never stands for the validator's PASS, but for his own signature (`signer`) where `his_own_check`
    takes it. Where its issuer named a party to check it (`named_checker`)
    it is that party's records alone: anyone else's stand beside them. Wherever a checker is appointed, only its records
    (`by_the_appointee`): the records the verdict of record is taken from, so the gate and the verdict read one answer."""
    if named_checker(graph, task) is not None:
        recs = [r for r in observations(graph._storage, task.id)
                if by_the_appointee(graph, task, r) and record_stands(graph, audit, task, r)]
        fails = sorted({str(c) for r in recs if str(r.get("verdict")) == Verdict.FAIL
                        for c in (r.get("failed_criteria") or ())})
        return {"pass": not fails and any(str(r.get("verdict")) == Verdict.PASS for r in recs), "fails": fails}
    if persons_seam(graph, task):
        rec = standing_check(graph, audit, task, tree or delivered_tree(audit, task), signer=signer)
        failed = rec is not None and str(rec.get("verdict")) == Verdict.FAIL
        return {"pass": rec is not None and not failed, "fails": sorted(rec["failed_criteria"]) if failed else []}
    issuer = graph.issuer_of(task.id)
    recs = [r for r in observations(graph._storage, task.id) if record_stands(graph, audit, task, r)]
    cur = graph.exec_verdict_record(task.id)
    if record_stands(graph, audit, task, cur):
        recs.append(cur)
    appointed = [r for r in recs if recorded_by_an_appointed_observer(r, task, issuer) and by_the_appointee(graph, task, r)]
    # at a seam the issuer's own latest record is his check, and what came before it is a logged disagreement
    mine = [i for i, r in enumerate(appointed) if displaces_a_refutation(graph, task, r.get("validator"), r.get("by_hand"))]
    if mine:
        appointed = appointed[mine[-1]:]
    fails = sorted({str(c) for r in appointed if str(r.get("verdict")) == Verdict.FAIL
                    for c in (r.get("failed_criteria") or ())})
    return {"pass": any(str(r.get("verdict")) == Verdict.PASS for r in appointed), "fails": fails}


def observation_refusal(task_id, ob: dict) -> str:
    """The PASS refusal the observation gate raises over `ob` (`observation_blocker`) — one text, so a surface that
    tells this refusal apart (`Engine._unobserved_over_a_bottom`) compares with it, never with a copy of its words."""
    return f"cannot PASS {task_id}: {ob['why']}. {ob['opens_with'][:1].upper()}{ob['opens_with'][1:]}."


def observation_blocker(graph: Graph, task, audit, signer=None) -> Optional[dict]:
    """Why no PASS may be signed on this delivery, for or against an appointed observation — or None. `signer`: whose PASS,
    None whoever's (`his_own_check`).

    Two grounds, one owner (the record door, the PASS gate, `pass_blocked_by` and so every surface read
    it): an appointed observer recorded a divergence on it (Inv-2: that is the criterion's value, fail);
    or, under a mode, the delivery has not been observed by an appointed observer — at every node, because
    the system observes every delivery whoever holds it, and a mode is where the instrument is staffed
    (C-12). The second is lifted by the refused party's own move, `validate_result` (§12.16 (ii)). With no
    mode a seam keeps the older rule below it (a current PASS on the record, whoever recorded it) —
    the appointed requirement is C-12's, and it came with the modes. A seam the person issues whose check is the
    validator's owes it in any mode, and its FAIL binds him (`persons_seam`): his lift is the FAIL, and its holder's a
    repair (§12.16 (ii)); where he checks it himself (`his_check`), nothing is owed but his own record. Where its issuer
    named a party to check it, its PASS waits on that party's PASS record, in any mode, and that party's FAIL binds
    (Inv-2) as the validator's does at his seam."""
    if task is None:
        return None
    if (who := named_checker(graph, task)) is not None:
        st = observation_standing(graph, task, audit)
        if st["fails"]:
            return {"kind": "observed_fail", "fails": st["fails"],
                    "why": (f"{who}, appointed by its issuer to check {task.id}, recorded this delivery FAIL on "
                            f"{', '.join(st['fails'])} — an observed divergence is that criterion's value (Inv-2, "
                            f"§12.8): no later record turns it into a pass"),
                    "opens_with": (f"signal FAIL with those criteria — its holder repairs and re-delivers (§12.16 "
                                   f"(ii)) — or, where the criterion itself is what is wrong, revise it "
                                   f"(`edit_criteria(task_id={task.id}, criteria=<criteria>)`)")}
        if not st["pass"]:
            return {"kind": "unobserved", "fails": [],
                    "why": (f"its issuer appointed {who} to check {task.id} (§10.2: the check is whoever he appoints, "
                            f"the signature his), and {who} has recorded no PASS on this delivery; another's record "
                            f"stands beside it and does not stand for {who}'s"),
                    "opens_with": (f"{who} records its verdict, by its own credential — `record_verdict(task_id={task.id}, "
                                   f"verdict=PASS or FAIL, observed=<what it observed>)` —; or its issuer appoints another (`set_checker`)")}
        return None
    st, his = observation_standing(graph, task, audit, signer=signer), persons_seam(graph, task)
    if st["fails"] and his:
        return {"kind": "observed_fail", "fails": st["fails"],
                "why": (f"the project's validator recorded this delivery FAIL on {', '.join(st['fails'])}, and {task.id} "
                        f"is {HIS_WORD_ON_THE_SEAM}; no later record of his hand turns it into a pass"),
                "opens_with": (f"signal FAIL with those criteria — its holder repairs and re-delivers what the FAIL "
                               f"indicts (§12.16 (ii)) — or, where the validator's own pinned probe is what is wrong, "
                               f"revise the criterion (`edit_criteria(task_id={task.id}, criteria=<criteria>)`)")}
    if st["fails"] and observation_binds(graph, task):
        return {"kind": "observed_fail", "fails": st["fails"],
                "why": (f"an appointed observer recorded this delivery FAIL on {', '.join(st['fails'])}, and "
                        f"where the node's issuer is its executor an observed divergence is that criterion's "
                        f"value (Inv-2, §12.8) — no later record turns it into a pass"),
                "opens_with": (f"signal FAIL with those criteria and re-deliver the repair, or, where the "
                               f"observer's own pinned probe is what is wrong, revise the criterion "
                               f"(`edit_criteria(task_id={task.id}, criteria=<criteria>)`)")}
    if st["fails"]:
        return {"kind": "observed_fail", "fails": st["fails"],
                "why": (f"an appointed observer recorded this delivery FAIL on {', '.join(st['fails'])} — the "
                        f"check a PASS signature would read does not pass (Inv-2, §10.2)"),
                "opens_with": (f"signal FAIL with those criteria, or, if you observe otherwise, record your own "
                               f"observation (`record_verdict(task_id={task.id}, verdict=PASS, observed=<what you observed>)`) — it stands beside the "
                               f"earlier one as a logged disagreement — then sign. Another run of the instrument "
                               f"does not undo a refutation")}
    chosen = by_his_choice(graph, task)
    must = his or chosen or under_a_role(graph, task) and observed_here(graph, task)
    if must and not st["pass"]:
        return {"kind": "unobserved", "fails": [],
                "why": ("no appointed observer has observed this delivery — "
                        + ("its issuer chose the validator to check it (§10.2, `set_checker`)" if chosen else
                           "it is a root its own executor issued: nothing above carries its verdict, so the "
                           "product's own check stands behind it (§10.2, §10.3)"
                           if task.parent_id is None and signs_as(graph.issuer_of(task.id), task.assignee) else
                           owed_observer(graph, task))
                        + "; the executor's own self-check is evidence, not the observation, and a hand "
                          "record binds only from the node's issuer where he is not its executor"),
                # …the validator first: told "observes it now", a client whose validator was already running paid twice
                "opens_with": (f"no validator starts here by itself until {START}; "
                               f"`validate_result(task_id={task.id})` asks one before it" if is_a_hold(pause_record(graph)) else
                               f"the validator checks this delivery by itself — wait for its verdict (`gfso wait`), no call starts "
                               f"it; where none came, `validate_result(task_id={task.id})` asks it" if validator_chosen(graph, task) else
                               f"where the project has a validator it observes this delivery by itself — wait for "
                               f"its verdict (`gfso wait`), no call starts it; with none, `validate_result(task_id={task.id})` "
                               f"observes it now" + (f", and {STAFF_HIS_SEAMS}" if his else ""))
                              + (f"; or the person checks it: `record_verdict(task_id={task.id}, verdict=PASS, observed=<what they "
                                 f"observed>)` under their name, then their PASS" if his_to_check(graph, task) else "")}
    return None


def coverage_refuted(graph: Graph, task, rec: dict, audit, fail_at: int):
    """The coverage {(criterion, child)} the FAIL `rec` refuted: the settled parts its run held each criterion to (its
    `parts_run`, the claim's `ValidationClaim.parts`), and the coverers not yet settled when the run began, as the split
    stood at the FAIL. Read off the log alone, an unmap admitted mid-run — a re-admission writes no entry, so it shares
    the run's start and the FAIL's place — read as made before the FAIL: «g covered by root.b, untouched» refused the
    executor's repair of the part the delivery broke, and no move lifted it (§12.16 (ii); critic over 651963ab). A part
    mapped mid-run, settled before it began, was never held: its mapping moved the coverage. A record from before
    `parts_run` reads the log."""
    cov, _ = coverage_at(coverage_history(graph._storage, audit, task.id), fail_at)
    if "parts_run" not in rec or cov is None:
        return cov
    began = rec.get("log_at", fail_at)
    settled = lambda k: (t := graph.get_task(TaskId(k))) is not None and settled_positive(t) \
        and audit.last_at(TaskId(k), new_state=State.DONE) < began
    return frozenset({(c, k) for c, ks in rec["parts_run"].items() for k in ks}
                     | {(c, k) for c, k in cov if not settled(k)})


def _split_the_fail_refutes(graph: Graph, task, covered_then, audit, fail_at: int):
    """(the split as it stands, the children that had left it before the FAIL). §12.6: a settled cancellation takes its
    child out of the plan. Read raw, a coverer ABANDONED before the FAIL was never DONE, so no failed criterion it
    co-covered ever read as refuted — the machine issuer CANCELled `head` and its parent's FAIL then opened no repair
    (GB_coreutils_tmiy4m001). One that left AFTER the FAIL changed the coverage: a repair, as before."""
    split, kids = standing_split(graph, task)
    active = {str(k.id) for k in kids}
    return split, {k for _, k in covered_then or () if k not in active and -1 < audit.last_at(TaskId(k)) < fail_at}


def _failed_criteria(rec: dict, audit, task_id, fail_at: int, was: dict, now: dict) -> list:
    """The names a FAIL record lists that are criteria now or were of the version in force at the FAIL (off the log) —
    a name that version did not hold was dropped by nobody: an older engine's FAIL could name a Dep edge's declaration,
    kept among the criteria then (`logged_criteria`)."""
    read = next((e.spec for e in reversed(audit.get_entries()[:fail_at + 1]) if e.task_id == task_id
                 and e.signal in VERSION_INSTALLING and not e.rejected and e.spec), None)
    then = {c.get("name") for c in logged_criteria(read)} if read else set(was) or set(now)
    return [n for n in rec.get("failed_criteria") or () if n in now or n in then]


def _refuted_coverage_refusal(graph: Graph, task, rec: dict, audit) -> Optional[str]:
    """The disposition of a re-delivery under a contact-refuted decomposition — the FM-1 branch.

    A parent criterion failing while every mapped child passes its OWN is the q_D event (§15.4) and
    an FM-1 defect — FM-1.d (children exist, `⋀criteria(tⱼ) ⊭ cᵢ`) or FM-1.f (the goal needed a
    criterion nobody wrote). The defect is in the DECOMPOSITION, owned by whoever built it, so the
    repair is a **revision of the parent under Inv-1** (§12.3): a re-ASSIGN under the same id with a
    corrected mapping or an added covering child. A revision does not cascade — the subtree is kept,
    staleness surfaces through CHECK-1/CHECK-1b/CHECK-3 — and the consumption gate is never reached,
    which is why this route has no wall where the downward one does (`EVIDENCE_LOG` §13.3).

    Per failed criterion, one of five dispositions; the first that applies to any criterion refuses:
      · DROPPED — the refuted criterion is gone from the packet: the fail-extension collapsed to
        empty, which is a false close, not a repair (its removal is a scope change owned by the
        issuer above, §9.2).
      · LOOSENED — decidably weakened on the numeric tier (above): the same false close.
      · EDITED — the text changed undecidably: legitimate on its face, so it is admitted once the
        revised plan's checks have SPOKEN again (L0 clean + a current, dispositioned L2 verdict).
        What is required is that the check happened, never that the checker is right — the same
        doctrine as the execution gate, and `GFSO_L2_GATE=0` opts out of the L2 half identically.
      · UNREPAIRED — criterion unchanged and every coverer untouched since the FAIL: re-delivering
        an unchanged aggregate over an unchanged plan decides nothing. A coverer whose own pinned probe the
        FAIL showed not holding is not untouched in this sense — it failed on the delivered result (§8.5),
        so the repair is the aggregate's — and so is one the FAIL did not show holding there: the pattern needs
        every child shown passing on the delivered result (`accounting.parts_not_shown_holding`, with the record).
        Such a settled part's contest is no refusal: it is its decomposer's question beside it (`contested_parts`).
      · REPAIRED — a coverer was touched (reopened, revised, or newly added), or the criterion's coverage was
        re-admitted (§2.4: a remap is the split's, and moves no child): admitted, as before.
    """
    dropped, loosened, edited, unrepaired, _ = _contact_reading(graph, task, rec, audit)
    revision = (f"The canonical repair is the DECOMPOSITION's: re-admit {task.id}'s split with a corrected "
                f"mapping or an added covering child, so that the mapped children's criteria carry the "
                f"parent's (map_criterion / add a child — §11.5), or revise this node (edit_criteria, "
                f"§12.3) where the criterion itself was wrong. Neither cascades — the subtree is "
                f"kept and the consumption gate is not involved. Reworking a child that already met "
                f"its own criteria asks it to guess (§15.4 q_D; FM-1.d/FM-1.f).")

    if dropped:
        return (f"cannot re-DELIVER {task.id}: the criteria contact refuted were REMOVED rather than "
                f"covered ({', '.join(dropped)}) — a criterion with no fail-extension forbids nothing, "
                f"so this closes the node instead of repairing it (§1.3). Restore the criterion and "
                f"add the coverage; a genuine scope change belongs to the goal above (§9.2). " + revision)
    if loosened:
        return (f"cannot re-DELIVER {task.id}: the refuted criteria were LOOSENED to what the current "
                f"result already delivers ({', '.join(loosened)}) — the bound moved, the work did not. "
                f"That is a false close in the shape of a repair (§1.3 fail-extension). " + revision)
    if edited and l2_gate_on(graph):
        if (holes := _l0_holes(graph, task)):
            return (f"cannot re-DELIVER {task.id}: its criteria were revised after contact refuted "
                    f"them ({', '.join(edited)}), and the revised plan does not pass Level 0 — "
                    f"the mapping must speak again before the aggregate does (§9.5): "
                    + "; ".join(f"{h.check_name}: {h.details}" for h in holes))
        if (gaps := _l2_undischarged(graph, task)) is None:
            return (f"cannot re-DELIVER {task.id}: its criteria were revised after contact refuted "
                    f"them ({', '.join(edited)}) and no CURRENT Level-2 verdict covers the revision — "
                    f"a lowered criterion and an added coverage look alike until CHECK-7 speaks "
                    f"(§9.6). Run review_decomposition(task_id={task.id}) first")
        if gaps:
            return (f"cannot re-DELIVER {task.id}: the Level-2 review of the revised plan names gaps "
                    f"that are still open — the mapped children's criteria do not carry these parent "
                    f"criteria (§9.1). TWO EXITS, and the first one takes two steps: fix the "
                    f"plan (edit_criteria / map_criterion / add a child) AND re-run "
                    f"review_decomposition(task_id={task.id}) — a fix discharges no finding by itself; or record why the finding is wrong (dispute_finding({task.id}, "
                    f"<criterion>, <why>)), which discharges it in one. Open: " + "; ".join(gaps))
    if unrepaired:
        return (f"cannot re-DELIVER {task.id}: the FAILed criteria are covered by children untouched "
                f"since that FAIL — contact refuted the DECOMPOSITION, not the aggregate "
                f"({'; '.join(unrepaired)}). " + revision)
    return None


def _contact_reading(graph: Graph, task, rec: dict, audit) -> tuple[list, list, list, list, dict]:
    """(dropped, loosened, edited, unrepaired, contested) of the standing FAIL's criteria (`_refuted_coverage_refusal`);
    `contested`: {criterion: settled parts, untouched since the FAIL and mapped to it as then, whose pinned check the
    FAIL did not show holding on this node's delivery} — the split's claim met at contact undecided (`contested_parts`)."""
    now = {c.name: c for c in task.spec.criteria}
    was = rec.get("criteria_text") or {}
    fail_at = audit.last_at(task.id, signal=Signal.FAIL)
    covered_then = coverage_refuted(graph, task, rec, audit, fail_at)
    # …A PART WHOSE OWN PINNED PROBE REFUTED THE CRITERION was read on this node's delivered result, not on its own
    # earlier delivery: the whole's delivery may have broken it — no refused re-delivery, but its contest (`contested`)
    read_here = rec.get("parts_not_shown_holding") or {}
    dropped, loosened, edited, unrepaired, contested = [], [], [], [], {}
    split, left = _split_the_fail_refutes(graph, task, covered_then, audit, fail_at)
    for crit in _failed_criteria(rec, audit, task.id, fail_at, was, now):
        coverers = [m.child_id for m in split.criterion_mappings if m.criterion_name == crit]
        if crit not in now:
            dropped.append(crit)
            continue
        if not coverers:
            continue                      # the parent's own layer — a parent-level fix is legitimate
        old_desc = was.get(crit)
        if old_desc is not None and old_desc != now[crit].description:
            (loosened if _fail_extension_shrank(old_desc, now[crit].description)
             else edited).append(crit)
            continue
        # …OR ITS PROCEDURE WAS REVISED: the refutation came from the observer's pinned probe, and the
        # canon's remedy against a deterministic observer is a revision that corrects that procedure
        # (Inv-1) — nothing a child could re-do repairs it. Refusing it as "the decomposition was
        # refuted" left a good delivery after a false observation no way through (2026-09-27). The
        # revision stays on the record (`claim_drift` names a criterion rewritten after refutation).
        # …through the same re-check an edited text gets (L0 + a current L2 verdict): a probe loosened to
        # what the result already prints is the cheapest false close there is.
        refuted = refuted_versions(graph._storage, task.id).get(crit)
        if refuted and criterion_version(now[crit].description,
                                         [p.to_dict() for p in (now[crit].check or ())]) not in refuted:
            edited.append(crit)
            continue
        # …and none is untouched where the split was re-admitted with this criterion's coverage changed (§2.4)
        still = [str(cid) for cid in coverers
                 if (covered_then is None
                     or {k for c, k in covered_then if c == crit and k not in left} == {str(k) for k in coverers})
                 and (child := graph.get_task(cid)) is not None and child.state == State.DONE
                 and audit.last_at(cid) < fail_at]
        untouched = [k for k in still if k not in read_here.get(crit, ())]
        # …nor where a settled check of another node failed on this landing (`landing_procedure`): the delivery broke it
        if len(untouched) == len(coverers) and (crit != landing_on(graph, task)
                                                or set(read_here.get(crit, ())) <= set(map(str, coverers))):
            unrepaired.append(f"{crit} (covered by: {', '.join(untouched)})")
        if held := [k for k in still if k in read_here.get(crit, ())]:
            contested[crit] = held
    return dropped, loosened, edited, unrepaired, contested


def _l0_holes(graph: Graph, parent) -> list:
    """The FAILING plan-correctness checks of `parent`'s decomposition (coverage / non-redundancy /
    DAG / deadlines). Computed live so a stale cache never gates — kept only until the store's next write
    (`Graph.kept`): asked at every node a frontier walks, it was 85 of next_steps' 214 ms on a 400-node graph. Empty = the
    plan is admissible."""
    return list(graph.kept(("l0_holes", str(parent.id)), lambda: _l0_holes_now(graph, parent)))


def _l0_holes_now(graph: Graph, parent) -> list:
    """`_l0_holes`, computed."""
    parent, children = standing_split(graph, parent)
    if not children:
        return []
    # THE SAME POPULATION THE CACHE SEES (`Graph.dep_scope`) — the subtree, not the direct
    # siblings. Filtered to sibling pairs here, the gate admitted execution over a plan whose
    # cross-branch seam ran backwards in time or closed a cycle, and said `count: 0` while doing it.
    scoped, deadlines = dep_scope(graph, parent.id)
    edges = [(str(e.from_id), str(e.to_id)) for e in scoped]
    # Same leaf information the cached computation gets (`Engine._recompute_checks`): without it
    # CHECK-6 would read every child as a leaf HERE and as a leaf-or-branch THERE, so the gate could
    # refuse a start over a hole `get_checks`/`list_holes` shows green — two views of one plan.
    return [c for c in run_structural(parent, children, edges,
                                     non_leaf_ids(graph, children), deadlines)
            if not c.passed and not c.skipped and c.check_name.startswith(_EXEC_GATING_CHECKS)]


def whole_waits_for_its_parts(graph: Graph, task) -> bool:
    """Is a PASS on this whole refused while its parts are open or its split is red — true only where the whole's
    issuer is its own Del: the PASS is the issuer's (an instrument signs it for him), and only one who is also the
    decomposer and the children's issuer lifts that refusal by his own moves (§12.16 (ii)).

    The canon gates neither: the issuer's check is "a contact over the delivered result reading no child state", and
    its departure from AND is read off the log (§12.8). At a seam the issuer can do nothing about another scope's
    children or split, so there the PASS is admitted and the departure said (`closures.passes_over_open_parts`; sync
    audit, B-F4 = A-F2)."""
    return task is not None and signs_as(graph.issuer_of(task.id), task.assignee)


def parts_outside_the_delivery(graph: Graph, audit, task) -> set[str]:
    """The active parts a machine's PASS would close this whole without: open, or — such a PASS being the system's own,
    under any record or none — settled after its DELIVER by the log's order, for what the PASS accepts is the commit DELIVER
    recorded (§11.3), which holds no such part (Thm 1). A scope's top delivers with its parts, whose signatures follow
    in its one validation: they stand in that commit."""
    kids = graph.get_active_children(task.id)
    outside = {str(k.id) for k in kids if not settled_positive(k)}
    if audit is None:
        return outside
    delivered = audit.last_at(task.id, signal=Signal.DELIVER)
    late = {str(k.id) for k in kids if audit.last_at(k.id, new_state=State.DONE) > delivered}
    top = scope_top(graph, task) if late else None
    return outside if top is not None and top.id == task.id else outside | late


def _pass_rules(signal_data: SignalData, graph: Graph, audit) -> None:
    """PASS: Theorem 1 over the children, and the seam's independent verdict.

    One rule family per function: `validate_signal` had grown to seventy statements over
    four unrelated signals, and a reader looking for what refuses a PASS had to walk the
    DELIVER and RESOLVE_BLOCK rules to get there. Raises ValidationError, as before.
    """
    if signal_data.signal == Signal.PASS and graph.get_state(signal_data.task_id) == State.VALIDATING:
        # …ONLY WHERE A PASS IS A MOVE AT ALL. These rules are about a DELIVERY — is it validated, do
        # the children carry it — and they were checked before the FSM had said whether the signal
        # moves anything here, so a PASS on a node that had delivered NOTHING was answered "no
        # independent verdict is recorded … `record_verdict(…)` and then signal PASS". Following
        # that advice records a verdict about work that does not exist, or fails again for the real
        # reason nobody named: nothing has been delivered (measured on the human door 2026-08-22).
        # Outside VALIDATING the FSM's own answer is the true one, and it is what the caller gets.
        # …AND THE CONJUNCTION READS `settled_positive`, for legacy data only. v4.1 routes a
        # VALIDATING timeout to ESCALATED (§12.4, §16.14), so nothing writes DONE(AUTO_PASS) now; a
        # row an older build wrote is a terminal, and once its parent has delivered, CONSUMED child —
        # read as unaccepted it locked its whole ancestry with no move left (probed 2026-09-07: the
        # parent's PASS refused, `reopen` refused as consumed). Such a child stays recorded apart
        # (`auto_accepted_closures`) and the acceptance below NAMES the children it stood on.
        _t0 = graph.get_task(signal_data.task_id)
        _waits = whole_waits_for_its_parts(graph, _t0)
        unaccepted = [c.id for c in graph.get_active_children(signal_data.task_id)
                      if not settled_positive(c)]
        if unaccepted and _waits:
            raise ValidationError(
                f"cannot PASS {signal_data.task_id}: not all children have PASSed "
                f"(V=AND of children): {unaccepted}"
            )
        # …AND A MACHINE'S SIGNATURE, HERE IN THE LOG'S ONE STEP: a part's ASSIGN is serialized before this and is read,
        # or after it and meets the issuing condition (§12.7). A PASS on a node a machine issues is that machine's
        # signature whoever sends it — the person signing as the system party included (`signs_as`). Not a refusal
        # the canon's sender cannot lift (§12.16 (ii)): the system is the sender, and it presents the delivery again.
        if (not _waits and (_a_machines(graph, signal_data.source) or _a_machines(graph, graph.issuer_of(_t0.id))
                            or str(signal_data.source or "") in graph.authorized_validators)
                and (_outside := parts_outside_the_delivery(graph, audit, _t0))):
            raise ValidationError(
                f"cannot PASS {signal_data.task_id}: a machine signs no whole over an active part its delivery does not "
                f"hold (Thm 1, §11.3): {', '.join(sorted(_outside))}")
        # …AND THE AND MUST STILL BE ABOUT THIS GOAL. Thm 1 (§7.3) makes a parent's PASS the
        # conjunction over its children, and that conjunction only establishes the PARENT because
        # the children jointly cover its criteria — which is what L0 checks. The L0 gate fired in
        # ONE place: a child's ACCEPT, against its parent's plan. So it was a precondition on one
        # instant rather than a property of the run, and a plan broken AFTERWARDS was never
        # re-read. Probed 2026-09-05 (audit F2): both children ACCEPT under a clean plan, one is
        # then CANCELled, `get_active_children` correctly drops it, CHECK-1 goes red — and the root
        # reached DONE/PASS with its own coverage check unmet and one criterion covered by nothing
        # at all. `edit_criteria` adding an uncovered criterion does the same without CANCEL, and a
        # ROOT's own plan was gated nowhere at any point in its life, having no parent to be a child
        # of. The letter held ("not admitted to execution" — it was admitted under a clean plan);
        # the purpose did not.
        #
        # Childless nodes are unaffected: `_l0_holes` is empty where there is no decomposition.
        if _t0 is not None and observation_binds(graph, _t0) and (_owed := split_owed(graph, _t0)) is not None:
            raise ValidationError(f"cannot PASS {signal_data.task_id}: {_owed['why']}. {_owed['opens_with'][:1].upper()}"
                                  f"{_owed['opens_with'][1:]}.")
        if _waits and (_holes := _l0_holes(graph, _t0)):
            raise ValidationError(
                f"cannot PASS {signal_data.task_id}: its own decomposition does not pass the "
                f"Syntactic level NOW (§9.5), so the AND over its children is not a verdict about "
                f"THIS goal (Thm 1): "
                + "; ".join(f"{h.check_name} — {h.details}" for h in _holes)
                + ". The plan was admissible when the children started and is not any more — repair "
                  "it (map the criterion to a child, add a coverer, or revise the contract) and the "
                  "aggregate can be claimed again. `list_holes` lists the same thing.")
        # Verifier ≠ executor (§10.3: self-checking violates IC). When the signer IS the node's
        # executor (collapsed ids — the self-execution regime), the FSM cannot tell an
        # evidence-based issuer PASS from a self-stamp, so the evidence must come from OUTSIDE
        # the id: a recorded independent verdict for the CURRENT delivery (a rework stales it).
        # Distinct ids (source ≠ Del) keep the canon default — the separation already exists.
        # §10.3: the gate is a GATE-ON-THE-SEAM — it fires on PUBLIC nodes (a root, or
        # Del(child) ≠ Del(parent)), not on every node of the graph. An INTERNAL node (same Del
        # as its parent) is the agent's private decomposition: it legitimately SELF-verifies
        # (DELIVER carries self_validation) and its guarantee is carried by the validation of the
        # public result it rolls up into (Thm 1 non-redundancy) — so a same-Del self-PASS passes here.
        # The ROOT is always a seam: "done" (root DONE/PASS) never completes on a self-stamp.
        task = graph.get_task(signal_data.task_id)
        # …and on an INTERNAL node the canon still asks for something. §10.3 says such a node
        # self-verifies — "DELIVER carries `self_validation`" — and §2.3 says ⊥ is not a pass. With
        # neither a self-check nor a recorded verdict, its PASS stands on nothing at all: measured on
        # the human door 2026-08-21, a leaf went DELIVER → PASS by its own executor eight seconds
        # apart and reached DONE while `get_verdict` answered "it has not been validated" about the
        # same node. What is required here is the DECIDED self-report the canon names, not
        # independence (that is owed at the seam, and the branch below is where it is enforced):
        # deliver with `self_validation`, or record your own verdict — both leave a record.
        # …AND THE GUARD ASKS FOR THE RECORD, NOT FOR THE SIGNER'S NAME. It carried
        # `signal_data.source == task.assignee`, so it fired only on the executor — and on an
        # internal node the role check admits exactly two parties, the executor and an id on
        # `authorized_validators`. The second walked past this branch, `is_public` is False so the
        # seam branch below never ran either, and NOTHING was left: probed 2026-09-08 with a paired
        # control — a child delivered "I wrote nothing at all" reaches DONE/PASS on a roster id's
        # signature with `verdict record: None, provenance: none, per_criterion: []`, while the same
        # delivery signed by its own executor is refused. The difference between a refusal and a
        # false close was one name on a roster.
        # This is the SAME rule the seam branch was corrected to on 2026-09-05 and which was never
        # mirrored here — "an id on a roster is a CLAIM about who is signing; the record is the
        # evidence that validation happened, and ⊥ is not a pass (§2.3) no matter whose name is on
        # it". Nothing legitimate is lost: `self_validation` on the DELIVER records itself
        # (`engine/loop.py::_keep_the_self_check`), and a validator that actually validates records
        # before it signs — both leave exactly the record this asks for.
        # …AND THE OBSERVATION OF THIS DELIVERY, one predicate for every door and surface: an appointed
        # observer's divergence stands (Inv-2), and at a seam — under a mode, at every node — a PASS stands
        # on an appointed observer's record, never on the executor's self-check or a passer-by's hand.
        _rec = graph.exec_verdict_record(signal_data.task_id) if task is not None else None
        if task is not None and (_ob := observation_blocker(graph, task, audit, signal_data.source)):
            raise ValidationError(observation_refusal(signal_data.task_id, _ob))
        if (task is not None and signal_data.source
                and not graph.is_public(task)
                and not stands_as_pass(graph, audit, task, _rec)):
            _own = is_its_executor(task, signal_data.source)
            raise ValidationError(
                f"PASS on {signal_data.task_id} by "
                + (f"its own executor ({signal_data.source})" if _own
                   else f"'{signal_data.source}'")
                + f" carries no "
                f"self-check for this delivery. An INTERNAL node (same Del as its parent) self-verifies "
                f"rather than being validated independently (§10.3) — but a verdict with no check behind "
                f"it is ⊥, not a pass (§2.3). Say what you checked: `record_verdict(task_id={signal_data.task_id}, "
                f"verdict=PASS, observed={{<criterion>: <what you ran and what it printed>}})` — that IS the "
                f"record this node is validated on — and then signal PASS. (From the next delivery on, "
                f"carrying `self_validation` in the DELIVER packet records it for you.)")
        # A SEAM NEEDS A VERDICT, NOT A SIGNER WHO IS NOT THE EXECUTOR. This condition used to read
        # `source == task.assignee` as well, so the requirement fired only against a SELF-stamp —
        # and §10.3 asks for something else: at a seam the result crosses into an independent scope,
        # so an independent verdict for THIS delivery must be on the record. Measured on the agent
        # door 2026-08-22, and then reproduced directly: a delegated child (Del=an executor) was
        # PASSed by its ISSUER with NO verdict recorded at all — accepted, DONE — and in the wave's
        # own run with a STALE FAIL standing on the node while its validator was still running. The
        # identity check passed vacuously because the signer was not the executor, and nothing else
        # was consulted. That is a false PASS reachable in one call from the ordinary door, in the
        # one product whose claim is that nothing completes by impression.
        #
        # The record can come from either place, which is what keeps a person free to validate by hand:
        # `validate_result` (the instrument) or `record_verdict` (a person saying what they observed
        # — refused without evidence). What is refused is a PASS standing on nothing.
        # An AUTHORIZED INSTRUMENT (§10.4: the issuer's role-V instrument — a registered
        # `llm-validator`) opens this gate BY WHAT IT RECORDED, not by whose
        # name is on the signal. Until 2026-09-05 the rule read the other way — "its signature is the
        # verdict, not an impression about one, so it opens the gate without a second record" — and
        # the two paragraphs below are the two cuts that were taken out of that sentence before the
        # whole of it went: first the node's own executor, then the class itself.
        # …NOT WHEN THE INSTRUMENT IS THE NODE'S OWN EXECUTOR. Registration says what an id IS;
        # it cannot say that an id is independent OF ITSELF. `agent` is the standing identity every
        # door hands a caller who does not name themselves, so `register_agent("agent",
        # "llm-validator", …)` — an ordinary documented call — made the executing identity the one
        # whose signature closes the seam, for every node on the server, in every project (the
        # roster is one server-wide fact by design). A stranger on the CLI door then delivered a
        # leaf with "I claim it is done (nothing was written)" and signed it DONE, with no verdict
        # on the record at all; reproduced with a paired control an hour later — the same shape
        # signed by an id NOT on the roster was refused (wave 23, 2026-09-03). §10.3 is a statement
        # about the node's two parties, and no registration satisfies it by collapsing them.
        # …AND A SIGNATURE IS A VERDICT ONLY WHERE IT CANNOT BE TYPED. This branch used to step
        # aside for anyone on the validator roster — "an authorized instrument signing directly IS
        # the independent verdict, so it opens the gate without a second record" — and wave 23
        # narrowed that to exclude the node's own executor. The narrowing was right and the class
        # stayed open: `source` is CALLER-SUPPLIED on two of the three doors (`api/server.py`,
        # `driver.py` pass the body straight through; only MCP derives it from the transport), and
        # `register_agent` is an ordinary documented verb. So `register_agent("ghost-val",
        # "llm-validator")` followed by `signal <root> PASS ghost-val` closed a root that had
        # delivered "nothing was actually written" — DONE/PASS, `verdict record: None`, provenance
        # `none`, and q_V reporting 1.0 over a seam nothing had validated (audited and probed
        # 2026-09-05). An id on a roster is a CLAIM about who is signing; the record is the evidence
        # that validation happened, and ⊥ is not a pass (§2.3) no matter whose name is on it.
        #
        # Nothing legitimate is lost: every instrument path in this product RECORDS its verdict and
        # then signs it (`delegate._validate_with` → `record_exec_verdict` → `_signal`), so the
        # requirement it now meets is one it already met. What is refused is a signature standing
        # on nothing — which is what the whole gate is for.
        _on_roster = str(signal_data.source or "") in graph.authorized_validators
        # …save where he checks it himself (`his_check`): check and signature are both his, one person's, and his PASS —
        # with his words from a connection, or from his page — carries both (§10.2); a FAIL of his stays a FAIL (Inv-3)
        if (task is not None and graph.is_public(task) and not checks_it_himself(graph, task, signal_data.source)):
            rec = graph.exec_verdict_record(signal_data.task_id)
            # The question "does a CURRENT pass stand here" has one owner (`record_stands`); what stays
            # here is only the WHY, which this refusal has to say in the caller's own terms.
            current = stands_as_pass(graph, audit, task, rec)
            # A DELIVER since stales it (`of_this_delivery`), and so do a rework and a
            # REOPEN (§12.14 anti-fake — the pre-reopen PASS must not re-open this gate from the past).
            stale = bool(rec) and not of_this_delivery(audit, task, rec)
            # …and so does a REVISION, which moves neither counter: §12.4 admits a re-ASSIGN from
            # VALIDATING and §12.10 voids the pending delivery with it, but a validator still running on
            # that delivery can land its verdict AFTER the revision — and it would carry the same
            # (iteration, reopens). The CONTRACT generation is the discriminator, so the record is
            # stamped with it too. Records written before the stamp existed read as generation 0; a
            # node that was never revised is also 0, so they agree exactly where they should.
            if not current:
                why = ("no independent verdict is recorded" if not rec
                       else "the recorded verdict is STALE — this delivery was reworked, reopened or "
                            "its contract was revised under it, re-validate"
                       if stale
                       else f"the recorded verdict is {rec.get('verdict')}, not PASS"
                       if rec.get("verdict") != Verdict.PASS
                       else "the recorded PASS is on a result that no longer stands — something this node is "
                            "built from (a part below it, a producer it consumes) was delivered again or "
                            "FAILed since it was recorded, re-validate")
                _self = is_its_executor(task, signal_data.source)
                _who = (f"by its own executor ({signal_data.source})" if _self
                        else f"by {signal_data.source}" if signal_data.source else "")
                raise ValidationError(
                    f"PASS on {signal_data.task_id} {_who} needs an independent verdict for THIS "
                    f"delivery ({why}) — this node is a SEAM (a root, or its Del differs from its "
                    f"parent's), where the result crosses into another scope and is validated there "
                    f"(§10.3). Run `validate_result(task_id={signal_data.task_id}, workdir=<workdir>)`, which spawns "
                    f"an independent validator and records what it observed"
                    # …AND ONLY OFFER THE OTHER DOOR TO SOMEONE IT WOULD LET THROUGH. Told to sign,
                    # the executor was sent to `record_verdict` — which refuses them by the same
                    # rule, for the same reason, on the same node. Two refusals pointing at each
                    # other read as a product with no exit at all (agent door, 2026-09-02), when the
                    # exit is the instrument, or a party who is not the executor.
                    + (f". Your own observation is not that record here: verifier ≠ executor "
                       f"(§10.3), so the verdict has to come from the instrument or from someone "
                       f"else — `register_agent(agent_id=<id>, kind=llm-validator, workdir=<workdir>)` gives this "
                       f"project a standing one, under an id that is NOT this node's executor."
                       # …AND SAY IT WHEN THE CALLER HAS ALREADY DONE THE THING THIS ADVICE MEANT.
                       # The sentence above, unqualified, is what a tester read before registering
                       # the standing agent id itself as the llm-validator — after which their own
                       # signature closed every seam they signed. The engine knows which of the two
                       # situations it is in; a refusal that does not say so reads as a bug, and
                       # they spent an hour attacking a mechanism that had never run (wave 23).
                       + (f" NOTE: '{signal_data.source}' IS on the validator roster, and that is "
                          f"why this looks inconsistent — but it is also this node's executor, and "
                          f"registration cannot make an id independent of itself. You cannot validate "
                          f"your own work under either hat; register a different id, or let the "
                          f"instrument validate this node."
                          if _on_roster else "")
                       if _self else
                       f", or record what YOU observed — `record_verdict(task_id={signal_data.task_id}, "
                       f"verdict=PASS, observed={{<criterion>: <what you ran and what it printed>}})` "
                       f"— and then signal PASS."))


def _accept_rules(signal_data: SignalData, graph: Graph) -> None:
    """ACCEPT / REJECT_CHALLENGE: the plan gate that admits work (§11.5).

    One rule family per function: `validate_signal` had grown to seventy statements over
    four unrelated signals, and a reader looking for what refuses a PASS had to walk the
    DELIVER and RESOLVE_BLOCK rules to get there. Raises ValidationError, as before.
    """
    if signal_data.signal in (Signal.ACCEPT, Signal.REJECT_CHALLENGE):
        # How many subtasks a goal splits into is the executor's domain call, NOT set from outside
        # (§4.5: D is the decomposer's to choose). So the engine does NOT force a leaf to justify being
        # atomic — a taken leaf executes, and the ROOT seam validates the whole result against the
        # issuer's criteria regardless. What the engine DOES enforce is that a decomposition the
        # executor DID choose is causally sound before its parts run (below). (An earlier build gated
        # the leaf itself on an atomicity verdict; that imposed the subtask count from outside and, as a
        # side effect, deadlocked auto_decompose's own builder on its internal ACCEPTs. Removed.)
        # THE PINNED-PROCEDURE GATE IS NOT HERE ANY MORE. It used to refuse the executor's ACCEPT
        # on a contract whose criteria pinned no check — a refusal whose only lift was the ISSUER
        # writing the procedure, which the conformance clause (§12.16 (ii)) forbids: what lifts a
        # refusal must be producible by the refused party's own admissible moves. The requirement
        # itself stands and is A1's; it is enforced where the issuer acts, at ASSIGN admission
        # (`admission.refuse_a_contract_that_pins_nothing`), so the party who can satisfy it is the
        # party the engine refuses.
        # THE SYNTACTIC LEVEL IS NOT HERE EITHER, for the same reason: it gates the ADMISSION, where the decomposer can
        # lift it (`admission.admit`); refused on this ACCEPT, its lift was the
        # issuer's, never the executor's (§12.16 (ii); sync audit, corner 9).
        parent = graph.get_parent(signal_data.task_id)
        if parent is not None:

            # …and the same for the Pragmatic level — and here the engine goes BEYOND the canon's own
            # rule, deliberately, so the citation says so rather than borrowing authority. §11.5 makes
            # the SYNTACTIC level the admission condition ("a decomposition that fails the Syntactic
            # level is not admitted to execution") and files the Pragmatic level as "runtime detection
            # + learning" — it names no pre-execution gate there, and it could not: causal correctness
            # is formally uncheckable from inside (Ch. 20). What is gated here is therefore NOT the
            # checker's verdict but the canon's verify-vs-explore DECISION (§9.9) made explicit: the
            # check must have HAPPENED over this version of the plan, and its findings must have been
            # dispositioned. That is an engineering corner, declared in `formal/README.md`, not a canon
            # row. (An earlier comment cited "§13.4-bis" — an address that exists in no version of the
            # canon.) L0 sees only topology: a criterion
            # that HAS a covering child passes it even when that child's criteria cannot causally carry
            # it — the hole then surfaces after the code is written, as a refused delivery (the rework
            # that indicts the decomposition, q_D↓). The checker sees exactly this class BEFORE contact,
            # so the plan is checked once, up front, and the gap is fixed on the plan instead of paid for
            # in code. Measured on the live substrate (BCB/120, three L0-clean plans): every planted
            # entailment hole named, zero false gaps.
            # The gate is on the PROCESS, not on the checker's authority: run it, then either fix the
            # plan or record why the finding is wrong (`dispute_finding`). The verdict remains advisory
            # — contact keeps the last word (q_D). `GFSO_L2_GATE=0` opts out: that is the canon's own
            # EXPLORE branch (§9.9) — you buy the plan's verification with contact instead of with
            # c_check, consciously and by configuration, never by an agent skipping a step.
            # …REFUSED ONLY TO WHOEVER CAN LIFT IT (§12.16 (ii)): the review and the disposition of its findings are
            # the decomposer's moves, so the refusal binds a child his own executor takes (an internal node). A child
            # under another executor is not refused for its issuer's missing review — the system holds its own spawn
            # there (`Engine.execution_blocked_by`, read by the dispatcher), and a person taking it explores (§9.9).
            # …read off the CHILD's executor, not the sender: the issuer's REJECT_CHALLENGE on another executor's child
            # was refused for a review that party cannot run, a false challenge then a free veto (§11.4, §12.4)
            # …and only over a split admitted before its review gated its admission (`admitted_over_its_review`)
            if (l2_gate_on(graph)
                    and not admitted_over_its_review(graph, graph.get_task(signal_data.task_id))
                    and str(graph.get_task(signal_data.task_id).assignee) == str(parent.assignee)):
                gaps = _l2_undischarged(graph, parent)
                if gaps is None:
                    # …AND WHEN THE ADVICE IS THE THING THAT JUST FAILED, SAY THE OTHER WAY. "Run
                    # review_decomposition first" is right when no review has been run. It is a loop
                    # when one HAS been run and came back with nothing readable — which is what
                    # happens to every user with no checker available: probed 2026-09-05 with the
                    # Claude CLI off the PATH, the verb answered and the engine sent them straight
                    # back to it, with no exit named anywhere. The exit is the canon's own EXPLORE
                    # branch, and the comment above has known it all along; it just never reached
                    # the person reading the refusal.
                    _rec = graph._storage.get_critique(parent.id)
                    _ran_and_said_nothing = bool(_rec) and review_current(graph, parent)
                    if _holes := _l0_holes(graph, parent):
                        # …and no review runs over a plan with a Level-0 hole: the repair is the first step (r14)
                        raise ValidationError(
                            f"cannot execute {signal_data.task_id}: its parent's plan has Level-0 holes since its "
                            f"admission (" + "; ".join(f"{h.check_name}: {h.details}" for h in _holes)
                            + f"), and no Level-2 review runs over it until they close — repair the split by its "
                              f"re-admission (`decompose`; `list_holes` names them), then "
                              f"review_decomposition(task_id={parent.id})")
                    raise ValidationError(
                        f"cannot execute {signal_data.task_id}: its parent's plan has no CURRENT "
                        f"Level-2 verdict — the causal check has not been run over this version of the "
                        f"decomposition (§9.1). Run review_decomposition(task_id={parent.id}) first (a re-admission "
                        f"of the split stales an earlier review; an unreadable verdict is not a verdict)"
                        + (f". A review of THIS version was run and returned no readable verdict: run it "
                           f"again — a reply that could not be read may not recur. If every run comes back "
                           f"like this, give the server a checker "
                           f"(the Claude CLI on PATH, signed in), or take the canon's EXPLORE branch "
                           f"(`set_mode(l2_gate=False)` for this project, or `GFSO_L2_GATE=0` for the "
                           f"server), where the plan's verification is bought with "
                           f"contact instead (§9.9) — a deployment decision, not a skipped step"
                           if _ran_and_said_nothing else ""))
                if gaps:
                    raise ValidationError(
                        f"cannot execute {signal_data.task_id}: its parent's Level-2 review named gaps "
                        f"that are still open — the mapped children's criteria do not carry these parent "
                        f"criteria (§9.1). TWO EXITS, and the first takes two steps: fix the plan "
                        f"(edit_criteria / map_criterion / add a child) AND re-run "
                        f"review_decomposition(task_id={parent.id}) — a fix discharges no finding by itself, so this "
                        f"stays shut until the fresh review speaks; or record why the finding is wrong "
                        f"(dispute_finding(task_id={parent.id}, criterion=<criterion>, why=<why>)), which discharges it "
                        f"where it stands. Open: " + "; ".join(gaps)
                        + f" — read the reasons with get_review(task_id={parent.id})")

#: The signals that carry the issuer's answer to a block's records (§15.5: "RESOLVE_BLOCK's action or a re-ASSIGN's or
#: CANCEL's reason"), and the states a re-ASSIGN or CANCEL ends a block from — BLOCKED, or ESCALATED its lapse entered.
_ANSWERS_A_BLOCK = (Signal.RESOLVE_BLOCK, Signal.ASSIGN, Signal.CANCEL)
_ENDS_A_BLOCK = (State.BLOCKED, State.ESCALATED)


def is_auto_root(graph: Graph, task) -> bool:
    """Is this the root of a goal the system party accepts for the person — its criteria his goal, and every issuer move
    on it the system's on his behalf? One predicate for every rule that keeps that goal from being argued away: the
    machine issuer's dispute of a review finding, its answer to a challenge, its cancel. Read off the goal's recorded
    issuer, never the project's mode (docs/notes/MODE_ON_THE_NODE.md step 5): a goal the system accepts under any record
    — named by the go, handed to it by the person, or left so by a switch out of AUTO — is guarded alike, and so is a
    root with no issuer recorded that a machine holds, its own issuer. A root the person holds himself is his own to
    accept (§10.1), whatever an old record left as its issuer: never one the system accepts for him."""
    return (task is not None and task.parent_id is None and str(task.assignee) not in PERSONS_NAMES
            and _a_machines(graph, graph.issuer_of(task.id)))


def _a_machines(graph: Graph, party) -> bool:
    """Is `party` one the system makes the moves of — the system party, or a role it drives on the published roster?"""
    return party_kind(graph, str(party), graph.roster or {}) == "machine"


def users_plan(graph: Graph) -> bool:
    """Is this project's plan the user's — handed in whole (`auto_decompose` with `spec`) for a goal a machine would
    re-cut: one the system accepts for him (`is_auto_root`), or one a machine holds and splits, whoever accepts it? Then
    it is
    theirs as the root's criteria are: the system does not re-make its cut, nor rewrite the criteria of its parts — a weak
    model re-splitting a given plan turned the "plan given" condition into its own plan (2, 9 and 16 nodes added on the
    sql × haiku 4.5 rows of Amendment 2; none on coreutils), and an accepted dispute re-pinned a part's expected output
    to what the build printed (GB_sql_database_tne9fg736, 09:30)."""
    return (bool(at := graph._storage.get_setting(USERS_PLAN_KEY)) and (r := graph.get_task(TaskId(at))) is not None
            and (is_auto_root(graph, r) or _a_machines(graph, r.assignee)))


def _users_part(graph: Graph, task) -> bool:
    """Is this node a part as the user's plan cut it — that plan is one level, and what stands below a part is its
    holder's, who must be able to carry an answer further down (§10.1)?"""
    return users_plan(graph) and str(task.parent_id or "") == graph._storage.get_setting(USERS_PLAN_KEY)


def users_criteria(graph: Graph, task) -> bool:
    """Are this node's criteria the user's, so that the system moving for them may only ADD to them — an AUTO root's
    goal, and each part of a plan the user handed in (`users_plan`)? The one predicate every door that rewrites a
    contract on the system's side reads."""
    return is_auto_root(graph, task) or (task is not None and _users_part(graph, task))


def users_split(graph: Graph, task) -> bool:
    """Is this node's split the user's, which the system does not re-make — their goal's? A part is its holder's to
    split (§10.1), under the part's criteria as the user wrote them."""
    return task is not None and users_plan(graph) and str(task.id) == graph._storage.get_setting(USERS_PLAN_KEY)


#: What a block only a new cut of the user's plan ends says, word for word — the acts that end it, and the mark its
#: lifts are read by (`_his_plans_block_rules`). Words are no plan: answered with them alone, the holder blocked
#: again on the same cut, turn after turn; and taken as leave to re-cut, they handed the machine a plan the person never
#: let go of (critics over 521d3bf2).
REPLAN = ("only a new cut of it ends this block: hand a corrected plan (`auto_decompose` with `spec`), or hand its cut "
          "to the system to repair (`auto_decompose` with `spec` and `open_plan=true`), then RESOLVE_BLOCK; words alone "
          "do not lift it")


def _his_plans_block_rules(sd: SignalData, graph: Graph, audit) -> None:
    """A block only the user's new cut ends (`REPLAN`) is lifted — by RESOLVE_BLOCK, by a re-ASSIGN, by a machine's
    CANCEL — only once he handed a plan in after it, closed or open for the system (`Engine.give_users_plan`): a lift
    with words alone, or a machine's re-issue of the goal as it stands, ends nothing, and the cut it stands on blocks
    again (§12.16 (ii): the bar is lifted by a truthful move that lands). The words are logged with the refusal; his own
    CANCEL closes the goal."""
    if audit is None or sd.signal not in (Signal.RESOLVE_BLOCK, Signal.ASSIGN) and not (
            sd.signal == Signal.CANCEL and _a_machines(graph, sd.source)):
        return
    block = standing_block(audit.get_entries(sd.task_id))
    if block is None or REPLAN not in (block.reason or ""):
        return
    at = graph._storage.get_setting(USERS_PLAN_AT_KEY)
    if at and int(at) > audit.last_at(sd.task_id, signal=Signal.BLOCK):
        return
    raise ValidationError(f"cannot {sd.signal.name} {sd.task_id}: its block stands on the plan the user gave, and "
                          f"{REPLAN}.")


def replan_refusal(graph: Graph, task) -> Optional[str]:
    """Why a plan handed in over this standing goal's cut is refused, or None: the cut is the person's to hand in again
    — one the system cuts for him (`is_auto_root`), the plan he handed in (`users_split`) whoever accepts the goal, or
    any cut of a goal he accepts himself: his cut handed to the system is not handed for good, and a closed plan of his
    closes it again — and the call signs as the person himself (`signed_by_the_person`): his plan is his, and an agent
    working under its own name, the goal's holder included, is not him. A block only a new cut ends is answered there
    by his corrected plan; the one rule the door and the build read."""
    if task is None or task.parent_id is not None or not (
            is_auto_root(graph, task) or users_split(graph, task) or str(graph.issuer_of(task.id)) in PERSONS_NAMES):
        return f"{task.id if task else 'it'!r} is already decomposed — a given plan builds only an undecomposed target."
    if not signed_by_the_person():
        return (f"{str(task.id)!r} is decomposed, and a new cut of a standing goal — a plan closed or open — is the "
                f"person's alone, signed by his page or his login: this call signs as {caller_id()!r}, which is not "
                f"him. Tell the person what the plan needs; he hands it in.")
    return None


def _adjudication_rules(signal_data: SignalData, graph: Graph, state) -> None:
    """The answer to a block's records, on any signal that carries one. Carried where no block ends it answered nothing
    and the door reported success (critic 5); a source naming the node itself or one of its ancestors names no
    prerequisite — a node cannot wait on its own result or its parent's, whose verdict waits on it (§2.4, §2.7) —
    and was adopted as a "discovery" no BLOCK named."""
    sd = signal_data
    if sd.signal not in _ANSWERS_A_BLOCK or not (sd.blockers or sd.external):
        return
    if sd.signal != Signal.RESOLVE_BLOCK and state not in _ENDS_A_BLOCK:
        raise ValidationError(
            f"{sd.signal.name} on {sd.task_id} carries an answer to a block (`blocker_task_ids` / `external`), but the "
            f"node is {state.name if state else 'unknown'}: a block's records are answered as the block ends — out of "
            f"BLOCKED, or out of ESCALATED where its lapse handed you the decision (§15.5, §12.5). Send it without them.")
    ancestors, t = set(), graph.get_task(sd.task_id)
    while t is not None and t.parent_id:
        ancestors.add(str(t.parent_id))
        t = graph.get_task(t.parent_id)
    if bad := [str(b) for b in sd.blockers if graph.get_task(b) is None or str(b) == str(sd.task_id)
               or str(b) in ancestors]:
        raise ValidationError(
            f"{sd.signal.name} on {sd.task_id} names {bad} as its prerequisites: not a node, the node itself or one of "
            f"its ancestors — none can be a prerequisite of {sd.task_id} (its parent's verdict waits on it). Name the "
            f"nodes whose result it really needs, or answer `external=true` if none was.")


def _resolve_block_rules(signal_data: SignalData, graph: Graph) -> None:
    """RESOLVE_BLOCK: a block clears when its blockers passed (§2 dep order).

    One rule family per function: `validate_signal` had grown to seventy statements over
    four unrelated signals, and a reader looking for what refuses a PASS had to walk the
    DELIVER and RESOLVE_BLOCK rules to get there. Raises ValidationError, as before.
    """
    if signal_data.signal == Signal.RESOLVE_BLOCK:
        # A BLOCK ON A NODE THAT HAS NOT DELIVERED IS NOT CLEARED BY SAYING SO. RESOLVE_BLOCK returns
        # the node to EXECUTING, and the dispatcher then correctly refuses to spawn against an input
        # that does not exist — so the node sat in EXECUTING with nothing running for eleven minutes,
        # and the frontier filed it under `waiting` while its state said otherwise (measured on the
        # human door 2026-08-22). "EXECUTING" has to mean someone can execute.
        # …unless this resolve RETRACTS the dependency. §15.5 lets RESOLVE_BLOCK adjudicate what the
        # BLOCK claimed: `external=True` says the issuer worked around the blocker, and a corrected
        # `blocker_task_ids` re-attributes it. Both are assessments about whether the edge holds at
        # all; what is refused here is CONFIRMING an edge and resuming anyway.
        _corrected = signal_data.blocker_task_ids or (
            (signal_data.blocker_task_id,) if signal_data.blocker_task_id else ())
        _claimed = ({str(b) for b in _corrected} if _corrected else
                    {str(e.from_id) for e in graph.dep_edges()
                     if str(e.to_id) == str(signal_data.task_id)})
        # A blocker that is not a node at all (a phantom the executor named) is not an unpassed
        # producer — that case is what the retracting form is for, and reading it as "unpassed"
        # made the auto-resolve refuse its own signal in a loop.
        _open = sorted({p for p in _claimed
                        if (_t := graph.get_task(TaskId(p))) is not None and not settled_positive(_t)})
        if _open and not signal_data.external:
            # …AND THE LIFT NAMED IS THE REFUSED PARTY'S OWN. RESOLVE_BLOCK is an ISSUER signal
            # (§11.2), so the party refused here is the issuer, and §12.16's conformance clause (ii)
            # asks that what lifts a refusal be producible by HIS admissible moves — "never only by
            # the counterparty". This named exactly one route, the producer's delivery and its
            # verdict: another executor's act and another issuer's verdict, which he cannot make.
            # The refusal itself conforms and stays — RESOLVE_BLOCK is the PURE-UNBLOCK edge (§12.4)
            # and means the blocker cleared; admitting it here would make the signal a false report,
            # and §12.16(ii) protects honesty, not passage. What did not conform is the sentence: it
            # sent the owner of the state to wait on somebody else while three of his own moves and
            # the state's own bound were open. Each is named now, and each stays a true report only
            # where it is true — the retraction and the re-attribution are adjudications of what the
            # BLOCK claimed (§15.5), not ways around it.
            # …AND ONLY LIFTS THAT ACTUALLY LIFT ARE OFFERED. A first version of this message named
            # `external=true` and a bare re-ASSIGN without qualification; an outside review measured
            # both inert (2026-09-23): `_adjudicate_dep` retracts only PROVISIONAL edges, so on a
            # PLANNED one the node reaches EXECUTING and stalls identically, and `_apply_spec`
            # never touches dep edges, so a revision leaves `_deps_ready` counting the same edge.
            # `remove_dependency` is the verb that moves it, and a refusal that names a lift which
            # does not lift is the same defect as one that names the counterparty's.
            # The wait is deliberately NOT listed among the moves: §12.16(ii) excludes the clock as a
            # lift, and §12.9 grants discharge-by-abstention to OFFERED only.
            raise ValidationError(
                f"cannot RESOLVE_BLOCK {signal_data.task_id}: it waits on {', '.join(_open)}, and "
                f"none of those has passed — the block has not cleared, and returning the node to "
                f"EXECUTING would leave it there with nothing able to run (§2 dep order). "
                f"RESOLVE_BLOCK is the pure-unblock edge (§12.4): it reports that the blocker is "
                f"gone. Your own moves here, if one of them is true: send it with `external=true` "
                f"if you worked around the blocker, or with a corrected `blocker_task_ids` if the "
                f"edge was misattributed (both adjudicate what the BLOCK claimed, §15.5 — and both "
                f"retract only a PROVISIONAL edge, so neither moves one the plan declared nor "
                f"one an earlier RESOLVE_BLOCK already confirmed; those go by "
                f"`remove_dependency`); if the contract no longer needs that input at all, "
                f"`remove_dependency` and then revise the node; or CANCEL it. "
                f"\nIf none of those is true, the node is genuinely blocked and waiting is the "
                f"honest state — not a move, but the correct absence of one: BLOCKED is bounded "
                f"and its expiry hands you the decision at ESCALATED (§12.5).")

def _deliver_rules(signal_data: SignalData, graph: Graph, audit) -> None:
    """DELIVER: what a delivery must carry to be validated at all.

    One rule family per function: `validate_signal` had grown to seventy statements over
    four unrelated signals, and a reader looking for what refuses a PASS had to walk the
    DELIVER and RESOLVE_BLOCK rules to get there. Raises ValidationError, as before.
    """
    if signal_data.signal == Signal.DELIVER:
        task = graph.get_task(signal_data.task_id)
        if (_owed := split_owed(graph, task)) is not None:
            raise ValidationError(f"cannot DELIVER {signal_data.task_id} as a leaf: {_owed['why']}. "
                                  f"{_owed['opens_with'][:1].upper()}{_owed['opens_with'][1:]}.")
        # A DELIVERY WITH NOTHING IN IT IS NOT A DELIVERY. `result` is the validator's input — "paths
        # plus how each criterion is met" — and the empty string was admitted straight to VALIDATING,
        # where `get_verdict` then showed `delivered: null` on a node that went on to close. Two doors
        # named the asymmetry in the same words (wave 25, 2026-09-05): the evidence floor guards
        # VERDICTS and not the thing they are about, so `record_verdict observed="ok"` is refused
        # while a delivery of "" is not. This is the same floor, at the same grade: what is refused
        # is nothing written down at all. It cannot refuse a false sentence, and does not pretend to.
        if not str(signal_data.result or "").strip():
            raise ValidationError(
                f"DELIVER on {signal_data.task_id} carries no `result`: it is what the validator "
                f"reads and what the record keeps — the paths you produced and, per criterion, the "
                f"check you ran and what it printed. A delivery with nothing in it leaves the validator "
                f"to guess and the log with nothing about the work. Say what you did.")
        # The trigger is "this node has a decomposition", not "it still has mappings": deleting the
        # refuted criterion also deletes the mapping that pointed at it, so a mapping-keyed trigger
        # would let exactly the false close through. A leaf is out of scope by the same reading —
        # its contract belongs to the issuer above, whose CHECK-1 surfaces any hole a rewrite leaves.
        if (refusal := redelivery_refusal(graph, task, audit) or refailed_tree(graph, task, signal_data.artifact, audit)
                or unchecked_at_his_seam(graph, task, signal_data.artifact, audit)) is not None:
            raise ValidationError(refusal)


def fails_on_this_version(audit, task) -> list[dict]:
    """Each FAIL of this packet version on `task`, oldest first — {by, by_system, via, criteria, said, tree}: who signed it and
    by which credential, what it names and the words recorded with it, and the tree of the delivery it answers (the DELIVER before it in the
    log; None where that recorded none). A revision installs a new version and starts afresh."""
    out, last = [], None
    for e in on_current_version(audit.get_entries(task.id)) if audit is not None else ():
        if e.signal == Signal.DELIVER:
            last = e.artifact
        elif e.signal == Signal.FAIL:
            out.append({"by": str(e.source or ""), "by_system": bool(e.by_system), "via": e.via, "criteria": list(e.failed_criteria),
                        "said": str(e.reason or e.justification or "").strip(), "tree": last})
    return out


def unchecked_at_his_seam(graph: Graph, task, artifact, audit=None) -> Optional[str]:
    """Why a DELIVER at a seam the person issues is refused — no check stands for the very tree handed in
    (`standing_check`) — or None. The check stands before the result is brought to him (his word): a check of the
    committed tree before the delivery (`validate_result` on the node at work, `Engine.validating_before_delivery`), or the
    validation of an earlier delivery of the same tree. A tree a FAIL stands on is refused at every node
    (`refailed_tree`), asked first. A delivery that records no tree, and one a registered machine makes, is observed
    after it lands, its PASS bound as at every seam of his (`observation_blocker`). While a check before the delivery
    runs, no delivery lands: its validation would read the tree in flight (`Engine.delivered`) and that check would
    overwrite its record."""
    if task is None or not persons_seam(graph, task):
        return None
    if str(task.id) in graph.validating:
        return (f"cannot DELIVER {task.id}: a check of its committed tree before the delivery is running now — wait for "
                f"its verdict (`get_verdict` reads it once it lands; `gfso wait` waits on it), then DELIVER the tree it passed")
    if (not artifact or standing_check(graph, audit, task, artifact) is not None
            or party_kind(graph, str(task.assignee), graph.roster or {}) == "machine"):
        return None
    return (f"cannot DELIVER {task.id}: the validator has not checked this tree, and {task.id} is {HIS_WORD_ON_THE_SEAM}. "
            f"Commit the work and have it checked before you deliver it — `validate_result(task_id={task.id})` validates your "
            f"committed tree — then DELIVER that tree once its check passes; where a criterion is what is wrong, "
            f"CHALLENGE it")


def project_mode(graph: Graph) -> Optional[dict]:
    """An earlier build's mode record as it left it — {mode, perform, hands, log_at, by} — or None: read only to
    translate it into the nodes once (`Engine.read_the_old_mode_record`), never to decide a move."""
    raw = graph._storage.get_setting("mode")
    return json.loads(raw) if raw else None


#: the settings key of the scopes an earlier build recorded at a node he held (`set_mode(node=)`, retired): the holders
#: of the seams below one read as names working in a chat (`in_chat_names`)
MODE_SCOPES = "mode_scopes"
#: the settings key of the names that perform in a chat here, {name: {since}} (`Engine.performs_in_chat`)
IN_CHAT = "in_chat"


def his_seam(issuer, held) -> bool:
    """Is a node issued by the person to another — issuer a name of his or the system party's acting for him
    (`FOR_THE_PERSON`), Del named and none of his?
    (A Del left unnamed defaults to its caller, his name under his node.)"""
    return str(issuer or "") in FOR_THE_PERSON and bool(held) and str(held) not in PERSONS_NAMES


def in_chat_names(graph: Graph) -> dict:
    """{name: {since}} of the names that perform in a chat in this project — each recorded by its own connection taking
    it (`act_as`), the executor's own fact (§10.4: autonomy per task and role), never set for it by another; with the
    holders of the seams under a scope an earlier build recorded, which said as much of them."""
    return dict(graph.kept("in_chat_names", lambda: _in_chat_names(graph)))   # …asked at every node a read walks


def _in_chat_names(graph: Graph) -> dict:
    names = json.loads(graph._storage.get_setting(IN_CHAT) or "{}")
    for y, rec in json.loads(graph._storage.get_setting(MODE_SCOPES) or "{}").items():
        todo = list(graph.get_children(TaskId(y)))
        while todo:
            t = todo.pop()
            if his_seam(graph.issuer_of(t.id), t.assignee):
                names.setdefault(str(t.assignee), {"since": rec.get("at")})
            else:
                todo += graph.get_children(t.id)
    return names


def _scope_of(graph: Graph, top, names: dict) -> dict:
    """The record a top is held under: solo, performed in its holder's chat, from the node above it, his."""
    y = graph.get_parent(top.id)
    return {"node": str((y or top).id), "mode": "solo", "perform": "in_chat", "by": str(top.assignee),
            "at": names[str(top.assignee)].get("since")}


def scope_at(graph: Graph, task) -> Optional[tuple]:
    """(record, top) of the mode `task` lies under as a seam's holder works it, or None: "autonomy is a per-task, per-role
    property, not a global mode" (§10.4). A seam the person issues to a name that performs in a chat (`in_chat_names`)
    is a top held as his own solo agent holds his project — the level the executor's own fact sets, with no act of
    anyone else's; his nodes above every seam are his own work, under none. A top under another is impossible: below a top every node is issued by its holder (`del_by_mode`)."""
    if task is None or not (names := in_chat_names(graph)):
        return None
    # …the names read again inside the kept read, after its memo is taken: read before it, a write between the two
    # left a memo of the new generation built from the old names, served until the next write
    at = _kept_at(graph, "scope_at", task, lambda: (t := _seam_above(graph, task)) is not None
                  and str(t.assignee) in (n := in_chat_names(graph)) and (_scope_of(graph, t, n), str(t.id)) or None)
    return at and (dict(at[0]), _node(graph, task, at[1]))


def _seam_above(graph: Graph, task):
    """`task`, or the first node above it, that the person issues to another (`his_seam`) — None under none."""
    t = task
    while t is not None and not his_seam(graph.issuer_of(t.id), t.assignee):
        t = graph.get_parent(t.id)
    return t


def _root_above(graph: Graph, task):
    """The root `task` lies under — itself, at one."""
    while (p := graph.get_parent(task.id)) is not None:
        task = p
    return task


def _kept_at(graph: Graph, key: str, task, read):
    """`read()` of `task`, kept by its id and holder until the store's next write (`Graph.kept`): its walk up the graph
    asked anew at each node a graph read shapes, a dozen times a node, cost one read of 932 nodes 50k node reads. The
    holder is in the key: a caller may ask of a version not stored (a node as an act would leave it)."""
    memo = graph.kept(key, dict)
    if (k := (str(task.id), str(task.assignee))) not in memo:
        memo[k] = read()
    return memo[k]


def _node(graph: Graph, task, node_id: str):
    """`task` where it is the node named, else the stored one."""
    return task if node_id == str(task.id) else graph.get_task(TaskId(node_id))


def would_be_a_top(graph: Graph, parent, held) -> Optional[dict]:
    """The record a node issued under `parent` to `held` would be a top under — or None."""
    if parent is None or scope_at(graph, parent) is not None or not (
            his_seam(parent.assignee, held) and str(held) in (names := in_chat_names(graph))):
        return None
    return {"node": str(parent.id), "mode": "solo", "perform": "in_chat", "by": str(held),
            "at": names[str(held)].get("since")}


def mode_scopes(graph: Graph) -> dict:
    """{the node above a top: its record} over the live tops of this project (`scope_at`)."""
    if not (names := in_chat_names(graph)):
        return {}
    return {(r := _scope_of(graph, t, names))["node"]: r for t in graph.all_tasks()
            if t.state not in TERMINAL_STATES and str(t.assignee) in names and his_seam(graph.issuer_of(t.id), t.assignee)}


def under_a_role(graph: Graph, task) -> bool:
    """Does `task` lie where a role's holding answers how it is worked — under a stream's top (`scope_at`), or the
    system's own work, a machine holding or issuing it? "Autonomy is a per-task, per-role property, not a global mode"
    (§10.4): what a project's mode once answered whole is read off the node and its sides."""
    return task is not None and (scope_at(graph, task) is not None or _a_machines(graph, task.assignee)
                                 or _a_machines(graph, graph.issuer_of(task.id)))


def outside_the_scopes(graph: Graph, task) -> bool:
    """Does `task` lie in another stream's work — a project where a name works in a chat (`in_chat_names`), under no top
    of one, between two parties neither of them a machine? There the system starts and binds nothing unasked: a
    validator a top's issuer chose is the project's, and read project-wide it reached every other stream — validating
    their deliveries unasked, binding their verdicts, stopping their graph at a restart. Read off the seam and its sides
    (§10.3), never a mode: a seam the person issues is no other stream's (`persons_seam`), and one with a machine on
    either side is the system's own work, its delivery observed as the system's."""
    return (bool(in_chat_names(graph)) and scope_at(graph, task) is None and not persons_seam(graph, task)
            and not (_a_machines(graph, graph.issuer_of(task.id)) or _a_machines(graph, task.assignee)))


def said_over(graph: Graph, node) -> list[dict]:
    """Every entry recorded over `node` (`Engine.mint`), oldest first: {id, act, said, at, pending?} — an utterance's id is
    its act and its place among the entries of that act, stored since it is minted where the act takes effect. An entry an
    earlier build heard holds no `at`, and its id is read off its place."""
    out, nth = [], Counter()
    for h in json.loads(graph._storage.get_setting(f"{HEARD_ON}{node}") or "[]"):
        nth[h["act"]] += 1
        out.append(h if h.get("id") else {**h, "id": f"{h['act']}{nth[h['act']]}"})
    return out


def heard_on(graph: Graph, node) -> list[dict]:
    """What was said over `node` beside its goal's own text (`said_over`), oldest first."""
    return [h for h in said_over(graph, node) if h["act"] != "goal"]


def goal_top(graph: Graph, task) -> bool:
    """Is `task` the top of a goal's contract — a graph root (or one not made yet), or the top of a mode scope? Its
    issuer formed its packet (§10.1) where the work below is its Del's own: every node under it is issued by its holder."""
    return task is None or graph.get_parent(task.id) is None or (
        (scoped := scope_at(graph, task)) is not None and str(scoped[1].id) == str(task.id))


def persons_goal(graph: Graph, task) -> bool:
    """Does the person set `task`'s goal — a graph root (his request), the top of a mode scope he asks on, a seam he
    issues to another (`his_seam`)? There his words are the goal its Level-2 reading checks the criteria against
    (`Engine.persons_words`); below, a node's goal is its issuer's description."""
    return task is not None and (goal_top(graph, task) or his_seam(graph.issuer_of(task.id), task.assignee))


def persons_node(graph: Graph, task) -> bool:
    """Is `task` where the person's word stands — a seam he issues to another (`his_seam`: his name its issuer, Del
    another's), whoever holds it and however it is worked, or a node whose check he keeps himself (`his_check`: his PASS
    there is the check, so it is his act)? His go, his packet and his verdict are his there (§10.1, §10.2), and a
    connection signing as his name is his agent, not him: his words or his page make his move. Every node below is
    issued by the holder, Del(parent), so a go, a revision or a signature there is the holder's own, and his words there
    would sign a role he does not hold. His later asks are revisions of this node's criteria. Read off the seam's sides
    under any record: the system party is not his name (docs/notes/MODE_ON_THE_NODE.md step 7)."""
    return task is not None and (his_seam(graph.issuer_of(task.id), task.assignee) or his_check(graph, task) == "self")


def pause_record(graph: Graph) -> Optional[dict]:
    """The project's stop as set — {by, at, why} — or None while it runs: the one reading the dispatcher and the
    clock share (`Stops.pause`)."""
    raw = graph._storage.get_setting(PAUSE_KEY)
    return json.loads(raw) if raw else None


#: why a project that stood when the server started is held: the mark a hold's record of an earlier build is known by
HELD_AT_START = "the server started: a project stays stopped until its Start"
#: what lifts it, at each of its doors
START = "Start (`start_project`, or Start on the page)"


#: what a passed root is told while its run is stopped before its result reached the base (`Engine.joins_until_start`)
JOINED_AFTER_START = ("The root '{root}' has passed, and its result is not in the base yet: nothing joins it while the run is "
                      f"stopped. It is joined after {START}.")


def is_a_hold(stop: Optional[dict]) -> bool:
    """Is `stop` the hold a server's start writes over a project that stood — the system starts nothing there by itself,
    every party goes on —, no one's stop?"""
    return bool(stop) and bool(stop.get("hold") or stop.get("by") == "system" and stop.get("why") == HELD_AT_START)


def told(stop: Optional[dict], held_time: Optional[bool] = None) -> Optional[dict]:
    """`stop` as every reader is told it: a hold by the one sentence of what waits and what goes on, with its clock
    where the caller knows it (`held_time`: `model.time_holds`); any other as it was set."""
    if not is_a_hold(stop):
        return stop
    clock = "" if held_time is None else ("; the project's time is held meanwhile" if held_time else
                                          "; deadlines run as always")
    return {**stop, "hold": True, "why": (
        f"held since {stop['at'][5:16].replace('T', ' ')}: the project stood with nobody running it, and the system starts "
        f"nothing here by itself until {START}. Every party's own move lands; a PASS that needs the validator waits for "
        f"Start, or for a party's own `validate_result`{clock}")}


def depth_of(graph: Graph, task_id: TaskId) -> int:
    """How many edges from the root down to this node (the root is 0)."""
    d, t = 0, graph.get_task(task_id)
    while t is not None and t.parent_id is not None:
        d, t = d + 1, graph.get_task(t.parent_id)
    return d


def redelivery_refusal(graph: Graph, task, audit) -> Optional[str]:
    """Why a re-DELIVER of `task` would be refused right now, or None — asked by the RULE and by
    the FRONTIER, from one owner.

    The trigger is "this node has a decomposition", not "it still has mappings": deleting the
    refuted criterion also deletes the mapping that pointed at it, so a mapping-keyed trigger
    would let exactly the false close through. A leaf is out of scope by the same reading — its
    contract belongs to the issuer above, whose CHECK-1 surfaces any hole a rewrite leaves.

    ASKED BY THE FRONTIER TOO, because the two were saying opposite things about the same node. On a
    live run (2026-09-06, `http2_protocol`) the engine refused the re-delivery — the failed criteria
    were covered by children untouched since that FAIL, so contact refuted the DECOMPOSITION — while
    the frontier, in the same second, told the executor "AGGREGATE: all its children PASSED —
    integrate them … DELIVER". The executor obeyed the directive, was refused twice, and the run
    ended there. Advice the engine forbids is worse than no advice.
    """
    rec = _standing_fail(graph, task)
    return _refuted_coverage_refusal(graph, task, rec, audit) if rec else None


def _standing_fail(graph: Graph, task) -> Optional[dict]:
    """The FAIL a split node in work has not answered by a delivery — the record the re-delivery gate reads — or None."""
    if task is None or task.state not in (State.REWORKING, State.EXECUTING):
        return None
    if not graph.get_active_children(task.id):
        return None
    rec = graph.exec_verdict_record(task.id)
    # THE STANDING FAIL IS THE ONE THIS NODE HAS NOT ANSWERED — not "the one exactly one rework
    # round back". The arithmetic `iteration - 1` was a way of saying "the last round", and since
    # v4.1 every new packet version resets the rework budget (Φ3, §12.15), so a repair made through
    # the canonical route — `edit_criteria`, which IS a revision — put the counter back to zero and
    # the standing refutation stopped matching: the gate that refuses a re-delivery over a criterion
    # the repair REMOVED went quiet exactly where the repair happens.
    return rec if rec and rec.get("verdict") == Verdict.FAIL and rec.get("reopens", 0) == task.reopens else None


def contested_parts(graph: Graph, task, audit) -> Optional[str]:
    """The standing FAIL's criteria that rest on a settled part whose pinned check it did not show holding on this
    node's delivery — or None. A parent failing over a part that passed its own is the split's claim met at contact
    (§8.7 (iii), FM-1.d/FM-1.e): whether the WORK broke the part or the part's criterion does not hold on the whole is
    not the record's to say — it is the split's decomposer's, by re-admission (§11.5). Neither exit is closed: the
    re-delivery stands admitted (`_refuted_coverage_refusal`), and this is the repair question's other one."""
    if not (rec := _standing_fail(graph, task)):
        return None
    *_, contested = _contact_reading(graph, task, rec, audit)
    return "; ".join(
        f"{crit}: the settled part{'s' if len(ks) > 1 else ''} {', '.join(ks)} it is mapped to did not show "
        f"{'their' if len(ks) > 1 else 'its'} pinned check holding on {task.id}'s delivery — which holds is its "
        f"decomposer's: the delivery broke the part (its executor repairs the work and re-delivers, the split stands), "
        f"or the part's criterion does not hold on the whole (re-cut the split: `reshape` with `unmap` "
        f"[{', '.join(f'{{criterion_name: {crit}, child_id: {k}}}' for k in ks)}] takes the check off {task.id}'s "
        f"validation, the part staying DONE, and `map`/`children` give {crit} the child that carries it where none "
        f"else does)" for crit, ks in contested.items()) or None


def no_live_deadline(graph: Graph, task, parent_id=None) -> Optional[str]:
    """Why a version typing no deadline would enter OFFERED without a live one, or None (§2.5, §12.16): it keeps a spent
    one, or its parent leaves no time inside its own for a default: a packet with no deadline does not conform
    (§12.16), so the issuer types one. A default is always written where there is time for it (`project_deadline_s`)."""
    dl, _ = version_deadline(graph, None, task, parent_id)
    if dl is not None and dl > project_now(graph):
        return None
    return ((f"it would keep {on_the_wall(graph, dl):%Y-%m-%d %H:%M}, already passed" if dl is not None else
             "its parent leaves no time inside its own for a default")
            + " — a task is given out with a live deadline, and where none is written for it the issuer "
              "types one (§2.5, §12.16); give one")


def issuing_condition(parent, task_id) -> Optional[str]:
    """Why `task_id` cannot be issued under `parent`, or None. A child's first ASSIGN — and its REOPEN, a re-issue (§12.14)
    — is admissible only while the parent is live and not in CANCELLING (§12.7): "a child issued after the cascade fired
    would escape it, and under a settled parent nothing is owed". Read by the signal gate, so no door goes around it —
    a REOPEN through `revise` did (sync audit, B-F3)."""
    if parent is None:
        return None
    if parent.state == State.IDLE:
        return (f"'{parent.id}' has not been issued yet, so it cannot issue '{task_id}': a child's contract is with its "
                f"issuer, and the issuer of a child is the executor of its parent (§10.1). ASSIGN the parent first.")
    if parent.state in TERMINAL_STATES or parent.state == State.CANCELLING:
        return (f"'{parent.id}' is {parent.state.name}, so '{task_id}' cannot be issued under it (§12.7): a child issued "
                f"while the parent settles escapes the cascade that settles the subtree, and under a parent already "
                f"settled nothing is owed. Reopen the parent (`reopen`) if the goal is live again, or issue this work "
                f"under a live node.")
    return None


def dep_cycle_closed(graph: Graph, task_id, producers) -> Optional[str]:
    """Why `task_id` reading these `producers` along Dep would close a cycle, or None. Of the guards a revision
    re-runs only CHECK-2's Dep clause refuses (§12.10): E_Dep stands, and the edges a version's criteria reference, or a
    declaration names, are added. One owner — the signal gate (every ASSIGN and ACCEPT_CHALLENGE) and `add_dependency`
    read it; a revision closing a cycle used to be admitted wherever it did not come through `add_dependency` (sync
    audit, A-F4)."""
    tid = str(task_id)
    # …with a parent's wait on its parts: a Dep on one's own ancestor, or through it, is a wait no order ends
    rest = [(str(e.from_id), str(e.to_id)) for e in graph.dep_edges(adopted=True) + parent_waits(graph)]
    new = [(str(p), tid) for p in producers]
    if not new:
        return None
    # THIS contract closes a cycle iff one of its producers is reached from the node itself — asked of the node, not of
    # the whole graph: a cycle standing elsewhere is not this act's, and read globally it refused every later
    # `depends_on` anywhere with a refusal its sender could not lift (critic over session 475ba784)
    below = {}
    for a, b in rest:
        below.setdefault(a, []).append(b)
    path, frontier, producers = {tid: [tid]}, [tid], {a for a, _ in new}
    while frontier and not producers & path.keys():
        x = frontier.pop(0)
        for y in below.get(x, ()):
            if y not in path:
                path[y] = path[x] + [y]
                frontier.append(y)
    hit = next(iter(producers & path.keys()), None)
    if hit is None:
        return None
    return (f"{tid} would depend on {hit or ', '.join(sorted(producers))}, which already depends on it "
            f"({' → '.join(path[hit]) if hit else 'through the seams already declared'}) — a Dep cycle (CHECK-2, §12.10). "
            f"A Dep says the CONSUMER waits for its PRODUCER: if the direction is backwards, `remove_dependency` the other one first; if "
            f"both really need each other, the split is wrong and the two belong in one node")


def child_not_admitted(graph: Graph, parent_id, task_id) -> Optional[str]:
    """Why an ASSIGN creating `task_id` under `parent_id` is no admission's, or None. The Syntactic level gates the
    admission (§11.5); a child created by a bare ASSIGN entered a split no battery had read, and nothing later held
    it (critic r10 — on main the battery sat on its ACCEPT)."""
    log_ = json.loads(graph._storage.get_critique(admission_key(parent_id)) or "[]")
    if log_ and str(task_id) in log_[-1].get("issued", ()):
        return None
    return (f"{task_id} would enter {parent_id}'s split by a bare ASSIGN, and a child enters a split only by its "
            f"admission, which reads the split as it will stand (§11.5) — `decompose` the split whole, new or "
            f"re-admitted, or `create_task(parent_id=…, covers=[…])` to add one child to a split that already "
            f"stands")


def refuse_a_version_with_no_live_deadline(signal_data: SignalData, graph: Graph) -> Optional[str]:
    """An ASSIGN or ACCEPT_CHALLENGE typing no deadline, refused where the version could enter with no live one
    (critic r7 A3, sync audit B-F5)."""
    if signal_data.signal not in (Signal.ASSIGN, Signal.ACCEPT_CHALLENGE) or signal_data.deadline is not None:
        return None
    task = graph.get_task(signal_data.task_id)
    why = no_live_deadline(graph, task, None if task is not None else signal_data.parent_id)
    return why and f"{signal_data.signal.name} on {signal_data.task_id} types no deadline: {why}"


def no_holder_refusal(name) -> Optional[str]:
    """Why `name` cannot hold a node, or None. Del names a participant that executes (§10.1, §10.4): the system's own
    names execute nothing, so a node held under one has no executor's move in any state (§12.13) — whoever issues it,
    under any record."""
    if str(name or "") in SYSTEMS_OWN:
        return (f"{reserved_refusal(name)} A node is held by one who executes it: assign it to a participant — the "
                f"person, an agent, or one of this project's executors.")
    return None


def packet_refusal(signal_data: SignalData, graph: Graph, state) -> Optional[str]:
    """What a packet an ASSIGN or ACCEPT_CHALLENGE installs must meet, said where it does not, or None — the rules that
    sit where the packet lands, so no door goes around them: a live deadline (§2.5: a spent one entered OFFERED only to
    lapse on the next tick, B-F2; none at all, §12.16), the issuing condition on a first ASSIGN and on a REOPEN (§12.7,
    §12.14), and no Dep cycle closed by its criteria (§12.10)."""
    if signal_data.signal not in (Signal.ASSIGN, Signal.ACCEPT_CHALLENGE):
        return None
    # …a holder born under the person's name of before 0.4.0 would be a second party beside him, `user`
    if str(signal_data.assignee or "") in PERSONS_NAMES - {PERSON}:
        return f"{reserved_refusal(signal_data.assignee)} The person is written `{PERSON}`: assign to it."
    if why := no_holder_refusal(signal_data.assignee):
        return why
    if signal_data.deadline is not None and signal_data.deadline <= project_now(graph):
        return (f"{signal_data.signal.name} on {signal_data.task_id} carries a deadline already passed "
                f"({on_the_wall(graph, signal_data.deadline):%Y-%m-%d %H:%M}) — a task is given out with a live deadline, one still ahead "
                f"(§2.5); give one that is")
    if why := refuse_a_version_with_no_live_deadline(signal_data, graph):
        return why
    if signal_data.signal == Signal.ASSIGN and (state is None or state == State.IDLE or state in TERMINAL_STATES):
        t = graph.get_task(signal_data.task_id)
        pid = t.parent_id if t is not None else signal_data.parent_id
        if why := issuing_condition(graph.get_task(pid) if pid else None, signal_data.task_id):
            return why
        if t is None and pid and (why := child_not_admitted(graph, pid, signal_data.task_id)):
            return why
    # the dispute's answer installs `new_spec` exactly as ASSIGN installs `spec` (§12.16)
    packet = signal_data.spec or signal_data.new_spec
    return dep_cycle_closed(graph, signal_data.task_id, producers_of(packet)) if packet else None


def signer_refusal(graph: Graph, task_id, signal: Signal, source) -> Optional[str]:
    """Why `source` may not sign `signal` on this node, or None — the one owner of who signs what: the machine reads it
    and so does every surface that lists a caller's moves (`Engine.available_actions` kept a hand copy, `_roles_of`,
    that came apart from this at the root-issuer corner, ortho audit D-F1).

    System signals carry NO sender (§12.2: the timeout "is not a P2P signal (no agent sends it) but a system mechanism
    enforcing finiteness"), so a SOURCED one is an agent impersonating the clock. An issuer signal is the issuer's —
    the parent's Del, or for a root the goal's issuer (`Graph.issuer_of`) — save that a registered llm-validator, the
    issuer's AUTHORIZED INSTRUMENT for role V, signs PASS/FAIL where the issuer is a machine (`party_kind`: machine),
    Thm 11 still recording the true actor. The signature is the issuer's (§10.2): for a person's or a holder's
    node the instrument's check is recorded and they sign it."""
    role = required_role(signal)
    if role == Role.SYSTEM:
        return (f"{signal.name} is a SYSTEM trigger, not a P2P signal (§12.2): no agent sends it — it is emitted by the "
                f"deadline monitor to enforce finiteness (Inv-5). '{source}' cannot sign it") if source else None
    task = graph.get_task(task_id)
    if task is None:
        return None
    if source is None:
        return f"non-system signal {signal.name} requires source (sender agent_id)"
    if role == Role.ISSUER:
        issuer = graph.issuer_of(task_id)
        instrument = signal in (Signal.PASS, Signal.FAIL) and str(source) in graph.authorized_validators
        if issuer and not signs_as(issuer, source) and not (
                instrument and party_kind(graph, str(issuer), graph.roster) == "machine"):
            return (f"{source} is not issuer for {task_id} (issuer={issuer})"
                    + (f": a validator's check is recorded, and the verdict is {issuer}'s to sign (§10.2)"
                       if instrument else ""))
    elif role == Role.EXECUTOR and task.assignee and source != task.assignee:
        return f"{source} is not executor for {task_id} (executor={task.assignee})"
    return None


def validate_signal(signal_data: SignalData, graph: Graph, audit=None) -> None:
    """Check signal validity — the state, the rules above the FSM, the signer — raising ValidationError with the first
    that refuses. THE STATE ANSWERS FIRST, because it is the reason the caller can act on: the role check ran before it,
    so a signal the state did not admit at all came back "X is not issuer for Y" — the caller fixed their identity, sent
    it again, and only then learnt the state was wrong (human door, 2026-08-22)."""
    _st = graph.get_state(signal_data.task_id)
    if _st is not None and signal_data.signal not in available_signals(_st):
        raise ValidationError(not_admissible_here(signal_data.signal, _st))
    if why := rule_refusal(signal_data, graph, audit) or signer_refusal(graph, signal_data.task_id, signal_data.signal,
                                                                         signal_data.source):
        raise ValidationError(why)


def rule_refusal(signal_data: SignalData, graph: Graph, audit=None) -> Optional[str]:
    """Why a rule above the FSM refuses this signal with this payload, or None. One owner: the machine raises it
    (`validate_signal`) and every surface that lists a move asks it (`Engine.refusal_for`) — a surface that wrote the
    rules again offered moves the machine refused, five times over (ortho audit, D-F1)."""
    try:
        _rules(signal_data, graph, audit)
    except ValidationError as ex:
        return str(ex)
    return None


def _rules(signal_data: SignalData, graph: Graph, audit=None) -> None:
    """The rule families in turn, each raising ValidationError (one family per function, `_pass_rules` and kin)."""
    _st = graph.get_state(signal_data.task_id)
    if why := packet_refusal(signal_data, graph, _st):
        raise ValidationError(why)
    _adjudication_rules(signal_data, graph, _st)
    _his_plans_block_rules(signal_data, graph, audit)
    # …of the moves that end these waits, those that act on the executor's word — a verdict, a new contract, and his own
    # over a consent nobody read: the rest are their sender's own
    if signal_data.signal in (Signal.PASS, Signal.ACCEPT_CHALLENGE, Signal.DELIVER, Signal.BLOCK, Signal.CHALLENGE) and (ob := unread_blocker(graph, signal_data.task_id)):
        raise ValidationError(f"cannot {signal_data.signal.name} {signal_data.task_id}: {ob['why']}. {ob['opens_with']}.")

    # Invariant 3: FAIL must specify failed criteria
    if not validate_fail_has_criteria(signal_data):
        raise ValidationError(
            f"FAIL signal for {signal_data.task_id} must specify failed_criteria"
        )
    if not validate_reject_has_justification(signal_data):
        raise ValidationError(
            f"REJECT_CHALLENGE on {signal_data.task_id} carries its justification (§11.2: "
            f"REJECT_CHALLENGE(justification)): say why the contract stands, in your own words"
        )
    # …AND THEY MUST BE THIS NODE'S. The rule above counted them; nothing asked what they were, so a
    # FAIL naming "the tests" or a typo was admitted, moved the node to REWORKING and spent one of
    # its bounded iterations (§12.4) against an obligation that does not exist — leaving the
    # executor a list it cannot act on. The same rule already binds the machine validator's report
    # one file over (`verdict_report_defects`), which made it a rule enforced for the instrument and
    # advisory for the person (audited 2026-09-05, F5).
    _t = graph.get_task(signal_data.task_id)
    if signal_data.signal == Signal.FAIL and _t is not None:
        _names = [c.name for c in _t.spec.criteria]
        if _foreign := fail_names_this_contract(signal_data.failed_criteria, _names):
            raise ValidationError(
                f"FAIL on {signal_data.task_id} names {_foreign} — not criteria of this node, whose "
                f"contract is exactly [{', '.join(_names)}]. A FAIL says WHICH obligation was not "
                f"met (Inv-3), and a name outside the contract names none: the executor would be "
                f"sent to rework with nothing to fix. If the contract itself is wrong, that is a "
                f"revision, not a verdict.")

    # Contact-refuted coverage gate (§15.4 q_D made STRUCTURAL). A parent FAIL whose criteria are
    # COVERED by PASSed children is the q_D event: contact refuted the mapping's claimed entailment
    # (child passed its own criteria ∧ the parent criterion stayed red) — the DECOMPOSITION is
    # indicted, not the aggregate artifact. Re-DELIVERing the same aggregate over an UNTOUCHED
    # subtree would launder the refuted decomposition through a fresh validation, mutating the
    # artifact while the responsible children sit frozen in DONE (observed live: BCB/93 run 9) —
    # so the engine REFUSES it, and `_refuted_coverage_refusal` says with what repair (an FM-1
    # defect is repaired by revising THIS node under Inv-1, not by reworking a child that met its
    # own criteria) and which same-shaped move is a false close instead.
    # The check follows the node across the repair route, not just the rework state: a revision
    # lands the node in OFFERED→EXECUTING, so gating REWORKING alone would let the criterion-lowering
    # route through unexamined. Attribution source = the recorded verdict of the refuting FAIL
    # (generation-stamped); a FAIL signaled without a recorded verdict is a named boundary:
    # unattributable, not gated. `state_entered_at` is not persisted — after a restart both sides
    # re-arm to load time, which reads as "untouched" (conservative: the gate may ask for one
    # explicit child touch after a restart, never the reverse).
    _deliver_rules(signal_data, graph, audit)

    # §11.5: "a decomposition that has not passed Level 0 is NOT admitted to execution." Enforced, not
    # advised: the FIRST execution step of a child (ACCEPT: OFFERED→EXECUTING) is REFUSED while the
    # PARENT's decomposition has an unresolved L0 hole (uncovered criterion, orphan child, cycle,
    # empty/malformed ACCEPTED_RISKS, …). This moves "verify the plan before you execute it" from the prompt
    # into the system: the agent physically cannot start working a flawed plan, so the plan is completed
    # and checked ONCE, up front — no discover-after-delivery, no edit_accepted_risks-during-rework churn, and a
    # verified plan means fewer contact-refutations (higher q_D). A root (no parent) is atomic to the
    # system — nothing to verify — and is unaffected; so is an already-clean parent.
    # EVERY DOOR INTO EXECUTION, not just the front one. The gate asked its question on ACCEPT
    # alone — and CHALLENGE → REJECT_CHALLENGE lands the node in EXECUTING too (§12.4), so a child
    # whose parent's plan had no current Level-2 verdict got there by disputing its contract and
    # being told no. Found by walking the protocol as a person would, 2026-08-21: the gate refused
    # the ACCEPT and the node was already executing. (Since E2 a REJECT_CHALLENGE lands in EXECUTING
    # only after an ACCEPT of the current version, and in OFFERED otherwise; the gate is kept on it
    # either way — this layer reads the graph, not the log that decides which, and the stricter side
    # costs the issuer at most the plan repair the next ACCEPT would demand anyway.)
    _resolve_block_rules(signal_data, graph)
    _accept_rules(signal_data, graph)

    # A re-ASSIGN from VALIDATING is CANON (§12.4 lists ASSIGN→OFFERED in VALIDATING's admissible set,
    # and §12.14 leans on it when it grades pre-registration: "before settlement ASSIGN is admissible
    # from VALIDATING, so an issuer may revise criteria with the delivery in hand — at the price of a
    # logged event, a voided delivery and a fresh consent"). It used to be REFUSED here, over churn
    # measured live (BCB/120: an agent rewrote the root's risks three times under the validator). That
    # observation is about what an agent does under a rule, not about whose rule it is — and the price
    # the canon names is now actually charged: the pending PASS is voided at the revision
    # (`Graph.void_pending_pass`), so the node re-earns its verdict instead of completing on one that
    # was about a contract it no longer carries.

    # Theorem 1 at runtime (§15.1): a DECOMPOSED node PASSes only if every active child has PASSed —
    # V(parent) = AND(V(children)). The per-node FSM stays graph-blind (proven closed over single nodes); this
    # cross-node composition invariant is enforced here (the validation layer sees the graph), not just advised
    # by next_step's ordering. A leaf (no children) is unaffected.
    _pass_rules(signal_data, graph, audit)

