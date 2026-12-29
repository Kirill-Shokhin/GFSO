"""What each LLM role is handed: the executor's packet for one node (`executor_packet`) or for a scope one session
carries (`scope_packet`, in `scope_order`), and the validator's for a node (`validator_packet`) or a scope
(`scope_validator_packet`) — the contract's criteria, the upstream results, the rework's failed criteria. Text only:
no graph writes, no signals."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Optional

from gfso.config import signed_here
from gfso.core.protocol.procedure import EXACT_READ, EXIT_DECIDES, lands, materialize_inputs, probe_id, run_key, same_probe
from gfso.core.protocol.accounting import DECIDED, left_out_checks, the_systems_run, undecided_why
from gfso.core.types import EXECUTOR_STATES, HOST, INPUTS_TOKEN, Signal, TaskId, Verdict, files_at, set_aside_of
from gfso.core.graph.review import owners_answers
from gfso.critic.runner import reopened, reviews_over
from gfso.engine import Engine
from gfso.past import said_to_serve, start_record
from gfso.core.protocol.fsm import CHALLENGE_FROM
from gfso.engine.audit import rejected_on_current_version
from gfso.executions import execution_of, two_machines
from gfso.workspaces import _unjoined_text, base_of, node_temp


def _executor_inputs(engine, task, ex=None) -> dict:
    """{probe id: a copy of its pinned inputs} for the executor, laid down from the contract outside its place.

    The inputs are part of what will be RUN, so part of the contract the executor is held to (Inv-1); named without
    their contents, the root executor of c_compiler searched the file system for them and read the plan's own copies
    (EVIDENCE_LOG §13.34). The validator still lays its own from the contract, so nothing done to this copy reaches a verdict."""
    criteria = task.spec.criteria
    ex = ex or execution_of(engine, None, task)
    if not any(p.inputs for c in criteria or () for p in (c.check or ())):
        return {}
    with ex.system_writes(at := ex.files.mkdtemp("gfso-check-inputs-", node_temp(engine, task, ex))):
        return materialize_inputs(criteria, at, ex.files)       # …the system's laying: no node's disk growth


def _crit_line(c, dirs: dict) -> str:
    """One criterion as the executor reads it — with the procedure that will decide it.

    Pre-registration means something only if the side being held to it can READ it: the contract says
    what will be RUN, written before the work, so the executor builds against the check rather than
    against its own reading of the criterion."""
    def _probe(p) -> str:
        if p.in_words:
            return f"    - will be checked by — {p.behaviour}: a reader performs «{p.procedure}» on your delivery"
        d = dirs.get(probe_id(c.name, p))
        cmd = p.command.replace(INPUTS_TOKEN, d.as_posix()) if d else p.command
        return (f"    - will be checked by — {p.behaviour}: `{cmd}` → {must_show(p)}"
                + (f" (`{{inputs}}` = {d.as_posix()}: the {len(p.inputs)} file(s) pinned with the check — read them, "
                   f"never write there; the validator lays its own copy from the contract)" if d else ""))
    return "\n".join([f"- **{c.name}**: {c.description}"] + [_probe(p) for p in (c.check or ())])


def _upstream(engine, task, inside=frozenset()):
    """(edge, its producer's label, its producer) for every Dep seam the node consumes from outside `inside` — a
    scope's own seams are its listed nodes. One walk for both roles: the executor reads each producer's delivery,
    the validator checks the seam against it."""
    for e in engine.get_dependencies():
        if str(e.to_id) == str(task.id) and str(e.from_id) not in inside:
            prod = engine.graph.get_task(TaskId(e.from_id))
            yield e, (prod.label() if prod else "?"), prod


def _glue(e) -> str:
    return f" — glue: {e.glue}" if e.glue else ""


def _upstream_lines(engine, task, inside=frozenset()) -> list:
    """The inputs a node consumes — each producer's REAL delivery — from outside `inside` only."""
    return [f"- input from `{e.from_id}` ({name}){_glue(e)}\n  its DELIVER: "
            f"{last_deliver_result(engine, TaskId(e.from_id)) or '(not delivered yet)'}"
            for e, name, _ in _upstream(engine, task, inside)]


def _working_directory(workdir: Optional[str], validating: bool = False) -> str:
    """The one place a role works in. A contract can name a directory too — the harness or a user writes one into the
    goal — and an executor told only "Working directory: <base>" by its contract wrote into the user's base, whose
    uncommitted edits then refused the join while the signed branch lacked them (2026-10-07). The place is the
    system's to say; whatever the contract names is not it. Writing is what the place bounds, not reading: a node's
    place is a checkout of the base as COMMITTED, so the base's committed paths are the same paths here, and what the
    base holds beyond its commits is read there (critics, 2026-10-08: a reader told only "not yours" disputes a
    contract it could fulfil; one told "the same path here" looks for an ignored data file the checkout lacks)."""
    if validating:   # where a validator stands may be the roster's guess (`validator_workdir`): only a node's place,
        # the system's own answer, is asserted — "the delivery is HERE" over a guess drove a false FAIL (critic 3)
        return f"Working directory for your tools: {workdir}\n{checkout_note(workdir)}"
    here = workdir or os.getcwd()
    return (f"Working directory: {here}\nWrite only here and below: this directory is your place in the plan, and the "
            f"plan takes your delivery from it. Any other directory the contract or its statement names you may read, "
            f"never write.\n{checkout_note(here)}")


def snapshot_note(tree: str, built: str, carried: bool) -> str:
    """What a validator run in its own copy of the delivery (`adapters.snapshots`) is told about where it stands — a
    copy of the validation's one build of the tree DELIVER recorded, read by its id; `built`: what that build ran;
    `carried`: whether what it installed outside the tree came with the copy (`ExecutionPort.carries_build`)."""
    return (f"\nThis run has the delivery to itself: {tree} is a checkout of exactly the tree DELIVER recorded — nothing "
            f"the delivery's directory holds besides (ignored or untracked files, build outputs, an environment) is in "
            f"it — built once by the system with {built}, the build the system's checks ran on, copied for this run "
            f"alone{' with what that build installed outside it' if carried else ''}: wherever the contract or the "
            f"report names the delivery's directory, it means this one. It is "
            f"built: build nothing again; the delivery's files are not reached from here. A command of yours that runs only "
            f"a script of its issuer's or your own, using the standard library alone, starts it `python3 -I -S` and names its "
            f"other programs by the system's paths (`/usr/bin/diff`): a Python that reads installed packages runs the hooks "
            f"the build left among them. Run no git command that "
            f"writes (no commit, checkout -b, gc, worktree prune). You "
            f"are still READ-ONLY: change no file the delivery holds — the copy is compared with the delivery before it "
            f"goes, and a committed file that differs is recorded as your edit.\n")



#: the characters of a delivery's patch a validator's packet carries, cut at a line: what one packet reads in its
#: window beside a contract; the `--stat` above it names every file the rest touches, read in the copy
CHANGE_CAP = 40_000


def serves_said(said: dict) -> str:
    """What a delivery's executor says it serves (`past.serves_of`), as its words: the criteria its DELIVER named —
    «not named» where it did not say, «named none» where it said none —, and the commits whose own `Serves:` trailer
    names one. A label, never a verdict: nothing here says a commit serves nothing."""
    named = said["serves"]
    line = ("the executor says it serves: " + (", ".join(named) if named else "none (named none)")
            if named is not None else "the executor does not say what it serves (not named)")
    own = "; ".join(f"{c['commit'][:12]} {c['subject']}: {', '.join(c['serves'])}" for c in said.get("commits") or ())
    return (line + (f"; by a commit's own `Serves:` trailer — {own}" if own else "")
            + (f"; its commits not read ({said['commits_unread']})" if said.get("commits_unread") else ""))


def serves_text(said: dict | None) -> str:
    """The validator's section of what the executor says its delivery serves (`serves_said`): its claim, beside its
    DELIVER report; empty with no DELIVER."""
    return f"## What the executor says this delivery serves — its CLAIM\n{serves_said(said)}\n\n" if said else ""


def change_text(commit: str, base: Optional[str], got: Optional[tuple] = None, why: str = "", said: str = "") -> str:
    """The validator's section of what the delivery changed: the `--stat` and the patch `got` from `base`, the commit
    its node's work was taken at, to `commit`, the one DELIVER recorded (`store.change`), the patch bounded by
    CHANGE_CAP, the cut said where it falls. Measured on three outcome-changing defects an outside critic found under
    green tests (2026-11): handed the criteria and the DELIVER text alone the validator caught one, the property a
    criterion names that its pinned test did not reach; both misses were a scenario no pinned check builds in which
    the CHANGE makes a criterion false, which the critic, handed the diff, attacked. It says WHERE to probe, never what
    the verdict is: a criterion is decided by the behaviour observed (§10.2, V = ⋀ cᵢ), and a requirement the change
    meets or breaks that no criterion writes is read at contact (§8.3 FM-1.f), never here. One line where no
    base is recorded (`past.start_of`) or none is read (`why`) — never a base guessed; `said`, what the record of that
    start says of it (`past.start_record`)."""
    head = "## What this delivery changed — where to probe, not a verdict: a criterion is decided by what you observe\n"
    if not base:
        return (head + f"No commit is recorded where this node's work was taken, so what {commit[:12]} changed is not "
                       f"read: probe the delivery as it stands.\n\n")
    head += f"The record of that start says: {said}.\n" if said else ""
    if got is None:
        return head + f"From {base[:12]}, where this node's work was taken, to {commit[:12]}: not read ({why}).\n\n"
    stat, patch = got
    if len(patch) > CHANGE_CAP:
        patch = (patch[:patch.rfind("\n", 0, CHANGE_CAP) + 1 or CHANGE_CAP]
                 + f"… [the patch is cut here, past {CHANGE_CAP} characters: the stat above names every file it "
                   f"touches — read the rest in your directory]\n")
    return (head + f"From {base[:12]}, where this node's work was taken, to {commit[:12]}, the commit DELIVER "
                   f"recorded:\n```\n{stat.rstrip() or '(no file changed)'}\n```\n```diff\n{patch.rstrip()}\n```\n\n")


def checkout_note(here: Optional[str]) -> str:
    """A node's place checks out its base as committed when the place was made: those paths are here, the rest of the
    base is read there."""
    base = base_of(here)
    return (f"This directory is a checkout of `{base}` as committed when it was made: a path the contract names under "
            f"`{base}` is the same path here. What is not here — uncommitted edits, untracked or ignored files, later "
            f"commits — read in `{base}` if you need it; nothing is ever written there.\n" if base else "")


#: Said once over what the system observed of a place before the session (`observe.observe_place`).
_OBSERVED = ("Before this session the system ran each check pinned to your criteria once, in a copy of your place exactly "
             "as it stands, in the criteria's order, with no build step first: a check over a program the tree has not "
             "built, or built from older sources, shows that and not your work. It is an observation, not a verdict — "
             "the validator builds as it needs and decides. It does not cover what the validator runs beyond these "
             "checks: the parts' own pinned checks, what it explores. Use it "
             "to see where the work stands; confirm with your own run before you deliver. An EXACT check is the "
             "exception: the system runs it again itself, the same way, on a fresh copy of your delivery, and an "
             "output other than its pin fails its criterion whatever the validator says — one that cannot print its "
             "pin on correct work (it does not build what it runs, reads state it does not create) is a pin to "
             "CHALLENGE, not to work around.\n")


#: Said in every executor packet, the first round included: offered only in rework sections, the move was never made —
#: a pin missing `-lm` travelled 24 min as BLOCK + 4 tech reports, 0 CHALLENGE in the row (GB_sql_database_tnkid4876,
#: docs/notes/OWN_PLAN_REPLANNING_MOVES.md; §11.3)
CHALLENGE_WHEN = ("\n## When the contract itself is wrong — CHALLENGE\n"
                  "Call `signal` with CHALLENGE, its `reason` naming the criterion by its exact name, or the check by its id, and the defect, the moment contact shows THIS "
                  "contract cannot be met as written: a pinned check that cannot pass on correct work (it does not "
                  "build or link as written, reads an input that is empty or absent, demands what the contract "
                  "contradicts), a criterion no procedure can decide. Its size is none of these: work larger than one session is worked, "
                  "the next session continuing from your tree and your note. An accepted "
                  "challenge installs a corrected contract and you work to that; a rejected one returns the work "
                  "unchanged. A BLOCK leaves the pin as it is, and a `tech_report` goes to the system's maker, not to "
                  "your issuer: neither repairs this contract.\n")


def observed_lines(rows: list) -> str:
    """One line per observed check, by its criterion and command (the criteria above carry the rest): printed what it
    must show, or how it ended and the tail of what it printed, or why it gave nothing — and ONE line where none
    passed and every one ended the same way, the shape of a place with nothing built yet (every turn re-reads them)."""
    if len(rows) > 1 and not any(r.get("matched") for r in rows) and len(
            {(r.get("note"), r.get("rc"), r.get("out")) for r in rows}) == 1:
        r = rows[0]
        return (f"- none of the {len(rows)} checks shows what it must; each "
                + (r["note"] if r.get("note") else f"ended exit {r.get('rc')}, printing «{_flat(r.get('out'))}»") + "\n")

    def _one(r) -> str:
        head = f"- **{r['criterion']}** `{r['command']}` → "
        if r.get("note"):
            return head + r["note"]
        return head + (("exited 0 as it must" if r.get("decided") == "exit" else "printed what it must show")
                       if r.get("matched") else
                       f"exit {r.get('rc')}, printed «{_flat(r.get('out'))}»"
                       + (" — the system's own run of this EXACT check does not match its pin" if r.get("exact") else ""))
    return "".join(_one(r) + "\n" for r in rows)


def as_shown(expect) -> str:
    """A pinned expectation on one line, its lines joined by ⏎ — written raw, an expectation of two lines split the
    packet's line: "must show: ERR" and a stray "(+ " under it, read by executor, validator and issuer as ERR alone
    (sql rows, 2026-10-27: an issuer's dispute round, six tech reports, citations of "ERR" as the expectation)."""
    return " ⏎ ".join(str(expect or "").splitlines())


def must_show(p, seen: Optional[dict] = None) -> str:
    """What a pinned check must show, as EVERY reader of it is told — executor, validator, issuer: one rendering, or one
    check is read by two rules. Shown only "must show", a validator read an exact pin as a substring and failed what the
    system had matched (gf-cc pp-rest, six rounds), and its executor, told no comparator either, disputed the FAIL eight
    times against an issuer who ruled by it (same node, the next build)."""
    # …a run says it held or did not only where it decided (`the_systems_run`): a program the place lacks is undecided,
    # and a text bash could not parse held nothing, whatever a line before its refused one printed
    seen = seen if the_systems_run(p, seen) == DECIDED else None
    failed = bool(seen) and seen.get("matched") is False
    if p.by_exit:
        return EXIT_DECIDES + (
            "\n      (The system ran it on this delivery: it exited 0 — decided, it holds)" if (seen or {}).get("matched")
            else f"\n      (The system ran it on this delivery: it exited {seen.get('rc')}, printing "
                 f"«{_flat(seen.get('out'))}» — it does not hold)" if failed else "")
    return f"must show: {as_shown(p.expect)}" + _validated_as(p, seen, failed)


def _validated_as(p, seen: Optional[dict], failed: bool) -> str:
    """Of an EXACT pinned check: that it is one, how its output is compared (`EXACT_READ`); of any — to its validator —
    what the system's own run of it on this delivery observed (`validate._observe_pins`)."""
    if not p.exact:
        # …the record's one reading (`the_systems_run`): a run that printed nothing failed it as well, so it is said
        return (f"\n      (The system ran it on this delivery: its output shows that — it printed «{_flat(seen.get('out'))}».)"
                if (seen or {}).get("matched") and seen.get("printed") else
                f"\n      (The system ran it on this delivery: it printed «{_flat(seen.get('out'))}», no part of "
                f"that — it does not hold.)" if failed else "")
    ran = ("" if not seen else " The system ran it on this delivery: it MATCHED — decided, it holds"
           if seen.get("matched") is True else
           f" The system ran it on this delivery: it printed «{_flat(seen.get('out'))}», not that — it does not hold"
           if failed else "")
    return f"\n      (EXACT: the whole output, compared with {EXACT_READ}.{ran})"


def _flat(out) -> str:
    return " ⏎ ".join((out or "").splitlines()) or "(nothing)"


def _observed_section(rows: list, heading: str = "##") -> str:
    return f"\n{heading} Your place as the system found it\n{_OBSERVED}{observed_lines(rows)}" if rows else ""


def executor_packet(engine, task, workdir: str | None, unjoined: list = (), seen: dict | None = None,
                     lost: list = (), ex=None) -> str:
    """The executor's self-contained contract (it has no graph access): spec + criteria + upstream
    inputs (the REAL delivered outputs it consumes) + ACCEPTED_RISKS + rework feedback if any + what its pinned checks
    printed on its place before the session (`seen`, `observe.observe_place`). `ex`: the execution its session began in."""
    tid = str(task.id)
    dirs = _executor_inputs(engine, task, ex)
    crits = "\n".join(_crit_line(c, dirs) for c in task.spec.criteria) or "- (none)"
    ups = _upstream_lines(engine, task)
    # THE OTHER NODES OF THIS PLAN, by id. The packet listed only DECLARED upstream deps, so an
    # executor blocked on work a SIBLING owns had no id to name — and `blocker_task_ids`, the field
    # that records a DISCOVERED dependency and feeds q_Dep, stayed empty. Measured twice on
    # 2026-08-21: a README node spawned into an empty directory and blocked in prose ("workdir is
    # completely empty"), and a packaging node needed a `__main__.py` another child was writing. Both
    # were real Dep edges the plan never declared, and both went unrecorded because whoever
    # discovered them had nothing to point at.
    sibs = []
    parent = engine.graph.get_parent(task.id)
    for k in (engine.graph.get_active_children(parent.id) if parent is not None else ()):
        if str(k.id) != tid:
            sibs.append(f"- `{k.id}` ({k.label()}) — {k.state.name}")
    negl = "\n".join(f"- {n.item}" for n in set_aside_of(task))
    rework = _rework_section(engine, task)
    return (f"# Your node: {tid} — {task.spec.name}\n\n{task.spec.description}\n\n"
            f"## Criteria (your ENTIRE obligation; each must really hold)\n{crits}\n\n"
            f"## Inputs (upstream deliveries you consume — use the REAL outputs, no stubs)\n"
            f"{chr(10).join(ups) or '- none'}\n\n"
            f"## ACCEPTED_RISKS (declared plan assumptions — do not gold-plate against these)\n"
            f"{negl or '- none'}\n\n"
            f"## The other nodes of this plan — NOT your work, and you must not do it\n"
            f"They are here for one reason: if you cannot proceed because something one of them owns "
            f"does not exist yet, call `signal` with BLOCK and NAME it in `blocker_task_ids`. That "
            f"is a real dependency the plan did not declare, and naming it is what records it.\n"
            f"{chr(10).join(sibs) or '- none'}\n{CHALLENGE_WHEN}{rework}{answered_challenges(engine, task)}{answered_blocks(engine, [task])}{open_dispute(engine, task)}"
            f"{_observed_section((seen or {}).get(tid, []))}{_unjoined_text(unjoined)}{_not_there_text(lost)}{_last_delivery_text(engine, [task])}\n"
            + _working_directory(workdir))


def _not_there_text(lost: list) -> str:
    """The joined parts whose own change is no longer all there in this session's tree (`parts_not_there`)."""
    if not lost:
        return ""
    return ("\n## Parts whose work is no longer all in your tree\n"
            "Each part below joined your tree, and some lines its delivered change added are gone or changed in your "
            "committed tree. The commit that last changed each file is named: a later part's or your own deliberate "
            "edit, or a merge that lost them. Check which before you deliver; the part's own change is shown by the "
            "command beside it.\n"
            + "".join(f"- `{x}` — `git diff {a[:12]} {b[:12]}`: "
                      + "; ".join(f"`{f}` (last changed by {by.get(f) or 'a commit not found'})" for f in files) + "\n"
                      for x, files, a, b, by in lost))


def _rework_section(engine, task) -> str:
    """What failed on this node's contract and why — the order to fix it, or the history a new version keeps."""
    rework = ""
    if engine.in_rework(task):
        failed = next((list(a.failed_criteria) for a in reversed(engine.audit_log(task.id))
                       if a.signal == Signal.FAIL and not a.rejected and a.failed_criteria), [])
        # …WITH WHY: the validator's evidence and the probes that refuted each one. Names alone sent the executor
        # back to its packet's own checks, which were green, and it re-delivered the unchanged file (2026-09-27)
        through = _failed_through_parts(engine, task, failed)
        own = [f for f in failed if f not in through]
        rework = (f"\n## REWORKING (iteration {task.iteration})"
                  + (" — the validator FAILED these criteria; fix exactly them.\n" + _why_it_failed(engine, task, own)
                     if own else "\n")
                  + (_through_parts_text(through) if through else "") + _issuers_fails(engine, task, False)
                  + _handover(engine, task))
        # …and, where the same criteria failed every round, the other route (§12.4): the frontier says it at the agent
        # door; a system executor saw only "fix exactly them", and its node was split before it could challenge
        if stuck := engine.stuck_on(task.id):
            rework += (f"\n{', '.join(stuck)} failed in each of the last {engine.CONTRACT_SUSPECT_ROUNDS} rounds. If "
                       f"it cannot be met AS WRITTEN, call `signal` with CHALLENGE naming it and why, instead of "
                       f"delivering against it again.")
    elif (last := next((a for a in reversed(engine.audit_log(task.id))
                        if a.signal == Signal.FAIL and not a.rejected and a.failed_criteria), None)):
        # A new version (an escalation's re-ASSIGN, a raised bound) re-validates nothing by itself: that
        # FAIL is settled on the earlier version, so it is history here, not a rework order — but an
        # executor resuming without it restarts blind on the criteria that already failed once, and the next
        # PASS still re-runs every probe that refuted them.
        # …of a criterion still carried, and only while something of it binds the next PASS (`rework_findings`)
        binding = {c for c, ev, cmds in engine.rework_findings(task.id) if ev or cmds}
        if still := [f for f in last.failed_criteria if f in {c.name for c in task.spec.criteria} and f in binding]:
            rework = ("\n## An earlier version of this contract was FAILED on these criteria, which it "
                      "still carries — the delivery must meet them (observed on that version):\n"
                      + _why_it_failed(engine, task, still))
    return rework


def _failed_through_parts(engine, task, failed: list) -> dict:
    """{criterion: [its parts]} for the failed criteria the standing FAIL of this whole cited only because a part
    they are mapped to failed (Thm 1; Inv-3: a FAIL names criteria) — as recorded when that FAIL was signed, never
    inferred: a FAIL of another origin (a holder's, by hand) is read as what it is."""
    return {c: ks for c, ks in engine.failed_through_parts(task.id).items() if c in failed}


def _through_parts_text(through: dict) -> str:
    """The rework order for a whole failed by its parts: nothing of its own to fix; re-delivered with them."""
    kids = sorted({k for ks in through.values() for k in ks})
    return (f"It FAILED through its part(s) {', '.join(f'`{k}`' for k in kids)}: a whole is not attained while a "
            f"part fails (Thm 1). Its own check PASSED the criteria below, which it carries through those parts: "
            f"nothing of the whole's own is to fix for them. It is re-delivered once those parts have PASSED, over "
            f"the result as it then stands — a report on it before that is held back.\n"
            + "".join(f"- {c} (through {', '.join(f'`{k}`' for k in ks)})\n" for c, ks in through.items()))


def _why_it_failed(engine, task, failed: list) -> str:
    """Per failed criterion, what the validator observed on the delivery it FAILed and the probes it observed that
    through, each as written (Inv-3): that validator's claim on that delivery (§12.8), no order beyond the criterion."""
    why = {c: (ev, cmds) for c, ev, cmds in engine.rework_findings(task.id)}
    out = [("The validator's probes are not the checks above. They are what it observed on your last delivery: run "
            "them before you deliver; what it observed says which still fail. Each is ONE instance: the criterion is "
            "what must hold, and the next validation decides it afresh on the new delivery. A probe that asks for "
            "what the criterion as written does not — another node's scope, a requirement no criterion of yours "
            "states — is a dispute over what that criterion asks: change the result, or call `signal` with CHALLENGE "
            "naming the criterion, the reading the FAIL applied and the words of the criterion that do not state it "
            "(rejected, you rework); BLOCK is for another node's output you really need.")]
    settled = engine.rework_settled(task.id)
    for f in failed:
        ev, cmds = why.get(f, ("", []))
        out.append(f"- {f}" + (f"\n  what it observed: {ev}" if ev else "")
                   + (f"\n  settled, NOT demanded — the next PASS does not run them (a pinned probe since withdrawn):"
                      + capped([f"[{i}]" for i in settled[f]], "settled probes", list_key(engine, task.id, f, "settled"))
                      if settled.get(f) else "")
                   # …AS WRITTEN: a program of several lines one-lined is a command no shell runs (critic, 2026-09-27)
                   + capped([f"probe: `{cmd}`" for cmd in cmds], "refuting probes",
                            list_key(engine, task.id, f, "probes")))
    return "\n".join(out) + "\n"


#: Lines of one list — a failed criterion's refuting probes — a packet shows in its text; the

#: whole list is in a file it names. Every one inline, a root's 1,414 findings and 1,152 probes made its packet ~250k
#: tokens and every executor and consent session died `prompt_too_long` (GB_sql_database_tmxu0n436, 2026-10-15).
SHOWN_FINDINGS = 20


def list_key(engine, task_id, *parts, at: Optional[str] = None) -> str:
    """The file a capped list goes to: one per engine — two projects' roots are both `root`, and two runs of one task
    would overwrite each other's lists — per node, criterion and kind; in the temp of the node's place, so the session
    it is named to reads it and no other node's does (`node_temp`) — or under `at`, where the reader is a validator, which
    holds nothing of the node's temp (`PlaceContainer._mounts`)."""
    name = "-".join(map(str, (os.getpid(), id(engine), task_id, *parts)))
    return str(Path(at or node_temp(engine, engine.graph.get_task(task_id))) / "gfso-lists"
               / (re.sub(r"[^\w.-]+", "_", name)[:120] + ".md"))


def capped(lines: list, what: str, key: str) -> str:
    """`lines`, each one line of text: the first SHOWN_FINDINGS inline and, where there are more, every one — those too —
    in the file `key` names (`list_key`: outside the place, where the reader runs; rewritten each build), so none is
    withheld and the text fits a window."""
    text = "".join(f"\n  {x}" for x in lines[:SHOWN_FINDINGS])
    if len(lines) > SHOWN_FINDINGS:
        path = Path(key)
        files_at(key).write_bytes(key, "".join(f"- {x}\n" for x in lines).encode("utf-8"))
        text += (f"\n  … and {len(lines) - SHOWN_FINDINGS} more {what} — all {len(lines)}, one per line with its id, in "
                 f"{path.as_posix()}: grep it for what you need, do not read it whole")
    return text


def scope_order(engine, members: list) -> list:
    """The scope's nodes in the order they are built: every part before the whole it composes into, every Dep
    producer before its consumer — a node is listed once all it waits on inside the scope is."""
    ids = {str(m.id) for m in members}
    deps = [(str(e.from_id), str(e.to_id)) for e in engine.adopted_dependencies() if str(e.from_id) in ids]
    waits = {str(m.id): {str(k.id) for k in engine.graph.get_active_children(m.id)} | {f for f, t in deps if t == str(m.id)}
             for m in members}
    order, done, rest = [], set(), list(members)
    while rest:
        # a cycle the plan gate refuses cannot reach here; were it to, the rest keep their listed order
        m = next((m for m in rest if waits[str(m.id)] <= done), rest[0])
        order.append(m)
        done.add(str(m.id))
        rest.remove(m)
    return order


def _scope_node_block(engine, i: int, t, top, inside: frozenset, seen: dict | None = None, ex=None) -> str:
    """One node of a scope session's packet: its contract, its inputs from outside the scope, its rework, what its
    checks printed on the scope's place before the session."""
    parent = engine.graph.get_parent(t.id)
    role = "the scope's top — the whole" if str(t.id) == str(top.id) else f"a part of `{parent.id}`"
    head = f"## {i}. `{t.id}` — {t.spec.name} ({role})\n\n{t.spec.description}\n\n"
    if t.state.name not in EXECUTOR_STATES:
        return head + f"Already {t.state.name}: delivered earlier — listed for context, not yours to redo.\n"
    ups = "\n".join(_upstream_lines(engine, t, inside)) or "- none"
    negl = "\n".join(f"- {n.item}" for n in set_aside_of(t)) or "- none"
    dirs = _executor_inputs(engine, t, ex)
    crits = "\n".join(_crit_line(c, dirs) for c in t.spec.criteria) or "- (none)"
    return (head + f"### Criteria of `{t.id}` — its ENTIRE obligation; the scope's validation runs each\n"
            f"{crits}\n\n"
            f"### Inputs from outside your scope (the REAL outputs, no stubs)\n{ups}\n\n"
            f"### ACCEPTED_RISKS (declared plan assumptions — do not gold-plate against these)\n{negl}\n"
            f"{_rework_section(engine, t)}{answered_challenges(engine, t)}{open_dispute(engine, t)}"
            f"{_observed_section((seen or {}).get(str(t.id), []), '###')}")


#: what is said of a node's last delivery — `reports` held it, or handed it in; its validation built it
#: (`validate._validation_pass`) — the latest per node deciding. A hold is the record's, for its issuer
#: (`issuer._what_happened`): the executor read it as its call's answer, and no packet says it again
HELD, DELIVERED, BUILT, UNCOPIED = ("delivery held — ", "executor DELIVERED", "the validation's build — ",
                                    "the validation's copy — ")
#: …and of a session that ended by itself with nothing on the log, for the issuer (`issuer._what_happened`)
UNMOVED = "the session ended with nothing moved — "
#: the heading each is said to the executor under; a hand-in is said under none
_HEADS = {BUILT: "How the validation built your last delivery before any check ran — DELIVER's `build` when given (\"\" = "
                 "nothing to build), else `make` where the tree has a Makefile at its root, else nothing",
          UNCOPIED: "Your last delivery FAILED unvalidated: no copy of the tree DELIVER recorded could be made for its "
                    "validation, so no check ran — lift this before you deliver again"}


def _last_delivery_text(engine, nodes: list) -> str:
    """The validation's word on the last delivery of each of `nodes` — how it built it and, where that failed, its output
    —, said to the executor: a verdict on a delivery, not an answer to one. Whether a DELIVER was handed in is its own
    call's answer, read in its turn; a second channel saying it is what the author refused («любой исполнитель должен сам
    уметь понимать сдал он в систему или нет»)."""
    last: dict = {}
    for r in engine.pipeline_log():
        tid, _, said = str(r.get("message", "")).partition(": ")
        if said.startswith((DELIVERED, BUILT, UNCOPIED)):
            last[tid] = said
    out = ""
    for p, head in _HEADS.items():
        if lines := [f"- `{t.id}`: {last[str(t.id)][len(p):]}" for t in nodes if last.get(str(t.id), "").startswith(p)]:
            out += f"\n## {head}\n" + "\n".join(lines) + "\n"
    return out


def scope_packet(engine, top, order: list, workdir: str | None, unjoined: list = (), seen: dict | None = None,
                  lost: list = (), ex=None) -> str:
    """The scope session's contract: every node of the scope in build order, each with its criteria as the
    checklist its validation runs, its inputs from outside the scope and its rework feedback — and the plan's
    nodes outside the scope, to name when blocked on one."""
    inside = frozenset(str(m.id) for m in order)
    parent = engine.graph.get_parent(top.id)
    others = "\n".join(f"- `{k.id}` ({k.label()}) — {k.state.name}"
                       for k in (engine.graph.get_active_children(parent.id) if parent is not None else ())
                       if str(k.id) not in inside) or "- none"
    return (f"# Your scope: {top.id} — {top.spec.name}\n\n"
            f"You hold the {len(order)} nodes below as ONE piece of work. Build them in the order listed — "
            f"the parts before the whole they compose into, a producer before its consumer — and signal on "
            f"each node that is yours to do, `task_id` naming it.\n\n"
            + "\n".join(_scope_node_block(engine, i, t, top, inside, seen, ex) for i, t in enumerate(order, 1))
            + f"\n## The other nodes of this plan — NOT your work, and you must not do it\n"
            f"If you cannot proceed because something one of them owns does not exist yet, BLOCK the node "
            f"that needs it and NAME it in `blocker_task_ids`.\n{others}\n{CHALLENGE_WHEN}{answered_blocks(engine, order)}{_unjoined_text(unjoined)}{_not_there_text(lost)}{_last_delivery_text(engine, order)}\n"
            + _working_directory(workdir))


#: The one optional field every role's answer carries for a TECH REPORT (`Engine.tech_report`): said small, so it is
#: used where the system itself leaves no honest move, not as a second place for complaints about the task. Opened with
#: "Leave it out: that is the normal answer", it was left out by every role of all 8 smokes of 2026-10-25, the joins
#: executor among them, who met three of the cases below in one node (GB_sql_database_tngo2o700 root.joins).
TECH_REPORT = {"type": "string", "description":
               "Usually absent: it moves nothing in this run, it goes to the system's maker, and \"no defect found\" "
               "is no report. One line, when the SYSTEM, not the task, left you no honest move — you re-deliver an "
               "unchanged result because the fix lies in another node's file; a "
               "tool cannot run; an answer ignored what you showed. A defect of THIS task's contract — a pinned check "
               "that cannot pass on correct work, a criterion that cannot be decided — is no tech report: it is the "
               "executor's CHALLENGE, which the task's issuer answers."}


def file_tech_reports(engine: Engine, report, role: str, actor: str, task_id) -> None:
    """Every tech report a role's answer carries — at its top and in each node entry of a scope's report — filed."""
    nodes = report.get("nodes") if isinstance(report, dict) else None
    for r in [report] + list(nodes if isinstance(nodes, list) else ()):
        if isinstance(r, dict) and str(r.get("tech_report") or "").strip():
            engine.tech_report(r["tech_report"], role, actor, r.get("task_id") or task_id)


def owed_probes(engine: Engine, task, crits, parts: Optional[dict] = None) -> list:
    """[(criterion, [(probe id, what to show)…])] — what validating `crits` of `task` OWES, criterion by criterion: its
    pinned probes and the pinned probes of the DONE parts it rests on — the list the system runs on the delivery
    (`validate._observe_pins`) and the packet shows its rows by.

    A part's probe is owed ONCE, under the first criterion resting on it: one observation serves every criterion on
    it (`accounting.part_credit`) — and not at all where the same probe is already owed, the whole's own or another
    part's (`procedure.same_probe`): a copy owed again was the same command run two or three times under ids a weak
    validator mixed, and a whole's functional checks copied into a part landed under its first criterion, "build and
    hygiene", where the validator read them as out of scope (the sql root, 2026-10-27: six ⊥ validations of one sound
    delivery). What to show is a (criterion, probe, is a part's) triple. THE one enumeration the packet writes out.
    `parts`: the parts' procedure a run runs (`ValidationClaim.parts`); none, the node's standing now."""
    parts = engine.parts_procedure(TaskId(str(task.id))) if parts is None else parts
    shown = {same_probe(p) for c in crits for p in (c.check or ())}
    out = []
    for c in crits:
        own = [(probe_id(c.name, p), (c, p, False)) for p in (c.check or ())]
        mine = [(probe_id(pc.name, p), (pc, p, True)) for pc in parts.get(c.name, ()) for p in (pc.check or ())
                if p.pins and same_probe(p) not in shown and not shown.add(same_probe(p))]
        out.append((c, own + mine))
    return out


def _how_to_observe(run: Optional[str], cmd: str, seen: Optional[dict] = None) -> str:
    """What a validator is told of a pin, by the system's run of it (`seen`, read by `accounting.the_systems_run`): a pin
    the system RAN is handed as that run, never as a command to run — told «need not be run again» under «run every
    pinned probe», a validator re-ran an 11-minute suite the system had just run (11-27). One the system's run did not decide is ⊥ on the
    record whatever the role runs (N7). Only with no system run at all is the role the instrument."""
    if run is None and seen:
        return (f"`{cmd}` — NOT DECIDED by the system's run on this delivery ({undecided_why(seen, cmd)}): its "
                f"criterion is undecided on the record whatever you run")
    if run is None:
        return f"run `{cmd}`"
    return f"the system RAN `{cmd}` on this delivery — read its outcome below; never run it again"


def _in_words(pid: str, p) -> str:
    """A reader's check as its validator is handed it (`Probe.in_words`): a procedure to perform, observed only by an
    observation naming it — by its id, or by its behaviour exactly — that says it held (`accounting.performed`)."""
    return (f"PINNED PROCEDURE [{pid}] — {p.behaviour}: {p.procedure} → perform it, and give it its own observation "
            f"with `id: \"{pid}\"` (or keyed by exactly «{p.behaviour}») and `held: true` only if you performed it and "
            f"it held, `held: false` only if you performed it and it did not hold: a command of your own and what it "
            f"printed — no pinned check's run stands for it; one you could not perform has no `held` and its criterion "
            f"is `undecidable`, never failed")


def label(n: int, p) -> str:
    """What a validator on this host is told of a check whose node no chat accepted here: a number and its digest — a
    criterion's name and a node's id are free text, and this reader has a shell."""
    return f"#{n} {run_key(p)[:12]}"


def _criteria_text(engine: Engine, task, crits, workdir: Optional[str] = None, seen: Optional[dict] = None,
                   parts: Optional[dict] = None) -> str:
    """The criteria the validation decides, each with what the system ran of the pins it rests on and what that
    printed, and the checks in words it performs. `seen`: {(node, probe id): the
    system's own run of it on this delivery} (`validate._observe_pins`); `parts`: the parts' procedure that run runs."""
    tid = str(task.id)
    # THE PROCEDURE EACH CRITERION PINS, handed over as part of the contract, as the system ran it on this delivery: the
    # validator reads those rows and runs none of them (A1/§2, Inv-1 §12.3) — and the pinned procedure of every DONE part,
    # under the criterion of this node it rests on: a part's PASS was on its own delivery, and this one may have
    # rewritten it (`validation.parts_procedure`)
    _parts = engine.parts_procedure(TaskId(tid)) if parts is None else parts
    owed = owed_probes(engine, task, crits, _parts)
    shown_under = {pid: c.name for c, items in owed for pid, _ in items}
    # …those whose node is not placed on this host, which validates (`validate.APART`), each by its label alone
    apart = {pid: label(n, p) for n, (pid, p) in enumerate(((pid, x[1]) for _, items in owed for pid, x in items
                                                           if ((seen or {}).get((tid, pid)) or {}).get("apart")), 1)}

    def _probe_line(c, p, part: bool = False) -> str:
        pid = probe_id(c.name, p)
        if pid in apart:        # …whether it held, never its text nor what it printed (`validate._run_in_the_container`)
            o = seen[(tid, pid)]
            return (f"    - {'PART’S ' if part else ''}CHECK [{apart[pid]}] — run in the project's container over this delivery: "
                    + ("HELD" if o.get("matched") is True else "NOT HELD" if o.get("matched") is False else "not run, undecided")
                    + ": nothing of it to run, perform or report here")
        if p.in_words:      # …never run by the system: performed by the validator
            return f"    - {'PART’S ' if part else ''}{_in_words(pid, p)}"
        s = (seen or {}).get((tid, pid))
        return (f"    - {'PART’S ' if part else ''}PINNED CHECK [{pid}] — {p.behaviour}: "
                f"{_how_to_observe(the_systems_run(p, s), p.command, s)} → {must_show(p, s)}"
                + ("\n      (the part it belongs to passed its own validation on an earlier delivery; its result now "
                   "stands inside THIS delivery, and every criterion resting on it reads this one row)" if part else ""))

    def _crit_block(c, items) -> str:
        # …A SEAM CRITERION ANSWERED IN ITS OWN ENTRY: reported only under a free-text note it had no verdict, and the
        # report was refused (AUTO coreutils, 2026-10-10)
        lines = [f"- **{c.name}**: {c.description}"] + (
            ["    - (a SEAM criterion: give it its OWN `per_criterion` entry under this exact name, observed over the "
             "producer's real output)"]
            if c.depends_on else [])
        # …a landing's settled checks that held are one line: hundreds, each decided by the system's own row of it
        again_held = {pid for pid, (pc, p, part) in items if part and lands(pc)
                      and (s := (seen or {}).get((tid, pid)) or {}).get("matched") is True and the_systems_run(p, s)}
        lines += [_probe_line(*x) for pid, x in items if pid not in again_held]
        lines += [f"    - the system ran {len(again_held)} more check(s) settled nodes of the plan pin, on this delivery: "
                  f"each holds, nothing of them to run or report"] if again_held else []
        lines += [f"    - {n} more settled check(s) are left out, each by its decomposer's act or as the record of a past "
                  f"measurement: said in the record"] if (n := len(left_out_checks(_parts, c.name))) else []
        # A PART'S PROBE SHOWN UNDER ANOTHER CRITERION serves this criterion too: one observation of it, one row
        again: dict = {}
        for pid in dict.fromkeys(probe_id(pc.name, p) for pc in _parts.get(c.name, ()) for p in (pc.check or ()) if p.pins):
            if (at := shown_under.get(pid)) not in (None, c.name):
                again.setdefault(at, []).append(apart.get(pid, pid))
        lines += [f"    - rests also on the PART’S PINNED CHECKS shown under **{at}**: {', '.join(ids)} — the same "
                  f"observation serves this criterion" for at, ids in again.items()]
        return "\n".join(lines)

    return "\n".join(_crit_block(c, items) for c, items in owed) or "- (none)"


def _scratch_note(scratch: Optional[str]) -> str:
    """Where the validator may write — a fresh scratch of its own, never the delivery."""
    return (f"A private scratch directory, fresh for THIS validation: {scratch}\n"
            f"When you run pytest, pass `-p no:cacheprovider`: its cache directory would "
            f"otherwise be written INTO the delivery, which is the one thing you must not do.\n"
            f"WRITE NOTHING INTO THE DELIVERY. Fixtures, sample inputs, temporary outputs and any "
            f"copy you make go in that scratch — the working directory belongs to the executor, "
            f"and files you leave there become part of what the next validator sees (measured: a "
            f"120 MB fixture and a stray CSV left behind in a delivered tree). Read and RUN "
            f"anything you like in place; create nothing.\n" if scratch else "")


@dataclass(frozen=True)
class Handed:
    """WHAT A VALIDATION SHOWS OF ONE NODE, READ ONCE as it claims it (`handed`; `ValidationClaim.handed`): its version, the
    delivery it validates and what its sender said of it, and what the record holds of earlier ones. Never asked of the engine
    again: its checks run for minutes, the node may be re-issued and delivered from the container meanwhile, and asked after
    them a session's words were in the packet of this host's validator, its commit and build command what it would run."""
    task: object
    #: (tree, commit, build) of the delivery (`Engine.delivered`), where the log holds its DELIVER, its report
    delivered: Optional[tuple]
    at: int
    report: Optional[str]
    #: (the commit its work was taken at, what the system said of it), what its sender says it serves
    start: tuple
    serves: Optional[dict]
    #: the refused report standing on it; the criteria an earlier delivery FAILED, None: none did; its issuer's own FAILs
    refused: dict
    failed: Optional[tuple]
    fails: tuple
    #: its own Level-2 review and its split parent's
    reviews: tuple


def handed(engine: Engine, task_id) -> Handed:
    """`Handed` of the node as it stands — of one moment (`Graph.one_reading`)."""
    tid = TaskId(str(task_id))
    with engine.graph.one_reading():
        task, delivered, rec = engine.graph.get_task(tid), engine.delivered(tid), engine.get_exec_verdict(tid) or {}
        failed = rec.get("verdict") == Verdict.FAIL and engine.current_exec_verdict(tid) is None
        return Handed(task, delivered, engine.graph.audit.last_at(tid, signal=Signal.DELIVER), last_deliver_result(engine, tid),
                      start_record(engine, tid), said_to_serve(engine, tid, delivered[1]) if delivered else None,
                      engine.refused_report_for_this_delivery(tid) or {}, tuple(rec.get("failed_criteria") or ()) if failed else None,
                      tuple(engine.issuers_fails(tid)), reviews_over(engine, task) if task is not None else ({}, {}))


def closed_list(engine: Engine, ex) -> bool:
    """Is what a validator running in `ex` is handed A CLOSED LIST — this host's, in a project that has a container, for it has
    a shell here? Asked of where the validation runs, never of the node, whose next version may stand elsewhere by now: the versions in force a chat here accepted, the delivery, of any other node a label and whether it held, the
    names of the criteria an earlier report or FAIL left, the words of a FAIL whose row proves a chat here signed it. Nothing a review, a critique, a
    turn or a session wrote: that is the issuer's, at his verdict step (`frontier`)."""
    return ex.files is HOST and two_machines(engine)


def _of_its_own(task, names) -> list:
    """Those of `names` that are criteria of `task`'s version in force."""
    return [c.name for c in task.spec.criteria if c.name in set(names or ())]


def _issuers_fails(engine: Engine, task, validating: bool, closed: bool = False, read: Optional[Handed] = None) -> str:
    """The FAILs its issuer signed on this version of the node, each with the criteria it named and his words
    (`Engine.issuers_fails`) — for the next check, findings it decides on the delivered tree; for the rework, what the
    repair answers. "" where there are none. `closed`: only those whose own row proves the signer a chat here
    (`config.signed_here`), of every other the criteria alone (`_last_fail_line`): asked who is NOT one, by the roster and by
    its consent, a role that was on neither passed for a chat."""
    fails = read.fails if read is not None else engine.issuers_fails(task.id)
    if closed:
        fails = [{**f, "criteria": _of_its_own(task, f["criteria"])} for f in fails if signed_here(f["via"])]
    if not fails:
        return ""
    return (("\n## Its issuer FAILED an earlier delivery of this node — decide each on THIS delivery\n"
             "Each is a finding about the criteria it names: check what it says against the delivered tree; where it "
             "still holds, that criterion fails (Inv-2).\n" if validating else
             "\n## Its issuer FAILED your delivery — what the repair answers, and the next check decides\n")
            + "".join(f"- by {f['by']} on {', '.join(f['criteria']) or 'its verdict'}: "
                      f"{f['said'] or '(no words recorded with it)'}\n" for f in fails))


def validator_packet(engine: Engine, task, deliverable: str, workdir: Optional[str],
                      scratch: Optional[str] = None,
                      seen: Optional[dict] = None, changes: Optional[dict] = None,
                      procedure: Optional[dict] = None, closed: bool = False, reads: Optional[dict] = None) -> str:
    """The validator's self-contained input: contract + the DELIVER report + what the delivery changed (`changes`: {node: its `change_text`}; none where the caller read none).
    Embedded by the system — the validator has no graph access (read-only instrument, §10.3). `seen`: the system's own
    runs of the pins (`_criteria_text`); `procedure`: {node: the parts' procedure its run runs}; `closed`: `closed_list`; `reads`: {node: `Handed`}, none: read now. On the one re-ask one
    line asks for the whole contract again and says what the last report left undecided (`_refused_line`)."""
    tid = str(task.id)
    read = (reads or {}).get(tid) or handed(engine, tid)
    crits = _criteria_text(engine, task, tuple(task.spec.criteria), workdir, seen, (procedure or {}).get(tid))
    return (f"# Node under validation: {tid} — {task.spec.name}\n\n{task.spec.description}\n"
            f"{_refused_line(engine, task, closed, read)}{_last_fail_line(read, closed)}{_issuers_fails(engine, task, True, closed, read)}"
            f"{'' if closed else owners_answers_said(engine, task, read)}\n"
            f"## Contract — the criteria (the ENTIRE obligation of the verdict; use these EXACT names in your "
            f"report, each criterion in its own `per_criterion` entry)\n"
            + f"{crits}\n\n"
            f"## Executor's DELIVER report — its CLAIM, what you test (where the work lives, how each criterion is claimed met)\n"
            f"{deliverable}\n\n" + (changes or {}).get(tid, "")
            + _working_directory(workdir, validating=True) + _scratch_note(scratch))


def owners_answers_said(engine: Engine, task, read: Handed) -> str:
    """What of the Level-2 reviews over this node its owner answered rather than a pin — its own review's, and its
    split parent's on it as a part (`review.owners_answers`) —, and each closing whose witness read a test this delivery
    changed (`runner.reopened`) — information beside the issuer's verdict step, which is the reader at the seam
    (§10.3), where an unwritten criterion is read (§8.3). It binds no verdict; it is read against the delivery."""
    own, up = read.reviews
    said = owners_answers(own) + owners_answers(up, part=str(task.id)) + reopened(engine, task, (read.delivered, own, up))
    return ("\n## Level-2 findings on this node its owner answered, not a pin — read each against the delivery; none "
            "binds your verdict, but an unwritten criterion is read here (§10.3, §8.3)\n"
            + "".join(f"- {x}\n" for x in said)) if said else ""


#: what a report is asked to cover, at a first ask and at the re-ask alike
EACH_REPORTED = "report on every criterion listed, each in its own entry"


def _refused_line(engine: Engine, task, closed: bool = False, read: Optional[Handed] = None) -> str:
    """The one line the re-ask is told (`validate.after_no_verdict`): the whole contract asked again, by name, and what
    the last report on this delivery left undecided — the refusal — as where to look first."""
    # …the whole, for a verdict stands on one report (§2.3): told its gap alone, a validator answered that criterion and
    # left out the rest, and the re-ask was spent on no verdict (2026-12-27)
    gap = (read or handed(engine, task.id)).refused.get("defects")
    # …which of its own criteria, and not in the report's words: what it says of a part is that part's text
    if gap and closed:
        gap = ", ".join(f"'{n}'" for n in _of_its_own(task, [c.name for c in task.spec.criteria if c.name in str(gap)])) or "said in the record"
    names = ", ".join(f"'{c.name}'" for c in task.spec.criteria)
    return (f"\nThe last report on this delivery was not admitted: no entry of it stands, so {EACH_REPORTED}, with its "
            f"observation on this delivery — {names}. What it left undecided, and why — look there first: {gap}\n"
            if gap else "")


def _last_fail_line(read: Handed, closed: bool = False) -> str:
    """One line on where to look: the FAIL recorded on an earlier delivery of this node, by the criteria it named. It
    binds nothing — that FAIL was that validator's claim on that delivery (§12.8); this one decides each criterion
    afresh, and what must keep holding is a criterion its issuer pins (§12.10). `closed`: with those its issuer named in a FAIL
    whose words are left out (`_issuers_fails`)."""
    unheard = [f for f in read.fails if not signed_here(f["via"])] if closed else []
    if read.failed is None and not unheard:
        return ""
    failed = (_of_its_own(read.task, [*(read.failed or ()), *(c for f in unheard for c in f["criteria"])]) if closed
              else read.failed)
    return (f"\nWhere to look, binding nothing: an earlier delivery of this node FAILED "
            f"{', '.join(failed) or 'its criteria'}.\n")


def scope_validator_packet(engine: Engine, parts: list, workdir: Optional[str], scratch: Optional[str],
                            inside: frozenset, seen: Optional[dict] = None, changes: Optional[dict] = None,
                            procedure: Optional[dict] = None, closed: bool = False, reads: Optional[dict] = None) -> str:
    """ONE validator's input over a scope's deliveries: every node under its own heading, with its criteria,
    pinned probes, its own DELIVER report and what its delivery changed — the
    single-node packet's content, node by node."""
    blocks = []
    for task, deliverable, crits in parts:
        tid = str(task.id)
        read = (reads or {}).get(tid) or handed(engine, tid)
        blocks.append(f"## Node `{tid}` — {task.spec.name}\n\n{task.spec.description}\n" + _refused_line(engine, task, closed, read)
                      + _last_fail_line(read, closed) + _issuers_fails(engine, task, True, closed, read)
                      + ("" if closed else owners_answers_said(engine, task, read))
                      + f"\n### Criteria of `{tid}` this run validates — report each with task_id `{tid}`\n"
                      f"{_criteria_text(engine, task, crits, workdir, seen, (procedure or {}).get(tid))}\n\n"
                      f"### Executor's DELIVER report for `{tid}` — its CLAIM, what you test\n{deliverable}\n"
                      + ("\n" + changes[tid] if tid in (changes or {}) else ""))
    return ("# One scope under validation — the nodes one executor session delivered, parts before the whole\n\n"
            "Validate EACH node below against ITS OWN criteria, over the artifact as delivered. Every "
            "`per_criterion` entry names its node in `task_id` (the id in the node's heading) and the "
            f"criterion by its EXACT name; {EACH_REPORTED}. A node's verdict is the "
            "conjunction of its own criteria (§2): a part that fails is that part's FAIL.\n\n"
            + "\n".join(blocks)
            + "\n" + _working_directory(workdir, validating=True) + _scratch_note(scratch))


#: distinct rejected challenges a packet shows, newest last — each WHOLE: a ruling binds, and one cut at 1500 characters
#: lost the reserved set it ruled on, the part the rework turned on (GB_sql_database_tng5od544 root.parse_stmt)
SHOWN_ANSWERS = 5


def _distinct_answers(pairs: list) -> list:
    """[(asked, answer, times)] — one line per distinct exchange, the newest last: a loop asks the same thing forty times."""
    seen: dict = {}
    for asked, answer in pairs:
        k = (" ".join(asked.split()), " ".join(answer.split()))
        seen[k] = seen.pop(k, 0) + 1
    return [(a, j, n) for (a, j), n in list(seen.items())[-SHOWN_ANSWERS:]]


def answered_challenges(engine: Engine, task) -> str:
    """For the one who challenged: his challenges of the contract that stands and his issuer's rejections of them.

    Unseen, the answer cannot end the dispute: the rework order says "dispute a finding, only his ruling retires it",
    and an executor whose ruling never reached him raised the same challenge again 40 times, one every 24 s, the
    issuer rejecting each within seconds (GB_sql_database_tn9nii608 root.parse_stmt). Nothing is refused for asking
    again — a rejected CHALLENGE forces nothing and the dispute has no counter (§11.3, §12.15 Φ2)."""
    got = _distinct_answers(rejected_on_current_version(engine.audit_log(task.id)))
    if not got:
        return ""
    return ("\n## Your challenges of this contract that its issuer REJECTED — each is answered\n"
            "A rejected challenge leaves the contract as written, and the next validation — of a changed delivery: the "
            "same files are not validated again — runs what it disputed again, "
            "validating what it prints against the criterion as written — your delivery is where that is decided. The "
            "same ground raised again is a question already answered and gets the same answer. Challenge again only "
            "with what the answer below does not meet — a new observation, quoted; otherwise meet the criteria as "
            "written and deliver.\n"
            + "".join(f"- you said{f' ({n} times)' if n > 1 else ''}: «{a or '(no reason recorded)'}»\n"
                      f"  your issuer answered: «{j or '(no justification)'}»\n" for a, j, n in got))


def answered_blocks(engine: Engine, tasks: list) -> str:
    """For one who stood blocked on `tasks`, executor and issuer alike: the words that reached them, whole, each once —
    what the work resumes on (§11.3), and what a holder passes on below."""
    got: dict = {}
    for a in (a for t in tasks for a in engine.block_answers(t.id)):
        got.setdefault(replace(a, later=()), {}).update(dict.fromkeys(a.later))
    if not got:
        return ""
    return ("\n## Blocks that were ended with words\n"
            + "".join(f"- `{a.task_id}` blocked: «{a.asked or '(no reason recorded)'}»\n"
                      f"  its issuer{f' {a.by}' if a.by else ''} {a.how}"
                      + (f" before a later block of {', '.join(f'`{t}`' for t in later)}, and it is no answer to that one"
                         if later else "")
                      + f"{' (its contract was re-issued since)' if a.reissued else ''}: «{a.answer}»\n"
                      for a, later in got.items()))


def open_dispute(engine: Engine, task) -> str:
    """For the executor whose dispute was refused where CHALLENGE is not admitted, once the node stands where it is: the
    dispute is still open (§11.3), and CHALLENGE is now its channel, with the issuer's two answers (§12.4, §16.12)."""
    if task.state not in CHALLENGE_FROM or not (why := engine.parking.contested_reason(task.id)):
        return ""
    return (f"\n## Your dispute of this contract is still open — raise it now as a CHALLENGE\n"
            f"You disputed it where CHALLENGE is not admitted, and it was refused; your reason is on the record: "
            f"«{why}». {task.state.name} admits CHALLENGE: if it still holds, call `signal` with CHALLENGE and it as `reason`, "
            f"and your issuer answers it; if it no longer does, meet the criteria as written — a delivery or a block "
            f"withdraws it.\n")


def answers_given(engine: Engine, task) -> str:
    """For the issuer of a dispute: his own rejections of challenges on the contract that stands — the same ground
    answered the same way, a new observation in the challenge being what is new to validate."""
    got = _distinct_answers(rejected_on_current_version(engine.audit_log(task.id)))
    if not got:
        return ""
    return ("## Challenges of this contract you already REJECTED — weigh what the dispute above adds to them\n"
            + "".join(f"- asked{f' ({n} times)' if n > 1 else ''}: «{a or '(no reason recorded)'}»\n"
                      f"  you answered: «{j or '(no justification)'}»\n" for a, j, n in got))


#: how much of the last report a rework round is handed: a note, not the conversation
HANDOVER_LINES = 40


def _handover(engine: Engine, task) -> str:
    """The last delivery's own report, as its executor wrote it — what was built, where, how it was checked. Each round
    starts clean; without this note a fresh session re-read the code it had written to find where it stood (32% of its
    tool calls before the first edit, three sql_database rows, 2026-10-21), and continuing the whole conversation instead
    cost more than every fresh round together (GB_sql_database_tn9nii608)."""
    said = (last_deliver_result(engine, task.id) or "").strip().splitlines()
    if not said:
        return ""
    cut = len(said) > HANDOVER_LINES
    return ("\n## Your last delivery, as you reported it (the work stands in your directory; start from here, not from "
            "re-reading the code)\n" + "\n".join(said[:HANDOVER_LINES])
            + (f"\n… ({len(said) - HANDOVER_LINES} more lines of that report)" if cut else "") + "\n")


def last_deliver_result(engine: Engine, task_id: TaskId) -> Optional[str]:
    """The result the node's last accepted DELIVER carried, or None."""
    stored = engine.deliver_result(task_id)                       # persisted on DELIVER — survives restarts
    if stored:
        return stored
    for e in reversed(engine.audit_log(task_id)):                 # in-memory fallback (older DBs)
        if e.signal == Signal.DELIVER and not e.rejected and e.result:
            return e.result
    return None
