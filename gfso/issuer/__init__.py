"""THE ISSUER FUNCTION — the issuer's moves, where the issuer is a machine.

In a graph the system holds, the issuer of a node is its parent's executor, and at the root under AUTO
the system moves for the goal's customer, who does not intervene. Every state in which the protocol
waits on an issuer then needs someone to make the move (Inv-8) — and the one such move that existed
(answering a dispute) was made by a model given the node's contract and the complaint, and nothing of
the task or its state. This package is that party: ONE context assembled from the graph, six questions,
and only the canon's moves as answers, each checked by code before anything is signalled.

- plan       a split the plan gate holds (§11.5): fix it, dispute a finding, or refine it once
- dispute    CHALLENGED: accept with the corrected contract, or reject with the reason
- escalation ESCALATED: re-ASSIGN (deadline, budget, criteria, executor), re-decompose the split above it, or CANCEL
- repair     contact refuted the decomposition: revise the covering child, or add one
- split      a childless node estimated larger than one session of its executor: its split is owed (§3.7)
- parked     its executor's rounds ended with the node still in its hands: re-ASSIGN or CANCEL
- external   BLOCKED and no producer still to finish clears it: resolve (confirming the named producers it needs),
             promote, re-ASSIGN, or CANCEL

`plan`, `repair` and `split` are the moves of the node's own executor (the author of its split and the issuer of
its children); the other four are the node's issuer's. Under AUTO the root's criteria are the user's contract: a pinned
check is re-pinned by an accepted dispute, a text of theirs is changed only by them — an answer that needs one changed
goes to them with the text it proposes (`_goes_to_him`).
"""
from __future__ import annotations

import contextlib
import dataclasses
import functools
import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from gfso import tools as _tools
from gfso import store
from gfso.executions import machine, turn, where_it_runs
from gfso.workspaces import choose_hands, standing
from gfso.adapters.execution import LocalExecution, scratch_of

from gfso.adapters.snapshots import NotTheDelivery, Uncopied, validated_at, snapshot, swap
from gfso.adapters.worktrees import NODES as _NODES
from gfso.adapters.llm.stats import is_limit, refused_by_limit, the_call_was_cut, what_stopped
from gfso.adapters.llm.structured import parse_structured, schema_instruction
from gfso.inflight import being_split
from gfso.config import LIMIT_RETRY_S, SYSTEM, WATCH
from gfso.core.graph.model import on_the_wall, project_max_iterations, project_now
from gfso.core.graph.mutations import Schedule, producers_of
from gfso.core.graph.review import (NO_VERDICT, UNDECIDED, finding_pool, finding_reasons, is_undecided, read_stamp,
                                    review_read, sentences_of, undecided_key)
from gfso.core.handlers.structural import risks_naming_own_criteria
from gfso.core.protocol.procedure import (BOUND_TEXT, check_bound_limit, COMMAND_TEXT, DERIVED_EXITS_0, EXACT_TEXT, EXPECT_TEXT, PROCEDURE_TEXT, as_read, inputs_token,
                                          materialize_inputs, same_probe, PROBE_S, pinned_files, probe_id, probe_key,
                                          probes_from as _checks_of, with_named_files, criterionless)
from gfso.core.protocol.invariants import PAST_BOUND, as_demanded, quoted_in, word_normal
from gfso.core.protocol.accounting import PLACE, REPORT, TIME, WORDS, not_decidable_as_written, refused_why
from gfso.core.types import (AgentId, CONTACT_ROUND, Criteria, DoneReason, INPUTS_TOKEN, PlaceUnavailable, Register, RevisionReason,
                             Signal, SignalData, Spec, Stage, State, TaskId, consents_in, register_of, set_aside_of,
                             system_decides)
from gfso.critic.runner import drafting
from gfso.decompose.build import authoring, build_graph_live, land
from gfso.decompose.extract import extract_spec
from gfso.decompose.seams import RUNS, SeamFinding, seam_problems
from gfso.engine import DraftUnreviewed, ISSUERS_WORDS, loose_finding_key, unread
from gfso.engine.acts import NO_ROW_YET
from gfso.engine.blind import WAS_RIGHT, unshown
from gfso.derivations import derivation, deriving
from gfso.engine.validation import Unread
from gfso.engine.admission import DRAFTING, ROOT_DRAFT, SPLIT_DRAFT, VERSION_DRAFT
from gfso.engine.audit import RE_ISSUED, on_current_version
from gfso.engine.audit import standing_block
from gfso.engine.turns import CAN_BLOCK, FREE_ANSWERS, STANDING, names
from gfso.engine.frontier import refuted_reading, withheld_over
from gfso.engine.parking import USERS_WAY
from gfso.engine.undecided import Undecided, amid
from gfso.engine.validation import (REPLAN, is_auto_root, l2_gate_on, users_criteria,
                                    users_plan, users_split)
from gfso.roster import default_agents
from gfso.packets import must_show, answered_challenges, answered_blocks, answers_given, as_shown
from gfso.engine.events import emit_cb
from gfso.packets import HELD, TECH_REPORT, UNMOVED, checkout_note, file_tech_reports
from gfso.engine.closures import refuted_passes

log = logging.getLogger("gfso.issuer")

PROMPT = Path(__file__).parent / "issuer.md"


def _prompt() -> str:
    """The issuer's instructions, the per-check bound and a derivation's exit said from their one owner (`procedure`)."""
    return PROMPT.read_text(encoding="utf-8").replace("<PROBE_S>", str(PROBE_S)).replace(
        "<DERIVED_EXITS_0>", DERIVED_EXITS_0)

#: The largest rework budget a re-issued contract may carry, as a multiple of the project's default — the machine
#: issuer's own forecast of the rounds a re-issue earns (§12.15 Φ3: a counter is a forecast; finiteness is the deadline's, Φ2).
REWORK_EXTENSION = 2

#: The longest a re-issued contract may run, in hours — the machine issuer's forecast of what a re-issue earns.
MAX_EXTEND_HOURS = 48

#: The tail of a delivery the issuer reads — the part that says what was done and what was checked.
DELIVERY_TAIL = 4000

#: The trail entries the issuer reads, newest last.
TRAIL = 30

#: The questions whose mover is the node's EXECUTOR (the author of its split); the rest are its issuer's.
SPLIT_QUESTIONS = ("plan", "repair", "split")
#: …and its issuer's, which go up as his own BLOCK where he cannot answer them (`block_up`)
ISSUERS_QUESTIONS = ("dispute", "escalation", "external", "parked")

#: What the issuer answering a dispute may use in the node's workspace: the validator's envelope, read and run.
#: A dispute says what the contract's checks do in the world — a fact about S, which only contact reads
#: (SINGLE-SEAM, §3.5). With no tools the issuer rejected a true challenge twelve times on a belief about what
#: GNU `head` prints that one run of it refutes (GB_coreutils_tmiy4m001, 2026-10-07); the holder of the same
#: node under SOLO ran it and repaired the check.
CONTACT_TOOLS = ("Read", "Bash", "Glob", "Grep")

#: The longest one dispute's contact may run, in seconds.
CONTACT_TIMEOUT_S = 900

CONTACT = ("# Contact\nYou are in the node's workspace, `{where}`, with a shell.\n{checkout}What this question turns "
           "on — what "
           "the contract's checks print here, whether anything can pass them, whether a blocker is real — is a fact "
           "of this machine: before you decide, RUN what decides it (the checks in question, and whatever the "
           "executor says they show) and quote in your justification each command you ran and what it printed. A "
           "rejected dispute that ran nothing is refused. A check you write anew is run first too: in a scratch "
           "directory, with the reference it compares against standing in for the work under the name the "
           "criterion's description demands (e.g. `exec -a <name> <reference>`), it must show what it expects — "
           "write no check that what the criterion describes would fail. Change nothing here: what you need to "
           "write goes under `mktemp -d`.\n\n")


class Unavailable(Unread):
    """The model layer did not answer at all (a rate limit, a dropped transport): not the issuer's answer,
    so not counted against the node — the question is asked again later. `limit`: the account's usage limit refused
    it, which lifts at a time of day, not after a doubling (`LIMIT_RETRY_S`)."""

    def __init__(self, why: str, limit: bool = False):
        super().__init__(why)
        self.limit = limit


def unanswered(calls) -> Optional[Unavailable]:
    """A run whose every model call ended in error answered nothing — the same fact for an issuer's turn and for a
    review. Read as an answer that moved nothing, sixteen reviews an account's limit refused spent the free answers,
    and every real answer after it waited 32, 64, 120 min (GB_sql_database_tnb3ow508, 2026-10-22)."""
    errs = [str(c.get("error") or "") if isinstance(c, dict) else "" for c in calls or ()]
    if errs and all(errs):
        return Unavailable(f"every model call ended in error — {errs[-1]}",
                           limit=refused_by_limit(calls))
    return None


@dataclass(frozen=True)
class Verbs:
    """What the issuer calls on the product's own model layer, handed in by the dispatcher that runs it:
    a model, the busy registry a long call announces itself in, the Level-2 review, and one refine
    round. Handed in rather than imported so this package sits below the delegation layer it serves."""
    llm: object          # model name -> a runner with run_agent / tag_last / calls
    busy: object         # name -> a context manager announcing a long call on the server
    review: object       # (engine, node id) -> the review's reply
    refine: object       # (engine, node id) -> the refine round's reply
    place: object = None  # (engine, agents, node id) -> the directory the node's work is in, or None
    execution: object = None  # (engine) -> where a turn runs, and all it runs (`executions.turns_execution`), None = here
    # (engine, spec dict, node, llm) -> its new checks run over the base, the witnesses they need written by `llm` first;
    # raises ValueError where the go would refuse them — the one bar every door to a new contract meets (§12.16)
    bar: object = None


@contextlib.contextmanager
def _contact_place(where: str, ex, project=None):
    """Where an issuer's contact with a node lays its inputs and its copy of the place: a ROUND OF THAT NODE'S
    VALIDATION SCRATCH, as a validator's run is — its session writes only its own round, and no other node's session
    reaches it. A root's too where places stand apart: in the base it worked in its executor's
    container and could change the delivery. On this host, for a place that is no node's (the base, a chat's tree),
    the temp its session holds: its copy is read by id there all the same. `project`: whose places hold a base's
    rounds (`scratch_of`). Gone when the contact ends, with
    what was laid beside it (`laid_beside`)."""
    if _NODES not in str(where) and not ex.apart:
        lent = ex.scratch("gfso-issuer-inputs-", dir=ex.temp_of(where))
    else:
        lent = ex.scratch(CONTACT_ROUND, dir=str(scratch_of(where, project, ex)))
    with lent as d:
        yield d

def _barred(engine, node, d: dict, verbs: "Verbs | None", llm=None) -> "str | None":
    """Why the bar refuses the new checks of `d` (a spec as the go reads it: `subtasks` and their `criteria`) — None
    where it admits them, the witnesses they need first written into `d` in place by the system's own model, as the
    planner's are at a go, so its issuer is never left without a move (§12.16 (ii)). Every new contract the issuer
    makes — a revision, a dispute's answer, a child it adds — meets the one bar the go is (§12.16)."""
    if verbs is None or verbs.bar is None:
        return None
    ex, own = _execution(engine, verbs), llm is None
    llm = llm or (verbs.llm(engine.system_model(), execution=ex) if ex else verbs.llm(engine.system_model()))
    try:
        verbs.bar(engine, d, node, llm)
    except ValueError as no:
        return str(no)
    finally:
        if own:         # …its own call, booked as the issuer's (a model handed in is booked by its holder)
            engine.record_llm_usage(Stage.ISSUER, llm, TaskId(str(node)))
    return None


def _witnessed(engine, node, spec, verbs: "Verbs | None", llm=None):
    """(`spec` with the witnesses its new checks need, or why the bar still refuses it — `_barred`)."""
    d = {"subtasks": [{"id": str(node), "criteria": [{"name": c.name, "check": [p.to_dict() for p in c.check or ()]}
                                                     for c in spec.criteria]}]}
    if bad := _barred(engine, node, d, verbs, llm):
        return spec, bad
    wrote = {(c["name"], p.get("command")): p.get("mutation") for c in d["subtasks"][0]["criteria"] for p in c["check"]}
    return dataclasses.replace(spec, criteria=tuple(dataclasses.replace(c, check=tuple(
        dataclasses.replace(p, mutation=wrote.get((c.name, p.command)) or p.mutation) for p in c.check or ()))
        for c in spec.criteria)), None


def _execution(engine, verbs: "Verbs | None"):
    return verbs.execution(engine) if verbs is not None and verbs.execution is not None else None


def _a_turn(fn):
    """`fn(engine, …)`, a turn of the system's issuer (`executions.turn`)."""
    @functools.wraps(fn)
    def call(engine, *a, **kw):
        """`fn` inside the turn."""
        with turn(engine):
            return fn(engine, *a, **kw)
    return call


@system_decides()
def signal_ok(engine, task_id: TaskId, sig: Signal, source: str, _why: "list | None" = None,
              **kw) -> bool:
    """Send one signal for the system; a party's own comes by the door (`tools.signal`). True when the FSM took it. `_why`
    collects why it did not land, when a caller intends to SAY it rather than only log it — the reason existed and reached the
    log alone. A PASS over a refuted part whose reopen is open is refused here, by the rule the frontier withholds it by
    (`frontier.withheld_over`): it settles the whole the part would be reopened under (§12.8, §12.14); a FAIL is not."""
    if sig == Signal.PASS and (over := withheld_over(refuted_reading(engine, refuted_passes(engine)), task_id)):
        why = (f"no PASS on {task_id}: {', '.join(r.node for r in over)} below it stand(s) at PASS while the current "
               f"recorded verdict for it is FAIL, and can still be reopened — a PASS here settles the whole it would be "
               f"reopened under; its FAIL signs over nothing (§12.8, §12.14)")
        log.warning(why)
        if _why is not None:
            _why.append(why)
        return False
    entry = engine.send_signal_sync(SignalData(signal=sig, task_id=task_id,
                                               source=AgentId(source), **kw))
    ok = bool(entry and not entry.rejected)
    if not ok:
        said = NO_ROW_YET if entry is None else entry.error or "no reason given"
        log.warning(f"{sig.name} on {task_id} did not land: {said}")
        if _why is not None:
            _why.append(said)
    return ok


def crit_block(c, laid: "dict | None" = None) -> str:
    """A criterion as the issuer must see it to repair it: the text AND the procedure that decides it. `laid` — {probe
    id: the directory its pinned inputs were written to} — renders a probe runnable as shown, as a validator's is."""
    def _line(p):
        if p.in_words:
            return f"    - decided by `{probe_id(c.name, p)}` — {p.behaviour}: in words, performed by its validator: «{p.procedure}»"
        d = (laid or {}).get(probe_id(c.name, p))
        return (f"    - decided by `{probe_id(c.name, p)}` — {p.behaviour}: "
                f"`{p.command.replace(INPUTS_TOKEN, d.as_posix()) if d else p.command}`"
                f" → {must_show(p)}"
                + (f" (its {len(p.inputs)} pinned input file(s) are laid down in {d.as_posix()}; in an answer write "
                   f"`{INPUTS_TOKEN}` for that directory)" if d else
                   f" (+{len(p.inputs)} pinned input file(s))" if p.inputs else ""))
    return "\n".join([f"- **{c.name}**: {c.description}"] + [_line(p) for p in (c.check or ())])


def norm_words(text: str) -> set:
    """The words of a name or a reason, lowered — enough to ask "did the dispute name this?".

    A criterion the challenge never mentions is one the issuer would be dropping on his own
    initiative, which is the narrowing this refuses; matching on words rather than on an exact
    substring keeps `parser_accepts_any` inside a sentence about "the parser accepts any program".
    Short tokens are kept: a criterion may be called `c`, and dropping it unasked is the case."""
    return set(word_normal(text).split())


def _named(engine, task) -> frozenset:
    """The node's criteria its standing dispute questions: those its reason names, and those the FAIL it answers
    cites under the version in force — a CHALLENGE after a FAIL is that FAIL's repair (§11.2). The reason alone
    missed «Comment handling in lexical analysis» in "the root's comment handling criterion" (2026-10-14). And those one
    of whose probes it names (`names_a_probe`)."""
    said = engine.challenge_reason(task.id) or ""
    asked, cited = norm_words(said), set()
    for e in reversed(engine.audit_log(task.id)):
        if e.rejected:
            continue
        if e.signal in (Signal.ASSIGN, Signal.ACCEPT_CHALLENGE):
            break
        if e.signal == Signal.FAIL:
            cited |= set(e.failed_criteria or ())
    return frozenset(c.name for c in task.spec.criteria
                     if c.name in cited or not norm_words(c.name) - asked or names_a_probe(said, c))


def questioned(engine, task) -> frozenset:
    """The node's criteria its standing dispute questions (`_named`) — all of them where none is recognised in it: whole
    words are compared, so «строчных букв» names no «Вывод строчными буквами», and an issuer told that a true dispute
    questions nothing here has only its rejection left."""
    return _named(engine, task) or frozenset(c.name for c in task.spec.criteria)


def names_a_probe(said: str, c) -> bool:
    """Does a dispute's text name one of `c`'s probes — by its id's hash, written in any form, or by its behaviour
    quoted whole? A dispute that misnamed the criterion («runtime-cwd-safe-imports» for «runs-from-any-cwd-and-safe-imports»)
    and quoted its probe's behaviour word for word questioned nothing: the issuer's re-pin of that probe was dropped,
    its acceptance refused as changing nothing, and it rejected a true dispute — two FAIL rounds, ~15 min (s17c). Whole,
    and quoted: a behaviour that is a phrase of the quoted one (`the count is correct`), or said in passing, names no
    probe — a criterion nobody disputed would be re-pinned."""
    flat, norm = " ".join(said.split()).lower(), lambda t: " ".join(str(t or "").split()).lower().rstrip(" .,;:!?")
    return any(re.search(rf"(?<!\w){probe_id(c.name, p).rsplit('#', 1)[-1]}(?!\w)", said) for p in c.check) or any(
        (b := norm(p.behaviour)) and re.search(rf"{re.escape(o)}\s*{re.escape(b)}[\s.,;:!?]*{re.escape(e)}", flat)
        for p in c.check for o, e in _QUOTES)


#: the quotes a dispute writes a probe's behaviour between, opener and closer
_QUOTES = (("'", "'"), ('"', '"'), ("«", "»"), ("`", "`"), ("‘", "’"), ("“", "”"))


# === The context: one piece, from the graph ===

def _label(t) -> str:
    return t.label()


def _covers(parent, child_id) -> str:
    return ", ".join(m.criterion_name for m in parent.criterion_mappings
                     if str(m.child_id) == str(child_id)) or "nothing mapped"


def _split_lines(engine, parent, skip=None) -> str:
    return "\n".join(f"- `{k.id}` ({_label(k)}) — {k.state.name}, Del={k.assignee}, covers "
                     f"{_covers(parent, k.id)}" + _SETTLED * _settled(engine, k)
                     for k in engine.graph.get_active_children(parent.id) if str(k.id) != str(skip)) or "- none"


#: A settled child the plan already rests on is not reopened (§12.14: consumed, once logged it stands); what it left
#: uncovered is carried by a new child — told only "the covering child must carry what failed", the issuer was refused
#: on every `revise_child` and the node closed (critic r5, 2026-10-04)
_SETTLED = " — SETTLED and relied on: not revised or reopened; a new child carries what it left (`add_child`)"


def _settled(engine, k) -> bool:
    return k.state in (State.DONE, State.ABANDONED) and engine.graph.is_consumed(k)


def _goal_and_why(engine, task) -> list[str]:
    """The goal as the user stated it, and the chain of criteria that makes this node necessary."""
    chain, node = [], task
    while node.parent_id is not None:
        parent = engine.graph.get_task(node.parent_id)
        chain.append((parent, node))
        node = parent
    out = [f"# The goal\n{node.spec.name or ''}\n\n{node.spec.description}\n"] if chain else []
    if chain:
        lines = [f"- `{p.id}` ({_label(p)}), {p.state.name}; this branch carries: {_covers(p, c.id)}"
                 for p, c in reversed(chain)]
        direct = chain[0][0]
        risks = "\n".join(f"- {n.item}" for n in set_aside_of(direct)) or "- none"
        out.append("# Why this node exists\n" + "\n".join(lines)
                   + f"\n\n## Its siblings in `{direct.id}`'s split\n{_split_lines(engine, direct, task.id)}"
                   + f"\n\n## The split's ACCEPTED_RISKS\n{risks}\n")
    return out


def _what_happened(engine, task) -> list[str]:
    """The node's own record: its trail, the last verdict per criterion, and what was delivered."""
    trail = [f"- {a.timestamp:%Y-%m-%d %H:%M} {a.signal.name} by {a.source}: "
             f"{a.old_state.name if a.old_state else '—'} → {a.new_state.name if a.new_state else '—'}"
             + (f" · failed {', '.join(a.failed_criteria)}" if a.failed_criteria else "")
             + (f" · {a.reason}" if a.reason else "") + (f" · {a.justification}" if a.justification else "")
             for a in engine.audit_log(task.id) if not a.rejected]
    out = ["# What happened to it\n" + ("\n".join(trail[-TRAIL:]) or "- nothing yet")]
    # …an undecided validation goes up as a block on the node above, so what answered it was said there
    up = engine.climbs_to(task.id) if engine.undecided_with_its_issuer(task.id) else None
    if told := answered_blocks(engine, [task, *([up] if up is not None else [])]):
        out.append(told.strip())
    if rec := engine.get_exec_verdict(task.id):
        said = {str(p.get("criterion")): p.get("evidence") for p in rec.get("per_criterion") or []}
        gone = {c for c, ev, cmds in engine.rework_findings(task.id) if said.get(c) and not (ev or cmds)}  # all released
        out.append(f"## The last recorded verdict: {rec.get('verdict')}\n" + "\n".join(
            f"- {p.get('criterion')}: {p.get('verdict') or p.get('result')} — "
            + ("nothing it was refuted by binds the next PASS (a withdrawn pinned probe): not "
               "demanded" if p.get("criterion") in gone else str(p.get("observed") or p.get("evidence") or "")[:400])
            for p in rec.get("per_criterion") or []))
    if delivered := engine.deliver_result(task.id):
        out.append(f"## The last delivery (tail)\n{str(delivered)[-DELIVERY_TAIL:]}")
    # …and why its sessions stopped without a signal: told nothing, the issuer re-issued a root 38 times whose packet no
    # longer fit the executor's window, each session ending `prompt_too_long` (GB_sql_database_tmxu0n436)
    if stopped := [str(r.get("message")) for r in engine.pipeline_log()
                   if str(r.get("message", "")).startswith(f"{task.id}: ")
                   and any(k in str(r.get("message")) for k in (UNMOVED, HELD))
                   and not is_limit(r.get("message"))]:     # a limit window's probes would evict the real stop reasons
        out.append("## Its sessions that stopped without a signal (latest)\n" + "\n".join(f"- {m}" for m in stopped[-3:]))
    return out


#: how the refusal of an acceptance that changed nothing opens
NOTHING = "your acceptance changed no criterion as it will stand, so it decided nothing"


def _decided_nothing(engine, task, answer: dict) -> str:
    """Why an acceptance that changed nothing is no decision, and the move that is one: where the dispute questions a
    criterion, its re-pin — steered to REJECT there, an issuer rejected a true dispute (s17c)."""
    if asked := sorted(_named(engine, task)):
        return (f"{NOTHING}. The dispute questions "
                f"{', '.join(asked)}: where its check fails correct work, ACCEPT with that "
                f"criterion's disputed probe replaced by one whose expectation holds, every other probe carried")
    return (f"{NOTHING}. Where the disputed probe "
            "is no check of the contract — what a validator ran on an earlier delivery binds nothing — and every criterion "
            "can be met as written, the dispute has "
            "nothing to take back: REJECT it saying so, and the executor delivers. Where a check of the contract is "
            "false on correct work, ACCEPT with that criterion replaced by one whose check holds")


def _accepted_spec(engine, task, criteria: list, every: bool = False):
    """The contract an acceptance's `criteria` install (`spec_with`) — the user's criteria all kept, a check
    re-pinned only where the dispute questions it at an AUTO root; `every`: as if it questioned them all."""
    repin = (frozenset(c.name for c in task.spec.criteria) if every
             else questioned(engine, task) if is_auto_root(engine.graph, task) else frozenset())
    return spec_with(task, criteria, additions_only=users_criteria(engine.graph, task), repin=repin,
                     split=_split_of(engine, task))


def _no_decision(engine, task, answer: dict, spec) -> str:
    """Why an acceptance decides nothing, and the move that is one — '' where it decides. A re-pin the contract does not
    take refuses it whole, beside whatever else it changes: taken in part, the impossible pin stayed and the executor
    re-consented to it; told only "changed nothing", an issuer whose re-pin of the disputed probe was left out rejected a
    true dispute, two FAIL rounds on a pin no correct program prints (s17c)."""
    stored, asked = {c.name: len(c.check) for c in task.spec.criteria}, questioned(engine, task)
    if is_auto_root(engine.graph, task) and (fewer := [
            f"{n} with {len(_checks_of(a))} probe(s) where it holds {stored[n]}" for a in answer.get("criteria") or ()
            if (n := str(a.get("name", ""))) in asked and 0 < len(_checks_of(a)) < stored[n]]):
        return (f"your acceptance re-pins {'; '.join(fewer)}, and a root check is never re-pinned with fewer probes, so "
                f"the acceptance is refused whole. Keep every probe: replace the disputed one, carry the others as they "
                f"stand")
    took = {c.name: c for c in spec.criteria}
    every = _stated(engine, task, answer)
    left = [c.name for c in every.criteria if c.name in stored and took.get(c.name) != c]
    if left and not is_auto_root(engine.graph, task) and users_criteria(engine.graph, task):
        return (f"your acceptance re-pins {', '.join(left)}, and a node of the user's plan takes additions only: its "
                f"checks are the user's. Add a criterion whose check holds, or REJECT saying why the contract stands")
    if left:
        return (f"your acceptance re-pins {', '.join(left)}, which the dispute does not question — it names neither "
                f"the criterion nor one of its probes, by its id or its behaviour quoted whole — so the acceptance is "
                f"refused whole. A root check is re-pinned only where the dispute questions it "
                f"({', '.join(sorted(asked))}). Re-pin what it questions, every other check carried")
    # an acceptance that changes no criterion as it will stand answers nothing:
    # re-offered unchanged, it was challenged again ten times and the part closed by count (AUTO haiku coreutils,
    # root.build, 2026-10-12) — the criteria echoed back as they stand included (11 of them, same row)
    unchanged = took == {c.name: c for c in task.spec.criteria}
    return _decided_nothing(engine, task, answer) if unchanged else ""


def _own_split(engine, task) -> str:
    """The node's own split with each child's WHOLE contract. Named only, a plan could not be reviewed: asked
    what a plan decision rested on, a holder named the children's criteria and checks (3 of 4 forks of one
    decision, 2026-09-25 — one run, small n) — and a criteria edit replaces the whole set, so names alone
    invite a destructive one."""
    return "\n".join(f"- `{k.id}` ({_label(k)}) — {k.state.name}, Del={k.assignee}, covers {_covers(task, k.id)}\n"
                     + "\n".join("  " + line for c in k.spec.criteria for line in crit_block(c).splitlines())
                     for k in engine.graph.get_active_children(task.id)) or "- none"


def seam_findings(engine, task_id) -> list[SeamFinding]:
    """What the split's own claims of its seams contradict (`decompose.seams`) — the check its authoring ran, read again
    wherever the split is repaired: the plan was checked when written, and a repair fed by contact was not."""
    return seam_problems(extract_spec(engine, str(task_id))) if engine.graph.get_active_children(task_id) else []


def _seams_text(seams: list) -> str:
    """The seam findings as what they are: a report on the split, holding nothing — a child the repair adds or revises
    is where they are met, and nothing waits on them."""
    return ("## What this split's own claims about its seams contradict (reported — nothing waits on these; a child "
            "you add or revise is where one is met)\n" + "\n".join(f"- {s}" for s in seams))


def _gate_findings(engine, task_id, focus: str = "") -> str:
    """What the plan gate holds open, each finding WITH its reason; ⊥ said as ⊥. Keys alone gave the issuer
    nothing to act on, and an absent review printed as "none" beside a question claiming findings were open —
    three samples, three invented moves (2026-09-25). `focus`: the one finding this turn answers
    (`machine_answers`), the others having turns of their own."""
    holes = "\n".join(f"- {h.check_name}: {h.details}" for h in engine.split_holes(task_id)) or "- none"
    if seams := seam_findings(engine, task_id):   # reported, never gated (§20.10, form item (4)): beside, not inside
        holes += "\n\n" + _seams_text(seams)
    open_ = engine.open_l2_findings(task_id)
    if open_ is None:
        return (f"Syntactic holes:\n{holes}\n\nLevel-2: no current review of this version of the plan — "
                f"nothing is a Level-2 finding until one runs (the holes come first)")
    rec = engine.get_critique(task_id) or {}
    why = finding_reasons(rec)
    conflicts = [str(c.get("why") or "") for c in rec.get("conflicts") or ()]
    lines = [f"- `{k}` — " + (why.get(k) or next((w for w in conflicts if k.startswith("conflict:")
                                                   and " ".join(w.split())[:60] in k), ""))
             for k in open_]
    own = sum(map(is_undecided, open_))
    # …and what the review reported without gating — a conflict with a settled child — to the party whose move lifts it:
    # kept only in the stored record, no issuer saw it (critic over 2f8ddcc)
    if told := [l for l in str(rec.get("semantic_findings") or "").splitlines() if l.startswith("[reported, not gating")]:
        holes += ("\n\nReported, not gating, each with its reason (a settled child's criterion against a live one: a new "
                  "pinned check of the contested behaviour on the live child decides which holds; a split deferred on "
                  "nothing it needs: split that part now):\n" + "\n".join(f"- {l}" for l in told))
    return (f"Syntactic holes:\n{holes}\n\nLevel-2 findings (a `dispute` names one EXACTLY as written between "
            f"the backticks):\n" + ("\n".join(lines) or "- none")
            + ("\n\nA finding that no child carries one of this node's own pinned probes is closed by giving a child "
               "a criterion whose probe `carry`s that probe's id (shown after `decided by`) — the system copies it "
               "exactly, its pinned inputs included." if lines else "")
            + (f"\n\n{own} of them (`undecided: …`) are requirements of this node's OWN goal that none of its OWN "
               f"criteria's PINNED CHECKS decides: no move on a child closes one — the next review names it again. "
               f"What closes one is a NEW pinned check of the clause its finding says no check probes — `add_criterion` "
               f"on this node with that check (a criterion over checks already pinned here decides nothing new and is "
               f"refused), then `reshape` with `map` gives it the child that delivers it."
               + ("" if is_auto_root(engine.graph, engine.graph.get_task(task_id)) else
                  " A finding that only names another disguise of what a pinned check already refuses is that "
                  "check's residue: `dispute` it, its reason naming that check's id.")
               if own else "")
            + (f"\n\nTHIS TURN ANSWERS ONE FINDING: `{focus}` — each other finding has a turn of its own."
               if focus else ""))


def _users_sentence(engine, task) -> str:
    """The opening of the goal as its user wrote it — the root's description, which no issuer rewrites — the
    reference an answer's language is pinned to. "The language the goal is written in" left the model to infer
    it: on an English goal one plan answer came back in German and put German criteria into the user's goal
    (measured 2026-09-25, with the operator's own language already kept out of the call)."""
    while task.parent_id is not None and (up := engine.graph.get_task(task.parent_id)) is not None:
        task = up
    text = " ".join((task.spec.description or task.spec.name or "").split())
    return re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0][:160] or "(the goal as written above)"


def issuer_context(engine, task_id: TaskId, question: str, refusal: str = "", laid: "dict | None" = None,
                   lists: "str | None" = None, ex=None, focus: str = "") -> str:
    """Everything the issuer needs to answer about `task_id`, and nothing twice: the goal, why the node exists,
    its contract, and what the question needs — for the plan and the repair, the split's whole contracts; for the
    plan, the gate's findings with their reasons and nothing of the node's history (a holder asked what its plan
    decision rested on did not use the deadline or the rework count — one decision, 4 forks,
    experiments/e3_specbench/issuer_context_probe.py); for the others, what happened to the node. NOT CARRIED,
    a named residue: the source statement a goal points to and files in the workspace — the issuer has tools
    only on a dispute (`CONTACT`), and the holder used both. `lists`: where a long list's file goes — the contact's
    own round, which its session holds (`list_key`)."""
    task = engine.graph.get_task(task_id)
    out = _goal_and_why(engine, task)
    plan, split = question == "plan", question in SPLIT_QUESTIONS
    out.append(f"# The node: `{task.id}` — {task.spec.name}\n\n{task.spec.description}\n\n"
               f"State {task.state.name} · Del {task.assignee}"
               + ("" if plan else f" · rework {task.iteration}/{task.max_iterations} · deadline "
                                  f"{on_the_wall(engine.graph, task.deadline) if task.deadline else 'none'}")
               + "\n\n## Its contract (the WHOLE obligation)\n"
               + ("\n".join(crit_block(c, laid) for c in task.spec.criteria) or "- (no criteria)"))
    if engine.graph.get_active_children(task.id):
        out.append(f"## Its own split\n{_own_split(engine, task) if split else _split_lines(engine, task)}")
    if not plan:   # a repair needs what was observed failing: the verdict and the delivery ride here
        out += _what_happened(engine, task)
    if why := unread.said(engine.graph, task_id):
        out.append(f"## What stands here is not read clean\n{why}")
    if why := refused_why(lapsed_report(engine, task), task.spec.criteria, spent=engine.input_spent(task.id)):
        out.append("## Why its validation decided nothing — the refused report, per criterion not passed\n"
                   + "\n".join(f"- {w}" for w in why))
    if question == "plan":
        out.append(f"## What the plan gate holds open\n{_gate_findings(engine, task_id, focus)}")
        # …and the issuer's answers to this node's challenges on the version in force: unseen, a rejected challenge was
        # raised again unchanged, the findings being the same (critic, 2026-10-07) — the executor's packet reads the same
        out += [s.strip() for s in (answered_challenges(engine, task), answered_blocks(engine, [task])) if s]
    if question == "repair":
        out.append("## What contact refuted\n" + (what_contact_refuted(engine, task_id)
                                                   or "- a child consumes a producer that was cancelled (see the split above)"))
        if seams := seam_findings(engine, task_id):
            out.append(_seams_text(seams))
    if question == "external":
        named = "\n".join(f"- `{p}` — {engine.graph.get_state(TaskId(p)).name}" for p in block_named(engine, task_id))
        out.append(f"## The producers its block named (`prerequisites` picks from these)\n{named or '- none'}")
        if order := engine.order_refuted_by(task_id):
            out.append(f"## What its block names cannot come first\n{order}")
    if question == "dispute":
        out.append(f"## THE DISPUTE, in its executor's words\n"
                   f"{engine.challenge_reason(task_id) or '(no reason recorded)'}")
        if given := answers_given(engine, task):
            out.append(given.strip())
    if question == "plan":
        # …AND THE NODE'S OWN REGISTER, which the context showed only as its parent's: a root has none above it,
        # so a hole on the root's register was asked about with the register itself nowhere in view.
        _own = "\n".join(f"- «{n.item}»" + (" — the split's denial by S: its odds, not an accepted risk; it covers no "
                                             "gap (§9.2)" if n.denial else "")
                         for n in register_of(task).items) or "- none"
        _flag = risks_naming_own_criteria(task)
        out.append(f"## This node's own ACCEPTED_RISKS\n{_own}"
                   + (f"\n\nNaming one of this node's criteria (CHECK-4; `drop_risk` takes them out): "
                      + "; ".join(f"«{i}»" for i in _flag) if _flag else ""))
    q, moves = QUESTIONS[question], moves_for(engine, task, question)
    out.append(f"# The question: {ask_of(engine, task, question)}"
               + (_undecided_asks(engine, task) if lapsed_report(engine, task) and engine.validation_spent(task.id)
                  and not _run_again(engine, task) else
                  "\n\nIts offer lapsed: its contract never started, and a lapse shows nothing infeasible (an executor "
                  "that finds a contract so challenges it) — continue it with a new contract whose deadline leaves what it "
                  "waits on time; closing it is not a move here."
                  if _offer_lapsed(engine, task) else
                  "\n\nIts delivery stands unvalidated: its validation was refused, and each criterion it did not "
                  "pass is listed above under «Why its validation decided nothing» with what it asks of you — rewrite "
                  "one not decidable as written, its check with it; state the bound a check past it needs, or re-pin "
                  "it; for one nothing observed could decide, say so, and rewrite it decidable here or re-present it. "
                  "`reassign` carries your answers; the executor re-delivers the same result and it is validated "
                  "then — re-presented unchanged, a criterion not decidable as written is refused again. Closing it is "
                  "not a move here."
                  if lapsed_report(engine, task) else
                  "\n\nIts delivery stands unvalidated: the validation's bound passed with no verdict, which says "
                  "nothing against the work — `reassign` keeping its contract re-presents it, the executor re-delivers "
                  "the same result and it is validated then; closing it is not a move here."
                  if _validation_lapsed(engine, task) else
                  "\n\nThis is the user's goal under AUTO, its rework rounds spent: closing it is theirs, and so is what it "
                  "demands. `reassign` with no `criteria` and a larger `max_iterations` continues it as it stands; a criterion, a "
                  "check or a text you state goes to them as your proposal, nothing installed."
                  if _rounds_spent_on_his_goal(engine, task) else
                  "\n\nThis is the user's goal under AUTO: closing it is theirs, not yours — continue it with a contract "
                  "it can be met under; unanswered, it closes by its bound."
                  if "cancel" in q["moves"] and "cancel" not in moves else
                  "\n\nThis node is part of the plan the user handed in: closing it is theirs, not yours."
                  if "cancel" in q["moves"] and "cancel" not in moves else "")
               + ("\n\nIf this split cannot be made to stand — what it needs is not yours to give — `block`: you execute this "
                  "node, and its issuer is asked then with your words; the answer comes back to you."
                  if question in SPLIT_QUESTIONS and "block" in moves else
                  "" if question not in ISSUERS_QUESTIONS else
                  "\n\nIf you cannot answer it — what it needs is not yours to give — `block`: "
                  + (f"you execute `{engine.climbs_to(task.id).id}`, and its issuer is asked then, with the words of every "
                     f"part of yours that stands; the answer comes back to you." if "block" in moves else
                     "it then waits for who is above you, and you are asked again once he has answered."))
               + (f"\n\n{made} answer(s) were given on this split with nothing passed, delivered or heard from a person "
                  f"since; after {FREE_ANSWERS} it goes up without you. An answer that brings the same question back is none."
                  if (made := engine.turns(task.id, question in SPLIT_QUESTIONS)) else "")
               # …a dispute's answer is its own schema's, `block` always one of the three
               + "\n\nAdmissible moves: " + ", ".join(f"`{m}`" for m in (q["moves"] if question == "dispute" else moves))
               + f"\n\nWrite every text you return in the same language as this sentence the user wrote: "
                 f"«{_users_sentence(engine, task)}» — even where other text in this packet is in another "
                 f"language"
               + (f"\n\n## Your previous answer was REFUSED\n"
                  f"{_with_the_way_up(engine, task, refusal) if question == 'dispute' else refusal}\nAnswer again within the rules."
                  if refusal else ""))
    return "\n\n".join(out) + "\n"


def _undecided_asks(engine, task) -> str:
    """What a spent ⊥ asks of the machine issuer (`_left_as_it_was`)."""
    return ("\n\nIts delivery stands unvalidated: its validation read this delivery under this contract — the delivered tree and "
            "its build, the criteria and their checks — and decided nothing, its one re-ask spent; each criterion it did not "
            "pass is listed above under «Why its validation decided nothing» with what it asks of you. Only a change of what "
            "the validation reads changes that. `reassign` carries it in `criteria`, and the same executor re-delivers under "
            "it, validated then: each criterion listed, under its own name, "
            + (f"an empty `description` keeping its text. {_SECONDS}" if users_criteria(engine.graph, task) else
               "with another text, another or a further check, or the bound its check needs (`bound_s`)")
            + ". One left as it was is no answer: the same tree re-delivered under the same contract — its report reworded or "
              "not — is not run again. Closing it is not a move here.")


QUESTIONS = {
    "plan": {"ask": "the plan gate holds this node's split (§11.5) — the review's findings, or the "
                    "Syntactic holes, are open. Make the split carry its criteria, or show a finding wrong — "
                    "or, where the defect is in this node's OWN contract (its criteria jointly unsatisfiable, "
                    "one no procedure can decide, or a requirement of its goal no criterion writes), which no "
                    "split repairs, challenge the contract to its issuer.",
             "moves": ("revise_child", "add_child", "drop_child", "reshape", "add_criterion", "drop_risk",
                       "dispute", "refine", "challenge", "block")},
    "dispute": {"ask": "the executor CHALLENGED this contract. Can the contract be met as written? A report that the "
                       "work is more than one session names no defect: its sessions continue one another (each hands "
                       "over to the next) until the criteria hold or the deadline; reject it "
                       "saying so, the work goes on under the same contract.",
                "moves": ("accept", "reject", "block")},
    "escalation": {"ask": "the node is ESCALATED — its executor's contract ended without a verdict (the trail says "
                          "which route): the forecast you issued it with, its deadline and rework bound, did not hold. "
                          "Only you decide, by one of: `reassign` — a new contract for it (a later deadline, a larger "
                          "bound, corrected criteria, another executor); `redecompose` — the split you hold, of which it "
                          "is a part, re-made in one act: it leaves, and the `children` you name (each with `replaces` "
                          "naming it where it stands in for it) carry what it covered; `cancel` — close it.",
                   "moves": ("reassign", "redecompose", "cancel", "block")},
    "repair": {"ask": "the split needs repair: contact REFUTED it (the node FAILED on criteria its children "
                      "cover while they passed — the covering child must carry what failed, or, where that "
                      "child is SETTLED, a new child must), or a confirmed dependency of a child runs against the plan's order (a "
                      "producer that cannot finish before it — only a re-decomposition restores it, §15.5). FIRST, "
                      "where a child's BLOCK on the cycle names its own criteria whose checks run its consumers' code "
                      "(a part checked by building and running the whole), `split_off` that child: `child_id` it, "
                      "`items` those criteria — every one its BLOCK names — and, if none of its own would remain, "
                      "`criteria` its own unit is checked by. One act keeps all its work: it is re-authored in "
                      "place without them, its passed parts kept, and a new sibling (`child`: name, description) "
                      "carries them with their checks, after the consumers they run. Otherwise, in ONE `reshape` "
                      "drop the children the cycle runs through and add those that replace them, cut so that none "
                      "waits on one that waits on it. Or a child waits on a producer that was cancelled (drop that "
                      "Dep, and cover what it fed another way). Or contact CONTESTS it: the node FAILED where a SETTLED part's own "
                      "pinned check did not hold on the node's delivery — if the delivery broke the part, the split "
                      "stands and the node's executor repairs the work; if the part's criterion does not hold on the "
                      "whole, `reshape` with `unmap` takes that part's check off the node, the part staying DONE, and "
                      "gives the criterion the child that carries it.",
               "moves": ("revise_child", "split_off", "add_child", "drop_child", "reshape", "drop_dependency", "block")},
    "split": {"ask": "this childless node was estimated larger than one session of its executor, so it is not a "
                     "leaf and its split is owed (§3.7, §11.5 deferred decomposition): its DELIVER as a leaf "
                     "is refused. Split it.",
              "moves": ("refine", "block")},
    "parked": {"ask": "the executor's rounds on this node twice ended without any signal. Decide what "
                      "happens to the node.",
               "moves": ("reassign", "cancel", "block")},
    "external": {"ask": "the node is BLOCKED and no producer finishing will clear it — it names nothing the "
                        "graph still has to produce, or producers that already passed, or producers that "
                        "cannot finish before it (its reason is in the trail). RESOLVE what its block named: of "
                        "those producers, `prerequisites` lists the ones it really needs — they have passed, so they "
                        "are confirmed into its Dep — and the rest are refuted as it resumes (`[]`: none of them; a "
                        "block that names only the size of its own work names nothing it lacks, and resumes so). If "
                        "what it lacks is something this project can produce that no node makes yet, PROMOTE it — a "
                        "producer beside it in the split you hold, which it then waits for (§11.3: mandatory for a "
                        "producible blocker) — never a second producer for one that already passed. Else re-issue "
                        "it (a contract it can meet without that), or close it.",
                 "moves": ("promote", "resolve_block", "reassign", "cancel", "block")},
}

_CRITERIA = {"type": "array", "items": {"type": "object", "properties": {
    "name": {"type": "string"}, "description": {"type": "string"},
    "check": {"type": "array", "items": {"type": "object", "properties": {
        "behaviour": {"type": "string"}, "command": {"type": "string", "description": COMMAND_TEXT},
        "expect": {"type": "string", "description": EXPECT_TEXT},
        "procedure": {"type": "string", "description": PROCEDURE_TEXT},
        "exact": {"type": "boolean", "description": EXACT_TEXT},
        "bound_s": {"type": "number", "description": BOUND_TEXT},
        "carry": {"type": "string", "description": "the id of one of THIS node's own pinned probes, as shown after "
                  "`decided by` (`criterion#hex`): the system copies that probe into this criterion exactly — command, "
                  "expect and its pinned inputs with their content; the other fields of this probe are then ignored. "
                  "Use it when the plan gate says a child does not carry the parent's probe."},
        "inputs": {"type": "array", "items": {"type": "object", "properties": {
            "path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"]}}},
        "required": ["behaviour", "command", "expect"]}}},
    "required": ["name", "description", "check"]}}

#: What shows an expectation an answer pins without the work (`blind`) — wherever an answer pins one.
_DERIVATIONS = {"type": "array", "items": {"type": "object", "properties": {
    "criterion": {"type": "string"}, "probe": {"type": "string"}, "derived_by": {"type": "string"}},
    "required": ["criterion", "probe", "derived_by"]}, "description":
    "ON A NODE WHOSE WORK WAS DELIVERED (by it or below it), and AT THE ROOT OF AN AUTO PROJECT always, for every probe "
    "your criteria pin there that is not pinned already — one a criterion you add carries (an accept, `add_criterion`, "
    "`reassign`, `revise_child`), every probe of a child you create under such a node (`add_child`, `promote`, "
    "`split_off`, `reshape`), and one you change on a criterion that stands "
    "AND the one it replaces: the criterion, the probe's command, and `derived_by` — a command that PRINTS that probe's "
    "true expected output WITHOUT running the work under test (it runs where only the probe's pinned inputs are, "
    "`{inputs}` naming them), e.g. python3 with its standard library, sqlite3 included. A probe you pin must print its "
    "`expect` (one its exit code decides: its true exit status, 0 where it holds; pytest over named test files, its "
    "exit deciding, owes none); a replaced one's must not print its "
    "old one; " + DERIVED_EXITS_0 + "."}

MOVE_SCHEMA = {
    "type": "object",
    "properties": {
        "tech_report": TECH_REPORT,
        "move": {"type": "string"},
        "justification": {"type": "string", "description": "why — in terms of the contract and the goal"},
        "criteria": {**_CRITERIA, "description": "reassign / revise_child: the WHOLE criteria set as it "
                     "will then stand, kept ones unchanged and included — on the user's goal and the parts of their "
                     "plan a text is theirs, and one you change is not installed (an empty `description` keeps it, no "
                     "`criteria` keeps them all); split_off: only the criteria the child gains"},
        "derivations": _DERIVATIONS,
        "child_id": {"type": "string", "description": "revise_child / drop_child / split_off: which child"},
        "covers": {"type": "array", "items": {"type": "string"},
                   "description": "revise_child: this node's criteria the child carries — maps them to it"},
        "child": {"type": "object", "description": "add_child: {name, description, criteria, covers: "
                  "[this node's criterion names it carries], reads: [ids of this node's children whose "
                  "result its checks read — each becomes a Dep, so it runs after them; in a reshape, also the "
                  "name of a child the same reshape adds], replaces: [ids of children the same reshape drops that "
                  "it stands in for — their consumers then read it; a child named as the one it replaces needs "
                  "none]}; promote: {name, "
                  "description, criteria} of the producer of what the blocked node lacks; split_off: {name, "
                  "description} of the sibling the moved criteria go to (its criteria, covers and reads are the "
                  "system's)"},
        "criterion": {"type": "string", "description": "dispute: the finding's criterion"},
        "items": {"type": "array", "items": {"type": "string"},
                  "description": "drop_risk / reshape: the ACCEPTED_RISKS entries (their text) that name this node's "
                                 "criteria; split_off: the child's criteria moved to the new sibling; challenge: the contract's fields it questions (criterion names, "
                                 "`deadline`)"},
        "children": {"type": "array", "items": {"type": "object"},
                     "description": "reshape / redecompose: the children added, each as `add_child`'s `child`"},
        "drop": {"type": "array", "items": {"type": "string"},
                 "description": "reshape / redecompose: ids of children leaving the split (active, not settled); "
                                "redecompose drops the escalated node itself unasked"},
        "map": {"type": "object", "additionalProperties": {"type": "array", "items": {"type": "string"}},
                "description": "reshape: children standing in the split → this node's criteria each now carries "
                               "(added to what it carries) — the split's mapping, no child revised"},
        "unmap": {"type": "array", "items": {"type": "object", "properties": {
                      "criterion_name": {"type": "string"}, "child_id": {"type": "string"}},
                      "required": ["criterion_name", "child_id"]},
                  "description": "reshape: standing pairs taken out of the split's mapping — a SETTLED part whose "
                                 "criterion does not hold on this node leaves its validation, and stays DONE"},
        # add_criterion reuses `criteria`: the NEW criteria to append to this node's own contract
        "another_executor": {"type": "boolean", "description": "reassign: hand it to a different executor"},
        "extend_hours": {"type": "number", "description": "reassign: the new deadline, hours from now"},
        "max_iterations": {"type": "integer", "description": "reassign: the new contract's rework budget"},
        "action": {"type": "string", "description": "resolve_block: what was done about the blocker"},
        "prerequisites": {"type": "array", "items": {"type": "string"},
                          "description": "resolve_block: the ids, among the producers its block named, whose result "
                                         "the node really needs — each enters its Dep; the others, and all where you "
                                         "name none, are retracted"},
        "cause": {"type": "string", "enum": ["spec_defect", "scope_expansion", "capability_mismatch", "other"],
                  "description": "reassign / revise_child / add_criterion: why the contract or its executor changes"},
    },
    "required": ["move", "justification"],
}

#: The dispute's own answer: two decisions, the corrected contract on an accept.
ISSUER_SCHEMA = {
    "type": "object",
    "properties": {
        "tech_report": TECH_REPORT,
        "decision": {"type": "string", "enum": ["accept", "reject", "block"]},
        "justification": {"type": "string",
                          "description": "why — in terms of the contract. On a rejection this is "
                                         "what the executor is given to work from."},
        "criteria": {**_CRITERIA, "description":
                     "ON ACCEPT, only when the contract changes: on a node of a plan the user gave, only the "
                     "criteria you ADD; otherwise the WHOLE set "
                     "as it will then stand, each with its pinned `check` — one you omit is dropped. On the user's goal and "
                     "the parts of their plan the texts are theirs: an empty `description` keeps the text as it stands, and "
                     "a criterion you omit is kept. ON BLOCK there: the criteria as you propose them to the user."},
        "derivations": _DERIVATIONS,
    },
    "required": ["decision", "justification"],
}


# === The rules every answer passes before anything is signalled ===

def _probes(stored, answered: tuple) -> tuple:
    """The answer's probes, each carrying the stored probe's pinned inputs where it restates one (same
    command) — the issuer sees only that inputs exist, never their contents, so a restatement must not
    drop the corpus. No probes in the answer = the stored ones stand. A REWRITTEN command that still reads
    `{inputs}` carries the criterion's pinned files: an accepted dispute corrects the command, and dropped
    inputs left `{inputs}/x` unresolved — a probe printing "No such file" and then its `ok` (critic over
    session a597fc08)."""
    if not answered:
        return stored.check
    by_cmd = {pr.command: pr for pr in stored.check if pr.command.strip()}
    pinned = tuple({path: (path, body) for pr in stored.check for path, body in pr.inputs}.values())
    # …and a probe that NAMES the files without their content gets the content this criterion pins (`with_named_files`):
    # an accepted dispute re-pinned an integration node's commands and kept its 41 files named and empty (2026-10-22)
    files = pinned_files([stored])
    named = lambda pr: dataclasses.replace(pr, inputs=tuple(with_named_files(
        {"name": stored.name, "check": [{"command": pr.command, "inputs": list(pr.inputs)}]}, files)["check"][0]
        ["inputs"].items()))
    # …and its stated bound (`bound_s`), as `planning._exact_kept` keeps one: restated without it, the check fell to the
    # default and a 9-minute suite came back ⊥ on the restatement alone
    kept = lambda pr: (dataclasses.replace(pr, bound_s=by_cmd[pr.command].bound_s)
                       if pr.bound_s is None and pr.command in by_cmd else pr)
    return tuple(kept(dataclasses.replace(pr, inputs=by_cmd[pr.command].inputs) if pr.command in by_cmd and not pr.inputs
                      else dataclasses.replace(pr, inputs=pinned) if not pr.inputs and INPUTS_TOKEN in pr.command
                      else named(pr) if pr.inputs else pr) for pr in answered)


def spec_with(task, criteria: list, additions_only: bool = False, repin: frozenset = frozenset(), split=()) -> Spec:
    """The node's contract with its criteria as the answer states them — merged BY NAME onto the stored
    ones, so what the answer does not speak to (Dep glue, composition, pinned inputs) is carried, not
    silently dropped. A criterion the answer leaves out is dropped, except one whose check reads a producer's result
    (`depends_on`), which carries its Dep edge.
    `additions_only`: no stored criterion is dropped; the answer adds new names, words a stored one where it demands
    something else (`as_demanded`; a blank description is the standing text) — whether that text may stand is
    `his_texts`'s to say of the answer whole: put back here in silence, the stored one was left beside a check that
    contradicts it (user-path-20261228-171541) —, and re-pins the check of a criterion named in `repin` — the ones a
    dispute questioned — never with fewer probes. The
    procedure is the issuer side's instrument, not the user's word: a probe its own criterion's text refutes was
    re-written eight times and dropped each time until the root closed by count (AUTO haiku sql_database, root
    «Comment handling», 2026-10-14); and the same answers restated every other criterion, one of them 3 probes → 1."""
    criteria, why = _carry(task, criteria, split)   # a probe kept by its id is the stored one, never the placeholder beside it
    if why:
        raise ValueError(why)
    stored = {c.name: c for c in task.spec.criteria}
    if additions_only:
        answered = {str(c.get("name", "")): _checks_of(c) for c in criteria}
        texts = {str(c.get("name", "")): str(c.get("description") or "") for c in criteria}
        said = lambda c: c.description if as_demanded(texts.get(c.name)) in ("", as_demanded(c.description)) else texts[c.name]
        pinned = lambda c, new: new if c.name in repin and len(new) >= len(c.check) else c.check
        return dataclasses.replace(task.spec, criteria=tuple(
            dataclasses.replace(c, description=said(c), check=pinned(c, _probes(c, answered.get(c.name, ())))) for c in task.spec.criteria) + tuple(
            Criteria(c.get("name", ""), c.get("description", ""), check=_checks_of(c))
            for c in criteria if c.get("name") not in stored))
    named = {str(c.get("name", "")) for c in criteria}
    kept = tuple(dataclasses.replace(stored[c["name"]], description=c.get("description", ""),
                                     check=_probes(stored[c["name"]], _checks_of(c)))
                 if c.get("name") in stored
                 else Criteria(c.get("name", ""), c.get("description", ""), check=_checks_of(c))
                 for c in criteria)
    glue = tuple(c for c in task.spec.criteria if c.depends_on and c.name not in named)
    return dataclasses.replace(task.spec, criteria=kept + glue)


def held_by_a_holder(engine, party: str) -> bool:
    """Is this party one whose moves the system never makes — the person, or an agent under its own name
    (`Engine.system_moves_for`)?"""
    return not engine.system_moves_for(party)


def system_splits(engine, task) -> bool:
    """Is this childless node's owed split (§3.7) the system's to make — the refine round on it? The split is the
    node's executor's move and the round re-authors no contract (`held_contract`), so wherever the system executes
    the node — an AUTO root included — and only under a mode (before modes the system made no split move). Where it
    is not, the node's work goes on as before and its executor's DELIVER as a leaf is refused, the lift his split —
    the system must not stop spawning on a node whose split nobody would then make."""
    return (not engine.graph.get_active_children(task.id)
            and engine.split_owed(task.id) is not None and not held_by_a_holder(engine, str(task.assignee)))


def split_has_a_mover(engine, agents, task) -> bool:
    """Will someone make this node's owed split — the system (`system_splits`), or its issuer, a party no role
    of the registry stands for (a person, the holder), who is shown it as his step? Only then may the system stop
    spending sessions on it; with nobody to move, the node runs as before (its DELIVER refused, parked, asked)."""
    return system_splits(engine, task) or agents.get(str(engine.graph.issuer_of(task.id))) is None


#: what opens the refusal of an answer that changes a text of the person's, of one that only adds to a disputed contract, and
#: of one that changes a check they wrote in words — and what each is known by on the log (`_told`)
HIS_TEXT = "a criterion's text on the person's goal, or on a part of their plan, is theirs"
ONLY_ADDS = "an addition makes no contract that cannot be met one that can: every criterion and check must hold together (§2.2)"
HIS_CHECK = "under AUTO the person's checks in words on the goal stay as they wrote them"
#: the move left where only the person's text ends a dispute; every refusal of an answer over their criteria names it
#: (`_with_the_way_up`)
TO_HIM = "`block`, with that text in `criteria`: nothing is changed, and it goes to the person as your proposal"


def _worded_by_the_system(engine, task, c) -> bool:
    """Is `c`'s text the system's writing alone: no act of the person's signed on this node installed it or left it
    standing — his packet, his answer to a dispute, his rejection of one? Read off the log."""
    text, by_system = None, False
    for e in engine.audit_log(task.id):
        if e.rejected or e.signal not in (Signal.ASSIGN, Signal.ACCEPT_CHALLENGE, Signal.REJECT_CHALLENGE):
            continue
        now = text if not e.spec else next((k.get("description") for k in json.loads(e.spec).get("criteria") or ()
                                            if k.get("name") == c.name), None)
        text, by_system = now, (by_system or now != text) and (e.by_system or str(e.source) == SYSTEM)
    return by_system


def _systems_wording(engine, task, c) -> Optional[str]:
    """What the system may put in place of `c`'s text on the person's goal: "" — any text, of one nobody asked for
    (`asked` blank); his own whole sentences that hold the words it quotes, where it worded them — a fragment drops
    the negation or the condition it stood under —; None — nothing, the text being his: he signed it, it is his words
    already, his plan's, of no quote, or no Level-2 reading would hear what the change loses."""
    if (not is_auto_root(engine.graph, task) or users_plan(engine.graph) or c.asked is None
            or not l2_gate_on(engine.graph) or not _worded_by_the_system(engine, task, c)):
        return None
    if not c.asked.strip():
        return ""
    words = engine.persons_words(task) or ()
    his = " ".join(dict.fromkeys(s for w in words for *_, s in sentences_of(w) if quoted_in(c.asked, s)))
    return None if not his or any(as_demanded(c.description) in as_demanded(w) for w in (*words, his)) else his


def _reworded(task, spec: Spec) -> dict:
    """{criterion of the node: its text by `spec`, None where dropped} of those `spec` words otherwise."""
    new = {c.name: c.description for c in spec.criteria}
    return {c.name: new.get(c.name) for c in task.spec.criteria if new.get(c.name) != c.description}


def his_texts(engine, task, spec: Spec) -> dict:
    """Of the texts `spec` changes on the person's goal or a part of his plan (`_reworded`), those only he may — the one
    rule every door reads. A machine that drops or rewords a criterion there can reach DONE on a goal nobody asked for,
    the false "done" this mode is measured for; what it may put in place is `_systems_wording`'s."""
    if not users_criteria(engine.graph, task):
        return {}
    changed = _reworded(task, spec)
    own = {c.name: _systems_wording(engine, task, c) for c in task.spec.criteria if changed.get(c.name)}
    return {n: text for n, text in changed.items()
            if own.get(n) is None or own[n] and as_demanded(own[n]) != as_demanded(text)}


def narrowing_at_the_root(engine, task, new_spec: Spec) -> Optional[str]:
    """Why `new_spec` changes a text of the person's (`his_texts`) — or None. The pinned check is not that word: re-pinned
    only by an accepted dispute over the criteria it questioned (`spec_with`), it passes the same admission gates and
    stands on the log as a revision."""
    if not (his := his_texts(engine, task, new_spec)):
        return None
    return (f"{HIS_TEXT}: this answer drops or rewords {', '.join(his)}, so it is refused whole. An empty `description` "
            f"keeps the text" + ("; the checks are yours to replace where they are false"
                                 if is_auto_root(engine.graph, task) and task.state == State.CHALLENGED else ""))


def _pins(c) -> set:
    """The checks a criterion pins, each with what decides it and the time it is given."""
    return {(same_probe(p), p.exact, p.bound_s) for p in c.check or ()}


def _replaces_a_check(task, spec: Spec) -> bool:
    """Does `spec` say a standing check was wrong — one of the node's is gone from its criterion?"""
    now = {c.name: _pins(c) for c in spec.criteria}
    return any(_pins(c) - now[c.name] for c in task.spec.criteria if c.name in now)


def _only_adds(engine, task, spec: Spec) -> bool:
    """Does an acceptance at the person's goal leave every text and check standing and add to them? V is a conjunction, so
    it answers no dispute that the contract cannot be met; what it adds chooses a reading that is his."""
    return (is_auto_root(engine.graph, task) and spec.criteria != task.spec.criteria
            and not _reworded(task, spec) and not _replaces_a_check(task, spec))


def adding_to_the_disputed(engine, task, spec: Spec) -> Optional[str]:
    """Why an acceptance that only adds to the disputed contract is refused whole (`_only_adds`) — or None."""
    if not _only_adds(engine, task, spec):
        return None
    return (f"{ONLY_ADDS}. This acceptance only adds to the disputed contract, so it is refused whole. Where a check is false, "
            f"replace that check; where the contract holds as written, `reject`, saying why")


def _told(engine, task) -> list[str]:
    """What the machine issuer was refused with in the wait `task` stands in, a lapse of that wait included: read off the log,
    so a restart keeps it, back to the last move on the node or on the one its question goes up to — his answer there is a
    new start."""
    up, said = engine.climbs_to(task.id), []
    about = {str(task.id)} | ({str(up.id)} if up is not None else set())
    for e in reversed(engine.audit_log()):
        if str(e.task_id) not in about:
            continue
        if not e.rejected and e.signal != Signal.TIMEOUT:
            break
        if e.rejected and str(e.task_id) == str(task.id):
            said.append(str(e.error or ""))
    return said


def _over_a_dispute(engine, task) -> bool:
    """Does the question `task` stands with come of its executor's dispute — standing, or lapsed into its escalation?"""
    return State.CHALLENGED in (task.state, _lapsed_from(engine, task))


def _demands_anew(task, spec: Spec) -> bool:
    """Does an answer stating `spec` demand at the goal, beside its texts (`his_texts`), what the person did not: a criterion
    the contract has not, more checks than a criterion holds, another check in place of theirs in words (`_words_kept`)? A
    pin in place of a pin, and its derivation, are the system's instrument."""
    held = {c.name: len(c.check or ()) for c in task.spec.criteria}
    return bool(_words_kept(task, spec)) or any(len(c.check or ()) > held.get(c.name, -1) for c in spec.criteria)


def _goes_to_him(engine, task, spec: Spec, why: str, told: list) -> bool:
    """Is an answer `why` refuses, over the person's criteria, theirs to give — `spec` the contract as it states it, `told`
    what its issuer had been refused with before (`_told`)? At once, where a text of theirs is what the dispute questions, no
    check is said wrong and nothing else bars it: only the text ends it. Else once the bar it meets was named and it meets it
    again: a text of theirs still changed; at the goal, where it demands what they did not (`_demands_anew`), an addition, a
    check in words of theirs, one its own derivation shows right, or what was refused word for word the same — a refusal over
    the system's own check alone is the machine's to lift, however often it is told; nothing changed, told whose the rest
    is. By what the answer asks for, never by how many there were (§12.15 Φ3)."""
    if not why or not users_criteria(engine.graph, task):
        return False
    disputed = _over_a_dispute(engine, task)
    if (disputed and why.startswith(HIS_TEXT) and not _replaces_a_check(task, spec)
            and questioned(engine, task) & set(his_texts(engine, task, spec))):
        return True
    bars = [HIS_TEXT] + ([ONLY_ADDS, HIS_CHECK, WAS_RIGHT, why.rstrip(". ")]
                         if disputed and is_auto_root(engine.graph, task) and _demands_anew(task, spec) else [])
    return (any(bar in why and bar in was for bar in bars for was in told)
            or why.startswith(NOTHING) and any(TO_HIM in was for was in told))


def _with_the_way_up(engine, task, why: str) -> str:
    """The refusal `why` of an answer over the person's criteria, with the moves left where no check is wrong (§12.16 (ii)):
    his own sentence in place of the system's wording, and the question to him."""
    if not why or not users_criteria(engine.graph, task) or TO_HIM in why:
        return why
    back = [f"«{c.name}» — «{his}»" for c in task.spec.criteria
            if c.name in questioned(engine, task) and (his := _systems_wording(engine, task, c))]
    return (why.rstrip(". ") + ". "
            + (f"Where the system's own wording is what cannot be met, `accept` with the person's sentence, verbatim, as the "
               f"`description`: {'; '.join(back)}. " if back else "") + f"Where only another text can be met, {TO_HIM}.")


#: why a dispute the machine would accept is the person's: what it asks for is theirs, or it asks for nothing
_RIGHT = "The system finds its executor's dispute right, and no move of its own ends it"
_NO_CHANGE = "The system finds its executor's dispute right, and its answer changes nothing in the contract"


def _proposed(engine, task, answer: dict, block: bool = False) -> Spec:
    """The contract an answer proposes to the person, for him to read, never to install: beside the standing checks, those it
    states where a root takes none: of a criterion the dispute questions (fewer than stand), or more than one it does not
    question holds. A `block`'s is as it was written, whatever the dispute questions: a mark an acceptance takes for a
    copyist's slip is there what is proposed."""
    if not answer.get("criteria"):
        return task.spec
    spec, stood = _accepted_spec(engine, task, answer["criteria"], every=block), {c.name: c for c in task.spec.criteria}
    said = {str(c.get("name", "")): c for c in _carry(task, answer["criteria"], _split_of(engine, task))[0]}
    asked = stood if block else questioned(engine, task) | {
        c.name for c in _stated(engine, task, answer).criteria
        if c.name in stood and len(c.check or ()) > len(stood[c.name].check or ())}

    def read(c):
        """`c` with what the answer says of it and `spec` left out."""
        if c.name not in said or c.name not in stood:
            return c
        text = str(said[c.name].get("description") or "").strip() if block else ""
        held = {same_probe(p) for p in c.check or ()}
        more = tuple(p for p in _probes(stood[c.name], _checks_of(said[c.name])) if same_probe(p) not in held) if c.name in asked else ()
        return dataclasses.replace(c, check=tuple(c.check or ()) + more,
                                   description=c.description if text.split() in ([], c.description.split()) else text)
    return dataclasses.replace(spec, criteria=tuple(map(read, spec.criteria)))


def _put_to_him(task, spec: Spec, why: str, way: str, theirs: bool = True) -> str:
    """The question the person is asked: why it is his — `theirs`: it asks for what only he changes —, what is proposed —
    every text, criterion and check of `spec` the contract does not hold, and the check in words of his it would stand in
    place of — and `way`, his act where the step it is read on cannot name it."""
    was, said = {c.name: c for c in task.spec.criteria}, []
    for c in spec.criteria:
        old = was.get(c.name)
        if old is None:
            said.append(f"a new criterion «{c.name}»: «{c.description}»")
        elif c.description != old.description:
            said.append(f"«{c.name}», now «{old.description}», would read «{c.description}»")
        stood = {same_probe(p): p for p in (old.check if old else None) or ()}
        now = {same_probe(p) for p in c.check or ()}
        gone = [f"«{p.procedure}»" for k, p in stood.items() if p.in_words and k not in now]
        said += [f"«{c.name}» would be checked by " + (f"`{p.command}` → {' ⏎ '.join(p.expect.splitlines()) or 'exit 0'}" if p.command
                                                         else f"{p.behaviour}: «{p.procedure}»")
                 for p in c.check or () if same_probe(p) not in stood]
        said += [f"in place of {', '.join(gone)}"] if gone else []
    return (f"{why.strip().rstrip('.')}. "
            + ("Only the person changes what their goal demands, so the" if theirs else "The") + " contract stands as it was."
            + (f" Proposed: {'; '.join(said)}." if said else "") + (f" {way}" if way else ""))


def underived_at_the_root(engine, task, new_spec: Spec, answer: dict, where: Optional[str] = None,
                          execution=None) -> Optional[str]:
    """Under AUTO an expectation the system pins on the user's goal is a claim about the world made for the user, shown by
    the same derivation a re-pin owes once the work stands (`blind.unshown`) — before it stands too: nothing above the
    root demands what a wrong pin lets through. Measured: the executor disputed `50000.0 * 1.1 > 55000` as false, the
    system — having run only the engine under test — accepted and re-pinned the root's check to the engine's output, and
    the root passed (GB_sql_database_tn74a0108, 2026-10-20). Once the work stands the engine's door holds it, for every
    node and writer, and this adds nothing. A criterion the answer adds is such a claim too: skipping new names let the
    replay's landing answer add an eight-digit escape pin beside the root's four-digit prose (PLAN_CONSISTENT_BEFORE_GO r3)."""
    if not is_auto_root(engine.graph, task):
        return None
    return _words_kept(task, new_spec) or (None if engine.work_stands(task.id) else unshown(
        task.spec.criteria, new_spec, derivation(answer.get("derivations"), lambda: ((where,), execution))))


def _words_kept(task, new_spec: Spec) -> Optional[str]:
    """Why `new_spec` drops or replaces a check in words the person's goal pins at this root — or None. No derivation
    shows a reading wrong, so «the probe it replaces must be shown wrong» can never be met for one: skipped, any derivable
    command replaced it (outside critic over 6ab2a458); and the goal's criteria are the person's (§2.2)."""
    now = {c.name: {same_probe(p) for p in c.check or ()} for c in new_spec.criteria}
    gone = [f"«{c.name}» «{q.behaviour}»" for c in task.spec.criteria for q in c.check or ()
            if q.in_words and same_probe(q) not in now.get(c.name, set())]
    return (f"{HIS_CHECK} — no derivation shows a reading "
            "wrong, and the goal's criteria are theirs (§2.2): " + ", ".join(gone) + " would be dropped or replaced; keep "
            "each as pinned, and bring a change of it to the person") if gone else None


def off_the_goal(engine, task, new_spec: Spec, answer: dict, where: Optional[str] = None, verbs=None) -> Optional[str]:
    """Why a contract the system installs on this node leaves the user's goal at an AUTO root — narrowed
    (`narrowing_at_the_root`) or pinned with an expectation no derivation shows (`underived_at_the_root`) — or None. One
    rule for every door that installs it: held at the dispute's answer alone, `add_criterion` and the escalation's
    `reassign` landed the same wrong pin unchecked (critic's reproduction, 2026-11-16)."""
    return (narrowing_at_the_root(engine, task, new_spec)
            or underived_at_the_root(engine, task, new_spec, answer, where, _execution(engine, verbs)))


def _turned_off_the_goal(engine, task, new_spec, actor, answer, verbs, where) -> Optional[str]:
    """`off_the_goal` for a move installing the node's own contract, its refusal on the log as a refused re-ASSIGN — where
    the issuer's next turn reads it (`refused_on_this_version`), as the dispute's refusals are (`_turned_back`)."""
    if bad := off_the_goal(engine, task, new_spec, answer, where, verbs):
        engine.record_refused_move(task.id, Signal.ASSIGN, actor, bad)
    return bad


def seam_keeping_executor(engine, task, another: bool) -> Optional[AgentId]:
    """An executor for a re-issued node that keeps every seam around it: from this project's pool,
    not its parent's Del, not any child's Del — else a node would verify itself or its own work."""
    parent = engine.graph.get_task(task.parent_id) if task.parent_id else None
    ok = engine.seam_keepers(parent.assignee if parent else None, task.id)
    if not another and str(task.assignee) in {str(a) for a in ok}:
        return task.assignee
    return ([a for a in ok if str(a) != str(task.assignee)] or ok or [None])[0]


# === The moves — each one the canon gives the mover in that state, checked before it is made ===

def _signalled(engine, task_id, sig, actor, **kw) -> tuple[bool, str]:
    why: list = []
    try:
        return signal_ok(engine, task_id, sig, actor, why, **kw), "; ".join(why)
    except DraftUnreviewed as no:          # …held at the bar, as any move of the machine's (`land_the_machines_move`)
        return False, str(no)
    except ValueError as no:               # …refused before the queue, its reason on the log (`Engine._refuse_before_the_queue`)
        return False, str(no)


def _offer_lapsed(engine, task) -> bool:
    """Did this node of the user's plan reach the issuer's decision by its offer lapsing (§12.4: OFFERED's timeout)? A
    lapse is the executor's abstention, recorded without its reason (§12.9): it shows nothing infeasible — an executor
    that finds the contract so says it by CHALLENGE — so the honest move is a new contract, and `cancel` would
    close it on a clock: parts' offers lapsed while their producer worked and one was cancelled
    (GB_c_compiler_tnj930660). Read off how the node ENTERED its decision, not off its producers now: one that passed
    while the issuer's turn waited turned the same lapse into "cannot be carried" (critic over 2d7a0e5)."""
    return (users_plan(engine.graph) and users_criteria(engine.graph, task)
            and _lapsed_from(engine, task) == State.OFFERED)


def _validation_lapsed(engine, task) -> bool:
    """Did this node reach the issuer's decision with its delivery unvalidated — VALIDATING's bound passed with no verdict
    (§12.4)? That says nothing against the work, and the delivery stands on the log: the move it is owed is the contract
    re-presented, the same result re-delivered and validated (§16.14), and `cancel` would discard work no verdict
    indicts (§12.16 (ii)) — a machine issuer cancelled such a delivery "contract fully satisfied" and re-issued it
    (tn7a14284, 2026-10-20)."""
    return _lapsed_from(engine, task) == State.VALIDATING


def lapsed_report(engine, task) -> list:
    """The refused report's entries where this node waits on its issuer over them (`_unjudged`), read for the why per criterion (`accounting.refused_why`); [] otherwise."""
    rec = (engine.refused_report_for_this_delivery(task.id) or {}) if _unjudged(engine, task) else {}
    return list(rec.get("per_criterion") or ())


def _unjudged(engine, task) -> bool:
    """Does a delivery no verdict judged stand on this node, its issuer's to continue? No move discards it, nor hands it to
    another executor (§12.16 (ii), §16.9 exception 4)."""
    return engine.undecided_with_its_issuer(task.id) or _validation_lapsed(engine, task)


#: how the refusal of an answer that leaves an undecided criterion as it was opens — known by it on the log (`_told`)
UNCHANGED = "this answer leaves what the validation could not decide as it was"


def _rounds_spent_on_his_goal(engine, task) -> bool:
    """Did the rework rounds of a goal the system accepts for the person run out on a FAIL (§12.5)? What that hands over is a
    question (§12.15 Φ3); the contract it stands on is theirs."""
    return is_auto_root(engine.graph, task) and task.state == State.ESCALATED and task.done_reason == DoneReason.FAIL


def _asks_what_is_his(engine, task, asks: Spec) -> bool:
    """Does an answer over an undecided criterion of the person's, or over the spent rounds of their goal, change anything
    their contract demands? Whoever cannot decide has found a defect of the spec (§7.1), and theirs is no one else's to
    repair: a check the machine added, or put in place of one, chose the reading, the next validation passed on it, and
    their goal closed with nobody asked."""
    demand = lambda s: {c.name: (as_demanded(c.description), {(same_probe(p), p.exact, as_demanded(p.behaviour)) for p in c.check or ()})
                        for c in s.criteria}
    return ((_rounds_spent_on_his_goal(engine, task)
             or engine.undecided_with_its_issuer(task.id) and users_criteria(engine.graph, task))
            and demand(asks) != demand(task.spec))


def _run_again(engine, task) -> bool:
    """Has a person said go on since the system's check could not run on this delivery? What stands is then run afresh —
    unless its input was read whole (`Engine.input_spent`): that buys no run, and his word stayed newer than the report for ever."""
    return engine.what_left_it(task.id) == PLACE and engine.acted_since_the_report(task.id) and not engine.input_spent(task.id)


def _reissued(engine, task, answer: dict) -> Spec:
    """The contract a re-issue states, a criterion given no text keeping the one it has: blanked, it read as reworded. A check of
    the person's takes what it states only where it ran out of time (`what_left_it`), its seconds then (`_asks_what_is_his`)."""
    if not answer.get("criteria"):
        return task.spec
    repin = frozenset(engine.left_undecided(task.id)) if engine.what_left_it(task.id) == TIME else frozenset()
    stands = {c.name: c.description for c in task.spec.criteria}
    said = [{**c, "description": str(c.get("description") or "").strip() and c["description"] or stands.get(c.get("name"), "")}
            for c in answer["criteria"]]
    return spec_with(task, said, additions_only=users_criteria(engine.graph, task), repin=repin,
                     split=_split_of(engine, task))


#: what the machine may answer over an undecided criterion of the person's
_SECONDS = ("The criteria are the user's: yours is only the time (`bound_s`) of a check said above to have run past its bound. "
            "Anything else you state goes to them as your proposal, nothing installed")


def _left_as_it_was(engine, task, answer: dict) -> str:
    """Why a re-issue over a recorded ⊥ answers nothing: a criterion left undecided stands in it with its text, its checks and
    their bounds — or not at all — or ''. Of those criteria alone: by the whole contract, a criterion added beside one
    answered for it. What it demands of the person's is an answer, theirs to give."""
    if not (engine.undecided_with_its_issuer(task.id) and engine.validation_spent(task.id)) \
            or _run_again(engine, task) or _asks_what_is_his(engine, task, _stated(engine, task, answer)):
        return ""
    was, now = ({c.name: (as_demanded(c.description), _pins(c)) for c in s.criteria}
                for s in (task.spec, _reissued(engine, task, answer)))
    same = [n for n in engine.left_undecided(task.id) if n in was and (n not in now or now[n] == was[n])]
    return "" if not same else (
        f"{UNCHANGED}: {', '.join(same)}. Its validator reads the same words by the same checks and decides nothing again. "
        + (_SECONDS if users_criteria(engine.graph, task) else
           "State each, under its own name, with another text, another or a further check, or the bound its check needs (`bound_s`)")
        + ". Where none is yours to give, `block`")


def _undecided_up(engine, task, why: str) -> str:
    """An undecided validation, or the spent rounds of the person's goal, as it is put above its issuer: why it is there, and
    what was not decided or failed, per criterion."""
    left = (_rounds_left(engine, task) if _rounds_spent_on_his_goal(engine, task) else
            f"Its delivery is {engine.undecided_said(task.id)}")
    return f"{why.strip().rstrip('.')}. {left}"


def _rounds_left(engine, task) -> str:
    """What the spent rounds left on the goal: each criterion its last FAIL names, and each its validation left undecided beside."""
    failed = list(engine.fails_of(task.id)[-1].failed_criteria or ())
    entries = [e for e in (engine.current_exec_verdict(task.id) or {}).get("per_criterion") or () if isinstance(e, dict)]
    said = {str(e.get("criterion")): str(e.get("evidence") or "").strip()[:400] for e in entries}
    lines = [f"{c} — fail" + (f": «{said[c]}»" if said.get(c) else "") for c in failed]
    lines += refused_why([e for e in entries if str(e.get("criterion")) not in failed])
    return f"Its rework rounds are spent ({task.iteration}/{task.max_iterations}): {' · '.join(lines)}"


#: why an undecided criterion of the person's is asked of them, by what left it so (`accounting.what_left_it`)
_WHY_HIS = {WORDS: "What was not decided is a criterion of the user's, and only they say what it means (§7.1)",
            PLACE: "The system's own check of it could not run or decided nothing where it ran, for the cause below; the words of "
                   "the criterion are not in question",
            REPORT: "The validator's report did not cover it, twice: the instrument's gap, not a fault found in the criterion. No "
                    "validator reads the same input a third time, so what comes next is the user's to say"}


def _past_its_issuer(engine, task) -> str:
    """Why an undecided validation is above its machine issuer with no turn of his — or ''. A criterion of the person's is
    theirs, save where a check only ran out of time (TIME); one he answered already, undecided again, he has no other
    answer to; a report nobody could read names none, until a person has said go on."""
    if not engine.undecided_with_its_issuer(task.id) or _run_again(engine, task):
        return ""
    report, spent, his = lapsed_report(engine, task), engine.validation_spent(task.id), users_criteria(engine.graph, task)
    left = engine.what_left_it(task.id)
    if his and (not_decidable_as_written(report) or spent and left in (PLACE, REPORT)):
        why = _WHY_HIS[left]
    elif again := spent and engine.undecided_again(task.id):
        why = f"{', '.join(again)}: undecided again after its issuer changed it"
    elif his and spent and left == WORDS:
        why = _WHY_HIS[left]
    elif spent and not report and not engine.acted_since_the_report(task.id):
        return _undecided_up(engine, task, "Its validation decided nothing, twice")
    else:
        return ""
    return _undecided_up(engine, task, why) + _his_way_out(engine, task, left)


def _his_way_out(engine, task, left: str) -> str:
    """The person's act that ends an undecided part of his plan, for the step that cannot name it: the run again, which his
    answer to the block starts, where the check could not run and a run is still to be had; else a new cut."""
    if not task.parent_id or not users_criteria(engine.graph, task):
        return ""
    return ". Once what stopped it is repaired, RESOLVE_BLOCK has it run again" \
        if left == PLACE and not engine.input_spent(task.id) else f". {_his_way(task)}"


def _over_the_limit(engine, task, answer: dict) -> str:
    """Why seconds a re-issue gives a check that ran past its bound are none it can be given — or ''."""
    late = {i for e in lapsed_report(engine, task) for i in e.get(PAST_BOUND) or ()}
    over = [f"{c.name}: its check does not finish within the time a check may have, {limit:g} s at most (§12.2)"
            for limit in [check_bound_limit()] for c in _stated(engine, task, answer).criteria for p in c.check or ()
            if probe_id(c.name, p) in late and isinstance(p.bound_s, (int, float)) and p.bound_s > limit]
    return "; ".join(over)


def _lapsed_from(engine, task) -> Optional[State]:
    """The state whose bound handed this ESCALATED node to its issuer (`Engine.lapsed_from`), or None."""
    return engine.lapsed_from(task.id) if task is not None else None


def _standing_words(engine, t) -> str:
    """What `t` stands on its issuer with, as it was said."""
    asked = standing_block(engine.audit_log(t.id))
    return str((asked.reason if asked else None) or engine.challenge_reason(t.id)
               or (engine.why_escalated(t.id) if t.state == State.ESCALATED else "") or "(no reason recorded)")


def block_up(engine, up, own: str = "", his: bool = False) -> tuple[bool, str]:
    """BLOCK on `up` by its machine executor, who cannot answer his parts or go on: the words of every part standing on
    him, verbatim, then his own. The signal is the one any executor sends (§11.2); an offer is consented to first
    (§12.4). `his`: the person's to answer at once, no machine asked it."""
    if up.state not in CAN_BLOCK:
        return False, f"{up.id} is {up.state.name}, where no BLOCK is admitted (§12.4)"
    parts = [t for i in engine.carried_to(up.id) if (t := engine.graph.get_task(TaskId(i))).state in STANDING]
    words = "\n".join([*(f"{t.id} ({t.state.name}): {_standing_words(engine, t)}" for t in parts), *([own] if own else [])])
    if up.state == State.OFFERED:
        why, ran = choose_hands(engine, up.id, None, by="session")
        if why:
            return False, why
        with consents_in(up.id, {**ran, "by": "system"}):      # …where that role's own sessions work
            got = _signalled(engine, up.id, Signal.ACCEPT, str(up.assignee))
        if not got[0]:
            return got
    out = _signalled(engine, up.id, Signal.BLOCK, str(up.assignee), reason=words)
    if out[0] and (his or REPLAN in words):
        # …a block only the person's new cut ends is his at once: its issuer has no move that lands on it (a machine's
        # answers to it were refused turn after turn, and its re-issue of the goal lifted it with nothing changed)
        engine.he_cannot(up.id, False, words)
    return out


def _up(engine, task, why: str, his: bool = False) -> dict:
    """A question its machine issuer has no move on: up, with no model asked — else, where no BLOCK of his is admitted,
    it waits for who is above ("users": the goal's, the person). `his`: `block_up`'s."""
    engine.emit_info("issuer", f"{task.id}: {why}")
    up = engine.climbs_to(task.id)
    if up is None or up.state not in CAN_BLOCK:
        engine.he_cannot(task.id, False, why)
        return {"status": "users", "why": why}
    ok, no = block_up(engine, up, why if names(why, str(task.id)) else f"{task.id}: {why}", his)
    return {"status": "applied" if ok else "refused", "move": "block", "why": no or why}


def _blocked_itself(engine, task, why: str) -> dict:
    """`task`'s machine executor cannot go on and says so: BLOCK on it, or — where none is admitted there — its wait."""
    engine.emit_info("issuer", f"{task.id}: {why}")
    if task.state not in CAN_BLOCK:
        engine.he_cannot(task.id, True, why)
        return {"status": "users", "why": why}
    ok, no = block_up(engine, task, why)
    return {"status": "applied" if ok else "refused", "move": "block", "why": no or why}


def _cancel(engine, task, actor, answer, why, verbs):
    """CANCEL. A part of the plan the user handed in is theirs to cut: no such move there (`moves_for`)."""
    return _signalled(engine, task.id, Signal.CANCEL, actor, reason=why or "the issuer closes it")


def block_named(engine, task_id: TaskId) -> list[str]:
    """The producers this node's standing BLOCK named — its provisional records, each adopted into Dep only when the
    issuer's answer confirms it (§11.3)."""
    return sorted({str(e.from_id) for e in engine.get_dependencies() if str(e.to_id) == str(task_id) and e.provisional})


def _resolve_block(engine, task, actor, answer, why, verbs):
    """RESOLVE_BLOCK as its issuer's adjudication of what the BLOCK named (§11.3, §15.5): the `prerequisites` it names
    are confirmed, the rest retract, and none named is `external` — every record refuted. Retracted wholesale, a real
    prerequisite on a producer that had passed counted as a false discovery in q_Dep. A producer the block did not
    name is no answer to it: a new prerequisite is a promotion or a declared Dep."""
    named, real = block_named(engine, task.id), list(dict.fromkeys(map(str, answer.get("prerequisites") or ())))
    # …and over a block that named producers the answer must say which: left out, the move would retract every one —
    # the very wholesale refutation this answer exists to replace; `[]` is the answer «none of them»
    if named and "prerequisites" not in answer:
        return False, (f"{task.id}'s block named {named}: say which of them it really needs in `prerequisites` "
                       f"(those enter its Dep, the rest are retracted; `[]` if none)")
    if bad := [p for p in real if p not in named]:
        return False, (f"`prerequisites` names {bad}, which {task.id}'s block did not name (it named "
                       f"{named or 'none'}): only what it named is confirmed here — a prerequisite it did not name is "
                       f"`promote`d or declared as a Dep")
    return _signalled(engine, task.id, Signal.RESOLVE_BLOCK, actor, external=not real,
                      blocker_task_ids=tuple(TaskId(p) for p in real), action=str(answer.get("action") or why))


def _cause(answer, *types: RevisionReason, default=RevisionReason.OTHER) -> RevisionReason:
    """The cause the issuer gives for a change (§15.6 dial 3) — read only where it types this act: a criteria change
    (q_T: spec_defect, or the sanctioned scope_expansion), a change of executor (q_Del: capability_mismatch). Typed
    OTHER by the machine, every cause the issuer meant went unmeasured (critic r7, B3)."""
    cause = RevisionReason.__members__.get(str(answer.get("cause") or "").upper())
    return cause if cause in types else default


#: what continues a part whose time ran out: no cut of the plan is wrong, so none is asked for (`REPLAN`)
_AS_IT_STANDS = ("RESOLVE_BLOCK continues the part under the contract as it stands; another text of it is a corrected plan of "
                 "theirs")


def _reissue_barred(engine, task, spec: Spec, actor, bad: str) -> str:
    """What becomes of a re-issue of a standing question under another text of the person's (`bad`): theirs, or refused with
    the lift named (`_goes_to_him`). Over a clock that ran out the text is a paraphrase nobody asked for: put to him, it
    stopped the goal for a new plan."""
    if not _goes_to_him(engine, task, spec, bad, _told(engine, task)):
        bad += (". A re-issue with no `criteria` continues it under the contract as it stands; asked for again, the text goes to "
                "the person as your proposal")
        engine.record_refused_move(task.id, Signal.ASSIGN, actor, bad)
        return bad
    way = "" if not task.parent_id else _his_way(task) if _over_a_dispute(engine, task) else _AS_IT_STANDS
    return _up(engine, task, _put_to_him(task, spec, "The system would continue it only under another text", way), his=True)["why"]


def _proposed_to_him(engine, task, asks: Spec) -> str:
    """Such an answer put to the person as the proposal it is (`_put_to_him`), at once: the contract stands as it was."""
    return _up(engine, task, _put_to_him(
        task, asks, _undecided_up(engine, task, "The system proposes what only they may demand"),
        _his_way(task) if task.parent_id else ""), his=True)["why"]


def _reassign(engine, task, actor, answer, why, verbs, where=None):
    if (bad := _carry(task, answer.get("criteria"), _split_of(engine, task))[1]):
        return False, bad
    spec = _reissued(engine, task, answer)
    if _asks_what_is_his(engine, task, asks := _stated(engine, task, answer)):
        return False, _proposed_to_him(engine, task, asks)
    if task.state in STANDING and (bad := narrowing_at_the_root(engine, task, spec)):
        return False, _reissue_barred(engine, task, spec, actor, bad)
    if bad := _turned_off_the_goal(engine, task, spec, actor, answer, verbs, where):
        return False, bad
    spec, bad = _witnessed(engine, task.id, spec, verbs)
    if bad:
        return False, bad
    to = seam_keeping_executor(engine, task, bool(answer.get("another_executor")) and not _unjudged(engine, task))
    # …never below the node's own bound: an answer that asks no budget change changes none (critic)
    budget = min(max(1, int(answer.get("max_iterations") or task.max_iterations)),
                 max(REWORK_EXTENSION * project_max_iterations(engine.graph), task.max_iterations))
    # …and no count of re-issues (§12.15 Φ3): each version ends by its deadline and the bounds, spend by the account's limit
    if to is None:
        return False, "no executor of this project keeps the seams around this node"
    want = project_now(engine.graph) + timedelta(hours=min(MAX_EXTEND_HOURS, max(1.0, float(answer.get("extend_hours") or 24))))
    # INSIDE the parent's deadline, BEFORE its consumers' and AFTER its producers' along Dep (§4.5 item 6, §2.7) — the
    # one writer of ordered deadlines (`Schedule`): written on the parent's, two Dep-linked siblings re-issued got one
    # equal deadline (critic r7, B2); re-issued before its producer, a consumer lapsed again. No ordered one ahead — the
    # parent already due — the issuer types the one it wants (§2.5), the crossing flagged (§12.10).
    parent = engine.graph.get_task(task.parent_id) if task.parent_id else None
    reads = producers_of(spec, engine.graph.declared_edges(task.id))
    deadline = Schedule(engine.graph, parent, {str(task.id): (None, reads, None)}, want=want).defaults()[str(task.id)] or want
    # TYPED (§15.6 dial 3 — the cause is the issuer's to give): a re-issue out of ESCALATED is routine, and a change
    # of executor to keep the seams is no capability mismatch. A criteria change here answers no spec defect the machine
    # could name.
    engine.revise(task.id, spec, AgentId(actor), deadline=deadline, max_iterations=budget,
                  reason=_cause(answer, RevisionReason.SPEC_DEFECT, RevisionReason.SCOPE_EXPANSION)
                  if spec.criteria != task.spec.criteria else RevisionReason.OTHER)
    if str(to) != str(task.assignee):
        with amid(stands=[f"{task.id}'s new version"]):
            engine.reassign(task.id, to, reason=_cause(answer, RevisionReason.CAPABILITY_MISMATCH))
    return True, ""


def _revise_child(engine, task, actor, answer, why, verbs):
    child, bad = _named_child(engine, task, answer)
    if bad:
        return False, bad
    if _settled(engine, child):
        return False, (f"{child.id} is {child.state.name} and the plan rests on it (§12.14) — it is not revised; "
                       f"`add_child` a child that carries what it left, mapped to the criteria that failed")
    # …AND WHICH OF THIS NODE'S CRITERIA IT CARRIES. A criterion added to the node is a coverage hole until a
    # child is mapped to it; with no move to map an existing child, the issuer restated the child that already
    # carried it, was refused, and looped (measured live, AUTO json_parser, after an add_criterion).
    mine = {c.name for c in task.spec.criteria}
    held = {m.criterion_name for m in task.criterion_mappings if str(m.child_id) == str(child.id)}
    covers = [c for c in answer.get("covers") or [] if c in mine and c not in held]
    if not (answer.get("criteria") or covers):
        return False, ("a revised child names its criteria as they will stand (`criteria`), or which of this "
                       "node's criteria it carries (`covers`)")
    crits, why = _carry(task, answer.get("criteria"), _split_of(engine, task))
    if why:
        return False, why
    spec = spec_with(child, crits) if crits else child.spec
    if {c.name: c for c in spec.criteria} == {c.name: c for c in child.spec.criteria} and not covers:
        return False, (f"{child.id} restated unchanged — a fix changes what the child carries (its criteria, or "
                       f"`covers`: which of this node's criteria it carries); a child's dependency criteria are "
                       f"kept whether or not you name them, so to take a dependency out of the split, "
                       f"`drop_child` the child and add the one that replaces it")
    if lost := [c.name for c in child.spec.criteria if c.name not in {k.name for k in spec.criteria}]:
        return False, (f"a revision adds what is needed; it does not remove {', '.join(lost)} from "
                       f"{child.id} — to reshape the split, `drop_child` it and add the child that replaces it")
    # THE CRITERIA IT CARRIES ARE THE SPLIT'S (§2.4): mapped by the split's re-admission, BEFORE the child's contract is
    # touched — revised first, a refused remap left it re-offered and unmapped (critic r16). Two acts, so every refusal
    # of both is read before either writes: a revision refused after the remap left the move half done (critic r17)
    if spec is not child.spec and (bad := _witnessed(engine, child.id, spec, verbs))[1]:
        return False, bad[1]
    spec = bad[0] if spec is not child.spec else spec
    if spec is not child.spec and (no := engine.refusal_for(child.id, Signal.ASSIGN, AgentId(actor), spec=spec)):
        return False, f"{child.id}'s revision would be refused, so nothing of this move was made: {no.why}"
    if covers and not (got := _readmit(engine, task, {"map": {str(child.id): covers}}))[0]:
        return got
    if spec is not child.spec:
        with amid(stands=[f"{child.id}'s coverage"] * bool(covers)):
            engine.revise(child.id, spec, AgentId(actor),
                          reason=_cause(answer, RevisionReason.SPEC_DEFECT, RevisionReason.SCOPE_EXPANSION))
    return True, ""


def _drop_child(engine, task, actor, answer, why, verbs):
    """The split's own re-decomposition (§11.5: an issued child a re-admission drops is cancelled, a settled one
    stays). Without it the machine issuer could only add: a split whose children were mutually dependent —
    measured live, a tokenizer and a container parser each needing the other, the Dep cycle freezing every
    sibling — had no answer but restating a child it may not narrow. What the dropped child carried is then
    an honest coverage hole the gate holds until a child (`add_child`) carries it."""
    child, bad = _named_child(engine, task, answer)
    if bad:
        return False, bad
    if child.state in (State.DONE, State.ABANDONED, State.CANCELLING):
        return False, f"{child.id} is settled or closing ({child.state.name}) — a settled child stays in the split"
    # …AND A RESHAPE IS NOT A DISSOLUTION: dropping the last active child turns the node into a leaf its own
    # executor then works whole — the split the protocol validates, gone with no record that it went (critic
    # round 19). The replacement comes first; that is the issuer's own move.
    # …counted over the children that STAY: one still closing is active until it settles (§12.6), and leaving
    if [str(k.id) for k in engine.graph.get_active_children(task.id) if k.state != State.CANCELLING] == [str(child.id)]:
        return False, (f"{child.id} is the split's last active child — `add_child` its replacement first, "
                       f"then drop it")
    return _signalled(engine, child.id, Signal.CANCEL, actor, reason=why or f"{task.id}'s split drops it")


def _base_id(task, c: dict) -> str:
    """The id a new child named as `c` is after, before a fresh one is taken (`_child_id`)."""
    return f"{task.id}.{re.sub(r'[^a-z0-9_]+', '_', str(c.get('name') or 'repair').lower())[:40]}"


def _child_id(engine, task, c: dict, leaving: frozenset, taken: set) -> str:
    """The id of a child this act creates under the node: its name's, or a fresh one beside it."""
    cid = _base_id(task, c)
    # A DROPPED CHILD KEEPS ITS ID (Inv-7: the log carries it), so the child replacing it under the same name
    # takes a fresh one — measured live: the replacement of a dropped `container_parser` was refused as "exists";
    # a drop still closing counts too, its CONFIRM_CANCEL may be in flight (critic round 19)
    base, n = cid, 2
    # …and so does a SETTLED one, which no move changes (critic r6: "exists — revise it" and "settled — add one" pointed
    # at each other on a reused name)
    while (_old := engine.graph.get_task(TaskId(cid))) is not None and (_old.state in (State.ABANDONED, State.CANCELLING)
                                                                  or _settled(engine, _old)
                                                                  or str(_old.id) not in _active(engine, task)
                                                                  # …and one THIS act drops: computed before the
                                                                  # drop applies, "root.libc exists" refused the one
                                                                  # reshape that replaced it (GB_c_compiler_tmp5cb096)
                                                                  or str(_old.id) in leaving) or cid in taken:
        cid, n = f"{base}_{n}", n + 1
    return cid


def _in_act(engine, task, ref, ids: dict, standing: set) -> str:
    """The child of `task`'s split a re-admission names: a `standing` one, or one the same act creates (`ids`) — by its
    name as given or as its id would read — else as `_child_ref` reads it.
    `D1` for `root.D1` was "not an active child" and closed a root (G9, 2026-10-15); `root.D3_Parser` for
    `root.d3_parser` refused a reshape on the case of one letter (GB_sql_database_tmx1h7240); and a reshape adding
    `root.build_and_dispatcher` and mapping it in the same act was refused four times running, `map` reading only the
    children already standing, the plan held at the gate for an hour (AUTO haiku coreutils, GB_coreutils_tn73sy660)."""
    r = str(ref)
    return r if r in standing else (ids.get(r) or ids.get(_base_id(task, {"name": r.removeprefix(f"{task.id}.")}))
                                    or _child_ref(engine, task, r))


def _new_child(engine, task, c: dict, cid: str, ids: dict, leaving: frozenset) -> tuple[dict | None, str]:
    """One child `cid` for a re-admission of `task`'s split, as `decompose` takes it: its criteria, its declared Dep
    edges onto the siblings it `reads`, the node's criteria it `covers`. (None, why) refused. `reads` names a standing child,
    or what `ids` resolves — a child the same act creates, by its name, and one it drops, to what replaces it."""
    mine = [k.name for k in task.spec.criteria]
    covers = [x for x in (c.get("covers") or []) if x in mine]
    # …each refusal names its own correction: one sentence for both halves sent a model round 44 times on a child that
    # carried its criteria under another key (GB_c_compiler_tnl51c552)
    if not c.get("criteria"):
        return None, "a new child carries criteria: none were given in this child's `criteria`"
    if not covers:
        stray = [x for x in (c.get("covers") or []) if x not in mine]
        return None, (f"a new child names which of {task.id}'s criteria it covers (`covers`), from: {', '.join(mine)}"
                      + (f" — {', '.join(map(str, stray))} is not one of them" if stray else ""))
    if engine.graph.get_task(TaskId(cid)) is not None:
        return None, (f"{cid} exists — to change it, `revise_child` it (which may not remove what it "
                      f"carries); to reshape the split, `drop_child` it and add the child that replaces it")
    # …AND THE SIBLINGS IT READS, as Dep (Ch. 2: a criterion that references another node's result IS a Dep
    # edge). Without this a machine-added child that checks its siblings' work could only BLOCK on them —
    # measured live: two such guards BLOCKed at once, their provisional edges closed a cycle, the plan froze.
    # …ONE THE SAME ACT ADDS INCLUDED: a reshape adding a producer and its reader had no id to name the producer by,
    # and the reader was refused for reading a child that was not there yet
    standing = _active(engine, task) - leaving
    reads = [_in_act(engine, task, r, ids, standing) for r in c.get("reads") or []]
    if bad := [r for r in reads if r not in standing and r not in set(ids.values())]:
        return None, f"`reads` names {', '.join(bad)} — not an active child of {task.id}, nor one this act adds"
    crits, why = _new_criteria(engine, task, c["criteria"])
    if why:
        return None, why
    return {"task_id": cid, "covers": covers,
            "deps": list(c.get("deps") or ()) + [{"from": r, "glue": f"reads {r}'s result"} for r in reads],
            "spec": {
        "name": c.get("name", ""), "description": c.get("description", ""),
        "criteria": crits,
        **({"accepted_risks": c["accepted_risks"]} if c.get("accepted_risks") else {})},
        **{k: c[k] for k in ("deadline", "max_iterations") if c.get(k)}}, ""


def _new_criteria(engine, task, criteria: list) -> tuple[list, str]:
    """A new child's criteria as `decompose` takes them, or ([], why not)."""
    crits, why = _carry(task, criteria, _split_of(engine, task))
    return ([] if why else [with_named_files(_with_corpora(x, _corpora(engine, task)), _files_of(engine, task))
                            for x in crits]), why


def _standing_copy(engine, task, criteria, beside, covers, reads=()) -> Optional[str]:
    """The standing live child of `task`'s split, other than `beside`, that is what this move writes — its criteria,
    coverage and producers: a move repeated after its first write stood finds there what it made, and makes no second."""
    want = {(c.get("name"), c.get("description", ""), _checks_of(c)) for c in criteria}
    return next((str(k.id) for k in engine.graph.get_active_children(task.id) if want and str(k.id) != str(beside)
                 and k.state != State.CANCELLING and not _settled(engine, k)
                 and {(c.name, c.description, c.check) for c in k.spec.criteria} == want
                 and {m.criterion_name for m in task.criterion_mappings if m.child_id == k.id} == set(covers)
                 and {str(e.from_id) for e in engine.graph.declared_edges(k.id)} == set(reads)), None)


def _split_of(engine, task) -> list:
    """The children of the node's split — whose probes an answer may `carry` by id, as the node's own."""
    return list(engine.graph.get_children(task.id))


def _observation(p) -> tuple:
    """What running a pinned probe observes, as a check reads its output — one key for every copy of one probe."""
    cmd, _, inputs, _ = same_probe(p)
    return cmd, as_read(p.expect), inputs, bool(p.exact)   # who decides the output is part of the probe carried


def _carry(task, criteria: list, split=()) -> tuple[list, str]:
    """The answer's criteria with each probe that names one of `task`'s own pinned probes by id (`carry`) replaced by
    that probe EXACTLY — command, expect, its inputs with their content — copied by the system. The plan gate asks a
    child to carry the parent's very probe (its inputs read by content), and the issuer, shown inputs by name and
    count only, could not write it: a same-named file another child already pinned made the content ambiguous
    (own-plan row 3: 5–8 of 18 root criteria open on it). ([], why) when an id names no probe of `task`.
    …or of a child of its split (`split`): the issuer wrote those too, and a reshape moving `root.head`'s probes onto
    the child replacing it by their ids was refused as "not a probe of root" (GB_coreutils_tnqh4a016)."""
    pinned = {probe_id(c.name, p): p for k in (task, *split) for c in k.spec.criteria for p in (c.check or ())}
    own = {k: p.to_dict() for k, p in pinned.items()}

    def found(ref: str) -> dict | None:
        """The probe `ref` names: by its id, or — the id's identity being its command's hash — by that hash alone where
        every probe carrying it is one observation. A haiku issuer wrote the hash bare (`#6e78ee3b`) or under a sibling
        criterion's name the same command is pinned under (its prose and line breaks apart), and was refused 7 times in
        62 min, the plan held at admission (GB_coreutils_tnq9d1176)."""
        if ref in own:
            return own[ref]
        h = re.search(r"([0-9a-f]{8})\s*$", ref)
        hits = [k for k in pinned if h and k.endswith("#" + h.group(1))]
        return own[hits[0]] if hits and len({_observation(pinned[k]) for k in hits}) == 1 else None

    out = []
    for c in criteria or ():
        if not isinstance(c, dict):
            out.append(c)
            continue
        carried = [str(p["carry"]) for p in c.get("check") or () if isinstance(p, dict) and p.get("carry")]
        if bad := [r for r in carried if found(r) is None]:
            return [], (f"`carry` names {', '.join(bad)} — not one pinned probe of {task.id} or of its split; they are: "
                        + ", ".join(sorted(own)))
        out.append({**c, "check": [dict(found(str(p["carry"]))) if isinstance(p, dict) and p.get("carry") else p
                                   for p in c.get("check") or ()]})
    return out, ""


def _corpora(engine, task) -> dict:
    """{(criterion, command): its files} of every probe this node or a child of its split pinned over a corpus — the
    issuer side's own; a child carrying one of the node's own criteria re-writes its probe (critic r5) — and
    {(None, command): …} where every such pin of the command reads one corpus."""
    pins = [(c.name, probe_key(p.command), p.to_dict()["inputs"])
            for k in [task, *engine.graph.get_children(task.id)] for c in k.spec.criteria for p in (c.check or ())
            if p.inputs]
    by_cmd, by_file = {}, {}
    for name, cmd, files in pins:
        by_cmd.setdefault(cmd, []).append(files)
        for path, body in files.items():
            by_file.setdefault((None, None, path), set()).add(body)
            by_file.setdefault((name, None, path), set()).add(body)
    # …and {(None, None, file): body} where the split pins that file with one content: a new probe naming a sibling's
    # file under `{inputs}` without repeating its pin was 48 of 50 refused probes in one row (GB_c_compiler_tnl51c552)
    return {**{k: next(iter(b)) for k, b in by_file.items() if len(b) == 1},
            **{(None, cmd): fs[0] for cmd, fs in by_cmd.items() if all(f == fs[0] for f in fs)},
            **{(name, cmd): files for name, cmd, files in pins}}


def _files_of(engine, task) -> dict:
    """{(criterion, file): body} every probe of this node and of a child of its split pins with content."""
    return pinned_files(c for k in [task, *engine.graph.get_children(task.id)] for c in k.spec.criteria)


def _with_corpora(criterion, corpora: dict):
    """The criterion with each probe that reads `{inputs}` and pins none carrying the corpus its split pinned under that
    criterion and command — or under that command alone, where it reads one corpus throughout. A repair re-writes a
    probe; the files it reads it cannot re-write, and the child was refused for a probe "that reads {inputs} and pins
    nothing there" — six repairs in a row, the root closed by count (AUTO haiku coreutils, 2026-10-12, two rows)."""
    if not isinstance(criterion, dict) or not criterion.get("check"):
        return criterion

    def carried(p) -> dict:
        """The probe with the corpus its split pinned under this criterion and command, where it reads one and has none."""
        cmd = probe_key(p.get("command")) if isinstance(p, dict) else ""
        files = corpora.get((criterion.get("name"), cmd), corpora.get((None, cmd)))
        if not files and INPUTS_TOKEN in cmd:
            # every file the command names under `{inputs}`, each pinned in the split with one content — under this
            # criterion first, else under any; and only where `{inputs}` is never read as a directory (a glob, `ls`), or
            # the probe would decide over a subset the system picked (critic)
            refs = re.findall(re.escape(INPUTS_TOKEN) + r"/([\w.-]+(?:/[\w.-]+)*)(?![\w*?$/])", cmd)
            got = {n: corpora.get((criterion.get("name"), None, n), corpora.get((None, None, n))) for n in refs}
            files = got if refs and len(refs) == cmd.count(INPUTS_TOKEN) and None not in got.values() else None
        return {**p, "inputs": files} if INPUTS_TOKEN in cmd and not p.get("inputs") and files else p
    return {**criterion, "check": [carried(p) for p in criterion["check"]]}


def _active(engine, task) -> set:
    return {str(k.id) for k in engine.graph.get_active_children(task.id)}


def _child_ref(engine, task, ref) -> str:
    """The id of `task`'s child an answer names — as stored, or as the issuer named it when it added it (the id is the
    name under the parent, `_base_id`). Named back without the prefix, the issuer's own new child was "not a child of
    root" twice and the root closed by count (AUTO haiku sql_database, GB_sql_database_tmwsep280, 2026-10-15)."""
    # …a LIVE one first: dropped and re-added under one name, the child is `<name>_2`, and the bare name found the dead
    # one (a critic, 2026-10-15)
    ref = str(ref or "")
    if (k := engine.graph.get_task(TaskId(ref))) is not None and str(k.parent_id) == str(task.id):
        return ref                                   # an id as stored names that child, whatever its state
    forms = (f"{task.id}.{ref}", _base_id(task, {"name": ref}))
    live = [str(k.id) for k in engine.graph.get_active_children(task.id) if k.state != State.CANCELLING]
    for cid in forms:
        if hits := [k for k in live if re.fullmatch(rf"{re.escape(cid)}(_\d+)?", k)]:
            return cid if cid in hits else max(hits, key=lambda k: (len(k), k))
    for cid in forms:
        if (k := engine.graph.get_task(TaskId(cid))) is not None and str(k.parent_id) == str(task.id):
            return cid
    return ref


def _named_child(engine, task, answer) -> tuple:
    """(the child of `task` the answer's `child_id` names, '') — or (None, why it names none)."""
    child = engine.graph.get_task(TaskId(_child_ref(engine, task, answer.get("child_id"))))
    if child is None or str(child.parent_id) != str(task.id):
        return None, f"`{answer.get('child_id')}` is not a child of {task.id}"
    return child, ""


def _add_child(engine, task, actor, answer, why, verbs):
    return _readmit(engine, task, {"children": [answer.get("child") or {}]}, verbs)


def _reshape(engine, task, actor, answer, why, verbs):
    """THE SPLIT CHANGED IN ONE ACT (§11.5: the split, its children and its register change only by a re-admission,
    the battery over the split as it will then stand). The single moves are each a partial re-admission: with two
    holes at once — a revision adding criterion `h` while the register names `h` — `add_child` was refused for the
    register hole it left and `drop_risk` for the coverage hole, though one act lifting both was the decomposer's
    own (sync map, C9-MOVES). Here: `children` added (each as `add_child` takes one), `drop` children leaving the
    split, `items` register entries that name this node's criteria taken out, `unmap` standing pairs taken out (a
    settled part's check leaving its whole, the re-cut a contested split asks, §8.7 (iii)) — admitted whole or not at
    all."""
    decomposer = str(task.assignee)
    if held_by_a_holder(engine, decomposer):
        return False, f"reshaping {task.id}'s split is its decomposer's move ({decomposer}), not the system's"
    return _readmit(engine, task, answer, verbs)


def _redecompose(engine, task, actor, answer, why, verbs):
    """ESCALATED refutes the forecast the node was issued with (§12.15 Φ3), and its issuer — the decomposer of the split
    it is a part of — may answer by re-making that split (§4.5: re-decomposition at the attributed level): one
    re-admission dropping it with the children that replace it, the battery over the split as it will stand. His own
    act on his own split; nobody is ordered to split another's node."""
    parent = engine.graph.get_task(task.parent_id) if task.parent_id else None
    if parent is None:
        return False, f"{task.id} is a root: no split stands above it — `reassign` or `cancel`"
    # ITS CONSUMERS NEED A PRODUCER NAMED: left on the dropped node they starve; which new child makes what they read
    # is the decomposer's judgement, so it is asked for, never guessed from the order of the children
    readers = [str(k.id) for k in engine.graph.get_active_children(parent.id) if k.id != task.id
               and k.state not in (State.DONE, State.ABANDONED, State.CANCELLING)
               and str(task.id) in map(str, producers_of(k.spec, engine.graph.declared_edges(k.id)))]
    named = {str(_child_ref(engine, parent, r)) for c in answer.get("children") or () for r in c.get("replaces") or ()}
    if readers and str(task.id) not in named:
        return False, (f"{', '.join(readers)} read {task.id}'s work: name in `replaces` the new child that makes "
                       f"what they read, so they are handed to it in the same act")
    return _reshape(engine, parent, actor, {**answer, "drop": [str(task.id), *(answer.get("drop") or ())]}, why, verbs)


def _readmit(engine, task, answer, verbs: "Verbs | None" = None) -> tuple[bool, str]:
    """The one re-admission behind `reshape`, `add_child` and `drop_child`. A child it drops and replaces — the new
    child named as it was, or naming it in `replaces` — is handed to `decompose` as that child's `replaces`, the one
    mechanism both doors share: its consumers and work go to the replacement there."""
    drop, named = [_child_ref(engine, task, d) for d in answer.get("drop") or []], answer.get("children") or []
    leaving, cids = frozenset(drop), []
    for c in named:
        cids.append(_child_id(engine, task, c, leaving, set(cids)))
    replaced = {str(d): cid for c, cid in zip(named, cids)
                for d in [*(_child_ref(engine, task, r) for r in c.get("replaces") or ()), _base_id(task, c)]
                if str(d) in leaving}
    ids = {**{str(c["name"]): cid for c, cid in zip(named, cids) if c.get("name")}, **{c: c for c in cids}, **replaced}
    kids = []
    for c, cid in zip(named, cids):
        kid, bad = _new_child(engine, task, c, cid, ids, leaving)
        if bad:
            return False, bad
        kids.append({**kid, "replaces": [d for d, x in replaced.items() if x == cid]})
    register, asked = register_of(task), [str(i) for i in (answer.get("items") or [])]
    if bad := [i for i in asked if i not in set(risks_naming_own_criteria(task))]:
        return False, f"`items` names {', '.join(bad)} — only register entries naming this node's criteria go"
    kept = [n for n in register.items if n.item not in set(asked)]
    mine, live = {c.name for c in task.spec.criteria}, _active(engine, task) - leaving
    remap = {_in_act(engine, task, k, ids, live): [c for c in v or () if c in mine]
             for k, v in (answer.get("map") or {}).items()}
    if bad := [k for k in remap if k not in live | set(cids)]:
        return False, f"`map` names {', '.join(bad)} — not a child standing in {task.id}'s split, nor one this act adds"
    unmap = [{"criterion_name": str(u.get("criterion_name")), "child_id": _child_ref(engine, task, u.get("child_id"))}
             for u in answer.get("unmap") or () if isinstance(u, dict)]
    if not (kids or drop or asked or any(remap.values()) or unmap):
        return False, ("a reshape adds `children`, `drop`s children, takes register `items` out, `map`s standing "
                       "children to this node's criteria or `unmap`s standing pairs — it named none")
    # …AND IS NOT A DISSOLUTION, as `drop_child` is not (critic round 19): dropping every child that stays, with none
    # in their place, turns the node into a leaf with its split gone and its register vacuous (critic r13)
    if drop and not kids and not {str(k.id) for k in engine.graph.get_active_children(task.id)
                                  if k.state != State.CANCELLING} - set(drop):
        return False, (f"this drops every child of {task.id}'s split and adds none — name in `children` the ones "
                       f"that replace them, in the same reshape")
    bad = _decompose_errors(engine, task, kids, verbs, drops=drop, unmap=unmap or None,
                            mappings=[{"criterion_name": c, "child_id": k} for k, cs in remap.items() for c in cs],
                            **({"accepted_risks": [n.to_dict() for n in kept],
                                "risk_components": list(register.components)} if asked else {}))
    # …said in this issuer's own moves: the refusal names the tool door's verbs, and the whole act here is one reshape
    return (not bad, "; ".join(bad) + (" — as this node's issuer: everything the split needs in ONE `reshape` "
                                       "(`children`, `drop`, `items`, `map`, `unmap`)" if bad else ""))


def _cycle_in_hand(engine, task) -> Optional[dict]:
    """A refuted order (§15.5) is re-decomposed by its split's decomposer, and the system makes no cut of its own: its
    merge of the cycle into one child folded a whole compiler into one node no executor built (GL_cc_light1). Only
    the wait is the system's. A MEMBER'S DELIVERY AWAITING ITS VERDICT IS WORK IN HAND (§12.16 (ii)): dropped now, it
    would be voided unread; the question waits for the verdict — uncounted, backed off — and is asked after it."""
    if held_by_a_holder(engine, str(task.assignee)) or not engine.dep_order_refuted(task.id):
        return None
    if busy := sorted(m for g in engine.dep_order_cycle_children(task.id) for m in g
                      if engine.graph.get_state(TaskId(m)) == State.VALIDATING):
        return {"status": "waiting", "why": f"{', '.join(busy)} delivered and await a verdict; the re-cut follows it"}
    return None


def _promote(engine, task, actor, answer, why, verbs):
    """§11.3: a blocker that is a producible in-scope artifact is promoted into a node — mandatory, and owed by the
    blocked task's issuer, "by changing the split he holds": a producer beside the blocked node, carrying the same
    criteria of the parent, and the Dep that makes the blocked node wait for it (its re-author re-offers it). The
    machine issuer could only resolve, re-issue or close (sync audit, A-F8). At a root the canon fixes no owner — a
    second goal or the root's own split, a freedom (§15.2) — so it is not this move's. Its refusal names what is built:
    a second goal joined by Dep is not (one root per project, no Dep across projects — `second_root_refusal`)."""
    parent = engine.graph.get_task(task.parent_id) if task.parent_id else None
    if parent is None:
        return False, (f"{task.id} is a root: where its prerequisite goes is the goal's issuer's (§15.2) — a child of "
                       f"its own split (`decompose(parent_id={task.id}, children=<children>)`, or `create_task(task_id=<task_id>, parent_id={task.id}, spec=<spec>, covers=<covers>)` once "
                       f"a split stands), or a goal of its own in another project, which no Dep joins to this one; "
                       f"resolve_block, reassign or cancel")
    covers = [m.criterion_name for m in parent.criterion_mappings if str(m.child_id) == str(task.id)]
    before = {str(k.id) for k in engine.graph.get_active_children(parent.id)}
    # DUE BEFORE THE NODE IT UNBLOCKS (§2.7): the Dep is written after the producer exists, so the one writer of ordered
    # deadlines is told of its consumer now — born with the parent's default, the producer came due after it (critic r2, F3)
    blocked = task.deadline if task.deadline and task.deadline > project_now(engine.graph) else None
    made_by = Schedule(engine.graph, parent, {"(promoted)": (None, (), None),
                                              str(task.id): (blocked, ("(promoted)",), None)}).defaults()["(promoted)"]
    if made_by is None and parent.deadline and parent.deadline <= project_now(engine.graph):
        made_by = project_now(engine.graph) + timedelta(hours=24)   # past the parent's deadline the issuer types one (§12.16)
    # …its producer read under either name the move gives it: the schema's "promote: {name, description, criteria}" sat
    # in `child`'s description, the model wrote it under `promote`, and 44 refusals said the child carried no criteria
    # while it carried two (GB_c_compiler_tnl51c552, 2026-10-28)
    made_of = {**(answer["promote"] if isinstance(answer.get("promote"), dict) else {}),
               **{k: v for k, v in (answer.get("child") or {}).items() if v}}
    if not [c for c in covers if c in {k.name for k in parent.spec.criteria}]:
        # …and a producer of nothing the split states is no promotion: whatever `covers` the move sends is not read, so
        # "name the criteria it covers" could not be lifted (critic, §12.16 (ii))
        return False, (f"{task.id} carries none of {parent.id}'s criteria (no mapping names it), so a producer beside "
                       f"it would carry nothing of the split: resolve_block, reassign or cancel")
    short = str(task.id).removeprefix(f"{parent.id}.")
    if ring := [f for f in seam_findings(engine, parent.id) if f.kind == RUNS and f.part == short]:
        # …WHAT IT WAITS FOR IS A SIBLING'S CODE ITS OWN CHECKS RUN: a producer promoted beside it makes again what that
        # sibling writes and orders nothing — a tester's regex run went promote → BLOCK → cancel around the parser's
        # pins importing the api part's package, which waited on the parser (2026-11-13)
        return False, (f"{ring[0]}. Promoting a producer would make again what that part writes and break no order — "
                       f"answer with that remedy (`reassign` with {short}'s checks re-pinned over its own code, or the "
                       f"seam), not `promote`")
    stood = _standing_copy(engine, parent, _new_criteria(engine, parent, made_of["criteria"])[0] if made_of.get("criteria")
                           else (), task.id, covers)
    ok, bad = (True, "") if stood else _add_child(engine, parent, actor, {"child": {
        **made_of, "covers": covers, "reads": [],
        **({"deadline": made_by} if made_by else {})}}, why, verbs)     # a datetime on the project's clock, not a typed date
    if not ok:
        # …and where the producer already stands in the split — two parts that need each other — `promote` is not the
        # move, and a refusal naming only the missing criteria sent the issuer back to it twice (GB_c_compiler_tnqqhf184)
        return False, bad + ("" if made_of.get("criteria") else
                             f"; if what {task.id} waits for is a sibling already in {parent.id}'s split, nothing new is "
                             f"promoted: two parts that need each other are reshaped by {parent.id}'s issuer (merged, or "
                             f"split along an interface each can build against) — answer the BLOCK with resolve_block, "
                             f"or report it")
    return _promoted(engine, task.id, [stood] if stood else [str(k.id) for k in engine.graph.get_active_children(parent.id)
                                                            if str(k.id) not in before], why)


def _promoted(engine, blocked: TaskId, made: list, why: str) -> tuple[bool, str]:
    """`promote` once its producer (`made`, the parts new in the split) stands, however the split landed — by the move,
    or as its draft's answers repaired it (`land_the_machines_move`): the Dep making the blocked node wait for it, and
    its BLOCK answered by a re-ASSIGN under the contract it has (§11.3) — the edge is no part of the contract."""
    if not made:
        return False, f"no producer of what {blocked} waits for stands in the split as it landed"
    with amid(stands=[f"{made[0]}, issued"], left=[f"the answer to {blocked}'s BLOCK"]):
        engine.add_dependency(TaskId(made[0]), blocked, glue=f"{blocked} was blocked on what {made[0]} produces: {why}")
    if engine.graph.get_state(blocked) == State.BLOCKED:      # …unless the edge's deadline already re-issued it
        with amid(stands=[f"{made[0]}, issued", f"the declared edge {made[0]} → {blocked}"]):
            engine.revise(blocked, engine.graph.get_task(blocked).spec, AgentId(engine.graph.issuer_of(blocked)))
    return True, ""


#: what a move does once the split it changed stands, where that split landed as its draft's answers repaired it
#: (`land_the_machines_move`): (engine, node, the parts new in the split, the move's justification) → (done, why)
TAILS = {"promote": _promoted}


def _add_criterion(engine, task, actor, answer, why, verbs, where=None):
    """An obligation of the node's goal that no criterion decides (FM-1.f) is closed by ADDING the
    criterion — an act of the node's ISSUER on its contract, append-only: nothing standing changes."""
    issuer = str(engine.graph.issuer_of(task.id))
    if held_by_a_holder(engine, issuer):
        return False, (f"adding to {task.id}'s contract is its issuer's move ({issuer}), not the system's — a requirement "
                       f"its criteria do not write (FM-1.f, §9.4) is reported to him: `challenge`")
    if not answer.get("criteria"):
        return False, "name the criterion to add (`criteria`), with its pinned check"
    carried, bad = _carry(task, answer["criteria"], _split_of(engine, task))
    if bad:
        return False, bad
    new = [c for c in carried if c.get("name") not in {k.name for k in task.spec.criteria}]
    if not new:
        return False, "every criterion named already stands; adding means a NEW name"
    # …AND A NEW NAME OVER CHECKS ALREADY PINNED DECIDES NOTHING NEW: the obligation stayed undecided, the root grew from
    # 5 to 40 criteria, ten of them one obligation over the same probes, each a fresh coverage hole (GB_coreutils_tnq9d1176)
    standing = {_observation(p) for k in task.spec.criteria for p in (k.check or ())}
    if (checks := [p for c in new for p in _checks_of(c)]) and all(_observation(p) in standing for p in checks):
        return False, (f"every check of {', '.join(c.get('name', '') for c in new)} is already pinned on {task.id} — "
                       f"the same checks decide nothing new; what the open finding says is still admitted is what a "
                       f"NEW check must probe")
    spec = dataclasses.replace(task.spec, criteria=task.spec.criteria + tuple(
        Criteria(c.get("name", ""), c.get("description", ""), check=_checks_of(c)) for c in new))
    if _asks_what_is_his(engine, task, spec):
        return False, _proposed_to_him(engine, task, spec)
    if bad := _turned_off_the_goal(engine, task, spec, actor, answer, verbs, where):
        return False, bad
    spec, bad = _witnessed(engine, task.id, spec, verbs)
    if bad:
        return False, bad
    # an obligation of the goal no criterion decided is the contract's own defect, unless the issuer says the goal grew
    engine.revise(task.id, spec, AgentId(issuer), reason=_cause(
        answer, RevisionReason.SPEC_DEFECT, RevisionReason.SCOPE_EXPANSION, default=RevisionReason.SPEC_DEFECT))
    return True, ""


def _drop_risk(engine, task, actor, answer, why, verbs):
    """Take out of the split's ACCEPTED_RISKS an entry that names one of this node's own criteria — the one
    plan move that reaches the node's OWN register, and all it may do there.

    CHECK-4 reports such an entry; one that says the criterion fails or cannot pass covers nothing (§9.2) and is
    the plan checker's finding. The plan moves act on children and on criteria, so the machine once answered
    `revise_child` eighteen times over such an entry on the root's register (AUTO json_parser, 2026-09-27). Removing is all it
    may do: an added entry reads as licensed under-coverage to the plan checker, and at an AUTO root that
    would narrow the user's goal where `add_criterion` is the only way to change it; and the rest of the
    register, which the machine did not write, stays as it is. The register is never left empty
    (CHECK-4: every split ignores something)."""
    decomposer = str(task.assignee)      # the register is the split's, its decomposer's (§9.2), not the packet's
    if held_by_a_holder(engine, decomposer):
        return False, f"changing {task.id}'s register is its decomposer's move ({decomposer}), not the system's"
    flagged = set(risks_naming_own_criteria(task))
    asked = [str(i) for i in (answer.get("items") or [])]
    if not asked or not set(asked) <= flagged:
        return False, ("name in `items` the register entries CHECK-4 flags — those that name one of this node's "
                       "criteria: " + ("; ".join(f"«{i}»" for i in sorted(flagged)) or "none is flagged"))
    register = register_of(task)
    kept = [n for n in register.items if n.item not in set(asked)]
    if not kept:
        return False, ("dropping them would empty the register, and a split's register is never empty "
                       "(CHECK-4); what this node's split ignores is its decomposer's to say")
    try:
        engine.admit_register(task.id, Register(tuple(kept), register.components), AgentId(decomposer))
    except ValueError as e:
        return False, str(e)
    return True, ""


def _names_a_check(engine, task, why) -> bool:
    """Does `why` name a pinned check of this node or of a child of its split?"""
    return bool(_checks_named(engine, task, why))


def _checks_named(engine, task, why, pool=None) -> list[str]:
    """The criteria of this node or of a child of its split — of `pool`'s (node, criterion) where given — whose pinned
    check `why` names: by the check's id, or by the criterion's own name as a word."""
    said = str(why or "")
    return sorted({c.name for n in [task, *engine.graph.get_active_children(task.id)] for c in n.spec.criteria
                   if (pool is None or (str(n.id), c.name) in pool) and c.check
                   and (any(probe_id(c.name, p) in said for p in c.check)
                        or re.search(rf"(?<![\w.#-]){re.escape(c.name)}(?![\w#-])", said))})


def _dispute(engine, task, actor, answer, why, verbs):
    """A finding answered with its reason."""
    key = str(answer.get("criterion") or "")
    rec = engine.drafts_review(task.id) or engine.get_critique(task.id) or {}
    # …the key as the issuer typed it, read loosely: a console mangles it, spaces around the colon included — resolved
    # as the door resolves it (exact, else the one near-match), so every reading below is of the finding the door will
    # answer: read off the key as typed, a near-match part key read as the goal's (critic over c45eec1d). A part's own
    # gap is its decomposer's, answered as any finding of his split
    held = [undecided_key(g) for g in rec.get("undecided_obligations") or ()]
    near = [k for k in held if loose_finding_key(k) == loose_finding_key(key)]
    meant = key if key in held or len(near) != 1 else near[0]
    parts = {undecided_key(g) for g in rec.get("undecided_obligations") or () if g.get("part")}
    undecided = loose_finding_key(key).replace(" ", "").startswith(UNDECIDED.replace(" ", "")) and meant not in parts
    if is_auto_root(engine.graph, task) and undecided:
        return False, ("under AUTO an obligation of the user's goal that no criterion decides is closed by "
                       "ADDING the criterion (`add_criterion`) — the user's goal is not argued away")
    # …and below the root it stands on a check: a reason naming none was read as a discharge, an unprobed requirement
    # closing on a model's word (critic over the residue's move)
    if undecided and not _names_a_check(engine, task, why):
        return False, ("an obligation no criterion decides is disputed by naming the pinned check that decides it, by "
                       "its id (shown after `decided by`); with none, `add_criterion` with one")
    # the engine resolves the key — one rule for every caller: exact, else one unambiguous near-match; a finding
    # already disputed is refused there and backs off like any answer that moved nothing
    # …an undecided obligation, a part's too, is answered as a claim of the checks it names, which the next review's
    # witness hears (`Engine._answer_of`): never a discharge on the machine's word — of the checks its witness runs alone
    # (`review.finding_pool`, the pool the door refuses by): the reason's words name the criteria of every node of the
    # split, and one outside the pool held the whole claim refused
    obligation = loose_finding_key(key).replace(" ", "").startswith(UNDECIDED.replace(" ", ""))
    named = obligation and _checks_named(engine, task, why, finding_pool(rec, meant, review_read(engine.graph, task))[1])
    if obligation and not named:
        return False, ("an obligation no criterion decides is answered by naming the pinned check that decides it, by "
                       "its id — its falsifiers are then run through it —; with none, `add_criterion` with one")
    try:
        # …a claim rests on the checks it names, which say what decides it: the door takes no rests_on beside them
        out = engine.dispute_review_finding(task.id, key, why, AgentId(actor),
                                            None if obligation else answer.get("rests_on"),
                                            *(("decided_by", named) if obligation else ()))
    except ValueError as e:
        return False, str(e)
    if out.get("claimed") and verbs is not None:     # …a claim is heard by the review: its witness answers this turn
        verbs.review(engine, str(task.id))
    return True, ""


def _challenge(engine, task, actor, answer, why, verbs):
    """The decomposer's report of a defect sourced in the packet — the node's criteria jointly unsatisfiable, one no
    procedure decides — which only the packet's issuer can repair, since only he revises it: a CHALLENGE to him
    (§11.5, §9.7, §12.10). Made as the node's executor, the decomposer; a split move cannot carry it."""
    fields = [str(f) for f in answer.get("items") or () if str(f).strip()]
    if not why:
        return False, "a challenge says what in the contract is defective and why (§11.2: it names the fields)"
    return _signalled(engine, task.id, Signal.CHALLENGE, actor,
                      reason=(f"[{', '.join(fields)}] " if fields else "") + why)


def _refine(engine, task, actor, answer, why, verbs):
    # the round is authored as the node's executor, so it maps onto the contract as issued and re-authors none
    # (`held_contract`, Inv-1) — at an AUTO root (the user's criteria) and under a holder issuer alike
    if held_by_a_holder(engine, str(task.assignee)):
        return False, f"the split of {task.id} is its executor's move ({task.assignee}), not the system's"
    if any(k.state != State.OFFERED for k in engine.graph.get_active_children(task.id)):
        return False, "a refine may drop children, and some of this split's are already at work"
    out = verbs.refine(engine, str(task.id))
    # …and a round the account's limit refused authored nothing: read as "no split can be built", one probe of a limit
    # window lapsed contact's refutation and handed a node that had failed four rounds its single session back (critic)
    if (_stopped := what_stopped(out.get("stats"))):
        raise Unavailable(f"{_stopped}: the refine round was refused", limit=True)
    if out.get("undecided"):
        raise Undecided(str(out["why"]), bool(out["sent"]), task.id)
    return not out.get("error"), str(out.get("error") or "")


def ask_of(engine, task, question: str) -> str:
    """The question as THIS node poses it: a park says what it is (`execution_park_said`, else how its rounds
    ended)."""
    if question == "parked" and task is not None and (said := engine.parking.execution_park_said(task)):
        return f"{said}. Decide what happens to the node."
    if question == "parked" and task is not None and (note := engine.parking.execution_park_note(task)):
        return f"the executor's rounds on this node ended without any signal: {note}. Decide what happens to the node."
    if question == "escalation" and task is not None and task.state == State.VALIDATING:
        return ("the node is VALIDATING — its executor delivered, and the validation of that delivery ended with no verdict. "
                "Only you decide what comes next: `reassign`, under a contract that can be decided.")
    return QUESTIONS[question]["ask"]


def moves_for(engine, task, question: str) -> tuple:
    """The moves this question admits on THIS node: `drop_dependency` only where a child waits on a cancelled
    producer — offered on a dependency-order refutation it could never land, and an AUTO issuer spent four answers on
    it while the one move that could (a re-decomposition, §15.5) went unasked (GB_c_compiler_tmp5cb096).

    No `cancel` at an AUTO root, nor on a part of the plan the user handed in: CANCEL is the refusal of the task (§11.2),
    and both are the user's — the system moving for them continues it by a re-ASSIGN, and silence closes it by its bound
    (§12.5). A machine issuer cancelled one "all 22 criteria pass" over the standing FAIL that escalated it
    (GB_sql_database_tncfrm404). `block` where the issuer's own node admits it: what he cannot answer goes up. A
    split's holder BLOCKs on the node itself, which he executes. A block that carries an undecided delivery up is answered
    by no machine (`Engine.undecided_below`)."""
    moves = QUESTIONS[question]["moves"]
    if question in ("external", "escalation") and task is not None and engine.undecided_below(task.id):
        moves = ("block",)
    if question == "parked" and task is not None and engine.parking.execution_park_reason(task):
        # …a session in its place, by any move, is ended again (`execution_park_said`); none where only the user lifts it
        moves = ("cancel", "block")
    if "drop_dependency" in moves and task is not None and not any(
            _cancelled_producers(engine, k) for k in engine.graph.get_active_children(task.id)):
        moves = tuple(m for m in moves if m != "drop_dependency")
    if "split_off" in moves and not (task is not None and _named_by_blocks(engine, task.id)):
        moves = tuple(m for m in moves if m != "split_off")
    if "cancel" in moves and (users_criteria(engine.graph, task) or _offer_lapsed(engine, task)):
        moves = tuple(m for m in moves if m != "cancel")
    if question == "escalation" and _unjudged(engine, task):
        moves = tuple(m for m in moves if m not in ("cancel", "redecompose"))
    # …nor `refine` on a plan question at an AUTO root (the user's criteria are mapped by the split it re-cuts), nor
    # twice on one node: each is a multi-minute round, and a machine issuer answered the same question with one after
    # another (instruction audit 2026-11-17, row 9)
    if question == "plan" and "refine" in moves and (is_auto_root(engine.graph, task) or refined(engine, task.id)):
        moves = tuple(m for m in moves if m != "refine")
    if "redecompose" in moves and not task.parent_id:
        moves = tuple(m for m in moves if m != "redecompose")
    # …nor `promote` into, nor a Dep dropped from, nor a re-made split of, a plan the user handed in: each a split the
    # user did not make
    if users_split(engine.graph, task if question in SPLIT_QUESTIONS else
                   engine.graph.get_parent(task.id) if task is not None else None):
        moves = tuple(m for m in moves if m not in ("promote", "drop_dependency", "redecompose", "split_off"))
    up = None if task is None else task if question in SPLIT_QUESTIONS else engine.climbs_to(task.id)
    if "block" in moves and (up is None or up.state not in CAN_BLOCK):
        moves = tuple(m for m in moves if m != "block")
    return moves


def _his_way(task) -> str:
    """The user's act that changes a criterion of his: a part's by a new cut of his plan (`REPLAN`); the goal's own by
    his re-ASSIGN, which a corrected plan does not touch (`_criteria_kept`)."""
    return REPLAN if task.parent_id else (f"`edit_criteria(task_id={task.id}, criteria=<criteria>)`, his re-ASSIGN of the goal, which ends "
                                          f"its block")


def refined(engine, task_id) -> bool:
    """Has a plan question on this node been answered by a `refine` that landed — on its log, as `issuer_turn` says a
    move: refused, it is followed by ` REFUSED`."""
    said = re.compile(rf"{re.escape(str(task_id))}: [^,]+, on plan — refine(?=$|:| — )")
    return any(said.match(str(r.get("message") or "")) for r in engine.pipeline_log(about=f"{task_id}: "))


def _drop_dependency(engine, task, actor, answer, why, verbs):
    """A child consuming a producer that was cancelled waits on something that will never come: its
    issuer drops that Dep (the plan changes; the child then works or is re-planned by the next question)."""
    child, bad = _named_child(engine, task, answer)
    if bad:
        return False, bad
    if not (gone := _cancelled_producers(engine, child)):
        return False, f"{child.id} consumes no cancelled producer"
    for producer in gone:
        engine.remove_dependency(TaskId(producer), child.id)          # …the machine issuer's own act, as its promotion's edge
    return True, ""


def _split_off(engine, task, actor, answer, why, verbs):
    """A child on its split's refuted cycle whose backward waits came from its own checks running its consumers' code
    (measured live, AUTO c_compiler × Haiku 5.5, GB_c_compiler_tobsku412: `root.preproc`, 9 of 11 parts passed, its
    BLOCK naming all 8 of its criteria as needing the parser and codegen; `root.decls`, 6 parts, one criterion needing
    floating point). Its only repair was a reshape that cancelled it: the passed work lost, twice. A Dep edge is a
    criterion's reference (§2.7) — move the criterion and the edge goes with it — so in ONE re-decomposition (§15.5)
    the parent's split is re-admitted with a sibling carrying exactly those criteria, pinned checks and all,
    co-covering what the child covers and reading the child and the consumers its checks run (read by nobody, it
    closes no cycle), and the child is re-authored in place without them (Inv-1, §15.1: its subtree kept), gaining
    the issuer's `criteria` of its own unit where none would remain. A wait closes only where every criterion its
    BLOCK names moved. Nothing leaves the plan; the move is recorded as a spec defect with its justification."""
    child, bad = _named_child(engine, task, answer)
    if bad:
        return False, bad
    if not why:
        return False, "criteria moved out of a child say why: the justification is the record of the move"
    if (cycle := cycle_waits(engine, task, child)) is None:
        return False, f"{child.id} lies on no refuted cycle of {task.id}'s split — nothing to split off"
    if _settled(engine, child):
        return False, f"{child.id} is {child.state.name} and the plan rests on it (§12.14) — it is not revised"
    names = list(dict.fromkeys(str(i) for i in answer.get("items") or ()))
    if not names:
        return False, f"`items` names none of {child.id}'s criteria to move"
    if alien := [n for n in names if n not in {c.name for c in child.spec.criteria}]:
        return False, f"`items` names {', '.join(alien)} — not criteria of {child.id}"
    if not any(str(m.child_id) == str(child.id) for m in task.criterion_mappings):
        return False, f"{child.id} carries none of {task.id}'s criteria: a sibling beside it would cover nothing"
    others, waits = cycle
    if unnamed := [n for n in names if not any(n in ns for ns in waits.values())]:
        named = sorted(set().union(*waits.values()))
        return False, (f"no BLOCK of this cycle into {child.id} names {', '.join(unnamed)}: take it out of `items`"
                       + (f" — its BLOCKs name {', '.join(named)}" if named else
                          " — its BLOCKs name none of its criteria, so only a `reshape` restores the order"))
    # …AND ONE CLOSES ONLY WHEN EVERYTHING IT NAMES MOVED: one named criterion of eight closed every wait while seven
    # still ran the consumers (critic over 9a6db3d)
    if not (gone := {pair for pair, ns in waits.items() if ns and ns <= set(names)}):
        left = sorted(set().union(*waits.values()) - set(names))
        return False, f"every wait of this cycle into {child.id} also names {', '.join(left)}: move those too"
    if engine.dep_order_stands_without(task.id, gone, {str(t.id) for t in engine.graph.subtree(child.id)}):
        return False, (f"with the waits into {child.id} these criteria made closed, its cycle still stands (a declared "
                       f"seam, or a wait that names none of them) — only a re-decomposition restores it: `reshape`")
    spec, bad = _narrowed_and_witnessed(engine, child, names, answer, verbs)
    if bad:
        return False, bad
    if no := engine.refusal_for(child.id, Signal.ASSIGN, AgentId(actor), spec=spec):
        return False, f"{child.id}'s revision would be refused, so nothing of this move was made: {no.why}"
    reads = [str(child.id), *sorted(m for m, s in others.items() if any(p in s for p, _ in gone))]
    made, bad = _made_beside(engine, task, child, _sibling(engine, task, child, names, reads, answer, why), verbs)
    if bad:
        return False, bad
    with amid(stands=[f"{made}, issued"],
              left=[f"what comes after it of {child.id}'s new version and the waits it closes"]):
        engine.revise(child.id, spec, AgentId(actor), reason=RevisionReason.SPEC_DEFECT)
        for p, c in sorted(gone):
            engine.remove_dependency(TaskId(p), TaskId(c))
    engine.emit_info("issuer", f"{child.id}: {', '.join(names)} moved to {made}, which runs after "
                               f"{', '.join(reads)}; its waits on {', '.join(sorted({p for p, _ in gone}))} closed — {why}")
    return True, ""


def _narrowed_and_witnessed(engine, child, names, answer, verbs):
    """(`child`'s contract without the criteria `names` (`_narrowed`), its new checks shown they can fail
    (`_witnessed`); why it was refused)."""
    spec, bad = _narrowed(child, names, answer, _split_of(engine, child))
    return (spec, bad) if bad else _witnessed(engine, child.id, spec, verbs)


def _made_beside(engine, task, child, kid: dict, verbs: "Verbs | None" = None) -> tuple[str, str]:
    """(the sibling `kid` of `child`, the standing one that carries its criteria or made now; why it was refused)."""
    if stood := _standing_copy(engine, task, kid["spec"]["criteria"], child.id, kid["covers"],
                               [d["from"] for d in kid["deps"]]):
        return stood, ""
    bad = _decompose_errors(engine, task, [kid], verbs)
    return kid["task_id"], "; ".join(bad) + " — so nothing of this move was made" if bad else ""


def cycle_waits(engine, task, child) -> Optional[tuple[dict, dict]]:
    """({each other member of the refuted cycle of `task`'s split that `child` lies on: its subtree}, {(producer,
    child): the child's criteria that discovered wait's BLOCK reason names}) — None off every refuted cycle. A
    discovered edge's glue is its BLOCK's reason, and it names the criteria that could not pass (live: `macros-and-
    conditionals, conditional-selection-and-undef, …`); a name is matched whole, hyphens included, so `macros` is not
    read inside `macros-and-conditionals`."""
    if not (group := next((set(g) for g in engine.dep_order_cycle_children(task.id) if str(child.id) in g), None)):
        return None
    others = {m: {str(t.id) for t in engine.graph.subtree(TaskId(m))} for m in group - {str(child.id)}}
    declared = {(str(e.from_id), str(e.to_id)) for e in engine.graph.declared_edges(child.id)}
    own = {c.name for c in child.spec.criteria}
    said = lambda text: {n for n in own if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", text or "")}
    # …AS THE CONTRACT IN FORCE'S BLOCKS SAY IT: a repeated BLOCK reopens its record with the FIRST reason as glue, so a
    # later one naming the criteria, or one after a split_off re-authored the child, was read as naming none and only a
    # reshape was left (critic over 01ac2c7). The log keeps no producer per BLOCK: every wait is read as all of them say
    blocks = [a for a in on_current_version(engine.audit_log(child.id)) if a.signal == Signal.BLOCK and not a.rejected]
    if (rec := unread.marks(engine.graph).get(str(child.id))) and rec["move"] == Signal.BLOCK.name:   # …the last not read clean
        blocks.pop()
    now = " ".join(a.reason or "" for a in blocks)
    return others, {(str(e.from_id), str(e.to_id)): said(now if now.strip() else e.glue) for e in engine.graph.dep_edges()
                    if e.discovered and str(e.to_id) == str(child.id)
                    and any(str(e.from_id) in s for s in others.values())
                    and (str(e.from_id), str(e.to_id)) not in declared}


def _narrowed(child, names: list, answer, split=()) -> tuple[Optional[Spec], str]:
    """(the child's contract without `names`, gaining the criteria of its own unit the answer gives, '') or (None, why)."""
    added = [c for c in answer.get("criteria") or () if isinstance(c, dict)]
    if clash := [str(c.get("name")) for c in added if c.get("name") in {k.name for k in child.spec.criteria}]:
        return None, f"`criteria` adds {', '.join(clash)} — already {child.id}'s: name only what it gains"
    fresh, bad = _carry(child, added, split)
    if bad:
        return None, bad
    spec = dataclasses.replace(child.spec, criteria=tuple(c for c in child.spec.criteria if c.name not in names) + tuple(
        Criteria(c.get("name", ""), c.get("description", ""), check=_checks_of(c)) for c in fresh))
    if empty := criterionless(spec.criteria):
        return None, (f"moving {', '.join(names)} leaves {child.id} {empty} — give it in `criteria` what its own "
                      f"unit is checked by")
    return spec, ""


def _sibling(engine, task, child, names: list, reads: list, answer, why) -> dict:
    """The child `split_off` adds beside `child`, as `decompose` takes it: `names` with their checks as they stand,
    covering what `child` covers, reading `reads`."""
    sib = answer.get("child") if isinstance(answer.get("child"), dict) else {}
    name = str(sib.get("name") or f"{str(child.id).rsplit('.', 1)[-1]}_whole")
    # …A NEW NODE, ALWAYS: `_child_id` hands back a standing child's id (a reshape names one so), and a second split_off
    # under the default name, or one named as another sibling, revised that node in place — its criteria out of the plan
    # (critic over 996b1f0)
    return {"task_id": _child_id(engine, task, {"name": name}, frozenset(),
                                 {str(k.id) for k in engine.graph.get_children(task.id)}),
            "covers": [m.criterion_name for m in task.criterion_mappings if str(m.child_id) == str(child.id)],
            "deps": [{"from": r, "glue": f"its checks, moved out of {child.id}, run {r}'s result"} for r in reads],
            "spec": {"name": name, "description": str(sib.get("description")
                                                      or f"{child.id}'s behaviour as the whole runs it: {why}"),
                     "criteria": [c for c in _tools.task_out(child, engine, plan=False)["criteria"]
                                  if c["name"] in names]}}


def _decompose_errors(engine, task, kids: list, verbs: "Verbs | None" = None, **kw) -> list[str]:
    """One re-admission of `task`'s split (`decompose`), answered by the refusals it met — [] where it was admitted;
    the children's new checks at the bar first (`_barred`), their witnesses written into `kids`."""
    if bad := _barred(engine, task.id, {"subtasks": [
            {"id": k.get("task_id"), "criteria": (k.get("spec") or {}).get("criteria") or []}
            for k in kids if isinstance(k, dict) and isinstance(k.get("spec"), dict)]}, verbs):
        return [bad]
    try:
        out = _tools.decompose(engine, str(task.id), kids, **kw)
    except ValueError as e:
        out = {"error": str(e)}
    return [str(o["error"]) for o in (out if isinstance(out, list) else [out]) if isinstance(o, dict) and o.get("error")]


MOVES = {"cancel": _cancel, "drop_dependency": _drop_dependency, "drop_child": _drop_child,"resolve_block": _resolve_block, "reassign": _reassign, "promote": _promote,
         "add_criterion": _add_criterion, "drop_risk": _drop_risk,
         "revise_child": _revise_child, "split_off": _split_off, "add_child": _add_child, "reshape": _reshape, "redecompose": _redecompose, "dispute": _dispute,
         "refine": _refine, "challenge": _challenge}
#: The moves that install the node's OWN contract — at an AUTO root, the user's goal (`off_the_goal`).
_OWN_CONTRACT = (_reassign, _add_criterion)


def _places(engine, verbs: "Verbs | None", where: "str | None", answer: dict) -> tuple:
    """Where the work a move's derivations may not run stands: the asked node's place, and the child's it re-pins."""
    child = answer.get("child_id")
    return (where,) + ((verbs.place(engine, default_agents(), TaskId(str(child))),)
                       if child and verbs is not None and verbs.place is not None else ())


@_a_turn
def apply_move(engine, task_id: TaskId, question: str, actor: str, answer: dict,
               verbs: "Verbs | None" = None, where: "str | None" = None) -> tuple[bool, str]:
    """Carry out ONE answer, or say why it is refused. Returns (done, why-not); raises `Undecided` where the log does not
    say which. `where` — the node's workspace — is what a
    derivation of an expectation pinned on the user's goal may not run (`off_the_goal`)."""
    move, task = str(answer.get("move") or ""), engine.graph.get_task(task_id)
    if move not in (admissible := moves_for(engine, task, question)) or move not in MOVES:
        return False, f"`{move}` is not a move for this question; admissible: {admissible}"
    fn, why = MOVES[move], str(answer.get("justification") or "").strip()
    token = ISSUERS_WORDS.set(why)
    try:
        with deriving(answer.get("derivations"), lambda: (_places(engine, verbs, where, answer), _execution(engine, verbs))):
            return fn(engine, task, actor, answer, why, verbs, **({"where": where} if fn in _OWN_CONTRACT else {}))
    except Undecided:
        raise
    except Exception as e:                              # noqa: BLE001 — a malformed answer is refused, not raised
        return False, f"the answer could not be carried out ({type(e).__name__}: {e})"
    finally:
        ISSUERS_WORDS.reset(token)


# === Asking ===

def _ask(engine, task_id, question, actor, schema, refusal, verbs, _llm, where=None, focus=""):
    """The issuer's answer, and the ledger of the tools its run used — None where nothing could be run (the agent
    transport, the only one with `run_agent`, keeps the ledger of every run)."""
    # where the project's work runs — a contact run in the node's place, and a zero-tool answer too: it is told the
    # platform it runs on, and the work's is the one it answers about (a plan authored on the host named Windows tools
    # for a Linux project, smoke-exec-1025141852)
    ex = _execution(engine, verbs)
    llm = _llm or (verbs.llm(engine.system_model(), execution=ex) if ex else verbs.llm(engine.system_model()))
    llm.stage_hint = f"{task_id} issuer({actor}) {question}"
    # …WITH THE NODE'S PINNED INPUTS LAID DOWN, as a validator's are: a probe reading `{inputs}` run as written
    # printed "No such file" and then its `ok`, and a rejection "it prints ok" passed the shell rule having checked
    # nothing (critic over session a597fc08). The answer names the directory as `{inputs}` again.
    # …ALL THE VALIDATION LAYS, its parts' too (`validation_procedure`): laid its own alone, an issuer ruling on a
    # settled part's pins found no file and ruled on the text (c_compiler pp-rest, 2026-11-06)
    at_place, text, laid = ex or LocalExecution(), "", {}
    # …the node worked on this host and the turn in the container: its commit is read where it stands, by its id, and what the
    # turn is told of is the container's own base, never a path of this host
    stood, stands_in = where, where_it_runs(engine, None, task_id) if where and ex else at_place
    if where and machine(stands_in) != machine(at_place):
        where = str(at_place.base)
    try:
        with (_contact_place(where, at_place, engine.project_name) if where else contextlib.nullcontext()) as tmp:
            laid = materialize_inputs(engine.validation_procedure(task_id), tmp, at_place.files) if tmp else {}
            packet = (issuer_context(engine, task_id, question, refusal, laid, tmp, at_place, focus)
                      + schema_instruction(schema))
            with (verbs.busy("issuer_turn", engine, task_id) if verbs else contextlib.nullcontext()):
                if where:
                    # …IN A COPY OF THE PLACE, as a validator's run is: the issuer rules on that delivery and must not be
                    # able to change it (§10.3); its answer reads as run in the place — and where places stand apart,
                    # never in the executor's place, its container and its CLI state (`ExecutionPort.apart`)
                    # …ruled on the delivery as DELIVER recorded it, held to it as a validator's copy is — a dispute on
                    # the one the FAIL validated, any other question too: a copy of the live place carried what the
                    # executor holds now, not what it handed in (critic over the validated tree)
                    # …BY ITS ID, never the live tree: with nothing delivered, the place's commit as it stands —
                    # a place of the system's committed whole — kept and logged
                    held = engine.delivered(task_id) or standing(engine, task_id, stood, stands_in)
                    # …built as its validator built it; a build that failed is no reason to withhold the ruling on the FAIL
                    # it made: the copy comes unbuilt, with the build's output (a dispute refused for it waited forever)
                    built: list = []
                    with snapshot(lambda: store.held(engine, at_place, held[1], (str(stood), stands_in)),
                                  Path(tmp) / "place", at_place, delivered=held, built=built, unbuilt_ok=True) as copy:
                        copy = validated_at(copy, where, at_place)      # …its own directory of the commit
                        text = llm.run_agent(_prompt(),
                                             CONTACT.format(where=copy, checkout=checkout_note(copy))
                                             + swap(packet if stood == where else swap(packet, stood, copy), where, copy)
                                             + (f"\n\nBefore you, the system built this copy as its validator did: "
                                                f"{built[0]}\n" if built else ""),
                                             allowed_tools=CONTACT_TOOLS, cwd=copy, timeout=CONTACT_TIMEOUT_S)
                        text = swap(text, copy, where)
                else:
                    # the ZERO-TOOL port: an issuer reads the packet and answers; `run_agent` without a working
                    # directory refused every real call, so no machine issuer ever answered (hidden by fakes that
                    # accepted the missing argument)
                    text = llm.complete(packet, context=_prompt())
    except PlaceUnavailable as e:    # …the place down laying the inputs or copying: booked as a call that could not start
        llm.calls.append({"duration_ms": 0, "ended": "unavailable", "place": e.place, "error": str(e), "at": time.time()})
    except NotTheDelivery as e:
        # …a delivery no copy can be made of, by its own doing (an object missing or rewritten, a nested repository): a
        # cause to rule on, not to wait out — asked again it failed again, forever (critic over 909e417)
        text = llm.complete(packet + f"\n\nNO COPY of this delivery could be made for you, and the delivery itself is "
                                     f"the cause: {e}. Rule on that: there is no tree to run anything in.",
                            context=_prompt())
    except Uncopied as e:
        if not e.lasting:            # …no copy for a cause a wait lifts: no ruling yet, asked again
            raise Unavailable(f"no copy of {where} to rule on: {e}") from e
        # …one no wait lifts (`Lost`): ruled on at once, as the validator records it ⊥ at once — asked again, it waited out
        # the whole bound for nothing
        text = llm.complete(packet + f"\n\nNO COPY of this delivery could be made for you, and no wait will make one: "
                                     f"{e}. Rule on that: there is no tree to run anything in.", context=_prompt())
    finally:                         # …booked whatever raises after the model ran (leaving the copy, the swap)
        llm.tag_last(Stage.ISSUER)
        engine.record_llm_usage(Stage.ISSUER, llm, task_id)
    if failed := unanswered(llm.calls[-1:]):
        raise failed
    if not str(text or "").strip() and not any(c.get("output_tokens") for c in llm.calls[-1:] if isinstance(c, dict)):
        raise Unavailable("the model call returned nothing")
    if where and the_call_was_cut(llm, str(text)):   # an agent run of minutes is where calls are severed (critic 8)
        raise Unavailable("the contact run was cut before it answered")
    engine.turn_taken(task_id, question in SPLIT_QUESTIONS, question)
    file_tech_reports(engine, answer := parse_structured(text, schema), "issuer", actor, task_id)
    own = {probe_id(c.name, p) for c in engine.graph.get_task(task_id).spec.criteria for p in c.check or ()}
    answer = _unlaid(answer, {d.as_posix(): INPUTS_TOKEN if i in own else inputs_token(i) for i, d in laid.items()})
    return answer, dict(llm.last_tool_calls) if where else None


def _unlaid(x, dirs: dict):
    """The answer with every directory the inputs were laid down in named by its token again (`dirs`: {directory:
    token}) — `{inputs}` for the node's own probe, `{inputs:<id>}` for a part's — the contract pins the files, not one
    turn's temporary place."""
    if isinstance(x, str):
        for d in sorted(dirs, key=len, reverse=True):
            x = x.replace(d, dirs[d])
        return x
    if isinstance(x, list):
        return [_unlaid(v, dirs) for v in x]
    return {k: _unlaid(v, dirs) for k, v in x.items()} if isinstance(x, dict) else x


def _ran_a_shell(ran: dict) -> bool:
    return any(str(k).split("(")[0].strip() == "Bash" for k in ran)


#: the dispute's two answers, as the refusal of either is recorded (`_turned_back`)
_A, _R = Signal.ACCEPT_CHALLENGE, Signal.REJECT_CHALLENGE


def _turned_back(engine, task_id: TaskId, sig, issuer_id: str, out: dict) -> dict:
    """An answer the system's own rule refused before its signal, put on the log with its reason
    (`Engine.record_refused_move`), so the issuer's next turn reads it (`refused_on_this_version`) — and returned."""
    out = {**out, "why": _with_the_way_up(engine, engine.graph.get_task(task_id), str(out.get("why") or out.get("status")))}
    engine.record_refused_move(task_id, sig, issuer_id, out["why"])
    return out


def _stated(engine, task, answer: dict) -> Spec:
    """The contract as an acceptance or a `block` states it, what the root would not take of its checks included."""
    return _accepted_spec(engine, task, answer["criteria"], True) if answer.get("criteria") else task.spec


def _disputed_to_him(engine, task, answer: dict, why: str = "", block: bool = False) -> str:
    """The dispute as it is put to the person (`_put_to_him`), `why` a `block`'s own words: on a part, what ends it is a new
    cut of his plan; at the goal, where only the system's check is in question, nothing says it is his to change."""
    spec = _proposed(engine, task, answer, block)
    theirs = (not is_auto_root(engine.graph, task) or bool(his_texts(engine, task, spec))
              or _demands_anew(task, _stated(engine, task, answer)))
    return _put_to_him(task, spec, why or (_RIGHT if theirs else _NO_CHANGE), _his_way(task) if task.parent_id else "", theirs)


def _block_said(engine, task, answer: dict) -> str:
    """What a dispute's `block` takes up: its justification, with the texts it proposes over the person's criteria."""
    why = str(answer.get("justification") or "it cannot be answered here")
    if not answer.get("criteria") or not users_criteria(engine.graph, task):
        return why
    try:
        return _disputed_to_him(engine, task, answer, why, block=True)
    except Exception:                                   # noqa: BLE001 — a malformed proposal takes no question back
        return why


def _acceptance_barred(engine, task, answer: dict, spec: Spec, where, verbs) -> dict:
    """What bars an acceptance installing `spec` before its signal — {status, why, dropped} — or {}."""
    if why := _no_decision(engine, task, answer, spec):
        # …with whose a text it changes beside is: told of the checks alone, the issuer carried the text on
        return {"status": "unparsed", "why": ". ".join(filter(None, (why, narrowing_at_the_root(engine, task, spec))))}
    # …AND IT MAY DROP ONLY WHAT THE DISPUTE QUESTIONED (§14.3's FM-2 answer removes one of two that
    # cannot both hold) — at the root under AUTO, nothing at all.
    asked = norm_words(engine.challenge_reason(task.id) or "")
    dropped = [c.name for c in task.spec.criteria if c.name not in {k.name for k in spec.criteria}]
    if unasked := [n for n in dropped if norm_words(n) - asked]:
        return {"status": "would_narrow", "dropped": unasked, "why": f"it would drop {', '.join(unasked)}, which the dispute never questioned"}
    bad = adding_to_the_disputed(engine, task, spec) or off_the_goal(engine, task, spec, answer, where, verbs)
    return {"status": "would_narrow", "why": bad, "dropped": dropped} if bad else {}


@_a_turn
def answer_the_challenge(engine, task_id: TaskId, issuer_id: str, _llm=None, _cb=lambda s: None,
                         refusal: str = "", verbs: "Verbs | None" = None, where: "str | None" = None,
                         said: "dict | None" = None) -> dict:
    """The ISSUER's answer to a dispute (§12.4's CHALLENGED): accept with the corrected contract (a new
    version, re-consented, Inv-1), or reject with the justification §16.12 requires. No signal is forged
    on a report that decides nothing. With the node's workspace (`where`) the issuer answers from contact, and a
    rejection whose run touched nothing is refused: a true challenge rejected stalls the work (§16.9's second
    exception) — accepting is bounded by the narrowing rules below and the executor's fresh consent."""
    task = engine.graph.get_task(task_id)
    if task is None:
        return {"task_id": str(task_id), "status": "gone"}
    answer, ran = _ask(engine, task_id, "dispute", issuer_id, ISSUER_SCHEMA, refusal, verbs, _llm, where)
    decision = str((answer or {}).get("decision", "")).strip().lower()
    if answer is None or decision not in ("accept", "reject", "block"):
        # an acceptance names the contract it installs; falling through to a rejection would send the
        # executor back carrying a justification written to mean the issuer AGREED with him
        _cb(f"{task_id}: the issuer's adjudication decided nothing — the dispute stands")
        return {"task_id": str(task_id), "status": "unparsed"}
    if decision == "block":
        return {"task_id": str(task_id), **_up(engine, task, _block_said(engine, task, answer))}
    if decision == "reject" and ran is not None and not _ran_a_shell(ran):
        # the dispute is not adjudicated yet: the question stands, asked again after its backoff
        return _turned_back(engine, task_id, _R, issuer_id, {
            "task_id": str(task_id), "status": "uncontacted",
            "why": "the rejection ran nothing: run the disputed checks in the workspace and decide on what they show, "
                   "quoting each command and its output"})
    if decision == "reject":
        ok, why = _signalled(engine, task_id, Signal.REJECT_CHALLENGE, issuer_id,
                             justification=str(answer.get("justification") or "").strip())   # …its own, or refused
        engine.emit_info("issuer", f"{task_id}: dispute {'REJECTED' if ok else 'reject REFUSED'} by {issuer_id}")
        return {"task_id": str(task_id), "status": "rejected" if ok else "refused", "why": why}
    try:
        # …below an AUTO root, a node of the user's plan takes additions only — no re-pin: its expected outputs are the
        # user's, and one re-pinned to what the build printed contradicted the root's own (GB_sql_database_tne9fg736)
        spec = _accepted_spec(engine, task, answer["criteria"]) if answer.get("criteria") else task.spec
    except Exception as e:                              # noqa: BLE001 — a malformed contract is refused
        return _turned_back(engine, task_id, _A, issuer_id, {"task_id": str(task_id), "status": "refused",
                                                           "why": f"the corrected contract is malformed: {e}"})
    asks, told = _stated(engine, task, answer), _told(engine, task)
    his = lambda: {"task_id": str(task_id), **_up(engine, task, _disputed_to_him(engine, task, answer))}
    barred = _acceptance_barred(engine, task, answer, spec, where, verbs)
    if not barred:
        spec, bad = _witnessed(engine, task_id, spec, verbs, _llm)
        barred = {"status": "refused", "why": bad} if bad else {}
    if barred:
        _cb(f"{task_id}: the issuer's acceptance is refused: {barred['why']}")
        return his() if _goes_to_him(engine, task, asks, barred["why"], told) else _turned_back(
            engine, task_id, _A, issuer_id, {"task_id": str(task_id), **barred})
    send = lambda: _accepted(engine, task_id, issuer_id, spec, answer, where, verbs)
    ok, why = send()
    if said is not None:
        said["again"] = send
    # …the same bar held by the engine's own door, as it holds a check once the work stands — by the log's refusals: an answer
    # held for its review is on it as none
    if not ok and _goes_to_him(engine, task, asks, why, told):
        return his()
    # …WITH ITS REASON: 35 refusals of one node's acceptance (GB_sql_database_tn8rdk788 `value`, 180 min of re-challenges)
    # left the log saying only "REFUSED", and why could not be read back from the row
    engine.emit_info("issuer", f"{task_id}: dispute {'ACCEPTED' if ok else 'accept REFUSED'} by {issuer_id}"
                               + ("" if ok else f" — {str(why)[:400]}"))
    return {"task_id": str(task_id), "status": "accepted" if ok else "refused", "why": why}


def _accepted(engine, task_id, issuer_id, spec, answer, where, verbs) -> tuple[bool, str]:
    """The issuer's ACCEPT_CHALLENGE installing `spec`, with the derivations of what it pins (`blind`)."""
    with deriving(answer.get("derivations"), lambda: ((where,), _execution(engine, verbs))):
        return _signalled(engine, task_id, Signal.ACCEPT_CHALLENGE, issuer_id, new_spec=spec,
                          justification=str(answer.get("justification") or "") or None)


def _contract_checks(engine, task_id: TaskId) -> dict:
    """The node's criteria as their checks stand: what a revision under work in hand rewrites."""
    t = engine.graph.get_task(task_id)
    return {c.name: (c.description, tuple(c.check or ())) for c in (t.spec.criteria if t is not None else ())}


def _checks_changed(before: dict, after: dict) -> int:
    """How many criteria a move added, dropped or re-pinned — said on the log, so a contract rewritten after the
    executor met it reads as that, not as a bare reassign (a tester's run: four pins replaced by ones written over
    the delivered code, visible only in the audit log)."""
    return sum(before.get(k) != after.get(k) for k in before.keys() | after.keys())


def _the_challenge_answered(engine, task_id: TaskId, actor: str, _llm, refusal, verbs, where) -> dict:
    """The issuer's answer to a dispute, its corrected contract landed as any move of the machine's is
    (`land_the_machines_move`): held, the same answer is sent again over its answered reading, never asked anew."""
    said: dict = {}

    def move() -> tuple:
        """The answer asked once, then sent as it was."""
        if again := said.get("again"):
            ok, why = again()
        else:
            out = answer_the_challenge(engine, task_id, actor, _llm, refusal=refusal, verbs=verbs, where=where, said=said)
            ok, why = out["status"] in ("accepted", "rejected"), str(out.get("why") or "")
            said["out"] = out
        return ok, why
    ok, why = land_the_machines_move(engine, task_id, verbs or engine.issuer_verbs, move)
    return {**said["out"], "status": "applied" if ok else said["out"]["status"], "why": why}


def _taken_up(engine, task, answer: dict) -> dict:
    """An issuer's `block`: his words, over an undecided validation or the spent rounds of the person's goal with what stands
    there (`_undecided_up`) and the texts he proposes."""
    if not (engine.undecided_with_its_issuer(task.id) or _rounds_spent_on_his_goal(engine, task)):
        return _up(engine, task, str(answer.get("justification") or "it cannot be answered here"))
    return _up(engine, task, _undecided_up(engine, task, _block_said(engine, task, answer)))


def _answers_nothing(engine, task, actor: str, answer: dict) -> dict:
    """A re-issue that leaves what was undecided as it was (`_left_as_it_was`): refused with what would answer it; told so
    already in this wait, the question goes up — or {}."""
    try:
        bad, over = _left_as_it_was(engine, task, answer), _over_the_limit(engine, task, answer)
        his = _asks_what_is_his(engine, task, _stated(engine, task, answer))
    except ValueError:              # …malformed: the move's own refusal says how
        return {}
    if over and not his:            # …refused by the door each time, it was asked again until the turns ran out
        return _up(engine, task, _undecided_up(engine, task, over) + _his_way_out(engine, task, TIME))
    if not bad:
        return {}
    if any(UNCHANGED in was for was in _told(engine, task)):
        return _up(engine, task, _undecided_up(engine, task, "Its issuer's answers leave it as it was"))
    engine.record_refused_move(task.id, Signal.ASSIGN, actor, bad)
    return {"status": "refused", "move": "reassign", "why": bad}


@_a_turn
def issuer_turn(engine, task_id: TaskId, question: str, actor: str, verbs: "Verbs | None" = None,
                refusal: str = "", _llm=None, where: "str | None" = None, focus: str = "") -> dict:
    """ONE issuer answer: assemble, ask, check, act. `where` — the node's workspace — is the answer's contact; `focus`,
    the one plan finding it answers (`machine_answers`)."""
    if question == "dispute":
        return _the_challenge_answered(engine, task_id, actor, _llm, refusal, verbs, where)
    ep = episode(engine.graph.get_task(task_id))
    answer, ran = _ask(engine, task_id, question, actor, MOVE_SCHEMA, refusal, verbs, _llm, where, focus)
    if answer is None:
        return {"status": "unparsed", "why": "the answer was not one JSON object by the schema"}
    if not _still_open(engine, task_id, question, ep):
        return {"status": "gone"}
    # …he cannot answer it: up, or — where no BLOCK of his is admitted — it waits, and asking him again changes nothing
    if answer.get("move") == "block" and question in ISSUERS_QUESTIONS:
        return _taken_up(engine, engine.graph.get_task(task_id), answer)
    if answer.get("move") == "block":
        return _blocked_itself(engine, engine.graph.get_task(task_id),
                               f"{task_id}'s {question}: {answer.get('justification') or 'it cannot be answered here'}")
    if question == "escalation" and answer.get("move") == "reassign" and (
            same := _answers_nothing(engine, engine.graph.get_task(task_id), actor, answer)):
        return same
    before = _contract_checks(engine, task_id)
    tail = TAILS.get(str(answer.get("move")))
    done, why = land_the_machines_move(
        engine, task_id, verbs or engine.issuer_verbs,
        lambda: apply_move(engine, task_id, question, actor, answer, verbs, where),
        tail and (lambda made: tail(engine, task_id, made, str(answer.get("justification") or "").strip())))
    changed = _checks_changed(before, _contract_checks(engine, task_id)) if done else 0
    engine.emit_info("issuer", f"{task_id}: {actor}, on {question} — {answer.get('move')}"   # read by `refined`
                     + (f" — CONTRACT REWRITTEN under work in hand: {changed} check(s) changed" if changed else "")
                     + (f": {str(answer.get('justification'))[:200]}" if done else f" REFUSED: {why}"))
    return {"status": "applied" if done else "refused", "move": answer.get("move"), "why": why}


# === What the graph waits on, and who answers ===

#: The order in which one node's questions are asked — ONE at a time per node, so an escalation's
#: CANCEL and a plan repair never race on the same subtree.
PRIORITY = ("unread", "dispute", "escalation", "external", "parked", "repair", "split", "plan")

#: Seconds a node's question waits after a settle no model answered (unavailable, a failed turn) before it is asked
#: again, per such settle already spent — a transport failure gets time to pass, and nothing spins.
BACKOFF_S = 120

#: Seconds between answers that came and moved nothing (refused, unparsed, a review that removed no finding) while they
#: are free (FREE_ANSWERS): the model's own latency paces them, this only keeps an instant no-op from spinning. Backed off
#: as a failed transport, a refusal that names its own correction waited 2, 4, 8, 16, 32 min — an AUTO root's dispute
#: sat CHALLENGED 81 min, 62 of them idle (GB_sql_database_tmvpo1976); ~230 min across four rows.
PACE_S = 15

#: The statuses of a settle in which no model answered.
UNANSWERED = ("unavailable", "error")

#: The longest a node's question waits after settles that moved nothing: the wait doubles from BACKOFF_S
#: per such settle up to this — a transport that keeps failing is retried rarely, never muted (a cap that
#: muted a node's every question left a short outage to cancel the goal by its bounds).
MAX_BACKOFF_S = 2 * 3600


def backoff(waits: int) -> float:
    """Seconds a node's question waits after `waits` settles that moved nothing."""
    return min(BACKOFF_S * 2 ** waits, MAX_BACKOFF_S)


#: How long a question the system owes may stay owed, and how many answers in a row may leave it standing, before the
#: system says it is stuck on it. Inv-8 promises that a move exists, not that it is made or moves anything (§12.13); for
#: the system's own moves that is the implementation's promise: a dispute it failed to rule froze a row 2 h 26 m (series
#: 2 REF 2), and disputes over findings shown without their inputs looped 5 h (series 3) — both found by a human.
STUCK_S, STUCK_ANSWERS = 1800, FREE_ANSWERS


# The watch (`config.WATCH`, reserved) files its reports and signs their resolutions: a report is resolved by its
# addressee or its author (`tech_reports.resolution_refusal`), and no party signs as the watch, so a report it did not
# withdraw itself stood open for ever — 110 of 112 on one project, 79 of them the person's to close over a stall that
# was never the system's (the author, 2026-11-24).

#: `owed`'s mark that this run has settled what an earlier run of the server said: that run's `owed` went with it
SETTLED = ("", "stored")
_OWES = re.compile(r"it owes the (\w+) question on ")


def report_stuck(engine, questions, ledger: dict, owed: dict, now: float, open_now=()) -> list[str]:
    """Each question the system has owed past STUCK_S, or answered STUCK_ANSWERS times in a row without moving it, said
    ONCE per node version as a TECH REPORT — the system reporting itself as an executor does; nothing else changes (the
    clock still owns the lapse, no verdict is invented). `owed` — (node, question) → (since, versions said, last move)
    — is the caller's across sweeps; a question that closes leaves it. A question MOVES when its node takes a new
    version or, where it moves by degrees (`_left_open`), when what it leaves open falls below the least seen on that
    version; both counts — the time owed and the answers that left it standing — run from its last move.

    The watch resolves its own report itself (`_withdraw`) where what it said no longer holds: the node took a new
    version, the question is still open with a mover other than the system (`open_now`, every open question), or it
    is gone and the system owes nothing else on its node. Each question leaving `owed`, and its first sweep in a run,
    settle so every report open — an earlier run's too."""
    first = SETTLED not in owed
    ended = set(owed) - set(questions) - {SETTLED}
    for k in ended:
        del owed[k]
    owed[SETTLED] = (now, frozenset(), None)
    moved, filed, said = set(), set(), []
    for task_id, question in questions:
        task = engine.graph.get_task(task_id)
        since, done, move = owed.setdefault((task_id, question), (now, frozenset(), None))
        if task is None or engine.stops.paused():
            continue
        gen = f"{task_id}#{task.iteration}#{task.reopens}#{question}"
        waits, _, answers = ledger.get(gen, (0, 0.0, 0))
        left = _left_open(engine, task_id, question)
        if move is None or move[0] != gen:        # first seen, or a new version: the version is the move
            if move is not None and done:
                moved.add((str(task_id), question))
            since = since if move is None else now
            move = (gen, left, answers if move is None else 0)
        elif left is not None and (move[1] is None or left < move[1]):
            since, move = (now, (gen, left, answers)) if move[1] is not None else (since, (gen, left, move[2]))
        if answers < move[2]:                     # the ledger closed and reopened it between sweeps
            move = (move[0], move[1], answers)
        stood = answers - move[2]
        owed[(task_id, question)] = (since, done, move)
        if gen in done or (now - since < STUCK_S and stood < STUCK_ANSWERS):
            continue
        owed[(task_id, question)] = (since, done | {gen}, move)
        filed.add(engine.tech_report(f"the system is stuck on its own move: it owes the {question} question on "
                                     f"{task_id} for {now - since:.0f}s; {stood} answer(s) in a row left it standing, "
                                     f"{waits} turn(s) went unanswered", role="system", actor=WATCH,
                                     task_id=task_id)["id"])
        said.append(str(task_id))
    if first or ended or moved:
        owing, open_now = {(str(t), q) for t, q in questions}, {(str(t), q) for t, q in open_now}
        # …a question gone while the system still owes another on its node was masked or lapsed into it, not closed:
        # `open_questions` keeps one per node, so a dispute lapsing into escalation by its clock left the dispute's
        # report «closed» — the very stall the watch exists to say (critic, 2026-11-24)
        _withdraw(engine, filed, lambda k: (
            f"{k[0]} took a new version" if k in moved else
            None if k in owing else
            f"the system no longer owes the {k[1]} question on {k[0]}: its move is not the system's" if k in open_now
            else None if any(t == k[0] for t, _ in owing) else
            f"the system no longer owes the {k[1]} question on {k[0]}: it closed"))
    return said


def _withdraw(engine, filed: set, how_of) -> None:
    """Resolve, signed by the watch, each of its open reports (but those just `filed`) on a (node, question) `how_of`
    says has ended — None where it still holds."""
    for r in engine.tech_reports():
        if (r.get("actor") == WATCH and r["id"] not in filed and (m := _OWES.search(r.get("text", "")))
                and (how := how_of((str(r.get("node")), m[1])))):
            engine.resolve_report(r["id"], how, WATCH)


def _left_open(engine, task_id: TaskId, question: str) -> Optional[int]:
    """How much of a question is left open, where answering it moves by degrees: the plan gate's holes and Level-2
    findings — a plan converging 44 → 8 findings over 27 min, each answer changing it, was said stuck at 1814 s
    (gb-c-compiler-tnpji8716, 2026-10-30). None where a question only closes, and while the plan's review is stale (an
    answer changed the plan and no review has run on it): no reading then, not zero."""
    if question != "plan" or (found := engine.open_l2_findings(task_id)) is None:
        return None
    return len(engine.split_holes(task_id)) + len(found)


def _watched(engine, agents, ledger: dict, owed: Optional[dict], now: float) -> list:
    """The open questions, each one the system is stuck on said first (`report_stuck`) where the caller keeps `owed` —
    only those whose mover is the system (`system_mover`): the owner of a move is read off the log (Inv-8), and a
    person's wait is no stall of the system's nor a fault of his (§12.2) — a no-mode root's plan question, the person's,
    was said "the system is stuck on its own move" after 1801 s (rdl tr-1, 2026-11-23)."""
    questions = open_questions(engine)
    if owed is not None:
        report_stuck(engine, [(t, q) for t, q in questions if system_mover(engine, agents, t, q) is not None],
                     ledger, owed, now, questions)
    return questions


def _asked_key(task, question: str) -> str:
    """The ledger's key of one question on one version of a node (`answer_open_questions`)."""
    return f"{task.id}#{task.iteration}#{task.reopens}#{question}"


def _said_moved_nothing(engine, t, q, st, out, n) -> float:
    """An issuer's answer that came and moved nothing: said with what refused it, and the wait to the next — a
    challenged root's issuer answered twelve times over 20 min, each moving nothing, and not one line reached the log
    (s16b, 2026-11-16). The refusal it carries is the next answer's prompt, waited on only past the free count."""
    wait = backoff(n - FREE_ANSWERS - 1) if n > FREE_ANSWERS else PACE_S
    engine.emit_info("issuer", f"{t}: the issuer's answer on {q} moved nothing ({st}) — "
                               f"{out.get('why') or 'no reason given'}; asked again in {wait:.0f}s")
    return wait


def answer_owed_first(engine, agents, ended: set, task) -> Optional[str]:
    """The question on this node the system's issuer has not yet had his say on, or None: his answer and his signature are
    one party's acts, so a machine validation waits for it. Once only: a turn that ended leaving it open, however it ended
    (`ended`, beside the ledger's rate), lets the validation start, the question asked on at its rate; and a turn that never ends waits no
    longer than VALIDATING's own bound, which hands the delivery to him (§16.14). A `gone` or a review still running is no
    turn ended: the next sweep asks."""
    if engine.validation_spent(task.id):        # …no validation of it starts (`validate.after_no_verdict`)
        return None
    question = dict(open_questions(engine)).get(task.id)
    if question is None or system_mover(engine, agents, task.id, question) is None:
        return None
    return None if _asked_key(task, question) in ended else question


def open_questions(engine) -> list[tuple[TaskId, str]]:
    """Every node the graph waits on an issuer for, with its most pressing question — a read only. None is asked on a
    move nothing is settled on yet (`unread.blocker`); once its session is noted over unread, the move is re-issued (`settle`).
    Not one that waits on who is above the machine it is asked of (`Engine.held_above`): another of the same node is
    asked. The store's version is asked once for it (`Engine.one_read`), as for any read of the whole graph."""
    with engine.one_read():
        return _open_questions(engine)


def _open_questions(engine) -> list[tuple[TaskId, str]]:
    """`open_questions`, read."""
    found: dict = {}
    parked, drafting = engine.parking.parked_executions(), bool(engine.graph.setting(DRAFTING))
    by_state = {State.CHALLENGED: "dispute", State.ESCALATED: "escalation"}
    for t in engine.all_tasks():
        qs = []
        if ob := unread.blocker(engine.graph, t.id):
            qs += ["unread"] * ob["noted"]
        elif t.state in by_state:
            qs.append(by_state[t.state])
        elif t.state == State.VALIDATING and engine.undecided_with_its_issuer(t.id) and engine.owed_above(t) is None:
            qs.append("escalation")
        elif (t.state == State.BLOCKED and not engine.block_clears_itself(t) and not _starved(engine, t)
              and not engine.block_is_the_splits(t.id)):
            qs.append("external")
        elif str(t.id) in parked:
            qs.append("parked")
        kids = engine.graph.get_active_children(t.id)
        # …a deferred split only once the results it waits on stand: asked at issue, it is the guess FM-6 names (§8.6)
        if (t.state in (State.OFFERED, State.EXECUTING, State.REWORKING) and system_splits(engine, t)
                and not engine.split_waits_on(t.id)):
            qs.append("split")
        if kids and t.state not in (State.DONE, State.ABANDONED, State.CANCELLING):
            refuted = engine.decomposition_refuted(t.id)
            # …and a settled part's check not shown holding on the whole: the split's claim met at contact, its
            # decomposer's to decide (§8.7 (iii)) — the executor's re-delivery stays open beside it. Not on a plan the
            # user handed in: there the question blocks the goal (`settle`), and the re-delivery with it
            if (refuted and not awaits_the_plans_review(refuted) or engine.dep_order_refuted(t.id)
                    or any(_starved(engine, k) for k in kids)
                    or not users_split(engine.graph, t) and engine.contested_parts(t.id)):
                qs.append("repair")
            elif refuted or engine.split_holes(t.id) or any(
                    k.state in (State.OFFERED, State.CHALLENGED) and engine.execution_blocked_by(k.id) for k in kids):
                qs.append("plan")
            elif drafting and engine.open_l2_findings(t.id):
                # …a draft answered where it is drafted (`machine_answers`): its review's findings are its decomposer's
                # plan question, whatever made the draft — read off the children's hold alone, a split nothing holds
                # after admission asked nothing, and its findings were explored, never repaired
                qs.append("plan")
        # …the plan's review is its reader's, not a turn of its holder's: a last fix is read whatever he has left
        qs = [q for q in qs if q == "plan" and review_due(engine, t.id) or not engine.held_above(t.id, q in SPLIT_QUESTIONS)]
        if qs:
            found[t.id] = min(qs, key=PRIORITY.index)
    for node in filter(engine.lands_kept, engine.authorings.kept):     # …a root's kept authoring too: not in the graph yet
        found.setdefault(TaskId(node), "plan")
    return list(found.items())


def awaits_the_plans_review(refusal: str) -> bool:
    """Does a refuted split's re-delivery wait on its plan's Level-2 check — no current verdict over the revision, or its
    findings open — rather than on a change to the split? That is the plan's question (review, fix, dispute), not a
    repair: asked as repair, the review never ran and the machine issuer added a near-identical child ten times over,
    none started (GB_sql_database_tmyl10584, 2026-10-16), and a finding it believed wrong had no dispute move. Read off
    the gate's own instruction (`validation._refuted_coverage_refusal`), the one wording both branches share."""
    return "review_decomposition(" in refusal


def _starved(engine, child) -> bool:
    """A live child consuming a producer that was cancelled — it waits on something that will not come."""
    return bool(_cancelled_producers(engine, child))


def _cancelled_producers(engine, child) -> list[str]:
    """The cancelled producers a live child consumes."""
    if child.state not in (State.OFFERED, State.BLOCKED, State.EXECUTING):
        return []
    return [str(e.from_id) for e in engine.get_dependencies() if str(e.to_id) == str(child.id)
            and (engine.graph.get_task(TaskId(e.from_id)) or child).state in (State.ABANDONED, State.CANCELLING)]


def _machine_issuer(engine, agents, task_id: TaskId) -> Optional[str]:
    """The node's ISSUER when the system makes its moves — a registered participant, or the standing
    agent under AUTO (the customer, who does not intervene) — else None."""
    return str(engine.graph.issuer_of(task_id)) if engine.issuer_kind(task_id, agents) == "machine" else None


def system_issues(engine, agents, task_id) -> bool:
    """Does the SYSTEM make this node's issuer moves (a machine issuer, or the AUTO root's customer)?"""
    return system_mover(engine, agents, TaskId(task_id), "escalation") is not None


def system_mover(engine, agents, task_id: TaskId, question: str) -> Optional[str]:
    """Who moves for the SYSTEM on this question — or None when the move is a person's or a holder's.

    A split question is the node's executor's (a registered one). An issuer question is the machine
    issuer's (`_machine_issuer`); with NO mode set only its disputes are — the one issuer move the system made before
    modes existed. A person's issuer moves, the standing agent's with no mode included, are never the system's: it holds
    no role there (§10.1), and answering would be a party outside Del deciding the contract under his name (§11.6).
    An authoring kept on the node is landed first whatever is asked (`settle`): its machine decomposer moves."""
    if (lands := engine.lands_kept(task_id)) is not None:
        return lands
    task = engine.graph.get_task(task_id)
    if task is None:
        return None
    if question in SPLIT_QUESTIONS:
        return str(task.assignee) if agents.get(str(task.assignee)) is not None else None
    return _machine_issuer(engine, agents, task_id)


def episode(task) -> str:
    """The key of one visit of the question: a new state entry or a new version is a new question."""
    return f"{task.id}#{task.state.name}#{task.state_entered_at}#{task.iteration}#{task.reopens}"


def _still_open(engine, task_id: TaskId, question: str, ep: str) -> bool:
    task = engine.graph.get_task(task_id)
    return task is not None and episode(task) == ep and (task_id, question) in open_questions(engine)


def review_due(engine, task_id: TaskId) -> bool:
    """No Syntactic hole, and no current review — or findings open over a split whose contracts moved since it was read:
    a child's revision stales no review (§12.10), so its decomposer reads again what his own repair changed. Then the
    plan's next answer is its review, not an issuer's turn."""
    t, rec, left = engine.graph.get_task(task_id), engine.get_critique(task_id) or {}, engine.open_l2_findings(task_id)
    repaired = left and t is not None and rec.get("read_stamp") not in (None, read_stamp(engine.graph, t))
    return (left is None or bool(repaired)) and not engine.split_holes(task_id)


#: readings of one draft that could not be had before its person is asked (`build.land`): each is made again after the
#: backoff a model that did not answer gets (`Unavailable`)
NO_VERDICT_RUNS = 3


def machine_answers(verbs: "Verbs | None"):
    """THE one way a machine answers what is kept on a node — an authoring's landing and every move of the issuer's the bar
    holds (`build.land`, `land_the_machines_move`) — as any decomposer answers (§9.7), by the same doors under the same
    bars: the draft admitted where nothing is kept (`drafting`), its review taken as current there, each open finding
    given its OWN turn of the issuer on the plan question (`settle` with it in `focus`). A turn that changes the split
    returns it, landed and read anew; a challenge goes live on the node; a dispute is carried onto the draft's record. What
    it does not answer stays open — nothing is explored in a review's place —, its person's (`build.land`): so with a plan
    handed in closed, of which it remakes nothing, and a root's packet, its goal the person's words — of a root posed
    with its split it answers the split's findings, whose executor it is. A review that could
    not be had is made again after the backoff (`Unavailable`), and after `NO_VERDICT_RUNS` it is its person's."""
    def answer(engine, node: str, spec):
        """The machine's answers to the draft kept on `node`: the spec to land."""
        tid, draft, rec = TaskId(node), engine.draft(TaskId(node)), engine.drafts_review(node)
        left, who = engine.open_l2_findings(tid), engine.drafts.record(tid)["party"]
        if (left is None or NO_VERDICT in left) and (runs := rec.get("no_verdict_runs", 0)) < NO_VERDICT_RUNS:
            raise Unavailable(f"the review of {node}'s draft could not be had ({runs} of {NO_VERDICT_RUNS}: "
                              f"{rec.get('cause')}): it is read again")
        if left is None or NO_VERDICT in left:
            return spec          # …that the review cannot be had is answered by a person, never by the machine (§9.9)
        if draft[0] == ROOT_DRAFT:
            who, left = str(draft[1][2]), [k for k in left if engine.whose_finding(tid, k) == str(draft[1][2])] if draft[2].get(
                "split") else []
        if not left or verbs is None or draft[0] == VERSION_DRAFT or engine.authorings.kept_record(node).get(
                "build", {}).get("closed"):
            return spec
        with drafting(engine) as s:
            s.admit_a_draft(draft)
            for w in engine.drafts.words(engine.drafts.held(tid)):
                s.mint(**w)
            s.take_the_drafts_review(tid, rec)
            try:
                for key in left:
                    if key not in (s.open_l2_findings(tid) or ()):
                        continue                                    # …closed by an earlier finding's turn
                    before = extract_spec(s, node)
                    out = settle(s, default_agents(), tid, "plan", who, verbs, focus=key)
                    if out.get("move") == "challenge" and (said := s.challenge_reason(tid)):
                        if draft[0] == ROOT_DRAFT:      # …not issued yet: what its packet lacks is its person's to say
                            break
                        _tools.signal(engine, node, "CHALLENGE", who, reason=said)    # …the packet's defect is its issuer's
                        break
                    if (now := extract_spec(s, node)) != before:
                        return now
            finally:                                  # …a turn the model layer cuts short loses none made before it
                carry_back(s, engine, tid)
        return spec
    return answer


def carry_back(s, engine, tid) -> None:
    """The answers given on the scratch engine `s` carried onto `engine`'s draft of `tid`, each still open there: by its
    author — the one it was carried from, where the system carried it — and resting on what it rested on. And what a
    review there heard of a claim — the witness's closings and the disagreements it said —, where that review read the
    split exactly as the draft leaves it (`read_stamp`): the claim was heard over this very split, and asked again
    nothing would be new."""
    engine.heard_in_a_scratch(tid, s.get_critique(tid) or {}, _HEARD)
    for key, d in ((s.get_critique(tid) or {}).get("disputes") or {}).items():
        if key in (engine.open_l2_findings(tid) or ()):
            # …a decided_by one rests on what it names: one recorded with rests_on beside them, before the door refused it
            engine.dispute_review_finding(tid, key, d.get("why", ""), AgentId((d.get("carried_from") or d).get("by")),
                                          None if d.get("kind") == "decided_by" else d.get("rests_on"), d.get("kind"),
                                          d.get("decided_by"), d.get("cites"))
    for key, c in ((s.get_critique(tid) or {}).get("claims") or {}).items():     # …and a claim, still to be heard
        if key in (engine.open_l2_findings(tid) or ()):
            engine.dispute_review_finding(tid, key, c.get("why", ""), AgentId(c.get("who")), None, "decided_by", c.get("by"))


#: what a reading of the draft keeps of the findings — carried from the scratch where a claim was heard over the same split
_HEARD = ("goal_reading", "goal_obligations", "parts_obligations", "undecided_obligations", "residue", "background", "closed", "ended",
          "claims", "semantic_covered", "semantic_findings")


@_a_turn
def land_the_machines_move(engine, task_id: TaskId, verbs: "Verbs | None", move, tail=None) -> tuple[bool, str]:
    """`move()` — a move of the machine's — landed over its draft's review where the bar held it
    (`Engine._over_its_review`): on the node it is an act on (the node's split or packet, its parent's split), through the
    same landing and the same answers as every machine-made split (`build.land`, `machine_answers`): made again WHOLE (a
    Dep edge, a re-ASSIGN with it) where its answers left the draft as it was; the split they repaired, landed as their
    spec where they changed it, and then the rest of the move — `tail(the parts new in the split)` (`TAILS`). Held still,
    it is kept: its person's question (`_its_persons`)."""
    t = engine.graph.get_task(task_id)
    nodes = [TaskId(str(n)) for n in (task_id, t.parent_id if t is not None else None) if n]
    had = {str(n): {str(k.id) for k in engine.graph.get_active_children(n)} for n in nodes}

    def made() -> tuple:
        """The move made: (what it answered, the draft it left held)."""
        was = engine.drafts.stamps()
        out = move()
        return out, next((d for d, at in engine.drafts.stamps().items() if was.get(d) != at), None)
    out, held = made()
    if out[0] or held is None or verbs is None:
        return out
    node = engine.drafts.node_of(held)

    def act(spec):
        """The move again, or the split its answers repaired."""
        if spec is not None:
            t = engine.graph.get_task(TaskId(node))
            build_graph_live(spec, t.spec.description, engine, root_id=node, assignee=str(t.assignee), contract_fixed=True)
            return tail([str(k.id) for k in engine.graph.get_active_children(t.id)
                         if str(k.id) not in had.get(node, ())]) if tail else (True, "")
        out, again = made()
        if not out[0] and again is not None:
            raise DraftUnreviewed(out[1], "", node, again)
        return out
    try:
        with engine.drafts.at(held):
            return land(engine, node, act, lambda e, n: verbs.review(e, n), machine_answers(verbs))
    except DraftUnreviewed as no:
        return False, str(no)
    except Unread as no:          # …its review silent so far: the question is asked again after the backoff
        raise no if isinstance(no, Unavailable) else Unavailable(str(no)) from no


def _its_persons(engine, task_id: TaskId) -> "dict | None":
    """A move of the machine's held on this node that its person was asked to answer (`Engine.asks_the_person`): landed
    once every finding is answered, nothing else asked of the node while he has it; one its node's state no longer takes
    is let go. An authoring's landing is its own (`Engine.lands_kept`)."""
    if str(task_id) in engine.authorings.kept:
        return None
    for at in engine.drafts_its_person_answers(task_id):
        with engine.drafts.at(at):
            if engine.open_l2_findings(task_id):
                return {"status": "unproductive", "move": "held", "why": f"{at} waits on its person's answers"}
            try:
                engine.land_a_draft(task_id)
                return {"status": "applied", "move": "land", "why": ""}
            except DraftUnreviewed as no:
                return {"status": "unproductive", "move": "held", "why": str(no)}
            except ValueError as no:
                engine.emit_info("issuer", f"{task_id}: what was held on it no longer lands — {no}")
                engine.drafts.drop(at, f"it no longer lands: {no}", SYSTEM)
    return None


def _the_kept_authoring(engine, task_id: TaskId, verbs: Verbs, spec, request, build) -> dict:
    """An authoring kept on `task_id`, landed again (`build.land`), its machine decomposer answering; a review still
    silent is read again after the backoff (`Unavailable`)."""
    act, keep = authoring(engine, request, task_id, **build)
    try:
        with engine.drafts.read(task_id, True):
            land(engine, task_id, act, lambda e, n: verbs.review(e, n), machine_answers(verbs), spec, keep)
    except DraftUnreviewed as no:
        return {"status": "refused", "move": "land", "why": str(no)}
    except Unread as no:
        raise no if isinstance(no, Unavailable) else Unavailable(str(no)) from no
    return {"status": "applied", "move": "land", "why": ""}


def _review(engine, task_id: TaskId, verbs: Verbs) -> dict:
    """Run the plan's review; applied where it moved the gate."""
    before = engine.stored_review_findings(task_id)
    answered = set((engine.get_critique(task_id) or {}).get("disputes") or {})
    out = verbs.review(engine, str(task_id)) or {}
    # …a review already running answers this question when it lands: no transport failed, so nothing is backed off.
    # Read as one, every plan fix (whose own review starts at once) doubled the wait — 32, 64, 120 min idle on an
    # own-plan root between its fixes, no part started in 4.6 h (GB_sql_database_tnb3ow508, 2026-10-22)
    if out.get("inflight"):
        return {"status": "inflight", "kind": "review"}
    if not out.get("stats"):
        raise Unavailable("no review ran (the model layer did not answer)")
    if failed := unanswered(out["stats"]):
        raise failed
    after = engine.open_l2_findings(task_id)
    # progress = the gate opened, or at least one standing finding is gone (sets, not counts: two
    # closed and two new is movement); a review with no readable verdict, or one that removed
    # nothing, moved nothing — backed off, so a checker that never lands a verdict is asked rarely
    # …and a review that raises again ONLY what was answered in writing is the checker's reading of a plan
    # that changed since, not an issuer that failed to move: counted so, three re-issued children closed a
    # converging AUTO root (critic, 2026-09-27); the dispute that answers it again closes nothing
    moved = after is not None and (not after or before is None or not set(after) >= set(before)
                                   or set(after) <= answered)
    return {"status": "applied" if moved else "unproductive", "kind": "review"}


def what_contact_refuted(engine, task_id: TaskId) -> str:
    """What contact refuted in this node's split, each of the four ways a repair is owed: its FAIL over passing
    children, its FAIL over a settled part not shown holding on its delivery, its order, a child waiting on a producer
    that was cancelled."""
    starved = [f"{k.id} waits on {', '.join(ps)}, cancelled — drop that Dep and cover what it fed another way"
               for k in engine.graph.get_active_children(task_id) if (ps := _cancelled_producers(engine, k))]
    return "\n".join(filter(None, (engine.decomposition_refuted(task_id), engine.contested_parts(task_id),
                                   engine.dep_order_refuted(task_id), *_named_by_blocks(engine, task_id), *starved)))


def _named_by_blocks(engine, task_id: TaskId) -> list[str]:
    """For each child on a refuted cycle, the criteria of its own its BLOCKs from the cycle name — the `items` a
    `split_off` takes, which the refutation's line alone never showed (the BLOCK's reason lives on the edge). None on a
    plan the user handed in, where no such move is the system's."""
    task = engine.graph.get_task(task_id)
    if task is None or users_split(engine.graph, task):
        return []
    return [f"{k.id}'s BLOCK from {', '.join(sorted({p for p, _ in waits}))} names these of its criteria as unable to "
            f"pass before them: {', '.join(sorted(set().union(*waits.values())))} — `split_off` moves them (every "
            f"one its BLOCK names) to a sibling, with their checks, keeping its work"
            for k in engine.graph.get_active_children(task_id)
            if (cycle := cycle_waits(engine, task, k)) and (waits := {w: ns for w, ns in cycle[1].items() if ns})]


def _re_issued(engine, task_id: TaskId, actor: str) -> dict:
    """A node whose move was not read clean offered again as it stands, its work delivered anew (§12.16 ii): no model's to
    decide, its cause on the log; nothing under the stop made with that move."""
    if (ob := unread.blocker(engine.graph, task_id)) is None or engine.stops.paused_with_its_moves():
        return {"status": "gone"}
    engine.revise(task_id, engine.graph.get_task(task_id).spec, AgentId(actor), words=RE_ISSUED + ob["why"])
    engine.emit_info("issuer", f"{task_id}: re-issued by {actor} as it stands — its move's session was not read clean")
    return {"status": "applied", "move": "reassign"}


def _split_round(engine, task_id: TaskId, actor: str, verbs: Verbs) -> dict:
    """The split owed on `task_id`: ONE admissible move, and it is not a judgement — the refine round authors the split
    (SEARCH + the form audit), the same verb a plan question may call; a model turn would only choose it."""
    engine.turn_taken(task_id, True, "split")
    done, why = _refine(engine, engine.graph.get_task(task_id), actor, {"move": "refine"}, "", verbs)
    # …and a round that split nothing moved nothing: backed off, never read as progress (a refine
    # that built no child "applied" twelve times in three seconds, then the node was closed)
    split = done and engine.split_owed(task_id) is None
    if not done:   # …SAID, where it was not: a refused split left root.tr OFFERED 2 h 35 min with no line (tn73sy660)
        engine.emit_info("issuer", f"{task_id}: the split owed here was REFUSED — {why}")
    why = why or ("" if split else "the refine round built no split")
    return {"status": "applied" if split else "refused" if not done else "unproductive", "move": "refine", "why": why}


@system_decides()
@_a_turn
def settle(engine, agents, task_id: TaskId, question: str, actor: str, verbs: Verbs, focus: str = "") -> dict:
    """Answer one question: the review first where the plan has none current, else the issuer's answer,
    and one retry with its refusal quoted — each only while the question is still the one that was asked; `focus`, the
    one plan finding the answer is for (`machine_answers`).
    A node no answer moves is backed off by the sweep (`answer_open_questions`) and ends by its clock. An authoring kept
    on the node — its landing's review silent so far — is landed first, as its machine decomposer answers it."""
    if (kept := engine.lands_kept(task_id) and engine.authorings.kept.get(str(task_id))):
        return _the_kept_authoring(engine, task_id, verbs, *kept)
    if (held := _its_persons(engine, task_id)) is not None:
        return held
    ep = episode(engine.graph.get_task(task_id))
    if not _still_open(engine, task_id, question, ep):
        return {"status": "gone"}
    if question == "unread":
        return _re_issued(engine, task_id, actor)
    if question == "plan" and review_due(engine, task_id):
        return _review(engine, task_id, verbs)
    task = engine.graph.get_task(task_id)
    # …A SPLIT OF THE USER'S PLAN IS NOT THE SYSTEM'S TO REMAKE: where contact refuted it, only its author re-plans it, so
    # its holder says he is blocked
    if question in SPLIT_QUESTIONS and users_split(engine.graph, task):
        # …"refuted" only where contact refuted it: a part closed without a verdict (its bound, a person) leaves the
        # plan unable to go on, which is not the same news (critic over f96e6f8, E)
        said = ("is refuted" if engine.decomposition_refuted(task_id) or engine.dep_order_refuted(task_id) else "cannot go on")
        why = (f"the plan the user gave {said} at {task_id} ({question}: "
               f"{what_contact_refuted(engine, task_id) or QUESTIONS[question]['ask'][:200]}) — only the user re-plans it: "
               f"{REPLAN}")
        return _blocked_itself(engine, task, why)     # …and the person's at once, no model asked (`block_up`)
    if question == "parked" and engine.parking.execution_park_reason(task) and users_criteria(engine.graph, task):
        # …no move of the system's lifts it: the machine executor that cannot go on says so itself
        return _blocked_itself(engine, task, f"{engine.parking.execution_park_said(task)}; {USERS_WAY}")
    if question == "escalation" and (why := _past_its_issuer(engine, task)):
        return _up(engine, task, why)
    if question in ISSUERS_QUESTIONS and not [m for m in moves_for(engine, task, question) if m != "block"]:
        # …what a block carries up said again, where no answer of the system's changes it
        return _up(engine, task, _standing_words(engine, task) if engine.undecided_below(task_id) else
                   f"{task_id}: nothing the system may do answers it")
    if engine.spent(task_id, own := question in SPLIT_QUESTIONS):
        why = f"{FREE_ANSWERS} answers on this split, nothing passed, delivered or heard from a person since"
        if question == "escalation" and engine.undecided_with_its_issuer(task_id):
            why = _undecided_up(engine, task, why)
        return (_blocked_itself if own else _up)(engine, task, f"{task_id} ({question}): {why}")
    if question == "split":
        return _split_round(engine, task_id, actor, verbs)
    if question == "repair" and (out := _cycle_in_hand(engine, engine.graph.get_task(task_id))):
        return out
    # an issuer's question is about the contract against the world — what failed, what blocks — and is answered from
    # contact; the split's questions are the executor's planning over the map
    where = (verbs.place(engine, agents, task_id)
             if verbs and verbs.place and question not in SPLIT_QUESTIONS else None)
    out = issuer_turn(engine, task_id, question, actor, verbs, where=where, focus=focus, refusal=(
        "Its place is past its disk bound, so no next contract runs there: `cancel` with the reason."
        if question == "parked" and engine.parking.execution_park_reason(engine.graph.get_task(task_id)) else
        "" if question in SPLIT_QUESTIONS else refused_on_this_version(engine, task_id, actor)))
    if (out["status"] not in ("applied", "users") and not engine.spent(task_id, own)
            and _still_open(engine, task_id, question, ep)):
        out = issuer_turn(engine, task_id, question, actor, verbs, where=where, focus=focus,
                          refusal=str(out.get("why") or out["status"]))
    # …A DISPUTE A CLOSED PLAN CANNOT ANSWER IS THE USER'S: asked of a model again it was thrown away again, no line said,
    # 29 calls in 27 min (tracker, 2026-11-03)
    if question == "dispute" and out["status"] == "unparsed" and users_plan(engine.graph) and users_criteria(engine.graph, task):
        return _up(engine, task, f"the plan the user gave cannot go on at {task_id}: its executor disputes a check, and only "
                                 f"the user changes a check of that plan: {_his_way(task)}. The dispute: "
                                 f"{str(engine.challenge_reason(task_id) or '')[:300]}")
    return out


def refused_on_this_version(engine, task_id: TaskId, actor: str) -> str:
    """The engine's last refusal of this issuer's move on the node's CURRENT contract, read off the log — handed to its
    next turn, not only to the retry inside one settle: a sweep's first ask started blind, and one refusal (a probe
    rewrite admission refuses) came back 33 times over 180 min while each turn fell back to rejecting the dispute
    (GB_sql_database_tn8rdk788 `value`). A contract installed since (ASSIGN, ACCEPT_CHALLENGE) starts clean. A refusal
    is the role's: one signed by whoever held the issuer role the actor holds now, when it was logged (`issuer_at`: a
    root's issuer moved by a switch of mode or the one-time reading of a stored AUTO project), is the actor's too."""
    log, role = engine.audit_log(), str(actor) == str(engine.graph.issuer_of(task_id))
    for i in range(len(log) - 1, -1, -1):
        e = log[i]
        if str(e.task_id) != str(task_id):
            continue
        if not e.rejected and e.signal in (Signal.ASSIGN, Signal.ACCEPT_CHALLENGE):
            return ""
        if e.rejected and e.error and (str(e.source or "") == str(actor)
                                       or role and str(e.source or "") == str(engine.issuer_at(task_id, i))):
            return f"An earlier {e.signal.name} of yours on this contract was refused: {e.error}"
    return ""


def _ended_by(engine, t, q, e: Exception) -> dict:
    """A settle that raised, said: its move not known yet, or a failed turn."""
    unknown = isinstance(e, Undecided)
    engine.emit_info("issuer", f"{t}: the issuer's move on {q} is not known yet — {e}" if unknown else
                               f"{t}: the issuer turn on {q} FAILED — {type(e).__name__}: {e}")
    return {"status": "undecided", "why": str(e)} if unknown else {"status": "error"}


def answer_open_questions(engine, agents, claim, release, cap, verbs: Verbs, ledger: dict,
                          owed: Optional[dict] = None, ended: Optional[set] = None) -> list[str]:
    """One sweep: each node's open question the SYSTEM answers is taken by ONE thread at a time (a claim
    on the node, released when the answer is in). The ledger keeps, per node generation, how many settles
    moved nothing, how many applied answers in a row left the same question open, and when the node may be asked
    again. A count sets the RATE, never closes: a settle that moved nothing backs off, and so does an answer past
    FREE_ANSWERS that left its question standing (without it a question its own answer brings straight back was asked
    at the model's latency for a whole version). Each version ends by its clock, the node by its issuer's
    act (§12.15 Φ2, Φ3 — "the counters are not finiteness devices"; every count-close measured on AUTO hid the
    engine's own refusals of a correct move, GB_sql_database 2026-10-14/15)."""
    started = []
    now = time.monotonic()
    for task_id, question in _watched(engine, agents, ledger, owed, now):
        task = engine.graph.get_task(task_id)
        actor = system_mover(engine, agents, task_id, question)
        # a revision the machine makes itself must not reset its own backoff — and a new question on the same version
        # owes none of the old one's: a dispute's doubled wait kept the TIMEOUT into ESCALATED from asking the decision
        # for 2 h (series 2 REF 2)
        gen = _asked_key(task, question) if task else f"{task_id}#kept#{question}"   # …a kept root's, not in the graph
        waits, not_before, answers = ledger.get(gen, (0, 0.0, 0))
        if (actor is None or now < not_before or being_split(engine, task_id)
                or not claim(f"q:{task_id}")):
            continue
        started.append(str(task_id))

        def _run(t=task_id, q=question, a=actor, g=gen, w=waits, n=answers):
            out = {"status": "error"}
            with cap:
                try:
                    # …stopped while it waited for its slot: nothing starts, the question asked again after the start
                    out = {"status": "gone"} if engine.stops.paused() else settle(engine, agents, t, q, a, verbs)
                except Unavailable as e:
                    out = {"status": "unavailable", "why": str(e), "limit": e.limit}
                except Exception as e:                  # noqa: BLE001 — a failed turn is not a signal
                    out = _ended_by(engine, t, q, e)
                finally:
                    st, now_ = out.get("status"), time.monotonic()
                    if st not in ("gone", "inflight", "undecided") and ended is not None:
                        (ended.add if (t, q) in open_questions(engine) else ended.discard)(g)
                    # `w` counts the settles in a row no model answered — a transport's failures; any answer ends the
                    # run (an account's limit window left it raised for the rest of a version, every later wait doubled)
                    review = out.get("kind") == "review"
                    if st == "applied":
                        # An answer that left its question open counts toward the rate; a review (the plan's reader,
                        # not an answer to it) and a dispute do not; a question that closed starts the count over
                        counted = not review and (q != "plan" or out.get("move") != "dispute")
                        n = n + counted if (t, q) in open_questions(engine) else 0
                        paced = backoff(n - FREE_ANSWERS - 1) if n > FREE_ANSWERS else 0
                        # …but the plan's READER is owed at once, and the rate is laid AFTER it: an own-plan root's
                        # admitting review waited 32 min behind its issuer's count (GB_c_compiler_tnl51c552,
                        # 2026-10-28); dropped instead of moved, a review rewording its findings after every fix let
                        # fix and review alternate at the model's pace (critic over that fix)
                        wait = ((0 if q == "plan" and review_due(engine, t) else paced) if counted
                                else paced if review else 0)
                        ledger[g] = (0, now_ + wait, n)
                    elif st in UNANSWERED:
                        wait = (engine.stops.stop_wait_s() or min(backoff(w), LIMIT_RETRY_S)) if out.get("limit") else backoff(w)
                        ledger[g] = (w + 1, now_ + wait, n)
                        # …SAID (a failed turn is, above): a parked leaf's issuer met a dead Docker daemon at every ask,
                        # and 40 min passed with not one line in the log (GB_sql_database_tnij0m952)
                        if st == "unavailable":
                            engine.emit_info("issuer", f"{t}: the issuer's turn on {q} was not answered — "
                                                       f"{out.get('why')}; asked again in {wait:.0f}s")
                    elif st in ("inflight", "undecided"):
                        # a review running (started outside this sweep) is the read: the answer's rate is laid after it;
                        # a move not known yet is no answer that moved nothing: asked again only if its question stands
                        ledger[g] = (w, now_ + max(PACE_S, backoff(n - FREE_ANSWERS - 1) if n > FREE_ANSWERS else 0), n)
                    elif st != "gone":
                        # an answer came and moved nothing: one more answer at the model's pace, its wait only past
                        # the free count — the refusal it carries is the next answer's prompt, not a reason to wait
                        n = n + (not review) if (t, q) in open_questions(engine) else 0
                        ledger[g] = (0, now_ + _said_moved_nothing(engine, t, q, st, out, n), n)
                    release(t, redispatch=st == "applied" and q == "dispute")
        threading.Thread(target=_run, daemon=True).start()
    return started
