"""Q = (q_T, q_D, q_V, q_Dep, q_Del). Self-measuring from graph (Thm 10).

Formulas from paper §15.4/§15.6 (v3.8 — event-timely: each metric counts its defect at the protocol
event, on the population where the event could be observed; a defect trajectory ending
ABANDONED/ESCALATED stays counted; empty population → None (⊥ — undefined, rendered as a dash: no
observations is not "100%")):
  q_T   = 1 − |{n : challenged ∨ criteria changed for a spec defect}| / |{n : contract issued (ASSIGN)}|
  q_D   = 1 − |{n : non-atomic, own validation FAILed while all active children passed}|
              / |{n : non-atomic, own verdict (pass∨fail) while all active children passed}|  (a legacy auto_pass row excluded)
  q_V   = 1 − |{n : a PASS recorded, later failed}| / |{n : a PASS recorded}|   (§15.4)
  q_Dep = |declared| / |declared ∪ discovered|
  q_Del = 1 − |{n : re-ASSIGN(capability_mismatch)}| / |{n : contract issued (ASSIGN)}|
"""
from __future__ import annotations

import json

from typing import Optional

from gfso.core.types import State, Signal, DoneReason, Verdict, passed
from .model import Graph


# Where a node's own FAIL comes to REST. Exhausting the rework loop settles in ESCALATED (§12.5 —
# the canon carries no terminal for "V = fail, settled"; DONE is reached through acceptance only,
# §12.4), and the terminal carries DoneReason.FAIL so a verdict-escalation stays distinguishable
# from a timeout one. DONE(fail) is kept in the set because graphs written before that routing
# still hold such nodes — reading history correctly is not the same as producing it.
# …and ABANDONED, now that the issuer can CLOSE an escalated node: the node's own FAIL still
# stands (nobody overturned it), it just came to rest one state further on. The
# `done_reason == FAIL` conjunct every reader pairs with this set is what keeps an ordinary
# cancellation — which carries no reason — out of the population.
_STANDING_FAIL_STATES = (State.ESCALATED, State.DONE, State.ABANDONED)


#: What each number is ABOUT — in the module that computes it, so every door reads ONE writing.
#: (The UI carried its own copy until 2026-09-02 and it had DRIFTED: it defined q_D as "joint
#: sufficiency + non-redundancy" — not what the formula above counts — and gave q_Del an
#: "iteration overflow" term that is in no formula. A second writing of a rule is a defect.)
#: What each number is ABOUT — because two independent readers took a true number for a defect.
#: `q_T = 0.0` after fixing every criterion the plan gate flagged is CORRECT (§15.4 counts a
#: criteria change for a spec defect against the contracts AS ISSUED, not against whoever fixed
#: them), and `q_V = 1.0` on a graph with one unverified node is correct too (it counts pass→fail
#: reversals, and there were none). A right number read as a wrong one is a defect of the surface.
#: Not a Q member (§15.4) and served with them anyway, because the canon says to read a low q_D
#: TOGETHER with it — and unlike every q_*, HIGH is the bad direction here. A reader given six
#: numbers of which one runs the other way, unlabelled, reads it backwards.
DIAGNOSTIC_MEANS = {
    "false_fail_share": "over-strict validation, NOT a quality score and read the OPPOSITE way to "
                        "the q_* above: HIGH is bad. It is the share of standing FAILs that a "
                        "recorded independent PASS contradicts. A low q_D beside a high share here "
                        "means the validator, not the decomposition (§16.9).",
    "past_the_system": "work past the system, NOT a quality score: per repository this project works in, the "
                       "commits made there by hand during the project (committed, amended, rebased — not a pull, a "
                       "checkout or a merge) while no node attached to that repository was taken, whose content "
                       "nothing carries: no chat delivery's own range (from its node's ACCEPT to the delivered "
                       "commit), what the system's places or landings made, what was made while a node was taken "
                       "there, nor a commit that stood before the project began — by patch or every path's result "
                       "(`count`; `commits`, the newest), as the reading made at `read_at` (unix seconds; null for "
                       "one an older server kept) found them: a reading is made anew off the request after a ref or "
                       "the project moves, and a newer one that answers otherwise is said on the feed (`past_read`); "
                       "`count: null` — not read yet, never a zero. "
                       "`in_work`: made while a node attached there was taken, that node still taken — the system "
                       "cannot tell there a person's commit from the node's agent's; what the node delivers is in "
                       "the system. `read_from`: the record of hand-made commits begins after the project did. "
                       "`undecided` ({count, commits}): commits on the person's lines in the window that no record "
                       "says were made here nor brought by a pull, a fetch or a clone (their worktree removed, their "
                       "reflog expired before a reading saw them) — said apart, never counted: no value, not a fail. "
                       "Never refused: work outside consent cannot be gated (§16.9); it is counted, as an unrecorded "
                       "decision is a defect (Thm 11).",
    "witnessed": "work past the system as it happened, NOT a quality score: the writes a console's witness "
                 "(`gfso witness`, installed by the person) saw in this project's repository while no node of it "
                 "was taken there — `count`, and the `last` of them. Never refused (§16.9).",
}

Q_MEANS = {
    "q_T": "the criteria AS ISSUED: 1 − (contracts challenged or changed for a spec defect) / "
           "(contracts issued). Fixing bad criteria is what LOWERS it — the score is about the "
           "authoring, never about the fixer (§15.4). So a plan repaired on the Level-2 gate's "
           "findings drives it DOWN, and 0.0 after obeying the gate is the expected reading, not a "
           "verdict on the person obeying: it measures what the DECOMPOSER issued, and the gate's "
           "whole job is to find that the issued contract was thin.",
    "q_D": "splits that held: 1 − (parents that failed while every child passed) / (parents that got their "
           "own verdict while every child passed) (§15.4). A failure there is a composition claim refuted at "
           "contact: a refutation, whatever refuted it — a split that missed something, a declared "
           "risk that bit, a false verdict on either side; charging the split needs the cause, read from "
           "the log (§16.9). ⊥ until some parent reaches its own verdict with all children passed.",
    "q_V": "verdicts that held: 1 − (passes later REFUTED) / (passes recorded) (§15.4). A pass is "
           "refuted when a later check fails it AS DELIVERED under the criteria it passed; a `reopen` "
           "alone is not that — it retires the verdict, not the record of it, so the node stays in the "
           "population without counting against it. A reopened node whose fresh run FAILs the same "
           "re-delivered result is exactly the pass→later-fail term (§15.4), and it counts from that "
           "FAIL though the node is no longer DONE; a fresh run on another result refutes nothing of "
           "the old pass. 1.0 therefore means nothing that passed has been contradicted as delivered — "
           "NOT that everything was independently verified, and NOT that no verdict was ever withdrawn.",
    "q_Dep": "dependencies foreseen: declared / (declared + discovered at runtime through BLOCK).",
    "q_Del": "delegations that fit: 1 − (nodes reassigned for capability mismatch) / (contracts issued).",
}

#: How far each can be trusted (§15.8): two genuine observables, two proxies with known biases, one weak — served beside
#: `means` so no door keeps its own copy (the page's drifted once already, 2026-09-02).
Q_GRADES = {"q_D": "observed", "q_V": "observed", "q_T": "proxy", "q_Dep": "proxy", "q_Del": "weak"}

#: Below this an OBSERVED metric calls a person; the canon fixes no threshold, this one is the implementation's.
ALARM_BELOW = 0.5


def alarm(m: dict) -> dict:
    """Which metrics call a person — the observed two only, proxies bounding nothing alone (§15.8): q_V low; q_D low
    unless a high false-FAIL share says the validator, not the split, did it (read together, §15.4, §16.9)."""
    low = {k: m.get(k) is not None and m[k] < ALARM_BELOW for k in ("q_V", "q_D")}
    ffs = m.get("false_fail_share")
    return {"q_V": low["q_V"], "q_D": low["q_D"] and not (ffs is not None and ffs >= ALARM_BELOW)}

def q_T(graph: Graph) -> Optional[float]:
    """Task quality (canon §15.4/§15.6, v3.8): 1 − (contested contracts) / (issued contracts).

    High q_T = specs are clear. Low q_T = specs get challenged often. Event-timely: the defect counts
    at its protocol event (CHALLENGE, §15.7 "CHALLENGE → q_T event"), NOT gated on DONE — a challenged
    contract that dies in ABANDONED/ESCALATED (the worst spec-defect outcome) stays counted. Population
    = issued contracts (every node is created via ASSIGN, §15.1) ⟹ numerator ⊆ denominator.
    The canon numerator also includes "criteria changed for a spec defect" — instrumented via the
    §15.4 reason typing: a revision carrying reason=SPEC_DEFECT that changes criteria counts
    (scope expansion per §15.4 is sanctioned — reason=SCOPE_EXPANSION never counts); an UNTYPED
    criteria change stays uncounted (the documented under-approximation, now only for untyped acts).
    """
    all_tasks = _nodes(graph)
    if not all_tasks:
        return None  # empty population → ⊥ (§15.4: нет наблюдений — не «100%»)
    challenged, repaired = q_T_numerator(graph)
    return 1.0 - (len(challenged) + len(repaired)) / len(all_tasks)


def q_T_numerator(graph: Graph) -> tuple[list[str], list[str]]:
    """q_T's numerator, split by where the spec defect was met: (challenged — a CHALLENGE no REJECT_CHALLENGE refuted,
    repaired — criteria changed for a spec defect, unchallenged). The one owner the metric and its explanation read."""
    refuted = _every_challenge_refuted(_timeline(graph))
    tasks = _nodes(graph)
    challenged = [str(t.id) for t in tasks if t.was_challenged and str(t.id) not in refuted]
    return challenged, [str(t.id) for t in tasks if t.spec_defect_criteria_change and str(t.id) not in challenged]


def _every_challenge_refuted(timeline: dict) -> set:
    """The nodes whose every CHALLENGE the log shows answered by a REJECT_CHALLENGE — off q_T's count (§15.4, v4.1: "a
    CHALLENGE no REJECT_CHALLENGE refuted"). A challenge still standing, accepted, superseded by a revision or closed by
    a CANCEL keeps its node counted; the flag set on entry and never cleared counted refuted ones too (C-F2b)."""
    out = set()
    for tid, rows in timeline.items():
        seen = standing = False
        for _ts, sig, new in rows:
            if new == State.CHALLENGED.name:
                seen = standing = True
            elif standing:
                if sig != Signal.REJECT_CHALLENGE.name:
                    break                              # one challenge not refuted: the node counts
                standing = False
        else:
            if seen and not standing:
                out.add(tid)
    return out


def _nodes(graph: Graph) -> list:
    """Every node, the store's own (`task_view`) — read, never changed: a copy of all of them per metric was eleven
    copies of the graph for one read of the vector."""
    return list(graph._storage.task_view().values())


def vector(graph: Graph) -> dict:
    """The vector and what its two event-named numerators are made of — {q_T, q_D, q_V, q_Dep, q_Del,
    false_fail_share, issued, challenged, repaired, passes, reversed} —, computed once and kept until the store's next
    write: each is a function of the graph, its log and its records as written, so a read between two writes asks none
    of them again. Read, never changed: every reader is handed the same."""
    return graph.kept("metrics_vector", lambda: _vector(graph))


def _vector(graph: Graph) -> dict:
    challenged, repaired = q_T_numerator(graph)
    positives = pass_recorded(graph)
    reversed_ = [str(t.id) for t in positives if pass_was_refuted(graph, t)]
    nodes = _nodes(graph)
    return {"q_T": 1.0 - (len(challenged) + len(repaired)) / len(nodes) if nodes else None,
            "q_D": q_D(graph),
            "q_V": 1.0 - len(reversed_) / len(positives) if positives else None,
            "q_Dep": q_Dep(graph), "q_Del": q_Del(graph), "false_fail_share": false_fail_share(graph),
            "issued": len(nodes), "challenged": challenged, "repaired": repaired, "passes": len(positives),
            "reversed": reversed_}


def _timeline(graph: Graph) -> dict:
    """{task: [(ts, signal, new_state) …]} — the log, folded once for every metric that reads it (kept until the next
    write): the whole trail, oldest first, by node. Never changed by its readers."""
    return graph.kept("metrics_timeline", lambda: _fold(graph._storage.load_audit()))


def _fold(log) -> dict:
    timeline: dict = {}
    for row in log:
        if not row.get("rejected"):                # a refused signal moved nothing
            timeline.setdefault(str(row.get("task_id")), []).append(
                (str(row.get("ts") or ""), row.get("signal"), row.get("new_state")))
    return timeline


def _active(children) -> list:
    """The children in the decomposition for q_D: every one not ABANDONED (§15.4) — a CANCELLING child is still
    there and not passing."""
    return [c for c in children if c.state != State.ABANDONED]


def _verdict_while_children_passed(timeline: dict, t, children, signal: Signal) -> bool:
    """Did this parent's OWN validation say `signal` (PASS or FAIL) at a moment when every child active THEN was
    passing? Both arms read the moment off the log (§15.4: a node is in a set iff the log records its event,
    "whatever state it reaches later") — the PASS arm read the current state, and a REOPEN of a whole that had
    passed took it out of q_D (critic B1). `children` are all of them, tombstones included: a child CANCELLING at
    the verdict and ABANDONED since was active and not passing then."""
    own = [r[0] for r in timeline.get(str(t.id), ()) if r[1] == signal.name]
    if not own:   # no trail — the current-state proxy, and only here
        now = (passed(t) if signal == Signal.PASS else
               t.iteration > 0 or (t.state in _STANDING_FAIL_STATES and t.done_reason == DoneReason.FAIL))
        return now and all(passed(c) for c in _active(children))
    # ISO-8601 stamps of one format compare as strings; the log is the ordering, not the clock.
    return any(_all_passing_at([timeline.get(str(c.id), ()) for c in children], ts) for ts in own)


def _all_passing_at(trails: list, ts: str) -> bool:
    """Was every child active at `ts` DONE on a PASS then? — each one's last entry not after that moment says so; a
    child ABANDONED by then had left the decomposition, and one with no entry by then was not passing."""
    last = [before[-1] if (before := [r for r in rows if r[0] <= ts]) else None for rows in trails]
    active = [r for r in last if r is None or r[2] != State.ABANDONED.name]
    return bool(active) and all(r is not None and r[1] == Signal.PASS.name and r[2] == State.DONE.name
                                for r in active)


def q_D(graph: Graph) -> Optional[float]:
    """The observed rate of composition claims refuted at contact (canon §15.4, §15.4): a non-atomic parent
    whose OWN validation returns FAIL while all its active children pass. Its cause is not in the event —
    forgotten glue (FM-1), a declared risk that bit (FM-5/FM-6), or a false verdict on either side (FM-3)
    give the same pattern — and is read from the log. q_D = 1 − (such refutations) /
    (non-atomic parents that reached their own verdict — PASS or FAIL — with all active children passing).

    NB the earlier `DONE`-gated formula was degenerate: DONE ⟹ V=pass, so on {all-children-pass, DONE} the
    numerator ≡ denominator ⟹ q_D ≡ 1; the defect (it manifests as FAIL→REWORKING, never DONE) was unobservable.

    Signal of "parent FAILed its own validation ≥ once" = `iteration > 0` (INCREMENT_ITERATION fires ONLY on
    VALIDATING+FAIL→REWORKING, fsm.py) OR done_reason==FAIL (rework exhausted). a legacy auto_pass row (done_reason==AUTO_PASS) is
    issuer inaction, not a verdict → excluded (§16.14). q_D observes only the DETECTED subset — a blind spot
    shared by parent and children still passes wrongly and stays in §15.4's residual.

    WHILE ALL CHILDREN PASSED is a fact about the moment of the FAIL, and it was read off the
    CURRENT state. `iteration > 0` counts any rework round the node has ever had, so a parent that
    FAILed while a child was still red — where its aggregate could not have been right, and the
    decomposition is not what was wrong — was counted as a q_D event as soon as that
    child went green afterwards. The log carries the moment (Thm 11), so the moment is what is read:
    each of the parent's FAIL entries is weighed against the children as they stood then. Where the
    log says nothing about this node (a graph assembled without one), the current-state proxy the
    formula always used stands in, and it is the only place the approximation still lives.
    """
    all_tasks = _nodes(graph)
    timeline = _timeline(graph)
    kids: dict = {}
    for t in all_tasks:
        if t.parent_id is not None:
            kids.setdefault(str(t.parent_id), []).append(t)
    denom = 0
    defects = 0
    for t in all_tasks:
        everyone = kids.get(str(t.id), [])
        children = _active(everyone)
        if not children:
            continue  # atomic, or nothing left of its decomposition — no claim to score
        failed_own = _verdict_while_children_passed(timeline, t, everyone, Signal.FAIL)
        passed_own = _verdict_while_children_passed(timeline, t, everyone, Signal.PASS)
        if not (failed_own or passed_own):
            continue  # parent has not reached its own verdict with its children green → out of scope
        denom += 1
        if failed_own:
            defects += 1
    if denom == 0:
        return None  # empty population → ⊥ (§15.4)
    return 1.0 - defects / denom


def pass_recorded(graph: Graph) -> list:
    """q_V's population, «a PASS recorded» (§15.4): the nodes the log records an admitted PASS for, whatever state they
    reach later — a reopen erases V = pass, not the record of it. A node settled positive by anything else (an older
    build's auto_pass row) is in neither of q_V's sets: the log records no PASS for it."""
    logged = {i for i, rows in _timeline(graph).items() if any(sig == Signal.PASS.name for _ts, sig, _new in rows)}
    return [t for t in _nodes(graph) if str(t.id) in logged]


def pass_was_refuted(graph: Graph, t) -> bool:
    """"This pass was later found wrong" — the q_V event, with one owner.

    Exported because it is not only a metric: a node in this state is a node whose surfaces say PASS
    while its own current record says FAIL, and until 2026-09-02 the ONLY place that fact was said
    was inside q_V. Measured on the CLI door: a signed PASS, an instrument returning FAIL four
    seconds later, the FSM correctly refusing that signal on a terminal node — and `status` printing
    `[x] DONE` and the frontier answering COMPLETE for good. The engine knew, by name.

    Two carriers, both events that stay whatever state the node reaches later (§15.4): a post-hoc run's FAIL over a
    node standing DONE on a pass (`later_fails`), and a reopened pass's fresh FAIL of the same artifact under the
    criteria it passed (`false_positive`, set at that FAIL — a revision changing the criteria ends the marker first).
    """
    return t.false_positive or bool(later_fails(graph, t.id))


#: THE DISCOVERY EVENT OF A POST-HOC RUN, on the record beside the log (§15.4: «which the log carries as the discovery
#: event — a log entry, not an act on the node»): appended when an independent validation FAILs a node standing DONE on
#: a pass (`Engine.record_exec_verdict`), never erased. Read off the verdict store instead, it was gone at the first
#: REOPEN (the store is per generation) and any FAIL of the reopened generation counted in its place — one under
#: criteria a revision had changed among them (audit K4/K5, 2026-11-29).
LATER_FAIL = "later_fail:"


def later_fails(graph: Graph, task_id) -> list:
    """The post-hoc FAILs recorded over `task_id`'s passes, oldest first (`LATER_FAIL`)."""
    raw = graph.setting(f"{LATER_FAIL}{task_id}")
    return json.loads(raw) if raw else []


def pass_stands_refuted(graph: Graph, t) -> bool:
    """Does this node stand refuted NOW — what a surface asks, where `pass_was_refuted` is q_V's history: a reopened pass its
    fresh run failed was found wrong for good, and its rework's PASS on this generation is a green that is green."""
    rec = graph.exec_verdict_record(t.id)
    # …the current record too: «refuted now» is what stands on the node, a FAIL of record on this generation among it —
    # one stored before the discovery event existed, or an appointee's run begun before the close (critic over K4)
    return not (rec and rec.get("verdict") == Verdict.PASS and rec.get("reopens", 0) == t.reopens) and (
        pass_was_refuted(graph, t) or bool(rec) and rec.get("verdict") == Verdict.FAIL and rec.get("reopens", 0) == t.reopens)


def q_V(graph: Graph) -> Optional[float]:
    """Validation quality: 1 − |{t : V=pass, later found wrong}| / |{t : V=pass}|.

    Paper §15.4: measures false positive rate in validation. The discovery CARRIER is the existing
    independent-validation instrument run POST-HOC: a `validate_result` FAIL recorded over a node that
    is already DONE(pass/auto) is the "pass → later found wrong" event (the verdict store keeps one
    record per node, so a post-hoc FAIL replaces the acceptance-time PASS). Derived at metric time
    from the verdict store — no new mutation surface; the `false_positive` flag additionally honors a
    manual/storage mark. Discovery stays external by nature (§15.4: a complaint / incident / audit is
    what makes someone re-run the check — without any re-check q_V remains optimistic; that blind
    zone is the canon's, not the instrument's).
    """
    positives = pass_recorded(graph)
    if not positives:
        return None  # empty population → ⊥ (§15.4)
    return 1.0 - sum(1 for t in positives if pass_was_refuted(graph, t)) / len(positives)


def q_V_reversed(graph: Graph) -> list[str]:
    """WHICH passes were later found wrong — q_V's numerator, by name.

    The number alone was unreadable: a reader watched it go 0.5 then 0.8 with nothing saying which
    node had had its PASS taken back (measured on the human door 2026-08-21, beside a `q_T` that
    does name its nodes). Derived from the same predicate q_V counts with, so the list and the
    number can never disagree."""
    return [str(t.id) for t in pass_recorded(graph) if pass_was_refuted(graph, t)]


def false_fail_share(graph: Graph) -> Optional[float]:
    """DIAGNOSTIC — deliberately OUTSIDE Q (§8.4/§15.4): false-FAIL is the guarantee-safe direction
    of FM-3 (it cannot create a false acceptance — DONE only via PASS §12.4, AND absorbs fail §7.2),
    so it is NOT a Q component; what the canon names aggregatable is the SHARE of false-FAILs as an
    over-strict-validator / griefing-issuer diagnostic. HIGH = bad (unlike q_*).

    Discovery carrier mirrors q_V's exactly: an independent-validation PASS standing over a node
    that ended DONE(fail) (rework exhausted) is the "fail → later found wrong" event — a post-hoc
    re-run, or a mid-flow independent PASS the issuer FAILed anyway (a standing FAIL contradicted
    by a recorded independent PASS is precisely the contested case this diagnostic exists for).
    Population = standing FAILs (DONE(fail)) only: a mid-flow FAIL later reworked is unknowable —
    the work changed, the later PASS proves nothing about the earlier verdict.

    Cross-read vs q_D (§16.9): q_D's numerator counts a parent's own-validation FAILs while all
    children pass — an over-strict validator's false-FAILs INFLATE that numerator (contaminate
    q_D downward). The canon keeps both formulas untouched (false-FAIL is guarantee-safe, the
    share is the named diagnostic): read a low q_D TOGETHER with this share — high false_fail_share
    marks the over-strict-validator systematics as the candidate cause before blaming D. No
    subtraction is defined (mid-flow false-FAILs are unknowable — population mismatch by design).
    """
    all_tasks = _nodes(graph)
    failed = [t for t in all_tasks
              if t.state in _STANDING_FAIL_STATES and t.done_reason == DoneReason.FAIL]
    if not failed:
        return None  # empty population → ⊥ (§15.4)

    def _overturned(t) -> bool:
        rec = graph.exec_verdict_record(t.id)
        return (bool(rec) and rec.get("verdict") == Verdict.PASS
                and rec.get("reopens", 0) == t.reopens)  # same generation only (R′ §12.14)

    return sum(1 for t in failed if _overturned(t)) / len(failed)


def q_Dep(graph: Graph) -> Optional[float]:
    """Dependency health: declared / (declared ∪ discovered).

    What it measures, exactly (§15.5, restated in v4.1): of the dependencies that were DISCOVERED —
    the ones a BLOCK exposed — how many the plan had declared in advance. It is not a share of S:
    nobody observes S's dependency structure, and an edge nothing ever ran into is not in either
    half. High = the blockers met were the ones the plan already knew about.

    Its named blind zone (§15.8/Ch. 15 Cor 2): the DECLARED count is the plan author's own dial —
    Dep is stated in one direction, an edge no criterion references is no defect, and nothing
    adjudicates a declared edge — so a plan can raise its own q_Dep by declaring more.
    """
    edges = graph.dep_edges(closed=True)      # a record closed unanswered still counts (§15.5)
    if not edges:
        return None  # empty population → ⊥ (§15.4)
    declared = sum(1 for e in edges if not e.discovered)
    total = len(edges)
    return declared / total


def q_Del(graph: Graph) -> Optional[float]:
    """Delegation quality (canon §15.4/§15.6, v3.8): 1 − (mis-delegations) / (issued contracts).

    High q_Del = right executor chosen first time. Low = capability mismatches. Event-timely: counted at the re-ASSIGN,
    NOT gated on DONE — a reassigned node that never reaches DONE stays counted. Population = issued contracts (Del is
    total from ASSIGN). The numerator is «reassignment for capability_mismatch» (§15.4): the type is the issuer's to
    give (§15.6 dial 3), so a Del change typed otherwise or not at all is in the denominator only.
    """
    all_tasks = _nodes(graph)
    if not all_tasks:
        return None  # empty population → ⊥ (§15.4)
    return 1.0 - sum(1 for t in all_tasks if t.reassign_capability_mismatch) / len(all_tasks)
