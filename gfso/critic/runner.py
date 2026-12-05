"""L2 critic — the STRUCTURAL GATE + the causal-correctness CHECKER (canon §9.1 Level 2).

Level 2's question is a CHECK, not a hunt: per parent criterion — do the mapped children's
criteria, taken as real-world facts, causally guarantee it? (Plus the semantic FM-2 residue the
formal CHECK-8 cannot see.) EPISTEMIC STATUS (§9.9/§20.8): the Level-2 AXIS is checkable
only by EXECUTION — no pre-contact instrument can verify it (any verdict is itself a Level-2
claim); this checker is the canon's named LLM-OFFERED approximation — an a-priori estimate over
the faithfulness axis — and the real Level-2 verdict stays with contact (q_D). Hence ADVISORY by
construction, never an acceptance blocker.

Two prior designs are deliberately dead: the analyst⊥validator monolithic critic (E2-refuted:
polices form, cannot move content) and the SEARCH-in-diff-mode hole-hunt (the opposite extreme —
"what is missing" is the DECOMPOSER's question and lives in refine, not here). Staged: the L0/L1
gate BLOCKS the checker (L2 presupposes a structurally-complete graph); the verdict never
auto-fixes — the agent fixes via FSM verbs or consciously declares ACCEPTED_RISKS.
"""
from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import json
import logging
import re
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Optional

from gfso.adapters.agents.human import HumanAgent
from gfso.adapters.llm.structured import parse_structured, schema_instruction
from gfso.adapters.storage.memory import MemoryStorage
from gfso.adapters.storage.overlay import Overlay
from gfso.config import CHECKER_READINGS, ROOT_ID, SUFFICIENCY_READINGS
from gfso.core.graph.model import standing_split
from gfso.core.graph.projection import input_files, pinned_lines, probe_view
from gfso.core.graph.review import (carried_disputes, carried_findings, digest, draft_record_key, goal_key, progress_baseline, read_stamp,
                                    review_read, side_id, undecided_line)
from gfso.core.types import CriticVerdict, Stage, State, TaskId
from gfso.engine import Engine
from gfso.engine.admission import DRAFTING, SPLIT_DRAFT, VERSION_DRAFT, reads_less, the_drafts_review
from gfso.engine.validation import _EXEC_GATING_CHECKS
from gfso.adapters.llm.stats import calls_of, fan, readings, refused_by_limit, tag_stage, what_stopped
from gfso.inflight import staged
from .types import NodeCritique

log = logging.getLogger(__name__)

#: WHAT A READING'S FINDING IS — the question A1 splits in two (scratchpad/devgraph/l2_converge_design_1205.md). A goal
#: that names a condition or behaviour no pin sets up at all is FORM, one finite pin more decides it: it gates. Another
#: case, route or disguise of what a pin already runs is the pins' sample residue, A1(ii) — no a-priori discipline
#: certifies it (Lemma 1) and one more pin per disguise has no bound, so contact reads it (§9.9 EXPLORE): shown, gating
#: nothing. A sentence of history, motive, cost, order of work or a hold obliges no result: no finding. Measured over the
#: dev graph's last round (2026-12-05): 27 of 125 findings were further instances and 15 background, and the parts'
#: re-reading named a narrower one each round.
KINDS = ("unprobed_condition", "further_instance", "background")
FURTHER, BACKGROUND = KINDS[1], KINDS[2]


#: the kinds as every obligation reader is told them — one wording, so the readers cannot sort one finding two ways
KINDS_ASK = ("\n\nEach finding says its `kind`. `unprobed_condition`: the goal names a condition or behaviour that NO "
             "pinned check sets up or runs at all — a load, a system, an absent tool, a door or an input the goal names, "
             "a thing a ban forbids that no check refuses — even where the same test runs under other conditions; one "
             "more finite check decides it. `further_instance`: a pinned check already runs this behaviour or condition "
             "and the finding is another case, route, disguise or the general case of it (\"in general\", \"not only "
             "the named test\", \"another door\", \"no other exit ever occurs\") — the pins' sample residue, read at "
             "contact. `background`: the sentence reports history, a past measurement, a motive, a cost, the order of "
             "the plan's own work or a hold — it obliges nothing of the result; the person's words that state what the "
             "result must do are a demand, quoted or not.")


def gates(g: dict) -> bool:
    """Does this finding gate? Only a further instance and background do not — a finding that says no kind gates."""
    return g.get("kind") not in (FURTHER, BACKGROUND)


# The checker's report contract (parsed, never trusted): one entry per parent criterion; an
# incomplete verdict is treated as NO verdict (semantic_covered=None — never read as clean).
CHECKER_SCHEMA = {
    "type": "object",
    "properties": {
        "criteria": {"type": "array", "items": {
            "type": "object",
            "properties": {"criterion": {"type": "string"},
                           "verdict": {"type": "string",
                                       "enum": list(CriticVerdict)},
                           "why": {"type": "string"}},
            "required": ["criterion", "verdict", "why"]}},
        "conflicts": {"type": "array", "items": {
            "type": "object",
            "properties": {"between": {"type": "array", "items": {"type": "string"}},
                           "why": {"type": "string"}},
            "required": ["between", "why"]}},
        "deferrals": {"type": "array", "items": {
            "type": "object",
            "properties": {"part": {"type": "string"}, "why": {"type": "string"}},
            "required": ["part", "why"]}},
    },
    "required": ["criteria"],
}

# The UNDECIDED-OBLIGATIONS contract — the question no gate asked. Named apart from
# CHECK-7:sufficiency on purpose: that one is the L1 numeric-bound tier (are the children's
# NUMBERS enough for the parent's?), this one asks whether the criteria decide the GOAL, and
# one word over two rules is how a package ends up with two owners of neither. Level 2 checks that the CHILDREN's criteria
# carry the parent's; nothing checked that the node's OWN criteria decide its OWN goal, and that is
# FM-1.f ("the goal needed a criterion nobody wrote"). Measured 2026-08-21 on two closed measurement
# runs: a regex engine signed off DONE on two root criteria — "does not import `re`" and "parses
# consistently" — neither of which requires it to MATCH anything, with 21 hidden tests failing; and
# a whole `sed` interpreter had run under a single root criterion. Seven runs, root contracts of
# one to four criteria, and honest complete verdicts over every one of them.
UNDECIDED_SCHEMA = {
    "type": "object",
    "properties": {
        "gaps": {"type": "array", "items": {
            "type": "object",
            # `obligation` is the goal's own words; `admits` is the test of the finding itself — a
            # result that satisfies every criterion and still fails the obligation. A gap whose
            # author cannot describe such a result is not a gap.
            "properties": {"obligation": {"type": "string"}, "admits": {"type": "string"},
                           "kind": {"type": "string", "enum": list(KINDS)}},
            "required": ["obligation", "admits"]}},
    },
    "required": ["gaps"],
}

# The ATOMICITY report contract (the same check over the degenerate plan D(t)=∅): is the goal one
# unit of work, or does it hold separable, independently-deliverable parts? Incomplete ⇒ no verdict.
ATOMICITY_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["atomic", "separable"]},
        "why": {"type": "string"},
        "concerns": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"},
                           "criteria": {"type": "array", "items": {"type": "string"}}},
            "required": ["name", "criteria"]}},
    },
    "required": ["verdict", "why"],
}


def review_decomposition(engine, node_id: TaskId, llm=None, read=None, draft: bool = False) -> NodeCritique:
    """L2 validate — the STRUCTURAL gate (cached L0/L1, eager-fresh) + the causal-correctness
    CHECKER. Stores the critique as the validation record + sets verified=True.
    Lives HERE, not on Engine: the critic pulls decompose/adapters, and the engine imports core
    only (the mechanical layer gate) — the engine is an argument, not a host. An act held for this review
    (`Engine.draft`) is reviewed as drafted (`review_draft`) — there with `draft`: what its last review found stands where
    the change did not touch it (`review.carried_findings`), and a round that could not be had is on its record."""
    used = llm or engine._llm
    if engine.draft(node_id) is not None:
        return review_draft(engine, node_id, used)
    n0 = len(calls_of(used))          # this round's calls only: the engine's provider carries every earlier one
    _was = engine.graph.get_task(node_id)
    # what this round reads, stamped before it reads: an edit landing while the checker runs is one it did not read
    _read = {"read": review_read(engine._graph, _was), "read_stamp": read_stamp(engine._graph, _was),
             "goal_key": goal_key(_was, goal_of(engine, _was)),
             "parts_words": digest(persons_words_above(engine, _was))} if _was is not None else {}
    critique = (read or critique_node)(engine, node_id, used)
    _node = engine.graph.get_task(node_id)
    rec = {**asdict(critique),   # + review provenance: re-validation UX needs "who reviewed, when"
           # …and the GOAL the obligations were mined out of. The sufficiency check asks a question
           # about this text; when it has not changed, later rounds re-check the answers instead of
           # re-reading it (see `_goal_changed`).
           "goal_text": (goal_of(engine, _was) if _was is not None else ""), **_read,
           # …and WHICH PLAN was reviewed, so the next round can tell "this is the same plan" from
           # "this is a different one". Without it a criterion already ruled sufficient was
           # re-litigated every round, and the gate answered differently about an unchanged object.
           "plan_generation": list(_plan_generation(_node)) if _node is not None else [],
           # …AND PER CRITERION, because the plan-wide stamp is too coarse to be fair. Whether the
           # children mapped to c entail c depends on c's own text and on those children's criteria —
           # on nothing else in the graph. Keyed on the whole plan, ANY edit anywhere threw away
           # every decision, so a criterion certified in round 2 came back in round 3 with the plan
           # around it changed and itself untouched (measured on the CLI door 2026-09-02: five
           # rounds, ~$1.30, rounds 3 and 4 reopening what 2 and 3 had certified). Conflicts stay
           # out of this: FM-2 satisfiability is a property of ALL the children together, so a new
           # criterion elsewhere really can create one, and those are checked afresh every round.
           "criteria_stamps": (_criterion_stamps(engine, _node) if _node is not None else {}),
           # `_model` is the port's attribute; the public-looking `model` never existed, so every
           # record until now stored an empty string — and provenance you cannot read is no provenance
           # (it hid WHICH model produced a verdict while two runs disagreed about the same plan).
           "model": str(getattr(used, "_model", None) or getattr(used, "model", "") or ""),
           "ts": datetime.now().isoformat(sep=" ", timespec="seconds")}
    # A VERDICT THAT FLIPPED WITH NO EDIT IS RECORDED AS HAVING FLIPPED. The checker is an
    # approximation (§9.9) and may legitimately change its mind — but measured 2026-08-21, a
    # criterion went `sufficient` in one round and `insufficient` in the next with nothing about it
    # or its children touched between them, which means a plan can be admitted on the round that
    # happened to be kind. Nothing here decides what to do about that; it stops being invisible.
    _raw = engine._graph._storage.get_critique(node_id)
    _before = (json.loads(_raw) if _raw else None) or {}
    _prev = {v.get("criterion"): v.get("verdict")
             for v in (_before.get("criteria_verdicts") or ())}
    for v in rec.get("criteria_verdicts") or ():
        was = _prev.get(v.get("criterion"))
        if was and was != v.get("verdict"):
            v["changed_from"] = was
    # A ROUND THAT DID NOT RUN THE CHECKER DOES NOT OVERWRITE THE ONE THAT DID. A review gated out at
    # Level 0 records nothing — and storing that emptiness erased the last real verdict, so the NEXT
    # round announced itself as "the first on this node" and four genuinely closed findings vanished
    # from the delta (measured on the human door 2026-08-22). The node is still marked unverified
    # below; what is kept is the last thing anyone actually checked.
    # …but a round the checker DID run and that read nothing is the truth about THIS plan ("no verdict"), and
    # it replaces the last record: kept, that record — about a plan since changed — was read as current
    # …AND THE GOAL READING IS ITS OWN PART OF THE RECORD. The obligations belong to the goal text they were
    # mined from, and only a round that read the goal (mined or re-checked them) may change them. A round that
    # did not — no checker, an unreadable or incomplete verdict — stored an empty list stamped with the current
    # goal, and the next readable round, the goal "unchanged", re-checked an empty list: the gate opened on a
    # plan whose obligations nobody had read (critic rounds 7 and 8).
    _readings_carried(engine, critique, _node, _before, rec)
    # …AND THE PROGRESS BASELINE IS THE LAST ROUND THAT MEASURED. Compared against a round that read nothing, the
    # next review counted as having moved whatever it said, and the unproductive count reset (critic round 9).
    rec["measured"] = critique.semantic_covered is not None
    if not rec["measured"]:
        rec.update(_not_measured(_before, critique, used, n0))
        # …AND A ROUND THAT DID NOT MEASURE WRITES NOTHING OF THE READING: the record is carried as one value, its
        # stamps of what was read included, and only this round's silence is added. Half kept and half restored — the
        # parts' reading of a round whose root went silent, beside the open list of the round before — a part's old
        # goal's duty stood over its new goal's, and a stamp of what was not read became the base the next round
        # compared against (critics over 4a9e4358 and 6c8671a3)
        if _before:     # …the answers are not the reading: they carry by their own rule, below (`carried_disputes`)
            rec = {**{k: v for k, v in _before.items() if k != "disputes"}, **{k: rec[k] for k in _SILENCE if k in rec}}
    if draft:
        carried_findings(_before, rec)
    # …AND AN ANSWER STANDS WHILE ITS TEXT DOES: the argument answered a finding, not a round, and re-stated each round
    # it cost twenty runs to assemble one graph (tr-4, rdl) and ~125 repairs of the dev graph that never landed
    if _carried := carried_disputes(_before, rec):
        rec["disputes"] = _carried
    # …and a round the account's limit refused read nothing: stored, it erased the verdicts carried on an unchanged plan
    stored = bool(critique.gate_passed or critique.criteria_verdicts or critique.undecided_obligations
                  or not _before) and not refused_by_limit(calls_of(used)[n0:]) or draft      # …its findings carried
    if stored:
        engine._graph._storage.store_critique(node_id, json.dumps(rec))
    node = engine.graph.get_task(node_id)
    if node is not None:
        # …AND ONLY IF THE CHECKER ACTUALLY RAN. This said `True` unconditionally, three lines under
        # a comment of its own promising that "the node is still marked unverified below" for a round
        # gated out at Level 0 — the prose was right and the code did the other thing. So a review
        # that never checked anything, because the structure was too broken to check, marked the plan
        # verified: `review_decomposition` answered `gate_passed: false, execution_admitted: false`
        # and `get_review` answered `verified: true, execution_admitted: true` about the same node in
        # the same second, with `list_holes` naming the open hole beside them (HTTP door, wave 23,
        # 2026-09-03; reproduced here with a model that raises if it is called). `execution_admitted`
        # is the field this product tells an integrator to gate on, and enforcement held — the FSM
        # still refused the children — so what was broken is the READ, which is the one an outside
        # system trusts. A leaf and a node with no instrument keep `gate_passed=True`: there is
        # nothing for the checker to say about them, and that is a current answer, not a missing one.
        # A round that passed the gate has stored its own record (above), so what `verified` vouches for is
        # always this round's reading — a "no verdict" reading included, which the gate reads as not clean.
        # …and of the plan as it read it: one moved while the checker ran is not the plan this verdict is about
        engine._graph.update_task(node.id, verified=bool(critique.gate_passed) and (
            not _read or read_stamp(engine._graph, node) == _read["read_stamp"]))
    _log_critique(engine, critique)
    return critique


#: what a round that did not measure writes over the record it carries: that it was silent, why, and when
_SILENCE = ("measured", "cause", "baseline_findings", "semantic_covered", "semantic_findings", "gate_passed",
            "l0l1_failures", "model", "ts")


def _readings_carried(engine, critique: NodeCritique, node, before: dict, rec: dict) -> None:
    """Each reading onto `rec` (in place) — the goal's and the parts' —: this round's where it read it, else the
    record's as one value, its entries of every list with it (open, residue, background), so what it holds stays named
    while it stands. A round that did not measure writes nothing at all (`review_decomposition`)."""
    if critique.goal_read:
        if node is not None:
            rec.update(_goal_record(engine, node, critique.undecided_obligations, before or None))
    else:
        rec["goal_text"] = _goal_read_in(before)
        rec["goal_read"] = rec["goal_text"] is not None       # the reading carried is still a reading
        rec.pop("goal_key", None)
        rec.update({k: before[k] for k in ("goal_obligations", "deciders", "goal_key") if k in before})
        _entries_carried(before, rec, lambda g: "part" not in g, ("residue", "background"))
    if not critique.parts_read and before.get("parts_obligations"):     # …a root read as posed, its split standing
        rec["parts_obligations"] = before["parts_obligations"]
        _entries_carried(before, rec, lambda g: "part" in g, ("undecided_obligations", "residue", "background"))


def _entries_carried(before: dict, rec: dict, mine, keys) -> None:
    """`before`'s entries a reading not had this round holds (`mine`), after this round's own, under each of `keys`."""
    rec.update({k: [*(rec.get(k) or ()), *(g for g in before.get(k) or () if mine(g))] for k in keys})


def _not_measured(before: dict, critique: NodeCritique, llm, n0: int) -> dict:
    """What a round with no verdict keeps on its record: why it had none, and the last measured round's findings."""
    return {"cause": what_stopped(calls_of(llm)[n0:]) or critique.semantic_findings or (
                "no checker is set here" if llm is None else "the checker gave no reply that could be read"),
            **({"baseline_findings": progress_baseline(before)} if before else {})}


def draft_engine(engine=None) -> Engine:
    """A started engine a draft is written in — over `engine`'s project as it stands (`Overlay`: copied in, read
    through, never written), or over nothing — whose acts are the draft (`admission.DRAFTING`): its own review reads
    them, and the project's gate is met by the landing that brings them over (§11.5: "a split may be drafted and the
    battery run over the draft before issue")."""
    store = Overlay(engine._storage) if engine is not None else MemoryStorage()
    store.store_setting(DRAFTING, "1")
    e = Engine(store, HumanAgent(), llm=None, validate_signals=True, state_timeout=0, check_interval=3600)
    if engine is not None:     # …who works there is the project's, so its holds and its issuer's questions are too
        e.project_name, e.workforce, e.issuer_verbs = engine.project_name, engine.workforce, engine.issuer_verbs
        e.graph.roster = engine.graph.roster        # …and so is who of them is a machine (`users_plan` reads it there)
    e.start()
    return e


@contextlib.contextmanager
def drafting(engine=None):
    """`draft_engine`, stopped when the draft is read off it."""
    e = draft_engine(engine)
    try:
        yield e
    finally:
        e.stop()


def review_draft(engine, node_id: TaskId, llm=None, read=None) -> NodeCritique:
    """The review of the draft kept on `node_id` (`Engine.draft`), run where it is admitted over the project as it
    stands — an engine over it that writes nothing to it (`drafting`), so the review reads what the act leaves, its
    context and the earlier record with its answers included — and recorded with the draft it read (`Engine.draft_key`),
    which the bar compares (§11.5): the draft's own record (`review.draft_record_key`), the standing split's review left
    as it stands. A split is read by `critique_node`, a root as posed (`_root_reading`); `read`: a reading made elsewhere
    and taken as this one (a plan file's review). A review that could not be had — the checker refused, raised or
    unreadable — is recorded so, with its cause, its runs over the same draft counted (`no_verdict_runs`)."""
    draft, key, at = engine.draft(node_id), engine.draft_key(node_id), engine.drafts.pick(node_id)
    node, contract = engine.graph.get_task(node_id), draft[2].get("contract")
    split = node is not None and bool(engine.graph.get_active_children(node_id))
    read = read or (_split_and_its_root if split and (draft[0] == VERSION_DRAFT or contract is not None
                                                      and reads_less(node.spec, contract)) else
                    critique_node if draft[0] == SPLIT_DRAFT else _root_reading)
    was = the_drafts_review(engine._storage, at)

    def had(*a) -> NodeCritique:
        """The reading, or that it could not be had."""
        try:
            return read(*a)
        except Exception as e:                  # noqa: BLE001 — the checker's failure is the review's, never the act's
            log.warning("the review of %s could not be had", node_id, exc_info=True)
            return NodeCritique(str(node_id), gate_passed=True, semantic_findings=f"{type(e).__name__}: {e}")
    with drafting(engine) as scratch:
        if was:                  # …the draft's earlier review is its prior: its answers carry, its reading is reused
            scratch._storage.store_critique(node_id, json.dumps(was))
        scratch.admit_a_draft(draft)
        critique = review_decomposition(scratch, node_id, llm, read=had, draft=True)
        rec = scratch.get_critique(node_id)
    limited = refused_by_limit(calls_of(llm)) if not rec.get("measured") else False       # …lifts by itself: no run of it
    runs = (was.get("no_verdict_runs", 0) if was.get("draft_key") == key else 0) + (not rec.get("measured") and not limited)
    engine._storage.store_critique(TaskId(draft_record_key(at)), json.dumps(
        {**rec, "draft_key": key, "no_verdict_runs": runs, "at_creation": draft[0] != SPLIT_DRAFT and not split}))
    return critique


def not_had(engine, node_id: TaskId, cause: str) -> NodeCritique:
    """The review of the draft kept on `node_id`, recorded as one that could not be had, its cause said."""
    return review_draft(engine, node_id, read=lambda *_: NodeCritique(str(node_id), gate_passed=True, semantic_findings=cause))


def the_authorings_reading(rec: Optional[dict], left):
    """A root's reading as its authoring made it in the draft (`record_goal_reading`), taken where the root lands while
    what it read stands (`goal_key`): each node's goal is read once. `left`: the obligations the authoring's repairs left
    undecided. Else the root is read as posed (`_root_reading`)."""
    def read(engine, node_id: TaskId, llm=None) -> NodeCritique:
        """The reading taken, or made."""
        task = engine.graph.get_task(node_id)
        if not (rec or {}).get("goal_read") or rec.get("goal_key") != goal_key(task, goal_of(engine, task)):
            return _root_reading(engine, node_id, llm)
        short = tuple(g for g in rec.get("undecided_obligations") or () if g.get("obligation") in set(left))
        return NodeCritique(str(node_id), gate_passed=True, semantic_covered=not short, undecided_obligations=short,
                            goal_read=True, semantic_findings="\n".join(map(undecided_line, short)))
    return read


def _root_reading(engine, node_id: TaskId, llm=None) -> NodeCritique:
    """A root's criteria read against the person's words before its issue — its own goal's obligations no pinned check
    of its own criteria probes (FM-1.f, §8.3); nothing else is read of a packet not yet issued."""
    task = engine.graph.get_task(node_id)
    short = _undecided_obligations(engine, task, llm) if llm is not None else None
    if short is None:
        return NodeCritique(str(node_id), gate_passed=True)            # no verdict — never read as clean
    return NodeCritique(str(node_id), gate_passed=True, semantic_covered=not short, undecided_obligations=short,
                        goal_read=True, **_beside(short),
                        semantic_findings="\n".join([*map(undecided_line, short), *_beside_lines(short)]))


def _split_and_its_root(engine, node_id: TaskId, llm=None) -> NodeCritique:
    """A split whose root's contract it re-authors (§12.16): the split read, and the root's criteria with it."""
    split, root = critique_node(engine, node_id, llm), _root_reading(engine, node_id, llm)
    none = None in (split.semantic_covered, root.semantic_covered)
    return dataclasses.replace(
        split, semantic_covered=None if none else split.semantic_covered and root.semantic_covered,
        goal_read=root.goal_read, undecided_obligations=root.undecided_obligations + split.undecided_obligations,
        residue=root.residue + split.residue, background=root.background + split.background,
        closed=root.closed + split.closed,
        semantic_findings="\n".join(filter(None, (split.semantic_findings, root.semantic_findings))))


def _log_critique(engine, critique: NodeCritique) -> None:
    """Append a JSONL line per validation — the raw material for coverage curves."""
    path = getattr(engine, "_critique_log_path", None)
    if not path:
        return
    rec = {
        "ts": datetime.now().isoformat(),
        "node": critique.node_id,
        "gate_passed": critique.gate_passed,
        "l0l1_failures": list(critique.l0l1_failures),
        "semantic_covered": critique.semantic_covered,
        "insufficient": sum(1 for c in critique.criteria_verdicts
                            if c.get("verdict") == "insufficient"),
        "conflicts": len(critique.conflicts),
    }
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")


def _critique_leaf(engine, node_id: TaskId, llm=None) -> NodeCritique:
    """The same Level-2 question over the DEGENERATE plan: D(t)=∅ — "this goal is one unit of work".

    That is a claim like any other in the plan, and until it is checked it is the cheapest way to
    route around the method entirely: declare the goal atomic and no decomposition exists to review
    (observed live — a fresh agent took an issued 6-criteria goal straight to code). So a leaf is
    reviewed too, by its own question: do these acceptance criteria describe separable,
    independently-deliverable parts? A `separable` verdict names them as a partition of the criteria;
    an `atomic` verdict closes the check and the node executes as a leaf, which is a perfectly good
    answer — this is not a push to decompose (§2: inventing a pass-through child makes the plan
    WORSE). Advisory exactly like the decomposition checker: the agent fixes or disputes, contact
    decides (§9.9)."""
    nid = str(node_id)
    task = engine.graph.get_task(node_id)
    if llm is None or task is None:
        return NodeCritique(nid, gate_passed=True)   # no instrument — no verdict, never read as clean

    system = (Path(__file__).parent / "prompts" / "atomicity.md").read_text(encoding="utf-8")
    crits = _own_criteria(task)
    user = (f"# GOAL DECLARED ATOMIC (no decomposition)\n"
            f"**{task.spec.name or nid}**\n\n{task.spec.description}\n\n"
            f"## Acceptance criteria\n{crits}\n\n"
            f"Decide: one unit of work, or separable parts?")
    text = llm.complete(prompt=user + schema_instruction(ATOMICITY_SCHEMA), context=system)
    tag_stage(llm, Stage.L2_ATOMICITY)

    parsed = parse_structured(text or "", ATOMICITY_SCHEMA)
    if parsed is None:
        return NodeCritique(nid, gate_passed=True)   # no verdict — never read as clean
    # …AND THE SECOND QUESTION, which a leaf needs more than a decomposed node does: do THESE
    # criteria decide THIS goal? Measured 2026-08-21 by a person driving the doors: on a leaf whose
    # goal was "backs up and restores" under the single criterion "a file named backup.sh exists",
    # the atomicity checker wrote in its own reasoning that "whatever backup/restore functionality
    # it contains is unconstrained by any decidable criterion here" — and then returned `sufficient`
    # and admitted execution. It saw the gap, said it out loud, and let the node through, because
    # nothing was asking that question. A leaf is where the work happens and where nothing below it
    # can compensate for a thin contract (there is no child to carry it), so the check belongs here.
    short = _undecided_obligations(engine, task, llm)
    if short is None:  # the goal was not read — no verdict, never read as clean
        return NodeCritique(nid, gate_passed=True)
    if parsed["verdict"] == "atomic" and not short:
        return NodeCritique(nid, gate_passed=True, semantic_covered=True, goal_read=True, **_beside(short),
                            semantic_findings="\n".join(_beside_lines(short)),
                            criteria_verdicts=({"criterion": "atomicity", "verdict": CriticVerdict.SUFFICIENT,
                                                "why": parsed.get("why", "")},))
    if parsed["verdict"] == "atomic":
        return NodeCritique(
            nid, gate_passed=True, semantic_covered=False, undecided_obligations=short, goal_read=True,
            **_beside(short), semantic_findings="\n".join([*map(undecided_line, short), *_beside_lines(short)]),
            criteria_verdicts=({"criterion": "atomicity", "verdict": CriticVerdict.SUFFICIENT,
                                "why": parsed.get("why", "")},))
    concerns = parsed.get("concerns") or ()
    named = "; ".join(f"{c.get('name')} [{', '.join(c.get('criteria') or ())}]" for c in concerns)
    return NodeCritique(
        nid, gate_passed=True, semantic_covered=False, undecided_obligations=short, goal_read=True, **_beside(short),
        semantic_findings=f"[separable] {parsed.get('why', '')}" + (f" — concerns: {named}" if named else "")
        + "".join("\n" + x for x in [*map(undecided_line, short), *_beside_lines(short)]),
        criteria_verdicts=({"criterion": "atomicity", "verdict": "insufficient",
                            "why": f"{parsed.get('why', '')}" + (f" Concerns: {named}" if named else "")},))


def critique_node(engine, node_id: TaskId, llm=None) -> NodeCritique:
    """The L0/L1 STRUCTURAL gate (cached, O(1)) + the L2 CHECKER. A leaf or a structural CORRECTNESS
    failure ⇒ gate_passed=False (checker gated out — L2 presupposes structure). A structurally-clean
    non-leaf with an `llm` ⇒ ONE zero-tool call over the node's projection (the one canonical
    read): per parent criterion sufficient/insufficient/uncertain + FM-2 conflicts. A failed,
    absent or INCOMPLETE verdict ⇒ semantic_covered=None — never read as clean.

    "Structurally clean" means the SAME checks that admit a plan to execution: the whole Syntactic
    level less CHECK-3, which gates only the admission (CHECK-1, 1b, 2, 4, 5, 6 — §9.5, §11.5), read from `_EXEC_GATING_CHECKS` so the two gates
    cannot drift apart. The register and risk-node rows are on that level too (§9.2: "a decomposition
    without the register is incomplete by definition"), so a plan with an empty ACCEPTED_RISKS gets no
    Level-2 verdict and no execution — the hole is repaired, not routed around. What that costs is
    real and was measured (gating the register bought fabricated entries and churn), and it is a q_T
    defect with a name and an owner — an argument about incentives, not about whose rule this is.
    One definition of an admissible plan, used by both gates."""
    nid = str(node_id)
    children = engine.graph.get_active_children(node_id)  # cancelled tombstones are not part of the decomposition
    if not children:
        return _critique_leaf(engine, node_id, llm)
    checks = engine.get_checks(node_id)  # CACHED, O(1) — eager-fresh, not recomputed here
    failed = [c for c in checks if not c.passed and not c.skipped
              and c.check_name.startswith(_EXEC_GATING_CHECKS)]
    if failed:
        failures = tuple(f"{c.check_name} — {c.details}" if c.details else c.check_name for c in failed)
        return NodeCritique(nid, gate_passed=False, l0l1_failures=failures)

    task = engine.graph.get_task(node_id)
    if llm is None or task is None:
        return NodeCritique(nid, gate_passed=True)  # structurally clean; checker not run

    system = (Path(__file__).parent / "prompts" / "checker.md").read_text(encoding="utf-8")
    user = (f"# DECOMPOSITION LEVEL UNDER CHECK\n{engine.project(node_id)}\n\n"
            f"Assess EVERY parent criterion listed above — one entry each.")
    # SEVERAL READINGS ON THE FIRST CHECK, UNIONED — the same medicine the sufficiency half got, for
    # the same disease. Measured on the E3 arm 2026-08-22: with the contract no longer inflating (12
    # criteria, steady), the CHECKER still returned exactly one NEW finding per round, three rounds
    # running, and the run ended `l2_not_discharged` without writing code. One reading of a plan is
    # one sample of an assessment that varies; three, unioned, is the same discovery paid for in
    # parallel instead of in rounds. Later rounds read once: the plan has changed by then, and what
    # they check is the change.
    _prior = _prior_review(engine, task)
    # …AND WHAT THIS SAME PLAN HAS ALREADY SETTLED. A criterion ruled sufficient against a plan that
    # has not changed since is carried forward rather than re-asked (`_already_decided`): the gate
    # was non-monotone, which is what made discharging it feel like whack-a-mole.
    _decided = _already_decided(_prior, task, engine)
    # first = no reading of THIS plan yet: a record holding only the goal's reading (`record_goal_reading`) is not one
    parsed, verdicts, conflicts = _read_the_plan(llm, user, system, not (_prior or {}).get("criteria_verdicts"),
                                                 decided=_decided,
                                                 names=[c.name for c in task.spec.criteria])
    if parsed is None:
        return NodeCritique(nid, gate_passed=True)  # no verdict — never read as clean
    names = [c.name for c in task.spec.criteria]
    missing = set(names) - {v.get("criterion", "") for v in verdicts}
    if missing:  # incomplete per-criterion coverage of the verdict itself
        return NodeCritique(nid, gate_passed=True, criteria_verdicts=verdicts, conflicts=conflicts,
                            semantic_findings=f"checker verdict INCOMPLETE — unchecked criteria: "
                                              f"{', '.join(sorted(missing))}")

    # …each PART's criteria read against the person's words, all in one call; the node's own were read where it was posed
    short = _parts_undecided(engine, task, llm)
    if short is None:  # the parts were not read — the plan verdict alone is not a verdict on the split
        return NodeCritique(nid, gate_passed=True, criteria_verdicts=verdicts, conflicts=conflicts,
                            semantic_findings="the parts' obligations could not be read this round — no "
                                              "verdict; run the review again")
    gaps = [v for v in verdicts if v.get("verdict") != CriticVerdict.SUFFICIENT]
    # A CONFLICT WITH A SETTLED CHILD IS REPORTED, NOT GATED: a re-admission does not re-check what is settled (§11.5),
    # and no move of the decomposer drops or revises a DONE child (§12.14) — a split whose new child contradicts a DONE
    # one is contact refuting the settled child's claim, which the new child's own check decides. Gated, every honest
    # `add_child` added one more such conflict and the plan sat shut to the row's ceiling (GB_coreutils_tnql66996).
    # …only where a side is a settled CHILD of this node and no side is the node itself: a conflict with the node's own
    # criterion its issuer lifts (CHALLENGE, the node's own contract), and a settled side elsewhere in the graph is no
    # part of this split (critic over 2f8ddcc)
    reported = [c for c in conflicts if any(_settled(engine, x, nid) for x in c.get("between", ()))
                and not any(_side(x) == str(nid) for x in c.get("between", ()))]
    conflicts = tuple(c for c in conflicts if c not in reported)
    covered = not gaps and not conflicts and not short
    findings = "\n".join(
        ([] if covered else
         [f"[{v.get('verdict')}] {v.get('criterion')} — {v.get('why')}" for v in gaps]
         + [f"[conflict] {', '.join(c.get('between', ()))} — {c.get('why')}" for c in conflicts]
         + [undecided_line(g, by="its part's own pinned checks") for g in short])
        # …and what a reading set aside or a re-check closed: listed, so nothing leaves the gate unseen
        + _beside_lines(short)
        + [f"[reported, not gating — one side is settled] {', '.join(c.get('between', ()))} — {c.get('why')}"
           for c in reported]
        # …a deferral whose producers' results cannot change the part's split is the plan's defect, for its customer to
        # read (a plan may defer too much: it only waits); never the gate's, which reads whether the criteria entail
        + [f"[reported, not gating — a split deferred on nothing it needs] {d.get('part')} — {d.get('why')}"
           for d in parsed.get("deferrals") or ()
           # …only a part that does defer: a reading naming another reported a deferral the plan does not hold
           if engine.split_waits_on(TaskId(_side(str(d.get("part")))), standing=True)])
    return NodeCritique(nid, gate_passed=True, semantic_covered=covered,
                        semantic_findings=findings, criteria_verdicts=verdicts, conflicts=conflicts,
                        undecided_obligations=tuple(short), parts_read=True, **_beside(short),
                        parts_obligations=short.whole)


_side = side_id


def _beside(short: "_Reading") -> dict:
    """What a reading keeps beside its open findings, onto the record: the residue, the background it set aside, and
    the held findings it closed."""
    return {"residue": short.residue, "background": short.background, "closed": short.closed}


def _beside_lines(short: "_Reading") -> list[str]:
    """What a reading left open as a further instance of what a pin runs: shown, read at contact, gating nothing. No
    finding key: a condition misfiled here gates again only when the part's goal or a pin it was decided over is
    rewritten (the whole reading re-checked), or the issuer pins it. And how many sentences it set aside as background, each on the
    record: a convergence that cannot see what was dropped cannot show it converged, and a demand misfiled as background
    is caught only where it is listed."""
    return ([f"[residue — read at contact, not gating] {g.get('obligation')} — {g.get('admits')}" for g in short.residue]
            + [f"[background — obliges nothing, not gating] {len(short.background)} sentence(s) set aside, listed under "
               "`background` on the record"] * bool(short.background)
            + [f"closed: {g.get('obligation')} — by {', '.join(g.get('by') or ()) or 'the criteria as they stand'}"
               for g in short.closed])


def _settled(engine, said, nid) -> bool:
    """Does a conflict's side name a settled child of `nid`'s split?"""
    task = engine.graph.get_task(TaskId(_side(said))) if _side(said) else None
    return task is not None and str(task.parent_id) == str(nid) and task.state in (State.DONE, State.ABANDONED)


def _plan_generation(task) -> tuple:
    """What makes this a DIFFERENT plan: the node's revisions, plus the shape of its decomposition.

    A review checks a plan, and the same plan checked twice must not answer differently. The counter
    alone is not enough — a child added or remapped is a new plan whether or not the parent was
    revised — so the criteria and their coverage go into the stamp."""
    return (task.revisions,
            tuple(sorted(c.name for c in task.spec.criteria)),
            tuple(sorted((m.criterion_name, str(m.child_id))
                         for m in (task.criterion_mappings or ()))))


def _criterion_stamps(engine, task) -> dict:
    """What each parent criterion's sufficiency question is ABOUT: the criterion's own text, the
    children answering for it, and those children's criteria — NAME AND TEXT BOTH.

    The text half was missing and the docstring promised it. A child's criterion could be rewritten
    to anything at all while keeping its name, and the stamp did not move: `edit_criteria` honestly
    staled the review, the caller honestly re-ran it, and the re-run handed back the PREVIOUS
    verdict — whose stored rationale was then false about the graph it described. Measured on the CLI
    door (wave 25, 2026-09-05): a child's only criterion was replaced by "parse_kv exists and is
    callable" against a parent demanding three behaviours including two ValueError paths, and the
    review answered `sufficient` because "w25cli-kv's criterion is textually identical to the
    parent". Reproduced with "the developer has thought about parsing and feels reasonably
    confident" — same verdict, same sentence. Appending " (rev2)" to the PARENT's text forced a real
    re-derivation, which was immediately correct: the checker was capable, it was simply not asked.
    A gate that re-runs and returns a lie is worse than one that does not re-run.
    """
    # …AND THE PINNED CHECKS, since the checker judges them (prompts/checker.md): a child's pin swapped for `true`
    # under the same name and text carried `sufficient` forward on the swapped-out probe (critic over e379c65)
    pins = lambda c: json.dumps(sorted(map(probe_view, c.check or ()), key=str))
    # …over the split as it stands (§12.6): a pair onto a cancelled child is history a revision keeps (§11.5), and read
    # as coverage it carried a `sufficient` forward on a child no longer in the plan
    split, kids = standing_split(engine._graph, task)
    kids = {str(k.id): tuple(sorted((c.name, c.description, pins(c)) for c in k.spec.criteria)) for k in kids}
    out = {}
    for c in task.spec.criteria:
        covering = tuple(sorted(str(m.child_id) for m in split.criterion_mappings
                                if m.criterion_name == c.name))
        out[c.name] = [f"{c.description}\n{pins(c)}", list(covering),
                       [[k, list(kids.get(k, ()))] for k in covering]]
    return out


def _already_decided(prior: Optional[dict], task, engine=None) -> dict:
    """The criteria a PREVIOUS reading of this SAME plan ruled sufficient, by name.

    THE CHECKER WAS NON-MONOTONE, and that is what made the gate feel like whack-a-mole. Measured on
    the agent door 2026-08-22: `output_format_consistency_across_commands` was ruled sufficient
    TWICE with a stated reason, and after an edit that touched a different node's packaging criteria
    it came back insufficient with the opposite claim — three rounds, $0.86, and each round closing
    findings while opening others that had been true all along. A criterion already decided against
    an unchanged plan is not re-litigated; anything else — insufficient, uncertain, newly added, or
    any criterion at all once the plan changes — is checked afresh, which is where a checker's
    assessment belongs."""
    if not prior:
        return {}
    _sufficient = {str(v.get("criterion")): v for v in (prior.get("criteria_verdicts") or ())
                   if v.get("verdict") == CriticVerdict.SUFFICIENT}
    if engine is None:      # no graph to ask: fall back to the coarse whole-plan stamp
        return _sufficient if prior.get("plan_generation") == list(_plan_generation(task)) else {}
    _then, _now = prior.get("criteria_stamps") or {}, _criterion_stamps(engine, task)
    if not _then:           # a record written before stamps existed carries the old, coarser rule
        return _sufficient if prior.get("plan_generation") == list(_plan_generation(task)) else {}
    return {name: v for name, v in _sufficient.items()
            if name in _then and _still_entailed(_then[name], _now.get(name))}


def _still_entailed(then, now) -> bool:
    """Does a criterion's stamped `sufficient` still hold — identical stamp, or a STRENGTHENED plan?

    Identity was the whole rule, and it made the gate reopen certified criteria whenever a covering
    child gained anything: an integrator watched `constructor_input_validation` go sufficient →
    insufficient → sufficient across four rounds while the only edit was ADDING a criterion to the
    child that covers it, at ~4 minutes and ~$0.25 a round (HTTP door, wave 27, 2026-09-06 — "I
    would not promise a CI budget on it").

    Adding is not changing. The sufficiency question is whether ⋀criteria(children) ⊨ cᵢ (§9.6,
    CHECK-7), and a conjunction only ever gets stronger when a conjunct is added: if the children
    entailed the parent criterion before, they entail it with an extra criterion on one of them. So
    a stamp whose parent text is unchanged, whose covering set has not SHRUNK, and whose covering
    children's criteria are a superset of what was checked, carries its verdict forward.

    Everything else is checked afresh, and that is the point: a criterion REWORDED (same name, new
    text) or REMOVED weakens the conjunction, so the entailment has to be re-derived. Nothing here
    is a claim that the checker was right the first time — it is a claim about which edits can make
    an earlier `sufficient` wrong.
    """
    if then == now:
        return True
    if not isinstance(then, (list, tuple)) or not isinstance(now, (list, tuple)):
        return False
    if len(then) != 3 or len(now) != 3:
        return False
    then_desc, then_cov, then_kids = then
    now_desc, now_cov, now_kids = now
    if str(then_desc) != str(now_desc):          # the parent criterion itself was rewritten
        return False
    if not set(map(str, then_cov or ())) <= set(map(str, now_cov or ())):
        return False                             # a coverer was removed: fewer conjuncts, re-derive
    _now_by_kid = {str(k): {tuple(map(str, c)) for c in (cs or ())} for k, cs in (now_kids or ())}
    for kid, crits in (then_kids or ()):
        held = {tuple(map(str, c)) for c in (crits or ())}
        if not held <= _now_by_kid.get(str(kid), set()):
            return False                         # a child's criterion was reworded or dropped
    return True


_LABEL = re.compile(r"\s*V(\d+)[.:)]?(?:\s+(.*))?$", re.S)


def _named(said: str, names) -> str:
    """The node's criterion a checker's entry is about, BY ITS TEXT. The projection lists `name: description`, and a model
    that copied the whole line keyed every verdict by it: all eight criteria then read as unchecked, a complete verdict
    was stored as "no verdict", and those rounds counted toward closing the goal (AUTO haiku coreutils, 2026-10-11). A
    `V<n>` label in front of the text is read past here; what the number says is `_numbered`'s, over the whole reading."""
    names = list(names)
    m = _LABEL.match(said)
    for s in filter(None, (said, (m.group(2) or "").strip() if m else "")):
        if s in names:
            return s
        hit = [n for n in names if s.startswith(f"{n}:") or s.startswith(f"{n} (")]
        if len(hit) == 1:
            return hit[0]
    return said


def _numbered(entries, names: list) -> list:
    """A reading's entries keyed by the node's criteria. A reading that labels its entries `V<n>` is keyed by its numbers
    when its numbering is BORNE OUT BY ITS OWN TEXT — at least three entries whose text is the n-th name (alone, glossed or
    `name: …`), and none whose text is EXACTLY another criterion's name — else by the text alone (`_named`).
    A haiku checker labelled all 40 criteria of a root `V<n>`, glossing, cutting short and paraphrasing some: read by text,
    the verdict stood INCOMPLETE and the gate shut for two 4-minute rounds (GB_coreutils_tnq9d1176). Read by a number that
    beat an exact name, a doubt written on one criterion's name was credited to another and the gate passed over it
    (critic over e9e19d4) — so the numbering is trusted whole or not at all, never against the text."""
    names = list(names)
    labels = [_LABEL.match(str(v.get("criterion"))) for v in entries]
    nth = lambda m: names[int(m.group(1)) - 1] if m and 0 < int(m.group(1)) <= len(names) else None
    text = lambda m: (m.group(2) or "").strip()
    agree = [m for m in labels if (n := nth(m)) and (text(m) == n or text(m).startswith((f"{n}:", f"{n} (")))]
    # …another criterion named by its text, glossed or `name: …` too — save a cut-short n-th name, which reads as a longer
    # name's gloss (V35 of the row read as name40 + gloss): a glossed `V1 beta (stderr)` doubt keyed to alpha, alpha
    # settled, passed the gate over beta (critic over 076abfb)
    against = [m for m in labels if m and (t := _named(text(m), names)) in names and t != nth(m)
               and not (nth(m) or "").startswith(text(m))]
    if len(agree) >= 3 and not against and all(nth(m) for m in labels if m):
        out = [{**v, "criterion": nth(m)} if m else {**v, "criterion": _named(str(v.get("criterion")), names)}
               for v, m in zip(entries, labels)]
    else:
        out = [{**v, "criterion": _named(str(v.get("criterion")), names)} for v in entries]
    # …and an entry naming no criterion takes the ONE criterion whose name reads the same word for word (case,
    # punctuation and a plural `s` apart) and that no other entry answered: `invalid option or count exit 1` for
    # `… exits 1`, written so every reading, left the verdict INCOMPLETE round after round (GB_coreutils_tnqh4a016)
    answered = {o["criterion"] for o in out}
    form = lambda t: tuple(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", t.lower()))
    by_form = {}
    for n in names:
        by_form.setdefault(form(n), []).append(n)
    def same(o):
        """The entry keyed to the one unanswered criterion its text reads as, word form apart — else as it stands."""
        t = str(o["criterion"])
        if t in names:
            return o
        hit = by_form.get(form((m.group(2) or "") if (m := _LABEL.match(t)) else t), [])
        return {**o, "criterion": hit[0]} if len(hit) == 1 and hit[0] not in answered else o
    return [same(o) for o in out]


def _read_the_plan(llm, user: str, system: str, first_pass: bool, decided: Optional[dict] = None, names=()):
    """Read the decomposition once, or several times on the FIRST pass, and union what it doubts.

    Measured on the E3 arm 2026-08-22: with the contract no longer inflating (twelve criteria,
    steady), the checker still returned exactly one NEW finding per round for three rounds, and the
    run ended `l2_not_discharged` without a line of code written. One reading of a plan is one sample
    of an assessment that varies; a doubt raised by ANY reading is a doubt to answer. Later rounds read
    once — by then the plan has changed, and what they check is the change.

    Returns (first parsed answer, per-criterion verdicts with every reading's doubts folded in,
    conflicts)."""
    parsed, conflicts, gaps, answered, groundless = None, (), {}, {}, {}
    decided = decided or {}
    texts = readings(llm, max(1, CHECKER_READINGS) if first_pass else 1,
                     lambda: llm.complete(prompt=user + schema_instruction(CHECKER_SCHEMA), context=system),
                     Stage.L2_CHECKER)
    for text in texts:
        one = parse_structured(text or "", CHECKER_SCHEMA)
        if one is None:
            continue
        one = {**one, "criteria": _numbered(one.get("criteria") or (), list(names))}
        parsed = parsed or one
        for v in one.get("criteria") or ():
            name = str(v.get("criterion"))
            answered.setdefault(name, v)
            if name in decided:
                continue          # settled against this same plan; a re-reading does not reopen it
            if v.get("verdict") != CriticVerdict.SUFFICIENT and name not in gaps:
                gaps[name] = v
        conflicts += tuple(c for c in (one.get("conflicts") or ()) if c not in conflicts)
        # …and a deferral ANY reading found groundless, by part, as a doubt any reading raises is one to answer
        groundless.update({str(x.get("part")): x for x in one.get("deferrals") or () if isinstance(x, dict)})
    if parsed is None:
        return None, (), ()
    parsed = {**parsed, "deferrals": list(groundless.values())}
    # …OVER EVERY CRITERION ANY READING ANSWERED, not the first reading's list: a doubt reading 2 raised on a criterion
    # reading 1 left out was dropped, and once the criterion left out is asked for by name, one "sufficient" opened the
    # gate over it (critic over 184dff5)
    return (parsed, tuple(decided.get(n, gaps.get(n, v)) for n, v in answered.items()), conflicts)


def _prior_review(engine, task) -> Optional[dict]:
    """The last stored review of this node, or None — what the goal was read against before."""
    try:
        raw = engine._graph._storage.get_critique(task.id)
    except Exception:
        return None
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (ValueError, json.JSONDecodeError):
        return None


def record_goal_reading(engine, task, obligations) -> None:
    """Store a reading of the node's goal — the obligations it carries, mined by `_undecided_obligations` — as the node's
    review record, before any review: the plan's author asked the gate's own question, so the gate re-checks that list
    (`_still_undecided`) instead of mining the unchanged goal again. The plan itself is unread (no verdicts, unverified).
    Only where no review stands: over one, the open list replaced the whole reading, verdicts and disputes (critic over
    68a895d) — and that record already holds the goal's reading."""
    if _prior_review(engine, task) is not None:
        return
    engine._graph._storage.store_critique(task.id, json.dumps({
        **asdict(NodeCritique(str(task.id), gate_passed=False, undecided_obligations=tuple(obligations), goal_read=True)),
        **_goal_record(engine, task, obligations, None),
        "goal_text": goal_of(engine, task), "goal_key": goal_key(task, goal_of(engine, task)), "measured": False,
        "by": "authoring",
        "ts": datetime.now().isoformat(sep=" ", timespec="seconds")}))


def _to_recheck(engine, task, prior: dict) -> tuple[tuple, tuple]:
    """The obligations a re-check of an unchanged goal asks about, and the residue that stands beside them: those still
    open with the residue on record — or, where something that stood when the rest were decided is gone or changed
    (`_deciders`), every obligation the goal was read to carry, since what decided one may be what left, and no residue,
    for the re-check names it again. Kept to the open ones for good, an obligation a dropped child's pin had decided
    never came back while the goal text stood (critic over fe4a6fc, hole C). The open ones go as carried: one leaves
    only by being decided, never relabelled a further instance (`_decide`)."""
    open_ = tuple(prior.get("undecided_obligations") or ())
    whole = tuple(prior.get("goal_obligations") or ())
    if whole and not set(prior.get("deciders") or ()) <= set(_deciders(engine, task)):
        still = {g.get("obligation") for g in open_}
        return tuple({**g, "carried": True} if g.get("obligation") in still else g for g in whole), ()
    return open_, _own(prior, "residue")


def _own(prior: dict, k: str) -> tuple:
    """The node's own goal's entries of a record's list: a split's root record holds its parts' too (`_split_and_its_root`),
    and those are the parts path's to carry — carried here as well, each round doubled them."""
    return tuple(g for g in prior.get(k) or () if "part" not in g)


def _goal_record(engine, task, obligations, before: Optional[dict]) -> dict:
    """The goal reading's part of a node's record: every obligation the goal was read to carry — the fresh reading's, or
    the one carried while the goal text stands — and the deciders they were last judged against."""
    whole = ((obligations.whole if isinstance(obligations, _Reading) else tuple(obligations))
             if _goal_changed(before, task, goal_of(engine, task))
             else tuple((before or {}).get("goal_obligations") or (before or {}).get("undecided_obligations") or ()))
    return {"goal_obligations": [{"obligation": g.get("obligation", ""), "admits": _first_reading(g)} for g in whole],
            "deciders": _deciders(engine, task)}


def _goal_changed(prior: Optional[dict], task, goal: Optional[str] = None) -> bool:
    """Is the node's own GOAL text different from the one the obligations were mined out of?

    The sufficiency check asks a question ABOUT THE GOAL: what does this text require that no
    criterion decides. Its answer belongs to that text, not to the current plan — and re-asking it
    open-endedly after every criteria edit is what made it discover a fresh corner each round.
    Measured to its conclusion on the E3 arm 2026-08-21: twenty-six rounds on one root, the contract
    grown to fifty-one criteria, $19.44 spent on the gate, and NOT ONE executor call — the run died
    before any code was written. When the goal has not moved, later rounds re-check the obligations
    already named instead of mining the text again."""
    if prior is None or (read := _goal_read_in(prior)) is None:
        return True
    # keyed by what the reading reads (`goal_key`: the scope exclusions with the text); a record older than the key, by text
    goal = task.spec.description if goal is None else goal
    return prior["goal_key"] != goal_key(task, goal) if prior.get("goal_key") else str(read) != str(goal)


def _goal_read_in(rec: dict) -> Optional[str]:
    """The goal text a stored record READ, or None when it read none. A record older than `goal_read` is
    taken as unread: a round that read nothing was stamped with the goal all the same, and one whose goal
    reading failed looks exactly like a clean one — taken as read, either opened the gate (critic rounds 9,
    10). The cost is one fresh reading of the goal per node, once, after the upgrade. So is a record without the whole
    reading (`goal_obligations`): it held only what was still open, and what it had decided was lost for good (critic
    over f417836)."""
    if not rec.get("goal_read") or "goal_obligations" not in rec:
        return None
    return rec.get("goal_text")


#: One assessment over a FIXED list — the later rounds of a node whose goal has not changed.
STILL_SCHEMA = {
    "type": "object",
    "properties": {"decided": {"type": "array", "items": {"type": "string"}},
                   "open": {"type": "array", "items": {"type": "object", "properties": {
                       "n": {"type": "string"}, "admits": {"type": "string"},
                       "kind": {"type": "string", "enum": list(KINDS)}}, "required": ["n", "admits"]}},
                   "decided_by": {"type": "array", "items": {"type": "object", "properties": {
                       "n": {"type": "string"}, "by": {"type": "array", "items": {"type": "string"}}},
                       "required": ["n"]}}},
    # `open` is asked for, not required: an answer naming only what is decided still re-checks the list (a required field
    # turned it into "not re-checked"), and the stale first reading is then said to be stale
    "required": ["decided"],
}


#: obligations one deciding call is asked about — a goal read alone carries hundreds (c_compiler: ~300), and one haiku call
#: over all of them left 287 open where the same plan's next reading left 43 (2026-10-31)
DECIDE_BATCH = 20


def _still_undecided(engine, task, llm, prior: tuple, *, stage: Stage = Stage.UNDECIDED_OBLIGATIONS,
                     part: bool = False) -> "_Reading":
    """`_decide` over the obligations in batches of DECIDE_BATCH, at once where the provider allows: those still open
    that gate, what is left open as a further instance under `residue` (`KINDS`), and under `closed` each held finding
    this round decided, with what decided it.

    CLOSING IS NO EASIER THAN FINDING. A finding held open (`carried`) that one deciding call rules decided is asked
    again until SUFFICIENCY_READINGS calls — the samples a reading takes to find — have all ruled it so; one that says
    open keeps it open. Closed on one call, 6 held findings of the dev graph went, of which by hand 3 were decided, 2
    not and 1 in half (md_issuer_rule_twice, ortho_rest_1117; critic over 6c8671a3)."""
    staged(f"checking what the plan decides of {len(prior)} obligation(s) of the goal")
    key, by = (lambda g: (g.get("part"), g.get("obligation"))), {}

    def decide(gs) -> list:
        """One deciding sample over `gs`, batched; what it ruled decided, and by which pins, kept in `by`."""
        outs = fan(llm, [gs[i:i + DECIDE_BATCH] for i in range(0, len(gs), DECIDE_BATCH)],
                   lambda b: _decide(engine, task, llm, b, part=part), stage)
        for o in outs:
            for k, pins in o.by.items():
                by.setdefault(k, set()).update(pins)
        return [g for o in outs for g in o]
    left = decide(list(prior))
    closing = [g for g in prior if g.get("carried") and key(g) not in {key(x) for x in left}]
    for _ in range(max(1, SUFFICIENCY_READINGS) - 1):
        if not closing:
            break
        again = decide(closing)
        left += again
        closing = [g for g in closing if key(g) not in {key(x) for x in again}]
    out = _Reading(g for g in left if gates(g))
    out.residue = tuple(g for g in left if g.get("kind") == FURTHER)
    out.closed = tuple({**g, "by": sorted(by.get(key(g), ()))} for g in closing)
    return out


#: What the re-check asks: whether a pinned check probes what the obligation's own words name — never whether no result
#: could get past the pins. No finite set of checks excludes a class without bound, so that question had one answer, and
#: every round named a fresh form of one ban for a new criterion and a new part: 11 rounds, 77 minutes, 19 parts from 9,
#: no work started (coreutils, 2026-11-03). What a check does not reach is its residue (§8.4), read at contact (§3.5).
_DECIDE_ASK = ("For EACH numbered obligation decide one thing only: does a pinned check of the criteria as they now "
               "stand — the node's own and its split's — probe every clause the obligation's own words name, a check "
               "in words counting for the obligation its criterion's `asked` quotes? {pins} A "
               "ban is a clause like any other: a check that refuses the thing it forbids decides it, and another "
               "disguise of that thing is the check's residue. Answer with the numbers of the obligations that are now "
               "decided (`decided`) with, for each, the names of the pinned checks or criteria that probe it "
               "(`decided_by`), and for each one still undecided (`open`) its number and the clause of its own "
               "words no pinned check probes, with its `kind`. Name nothing new: what the goal carries was enumerated "
               "when it was read, and this round is about what the criteria decide. ")


def goal_of(engine, task) -> str:
    """The GOAL a node's Level-2 reading reads (FM-1.f, §8.3): where the person sets it (`Engine.persons_words`) his
    words — the goal as given, then the request and his words at the go and on revisions, each once —, for the plan's
    goal may narrow what he asked and completeness is checked against what he asked; elsewhere its description, its
    issuer's words."""
    words = engine.persons_words(task) if engine is not None else None
    return "\n\n".join(dict.fromkeys(w for w in words if str(w).strip())) if words else task.spec.description


def _decide(engine, task, llm, prior: tuple, part: bool = False) -> tuple[dict, ...]:
    """Which of the obligations already named are STILL not decided by this node's criteria.

    A cheap assessment over a fixed list, instead of another open-ended reading of the goal. It
    cannot invent an obligation — new ones arrive only when the goal text itself changes — which is
    the point: the gate asks its question once and then checks whether the answers have been met.
    A ⊥ here keeps the list as it stood, because "the check could not run" is not "the gap closed".
    """
    if not prior:
        return _Reading()
    listed = "\n".join(f"{i + 1}. " + (f"[{g['part']}] " if part else "") + str(g.get("obligation", ""))
                       for i, g in enumerate(prior))
    split = "" if part else _split_criteria(engine, task)
    user = ((_parts_decided_by(engine, task, prior) if part else
             f"# THE NODE: {task.id}\n\n# GOAL\n{goal_of(engine, task)}\n\n"
             f"# ITS CRITERIA NOW\n{_own_criteria(task) or '- (none)'}\n\n"
             + (f"# THE CRITERIA OF ITS SPLIT (its children's, with their pinned checks)\n{split}\n\n" if split else "")
             + _inputs_section(engine, task))
            + f"# THE GOAL'S OBLIGATIONS, AS ITS READING NAMED THEM\n{listed}\n\n"
            + _DECIDE_ASK.format(pins=PINS_DECIDE) + KINDS_ASK)
    def _not_rechecked(why: str) -> tuple:
        """⊥ IS NOT "STILL OPEN". The list stands — a check that could not run closes nothing — but
        the reader must be able to tell an assessment from a silence. Two doors reported these
        obligations as "frozen at the first reading" (wave 26, 2026-09-06) with no way to see
        whether the round had re-checked them at all."""
        log.warning(f"re-checking the undecided obligations on {task.id}: {why} — the list stands "
                    f"unchanged, and each finding says it was not re-checked")
        return _Reading({**g, "carried": True, "rechecked": False, "first_reading": _first_reading(g),
                      "admits": (f"(NOT RE-CHECKED this round — {why}. This obligation stands as it "
                                 f"was named when the goal was first read; that is a silence, not a "
                                 f"finding that your fix failed. Run the review again.) "
                                 + _first_reading(g))} for g in prior)

    try:
        text = llm.complete(prompt=user + schema_instruction(STILL_SCHEMA),
                            context="You assess whether stated criteria decide stated obligations. "
                                    "Nothing else.")
        parsed = parse_structured(text or "", STILL_SCHEMA)
    except Exception:
        log.warning(f"re-checking the undecided obligations failed on {task.id}", exc_info=True)
        return _not_rechecked("the checker did not answer")
    if parsed is None:
        return _not_rechecked("the checker's answer could not be read")
    done = {str(n).strip() for n in (parsed.get("decided") or ())}
    # …AND A CARRIED FINDING DOES NOT CARRY ITS OLD ARGUMENT. The DECISION here is current — these
    # obligations are still undecided by the criteria as they now stand — but the `why`/`admits`
    # text was written against the criteria as they stood when the goal was first read. A tester was
    # told "No criterion mentions tests at all" while a criterion named `pytest_suite_runs_green` was
    # in the set, because the argument enumerated the pre-edit contract (CLI door, 2026-09-02). The
    # user acts on the text, so the text may not assert a state of the graph it has not re-read.
    # an obligation the same answer gives a counter-example for stays open, whatever its `decided` says (critic over 076abfb)
    done -= {str(o.get("n", "")).strip() for o in (parsed.get("open") or ())
             if isinstance(o, dict) and str(o.get("admits", "")).strip()}
    _kept = tuple((i, g) for i, g in enumerate(prior, 1) if str(i) not in done)
    decided_by = {str(o.get("n", "")).strip(): [str(x) for x in o.get("by") or ()]
                  for o in (parsed.get("decided_by") or ()) if isinstance(o, dict)}
    # …AND WHAT IS STILL MISSING, READ NOW. Told only "still undecided" over the first reading's argument — written
    # against criteria long since added — a haiku issuer restated the same root criterion ten times under ten names
    # while the one clause no pin probed (the diagnostic on stderr: every pin sent stderr to /dev/null) was never named
    # to it (GB_coreutils_tnq9d1176). The current counter-example is the finding; the first reading rides behind it.
    now = {str(o.get("n", "")).strip(): str(o.get("admits", "")).strip()
           for o in (parsed.get("open") or ()) if isinstance(o, dict)}
    # …and what it is, as THIS answer says (`KINDS`): one it names no kind for gates
    kind = {str(o.get("n", "")).strip(): str(o.get("kind") or "") for o in (parsed.get("open") or ()) if isinstance(o, dict)}
    # …and one already open leaves only by being decided, never by a relabel: a pin added that runs the behaviour but not
    # the condition the goal names (load) let a re-check call it a further instance, and adding a pin re-checks only
    # the open list — gone to residue, nothing would name it again while the goal stands (critic over the design)
    out = _Reading({**g, "carried": True, "rechecked": True, "first_reading": _first_reading(g),
                  # …and it files none as background: that is the goal reader's call, made before (`_undecided_obligations`)
                  "kind": FURTHER if not g.get("carried") and kind.get(str(i)) == FURTHER else "",
                  # …and with a current counter-example, the first reading is not shown at all: "only cat and sort are
                  # pinned", false for an hour, was what the issuer kept answering (critic over e9e19d4)
                  "admits": (f"(RE-CHECKED against the criteria as they stand now and still not decided by them — "
                             f"a NEW pinned check of the clause it names closes it.) "
                             + (f"Still admitted now: {now[str(i)]}" if now.get(str(i))
                                else "The argument below is the FIRST reading of the goal and does not describe "
                                     "the contract as it stands: " + _first_reading(g)))} for i, g in _kept)
    out.by = {(g.get("part"), g.get("obligation")): decided_by.get(str(i), ()) for i, g in enumerate(prior, 1)
              if str(i) in done}
    return out


def _parts_decided_by(engine, task, prior) -> str:
    """What decides the obligations of a split's PARTS (`prior`, each with its `part`): the person's words over the
    split, and each part named there with its goal and ITS OWN criteria — the one set its reading, its record and its
    answers read (`review._about`: a part's deciders are its own criteria), never its own split's: a grandchild's pin
    whose rewrite nothing tracks would decide what no re-check could reopen (critic over the design)."""
    parts = [k for i in dict.fromkeys(str(g["part"]) for g in prior) if (k := engine.graph.get_task(TaskId(i)))]
    blocks = "\n\n".join(f"## PART {k.id}\n{k.spec.description}\n"
                         + ("\n".join(criterion_blocks(k.spec.criteria)) or "- (none)") for k in parts)
    files = input_files([c for k in parts for c in k.spec.criteria])
    return (f"# THE PERSON'S WORDS\n{persons_words_above(engine, task)}\n\n# THE SPLIT OF {task.id}\n\n"
            f"# THE PARTS, EACH WITH ITS OWN CRITERIA NOW\n{blocks}\n\n"
            + (f"# THE FILES THOSE PINNED CHECKS FEED (`{{inputs}}`, each once)\n{files}\n\n" if files else "")
            + "Each obligation below is its [part]'s, decided by that part's own criteria alone.\n\n")


def _first_reading(g: dict) -> str:
    """The obligation's argument as the goal's first reading wrote it — a carried finding's `admits` is that text
    behind this round's note, and prefixing the stored text again stacked one note per round (four, measured)."""
    return str(g.get("first_reading", g.get("admits", "")))


#: What a criterion decides, said to BOTH obligation readers — the first reading and the re-check. Said to the first
#: alone, the re-check read the prose and cleared an unprobed clause the first had named (critic, measured 2/2).
PINS_DECIDE = ("A criterion's run is its PINNED CHECKS, listed under it: where a criterion has pinned checks it decides "
               "only what they probe — a clause its own wording names that no pinned check probes is undecided. A "
               "behaviour its pins DO probe is decided: \"any …\" / \"every …\" over it is the pins' sample, its residue "
               "read when the work is validated, never an undecided obligation. A pinned check IN WORDS (no command: "
               "its validator performs it) decides an obligation its criterion's `asked` — the goal's words the "
               "criterion states, shown under it — quotes: no command decides such a requirement, and the validator's "
               "performing that check is its run.")


def criterion_blocks(criteria, tag: str = "") -> list[str]:
    """Each criterion with its pinned checks, one block apiece — what a criterion decides is what its pins probe (A1(i)),
    and a reader shown only the prose counted a clause no pin probes as decided (critic over e379c65)."""
    return [f"- {tag}{c.name}: {c.description}" + (f"\n    asked: «{c.asked}»" if c.asked else "")
            + "".join("\n" + l for l in pinned_lines(map(probe_view, c.check or ()), "    ")) for c in criteria]


def _split_blocks(engine, task) -> list[str]:
    """The criteria of the node's split — each MAPPED active child's, with its pinned checks. A goal obligation a child's
    pinned check probes is decided: joint sufficiency is carried by the children (§2.4, Thm 1), and the parent's
    validation re-runs the mapped parts' pins on the integrated result (`parts_procedure`); an unmapped DONE child's pins
    it never runs (critic over fe4a6fc). Judged on the root's own pins alone, the gate opened 16–55 "undecided" findings
    on plans that reached held-out 1.0, 85–90 % of all it found (scratchpad/gatecal, 2026-10-31)."""
    return [b for k in _mapped_kids(engine, task) for b in criterion_blocks(k.spec.criteria, f"[{k.id}] ")]


def _mapped_kids(engine, task) -> list:
    if engine is None:
        return []
    mapped = {str(m.child_id) for m in task.criterion_mappings}
    return [k for k in engine.graph.get_active_children(task.id) if str(k.id) in mapped]


def _split_criteria(engine, task) -> str:
    return "\n".join(_split_blocks(engine, task))


def _inputs_section(engine, task) -> str:
    """The files the deciding pins feed, each once — what a probe over a `{inputs}` file decides is in the file."""
    files = input_files(list(task.spec.criteria) + [c for k in _mapped_kids(engine, task) for c in k.spec.criteria])
    return f"# THE FILES THOSE PINNED CHECKS FEED (`{{inputs}}`, each once, by the name its check gives it)\n{files}\n\n" \
        if files else ""


def _own_criteria(task) -> str:
    return "\n".join(criterion_blocks(task.spec.criteria))


def _deciders(engine, task) -> list[str]:
    """What can decide the node's goal obligations — its own criteria and its split's, each with its pins — as digests.
    An obligation once decided stays decided while every one of these still stands: a pin added decides more, never
    less. One gone or changed — a child dropped or unmapped, a pin rewritten — may have been what decided it."""
    return sorted(hashlib.sha256(b.encode()).hexdigest()[:16] for b in criterion_blocks(task.spec.criteria) + _split_blocks(engine, task))


def undecided_of(engine, task, llm, obligations) -> tuple[dict, ...]:
    """Of `obligations` — a reading the node's record does not hold, such as what a customer's notes on a plan require —
    those no pinned check of the node's criteria or its split probes, decided as the gate decides the goal's own."""
    return _still_undecided(engine, task, llm, tuple(obligations))


#: what a customer's notes are, read for what they require: a note on a PLAN asks the plan to change, and only what it
#: requires of the delivered result is a duty a pinned check can decide — read as a goal, «fix only this input, keep
#: every other check» became duties no check of the work decides, and every note came back NOT ANSWERED (in_chat, haiku,
#: 2026-11-17: undecided 0 → 2 → 5)
NOTES = ("# THE GOAL — what the delivered result is\n{goal}\n\n# THE CUSTOMER'S NOTES ON THE PLAN FOR IT\n{notes}\n\n"
         "These notes ask the plan to change. Name every demand on the DELIVERED RESULT the notes themselves state — "
         "what the work must do or produce, an output included — whether or not the goal says it too, each with the "
         "result that would break it; the goal is shown so you know what the result is, and nothing the notes do not "
         "say is listed. A directive about the plan's own text — which criterion, check or input to change or keep, a "
         "hash, how a declaration is written, what else stays as it was — is answered by the plan's change and is no "
         "demand. Notes with no demand on the result give an empty list.")


def goal_obligations(llm, goal: str, notes: str = "") -> list:
    """The obligations a goal carries, each with the result that would break it — read from the goal alone, with the
    gate's own question, before any plan exists (the authoring's first fold takes them as its findings); given `notes`,
    what the customer's notes on a plan for that goal require of its result (`NOTES`). [] where the reading did not run
    or parse: no list is no claim that the goal carries none."""
    return _obligations_read(llm, goal, notes) or []


def _obligations_read(llm, goal: str, notes: str = "") -> Optional[list]:
    """`goal_obligations`' reading — None where it did not run or parse."""
    system = (Path(__file__).parent / "prompts" / "undecided.md").read_text(encoding="utf-8")
    user = (f"# THE NODE: {ROOT_ID}\n\n" + (NOTES.format(goal=goal, notes=notes) if notes else
            f"# GOAL\n{goal}\n\n# DECLARED SCOPE EXCLUSIONS (deliberate absences — never obligations)\n- (none "
            f"declared)\n\nName every obligation of the GOAL, each with the result that would break it.")
            + schema_instruction(UNDECIDED_SCHEMA))
    try:
        parsed = parse_structured(llm.complete(prompt=user, context=system) or "", UNDECIDED_SCHEMA)
    except Exception:       # a reading that could not run names nothing; the caller falls back to its search
        return None
    return None if parsed is None else list(parsed.get("gaps") or ())


#: a split's parts read against the person's words: per part, what its goal obliges that no pin of its own probes
PARTS_SCHEMA = {
    "type": "object",
    "properties": {"gaps": {"type": "array", "items": {
        "type": "object",
        "properties": {"part": {"type": "string"}, "obligation": {"type": "string"}, "admits": {"type": "string"},
                       "kind": {"type": "string", "enum": list(KINDS)}},
        "required": ["part", "obligation", "admits"]}}},
    "required": ["gaps"],
}


def persons_words_above(engine, task) -> str:
    """The person's recorded words over `task` or the nearest node above it he set (`goal_of`); its own description
    where he set none."""
    t = task
    while t is not None and not engine.persons_words(t):
        t = engine.graph.get_parent(t.id)
    return goal_of(engine, t or task)


def _parts_undecided(engine, task, llm) -> Optional["_Reading"]:
    """Each unsettled part's obligations — its goal read with the person's recorded words above the split — that no
    pinned check of its own criteria probes (FM-1.f, §8.3). Each obligation is named with its part (`[part] …`), so two
    parts' findings are two keys; with `whole`, each part's whole reading on record, `residue`, what was left open
    as a further instance of what a pin runs (`KINDS`), and `background`, what was set aside as obliging nothing. None where the reading did not run or parse — no verdict, never
    read as clean.

    THE NODE PATH'S DISCIPLINE, CARRIED TO THE PARTS. Asked at once for what each part's pins do NOT decide, the reading
    named a narrower obligation each round its criteria were edited — 23 of the 29 new findings of the dev graph's last
    round, every one on a part its repair had edited (scratchpad/devgraph/l2_convergence_1205.md). What a goal obliges
    is the goal text's (FM-1.f), so it is read as a node's own goal is (`_undecided_obligations`): every part's goal
    ALONE, without the pins — a reading shown the plan leaves out what the plan decides, and nothing names it once its
    decider leaves (critic over f417836) — all the parts in one call, SUFFICIENCY_READINGS such calls unioned;
    then decided against each part's own criteria (`_decide`). While a part's goal and the person's words stand its
    reading stands: the open list is re-checked where its criteria only grew, the whole reading where one it was decided
    over changed or left."""
    kids = [k for k in sorted(engine.graph.get_active_children(task.id), key=lambda k: str(k.id))
            if k.state not in (State.DONE, State.ABANDONED)]
    if not kids:
        return _Reading()
    words, prior = persons_words_above(engine, task), _prior_review(engine, task) or {}
    heard, now = digest(words), review_read(engine._graph, task)["children"]
    on_record, same, grew, recheck = _parts_standing(prior, now, heard)
    fresh = [k for k in kids if str(k.id) not in on_record]
    read_now, back = _parts_read(engine, task, words, fresh, llm) if fresh else ({}, ())
    if read_now is None:
        return None
    _still_open(prior, now, heard, read_now)
    asked = tuple({**g, "part": i} for i, gs in [*recheck.items(), *read_now.items()] for g in gs)
    left = _still_undecided(engine, task, llm, asked, part=True) if asked else _Reading()
    if any(g.get("rechecked") is False for g in left):
        return None   # …a deciding call that did not answer is no verdict: kept as the reading, nothing would re-check it
    named = lambda g: {**g, "obligation": f"[{g['part']}] {_bare(g, g['part'])}"}
    reading = _Reading([g for g in prior.get("undecided_obligations") or () if g.get("part") in same]
                       + [named(g) for g in left])
    reading.residue = tuple([g for g in prior.get("residue") or () if g.get("part") in same | grew]
                            + [named(g) for g in left.residue])
    reading.closed = tuple(named(g) for g in left.closed)
    reading.background = tuple([g for g in prior.get("background") or () if g.get("part") in same | set(recheck)]
                               + list(back))
    obligations = {**{i: p.get("obligations") or [] for i, p in on_record.items()}, **read_now}
    reading.whole = tuple({"part": i, "obligations": list(obligations[i]), "goal": now[i]["goal"],
                           "criteria": now[i]["criteria"], "words": heard} for i in sorted(obligations))
    return reading


def _was_open(prior: dict, i: str) -> list:
    """Part `i`'s findings open on the record, in its own words and carried: one leaves only by being decided."""
    return [{**g, "obligation": _bare(g, i), "carried": True}
            for g in prior.get("undecided_obligations") or () if g.get("part") == i]


def _parts_standing(prior: dict, now: dict, heard: str) -> tuple[dict, set, set, dict]:
    """Which parts' readings stand (`on_record`): each entry carries what it was read and decided over — its goal, the
    person's words, its criteria — so a round that read nothing, carrying the readings whole, neither resets them nor
    becomes the base a pin is compared to. Of those: `same` (nothing moved), `grew` (criteria only added: the open list
    re-checked, what was decided stays decided, its residue stands), and `recheck` {part: what to ask} — for a pin
    rewritten or gone, the whole reading, the open ones as open."""
    on_record = {i: p for p in prior.get("parts_obligations") or () if (i := str(p["part"])) in now
                 and p.get("words") == heard and p.get("goal") == now[i]["goal"]}
    same, grew, recheck = set(), set(), {}
    for i, p in on_record.items():
        was, crit = p.get("criteria") or {}, now[i]["criteria"]
        if crit == was:
            same.add(i)
        elif all(crit.get(n) == v for n, v in was.items()):
            recheck[i] = _was_open(prior, i)
            grew.add(i)
        else:
            opened = {g["obligation"]: g for g in _was_open(prior, i)}
            recheck[i] = [opened.get(g["obligation"], g) for g in p.get("obligations") or ()]
    return on_record, same, grew, recheck


def _still_open(prior: dict, now: dict, heard: str, read_now: dict) -> None:
    """What was open on a part with no reading of its own on record, whose goal and the person's words stood when the
    parts were last READ, asked again beside its fresh reading (`read_now`, in place): an open finding leaves only by
    being decided. Read afresh without it, the goal-alone reading — coarser than one shown the pins — named none of the
    17 part findings the live records held open on five dev-graph splits, labelled real among them #43, #46, #60, #101,
    #102 (2026-12-05). Only a parts-read record is a base: a round that read nothing stamps `read` with what it did not
    read, and an old goal's obligation would enter the new goal's list (critic over 4a9e4358)."""
    held = {str(p["part"]) for p in prior.get("parts_obligations") or ()}
    stood = (((prior.get("read") or {}).get("children") or {})
             if prior.get("parts_read") and prior.get("parts_words") == heard else {})
    for i in read_now:
        if i not in held and (stood.get(i) or {}).get("goal") == now[i]["goal"]:
            merged = []
            for g in [*_was_open(prior, i), *read_now[i]]:
                _fold(merged, g)
            read_now[i] = merged


def _parts_read(engine, task, words: str, kids, llm) -> tuple[Optional[dict], tuple]:
    """Every obligation of each part's goal, read ALONE — no criterion shown — with the person's words above the split,
    all the parts in one call (the author's cost rule: seven parts are not seven reads), SUFFICIENCY_READINGS such calls
    unioned and folded by their words within a part (`_fold`): {part: [{obligation, admits}]}, every part read named
    even where it obliges nothing, and what the readings set aside as background, each with its part. (None, ()) where
    no reading parsed."""
    system = (Path(__file__).parent / "prompts" / "parts.md").read_text(encoding="utf-8")
    parts = "\n\n".join(f"## PART {k.id}\n{k.spec.description}" for k in kids)
    prompt = (f"# THE PERSON'S WORDS\n{words}\n\n# THE SPLIT OF {task.id}\n{task.spec.description}\n\n# ITS PARTS\n"
              f"{parts}\n\nName, for each part, every obligation of its goal, each with the result that would break it."
              + schema_instruction(PARTS_SCHEMA))
    ids = {str(k.id) for k in kids}
    out, back, any_read = {i: [] for i in ids}, {i: [] for i in ids}, False
    staged(f"reading {len(kids)} part(s) against the person's words")

    def _one():
        try:
            return parse_structured(llm.complete(prompt=prompt, context=system) or "", PARTS_SCHEMA)
        except Exception:
            log.warning(f"the parts reading failed on {task.id}", exc_info=True)
            return None
    for parsed in readings(llm, max(1, SUFFICIENCY_READINGS), _one, Stage.UNDECIDED_OBLIGATIONS):
        any_read = any_read or parsed is not None
        for g in (parsed or {}).get("gaps") or ():
            if (i := str(g.get("part"))) in ids:      # …history, motive, cost, a hold: no duty, set aside and listed
                _fold((back if g.get("kind") == BACKGROUND else out)[i],
                      {"obligation": str(g.get("obligation", "")), "admits": str(g.get("admits", ""))})
    return (out, tuple({**g, "part": i} for i in sorted(back) for g in back[i])) if any_read else (None, ())


def _bare(g: dict, part: str) -> str:
    """An obligation's own words, without the `[part] ` its finding is named by."""
    o = str(g.get("obligation", ""))
    return o[len(part) + 3:] if o.startswith(f"[{part}] ") else o


def heard_obligations(engine, task, llm, said: str) -> Optional[tuple]:
    """What the person's words at a go over a reviewed plan oblige that no pinned check of its criteria decides — Level
    2's goal-obligation reading (§9.1) over those words alone, against the criteria as written: the demands on the result
    the words state (`NOTES`), then those the criteria leave undecided (`_still_undecided`). Whether words add an
    obligation is a completeness reading, never a list of words: () where they state none — an approval in any
    phrasing —; None where the reading did not run, which is no claim of none."""
    asked = _obligations_read(llm, task.spec.description, said)
    if not asked:
        return asked if asked is None else ()
    return _still_undecided(engine, task, llm, tuple(asked))


def _undecided_obligations(engine, task, llm, *, stage: Stage = Stage.UNDECIDED_OBLIGATIONS) -> Optional[tuple[dict, ...]]:
    """Obligations of the node's OWN goal that no pinned check its validation runs decides — its own criteria's, or a
    mapped child's on the delivered product (FM-1.f, §8.3).

    A separate call against its own prompt rather than a question bolted onto the checker's,
    deliberately: the checker's verdict is what the E3 measurement reads, and its provenance stays
    one unchanged thing.

    None on failure — a check that could not run names no gap. That is a ⊥, not a clean bill, and
    it is why the caller keeps its own fail-closed rule for the checker: this one may not manufacture
    findings, and it may not be read as proof there are none.

    SEVERAL INDEPENDENT READINGS, UNIONED (`config.SUFFICIENCY_READINGS`). The check was discovering
    its objections serially: eight review rounds on one graph, ~20 minutes and ~$1.50, findings
    7→5→2→2→1→1→1→0, each round naming a fresh obligation out of a NEW reading of the same goal text
    (measured on the MCP door 2026-08-21). Every finding was true — what cost was the shape of the
    loop, and a user with less patience stops at round three and starts disputing correct findings.
    Sampling the same reading N times and taking the union pays for that discovery in parallel
    instead of in rounds. Same prompt, same schema: this is the harness, not a rewrite of the
    question. Duplicates are folded by the obligation's own words.
    """
    system = (Path(__file__).parent / "prompts" / "undecided.md").read_text(encoding="utf-8")
    excluded = "\n".join(f"- {x}" for x in task.spec.scope) or "- (none declared)"
    # THE GOAL ALONE: the list is the goal's, read without the plan. Asked for what the plan does NOT decide, the reading
    # left out what it did, and once its decider left the plan nothing could name it again (critic over f417836)
    goal = goal_of(engine, task)
    user = (f"# THE NODE: {task.id}\n\n# GOAL\n{goal}\n\n"
            f"# DECLARED SCOPE EXCLUSIONS (deliberate absences — never obligations)\n{excluded}\n\n"
            f"Name every obligation of the GOAL, each with the result that would break it.")
    prior = _prior_review(engine, task)
    if not _goal_changed(prior, task, goal):
        # THE GOAL HAS NOT MOVED, so the obligations it carries have not either. What CAN have
        # changed is whether the node's criteria now decide them, and that is what this round asks —
        # about the list already on record, not about the text again.
        asked, kept = _to_recheck(engine, task, prior)
        found = _still_undecided(engine, task, llm, asked, stage=stage)
        found.residue, found.background = kept + found.residue, _own(prior, "background")
        return found
    prompt = user + schema_instruction(UNDECIDED_SCHEMA)
    staged("reading the goal's obligations")
    out, back, read = [], [], False
    def _one():
        try:
            return parse_structured(llm.complete(prompt=prompt, context=system) or "", UNDECIDED_SCHEMA), True
        except Exception:
            log.warning(f"undecided-obligations check failed on {task.id}", exc_info=True)
            return None, False    # one reading that could not run is not a verdict about the others
    for parsed, ran in readings(llm, max(1, SUFFICIENCY_READINGS), _one, stage):
        if not ran:
            continue
        read = read or parsed is not None
        for gap in (parsed.get("gaps") or ()) if parsed else ():
            _fold(back if gap.get("kind") == BACKGROUND else out, gap)
    # NO READING PARSED IS ⊥, NOT "NO GAPS": returned as `()`, it counted as clean and was stored as the goal's
    # reading — the gate opened, and every later round re-checked the empty list (critic round 9)
    if not read:
        return None
    # …AND DECIDED AGAINST THE PLAN, as every later round decides: its criteria, its split's pins and the files they feed
    # (named only by `name@hash`, a probe's SQL read as deciding nothing — `NOT BETWEEN`, 3 reads of 3). Shown the files,
    # the reading itself listed what the pins do not probe, 125 obligations for 45 (c_compiler, haiku, 2026-10-31). The
    # whole reading rides along to the record (`_goal_record`).
    still = _still_undecided(engine, task, llm, tuple(out), stage=stage) if out else _Reading()
    found = _Reading(still)
    found.whole, found.residue, found.background, found.closed = tuple(out), still.residue, tuple(back), still.closed
    return found


def _fold(found: list, gap: dict) -> None:
    """One reading's finding into the union of the readings, by the obligation's own words (`_same_obligation`).

    FOLDED, NOT DROPPED. The threshold is a heuristic and it can be wrong, so the other reading's wording rides along
    with the finding it was folded into: a caller who thinks they are two obligations can see both, and one who does
    not is handed one finding instead of three (2026-08-21)."""
    words = _obligation_words(gap.get("obligation", ""))
    if not words:
        return
    same = next((g for g in found if _same_obligation(words, _obligation_words(g.get("obligation", "")))), None)
    if same is None:
        found.append(gap)
    elif gap.get("obligation") not in (phrasings := same.setdefault("also_phrased", [])):
        phrasings.append(gap.get("obligation"))


class _Reading(tuple):
    """The obligations still open, with `whole`: every one the goal was read to carry, `residue`: what was left open
    as a further instance of what a pin runs (`KINDS`), read at contact, and `background`: what the reading set aside
    as obliging nothing — listed, so what was dropped is seen."""
    whole: tuple = ()
    residue: tuple = ()
    background: tuple = ()
    closed: tuple = ()
    by: dict = {}


# Words that carry no obligation on their own — dropped before two findings are compared, so
# "a README exists" and "a README is provided" are one obligation rather than two.
_NOISE = frozenset("a an the is are be to of and or that it its this for with as by on in exists "
                   "provided present available must should shall does do".split())


def _obligation_words(text) -> frozenset:
    """The obligation's content words, for comparing two phrasings of one requirement."""
    cleaned = "".join(c if c.isalnum() or c in "-_ " else " " for c in str(text).lower())
    return frozenset(w for w in cleaned.split() if w not in _NOISE and len(w) > 1)


def _same_obligation(a: frozenset, b: frozenset) -> bool:
    """Two findings naming ONE requirement in different words.

    Measured 2026-08-21 while checking the multi-reading union: three readings of one goal returned
    "CLI invoked as `python -m linestat FILE`", "package structure runnable as `python -m linestat
    FILE`" and "package is invocable as `python -m linestat FILE`" — one obligation, three phrasings,
    and exact-text dedup let all three through. Handing a caller the same gap three times is a cost
    the union has no business adding. Jaccard over content words, at the threshold that separated
    those from genuinely different obligations in that sample. Folded findings keep the other
    wording under `also_phrased` — the threshold may be wrong, and nothing is dropped on its word.

    CONTAINMENT counts too, and it is the case a ratio cannot see: "a README exists" against "README
    documenting the package" shares every word of the shorter one and scores 0.33, because the longer
    phrasing simply says more ABOUT the same obligation. One naming inside the other is the same
    requirement, at two levels of detail."""
    if not (a and b):
        return False
    if a <= b or b <= a:
        return True
    return bool(a & b) and len(a & b) / len(a | b) >= 0.4