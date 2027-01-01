"""Delegation — the registry-driven autostart machinery (designs doc §3.1-7 + §7, author-confirmed).

The issuer's ONLY act is setting Del: a node whose assignee is a REGISTERED llm-executor is picked up
from the frontier by the DISPATCHER, which spawns a headless executor (work tools, scoped cwd), wraps
its single structured report into the canonical FSM signals (ACCEPT/DELIVER/BLOCK/CHALLENGE,
source = the executor's id — the executor itself never touches the graph), then automatically validates on
DELIVER→VALIDATING with the registered llm-validator instrument and signals the verdict
(PASS → DONE; FAIL(failed_criteria) → the FSM's own REWORKING loop, bounded by max_iterations).
An unparsed validator report NEVER auto-signals — it escalates to the issuer (the one manual point).
Unregistered ids = human = the system stays passive (the safe default); registered NON-executor kinds
never spawn (kind-guard). Identity/authority stays canon-exact: Del binds at delegation, the
executor's own report IS its Inv-1 consent, no second timeout clock (the FSM monitor owns time)."""
from __future__ import annotations

import contextlib
import json
import logging
import subprocess
import threading
import time
import traceback
from pathlib import Path

from gfso import tools_llm as T
from gfso.engine.frontier import refuted_reading, reopen_is_the_systems, uncovered
from gfso.engine.joins import NOT_ON_ITS_BRANCH
from gfso.engine.undecided import Undecided
from gfso.config import DEFAULT_PROJECT, agent_id as _config_agent_id, max_sessions, provider
from gfso.llm import llm_factory
from gfso.places import cheap_to_ask
from gfso.inflight import flight, being_rewritten, in_flight
from gfso.core.graph.model import generation_of_task, signs_as
from gfso.core.protocol.procedure import probes_from as _checks_of
from gfso.core.types import (TaskId, AgentId, Criteria, Signal, SignalData, Spec, State,
                             Action, AgentsRefused, HeldForItsIssuer, PlaceUnavailable, RoleLost, Verdict,
                             EXECUTOR_STATES, HOST, SPAWNABLE_ACTIONS, THIS_HOST, passed, register_of, system_decides)
from gfso.issuer import (LIMIT_RETRY_S, Verbs, answer_open_questions, answer_owed_first, signal_ok as _signal, system_issues,
                          split_has_a_mover)
from gfso.adapters.llm import credentials
from gfso.adapters.llm.stats import TIMED_OUT
from gfso.engine.acts import NO_ROW_YET
from gfso.engine.events import quoted
from gfso.adapters.llm.chat import answers, is_address
from gfso.roster import (AgentRegistry, _resolution_note, default_agents, missing_workdir, on_staffed,
                         publish_the_instruments, publish_the_workforce)
from gfso.adapters.execution import release_rounds
from gfso.executions import (container_of, execution_of, hand_down, ours, performed_in, turns_execution, where_it_runs)
from gfso.made import made
from gfso.workspaces import (performer, _place_of, clear_workspaces, join_owed, join_whole,
                             land_accepted, left_to_merge, carried_over, node_workspace, place_stands, place_start, results_a_split_waits_on,
                             root_created, session_scope, stands, validator_workdir)
from gfso.reports import SessionPlace, move
from gfso.engine import unread
from gfso.engine.workforce import said_lost
from gfso.signin import THIS_PROCESS, alive
from gfso.sessions import unattended_here, unread_streams, run_consent, run_executor, run_scope_executor, stale
from gfso.validate import (ASK_AGAIN, NOT_STARTED, STANDALONE, auto_validate, auto_validate_scope,
                           pass_held_by_parts_outside, validation_held, validation_starts, validator_here)
from gfso.engine.closures import open_nodes, refuted_passes
from gfso.critic.runner import reopened as _critic_reopened

log = logging.getLogger(__name__)

#: How many times a session that was CUT before it answered — an executor's or a scope's — is redialled before the
#: node falls through to the ordinary path (one retry, then parked); a validation's cut call is the one ⊥ rule's
#: (`validate.after_no_verdict`). Finite: the point of the
#: budget is that it ends (Inv-5). SPACED (TORN_DELAY_S, doubling): redialled at once, a session cut by
#: "API Error: 403" was cut again four seconds later, parked, and its issuer's reassign 15 min on broke the scope
#: and re-armed the plan's gate — 82 min of re-planning (AUTO haiku coreutils, GB_coreutils_tn5q9r220); the
#: outage had passed by then. Four spaced redials wait out 7.5 min of it.
TORN_REDIALS = 4
TORN_DELAY_S = 30
#: How many times a session its time cap ended with nothing moved is continued (`--resume`) — at once, on the next
#: dispatch, never on the redials above: a cap is the system's own bound, no outage to wait out (§2.5 of B4). Bounded by
#: the node's deadline (`sessions._too_late`) and, finite against a session that never answers (Inv-5), by this count.
CAP_CONTINUATIONS = TORN_REDIALS + 1
#: the rounds whose session runs now, on the project's record: {round key: the process that runs it (`signin.stamp`)}. The
#: claims of a dispatcher are its own memory, and two processes may run one project — a Start pressed at the server
#: while a run beside has its session at work put a second one on the same node
ROUNDS = "running_rounds"


def _run_beside(get, key: str) -> bool:
    """Is `key`'s round — its node's, on whatever version — run now by another process that lives, on the record `get` reads?"""
    node = key.partition("#")[0]
    return any(k.partition("#")[0] == node and by != THIS_PROCESS and alive(by)
               for k, by in json.loads(get(ROUNDS) or "{}").items())


#: The ISSUER's answer to a dispute (§12.4's two exits of CHALLENGED). `accept` carries the
#: corrected criteria — a new packet version, re-consented — and `reject` carries the justification
#: the canon requires of it (§16.12: the negative closure is what makes a challenge answerable).
#: The model layer the issuer function runs on — handed to it, so it sits below this layer (`Verbs`).
#: A refused root join is tried again after this many seconds, doubling per refusal up to the cap: the refusal
#: (a dirty base, a conflict) waits on a person, and each try is a merge and an abort on the user's own tree.
JOIN_RETRY_S, JOIN_RETRY_MAX_S = 5, 300


def session_mark(engine, members) -> dict:
    """{member: its log's length} as a session over them begins — where what the session did starts on the log."""
    return {str(m.id): len(engine.audit_log(m.id)) for m in members}


def session_moved_nothing(engine, mark: dict) -> bool:
    """Did the session that began at `mark` leave its members as it found them: no accepted move, and no dispute of its
    executor refused during it — which is his issuer's to answer, not a round to give back (Inv-8)? A dispute standing
    from before the session is none of its doing, and does not hide a session that did nothing."""
    return not any(any(not x.rejected for x in engine.audit_log(TaskId(tid))[n:])
                   or engine.parking.with_the_issuer(TaskId(tid), since=n) for tid, n in mark.items())


def _the_place_is_down(engine, e: Exception, node_id) -> bool:
    """Did a round of `node_id` meet its execution place down outside a model call (a git or a copy in the container)?
    Then it lands where a booked call's does (`Engine.place_down`), and the round answered nothing. Not a refusal of one
    node no wait lifts (`AgentsRefused`): its probe would answer at once, and the project's other nodes go on."""
    if down := isinstance(e, PlaceUnavailable) and not isinstance(e, AgentsRefused):
        engine.place_down(e.place, str(e), node_id)
    return down


def _contact_place(engine, agents, node) -> "str | None":
    """Where an issuer's question is answered from contact — the node's validator's place — or None where no contact
    can run: a directory that is not there (the run returned nothing and the question waited forever), or a
    transport without tool-using agent runs (`GFSO_PROVIDER=generic`). None asks as before contact existed."""
    where = validator_workdir(engine, agents, node)
    return (where if where and provider() != "generic" and cheap_to_ask(where) and stands(engine, agents, where)
            else None)


def _in_flight_as(name: str, fn):
    """`fn(engine, node, …)` in flight for every reader while it runs (`gfso.inflight`), as each session the system
    starts is — the plan review an issuer's turn runs was not, and a stop read `stopped` over it (critic over f622997)."""
    def run(engine, node, *a, **kw):
        """`fn` on `node`, registered while it runs."""
        with flight(name, engine, node):
            return fn(engine, node, *a, **kw)
    return run


ISSUER_VERBS = Verbs(llm=llm_factory, busy=flight, review=_in_flight_as("review_decomposition", T.review_decomposition),
                     # the split is its node's EXECUTOR's move: authored by him, it re-authors no contract (Inv-1)
                     # …a deferred one with the results it waited on in hand (`results_a_split_waits_on`)
                     refine=lambda engine, node: T.SYSTEM_TOOLS["auto_decompose"](
                         engine, root_id=node, depth=1, author=str(engine.graph.get_task(node).assignee),
                         _contact=results_a_split_waits_on(engine, default_agents(), node)),
                     place=lambda engine, agents, node: _contact_place(engine, agents, node),
                     execution=turns_execution,
                     bar=lambda engine, spec, node, llm: T.checks_over_the_base(engine, spec, node, llm))

def confirm_system_cancellations(engine, agents: "AgentRegistry", in_flight=lambda t: False) -> None:
    """A system executor's acknowledgment of a cancellation (CONFIRM_CANCEL, §12.6): the one move of
    CANCELLING, and its executor's — which nobody made, so a cancelled subtree waited out CANCELLING's
    bound. The in-flight state is the workspace as the executor left it: the system holds no other."""
    for t in engine.tasks_by_state(State.CANCELLING):
        cfg = agents.get(str(t.assignee or "")) or {}
        if cfg.get("kind") == "llm-executor" and ours(engine, cfg) and not in_flight(t):
            move(engine, t.id, Signal.CONFIRM_CANCEL, str(t.assignee), SessionPlace(engine, t.id, str(t.assignee)),
                 in_flight="cancelled by its issuer; the workspace stands as the last round left it")


@system_decides()
def cancel_dropped(engine, agents) -> None:
    """The machine issuer's CANCEL of a child its re-admission dropped, where the one sent with the drop never landed: no
    other party sends it, and its executor would work outside the split."""
    engine.cancel_dropped(lambda t: system_issues(engine, agents, t))


def reopen_refuted_passes(engine, agents) -> None:
    """The machine issuer's reopen of a refuted pass while R′'s gate is open (§12.14: REOPEN is the issuer's re-ASSIGN,
    bounded by `max_reopens`): where the system holds that issuer role (`frontier.reopen_is_the_systems`) it is a move
    only the system can make, and unmade it left the run silent. A person's stays theirs (`reopen_unmade`)."""
    for r in refuted_reading(engine, refuted_passes(engine)):
        if r.open and reopen_is_the_systems(engine, r, agents):
            try:
                engine.reopen(r.at.id, AgentId(str(engine.graph.issuer_of(r.at.id))))
            except ValueError as e:
                engine.emit_info("delegate", f"{r.at.id}: its reopen for '{r.node}' was refused — {e}")
            except Undecided as u:
                engine.emit_info("delegate", f"{r.at.id}: its reopen for '{r.node}' is not known yet — {u}")


class Slots:
    """The dispatcher's ONE concurrency cap — every model session it starts holds a slot, so the user's
    machine and the account never carry more than `n` at once — with ONE admission rule: when a slot
    frees, work that CLOSES what is already delivered or asked (a validation, the issuer's answer) is
    admitted before work that OPENS new execution (an executor, a consent, a scope session). Closing work
    lies on the critical path of a result that already exists; a plain FIFO semaphore handed the slot
    to whichever thread the OS woke, and measured that way a delivered node's validator waited five
    minutes behind the executor that started the same second, and an 18-second issuer answer waited
    seven (two AUTO runs, 2026-10). It cannot starve executors: closing work exists only for a delivery
    or a question that opening work produced, and its retries are bounded and backed off, so the
    closing queue empties and an opener runs whenever none waits. Waiting is the only thing the rule
    reorders — the count admitted at once is `n`, as before."""

    class _Lane:
        def __init__(self, slots: "Slots", closing: bool):
            self._slots, self._closing = slots, closing

        def acquire(self) -> None:
            """Block until this lane may take a slot (`Slots.acquire`)."""
            self._slots.acquire(self._closing)

        def release(self) -> None:
            """Give the slot back."""
            self._slots.release()

        def __enter__(self):
            self.acquire()

        def __exit__(self, *exc) -> None:
            self.release()

    def __init__(self, n: int):
        self._free, self._closers, self._cv = n, 0, threading.Condition()
        self.closing, self.opening = self._Lane(self, True), self._Lane(self, False)

    def acquire(self, closing: bool) -> None:
        """Take a slot; an opener also waits while any closer waits."""
        with self._cv:
            self._closers += closing
            self._cv.wait_for(lambda: self._free > 0 and (closing or not self._closers))
            self._free -= 1
            self._closers -= closing
            self._cv.notify_all()   # the last closer admitted may leave a free slot an opener waits on

    def release(self) -> None:
        """Free a slot and let every waiter re-check its turn."""
        with self._cv:
            self._free += 1
            self._cv.notify_all()


class Dispatcher:
    """The autostart engine: EVENT-DRIVEN — every graph transition (the same bus the UI/WS listens on)
    wakes a frontier re-evaluation, so an executor-actionable step whose Del is a REGISTERED llm-executor
    is picked up within milliseconds (dedup per node×iteration; small concurrency cap). The periodic wait
    is only a safety net for an event missed while a run was in flight — dispatch_once is idempotent, so an
    extra pass is free."""

    def __init__(self, engine, agents: AgentRegistry, poll: float = 15.0, max_concurrent: int | None = None,
                 runner=run_executor, validator_runner=None, consent_runner=None, scope_runner=None,
                 scope_validator=None):
        self._engine, self._agents, self._poll = engine, agents, poll   # poll = safety-net interval
        self._cap = Slots(max_concurrent or max_sessions())
        self._runner = runner
        self._scope_runner = scope_runner or run_scope_executor
        self._scope_validate = scope_validator or auto_validate_scope
        self._consent = consent_runner or run_consent
        self._running: set[str] = set()   # nodes whose executor round is running right now
        self._held_back: dict[str, list] = {}   # what waits for a running round's end (`_when_out`)
        self._clearing = 0                # the project's places being cleared now (`_clear_places`): no round starts
        self._signing: set[str] = set()   # scope tops whose one validation is queued, running or signing
        self._issuer_attempts: dict = {}   # (node generation, question) → (unproductive settles, not before)
        self._issuer_turns_ended: set = set()   # …the same keys, where a turn ended and left its question standing
        self._issuer_owed: dict = {}       # (node, question) → (owed since, versions reported stuck, last move)
        self._validate = validator_runner or auto_validate
        self._seen: set[str] = set()      # "{task}#{iter}" / "v:{task}#{iter}" — one run per round
        self._rested = False              # the stopped project's containers ended (`_rest`) since its stop
        self._lapsed_said: set[str] = set()   # roles whose owner's departure is already on the record
        # …and the claim on a key is ATOMIC. The dedup was a bare check-then-add over a set, and
        # `dispatch_once` runs from two places by design — the poll loop and the transition wake — so
        # two rounds could both read "not seen" before either wrote, and the node was executed TWICE:
        # two paid agent runs on one contract, writing the same files. Measured live (an unrelated
        # timing change in the roster read was enough to open the window every time), which is what a
        # latent race does — it waits for the schedule to shift.
        self._claim_lock = threading.Lock()
        self._cleared = threading.Condition(self._claim_lock)   # …the places' clearing over (`_clearing`)
        self._retried: set[str] = set()   # a session's one retry (one per node×iteration)
        #: redials after a CUT session, counted apart from the retry above and per the same key:
        #: a transport that never delivered a report must not consume the budget meant for a second one.
        self._torn: dict[str, int] = {}
        self._capped: dict[str, int] = {}   # continuations of a session its time cap ended (`_continued`)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None   # the loop `start` runs, joined by `stop`
        self._timers: list = []   # rounds given back later: cancelled by `stop`
        self._dirty = threading.Event()   # set by every transition → the loop re-evaluates the frontier
        self._rejoined_once = False       # the start-up sweep of passed roots the base does not hold (`_rejoin`)
        self._retry_at: dict[str, tuple[float, float]] = {}   # a refused root join: (next try, its delay)
        self._to_clear: set[str] = set()  # landed roots whose places wait for a verdict still coming (`_clear_places`)
        acts_handed(self._engine, self._agents)
        self._engine.joins.set_left(lambda whole: left_to_merge(self._engine, self._agents, whole))
        self._engine.issuer_verbs = ISSUER_VERBS     # …what answers a draft's review under AUTO, published downward
        # …and the closings a delivery reopened, read in the store it is kept in, for the issuer's verdict step
        self._engine.read_reopened_with(lambda task: _critic_reopened(self._engine, task))
        probes_handed(self._engine, self._agents)
        # Subscribed HERE, not in `start()`: the callback no longer only sets a flag — it is what
        # makes a cleared block executable again (see `_on_bus`), and that must not depend on
        # whether this dispatcher's poll loop was ever started.
        self._engine.on_transition(self._on_bus)

    def _refused_here(self, task_id) -> bool:
        """Is this round of `task_id` refused where it runs (`sessions.unattended_here`)? Asked
        BEFORE its executor's ACCEPT, as the workdir is: then nothing is signalled — no obligation the executor never
        consented to. Its place down is the round's own end (`_door`), its key kept until its next try: freed here, the
        loop the round's end wakes claimed it again at once."""
        task = self._engine.graph.get_task(TaskId(str(task_id)))
        try:
            unattended_here(self._engine, self._agents, task_id)
        except HeldForItsIssuer as e:
            self._say_lost(task_id, str(e.why))
            self._re_issued(task)
            return True
        except AgentsRefused as e:
            self._say_lost(task_id, str(e.why))
            return True
        # …its role taken by another project since the round was claimed: that one's performs nothing here
        return task is not None and performer(self._engine, self._agents, task.assignee, task)[0] is None

    def _re_issued(self, task) -> None:
        """A node held for its issuer's re-issue, its issuer a machine: re-issued as it stands — its next consent is the
        container's, and what its session left on this host is carried there or named."""
        if task is None or not system_issues(self._engine, self._agents, task.id):
            return
        try:
            with system_decides():
                self._engine.revise(task.id, task.spec, self._engine.graph.issuer_of(task.id))
            self._engine.wait_idle()
            if said := carried_over(self._engine, self._agents, task.id):
                self._engine.emit_info("delegate", f"{task.id}: re-issued — {said}")
        except (ValueError, Undecided) as e:
            self._engine.emit_info("delegate", f"{task.id}: not re-issued ({e}) — it waits for its issuer")

    def _deps_ready(self, task_id: TaskId, waits: "dict | None" = None) -> bool:
        """An executor spawn is useless before the node's Dep PRODUCERS deliver — it hits a missing
        input and BLOCKs (observed live). Gate accept-step spawns on producer DONE. A producer node
        that does not EXIST yet counts as NOT ready: during a build the consumer's ASSIGN can land
        milliseconds before its producer's (observed live — the consumer slipped the gate and burned
        a doomed run); the producer's own ASSIGN wakes the loop, so no liveness is lost. Those it takes from its whole
        too (`Engine.producers_awaited`)."""
        return all((p := self._engine.graph.get_task(TaskId(f))) is not None and p.state == State.DONE
                   for f in self._engine.producers_awaited(task_id, waits))

    def _resolve_ready_blocks(self) -> None:
        """Auto BLOCK resolution: BLOCKED-on-nodes resolves once every EXISTING producer is DONE.
        Adjudication follows the PROVISIONAL edges this node's BLOCK recorded: all sources real →
        confirm all; some mis-named PHANTOM sources (nonexistent nodes — observed live) → the corrected
        set = the real sources (SET semantics drops only the bogus edges, never the real ones); all
        phantom → external=True. External blocks stay for a human. The unblocked node's spawn-dedup
        key is dropped so a FRESH executor run picks it up."""
        for t in self._engine.tasks_by_state(State.BLOCKED):
            if not self._resolves_blocks_for(t.id) or str(t.id) in self._running:
                continue
            deps_in = [e for e in self._engine.get_dependencies() if str(e.to_id) == str(t.id)]
            if not deps_in:
                continue
            existing = [self._engine.graph.get_task(TaskId(e.from_id)) for e in deps_in
                        if self._engine.graph.get_task(TaskId(e.from_id)) is not None]
            # WHICH BLOCKS CLEAR THEMSELVES is one rule (`Engine.block_clears_itself`), read here and by the
            # issuer's questions: a block that named no node with every producer already DONE, or a repeat one,
            # resumed an executor that blocked again — a paid loop (critic 7 #5; critic, 2026-09-27).
            if all(p.state.name == "DONE" for p in existing) and self._engine.block_lifts_itself(t, self._agents):
                # keyed on the BLOCKED EPISODE, not the iteration: the guard exists to stop a
                # second signal inside one episode, and a node may block twice under the same
                # contract — with `#iteration` the second block found the key spent and was never
                # auto-resolved at all.
                key = f"rb:{t.id}#{t.state_entered_at}"
                if key in self._seen:
                    continue
                self._seen.add(key)
                issuer = str(self._engine.graph.issuer_of(t.id))
                prov = [e.from_id for e in deps_in if e.provisional]
                prov_real = [x for x in prov
                             if self._engine.graph.get_task(TaskId(x)) is not None]
                if len(prov_real) == len(prov):
                    how = {"action": "confirm"}
                elif prov_real:
                    how = {"blocker_task_ids": tuple(TaskId(x) for x in prov_real)}
                else:
                    how = {"external": True}
                if not _signal(self._engine, t.id, Signal.RESOLVE_BLOCK, issuer, why := [], **how):
                    self._engine.emit_info("delegate", f"{t.id}: RESOLVE_BLOCK (auto) did not land — {why[0]}")
                    continue
                self._seen.discard(self._round_key(t))
                self._engine.emit_info("delegate",
                                       f"{t.id}: producers DONE — RESOLVE_BLOCK (auto), executor re-queued")

    def _issuer_is_automated(self, task_id: TaskId) -> bool:
        """Is this node's ISSUER automated — a registered participant, or the standing agent under AUTO?

        A person — the standing agent with no mode included — gets their node validated and recorded, and then it
        waits for them to sign (§10.2 keeps the verdict the issuer's act); SOLO/SEMI's holder too (`holder_signs`).
        Measured 2026-08-22: a tester driving the CLI as the default identity watched six of six nodes signed for
        them while the roster's own help promised the opposite."""
        return self._engine.issuer_kind(task_id, self._agents) == "machine"

    def _resolves_blocks_for(self, task_id: TaskId) -> bool:
        """Is resolving this node's dependency-ready block the SYSTEM's move? It is mechanical (every
        producer DONE), so it follows who holds the issuer's moves: a registered participant or the
        standing agent under AUTO — never a person's (§10.1)."""
        return self._engine.issuer_kind(task_id, self._agents) == "machine"

    def _release_after_answer(self, task_id: TaskId, redispatch: bool = False) -> None:
        """An issuer's answer is in: the node's question may be asked again. Only an ANSWERED dispute
        re-opens the node's own rounds — a rejection returns the executor to the same generation — so
        only then are its round keys freed; freed on any answer they let a second run be claimed while
        the first is in flight. The loop is woken then too, and for a delivery whose validation waited on this turn: any
        other answer that moved nothing backs off."""
        self._seen.discard(f"q:{task_id}")
        t = self._engine.graph.get_task(task_id)
        if redispatch and t is not None:
            for key in (self._round_key(t), self._round_key(t, "consent")):
                self._seen.discard(key)
        if t is not None and (redispatch or t.state == State.VALIDATING):
            self._dirty.set()

    def _drop_keys(self, tid: str) -> None:
        """Forget every dedup key of a node — targeted discards (a concurrent worker may be
        discarding its own key at the same moment; never rebuild the sets wholesale)."""
        heads = (tid, f"v:{tid}", f"rb:{tid}")
        for bag in (self._seen, self._retried):
            for k in [k for k in bag if k.rsplit("#", 1)[0] in heads]:
                bag.discard(k)

    def _round_key(self, task, prefix: str = "") -> str:
        """The dedup key of a node's CURRENT round: id + the generation that makes it a round.

        It used to be id + iteration only, and a revision moves neither iteration nor reopens — so a
        revised node kept a key that was already spent and was never re-executed. That was patched by
        MARKING revised nodes and dropping their keys on the next pass, and the patch had its own
        defect: the mark fired on EVERY ASSIGN, creation included, so a node's key could be dropped
        moments after its first claim and the node was executed TWICE (two paid runs, one contract —
        measured live). Putting the generation IN the key removes both: a revision is a new round by
        construction, and nothing has to be un-remembered."""
        return f"{prefix}{task.id}#" + "#".join(str(g) for g in generation_of_task(task))

    def _admissible(self, task_id: TaskId) -> bool:
        """Would the node's first execution step be ADMITTED? Asked before paying for it.

        The execution gate lives on the ACCEPT signal, and the dispatcher spawns the executor BEFORE
        that signal exists — the run's report is what produces it. So a leaf under a plan the gate
        refuses had its executor spawned, worked, and reported, and only then was the ACCEPT rejected:
        a paid call thrown away, repeatedly, while the plan sat unfixed. This asks the gate's own
        question first, exactly as `_deps_ready` asks the dependency one."""
        return self._engine.execution_blocked_by(task_id) is None

    def _split_owed_said(self, task) -> bool:
        """Is this childless node's split owed, with someone to make it (`issuer.split_has_a_mover`)? Then no
        executor session is spawned on it: its DELIVER as a leaf is refused, so the run could only be thrown away
        (measured: two paid sessions, then parked, then two more). The split is made by the machine issuer's
        question `split`, or by its issuer, whose step names it (`NodeSteps.step_for`).

        Owed only by its plan's author's judgement, never by a count of rounds: equal FAILs say the work is not there
        yet, not that the node is above its executor's κ (§3.7) — every session of the haiku 4.5 `select` that a count
        stopped had ended by itself, turns to spare (GB_sql_database_tnha1f292). A node that does not converge runs
        its rounds and its clock (§12.15 Φ3)."""
        owed = self._engine.split_owed(task.id) if split_has_a_mover(self._engine, self._agents, task) else None
        if owed is not None:
            self._say_once(f"split:{task.id}", f"{task.id}: no session started — {owed['why']}. The step "
                                                f"that opens it: {owed['opens_with']}.")
        return owed is not None

    def _key_of(self, task_id: TaskId, prefix: str = "") -> str:
        """The round key of the node by its id — none where the node is gone."""
        t = self._engine.graph.get_task(task_id)
        return self._round_key(t, prefix) if t is not None else ""

    @contextlib.contextmanager
    def _slot(self, lane, key: str):
        """`lane`'s slot for the session claimed under `key`, yielding whether it may start: not where the run was
        stopped while it waited, nor where a run beside has the round (`_run_beside`) — its claim is freed so the start, or
        that run's end, dispatches it again, and the body starts nothing. Its round stands on the record while it runs.
        Checked only before the wait, a queued session started and signed after `stopped` was read (critic over
        f622997)."""
        def put(get):
            """The round put on the record in one act of the store, unless a run beside has it; a dead process's go."""
            nonlocal starts
            if starts := not _run_beside(get, key):
                return {ROUNDS: json.dumps({**{k: by for k, by in json.loads(get(ROUNDS) or "{}").items() if alive(by)},
                                            key: THIS_PROCESS})}
            return {}
        with lane:
            if starts := self._engine.stops.paused() is None:
                self._engine.graph.swap_settings(put)
            if not starts:
                self._seen.discard(key)
            try:
                yield starts
            finally:
                if starts:
                    self._engine.graph.swap_settings(lambda get: {ROUNDS: json.dumps(
                        {k: by for k, by in json.loads(get(ROUNDS) or "{}").items() if k != key})})

    def _door(self, task_id: TaskId, key: str, body) -> None:
        """THE ONE DOOR A ROUND ENDS THROUGH — an executor's, a consent's, a scope's — whatever it raised: the execution
        place down is the project's stop or the node's wait, and the round comes back once it lifts (`_wait_out_limit`);
        anything else is the system's fault, never the node's: a tech report on the node, with its class and place — a
        repeat of one stops a project a machine holds for a person (`Engine.round_failed`) —, and the node PARKED for its issuer, no second session (the author: «перезапуск … сливать токены вместо решения»). Raised before a
        round's own `try`, the thread died with the key spent and nothing on the record: a graph which simply stops."""
        try:
            body()
        except Exception as e:                          # noqa: BLE001 — every end of a round is on the record
            if _the_place_is_down(self._engine, e, task_id):
                return self._wait_out_limit(task_id, key, "the round's")
            if isinstance(e, RoleLost):       # …gone as its round began: the round freed, it starts once the role is back
                self._seen.discard(key)
                return self._say_lost(task_id, str(e.why))
            log.exception(f"delegate: the round of {task_id} failed in the system: {e}")
            at = next(iter(traceback.extract_tb(e.__traceback__)[-1:]), None)
            what = f"{type(e).__name__}" + (f" at {Path(at.filename).name}:{at.lineno}" if at else "")
            try:
                self._engine.round_failed(task_id, f"{what}: {e}")
                self._engine.emit_info("delegate", f"{task_id}: its round failed in the system ({what}) — a tech "
                                                   f"report is on the record; the node is PARKED where it stands for "
                                                   f"its issuer, nothing signalled on its behalf")
                self._engine.parking.park_execution(task_id, note=f"its round failed in the system ({what})")
            except Exception:                           # noqa: BLE001 — the record failed too: a few more tries, spaced
                log.exception(f"delegate: the failed round of {task_id} could not be put on the record")
                with contextlib.suppress(Exception):    # …its line on the feed may fail as the record did
                    self._redial(task_id, key, "its round failed, and so did its record")

    def _into(self, ids) -> None:
        """The rounds of `ids` begin — never while the project's places are being cleared (`_clear_places`)."""
        with self._claim_lock:
            while self._clearing:
                self._cleared.wait()
            self._running.update(ids)

    def _out(self, ids) -> None:
        """The rounds of `ids` ended: what waited for their sessions' processes to be gone runs now (`_when_out`), and
        the loop is woken — a delivery's validation, held back while its process lived, waited for the next poll."""
        with self._claim_lock:
            self._running.difference_update(ids)
            held = [(tid, fn) for tid in ids for fn in self._held_back.pop(str(tid), ())]
        for tid, fn in held:
            threading.Thread(target=fn, args=(tid,), daemon=True).start()
        self._dirty.set()

    def _when_out(self, tid, fn) -> bool:
        """Held back while a session runs in the node's place — `fn(tid)` once its round ends (`_out`): a join or a
        release beside a living process took its place from under it. True = held."""
        with self._claim_lock:
            if str(tid) in self._running:
                self._held_back.setdefault(str(tid), []).append(fn)
                return True
        return False

    def _claim(self, key: str) -> bool:
        """Claim a round for a node ONCE: True to the first caller, False to everyone after — and while a run in another
        process has it (`_run_beside`).

        The check and the write have to be one step. `dispatch_once` is called from the poll loop AND
        from the transition wake (that is the point of an event-driven dispatcher), so a bare
        `if key not in seen: seen.add(key)` lets two rounds through — and each spends a real agent
        call on the same contract."""
        with self._claim_lock:
            if key in self._seen or _run_beside(self._engine.graph.setting, key):
                return False
            self._seen.add(key)
            return True

    def _say_once(self, key: str, msg: str) -> bool:
        """Put one explanation of a non-event on the record, and only one. True when it was said.

        Every line built through here answers the same question — why did nothing happen to this
        node — and the dispatcher asks it again on every poll round, so the same sentence would
        land in the log for as long as the project sits. The KEY is what the sentence is about (a
        node, a role, a particular open set of children); it changes when the situation does, which
        is what keeps the next round's silence honest instead of lost. Seven sites wrote this rule
        out by hand before it had an owner."""
        if key in self._lapsed_said:
            return False
        self._lapsed_said.add(key)
        self._engine.emit_info("delegate", msg)
        return True

    def _signs_its_own_part(self, task) -> bool:
        """Sign a machine's own part on its self-check — an INTERNAL node, Del(child) = Del(parent), its issuer a machine
        whose moves the system makes, checked as that issuer left it (no checker appointed, nothing observing it). It
        self-verifies (§10.3): the verdict is its executor's own, read off the check its DELIVER recorded, its guarantee
        carried by the validation at the seam above. Unsigned, such a part sat in VALIDATING with no one to move it.
        True where this delivery is dealt with: signed, or its self-check not recorded and said so."""
        e = self._engine
        if (task is None or e.observed_here(task.id) or e.named_checker(task.id) is not None
                or str(e.graph.issuer_of(task.id)) != str(task.assignee) or not self._issuer_is_automated(task.id)):
            return False
        if (rec := e.current_exec_verdict(task.id)) is None or rec.get("verdict") not in (Verdict.PASS, Verdict.FAIL):
            self._say_once(f"selfcheck:{self._round_key(task, 'v:')}",
                           f"{task.id}: delivered with no self-check on the record — an internal node is signed on "
                           f"its executor's own check (§10.3): deliver again with `self_validation` and a report")
            return True
        passed_ = rec.get("verdict") == Verdict.PASS
        _signal(e, task.id, Signal.PASS if passed_ else Signal.FAIL, str(task.assignee),
                **({} if passed_ else {"failed_criteria": tuple(rec.get("failed_criteria") or
                                                                (c.name for c in task.spec.criteria))}))
        return True

    def _say_it_self_verifies(self, s: dict, task) -> None:
        """Say, once per delivery, that no validator is coming and why (§10.3) — or who checks it instead."""
        if (who := self._engine.named_checker(task.id)) is not None:
            self._say_once(f"internal:{self._round_key(task, 'v:')}",
                           f"{s['task_id']}: delivered, and checked by {who}, whom its issuer appointed — not the "
                           f"validator: its PASS waits on {who}'s `record_verdict`")
            return
        self._say_once(
                f"internal:{self._round_key(task, 'v:')}",
                f"{s['task_id']}: delivered and checked by its holder, not the validator — below the "
                f"seam a node self-verifies (§10.3), its guarantee carried by the validation of the "
                f"result above it. Its issuer ({self._engine.graph.issuer_of(TaskId(s['task_id']))}) "
                f"signs PASS/FAIL"
                + ("; `validate_result` checks it first when asked" if self._engine.held_in_chat(task.id) else "")
                + (f"; `set_checker(task_id={s['task_id']}, checker=validator)` at the person's choice has the validator "
                   f"check every delivery" if self._engine.checker_choosable(task.id)
                   and signs_as(self._engine.graph.issuer_of(task.id), _config_agent_id()) else "") + ".")

    def _say_it_waits_for_its_children(self, s: dict, task) -> None:
        """Say, once per open set, which children a delivered parent is still aggregating."""
        _open = [f"'{k.id}' is {k.state.name}" + (" (its result still joining)" if k.state == State.DONE else "")
                 for k in self._engine.joins.open_parts(TaskId(s["task_id"]))]
        if _open:
            self._say_once(
                f"kids:{s['task_id']}#{','.join(sorted(_open))}",
                f"{s['task_id']}: delivered, but not validated yet — it aggregates "
                f"children that have not settled ({'; '.join(_open)}). A verdict now "
                f"would be refused at the gate, so none is spent. Drive those nodes; "
                f"validation follows by itself.")

    def _issuer_speaks_first(self, task) -> bool:
        """Does a machine validation of this node wait for its issuer: a turn in flight on it, or a question he has not
        had his say on (`issuer.answer_owed_first`)?"""
        asked = answer_owed_first(self._engine, self._agents, self._issuer_turns_ended, task)
        if asked or f"q:{task.id}" in self._seen:
            self._say_once(f"first:{self._round_key(task)}#{asked}",
                           f"{task.id}: delivered, and its issuer answers first ({asked or 'a turn in flight'}): "
                           f"his answer and the signature are one party's, so the validation starts after it")
            return True
        return False

    def _dispatch_validation(self, s: dict, task, it: tuple, started: list) -> bool:
        """Act on a delivery that is waiting to be validated. True when this step is done with.

        Three of the four ways out are a SENTENCE and no thread: the issuer keeps the
        signature, the node self-verifies, or it is still the AND over children that have
        not passed. Only the fourth spends money.
        """
        if s.get("action") == Action.VALIDATE and self._signs_its_own_part(task):
            return True
        # …where none, nothing starts, nothing is published bound, nothing is said
        _validator = validator_here(self._engine, self._agents, task)
        # PUBLISHED FOR THE DOORS, the way the roster already is. The doors announce "an independent
        # validator is bound to this node" and could not say WHICH — the layer gate forbids them the
        # registry, and rightly — so five strangers went to the log to discover that the validator
        # belonged to another project and stood in a directory holding none of their work.
        if _validator and _validator != STANDALONE:
            _cfg = self._agents.get(str(_validator)) or {}
            self._engine.workforce.publish_bound_validator(
                TaskId(s["task_id"]),
                {"id": str(_validator), "project": _cfg.get("project"),
                 "workdir": node_workspace(self._engine, self._agents, s["task_id"]) or _cfg.get("workdir")})
        if s.get("action") == Action.VALIDATE and _validator is not None:
            # A HUMAN ISSUER KEEPS THEIR VERDICT — and not the validation. Skipping the whole path
            # meant a person who had registered an `llm-validator` and bound it to their executor
            # got nothing at all: the node sat in VALIDATING with the instrument idle, on both
            # doors, while `register_agent` promised it fires "on EVERY delivery" (measured
            # 2026-08-21). Registering an instrument IS asking for the validation; §10.2 keeps only
            # the signature theirs. So it runs and RECORDS, and the person signs.
            _sign = (_validator != STANDALONE and self._issuer_is_automated(TaskId(s["task_id"]))
                     and not self._engine.holder_signs(TaskId(s["task_id"])))
            # AN APPOINTED OBSERVER'S FAIL ALREADY STANDS on this delivery (Inv-2): the system's issuer
            # signs it, rather than paying for a validation whose PASS the record door would refuse. The
            # replay of standing verdicts skips hand records, so a binding hand FAIL — the issuer's own —
            # left the node in VALIDATING with a validation started every round (critic, 2026-09-27).
            if _sign and ((_ob := self._engine.pass_blocked_by(TaskId(s["task_id"]))) or {}).get(
                    "kind") == "observed_fail":
                if _signal(self._engine, TaskId(s["task_id"]), Signal.FAIL,
                           str(self._engine.graph.issuer_of(TaskId(s["task_id"]))), failed_criteria=tuple(_ob["fails"]),
                           reason=f"an appointed observer recorded this delivery FAIL on {', '.join(_ob['fails'])}"):
                    started.append(f"fail:{s['task_id']}")
                return True
            if (held := validation_held(self._engine, task)) == "internal":
                # §10.3: an INTERNAL node (its Del is its parent's) self-verifies, and no
                # independent validator is spawned — but nothing then SIGNS it either, so the
                # node sits in VALIDATING until its issuer acts. Measured 2026-08-20 on the
                # shipped autonomous demo, whose whole subtree is delegated to ONE executor:
                # every child is internal by construction, the delivery landed in 57 seconds,
                # and the graph then stood still for half an hour with nothing to read. Said
                # once per delivery; the decision itself stays the issuer's.
                self._say_it_self_verifies(s, task)
                return True
            if held == "children":
                # …and say which children, once. Skipping is right — the verdict would be
                # rejected at the gate (Thm 1: the parent is the AND over its children) — but in
                # silence a delivered parent looks like a validator that never came. Measured
                # 2026-08-20 on a live run: a root sat in VALIDATING for nineteen minutes after
                # its own repair added a child, with `busy: []` and nothing to read.
                self._say_it_waits_for_its_children(s, task)
                return True
            # …AND NOTHING IS SPENT VALIDATING A CONTRACT THAT IS EMPTY. V is the conjunction over the
            # node's criteria (§2); over the empty set it is vacuously true, which is not a
            # validation — and the engine refuses to RECORD such a verdict, by name, at the register.
            # The refusal sat downstream of the spend: a stranger's criteria-less node burned TWO
            # paid validator dispatches before "AUTOMATIC VALIDATION GAVE UP", while
            # `record_verdict` on the same node answered instantly and correctly (MCP door, wave 24,
            # 2026-09-04). Deciding not to pay is the same question, asked before the money.
            if held == "criteria":
                self._say_once(
                    f"nocriteria:{self._round_key(task, 'v:')}",
                    f"{s['task_id']}: delivered and NOT validated — it has no criteria, so there is "
                    f"nothing a verdict could be ABOUT (V is the conjunction over a node's "
                    f"criteria, §2, and over an empty set it is vacuously true). No instrument is "
                    f"spent on it. Give it criteria (`edit_criteria`) and it is validated on the next "
                    f"delivery.")
                return True
            if _sign and self._issuer_speaks_first(task):
                return True
            if _sign and pass_held_by_parts_outside(self._engine, self._agents, task.id, it):
                return True                             # …not paid for: no verdict on that commit could be signed
            if self._claim(self._round_key(task, "v:")):
                started.append(f"validate:{s['task_id']}")
                threading.Thread(target=self._validate_queued,
                                 args=(TaskId(s["task_id"]), it, _sign), daemon=True).start()
            return True
        return False

    def _dispatch_steps(self, out: dict, started: list) -> None:
        """Act on each frontier step: fire the instrument on a delivery, or spawn work.

        `dispatch_once` is one poll ROUND — publish the roster, resolve ready blocks, then
        act — and the acting had grown to a hundred and thirty statements inside it, so the
        round's own shape was invisible. This is the acting; the round is what calls it."""
        waits = self._engine.start_waits()
        for s in out.get("steps", []):
            task = self._engine.graph.get_task(TaskId(s["task_id"]))
            # THE WHOLE GENERATION, not the iteration: it is what `_round_key` keys the round on,
            # and the staleness guard has to ask the same question the dedup key answers.
            it = generation_of_task(task)
            # …and ONE SESSION AT A TIME IN A NODE'S PLACE: a revised node gets a new round while the session of the
            # superseded version is still writing there, and a second one beside it would deliver what both wrote —
            # nor a validation beside it: asked first, a delivery's validation started while the process that handed
            # it in still ran, and read a place its commands still wrote
            if (self._carried_by_a_scope(task) or s["task_id"] in self._running
                    or self._dispatch_validation(s, task, it, started)):
                continue
            if s.get("action") not in SPAWNABLE_ACTIONS or (task is not None and self._split_owed_said(task)):
                continue
            if not self._deps_ready(TaskId(s["task_id"]), waits) or self._being_rewritten(s["task_id"]):
                continue                   # spawning before the producers deliver ⇒ instant BLOCK; mid-rewrite ⇒ waste
                                           # EVERY executor spawn, not the first one only: the gate
                                           # asked its question on `accept` alone, so a node already
                                           # past that step — resumed after a cleared block, re-queued
                                           # out of REWORKING, or given a Dep AFTER it started — was
                                           # spawned against an input that does not exist yet, and
                                           # blocked itself on arrival. A paid run whose only possible
                                           # outcome is the BLOCK it already reported.
            # A PARENT IS NOT A LEAF, AND ITS WORK IS ITS CHILDREN'S. The dispatcher spawned an
            # executor on a node with children that had never run: the run re-did at the parent what
            # the children were about to do, and the node then sat in VALIDATING for 24 minutes while
            # they caught up (HTTP door, 2026-09-02). `next_steps` never offered it — it said
            # `review`, the plan step — so the two rules disagreed about what is actionable, and the
            # frontier was right: a non-leaf aggregates (Thm 1), it does not execute. Delivering the
            # aggregate is still the parent's own act, so DELIVER stays spawnable; what is refused is
            # starting the WORK of a node whose children have not settled.
            if (s.get("action") == Action.ACCEPT and task is not None and task.state == State.OFFERED
                    and self._engine.graph.get_active_children(task.id)
                    and (self._agents.get(s.get("assignee") or "") or {}).get("kind") == "llm-executor"
                    and self._admissible(task.id)):
                # …BUT ITS CONSENT IS ITS OWN, and nobody else can give it (Inv-1): a system-held
                # parent that is offered a version — first issue, an accepted dispute, an extension —
                # is asked for exactly that, with no work spawned.
                if self._claim(self._round_key(task, "consent")):
                    started.append(s["task_id"])
                    threading.Thread(target=self._consent_guarded,
                                     args=(task.id, s["assignee"]), daemon=True).start()
                continue
            if (s.get("action") == Action.FIX and task is not None and any(
                    k.state != State.DONE for k in self._engine.graph.get_active_children(task.id))):
                continue       # a repaired or new child is still on its way: re-aggregating now pays for a
                               # delivery that cannot pass, and spends the parent's rework budget on it
            if (s.get("action") in (Action.ACCEPT, Action.EXECUTE)
                    and (_kids := self._engine.graph.get_active_children(TaskId(s["task_id"])))):
                self._say_once(
                        f"parent:{s['task_id']}",
                        f"{s['task_id']}: not spawned — it has children ({', '.join(str(k.id) for k in _kids)}) "
                        f"and a parent's result is the AND over them (Thm 1). Its executor runs when "
                        f"they have passed and there is an aggregate to deliver.")
                continue
            if s.get("action") == Action.ACCEPT and not self._admissible(TaskId(s["task_id"])):
                # …and SAY SO, once per node. The gate is right (§11.5: a plan that has not passed
                # its checks does not start, and the ACCEPT would be refused with the executor's
                # work), but silence made it indistinguishable from a dead dispatcher. Measured on
                # the shipped `autonomous_org` demo, which drives only this loop and never the
                # frontier's own review step: two children sat in OFFERED for half an hour over an
                # empty workspace, with nothing anywhere saying why.
                _p = self._engine._graph.get_parent(TaskId(s["task_id"]))
                if _p is not None:
                    self._say_once(
                        f"gate:{s['task_id']}",
                        f"{s['task_id']}: not started — its parent's plan ('{_p.id}') is not "
                        f"admitted to execution yet (§11.5). `next_steps` names the step that opens "
                        f"it: review_decomposition(task_id={_p.id}), or closing the holes it lists. "
                        f"Nothing is lost; dispatch resumes the moment the plan passes.")
                continue
            hands, cfg = performer(self._engine, self._agents, s.get("assignee"), task)
            if cfg is None:
                self._say_whose_it_is(s, task)
                continue
            if cfg.get("kind") != "llm-executor":
                self._engine.emit_info("delegate",
                                       f"{s['task_id']}: Del={s['assignee']} is a registered "
                                       f"{cfg.get('kind')} — not an executor kind, nothing to start")
                continue
            if self._waits_for_its_holder(s, task, hands):
                continue
            if self._owner_gone(s, cfg, hands):
                continue
            if not self._claim(self._round_key(task)):
                continue
            started.append(s["task_id"])
            threading.Thread(target=self._run_guarded,
                             args=(TaskId(s["task_id"]), s["assignee"], it), daemon=True).start()

    def _say_lost(self, task_id, why: str) -> None:
        """Say, once, that nothing starts on a node whose performer is gone (`said_lost`)."""
        self._say_once(f"lost:{why}", f"{task_id}: not started — {why}")

    def _say_whose_it_is(self, s: dict, task) -> None:
        """Say, once, why no session starts on a node with no role to perform it. Its consent names a session's role that is
        gone: it waits for nobody else's signal, and nothing of it starts elsewhere. Else its Del is unregistered — a human,
        or an external system: the dispatcher stays passive, correctly — but said once, because a node that simply never
        starts looks like a broken dispatcher. The live case that made this matter: a plan repair ADDED a child, which was
        created with its author's own id rather than a registered executor's, and in a delegated run it landed on nobody."""
        at = performed_in(self._engine, self._agents, task)
        if at is not None and at["lost"]:
            return self._say_lost(task.id, said_lost(task.id, at["hands"], at))
        self._say_once(
            f"unowned:{s['task_id']}#{s.get('assignee')}",
            f"{s['task_id']}: not started — Del is '{s.get('assignee')}', which is not a "
            f"registered executor, so this node waits for THAT party's own signals. "
            f"If it was meant to be delegated, `reassign` it to a registered role; if "
            f"it is yours, drive it yourself (`next_steps` carries its directive).")

    def _owner_gone(self, s: dict, cfg: dict, hands: str) -> bool:
        """Is the party that registered the performing role gone? Nothing is cancelled and no state moves — the node
        keeps its place and resumes the moment the owner returns; what stops is the spawning of work nobody is waiting
        for. Said ONCE per role, because the alternative is a line per dispatch cycle for as long as the project sits."""
        if self._agents.owner_is_live(hands):
            self._lapsed_said.discard(hands)
            return False
        self._say_once(hands, f"{s['task_id']}: {hands}'s owner ({cfg.get('client')}) is gone — dispatch for that "
                              f"role stops here; nothing is cancelled, and it resumes when the same owner returns")
        return True

    def _waits_for_its_holder(self, s: dict, task, hands) -> bool:
        """A holder's node offered and not yet consented to: THE HOLDER'S CONSENT IS ITS OWN (Inv-1) — its hands start
        after its ACCEPT, never in its place. Said once."""
        if self._agents.get(s.get("assignee") or "") is not None or task is None or task.state != State.OFFERED:
            return False
        self._say_once(f"own-consent:{s['task_id']}",
                       f"{s['task_id']}: waits for its holder's ACCEPT — {hands} performs it in a clean session once "
                       f"{s['assignee']} has consented to the contract")
        return True

    def _session_scope(self, task):
        """`session_scope` over this dispatcher's engine and roster."""
        return session_scope(self._engine, self._agents, task)

    def _carried_by_a_scope(self, task) -> bool:
        """Is this node's work and validation its scope's (`_dispatch_scopes`)? Then nothing of its own is
        spawned, and that is said once."""
        top = self._session_scope(task)
        if top is not None:
            self._say_once(f"scope:{task.id}#{top.id}",
                           f"{task.id}: carried by the session of scope '{top.id}' — one executor session builds "
                           f"every node of it and one validation checks each node's own criteria")
        return top is not None

    def _scope_key(self, members: list, prefix: str = "") -> str:
        """The dedup key of a scope's round: every node's generation and state — a round is one per visit of the
        scope, so a node answered or re-delivered makes the next one."""
        return prefix + ";".join(f"{m.id}#" + "#".join(str(g) for g in generation_of_task(m)) + f"@{m.state.name}"
                                 for m in members)

    def _dispatch_scopes(self, started: list) -> None:
        """Start what each scope carried by one session is ready for: its one validation, once every node of it
        is delivered, done, or a whole waiting for its parts to pass; else its one session, once every open node
        may start."""
        tops = {}
        for t in self._engine.all_tasks():
            if self._engine.graph.get_active_children(t.id) and (top := self._session_scope(t)) is not None:
                tops[str(top.id)] = top
        for top in tops.values():
            members = self._engine.scope_members(top.id)
            # …nor while its validation signs: `_sign_scope` moves the nodes one by one, and a session started between a
            # part's FAIL and its consumer's re-presentation worked the part alone — one round paid as two sessions
            if (str(top.id) in self._signing
                    or any(str(m.id) in self._running or self._being_rewritten(m.id) for m in members)):
                continue
            ready = self._scope_ready(top, members)
            # …and a delivery does not wait for what cannot come now: with no session to start (a sibling's dispute
            # open, a block, a parked scope) the delivered nodes are validated rather than left to their bound —
            # a good delivery lapsed to ESCALATED behind a sibling's hour-long dispute (critic, 2026-09-28)
            if (any(m.state == State.VALIDATING for m in members) and (not ready or all(
                    m.state in (State.VALIDATING, State.DONE) for m in members))):
                if any(unread.blocker(self._engine.graph, m.id) for m in members):
                    continue                    # …one validation over them all: it would rest on that member's move
                sign = self._issuer_is_automated(top.id) and not self._engine.holder_signs(top.id)
                if sign and self._issuer_speaks_first(top):
                    continue
                if self._claim(self._scope_key(members, "sv:")):
                    started.append(f"validate-scope:{top.id}")
                    self._signing.add(str(top.id))
                    try:
                        threading.Thread(target=self._validate_scope_guarded,
                                         args=(top.id, self._scope_key(members), sign), daemon=True).start()
                    except BaseException:      # …a thread never started would skip its top for good (Inv-8)
                        self._signing.discard(str(top.id))
                        self._seen.discard(self._scope_key(members, "sv:"))
                        raise
            elif ready and self._claim(self._scope_key(members)):
                started.append(f"scope:{top.id}")
                threading.Thread(target=self._scope_guarded,
                                 args=(top.id, str(top.assignee), self._scope_key(members)), daemon=True).start()

    def _scope_ready(self, top, members: list) -> bool:
        """May the scope's session start? Some node is open and none waits on an answer, every open node is
        admitted to execution (§11.5), no split in it is refuted or owed, every producer outside the scope has
        passed, and its executor is here. A refuted split is its executor's repair — a revision, not a
        re-delivery, which the re-delivery gate refuses — and an owed one its executor's split: a session
        before either is a paid run whose every report is refused (measured: two such, then parked)."""
        open_ = [m for m in members if m.state.name in EXECUTOR_STATES]
        if not open_ or any(m.state.name not in (*EXECUTOR_STATES, "VALIDATING", "DONE") for m in members):
            return False
        own_consent = self._agents.get(str(top.assignee)) is None   # a holder's hands: it consents, they never do
        if (not self._agents.owner_is_live(performer(self._engine, self._agents, top.assignee, top)[0])
                or (own_consent and any(m.state == State.OFFERED for m in open_))
                or self._engine.parking.is_execution_parked(top)
                or any(unread.blocker(self._engine.graph, m.id) for m in open_)
                or any(self._engine.decomposition_refuted(m.id) or self._engine.dep_order_refuted(m.id)
                       for m in open_ if self._engine.graph.get_active_children(m.id))
                or any(self._split_owed_said(m) for m in open_)):
            return False
        inside, waits = {str(m.id) for m in members}, self._engine.start_waits()
        for f in {f for m in open_ for f in self._engine.producers_awaited(m.id, waits)} - inside:
            if (p := self._engine.graph.get_task(TaskId(f))) is None or p.state != State.DONE:
                return False                    # spawned before its producer delivers, it can only BLOCK
        held = [(m, why) for m in open_ if (why := self._engine.execution_blocked_by(m.id))]
        for m, why in held[:1]:
            self._say_once(f"gate:{m.id}", f"{top.id}: its scope's session not started — '{m.id}' is not "
                                           f"admitted to execution yet (§11.5): {why['why']}. The step that "
                                           f"opens it: {why['opens_with']}.")
        return not held

    def _scope_guarded(self, top_id: TaskId, executor_id: str, key: str) -> None:
        """A scope session under the concurrency cap, every node of the scope in flight while it runs."""
        ids = [str(m.id) for m in self._engine.scope_members(top_id)]
        self._into(ids)
        try:
            self._door(top_id, key, lambda: self._scope_slot(top_id, executor_id, key))
        finally:
            self._out(ids)

    def _scope_slot(self, top_id: TaskId, executor_id: str, key: str) -> None:
        with self._slot(self._cap.opening, key) as go:
            if go:
                self._scope_body(top_id, executor_id, key)

    def _scope_body(self, top_id: TaskId, executor_id: str, key: str) -> None:
        """Accept every open node top-down when the session starts — its executor's consent fixes the start
        of each obligation (Inv-1, §11.2) — run the one session, and give the round back once when nothing
        it reported took effect, then park the scope's top for its issuer."""
        members = self._engine.scope_members(top_id)
        if self._scope_key(members) != key or str(members[0].assignee) != executor_id:
            self._engine.emit_info("delegate", f"{top_id}: queued scope session is stale — slot released")
            return
        if (gone := missing_workdir(performer(self._engine, self._agents, executor_id, self._engine.graph.get_task(top_id))[1] or {})):
            self._seen.discard(key)
            self._say_once(f"nowd:{top_id}:{executor_id}", f"{top_id}: scope session not started - the workdir "
                                                          f"registered for '{executor_id}' ('{gone}') is not a directory")
            return
        if self._refused_here(top_id):
            self._seen.discard(key)
            return
        if waits := self._with_the_engine(*members):
            return self._one_retry_then_park(top_id, "a:", waits, claim=key, cut=waits)
        self._engine.parking.unpark_execution(top_id)
        # …the scope's one place made first, the commit it stands at each ACCEPT's: where their work starts
        start = None
        for m in members:
            if m.state == State.OFFERED and self._agents.get(executor_id) is not None:
                if start is None:
                    start = place_start(self._engine, self._agents, self._engine.graph.get_task(top_id))
                took = move(self._engine, m.id, Signal.ACCEPT, executor_id,
                            SessionPlace(self._engine, m.id, executor_id, start=start))
                if took.get("undecided"):      # …no session beside a consent that is still to land
                    return self._one_retry_then_park(top_id, "a:", why := str(took["why"]), claim=key, cut=why)
        mark = session_mark(self._engine, members)
        out = self._scope_runner(self._engine, top_id, executor_id, self._agents)
        if isinstance(out, dict) and out.get("status") in ("not_consented", "too_late", "stale"):
            return                    # a member re-offered or moved before the session began: not this round's
        if session_moved_nothing(self._engine, mark):
            self._after_unmoved(top_id, out if isinstance(out, dict) else {}, key)

    def _validate_scope_guarded(self, top_id: TaskId, key: str, sign: bool = True) -> None:
        """The scope's one validation under the concurrency cap. A run that yields no verdict gets one more;
        after that the scope's top waits for its issuer, as a node's validation does."""
        vkey = "sv:" + key
        queued: list = []
        try:              # …the queueing inside: raised before the `finally`, it left the top skipped for good (Inv-8)
            try:
                queued += [self._engine.claims.queue_validation(m.id) for m in self._engine.scope_members(top_id)
                           if m.state == State.VALIDATING]
            except BaseException:
                self._seen.discard(vkey)     # …no run began: its claim freed, the next pass validates it
                raise
            self._validate_scope_body(top_id, key, vkey, sign)
        finally:
            for q in queued:
                self._engine.claims.dequeue_validation(q)
            self._signing.discard(str(top_id))
            self._dirty.set()            # …what the signatures opened is dispatched now, not at the next poll

    def _validate_scope_body(self, top_id: TaskId, key: str, vkey: str, sign: bool) -> None:
        """The scope's validation round under the cap (`_validate_scope_guarded`)."""
        with self._slot(self._cap.closing, vkey) as go:
            if not go:
                return
            if self._scope_key(self._engine.scope_members(top_id)) != key:
                return
            self._engine.parking.unpark_validation(top_id)   # a fresh attempt un-parks it
            try:
                ret = self._scope_validate(self._engine, top_id, self._agents, sign=sign)
            except Exception as e:                      # noqa: BLE001 — a failed run is not a verdict
                log.warning(f"auto-validate of scope {top_id} failed: {e}")
                _the_place_is_down(self._engine, e, top_id)
                ret = NOT_STARTED
            if ret == "rejected":
                self._seen.discard(vkey)                # revalidates, on the standing records, when the graph moves
            if ret in ("pass", "fail", "recorded", "no-instrument", "rejected"):
                return
            self._after_no_verdict(top_id, vkey, ret, "the scope's validator's")

    def _publish_the_roster(self) -> None:
        """Who is on the roster, for every reader of the graph: before the stop's return, for a project stands stopped
        after every server start and its finished run read «this name is not on the validator roster» under the very
        validator the page lists (ui stream, 2026-11-03)."""
        # the FSM accepts a registered validator's PASS/FAIL as the issuer's role-V instrument (§10.3)
        _roster = self._agents.list()
        publish_the_instruments(self._engine, _roster)
        # …AND WHOSE EACH ONE IS. The set above says an instrument EXISTS on this server; it cannot
        # answer whether one will validate a given node, and the surfaces asked it as though it could:
        # a user whose project had registered nothing was told on every delivery that "an
        # independent validator is bound to this node — wait for it", because twenty-five roles
        # belonging to seventeen other projects were on the shared roster (HTTP door, wave 26,
        # 2026-09-06). They waited for a validator that could never come, and the same sentence warned
        # them off the one action that would have worked. The scope rule already exists in
        # `validator_for` (this project's roles first, then UNSCOPED ones, never another project's);
        # published here so the read surfaces can ask the same question.
        # …and WHO ELSE is registered, published downward for the read surfaces. `gfso.tools` is the
        # layer below this one (core+engine only, held by `test_layering`) and must not import the
        # dispatcher to find out that a node's Del is a machine — but it is the difference between
        # "the graph waits for a person" and "the dispatcher has it in hand", and a driving agent
        # reported itself blocked on a human over exactly that (2026-08-20).
        publish_the_workforce(self._engine, _roster)

    def _being_built(self) -> bool:
        """Is a wholesale build writing the graph now (`build.quiesced`)?"""
        return bool(getattr(self._engine, "_dispatch_quiesce", 0))

    def dispatch_once(self) -> list[str]:
        """One poll round (the testable unit): spawn executor runs for executor-ready steps AND the
        auto-validation for EVERY freshly delivered node (delegated or self-executed — one path;
        fires only when an llm-validator is registered AND the node's issuer is automated, else
        validation stays the issuer's act)."""
        if self._being_built():
            return []      # a wholesale build/rebuild is mid-burst — dispatch on the settled graph only
        if self._engine.stops.undecided():
            return []      # …nor beside a run that has the project: its containers are that run's, none ended (`_rest`)
        self._publish_the_roster()
        self._clear_what_waited()
        if unread_streams(self._engine) or self._engine.stops.paused() or self._over():
            self._rest()
            return []      # the user's STOP: nothing new starts; running sessions finish and their signals land
        if self._landing_left():
            self._rest()   # …between its tries, each of which starts what it needs again (a root that never landed held them)
        else:
            self._rested = False
        self._rejoin()     # a root's result that did not land is tried again (cheap: roots only)
        self._resolve_ready_blocks()
        answer_open_questions(self._engine, self._agents, self._claim, self._release_after_answer,
                              self._cap.closing, ISSUER_VERBS, self._issuer_attempts, self._issuer_owed, self._issuer_turns_ended)
        confirm_system_cancellations(self._engine, self._agents, lambda t: str(t.id) in self._running)
        cancel_dropped(self._engine, self._agents)
        reopen_refuted_passes(self._engine, self._agents)
        started = []
        out = self._engine.next_steps()
        if self._being_built():
            return []      # …nor on a graph read while a build that began after this pass wrote it: a goal issued a moment
            # before its split read as a leaf, and its executor was started on the whole. Its end wakes the next pass
        # A NODE THE PLAN GATE HOLDS BACK IS NOT A STEP — it is in `waiting`, because offering an
        # ACCEPT the engine refuses cost whoever obeyed it a call (measured on the MCP door
        # 2026-08-21). It still has to be SAID, once per node: a gate that only refuses is
        # indistinguishable from a dead dispatcher (the `autonomous_org` case, half an hour of
        # silence over an empty workspace).
        for w in out.get("waiting", []):
            # THE KIND, not the shape of a neighbouring field. This skipped an entry that had no
            # `opens_with`, on the assumption that dep-order waits carry none — they do, so a
            # dependency wait was narrated as a plan-gate hold, with a list repr and the wrong
            # canon citation (register 2026-08-22, finding 1).
            if w.get("kind") in ("dependency", "unread") or not (_opens := w.get("opens_with")):
                continue                       # dep-order waits are read from `waits_on` instead
            self._say_once(
                f"gate:{w['task_id']}",
                f"{w['task_id']}: not started — {', '.join(w['waits_on'])} is not admitted to "
                f"execution yet "
                f"(§11.5): {w['why']}. The step that opens it: {_opens}. Nothing is lost; dispatch "
                f"resumes the moment the plan passes.")
        self._dispatch_scopes(started)
        self._dispatch_steps(out, started)
        return started

    def _being_rewritten(self, task_id) -> bool:
        """`being_rewritten` for this dispatcher's engine."""
        return being_rewritten(self._engine, TaskId(task_id))

    def _fresh(self, task_id: TaskId, expect_gen: tuple, states: tuple,
               executor_id: str | None = None) -> bool:
        """TOCTOU guard: the dispatch decision can be minutes older than the semaphore slot (observed
        live — a queued second-generation run fired on a node that had DELIVERED meanwhile). Re-check
        the node right before spending an LLM run; a stale slot is dropped silently — if the node is
        genuinely actionable again, a later pass re-dispatches it under a fresh key.

        DEL IS PART OF WHAT GOES STALE. The check looked at the state and the iteration only, so a
        node REASSIGNED between the queue and the slot was still run as the old executor — and every
        signal that run made came back "exec-1 is not executor for root.matcher (executor=exec-2)".
        Measured on a live E3 run 2026-08-22: an ACCEPT, a second ACCEPT and a DELIVER all refused,
        the run paid for, and the graph stalled for ten minutes with the frontier repeating a step
        the dispatcher could not take.

        SO IS THE REST OF THE GENERATION. This compared `iteration` alone, while `_round_key` — the
        dedup key of the very same round — uses the whole (iteration, reopens, revisions) triple.
        The two halves of one fact disagreed: a node REVISED while its run sat in the queue got a new
        round key, so the dispatcher spawned a SECOND paid run, and this guard let the first one
        proceed as well — against a contract that no longer exists. Measured: two paid executor runs
        on one node, the node left in VALIDATING carrying the superseded delivery to be validated
        against the new criteria, and the run that did the right work having its DELIVER refused by
        the FSM. Both `revise` and `reopen` land the node in OFFERED, which is an executor state, so
        the state check catches neither."""
        if not (why := stale(self._engine, task_id, expect_gen, executor_id, states)):
            return True
        if executor_id is not None:
            self._free_if_moved(task_id, executor_id)
        self._engine.emit_info("delegate", f"{task_id}: queued run is stale ({why}) — slot released")
        return False

    def _free_if_moved(self, task_id: TaskId, executor_id: str) -> None:
        """A stale run's ROUND freed where Del moved: a reassignment moves no generation counter, so the round key is
        unchanged and a released slot would otherwise be a claim nobody ever spends — the node would sit forever."""
        t = self._engine.graph.get_task(task_id)
        if t is not None and str(t.assignee) != str(executor_id):
            self._seen.discard(self._round_key(t))

    def _one_retry_then_park(self, task_id: TaskId, tag: str, what: str, claim: str | None = None,
                             cut: "bool | str" = False, limit: bool = False, ended: str | None = None,
                             note: str | None = None) -> None:
        """A round that ended with NOTHING SIGNALLED: give it exactly one more, then park it and say so.

        Three things end a round that way — an unreadable report, a status word the contract does not
        define, and an exception anywhere in the spawn — and all three leave a node whose round key is
        already spent, i.e. one the dispatcher will never pick up again while the frontier goes on
        advertising the step. ACCEPT was already sent, so the node sits in EXECUTING, where only its
        deadline moves it — so the park is recorded for the issuer's frontier (`parked_executions`).
        `cut`: nothing was answered — a call cut, or what it says —, so the round is made again on its own budget first
        (`_redial`). Written ONCE because a rule kept in three places moves in one of them — which is how the
        unreadable-report case came to be handled and the other two did not.
        """
        t = self._engine.graph.get_task(task_id)
        if ended:
            # …its place's directories past its own disk bound: every session there is ended again, so no redial and no
            # retry — the issuer told why, at once (four redials and a retry each died within seconds, said as a cut)
            self._engine.emit_info("delegate", f"{task_id}: {what} — {ended}; the node is PARKED where it stands and "
                                               f"needs its issuer")
            self._engine.parking.park_execution(task_id, ended)
            return
        if limit and t is not None:
            return self._wait_out_limit(task_id, claim or self._round_key(t), "the session's")
        if cut and t is not None and self._redial(
                task_id, claim or self._round_key(t), cut if isinstance(cut, str) else
                "the session's call was CUT before it answered"):
            return
        key = self._round_key(t, tag) if t is not None else None
        if key and key not in self._retried:
            self._retried.add(key)
            self._seen.discard(claim or self._round_key(t))
            self._dirty.set()
            self._engine.emit_info("delegate", f"{task_id}: {what} — one retry")
        else:
            self._engine.emit_info(
                "delegate", f"{task_id}: {what} twice — the node is PARKED where it stands and "
                            f"needs its issuer; nothing was signalled on its behalf")
            # …and said where the ISSUER reads, not only in the log (the frontier's step for the node) — with what the
            # disk's watch said of its last end, where it was that (critic: a place just under its bound lost its cause)
            self._engine.parking.park_execution(task_id, note=f"{what} twice" + (
                f"; its last was ended by the disk's watch: {note}" if note else ""))

    def _consent_guarded(self, task_id: TaskId, executor_id: str) -> None:
        """A consent round under the concurrency cap, through the one door every round ends by (`_door`)."""
        key = self._key_of(task_id, "consent")
        self._door(task_id, key, lambda: self._consent_body(task_id, executor_id, key))

    def _consent_body(self, task_id: TaskId, executor_id: str, key: str) -> None:
        """One that moves nothing ends as any session does (`_after_unmoved`)."""
        with self._slot(self._cap.opening, key) as go:
            if not go:
                return
            t = self._engine.graph.get_task(task_id)
            if t is not None and (waits := self._with_the_engine(t)):
                return self._one_retry_then_park(task_id, "a:", waits, claim=key, cut=waits)
            out = self._consent(self._engine, task_id, executor_id, self._agents)
            if out.get("status") not in ("accepted", "challenged", "not_offered", "superseded"):
                self._after_unmoved(task_id, out, key, "c:")

    def _run_guarded(self, task_id: TaskId, executor_id: str, expect_gen: tuple = (0, 0, 0)) -> None:
        """An executor round in flight from its claim to its process's end, ended through the one door (`_door`)."""
        key = self._key_of(task_id)
        self._into([str(task_id)])
        try:
            self._door(task_id, key, lambda: self._run_guarded_body(task_id, executor_id, expect_gen))
        finally:
            self._out([str(task_id)])

    def _run_guarded_body(self, task_id: TaskId, executor_id: str, expect_gen: tuple) -> None:
        with self._slot(self._cap.opening, self._key_of(task_id)) as go:
            if not go or not self._fresh(task_id, expect_gen, EXECUTOR_STATES, executor_id):
                return
            # ACCEPT FIXES THE START OF THE OBLIGATION (§11.2) — so it is sent when the work
            # STARTS, not when the report comes back. Wrapping the finished report into
            # ACCEPT+DELIVER put both signals at the END: the node sat in OFFERED for its entire
            # working life and crossed EXECUTING in an instant. Measured 2026-08-20 on three leaves
            # — ACCEPT and DELIVER carried the IDENTICAL timestamp on every first delivery, and
            # files were on disk 25-53 s before the graph admitted the node had started. No view,
            # the UI included, could show work in progress, because no interval held that fact:
            # "trust, but see" (§19.1) has nothing to see. The executor's consent is still its own
            # report — a spawned executor that never reports leaves the node in EXECUTING, where
            # `EXECUTOR_STATES` picks it up again exactly as before.
            # THE PLACE IS ASKED BEFORE THE OBLIGATION IS FIXED. `run_executor` refuses a role whose
            # workdir is gone, but by the time it is called the ACCEPT below has already moved the
            # node OFFERED → EXECUTING and this round's key is spent — so the refusal said "the node
            # stays where it is" while the node had in fact been started and would never be picked
            # up again, even after the directory was restored. Same liveness as the transport crash
            # it replaced, with a better sentence: exactly the shape this repository keeps paying
            # for. Asked here, nothing is signalled, and the ROUND IS FREED, so putting the
            # directory back is enough for the next pass to dispatch the node.
            _gone = missing_workdir(performer(self._engine, self._agents, executor_id, self._engine.graph.get_task(task_id))[1] or {})
            if _gone:
                _t0 = self._engine.graph.get_task(task_id)
                if _t0 is not None:
                    self._seen.discard(self._round_key(_t0))
                self._say_once(
                    f"nowd:{task_id}:{executor_id}",
                    f"{task_id}: not started - the workdir registered for '{executor_id}' "
                    f"('{_gone}') is not a directory{_resolution_note(_gone)}. Nothing was "
                    f"signalled and the node is where it was; re-register the role against the "
                    f"directory the work is really in, and the next pass dispatches it.")
                return
            if self._refused_here(task_id):
                if (_t0 := self._engine.graph.get_task(task_id)) is not None:
                    self._seen.discard(self._round_key(_t0))
                return
            # …AND THE ONCE IS RELEASED WHEN THE PLACE COMES BACK. Kept forever, "once" means once
            # per server lifetime: a directory that goes away, returns, and goes away again is held
            # back in silence the second time — the same shape as the owner-departure notice, which
            # discards its own key when the owner returns.
            self._lapsed_said.discard(f"nowd:{task_id}:{executor_id}")
            if (_t := self._engine.graph.get_task(task_id)) is not None and (waits := self._with_the_engine(_t)):
                return self._one_retry_then_park(task_id, "a:", waits, cut=waits)
            self._engine.parking.unpark_execution(task_id)                     # a fresh run un-parks it
            _t = self._engine.graph.get_task(task_id)
            if _t is not None and _t.state.name == "OFFERED" and self._agents.get(executor_id) is None:
                self._seen.discard(self._round_key(_t))   # a holder's node re-offered while queued: its
                return                                    # consent, not ours; the round waits for it
            if _t is not None and _t.state.name == "OFFERED" and not self._accepted(_t, executor_id):
                return
            # WHETHER ANYTHING TOOK EFFECT, by the node's ACCEPTED log entries: a BLOCK and its resolution
            # during the run move no generation, and on this clock can re-enter EXECUTING within the same
            # tick, so neither the generation nor the entry time tells a new visit from the old one. Every
            # accepted transition is an entry (Thm 11); a refused one is not counted.
            _before = self._engine.accepted_moves(task_id)
            out = self._runner(self._engine, task_id, executor_id, self._agents)
            out = out if isinstance(out, dict) else {}
            if out.get("status") == "not_consented":
                # …the holder's consent, not ours: the round freed, and it waits for that (once ACCEPTed, it runs)
                return self._seen.discard(self._key_of(task_id))
            if out.get("status") == "too_late":
                return                    # the clock hands it to its issuer (§12.2)
            if out.get("status") == "stale":
                return self._free_if_moved(task_id, executor_id)   # moved by another party in its preamble
            if out.get("status") == "unmoved":
                return self._after_unmoved(task_id, out)
            # DID THE NODE LEAVE THE EXECUTOR'S HANDS? Asked of the GRAPH, not of the round's status word: a move the
            # engine stopped on, or one taken back, ends the round with the node where it was and its key spent — and
            # the node sat to its deadline while its issuer read "being worked on". One retry, then parked.
            _now = self._engine.graph.get_task(task_id)
            if (_now is not None and _now.state.name in EXECUTOR_STATES
                    and self._engine.accepted_moves(task_id) == _before):
                _unheard = out.get("status") == "unheard" and "the engine stopped on its move"
                self._one_retry_then_park(task_id, "u:", _unheard or f"its session ended {out.get('status')!r} and no signal "
                                                                     f"took effect (see the log for the refusal)",
                                          cut=self._with_the_engine(_now) or _unheard or bool(out.get("cut")),
                                          limit=bool(out.get("limit")), ended=out.get("past_disk"),
                                          note=out.get("disk_ended"))

    def _accepted(self, t, executor_id: str) -> bool:
        """The round's ACCEPT, its place made first: the commit it stands at is where the work starts (`place_start`).
        Not taken, no session: one spawned on a node still OFFERED is refused every move but a challenge — and one no one
        refused is asked after again, on its own budget (`_redial`)."""
        took = move(self._engine, t.id, Signal.ACCEPT, executor_id, SessionPlace(
            self._engine, t.id, executor_id, start=place_start(self._engine, self._agents, t)))
        if not took.get("accepted"):
            what = str(took["why"]) if took.get("undecided") else f"its ACCEPT was not taken ({took.get('error')})"
            self._one_retry_then_park(t.id, "a:", what, cut=bool(took.get("undecided")) and what)
        return bool(took.get("accepted"))

    def _after_unmoved(self, task_id: TaskId, out: dict, claim: str | None = None, tag: str = "u:") -> None:
        """A session that reads its answers ended with nothing moved. What stops the project, a place past its disk bound,
        a cut transport and a move the engine stopped on go as for any round (`_one_retry_then_park`). Ended by a bound of
        the system's, its round goes on where it stood (`--resume`): its time cap at once (`_continued`), its turn cap with
        the one more round any unread end gets. Ended BY ITSELF — past a refusal, or having called nothing — it is PARKED
        for its issuer with that cause: a refusal it read in its turn, where it could lift it (§12.16 ii), and nothing it
        wrote is a move; another session over the same contract is the restart the author refused («перезапуск … сливать
        токены вместо решения»), and what may change is its issuer's: re-ASSIGN or CANCEL (§12.13)."""
        bound, said, unheard = out.get("bound"), out.get("refused"), out.get("status") == "unheard"
        if not (unheard or any(out.get(k) for k in ("past_disk", "limit", "cut"))):
            if bound == TIMED_OUT:
                return self._continued(task_id, claim)
            if not bound:
                how = (f"its session ended with nothing moved, its last call refused in these words: {quoted(said)}" if said
                       else "its session ended by itself having called nothing: nothing it wrote is a move")
                self._engine.emit_info("delegate", f"{task_id}: {how} — PARKED for its issuer; no second session")
                return self._engine.parking.park_execution(task_id, note=how)
        self._one_retry_then_park(
            task_id, tag, "the engine stopped on its move" if unheard else
            "the session was ended by its time cap with nothing moved" if bound == TIMED_OUT else
            "the session reached its turn cap with nothing moved" if bound else
            "the session ended with nothing moved" if said else "the session called nothing",
            claim=claim, cut=unheard or bool(out.get("cut")), limit=bool(out.get("limit")), ended=out.get("past_disk"),
            note=out.get("disk_ended"))

    def _continued(self, task_id: TaskId, claim: str | None) -> None:
        """A session its time cap ended, nothing moved: its round given back at once, its conversation going on
        (`conversation_of`) — up to `CAP_CONTINUATIONS` times, then PARKED for its issuer with that cause."""
        if (t := self._engine.graph.get_task(task_id)) is None:
            return
        key = claim or self._round_key(t)
        if (n := self._capped.get(key, 0)) >= CAP_CONTINUATIONS:
            how = f"its session was ended by its time cap with nothing moved, {n + 1} times"
            self._engine.emit_info("delegate", f"{task_id}: {how} — the node is PARKED where it stands and needs its issuer")
            return self._engine.parking.park_execution(task_id, note=how)
        self._capped[key] = n + 1
        self._engine.emit_info("delegate", f"{task_id}: its session was ended by its time cap with nothing moved — "
                                           f"continued at once, its conversation kept ({n + 1} of {CAP_CONTINUATIONS})")
        self._give_back(key, 0)

    def _with_the_engine(self, *nodes) -> str:
        """Why no round of these nodes is made anew — a move of the system's on one is still to land —, or ''."""
        return next((f"a move on {n.id}: {NO_ROW_YET}" for n in nodes if self._engine.undecided_on(n.id)), "")

    def _redial(self, task_id: TaskId, key: str, what: str) -> bool:
        """Make a round that nothing answered again — `what`: a call cut, a move with the engine — within its own small
        budget and after its spacing (TORN_DELAY_S, doubling). True = handled here.

        The budget is separate from the one retry on purpose: that retry exists to buy a second
        answer — an executor's report — and a severed transport produced no
        first one; charging it there is how a node reaches its park having never been answered. Finite,
        because an unbounded redial is the loop Inv-5 exists against.
        """
        n = self._torn.get(key, 0)
        if n >= TORN_REDIALS:
            return False
        self._torn[key], delay = n + 1, TORN_DELAY_S * 2 ** n
        self._give_back(key, delay)
        self._engine.emit_info(
            "delegate", f"{task_id}: {what} (attempt {n + 1} of {TORN_REDIALS}) — redialled in {delay}s on its "
                        f"own tier; nothing was answered, so this does not spend the node's retry")
        return True

    def _give_back(self, key: str, delay: float) -> None:
        """The round given back after `delay` seconds: the dispatcher may claim its key again."""
        def again():
            """The round given back: the dispatcher may claim its key again."""
            self._seen.discard(key)
            self._dirty.set()
        if delay:
            self._later(delay, again)
        else:
            again()

    def _later(self, delay: float, fn, *args) -> None:
        """`fn` after `delay` seconds on a daemon timer this dispatcher holds: its `stop` cancels what has not fired, so a
        stopped dispatcher leaves no thread waiting behind it, nor starts one: a run in flight at the stop gives back
        nothing."""
        if self._stop.is_set():
            return
        timer = threading.Timer(delay, lambda: (timer in self._timers and self._timers.remove(timer), fn(*args)))
        timer.daemon = True
        self._timers.append(timer)
        timer.start()

    def _wait_out_limit(self, task_id: TaskId, key: str, whose: str, why: str = " by the account's usage limit") -> None:
        """The account's limit refused the call: nothing was answered, so neither the node's retry nor a redial is
        spent — the round comes back when the limit can have lifted, probed every LIMIT_RETRY_S as the issuer's door
        does, and the node's own clock still bounds it (§12.2). Read as an unreadable report, two limit-ended sessions
        parked a node for the 2.5 h of the window and after it (GB_c_compiler_tncfs1160, 2026-10-23). An execution place
        down is the same stop (`Engine.place_down`): read as a cut call and then an unreadable report, a dead
        Docker daemon parked the first leaf in 8 min (GB_sql_database_tnij0m952). Where the project goes on, the wait is
        said on the node (`Parking.wait_for_retry`), until what refused it lifts where that is known. `why`: what refused
        it where no place is down — a validation's not-started run names no limit it never met (its copy failed:
        `snapshots.Uncopied`)."""
        stop = self._engine.stops.paused() or {}
        met, until = self._engine.parking.what_refused(task_id)
        # …a stop only a person lifts holds the dispatcher itself: no clock of the round's beside it
        wait = self._engine.stops.stop_wait_s() or (0 if stop else max(1.0, until - time.time()) if until else LIMIT_RETRY_S)
        if met and not stop:
            self._engine.parking.wait_for_retry(task_id, met, time.time() + wait)
        self._give_back(key, wait)
        why = f": {stop['why']}" if stop.get("place") or stop and not stop.get("until") else f": {met}" if met else why
        self._engine.emit_info("delegate", f"{task_id}: {whose} call was refused{why} — asked again in {wait:.0f}s; "
                                           f"nothing was answered, so this spends none of the node's retries")

    def _validate_queued(self, task_id: TaskId, expect_gen: tuple = (0, 0, 0), sign: bool = True) -> None:
        """A node's validation from the moment the dispatcher takes it on: in flight for every reader while it waits for
        a slot and while it runs (`claims.queue_validation`)."""
        key = self._engine.claims.queue_validation(task_id)
        try:
            self._validate_guarded(task_id, expect_gen, sign)
        finally:
            self._engine.claims.dequeue_validation(key)

    def _validate_guarded(self, task_id: TaskId, expect_gen: tuple = (0, 0, 0),
                          sign: bool = True) -> None:
        with self._slot(self._cap.closing, self._key_of(task_id, "v:")) as go:
            _t0 = self._engine.graph.get_task(task_id)
            if not go or not self._fresh(task_id, expect_gen, ("VALIDATING",)):
                if _t0 is not None:
                    self._seen.discard(self._round_key(_t0, "v:"))
                return
            self._engine.parking.unpark_validation(task_id)   # a fresh attempt un-parks it
            try:
                ret = self._validate(self._engine, task_id, self._agents, **({"sign": sign} if not sign else {}))
            except Exception as e:                      # noqa: BLE001 — a failed run is not a verdict
                log.warning(f"auto-validate failed on {task_id}: {e}")
                _the_place_is_down(self._engine, e, task_id)
                ret = NOT_STARTED                       # …nothing was asked, so nothing is counted
            t = self._engine.graph.get_task(task_id)
            if ret == "rejected":
                # the FSM refused the verdict (e.g. children not settled yet) — NOT a validator
                # failure: free the key so the node revalidates when the graph next changes,
                # and never burn the one re-ask on it (observed live: a rejected PASS
                # was misread as no-verdict → the retry was wasted → the node stuck for good).
                if t is not None:
                    self._seen.discard(self._round_key(t, "v:"))
                return
            # NO-INSTRUMENT: nothing was spawned and nothing failed — no registered validator here, so
            # the verdict is the issuer's own act (§10.2) and the node waits for them, which the
            # frontier already says. RECORDED: VALIDATED, AND DELIBERATELY NOT SIGNED — a human issuer's
            # node (§10.2 keeps the signature theirs); the node stays in VALIDATING BY DESIGN, and a
            # settled outcome is settled whoever signs (a second paid run followed every recorded
            # verdict, human door 2026-08-22).
            if ret in ("no-instrument", "recorded"):
                return
            if t is not None and t.state.name == "VALIDATING":
                self._after_no_verdict(task_id, self._round_key(t, "v:"), ret, "the validator's")

    def _after_no_verdict(self, task_id: TaskId, key: str, ret, whose: str) -> None:
        """The one ⊥ rule's move (`validate.after_no_verdict`), for a node's validation and a scope's alike: nothing was
        asked — the round given back after the stop's wait, counting nothing —; the one re-ask on this delivery, at once;
        or the ⊥ recorded — no further ask, its issuer's move (§12.13)."""
        if ret == NOT_STARTED:      # …its cause said where the validation was classified (`_classify_no_verdict`)
            return self._wait_out_limit(task_id, key, whose, " before any model ran")
        if ret == ASK_AGAIN:
            self._seen.discard(key)
            self._dirty.set()
            return self._engine.emit_info("delegate", f"{task_id}: {whose} call returned no value of V — its one re-ask on "
                                                      f"this delivery, told why")
        self._wait_for_the_issuer(task_id)

    def _wait_for_the_issuer(self, task_id: TaskId) -> None:
        """The ⊥ recorded (`validate.after_no_verdict`): no further validation of this delivered tree. ⊥ is no event
        (§12.2): the node stays in VALIDATING, no verdict invented, and its issuer, who owns it (§12.13), is asked now with
        the refused report's why: the system's by the next pass (`Engine.undecided_with_its_issuer`), a person on their
        frontier (`park_validation`) — left to VALIDATING's bound, a run stood silent 31 minutes (2026-12-28)."""
        self._engine.emit_info("delegate", f"{task_id}: its ⊥ on this delivery is recorded — no further validation of "
                                           f"this delivered tree; its issuer is asked now (§12.13)")
        self._dirty.set()
        if not system_issues(self._engine, self._agents, task_id):
            self._engine.parking.park_validation(task_id)

    def _on_bus(self, tid=None, old=None, new=None, signal=None) -> None:
        """The transition-bus callback — trivial (set a flag), never blocks the signal path nor
        re-enters dispatch (the loop thread runs the real pass).

        It used to also mark ASSIGNed nodes so their dedup keys would be dropped — the way a REVISED
        node became fresh work. The generation now rides in the key itself (`_round_key`), so a
        revision is a new round with nothing to un-remember, and the mark is gone along with the
        double dispatch it caused on a node's FIRST assign.

        RESOLVE_BLOCK is the exception, and it has to be here rather than in the auto-sweep: a
        cleared block makes the node executable again WITHOUT moving its generation (no iteration,
        no reopen, no revision), so its round key stays spent and the dispatcher never looks at it
        again. The sweep dropped the key itself, so the automatic path worked and the HAND-sent
        signal did not — measured live: a node cleared by its issuer sat in EXECUTING for thirteen
        minutes with nothing running inside it. Every RESOLVE_BLOCK passes here, whoever sent it.

        REJECT_CHALLENGE is the same case (§12.4: back to the wait the challenge interrupted, the version unchanged):
        the system issuer's own answer freed the round, a holder's did not — a SOLO-dispatch holder rejected its hands'
        dispute and the node sat in EXECUTING to the run's ceiling with nothing running (GB_json_parser_tmms78001)."""
        if signal in (Signal.RESOLVE_BLOCK, Signal.REJECT_CHALLENGE) and tid is not None:
            t = self._engine.graph.get_task(tid)
            if t is not None:
                self._seen.discard(self._round_key(t))
                self._seen.discard(self._round_key(t, "consent"))
        if signal in (Signal.ASSIGN, Signal.ACCEPT_CHALLENGE) and tid is not None and (t := self._engine.graph.get_task(tid)) is not None \
                and t.parent_id is None:
            # a root made (or handed on): its base's import is its own — off the signal path, docker work
            threading.Thread(target=self._root_made, args=(t,), daemon=True).start()
        if new == State.DONE and tid is not None:
            # git work, so off the signal path; a parent's session merges its DONE parts itself on entry, so the
            # order of this thread and that session decides nothing. A node whose place was made is marked joining
            # HERE, before the thread starts, so no reader sees it DONE with its join neither running nor done — and
            # asked without git (a place exists only in a git base), which the signal path never waits on
            # …or, its holder's own work with no place, whose whole's place was made: it joins there all the same
            t = self._engine.graph.get_task(tid)
            w = _place_of(self._engine, self._agents, t)
            if (w := w or (None if t is None or (p := self._engine.graph.get_parent(t.id)) is None
                           else _place_of(self._engine, self._agents, p))) is not None and made(self._engine, w[1]):
                self._engine.joins.mark_joining(tid, True)
            threading.Thread(target=self._join, args=(tid,), daemon=True).start()
        if new == State.ABANDONED and tid is not None:
            threading.Thread(target=self._released, args=(tid,), daemon=True).start()
        self._dirty.set()

    def _root_made(self, root) -> None:
        try:
            root_created(self._engine, self._agents, root)
        except Exception as e:                          # noqa: BLE001 — said, never raised into a thread
            self._engine.emit_info("execution", f"{root.id}: its base could not be imported - {e}")

    def _join(self, tid) -> None:
        """A part PASSed: it joins the whole (`join_whole`); at the root's PASS the joined places go. Not while a session
        still runs in its place: what the join takes must be what was handed in (`_when_out`)."""
        if self._when_out(tid, self._join):
            return
        # …IN FLIGHT while it runs: a root's join is what puts the delivered result in the base, and a reader taking
        # the root's DONE for "the base holds it" reads ahead of the merge (`/api/runtime` lists it as busy)
        why = None
        t = self._engine.graph.get_task(TaskId(tid))
        is_root = t is not None and self._engine.graph.get_parent(t.id) is None
        try:
            with flight("join_whole", self._engine, tid):
                why = join_whole(self._engine, self._agents, tid)
                if is_root and why is None and t.state == State.DONE:   # …and lands where its user reads it
                    why = land_accepted(self._engine, self._agents, t)
        except Exception as e:                          # noqa: BLE001 — a join that failed is said, not raised
            why = f"{type(e).__name__}: {e}"
            log.warning(f"delegate: {tid} did not join its whole: {e}")
            self._engine.emit_info("delegate", f"{tid}: its delivery did not join its whole - {e}")
        finally:
            # a ROOT whose result did not land stays named, with the branch that holds it, until a later try lands
            # it (`_rejoin`, backing off): the base is what a reader of `complete` reads. A part that did not land is
            # its whole's to integrate (`_enter_workspace`).
            if why and NOT_ON_ITS_BRANCH not in why and (w := _place_of(self._engine, self._agents, t)) is not None:
                why = f"{why} (its result stands on branch `{w[2]}`)"
            if is_root:
                delay = min(max(2 * self._retry_at.get(str(tid), (0, 0))[1], JOIN_RETRY_S), JOIN_RETRY_MAX_S)
                (self._retry_at.__setitem__(str(tid), (time.monotonic() + delay, delay)) if why
                 else self._retry_at.pop(str(tid), None))
            self._engine.joins.mark_joining(tid, False, unjoined=why or None)
            self._dirty.set()
        if is_root and why is None and t.state == State.DONE:
            self._clear_places(t)
        self._released(tid)

    def _clear_places(self, root) -> None:
        """The root landed: its places go, unless a verdict is still coming (a signature can land before it, and it is what
        refutes the signed node) or a node is still open (a child attached after the close works in them) — then a later
        pass asks again (`_clear_what_waited`). The clearing ends every session of the project, rounds included, so any
        node holds it, and work outweighs the disk: every issued node has a clock. A restart keeps nothing of the wait, and
        `_rejoin`'s first pass comes back here over a place still standing."""
        if (open_nodes(self._engine)
                or any(self._engine.claims.validation_in_flight(t.id) for t in self._engine.all_tasks())):
            self._to_clear.add(str(root.id))
            return
        # …AND NOT UNDER A ROUND: a root reopened as its places went started its session in a place half removed — met
        # once by "one retry" of a failed round, which hid it; while they go, no round starts (`_run_guarded`)
        with self._claim_lock:
            if self._running:
                self._to_clear.add(str(root.id))
                return
            self._clearing += 1
        self._to_clear.discard(str(root.id))
        try:                                            # the places go once the root landed; a refusal here is
            with flight("clear_workspaces", self._engine, root.id):      # …still its work: no rest under it (`_rest`)
                clear_workspaces(self._engine, self._agents, root)   # tidying, never "did not land" (critic r4, J4)
        except Exception as e:                          # noqa: BLE001
            log.warning(f"delegate: {root.id} landed; its places were not cleared: {e}")
        finally:
            with self._claim_lock:
                self._clearing -= 1
                self._cleared.notify_all()

    def _clear_what_waited(self) -> None:
        """Each pass, a stop or a goal's end included: clear what `_clear_places` held, if the root still stands landed. A
        root reopened, or joining again, meanwhile is its next join's to clear (`_join`)."""
        for tid in self._to_clear.copy():
            t = self._engine.graph.get_task(TaskId(tid))
            if t is not None and t.state == State.DONE and self._engine.joins.root_landed(t):
                self._clear_places(t)
            else:
                self._to_clear.discard(tid)

    def _released(self, tid) -> None:
        """A node that ended — passed and joined, or cancelled — holds no container any more: its place's, its client's
        and its commands' end, its directories and CLI state kept, and a node reopened later starts them again on its
        next session. Standing until the project stopped, a done node's processes and memory counted against every
        other's (SECURITY.md). Not while a session still runs in it: held back to its round's end (`_when_out`)."""
        if self._when_out(tid, self._released):
            return
        t = self._engine.graph.get_task(TaskId(tid))
        if t is None or t.state not in (State.DONE, State.ABANDONED) or str(tid) in self._engine.joins.joining_nodes():
            return
        # …a verdict still coming over a node already signed: its round is what refutes it (the goal's end takes them)
        if self._engine.claims.validation_in_flight(t.id):
            return
        # …the place's own node alone: a scope's member works in its top's place, and its PASS ended the containers
        # the scope's rework was running in (critic B8)
        if (session_scope(self._engine, self._agents, t) or t).id != t.id:
            return
        try:
            if (w := _place_of(self._engine, self._agents, t)) is not None and made(self._engine, w[1]):
                (ex := where_it_runs(self._engine, self._agents, t)).release(w[1])
                release_rounds(ex, w[1])
        except Exception as e:                          # noqa: BLE001 — tidying, said, never raised into a thread
            log.warning(f"delegate: {tid} ended; its place's containers were not ended: {e}")

    def _over(self) -> bool:
        """Every node settled and the result landed — asked only once a start has read what its last process left
        (`_rejoin`): a parent's acceptance settles none of its children (§11.3), so a root's DONE alone is not this; nor
        over a refuted pass the goal still rests on (`frontier.uncovered`), whose reopen may be the system's to make."""
        joins = self._engine.joins
        return (self._rejoined_once and not joins.joining_nodes() and not joins.unjoined_roots()
                and bool(self._engine.all_tasks()) and not open_nodes(self._engine)
                and not uncovered(self._engine)
                # …a DONE readable before its join is marked: `root_landed` reads that as being joined
                and not joins.roots_owed())

    def _landing_left(self) -> bool:
        """Every node settled, nothing joining, and a root's result that did not land the one thing left: tried again by
        `_rejoin`, backing off — for as long as the cause stands (the person's branch checked out), maybe for ever."""
        joins = self._engine.joins
        return (self._rejoined_once and not joins.joining_nodes() and bool(joins.unjoined_roots())
                and not open_nodes(self._engine))

    def _rest(self) -> None:
        """The containers of a project that nothing of will run ended once, when nothing of it runs any more — stopped
        (`run_state`'s `stopped`), its goal over (`_over`) or only its landing left (`_landing_left`), else they stood idle on the person's machine for as long as
        it was left: its work stands in its volumes, and its next start makes them again over them (`ExecutionPort.stop`)."""
        # …asked again after what runs now, which may start one (a verb that moves no node), and after a stop that failed
        if any(w.get("project") == (self._engine.project_name or DEFAULT_PROJECT) for w in in_flight()):
            self._rested = False
            return
        if self._rested:
            return
        try:
            if box := container_of(self._engine, self._agents):
                box.stop()
            self._rested = True
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            log.warning(f"the stopped project's containers could not be ended: {e}")

    def _rejoin(self) -> None:
        """Try again every root whose result did not land, and on start every passed root that owes its join
        (`Joins.owed_by`) — a process stopped between a root's DONE and its join left nothing in memory to say so — and the
        places of one that landed, left standing by a process stopped before they went (`_clear_what_waited`)."""
        now = time.monotonic()
        roots = {r for r in self._engine.joins.unjoined_roots() if self._retry_at.get(r, (0, 0))[0] <= now}
        if not self._rejoined_once:
            self._rejoined_once = True
            for r in self._engine.all_tasks():
                if r.state == State.DONE and self._engine.graph.get_parent(r.id) is None:
                    if self._engine.joins.owed_by(r):
                        roots.add(str(r.id))
                    elif place_stands(self._engine, self._agents, r):
                        self._to_clear.add(str(r.id))
        for r in roots - set(self._engine.joins.joining_nodes()):
            self._engine.joins.mark_joining(r, True)
            threading.Thread(target=self._join, args=(r,), daemon=True).start()

    def start(self) -> None:
        """Begin the dispatch loop for this engine — event-driven off the transition bus, with a
        bounded safety-net poll behind it."""
        # (the transition bus is subscribed in __init__ — the callback is load-bearing, not a wake)
        # the quiesce-end poke: a wholesale build clears engine._dispatch_quiesce and calls this
        self._engine._dispatch_wake = self._dirty.set

        def _loop():
            while not self._stop.is_set():
                self._dirty.clear()                    # clear BEFORE the pass: a transition during it re-arms
                try:
                    self.dispatch_once()
                except Exception as e:
                    log.warning(f"dispatcher run failed: {e}")
                if self._stop.is_set():                # a stop landing before `clear` had its wake erased by it
                    break
                self._dirty.wait(self._poll)           # woken instantly by a transition, else safety-net poll
        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the loop and wait for the pass it is in to end, so nothing starts after the return. Idempotent.

        Setting the flag alone left a pass already running to read the graph and start what it found AFTER the stop:
        a delivery landed after it was validated by the stopped dispatcher (measured: a pass held 0.3 s across
        `stop()` started `validate:` on every one of 20 runs), and `ProjectRegistry.unmake` deletes the database
        such a pass is still reading. Bounded, as a pass is milliseconds; never from the loop's own thread."""
        self._stop.set()
        self._dirty.set()                              # wake the loop so it exits promptly
        for timer in list(self._timers):
            timer.cancel()
        self._timers.clear()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=10)


_DISPATCHERS: dict[int, Dispatcher] = {}


def _why_down(engine, agents: AgentRegistry, place: str) -> "str | None":
    """Why the place `place`, which stopped the project, cannot answer now, or None: a model server's address, else where
    the project's home runs — or, that being this host and the stop another's, the container its nodes are performed in."""
    if is_address(place):
        return answers(place)
    home = execution_of(engine, agents)
    box = container_of(engine, agents) if home.files is HOST and place != THIS_HOST else None
    return (box or home).unavailable(storage=True)


def probes_handed(engine, agents: AgentRegistry) -> None:
    """`engine`'s stop handed what the system lifts it by (`Stops.lift_the_system_stop`): the place the project runs in,
    probed while it is down, and the credential store, read while an account's refusal stops it — by its dispatcher, or
    by its home's clock where none runs (`runtime.Clocks`)."""
    engine.stops.probe_the_place_with(lambda place: _why_down(engine, agents, place))
    engine.stops.probe_the_account_with(credentials.stamp)


def acts_handed(engine, agents: AgentRegistry) -> None:
    """`engine` handed the rules its dispatcher acts by, for whoever says what is owed and what a Start would begin: which
    passed root owes a join, which delivery a validator takes with nobody asking — at the engine's making
    (`runtime.build_engine_from_env`), so a read that starts no dispatcher answers as one would act."""
    hand_down(engine)
    engine.joins.set_join_owed(lambda root: join_owed(engine, agents, root))
    engine.read_validations_with(lambda task: validation_starts(engine, agents, task))


def ensure_dispatcher(engine, agents: AgentRegistry | None = None) -> Dispatcher:
    """One dispatcher per engine (lazy, idempotent). Attached at ENGINE creation (runtime), so
    delegation works identically under every entry point (stdio MCP, unified serve, tests)."""
    key = id(engine)
    if key not in _DISPATCHERS:
        d = Dispatcher(engine, agents or default_agents())
        d.start()
        _DISPATCHERS[key] = d
    return _DISPATCHERS[key]


on_staffed(ensure_dispatcher)
