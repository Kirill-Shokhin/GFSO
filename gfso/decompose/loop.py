"""The decompose loop — SEARCH (text recall) ↔ AUDIT (structured graph spec), incremental at depth>1.

Reproduces the E2 reference-method as a callable. SEARCH is a plain-text exhaustive hole-hunt; AUDIT is a
forced-structured call emitting the decomposition AS structure (D/Dep/V/N) — the audit is GFSO-aware and
reasons in native model thinking; the GRAPH-form spec is the sole carried state at EVERY depth, and the
ONE textual read of the state is the built graph's own projection (`Engine.project`) — no separate
prose representation exists anywhere.

Refinement is INCREMENTAL: round 1 emits the full spec; every later round the searcher reads the rendered
state and hunts only genuinely new holes, and the auditor emits a FOLD-PATCH (adds/updates/removals only)
that the orchestrator merges programmatically — the model never re-emits converged content, so it cannot
drop or compress it (the ×n re-emission cost and the fold-degradation of the earlier prose-carry loop are
both removed by construction). The loop stops early on ALREADY-COVERED (searcher) or an empty fold (audit).

A decomposition function is **single-level by definition**: it decomposes ONE node into its children.
Recursion = call it again on a child. The flat spec (root criteria + subtasks + mappings + deps + accepted_risks
+ scope) is therefore the correct one-level encoding; deeper trees are separate calls. `depth` is the
iteration count of the search↔audit refinement (the depth-of-working-through dial), not tree depth.
"""
from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

from gfso.adapters.llm.stats import _hint, stat_line, calls_of, refused_by_limit, tag_stage
from gfso.adapters.llm.structured import parse_structured, schema_instruction
from gfso.inflight import staged
from gfso.core.protocol.procedure import (BOUND_TEXT, COMMAND_TEXT, DERIVED_EXITS_0, EXACT_TEXT, EXPECT_TEXT, INPUTS_HELD, MUTATION_TEXT, PROBE_S, PROCEDURE_TEXT, pinned_files,
                                          with_named_files)
from gfso.core.types import LLMProviderPort, Stage
from gfso.config import MODEL_DEFAULT, sufficiency_at_authoring
from gfso.core.graph.review import DEMANDED, SPLIT, said, sentence_state
from gfso.critic.runner import ATOMICITY_PROMPT, ATOMICITY_SCHEMA, OWN_WORDS, contract_read, with_own_words
from gfso.llm import llm_factory
from gfso.decompose.his_command import given
from gfso.decompose.seams import critical_path, waves


def say_progress(msg: str, cb=None) -> None:
    """Human-visible pipeline progress. Always STDERR (stdout is the MCP stdio channel and must stay
    clean); `cb(msg)` additionally forwards to a transport-side channel (e.g. MCP progress
    notifications) when one is wired."""
    print(f"[decompose] {msg}", file=sys.stderr, flush=True)
    if cb is not None:
        try:
            cb(msg)
        except Exception:
            pass  # progress is presentation — it must never break the pipeline


def _spec_line(spec: dict) -> str:
    """Shape readout of a structured spec (what is about to be built), with the chain its seams make it wait on."""
    return (f"spec: {len(spec.get('subtasks', []))} subtasks · {len(spec.get('deps', []))} seams · "
            f"{len(waves(spec))} waves ({' → '.join(critical_path(spec))}) · "
            f"{len(spec.get('root_criteria', []))} root criteria · {len(spec.get('accepted_risks', []))} risks")


def shape(spec: dict) -> tuple[int, int, int]:
    """(|D|, |Dep|, |V|) — V counts root spanning criteria + every child's node-local criteria."""
    n_v = len(spec.get("root_criteria", [])) + sum(len(c.get("criteria", []))
                                                   for c in spec.get("subtasks", []))
    return len(spec.get("subtasks", [])), len(spec.get("deps", [])), n_v

_PROMPTS = Path(__file__).parent / "prompts"
SEARCH_PROMPT = (_PROMPTS / "search.md").read_text(encoding="utf-8")
# …the bound a probe runs under is the engine's own, said where the probe is written (one owner: `procedure.PROBE_S`)
AUDIT_PROMPT = (_PROMPTS / "audit.md").read_text(encoding="utf-8").replace("<PROBE_S>", str(PROBE_S))
AGREE_PROMPT = (_PROMPTS / "agree.md").read_text(encoding="utf-8")
AGREE_SCHEMA = {"type": "object", "required": ["contradictions"], "properties": {"contradictions": {
    "type": "array", "items": {"type": "object", "required": ["node", "criterion", "description_says", "check_requires",
                                                               "task_says", "task_takes"],
                               "properties": {**{k: {"type": "string"} for k in (
                                   "node", "criterion", "description_says", "check_requires", "task_says")},
                                   "task_takes": {"enum": ["description", "check", "open", "both"]}}}}}}

#: what a criterion's `asked` holds — read by rule against the request (`decompose.beyond_the_request`)
ASKED = ("the words of the TASK STATEMENT (the request, or a file it hands in) whose demand this criterion states or "
         "makes decidable, copied verbatim in their own language, a part left out marked `…`. A criterion on how the "
         "result does what those words ask — its exact output, its errors, its edge cases — quotes them; so does a "
         "child's finer criterion. Empty when no words of the statement demand it: then the requirement is the "
         "system's, not the person's, and the plan tells them so")
#: …said over a list of obligations: handed the readings' wording, the author quoted that, which the rule finds nowhere
ASKED_FROM_TASK = ("`asked` is copied word for word from # TASK: the part that states the demand, a part left out marked "
                   "`…`. A line here is mostly a reading's wording of it, so it is not what to copy.")
_NAME_DESC = {"type": "object", "properties": {
    "name": {"type": "string"}, "description": {"type": "string"},
    # THE PROCEDURE, WRITTEN WITH THE CRITERION AND BEFORE ANY WORK. A criterion is a DECIDABLE
    # predicate (§2, A1); "for any accepted program the output matches gcc" decides nothing on its
    # own, and what used to close that gap was the validator inventing a probe set at validation time —
    # a different one each round, so a PASS said only what the validator felt like checking. Authoring
    # it here is the issuer side's job and nobody else's: the user writes the requirement, the
    # system writes the procedure that makes it decidable, and it is fixed before the executor
    # starts (Inv-1, §12.3). Measured on `c_compiler` (2026-09-19/20): the root closed PASS by an
    # independent validator and 205 probes written from the same contract found 34 real divergences.
    "check": {"type": "array", "description":
        "THE DECISION PROCEDURE for this criterion — what will actually be run to decide it, written "
        "NOW, before the work exists. Each item: {behaviour: the conjunct it observes, command: how "
        "to observe it, runnable as written by someone who was not the executor, expect: what the "
        "output must show, exact: true when `expect` is the whole output the command prints on correct work, "
        "false when it is a part of what a passing run prints, the system's run deciding it so — what only words "
        "describe goes in `procedure`, never in a command's `expect`}. A criterion quantified over an infinite domain ('for ANY input …') is "
        "not decidable as text: pin the finite, representative set that decides it — including the "
        "edge cases the requirement implies — and let the residue be visible rather than pretended "
        "away. Refer to the promised interface (the binary, the endpoint, the file) even though it "
        "does not exist yet; that is exactly what makes the check a pre-registered claim. Never "
        "write a command that only restates the criterion ('review the code') — it must produce an "
        "observation someone else can compare with `expect`. Test data the command reads (programs "
        "to compile, documents to parse, request bodies) goes into the probe's own `inputs` and the "
        "command names their directory `{inputs}` (e.g. `for f in {inputs}/*.c; do …; done`): the "
        "system writes them at validation time, so they cannot move under the check. A probe program longer "
        "than a one-line expression, or one carrying quoted data inside a quoted command, is an input too: "
        "put it in `inputs` as a file and run it from `{inputs}` so it still sees the working directory's modules "
        "(`PYTHONPATH=. python {inputs}/edge_cases.py`, each program its own file name) — inlined, one lost "
        "escape makes the probe check the "
        "quoting. Scratch files are the run's own, and what the check writes goes in a directory apart from any "
        "the work reads or counts (`W=$(mktemp -d); O=$(mktemp -d); … $W > $O/out`), never a fixed `/tmp/x` — "
        "nodes are validated at once. Never point a "
        "command at test data the executor will write — its object would change while the check "
        "reads as unchanged.",
        "items": {"type": "object", "properties": {
            "behaviour": {"type": "string"}, "command": {"type": "string", "description": COMMAND_TEXT},
            "expect": {"type": "string", "description": EXPECT_TEXT},
            "procedure": {"type": "string", "description": PROCEDURE_TEXT},
            "exact": {"type": "boolean", "description": EXACT_TEXT},
            "bound_s": {"type": "number", "description": BOUND_TEXT},
            "mutation": {"type": "string", "description": MUTATION_TEXT},
            "inputs": {"type": "array", "description":
                       "files the command reads, pinned with it: relative paths under `{inputs}`, read-only where it runs — a command "
                       "edits one only in a copy it made. " + INPUTS_HELD,
                       "items": {"type": "object", "properties": {
                           "path": {"type": "string"}, "content": {"type": "string"}},
                           "required": ["path", "content"]}}},
            "required": ["behaviour", "command", "expect"]}},
    # WHOSE DEMAND IT IS. A goal's criteria are the person's (§2.2: a capability outside the goal's scope is absent
    # from it); one the system adds is its own, and the person hears it as such (`decompose.beyond_the_request`)
    "asked": {"type": "string", "description": ASKED}},
    "required": ["name", "description", "check"]}

# THE SEAM'S INPUT, COUNTED IN THE SAME CALL. A seam — an independent validation, and a wait for it — belongs
# where one agent's capacity ends (κ bounds executing AND checking, §3.7; a node is a leaf when within it, the
# root not exempt, §15.2; below it an agent self-verifies and presents one result, §10.3). Nobody but the
# decomposer has the plan in view, and estimating a piece of work is the obvious count anyone makes; so it
# writes the volume and its judgement against the named executor, and the build places the seams from them.
_VOLUME = ("the obvious count of the work: roughly how much has to be written (lines, files) and how many "
           "checks run — the ground for the judgement beside it")
_FITS = ("can ONE session of the executor named under # EXECUTOR write this subtask AND run every one of its "
         "checks directly, holding all its requirements at once? Estimated from the volume you counted, "
         "against that executor")
# THE FILES, NAMED: a seam is the claim that the consumer's work reads the producer's output (§2.7), and the claim
# becomes checkable once each part says which files it writes (`seams.seam_problems`)
_WRITES = ("the files (or directories, written with a trailing `/`) this subtask creates or edits, relative to the "
           "work's root — its own, so two "
           "subtasks running at once never write the same file; a file both must edit needs the seam that orders them")
_READS = ("the producer's files (from its `writes`) the consumer needs to WRITE and BUILD its own work — the "
          "declarations it includes, the code it edits or extends. Not an implementation it only links to or runs "
          "through so its probes can run: a function whose declaration the base owns is read from the base")
_RUNS = ("the OTHER subtasks (ids) whose code this subtask's probes execute — a probe through the whole program runs "
         "every part the program is built from; a driver of the subtask's own over the base's interfaces runs only "
         "the base. Empty when its probes run only its own code and the base it builds on. Each one named must be a "
         "producer this subtask waits on: it is checked in a place holding only what it waits on")
_SPLIT_AFTER = ("ONLY for a subtask whose own split cannot be defined yet because it depends on what another subtask "
                "will deliver (its interface, its format, what it turns out to support): `after` names those producer "
                "ids — each must also be a `deps` producer of this subtask — and `why` says what of their result the "
                "split needs. The subtask then keeps its criteria and is split once those results are delivered and "
                "accepted, with them in hand. Omit it whenever the split can be defined now: split it now, or leave it "
                "a leaf; to take back a deferral a part carries, give it with `after: []`")
_WHOLE_FITS = ("the same question for the WHOLE node being split — every subtask together with the "
               "integration: could one session of the named executor build and check all of it? The node is "
               "split for the plan either way; this decides whether its pieces are validated each on its "
               "own or once, at the node, as one executor's work")

_DERIVED = ("ONLY where the work a node's check validates was already delivered (a refusal says so): for every probe this "
            "plan pins there that is not pinned already — a subtask's or the node's changed probe AND the one it "
            "replaces, a probe a criterion adds, every probe of a subtask created under such a node — {criterion, probe: "
            "its command exactly as pinned, derived_by: a command that PRINTS its true expected output WITHOUT running "
            "the work (run where only the probe's pinned inputs stand, `{inputs}` naming them), e.g. python3 with its "
            "standard library}. A probe pinned must print its `expect` (one its exit code decides: its true exit status, 0 "
            "where it holds; pytest over named test files, its exit deciding, owes none); a replaced one must not print "
            "its old one; " + DERIVED_EXITS_0 + ".")

# AUDIT structured output: the decomposition as graph spec (the graph is the artifact; its one
# textual read is Engine.project — the model never emits prose).
AUDIT_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "description":
            "A SHORT title (≤6 words) for the whole node — the UI label; the request text is the full description."},
        "root_criteria": {"type": "array", "description":
            "The node's WHOLE contract: its spanning invariants, AND for each component the goal names requirements "
            "of, one criterion listing those requirements as the goal states them (mapped to that child) — every "
            "requirement of the goal is decided by a criterion here, never only by a child's.",
            "items": _NAME_DESC},
        "subtasks": {"type": "array", "description":
            "The D components. Each: a stable snake_case id, a SHORT name (≤6 words, the node title), a fuller "
            "description, and its own concrete criteria (the requirements of its piece, each with its probes).",
            "items": {"type": "object", "properties": {
                "id": {"type": "string"}, "name": {"type": "string"}, "description": {"type": "string"},
                "criteria": {"type": "array", "items": _NAME_DESC},
                "volume": {"type": "string", "description": _VOLUME},
                "fits_one_session": {"type": "boolean", "description": _FITS},
                "writes": {"type": "array", "items": {"type": "string"}, "description": _WRITES},
                "runs": {"type": "array", "items": {"type": "string"}, "description": _RUNS},
                "split_after": {"type": "object", "description": _SPLIT_AFTER, "properties": {
                    "after": {"type": "array", "items": {"type": "string"}}, "why": {"type": "string"}},
                    "required": ["after", "why"]}},
                "required": ["id", "name", "description", "criteria", "volume", "fits_one_session", "writes",
                             "runs"]}},
        "mappings": {"type": "array", "description":
            "Coverage: which subtask establishes which root criterion (every root criterion → >=1 subtask; "
            "every subtask → >=1 mapping).",
            "items": {"type": "object", "properties": {
                "criterion": {"type": "string"}, "child_id": {"type": "string"}},
                "required": ["criterion", "child_id"]}},
        "deps": {"type": "array", "description":
            "Dep seams: {from: producer subtask id, to: consumer subtask id, glue: the seam truth-maker, reads: what "
            "of the producer's files the consumer's WORK reads}. Every seam is wall time: the consumer waits for the "
            "producer's PASS, so the longest chain of seams is the plan's floor on time.",
            "items": {"type": "object", "properties": {
                "from": {"type": "string"}, "to": {"type": "string"}, "glue": {"type": "string"},
                "reads": {"type": "array", "items": {"type": "string"}, "description": _READS}},
                "required": ["from", "to", "glue", "reads"]}},
        "accepted_risks": {"type": "array", "description":
            "The RISK REGISTER — ONLY uncertain EVENTS with a real materialization probability that this "
            "decomposition ignores. predictability verdict per event: STATISTICAL = P estimable but rare "
            "(justification must state why carrying it as an accepted risk is acceptable); EXTRAORDINARY = genuinely "
            "unprecedented (no precedent AND not derivable from known models); ORDINARY events may NOT be "
            "accepted_risks — they must be a subtask instead. An entry never decides how the result behaves on an "
            "input the goal describes ('lone surrogates are accepted rather than rejected'): that is a behaviour, "
            "certain once built, so it is decided in a criterion, which the validator then checks — an input of a "
            "kind the goal names stays the goal's however large or deep it is, at sizes the environment holds; only "
            "the arrival of what the "
            "goal does not describe at all (load on a scale it never mentions, a failing environment) is an event. "
            "A deliberate SCOPE BOUNDARY (a capability the goal "
            "does not include) is NOT a risk — it has no P: put it in the `scope` field (objectified on the "
            "goal, visible in the graph), NOT here; it also shapes which root_criteria exist.",
            "items": {"type": "object", "properties": {
                "item": {"type": "string"},
                "predictability": {"type": "string", "enum": ["STATISTICAL", "EXTRAORDINARY"]},
                "justification": {"type": "string"},
                "invalidation": {"type": "string", "description": "when to revisit this accepted risk"},
                "p": {"type": "number", "description": "your estimate of the probability the event materializes "
                      "during this goal's run, in (0, 1] — the register's roll-up reads it (§9.4)"},
                "impact": {"type": "string", "description": "what it costs the goal when it does"},
                "component": {"type": "string", "description": "the risk component (a group of correlated factors "
                              "with one root cause) this entry accepts as a group, where it does; else empty"}},
                "required": ["item", "predictability", "justification", "invalidation", "p", "impact"]}},
        "scope": {"type": "array", "description":
            "Deliberate SCOPE-BOUNDARY exclusions — capabilities the goal does NOT include (no materialization "
            "probability; NOT risks, distinct from `accepted_risks`). Each: the excluded capability + why it is "
            "safely out. Recording them here OBJECTIFIES the exclusion ON THE GOAL (it becomes visible in the "
            "graph, not an implicit absence). Emit here every scope-exclusion the basis names in its N section.",
            "items": {"type": "object", "properties": {
                "item": {"type": "string"}, "why_out": {"type": "string"}},
                "required": ["item", "why_out"]}},
        "denial": {"type": "object", "description":
            "This split's own denial by S: the probability that its composition claim is refuted at contact — "
            "the whole FAILs while every child passes. Use the recorded refutation rate of comparable splits when "
            "you were given one; else your estimate, and say what it rests on.",
            "properties": {"p": {"type": "number", "description": "in (0, 1]"},
                           "justification": {"type": "string"}},
            "required": ["p", "justification"]},
        "derivations": {"type": "array", "description": _DERIVED, "items": {"type": "object", "properties": {
            "criterion": {"type": "string"}, "probe": {"type": "string"}, "derived_by": {"type": "string"}},
            "required": ["criterion", "probe", "derived_by"]}},
        "whole_volume": {"type": "string", "description": _VOLUME + " — for the WHOLE node being split"},
        "whole_fits_one_session": {"type": "boolean", "description": _WHOLE_FITS},
    },
    "required": ["name", "root_criteria", "subtasks", "mappings", "deps", "accepted_risks", "denial",
                 "whole_volume", "whole_fits_one_session"],
}

# The repair call PATCHES: every field optional — the corrective audit re-emits ONLY what it changes
# (a full-spec re-emission on a 16-subtask graph cost 33.7k output tokens / 312s, observed live).
# …and what leaves the plan is named, by a repair and a fold alike: nothing leaves by being left out
_REMOVALS = {
    "remove_subtask_ids": {"type": "array", "items": {"type": "string"}, "description":
        "Ballast / merged-away components (their mappings and seams are cleaned up automatically)."},
    "remove_root_criteria_names": {"type": "array", "items": {"type": "string"}},
    "remove_subtask_criteria": {"type": "array", "items": AUDIT_SCHEMA["properties"]["mappings"]["items"], "description":
        "Criteria that leave a subtask (`child_id`), the old name of a renamed one too: one its new text only leaves out "
        "stays. What a removed one demanded leaves the subtask's `description` with it: give the subtask again without the "
        "sentence that states it. A sentence taken out or changed stays as it was, beside what you write, where the TASK's words "
        "ask it, or may; pin it then by a criterion of that subtask whose `asked` is that sentence word for word."},
}
AUDIT_SCHEMA_PATCH = {**AUDIT_SCHEMA, "properties": {**AUDIT_SCHEMA["properties"], **_REMOVALS}, "required": []}

_SUBTASK_ITEM = AUDIT_SCHEMA["properties"]["subtasks"]["items"]

# The FOLD patch (refinement rounds): fine-grained adds/updates/removals ONLY. A top-level field
# replacement (AUDIT_SCHEMA_PATCH) would make `subtasks` ≈ a full re-emission on every round — the
# ×n cost center; the fold instead names the delta and the orchestrator merges it deterministically.
FOLD_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "description":
            "SHORT title (≤6 words) for the whole node — set it on the first fold (empty state); "
            "omit thereafter unless renaming."},
        "add_subtasks": {"type": "array", "items": _SUBTASK_ITEM, "description":
            "NEW D components (genuinely new truth-makers). Same shape as subtasks."},
        "update_subtasks": {"type": "array", "items": _SUBTASK_ITEM, "description":
            "Sharpened EXISTING components, matched by id — each replaces its node wholesale "
            "(re-emit the node complete: name, description, ALL its criteria), but a criterion it leaves out stays: "
            "one leaves only by `remove_subtask_criteria`."},
        **_REMOVALS,
        "add_root_criteria": {"type": "array", "items": _NAME_DESC},
        "add_mappings": {"type": "array", "items": AUDIT_SCHEMA["properties"]["mappings"]["items"]},
        "remove_mappings": {"type": "array", "items": AUDIT_SCHEMA["properties"]["mappings"]["items"]},
        "add_deps": {"type": "array", "items": AUDIT_SCHEMA["properties"]["deps"]["items"]},
        "remove_deps": {"type": "array", "items": {"type": "object", "properties": {
            "from": {"type": "string"}, "to": {"type": "string"}}, "required": ["from", "to"]}},
        "add_accepted_risks": {"type": "array", "items": AUDIT_SCHEMA["properties"]["accepted_risks"]["items"]},
        "remove_accepted_risks_items": {"type": "array", "items": {"type": "string"}},
        "add_scope": {"type": "array", "items": AUDIT_SCHEMA["properties"]["scope"]["items"]},
        "remove_scope_items": {"type": "array", "items": {"type": "string"}},
        "denial": AUDIT_SCHEMA["properties"]["denial"],
        "derivations": AUDIT_SCHEMA["properties"]["derivations"],
        "whole_volume": AUDIT_SCHEMA["properties"]["whole_volume"],
        "whole_fits_one_session": AUDIT_SCHEMA["properties"]["whole_fits_one_session"],
    },
    "required": [],
}


COVERED = "ALREADY-COVERED"

# `fast` pace-suffixes — USER-content additions (frozen prompt CORES untouched; same sanctioned class
# as the ALREADY-COVERED sentinel). Measured on the wordfreq simple task (runs/v2_speed/suffix_*.json):
# baseline 106s/9.8k out → both suffixes 63-77s/5.6-7.4k out, holes==[], 0 repairs, shape parity
# (the audit suffix MUST carry the keep-ACCEPTED_RISKS clause — without it the register got dropped → repair).
# ⚠ SIMPLE TASKS ONLY — measured on the complex T01 reference (2026-07-04): 2× cheaper (325s/32k →
# 167s/17k) but coverage −9/45 on the basis (35→26; V-criteria content is what compresses away).
SEARCH_FAST = ("Pace note: this is a SIMPLE task — keep the enumeration TIGHT: one short line per "
               "hole/component (its falsifier in a few words), no derivations, no re-verification "
               "prose, no closing narration. Completeness of ITEMS matters; wordiness does not.")
AUDIT_FAST = ("Pace note: this is a SIMPLE task — keep the reduction TIGHT: no narration or "
              "self-check text (the structure carries the checks). Names EXACT — drop nothing; the "
              "ACCEPTED_RISKS risk register stays COMPLETE (each risk with its predictability verdict, "
              "its estimate p and impact, justification, invalidation). NB: reworded 2026-07-09 for the prose-free loop; the "
              "measured 63-77s numbers below are from the prose-era wording.")


def enter_stage(llm, label: str) -> None:
    """A stage of the authoring starts: its name on the adapter's live ticks, and on the authoring's in-flight entry."""
    _hint(llm, label)
    staged(label)


def search(llm: LLMProviderPort, request: str, prev_md: str, fast: bool = False, ground: str = "") -> str:
    """THE search call — the holes of the current decomposition (or, with none, the first enumeration); a reply that
    opens with `COVERED` says nothing is missing."""
    if prev_md:
        # The sentinel is an I/O-FORMAT convention only: the frozen prompt already mandates "say so
        # explicitly rather than manufacturing holes" — this fixes the wording so the loop can detect it.
        user = (f"# TASK\n{request}\n\n# CURRENT DECOMPOSITION\n{prev_md}\n\n"
                "A current decomposition is provided — find everything it is still missing or wrongly "
                "scoped (only genuinely new holes, each with its falsifier). If, per your rules, the real "
                f"requirement space is already covered, begin your reply with the single line {COVERED}.")
    else:
        user = f"# TASK\n{request}\n\nFirst pass: no decomposition is provided — produce the exhaustive enumeration."
    user += _ground(ground)
    if fast:
        user += "\n\n" + SEARCH_FAST
    return llm.complete(user, SEARCH_PROMPT)


def _ground(ground: str) -> str:
    """What the split stands on that is neither the task nor a decomposition of it — the results its producers delivered,
    where the split waited for them (`results_a_split_waits_on`) — or '' with none."""
    return "\n\n" + ground if ground else ""


def executor_line(executor: str) -> str:
    """The input fact the fit is estimated against — which executor runs one session."""
    # …AND WHAT A SESSION IS. Named by its model alone, the haiku decomposer estimated coreutils (~1900 lines) beyond one
    # session three times of three, where one bare haiku session had written 1611 lines and run its checks in 38
    # turns; told that a session is an agent working turn by turn with files and a shell, it estimated it within (probe,
    # 2026-10-12). The fit places the seams, so a session misdescribed puts seams below κ that the work pays for.
    return ("\n\n# EXECUTOR\nEach session is one run of " + (executor or "the user's own agent (its model is not "
            "known to the system — estimate against one session of a current coding agent)")
            + ": an agent with file-editing and shell tools working turn by turn — each turn can write or edit a "
              "whole file, or build and run any number of checks — within its turn budget where one is named. "
              "Estimate `fits_one_session` / `whole_fits_one_session` against that session.")


def audit_fold(llm: LLMProviderPort, request: str, state_md: str, holes: str,
                fast: bool = False, executor: str = "", ground: str = "", leaf: list | None = None) -> dict:
    """THE audit call — every round is the same operation (state, findings) → fold-patch; round 1 is
    just the empty-state case (the whole enumeration reduces to the canonical basis as adds). The
    orchestrator carries the full state and merges deterministically — the audit emits ONLY what
    changes, so converged content physically cannot be dropped or compressed by re-emission. `leaf`: the
    obligations of a goal read as one executor's whole (`_reads_as_a_leaf`), its only findings. An answer nothing can
    be built on is asked for once more, what it lacks named."""
    user = (f"# TASK\n{request}\n\n# CURRENT CANONICAL DECOMPOSITION (carried by the orchestrator)\n"
            f"{state_md or '(empty — first round)'}\n\n# NEW FINDINGS TO FOLD IN\n{holes}\n\n"
            "Fold: classify each finding against the current basis — a true duplicate of an existing "
            "item is a no-op; a genuinely new truth-maker is an add; a finding that sharpens an existing "
            "item is an update (re-emit that node complete); ballast or a wrong scope decision is the "
            "corresponding remove/add. On the first round (empty state) this reduces the whole "
            "enumeration to the canonical basis as adds, including `name`. Emit ONLY the changes as a "
            "fold-patch — omitted content is kept verbatim by the orchestrator. Keep the state "
            "well-formed: an added root criterion or subtask carries its coverage (add_mappings); an "
            "added seam names existing subtask ids. If nothing new carries a distinct falsifier, emit "
            "an empty patch.") + _ground(ground) + executor_line(executor) + (LEAF_FOLD if leaf else "")
    if fast:
        user += "\n\n" + AUDIT_FAST
    schema = LEAF_FOLD_SCHEMA if leaf else FOLD_SCHEMA
    patch = llm.complete_structured(AUDIT_PROMPT, user, schema)
    # …THE SCHEMA'S TOP KEYS HOLD ON AN ANSWER WHOSE PARTS NAME NOTHING: no repair round can address a part with no id, and
    # the plan was refused minutes later as "left None, None" (fresh install, 2 of 9 plans, 2026-11-04)
    again = ""
    if nameless := [x for x in patch.get("add_subtasks") or () if not (isinstance(x, dict) and x.get("id"))]:
        keys = sorted(nameless[0]) if isinstance(nameless[0], dict) else type(nameless[0]).__name__
        logging.getLogger(__name__).warning(f"fold: {len(nameless)} part(s) with no id, the first carrying {keys}: asked again")
        again = (f"Your last answer gave {len(nameless)} entries of `add_subtasks` with no `id`. Each entry is a whole part: "
                 "id, name, description, criteria; root criteria go in `add_root_criteria`.")
    elif leaf and not patch.get("add_subtasks") and not refused_by_limit(calls_of(llm)) and (
            unmet := _leaf_unmet(patch.get("add_root_criteria") or (), leaf)):
        again = ("Your last answer does not hold as a leaf's plan:\n- " + "\n- ".join(unmet)
                 + "\nEmit the whole fold-patch again, corrected.")
    if again:
        tag_stage(llm, Stage.AUDIT_FOLD)
        patch = llm.complete_structured(AUDIT_PROMPT, f"{user}\n\n{again}", schema)
    return patch


def apply_removals(s: dict, patch: dict, ops: list) -> None:
    """The removal phase of a fold or a repair (`decompose._patched`), in place: subtasks, criteria, mappings, risks.

    Removals run FIRST and clean what referenced them (a removed subtask takes its mappings
    and seams with it — referential integrity by construction). Split out because the merge
    is three phases and only the first one is about taking things away.
    """
    rm_ids = {str(x) for x in patch.get("remove_subtask_ids") or []} & {str(c.get("id")) for c in s.get("subtasks") or []}
    if rm_ids:
        s["subtasks"] = [c for c in s["subtasks"] if str(c.get("id")) not in rm_ids]
        s["mappings"] = [m for m in s.get("mappings") or [] if str(m.get("child_id")) not in rm_ids]
        s["deps"] = [d for d in s.get("deps") or []
                     if str(d.get("from")) not in rm_ids and str(d.get("to")) not in rm_ids]
        ops.append(f"-D {', '.join(sorted(rm_ids))}")
    rm_rc = {str(x) for x in patch.get("remove_root_criteria_names") or []} \
        & {str(c.get("name")) for c in s.get("root_criteria") or []}
    if rm_rc:
        s["root_criteria"] = [c for c in s["root_criteria"] if str(c.get("name")) not in rm_rc]
        # …one the same answer writes again under its name is changed, not gone: what is mapped to it stays
        again = {str(c.get("name")) for k in ("root_criteria", "add_root_criteria") for c in patch.get(k) or () if isinstance(c, dict)}
        s["mappings"] = [m for m in s.get("mappings") or [] if str(m.get("criterion")) not in rm_rc - again]
        ops.append(f"-V(root) {quoted(sorted(rm_rc))}")
    rm_pc = {(str(x.get("child_id")), str(x.get("criterion"))) for x in patch.get("remove_subtask_criteria") or []
             if isinstance(x, dict)}
    for i, part in enumerate(s.get("subtasks") or []):
        leaves = lambda c: (str(part.get("id")), str(c.get("name"))) in rm_pc
        if gone := [c.get("name") for c in part.get("criteria") or [] if leaves(c)]:
            s["subtasks"] = [*s["subtasks"][:i], {**part, "criteria": [c for c in part["criteria"] if not leaves(c)]},
                             *s["subtasks"][i + 1:]]
            ops.append(f"-V({part.get('id')}) {quoted(gone)}")
    for key, tgt, idf in (("remove_mappings", "mappings",
                           lambda x: (str(x.get("criterion")), str(x.get("child_id")))),
                          ("remove_deps", "deps", lambda x: (str(x.get("from")), str(x.get("to"))))):
        if not (patch.get(key) and s.get(tgt)):
            continue
        rm = {idf(x) for x in patch[key]}
        kept = [x for x in s[tgt] if idf(x) not in rm]
        if len(kept) != len(s[tgt]):
            ops.append(f"-{tgt} {len(s[tgt]) - len(kept)}")
            s[tgt] = kept
    for key, tgt, idf in (("remove_accepted_risks_items", "accepted_risks", lambda x: str(x.get("item"))),
                          ("remove_scope_items", "scope", lambda x: str(x.get("item")))):
        if not (patch.get(key) and s.get(tgt)):
            continue
        rm = {str(x) for x in patch[key]}
        kept = [x for x in s[tgt] if idf(x) not in rm]
        if len(kept) != len(s[tgt]):
            ops.append(f"-{tgt} {len(s[tgt]) - len(kept)}")
            s[tgt] = kept


def quoted(names) -> str:
    """Criteria as a progress line names them: a name may carry commas of its own."""
    return ", ".join(f"«{n}»" for n in names)


def with_left_out(part: dict, was: list, said: list) -> dict:
    """`part` as a repair or a fold writes it again, with each criterion of `was` its new text leaves out, `said` by name:
    taken wholesale, a two-part plan went from 12 criteria of its parts to 6 over its rounds, no line naming one, and its
    go was held on what they had decided (2026-12-28). One leaves only where the answer removes it (`apply_removals`);
    one written under a new name with the old not removed stands beside it — nothing in the answer ties the two."""
    new = part.get("criteria") or []
    here = {str(c.get("name")) for c in new if isinstance(c, dict)}
    left = [c for c in was if str(c.get("name")) not in here]
    if not left:
        return part
    said.append(f"{part.get('id')} keeps {quoted(c.get('name') for c in left)}, left out of its new text and not removed")
    return {**part, "criteria": was if all(c in was for c in new) else [*new, *left]}


def _no_empty_deferral(part: dict) -> dict:
    """The part without a deferral that names no producer — the author's way of saying its split is made now."""
    return {k: v for k, v in part.items() if k != "split_after"} if (
        "split_after" in part and not (part["split_after"] or {}).get("after")) else part


def fold_merge(spec: dict, patch: dict) -> tuple[dict, list[str]]:
    """Deterministic merge of a fold-patch into the carried spec: removals → updates → adds (deduped).
    Removing a subtask cleans its mappings and seams (referential integrity by construction). Returns
    (new spec, human-readable op summary); an empty summary ⟺ the patch changed nothing (converged)."""
    s = {k: (list(v) if isinstance(v, list) else v) for k, v in spec.items()}
    for key in ("subtasks", "root_criteria", "mappings", "deps", "accepted_risks", "scope"):
        s.setdefault(key, [])
    ops: list[str] = []

    if patch.get("name") and patch["name"] != s.get("name"):
        s["name"] = patch["name"]
        ops.append("name")
    for k in ("denial", "whole_volume", "whole_fits_one_session"):
        if k in patch and patch[k] != s.get(k):
            s[k] = patch[k]
            ops.append(k)

    apply_removals(s, patch, ops)
    # …derivations accumulate, a later one for a probe standing over an earlier (`derivations.derivation`): they change no
    # node, so no op
    if patch.get("derivations"):
        s["derivations"] = list(s.get("derivations") or []) + list(patch["derivations"])

    files = _pinned_files(s)
    was = {str(c.get("id")): c.get("criteria") or [] for c in s["subtasks"]}
    kept: list[str] = []
    upd = {str(c.get("id")): with_left_out(_filling_named_inputs(_keeping_the_pinned_inputs(
               dict(c, criteria=_asked_carried(c["criteria"], was.get(str(c.get("id"))) or []))
               if isinstance(c.get("criteria"), list) else c,
               s["subtasks"]), files), was.get(str(c.get("id"))) or [], kept)
           for c in patch.get("update_subtasks", [])}
    changed = [str(c.get("id")) for c in s["subtasks"] if str(c.get("id")) in upd and upd[str(c.get("id"))] != c]
    if changed:
        # …a part's deferral (`split_after`) carried over an update that does not mention it, as its pinned inputs are: a
        # fold sharpening the part's criteria erased the deferral without a word and the part was split blind (critic)
        # …and taken back only by saying so, `after: []` (a customer's refine: "split it now")
        s["subtasks"] = [_no_empty_deferral(({"split_after": c["split_after"]} if c.get("split_after") else {})
                                            | upd[str(c.get("id"))]) if str(c.get("id")) in upd else c
                         for c in s["subtasks"]]
        ops += [f"~D {', '.join(changed)}", *kept]
    unknown_upd = [c for cid, c in upd.items() if cid not in {str(c.get("id")) for c in s["subtasks"]}]

    def _add(tgt: str, items: list, idf) -> None:
        have = {idf(x) for x in s[tgt]}
        new = [x for x in items if idf(x) not in have]
        if new:
            s[tgt] = s[tgt] + new
            ops.append(f"+{tgt} {len(new)}")
    _add("subtasks", [_filling_named_inputs(x, files) for x in patch.get("add_subtasks", [])] + unknown_upd,
         lambda x: str(x.get("id")))
    _add("root_criteria", _filling_named_inputs({"criteria": _asked_carried(patch.get("add_root_criteria", []),
                                                                            spec.get("root_criteria") or [])},
                                                files)["criteria"],
         lambda x: str(x.get("name")))
    _add("mappings", patch.get("add_mappings", []),
         lambda x: (str(x.get("criterion")), str(x.get("child_id"))))
    _add("deps", patch.get("add_deps", []), lambda x: (str(x.get("from")), str(x.get("to"))))
    _add("accepted_risks", patch.get("add_accepted_risks", []), lambda x: str(x.get("item")))
    _add("scope", patch.get("add_scope", []), lambda x: str(x.get("item")))
    return s, ops


def _pinned_files(spec: dict) -> dict[tuple[str, str], str]:
    """{(criterion, file): body} of every file a probe of this plan pins with content — root criteria and subtasks."""
    return pinned_files(list(spec.get("root_criteria") or [])
                        + [c for k in spec.get("subtasks") or [] for c in k.get("criteria") or []])


def _filling_named_inputs(item: dict, files: dict) -> dict:
    """`item`'s criteria, each probe that names files without their content given the content this plan pins under its
    criterion (`procedure.with_named_files`) — the fold's door; the machine issuer's is `issuer._new_child`."""
    return dict(item, criteria=[with_named_files(c, files) for c in (item.get("criteria") or [])])


def _asked_carried(criteria: list, current: list) -> list:
    """`criteria`, each that names no `asked` given the one its namesake in `current` named: the fold writes a part
    anew from the projection, which shows no `asked`, and a person's criterion re-emitted with a sharper check was
    then the system's own, repaired and said so (critic). Absent only: an `asked` the patch writes is its own."""
    said = {str(c.get("name")): c["asked"] for c in current if c.get("asked") is not None}
    return [dict(c, asked=said[str(c.get("name"))]) if "asked" not in c and str(c.get("name")) in said else c
            for c in criteria]


def _keeping_the_pinned_inputs(replacement: dict, current: list) -> dict:
    """A rewritten subtask keeps the FILES its probes pinned, where the command still reads them.

    An update replaces a subtask wholesale, and the model that writes it reads the projection —
    which shows a probe's command and not the corpus behind `{inputs}`. So a refine round that
    touched a subtask for any reason returned criteria whose commands still said `{inputs}` and
    whose inputs were gone: at validation time nothing is laid down, the token is never substituted,
    and the validator is handed a literal `{inputs}`. This is one level deeper than the class
    `extract.py` already records paying for — "one refine round stripped every pinned check off a
    contract that had just been authored with one".

    Matched by criterion name and command, which is what makes it a CARRY rather than a merge: an
    issuer who genuinely moves the corpus writes a different command, or edits the criterion through
    the door that says so."""
    was = {str(c.get("id")): c for c in current}.get(str(replacement.get("id")))
    if not was:
        return replacement
    pinned = {(str(c.get("name")), str(p.get("command"))): p.get("inputs")
              for c in (was.get("criteria") or []) for p in (c.get("check") or []) if p.get("inputs")}
    if not pinned:
        return replacement
    out = dict(replacement)
    # "absent" and "empty" are different acts: an issuer who writes `inputs: []` under the same
    # command has decided to drop the corpus, and writing the old one back would undo his decision
    # silently — the mirror of the loss this carry exists against.
    def _probe(c, p) -> dict:
        if "inputs" in p:
            return p
        was = pinned.get((str(c.get("name")), str(p.get("command"))))
        return dict(p, inputs=was) if was else p

    out["criteria"] = [dict(c, check=[_probe(c, p) for p in (c.get("check") or [])])
                       for c in (replacement.get("criteria") or [])]
    return out


#: …what a repair of a leaf is told of its shape
LEAF_FIX = "\n\nTHIS GOAL IS A LEAF (D = ∅): it carries no parts, mappings or seams — repair its criteria and checks only."
#: …and of what its patch does to the plan (`decompose._patched`)
PATCHED = ("In `root_criteria` and `subtasks` give only the entries you change, each one complete, with all its checks and "
           "their `inputs`: it replaces the old entry of that name (a subtask's `id`). An entry left out of a list you emit "
           "stays as it is, and so does a criterion left out of a subtask you give again: an entry leaves the plan only where "
           "you name it in `remove_subtask_ids`, `remove_root_criteria_names` or `remove_subtask_criteria` — the old name of "
           "one you rename too. Every other field you emit replaces the old one wholesale.")


def audit_fix(llm: LLMProviderPort, request: str, spec: dict, problems: list[str],
               executor: str = "", leaf: bool = False) -> dict:
    """The builder's repair call — a PATCH: the built graph exposed structural holes / lost items; the
    audit corrects its own transcription by re-emitting ONLY the fields it changes (the caller merges).
    Content stays the audit's; this only repairs STRUCTURE (a mapping name that drifted from a criterion
    name, a missing verdict, a lost item)."""
    user = (f"# TASK\n{request}\n\n# YOUR CURRENT DECOMPOSITION (structured)\n```json\n"
            f"{__import__('json').dumps(spec, ensure_ascii=False)}\n```\n\n"
            "# STRUCTURAL PROBLEMS THE BUILT GRAPH EXPOSED\n"
            + "\n".join(f"- {p}" for p in problems)
            + "\n\nEmit a PATCH: ONLY the top-level fields you change; an omitted field is kept as-is. " + PATCHED + " Fix ONLY what the problems "
              "require — exact-match mapping/criterion names, add missing predictability verdicts and STD-1 fields (p, impact, justification, invalidation), restore "
              "lost items; do not rework converged content. Any subtask criteria you re-emit must pass the "
              "per-node completeness test (no Result may pass them all yet fail the node's obligation) — a "
              "patched node carries its concrete obligation, not a coarse restatement; do not re-open "
              "converged nodes you are not patching.") + (LEAF_FIX if leaf else "") + executor_line(executor)
    return llm.complete_structured(AUDIT_PROMPT, user, AUDIT_SCHEMA_PATCH)


def _obligations_first(round_: dict | None) -> list:
    """The goal's obligations for the first fold's findings, off the round that read its words (`runner._read_words`) —
    each to be decided by a pinned check on the part that builds it. A free search handed the first fold what IT found
    missing, and haiku's first plan for c_compiler left 256 of the goal's obligations to no pin (sonnet's: 17); given the
    list, 129 (one haiku reader, 2026-10-31). No reading: the search is the fold's finding.

    ONE READING'S LIST, COMPLETED: each line costs a criterion, and the union of three readings is longer than any. The
    reading whose findings cover the most demanded sentences, and for each demanded sentence it names nothing on, another's
    finding or the sentence in its own words; the others' further findings stand on the record, decided after the plan.
    Last, marked `welcome`, each sentence the readings split on: a demand one reading misfiled is still offered to the
    author, who owes it nothing."""
    if round_ is None:
        return []
    sents = {s["id"]: s for s in round_["sentences"]}
    states = {i: sentence_state(s, sents) for i, s in sents.items()}
    demanded = [i for i in sents if states[i] == DEMANDED]
    on = lambda gs, i: [g for g in gs if g["sentence"] == i]
    best = max(round_["by"], key=lambda gs: len({g["sentence"] for g in gs} & set(demanded)), default=[])
    first = lambda i: next((got for gs in [best, *round_["by"]] if (got := on(gs, i))),
                           [{"obligation": round_["text"][i], "admits": OWN_WORDS, "sentence": i}])
    return [g for i in demanded for g in first(i)] + [
        {**g, "welcome": True} for i in sents if states[i] == SPLIT for g in first(i)]


def _counted(gaps: list) -> str:
    """How long a fold's list of obligations is, as its progress line says it: those owed, the sentences split on apart."""
    split = sum(1 for g in gaps if g.get("welcome"))
    return f"{len(gaps) - split} obligation(s) owed, {split} unsettled"


def _owed_findings(gaps: list) -> str:
    """`_obligations_first`'s list as the full path's fold reads it (a leaf's: `_leaf_findings`)."""
    return ("# THE GOAL'S OBLIGATIONS — every one must be DECIDED by the plan\n"
            "Each line is an obligation of the goal and a result that would break it. Author the split so that EVERY "
            "obligation is refused by a PINNED CHECK on the part that builds the behaviour (one check may decide "
            "several: prefer integrated programs compared against the reference over one-case probes). A requirement "
            "written only as prose in a criterion decides nothing. " + ASKED_FROM_TASK + "\n"
            + _listed(gaps, lambda n: "-")) if gaps else ""


def _as_decided(owed: list, round_: dict) -> tuple[list, list]:
    """`owed` (`_obligations_first` of the round) as the plan will be decided against it: each in its own words, `under` it
    what the readings joined it into (`runner.with_own_words`) — that wording where it is another, and every clause any of
    them gave; and beside them the joined ones no line of `owed` is — decided too, so owed too, but listed apart: the
    readings mostly restate each other, and one that restates a line shares its criterion. A line's own words stay: the
    join goes by shared words, and one of two duties on one condition («exits 1», «prints a message») joined to the other
    was shown nowhere — and where they are a joined one's own, that is the line's, whatever else they were joined to."""
    joined, sents = with_own_words(round_, ()), {s["id"]: s for s in round_["sentences"]}
    of = [next((j for j in sorted(joined, key=lambda j: j["obligation"] != g["obligation"])
                if j["sentence"] == g["sentence"] and g["obligation"] in (j["obligation"], *j.get("also_phrased", ()))), g) for g in owed]
    clauses = lambda j: [c["clause"] for c in said(j)]
    beside = [{**j, "under": clauses(j), "welcome": sentence_state(sents[j["sentence"]], sents) == SPLIT}
              for j in joined if j not in of]
    return ([{**g, "under": [j["obligation"]] * (j["obligation"] != g["obligation"]) + clauses(j)} for g, j in zip(owed, of)],
            sorted(beside, key=lambda g: g["welcome"]))


def _leaf_findings(gaps: list, beside: list) -> str:
    """The same list as a leaf's fold reads it (`_as_decided`), each under the number a criterion names it by."""
    return ("# THE GOAL'S OBLIGATIONS — every one must be DECIDED by the plan\n"
            "Each numbered line is an obligation of the goal and a result that would break it. Each is answered by a "
            "root criterion whose PINNED CHECKS refuse that result, and each root criterion names the obligation(s) it "
            "answers — several only where they state one demand again. A requirement written only as prose in a "
            "criterion decides nothing. The plan is decided clause by clause: the checks that answer a line refuse a "
            "result that breaks any one `clause` under it. " + ASKED_FROM_TASK + "\n" + _listed(gaps, "{}.".format)
            + (BESIDE + _listed(beside, lambda n: f"{len(gaps) + n}.") if beside else ""))


#: …how what else the plan is decided against is headed in it (`_as_decided`)
BESIDE = ("\n\n# THE SAME WORDS AS OTHER READINGS NAMED THEM — the plan is decided against these too\n"
          "Their numbers go on from the list above, and each is answered as those are. One that restates a line above is "
          "answered by that line's criterion, which names both numbers; where it asks more, the pinned checks of that "
          "criterion refuse that too. One that no line above restates is answered by a criterion of its own.\n")
#: …and how the lines the readings split on are headed in it (`_obligations_first`)
WELCOME = ("The readings split on whether the goal demands these: a check here is welcome, none is owed.")


def _listed(gaps: list, mark) -> str:
    lines = [f"{mark(n)} {g.get('obligation', '')}\n  breaks it: {g.get('admits', '')}"
             + "".join(f"\n  clause: {c}" for c in g.get("under", ())) for n, g in enumerate(gaps, 1)]
    owed = sum(not g.get("welcome") for g in gaps)      # …they come last
    return "\n".join(lines[:owed] + ([WELCOME] if owed < len(lines) else []) + lines[owed:])


# THE LEAF TEST BEFORE THE SEARCH. A node may be a leaf when its goal is within its holder's κ to execute-and-check
# directly (§3.7); at a leaf a requirement no criterion writes is read only at contact (§8.3, §8.10), so an exhaustive
# falsifier search there prevents no FORM risk (§9.9). A small utility's plan paid a full split search, a fold of nine
# criteria for a three-sentence goal and an agreement scaling with them — 606–676 s — and landed atomic (12-10, twice).
LEAF_SCHEMA = {**ATOMICITY_SCHEMA, "properties": {**ATOMICITY_SCHEMA["properties"], "fits_one_session": {
    "type": "boolean", "description": _WHOLE_FITS}}, "required": [*ATOMICITY_SCHEMA["required"], "fits_one_session"]}
LEAF_FOLD = ("\n\n# THIS GOAL IS A LEAF (D = ∅)\nIt was read as one executor's whole with no independently deliverable "
             "parts, and the findings are only the obligations of its words. Emit NO subtasks, mappings, seams or "
             "deferrals, no risk register and no denial — a leaf has no split. Emit `name`, the root criteria — every "
             "obligation listed answered by one, `obligations` the number(s) there it answers, its `asked` copied word for "
             "word from the part of # TASK it comes from, each decided by its pinned checks — any `scope` the words exclude, and `whole_volume` / "
             "`whole_fits_one_session`. Only where the goal proves to hold a part another agent could deliver and have "
             "accepted on its own, emit the parts as `add_subtasks`: the plan is then authored by the full path.")
# …which obligations a criterion answers, said by the fold: `asked` cannot tell, two obligations quoting one sentence, and
# a count neither: it passes two criteria on one obligation with none on another, and refuses one on a demand listed twice
LEAF_FOLD_SCHEMA = {**FOLD_SCHEMA, "properties": {**FOLD_SCHEMA["properties"], "add_root_criteria": {
    "type": "array", "items": {**_NAME_DESC, "properties": {**_NAME_DESC["properties"], "obligations": {
        "type": "array", "items": {"type": "integer"}, "minItems": 1,
        "description": "the number(s) of the listed obligations this criterion answers"}},
        "required": [*_NAME_DESC["required"], "obligations"]}}}}


def _numbers(said) -> set[int]:
    """The obligation numbers a criterion names, as a model writes them: 1, "1", 1.0; anything else is no number."""
    return {int(m[1]) for x in (said if isinstance(said, list) else [said])
            if (m := re.fullmatch(r"([0-9]{1,9})(?:\.0+)?", str(x).strip()))}


def _leaf_unmet(criteria, owed: list) -> list[str]:
    """What keeps a leaf fold's criteria from being the obligations' own: one left unanswered, or a criterion that names
    none, or a number not listed. Restated obligations share a criterion, and one demand may take several (§2.2). A line
    the readings split on (`welcome`) may be answered and is not owed."""
    named = [(c.get("name"), _numbers(c.get("obligations"))) for c in criteria]
    listed = dict(enumerate(owed, 1))
    answered = set().union(*(ns for _, ns in named))
    return ([f"obligation {n} is answered by no criterion: {g.get('obligation', '')}"
             for n, g in listed.items() if n not in answered and not g.get("welcome")]
            + [f"criterion {name!r} names no listed obligation" for name, ns in named if not ns & set(listed)]
            + [f"criterion {name!r} names {sorted(off)}, on no line of the list"
               for name, ns in named if ns & set(listed) and (off := ns - set(listed))])


def _reads_as_a_leaf(llm, request: str, executor: str, criteria: list | None = None) -> bool:
    """The leaf test of `request` — before any criterion, of its words; after the leaf fold, of the `criteria` it wrote:
    one session of the executor writes and checks it all (the fold's own fit question) AND no part of it is
    independently deliverable (the atomicity checker's question). A reading that does not run or parse is no leaf;
    one refused by what stops the project is on the call's record, its caller's to stop on (`refused_by_limit`)."""
    written = "\n".join(f"- {c.get('name', '')}: {c.get('description', '')}" for c in criteria or ())
    user = (f"# GOAL\n{request}\n\n## Acceptance criteria\n"
            + (written or "(none written yet: the goal's words are its whole contract — decide on them)")
            + "\n\nDecide: one unit of work, or separable parts? And `fits_one_session`, for the WHOLE goal."
            + executor_line(executor) + schema_instruction(LEAF_SCHEMA))
    try:
        read = parse_structured(llm.complete(prompt=user, context=ATOMICITY_PROMPT.read_text(encoding="utf-8")) or "",
                                LEAF_SCHEMA)
    except Exception:
        return False
    tag_stage(llm, Stage.AUTHORING_LEAF)
    return bool(read) and read.get("verdict") == "atomic" and read.get("fits_one_session") is True


def _leaf_spec(llm, request: str, owed: list, beside: list, label: str, progress, executor: str, command: str = "") -> dict:
    """The plan of a goal read as a leaf: one fold over only the obligations of its words, `owed` and `beside`
    (`_as_decided`), and the command they start the result by (`command`, `his_command.given`) — {} where it is no leaf
    after all (the fold wrote parts, its criteria do not answer the obligations when asked twice, or they read as
    separable), the full path then authoring it."""
    shown = [*owed, *beside]        # …in the order `_leaf_findings` numbers them
    say_progress(f"{label} auditor (leaf: the goal's obligations only — {_counted(shown)})…", progress)
    enter_stage(llm, f"{label} auditor")
    holes = "\n\n".join(x for x in (_leaf_findings(owed, beside), command) if x)
    spec, _ = fold_merge({}, audit_fold(llm, request, "", holes, executor=executor, leaf=shown) or {})
    tag_stage(llm, Stage.AUDIT_FOLD)
    unmet = _leaf_unmet(spec["root_criteria"], shown)
    # …the link is the fold's answer to this check alone: no plan's criterion carries it on
    spec["root_criteria"] = [{k: v for k, v in c.items() if k != "obligations"} for c in spec["root_criteria"]]
    if spec["subtasks"] or unmet or not _reads_as_a_leaf(llm, request, executor, spec["root_criteria"]):
        say_progress(f"{label} the leaf did not hold", progress)
        return {}
    say_progress(f"{label} leaf {stat_line(llm)} · |V|={len(spec['root_criteria'])}", progress)
    return spec


def decompose_spec(request: str, model: str = MODEL_DEFAULT,
                   llm: LLMProviderPort | None = None, progress=None,
                   fast: bool = False, label: str = "1/1", executor: str = "", ground: str = "",
                   new_goal: bool = False, words=None) -> dict:
    """THE INIT ROUND — one search + one fold over the EMPTY state: the exhaustive enumeration reduces
    to the canonical basis (spec form) — or, for a goal read as a leaf, one fold over only the obligations of its words
    (`_leaf_spec`, a `new_goal` only), the search never asked. This is the single spec-space operation; every further
    refinement is the SAME operation applied to the BUILT GRAPH as the state (`refine` in
    gfso.decompose — extract → search over the projection → fold → rebuild as revision), so
    decompose(depth=N) ≡ init + build + (N−1) × refine — one monadic operation over graph state.

    There is NO model-emitted prose anywhere: the auditor reasons in native thinking (measured tie vs
    prose-first on the T01 reference, D/Dep/V 32/39 both, 2026-07-08) and the ONE textual read of the
    state is the built graph's own projection (`Engine.project`) — no separate renderer exists.

    `fast` appends the measured pace-suffixes (SEARCH_FAST/AUDIT_FAST — user content, cores untouched):
    wordfreq simple task 106s/9.8k → 63-77s/5.6-7.4k out with holes==[], 0 repairs, shape parity
    (runs/v2_speed/). Content quality vs the frozen validator is UNMEASURED — the author's Pareto call;
    default stays False."""
    # …the goal's obligations off the one reading of the person's words (`words`, `runner.WordsToBe`: read at most once,
    # here or at the plan's close); without them — a standing node's split, whose text is its contract and no word of
    # his, or a plan authored apart — the same question of `request`, by one reading, kept by nobody
    if llm is None:
        llm = llm_factory(model)
    if getattr(llm, "on_tick", "absent") is None:  # adapter streams live ticks and none wired yet
        llm.on_tick = lambda msg: say_progress(msg, progress)
    # …the leaf's findings are the obligations of the goal's words, so the test is asked only where they are read, and only
    # of a goal no node holds yet (`new_goal`): a node's own split is owed by its parent's estimate (`split_owed`), and one
    # leaf reading overturning it landed no parts and cleared the debt (critic over the leaf path)
    owed, command = None, lambda: given(list(dict.fromkeys(x["start"] for x in words.starts()))) if words else ""
    if new_goal and sufficiency_at_authoring():
        if _reads_as_a_leaf(llm, request, executor):
            round_ = words.read() if words else contract_read(llm, request)
            owed = _obligations_first(round_)
            shown = _as_decided(owed, round_) if owed else ()
            if owed and not refused_by_limit(calls_of(llm)) and (
                    spec := _leaf_spec(llm, request, *shown, label, progress, executor, command())):
                return spec
            owed = [g for part in shown for g in part] or owed      # …the full path is told what the leaf's fold left
        # …a refused call reads as "no leaf" too, and the search asked after it was refused again (a missing credential)
        if refused_by_limit(calls_of(llm)):
            return {}
    say_progress(f"{label} searcher…", progress)
    enter_stage(llm, f"{label} searcher")
    # …the search gives the split its structure (components, seams, failure modes), the goal's obligations its coverage:
    # the obligations alone, in place of the search, lost structure on every E2 task (0.33–0.59 vs 0.50–0.84, 2026-10-31)
    # …and over what the split stands on (`ground`): for a split deferred until its producers delivered, what they
    # delivered (`results_a_split_waits_on`) — a section of its own, never the task: the goal's obligations below read
    # the request alone, so none is mined from a producer's source (critic, twice)
    found = search(llm, request, "", fast=fast, ground=ground)
    tag_stage(llm, Stage.SEARCH)
    # …the gate's own question asked of the goal only where the authoring answers it at all: the measurement arm's
    # switch exists so a plan the gate has NOT pre-repaired can still be authored (critic over the first fold)
    if owed is None:
        owed = (_obligations_first(words.read() if words else contract_read(llm, request))
                if sufficiency_at_authoring() else [])
    holes = "\n\n".join(x for x in (found, _owed_findings(owed), command()) if x)
    say_progress(f"{label} searcher {stat_line(llm)} · +{len(holes) / 1000:.1f}k chars findings, {_counted(owed)}", progress)
    if refused_by_limit(calls_of(llm)):
        return {}                   # …what stops the project stops the round: no fold is asked of refused calls
    say_progress(f"{label} auditor (fold, first round)…", progress)
    enter_stage(llm, f"{label} auditor")
    patch = audit_fold(llm, request, "", holes, fast=fast, executor=executor, ground=ground) or {}
    tag_stage(llm, Stage.AUDIT_FOLD)
    spec, ops = fold_merge({}, patch)
    if not ops:
        say_progress(f"{label} auditor {stat_line(llm)} · empty fold — no basis emitted (failed first round)",
                  progress)
        return {}
    d, dep, v = shape(spec)
    say_progress(f"{label} auditor {stat_line(llm)} · |D|={d} |Dep|={dep} |V|={v}", progress)
    say_progress(_spec_line(spec), progress)
    return spec


