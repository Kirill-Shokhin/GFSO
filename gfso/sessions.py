"""The role sessions the system spawns: an executor's round on one node (`run_executor`), its consent to an offer
(`run_consent`), one session carrying a whole scope (`run_scope_executor`) — each a headless run with its prompt,
schema and work tools, its session bounded (`_session_cap`), its report handed to `reports`."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from gfso.config import MODEL_DEFAULT, default_deadline_s
from gfso.inflight import flight
from gfso.llm import session_calls
from gfso.adapters.llm.base import RoundOver
from gfso.adapters.llm.stats import TIMED_OUT, stat_line, calls_of, refused_by_limit
from gfso.core.graph.model import generation_of_task, hands_at, project_now
from gfso.core.types import EXECUTOR_STATES, HOST, THIS_HOST, PlaceUnavailable, TaskId, Signal, Stage, State
from gfso.engine.events import emit_cb, quoted
from gfso.roster import AgentRegistry, _resolution_note, missing_workdir
from gfso.executions import execution_of, refuse_a_session_here, refuse_lost, where_it_runs
from gfso.workspaces import _enter_workspace, conversation_of, parts_not_there, performer, place_start, project_llm
from gfso.observe import observe_place
from gfso.adapters import worktrees as W
from gfso.adapters.execution import ended_past_disk, place_past_disk
from gfso.packets import DELIVERED, HELD, UNMOVED, executor_packet, observed_lines, scope_order, scope_packet
from gfso.engine import unread
from gfso.engine.validation import performed_alike
from gfso.reports import CONSENT, SessionCalls, SessionPlace


_PROMPTS = Path(__file__).parent / "mcp" / "prompts"


EXECUTOR_TOOLS = ("Read", "Write", "Edit", "Bash", "Glob", "Grep")


def _session_cap(engine, tasks) -> int | None:
    """The process cap of an executor session: what is left of the earliest deadline among the nodes it holds, and
    never more than the session bound — the project's own `deadline_s` where it set one, else the server's
    (`GFSO_DEFAULT_DEADLINE_S`, what the system's runs are tuned for), which alone bounds a session performing for a
    holder (`hands_at`): his project's deadline is its people's scale; with no deadline the adapter's default. No second clock (§12.2): on expiry the process is killed, NO signal forged,
    and the FSM timeout monitor escalates — and a session holding several nodes cannot run past the contract of any of
    them, so none lapses while the session that would deliver it is still working.
    The bound is the system's safety on its own process, never a packet field: a deadline is written for whoever owns
    the waits inside the contract (`project_deadline_s`), a person's months included, and a session it is dispatched to
    in the holder's name is still cut on the server's scale."""
    deadlines = [t.deadline for t in tasks if t.deadline]
    if not deadlines:
        return None
    left = (min(deadlines) - project_now(engine.graph)).total_seconds()
    own = 0 if any(hands_at(engine.graph, t) for t in tasks) else float(engine.graph.setting("deadline_s") or 0)
    return int(min(left, own if own > 0 else default_deadline_s()))


#: The shortest session worth spawning: one with less left before its deadline is killed before it can report — floored
#: at a minute, sessions started past their deadline and died unparsed until the clock escalated (GB_coreutils_tn5lhw152)
MIN_SESSION_S = 60


def stale(engine, task_id: TaskId, gen: tuple, executor_id: str | None = None,
          states: tuple = EXECUTOR_STATES) -> str:
    """Why a run of `task_id` for version `gen` by `executor_id` is no longer owed, '' while it is: the node is still
    in a work state (`states`), at that version, held by that Del (Inv-1: the executor is bound only to the version
    he accepted, §12.3). Asked at the slot and again right before the session is spawned — the preamble between
    them takes seconds, in which another party may deliver, revise, reassign or cancel the node."""
    t = engine.graph.get_task(task_id)
    return ("the node is gone" if t is None else
            f"its state is {t.state.name}, not {' or '.join(states)}" if t.state.name not in states else
            f"its generation is {generation_of_task(t)}, not {tuple(gen)}" if generation_of_task(t) != tuple(gen) else
            f"it was queued for '{executor_id}' and Del is now '{t.assignee}'"
            if executor_id is not None and str(t.assignee) != str(executor_id) else "")


def _too_late(engine, node_id, cap) -> dict | None:
    """A session that cannot report before its deadline is not spawned: the clock hands the node to its issuer."""
    if cap is None or cap >= MIN_SESSION_S:
        return None
    engine.emit_info("delegate", f"{node_id}: no session spawned — {max(cap, 0)} s left before its deadline; the clock "
                                 f"hands it to its issuer (§12.2)")
    return {"task_id": str(node_id), "status": "too_late"}


def _not_there(engine, agents, node_id, members, cwd, cap, _cb) -> tuple[list, int | None]:
    """The joined parts whose own change is no longer all in the session's tree (`parts_not_there`), said once per
    set — and the session's cap less the time it took, in flight while it runs, as the observation's (`_observed`)."""
    t0 = datetime.now()
    with flight("parts' work", engine, node_id):
        lost = parts_not_there(engine, agents, members, cwd)
    if lost and engine.say_once(f"not-there:{node_id}:" + ";".join(f"{x}={','.join(f)}" for x, f, *_ in lost)):
        _cb(f"{node_id}: before the session, {len(lost)} joined part(s) whose delivered change is no longer all in its "
            f"tree: " + "; ".join(f"{x} ({', '.join(f[:3])}{' …' if len(f) > 3 else ''})" for x, f, *_ in lost))
    return lost, None if cap is None else cap - int((datetime.now() - t0).total_seconds())


def _observed(engine, node_id, tasks, cwd, cap, _cb, ex=None) -> tuple[dict, int | None]:
    """What the nodes' pinned checks print on the place before the session (`observe_place`), said in one line — in
    flight while it runs (a server read as idle was restarted under a spawn, see `run_executor`) — and the session's
    cap less the time it took: the session must still end inside its deadline (`_session_cap`)."""
    t0 = datetime.now()
    with flight("observation", engine, node_id):
        seen = observe_place(engine, tasks, cwd, cap, ex)
    if rows := [r for rs in seen.values() for r in rs]:
        _cb(f"{node_id}: observed its place before the session — {sum(bool(r.get('matched')) for r in rows)} of "
            f"{len(rows)} pinned check(s) print exactly what they must")
    return seen, None if cap is None else cap - int((datetime.now() - t0).total_seconds())


def _fresh_disk(engine, agents, cwd, task) -> None:
    """A session starts: an end of the disk's watch nobody read for its place — its idle container ended between
    sessions — is not this session's (critic: it named a later ordinary cut)."""
    if cwd:
        ended_past_disk(where_it_runs(engine, agents, task).session(cwd))


def _past_disk(ex, cwd) -> tuple:
    """(past, ended) of a session that left no report: `past`, its place's directories past its node's bound now
    (`place_past_disk`) — which no redial or retry lifts, every session there ended again; `ended`, why the disk's watch
    ended this one, if it did (`ended_past_disk`) — said, and lifted by the next session where its layer alone held it."""
    ex = ex.session(cwd) if ex is not None and cwd else None
    return (place_past_disk(ex), ended_past_disk(ex)) if ex is not None else (None, None)


def _run_session(llm, system: str, user: str, cfg: dict, cap, cwd: str | None, session: str | None = None) -> str:
    """One headless executor session with the work tools, in its node's place, under the role's caps — continuing
    the node's conversation with this executor where one is named (`session_key`)."""
    try:
        return llm.run_agent(system, user, allowed_tools=EXECUTOR_TOOLS, cwd=cwd, timeout=cap,
                             max_turns=cfg.get("max_turns"), session=session)
    except TypeError:  # a runner without the timeout/turn-cap/session params (fakes)
        return llm.run_agent(system, user, allowed_tools=EXECUTOR_TOOLS, cwd=cwd)


#: Lines of `git status` a reopen is shown (`_machine_state`).
SHOWN_STATUS = 40


def _machine_state(engine, tasks, cwd, ex) -> str:
    """The place as the system reads it for a session reopened on a handover (`budget.run`): what the nodes' checks
    print on it now and what the work changed in it — the state itself, where the note is only the closing session's
    word about it."""
    rows = [r for rs in observe_place(engine, tasks, cwd, ex=ex).values() for r in rs]
    st = W.git(cwd, "status", "--short", execution=ex).stdout.splitlines() if cwd else []
    diff = W.git(cwd, "diff", "--stat", "HEAD", execution=ex).stdout.strip() if cwd else ""
    return ((observed_lines(rows) if rows else "")
            + (f"\n`git status --short` ({len(st)} path(s)):\n" + "\n".join(st[:SHOWN_STATUS])
               + (f"\n… and {len(st) - SHOWN_STATUS} more" if len(st) > SHOWN_STATUS else "") if st else "")
            + (f"\n\n`git diff --stat HEAD`:\n{diff}" if diff else ""))


#: what a session that calls the system is told of its moves
BY_CALL = ("\n\n# YOUR MOVE (mechanical requirement, not content guidance)\n"
           "Make it by calling the tool `signal`. The answer says at once whether it is "
           "on the record. `accepted` true: it is, and this session ends with this turn. Else `error` names what "
           "stands in the way: lift it and call again. Nothing you write is read as your move. A `tech_report` is the tool "
           "of that name.")


def _spawn(engine, node_id, executor_id: str, cfg: dict, _llm, role: str, prompt: str, packet: str, serves: SessionCalls,
           verb: str, cwd, cap=None, work: bool = True, tasks: tuple = (), ex=None):
    """THE ONE FRAME every role session runs in: the role's model, its prompt and packet, under the in-flight registry
    (`busy`), its spend booked to the node; `work` = the work tools under the session cap, its context handed over at its
    ceiling and the role's budget (`budget.run`) with `tasks`' machine state, else read-only (a consent reads, it does not
    build). `ex`: where it began, to its end (`_begins_in`). `serves`: what the session may call of the system; no text of it is read as its move. Returns (stats, llm, the
    observation callback) — what the round MEANS is the caller's, read off the log."""
    _cb = emit_cb(engine, "delegate")
    llm = _llm or project_llm(engine, cfg.get("model", MODEL_DEFAULT), None, node_id)
    if work:
        llm.on_tick = _cb
        llm.budgeted, llm.context_budget = True, cfg.get("context_budget")   # the resource's, declared with its role
        llm.machine_state = lambda: _machine_state(engine, tasks, cwd, ex)
        llm.reads_as_report = lambda text: False        # …whatever it ends a round with is its note (`budget._as_note`)
    llm.serves, llm.stage_hint = serves, f"{node_id} {role}({executor_id})"
    system, user = (_PROMPTS / prompt).read_text(encoding="utf-8"), packet + BY_CALL
    stage = Stage.CONSENT if role == "consent" else Stage.EXECUTOR      # a consent reads; it is not the work
    with flight(verb, engine, node_id):
        try:
            if work:
                _run_session(llm, system, user, cfg, cap, cwd, conversation_of(engine, node_id, executor_id, role))
            else:
                llm.run_agent(system, user, allowed_tools=("Read", "Glob", "Grep"), cwd=cwd)
        except RoundOver:
            pass                            # …the log ended the round: no further process of it was started
        finally:
            llm.serves = None
            serves.close()
            # …booked once to its node, whatever the run raised after its sessions: a raise between two sessions of a
            # handover chain left eight paid sessions off the ledger (GB_c_compiler_ctx3b1285_10301332)
            stats = session_calls(llm, stage)
            engine.record_llm_usage(stage, llm, node_id)
    return stats, llm, _cb


def unattended_here(engine, agents, task) -> None:
    """THE WORK THE SYSTEM DISPATCHES IS DONE WITH NOBODY WATCHING — so it runs where its place allows it
    (`ExecutionPort.agents_refused`): refused before anything of it runs, the plan's checks of its place included
    (`delegate._the_place_is_down`)."""
    refuse_lost(engine, agents, task)
    refuse_a_session_here(engine, agents, task)
    if why := execution_of(engine, agents, task).agents_refused():
        raise PlaceUnavailable(THIS_HOST, why)


def _begins_in(engine, agents, tasks, versions: dict):
    """The execution a session over `tasks` begins in, kept for all of it: what it is shown, observed and closes in — read
    with the versions it works (`versions`), or None where one of them is another by now. Its place takes minutes to
    make, and asked again after, a version consented to meanwhile put the last one's checks on another machine."""
    with engine.graph.one_reading():
        now = [engine.graph.get_task(t.id) for t in tasks]
        if any(t is None or generation_of_task(t) != tuple(versions[str(x.id)]) for t, x in zip(now, tasks)):
            return None
        return execution_of(engine, agents, tasks[0])


def _no_workdir(engine, task_id, executor_id: str, cfg: dict, _cb) -> dict | None:
    """THE PLACE, ASKED BEFORE ANYTHING IS SPENT — the same question `missing_workdir` answers for the dispatcher, through
    the same function rather than a second spelling of the rule. This arm is for whoever calls `run_executor` DIRECTLY;
    under the dispatcher the question was already asked one step earlier, before ACCEPT, because by here the obligation
    has been fixed. ASCII, deliberately: this sentence reaches the observation strip and consoles that are cp1251."""
    if not (wd := missing_workdir(cfg)):
        return None
    _cb(f"{task_id}: executor {executor_id} NOT spawned - its registered workdir '{wd}' is not "
        f"a directory{_resolution_note(wd)}. No signal sent; re-register the role against the "
        f"directory the work is really in.")
    engine.emit_info("delegate", f"{task_id}: executor {executor_id} has no working directory ('{wd}') - not spawned")
    return {"task_id": str(task_id), "status": "no_workdir", "workdir": wd,
            "error": f"the registered workdir of {executor_id!r} is not an existing directory"}


def run_executor(engine, task_id: TaskId, executor_id: str, agents: AgentRegistry,
                 _llm=None) -> dict:
    """ONE delegated execution round: the headless executor spawned with its packet. Its session makes its moves itself, by
    the verb a chat makes them by, and the round is read off the log (`_by_the_log`). Returns a summary dict. The
    session is the PERFORMER's (`performer`: the executor itself, or the hands of a holder that dispatches); every signal
    is `executor_id`'s, the node's Del."""
    hands, cfg = performer(engine, agents, executor_id, engine.graph.get_task(task_id))
    cfg = cfg or {}
    task = engine.graph.get_task(task_id)
    if task is None:
        return {"error": f"unknown task {task_id}"}
    # THE VERSION THIS SESSION ANSWERS, read once, with the consent it stands on: a holder's node not yet consented
    # to is not worked by its hands — the system never consents in its place (Inv-1) — and a revision landing from
    # here on is a version the report does not answer (`started_on`)
    started_on = generation_of_task(task)
    if task.state.name == "OFFERED" and agents.get(executor_id) is None:
        engine.emit_info("delegate", f"{task_id}: no session spawned — {executor_id} has not consented to this version "
                                     f"(Inv-1); its round waits for that")
        return {"task_id": str(task_id), "status": "not_consented"}

    _cb = emit_cb(engine, "delegate")
    if no := _no_workdir(engine, task_id, executor_id, cfg, _cb):
        return no
    unattended_here(engine, agents, task)
    if (ex := _begins_in(engine, agents, [task], {str(task_id): started_on})) is None:
        return {"task_id": str(task_id), "status": "stale", "why": "its version moved as its round began"}
    cap = _session_cap(engine, [task])
    if late := _too_late(engine, task_id, cap):
        return late
    cwd, unjoined, ws = _enter_workspace(engine, agents, task, [task])
    lost, cap = _not_there(engine, agents, task_id, [task], cwd, cap, _cb)
    seen, cap = _observed(engine, task_id, [task], cwd, cap, _cb, ex)
    if late := _too_late(engine, task_id, cap):
        return late
    llm = _llm or project_llm(engine, cfg.get("model", MODEL_DEFAULT), None, task)
    # …the last moment before the session is paid for — on a consented node only: it signs no ACCEPT (the dispatcher did,
    # as the round began), and from OFFERED §12.4 admits no move of its but a challenge
    if why := stale(engine, task_id, started_on, task.assignee, CONSENTED):
        engine.emit_info("delegate", f"{task_id}: run is stale ({why}) — no session spawned")
        return {"task_id": str(task_id), "status": "stale", "why": why}
    _fresh_disk(engine, agents, cwd, task)
    _cb(f"{task_id}: executor {executor_id} spawned (workdir={cwd or 'cwd'}"
        + (f", cap {cap}s" if cap else "") + ")…")
    serves = SessionCalls(SessionPlace(engine, task_id, executor_id, ws, started_on, unjoined, execution=ex), cap=cap)
    observed = lambda: _has_an_observer(engine, agents, task_id, hands or executor_id)
    # The dispatcher's own spawn is the LONGEST thing this server does — up to a fifteen-minute
    # `claude -p` — and it was the one path that never appeared in `busy`, so a reconcile arriving
    # from another session read the server as idle and restarted it mid-run.
    with serves.round(_cb):
        stats, llm, _cb = _spawn(engine, task_id, executor_id, cfg, llm, "executor", "executor.md",
                                 executor_packet(engine, task, cwd, unjoined, seen, lost, ex), serves,
                                 "delegated_execution", cwd, cap, tasks=(task,), ex=ex)
        return _by_the_log(engine, agents, serves, llm, cwd, stats, _cb, observed, ex)


def _has_an_observer(engine, agents, task_id, executor_id) -> bool:
    """Does the system's instrument observe this executor's deliveries on this node?"""
    return (engine.observed_here(task_id)
            and (engine.validator_chosen(task_id)
                 or agents.validator_for(executor_id, project=engine.project_name) is not None))


def unread_streams(engine) -> bool:
    """Asked before each dispatch, a stop standing or none: a move whose session is gone with its stream unread is noted on
    its node, its issuer's to end (`unread.blocker`) — and where a machine holds or issues a live node, whose turn that
    may be, stops the project for a person (True), a stop made meanwhile naming each such move. A move the system's own
    fault left unread (`SessionCalls.round`) holds its node alone, the first time."""
    lost = False
    for tid, rec in unread.marks(engine.graph).items():
        if not rec.get("ended") and (why := unread.ended(rec)):
            lost |= unread.note(engine.graph, tid, rec["session"], ended=why)
    if stops := (lost or engine.stops.held_for_a_person()) and engine.a_machine_holds():
        engine.stops.stop_for_the_moves()
    return lost and stops


#: the states a session is spawned in
CONSENTED = ("EXECUTING", "REWORKING")
#: how a session that moved nothing ended by a bound of the system's — its turn cap, its time cap: its round goes on where
#: it stood (`--resume`), its deadline the bound; the clock has a node whose deadline is past (`_too_late`)
CONTINUED_AT = ("max_turns", TIMED_OUT)


def _by_the_log(engine, agents, serves: SessionCalls, llm, cwd, stats, _cb, observed, ex) -> dict:
    """What a round whose session called the system amounts to, its processes gone: read off the LOG. Moves made in a
    stream found not to be the session's own stop the project for a person — they stand on the record, settle nothing
    and no validation of them starts (§10.3: the log only grows); in one merely not read at its end they hold their nodes
    so, and the project only where a machine holds or issues a live one. A fault of the system's met answering it, or
    reading its stream at its end, goes to the round's outer door: what landed stays on the log, held for its issuer,
    unsettled. So does its place (`ex`) down under it, nothing moved: the round's own end, whatever the project stands
    stopped for."""
    tid = serves.task_id
    over, moved, calls = serves.over(), serves.moved, calls_of(llm)
    out = {"task_id": str(tid), "stats": stats}
    for n, why in serves.held_back.items():
        if n not in moved:
            engine.emit_info("delegate", f"{n}: {HELD}{why}")      # …its issuer's to read; the session read it in its call
    if moved:
        words = {n: next(w for w, sig in serves.moves.items() if sig == e.signal.name) for n, e in moved.items()}
        out["status"] = words[max(moved, key=lambda n: moved[n].timestamp)]
        # …its end unread for a fault of the system's, nothing found against its stream: the move stands (§10.3) and is
        # held unsettled for its issuer by the round's outer door (`SessionCalls.round`, `Dispatcher._door`), no stop
        if serves.failed and not (serves.distrust or serves.checked):
            raise RuntimeError(serves.failed)
        if why := serves.distrust or (None if serves.checked else "the record of its commands was not read at its end"):
            serves.held(f"the stream of that session is not to be trusted: {why}",
                        stop=bool(serves.distrust) or engine.a_machine_holds())
            return {**out, "untrusted": why}
        # …a fault met at a call the session then retried: its stream read clean, the move settles, and the fault its
        # call's answer said is on its record is — counted by the same-again rule (`Engine.round_failed`)
        if serves.failed:
            engine.round_failed(tid, serves.failed)
        for n, e in moved.items():
            _cb(f"{n}: " + (DELIVERED if e.signal == Signal.DELIVER else f"executor signalled {e.signal.name}")
                + f" · {stat_line(llm)}")
        serves.settle(_cb, observed())
        return out
    if serves.unheard:
        return {**out, "status": "unheard"}
    if over:
        for p in serves.places.values():
            if p.superseded:
                p.put_by(_cb)
        return {**out, "status": "superseded"}
    past, ended = _past_disk(next(iter(serves.places.values())).execution, cwd)
    if not refused_by_limit(calls):
        # …its last move answered so, or a fault of the system's met over a place that does not answer
        # …said with the place, where the stop or the node's wait keeps it
        if down := serves.place_down or serves.failed and ex.files is not HOST and (why := ex.unavailable()) and (
                ex.name, f"{why} (met as {serves.failed[:300]})"):
            raise PlaceUnavailable(*down)
        if serves.failed:
            raise RuntimeError(serves.failed)
    last = calls[-1] if calls else {}
    bound = last.get("stop_reason") if last.get("stop_reason") in CONTINUED_AT else None
    if not refused_by_limit(calls):         # …a call nothing answered is no session's own end
        _cb(f"{tid}: {UNMOVED}" + (f"its last call was refused: {quoted(serves.refused)}" if serves.refused else
                                   "it called nothing")
            + f" · executor {stat_line(llm)}" + (f" · ended by the disk's watch: {ended}" if ended else ""))
    return {**out, "status": "unmoved", "bound": bound, "refused": serves.refused, "cut": bool(last.get("transport_torn")),
            "limit": refused_by_limit(calls), "past_disk": past, "disk_ended": ended}


def run_consent(engine, task_id: TaskId, executor_id: str, agents: "AgentRegistry",
                _llm=None) -> dict:
    """A system executor's consent to the contract of a node WITH children (Inv-1: a version binds
    its executor only by his ACCEPT of it).

    Its work is its children's and its own act comes after them, so the ordinary execution round is
    never spawned on it — and nothing else gave it a way to consent. A root handed to a system
    executor, and every revision of a system-held parent (a dispute accepted, a contract extended),
    then sat in OFFERED until its bound: nobody could move it but a party nobody asked."""
    cfg = agents.get(executor_id) or {}
    task = engine.graph.get_task(task_id)
    if task is None or task.state != State.OFFERED:
        return {"task_id": str(task_id), "status": "not_offered"}
    unattended_here(engine, agents, task)
    read_on = generation_of_task(task)
    if (ex := _begins_in(engine, agents, [task], {str(task_id): read_on})) is None:
        return {"task_id": str(task_id), "status": "stale", "why": "its version moved as its round began"}
    kids = "\n".join(f"- `{k.id}` ({k.label()}) — {k.state.name}; "
                     f"Del={k.assignee}" for k in engine.graph.get_active_children(task_id)) or "- none"
    # …IN ITS OWN PLACE, made now as its first session would make it (`_enter_workspace`): asked in the base, before
    # its executor made one, it shared the base's model-client state with the root's executor and read its
    # conversations (measured, a stand-in model driving the real CLI). With no git base, the roster's directory. The
    # commit it is made at is what its ACCEPT records as its work's start (`place_start`), before parts join it
    start = place_start(engine, agents, task)
    here = _enter_workspace(engine, agents, task, [task])[0] or cfg.get("workdir")
    packet = (executor_packet(engine, task, here, ex=ex)
              + f"\n## The split under your node — built by its children, merged into your tree: what your criteria "
                f"catch in it is yours to fix there, not a defect of your contract\n{kids}\n")
    _fresh_disk(engine, agents, here, task)
    # …on the version it read alone, its place's commit what the ACCEPT records as the work's start
    serves = SessionCalls(SessionPlace(engine, task_id, executor_id, started_on=read_on, start=start), moves=CONSENT)
    with serves.round(_cb := emit_cb(engine, "delegate")):
        stats, llm, _cb = _spawn(engine, task_id, executor_id, cfg, _llm, "consent", "consent.md", packet, serves,
                                 "delegated_consent", here, work=False)
        return _by_the_log(engine, agents, serves, llm, here, stats, _cb, lambda: False, ex)


def run_scope_executor(engine, top_id: TaskId, executor_id: str, agents: AgentRegistry, _llm=None) -> dict:
    """ONE executor session for a whole scope: the nodes one session of the executor builds and checks (κ,
    §3.7) are handed over together, in build order, and it signals on each, naming it. The scope's top presents one
    result outward; the nodes inside are its own detail (§10.3): no delivery of theirs settles on its self-check, they wait
    for the scope's validation."""
    cfg = performer(engine, agents, executor_id, engine.graph.get_task(top_id))[1] or {}
    order = scope_order(engine, engine.scope_members(top_id))
    started_on = {str(t.id): generation_of_task(t) for t in order}   # before the place is entered (see run_executor)
    held = {str(t.id): t.assignee for t in order}
    todo = [t for t in order if t.state.name in EXECUTOR_STATES]
    if not all(performed_alike(engine.graph, t, engine.graph.get_task(top_id)) for t in order):
        return {"task_id": str(top_id), "status": "stale", "why": "a node of it is performed otherwise than its top now"}
    if not todo:
        return {"task_id": str(top_id), "status": "nothing_open"}
    if agents.get(executor_id) is None and any(t.state.name == "OFFERED" for t in todo):
        return {"task_id": str(top_id), "status": "not_consented"}
    unattended_here(engine, agents, top_id)
    top = engine.graph.get_task(top_id)
    if (ex := _begins_in(engine, agents, [top, *order], started_on)) is None:
        return {"task_id": str(top_id), "status": "stale", "why": "a node of it moved as its round began"}
    _cb = emit_cb(engine, "delegate")
    cap = _session_cap(engine, todo)
    if late := _too_late(engine, top_id, cap):
        return late
    cwd, unjoined, ws = _enter_workspace(engine, agents, top, order)
    lost, cap = _not_there(engine, agents, top_id, order, cwd, cap, _cb)
    seen, cap = _observed(engine, top_id, todo, cwd, cap, _cb, ex)
    if late := _too_late(engine, top_id, cap):
        return late
    # …each node asked again at the last moment before the session is paid for (see run_executor): one moved by
    # another party meanwhile is not worked: out of the packet, whose blocks are this snapshot, and of the signals
    moved = {k: why for t in todo if (why := stale(engine, t.id, started_on[k := str(t.id)], held[k], CONSENTED))}
    for k, why in moved.items():
        engine.emit_info("delegate", f"{k}: run is stale ({why}) — not worked by the scope session")
    todo, order = ([t for t in ts if str(t.id) not in moved] for ts in (todo, order))
    if not todo:
        return {"task_id": str(top_id), "status": "stale", "why": "; ".join(moved.values())}
    _fresh_disk(engine, agents, cwd, top)
    _cb(f"{top_id}: one executor session ({executor_id}) for the scope's open node(s) "
        f"{', '.join(str(t.id) for t in todo)}" + (f", cap {cap}s" if cap else "") + "…")
    serves = SessionCalls(*(SessionPlace(engine, t.id, executor_id, ws, started_on[str(t.id)], unjoined, execution=ex) for t in todo),
                          cap=cap, node=top_id, inside=[m.id for m in engine.scope_members(top_id)])
    with serves.round(_cb):
        stats, llm, _cb = _spawn(engine, top_id, executor_id, cfg, _llm, "scope-executor", "executor_scope.md",
                                 scope_packet(engine, top, order, cwd, unjoined, seen, lost, ex), serves,
                                 "delegated_execution", cwd, cap, tasks=tuple(todo), ex=ex)
        return _by_the_log(engine, agents, serves, llm, cwd, stats, _cb, lambda: True, ex)
