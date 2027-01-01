"""The LLM half of the action surface — the verbs that SPAWN model runs.

Split from `gfso.tools` (the structural half, L1: core+engine only) so the structural surface
carries zero LLM/adapter dependencies — this module is L2 and pulls decompose/critic/runtime
freely. Same contract as tools.py: pure functions `(engine, *args) -> JSON-able dict`.

`TOOLS` here is the COMPLETE transport registry (structural ∪ LLM) — the binding layers
(MCP / CLI / HTTP) generate their surfaces from THIS dict; `gfso.tools.TOOLS` stays the
structural subset.
"""
from __future__ import annotations

import functools
import hashlib
import inspect
import json
import logging
import os
import re
import threading
import time
import contextvars
from concurrent.futures import Future, wait as _settled_within
from contextlib import nullcontext, suppress
from pathlib import Path
from dataclasses import asdict
from typing import Optional, Union

from gfso import canon as _canon, past, store
from gfso.llm import llm_factory
from gfso.executions import (before_consent, container_at, container_of, execution_at, execution_of, held_here, home_at, in_a_turn,
                             performed_in, refuses, said_of_home, turn, turns_execution, two_machines)
from gfso.workspaces import carried_over, choose_hands, no_repository, unvalidatable, record_repository, validator_workdir
from gfso.roster import default_agents, publish_the_workforce, staffed
from gfso.adapters import worktrees as W
from gfso.adapters.execution import IMPORTED, ContainerExecution
from gfso.adapters.hostrepo import committed, left_out
from gfso.core.types import (HOST, TERMINAL_STATES, VOLUME, AgentId, PlaceUnavailable, Signal, State, TaskId, Stage,
                             Verdict, consents_in, passed)
from gfso.places import cheap_to_ask
from gfso.critic import critique as _critic_critique, runner as _critic_runner
import gfso.decompose as _decompose
from gfso.adapters.execution import network_of, node_key
from gfso.decompose import GoalCuts, NoPlan, Unadmitted, decompose_into, artifact as _artifact, planning as _planning, kept as _kept
from gfso.decompose.goal_cuts import CUTS as GOAL_CUTS, KEPT as GOAL_KEPT, NOT_READ, goal_told
from gfso.engine import unread
from gfso.engine.acts import Act
from gfso.decompose.build import build_graph_live, fits_whole
from gfso.decompose.his_command import told as command_told
from gfso.core.graph.review import (DOCUMENTS_NAMED, NO_VERDICT, UNDECIDED, asked_again, at_contact, finding_keys,
                                    finding_reasons, obliges, open_findings, undecided_count, undecided_key,
                                    undecided_line, undecided_named)
from gfso.core.protocol.procedure import DERIVED_EXITS_0, probes_from
from gfso.engine.drafts import given_on, named
from gfso.engine.events import emit_cb
from gfso.engine.moves import (CHECKS, DOOR_KEYS, READS, SIGNERS, door_holder, door_role, register_lift, role_holder, signer_arg,
                               signer_due)
from gfso.engine.validation import (JOINED_AFTER_START, depth_of, heard_on, is_auto_root, l2_gate_on, replan_refusal,
                                   in_chat_names)
from gfso.core.graph.metrics import DIAGNOSTIC_MEANS
from gfso.core.graph.model import (MAX_ITERATIONS_CEILING, hands_at, consent_in_force, signs_as, bounds_refusal, project_deadline_s, project_now,
                                   time_holds, witnessed_count)
from gfso.adapters.llm.stats import stat_line, refused_by_limit, what_stopped
from gfso.engine import PERSONS_WORDS, SAID_BESIDE, DraftUnreviewed, Engine
from gfso.derivations import deriving_at
from gfso.packets import serves_said
from gfso.engine.admission import ROOT_DRAFT as _ROOT, SPLIT_DRAFT as _SPLIT, VERSION_DRAFT as _VERSION
from gfso.engine.validation import Unread
from gfso.critic.types import NodeCritique
from gfso import issuer as _issuer
from gfso import signin, tools as _tools
from gfso.serverctl import open_the_page
from gfso.config import CALLER, agent_id as _config_agent_id, caller_id, client_kind, how_it_is_waited, refuse_unsigned, reserved_refusal
from gfso.config import WRITTEN_IN_THE_CALL as _config_written_in_the_call, FOR_THE_PERSON, PERSONS_NAMES, PERSON, SYSTEM
from gfso.engine.frontier import OBSERVE, beneath, listed, plain
from gfso.engine.run_sum import PIPELINE_READ, run_sum
from gfso.adapters.llm.structured import parse_structured, schema_instruction
from gfso import config as _config_module
from gfso.config import (DEFAULT_EXECUTION, DEFAULT_PROJECT, ROOT_ID, MODEL_DEFAULT, executions,
                         WAIT_MAX_SECONDS, WAIT_POLL_SECONDS,
                         ANSWER_WITHIN_SECONDS)
from gfso.inflight import flight, in_flight
from gfso.calls import timed
from gfso.validate import validate_result
from gfso.tools import answering
from gfso.in_chat import (IN_WORK, RED_ON_THE_BASE, at_a_chats_place, back_to_their_branch, onto_the_work, switches_branches, where_a_chats_work_stands,
                          work_branch)

log = logging.getLogger(__name__)


def _listed_open(task_id: str, keys: list, rec=None):
    """A review's open findings as the frontier says a list (`listed`): the agents' door counts it, `get_review` lists —
    each one its owner had answered said with why it is asked again (`asked_again`, of the review `rec`)."""
    why = asked_again(rec, keys)
    return listed(", ".join(why.get(k, k) for k in keys), keys, f"get_review(task_id={task_id})")


def _how_many_are_open(gate_passed: bool, open_findings, a_model_ran: bool) -> dict:
    """ONE NUMBER FOR "HOW MANY ARE OPEN", and ⊥ wherever it was not measured.

    The findings live in three fields — per-criterion verdicts, conflicts, undecided obligations —
    and a round could read `undecided: 0` while the gate was still shut on the other two, so a
    caller's own summary genuinely missed them (agent door, 2026-08-21). The gate's own list is the
    count. Both ways it can be UNMEASURED carry a reason instead of a zero, because a number that
    cannot tell "none" from "not measured" must not be a number: the Syntactic level gating the
    checker out, and the checker being admitted and answering nothing.
    """
    if not gate_passed:
        return {"open_count": None,
                "open_count_note": ("not measured: the Level-2 checker did not run, because the "
                                    "Syntactic level (§9.5) is not clean — `list_holes` names "
                                    "those, and they are what to fix first.")}
    if open_findings is None:
        return {"open_count": None, "open_count_note": _nothing_was_validated(a_model_ran)}
    return {"open_count": len(open_findings)}


def _nothing_was_validated(a_model_ran: bool) -> str:
    """Why the open-finding count is ⊥ when the checker was ADMITTED and still said nothing.

    The branch beside this one already knows the lesson — a number that cannot tell "none" from "not
    measured" must not be a number — and it covers only the case where the Syntactic level gated the
    checker out. The other case is the one a fresh install lives in: the structure is clean, the
    checker runs, and no readable verdict comes back because no model is available at all. Probed
    2026-09-05 with the Claude CLI off the PATH: `gate_passed: true`, `open_count: 0`,
    `execution_admitted: false`, and the engine's own refusal then said "run review_decomposition
    first" — the verb that had just answered. Zero findings, execution refused, and the cure is the
    thing you did: a loop with no exit named, for everyone without the CLI.
    """
    return ("not measured: the checker was admitted and returned no readable verdict"
            + (" — it made NO model call, so most likely no provider is available (the Claude CLI on PATH, "
               "a credential set by `gfso credential claude`)" if not a_model_ran else "")
            + ". No verdict is never read as clean (§9.5 fail-closed), so execution stays shut. Run this "
              "again — a reply that could not be read may not recur. If every run comes back like this, two "
              "supported ways on: make a checker available and run this again, or take the canon's "
              "EXPLORE branch — `set_mode(l2_gate=false)` for this project (`GFSO_L2_GATE=0` for the "
              "server), where the plan's causal check is "
              "bought with contact instead of with the checker (§9.9). The second is a deployment "
              "decision, not a workaround: it is what a system with no checker honestly is.")


def _delta_since_the_last_review(out: dict, prev_open, prev_ts) -> None:
    """What changed since the last check of the SAME plan — and the SAME KEYS every time.

    The checker is an approximation (§9.9) and may legitimately differ between runs: on a plan whose
    criteria were byte-identical, one finding vanished and another appeared. A reader who sees which
    findings are NEW can tell a plan that is converging from one that is being re-read.

    Its own owner because the answer's shape is its own contract: `delta_note` was present on a
    node's first review and ABSENT on the second, replaced by `compared_with`, and a client reading
    it raised KeyError on its second call (HTTP door, wave 27, 2026-09-06). Every branch below sets
    all four keys.
    """
    # …compared only when THIS round measured: a round that reached no verdict reported every earlier
    # finding "closed" beside `execution_admitted: false` (critic round 12)
    if prev_open is not None and out.get("open_count") is not None:
        out["new_since_last_review"] = [f for f in out["open_findings"] if f not in prev_open]
        out["closed_since_last_review"] = [f for f in prev_open if f not in out["open_findings"]]
        # …AND WHICH CHECK IT IS COMPARED WITH. A round that fails Level-0 records no findings, so a
        # later round measured its closures against a round that had measured nothing — eight
        # genuinely closed findings reported as zero closed (measured on the human door 2026-08-22).
        out["compared_with"] = prev_ts or "the previous review"
        out["delta_note"] = (f"compared with the review of {out['compared_with']}: "
                             f"{len(out['new_since_last_review'])} new, "
                             f"{len(out['closed_since_last_review'])} closed.")
        return
    out["new_since_last_review"] = None
    out["closed_since_last_review"] = None
    out["compared_with"] = None
    out["delta_note"] = ("no earlier review to compare with — this is the first on this node."
                         if prev_open is None else
                         "not compared: the checker did not run this round (see `open_count_note`), "
                         "so nothing here is new or closed.")


def review_decomposition(engine: Engine, task_id: str, model: Optional[str] = None, draft: bool = False) -> dict:
    """Validate a node's decomposition: the STRUCTURAL gate (L0/L1: coverage, DAG, glue, non-redundancy —
    fails ⇒ fix those first) + the L2 CHECKER (canon §9.1 Level 2): one zero-tool call checking, per
    parent criterion, whether the mapped children's criteria — taken as real-world facts — CAUSALLY
    guarantee it (sufficient / insufficient-with-named-gap / uncertain), plus semantic FM-2 conflicts
    the formal CHECK-8 can't see. ADVISORY: never auto-fixes — fix via the FSM verbs or consciously
    declare ACCEPTED_RISKS. The hole-hunt («what's missing from the space») is NOT this verb — that is the
    DECOMPOSER's question: run auto_decompose (refine). Use this on externally-authored or hand-edited
    graphs; the UI's «AI review» button is this verb. Answers at once: a check running past a few seconds goes on in
    the server, its verdict read by `get_review(task_id=task_id)` once it lands.

    It reads the node as it stands, whatever act is held on it for its review; `draft=true` reads that act as it is kept
    — its own review, the one its landing waits on —, as the landing of the act sent again does."""
    with engine.drafts.read(task_id, draft):
        return _reviewed(engine, task_id, model)


def _reviewed(engine: Engine, task_id: str, model: Optional[str], read=None) -> dict:
    """The review `review_decomposition` runs, of what is read here (`Drafts.read`) — as `read` reads it, where given."""
    with turn(engine):
        return _read_by_a_checker(engine, task_id, model, read)


def _read_by_a_checker(engine: Engine, task_id: str, model: Optional[str], read) -> dict:
    """`_reviewed`, inside its turn."""
    _cb = emit_cb(engine, "review")
    # ONE CHECK PER VERSION OF THE PLAN. The verb spends a model run, and nothing stopped a second
    # caller (or the frontier's own directive) from starting another over the same unchanged plan —
    # which `validate_result` has refused to do for a while (measured on the human door 2026-08-22).
    _slot = engine.claims.begin_review(TaskId(task_id))
    if _slot is None:
        return {"task_id": task_id, "inflight": True, "verdict": None,
                "note": "a Level-2 check is already running over this version of the plan — "
                        "duplicate spawn suppressed; its verdict lands by itself (`get_review` "
                        "reads it when it does). If nothing lands, the plan has changed under it "
                        "or its runner died: `revise` moves the node to a new version and the "
                        "check can be asked again."}
    llm, _prev_open, _prev_ts = None, None, None
    try:
        llm = llm_factory(model or engine.system_model(), execution=turns_execution(engine))
        llm.on_tick = _cb
        llm.stage_hint = f"{task_id} L2-checker"
        _cb(f"{task_id}: L2 checker (causal entailment per parent criterion)…")
        # What stood open BEFORE this run, so the reply can say which findings are new (see below).
        # From the STORED review, not the gate's current view: the gate answers None the moment an
        # edit stales the verdict — which is exactly the situation in which someone re-runs the
        # check — so the delta went blank in the rounds that changed something. Measured on the
        # human door 2026-08-22, on the round where the checker CONTRADICTED two earlier ones:
        # "the round that actually regressed is the round where the delta reporting switched off".
        _prev_open = engine.stored_review_findings(TaskId(task_id))
        _prev_ts = (engine.get_critique(TaskId(task_id)) or {}).get("ts")
        out = asdict(_critic_runner.review_decomposition(engine, TaskId(task_id), llm=llm, read=read))
    except Exception as e:                      # noqa: BLE001 — no checker could be had for an act that waits on it
        if llm is not None or engine.drafts.pick(TaskId(task_id)) is None:
            raise
        out = asdict(_critic_runner.not_had(engine, TaskId(task_id), f"{type(e).__name__}: {e}"))
    finally:
        # EVERYTHING AFTER THE CLAIM, not only the model call. Four statements used to sit between
        # `begin_review` and this `try` — building the provider, arming the tick callback, and two
        # storage reads. `llm_factory` raises on an ordinary misconfiguration, and the claim then
        # leaked with no model ever having run: no kill, no hang, no thread teardown needed.
        engine.claims.end_review(_slot)
        if llm is not None:   # what the check cost, on the record — a raise after the model ran loses none of it
            engine.record_llm_usage(Stage.L2_CHECK_PLAN, llm, TaskId(task_id))
    calls = list(llm.calls) if llm is not None else []
    out["stats"] = calls
    # …AND HOW TO READ IT AGAIN FOR FREE. This verb SPENDS a model run every call, and it is also
    # the only place the review is rendered — so a reader whose first answer scrolled past re-ran it
    # to see the tail, at $0.16 and 65 seconds for a record that had not changed (measured on the
    # agent door 2026-08-22). `get_review` reads the stored one and costs nothing; it was never
    # mentioned where the money is spent.
    out["reread_free"] = (f"this ran the checker ({len(calls)} model call(s)) — `get_review("
                          f"task_id={task_id})` reads the SAME record again for free; re-run this verb "
                          f"only after the plan changed.")
    # WHAT IT MEANS FOR EXECUTION, said in the reply. `gate_passed` is about Level 0/1 only, and a
    # reader took `gate_passed: true` for "the plan is good" while the checker was saying a criterion
    # is not carried (measured 2026-08-20). The question anyone actually has is whether the children
    # may start, so the answer carries it.
    _open = engine.open_l2_findings(TaskId(task_id))
    out["execution_admitted"] = engine.execution_admitted(TaskId(task_id))
    # ... and what the OTHER flag is about, beside it. `gate_passed: true` next to
    # `execution_admitted: false` reads as a contradiction unless you already know the first names a
    # PRE-condition (the structure was clean enough to run the checker) rather than a verdict on the
    # plan (measured on the human door 2026-08-21 — only `what_this_means` saved the reading).
    out["gate_passed_means"] = (
        "Level 0/1 only: the structure was clean enough for the Level-2 checker to run. It is not a "
        "verdict on the plan — that is `execution_admitted`, and the two disagree whenever the "
        "checker ran and returned findings.")
    # ONE NUMBER FOR "HOW MANY ARE OPEN". The findings live in three fields — per-criterion verdicts,
    # conflicts, undecided obligations — and a round could read `undecided: 0` while the gate was
    # still shut on the other two, so a caller's own summary genuinely missed them (measured on the
    # agent door 2026-08-21). The gate's own list is the count.
    out["open_findings"] = _open if _open is not None else []
    # …AND "NOT MEASURED" IS NOT "NOTHING OPEN". When the Syntactic level fails, the Level-2 checker
    # is gated out and names nothing — and the count then read `open_count: 0` beside six hard L0
    # failures, which a reader glancing at it takes for a clean plan (measured on the human door
    # 2026-08-22). A number that cannot distinguish "none" from "unmeasured" must not be a number.
    out.update(_how_many_are_open(bool(out.get("gate_passed")), _open, bool(calls)))
    _delta_since_the_last_review(out, _prev_open, _prev_ts)
    out["what_this_means"] = (
        "the children may start" if out["execution_admitted"] else
        "the children may NOT start yet: Level-0 checks are open (`list_holes`), so the Level-2 review could not run "
        "— repair the plan, then review it" if engine.split_holes(TaskId(task_id)) else
        "the children may NOT start yet: no CURRENT Level-2 verdict covers this decomposition"
        if _open is None else
        plain("the children may NOT start yet: the Level-2 review left findings open — ")
        + _listed_open(task_id, _open, engine.get_critique(TaskId(task_id)))
        + " (fix the plan AND re-run this review — a fix discharges "
                              "none by itself — or `dispute_finding` in writing)")
    if engine.drafts.pick(TaskId(task_id)) is not None:          # …the review was of an act held for it
        read = engine.drafts_review(task_id)
        out["draft"], out["cause"] = True, read.get("cause")
        out["execution_admitted"] = _open == []
        out["what_this_means"] = plain("this reviewed the act as it is kept: ") + (
            f"every finding is answered — the same call, or `auto_decompose(root_id='{task_id}', land=true)`, makes it"
            if _open == [] else
            f"its review could not be had ({read.get('cause')}) — no verdict. " + engine.lift_of(task_id) if _open is None else
            plain("open: ") + _listed_open(task_id, _open, read) + ". " + engine.lift_of(task_id))
    # …AND HAND BACK THE KEYS IT JUST TOLD THEM TO COPY. `dispute_finding`'s own help says the review
    # returns the exact open strings under `dispute_keys`, and this verb answered `null` for it while
    # naming those same strings in the sentence above (MCP door, 2026-09-02). The reader was told to
    # copy one from a field that was empty, with the values sitting in prose a line away.
    if _open:
        out["dispute_keys"] = list(_open)
    # …and each answered one back, with why it is asked again
    out |= {"answers_lapsed": list(w.values())} if (w := asked_again(
        engine.drafts_review(task_id) if out.get("draft") else engine.get_critique(TaskId(task_id)), _open)) else {}
    # WHAT THE LINE SAYS MUST MATCH WHAT THE GATE DID. "advisory" was written when the checker only
    # advised; it now GATES, and a reader took "gaps/conflicts returned (advisory)" for something
    # they could ignore while the same call was answering `execution_admitted: false` (measured on
    # the human door 2026-08-22: "I nearly stopped re-running the review"). And the stats belong to
    # the whole check — the sub-call's line under-reported one review by thirty times.
    verdict = ("gate FAILED — fix L0/L1 first" if not out.get("gate_passed")
               else "no gaps found — execution ADMITTED" if out.get("execution_admitted")
               else f"{out.get('open_count', 0)} finding(s) OPEN — children may NOT start"
               if out.get("semantic_covered") is not None
               else "no checker verdict")
    # …and do not announce a checker that did not run: "gate FAILED — fix L0/L1 first · checker
    # done" was printed for a round in which the checker never spoke (measured 2026-08-22).
    _cb(f"{task_id}: {verdict}" + (f" · checker {stat_line(llm, since=0)}" if out.get("gate_passed") and llm is not None
                                   else " · the Level-2 checker did not run"))
    return out


def critique(engine: Engine, task_id: str, angle: str = "", agent: Optional[str] = None) -> dict:
    """A critic over your node before you deliver it (§17.4: OFFERED, EXECUTING, REWORKING — «help understand the spec;
    suggest a CHALLENGE»). It reads the node off the graph — the goals above it to the root, the person's recorded
    words, its criteria with their pins, its register, its Dep producers and split; never your report —, opens and runs
    the work read-only in a copy of its tree (its place's HEAD while at work, the delivered commit from VALIDATING on),
    from `angle` if given, and answers findings, each with its channel: `challenge` (CHALLENGE, its reason drafted), `block` (BLOCK naming the
    producer), `not-holding` (rework before DELIVER), `split` (re-admit your split), `none`. A finding is a suspicion:
    confirmed, it is YOUR move by that channel. Every run is on the node's record (`get_task` → `critiques`). It moves
    nothing, signs nothing and is no check: it does not stand for `validate_result`."""
    if engine.graph.get_task(TaskId(task_id)) is None:
        return {"error": f"unknown task {task_id} — `get_graph` names this graph's tops"}
    with turn(engine):          # …handed every check in full, with a shell: its model and the copy it reads, both where a turn runs
        llm = llm_factory(engine.system_model(), execution=turns_execution(engine))
        llm.stage_hint = f"{task_id} critique"
        try:
            run = _critic_critique.critique(engine, TaskId(task_id), llm, angle=angle, by=agent or caller_id())
        finally:
            engine.record_llm_usage(Stage.CRITIQUE, llm, TaskId(task_id))
    return {"task_id": task_id, **run,
            "say": "each finding is a suspicion until you check it; confirmed, it goes by its channel as your own move. "
                   f"This run is on {task_id}'s record (`get_task` → `critiques`)"}


_DOC_MAX = 256_000   # bytes of one named document carried into the goal's contract


def _named_documents(engine: Engine, request: str) -> str:
    """The documents `request` names, written out under it (`_documents_named`, `_under_the_goal`)."""
    return _under_the_goal(_documents_named(engine, request))


def _under_the_goal(docs: list) -> str:
    """`docs` ({path, text}) as the goal's contract carries them, under the request."""
    return (f"{DOCUMENTS_NAMED}, as they stood in the work's place when the goal was set\n\n"
            + "\n\n".join(f"## {d['path']}\n\n{d['text']}" for d in docs)) if docs else ""


def _act_s_execution(engine: Engine):
    """Where a step with no model in it runs for the act it serves: a turn's place inside one, else the project's home."""
    return turns_execution(engine) if in_a_turn() else execution_of(engine)


def _documents_named(engine: Engine, request: str) -> list:
    """The files a new goal's request names that stand in the place its work will be done — the workdirs of
    this project's registered roles — written out under the request, so the goal's contract carries them.

    The plan author, its auditors and the root's reviewer are zero-tool completions: a request saying
    "implement what prompt.md specifies" reached them as its one-paragraph summary, and the plan's criteria
    contradicted the 12 KB statement the root's executor then read in its workdir (spreadsheet_engine, AUTO
    haiku, 2026-10-10 — EVIDENCE_LOG §13.38). Whoever reads the contract now reads what the executor reads: in the
    user's chat the tree as it stands; elsewhere what the new root imports, the user's committed HEAD (`committed`) — read
    from the live tree, a project in a container carried an uncommitted edit and an untracked `.env` to the provider (critic,
    ran); read from its volume, a second goal's contract quoted what the earlier root's executors left there (critic)."""
    ex = _act_s_execution(engine)
    bases, files = _work_places(engine, ex), ex.files
    read = ((lambda b, p: files.read_bytes(str(p), _DOC_MAX + 1) if files.exists(str(p)) and not files.is_dir(str(p)) else None)
            if files is HOST else (lambda b, p: committed(b, p.relative_to(b).as_posix())))
    seen, parts = set(), []
    for tok in re.findall(r"[^\s`'\"(),;<>\[\]]+", request or ""):
        tok = tok.rstrip(".:")
        # a word of prose is no file name; a path to a file that stands is one, `Makefile` included
        # …a share named here, by the request or by the reader's answer, is asked about from this host: not asked
        if "://" in tok or not cheap_to_ask(tok) or not (Path(tok).suffix or Path(tok).is_absolute()):
            continue
        # the first base the name stands in is the one it names; a name met again is the same document
        for b in bases:
            p = Path(os.path.normpath(Path(tok) if Path(tok).is_absolute() else b / tok))
            if not p.is_relative_to(b) or (raw := read(b, p)) is None:
                continue
            if p not in seen and len(raw) <= _DOC_MAX and b"\0" not in raw:
                parts.append({"path": p.relative_to(b).as_posix(), "text": raw.decode("utf-8", errors="replace")})
            seen.add(p)
            break
    return parts


def _work_places(engine: Engine, ex) -> list:
    """The directories this project's registered roles work in — this project's own only: an unscoped or another
    project's role stands in someone else's place. Where the work runs apart, its one base (`ex.base`), the one imported:
    another role's workdir, a typo or a role left from a name reused, gave the contract a repository never imported (critic, ran)."""
    if ex.files is not HOST:
        return [Path(os.path.normpath(ex.base))]
    return sorted({Path(os.path.normpath(w)) for c in staffed().list().values()
                   if (c or {}).get("kind") in ("llm-executor", "llm-validator")
                   and c.get("project") and c.get("project") == engine.project_name
                   and (w := c.get("workdir")) and cheap_to_ask(w) and Path(w).is_dir()})


_PLACE_SCHEMA = {"type": "object", "required": ["files"],
                 "properties": {"files": {"type": "array", "items": {"type": "string"}}}}
_PLACE_SYSTEM = ("You read the place where a goal's work will be done, before its plan is written. Name the files whose "
                 "text defines the work the request asks for: its statement or specification, the interface the "
                 "delivery must meet (how it is built and invoked, what it reads and what it prints), the stubs and "
                 "build files it starts from. Read them to decide; write nothing. Return their paths relative to "
                 "the place named in the request.")


def _work_place_documents(engine: Engine, request: str, model: str) -> str:
    """The files of the work's place that define the work, as a read-only run in each place names them — their names
    only; `_named_documents` carries their text verbatim. The plan's author is a zero-tool completion: given a
    customer's summary that named no file, it never saw the binary, its input or its output, wrote probes against an
    interface that does not exist and, out of budget, `echo` in their place (AUTO haiku 4.5 sql_database,
    GB_sql_database_tmu9cb784, 0.09 held-out). Criteria take their content from contact with the work (d6, §4.1)."""
    named: list = []
    ex = turns_execution(engine)
    # …not over a base no session of its project may run in: a volume of a base with no git, from before such bases
    # were refused, gave the reader its `.env` and ignored files, and the reader gave them to the provider (critic)
    if ex.files is not HOST and (why := ex.agents_refused()):
        engine.emit_info("plan", f"the work's place is not read for the plan: {why}")
        return ""
    for base in _work_places(engine, ex):
        llm = llm_factory(model, execution=ex)
        llm.stage_hint = f"root place-reader({engine.project_name})"   # named like every role's trace, so it is read
        try:
            # …from a temp of its own where the places stand apart, reading the base read-only: in the base it shared the
            # model client's state of the root's executor, and read the conversations that state holds
            if ex.files.holds(str(base)):
                ex.files.mkdir(here := os.path.join(ex.temp_root(), "plan-reader"))
            else:
                here = str(base)
            text = llm.run_agent(_PLACE_SYSTEM, f"The work's place: {base.as_posix()}\n\n" + (request or "")
                                 + schema_instruction(_PLACE_SCHEMA),
                                 allowed_tools=("Read", "Glob", "Grep"), cwd=here, timeout=600, max_turns=30)
        except Exception:                                   # noqa: BLE001 — the goal is set from the request alone
            log.warning("reading the work's place failed", exc_info=True)
            continue
        finally:
            engine.record_llm_usage(Stage.DECOMPOSER, llm, TaskId(ROOT_ID))
        named += [(base / f).as_posix() for f in (parse_structured(text or "", _PLACE_SCHEMA) or {}).get("files") or ()]
    return " ".join(named)


def _what_the_gate_does(engine: Engine, root_id, kids: list, n: int) -> str:
    """The sentence about undecided obligations, said from what the gate answers NOW — never promised.

    "The gate will refuse execution" was printed over a root with no split (spreadsheet_engine, 2026-10-11),
    and a system executor took it: the plan gate holds a split's children (§11.5, `execution_blocked_by`),
    and an atomic root has none — its unwritten criterion is a defect of the goal's setting, read only at
    contact (§8.3). Nor does it hold where `GFSO_L2_GATE=0` or another party takes the child (EXPLORE, §9.9)."""
    said = f"{n} obligation(s) of the goal are decided by no criterion (`undecided_obligations`)"
    if any(k.state == State.OFFERED and engine.execution_blocked_by(k.id) for k in kids):
        return (f"{said}, so the gate refuses execution of its children — fix the criteria they name and run "
                f"`review_decomposition(task_id={root_id})`.")
    if not kids:
        return (f"{said}, and '{root_id}' has no split, so no plan gate stands before its execution: an "
                f"obligation its own criteria do not write is a defect of the goal's setting, read only at "
                f"contact (§8.3) — its issuer lifts it by revising the criteria (`edit_criteria(task_id={root_id}, criteria=<criteria>)`).")
    return (f"{said}; the gate does not hold these children here (the Level-2 gate is off, or another party "
            f"takes them — EXPLORE, §9.9) — fix the criteria they name and run `review_decomposition(task_id={root_id})`.")


def _no_plan(no, verb: str = "auto_decompose") -> str:
    """Why no plan was built — and where a system stop refused its calls, that none was written, not that it was
    unreadable (critic over b5f7350) — in the words of `verb`, the one to call again."""
    stopped = what_stopped(no.stats)
    return (f"{stopped}: no plan was authored — the project is stopped until it lifts; then call {verb} again"
            if stopped else str(no).replace("auto_decompose", verb))


def _childrens_executor(engine: Engine, root_id: str, assignee: str, executor: Optional[str], kid) -> str:
    """Who the mode hands `root_id`'s children to (`kid`), or the `executor` the caller named where the mode lets it —
    one rule for the plan and the go, so a plan is never placed for a session its parts will not run in."""
    if executor and str(executor) != str(kid) and not (
            str(kid) != caller_id() and str(executor) in map(str, engine.seam_keepers(AgentId(assignee)))):
        # the lift is the caller's own call without the name (§12.16 (ii)); naming `set_mode` as the way
        # out handed it the user's choice — measured, a semi holder read it, asked to switch, and stopped
        raise ValueError(
            f"'{root_id}' lies in a stream its holder works in its own chat: the children of '{root_id}' are held "
            f"by {'the system' if str(kid) != caller_id() else 'you'}, so they cannot go to "
            f"{executor}. Call it again without `executor` — its holder's rule assigns them.")
    return executor or str(kid)


def _refused_while_written(engine: Engine, node: str, other: tuple) -> dict:
    """The refusal of a second authoring of `node` while `other` ((node, handle), `Engine.authorings.take`) writes it:
    one node's split has one writer. It names its sender's own lift now — a split by hand lands at once, and the running
    authoring's landing keeps it (§12.16 (ii)) — and the end of the one writing it."""
    h = other[1]
    return {"refused": True, "task_id": node, "being_rewritten": h or node,
            "error": f"being_rewritten: an authoring is writing {node}'s split now, and one split has one writer — this "
                     f"call started nothing. A split of {node} by hand lands now, and that authoring's landing keeps "
                     f"it rather than writing over it: `decompose(parent_id={node}, children=<children>)` (or `map_criterion` for coverage). An "
                     f"authoring of it may be asked again once that one has ended, "
                     + (f"`auto_decompose(writing=\"{h}\")` answering it then and `gfso wait` waking on it" if h
                        else "`next_steps` naming it in flight meanwhile")}


def _alone_on_its_subtree(fn):
    """ONE AUTHORING PER NODE, at the authoring's own entry, so every path to it is held: a request, a refine, a plan
    file's go, the page, the system's own split. While one writes a node's split, another of the same node is refused —
    two writers on one split killed the authoring (gb-coreutils-tnq7tv040, 2026-10-30); one above or below writes
    another split and runs, each landing reading the other's off the log (`Authorings.landing`). A read by handle writes
    nothing; a writing its door's call claimed for it keeps that claim (`Authorings.writing`)."""
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def _call(*a, **kw):
        at = sig.bind_partial(*a, **kw).arguments
        engine, node = at["engine"], str(at.get("root_id") or ROOT_ID)
        if at.get("writing") or engine.authorings.mine(node):
            return fn(*a, **kw)
        if (other := engine.authorings.take(node)) is not None:
            return _refused_while_written(engine, node, other)
        with engine.authorings.writing(node):
            return fn(*a, **kw)
    return _call


def _a_turn_where_a_model_writes(fn):
    """`auto_decompose` in one turn of the system's (`executions.turn`) — save a read by handle, an act landed or withdrawn, and
    a plan its caller handed in closed, in which no model of the system's writes."""
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def _call(*a, **kw):
        at = sig.bind_partial(*a, **kw).arguments
        if any(at.get(k) for k in ("writing", "land", "withdraw")) or at.get("spec") is not None and not at.get("open_plan"):
            return fn(*a, **kw)
        with turn(at["engine"]):
            return fn(*a, **kw)
    return _call


def _saying_what_it_replaced(fn):
    """`auto_decompose`'s answer with each act held on its node, or go kept there, that left in this call as
    replaced, by what (`Drafts.keep`, `drafts.never_held`)."""
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def _call(*a, **kw):
        at = sig.bind_partial(*a, **kw).arguments
        drafts, node = at["engine"].drafts, str(at.get("root_id") or ROOT_ID)
        was = len(drafts.ended(node))
        out = fn(*a, **kw)
        gone = [f"{named(r)}: {r['ended']}" for r in drafts.ended(node)[was:]
                if r["ended"].startswith("replaced")]
        return {**out, "ended": [*gone, *out.get("ended", ())]} if gone else out
    return _call


@_alone_on_its_subtree
@_a_turn_where_a_model_writes
@_saying_what_it_replaced
def auto_decompose(engine: Engine, request: str = "", root_id: str = ROOT_ID,
                   assignee: Optional[str] = None, executor: Optional[str] = None,
                   depth: int = 1, model: Optional[str] = None, fast: bool = False,
                   max_iterations: Optional[int] = None, spec: Optional[dict] = None,
                   _progress=None, author: Optional[str] = None, open_plan: bool = False,
                   plan: Optional[str] = None, _contact: str = "", user_said: str = "",
                   writing: Optional[str] = None, dispute: str = "", land: bool = False,
                   issuer: Optional[str] = None, withdraw: bool = False) -> dict:
    """THE one decomposition verb — dispatched by the target's state (one operation over graph state):
    (a) empty project / undecomposed node → authors a real GFSO subtree from `request` (the root node
    itself is created from the request — no hand create_task needed), builds INTO the live CORE through
    the FSM, VERIFIES (list_holes + bounded repair — honest `holes` residue, never a silent partial),
    then applies depth−1 refine rounds; (b) an ALREADY-decomposed node → `depth` REFINE rounds over what
    exists ("+1 iteration": search over the graph's real projection → fold genuinely new findings →
    rebuild as a verified revision; existing children keep their Del and their own ACCEPTED_RISKS/scope;
    `request` may be omitted — the node's own contract is the request). Recursion = the same verb on a
    child (root_id=<child>). The target node's criteria are re-authored to the derived V-set (name/description
    preserved) unless `author` — pinned to you on the MCP door, the node's Del when the system splits as its
    executor — is not its issuer; then the split maps onto them as issued (Inv-1). No author named: re-authored.
    `fast=true` on SIMPLE tasks: measured pace-suffixes, ~1.5× faster / ~40% fewer tokens with the same
    structural shape. Prefer this over reasoning the graph node-by-node — that under-covers and burns
    tokens.

    **`assignee` names the Del of the ROOT, and therefore the ISSUER of every child** (the issuer of
    a node is its parent's Del, §10.1). Passing an executor's id here hands them the whole graph:
    your own `edit_criteria`, `map_criterion` and PASS/FAIL on the children are then refused,
    because you are not their issuer. Measured 2026-08-21 — a caller delegated by passing the
    executor here and spent fifteen minutes locked out of their own plan before `reassign`ing the
    root back. To build a graph someone else owns end to end, this is the parameter for it.

    **`executor` is the other thing you probably meant: the Del of the CHILDREN.** The root stays
    with you — you keep your issuer rights over the whole plan — and the work goes to them, which is
    what "delegate it to X" means everywhere else. Both may be passed; they answer different
    questions (whose the goal is, whose the work is).

    **`issuer` names who ACCEPTS the new goal** — `user`, the person, or `system`, the system party acting for him
    (never over a goal he holds himself). Unnamed: by its holder's kind — the system party where a machine holds it,
    else the person. An agent the go names as the goal's holder never accepts it: it is the
    goal's executor (§10.3). On a running goal it moves by the person's `reassign(task_id=root, issuer=…)`.

    `spec` builds a plan already authored — the shape `extract_spec` reads off a graph — as it
    stands, with no search: the way to execute ONE plan twice and compare the executions. A plan handed in is the
    user's (its criteria append-only, its cut never re-made, each part its holder's to split; refuted at contact, the
    goal is BLOCKED for the user, and a corrected `spec` on the standing goal re-issues the parts it changes; the goal's
    own criteria are its issuer's `revise`, never the plan's); `open_plan=true` hands it in
    as a DRAFT the system may repair and re-split like its own — the run that polishes a plan, whose final graph
    `export_plan` then reads back as the plan to hand in closed.

    `plan` is THE GO on a plan file (`plan` / `refine_plan`, a path or the text): the project is built from the goal
    and the plan the file holds, exactly or refused; from then on contact may repair it, for the system wrote it. Who
    holds the goal is the plan's fact: a file the system's planner wrote, one of this project's executors, accepted by
    the system for the person; one handed in, whom the go names, its caller by default. The go on a goal the person
    accepts is his, signed by his name; his words with it (`user_said`) are recorded, if given.
    One authoring per node: while one writes a node's split, another of that node is refused (`being_rewritten`); one
    above or below it runs, and every other move in the subtree it writes lands — its landing keeps what each did
    (`Authorings.landing`).

    At a door an authoring from a request, or a refine, is written in a thread of the server's as a plan is (`_once`):
    the call answers within a few seconds — a refusal or a short run as itself, past that `{writing: <handle>}` —, the
    graph it builds is read by `get_graph(root_id=<root>)` as it stands, and its whole answer by `auto_decompose(writing=<handle>)` once
    it ends; `gfso wait` wakes on it. The go on a plan file runs no model but the reading of the person's words with it
    (`_the_gos_obligations`), before anything is built, and answers in its call: words obliging what no criterion of the
    plan carries refuse the go, his lift a refine of the plan with them, or the go again with `dispute` — his reason the
    plan is run as it stands, recorded as his answer to each.

    Every authoring lands once, at the bar every split meets (`build.land`): over its draft's review, every finding
    answered — a plan file handed in whole is admitted by its issuer's go; one the system's planner wrote lands over the
    review it carries, what that leaves open answered by the goal's person; the rest by a machine decomposer's own moves
    (`issuer.machine_answers`, remaking nothing of a plan handed in closed), elsewhere, or where it could not, by the
    person or agent whose it is: the authoring is kept, and once each is answered (`dispute_finding` with his reason)
    `land=true` lands it with no new authoring; on a node that holds an act of his it makes that act as it was sent,
    where the authoring the node keeps is older than it, or none is kept.
    `withdraw=true` takes back the act he holds on `root_id` — and the authoring kept for it —, nothing of it issued: its
    exit is on the record (`get_review` → `drafts_ended`) and the feed; a go held on a goal he accepts he may take back too,
    whoever gave it, the record saying whose it was; no one else's act lets go what a party holds."""
    if writing or land or withdraw:
        return (_by_handle(writing, engine.project_name) if writing else _the_held_act_withdrawn(engine, root_id)
                if withdraw else _the_kept_authoring_lands(engine, root_id))
    if (refused := _a_new_roots_go(engine, root_id, request, plan, spec, model, user_said, assignee, issuer)
            or _no_place_at_the_go(engine)) is not None:
        return refused
    # …the system wrote the plan — now, a file its review ran over, or a draft handed in to be repaired: its planner
    # writes the witnesses its checks need at the go; a plan handed in as it stands meets the refusal, its own lift
    systems = (planners := by_the_planner(plan, spec)) or open_plan     # …the goal's holder by default (`_the_goals_holder`)
    request, spec = (_the_go(engine, plan, request, spec, root_id, open_plan) if plan is not None
                     else (request, spec))
    review, answer, held, whole, carried = _the_landings_readers(engine, plan, request, spec, root_id, user_said, dispute,
                                                                 assignee, not reviewed(plan) if plan is not None
                                                                 else spec is not None and not open_plan)
    if held:
        return held
    given, model, pinned = request, model or engine.planner_model(), {}
    _cb = emit_cb(engine, "decompose", _progress)
    _say_who_issues(_cb, root_id, assignee, executor)
    his = replans_his_goal(engine, "auto_decompose", {"root_id": root_id, "spec": spec, "author": author})
    if fresh := engine.graph.get_task(TaskId(root_id)) is None:
        # the place is read for the plan's author; a plan handed in (`spec`) has none
        found = "" if spec is not None else _work_place_documents(engine, request, model)
        # …a plan file's goal already carries the documents it names (`plan`)
        request = (request or "") + ("" if plan is not None else _named_documents(engine, f"{request} {found}"))
    # …his words at the go heard before the build: the root's Level-2 reading, run with it, reads them (`persons_words`)
    _heard_at_the_go(engine, user_said, root_id, plan)
    planner = _decompose.default_llm(model, execution=turns_execution(engine))   # the one door to the plan's transport
    try:        # …the acceptor recorded inside: whatever ends the go short, `heard_back` lets it go with the words
        assignee, executor, author = _held_as_the_mode_says(engine, root_id, assignee, executor,
                                                            _split_author(engine, root_id, spec, author), issuer, planners, spec, systems)
        res = given_on(_the_planners_file(plan))(decompose_into)(
                             engine, request, root_id=root_id, assignee=assignee or caller_id(),
                             child_assignee=executor, llm=planner,
                             depth=depth, model=model, fast=fast, progress=_cb,
                             # A term of the CONTRACT, chosen per decomposition: how many
                             # rework rounds a node gets before the loop settles (§12.15).
                             max_iterations=max_iterations, spec=spec, author=author,
                             closed=spec is not None and not open_plan, contact=_contact,
                             # WHICH EXECUTOR ONE SESSION IS: the fact the decomposer estimates each piece's fit
                             # against, so the seams move with the model rather than with a number we set
                             executor=engine.workforce.executor_session(executor or assignee),
                             review=review, answer=answer, whole=whole,
                             go=lambda s: (pinned.update(checks_over_the_base(engine, s, root_id, planner if systems else None)),
                                           _replaces_the_held(engine, root_id, plan)),
                             pins=None if spec is not None else _decompose.PinsOnTheBase(turns_execution(engine)), goal=_the_goals_record(plan, spec),
                             plan=_the_kept_file(plan), carried=carried)
    except (NoPlan, Unadmitted, DraftUnreviewed, Unread) as no:   # nothing built — or kept, its landing answered or read later
        return _not_landed(engine, root_id, no, request, model, executor or assignee)
    finally:
        # …on every path: a build that raised took its calls with it, and a row's ledger showed no plan at all
        # while the plan's author and auditors had spent $0.56 (GB_sql_database_tmu9cb784)
        engine.record_llm_usage(Stage.DECOMPOSER, planner, TaskId(root_id))
        # …and the go's words heard over a root no build made go with the build: left there, the next root built under
        # that id read them as its goal (critic over 82a71be2)
        engine.heard_back(root_id)
    kids = engine.graph.get_active_children(res.root_id)
    # …A PLAN BEING POLISHED IS NOT YET THE USER'S: `open_plan` hands the spec in as a draft the system may repair and
    # re-split on contact, so its final graph (export_plan) shows what the plan needed — the author, 2026-10-25: «пока
    # план полируется оставлять открытым возможность менять, потом смотреть что менялось и фиксировать итог» — and handed
    # in open over his standing plan, its cut is the system's to repair from here
    if spec is not None and plan is None:
        engine.give_users_plan(res.root_id, closed=not open_plan)
    out = {"root_id": str(res.root_id),
           "subtasks": [{"id": str(c.id), "description": c.spec.description} for c in kids],
           "holes": res.holes,
           "stats": res.stats,
           "projection": res.d_md,  # the built root's projection markdown — the one canonical read
           **res.goal_cuts}              # …no go stood between a cut of his goal and this build: said in its answer
    # WHAT AN EMPTY `holes` DOES NOT MEAN. It answers the STRUCTURAL checks and nothing else, and a
    # caller who read it as "the plan is clean" walked into a twelve-finding gate with eight
    # obligations this same reply had already named in prose (HTTP door, wave 27, 2026-09-06: "two
    # fields of the same reply disagree about whether the plan is ready"). The obligations ride as
    # DATA now, and the note is attached whether or not the structural list is empty.
    if res.undecided_obligations:
        out["undecided_obligations"] = list(res.undecided_obligations)
    if res.holes:
        # TWO SURFACES, ONE WORD, DIFFERENT SETS. This residue is everything structurally wrong —
        # unplaced spec items and refuted seams as well as unmet checks — while `list_holes` returns
        # the unmet CHECKS alone. A reader who called it next was told the graph was clean about the
        # very residue printed a moment earlier, and read one of the two as broken (measured on the
        # human door 2026-08-22). Which set is which, said where the difference shows.
        _checks = {f"{h['task_id']} / {h['check']}" for h in engine.graph_holes(res.root_id)}
        out["holes_note"] = (
            f"{len(res.holes)} residual problem(s): unmet structural checks AND spec items no node "
            f"carries AND seams contact refuted. `list_holes` shows the {len(_checks)} unmet CHECK(s) "
            f"only — an empty `list_holes` does NOT mean this list is empty.")
    else:
        out["holes_note"] = (
            f"no residual STRUCTURAL problem (L0/L1). That is not a verdict on the plan: "
            + (_what_the_gate_does(engine, res.root_id, kids, len(res.undecided_obligations))
               if res.undecided_obligations else
               f"whether the criteria DECIDE the goal is the Level-2 question, and "
               f"`review_decomposition(task_id={res.root_id})` is what answers it."))
    if res.note:
        out["note"] = res.note     # e.g. refine over a decomposed node IGNORED the request text
    # No children AND not one completed model call: the provider never answered — unreachable, or
    # unauthenticated. The LLM ports return "" / {} on transport failure by contract, so this arrived
    # as a clean, confident, "verified" empty decomposition — which reads as a statement about the
    # GOAL ("nothing to split") rather than about the installation. It is what a fresh install
    # without credentials hits, on the one verb it is told to start with.
    out.update(_said_of_the_criteria_kept(engine, str(res.root_id), spec, out.get("note")) if his else {})
    out.update(_no_provider_answer(out["subtasks"], res.stats, spec))
    out.update(_built_from_a_file(engine, plan, res.root_id, user_said))
    # …a plan written in this call, no file of it read first: his command said here, or nowhere
    return {**out, **({_planning.PINS: pinned} if pinned else {}),
            **_awaits_his_accept(engine, res.root_id),
            **(_his_command(engine.get_critique(res.root_id) or {}, _decompose.extract_spec(engine, str(res.root_id)))
               if spec is None and fresh else {}), **(recorded_at_the_go(engine, given, user_said, res.root_id) if fresh else {})}


def _the_goals_record(plan: Optional[str], spec: Optional[dict]) -> GoalCuts:
    """The record of the goal's criteria a go stands on: the file's, a new one for a plan handed in or written now."""
    if plan is None:
        return GoalCuts()
    p = _artifact.parse(_planning.text_of(plan))
    return GoalCuts(p["review"], _planning.notes_of(p["notes"]), spec)


def _the_kept_file(plan: Optional[str]) -> Optional[str]:
    """The path a plan file's text is kept under (`planning.kept`), the one its page names it by; None for no file."""
    return None if plan is None else str(_planning.kept(_planning.text_of(plan)))


def _handed_as_a_file(engine: Engine, request: str, no: Unadmitted, model: str, executor) -> dict:
    """The answer of an authoring that built nothing because its goal keeps a criterion the admission refuses: its plan, whole,
    as the file `plan` writes, from which `refine_plan` goes on."""
    text = _planning.unbuilt(request, no, model, engine.workforce.executor_session(executor) if executor else "")
    return {"root_id": None, "subtasks": [], "holes": [], "stats": no.stats, **_shown(engine, _plan_written(text, engine.graph))}


def _awaits_his_accept(engine: Engine, root_id) -> dict:
    """What a landing that left `root_id` offered to a chat says in a project of two machines: the system sends no ACCEPT in his
    name there (`build._consented`), his own is the move (§12.13)."""
    t = engine.graph.get_task(TaskId(str(root_id)))
    if t is None or t.state != State.OFFERED or not two_machines(engine) or performed_in(engine, None, t) is not None:
        return {}
    return {"accept": f"the system did not accept {root_id} in {t.assignee}'s name: his own ACCEPT is the move. Until it the "
                      f"goal's checks run in the project's container; from it, on this machine, and the ACCEPT's answer lists each"}


def _say_who_issues(say, root_id: str, assignee: Optional[str], executor: Optional[str]) -> None:
    """SAID once, at the moment it happens: naming someone else as the root's Del makes them the issuer of every child,
    the opposite of what "delegate the work" usually means to the caller."""
    if assignee and assignee != caller_id() and not executor:
        # …and ONLY when they have not already done the other thing. The remedy also interpolated
        # the CALLER's own id ("pass executor=<you>"), which is not the delegation anyone means, and
        # it printed one line before the message saying the children HAD been delegated (measured on
        # the human door 2026-08-22: "the remedy interpolates the wrong variable, and it contradicts
        # the very next line").
        say(f"{root_id}: Del={assignee} — that makes {assignee} the ISSUER of every child (§10.1: "
            f"the issuer is the parent's Del), so `edit_criteria` / `map_criterion` / PASS on them "
            f"belong to {assignee} and not to you. To delegate the WORK instead, leave the root with "
            f"you and pass `executor=<the executor's id>`: the children go to them, and the root — "
            f"with the issuer rights over the plan — stays yours.")
    if executor:
        say(f"{root_id}: the children are delegated to {executor}; the root stays with "
            f"{assignee or caller_id()}, who issues them.")


def _held_as_the_mode_says(engine: Engine, root_id: str, assignee: Optional[str], executor: Optional[str],
                           author: Optional[str], issuer: Optional[str] = None, planners: bool = False,
                           spec: Optional[dict] = None, systems: bool = False) -> tuple:
    """(the root's Del, its children's, the split's author) as the go names them, its holders' defaults where it names
    none (`Engine.del_at`) — and, at a new root, who accepts the goal recorded before anything is built: the person or
    the system party for him (`issuer`, `Engine.goal_issuer`). One go writes the same holders and the same acceptor
    whatever mode the project recorded (§10.4: autonomy is per task and role); with no mode the holders are as before
    modes. On a standing root the go names no acceptor: that moves by the person's own act (`reassign(issuer=)`).
    In a mode scope the node stands, its children are the scope's holder's, and every go there is the holder's own
    split: at the scope's top it maps onto the contract its issuer formed and re-authors none (`held_contract`) — that
    contract is the person's, and moves only by his revision (§10.1)."""
    _root = engine.graph.get_task(TaskId(root_id))
    if issuer is not None and _root is not None:
        raise ValueError(f"'{root_id}' stands, and who accepts it is the person's own act on it: "
                         f"`reassign(task_id={root_id}, issuer=…)`")
    if (scope := engine.scope_at(root_id)) is not None:
        assignee = str(_root.assignee)
        return (assignee, _childrens_executor(engine, root_id, assignee, executor, scope["holder"]),
                author or scope["holder"])
    by = None
    if _root is None:
        assignee = _the_goals_holder(engine, assignee, planners)
        by = engine.goal_issuer(assignee, issuer) if issuer is not None else _tools.the_goals_issuer(engine, assignee)
    else:
        assignee = str(_root.assignee)
    kid = executor or engine.del_at(depth_of(engine.graph, TaskId(root_id)) + 1 if _root else 1, AgentId(assignee))
    if kid is None and (spec or {}).get("subtasks") and engine.system_moves_for(assignee) and not fits_whole(spec):
        raise ValueError(f"the goal's parts would be held and issued by its one executor, {assignee}: no seam between "
                         f"them (§10.3). Register a second executor (`register_agent(agent_id=<id>, kind=llm-executor, "
                         f"workdir=<workdir>)` in this project), or name the parts' holder (`executor=<id>`)")
    if _root is None and (spec or {}).get("subtasks") and l2_gate_on(engine.graph) and not (
            systems and engine.system_moves_for(assignee) or engine.signer(assignee)[1]):    # …before the goal is issued whole
        me = caller_id()
        raise ValueError(f"the split of a goal {assignee} holds is {assignee}'s to admit (§11.5), and '{me}' does not sign "
                         f"as {assignee}, nothing issued: hold the goal yourself (`assignee='{me}', issuer='system'`), or give "
                         f"the go on a plan the system wrote (`plan(request=<the goal>)`) with no holder named: an executor "
                         f"the system drives holds it, and the system admits for him")
    if by is not None:              # …recorded only once the go stands: a refused go leaves no acceptor behind
        engine.record_root_issuer(TaskId(root_id), by)
    return assignee, str(kid) if kid is not None else None, author


def _the_gos_obligations(engine: Engine, plan: str, goal: str, spec: dict, root_id, said: str) -> tuple[tuple, dict]:
    """The go's words over a plan its file's review read, read BEFORE the build's admission for what they oblige no
    criterion of the plan carries (`critic.runner.words_decided`, Level 2's goal-obligation reading, §9.1) — once, over
    the reading the file carries, the plan built where nothing is kept, not a second review of its split: (the obligations
    found, the file's review with their reading joined to its own). None found — an approval in any words, or no words —
    is (); a reading that did not run is one, the go given again reading them anew. The go is the person's act, so its
    refusal is his to lift. Words of a login that is not his are read by the same reader and gate the same: only they are
    no utterance of his, and their landing records none (`_the_files_review`)."""
    said, doc = str(said).strip(), _artifact.parse(_planning.text_of(plan))
    if not said or not reviewed(plan):
        return (), doc["review"]
    llm = llm_factory(engine.system_model(), execution=turns_execution(engine))
    # …in the order he said them, whatever else the project's log holds
    us = [*({**u, "at": 0} for u in engine.utterances_to_be(root_id, goal) if u["act"] not in ("go", "note")),
          *({"id": n["id"], "act": "note", "said": n["note"], "at": 0} for n in _planning.notes_of(doc["notes"])),
          {"id": "go1", "act": "go", "said": said, "at": 0}]
    try:
        with _critic_runner.drafting() as scratch:
            _, rid, _ = build_graph_live(spec, goal, scratch, root_id=str(root_id), assignee=caller_id())
            found = _critic_runner.words_decided(scratch, scratch.graph.get_task(rid), llm, doc["review"], us, ["go1"])
    finally:
        engine.record_llm_usage(Stage.UNDECIDED_OBLIGATIONS, llm, TaskId(str(root_id)))
    if found is None:
        return (_critic_runner.NOT_RUN,), doc["review"]
    return found[1], {**doc["review"], **(found[0] if doc["review"].get("goal_reading") else
                                          {"residue": found[0].get("residue") or []})}


def _the_landings_readers(engine: Engine, plan, goal: str, spec, root_id, said: str, dispute: str,
                          assignee=None, given: bool = False) -> tuple:
    """(review, answer, the go refused, whether the review is the landing's whole reading, what the go carried:
    `_the_files_review`'s own arguments, by which a go kept and landed later lands as it was given) of the draft an
    authoring lands (`build.land`). A plan its issuer hands in whole — a plan file the system's planner did not write, or a `spec` given
    closed — is admitted by his go, in any mode and with none (`_admitted_by_its_go`): the Level-2 review is of the
    system planner's product, the engine's own checks run on it all the same. The go is refused first where his words
    ask what the plan does not carry. A file the planner wrote (`reviewed`) is that product: it lands over the review the
    planner ran over exactly it (`_the_files_review`), each finding it leaves open answered by the goal's person, to whom
    it was shown with the plan — never remade by the machine under the go he gave; the go of one who signs neither for him
    nor for its executor is refused with his own lift (`_held_by_its_review`). Anything else is read by the doors'
    review, what stays open answered by whoever decomposes (§9.7): a machine by its own moves (`issuer.machine_answers`),
    a party by himself (None)."""
    beyond, joined = _the_gos_obligations(engine, plan, goal, spec, root_id, said) if plan is not None else ((), {})
    if beyond and not dispute.strip():
        return None, None, _held_by_the_go(root_id, plan, beyond), given, None
    if (plan is not None and not given and engine.graph.get_task(TaskId(str(root_id))) is None
            and (left := holds_the_go(plan, engine.graph)) and (spec.get("subtasks") or _kept_sentences(plan))
            and not engine.signer(_the_goals_holder(engine, assignee, True))[1]):
        return None, None, _held_by_its_review(plan, left), given, None
    if given:
        changed = plan is not None and _the_planners(plan)
        return _admitted_by_its_go(str(said).strip(), dispute.strip(), changed), None, None, True, None
    if plan is not None:
        carried = {"plan": _planning.text_of(plan), "heard": beyond, "why": dispute.strip(), "by": caller_id(),
                   "joined": joined if str(said).strip() else None}
        return (_the_files_review(**carried),
                _the_persons if _the_decomposers_answers(engine, root_id, assignee) else None, None, True, carried)
    return _the_doors_review, _the_decomposers_answers(engine, root_id, assignee, spec is None), None, False, None


def _replaces_the_held(engine: Engine, root_id, plan: Optional[str]) -> None:
    """The go its giver holds on `root_id` let go for this one (`Engine.replace_the_held_go`), its new checks run, where
    `plan` is another file than the held one, of the system's planner's, whose own review leaves nothing open: what was
    found in the held plan is no finding of this one. The same file sent again answers what stands open; one with a finding
    of its own is held on it (`critic.runner._over_another_plans`)."""
    if plan is not None and reviewed(plan) and not holds_the_go(plan, engine.graph) and (file := _the_kept_file(plan)) != (
            engine.held_file(root_id)):
        engine.replace_the_held_go(root_id, file)


def _the_planners_file(plan: Optional[str]) -> Optional[str]:
    """The kept file of `plan` where it is the system planner's, carrying its review (`reviewed`) — what its landing is given
    on (`drafts.given_on`) —, else None: a plan handed in carries none of its own."""
    return _the_kept_file(plan) if plan is not None and reviewed(plan) else None


def _the_persons(engine: Engine, node: str, spec):
    """A machine's answer to the review of a plan file its person gave the go on: none — what is open is his
    (`build.land` asks him)."""
    return spec


def _the_files_findings(doc: dict) -> tuple:
    """(what a leaf's review leaves to contact, the obligations the go owes, may its split be found short) of a plan file
    `doc` (`artifact.parse`)."""
    r, split = doc["review"], bool((doc["spec"] or {}).get("subtasks"))
    sents = {s["id"]: s for s in (r.get("goal_reading") or {}).get("sentences") or ()}
    # …A LEAF HAS NO SPLIT TO SECURE: an obligation of the goal no criterion writes is no failure of an atomic root's
    # validation but of the goal's setting, read at contact (§8.3) — residue, never the go's hold; a note's ask stays his
    gs = [g for g in r.get("undecided_obligations") or () if obliges(g, sents)]
    # …and so does a sentence of his kept against a repair, though the repairs left the plan no part (`decompose.cuts`)
    left = tuple(g for g in gs if not split and _critic_runner.act_of(g) != "note" and not g.get("kept"))
    return left, tuple(g for g in gs if g not in left), split


def _kept_sentences(plan: str) -> list:
    """The sentences a plan file's review keeps in its parts against a repair, each an open finding."""
    return _artifact.parse(_planning.text_of(plan))["review"].get(_decompose.KEPT) or []


def holds_the_go(plan: str, graph=None) -> dict:
    """{finding: why} of what the review a plan file carries leaves open, where the gate holds its go on it (§11.5): {} for
    a file its issuer's go admits, or with the gate off."""
    if not l2_gate_on(graph) or not reviewed(plan):
        return {}
    doc = _artifact.parse(_planning.text_of(plan))
    r, (_, owed, split) = doc["review"], _the_files_findings(doc)
    if r.get("semantic_covered") is None:
        return {NO_VERDICT: r.get(NOT_READ) or "its review could not be had, and a round runs it again"}
    rec = {"undecided_obligations": owed, **({k: r.get(k) for k in ("criteria_verdicts", "conflicts")} if split else {})}
    said = finding_reasons(rec)
    return {**{k: str(said.get(k) or "") for k in finding_keys(rec)},
            **({NO_VERDICT: f"{_critic_runner.unread_said(r['unread'])}: a round reads it again"} if r.get("unread") else {})}


def _held_by_its_review(plan: str, left: dict) -> dict:
    """The go of one who may not answer the plan's open findings — they are its executor's or the person's (§9.7) — refused
    before anything is issued, with the lift that is his own (§12.16 (ii)): the customer's note."""
    path, note = str(_planning.kept(_planning.text_of(plan))), "; ".join(f"{k} — {w}" if w else k for k, w in left.items())
    why = (f"the plan's review left {len(left)} finding(s) open, and the go is held until none is, nothing issued: {note}. "
           f"Send them as the note, `refine_plan(plan={path}, note=<them>)`, then give the go on the new file, "
           f"`auto_decompose(plan=<its path>)`")
    doc = _artifact.parse(_planning.text_of(plan))
    why += "." * bool(lifts := _decompose.lifts_told(doc["review"], doc["spec"].get("subtasks"))) + lifts
    return {"root_id": None, "subtasks": [], "refused": True, "error": why, "reason": why, "open_findings": list(left),
            "lifts": {"refine": {"verb": "refine_plan", "plan": path, "note": note}}}


def _the_files_review(plan: str, heard: tuple = (), why: str = "", joined: Optional[dict] = None, by: str = ""):
    """The review the system's planner ran over exactly this file (`planning.author`), taken as the reading of each
    draft its go lands — no model called: a root's creation is read whole, with the split it is posed with, a split of a node that
    stands by itself.
    `heard`: what the go's words oblige that no criterion carries, on every reading, each answered by the person's `why`
    for running the plan as it stands, `by` who gave the go. What his words were read to oblige — the file's reading, the go's
    joined to it (`joined`, `_the_gos_obligations`) — lands with the root it creates, every utterance the go stands on recorded read."""
    doc = _artifact.parse(_planning.text_of(plan))
    r = joined or doc["review"]
    left, owed, split = _the_files_findings({**doc, "review": r})
    sents = {s["id"]: s for s in (r.get("goal_reading") or {}).get("sentences") or ()}
    # …with what the review and the reading of the go's words left there, a leaf's or a split's: his to judge on the result
    told = left + tuple(g for g in r.get("residue") or () if obliges(g, sents))
    # …and each part's, its split's to secure, under its part on whichever draft reads it
    parts = {str(g["part"]): {"part": str(g["part"]), "background": [], "closed": [],
                              **{k: [x for x in gs if x.get("part") == g["part"]] for k, gs in (("open", owed), ("residue", told))}}
             for g in owed + told if g.get("part")}

    def read(engine: Engine, node: str) -> None:
        """The draft on `node` read by the file's review."""
        root = engine.draft(TaskId(node))[0] == _ROOT
        undecided = owed + tuple(heard)
        verdicts, conflicts = (tuple(r.get(k) or ()) if split or not root else () for k in ("criteria_verdicts", "conflicts"))
        gaps = undecided or conflicts or any(v.get("verdict") != "sufficient" for v in verdicts)
        said, lines = "" if root and not split else str(r.get("semantic_findings") or ""), map(_critic_runner.residue_line, told)
        found = "\n".join([*filter(None, [said]), *(x for x in map(undecided_line, undecided if root else ()) if x not in said),
                           *(x for x in lines if x not in said)])

        def reading(scratch: Engine, *_) -> NodeCritique:
            """The file's review as the reading of the draft, over what the go stands on."""
            kept = _critic_runner.landed_reading(scratch, TaskId(node), r if root else {}, undecided, told)
            # …each under the text it was read from: the part as this file states it
            read_of = [{**p, "goal": k.spec.description, "scope": [str(x) for x in k.spec.scope]}
                       if (k := scratch.graph.get_task(TaskId(i))) is not None else p for i, p in parts.items()]
            return NodeCritique(
                node, gate_passed=bool(r.get("gate_passed", True)),
                semantic_covered=None if r.get("semantic_covered") is None else _critic_runner.covered_where(not gaps, r.get("unread")),
                unread=tuple(r.get("unread") or ()), semantic_findings=found,
                criteria_verdicts=verdicts, conflicts=conflicts, undecided_obligations=undecided, residue=told,
                goal_read=bool(undecided or told) or bool(root and r.get("goal_reading")),
                parts_read=bool(parts), parts_obligations=tuple(read_of), **kept)
        _critic_runner.review_draft(engine, TaskId(node), read=reading)
        # …only what this draft leaves open: an answer given before is carried (`carried_disputes`), and answering it again
        # is refused
        still = set(open_findings(engine.drafts_review(TaskId(node))) or ())
        for g in heard if r.get("semantic_covered") is not None else ():
            if undecided_key(g) in still:
                engine.dispute_review_finding(TaskId(node), undecided_key(g), why, AgentId(by or caller_id()), None, "explore")
    return read


def _the_decomposers_answers(engine: Engine, root_id, assignee=None, planners: bool = True):
    """The answers to an authoring's draft where its decomposer — the node's executor — is a machine
    (`issuer.machine_answers`), with the verbs its dispatcher published (`Engine.issuer_verbs`); None where he is a party,
    who answers himself."""
    t = engine.graph.get_task(TaskId(str(root_id)))
    return (_issuer.machine_answers(engine.issuer_verbs)
            if engine.machine_decomposes(t.assignee if t is not None else _the_goals_holder(engine, assignee, planners))
            else None)


def _not_landed(engine: Engine, root_id: str, no: Exception, request: str = "", model: str = "", executor=None) -> dict:
    """An authoring that built nothing (`NoPlan`: what was spent is still on the record; `Unadmitted`: its plan, whole, handed
    over as its file), or one kept — its landing
    waiting on its author's answers (`DraftUnreviewed`), or on its review speaking (`Unread`)."""
    if isinstance(no, NoPlan):
        return {"root_id": None, "subtasks": [], "holes": [], "stats": no.stats, "error": _no_plan(no)}
    if isinstance(no, Unadmitted):
        return _handed_as_a_file(engine, request, no, model, executor)
    if engine.waits_on_the_held(root_id):
        return _waits_on_the_held(engine, root_id)
    if isinstance(no, Unread):          # …nobody's to answer: its review is read again — by whoever lands it
        again = f"`auto_decompose(root_id='{root_id}', land=true)` lands it with no new authoring"
        return {"root_id": root_id, "subtasks": [], "kept": True, "reason": str(no),
                "say": f"The plan is authored and kept: {no}. " + (
                    f"Its review is read again by the system's issuer, or {again}."
                    if engine.lands_kept(root_id) is not None
                    else f"Nobody else reads it again: {again}, its review read anew.")}
    return _kept_for_its_author(engine, root_id, no)


def _said(g: dict) -> str:
    """An obligation as the go's refusal says it."""
    return f"{g.get('obligation', '')} — admits: {g.get('admits', '')}"


def _held_by_the_go(root_id, plan: str, beyond: tuple) -> dict:
    """The go refused before anything is built: its words oblige what no criterion of the plan carries — the person's
    lift, his own act either way."""
    why = "the go's words oblige what no criterion of the plan carries: " + "; ".join(map(_said, beyond))
    return {"root_id": None, "subtasks": [], "held_by_the_go": [_said(g) for g in beyond], "refused": True,
            "error": why, "reason": why,
            "lifts": {"refine": {"verb": "refine_plan", "note": "<their words>"},
                      "dispute": {"verb": "auto_decompose", "plan": "<the same file>", "user_said": "<their words>",
                                  "dispute": "<their reason>"}},
            "say": ("Tell the person what their words at the go ask that the plan does not carry, then one of two: "
                    f"`refine_plan(plan=…, note=<their words>)` so the plan carries them, and the go on the refined "
                    f"file; or the go again with their reason to run the plan as it stands — "
                    f"`auto_decompose(plan=…, user_said=…, dispute=<their reason>)`, recorded as their answer to each.")}


def _the_doors_review(engine: Engine, node: str, read=None) -> None:
    """The Level-2 review the doors run (`review_decomposition`) — of the draft a landing names, as `read` reads it."""
    _reviewed(engine, node, None, read) if read else review_decomposition(engine, node)


def _admitted_by_its_go(said: str, dispute: str, changed: bool = False):
    """The landing of a plan its issuer gave whole, admitted by his go with no Level-2 review run — no model is called: the
    review reads what the system's planner authors, and this plan is his — written by no planner of the system's, or,
    `changed`, carrying a planner's review that did not read this text: a `[review]` line proves no authorship
    (`planning.was_reviewed`), so the record claims none (the author, 2026-12-04: «планирование это продукт, гарантия -
    движок»). It is recorded as such on each draft it lands, his words beside it, by him who gave the go: the record says
    that no review read it, whose the plan is, and who admitted it."""
    whose = ("the plan was given whole by its issuer and carries a planner's review that did not read this text" if changed
             else "the plan was given whole by its issuer, not written by the system's planner")
    why = (whose + ", and his go admits it: no Level-2 review is run over it"
           + (f"; his words at the go: {said}" if said else "")
           + (f"; his reason over what his words asked: {dispute}" if dispute else ""))

    def admit(engine: Engine, node: str) -> None:
        """The draft on `node` recorded as admitted by the go."""
        _critic_runner.review_draft(engine, TaskId(node), read=lambda scratch, *_: NodeCritique(
            node, gate_passed=True, semantic_findings=why, goal_reading=_critic_runner.stood_read(scratch, TaskId(node))))
        engine.dispute_review_finding(TaskId(node), NO_VERDICT, why, AgentId(caller_id()))
    return admit


def _kept_for_its_author(engine: Engine, root_id: str, no: DraftUnreviewed) -> dict:
    """An authoring whose landing waits on answers to its draft's review — kept, nothing of it issued: its author's, or
    where a machine decomposes it, its person's, for what its own moves could not answer (`Engine.asks_the_person`)."""
    with engine.drafts.at(no.draft):
        read, lift = engine.drafts_review(root_id), engine.lift_of(root_id)
        theirs = [k for k in open_findings(read) or () if k.startswith(f"{UNDECIDED}[")]
        drafted = ", draft=true" if engine.graph.get_task(TaskId(root_id)) is not None else ""
    return {**_tools.held_for_its_review(engine, no, {"verb": "auto_decompose", "root_id": root_id, "land": True}),
            "root_id": root_id, "subtasks": [],
            "say": (f"The plan is authored and kept, nothing of it issued: its review (`get_review(task_id={root_id})`) has findings "
                    + ("its decomposer, the system, could not answer by its own moves: tell the person, whose goal it is — "
                       "their goal sharpened is a new authoring, or they lift it here: " if read.get("persons") else
                       "only its author answers: ") + lift + "."
                    + (" A part's finding is answered by its key — " + "; ".join(
                        f"`dispute_finding(task_id={root_id}, criterion={k!r}, why=<their reason>{drafted})`" for k in theirs)
                       + " — or repaired by a note naming it, `refine_plan(plan=<the file>, note=<it>)`; `dispute` on the go "
                         "answers only what the go's own words ask." if theirs else ""))}


def _the_kept_authoring_lands(engine: Engine, root_id: str) -> dict:
    """The kept authoring of `root_id` landed once its author has answered (`land`), or kept again with what is open —
    unless an act held there is not the one it left: then that act lands (§11.5), and no authoring is made again."""
    if _lands_a_held_act(engine, root_id):
        with engine.drafts.read(root_id, True):       # …its author lands his own
            return _the_held_act_lands(engine, root_id)
    spec, request, build = engine.authorings.kept[str(root_id)]
    act, keep = _decompose.authoring(engine, request, root_id, **build)
    said, refused, file = {}, engine.authorings.kept_record(root_id).get("refused"), build.get("plan")
    # …a go kept before it kept what it carried: its file as it is
    carried = build.get("carried") or ({"plan": file} if _the_planners_file(file) else None)
    # …refused, it held nothing: no review of the act held there is of the file it names, whoever wrote that
    file = file if carried or refused else None
    if refused and (carried or {}).get("heard") and not engine.answers_for(carried["by"], caller_id()):
        why = (f"the go kept on {root_id} is {carried['by']}'s, and holds his answer to what his words at it ask beyond the plan: "
               f"it is his to land. " + (engine.held_by_another(root_id) or (
                   f"A go of your own: `auto_decompose(root_id='{root_id}', plan=<the plan's file>)`" if signed_by_the_person() else
                   f"Yours meanwhile: `refine_plan(plan={build['plan']}, note=<what it must mend>)` writes a plan file for his go")))
        return {"refused": True, "error": why, "reason": why}
    if engine.waits_on_the_held(root_id):
        return _waits_on_the_held(engine, root_id)
    if refused:      # …its go was refused over its checks: they run again
        said = _checked_over_the_base(engine, spec, root_id)
    review, answer = _the_doors_review, _the_decomposers_answers(engine, root_id, build.get("assignee"))
    try:
        with engine.drafts.read(root_id, True), given_on(file):
            # …the act it is kept as, whoever lands it — over the review its go carried, his words at it and his reason beside,
            # whatever became of the file since: where a refused go's has not been taken, or the held act's is of another plan
            if carried and (refused or engine.drafts_review(root_id, stale=True).get("of") != file):
                review, answer = _the_files_review(**carried), answer and _the_persons
            _decompose.land(engine, root_id, act, review, answer, spec, keep)
    except (DraftUnreviewed, Unread) as no:
        return _not_landed(engine, root_id, no)
    return {"root_id": root_id, "subtasks": [{"id": str(c.id), "description": c.spec.description}
                                             for c in engine.graph.get_active_children(TaskId(root_id))],
            **said, **_awaits_his_accept(engine, root_id)}


def _waits_on_the_held(engine: Engine, node: str) -> dict:
    """The answer of a go on `node`, kept, that waits on the act held there before it (`Engine.waits_on_the_held`), with both
    lifts: nothing of either issued. What its own plan's review leaves open is named beside, answered once it is held itself."""
    build = engine.authorings.kept_record(node)["build"]
    own = holds_the_go(build["carried"]["plan"], engine.graph) if build.get("carried") else {}
    with engine.drafts.at(at := engine.beside_the_kept(node)):
        why = (f"the go kept on {node}, given on {build.get('go_on') or build.get('plan')}, waits: "
               + _tools.the_held_before(engine, node) + f"; then `auto_decompose(root_id='{node}', land=true)` lands this one"
               + (f", held then on what its own plan's review left open: {'; '.join(own)}" if own else ""))
        out = _tools.held_for_its_review(engine, DraftUnreviewed(why, "", node, at))
        return {**out, "open_findings": list(dict.fromkeys((*out["open_findings"], *own))), "root_id": node, "subtasks": []}


def _lands_a_held_act(engine: Engine, node) -> bool:
    """Does `land` on `node` make an act held there as it was sent — no authoring kept there, or one held that the kept
    authoring did not leave (`Authorings.makes`): its decomposer's act made since — or one a go never held itself was kept
    beside that is not the caller's to land, refused him there (`_the_held_act_lands`)?"""
    at, beside = engine.drafts.held(node), engine.beside_the_kept(node)
    return (str(node) not in engine.authorings.kept
            or at is not None and not engine.authorings.makes(node, engine.drafts.stamp(at))
            or beside is not None and engine.graph.get_task(TaskId(str(node))) is not None and not engine.answers_for(engine.drafts.kept_as(beside)["party"], caller_id()))


def _the_held_act_lands(engine: Engine, node: str) -> dict:
    """The hand's act held on `node` made as it was sent, once its findings are answered; held again while one is open.
    A split landed so supersedes the authoring kept there (`Engine._landed_held`)."""
    if (d := engine.draft(node)) is None:
        return {"refused": True, "error": f"nothing is kept on {node} to land — `auto_decompose` authors a plan"}
    party, me = engine.drafts.record(node)["party"], caller_id()
    if not engine.answers_for(party, me):
        return {"refused": True, "error": f"the act held on {node} is {party}'s to land, or his person's, not {me}'s"
                                          + engine.or_taken_back(node, me)}
    try:
        said = _run_its_checks(engine, d, node)
        kind = engine.land_a_draft(node)
    except DraftUnreviewed as no:
        return _tools.held_for_its_review(engine, no)
    engine.wait_idle()
    return {"root_id": node, "landed": kind, "subtasks": [
        {"id": str(c.id), "description": c.spec.description} for c in engine.graph.get_active_children(TaskId(node))],
            **said, **_awaits_his_accept(engine, node)}


def _the_held_act_withdrawn(engine: Engine, node: str) -> dict:
    """The caller's act held on `node` taken back by him (`Engine.withdraw_a_draft`)."""
    try:
        was = engine.authorings.kept_record(node)
        out = {"root_id": node, "withdrawn": engine.withdraw_a_draft(TaskId(node)), "issued": []}
        return {**out, "ended": [f"the go its checks stopped went with it, given on the same plan, {was['build'].get('plan')}: to "
                                 f"build it, give that go again"]} if was.get("refused") and not engine.authorings.kept_record(node) else out
    except ValueError as no:
        return {"refused": True, "error": str(no)}


def _run_its_checks(engine: Engine, draft: tuple, node) -> dict:
    """The new checks of a held act over the base, at the moment it lands — as at any go."""
    specs = ([(c[0], c[1]) for c in draft[1][1]] if draft[0] == _SPLIT else [(node, draft[1][2 if draft[0] == _VERSION else 1])])
    return _checked_over_the_base(engine, {"subtasks": [{"id": i, "criteria": [
        {"name": c.name, "check": [p.to_dict() for p in c.check]} for c in spec.criteria]} for i, spec in specs]}, node)


def _checked_over_the_base(engine: Engine, spec: dict, node) -> dict:
    """`spec`'s new checks run over the base (`checks_over_the_base`), how each was shown it can fail said — what the act's
    answer adds: in a project of two machines, each check its container did not run, and why."""
    got = checks_over_the_base(engine, spec, node)
    if shown := got.get("shown_to_fail"):
        engine.emit_info("go", f"{node}: {'; '.join(shown)}")
    left = [*(got.get("not_run") or ()), *(got.get("not_shown_to_fail") or ())] if two_machines(engine) else []
    return {"checks_not_run": left} if left else {}


def _with(out, said: dict):
    """An act's answer `out`, or the first of a split's, with what its checks add to it (`_checked_over_the_base`)."""
    if isinstance(out, list) and out:
        return [_with(out[0], said), *out[1:]]
    return {**out, **said} if said and isinstance(out, dict) else out


#: the rounds the system's planner has at the go to write the witnesses its checks need (`_decompose.write_mutations`)
MUTATION_ROUNDS = 2


def checks_over_the_base(engine: Engine, spec: dict, root_id, planner=None) -> dict:
    """AT THE GO, ONE MOMENT AND ONE CODE for every plan in every place — written by the system, in a file, or handed in
    by a hand split (`_its_checks_first`): its issuer has read it, so each of its new checks runs once over the base. The
    version it stands in is no one's by consent yet, so it runs where such a one does (`executions.before_consent`): in the
    container of a project that has one, whoever wrote it and by whatever act. Asked of the project, a container session's
    dispute, answered by a machine issuer, became a command on the person's machine (critic). One that can run on no work refuses the go, its issuer's repair the lift
    (§12.16 (ii)), as does one that holds there with nothing shown to fail it (`PinsOnTheBase.needing`) — where the
    system wrote the plan (`planner`), its planner writes those witnesses first, its own step, and they run again; what
    else it met is said (`PinsOnTheBase.review`)."""
    beside, lay, tree = two_machines(engine), None, None
    try:
        ex = execution_at(engine, before_consent(engine))
    except (PlaceUnavailable, KeyError, ValueError) as e:
        if not beside:
            raise
        # …no move of the writer's lifts that: his act lands, and the project's other work goes on
        return {"not_run": [f"not run over the base: the project's container cannot be told now ({e})"]}
    if beside and (stood := where_a_chats_work_stands(engine, root_id)) is not None:
        tree, lay = stood[1] and W.tree_of(*stood), lambda own: store.lay_out(engine, ex, stood[1], stood[0], own)
    places = [str(p) for p in _work_places(engine, ex)] or [w for w in [
        validator_workdir(engine, default_agents(), TaskId(str(root_id)))] if w]
    if not places:
        return {"not_run": ["not run over the base: no directory is registered for the project's work"]}
    standing = frozenset((p.command, p.inputs) for t in engine.all_tasks() for c in t.spec.criteria for p in c.check or ())
    pins = _decompose.PinsOnTheBase(ex, places[0], standing, lay)
    for _ in range(MUTATION_ROUNDS if planner is not None else 0):
        if not (needing := pins.needing(spec)) or not _decompose.write_mutations(planner, spec, needing):
            break
    if why := pins.refusal(spec):
        raise ValueError(why)
    if tree or W.is_repo_top(places[0]) and (
            tree := W.git(places[0], "rev-parse", "--verify", "-q", "HEAD^{tree}").stdout.strip()):
        was = json.loads(engine.graph.setting(RED_ON_THE_BASE) or "{}")
        engine.graph.store_setting(RED_ON_THE_BASE, json.dumps(
            {"tree": tree, "pins": sorted(set(pins.red(spec)) | set(was.get("pins", []) if was.get("tree") == tree else ()))}))
    return pins.review(spec)


def _its_checks_first(fn):
    """A hand split (`fn`, `decompose`) over its new checks: run over the base first, as at any go, unless its draft's
    review is still owed — they run at the call that admits it."""
    @functools.wraps(fn)
    def split(engine: Engine, parent_id: str, children: list, *a, **kw):
        """The split, refused where a new check of it can run on no work."""
        kids = [c for c in children or () if isinstance(c, dict)] if isinstance(children, list) else []
        spec = {"subtasks": [{"id": c.get("task_id"), "criteria": (c.get("spec") or {}).get("criteria") or []}
                             for c in kids if isinstance(c.get("spec"), dict)]}
        said = {}
        if spec["subtasks"] and not engine.review_owed(parent_id):
            said = _checked_over_the_base(engine, spec, parent_id)
        return _with(fn(engine, parent_id, children, *a, **kw), said)
    return split


def _its_packets_checks_first(fn):
    """`create_task` (`fn`) over its new checks, as a hand split (`_its_checks_first`): run over the base first, unless
    its review is still owed — they run at the call that admits it."""
    @functools.wraps(fn)
    def create(engine: Engine, task_id: str = "", spec=None, *a, **kw):
        """The node, refused where a new check of it can run on no work."""
        at, said = kw.get("parent_id") or (a[1] if len(a) > 1 else None), {}
        if isinstance(spec, dict) and not (task_id and engine.graph.get_task(TaskId(task_id))):
            named = task_id or _tools.held_id(engine, spec, at)
            if not engine.review_owed(at or named):
                said = _checked_over_the_base(engine, {"subtasks": [{"id": named or ROOT_ID, "criteria": spec.get("criteria") or []}]},
                                              at or named or ROOT_ID)
        return _with(fn(engine, task_id, spec, *a, **kw), said)
    return create


def _its_new_contracts_checks_first(fn):
    """A re-ASSIGN of a standing node — `revise` (`spec`), `edit_criteria` (`criteria`), ACCEPT_CHALLENGE's `new_spec` —
    over its new checks, as a hand split (`_its_checks_first`): what an implementation requires of a packet it requires
    of new_spec, else the dispute's answer bypasses the gate (§12.16)."""
    @functools.wraps(fn)
    def changed(engine: Engine, task_id: str, *a, **kw):
        """The change, refused where a new check of it can run on no work or is shown no way to fail."""
        spec = kw.get("new_spec") or kw.get("spec") or (a[0] if a and fn.__name__ == "revise" else None)
        crits = kw.get("criteria") or (a[0] if a and fn.__name__ == "edit_criteria" else None)
        crits = crits if isinstance(crits, list) else (spec or {}).get("criteria") if isinstance(spec, dict) else None
        # …always: a revision is held for its review only now and then (`_packet_over_its_review`), and one not held
        # passed unbarred where a leaf's review was owed (critic over 45d85e8c); one held runs them again as it lands
        said = {}
        if isinstance(crits, list) and crits:
            said = _checked_over_the_base(engine, {"subtasks": [{"id": task_id, "criteria": crits}]}, task_id)
        return _with(fn(engine, task_id, *a, **kw), said)
    return changed


def _built_from_a_file(engine: Engine, plan: Optional[str], root_id, user_said: str) -> dict:
    """What the go on a plan file adds once built: the gate off under it where the system's own review ran over it
    (never for the project's other goals: one go turned it off for every goal of a shared graph); the person's words,
    recorded on the feed; and, to a chat performing the work itself, where it goes on."""
    if plan is None:
        return {}
    out, said = {**({"open_at_the_go": left} if (left := open_at_the_go(plan)) else {}),
                 **at_contact(engine.get_critique(TaskId(str(root_id))))}, str(user_said).strip()
    if said:
        engine.emit_info("go", f"the go on the plan file, by the person: «{said[:300]}»")
        out["user_said"] = said
    # …the plan agreed, kept with the goal for its reading against the person's words — its template's comments are
    # the system's instructions to the agent, not the agreement
    engine.hear(root_id, "plan", "\n".join(x for x in _planning.text_of(plan).splitlines()
                                           if not x.lstrip().startswith("#")))
    if holds_its_work(engine, root_id):
        place = validator_workdir(engine, default_agents(), TaskId(str(root_id)))
        if place and W.is_repo_top(place):
            engine.graph.store_setting(f"{past.CHAT_START}{root_id}", json.dumps({
                "branch": W.git(place, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip(),
                "head": W.git(place, "rev-parse", "--verify", "-q", "HEAD^{commit}").stdout.strip()}))
        theirs = onto_the_work(engine, place) if switches_branches(engine, root_id) else ""
        parts = [str(c.id) for c in engine.graph.get_active_children(TaskId(str(root_id)))]
        out["say"] = (theirs + ". " if theirs else "") + (
            (f"The split maps onto {root_id}'s contract as its issuer, the person, set it — none of it re-authored; "
             f"it changes only by his revision from his page. Do the work " if maps_onto_its_contract(engine, root_id)
             else "The checks the person agreed are the contract now, fixed in the graph before the work. Do the work ")
            + (f"yourself on `{work_branch(engine)}` and commit; " if switches_branches(engine, root_id) else
               "yourself where you work, and commit there — the checkout is shared, so no branch is switched; ")
            + (f"take each part ({', '.join(parts)}) in turn — ACCEPT it, do it, DELIVER it with your self-check, and "
               f"PASS it yourself: below the root it is yours (`validate_result` has it checked when you want, "
               f"`set_checker` gives it to the validator at the person's choice, you signing either way) — and DELIVER `{root_id}` once every part "
               f"has passed" if parts else f"DELIVER `{root_id}`")
            + f" (`signal`, your self-check in `result`)"
            + (f"; a validator other than you observes `{root_id}` against its checks and the parts' own, by itself."
               if engine.observes_by_itself(TaskId(str(root_id))) else
               f"; `{root_id}` is yours to PASS too, the validator observing the scope's top above it."))
        # …and the move itself, as every move's reply carries it: the go's alone had none, and a fresh client asked
        # `next_step` before its DELIVER to learn it (s23g4)
        out.update(_tools.next_for(engine, caller_id()))
    return out


def _no_place_at_the_go(engine: Engine) -> Optional[dict]:
    """The go refused where a role of the project works in a directory no delivery from it could be validated by
    (`unvalidatable`): never sessions paid for with no verdict possible. None: the go goes on."""
    if got := unvalidatable(engine, default_agents()):
        return {"refused": True, "error": "the go is refused: " + "; ".join(
            f"{aid} works in a directory no delivery is validated in — {why}" for aid, why in got)}
    return None


def _a_new_roots_go(engine: Engine, root_id: str, request: str, plan, spec, model, user_said: str,
                    assignee: Optional[str] = None, issuer: Optional[str] = None) -> Optional[dict]:
    """The one gate every new root's go passes, by any route (a plan file, a spec, a request): where the person's own
    agent holds the work in its chat (`holds_its_work`), a request with no model named is answered with the plan file to
    fill and no model called (`yours_to_write`); the go on a goal the person accepts (`Engine.goal_issuer`) is his,
    signed by his name — his page, or his agent logged in as him — and refused to any other under any record; one the
    system accepts for him is given by a connection under its own name too. Who signs is the login: his words with it
    (`user_said`) are recorded on the feed where given, never demanded (the author, 2026-12-04: «принимать по цитате —
    такого шага в каноне нет»). None: the go goes on."""
    if engine.graph.get_task(TaskId(root_id)) is not None:
        return None
    if (plan is None and spec is None and model is None and holds_its_work(engine, root_id, assignee)
            and str(request or "").strip()):
        engine.say_pending(root_id, "request", request)
        return yours_to_write(engine, request)
    if not signed_by_the_person() and engine.goal_issuer(
            _the_goals_holder(engine, assignee, by_the_planner(plan, spec)), issuer) == PERSON:
        raise ValueError(_tools.not_the_persons_go("auto_decompose"))
    # …before a model is called, or the acceptor and the words kept for the held go are written over
    why = engine.held_by_another(root_id)
    return {"root_id": None, "subtasks": [], "refused": True, "error": why, "reason": why} if why else None


def _the_goals_holder(engine: Engine, assignee: Optional[str], planners: bool) -> str:
    """Who holds a goal about to be started: the one the go names, else by the plan's author — the system's planner
    (`planners`): one of the project's executors, the system party issuing it (`Engine.del_at`); a plan handed in by
    hand: its caller."""
    return str(assignee or (engine.del_at(0, AgentId(SYSTEM)) if planners else None) or caller_id())


def by_the_planner(plan, spec) -> bool:
    """Is the plan a go is given on the system planner's — written by it now, from the request, or a file its review ran
    over (`reviewed`)? A spec or a file handed in is its caller's."""
    return spec is None and (plan is None or reviewed(plan))


REASSIGN, persons_move, signed_by_the_person = _tools.REASSIGN, _tools.persons_move, _tools.signed_by_the_person


def _the_persons_move(engine: Engine, tid, sig: str) -> Optional[dict]:
    """An issuer move on a node whose issuer is the person (`Engine.issued_by_the_person`), a verdict included, is
    whoever's is signed in as them, its content the signal's own (§11.3): the issuer accepts by the criteria, and no
    quote of the person is a step of the canon (his decision of 2026-12-04). Words sent beside it go on the feed, and are
    handed on with the act, {node, act, said}: said where the move lands (`engine.SAID_BESIDE`). Never refuses."""
    if not persons_move(engine, tid, sig) or ((p := CALLER.get()) is not None and p.a_page):
        return                          # …the person's own page making it: the move itself is their word
    if not (said := PERSONS_WORDS.get().strip()):
        return
    act = "verdict" if sig in (Verdict.PASS.value, Verdict.FAIL.value) else "answer"
    engine.emit_info(act, f"{tid}: {sig} on the person's words: «{said[:300]}»")
    return {"node": str(tid), "act": act, "said": said}


def _heard_at_the_go(engine: Engine, user_said: str, root_id, plan: Optional[str] = None) -> None:
    """Every go's words kept over its root (`Engine.say_pending`, the person's own act alone), pending until it lands — a
    second go's too (critic over 677b376) —, after his notes on the plan it is given on: said over the goal the plan is
    of, they are said of the root it makes, under the ids the file's reading names them by; over a standing node, whose
    own notes hold those ids, under the next."""
    engine.drop_the_gos_words(root_id)
    new = engine.graph.get_task(TaskId(str(root_id))) is None
    for n in _planning.notes_of(_artifact.parse(_planning.text_of(plan))["notes"]) if plan is not None else ():
        if n["his"]:
            engine.say_pending(root_id, "note", n["note"], n["id"] if new else engine.next_note(root_id))
    engine.say_pending(root_id, "go", user_said)


def recorded_at_the_go(engine: Engine, goal: str, user_said: str = "", root_id=ROOT_ID) -> dict:
    """What the person must hear at the go, as the graph read says it too: what of their repository the agents' copy lacks
    and the goal as given, verbatim, derived once and recorded with the project (`tools.at_the_go`); whether its work runs
    on this machine, by the one reading of the roster as published (`Workforce.runs_on_host`)."""
    said = {"not_imported": [], **_not_imported(engine), "goal_as_given": goal,
            **({"user_said": str(user_said).strip()} if str(user_said).strip() else {})}
    _tools.record_at_the_go(engine, root_id, said)
    return {"runs_on_host": engine.workforce.runs_on_host(), **said}


#: {the call's arguments: its writing} — a plan in flight, written for minutes in a thread of the server's while its call
#: answers at once: a call held that long held its client's turn, and the person with it. What it came to is kept on
#: disk (`decompose.kept`): the plan each project waits on, and every written answer by its handle.
_PLANNING: dict = {}
_PLANNING_LOCK = threading.Lock()


def _handle_of(key: tuple) -> str:
    return f"{key[0]}-{hashlib.sha1(repr(key).encode()).hexdigest()[:10]}"


class _Writing:
    """One plan being written: its handle and its answer to come."""

    def __init__(self, key: tuple):
        self.handle, self.answer = _handle_of(key), Future()


def _once(key: tuple, write, engine=None, ended=lambda: None) -> dict:
    """One writing of `write()` per `key` (`key[0]` the verb, `key[1]` the project), in a thread of the server's: a call
    while it runs answers `{writing: <handle>}`, one after it — or the verb with `writing=<handle>` — the written answer.
    A new plan asked for is the one its project waits on. An error is answered once and written again when asked again.
    `ended()` runs as its end is recorded, under the same lock: no reader sees the one without the other.
    On the CLI's direct path the writing is done in the call: no thread would outlive its process."""
    if _config_written_in_the_call.get():
        return answering(write)()
    handle, project = _handle_of(key), key[1]
    with _PLANNING_LOCK:
        _kept.sweep()
        if key not in _PLANNING and (out := _kept.answer(handle)) is not None:
            _kept.mark(project, handle, read=True)
            return dict(out)
        # …and a writing started anew is the record's anew, same handle or not: a re-ask after its failure or restart was
        # read kept `read` and the old error, and the plan written again was listed to no one (critic)
        if _kept.record(project, handle) is None or key not in _PLANNING:
            _kept.open_writing(project, handle, _slot(key))
        if started := key not in _PLANNING:
            w = _PLANNING[key] = _Writing(key)
            threading.Thread(target=contextvars.copy_context().run,
                             args=(_written_in_its_thread, key, w, write, engine, ended),
                             daemon=True, name=f"gfso-{key[0]}").start()
        return _answer_of(key, started)


def _slot(key: tuple) -> str:
    """What a writing supersedes when asked anew: the project's plan (`plan`, `refine_plan`), an authoring its node's."""
    return f"{key[0]}:{key[2]}" if key[0] == "auto_decompose" else "plan"


def _ends(project, handles) -> dict:
    """{handle: its state} of each writing of `handles` `project` waits on, a writing the server lost read `failed`."""
    with _PLANNING_LOCK:
        live, recs = {w.handle for w in _PLANNING.values()}, _kept.records(project)
    return {h: "failed" if r.get("state") == "writing" and h not in live else r.get("state")
            for h in handles if (r := recs.get(h))}


def _answer_of(key: tuple, started: bool = False) -> dict:
    """What a writing in memory answers now (called under `_PLANNING_LOCK`): `{writing}` while it runs, else its error,
    answered once."""
    w = _PLANNING[key]
    if not w.answer.done():
        return _being_written(w.handle, key[1], started)
    del _PLANNING[key]
    _kept.mark(key[1], w.handle, read=True)
    return dict(w.answer.result())


def _by_handle(handle: str, project, read: bool = True) -> dict:
    """The writing `handle` names, answered as its own call again would be: no second writing, whatever drifted. Not
    `read`: as it stands, marked as read by no one (a wait carrying it)."""
    with _PLANNING_LOCK:
        if (key := next((k for k, w in _PLANNING.items() if w.handle == handle), None)) is not None:
            w = _PLANNING[key]
            return _answer_of(key) if read or not w.answer.done() else dict(w.answer.result())
        if (out := _kept.answer(handle)) is not None:
            if read:
                _kept.mark(project, handle, read=True)
            return dict(out)
        rec = _kept.record(project, handle)
        if rec and rec.get("state") in ("failed", "writing"):
            if read:
                _kept.mark(project, handle, read=True)
            return {"refused": True, "error": rec.get("error") or "its writing was lost when the server restarted: "
                                                                   "ask for it anew"}
        return {"refused": True, "error": f"no plan is being written or kept as {handle!r}: one is kept until read, "
                                          f"and {_kept.KEPT_S // 60} minutes after; ask for it anew"}


def said_a_plan(project, out: dict) -> None:
    """A reply carried `out` (`next_steps`) to the one who asked: the plan written or failed in it is said."""
    plans = out.get("plans") or {}
    for h in (plans.get("written") or []) + (plans.get("failed") or []):
        told(project, h)


def told(project, handle) -> None:
    """The plan `project` waits on has been said — a wait ended on it, or a chat's reply carried it: it ends no later
    wait and stays listed until read."""
    with _PLANNING_LOCK:
        _kept.mark(project, handle, told=True)


def _written_in_its_thread(key: tuple, w: _Writing, write, engine, ended) -> None:
    """Write one plan, marked in flight under its project (`engine`; none: `write` marks itself), so a reconcile from
    another session does not restart under it; what it came to is kept: the answer by its handle, and the state of the
    plan its project waits on."""
    with flight(key[0], engine, ROOT_ID) if engine is not None else nullcontext():
        out = answering(write)()
    with _PLANNING_LOCK:
        try:
            if "error" in out:
                _kept.mark(key[1], w.handle, state="failed", error=str(out["error"])[:2000])
            else:
                _kept.keep_answer(key[1], w.handle, out)
                _kept.mark(key[1], w.handle, state="written")     # …or let go, its project waiting on another now
                _PLANNING.pop(key, None)
        finally:      # …its end unkept (a store that cannot be written), still answered in memory and its claim let go
            w.answer.set_result(out)
            ended()


#: how long a writing takes, by its verb, as its answer says it
_HOW_LONG = {"plan": "about 3–8 minutes on a small task", "refine_plan": "2–3 minutes",
             "auto_decompose": "minutes; its subtree is held meanwhile"}


def _being_written(handle: str, project, started: bool) -> dict:
    """The answer while a plan is written: the facts of its writing, and how its agent learns it is written."""
    verb = handle.rsplit("-", 1)[0]
    return {"writing": handle, "started": started,
            "say": (f"The plan is being written ({_HOW_LONG.get(verb, 'minutes')}"
                    f"): `{verb}(writing=\"{handle}\")` answers it once written, and `next_steps` names it under "
                    f"`plans`. " + how_it_is_waited(project, "it is written"))}


def plans_of(project) -> dict:
    """The writings `project` waits on, as `next_steps` names them: `writing`; `written` or `failed`, not yet said (either
    ends a wait); `unread`, said and not read. A writing the server lost at a restart is `failed`."""
    out: dict = {}
    with _PLANNING_LOCK:
        live = {w.handle for w in _PLANNING.values()}
        for h, rec in _kept.records(project).items():
            if rec.get("read") or rec.get("state") == _kept.SUPERSEDED:
                continue
            state = rec.get("state") if rec.get("state") != "writing" or h in live else "failed"
            out.setdefault("writing" if state == "writing" else "unread" if rec.get("told") else state, []).append(h)
    return {"plans": out} if out else {}


def plan(engine: Engine, request: str = "", model: Optional[str] = None, executor: Optional[str] = None,
         depth: int = 1, review_model: Optional[str] = None, writing: Optional[str] = None,
         plan: Optional[str] = None, root_id: str = ROOT_ID) -> dict:
    """Author a plan for `request` WITHOUT a project: the plan file (`.gfso`) — the goal, the split with its criteria,
    pinned checks, mappings, dependencies and register, the Level-2 review over it — for the customer to read whole.
    Nothing executes and no project is made. Answers at once: `{writing}` while it is written (about 3–8 minutes on a small
    task), and `plan(writing=<handle>)` (or the same call again), once written, holds the file's whole `text` beside its
    `path`, unless it is longer than PLAN_TEXT_MAX characters. Send a note with `refine_plan`; give the go with
    `auto_decompose(plan=<path>)`, which builds the project from the file as it stands. `executor` names the registered
    executor whose session the fit of each part is estimated against. `plan` hands in a file written elsewhere — the one a
    chat holding its own work filled with the person — to be shown before the go, as a file the system writes is:
    no model is called. `root_id`: the node the go will build under — in a mode scope, the node the person asks on."""
    if writing:
        return _by_handle(writing, engine.project_name)
    if plan is not None:
        return handed_in(engine, plan, root_id)
    if not str(request or "").strip():
        return {"refused": True, "error": "plan needs the request, or `writing=<handle>` to read one being written"}
    # …the person's request as they asked it, quotable whatever the plan's `goal` comes to say: the file is the agent's
    # (`Engine.say_pending` keeps it only where he signs it), said once the goal it asks for is posed: this call polls
    engine.say_pending(root_id, "request", request)
    if model is None and holds_its_work(engine, root_id):
        return yours_to_write(engine, request, root_id)
    model = model or engine.planner_model()
    # …the fit estimated against WHO WILL DO the parts (§3.7: a leaf is within its holder's κ): the executor the go hands
    # the root's children to, as `auto_decompose` defaults it, or no one's but a chat's own (critic)
    if (scope := engine.scope_at(root_id)) is not None:
        executor = _childrens_executor(engine, root_id, scope["holder"], executor, scope["holder"])
    elif not holds_its_work(engine, root_id):
        try:
            root = AgentId(_the_goals_holder(engine, None, True))
            kid = engine.del_at(1, root)
        except ValueError:          # no executor the mode could hand the parts to: the go refuses that, not the plan
            root = kid = None
        # …ONE RULE WITH THE GO: the parts placed where the go would hand them, or the plan is placed for one session and
        # its parts run in another (critic)
        executor = executor or (str(kid) if kid is not None else None)
    if executor:
        # …held by the user-agent, its parts run in its hands' session where it dispatches, as the go estimates
        executor = None if str(executor) == caller_id() else executor
    # …the goal as the project's root will hold it — with the documents it names written under it, as the go would add
    # them — so the plan and its review are written against the contract the work will run on (critic)
    with turn(engine):
        docs = _documents_named(engine, request or "")
    request = (request or "") + _under_the_goal(docs)
    # …kept apart by the goal they were written under: a document's own `## ` heading reads as a boundary in the text
    _kept.keep_documents(request, docs)

    def write() -> dict:
        """The file written and kept, or why not."""
        try:
            with turn(engine):
                text = _planning.author(request, model, engine.workforce.executor_session(executor) if executor else "",
                                        depth, review_model or engine.system_model(), emit_cb(engine, "plan"),
                                        execution=turns_execution(engine), ledger=engine.record_llm_usage)
        except NoPlan as no:
            return {"error": _no_plan(no, "plan")}
        return _shown(engine, _plan_written(text, engine.graph))
    return _once(("plan", engine.project_name, request, model, executor, depth, review_model or engine.system_model()),
                 write, engine)


def handed_in(engine: Engine, plan: str, root_id: str = ROOT_ID) -> dict:
    """A plan file handed in before the go (`plan(plan=)`): kept as the project's written plan, so its page shows it as it
    shows one the system wrote (`written_plan`: its parts, what the go would refuse), and told on its feed — the file a
    solo chat filled reached the system only at its go, and the person's page showed nothing before (ui). No model."""
    text = _planning.text_of(plan)
    try:
        p = _artifact.parse(text)
    except ValueError as e:
        return {"refused": True, "error": f"the plan file does not read: {e}"}
    refused = [*((off,) if (off := off_its_contract(engine, p["spec"], root_id)) else ()),
               *_decompose.go_refusals(p["spec"], p["goal"], review=p["review"])]
    out = {"path": str(_planning.kept(text)), "chars": len(text), "parts": [s["id"] for s in p["spec"].get("subtasks") or ()],
           "refused_by_the_go": refused,
           "say": ("The go refuses this file as it stands: repair the points of refused_by_the_go in it and hand it in "
                   "again." if refused else
                   "It is on the person's page now. Show them its criteria and checks too; once they agree, "
                   + _the_go_on_it(engine, root_id, "path"))}
    return _shown(engine, out)


def holds_its_work(engine: Engine, node=None, holder: Optional[str] = None) -> bool:
    """Does an agent hold and perform this work in its own chat? Then the plan's content is its own, written with the
    person (§4.5: a split's content is its author's; §11.5: its executor may author it in performing it), and the
    system's planner is not asked: on a fresh solo run it wrote for 10 of 18 minutes, turning 3 asked requirements into 9
    criteria and a suite nobody asked for (s20g1). Read off the work's holder — `node`'s, else the one the go names
    (`holder`), else the caller — working in a chat (`in_chat_names`: its own connection took its name, §10.4), never
    off a record."""
    t = engine.graph.get_task(TaskId(str(node))) if node is not None else None
    return str(t.assignee if t is not None else holder or caller_id()) in in_chat_names(engine.graph)


#: the plan file a scope's holder fills at its top (`yours_to_write`): the contract its issuer set, and the parts to add
YOURS_ONTO = """format = "gfso-plan/1"
goal = {goal}

[plan]
name = ""

# {node}'s contract as its issuer, the person, set it: the split maps onto these criteria and re-authors none — keep
# them as they stand; they change only by his revision from his page.
{criteria}
# Parts ([[plan.subtasks]], with [[plan.mappings]] onto the criteria above and accepted_risks):
# https://github.com/Kirill-Shokhin/GFSO/blob/main/docs/PLAN_FORMAT.md
"""

#: the plan file a solo in_chat agent fills with the person: every field left empty is refused by the go's reading (`form`)
YOURS = """format = "gfso-plan/1"
goal = {goal}

[plan]
name = ""

# One criterion per thing the person asked for, in their words; nothing they did not ask. Each carries a check fixed
# now: a command someone else can run on the result and what it must print. exact = true: `expect` IS that output, its
# very text (spacing loose), compared by running it — never a description of it; false: a part of what a passing run
# prints, the system's run failing the check where it prints no such part. Where no command decides it, write
# `procedure = "…"` instead of command/expect/exact: the checker performs those words, the system never runs them. A check that already holds before any work (a suite that must stay green)
# also carries `mutation = "…"`: bash that breaks the base so it fails — the go runs it and refuses a check still holding.
# A command that runs only a script of its own, using the standard library alone, starts it `python3 -I -S {{inputs}}/judge.py`
# and names its other programs by the system's paths (`/usr/bin/diff`): what the delivery's build installed runs hooks in any other.
# Copy the block for the next criterion.
[[plan.root_criteria]]
name = ""
description = ""

[[plan.root_criteria.check]]
behaviour = ""
command = ""
expect = ""
exact = true

# Parts ([[plan.subtasks]], with [[plan.mappings]] and accepted_risks) only where one session cannot carry the whole:
# https://github.com/Kirill-Shokhin/GFSO/blob/main/docs/PLAN_FORMAT.md
"""


def maps_onto_its_contract(engine: Engine, node) -> bool:
    """Does a go on `node` map onto a contract it was given — a top whose packet its issuer, the person, formed (§10.1),
    the go not his own? Its holder's split there re-authors none of it (`held_contract`); it moves by his revision alone."""
    return engine.scope_at(node) is not None and engine.goal_top(node) and not signed_by_the_person()


def its_contract(engine: Engine, node) -> list[dict]:
    """The root criteria a plan at `node` stands on where a go maps onto its contract — that contract as issued, checks
    and all, as `held_contract` builds on it; [] elsewhere."""
    t = engine.graph.get_task(TaskId(str(node))) if maps_onto_its_contract(engine, node) else None
    return [] if t is None else its_criteria(t)


def off_its_contract(engine: Engine, spec: dict, node) -> Optional[str]:
    """Why a plan at `node` cannot go as it stands where a go maps onto its contract — its root criteria other than that
    contract, which the go would map onto in their place: checked against one contract and gone on another — or None."""
    if not maps_onto_its_contract(engine, node):
        return None
    key = lambda cs: sorted((str(c.get("name")), _decompose.criterion_key(c)) for c in cs)
    if key(spec.get("root_criteria") or ()) == key(its_contract(engine, node)):
        return None
    return (f"{node}'s criteria are its issuer's contract — the person's — and a split at it maps onto them as issued: "
            f"the file's root criteria must be exactly them (`plan(request=request, root_id='{node}')` hands them); they change "
            f"only by the person's revision from his page")


def _criteria_text(crits: list[dict]) -> str:
    """Root criteria as a plan file writes them."""
    q = lambda v: json.dumps(str(v or ""), ensure_ascii=False)
    return "\n".join(f"[[plan.root_criteria]]\nname = {q(c['name'])}\ndescription = {q(c['description'])}\n"
                     + "".join(f"\n[[plan.root_criteria.check]]\nbehaviour = {q(p.get('behaviour'))}\ncommand = "
                               f"{q(p.get('command'))}\nexpect = {q(p.get('expect'))}\nexact = "
                               f"{'true' if p.get('exact') else 'false'}\n"
                               + (f"bound_s = {json.dumps(p['bound_s'])}\n" if p.get("bound_s") is not None else "")
                               + (f"procedure = {q(p['procedure'])}\n" if p.get("procedure") else "")
                               for p in c.get("check") or ())
                     for c in crits)


def _the_go_on_it(engine: Engine, node, path: str) -> str:
    """The go on a plan file at `node`, as its answer tells the caller: at a node that stands, the holder's own split under
    it (`root_id`); for a new goal, the person's act — or, where the caller works in no chat, its own go."""
    if engine.graph.get_task(TaskId(str(node))) is not None:
        return f"give the go under it: `auto_decompose(plan={path}, root_id='{node}')`."
    if holds_its_work(engine, node):
        return f"the go is theirs: {_tools.his_go()}."
    return f"give the go: `auto_decompose(plan={path})`."


def yours_to_write(engine: Engine, request: str, node=ROOT_ID) -> dict:
    """The answer of `plan` where the person's own agent holds the work (`holds_its_work`): no model is called — the file
    to fill with the person, the goal in their words, and how its go goes. At a contract given (`maps_onto_its_contract`)
    the file's root criteria ARE that contract, and its holder adds the parts mapped onto them."""
    goal = json.dumps(str(request).strip(), ensure_ascii=False)
    if crits := its_contract(engine, node):
        return {"yours": True, "text": YOURS_ONTO.format(goal=goal, node=node, criteria=_criteria_text(crits)),
                "say": f"No model writes this plan, and its root criteria are {node}'s contract as its issuer, the "
                       f"person, set it: keep them as they stand, and add the parts that carry them, each mapped onto "
                       f"them. Hand it in, `plan(plan=<the text>, root_id='{node}')`, and give the go, "
                       f"`auto_decompose(plan=<its path>, root_id='{node}')`: the split is yours, no words of theirs "
                       f"owed. A change of those criteria is the person's revision, from his page."}
    return {"yours": True, "text": YOURS.format(goal=goal),
            "say": "No model writes this plan: you hold the work, so its criteria are yours, written with the person. "
                   "Fill `text`: each thing they asked for as a criterion with its check, nothing they did not ask; a "
                   "piece one session carries has no parts. Hand it in, `plan(plan=<the filled text>)`: it goes on "
                   "the person's page and says what the go would refuse. Show them the criteria and checks; once they "
                   f"agree, {_the_go_on_it(engine, node, '<its path>')} "
                   "The system then fixes those checks in the graph before any work, and a validator other than you "
                   "signs the root against them. `plan(request=request, model=...)` has the system write it instead."}


def refine_plan(engine: Engine, plan: str = "", note: str = "", model: Optional[str] = None,
                review_model: Optional[str] = None, writing: Optional[str] = None) -> dict:
    """The customer's note on a plan file (a path or the text), 2–3 minutes, on something about the person's result: one
    refine round with the note as its finding, by
    `model` (an older one may be named), and the review run again. The new file carries the note with its answer —
    what the round changed in the plan, read off the plan itself, and the answer holds it as `plan`'s does. The old file
    stays as it was; the call answers at once, as `plan`'s does, and `refine_plan(writing=<handle>)` reads it. A round
    its answer marks NOT ANSWERED — the review still finds open the root criterion the note named, or one the round
    added — spent no note: refine again with it."""
    if writing:
        return _by_handle(writing, engine.project_name)
    if not plan or not note:
        return {"refused": True, "error": "refine_plan needs the plan and the note, or `writing=<handle>` to read one"}
    if no := _answered(plan, engine.graph):
        return no
    model = model or engine.planner_model()

    def write() -> dict:
        """The refined file written and kept, or why not."""
        try:
            # …the review is the system's, on its model: a planner named stronger authors, it does not also review (critic)
            with turn(engine):
                text = _planning.refine(_planning.text_of(plan), note, model, review_model or engine.system_model(),
                                        emit_cb(engine, "plan"),
                                        execution=turns_execution(engine), ledger=engine.record_llm_usage)
        except NoPlan as no:
            return {"error": _no_plan(no, "refine_plan")}
        except (ValueError, OSError) as e:
            return {"error": str(e)}
        return _shown(engine, _plan_written(text, engine.graph))
    return _once(("refine_plan", engine.project_name, plan, note, model, review_model or engine.system_model()), write,
                 engine)


def _answered(plan: str, graph=None) -> Optional[dict]:
    """The refusal of a round over a file whose note is answered and whose go is not refused: three rounds of notes on a
    plan with nothing undecided took 8:28 of a 17-minute run and left it worse, undecided 0→1→8→3 (fresh client,
    2026-11-09). A round its answer marks NOT ANSWERED, or a file the go refuses or is held on, is still the round's to repair."""
    try:
        p = _artifact.parse(_planning.text_of(plan))
    except (ValueError, OSError):
        return None                     # …the round's own reading says why it cannot read the file
    # …the person's own note on what the file lists of his goal is never refused: it is the move the file names for him
    if signed_by_the_person() and any(_of_the_goal(p).values()):
        return None
    if not any("NOT ANSWERED" not in str(n.get("answer", "")) for n in p["notes"]) or \
            holds_the_go(plan, graph) or _decompose.go_refusals(p["spec"], p["goal"]):
        return None
    return {"refused": True, "error": "this plan already carries an answered note, and the go takes it as it stands: "
                                      "give the go (`auto_decompose(plan=path)`) and tell the person in one line what "
                                      "stays open; a point of their own goes into a new plan, `plan(request=request)` with "
                                      "their words"}


def _no_provider_answer(subtasks, stats, spec) -> dict:
    """The `error` of a decomposition that built nothing while no model answered — the provider's, not the goal's; a
    plan handed in calls no model by design."""
    return ({"error": "no subtasks were produced and the model completed no call — the LLM provider answered nothing "
                      "(unreachable, or not authenticated; see the server log). A fact about the provider, not about "
                      "the goal."} if not subtasks and not stats and spec is None else {})


def open_at_the_go(plan: str) -> list[str]:
    """What the plan's own review left open when the go was given: each criterion its children were assessed not to
    secure (`insufficient`), or were not assessed on (`uncertain`). The go runs the plan as it stands (the gate off
    under it, its review in the file), so each goes in carrying its FM-1.d (§11.5): the root's checks still decide the
    result, but a failure there names no part. Said, never silent — a tester's run started on two such criteria with
    nothing said, and its failures pointed nowhere."""
    review = _artifact.parse(_planning.text_of(plan)).get("review") or {}
    lines = [x.strip() for x in str(review.get("semantic_findings") or "").splitlines()]
    return [x[:300] for x in lines if x.startswith(("[insufficient]", "[uncertain]"))]


def _the_planners(plan: str) -> bool:
    """Does the file carry a `[review]` such as the system's planner writes into its own (`artifact.render`)? Unmarked
    (`reviewed`), that review did not read this text — which proves no one's authorship."""
    return bool(_artifact.parse(_planning.text_of(plan)).get("review"))


def reviewed(plan: str) -> bool:
    """Was the system's own Level-2 review run over exactly this file (`planning.mark_reviewed`, at its writing)? A
    `[review]` line is no such record; a file its customer wrote is reviewed in the project as any other split."""
    return _planning.was_reviewed(_planning.text_of(plan))


def _the_go(engine: Engine, plan: str, request: str, spec, root_id=ROOT_ID, open_plan: bool = False) -> tuple[str, dict]:
    """The goal and the plan a plan file holds, for the go on `root_id` — refused beside a second plan or another goal,
    and at a contract given, off it (`off_its_contract`). A file the system's planner wrote that the admission refuses is refused
    here with the lift that is one: its planner mends it by a note, and to hand it in open is none (§12.16 (ii))."""
    if spec is not None:
        raise ValueError("auto_decompose: pass the plan file (`plan`) or a spec (`spec`), not both")
    p = _artifact.parse(text := _planning.text_of(plan))
    if off := off_its_contract(engine, p["spec"], root_id):
        raise ValueError(f"auto_decompose: {off}")
    if ((at := _kept.written(engine.project_name)) or {}).get("text") != text:
        _shown(engine, {"path": str(_planning.kept(text))})     # …a go on a text not shown is shown, as it is built
    if (request or "").strip() and request.strip() != p["goal"].strip():
        raise ValueError("auto_decompose: `request` differs from the goal the plan file answers — the go builds "
                         "the plan for its own goal; leave `request` out, or plan the new goal anew")
    if _the_planners(plan) and not open_plan and (wrong := _decompose.go_refusals(p["spec"], p["goal"], review=p["review"])):
        raise ValueError("the plan is refused as it stands — " + " | ".join(wrong)
                         + f". `refine_plan(plan={_planning.kept(text)}, note=<these>)` has the system's planner repair it")
    # …its review ran where it was written and its customer read it: a second one, over the same file, was minutes and
    # one more round of findings before any work (critic: no row ever ran this; every row of a plan handed in had the
    # gate off, as `set_mode` says of a plan verified where it was authored). And not closed after its build, for the
    # system wrote it (`auto_decompose`): a check of its own that contact refutes is repaired, where a closed plan spun on
    # a true CHALLENGE, its issuer's right answer thrown away 29 times, 27 min (tracker, 2026-11-03; the author:
    # «подчинять систему безоговорочно этому плану нельзя, он может быть сильным но не идеальным»). `spec` stays closed.
    return p["goal"], p["spec"]


#: The longest plan text an answer holds: a read of the file lies outside the person's folder, and a fresh client's auto
#: mode stopped there on a prompt, with no one present before the go (measured). Past this, `path` stands alone. The room
#: the MCP door declares (`ANSWER_ROOM`) replaces the client's token cap for the text, so the bound is that room, its JSON
#: escaping spared: at 80,000 a coreutils plan (88–105k) and a compiler's (to 279k) went by path (2026-11-05, 11-11).
PLAN_TEXT_MAX = 400_000


def _plan_written(text: str, graph=None) -> dict:
    """The plan file kept under the state directory by its content, with what the customer reads first and, last in the
    answer, the file's text to read it by. The text only reads: the note and the go take the file."""
    path = _planning.kept(text)
    _planning.mark_reviewed(text)
    p = _artifact.parse(text)
    r = p["review"]
    undecided = len(r.get("undecided_obligations") or ())
    deferred = [s["id"] for s in p["spec"].get("subtasks") or () if s.get("split_after")]
    # …WHAT THE GO WILL REFUSE, said now: the authoring's repair rounds can end with the file still refused, and the
    # customer read 40 minutes of plan, gave the go and met the refusal (c_compiler, 2026-11-11)
    refused = _decompose.go_refusals(p["spec"], p["goal"], review=r)
    goals = {k: v for k, v in _of_the_goal(p).items() if v}
    his = _his_command(r, p["spec"], p["notes"])
    command = f" Tell them: {' '.join(his[_planning.HIS_COMMAND])}" + ("" if _answered(text, graph) else
                                                " A note can name the command to check by.") if his else ""
    held = list(holds_the_go(text, graph))
    cut = _decompose.cuts_told(r, p["spec"].get("subtasks"), bool(held)) + goal_told(goals.get(GOAL_CUTS) or [], goals.get(GOAL_KEPT) or [])
    if refused:
        # …a refined file still refused goes to the person, never into a loop
        return {"path": str(path), "chars": len(text), "refused_by_the_go": refused,
                "say": (f"Do not give the go on this file: it refuses it as it stands ({len(refused)} point(s)), after "
                        "a round of notes. Write to the person in one line that this round left the plan "
                        "unrunnable, naming the first points of refused_by_the_go; a file of this plan the go took "
                        "before the note still stands, and its go is theirs to give." if p["notes"] else
                        "Do not give the go yet, and write to the person in one line that the plan needs one more round: "
                        f"the go refuses it as it stands ({len(refused)} point(s)). Send them as the note: "
                        "`refine_plan(plan=path, note=<the points of refused_by_the_go>)`, then read the new file.") + cut + command,
                **his, **goals, **({"text": text} if len(text) <= PLAN_TEXT_MAX else {})}
    pins, told = r.get(_planning.PINS) or {}, _told_of_the_plan(p)
    # …what the pins did over the base, said where the customer reads first: a pin no work can run is a note, and pins
    # never run pass no one silently
    nr, cannot = told["not_run"], len(told["cannot_run"][1:])
    pinned = f" {nr[0]}" + (f" (and {len(nr) - 1} more, review.{_planning.PINS})" if len(nr) > 1 else "") + "." if nr else ""
    # …and what the plan demands that the person never asked, by rule: the system's own, theirs to keep or strike
    beyond = told["beyond"][1:]
    unasked = (f" {told['beyond'][0]} (review.{_planning.BEYOND}) — name each to them; a note strikes any they do not want."
               if beyond else "")
    contact = at_contact(r)
    return {"path": str(path), "chars": len(text), "parts": [s["id"] for s in p["spec"].get("subtasks") or ()],
            "undecided_obligations": undecided, **contact,
            **({_planning.PINS: {**pins, **({"not_run": nr} if nr else {}), **({"cannot_run": len(pins["cannot_run"])} if "cannot_run" in pins else {})}}
               if pins else {}),
            **({_planning.BEYOND: beyond} if beyond else {}), **his, **goals,
            "covered": r.get("semantic_covered"), "notes": len(p["notes"]),
            "how_to_read": "read `text` whole, the file at `path` if there is none (the [inputs] at its end are the "
                           "checks' files, named by hash); "
                           "a check whose `expect` its command cannot print will fail correct work: that is a note. "
                           "A note → refine_plan(plan=path, note=note); the go → auto_decompose(plan=path)",
            "say": "Write to the person now, before any other call: it splits into "
                   f"{', '.join(s['id'] for s in p['spec'].get('subtasks') or ()) or 'one piece of work'}; "
                   f"{undecided_count(r)}; "
                   + (f"{len(deferred)} part(s) ({', '.join(deferred)}) are split only once the parts they consume are "
                      f"accepted — made with those results in hand, their split rounds run after them and lengthen "
                      f"the run; " if deferred else "")
                   + "and any "
                   "decision in the file they never asked for." + (f" {contact['at_contact_note']}" if contact else "") + cut + unasked + command + pinned + " " + _after_the_plan(undecided, p["notes"], cannot, held),
            **({"text": text} if len(text) <= PLAN_TEXT_MAX else {})}


def _told_of_the_plan(p: dict) -> dict:
    """What the review of the plan `p` (`artifact.parse`) says in words that is true of its file as it stands, for the answer
    that hands the plan over and for its page alike: each a list of lines, [] for none — the checks whose text bash refuses
    and the criteria nobody asked for, each under the sentence that says what they are; why checks were not run. What the
    go refuses is `go_refusals`' to say, never foretold here."""
    pins = p["review"].get(_planning.PINS) or {}
    texts = pins.get(_decompose.REFUSED_TEXTS)         # …a hand may have edited it: no table is none
    refused = _decompose.PinsOnTheBase.still_refused(texts if isinstance(texts, dict) else {}, p["spec"])
    beyond = _decompose.still_beyond(p["review"].get(_planning.BEYOND) or [], p["spec"], p["goal"])
    return {"cannot_run": [_text_refused(len(refused)), *refused] if refused else [],
            "beyond": [f"{len(beyond)} criterion(s) state nothing their request asks: the system's own requirements, not "
                       "theirs", *beyond] if beyond else [],
            "not_run": _decompose.not_run_before_the_go(pins)}


def _of_the_goal(p: dict) -> dict:
    """What repairs took from the goal's criteria and which of its lines were kept against one, of the plan `p`
    (`artifact.parse`) as it stands, for the answer that hands it over and its page alike."""
    cuts = GoalCuts(p["review"], goal=p["spec"])
    return {GOAL_CUTS: cuts.entries(p["spec"]), GOAL_KEPT: cuts.kept_lines(p["spec"])}


def _unread_told(plan: str, graph=None) -> str:
    """What of the plan file's review was not read, where its go is held on that (`holds_the_go`), and the person's move that
    has it read again, in one sentence of theirs; "" elsewhere. The go reads none of it anew (`_the_files_review`): a
    note's round does. Of a plan the admission refuses (`NOT_READ`) no reading was asked for, and the go's refusal says so."""
    review = _artifact.parse(_planning.text_of(plan))["review"]
    if NO_VERDICT not in holds_the_go(plan, graph) or NOT_READ in review:
        return ""
    unread = review.get("unread")
    what = f"In its review, {_critic_runner.unread_said(unread)}" if unread else "Its review could not be had"
    return f"{what}; a note on the plan has it read again."


def _text_refused(n: int) -> str:
    """What is known of `n` flagged checks before the go."""
    return f"bash refuses the text of {n} pinned check(s)"


def _his_command(review: dict, spec: dict, notes=()) -> dict:
    """How the checks of the plan `spec` stand to the command the person starts the result by, under its key of an answer
    (`his_command.told`), off the reading of their words its `review` holds and its `notes`; {} with nothing to say. Made when an answer
    is, so no edit of the file leaves it stale."""
    last = _planning.notes_of(notes)[-1:]
    lines = command_told((review.get("goal_reading") or {}).get("sentences"), spec, last[0]["id"] if last else "")
    return {_planning.HIS_COMMAND: lines} if lines else {}


#: what the person hears first wherever this project's work will run on this machine (`Workforce.runs_on_host`)
ON_HOST = ("First: this project's work runs on this machine, outside Docker, as the person, and stays off their "
           "branches. ")


def _shown(engine: Engine, out: dict) -> dict:
    """A plan file written is its project's to show: kept as the one its page shows (`written_plan`), told on its feed,
    and its page opened, as the go opens it — the person read a plan only in the client's words (s17b: the core
    criterion left the plan unsaid) — save in a chat that holds its work, whose file the person fills in it."""
    if path := out.get("path"):
        if engine.workforce.runs_on_host():
            out["say"] = ON_HOST + out.get("say", "")
        _kept.wrote(engine.project_name, path)
        engine.emit_info("plan_written", f"the plan is written: {path}")
        if not holds_its_work(engine):
            open_the_page(engine.project_name)
    return out


def _given_at(engine: Optional[Engine], at: dict) -> Optional[float]:
    """When a go was given on the plan file last written — read off what the go itself records, no flag of its own (ui
    critic: a flag read "not given" on every record written before it, and a re-handed text reset it): the root heard
    this text at a go (`hear(root, "plan", …)`), or the file is older than the root, its go having made it. None: the
    file awaits its go. Heard at any node: in a mode scope the go is given on the person's ask, below the root."""
    root = engine and engine.graph.get_task(TaskId(ROOT_ID))
    if root is None:
        return None
    text = "\n".join(x for x in at["text"].splitlines() if not x.lstrip().startswith("#"))
    heard = any(h.get("act") == "plan" and str(h.get("said", "")).strip() == text.strip()
                for t in engine.all_tasks() for h in heard_on(engine.graph, t.id))
    return at["at"] if heard or at["at"] <= root.created_at.timestamp() else None


def written_plan(project, engine: Optional[Engine] = None) -> dict:
    """The plan file last written for `project`, as its page shows it before the go (`GET /api/plan`); {} for none."""
    if not (at := _kept.written(project)):
        return {}
    text = at["text"]
    try:
        p = _artifact.parse(text)
    except ValueError:                  # …a kept file that no longer reads is gone as far as its reader can tell
        return {}
    spec, r = p["spec"], p["review"]
    return {"path": at["path"], "written_at": at["at"], "given_at": _given_at(engine, at), "goal": p["goal"],
            "executor": p["executor"],
            "parts": [{"id": s["id"], "name": s.get("name", ""), "description": s.get("description", ""),
                       "criteria": [c["name"] for c in s.get("criteria") or ()],
                       "split_after": list((s.get("split_after") or {}).get("after") or ())}
                      for s in spec.get("subtasks") or ()],
            # …each with its words and its checks, so the page shows what the person agrees to before the go (ui)
            "root_criteria": [{"name": c["name"], "description": c.get("description", ""),
                               "check": [{**{k: x.get(k, "" if k != "exact" else False)
                                             for k in ("behaviour", "command", "expect", "exact")},
                                          **({"bound_s": x["bound_s"]} if x.get("bound_s") is not None else {}),
                                          **({"procedure": x["procedure"]} if x.get("procedure") else {})}
                                         for x in c.get("check") or ()]}
                              for c in spec.get("root_criteria") or ()],
            "deps": [[d["from"], d["to"]] for d in spec.get("deps") or ()],
            "open": open_at_the_go(text), "taken_back": r.get("taken_back") or [], **_of_the_goal(p),
            "refused_by_the_go": _decompose.go_refusals(spec, p["goal"], review=r), **{_planning.HIS_COMMAND: [], **_his_command(r, spec, p["notes"])},
            "undecided": len(r.get("undecided_obligations") or ()), "undecided_told": undecided_count(r),
            "undecided_named": undecided_named(r), "unread_told": _unread_told(text, engine and engine.graph),
            "at_contact": at_contact(r).get("at_contact") or [], **_told_of_the_plan(p),
            "notes": [{"note": n.get("note", ""), "answer": n.get("answer", "")} for n in p["notes"]],
            "documents": _kept.documents(p["goal"])}


def _after_the_plan(undecided: int, notes: list, cannot: int = 0, held: list = ()) -> str:
    """What the customer does with a plan just read. A plan with nothing undecided went through three rounds of notes on
    points the person never raised, 8:28 of a 17-minute run, and came out worse, undecided 0→1→8→3 (fresh client, 2026-11-09).
    A note whose round its answer marks NOT ANSWERED is not spent (`planning.still_open`): told "answered", the customer
    gave the go on a plan its own review held open on the very criterion the round added (2026-11-13). A pinned check
    whose text bash refuses (`cannot`), left by the authoring's repair, is open like an undecided obligation — and the one
    a note surely repairs: told "nothing is undecided", the go met it (s16b). `held`: the findings its go will be held on
    (`holds_the_go`) — no run is promised over them."""
    go = "give the go, `auto_decompose(plan=path)`; the work then runs unattended: a few minutes on a small task, hours on a large one, say so."
    pins = (f"{_text_refused(cannot)}: review.{_planning.PINS}.cannot_run names each, with "
            "bash's words; a note naming them repairs them. " if cannot else "")
    if held:
        why, note = (("could not be had", "'read it again'") if held == [NO_VERDICT] else
                     (f"left {len(held)} finding(s) open", "<the open lines of its [review]>"))
        return (f"{pins}Its review {why}, so the go is held until that is answered: `refine_plan(plan=path, note={note})`, "
                "then read the new file; or the person answers it on the go they give.")
    if notes and "NOT ANSWERED" in str(notes[-1].get("answer", "")) and any(
            "NOT ANSWERED" not in str(n.get("answer", "")) for n in notes[:-1]):
        return (pins + "The last note was NOT ANSWERED, and an earlier one was answered: another round is refused on "
                "this file (`refine_plan` says so); tell the person in one line what stays open, and " + go)
    if notes and "NOT ANSWERED" in str(notes[-1].get("answer", "")):
        return (pins + "The last note was NOT ANSWERED (its answer says what stays open): it is not spent — refine again "
                "with it, sharper, or with a stronger `model`; or tell the person in one line what stays open, and " + go)
    if notes:
        # …the one round is spent: the pins stand flagged, never a second note invited (critic)
        stand = (f"{_text_refused(cannot)} (review.{_planning.PINS}.cannot_run): they stand flagged — the person edits the file, or plans anew; "
                 "say so in one line. " if cannot else "")
        return f"{stand}The note is answered: what stays open goes to them in one line, and {go}"
    round_ = "a `refine_plan` (2–3 minutes), only for something about the person's result; the rest goes to them in one line."
    if cannot:
        return f"{pins}That is the round: `refine_plan(plan=path, note=<them>)`, then read the new file. Then {go}"
    return (f"Nothing is undecided: {go} A note, if any: {round_}" if not undecided
            else f"An open line alone is no reason for a round: {round_} Then {go}")


@functools.wraps(_tools.create_task)
def create_task(*a, **kw):
    """`gfso.tools.create_task`; the call that makes the root by hand (MANUAL) says what the agents' copy lacks too
    (`_not_imported`), as `auto_decompose` does where it authors the root."""
    at = inspect.signature(_tools.create_task).bind(*a, **kw).arguments
    out = _tools.create_task(**at)
    made_root = isinstance(out, dict) and "error" not in out and not at.get("parent_id")
    return {**out, **_not_imported(at["engine"])} if made_root else out


# …its arguments as the verb's own, so the door's lock reads `parent_id` and `agent` (bound as `*a, **kw` it read none)
create_task.__signature__ = inspect.signature(_tools.create_task)


def _not_imported(engine) -> dict:
    """What of the user's repository the agents' copy lacks (`left_out`), said in the answer of the call that starts
    the work — the import itself runs at a container's first start or on the root's thread, whose log no agent reads."""
    ex = _act_s_execution(engine)
    return {"not_imported": said} if isinstance(ex, ContainerExecution) and (said := left_out(ex.volume.base)) else {}


# The COMPLETE transport registry: structural surface + the LLM verbs. Binding layers use THIS.
def _tracked(name, fn):
    """The three verbs that spawn a model and run for minutes announce themselves in INFLIGHT, so a
    reconcile from another session can see the server is busy and decline to restart it — each
    under the project and node it works on, which the verb's own arguments name."""
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def wrapper(*a, **kw):
        """Run the verb while it is marked in flight, so a second call can be refused."""
        at = sig.bind_partial(*a, **kw).arguments
        with flight(name, at.get("engine"), at.get("task_id") or at.get("root_id", ROOT_ID)):
            return fn(*a, **kw)
    return wrapper


def _off_the_call(name: str, fn, lands):
    """`fn`, a verb that runs a model, at a door: run in a thread of the server's, as a plan is written (`_once`). What it
    answers within ANSWER_WITHIN_SECONDS is the call's answer — a refusal, a run already in flight, a short run —; past
    that the call answers that it runs, and where its result lands (`lands(engine, node)`), and the run goes on, in flight
    under its node (`flight`), an error it ends with unread said on the feed. A call held for minutes held its client's
    turn, and the person with it: the one wait on a run is the server's (`POST /api/wait`). On the CLI's direct path it
    runs in the call: no thread would outlive its process."""
    sig, answered = inspect.signature(fn), answering(fn)

    @functools.wraps(fn)
    def _call(*a, **kw):
        if _config_written_in_the_call.get():
            return fn(*a, **kw)
        at = sig.bind_partial(*a, **kw).arguments
        engine, node = at.get("engine"), str(at.get("task_id") or ROOT_ID)
        gone, out = threading.Event(), Future()
        _shown_until(kw, gone)

        def run():
            got = answered(*a, **kw)
            out.set_result(got)
            if gone.is_set() and isinstance(got, dict) and got.get("error") and engine is not None:
                engine.emit_info(name, f"{node}: {name} ended with no result: {str(got['error'])[:400]}")
        threading.Thread(target=contextvars.copy_context().run, args=(run,), daemon=True, name=f"gfso-{name}").start()
        try:
            return out.result(timeout=ANSWER_WITHIN_SECONDS)
        except TimeoutError:
            gone.set()
        said = lands(engine, node)
        return {"task_id": node, "running": name, **said,
                "waited": f"answered at {ANSWER_WITHIN_SECONDS:.0f} s, the run going on in the server",
                "say": f"`{name}` runs on in the server, past this call: {said['lands']}. "
                       + how_it_is_waited(engine.project_name if engine is not None else None, "it is yours to read")}
    return _call


def _shown_until(kw: dict, gone: threading.Event) -> None:
    """The door's progress (`_progress`) ends with its call: a run past it narrates to no one."""
    if (shown := kw.get("_progress")) is not None:
        kw["_progress"] = lambda msg: None if gone.is_set() else shown(msg)


def _written_past_its_call(fn):
    """`auto_decompose` at a door: an authoring from a request, or a refine, written in a thread of the server's through
    the plans' one channel (`_once`), its whole answer kept by its handle and `gfso wait` waking on it. Its subtree is
    claimed in the call, under the handle, and let go as the writing's end is recorded (`_once`), so from the call
    on a second authoring of that node is refused naming it (`being_rewritten`), a move in its subtree lands and the
    authoring's landing reads it off the log (`Authorings.landing`), and the frontier names it in flight. What it answers within
    ANSWER_WITHIN_SECONDS is the call's answer — a refusal, a short run —; past that `{writing}`. An answer that cannot be
    kept — the model's error, the run dead — is its handle's error, said on the feed. In the call: the CLI's direct path,
    a read by handle, the go on a plan written (`plan`, a closed `spec`) and the landing of a held act, which run no model."""
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def _call(*a, **kw):
        at = sig.bind_partial(*a, **kw).arguments
        if (_config_written_in_the_call.get() or at.get("writing") or at.get("plan") is not None
                or at.get("spec") is not None and not at.get("open_plan")
                or at.get("land") and _lands_a_held_act(at["engine"], str(at.get("root_id") or ROOT_ID))):
            return fn(*a, **kw)
        engine, node = at["engine"], str(at.get("root_id") or ROOT_ID)
        key = ("auto_decompose", engine.project_name, node, os.urandom(5).hex())
        handle, gone = _handle_of(key), threading.Event()
        if (other := engine.authorings.take(node, handle)) is not None:
            return _refused_while_written(engine, node, other)
        _shown_until(kw, gone)

        def write() -> dict:
            """The authoring, its subtree let go as its end is recorded (`_once`), an error past the call said on the
            feed: let go before, a reader seeing it free read the authoring still writing."""
            with engine.authorings.writing(node, held=True):
                out = answering(fn)(*a, **kw)
            if out.get("error") and not (engine.all_tasks() or engine.authorings.kept or engine.drafts.ids()):
                out["error"] = (f"{out['error']} — project {engine.project_name} holds nothing: "
                                f"`delete_project(name={engine.project_name})` removes it")
            if gone.is_set() and (why := out.get("error")):
                engine.emit_info("auto_decompose", f"{node}: the authoring {handle} ended with no plan: {str(why)[:400]}")
            if gone.is_set() and out.get("undecided"):
                engine.emit_info("auto_decompose", f"{node}: the authoring {handle} ended undecided: {out['why'][:400]}")
            return out
        try:
            _once(key, write, ended=lambda: engine.authorings.let_go(node))
        except BaseException:          # …no writing behind the claim: never a subtree held by nothing (Inv-8)
            engine.authorings.let_go(node)
            raise
        with _PLANNING_LOCK:
            w = _PLANNING.get(key)
        if w is None or _settled_within([w.answer], ANSWER_WITHIN_SECONDS).done:
            return _by_handle(handle, engine.project_name)
        gone.set()
        with _PLANNING_LOCK:      # …answered at its end in between: its answer, not `{writing}`
            if key not in _PLANNING or w.answer.done():
                return _by_handle(handle, engine.project_name)
            return {**_answer_of(key), "running": "auto_decompose", "root_id": node, "task_id": node,
                    "lands": f"the graph it builds is read by `get_graph(root_id='{node}')` as it stands; a move in {node}'s subtree "
                             f"meanwhile lands, and the authoring keeps it rather than writing over it, `next_steps` "
                             f"naming it in flight"}
    return _call


def _validation_runs(engine, node) -> dict:
    """What a validation running past its call checks, and where its verdict lands."""
    tree, commit = ((engine.delivered(TaskId(node)) if engine is not None else None) or (None, None))[:2]
    return {"checks": {"tree": tree, "commit": commit},
            "lands": f"its verdict lands on the record, `get_verdict(task_id={node})` reads it; while it runs `next_steps` "
                     f"names the node waiting on it, and validate_result again starts no other"}


#: The verbs that run a model inside them, each answering at a door at once (`_off_the_call`), and where what they run
#: lands. In process — the dispatcher's own validation, an issuer's review (`SYSTEM_TOOLS`) — each answers its result.
#: `auto_decompose` goes off its call through the plans' channel (`_written_past_its_call`).
OFF_THE_CALL = {
    "validate_result": _validation_runs,
    "review_decomposition": lambda engine, node: {
        "lands": f"its verdict lands on the record, `get_review(task_id={node})` reads it, and the plan's gate opens on it"},
    "critique": lambda engine, node: {"lands": f"its findings land on the node's record, `get_task(task_id={node})` → `critiques`"},
}


def register_agent(engine: Engine, agent_id: str, kind: str, model: str = MODEL_DEFAULT,
                   workdir: Optional[str] = None, validator: Optional[str] = None, max_turns: Optional[int] = None,
                   client: Optional[str] = None, execution: Optional[str] = None,
                   context_budget: Optional[int] = None) -> dict:
    """Register a NON-human participant (humans need no registration — an unregistered Del = human,
    the system stays passive). kind: `llm-executor` (nodes assigned to this id AUTOSTART: headless
    executor with work tools in `workdir`, its report wrapped into ACCEPT/DELIVER/BLOCK/CHALLENGE) ·
    `llm-validator` (the auto-validation instrument, fired on every delivery it is bound to. It also
    SIGNS the verdict when the node's issuer is automated — the standing agent id `user`, or a
    registered role. A PERSON is any other name: their node is validated, recorded, and then waits for
    them to signal, because §10.3 keeps the verdict the issuer's act. Note where that line falls: the
    default identity on every door IS the standing agent, so a caller who never names themselves gets
    the signing too) · `external` (a system
    that sends its own
    signals; nothing spawns). `validator` on an executor entry = a per-executor instrument override
    (else the first registered llm-validator serves everyone). To delegate work after this: just
    assign/reassign nodes to the registered id.

    `workdir` is REQUIRED for `llm-executor` and `llm-validator`: the directory of the project the
    agent works in or validates. Without it the agent would be spawned where the SERVER stands — the
    gfso state home — which holds none of the work, and both ways that failed were silent.

    `client` (optional) ties the role's LIFETIME to your own lease: while that lease is live the role
    is dispatchable, and when it lapses the dispatcher stops starting work for it — nothing is
    cancelled, no state moves, and the same owner returning resumes where the graph stood.

    `execution` (optional) names where this role's sessions and commands run — an execution the server
    DECLARES (its executions.json: a Linux container per project, say); one container per project, and none = where the
    project runs already, else this host. Registered before the project's first goal it is where the whole project runs, its
    chats' own deliveries too; after, where every executor's sessions run, and each plan, review and answer the system
    writes, the chats' own work staying (`where_work_runs`; `held_on_this_host`: the live nodes a role took here before).

    `context_budget` (optional, tokens) is the executor's: a session whose context reaches it writes a handover note
    and a fresh session continues the task from it — whatever the model's provider offers (none = no budget).

    THIS VERB LIVED ON THE AGENT DOOR ALONE. A person driving from the CLI or the HTTP API was told
    by the log to `reassign` a node to a registered role and had no verb anywhere to make one —
    so delegation, parallel execution and an independent validator were unreachable from the human
    door entirely (measured 2026-08-21). The roster is one server-wide fact; every door asks it."""
    # THE PERSON'S NAME IS NOT A ROLE, AND REGISTERING IT MAKES EVERY UNNAMED CALLER ONE.
    # `user` (`agent` before 0.4.0) is what every door hands a caller who does not name themselves — on this server, in
    # every project — so a roster entry under that id is not a participant, it is a redefinition of
    # the default identity. Both halves of that were measured within a day. As a VALIDATOR it made
    # the executing identity the one whose signature closes the seam (closed at the gate: a
    # registration cannot make an id independent of itself). And its registered `workdir` then
    # became the place auto-validation validated in — a stranger on the MCP door watched their delivery
    # validated against ANOTHER session's project, the temp directory a different tester had registered
    # hours earlier, and it caught their fabrication for entirely the wrong reason (wave 23,
    # 2026-09-03). Refused here rather than patched downstream: every consumer of the roster would
    # otherwise need to know that one id means something else.
    if (why := reserved_refusal(agent_id)):  # …the person's, now or before 0.4.0, not this caller's
        return {"refused": True, "error":
                f"{why} It is the STANDING identity this door gives every caller who does not name themselves: "
                f"a role under it would redefine the default identity for every session and project on this "
                f"server — its workdir would become the place unattended validations validate in, and its kind "
                f"would attach to whoever simply omitted a name. Register the role under its own id "
                f"(`{agent_id}-val`, `{agent_id}-exec`, or anything else) and assign nodes to THAT id — which is also what makes the "
                f"delegation visible in the graph."}
    agents = staffed(engine)
    # …a role of this project registered again keeps where it runs: to change its model, its project's only declaring role came back
    # with none, the project on the host and its validations there, said nowhere (critic, ran)
    own = agents.get(agent_id) or {}
    kept = own.get("execution") if own.get("project") == engine.project_name else None
    execution = execution or kept or (_default_execution(engine, agents) if kind == "llm-executor" else None)
    # …a directory no delivery from it could be validated by, refused with its lift before anything is written
    if workdir and (why := no_repository(workdir, executor=kind == "llm-executor" and not execution)):
        return {"refused": True, "error": f"NOT registered — {why}"}
    # …the project's home settled BEFORE the roster moves (`executions.home_at`): read after, it was this very role's.
    # One its volumes do not tell is what this registration may lift
    with suppress(PlaceUnavailable):
        home_at(engine, agents)
    if execution and (why := refuses(engine, agent_id, kind, execution, workdir)):
        return {"refused": True, "error": f"NOT registered — {why}"}
    out = agents.register(agent_id, kind, model=model, workdir=workdir, validator=validator,
                          max_turns=max_turns, client=client, context_budget=context_budget,
                          project=engine.project_name, execution=execution)
    if out.get("execution") and kind == "llm-executor":
        with suppress(PlaceUnavailable):
            out["where_work_runs"] = said_of_home(engine, agent_id, agents)
            if live := held_here(engine, agents):
                out["held_on_this_host"] = live     # …consented to before the container: each one's next round waits for its re-issue
    if kind == "external" and (p := CALLER.get()) is not None and p.person:
        signin.own(agent_id, p.person)           # …a person's kind is its registrant's to sign as
    publish_the_workforce(engine, agents.list())
    # THE SPELLING THAT BINDS, not the one that was typed. The roster stores the workdir RESOLVED,
    # and the workspace binding is decided on that value — while the advice below interpolated the
    # caller's own argument, so a relative `workdir='work'` came back as an instruction that names a
    # different place when run from a different directory.
    workdir = out.get("workdir") or workdir
    record_repository(engine, out.get("workdir"))
    # …AND WHO WILL ACTUALLY VALIDATE THIS ROLE'S WORK. The roster is server-wide, and an executor
    # registered without an explicit `validator` came back with `validator: null` — while the
    # instrument that would really validate it was whichever llm-validator had been registered first,
    # quite possibly another run's, standing in a directory containing none of this work.
    if kind == "llm-executor":
        # …within its project, as the dispatcher binds it: unscoped, the answer named another project's validator in the
        # same directory while this project's own one did the validating (live, otf-smoke-4)
        who = agents.validator_for(agent_id, project=engine.project_name)
        cfg = agents.get(who) if who else None
        # …AND SAY SO IF THAT NAME IS NOT A ROLE YET. `validator=` is taken at its word, so naming a
        # validate that has not been registered came back as a confident `will_be_validated_by: <name>` —
        # a binding to nothing, and a typo would have read exactly the same (agent door, 2026-09-02).
        # The binding is kept: registering the validator afterwards is the normal order. What changes is
        # that the answer stops asserting a party that does not exist.
        if who and cfg is None:
            out["will_be_validated_by"] = (
                f"{who} — NOT REGISTERED YET, so nothing will validate this role's work until it is. "
                f"`register_agent(agent_id={who}, kind=llm-validator, workdir='{workdir}')` completes the "
                f"binding; the name is kept either way.")
            return out
        out["will_be_validated_by"] = who or (
            f"nobody YET — no validator stands in {workdir} at this moment. Register one there "
            f"(`register_agent(agent_id=<id>, kind=llm-validator, workdir='{workdir}')`) and it binds to this "
            f"role by workspace, in either order; until then the deliveries of this role wait for "
            f"you to validate them; under a project, its own validator binds wherever it works." if workdir else
            "nobody yet — register an llm-validator")
        if who and validator is None:
            out["note"] = (f"you named no validator, so this role inherits '{who}'"
                           + (f" (working in {cfg.get('workdir')})" if cfg else "")
                           + ". Pass `validator=` to bind your own instrument — the roster is "
                             "shared by every session of this server.")
    # …AND A VALIDATOR CLOSES THE LOOP THE EXECUTOR OPENED. Registering the executor first answers
    # "nobody YET — register one in this workdir and it binds, in either order"; registering the
    # validator second answered nothing at all, so the promised binding was unconfirmable until an
    # execution was validated 25 minutes later (HTTP door, 2026-09-02). The question is symmetric and
    # so is the answer.
    if kind == "llm-validator":
        _bound = sorted(a for a, c in agents.list().items()
                        if c.get("kind") == "llm-executor"
                        and (c.get("validator") == agent_id
                             or (not c.get("validator") and agents.validator_for(a, project=c.get("project")) == agent_id)))
        out["will_validate"] = _bound or (
            f"nothing yet — no executor is registered"
            + (f" in {workdir}" if workdir else "")
            + ". An executor registered there binds to this instrument by workspace, in either order.")
        # …and the declared boundary of the seams the person issues: a delivery records the tree it hands in only where
        # its validator's place is a repository's top, and a tree no delivery records no FAIL can refuse handed in again
        # …a directory below a top delivers that tree's commit, its validator standing in it (`validated_at`)
        top = W.git(workdir, "rev-parse", "--show-toplevel").stdout.strip() if workdir else ""
        if kind == "llm-validator" and workdir and not (top and W.is_repo_top(top)):
            out["seam_boundary"] = (f"{workdir} is in no git repository with a commit: a delivery validated there records "
                                    f"no tree, so a FAIL at a seam the person issues cannot refuse the same work handed "
                                    f"in again — it is observed after it lands. Commit the repository for his seams to "
                                    f"force rework")
    return out


def unregister_agent(engine: Engine, agent_id: str, workdir: Optional[str] = None) -> dict:
    """Take a role OFF the server-wide roster — the inverse of `register_agent`, which could put
    roles on and never take them off, so every run left its executors and validators behind for the
    rest of the installation's life. `workdir` is optional: given, the role goes only while it still
    points at that directory, so tidying up cannot unstaff someone else's same-named role; omitted,
    the role goes unconditionally — refused for a role another project registered.

    What removal changes on this project's live nodes, and the answer lists them: a node assigned to
    the id keeps its Del, a worker already running finishes, and nothing new starts for it; a node
    whose delivery that validator would have validated is validated by the next validator in scope, or by
    none; and a node the role ISSUED (its own decomposition) now waits for a person, because an
    issuer counts as automated only while it is on the roster. A node whose consent names the role as its performer in a
    container (`performed_live`) starts no session and takes no chat's delivery until it is registered back or the node is
    re-issued; what it delivered is validated where it was made, and no other node moves."""
    if not isinstance(agent_id, str) or not agent_id.strip():
        return {"error": f"agent_id must be the registered role's id (a non-empty string), got {agent_id!r}"}
    agent_id = agent_id.strip()
    role = staffed().list().get(agent_id) or {}
    # the engine's own reading of "this project" — and a guard against an ACCIDENT, not an owner
    # check: `project=` is the caller's word, and an unscoped role (registered with no project)
    # belongs to nobody and can be removed by anyone
    mine = (engine.project_name or DEFAULT_PROJECT) if engine is not None else None
    if workdir is None and role.get("project") and role.get("project") != mine:
        return {"unregistered": None,
                "error": f"{agent_id} was registered by project '{role['project']}', not this one — pass "
                         f"its `workdir` to show it is the role you staffed"}
    if engine is not None:
        with suppress(PlaceUnavailable):    # …settled before the roster moves; unread, registering back lifts it
            home_at(engine)
    out = staffed().unregister(agent_id, workdir=workdir)
    if out.get("unregistered") and engine is not None:
        # …told where a role put on is told: published only by the dispatcher's round, a role taken off reached an open
        # page late, and never in a project no round serves (ui stream, 2026-11-13)
        publish_the_workforce(engine, staffed().list())
        live = [t for t in engine.graph.active_tasks()]
        out["assigned_live"] = sorted(str(t.id) for t in live if str(t.assignee) == agent_id)
        # by the dispatcher's own reading of who issued a node (a root is its own issuer)
        if two_machines(engine):
            out["performed_live"] = sorted(str(t.id) for t in live if hands_at(engine.graph, t) == agent_id)
        out["issued_live"] = sorted(str(t.id) for t in live
                                    if str(engine.graph.issuer_of(t.id)) == agent_id)
    return out




def _default_execution(engine: Engine, agents) -> Optional[str]:
    """WHERE A PROJECT'S EXECUTORS NAMING NO EXECUTION WORK: the installation's "default" (`gfso setup` declares it), so
    delegation on a new install runs in a container with no hand step — the project's own container where it has one
    (`container_at`): an executor beside it naming none would work on this host. Not where the user said unattended work
    may run on this host."""
    if _config_module.local_agents():
        return None
    if at := container_at(engine, agents):
        return at["execution"]
    try:
        return DEFAULT_EXECUTION if DEFAULT_EXECUTION in executions() else None
    except ValueError:
        return None          # …an unreadable declaration: the registration names no execution, as before setup


def _executors_into(engine: Engine, execution: Optional[str], agents, which: Optional[list] = None,
                    moved: Optional[list] = None) -> list:
    """The project's executors (`which`, else every one naming no execution) registered again under `execution` — the
    ones it moved, each in `moved` as it moves: a move that raises half way leaves its caller the ones to move back."""
    moved = [] if moved is None else moved
    for aid, c in _movable(engine, agents, which).items():
        agents.register(aid, "llm-executor", **{k: c.get(k) for k in ("model", "workdir", "validator", "max_turns", "client", "project", "context_budget")}, execution=execution)
        moved.append(aid)
    return moved


def _movable(engine: Engine, agents, which: Optional[list] = None) -> dict:
    """{id: registration} of the project's executors `which`, else of every one naming no execution."""
    return {aid: c for aid, c in agents.list().items()
            if c.get("kind") == "llm-executor" and c.get("project") == engine.project_name
            and (aid in which if which is not None else not c.get("execution"))}


def _validators_of(engine: Engine, agents) -> list:
    """The instruments that validate this project's work: its own, or unscoped ones (shared by design)."""
    return [a for a, c in agents.list().items()
            if c.get("kind") == "llm-validator" and c.get("project") in (engine.project_name, None)]


def _working(engine: Engine) -> list:
    """The sessions this server runs in this project now: [{verb, task_id, since}]."""
    return [w for w in in_flight() if w.get("project") == (engine.project_name or DEFAULT_PROJECT)]


def run_state(engine: Engine) -> dict:
    """THE RUN'S ONE STATE, with whether its time is held while nobody runs it (`time_held`: `model.time_holds`, the clock's own
    answer; false: its deadlines run on the wall) — `running`; `stopping` once stopped while sessions of this project still run (`working`:
    each one's verb, node and since); `stopped` when none does. Derived from the stop as set and the work in flight,
    never a second flag. `join_owed`: a passed goal's result is not in the base yet, whatever holds it (`Joins.roots_owed`).
    `system_carries_work`: the system's own roles have work here, a session running now or none (`Engine.system_carries_work`).
    `hold: true`: a server's start holds the system's own starts until Start, never `stopping` — what
    runs under it a party asked for."""
    held = {"time_held": time_holds(engine.graph), "join_owed": bool(engine.joins.roots_owed()),
            "system_carries_work": engine.system_carries_work()}
    if not (stop := engine.stops.told()):
        return {"state": "running", **held}
    working = _working(engine)
    # `off_s` is the doors' own reading of the stop (`model.door_off_s`), nothing a client acts on
    return {"state": "stopping" if working and not stop.get("hold") else "stopped", **{k: v for k, v in stop.items() if k != "off_s"},
            "working": working, **held}


def stop_project(engine: Engine, why: str = "", by: Optional[str] = None) -> dict:
    """STOP the project's run: the system starts no new session in it (executor, validator, issuer); those running
    finish and their signals land — `stopping` until the last one has, then `stopped`. No timeout fires while stopped
    and the graph is not changed. `start_project` runs it again."""
    engine.stops.pause(by or caller_id(), why)
    return run_state(engine)


def start_project(engine: Engine, by: Optional[str] = None) -> dict:
    """RUN the project again after `stop_project`; the time it stood stopped is left off its clocks, so no bound ran out
    in it (`project_now`)."""
    engine.stops.resume(by or caller_id())
    return {**run_state(engine), **({} if engine.graph.setting(VOLUME + IMPORTED) else _not_imported(engine))}


def next_steps(engine: Engine, root_id: Optional[str] = None, actor: Optional[str] = None) -> dict:
    """The frontier with the run's state beside it — `run`: running, stopping or stopped (`stop_project` /
    `start_project`); `waits_for_start`: a passed root's result its Start joins, while a server's start holds the project,
    whatever else the answer says. What follows is the frontier's own text (`gfso.tools.next_steps`)."""
    out = _tools.next_steps(engine, root_id, actor)
    for s in out.get("steps") or ():      # …a wait on a named checker that cannot sign yet says how it comes to
        if str(s.get("directive", "")).startswith(OBSERVE) and (signs := how_the_checker_signs(engine, s["task_id"])):
            s["directive"] += f" {signs}."
        s.update(_serves(engine, s["task_id"], actor or caller_id()))
    held = engine.stops.held_until_start()
    # …one refused already is told so by its own directive: its start tries it again, and promises nothing
    joins = [r for r in engine.joins_until_start() if str(root_id or r) == r
             and r not in engine.joins.unjoined_roots()] if held else []
    return {**out, **({"waits_for_start": " ".join([*(JOINED_AFTER_START.format(root=r) for r in joins), held])}
                      if joins else {}), "run": run_state(engine), **plans_of(engine.project_name)}


def _serves(engine: Engine, task_id: str, actor: str) -> dict:
    """What the executor of `task_id`'s delivery says it serves (`packets.serves_said`), on its issuer's step, beside
    the delivery he reads: its words over the seam, never a verdict of the system's on its commits."""
    tid = TaskId(str(task_id))
    if not signs_as(engine.graph.issuer_of(tid), actor) or engine.delivered(tid) is None:
        return {}
    return {"serves": serves_said(said)} if (said := past.serves_of(engine, tid)) else {}


next_steps.__doc__ += "\n\n    " + (_tools.next_steps.__doc__ or "").strip()


def needs_its_customer(out: dict) -> Optional[str]:
    """Why a run needs the agent that gave the go, read off its `next_steps` — or None while it does not: a plan it asked
    for written, the root settled, a move that is the caller's, a `stuck` frontier (its directive is for the person), or
    the run stopped — by a server's hold, only where a step on it is the system's own or a passed root's join waits for
    Start (`waits_for_start`): the parties go on under a hold, and so does a wait on them."""
    plans = out.get("plans") or {}
    if written := plans.get("written"):
        return "a plan asked for is written: " + "; ".join(
            f'`{h.rsplit("-", 1)[0]}(writing="{h}")` answers it' for h in written)
    if failed := plans.get("failed"):
        return "a plan asked for was not written: " + "; ".join(
            f'`{h.rsplit("-", 1)[0]}(writing="{h}")` says why' for h in failed)
    mine = [s for s in out.get("steps") or () if s.get("mine") and not s.get("optional")]
    run, waits = out.get("run") or {}, sum(bool(s.get("waits_for_start")) for s in out.get("steps") or ())
    return ("the root is settled" if out.get("complete") else f"{len(mine)} move(s) are yours" if mine
            # …a refuted pass's reopen the mode locks and nobody in the system makes (`frontier.refuted_said`)
            else (f"a pass its later FAIL refutes waits on a reopen nobody in the system makes under this mode: "
                  f"{', '.join(u)} (`get_verdict`)") if (u := out.get("reopen_unmade"))
            else (f"a pass its later FAIL refutes waits on your reopen: {', '.join(y)} (`get_verdict`, then `reopen`)")
            if (y := out.get("reopen_yours"))
            else (f"a pass its later FAIL refutes is past its reopen, and its recovery nothing in the system makes: "
                  f"{'; '.join(p)} (`get_verdict`)") if (p := out.get("recovery_unmade"))
            else f"the run is stuck: {str(out.get('directive') or '')[:400]}" if out.get("stuck")
            else (f"{waits} step(s) of the system's wait for Start: {run['why']}" if waits else
                  out.get("waits_for_start")) if run.get("hold")
            else f"the run is {run['state']}" if run.get("state") in ("stopping", "stopped") else None)


def wait_for_the_customer(engine: Engine, root_id: Optional[str] = None, actor: Optional[str] = None,
                          seconds: float = WAIT_MAX_SECONDS) -> dict:
    """The one wait on a run, served on HTTP alone (`POST /api/wait`), never as a verb: a verb holding its call for
    minutes holds its client's turn, and the person with it. `next_steps` asked again on the engine's clock until
    `needs_you` (`needs_its_customer`) or `seconds`, at most `WAIT_MAX_SECONDS`; the sleep is the runner's."""
    began = engine.now()
    deadline = began + min(float(seconds), WAIT_MAX_SECONDS)
    first, stood = True, None
    while True:
        out = next_steps(engine, root_id, actor)
        plans = out.get("plans") or {}
        why, writing = needs_its_customer(out), set(plans.get("writing") or ())
        if first:
            first, stood, watched = False, why, set()
        # …a wait on a writing is about the writing: what already stood when it began does not end it, and each one it
        # saw writing ends it when ITS record ends — written or failed, whoever else read it meanwhile —; one superseded
        # (asked anew) ends nothing, the one asked anew is watched in its place
        if why and why == stood and writing:
            why = None
        ends = _ends(engine.project_name, watched := watched | writing)
        done = {k: sorted(h for h, s in ends.items() if s == k) for k in ("written", "failed")}
        if done["written"] or done["failed"]:          # …what the wait was about first
            why = needs_its_customer({"plans": done})
        if why or engine.now() >= deadline:
            # …a wait woken by an end says the plans as they stand after the ends were read: a writing that ended between
            # the two reads woke it and was still listed writing in the step read before it. Not at the deadline: a plan
            # ending there would be said, marked told and never wake the next wait
            if why:
                out, plans = {**out, "plans": (p := plans_of(engine.project_name).get("plans", {}))}, p
                if not plans:
                    out.pop("plans")
            said_a_plan(engine.project_name, out)
            # …and what each writing it wakes on came to, whole, as its handle reads it
            ended = sorted({*done["written"], *done["failed"],
                            *(h for k in ("written", "failed", "unread") for h in plans.get(k) or ())})
            return {**out, "waited_seconds": round(engine.now() - began, 1),
                    **({"answers": {h: _by_handle(h, engine.project_name, read=False) for h in ended}}
                       if why and ended else {}),
                    **({"needs_you": why} if why else
                       {"waited_note": "nothing needs you yet: the graph is working (`in_flight`) or waiting on a person "
                                       "(`waiting`)"})}
        time.sleep(min(WAIT_POLL_SECONDS, max(0.0, deadline - engine.now())))


def held_steps(engine: Engine) -> dict:
    """What a console's Stop hook reads (`GET /api/steps`, `gfso.hold`): `next_steps` as its signer's, marking nothing
    — a plan named here stays unsaid, for the wait that wakes on it (`said_a_plan` is a reply's) —, with the signer and
    whether its name works in a chat here (`in_chat`: the record its own move over MCP made, `Engine.performs_in_chat`);
    a connection whose holding was refused (`signin.held`) reads as no one's, its `refused` saying why, and a call that
    signs nothing — no credential, or a connection that has taken no name (`signin.BARE`) — as `unsigned`: no move of
    the frontier could sign from it."""
    me, p = caller_id(), CALLER.get()
    # …`current`: the node of the signer's latest move the log took — the task it is on, read off the system's record
    on = next((str(a.task_id) for a in reversed(engine.audit_log()) if not a.rejected and str(a.source or "") == me), None)
    return {**next_steps(engine, actor=me), "signer": me, "in_chat": me in in_chat_names(engine.graph), "current": on,
            **({"refused": p.lift} if p is not None and p.via == signin.REFUSED else
               {"unsigned": True} if p is not None and p.via == signin.BARE.via else {})}


def _settings_given(system_model, planner_model, l2_gate, deadline_s, observe, network, bounds,
                    max_iterations) -> Union[dict, str]:
    """What `set_mode` was given for the project to set for itself, as the settings table keeps it — or why not."""
    if bounds is not None and (why := bounds_refusal(bounds)):
        return why
    if max_iterations is not None and (isinstance(max_iterations, bool) or not isinstance(max_iterations, int)
                                       or not 1 <= max_iterations <= MAX_ITERATIONS_CEILING):
        return f"max_iterations is a count of rework rounds, 1 to {MAX_ITERATIONS_CEILING}, got {max_iterations!r}"
    if deadline_s is not None and float(deadline_s) <= 0:
        return (f"deadline_s is seconds ahead, more than 0, got {deadline_s!r}: a packet with no deadline does not "
                f"conform (§12.16), and a plan's parts type none, so 0 would leave every one of them refused")
    if network is not None and network != "declared":
        network = {"mode": network} if isinstance(network, str) else network
        try:
            network_of(network if isinstance(network, dict) and "mode" in network else ())
        except ValueError as e:
            return str(e)
    return {k: v for k, v in (("system_model", str(system_model).strip() or None if system_model else None),
                              ("planner_model", str(planner_model).strip() or None if planner_model else None),
                              ("network", None if network is None else "" if network == "declared"
                               else json.dumps(network)),
                              ("l2_gate", None if l2_gate is None else "1" if l2_gate else "0"),
                              ("deadline_s", None if deadline_s is None else float(deadline_s)),
                              ("observe", None if observe is None else "1" if observe else "0"),
                              ("bounds", None if bounds is None else json.dumps(bounds)),
                              ("max_iterations", max_iterations))
            if v is not None}


#: what `set_mode(node=…)` answers since the scope was retired: the level a seam is held at is its executor's own act
#: what `set_mode` answers an older client that names a mode: none is set (§10.4)
PER_NODE = ("no mode is set: who holds a node is read off the node — a goal the system's planner wrote is held by this "
            "project's executors and accepted by the system for the person, a plan handed in by whom its go names, and a "
            "name working in its own chat (`act_as`) holds what it is given there")
_NOTHING_AT_A_NODE = {"refused": True, "error": "nothing is set at a node: a seam the person issues to a name that works "
                                                "in a chat is held solo there by that name's own act — its connection "
                                                "taking it (`act_as(name=<name>)`) — and its verdict and contract are his "
                                                "wherever he issues it. Who checks it is his choice: "
                                                "`set_checker(task_id=<seam>, checker=<checker>)`"}


def set_mode(engine: Engine, mode: Optional[str] = None, boundary: Optional[int] = None,
             agent: Optional[str] = None, user_said: str = "", perform: Optional[str] = None,
             system_model: Optional[str] = None, planner_model: Optional[str] = None, l2_gate: Optional[bool] = None,
             deadline_s: Optional[float] = None, observe: Optional[bool] = None,
             network: Optional[Union[str, dict]] = None, bounds: Optional[dict] = None,
             max_iterations: Optional[int] = None,
             workdir: Optional[str] = None, node: Optional[str] = None) -> dict:
    """Set what this project sets for itself — the models of the system's roles, the plan review, deadlines and bounds,
    the container's network — and register its validator where the work is (`workdir`). No mode is set here: who holds a
    node is read off the node (§10.4: "autonomy is a per-task, per-role property, not a global mode") — a goal the
    system's planner wrote is held by this project's executors and accepted by the system for the person, a plan handed
    in by whom its go names, and a name working in its own chat (`act_as`) holds what it is given there. `mode`,
    `boundary` and `perform`, sent by an older client, change nothing and the answer says so.

    Once the project has work in it, a setting changed is signed by the person's name — his page, or his agent logged in
    as him; `user_said`, his words asking for it, is recorded with it where given.

    `system_model` — the model the system's own roles run on here (its issuer, its plan's reviewer, and its author unless
    named apart); `planner_model` — the model that AUTHORS the plan (`auto_decompose`, `plan`, `refine_plan`), when it
    is to be another than the system's: a stronger author once, the system's roles after it; `l2_gate` — whether the
    plan's Level-2 review gates execution (off: the plan was verified where it was authored); `deadline_s` — how far
    ahead a deadline nobody typed is written; `bounds` — each waiting state's own bound here, `{STATE: seconds}` over
    OFFERED, CHALLENGED, BLOCKED, VALIDATING, ESCALATED, CANCELLING (a person who signs answers in days, a run's
    validator in minutes), replacing the project's previous `bounds` whole, `{}` = the defaults — days to months where
    a person owns the wait, the server's where the system does; OFFERED, CHALLENGED and BLOCKED also end at the packet
    deadline, whichever comes first (§12.2), so a long wait the system owns needs `deadline_s` too; `max_iterations` —
    the rework rounds a node issued here without its own bound gets; `observe` — whether the system runs a node's
    pinned checks once on its place before an executor session and hands it what they printed (on unless set off;
    `observe.observe_place`); `network` — how far this project's container reaches out, where its execution is a
    container: `open` (everything but your host), `off` (nothing), or `{"mode": "allowlist", "hosts": [...]}` (only the
    named hosts, on 443, through one gateway) — it only narrows the execution's own declaration, the more closed of the
    two holding (the operator's is a ceiling), `declared` to follow that alone again; a turn ends the project's running
    container at once. Under `allowlist` and `off` a session still reaches its model through the project's model door
    — list no provider host for it (SECURITY.md); the answer names the switch in force, `network_in_force`.

    `workdir` — the top of the repository the work is in: where this project has no validator yet, `<project>-val` is
    registered there (`register_agent`, on `system_model`), so the setup of a small task is this one call.

    `node` — refused, kept so an older page is told why: a seam the person issues to a name that works in a chat is held
    there by that name's own act (`act_as`), with nothing set at a node."""
    if node is not None:
        return _NOTHING_AT_A_NODE
    if no := _not_the_persons(engine):
        return no
    settings = _settings_given(system_model, planner_model, l2_gate, deadline_s, observe, network, bounds, max_iterations)
    if isinstance(settings, str):
        return {"refused": True, "error": settings}
    # …asked of the records, not of the declaration: an unreadable declaration still names a container, whose switch the
    # user must be able to store (it holds the way out shut meanwhile, `executions._bound`)
    if network is not None and container_at(engine) is None:
        return {"refused": True, "error": "this project's sessions run on this host — no execution is declared for its "
                                          "roles (`register_agent(agent_id=<agent_id>, kind=<kind>, execution=<execution>)`) "
                                          "— so there is no container whose network a switch could turn"}
    said = {"modes": PER_NODE} if any(x is not None for x in (mode, boundary, perform)) else {}
    if not settings and workdir is None:
        return {"refused": True, "error": "name a setting of this project to change, or `workdir` for its validator", **said}
    out = _with_its_validator(engine, workdir, system_model, lambda: engine.set_settings(
        settings, AgentId(agent or caller_id()), said=str(user_said).strip()) if settings else {"settings": engine.settings()})
    return {**out, **said, **(_turn_the_way_out(engine) if network is not None and not out.get("refused") else {}),
            **({} if out.get("refused") else _short_supplied(engine))}


def _his_criteria_mapped(engine: Engine, parent_id, children, mappings) -> list:
    """`children` with each criterion of `parent_id` this act newly maps onto a standing top written into that top's
    packet: his criterion reaches the seam he issued as a criterion of its contract (MODE_PER_SUBTREE §6.1 point 2), the
    top re-issued once and its holder consenting again (Inv-1) — a mapping alone left its packet silent on what it now
    answers for. Elsewhere a child's criteria are its own, as given."""
    parent = engine.graph.get_task(TaskId(str(parent_id)))
    if parent is None or not isinstance(children, list) or not all(isinstance(c, dict) for c in children):
        return children or []
    had = {(m.criterion_name, str(m.child_id)) for m in parent.criterion_mappings}
    his = {c["name"]: c for c in its_criteria(parent)}
    named = {str(c.get("task_id")): c for c in children}
    asked = [(str(m.get("criterion_name")), str(m.get("child_id"))) for m in mappings or () if isinstance(m, dict)] + [
        (str(n), str(c.get("task_id"))) for c in children for n in c.get("covers") or ()]
    for name, kid in dict.fromkeys(asked):
        k = engine.graph.get_task(TaskId(kid))
        if (name, kid) in had or name not in his or k is None or not engine.issued_by_the_person(k.id):
            continue
        c = named.get(kid) or {"task_id": kid, "spec": {}, "assignee": str(k.assignee)}
        crits = list(c["spec"]["criteria"] if "criteria" in c.get("spec", {}) else its_criteria(k))
        if all(x.get("name") != name for x in crits):
            named[kid] = {**c, "spec": {**c.get("spec", {}), "criteria": [*crits, his[name]]}}
    return [named.pop(str(c.get("task_id")), c) for c in children] + list(named.values())


def _with_his_seams(fn):
    """`fn`, a verb that issues children under `parent_id`, with each criterion of the parent this act newly maps onto a
    standing top written into that top's packet (`_his_criteria_mapped`), and a seam of his issued where no validator is
    staffed named at its issue, not found missing at his PASS."""
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def _call(*a, **kw):
        at = sig.bind(*a, **kw).arguments
        e = at["engine"]
        if at.get("parent_id") and "children" in at:
            at["children"] = _his_criteria_mapped(e, at["parent_id"], at["children"], at.get("mappings"))
        out = fn(**at)
        if at.get("parent_id") and (lift := next(filter(None, (
                e.staffs_his_seam(k.id) for k in e.graph.get_children(TaskId(str(at["parent_id"]))))), None)):
            e.emit_info("validator", f"a seam the person issued under {at['parent_id']} is checked by the project's "
                                     f"validator before his PASS, and none is registered: {lift}")
            out = {**out, "staff": lift} if isinstance(out, dict) else out
        return out
    return _call


def its_criteria(t) -> list[dict]:
    """A node's criteria as a door takes them: each with its checks and the ONE producer it reads, as an id (`tools._dep_of`) —
    spelled as a list it came back as one producer per character and the door refused it."""
    return [{"name": c.name, "description": c.description, "check": [p.to_dict() for p in c.check],
             **({"depends_on": str(c.depends_on)} if c.depends_on else {})} for c in t.spec.criteria]


def _with_its_validator(engine: Engine, workdir: Optional[str], model: Optional[str], held) -> dict:
    """`held()` — the settings recorded, or their refusal — with the project's validator registered at `workdir` before it
    where the project has none (`register_agent`, the roster's one door; `validator` in the answer), and taken off again
    where they are refused: every goal needs one, and the setup of a small task was three calls (e2e5 G_3)."""
    if workdir is None or _validators_of(engine, staffed(engine)):
        return held()
    val = register_agent(engine, f"{engine.project_name or DEFAULT_PROJECT}-val", "llm-validator",
                         model=str(model).strip() if model and str(model).strip() else MODEL_DEFAULT, workdir=workdir)
    if val.get("refused") or val.get("error"):
        return {"refused": True, **val}
    if (out := held()).get("refused"):
        unregister_agent(engine, val["registered"], val["workdir"])
        return out
    return {**out, "validator": {k: val.get(k) for k in ("registered", "model", "workdir")}}


def _short_supplied(engine: Engine) -> dict:
    """The live nodes standing on a deadline the engine supplied with under half of the default now written for their
    performer left. A deadline is a packet field: it moves by a revision, the issuer's act, re-offered for consent
    (Inv-1) — never by the system rewriting it under the choice just made — so they are named, and how to extend them."""
    g, now = engine.graph, project_now(engine.graph)
    short = sorted(str(t.id) for t in engine.all_tasks() if t.state not in TERMINAL_STATES and t.deadline_supplied
                   and t.deadline is not None and (span := project_deadline_s(g, t.assignee, g.issuer_of(t.id)))
                   and (t.deadline - now).total_seconds() < span / 2)
    if not short:
        return {}
    days = round(max(project_deadline_s(g, t.assignee, g.issuer_of(t.id)) for t in engine.all_tasks()
                     if str(t.id) in short) / 86_400)
    return {"short_deadlines": short,
            "say": (f"Tell the person: {len(short)} live node(s) ({', '.join(short[:10])}{', …' if len(short) > 10 else ''}) "
                    f"keep the deadline written before this choice, under half of the {days} day(s) now written for such "
                    f"work. A deadline changes only by its issuer's revision — `revise(task_id=<id>, deadline=<deadline>)`, which re-offers "
                    f"the node — so the system leaves them as they are.")}


def _not_the_persons(engine: Engine) -> Optional[dict]:
    """The refusal of a setting of a project with work in it that is not the person's: signed by his name
    (`signed_by_the_person`), his page or his agent logged in as him, his words with it recorded where given, never
    demanded. A call no door served is the system's own."""
    if not engine.all_tasks() or (p := CALLER.get()) is not None and p.a_page or signed_by_the_person():
        return None
    return {"refused": True, "error": f"this project already has work in it, and its settings are the person's: "
                                      f"this call signs as {caller_id()!r} — they change from his page or by his "
                                      f"agent logged in as him (`act_as(name=user)`)"}


def _turn_the_way_out(engine: Engine) -> dict:
    """Read the project's switch NOW: a turned one ends its running container at once (`WayOut.switch`), not at the
    next session's lookup — a session already out under the old one stays out until then (critic). The switch IN FORCE,
    the declaration's ceiling applied: asked `open` under a declared `off`, the user must not read "open" (review)."""
    try:
        mode, hosts = container_of(engine).way.network
    except (ValueError, KeyError):
        mode, hosts = "off", ()             # an unreadable switch or declaration has shut the way out already
    return {"network_in_force": {"mode": mode, "hosts": list(hosts)}}


def list_agents(engine: Engine, match: str = "", limit: int = 25) -> dict:
    """The delegation roster {agent_id → kind/model/workdir}. Unlisted ids = humans. SERVER-WIDE,
    not per project: every session of the one server shares it, so it holds other people's roles
    too, and an executor with no `validator` of its own inherits the first llm-validator in it —
    check `will_be_validated_by` when you register.

    `match` keeps only ids containing it — the roster is shared and grows with every run, and a
    caller who registered two roles was answered with forty-five (~4.5k tokens of other people's
    work) and had to read all of them to find their own (measured on the human door 2026-08-22).
    `limit` (default 25, 0 = all) bounds the rest; both are about the READING, not about isolation:
    the roster really is shared, which is why the answer keeps saying so."""
    # …and say so IN the answer, because `project=` rides on every verb and this is the one where it
    # selects nothing: a caller passed it, got other runs' roles back, and could not tell whether the
    # argument had been ignored or the roster really is shared (measured on the agent door
    # 2026-08-21).
    # The roles under their OWN key, never mixed into the map. Adding the note beside them as a
    # sibling entry put a STRING where every reader expects a role config: the measurement arm's
    # preflight iterated the map and died on `'str' object has no attribute 'get'` (2026-08-22, my
    # own change). A map of roles is a map of roles.
    _reg = staffed()
    _all = _reg.list()
    # …AND WHO WOULD VALIDATE EACH EXECUTOR, which the roster never showed. `validator: null` on every
    # entry means "no per-executor override", not "nobody" — the binding is by workspace and is
    # decided at validation time — so `register_agent`'s promise ("will_be_validated_by: w16-val-1") was
    # unconfirmable from anywhere afterwards (measured on the agent door 2026-08-22).
    _all = {a: ({**c, "validated_by": _reg.validator_for(a, project=c.get("project"))} if c.get("kind") == "llm-executor" else c)
            for a, c in _all.items()}
    _kept = {a: c for a, c in _all.items() if not match or match in a}
    # YOURS FIRST, and counted. The roster being server-wide is the design and the answer says so;
    # what it did not do is let a reader SEE which of the twenty-five rows are theirs. Two doors in
    # wave 26 (2026-09-06) passed `project=` and read the other seventeen projects' roles — with
    # their absolute workdirs — as a leak. It is not one, but "you can filter by `match` if you
    # happened to name your roles with a prefix" is not an answer either. Roles carry their project,
    # so the ordering can.
    # The roster is readable WITHOUT a graph — it is a server fact, not a project one, and one
    # caller reads it with no engine at all. Then nothing is "yours", which is the truth.
    _mine = engine.project_name if engine is not None else None
    # "Yours" means REGISTERED UNDER THIS PROJECT. An unscoped role belongs to nobody in particular
    # (the scope text says so) and must not be counted as yours — with no project at all, `None ==
    # None` made every unscoped row "mine", which is the reading this field exists to prevent.
    _is_mine = (lambda c: bool(_mine) and c.get("project") == _mine)
    _ordered = sorted(_kept.items(), key=lambda kv: (not _is_mine(kv[1]), kv[0]))
    out = {"agents": dict(_ordered[:limit]) if limit else dict(_ordered),
           "total": len(_all),
           "yours": [a for a, c in _ordered if _is_mine(c)],
           "scope": "server-wide: this roster is shared by every session and project of the one "
                    "server. `project=` selects the GRAPH, never the roster — the ids you see "
                    "include other people's roles. Yours (registered under this project) are listed "
                    "in `yours` and sorted first; an UNSCOPED role belongs to nobody in particular "
                    "and is shared by design."}
    if len(out["agents"]) < len(_all):
        out["note"] = (f"{len(_all)} roles registered; showing {len(out['agents'])}"
                       + (f" matching {match!r}" if match else "")
                       + ". `match=<substring>` filters (yours share a prefix if you gave them one), "
                         "`limit=0` returns all.")
    return out


# Re-exported so a door asking "may this verb create a project" has ONE place to ask, the same
# place it gets the verbs themselves (`gfso.tools` owns the set).
# One owner for "did the verb refuse" — both doors ask it (see `gfso.tools`).
is_refusal = _tools.is_refusal
PROJECT_CREATING_VERBS = _tools.PROJECT_CREATING_VERBS
PROJECTLESS_VERBS = _tools.PROJECTLESS_VERBS
MAKES_A_PROJECT = _tools.MAKES_A_PROJECT
opened_for = _tools.opened_for


def issued_by_the_person(engine, name: str) -> bool:
    """Whether a node of `engine`'s graph is held by `name` and its Del was the person's to set (§10.1): issued by him,
    or a root self-assigned to it — made at a door, every caller of which is the person locally; the system's roles
    split, they make no root."""
    g = engine.graph
    return any(str(t.assignee) == name and (str(i := g.issuer_of(t.id)) in FOR_THE_PERSON
                                            or (g.get_parent(t.id) is None and str(i) == name))
               for t in g.all_tasks())


def how_the_checker_signs(engine: Engine, task_id) -> str:
    """Where the party named to check `task_id` is no name anyone can sign as yet — not the person's, none of his names
    (issued or registered), no Del he set —, how it comes to sign: else ""."""
    who = engine.named_checker(TaskId(str(task_id)))
    if not who or who in PERSONS_NAMES or who in signin.names_of(signin.LOCAL_PERSON) or issued_by_the_person(engine, who):
        return ""
    return f"{who} signs by `gfso agent {who}` (a credential issued once)"


def set_checker(engine: Engine, task_id: str, checker: str = "validator", user_said: str = "", agent: str = "",
                runs: str = "") -> dict:
    """WHO CHECKS a node — `"self"`, its issuer himself (`validate_result` still checks it whenever called),
    `"validator"`, the project's validator observing each delivery by itself, its PASS standing on that record, or a
    party BY NAME (`get_task`'s `checker_choices`: never its executor), its PASS waiting on that party's
    `record_verdict`. Either way the signature is the issuer's (§10.2): the choice is his, signed by his name, his words
    asking for it (`user_said`) recorded where given. At a node he issues it is his at a seam too, §10.3 asking there
    only that the check is not the executor's: by default himself, and the validator between him and his own agent in
    his chat. Below a mode scope's top it is that top's holder's own choice, the inner node's issuer (§10.3).
    `runs`: instead, WHAT its check runs, who checks it left as it is — `"every settled check"` for a LANDING, the node
    whose delivery becomes main: the command checks of every settled node of the plan run again on it —, or `"its own"`;
    said before its executor accepts the version in force, after that only once it is revised."""
    if runs:
        try:
            if checker != "validator":
                raise ValueError("`checker` says who checks and `runs` what the check runs: one choice a call")
            engine.set_runs(TaskId(task_id), str(runs), AgentId(agent or caller_id()), user_said,
                            on_his_page=(p := CALLER.get()) is not None and p.a_page)
        except ValueError as e:
            return {"refused": True, "error": str(e)}
        return {"task_id": task_id, "runs": runs, "say": f"a validation of {task_id} runs " + (
            "every settled node's command checks again on what it delivers; a red one fails it"
            if engine.lands(TaskId(task_id)) else "its own procedure and its parts'")}
    try:
        held = engine.set_checker(TaskId(task_id), str(checker), AgentId(agent or caller_id()), user_said,
                                  on_his_page=(p := CALLER.get()) is not None and p.a_page)
    except ValueError as e:
        return {"refused": True, "error": str(e)}
    registered = default_agents().validator_for(engine.graph.get_task(TaskId(task_id)).assignee,
                                               project=engine.project_name)
    return {"task_id": task_id, "checker": checker, "checked_by_the_validator": held,
            "say": (f"the validator now checks each delivery of {task_id} by itself — "
                    + (registered or f"a fresh one on {MODEL_DEFAULT}, none being registered here")
                    + ", over the commit its DELIVER records; no call starts it. Its PASS stands on that record; you sign it"
                    if checker == "validator" else
                    f"{task_id} is checked by you, its issuer, and you sign it; `validate_result` checks it when called"
                    if checker == "self" else
                    f"{checker} checks each delivery of {task_id} — `record_verdict` by its own credential — and your "
                    f"PASS waits on its PASS record; its FAIL binds (Inv-2). You sign it"
                    + (f". {signs}" if (signs := how_the_checker_signs(engine, task_id)) else ""))}


def canon(engine: Engine, section: str = "") -> dict:
    """THE THEORY GFSO IS BUILT ON, for when the person asks why it works this way or whether it holds at all — read the
    chapter the question is about before answering, and answer from it, citing the section: a guess about the design
    is not an answer. No `section`: the reading map and every heading. `section='12'` a chapter, `'12.4'` one section.
    The text of this version (a checkout's own file, or this release's on GitHub)."""
    return _canon.read(section)


def unchecked_self_pass(engine: Engine, tid, source) -> str:
    """The reminder before an internal node's own holder signs its PASS — its issuer is its holder, so it
    self-verifies (§10.3) and no validator is imposed —, where no check but its holder's own stands on the current
    delivery: an external check is the holder's to ask, never the system's rule (the author, 2026-11-21: «только по
    явному желанию но с напоминанием своевременно»). "" where an external check stands, or the node is no internal one
    of `source`'s — a root is a tree's top, and a seam the person issues has its obligatory check."""
    t = engine.graph.get_task(tid)
    if t is None or engine.graph.get_parent(tid) is None or t.state != State.VALIDATING or str(t.assignee) != str(source) \
            or str(engine.graph.issuer_of(tid)) != str(source) or engine.persons_seam(tid) \
            or engine.issued_by_the_person(tid) or engine.pass_blocked_by(tid) or unread.blocker(engine.graph, tid):
        # …a PASS the gate refuses is told by its refusal, never offered as signable
        return ""
    if (rec := engine.current_exec_verdict(tid)) and str(rec.get("validator") or "") not in ("", str(source)):
        return ""
    made = (f"the only check of {tid} is the unattended session's own ({hands}); its code has not been run by anyone else"
            if (hands := (rec or {}).get("performed_by")) else f"no external check was made of {tid}")
    if (rec or {}).get("verdict") == Verdict.FAIL:
        return (f"{made}, and it says FAIL: a PASS over it stands on nothing. Signal FAIL with the criteria it is about, or "
                f"call validate_result(task_id={tid}) first")
    return f"{made} — sign anyway? Repeat with confirm=true, or call validate_result(task_id={tid}) first"


def _reminded_before_a_self_pass(fn):
    """`fn` (`signal`), where a PASS `unchecked_self_pass` reminds of first is answered with the reminder and
    `confirm_needed` — no refusal, nothing on the log — until it is repeated with `confirm=true`: a `confirm` before it was
    asked of this delivery answers nothing. That it was asked is the project's own record: with no server up each call is
    a process of its own. The person's own page is never reminded: his click is his explicit act, and the reminder is for
    an agent («агент … может получать напоминание»)."""
    @functools.wraps(fn)
    def call(engine, task_id, signal, source, **kw):
        """`fn`, or the reminder it waits behind."""
        page = (p := CALLER.get()) is not None and p.a_page
        confirmed = kw.pop("confirm", False)
        if (str(signal).strip().upper() == Verdict.PASS.value and not page
                and (why := unchecked_self_pass(engine, TaskId(task_id), source))):
            key, asked = f"self-pass:{task_id}", f"{engine.accepted_moves(TaskId(task_id))}:{why}"
            if not confirmed or engine.graph.setting(key) != asked:
                engine.graph.store_setting(key, asked)
                return {"accepted": False, "confirm_needed": True, "reminder": why}
        return fn(engine, task_id, signal, source, **kw)
    return call


@functools.wraps(_tools.signal)
def signal(engine: Engine, task_id: str, signal: str, source: str, **kw) -> dict:
    """`_signal_once`; a chat's DELIVER held back for the state it met, where an earlier move has since opened the work, is
    read and sent anew — each pass its own move. A move or a place its caller fixed (a session's) is one pass. One held
    back for good is on the log as refused, as any sender's is."""
    tid, sig, once = TaskId(task_id), str(signal).strip().upper(), bool(kw.get("_act") or kw.get("_place"))
    while True:
        met = engine.graph.get_state(tid)
        out, barred = _signal_once(engine, task_id, signal, source, **kw)
        if sig != "DELIVER" or barred is None or "refused_by" not in barred:
            return out
        if once or met in IN_WORK or engine.graph.get_state(tid) not in IN_WORK:
            engine.record_refused_move(tid, Signal.DELIVER, source, barred["error"])
            return out


def _signal_once(engine: Engine, task_id: str, signal: str, source: str, **kw) -> tuple[dict, Optional[dict]]:
    """(the answer, why its door held the move back). `tools.signal`, its place asked first — what an ACCEPT starts from,
    what a DELIVER hands in: a chat's here (`in_chat.at_a_chats_place`), or the one the system fixed for a session it runs
    (`_place`, `reports.SessionPlace`), never a caller's. A DELIVER whose sender performs the node in its own chat carries a commit of the project's
    repository — what its sender names (`place`: a work tree's or clone's HEAD, or a commit id), else the tip of the
    work's branch past where the work started (`_work_tip`), else refused, its lifts named (`_unnamed`): never a HEAD
    by inference, the person's main tree's or the validator's directory's. Admitted only
    once every refusal its sender lifts has passed and the commit is taken whole into the project's store
    (`store.admit`, read only) — nothing written before —, and kept there by its id once it lands, however
    late its sender heard (`store.keep`); what is not committed is no part of it, and the answer names it (`not_delivered`). Without it the
    validator copied that directory as it stood when it came, so what was written there after DELIVER was validated as
    delivered (§11.3: the result as it stands at DELIVER). A party whose session the system runs records its own
    place's commit (`reports.SessionPlace`); a directory inside a work tree delivers that tree's commit, and one in
    none is refused before any write, its lift named. An ACCEPT of such a chat carries the HEAD that repository stood
    on when the work was taken, and the repository: where and from when a node is taken in it, as the system's own record
    (`past.spans`). Either records the repository by its main worktree (`W.main_worktree`): a linked worktree is
    removed once its work is merged, and the record must outlive it."""
    # …before its place is asked: a move that cannot be put on the record commits nothing there
    if why := _tools.ill_typed({"task_id": task_id, "signal": signal, "source": source, **kw}):
        return {"accepted": False, "refused": True, "error": f"{why}: nothing was sent"}, None
    tid, sig, act = TaskId(task_id), str(signal).strip().upper(), kw.pop("_act", None) or Act()
    named, place = kw.pop("place", "") or None, kw.pop("_place", None)
    act.named = str(named or "")
    # …how its executor performs the version it consents to: its row says it, once it lands
    if (perform := kw.pop("perform", "") or None) and sig != "ACCEPT":
        return {"accepted": False, "refused": True, "error": f"`perform` rides ACCEPT alone, not {sig}: how a node is "
                                                             f"performed is chosen with the consent to it"}, None
    if sig != "ACCEPT":
        return _sent(engine, tid, task_id, signal, sig, source, act, named, place, None, kw)
    why, ran = choose_hands(engine, tid, perform, "chat" if place is None else "session")
    with consents_in(tid, ran):
        return _sent(engine, tid, task_id, signal, sig, source, act, named, place, why, kw)


def _sent(engine: Engine, tid, task_id: str, signal: str, sig: str, source: str, act: Act, named, place, why, kw: dict) -> tuple:
    """`_signal_once`, its shape and its performer read: its place asked, and sent."""
    # …what its hands or its place refuse bars a new move alone: a repeat of one that stands, or is undecided, is that
    # one's outcome
    act.barred, said = (({"refused": True, "error": f"{why}: nothing was sent"}, {}) if why else place(sig) if place else
                        at_a_chats_place(engine, source, tid, sig, named, kw.get("serves")))
    if "_recorded" in said:
        kw["_recorded"] = said.pop("_recorded")
    if its_range := said.pop("range", None):       # …its commits as the delivering side read them, with the move
        act.then(lambda ok: ok and its_range())
    if "keep" in said:
        keep, drop = said.pop("keep"), said.pop("drop")
        # …once this very move's outcome is known, however late: kept, or what its admission verified gone
        act.then(lambda ok: keep() if ok else drop())
    try:
        out = _tools.signal(engine, task_id, signal, source, _act=act, **kw)
    finally:
        act.withdraw()                        # …refused before it was sent; nothing where the engine took it
    if sig == "DELIVER" and (not (mine := act.outcome).accepted or mine.repeated):
        said = {}                             # …another call's delivery is told by its own commit (`delivered`)
    if out.get("accepted") and sig == Verdict.PASS.value and (back := back_to_their_branch(engine, tid)):
        said["say"] = back
        # …and on the feed: signed from the person's page, the PASS's answer goes to the page, and the chat hears it there
        engine.emit_info("verdict", f"{tid}: {back}")
    if out.get("accepted") and sig == "ACCEPT" and place is None:
        said.update(_what_runs_here_now(engine, tid))
    return ({**out, **said} if said and out.get("accepted") else out), act.outcome.barred


def _what_runs_here_now(engine: Engine, tid) -> dict:
    """What a chat's ACCEPT that took `tid` to this host is told in a project of two machines: every command and check in words
    of the version it bound, whoever wrote them — which may have landed since he read one (§12.3)."""
    if not two_machines(engine) or (row := consent_in_force(engine.graph, t := engine.graph.get_task(tid))[1]) is None \
            or (row.ran or {}).get("by") != "chat" or row.ran["execution"]:
        return {}
    return {"runs_on_this_machine": [f"{c.name}: `{(p.command or p.procedure).strip()}`" for c in t.spec.criteria
                                     for p in c.check or () if p.pins],
            "read": "these run on this machine from now: every command and check in words of the version you accepted"}


#: …and `confirm`, the holder's answer to the reminder before a self-signed PASS (`unchecked_self_pass`); and `place`,
#: the work tree, clone or commit id of the project's repository a chat's DELIVER names (`a_chats_delivery`) and its
#: ACCEPT starts from (`at_a_chats_place`); and `perform`, how an ACCEPT's executor performs the version it consents to —
#: `chat`, or a registered executor's sessions (`workspaces.choose_hands`)
signal.__signature__ = (lambda sig: sig.replace(parameters=[*sig.parameters.values(), inspect.Parameter(
    "confirm", inspect.Parameter.KEYWORD_ONLY, default=False, annotation=bool),
    inspect.Parameter("place", inspect.Parameter.KEYWORD_ONLY, default="", annotation=str),
    inspect.Parameter("perform", inspect.Parameter.KEYWORD_ONLY, default="", annotation=str),
    inspect.Parameter("_place", inspect.Parameter.KEYWORD_ONLY, default=None)]))(
    inspect.signature(_tools.signal))


@functools.wraps(_tools.metrics)
def metrics(engine: Engine, root_id: Optional[str] = None) -> dict:
    """`tools.metrics` over the read the page makes too (`metrics_read`), its node lists named under `root_id`."""
    return _tools.metrics_named(engine, metrics_read(engine), root_id)


def metrics_read(engine: Engine) -> dict:
    """`tools.metrics_read`, with the work past the system its records measure: the commits no record of the system
    holds (`past.past_the_system`), and the writes a console's witness saw (`past.witness`) — defects counted beside the
    others, never refused."""
    seen = engine.witnessed_writes()
    return {**(out := _tools.metrics_read(engine)),
            "past_the_system": past.served(engine, default_agents()),
            "witnessed": {"count": witnessed_count(seen), "last": seen[-5:]},
            "means": {**out["means"], **{k: DIAGNOSTIC_MEANS[k] for k in ("past_the_system", "witnessed")}}}


def usage(engine: Engine, detail: bool = False, summary: bool = False, root_id: Optional[str] = None,
          task_id: Optional[str] = None) -> dict:
    """`tools.usage` — or, with `summary=true`, only the run's SUM as the page's deck says it, a few hundred bytes:
    `{spent, booked, unpriced, by_kind, worked_s, worked_from, last_at}` — the money the booked sessions cost, how many
    were booked and how many of them reported no price, the same by kind of session (exec / val / consent / issuer /
    plan), the time the work ran with the stretches nobody worked left out (`worked_from`: the epoch second it counts
    from while a session runs, so it grows by itself; null when none runs), and the epoch second of the latest log entry
    or session end; under `root_id`, of the part beneath that node. `task_id` answers instead `{task_id, calls_detail}`:
    the calls booked on that node itself — what its panel's by-model lines are read from — and no total beside them."""
    if task_id is not None and (summary or root_id is not None):
        return {"error": "`task_id` answers one node's own calls, `summary` (under `root_id`) the sum of a whole part — "
                         "ask one of them"}
    if root_id is not None and not summary:
        return {"error": "`root_id` scopes the summary (`summary=true`); one node's calls are `task_id`"}
    if (node := task_id if task_id is not None else root_id) is not None and engine.graph.get_task(TaskId(node)) is None:
        return {"error": f"unknown task {node} — `get_graph` names this graph's tops"}
    if task_id is not None:
        return {"task_id": task_id, "calls_detail": [{**r, "task_id": r["node_id"]} for r in engine.usage_calls()
                                                     if r.get("node_id") == task_id]}
    if not summary:
        return _tools.usage(engine, detail)
    inside = {str(t.id) for t in beneath(engine.all_tasks(), root_id)} if root_id else None
    mine = (lambda i: True) if inside is None else (lambda i: str(i or "") in inside)
    return run_sum([c for c in engine.usage_calls() if mine(c.get("node_id"))],
                   [a.timestamp for a in engine.audit_log() if mine(a.task_id)], engine.pipeline_log(PIPELINE_READ),
                   [w for w in _working(engine) if inside is None or mine(w.get("task_id"))], time.time())


def _with_the_persons_words(fn, move: str = Signal.ASSIGN.name):
    """`fn` taking `user_said` — the person's own words on this act — carried to the engine's one door every act that
    installs a packet passes — a re-ASSIGN, an ACCEPT_CHALLENGE (`engine.PERSONS_WORDS`, read by
    `Engine._the_persons_packet`), recorded on the feed for the person to see; never asked. Words beside a move of the
    person's go on the feed too (`_the_persons_move`): a signal by its name, any other act as `move`."""
    sig = inspect.signature(fn)
    own = "user_said" in sig.parameters

    @functools.wraps(fn)
    def _call(*a, user_said: str = "", **kw):
        token, beside = PERSONS_WORDS.set(str(user_said or "")), SAID_BESIDE.set(None)
        try:
            if "task_id" in (got := sig.bind_partial(*a, **kw).arguments):
                SAID_BESIDE.set(_the_persons_move(got["engine"], TaskId(str(got["task_id"])),
                                                  str(got.get("signal", move)).strip().upper()))
            out = fn(*a, **({"user_said": user_said} if own else {}), **kw)
            # …a move the call made with no signal on the node — a goal handed to another acceptor — took effect with it
            if (said := SAID_BESIDE.get()) and not said.get("carried") and not (
                    isinstance(out, dict) and (out.get("refused") or out.get("error") or out.get("held"))):
                got["engine"].hear(said["node"], said["act"], said["said"])
            return out
        finally:
            PERSONS_WORDS.reset(token)
            SAID_BESIDE.reset(beside)
    if not own:
        _call.__signature__ = sig.replace(parameters=[*sig.parameters.values(), inspect.Parameter(
            "user_said", inspect.Parameter.KEYWORD_ONLY, default="", annotation=str)])
    return _call


def _with_derivations(fn):
    """`fn` taking `derivations` — how the caller shows each expectation the act pins without the work — carried to the
    rule every act installing a packet passes (`engine.blind`): once the work a check validates was delivered, a re-pin is
    written blind to it by every writer but the person himself."""
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def _call(*a, derivations: Optional[list] = None, **kw):
        got = sig.bind_partial(*a, **kw).arguments
        with deriving_at(got["engine"], TaskId(str(got.get("parent_id") or got.get("task_id"))), derivations):
            return fn(*a, **kw)
    _call.__signature__ = sig.replace(parameters=[*sig.parameters.values(), inspect.Parameter(
        "derivations", inspect.Parameter.KEYWORD_ONLY, default=None, annotation=Optional[list])])
    _call.__doc__ = (fn.__doc__ or "").rstrip() + DERIVATIONS_SAID
    return _call


#: What a door that may re-pin a check says of `derivations`.
DERIVATIONS_SAID = (
    "\n\n`derivations`: once the work a node's check validates was delivered (by it or below it), every expectation this act "
    "pins on it that is not pinned already — a changed probe AND the one it replaces, a probe a criterion adds, every "
    "probe of a child created under it — is shown blind to that work, unless you sign as the person himself (§12.14: "
    "criteria fixed before the work): [{criterion, probe: its command exactly as pinned, "
    "derived_by: a command that PRINTS its true expected output without running the work, run where only its pinned "
    "inputs stand}]. A probe pinned must print its `expect` (one its exit code decides: its true exit status, 0 "
    "where it holds; pytest over named test files, its exit deciding, owes none); a replaced one must not print its "
    "old one; " + DERIVED_EXITS_0 + ".")


#: what a delivery serves is read off the work's commits (`past`), past the core's reach: the doors' module sets it on the
#: engine every door's `task_read` reads, so the page's door and the agents' answer alike
Engine.serves_of = staticmethod(past.serves_of)

_RAW_TOOLS = {
    **_tools.TOOLS,
    "signal": _with_derivations(_with_the_persons_words(_reminded_before_a_self_pass(_its_new_contracts_checks_first(signal)))),                                                                 # a chat's delivery recorded
    "metrics": metrics,                                                               # work past the system counted
    "usage": usage,                                                                   # its sum with what runs now
    "create_task": _with_derivations(_with_his_seams(_its_packets_checks_first(create_task))),
    "decompose": _with_derivations(_with_the_persons_words(_with_his_seams(_its_checks_first(_tools.TOOLS["decompose"])))),
    "auto_decompose": _with_the_persons_words(_tracked("auto_decompose", auto_decompose)),
    **{n: _with_the_persons_words(_tools.TOOLS[n]) for n in ("edit_scope", "edit_accepted_risks")},
    **{n: _with_derivations(_with_the_persons_words(_its_new_contracts_checks_first(_tools.TOOLS[n]))) for n in ("revise", "edit_criteria")},
    **{n: _with_the_persons_words(_tools.TOOLS[n], REASSIGN) for n in ("reassign", "reopen")},
    "plan": plan, "refine_plan": refine_plan,         # a plan with no project, written in its own thread (`_once`)
    "review_decomposition": _tracked("review_decomposition", review_decomposition),   # L2, §9.1
    "critique": _tracked("critique", critique),                                       # the executor's point, §17.4
    "validate_result": _tracked("validate_result", validate_result),                  # §10.1
    "set_checker": set_checker,                                                       # §10.2, the issuer's
    "register_agent": register_agent, "unregister_agent": unregister_agent, "list_agents": list_agents,                     # the roster
    "set_mode": set_mode,                                                             # who holds what
    "stop_project": stop_project, "start_project": start_project,                     # the run's switch
    "next_steps": next_steps,
    "canon": canon,                                                                   # the theory, by its sections
}

def replans_his_goal(engine: Engine, name: str, args: dict) -> bool:
    """Is this call the goal's person handing a corrected plan (`spec`) to a standing goal whose cut is his (`replan_refusal`) — the answer
    to a block only a new cut of it ends? The goal's own criteria stand: those he changes by his re-ASSIGN (§10.1)."""
    t = engine.graph.get_task(TaskId(str(args.get("root_id") or ROOT_ID))) if name == "auto_decompose" else None
    return (args.get("spec") is not None and t is not None and replan_refusal(engine.graph, t) is None
            and signs_as(engine.graph.issuer_of(t.id), args.get("author") or caller_id()))


def _said_of_the_criteria_kept(engine: Engine, root_id: str, spec: dict, note: Optional[str]) -> dict:
    """What a corrected plan on a standing goal is told of the goal's criteria it writes otherwise (`_criteria_kept`):
    none of it taken, and the move that changes them. {} where it writes them as they stand."""
    if not (kept := _criteria_kept(engine, root_id, spec)):
        return {}
    return {"goal_criteria_kept": kept, "note": " ".join(filter(None, (note, (
        f"the plan writes the goal's own criteria otherwise ({', '.join(kept)}) and none of that was taken: they are "
        f"changed by the goal's re-ASSIGN, `edit_criteria(task_id={root_id}, criteria=<criteria>)`, the person's own move."))))}


def _criteria_kept(engine: Engine, root_id: str, spec: dict) -> list[str]:
    """The goal's criteria a corrected plan writes otherwise than they stand — other words, another check, one dropped or
    one more."""
    read = lambda d: {c["name"]: (c.get("description") or "", tuple(probes_from(c)))
                      for c in d.get("root_criteria") or ()}
    stands = read(_decompose.extract_spec(engine, root_id))
    said = read(spec)
    return [n for n in {**stands, **said} if n not in said or n not in stands or said[n][0] != stands[n][0]
            or said[n][1] and said[n][1] != stands[n][1]]


def _split_author(engine: Engine, root_id: str, spec: Optional[dict], author: Optional[str]) -> Optional[str]:
    """Who authors the split a call builds: the goal's holder, re-issuing its parts under its contract, where the goal's
    person hands a corrected plan in (`replans_his_goal`); else as named."""
    his = replans_his_goal(engine, "auto_decompose", {"root_id": root_id, "spec": spec, "author": author})
    return str(engine.graph.get_task(TaskId(root_id)).assignee) if his else author


def _mode_lock(name: str, fn):
    """Refuse, at a door, a move whose role is a machine's — checked at the doors only: the system's own
    moves (the dispatcher, the issuer function) call the verbs in-process, so the lock binds the people and agents
    outside and never the system it hands the work to. The key and the holder are `engine.moves`' (`DOOR_KEYS`,
    `door_holder`), the ones every offering sentence is built from.

    A move whose role a machine holds is refused, under any record or none (§10.4: autonomy is the role's). The root's
    issuer moves are the person's too where the system party makes them for him."""
    if name not in DOOR_KEYS:
        return fn
    sig = inspect.signature(fn)
    key = DOOR_KEYS[name][0]

    @functools.wraps(fn)
    def _call(*a, **kw):
        try:
            args = sig.bind(*a, **kw).arguments
        except TypeError:
            return fn(*a, **kw)                  # the door answers a malformed call in its own terms
        engine, node = args.get("engine"), args.get(key)
        if (engine is None or args.get("writing") or (args.get("land") or args.get("withdraw"))
                and engine.drafts.ids(node or ROOT_ID)
                or replans_his_goal(engine, name, args)):
            return fn(*a, **kw)                  # …a read by handle moves nothing; what is held lands by its answerer's word
        # …the register an ACCEPTED_RISKS edit means is the signer's (`moves.register_meant`), so he is read first
        signer, register = args.get(signer_arg(name)) or caller_id(), args.get("register")
        lift = register_lift(engine, node, signer, register) if DOOR_KEYS[name][1] == "risks" else ""
        draft = bool(args.get("draft"))           # …only a call naming the draft answers what is held there
        if (holder := door_holder(engine, name, node, args.get("signal"), register, signer, draft)) is None:
            # …AND SIGNED BY WHO HOLDS THE ROLE: an unsigned move is the door's standing identity's, and one by anyone
            # else was taken and logged as the holder's (ui's human-door critic, 2026-11-14)
            if (due := signer_due(engine, name, node, register, signer, draft)) and signer != due:
                role = ("issuer" if door_role(engine, name, node, register=register, caller=signer) == "issuer"
                        else "executor (Del)")
                raise ValueError(
                    f"`{name}` on '{node}' is its {role}'s move: '{signer}' is not the {role} of '{node}' — "
                    f"'{due}' is. Sign it as '{due}' (`{signer_arg(name)}`), or ask '{due}' to make it{lift}.")
            return fn(*a, **kw)
        raise ValueError(
            f"`{name}` on '{node}' is {holder}'s move — a machine's role the system moves itself (§10.4), whatever "
            f"name the call is signed with. Who holds a node is the person's choice — ask them{lift}.")
    return _call


def _holder_of(engine, verb: str, args: dict) -> Optional[str]:
    """The holder of the role `verb` needs on the node its call names (`moves.role_holder`)."""
    key = DOOR_KEYS.get(verb, (None,))[0]
    return role_holder(engine, verb, args.get(key) if key else None, args.get("signal"), args.get("register"),
                       args.get(signer_arg(verb)) or None)


def _signed(name: str, fn):
    """Sign a door's call by its credential (`config.CALLER`, set by the door): a move no credential signs is refused, a
    signer argument (`moves.SIGNERS`) naming a name the credential may not sign as is refused with what lifts it, and an
    omitted one is its default — a token's name, the standing agent, or for a page session the holder of the role the
    move needs where the person owns that name. The verb then runs as the name it is signed by (`caller_id`). A call no
    door served (the system's own, in process) carries no principal and is untouched."""
    if name in READS:
        return fn
    sig, signers = inspect.signature(fn), SIGNERS.get(name, ())

    @functools.wraps(fn)
    def _call(*a, **kw):
        p = CALLER.get()
        if p is None:
            return fn(*a, **kw)
        refuse_unsigned(f"`{name}`")
        try:
            ba = sig.bind_partial(*a, **kw)
        except TypeError:
            return fn(*a, **kw)                  # the door answers a malformed call in its own terms
        named = [str(ba.arguments[s]) for s in signers if ba.arguments.get(s)]
        if (stranger := next((n for n in named if n not in p.signs_as), None)) is not None:
            raise ValueError(
                f"`{name}` signed as '{stranger}': this call ({p.how}) signs only as {', '.join(p.signs_as)}. A name is "
                f"signed by its credential, never typed: take it on this connection (`act_as(name={stranger})`, a console "
                f"of its own), sign in on the page (`gfso ui`) to sign as any name you own, or launch with that name's "
                f"token (`gfso agent {stranger}`, then GFSO_TOKEN=<token>)")
        holder = _holder_of(ba.arguments.get("engine"), name, ba.arguments) if p.a_page else None
        signer = named[0] if named else holder if holder in p.signs_as else p.name
        if client_kind() is not None and isinstance(e := ba.arguments.get("engine"), Engine):
            e.performs_in_chat(signer)        # …a stream's name moving over MCP — taken or launched with — works in a chat
        # …into a signer the verb requires; one it defaults reads the caller (`caller_id`), and its omission keeps its
        # meaning (a root created naming no issuer is self-assigned)
        a, at = list(a), list(sig.parameters)
        for s in (s for s in signers if not ba.arguments.get(s) and sig.parameters[s].default is inspect.Parameter.empty):
            if (i := at.index(s)) < len(a):
                a[i] = signer
            else:
                kw[s] = signer
        token = CALLER.set(p.signing(signer))
        try:
            return fn(*a, **kw)
        finally:
            CALLER.reset(token)
    # …and no door asks for a signer: omitted, the credential's default signs
    _call.__signature__ = sig.replace(parameters=[
        q.replace(default=None) if q.name in signers and q.default is inspect.Parameter.empty else q
        for q in sig.parameters.values()])
    return _call


def _held_said(name: str, fn):
    """`fn`, a move on a node (`DOOR_KEYS`; a check is none), its answer saying what waits for Start while a server's start
    holds the project (`Stops.held_until_start`) — on every move that landed: which of them would start something is the
    dispatcher's to know."""
    if name not in DOOR_KEYS or name in CHECKS:
        return fn

    @functools.wraps(fn)
    def _call(engine, *a, **kw):
        out = fn(engine, *a, **kw)
        lands = isinstance(out, dict) and not (is_refusal(out) or out.get("held") or out.get("writing"))
        return {**out, "waits_for_start": why} if lands and (why := engine.stops.held_until_start()) else out
    return _call


# The COMPLETE transport registry the doors bind — every verb wrapped so none of them can raise
# into one (`answering`, above), each signed by its call's credential (`_signed`).
def _says_what_it_carries(name: str, fn):
    """`fn`, a re-issue of a node, its answer saying what becomes of the work a role's session left in its place on this host
    where the project has a container since (`workspaces.carried_over`)."""
    if name not in ("revise", "reassign", "edit_criteria"):
        return fn

    @functools.wraps(fn)
    def _call(engine, task_id, *a, **kw):
        out = fn(engine, task_id, *a, **kw)
        lands = isinstance(out, dict) and not (is_refusal(out) or out.get("held"))
        return {**out, "undelivered_work": said} if lands and (said := carried_over(engine, default_agents(), task_id)) else out
    return _call


def _at_a_door(name: str, fn):
    """`fn` as a door calls it: off its call where it runs a model."""
    return (_written_past_its_call(fn) if name == "auto_decompose" else
            _off_the_call(name, fn, OFF_THE_CALL[name]) if name in OFF_THE_CALL else fn)


TOOLS = {name: answering(_signed(name, timed(name, _mode_lock(name, _held_said(name, _says_what_it_carries(name, _at_a_door(name, fn)))))))
         for name, fn in _RAW_TOOLS.items()}
# The same verbs for the system's own in-process moves: answering, never locked — the mode hands the
# work TO the system, so a lock here refused its own validation of every AUTO delivery (measured live).
SYSTEM_TOOLS = {name: answering(fn) for name, fn in _RAW_TOOLS.items()}
