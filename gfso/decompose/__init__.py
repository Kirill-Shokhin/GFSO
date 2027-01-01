"""GFSO single-level decomposition — the E2 search↔audit loop as ONE operation over graph state.

`decompose(request, depth=N)` ≡ init (search + fold over the empty state → spec) + build THROUGH the
FSM + (N−1) × `refine` — where `refine` applies the SAME operation to the BUILT GRAPH as the state:
search over the real projection → audit fold-patch → deterministic merge → wholesale rebuild as a
REVISION (same ids, subtree retained, Del of existing children preserved). `refine(engine, root_id)`
is also public: "+1 iteration" applies to whatever decomposition already exists. The graph only ever
holds VERIFIED states (each round closes on dropped-item + `list_holes` with a bounded repair cycle).
The transport comes from `llm_factory(model spec)` — headless `claude -p` one-shots for Anthropic
(on the credential `gfso credential claude` set, or the CLI's own login), or a chat API's wire for any other provider (`adapters/llm/registry.py`).

Termination & validity guarantees (all bounds hard):
  ≤ depth search calls + ≤ depth fold calls (ALREADY-COVERED / empty-fold exits can only shorten)
  + ≤ REPAIR_ROUNDS repair cycles per build (one corrective audit call + one wholesale re-build each).
  The result NEVER claims more than the graph shows: `holes` carries the final `list_holes` output and
  every unplaced spec item — empty `holes` ⟺ the graph passed its own structural checks (CHECK-1..6 per
  node). Non-empty `holes` is an honest partial result, not a silent success.

Single-level by definition (one node → its children); recurse by calling it again on a child.
"""
from __future__ import annotations

import json
import re
import shlex
import subprocess
import time
from collections import Counter
from dataclasses import dataclass, field, replace

from gfso.adapters.snapshots import Uncopied
from gfso.core.types import Criteria, PlaceUnavailable, Probe, Signal, Stage, TaskId
from gfso.engine import DraftUnreviewed, Engine, unread
from gfso.engine.authoring import WAITS
from gfso.core.graph.model import root_of, signs_as
from gfso.engine.validation import goal_top, is_auto_root, replan_refusal
from gfso.core.protocol.accounting import NOT_RUN_RC
from gfso.core.protocol.invariants import quoted_in, word_normal
from gfso.core.protocol.procedure import admission_defects, criterionless
from gfso.adapters.llm.stats import calls_of, fan, refused_by_limit, tag_stage
from gfso.llm import llm_factory
from gfso.observe import BASE_PIN_S, BASE_S, cannot_run, holds, lacks, missing_program, on_the_base, parsed, pin_key, ran

from .cuts import (DIFFER, GIVEN_UP, KEPT, NO_ANSWER, STATED, Cuts, Rewritten, cuts_told, lifts_told, marked, own_words,
                   parts_by_id, without_the_plans)
from .goal_cuts import GoalCuts, clause, criterion_of as _criterion, shown, stood, why_refused, without
from .his_command import ask, only_the_start_is_new, typed
from .seams import deferral_problems, refused_deferrals, seam_problems, with_deferrals
from gfso.inflight import staged
from .loop import (apply_removals, decompose_spec, audit_fix, audit_fold, fold_merge, quoted, search, with_left_out,
                   say_progress, stat_line, enter_stage, tag_stage, COVERED, AUDIT_SCHEMA, shape, AGREE_PROMPT, AGREE_SCHEMA,
                   AUDIT_PROMPT, executor_line)
from .build import authoring, build_graph_live, held_contract, land, quiesced, under
from .extract import extract_spec
from gfso.config import ROOT_ID, MODEL_DEFAULT, agent_id, flag, sufficiency_at_authoring
from gfso.core.graph.projection import input_files
from gfso.core.graph.review import digest
from gfso.critic.runner import (_undecided_obligations, critique_node, criterion_digest, draft_engine, drafting,
                                WordsToBe, keep_the_authorings_reading, record_goal_reading, review_decomposition as critique_review,
                                read_with_its_split, rest_moved, review_draft, the_authorings_reading, unpinned_clauses)
from gfso.engine.admission import ROOT_DRAFT

REPAIR_ROUNDS = 2
#: repairs of the goal's undecided obligations at authoring, each re-checked against the one stored reading
SUFFICIENCY_ROUNDS = 2


def checker_at_authoring() -> bool:
    """Does the last authoring repair also fold the checker's unentailed root criteria (one gate reading, unstored)?"""
    return flag("GFSO_CHECKER_AT_AUTHORING", True)


class NoPlan(ValueError):
    """The authoring left the goal with no criterion, so no root is built (§2.2) — carrying what it spent."""

    def __init__(self, msg: str, stats: list):
        super().__init__(msg)
        self.stats = stats


class Unadmitted(Exception):
    """The plan holds a criterion of its goal that no admission takes and that is kept, for the person's words are not read
    twice to leave it unasked: nothing is built of a plan less than the whole. `spec` is that plan, every part and mapping of
    it, for the file it is written to; `goal`, its goal's record, and `cuts`, its parts'."""

    def __init__(self, spec: dict, goal: GoalCuts, cuts: Cuts, stats: list):
        super().__init__(f"the admission refuses the plan as it stands: {'; '.join(r['reason'] for r in goal.unadmitted(spec))}")
        self.spec, self.goal, self.cuts, self.stats = spec, goal, cuts, stats


@dataclass
class DecomposeResult:
    engine: Engine
    root_id: TaskId
    d_md: str          # the built root's PROJECTION markdown (Engine.project — the one canonical read)
    spec: dict         # the structured graph spec (root_criteria/subtasks/mappings/deps/accepted_risks)
    holes: list = field(default_factory=list)   # [] ⟺ structurally valid; else the honest residue
    stats: list = field(default_factory=list)   # per-call: {stage, duration_ms, input/output/cache tokens}
    note: str | None = None                     # caller-facing caveat (e.g. `request` ignored on refine)
    #: obligations of the ROOT's own goal that none of its own criteria decides, after the one
    #: repair round. As DATA beside the prose, because a caller reading `holes: []` — the field
    #: named after the concept — concluded the plan was clean while the note in the same reply said
    #: eight obligations were undecided (HTTP door, wave 27, 2026-09-06).
    undecided_obligations: tuple = ()
    #: what repairs took from the goal's criteria and which lines were kept against one (`GoalCuts.told_of`)
    goal_cuts: dict = field(default_factory=dict)


def _default_llm(model: str, execution=None):
    """The system-wide provider/billing switch (runtime.llm_factory) — never a hardcoded adapter here — started where
    the project's work runs (`execution`), so the plan is authored on the platform it is built on."""
    return llm_factory(model, execution=execution)


def default_llm(model: str, execution=None):
    """The plan's transport, for a caller that must hold the client to account for what it spent."""
    return _default_llm(model, execution=execution)


def _dep_contradictions(engine: Engine, strip: str = "") -> list[str]:
    """Declared seams REFUTED by contact — a deterministic read of recorded state, not a guess:
    a BLOCK-discovered edge (§14.2 ground truth: `to` really consumes `from`) running OPPOSITE to a
    declared seam. The pair is a cycle CHECK-2 names, but the cycle line alone does not say which
    direction is true — this does (observed live: the repairer, seeing only declared seams + the
    cycle, patched mappings twice and left the deadlock standing)."""
    edges = engine.get_dependencies()
    declared = {(str(e.from_id), str(e.to_id)) for e in edges if not e.discovered}
    out = []
    for e in edges:
        f, t = str(e.from_id).removeprefix(strip), str(e.to_id).removeprefix(strip)
        if e.discovered and (str(e.to_id), str(e.from_id)) in declared:
            out.append(f"contact recorded `{t}` depends on `{f}` (discovered edge — the world's "
                       f"verdict), but the plan declares the OPPOSITE seam (`{f}` depends on `{t}`): "
                       f"the declared seam is refuted — re-emit `{t}` with a seam consuming `{f}` "
                       f"and drop the refuted seam from `{f}`")
    return out


def _problems(engine: Engine, root_id: TaskId, dropped: list[str]) -> list[str]:
    """Everything structurally wrong right now: unplaced spec items + every unmet check in the subtree
    + declared seams refuted by contact (the actionable direction behind a CHECK-2 cycle).
    Node ids are de-namespaced back to spec ids — the repair audit speaks the spec's language."""
    p = f"{root_id}."
    return dropped + [f"{str(h['task_id']).removeprefix(p)} / {h['check']}: {h['details']}"
                      for h in engine.graph_holes(root_id)] \
        + _dep_contradictions(engine, strip=p)


def _refused_probes(spec: dict, contract_fixed: bool = False) -> list[str]:
    """Contract defects the admission refuses (`admission_defects`) — repaired BEFORE the build, where the refusal
    would end a paid authoring (measured: a coreutils authoring of 347 s ended on a shared `/tmp` path). A contract
    held as issued (`held_contract`) is not this round's to repair, so its criteria are not read here (critic r7: read,
    they were "pinned no check" — a phantom both repair calls were spent on)."""
    return [f"{node} / {'criterion ' if crits else ''}{line}" for node, crits in _nodes(spec, contract_fixed)
            for line in admission_defects([_criterion(c) for c in crits])]


def _nodes(spec: dict, held: bool = False) -> list[tuple[str, list]]:
    """(node, its criteria) of a spec, the root's left out where its contract is held as issued (`held_contract`)."""
    return ([] if held else [(ROOT_ID, spec.get("root_criteria") or [])]) + [
        (str(k.get("id")), k.get("criteria") or []) for k in spec.get("subtasks") or []]


def beyond_the_request(spec: dict, request: str, unasked: bool = False) -> list[tuple[str, dict]]:
    """[(node, criterion)] of `spec` whose `asked` — the request's words it says it states — is not in `request`, each
    part between `…` found there as written: no model reads it. A goal's criteria are the person's, and a capability
    outside the goal's scope is absent from it (§2.2); one demanding beyond what the goal needs lies in the goal's
    setting (§6.7), and the system that wrote it is its author (the author, 11-04: «есть исходные критерии а есть
    придуманные походу»). A criterion with no `asked` is beyond it where the system wrote it now (`unasked`) — an
    invented one names no words; in a plan file of before, or a hand-written one, it is not read."""
    return [(node, c) for node, crits in _nodes(spec) for c in crits
            if ("asked" in c or unasked) and not quoted_in(c.get("asked"), request)]


def beyond_line(node: str, c: dict) -> str:
    """How a plan file says a criterion the request does not ask."""
    return f"{node} / {c.get('name')}: {c.get('description', '')[:200]}"


def still_beyond(said: list[str], spec: dict, request: str) -> list[str]:
    """Those of `said` (`beyond_line`) true of `spec` as it stands: the criterion is in it, as it was worded, and
    still quotes nothing of the request."""
    now = {beyond_line(*x) for x in beyond_the_request(spec, request, True)}
    return [x for x in said if x in now]


def _reference(agree: "_Agreement") -> str:
    """What a split's criteria may quote: the text it is written from (`agree.task`), the customer's notes on it
    (`agree.asks`) and the project's goal as the person gave it — a deferred split is written from its node's
    contract, its parts finer forms of the root's words."""
    root = root_of(agree.engine.all_tasks())
    return "\n\n".join(x for x in (agree.task, agree.asks, root and root.spec.description) if x)


def _beyond(spec: dict, agree: "_Agreement") -> list[str]:
    """The repairer's line for each criterion of `spec` written now (`agree.to_check`) that the text it is written from
    does not ask (`beyond_the_request`): one standing in the graph as it was is no round's to check again — read
    without its `asked`, a refined plan's every criterion was the system's, the person's own words sent to removal. Nor is
    one a part's kept sentence asks (`Cuts.pins_one`)."""
    now = {(n, c.get("name")) for n, c in agree.to_check(spec)}
    return [f"{node} / criterion {c.get('name')}: states nothing the request asks — its `asked` "
            f"({str(c.get('asked') or '')[:200]!r}) is not words of the request. The goal's criteria are the person's: "
            f"quote the request's words it states; or make it the form of the criterion whose words it serves; or "
            f"remove it, with every check that demands it"
            for node, c in beyond_the_request(spec, _reference(agree), True)
            if (node, c.get("name")) in now and not agree.cuts.pins_one(node, c, spec)
            # …a line of the goal on record as his is not sent away: kept each time, it would leave no lift (§12.16 (ii))
            and not (node == ROOT_ID and agree.goal and agree.goal.holds_a_record(c, agree.task))]


#: the head of `_bite`'s run when its mutation left the tree as it was
_UNCHANGED = "gfso: the mutation changed nothing in the tree"
#: the line `_bite`'s run prints once the mutation is over and the tree read, just before the check: without it, what
#: failed was the run, not the check (critic: `touch junk; kill -9 $PPID` passed as a witness)
_REACHED = "gfso: the check runs over the mutated tree"
#: a check run over the base its mutation broke: the mutation in a bash of its own, and the tree (outside .git) read
#: before and after it — names, contents, the executable bit —, so a witness is a state of the work, never only of the
#: check's shell or of what lies outside the tree (critic over the first cut: `touch $HOME/m` passed as one)
_BROKEN = ("_gfso_tree() {{ {{ find . -path ./.git -prune -o -print; find . -path ./.git -prune -o -type f -exec cksum {{}} +; "
           "find . -path ./.git -prune -o -type f -perm -u+x -print; }} 2>/dev/null | LC_ALL=C sort | cksum; }}\n"
           "_gfso_was=$(_gfso_tree)\n"
           '"$BASH" -c {mutation} >/dev/null 2>&1 </dev/null\n'
           '[ "$(_gfso_tree)" = "$_gfso_was" ] && {{ echo "{unchanged}" >&2; exit 0; }}\n'
           'unset -f _gfso_tree; unset _gfso_was; echo "{reached}" >&2\n{check}')

#: the key of the texts bash refused before the go, {digest of the command: bash's words}: read against the file as it stands
REFUSED_TEXTS = "refused_texts"
#: why a plan's pins are read and not run before the go, and why not even read (`not_run_before_the_go`)
BEFORE_THE_GO = ("a plan's checks are text its issuer has not read yet: bash read each one as the plan was written, "
                 "running nothing of it")
NO_BASH = "no execution holds the project, and no bash reads a plan's pins"


def not_run_before_the_go(pins: dict) -> list[str]:
    """Why the checks of a plan did not run, off its record `pins` (`PinsOnTheBase.review`): the first line in today's words,
    whatever the file was written with — it once foretold a run at the go —, those of single checks as they stand."""
    said = pins.get("not_run") or []
    return [f"pins not run before the go: {BEFORE_THE_GO if 'parsed' in pins else NO_BASH}", *said[1:]] if said else []


class PinsOnTheBase:
    """One plan's pins, at one of two moments, the same in every place: before the go bash reads their text
    (`observe.parsed`); at the go (`base` given), its issuer having read them, each new one — none of `standing`, the
    checks in force — runs once over the base where the project's work runs (`observe.on_the_base`). One that can run on no work, as bash or the place itself says (`observe.cannot_run`: bash refuses its text, the place its own
    fixture's name), decides nothing on any work (form item (1), §20.10): two such cost a stranger's run ~7 min of
    disputes (s16b). Before the go each goes to the planner's repair with bash's own words, its own move
    (§12.16 (ii)), a closed plan's said; at the go it refuses the go, its issuer's repair the lift (`refusal`). A program missing over no work is said, never repaired: the
    work or the pin itself may put it there. What did not run for the place's reasons is said (`review`), never refused.
    A check the system decides alone that holds over the base must be shown it can fail — else it forbids nothing of the
    work (§1.3's prohibition conjunct; the guard of §20.10): red over the base is its witness; held there, its issuer's
    `mutation` is, the base broken by it in a copy and the check seen to fail there by the system's run (`_bite`).
    Lives across an authoring's rounds, a pin run once not run again."""

    def __init__(self, execution, base: str | None = None, standing: frozenset = frozenset(), lay=None):
        #: `seen` holds the rows of pins that ran (`observe.ran`); `skipped` why the others did not — retried next round
        self.ex, self.seen, self.skipped, self.spent = execution, {}, {}, 0.0
        #: (command, inputs, mutation) → the check's row over the base its mutation broke (`_bite`)
        self.bitten: dict = {}
        self.base, self.standing = base, standing
        #: what lays the tree they run over at a path, where that is not the base as it stands (`store.lay_out`)
        self.over = {"lay": lay} if lay is not None else {}
        self.not_run = None if execution is not None else NO_BASH

    @staticmethod
    def _pins(spec: dict, held: bool = False) -> list:
        """[(node, criterion, probe)] of every pin of `spec` the admission takes."""
        return [(node, c, p) for node, crits in _nodes(spec, held) for c in map(_criterion, crits)
                if not admission_defects([c]) for p in c.check if p.command.strip()]

    def _rows(self, spec: dict, held: bool = False) -> list:
        """[(node, criterion, probe, its row over the base or {})] of `spec`'s pins — run first where they have not."""
        pins = [x for x in self._pins(spec, held) if (x[2].command, x[2].inputs) not in self.standing]
        self._run([(c, p) for _, c, p in pins if (p.command, p.inputs) not in self.seen])
        return [(node, c, p, self.seen.get((p.command, p.inputs)) or {}) for node, c, p in pins]

    def flags(self, spec: dict, held: bool = False) -> list[str]:
        """Each pin of `spec` that cannot run on any work, as the repairer is handed it."""
        return self._flagged(self._rows(spec, held))

    def refusal(self, spec: dict) -> str | None:
        """Why the go on `spec` is refused: its new checks that can run on no work, and those that hold over the base
        with nothing shown to fail them (`_unshown`), each named — or None."""
        bad = self.flags(spec) + [x[-1] for x in self.needing(spec)]
        return ("the go is refused: " + " | ".join(bad) + ". Repair each in the plan and give the go again" if bad else None)

    def _flagged(self, rows: list) -> list[str]:
        """The repairer's line for each of `rows` [(node, criterion, probe, row)] flagged: before the go what is known is that
        bash refuses its text — a run may end before it; run over the base, that it cannot run on any work."""
        return [self._refused(node, c, p, why) if self.base is None else
                f"{node} / criterion {c.name}: its check `{p.command[:300]}` cannot run on any work: it ends before anything "
                f"the work builds could matter: {why}. Repair the check; no work can make it run"
                for node, c, p, row in rows if (why := cannot_run(row))]

    @staticmethod
    def _refused(node: str, c: Criteria, p: Probe, why: str) -> str:
        """The line of a check whose text bash refuses, with bash's words."""
        return f"{node} / criterion {c.name}: its check `{p.command[:300]}` is text bash refuses: {why}. Repair the check"

    @classmethod
    def still_refused(cls, texts: dict, spec: dict) -> list[str]:
        """The line of each check of `spec` whose whole text is one of `texts` (`REFUSED_TEXTS`), whatever was edited in the
        file since; one the admission refuses is `go_refusals`' to say."""
        return [cls._refused(node, c, p, why) for node, c, p in cls._pins(spec) if (why := texts.get(digest(p.command)))]

    @staticmethod
    def _cut(row: dict) -> bool:
        """Was this run of a check cut over the base at one check's bound — run, and decided nothing?"""
        return str(row.get("note") or "").startswith("did not finish")

    @staticmethod
    def _decided(row: dict) -> bool:
        """Is `row` a run of a command check that decides it? The system decides every one alone: exact, by its exit,
        or a part of what a passing run prints (`accounting.the_systems_run`)."""
        return "stdout" in row and not cannot_run(row)

    def _bite(self, rows: list) -> None:
        """Each check of `rows` that holds over the base and names a `mutation`, run once more over a copy of the base
        that mutation broke (`_BROKEN`): a mutation that changed nothing in the tree is no witness, whatever the check
        then shows, nor is a run that ended before the check ran (`_REACHED`); a run cut at one check's bound is
        refused, its namer's lifts a mutation under which the check fails sooner or a check rewritten; one the round's
        time or the place stopped is said, never refused — no move of his lifts that."""
        for _, c, p, row in rows:
            asks = self._decided(row) and holds(row, p) or self._cut(row)
            if not (p.mutation.strip() and asks) or (k := (p.command, p.inputs, p.mutation)) in self.bitten:
                continue
            t0, left = time.monotonic(), max(1.0, BASE_S - self.spent)
            try:
                got = next(iter(on_the_base(self.ex, [(c, replace(p, command=_BROKEN.format(
                    mutation=shlex.quote(p.mutation), check=p.command, unchanged=_UNCHANGED, reached=_REACHED)))],
                                            self.base,
                                            left, **self.over).values()), None)
            except (OSError, RuntimeError, PlaceUnavailable, Uncopied, subprocess.TimeoutExpired) as e:
                got = {"note": f"not run: the base could not be copied for its mutation ({str(e)[-200:]})"}
            self.spent += time.monotonic() - t0
            if got and _UNCHANGED in (got.get("stderr") or ""):
                self.bitten[k] = {"unchanged": True}
            elif got and self._decided(got):
                self.bitten[k] = ({k2: v.replace(_REACHED + "\n", "") if isinstance(v, str) else v for k2, v in got.items()}
                                  if _REACHED in (got.get("stderr") or "") else {"cut": True})
            elif got and str(got.get("note") or "").startswith("did not finish") and left >= BASE_PIN_S:
                # …cut at one check's bound, the round's time not short: the run's own, the mutation and the check with
                # the tree read twice — said only, `sleep 25` lifted the refusal of any check that holds (critic, round 2)
                self.bitten[k] = {"overran": got["note"]}
            else:                                      # …the round's time, the place: no move of the namer's lifts it
                self.skipped[k] = got or {"note": "not run: no bash where the checks run"}

    @staticmethod
    def tail(row: dict) -> str:
        """The last 300 characters a run over the base printed, as a refusal or a witness quotes them."""
        return (row.get("out") or f"{row.get('stdout', '')}{row.get('stderr', '')}")[-300:].strip()

    def needing(self, spec: dict) -> list[tuple]:
        """[(node, criterion, probe, its row over the base, the line)] of `spec`'s checks refused for want of a witness
        that they can fail (`_unshown`) — at the go; before it, none."""
        return self._unshown(self._rows(spec))[0] if self.base is not None else []

    def _unshown(self, rows: list) -> tuple[list[tuple], list[str], list[str]]:
        """(refused, shown, not run) over `rows`: each check the system decides alone that holds over the base with
        no run showing it fail — none named, or its mutation left it holding —, refused, the namer's lift his own
        (§12.16 (ii)); each shown to fail, and how; each whose mutation did not run, for the place's or time's reasons."""
        self._bite(rows)
        refused, shown, left = [], [], []
        for node, c, p, row in rows:
            pin = f"{node} / criterion {c.name}"
            no = lambda line: refused.append((node, c, p, row, f"{pin}: {line}"))
            if self._cut(row):
                # …longer over the base than one check's bound at the go: not known to hold, so never refused for it —
                # said, a mutation under which it fails sooner its witness still (critic over 45d85e8c: said nowhere)
                got = self.bitten.get((p.command, p.inputs, p.mutation))
                if got is not None and "stdout" in got and not holds(got, p):
                    shown.append(f"{pin}: fails under its mutation `{p.mutation[:200]}`: {self.tail(got)}")
                else:
                    left.append(f"{pin}: {row['note']} over the base, one check's bound at the go: nothing shows it can "
                                f"fail — a `mutation` under which it fails sooner would")
                continue
            if not self._decided(row):
                continue
            if not holds(row, p):
                shown.append(f"{pin}: fails over the base itself")
                continue
            got = self.bitten.get(k := (p.command, p.inputs, p.mutation))
            if got is not None and got.get("overran"):
                no(f"its run over the base its mutation `{p.mutation[:200]}` broke {got['overran']} — the bound of one "
                   f"check at the go, the mutation, the tree read twice and the check together: name a mutation under "
                   f"which the check fails sooner, or rewrite the check")
            elif got is not None and got.get("cut"):
                no(f"its run over the base its mutation `{p.mutation[:200]}` broke ended before the check ran: what "
                   f"failed was the run, not the check. Name a mutation that changes the tree and leaves the run be")
            elif got is not None and got.get("unchanged"):
                no(f"its mutation `{p.mutation[:200]}` changed nothing in the base's tree: a "
                               f"state of the work is a tree, so what it changed elsewhere is no witness. Name a "
                               f"mutation of the tree under which the check fails, or rewrite the check")
            elif got is not None and not holds(got, p):
                shown.append(f"{pin}: fails under its mutation `{p.mutation[:200]}`: {self.tail(got)}")
            elif got is not None:
                no(f"its check `{p.command[:200]}` still holds over the base its mutation "
                               f"`{p.mutation[:200]}` broke ({self.tail(got)}): nothing shows it can fail. Name a mutation "
                               f"under which it fails, or rewrite it to read what the work adds")
            elif p.mutation.strip():
                left.append(f"{pin}: its mutation {(self.skipped.get(k) or {}).get('note', 'did not run')}")
            else:
                no(f"its check `{p.command[:200]}` already " + (
                    "exits 0 before any work — it guards the work against breaking what holds" if p.by_exit else
                    "prints what it expects before any work") + ", and nothing shows it can fail: a check no work "
                    "can fail forbids nothing of it (§1.3, §20.10). Name in its `mutation` bash that breaks the base "
                    "so it fails, or rewrite it to read what the work adds")
        return refused, shown, left

    def _run(self, todo: list) -> None:
        """`todo`'s pins run over the base, their time counted — or why they did not, kept for a later round to retry."""
        if self.not_run or not todo:
            return
        t0 = time.monotonic()
        try:
            rows = parsed(self.ex, todo) if self.base is None else on_the_base(self.ex, todo, self.base, **self.over)
        except (OSError, RuntimeError, PlaceUnavailable, Uncopied, subprocess.TimeoutExpired) as e:
            # …this round's, not the plan's: what earlier rounds ran stands, and the next round copies the base again
            why = f"not run: the base could not be copied where the checks run ({str(e)[-200:]})"
            rows = {(p.command, p.inputs): {"note": why} for _, p in todo}
        self.spent += time.monotonic() - t0
        for k, row in rows.items():
            (self.seen if ran(row) else self.skipped)[k] = row
            if ran(row):
                self.skipped.pop(k, None)

    def red(self, spec: dict) -> list[str]:
        """The `pin_key` of each pin of `spec` the system decides alone — exact, or by its exit — whose run over the base
        did not hold: a delivery whose tree is the base's fails it (`in_chat.a_chats_delivery`)."""
        return sorted({pin_key(p) for _, _, p in self._pins(spec) if (p.exact or p.by_exit)
                       and "stdout" in (row := self.seen.get((p.command, p.inputs)) or {})
                       and row.get("rc") not in NOT_RUN_RC and not holds(row, p)})

    def review(self, spec: dict) -> dict:
        """What is said of the plan's pins: those that still cannot run, the programs bash found missing (for the
        reader, never repaired), with the time they took, and those that did not run with why — before the go none did,
        bash only read them (`parsed`), and that is said first."""
        if self.not_run:
            return {"not_run": [f"pins not run before the go: {self.not_run}"]}
        flags = self._flagged(rows := self._rows(spec))
        missing = [{"pin": f"{node} / {c.name}", "program": m} for node, c, _, row in rows if (m := missing_program(row))]
        # …a check the system decides alone that holds over no work: shown to fail, or refused (`_unshown`) — at the go
        unshown, shown, unbitten = self._unshown(rows) if self.base is not None else ([], [], [])
        unshown = [x[-1] for x in unshown]
        keys = {(p.command, p.inputs) for _, _, p, _ in rows}
        left = [f"`{k[0][:200]}`: {self.skipped[k]['note']}" for k in keys if k not in self.seen and k in self.skipped]
        not_run = ([f"pins not run before the go: {x}" for x in [BEFORE_THE_GO, *left]] if self.base is None else
                   [f"not run over the base: {x}" for x in left])
        return {("parsed" if self.base is None else "run"): sum(k in self.seen for k in keys), "seconds": round(self.spent, 1),
                "cannot_run": flags, **({REFUSED_TEXTS: {digest(p.command): why for _, _, p, row in rows if (why := cannot_run(row))}}
                                        if flags and self.base is None else {}),
                **({"programs_missing": missing} if missing else {}),
                **({"shown_to_fail": shown} if shown else {}),
                **({"not_shown_to_fail": unshown + unbitten} if unshown or unbitten else {}),
                **({"not_run": not_run} if not_run else {})}



#: what the system's planner is asked at the go, its plan's checks run over the base (`write_mutations`)
MUTATIONS_PROMPT = (
    "You wrote these checks for a plan. Each was just run over the repository as it stands, before any work, and it "
    "already holds there (its output is shown) — so nothing yet shows it can fail, and a check no state of the work can "
    "fail forbids nothing. For each, write `mutation`: bash run in the repository's root, in a copy of it, that changes "
    "the repository's FILES so that this check then FAILS — delete, empty or corrupt the file or code the check reads, "
    "e.g. `rm -f out.txt`, `echo 'raise SystemExit(1)' > pkg/core.py`. Only the files of the repository count: "
    "a shell function, a variable or a file outside it is no witness. Where a mutation was tried and the check still "
    "held, write another. Never change the check itself.")
MUTATIONS_SCHEMA = {"type": "object", "required": ["mutations"], "properties": {"mutations": {"type": "array", "items": {
    "type": "object", "required": ["node", "criterion", "command", "mutation"],
    "properties": {k: {"type": "string"} for k in ("node", "criterion", "command", "mutation")}}}}}


def write_mutations(llm, spec: dict, needing: list) -> int:
    """The system's planner, its own step at the go: a `mutation` written into `spec` (in place) for each of its checks
    `needing` one (`PinsOnTheBase.needing`), so its go is never left refused with no move of its own (§12.16 (ii)). The
    checks themselves untouched: the witness is evidence about the procedure, not the procedure. How many it wrote."""
    asked = [{"node": n, "criterion": c.name, "command": p.command, "behaviour": p.behaviour,
              "output_over_the_base": PinsOnTheBase.tail(row), "why": line,
              **({"mutation_tried": p.mutation} if p.mutation else {})} for n, c, p, row, line in needing]
    got = (llm.complete_structured(MUTATIONS_PROMPT, f"```json\n{json.dumps(asked, ensure_ascii=False)}\n```",
                                   MUTATIONS_SCHEMA) or {}).get("mutations") or []
    tag_stage(llm, Stage.AUTHORING_MUTATIONS)
    want = {(str(m.get("node")), str(m.get("criterion")), str(m.get("command"))): str(m.get("mutation") or "").strip()
            for m in got if isinstance(m, dict)}
    wrote = 0
    for node, crits in _nodes(spec):
        for c in crits:
            for p in c.get("check") or ():
                if (m := want.get((node, str(c.get("name")), str(p.get("command"))))) and m != p.get("mutation"):
                    p["mutation"], wrote = m, wrote + 1
    return wrote


_CRITERIA_FIELDS = ("root_criteria", "subtasks")


def criterion_key(c) -> tuple:
    """A criterion as text: what it says and what its checks run — dicts of a spec and `Criteria` of the graph alike."""
    get = (lambda o, k: o.get(k)) if isinstance(c, dict) else getattr
    return (get(c, "description") or "", tuple((get(p, "behaviour") or "", get(p, "command") or "", get(p, "expect") or "",
                                                *((True,) if get(p, "exact") is True else ()),
                                                *((get(p, "procedure"),) if get(p, "procedure") else ()))
                                               for p in get(c, "check") or ()))


#: whether the person's words state a clause of a criterion's description — the one question the authoring asks
#: before it cuts the clause (`_Agreement._clauses_of`)
STATED_PROMPT = ("You are given the words a person said and numbered clauses a plan wrote. For each clause decide only "
                 "whether the person's words state or plainly imply it — a demand the person made. A clause the words do "
                 "not name (a property added, a rule of how, a detail nobody asked) is not stated. "
                 "A clause that states several things is stated if the words ask any one of them.")
STATED_SCHEMA = {"type": "object", "required": ["items"], "properties": {"items": {"type": "array", "items": {
    "type": "object", "required": ["n", "stated"], "properties": {
        "n": {"type": "string", "description": "the clause's number in the list"}, "stated": {"type": "boolean"}}}}}}
#: …and what the one more call says of the clauses the first reply gave no answer for
STATED_AGAIN = "\n\nA reply before gave these clauses no answer: answer each, its number in this list under `n`."

#: …and the one question of a line a step took from the goal's criteria (`_Agreement.goal_held`)
CUT_PROMPT = ("You are given the words a person said, the criteria of their goal as a repair would leave them, and numbered lines "
              "the repair took from the goal, each marked ⟦ ⟧ inside its criterion as it was, beside that criterion as it would "
              "stand. For each line decide only whether the person's words state or plainly imply something this line demands "
              "that no criterion of the goal, as it would stand, demands any longer. A demand stands in the goal only where a "
              "check decides it: words beside no check, and whatever is marked «decides nothing», demand nothing. A line that "
              "demands several things is stated if the person's words ask any one of them. `stated`: true, or false where what "
              "is given up is only what the words do not ask (a property added, a rule of how, a detail nobody named) or is "
              "nothing. Where you cannot tell, leave the line out. `admits`: one concrete result the goal refused and would "
              "now let pass, empty where you see none. `his_words`: where stated, the person's words that state it, copied.")
CUT_SCHEMA = {**STATED_SCHEMA, "properties": {"items": {"type": "array", "items": {
    "type": "object", "required": ["n", "stated", "admits"], "properties": {
        **STATED_SCHEMA["properties"]["items"]["items"]["properties"], "admits": {"type": "string"},
        "his_words": {"type": "string"}}}}}}


def _with(spec: dict, field: str, new: dict) -> dict:
    """`spec` with the `field` of each criterion `new` names, (node, name), as it says."""
    if not new:
        return spec
    of = lambda n, cs: [{**c, field: new[(n, c.get("name"))]} if (n, c.get("name")) in new else c for c in cs or ()]
    return {**spec, **({"root_criteria": of(ROOT_ID, spec["root_criteria"])} if "root_criteria" in spec else {}),
            **({"subtasks": [{**k, "criteria": of(str(k.get("id")), k.get("criteria"))} for k in spec["subtasks"] or ()]}
               if "subtasks" in spec else {})}


#: how a sentence a repair took out of a part is shown in the question: in its place, for «they exit 1 then» says nothing alone
STANDS = ("\n   it stood in the part «{part}», whose whole description before a repair took it out reads, the sentence between "
          "⟦ and ⟧:\n   | {text}")
_stands = lambda s, part, text: (s, STANDS.format(part=part, text=text.replace("\n", "\n   | ")))          # noqa: E731


#: whether a note of the person's touches a demand read before from his words — asked before those are read again: put to the
#: general question at once, a note about something else let one wrong reading more end the hold
NOTE_PROMPT = ("You are given a note a person wrote about a plan and numbered clauses, each a demand the plan holds as theirs. For each "
               "clause decide only whether the note withdraws or changes it: says it is not wanted, or that it is to be otherwise. A "
               "note about something else, one that asks for more beside it, and one that repeats it, does neither.")
NOTE_SCHEMA = {"type": "object", "required": ["items"], "properties": {"items": {"type": "array", "items": {
    "type": "object", "required": ["n", "changes"], "properties": {
        "n": {"type": "string", "description": "the clause's number in the list"}, "changes": {"type": "boolean"}}}}}}
#: the two questions put to his words: the prompt, what heads the words, the answer's schema and its field
OF_HIS_WORDS = STATED_PROMPT, "THE PERSON'S WORDS", STATED_SCHEMA, "stated"
OF_HIS_NOTE = NOTE_PROMPT, "THE PERSON'S NOTE", NOTE_SCHEMA, "changes"


def _answers_on(llm, words: str, rows: dict, question: tuple = OF_HIS_WORDS) -> dict:
    """{key: every answer given on it, True or False} of `rows`, {key: (clause, where it stood)}, asked `question` in one call
    of the person's `words`, a clause named in the reply by its number or by its own text; those with no answer are asked
    once more, alone, and one still without is absent."""
    prompt, head, schema, field = question
    said, left = {}, list(rows.items())
    for again in ("", STATED_AGAIN):
        if not left:
            break
        listed = "\n".join(f"{i}. clause: {clause}{place}" for i, (_, (clause, place)) in enumerate(left, 1))
        out = llm.complete_structured(prompt, f"# {head}\n{words}\n\n# CLAUSES\n{listed}{again}", schema)
        for y in (y for y in (out.get("items") or () if isinstance(out, dict) else ()) if isinstance(y, dict)):
            for i, (key, (clause, _)) in enumerate(left, 1):
                if str(y.get("n")).strip() in (str(i), clause.strip()) and isinstance(y.get(field), bool):
                    said.setdefault(key, set()).add(y[field])
        left = [x for x in left if x[0] not in said]
    return said


def _asks_of_the_goal(llm, request: str, notes: str, rows: list, spec: dict) -> dict:
    """One reading of the person's words, the `request` and the `notes` as a reader is shown them, on each taken line of `rows`
    (place, line, its criterion as it was) over the goal of `spec`: {place: (the answers it gave, the result it named, his words
    it quoted)}, a line it left out absent."""
    crits = spec.get("root_criteria") or ()
    text = lambda cs, mark="": "\n".join(f"   {x}" for c in cs for x in shown(c, mark)) or "   (removed)"
    listed = "\n".join(f"{n}. clause: criterion «{c.get('name')}», as it was" + (
        f" — the clause «{x.said}» of its words" if x.id.startswith("clause:") else "") + f":\n{text([c], x.id)}\n   as it would "
        f"stand:\n{text([k for k in crits if k.get('name') == c.get('name')])}" for n, (_, x, c) in enumerate(rows, 1))
    files = input_files(map(_criterion, [*(c for _, _, c in rows), *crits]))
    out = llm.complete_structured(
        CUT_PROMPT, f"# THE PERSON'S WORDS\n{request}\n\n" + (f"{notes}\n\n" if notes else "")
        + "# THE GOAL'S CRITERIA AS THEY WOULD STAND\n" + "\n".join(f"«{c.get('name')}»\n{text([c])}" for c in crits)
        + (f"\n\n# THE FILES THEIR CHECKS READ\n{files}" if files else "") + f"\n\n# CLAUSES\n{listed}", CUT_SCHEMA)
    tag_stage(llm, Stage.AUTHORING_AGREE)
    got: dict = {}
    for y in (out.get("items") or () if isinstance(out, dict) else ()):
        n = str(y.get("n", "")).strip() if isinstance(y, dict) else ""
        if n.isdigit() and 0 < int(n) <= len(rows) and isinstance(y.get("stated"), bool):
            answers, result, quote = got.get(i := rows[int(n) - 1][0], (set(), "", ""))
            got[i] = answers | {y["stated"]}, result or str(y.get("admits") or "").strip(), quote or str(y.get("his_words") or "").strip()
    return got


class _Agreement:
    """Whether the criteria the system writes in this authoring say what their own checks deny — or say what no check of
    their own refuses (`unpinned_clauses`, the question the plan's review asks).

    Measured (GB_coreutils_tn9t9u320, own plan, 2026-10-22): a root criterion named stdin `-` in headers while its probe
    diffed against GNU (`standard input`); the root failed five times on it, and at contact no party may reword a
    goal's text (two critic rounds found loosening doors in every such rule) — so it is asked where the system is still
    the author, before the build. Checked: a criterion of the spec that differs from what stands in the graph — the text
    written now; never a contract held as issued, a settled child (§12.14) or a plan the caller brought (`on` false).
    Read against `task`, the contract as it stood before this authoring began, so no criterion under judgement is
    ever the TASK it is checked against. Findings are kept per criterion: a re-checked criterion replaces its own, a failed
    call (⊥) changes none. One the TASK itself demands both ways is its author's (§9.7): reported, never repaired."""

    def __init__(self, llm, engine: Engine, root_id: str, task: str, on: bool, contract_fixed: bool, asks: str = "",
                 cuts: "Cuts | None" = None, goal: "GoalCuts | None" = None):
        self.llm, self.engine, self.root_id, self.task, self.on, self.held = llm, engine, root_id, task, on, contract_fixed
        self.asks = asks        # …the customer's notes: they ask too (`_reference`)
        self.cuts = cuts or Cuts()      # …what the repairs took out of the parts' descriptions
        # …and what its steps take from the goal's criteria, wherever this authoring may write them: not a contract held as
        # issued, not a node below the goal
        self.goal = None if contract_fixed or engine is None or not goal_top(
            engine.graph, engine.graph.get_task(TaskId(root_id))) else goal or GoalCuts()
        self.found: dict[tuple, tuple[str, str]] = {}
        self.unpinned: dict[tuple, list] = {}       # …the clauses kept that no check of it refuses; `stated` True, or None: no answer
        self.tried: set[tuple] = set()              # …(criterion, clause) handed to a repair: one attempt each
        self.clauses: dict = {}         # …what was read of the criteria's clauses, by `criterion_digest`: the review's
        self.undecided: set[tuple] = set()
        self.unplaced = 0
        self.taken_up: dict | None = None       # …the plan the round in hand took up (`takes_up`)
        self.starts: list[dict] = []    # …his commands for the result no check may yet type: asked for once (`_typed_once`)

    def to_check(self, spec: dict) -> list[tuple[str, dict]]:
        """(node, criterion) of `spec` with a check, whose text differs from the graph's — held root and settled out."""
        g = self.engine.graph
        def standing(sid):
            """The node as it stands in the graph, and its criteria as text by name."""
            t = g.get_task(TaskId(self.root_id if sid == ROOT_ID else f"{self.root_id}.{sid}"))
            return t, {c.name: criterion_key(c) for c in (t.spec.criteria if t else ())}
        out = []
        for sid, crits in _nodes(spec, self.held):
            t, was = standing(sid)
            if t is None or t.state.name not in ("DONE", "ABANDONED"):
                out += [(sid, c) for c in crits if c.get("check") and was.get(c.get("name")) != criterion_key(c)]
        return out

    def check(self, spec: dict) -> dict:
        """Check the criteria of `spec` written now; their findings replace their old ones (⊥ replaces nothing). `spec`
        with every clause they state that no check of theirs refuses and their `asked` does not state cut."""
        self.forget_gone(spec)
        if not self.on or not (due := self.to_check(spec)):
            return spec
        # …at once: both read `due`, and neither what the other finds
        return fan(self.llm, (self._contradictions, lambda due: self._clauses_of(spec, due)), lambda ask: ask(due),
                   Stage.AUTHORING_AGREE)[1]

    def _contradictions(self, due: list) -> None:
        """What each criterion `due` says that its own checks deny, its finding replaced (⊥ replaces nothing)."""
        shown = [{"node": n, "criterion": c.get("name"), "description": c.get("description"),
                  "checks": [{**{k: p.get(k) for k in ("behaviour", "command", "expect")},
                              **({"exact": True} if p.get("exact") is True else {}),
                              **({"procedure": p["procedure"]} if p.get("procedure") else {})} for p in c.get("check") or ()]}
                 for n, c in due]
        out = self.llm.complete_structured(AGREE_PROMPT, f"# TASK\n{self.task}\n\n# CRITERIA AND THEIR CHECKS\n```json\n"
                                           f"{__import__('json').dumps(shown, ensure_ascii=False)}\n```", AGREE_SCHEMA)
        shown_keys = {(n, str(c.get("name"))) for n, c in due}
        if not isinstance(out, dict) or not isinstance(out.get("contradictions"), list):
            self.undecided |= shown_keys - set(self.found)      # ⊥ — said as such, never read as agreement
            return
        self.undecided -= shown_keys
        for k in shown_keys:
            self.found.pop(k, None)
        self.unplaced = 0
        for x in (x for x in out["contradictions"] if isinstance(x, dict)):
            node = str(x.get("node")).removeprefix(f"{self.root_id}.")
            key = (ROOT_ID if node == self.root_id else node, str(x.get("criterion")))
            if key not in shown_keys:
                self.unplaced += 1
                continue
            self.found[key] = (f"{key[0]} / criterion {key[1]}: its description says {x.get('description_says')}, but "
                               f"its own check requires {x.get('check_requires')} — no work can meet both (the TASK: "
                               f"{x.get('task_says')})", x.get("task_takes"))

    def _clauses_of(self, spec: dict, due: list) -> dict:
        """`spec` with what each criterion `due` states: a clause no check of its own refuses (`unpinned_clauses`) that the
        person's words are read not to state (`_stated`) is cut from its description, by rule, a part's description the clauses
        that stay, the goal's less the clause's own words (A1(i), §2.2: the system's own words decide nothing nobody pins); where
        the goal's do not hold them word for word it stays, holds nothing and is the repair's to take out, once (`GoalCuts.unasked`);
        one they state is the repair's to pin, once (`repair`), and else read at contact (§8.3). No answer cuts nothing (⊥, §2.3): a clause
        `_stated` has none for stays as written, said in the `residue`; a criterion whose split gave none is left as
        written, and the review says so and reads it again (`runner._with_clauses_pinned`)."""
        crits = [(n, c, _criterion(c)) for n, c in due]
        self.clauses = unpinned_clauses(self.engine, self.engine.graph.get_task(TaskId(self.root_id)), self.llm,
                                        [(n, k) for n, _, k in crits], self.clauses, Stage.AUTHORING_AGREE)
        read = {(n, str(c.get("name"))): (c, xs) for n, c, k in crits if (xs := self.clauses.get(criterion_digest(k)))}
        loose = [(key, c, x) for key, (c, xs) in read.items() for x in xs if not x["pinned"]]
        # …a clause of the goal kept on record is his under these words: no second reading of it
        known = {(key, x["clause"]): True for key, _, x in loose if key[0] == ROOT_ID and self.goal
                 and self.goal.recorded(clause(x["clause"]), self.task)}
        stated = known | self._stated([r for r in loose if (r[0], r[2]["clause"]) not in known])
        for key, _, x in loose if self.goal else ():
            if key[0] == ROOT_ID and stated.get((key, x["clause"])) and (key, x["clause"]) not in known:
                self.goal.keep(clause(x["clause"]), key[1], STATED, self.task)
        cut = {}
        for n, c, k in crits:
            key = (n, str(c.get("name")))
            self.unpinned.pop(key, None)
            if key not in read:
                continue
            kept = [x for x in read[key][1] if x["pinned"] or stated.get((key, x["clause"])) is not False]
            if still := [{**x, "stated": stated.get((key, x["clause"]))} for x in kept if not x["pinned"]]:
                self.unpinned[key] = still
            if len(kept) < len(read[key][1]):
                gone = [x["clause"] for x in read[key][1] if x not in kept]
                cut[key], left = (without(str(c.get("description") or ""), gone) if n == ROOT_ID and self.goal else
                                  ("; ".join(x["clause"] for x in kept), []))
                cut[key] = cut[key] or "; ".join(p.behaviour for p in k.check)
                self.clauses[at := criterion_digest(_criterion({**c, "description": cut[key]}))] = kept
                if left:
                    self.goal.not_asked(key[1], at, left, kept, self.task)
        return _with(spec, "description", cut)

    @property
    def stands(self) -> bool:
        """Has the goal these steps write gone to the admission before?"""
        return self.goal is not None and self.goal.base is not None

    def takes_up(self, spec: dict) -> dict:
        """`spec`, the plan a round of repairs takes up: what its goal says is compared when they end; and the cuts are counted from
        it where nothing was before (`GoalCuts.begin`)."""
        self.taken_up = spec
        if self.goal:
            self.goal.begin(spec)
        return spec

    def reviewed(self, unentailed: list, gaps: list, spec: dict) -> None:
        """A review of the plan `spec` within the authoring found these: what a later step takes is read beside them."""
        self.cuts.findings = gaps
        if self.goal:
            self.goal.found(unentailed, spec)

    def settled(self, was: dict, spec: dict, progress=None, versions=()) -> dict:
        """`spec`, what a repair or a fold made of the plan `was`, with what of the person's it took given back: of the goal's
        criteria (`goal_held`) and of the parts' descriptions (`described`)."""
        return self.described(was, self.goal_held(was, spec, progress, versions), progress)

    def goal_held(self, was: dict, spec: dict, progress=None, versions=()) -> dict:
        """`spec`, what a step made of the plan `was`, with each criterion of the goal given back whose line the step took and the
        person's words are not twice read not to ask (`GoalCuts.settle`). Called after every writer of the goal's criteria,
        over the goal as it is installed. `versions`: at the end of the rounds, the goal through them, the latest first (`stood`)."""
        if self.goal is None:
            return spec
        return self.goal.settle(stood(was, spec, versions, self.taken_up or {}), spec, lambda rows, at: _asks_of_the_goal(self.llm, self.task, self.goal.said.noted(), rows, at), self.task, lambda m: say_progress(m, progress))

    def _stated(self, rows: list) -> dict:
        """{(criterion, clause): whether the person's words state it} of `rows` (criterion, its spec, the clause) — the
        whole text this authoring writes from (`_reference`), never only the fragment the criterion quotes: a clause
        his request states elsewhere is his. One call, a clause named in its reply by its number or by its own text; those
        with no answer are asked once more, alone, and one still without is absent — ⊥, never read as not stated."""
        said = _answers_on(self.llm, _reference(self), {(key, x["clause"]): (x["clause"], "") for key, _, x in rows})
        return {at: True in answers for at, answers in said.items()}        # …a clause answered both ways is not cut

    def described(self, was: dict, spec: dict, progress=None) -> dict:
        """`spec`, a repair or a fold of `was`, each sentence it takes out of a part's description put to the person's words: it
        leaves only where two readings made for this taking out, the second not shown the first, both say they do not state it
        — said, and listed with the result it forbade. Any other answer keeps it where it stood, on record and as a finding that
        holds the go (`Cuts`): of four criteria one repair removed as not asked, one was the person's demand (2026-12-29).
        A part that left is noted: what went with it is asked once the rounds end (`heard_again`)."""
        cuts, words, before, after = self.cuts, self.cuts.said.over(self.task), parts_by_id(was), parts_by_id(spec)
        before |= {at: k for at in after if at not in before and (k := cuts.gone.get(at)) is not None}
        cuts.went(was, spec)
        parts = {at: Rewritten(before[at], k) for at, k in after.items() if at in before}
        since = {(at, key) for at in parts if at not in parts_by_id(was) for key in parts[at].out if (at[0], key) in cuts.settled_of_gone}
        why = {(at, key): cuts.recorded(p.id, key, words) for at, p in parts.items() for key in p.out if (at, key) not in since}
        his = {(at, key): (parts[at].id, key) for (at, key), kept in why.items()
               if kept is None and cuts.awaits_his_note(parts[at].id, key, self.task)}
        moved = self._moved_by_his_note(his.values())
        why |= {k: cuts.recorded(*at, words) for k, at in his.items() if at not in moved}
        why |= self._why_kept({(at, key): (parts[at].out[key], parts[at].name, marked(parts[at].was, key))
                               for (at, key), kept in why.items() if kept is None})
        for (at, key), kept in why.items():
            self._decided(parts[at], key, kept, "stays in", progress)
        cut = since | {at for at, kept in why.items() if kept is None}
        text = lambda at, p: p.description({k for x, k in cut if x == at}, cuts.holds(p.id, p.was))
        said = {at: x for at, p in parts.items() if (x := text(at, p)) != p.now}
        return {**spec, "subtasks": [{**k, "description": said[at]} if at in said else k for at, k in after.items()]} if said else spec

    def _decided(self, part: Rewritten, key: str, kept: str | None, stays: str, progress) -> None:
        """A sentence taken out of `part` is cut, or kept (`kept`, why) as an open finding, and said."""
        node, s = f"{self.root_id}.{part.id}", part.out[key]
        if kept is None:
            say_progress(f"repair: «{s}» is cut from {part.id}, the person's words read twice as not asking it — it forbade: "
                         f"{self.cuts.take(part, key, node, self.task)}", progress)
        else:
            self.cuts.keep(part, key, kept, self.cuts.said.over(self.task), node)
            say_progress(f"repair: «{s}» {stays} {part.id}, a finding on it open: {kept}", progress)

    def heard_again(self, spec: dict, progress=None) -> None:
        """What no taking out of these rounds asked, over the plan `spec` they leave: each sentence that left with its part, which leaves
        as any other does; and the kept ones to be asked again — each his later note is read to
        withdraw or change, and each kept on no answer that stands in no part, where no taking out will ask it. Two «not
        stated» over all his words end its finding, listed as given up by his note; a silence changes nothing."""
        touched, silent = self.cuts.unheard(self.task, spec)
        gone = {(p.id, key): p for p in self.cuts.left_with(spec) for key in p.out}
        due = {at: self.cuts.place(*at) for at in [*self._moved_by_his_note(touched), *silent]} | {
            (part, key): (p.out[key], p.name, marked(p.was, key)) for (part, key), p in gone.items()}
        for (part, key), why in self._why_kept(due).items():
            if p := gone.get((part, key)):
                self._decided(p, key, why, "is kept though its part left:", progress)
                continue
            say_progress(f"«{self.cuts.place(part, key)[0]}» of {part}, read again over the person's words: "
                         + (why or "they twice do not ask it, and its finding ends"), progress)
            self.cuts.heard(part, key, why, self.task, spec)

    def _moved_by_his_note(self, ats) -> list:
        """Of the kept sentences `ats`, (part, as compared), those his notes since are read to withdraw or change: one question put to those
        notes alone. On «no», on both answers and on none the record of the others stands."""
        by, moved = {}, []
        for at in ats:
            by.setdefault("\n\n".join(self.cuts.since(*at, self.task)), []).append(at)
        for note, group in by.items():
            got = _answers_on(self.llm, note, {at: _stands(*self.cuts.place(*at)) for at in group}, OF_HIS_NOTE)
            tag_stage(self.llm, Stage.AUTHORING_AGREE)
            moved += [at for at in group if got.get(at) == {True}]
            for at in group:
                if at not in moved:
                    self.cuts.answered(*at, self.cuts.said.over(self.task) if got.get(at) else None)
        return moved

    def _why_kept(self, due: dict) -> dict:
        """{sentence: why the person's words keep it, None where two readings say they do not state it} of `due`, {(…, as compared):
        (as written, its part's name, the text it stood in, marked)}: asked in its place, and once more in a call of its own after a «not stated»."""
        if not due:
            return {}
        root = root_of(self.engine.all_tasks())
        words = "\n\n".join(x for x in dict.fromkeys((root and root.spec.description, self.task, self.cuts.said.noted())) if x)

        def read(ats) -> dict:
            """One reading of `ats`, in a call of its own; none asked, none made."""
            if not ats:
                return {}
            got = _answers_on(self.llm, words, {at: _stands(*due[at]) for at in ats})
            tag_stage(self.llm, Stage.AUTHORING_AGREE)
            return got
        first = read(list(due))
        second = read([at for at in due if first.get(at) == {False}])

        def kept(one, two) -> str | None:
            """Why the first reading's answers `one`, and after a «not stated» the second's `two`, keep the sentence."""
            if not one or one == {False} and not two:
                return NO_ANSWER
            said = one | (two or set())
            return None if said == {False} else STATED if said == {True} else DIFFER
        return {at: kept(first.get(at), second.get(at)) for at in due}

    _SIDE = {"description": "Change the check so it decides what the description says — the TASK takes its side.",
             "check": "Change the description to state what the check decides — the TASK takes the check's side."}

    def repair(self) -> list[str]:
        """The standing findings the repairer is handed, each with the side to keep — every one but those the TASK
        itself demands both ways."""
        return [f"{line}. " + self._SIDE.get(takes, "The TASK leaves the point open: the description states what the "
                                                    "check decides.")
                for line, takes in self.found.values() if takes != "both"] + self._to_pin() + (self.goal.to_take_out() if self.goal else [])

    def _unpinned_line(self, key: tuple, x: dict) -> str:
        return (f"{key[0]} / criterion {key[1]}: its description states «{x['clause']}», which the person's words ask, "
                f"and no check of it refuses it — a result that {x['admits']} passes every check of it")

    def _to_pin(self) -> list[str]:
        """The clauses the person's words state that no check refuses, each handed to the repair once: pin one."""
        due = [(k, x) for k, xs in self.unpinned.items() for x in xs if x["stated"] and (k, x["clause"]) not in self.tried]
        self.tried |= {(k, x["clause"]) for k, x in due}
        return [self._unpinned_line(k, x) + ". Pin a check of it that refuses that result. After any change to it the criterion "
                "is read again whole, every clause of its description against its checks" for k, x in due]

    def forget_gone(self, spec: dict) -> None:
        """Drop findings about criteria the spec no longer carries (renamed or removed)."""
        here = {(ROOT_ID, str(c.get("name"))) for c in spec.get("root_criteria") or []} | {
            (str(k.get("id")), str(c.get("name"))) for k in spec.get("subtasks") or [] for c in k.get("criteria") or []}
        self.found = {k: v for k, v in self.found.items() if k in here}
        self.unpinned = {k: v for k, v in self.unpinned.items() if k in here}
        self.undecided &= here

    def residue(self) -> list[str]:
        """Every standing finding, every criterion the check could not decide, and answers it gave about criteria it
        was not shown — the build's residue."""
        return [line + (" — the TASK demands both: its author's to repair (§9.7), reported, not reworded."
                        if takes == "both" else " — the repair left it.") for line, takes in self.found.values()] + [
            self._unpinned_line(k, x) + " — the repair did not pin it: read at contact (§8.3)" if x["stated"] else
            f"{k[0]} / criterion {k[1]}: whether the person's words ask «{x['clause']}», which no check of it refuses, is "
            f"undecided — asked twice, the model gave no answer (⊥): left as written"
            for k, xs in self.unpinned.items() for x in xs] + [
            f"{n} / criterion {c}: whether its description agrees with its checks is undecided — the check's call "
            f"gave no answer (⊥)" for n, c in sorted(self.undecided)] + (
            [f"the agreement check named {self.unplaced} criterion(s) it was not shown — that part of its answer is "
             f"unread"] if self.unplaced else [])


def _fields(fixed: dict) -> list:
    """The fields a repair patch re-emits — a field re-emitted as null is not re-emitted: taken as the field,
    `"subtasks": null` replaced the split with nothing and the rebuild crashed on it (c_compiler, haiku, 2026-10-31)."""
    return [k for k in fixed if k in AUDIT_SCHEMA["properties"] and fixed[k] is not None]


#: the list fields a patch reads by their key — a part by its id, a root criterion by its name
_KEYED = {"subtasks": "id", "root_criteria": "name"}


def _is_a_leaf(spec: dict, contract_fixed: bool) -> bool:
    """Has this plan a leaf's shape (D(t) = ∅, §2.4): criteria of its own and no part? Read of the plan as authored and
    again before each repair, and a leaf only where both say so: an authoring that came back empty is owed its parts
    whatever a repair writes, one a repair split is a leaf no more. Nor is a split asked of a node held as issued one."""
    return bool(spec.get("root_criteria")) and not spec.get("subtasks") and not contract_fixed


def _patched(spec: dict, fixed: dict, leaf: bool = False, progress=None, contract_fixed: bool = False) -> dict:
    """PATCH semantics: a re-emitted field replaces the old one, omitted fields kept. A part or a criterion the patch
    leaves out stays — taken wholesale, a repair over a few refused probes re-emitted 3 of a plan's 38 criteria and the
    rest were gone without a word (V3_cc2, haiku, 2026-11-01) — and leaves (an orphan part, a duplicate) only where the
    patch removes it by name (`apply_removals`): read off the findings' text, every finding about a part named it, and a
    repair that re-emitted only the other part deleted it whole (2026-12-28).
    `leaf`: the plan it patches is one (`_is_a_leaf`) and stays one unless the patch splits it in two or more: its one
    part is the whole, as at the authoring, and mappings and seams with no part to name are not taken. Handed on as
    problems, two such mappings had the next repair write the part they named: 95 calls, 22 min for a small utility."""
    out, removed, stay = {**spec}, [], []
    # …a contract held as issued loses no criterion here: `held_contract` gave it back, and not the mapping gone with it
    if contract_fixed and (named := fixed.get("remove_root_criteria_names")):
        say_progress(f"repair: the contract stands as issued — {quoted(named)} not removed from it", progress)
        fixed = {k: v for k, v in fixed.items() if k != "remove_root_criteria_names"}
    apply_removals(out, fixed, removed)
    for k in _fields(fixed):
        key, was, out[k] = _KEYED.get(k), out.get(k), fixed[k]
        if key and isinstance(fixed[k], list) and isinstance(was, list):
            old = {x.get(key): x for x in was if isinstance(x, dict)}
            here = {x.get(key) for x in fixed[k] if isinstance(x, dict)}
            left = [x for x in was if isinstance(x, dict) and x.get(key) not in here]
            out[k] = [with_left_out(x, old[x.get(key)].get("criteria") or [], stay)
                      if k == "subtasks" and isinstance(x, dict) and x.get(key) in old else x for x in fixed[k]] + left
            # …a new name among the root's may be an old one renamed: both stand, and that is said
            if k == "root_criteria" and left and (new := [i for i in here if i not in old]):
                stay.append(f"{ROOT_ID} keeps {quoted(x.get(key) for x in left)} beside the new {quoted(sorted(map(str, new)))}")
    if removed:
        say_progress(f"repair: removed by the patch, not in the plan as they stood: {'; '.join(removed)}", progress)
    if stay:
        say_progress(f"repair: {'; '.join(stay)}", progress)
    if leaf and not (whole := _one_part_is_the_whole(out)).get("subtasks"):
        if parts := out.get("subtasks"):
            say_progress(f"repair: the goal is a leaf — its one part {parts[0].get('id')} is folded into the whole", progress)
        elif lost := [f"{len(out[k])} {what}" for k, what in (("mappings", "mapping(s)"), ("deps", "seam(s)")) if out.get(k)]:
            say_progress(f"repair: the goal is a leaf — {' and '.join(lost)} with no part to name are not taken", progress)
        out = {**whole, "mappings": [], "deps": []}
    return out


def _admitted(criterion: dict) -> bool:
    """Whether the admission would take this criterion of a spec as it is written."""
    return not admission_defects([_criterion(criterion)])


def _required(criterion: dict, cap: int = 160) -> str:
    """What a criterion required, as the customer reads it on one line of the plan file: the name alone told him nothing
    (stranger run s17b's «root / core leaves»). No `|`: the taken-back lines are joined by it."""
    said = " ".join(str(criterion.get("description") or "").split()).replace("|", "/")
    return f"«{said[:cap]}{'…' if len(said) > cap else ''}»" if said else "(no description)"


def _refilled(history: list, spec: dict) -> tuple[dict, list[str]]:
    """`spec` with each part a patch emptied as it last stood in `history`, and a line for each admitted criterion so come
    back: its every criterion was removed, the part was not — left empty, it went unsaid with its mapping, or nothing was
    built (a critic's probe, 2026-12-29). A version holding a part of that id with no criterion shows none emptied: one
    WRITTEN empty beside its namesake took the namesake's, and a plan the admission refused was built (same day)."""
    def stood(pid) -> list:
        """Part `pid`'s criteria in the latest version whose every part of that id has some."""
        of = ([x.get("criteria") for x in h.get("subtasks") or () if x.get("id") == pid] for h in reversed(history))
        return next((v[0] for v in of if v and all(v)), [])
    parts, said = [], []
    for k in spec.get("subtasks") or ():
        pid = k.get("id")
        if not k.get("criteria") and (was := stood(pid)):
            k = {**k, "criteria": was}
            said += [f"{pid} / {c.get('name')} comes back: every criterion of {pid} was removed, not the part"
                     for c in was if _admitted(c)]
        parts.append(k)
    return {**spec, "subtasks": parts}, said


def _taken_back(history: list, spec: dict, progress, contract_fixed: bool = False) -> dict:
    """`spec` as it may go to the build when no repair round follows: a criterion the admission refuses goes back to its
    latest admitted text in `history`, the versions before it, oldest first; one that never had any leaves, said here, and an admitted criterion
    the last patch removed from that node comes back, said too, nothing tying the two; a part left with no criterion leaves
    with its seams. A refused probe ended a paid authoring at its build after the rounds were spent (E2 T03, 2026-11-02).
    Only at the end of the rounds: taken back earlier, the next round is never told what it could still finish (critic)."""
    spec, undone = _refilled(history, spec)
    out = dict(spec)

    def versions(of) -> list:
        """A node's criteria through `history`, the latest first."""
        return [c for h in reversed(history) for c in of(h) or ()]

    def held(where: str, of) -> list:
        """One node's criteria as they may go to the build."""
        kept, left = [], False
        for c in of(spec) or ():
            name = c.get("name")
            if _admitted(c):
                kept.append(c)
            elif old := next((v for v in versions(of) if v.get("name") == name and _admitted(v)), None):
                undone.append(f"{where} / {name} goes back to its admitted text")
                kept.append(old)
            else:
                undone.append(f"{where} / {name} leaves: no version of it was admitted — it required: {_required(c)}")
                left = True
        here = {c.get("name") for c in kept}
        back = [c for c in of(history[-1]) or () if left and c.get("name") not in here and _admitted(c)]
        undone.extend(f"{where} / {c.get('name')} comes back: removed beside what was refused" for c in back)
        return kept + back

    def part_of(pid):
        """Reads part `pid`'s criteria off a version of the spec."""
        return lambda h: next((k.get("criteria") for k in h.get("subtasks") or () if k.get("id") == pid), None)
    if not contract_fixed:
        out["root_criteria"] = held(ROOT_ID, lambda h: h.get("root_criteria"))
    kids = [{**k, "criteria": held(str(k.get("id")), part_of(k.get("id")))} for k in spec.get("subtasks") or ()]
    out["subtasks"] = [k for k in kids if k["criteria"]]
    if undone:
        parts, roots = {k.get("id") for k in out["subtasks"]}, {c.get("name") for c in out.get("root_criteria") or ()}
        undone += [f"{k.get('id')} leaves: the part goes with it, no criterion of it is left"
                   for k in spec.get("subtasks") or () if k.get("id") not in parts]
        out["mappings"] = [m for m in spec.get("mappings") or () if m.get("child_id") in parts and m.get("criterion") in roots]
        out["deps"] = [d for d in spec.get("deps") or () if d.get("from") in parts and d.get("to") in parts]
    # …and a deferral still refused — or left with no producer by a part taken back — waits on nothing: its part is
    # owed its split now, as one too big for a session is (`split_owed`)
    for k, why in [(k, w) for k in out["subtasks"] if (w := refused_deferrals(out).get(str(k.get("id")))) is not None]:
        undone.append(why)
        k.pop("split_after")
        k["fits_one_session"] = False
    if undone:
        say_progress("repair: the rounds are spent, what the admission refuses is taken back: " + " | ".join(undone), progress)
    return out if undone else spec


def admission_refusals(spec: dict, contract_fixed: bool = False) -> list[str]:
    """What the admission refuses in `spec` as written, by rule and with no model — one reading for the go, which refuses
    a plan file with them, and for `plan`, whose answer names them before the customer gives that go."""
    return _refused_probes(spec, contract_fixed) + seam_problems(spec) + deferral_problems(spec)


def _with_one_typing(spec: dict, patch: dict, start: str) -> dict | None:
    """`spec` with the first check of `patch` that is one of the same criterion's own started by `start`
    (`only_the_start_is_new`), appended to it where the admission takes the criterion so; None where none is."""
    own = {(n, c.get("name")): c for n, crits in _nodes(spec) for c in crits}
    for key, new in (((n, c.get("name")), c) for n, crits in _nodes(patch) for c in crits if _shaped(c)):
        was = (own.get(key) or {}).get("check") or ()
        for p, q in ((p, q) for p in new.get("check") or () for q in was if only_the_start_is_new(p, q, start)):
            check = [*was, {**q, "command": p["command"]}]
            if _admitted({**own[key], "check": check}):
                return _with(spec, "check", {key: check})
    return None


def _unadmitted(agree: "_Agreement", spec: dict) -> bool:
    """Does the goal of `spec` keep a criterion the admission refuses?"""
    return bool(agree.goal and agree.goal.unadmitted(spec))


def _whole_or_nothing(agree: "_Agreement", spec: dict, progress=None) -> None:
    """The rounds over, a plan that keeps what the admission refuses is not built of less (`Unadmitted`): what left with its parts
    is read here, over the plan its file holds, for no build is there to read it over (`heard_again`)."""
    if _unadmitted(agree, spec):
        agree.heard_again(spec, progress)
        raise Unadmitted(spec, agree.goal, agree.cuts, list(calls_of(agree.llm)))


def _typed_once(spec: dict, request: str, llm, executor: str, progress, agree: _Agreement) -> dict:
    """`spec`, its author asked once in the whole authoring for a check started as the person's words start the result,
    where none is (`agree.starts`) — a start of one word has no launcher to put in another's place. From the answer a check is only added: all that stood stands, whatever the reading of
    his words was worth."""
    missing = [s for s in dict.fromkeys(x["start"] for x in agree.starts) if " " in s and not typed(spec, s)]
    if not missing:
        return spec
    agree.starts = []
    say_progress(f"auditor: no check has {', '.join(f'`{s}`' for s in missing)} in its command or files: asked for one", progress)
    patch = audit_fix(llm, request, spec, list(map(ask, missing)), executor) or {}
    tag_stage(llm, f"{Stage.AUDIT_FIX}-command")
    for start in missing:
        spec = _with_one_typing(spec, patch, start) or spec
    return spec


def _repaired_before_build(spec: dict, request: str, llm, executor: str, progress, contract_fixed: bool,
                           agree: _Agreement, closed: bool = False, pins: "PinsOnTheBase | None" = None, note: str = "") -> dict:
    """What the admission would refuse, a seam its files contradict, a criterion its own checks deny (`agree`), a pin
    that cannot run on any work (`pins`) and a criterion the request does not ask (`beyond_the_request`), repaired
    before anything is built (bounded by REPAIR_ROUNDS); a patch that
    rewrote criteria is checked again. `closed`: the plan is the user's, handed in whole — refused as it stands, never
    rewritten by a model; a pin of it that cannot run is no refusal, said in its review. `note`: the customer's words on the
    plan, given to the repair with the refusals. What each step takes from the goal's criteria is settled after it (`goal_held`); a plan whose kept criterion the
    admission still refuses when the rounds end is not built (`Unadmitted`)."""
    drafted, authored = spec, _is_a_leaf(spec, contract_fixed)
    spec = agree.check(asked := _typed_once(spec, request, llm, executor, progress, agree))
    # …what the drafting trims before the goal first goes to the admission stood in no plan; of a goal that stands, it is a step
    spec = agree.goal_held(asked, spec, progress) if agree.stands else agree.takes_up(spec)
    if agree.taken_up is None:
        agree.takes_up(asked)
    history = [drafted, spec]
    for r in range(REPAIR_ROUNDS):
        if not (refused := admission_refusals(spec, contract_fixed) + agree.repair()
                + (pins.flags(spec, contract_fixed) if pins and not closed else [])
                # …only where the request alone is what the system writes from (`agree.on`): a customer's note asks too
                + (_beyond(spec, agree) if agree.on else [])):
            break
        if closed:
            # …THE USER'S PLAN IS NOT REPAIRED BEHIND HIS BACK: the go called a model and patched a handed-in plan the
            # admission would refuse, so the project ran a plan nobody had read (the .gfso standard's check, 2026-10-31)
            raise ValueError("the plan handed in is refused as it stands — " + " | ".join(refused)
                             + ". Repair it in the file (`refine_plan` with a note naming these), or hand it in open "
                               "(`open_plan=true`) for the system to repair")
        say_progress(f"{r + 1}/{REPAIR_ROUNDS} repairer: {len(refused)} probe(s) the admission refuses, seam(s) its "
                  f"files contradict or criteria their checks deny, before the build: "
                  + " | ".join(refused), progress)
        leaf = authored and _is_a_leaf(spec, contract_fixed)
        fixed = audit_fix(llm, request, spec, refused + ([f"THE CUSTOMER'S NOTES ON THIS PLAN, which the repair follows: {note}"]
                                                         if note.strip() else []) + _told_kept(agree), executor, leaf=leaf) or {}
        tag_stage(llm, f"{Stage.AUDIT_FIX}-pre-{r + 1}")
        history.append(spec)
        spec = agree.settled(spec, _patched(spec, fixed, leaf, progress, contract_fixed), progress)
        agree.forget_gone(spec)         # …a patch may only remove: nothing to check again, and no finding of what left
        if any(k in fixed for k in _CRITERIA_FIELDS):
            spec = agree.goal_held(spec, agree.check(spec), progress)
    if closed:
        return spec
    spec = agree.settled(spec, _taken_back(history, spec, progress, contract_fixed), progress, history[:0:-1])
    _whole_or_nothing(agree, spec, progress)
    return spec


def _told_kept(agree: _Agreement) -> list[str]:
    """What the next repair is told of the goal's lines kept against the one before, once."""
    if not agree.goal:
        return []
    told, agree.goal.told = agree.goal.told, []
    return told


def repaired_before_build(spec: dict, request: str, llm, executor: str, progress, engine: Engine, root_id: str,
                          pins: "PinsOnTheBase | None" = None, asks: str = "", cuts: "Cuts | None" = None,
                          goal: "GoalCuts | None" = None, note: str = "") -> dict:
    """`spec` with what the admission would refuse repaired by `llm` before anything is built — the refine of a plan
    file the go refused, whose refusals are the round's first findings (`planning.refine`); `note`, its customer's notes as they
    were sent, `asks`, what of them its criteria may quote; `cuts`, `goal`: `refine_with`."""
    return _repaired_before_build(spec, request, llm, executor, progress, False,
                                  _Agreement(llm, engine, root_id, request, False, False, asks, cuts, goal), pins=pins, note=note)


def unasked_again(engine: Engine, root_id, request: str, llm, asks: str, goal: GoalCuts) -> None:
    """The clauses of the goal read as not asked under fewer words of his than he has said now (`GoalCuts.unasked`), read once more
    over them all: one still not asked holds nothing, any other answer leaves it to the review, as a clause nobody read."""
    if not (due := goal.unheard(request)):
        return
    agree = _Agreement(llm, engine, str(root_id), request, False, False, asks, goal=goal)
    stated = _answers_on(llm, _reference(agree), {at: (at[1], "") for at in due})
    goal.heard({x for (_, x), said in stated.items() if said == {False}}, request)


def heard_again(engine: Engine, root_id, request: str, llm, cuts: Cuts, spec: dict, progress=None) -> None:
    """The sentences kept in the parts of the plan `spec`, as the rounds left it: a finding whose refusing check they took away or changed
    is open again, and those no taking out asked of are, with those that left with their part (`_Agreement.heard_again`)."""
    cuts.settled(spec).reopen(str(root_id), lambda ended: rest_moved(engine, TaskId(str(root_id)), ended))
    _Agreement(llm, engine, str(root_id), request, False, False, cuts=cuts).heard_again(spec, progress)


def go_refusals(spec: dict, request: str, root_id: str = ROOT_ID, assignee: str | None = None,
                max_iterations=None, child_assignee=None, review: dict | None = None) -> list[str]:
    """Everything the go refuses in a plan file as it stands, with no model: the admission's rules, then its split built
    where nothing is kept. ONE reading: the go refuses on it, `plan`'s answer names it before the go is given — the
    answer read the rules alone, and a file with an unmapped criterion passed it and failed the go (critic). `review`, the
    file's: a criterion of the goal kept though the admission refuses it is said with why, and whose move lifts it."""
    # …the rules first: a split they refuse cannot be built to read (the root's admission refuses it outright)
    if refused := admission_refusals(spec):
        return [why_refused(x, review) for x in refused]
    with drafting() as trial:
        _, tid, dropped = build_graph_live(spec, request, trial, root_id=root_id, assignee=assignee or agent_id(),
                                           max_iterations=max_iterations, child_assignee=child_assignee)
        return list(map(str, _problems(trial, tid, dropped)))


def _admitted_as_it_stands(spec: dict, request: str, root_id: str, assignee: str, max_iterations, child_assignee) -> None:
    """A closed plan's split as the admission reads it, before anything stands in the project — refused naming why. A
    plan whose split the admission refused was built as its root alone and handed to one executor as a leaf: the
    customer's plan rewritten by removal (critic over the closed go)."""
    if wrong := go_refusals(spec, request, root_id, assignee, max_iterations, child_assignee):
        raise ValueError("the plan handed in is refused as it stands — " + " | ".join(wrong)
                         + ". Repair it in the file: one you wrote, edit it and hand it in again (`plan(plan=)`); "
                           "one the system wrote, `refine_plan` with a note naming these; or hand it in open "
                           "(`open_plan=true`) for the system to repair")


def built_line(built: int, problems: list, proposed: int) -> str:
    """The builder's last progress line: what was built of the split — `built` children of the `proposed` parts — and
    its `problems`."""
    residue = f"builder: honest residue — {len(problems)} problem(s)"
    if built:
        return residue if problems else ("builder: structurally clean (L0/L1) — whether the criteria DECIDE the goal is "
                                         "a different question, answered below and by the Level-2 review")
    if any(str(p).startswith("the admission refused") for p in problems):
        return "builder: nothing was built — the admission refused the split it proposed (the residue says why)"
    if proposed:
        return f"builder: nothing was built — none of the {proposed} proposed part(s) was built (the residue says why)"
    if any(str(p).startswith("the authoring proposed no subtasks") for p in problems):
        return "builder: nothing was built — no verdict to give (the model proposed no subtasks)"
    # …a goal authored as one part is a leaf (§3.7), healthy: said as "nothing built", it read as a failure
    return "builder: one part — the goal is worked whole and checked by its own criteria" + (
        f"; {residue[9:]}" if problems else "")


def _build_verified(spec: dict, request: str, engine: Engine, root_id: str, assignee: str,
                    llm, progress=None, max_iterations: int | None = None,
                    child_assignee: str | None = None, executor: str = "",
                    contract_fixed: bool = False,
                    agree: "_Agreement | None" = None, closed: bool = False,
                    folded: bool = False, pins: "PinsOnTheBase | None" = None) -> tuple[TaskId, dict, list[str]]:
    """Build wholesale, then repair-loop: problems → one corrective audit call → wholesale re-build
    (revision semantics). Bounded by REPAIR_ROUNDS; returns the final (root_id, spec, residual problems).
    The dispatcher is QUIESCED for the WHOLE verified cycle (build + repairs): the graph's contract is
    "only verified states" — an intermediate build with known problems must not be dispatched
    (observed live: executors spawned on a 2-problem intermediate graph a repair was about to revise).
    `contract_fixed`: the node's contract stands as issued (`held_contract`) — every patch is read against it.
    `agree`: the authoring's `_Agreement` — whether the criteria the system writes say what their own checks deny; it
    lives across the authoring's rounds. None: nothing is checked (a plan the caller brought). `pins`: the plan's pins run
    over the base as it writes them (`PinsOnTheBase`); None, none run."""
    hold = (lambda d: held_contract(d, engine.graph.get_task(TaskId(root_id)))) if contract_fixed else (lambda d: d)
    agree = agree or _Agreement(llm, engine, root_id, request, False, contract_fixed)
    authored = _is_a_leaf(spec, contract_fixed)
    spec = hold(_repaired_before_build(hold(spec), request, llm, executor, progress, contract_fixed, agree, closed, pins))
    _no_plan(spec, engine, root_id, llm, contract_fixed)
    if closed:
        _admitted_as_it_stands(spec, request, root_id, assignee, max_iterations, child_assignee)
    with quiesced(engine):
        say_progress("builder: wholesale build through the FSM…", progress)
        staged("builder")
        eng, rid, dropped = build_graph_live(spec, request, engine, root_id=root_id, assignee=assignee,
                                                 max_iterations=max_iterations, closed=closed,
                                                 child_assignee=child_assignee, contract_fixed=contract_fixed)
        # …AND WHAT THE GO WILL REFUSE, after each build: a post-build patch rewrote parts and seams and nothing read its
        # seams again — c_compiler's file came out with 23 the go refused (2026-11-11). A closed plan was read before.
        found = lambda: _problems(engine, rid, dropped) + ([] if closed else admission_refusals(spec, contract_fixed))
        problems = found()
        say_progress(f"builder: {len(engine.graph.get_active_children(rid))} nodes · {len(dropped)} dropped · "
                  f"{len(problems)} problem(s)", progress)
        for r in range(0 if closed else REPAIR_ROUNDS):      # …a closed plan's residue is said, not patched
            # …nor one whose node a move re-issued or cancelled meanwhile: no later round of it lands
            if not problems or engine.authorings.superseded(root_id):
                break
            say_progress(f"{r + 1}/{REPAIR_ROUNDS} repairer: {len(problems)} problem(s) → corrective auditor (patch)…",
                      progress)
            enter_stage(llm, f"{r + 1}/{REPAIR_ROUNDS} repairer")
            leaf = authored and _is_a_leaf(spec, contract_fixed)
            fixed = audit_fix(llm, request, spec, problems + _told_kept(agree), executor, leaf=leaf)
            tag_stage(llm, f"{Stage.AUDIT_FIX}-{r + 1}")
            if not fixed:
                break  # repair call failed — return the honest residue
            # …the build reads this patch at once and refuses it there: no round of its own would ever be told
            spec = hold(_repatched(spec, fixed, leaf, progress, contract_fixed, agree))
            patched = [k for k in fixed if k in _fields(fixed)]
            say_progress(f"{r + 1}/{REPAIR_ROUNDS} repairer {stat_line(llm)} · patched: {', '.join(patched)}", progress)
            # …a plan whose kept criterion the admission refuses is built by no round: the next one may still mend it
            if not _unadmitted(agree, spec):
                eng, rid, dropped = build_graph_live(spec, request, engine, root_id=root_id, assignee=assignee,
                                                     max_iterations=max_iterations,
                                                     child_assignee=child_assignee, contract_fixed=contract_fixed)
            problems = found()
        _whole_or_nothing(agree, spec, progress)
        problems = problems + agree.residue()
        # "No problems" over an EMPTY build is vacuous, not clean — the checks had nothing to fail
        # on. Said as "verified clean", it read as a good decomposition to anyone watching the
        # progress line, in exactly the case that matters most: the provider was unreachable or
        # unauthenticated, so nothing was ever proposed.
        built = len(engine.graph.get_active_children(rid))
        failed = sum(1 for c in calls_of(llm) if isinstance(c, dict) and c.get("parse_failed"))
        # `folded`: the authoring proposed one part and it was folded into the whole (`_one_part_is_the_whole`) — a leaf
        # by the leaf test, not an empty answer; told by the caller, since the spec reads the same either way
        if not built and not problems and not folded and ((failed and not spec.get("subtasks")) or contract_fixed):
            # …AND THE RESULT SAYS IT, not only the progress line: an authoring whose structured answers failed to parse
            # returned `holes: []` over an unsplit node (haiku-5-5 on sql_database, 2026-10-22), read as clean. A root
            # authored as a leaf is no such case (§3.7); a split asked of a node held as issued is.
            problems = [f"the authoring proposed no subtasks — nothing was built"
                        + (f" ({failed} model answer(s) did not parse against the plan's schema)" if failed else "")]
        # …AND "CLEAN" NAMES WHAT WAS CHECKED. The word answers the STRUCTURAL checks and nothing
        # else, and it was read as a verdict on the plan: an ordinary user's first call came back
        # `holes: []` and `builder: verified clean` in the same payload as "NOTE: 7 obligation(s) of
        # this goal are still decided by no criterion", and wrote it down as the first surprise of
        # the session — two readings of one plan disagreeing about whether it was clean (wave 25,
        # 2026-09-05). Both were true; only one of them was qualified.
        say_progress(built_line(built, problems, len(spec.get("subtasks") or [])), progress)
        # …at each build, not once the rounds end: the next round starts from what was built, and may end the authoring (`Unadmitted`)
        agree.cuts.went(spec, extract_spec(engine, str(rid)))
        return rid, spec, problems


def _repatched(spec: dict, fixed: dict, leaf: bool, progress, contract_fixed: bool, agree: _Agreement) -> dict:
    """The built plan `spec` after a repair's patch `fixed`, what the admission refuses of it taken back — the build reads it at
    once — and its criteria checked before the rebuild, what the patch rewrote still differing from the graph: what each of
    these takes from the goal is settled after it."""
    patch = agree.goal_held(spec, _patched(spec, fixed, leaf, progress, contract_fixed), progress)
    spec = agree.described(spec, agree.goal_held(patch, _taken_back([spec], patch, progress, contract_fixed), progress, [spec]), progress)
    agree.forget_gone(spec)
    return agree.goal_held(spec, agree.check(spec), progress) if any(k in fixed for k in _CRITERIA_FIELDS) else spec


def _no_plan(spec: dict, engine: Engine, root_id: str, llm, contract_fixed: bool) -> None:
    """Refuse to build a plan any node of which has no criterion it decides — before anything is built or issued.

    Measured (spreadsheet_engine, 2026-10-11): the fold's structured call failed to parse, its retry
    answered `{}` — an honest "nothing to change" for a patch, and on the first round "no plan" — and the
    build ASSIGNed a root with `criteria: []`, which a system executor then took. A subtask with none is the
    same defect one level down: the admission refuses it, after the root was issued. The repair rounds above
    are the retry budget (each such node is a contract defect the admission refuses); what they leave without
    a criterion is reported, not built, so the caller can ask again over an unchanged plan. A subtask's seams
    are not in its spec's `criteria` (they ride `deps`), so the spec reads only what the node decides."""
    new_root = not contract_fixed and engine.graph.get_task(TaskId(root_id)) is None

    def settled(sid) -> bool:
        """A child already terminal: its contract is frozen (§12.14), so no round can write it — old data from
        before the rule (a seams-only DONE child) would otherwise refuse every refine of its parent for good."""
        t = engine.graph.get_task(TaskId(f"{root_id}.{sid}"))
        return t is not None and t.state.name in ("DONE", "ABANDONED")
    empty = ([root_id] if new_root and criterionless(spec.get("root_criteria")) else []) + [
        str(k.get("id")) for k in spec.get("subtasks") or []
        if criterionless(k.get("criteria")) and not settled(k.get("id"))]
    if not empty:
        return
    calls = [c for c in calls_of(llm) if isinstance(c, dict)]
    failed = sum(1 for c in calls if c.get("parse_failed"))
    raise NoPlan(f"auto_decompose: the authoring left {', '.join(empty)} with no criterion it decides — a task's "
                 f"criteria are a finite NONEMPTY set (§2.2) — so this plan was not built and nothing of it was "
                 f"issued. "
                 + (f"{failed} of {len(calls)} model call(s) returned no parseable plan, and the "
                    f"{REPAIR_ROUNDS} repair round(s) did not write the criteria. " if calls else
                    "The model completed no call — the LLM provider answered nothing (unreachable, or not "
                    "authenticated; see the server log). ")
                 + ("The project is unchanged: call auto_decompose again with the same request." if new_root else
                    f"What stands on '{root_id}' is unchanged: call auto_decompose again."), list(calls))



def _dens_patch(patch: dict, root_id: str) -> dict:
    """The fold reads the graph's projection, whose node ids are namespaced (`root.walker`) — normalize
    any echoed prefix back to spec ids so the merge matches the extracted state."""
    p = f"{root_id}."

    def dn(x) -> str:
        """The node id without the root prefix — what a reader of the plan calls it."""
        return str(x).removeprefix(p)

    out = dict(patch)
    for key in ("add_subtasks", "update_subtasks"):
        if key in out:
            out[key] = [{**c, "id": dn(c.get("id", ""))} | ({"split_after": {**c["split_after"], "after": [
                dn(x) for x in c["split_after"].get("after") or ()]}} if isinstance(c.get("split_after"), dict) else {})
                for c in out[key]]
    if "remove_subtask_ids" in out:
        out["remove_subtask_ids"] = [dn(x) for x in out["remove_subtask_ids"]]
    for key in ("add_mappings", "remove_mappings", "remove_subtask_criteria"):
        if key in out:
            out[key] = [{**m, "child_id": dn(m.get("child_id", ""))} for m in out[key]]
    for key in ("add_deps", "remove_deps"):
        if key in out:
            out[key] = [{**d, "from": dn(d.get("from", "")), "to": dn(d.get("to", ""))} for d in out[key]]
    return out


#: What the authoring reads when its author is not the node's issuer (`held_contract`): the split maps onto a contract
#: it does not write.
_HELD = ("\n\n# THE NODE'S CRITERIA ARE FIXED — they are its issuer's contract, not yours (Inv-1). Map every subtask "
         "onto them by their exact names; do not add, rename or remove any. A defect you see in them is reported to "
         "the issuer, not written into the plan.")


#: How a round reads a root criterion the review found the parts do not secure: a defect of the split, its decomposer's
#: to repair at the parts (§2.4 joint sufficiency, §9.7) — a root criterion added beside it is one more the parts leave.
SPLIT_DEFECT = ("Each is a criterion of this node that the parts' criteria do not jointly secure — a defect of the SPLIT, "
                "repaired at the PARTS: give the parts that build it criteria with pinned checks that together secure "
                "it, mapped to it (add_mappings), or sharpen theirs. A new root criterion repairs none of these; add one "
                "only for a requirement the goal's criteria do not yet state. ")
#: …and the other place such a finding may lie, while the goal's criteria are a draft of the person's words (§6.7, §14.2)
OVER_STRICT = ("Where instead the root criterion itself demands more than the person's words state or plainly imply, change THAT "
               "criterion to what they ask: name it in `remove_root_criteria_names` and give it whole, under the same name, "
               "with its checks, in `add_root_criteria`. Never below those words: a change that gives up a demand they make "
               "is undone, and each change of it is shown to the person before the go.")


def refine_with(engine: Engine, request: str, root_id: str, assignee: str, llm, findings: str, progress=None,
                executor: str = "", pins: "PinsOnTheBase | None" = None, asks: str = "",
                cuts: "Cuts | None" = None, goal: "GoalCuts | None" = None) -> tuple[bool, dict, list[str]]:
    """One refine round over the built graph with `findings` in hand — a customer's note, a review's list — folded
    instead of searched for (`_refine_round`); `asks`, the customer's notes, which its criteria may quote; `cuts`, what the
    plan's rounds took out of its parts' descriptions; `goal`, the record of its goal's criteria."""
    return _refine_round(engine, request, root_id, assignee, llm, progress=progress, executor=executor, findings=findings,
                         agree=_Agreement(llm, engine, root_id, request, True, False, asks, cuts, goal), pins=pins)


def _refine_round(engine: Engine, request: str, root_id: str, assignee: str, llm,
                  progress=None, label: str = "1/1", executor: str = "",
                  contract_fixed: bool = False, findings: str = "",
                  agree: "_Agreement | None" = None, pins: "PinsOnTheBase | None" = None) -> tuple[bool, dict, list[str]]:
    """ONE refinement application over the BUILT GRAPH as the state: BOTH roles read the graph's real
    projection (+ any current structural holes) — the one canonical textual read, no separate
    renderer; the auditor folds the findings in as a patch (ids normalized from the projection's
    namespace back to spec ids); the merge rebuilds THROUGH the FSM as a wholesale revision (same
    ids, subtree retained, Del of existing children preserved). Returns (changed, spec, problems);
    changed=False ⟺ converged (ALREADY-COVERED or an empty fold). NB a fold REMOVAL leaves the
    removed node live-but-unmapped (the non-redundancy hole surfaces it) — abandoning work is the
    issuer's explicit CANCEL, never an implicit side effect of refinement."""
    proj = engine.project(TaskId(root_id))
    cur_holes = engine.graph_holes(TaskId(root_id))
    kids = engine.graph.get_active_children(TaskId(root_id))
    # FROZEN = settled. An ESCALATED child is not settled — it is waiting for its issuer and takes a
    # revision like any live node (§12.5), so a refine round may still restructure around it.
    frozen = [c for c in kids if c.state.name in ("DONE", "ABANDONED")]
    # RUNTIME contact feeds the replan: a BLOCKED child is the world's verdict on the plan's seams
    # (observed live: an inverted Dep direction deadlocked the graph, and the fold — reading only the
    # static projection — could not see WHY, so it re-derived the same structure). Surface each
    # blocked child with its recorded BLOCK reason so the auditor can restructure against it.
    blocked = [(c, next((a.reason for a in reversed(engine.audit_log(c.id))
                         if a.signal == Signal.BLOCK and not a.rejected and a.reason), ""))
               for c in kids if c.state.name == "BLOCKED" and not unread.blocker(engine.graph, c.id)]
    contradictions = _dep_contradictions(engine)
    # …AND WHAT THE LEVEL-2 CHECK SAID, which the fold never saw. A refine run straight after a
    # review that left eleven findings open returned a projection byte-identical to the one
    # before it, `holes: []`, and charged for the round — the findings are the plan's known
    # defects, in the caller's hand at that exact moment, and the one verb whose job is to
    # repair the plan was the only reader that did not get them (agent door, 2026-08-22).
    l2_open = engine.open_l2_findings(TaskId(root_id)) or []
    state_view = proj + (_HELD if contract_fixed else "") + (("\n\n# CURRENT STRUCTURAL HOLES (unmet checks)\n"
                          + "\n".join(f"- {h['task_id']} / {h['check']}: {h['details']}" for h in cur_holes))
                         if cur_holes else "") \
        + (("\n\n# OPEN LEVEL-2 FINDINGS on this plan (the causal check — the Pragmatic level, §9.1)\n"
            "Each is a criterion the children's criteria do not entail, a conflict between "
            "them, or an obligation of THIS node's goal that no pinned check its validation runs decides. "
            "They are the plan's known defects: fold them in, or leave them for the issuer to "
            "dispute in writing — but do not return an unchanged plan while they stand." "\n"
            + "\n".join(f"- {f}" for f in l2_open)) if l2_open else "") \
        + (("\n\n# COMPLETED SUBTASKS — contracts FROZEN\n"
            "These subtasks are terminal; their contracts cannot change (no update/remove — a terminal node "
            "admits no revision; which of this node's criteria one covers is the split's mapping, not its "
            "contract). Route any NEW obligation to a NEW subtask.\n"
            + "\n".join(f"- {c.id} ({c.state.name})" for c in frozen)) if frozen else "") \
        + (("\n\n# BLOCKED SUBTASKS — runtime contact (the world rejected the current seams)\n"
            "Each blocked executor reported WHY it cannot proceed. If a reason reveals a wrong or "
            "missing dependency (e.g. the declared Dep direction contradicts what the work really "
            "consumes), FIX the structure: re-emit the affected subtasks with corrected dep seams.\n"
            + "\n".join(f"- {c.id}: {r[:300]}" for c, r in blocked)) if blocked else "") \
        + (("\n\n# DECLARED SEAMS REFUTED BY CONTACT — the fix direction is NOT a guess\n"
            "BLOCK recorded discovered dependency edges (runtime ground truth). Each line below "
            "contradicts a declared seam running the opposite way. Re-emit the affected subtasks "
            "with the seam in the DISCOVERED direction and drop the refuted declared seam.\n"
            + "\n".join(f"- {c}" for c in contradictions)) if contradictions else "")
    # FINDINGS ALREADY IN HAND ARE NOT SEARCHED FOR AGAIN: the search is the open enumeration of what the plan
    # misses, and a caller holding the list (the goal's undecided obligations) paid ~140 s for it to be re-derived
    # beside the list (haiku coreutils, 2026-10-12) — the fold reads the list itself
    if findings:
        holes = findings
    else:
        say_progress(f"{label} searcher (over the graph projection)…", progress)
        enter_stage(llm, f"{label} searcher")
        holes = search(llm, request, state_view)
        tag_stage(llm, Stage.SEARCH_REFINE)
        say_progress(f"{label} searcher {stat_line(llm)} · +{len(holes) / 1000:.1f}k chars findings", progress)
    if holes.lstrip().upper().startswith(COVERED):
        say_progress(f"{label} searcher: ALREADY-COVERED — converged", progress)
        return False, extract_spec(engine, root_id), []
    spec = extract_spec(engine, root_id)
    agree = agree or _Agreement(llm, engine, root_id, request, True, contract_fixed)
    agree.takes_up(spec)
    holes += "".join(f"\n- {x}" for x in _told_kept(agree))
    say_progress(f"{label} auditor (fold into the graph state)…", progress)
    enter_stage(llm, f"{label} auditor")
    patch = _dens_patch(audit_fold(llm, request, state_view, holes, executor=executor) or {}, root_id)
    tag_stage(llm, Stage.AUDIT_FOLD_REFINE)
    new_spec, ops = fold_merge(spec, patch)
    new_spec = held_contract(new_spec, engine.graph.get_task(TaskId(root_id))) if contract_fixed else new_spec
    if not ops:
        say_progress(f"{label} auditor {stat_line(llm)} · empty fold — converged", progress)
        return False, spec, []
    d0, dep0, v0 = shape(spec)
    d, dep, v = shape(new_spec)
    say_progress(f"{label} auditor {stat_line(llm)} · |D| {d0}→{d} · |Dep| {dep0}→{dep} · "
              f"|V| {v0}→{v} · ops: {'; '.join(ops)}", progress)
    new_spec = agree.settled(spec, new_spec, progress)
    try:
        rid, new_spec, problems = _build_verified(new_spec, request, engine, root_id, assignee, llm,
                                                  progress=progress, executor=executor, contract_fixed=contract_fixed,
                                                  agree=agree, pins=pins)
    except NoPlan as no:          # a round over a standing plan that authored no contract leaves that plan, said
        say_progress(f"{label} {no}", progress)
        return False, spec, [str(no)]
    return True, new_spec, problems


def refine(engine: Engine, root_id: str = ROOT_ID, rounds: int = 1, model: str = MODEL_DEFAULT,
           llm=None, progress=None) -> DecomposeResult:
    """Apply `rounds` refinement operations to an EXISTING decomposition — the graph is the state
    ("+1 итерация над тем, что есть"): each round = search over the real projection → fold-patch →
    rebuild as a wholesale revision (verified; holes repaired or returned honestly). Stops early on
    convergence (ALREADY-COVERED / empty fold). `decompose(depth=N)` is exactly init + (N−1) of these."""
    root = engine.graph.get_task(TaskId(root_id))
    if root is None:
        raise ValueError(f"refine: no decomposition at {root_id!r}")
    llm = llm or _default_llm(model)
    request = root.spec.description
    assignee = str(root.assignee) if root.assignee else "human"
    spec, holes = extract_spec(engine, root_id), []
    for i in range(max(1, rounds)):
        changed, spec, holes = _refine_round(engine, request, root_id, assignee, llm,
                                             progress=progress, label=f"{i + 1}/{rounds}")
        if not changed:
            break
    return DecomposeResult(engine, TaskId(root_id), engine.project(TaskId(root_id)), spec, holes,
                           stats=list(calls_of(llm)))


def decompose(request: str, depth: int = 1, model: str = MODEL_DEFAULT,
              engine: Engine | None = None, root_id: str = ROOT_ID,
              llm=None, fast: bool = False) -> DecomposeResult:
    """request -> (init search↔fold -> CORE graph -> verified/repaired [-> refine × (depth−1)]).
    Sonnet, depth 1. Builds THROUGH the FSM (the single build path); if no engine is given, spins a
    fresh started in-memory one. depth>1 = further refine operations over the BUILT graph state."""
    if engine is None:
        engine = draft_engine()
    return decompose_into(engine, request, root_id=root_id, depth=depth, model=model,
                          llm=llm, fast=fast)


_PART_SCHEMA = {"type": "object", "required": ["add_criteria"], "properties": {"add_criteria": {
    "type": "array", "items": AUDIT_SCHEMA["properties"]["subtasks"]["items"]["properties"]["criteria"]["items"]}}}


def _shaped(c) -> bool:
    """A criterion as the schema writes one: a mapping whose checks are a list of mappings."""
    return isinstance(c, dict) and isinstance(c.get("check") or [], list) and all(
        isinstance(q, dict) for q in c.get("check") or ())


def _pin_by_part(engine, request, rid, assignee, llm, gaps, progress, executor, agree, pins=None):
    """The open obligations closed part by part, at once: each part's own call sees its contract, its siblings and every
    open obligation, and adds criteria with pinned checks for the obligations ITS part builds. One fold over ~250
    obligations closed ~10% a round on haiku (256→230→223→227, c_compiler); part by part, 169→56→28, and the plan read
    24 undecided under the gate's reader where sonnet's own plan read 75 (2026-10-31)."""
    spec = extract_spec(engine, rid)
    if agree:
        agree.takes_up(spec)
    parts = spec.get("subtasks") or []
    sibs = "\n".join(f"- {p['id']}: {p.get('name', '')} — writes {', '.join(p.get('writes') or ()) or '?'}"
                     for p in parts)
    listed = "\n".join(f"- {g.get('obligation', '')}\n  breaks it: {g.get('admits', '')}" for g in gaps)

    def one(p):
        """(part id, the criteria its own call adds for the obligations it builds) — none where the call failed."""
        user = (f"# TASK\n{request}\n\n# THE PARTS OF THE PLAN\n{sibs}\n\n# YOUR PART: {p['id']}\n"
                f"{json.dumps(p, ensure_ascii=False)}\n\n# OBLIGATIONS OF THE GOAL NO PINNED CHECK DECIDES YET\n{listed}\n\n"
                f"Take EVERY obligation above whose behaviour YOUR part builds (the files it writes) and add criteria to "
                f"YOUR part whose pinned checks refuse the breaking result. Prefer integrated programs compared against "
                f"the reference that decide several obligations in one check over one-case probes; test data goes in "
                f"`inputs`. Leave obligations another part builds to that part. Repeat no criterion your part has. "
                f"Emit only `add_criteria` for your part (an empty list if none is yours).") + executor_line(executor)
        try:
            got = (llm.complete_structured(AUDIT_PROMPT, user, _PART_SCHEMA) or {}).get("add_criteria") or []
            # …only criteria shaped as criteria: a part's answer of the wrong shape ended the whole paid authoring
            # (critic: `"add_criteria": "two"`, a bare name, a check given as a string)
            return p["id"], [c for c in got if _shaped(c)] if isinstance(got, list) else []
        except Exception as why:        # …said, not swallowed: a part that added nothing and a part whose call died differ
            say_progress(f"{rid}: pin-by-part · {p['id']}: the call failed ({str(why)[:200]}) — its obligations go to the "
                      f"next repair", progress)
            return p["id"], []
    say_progress(f"{rid}: {len(gaps)} open obligation(s) handed to {len(parts)} part(s) at once", progress)
    added = dict(fan(llm, parts, one, "pin-by-part"))
    upd = []
    for p in parts:
        have = {c.get("name") for c in p.get("criteria") or ()}         # …grown as it is read: a name added twice once
        # …only what the admission would take: one criterion pinning `{inputs}` with no file in them ended the whole
        # authoring at its build after two repairs (Q_cc1, 2026-10-31) — the part's other additions are kept
        new = [c for c in added.get(p["id"], ()) if c.get("name") and c["name"] not in have and not have.add(c["name"])
               and _admitted(c)]
        if new:
            upd.append({**p, "criteria": list(p.get("criteria") or ()) + new})
    if not upd:
        return False, spec, []
    new_spec, ops = fold_merge(spec, {"update_subtasks": upd})
    say_progress(f"{rid}: pin-by-part · {sum(len(u['criteria']) for u in upd) - sum(len(p.get('criteria') or ()) for p in parts if p['id'] in {u['id'] for u in upd})} "
              f"criteria added over {len(upd)} part(s)", progress)
    try:
        _, new_spec, problems = _build_verified(new_spec, request, engine, rid, assignee, llm, progress=progress,
                                                executor=executor, agree=agree, pins=pins)
    except NoPlan as no:
        return False, spec, [str(no)]
    return True, new_spec, problems


def _one_part_is_the_whole(spec: dict) -> dict:
    """A split into one part splits nothing (§3.7, the leaf test): its criteria are the node's own. Kept, a small utility
    ran as a whole over a part of it, each validated apart, its leaf's shorter path missed (wordtop, 31 min, 2026-11-03).
    ONE CONTRACT, THE PART'S: the root restates «as the goal states» what the part decides concretely (audit.md asks
    both), and unioned by name the two stood side by side for the same words — 13 near-duplicates of a small utility's
    plan, each pinned and validated twice (12-09). The part's criteria stand as written; a root criterion gives each pin
    it lacks to ONE of them — the one of its name, else the one quoting its words (`asked`), else the only one whose
    words hold its — and any other stands as written: given to two, its pin ran twice and its own demand had no name.
    Each part criterion stays its own: a failing one names what failed (§7.4)."""
    parts = spec.get("subtasks") or []
    if len(parts) != 1:
        return spec
    own = [dict(c) for c in parts[0].get("criteria") or []]
    words = lambda c: word_normal(c.get("asked")) if str(c.get("asked") or "").strip() else None
    kept = []
    for r in spec.get("root_criteria") or []:
        w = words(r)
        into = next((c for c in own if c.get("name") == r.get("name")), None) or next(
            (c for c in own if w is not None and words(c) == w), None)
        if into is None and len(hit := [c for c in own if None not in (w, words(c)) and w in words(c)]) == 1:
            into = hit[0]
        if into is None:
            kept.append(r)
        else:
            into["check"] = [*(pins := into.get("check") or []), *(p for p in r.get("check") or [] if p not in pins)]
    return {**spec, "root_criteria": own + kept, "subtasks": [], "mappings": [], "deps": [], "accepted_risks": []}


def _close_the_goals_obligations(engine, request, rid, assignee, llm, spec, holes, progress, executor="",
                                 agree: "_Agreement | None" = None, pins: "PinsOnTheBase | None" = None,
                                 words: "WordsToBe | None" = None):
    """Ask the sufficiency question about the ROOT, fold what it names once, and MEASURE the residue.

    Returns (spec, holes, residue) — the obligations still undecided after the repair round, or `()`.
    A bottom from the check names nothing and changes nothing: "the check could not run" is not "the
    goal is covered" (§11.2).

    The first version announced "closing them before the plan is handed over" and then handed over a
    plan with the same seven open, because it never asked again (CLI door, 2026-09-02). A claim about
    a result, made before the result exists, is the thing this whole product refuses; the round is
    worth one extra call precisely so the answer can be a measurement instead.
    """
    task = engine.graph.get_task(rid)
    if task is None:
        return spec, holes, ()
    # THE GOAL IS READ ONCE, WITH THE GATE'S OWN INSTRUMENT, AND THE READING IS THE GATE'S: stored as the node's record,
    # every later reading — the repair's and the gate's first review — re-checks this list rather than mining the
    # unchanged goal again. Re-mined after each repair, every reading named a fresh corner of the same goal, and the
    # gate a third set on top (haiku coreutils / c_compiler, scratchpad/authbench, 2026-10-31). The plan's author read it
    # before writing (`words`): what is left here is to decide it, and to read what was said since.
    if words is not None:
        words.stood_on(engine, task)
    mined = _undecided_obligations(engine, task, llm, stage=Stage.AUTHORING_OBLIGATIONS)
    if mined is None:
        return spec, holes, ()
    record_goal_reading(engine, task, mined)
    # A LEAF HAS NO SPLIT TO SECURE: at an atomic root a requirement no criterion writes is no failure of its validation,
    # read only at contact (§8.3). It is said to the customer and not repaired here: the rounds were ~40% of a small
    # task's plan, before its one executor and its validator had touched it (§9.9, wordtop, 2026-11-03).
    if not engine.graph.get_active_children(rid):
        return spec, holes, tuple(g.get("obligation", "") for g in mined)
    gaps, unentailed = mined, []
    for r in range(SUFFICIENCY_ROUNDS):
        if not gaps and not unentailed:
            break
        say_progress(f"{rid}: {len(gaps)} obligation(s) of the goal no criterion decides, {len(unentailed)} root "
                  f"criteria its children do not entail — repair {r + 1}/{SUFFICIENCY_ROUNDS}", progress)
        listed = "\n".join(f"- {g.get('obligation', '')}\n  a result passing every criterion yet breaking it: "
                           f"{g.get('admits', '')}" for g in gaps) + "".join(
            f"\n- root criterion {v.get('criterion')} is not entailed by the children mapped to it: {v.get('why')}"
            for v in unentailed) + (f"\n{OVER_STRICT}" if unentailed and words is not None else "")
        # …part by part first, each part taking what it builds; what that leaves — obligations no single part builds,
        # root criteria the children do not entail — is the split's seams, and goes to the round that may add a root
        # criterion for the integration and pin it on each child it maps to. Routed to the parts alone, Q_cc2's
        # cross-part residue reached no repair at all (critic over the pin-by-part authoring, 2026-10-31).
        changed, spec, holes = (_pin_by_part(engine, request, str(rid), assignee, llm, gaps, progress, executor, agree,
                                             pins) if gaps and r == 0 and not unentailed else _refine_round(
            engine, request, str(rid), assignee, llm, progress=progress, label=f"sufficiency {r + 1}",
            executor=executor, agree=agree, pins=pins,
            findings=f"# WHAT THE PLAN ADMITS THAT BREAKS THE GOAL\n"
                     f"Each line is a result the plan admits that breaks the goal. Close each with a PINNED CHECK "
                     f"that refuses that result, ON THE CHILD THAT BUILDS THE BEHAVIOUR — a criterion of the root "
                     f"holds only when the children mapped to it carry pins that entail it, so a check added only "
                     f"to the root leaves it undecided by its split. Add a root criterion only for a property no "
                     f"single child can show (a seam, an integration), and then give each child it maps to the pins "
                     f"of its own part. Change nothing else. Do not restate an obligation as prose — a criterion "
                     f"decides only what its pins probe.\n{listed}"))
        if not changed and r > 0:      # …a first part-by-part round that added nothing still hands its gaps on
            break
        if r == SUFFICIENCY_ROUNDS - 2 and checker_at_authoring():
            # …AND THE OTHER HALF OF THE GATE'S QUESTION, before the last repair: whether the children entail the
            # root's criteria. Not stored — the gate's own reading of the plan stays its own.
            c = critique_node(engine, rid, llm)
            if c.semantic_covered is not None:
                unentailed = [v for v in c.criteria_verdicts or () if v.get("verdict") != "sufficient"]
                gaps = list(c.undecided_obligations or ())
                if agree is not None:
                    agree.reviewed(unentailed, gaps, extract_spec(engine, str(rid)))
                say_progress(f"{rid}: the checker reads {len(unentailed)} root criteria unentailed, "
                          f"{len(gaps)} obligation(s) open", progress)
                continue
        unentailed = []
        after = _undecided_obligations(engine, engine.graph.get_task(rid), llm, stage=Stage.AUTHORING_OBLIGATIONS)
        if after is None:   # ⊥: nothing re-checked, so nothing is measured closed
            break
        say_progress(f"{rid}: {len(gaps) - len(after)} of {len(gaps)} closed", progress)
        record_goal_reading(engine, engine.graph.get_task(rid), after)
        gaps = after
    residue = tuple(g.get("obligation", "") for g in gaps)
    if residue:
        say_progress(f"{rid}: still open: {'; '.join(residue)}", progress)
    return spec, holes, residue



def _the_request(existing, request: str, contract_fixed: bool = False) -> str:
    """What an undecomposed node is split by: the request — or, for a node already ISSUED, its own contract
    (description + criteria) with the request as guidance. The split SEMI asks of a held node reached the
    decomposer with only what the holder typed ("split it please"), and the node's contract was re-authored
    from that (critic rounds 11, 12)."""
    if existing is None:
        return request
    crits = "\n".join(f"- {c.name}: {c.description}" for c in existing.spec.criteria)
    own = (existing.spec.description or existing.spec.name or "") + (f"\n\nCriteria:\n{crits}" if crits else "")
    guide = (request or "").strip()
    return own + (f"\n\n# How to split it (the caller)\n{guide}" if guide and guide not in own else "") + (
        _HELD if contract_fixed else "")



def _refuse_what_cannot_be_built(engine: Engine, root_id: str, existing, request: str, plan) -> None:
    """Every target `decompose_into` cannot build, refused before anything is spent."""
    # A SETTLED goal is FROZEN (no revision on a terminal, §12.14) — refining it would only crash on
    # the root's own re-author. ESCALATED is deliberately NOT in this list: it is not settled, it is
    # waiting for its issuer (§12.5), and "change or narrow the criteria" is the second of his
    # three moves — which is exactly what a refine round IS. This sentence used to read "a completed
    # goal is frozen; start a NEW goal (new root) instead", i.e. the door for the issuer's own move
    # told him by name to do the one thing that breaks the graph. It is the literal instruction the
    # measured `c_compiler` run followed, twice.
    if existing is not None and existing.state.name in ("DONE", "ABANDONED"):
        raise ValueError(f"auto_decompose: {root_id!r} is {existing.state.name} — a settled goal is "
                         f"frozen. `reopen(task_id={root_id})` puts it back under its standing contract "
                         f"while nothing has been staked on it and reopens remain (§12.14); a goal "
                         f"that is genuinely different belongs in its own project (`use_project`).")
    # …AND A TARGET THAT CANNOT BE BUILT IS REFUSED BEFORE ANYTHING IS SPENT. A missing `root_id` means
    # "author a new root", and a project has exactly one: the engine refuses the second one at its
    # ASSIGN — but only after the paid search had run (measured in the suite: two SEARCH spawns for a
    # node that did not exist). Likewise an empty request with no node to take the contract from.
    if existing is None:
        _root = root_of(engine.all_tasks())
        if _root is not None:
            raise ValueError(f"auto_decompose: {root_id!r} is not a node of this project, and a new root "
                             f"cannot be authored — the project's root is {str(_root.id)!r}, and a project "
                             f"has exactly one. "
                             + (f"It is {_root.state.name}: `reopen(task_id={_root.id})` puts it back under its "
                                f"contract while reopens remain (§12.14)."
                                if _root.state.name in ("DONE", "ABANDONED") else
                                f"To refine the plan pass root_id={str(_root.id)!r}; to split a child, pass "
                                f"that child's id."))
        if not (request or "").strip():
            raise ValueError(f"auto_decompose: {root_id!r} does not exist and `request` is empty — there "
                             f"is no contract to author it from. Pass the goal as `request`.")
    # …but the goal's own, where its cut is his and he signs the call (`replan_refusal`): the person's corrected plan on
    # it, his way to answer its block
    if (plan is not None and existing is not None and engine.graph.get_active_children(TaskId(root_id))
            and (no := replan_refusal(engine.graph, existing))):
        raise ValueError(f"auto_decompose: {no}")


def _not_stopped(llm, spec: dict) -> dict:
    """`spec` as the init round authored it — or NoPlan where what stops the project refused its calls: with no
    credential the repairer ran two rounds more over an empty fold, each call refused again (s20g1)."""
    if refused_by_limit(calls := calls_of(llm)):
        raise NoPlan("the authoring's calls were refused", list(calls))
    return spec


def decompose_into(engine: Engine, request: str, root_id: str = ROOT_ID, assignee: str = "human",
                   depth: int = 1, model: str = MODEL_DEFAULT, llm=None, progress=None,
                   fast: bool = False, max_iterations: int | None = None,
                   child_assignee: str | None = None, spec: dict | None = None,
                   executor: str = "", author: str | None = None, closed: bool = False,
                   contact: str = "", pins: "PinsOnTheBase | None" = None, review=None,
                   answer=None, go=None, whole: bool = False, cuts: "Cuts | None" = None,
                   goal: "GoalCuts | None" = None, plan: str | None = None,
                   carried: dict | None = None) -> DecomposeResult:
    """Agent-facing: run the init search↔fold on `request`, build the result INTO a LIVE engine THROUGH
    the FSM (signals) under `root_id`, verify + repair until `list_holes` is clean (or return the
    residue honestly) — then apply `depth−1` refine operations over the BUILT graph (each verified;
    the graph only ever holds verified states). Every node is authored by a logged ASSIGN; Dep seams
    are declared edges of the admission that creates them. The entry the MCP/API surface calls. `fast` =
    the measured pace-suffixes (init round only; ~1.5× faster on simple tasks, content quality
    unvalidated). `progress(msg)` mirrors pipeline stages to a transport channel (stderr always written).
    `spec` — a plan already authored (`extract_spec` of another graph) is built as it stands, with no
    search and no authoring call: two executions of ONE plan are then comparable, the plan's own
    price left out of both. `author` — the party authoring the split: a node's contract is re-authored only by its
    issuer, so where the author is not the issuer the split maps onto the contract as issued (`held_contract`).
    `closed` — `spec` is the user's plan handed in whole: built as it stands or refused, never repaired by a model.
    `pins` — the plan's pins run over the base as they are written, those that cannot run repaired (`PinsOnTheBase`).
    The whole authoring — its build, repair rounds, refines and the goal's obligations — is written in a draft over the
    project (`runner.drafting`) and lands ONCE (`build.land`), through the same admission every split meets: `review`
    (engine, node) reads the draft the landing names, `answer` (engine, node, spec) is the decomposer's answer to it —
    the machine's under AUTO; None, the caller's own, the landing's refusal his to lift. `go`(spec) runs the plan's new
    checks over the base before it lands — raising refuses the go. `whole`: `review` is the landing's whole reading, no
    reading of its root taken — his go's admission of a plan its issuer gave whole, or the review its file carries.
    `cuts` — told what the repairs took out of the parts' descriptions; `goal`, the record of the goal's criteria a plan file
    carries (`GoalCuts`); `plan`, the path of that file, and `carried`, what the go on
    it carried, kept with a landing that is held or refused. A plan whose kept criterion
    no admission takes is not built: `Unadmitted` carries it whole."""
    t0 = time.time()
    llm = llm or _default_llm(model)
    given, goal = spec, goal or GoalCuts()
    with drafting(engine) as draft:
        rid, spec, holes, note, _residue, held, clauses = _authored(draft, request, root_id, assignee, depth, llm,
                                                                    progress, fast, max_iterations, child_assignee,
                                                                    given, executor, author, closed, contact, pins, cuts, goal)
        # …with what the authoring read of its criteria's clauses: the review asks that question again, of the same texts
        reading = {**got, "clauses_read": clauses} if (got := draft.get_critique(TaskId(str(rid)))) else got
    go_on = plan or f"a request ({digest([request, spec])})"
    act, keep = authoring(engine, request, rid, assignee=assignee, max_iterations=max_iterations,
                          child_assignee=child_assignee, contract_fixed=held, closed=closed and given is not None, plan=plan,
                          carried=carried, go_on=go_on)
    if go is not None:
        try:
            go(spec)
        except ValueError as no:
            keep(spec, str(no))         # …written, and paid for: refused, it is kept, its checks run again as it lands
            raise
        if at := engine.waits_on_the_held(rid, go_on, [under(rid, str(c["id"])) for c in spec.get("subtasks") or ()]):
            keep(spec, WAITS)
            raise DraftUnreviewed(WAITS, "", str(rid), at)
    land(engine, rid, act,
         review if whole else      # …a plan file's go: its admission, or its file's review (`tools_llm._the_landings_readers`)
         _the_root_read_once(review or (lambda e, n, read=None: critique_review(e, TaskId(n), llm=llm, read=read)), reading, llm),
         answer, spec, keep)
    keep_the_authorings_reading(engine, TaskId(str(rid)), reading)
    calls = list(calls_of(llm))
    total_out = sum((c.get("output_tokens") or 0) for c in calls if isinstance(c, dict))
    say_progress(f"total: {time.time() - t0:.0f}s wall · {total_out / 1000:.1f}k tokens · "
              f"{len(calls)} LLM calls", progress)
    return DecomposeResult(engine, rid, engine.project(rid), spec, holes, stats=calls, note=note,
                           undecided_obligations=tuple(_residue), goal_cuts={} if held or closed else goal.told_of(spec))


def _the_root_read_once(review, reading: "dict | None", llm):
    """`review` for the landing of an authoring — save a root it creates, whose goal the authoring already read in the
    draft (`_close_the_goals_obligations`): that reading is taken where it stands (`runner.the_authorings_reading`),
    beside the split's where it is posed with one."""
    def read(engine: Engine, node: str) -> None:
        """The draft the landing names, read."""
        kind, _, act, _ = engine.draft(TaskId(node))
        goal = the_authorings_reading(reading) if kind == ROOT_DRAFT and (reading or {}).get("goal_read") else None
        if goal and act.get("split"):
            review(engine, node, read_with_its_split(goal))
        elif goal:
            review_draft(engine, TaskId(node), llm, read=goal)
        else:
            review(engine, node)
    return read


def _lacked_by(pins: "PinsOnTheBase | None"):
    """Which of some programs the place `pins` are read in has not (`observe.lacks`); with no place to ask, none is known."""
    return lambda programs: lacks(pins.ex, programs) if pins is not None and pins.ex is not None else []


def _authored(engine, request, root_id, assignee, depth, llm, progress, fast, max_iterations, child_assignee, spec,
              executor, author, closed, contact, pins, cuts, goal) -> tuple:
    """The authoring of `decompose_into`, written in the draft `engine`: (root id, spec, holes, note, residue, whether
    the split's author holds the contract as issued, what it read of its criteria's clauses)."""
    depth = max(1, depth)
    # ONE verb, dispatched by the state (the monada): an undecomposed target → init round + build
    # + (depth−1) refines; an ALREADY-decomposed target → depth refine rounds over what exists (its
    # own contract is the request — re-authoring the goal itself is the revise verb, not decompose).
    existing = engine.graph.get_task(TaskId(root_id))
    note = None
    _refuse_what_cannot_be_built(engine, root_id, existing, request, spec)
    held = existing is not None and author is not None and not signs_as(engine.graph.issuer_of(existing.id), author)
    given, words = spec, None
    contract = _the_request(existing, request, held)    # the contract before this authoring: what its criteria are checked against
    agree = _Agreement(llm, engine, root_id, contract, given is None, held, cuts=cuts, goal=goal)
    if given is None and existing is not None and engine.graph.get_active_children(TaskId(root_id)):
        say_progress(f"{root_id} is already decomposed → {depth} refine round(s) over the existing graph",
                  progress)
        req = existing.spec.description or request
        if request and request.strip() and request.strip() != (existing.spec.description or "").strip():
            # NEVER swallow caller intent silently: refine works over the node's OWN contract; a new
            # goal/requirement is the REVISE verb (re-ASSIGN with the new contract), then refine.
            note = (f"NOTE: `{root_id}` is already decomposed — refine ran over the node's OWN contract; "
                    f"your `request` text was NOT applied. To change the goal itself: revise the node "
                    f"(new description/criteria), then auto_decompose again.")
            say_progress(note, progress)
        spec, holes, rid = extract_spec(engine, root_id), [], TaskId(root_id)
        for i in range(depth):
            changed, spec, holes = _refine_round(engine, req, root_id, assignee, llm, progress=progress,
                                                 label=f"{i + 1}/{depth}", executor=executor, contract_fixed=held,
                                                 agree=agree, pins=pins)
            if not changed or engine.authorings.superseded(root_id):
                break
    else:
        # the combined text is what the DECOMPOSER reads; the goal text a build keeps is the caller's (critic round 13)
        words = WordsToBe(engine, root_id, request, llm, _lacked_by(pins)) if existing is None and given is None else None
        authored = given if given is not None else _not_stopped(llm, decompose_spec(
            contract, llm=llm, progress=progress, fast=fast, label=f"1/{depth}", executor=executor, ground=contact,
            new_goal=existing is None, words=words))
        agree.starts = words.starts() if words else []
        whole = authored if given is not None else _one_part_is_the_whole(authored)
        rid, spec, holes = _build_verified(whole if given is not None else with_deferrals(whole), request, engine,
                                           root_id, assignee, llm, progress=progress, max_iterations=max_iterations,
                                           child_assignee=child_assignee, executor=executor, contract_fixed=held,
                                           agree=agree, closed=closed and given is not None,
                                           folded=whole is not authored, pins=pins)
        for i in range(1, depth if given is None else 1):
            changed, spec, holes = _refine_round(engine, request, root_id, assignee, llm, progress=progress,
                                                 label=f"{i + 1}/{depth}", executor=executor, contract_fixed=held,
                                                 agree=agree, pins=pins)
            if not changed or engine.authorings.superseded(root_id):
                break
    # THE QUESTION THE GATE WILL ASK, ASKED BY WHOEVER WRITES THE ANSWER. The sufficiency check —
    # "what does this goal require that no criterion of this node decides" (FM-1.f) — ran only at
    # review time, so the verb that AUTHORS the criteria never heard it: two testers watched
    # `auto_decompose` produce a root whose own gate then named five to twelve undecided obligations
    # a minute later, and paid two full review rounds to repair what the previous call had just
    # written (2026-09-02, both agent doors). It is the same question either way; asking it here
    # costs one call and the repair rides on the fold that already exists. ONCE, never in a loop —
    # the loop is what cost twenty-six rounds and $19.44 on the E3 arm before it was bounded.
    _residue: tuple = ()
    if sufficiency_at_authoring() and given is None and not held:
        spec, holes, _residue = _close_the_goals_obligations(engine, request, rid, assignee, llm,
                                                             spec, holes, progress, executor, agree, pins, words)
        if _residue:
            # …AND THE CALLER LEARNS IT HERE, not one paid review round later. The gate will name
            # these again; what it must not do is name them for the first time.
            note = ((note + " ") if note else "") + (
                f"NOTE: {len(_residue)} obligation(s) of this goal are still decided by no criterion "
                f"after the repair round — the Level-2 review will name them again: "
                + "; ".join(_residue))
    # …AND WHAT THE AGREEMENT FOUND OUTLIVES THE ROUND THAT FOUND IT: each later round returns its own holes, and a
    # criterion its checks deny — or one the TASK demands both ways (§9.7) — would otherwise end the authoring unsaid
    agree.forget_gone(spec)
    holes = list(holes) + [r for r in agree.residue() if r not in holes]
    return rid, extract_spec(engine, str(rid)), holes, note, _residue, held, agree.clauses


__all__ = ["authoring", "land", "decompose", "decompose_into", "decompose_spec", "refine",
           "extract_spec", "build_graph_live", "DecomposeResult"]
