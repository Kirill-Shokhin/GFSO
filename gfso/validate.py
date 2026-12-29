"""Validation — validating a delivery against its contract, one job in one module.

The verbs a door calls (`validate_result`, `validate_scope`: a read-only model run over a copy of the delivery, the
system's own run of its pinned checks beside it, the report recorded per criterion) and the dispatcher's validation of
what it holds (`auto_validate`, `auto_validate_scope`: which instrument is bound, its report, its signature where the
system issues). Reads neither the dispatcher (`gfso.delegate`) nor the verb registry (`gfso.tools_llm`): both read it.
"""
from __future__ import annotations

import copy
import hashlib
import logging
import subprocess
import time
from contextlib import ExitStack, contextmanager, suppress
from pathlib import Path
from typing import Optional

from gfso import past, store
from gfso.llm import llm_factory, session_calls
from gfso.executions import container_of, execution_of, machine, turns_execution, two_machines, where_it_runs
from gfso.workspaces import validator_workdir
from gfso.roster import AgentRegistry, default_agents
from gfso.adapters import clock, worktrees as W
from gfso.adapters.snapshots import BuildFailed, NotTheDelivery, Uncopied, copy_of, validated_at, snapshot, swap
from gfso.adapters.execution import NODES as _NODES, scratch_of
from gfso.adapters.llm.stats import stat_line, calls_of, the_call_was_cut, what_cut, what_stopped
from gfso.adapters.llm.structured import parse_structured, schema_instruction
from gfso.engine.acts import NO_ROW_YET
from gfso.engine.undecided import Undecided
from gfso.issuer import CONTACT_ROUND as _CONTACT, signal_ok as _signal, system_issues
from gfso.core.types import (BATCH, HOST, LAID, OWNER, AgentId, LLMProviderPort, PlaceUnavailable, STRUCTURAL, AgentsRefused, RoleLost, Signal, Stage, State,
                             TaskId, Verdict, system_decides)
from gfso.core.protocol.invariants import criterion_meant, red_set
from gfso.core.protocol.procedure import criterionless, laid_down_dirs, lands, probe_id, run_key
from gfso.core.protocol.accounting import NOT_ASKED_AGAIN, NOT_REACHED, NOT_RUN_RC, as_recorded, bottom_recorded, ran_held, with_engine_observations, with_words_performed
from gfso.core.graph.model import generation_of_task, project_now, project_state_bound
from gfso.observe import FRESH_S, OBSERVE_S, run_checks
from gfso.places import cheap_to_ask
from gfso.engine import CheckRunning, Engine, unread
from gfso.engine.events import emit_cb
from gfso.engine.loop import state_bound_left
from gfso.engine.validation import StaleRun, procedure_with, performed_alike, whole_waits_for_its_parts, within_a_scope
from gfso.engine.closures import verdict_provenance
from gfso.config import MODEL_DEFAULT, state_bound, validate_internal
from gfso.packets import (BUILT, TECH_REPORT, UNCOPIED, last_deliver_result, scope_order,
                          scope_validator_packet, validator_packet, file_tech_reports, snapshot_note,
                          change_text, closed_list, handed, serves_text, owed_probes)
from gfso.inflight import flight
from gfso.tools import answering

log = logging.getLogger(__name__)

def validate_internal_on() -> bool:
    """Is every node independently validated, INTERNAL ones included (`GFSO_VALIDATE_INTERNAL`)?

    The one owner of the question, so that the panel reporting it and the code obeying it cannot
    drift: `/api/runtime` is the measurement arm's only preflight, and a declared value that the
    mechanism does not actually have would let a run measure the wrong thing in silence. Read at
    call time — the dial is set per run, after import (§10.3 is the default; this restores
    every-node validation for measurement)."""
    return validate_internal()


#: What a validator may do: read and run, never write — the delivery is the executor's.
_VALIDATOR_TOOLS = ("Read", "Bash", "Glob", "Grep")

# The validator's report contract (parsed, never trusted): a value per written criterion and what it was observed on —
# no verdict word, no failed list, no citation of a pinned check: the engine computes the verdict as the AND of the
# entries (§2.3, Inv-3) and lays the system's own run of the pins over them (`accounting.with_engine_observations`).
_VALIDATOR_SCHEMA = {
    "type": "object",
    "properties": {
        "per_criterion": {"type": "array", "items": {
            "type": "object",
            "properties": {"criterion": {"type": "string"},
                           # …each word's meaning where the report is written (§2.3, Inv-3; §11.2 for
                           # `not_decidable`): two ⊥s apart — the instrument's, which another validation can cure, and
                           # the text's, which only its author repairs; one word for both sent a delivery that did not
                           # build to «rewrite the criterion» instead of rework (critic over cc4da2d)
                           "verdict": {"type": "string", "enum": ["pass", "fail", "undecidable", "not_decidable"],
                                       "description":
                                       "`pass` only when every behaviour its words state was observed holding; `fail` "
                                       "with an observation that refutes it — the delivery not building, not running or "
                                       "lacking what the criterion needs is such an observation; `undecidable` when "
                                       "nothing observed decides it; `not_decidable` only when the criterion's own words "
                                       "cannot be decided on any delivery — its `evidence` saying what in them makes it so"},
                           "evidence": {"type": "string", "description":
                                        "one line: the command and what it printed, or the file and what it holds"},
                           # WHAT WAS OBSERVED THAT DIFFERS FROM WHAT THE CRITERION STATES — as DATA: the divergence is
                           # the criterion's value and that value is fail (Inv-2, §12.8), so the engine refuses a
                           # `pass` carrying one; a waiver is the ISSUER's act, never a sentence inside a pass
                           # (`c_compiler`, 2026-09-20/21)
                           "divergences": {"type": "array", "items": {"type": "string"},
                                           "description": "each thing you OBSERVED that differs from what this "
                                                          "criterion states — what it demands, what the artifact did; "
                                                          "never what you did not observe; empty only if there were "
                                                          "none"},
                           # …AND WHAT WAS NOT OBSERVED, apart: ⊥, no divergence (§2.3, Inv-3). Filed under
                           # `divergences`, «I did not probe …» was refused to the person as «it is fail» (12-05)
                           "unobserved": {"type": "array", "items": {"type": "string"},
                                          "description": "each behaviour this criterion's words state that nothing "
                                                         "observed — you did not or could not probe it, and why; it "
                                                         "leaves the criterion undecided, neither pass nor fail; "
                                                         "empty only if there were none"},
                           # ONE ENTRY PER BEHAVIOUR THE WORDS STATE, keyed by it: a criterion is routinely a
                           # conjunction, and one probe over one conjunct passed it while another was broken (a root
                           # closed DONE so). An entry with no command or nothing printed is a behaviour named and
                           # observed by nothing: its criterion cannot pass (`invariants.underprobed`)
                           "observations": {"type": "array", "description":
                                            "one per behaviour the criterion's words state, in its own words — what "
                                            "can be false on its own; two clauses that cannot fail apart are one — "
                                            "each with what observed it: a command you ran "
                                            "here, or one the system ran (as the packet shows it), and what it printed",
                                            "items": {"type": "object", "properties": {
                                                "behaviour": {"type": "string"},
                                                "id": {"type": "string", "description":
                                                       "the [id] of the PINNED PROCEDURE this observation performs, "
                                                       "as the packet gives it — none for any other"},
                                                # …required on an observation of a PINNED PROCEDURE, by `performed`
                                                # (absent is ⊥): a schema cannot say «required where it names one»
                                                "held": {"type": "boolean", "description":
                                                         "on an observation of a PINNED PROCEDURE: true only if you "
                                                         "performed it and it held; false only if you performed it "
                                                         "and it did not hold; left out if you could not "
                                                         "perform it (the criterion is then undecidable)"},
                                                # …re-runnable by someone else in the delivered artifact's own
                                                # directory: validators cited scratch copies under new names with
                                                # their own interpreter's absolute path, commands that ran for them alone
                                                "command": {"type": "string", "description":
                                                            "the exact shell command, re-runnable as-is in the delivered "
                                                            "artifact's own directory: the delivered files by THEIR "
                                                            "names, no program by a path of this run's own (its copy, "
                                                            "its scratch, its lent interpreter)"},
                                                # …and an absence made to SHOW: a command that prints nothing cannot
                                                # tell «no matches» from «never ran» (MCP door, wave 23, 2026-09-03)
                                                "printed": {"type": "string", "description":
                                                            "what it printed that observes the behaviour, quoted as it "
                                                            "printed it — an absence counted (`grep -c … ` → `0`) or "
                                                            "`echo exit=$?`'s code, never nothing and never "
                                                            "fabricated"}},
                                                "required": ["behaviour", "command", "printed"]}}},
            "required": ["criterion", "verdict", "evidence", "observations", "divergences", "unobserved"]}},
        "tech_report": TECH_REPORT,
    },
    "required": ["per_criterion"],
}


def _instrument_of(llm, model: str) -> tuple:
    """(the tools it used, the model it ran on) — what a validator's record names about the run."""
    return getattr(llm, "last_tool_calls", None), getattr(llm, "_model", None) or model


def _keep_a_report_that_decided_nothing(engine, task_id: str, defects: str, text: str, claim=None,
                                        settled_held: list = ()) -> dict:
    """Keep a report that produced no verdict on the node — the one store `get_verdict` reads and the one ⊥ rule
    counts (`after_no_verdict`) — and say so to the caller: under delegation the caller is the dispatcher, which reads
    a verdict and nothing else, and an ordinary user polled `get_verdict` for four minutes on a validation already
    dead. One of a run the node was delivered again under (`claim`) counts nothing against the new delivery."""
    if claim is not None and engine.delivered_since(TaskId(task_id), claim.log_at):
        return {"verdict": None, "stale": _of_an_earlier_delivery(task_id)}
    try:
        engine.record_rejected_report(TaskId(task_id), defects, None, settled_held)
    except Exception:
        log.warning(f"could not keep the unreadable report on {task_id}", exc_info=True)
    return {"verdict": None, "report_text": text, "verdict_defects": defects,
            "refusals_on_this_node": engine.refusals_on_this_delivery(TaskId(task_id))}


#: the one ⊥ rule's three moves (§12.2: ⊥ is no event of the machine; the bound ends VALIDATING's wait), the word every
#: door routes on: nothing was asked — the stop's end waited out, then the first ask —; the one re-ask on this delivery;
#: ⊥ recorded — no further ask, the issuer's move or T_validate hands the node on (§12.4, §16.14)
NOT_STARTED, ASK_AGAIN, BOTTOM = "no-verdict:limit", "no-verdict", "no-verdict:spent"
#: `STRUCTURAL` on an answer of the door: a cause that refused the validation before any model ran and that no wait
#: lifts — an empty or absent working directory, no DELIVER on record, a base no session may run in (`AgentsRefused`), a
#: delivery with no scratch beside it to be copied into (a share). The system's door records it as the ⊥ of this delivery
#: with its cause, for the issuer (`_refused_at_the_door`): read as «nothing was asked», each was retried for 600 s
#: under a false «usage limit» (critic over 21d4c159). A copy that failed for a cause not the delivery's
#: (`snapshots.Uncopied`) is one of them where that cause lasts (`Uncopied.lasting`: no commit recorded, an object or the
#: whole delivery missing, the declared interpreter not there), and is not where a wait lifts it (a Docker error, a pack
#: outrunning its time, a full disk): nothing was asked, the validator is asked again, VALIDATING's bound ending the wait (§12.2)


def after_no_verdict(engine, task_id, started: bool) -> str:
    """THE ONE ⊥ RULE: what follows a validation of the node's current delivery that recorded no verdict — one count
    for every door, the system's and a hand ask. `started`: this run reached a model and its report was kept as ⊥ (a
    cut call, one that did not parse, one the record refused, one leaving criteria undecided and refuting nothing).

    ⊥ recorded (`BOTTOM`) once two reports on this delivery returned no value — the first ask and its one re-ask —, or
    at once where the one standing leaves only what no re-ask changes (`accounting.no_ask_changes`: a check past its
    whole bound, a criterion not decidable as written); else the one re-ask where this run started, over the
    whole contract and told why (`packets._refused_line`); else nothing was asked (`NOT_STARTED`: the account's limit,
    the place down, a transport or copy refused before a model ran), which counts nothing."""
    rec = engine.refused_report_for_this_delivery(TaskId(task_id))
    if bottom_recorded(rec):
        return BOTTOM
    return ASK_AGAIN if started and rec else NOT_STARTED     # …a re-ask only over a counted ⊥: none loops uncounted


def _validation_cap(task, graph) -> Optional[int]:
    """THE VALIDATOR'S PROCESS CAP IS WHAT IS LEFT OF THIS VISIT'S T_validate (§12.2) — one clock, as the
    executor's cap is its deadline. It was the adapter's fixed 900 s: on the delegated coreutils run
    four validations of rich nodes were cut at it mid-stream (725–913 s) and came back ⊥, paid for again
    on a slower tier. And the REMAINDER, not the whole bound: a retry after ⊥ runs in the same visit,
    and a validator outliving it would land its verdict on a node the clock has already handed on."""
    # …and never past the server's own T_validate, in or out of VALIDATING: a project's VALIDATING may be a person's
    # week to sign, while a model validator's process is the machine's, its hour the same in every project (critic)
    # The server's bound switched off (0): the adapter's own process cap, as before (critic)
    if not (machine := state_bound("VALIDATING")):
        return None
    left = (state_bound_left(task, project_now(graph).timestamp(), graph) if task.state.name == "VALIDATING" else None)
    return int(machine) if left is None else max(60, int(min(left, machine)))


def _no_start(llm, ended: str, place: str, error: str, structural: bool = False) -> str:
    """A validator run that never started, booked as its provider books one (`headless._never_started`): no answer.
    `structural`: for a cause no wait lifts (`STRUCTURAL`)."""
    llm.calls.append({"duration_ms": 0, "ended": ended, "place": place, "error": error, "at": time.time(),
                      **({STRUCTURAL: True} if structural else {})})
    return ""





def validation_execution(engine, task=None):
    """Where a validation of `task` runs — where its work was made (§10.2: the result as delivered) —, read ONCE for all of it — its model, scratch, exact checks and every batch: never the host
    for a project whose places stand in volumes. Each read the roster again, and a role lost meanwhile put the later ones on the host. A
    chat's work validates at the project's home. Nor over a base no session of its project may run in (`agents_refused`): a volume holding a base as a tree gave its
    validator its `.env` (critic)."""
    return _read_by_agents(execution_of(engine, None, task))


def _read_by_agents(ex):
    """`ex`, refused over a base no session of its project may run in (`agents_refused`)."""
    if ex.files is not HOST and (why := ex.agents_refused()):
        raise AgentsRefused(str(ex.base), why)
    return ex


def _refuse_validation(engine: Engine, task_id: str, deliverable, workdir, _llm, ex):
    """Should a validator run be spent here at all — and if not, the answer that says why.

    Six refusals, each bought by a run spent for nothing: an unknown node; children that
    have not settled (Thm 1 would reject the verdict anyway); an internal node, which
    self-verifies (§10.3); an empty working directory, where a validator would conclude from
    an empty room; a delivery that was never made; and no workdir at all. Returns
    `(reply_or_None, task, deliverable)` — resolving which delivery is being validated belongs
    to the same question."""
    task = engine.graph.get_task(TaskId(task_id))
    if task is None:
        return {"error": f"unknown task {task_id}"}, None, None
    if ob := unread.blocker(engine.graph, task_id):
        return {"task_id": task_id, "state": task.state.name, "verdict": None,
                "error": f"not validating {task_id} yet: {ob['why']}. {ob['opens_with']}."}, None, None
    # DON'T SPEND A MODEL ON A VERDICT THE GATE WILL REFUSE. A parent's result is the AND over its
    # children (Thm 1), so while one is still open there is nothing to validate — and the PASS gate
    # already knows it: the verdict would be rejected on arrival. The dispatcher checks this before
    # auto-validating; the hand-called door did not, so the cost fell on whoever asked. Measured
    # 2026-08-20: a root was validated with a person's node still OFFERED, the report honestly
    # reported the missing piece, and the node sat in VALIDATING with the work still undone.
    # DELIVER itself stays admissible exactly as §12.4 writes it — this refuses the model run, not
    # the signal.
    # THE SAME PREDICATE THE GATE USES. This asked whether the children had "settled" and counted
    # an ESCALATED one as settled — while the PASS gate requires every active child to have PASSED
    # (Thm 1). So a parent with an escalated child bought a full validator run whose verdict the
    # gate then refused: exactly the waste this pre-check exists to prevent, in the one case it
    # let through. Two spellings of one rule, and the looser one was the one that spent money.
    # …the owners themselves: the parts that have not landed (`open_parts`), and only where the PASS would wait for
    # them (`whole_waits_for_its_parts`) — at a seam the PASS lands over them (§12.8), and refusing the run there left a
    # hand record the only way to sign it (critic over session 475ba784)
    _t = engine.graph.get_task(TaskId(task_id))
    _open = engine.joins.open_parts(TaskId(task_id)) if whole_waits_for_its_parts(engine.graph, _t) else []
    if _open:
        return {"error": f"not validating {task_id} yet: it aggregates children that have not "
                         f"settled — " + ", ".join(f"'{c.id}' is {c.state.name}" for c in _open)
                         + ". A verdict here would be refused at the gate (Thm 1: the parent is the "
                           "AND over its children), so the run is not spent. Drive those nodes "
                           "first (`next_steps`); one that waits on a person waits.",
                "waiting_on": [str(c.id) for c in _open]}, None, None
    # A VALIDATION STANDS WHERE κ ENDS (`validation.observed_here`): at every seam and at the top of every
    # scope one executor session carries. A node inside such a scope is that executor's own work — the
    # scope's one validation at its top runs its criteria too (§10.3, §3.7).
    # …but any other node its holder may have checked whenever it calls: its own check at any node (§10.2), as the kit's
    # critic is called on a piece of work (the author, 2026-11-20) — read off the scope, never a mode
    if not engine.observed_here(TaskId(task_id)) and within_a_scope(engine.graph, task):
        return {"task_id": task_id, "state": task.state.name, "internal": True, "verdict": None,
                "note": "inside the scope of one executor session (its parent's whole was estimated to fit one): "
                        "self-verify by running its check yourself, put the evidence in the DELIVER "
                        "self_validation, and PASS it directly — the scope's validation at its top covers "
                        "it (GFSO_VALIDATE_INTERNAL=1 observes every delivery)."}, None, None
    # …NOR OVER A DELIVERY ALREADY VALIDATED: in rework the last DELIVER is the one that failed, and the next is not made —
    # a run bought there read the failed commit, and its verdict landed on the delivery made meanwhile (2026-12-03)
    if not engine.awaits_its_verdict(task.id):
        tree, commit = (engine.delivered(task.id) or (None, None))[:2]
        return {"task_id": task_id, "state": task.state.name, "verdict": None, "stale": f"{task_id} awaits its DELIVER",
                "would_validate": {"tree": tree, "commit": commit, "report": last_deliver_result(engine, task.id)},
                "missing": {State.ESCALATED: "ASSIGN", State.CANCELLING: None, State.ABANDONED: None}.get(task.state, "DELIVER"),
                "error": f"not validating {task_id}: no delivery of it awaits a verdict ({task.state.name}). "
                         f"A run now would validate {f'commit {commit[:12]} and ' if commit else ''}the report of its "
                         f"earlier delivery, already answered, voided or lapsed — {_what_is_missing(engine, task)}"}, None, None
    # …NOR OVER A REPORT NOBODY DELIVERED: a text typed in was validated, and its verdict stood on the recorded DELIVER
    recorded = None if engine.validates_before_delivery(task.id) else last_deliver_result(engine, task.id)
    if deliverable and recorded and deliverable.strip() != recorded.strip():
        return {"task_id": task_id, "state": task.state.name, "verdict": None, "recorded_report": recorded,
                "error": f"not validating {task_id} over the `deliverable` given: its DELIVER is on the record with "
                         f"another report, and a verdict stands on the delivery it read. Call it without "
                         f"`deliverable` to validate the recorded one: {recorded}"}, None, None
    # AN EMPTY TREE IS NOT A FAILING ONE. A validator opened where the work is not reports what it
    # honestly sees — "no implementation exists" — and that lands as a FAIL over every criterion, on
    # code that may be perfect. Measured 2026-08-21: a stale roster entry pointed the instrument at
    # another experiment's scratch directory and a root took a false FAIL on seventeen criteria,
    # which then drove the run into the loop that ended it. The validator does not get to conclude from
    # an empty room; refusing costs one comparison, and the alternative costs a run.
    # …AND THE SAME RULE ABOUT WHAT IS CHEAP TO ASK. This door stats the workdir and then enumerates
    # it, and asking either of a share whose host does not answer costs 7-21 seconds on the caller's
    # own thread — the cost the dispatcher's guard was built to avoid, in the one other place that
    # asks the same question of the same directory. A rule kept in two places moves in one of them,
    # which is the defect this repository keeps paying for; both now read `cheap_to_ask`. A network
    # workdir is therefore not pre-checked: the validator opens it and reports what it finds.
    if _llm is None and cheap_to_ask(workdir) and not any(
            q not in ("__pycache__", ".gfso-scratch") for q in workdir and ex.files.listdir(workdir) or ()):
        # …and the way OUT of the refusal depends on whether the roster was able to answer. It used
        # to read "`list_agents` shows where this node's executor works" in both cases — advice that
        # is a dead end for a node held by a person, and homework the server has already done for a
        # registered one (the caller reaches here only after `_registered_workdir` came back empty).
        _out = "point `workdir` at the delivery" if workdir else f"validate_result(task_id={task_id}, workdir='…')"
        return {"task_id": task_id, "state": task.state.name, "verdict": None, STRUCTURAL: True,
                "error": f"nothing to validate: the working directory {workdir!r} is empty or absent, a verdict there of "
                         f"the DIRECTORY, not the work — {_out}; the instrument's gap, not the executor's: do not send "
                         f"the node to rework over it (§2.3)"}, None, None
    # …NOR AN ASK PAST THE ONE ⊥ RULE, whoever asks — a door or the system (`after_no_verdict`): its ⊥ is recorded, and
    # what lifts it is a move on the contract, not another run (measured 2026-08-21: three ⊥ in a row, four runs, ~$0.5)
    if after_no_verdict(engine, task_id, False) == BOTTOM:
        n = engine.refusals_on_this_delivery(TaskId(task_id))
        return {"task_id": task_id, "state": task.state.name, "verdict": None, "refusals_on_this_node": n,
                "error": f"not validating {task_id} again: its ⊥ on this delivery is recorded — {n} report(s) could not "
                         f"decide every criterion, and no further run of the same tree changes that. Lifted by a move "
                         f"that is yours: "
                         + ("its issuer revises what it promises (`edit_criteria`) or records the verdict with what "
                            "they observed (`record_verdict`), or hands the node on (`reassign`): VALIDATING admits "
                            "none of its executor's signals." if task.state == State.VALIDATING else
                            "its holder CHALLENGEs the criterion no report could decide, and its issuer revises what "
                            "it promises (`edit_criteria`); a repair of what failed is a new tree, checked afresh.")
                         + " `get_verdict` shows what the refused reports did check."}, None, None
    deliverable = deliverable or last_deliver_result(engine, TaskId(task_id))
    if not deliverable:
        return {STRUCTURAL: True, "error": f"nothing to validate: {task_id} has no recorded DELIVER result — "
                                          f"pass `deliverable` explicitly (state {task.state.name})"}, None, None

    # NO WORKING DIRECTORY, SAID BEFORE ANYTHING IS SPENT — and said about THIS node. The refusal
    # came from the transport, several steps in: after the in-flight key was claimed and a client
    # built, phrased as a transport complaint that mentioned neither the node nor its state. The
    # caller learnt that something needed a directory, not that their node was waiting for a verdict
    # and where its work lives.
    if not workdir and _llm is None:
        return {"task_id": task_id, "state": task.state.name, "verdict": None, STRUCTURAL: True,
                "error": f"validate_result needs `workdir` — the directory the work was done in. A "
                         f"validator opened anywhere else validates an empty tree and fails correct "
                         f"work (measured). {task_id} is {task.state.name}; pass the workdir of the "
                         f"role that executed it (`list_agents` shows it), e.g. "
                         f"validate_result(task_id={task_id}, workdir='…')."}, None, None


    return None, task, deliverable


#: the validation rounds this process is running in right now — never pruned, whatever their age (`_validation_place`)
_LIVE_ROUNDS: set = set()


def _round_epoch(name: str) -> int:
    """The second a validation's round was made in, read off its name (`<node digest>_<epoch>`); 0 where it carries none."""
    tail = name.rsplit("_", 1)[-1]
    return int(tail) if tail.isdigit() else 0


def _validation_place(task_id: str, workdir, ex, graph=None, project=None):
    """Where the validator runs: a round of its own in the scratch beside the delivery, which its copy is read into.

    Two needs once collapsed into one: a fresh scratch per validation (a shared one let
    a run validate another's leftovers), and the working directory being the DELIVERY's (a
    validator opened in the scratch saw an empty tree and failed correct work). The
    scratch is a SIBLING of the delivery, so a criterion like "every file here belongs
    to this package" stays true. None: no scratch (a delivery on a share), and no validator runs."""
    scratch = None
    if workdir and cheap_to_ask(workdir):
        # …and not beside a delivery on a share: creating the scratch there is the same wait as
        # asking about it, in a place the caller cannot see. Without one, the validator is simply
        # offered no scratch — a path the code already carries (`place = … if scratch else None`).
        # BESIDE the delivery, not inside it. One dotted directory rather than a loose
        # `<task>_<epoch>/` per validation — and a SIBLING of the tree being validated, because a
        # criterion like "every file under the target dir belongs to this package" is then true:
        # our own scratch was sitting in the deliverable while the validator dutifully reported
        # everyone else's leavings (measured on the human door 2026-08-22).
        root = scratch_of(workdir, project, ex)
        # …a round of its own, never one an earlier validation in the same second holds: its batches are made fresh
        at = int(time.time())
        # …one path component, whatever the id spells: `db/schema` had a place and no round, a node stuck with no validator run (critic, ran)
        # …named by a digest of the node, not its id: the copy and the work its checks make lie below, and a long id put
        # their paths past Windows' 260 — `git init` refused in the validator's round alone, three validations of one
        # node read {} where the system's own run, in a short temp, passed (2026-11-22..24)
        key = hashlib.sha256(str(task_id).encode()).hexdigest()[:10]
        while ex.files.exists(scratch := str(root / f"{key}_{at}")):
            at += 1
        ex.files.mkdir(scratch)
        ex.files.mark(scratch)             # …its copies reclaimed where its validation is killed (`leftovers.reclaim_copies`)
        # Keep the recent ones (a verdict's evidence is worth reading after the fact) and drop
        # the rest: one directory per validation, inside the repository being validated, otherwise
        # accumulates for the life of the project — a rework loop alone makes several.
        # …nor an issuer's contact running in this scratch beside them (`issuer._contact_place`): it removes itself
        # …what was laid for a lone round beside it (`LAID`) going with it
        # …the OLDEST by the epoch each round is named with, never by name (`<node>_<epoch>`: by name a node's every round
        # went before another's), and none a validation is still running in — this process's by its record of them
        # (`_LIVE_ROUNDS`), another's beside it by age, younger than VALIDATING's bound: pruned under a running batch,
        # its directory went (flake, 2026-11-10)
        _LIVE_ROUNDS.add(scratch)
        rounds = sorted((d for d in ex.files.listdir(str(root)) if not d.startswith(_CONTACT) and not d.endswith((LAID, OWNER))),
                        key=_round_epoch)
        live_since = at - (int(project_state_bound(graph, "VALIDATING")) or 0)
        for old in rounds[:-20]:
            if _round_epoch(old) >= live_since or str(root / old) in _LIVE_ROUNDS:
                continue
            with suppress(OSError):
                ex.remove_tree(str(root / (old + LAID)))
                ex.remove_tree(str(root / old))
    return scratch


def _validator_place(scratch: str, ex) -> str:
    """The validator's own writable root under its round (`execution._writable_root`), made where nothing stood: a
    directory or a link found there is refused, never copied into."""
    place = str(Path(scratch) / f"{BATCH}1")
    if ex.files.exists(place):
        raise OSError(f"{place} already stands: a validator's directory is made fresh")
    ex.files.mkdir(place)
    return place


def _registered_workdir(engine: Engine, task_id: str, validator: Optional[str]) -> Optional[str]:
    """Where the work is, asked of the ONE owner instead of of this door's own order.

    Both halves this door was built for are kept and neither is decided here any more: a
    `validator=` naming a role registered against the delivery is asked (the run that refused with
    "the working directory None is empty" while the roster held it — human door, 2026-08-22), and a
    plain call on a node whose Del is a registered role is answered from the graph rather than
    handed back as homework. What changed is the ORDER, which this door had wrong: it asked the
    roster before the graph, which is the priority a false FAIL over seventeen criteria already
    bought a correction for on the dispatcher's side, in one copy of two (probed 2026-09-07 —
    the two doors sent the validator to different directories for the same node).
    """
    reg = default_agents()
    return validator_workdir(engine, reg, TaskId(task_id), named_validator=validator)


def _the_validators_answer(engine, task_id, out, parsed, recorded, _cb, llm) -> dict:
    """Assemble what the caller reads from what was RECORDED — never from what was claimed.

    The record is the verdict: the engine demotes an under-probed criterion at the record,
    and a reply built from the report's own `verdict` field would hand back the claim the
    engine had just refused to store. Split out because the run and the answer are two
    things, and the second had grown to half the verb.
    """
    verdict = recorded.get("verdict") or parsed.get("verdict")
    failed = list(recorded.get("failed_criteria") or parsed.get("failed_criteria") or ())
    out.update({"verdict": verdict, "per_criterion": parsed["per_criterion"],
                "failed_criteria": failed,
                # WHO IT WAS RECORDED UNDER, read off the record. The reply echoed the `validator`
                # PARAMETER, so a run that named none answered `"validator": null` beside twelve
                # per-criterion verdicts and twenty Bash calls — while the docstring says
                # `get_verdict` names which validator validated (CLI door, wave 27, 2026-09-06).
                "validator": recorded.get("validator"),
                "tools_used": dict(getattr(llm, "last_tool_calls", None) or {})})
    if failed:
        # WHY IT FAILED, at the top of the answer. A FAIL came back as a list of criterion names
        # and a `per_criterion` array whose reason lives under `evidence`; the first read of a
        # refusal was "csv_parsing_robustness -> fail" and nothing else, and the person went
        # looking through the whole object for the sentence (measured on the human door
        # 2026-08-21). The verdict's reason is the point of reading a verdict.
        _ev = {p.get("criterion"): p.get("evidence", "") for p in parsed["per_criterion"]
               if p.get("criterion") in set(failed)}
        out["why_failed"] = _ev
    if verdict != parsed["verdict"]:
        # Say it out loud: the difference between what a validator claimed and what its evidence
        # earned is exactly the thing this instrument exists to surface.
        out["verdict_demoted_from"] = parsed["verdict"]
    # Tell the issuer the ONE signal this verdict calls for — the evidence tool never signals, and a
    # bare verdict left agents guessing (observed live: after a FAIL an agent sent PASS from REWORKING,
    # which the FSM refused, and it hung). The directive rides where the agent looks: this reply.
    # …and say it against the node's CURRENT state, not against the verdict alone. A verdict can
    # be read after the graph has already moved — the dispatcher's own validator signs on
    # delivery, so by the time a caller asks, the node may be DONE. Measured live (2026-08-20):
    # `validate_result` told an agent to `signal FAIL` on a node already DONE/PASS, and on
    # another to `signal PASS`, which the FSM refused ("PASS is not valid in state DONE"). One
    # of those obeyed would have dropped accepted work. A directive is an instruction to act,
    # so it must be about the graph as it stands.
    _node = engine.graph.get_task(TaskId(task_id))
    _state = _node.state.name if _node is not None else None
    if _state != "VALIDATING":
        out["next"] = (
            f"Nothing to sign: '{task_id}' is {_state}, not VALIDATING — this verdict was read "
            f"after the graph moved on (a registered validator signs on delivery, so the node "
            f"may already be settled). Read it as a RECORD, not as an instruction; check the "
            f"node before acting.")
    elif verdict == Verdict.PASS:
        out["next"] = (f"Now sign it: signal(task_id={task_id}, signal=PASS). This recorded verdict is what "
                       f"unlocks your PASS at the seam (verifier ≠ executor, §10.3).")
    else:
        out["next"] = (f"Now sign it: signal(task_id={task_id}, signal=FAIL, failed_criteria={failed}). "
                       f"The node returns to REWORKING; then fix EXACTLY those criteria and DELIVER again "
                       f"(do NOT send PASS from REWORKING — re-deliver, and the next validation decides).")
    _cb(f"{task_id}: validator verdict {verdict}"
        + (" (demoted from PASS — a criterion's behaviours were never observed)"
           if verdict != parsed["verdict"] else "")
        + (f" — failed: {', '.join(failed)}" if failed else "")
        + f" · {stat_line(llm, since=0)}")
    return out


def _ready_to_validate(engine, task_id, deliverable, workdir, validator, model, _llm, _progress):
    """Everything that can refuse BEFORE a validator is paid for, and the claim on the slot.

    Returns `(refusal, ctx)`: a refusal dict and None, or None and everything the run needs.
    Separate because `validate_result` answers two questions — may this run at all, and what did
    the validator say — and the first had grown into the body of the second.
    """
    workdir = workdir or _registered_workdir(engine, task_id, validator)
    ex = validation_execution(engine, task_id)
    read = engine.claims.delivery(task_id)     # …the delivery everything below is read of
    _stop, task, deliverable = _refuse_validation(engine, task_id, deliverable, workdir, _llm, ex)
    if _stop is not None:
        return _stop, None
    _cb = emit_cb(engine, "validate_result", _progress)
    llm = _llm or llm_factory(model, execution=ex)
    if not runs_agents(llm):
        return {"error": f"validate_result needs a provider that runs agents (tool calling): {model!r} answers "
                         f"one-shots only — `gfso provider-check {model}` names the roles it can hold"}, None
    # the claim names the delivery THIS run reads — the node's generation (§10.3 gate) — and where the log stood. Not
    # taken before the reading: a call about to be refused then read as a run in flight, and held off one that would run
    claim = _claimed(engine, task_id)
    if claim is not None and (claim.key != read or _elsewhere(claim, ex)):      # …FAILed, delivered or consented to again between: what was read is not claimed
        engine.claims.end_validation(claim)
        why = _of_an_earlier_delivery(task_id)
        return {"task_id": task_id, "state": task.state.name, "verdict": None, "stale": why, "error": why}, None
    if claim is None:
        # `verdict: None` EXPLICITLY, and said. The reply had no `verdict` key at all, so a caller
        # doing the obvious `.get("verdict")` got exactly the value this verb's own help says must
        # never be read as a pass — indistinguishable from "the report did not parse" (CLI door,
        # 2026-09-02). Suppressing the duplicate spawn is right; answering in a shape that reads as
        # ⊥ to a naive caller is not.
        return {"task_id": task_id, "state": task.state.name, "inflight": True, "verdict": None,
                "note": "a validator run is already in flight for this node generation "
                        "(node, iteration, reopens) — duplicate spawn suppressed. This is NOT a "
                        "verdict and not a failure to produce one: the running validator's verdict "
                        "lands by itself, and `get_verdict` reads it when it does. "
                        # …AND THE ARGUMENTS OF THIS CALL WENT NOWHERE, WHICH IS THE HALF THAT
                        # MATTERED. A caller escalating the tier reads "suppressed", waits, and gets
                        # a verdict from whatever was already running — so a `model` they chose
                        # deliberately silently did not apply, and nothing in the reply said which
                        # model would actually answer. Measured on the MCP door (wave 23,
                        # 2026-09-03): "I could never tell whether my escalation had taken effect."
                        "NOTE — this call started NOTHING, so any `model` or `workdir` you passed "
                        "was not applied: the verdict that lands is the running validator's, on its own "
                        "settings. "
                        # …where an instrument is BOUND to the node, the dispatcher takes the freed slot again
                        # immediately, so a hand-run on another model never wins it (MCP door, wave 24, 2026-09-04)
                        "If an instrument is BOUND to this node it will take the slot again as soon "
                        "as it frees, so a hand run cannot win the race; after its one re-ask on this "
                        "delivery the ⊥ is recorded and said. Validating it yourself — `record_verdict` "
                        "with what you observed — is the door that does not queue behind it."}, None
    return None, (claim.handed.task, deliverable, llm, _cb, claim, workdir, ex)


def runs_agents(llm) -> bool:
    """Does `llm` run agents (tool calling), not one-shots only?"""
    return llm.runs_agents if isinstance(llm, LLMProviderPort) else hasattr(llm, "run_agent")


def committed_head(place) -> Optional[tuple]:
    """(tree, commit) of `place`'s HEAD where it is the top of a git repository with a commit, else None."""
    head = W.git(place, "rev-parse", "--verify", "-q", "HEAD^{commit}").stdout.strip() if place and W.is_repo_top(place) \
        else ""
    return (W.git(place, "rev-parse", f"{head}^{{tree}}").stdout.strip(), head) if head else None


def read_only_run(engine: Engine, task_id: str, llm, system: str, prompt_of) -> tuple:
    """(text, seen, model) of a read-only agent over the node's tree, validating nothing — the critic's (`critic.critique`): while
    the node is its executor's (OFFERED, EXECUTING, REWORKING) its place's HEAD, the work as it now stands — in rework the
    last DELIVER is the tree that failed —, from VALIDATING on the commit its last DELIVER recorded; checked out as a
    validator's copy is (`snapshot` into a round of its own beside the place, `_validation_place`), in the turn's place, stood in where the
    place stands in it (`validated_at`), and run in with the validator's tools.
    `prompt_of(seen)` writes the run's prompt; `seen`: {place, tree, commit} of what the run was given, or {unseen: why}
    where no copy stood — the prompt then a one-shot over what it says, the tree read by no one; `model`: what it ran on,
    as a validator's record names it (`_instrument_of`)."""
    t, model = engine.graph.get_task(TaskId(task_id)), _instrument_of(llm, "")[1]
    # …where its model runs: the turn's place, the work read out of the one it stands in through the store (`_read_by_id`)
    ex, stands = _read_by_agents(turns_execution(engine)), where_it_runs(engine, None, t)
    work = validator_workdir(engine, default_agents(), t.id)
    place = str(ex.base) if work and machine(stands) != machine(ex) else work
    at_work = t.state in (State.OFFERED, State.EXECUTING, State.REWORKING)
    of = ((*h, None) if (h := committed_head(work)) else None) if at_work else engine.delivered(t.id)
    why = ("its provider runs no agents" if not runs_agents(llm) else
           "it has no place" if not place else
           f"{place} is not the top of a git repository with a commit" if of is None and at_work else
           "no delivered commit is on record" if of is None else "")
    scratch = None if why else _validation_place(task_id, place, ex, engine.graph, engine.project_name)
    room = str(Path(scratch) / f"{BATCH}1") if scratch else None
    with ExitStack() as held:
        copy = None
        if room:
            held.callback(_LIVE_ROUNDS.discard, scratch)
            held.callback(ex.release, room)
            ex.files.mkdir(room)
            try:
                copy = held.enter_context(snapshot(_read_by_id(engine, of, work, ex, stands), Path(room) / "delivery", ex,
                                                   delivered=of, built=[], unbuilt_ok=True))
            except (Uncopied, NotTheDelivery, PlaceUnavailable) as e:
                why = f"no copy of it: {e}"
        elif not why:
            why = f"no scratch beside {place} to copy it into"
        if copy is None:
            seen = {"unseen": why}
            return llm.complete(prompt=prompt_of(seen), context=system), seen, model
        seen, here = {"place": str(place), "tree": of[0], "commit": of[1]}, validated_at(copy, place, ex)
        return swap(llm.run_agent(system, prompt_of({**seen, "copy": here}), allowed_tools=_VALIDATOR_TOOLS,
                                  cwd=here), here, place), seen, model


def _before_its_delivery(engine: Engine, task_id: str, workdir, validator) -> Optional[dict]:
    """{tree, commit, workdir, deliverable} of a check before the delivery — a seam the person issued, at work, its
    holder's place a repository's top with a commit —, the refusal naming what is missing, or None: no such check here,
    the validation as it always was."""
    t = engine.graph.get_task(TaskId(task_id))
    # …a check already running is not skipped here: the claim answers it (`CheckRunning`) — skipped, a second call in
    # the same instant fell to the plain path on a node at work and could leave no verdict (critic over d7f8dc5)
    if t is None or t.state not in (State.EXECUTING, State.REWORKING) or not engine.persons_seam(t.id):
        return None
    place = (workdir or validator_workdir(engine, default_agents(), t.id)
             or _registered_workdir(engine, task_id, validator))
    if not (head := committed_head(place)):
        return {"task_id": task_id, "state": t.state.name, "verdict": None,
                "error": f"nothing to check before {task_id}'s delivery: {place or 'no place'} is not the top of a git "
                         f"repository with a commit — the check validates the committed tree you will deliver; commit "
                         f"your work there, or pass `workdir=` naming that repository"}
    tree, head = head
    return {"tree": tree, "commit": head, "workdir": str(place),
            "deliverable": f"the committed tree of {task_id} at {place} (commit {head[:12]}), checked before its "
                           f"delivery: what the holder will hand in"}


def validate_result(engine: Engine, task_id: str, deliverable: Optional[str] = None,
                  model: str = MODEL_DEFAULT, workdir: Optional[str] = None,
                  validator: Optional[str] = None,
                  _llm=None, _progress=None) -> dict:
    """Validate EXECUTION (≠ `review_decomposition`, which checks the decomposition PLAN): spawn ONE independent
    read-only validator agent (Read/Bash/Glob/Grep — it RUNS tests; executed evidence outranks assessment)
    against the node's criteria + the executor's DELIVER report, recording per-criterion verdicts and
    `failed_criteria`. Call it while the node is VALIDATING, after every delivery. Answers at once: a refusal or a
    run already in flight as itself, else `{running, checks: {tree, commit}}` while the validator runs on in the
    server (minutes) — its verdict lands on the record, `get_verdict(task_id=task_id)` reads it, the node is in flight on
    `next_steps` meanwhile, and a second call starts no other; the one wait on it is the server's (`gfso wait`). This tool is the
    EVIDENCE INSTRUMENT — it never signals ITSELF: you (the issuer) read the report and send PASS or
    FAIL(failed_criteria=...) (verifier = issuer, §10.3; the validator is a fresh context, never the
    work's executor). One case looks otherwise and is not: when a `llm-validator` ROLE is registered
    and the node's ISSUER is automated (the standing agent id, or a registered role — a person who
    names themselves keeps the signature and only the validation is done for them),
    the dispatcher runs that instrument on every delivery and relays ITS verdict as the issuer's
    signal — so a node can reach DONE with no signal from you. That is the registered instrument
    acting, not this verb; `get_verdict` names which validator validated. (Said here because an agent
    read the old sentence and waited to be asked for a PASS that was never coming.) `deliverable` defaults to the node's last DELIVER result from the audit log —
    pass it explicitly if the server restarted since delivery. `workdir` defaults to the registered
    workdir of the node's Del (or of `validator`) — pass it only when the work is somewhere the roster does not say. `verdict: null` = the validator's report
    did not parse; NEVER read that as pass — the raw report_text is attached for your own assessment
    (`get_verdict` shows what a refused report did manage to check).

    At a seam the person issued, called by its holder while the node is at work (EXECUTING, REWORKING), it checks the
    holder's committed tree before the delivery: the same validator over that commit, recorded as a check of that tree,
    no state moved. Its DELIVER of that tree is admitted once that check passes (`validation.unchecked_at_his_seam`)."""
    if engine.validates_before_delivery(task_id):
        return _a_check_running(engine, task_id)
    if (before := _before_its_delivery(engine, task_id, workdir, validator)) is not None:
        if before.get("error"):
            return before
        with ExitStack() as held:
            try:      # …the claim on the check, taken at once: a second started with it starts nothing
                held.enter_context(engine.validating_before_delivery(task_id, before["tree"], before["commit"]))
            except CheckRunning:
                return _a_check_running(engine, task_id)
            out = _validated(engine, task_id, deliverable or before["deliverable"], model, before["workdir"],
                             validator, _llm, _progress)
        return {**out, "checked_before_delivery": {"tree": before["tree"], "commit": before["commit"]}}
    return _validated(engine, task_id, deliverable, model, workdir, validator, _llm, _progress)


def _a_check_running(engine: Engine, task_id: str) -> dict:
    """The answer to a check asked while one of the node's committed tree before its delivery runs."""
    tree, commit = (engine.delivered(TaskId(task_id)) or (None, None))[:2]
    return {"task_id": task_id, "inflight": True, "verdict": None, "checks": {"tree": tree, "commit": commit},
            "note": f"a check of {task_id}'s committed tree before its delivery is running now: this call started "
                    f"nothing, and its verdict lands by itself — `get_verdict(task_id={task_id})` reads it"}


def _validated(engine: Engine, task_id: str, deliverable, model, workdir, validator, _llm, _progress) -> dict:
    """The validator run `validate_result` makes, once whether it checks a tree before its delivery is decided."""
    _stop, _ctx = _ready_to_validate(engine, task_id, deliverable, workdir, validator, model,
                                 _llm, _progress)
    if _stop is not None:
        return _stop
    task, deliverable, llm, _cb, inflight_key, workdir, ex = _ctx
    try:
        llm.on_tick = _cb
        llm.stage_hint = f"{task_id} node-validator({validator or 'standalone'})"   # names whose trace it is
        _cb(f"{task_id}: independent validator (read-only agent) over the deliverable…")
        out, text = _validation_pass(engine, task_id, [(task, deliverable)], {task_id: inflight_key}, workdir,
                                     validator, model, llm, _cb, ex=ex)
        out["state"] = task.state.name
        if out.get("error"):
            # The transport refuses to spawn an agent with no working directory (it would run in the state home
            # and validate artifacts it cannot see — a WRONG verdict, not a missing one). Reported as a result
            # rather than raised, because the caller is an agent session.
            return {"task_id": task_id, "state": task.state.name, "verdict": None,
                    "error": f"{out['error']} — call validate_result(task_id=task_id, workdir=…)",
                    **({STRUCTURAL: True} if out.get(STRUCTURAL) else {})}
        if "verdicts" not in out:
            _cb(f"{task_id}: {out.get('verdict_defects') or 'validator report did not parse'} (verdict=null) · "
                f"{stat_line(llm, since=0)}")
            return out
        recorded, said = out.pop("verdicts")[task_id], out.pop("reports")[task_id]
        if recorded.get("stale"):        # …an earlier round's run: no verdict, and no ⊥ of the round at work either
            return {**out, "verdict": None, "stale": recorded["error"]}
        if recorded["verdict"] is None:
            # …what follows, by the one ⊥ rule (`after_no_verdict`): the one re-ask, or the ⊥ recorded
            _n = recorded["refusals"]
            out.update({"verdict": None, "verdict_defects": recorded["error"], "report_text": text,
                        "refusals_on_this_node": _n,
                        "what_to_do": (
                            f"the probes are the INSTRUMENT's to write, not yours: one more run is "
                            f"the move, or record your own verdict with what you observed "
                            f"(`record_verdict`)" if after_no_verdict(engine, task_id, True) == ASK_AGAIN else
                            f"its ⊥ on this delivery is recorded ({_n} report(s) could not decide every criterion), "
                            f"which is about the CONTRACT, not the run, so no further run here is made. Its issuer "
                            f"revises what this node promises (`edit_criteria`) or records the verdict with what they "
                            f"observed (`record_verdict`); its executor CHALLENGEs the criterion no report could decide. "
                            f"`get_verdict` shows what the refused reports did manage to check.")})
            _cb(f"{task_id}: validator report is NOT a verdict — {recorded['error']} · {stat_line(llm, since=0)}")
            return out
        return _the_validators_answer(engine, task_id, out, said, recorded, _cb, llm)
    finally:
        engine.record_llm_usage(Stage.VALIDATOR, llm, TaskId(task_id))   # the validator's own spend, recorded
        engine.claims.end_validation(inflight_key)


def _naming_the_node(schema: dict) -> dict:
    """The node validator's report schema, each per-criterion entry naming the node it is about."""
    out = copy.deepcopy(schema)
    item = out["properties"]["per_criterion"]["items"]
    item["properties"]["task_id"] = {"type": "string", "description":
                                     "the node this criterion belongs to — its id exactly as its heading gives it"}
    item["required"] = list(item["required"]) + ["task_id"]
    return out


#: A scope's report: the node validator's, each entry naming its node. One run validates every node of the
#: scope, and a FAIL still names the node it is about, so attribution stays inside the scope (§4.4).
_SCOPE_VALIDATOR_SCHEMA = _naming_the_node(_VALIDATOR_SCHEMA)





def _entries_by_node(text: str, parts: list, schema: dict, own: bool) -> Optional[tuple]:
    """({node id: its per-criterion entries, as the record reads them}, {node id: what its report said of it}) read off
    the validator's one report — None where it did not parse.

    `own`: the report is about ONE node, on its own packet — every entry is that node's, whatever it names, so an entry
    about a criterion it does not have is refused at the record as an answer to another contract. Otherwise each entry
    goes to the node it names, or by its criterion's name where exactly one node has that criterion, and is dropped
    where neither places it: the node it belonged to is then short of it, which its record refuses (⊥). What a report
    said of a node is its entries' conjunction (§2.3): the report writes no verdict word and no failed list."""
    parsed = _shaped(parse_structured(text or "", schema))
    if parsed is None:
        return None
    owners: dict = {}
    for task, _, crits in parts:   # …over the WHOLE contract
        for name in dict.fromkeys([c.name for c in crits] + [c.name for c in task.spec.criteria]):   # (critic r5)
            owners.setdefault(name, []).append(str(task.id))
    out: dict = {str(t.id): [] for t, _, _ in parts}
    for e in parsed.get("per_criterion") or ():
        # every reader below reads the contract's name, never the label as the validator decorated it
        e = {**e, "criterion": criterion_meant(e.get("criterion"), list(owners))}
        tid = next(iter(out)) if own else _named_node(e)
        # …by its criterion's name only where it names no node: naming one outside this validation, a consumer's seam
        # entry was credited to its sibling's like-named seam (critic over the round, 2026-10-19)
        if not tid and len(owners.get(str(e.get("criterion")), ())) == 1:
            tid = owners[str(e.get("criterion"))][0]
        if tid in out:
            out[tid].append(as_recorded(e))
    said = {tid: {"verdict": Verdict.FAIL if red_set(es) else Verdict.PASS, "failed_criteria": red_set(es)}
            for tid, es in out.items()}
    return out, said


def _named_node(x: dict) -> str:
    """The node a scope report's item names in `task_id`, as its heading gives it, the validator's quoting taken off."""
    return str(x.get("task_id") or "").strip().strip("`'\"").strip()


def _shaped(parsed: Optional[dict]) -> Optional[dict]:
    """The report in the shape it is read in, or None — a report that did not parse. `parse_structured` checks keys, not
    types: entries or observations that are not objects broke the read uncaught."""
    ok = (parsed is not None and isinstance(parsed.get("per_criterion") or [], list)
          and all(isinstance(e, dict) and isinstance(e.get("observations") or [], list)
                  and all(isinstance(o, dict) for o in e.get("observations") or ())
                  for e in parsed.get("per_criterion") or ()))
    return parsed if ok else None


def _what_is_missing(engine: Engine, task) -> str:
    """The move that brings `task` a delivery to validate, and whose it is, read off its state."""
    deliver = f"{task.assignee}'s DELIVER of the work as it now stands; its validation reads that commit and that report"
    issuer = engine.graph.issuer_of(task.id)
    return (f"it stands at its issuer's decision: {issuer}'s re-ASSIGN (`revise(task_id={task.id}, spec=<the corrected contract>)`) comes first, then "
            f"{deliver}" if task.state == State.ESCALATED else
            f"{issuer}'s answer comes first, then {deliver}" if task.state in (State.CHALLENGED, State.BLOCKED) else
            f"it is closed, and no DELIVER follows" if task.state in (State.CANCELLING, State.ABANDONED) else
            f"what is missing is {deliver}")


def _of_an_earlier_delivery(task_id) -> str:
    """What a run whose delivery of `task_id` stands no more is said to be: no answer to the one that does."""
    return f"{task_id} moved on while this run read its earlier delivery: it answers nothing about what stands now"


def _elsewhere(claim, ex) -> bool:
    """Does the claim say its node's work is not where `ex`, read before it, runs — its version consented to again between?"""
    return claim.here is not None and claim.here != (ex.files is HOST)


def _claimed(engine: Engine, task_id):
    """The claim on the node's delivery, None where one is held: the log's place first, then what it names — read
    before it, a delivery made in between was answered by a run over the earlier one's report —, all its validation will
    run and show of the node read with it, of one moment (`packets.Handed`), and asked of the engine by nothing after."""
    with engine.graph.one_reading():
        if not (claim := engine.claims.begin_validation(TaskId(task_id))):
            return None
        got = handed(engine, task_id)
    return claim.over((got.delivered or (None,))[0], got)


def _last_delivered(reads: dict) -> Optional[tuple]:
    """(tree, commit, build) of the last of the deliveries `reads` ({node: its `Handed`}) holds — the tree their one place
    stood at when it was last handed in —, None where none recorded a commit."""
    last = max((r for r in reads.values() if r.delivered), key=lambda r: r.at, default=None)
    return last and last.delivered


def _record_node(engine: Engine, task, entries: list, validator, llm, claim, model, workdir, scratch,
                 unchecked: bool = False, settled_held: list = ()) -> dict:
    """Record ONE node's own verdict over its entries — by `record_exec_verdict` over that node alone, so every gate a
    node's record passes (a verdict at all, pinned probes run, divergences, probes, underprobed) applies to
    it unchanged. {verdict, failed_criteria, validator}, or verdict None with the refusal.

    RECORD FIRST, THEN SPEAK. What is recorded is not always what the entries said: a criterion whose named behaviours
    were never observed is demoted at the record (an unobserved conjunct cannot carry a pass, §2.3), so the caller
    reads the record — measured live, a claim read past the record closed a node DONE on evidence the engine had
    refused. A refused report is not a verdict (§2: V = ⋀ over ALL criteria; ⊥ is not pass): it is kept beside the
    node, where `get_verdict` shows what it did manage to check and the one ⊥ rule counts it (`after_no_verdict`)."""
    tools, _model = _instrument_of(llm, model)
    # THE ENGINE'S CONJUNCTION: V is the AND of the per-criterion values (§2.3) and the FAIL payload is their red set
    # (Inv-3), computed here from the entries over this node's criteria
    failed = red_set(entries, [c.name for c in task.spec.criteria])
    verdict = Verdict.FAIL if failed else Verdict.PASS
    try:
        # WHOSE INSTRUMENT SPOKE: the registered role's id when one drives this, else the verb's name
        rec = engine.record_exec_verdict(task.id, verdict, failed,
                                         validator or STANDALONE, per_criterion=entries,
                                         tools_used=tools, require_probe=True, generation=claim.generation,
                                         log_at=claim.log_at, tree=claim.tree, parts=claim.parts, model=_model,
                                         workdir=workdir, unchecked=unchecked,
                                         inputs_dirs=laid_down_dirs(procedure_with(task, claim.parts), scratch)) or {}
    except StaleRun as e:       # …a run of an earlier round decides nothing now, nor counts against the round at work
        return {"verdict": None, "failed_criteria": [], "error": str(e), "stale": True}
    except ValueError as e:
        if engine.read_an_earlier(task.id, claim.generation, claim.log_at):   # …no ⊥ of the delivery made while it ran
            return {"verdict": None, "failed_criteria": [], "error": _of_an_earlier_delivery(task.id), "stale": True}
        try:
            engine.record_rejected_report(task.id, str(e), entries, settled_held)
        except Exception:
            log.warning(f"could not keep the refused report on {task.id}", exc_info=True)
        return {"verdict": None, "failed_criteria": [], "error": str(e),
                "refusals": engine.refusals_on_this_delivery(task.id)}
    if rec.get("superseded"):
        return {"verdict": None, "failed_criteria": [], "stale": True, "error": _of_an_earlier_delivery(task.id)
                + f" — its {rec['verdict']} is on the record as that delivery's"}
    return {"verdict": rec.get("verdict") or verdict,
            "failed_criteria": list(rec.get("failed_criteria") or failed),
            "validator": rec.get("validator")}


def _scope_cap(batch: list, graph) -> Optional[int]:
    """A validation's cap, the system's run and its validator's alike: the longest bound left among the nodes it
    validates (`_validation_cap` is that bound for a validation of one). One run serves every node in it, and each
    node's own clock hands it on when its own bound passes; capped at the first-listed node's remainder, or the
    shortest, a top that had waited in VALIDATING cut a run over deliveries made seconds before to 119 s and 299 s, and
    every verdict in it came back ⊥ (critics, 2026-09-28)."""
    return max((c for t, *_ in batch if (c := _validation_cap(t, graph))), default=None)


@contextmanager
def _the_build(engine: Engine, parts: list, workdir, ex, built: list, delivered: Optional[tuple]):
    """THE ONE BUILD OF A VALIDATION: the commit DELIVER recorded for `parts` (`delivered`, as its claim read it), checked out by its id in the system's own
    scratch and built there (`snapshot`), what ran appended to `built` — yielded for the system's run of the checks,
    each on a fresh copy of it (`observe.run_checks`), and the validator's, on a copy of its own (`copy_of`): one
    delivery, one build (§11.3). Built once per run, the validator built it again in its copy — two builds a
    validation, more with batches. None where the delivery has no place: a goal acted out in the world. In the system's
    scratch, never the validation's round: the checks run the delivery's own scripts, and in the round a validator's copy
    follows they shared its container and CLI state and could plant or rewrite its tree (critic 3 over the validators
    slice). Raises `BuildFailed` / `NotTheDelivery` / `Uncopied` / `PlaceUnavailable` as `snapshot` does."""
    if not workdir:
        yield None
        return
    with ex.scratch("gfso-exact-", system=True) as tmp:
        ex.files.mkdir(str(at := Path(tmp) / "exact"))
        # …the tree DELIVER recorded, built, and never `git clean`ed: one emptied a shared place's copy inside an
        # enclosing repository (critic over the fresh copy). State an executor's own run left in a place with no
        # recorded commit is the pin's to start clean of (`EXACT_TEXT`)
        with snapshot(_read_by_id(engine, delivered, workdir, ex), at / "delivery", ex, delivered=delivered,
                      built=built) as tree:
            yield tree


def _observe_pins(engine: Engine, parts: list, workdir, tree: Optional[str], ex, procedure: dict,
                  touched: Optional[set] = None, model: str = MODEL_DEFAULT, reads: Optional[dict] = None) -> dict:
    """{(node, probe id): {matched, out, printed, note, …}} — what validating the criteria left to validate OWES
    (`packets.owed_probes`), run by the system itself ON THE DELIVERY: every pinned probe, own and parts', each on a
    fresh copy of `tree`, the built delivery (`_the_build`), with its inputs laid from the contract
    (`observe.run_checks`), once per validation and before the validator's run, the `exact` ones first. An exact probe builds what it runs and creates what it reads (`procedure.EXACT_TEXT`); one that is not
    is matched as a part of what it prints, and where it printed no part of its `expect` it failed
    (`accounting.the_systems_run`). A probe the system could not run is a row with a `note` and no `matched`, said in the record as not
    observed. Laid over the report before it is recorded (`accounting.with_engine_observations`); the place itself is
    never run in. `procedure`: {node: the parts' procedure its run runs} (`ValidationClaim.parts`); `reads`: {node: `Handed`}. `touched`: gets the
    delivered files the checks changed in their copies (`_validated_elsewhere`)."""
    every = [((str(task.id), pid), *x) for task, _, crits in parts
             for _, items in owed_probes(engine, task, crits, procedure[str(task.id)]) for pid, x in items]
    # …by the place of the node that carries each, as the claim read it (`Carried.here`): on this host only what stands here
    apart = {k for k, c, _, part in every if part and not c.here} if ex.files is HOST and workdir and two_machines(engine) else set()
    owed = [x for x in every if x[2].command.strip()]
    # …the exact ones first: where the budget ends, the pins left unrun are ⊥ for their criteria (`PAST_BOUND`), and the
    # next validation runs those alone, with the whole budget — and a landing's own before its settled neighbours'
    owed.sort(key=lambda x: (x[3] and lands(x[1]), not x[2].exact))
    # …a landing's re-ask goes on from the settled checks an earlier run on this delivery held (`_held_before`)
    before = {tid: _held_before(reads[tid]) for tid in {x[0][0] for x in owed if lands(x[1])}}
    held = {x[0]: {"matched": True, "rc": 0, "command": x[2].command, "expect": x[2].expect, **({APART: True} if x[0] in apart else {})} for x in owed
            if lands(x[1]) and run_key(x[2]) in before[x[0][0]]}
    probes = [x[:3] for x in owed if x[0] not in held]
    # …and a delivery with no place has no system run at all: no rows, the role is the instrument (N7's exception);
    # a row is the system's ⊥, which no validator's run lifts
    words = [x[:3] for x in every if x[0] in apart and x[2].in_words]
    if not ((owed or words) and workdir):
        return {}
    # …ONE BUDGET for both machines: what one has spent the other has not
    t0, budget = clock.awake(), _pins_budget([*probes, *words], _scope_cap(parts, engine.graph))
    here = [x for x in probes if x[0] not in apart]
    rows = dict(run_checks(ex, here, workdir, validated_at(tree, workdir, ex), budget, touched) if tree and here else [])
    why = "its inputs could not be laid" if ex.shell() else "no shell to run it in"
    out = held | {k: rows.get(k) or {"note": f"not run: {why}"} for k, _, _ in here}
    return out | _run_in_the_container(engine, parts, [x for x in probes if x[0] in apart], words, model,
                                       budget - (clock.awake() - t0), _last_delivered(reads)) if apart else out


#: a check's row on this host where its node is not placed here: whether it held, and nothing of what it is or printed
APART = "apart"


def _run_in_the_container(engine: Engine, parts: list, probes: list, words: list, model: str, budget: float,
                          delivered: Optional[tuple]) -> dict:
    """{key: its row, marked `APART`} of the checks of a delivery validated on this host whose node no chat accepted
    here: commands and checks in words alike run there, over a second copy of the same commit, in what is left of
    the validation's budget. A container that is down, or a time that ended, leaves them «not run» — ⊥, never a FAIL of the
    delivery, never this host's (SECURITY.md)."""
    rows, t0 = {}, clock.awake()
    left = lambda: budget - (clock.awake() - t0)
    try:
        box = container_of(engine)
        with _the_build(engine, parts, str(box.base), box, [], delivered) as tree:
            if left() >= 1:
                rows = dict(run_checks(box, probes, str(box.base), tree, left())) if probes else {}
            if words and left() >= 1:
                rows |= _performed_there(engine, parts, words, model, box, tree, left())
        why = NOT_REACHED
    except (BuildFailed, NotTheDelivery, Uncopied, PlaceUnavailable, OSError, KeyError, ValueError, subprocess.SubprocessError) as e:
        why = f"not run: the project's container could not run it ({type(e).__name__})"
    # …one that found no program there decides nothing, and which it was is a word it printed: not said here
    unfound = {"note": "not run: a program it needs is not in the container"}
    return {k: {**(unfound if (r := rows.get(k) or {"note": why}).get("rc") in NOT_RUN_RC and not r.get("matched") else r), APART: True}
            for k, _, _ in [*probes, *words]}


_WORDS_SCHEMA = {"type": "object", "required": ["checks"], "properties": {"checks": {"type": "array", "items": {
    "type": "object", "required": ["id"], "properties": {
        "id": {"type": "string", "description": "the [id] of the PINNED PROCEDURE, exactly as given"},
        "held": {"type": "boolean", "description": "true only if you performed it and it held; false only if you performed it "
                                                   "and it did not hold; left out if you could not perform it"},
        "printed": {"type": "string", "description": "the command you ran for it and what it printed"}}}}}}


def _performed_there(engine: Engine, parts: list, words: list, model: str, box, tree: Optional[str], cap: float) -> dict:
    """{key: {matched} or {note}} of the checks in words `words`, performed by a validator in the container over a copy of the
    build `tree`: its text is a command to whoever reads it with a shell, so no validator of this host is handed it."""
    llm, by = llm_factory(model, execution=box), {pid: (tid, pid) for (tid, pid), _, _ in words}
    llm.stage_hint = f"{parts[0][0].id} words-validator"
    try:
        with copy_of(tree, Path(tree).parent / "words", box) as copy:
            text = llm.run_agent(_prompt("validator.md"), (
                f"# PERFORM EACH pinned procedure below over the delivered result in `{copy}`, and answer for each alone\n\n"
                + "\n".join(f"- PINNED PROCEDURE [{pid}] — {p.behaviour}: {p.procedure}" for (_, pid), _, p in words)
                + schema_instruction(_WORDS_SCHEMA)), allowed_tools=_VALIDATOR_TOOLS, cwd=copy, timeout=int(cap))
    finally:
        engine.record_llm_usage(Stage.VALIDATOR, llm, parts[0][0].id)
    said = {str(x.get("id")): x.get("held") for x in (parse_structured(text or "", _WORDS_SCHEMA) or {}).get("checks") or ()
            if isinstance(x, dict)}
    return {key: {"matched": said[pid]} if isinstance(said.get(pid), bool) else {"note": "not run: no validator performed it"}
            for pid, key in by.items()}


def _held_before(read) -> frozenset:
    """The settled checks an earlier run on this delivery held (`procedure.run_key`), kept with the report that decided
    nothing: a re-ask runs the ones after them. The same tree and the same command decide the same — run from the first
    each time, the ones past the budget were reached by no round."""
    return frozenset(read.refused.get("settled_held") or ())


def _held_now(claim, observed: dict) -> list[str]:
    """The settled checks of `claim`'s landing its run, or one before it, held (`_held_before`)."""
    return sorted({run_key(p) for cs in (claim.parts or {}).values() for c in cs if lands(c) for p in c.check
                   if ran_held(observed.get((claim.key[0], probe_id(c.name, p))) or {})})


def _pins_budget(probes: list, cap: Optional[int]) -> float:
    """The seconds the system's run of a validation's pinned checks may take in all: OBSERVE_S, FRESH_S a check, and the
    whole of each bound a check's issuer stated (`Probe.bound_s`) on top — one the shared budget cut would be no bound
    at all — never past `cap`, what is left of the validation's own bound (`_scope_cap`): a run outliving it lands its
    verdict on a node the clock has handed on."""
    asked = OBSERVE_S + sum(FRESH_S + (p.bound_s or 0) for *_, p in probes)
    return asked if cap is None else min(asked, cap)


def _change(engine: Engine, task, commit: str, ex, read=None) -> str:
    """What `commit`, the delivery validated, changed since `task`'s work was taken (`packets.change_text`): from the
    commit the record says that work started at — an ACCEPT's, a chat's HEAD or the commit a place of the system's
    stood at (`workspaces.place_start`), its go for a root (`past.start_record`), with what that record says of it —
    read in the project's store, which holds the delivery once its validator's copy is read (`store.change`). A node whose
    work the record says no start of is said so, never a base inferred from where its branch happens to stand. With
    it, what its executor says the delivery serves (`packets.serves_text`): its claim, never a place to probe. `read`: the
    node's `Handed`."""
    read = read or handed(engine, task.id)
    base, said = read.start
    past.record_ranges(engine, ex, commit)              # …one its DELIVER carried none of, or from a start moved since
    serves = read.serves if (read.serves or {}).get("commit") == commit else None
    off = serves_text(past.with_its_commits(engine, task, serves, base))
    try:
        return change_text(commit, base or None, base and store.change(engine, ex, base, commit), said=said) + off
    except (OSError, subprocess.TimeoutExpired) as e:
        return change_text(commit, base or None, None, str(e), said=said) + off


def _read_by_id(engine: Engine, delivered: Optional[tuple], workdir, ex, stands=None):
    """Where a validator's copy of `delivered` is read from, as `snapshot` reads it when the copy is taken: the project's
    store by its id, kept first if absent — from the
    validator's directory, where the work stands, else where its record says it was made (`store.held`). `Absent`, an
    `Uncopied`, where nothing holds it: no verdict. No commit recorded: the directory itself, which `snapshot` refuses
    to copy as it stands. `stands`: the execution `workdir` is read in, where it is not `ex`."""
    if not (delivered and delivered[1]):
        return workdir
    places = [(str(p), store.via(stands) if stands is not None else ex) for p in (workdir, W.base_of(str(workdir))) if p]   # …a node's place, its base
    return lambda: store.held(engine, ex, delivered[1], *places)


def _validated_elsewhere(out: dict, edits: list, touched: set) -> list:

    """The delivered files a validator changed in its copy that no pinned check changes when the system runs it — each
    changed one said in `out` (`validator_edits`), a fact either way."""
    if edits:
        out["validator_edits"] = sorted(set(edits))
    return sorted(set(edits) - touched)


def _unchecked(parts: list, e: Exception) -> tuple:
    """The reports a validation stands on whose validator's copy could not be made (`NotTheDelivery`) or built
    (`BuildFailed`), shaped as `_entries_by_node` reads them: every criterion left to validate failed on that one
    observation — the delivery's FAIL, the cause said, no check run (JOINT validator-on-the-delivered-tree). A copy that
    cannot be made is no verdict to wait for again and again: a false FAIL is guarantee-safe (§8.4), and its cause
    reaches the executor's next packet (`packets._last_delivery_text`), whose re-delivery lifts it — of the same tree
    too: its record is marked `unjudged`, a FAIL that decided nothing on the tree, which stands on it against no
    re-delivery (`validation.refailed_tree`); a build broken in the tree simply FAILs again."""
    # …each with the step that failed as its probe — a verdict states what it observed (§2), and a FAIL with none was
    # refused as no verdict —; the next delivery's own build and copy re-check it
    built = isinstance(e, BuildFailed)
    probe = {"command": e.command if built else "the system's checkout of the commit DELIVER recorded",
             "expect": "exit 0" if built else "the tree DELIVER recorded, read back whole"}
    return ({str(t.id): [{"criterion": c.name, "verdict": "fail", "evidence": str(e),
                          "behaviours": ["the delivered tree builds in the validation's copy" if built else
                                         "the tree DELIVER recorded is copied whole for its validator"],
                          "probe": [probe]} for c in crits] for t, _, crits in parts},
            {str(t.id): {"verdict": Verdict.FAIL, "failed_criteria": [c.name for c in crits], "contradiction": None}
             for t, _, crits in parts})


def _prompt(name: str) -> str:
    """A role's prompt as the product ships it."""
    return (Path(__file__).parent / "mcp" / "prompts" / name).read_text(encoding="utf-8")



def _validator_text(engine: Engine, llm, parts: list, workdir, scratch, inside: Optional[frozenset], tree: Optional[str],
                    edits: Optional[list] = None, built: Optional[list] = None, ex=None,
                    seen: Optional[dict] = None, procedure: Optional[dict] = None, reads: Optional[dict] = None) -> str:
    """The validator's ONE report over the parts' deliveries — one call, whatever the contract's size (§2.3: V is one
    conjunction, nothing split): the system runs the pinned checks (`_observe_pins`), and
    the validator reads their rows (`seen`) instead of running them. A scope's parts stand each under its own heading
    (`inside` its members); a node validated on its own (`inside` None) gets its own packet, its contract whole. It works in a copy of `tree`, the validation's one build (`_the_build`): it
    builds nothing, `built` says what the build ran. `procedure`: {node: the parts' procedure its run runs}; `reads`: {node: its
    `Handed`}."""
    system = _prompt("validator.md")
    reads = reads or {str(t.id): handed(engine, t.id) for t, *_ in parts}
    ex, delivered = ex or validation_execution(engine, parts[0][0]), _last_delivered(reads)
    closed = closed_list(engine, ex)
    if inside is not None:
        schema = _SCOPE_VALIDATOR_SCHEMA
        body = lambda place, changes=None: scope_validator_packet(engine, parts, workdir, place, inside, seen, changes,
                                                                  procedure, closed, reads)
    else:
        (task, deliverable, _), = parts
        schema = _VALIDATOR_SCHEMA
        body = lambda place, changes=None: validator_packet(engine, task, deliverable, workdir, place, seen=seen,
                                                            changes=changes, procedure=procedure, closed=closed, reads=reads)
    # a run copies a node's own place; on this host never a shared directory with no git base: that is the user's whole
    # tree (a copy per validation was refused on one of 77k files), and nothing there is isolated to begin with. Where
    # places stand apart it copies whatever it validates, a root's base too; and wherever DELIVER recorded a commit, that
    # commit checked out — the whole tree, a large one included: a chat's delivery in the user's own tree was recorded
    # and still validated in the tree as it went on to be (inchat-live-1113-1835)
    place = None
    if scratch and workdir and (_NODES in str(workdir) or ex.apart or delivered):
        place = _validator_place(scratch, ex)
    if workdir and not place:
        # …no scratch to read the delivery into (a place on a share): never the executor's place in its stead — its
        # container, its CLI state, its tree to change (§10.3). No validator started: the never-started run
        return _no_start(llm, "uncopied", str(workdir), f"no scratch beside {workdir} to copy the delivery into: no "
                                                         f"validator runs in the place", structural=True)
    cap = lambda: _scope_cap(parts, engine.graph)
    try:
        if not workdir:
            # …a goal acted out in the world, no directory anywhere: its validator reads the world at contact (§3.5). A
            # directory with no commit delivered is no such goal: no copy (`snapshot`), no verdict
            return llm.run_agent(system, body(scratch) + schema_instruction(schema), allowed_tools=_VALIDATOR_TOOLS,
                                 cwd=None, timeout=cap())
        # IN A COPY OF ITS OWN of the built delivery: never validated in the place, nor in the tree the checks were copied
        # from; mapped back, the report reads as run in the place. Its cap is read once the copy stands: what is left of
        # T_validate when the run starts — read first, the run outlived the visit by the copy's minutes
        with copy_of(tree, Path(place) / "delivery", ex, edits, delivered[1]) as copy:
            here = validated_at(copy, workdir, ex)       # …the validator's own directory of the commit
            # …what the delivery changed, read once the store holds it: the build's reading kept it there
            text = (swap(body(place, {str(t.id): _change(engine, t, delivered[1], ex, reads[str(t.id)]) for t, *_ in parts})
                         + schema_instruction(schema), workdir, here)
                    + snapshot_note(here, (built or ["nothing"])[0], ex.carries_build(copy)))
            return swap(llm.run_agent(system, text, allowed_tools=_VALIDATOR_TOOLS, cwd=here, timeout=cap()),
                        here, workdir)
    finally:
        if place:          # …the run's container ended, whatever its processes left running (`release`)
            ex.release(place)


def _no_report(engine: Engine, top_id: str, llm, mine: list, text: str, claim, out: dict,
               settled_held: list = ()) -> dict:
    """A pass whose report gave no entries: the stop that refused its call, or the report kept as one that decided
    nothing (`_keep_a_report_that_decided_nothing`), told by `mine`, the pass's own calls — one llm carries every pass
    of a scope."""
    # No retry here: the one ⊥ rule's re-ask is its caller's (`after_no_verdict`). The report is KEPT on the node,
    # as a report the engine refuses is: under delegation the caller is the dispatcher, which reads a verdict and nothing else,
    # and a validation that died with nothing kept left a user polling `get_verdict` for minutes (wave 25,
    # 2026-09-05). And "it wrote nothing" is not "it wrote something unreadable": a call the transport cut
    # (`the_call_was_cut`, the provider's own observation first) is a run that stopped, worth re-running on the
    # same tier, unlike a report that parsed and decided nothing (measured 2026-09-06: fifteen minutes, one
    # sentence, $0.00).
    if (_stopped := what_stopped(mine)):
        # …AND A CALL THE ACCOUNT'S LIMIT REFUSED IS NO REPORT AT ALL: booked as a refused one, every probe of a
        # limit window raised the node's refusal count — the next validation bought on the retry tier, the issuer
        # told to narrow the contract, the validator told "attempt 16" (critic over this fix, 2026-10-24)
        return {**out, "error": f"{_stopped}: the validator's call was refused — nothing was validated",
                # …a delivery with no scratch to be copied into, a copy failed for a lasting cause: no wait makes
                # one (`STRUCTURAL`); a copy failed for a passing cause is not started, asked again (`Uncopied`)
                **({STRUCTURAL: True} if any(c.get(STRUCTURAL) for c in mine
                                             if isinstance(c, dict)) else {})}
    # …AND A RUN ITS BOUND ENDED SAYS SO: stored as «did not parse», a cap hit read as a report that decided nothing.
    # It counts toward the one re-ask as any ⊥ of the run does (`after_no_verdict`): uncounted, a capped validator was
    # asked again every hour until VALIDATING's bound — 168 paid runs under a week's (critic)
    _cut = what_cut(mine)
    if getattr(llm, "calls", None) and not _cut:
        llm.calls[-1]["parse_failed"] = True
    _said = text.strip()
    out.update(_keep_a_report_that_decided_nothing(
        engine, top_id,
        f"{_cut}: the validator's run was ended by its bound before it reported — no verdict could be read" if _cut
        else
        ("the validator produced NO REPORT — its run returned "
         f"{len(_said)} characters and no structured answer at all"
         + (f" ({_said[:120]!r})" if _said else " (nothing)")
         + ". That is a run that stopped, not a validation"
         if the_call_was_cut(llm, _said) else
         "the validator's report did not parse — no verdict could be read from it"), text, claim, settled_held))
    return out


def _validation_pass(engine: Engine, top_id: str, nodes: list, claims: dict, workdir, validator, model, llm, _cb, inside: Optional[frozenset] = None, ex=None) -> tuple:
    """ONE validation pass over deliveries — a scope's (`inside` its members), or one node's, a scope of one: the
    delivery built once (`_the_build`), the system's own run of the pinned checks on it
    (`_observe_pins`), then the validator's one report over every node's whole contract in a copy of that build, then
    each node's OWN
    verdict recorded over its own entries (`_record_node`). Records only; the signatures are the caller's.
    `nodes`: [(task, its deliverable)]; `claims`: {node: its validation claim} — the parts' procedure each run runs is
    the one its claim named when it began (`ValidationClaim.parts`), read by the system's run, the packet, the merge and
    the record alike: read again at landing, it dropped what the run observed of a part unmapped mid-run (§11.5, Thm 11).

    Returns (out, the reports' text): out = {task_id, stats, verdicts: {node: …}, reports: {node: what its reports
    claimed, with its entries}} — or, where the transport refused to start, `error`; where a report did not parse, the
    kept report and no `verdicts`."""
    parts = [(t, d, list(t.spec.criteria)) for t, d in nodes]
    procedure = {tid: c.parts for tid, c in claims.items()}
    reads = {str(t.id): claims[str(t.id)].handed or handed(engine, t.id) for t, _ in nodes}
    ex = ex or validation_execution(engine, top_id)
    n0 = len(calls_of(llm))          # …this pass's calls alone: one llm carries every pass of a scope (critic)
    # The validator runs WHERE THE WORK IS, with a private scratch BESIDE it (`_validation_place`): a shared scratch
    # let one run validate another's leftovers, and a scratch made the working directory opened the validator in an
    # empty tree, where it failed correct work saying nothing was there. A false FAIL at the seam is worse than none.
    scratch = _validation_place(top_id, workdir, ex, engine.graph, engine.project_name)
    edits, built, unbuilt, touched, observed = [], [], None, set(), {}
    try:
        with _the_build(engine, parts, workdir, ex, built, _last_delivered(reads)) as tree:
            if observed := _observe_pins(engine, parts, workdir, tree, ex, procedure, touched, model, reads):
                _cb(f"{top_id}: the system ran {len(observed)} pinned check(s) on fresh copies "
                    f"of the delivery — {sum(o.get('matched') is True for o in observed.values())} print what they "
                    f"pin, {sum('matched' not in o for o in observed.values())} could not be run")
            text = _validator_text(engine, llm, parts, workdir, scratch, inside, tree, edits, built, ex, observed,
                                   procedure, reads)
    except ValueError as ex:
        return {"task_id": top_id, "error": str(ex)}, ""
    except (BuildFailed, NotTheDelivery) as ex:       # …the delivery's FAIL, nothing checked (`_unchecked`)
        observed, text, unbuilt = {}, "", ex
        _cb(f"{top_id}: {ex}")
    except PlaceUnavailable as e:        # …the place down while copying: the stop a call that could not start makes
        text = _no_start(llm, "unavailable", e.place, str(e))
    except Uncopied as e:                # …no copy, for a cause not the delivery's: no verdict, asked again unless it lasts
        text = _no_start(llm, "uncopied", str(workdir), str(e), structural=e.lasting)
    finally:
        _LIVE_ROUNDS.discard(scratch)                 # …its runs are over: an old round from now on
    if said := str(unbuilt) if unbuilt else built[0] if built else None:
        for t, _ in nodes:          # …said to each node's executor in its next packet (`packets._last_delivery_text`)
            engine.emit_info("validation", f"{t.id}: {UNCOPIED if isinstance(unbuilt, NotTheDelivery) else BUILT}{said}")
    text = text or ""
    out: dict = {"task_id": top_id, "stats": session_calls(llm, Stage.VALIDATE_RESULT)}
    _schema = _SCOPE_VALIDATOR_SCHEMA if inside is not None else _VALIDATOR_SCHEMA
    file_tech_reports(engine, parse_structured(text, _schema), "validator", validator or "validator", top_id)
    if moved := _validated_elsewhere(out, edits, touched):    # …each PASS the system's own run does not decide is ⊥
        _cb(f"{top_id}: the validator changed delivered file(s) in its copy ({', '.join(moved[:5])}) — its passes stand "
            f"only where the system's own run of the pinned checks decides the criterion")
    read = _unchecked(parts, unbuilt) if unbuilt else _entries_by_node(text, parts, _schema, inside is None)
    if read is None:
        return _no_report(engine, top_id, llm, calls_of(llm)[n0:], text, claims.get(top_id), out,
                          _held_now(claims[top_id], observed) if top_id in claims else ()), text
    entries, said = read
    # …over the entries what the system itself saw its pinned checks print (`_observe_pins`), laid by the engine, so the
    # record and the answer both read the same report
    whole = {str(t.id): with_words_performed(with_engine_observations(
        entries[str(t.id)], t.spec.criteria, procedure[str(t.id)],
        rows := {pid: o for (tid, pid), o in observed.items() if tid == str(t.id)}, moved[:10]),
        t.spec.criteria, procedure[str(t.id)], rows)
        for t, _ in nodes}
    out["reports"] = {tid: {**said[tid], "per_criterion": whole[tid]} for tid in entries}
    # …a FAIL the build or the copy made ran no model: it names none (one never asked was signed as the validator)
    out["verdicts"] = {str(t.id): _record_node(engine, t, whole[str(t.id)], validator,
                                               None if unbuilt else llm, claims[str(t.id)],
                                               None if unbuilt else model, workdir, scratch, unbuilt is not None,
                                               _held_now(claims[str(t.id)], observed))
                       for t, _ in nodes}
    return out, text


def validate_scope(engine: Engine, top_id: str, workdir: Optional[str], validator: Optional[str] = None,
                   model: str = MODEL_DEFAULT, _llm=None, only=None) -> dict:
    """ONE validation over the deliveries of a scope one executor session carried (`only`: those of the named
    nodes, the others' records standing): every delivered node's
    criteria and pinned probes in one validator call, then each node's OWN verdict recorded over
    its own entries. Records only; the signatures are the
    caller's. {verdicts: {node: {verdict, failed_criteria}}, stats} — `inflight` where a run already holds
    one of them, and no verdicts where the report did not parse."""
    members = engine.scope_members(TaskId(top_id))
    nodes = [t for t in members if t.state.name == "VALIDATING" and (only is None or str(t.id) in only)]
    # …of its top's session alone: one performed otherwise is validated where its own consent says, on its own
    nodes = [t for t in nodes if t is members[0] or performed_alike(engine.graph, t, members[0])]
    read = [engine.claims.delivery(t.id) for t in nodes]
    nodes = [engine.graph.get_task(t.id) for t in nodes]       # …each as it stands from there on
    ex = validation_execution(engine, top_id) if nodes else None    # …before a claim: refused past them, they stood held until a restart
    keys = [_claimed(engine, t.id) for t in nodes]
    # …a member versioned or consented to again between: this run read another
    if not nodes or None in keys or any(k.key != r or _elsewhere(k, ex) for k, r in zip(keys, read)):
        for k in keys:
            if k is not None:
                engine.claims.end_validation(k)
        return {"task_id": str(top_id), "verdicts": {}, "inflight": bool(nodes)}
    llm = _llm or llm_factory(model, execution=ex)
    try:
        llm.on_tick = _cb = emit_cb(engine, "validate_result")
        llm.stage_hint = f"{top_id} scope-validator({validator or 'standalone'})"
        _cb(f"{top_id}: one independent validator over the scope's {len(nodes)} deliveries…")
        # …EACH DELIVERY VALIDATED AS IT STOOD AT ITS DELIVER (§11.3): those of one recorded tree are one pass, one handed in
        # from another tree is validated on its own
        trees: dict = {}
        for k in keys:
            trees.setdefault((k.handed.delivered or (None,))[0], []).append((k.handed.task, k))
        out = {"task_id": str(top_id), "verdicts": {}}
        for of in trees.values():
            got, _ = _validation_pass(engine, str(top_id) if any(t.id == TaskId(top_id) for t, _ in of) else str(of[0][0].id),
                                      [(t, k.handed.report or "(none recorded)") for t, k in of],
                                      {str(t.id): k for t, k in of}, workdir, validator, model, llm, _cb,
                                      inside=frozenset(str(m.id) for m in members), ex=ex)
            got.pop("reports", None)
            out |= {**got, "task_id": str(top_id), "verdicts": out["verdicts"] | (got.get("verdicts") or {})}
        got = out.get("verdicts") or {}
        # …a member delivered again while it ran has no verdict of this run: it is validated on that delivery
        if stale := [str(v["error"]) for v in got.values() if v.get("stale")]:
            out["stale"] = "; ".join(stale)
        out["verdicts"] = {tid: {"verdict": v["verdict"], "failed_criteria": v["failed_criteria"],
                                 **({"error": v["error"]} if v.get("error") else {})}
                           for tid, v in got.items()}
        if out["verdicts"]:
            _cb(f"{top_id}: scope validated — " + ", ".join(f"{k} {v['verdict']}" for k, v in out["verdicts"].items()))
        return out
    finally:
        engine.record_llm_usage(Stage.VALIDATOR, llm, TaskId(top_id))
        for k in keys:
            engine.claims.end_validation(k)


def _standing_instrument_verdict(engine, task_id: TaskId) -> Optional[dict]:
    """An instrument's verdict that stands on THIS delivery — {verdict, failed_criteria}, reused rather than paid for
    twice — or None. Current: on this delivery, with nothing it is built from delivered again or FAILed since (the
    engine's own currency rule, `record_stands`, through `current_exec_verdict` — the one question a signature asks
    too; read off the generation alone, a PASS over parts delivered again was replayed into a gate that refused it,
    three times, critic 2026-09-28). An instrument's: a self-report and a verdict asserted by hand are the
    executor's and the issuer's own words, and replaying either under the registered validator's name put verdicts
    an instrument never gave into the log as its PASS (both stranger doors, 2026-09-02)."""
    rec = engine.current_exec_verdict(task_id)
    if (rec is None or verdict_provenance(engine, task_id) != "instrument"
            or rec.get("verdict") not in (Verdict.PASS, Verdict.FAIL)):
        return None
    return {"verdict": rec["verdict"], "failed_criteria": list(rec.get("failed_criteria") or ())}


def _standing_verdicts(engine, top_id: TaskId) -> dict:
    """The instrument's verdicts standing on the deliveries of the scope that wait, per node — but only where nothing
    below the node is validated again: a whole's result is its subtree's artifact, so a part re-delivered under it
    makes its record a verdict on a result that no longer stands (critic: a SEMI holder signed a whole's PASS read off
    such a record, over a part's rework that broke it). A sibling's ⊥ no longer re-buys a whole scope's validation."""
    return {str(t.id): v for t in engine.scope_members(top_id)
            if t.state.name == "VALIDATING" and (v := _standing_instrument_verdict(engine, t.id))}


def _sign_scope(engine, top, verdicts: dict, validator_id: str, sign: bool) -> str:
    """Sign a scope's recorded verdicts in build order, parts first, each by its issuer: a node inside the scope
    by the scope's executor, the top by the instrument where its issuer's signature is automated.

    A node's verdict is signed only over a footing that stands — its parts and its producers DONE. Where it does
    not, the delivery is answered at once rather than left to wait in VALIDATING across someone else's rework,
    which outlasted T_validate and escalated good deliveries (critic, 2026-09-28): a whole over a part that fails
    FAILs, on the criteria of the whole mapped to that part (Thm 1 makes that verdict true; Inv-3); any other node
    whose footing is being redone — a consumer beside a failing producer, a node over a part reworked, disputed or
    re-presented — has no true verdict yet, so its issuer re-presents it (Inv-1: a re-ASSIGN keeping the criteria
    answers nothing), and it is re-delivered over the fix. A footing still awaiting its own verdict is waited for.
    The whole is re-delivered with its parts' rework, in the same session."""
    failing, undecided, again, outside, unknown = set(), set(), set(), {}, False
    members = {str(m.id) for m in engine.scope_members(top.id)}
    for t in [t for t in scope_order(engine, engine.scope_members(top.id)) if str(t.id) in verdicts]:
        tid, own = str(t.id), verdicts[str(t.id)]
        kids = {str(k.id) for k in engine.graph.get_active_children(t.id)}
        producers = {str(e.from_id) for e in engine.adopted_dependencies() if str(e.to_id) == tid}
        fails = list(own.get("failed_criteria") or ()) if own.get("verdict") == Verdict.FAIL else []
        through: dict = {}
        for m in t.criterion_mappings:
            if str(m.child_id) in failing and m.criterion_name not in fails:
                through.setdefault(m.criterion_name, []).append(str(m.child_id))
        fails += [c for c in through if c not in fails]
        states = {x: (engine.graph.get_state(TaskId(x)) or State.IDLE).name for x in kids | producers}
        waiting = {x for x, st in states.items() if x in undecided or (st == "VALIDATING" and x not in failing | again)}
        if not fails and (own.get("verdict") is None or waiting):
            undecided.add(tid)
            if own.get("verdict") is not None and (far := waiting - members):
                outside[tid] = far         # …its verdict stands; what it is built from is validated elsewhere
            continue
        redone = {x for x, st in states.items() if st != "DONE"} - waiting
        if tid == str(top.id) and not sign:
            continue                                   # the record stands; the signature is its issuer's
        issuer = validator_id if tid == str(top.id) else str(engine.graph.issuer_of(t.id))
        if not fails and redone:
            # inside the scope its issuer is the scope's executor, whose moves the system makes; the top's issuer
            # is across a seam, and his decision stays his (a lapse hands it to him, §12.5)
            got = tid != str(top.id) and _represent(engine, t, str(engine.graph.issuer_of(t.id)), redone)
            unknown |= got is None             # …still waiting, and asked again when the graph moves: no ⊥ of the scope
            (again if got else undecided).add(tid)
            continue
        failing.update({tid} if fails else set())
        if (_signal(engine, t.id, Signal.FAIL if fails else Signal.PASS, issuer,
                **({"failed_criteria": tuple(fails),
                    "reason": "failed in its scope's validation"
                              + (f" — its part(s) {', '.join(sorted(kids & failing))} failed, and a whole is not "
                                 f"attained while a part fails (Thm 1)" if kids & failing else "")} if fails else {}))
                and fails and through):
            engine.note_failed_through_parts(t.id, through)
    state = engine.graph.get_state(top.id)
    if undecided and undecided <= set(outside) and not failing:
        # …a wait on a producer outside the scope, whose own validation answers it: the graph's next move signs these,
        # never a ⊥ recorded over a verdict that stands (critic over 21d4c159)
        engine.emit_info("delegate", f"{top.id}: signed when what it waits on settles — " + "; ".join(
            f"{t} on {', '.join(sorted(w))}" for t, w in outside.items()))
        return "rejected"
    return ("pass" if state == State.DONE else "fail" if failing else
            "recorded" if not sign and str(top.id) not in undecided else
            # …the one ⊥ rule over the nodes a refusal of this run left undecided (`after_no_verdict`): asked again while
            # one of them has its re-ask; one waiting on an undecided part carries no refusal of its own
            (ASK_AGAIN if any(after_no_verdict(engine, x, True) == ASK_AGAIN for x in undecided
                              if (verdicts.get(x) or {}).get("error")) else BOTTOM)
            if undecided and not again and not unknown else "rejected")


@system_decides()
def _represent(engine, t, issuer: str, redone: set) -> Optional[bool]:
    """Its issuer re-presents a delivery whose footing is being redone: a re-ASSIGN under the same packet (Inv-1),
    which answers nothing — the node is re-delivered over the fix and validated then. None: not known yet."""
    try:
        engine.revise(t.id, t.spec, AgentId(issuer))
    except ValueError as e:
        engine.emit_info("delegate", f"{t.id}: not re-presented ({e}) — it waits in VALIDATING for its issuer")
        return False
    except Undecided as u:
        engine.emit_info("delegate", f"{t.id}: its re-presentation is not known yet — {u}")
        return None
    engine.emit_info("delegate", f"{t.id}: re-presented by its issuer — what it is built from "
                                 f"({', '.join(sorted(redone))}) is being redone, so its delivery has no verdict "
                                 f"yet; it is re-delivered over the fix (Inv-1)")
    return True


def auto_validate_scope(engine, top_id: TaskId, agents: AgentRegistry, _llm=None, sign: bool = True) -> str:
    """The scope's ONE validation, and its signatures: the instrument bound to the scope's executor validates
    every delivery the scope holds in one run, each node's own verdict is recorded, and `_sign_scope` signs
    them. 'pass' / 'fail' / 'recorded' / 'rejected' / 'no-instrument', or the one ⊥ rule's word, as `auto_validate`."""
    top = engine.graph.get_task(top_id)
    validator_id = _which_instrument_validates(engine, top, top_id, agents, engine.project_name)
    if validator_id is None:
        engine.emit_info("delegate", f"{top_id}: no llm-validator registered — the scope's validation stays manual")
        return "no-instrument"
    verdicts, out = _standing_verdicts(engine, top_id), {}
    # …a member whose ⊥ is recorded is asked no further (`after_no_verdict`)
    if (missing := {str(t.id) for t in engine.scope_members(top_id) if t.state.name == "VALIDATING"
                    and after_no_verdict(engine, t.id, False) != BOTTOM} - set(verdicts)):
        vcfg = agents.get(validator_id) or {}
        # …in flight for every reader while it runs, as each session the system starts is: a stop read `stopped` over it
        try:
            with flight("validate_scope", engine, top_id):
                out = validate_scope(engine, str(top_id),
                                     validator_workdir(engine, agents, top_id, named_validator=str(validator_id)),
                                     validator=str(validator_id), model=vcfg.get("model", MODEL_DEFAULT), _llm=_llm,
                                     only=missing)
        except RoleLost:                     # …nothing asked, so nothing spent: again once the role is back
            return "rejected"
        except AgentsRefused as e:
            out = {"error": str(e), STRUCTURAL: True}
        if out.get("inflight"):
            return "rejected"
        verdicts = {**verdicts, **(out.get("verdicts") or {})}
    if verdicts or out.get("stale"):
        signed = _sign_scope(engine, top, verdicts, str(validator_id), sign)
        return "rejected" if out.get("stale") and signed in (ASK_AGAIN, BOTTOM) else signed
    if missing and out.get(STRUCTURAL):
        return [_refused_at_the_door(engine, TaskId(m), str(out.get("error"))) for m in sorted(missing)][0]
    return after_no_verdict(engine, top_id, "verdict_defects" in out) if missing else BOTTOM


def _validate_with(engine, agents, task_id, validator_id, vcfg, _llm) -> dict:
    """The validator's report on this node, run where the work is.

    When the executor has none, the CHILDREN's workdir before the validator's own. The validator's registered
    directory is a roster fact; where the work IS is a graph fact, and only the second one is true by construction.
    Measured 2026-08-21: a stale `val-1` entry from an older experiment pointed at a scratch directory, the root was
    validated there, the report said "no implementation exists" — and a FALSE FAIL over seventeen criteria drove the run
    into the rework loop that ended it."""
    _wd = validator_workdir(engine, agents, task_id, named_validator=str(validator_id))
    # …in flight while it runs, as the verb's own door marks it: a restart, a container's rest and the page read
    # that record, and the dispatcher's own validation left it unmarked when it stopped going through the door
    with flight("validate_result", engine, task_id):
        return answering(validate_result)(engine, str(task_id), model=vcfg.get("model", MODEL_DEFAULT),
                                          workdir=_wd, validator=str(validator_id), _llm=_llm)


#: the instrument's name where no role is registered: a fresh validator of the system's, recorded as the verb's own run
STANDALONE = "validate_result"


def chosen_instrument(engine, task_id) -> Optional[str]:
    """`STANDALONE` where the node's issuer chose the validator (`Engine.validator_chosen`), else None: his choice is
    enough with no role registered — a fresh validator checks that node alone, and no role is made that would observe
    others'."""
    return STANDALONE if engine.validator_chosen(task_id) else None


def validator_here(engine, agents: AgentRegistry, task) -> Optional[str]:
    """The validator that takes this node's deliveries with nobody asking, or None. None outside every mode scope of a
    project with none (`Engine.observes_by_itself`): the scope's validator is no other stream's, so their deliveries stand
    as in a project with no validator. Save where this node's issuer chose it: his choice starts it here alone, a fresh
    one where none is registered."""
    chosen = chosen_instrument(engine, task.id)
    return (None if chosen is None and engine.outside_the_scopes(task.id)
            else agents.validator_for(task.assignee, project=engine.project_name) or chosen)


def validation_held(engine, task) -> Optional[str]:
    """What keeps the validator of this delivery from starting, or None: "internal" — the node self-verifies (§10.3:
    `Engine.observed_here`; `GFSO_VALIDATE_INTERNAL` widens it) —, "children" — its parts have not passed and joined, a
    verdict before that structurally rejected (Thm 1) —, "criteria" — it has none, so a verdict would be about nothing."""
    return ("internal" if not engine.observed_here(task.id) else "children" if engine.joins.open_parts(task.id)
            else "criteria" if criterionless(task.spec.criteria) else None)


def validation_starts(engine, agents: AgentRegistry, task) -> bool:
    """Does the dispatcher start a validator on this delivery with nobody asking — by the two rules it acts on
    (`Dispatcher._dispatch_validation`), and no verdict of an instrument's standing to be reused?"""
    return (task is not None and task.state == State.VALIDATING and validator_here(engine, agents, task) is not None
            and validation_held(engine, task) is None and _standing_instrument_verdict(engine, task.id) is None)


def _which_instrument_validates(engine, task, task_id: TaskId, agents: AgentRegistry,
                             project: str | None) -> str | None:
    """Which registered validator validates this node — and a sentence when it is nobody's.

    Two corrections live here, both bought on live runs, and they are one question: the
    roster is shared by every project on the server, so "the first registered role" is
    somebody else's instrument standing in somebody else's directory.
    """
    validator_id = agents.validator_for(task.assignee if task else None, project=project)
    # A node whose executor is the UNREGISTERED user-agent (the root, and every node the agent keeps
    # for itself) has no workdir of its own, so the workspace-matching rule above has nothing to
    # match on and falls back to "first registered" — which is another run's validator. Measured
    # 2026-08-20: a root was validated by `val-1` from an experiment, whose workdir pointed at that
    # experiment's scratch directory. The graph knows what the right answer is: this project's
    # CHILDREN are delegated to registered executors, and their workdir is where the work lives.
    if task is not None and not (agents.get(task.assignee or "") or {}).get("workdir"):
        for kid in engine.graph.get_active_children(task_id):
            if (agents.get(kid.assignee or "") or {}).get("workdir"):
                if (near := agents.validator_for(kid.assignee, project=project)):
                    validator_id = near
                break
    # …AND WHOSE INSTRUMENT IT IS, when it is nobody's in particular. The roster is one shared file,
    # so a project that registered nothing gets whichever unscoped role came first — on the CLI door
    # 2026-09-02 that was `val-1`, a leftover of a measurement run whose registered workdir points
    # into that run's scratch directory, and it signed every node of a stranger's graph. The choice
    # is deliberate (the arm's library roles carry no project either), so what is owed is not a
    # refusal but a sentence: said ONCE per node, where the person driving the graph reads it.
    if validator_id is not None:
        _vcfg = agents.get(validator_id) or {}
        if not _vcfg.get("project") and project:
            if engine.say_once(f"unscoped:{task_id}:{validator_id}"):
                engine.emit_info(
                    "delegate",
                    f"{task_id}: validated by '{validator_id}', which belongs to NO project — the roster "
                    f"is shared by every project of this server, and this role"
                    + (f" works in {_vcfg['workdir']}" if _vcfg.get("workdir") else " has no workdir")
                    + f". Register your own (`register_agent(agent_id=<id>, kind=llm-validator, workdir=…)`) to "
                      f"be validated by an instrument standing in YOUR work.")
    return validator_id or chosen_instrument(engine, task_id)


def pass_held_by_parts_outside(engine, agents, task_id: TaskId, validated: tuple) -> bool:
    """Is this whole, still VALIDATING on the delivery `validated`, missing an active part from that delivery
    (`Engine.parts_outside_the_delivery`, which a machine's PASS meets in its own step)? Where the system issues the
    delivery is re-presented, as `_sign_scope` does a footing being redone, and comes again over the part; each add_child
    can cost one. Elsewhere an open part waits in VALIDATING, its issuer's to move, and its bound hands it to him (§16.14)."""
    t = engine.graph.get_task(task_id)
    if (t is None or t.state != State.VALIDATING or generation_of_task(t) != validated
            or whole_waits_for_its_parts(engine.graph, t) or not (named := engine.parts_outside_the_delivery(t))):
        return False                                    # …the signal's own refusal is the answer
    if not system_issues(engine, agents, task_id):
        engine.emit_info("delegate", f"{task_id}: its validator's PASS stands on the record, not signed: "
                                     f"{', '.join(sorted(named))} stand(s) open under it (Thm 1)")
    elif not _represent(engine, t, str(engine.graph.issuer_of(t.id)), named):
        engine.emit_info("delegate", f"{task_id}: its validator's PASS is not signed: {', '.join(sorted(named))} not in it")
    return True


def _replay_a_standing_verdict(engine, agents, task_id: TaskId, rec: Optional[dict], validator_id, sign: bool, validated=None):
    """Reuse a validator's ruling on THIS delivery (`_standing_instrument_verdict`) instead of paying for a second one.

    Returns the outcome string, or None meaning "nothing to reuse — run the instrument"."""
    if rec is not None:
        if not sign:
            # A verdict for THIS delivery already stands and the signature is not ours to give, so
            # there is nothing left to do — and certainly not another paid run over the same
            # delivery, which is what happened while this path went on to signal (measured on the
            # human door 2026-08-22).
            engine.emit_info("delegate", f"{task_id}: already validated for this delivery — verdict "
                                         f"{rec['verdict']} stands on the record; signing is yours.")
            return "recorded"
        engine.emit_info("delegate", f"{task_id}: fresh recorded verdict {rec['verdict']} reused — "
                                     f"no duplicate validator run")
        sig = Signal.PASS if rec["verdict"] == Verdict.PASS else Signal.FAIL
        if _signal(engine, task_id, sig, validator_id, why := [],
                   **({"failed_criteria": tuple(rec.get("failed_criteria") or ())}
                      if sig == Signal.FAIL else {})):
            return "pass" if sig == Signal.PASS else "fail"
        if sig == Signal.PASS and pass_held_by_parts_outside(engine, agents, task_id, validated):
            return "rejected"
        engine.emit_info("delegate", f"{task_id}: reused verdict {rec['verdict']} did not land — "
                                     f"{why[0]} — the node revalidates on the graph's next change")
        return "rejected"
    return None


def _say_it_is_hand_asserted(engine, task_id: TaskId, rec: dict) -> None:
    """Why a standing verdict is not being replayed: a person asserted it, and that is theirs to sign.

    Said where the reuse would have happened, because from outside the two are indistinguishable —
    the node simply sits there while an instrument runs that "already had a verdict".
    """
    engine.emit_info("delegate",
                     f"{task_id}: a verdict is on the record for this delivery but it was ASSERTED "
                     f"BY HAND ({rec.get('validator')}) — that is the issuer's own word, not a "
                     f"verdict this dispatcher may replay under an instrument's name. Sign it "
                     f"yourself, or let the instrument run.")


def _refused_at_the_door(engine, task_id: TaskId, cause: str) -> str:
    """A validation the door refused for a cause no wait lifts (`STRUCTURAL`): recorded as this delivery's ⊥ with that
    cause — the issuer reads it on the record and at the lapse (§12.2, §16.14) and lifts it by his move: a re-ASSIGN
    re-presents the delivery once the cause is gone, or a revision — so no further ask (`BOTTOM`)."""
    engine.record_rejected_report(TaskId(task_id), f"{NOT_ASKED_AGAIN}: the validation was refused before any "
                                                   f"model ran, for a cause no wait lifts — {cause}", None)
    engine.emit_info("delegate", f"{task_id}: its validation was refused at the door — {cause}; recorded for its "
                                 f"issuer, no further ask on this delivery")
    return BOTTOM


def _classify_no_verdict(engine, task_id: TaskId, out: dict) -> str:
    """A validation that returned no verdict, said where the issuer reads, and its next move by the one ⊥ rule
    (`after_no_verdict`): refused at the door for a cause no wait lifts (`STRUCTURAL`), recorded at once; started where
    its report was kept as ⊥ (`verdict_defects`); else nothing was asked."""
    if out.get(STRUCTURAL):
        return _refused_at_the_door(engine, task_id, str(out.get("error") or "no cause given"))
    # …AND WHETHER IT COST ANYTHING: a validator that never made a model call and one that spent a paid run and came back
    # unreadable are opposite facts about the money (wave 25, 2026-09-05); and what the tool observed (`error`) before
    # anything this layer infers
    _spent = sum(float(c.get("cost_usd") or 0) for c in (out.get("stats") or ()))
    _why = str(out.get("error") or "").strip()
    engine.emit_info("delegate",
                     f"{task_id}: validator verdict UNPARSED/error — "
                     + (f"its call was refused: {_stopped}" if (_stopped := what_stopped(out.get("stats"))) else "issuer must decide")
                     + (f" · {_why}" if _why else "")
                     + (f" · this run cost ${_spent:.4f} (recorded in `usage`)" if _spent
                        else " · no model call is recorded for it, so `usage` will not show it"))
    return after_no_verdict(engine, task_id, "verdict_defects" in out)


def auto_validate(engine, task_id: TaskId, agents: AgentRegistry, _llm=None, sign: bool = True) -> str | None:
    """DELIVER→VALIDATING auto-fires the registered validator instrument; the verdict signals
    (PASS → DONE; FAIL(failed_criteria) → REWORKING — the rework loop lives in the FSM, max_iterations
    bounds it). verdict:null NEVER auto-signals — the one escalation to the issuer. Returns the
    outcome for the dispatcher: 'pass'/'fail' (signed), 'rejected' (the FSM refused the verdict —
    ≠ no-verdict: the graph wasn't ready, revalidate on its next change), or the one ⊥ rule's word
    (`after_no_verdict`: `NOT_STARTED`, `ASK_AGAIN`, `BOTTOM`)."""
    task = engine.graph.get_task(task_id)
    validated = generation_of_task(task)      # …the delivery this run reads: a PASS arriving later is about no other
    _proj = engine.project_name
    validator_id = _which_instrument_validates(engine, task, task_id, agents, _proj)
    if validator_id is None:
        engine.emit_info("delegate", f"{task_id}: no llm-validator registered — validation stays manual")
        # …AND SAID AS ITSELF, not as a failure. This returned a bare None, which the caller reads as
        # "the run died", so a graph that simply never had an instrument was given a retry (one paid
        # model run) and then PARKED for its issuer as "validator produced no verdict twice". An
        # absence of an instrument and an instrument that failed are opposite facts.
        return "no-instrument"
    # A FRESH recorded verdict for the CURRENT generation (e.g. the agent already ran a manual
    # validate_result) is signed directly — spawning another validator run would duplicate minutes
    # of agent work for the same evidence (observed live: one duplicate per rework cycle).
    # …WHAT IS REUSED IS AN INSTRUMENT'S VERDICT ON THIS DELIVERY, read by the one rule the scope's validation reads
    # too (`_standing_instrument_verdict`); a verdict a person asserted is said to be theirs, not replayed.
    if engine.current_exec_verdict(task_id) is not None and verdict_provenance(engine, task_id) == "by_hand":
        _say_it_is_hand_asserted(engine, task_id, engine.current_exec_verdict(task_id))
    if (out := _replay_a_standing_verdict(engine, agents, task_id, _standing_instrument_verdict(engine, task_id),
                                          validator_id, sign, validated)) is not None:
        return out
    out = _validate_with(engine, agents, task_id, validator_id, agents.get(validator_id) or {}, _llm)
    if out.get("inflight") or out.get("waiting_on") or out.get("stale"):
        # Neither of these is a failed validation, so neither may cost the node its one
        # re-ask: `inflight` = another validator run (e.g. a manual `validate_result`)
        # already holds this generation; `waiting_on` = the node aggregates children that have
        # not settled, so there is nothing to validate yet (Thm 1). Both behave like a rejected
        # verdict — free the dedup key and revalidate on the graph's next change.
        engine.emit_info(
        "delegate",
        f"{task_id}: validator already in flight — duplicate spawn suppressed"
        if out.get("inflight") else f"{task_id}: {out['stale']}" if out.get("stale") else
        f"{task_id}: not validated yet — waiting on {', '.join(out['waiting_on'])}")
        return "rejected"
    verdict = out.get("verdict")
    if not sign:
        # THE INSTRUMENT RAN; THE SIGNATURE IS NOT THE INSTRUMENT'S TO GIVE. A human issuer who
        # registers a validator has asked for the validation, not for the decision — §10.2 keeps the
        # verdict the issuer's act, and what the instrument owes them is the record. Measured on two
        # doors 2026-08-21: both testers registered an `llm-validator`, kept the root for themselves,
        # and watched nothing happen at all, because the path was skipped whole rather than split at
        # the signature. `register_agent` had promised it fires "on EVERY delivery".
        if verdict:
            # …a root under solo or semi is the person's to sign: their agent shows the verdict and asks (s21: a client
            # signing it itself was stopped as self-approval)
            engine.emit_info(
                "delegate",
                f"{task_id}: validated for you — the verdict is {verdict}, on the record "
                f"(`get_verdict(task_id={task_id})`). " + (
                    f"{theirs}." if (theirs := engine.persons_verdict(task_id)) else
                    f"Signing is yours: `signal(task_id={task_id}, signal={verdict})` when you agree with it."))
        return "recorded" if verdict else _classify_no_verdict(engine, task_id, out)
    _why: list = []
    if verdict == Verdict.PASS:
        if _signal(engine, task_id, Signal.PASS, validator_id, _why=_why):
            return "pass"
        if pass_held_by_parts_outside(engine, agents, task_id, validated):
            return "rejected"
    elif verdict == Verdict.FAIL:
        if _signal(engine, task_id, Signal.FAIL, validator_id, _why=_why,
                   failed_criteria=tuple(out.get("failed_criteria") or ())):
            return "fail"
    else:  # null/error — never auto-signal an unparsed verdict
        return _classify_no_verdict(engine, task_id, out)
    # WITH THE FSM'S OWN REASON. "The node revalidates on the graph's next change" is true and
    # useless on its own: some refusals are transient (children not settled yet — the graph WILL
    # change) and some are standing (the node's plan no longer passes the Syntactic level — nothing
    # will change it but a person). Told apart only by the reason, which existed and went to the log
    # alone, so an unattended run waited out its whole ceiling on a refusal nobody could read.
    engine.emit_info("delegate", f"{task_id}: validator verdict {verdict} "
                     + ("did not land" if _why == [NO_ROW_YET] else "REJECTED by the FSM")
                     + (f" — {_why[0]}" if _why else "")
                     + ". The node revalidates on the graph's next change; if that is about "
                       "the node's own plan rather than about its children, nothing will change it "
                       "on its own — `list_holes` names what to repair.")
    return "rejected"
