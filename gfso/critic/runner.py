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

import ast
import contextlib
import dataclasses
import difflib
import functools
import hashlib
import itertools
import json
import logging
import re
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from gfso.adapters.agents.human import HumanAgent
from gfso.adapters.llm.structured import parse_structured, retry_suffix, schema_instruction
from gfso.adapters.storage.memory import MemoryStorage
from gfso.adapters.storage.overlay import Overlay
from gfso.config import CHECKER_READINGS, SUFFICIENCY_READINGS
from gfso.core.graph.model import root_of, standing_split
from gfso.core.graph.projection import input_files, pinned_lines, probe_view
from gfso.core.graph.review import (DEMANDED, DOCUMENTS_NAMED, HALF_READ, REPLACED, SET_ASIDE, SPLIT, carried_disputes, carried_findings, digest, digested, draft_record_key, finding_keys,
                                    deciders, goal_key, grown, pool_labels, progress_baseline, read_stamp, pool_named,
                                    obliges, review_read, sentence_state, sentences_of as _sentences, side_id, text_on,
                                    undecided_key, undecided_line, undecided_text, witness_pool, SETTLED)
from gfso.core.graph.review import EITHER, FURTHER, NO_ANSWER, STILL_ADMITTED, TWICE, clauses_of as _clauses_of, joined_clauses, owed as _owed, pieces_of, said as _said, untold as _untold
from gfso.core.protocol.invariants import as_demanded
from gfso.core.protocol.procedure import EXACT_READ, OUTPUT_READ
from gfso import store
from gfso.core.types import CriticVerdict, PlaceUnavailable, Stage, State, TaskId
from gfso.executions import turns_execution
from gfso.past import start_of
from gfso.engine import Engine
from gfso.engine.admission import DRAFTING, ROOT_DRAFT, SPLIT_DRAFT, VERSION_DRAFT, reads_less, the_drafts_review
from gfso.engine.drafts import on
from gfso.engine.validation import _EXEC_GATING_CHECKS
from gfso.adapters.llm.stats import calls_of, fan, readings, refused_by_limit, tag_stage, what_cut, what_stopped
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
KINDS = ("unprobed_condition", FURTHER, "background")
BACKGROUND = KINDS[2]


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

#: AN OBLIGATION'S CLAUSES, EACH WITH ITS OWN FALSIFIER, FIXED FROM THE TEXT ALONE — what a held finding's closing is
#: tested against (`_witnessed`). One example per obligation was what the decomposer was shown, and a pin aimed at that
#: example always refuted it: «the reply carries the refusal AND its reason», a pin for the refusal only, closed with
#: the reason never probed (critic over L2_CLOSING_DESIGN). Read with the goal, never with a pin: a falsifier drawn
#: against the pins as they stand is the loop `_DECIDE_ASK`'s «name nothing new» stops.
CLAUSES = {"type": "array", "items": {"type": "object", "properties": {
    "clause": {"type": "string"}, "admits": {"type": "string"}}, "required": ["clause", "admits"]}}
CLAUSES_ASK = (" Split each obligation into its `clauses` — one behaviour or condition each, every one its words name "
               "(an obligation of one behaviour is one clause) — each with its own `admits`: a result that breaks that "
               "clause alone and keeps the others. A clause is what the RESULT must be or do — never how it is to be "
               "checked: «held by a test», «checked beyond the sample», «a test verifies it» name no behaviour of the "
               "result, and are no clause. `admits` is read alone, without its clause: it names what it is about. And it names "
               "ONE result: alternative outcomes («X, or Y» — lifted or refused, accepted or rejected) are two clauses, "
               "each its own `admits`, for no pin refuses a result that may be either; one state named by a set of words "
               "(«the file is missing or empty») is one result.")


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
                           "kind": {"type": "string", "enum": list(KINDS)}, "clauses": CLAUSES},
            "required": ["obligation", "admits"]}},
    },
    "required": ["gaps"],
}

#: what a reading of the person's words answers: a verdict for EVERY numbered sentence of his, its findings each with the
#: ONE sentence that states it, which earlier sentences the numbered ones replace or withdraw, and the start of each command
#: his words give for the result, copied: a copy is checked against his text by its letters (`_read_words`). The verdict is asked, never
#: read off the findings: counted as a vote, a finding citing a sentence of plain history put it to him as a question
WORDS_SCHEMA = {
    "type": "object",
    "properties": {
        "sentences": {"type": "array", "items": {
            "type": "object",
            "properties": {"n": {"type": "string"}, "reads": {"type": "string", "enum": ["demand", "background"]},
                           "why": {"type": "string"}},
            "required": ["n", "reads"]}},
        "gaps": {"type": "array", "items": {
            "type": "object",
            "properties": {"sentence": {"type": "string"}, "obligation": {"type": "string"}, "admits": {"type": "string"},
                           "clauses": CLAUSES},
            "required": ["sentence", "obligation", "admits"]}},
        "replaces": {"type": "array", "items": {
            "type": "object",
            "properties": {"n": {"type": "string"}, "by": {"type": "string"},
                           "as": {"type": "string", "enum": ["replaced", "withdrawn"]}, "why": {"type": "string"}},
            "required": ["n", "by", "as"]}},
        "starts": {"type": "array", "items": {
            "type": "object",
            "properties": {"n": {"type": "string"}, "start": {"type": "string"}},
            "required": ["n", "start"]}},
    },
    "required": ["sentences", "gaps", "starts"],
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
#: …and its question, asked of a written leaf here and of a goal's words before its plan (`loop._reads_as_a_leaf`)
ATOMICITY_PROMPT = Path(__file__).parent / "prompts" / "atomicity.md"


def review_decomposition(engine, node_id: TaskId, llm=None, read=None, draft: bool = False) -> NodeCritique:
    """L2 validate — the STRUCTURAL gate (cached L0/L1, eager-fresh) + the causal-correctness
    CHECKER. Stores the critique as the validation record + sets verified=True.
    Lives HERE, not on Engine: the critic pulls decompose/adapters, and the engine imports core
    only (the mechanical layer gate) — the engine is an argument, not a host. An act held for this review
    (`Engine.draft`) is reviewed as drafted (`review_draft`) — there with `draft`: what its last review found stands where
    the change did not touch it (`review.carried_findings`), and a round that could not be had is on its record."""
    used = llm or engine._llm
    if engine.drafts.pick(node_id) is not None:          # …a held act is read where it is named (`Drafts.read`)
        return review_draft(engine, node_id, used, read)
    n0 = len(calls_of(used))          # this round's calls only: the engine's provider carries every earlier one
    _was = engine.graph.get_task(node_id)
    # what this round reads, stamped before it reads: an edit landing while the checker runs is one it did not read
    _read = {"read": review_read(engine._graph, _was), "read_stamp": read_stamp(engine._graph, _was),
             "goal_key": goal_key(_was, goal_of(engine, _was)),
             "parts_words": digest(persons_words_above(engine, _was)),
             "texts": _texts(engine, _was)} if _was is not None else {}
    critique = _with_clauses_pinned(engine, _was, _with_goal_answers(engine, _was, (read or critique_node)(
        engine, node_id, used)), used)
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
    rec["measured"] = critique.semantic_covered is not None and not critique.unread
    if not rec["measured"]:
        rec.update(_not_measured(_before, critique, used, n0))
        # …AND A ROUND THAT DID NOT MEASURE WRITES NOTHING OF THE READING: the record is carried as one value, its
        # stamps of what was read included, and only this round's silence is added. Half kept and half restored — the
        # parts' reading of a round whose root went silent, beside the open list of the round before — a part's old
        # goal's duty stood over its new goal's, and a stamp of what was not read became the base the next round
        # compared against (critics over 4a9e4358 and 6c8671a3)
        # …the answers are not the reading: they carry by their own rule (`carried_disputes`)
        if _before and not critique.unread:
            rec = {**{k: v for k, v in _before.items() if k != "disputes"}, **{k: rec[k] for k in _SILENCE if k in rec},
                   **({"goal_reading": _with_read(_before, critique)} if critique.goal_reading else {})}
    _carried_over(_before, critique, rec, _node, draft)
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


def _carried_over(before: dict, critique: NodeCritique, rec: dict, node, draft: bool) -> None:
    """What of the record `before` stands beside what the round `critique` read, onto its record `rec` (in place): the
    findings no move of it closed, its owner's claims and answers — and the outcome, over them all."""
    if rec["measured"] or critique.unread:
        rec["ended"] = list(critique.ended)
        _left(before, rec)
        # …an owner's claim waits on its finding's witness while it is open; one closed or ended has been heard
        # …and one witnessed since it was made has been heard: the finding says what the witness found
        still = {finding_key(g): str(g.get("witnessed") or "") for g in rec["undecided_obligations"]}
        rec["claims"] = {k: c for k, c in (before.get("claims") or {}).items()
                         if k in still and still[k] < str(c.get("ts") or "")}
    # …A ROUND ONE OF ITS READINGS GAVE NO ANSWER IN RECORDS WHAT THE OTHERS DEMANDED, and is no verdict (`_united`)
    if PLAN in critique.unread:
        _doubts_kept(before, rec, node)
    if draft:
        carried_findings(before, rec, bool(critique.unread))
    # …AND AN ANSWER STANDS WHILE ITS TEXT DOES: the argument answered a finding, not a round, and re-stated each round
    # it cost twenty runs to assemble one graph (tr-4, rdl) and ~125 repairs of the dev graph that never landed
    if _carried := carried_disputes(before, rec, bool(critique.unread)):
        rec["disputes"] = _carried
    if rec.get("measured"):
        rec["semantic_covered"] = _covered(critique, rec)
    elif rec.get("unread"):     # …this round's, or one before it that a silent round carries: its demands hold by name
        rec.update(semantic_covered=covered_where(not finding_keys(rec, exclude_disputed=False), True), silent=True)


def _doubts_kept(before: dict, rec: dict, node) -> None:
    """Every doubt of the plan the record `before` holds that this round names not, onto `rec` (in place): a round one of
    whose readings of the plan gave no answer ends none (`_united`)."""
    named = {c.name for c in node.spec.criteria} - {v.get("criterion") for v in rec["criteria_verdicts"]}
    rec["criteria_verdicts"] = [*rec["criteria_verdicts"], *(
        v for v in before.get("criteria_verdicts") or ()
        if v.get("criterion") in named and v.get("verdict") != CriticVerdict.SUFFICIENT)]
    rec["conflicts"] = [*rec["conflicts"], *(c for c in before.get("conflicts") or () if c not in rec["conflicts"])]


def _covered(critique: NodeCritique, rec: dict) -> bool:
    """COVERED IS THE RECORD'S, NOT THE ROUND'S: a reading this round did not make — the node's own goal's, carried over a
    split read as it stands — holds the admission with every finding it leaves open and unanswered, as a fresh one would
    (§11.5); one answered holds nothing, and the record says so to every reader (the page) — also where this round read
    the goal and found it open still: a round short of its answered obligations alone is covered."""
    only_open = critique.undecided_obligations and not rec["conflicts"] and all(
        v.get("verdict") == CriticVerdict.SUFFICIENT for v in rec["criteria_verdicts"])
    return bool(rec["semantic_covered"] or only_open) and all(
        undecided_key(g) in (rec.get("disputes") or {}) for g in rec["undecided_obligations"])


def _with_goal_answers(engine, task, critique: NodeCritique) -> NodeCritique:
    """`critique` with its owner's not_demanded answers to the node's own goal held against his words said since each was
    given (`_answers_read`), where its round did not read the goal (a split read as it stands) — off the reading on
    record, which holds what each of his utterances obliges: an act of his is read once."""
    if task is None or critique.goal_read or critique.semantic_covered is None:
        return critique
    rec = _prior_review(engine, task) or {}
    return dataclasses.replace(critique, answers_read=critique.answers_read + _answers_read(
        rec, {"goal"}, utterances(engine, task), _stated_by(engine, task, rec.get("goal_obligations") or (),
                                                            _goal_reading_in(rec).get("sentences") or ())))


def _with_clauses_pinned(engine, task, critique: NodeCritique, llm) -> NodeCritique:
    """`critique` with what the node's own criteria state that no pin of their own refuses (`unpinned_clauses`): at a
    split each such criterion found insufficient, the clauses named — the split's to secure; at an atomic goal each clause
    residue read at contact (§8.3), as the goal's own unchecked words are; a criterion whose clauses gave no answer said
    so, read again next round. What was read is kept (`clauses_read`): a criterion whose text stands is not read again.
    A round with no verdict reads nothing here."""
    if task is None or llm is None or critique.semantic_covered is None:
        return critique
    read = unpinned_clauses(engine, task, llm, [(str(task.id), c) for c in task.spec.criteria],
                            {**((_prior_review(engine, task) or {}).get("clauses_read") or {}), **(critique.clauses_read or {})},
                            Stage.L2_CHECKER)
    unread = [f"[not read — its clauses gave no answer; read again next review] {c.name}" for c in task.spec.criteria
              if c.check and c.description.strip() and criterion_digest(c) not in read]
    left = {c.name: xs for c in task.spec.criteria if (xs := [x for x in read.get(criterion_digest(c)) or ()
                                                             if not x["pinned"]])}
    if not engine.graph.get_active_children(task.id):
        residue = tuple({"obligation": f"criterion {n}: {x['clause']}", "admits": x["admits"], "kind": FURTHER, "criterion": n}
                        for n, xs in left.items() for x in xs)
        return dataclasses.replace(critique, clauses_read=read, residue=critique.residue + residue,
                                   semantic_findings="\n".join(filter(None, [critique.semantic_findings,
                                                                             *map(residue_line, residue), *unread])))
    found = {n: "its description states what no pin of its own refuses — " + "; ".join(
        f"«{x['clause']}» (a result that {x['admits']} passes every pin of it)" for x in xs)
        + ": pin each where the words it states ask it, else cut it from the description" for n, xs in left.items()}
    was = {v.get("criterion"): v for v in critique.criteria_verdicts}
    verdicts = [{**v, "verdict": "insufficient", "why": f"{v.get('why', '')} {found[n]}".strip()} if (n := v.get("criterion")) in found
                else v for v in critique.criteria_verdicts] + [
        {"criterion": n, "verdict": "insufficient", "why": why} for n, why in found.items() if n not in was]
    return dataclasses.replace(critique, semantic_covered=critique.semantic_covered and not found,
                               criteria_verdicts=tuple(verdicts), clauses_read=read,
                               semantic_findings="\n".join(filter(None, [critique.semantic_findings, *(
                                   f"[insufficient] {n} — {why}" for n, why in found.items()), *unread])))


#: what a round that did not measure writes over the record it carries: that it was silent, why, and when
_SILENCE = ("measured", "cause", "baseline_findings", "semantic_covered", "semantic_findings", "gate_passed",
            "l0l1_failures", "model", "ts")


def _texts(engine, task) -> dict:
    """The texts this round's findings are read from (`review.text_of`): the node's goal — the person's words where he
    sets it, else its description, one digest per utterance — and scope, his words above the split, each part's goal
    and scope. What a not_demanded answer judged, and stands on (`review._moved`)."""
    return {"goal": {"words": [digest(u) for u in utterances(engine, task)], "scope": list(task.spec.scope)},
            "above": [digest(u) for u in utterances_above(engine, task)],
            "parts": {str(k.id): {"goal": digest(k.spec.description), "scope": [str(x) for x in k.spec.scope]}
                      for k in engine.graph.get_active_children(task.id)}}


def _readings_carried(engine, critique: NodeCritique, node, before: dict, rec: dict) -> None:
    """Each reading onto `rec` (in place) — the goal's and the parts' —: this round's where it read it, else the
    record's as one value with its state, so what it holds stays named while it stands; the record's flat lists then
    derived from them (`_flat`). A round that did not measure writes nothing at all (`review_decomposition`)."""
    whole = rec.pop("goal_whole", None)
    if critique.goal_read:
        if node is not None:
            rec.update(_goal_record(engine, node, critique.undecided_obligations, before or None, whole))
        rec["goal_reading"] = critique.goal_reading or _from_lists(critique, lambda g: "part" not in g)
    else:
        rec["goal_text"] = _goal_read_in(before)
        rec["goal_read"] = rec["goal_text"] is not None       # the reading carried is still a reading
        rec.pop("goal_key", None)
        rec.update({k: before[k] for k in ("goal_obligations", "deciders", "goal_key", "goal_words", "goal_scope")
                    if k in before})
        rec["goal_reading"] = _with_read(before, critique)
    if not critique.parts_read:     # …a root read as posed, its split standing
        rec["parts_obligations"] = _parts_in(before)
    else:                           # …each part read, with its state; one a reading listed with no entry of its own, too
        listed = {str(g["part"]) for _, flat in _STATE for g in getattr(critique, _ATTR[flat]) or () if g.get("part")}
        rec["parts_obligations"] = [p if "open" in p else {**p, **_from_lists(critique, lambda g, i=str(p["part"]): g.get("part") == i)}
                                    for p in [*critique.parts_obligations,
                                              *({"part": i} for i in sorted(listed - {str(p["part"]) for p in critique.parts_obligations}))]]
    _flat(rec)


#: the lists of a reading's state, as each reading keeps them and as the record's flat view names them
_STATE = (("open", "undecided_obligations"), ("residue", "residue"), ("background", "background"), ("closed", "closed"))


#: the critique's attribute each flat list is read from
_ATTR = {"undecided_obligations": "undecided_obligations", "residue": "residue", "background": "background",
         "closed": "closed"}


def _from_lists(critique: NodeCritique, mine) -> dict:
    """A reading's state from what a critique listed — the entries `mine` picks of each of its lists."""
    return {own: [g for g in getattr(critique, _ATTR[flat]) or () if mine(g)] for own, flat in _STATE}


def _of_state(mine: dict) -> "_Reading":
    """A node's own goal reading back from its state on record (`_own_reading`)."""
    out = _Reading(mine.get("open") or ())
    out.residue, out.background, out.closed = (tuple(mine.get(k) or ()) for k in ("residue", "background", "closed"))
    out.words = _words_of(mine)
    return out


#: what of a review a reading may leave unread, by its name on the record (`NodeCritique.unread`)
PLAN, GOAL, PARTS = "plan", "goal", "parts"


def unread_said(unread) -> str:
    """Why a round whose readings of `unread` did not all answer is no verdict."""
    return f"a reading of the {' and of the '.join(unread)} gave no answer that could be read"


def _half_read(mine: dict) -> bool:
    """Is the goal reading `mine` one that a reading of its round gave no answer to (`_united`): read again over itself."""
    return bool(mine.get("unread") or any(s.get("partly") for s in mine.get("sentences") or ()))


def _own_reading(short: "_Reading") -> dict:
    """A node's own goal reading's state, as a reading of it left it — of a goal the person sets, with the utterances
    read, each of his sentences with its votes, and the findings no sentence of his was named for (`_WORDS`)."""
    return {"open": list(short), "residue": list(short.residue), "background": list(short.background),
            "closed": [*short.closed_before, *short.closed], **({"unread": True} if short.unread else {}), **short.words}


#: what a goal reading keeps of the person's words beside its findings: the ids read, his sentences, the unplaced findings
_WORDS = ("read", "sentences", "unplaced")


def _words_of(reading: Optional[dict]) -> dict:
    """The part of a goal reading that is of the person's words (`_WORDS`)."""
    return {k: reading[k] for k in _WORDS if k in (reading or {})}


def _with_read(before: dict, critique: NodeCritique) -> dict:
    """The goal reading on `before`, with the utterances a round that read no goal says are none of its to read: a plan
    given whole, admitted by its go, is stood on every word said by then (`tools_llm._admitted_by_its_go`)."""
    mine, more = _goal_reading_in(before), (critique.goal_reading or {}).get("read")
    return mine if more is None else {**mine, "read": list(dict.fromkeys([*(mine.get("read") or ()), *more]))}


def _goal_reading_in(rec: dict) -> dict:
    """The node's own goal reading's state on `rec` — for a record older than it, its entries no part owns."""
    if (rec or {}).get("goal_reading") is not None:
        return rec["goal_reading"]
    return {mine: [g for g in (rec or {}).get(flat) or () if "part" not in g] for mine, flat in _STATE}


def _parts_in(rec: dict) -> list:
    """Each part's reading on `rec` with its state — for an entry older than it, its part's entries of the flat lists."""
    return [p if "open" in p else {**p, **{mine: [g for g in (rec or {}).get(flat) or () if g.get("part") == str(p["part"])]
                                         for mine, flat in _STATE}}
            for p in (rec or {}).get("parts_obligations") or ()]


def _flat(rec: dict) -> None:
    """The record's flat lists — what the gate and the page read — from each reading's own: the node's goal's, then each
    part's. Derived, never read back by a reading: two readings writing one list each had to filter the other's out, and
    the split root's re-check missed the filter, asked its parts' findings against deciders that cannot decide them, and
    its gate never cleared (A2, critic over f6b8ec36). Beside them in the residue, what the node's own criteria state that
    no pin refuses (`_with_clauses_pinned`, each by its `criterion`): the round's own, no reading's."""
    gr, parts = rec.get("goal_reading") or {}, rec.get("parts_obligations") or ()
    own = [g for g in rec.get("residue") or () if g.get("criterion")]
    rec.update({flat: [*(gr.get(mine) or ()), *(g for p in parts for g in p.get(mine) or ())] for mine, flat in _STATE})
    rec["residue"] += own


def _left(before: dict, rec: dict) -> None:
    """NOTHING LEAVES THE OPEN LIST UNLISTED: every finding open on `before` is open on `rec`, closed (with what closed
    it) or ended (with why). One that left by no move is a defect of the round that lost it: logged, and kept open where
    it stood — fail-closed — under `lost`, which a test reads (docs/notes/L2_CLOSING_DESIGN.md §5)."""
    if not (lost := _lost(before.get("undecided_obligations"), rec.get("node_id"),
                          *(rec.get(k) or () for k in ("undecided_obligations", "closed", "ended")))):
        return
    parts = {str(p["part"]): p for p in rec.get("parts_obligations") or ()}
    for g in lost:
        where = parts.get(str(g.get("part"))) if g.get("part") else None
        (where if where is not None else rec.setdefault("goal_reading", {"open": []})).setdefault("open", []).append(g)
    _flat(rec)
    rec["semantic_covered"] = False         # …and the gate holds on it: kept open is still open


def _lost(held, node, *moved) -> list[dict]:
    """Of the findings `held` open before a round, those none of the lists `moved` it left holds — a defect of the round:
    logged, and each kept open by the caller, `lost`."""
    at = {finding_key(g) for gs in moved for g in gs}
    if out := [{**g, "lost": True} for g in held or () if finding_key(g) not in at]:
        log.error("the open findings %s left the review of %s by no move: kept open", [finding_key(g) for g in out], node)
    return out


def _not_measured(before: dict, critique: NodeCritique, llm, n0: int) -> dict:
    """What a round with no verdict keeps on its record: why it had none, and the last measured round's findings."""
    return {"cause": what_stopped(calls_of(llm)[n0:]) or what_cut(calls_of(llm)[n0:]) or (
                unread_said(critique.unread) if critique.unread else critique.semantic_findings) or (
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
    as it stands. A split is read by `critique_node`, a root as posed (`_root_reading`), with the split it is posed with
    (`read_with_its_split`) — what that split leaves then on its record, for its admission; `read`: a reading made elsewhere
    and taken as this one (a plan file's review). A review that could not be had — the checker refused, raised or
    unreadable — is recorded so, with its cause, its runs over the same draft counted (`no_verdict_runs`). `of`: the plan
    file whose landing took it (`drafts.given_on`), or the one the act's earlier review is of; over another plan's, that
    one's findings and answers stand as `_over_another_plans` says."""
    draft, key, at = engine.draft(node_id), engine.draft_key(node_id), engine.drafts.held(node_id)
    node, contract = engine.graph.get_task(node_id), draft[2].get("contract")
    split = node is not None and bool(engine.graph.get_active_children(node_id))
    read = read or (functools.partial(critique_node, root=True) if split and (
                        draft[0] == VERSION_DRAFT or contract is not None and reads_less(node.spec, contract)) else
                    critique_node if draft[0] == SPLIT_DRAFT else read_with_its_split() if draft[2].get("split") else
                    _root_reading)
    was, ended = _without_the_answered(the_drafts_review(engine._storage, at))
    of = on() or was.get("of")

    def had(scratch, *a) -> NodeCritique:
        """The reading, or that it could not be had."""
        try:
            got = read(scratch, *a)
            if was and of != was.get("of"):
                before, got = _over_another_plans(scratch.get_critique(node_id) or {}, got, bool(was.get("of")) and draft[0] == ROOT_DRAFT)
                scratch._storage.store_critique(node_id, json.dumps(before))
            return dataclasses.replace(got, ended=got.ended + ended) if ended else got
        except Exception as e:                  # noqa: BLE001 — the checker's failure is the review's, never the act's
            log.warning("the review of %s could not be had", node_id, exc_info=True)
            return NodeCritique(str(node_id), gate_passed=True, semantic_findings=f"{type(e).__name__}: {e}")
    with drafting(engine) as scratch:
        if was:                  # …the draft's earlier review is its prior: its answers carry, its reading is reused
            scratch._storage.store_critique(node_id, json.dumps(was))
        posed = scratch.admit_a_draft(draft)
        for w in engine.drafts.words(at):        # …what he said with the act, under the ids its landing keeps
            scratch.mint(**w)
        critique = review_decomposition(scratch, node_id, llm, read=had, draft=True)
        rec = scratch.get_critique(node_id)
    limited = refused_by_limit(calls_of(llm)) if not rec.get("measured") else False       # …lifts by itself: no run of it
    runs = (was.get("no_verdict_runs", 0) if was.get("draft_key") == key else 0) + (not rec.get("measured") and not limited)
    engine._storage.store_critique(TaskId(draft_record_key(at)), json.dumps(
        {**rec, "draft_key": key, "no_verdict_runs": runs, "at_creation": draft[0] != SPLIT_DRAFT and not split,
         **({"of": of} if of else {}), **({"posed_with": posed} if posed else {})}))
    return critique


#: why a finding of a held go's plan ends at its giver's next go
ANOTHER_PLAN = "the go is given on another plan now, whose own review does not find it"


def _over_another_plans(before: dict, got: NodeCritique, whole: bool) -> tuple[dict, NodeCritique]:
    """(`before`, `got`) where `got` is the review of the plan file a go is now given on and `before` that of the act held till
    then. A root's creation on one file is replaced `whole` by its creation on another: what was found in the other plan is
    no finding of this one where this one's review read the same — the plan, the parts, the goal —, and each such obligation
    is listed `ended`; what it did not read stands. Else — a split, which may hold acts of his beside the plan; an act no
    plan file gave — every finding stands by its text, as over any change.
    An answer stands on its text as over any change too (`carried_disputes`) — but a criterion's finding is named by the
    criterion alone, so an answer to what the other review said of it answers this one only where it says the same."""
    if got.semantic_covered is None and not got.unread:
        return before, got
    said = lambda vs: {v.get("criterion"): v.get("why") for v in vs or () if v.get("verdict") != CriticVerdict.SUFFICIENT}
    was, now, disputes = said(before.get("criteria_verdicts")), said(got.criteria_verdicts), before.get("disputes") or {}
    other = {k: d for k, d in disputes.items() if k in now and was.get(k) != now[k]}
    before = {**before, "disputes": {k: d for k, d in disputes.items() if k not in other},
              "answers_lapsed": {**(before.get("answers_lapsed") or {}), **{k: {
                  "kind": d.get("kind"), "by": d.get("by"), "answered": d.get("ts"),
                  "moved": ["the go is given on another plan, whose review says another thing of it"]} for k, d in other.items()}}}
    if not whole:
        return before, got
    goal_read = GOAL not in got.unread and (got.goal_whole is not None or any("part" not in g for g in got.undecided_obligations))
    read = lambda g: PARTS not in got.unread if g.get("part") else goal_read
    named = {finding_key(g) for g in got.undecided_obligations}
    ended = tuple({**g, "why": ANOTHER_PLAN} for g in before.get("undecided_obligations") or ()
                  if read(g) and finding_key(g) not in named)
    return ({**before, **({} if PLAN in got.unread else {"criteria_verdicts": [], "conflicts": []}),
             **({} if PARTS in got.unread else {"parts_obligations": []})}, dataclasses.replace(got, ended=got.ended + ended))


def _without_the_answered(was: dict) -> tuple[dict, tuple]:
    """(the review `was` of a held act, what of it ended): of one that left for another plan's go, which waited until each
    finding of it was answered (`review.SETTLED`), the answered obligations end with it, listed — carried over the new plan, whose
    parts are others, one would be asked of him again. Any other review as it is."""
    if not was.get(SETTLED):
        return was, ()
    answered = lambda g: undecided_key(g) in (was.get("disputes") or {})
    left = lambda reading: {**reading, "open": [g for g in reading.get("open") or () if not answered(g)]}
    rec = {**{k: v for k, v in was.items() if k != SETTLED}, "goal_reading": left(_goal_reading_in(was)),
           "parts_obligations": [left(p) for p in _parts_in(was)]}
    _flat(rec)
    return rec, tuple({**g, "why": "answered, and its plan gave place to another's go"}
                      for g in was.get("undecided_obligations") or () if answered(g))


def not_had(engine, node_id: TaskId, cause: str) -> NodeCritique:
    """The review of the draft kept on `node_id`, recorded as one that could not be had, its cause said."""
    return review_draft(engine, node_id, read=lambda *_: NodeCritique(str(node_id), gate_passed=True, semantic_findings=cause))


def the_authorings_reading(rec: Optional[dict]):
    """A root's reading as its authoring left it in the draft (`record_goal_reading`), taken whole where the root lands while
    what it read stands (`goal_key`): each node's goal is read once. Rebuilt from its open list alone, it told nobody what
    it had left to contact. Else the root is read as posed (`_root_reading`)."""
    def read(engine, node_id: TaskId, llm=None) -> NodeCritique:
        """The reading taken, or made."""
        task = engine.graph.get_task(node_id)
        half = _half_read(_goal_reading_in(rec or {}))
        if half:            # …read again over what it did read
            keep_the_authorings_reading(engine, node_id, rec)
        if half or not (rec or {}).get("goal_read") or rec.get("goal_key") != goal_key(task, goal_of(engine, task)):
            return _root_reading(engine, node_id, llm)
        short = _of_state(rec["goal_reading"])
        short.whole = tuple(rec["goal_obligations"])
        return dataclasses.replace(_as_the_roots(node_id, short), clauses_read=rec.get("clauses_read"))
    return read


def keep_the_authorings_reading(engine, node_id: TaskId, rec: Optional[dict]) -> None:
    """A root's reading as its authoring made it in the draft, kept as the landed root's record where its landing read
    none (no review of its creation: a plan's own engine) while what it read stands (`goal_key`): each node's goal is
    read once, and the plan's review re-checks that reading instead of mining the same words again (12-09: three
    readings of a small utility's goal, ~2 min of its plan)."""
    task = engine.graph.get_task(node_id)
    if (task is not None and (rec or {}).get("goal_read") and _prior_review(engine, task) is None
            and rec.get("goal_key") == goal_key(task, goal_of(engine, task))):
        engine._graph._storage.store_critique(task.id, json.dumps(rec))


def keep_clauses_read(engine, node_id: TaskId, read: dict) -> None:
    """The clauses of some criteria of the node, {`criterion_digest`: clauses}, as they were read elsewhere: its review takes them
    as it takes its own of a text that stands (`clauses_read`). None: nothing is written."""
    if read:
        rec = engine.get_critique(node_id) or {}
        engine._graph._storage.store_critique(node_id, json.dumps({**rec, "clauses_read": {**(rec.get("clauses_read") or {}), **read}}))


def _root_reading(engine, node_id: TaskId, llm=None) -> NodeCritique:
    """A root's criteria read against the person's words before its issue — its own goal's obligations no pinned check
    of its own criteria probes (FM-1.f, §8.3); nothing else is read of a packet not yet issued."""
    task = engine.graph.get_task(node_id)
    short = _undecided_obligations(engine, task, llm) if llm is not None else None
    if short is None:
        return NodeCritique(str(node_id), gate_passed=True)            # no verdict — never read as clean
    return _as_the_roots(node_id, short)


def _as_the_roots(node_id: TaskId, short: "_Reading") -> NodeCritique:
    """The reading `short` of a root's own goal as its critique."""
    return NodeCritique(str(node_id), gate_passed=True, semantic_covered=covered_where(not short, short.unread),
                        undecided_obligations=short,
                        **_read_goal(short),
                        semantic_findings="\n".join([*map(undecided_line, short), *_beside_lines(short)]))


def read_with_its_split(goal=None):
    """The reading of a root posed with its split: the split's, and its own goal's beside it — `goal`, where its authoring
    made that already."""
    def read(engine, node_id: TaskId, llm=None) -> NodeCritique:
        """The two read."""
        split = _split_reading(engine, node_id, llm)
        return split if split.semantic_covered is None else _with_its_root(split, (goal or _root_reading)(engine, node_id, llm))
    return read


def _with_its_root(split: NodeCritique, root: NodeCritique) -> NodeCritique:
    """A split's reading with its node's own goal's (`_root_reading`) made beside it: one reading of the two — none where
    either was not made at all."""
    both, unread = (split, root), split.unread + root.unread
    none = any(c.semantic_covered is None and not c.unread for c in both)
    return dataclasses.replace(
        split, semantic_covered=None if none else covered_where(all(c.semantic_covered is not False for c in both), unread),
        unread=() if none else unread,
        goal_read=root.goal_read, undecided_obligations=root.undecided_obligations + split.undecided_obligations,
        residue=root.residue + split.residue, background=root.background + split.background,
        closed=root.closed + split.closed, goal_reading=root.goal_reading, goal_whole=root.goal_whole,
        ended=root.ended + split.ended, answers_read=root.answers_read + split.answers_read,
        clauses_read={**(split.clauses_read or {}), **(root.clauses_read or {})} or None,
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
        return NodeCritique(nid, gate_passed=True, semantic_covered=covered_where(True, short.unread), **_read_goal(short),
                            semantic_findings="\n".join(_beside_lines(short)),
                            criteria_verdicts=({"criterion": "atomicity", "verdict": CriticVerdict.SUFFICIENT,
                                                "why": parsed.get("why", "")},))
    if parsed["verdict"] == "atomic":
        return NodeCritique(
            nid, gate_passed=True, semantic_covered=False, undecided_obligations=short, **_read_goal(short),
            semantic_findings="\n".join([*map(undecided_line, short), *_beside_lines(short)]),
            criteria_verdicts=({"criterion": "atomicity", "verdict": CriticVerdict.SUFFICIENT,
                                "why": parsed.get("why", "")},))
    concerns = parsed.get("concerns") or ()
    named = "; ".join(f"{c.get('name')} [{', '.join(c.get('criteria') or ())}]" for c in concerns)
    return NodeCritique(
        nid, gate_passed=True, semantic_covered=False, undecided_obligations=short, **_read_goal(short),
        semantic_findings=f"[separable] {parsed.get('why', '')}" + (f" — concerns: {named}" if named else "")
        + "".join("\n" + x for x in [*map(undecided_line, short), *_beside_lines(short)]),
        criteria_verdicts=({"criterion": "atomicity", "verdict": "insufficient",
                            "why": f"{parsed.get('why', '')}" + (f" Concerns: {named}" if named else "")},))


def critique_node(engine, node_id: TaskId, llm=None, root: bool = False) -> NodeCritique:
    """The node's split read (`_split_reading`) — and its own goal with it where `root` (a split whose root's contract
    it re-authors, §12.16), or where the reading of that goal on its record is of a text that no longer stands
    (`_read_of_another_text`) or, his goal, leaves a word of his unread or an obligation open (`_words_owed`), or left to
    contact what gates now the goal is split (`_on_one_word`): carried unread, a goal re-authored by its parent's split kept the old text's obligations
    open over the new one (§8.3). Each node's goal is read once: where its record holds no reading of its own, its
    parent's split read it as a part. A split that could not be read is no verdict, and the goal is not read beside it."""
    split, task = _split_reading(engine, node_id, llm), engine.graph.get_task(node_id)
    if split.goal_read or split.semantic_covered is None or task is None:
        return split
    prior = _prior_review(engine, task) or {}
    if root or _read_of_another_text(engine, task, prior) or _words_owed(engine, task, prior) or _on_one_word(engine, task, prior):
        return _with_its_root(split, _root_reading(engine, node_id, llm))
    return split


def _read_of_another_text(engine, task, prior: dict) -> bool:
    """Does `prior` hold a reading of `task`'s own goal — whole, or a record older than the whole reading whose open list
    still holds — whose text no longer stands, or which one of its readings did not answer (`_half_read`)? Words that only grew over it leave it standing: what they add is read by
    the added-words reading (`_words_added`), the rest standing (`_goal_grew`). `_goal_changed` matters only for a record
    without `goal_words`, whose growth `_goal_grew` cannot tell: there an unchanged goal is not read again."""
    return _half_read(_goal_reading_in(prior)) or bool((_goal_read_in(prior) is not None or _goal_reading_in(prior).get("open"))
                and _goal_changed(prior, task, goal_of(engine, task))
                and _goal_grew(prior, task, [digest(u) for u in utterances(engine, task)]) is None)


def _words_owed(engine, task, prior: dict) -> bool:
    """Does a goal the person sets, read on `prior`, owe a round: a word of his no reading read, or an obligation open or
    not yet decided? Every review of his node decides what is open on it anew, whether or not a text is read: re-decided
    only where a part was read afresh, a demand repaired wrongly once held for good."""
    us = engine.utterances_of(task)
    mine = _goal_reading_in(prior)
    return us is not None and _goal_read_in(prior) is not None and bool(
        _unread(prior, us) or mine.get("open") or any(g.get("fresh") for g in prior.get("goal_obligations") or ()))


def _split_reading(engine, node_id: TaskId, llm=None) -> NodeCritique:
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
    user = (f"# DECOMPOSITION LEVEL UNDER CHECK\n{engine.project(node_id)}\n\n{COMPARED}\n\n"
            + _files_fed([c for t in (task, *children) for c in t.spec.criteria])
            + f"Assess EVERY parent criterion listed above — one entry each.")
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
    # …nor is one a reading gave no answer in
    first = not (_prior or {}).get("criteria_verdicts") or PLAN in (_prior or {}).get("unread", ())
    parsed, verdicts, conflicts, half = _read_the_plan(llm, user, system, first, decided=_decided,
                                                       names=[c.name for c in task.spec.criteria])
    if parsed is None:
        return NodeCritique(nid, gate_passed=True)  # no verdict — never read as clean
    names = [c.name for c in task.spec.criteria]
    missing = set(names) - {v.get("criterion", "") for v in verdicts}
    if missing and not half:  # incomplete per-criterion coverage of the verdict itself
        return NodeCritique(nid, gate_passed=True, criteria_verdicts=verdicts, conflicts=conflicts,
                            semantic_findings=f"checker verdict INCOMPLETE — unchecked criteria: "
                                              f"{', '.join(sorted(missing))}")

    # …each PART's criteria read against the person's words, all in one call; the node's own were read where it was posed
    short = _parts_undecided(engine, task, llm)
    unread = (PLAN,) * half + (PARTS,) * (short is not None and short.unread)
    if short is None:  # the parts were not read — the plan verdict alone is not a verdict on the split
        return NodeCritique(nid, gate_passed=True, criteria_verdicts=verdicts, conflicts=conflicts, unread=unread,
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
    return NodeCritique(nid, gate_passed=True, semantic_covered=covered_where(covered, unread), unread=unread,
                        semantic_findings=findings, criteria_verdicts=verdicts, conflicts=conflicts,
                        undecided_obligations=tuple(short), parts_read=True, **_beside(short),
                        parts_obligations=short.whole)


_side = side_id


def _beside(short: "_Reading") -> dict:
    """What a reading keeps beside its open findings, onto the record: the residue, the background it set aside, and
    the held findings it closed, and those that ended."""
    return {"residue": short.residue, "background": short.background, "closed": short.closed, "ended": short.ended,
            "answers_read": short.answers_read}


def _read_goal(short: "_Reading") -> dict:
    """What a round that read the node's own goal (`_undecided_obligations`) puts on its critique."""
    return {"goal_read": True, "goal_reading": _own_reading(short), "goal_whole": short.whole,
            "unread": (GOAL,) * short.unread, **_beside(short)}


def residue_line(g: dict) -> str:
    """An obligation a reading left to contact (§8.3), as the record says it: shown, gating nothing."""
    return f"[residue — read at contact, not gating] {g.get('obligation')} — {g.get('admits')}"


def _beside_lines(short: "_Reading") -> list[str]:
    """What a reading left open as a further instance of what a pin runs: shown, read at contact, gating nothing. No
    finding key: a condition misfiled here gates again only when the part's goal or a pin it was decided over is
    rewritten (the whole reading re-checked), or the issuer pins it. And how many sentences it set aside as background, each on the
    record: a convergence that cannot see what was dropped cannot show it converged, and a demand misfiled as background
    is caught only where it is listed."""
    return ([*map(residue_line, short.residue)]
            + [f"[background — obliges nothing, not gating] {len(short.background)} sentence(s) set aside, listed under "
               "`background` on the record"] * bool(short.background)
            + [f"[background — his words that oblige nothing, not gating] {n} sentence(s) set aside, each with its votes under "
               "`goal_reading.sentences` on the record"
               for n in [sum(sentence_state(s, {}) == SET_ASIDE for s in short.words.get("sentences") or ())] if n]
            + [f"closed: {g.get('obligation')} — by {', '.join(g.get('by') or ()) or 'the criteria as they stand'}"
               f" (every clause's falsifier fails it; {'claimed by its owner' if g.get('claimed_by') == 'owner' else 'read decided'}"
               ", signed by the act that lands over this review)" for g in short.closed]
            + [f"ended: {g.get('obligation')} — {g.get('why')}" for g in short.ended]
            + [f"[asked again — the readings split {n} rounds on whether the text it was read from still states it; it "
               f"ends where most readings say no and the fresh reading does not restate it] {g.get('obligation')}"
               for g in short if (n := g.get("unsettled", 0)) >= 2])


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
    # …AND THE PINNED CHECKS, since the checker reads them (prompts/checker.md): a child's pin swapped for `true`
    # under the same name and text carried `sufficient` forward on the swapped-out probe (critic over e379c65)
    pins = lambda c: json.dumps(sorted(map(probe_view, c.check or ()), key=str))
    # …over the split as it stands (§12.6): a pair onto a cancelled child is history a revision keeps (§11.5), and read
    # as coverage it carried a `sufficient` forward on a child no longer in the plan
    split, kids = standing_split(engine._graph, task)
    # …each text by its digest: the stamp tells whether a text moved, and the texts stand once, in the record's `read`
    kids = {str(k.id): sorted(digest((c.name, c.description, pins(c))) for c in k.spec.criteria) for k in kids}
    out = {}
    for c in task.spec.criteria:
        covering = sorted(str(m.child_id) for m in split.criterion_mappings if m.criterion_name == c.name)
        out[c.name] = [digest(f"{c.description}\n{pins(c)}"), covering, [[k, kids.get(k, [])] for k in covering]]
    return out


def _lean_stamp(s):
    """A criterion's stamp with its texts as digests (`digested`): one stored before they were reads as one after."""
    if not isinstance(s, (list, tuple)) or len(s) != 3:
        return s
    desc, cov, kids = s
    return [digested(desc), sorted(map(str, cov or ())),
            [[str(k), sorted(map(digested, cs or ()))] for k, cs in kids or ()]]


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
    then, now = _lean_stamp(then), _lean_stamp(now)
    if then == now:
        return True
    if not isinstance(then, (list, tuple)) or not isinstance(now, (list, tuple)):
        return False
    if len(then) != 3 or len(now) != 3:
        return False
    then_desc, then_cov, then_kids = then
    now_desc, now_cov, now_kids = now
    if then_desc != now_desc:                    # the parent criterion itself was rewritten
        return False
    if not set(then_cov) <= set(now_cov):
        return False                             # a coverer was removed: fewer conjuncts, re-derive
    _now_by_kid = {k: set(cs) for k, cs in now_kids}
    for kid, crits in then_kids:
        if not set(crits) <= _now_by_kid.get(kid, set()):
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


def _asked(llm, prompt: str, context: str, schema: dict, read=parse_structured) -> Optional[dict]:
    """One reading's answer to `prompt` by `schema` (`read`, how its text is read). A reply that cannot be read is asked
    for once more, told why; None where that one cannot be either, or no reply came."""
    prompt += schema_instruction(schema)
    if not (text := llm.complete(prompt=prompt, context=context)):
        return None
    if (got := read(text, schema)) is not None:
        return got
    return read(llm.complete(prompt=prompt + retry_suffix(text, schema), context=context) or "", schema)


def _united(llm, n: int, read, stage) -> tuple[list, bool]:
    """(those of the `n` readings of one question that answered, to be united into one answer; whether any did not).

    A UNION HOLDS WHAT ANY ANSWERED READING DEMANDS AND RELEASES ONLY WHAT EVERY READING ASKED FOR RELEASES: AN UNREAD
    READING WITHHOLDS THE RELEASE AND ERASES NOTHING ANOTHER READING GAVE. No value is not a pass (§2.3): with the
    unread one dropped, two «sufficient» of three opened the plan gate over a third that doubted and took it back; with
    the round dropped for it, the demand another reading gave was on no record, and the next round, missing it, opened."""
    got = readings(llm, n, read, stage)
    return [r for r in got if r is not None], any(r is None for r in got)


def covered_where(clean: bool, unread) -> Optional[bool]:
    """A round's outcome where its readings left nothing open (`clean`) or something: covered only where none of them is
    `unread`, no verdict where one is; what is open holds either way."""
    return False if not clean else None if unread else True


def _read_the_plan(llm, user: str, system: str, first_pass: bool, decided: Optional[dict] = None, names=()):
    """Read the decomposition once, or several times on the FIRST pass, and union what it doubts.

    Measured on the E3 arm 2026-08-22: with the contract no longer inflating (twelve criteria,
    steady), the checker still returned exactly one NEW finding per round for three rounds, and the
    run ended `l2_not_discharged` without a line of code written. One reading of a plan is one sample
    of an assessment that varies; a doubt raised by ANY reading is a doubt to answer. Later rounds read
    once — by then the plan has changed, and what they check is the change.

    Returns (first parsed answer, per-criterion verdicts with every reading's doubts folded in, conflicts, whether a
    reading gave no answer: then no criterion is ruled sufficient that was not before, `_united`); no first answer where
    none answered."""
    parsed, conflicts, gaps, answered, groundless = None, (), {}, {}, {}
    decided = decided or {}
    read, unread = _united(llm, max(1, CHECKER_READINGS) if first_pass else 1,
                           lambda: _asked(llm, user, system, CHECKER_SCHEMA), Stage.L2_CHECKER)
    for one in read:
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
        return None, (), (), True
    parsed = {**parsed, "deferrals": list(groundless.values())}
    # …OVER EVERY CRITERION ANY READING ANSWERED, not the first reading's list: a doubt reading 2 raised on a criterion
    # reading 1 left out was dropped, and once the criterion left out is asked for by name, one "sufficient" opened the
    # gate over it (critic over 184dff5)
    return (parsed, tuple(decided.get(n, gaps.get(n, v)) for n, v in answered.items()
                          if not unread or n in decided or n in gaps), conflicts, unread)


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


#: whose word a record of the goal's reading alone is: its words read before a plan decided any (`read_his_words`), and the
#: same decided against the plan its author wrote (`record_goal_reading`) — a review's record names no such author
READ_ALONE, AUTHORING = "reading", "authoring"


def record_goal_reading(engine, task, obligations) -> None:
    """Store a reading of the node's goal — the obligations it carries, mined by `_undecided_obligations` — as the node's
    review record, before any review: the plan's author asked the gate's own question, so the gate re-checks that list
    (`_still_undecided`) instead of mining the unchanged goal again. The plan itself is unread (no verdicts, unverified).
    Each round of the authoring over its own: kept at the first, the record held neither what its repairs closed nor what a
    later round left to contact. Only where no review stands: over one, the open list replaced the whole reading, verdicts and disputes (critic over
    68a895d) — and that record already holds the goal's reading. A reading its plan had not decided yet is no review."""
    if (_prior_review(engine, task) or {"by": READ_ALONE}).get("by") in (READ_ALONE, AUTHORING):
        found = obligations if isinstance(obligations, _Reading) else _Reading(obligations)
        _keep_reading(engine, task, _own_reading(found), found.whole or tuple(found), AUTHORING)


def _keep_reading(engine, task, reading: dict, whole, by: str) -> None:
    """The node's record as its goal's reading alone: its state `reading`, every obligation read `whole`."""
    rec = {**asdict(NodeCritique(str(task.id), gate_passed=False, goal_read=True, goal_reading=reading)),
           **_goal_record(engine, task, (), None, whole),
           "goal_text": goal_of(engine, task), "goal_key": goal_key(task, goal_of(engine, task)), "measured": False,
           "by": by, "ts": datetime.now().isoformat(sep=" ", timespec="seconds")}
    _flat(rec)
    engine._graph._storage.store_critique(task.id, json.dumps(rec))


def take_reading(engine, task, review: dict) -> bool:
    """A plan file's reading of its goal (`planning._REVIEW_KEYS`) as the record of the root built from it: what the
    goal was read to oblige stands, and only what is said since is read. False: the file, an earlier build's, has none."""
    if (mine := review.get("goal_reading")) is None:
        return False
    _keep_reading(engine, task, mine, review.get("goal_obligations") or (), AUTHORING)
    return True


def _on_one_word(engine, task, prior: dict) -> list[dict]:
    """Of what the goal reading on `prior` left to contact, what gates now its goal is split: filed as a further instance by
    one call, while it was a leaf — asked anew, by the two a split's needs (`_decide`) —, or, decided by nothing and left
    there because a leaf gates on none (§8.3), held open."""
    left = [g for g in _goal_reading_in(prior).get("residue") or () if not g.get("agreed")]
    if not left or not engine.graph.get_active_children(task.id):
        return []
    read = {finding_key(w): w for w in prior.get("goal_obligations") or ()}
    bare = lambda g: {**{k: v for k, v in g.items() if k not in ("carried", "rechecked", "kind", "first_reading")}, "admits": _first_reading(g)}
    return [read.get(finding_key(g), bare(g)) if g.get("kind") == FURTHER else {**g, "carried": True} for g in left]


def _to_recheck(engine, task, prior: dict) -> tuple[tuple, tuple]:
    """The obligations a re-check of an unchanged goal asks about, and the residue that stands beside them: those still
    open with the residue on record — or, where something that stood when the rest were decided is gone or changed
    (`_deciders`), every obligation the goal was read to carry, since what decided one may be what left, and no residue,
    for the re-check names it again. Kept to the open ones for good, an obligation a dropped child's pin had decided
    never came back while the goal text stood (critic over fe4a6fc, hole C). Of the decided ones, only those whose own
    witnessed deciders moved (`_rests_moved`). The open ones go as carried: one leaves
    only by being decided, never relabelled a further instance (`_decide`); with them what one call left to contact at a
    leaf since split (`_on_one_word`). Only the node's own goal reading's: a split
    root's record holds its parts' findings too, which its deciders cannot decide (A2, `_flat`)."""
    mine = _goal_reading_in(prior)
    open_ = tuple(mine.get("open") or ())
    whole = tuple(prior.get("goal_obligations") or ())
    # …with those read and decided by no round yet (`fresh`): not held, so the deciding call's word decides them
    new = tuple(g for g in whole if g.get("fresh") and finding_key(g) not in {finding_key(o) for o in open_})
    again = _on_one_word(engine, task, prior)
    if whole and not set(prior.get("deciders") or ()) <= set(_deciders(engine, task)):
        still = {finding_key(g): g for g in (*open_, *(g for g in again if g.get("carried")))}
        read = {finding_key(w) for w in whole}
        now = _blocks(engine, task, review_read(engine.graph, task))
        return (tuple({**still[o], "carried": True} if o in still else g for g in whole
                      if (o := finding_key(g)) in still or _rests_moved(g, now))
                + tuple({**g, "carried": True} for o, g in still.items() if o not in read)), ()
    left = {finding_key(g) for g in again}
    return (open_ + new + tuple(g for g in again if finding_key(g) not in {finding_key(x) for x in (*open_, *new)}),
            tuple(g for g in mine.get("residue") or () if finding_key(g) not in left))


def _goal_record(engine, task, obligations, before: Optional[dict], whole=None) -> dict:
    """The goal reading's part of a node's record: every obligation the goal was read to carry — `whole`, the node's
    own reading's after its round (`_undecided_obligations`); else the fresh reading's, or the one carried while the
    goal text stands —, each with the text it was read from where that is not the goal's now (`read_from`: asked
    again), the deciders they were last assessed against, and what it was read over: one digest per utterance, so words
    that only grew are told apart from a goal rewritten, and the scope exclusions it read (`goal_key` reads them too)."""
    now = goal_key(task, goal_of(engine, task))
    if whole is None:
        whole = ((obligations.whole if isinstance(obligations, _Reading) else tuple(obligations))
                 if _goal_changed(before, task, goal_of(engine, task))
                 else tuple((before or {}).get("goal_obligations") or _goal_reading_in(before or {}).get("open") or ()))
    return {"goal_obligations": [{"obligation": g.get("obligation", ""), "admits": _first_reading(g),
                                  **_said_clauses(g),
                                  **({"read_from": r} if (r := g.get("read_from")) and r != now else {}),
                                  **{k: g[k] for k in ("unsettled", "over", "by", "raised", "sentence", "key", "fresh") if g.get(k)}}
                                 for g in whole],
            "deciders": _deciders(engine, task), "goal_words": [digest(u) for u in utterances(engine, task)],
            "goal_scope": list(task.spec.scope)}


def _goal_grew(prior: Optional[dict], task, heard: list) -> Optional[list[int]]:
    """Where the goal's text read on `prior` still stands in the one heard now — every utterance it read still there,
    in order, the scope it read unchanged —, the positions of those `heard` (one digest per utterance) said since: []
    where none were; else None. His words are kept, never rewritten (`Engine.persons_words`), but not only appended: at
    a seam he issues, his words over it come before his words above it, and one said there since lands before those —
    taken for a rewrite, every obligation of the goal was asked again. What they add is read; what they obliged stands."""
    was = (prior or {}).get("goal_words")
    if not isinstance(was, list) or _goal_read_in(prior) is None or prior.get("goal_scope") != list(task.spec.scope):
        return None
    return grown(was, heard)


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
#: …and lines of them: an obligation of many clauses is as many questions
DECIDE_LINES = 40

#: the last line of every obligation its readings gave clauses of: a clause all of them missed is still named under it
REST = "anything else these words ask of the result"


def _lines(g: dict) -> list[str]:
    """The lines the obligation `g` is asked by: each clause its readings gave and `REST`, or its own words, whole."""
    return [*(" ".join(c["clause"].split()) for c in cs), REST] if (cs := _said(g)) else [str(g.get("obligation", ""))]


def _decide_batches(prior) -> list[list]:
    """`prior` cut for the deciding calls, in order: at most DECIDE_BATCH obligations and DECIDE_LINES lines a call."""
    out, lines = [], 0
    for g in prior:
        n = len(_lines(g))
        if not out or len(out[-1]) == DECIDE_BATCH or lines + n > DECIDE_LINES:
            out, lines = [*out, []], 0
        out[-1].append(g)
        lines += n
    return out


def _still_undecided(engine, task, llm, prior: tuple, *, stage: Stage = Stage.UNDECIDED_OBLIGATIONS,
                     part: bool = False, claims: Optional[dict] = None) -> "_Reading":
    """`_decide` over the obligations in batches (`_decide_batches`), at once where the provider allows: those still open
    that gate, what is left open as a further instance under `residue` (`KINDS`), and under `closed` each held finding
    this round closed, with what closed it.

    A HELD FINDING CLOSES ONLY OVER A DECIDER WHOSE ERROR IS NOT THE FINDING READER'S (docs/notes/L2_CLOSING_DESIGN.md).
    The deciding call's "decided", and the owner's claim (`claims`: {finding key: pins}), name deciders; the finding
    closes where `_witnessed` rules that a named pin refuses EVERY clause's falsifier, and otherwise stays open with the
    disagreement said. Three samples of the deciding call closed 5 of 6 held findings of the dev graph, one of the two
    not decided by hand among them: a reader wrong one way is wrong that way in every sample (critic over f6b8ec36)."""
    staged(f"checking what the plan decides of {len(prior)} obligation(s) of the goal")
    prior = tuple({k: v for k, v in g.items() if k not in ("over", "by", "fresh")} for g in prior)
    key, claims = _held, claims or {}
    outs = fan(llm, _decide_batches(prior),
               lambda b: _decide(engine, task, llm, b, part=part), stage)
    left, by = [g for o in outs for g in o], {k: v for o in outs for k, v in o.by.items()}
    shut = {key(g) for g in left}
    claimed = {key(g): (claims.get(finding_key(g)) or {}).get("by") for g in prior if finding_key(g) in claims}
    # …a claimed one with what this round held it on: a claim answers the objection standing beside it, too
    now = {key(g): g for g in left if g.get("raised")}
    asked = [now.get(key(g), g) for g in prior if g.get("carried") and (key(g) not in shut or claimed.get(key(g)))]
    if any(g.get("rechecked") is False for g in left):      # …no witness runs over half a list: what is held stays held
        closed, kept = [], {key(g): _not_rechecked(g, "another part of the list could not be read, and nothing held closes "
                                                      "in such a round") for g in asked if key(g) not in shut}
    elif not asked:
        closed, kept = [], {}
    else:
        closed, kept = _witnessed(engine, task, llm, asked, {key(g): claimed.get(key(g)) or by.get(key(g)) or ()
                                                              for g in asked}, set(claimed), part, stage)
    gone = {key(g) for g in closed}
    # …one the deciding call itself kept open says ITS counter-example, and the lift a claim on it was told
    # (`_unpinned_named`); one it read decided, the witness's disagreement
    left = ([{**{k: v for k, v in g.items() if k != "unsplit"},
              **{k: kept[key(g)][k] for k in ("unrefuted_by", "witnessed", "told", "unsplit", "unpinned")
                 if k in kept[key(g)]},
              **({"admits": f"{g.get('admits', '')} {'; '.join(u)}."} if (u := kept[key(g)].get("unpinned")) else {})}
             if key(g) in kept else g for g in left if key(g) not in gone]
            + [kept[key(g)] for g in asked if key(g) in kept and key(g) not in shut])
    out = _Reading(g for g in left if gates(g))
    out.residue = tuple(g for g in left if g.get("kind") == FURTHER)
    out.closed = tuple(closed)
    # …each asked with what decided it: only what the witness upheld (`over`), never the deciding call's word — a
    # `decided_by` is a claim, and one naming the wrong criterion kept a pass over a rewrite of the one that held it
    # …what the call named for one decided at its first asking is kept beside it as its word (`by`), and what any was held on
    # beyond its clauses (`raised`) stays owed, closed or open
    out.decided = {key(g): {k: v for k, v in (("over", g.get("over")), ("raised", g.get("raised")),
                                              ("by", sorted(by.get(key(g)) or ()) if key(g) not in gone else None)) if v}
                   for g in [*prior, *left, *closed]}
    return out


def _blocks(engine, task, read: dict, part=None) -> dict:
    """{`node/criterion`: `criterion_digest`} of the split `read`'s pool for `part` (`_pool`): each criterion as the
    re-check's trigger reads it (`_deciders`) — its text, its words `asked` and its pins."""
    return {f"{n}/{c.name}": criterion_digest(c) for n, c in _pool(engine, task, read, part)}


def _rests_moved(g: dict, now: dict) -> bool:
    """Whether what decided the obligation `g` moved: a criterion the witness upheld it by (`over`) rewritten or gone
    from `now` (`_blocks`) — or, decided by the deciding call's word alone, any decider."""
    return not g.get("over") or any(now.get(k) != v for k, v in g["over"].items())


def _with_over(gs, decided: dict, part=None) -> list:
    """`gs`, each asked this round (`decided`, by `_held`) stamped with what the witness upheld it by (`over`) — where only
    the deciding call's word decided it, what that call named (`by`), and where it stayed open neither —, with what it was
    held on beyond its clauses, and no longer `fresh`; the rest as they stood."""
    at = lambda g: _held({**g, "part": part})
    return [g if at(g) not in decided else {**{k: v for k, v in g.items() if k not in ("over", "by", "fresh")}, **decided[at(g)]}
            for g in gs]


def finding_key(g: dict) -> str:
    """The key the gate and `dispute_finding` name an undecided obligation by — a part's with its `[part] `."""
    o = str(g.get("obligation", ""))
    return undecided_key({**g, "obligation": o if not g.get("part") or o.startswith(f"[{g['part']}] ")
                          else f"[{g['part']}] {o}"})


#: the witness's answer: per numbered result, the listed checks it would make FAIL and the clause of the check that
#: catches it — a result no listed check fails names none
WITNESS_SCHEMA = {
    "type": "object",
    "properties": {"results": {"type": "array", "items": {"type": "object", "properties": {
        "n": {"type": "string"}, "fails": {"type": "array", "items": {"type": "string"}}, "clause": {"type": "string"}},
        "required": ["n"]}}},
    "required": ["results"],
}
WITNESS_MARK = "# EACH RESULT, TO BE RUN THROUGH THE CHECKS"


def _witnessed(engine, task, llm, asked: list, named: dict, claimed: set, part: bool, stage) -> tuple[list, dict]:
    """Which held findings `asked` close: each clause's falsifier (`_clauses`, fixed from the text alone, every reading's) refused by a
    pin `named` for it — the deciding call's `decided_by`, or the owner's claim; every pin it was decided over where it
    names none. (closed, {key: entry kept open, the disagreement said}). The witness is shown each result and the pins,
    never the obligation's words nor the goal: the measured wrong closing was a pin read as deciding a clause because
    its words were near, and here words have nothing to be near to (A1(i): a pin decides what it refuses). A ⊥ closes
    nothing."""
    key = _held
    claimed = {key(g) for g in asked if key(g) in claimed}
    states = lambda c: c["admits"] if c["clause"] == c["admits"] else f"{c['clause']}: {c['admits']}"
    asked = _clauses(engine, task, llm, asked, part, stage)
    read = review_read(engine.graph, task)
    pins = {key(g): _pins_for(engine, task, read, g, named.get(key(g)) or (), part) for g in asked}
    said = _witness(engine, task, llm, asked, pins, stage)
    no = ([], "")
    closed, kept = [], {}
    for g in asked:
        cs = g["told"]
        if pins[key(g)] and cs and all(c.get("_verdict", no)[0] for c in cs):
            by = {p for c in cs for p in c["_verdict"][0]}
            closed.append({**_bare_clauses(g), "by": sorted(by),
                           "over": {f"{n}/{c.name}": criterion_digest(c) for n, c in pins[key(g)]
                                    if said[key(g)][(n, c.name)] in by},
                           "witness": [{"clause": c["clause"], "admits": c["admits"], "fails": c["_verdict"][0],
                                        "caught_by": c["_verdict"][1]} for c in cs],
                           "claimed_by": "owner" if key(g) in claimed else "reading",
                           # …and what it read of the tests its pins run: a delivery that changes one is said (`moved`)
                           **({"bodies": b} if (b := bodies_of(engine, task, [c for _, c in pins[key(g)]])) else {})})
        else:
            standing, run = [c for c in cs if not c.get("_verdict", no)[0]], sorted(said[key(g)].values())
            kept[key(g)] = {**_bare_clauses(g), "carried": True, "rechecked": True, "kind": "", "witnessed": _now(),
                            "first_reading": _first_reading(g),
                            "witness": [{"clause": c["clause"], "fails": c.get("_verdict", no)[0],
                                         "caught_by": c.get("_verdict", no)[1]} for c in cs],
                            # …no witness ran an unsplit finding: a claim over it stays a claim, never «against» it
                            "unrefuted_by": run if cs else [],
                            "admits": (f"(NOT SPLIT INTO CLAUSES TOLD APART — {g.get('unsplit') or 'no clause'}: "
                                       f"nothing closes it until a split is.) {_first_reading(g)}" if not cs else
                                       f"(READ DECIDED BY {', '.join(run) or 'nothing named'}"
                                       f", but no pin refuses this clause's falsifier — a pin that fails it closes it.) "
                                       + "; ".join(map(states, standing or cs)))}
    return closed, _unpinned_named(engine, task, llm, {k: g for k, g in kept.items() if k in claimed}, pins, named,
                                   said, stage) | {k: g for k, g in kept.items() if k not in claimed}


def still_kept(engine, node_id: TaskId, llm, held: list) -> tuple[list, list]:
    """Of the sentences `held` in the parts of the split `node_id` against a repair (`decompose.cuts.Cuts.held`), (those no check
    of the split is found to refuse the result of (`_witnessed`), each with the clauses it was split into; those one is, each
    with the criteria that did, `over`): no reading of the parts names one anew or ends it. Where the witness gives no
    answer it stays."""
    if not held:
        return [], []
    closed, kept = _witnessed(engine, engine.graph.get_task(node_id), llm, held, {}, set(), True, Stage.UNDECIDED_OBLIGATIONS)
    ended = {_held(g): g["over"] for g in closed}
    return ([{**g, **_said_clauses(kept[_held(g)])} for g in held if _held(g) not in ended],
            [{**g, "over": ended[_held(g)]} for g in held if _held(g) in ended])


def rest_moved(engine, node_id: TaskId, ended: list) -> list:
    """Of the findings `ended` on the parts of the split `node_id`, those a criterion that refused which (`over`) is rewritten or gone."""
    task = engine.graph.get_task(node_id)
    read = review_read(engine.graph, task)
    return [g for g in ended if _rests_moved(g, _blocks(engine, task, read, g["part"]))]


def _unpinned_named(engine, task, llm, held: dict, pins: dict, named: dict, said: dict, stage) -> dict:
    """The findings `held` its owner claimed decided and the witness did not uphold, each naming what the criteria its
    claim names state that no pin of their own refuses (`unpinned_clauses`, read once per criterion's text through the
    record's `clauses_read`): a criterion is what its pins decide (§2.2), and a refusal naming no clause left its owner no
    lift but the person's word (12-10)."""
    if not held:
        return {}
    crit = {k: [(n, c) for n, c in pins[k] if (n, c.name) in set(pool_named([(m, x.name) for m, x in pins[k]],
                                                                         named.get(k) or ()))] for k in held}
    read = unpinned_clauses(engine, task, llm, list({(n, c.name): (n, c) for ps in crit.values() for n, c in ps}.values()),
                            (_prior_review(engine, task) or {}).get("clauses_read") or {}, stage)
    out = {}
    for k, g in held.items():
        gaps = [f"{said[k][(n, c.name)]} states «{x['clause']}» that no pin of it refuses — pin it there"
                for n, c in crit[k] for x in read.get(criterion_digest(c)) or () if not x["pinned"]]
        out[k] = {**g, "unpinned": gaps, "admits": f"{g['admits']} {'; '.join(gaps)}."} if gaps else g
    return out


def _held(g: dict) -> tuple:
    """A held finding as the witness keys it: its part, its sentence and its words."""
    return g.get("part"), g.get("sentence"), g.get("obligation")


def _witness(engine, task, llm, asked: list, pins: dict, stage) -> dict:
    """Each clause of `asked` run through its finding's pins (`pins`, by `_held`): on it, where the witness answered for
    it, `_verdict` — the pins it fails, by their labels, and the part of a check that catches it; a clause the witness
    gave no answer for has none (⊥). {key: {(node, name): label}} of the pins each was run through."""
    key = _held
    rows = [(g, c) for g in asked if pins[key(g)] for c in g["told"]]
    said = {key(g): pool_labels([(n, c.name) for n, c in pins[key(g)]]) for g in asked}
    alike: dict = {}        # …the results read through the same pins, a call to themselves: another finding's decide nothing here
    for g, c in rows:
        alike.setdefault(frozenset(said[key(g)]), []).append((g, c))

    def run(batch):
        # …each by its node: by its name alone, a sibling's `tests_pass` claimed was shadowed by the part's own, never run
        shown = list({(n, c.name): (n, c) for g, _ in batch for n, c in pins[key(g)]}.values())
        crits = [c for _, c in shown]
        listed = "\n".join(f"{i + 1}. {c['admits']}{_in_its_place(g)}" for i, (g, c) in enumerate(batch))
        labels = {(n, c.name): f"P{j}" for j, (n, c) in enumerate(shown, 1)}
        user = ("# THE CHECKS\n" + "\n".join(_pins_only(shown, labels)) + f"\n\n{COMPARED}"
                + (f"\n\n# THE FILES THOSE CHECKS FEED (`{{inputs}}`)\n{files}" if (files := input_files(crits)) else "")
                + (f"\n\n# THE TESTS THOSE CHECKS RUN, as the base holds them\n{tests}"
                   if (tests := _tests_run(engine, task, crits)) else "")
                + f"\n\n{WITNESS_MARK}\n{listed}\n\nFor EACH numbered result: run it, in your reading, through each "
                "check above exactly as the check is written — its pinned commands, or its words where it has none; a "
                "pin that runs a test runs what that test's body, shown below, asserts — where the base does not hold "
                "it, the behaviour its pin states, and a result that behaviour forbids fails it. "
                "Name under `fails` every check the result would FAIL, and under `clause` the part of that check that "
                "catches it. A result every check would pass, or one you cannot tell from what the checks run, names "
                "none." + schema_instruction(WITNESS_SCHEMA))
        try:
            parsed = parse_structured(llm.complete(prompt=user, context="You run a stated result through stated checks. "
                                                   "Nothing else.") or "", WITNESS_SCHEMA)
        except Exception:
            log.warning(f"the witness failed on {task and task.id}", exc_info=True)
            parsed = None
        for r in (parsed or {}).get("results") or ():
            i = str(r.get("n", "")).strip()
            if i.isdigit() and 0 < int(i) <= len(batch):     # …a check of its own pins only: a name it was not shown fails nothing
                g, c = batch[int(i) - 1]
                c["_verdict"] = (sorted(said[key(g)][p] for p in _checks_in(pins[key(g)], r.get("fails") or (), labels)),
                                 str(r.get("clause") or ""))

    fan(llm, [rs[i:i + DECIDE_BATCH] for rs in alike.values() for i in range(0, len(rs), DECIDE_BATCH)], run, stage)
    return said


def criterion_digest(c) -> str:
    """A criterion as its clauses are read (`unpinned_clauses`): its text, its words asked and its pins."""
    return digest(criterion_blocks([c], compared=False)[0])


def unpinned_clauses(engine, task, llm, criteria, read: dict, stage) -> dict:
    """{`criterion_digest`: the clauses [{clause, admits, pinned}] of its description, `pinned` where a pin of its own
    refuses the clause's falsifier} for each (node,
    criterion) of `criteria` with pins: one `read` holds, as it stands; else its description split into clauses alone
    (`_clauses`), each clause's falsifier run through that criterion's pins (`_witness`). One whose split or witness gave
    no answer is absent — ⊥, never read as pinned.

    A CRITERION SAYS ONLY WHAT ITS PINS DECIDE (A1(i)): a clause of its words no pin refuses is a demand nobody can decide —
    the validator read it, could not, and recorded ⊥ (12-09: «the path is resolved once: the check and the scan are one
    path» under pins of counts alone, two idle 55-minute waits on a small utility). The plan's author and its review ask
    this one question (`decompose._Agreement`, `_with_clauses_pinned`)."""
    out = {d: read[d] for _, c in criteria if c.check and (d := criterion_digest(c)) in read}
    gs = list({d: {"obligation": c.description, "part": d, "pins": [(n, c)]} for n, c in criteria
               if c.check and c.description.strip() and (d := criterion_digest(c)) not in out}.values())
    gs = _clauses(engine, task, llm, gs, False, stage, retries=CRITERION_RETRIES)
    _witness(engine, task, llm, gs, {_held(g): g["pins"] for g in gs}, stage)
    return {**out, **{g["part"]: [{"clause": c["clause"], "admits": c["admits"], "pinned": bool(c["_verdict"][0])}
                                  for c in g["told"]]
                      for g in gs if g["told"] and all("_verdict" in c for c in g["told"])}}


#: what a pin runs, named in its command: a test file, and the function where `::` names one
_TEST_REF = re.compile(r"((?:[\w.-]+/)*test[\w-]*\.py)(?:::([\w]+))?")
#: one test file shown to the witness at most this long — past it, only the function the pin names with its fixtures
TEST_SHOWN = 6000


def base_commit(engine, task) -> Optional[str]:
    """The commit the project's work started from — the go's, as its root's record holds it (`past.start_of`), else
    the one its volume was imported from (`store.imported`) — never a head: a chat's work branch holds the deliveries
    made since, and a test the work wrote read there as the base's closed what no pin of the plan runs."""
    root = root_of(engine.all_tasks())
    return (start_of(engine, root.id) if root is not None else "") or store.imported(engine)


def _reader(engine, commit: str):
    """path → (was `commit` read, the file as it holds it): read where the project keeps its commits — its store, the
    one read of a commit by its id (`store.file_at`) —, each path once; nothing read where the project's place does
    not answer."""
    try:
        ex = turns_execution(engine)           # …a review is a turn: its reads run where it does
    except PlaceUnavailable:
        return lambda path: (False, None)
    cache: dict = {}
    return lambda path: cache.setdefault(path, store.file_at(engine, ex, commit, path))


def _named_test(text: str, func: Optional[str]) -> Optional[str]:
    """The test as the witness reads it: whole where short; else the function the pin names, or every test function
    (`test_*`), each with the fixtures its parameters name, defined in the file. None where the pin names a function
    the file does not hold: what it will run is the work's to write, never a sibling the file holds now."""
    if len(text) <= TEST_SHOWN and not func:
        return text
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None if func else text[:TEST_SHOWN]
    defs = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    if func and func not in defs:
        return None
    wanted = [defs[func]] if func else [n for k, n in defs.items() if k.startswith("test")]
    fixtures = {a.arg for n in wanted if not isinstance(n, ast.ClassDef) for a in n.args.args} & set(defs)
    shown = "\n\n".join(ast.get_source_segment(text, n) or "" for n in [*(defs[f] for f in sorted(fixtures)), *wanted])
    return shown[:TEST_SHOWN] + (f"\n({len(shown) - TEST_SHOWN} more characters not shown)" if len(shown) > TEST_SHOWN else "")


#: a pin's command that selects its tests by an expression — what it runs is resolved only when it runs
_SELECTED = re.compile(r"(?:^|\s)-k(?:\s|=)")


def tests_read(engine, task, criteria) -> list[tuple[str, Optional[str], str]]:
    """[(path[::function], the body the witness reads or None, why none)] for every test a pin of `criteria` runs, each
    once, as the project's base commit holds it (`base_commit`). None — the pin checks only the behaviour it states —
    where the base holds no such file or function, where the pin selects by `-k`, or where no base commit is recorded
    or read."""
    read, out = None, {}
    for c in criteria:
        for p in c.check or ():
            for path, func in _TEST_REF.findall(p.command or ""):
                label = f"{path}::{func}" if func else path
                if label in out:
                    continue
                if _SELECTED.search(p.command or ""):
                    out[label] = (None, "the pin selects its tests by `-k`, resolved only when it runs")
                    continue
                if read is None and (commit := base_commit(engine, task)):
                    read = _reader(engine, commit)
                if read is None:
                    out[label] = (None, "no base commit is recorded for the project")
                    continue
                got, text = read(path)
                body = _named_test(text, func or None) if text is not None else None
                out[label] = (body, "" if body is not None else "the work writes it" if got else
                              "the base commit could not be read")
    return [(k, b, why) for k, (b, why) in out.items()]


def _tests_run(engine, task, criteria) -> str:
    """The body of every test a pin of `criteria` runs, as the base committed it (`tests_read`) — the fact a witness of a
    pin that names only its test cannot do without (`_witnessed`)."""
    return "\n\n".join(f"## {k}\n" + (f"```python\n{b}\n```" if b is not None else
                                      f"(not at the base — {why}: the pin checks only the behaviour it states)")
                       for k, b, why in tests_read(engine, task, criteria))


def moved_closings(rec: dict, read, part: Optional[str] = None) -> list[str]:
    """Each closing of the review `rec` (of `part` only, where given) whose witness read a test the delivery no longer
    holds as it read it — `read(path)` → (was the delivery read, the file as it holds it): the closing stood on that
    body, and a delivery that rewrote it reopens what it closed, its clauses to be read against what the test now runs.
    A delivery not read is said so — «not read» —, never taken for a change."""
    out = []
    for g in rec.get("closed") or ():
        if part and str(g.get("part")) != part:
            continue
        for label, was in (g.get("bodies") or {}).items():
            path, _, func = label.partition("::")
            got, text = read(path)
            if not got:
                out.append(f"{finding_key(g)} — closed over {label} as the base held it; the delivery was not read: "
                           f"whether it still runs that body is NOT READ")
                break
            body = _named_test(text, func or None) if text is not None else None
            if body is None or digest(body) != was:
                out.append(f"{finding_key(g)} — closed over {label} as the base held it; this delivery changed it: "
                           f"REOPENED — read its clauses against what the test runs now")
                break
    return out


def reopened(engine, task, of: Optional[tuple] = None) -> list[str]:
    """`moved_closings` of the reviews over `task` — its own and its split parent's on it as a part — against its last
    delivery, read where the delivery IS: the project's store (`store.file_at`), never a place's clone. `of`: the delivery and the two
    reviews, as a validation read them."""
    commit = ((of[0] if of else engine.delivered(task.id)) or (None, None))[1]
    if not commit:
        return []
    read, (own, up) = _reader(engine, commit), of[1:] if of else reviews_over(engine, task)
    return moved_closings(own, read) + moved_closings(up, read, part=str(task.id))


def reviews_over(engine, task) -> tuple[dict, dict]:
    """The Level-2 reviews on record over `task`: its own, and its split parent's."""
    parent = engine.graph.get_parent(task.id)
    return engine.get_critique(task.id) or {}, (engine.get_critique(parent.id) or {}) if parent is not None else {}


def bodies_of(engine, task, criteria) -> dict:
    """{test: digest of the body the witness read} — kept on a closing, so a delivery that changes one is said."""
    return {k: digest(b) for k, b, _ in tests_read(engine, task, criteria) if b is not None}


def _pins_only(pins, labels: dict) -> list[str]:
    """Each (node, criterion) as the witness runs it: its neutral label (`labels`) and its PINNED CHECKS, never its prose —
    nor its name, which carries prose (`the_path_is_resolved_once`) a witness reads as what it checks. A criterion decides what
    its pins probe (A1(i), `PINS_DECIDE`); shown its description, the witness read «revise answers a refusal with a reply
    carrying it» as what a test checking only that revise does not raise checks, and closed what by hand is not decided
    (the six held findings of the dev graph, 2026-12-05)."""
    return [f"- {labels[(n, c.name)]}:" + "".join("\n" + line for line in pinned_lines(c.check, "    "))
            for n, c in pins]


def _now() -> str:
    return datetime.now().isoformat(sep=" ", timespec="microseconds")


def _bare_clauses(g: dict) -> dict:
    """`g` with its clauses as stored — as its readings said them, and the split the witness ran where it is not they; the
    witness's working verdicts left off."""
    told, mine = _said(g, "told"), _said(g)
    return {**{k: v for k, v in g.items() if k not in ("clauses", "told")}, **({"clauses": mine} if mine else {}),
            **({"told": told} if told and told != mine else {})}


def _said_clauses(g: dict) -> dict:
    """The clauses of `g` as its record keeps them (`_bare_clauses`)."""
    return {k: v for k, v in _bare_clauses(g).items() if k in ("clauses", "told")}


def _checks_in(pins, said, labels: "dict | None" = None) -> list:
    """(node, name) of the (node, criterion) `pins` a witness's `fails` name — by the label it was shown (`labels`), as
    `[node] name` or by the name as a word, every one so named (`pool_named`) —, or by a pinned check's own stated
    behaviour, which a model names a check by as often: read by its name alone, a delivery without the commit it must
    carry passed every pin the witness had said it fails (the dev graph, 2026-12-05)."""
    flat = lambda t: " ".join(str(t).split()).lower()
    shown = {l: k for k, l in (labels or {}).items() if k in {(n, c.name) for n, c in pins}}
    by_label = {shown[m[1]] for x in said if (m := re.match(r"\s*(P\d+)\b", str(x))) and m[1] in shown}
    said = [x for x in said if not re.match(r"\s*P\d+\b", str(x))]
    by_pin = {(n, c.name) for n, c in pins for p in c.check or () if (b := flat(p.behaviour))
              and any(b in flat(x) or (len(flat(x)) > 12 and flat(x) in b) for x in said)}
    return sorted(set(pool_named([(n, c.name) for n, c in pins], said, paths=True)) | by_pin | by_label)


def _pool(engine, task, read: dict, part=None) -> list:
    """(node id, criterion) of the split `read`'s `witness_pool` for `part`, as the graph holds them now: what decides
    an obligation, in the deciding call and its witness alike."""
    nodes = {str(t.id): t for t in [task, *engine.graph.get_active_children(task.id)]}
    return [(n, c) for n, name in witness_pool(read, part) if n in nodes for c in nodes[n].spec.criteria if c.name == name]


def _pins_for(engine, task, read: dict, g: dict, named, part: bool) -> list:
    """(node id, criterion) of what the witness runs a finding's falsifiers through: its pool over the split `read`
    (`_pool`), the ones `named` first, all of them where none is named."""
    pool = _pool(engine, task, read, g.get("part") if part else None)
    # …every one of them, the named first: a name is what set the witness off, never a bound on it — an obligation is
    # decided by the criteria as they stand, and one the deciding call did not name refused a clause it named none for
    # (F22's equality, held by `joined_tree_holds` where `each_item_settled` was named: the dev graph, 2026-12-05)
    hit = set(pool_named([(n, c.name) for n, c in pool], named or ()))
    return sorted(pool, key=lambda p: (p[0], p[1].name) not in hit)


#: a held finding with no clauses told apart on record (a record older than them, a reading that gave none, or one whose
#: falsifiers name no one result) — split once, from its words and the clauses its readings gave, and fixed on the finding
#: — each clause of it naming, under `of`, the one it splits where the finding came with clauses of its own
CLAUSES_SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "n": {"type": "string"}, "clauses": {**CLAUSES, "items": {**CLAUSES["items"], "properties": {
        **CLAUSES["items"]["properties"], "of": {"type": "string"}}}}}, "required": ["n", "clauses"]}}}, "required": ["items"]}
CLAUSES_MARK = "# EACH OBLIGATION, IN ITS OWN WORDS"


#: what a retry is told of the falsifiers its last split did not tell apart (`untold`), and what it is asked instead, so
#: it is not the same draw again
REPEATED = "a split before named these falsifiers for more than one clause"
RETOLD = {TWICE: (REPEATED, "name what each is about"),
          EITHER: ("a split before joined alternative results in these falsifiers",
                   "alternative outcomes are a clause each; one state named by a list is said with no comma, semicolon "
                   "or dash before its «or»")}


#: how many more times a finding whose split failed or gave falsifiers not told apart is split again before it is left unsplit
CLAUSES_RETRIES = 2
#: …and a criterion's description: one more, its unread said on the review and read again at the next
CRITERION_RETRIES = 1


def _whose(x: dict) -> set:
    """What of the clauses it was given a split's item `x` gives a falsifier of its own: each by its number (`of`; one
    falsifier for several is none of theirs), or by its words."""
    cs = [c for c in x.get("clauses") or () if isinstance(c, dict) and str(c.get("admits", "")).strip()]
    return {at[0] for c in cs if len(at := _ranged(c.get("of", ""))) == 1} | {str(c.get("clause", "")) for c in cs}


def _in_its_place(g: dict) -> str:
    """Where the sentence of a finding kept from a part stood (`decompose.cuts`), for the one who splits it and the one who runs its
    results: «exits 1» names no case alone, and a check of another case was read to refuse it. '' for any other finding."""
    text = str(g.get("stood") or "").replace("\n", "\n   | ")
    return (f"\n   said of the sentence between ⟦ and ⟧ in this text, at each marked place, in the case it stands in there and no other — a "
            f"check of another case, or of one of the places alone, does not refuse it:\n   | {text}") if text else ""


def _clauses(engine, task, llm, gs: list, part: bool, stage, retries: int = 0) -> list:
    """`gs`, each with `told`, the clauses its witness runs (`review.clauses_of`): those its readings gave, else split now
    from the obligation's words and those clauses — no pin shown — in
    one call per DECIDE_BATCH, again up to `CLAUSES_RETRIES` times (`retries`, where given). One whose split failed, still gives falsifiers not
    told apart or leaves a clause of its readings without one, keeps none and its `unsplit` why, so nothing closes it this round: its first reading as one clause is a
    disjunction, and one pin refusing one disjunct closed a seven-clause finding (critic, 2026-12-07)."""
    out = [{**{k: v for k, v in g.items() if k != "unsplit"}, "told": _clauses_of(g)} for g in gs]
    need = [g for g in out if not g["told"]]
    # …one with none owes its own words a split, never the first reading as they stand: with what it was held on, both are listed
    given = lambda g: _owed(g) if _said(g) or not g.get("raised") else [{"clause": str(g.get("obligation", "")), "admits": ""}, *_owed(g)]
    listing = lambda cs: (" — its clauses, each owed at least one `admits` of its own, its number under `of`: "
                          + " ".join(f"({k}) {c['clause']}" for k, c in enumerate(cs, 1))) if cs else ""
    for _ in range(1 + (retries or CLAUSES_RETRIES)):
        for batch in [need[i:i + DECIDE_BATCH] for i in range(0, len(need), DECIDE_BATCH)]:
            listed = "\n".join(f"{i + 1}. {_bare(g, str(g['part'])) if part else g.get('obligation')}"
                              + (f" — it is broken by: {r}" if (r := _first_reading(g)) else "")
                              + listing(given(g)) + "".join(f" — {RETOLD[w][0]}: {'; '.join(fs)}; {RETOLD[w][1]}"
                                                                   for w, fs in (g.get("_untold") or {}).items())
                              + _in_its_place(g)
                              for i, g in enumerate(batch))

            def split():
                """The batch's one call; None where it failed."""
                try:
                    return parse_structured(llm.complete(
                        prompt=f"{CLAUSES_MARK}\n{listed}\n\n{CLAUSES_ASK.strip()} Answer per number (`n`)."
                               + schema_instruction(CLAUSES_SCHEMA),
                        context="You split obligations into their clauses. Nothing else.") or "", CLAUSES_SCHEMA)
                except Exception:
                    log.warning(f"splitting held findings into clauses failed on {task and task.id}", exc_info=True)
            # …its own calls labelled, never «the last»: another question may be asked beside it, and a failed one books none
            parsed = fan(llm, (split,), lambda ask: ask(), stage)[0]
            got = {str(x.get("n", "")).strip(): x for x in (parsed or {}).get("items") or ()}
            for i, g in enumerate(batch, 1):
                x = got.get(str(i)) or {}
                said, whose = _said(x), _whose(x)
                left = [c["clause"] for k, c in enumerate(given(g), 1) if k not in whose and c["clause"] not in whose]
                g["told"] = [] if left else _clauses_of(x)
                if g["told"]:
                    g.pop("unsplit", None)
                else:
                    why = _untold(said)
                    g["unsplit"], g["_untold"] = ("the split failed" if not said else "; ".join(why) or
                                                  f"no result of its own named for {'; '.join(left)}"), why or g.get("_untold")
        need = [g for g in need if not g["told"]]
        if not need:
            break
    for g in out:
        g.pop("_untold", None)
    return out


#: What the re-check asks: whether a pinned check probes what the obligation's own words name — never whether no result
#: could get past the pins. No finite set of checks excludes a class without bound, so that question had one answer, and
#: every round named a fresh form of one ban for a new criterion and a new part: 11 rounds, 77 minutes, 19 parts from 9,
#: no work started (coreutils, 2026-11-03). What a check does not reach is its residue (§8.4), read at contact (§3.5).
_DECIDE_ASK = ("Each numbered line is asked by itself. Under a `##` heading, an obligation in its own words, stand the clauses "
               f"of it and, last, «{REST}»: what those words name that no clause above it states. A line under no heading is an "
               "obligation in its own words, whole. For EACH number decide one thing only: does a pinned check of the "
               "criteria as they now "
               "stand — the node's own and its split's — probe every behaviour or condition the line names, a check "
               "in words counting for the obligation its criterion's `asked` quotes? {pins} A "
               "ban is a clause like any other: a check that refuses the thing it forbids decides it, and another "
               f"disguise of that thing is the check's residue. «{REST}» is decided where the words name nothing more, or a "
               "check probes what more they name; what it was held on before stands under it, to be decided with it. "
               "Answer for EVERY number, in one list or the other: those decided (`decided`), with for each the names of the "
               "pinned checks or criteria that probe it (`decided_by`); and for each still undecided (`open`) its number alone "
               "(`n`), its `kind`, and under `admits` ONE result that passes the criteria as they stand and breaks that line — "
               "the result itself, naming what it is about, never that a check is missing. Name nothing those words do not: "
               "what the goal carries was enumerated "
               "when it was read, and this round is about what the criteria decide. ")


def goal_of(engine, task) -> str:
    """The GOAL a node's Level-2 reading reads (FM-1.f, §8.3): where the person sets it (`Engine.persons_words`) his
    words — the goal as given, then the request and his words at the go and on revisions, each once —, for the plan's
    goal may narrow what he asked and completeness is checked against what he asked; elsewhere its description, its
    issuer's words."""
    return "\n\n".join(utterances(engine, task))


def utterances(engine, task) -> list[str]:
    """`goal_of` as the utterances it joins (`Engine.utterances_of`): his words where he sets the goal, a sentence said
    in two acts said twice; else the node's description."""
    words = engine.persons_words(task) if engine is not None else None
    return [w for w in words if str(w).strip()] if words else [task.spec.description]


def _not_rechecked(g: dict, why: str) -> dict:
    """⊥ IS NOT "STILL OPEN". The obligation `g` stands — a check that could not run closes nothing — but
    the reader must be able to tell an assessment from a silence. Two doors reported these
    obligations as "frozen at the first reading" (wave 26, 2026-09-06) with no way to see
    whether the round had re-checked them at all."""
    return {**g, "carried": True, "rechecked": False, "first_reading": _first_reading(g),
            "admits": (f"(NOT RE-CHECKED this round — {why}. This obligation stands as it "
                       f"was named when the goal was first read; that is a silence, not a "
                       f"finding that your fix failed. Run the review again.) " + _first_reading(g))}


def _objected(n) -> list[int]:
    """The lines of the list an objection's `n` names (`_ranged`), a part of a line said before words of its own — "1.1: the
    tie" — naming its line: it holds the whole of it. A decimal alone («1.5», «3.11») is a number of his words, and names
    none. Under `decided` a part is no line's: a part decided decides no whole."""
    return _ranged(int(n) if isinstance(n, float) and n.is_integer() else re.sub(
        r"(\d+)(?:\.\d+)+(?=\s*(?:[:)]|\.(?!\d)))", r"\1", str(n)))


def _decide(engine, task, llm, prior: tuple, part: bool = False) -> tuple[dict, ...]:
    """Which of the obligations already named are STILL not decided by this node's criteria.

    LINE BY LINE (`_lines`), numbered straight through: an obligation is decided when every line of it is — its number under
    `decided` and no objection naming it. A line in neither list is asked once more, alone, before it holds.

    AN OBJECTION RELEASES NOTHING, in whatever form it is worded: one whose `n` carries a line's number holds it,
    whatever `decided` says of it, and one whose `n` names no line of the list leaves the answer unread — asked once more,
    then ⊥. Passed over, an objection in the person's own words left its obligation decided by the same answer. One to a line
    that is no recorded clause is remembered (`raised`), its counter-example owed a refusal like a clause's (`review.owed`).
    THE ONE EXCEPTION is an obligation asked for the first time whose every open line the call files as a further instance of
    what a pin runs (`KINDS`): residue, read at contact. Where the obligation gates — on a split, and a go's or a note's words anywhere —
    a second call, asked those lines alone and told nothing of the first, must file them so too or call them decided, else it
    holds; an atomic goal's own words gate nothing and pay no call.

    A cheap assessment over a fixed list, instead of another open-ended reading of the goal. It
    cannot invent an obligation — new ones arrive only when the goal text itself changes — which is
    the point: the gate asks its question once and then checks whether the answers have been met.
    A ⊥ here keeps the list as it stood, because "the check could not run" is not "the gap closed".
    """
    if not prior:
        return _Reading()
    split = "" if part else _split_criteria(engine, task)
    over = (_parts_decided_by(engine, task, prior) if part else
            f"# THE NODE: {task.id}\n\n# GOAL\n{goal_of(engine, task)}\n\n"
            f"# ITS CRITERIA NOW\n{_own_criteria(task) or '- (none)'}\n\n"
            + (f"# THE CRITERIA OF ITS SPLIT (its children's, with their pinned checks)\n{split}\n\n" if split else "")
            + _inputs_section(engine, task))
    count, at = itertools.count(1), []                  # …each obligation's lines, by their numbers
    for g in prior:
        at.append({next(count): line for line in _lines(g)})
    lines = {n for own in at for n in own}

    ask = lambda only: _line_answer(llm, task, over + (
        f"# THE GOAL'S OBLIGATIONS, AS ITS READING NAMED THEM\n{_listed(prior, at, only, part)}\n\n"
        + _DECIDE_ASK.format(pins=PINS_DECIDE) + KINDS_ASK + schema_instruction(STILL_SCHEMA)), lines, only)
    parsed, objections, why = ask(lines)
    if parsed is None:
        log.warning(f"re-checking the undecided obligations on {task.id}: {why} — the list stands "
                    f"unchanged, and each finding says it was not re-checked")
        return _Reading(_not_rechecked(g, why) for g in prior)
    done, by = _called_decided(parsed), list(parsed.get("decided_by") or ())
    if left_out := lines - done - {n for named, _ in objections for n in named}:
        again, more, _ = ask(left_out)
        if again is not None:
            done, by, objections = done | _called_decided(again) & left_out, by + list(again.get("decided_by") or ()), objections + more
    said = _by_line(objections, lines)
    silent = {n for n in lines - done if not said[n]}
    further = {k for k, (g, own) in enumerate(zip(prior, at)) if not g.get("carried") and _further(own, done, said)}
    gated = further if further and (part or engine.graph.get_active_children(task.id)) else {
        k for k in further if act_of(prior[k]) in _ONE_READING}         # …read by one reading, they are the go's to hold
    unagreed = set()
    if gated:
        answer, second, _ = ask({n for k in gated for n in at[k] if said[n]})
        filed, also = _by_line(second, lines), _called_decided(answer or {})
        unagreed = {k for k in gated if any(any(o.get("kind") != FURTHER for o in filed[n]) or not filed[n] and n not in also
                                            for n in at[k] if said[n])}
        said = {n: os + filed[n] if os else os for n, os in said.items()}       # …what the second gives against one holds it too
    out, by, named_by = [], {}, [o for o in by if isinstance(o, dict)]
    for k, (g, own) in enumerate(zip(prior, at)):
        if all(n in done and not said[n] for n in own):
            by[_held(g)] = list(dict.fromkeys(str(x) for o in named_by for x in o.get("by") or ()
                                              if own.keys() & set(_ranged(o.get("n", "")))))
        else:
            out.append(_undecided_now(g, own, said, [n for n in own if n in silent], k in further - unagreed, k in unagreed)
                       | ({"agreed": True} if k in gated - unagreed else {}))      # …two calls': not asked again
    out = _Reading(out)
    out.by = by
    return out


def _listed(prior, at: list, only: set, part: bool) -> str:
    """The obligations `prior` as the deciding call reads them, each by those of its lines (`at`, {number: line}) in `only`:
    under its own words, or those words alone where they are its one line — and what it was held on before."""
    out = []
    for g, own in zip(prior, at):
        if not (shown := [n for n in own if n in only]):
            continue
        words = (f"[{g['part']}] " if part else "") + str(g.get("obligation", ""))
        before = "".join(f"\n   held on before: {r}" for r in g.get("raised") or ()) if max(own) in only else ""
        out.append((f"## {words}\n" + "\n".join(f"{n}. {own[n]}" for n in shown) if len(own) > 1 else f"{shown[0]}. {words}") + before)
    return "\n\n".join(out)


def _line_answer(llm, task, prompt: str, lines: set, asked: set) -> tuple[Optional[dict], list, str]:
    """(the answer to the deciding call `prompt` over the lines `asked`, its objections each with the `lines` it names, why
    it could not be read). One that objects to no line of the list is asked once more, then unread; an objection with neither
    a line nor a counter-example («none») is none.

    THE FIRST ANSWER IS UNREAD, NOT UNSAID. A line it objected to by its number stays so, and what it did not call decided
    stays objected to by the objection it gave no line for — as no further instance: that is a word on a line. Dropped with
    its answer, an objection in the person's own words was released by a second one that forgot it."""
    stands = []
    for _ in range(2):
        try:
            parsed = parse_structured(llm.complete(
                prompt=prompt, context="You assess whether stated criteria decide stated obligations. Nothing else.") or "",
                STILL_SCHEMA)
        except Exception:
            log.warning(f"re-checking the undecided obligations failed on {task.id}", exc_info=True)
            return None, [], "the checker did not answer"
        if parsed is None:
            return None, [], "the checker's answer could not be read"
        said = [(set(_objected(o.get("n", ""))), o) for o in
                (o if isinstance(o, dict) else {"n": o} for o in parsed.get("open") or ())]
        objections = [(named, o) for named, o in said if named and named <= lines]
        nameless = [{**o, "kind": ""} for named, o in said if not (named and named <= lines) and str(o.get("admits") or "").strip()]
        if not nameless:
            again = {n for named, _ in objections for n in named}
            return parsed, objections + [(own, o) for named, o in stands if (own := named - again)], ""
        left = asked - _called_decided(parsed)
        stands = objections + [(left, o) for o in nameless]
    return None, [], "the checker's answer objects to no line of the list, twice"


def _by_line(objections: list, lines: set) -> dict:
    """{line: the objections that name it} of a deciding call's `objections` (`_line_answer`)."""
    return {n: [o for named, o in objections if n in named] for n in lines}


def _called_decided(answer: dict) -> set:
    """The lines a deciding call's answer lists as decided."""
    return {k for n in answer.get("decided") or () for k in _ranged(n)}


def _further(own: dict, done, said: dict) -> bool:
    """Is a line of `own` left undecided, and each such one objected to (`said`), every time as a further instance of what a
    pin runs? One it names no kind for, once, is none."""
    left = [said[n] for n in own if said[n] or n not in done]
    return bool(left) and all(os and all(o.get("kind") == FURTHER for o in os) for os in left)


def _undecided_now(g: dict, own: dict, said: dict, silent: list, further: bool, unagreed: bool = False) -> dict:
    """The obligation `g` as the deciding call left it undecided: its lines `own` ({number: line}), the objections to each
    (`said`), and those it twice gave no answer for (`silent`); `further`, filed as a further instance — `unagreed`, by the
    first call alone.

    A CARRIED FINDING DOES NOT CARRY ITS OLD ARGUMENT. The DECISION here is current — these
    obligations are still undecided by the criteria as they now stand — but the `why`/`admits`
    text was written against the criteria as they stood when the goal was first read. A tester was
    told "No criterion mentions tests at all" while a criterion named `pytest_suite_runs_green` was
    in the set, because the argument enumerated the pre-edit contract (CLI door, 2026-09-02). The
    user acts on the text, so the text may not assert a state of the graph it has not re-read."""
    clauses, admits = {n for n, line in own.items() if len(own) > 1 and line != REST}, lambda o: str(o.get("admits", "")).strip()
    # …AND WHAT IS STILL MISSING, READ NOW. Told only "still undecided" over the first reading's argument — written
    # against criteria long since added — a haiku issuer restated the same root criterion ten times under ten names
    # while the one clause no pin probed (the diagnostic on stderr: every pin sent stderr to /dev/null) was never named
    # to it (GB_coreutils_tnq9d1176). The current counter-example is the finding; the first reading rides behind it.
    now = "; ".join(f"{own[n]}: {admits(o)}" if n in clauses else admits(o) for n in own for o in said[n] if admits(o))
    unheard = "; ".join(f"«{own[n]}»" for n in silent)
    # …and one already open leaves only by being decided, never by a relabel: a pin added that runs the behaviour but not
    # the condition the goal names (load) let a re-check call it a further instance, and adding a pin re-checks only
    # the open list — gone to residue, nothing would name it again while the goal stands (critic over the design). And it
    # files none as background: that is the goal reader's call, made before
    kept = g if further else _with_raised(g, [admits(o) for n in own if n not in clauses for o in said[n] if admits(o)])
    return {**kept, "carried": True, "rechecked": True, "first_reading": _first_reading(g), "kind": FURTHER if further else "",
            # …and with a current counter-example, the first reading is not shown at all: "only cat and sort are
            # pinned", false for an hour, was what the issuer kept answering (critic over e9e19d4)
            "admits": ("(RE-CHECKED against the criteria as they stand now and still not decided by them — "
                       "a NEW pinned check of the clause it names closes it.) "
                       + ("One call filed it as a further case of what a check runs, a second did not agree: it holds. " if unagreed else "")
                       + (f"Asked twice, {NO_ANSWER}{unheard}: until it does, that holds. " if unheard else "")
                       + (f"{STILL_ADMITTED}{now}" if now else
                          "The argument below is the FIRST reading of the goal and does not describe "
                          "the contract as it stands: " + _first_reading(g)))}


def _with_raised(g: dict, more: list) -> dict:
    """`g` with what it is held on beyond its clauses, each once: every one stays owed (`review.owed`), for a later round
    names one of them alone. A split made before one (`told`) is none of it."""
    raised = list(dict.fromkeys([*(g.get("raised") or ()), *(" ".join(r.split()) for r in more)]))
    return g if raised == list(g.get("raised") or ()) else {**{k: v for k, v in g.items() if k != "told"}, "raised": raised}


def _parts_decided_by(engine, task, prior) -> str:
    """What decides the obligations of a split's PARTS (`prior`, each with its `part`): the person's words over the
    split, each part named there with its goal, and the criteria of the split with their pins — the pool its witness
    runs (`_pool`), the one set its answers rest on (`review._about`). An obligation read from the words above the split
    is the split's to carry (§2.4, §8.3): decided by the part's own alone, one a sibling's pin refuses was held until
    that pin was copied into the part (FM-1.e). Never a grandchild's: its rewrite nothing tracks (critic over the design)."""
    parts = [k for i in dict.fromkeys(str(g["part"]) for g in prior) if (k := engine.graph.get_task(TaskId(i)))]
    read = review_read(engine.graph, task)
    pool = list({(n, c.name): (n, c) for k in parts for n, c in _pool(engine, task, read, str(k.id))}.values())
    blocks = "\n\n".join(map(_part_block, parts))
    crits = "\n".join(b for n, c in pool for b in criterion_blocks([c], f"[{n}] ")) or "- (none)"
    return (f"# THE PERSON'S WORDS\n{persons_words_above(engine, task)}\n\n# THE SPLIT OF {task.id}\n\n"
            f"# THE PARTS\n{blocks}\n\n# THE CRITERIA OF THE SPLIT NOW, EACH WITH ITS [node]\n{crits}\n\n"
            + _files_fed([c for _, c in pool])
            + "Each obligation below is its [part]'s, read from the words above the split: any criterion of the split "
              "above decides it — the node's own, its part's or another part's.\n\n")


def _first_reading(g: dict) -> str:
    """The obligation's argument as the goal's first reading wrote it — a carried finding's `admits` is that text
    behind this round's note, and prefixing the stored text again stacked one note per round (four, measured)."""
    return str(g.get("first_reading", g.get("admits", "")))


#: How a pinned command's output is compared, said to every reading that judges what a check refuses, beside the checks
#: that each say what of the run it is (`Probe.compared`): untold, a reader cannot decide whether output printed beside
#: the expected one passes, and what it finds nobody can settle.
COMPARED = ("What of a pinned command's run is compared stands beside its `expect`. The whole output: an output that is the "
            "`expect`, nothing more, less or other, matches. A part of the output: an output that shows the `expect` "
            f"anywhere matches, whatever else it shows. Of a run compared in either way, {OUTPUT_READ}; {EXACT_READ}. Its "
            "exit code alone: the check holds when the run exits 0, whatever it prints.")

#: What a criterion decides, said to BOTH obligation readers — the first reading and the re-check. Said to the first
#: alone, the re-check read the prose and cleared an unprobed clause the first had named (critic, measured 2/2).
PINS_DECIDE = ("A criterion's run is its PINNED CHECKS, listed under it: where a criterion has pinned checks it decides "
               "only what they probe — a clause its own wording names that no pinned check probes is undecided. A "
               "behaviour its pins DO probe is decided: \"any …\" / \"every …\" over it is the pins' sample, its residue "
               "read when the work is validated, never an undecided obligation. A pinned check IN WORDS (no command: "
               "its validator performs it) decides an obligation its criterion's `asked` — the goal's words the "
               "criterion states, shown under it — quotes: no command decides such a requirement, and the validator's "
               "performing that check is its run. " + COMPARED)


def criterion_blocks(criteria, tag: str = "", compared: bool = True) -> list[str]:
    """Each criterion with its pinned checks, one block apiece — what a criterion decides is what its pins probe (A1(i)),
    and a reader shown only the prose counted a clause no pin probes as decided (critic over e379c65)."""
    return [f"- {tag}{c.name}: {c.description}" + (f"\n    asked: «{c.asked}»" if c.asked else "")
            + "".join("\n" + l for l in pinned_lines(c.check, "    ", compared)) for c in criteria]


def _split_blocks(engine, task, compared: bool = True) -> list[str]:
    """The criteria of the node's split — each MAPPED active child's, with its pinned checks. A goal obligation a child's
    pinned check probes is decided: joint sufficiency is carried by the children (§2.4, Thm 1), and the parent's
    validation re-runs the mapped parts' pins on the integrated result (`parts_procedure`); an unmapped DONE child's pins
    it never runs (critic over fe4a6fc). Assessed on the root's own pins alone, the gate opened 16–55 "undecided" findings
    on plans that reached held-out 1.0, 85–90 % of all it found (scratchpad/gatecal, 2026-10-31)."""
    return [b for k in _mapped_kids(engine, task) for b in criterion_blocks(k.spec.criteria, f"[{k.id}] ", compared)]


def _mapped_kids(engine, task) -> list:
    if engine is None:
        return []
    mapped = {str(m.child_id) for m in task.criterion_mappings}
    return [k for k in engine.graph.get_active_children(task.id) if str(k.id) in mapped]


def _split_criteria(engine, task) -> str:
    return "\n".join(_split_blocks(engine, task))


def _inputs_section(engine, task) -> str:
    """The files the goal's deciding pins feed (`_files_fed`)."""
    return _files_fed([c for t in (task, *_mapped_kids(engine, task)) for c in t.spec.criteria])


def _files_fed(criteria) -> str:
    """The files the pins of `criteria` feed, each once — what a probe over a `{inputs}` file decides is in the file."""
    files = input_files(criteria)
    return f"# THE FILES THOSE PINNED CHECKS FEED (`{{inputs}}`, each once, by the name its check gives it)\n{files}\n\n" \
        if files else ""


def _own_criteria(task) -> str:
    return "\n".join(criterion_blocks(task.spec.criteria))


def _deciders(engine, task) -> list[str]:
    """What can decide the node's goal obligations — its own criteria and its split's, each with its pins — as digests.
    An obligation once decided stays decided while every one of these still stands: a pin added decides more, never
    less. One gone or changed — a child dropped or unmapped, a pin rewritten — may have been what decided it."""
    return sorted(hashlib.sha256(b.encode()).hexdigest()[:16]
                  for b in criterion_blocks(task.spec.criteria, compared=False) + _split_blocks(engine, task, compared=False))


#: a split's parts read against the person's words: per part, what its goal obliges that no pin of its own probes
PARTS_SCHEMA = {
    "type": "object",
    "properties": {"gaps": {"type": "array", "items": {
        "type": "object",
        "properties": {"part": {"type": "string"}, "obligation": {"type": "string"}, "admits": {"type": "string"},
                       "sentence": {"type": "string", "description": "the sentence of the part's goal it was read from, as it "
                                                                     "stands there: one, up to its stop, its `;` or its line's end"},
                       "kind": {"type": "string", "enum": list(KINDS)}, "clauses": CLAUSES},
        "required": ["part", "obligation", "admits"]}}},
    "required": ["gaps"],
}


def persons_words_above(engine, task) -> str:
    """The person's recorded words over `task` or the nearest node above it he set (`goal_of`); its own description
    where he set none."""
    return "\n\n".join(utterances_above(engine, task))


def utterances_above(engine, task) -> list[str]:
    """`persons_words_above` as the utterances it joins (`utterances`)."""
    t = task
    while t is not None and not engine.persons_words(t):
        t = engine.graph.get_parent(t.id)
    return utterances(engine, t or task)


def _parts_undecided(engine, task, llm) -> Optional["_Reading"]:
    """Each unsettled part's obligations — its goal read with the person's recorded words above the split — that no
    pinned check of its own criteria probes (FM-1.f, §8.3). Each obligation is named with its part (`[part] …`), so two
    parts' findings are two keys; with `whole`, each part's reading on record with its state (open, residue, background,
    closed), a settled one's as it stood with what was open on it left to contact (`_at_contact`), `ended`, what was open on
    a part that left the split or settled. None where a reading or a deciding call
    did not answer — no verdict, never read as clean.

    THE NODE PATH'S DISCIPLINE, CARRIED TO THE PARTS. Asked at once for what each part's pins do NOT decide, the reading
    named a narrower obligation each round its criteria were edited — 23 of the 29 new findings of the dev graph's last
    round, every one on a part its repair had edited (scratchpad/devgraph/l2_convergence_1205.md). What a goal obliges
    is the goal text's (FM-1.f), so it is read as a node's own goal is (`_undecided_obligations`): every part's goal
    ALONE, without the pins, all the parts in one call, SUFFICIENCY_READINGS such calls unioned; then decided against
    the split's criteria, its witness's pool (`_decide`). While a part's goal stands its reading stands
    (`_parts_standing`): the open list is re-checked where those criteria only grew, the whole reading where one it was
    decided over changed or left, and where only the person's words grew, what they ADD is read, every finding open on
    it kept (A1: one digest of all his words dropped them, unlisted, at his next word). A part read afresh holds its open findings beside the fresh
    reading — where the person's words were restated, its own text unchanged, every one. A part holding a finding whose
    text moved from the one IT was read from (`_text_moved`, by its `read_from`) is read afresh, and each such finding
    asked whether the new text still states it (`_still_stated`): it stands, under its own key with what it carries,
    unless most readings say the text no longer does and the part's fresh reading does not restate it — then it ends,
    listed with why: nothing truthful could close an obligation of a sentence that is gone (§12.16 (ii)). It is stamped
    with the new text only where every reading says it still states it, or the part's fresh reading restates it; split,
    it keeps its own stamp and is asked again, its unsettled rounds counted (`_carried`) — one «yes» of three
    restamping it, a dead finding was kept for good. One a false «no» would end that the fresh reading restates stays
    under its key with what it carried: ended and returned as a new finding, it lost its carried mark, and a deciding
    call that read it decided closed it with no witness run."""
    kids = [k for k in sorted(engine.graph.get_active_children(task.id), key=lambda k: str(k.id))
            if k.state not in (State.DONE, State.ABANDONED)]
    prior = _prior_review(engine, task) or {}
    said = utterances_above(engine, task)
    heard, read = [digest(u) for u in said], review_read(engine._graph, task)
    # …each part stamped with what its obligations are decided over, the split's pool (`review.deciders`): a sibling's
    # pin rewritten re-checks what it decided. Its own keep their bare names, so a record stamped with them alone reads
    # the pool as grown, its open list re-checked — never its goal read again. By digest: the texts stand once, in `read`,
    # and a split of 40 parts holding its 255-criterion pool in each part's entry was a 9.75 MB record (12-10)
    now = {i: {**c, "criteria": {k.removeprefix(f"{i}/"): digest(v) for k, v in deciders(read, i).items()}}
           for i, c in read["children"].items()}
    live = {str(k.id) for k in kids}
    entries = {i: _taken_up(p) if i in live else p for p in _parts_in(prior) for i in [str(p["part"])]}
    ended = tuple({**g, "why": "its part left the split" if i not in now else "its part is settled: contact decides"}
                  for i, p in entries.items() if i not in live for g in p.get("open") or ())
    scopes = {str(k.id): [str(x) for x in k.spec.scope] for k in kids}
    stand = _parts_standing(entries, now, heard, digest("\n\n".join(said)), live, prior.get("claims") or {}, scopes,
                            {i: _blocks(engine, task, read, i) for i in live})
    fresh = [k for k in kids if str(k.id) not in stand]
    read_now, back, half = _parts_read(engine, task, "\n\n".join(said), fresh, llm) if fresh else ({}, (), False)
    if read_now is None:
        return None
    if (added := _words_added(engine, task, llm, said, stand, kids)) is None:
        return None
    news, back, halves = added[0], [*back, *added[1]], added[3] | (set(read_now) if half else set())
    if (answers := _answers_on_parts(engine, task, llm, prior, said, kids, added[2])) is None:
        return None
    _still_open(prior, now, read_now, entries, scopes)
    verdict, gone = _asked_of_its_text(task, llm, kids, entries, now, scopes, read_now, half)
    ended += gone
    asked = {i: s["ask"] + news.get(i, []) for i, s in stand.items()}
    for i, gs in read_now.items():      # …read afresh, a part carries its open findings: those its text still states
        e = entries.get(i) or {}
        asked[i] = _carried(verdict, i, e, _open_of(e), now[i]["goal"], scopes[i], gs)
        for g in gs:
            _fold(asked[i], [g])
    flat = tuple({**g, "part": i} for i in sorted(asked) for g in asked[i])
    left = _still_undecided(engine, task, llm, flat, part=True, claims=prior.get("claims")) if flat else _Reading()
    if any(g.get("rechecked") is False for g in left):
        return None   # …a deciding call that did not answer is no verdict: kept as the reading, nothing would re-check it
    whole = [_part_state(i, stand.get(i), now[i], scopes[i], heard, news.get(i, []), read_now.get(i), back, left, i in halves)
             for i in sorted(live)] + [_at_contact(p, prior.get("disputes") or {}) for i, p in sorted(entries.items())
                                       if i in now and i not in live]
    reading = _Reading(g for p in whole for g in p["open"])
    reading.residue = tuple(g for p in whole for g in p["residue"])
    reading.background = tuple(g for p in whole for g in p["background"])
    reading.closed, reading.ended, reading.whole = tuple(map(_named_part, left.closed)), ended, tuple(whole)
    reading.answers_read, reading.unread = answers, bool(halves)
    return reading


def _answers_on_parts(engine, task, llm, prior: dict, said: list, kids, heard: dict) -> Optional[tuple]:
    """`_answers_read` of the answers on `kids`' obligations: the words said since each was given read for its part —
    by the reading `_words_added` made of them (`heard`), or one of their own."""
    by_id = {str(k.id): k for k in kids}

    def read(at, unit):
        """What the words at `at` oblige the part `unit` names, and whether a reading of them gave no answer."""
        if (i := unit.partition("part: ")[2]) in heard.get(at, ({}, False))[0]:
            return heard[at][0][i], heard[at][1]
        got, _, half = _added_read(engine, task, llm, said, at, [by_id[i]])
        return None if got is None else (got.get(i, []), half)
    return _answers_read(prior, {f"part: {i}" for i in by_id}, said, read)


def _words_added(engine, task, llm, said: list, stand: dict, kids) -> Optional[tuple[dict, list, dict, set]]:
    """({part: the obligations the person's added words add to it}, what those readings set aside as background, the
    readings themselves — {positions: ({part: what they oblige}, whether one gave no answer)} —, the parts one did not
    answer of) for every standing part his words only GREW over
    (`_parts_standing`), one reading per set of words said since each was read; None where a reading did not answer."""
    news, back, heard, halves = {}, [], {}, set()
    for at in sorted({s["grown"] for s in stand.values() if s["grown"] is not None}):
        group = [k for k in kids if (stand.get(str(k.id)) or {}).get("grown") == at]
        got, b, half = _added_read(engine, task, llm, said, at, group)
        if got is None:
            return None
        back += list(b)
        heard[at] = got, half
        halves |= set(got) if half else set()
        news.update({i: _new_ones(stand[i]["entry"].get("obligations") or [], gs) for i, gs in got.items()})
    return news, back, heard, halves


def _added_read(engine, task, llm, said: list, at: tuple, kids) -> tuple[Optional[dict], tuple, bool]:
    """`_parts_read` of what the person's utterances at positions `at` of `said` add to `kids`, the rest as context."""
    return _parts_read(engine, task, "\n\n".join(u for k, u in enumerate(said) if k not in at), kids, llm,
                       added="\n\n".join(said[k] for k in at))


def _answers_read(prior: dict, units: set, said: list, read) -> Optional[tuple]:
    """(key, why) for each not_demanded answer of the record `prior` on one of `units` whose text grew by the person's
    words since it was given (`review.grown` of its `text`; one recorded before answers carried it, of the text
    `prior`'s readings read, `review.text_on`): those words read for it (`read(positions, unit)`: what they
    oblige, and whether a reading of them gave no answer; None unread) — why it goes where they state it (FM-1.f: his
    demand is never counted answered), quoting them; '' where they do not — no entry where a reading gave no answer and
    none states it: they are read for it again. What the answer stands or goes by is `review._moved`'s. None where a reading did not
    answer."""
    out, heard = [], [digest(u) for u in said]
    for k, d in (prior.get("disputes") or {}).items():
        if d.get("kind") != "not_demanded" or d.get("unit") not in units:
            continue
        text = d.get("text") or text_on(prior, d["unit"])
        if not text or not (at := tuple(grown(text["words"], heard) or ())):
            continue
        if (heard_ := read(at, d["unit"])) is None:
            return None
        got, half = heard_
        part = d["unit"].partition("part: ")[2]
        words = " ".join(" / ".join(said[i] for i in at).split())
        stated = _restated(got)({"obligation": _bare({"obligation": undecided_text(k)}, part)})
        if stated or not half:
            out.append((k, f"his new words «{words[:160] + '…' * (len(words) > 160)}» state it" if stated else ""))
    return tuple(out)


def _at_contact(entry: dict, disputes: dict) -> dict:
    """A settled part's reading as it stands: nothing of it gates, and what was open on it no check decided, so it is residue,
    told to the person (`review.at_contact`) — save what he answered as not demanded or held decided, his own word on it."""
    answered = {k for k, d in disputes.items() if d.get("kind") in ("not_demanded", "decided_by")}
    return {**entry, "open": [], "residue": [*(entry.get("residue") or ()), *(
        {**g, "settled": True} for g in entry.get("open") or () if finding_key(g) not in answered)]}


def _taken_up(entry: dict) -> dict:
    """The reading `entry` of a part worked again: what its settling left to contact is open, as it was."""
    back = [g for g in entry.get("residue") or () if g.get("settled")]
    return {**entry, "open": [*(entry.get("open") or ()), *({k: v for k, v in g.items() if k != "settled"} for g in back)],
            "residue": [g for g in entry.get("residue") or () if not g.get("settled")]} if back else entry


def _named_part(g: dict) -> dict:
    """A part's finding as the record names it: `[part] …`."""
    return {**g, "obligation": f"[{g['part']}] {_bare(g, g['part'])}"}


def _part_state(i: str, s: Optional[dict], now: dict, scope: list, heard: list, news: list, read_now, back, left,
                half: bool = False) -> dict:
    """Part `i`'s reading with its state after this round: its stamps (goal, scope, criteria, words), what its goal
    obliges, and its open, residue, background and closed — what stood (`s`, its standing) carried where it still
    stands, what this round decided (`left`) beside it. `half`: a reading of this round gave no answer on it — what was
    added is still to be read (the words its entry stood on), or the part whole (`unread`)."""
    e = (s or {}).get("entry") or {}
    mine = lambda xs: [_named_part(g) for g in xs if str(g.get("part")) == i]
    # …what stood and was not asked stands beside what was: added words ask only what they add
    open_ = [*((e.get("open") or ()) if s and not s["ask"] else ()), *mine(left)]
    still = {g["obligation"] for g in open_}
    return {"part": i, "goal": now["goal"], "scope": scope, "criteria": now["criteria"],
            "words": e.get("words") if half and s else heard, **({"unread": True} if half and not s else {}),
            "obligations": _with_over([*(e.get("obligations") or ()), *news] if s else list(read_now or ()), left.decided, i),
            "open": open_,
            "residue": [*((e.get("residue") or ()) if s and s["keep_residue"] else ()), *mine(left.residue)],
            "background": [*((e.get("background") or ()) if s else ()), *(g for g in back if g["part"] == i)],
            "closed": [*(g for g in (e.get("closed") or ()) if s and g["obligation"] not in still), *mine(left.closed)]}


def _part_block(k, label=None) -> str:
    """A part as every reader of it is shown it — its goal and its declared scope exclusions, which bound what the goal
    obliges: one text (`_part_body`), so the reading that names its obligations and the question whether it still
    states one read the same part —, headed by its id or, where the id is no part of the question, a neutral `label`."""
    return f"## PART {label or k.id}\n" + _part_body(k.spec.description, k.spec.scope)


def _part_body(goal: str, scope) -> str:
    """A part's own text: its goal and its scope exclusions."""
    return goal + "".join(f"\n- declared out of scope (never an obligation): {x}" for x in scope)


#: the head of a finding's stamp: the part's own text it was read from (`_part_text`). A stamp headed by the part's id
#: (`OLD_STAMP`) was settled by a question shown the person's words, the split's description and the id beside that text
#: — the parent's goal stamped onto its part (dev graph, 12-08): it reads as moved, asked again of the text alone
OWN_TEXT, OLD_STAMP = "## A PART'S OWN TEXT\n", "## PART "


def _part_text(goal: str, scope) -> str:
    """The stamp a part's finding stands on: the part's own text (`_part_body`), nothing else."""
    return OWN_TEXT + _part_body(goal, scope)


def _text_moved(entry: dict, now: dict, scope: list, g: Optional[dict] = None) -> bool:
    """Whether a part's text — its goal AND its scope exclusions (`goal_key` reads them for a node) — is no longer the
    one its reading on record, or the finding `g` on it (by its own `read_from`), was read from: a scope rewritten is
    the goal rewritten. A record older than the scope stamp keeps its scope. A finding by its own stamp, not its
    entry's: the entry is restamped with each round's text, and findings carried over a rewrite before they were asked
    stayed open on sentences removed days before, under an entry that called the part's text current (dev graph). A
    stamp is the part's own text (`_part_text`); one headed by its id (`OLD_STAMP`) moved; one older, of its goal alone, is
    compared with the goal."""
    r = (g or {}).get("read_from") or entry.get("goal")
    if r and r.startswith((OWN_TEXT, OLD_STAMP)):
        return r != _part_text(now["goal"], scope)
    return r != now["goal"] or entry.get("scope", scope) != scope


def _asked_of_its_text(task, llm, kids, entries: dict, now: dict, scopes: dict, fresh: dict,
                       half: bool = False) -> tuple[dict, tuple]:
    """({(part, obligation): True stated, why gone, None unsettled} for each finding open on a part `kids` whose
    text moved from the one IT was read from (`_text_moved`), asked by `_still_stated`; the gone ones its part's fresh
    reading (`fresh`) does not restate, listed with why — none where a reading of it gave no answer (`half`): it might
    have restated it, `_united`).

    OF THE PART'S OWN TEXT ALONE (§4.3: each node its own claim). Shown the person's words above the split, the split's
    description and each part's id beside its text, the question answered «still stated» for the parent's goal, and
    the parent's obligations were stamped onto the part's current text (dev graph, 12-08): the parent's goal is the
    parent's to answer (§2.4). So each held part is shown as its text alone, under a neutral label."""
    held = {i: gs for k in kids if (e := entries.get(i := str(k.id)))
            if (gs := [g for g in _open_of(e) if _text_moved(e, now[i], scopes[i], g)])}
    label = {i: f"P{n}" for n, i in enumerate(sorted(held), 1)}
    said = _still_stated(task, llm, "# THE PARTS AS THEY NOW STAND\n" + "\n\n".join(
        _part_block(k, label[str(k.id)]) for k in kids if str(k.id) in held), {label[i]: gs for i, gs in held.items()})
    of = {n: i for i, n in label.items()}
    verdict = {(of[n], o): None if half and _gone(v) else v for (n, o), v in said.items()}
    return verdict, tuple({**g, "why": verdict[(i, _bare(g, i))]}
                          for i in held for g in entries[i]["open"] if _gone(verdict.get((i, _bare(g, i))))
                          and not _restated(fresh.get(i) or ())({"obligation": _bare(g, i)}))


def _carried(verdict: dict, i: str, entry: dict, gs, goal: str, scope: list, fresh) -> list:
    """Of part `i`'s findings `gs`, those `verdict` did not end, each stamped (`_stamped`) with the text a reading last
    found it in: stated by every reading, not asked, or restated by the part's fresh reading `fresh` (one every reading
    called gone included), the part's current text (`goal`, `scope`); else — the readings split or did not answer —
    its own whole text, asked again. Its own as a
    goal alone (an older stamp, or the entry's goal) is completed with the scope its entry stood on: the entry takes
    this round's scope, and after a scope-only rewrite a goal stamp would read as unmoved, carried for good."""
    v, again = lambda g: verdict.get((i, _bare(g, i)), True), _restated(fresh)
    return [_stamped(g, v(g) is True or again(g), _part_text(goal, scope), _own_text(entry, g, scope))
            for g in gs if not _gone(v(g)) or again(g)]


def _restated(fresh) -> Callable[[dict], bool]:
    """Whether a fresh reading's findings `fresh` restate a held finding, by its words (`_same_obligation`)."""
    said = [_obligation_words(f.get("obligation", "")) for f in fresh]
    return lambda g: any(_same_obligation(_obligation_words(g["obligation"]), w) for w in said)


def _stamped(g: dict, settled: bool, now: str, was: str) -> dict:
    """A held finding after the question of its text (`_still_stated`): settled, on the text as it stands (`now`), its
    unsettled rounds dropped; else on its own (`was`), asked again, one more unsettled round counted (`unsettled`, named
    on the review from the second, `_beside_lines`)."""
    return ({**{k: v for k, v in g.items() if k != "unsettled"}, "read_from": now} if settled
            else {**g, "read_from": was, "unsettled": g.get("unsettled", 0) + 1})


def _own_text(entry: dict, g: dict, scope: list) -> str:
    """The whole text finding `g` was read from: its stamp, or its goal (its entry's where it has none) with the scope
    its entry stood on (`scope` for an entry older than the scope stamp)."""
    r = g.get("read_from") or entry.get("goal")
    return r if r.startswith((OWN_TEXT, OLD_STAMP)) else _part_text(r, entry.get("scope", scope))


def _open_of(entry: dict) -> list:
    """A part's findings open on its entry, in their own words and carried."""
    return [{**g, "obligation": _bare(g, str(entry["part"])), "carried": True} for g in entry.get("open") or ()]


def _new_ones(whole, got) -> list:
    """Of `got`, the obligations `whole` does not already hold (`_fold`): what the person's added words add."""
    merged = [dict(g) for g in whole]
    _fold(merged, map(dict, got))
    return merged[len(whole):]


def _parts_standing(entries: dict, now: dict, heard: list, legacy: str, live: set, claims: dict,
                    scopes: dict, blocks: dict) -> dict:
    """Which parts' readings stand — {part: {entry, ask, keep_residue, grown}} —, each assessed against its own entry,
    never the record's last `read`: its goal and its scope (`scopes`) unchanged, and the person's words the same or only
    GROWN (`grown`: the positions of those said since it was read, `review.grown` — at a seam he issues they land among
    his others; a record older than them, a one-digest `legacy`, stands only on the same words).
    `ask`: what its re-check asks — the open list where its criteria moved (or its owner claimed one decided) and,
    of the decided, each whose own witnessed deciders moved (`_rests_moved` over `blocks`, the part's pool as the
    trigger reads it), or, decided by the deciding call's word alone, every one where a criterion it was decided over
    was rewritten or left (`keep_residue` false: the re-check names it again). A sibling's rewrite asked again what
    nothing of it had decided."""
    out = {}
    for i, p in entries.items():
        # …nor one holding a finding read from a text since gone: asked, and its fresh reading folded in after; nor one a
        # reading gave no answer on
        if i not in live or p.get("unread") or any(_text_moved(p, now[i], scopes[i], g) for g in [None, *(p.get("open") or ())]):
            continue
        was = p.get("words")
        more = (None if was == heard or was == legacy else
                tuple(grown(was, heard) or ()) if isinstance(was, list) else ())
        if more == ():
            continue
        # …a record that stamped the texts reads as one that stamped their digests
        opened, crit = _open_of(p), now[i]["criteria"]
        crit_was = {n: digested(v) for n, v in (p.get("criteria") or {}).items()}
        grew = all(crit.get(n) == v for n, v in crit_was.items())
        by, read = {g["obligation"]: g for g in opened}, {g.get("obligation") for g in p.get("obligations") or ()}
        moved = lambda g: _rests_moved(g, blocks[i]) if g.get("over") else not grew
        again = [g for g in p.get("obligations") or () if g["obligation"] not in by and moved(g)]
        # …and the open list wherever anything is asked: `_part_state` keeps it as it stood only where nothing is
        held = crit != crit_was or bool(again) or any(finding_key(g) in claims for g in p.get("open") or ())
        ask = [by[o] if o in by else g for g in p.get("obligations") or ()
               if (o := g["obligation"]) in by and held or g in again] + [g for o, g in by.items() if o not in read and held]
        out[i] = {"entry": p, "ask": ask, "keep_residue": grew, "grown": more}
    return out


def _still_open(prior: dict, now: dict, read_now: dict, have: dict, scopes: dict) -> None:
    """What was open on a part with no reading of its own on record (`have`: the entries of those with one), whose
    text stood (`_text_moved`) since the parts were last READ, asked again beside its fresh reading (`read_now`, in
    place): an open finding leaves only by a move of its own. Read afresh without it, the goal-alone reading — coarser than one shown the pins — named none of
    the 17 part findings the live records held open on five dev-graph splits (2026-12-05). Only a parts-read record is
    a base: a round that read nothing stamps `read` with what it did not read, and an old goal's obligation would enter
    the new goal's list (critic over 4a9e4358). The person's words are no condition: they only grow. With them, all a
    reading of a part named where another gave no answer, its text standing: it is read again beside them (`_united`)."""
    stood = ((prior.get("read") or {}).get("children") or {}) if prior.get("parts_read") else {}
    for i in read_now:
        if i not in have and not _text_moved(stood.get(i) or {}, now[i], scopes[i]):
            merged = [{**g, "obligation": _bare(g, i), "carried": True}
                      for g in prior.get("undecided_obligations") or () if g.get("part") == i]
            for g in read_now[i]:
                _fold(merged, [g])
            read_now[i] = merged
        elif i in have and have[i].get("unread") and not _text_moved(have[i], now[i], scopes[i]):
            for g in have[i]["obligations"]:
                _fold(read_now[i], [dict(g)])


def _parts_read(engine, task, words: str, kids, llm,
                added: Optional[str] = None) -> tuple[Optional[dict], tuple, bool]:
    """Every obligation of each part's goal, read ALONE — no criterion shown — with the person's words above the split,
    all the parts in one call (the author's cost rule: seven parts are not seven reads), SUFFICIENCY_READINGS such calls
    unioned and folded by their words within a part (`_fold`): {part: [{obligation, admits, clauses}]}, every part read
    named even where it obliges nothing, and what the readings set aside as background, each with its part, and
    whether one gave no answer (`_united`). With `added`, the person's words said after `words`: only what THEY add to
    each part. None for the first where none answered.
    `stated_by`: the sentence of the part a finding says it was read from, kept only where it is one, word for word."""
    system = (Path(__file__).parent / "prompts" / "parts.md").read_text(encoding="utf-8")
    parts = "\n\n".join(map(_part_block, kids))
    ask = ("Name, for each part, every obligation of its goal, each with the result that would break it." if added is None
           else "Name, for each part, every obligation the person's NEW words add to its goal — nothing his earlier "
                "words or the goal already state —, each with the result that would break it. New words that add "
                "nothing to a part name nothing for it.")
    prompt = (f"# THE PERSON'S WORDS\n{words}\n\n" + (f"# THE PERSON'S NEW WORDS\n{added}\n\n" if added is not None else "")
              + f"# ITS PARTS\n{parts}\n\n{ask}" + CLAUSES_ASK)
    ids, told = {str(k.id) for k in kids}, _units(system, ask, CLAUSES_ASK, schema_instruction(PARTS_SCHEMA))
    own = {str(k.id): _obligation_words(_part_body(k.spec.description, k.spec.scope)) for k in kids}
    sentences = {str(k.id): {as_demanded(s): " ".join(s.split()) for s, _ in pieces_of(k.spec.description)[1]} for k in kids}
    out, back = {i: [] for i in ids}, {i: [] for i in ids}
    staged(f"reading {len(kids)} part(s) against the person's words" + (" he added" if added is not None else ""))

    def _one():
        try:
            return _asked(llm, prompt, system, PARTS_SCHEMA)
        except Exception:
            log.warning(f"the parts reading failed on {task.id}", exc_info=True)
            return None
    read, unread = _united(llm, max(1, SUFFICIENCY_READINGS), _one, Stage.UNDECIDED_OBLIGATIONS)
    if not read:
        return None, (), True
    for parsed in read:
        for g in parsed.get("gaps") or ():
            if (i := str(g.get("part"))) in ids:
                echo = _echoes(str(g.get("obligation", "")), told, own[i])
                # …history, motive, cost, a hold, a line of the reader's own instructions: no duty, set aside and listed
                _fold((back if echo or g.get("kind") == BACKGROUND else out)[i],
                      [{"obligation": str(g.get("obligation", "")), "admits": str(g.get("admits", "")),
                        **({"stated_by": s} if (s := sentences[i].get(as_demanded(g.get("sentence")))) else {}),
                        **_said_clauses(g), **({"echo": True} if echo else {})}])
    return out, tuple({**g, "part": i} for i in sorted(back) for g in back[i]), unread


#: how much of a reading's finding a line of the reader's own instructions must carry for the finding to be its echo,
#: and the fewest content words it must have: a shorter one («it holds under load») shares them with an instruction by
#: chance; and the most of them the part's own text may carry, past which the finding is the part's own sentence
#: reworded. On the dev graph's records every echo had a phrasing at 0.83 or more, of 6 words or more, and shared under
#: half its words with the part's text; of 1069 real phrasings none passed all three, while a rule «nearer the
#: instructions than the part's text» dropped rewordings of a part's own sentences (one at 1.00 against 0.75)
ECHO, ECHO_WORDS, ECHO_OWN = 0.8, 5, 0.5


def _units(*texts: str) -> list[frozenset]:
    """The content words (`_obligation_words`) of each paragraph and bullet of `texts`."""
    return [_obligation_words(u) for t in texts for u in re.split(r"\n\s*\n|\n(?=\s*- )", t) if u.strip()]


def _echoes(text: str, told: list, own: frozenset) -> bool:
    """Whether a reading's finding `text` is a line of the reader's own instructions (`told`, `_units`) rather than of
    the part's own text (`own`): no obligation of the part. Measured 12-08 on the dev graph: a part whose goal spoke of
    how parts are read was listed «Name, for each part, every obligation of its goal…» and «`admits` names ONE result…»,
    the prompt's own lines, as its obligations — compared by the words those lines carry, not by a guess at wording.
    One the part's text carries half of is the part's own, however near an instruction it reads."""
    w = _obligation_words(text)
    by = lambda u: len(w & u) / len(w) if w else 0.0
    return len(w) >= ECHO_WORDS and max(map(by, told), default=0.0) >= ECHO and by(own) < ECHO_OWN


#: a held finding read from a text since rewritten — a part's or the node's own goal —, asked of that text as it now
#: stands: does it still state it?
STATED_SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
    "n": {"type": "string"}, "states": {"type": "boolean"}}, "required": ["n", "states"]}}}, "required": ["items"]}
STATED_MARK = "# EACH OBLIGATION, READ FROM AN EARLIER TEXT OF WHAT IT NAMES"


def _still_stated(task, llm, text: str, held: dict) -> dict:
    """{(id, obligation): True stated, its why gone (`_gone`), None unsettled} for each finding of `held` — {id: the
    findings of the part or node `id` read from a text of it since moved (`_text_moved`, `_undecided_obligations`)} —, each asked
    whether that text as it now stands (`text`, every one asked of, and nothing else: the person's words above it are
    no text of it) still states or implies it: all in one call, SUFFICIENCY_READINGS such calls; {} where none is
    held. It is gone where MOST readings answer no for it — a reading that did not answer it is no «no» —, stated only
    where every reading answers yes, and else unsettled, asked again. One «yes» of three stating it, a false «yes» kept a
    removed sentence's obligation for good (haiku on the dev graph's prompts: F,F,T and T,F,T on removed sentences);
    one «yes» of three holding it, the same finding gated with no lift its sender had (§12.16 (ii)): the sentence was
    removed, `not_demanded` is the person's, and a `decided_by` witness finds no pin refusing a falsifier of a sentence
    that is gone (dev graph, a held split re-sent, 2026-12-08). Gone ends it only where the fresh reading of the new
    text does not restate it, at each caller: its why names both.

    ASKED, NOT RECALLED. Ended where the fresh open-ended reading did not restate it, a finding left over a one-space
    revise whose sentence still stood, and over a rewording below `_same_obligation`'s threshold its key went, the
    owner's claim on it unheard (critic's probe over afe1144d): recall is the reading's sampling, not the text — and a
    decomposer could reroll cosmetic revises until a finding was not recalled. Asked by name of the new text, it leaves
    on most readings' word that the text no longer carries it, the fresh reading not restating it.

    WHY A MAJORITY. Unanimity left a sender who removed the sentence with no lift (§12.16 (ii)): a split vote held the
    finding open and blocking, not_demanded being the person's alone. What keeps a still-stated obligation from a false
    «no» is this vote itself: measured 12-08 on haiku-5-5, 0 «no» in 270 judgements over still-stated sentences under a
    cosmetic revise and a full rewording. The fresh reading's restatement matches by words (`_same_obligation`) and on
    a reworded text restated 0 of 24 held findings: it keeps a restated one under its key, it is no net of its own. An
    obligation only implied by an edited sentence is decided near a coin flip each round and may leave under its key,
    its substance coming back as a fresh finding — the boundary of asking a text by sampling."""
    listed = [(i, g) for i in sorted(held) for g in held[i]]
    if not listed:
        return {}
    prompt = (f"{text}\n\n{STATED_MARK}\n"
              + "\n".join(f"{n}. [{i}] {g['obligation']}" for n, (i, g) in enumerate(listed, 1))
              + "\n\nEach obligation was read from an earlier text of the part or goal it names, since rewritten. For "
                "EACH number decide one thing only: does that text as it now stands "
                "still state or imply it (`states`)? Stated in other words still counts; false only where the new text "
                "no longer carries it.")
    staged(f"asking {len(held)} rewritten text(s) whether they still state {len(listed)} held finding(s)")

    def _one():
        try:
            parsed = _asked(llm, prompt, "You read whether a text states an obligation. Nothing else.", STATED_SCHEMA)
        except Exception:
            log.warning(f"asking whether rewritten texts still state their findings failed on {task.id}", exc_info=True)
            parsed = None
        return {str(x.get("n", "")).strip(): x.get("states") for x in (parsed or {}).get("items") or ()}
    # …not `_united`: a finding ends on most of the readings ASKED for, so one unread counts against it as it is
    said = readings(llm, max(1, SUFFICIENCY_READINGS), _one, Stage.UNDECIDED_OBLIGATIONS)
    return {(i, g["obligation"]): (f"its text no longer states it: {no} of {len(vs)} readings and the fresh reading"
                                   if 2 * no > len(vs) else True if all(v is True for v in vs) else None)
            for n, (i, g) in enumerate(listed, 1) for vs in [[s.get(str(n)) for s in said]]
            for no in [sum(v is False for v in vs)]}


def _gone(verdict) -> bool:
    """Whether `_still_stated`'s verdict on a finding is that its text no longer states it — the why, a string."""
    return isinstance(verdict, str)


def _bare(g: dict, part: str) -> str:
    """An obligation's own words, without the `[part] ` its finding is named by."""
    o = str(g.get("obligation", ""))
    return o[len(part) + 3:] if o.startswith(f"[{part}] ") else o


#: how a sentence no finding of a reading was filed for is said to be broken: it gates in its own words
OWN_WORDS = "a result that does not do what this sentence states"

#: the acts whose words one reading reads, as a note and a go were read before his sentences were: three would only refuse
#: more goes, an unsettled sentence holding as a demanded one
_ONE_READING = ("note", "go")

#: what the numbered words of the person stand under in the question asked of them
WORDS_MARK = "# GOAL — THE PERSON'S WORDS, IN THE ORDER HE SAID THEM"

WORDS_ASK = (
    "\n\nEach numbered sentence `[n]` above is the person's own. Answer `sentences`: for EVERY one of them, `reads` — "
    "`demand` where it states what the result must be or do, else `background` — and `why`, one line, for each "
    "background one; `n` may name several that read the same (\"3-7\", \"2, 4\"). Then name every obligation of the GOAL "
    "its numbered sentences state, under `gaps`: each with the number of the ONE sentence that states it (`sentence`), "
    "the result that would break it (`admits`). What stands un-numbered was read before and is there to be understood "
    "by: list nothing for it.\n\nUnder `starts`, name each numbered sentence (`n`) that gives the command the RESULT is to be "
    "started by, with that command's beginning (`start`) copied letter for letter, up to its first argument or placeholder "
    "and without it: `python tool.py` of «python tool.py DIR». Only the command he wants used: never one he refuses or "
    "corrects later, one of an old or another tool, one he compares the result with, one that sets up or runs tests, nor one "
    "that stands only in a file or a quotation. None, and it is an empty list.")
EARLIER_ASK = (
    "\n\n# WHAT HE SAID BEFORE, STILL ASKED OF THE RESULT\n{listed}\n\nUnder `replaces`, name each of these `[e…]` "
    "sentences (`n`) a numbered one (`by`) now stands in place of: `replaced` where he asks for something else in its "
    "stead («CSV, not JSON»), `withdrawn` where he no longer asks for it and asks for nothing instead. One he says "
    "again is replaced by the sentence that says it. None, and it is an empty list.")
#: how each act's words are headed
_SAID_AS = {"goal": "the goal as given", "request": "his request, what the goal does not hold", "note": "his note on the plan",
            "go": "his words at the go", "revise": "his words on a revision", "verdict": "his words beside a verdict",
            "answer": "his words answering a dispute"}


#: a number said before words of its own («1: the first»), and a second one said so after them; followed by anything else
#: a number is a word of the text itself («10 000 файлов», «1.5 секунды»)
_LED = re.compile(r"\s*\[?(\d{1,6})\]?\s*[.:)](?!\d)")
_LED_AGAIN = re.compile(r"[,;\n]\s*\[?\d{1,6}\]?\s*[.:)](?!\d)")


def _ranged(said) -> list[int]:
    """The numbers one `n` names: 3, "3", "[3]", "3-7", "1, 3-5", "3: its words" — none where any of it names no number."""
    if m := _LED.match(str(said)):
        return [] if _LED_AGAIN.search(str(said), m.end()) else [int(m[1])]
    each = [re.fullmatch(r"\s*(\d{1,6})\s*(?:[-–—]\s*(\d{1,6})\s*)?", x) for x in re.sub(r"[\[\]]", "", str(said)).split(",")]
    return [k for m in each for k in range(int(m[1]), int(m[2] or m[1]) + 1)] if all(each) else []


def _words_prompt(said: list, new: list, node, scope, above: str, earlier) -> str:
    """The question of the person's sentences `new`, each marked `[n]` where it stands in the utterances `said`; `earlier`,
    {`e…`: its text}, what of his is still asked and may be replaced."""
    marks, text = {}, []
    for k, s in enumerate(new, 1):
        marks.setdefault(s["of"], []).append((s["at"][0], f"[{k}] "))
    for u in said:
        t = str(u["said"])
        for at, mark in reversed(marks.get(u["id"], ())):
            t = t[:at] + mark + t[at:]
        text.append(f"## {u['id']} — {_SAID_AS.get(u.get('act'), 'his words')}\n{t}")
    return (f"# THE NODE: {node}\n\n{WORDS_MARK}\n" + "\n\n".join(text)
            + (f"\n\n# HIS WORDS OVER THE WHOLE THIS NODE IS OF (context, never listed)\n{above}" if above else "")
            + "\n\n# DECLARED SCOPE EXCLUSIONS (deliberate absences — never obligations)\n"
            + ("\n".join(f"- {x}" for x in scope) or "- (none declared)")
            + (EARLIER_ASK.format(listed="\n".join(f"[{e}] {t}" for e, t in earlier.items())) if earlier else "")
            + WORDS_ASK + CLAUSES_ASK)


def _words_votes(parsed: Optional[dict], ids: dict) -> dict:
    """{number: {reads, why}} — an answer's explicit verdicts on the sentences numbered in `ids`."""
    return {k: {"reads": v["reads"], "why": str(v.get("why") or "")} for v in (parsed or {}).get("sentences") or ()
            if isinstance(v, dict) and v.get("reads") in ("demand", "background") for k in _ranged(v.get("n")) if k in ids}


def _copied(start) -> str:
    """A command's start as a reading copied it, for comparing by its letters: blanks collapsed, the marks around it off."""
    return " ".join(str(start or "").split()).strip("`'\"«»“”„‘’ ")


def _words_reading(ask, ids: dict, before: dict, node) -> Optional[dict]:
    """One reading of the sentences numbered in `ids` ({n: id}), `ask`(more) its call: {votes: {n: verdict}, found,
    unplaced, replaces: {id of one of `before`: {by, as, why}}, starts: {(sentence id, a command's start)}, None where
    it did not answer that field, or answered it of no one sentence, unread: its second call gave no answer}. A sentence it leaves out is asked for once more, alone;
    one still left out is a demand where its own finding names it, else no vote of it. Its finding never overrules its
    verdict: a duty found in a sentence it calls background is kept, and the votes say what it does. One naming no one
    sentence is taken from no reading — the sentence it came from has every reading's verdict. None: no answer."""
    if (parsed := ask()) is None:
        return None
    votes, more = _words_votes(parsed, ids), {}
    if left := [k for k in ids if k not in votes]:
        more = ask(f"\n\nAn answer before left out the sentence(s) {', '.join(f'[{k}]' for k in left)}: "
                   f"answer `sentences` for these alone, `gaps` an empty list.")
        votes = {**_words_votes(more, ids), **votes}
    out = {"votes": votes, "found": [], "unplaced": [], "replaces": {}, "starts": None, "unread": more is None}
    for g in parsed.get("gaps") or ():
        if not isinstance(g, dict) or not str(g.get("obligation", "")).strip():
            continue
        if len(at := _ranged(g.get("sentence"))) != 1 or at[0] not in ids:
            log.warning("a finding naming no one sentence of the person's on %s is not taken: %s", node, g["obligation"])
            out["unplaced"].append({"obligation": str(g["obligation"]), "why": f"its sentence: {g.get('sentence')!r}"})
            continue
        votes.setdefault(at[0], {"reads": "demand", "why": "its own finding names it"})
        out["found"].append({"obligation": str(g["obligation"]), "admits": str(g.get("admits", "")),
                             **_said_clauses(g), "sentence": ids[at[0]]})
    for r in filter(lambda r: isinstance(r, dict), parsed.get("replaces") or ()):
        e, by = before.get(str(r.get("n", "")).strip().strip("[]")), _ranged(r.get("by"))
        if e and len(by) == 1 and by[0] in ids and r.get("as") in ("replaced", "withdrawn"):
            out["replaces"][e] = {"by": ids[by[0]], "as": r["as"], "why": str(r.get("why") or "")}
    starts = parsed.get("starts")
    if isinstance(starts, list):
        at = [_ranged(x.get("n")) if isinstance(x, dict) else () for x in starts]
        if all(len(k) == 1 and k[0] in ids for k in at):
            out["starts"] = {(ids[k[0]], _copied(x.get("start"))) for k, x in zip(at, starts)}
    return out if votes else None


def _words_round(llm, said: list, new: list, *, node="", scope=(), above: str = "", earlier=(), n: int = 1,
                 stage=Stage.UNDECIDED_OBLIGATIONS) -> Optional[dict]:
    """THE ONE QUESTION ASKED OF THE PERSON'S WORDS, `n` readings of it in one round: what each of his sentences `new`
    ({id, at, …} of the utterances `said`, {id, act, said} in the order said) demands of the result, read with the rest,
    his words above the node and its scope exclusions beside it. {votes: {sentence id: [{reads, why}]}, found: each
    reading's findings, `sentence` the id, unplaced: those naming no one sentence, replaces: {id of one of `earlier`
    (id, text): {by, as, why}} where every reading says so, starts: {(sentence id, a command's start)} every reading
    that answered the field copied alike — a field left out says nothing of his words, an empty list says he gave no
    command, unread: whether a reading gave no answer, to either call (`_united`: nothing is replaced then)}; None where
    none answered."""
    system = (Path(__file__).parent / "prompts" / "undecided.md").read_text(encoding="utf-8")
    ids, before = {k: s["id"] for k, s in enumerate(new, 1)}, {f"e{k}": i for k, (i, _) in enumerate(earlier, 1)}
    user = _words_prompt(said, new, node, scope, above, {e: t for e, (_, t) in zip(before, earlier)})

    def _answer(text: str, schema: dict) -> Optional[dict]:
        # …one with no `starts` is an answer still, and one with no `sentences` at all is asked for them, as one that left
        # some out is
        return next((got for keys in (schema["required"], ["sentences", "gaps"], ["gaps"])
                     if (got := parse_structured(text, {**schema, "required": keys}))), None)

    def _ask(more: str = "") -> Optional[dict]:
        try:
            return _asked(llm, user + more, system, WORDS_SCHEMA, _answer)
        except Exception:
            log.warning(f"a reading of the person's words failed on {node}", exc_info=True)
            return None
    staged("reading what the person's words oblige")
    read, unread = _united(llm, max(1, n), lambda: _words_reading(_ask, ids, before, node), stage)
    if not read:
        return None
    unread = unread or any(r["unread"] for r in read)
    starts = [r["starts"] for r in read if r["starts"] is not None]
    agreed = lambda e: len({(r["replaces"].get(e, {}).get("by"), r["replaces"].get(e, {}).get("as")) for r in read}) == 1
    return {"votes": {i: [r["votes"][k] for r in read if k in r["votes"]] for k, i in ids.items()},
            "found": [r["found"] for r in read], "unplaced": [g for r in read for g in r["unplaced"]],
            "replaces": {e: r for e, r in read[0]["replaces"].items() if agreed(e) and not unread},
            "starts": set.intersection(*starts) if starts else set(), "unread": unread}


def _aligned(was: list, now: list, goal: str) -> list:
    """The sentences `now` of an edited goal (`goal`, its utterance's id), each with the id it takes: one that stood in the
    old text (`was`), in order, keeps its own with his answer to it and what replaced it — never its votes: a sentence is
    read by its neighbours, and with «Phase 2 is parked:» deleted its bullets are demands, though their text is
    unchanged; a new or reworded one is new under `goal`."""
    kept = {}
    for a, b, size in difflib.SequenceMatcher(None, [s["is"] for s in was], [s["is"] for s in now], autojunk=False
                                              ).get_matching_blocks():
        kept.update({b + k: {f: was[a + k][f] for f in ("id", "replaced_by", "answered") if f in was[a + k]} for k in range(size)})
    return [{**s, "id": f"{goal}.{k + 1}", **kept.get(k, {})} for k, s in enumerate(now)]


def _his(engine, task) -> Optional[list]:
    """The person's utterances that make `task`'s goal (`Engine.utterances_of`), those `utterances` joins; None where he
    sets it not."""
    us = engine.utterances_of(task) if engine is not None else None
    return None if us is None else [u for u in us if str(u["said"]).strip()]


def _unread(rec: Optional[dict], us: list) -> list:
    """The ids of the utterances `us` no reading on the record `rec` read, or one of its round gave no answer on
    (`partly`). AN OLD RECORD NEVER READS AS UNREAD: words an
    earlier build heard — an entry with no log position, a description never recorded — count as read, unless the texts
    the record says it read (`goal_words`) do not hold them; words minted since are unread until a round lists them."""
    read, words = _goal_reading_in(rec or {}).get("read") or (), (rec or {}).get("goal_words")
    half = {s.get("partly") for s in _goal_reading_in(rec or {}).get("sentences") or ()}
    was = lambda u: u["id"] not in half and (u["id"] in read if "at" in u else not isinstance(words, list) or digest(u["said"]) in words)
    return [u["id"] for u in us if not was(u)]


def _of(sentence: Optional[str]) -> str:
    """The utterance a sentence's id names."""
    return str(sentence or "").rpartition(".")[0]


def act_of(g: dict) -> str:
    """The act of the person whose words state the obligation `g`; '' where none is named — of a file an earlier build
    wrote, the note it says it is `of`."""
    return _act_of(g.get("sentence")) or str(g.get("of") or "")


def stated(engine, task, got: Optional[dict], act: str) -> list:
    """What the person's words of `act` over `task` oblige of its result, decided or not, after the round `got`; [] where it
    did not run: no list is no claim that they oblige nothing."""
    rec = _prior_review(engine, task) or {}
    sents = {s["id"]: s for s in _goal_reading_in(rec).get("sentences") or ()}
    return [] if got is None else [g for g in rec.get("goal_obligations") or () if act_of(g) == act and obliges(g, sents)]


def _act_of(sentence: Optional[str]) -> str:
    """The act whose words a sentence is of: `note` for `note1.2`, `go` for `root/go1.3`."""
    return re.sub(r"\d+$", "", _of(sentence).rpartition("/")[2])


def _read_words(llm, us: list, rec: dict, *, node="", scope=(), above: str = "", only=None,
                stage=Stage.UNDECIDED_OBLIGATIONS, n: Optional[int] = None) -> Optional[dict]:
    """The person's utterances `us` over the reading of them on `rec`: those it did not read (`only`, those alone) read in
    ONE round, each once — {read, sentences, unplaced} as the record keeps them, new: the ids this round read, asked:
    their sentences', found: the obligations these state, the readings' folded within a sentence, by: each reading's
    own, text: {sentence id: its text}. A sentence the round copied a command's start from holds it as `starts`, where it
    stands there letter for letter, before the documents the request names. A sentence keeps the votes of its round for good; an edited goal is a new act, and is read whole
    (`_aligned`). With nothing unread no call is made; None where a reading could not be read. Three readings read a
    goal and what is added to it, one a note and a go (`_ONE_READING`), or `n`. Where one of them gave no answer
    (`unread`) each sentence of the round says so — `partly`, its utterance —: the utterance is read again, the votes
    given joining those to come."""
    mine = _goal_reading_in(rec)
    new = [u["id"] for u in us] if _goal_read_in(rec) is None and only is None else _unread(rec, us) if only is None else list(only)
    was = list(mine.get("sentences") or ())
    goals = [s for s in was if _act_of(s["id"]) == "goal"]
    cut = {u["id"]: [{"at": [a, b], "is": digest(t), "of": u["id"], "text": t} for a, b, t in _sentences(u["said"])]
           for u in us}
    all_, fresh = [], []
    for u in us:
        if u["id"] in new:
            ss = _aligned(goals if u["act"] == "goal" else [], cut[u["id"]], u["id"])
            fresh += ss
        else:
            now = {s["is"]: s for s in cut[u["id"]]}
            ss = [{**s, "of": u["id"], "text": now.get(s["is"], {}).get("text", "")} for s in
                  (goals if u["act"] == "goal" else [s for s in was if _of(s["id"]) == u["id"]])]
        all_ += ss
    text = {s["id"]: s["text"] for s in all_}
    place = {u["id"]: (u.get("at", -1), k) for k, u in enumerate(us)}
    out = {"read": [u["id"] for u in us if u["id"] in new or u["id"] not in _unread(rec, us)], "new": new, "text": text,
           "unplaced": list(mine.get("unplaced") or ()), "found": [], "by": [], "asked": [s["id"] for s in fresh], "unread": False}
    votes, replaced, starts = {}, {}, {}
    if fresh:
        by_id = {s["id"]: s for s in was}
        # …what he said before and still asks, never a sentence of an utterance read in this same round
        earlier = [(s["id"], s["text"]) for s in all_ if s["of"] not in new and s["text"]
                   and sentence_state(s, by_id) in (DEMANDED, SPLIT)
                   and any(place[s["of"]] < place[f["of"]] for f in fresh)]
        got = _words_round(llm, us, fresh, node=node, scope=scope, above=above, earlier=earlier, stage=stage,
                           n=n or (1 if {_act_of(f["id"]) for f in fresh} <= set(_ONE_READING) else SUFFICIENCY_READINGS))
        if got is None:
            return None
        half = {s["id"]: s.get("votes") or [] for s in was if s.get("partly") in new}
        votes, out["unread"] = {i: half.get(i, []) + v for i, v in got["votes"].items()}, got["unread"]
        at = {s["id"]: place[_of(s["id"])] if _of(s["id"]) in place else (-1, 0) for s in all_}
        # …only by a later one: a sentence an edited goal kept keeps its place in the order he said things
        replaced = {e: r for e, r in got["replaces"].items() if at[e] < at[r["by"]]}
        his = {u["id"]: len(str(u["said"]).partition(DOCUMENTS_NAMED)[0]) for u in us}
        starts = {s["id"]: own for s in fresh if s["at"][0] < his[s["of"]] and (
            own := [{"start": x} for i, x in sorted(got["starts"]) if i == s["id"] and x and x in s["text"]])}
        for gs in got["found"]:
            _fold(out["found"], map(dict, gs))
        out["by"], out["unplaced"] = got["found"], out["unplaced"] + got["unplaced"]
    out["sentences"] = [{**{k: v for k, v in s.items() if k not in ("of", "text")},
                         **({"partly": s["of"]} if out["unread"] and s["id"] in votes else {}),
                         **({"votes": votes[s["id"]]} if s["id"] in votes else {}),
                         **({"replaced_by": replaced[s["id"]]} if s["id"] in replaced else {}),
                         **({"starts": starts[s["id"]]} if s["id"] in starts else {})} for s in all_]
    return out


def with_own_words(reading: dict, have) -> list:
    """The findings of the round `reading` on sentences that oblige (`review.obliges`), with each such sentence of it that
    no finding names — nor one of `have`, what already stands on it — in its own words: his demand is never left ungated
    for want of a finding, and no finding speaks for another sentence. One every reading that answered set aside, another
    giving no answer, demands nothing new: what it held it holds (`review.HALF_READ`)."""
    sents = {s["id"]: s for s in reading["sentences"]}
    named = {g.get("sentence") for g in (*reading["found"], *have)}
    return [g for g in reading["found"] if _demanded(g, sents)] + [
        {"obligation": reading["text"][i], "admits": OWN_WORDS, "sentence": i} for i in reading["asked"]
        if i not in named and _demanded({"sentence": i}, sents)]


def _demanded(g: dict, sents: dict) -> bool:
    """Does a round's finding `g` oblige by what its readings said of its sentence — no reading's silence counted."""
    return obliges(g, sents) and sentence_state(sents.get(g.get("sentence")) or {}, sents) != HALF_READ


def _above_it(engine, task) -> str:
    """The person's words over what `task` is a part of — context for reading the goal he set it; '' at a root, and at a
    seam he issues, whose goal they are part of (`Engine.utterances_of`)."""
    parent = engine.graph.get_parent(task.id)
    return "" if parent is None or engine.issued_by_the_person(task.id) else persons_words_above(engine, parent)


def read_his_words(engine, node_id: TaskId, llm) -> Optional[dict]:
    """The words of the person over `node_id` no reading read, read in one round onto its record, before any plan is
    decided against them: what they oblige stands there `fresh`, the next review's to decide. The round (`_read_words`);
    None where it could not be read, or he sets the goal not."""
    task = engine.graph.get_task(node_id)
    if (us := _his(engine, task)) is None:
        return None
    rec = _prior_review(engine, task) or {}
    got = _read_words(llm, us, rec, node=task.id, scope=task.spec.scope, above=_above_it(engine, task))
    if got is not None and got["new"]:
        keep_words(engine, task, got, rec)
    return got


def keep_words(engine, task, got: dict, rec: Optional[dict] = None) -> None:
    """The round `got` (`_read_words`) onto `task`'s record `rec`, its findings each still to be decided (`fresh`)."""
    whole = tuple((rec or {}).get("goal_obligations") or ())
    _keep_reading(engine, task, {**_goal_reading_in(rec or {}), **_words_of(got)},
                  (*whole, *({**g, "fresh": True} for g in with_own_words(got, whole))), READ_ALONE)


def contract_read(llm, text: str) -> Optional[dict]:
    """A goal's text by itself, read as his words are (`_read_words`), by one reading and onto no record: a standing node's
    contract, for the split of it."""
    return _read_words(llm, [{"id": "goal1", "act": "goal", "said": text}], {}, stage=Stage.AUTHORING_OBLIGATIONS, n=1)


class WordsToBe:
    """The person's words over a goal not yet written into a plan — its own text and what is said of it so far, as its
    creation will mint them (`Engine.utterances_to_be`) —, read at most once: the plan's author asks for what they
    oblige where it needs it, and the plan's close takes the same reading (`stood_on`). `lacks`(programs): those of them
    the place the checks run in has not."""

    def __init__(self, engine, node, goal: str, llm, lacks=lambda programs: []):
        self.us, self.llm, self._read = engine.utterances_to_be(node, goal), llm, None
        self.node, self.lacks = node, lacks

    def read(self) -> Optional[dict]:
        """The round over them; None where it could not be read, asked again by whoever asks next."""
        if self._read is None and (got := _read_words(self.llm, self.us, {}, node=self.node, stage=Stage.AUTHORING_OBLIGATIONS)):
            self._read = got
            for x in self._starts():
                # …the launcher bash would look for: a path is no such name, nor an assignment before it, and a start of one
                # word is the result itself, which no place has before it is built
                words = list(itertools.dropwhile(lambda w: "=" in w, x["start"].split()))
                if "\\" in x["start"]:
                    x["withheld"] = "the command is written with a backslash"
                elif len(words) > 1 and "/" not in words[0] and self.lacks(words[:1]):
                    x["withheld"] = f"the place asked when this plan was written had no `{words[0]}`"
        return self._read

    def starts(self) -> list[dict]:
        """The starts the reading made holds that a check could type, the rest `withheld`, each with why: bash reads no
        backslash path, and where the place has no such program a correct result would fail."""
        return [x for x in self._starts() if "withheld" not in x]

    def _starts(self) -> list[dict]:
        return [x for s in (self._read or {}).get("sentences") or () for x in s.get("starts") or ()]

    def stood_on(self, engine, task) -> None:
        """The reading made, if it was, as the record of the root now written, where its words are the ones read."""
        said = lambda us: [(u["id"], u["said"]) for u in us]
        if self._read and _prior_review(engine, task) is None and said(self.us) == said(_his(engine, task) or ())[:len(self.us)]:
            keep_words(engine, task, self._read)


#: what holds a go whose words a reading did not answer
NOT_RUN = {"obligation": "the reading of the go's words did not run", "admits": "the go given again reads them"}


def words_decided(engine, task, llm, review: dict, us: list, only: list) -> Optional[tuple[dict, tuple]]:
    """The utterances `only` of `us` read over a plan file's reading `review` of its goal, and what they oblige decided
    against its criteria as written: (the reading joined — {goal_reading, goal_obligations, residue}, as the file keeps
    them —, what no pinned check of its criteria decides, `NOT_RUN` with it where a reading gave no answer). Whether words add an obligation is a completeness reading, never a list
    of words: nothing where they state none — an approval in any phrasing. None where the reading did not run, which is
    no claim of none."""
    got = _read_words(llm, us, review if review.get("goal_reading") else {}, node=task.id, scope=task.spec.scope, only=only)
    if got is None:
        return None
    new = with_own_words(got, ())
    left = _still_undecided(engine, task, llm, tuple(new)) if new else _Reading()
    mine = _goal_reading_in(review)
    return ({"goal_reading": {**mine, "open": [*(mine.get("open") or ()), *left],
                              "residue": [*(mine.get("residue") or ()), *left.residue], **_words_of(got)},
             # …and its flat list with them, the one the landing reads: what the go left to contact landed nowhere
             "residue": [*(review.get("residue") or ()), *left.residue],
             "goal_obligations": [*(review.get("goal_obligations") or ()), *_with_over(new, left.decided)]}, (*left, *([NOT_RUN] if got["unread"] else ())))


def stood_read(engine, node_id: TaskId) -> Optional[dict]:
    """The goal reading of a landing that read nothing of it: every utterance the person has said by then, recorded as read
    — what he says from there on is new. None where he sets the goal not."""
    us = _his(engine, engine.graph.get_task(node_id))
    return None if us is None else {"read": [u["id"] for u in us]}


def landed_reading(engine, node_id: TaskId, review: dict, open_, residue) -> dict:
    """The goal reading a go on a plan file lands with — {goal_reading, goal_whole} of its critique —: what the file's
    `review` read of the person's words, `open_` and `residue` its obligations as this go leaves them. Words read that are
    no utterance of his — a note his agent sent, a go another name gave — keep their obligations, under their keys, on no
    sentence."""
    stood, mine = stood_read(engine, node_id), review.get("goal_reading")
    if stood is None:
        return {}
    own = lambda gs: [g for g in gs if "part" not in g and "criterion" not in g]
    if mine is not None:        # …but a request the plan's goal left out: no reading read it, and the next review does
        stood = {"read": [i for i in stood["read"] if i in (mine.get("read") or ()) or _act_of(f"{i}.1") != "request"]}
    if mine is None:
        return {"goal_reading": {"open": own(open_), "residue": own(residue), "background": [], "closed": [], **stood}}
    his = lambda g: g if not g.get("sentence") or _of(g["sentence"]) in stood["read"] else {
        **{k: v for k, v in g.items() if k != "sentence"}, "key": undecided_key(g)}
    return {"goal_reading": {**mine, "open": list(map(his, own(open_))), "residue": list(map(his, own(residue))), **stood,
                             "sentences": [s for s in mine.get("sentences") or () if _of(s["id"]) in stood["read"]]},
            "goal_whole": tuple(map(his, review.get("goal_obligations") or ()))}


def _stated_by(engine, task, whole, sentences):
    """What the utterances at given positions of the goal's oblige, of its obligations `whole` read under their `sentences`
    — for `_answers_read`: his new words are held against his answer off the one reading of them."""
    us, sents = _his(engine, task) or [], {s["id"]: s for s in sentences}

    def read(at, _):
        """What they oblige, and whether one of them is half read."""
        ids = {us[k]["id"] for k in at if k < len(us)}
        return ([g for g in whole if g.get("sentence") and obliges(g, sents) and _of(g["sentence"]) in ids],
                any(s.get("partly") in ids for s in sentences))
    return read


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

    THE PERSON'S WORDS BY ONE READER (docs/applied_gfso_v4_en.md §11.1: an act is a signal on the log). Where he sets the
    goal, each of his utterances is read once, in one round, sentence by sentence (`_read_words`), and no later round votes
    on it: what a sentence obliges is a function of that round's votes and his later sentences (`review.sentence_state`).
    So a criteria-only round reads none of his words — it closes an open obligation, or reopens a known one whose
    decider left. Elsewhere the goal is its issuer's text, read as below.

    WHAT IT STOOD OVER, NEVER DROPPED (A1). Words of the person that only grew are read for what they
    add, the reading standing; a goal rewritten or its scope changed is read afresh. What it was read to carry, open or
    decided, stays — until the text it was read from is gone and the text as it now stands no longer states it.

    …WHILE THE TEXT IT WAS READ FROM STANDS. Each obligation stands on its own `read_from` — the `goal_key` it was read
    under —, the record's where it has none. A text stands while the goal as it now is still holds it: the record's, its
    words all still there in order (`_goal_grew`), or any leading run of the person's words, the scope as it stands.
    One whose text is gone is asked, of the goal as it now stands with his words above the node, whether it is still
    stated (`_still_stated`, as a part's finding is): a majority «no» the fresh reading does not answer by restating it
    ends it, listed with why and dropped from the reading the record keeps — kept there, a decider changing asked it again and opened it (`_to_recheck`). Held,
    nothing truthful could lift it: a pin refusing the falsifier of a sentence that is gone (§12.16 (ii); five dev-graph
    directions, 2026-12-07: history, hold and order sentences removed from a goal left their obligations open). One a
    reading still finds stays under its key, stamped with the text as it stands only where every reading says so.
    Unanimity is no net (`_still_stated`): where one ended, or the readings split or did not answer, the goal is read
    afresh — as it is anyway where it was rewritten —, and one that reading still states comes back, or stays, under
    its key on the text as it stands. One it does not keeps its own stamp, asked again, its unsettled rounds counted
    (`unsettled`, named on the review from the second): one «yes» of three restamping it, a false «yes» kept a removed
    sentence's obligation for good (haiku on the dev graph's `_still_stated` prompts: «status on_hold», F,F,T). Of
    that reading, only a rewritten goal takes what is new: over a goal whose text stands, the reading is the net and
    nothing else. The question reads the text that reading reads: the goal and its scope exclusions. A part's finding
    is never the goal's (`_without_parts`). One stated by a sentence of his that stands is not asked: that sentence's state
    decides it, and one that no longer obliges — replaced by a later sentence, or set aside by the round that read his
    rewritten goal — leaves listed, with why.
    """
    prior, theirs = _without_parts(engine, task, _prior_review(engine, task))
    rec, said = prior or {}, utterances(engine, task)
    # NO READING PARSED IS ⊥, NOT "NO GAPS": returned as `()`, it counted as clean and was stored as the goal's
    # reading — the gate opened, and every later round re-checked the empty list (critic round 9)
    if (got := _goal_round(engine, task, llm, prior, stage)) is None or (
            stood := _stood(engine, task, llm, rec, got, stage)) is None:
        return None
    whole, open_, ended, new, back, unread = stood
    mine, sents, gone = _goal_reading_in(rec), {x["id"]: x for x in got["sentences"]}, {finding_key(g) for g in ended}
    # …AND DECIDED AGAINST THE PLAN, as every later round decides: its criteria, its split's pins and the files they feed
    # (named only by `name@hash`, a probe's SQL read as deciding nothing — `NOT BETWEEN`, 3 reads of 3). Shown the files,
    # the reading itself listed what the pins do not probe, 125 obligations for 45 (c_compiler, haiku, 2026-10-31)
    new = _new_ones(whole, new)
    aside = [{**g, "fresh": True} for g in got["found"] if not _demanded(g, sents)]
    answers = _answers_read(rec, {"goal"}, said, _stated_by(engine, task, [*whole, *new], got["sentences"]))
    asked, residue = _to_recheck(engine, task, {**rec, "goal_obligations": whole,
                                                "goal_reading": {**mine, "open": open_}})
    still = _still_undecided(engine, task, llm, (*(g for g in asked if obliges(g, sents)), *new), stage=stage,
                             claims=rec.get("claims"))
    # …nor does one leave unlisted at authoring, where no review's record is written to compare (`_left`)
    found = _Reading((*still, *_lost(mine.get("open"), task.id, still, still.closed, ended)))
    found.whole, found.background, found.closed = tuple(_with_over(whole + new + aside, still.decided)), tuple(back), still.closed
    found.residue = tuple(g for g in residue if finding_key(g) not in gone and obliges(g, sents)) + still.residue
    found.closed_before = tuple(g for g in _closed_standing(mine, found) if finding_key(g) not in gone)
    found.ended, found.answers_read, found.words = theirs + ended, answers, _words_of(got if got["his"] else {})
    found.unread = unread
    return found


def _goal_round(engine, task, llm, prior: Optional[dict], stage) -> Optional[dict]:
    """The words of `task`'s goal this round reads, over the record `prior`: where the person sets it, his utterances no
    reading read (`_read_words`) — `his`; elsewhere none yet (`_stood` reads the issuer's text whole). With `rewritten`:
    is the text the record's obligations were read from no longer the goal's; `whole`: is the issuer's text read whole;
    `afresh`: is his goal's own text among
    what is read. None where the reading did not run."""
    rec, his = prior or {}, _his(engine, task)
    changed = _goal_changed(prior, task, goal_of(engine, task))
    rewritten = changed and not _goal_grew(prior, task, [digest(u) for u in utterances(engine, task)])
    if his is None:     # …one a reading gave no answer on is read whole again, over what it was read to carry
        return {"his": False, "rewritten": rewritten, "whole": rewritten or _half_read(_goal_reading_in(rec)), "afresh": False,
                "unread": False, "new": [], "sentences": [], "text": {}, "found": [], "asked": []}
    # …each utterance in the one round that finds it unread — but a scope redrawn is what they are read by
    redrawn = _goal_read_in(rec) is not None and rec.get("goal_scope", list(task.spec.scope)) != list(task.spec.scope)
    got = _read_words(llm, his, rec, node=task.id, scope=task.spec.scope, above=_above_it(engine, task),
                      only=[u["id"] for u in his] if redrawn else None, stage=stage)
    # …and a record that says not which texts it read tells no rewrite: nothing of it is read again
    return got and {**got, "his": True, "whole": False, "afresh": any(u["act"] == "goal" for u in his if u["id"] in got["new"]), "rewritten":
                    rewritten and (_goal_read_in(rec) is None or redrawn or isinstance(rec.get("goal_words"), list))}


def _stood(engine, task, llm, rec: dict, got: dict, stage) -> Optional[tuple]:
    """What of the goal reading on `rec` stands beside this round's words `got` (`_goal_round`) — (every obligation it was
    read to carry, those of them open, those ended or no longer obliged, each with why, what the round adds, what is set
    aside as background, whether a reading gave no answer: then none ends, `_united`) —, each obligation whose text moved
    asked of the goal as it now stands. None where the text was not read at all."""
    goal, said, now = goal_of(engine, task), utterances(engine, task), goal_key(task, goal_of(engine, task))
    excluded = "\n".join(f"- {x}" for x in task.spec.scope) or "- (none declared)"
    mine, sents, his = _goal_reading_in(rec), {x["id"]: x for x in got["sentences"]}, got["his"]
    open_ = [{**g, "carried": True} for g in mine.get("open") or ()]
    decided = [dict(g) for g in rec.get("goal_obligations") or () if finding_key(g) not in {finding_key(o) for o in open_}]
    own = lambda g: g.get("read_from") or rec.get("goal_key")
    stand = {now, *(goal_key(task, "\n\n".join(said[:k])) for k in range(1, len(said))),
             *([] if got["rewritten"] else [rec.get("goal_key")])}
    # …one stated by a sentence that stands stands with it, whatever was rewritten around it: the sentence's own state says
    # what it obliges
    on_his = [g for g in [*open_, *decided] if g.get("sentence") in sents]
    moved = [g for g in [*open_, *decided] if g.get("sentence") not in sents and own(g) not in stand]
    verdict = {o: v for (_, o), v in _still_stated(
        task, llm, f"# THE GOAL OF {task.id} AS IT NOW STANDS\n{goal}\n\n# ITS DECLARED SCOPE EXCLUSIONS\n"
                   f"{excluded}", {str(task.id): moved}).items()}
    unsure = [g for g in moved if verdict[g["obligation"]] is not True]
    unread = got["unread"]
    out, back = got["found"], () if got["afresh"] else mine.get("background") or ()
    # …the issuer's goal read whole where it was rewritten; and, the net under a «no», where no sentence of the goal is on
    # record to be it
    if got["whole"] or unsure and not any(_act_of(i) == "goal" for i in sents):
        if (read := _goal_read(llm, task, goal, excluded, stage)) is None:
            return None
        out, back, unread = [*out, *read[0]], read[1] if got["whole"] or got["rewritten"] else back, unread or read[2]
    restated = {g["obligation"] for g in filter(_restated([*out, *on_his]), unsure)}
    ended = tuple({**g, "why": verdict[g["obligation"]]} for g in unsure if not unread and _gone(verdict[g["obligation"]])
                  and g["obligation"] not in restated)
    gone, settled = {finding_key(g) for g in ended}, lambda o: verdict.get(o, True) is True or o in restated
    stamped = lambda g: g if g in on_his else _placed(_stamped(g, settled(g["obligation"]), now, own(g)),
                                                      got["found"] if got["afresh"] else ())
    open_, decided = ([stamped(g) for g in gs if finding_key(g) not in gone] for gs in (open_, decided))
    # …and what a sentence no longer obliges is held by nothing: replaced by a later one, or set aside by the one round
    # that read his rewritten goal. It stays on the reading, asked anew should the sentence oblige again
    lifted = tuple({**g, "why": _why_lifted(sents[g["sentence"]], sents, got["text"])} for g in open_ if not obliges(g, sents))
    kept = {finding_key(g): g if obliges(g, sents) else {**g, "fresh": True} for g in [*open_, *decided]}
    whole = [kept[o] for o in dict.fromkeys([*(finding_key(g) for g in rec.get("goal_obligations") or ()), *kept]) if o in kept]
    return (whole, [g for g in open_ if obliges(g, sents)], ended + lifted,
            with_own_words(got, whole) if his else out if got["whole"] else (), back, unread)


def _placed(g: dict, fresh) -> dict:
    """The held finding `g`, its sentence reworded or never named, on the sentence a fresh reading's findings `fresh` state
    it by — under its own key: with its claims and its answers it is the same finding."""
    said = _obligation_words(g["obligation"])
    f = next((f for f in fresh if _same_obligation(said, _obligation_words(f["obligation"]))), None)
    return g if f is None else {**g, "sentence": f["sentence"], "key": finding_key(g)}


def _why_lifted(s: dict, sentences: dict, text: dict) -> str:
    """Why what the person's sentence `s` stated is asked of the result no more, as the review lists it."""
    by = (s.get("replaced_by") or {}).get("by")
    return (f"he said another in its place: ({by}) «{text.get(by, '')}»" if sentence_state(s, sentences) == REPLACED else
            "his words, read whole as they now stand, ask nothing of the result by its sentence")


def _without_parts(engine, task, prior: Optional[dict]) -> tuple[Optional[dict], tuple]:
    """`prior` without the parts' findings its goal reading holds — named `[part] …` for a part `task` was split into
    —, and those of them open, ended with why. A split root read with its parts (`critique_node`, `root`) recorded theirs
    among its goal's obligations, their part dropped; a decider changing asked them of the goal's own (`_to_recheck`),
    and one its part's reading had ended came back, keyed to no part (dev graph, 2026-12-07). A record whose reading
    held nothing of the goal's own but theirs is taken as unread (`goal_read`), so the goal is read afresh once: that
    record kept only the open flat list, its decided ones lost and the parts' findings in their place, and stripped of
    those it read as a goal obliging nothing — never read again while its text stood (seven dev-graph roots, 19→0)."""
    if not prior:
        return prior, ()
    parts = {str(k.id) for k in engine.graph.get_children(task.id)}
    theirs = lambda g: any(str(g.get("obligation", "")).startswith(f"[{k}] ") for k in parts)
    mine, whole = _goal_reading_in(prior), prior.get("goal_obligations") or ()
    if not any(map(theirs, [*(mine.get("open") or ()), *whole])):
        return prior, ()
    rec = {**prior, "goal_reading": {**mine, **{k: [g for g in mine.get(k) or () if not theirs(g)] for k, _ in _STATE}}}
    if "goal_obligations" in prior:
        rec["goal_obligations"] = [g for g in whole if not theirs(g)]
        rec["goal_read"] = prior.get("goal_read") and bool(rec["goal_obligations"] or not whole)
    return rec, tuple({**g, "why": "a part's finding, not the goal's: its part's own reading decides it"}
                      for g in mine.get("open") or () if theirs(g))


def _goal_read(llm, task, goal: str, excluded: str, stage) -> Optional[tuple[list, list, bool]]:
    """(every obligation the goal was read to carry, what the readings set aside as background, whether one gave no answer,
    `_united`): SUFFICIENCY_READINGS readings of the goal alone, unioned and folded by their words (`_fold`); None where none answered. Asked of a goal the
    person does not set, and of his only as the net under a record older than the reading of his sentences.

    THE GOAL ALONE: the list is the goal's, read without the plan. Asked for what the plan does NOT decide, the reading
    left out what it did, and once its decider left the plan nothing could name it again (critic over f417836)."""
    system = (Path(__file__).parent / "prompts" / "undecided.md").read_text(encoding="utf-8")
    prompt = (f"# THE NODE: {task.id}\n\n# GOAL\n{goal}\n\n"
              f"# DECLARED SCOPE EXCLUSIONS (deliberate absences — never obligations)\n{excluded}\n\n"
              f"Name every obligation of the GOAL, each with the result that would break it." + CLAUSES_ASK)
    staged("reading the goal's obligations")
    out, back = [], []

    def _one():
        try:
            return _asked(llm, prompt, system, UNDECIDED_SCHEMA)
        except Exception:
            log.warning(f"undecided-obligations check failed on {task.id}", exc_info=True)
            return None
    read, unread = _united(llm, max(1, SUFFICIENCY_READINGS), _one, stage)
    if not read:
        return None
    for parsed in read:
        for gap in parsed.get("gaps") or ():
            _fold(back if gap.get("kind") == BACKGROUND else out, [gap])
    return out, back, unread


def _closed_standing(mine: dict, found: "_Reading") -> tuple:
    """What the reading closed before and has not opened again — kept while the reading stands, for the act that lands
    over it to sign (`review.signs`)."""
    still = {finding_key(g) for g in found}
    return tuple(g for g in mine.get("closed") or () if finding_key(g) not in still)


def _fold(found: list, gaps) -> None:
    """One reading's findings into the union of the readings, by the obligation's own words (`_same_obligation`) — of the
    person's words, only within one sentence: folded across them, a citation of one changed the owner of another.

    TWO THAT ONE READING NAMED ARE TWO: never joined to each other, nor both to one of the union — «raises ValueError on
    malformed input», which all three readings told apart, was lost in «…on division by zero». They take their lines nearest
    pair first: by the first match, «exits 1 when the file is missing» took the line of the message printed then, and was
    shown nowhere. The same words are nearest of all and one finding, which is keyed by them. The readings of a part, or of
    a goal the person does not set, give theirs one at a time.

    FOLDED, NOT DROPPED. The threshold is a heuristic and it can be wrong, so the other reading's wording rides along
    with the finding it was folded into: a caller who thinks they are two obligations can see both, and one who does
    not is handed one finding instead of three (2026-08-21). So do its clauses (`joined_clauses`): the first reading's
    alone, a demand only a later one split off was lost. A split made of the shorter list (`told`) is of that list."""
    said, words = lambda g: (g.get("sentence"), g.get("obligation", "")), lambda g: _obligation_words(g.get("obligation", ""))
    gaps, line = [g for g in gaps if words(g)], {}
    alike = [(g, h) for g in gaps for h in found
             if g.get("sentence") == h.get("sentence") and _same_obligation(words(g), words(h))]
    for g, h in sorted(alike, key=lambda p: (said(p[0]) != said(p[1]), -_shared(*map(words, p)))):
        if said(g) not in line and h not in line.values():
            line[said(g)] = h
    for gap in gaps:
        if (same := line.get(said(gap))) is None:
            found.append(gap)
            line[said(gap)] = gap
            continue
        if len(joined := joined_clauses(mine := _said(same), _said(gap))) > len(mine):
            same.pop("told", None)
        if joined:
            same["clauses"] = joined
        if gap["obligation"] not in (phrasings := same.setdefault("also_phrased", [])):
            phrasings.append(gap["obligation"])


class _Reading(tuple):
    """The obligations still open, with `whole`: every one the goal was read to carry, `residue`: what was left open
    as a further instance of what a pin runs (`KINDS`), read at contact, and `background`: what the reading set aside
    as obliging nothing — listed, so what was dropped is seen."""
    whole: tuple = ()
    residue: tuple = ()
    background: tuple = ()
    closed: tuple = ()
    closed_before: tuple = ()
    ended: tuple = ()
    words: dict = {}        # …of a goal the person sets: what was read of his words (`_WORDS`)
    answers_read: tuple = ()
    by: dict = {}
    decided: dict = {}
    unread: bool = False    # …one of its readings gave no answer: what is listed holds, and nothing is released (`_united`)


# Words that carry no obligation on their own — dropped before two findings are compared, so
# "a README exists" and "a README is provided" are one obligation rather than two.
_NOISE = frozenset("a an the is are be to of and or that it its this for with as by on in exists "
                   "provided present available must should shall does do".split())


def _obligation_words(text) -> frozenset:
    """The obligation's content words, for comparing two phrasings of one requirement."""
    cleaned = "".join(c if c.isalnum() or c in "-_ " else " " for c in str(text).lower())
    return frozenset(w for w in cleaned.split() if w not in _NOISE and len(w) > 1)


def _shared(a: frozenset, b: frozenset) -> float:
    """How much of two findings' words they share."""
    return len(a & b) / len(a | b)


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
    return bool(a & b) and _shared(a, b) >= 0.4