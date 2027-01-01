"""Typed result of the L2 validate — the structural gate + the causal-correctness CHECKER verdict.

(Two removed extremes, for provenance: the analyst⊥validator monolithic critic was E2-refuted — polices
form, can't move content; its replacement, the decompose SEARCH prompt in diff mode, was the
OPPOSITE extreme — a hole-hunt is the decomposer's question ("what is missing"), not Level 2's
("does the declared mapping causally entail"). The checker asks canon §9.1's own question.)
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class NodeCritique:
    """Per-node L2 result. gate_passed=False ⇒ L2 not run (leaf or L0/L1 failed).

    The CHECKER pass is ADVISORY (L2 is not an acceptance blocker): per parent criterion a verdict
    sufficient/insufficient/uncertain with the named causal gap, plus semantic FM-2 conflicts.
    `semantic_covered` is True (every criterion sufficient, no conflicts) / False (gaps or conflicts
    below) / None (no verdict — no LLM, gate failed, call failed, or the verdict was INCOMPLETE:
    a missing per-criterion entry is never read as clean)."""
    node_id: str
    gate_passed: bool
    l0l1_failures: tuple[str, ...] = ()      # check names that gated L2 out
    semantic_covered: bool | None = None
    semantic_findings: str = ""              # rendered gaps/conflicts (advisory, human-readable)
    criteria_verdicts: tuple[dict, ...] = () # [{criterion, verdict, why}] — one per parent criterion
    conflicts: tuple[dict, ...] = ()         # [{between: [child ids], why}] — FM-2 semantic residue
    undecided_obligations: tuple[dict, ...] = ()  # [{obligation, admits}] — obligations of the node's
                                             # OWN goal that no pinned check its validation runs decides
                                             # (FM-1.f). A different question from the checker's:
                                             # that one asks whether the CHILDREN carry the parent,
                                             # this one whether the parent carries the GOAL.
                                             # Nothing asked it before 2026-08-21.
    unread: tuple[str, ...] = ()             # what of it (the plan, the goal, the parts) one of several readings gave no
                                             # answer on (`runner._united`): what the others demanded stands on the
                                             # record, nothing is released, and it is read again
    parts_read: bool = False                 # the round read its split's PARTS against the person's words in one
                                             # call (`runner._parts_undecided`): `undecided_obligations` are theirs
    goal_read: bool = False                  # the round ASSESSED the goal's obligations (mined or
                                             # re-checked them). A round that did not leaves the goal
                                             # reading on record untouched: the obligations belong to
                                             # the goal text, and only a reading removes one.
    residue: tuple[dict, ...] = ()           # what a reading named that a finite pin cannot decide: a further instance
                                             # of a behaviour a pin already runs (A1(ii), Lemma 1) — read at contact
                                             # (§9.9 EXPLORE), shown, gating nothing
    background: tuple[dict, ...] = ()        # what a reading set aside as obliging nothing — history, motive, cost, a
                                             # hold: gating nothing, listed so that what was dropped is seen
    closed: tuple[dict, ...] = ()            # each held finding this round closed, with what decided it (`by`): listed,
                                             # so nothing leaves the gate unseen
    parts_obligations: tuple[dict, ...] = ()  # each part's reading and its state, {part, obligations: [{obligation,
                                             # admits, clauses}], goal, criteria, words: [one digest per utterance], open,
                                             # residue, background, closed}: what its goal obliges, decided or not, what it
                                             # was read and decided over, and where each finding of it stands — one owner
                                             # per entry, the record's flat lists derived from these (`runner._flat`)
    goal_reading: dict | None = None         # the node's own goal reading's state, {open, residue, background, closed}:
                                             # the one list its re-check reads back — never a part's (A2)
    goal_whole: tuple[dict, ...] | None = None  # every obligation the node's own goal reading carries after this round,
                                             # decided or not, where the round read it (`runner._undecided_obligations`):
                                             # never a part's finding, never one ended. None: the record's rule
    ended: tuple[dict, ...] = ()             # open findings that left by no decision this round — their part left the
                                             # split or settled, or the text they were read from no longer states them —,
                                             # each with why: listed, never dropped
    answers_read: tuple[tuple[str, str], ...] = ()  # (finding key, why) of each not_demanded answer whose text grew by
                                             # the person's words since it was given, those words read for it: why it
                                             # goes where they state it, '' where they do not (`review._moved`)
    clauses_read: dict | None = None         # {criterion digest: its description's clauses, each `pinned` or not by a pin
                                             # of its own} of the criteria read (`runner.unpinned_clauses`): what a criterion whose text
                                             # stands is not read for again
