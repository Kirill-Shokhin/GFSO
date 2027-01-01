"""GFSO Engine — Level 2 framework. Public API for building systems."""
from __future__ import annotations

from contextvars import ContextVar

import contextlib
import contextvars
import dataclasses
import functools
import hashlib
import json
import logging
import queue
import threading
import time
from datetime import datetime, timedelta
from typing import Callable, Optional

from gfso.core.types import (Signal, State, SignalData, SignalOutcome, Refusal, TaskId, AgentId, Verdict,
                             settled_positive, Spec, Criteria, Probe, AcceptedRiskItem, Register, register_of, Task,
                             CheckResult, CriterionMapping, DepEdge, seams_apart, LLMProviderPort, AgentPort,
                             StoragePort, ClockPort, SystemClock, RunnerPort, ThreadRunner, TERMINAL_STATES,
                             DoneReason, RevisionReason, system_decides, the_system_decides)
from gfso.core.graph import Graph
from gfso.core.graph.model import (admission_key, project_max_iterations, GENERATION, cycle_children, cycle_stands_without,
                                   dep_order_refutations, dep_scope, generation_of_task, start_waits, signs_as,
                                   is_its_executor, persons_over, issuer_moves_key, non_leaf_ids, TECH_KEY,
                                   WITNESS_KEY, witnessed_count, USERS_PLAN_KEY, USERS_PLAN_AT_KEY, replaces_key,
                                   checker_choices_key, critiques_key, root_of, root_issuer_key, register_log_key, stamp,
                                   stamped_with, project_now, logged_criteria, goal_deps_key, standing_split, CLOCK,
                                   perform_key, consented_version, hands_at)
from gfso.core.graph.mutations import (InvariantViolation, declare, one_per_pair, producers_of, retire_if_moved,
                                       review_current, stand_ins_index)
from gfso.core.graph.review import digest
from gfso.core.handlers.structural import run_structural
from gfso.core.graph.metrics import LATER_FAIL, vector
from gfso.core.graph.review import (NO_VERDICT, SESSION_FIT, SETTLED, asked_again, draft_record_key, finding_about, finding_keys, open_findings, rests_on as _rests_on, signs as review_signs, is_undecided, posed, undecided_key,
                                    progress_baseline, unrefuted_by,
                                    finding_pool, pool_labels, pool_named, review_read)
from gfso.core.graph.projection import build as build_projection, render as render_projection
from gfso.core.protocol.fsm import available_signals, not_admissible_here, transition
from gfso.core.protocol.validation import required_role, Role
from gfso.core.protocol.invariants import (decided_verdict, spoken_verdict, probes_of, probes_that_expected_nothing,
                                           verdict_report_defects, unrun_probes, unobserved_of,
                                           PAST_BOUND, SYSTEM_UNDECIDED, UNOBSERVED)
from gfso.core.protocol.procedure import (admission_defects, criterionless, probe_id, same_probe,
                                          claim_digest, decision_digest, procedure_digest, EVERY_SETTLED, ITS_OWN)
from gfso.core.protocol.accounting import (parts_not_shown_holding, parts_read as _parts_read, no_ask_changes,
                                           left_undecided, what_left_it, PAST_WHOLE, PLACE, REPORT, WORDS, unaccounted_for, bottom_recorded, near_pins, refused_why, said_left_out, words_named)

from gfso.config import (PIPELINE_PAGE, USAGE_PAGE, PERSON, PERSONS_NAMES, FOR_THE_PERSON, SYSTEM, CALLER, MODEL_DEFAULT,
                         VERDICT_FIELD_CHARS, agent_id as _config_agent_id, caller_id,
                         signed_by_the_person, state_timeout as _config_state_timeout, Waited, waited)
from .acts import ANSWER_S, Act, Acts, Outcome, SYSTEM_ANSWER_S, move_of, of_another_version, standing
from .turns import CANNOT, CAN_BLOCK, FREE_ANSWERS, STANDING, TURN, at, cites, counted, names, progress
from .audit import (AuditLog, AuditEntry, BlockAnswer, VERSION_INSTALLING, begun_afresh, block_answers_heard, failed_on_current_version,
                    consented_on_current_version, standing_block, resolved_on_current_version, on_current_version)
from .verdicts import (Supposed, observations, store_verdict, criterion_version, refuted_versions, ledger_read, ledger_write, CLOSING,
                       OVERRULED, REJECTED_REPORT, FAILED_THROUGH_PARTS, ever_pinned, released)
from .frontier import (CHECKS_RUNNING, Frontier, listed, plain,
                       uncovered)
from .authoring import Authorings
from .claims import Claims
from .joins import Joins
from .moves import Move, door_holder
from .parking import Parking
from .unread import blocker as unread_blocker, said as unread_said
from .stops import Stops
from .closures import open_nodes
from .blind import DERIVE, LANDING_A_SPEC, delivered as _delivered, validated as _validated_nodes, repins, unshown
from .drafts import EDGES, Drafts, given_on, is_of, named, never_held, replaces
from .undecided import Undecided, amid
from .tech_reports import addressee as report_addressee, read as read_reports, report_id, resolution_refusal, resolved as resolved_report
from .workforce import Workforce
from .admission import (admit as _admit, cancel_the_dropped, dropped_alive, admit_register as _admit_register, refuse_a_contract_that_pins_nothing,
                        refuse_what_the_act_cannot_take, as_drafted, reads_less, split_key, standing_key,
                        root_key as _root_key, the_drafts_review,
                        ROOT_DRAFT, SPLIT_DRAFT, VERSION_DRAFT, DRAFTING,
                        refuse_a_d_cycle, as_act, added, changes, child_value, dropped, flat, items_of, made_over, said as _said, split_value)
from .validation import (AdmissionRefused, DraftUnreviewed, _l0_holes, _l2_undischarged, l2_gate_on,
                         admitted_over_its_review, last_admission,
                         no_holder_refusal, no_live_deadline, dep_cycle_closed, issuing_condition, rule_refusal, signer_refusal,
                         whole_waits_for_its_parts, parts_outside_the_delivery as _parts_outside_the_delivery,
                         party_kind, displaces_a_refutation, observation_blocker, observation_refusal,
                         observed_here as _observed_here, validator_chosen as _validator_chosen, held_in_chat as _held_in_chat,
                         owed_observer as _owed_observer, VALIDATOR_CHOSEN, named_checker as _named_checker,
                         checker_refused as _checker_refused, checker_choices as _checker_choices,
                         others_records as _others_records, of_record as _of_record_by,
                         of_record_now as _of_record_now, appointee as _appointee, session_fit as _session_fit,
                         scope_top as _scope_top, scope_members as _scope_members, split_owed as _split_owed,
                         deferral_refused as _deferral_refused, split_waits_on as _split_waits_on,
                         split_after as _split_after, checks_no_longer_run as _checks_no_longer_run,
                         parts_procedure as _parts_procedure, landing_key as _landing_key, landing_on as _landing_on,
                         settled_procedure as _settled_procedure, observation_binds as _observation_binds,
                         observation_standing, record_stands as _record_stands, delivered_since as _delivered_since,
                         of_this_delivery as _of_this_delivery, awaits_its_verdict as _awaits_its_verdict, redelivery_refusal,
                         contested_parts as _contested_parts, is_auto_root,
                         execution_admitted as _execution_admitted, hole_kind, project_mode as _project_mode,
                         depth_of as _depth_of,
                         HEARD_ON, IN_CHAT, in_chat_names as _in_chat_names,
                         mode_scopes as _mode_scopes, under_a_role as _under_a_role, scope_at as _scope_at, outside_the_scopes,
                         said_over as _said_over, goal_top as _goal_top, persons_node as _persons_node,
                         observes_by_itself as _observes_by_itself, would_be_a_top as _would_be_a_top, checks_it_himself,
                         persons_seam as _persons_seam, persons_goal as _persons_goal, his_check as _his_check,
                         executed_by_a_human as _executed_by_a_human, STAFF_HIS_SEAMS, fails_on_this_version, StaleRun)
from .events import EventBus, PlanWatch, TransitionCallback, ErrorCallback, RejectCallback, whole
from .loop import (_guard_context, bound_left, event_loop, monitor_tick, record_refusal, refresh_checks, step,
                   timeout_monitor)

log = logging.getLogger(__name__)

#: what a project sets for itself (`set_mode`): the system's model, the Level-2 gate, the switch on the way out, the
#: deadline nobody typed, the place's observation, the states' own bounds, the rework bound nobody typed — each in the
#: settings table alone (`Engine.settings`)
SETTINGS = ("system_model", "planner_model", "l2_gate", "network", "deadline_s", "observe", "bounds", "max_iterations")

#: THE PERSON'S OWN WORDS on the act a door is making now (`set_mode`'s `user_said`, carried to every verb that can revise
#: a root's packet): under `solo` and `semi` the root's criteria are the person's agreement, and they change only on their
#: words, recorded on the feed for the person to see — a solo agent rewrote an agreed check after the go into one that
#: held on an empty repository, and nothing said so (critic over f5b1f88). Set by the doors, read before the queue (`_the_persons_packet`).
PERSONS_WORDS: ContextVar[str] = ContextVar("persons_words", default="")
#: the machine issuer's justification of the move it makes now (`issuer.apply_move`): never taken for a person's word
ISSUERS_WORDS: ContextVar[str] = ContextVar("issuers_words", default="")
#: the acts whose recorded words are the person's own (`Engine.hear`) — the plan agreed at the go is the agent's text
PERSONS_ACTS = ("goal", "request", "note", "go", "revise", "verdict", "answer")
#: the words a door hands on beside an issuer's move of the person's (`tools_llm._the_persons_move`): {node, act, said},
#: minted with the first signal of the call on that node that lands (`Engine._minted`), `carried` once one took them
SAID_BESIDE: ContextVar[Optional[dict]] = ContextVar("said_beside", default=None)
#: set once the roots an earlier build created under AUTO read their issuer as the system party
#: (`Engine.read_the_old_mode_record`)
SYSTEM_PARTY_READ = "system_party_read"
#: set once the rest of the old record is read into the nodes: the hands a consent of an earlier build left to the
#: project's dispatch, and the person asked about the nodes held under his name where his agent may have worked as him
MODE_RECORD_READ = "mode_record_read"


# live token ticks ("<stage>: N tokens · Ss") update in place — WS-only, never persisted
import re
_TICK_RE = re.compile(r"tokens · \d+s$")


def loose_finding_key(text: str) -> str:
    """A finding's key with the characters a console can mangle taken out of the comparison.

    Only for MATCHING an offered key against the ones on record — never for storing one. What is
    compared is the ASCII skeleton: letters, digits and a few structural marks. Dashes and quotes are
    dropped rather than normalized, because a dash that went through a legacy code page comes back as
    several characters (an em-dash arrives as "вЂ”"), one of which is itself a quote — so mapping
    them to ASCII equivalents leaves the two spellings still different. Two findings that differ only
    in what this drops therefore collide, which is why a match is used only when it is UNIQUE."""
    keep = "_.:/[]()<>{}!?,;=+*#$%&@|~^ "
    out = [ch for ch in str(text).lower()
           if ch.isascii() and (ch.isalnum() or ch in keep)]
    return " ".join("".join(out).split())


def _typed_cause(reason):
    """A revision's cause as the loop reads it — a RevisionReason, or none."""
    if reason is not None and not isinstance(reason, RevisionReason):
        raise TypeError(f"a revision's reason is a RevisionReason, not {type(reason).__name__} {reason!r}")
    return reason


#: what a packet act states beside its contract, read where a later one is made over it (`Engine._over`)
_PACKET_ACT = ("new_assignee", "deadline", "max_iterations", "justification")


#: is the signal sent here a write of an admission that passed the bar (`Engine._admit`)?
_ADMITTING: contextvars.ContextVar = contextvars.ContextVar("admitting", default=False)


#: the split a root is posed with (`assign_task`), read at both its passes of the bar: the verb's and its signal's
_POSED_WITH: contextvars.ContextVar = contextvars.ContextVar("posed_with", default=None)


@contextlib.contextmanager
def _posed_with(split: Optional[dict]):
    """The root created here is posed with `split`."""
    token = _POSED_WITH.set(split)
    try:
        yield
    finally:
        _POSED_WITH.reset(token)


@contextlib.contextmanager
def _admitting(on: bool = True):
    """The signals and edges written here are an act that met the bar already (`_ADMITTING`)."""
    token = _ADMITTING.set(on)
    try:
        yield
    finally:
        _ADMITTING.reset(token)


#: is the act made here one written before (`Engine.shown`): None, a fresh writing; `_READ`, read in a draft engine, which
#: lands nothing; else the log's place it was written at, its landing read against what stood there
_READ = object()
_SHOWN: contextvars.ContextVar = contextvars.ContextVar("shown", default=None)

#: the held acts the act being made lands, each with who made it: let go once its write succeeds (`Engine._landing`)
_LANDS: contextvars.ContextVar = contextvars.ContextVar("lands", default=None)
#: the person's words the signal under way carries, each {over, act, said}: a held act takes them for its own
#: (`Engine._over_its_review`), and they are minted with it
_SAID: contextvars.ContextVar = contextvars.ContextVar("said", default=None)


def _edges_said(edges) -> list[str]:
    return [f"the declared edge {e.from_id} → {e.to_id}" for e in edges]


def _listed(criterion, v, key: str) -> list[str]:
    """The checks a hand record's entry lists under `key` (`ran`, `failing`, `held`): a list of ids or commands, else a
    refusal naming that form — a flag (`held: true`, the validator's own field) iterated as one crashed the door."""
    if not isinstance(v, dict) or v.get(key) is None:
        return []
    if not isinstance(v[key], (list, tuple)):
        raise ValueError(f"'{criterion}': `{key}` is a list of the pinned checks' ids (or commands), "
                         f"`'{key}': ['<id>']`, not {v[key]!r}")
    return [str(x) for x in v[key]]


#: what a door states of a criterion beside its name and words — what `get_task` serves and a revision sends back
_STATED = ("description", "depends_on", "check", "composition")


def _keeps_asked(old: Spec, new: Spec, said: str = "") -> Spec:
    """`new` with the person's words on its criteria (§2.2: his words are the root's criteria): `said`, those he gave
    with this version, on each criterion it changes or adds that brings no words of its own — none, or those it had,
    which a read-modify-write echoes from `get_task` — his correction rides on what it corrected, where the next
    session reads it, not in a journal (E4, 12-05); and, on each other one it re-sends under its name without them, the
    words it had: a new version replaces what it says, never the words it is silent on. Changed is read on what a door
    states of a criterion (`_STATED`): a field no door serves nor takes, dropped by every read-modify-write, is no
    change of the person's."""
    had, words = {c.name: c for c in old.criteria}, str(said or "").strip()
    was = lambda c: had[c.name].asked if c.name in had else None                                       # noqa: E731
    stated = lambda c: tuple(getattr(c, f) for f in _STATED)                                           # noqa: E731
    moved = lambda c: c.name not in had or stated(c) != stated(had[c.name])                            # noqa: E731
    return dataclasses.replace(new, criteria=tuple(
        dataclasses.replace(c, asked=words) if words and moved(c) and c.asked in (None, was(c)) else
        dataclasses.replace(c, asked=was(c)) if c.asked is None else c for c in new.criteria))


def second_root_refusal(tasks, task_id) -> Optional[str]:
    """Why a parentless node `task_id` may not be made where the project already has its root — None where it may.
    ONE ROOT PER PROJECT: a parentless node is not a free-standing task, it is THE goal, V(root) the project's verdict,
    and the canon's one composition rule (V(parent)=AND(children)) needs a parent, so a second one is a second verdict
    with nothing to combine them. Nothing forbade it, and an agent whose escalated root admitted no act built `root2`,
    then `root3`, and closed the goal green on a childless leaf while the work hung under the dead one — so the refusal
    names the two acts that were meant, a caller told only "no" inventing a third. The engine raises it, the verb
    answers it."""
    r = root_of(tasks)
    if r is None or str(r.id) == str(task_id):
        return None
    return (f"this project already has its root, '{r.id}', and a project has exactly one (one verdict): a part of its "
            f"goal enters its split, `decompose(parent_id={r.id}, children=[…])` — once it stands, `create_task(parent_id="
            f"'{r.id}', covers=[…])`; another goal is another project, `use_project(name=<name>)`")


class CheckRunning(RuntimeError):
    """A check of a node's committed tree before its delivery is running already (`Engine.validating_before_delivery`)."""


class _Acting(threading.local):
    """How deep in an act (`Engine.one_act`) this thread is."""
    depth = 0


class Engine:
    """GFSO Engine — single entry point for building systems on the protocol.

    Usage:
        engine = Engine(storage, agents)
        engine.on_transition(my_callback)
        engine.start()
        engine.assign_task(spec, assignee)
        engine.send_signal(SignalData(...))
    """
    #: who a run of this process ticks as on the record (`CLOCK_TICKER_KEY`): its stamp, set where the product is
    #: composed (`runtime`, `signin.THIS_PROCESS`) — naming a process is the OS's, past this stdlib core; None: unnamed
    process: Optional[list] = None
    #: what a node's executor says its delivery serves (`past.serves_of`), read off the work's commits — past this core's
    #: reach, so set by the doors' module (`tools_llm`); unset, no door reads one
    serves_of: Callable = staticmethod(lambda engine, node: None)

    def __init__(
        self,
        storage: StoragePort,
        agents: AgentPort,
        llm: Optional[LLMProviderPort] = None,
        check_interval: float = 10.0,
        validate_signals: bool = True,
        critique_log_path: Optional[str] = None,
        state_timeout: Optional[float] = None,
        clock: Optional[ClockPort] = None,
        runner: Optional[RunnerPort] = None,
    ):
        self._events = EventBus()
        # …every write of the plan passes one watch, which tells an open page the plan moved (`PlanWatch`)
        storage = PlanWatch(storage, self._events)
        self._graph = Graph(storage)
        self._storage = storage           # the port this engine was given — its own, not reached for under the graph
        self._tech_lock = threading.Lock()  # one writer of each list kept in one record (`_appended`, `record_critique`, `mint`)
        self._agents = agents
        self._llm = llm
        self._check_interval = check_interval
        # Inv-5 per-STATE finiteness clock (seconds), GFSO_STATE_TIMEOUT. The MECHANISM is built and
        # tested; the QUESTION stays OPEN (author, 2026-07-11): a real clock binding must anchor to
        # real UTC dates (or something stronger — tamper-resistant time is an exploit surface), which
        # is an implementor's open end, not this codebase's to settle; for plain LLM-system operation
        # it carries little value. So the DEFAULT IS 0 = OFF (equivalent to the mechanism's absence —
        # no magic 24h figure silently escalating long-lived graphs): Inv-5 finiteness beyond node
        # deadlines is OPT-IN until the clock question is decided.
        if state_timeout is None:
            try:
                state_timeout = _config_state_timeout()
            except ValueError:
                state_timeout = 0.0
        self._state_timeout = state_timeout
        self._validate = validate_signals
        self._critique_log_path = critique_log_path

        # The execution substrate + time source are PORTS (fake clock / asyncio host swap in
        # without touching the core); the stdlib defaults preserve the historical behavior exactly.
        self._clock: ClockPort = clock or SystemClock()
        self._runner: RunnerPort = runner or ThreadRunner()
        self._queue = self._runner.new_queue()
        self._stop = threading.Event()
        self._audit = AuditLog(storage)   # persists + hydrates when the storage carries audit methods
        #: {node: (tree, commit, build)} a check before its delivery is validating now (`validating_before_delivery`)
        self._validating: dict = {}
        self._validating_lock = threading.Lock()
        self._graph.validating = self._validating   # …and no DELIVER of that node lands meanwhile (`unchecked_at_his_seam`)
        self._graph.audit = self._audit   # R′'s finality reads consumption off the log (`Graph.is_consumed`)
        self._started = self._read_by_this_build = False
        # …one start of two callers at once, the home's clock and an act; the visits its clock fired — the home's clock's
        # ticks, then its monitor's, a step that raised taking its visit back (`loop.step`) —, and
        # whether it finished the crash's ASSIGNs — once, as a start does (`tick`); a probe of its stop's lift in flight
        self._starting, self._last_fired, self._recovered, self._lifting = threading.Lock(), {}, False, threading.Lock()
        self.frontier = Frontier(self)    # what the graph owes next, and to whom (`next_step(s)`)
        # WHICH PROJECT THIS ENGINE IS. Set by the registry that builds it; the roster is one
        # server-wide file, so this is what tells another run's validator role from yours.
        self.project_name: Optional[str] = None
        #: keys of notices that must be said once, not once per poll (`say_once`)
        self._said_once: set = set()
        self.claims = Claims(self._graph, self._clock, self._audit)   # who runs a model over a node now
        #: one act of several writes against the one signal path (`one_act`): the loop's lock, the splits' — one
        #: admission at a time —, this thread's depth in one, and [acts begun, one running now] for a sender's wait
        self._act, self._splits, self._acting, self._acts = Waited(threading.RLock()), Waited(threading.RLock()), _Acting(), [0, False]
        self.drafts = Drafts(self._graph, storage)   # …and the acts refused for want of their review (`draft`)
        #: the system issuer's verbs, published by its dispatcher: what answers a draft's review under AUTO
        #: (`issuer.machine_answers`); None where no dispatcher runs this project — and the closings a node's delivery
        #: reopened — a test their witness read, changed (`critic.runner.reopened`): read by the doors, which hold the
        #: store a delivery is kept in; none where none says (`read_reopened_with`)
        #: — and which delivery a validator takes with nobody asking: none where no host says (`read_validations_with`)
        self.issuer_verbs, self.reopened, self.validation_starts = None, (lambda task: []), (lambda task: False)
        self.authorings = Authorings(self._graph, self._audit, storage, self.one_act)   # …and who writes a subtree now
        self._undecided = Acts(self._graph)      # the moves whose outcome is not known yet
        self.joins = Joins(self._graph)          # where each passed result stands (`mark_joining`)
        self.workforce = Workforce(self._graph, lambda: self.project_name,   # who works here (published)
                                   lambda by: self.stops.before_the_frame_turns(by))
        self.parking = Parking(self._graph, self.accepted_moves)   # what waits on an undecided park
        # …its lines through `emit_info` as it stands when said: a reader wrapping the engine's event line hears them
        self.stops = Stops(self._graph, storage, self._audit, lambda *a, **k: self.emit_info(*a, **k), self._records,
                           self._appended)
        self._graph.carries_work = self.system_carries_work         # whether a stop or a gap holds its time (`time_holds`)

    # === Lifecycle ===

    def start(self) -> None:
        """Start event loop and timeout monitor."""
        with self._starting:
            if self._started:
                return
            self._started = True
        # …the gap since the project's last beat, decided before anything reads a bound (§12.2) by the monitor's own rule
        # over the stored beat (`keep_the_beat`): an engine opened beside a running one finds it kept — and this process
        # its ticker from now (`CLOCK_TICKER_KEY`)
        self.stops.keep_the_beat("the server was down", "the server's start", self.process)
        self.read_by_this_build()

        self._runner.spawn(
            lambda: event_loop(self._graph, self._agents, lambda: self._llm, self._queue,
                               self._audit, self._events, self._validate, self._act,
                               lambda: self.stops.before_the_frame_turns("a signal"), self._last_fired),
            name="gfso-event-loop")

        self._runner.spawn(
            lambda: timeout_monitor(self._graph, self._queue, self._check_interval, self._stop,
                                    self._state_timeout, self._clock, self.stops.lift_the_system_stop,
                                    lambda since, before: self.stops.record_the_gap("the host slept", since, before,
                                                                               "the monitor's next tick"),
                                    self.process, self._last_fired),
            name="gfso-timeout-monitor")

        self.read_the_old_mode_record()
        self._recover_orphans()

    def read_by_this_build(self) -> None:
        """THE CACHED CHECKS ARE THIS BUILD'S, once per engine — at its start, or at its first read where nothing starts
        (`ProjectRegistry.engine(wake=False)`): a project written by an older one carried its verdicts, and `list_holes`
        answered [] from them while the plan gate, reading the live rule, named the hole (critic r15)."""
        if self._read_by_this_build:
            return
        self._read_by_this_build = True
        for t in self.all_tasks():
            if self._graph.get_active_children(t.id):
                refresh_checks(self._graph, t.id)

    def _recover_orphans(self) -> None:
        """Finish an ASSIGN that was interrupted mid-effects — the escape hatch that replaces the
        `(IDLE, TIMEOUT)` row (corner #1 of `formal/README.md`).

        IDLE carries NO clock: it precedes any contract, deadlines attach at ASSIGN, and Inv-5
        exempts it by name (§12.12) — a starved IDLE child surfaces as its PARENT's timeout, whose
        contract does carry the clock. But a node is OBSERVABLE in IDLE for one reason only: the
        process died between CREATE_TASK and the SET_STATE→OFFERED of the same ASSIGN, leaving a
        crash orphan whose creation persisted and whose landing did not — and a ROOT orphan has no
        parent whose clock could surface it. Giving IDLE a timeout answered that with a protocol
        edge the canon denies; the defect is not a stalled contract but an unfinished mutation, so
        the repair is to FINISH it: re-send the ASSIGN with no packet, which falls through to the
        ordinary `(IDLE, ASSIGN)` row and lands the state, the checks, and the dispatch. It goes
        through the queue like any signal, so it is validated, logged, and visible (Thm 11) — never
        a silent state write. A node with no spec is not an orphan of this kind and is left alone.
        """
        for t in self.crash_orphans():
            log.warning("recovering crash orphan %s: ASSIGN persisted the node but its landing "
                        "did not — completing the interrupted transition", t.id)
            self._queue.put(SignalData(signal=Signal.ASSIGN, task_id=t.id,
                                       source=self._graph.issuer_of(t.id)))

    def crash_orphans(self) -> list:
        """The nodes an interrupted ASSIGN left IDLE with a packet and an assignee (`_recover_orphans`)."""
        return [t for t in self._storage.get_all_tasks() if t.state == State.IDLE and t.spec is not None and t.assignee]

    @property
    def running(self) -> bool:
        """Do its event loop and clock run (`start`)?"""
        return self._started

    def tick(self) -> None:
        """ONE TICK OF ITS CLOCK WITH NOTHING OF ITS RUN STARTED, by its home's one clock (`runtime.Clocks`): an ASSIGN a
        crash interrupted finished, the monitor's own tick (`monitor_tick`) with its stop's lift and gap record, and every
        signal that put stepped here as its event loop steps them (`step`) — no thread of its own. Not on a running engine:
        its monitor ticks it. Its stop's probe runs off the clock (`_lifted_aside`)."""
        if self._started:
            return
        if not self._recovered:
            self._recovered = True
            self._recover_orphans()
        monitor_tick(self._graph, self._queue, self._last_fired, self._state_timeout, self._clock.now(), time.time(),
                     self._lifted_aside,
                     lambda since, before: self.stops.record_the_gap("the host slept", since, before, "the home's clock"),
                     CLOCK)
        while True:
            try:
                sd = self._queue.get_nowait()
            except queue.Empty:
                return
            if sd is not None:
                with self._act:
                    step(sd, self._graph, self._agents, self._llm, self._queue, self._audit, self._events,
                         self._validate, lambda: self.stops.before_the_frame_turns("a signal"), self._last_fired)
            self._queue.task_done()

    def _lifted_aside(self, wall: float) -> None:
        """The stop's lift asked (`Stops.lift_the_system_stop`) on a thread of its own, one at a time: its probe of a place
        or of Docker takes seconds to minutes, and on the home's one clock it held every other project's wait behind it
        (critic: 6 s behind three probes). The lift lands as a write, which arms the clock again."""
        if self._lifting.acquire(blocking=False):
            threading.Thread(target=self._lifted, args=(wall,), name="gfso-lift", daemon=True).start()

    def _lifted(self, wall: float) -> None:
        """The stop's lift asked, its probe's slot let go after (`_lifted_aside`)."""
        try:
            self.stops.lift_the_system_stop(wall)
        finally:
            self._lifting.release()

    def bound_left(self) -> Optional[float]:
        """Seconds until its clock has a tick to make (`tick`): its earliest live bound (`loop.bound_left`), a crash orphan
        at once, a stop the system lifts by itself at its lift — a place's or an account's probe a tick away
        (`Stops.stop_wait_s`) —, or None where nothing can come due before an act."""
        if not self._recovered and self.crash_orphans():
            return 0.0
        stop = self.stops.paused() or {}
        lift = 1.0 if stop.get("account") is not None else self.stops.stop_wait_s()
        bound = bound_left(self._graph, self._state_timeout, self._clock.now(), self._last_fired)
        lefts = [x for x in (bound, lift) if x is not None]
        return min(lefts, default=None)

    def stop(self) -> None:
        """Stop engine gracefully."""
        self._stop.set()
        self._queue.put(None)  # poison pill for event loop
        self._started = False

    # === Signal API ===

    def send_signal(self, signal_data: SignalData) -> None:
        """Send a signal into the engine. Primary entry point."""
        self._queue.put(self._refuse_before_the_queue(signal_data, Act(patient=True)))

    def _refuse_before_the_queue(self, sd: SignalData, act: Act) -> SignalData:
        """What a signal is refused before the queue, in its sender's thread — and the signal as it enters: an
        ACCEPT_CHALLENGE's new contract read in as a revision's is (`_answers_packet`). A reopen while the place its project
        runs in does not answer is not refused: lifting it is no move of the issuer's (§12.16 (ii)); the place down stops
        the project and holds its clocks (`stop_for_the_place`), and the reopened node waits there until the place answers
        — a volume gone never does, and the stop's own words say where the landed work is."""
        t = self._graph.get_task(sd.task_id) if sd.signal in (Signal.ASSIGN, Signal.ACCEPT_CHALLENGE) else None
        if t is not None and sd.signal == Signal.ACCEPT_CHALLENGE and sd.new_spec is not None:
            sd = dataclasses.replace(sd, new_spec=self._answers_packet(t, sd.new_spec))
        # …a settled node whose R′ edge is shut refused first, in its gate's own words, its reason on the log: no derivation
        # and no review lifts it, so neither the blind rule nor a bar may hold the act for one (§12.14, §12.16 (ii))
        if self._validate and t is not None and sd.signal == Signal.ASSIGN and t.state in TERMINAL_STATES \
                and not _ADMITTING.get() and not signer_refusal(
                self._graph, t.id, sd.signal, sd.source) and transition(
                t.state, sd, _guard_context(self._graph, self._audit, t.id, t.state)) is None:
            why = self.reopen_refusal(t.id) or not_admissible_here(sd.signal, t.state)
            self.record_refused_move(t.id, sd.signal, str(sd.source), why)
            raise ValueError(why)
        # …and a check re-pinned once the work it validates stands is written blind to it, by every act and writer (`blind`)
        new = sd.new_spec if sd.signal == Signal.ACCEPT_CHALLENGE else sd.spec
        if t is not None and not _ADMITTING.get() and (     # …a split's writes were read at its act (`_split_unblind`)
                why := self._unblind(t.id, t.spec.criteria, new, sd.source, sd.by_system)):
            self.record_refused_move(t.id, sd.signal, str(sd.source), why)
            raise ValueError(why)
        # …AND WHERE A ROLE'S HOLDING ANSWERS THE NODE THE NEW DEL IS ITS RULE'S TO AGREE WITH, whichever signal hands it on
        # (§11.3): a holder that re-assigns a system node to itself undoes the system's seams node by node (measured
        # 2026-09-24: a semi-auto holder took three repair nodes back and edited the program itself)
        if t is not None and sd.assignee not in (None, t.assignee) and not _ADMITTING.get() \
                and sd.signal in available_signals(t.state) and (
                self.under_a_role(t.id) or self.would_be_a_top(t.parent_id, sd.assignee)):
            self.del_by_mode(t.parent_id, sd.assignee, str(t.id))
        # …and a root's criteria changed only on the person's words, by every act that installs a packet: a re-ASSIGN
        # and an ACCEPT_CHALLENGE alike (§11.3: it "installs a packet exactly as an ASSIGN does"; §12.16)
        said = self._said_with(sd, t, new)
        token = _SAID.set(said)
        try:
            with self._landing(on_the_log=act):
                self._packet_over_its_review(sd, t)
        finally:
            _SAID.reset(token)
        # …A ROOT HANDED ON KEEPS ITS ISSUER: a self-assigned root's issuer is its holder (§10.1), read off its Del
        # while nothing is recorded — so a Del change made its new executor its own issuer, and the system answered
        # that executor's dispute of the user's goal in its name (§10.3, §16.13; critic over 05c6903). Recorded as it
        # reads now, before the change: no move already on the log is read otherwise.
        if t is not None and t.parent_id is None and t.assignee and sd.assignee not in (None, t.assignee) \
                and not self._storage.get_setting(root_issuer_key(t.id)):
            self._storage.store_setting(root_issuer_key(t.id), str(t.assignee))
        # …said where the move takes effect, never at the call: held at the bar and sent three times, one revision's
        # words were heard three times (critic 1 over L2_ONE_READER_DESIGN)
        creates = sd.signal == Signal.ASSIGN and t is None and self._graph.get_task(sd.task_id) is None
        if said or creates:
            act.then(lambda landed: landed and act.taken and self._minted(said, sd.task_id if creates else None))
        return dataclasses.replace(self._answered_in_words(sd), act=act)

    def _said_with(self, sd: SignalData, t: Optional[Task], new: Optional[Spec]) -> list[dict]:
        """What the person says with this signal, each {over, act, said}: the words his door hands on beside the move
        (`SAID_BESIDE`), those on a changed packet (`_the_persons_packet`) — one act is one utterance, so a dispute
        answered with a new contract says its words once —, and the goal's new text where he signs the revision that
        changes it. A machine issuer's rewrite of a description is no word of his: the goal read stays the last he
        signed (§10.1)."""
        node, out = str(sd.task_id), []
        if (beside := SAID_BESIDE.get()) and beside["node"] == node and not beside.get("carried"):
            beside["carried"] = True
            out.append({"over": node, "act": beside["act"], "said": beside["said"]})
        if t is None:
            return out
        words = self._the_persons_packet(t, new, sd.deadline)
        if words and signed_by_the_person() and words not in [w["said"] for w in out]:
            out.append({"over": node, "act": "revise", "said": words})
        if (new is not None and new.description != t.spec.description and str(sd.source) != SYSTEM
                and signed_by_the_person() and not the_system_decides() and _persons_goal(self._graph, t)):
            out.append({"over": node, "act": "goal", "said": new.description})
        return out

    def _minted(self, said: list, created=None) -> None:
        """The words `said` with a signal that landed, minted; `created`: the node it created — its goal, where the
        person sets it, and what was said of it before it stood (`posed`)."""
        if created is not None and (t := self._graph.get_task(TaskId(str(created)))) is not None and _persons_goal(
                self._graph, t):
            with self._tech_lock:
                self._storage.store_setting(f"{HEARD_ON}{t.id}", json.dumps(
                    posed(t.spec.description, _said_over(self._graph, t.id), len(self._audit))))
        for w in said:
            self.mint(**w)

    def _over_its_review(self, node, draft: tuple, key: str, party, by=None, stands: Optional[dict] = None,
                         lands: bool = True) -> dict:
        """THE BAR, one for every act that installs what a Level-2 review reads (§11.5, §12.16): a split's record — its
        children, coverage, register, Dep edges, the child contracts an admission carries — or a root's goal and criteria.
        `draft`, the act as `draft` keeps one, leaves `key`; it is installed over an answered review of exactly that, what
        is returned kept in its record. `stands`: what its record stood over, where it changes nothing a review reads.
        Else it is `party`'s act made by `by` (a door's caller where none is named): refused where he does not sign as
        `party`, nothing kept (§10.1) — and his, it is kept to be read, answered and landed. Not at a child's ACCEPT:
        its executor could not lift it (§12.16 (ii)). Its callers hold `_splits`: what is held is read, composed and kept
        in one section. Where the act made over a held one needs no review (`stands`), it is what is held now and lands —
        `lands`: the act carries all of the held one, else it is kept with it. An act let pass over a held one, or the held
        one made as posed, lands it: it leaves once that write succeeds (`_landing`), and stays held where it is refused."""
        if not self._validate or not l2_gate_on(self._graph) or self._graph.setting(DRAFTING):
            return {}
        who, signs = self.signer(party, by)
        slot = EDGES if draft[0] == VERSION_DRAFT and draft[1][0] == "DEPS" else draft[0]
        at = self.drafts.pinned(node, slot) or self.drafts.id(node, slot, by or party)
        held = None if self.drafts.pinned(node, slot) else self._held(node, at)
        if stands is not None and held is None:
            return stands
        if not signs:           # …and no one else's act alters, replaces or lets go what a party holds
            raise ValueError(self._not_his(draft[0], node, party, who))
        changed, over, items = ("", "", []) if held is None else self._over(node, at, held, draft)
        lands_held = (lambda said: self._lands(at, who, said)) if held is not None or self.drafts.pinned(node, slot) else (
            lambda said: None)
        if stands is not None and lands:    # …nothing a review reads: the act made over the held one is what is held now,
            # and it leaves once written (`_landing`)
            words = self._held_words(at, node, slot)
            self._keeps(at, node, draft, by or party, party, over, items, words)
            (_SAID.get() or []).clear()
            lands_held(words)
            return stands
        rec = the_drafts_review(self._storage, at)
        if draft[0] == SPLIT_DRAFT and rec.get("draft_key") != key and (
                made := self.get_critique(node) or {}).get("posed_with") == key:    # …read with its root's creation, and answered
            rec = {**{k: v for k, v in made.items() if k != "posed_with"}, "draft_key": key, "at_creation": False}
            self._storage.store_critique(TaskId(draft_record_key(at)), json.dumps(rec))
        left = open_findings(rec) if (reads := is_of(rec, key)) else None
        words = self._held_words(at, node, slot)
        if left == []:          # …installed now: never undoing unsaid what was installed after it was held
            pinned = self.drafts.pinned(node, slot) and self._held(node, at)
            if lost := self._undone_by(node, draft, (pinned or draft)[2]):
                raise ValueError(self._undoes(node, at, lost))
            if replaces(self._graph, self.drafts.kept_as(at), draft[0]):
                self._keeps(at, node, draft, by or party, party, over, items, words)
            if held is not None or pinned:         # …the held act's now, minted with it (`_landed_held`)
                lands_held(words)
                (_SAID.get() or []).clear()
            # …what it signs of the review, kept in its record (`record_admission`, `review.signs`)
            return {"reviewed": key, "draft": at, **({"signs": signed} if any((signed := review_signs(rec)).values()) else {})}
        self._keeps(at, node, draft, by or party, party, over, items, words)
        what, r = ("a split's admission", "the split") if draft[0] == SPLIT_DRAFT else ("a goal", "its goal and criteria")
        # …said as the frontier says a list (`listed`): the agents' door counts it, the read named lists it
        raise DraftUnreviewed((changed + " " if changed else plain("")) +
            f"{draft[0]} on {node} waits: {what} is installed only over a current Level-2 review of {r} as this act leaves "
            f"it, every finding answered (§11.5, §12.16), and " + (
                plain("its review left open: ") + listed("; ".join(asked_again(rec, left).get(k, k) for k in left),
                                                         left, f"get_review(task_id={node})") if left else
                plain(f"its review could not be had ({rec.get('cause')})" if reads else
                      "no review of this draft stands")) + f" — {self.lift_of(node)}", key, str(node), at, composed=over,
                              changed=changed)

    def _keeps(self, at: str, node, draft: tuple, by, party, over: str, items: list, words: list) -> None:
        """`draft` held as `at` now (`Drafts.keep`), what it took the place of said. A go that had to wait on the act held there
        (`waits_on_the_held`) is past its findings, each answered: they are not asked again over this one (`review.SETTLED`)."""
        was, parts = self.drafts.kept_as(at), lambda args: {str(c[0]) for c in args[1]}
        if draft[0] == SPLIT_DRAFT and replaces(self._graph, was, SPLIT_DRAFT) and (
                self.drafts.pinned(node, SPLIT_DRAFT) or not parts(self._held(node, at)[1]) <= parts(draft[1])):
            self._storage.store_critique(TaskId(draft_record_key(at)), json.dumps({**the_drafts_review(self._storage, at), SETTLED: True}))
        if replaced := self.drafts.keep(at, node, draft, by, party, len(self._audit), said=over, changed=items, words=words):
            self.emit_info("admission", f"{node}: replaced by {caller_id()}'s later go, nothing of it issued: {replaced}")

    @staticmethod
    def _not_his(kind: str, node, party, who) -> str:
        """The refusal of `who`'s act where it is `party`'s."""
        return f"{kind} on {node} is {party}'s act, and '{who}' does not sign as {party}: nothing is kept"

    def _held_words(self, at: str, node, slot: str) -> list[dict]:
        """What the person said with the act `at` holds on `node`, with what the signal under way adds (`_SAID`), each
        under its id: the same words sent again over the held act are the same utterance, other words another, and the
        goal's text the one the packet made over it states."""
        was = self.drafts.words(at)
        restated = slot == VERSION_DRAFT and self.drafts.pinned(node, slot) is None
        out = [w for w in was if w["act"] != "goal" or not restated]
        for s in _SAID.get() or ():
            same = next((w for w in was if (w["over"], w["act"]) == (s["over"], s["act"])
                         and (w["said"] == s["said"] or s["act"] == "goal")), None)
            id = same["id"] if same else self._next_id(s["over"], s["act"], [
                *_said_over(self._graph, s["over"]), *out, *self.drafts.words()])
            out = [w for w in out if (w["over"], w["id"]) != (s["over"], id)] + [{**s, "id": id}]
        return out

    def _lands(self, at: str, who, said: Optional[list] = None) -> None:
        """`at` lands with the act being made, once it is written (`_landing`): the record held there now in flight till
        then, which no read of the held acts ends (`Drafts._live`) — a later hold in the slot is a record of its own.
        `said`: the person's words it is made on, those kept with it and the act's own; None: as they are kept."""
        if (lands := _LANDS.get()) is not None:
            lands.append((at, who, said, self.drafts.stamp(at)))
            self.drafts.landing.append(lands[-1][-1])

    @contextlib.contextmanager
    def _landing(self, *held: str, on_the_log: Optional[Act] = None):
        """THE ONE EXIT OF A HELD ACT THAT LANDS: what the bar let pass over a held act within (`_over_its_review`) — and
        `held`, an act made as posed (`land_a_draft`) — leaves once the write made here succeeded: the block returns, or
        raises only what is not known after every write of the act stands (`Undecided.whole`), or, a signal
        (`on_the_log`), its row is on the log, accepted, whenever it lands (`Act.then`). A refusal after the bar — raised,
        or the row refused — keeps it held. Never read back off the graph (`Drafts.landed`)."""
        lands, written = [], True
        token = _LANDS.set(lands)
        for at in held:
            self._lands(at, caller_id())
        try:
            yield
        except Undecided as u:
            written = u.whole
            raise
        except BaseException:
            written = False
            raise
        finally:
            _LANDS.reset(token)
            if on_the_log is None or not written:
                self._landed_held(lands, written)
            elif lands:
                on_the_log.then(lambda _: self._landed_held(lands, on_the_log.outcome.accepted))

    def _landed_held(self, lands: list, written: bool) -> None:
        """The acts `lands` registered, landed where `written`; in flight no longer either way. A split landed here
        supersedes the authoring kept on its node: that authoring's landing would write over the admission (its own act
        lands through `build.land`, which ends it there) — a go never held itself leaves on the record (`drafts.never_held`)."""
        beside = {}
        for at, *_ in lands if written else ():
            if (rec := self.drafts.kept_as(at)).get("kind") == SPLIT_DRAFT:
                if self._another_go(kept := self.authorings.kept_record(rec["node"]), at):
                    beside[at] = (gone := never_held(self._graph, at, kept),)
                    self.emit_info("admission", f"{rec['node']}: replaced by the act landed there, nothing of it issued: {named(gone)}")
                self.authorings.landed(rec["node"])
        for at, (by, said) in {x[0]: x[1:3] for x in lands}.items() if written else ():
            words = self.drafts.words(at) if said is None else said
            self.drafts.landed(at, by, beside.get(at, ()))
            for w in words:
                self.mint(**w)
        for *_, stamp in lands:
            self.drafts.landing.remove(stamp)

    def _held(self, node, at: str) -> Optional[tuple]:
        """The act `at` its author holds on `node` at the bar, where it may still be answered (`Drafts.ids`), or None."""
        if at not in self.drafts.ids(node):
            return None
        with self.drafts.at(at):
            return self.draft(node)

    def _over(self, node, at: str, held: tuple, draft: tuple) -> tuple:
        """`draft` made over `held`, the act of the same party and kind held as `at` on `node`: the later act states what
        he holds now (§11.3: a packet is installed whole; §12.16 (ii): his own act, lifted by his own acts), so where it
        states an item the held one carries — a version's field, a criterion, a child's contract — its statement stands,
        and what of the held act it dropped or changed is said, item by item, here and on the record. A split's act came
        composed (`_over_the_held`), compared as the whole split each leaves (`admission.flat`); a packet's takes the held
        one's place. Never unsaid: what neither states is undone
        only at a landing, which is refused (`_undone`). Returned three times: what the act changed of the held one, the
        line its refusal says; that with all the held act now states, its record (`composed`) — read on request, never
        said by every act made over it (a split's whole draft, every mapping, 76 KB in one answer, 2026-12-07); and the
        changes item by item, the record a long list of them is read by (`changed`)."""
        if draft[0] == SPLIT_DRAFT:
            t = self._graph.get_task(TaskId(str(node)))
            was, now = (flat(self._split_value(t, d)) for d in (held, draft))
        else:
            was, now = self._packet_items(node, held), self._packet_items(node, draft)
        items = changes(was, now) + added(was, now)
        moved = "; ".join(items)
        what = f"it now holds {self._holds(draft)}" + (f"; of the held act, by this one: {moved}" if moved else "")
        if held[:3] != draft[:3]:
            self.emit_info("admission", f"{node}: {draft[0]} made over {at}, the act its author held there: {what}")
        made = f"Made over {at}, held on {node} by its author"
        # …what it changed is the act's own outcome (`listed`, `outcome`): said at the agents' door where it fits, past
        # that counted and read by its own record
        # …and what the draft now holds is its outcome too (op_a_held_act_is_never_replaced_unsaid): an agent that sent
        # two children learns the third still stands — the children and the drops said where they fit, the rest read
        holds = self._holds_now(draft)
        now = plain(f"{made}: it now holds ") + listed("; ".join(holds), holds, f"get_review(task_id={node}, "
                                                       "section=draft_review/composed)", outcome=True)
        return (now + plain("; of the held act, by this one: ") + listed(moved, items, f"get_review(task_id={node}, "
                                                                         "section=draft_review/changed)", outcome=True)
                + "." if items else now + "."), f"{made}: {what}.", items

    def _holds_now(self, draft: tuple) -> list[str]:
        """What a held act now holds, as its outcome is said: a split's children and drops (its mappings and register in
        its record); a packet's line (`_holds`)."""
        kind, args, act, _ = draft
        if kind != SPLIT_DRAFT:
            return [self._holds(draft)]
        return [f"children {', '.join(str(c[0]) for c in args[1]) or 'none'}",
                f"drops {', '.join(map(str, act.get('drops') or ())) or 'none'}"]

    def _packet_items(self, node, d: Optional[tuple]) -> dict:
        """A packet act's items (`admission.items_of`) — its contract's and what it states beside it, or the goal's edges
        —; for None, the packet that stands."""
        t = self._graph.get_task(TaskId(str(node)))
        if d is None:
            return {} if t is None else {**items_of(t.spec), ("act", "deadline"): t.deadline, ("act", "max_iterations"):
                                         t.max_iterations, ("act", "new_assignee"): str(t.assignee) if t.assignee else None}
        kind, args, act, _ = d
        if kind == VERSION_DRAFT and args[0] == "DEPS":
            return items_of(tuple(act["edges"]))
        spec = args[1] if kind == ROOT_DRAFT else args[2]
        return {**items_of(spec), **{("act", k): act[k] for k in _PACKET_ACT if act.get(k) is not None},
                **({("act", "assignee"): str(args[2])} if kind == ROOT_DRAFT else {("act", "signal"): args[0]})}

    def _undone_by(self, node, draft: tuple, act: dict) -> list[str]:
        """What installing `draft` would undo unsaid of what was installed after it was held, over what `act` says it was
        held over (`over`): a child's contract, a version's packet."""
        kind, args, *_ = draft
        if kind == SPLIT_DRAFT:
            value = self._split_value(self._graph.get_task(TaskId(str(node))), draft)["children"]
            return [f"{k}: {lost}" for k, was in (act.get("over") or {}).items()
                    if k in value and (t := self._graph.get_task(TaskId(k))) is not None
                    for lost in self._undone(flat(was), flat(child_value(t)), flat(value[k]))]
        if kind != VERSION_DRAFT or args[0] == "DEPS" or act.get("over") is None:
            return []
        now = self._packet_items(node, None)
        return self._undone({**items_of(act["over"]), **{("act", k): v for k, v in (act.get("over_act") or {}).items()}},
                            now, {**{k: v for k, v in now.items() if isinstance(k, tuple) and k[0] == "act"},
                                  **self._packet_items(node, draft)})

    @staticmethod
    def _undone(was: dict, now: dict, held: dict) -> list[str]:
        """What a landing would undo unsaid: each item installed after the act was held over `was`, as it stands `now`,
        which the act carries as it was (`admission.dropped`) — and which way it moved."""
        return [f"{_said(k)} ({'added' if k not in was else 'dropped' if k not in now else 'changed'} after it was held, "
                f"{'absent from' if k not in held else 'as it was in'} the held act)" for k in dropped(was, now, held)]

    @staticmethod
    def _holds(draft: tuple) -> str:
        """What a held act states, in a line."""
        kind, args, act, _ = draft
        if kind == SPLIT_DRAFT:
            reg = act.get("register")
            return (f"children {', '.join(str(c[0]) for c in args[1]) or 'none'}; mappings "
                    f"{', '.join(f'{n}→{k}' for k, ns in args[2].items() for n in ns) or 'none'}; drops "
                    f"{', '.join(map(str, act.get('drops') or ())) or 'none'}; register "
                    f"{', '.join(n.item for n in reg.items) if reg is not None else 'as it stands'}")
        if kind == VERSION_DRAFT and args[0] == "DEPS":
            return f"the goal's edges {', '.join(_said(e) for e in act['edges']) or 'none'}"
        spec = args[1] if kind == ROOT_DRAFT else args[2]
        return f"{kind}: {spec.description!r}, criteria {', '.join(c.name for c in spec.criteria)}"

    def _undoes(self, node, at, lost: list) -> str:
        """The refusal of a landing that would undo, unsaid, what was installed after its act was held."""
        return (f"{at} on {node} does not land: since it was held, {'; '.join(lost)} — landed, it would undo that "
                f"unsaid. Its author restates it over what stands now, by the same act sent again as it should stand: it "
                f"is made over the held one, what it changes said (§11.5), and lands over what was installed.")

    def read_reopened_with(self, read) -> None:
        """`read(task)` → the closings its delivery reopened (`reopened`), said at its issuer's verdict step."""
        self.reopened = read

    def read_validations_with(self, starts) -> None:
        """`starts(task)` → does the host's dispatcher start a validator on this delivery with nobody asking
        (`validate.validation_starts`): the act's own rule, read by who says what a Start would begin."""
        self.validation_starts = starts

    def lift_of(self, node) -> str:
        """How what is held on `node` is lifted, by whoever's it is — one wording for every door."""
        drafted = ", draft=true" if self._graph.get_task(TaskId(str(node))) is not None else ""   # …else nothing stands
        return (f"`review_decomposition(task_id={node}{drafted})` reads it as it is kept; answer every finding — "
                f"`dispute_finding(task_id={node}, criterion=<key>, why=<your reason>{drafted})`, or the draft repaired and sent again, which keeps the "
                f"answers and the findings its change does not touch; a review that could not be had is run again, or "
                f"answered EXPLORE: `dispute_finding(task_id={node}, criterion={NO_VERDICT!r}, why=<your reason>{drafted})`, contact deciding (§9.9); "
                f"then it lands as it was sent: send this same call again, unchanged, or call "
                f"`auto_decompose(root_id='{node}', land=true)`; or its author takes it back, nothing of it issued: "
                f"`auto_decompose(root_id='{node}', withdraw=true)`")

    def signer(self, party, by=None) -> tuple:
        """(who makes an act that is `party`'s — `by`, else a door's caller, else `party` himself —, does he sign as him):
        the bar's one reading, asked too of a split before its goal is issued."""
        caller = None if the_system_decides() else CALLER.get()
        who = by or (caller.name if caller is not None else party)
        return who, by is None and the_system_decides() or self.answers_for(party, who)

    def answers_for(self, party, who) -> bool:
        """Does `who` answer what is `party`'s — the party itself, or its person: the one it works for where it is the
        system's or his agent working in its chat (`in_chat_names`), any of his names where it is his (§10.1, §10.4)?"""
        his = self.system_moves_for(party) or str(party) in PERSONS_NAMES or str(party) in _in_chat_names(self._graph)
        return signs_as(party, who) or str(who) in PERSONS_NAMES and his

    def held_by_another(self, node) -> Optional[str]:
        """The refusal of the caller's go on the goal `node`, not standing, while another party holds a go for its review,
        whatever id either names — a project has one root (§15.2) — : the goal is that party's until he lands it, gives
        another go or takes it back (§12.13: every state's owner has a move) —, or None. It names the caller's own move
        meanwhile (§12.16 (ii)). None for a call no door served: it is signed by no party apart from the act's own
        (`signer`)."""
        who = caller_id()
        theirs = [(at, rec) for at in self.drafts.ids() if (rec := self.drafts.kept_as(at))["kind"] == ROOT_DRAFT
                  and not signs_as(rec["party"], who)]
        if not theirs or CALLER.get() is None:
            return None
        at, rec = theirs[0]
        file = self.held_file(rec["node"])
        writes = f"`refine_plan(plan={file}, note=<what it must mend>)`" if file else "`plan(request=<the goal>)`"
        return (f"the goal on {rec['node']} is {rec['party']}'s: his go{f' on the plan {file}' if file else ''} is held for its "
                f"review and stands as it was; no other party's go takes its place"
                + (f", on {node} no more than there: a project has one root" if str(node) != rec["node"] else "")
                + f". It ends by his moves: its findings answered and the go landed, his go on a repaired plan, or "
                  f"`auto_decompose(root_id='{rec['node']}', withdraw=true)`. " + (
                    f"You {'answer for him' if self.answers_for(rec['party'], who) else 'accept this goal'}, so that last is "
                    f"yours too, and then this go again" if self.takes_back(at, who)
                    else f"Yours meanwhile: {writes} writes a plan file for his go"))

    def takes_back(self, at: str, who) -> bool:
        """May `who` withdraw the act held as `at` — its party, or his person (`answers_for`); and, of a go, whoever signs as
        the goal's issuer it lands under, named in the act or recorded at the go: a goal's closing is its issuer's (§10.1,
        §12.5), and of the act no more is his."""
        rec = self.drafts.kept_as(at)
        if self.answers_for(rec["party"], who):
            return True
        if rec["kind"] != ROOT_DRAFT:
            return False
        with self.drafts.at(at):
            issuer = self.draft(rec["node"])[2].get("issuer") or self._storage.get_setting(root_issuer_key(TaskId(rec["node"])))
        return bool(issuer) and signs_as(issuer, who)

    def or_taken_back(self, node, who) -> str:
        """What a refusal over the act held on `node` adds for `who` where that act is not his but he may take it back
        (`takes_back`): that move."""
        at = self.drafts.held(node)
        return (f". You accept this goal: `auto_decompose(root_id='{node}', withdraw=true)` takes the go back, nothing of it "
                f"issued" if at is not None and not self.answers_for(self.drafts.kept_as(at)["party"], who)
                and self.takes_back(at, who) else "")

    def replace_the_held_go(self, node, file: str) -> None:
        """The go the caller holds on the goal `node` let go for his new one, on the plan file `file` — no other party's is
        held there (`held_by_another`) —: its exit on the record and the feed, as a withdrawal's."""
        for at in self.drafts.ids(node):
            if self.drafts.kept_as(at)["kind"] == ROOT_DRAFT:
                self.drafts.drop(at, f"replaced by its author's go on {file}: nothing of it was issued")
                self.emit_info("admission", f"{node}: the go held as {at} is replaced by {caller_id()}'s go on {file}: nothing of "
                                            f"it was issued")

    def _packet_over_its_review(self, sd: SignalData, t: Optional[Task]) -> None:
        """A signal at the bar, whoever sends it (`_over_its_review`): a root's packet — its creation, or a version that
        changes its goal or a criterion (`reads_less`), by ASSIGN or ACCEPT_CHALLENGE (§12.16) —; below a root, one that
        maps a child or returns one to its split (a reopen). A plain revision of a child passes (§12.10)."""
        new = sd.new_spec if sd.signal == Signal.ACCEPT_CHALLENGE else sd.spec
        if sd.signal not in (Signal.ASSIGN, Signal.ACCEPT_CHALLENGE) or _ADMITTING.get():
            return
        if t is None:
            if new is not None and not sd.parent_id and second_root_refusal(self.all_tasks(), sd.task_id) is None:
                self._root_over_its_review(sd.task_id, new, sd.assignee or sd.source, sd.source,
                                           max_iterations=sd.max_iterations, deadline=sd.deadline, issuer=sd.source)
        elif sd.signal not in available_signals(t.state) or signer_refusal(self._graph, t.id, sd.signal, sd.source):
            return                                    # …the machine's own refusal, in its own words
        else:
            self._version_over_its_review(sd, t, new)
            self._part_over_its_review(sd, t, new)

    def _version_over_its_review(self, sd: SignalData, t: Task, new: Optional[Spec]) -> None:
        """A node's new version at its own bar: a root's that changes its goal or a criterion (`reads_less`); any node's
        that changes the goal or criteria its split carries (§9.6: the right side of the split's entailment) — read with
        that split (`critic.runner.critique_node`, `root`)."""
        with self._splits:      # …whether one of his is held, read in the section that keeps
            split = bool(self._graph.get_active_children(t.id))
            moved = new is not None and (reads_less(t.spec, new) if t.parent_id is None and not split else split and (
                (new.description, new.scope, new.criteria) != (t.spec.description, t.spec.scope, t.spec.criteria)))
            # …and one that by itself would pass, where its party holds a version here: made over that one, never beside
            # it, so the held one, landing, undoes nothing it did not state (`_over`)
            now = self._packet_items(t.id, None)
            stated = {("act", k): v for k, v in (("new_assignee", str(sd.assignee) if sd.assignee else None),
                                                  ("deadline", sd.deadline), ("max_iterations", sd.max_iterations)) if v}
            held = None if self.drafts.pinned(t.id, VERSION_DRAFT) else self._held(
                t.id, self.drafts.id(t.id, VERSION_DRAFT, str(sd.source)))
            over_held = held and (new is not None or bool(stated))
            was = (held[2] if held and held[2].get("over") is not None else
                   {"over": t.spec, "over_act": {k[1]: v for k, v in now.items() if isinstance(k, tuple) and k[0] == "act"}})
            if moved or over_held:
                self._over_its_review(t.id, (VERSION_DRAFT, (sd.signal.name, str(t.id), new, str(sd.source)), {
                    "new_assignee": str(sd.assignee) if sd.assignee else None, "deadline": sd.deadline,
                    "max_iterations": sd.max_iterations, "reason": sd.revision_reason, "justification": sd.justification,
                    "block_sources": tuple(map(str, sd.blocker_task_ids)), "block_refuted": sd.external,
                    "over": was["over"], "over_act": was["over_act"]}, None),
                    _root_key(self._graph, t.id, new, self._held_words(
                        self.drafts.pinned(t.id, VERSION_DRAFT) or self.drafts.id(t.id, VERSION_DRAFT, str(sd.source)),
                        t.id, VERSION_DRAFT)), self._graph.issuer_of(t.id), by=str(sd.source))

    def _part_over_its_review(self, sd: SignalData, t: Task, new: Optional[Spec]) -> None:
        """A part's new version at its parent's bar where it changes the split: it maps a criterion (`covers`), returns
        to the split (a reopen), or reads a producer it did not (a Dep edge its criterion writes, §2.7). Its plain
        revision passes (§12.10)."""
        if t.parent_id is None:
            return
        part = t.id in {k.id for k in self._graph.get_active_children(t.parent_id)}
        was = self._graph.declared_edges(t.id)
        reads = [p for p in producers_of(new, ()) if p not in producers_of(t.spec, was)] if new is not None else []
        # …a part naming no contract of its own keeps the one the split as it will stand gives it (`made_over`)
        if (sd.covers or not part or reads) and self._split_over_its_review(
                t.parent_id, [(t.id, new if part else new or t.spec, sd.assignee or (None if part else t.assignee),
                               sd.deadline)],
                {str(t.id): tuple(sd.covers)},
                deps={str(t.id): tuple(was) + tuple(DepEdge(TaskId(p), t.id) for p in reads)} if reads else None
                ).get("draft"):
            raise ValueError(f"the split of {t.parent_id} changes by its admission, which records it (§11.5): "
                             f"`auto_decompose(root_id='{t.parent_id}', land=true)` makes this act")

    def _root_over_its_review(self, task_id, spec: Spec, assignee, poser, **act) -> None:
        """A root's creation at the bar, kept as posed — with the split it is posed with. Landed where it is held, it stays
        its poser's: another's landing neither takes it over nor lands it, and another's creation is refused while it is
        held (`held_by_another`)."""
        if self._graph.get_task(task_id) is None:
            split, held = _POSED_WITH.get(), self.drafts.kept_as(self.drafts.pinned(task_id, ROOT_DRAFT)).get("party")
            who, signs = self.signer(held or poser)       # …whose it is: the goal's, before it has a holder
            if held and not signs:
                raise ValueError(self._not_his(ROOT_DRAFT, task_id, held, who) + self.or_taken_back(task_id, who))
            by = str(held or who)
            with self._splits:
                if not held and (why := self.held_by_another(task_id)):
                    raise ValueError(why)
                self._over_its_review(task_id, (ROOT_DRAFT, (task_id, spec, assignee), {**act, **(
                    {"split": split} if split else {})}, None), _root_key(self._graph, task_id, spec, split=split), by, by=by)

    def _split_over_its_review(self, parent_id, children: list, covers: dict, **act) -> dict:
        """What an act short of an admission would leave of `parent_id`'s split, at the bar — held as the admission that
        makes it, its battery apart."""
        parent = self._graph.get_task(TaskId(str(parent_id)))
        with self._splits:
            args, act, adds = self._over_the_held(parent, (parent_id, list(children), dict(covers)),
                                                  {**act, "check": False})
            return self._bar(parent, args, act, lands=not adds)(as_drafted(self._graph, parent, *args[1:], **act))

    def _bar(self, parent: Task, args: tuple, act: dict, lands: bool = True):
        """(split as it will stand) → the bar of the admission `args`, `act` of `parent`'s split (`_over_its_review`)."""
        named = [str(x[0]) for x in args[1]]
        act = {**act, "over": {**{k: child_value(t) for k in named if (t := self._graph.get_task(TaskId(k))) is not None},
                               **{k: v for k, v in (act.get("over") or {}).items() if k in named}}}

        def bar(split) -> dict:
            """What the act's record is over."""
            key = split_key(self._graph, split)
            stood = {k: v for k, v in last_admission(self._graph, parent.id).items() if k == "reviewed"}
            return self._over_its_review(parent.id, (SPLIT_DRAFT, args, act, None), key, parent.assignee,
                                         stands=stood if key == standing_key(self._graph, parent) else None, lands=lands)
        return bar

    def _answered_in_words(self, sd: SignalData) -> SignalData:
        """A move that ends a BLOCK, by whichever road, with its party's words logged as its reason (§11.3), beside a
        re-ASSIGN's typed cause. On no other move: what nobody was waiting for is kept off the log that shows it."""
        words = PERSONS_WORDS.get().strip() or ISSUERS_WORDS.get().strip()
        if not words or sd.signal not in (Signal.ASSIGN, Signal.RESOLVE_BLOCK) or standing_block(
                self._audit.get_entries(sd.task_id)) is None:
            return sd
        return dataclasses.replace(sd, reason="\n".join(dict.fromkeys(filter(None, (sd.reason, words)))))

    def _answers_packet(self, old: Task, new_spec: Spec) -> Spec:
        """A dispute's corrected contract read in as a revision's is, at every door that sends one (§11.3: it "installs
        a packet exactly as an ASSIGN does"; §12.16: what an implementation requires of a packet it requires of
        new_spec): the person's words kept on a criterion re-sent without them, each producer read as it stands now.
        A bare `depends_on` entry is refused: declaring an edge is the
        split's act (`add_dependency`), which a dispute's answer does not make — the issuer lifts it by giving the entry its check, or by that act after the answer."""
        new_spec = self._read_live(_keeps_asked(old.spec, new_spec, PERSONS_WORDS.get()), old.spec)
        if self._wire_seams(new_spec, old.id)[1]:
            raise ValueError(f"ACCEPT_CHALLENGE's new contract for {old.id} carries a bare `depends_on` entry: that "
                             f"declares a Dep edge, the split's act, not the dispute's answer — give the entry its "
                             f"check, or answer first and declare the edge after with `add_dependency` (declared while "
                             f"the dispute stands, it re-issues the node and the dispute goes unanswered)")
        # …a contract pinning nothing is the loop's invariant to refuse, ON THE LOG, where every installed packet lands
        # (`loop._validate_effects`; `send_signal_sync` hears it and names it); what settles once it took is
        # `send_signal_sync`'s (`_settled_revision`)
        return new_spec

    def assign_task(
        self,
        task_id: TaskId,
        spec: Spec,
        assignee: AgentId,
        parent_id: Optional[TaskId] = None,
        max_iterations: Optional[int] = None,
        deadline: Optional[datetime] = None,
        issuer: Optional[AgentId] = None,
        covers: tuple = (),
        split: Optional[dict] = None,
    ) -> Task:
        """Create a task and send ASSIGN signal. Convenience method. A root created here is issued only over a reading
        of its criteria against the person's words (`_over_its_review`), whoever creates it.

        `issuer` matters only for a ROOT: the goal's issuer, when it is not the root's own Del (a user
        handing the whole goal to a system executor stays its customer — `Graph.issuer_of`). Below a
        root the issuer is the parent's Del by definition, and a different one is refused.

        deadline completes the T=(spec, criteria, deadline) primitive (§2);
        without it CHECK-3 (deadline consistency) is vacuous.

        `split`: the split a root is posed with (`decompose_task`'s arguments), drafted before its issue (§11.5): the
        root is held on what a review of the two finds, never issued to lose its split after; its executor admits it next.

        `max_iterations` bounds the DELIVER→FAIL loop (§12.15) and is a field of the CONTRACT, not a
        property of the installation: the canon fixes the number by fiat (§12.15: "pinned by no
        FM"), so it is chosen per task by whoever issues it. The default exists so an unattended
        loop cannot retry all night unnoticed — it is a convenience, not a bound on the project.
        """
        if max_iterations is None:
            max_iterations = project_max_iterations(self._graph)
        spec = self._read_live(spec)
        spec, seams = self._wire_seams(spec, task_id)       # the wire's bare `depends_on` entries: declared edges
        if parent_id is None and (no := second_root_refusal(self.all_tasks(), task_id)):
            raise InvariantViolation(no)
        refuse_a_d_cycle(self._graph, task_id, parent_id)
        # Creation is the ASSIGN effect (CREATE_TASK), logged — no unlogged pre-save. ASSIGN is an
        # issuer signal: source = parent's assignee or self. send_signal_sync so the node exists on return.
        parent = self._graph.get_task(parent_id) if parent_id else None
        # A PARENT THAT IS NOT A NODE IS NOT A PARENT. This looked the parent up and, finding
        # nothing, went on: the child was created carrying a `parent_id` that names no node, and
        # `/api/graph` then emitted an EDGE with an endpoint outside its own node set. Found by
        # opening the page (2026-09-06): the whole graph rendered EMPTY, because a renderer handed
        # an edge to a nonexistent source refuses the batch — the header counted fifteen nodes over
        # a blank canvas, with nothing said. Its own origin is instructive: the CLI door ate
        # `--assignee me` into the POSITIONAL slot, so `parent_id` became the string "me" (fixed the
        # same day) — an unnoticed typo silently produced a graph that cannot be drawn.
        # D is a DAG over NODES (§15.3), which is the same rule the self-parent and cycle guards
        # beside this one enforce; an edge to a non-node is not an edge in it.
        if parent_id and parent is None:
            raise ValueError(
                f"parent {parent_id!r} does not exist, so {task_id} cannot hang under it — D is a "
                f"DAG over NODES (§15.3), and an edge to something that is not one is not an edge in "
                f"it. Create the parent first (`create_task(task_id={parent_id}, spec=<spec>)`), or — only while this "
                f"project has no root yet — leave `parent_id` out and this node becomes it: a "
                f"project has exactly one.")
        if why := issuing_condition(parent, task_id):
            raise ValueError(why)
        refuse_a_contract_that_pins_nothing(self._graph, task_id, spec)
        if issuer and parent is not None and str(issuer) != str(parent.assignee):
            raise ValueError(
                f"the issuer of '{task_id}' is its parent's executor ({parent.assignee}), not "
                f"{issuer}: below a root the issuer is Del(parent) by definition (§10.1).")
        if parent is not None and self._graph.get_task(task_id) is None:
            # a child created into a split is an admission of it (§11.5): the same act `decompose_task` performs
            with amid(then=f"Once `get_task(task_id={task_id})` shows it, it is whole and nothing is to be sent: the same call is "
                           f"refused as of a node that exists. Not shown once the engine is done with it: the same call makes it"):
                self._admit(parent_id, [(task_id, spec, assignee, deadline)], {str(task_id): tuple(covers)},
                            max_iterations=max_iterations, deps={str(task_id): seams} if seams else None)
            return self._graph.get_task(task_id)
        if issuer and parent is not None and str(issuer) != str(parent.assignee):
            raise ValueError(
                f"the issuer of '{task_id}' is its parent's executor ({parent.assignee}), not "
                f"{issuer}: below a root the issuer is Del(parent) by definition (§10.1).")
        if parent is None:       # …before anything of it is written, its issuer included
            with _posed_with(split):
                self._root_over_its_review(task_id, spec, assignee, issuer or assignee, max_iterations=max_iterations,
                                           deadline=deadline, issuer=issuer, covers=covers)
        if issuer and parent is None and self._graph.get_task(task_id) is None:
            self.record_root_issuer(task_id, issuer)
        if why := dep_cycle_closed(self._graph, task_id, [e.from_id for e in seams]):
            raise ValueError(why)
        source = (parent.assignee if parent and parent.assignee
                  else self._graph.issuer_of(task_id) if self._graph.get_task(task_id) is not None
                  else AgentId(self._storage.get_setting(root_issuer_key(task_id)) or assignee))
        with amid(left=_edges_said(seams)), _posed_with(split):
            a = self._landed(SignalData(
                signal=Signal.ASSIGN, task_id=task_id, spec=spec, source=source,
                assignee=assignee, parent_id=parent_id, deadline=deadline, max_iterations=max_iterations,
                covers=tuple(covers),
            ))
        if a.rejected:
            # a refused ASSIGN creates nothing — said in the rule's own sentence, not as a node that is not there
            raise ValueError(self.refusal_of(task_id, Signal.ASSIGN, a).refusal.why)
        if seams:
            with amid(stands=[f"{task_id}, issued"]), _admitting(parent is None):   # …a goal's edges, read with it
                self._redeclare(self._graph.get_task(task_id), tuple(self._graph.declared_edges(task_id)) + seams)
        if parent_id:
            # cross-node invalidation: a (re-)assigned child changes the parent's
            # CHECK-1/CHECK-7 (coverage / sufficiency read child criteria) → recompute + dirty.
            self._recompute_checks(parent_id)
        return self._graph.get_task(task_id)

    # === Authoring operations (UPPER layer — desugar to the 12 signals, NOT new signals) ===

    def revise(self, task_id: TaskId, new_spec: Spec, agent: AgentId, reason=None,
               deadline=None, max_iterations: Optional[int] = None,
               block_sources: tuple = (), block_refuted: bool = False, words: Optional[str] = None,
               said: str = "") -> Task:
        """Revise a node's spec — canon v3.7 §12.3 Inv-1: a packet change on a live node = **re-ASSIGN under
        the SAME id → OFFERED** (NOT the CANCEL signal). The executor re-ACCEPTs/CHALLENGEs the new contract;
        each version is appended to the log (Inv-7: the immutable record is the LOG, not the node).

        `agent` must be the issuer (ASSIGN is an issuer signal — validated). The subtree is RETAINED
        (revision ≠ abandonment): no cascade; coverage staleness surfaces via CHECK-1 + non-redundancy/
        CHECK-1b (dangling covers) + CHECK-3 (Dep consumers) for the agent to resolve (surface-don't-destroy).
        Only a genuine abandon (CANCEL → CANCELLING → ABANDONED) cascades. An accepted challenge installs a version
        by the same act (§11.3).

        `reason` (optional RevisionReason, §15.4): the causal type of the revision — SPEC_DEFECT
        (criteria were wrong → counts in q_T) / SCOPE_EXPANSION (sanctioned §15.4 — never counts) /
        CAPABILITY_MISMATCH (Del change → counts in q_Del) / OTHER. Untyped counts in neither numerator.
        `words`: its reason in words, logged with the ASSIGN (§11.3) — the move's own, never a quote of the person
        standing in for it (`said` is that).

        `block_sources` / `block_refuted`: a revision of a BLOCKED node may answer its block's records as RESOLVE_BLOCK
        does — the confirmed source set, or refuted (§15.5: a re-ASSIGN's reason adjudicates); unanswered, they close.

        A criterion the revision re-sends under its name with no `asked` keeps the words of the person it states (§2.2:
        his words are the root's criteria): a revision replaces what it says, never the words it is silent on. `said`:
        the person's words this revision is made on, recorded as `asked` on each criterion it changes or adds.
        """
        if (t := self._graph.get_task(task_id)) is not None:
            new_spec = _keeps_asked(t.spec, new_spec, said)
        return self._revise(task_id, new_spec, agent, reason=reason, deadline=deadline,
                            max_iterations=max_iterations, block_sources=block_sources, block_refuted=block_refuted,
                            words=words)

    def edit_accepted_risks(self, task_id: TaskId, accepted_risks: tuple, agent: AgentId,
                            risk_components: Optional[tuple] = None, words: Optional[str] = None) -> Task:
        """UPPER convenience = read-modify-write over REVISE: replace a node's ACCEPTED_RISKS — and, given, its STD-3
        components, the grouping of the same register (§9.4) — keep the rest.
        Desugars to the lower signal path (no new command, no bypass). The whole packet is re-sent; the
        unchanged fields are carried for you (the human/agent edits one field)."""
        t = self._graph.get_task(task_id)
        if t is None:
            raise ValueError(f"task {task_id} not found")
        base = self.packet_of(t, agent)
        new_spec = dataclasses.replace(base, accepted_risks=tuple(accepted_risks),
                                       risk_components=(base.risk_components if risk_components is None
                                                        else tuple(risk_components)))
        return self.revise(task_id, new_spec, agent, words=words)

    def packet_of(self, t: Task, by) -> Spec:
        """The packet a door of `by`'s edits one field of on `t`: the version he holds there at the bar, else the one that
        stands — so the edit is made over his held version (`_over`), as a split's door is made over his held split."""
        held = self._held(t.id, self.drafts.id(t.id, VERSION_DRAFT, str(by)))
        return held[1][2] if held and held[0] == VERSION_DRAFT and held[1][0] != "DEPS" else t.spec

    def admit_register(self, task_id: TaskId, register: Register, agent: AgentId) -> Task:
        """The decomposer's act on his own node: the split's register admitted with it (§11.5) — `admission`."""
        with self._splits:
            node = self._graph.get_task(task_id)
            if (node is not None and str(agent) == str(node.assignee) and not self.drafts.pinned(task_id, SPLIT_DRAFT)
                    and self._held(task_id, self._drafts_id(node)) is not None):
                self._admit(task_id, [], {}, register=register)     # …made over the admission he holds there
                self._recompute_checks(task_id)
                return self._graph.get_task(task_id)
            with self._landing():
                t = _admit_register(self._graph, self._storage, len(self._audit), task_id, register, agent,
                                    self._validate,
                                    self._bar(node, (task_id, [], {}), {"register": register}) if node is not None else None)
        self._recompute_checks(task_id)
        return t

    def edit_criteria(self, task_id: TaskId, criteria: tuple, agent: AgentId, reason=None, said: str = "",
                      words: Optional[str] = None) -> Task:
        """UPPER convenience = RMW over REVISE: replace a node's criteria, keep description/ACCEPTED_RISKS.
        The node's Dep edges are no part of them (§2.7) and stand as they are — `remove_dependency` cuts one.
        `reason` (§15.4): SPEC_DEFECT = the criteria were WRONG (counts in q_T); SCOPE_EXPANSION =
        sanctioned growth of the goal (§15.4 — never counts); untyped = uncounted (documented bias)."""
        t = self._graph.get_task(task_id)
        if t is None:
            raise ValueError(f"task {task_id} not found")
        # …THE PINNED PROCEDURE OF A CRITERION THE CALLER RE-SENT WITHOUT ONE. Nobody rewording a criterion is asking
        # to DELETE the check that decides it, and losing it is invisible until the node is refused for pinning
        # nothing — after the work exists, which is when a procedure may no longer be authored
        # honestly. Passing the criterion WITH a `check` still replaces it, so an issuer who means
        # to change the procedure can; only silence carries the old one forward.
        # …AND ITS COMPOSITION FUNCTION, one field further along the same argument: nobody
        # rewording a criterion is asking to withdraw the statement of HOW its children secure it
        # (§2.4), and losing it puts CHECK-7 back on its assumed sum without a word.
        base = self.packet_of(t, agent)
        _had = {c.name: c.check for c in base.criteria if c.check}
        _had_fn = {c.name: c.composition for c in base.criteria if c.composition}
        criteria = tuple(Criteria(c.name, c.description, c.input, c.expected, c.n, c.timeout,
                                  c.depends_on, c.check or _had.get(c.name, ()),
                                  c.composition or _had_fn.get(c.name, ""), c.asked)
                         for c in criteria)
        new_spec = dataclasses.replace(base, criteria=tuple(criteria))
        return self.revise(task_id, new_spec, agent, reason=reason, said=said, words=words)

    def reassign(self, task_id: TaskId, new_assignee: AgentId, reason=None, words: Optional[str] = None) -> Task:
        """UPPER: change a node's executor (Del). Canon Inv-1 fixes Del(t) at ASSIGN too → a change is a
        revision: re-ASSIGN (same id) carrying the new executor (the issuer acts). `reason` (§15.4):
        CAPABILITY_MISMATCH alone counts in q_Del; another reason (load, handoff), or none, does not — the type is
        the issuer's (§15.6 dial 3). Same node returned."""
        t = self._graph.get_task(task_id)
        if t is None:
            raise ValueError(f"task {task_id} not found")
        issuer = self._graph.issuer_of(task_id)
        return self._revise(task_id, self.packet_of(t, issuer), issuer, new_assignee=new_assignee, reason=reason,
                            words=words)

    def reopen(self, task_id: TaskId, agent: AgentId) -> Task:
        """UPPER convenience over the R′ edge (§12.14): re-ASSIGN a quasi-terminal (DONE/ABANDONED)
        under its OWN standing contract — the node returns to OFFERED to re-earn its verdict by fresh
        contact (REOPEN is restoration, not a 13th signal). Double-gated in the FSM at the
        chokepoint: finality-gate (not consumed — positive: the parent has not staked its aggregate
        and no Dep-consumer built on the result; negative: cascade not settled / parent not
        replanned) ∧ reopens < max_reopens (one sign-agnostic counter, Inv-5). A CONSUMED terminal
        is finally locked — recovery there is re-decomposition by the issuer, not reopen. To reopen
        WITH a new contract, use `revise` (same edge, spec carried)."""
        t = self._graph.get_task(task_id)
        if t is None:
            raise ValueError(f"task {task_id} not found")
        # …AND ITS PARENT MUST STILL BE LIVE. A child's REOPEN re-issues it (§12.14), so it is
        # refused under a parent that is settling or settled for the same reason its first ASSIGN is:
        # work re-issued under a closed goal is owed to nobody.
        if why := issuing_condition(self._graph.get_parent(task_id), task_id):
            raise ValueError(why)
        # REOPEN is restoration of a SETTLED node. ESCALATED is not settled — it is waiting for this
        # very caller — so the verb is refused and the act that exists is named instead. Left
        # unrefused it would have quietly worked (the edge out of ESCALATED is an ordinary re-ASSIGN),
        # and the two verbs would blur: one spends a reopen against the finality gate, the other is
        # the issuer answering a question the protocol asked him.
        if t.state == State.ESCALATED:
            raise ValueError(
                f"{task_id} is not settled — it is ESCALATED, which means it is waiting for YOU "
                f"(§12.5). `reopen` restores a node that finished; here nothing finished. "
                f"{self.issuer_moves_on(task_id)}")
        return self._revise(task_id, t.spec, agent)

    # === Query API ===

    def get_checks(self, task_id: TaskId) -> list[CheckResult]:
        """Read the CACHED L0/L1 checks (O(1)) — kept fresh by _recompute_checks on
        every decomposition change (cheap eager invalidation). Many watchers read this
        without recomputing."""
        return self._storage.get_check_results(task_id)

    def _recompute_checks(self, node_id: TaskId, stale_review: bool = True) -> None:
        """Recompute + cache a node's L0/L1+anti-mock checks, and (by default) mark its L2 stale.

        `stale_review=False` is for an act that re-admits nothing — a child's revision (§12.10), a different
        executor named. The L0 checks still recompute, because those DO read Del (CHECK-6: every leaf has an owner).

        Why this matters, measured 2026-08-20: delegating IS a re-ASSIGN, so assigning executors
        staled the plan verdict that had just been obtained. A run then spent 50 minutes and $2.71
        in the loop `review_decomposition → assign executors → verdict stale → review_decomposition` — and worse, an executor
        that had already produced 157 seconds of work had its ACCEPT refused ("its parent's plan has
        no CURRENT Level-2 verdict") and the work was thrown away. The gate and the delegation verb
        were destroying each other, and the ordering that avoids it was documented nowhere.
        """
        refresh_checks(self._graph, node_id, stale_review)

    # === L2 critic / validation API ===
    # The L2 validate itself lives ABOVE the engine: gfso.critic.runner.review_decomposition(engine,
    # node_id) — the critic pulls decompose/adapters, and the engine imports core ONLY (the layer gate).
    # The engine keeps the pure storage reads its layer owns.

    # === The mode: who holds which nodes (the user's one knob) ===

    def record_root_issuer(self, task_id: TaskId, issuer: AgentId) -> None:
        """Record who issues a root about to be created — the goal's issuer, when the root's Del is
        someone else (`Graph.issuer_of`). Only before the root exists: a goal's issuer is fixed by its
        creation, and a later change is the person's own logged act (`hand_the_goal`), never a re-attribution of the
        moves already on the log."""
        if self._graph.get_task(task_id) is not None:
            raise ValueError(f"'{task_id}' exists — its issuer was fixed when it was created")
        self._storage.store_setting(root_issuer_key(task_id), str(issuer))

    def goal_issuer(self, held, asked=None) -> AgentId:
        """Who accepts a goal about to be started and held by `held` — the one its go names (`asked`: the person or the
        system party acting for him), else by its holder's kind: a goal a machine holds the system party accepts for him
        (§10.4's autonomous level), any other the person — so an agent holding it under its own name never accepts its
        own goal (§10.3)."""
        if asked is not None:
            to = PERSON if str(asked) in PERSONS_NAMES else str(asked)
            if to not in (PERSON, SYSTEM):
                raise ValueError(f"a goal is accepted by the person ({PERSON}) or by the system party for him "
                                 f"({SYSTEM}), not by {asked!r}")
            if why := self.goal_issuer_refusal(held, to):
                raise ValueError(why)
            return AgentId(to)
        return AgentId(SYSTEM if str(held) not in PERSONS_NAMES and self.system_moves_for(held) else PERSON)

    def goal_issuer_refusal(self, held, to) -> Optional[str]:
        """Why the system party may not accept a goal `held` holds, or None. A root the person holds himself is
        self-assigned, his own to accept (§10.1); any other the system may accept for him, its moves made by its own
        kind under any record (`issuer.system_mover`)."""
        if str(to) != SYSTEM:
            return None
        if str(held) in PERSONS_NAMES:
            return "the person holds himself the goal the system would accept: a root he holds is his own to accept (§10.1)"
        return None

    def hand_the_goal(self, task_id: TaskId, to, author) -> dict:
        """THE PERSON'S ACT moving who accepts a running goal — himself, or the system party acting for him (§10.4:
        switching is who occupies the role) — logged where it moved (`_move_root_issuer`); the goal's holder and its
        parts stay as they are. Never a switch of the project's mode: that moves no goal."""
        t = self._graph.get_task(task_id)
        if t is None or self._graph.get_parent(task_id) is not None:
            raise ValueError(f"'{task_id}' is no goal's root: below a root the issuer is Del(parent) (§10.1)")
        was, to = str(self._graph.issuer_of(task_id)), str(self.goal_issuer(t.assignee, to))
        if was not in FOR_THE_PERSON:
            raise ValueError(f"'{task_id}' is issued by {was}, not by the person or the system for him: its issuer role "
                             f"is {was}'s, not the person's to move")
        if was == to:
            raise ValueError(f"'{task_id}' is already accepted by {to}")
        self._move_root_issuer(t, AgentId(to), author, f"the person handed its acceptance from {was} to {to}")
        return {"task_id": str(task_id), "issuer": to, "was": was}

    def _move_root_issuer(self, root: Task, to: AgentId, author, why: str) -> None:
        """Hand the issuer role of the root `root` to `to`, logged where it moved (`issuer_moves_key`): the moves
        already on the log keep their signers, the ones from here on are `to`'s (§10.1: a change of who holds the role
        moves it at that change; §10.4: switching is who occupies the role)."""
        self.stops.before_the_frame_turns("the hand-over")
        was = str(self._graph.issuer_of(root.id))
        log = json.loads(self._storage.get_setting(issuer_moves_key(root.id)) or "[]")
        self._storage.store_setting(issuer_moves_key(root.id), json.dumps([*log, {
            "log_at": len(self._audit), "from": was, "to": str(to), "by": str(author), "why": why}]))
        self._storage.store_setting(root_issuer_key(root.id), str(to))
        self.emit_info("mode", f"{root.id}'s issuer is {to}, was {was}: {why}")

    def issuer_at(self, task_id: TaskId, at: int) -> Optional[AgentId]:
        """Who held the node's issuer role at log position `at`: a root's as its moves had it (`issuer_moves_key`) —
        the `from` of the first move logged after `at` —, else its issuer now."""
        if self._graph.get_parent(task_id) is None:
            for m in json.loads(self._storage.get_setting(issuer_moves_key(task_id)) or "[]"):
                if m["log_at"] > at:
                    return AgentId(m["from"])
        return self._graph.issuer_of(task_id)

    def read_the_old_mode_record(self) -> list[str]:
        """THE PROJECT'S OLD MODE RECORD READ INTO ITS NODES, where an earlier build left it to answer for them (§10.4:
        autonomy is per task and role; docs/notes/MODE_ON_THE_NODE.md step 4) — at every start, the product being
        published and its databases not only here, and by the pass over the projects nobody opens (`gfso migrate`).
        Each part once, marked, so a second reading moves nothing and the person's own later act is never undone:
        - under an AUTO record, a root the person's name issues and does not hold goes to the system party, by the rule
          a switch into AUTO had (`_hand_over`) — created under it, or switched into it by an earlier build, as its
          first ASSIGN stands to where the record began (`log_at`); its logged ASSIGN keeps its signer (Inv-7);
        - each live node the standing agent holds under a record that dispatched it is performed by those hands
          (`perform_key`), consented or not: an ACCEPT of this build writes them, an earlier build left them to the
          record, which no reading keeps after; a node already ended is left as it closed;
        - the live nodes held under the person's name where the record let his agent hold them (`solo`, `semi`) are
          named to him once: an agent of an earlier build worked as `user`, and only he tells the two apart.
        Every move said on the feed; returns what was said."""
        rec, said = _project_mode(self._graph) or {}, []
        if not self._storage.get_setting(SYSTEM_PARTY_READ):
            if rec.get("mode") == "auto":
                began = rec.get("log_at") if isinstance(rec.get("log_at"), int) else 0
                entries = self._audit.get_entries()
                first = lambda t: next((i for i, e in enumerate(entries) if e.task_id == t.id
                                        and e.signal == Signal.ASSIGN and not e.rejected), -1)
                said += [f"{r} is accepted by {SYSTEM}" for r in self._hand_over(
                    True, "migration", lambda t: "created under AUTO, issued by the system party acting for the person"
                    if first(t) >= began else "switched into AUTO by an earlier build")]     # …each said by its move
            self._storage.store_setting(SYSTEM_PARTY_READ, "1")
        if self._storage.get_setting(MODE_RECORD_READ):
            return said
        roster, moved = self._graph.roster or {}, len(said)
        h = rec.get("hands") if rec.get("perform") == "dispatch" else None
        for t in self._graph.all_tasks():
            if (h and t.state not in TERMINAL_STATES and not self._storage.get_setting(perform_key(t.id))
                    and str(t.assignee) == str(_config_agent_id())
                    and party_kind(self._graph, str(t.assignee), roster) != "machine"):
                self._storage.store_setting(perform_key(t.id), json.dumps({"hands": h, "on": consented_version(t)}))
                said.append(f"{t.id} is performed by {h}, as the old record dispatched it")
        if rec.get("mode") in ("solo", "semi") and (his := [
                str(t.id) for t in self._graph.active_tasks() if str(t.assignee) in PERSONS_NAMES]):
            said.append(f"{', '.join(his)} {'is' if len(his) == 1 else 'are'} held under your name, {PERSON}, from "
                        f"before an agent worked under its own: if your agent holds {'it' if len(his) == 1 else 'them'}"
                        f", `reassign` to its name; else {'it is' if len(his) == 1 else 'they are'} yours")
        self._storage.store_setting(MODE_RECORD_READ, "1")
        for line in said[moved:]:
            self.emit_info("migration", line)          # …a migration's line is kept past the log's cap
        return said

    def tally(self, key: str, add: int = 0) -> int:
        """A counter kept with the project (its settings), surviving a restart — `add` bumps it first."""
        n = int(self._storage.get_setting(f"tally:{key}") or 0) + add
        if add:
            self._storage.store_setting(f"tally:{key}", str(n))
        return n

    def under_a_role(self, node) -> bool:
        """Does `node` lie where a role's holding answers how it is worked (`validation.under_a_role`)?"""
        return _under_a_role(self._graph, self._graph.get_task(TaskId(str(node))))

    def scope_at(self, node) -> Optional[dict]:
        """The record of the mode scope `node` lies in, with its `top` and that top's `holder`, Del(top) — or None
        (`validation.scope_at`)."""
        t = self._graph.get_task(TaskId(str(node)))
        at = _scope_at(self._graph, t) if t is not None else None
        return at and {**at[0], "top": str(at[1].id), "holder": str(at[1].assignee)}

    def performs_in_chat(self, name) -> None:
        """Record that `name` performs in a chat here — a move signed under it over MCP (`tools_llm._signed`), taken by
        `act_as` or launched with its token, the executor's own fact:
        each seam the person issues to it is then a top it holds as his solo agent holds his project (`scope_at`). Kept
        once, with its time; never for a name of his, nor for a role of the system's (`take` refuses one)."""
        if not name or str(name) in PERSONS_NAMES or str(name) in _in_chat_names(self._graph):
            return
        self._storage.store_setting(IN_CHAT, json.dumps({**json.loads(self._storage.get_setting(IN_CHAT) or "{}"),
                                                         str(name): {"since": datetime.now().isoformat()}}))
        self.emit_info("mode", f"{name} performs in a chat: each seam the person issues to it is held solo there")

    def would_be_a_top(self, parent_id, held) -> Optional[dict]:
        """The record a node issued under `parent_id` to `held` would be a top under (`validation.would_be_a_top`)."""
        p = self._graph.get_task(TaskId(str(parent_id))) if parent_id else None
        return _would_be_a_top(self._graph, p, held) if p is not None else None

    def goal_top(self, node) -> bool:
        """Is `node` the top of a goal's contract — a root, one not made yet, or a mode scope's top (`validation.goal_top`)?"""
        return _goal_top(self._graph, self._graph.get_task(TaskId(str(node))))

    def settings(self) -> dict:
        """What the project sets for itself (`set_mode`'s settings) as it stands; unset ones are the server's."""
        # …typed as `set_mode` gave them: the page reads a number of seconds, not its text (critic, header.js)
        typed = {"deadline_s": float, "max_iterations": int, "bounds": json.loads}
        return {k: typed.get(k, str)(v) for k in SETTINGS if (v := self._storage.get_setting(k))}

    def system_model(self) -> str:
        """The model the system's own roles run on in this project — its issuer, its plan's author and reviewer: the
        project's choice (`set_mode(system_model=)`), else the server's."""
        return self._storage.get_setting("system_model") or MODEL_DEFAULT

    def planner_model(self) -> str:
        """The model the plan's AUTHOR runs on — its own choice (`set_mode(planner_model=)`), else the system's: a split's
        content is its author's (§4.5), the form the apparatus's, and the two are chosen apart — a plan authored once by a
        stronger model is executed, reviewed and repaired by the system's (the plan as its own artifact)."""
        return self._storage.get_setting("planner_model") or self.system_model()

    def _hand_over(self, into_auto: bool, author, why: Callable[[Task], str]) -> list[str]:
        """THE ONE RULE a goal changes hands by with AUTO — at a switch of mode and on the one-time reading of a stored
        AUTO project (`read_the_old_mode_record`): a root handed over, its Del not his, moves its issuer
        role — into AUTO from the person to the system party, out of it back to him (`why(root)` logged). A root he
        holds himself keeps him its issuer, its own executor (§10.1), and its parts keep him theirs, Del(root) (Inv-7;
        a stand-in from above is excluded, §12.13, and a change of Del is a revision, Inv-1, which neither act is): the
        system makes no move of his, so they are his at his own door (`mode_holder`), said on the feed. Returns the roots
        it moved."""
        (frm, to), moved = (PERSONS_NAMES, AgentId(SYSTEM)) if into_auto else ({SYSTEM}, AgentId(_config_agent_id())), []
        for t in self._graph.all_tasks():
            if (self._graph.get_parent(t.id) is None and str(t.assignee) not in PERSONS_NAMES
                    and str(self._graph.issuer_of(t.id)) in frm):
                self._move_root_issuer(t, to, author, why(t))
                moved.append(str(t.id))
        if into_auto and (his := self._his_live_work()):
            one = len(his) == 1
            self.emit_info("mode", f"{', '.join(his)} {'is' if one else 'are'} yours under auto — you hold or issue "
                                   f"{'it' if one else 'them'}, and the system makes none of your moves: "
                                   f"{'it waits' if one else 'they wait'} on you, your verdict, answer or cancel at "
                                   f"your own door")
        return moved

    def _his_live_work(self) -> list[str]:
        """The live nodes the person holds, or whose parts he issues (Del(parent) his, §10.1)."""
        return [str(t.id) for t in self._graph.active_tasks()
                if str(t.assignee) in PERSONS_NAMES
                or self._graph.get_parent(t.id) is not None and str(self._graph.issuer_of(t.id)) in PERSONS_NAMES]

    def hear(self, root_id, act: str, said: str, **with_it) -> None:
        """`mint` of words said now — the person's only where he signs the call himself: his page, or a connection logged
        in as his name (§10.1: the goal's words are his act). What any other name says, an agent issuing a node included,
        is no word of his. `with_it`: what the act wrote with those words (a checker's appointment); a record that is no
        word of his — the plan agreed at the go — is kept once however often it is made."""
        if act not in PERSONS_ACTS and any({k: h.get(k) for k in ("act", "said", *with_it)} == {
                "act": act, "said": str(said or "").strip(), **with_it} for h in _said_over(self._graph, root_id)):
            return
        if act not in PERSONS_ACTS or signed_by_the_person():
            self.mint(root_id, act, said, **with_it)

    def mint(self, over, act: str, said: str, id: str = "", pending: bool = False, **with_it) -> None:
        """ONE UTTERANCE, recorded over the node `over` where the act that says it takes effect: {id, act, said, at — its place on
        the log —}. An act accepted once is one utterance, however often its door was called; a sentence said again in a
        new act is a new one, whatever its text. An entry of its `id`, or the one still pending of its act, is minted in
        place. `pending`: said, its act not yet in effect (`say_pending`)."""
        if not (said := str(said or "").strip()):
            return
        with self._tech_lock:
            was = _said_over(self._graph, over)
            at = next((i for i, h in enumerate(was) if h["id"] == id or not id and h.get("pending") and h["act"] == act),
                      len(was))
            id = id or (was[at]["id"] if at < len(was) else self._next_id(over, act, was))
            self._storage.store_setting(f"{HEARD_ON}{over}", json.dumps([*was[:at], {
                "act": act, "said": said, **with_it, "id": id, "at": len(self._audit),
                **({"pending": True} if pending else {})}, *was[at + 1:]]))

    def _next_id(self, node, act: str, was: list) -> str:
        """The id the next utterance of `act` over `node` takes, past those of `was`. A standing node's description is its
        first goal, recorded or not."""
        ks = [int(h["id"][len(act):]) for h in was if h["act"] == act and str(h.get("over", node)) == str(node)]
        return f"{act}{1 + max(ks, default=int(act == 'goal'))}"

    def say_pending(self, node, act: str, said: str, id: str = "") -> None:
        """What the person says of an act not yet in effect — the request of a goal not posed, a go's words, the notes of
        the plan it is given on — kept over `node` till it is (`mint_pending`, `_minted`), the last said of each act: a
        request polled three times is one. A draft engine reads it as said (`utterances_of`): the authoring hears it."""
        if signed_by_the_person():
            self.mint(node, act, said, id, pending=True)

    def next_note(self, node) -> str:
        """The id the next note said over `node` takes."""
        return self._next_id(node, "note", _said_over(self._graph, node))

    def mint_pending(self, node) -> None:
        """A go on the standing `node` landed: what was said of it is said."""
        with self._tech_lock:
            was = _said_over(self._graph, node)
            if any(h.get("pending") for h in was):
                self._storage.store_setting(f"{HEARD_ON}{node}", json.dumps([
                    {**{k: v for k, v in h.items() if k != "pending"}, "at": len(self._audit)} if h.get("pending") else h
                    for h in was]))

    def drop_the_gos_words(self, node) -> None:
        """What a go still pending on `node` said — its words and its plan's notes — said by no one: it did not land."""
        with self._tech_lock:
            was = _said_over(self._graph, node)
            if len(kept := [h for h in was if not (h.get("pending") and h["act"] in ("go", "note"))]) < len(was):
                self._storage.store_setting(f"{HEARD_ON}{node}", json.dumps(kept))

    def heard_back(self, root_id) -> None:
        """A go that ended with nothing landed and no authoring kept to land: its pending words let go, and the acceptor it
        recorded where no node stands under it — left on an id no node holds, he would be read as the next root's built
        under it (§10.1). Kept, both land with it."""
        if self.authorings.kept_record(root_id):
            return
        self.drop_the_gos_words(root_id)
        if self._graph.get_task(TaskId(str(root_id))) is None and self._storage.get_setting(
                root_issuer_key(TaskId(str(root_id)))):
            self._storage.store_setting(root_issuer_key(TaskId(str(root_id))), "")

    def utterances_of(self, task) -> Optional[list[dict]]:
        """The goal as the person set it, one utterance each {id, act, said, at}, where he sets it
        (`validation.persons_goal`), else None: the last text of the goal he signed — its description, where none is
        recorded —, then what he said over it (PERSONS_ACTS), then, at a seam he issues, what he said over the nodes
        above, each under its node's id (`root/go1`). An edited goal's old text is not read beside the new one. What is
        still pending is read by a draft engine alone, and two entries of one text by an earlier build once, as it read
        them."""
        if not _persons_goal(self._graph, task):
            return None
        over, t = [], self._graph.get_parent(task.id) if self.issued_by_the_person(task.id) else None
        while t is not None:
            over, t = [*over, t], self._graph.get_parent(t.id)
        mine = _said_over(self._graph, task.id)
        goal = next((h for h in reversed(mine) if h["act"] == "goal"),
                    {"id": "goal1", "act": "goal", "said": task.spec.description})
        said = [goal, *(h for h in mine if h["act"] != "goal"),
                *({**h, "id": f"{n.id}/{h['id']}"} for n in over for h in _said_over(self._graph, n.id)
                  if h["act"] != "goal")]
        drafting, seen = self._graph.setting(DRAFTING), set()
        return [h for h in said if h["act"] in PERSONS_ACTS and (drafting or not h.get("pending"))
                and not ("at" not in h and h["said"] in seen) and not seen.add(h["said"])]

    def utterances_to_be(self, node, goal: str) -> list[dict]:
        """`utterances_of` a goal not posed yet, as its creation will mint them (`posed`)."""
        return [h for h in posed(goal, _said_over(self._graph, node), len(self._audit)) if h["act"] in PERSONS_ACTS]

    def persons_words(self, task) -> Optional[list[str]]:
        """The goal as the person set it, one utterance each, where he sets it (`validation.persons_goal`: a root, a mode
        scope's top he asks on, a seam he issues): its description, then his own words recorded over it (`utterances_of`,
        PERSONS_ACTS) — the request, his words at the go and on revisions (§12.10: a clarification after the go is a
        revision of the criteria, heard). What its Level-2 goal reading checks the criteria against (`critic.runner.
        goal_of`). The plan is the agent's text, agreed but not said. At a seam he issues to another below his root, his
        words over the node he holds and above it too: his stream-level asks. None elsewhere: a child's goal is its
        issuer's words."""
        return None if (us := self.utterances_of(task)) is None else [u["said"] for u in us]

    def set_settings(self, settings: dict, author: AgentId, said: str = "") -> dict:
        """Change what the project sets for itself (`set_mode`'s settings), choosing no holder by it. An empty value
        returns the setting to the server's."""
        for k, v in settings.items():
            self._storage.store_setting(k, str(v))
        rec = {"by": str(author), "at": datetime.now().isoformat(), **({"user_said": said} if said else {}),
               "settings": self.settings()}
        self.emit_info("mode", f"settings {', '.join(f'{k}={v or chr(8709)}' for k, v in settings.items())} by {author}"
                       + (f" — «{said}»" if said else ""))
        return rec

    def tech_report(self, text: str, role: str, actor: str, task_id=None) -> dict:
        """A report about the SYSTEM, not the task — a check contradicting its contract, a tool that cannot run, an answer
        that ignored what was shown. Outside the twelve signals: it moves nothing and no packet reads it back; it lies
        where the system's maker reads it (`tech_reports`)."""
        node = str(task_id) if task_id else None
        with self._tech_lock:
            seen = self._records(TECH_KEY)
            rec = {"id": report_id(len(seen)), "at": datetime.now().isoformat(timespec="seconds"), "node": node,
                   "role": str(role), "actor": str(actor),
                   "log_at": len(self._audit.get_entries(TaskId(node))) if node else 0,   # …its place in the node's log
                   "addressee": report_addressee(self._graph, node, self.workforce.roster()),
                   "text": whole(str(text).strip()[:4000])}
            self._storage.store_setting(TECH_KEY, json.dumps(seen + [rec]))
        self.emit_info("tech_report", f"TECH REPORT from {role} {actor}" + (f" on {task_id}" if task_id else "")
                                      + f": {rec['text'][:300]}")
        return rec

    def round_failed(self, task_id, what: str) -> bool:
        """A round of this node failed in the system: a tech report on it — and is it the same again, one reported, open
        and the node not begun afresh since (`audit.begun_afresh`)? Then, where a machine would re-issue it
        (`a_machine_holds`), the project is stopped for a person: the issuer's decisions on the work are counted by nothing
        (§12.15), the system's own failures are not decisions on it. Where none would, the node is parked for its issuer
        with its report, and nothing else waits."""
        head = "its round failed in the system: "
        was = [r for r in self.tech_reports() if r.get("node") == str(task_id) and r["role"] == "dispatcher"
               and r["text"].startswith(head)]
        again = bool(was) and not begun_afresh(self._audit.get_entries(TaskId(str(task_id))),
                                               was[-1].get("log_at", 0))
        self.tech_report(head + what, "dispatcher", "system", task_id)
        if again and self.a_machine_holds():
            self.stops.pause("system", f"{task_id}: its round failed in the system again ({what[:300]}) — the same would "
                                       f"meet the next one; the tech reports on it say where. `start_project` (or Start on "
                                       f"the page) buys one round more")
        return again

    def issued_by_the_person(self, task_id) -> bool:
        """Is `task_id`'s issuer the person — a root under `solo` or `semi`, the goal's issuer outside the graph (§10.1)?
        Then every issuer move on it is signed by them (§10.2): its verdict, its packet, its answer to a dispute or a
        block, its cancel, its re-issue once ESCALATED — never by the agent that executes it and holds their connection.
        In a project with no mode, every seam he issues to another (`validation.persons_node`)."""
        return _persons_node(self._graph, self._graph.get_task(TaskId(str(task_id))))

    def guards_his_word(self, task_id) -> bool:
        """Is `task_id` where the person's own word is heard beside a move (the door's `_the_persons_move`) and on a
        changed packet (`_the_persons_packet`)? Asked for none: every issuer move is decided by the login alone. Where his word stands (`issued_by_the_person`), or over the system party that issues it for
        him, and the call came through a door — an agent's connection signing as his name is his agent, not him. A call
        no door served (the system's own, in process) carries no
        connection to be his agent's."""
        door = CALLER.get() is not None
        return (door if self._systems_over(task_id) else
                self.issued_by_the_person(task_id) and door)

    def _systems_over(self, task_id) -> bool:
        """Is `task_id`'s issuer the system party — the person over it, whose moves there the system makes for him?"""
        return str(self._graph.issuer_of(TaskId(str(task_id)))) == SYSTEM

    def his_to_make(self, task_id) -> bool:
        """Is an issuer move on `task_id` the person's to make, asked of him — his word stands there (`guards_his_word`)
        and the system does not make it for him, or could not answer what the node waits on (`held_above`)? A delivery
        waiting for its verdict is his where its validation left it undecided (`left_to_him`) or by the words that left it to
        him, his record on it included (`asked_of_him`). The door takes it from him either way."""
        t = self._graph.get_task(TaskId(str(task_id)))
        return self.guards_his_word(task_id) and (not self._systems_over(task_id) or t is not None and (
            t.state in STANDING and self.held_above(task_id)
            or t.state == State.VALIDATING and (self.left_to_him(task_id) or bool(self.asked_of_him(task_id))
                                                or self.stands_on_his_check(t))))

    def stands_on_his_check(self, t: Task) -> bool:
        """Does a PASS on this delivery rest on the person's own check alone (`validation.his_own_check`) — a signature the
        system cannot give for him?"""
        return (observation_blocker(self._graph, t, self._audit) is None
                and observation_blocker(self._graph, t, self._audit, self._graph.issuer_of(t.id)) is not None)

    def left_to_him(self, task_id) -> bool:
        """Is this undecided delivery the person's to answer in the system's place — left to him in words, or by turns of the
        machine's that ran out (`held_above`)? Read off the words alone, a count that ended it showed him PASS or FAIL."""
        return self._systems_over(task_id) and self.undecided_with_its_issuer(task_id) and self.held_above(task_id)

    def persons_answer(self, task_id) -> str:
        """Where `task_id`'s issuer moves are the person's (`issued_by_the_person`), what a step offering one says first:
        told "This is YOURS … REJECT_CHALLENGE", their agent answered the question it had put to them, in their name
        (critic, in-process). With the question itself, where the system left it to them (`asked_of_him`). "" elsewhere."""
        if not self.his_to_make(task_id):
            return ""
        asked = self.asked_of_him(task_id)
        return (f"This is the person's to answer, not yours — the issuer of '{task_id}' is them (§10.1): show them the "
                f"question, and send the move they choose, or they make it on their page"
                + (f". The question: {asked.rstrip('.')}" if asked else ""))

    def persons_verdict(self, task_id, lines: bool = True) -> str:
        """Where signing `task_id` is the person's — a root under `solo` or `semi`, its issuer being them (§10.1) — what
        their agent is told wherever it reads the sign-off owed: show them the validator's verdict on each criterion with
        its notes, ask, and sign what they decide by the criteria. "" elsewhere. One owner: a client read "you sign" on every text but
        the feed, signed the root itself, and was stopped as self-approval (s22). Said where the guard holds for the
        caller reading it (`guards_his_word`)."""
        if not self.his_to_make(task_id):
            return ""
        t = self._graph.get_task(TaskId(str(task_id)))
        rec = self.current_exec_verdict(t.id) or {}
        # …WHOLE, and only the count bounded, said where it bites: cut at 200 characters a line, the person heard "PASS"
        # over the validator's own caveat on what that PASS rests on (two critics over a8c6035 / 0bbc8b3, fresh client K_2)
        rows = [e for e in rec.get("per_criterion") or () if isinstance(e, dict)]
        # …each line on one line and bounded far above any measured (833 chars of 140), its cut said with the read that
        # gives it whole: unbounded, a client's own `| tail` kept the signal line and dropped the reading (critic, 4708aa9)
        def one(text, whole):
            """`text` on one line, past the bound cut and `whole` named as the read that gives it all."""
            text = " | ".join(str(text).splitlines())
            return text if len(text) <= VERDICT_FIELD_CHARS else f"{text[:VERDICT_FIELD_CHARS]}… (cut: {whole} reads it whole)"
        seen = []
        for e in rows:
            name, said = e.get("criterion"), e.get("evidence")
            seen.append(f"{name}: {e.get('verdict')}"
                        + (f" ({one(said, f'`get_verdict(task_id={t.id}, criterion={name})`')})" if said else ""))
        more = lambda n, cap: f"; and {n - cap} more — `get_verdict(task_id={t.id})` reads them all" if n > cap else ""
        if not lines:      # …where the read carries the lines itself (`get_verdict`): the ask alone, not them twice
            seen = []
        by = str(rec.get("validator") or "")
        whose = ("their own" if by in PERSONS_NAMES else
                 f"{by if by and rec.get('by_hand') else self.named_checker(t.id) or 'the validator'}'s")
        return (f"The verdict on '{t.id}' is the person's: show them {whose} verdict on each criterion"
                + (f" — {'; '.join(seen[:12])}{more(len(seen), 12)}" if seen else
                   " (`per_criterion` here)" if not lines else " (the step that asks for it names each)")
                + f" — ask them, and sign what they decide: "
                + (f"`signal(task_id={t.id}, signal=<PASS or FAIL>)`" if self.refusal_for(t.id, Signal.PASS, AgentId(PERSON)) is None else
                   f"`signal(task_id={t.id}, signal=FAIL)`"
                   + (f"; or {self._own_record(t.id, PERSON).say}" if self.refusal_on_his_record(t.id, PERSON) is None else ""))
                + ", or they sign on their page")

    def give_users_plan(self, root_id, closed: bool = True) -> None:
        """Record that the plan just built under `root_id` was the user's, handed in whole — or, not `closed`, its cut
        handed to the system to repair — and where in the log he handed it (a block on his cut is lifted after it)."""
        self._storage.store_setting(USERS_PLAN_KEY, str(root_id) if closed else "")
        self._storage.store_setting(USERS_PLAN_AT_KEY, str(len(self._audit)))

    def tech_reports(self, resolved: bool = False) -> list[dict]:
        """The open tech reports filed in this project, oldest first — with `resolved`, every one: a resolved report stays
        in the log and presses on nobody (`tech_reports`)."""
        out = read_reports(self._records(TECH_KEY), self._graph, self.workforce.roster())
        return out if resolved else [r for r in out if not r.get("resolved_at")]

    def resolve_report(self, report_id, how, by) -> dict | str:
        """Resolve the tech report `report_id`, `how` its reason, signed `by` — its addressee or its author: the report as
        resolved, or why not, with nothing written (`tech_reports.resolution_refusal`)."""
        rid, how, by = str(report_id), str(how or "").strip(), str(by)
        with self._tech_lock:
            log = self.tech_reports(resolved=True)
            i = next((i for i, r in enumerate(log) if r["id"] == rid), None)
            if why := resolution_refusal(None if i is None else log[i], rid, how, by):
                return why
            log[i] = resolved_report(log[i], how, by)
            self._storage.store_setting(TECH_KEY, json.dumps(log))
        self.emit_info("tech_report", f"TECH REPORT {rid} resolved by {by}: {how[:300]}")
        return log[i]

    def witnessed(self, text: str, actor: str, key: str = "") -> dict:
        """A write a console's witness saw in this project's repository while no node of it was taken there: work past
        the system, the project's own record beside the commits no delivery holds — never the system's defect
        (`tech_report`), and it moves nothing (§11.3); `key`, the write's own fingerprint. The last hundred are kept, each
        carrying `n`, how many were ever seen; an open page hears it as the `witnessed` line."""
        with self._tech_lock:
            seen = self._records(WITNESS_KEY)
            rec = {"at": datetime.now().isoformat(timespec="seconds"), "actor": str(actor),
                   "text": str(text).strip()[:4000], "key": str(key), "n": witnessed_count(seen) + 1}
            self._storage.store_setting(WITNESS_KEY, json.dumps((seen + [rec])[-100:]))
        self.emit_info("witnessed", f"WITNESSED write #{rec['n']} past the system by {rec['actor']}")
        return rec

    def witnessed_writes(self) -> list[dict]:
        """The writes past the system the witness recorded in this project, oldest first."""
        return self._records(WITNESS_KEY)

    def _records(self, key: str) -> list[dict]:
        raw = self._storage.get_setting(key)
        return json.loads(raw) if raw else []

    def _appended(self, key: str, rec: dict, kept: Optional[int] = None) -> None:
        with self._tech_lock:
            self._storage.store_setting(key, json.dumps((self._records(key) + [rec])[-(kept or 0):]))

    def get_critique(self, node_id: TaskId) -> Optional[dict]:
        raw = self._storage.get_critique(node_id)
        return json.loads(raw) if raw else None

    def critiques(self, task_id) -> list:
        """[{run, by, role, state, tree, angle, read, findings, model, at, log_at}] the critic's runs over `task_id`,
        oldest first (`critic.critique`)."""
        return self.get_critique(critiques_key(task_id)) or []

    def record_critique(self, task_id, run: dict) -> dict:
        """One run of the critic over `task_id` appended to its record, numbered and placed in the signal log, and
        returned — one append at a time: two runs ending together each read the list and wrote it back with one lost."""
        with self._tech_lock:
            runs = self.critiques(task_id)
            run = {"run": len(runs) + 1, **run, "log_at": len(self._audit)}
            self._storage.store_critique(critiques_key(task_id), json.dumps([*runs, run]))
        return run

    def dispute_review_finding(self, node_id: TaskId, criterion: str, why: str,
                               agent: AgentId, rests_on: Optional[list] = None, kind: Optional[str] = None,
                               decided_by: Optional[list] = None, cites: Optional[str] = None,
                               draft: bool = False) -> dict:
        """Record the issuer's justified refusal of ONE Level-2 finding — the one way to discharge
        it where it stands (fixing the plan discharges none, and needs a fresh review). The checker is an approximation over the faithfulness
        axis (§9.9) and can be wrong; what the system refuses is a SILENT skip, so the dispute is
        written into the review record with its author and time (§19.3: an explicit falsifiable claim
        instead of an unstated one). It stands while the text it is about does — the criterion with its children, the
        conflict's sides, the part, the node's goal (`core.graph.review.carried_disputes`): the next `review_decomposition`
        carries it onto the finding about the same thing, one dispute to one finding, keeps it where none is named (a
        conflict's excepted), and drops it with a change of the text. An answer to an obligation rests on every criterion
        its finding was decided over — a part's, on that part's own —, or on the children `rests_on` narrows it to —
        each by its id or the last segment of it naming one child (`core.graph.review.rests_on`) —, or, decided_by, on
        the criteria it names: what it rests on is recorded, never read out of its words. A `not_demanded` one rests on no child: it carries the text its obligation was read from
        (`review.text_of`) and stands while that text does, going with it rewritten or where his words added since state
        it — listed with why (`core.graph.review._moved`, `answers_lapsed`).

        A review that could not be had names no finding: it is run again, or answered EXPLORE under `NO_VERDICT` by a person,
        never a machine — contact decides, its reason and the review's cause on the record (§9.9). A kept draft's review (`draft`) is answered as one
        of the standing split — by whoever decomposes, or issues the packet, or his person (§9.7, `answers_for`), in any
        mode; on a node several drafts are kept on, the one that names the finding.

        Refused when there is no current review, or when the named criterion is not one the checker
        actually flagged (nothing to dispute).

        It answers the node's own review; `draft`, the review of the act held on it (`Drafts.read`)."""
        with self.drafts.read(node_id, draft):
            return self._disputed(node_id, criterion, why, agent, rests_on, kind, decided_by, cites)

    def _disputed(self, node_id: TaskId, criterion: str, why: str, agent: AgentId, rests_on, kind, decided_by,
                  cites) -> dict:
        """`dispute_review_finding` on the review read here (`Drafts.pick`)."""
        node, kept = self._graph.get_task(node_id), self.drafts.pick(node_id)
        if node is None and not kept:
            raise ValueError(f"unknown task {node_id}")
        if (other := self._named_by_another(node_id, criterion, kept)) is not None:
            with self.drafts.at(other):
                return self._disputed(node_id, criterion, why, agent, rests_on, kind, decided_by, cites)
        if why_not := self.not_his_answer(node_id, criterion, agent, self.whose_finding(node_id, criterion) if kept else node.assignee):
            raise ValueError(why_not)
        # …a kept draft's review is the draft's record, apart from the split's as it stands (`review.draft_record_key`)
        where = TaskId(draft_record_key(kept)) if kept else node_id
        raw = self._storage.get_critique(where)
        rec = json.loads(raw) if raw else None
        # …A VERDICT THAT STANDS, not a record: a round that read nothing carries the goal reading on record
        # with no verdict, and a dispute against it "discharged" a finding no gate held (critic round 11)
        current = bool(rec) and (rec.get("draft_key") == self.draft_key(node_id) if kept else review_current(self._graph, node))
        if not current:
            raise ValueError(
                f"no current Level-2 verdict on {node_id} — run review_decomposition"
                + (f"('{node_id}', draft=true) first, which reads the act held there" if kept else " first")
                + " (a finding can only be disputed against the review that named it)"
                + ("" if self.drafts.ids(node_id) else
                   f"; no act is held on {node_id}, so review_decomposition(task_id={node_id}) reads the split as it stands"))
        if rec.get("semantic_covered") is None and criterion != NO_VERDICT:
            raise ValueError(
                f"no current Level-2 verdict on {node_id}: its review could not be had, so it names no finding — "
                f"run it again, or answer that EXPLORE with your reason — dispute_finding(task_id={node_id}, "
                f"criterion={NO_VERDICT!r}, why=<reason>{', draft=true' if kept else ''}), contact deciding (§9.9)")
        # …by the SAME names the gate holds the node shut on, and the same the delta baseline reads
        # (`core.graph.review.finding_keys`) — three spellings of one name is three chances for a
        # dispute to be refused as "not an open finding" against a finding that is open. Including
        # the sufficiency ones: an obligation of the goal that no criterion decides is disputed
        # exactly like any other — in writing, against the review that named it.
        unheard = rec.get("semantic_covered") is None or rec.get("silent")
        flagged = set(finding_keys(rec, exclude_disputed=False)) | ({NO_VERDICT} if unheard else set())
        if criterion not in flagged:
            # …AND A KEY THAT DIFFERS ONLY IN PUNCTUATION IS THE SAME KEY. A finding's text carries
            # the em-dashes and curly quotes a model writes, and a caller who copies one back through
            # a console with a legacy code page hands over a string that LOOKS identical and is not:
            # the refusal then reads "not an open finding" and lists that same finding as open, which
            # cost a tester twenty minutes and locked them out of the only exit from the plan gate
            # (measured on the human door 2026-08-21). One unambiguous near-match is accepted, and the
            # answer says which key it landed on; anything else refuses as before.
            near = [f for f in flagged if loose_finding_key(f) == loose_finding_key(criterion)]
            if len(near) != 1:
                raise ValueError(
                    f"{criterion!r} is not an open Level-2 finding on {node_id} — open: "
                    f"{', '.join(sorted(flagged)) or '(none)'}"
                    + (". Two of the open findings match it once punctuation is ignored, so name one "
                       "of them exactly." if len(near) > 1 else ""))
            criterion = near[0]
        # …AND ONLY AN OPEN ONE. A dispute of a finding already disputed closes nothing; admitted, it was a
        # move that always "applied" — the machine issuer re-disputed one key without end (critic round 7:
        # a hyphen for an em-dash passed its own near-match, then matched the disputed key exactly here).
        if criterion in (rec.get("disputes") or {}):
            raise ValueError(f"{criterion!r} is already disputed on {node_id} — open: "
                             f"{', '.join(sorted(flagged - set(rec['disputes']))) or '(none)'}")
        # …AN UNDECIDED OBLIGATION IS ANSWERED BY ITS KIND (§9.7; docs/notes/L2_CLOSING_DESIGN.md): "the criteria decide
        # it" is a claim its review's witness checks, never a discharge on its word — 7 of 17 answers of one direction,
        # re-validated, were wrong (2026-12-05) —; "the goal does not demand it" quotes the words that show it, checked
        # where they are text the owner does not write
        pool = self._heard_by_its_witness(node, rec, criterion, kind, decided_by)
        answer = (self._answer_of(node_id, rec, criterion, kind, decided_by, cites, agent, rests_on, pool)
                  if is_undecided(criterion) else {})
        if answer.get("claim"):
            return {**self._claim_kept(node_id, where, rec, criterion, {**answer["claim"], "why": why,
                                                                        "who": str(agent)}, flagged),
                    **({"draft": kept} if kept else {})}
        about = {"explore": True, "cause": rec.get("cause")} if criterion == NO_VERDICT else finding_about(rec, criterion)
        if rests_on is not None:
            if about.get("unit") != "goal" and not str(about.get("unit") or "").startswith("part: "):
                raise ValueError(f"rests_on narrows an answer to an obligation, of {node_id}'s own goal or of a part: "
                                 f"{criterion!r} is none — an answer to it stands while the text it is about does")
            about["rests_on"] = _rests_on(rec.get("read"), rests_on)
        rec.setdefault("disputes", {})[criterion] = {
            "why": why, "by": str(agent), **about, **answer,
            "ts": datetime.now().isoformat(sep=" ", timespec="seconds")}
        self._storage.store_critique(where, json.dumps(rec))
        return {"task_id": str(node_id), "disputed": criterion, **({"draft": kept} if kept else {}),
                "open_findings": sorted(flagged - set(rec["disputes"]))}

    def _heard_by_its_witness(self, node, rec: dict, key: str, kind, decided_by) -> list:
        """The (node, criterion) pool a claim (`kind` decided_by) on the undecided obligation `key` may name; refused, one
        naming a criterion its witness never runs — outside its pool over the split its review read
        (`review.witness_pool`; a record that keeps no read, the split as it stands): kept, it would be answered as heard
        and never be (§12.16 (ii)). The refusal names what it may name, a name two nodes hold qualified by its node
        (`review.pool_labels`)."""
        if kind != "decided_by" or not is_undecided(key):
            return []
        part, pairs = finding_pool(rec, key, review_read(self._graph, node) if node else None)
        pool = sorted(pool_labels(pairs).values())
        if stray := [str(n) for n in decided_by or () if str(n).strip() and not pool_named(pairs, [n])]:
            raise ValueError(f"the witness of {key!r} runs its falsifiers through "
                             + "the criteria of its split, the node's own and its mapped children's"
                             + (f" with {part}'s" if part else "")
                             + f" alone: {', '.join(stray)} is none of them, so a claim naming it is never heard. "
                             + (f"It may name: {', '.join(pool)}" if pool else "It has none: pin one that refuses its "
                                                                              "falsifiers, then run the review again"))
        return pairs

    def _claim_kept(self, node_id, where, rec: dict, key: str, claim: dict, flagged: set) -> dict:
        """A claim that the criteria decide the undecided obligation `key`, kept on the review record at `where` for its
        next round's witness to hear — a discharge of nothing."""
        rec.setdefault("claims", {})[key] = claim
        self._storage.store_critique(where, json.dumps(rec))
        return {"task_id": str(node_id), "claimed": key, "open_findings": sorted(flagged - set(rec.get("disputes") or {})),
                "note": "a claim discharges nothing: the next review_decomposition runs the falsifiers of its clauses "
                        "through the criteria named, and it closes where every one fails"}

    def _answer_of(self, node_id, rec: dict, key: str, kind, decided_by, cites, agent=None, rests_on=None,
                   pool=()) -> dict:
        """An answer to the undecided obligation `key`, by its kind (`review.ANSWER_KINDS`). A MACHINE NEVER DISCHARGES A
        FINDING BY WORDS: it answers only by a claim the witness hears, or by a repair — a sharper pin, a truthful move
        (§12.16 (ii)); every answer in words is the person's. `decided_by` — a claim ({claim}) the next review's witness
        hears; naming only criteria the witness already found to pass its falsifier, the person's judgment held against
        the witness —; `not_demanded` with `cites`, the words that show it, said with where they were found — in text
        its owner does not write (the person's words above, and for a part's obligation the split node's own goal and
        scope), or only in his own (a part goal he rewrote quoting itself) —; `explore`, the person's choice over his
        own goal (§9.9), and his answer that names no kind. Every one is read at the seam above: the issuer's verdict
        step and the validator's packet (`review.owners_answers`). Refused otherwise."""
        person = str(agent) in PERSONS_NAMES
        kind = kind or ("explore" if person else None)
        if kind == "decided_by":
            if rests_on is not None:
                raise ValueError(f"a decided_by answer rests on the criteria it names — they say what decides {key!r} —: "
                                 f"leave rests_on out")
            names = sorted({str(n).strip() for n in decided_by or () if str(n).strip()})
            if not names:
                raise ValueError(f"decided_by names the criteria that decide {key!r}")
            entry = next((g for g in rec.get("undecided_obligations") or () if undecided_key(g) == key), {})
            # …each name read into the claim's `pool`, as what the witness ran is: a sibling's `k2/tests_pass` is not the
            # part's `tests_pass` it found unrefuted
            heard = unrefuted_by(entry)
            ran = set(pool_named(pool, heard))
            if not all((at := set(pool_named(pool, [n]))) and at <= ran for n in names):
                return {"claim": {"by": names, "ts": datetime.now().isoformat(sep=" ", timespec="microseconds")}}
            if not person:
                raise ValueError(f"the witness ran {key!r}'s falsifiers through {', '.join(names)} and none refused "
                                 f"them: a machine does not hold its claim against it — a pin that refuses them, a "
                                 f"repair, is the lift (§12.16 (ii)); `{', '.join(sorted(heard))}` was read"
                                 + "".join(f"; {u}" for u in entry.get("unpinned") or ()))
            return {"kind": "decided_by", "decided_by": names, "against_the_witness": sorted(heard)}
        if kind == "explore":     # …the person's own choice, over his goal, to let contact decide (§9.9) — never a machine's
            if not person:
                raise ValueError(f"EXPLORE over an undecided obligation is the person's choice for his goal (§9.9): "
                                 f"'{agent}' is not he — answer it decided_by or not_demanded")
            return {"kind": "explore"}
        if kind == "not_demanded":
            if not person:      # …a machine never discharges a finding by words: by a claim the witness hears, or a pin
                raise ValueError(f"that {key!r} is not demanded is the person's word, never a machine's: '{agent}' "
                                 f"answers it decided_by — a claim its review's witness hears — or by a pin that "
                                 f"refuses its falsifiers")
            if rests_on is not None:
                raise ValueError(f"rests_on narrows an answer to the children it rests on, and a not_demanded one "
                                 f"rests on no child: it is the person's judgment of the text {key!r} was read from, "
                                 f"and stands while that text does — leave rests_on out")
            quote = " ".join(str(cites or "").split())
            if len(quote) < 8:
                raise ValueError(f"not_demanded quotes, under `cites`, the words that show {key!r} is not demanded")
            others, own = self._texts_under(node_id, rec, key)
            norm = lambda t: " ".join(str(t).split()).lower()
            if any(quote.lower() in norm(t) for t in others):
                return {"kind": "not_demanded", "cites": quote, "quote_in": "above"}
            if any(quote.lower() in norm(t) for t in own):
                return {"kind": "not_demanded", "cites": quote, "quote_in": "own"}
            raise ValueError(f"the words cited are in none of the texts {key!r} stands on — the person's words above, "
                             f"the goal and scope it was read under: quote them exactly")
        raise ValueError(
            f"an undecided obligation ({key!r}) is answered by its kind (§9.7): kind='decided_by' with decided_by=[the "
            f"criteria that decide it] — a claim its review checks by running each clause's falsifier through them —, "
            f"or kind='not_demanded' with cites=<the words that show the goal does not demand it>. The repair — a pin "
            f"that refuses its falsifiers — needs no answer at all: run the review again")

    def _texts_under(self, node_id, rec: dict, key: str) -> tuple[list, list]:
        """The texts the undecided obligation `key` on `node_id`'s review stands on, as (those its owner does not write,
        his own)."""
        node = self._graph.get_task(node_id)
        t = node
        while t is not None and not self.persons_words(t):
            t = self._graph.get_parent(t.id)
        others = list((self.persons_words(t) if t is not None else None) or ([rec.get("goal_text")] if node is None else []))
        part = (finding_about(rec, key).get("unit") or "").partition("part: ")[2]
        if part:
            kids = (rec.get("read") or {}).get("children") or {}
            return ([*others, *([node.spec.description, *node.spec.scope] if node is not None else [])],
                    [(kids.get(part) or {}).get("goal") or ""])
        return others, ([node.spec.description, *node.spec.scope] if node is not None else [])

    def whose_finding(self, node_id, criterion: str) -> str:
        """Whose a finding of the act held on `node_id` is to answer: that act's party's — but of the split a root is posed
        with, its executor's, whose the split is to admit (§9.7, §11.5); the goal's own obligations stay the poser's."""
        kind, args, act, _ = self.draft(node_id)
        own = {undecided_key(g) for g in self.drafts_review(node_id).get("undecided_obligations") or () if not g.get("part")}
        return str(args[2]) if kind == ROOT_DRAFT and act.get("split") and criterion not in own else self.drafts.record(
            node_id)["party"]

    def not_his_answer(self, node_id, criterion: str, agent, party=None) -> Optional[str]:
        """Why `agent` may not answer the finding `criterion`, `party`'s — of the act held on `node_id` where none is named
        (`whose_finding`) —, or None: what refuses his dispute, and what a held step names him no answer by."""
        party = party or self.whose_finding(node_id, criterion)
        if not self.answers_for(party, agent):
            return f"the findings on {node_id} are {party}'s to answer, or his person's (§9.7): '{agent}' is neither" + self.or_taken_back(node_id, agent)
        if criterion == NO_VERDICT and (party_kind(self._graph, str(agent), self.workforce.roster()) == "machine"
                                        or self.workforce.is_system_executor(str(agent))):
            return (f"a review that could not be had is answered EXPLORE by a person, never by a machine (§9.9): "
                    f"'{agent}' is one — it is read again, or its person answers it")
        return None

    def _named_by_another(self, node_id, criterion: str, kept: Optional[str]) -> Optional[str]:
        """Another draft kept on the node whose review names the finding, where the one a call is at does not."""
        names = lambda d: criterion in finding_keys(the_drafts_review(self._storage, d), exclude_disputed=False)
        return None if kept is None or names(kept) or not (
            others := [d for d in self.drafts.ids(node_id) if d != kept and names(d)]) else others[0]


    # === Metrics API ===

    def metrics(self) -> dict[str, float | None]:  # None = ⊥, пустая популяция (§15.4) — рендерится прочерком
        """The five quality metrics of this graph, plus the false-FAIL diagnostic (§15.4).

        A `None` is ⊥ — the population was empty — and never a score of zero: no observation is
        not a bad result, and rendering it as one is the misreading this whole vector invites.
        """
        v = vector(self._graph)
        # false_fail_share: a diagnostic, NOT a Q component (§15.4: false-FAIL is guarantee-safe, outside the
        # scalar by design; the SHARE is the over-strict-validator diagnostic). HIGH = bad.
        return {k: v[k] for k in ("q_T", "q_D", "q_V", "q_Dep", "q_Del", "false_fail_share")}

    # === Events API ===

    def on_transition(self, callback: TransitionCallback) -> None:
        """Subscribe to state changes on this engine's bus."""
        self._events.on_transition(callback)

    def on_error(self, callback: ErrorCallback) -> None:
        """Subscribe to errors raised while a signal was handled."""
        self._events.on_error(callback)

    def on_reject(self, callback: RejectCallback) -> None:
        """Subscribe to signals the FSM REFUSED — the refusals are events, not silence."""
        self._events.on_reject(callback)

    def on_info(self, callback) -> None:
        """Subscribe to the observation stream long verbs write while they run."""
        self._events.on_info(callback)

    def emit_info(self, source: str, message: str) -> None:
        """Broadcast a pipeline-progress line to live observers (UI window via /ws/events) AND persist it
        (SQLite pipeline_log) so the observation history survives refresh/restart. Live token TICKS are
        broadcast-only: they update in place and would be stored-every-2s noise."""
        message = whole(message)
        self._events.emit_info(source, message)
        if not _TICK_RE.search(message):
            try:
                self._storage.log_pipeline(
                    datetime.now().isoformat(sep=" ", timespec="seconds"), source, message)
            except Exception:
                pass  # observation is presentation — never break the pipeline

    def pipeline_log(self, limit: int = PIPELINE_PAGE, about: str = "") -> list[dict]:
        """The persisted observation history, oldest-first: [{ts, source, message}] — only the lines beginning with
        `about` (a node's own: `"<id>: "`), the page counted over them."""
        return self._storage.get_pipeline(limit, about)

    # === What the graph COST (the model calls it took) ===

    def record_llm_usage(self, stage: str, llm_or_calls, node_id: Optional[TaskId] = None) -> int:
        """Drain a provider's per-call records into storage, tagged with the ROLE that spent them.

        The numbers were always there — per call, inside whichever verb happened to run — and were
        summarised into a progress line as text, then dropped. So the system could not answer what a
        graph cost, and anything that needed the answer (an experiment's cost column, a user asking
        why a decomposition was expensive) had to reconstruct it from its own side of the wire,
        which only ever sees the calls it makes itself. Draining is idempotent per call: the records
        are consumed here, so a second call cannot double-count them."""
        # A provider (drained) or a plain list of call records — decompose returns the records
        # rather than the provider that made them, and both are the same fact about spend.
        llm = llm_or_calls if hasattr(llm_or_calls, "calls") else None
        calls = list(llm.calls if llm is not None else (llm_or_calls or ()))
        n = 0
        for c in calls:
            # MARKED, not consumed. Clearing the provider's list made the drain idempotent and took
            # the caller's own view with it: `validate_result` returns those records as `stats`, and
            # a test that reads `llm.calls[-1]` after the verdict found an empty list. The records
            # belong to whoever made the call; this only records that they have been counted.
            if c.get("_usage_recorded"):
                continue
            self._storage.log_usage({
                "ts": (datetime.fromtimestamp(c["at"]) if c.get("at") else datetime.now()).isoformat(sep=" ", timespec="seconds"),
                # THE CALL'S OWN LABEL WINS. `tag_last` exists so a caller can say which stage a
                # particular call belonged to — and the ledger threw every one of them away, writing
                # the argument this method was given instead. Two sides of one accounting said
                # different words for the same spend (`tag_last("validate_result")` against
                # `record_llm_usage("validator", …)`), and a stage nobody passed as the argument —
                # the sufficiency check, sharing the reviewer's client — never appeared at all,
                # which is how it looked like it had not run.
                "stage": c.get("stage") or stage,
                "model": c.get("model") or "", "node_id": str(node_id or ""),
                # NOT REPORTED stays NULL, not 0: a provider that does not say its tokens or its price spent an
                # unknown amount, and a 0 here read as "spent nothing" — a refusal — on the page (author, 2026-10-26:
                # what a provider does not report reads «не сообщено»)
                "input_tokens": c.get("input_tokens"),
                "output_tokens": c.get("output_tokens"),
                "cache_input_tokens": None if c.get("cache_read_input_tokens") is None
                                      and c.get("cache_creation_input_tokens") is None
                                      else (c.get("cache_read_input_tokens") or 0)
                                      + (c.get("cache_creation_input_tokens") or 0),
                "cache_read_tokens": c.get("cache_read_input_tokens"),
                "cache_write_tokens": c.get("cache_creation_input_tokens"),
                "peak_context": c.get("peak_context"), "context_window": c.get("context_window"),
                "turns": c.get("turns"), "ended": c.get("ended"), "resumed": c.get("resumed"), "handover": c.get("handover"), "credential": c.get("credential"),
                "context_budget": c.get("context_budget"),
                "cost_usd": c.get("cost_usd"),
                "duration_ms": c.get("duration_ms") or 0,
            })
            try:
                c["_usage_recorded"] = True
            except Exception as e:
                log.warning(f"usage record could not be marked as counted ({e}) — the next drain may count it again")
            n += 1
            if c.get("output_tokens"):
                self.parking.answered(node_id)
            # …THE ONE PLACE EVERY ROLE'S CALL PASSES: a call the account's limit refused, or one its execution place
            # could not start, stops the project, or holds its node alone (`_lands_on`) — on the provider's own reading of
            # how it ended (`headless._ended`, `PlaceUnavailable`): the engine reads no transport's words
            if c.get("unrecorded"):      # …commands past the system's record: no probe says it is over, a person does
                self.stops.pause(SYSTEM, str(c.get("error")))
            elif c.get("ended") in ("limit", "unavailable", "unauthorized"):
                # …a graph people hold goes on by their own moves, so a stop there froze the people's clocks for one
                # person's AI review (ui's human-door probe, 2026-11-14); the asker has the refusal in the verb's own answer
                if land := self._lands_on(node_id):
                    self.emit_info("account", f"{c.get('stage') or stage}'s call ended {c.get('ended')} — no machine holds "
                                              f"or issues a live node here, so the project goes on: {str(c.get('error'))[:200]}")
                if c["ended"] == "limit":
                    self.stops.stop_for_the_limit(str(c.get("stage") or stage), c.get("limit_resets_at"), land)
                elif c["ended"] == "unavailable":
                    self.stops.stop_for_the_place(str(c.get("place")), str(c.get("error")), land)
                else:
                    self.stops.stop_for_the_account(str(c.get("stage") or stage), str(c.get("error")), c.get("remedy"), land)
        # told to live observers the moment it is booked (not persisted: the ledger itself is the record), so an open
        # page re-reads its spend when there is something new rather than on a clock of its own
        if n:
            self._events.emit_info("usage", f"{n} call(s) booked")
        return n

    def usage_calls(self, limit: int = USAGE_PAGE) -> list:
        """The recorded model calls themselves — stage, model, node, tokens, cost, duration."""
        return self._storage.get_usage(limit)

    def models_run(self, task_id: TaskId, stage: str, since: datetime) -> list:
        """The models `stage`'s sessions on the node ran on since `since`, costliest first (`StoragePort.models_run`)."""
        return self._storage.models_run(str(task_id), stage, since.isoformat(sep=" ", timespec="seconds"))

    def usage_totals(self, limit: int = USAGE_PAGE) -> dict:
        """{calls, tokens…, cost_usd, by_stage} over the recorded model calls of THIS project.

        `cost_usd` sums what the transport REPORTED; a provider that reports none contributes 0 and
        says so through `costed_calls` — a total that silently mixes "free" with "not reported" is
        the ⊥-as-zero error in a money column."""
        rows = self._storage.get_usage(limit)
        tot = {"calls": len(rows), "costed_calls": 0, "input_tokens": 0, "output_tokens": 0,
               "cache_input_tokens": 0, "cost_usd": 0.0, "by_stage": {}}
        for r in rows:
            tot["input_tokens"] += r.get("input_tokens") or 0
            tot["output_tokens"] += r.get("output_tokens") or 0
            tot["cache_input_tokens"] += r.get("cache_input_tokens") or 0
            c = r.get("cost_usd") or 0.0
            tot["cost_usd"] += c
            tot["costed_calls"] += 1 if c else 0
            st = tot["by_stage"].setdefault(r.get("stage") or "?",
                                            {"calls": 0, "cost_usd": 0.0, "output_tokens": 0})
            st["calls"] += 1
            st["cost_usd"] += c
            st["output_tokens"] += r.get("output_tokens") or 0
        tot["cost_usd"] = round(tot["cost_usd"], 4)
        for st in tot["by_stage"].values():
            st["cost_usd"] = round(st["cost_usd"], 4)
        return tot

    # === Execution-validation record (the validate_result verdict; feeds the self-pass gate) ===

    def record_exec_verdict(self, task_id: TaskId, verdict: str, failed_criteria: list,
                            validator_id: str, per_criterion: Optional[list] = None,
                            tools_used: Optional[dict] = None,
                            require_probe: bool = False,
                            generation: Optional[tuple] = None,
                            model: Optional[str] = None,
                            workdir: Optional[str] = None,
                            by_hand: bool = False, inputs_dirs: tuple = (),
                            log_at: Optional[int] = None, tree=..., unchecked: bool = False,
                            parts: Optional[dict] = None) -> dict:
        """Store the independent validator's verdict for the node's CURRENT delivery (stamped with the
        node's GENERATION (iteration, reopens, revisions) — a rework, a reopen OR a revision
        invalidates it: the next
        delivery needs a fresh verdict; the superseded record is replaced, never trusted forward).

        When the report carries per-criterion evidence, the engine RECORDS ONLY A VERDICT: a report
        that leaves a criterion unspoken or contradicts its own evidence is ⊥, not a verdict (§2
        V=⋀cᵢ), and is REFUSED here — at the record, not in a prompt (visibility ≠ enforcement). The
        refusal composes with the self-PASS gate (§10.3): with no recorded PASS, the node cannot
        complete on its executor's own stamp. The evidence is persisted with the verdict — the
        Thm 11 trail must show WHAT was verified, not just the answer (§15.8: the q_V open-event
        carrier).

        RETURNS what was actually recorded — {verdict, failed_criteria} — because it is not always
        what was passed in: an underprobed criterion is demoted here, and a caller that goes on
        holding the claimed verdict signs the claim rather than the record. Measured live: a report
        claiming PASS over two criteria whose behaviours were never observed was stored as FAIL,
        logged as PASS, and signed PASS — the node closed DONE on evidence the engine had already
        refused to let carry a pass. The demotion is only a guarantee if it reaches the signal.

        `tree`: the tree the run read — a run hands in the one its claim named when it began (`ValidationClaim.tree`); a
        hand record, the delivery standing now. At a seam the person issues a run of an earlier round is refused here
        (`StaleRun`): its tree is no longer the one at work, and stored it stood as a check of whatever is.
        `unchecked`: a FAIL the validation's copy or build made, no criterion decided on the tree
        (`validate._unchecked`). `parts`: the parts' procedure the run ran — a run hands in the one its claim named when it
        began (`ValidationClaim.parts`); a hand record, the node's standing now. Every reading of the parts' checks below
        is of that one procedure: read now, an unmap admitted mid-run dropped the part's failing observation and the
        whole recorded a PASS its own run refuted (the 2026-10-04 escape)."""
        # THE WORD IS COERCED TO THE ENUM HERE, or refused — never stored as the text that arrived.
        # Typed `str` and compared with `== Verdict.PASS`, a value in any other casing matched
        # NEITHER branch: every check below fell through as a no-op, the string went in verbatim, and
        # downstream nothing recognised it — the parent's AND never closed, no signal was ever sent,
        # and the node sat in VALIDATING for ever WITH a verdict on its record. The schema declares
        # the enum and the reply parser does not enforce it, so `"pass"` from a model is an ordinary
        # answer. The human door has always coerced (`tools._self_check_verdict`); the record, which
        # is where EVERY door lands, did not.
        verdict, tree = decided_verdict(verdict), self._the_runs_tree(task_id, generation, tree)
        parts = self.parts_procedure(task_id) if parts is None else parts
        task = self._graph.get_task(task_id)
        superseded = self.read_an_earlier(task_id, generation, log_at)     # …its verdict is the earlier delivery's, kept as that
        # A NODE WITH NO CRITERIA HAS NOTHING A VERDICT COULD BE ABOUT, whichever door produced it.
        # V is the conjunction over the node's criteria (§2), and over the empty set that is
        # vacuously TRUE — which is not a verdict. `record_verdict` refused this by name from
        # 2026-09-02; `validate_result` did not, so a stranger on the HTTP door delivered a
        # criteria-less root with "nothing to do here", had the instrument sign a `PASS` with
        # `per_criterion: []`, and reached root DONE/PASS with COMPLETE on every surface (wave 23,
        # 2026-09-03). The rule now lives where every verdict lands, so a second door cannot be
        # written past it — the guard was one door wide, which is the class this product keeps
        # finding in itself.
        if task is not None and criterionless(task.spec.criteria):
            raise ValueError(
                f"not a verdict on {task_id}: it has no criteria, so there is nothing a verdict "
                f"could be ABOUT. V is the conjunction over a node's criteria (§2), and over an "
                f"empty set that is vacuously true — which is not a verdict. Give it criteria "
                f"(`edit_criteria`) and validate those.")
        # …AND A PASS THAT SPEAKS OF NOTHING IS THE SAME ABSENCE, one step along. The guard above
        # catches a node with no criteria; this catches a node whose criteria were simply never
        # addressed. The battery below was gated on `per_criterion is not None`, so a report that
        # observed nothing did not fail the battery — it turned the battery OFF, which is the
        # defensive default disabling its own guard. Reproduced 2026-09-07 through ordinary verbs:
        # a self-named reviewer recorded PASS with `observed={}`, the record went in with
        # `per_criterion: []`, and the node closed DONE/PASS on a record whose own independence line
        # says its weight IS the observation text beside each criterion. A FAIL is left alone: Inv-3
        # asks it for the red set, not for a line per conjunct, and tightening that would refuse
        # honest work.
        if verdict == Verdict.PASS and not per_criterion and task is not None and task.spec.criteria:
            raise ValueError(
                f"not a verdict on {task_id} (⊥, not pass — §2.3): a PASS was recorded that says "
                f"nothing about any of its {len(task.spec.criteria)} criteria. V is the conjunction "
                f"over the contract (§2); a conjunct nobody spoke to is ⊥, and ⊥ does not carry a "
                f"pass. Say what was observed per criterion, or record what actually happened.")
        if per_criterion is not None and task is not None:
            defects = verdict_report_defects([c.name for c in task.spec.criteria], verdict, per_criterion,
                                             list(failed_criteria or ()), require_probe=require_probe)
            if defects:
                raise ValueError(f"not a verdict on {task_id} (⊥, not pass — §2): "
                                 + "; ".join(defects))
            # A criterion whose named behaviours were not all probed is UNDECIDED, not passed: the
            # report stays a verdict (it is well-formed), but an unobserved conjunct cannot carry a
            # pass (§2.3). Demoted here rather than refused above, because refusing stalls the node
            # and ends the run over an incomplete proof, while demoting sends it back for rework
            # naming exactly what was never observed — which is the loop this evidence exists for.
            # …AND A PROBE THAT NAMES A COMMAND IN A RUN WITH NO SHELL IN ITS LEDGER. Same demotion,
            # different question: `underprobed` asks whether enough was probed, this asks whether the
            # probing HAPPENED. The record has promised exactly this since `tools_used` was added
            # ("refuted structurally, without parsing a word of its prose") and nothing did it — one
            # reader in the tree, a test asserting the contradiction is merely STORED. Folded into
            # `gaps` so the disposition below (⊥ belongs to the INSTRUMENT, never to the executor's
            # rework budget) applies unchanged.
            gaps = unaccounted_for(task, per_criterion, by_hand, validator_id,
                                   internal=not self._graph.is_public(task), dirs=inputs_dirs,
                                   parts=parts, departs=bool(by_hand) and checks_it_himself(self._graph, task,
                                                                                             validator_id))
            # …AND A PINNED CHECK THE SYSTEM RAN THAT DID NOT FINISH WITHIN ITS OWN BOUND: it decided nothing in finite time
            # (A1 (i)), so its criterion is ⊥ — no PASS over it, and no FAIL either: an honest slow check is no defect of
            # the work, and the executor has nothing to fix (the withdrawn first form landed it in `failed_criteria`
            # and reworked honest work; read as the validator's word, a looping delivery hid from the system's FAIL)
            for _c in unrun_probes(per_criterion, tools_used):
                gaps.setdefault(_c, []).append(
                    "its probe names a command, and this validation run's tool ledger records no shell "
                    "at all — the command was not run here" + near_pins(_c, per_criterion, task.spec.criteria, parts))
            # …EXCEPT WHERE THE REPORT REFUTED SOMETHING. Under-probing means an unobserved conjunct
            # cannot carry a PASS — that is the whole of §2.3's asymmetry — and it says nothing
            # against a criterion the report FAILED with evidence: a refutation is a decision, and
            # the evidence for "this test does not exist" is an absence, which has no `expect` line
            # to show. Measured on the human door 2026-08-21: a deliberately garbage delivery (two
            # tests, one of them `assert True`, no CLI coverage) was caught exactly right, and the
            # engine threw the FAIL away because the probes behind it had empty `expect` fields. A
            # rule against false PASSES that suppresses a true NEGATIVE is worse than the hole it
            # guards: the bad work went back looking accepted.
            _refuted = {str(e.get("criterion")) for e in per_criterion
                        if spoken_verdict(e.get("verdict")) == "fail" and str(e.get("evidence", "")).strip()}
            gaps = {c: b for c, b in gaps.items() if c not in _refuted}
            if gaps:
                per_criterion = [dict(e, verdict="undecidable",
                                      evidence=f"{e.get('evidence', '')} | NOT OBSERVED: "
                                               f"{'; '.join(gaps[str(e.get('criterion'))])}")
                                 if str(e.get("criterion")) in gaps else e
                                 for e in per_criterion]
                # WHOSE DEFECT IS AN UNOBSERVED CONJUNCT. The behaviours are enumerated and the
                # probes are written by the VALIDATOR, so a criterion it named and did not observe
                # is a hole in ITS report — and charging that to the executor's rework budget is
                # what killed nodes carrying correct work. Measured on three independent runs
                # (2026-08-20): `slugify` finished 14 of 16 criteria `pass`, fully probed, and was
                # retired with two `undecidable` (2 probes for 3 behaviours, 2 for 4); `dedupe`
                # the same. The failed set DRIFTED between rounds — the executor fixed what was
                # named and the next report flagged a different sub-clause it had not gone to
                # check — so the loop cannot converge, and `max_iterations` (3 by default) turns
                # that into a terminal.
                #
                # So the two halves are separated. A criterion the report genuinely REFUTED is a
                # fact about the work: FAIL, rework, exactly as before. A criterion merely
                # UNDER-OBSERVED is ⊥ about the instrument, and it never enters `failed_criteria` —
                # the executor has nothing to fix there. When under-observation is the ONLY reason
                # the node cannot pass, the report is not a verdict at all: it is refused here, the
                # node stays in VALIDATING, and the one ⊥ rule takes over (`validate.after_no_verdict`):
                # one re-ask on this delivery, then the ⊥ recorded for its issuer (§2.3: ⊥ is not pass).
                real = [c for c in (failed_criteria or ()) if c not in gaps]
                if real:
                    verdict, failed_criteria = Verdict.FAIL, sorted(set(real))
                else:
                    raise ValueError(
                        (f"{_spent}. " if (_spent := no_ask_changes(gaps, per_criterion)) else "") +
                        f"not a verdict on {task_id} (⊥, not pass — §2.3): the report leaves criteria "
                        f"undecided — behaviours it never observed, or a word that is not a fail — and refutes "
                        f"nothing, so it decides nothing. "
                        + "; ".join(f"criterion '{c}' — unobserved: {', '.join(b)}"
                                    for c, b in sorted(gaps.items()))
                        + ". Validate again, observing every behaviour each criterion's words state, one "
                          "observation keyed by each: from what the system ran, as the packet shows it, never run "
                          "again; for a behaviour no such run shows, a command of your own and what it printed. A "
                          "criterion nothing you observed decides is "
                          "`undecidable`; one whose words no delivery can decide is `not_decidable`, with what in "
                          "them makes it so; a delivery that does not build or run is a `fail`. "
                          "This is the instrument's gap, not the executor's: do not send the node "
                          "to rework over it. The probes are the INSTRUMENT's to write; the other way "
                          "through is `record_verdict` with what YOU observed."
                        # …AND WHICH OF THE TWO GAPS THIS IS. A probe written, labelled and run, but
                        # expecting NO output, is discarded — rightly, since empty output cannot tell
                        # an absence from a command that never ran — and the message above then reads
                        # "unobserved" to someone who is looking at their probe. That is the whole
                        # distance between "write a probe" and "make this probe print something", and
                        # it cost three paid rounds on honest work before it was said out loud.
                        + (" NOTE — this report DOES carry an observation for some of these, discarded for "
                           "quoting nothing printed: "
                           + "; ".join(f"'{c}': {', '.join(cmds)}"
                                       for c, cmds in sorted(_silent.items()))
                           + ". An absence has to SHOW: count it (`grep -rc … | grep -v ':0' | wc -l`"
                             " printing `0`) or append `; echo exit=$?` and quote the code."
                           if (_silent := probes_that_expected_nothing(per_criterion)) else ""))
        # A FAIL OBSERVED ON THIS DELIVERY STANDS. A divergence an independent observer recorded between the
        # result and a criterion IS that criterion's value, fail, and no later record turns it into a pass
        # (Inv-2, §12.8): what changes it is the issuer's FAIL (the executor re-delivers) or a revision of
        # the criteria (Inv-1, re-consented) — both of which move the generation this compares. The rule
        # read the other way until 2026-09-27 ("a person MAY overrule an instrument … what it must not be is
        # SILENT"), and a self-named reviewer's `record_verdict` PASS then opened the gate over a recorded
        # fail. The dissent is kept on the log as a report; it removes nothing. What binds is an APPOINTED
        # observer's record — the instrument, or the node's issuer — never the executor's own self-report
        # (it would let an executor veto an independent issuer's PASS at a seam) and never a hand record by
        # some other self-named party, which stays a report.
        # …SAVE THE ONE LIFT §12.16 (ii) REQUIRES: at a seam the issuer's own observation stands past it, as a
        # logged disagreement (`displaces_a_refutation`); another instrument run does not.
        if (verdict == Verdict.PASS and task is not None and not superseded
                and not displaces_a_refutation(self._graph, task, validator_id, by_hand)
                and tuple(generation or self._graph.generation_of(task_id)) == generation_of_task(task)
                and (fails := observation_standing(self._graph, task, self._audit,
                                                   (self.delivered(task_id) or (None,))[0])["fails"])):
            self.emit_info("verdict", f"{task_id}: {validator_id} observed a PASS where an appointed observer had "
                                      f"recorded FAIL on {', '.join(fails)} for the same delivery — kept as a "
                                      f"report; the FAIL stands (Inv-2)")
            raise ValueError(
                f"not recorded on {task_id}: an appointed observer recorded this delivery FAIL on "
                f"{', '.join(fails)}, and an observed divergence is that criterion's value (Inv-2, §12.8) — a "
                f"later record does not turn it into a pass. The issuer's moves are FAIL (the executor "
                f"re-delivers) or a revision of the criteria (Inv-1). Your observation is on the log.")
        # THE VERDICT THAT CLOSED THE NODE IS KEPT. A record may legitimately land on a node that has
        # already settled — that is q_V's whole discovery carrier, and how a pass is found to have
        # been wrong — but it OVERWROTE the one that did the closing. Measured on the HTTP door
        # 2026-09-02: a hand-asserted PASS containing false statements closed a node, an instrument
        # reported 46 seconds later, its SIGNAL was refused (the node was terminal) and its record
        # was written anyway, so every surface then said the node had been validated by an instrument
        # and the record that actually closed it was reachable from nowhere. The two surfaces this
        # product offers as its guarantee are "the record" and "in writing"; that was both of them.
        # …the one carrier deciding whether this record takes the verdict's place (`of_record`)
        seat = not superseded and _of_record_by(self._graph, self._audit, task, {
            "validator": validator_id, "by_hand": by_hand, "verdict": verdict, "log_at": log_at})
        if task is not None and task.state in TERMINAL_STATES:
            if not ledger_read(self._storage, task_id, CLOSING) and (prior := self.get_exec_verdict(task_id)):
                ledger_write(self._storage, task_id, CLOSING, prior)
        # …AND THE SAME BEFORE THE CLOSE, WHICH THAT RULE DID NOT COVER. The block above keeps the
        # record a node CLOSED on; a verdict that overwrites a contradicting one while the node is
        # still being validated left no trace at all. Measured on the CLI door (wave 24, 2026-09-04):
        # an instrument validated a node on which nothing had been built and recorded FAIL; a
        # hand-asserted PASS naming a reviewer invented in that same call replaced it; and
        # `get_verdict` then read PASS with `failed_criteria: []`, `gfso status` showed the tick an
        # earned node gets, `next_steps` said COMPLETE and `q_V` was 1.0. The instrument's refutation
        # survived only in the chronological log. `refuted_passes` does not fire here — it is about
        # verdicts landing AFTER a close — so four of five surfaces reported an earned green.
        # A person MAY overrule an instrument: §10.2 keeps the verdict the issuer's act, and §15.7
        # says the engine cannot check a self-named party's independence. What it must not be is
        # SILENT, which is this product's whole position on the degenerate case.
        # …and a record is THE verdict of record only where `of_record` says so: else it stands on the ledger beside it
        elif (seat and (prior := self.get_exec_verdict(task_id)) and prior.get("verdict") != verdict
              and stamped_with(prior, tuple(generation or self._graph.generation_of(task_id)))):
            ledger_write(self._storage, task_id, OVERRULED, prior)
        # …and over a node standing DONE, q_V's discovery event. What a FAIL observed is no ledger of its own: it goes to
        # the executor with the FAIL (Inv-3, `rework_findings`) — that validator's claim on that delivery (§12.8);
        # what must hold across deliveries is a criterion, which its issuer pins by a revision (§12.10)
        self._note_a_later_fail(task, verdict, failed_criteria, validator_id, log_at)
        # …placed where the run READ it: an instrument hands in the position its claim took when it began
        # (`ValidationClaim.log_at`) — a footing that moved while it ran is after its record; a hand record reads now
        store_verdict(self._storage, task_id, task, verdict, failed_criteria, validator_id,
                      generation or self._graph.generation_of(task_id), len(self._audit) if log_at is None else log_at,
                      per_criterion=per_criterion, tools_used=tools_used, model=model,
                      workdir=workdir, by_hand=by_hand, validated=self._validated_versions(task_id),
                      inputs_dirs=inputs_dirs, tree=tree,
                      of_record=seat, unchecked=unchecked,
                      # …which parts this FAIL did not show holding on the delivered result, read now, while this
                      # round's inputs directories still name what the report ran (`_refuted_coverage_refusal`) — and
                      # which a PASS stands over shown failing: the split's denial it carries (§11.2 PASS)
                      parts_not_shown_holding=(denied := parts_not_shown_holding(parts, per_criterion or (),
                                                                                 inputs_dirs, own=task.spec.criteria,
                                                                                 by_hand=bool(by_hand))
                                               if task is not None else {}),
                      # …and what it read of each part's check — a part unmapped while it ran among them, since it ran it
                      parts_read=_parts_read(parts, per_criterion or (), inputs_dirs, own=task.spec.criteria,
                                             by_hand=bool(by_hand))
                      if task is not None else {},
                      parts_run={n: sorted({c.name.split("/", 1)[0] for c in cs}) for n, cs in parts.items()})
        if verdict == Verdict.PASS and denied:
            self.emit_info("verdict", f"{task_id}: {validator_id}'s PASS stands over "
                           + "; ".join(f"{c}: {', '.join(ks)}" for c, ks in denied.items())
                           + f" shown failing on this delivery — the split's denial met at its check, to its "
                             f"decomposer {task.assignee} (§11.2): the part's criterion does not hold on the whole")
        return {"verdict": verdict, "failed_criteria": list(failed_criteria or ()),
                **({"superseded": True} if superseded else {})}

    def _an_earlier_round_of_his(self, task_id: TaskId, generation: Optional[tuple]) -> bool:
        """Is `generation` an earlier round's of a seam the person issues?"""
        return (generation is not None and _persons_seam(self._graph, self._graph.get_task(task_id))
                and tuple(generation) != tuple(self._graph.generation_of(task_id)))

    def read_an_earlier(self, task_id: TaskId, generation: Optional[tuple], log_at: Optional[int]) -> bool:
        """Did a run of `generation`, begun at the log's place `log_at`, read a delivery that stands no more: the node was
        delivered since, or, at a seam the person issues, its round moved? Its verdict is kept as that delivery's and
        takes nothing's place."""
        return self.delivered_since(task_id, log_at) or self._an_earlier_round_of_his(task_id, generation)

    def delivered_since(self, task_id: TaskId, log_at: Optional[int]) -> bool:
        """Was the node delivered again since a run began at the log's place `log_at` (`validation.delivered_since`)?"""
        return _delivered_since(self._audit, self._graph.get_task(task_id), log_at)

    def awaits_its_verdict(self, task_id: TaskId) -> bool:
        """Has the node a delivery a validation would read (`validation.awaits_its_verdict`), or a check of its committed
        tree before it (`validating_before_delivery`)?"""
        return self.validates_before_delivery(task_id) or _awaits_its_verdict(self._audit, self._graph.get_task(task_id))

    def _note_a_later_fail(self, task, verdict, failed_criteria, validator_id, log_at: Optional[int]) -> None:
        """A FAIL OVER A NODE STANDING DONE ON A PASS IS q_V's DISCOVERY EVENT (§15.4: «the fail of a post-hoc run, an
        independent validation over a completed node … which the log carries as the discovery event»), appended beside
        the log and never erased: the verdict store is per generation, and a REOPEN took the refutation out of q_V with
        it (audit K4). Only a run that BEGAN after the close (`log_at`, where it read): one begun while the node was
        validated is a check of that delivery beside the signature, not a post-hoc one."""
        if not (verdict == Verdict.FAIL and task is not None and task.state == State.DONE and settled_positive(task)):
            return
        began = len(self._audit) if log_at is None else log_at
        if began <= self._audit.last_at(task.id, new_state=State.DONE):
            return
        self._appended(f"{LATER_FAIL}{task.id}", {
            "at": datetime.now().isoformat(timespec="seconds"), "by": str(validator_id),
            "failed_criteria": list(failed_criteria or ()), "reopens": task.reopens, "log_at": began})

    def _the_runs_tree(self, task_id: TaskId, generation: Optional[tuple], tree) -> Optional[str]:
        """The tree a record names (`record_exec_verdict`): the run's own (`ValidationClaim.tree`), else the delivery
        standing now — refused with `StaleRun` for a run of an earlier round at a seam the person issues that names no
        tree: one that does is kept as that delivery's (`read_an_earlier`)."""
        if tree is ... and self._an_earlier_round_of_his(task_id, generation):
            raise StaleRun(f"not recorded on {task_id}: this run validated an earlier round of it "
                           f"(generation {tuple(generation)}, now {tuple(self._graph.generation_of(task_id))}), and at a "
                           f"seam the person issued a check stands only for the round it read")
        return (self.delivered(task_id) or (None,))[0] if tree is ... else tree

    def _validated_versions(self, task_id: TaskId) -> dict:
        """{criterion: version} as it stood at the node's last DELIVER — what a verdict validates.

        Not the spec as it stands when the verdict is WRITTEN: a validation runs for minutes, and a
        criterion edited inside that window would be recorded as refuted though nobody validated it."""
        in_force: dict = {}
        validated: dict = {}
        for e in self._audit.get_entries(task_id):
            if e.signal in VERSION_INSTALLING and not e.rejected and e.spec:
                in_force = {c.get("name"): criterion_version(c.get("description"), c.get("check"))
                            for c in logged_criteria(e.spec) if c.get("name")}
            elif e.signal == Signal.DELIVER and not e.rejected:
                validated = dict(in_force)
        return validated

    def overruled_verdict(self, task_id: TaskId) -> Optional[dict]:
        """A verdict on THIS delivery that a later, contradicting one replaced before the close.

        Not the same fact as `closing_verdict`, which is about a record landing after the node had
        already settled. This one is the disagreement inside the validation window: two parties validated
        one delivery and said opposite things, and only the second was left standing."""
        rec = ledger_read(self._storage, task_id, OVERRULED)
        if not rec:
            return None
        # Only while it is still ABOUT the standing delivery: a rework moves the generation and the
        # old disagreement is then history, not a contradiction anyone has to weigh.
        task = self._graph.get_task(task_id)
        return rec if task is not None and _of_this_delivery(self._audit, task, rec) else None

    def one_read(self):
        """A reading of its graph that asks the store's version once (`StoragePort.one_read`)."""
        return self._storage.one_read()

    def closing_verdict(self, task_id: TaskId) -> Optional[dict]:
        """The verdict this node actually CLOSED on, when a later record has landed on top of it.

        None when nothing has overwritten it — then `get_exec_verdict` is the closing one.
        """
        return ledger_read(self._storage, task_id, CLOSING)

    def reviewer_refused(self, task, reviewer) -> Optional[str]:
        """Why `record_reviewer_verdict` refuses `reviewer` on `task` whatever he records, or None — the one rule the
        door applies and every surface offering the move reads (`undecided_moves`)."""
        if is_its_executor(task, reviewer) and self._graph.is_public(task):
            return (f"reviewer {reviewer!r} is the node's own executor and {task.id} is a "
                    f"SEAM (a root, or its Del differs from its parent's) — an independent "
                    f"verdict cannot come from the executor there (verifier ≠ executor, "
                    f"§10.3). Run `validate_result`, or have someone else record it. (On an "
                    f"INTERNAL node — same Del as its parent — your own verdict IS the "
                    f"record the canon asks for, and this verb takes it.)")
        return None

    def record_refusal(self, task: Task, verdict: str, reviewer) -> Optional[str]:
        """Why the hand door takes no `verdict` of `reviewer`'s on `task` now, whatever he observed, or None: the door's own
        refusals, read by it and by what asks it unsent (`refusal_on_his_record`)."""
        # A VERDICT IS ABOUT A DELIVERY THAT IS STILL BEING VALIDATED. On a settled node this recorded
        # happily, answered `recorded: true`, changed nothing, and then told the caller to signal —
        # which the FSM refuses, because a terminal state admits no signal (§12.4). Two false things
        # in one reply, and the second sends the reader after a move that cannot be made. The only
        # route back to validating a settled node is REOPEN, and it has its own gate (§12.14 finality).
        if task.state in TERMINAL_STATES:
            return (
                f"{task.id} is {task.state.name} — a settled node is not being validated, so a verdict "
                f"about it changes nothing and no signal follows it (§12.4 admits none from a "
                f"terminal state). If the result must be re-validated, `reopen` it first — that is the "
                f"one route back, and it refuses a node the graph has already built on.")
        # …AND THE SAME SENTENCE APPLIES BEFORE THE DELIVERY, WHICH IT DID NOT COVER. The rule read
        # "not settled"; what it means is "there is a delivery standing to be validated", and only
        # VALIDATING is that. A node in REWORKING has had its delivery REFUSED and is redoing the
        # work: a verdict recorded there is about nothing — and it is stamped with the generation the
        # rework just moved to, so it reads as CURRENT for the delivery that has not happened yet.
        # A stranger on the CLI door used exactly that: FAIL → REWORKING → record a PASS naming a
        # reviewer invented in the same second → re-DELIVER "same delivery, nothing changed" → the
        # reply announced "an independent verdict for THIS delivery is already on the record", and
        # the executor's own PASS closed the node (wave 23, 2026-09-03; reproduced in four calls).
        # The docs promise the opposite in as many words: "a rework, a reopen or a revision under it
        # makes the record about an earlier delivery". The generation stamp cannot carry that alone —
        # it moves at the rework, so a verdict written AFTER the move looks fresh.
        if task.state != State.VALIDATING:
            return (
                f"{task.id} is {task.state.name} — there is no delivery standing to be validated: a verdict "
                f"belongs to a DELIVERY (§10.2), recorded while the node is VALIDATING — wait for its next DELIVER")
        # THE SEAM IS WHERE INDEPENDENCE IS OWED — §10.3, and only there. On an INTERNAL node
        # (its Del is its parent's) the canon says the executor self-verifies, and its guarantee is
        # carried by the validation of the public result above it. This refused that everywhere, and
        # the two doors then disagreed about one act: `record_verdict` said no while `signal PASS`
        # said yes — correctly, since the FSM applies the gate on public nodes only. Measured
        # 2026-08-21: the door that would have LEFT A RECORD was the one that refused, so a lone
        # person's node reached DONE with no evidence anywhere, and the honest path was the closed
        # one. On a seam this still refuses; on an internal node the self-verdict is recorded, with
        # what was observed, which is exactly what §10.3 asks a self-verifying node to carry.
        if (why := self.reviewer_refused(task, reviewer)) is not None:
            return why
        # …AND A PASS ON A WHOLE WAITS FOR ITS PARTS, as the instrument's door does (`validate_result`): what a
        # whole's check runs includes every DONE part's procedure (`parts_procedure`), so a PASS made while a part is
        # still open demanded nothing of it, and it stood after the part passed (critic r2, 2026-10-04). A FAIL needs
        # no wait — a refutation is a verdict already. Lifted by settling the parts, the issuer's own moves.
        if verdict == Verdict.PASS and whole_waits_for_its_parts(self._graph, task) and (_open := self.joins.open_parts(task.id)):
            return (f"not recording a PASS on {task.id} yet: it aggregates parts that have not passed — "
                    + ", ".join(f"'{c.id}' is {c.state.name}" for c in _open)
                    + ". Its check runs their pinned procedure over this delivery once they have; "
                      "settle them first (`next_steps`), or record a FAIL if this delivery already fails")
        return None

    def record_reviewer_verdict(self, task_id: TaskId, verdict: str, failed_criteria: list,
                                reviewer: str, observed: Optional[dict] = None) -> list[str]:
        """The HUMAN counterpart of validate_result's record: an independent reviewer's verdict on
        the node's CURRENT delivery (feeds the same self-pass gate). The engine REFUSES a reviewer
        who IS the node's executor — recording a verdict on your own work would open the
        verifier≠executor gate from the inside (§16.13 IC; visibility ≠ enforcement: the refusal is
        here, not in a prompt). FAIL requires failed_criteria (Inv-3). Returns the pinned probe ids said both `held`
        and `failing` — read not holding."""
        task = self._graph.get_task(task_id)
        if task is None:
            raise ValueError(f"unknown task {task_id}")
        if verdict not in (Verdict.PASS, Verdict.FAIL):
            raise ValueError(f"verdict must be PASS or FAIL, got {verdict!r}")
        if verdict == Verdict.FAIL and not failed_criteria:
            raise ValueError("FAIL requires failed_criteria (Inv-3: a FAIL is never criteria-less)")
        if (why := self.record_refusal(task, verdict, reviewer)) is not None:
            raise ValueError(why)
        # The human's own words, stored per criterion exactly where a machine verdict stores its
        # probes — so "who accepted this, and on what" is answerable from the record either way.
        # WHICH criterion failed, from the payload that says which. This painted EVERY observed
        # criterion with the OVERALL verdict, so a reviewer who ran two criteria and saw one red and
        # one green could not record what they saw: the verb built `red = {both}`, the invariant
        # compared it with `failed_criteria = {one}` and refused the caller for a shape the VERB had
        # made. Observing only the failing one fails too ("criterion has no verdict" — ⊥ is not
        # pass), so the human path for a partial FAIL was closed in both directions while the
        # machine validator's report had always carried per-criterion verdicts (found 2026-09-05
        # while probing Inv-3). `failed_criteria` is exactly the red set (Inv-3); everything else
        # the reviewer observed passed.
        _red = {str(f) for f in (failed_criteria or ())}
        # …AND WHICH OF THE PINNED PROBES THE PERSON RAN. A reviewer is still not asked to WRITE
        # commands — that rule stands, and the sentence remains the human-sized grade of evidence.
        # What they are asked is which of the procedure the contract ALREADY pins they executed:
        # `observed={'c1': {'note': 'ran it, it printed 42', 'ran': ['c1#2ad15c16']}}`, or the
        # commands themselves. Without that a hand PASS would be the one door where a pinned
        # procedure may be skipped in silence — and the hand door is where the false passes this
        # product keeps finding were measured (2026-08-20, 2026-09-02, wave 23).
        _crit = {c.name: c for c in (task.spec.criteria if task is not None else ())}
        _parts = self.parts_procedure(task_id)      # a part's pinned probe is cited under the criterion it rests on
        _said: dict[tuple, dict[bool, set]] = {}    # one observation (`same_probe`) → {held: the ids it was written under}
        _words = words_named(task.spec.criteria, _parts)   # …a check in words named as the validator's door names it

        def _entry(k, v):
            note = v.get("note", v.get("observed", "")) if isinstance(v, dict) else v
            # …and which of them he ran and saw NOT holding (`failing`, `held: false`) or HOLDING (`held`, `held: true`
            # — the instrument's own field, §12.16): under a FAILED criterion nothing else vouches for a part's probe
            ran, failing, held = (_listed(k, v, key) for key in ("ran", "failing", "held"))
            pinned = {probe_id(c.name, p): p for c in ([_crit[k]] if k in _crit else []) + list(_parts.get(k, ()))
                      for p in (c.check or ())}

            def _cites(pid, p, said) -> bool:
                return any(pid in _words((r,), r) for r in said) if p.in_words else pid in said or any(
                    str(p.command).strip() and str(p.command).strip() in r for r in said)

            def _held(pid, p) -> dict:
                said = {h: _cites(pid, p, s) for h, s in ((True, held), (False, failing))}
                for h in (h for h, yes in said.items() if yes):
                    _said.setdefault(same_probe(p), {True: set(), False: set()})[h].add(pid)
                # failing wins within an entry: a probe said both reads not holding, as the accounting reads it anywhere
                return {"held": False} if said[False] else {"held": True} if said[True] else {}
            named = [dict(p.to_dict(), id=pid, **_held(pid, p))
                     for pid, p in pinned.items() if _cites(pid, p, ran + failing + held)]
            # …AND WHAT THE PERSON SAW THAT DIFFERS FROM WHAT THE CRITERION STATES. Same field the
            # instrument's report carries, and for the same reason: a divergence IS the criterion's
            # value (Inv-2, §12.8), so it must be recordable at the hand door too — otherwise the
            # one door where a waiver is easiest to write is the one where nothing can be refused.
            div = [str(d) for d in ((v.get("divergences") or ()) if isinstance(v, dict) else ())]
            e = {"criterion": k, "verdict": "fail" if k in _red else "pass", "evidence": str(note)}
            # …and what he did not observe: ⊥, as at every door
            e.update((f, x) for f, x in (("divergences", div),
                                         (UNOBSERVED, unobserved_of(v) if isinstance(v, dict) else ())) if x)
            return dict(e, probe=named) if named else e

        self.record_exec_verdict(
            task_id, verdict, list(failed_criteria or ()), str(reviewer),
            per_criterion=[said_left_out(_entry(k, v), _parts) for k, v in (observed or {}).items()] or None,
            by_hand=True)
        # the probes said both holding and not (one observation, `same_probe`): recorded as not holding, named back
        return sorted(set().union(*(s[True] | s[False] for s in _said.values() if s[True] and s[False])))

    def work_stands(self, task_id, upto: Optional[int] = None) -> bool:
        """Was the work this node's criteria validate delivered (`blind.validated`, `_validated`) — before the log's place `upto`,
        where one is named?"""
        return _delivered(self.all_tasks(), self._audit, self._validated(task_id), upto)

    def _validated(self, node_id, parent: Optional[Task] = None, covering=None, replaces=(), dropping=(),
                covers: Optional[dict] = None) -> set:
        """The nodes whose own delivery `node_id`'s criteria validate (`blind.validated`) — as the graph stands, or as an act
        under way leaves it: `parent` (a child not yet created), `covering` (the parent criteria it covers once the act
        stands), `replaces`, `dropping` and the act's `covers`."""
        me, tasks = str(node_id), self.all_tasks()
        if parent is None:
            return _validated_nodes(tasks, me, self._carries, self._beside)
        extra = {*map(str, replaces), *self._took_over(parent, covering, dropping)}
        return _validated_nodes(tasks, me, lambda n: self._carries(n) | extra if str(n) == me else self._carries(n),
                       lambda n: self._beside(n, parent, covering, covers), parent=parent.id)

    def _carries(self, node_id) -> set:
        """The dropped nodes whose work `node_id` carries on, read off the log, never a writer's word: those it was
        admitted to stand in for (`replaces`), and those whose coverage it took over under its parent."""
        t = self._graph.get_task(TaskId(str(node_id)))
        parent = t and t.parent_id and self._graph.get_task(t.parent_id)
        if not parent:                          # …a root stands in for nothing
            return set()
        return (set(self.replaces(t.id)) | self._took_over(parent, self._covering(parent, t.id))) - {str(t.id)}

    @staticmethod
    def _covering(parent: Task, child) -> set:
        """The criteria of `parent` its split maps to `child`."""
        return {m.criterion_name for m in parent.criterion_mappings if str(m.child_id) == str(child)}

    def _beside(self, node_id, parent: Optional[Task] = None, covering=None, covers: Optional[dict] = None) -> set:
        """The siblings that ever covered a parent criterion `node_id` covers — per criterion, as any admission on the log
        recorded it, as the split stands and as an act's `covers` adds, live or not: its check of that criterion validates
        their work as much as its own, and a delivered sibling's work does not stop being validated because its mapping
        moved."""
        if parent is None:
            t = self._graph.get_task(TaskId(str(node_id)))
            parent = t and t.parent_id and self._graph.get_task(t.parent_id)
            if not parent:
                return set()
        mine = set(map(str, covering if covering is not None else self._covering(parent, node_id)))
        pairs = self._ever_covered(parent) | {(c, str(k)) for k, cs in (covers or {}).items() for c in cs}
        return {k for c, k in pairs if c in mine} - {str(node_id)}

    def _ever_covered(self, parent: Task) -> set:
        """(criterion, child) pairs of `parent`'s split as any admission on the log recorded them, or as it stands."""
        return {(str(c), str(k)) for r in json.loads(self._storage.get_critique(admission_key(parent.id)) or "[]")
                for c, k in r.get("mappings", ())} | {(m.criterion_name, str(m.child_id)) for m in parent.criterion_mappings}

    def _took_over(self, parent: Task, criteria, dropping=()) -> set:
        """The children of `parent` dropped — already, or by the act under way (`dropping`) — that covered one of
        `criteria` in its split as any admission on the log recorded it, or as it stands: their coverage taken over, their
        work is carried."""
        if not (criteria := set(map(str, criteria or ()))):
            return set()
        pairs = self._ever_covered(parent)
        gone = {str(d) for d in dropping} | {k for _, k in pairs if (d := self._graph.get_task(TaskId(k))) is not None
                                             and d.state in (State.CANCELLING, State.ABANDONED)}
        return {k for c, k in pairs if c in criteria and k in gone}

    def _unblind(self, at, old: tuple, new: Optional[Spec], writer, by_system: bool,
                 validated: Optional[set] = None) -> Optional[str]:
        """Why `new`, written by `writer` over the criteria `old` while the work `at`'s criteria validate stands, pins an
        expectation his derivations do not show (`blind`) — or None. Read at the act's writing; an act written before
        (`shown`) is read again at its landing only where the work came to stand between the two — validated without it, it
        is never installed unread. The person's own word is not held to it — the goal and what he issues are his (§2.2),
        and the guarantee guards against a party validated by the work, not against him —: his re-pin passes, said on the
        feed as written with the delivery in hand. A spec landed (`LANDING_A_SPEC`) is no one's own word, whatever its
        node's roles and mode: who wrote it is not on the act, and a planner's re-plan passed as the person's (critic); his
        word is his own act on the node. `validated`: the nodes whose delivery its criteria validate once the act stands, where
        the act moves them (`_split_unblind`) — by default as the graph stands (`_validated`)."""
        written, validated = _SHOWN.get(), self._validated(at) if validated is None else validated
        stands = lambda upto=None: _delivered(self.all_tasks(), self._audit, validated, upto)
        if new is None or written is _READ or not repins(old, new) or not stands() or (
                written is not None and stands(written)):
            return None
        if not LANDING_A_SPEC.get() and str(writer) in PERSONS_NAMES and not by_system:
            self.emit_info("revise", f"{at}: a check re-pinned by the person with the delivery in hand — his word, "
                                     f"not held to a derivation")
            return None
        why = unshown(old, new, DERIVE.get())
        return why and ((f"the work {at}'s check validates was delivered after this act was written and before it landed, "
                         f"so it is read now: " if written is not None else "") + why)

    def _split_unblind(self, node: Task, children, covers: dict, act: dict, replaces: dict) -> None:
        """A split's act at its writing, before its bar and any write (`_unblind`), its decomposer the writer: the node's
        own contract (its issuer's), and every child it names, maps or leaves standing, each by the delivered work its
        criteria validate once the act stands (`_validated`): the node's own delivery and its ancestors', a sibling's on a
        parent criterion it covers, what it replaces or takes over. A child it creates owes a derivation for that work
        and for nothing else — a sibling's delivery on another criterion is not its to validate, and its criteria validate its
        own result, written before its work (§12.14). Refused as an admission is, so a planner reads the refusal as its
        problem and lifts it by its own `derivations` (§12.16 (ii)).

        A standing child — named in the act or not — the act makes validate delivered work it did not validate before — by
        `replaces`, by coverage it is given (its spec named again or only `mappings`) or another child is given beside
        it, by a drop whose coverage it takes over — has its standing pins, and those of every part below it, read as
        written now (over no criteria): they were written before that work was theirs to validate, and an unchanged spec
        re-issued, or no re-issue at all, would otherwise move a fitted pin onto it unread."""
        by = the_system_decides()
        specs, drops = {str(c[0]): c[1] for c in children}, {str(d) for d in act.get("drops") or ()}
        after = lambda k: self._validated(k, node, self._covering(node, k) | set(covers.get(k) or ()), replaces.get(k, ()),
                                       drops, covers)
        delivered = lambda ns: {n for n in ns if _delivered(self.all_tasks(), self._audit, (n,))}
        unblind = lambda k, old, new, validated: self._unblind(k, old, new, node.assignee, by, validated)
        whys = [self._unblind(node.id, node.spec.criteria, act.get("contract"), self._graph.issuer_of(node.id), by)]
        standing = [str(t.id) for t in self._graph.subtree_view(node.id) if str(t.parent_id) == str(node.id)]
        for k in dict.fromkeys([*specs, *map(str, covers), *standing]):
            if k in drops:
                continue
            if (was := self._graph.get_task(TaskId(k))) is None:
                whys.append(unblind(k, (), specs.get(k), after(k)))
            elif newly := delivered(after(k) - self._validated(k)):
                whys += [unblind(k, (), specs.get(k) or was.spec, newly)] + [
                    unblind(str(d.id), (), d.spec, newly) for d in self._graph.subtree_view(was.id) if str(d.id) != k]
            else:
                whys.append(unblind(k, was.spec.criteria, specs.get(k), after(k)))
        whys = [w for w in whys if w]
        if whys:
            self.record_refused_move(node.id, Signal.ASSIGN, str(node.assignee), "; ".join(whys))
            raise AdmissionRefused("; ".join(whys), tuple(whys))

    @contextlib.contextmanager
    def shown(self, written: Optional[int] = None):
        """The acts made inside were written before, at the log's place `written` (`_SHOWN`), and read by the rule there: a
        held act landed as it was written, or the split a machine's answers repaired in a draft engine, where each answer
        met the rule (`issuer.machine_answers`). None: read in a draft engine, which lands nothing."""
        token = _SHOWN.set(_READ if written is None else written)
        try:
            yield
        finally:
            _SHOWN.reset(token)

    def record_refused_move(self, task_id: TaskId, signal: Signal, source: str, why: str) -> None:
        """A move refused before it reached the signal — its sender's answer the system's own rule turned back — on the
        log with its reason, as every refusal at the signal already is (Thm 11), so the sender's next turn reads it
        (`issuer.refused_on_this_version`). Unrecorded, an issuer's twelve answers to one dispute each started blind and
        repeated the refused move for 20 min until a wrong one landed (stranger run s16b, 2026-11-16)."""
        t = self._graph.get_task(task_id)
        if t is not None:
            record_refusal(SignalData(signal=signal, task_id=task_id, source=AgentId(source)), t.state, why, self._audit,
                     self._events)

    def record_rejected_report(self, task_id: TaskId, defects: str,
                               per_criterion: Optional[list] = None, settled_held=()) -> None:
        """Keep a report the engine REFUSED to record as a verdict — as evidence, never as one.

        §2.3: ⊥ is not a pass, so a refused report stops the node and the issuer decides. They were
        given nothing to decide WITH: the observations lived in a return value the dispatcher does
        not read and in a text file whose path went past in a log line. This stores what the validator
        managed to observe beside the node, under its own key, so nothing can mistake it for a
        verdict and `get_verdict` can still show it to whoever has to act.

        Counts the refusals on this node, because nothing did: three ⊥ in a row on one node cost four
        paid runs, three minutes and about half a dollar with no surface anywhere saying how many
        attempts is normal (measured on the human door 2026-08-21). The count is what lets the caller
        be told, at the second one, that re-running is no longer the move.

        A report that READ — per criterion, none left undecided by the system's own run of a pin for a cause of the
        system's (`SYSTEM_UNDECIDED`) — also counts as a `reading` of the validation's whole input
        (`validation_input`), and that count outlives the version: a re-issue presenting the same input again meets
        it (`refused_report_for_this_delivery`). One that read nothing — refused before a model ran, unparsed, cut — is
        the instrument's, and stays its generation's alone. `settled_held`: a landing's settled checks its run held
        (`validate._held_before`), which its re-ask on this delivery does not run again."""
        # …STAMPED WITH THE DELIVERY IT IS ABOUT, and counted per delivery. Without the stamp the
        # count is a lifetime total: a node that produced two ⊥, was reworked and re-delivered
        # cleanly still reads "two reports in a row could not decide" — advice about a delivery
        # nobody attempted. It is the same generation rule every other record here carries, and the
        # frontier now reads this one, so a stale count would be advice given to a driver.
        now = self.refused_report_for_this_delivery(task_id) or {}
        gen = generation_of_task(self._graph.get_task(task_id))
        tree = (self.delivered(task_id) or (None,))[0]
        read = (any(isinstance(x, dict) for x in per_criterion or ())
                and not any(isinstance(x, dict) and x.get(SYSTEM_UNDECIDED) for x in per_criterion or ())
                and self.validation_input(task_id))
        reading = now.get("reading")
        if read:
            reading = {"input": read, "n": (int(reading["n"]) if reading and reading["input"] == read else 0) + 1,
                       "defects": defects, "per_criterion": list(per_criterion)}
        # …a re-ask that read nothing leaves the reading before it the delivery's, per criterion
        elif reading and not any(isinstance(x, dict) for x in per_criterion or ()):
            per_criterion = reading["per_criterion"]
        left = left_undecided([x for x in per_criterion or () if isinstance(x, dict)],
                              self._graph.get_task(task_id).spec.criteria)
        ledger_write(self._storage, task_id, REJECTED_REPORT,
                     {"defects": defects,
                         "per_criterion": list(per_criterion or ()),
                         "refusals": int(now.get("refusals", 0)) + 1,
                         **stamp(gen), **({"tree": tree} if tree else {}),
                         **({"reading": reading} if reading else {}),
                         **({"settled_held": sorted(held)} if (held := {*settled_held, *(now.get("settled_held") or ())}) else {}),
                         "left": left, "left_before": self._answered_before(task_id),
                         "log_at": len(self._audit.get_entries()),
                         "ts": datetime.now().isoformat(sep=" ", timespec="seconds")})

    def _answered_before(self, task_id: TaskId) -> list[str]:
        """The criteria validations of this node left undecided and the machine issuer has since answered by a new version, all
        its versions and deliveries together, back to a verdict on that criterion or a person's act on it (`_settled_on`): what
        the next ⊥ is read against (`undecided_again`). The last ⊥'s alone, criteria undecided by turns (ka, kb, ka) were ended by a
        counter; one delivered tree's alone, an executor that touched a file each round kept its question new for ever."""
        rec = self.rejected_report(task_id) or {}
        if "log_at" not in rec:
            return []
        acts, log = self._settled_on(task_id, rec["log_at"]), self._audit.get_entries()
        own = max((i for i in range(rec["log_at"], len(log)) if not log[i].rejected and str(log[i].task_id) == str(task_id)
                   and log[i].signal in VERSION_INSTALLING and self._by_a_machine(log[i])), default=-1)
        return sorted({n for n in rec["left_before"] if n not in acts} | {n for n in rec["left"] if own > acts.get(n, -1)})

    def _settled_on(self, task_id, since: int) -> dict[str, int]:
        """{criterion of this node: where in the log, since it stood at `since`, it was last decided by a verdict or acted on by
        a person}: a version of his that changes it, or his end of a block above whose words name the node and it."""
        log, above, out = self._audit.get_entries(), set(self.above(task_id)), {}
        named = [c.name for c in self._graph.get_task(TaskId(str(task_id))).spec.criteria]
        for i in range(since, len(log)):
            e = log[i]
            if not e.rejected and str(e.task_id) == str(task_id) and e.signal in (Signal.PASS, Signal.FAIL):
                out.update({n: i for n in self._decided_by(e, named)})
            if e.rejected or required_role(e.signal) != Role.ISSUER or self._by_a_machine(e):
                continue
            before = [x for x in log[:i] if str(x.task_id) == str(e.task_id)]
            if str(e.task_id) == str(task_id) and e.signal in VERSION_INSTALLING and e.spec:
                was = next((x.spec for x in reversed(before) if not x.rejected and x.signal in VERSION_INSTALLING and x.spec), "")
                old, new = ({c.get("name"): c for c in logged_criteria(v)} for v in (was, e.spec))
                out.update({n: i for n in named if old.get(n) != new.get(n)})
            elif str(e.task_id) in above and (b := standing_block(before)) is not None and names(b.reason, str(task_id)):
                out.update({n: i for n in named if names(b.reason, n)})
        return out

    def _decided_by(self, verdict, named: list[str]) -> list[str]:
        """Those of `named` a signed verdict decided: all by a PASS, by a FAIL those it cites and those its record passed."""
        if verdict.signal == Signal.PASS:
            return named
        failed, rec = set(verdict.failed_criteria or ()), self.get_exec_verdict(verdict.task_id) or {}
        if set(rec.get("failed_criteria") or ()) == failed:
            failed |= {str(p.get("criterion")) for p in rec.get("per_criterion") or () if spoken_verdict(p.get("verdict")) == "pass"}
        return [n for n in named if n in failed]

    def acted_since_the_report(self, task_id) -> bool:
        """Has a person acted on this node or above since the refused report standing on its delivery?"""
        return self._persons_acts(task_id, (self.refused_report_for_this_delivery(task_id) or {}).get("log_at", 0))

    def _persons_acts(self, task_id, since: int) -> bool:
        """Has a person made an issuer's move on this node or one above it since the log stood at `since`?"""
        about = {str(task_id), *self.above(task_id)}
        return any(not e.rejected and str(e.task_id) in about and required_role(e.signal) == Role.ISSUER
                   and not self._by_a_machine(e) for e in self._audit.get_entries()[since:])

    def _by_a_machine(self, e) -> bool:
        """Was this logged act the system's own, or a role's it drives?"""
        return (e.by_system or e.source is None or str(e.source) == SYSTEM
                or party_kind(self._graph, str(e.source), self._graph.roster) == "machine")

    def validation_input(self, task_id: TaskId) -> Optional[str]:
        """A 16-hex digest over what a validation of this node's delivery decides on: the delivered tree and the build
        its validator runs, the contract (`procedure.decision_digest`: description, criteria words, pinned procedures), its
        issuer's standing FAILs on this version, and the procedures of the parts it runs. Not the DELIVER report's
        wording: a question stands on the criteria and the delivered result (§12.10), and an executor writes its report
        afresh each session — keyed by it, a reworded re-delivery of the same tree bought a paid run every cycle. None
        where the delivery recorded no tree: nothing then identifies what was read. A run asked of an input whose ⊥ is
        recorded is no run (§10.2: the implementation's own check): it decides nothing new."""
        t, got = self._graph.get_task(task_id), self.delivered(task_id)
        if t is None or not got or not got[0]:
            return None
        h = hashlib.sha256(f"{got[0]}\x00{decision_digest(t.spec)}\x00{got[2] or ''}".encode("utf-8"))
        for f in self.issuers_fails(task_id):
            h.update(f"\x01{sorted(map(str, f.get('criteria') or ()))}\x02{f.get('said') or ''}".encode("utf-8"))
        for name, parts in sorted(self.parts_procedure(task_id).items()):
            h.update(f"\x03{name}\x04{procedure_digest(parts)}".encode("utf-8"))
        return h.hexdigest()[:16]

    def pass_blocked_by(self, task_id: TaskId) -> Optional[dict]:
        """Why a PASS on this node would be refused whoever signs it — or None when nothing does.

        The sibling of `execution_blocked_by`, for the other end of a node's life, and it exists for
        the same reason: the rule was asked in two places with two answers. `engine/validation.py`
        refuses PASS on three grounds — the AND over unsettled children (Thm 1, §7.3), the node's
        OWN decomposition failing the Syntactic level (§9.5, so the AND is not a verdict about this
        goal), and the seam's independent verdict (§10.3) — and the affordance surface modelled the
        third, then the first as a hand-copy, and never the second. A node whose children have all
        settled but whose plan has since gone red (a child CANCELled out from under a `covers`
        mapping, `edit_criteria` adding an uncovered criterion) was therefore offered a PASS the
        engine refuses by rule.

        The two rules here are the ones this owner carries. The seam and self-check rules stayed
        with the surface because they were once said to "turn on who is signing" — and as of
        2026-09-08 neither does: both ask whether a verdict for THIS delivery is on the record, and
        the engine refuses them to every signer alike. That sentence was the stale rationale keeping
        two more copies where they are; folding them in is the next step and is not this one. Returns {why, opens_with} in the same shape the plan gate answers in.
        """
        t = self._graph.get_task(task_id)
        if t is None:
            return None
        # the rule `_pass_rules` keeps: these refuse only where the whole's issuer is its Del (§12.16 (ii), §12.8)
        waits = whole_waits_for_its_parts(self._graph, t)
        if waits and (unpassed := [c.id for c in self.joins.open_parts(task_id)]):
            return {"why": (f"it aggregates children that have not passed "
                            f"({', '.join(str(c) for c in unpassed)}), and a parent's verdict is "
                            f"the AND over them (Thm 1, §7.3)"),
                    "opens_with": "drive those children first; `next_steps` names the move on each",
                    "unpassed": [str(c) for c in unpassed]}
        if waits and (holes := _l0_holes(self._graph, t)):
            return {"why": ("its own decomposition does not pass the Syntactic level NOW (§9.5), "
                            "so the AND over its children is not a verdict about THIS goal "
                            "(Thm 1): "
                            + "; ".join(f"{h.check_name}: {h.details}" for h in holes)),
                    "opens_with": (f"repair the plan — map the criterion to a child, add a coverer, "
                                   f"or revise the contract; `list_holes(root_id={task_id})` lists it"),
                    "unpassed": []}
        if (ob := (_split_owed(self._graph, t) if _observation_binds(self._graph, t) else None)
                  or observation_blocker(self._graph, t, self._audit)):
            return {**ob, "unpassed": []}
        return None

    def execution_blocked_by(self, task_id: TaskId) -> Optional[dict]:
        """Why the PLAN gate holds this node's start — or None when it may start.

        §11.5: a decomposition that fails the Syntactic level is not admitted to execution, and this
        engine additionally holds the Pragmatic check to have HAPPENED over this version of the plan
        with its findings dispositioned (declared in `formal/README.md`). The question was asked in
        three places with three answers: the frontier, to decide whether to offer the step; the
        dispatcher, before paying for an executor; and the affordance surface, to decide whether to
        list ACCEPT. One rule, one owner — the three of them cannot disagree about whether a node may
        start.

        It holds whom the gate binds (C9-L2, §12.16 (ii)): the decomposer's own child, whose ACCEPT the machine
        refuses until he lifts it, and a child the dispatcher would start, the system holding its own spawn. Another
        party's child is not held — its ACCEPT is admitted, an EXPLORE (§9.9) — so no surface withholds it.

        Returns {why, opens_with} — the reason in the caller's own terms and the one call that opens
        the gate."""
        # THE PINNED-PROCEDURE RULE IS NOT ASKED HERE ANY MORE. It is an ADMISSION rule now, held at
        # the issuer's ASSIGN (§12.16's conformance clause: a refusal must be liftable by the refused
        # party's own moves, and the executor cannot author the contract he was handed), so no node
        # admitted since carries a criterion without one. Left here it made this surface STRICTER
        # than the machine — the frontier withholding an ACCEPT the FSM takes — which is the same
        # disagreement, mirrored, that `test_the_surface_offers_only_what_the_machine_accepts`
        # exists for. A row written by an older build still shows the A1:procedure hole on its node.
        t = self._graph.get_task(task_id)
        # …BUT NO NODE IS READY OVER NO CRITERIA, a root included: "every criterion has its check" holds of the
        # empty set, and the measured root with `criteria: []` was spawned, delivered, and waited in VALIDATING for a
        # verdict over nothing (§2.2). The admission refuses such a packet now; this holds one that predates it.
        if t is not None and (why := criterionless(t.spec.criteria)):
            return {"parent_id": str(t.parent_id or t.id), "waits_on": f"the contract of '{t.id}'",
                    "why": f"'{t.id}' is not ready to execute: {why}",
                    "opens_with": f"its issuer revises '{t.id}' with criteria (`edit_criteria`); its executor may "
                                  f"CHALLENGE the packet meanwhile"}
        parent = self._graph.get_parent(task_id)
        if parent is None:
            return None                          # a root has no plan above it to admit it
        if not l2_gate_on(self._graph):  # the Syntactic level gates the admission, not this ACCEPT (corner 9)
            return None
        if t is None or (str(t.assignee) != str(parent.assignee)
                         and not self.workforce.is_system_executor(t.assignee)):
            return None
        if admitted_over_its_review(self._graph, t):   # its review gated the admission; nothing is held after it
            return None
        gaps = _l2_undischarged(self._graph, parent)
        if gaps == []:
            return None
        if gaps is None and (holes := _l0_holes(self._graph, parent)):
            # no review runs over a plan with a Level-0 hole, so the repair comes first (critic r14)
            return {"parent_id": str(parent.id),
                    "why": plain("its plan has Level-0 holes since its admission, and no Level-2 review runs until they "
                                 "close: ") + listed("; ".join(f"{h.check_name}: {h.details}" for h in holes), holes,
                                                     "list_holes"),
                    "opens_with": f"repair the split of '{parent.id}' by its re-admission (`decompose`; `list_holes` "
                                  f"names the holes), then review_decomposition(task_id={parent.id})"}
        return {"parent_id": str(parent.id),
                "why": ("no CURRENT Level-2 verdict covers its decomposition" if gaps is None else
                        plain("the Level-2 review left findings open: ")
                        + listed(str(gaps), gaps, f"get_review(task_id={parent.id})")),
                "opens_with": f"review_decomposition(task_id={parent.id})"}

    def is_seam(self, task) -> bool:
        """Is this node a delegation SEAM (§10.3) — a root, or Del(child) ≠ Del(parent)?

        Where independence is owed, and therefore where the verifier ≠ executor gate fires. The
        classification is the graph's (`Graph.is_public`); this is the engine's public way to ask it,
        so the surfaces that must agree with the machine do not each reach for a private attribute."""
        return self._graph.is_public(task)

    def stored_review_findings(self, task_id: TaskId) -> Optional[list[str]]:
        """The findings of the LAST stored Level-2 review, current or not.

        `open_l2_findings` answers about the gate — and returns None the moment an edit stales the
        verdict, which is the very moment a caller re-runs the check. For "what did the previous
        review say", the record is the answer."""
        raw = self._storage.get_critique(task_id)
        if not raw:
            return None
        try:
            rec = json.loads(raw)
        except (ValueError, json.JSONDecodeError):
            return None
        # A ROUND THAT MEASURED NOTHING IS NOT A BASELINE. A review gated out at Level 0 records no
        # findings, and comparing a later round against it reported eight genuinely closed findings as zero
        # closed (measured on the human door 2026-08-22); a round that read neither the plan nor the goal
        # counted a closing review as unproductive (critic round 8) and an unchanged one as progress (round
        # 9). The last MEASURING round's findings ride through it instead (`progress_baseline`).
        return progress_baseline(rec)

    def open_l2_findings(self, task_id: TaskId, draft: bool = False) -> Optional[list[str]]:
        """The Level-2 findings still open on this node's plan — `[]` discharged, `None` no current
        verdict. The EXACT strings `dispute_review_finding` accepts, so the read surface and the
        gate cannot drift apart about what is open (the tool layer used to reach into the graph for
        this itself). The node's own; `draft`, those of the act held on it (`Drafts.read`)."""
        node = self._graph.get_task(task_id)
        with self.drafts.read(task_id, draft):
            if self.drafts.pick(task_id) is not None:
                return open_findings(self.drafts_review(task_id))
        return _l2_undischarged(self._graph, node) if node is not None else None

    def split_holes(self, task_id: TaskId) -> list:
        """The Syntactic holes of this node's own split (§9.5 Level 0) — what the plan gate names first."""
        node = self._graph.get_task(task_id)
        return _l0_holes(self._graph, node) if node is not None else []

    def decomposition_refuted(self, task_id: TaskId) -> Optional[str]:
        """Did contact refute this node's split — a standing FAIL on criteria its untouched children
        cover (the re-delivery gate's own question, asked as a predicate, not as a refused signal)."""
        task = self._graph.get_task(task_id)
        return self.redelivery_refusal(task) if task is not None else None

    def contested_parts(self, task_id: TaskId) -> Optional[str]:
        """Does this node's standing FAIL rest on a settled part whose check it did not show holding on its delivery —
        the split's claim met at contact, its decomposer's to decide (`validation.contested_parts`)."""
        task = self._graph.get_task(task_id)
        return _contested_parts(self._graph, task, self._audit) if task is not None else None

    def rejected_report(self, task_id: TaskId) -> Optional[dict]:
        """The last refused report on this node, or None. Evidence, not a verdict."""
        return ledger_read(self._storage, task_id, REJECTED_REPORT)

    def deliver_result(self, task_id: TaskId) -> Optional[str]:
        """The executor's own DELIVER report — where the work lives and how each criterion is
        claimed met. Stored because the validator reads it, and reachable from no door until now:
        the frontier tells an issuer to check "the deliverable" and nothing returned it."""
        return self._storage.get_deliver_result(task_id)

    def get_exec_verdict(self, task_id: TaskId) -> Optional[dict]:
        return self._graph.exec_verdict_record(task_id)

    #: the three counters that together identify WHICH delivery a record validated (`model.GENERATION`)
    VERDICT_GENERATION = GENERATION

    def in_rework(self, t: Task) -> bool:
        """Is this node's holder working against a FAIL on the packet version that stands?

        Not the same question as "is it in REWORKING": a challenge rejected there, or a block
        resolved, returns it to EXECUTING under the same version with the refusal still standing
        — and a packet or a directive keyed on the state label dropped the failed criteria at
        exactly that moment."""
        return (t.state in (State.EXECUTING, State.REWORKING)
                and failed_on_current_version(self.audit_log(t.id)))

    def current_exec_verdict(self, task_id: TaskId) -> Optional[dict]:
        """The stored verdict IF it validates the delivery that stands now, else None.

        One owner for "is this record current". `get_verdict` needed it to mark a stale record, and
        the frontier needs the same answer to know whether a VALIDATING node still needs validation or
        only a signature — and a frontier that did not ask kept saying "check the deliverable
        against criteria …" to an issuer whose validator had already reported, so the reader paid
        for a second validation or waited for one that had already arrived (measured on the human
        door 2026-08-22)."""
        t = self._graph.get_task(task_id)
        rec = self.get_exec_verdict(task_id)
        if t is None or rec is None:
            return None
        # A FAIL's OWN side effect is not evidence against it: the FAIL sent the node to REWORKING and
        # bumped its iteration, so the verdict CAUSING the current state would otherwise announce
        # itself as validating an earlier one. It stands until a new delivery is made.
        own_bump = (bool(rec.get("failed_criteria")) and self.in_rework(t)
                    and rec.get("iteration", 0) + 1 == t.iteration
                    and rec.get("reopens", 0) == t.reopens and rec.get("revisions", 0) == t.revisions)
        if own_bump:
            return rec
        return rec if _record_stands(self._graph, self._audit, t, rec) else None

    # === Audit API ===

    def audit_log(self, task_id: Optional[TaskId] = None) -> list[AuditEntry]:
        """The append-only signal log — the whole graph's, or one node's. This is the record Thm 11
        and Inv-7 rest on: the node's attributes are a projection of it, never the other way round."""
        return self._audit.get_entries(task_id)

    def block_answers(self, task_id: TaskId) -> list[BlockAnswer]:
        """The answers in words that reached this node while it stood blocked, its own and those above it, nearest
        first (`block_answers_heard`) — the words its work resumes on, and its holder passes on."""
        if not any(e.signal == Signal.BLOCK and not e.rejected for e in self._audit.get_entries(task_id)):
            return []                            # …never blocked, so nothing reached it: the log is not scanned
        chain, t = [str(task_id)], self._graph.get_parent(task_id)
        while t is not None:
            chain.append(str(t.id))
            t = self._graph.get_parent(t.id)
        return block_answers_heard(self._audit.get_entries(), chain)

    def climbs_to(self, task_id) -> Optional[Task]:
        """The node the issuer of `task_id` executes for another, where a question he cannot answer goes as a BLOCK of his
        own: the nearest above he is the executor of and not the issuer of — where he issues to himself there is no one to
        hand it to (§10.3). None: he is the goal's issuer, and nothing stands above."""
        t = self._graph.get_parent(TaskId(str(task_id)))
        while t is not None and (issuer := self._graph.issuer_of(t.id)) is not None and is_its_executor(t, issuer):
            t = self._graph.get_parent(t.id)
        return t

    def carried_to(self, task_id) -> list[str]:
        """The nodes whose question the holder of `task_id` carries up as its BLOCK (`climbs_to`)."""
        return [str(t.id) for t in self.all_tasks() if str(t.id) != str(task_id)
                and (up := self.climbs_to(t.id)) is not None and str(up.id) == str(task_id)]

    def carried_up(self, t: Task) -> bool:
        """Does the standing BLOCK of the node above already carry this one's question — raised after it, its words naming
        it (a machine's say every part that stands, `issuer.block_up`)? A block about something else carries nobody's."""
        up = self.named_above(t)
        return up is not None and self._wait_began(t) < self._wait_began(up)

    def named_above(self, t: Task) -> Optional[Task]:
        """The node `t`'s issuer carries his questions up to (`climbs_to`), where a BLOCK stands whose words name `t` —
        else None. When it was raised is its reader's question."""
        up = self.climbs_to(t.id)
        block = standing_block(self.audit_log(up.id)) if up is not None else None
        return up if block is not None and names(block.reason, str(t.id)) else None

    def owed_above(self, t: Task) -> Optional[Task]:
        """The node above whose standing BLOCK carries the observation this delivery's verdict waits on — or None.

        VALIDATING's owner is the issuer, his moves PASS and FAIL (Inv-8); where a check of the delivery left a clause ⊥
        (§2.3) and nothing but its executor's own PASS stands beside it, and he has since carried the wait up as his own
        BLOCK naming the node (`named_above`, §11.3), a PASS would sign what nobody observed and a FAIL what nobody
        refuted. No state leaves its owner only dishonest moves (§12.9 (3)): his move is the wait, bounded by
        VALIDATING's clock (§12.2), answered by that BLOCK's owner. A FAIL on the record, or another's PASS, decided the
        clause, and it is signed as ever; a BLOCK above that names another node carries nothing of this one. Whenever the
        BLOCK was raised — at work, or on an earlier visit it outlived — it carries this wait while it stands: the node
        above admits no second BLOCK."""
        rec = self.current_exec_verdict(t.id)
        if t.state != State.VALIDATING or self.refused_report_for_this_delivery(t.id) is None or rec is not None and (
                str(rec.get("verdict")) != Verdict.PASS or not is_its_executor(t, rec.get("validator"))):
            return None
        return self.named_above(t)

    def undecided_below(self, task_id) -> list[Task]:
        """The undecided deliveries the standing BLOCK of `task_id` carries up, through the blocks between — [] once a person
        has acted there or above since it was raised. The system's answer to that block changes nothing in the part's contract:
        the most it could do is pass words down, and those would be the same system's that had no answer below; so the
        question goes on up to the person, whose words come down instead."""
        out: list = []
        for t in (self._graph.get_task(TaskId(i)) for i in self.carried_to(task_id)):
            if self.named_above(t) is not None:
                out += [t] if self.undecided_with_its_issuer(t.id) else self.undecided_below(t.id)
        raised = self.log_position(TaskId(str(task_id)), signal=Signal.BLOCK)
        return [] if out and self._persons_acts(task_id, raised + 1) else out

    def asked_above(self, t: Task, memo: Optional[dict] = None) -> list[tuple[Task, str]]:
        """[(node, whose answer it waits on)] for each open question holding this node's BLOCK — or [].

        BLOCKED's owner is the issuer, his moves RESOLVE_BLOCK, re-ASSIGN and CANCEL (Inv-8). Where the BLOCK's sender is
        its own issuer (an internal node, §10.3) and its words name a node (`_cited`) standing CHALLENGED or BLOCKED on
        another party's answer (§11.3), the blocker is that question: a RESOLVE_BLOCK would say gone what is not, and no
        state leaves its owner only untrue moves (§12.9 (3)). His move is the wait. On a seam the issuer answers as ever; a
        question that is his own to answer holds nothing. `memo`, one frontier read's (`Frontier._frontier`), settles each
        node's wait and each party once in it — per call the walks re-read every log on their way, ~N³ a read over N
        BLOCKs naming each other (critic, 12-09); never kept across reads, the log moves."""
        memo = {} if memo is None else memo
        mine = self._graph.issuer_of(t.id)
        return [(u, who) for u in self._waits_on(t, memo) if (who := self._answered_by(u, mine, memo))]

    def _waits_on(self, n: Task, memo: dict) -> list[Task]:
        """The questions `n`'s standing BLOCK by its own executor names (`_cited`) — [] where no such BLOCK stands."""
        if (k := str(n.id)) not in memo:
            b = (standing_block(self.audit_log(n.id))
                 if n.state == State.BLOCKED and is_its_executor(n, self._graph.issuer_of(n.id)) else None)
            memo[k] = self._cited(n, b) if b is not None else []
        return memo[k]

    def _cited(self, t: Task, block) -> list[Task]:
        """The nodes standing CHALLENGED or BLOCKED that `t`'s BLOCK names (`cites`): its ancestors, and any other node
        by its whole id — a direction beside an ancestor holds it as one above does."""
        ups, up = [], self._graph.get_parent(t.id)
        while up is not None:
            ups.append(up)
            up = self._graph.get_parent(up.id)
        on = {str(u.id) for u in ups} | {str(t.id)}
        beside = [n for i in dict.fromkeys(re.findall(r"[\w-]+(?:\.[\w-]+)+", block.reason or ""))
                  if i not in on and (n := self._graph.get_task(TaskId(i))) is not None]
        return [u for u in ups + beside
                if u.state in (State.CHALLENGED, State.BLOCKED) and cites(block.reason, str(u.id))]

    def _answered_by(self, u: Task, mine, memo: dict) -> Optional[str]:
        """Whose answer `u`'s question waits on, where not `mine`: walking through every node BLOCKed by its own executor
        on questions its BLOCK names (whoever's), to the questions that are no such wait — a CHALLENGE, a BLOCK across a
        seam, one naming none —, each its issuer's to answer; the first not `mine`. None where every way ends on `mine`
        or comes back on itself: BLOCKs naming each other wait on no one. One walk, each node read once."""
        if (k := (str(u.id), str(mine))) in memo:
            return memo[k]
        seen, todo, memo[k] = set(), [u], None
        while todo:
            n = todo.pop(0)
            if str(n.id) in seen:
                continue
            seen.add(str(n.id))
            if on := self._waits_on(n, memo):
                todo += on      # …a wait itself: its answer is where its own BLOCK points
            elif str(who := self._graph.issuer_of(n.id)) != str(mine):
                memo[k] = str(who)
                break
        return memo[k]

    def held_above(self, task_id, split: bool = False) -> bool:
        """Does this question about `task_id` (its own split's, or its issuer's) wait on who is above the machine it is
        asked of? He said he cannot answer it, his turns are spent (`spent`), or his standing BLOCK carries it; and no BLOCK
        of his is admitted now. At the goal it is then the person's. A move of the node above, or progress, opens it."""
        t = self._graph.get_task(TaskId(str(task_id)))
        up = t if split else self.climbs_to(task_id) if t is not None else None
        if t is None or up is not None and up.state in CAN_BLOCK:
            return False
        return (self.spent(t.id, split) or bool(self._said_he_cannot(t, up, split))
                or not split and up is not None and self.carried_up(t))

    def _split_of(self, task_id, split: bool) -> tuple[str, bool]:
        """(the node whose split a question about `task_id` is on, whether it is the goal's issuer's: nothing above)."""
        up = self._graph.get_task(TaskId(str(task_id))) if split else self.climbs_to(task_id)
        return (str(up.id), False) if up is not None else (str(root_of(self.all_tasks()).id), True)

    def turn_taken(self, task_id, split: bool, question: str) -> None:
        """A machine's answer was paid for: a line of the log, which `turns` counts."""
        node, goal = self._split_of(task_id, split)
        self.emit_info("issuer", f"{node}: {'the goal: ' if goal else ''}{TURN} at signal {len(self._audit.get_entries())}, "
                                 f"on the {question} of {task_id}")

    def turns(self, task_id, split: bool = False) -> int:
        """How many turns were made, of the last `FREE_ANSWERS`, on the split this question is on since its last progress
        (`turns.progress`), whoever made them."""
        node, goal = self._split_of(task_id, split)
        kids: dict = {}
        for t in self.all_tasks():
            kids.setdefault(str(t.parent_id or ""), []).append(str(t.id))
        inside, ahead = set(), [node]
        while ahead:
            ahead = [k for n in ahead for k in kids.get(n, ())]
            inside.update(ahead)
        # …the free first questions of the parts beside the counted turns
        lines = self.pipeline_log(FREE_ANSWERS + len(inside), f"{node}: {'the goal: ' if goal else ''}{TURN}")
        if not lines:
            return 0
        machine = self._by_a_machine
        log = self._audit.get_entries()
        made = {}
        for i, e in enumerate(log):
            if str(e.task_id) in inside and e.signal == Signal.ASSIGN and not e.rejected and str(e.task_id) not in made:
                made[str(e.task_id)] = i if machine(e) else -1
        return counted(lines, progress(log, node, inside, self.above(node), machine, goal), node, made)

    def spent(self, task_id, split: bool = False) -> bool:
        """Have the turns on the split this question is on run out with no progress?"""
        return self.turns(task_id, split) >= FREE_ANSWERS

    def he_cannot(self, task_id, split: bool, why: str) -> None:
        """The machine asked cannot answer, where it may not say BLOCK: told, and the question waits (`held_above`)."""
        self.emit_info("issuer", f"{self._cannot_line(task_id, split)} at signal {len(self._audit.get_entries())}: {why}")

    @staticmethod
    def _cannot_line(task_id, split: bool) -> str:
        return f"{task_id}: {CANNOT.format('holder' if split else 'issuer')}"

    def _said_he_cannot(self, t: Task, up: Optional[Task], split: bool) -> str:
        """His words that he cannot answer it (`he_cannot`), said in the wait that stands; "" where none are."""
        said = self.pipeline_log(1, self._cannot_line(t.id, split))
        stands = said and at(said[-1]) > max(self._wait_began(t), self._wait_began(up) if up is not None else -1)
        return said[-1]["message"].split(": ", 2)[-1] if stands else ""

    def asked_of_him(self, task_id) -> str:
        """What the machine that could not answer `task_id` left to the person, in its words; "" where it left nothing."""
        t = self._graph.get_task(TaskId(str(task_id)))
        return self._said_he_cannot(t, self.climbs_to(task_id), False) if t is not None else ""

    def _wait_began(self, t: Task) -> int:
        """Where in the log the wait `t` stands in began — the wait that lapsed into its issuer's decision and that
        decision being one, an undecided validation's asked in VALIDATING already."""
        was = self.lapsed_from(t.id)
        return self.log_position(t.id, new_state=was if was in STANDING or self.undecided_at_the_lapse(t.id) else t.state)

    def up_said(self, t: Task) -> str:
        """Where an issuer who cannot answer `t` takes its question, for the step that asks him; "" where nowhere."""
        up = self.climbs_to(t.id)
        return ("" if up is None or up.state not in CAN_BLOCK or self.mode_holder(up.id, "split") is not None else
                f" If you cannot answer it, BLOCK '{up.id}', the node you execute, with its words (`signal(task_id={up.id}, "
                f"signal=BLOCK, reason=<its words>)`): its issuer is asked then.")

    def above(self, task_id) -> list[str]:
        """The nodes over `task_id`, nearest first."""
        out, t = [], self._graph.get_parent(TaskId(str(task_id)))
        while t is not None:
            out, t = [*out, str(t.id)], self._graph.get_parent(t.id)
        return out

    def log_position(self, task_id: TaskId, *, signal: Optional[Signal] = None,
                     new_state: Optional[State] = None) -> int:
        """Where the last accepted entry on this node matching stands in the log, or -1 — for "did this
        happen after that", which the log's order answers and a clock does not (`AuditLog.last_at`)."""
        return self._audit.last_at(task_id, signal=signal, new_state=new_state)

    def authoring_digest(self, task_id: TaskId) -> Optional[str]:
        """The procedure digest of the contract this node was FIRST assigned — the pre-registered
        one. Read off the append-only log (every ASSIGN stores its spec), so nothing is duplicated."""
        for e in self._audit.get_entries(task_id):
            if e.signal != Signal.ASSIGN or e.rejected or not e.spec:
                continue
            try:
                d = json.loads(e.spec)
            except (ValueError, TypeError):
                return None
            first = self._authored_register(task_id)
            return claim_digest(Spec(
                d.get("description", ""),
                tuple(Criteria(c.get("name", ""), c.get("description", ""),
                               check=tuple(Probe.of(p) for p in (c.get("check") or ())))
                      for c in logged_criteria(e.spec)),
                tuple(AcceptedRiskItem(str(n.get("item", "") if isinstance(n, dict) else n))
                      for n in (d.get("accepted_risks") or ())),
                scope=tuple(str(x) for x in (d.get("scope") or ()))),
                first)
        return None

    def _authored_register(self, task_id: TaskId) -> Optional[Register]:
        """The split register as the split was AUTHORED: its first admitted version, whenever the split came — a split
        deferred past consent is authored then (§11.5, "at or after the node's issue"), not narrowed (critic r4 over
        A-F6); None where the split has none of its own (the packet's, as authored, is the baseline)."""
        first = self.register_versions(task_id)[:1]
        return (Register(tuple(AcceptedRiskItem.of(n) for n in first[0]["items"]), tuple(first[0].get("components", ())))
                if first else None)

    def record_replacement(self, task_id: TaskId, dropped: list) -> None:
        """`task_id` was admitted to stand in for the `dropped` nodes (`carried_work`)."""
        self._storage.store_critique(replaces_key(task_id),
                                     json.dumps(sorted({*self.replaces(task_id), *map(str, dropped)})))

    def replaces(self, task_id: TaskId) -> list[str]:
        """The dropped nodes this one stands in for."""
        return json.loads(self._storage.get_critique(replaces_key(task_id)) or "[]")

    def resolved(self, ref) -> str:
        """What `ref` names now: a node dropped and replaced, by whatever act and door, followed along its replacements
        (`replaced_by`) to the end of the chain — the one map of a reference onto a copy. A dropped node nothing replaces
        yet stays itself."""
        t = self._graph.get_task(TaskId(str(ref)))
        while t is not None and t.state in (State.CANCELLING, State.ABANDONED) and (by := self.replaced_by(t.id)):
            t = self._graph.get_task(TaskId(by[0]))
        return str(t.id) if t is not None else str(ref)

    def _read_live(self, spec: Spec, old: Optional[Spec] = None) -> Spec:
        """`spec` with each criterion's producer read as it stands now (`resolved`), where a packet enters by
        `assign_task` (`create_task`) or a revision (`revise`, `edit_criteria`) — `decompose` maps its children through the
        same `resolved` before its admission — so no door lays a reader onto a dropped node its copy stands in for. A NEW reference to a dropped node nothing replaces is refused:
        it would wait on what can no longer deliver; one the version already carried stands as it was."""
        had = {c.depends_on for c in (old.criteria if old else ())}
        crits = []
        for c in spec.criteria:
            if c.depends_on:
                now = self.resolved(c.depends_on)
                p = self._graph.get_task(TaskId(now))
                if p is not None and p.state in (State.CANCELLING, State.ABANDONED) and c.depends_on not in had:
                    raise ValueError(f"'{c.name}' reads '{c.depends_on}', which is dropped ({p.state.value}) and nothing "
                                     f"replaces it: a criterion cannot wait on what can no longer deliver — read the node "
                                     f"that stands in for it, or none")
                if now != str(c.depends_on):
                    c = dataclasses.replace(c, depends_on=TaskId(now))
            crits.append(c)
        return dataclasses.replace(spec, criteria=tuple(crits)) if crits != list(spec.criteria) else spec

    def _settled_revision(self, task_id: TaskId) -> None:
        """What a revision that TOOK settles beyond its own log entry (which settles a recorded dispute by itself,
        `Parking.contested_reason`): the node's declared edges read as its criteria now read — a read moved onto a copy
        with its wait left on the dropped node never starts (critic over e164a12). Only after the ASSIGN: every refusal
        of the revision comes before any write, and the node as it now stands is re-declared unchanged, so nothing is
        issued again (critic over dec95cf)."""
        t = self._graph.get_task(task_id)
        edges = self._graph.declared_edges(task_id) if t is not None else ()
        now = tuple(dataclasses.replace(e, from_id=TaskId(self.resolved(e.from_id))) for e in edges)
        if now != tuple(edges):
            self._redeclare(t, now)

    def _settled_apart(self, task_id: TaskId) -> None:
        """…of a revision whose own outcome is known: what settling it leaves undecided is no part of its answer."""
        try:
            self._settled_revision(task_id)
        except Undecided as u:
            self.emit_info("revise", f"{task_id}'s new version stands; what it settles is not known yet — {u}")

    def replaced_by(self, task_id: TaskId) -> list[str]:
        """The nodes standing in for this one, wherever its issuer re-issued it (`tools._replaced`)."""
        return list(stand_ins_index(self._graph).get(str(task_id), ()))

    def carried_work(self, task_id: TaskId) -> list[Task]:
        """The work a node carries on from what it replaced (§12.16 (ii): work-keeping): each child it stands in for,
        whatever that child carried in turn, and every PASSed node of their subtrees — a dropped child's committed work
        and its DONE parts, which the cancellation of its subtree would otherwise leave behind."""
        out, todo = {}, list(self.replaces(task_id))
        while todo:
            t = self._graph.get_task(TaskId(todo.pop()))
            if t is None or str(t.id) in out:
                continue
            out[str(t.id)] = t
            todo += self.replaces(t.id)
            out.update({str(d.id): d for d in self._graph.provenance_subtree(t.id) if d.state == State.DONE})
        return list(out.values())

    def register_versions(self, task_id: TaskId) -> list[dict]:
        """Every version of the node's split register as admitted — {at, by, log_at, items, components} (Thm 11)."""
        return json.loads(self._storage.get_critique(register_log_key(task_id)) or "[]")

    def _rewritten_after_refutation(self, task_id: TaskId, log, now: dict, crit, version) -> list:
        """Criteria whose version now differs from ANY version of them that was refuted.

        A later re-ASSIGN that copies a criterion unchanged is no rewrite. The refuted versions come
        from every FAIL verdict, which keeps what it validated when it is written (a verdict alone sends
        no signal, and a reviewer's FAIL may carry no probe), and from the FSM FAILs in the log, read
        against the version in force at the last DELIVER — the log is the order (Inv-7), a clock may tie.
        """
        refuted = refuted_versions(self._storage, task_id)
        in_force: dict = {}
        validated: dict = {}
        for e in log:
            if e.signal in VERSION_INSTALLING and not e.rejected and e.spec:
                in_force = crit(e.spec)
            elif e.signal == Signal.DELIVER and not e.rejected:
                validated = dict(in_force)
            elif e.signal == Signal.FAIL and not e.rejected:
                for c in e.failed_criteria or ():
                    if c in validated:
                        refuted.setdefault(c, []).append(version(validated[c]))
        return sorted(n for n, vs in refuted.items()
                      if n in now and any(v != version(now[n]) for v in vs))

    def first_contract(self, task_id: TaskId) -> Optional[dict]:
        """The contract the node was issued with at its first ASSIGN — its description and its criteria's texts — read
        off the log, where that version stays (Inv-1, Inv-7): what it promised before anyone worked on it, beside what it
        promises now, so the drift of its own statement reads as text. None where no ASSIGN logged one."""
        first = next((e for e in self._audit.get_entries(task_id)
                      if e.signal == Signal.ASSIGN and not e.rejected and e.spec), None)
        return first and {"description": json.loads(first.spec).get("description", ""),
                          "criteria": [{k: c[k] for k in ("name", "description", "asked") if c.get(k) is not None}
                                       for c in logged_criteria(first.spec)]}

    def claim_drift(self, task_id: TaskId) -> dict:
        """How this node's CLAIM moved between the contract it was authored with and the one it
        closed on — criterion by criterion, with the engine's own revision reasons beside it.

        The author's rule, and the reason this is a RECORD and not a prohibition: an agent may
        sharpen a criterion, add a node, write down what it found — it must never leave the plan
        worse ("weakly better"). Locking the contract would make the run artificial, because a
        criterion CAN turn out to be a false mock and only contact reveals it. So nothing here
        refuses anything; it makes the movement readable, which is what turns "the claim narrowed
        before the work" from an anecdote into a measurement. Measured on `c_compiler`
        (2026-09-19/20): of a 0.184 gap between a bare agent and the graph, ≈0.074 was scope the
        executor-as-issuer had cut BEFORE coding — visible only because someone read the register
        by hand at call #14.

        Reads the append-only log (Inv-1/Inv-7: every re-ASSIGN appends the version it installed),
        so it needs no second copy of the contract and cannot fall out of step with one.
        """
        _log = self._audit.get_entries(task_id)
        entries = [e for e in _log if e.signal in VERSION_INSTALLING and not e.rejected and e.spec]
        if not entries:
            return {"task_id": str(task_id), "versions": 0,
                    "note": "no ASSIGN with a recorded contract — nothing to compare"}

        def _crit(raw: str) -> dict:
            return {c.get("name"): c for c in logged_criteria(raw) if c.get("name")}

        def _reg(raw: str) -> tuple[set, set]:
            """(accepted risks, scope) as a version declared them."""
            try:
                d = json.loads(raw)
            except (ValueError, TypeError):
                return set(), set()
            risks = {str(n.get("item", "") if isinstance(n, dict) else n).strip()
                     for n in (d.get("accepted_risks") or ())}
            return {r for r in risks if r}, {str(x).strip() for x in (d.get("scope") or ()) if str(x).strip()}

        def _challenged_for(e) -> str:
            """An accepted challenge's revision is moved by the challenge it answers — its reason is that one."""
            if e.signal != Signal.ACCEPT_CHALLENGE:
                return ""
            before = [x for x in _log if x.signal == Signal.CHALLENGE and not x.rejected and x.timestamp <= e.timestamp]
            return f"accepted challenge: {before[-1].reason}" if before and before[-1].reason else "accepted challenge"

        first, last = _crit(entries[0].spec), _crit(entries[-1].spec)
        task = self._graph.get_task(task_id)
        now = {c.name: {"description": c.description,
                        "check": [p.to_dict() for p in (c.check or ())]}
               for c in (task.spec.criteria if task is not None else ())} or last
        added = sorted(set(now) - set(first))
        dropped = sorted(set(first) - set(now))
        reworded = sorted(n for n in set(first) & set(now)
                          if (first[n].get("description") or "") != (now[n].get("description") or ""))
        def _version(c: Optional[dict]):
            return None if c is None else criterion_version(c.get("description"), c.get("check"))

        reprobed = sorted(n for n in set(first) & set(now)
                          if _version(first[n])[1] != _version(now[n])[1])
        # THE REGISTER IS HALF THE CLAIM, and it was missing from this report. A plan narrows as
        # readily by excluding as by dropping a criterion — more readily, because an exclusion
        # looks like diligence. Measured on `c_compiler` (2026-09-20/21): the criteria and their
        # procedures never moved, so every surface said the claim stood, while the register grew
        # from four entries to ten AFTER the work began — six of the divergences an independent
        # corpus later found were contract requirements filed there as missing.
        # The author's rule is "weakly better": an agent may sharpen and record, never leave the
        # plan worse — and the answer to a narrowing is a RECORD, so the record has to contain it.
        # both carriers at both ends — the packet's pre-fill (its issuer's) and the split's register (its decomposer's,
        # as first admitted): one read at authoring and the other now reported an untouched pre-fill as dropped
        _risks0, _scope0 = _reg(entries[0].spec)
        _risks0 |= {n.item for n in (self._authored_register(task_id) or Register()).items}
        _risksN, _scopeN = ((({n.item for n in task.spec.accepted_risks + register_of(task).items}, set(task.spec.scope))
                             if task is not None else _reg(entries[-1].spec)))
        # …AND A CRITERION REWRITTEN AFTER IT WAS REFUTED. Whether new wording is sharper or
        # looser is not decidable from structure, so it cannot be reported as "not narrowed".
        # Measured on `json_parser` (2026-09-21): a validator FAILed `error_contract_consistency`,
        # the issuer rewrote it as a spec defect from "ValueError" to "TypeError or ValueError",
        # and this report said `narrowed: false`. Such a criterion makes the answer ⊥, not a green.
        _moved_after = self._rewritten_after_refutation(task_id, _log, now, _crit, _version)
        _structural = bool((_risksN - _risks0) or (_scopeN - _scope0) or (set(first) - set(now)))
        _lift = self.checks_no_longer_run(task_id)
        return {
            "task_id": str(task_id),
            "versions": len(entries),
            # narrowing: what the plan stopped promising after it was authored
            "risks_added": sorted(_risksN - _risks0),
            "scope_added": sorted(_scopeN - _scope0),
            "reworded_after_refutation": _moved_after,
            # …at any depth: a check lifted below this node is one its PASS, and every PASS above it, no longer runs
            "checks_no_longer_run": _lift,
            "narrowed": True if _structural else (None if _moved_after or _lift else False),
            "risks_dropped": sorted(_risks0 - _risksN),
            "authored": {"at": entries[0].timestamp.isoformat(sep=" ", timespec="seconds"),
                         "criteria": sorted(first)},
            "now": {"criteria": sorted(now)},
            "added": added, "dropped": dropped,
            "reworded": reworded, "procedure_changed": reprobed,
            # The engine's own words for each move, in order — a revision that names no reason is
            # itself the finding (§15.4 splits spec_defect from scope_expansion for exactly this).
            "revisions": [{"at": e.timestamp.isoformat(sep=" ", timespec="seconds"),
                           "by": str(e.source or ""), "reason": e.reason or _challenged_for(e) or "(none recorded)"}
                          for e in entries[1:]],
            "accepted_risks_now": [n.item for n in (register_of(task).items if task else ())],
            "scope_now": list(task.spec.scope) if task is not None else [],
        }

    # === Decomposition API ===

    def decompose_task(
        self,
        parent_id: TaskId,
        children: list[tuple],
        criterion_mappings: list[CriterionMapping] | None = None,
        max_iterations: int | None = None,
        register: Optional[Register] = None,
        drops: tuple = (),
        contract: Optional[Spec] = None,
        deps: Optional[dict] = None,
        covers_risks: Optional[dict] = None,
        replaces: Optional[dict] = None,
        unmap: tuple = (),
        retire: tuple = (),
        whole: Optional[bool] = None,
    ) -> list[Task]:
        """A split's admission (§11.5) — `admission.admit`, the one act every door performs. Each child is
        (task_id, spec, assignee[, deadline]); `criterion_mappings` given = the node's FULL coverage, None adds to
        it, `whole=False` adds them; `unmap` — (criterion, child) pairs it takes out; `retire` — (criterion, child,
        check, reason): one check of a settled child it stops re-running, the pair kept (`admission.settled_retired`);
        `drops` — live children this re-admission leaves out; `contract` — the node's own contract re-authored
        with its split by its issuer, revised only once the act is admitted; `deps` — child → the declared Dep
        edges into it (`DepEdge`s), whole: the split's declared E_Dep (§15.1); `covers_risks` — child → the components of
        its register it is the risk node for (§9.4), that child's whole set; a child not named keeps its own; `replaces` —
        child → the dropped nodes whose work it carries on, which its pins are read against (`_split_unblind`)."""
        covers = {}
        for m in (criterion_mappings or []):
            covers.setdefault(str(m.child_id), []).append(m.criterion_name)
        self._admit(parent_id, children, covers, replace=criterion_mappings is not None if whole is None else whole,
                    unmap=tuple(unmap), retire=tuple(retire), register=register,
                    drops=drops, contract=contract, max_iterations=max_iterations, deps=deps,
                    risks=covers_risks, replaces=replaces or {})
        return [self._graph.get_task(TaskId(str(c[0]))) for c in children]

    def _admit(self, parent_id, children, covers, **act):
        """The engine's hands for the act: its signals, its issuer's revision, its R′ gate, its log — one admission at a
        time, none while an authoring lands (`one_act`)."""
        node, replaces = self._graph.get_task(TaskId(str(parent_id))), act.pop("replaces", {})
        with self._splits:
            args, act, _ = self._over_the_held(node, (parent_id, list(children), dict(covers or {})), act)
            if node is not None:                # …read under the lock the split is installed in, as it will stand
                self._split_unblind(node, args[1], args[2], act, replaces)
            check, over = act.pop("check", self._validate), act.pop("over", None)
            # …an act not known whole keeps its draft and its review: made again, it finishes what is missing
            with _admitting(), self._landing():
                return _admit(self._graph, self._storage, lambda: len(self._audit), *args, send=self._landed,
                              reopen_refusal=self.reopen_refusal, check=check,
                              bar=self._bar(node, args, {**act, "over": over, **({} if check else {"check": False})})
                              if node else None,
                              revise=lambda c: self._revise(node.id, c, self._graph.issuer_of(node.id)), **act)

    def _over_the_held(self, node: Optional[Task], args: tuple, act: dict) -> tuple[tuple, dict, bool]:
        """(args, act, whether the held one adds to what the act alone leaves) of a split act as the admission it makes:
        a function on the split as it will stand — the one its decomposer holds at the bar, else the one that stands
        (`admission.made_over`) —, written as the admission that makes the value it leaves (`as_act`), each child's
        contract as it stood when an act first named it kept (`over`) until an act states that contract anew. Called
        under `_splits`: read, compose and keep are one section."""
        if node is None:
            return args, {k: v for k, v in act.items() if k != "unmap"}, False
        pinned = self.drafts.pinned(node.id, SPLIT_DRAFT)
        # …the plan of a node not split yet states the whole split (`build_graph_live`): composed with one held there, it
        # left that one's parts, and what it set; a refine changes the split, and composes as any act
        whole = LANDING_A_SPEC.get() and not self._graph.get_active_children(node.id)
        held = None if pinned or whole else self._held(node.id, self._drafts_id(node))
        was = self._split_value(node, held)
        value = made_over(self._graph, was, args, act)
        if held is None:        # …over the split that stands — or the held act's own landing — the act as it names itself
            return (*self._as_named(args, act, value, self.split_as_it_will_stand(node) if pinned else value), False)
        try:
            adds = flat(value) != flat(made_over(self._graph, split_value(self._graph, node), args, act))
        except ValueError:      # …the act names what only the held one carries
            adds = True
        args, out = as_act(self._graph, node, value)
        unchecked = act.get("check", True) is False and held[2].get("check", True) is False
        # …each field of a child as it stood when an act first named it, until an act states that field anew
        stood = lambda k: child_value(self._graph.get_task(TaskId(k)))
        # …the checks it retires ride beside the value: they change no pair of it
        retire = tuple(dict.fromkeys((*map(tuple, held[2].get("retire") or ()), *act.get("retire", ()))))
        return args, {**out, **({"check": False} if unchecked else {}), **({"retire": retire} if retire else {}), "over": {
            k: {f: o[f] if was["children"][k][f] == value["children"][k][f] else stood(k)[f] for f in o}
            for k, o in (held[2].get("over") or {}).items() if k in value["children"] and k in was["children"]}}, adds

    @staticmethod
    def _as_named(args: tuple, act: dict, value: dict, fill: dict) -> tuple[tuple, dict]:
        """An act over the split that stands as the admission it names: a child named with a field left out given the one
        the split as it will stand gives it (`fill`: the one its held draft leaves, where it lands that draft), and pairs
        taken out (`unmap`) as the whole coverage they leave."""
        pid, kids, covers = args
        named = lambda c: {**value["children"][str(c[0])], **{k: v for k, v in fill["children"].get(str(c[0]), {}).items()
                                                               if v is not None}}
        kids = [(c[0], c[1] or named(c)["contract"], c[2] or named(c)["executor"], *c[3:]) for c in kids]
        unmap, act = act.get("unmap"), {k: v for k, v in act.items() if k != "unmap"}
        return ((pid, kids, dict(value["mappings"])), {**act, "replace": True}) if unmap else ((pid, kids, covers), act)

    def split_as_it_will_stand(self, node: Task) -> dict:
        """`node`'s split as the act its decomposer holds there leaves it, else as it stands — what a door reads to name
        only what its caller states (`admission.split_value`)."""
        return self._split_value(node, self._held(node.id, self._drafts_id(node)))

    def _split_value(self, node: Task, draft: Optional[tuple] = None) -> dict:
        """The split as `draft` (an act as `Drafts` keeps one) leaves it on `node`, the one that stands for None."""
        value = split_value(self._graph, node)
        return value if draft is None else made_over(self._graph, value, draft[1], draft[2])

    def _drafts_id(self, node: Task) -> str:
        """What an admission of `node`'s split is kept as while it waits at the bar."""
        return self.drafts.pinned(node.id, SPLIT_DRAFT) or self.drafts.id(node.id, SPLIT_DRAFT, node.assignee)

    def draft(self, node_id) -> Optional[tuple]:
        """(kind, args, act, then) of what waits at the bar on a node — a split's admission (`SPLIT_DRAFT`), a root's
        creation (`ROOT_DRAFT`) or a version of it (`VERSION_DRAFT`), and what its author writes with it once it stands
        (`then(engine)`, `draft_then`) —, or None. Kept while it may still be answered (`Drafts.ids`)."""
        return self.drafts.get(node_id)

    def kept_id(self, spec: Spec, parent_id=None) -> Optional[str]:
        """The id a `create_task` naming none is already held under: this caller's root of the same packet, or the child
        of the same packet held at `parent_id`'s split — the same press makes no second draft, another packet its own."""
        me, spec = caller_id(), self._read_live(spec)
        for at in self.drafts.ids(parent_id):
            with self.drafts.at(at):
                rec = self.drafts.record(self.drafts.node_of(at))
                kind, args, *_ = self.draft(rec["node"])
            if parent_id is None and kind == ROOT_DRAFT and rec["by"] == me and args[1] == spec:
                return rec["node"]
            for cid, was, *_ in (args[1] if parent_id is not None and kind == SPLIT_DRAFT else ()):
                if self._graph.get_task(TaskId(str(cid))) is None and was == self._wire_seams(spec, TaskId(str(cid)))[0]:
                    return str(cid)      # …among every child the held admission names: a later act composes with it
        return None

    def admit_a_draft(self, draft: tuple, written: Optional[int] = None) -> Optional[str]:
        """Perform `draft` as `draft` keeps one: where a draft is reviewed, the split as it will stand, or the root as
        posed (`critic.runner.review_draft`); where it lands, the act it was, written at the log's place `written`. Returns
        what the split a root is posed with leaves (`split_key`), by which its own admission knows it was read."""
        kind, args, act, then = draft
        with self.shown(written):
            self._made_as_drafted(kind, args, act)
            key = None
            if kind == ROOT_DRAFT and (split := act.get("split")):
                with system_decides(self.system_admits(args[2])):
                    self.decompose_task(args[0], **split)
                key = standing_key(self._graph, self._graph.get_task(args[0]))
        if then is not None:
            then(self)
        return key

    def _made_as_drafted(self, kind, args, act) -> None:
        """The held act itself."""
        if kind == VERSION_DRAFT:
            self._admit_a_version(*args, **act)
        else:
            (self._admit if kind == SPLIT_DRAFT else self.assign_task)(*args, **act)

    def draft_key_of_edges(self, root: Task, edges) -> str:
        """A root's goal with the Dep edges it is joined to producers by (§15.2): what its reading is of."""
        return digest([_root_key(self._graph, root.id, root.spec), sorted(f"{e.from_id}>{e.to_id}" for e in edges)])

    def _admit_a_version(self, signal: str, task_id: str, spec: Spec, source: str, *, justification=None, **act) -> None:
        """A root's version held for its reading, installed by the signal it was sent as — in a draft engine written as it
        will stand: what is read there is the packet, and no party's move is made."""
        tid, over = TaskId(task_id), {k: act.pop(k, None) for k in ("over", "over_act")}
        if not self._graph.setting(DRAFTING) and (lost := self._undone_by(
                tid, (VERSION_DRAFT, (signal, task_id, spec, source), act, None), over)):
            raise ValueError(self._undoes(task_id, self.drafts.pinned(tid, VERSION_DRAFT), lost))
        if signal == "DEPS":                    # …the goal's own edges (`_redeclare`), its bar met
            with _admitting():
                return self._redeclare(self._graph.get_task(tid), tuple(act["edges"]))
        if self._graph.setting(DRAFTING):
            self._graph.update_task(tid, spec=spec)
        elif signal == Signal.ACCEPT_CHALLENGE.name:
            out = self.signalled(SignalData(
                signal=Signal.ACCEPT_CHALLENGE, task_id=tid, source=AgentId(source), new_spec=spec,
                justification=justification, assignee=AgentId(to) if (to := act.get("new_assignee")) else None,
                deadline=act.get("deadline"), max_iterations=act.get("max_iterations"),
                revision_reason=act.get("reason"))).outcome
            if not out.accepted:
                raise ValueError(f"the dispute's answer on {task_id} did not land: "
                                 f"{out.entry.error if out.entry is not None else 'its outcome is not on the log'}")
        else:
            self._revise(tid, spec, AgentId(source), **act)

    def review_owed(self, node_id) -> bool:
        """Will an act on `node_id` likely be held for its review — the gate on, and no answered one kept for it? Read by
        what runs only at the call that admits."""
        return l2_gate_on(self._graph) and self._validate and self.open_l2_findings(TaskId(str(node_id)), draft=True) != []

    def land_a_draft(self, node_id) -> str:
        """An act held on `node_id` made as it was posed, by its author's answers — the first whose every finding is
        answered, else the latest, refused again while one is owed —; what it was."""
        ids = self.drafts.ids(node_id)
        if not ids:
            raise ValueError(f"no act is held on {node_id}")
        def answered(at) -> bool:
            """Is every finding of the draft's review answered?"""
            with self.drafts.at(at):
                return self.open_l2_findings(node_id) == []
        at = next(filter(answered, ids), ids[0])
        with self.drafts.at(at), self._landing(at):
            d = self.draft(node_id)
            self.admit_a_draft(d, self.drafts.written(at))
        return d[0]

    def withdraw_a_draft(self, node_id) -> str:
        """The act the caller holds on `node_id` — his own, or his machine's (`answers_for`) —, or a go held on a goal he
        accepts (`takes_back`), taken back by him: nothing of it installed, its exit on the record and the feed, whose it
        was said where it was not his, an authoring kept for it with it (§12.16 (ii): his own state, his own move) — but a
        later go's, kept since its checks refused it (`_another_go`). No one else's act lets go what a party holds."""
        me = caller_id()
        with self._splits:
            at = next((i for i in self.drafts.ids(node_id) if self.takes_back(i, me)), None)
            if at is None:
                raise ValueError(f"no act of {me}'s is held on {node_id}: an act held there is withdrawn only by whoever "
                                 f"answers for it, or accepts the goal it poses" if self.drafts.ids(node_id)
                                 else f"no act is held on {node_id}")
            kind, party = (self.drafts.kept_as(at)[k] for k in ("kind", "party"))
            whose = "" if self.answers_for(party, me) else f", who accepts the goal: the go was {party}'s"
            kept = self.authorings.kept_record(node_id)
            by, another = kept.get("by"), self._another_go(kept, at)
            self.drafts.drop(at, f"withdrawn by {me}{whose}; nothing of it was issued" if whose else
                             "withdrawn by its author: nothing of it was issued", me)
            # …the authoring that makes it again goes too: never a later go's on another plan
            if kind != VERSION_DRAFT and by and not another and (self.answers_for(by, me) or by == party):
                self.authorings.landed(node_id)
                self.heard_back(node_id)        # …and with it the words and the acceptor its go recorded
        self.emit_info("admission", f"{node_id}: {kind} held as {at} withdrawn by {me}{whose}: nothing of it was issued")
        return kind

    def drafts_review(self, node_id, stale: bool = False) -> dict:
        """The record of the review of the draft kept on `node_id` where it reads that very draft — or, `stale`, one it
        read before the draft changed —, else {}."""
        at = self.drafts.held(node_id)
        rec = the_drafts_review(self._storage, at) if at is not None else {}
        return rec if stale or is_of(rec, self.draft_key(node_id)) else {}

    def held_file(self, node_id) -> Optional[str]:
        """The plan file the go held on `node_id` was given on — of an authoring kept there but refused, and
        so never held, the one the held act's review is of —, or None."""
        kept = self.authorings.kept_record(node_id)
        if kept.get("refused") and (at := self.drafts.held(node_id)) is not None:
            return the_drafts_review(self._storage, at).get("of")
        return kept.get("build", {}).get("plan")

    def go_slot(self, node_id) -> Optional[str]:
        """The act held on `node_id` in the slot a go on it is held in: the one a landing is at, or that poses a goal not
        standing (`Drafts.pick`), else its decomposer's split — another party's act is none of this go's (§10.1)."""
        t = self._graph.get_task(TaskId(str(node_id)))
        at = self.drafts.pick(node_id) or t and self._drafts_id(t)
        return at if at in self.drafts.ids(node_id) else None

    def _another_go(self, kept: dict, at: str) -> bool:
        """Was the go of the record `kept`, never held itself — its checks stopped it, or it waits —, given on another
        plan or request than the act `at` (`Drafts.keep`: `go_on`)?"""
        return bool(kept.get("refused")) and kept["build"].get("go_on") != self.drafts.kept_as(at).get("go_on")

    def beside_the_kept(self, node_id) -> Optional[str]:
        """The act the go kept on `node_id`, never held itself, was kept beside, held as it was then, or None."""
        kept = self.authorings.kept_record(node_id)
        at = (kept.get("act") or (None,))[0] if kept.get("refused") else None
        return at if at in self.drafts.ids(node_id) and self.authorings.makes(node_id, self.drafts.stamp(at)) else None

    def held_before(self, node_id) -> bool:
        """Is the act read here (`Drafts.held`) that one, an earlier go's of its giver or one he made by hand before it — not the
        same go's?"""
        at = self.beside_the_kept(node_id)
        return at is not None and at == self.drafts.held(node_id) and self._another_go(self.authorings.kept_record(node_id), at)

    def made_since(self, node_id) -> Optional[str]:
        """The act its giver answers for, held on `node_id` but not as it was when the go kept there, never held itself,
        was kept: made after that go, it is what `land` makes, and the go ends by it (`_landed_held`)."""
        kept = self.authorings.kept_record(node_id)
        return next((at for at in self.drafts.ids(node_id) if self.answers_for(self.drafts.kept_as(at)["party"], kept["by"])),
                    None) if kept.get("refused") and self.beside_the_kept(node_id) is None else None

    def waits_on_the_held(self, node_id, go_on: Optional[str] = None, parts=()) -> Optional[str]:
        """The act on the standing `node_id` a go there waits on first, its review unread or a finding of it unanswered, or
        None: the one the go kept there was kept beside; or, a go being given on `go_on`, the one in its slot, another
        go's or a hand's, that holds a part its plan, of `parts`, does not — of one it holds whole the bar itself says what
        stands (§11.5)."""
        tid = TaskId(str(node_id))
        at = self.beside_the_kept(node_id) if go_on is None else self.go_slot(node_id)
        if at is None or self._graph.get_task(tid) is None:
            return None
        with self.drafts.at(at), given_on(None):            # …the held act's own review, whatever plan is landing
            if go_on is not None and (self.drafts.kept_as(at).get("go_on") == go_on or self._graph.get_active_children(tid)
                                      or {str(c[0]) for c in self.draft(tid)[1][1]} <= set(parts)):
                return None
            return at if self.open_l2_findings(tid) != [] else None

    def asks_the_person(self, node_id) -> None:
        """The draft kept on `node_id` is one its machine could not answer: the question is its person's (`answers_for`)."""
        if rec := self.drafts_review(node_id):
            self._storage.store_critique(TaskId(draft_record_key(self.drafts.held(node_id))),
                                         json.dumps({**rec, "persons": True}))

    def drafts_its_person_answers(self, node_id) -> list[str]:
        """The acts held on `node_id` whose review's questions are its person's (`asks_the_person`)."""
        def persons(at) -> bool:
            """Is the review of the draft `at` its person's to answer?"""
            with self.drafts.at(at):
                return bool(self.drafts_review(node_id).get("persons"))
        return [at for at in self.drafts.ids(node_id) if persons(at)]

    def system_admits(self, party, closed: bool = True) -> bool:
        """Does the system itself admit the split of a node `party` holds — one it drives? A plan the model authored is that
        machine's decision (§9.7), whoever's call runs it; a `closed` one its caller's, where he signs for `party`: who does
        not signs his go alone, the split being the executor's to admit (§11.5)."""
        return self.machine_decomposes(party) and not (closed and self.signer(party)[1])

    def machine_decomposes(self, decomposer) -> bool:
        """Is a split's decomposer a machine — the system's party under AUTO, a registered machine executor, or a move the
        system makes itself (`system_decides`) — in any mode? Whoever decomposes answers (§9.7): then the machine does."""
        return the_system_decides() or self.system_moves_for(decomposer or "")

    def lands_kept(self, node) -> Optional[str]:
        """The machine that lands the authoring kept on `node` (a root's, not in the graph yet, included) — its
        decomposer, the node's executor, where a mode is set —, or None: it is a party's who decomposes, or its person's:
        what its machine could not answer (`asks_the_person`), of the goal's own words or of a plan handed in closed. Of a
        root posed with its split the split's findings are the machine's (`whose_finding`)."""
        kept, rec = self.authorings.kept.get(str(node)), self.authorings.kept_record(node)
        if kept is None or rec.get("refused") or self.drafts_review(node).get("persons"):
            return None
        t = self._graph.get_task(TaskId(str(node)))
        who = str(t.assignee) if t is not None else kept[2].get("assignee")
        if not who or not self.machine_decomposes(who):
            return None
        with self.drafts.read(node, True):
            left = self.open_l2_findings(TaskId(str(node))) or ()
            persons = left and kept[2].get("closed") or t is None and any(self.whose_finding(node, k) != who for k in left)
        return None if persons else str(who)

    def heard_in_a_scratch(self, node_id, heard: dict, keys) -> None:
        """What a review of the draft kept on `node_id` heard where the draft was answered — an engine with it admitted
        (`issuer.carry_back`) —, its `keys`, onto the draft's own record, where it measured over the very split the
        draft reads (`read_stamp`): a claim heard there over this split is heard here, and asked again nothing is new."""
        at = self.drafts.held(node_id)
        rec = the_drafts_review(self._storage, at) if at is not None else {}
        if heard.get("measured") and rec and heard.get("read_stamp") == rec.get("read_stamp"):
            self._storage.store_critique(TaskId(draft_record_key(at)),
                                         json.dumps({**rec, **{k: heard[k] for k in keys if k in heard}}))

    def take_the_drafts_review(self, node_id, rec: dict) -> None:
        """A kept draft's review as `node_id`'s own, current — in an engine where the draft stands admitted (a draft
        engine its machine decomposer answers in, `issuer.machine_answers`)."""
        self._storage.store_critique(TaskId(str(node_id)), json.dumps(rec))
        self._graph.update_task(TaskId(str(node_id)), verified=True)

    def draft_then(self, node_id, then) -> None:
        """What the author of the draft kept on `node_id` writes once it stands — beside the act, read by its review: an
        authoring's parts' session fits and deferrals, which its parent's review reads (`review.review_read`)."""
        if (d := self.draft(node_id)) is not None:
            rec = self.drafts.record(node_id)
            self.drafts.keep(self.drafts.held(node_id), node_id, (*d[:3], then), rec["by"], rec["party"])

    def draft_key(self, node_id) -> Optional[str]:
        """What the kept draft leaves, over the graph as it stands now (`admission.split_key`, `root_key`) — kept until the
        store's next write, by the draft it reads: asked of each held draft four times a frontier, it was rebuilt each."""
        at = self.drafts.held(node_id)
        return None if at is None else self._graph.kept(("draft_key", at, str(node_id)), lambda: self._draft_key(node_id))

    def _draft_key(self, node_id) -> Optional[str]:
        if (d := self.draft(node_id)) is None:
            return None
        kind, args, act, _ = d
        if kind == VERSION_DRAFT and args[0] == "DEPS":
            return self.draft_key_of_edges(self._graph.get_task(TaskId(args[1])), act["edges"])
        if kind != SPLIT_DRAFT:
            return _root_key(self._graph, *((args[0], args[1]) if kind == ROOT_DRAFT else args[1:3]),
                             self.drafts.words(self.drafts.held(node_id)), act.get("split"))
        node = self._graph.get_task(TaskId(str(node_id)))
        return None if node is None else split_key(self._graph, as_drafted(self._graph, node, *args[1:], **act))

    def cancel_dropped(self, mine: Callable[[TaskId], bool]) -> None:
        """The CANCEL of each dropped child that never landed, sent again where `mine` says its issuer is the caller."""
        for pid in {t.parent_id for t in self._graph.active_tasks() if t.parent_id}:
            if any(mine(k.id) for k in dropped_alive(self._graph, pid)):
                with self._splits:             # …no admission between its record of a drop and the CANCEL it sends
                    drops = tuple(k.id for k in dropped_alive(self._graph, pid) if mine(k.id))
                    for u in cancel_the_dropped(self._graph, self._landed, self._graph.get_task(pid), drops):
                        if self.say_once(f"dropped:{u.task_id}:{len(self._audit)}"):
                            self.emit_info("admission", str(u))

    # === Dependency API ===

    def refuse_a_declaration_not_the_issuers(self, to_id: TaskId, agent: Optional[AgentId]) -> None:
        """A Dep edge is a form item of the consumer's parent split (§4.5 item 4), changed only by that split's
        re-admission (§11.5) — the act of Del(parent), the consumer's issuer (§10.1); at a root, the goal's issuer joins
        it to a producer (§15.2). Anyone else is refused before anything is written, naming whose act it is (§12.16
        (ii)). `None` is the engine's own act inside one the issuer made (the machine issuer's promotion)."""
        issuer = self._graph.issuer_of(to_id)
        if agent is not None and not signs_as(issuer, agent):
            raise ValueError(f"'{agent}' is not the issuer of {to_id}: a dependency of {to_id} is a part of its "
                             f"parent's split, declared or removed only by the split's holder — '{issuer}' (§11.5, "
                             f"§10.1); a node that waits on something it was not given reports it by BLOCK (§11.3)")

    def add_dependency(self, from_id: TaskId, to_id: TaskId, discovered: bool = False, glue: str = "",
                       check: tuple = (), agent: Optional[AgentId] = None) -> None:
        """Record a dependency: to_id depends on from_id's output.

        DECLARED (discovered=False): an edge record of its own, the glue on it (Dep is a primitive beside T, §2.7,
        §7.5), declared by a re-admission of the consumer's parent split (`_redeclare`). With `check`, the consumer's
        own pinned check on the producer's result — a criterion of the consumer (`dep__<producer>`), added by revising
        it, its edge declared with it (§15.1). A cycle is rejected (CHECK-2's Dep clause / FM-5).
        DISCOVERED (discovered=True, surfaced via BLOCK): runtime provenance — stored as an edge, even if
        cyclic (a Dep cycle IS the FM-5 finding to surface, not hide). Affects q_Dep.
        """
        if discovered:
            # Test/offline convenience ONLY. The canonical runtime path for a discovered Dep is the BLOCK
            # signal carrying `blocker_task_id` (→ RECORD_DEP effect, provisional; RESOLVE_BLOCK adjudicates —
            # §11.3/§15.5, v3.7). This direct write stays off every transport surface (tools/api/mcp/cli pass
            # discovered=False).
            self._storage.add_dep_edge(DepEdge(from_id, to_id, True, glue))
            self._recompute_seam_parents(from_id, to_id)
            return
        to = self._graph.get_task(to_id)
        if to is None:
            raise ValueError(f"consumer {to_id} not found")
        self.refuse_a_declaration_not_the_issuers(to_id, agent)
        if why := dep_cycle_closed(self._graph, to_id, (from_id,)):
            raise ValueError(why)
        edges, spec = tuple(self._graph.declared_edges(to_id)), to.spec
        if not any(str(e.from_id) == str(from_id) for e in edges):   # idempotent
            edges += (DepEdge(from_id, to_id, glue=glue),)
        if check and not any(c.depends_on == from_id for c in spec.criteria):
            spec = dataclasses.replace(spec, criteria=spec.criteria + (
                Criteria(name=f"dep__{from_id}", description=glue, depends_on=from_id, check=tuple(check)),))
        if spec != to.spec or edges != tuple(self._graph.declared_edges(to_id)):
            self._redeclare(to, edges, spec)
        self._recompute_seam_parents(from_id, to_id)

    def remove_dependency(self, from_id: TaskId, to_id: TaskId, agent: Optional[AgentId] = None) -> None:
        """Drop a dependency. Its declared records are marked removed by the act that re-declares the consumer's edges
        without it (`_redeclare`) — no edge, still counted by q_Dep (§15.5) — and a criterion of the consumer whose
        check reads the producer's result goes with it (a revision: it would imply the edge again, §2.7); a discovered
        record for the pair is CLOSED: it stops asking and leaves E_Dep, and the discovery that was made stays in
        q_Dep's population — only an adjudication refuting it takes it out (§15.5)."""
        to = self._graph.get_task(to_id)
        if to is not None:
            self.refuse_a_declaration_not_the_issuers(to_id, agent)
        if to is not None:
            spec = dataclasses.replace(to.spec, criteria=tuple(c for c in to.spec.criteria if c.depends_on != from_id))
            kept = tuple(e for e in self._graph.declared_edges(to_id) if str(e.from_id) != str(from_id))
            if spec != to.spec or kept != tuple(self._graph.declared_edges(to_id)):
                self._redeclare(to, kept, spec)
        for e in self._storage.get_dep_edges():
            if e.discovered and str(e.from_id) == str(from_id) and str(e.to_id) == str(to_id) and not e.closed:
                self._storage.remove_dep_edge(e)
                self._storage.add_dep_edge(dataclasses.replace(e, provisional=False, closed=True))
        self._recompute_seam_parents(from_id, to_id)

    @staticmethod
    def _wire_seams(spec: Spec, task_id) -> tuple:
        """(the spec as a contract, the edges its bare `depends_on` entries declare) — those `_redeclare` declares; a
        criterion's own reference to a producer is declared by the version that carries it (§15.1)."""
        kept, _ = seams_apart(spec, task_id)
        if kept is spec:
            return spec, ()
        return kept, seams_apart(dataclasses.replace(spec, criteria=tuple(c for c in spec.criteria
                                                                          if c not in kept.criteria)), task_id)[1]

    def _redeclare(self, to: Task, edges: tuple, spec: Optional[Spec] = None) -> None:
        """The consumer's declared edges, whole, re-declared by the act that may change them. Dep is a form item of the
        SPLIT (§4.5 item 4), and a split changes only by its re-admission (§11.5), so this is one: the consumer named as
        it stands, its edges whole, recorded with the act (`record_admission`) — gated on what the edge change brings
        (CHECK-2's cycle, CHECK-3's order of the deadlines the act sets, item (6)), not on the standing split, which a
        re-admission does not re-check (§11.5). The consumer is not re-offered (Dep is no packet field, §10.1), save
        where a deadline the engine supplied it must move after a new producer — a packet field, so a version. A ROOT
        sits in no split: its goal's issuer joins it to a producer by Dep (§15.2), and the declaration is recorded as
        that act (`goal_deps_key`), no revision — the root's contract does not change."""
        edges = one_per_pair(edges)
        if to.parent_id is None:
            if why := dep_cycle_closed(self._graph, to.id, [e.from_id for e in edges]):
                raise ValueError(why)
            with self._landing():
                if not _ADMITTING.get():              # …a goal's own edges, at its bar like its packet
                    issuer = self._graph.issuer_of(to.id)
                    with self._splits:
                        self._over_its_review(to.id, (VERSION_DRAFT, ("DEPS", str(to.id), to.spec, str(issuer)),
                                                      {"edges": edges}, None), self.draft_key_of_edges(to, edges), issuer,
                                              by=str(issuer))
                declare(self._graph, edges, replacing=(to.id,))
                key = goal_deps_key(to.id)
                log_ = json.loads(self._storage.get_critique(key) or "[]")
                log_.append({"log_at": len(self._audit), "by": str(self._graph.issuer_of(to.id)),
                             "deps": [[str(e.from_id), e.glue] for e in edges]})
                self._storage.store_critique(key, json.dumps(log_))
            if spec is not None and spec != to.spec:
                with amid(stands=_edges_said(edges)):
                    self._revise(to.id, spec, self._graph.issuer_of(to.id))
            return
        self._admit(to.parent_id, [(to.id, spec or to.spec, to.assignee)], {}, deps={str(to.id): tuple(edges)}, check=False)

    def map_criterion(self, parent_id: TaskId, covers: dict) -> Task:
        """Bind EXISTING children to the parent's criteria (`covers`: child → criteria) — a re-admission of the
        parent's split (§11.5), the battery over the split as it will then stand, logged as the admission it is.
        The mapping is the split's (§2.4), not a field of a child's packet (§10.1), so no child is revised: it was a
        re-ASSIGN of the child, which re-offered work in progress and was refused on a delivered or passed one
        (critic r15)."""
        parent = self._graph.get_task(parent_id)
        if parent is None:
            raise ValueError(f"parent {parent_id} not found")
        active = set(self.split_as_it_will_stand(parent)["children"])
        names = {c.name for c in parent.spec.criteria}
        for child_id, crits in covers.items():
            if str(child_id) not in active:
                raise ValueError(f"{child_id} is not an active child of {parent_id}")
            if bad := [c for c in crits if c not in names]:
                raise ValueError(f"no criterion {', '.join(map(repr, bad))} on parent {parent_id}")
        self._admit(parent_id, [], {str(k): tuple(v) for k, v in covers.items()})
        # the trail a person reads says what happened: coverage bound by the split's re-admission, no contract revised
        self.emit_info("admission", f"{parent_id}: coverage bound — " + "; ".join(
            f"{', '.join(v)} → {k}" for k, v in covers.items())
            + " (the split re-admitted; every child's contract as it was)")
        return self._graph.get_task(parent_id)

    def checks_no_longer_run(self, task_id: TaskId) -> list[dict]:
        """Each settled part's check a re-admission left mapped to nothing, here or below (`validation.checks_no_longer_run`):
        what a PASS here no longer re-runs of what was demanded of it (Thm 11)."""
        t = self._graph.get_task(task_id)
        return _checks_no_longer_run(self._graph, self._audit, t) if t is not None else []

    def challenge_reason(self, task_id: TaskId) -> Optional[str]:
        """The reason the standing CHALLENGE carried — the issuer cannot answer what he cannot read."""
        for e in reversed(self.audit_log(task_id)):
            if e.rejected:
                continue
            if e.signal in (Signal.ACCEPT_CHALLENGE, Signal.REJECT_CHALLENGE, Signal.ASSIGN):
                return None                      # answered or superseded by a new version (Inv-1)
            if e.signal == Signal.CHALLENGE:
                return e.reason
        return None

    def _the_persons_packet(self, old: Task, new_spec: Optional[Spec], deadline) -> str:
        """A root's packet changed under `solo` or `semi` — its goal's words, criteria, scope, register or deadline: every
        field is the contract (Inv-1) — goes on the feed, with the person's own words (`PERSONS_WORDS`) where they came,
        returned: minted where the version is admitted (`_minted`), said by no one while it is held.
        Nothing is refused: who revises is the login's to say. Read before the queue of every act that installs a packet. At the node a mode scope stands at,
        his redirections of the stream (his decision of 11-12) are heard there, his words or, from his page, the
        criteria he wrote, what the top's Level-2 reading reads (`persons_words`); none is asked.
        His signed-in page is his act wherever his word stands — what he typed there is his words, heard as the
        criteria he wrote — so it is asked for none."""
        persons, scope = self.guards_his_word(old.id), str(old.id) in _mode_scopes(self._graph)
        if not (persons or scope):
            return ""
        field = lambda s: (s.description, tuple(s.criteria), tuple(s.scope), tuple(s.accepted_risks))
        moved = [n for n, a, b in zip(("description", "criteria", "scope", "accepted_risks"), field(old.spec),
                                      field(new_spec or old.spec)) if a != b]
        moved += ["deadline"] if deadline is not None and deadline != old.deadline else []
        if not moved:
            return ""
        words, page = PERSONS_WORDS.get().strip(), (p := CALLER.get()) is not None and p.a_page
        said = words or ("\n".join(c.description for c in (new_spec or old.spec).criteria
                                   if c not in old.spec.criteria) if page else "")
        if not persons:
            return said
        self.emit_info("revise", f"{old.id}'s {', '.join(moved)} changed "
                                 + (f"on the person's words: «{words[:300]}»" if words else
                                    "from the person's page" if page else "by his agent, signed in as him"))
        return said

    def _declared_alone(self, old: Task, new_spec: Spec, seams: tuple, agent: AgentId, to, deadline, packet_moves: bool):
        """A revision's bare `depends_on` entries, asked by the consumer's issuer alone (else refused, nothing written);
        where they are all it changes, declared here and the node returned — no packet field moves, so no version.
        None: the revision goes on, its edges written once its ASSIGN took (`_revise`)."""
        self.refuse_a_declaration_not_the_issuers(old.id, agent)
        if (parent := self._graph.get_parent(old.id)) is not None:   # …and the split's re-admission that declares them
            refuse_what_the_act_cannot_take(self._graph, parent, [(old.id, old.spec, old.assignee)],
                                            self.reopen_refusal)    # (`_redeclare`) can take it, read before any write
        if new_spec != old.spec or packet_moves:
            if old.parent_id is not None:      # …at the bar with them, before any write (`_over_its_review`)
                self._split_over_its_review(old.parent_id, [(old.id, new_spec, to or old.assignee, deadline)], {},
                                            deps={str(old.id): tuple(self._graph.declared_edges(old.id)) + seams})
            return None
        self._redeclare(old, tuple(self._graph.declared_edges(old.id)) + seams)
        return self._graph.get_task(old.id)

    def _revise(self, task_id: TaskId, new_spec: Spec, agent: AgentId,
                new_assignee: Optional[AgentId] = None, reason=None, deadline=None,
                max_iterations: Optional[int] = None,
                block_sources: tuple = (), block_refuted: bool = False, words: Optional[str] = None) -> Task:
        """Canon v3.7 Inv-1 (§12.3): a spec/Del change = REVISION — ONE re-ASSIGN under the SAME id → OFFERED,
        never an in-place mutation and never the CANCEL signal (revision ≠ abandonment; no CANCELLING pass,
        no cascade). The id persists (Inv-7) so references (the parent's mapping, dependents' depends_on)
        stay valid; the superseded contract lives in the append-only log. `agent` must be the issuer
        (ASSIGN is an issuer signal → FSM-validated). Returns the revised node (back in OFFERED —
        the executor must re-ACCEPT)."""
        old = self._graph.get_task(task_id)
        if old is None:
            raise ValueError(f"task {task_id} not found")
        # …its cause typed at the call: a string from a door dropped the re-ASSIGN in the loop, unrefused (edit_scope)
        reason = _typed_cause(reason)
        # A Dep edge is no part of the contract (§2.7), so no revision deletes one by omission — while a seam rode in
        # `criteria`, a wholesale replacement deleted the graph's edges and CHECK-2 then read "no dependency edges"
        # (2026-09-05); `remove_dependency` cuts one. A bare `depends_on` entry the caller writes declares its edge —
        # by the act that declares edges (`_redeclare`), first, so the version's deadline reads the order it leaves; the
        # revision changes what is a packet field, and where none changes it is no revision at all.
        new_spec, seams = self._wire_seams(new_spec and self._read_live(new_spec, old.spec), task_id)
        if why := dep_cycle_closed(self._graph, task_id, [e.from_id for e in seams]):
            raise ValueError(why)
        # …declared by its consumer's issuer alone, and written only once every refusal is behind: an edge written ahead
        # of the ASSIGN stood after the revision refused, in the issuer's name, from anyone (critic over 3071449)
        if seams and (alone := self._declared_alone(old, new_spec, seams, agent, new_assignee, deadline, bool(
                new_assignee or deadline is not None or max_iterations is not None
                or block_sources or block_refuted or reason is not None))):
            return alone
        # …AND A REVISION IS AN ASSIGN. Admitting the first packet on a pinned procedure and letting
        # the next version strip it would make the gate a formality: the same contract, one act
        # later, deciding nothing.
        refuse_a_contract_that_pins_nothing(self._graph, task_id, new_spec)
        # Snapshot the CONTENT before the signal: ASSIGN applies the new spec onto the same live
        # object, so reading `old.spec` afterwards compares the new contract with itself.
        _before = (old.spec.description, old.spec.criteria, old.spec.accepted_risks,
                   old.spec.scope, old.spec.name)
        _old_parent = old.parent_id
        with amid(left=_edges_said(seams)):
            a = self._landed(SignalData(
                signal=Signal.ASSIGN, task_id=task_id, spec=new_spec, source=agent,
                assignee=new_assignee or old.assignee,
                deadline=deadline,               # None = keep the one the node has (Inv-1)
                # …and the REWORKING bound, the packet field an escalated node's issuer most often means:
                # exhausting the attempts reads two ways, and "the forecast was short" is answered by
                # raising it. None = keep.
                max_iterations=max_iterations,
                blocker_task_ids=tuple(TaskId(str(b)) for b in block_sources), external=block_refuted,
                revision_reason=reason, reason=words))
        if a.rejected:
            # WHICH of the three, said by name. The refusal printed the node's state and then a
            # disjunction asserting it was in states it demonstrably was not — measured 2026-08-20:
            # `state=State.OFFERED` followed by "the node is in OVERDUE/CANCELLING/ESCALATED … or
            # the agent is not its issuer", with a Python repr leaked into it. Each branch is
            # cheap to ask, and each has a different answer.
            st = self._graph.get_state(task_id)
            issuer = self._graph.issuer_of(task_id)
            # …this ASSIGN's own row, never an earlier refusal's
            _said = self.refusal_of(task_id, Signal.ASSIGN, a).refusal
            if st == State.CANCELLING:
                why = ("a node in CANCELLING takes no revision (§12.3). "
                       "Let it settle first — the cancellation handshake decides.")
            elif not signs_as(issuer, agent):
                why = (f"'{agent}' is not the issuer of {task_id} — its issuer is '{issuer}' (the "
                       f"parent's Del, or the node's own for a root), and a contract is revised by "
                       f"the side that set it (§11.2).")
            elif _said.kind == "rule":
                why = _said.why       # a rule above the FSM refused, in its own words — not a guess from the state
            elif st in TERMINAL_STATES:
                # …reached only where the shut edge is not refused before the queue (`_refuse_before_the_queue`): a
                # write inside an admission, an engine that validates no signal. Its words are that refusal's.
                why = self.reopen_refusal(task_id) or _said.why
            else:
                why = _said.why
            raise ValueError(f"revise refused on {task_id}: {why}")
        # Did the CONTRACT change, or only who holds it? A delegation carries the same spec and a
        # new Del; the parent's Level-2 claim is about the children's criteria, not their owners.
        # A revision is the answer to a dispute — the node goes back to OFFERED under a contract its
        # executor gets to take or refuse afresh, so the recorded dispute is settled by construction.
        with amid(stands=[f"{task_id}'s new version"]):
            if seams:
                self._redeclare(self._graph.get_task(task_id), tuple(self._graph.declared_edges(task_id)) + seams)
            self._settled_revision(task_id)
        content_changed = (new_spec.description, new_spec.criteria, new_spec.accepted_risks,
                           new_spec.scope, new_spec.name) != _before
        self._recompute_checks(task_id, stale_review=content_changed)   # kept its subtree → refresh
        if _old_parent:
            self._recompute_checks(_old_parent, stale_review=False)   # …no re-admission of its split (§12.10)
        return self._graph.get_task(task_id)

    def _recompute_seam_parents(self, from_id: TaskId, to_id: TaskId) -> None:
        """A Dep change affects the checks (DAG/deadlines/anti-mock) of every node whose SUBTREE
        contains the seam — so every ancestor of both endpoints, not the direct parents alone.

        CHECK-2 and CHECK-3 quantify over the Dep pairs inside a node's subtree (`dep_scope`), and a
        seam between two BRANCHES is inside no direct parent's population — it is inside their common
        ancestor's. Refreshing the parents only left that ancestor's CACHE saying `no dependency
        edges` while the live gate refused execution over the very violation the cache called absent:
        two doors, one node, opposite answers, which is the class this fix exists to remove.
        """
        stale = set()
        for nid in (from_id, to_id):
            t = self._graph.get_task(nid)
            while t is not None and t.parent_id is not None:
                if str(t.parent_id) in stale:
                    break                      # this chain is already marked, and so is its tail
                stale.add(str(t.parent_id))
                t = self._graph.get_task(t.parent_id)
        for node_id in stale:
            self._recompute_checks(TaskId(node_id))

    def get_dependencies(self) -> list[DepEdge]:
        """Every Dep record that still says something, declared and discovered alike (a record closed unanswered
        is left out: it asks and waits on nothing — `q_Dep` counts it, `Graph.dep_edges(closed=True)`)."""
        return self._graph.dep_edges()

    def adopted_dependencies(self) -> list[DepEdge]:
        """E_Dep — what the execution order reads: declared edges and confirmed discoveries (§11.3)."""
        return self._graph.dep_edges(adopted=True)

    def start_waits(self) -> dict:
        """{node: the producers its start waits on} (`model.start_waits` over what starts with each node: the top of the
        one session that carries it, `scope_top`, else the node) — computed once by a reader that asks
        `producers_awaited` of many nodes. A wait through φ left out for the cycle it would close is said
        once per node, producer and version of the node (`waits_not_taken`)."""
        waits, dropped = self._start_waits()
        for (t, p), cycle in sorted(dropped.items()):
            if (task := self._graph.get_task(TaskId(t))) is not None and self.say_once(
                    f"not-waited:{t}:{p}:{generation_of_task(task)}"):
                self.emit_info("delegate", f"{t}: not waiting for {p}, which its whole reads — that wait would close a "
                                           f"cycle with {' → '.join(cycle)} → {t}, which no order ends; if {t} needs "
                                           f"{p}'s result, its BLOCK says so")
        return waits

    def waits_not_taken(self) -> dict:
        """{(node, producer): the cycle} of the waits through φ `start_waits` leaves out."""
        return self._start_waits()[1]

    def _start_waits(self) -> tuple[dict, dict]:
        """Read once per write of the graph: every reader of "may it start" walks it whole (`model.start_waits`)."""
        def read():
            """The waits, over E_Dep read once."""
            edges = self._graph.dep_edges(adopted=True)
            return start_waits(self._graph, lambda t: str((_scope_top(self._graph, t, edges) or t).id))
        return self._graph.kept(("start_waits",), read)

    def producers_awaited(self, task_id: TaskId, waits: "dict | None" = None) -> list[str]:
        """The producers whose pass this node's start waits on (`start_waits`). The one answer every reader of "may it
        start" asks — spawn, scope session, frontier, ACCEPT reply, the place its session is made in."""
        return sorted((self.start_waits() if waits is None else waits).get(str(task_id), ()))

    @staticmethod
    def _refutation_line(e) -> str:
        return (f"`{e.to_id}` needs `{e.from_id}` ({'its BLOCK, not yet answered' if e.provisional else 'confirmed'}), "
                f"while `{e.from_id}` cannot finish before `{e.to_id}` does — through the plan's seams, another "
                f"block, or its own children")

    def _asks_the_split(self, e) -> bool:
        """A record on a cycle of waits is its blocked node's issuer's to answer (the BLOCK is his, Inv-8) — until
        it is confirmed, or raised again after a block of the same contract was answered: then the executor holds
        to it against an answer, and the plan's order, not the report, is what stands refuted."""
        return not e.provisional or resolved_on_current_version(self.audit_log(TaskId(str(e.to_id))))

    def block_is_the_splits(self, task_id: TaskId) -> bool:
        """Is this node's standing block now its split's question (`_asks_the_split`) rather than its issuer's?"""
        # …and a split exists to ask: a root blocked on itself has none above it, and its own issuer keeps it
        return any(str(e.to_id) == str(task_id) and self._asks_the_split(e) and self._refuted_split(e) is not None
                   for e in dep_order_refutations(self._graph))

    def dep_order_refuted(self, task_id: TaskId) -> Optional[str]:
        """Did contact refute the ORDER of this node's split — a discovery on a cycle of waits that is confirmed,
        or held to after an answer (§15.5)? The split's issuer's: re-decomposition is the one repair. A block
        answered by nobody yet is its own node's issuer's (`order_refuted_by`)."""
        return "; ".join(self._refutation_line(e) + " — the plan's order is refuted by contact; re-decompose the split"
                         for e in self._split_refutations(task_id)) or None

    def _split_refutations(self, task_id: TaskId) -> list:
        """The refuted waits whose repair is this node's split's (`dep_order_refuted`)."""
        return [e for e in dep_order_refutations(self._graph)
                if self._asks_the_split(e) and str(self._refuted_split(e)) == str(task_id)]

    def dep_order_cycle_children(self, task_id: TaskId) -> list[list[str]]:
        """The children of this node each of its split's refuted cycles runs through (`cycle_children`)."""
        return cycle_children(self._graph, task_id, self._split_refutations(task_id))

    def dep_order_stands_without(self, task_id: TaskId, gone: set, through: set) -> bool:
        """Would this node's split's refuted order still stand through `through` with the `gone` waits taken out
        (`cycle_stands_without`)?"""
        return cycle_stands_without(self._graph, self._split_refutations(task_id), gone, through)

    def block_clears_itself(self, t: Task) -> bool:
        """Will this BLOCK end with no issuer move — the dispatcher confirming it once its producers pass? Only
        where it names live producers, none of which waits on it (that is the split's order refuted,
        `order_refuted_by`), and one of them is still to finish, or finished after the block, or the block is
        the first on this contract. A repeat block on producers already passed was confirmed again and again,
        each time a paid executor run that blocked once more (critic, 2026-09-27): that block is its issuer's — as one
        whose session's stream is not read clean is (`unread`)."""
        if unread_blocker(self._graph, t.id):
            return False
        ins = [e for e in self._graph.dep_edges() if str(e.to_id) == str(t.id)]
        prods = [p for e in ins if (p := self._graph.get_task(TaskId(str(e.from_id)))) is not None]
        if (not prods or any(p.state in (State.CANCELLING, State.ABANDONED) for p in prods)
                or self.order_refuted_by(t.id)):
            return False
        if any(p.state != State.DONE for p in prods):
            return not self._waits_on_itself(t, prods)
        at = self.log_position(t.id, new_state=State.BLOCKED)
        return (any(self.log_position(p.id, new_state=State.DONE) > at for p in prods)
                or (any(e.provisional for e in ins) and not resolved_on_current_version(self.audit_log(t.id))))

    def _waits_on_itself(self, t: Task, producers: list) -> bool:
        """Do the waits from what `t`'s block names lead back to `t`? A node waits on its unpassed producers and parts;
        one whose question stands at the holder of a node above waits on that node (`climbs_to`)."""
        ahead, seen = {str(p.id) for p in producers if p.state != State.DONE}, set()
        while ahead:
            if str(t.id) in ahead:
                return True
            seen |= ahead
            nodes = [n for i in ahead if (n := self._graph.get_task(TaskId(i))) is not None]
            nexts = [p for e in self._graph.dep_edges() if str(e.to_id) in ahead
                     and (p := self._graph.get_task(TaskId(str(e.from_id)))) is not None]
            nexts += [k for n in nodes for k in self._graph.get_active_children(n.id)]
            ahead = {str(x.id) for x in nexts if x.state not in TERMINAL_STATES}
            ahead |= {str(up.id) for n in nodes if n.state in STANDING and (up := self.climbs_to(n.id)) is not None
                      and up.state not in CAN_BLOCK}
            ahead -= seen
        return False

    def block_lifts_itself(self, t: Task, registered=None) -> bool:
        """Will this BLOCK end with no one's move — `block_clears_itself`, and the issuer's move the system's to make (a
        machine's, `issuer_kind`)? The dispatcher lifts only those; a person's issuer lifts his own by RESOLVE_BLOCK, and
        a reader promising him «it clears by itself» left his seam BLOCKED past its blocker's PASS (ui, 2026-11-26)."""
        return self.block_clears_itself(t) and self.issuer_kind(t.id, registered) == "machine"

    def _refuted_split(self, e) -> Optional[TaskId]:
        """Whose split a refuted wait belongs to: the lowest node both ends sit under — or, where the BLOCK named
        its own ancestor or itself, the blocked node's parent, whose split put it there."""
        def _chain(tid: object) -> list[str]:
            chain, t = [], self._graph.get_task(TaskId(str(tid)))
            while t is not None:
                chain.append(str(t.id))
                t = self._graph.get_task(t.parent_id) if t.parent_id else None
            return chain
        above_consumer = _chain(e.to_id)
        common = next((a for a in _chain(e.from_id) if a in above_consumer), None)
        if common is None or common == str(e.from_id):
            consumer = self._graph.get_task(TaskId(str(e.to_id)))
            return consumer.parent_id if consumer is not None else None
        return TaskId(common)

    def order_refuted_by(self, task_id: TaskId) -> Optional[str]:
        """What this node's own BLOCK names that cannot finish before it, or None. No wait ends it: its issuer
        answers the block (refutes the record, re-issues, closes), or its split's issuer reshapes the split."""
        return "; ".join(self._refutation_line(e) for e in dep_order_refutations(self._graph)
                         if str(e.to_id) == str(task_id)) or None

    # === Projection API (read-only critic input contract) ===

    def project(self, node_id: TaskId) -> str:
        """Read-only markdown projection of a node's decomposition (critic input).

        The unit a semantic critic reasons over: goal + breakdown (subtasks,
        criteria, coverage, seams, ACCEPTED_RISKS) + already-run Solver checks.
        """
        node = self._graph.get_task(node_id)
        if node is None:
            raise ValueError(f"node {node_id} not found")
        node, children = standing_split(self._graph, node)  # critic reasons over the ACTIVE decomposition (§12.6)
        deps = self._graph.dep_edges()
        checks = self.get_checks(node_id)  # one on-demand path (no stale store)
        # Build the typed NodeProjection, then render it at the LLM/API str boundary.
        # …with each part whose split waits on a producer, so the review reads every deferral and its ground (a plan may
        # defer too much: a deferral whose producer's result could not change the split is the plan's defect)
        later = [(c, a) for c in children if (a := (_session_fit(self._graph, c.id) or {}).get("after"))]
        return render_projection(build_projection(node, children, deps, checks)) + (
            "\n\n## Splits deferred until a producer delivers (FM-6's remedy, §8.6)\n" + "\n".join(
                f"- {c.id}: split after {', '.join(a.get('producers') or ())} — {a.get('why', '')}" for c, a in later)
            if later else "")

    # === Actions API (per-role affordances, §11.2) ===

    def execution_admitted(self, task_id: TaskId) -> bool:
        """May this node's children start? — the gate's own answer, for the surfaces that display it.

        On the facade rather than reachable through `_graph`, because a door that reads the engine's
        insides to re-derive a rule is how the three spellings of this question came about in the
        first place (§11.5; probed 2026-09-07 — two of them called a ⊥ review "admitted" while this
        gate was refusing the child in the same second).
        """
        return _execution_admitted(self._graph, self._graph.get_task(task_id))

    def nothing_left(self) -> bool:
        """The goal's end as the engine reads it: there is work, and none of it is still under way — every node settled,
        no verdict or review running, no refuted pass the goal still rests on (`frontier.uncovered`), every passed root's
        result landed. Vacuous on no work, which is a goal not yet stated, never one ended. Read where the mode's hold on
        the project lapses."""
        tasks = self.all_tasks()
        return (bool(tasks) and not open_nodes(self) and not uncovered(self) and not self.joins.joining_nodes()
                and not any(self.claims.validation_in_flight(t.id) or self.claims.review_in_flight(t.id) for t in tasks)
                and not self.joins.roots_owed())

    def joins_until_start(self) -> list[str]:
        """The passed roots whose result is not in the base and which nothing joins while the run is stopped, by a person or
        by a server's hold: its start does (`Dispatcher._rejoin`). One whose join runs now is not among them."""
        return [r for r in self.joins.roots_owed() if r not in self.joins.joining_nodes()] if self.stops.paused() else []

    def parts_outside_the_delivery(self, task) -> set[str]:
        """The active parts a machine's PASS would close this whole without (`validation.parts_outside_the_delivery`)."""
        return _parts_outside_the_delivery(self._graph, self._audit, task)

    def accepted_moves(self, task_id: TaskId) -> int:
        """How many transitions of this node the log has ACCEPTED — changes with every one (Thm 11), which
        neither the generation (a BLOCK and its resolution leave it) nor the entry time (a re-entry
        inside one clock tick) is guaranteed to do."""
        return sum(1 for x in self.audit_log(task_id) if not x.rejected)

    def system_carries_work(self) -> bool:
        """Do the system's own roles carry this project's work — a live node held or issued by a party the system
        moves for, or performed by its sessions (`_machine_holds_a_live_node`), or one a validator runs at: its issuer's
        choice, which starts one with none registered (`validator_chosen`), or a staffed one observing it unasked
        (`observes_by_itself`) — a SOLO chat's seam either way? Not a seam the person issues merely reading «validator»
        by default (`checker`): with none staffed nothing of the system's runs there. Where none does, people hold
        everything and nothing of the system's would run into a refusal."""
        staffed = self.validator_staffed()
        return self._machine_holds_a_live_node() or any(
            self.validator_chosen(t.id) or staffed and self.observes_by_itself(t.id)
            for t in self.all_tasks() if t.state not in TERMINAL_STATES)

    def a_machine_holds(self) -> bool:
        """Does a machine hold (Del) or issue a live node? THE ONE QUESTION THE SYSTEM'S OWN STOPS ASK — an account's, a
        place's, a repeated fault's, a stream's left unread: where one does, nobody can make its moves while that lasts;
        where none does, the trouble is the one node's whose session met it (§12.5: an escalation cascades nothing). Hands
        are no such machine, nor a validator chosen or observing: their node's holder or issuer has his moves."""
        return any(self.system_moves_for(t.assignee) or self.system_moves_for(self._graph.issuer_of(t.id))
                   for t in self.all_tasks() if t.state not in TERMINAL_STATES)

    def _lands_on(self, node_id):
        """Where a limit, a refused account or a dead place lands: None, the project's stop — or the node that met it."""
        return None if self.a_machine_holds() else functools.partial(self.parking.refused, node_id)

    def place_down(self, place: str, why: str, node_id=None) -> None:
        """An execution place met down outside a model call, by a round of `node_id` or, None, by a party's own verb, whose
        answer says it."""
        self.stops.stop_for_the_place(place, why, self._lands_on(node_id))

    def _machine_holds_a_live_node(self) -> bool:
        """A live node held or issued by a machine, or one its holder had the system's sessions perform (`hands_at`).
        The person's own moves are never the system's (§10.1). A node the standing agent's name issues counts too where the
        project's own validator observes its deliveries by itself and no person carries its work; worked in its holder's
        chat (`held_in_chat`), the person's agent carries it and its check is that agent's call. It decides the clock's
        frame and the page's switch (`system_carries_work`), never the system's own stops (`a_machine_holds`) nor what a
        server's start holds: that asks nothing (`runtime.Held`)."""
        me = str(_config_agent_id())
        # …a scope's instrument checks no one's seam outside it
        checks = self.workforce.has_an_instrument() and not _mode_scopes(self._graph)
        return self.a_machine_holds() or any(
                   hands_at(self._graph, t) or checks and str(self._graph.issuer_of(t.id)) == me and not _held_in_chat(self._graph, t)
                   and _observes_by_itself(self._graph, t)
                   for t in self.all_tasks() if t.state not in TERMINAL_STATES)

    def issuer_kind(self, task_id: TaskId, registered=None) -> str:
        """`validation.party_kind` of this node's issuer — who makes its issuer moves (machine / person), over the dispatcher's registry when given, else the roster it published."""
        return party_kind(self._graph, str(self._graph.issuer_of(task_id)),
                          self.workforce.roster() if registered is None else registered)

    def mode_holder(self, node, role: Optional[str]) -> Optional[str]:
        """Who a move on `node` is locked to when no door may take it — the machine holding `role` there
        ("issuer": the node's issuer; "split": its Del), "system" for one the mode hands to no named machine — or None:
        the door admits it. THE LOCK: the doors refuse by it (`tools_llm._mode_lock`), and every surface that offers
        a move reads it, so none offers what the door then refuses. Locked only where the system does make that role's
        moves (`party_kind`): a role a person holds, or the system party holds for one, is at his own door (§10.4:
        «oversight at the level above») — a lock there leaves its owner no move (Inv-8)."""
        t = self._graph.get_task(TaskId(node)) if node and role else None
        if role is None:
            # …the roster names no node: it is the system's while it staffs a goal it accepts for the person (§10.1)
            return SYSTEM if any(is_auto_root(self._graph, r) for r in self.all_tasks() if r.parent_id is None) else None
        who = self._holder(t, role) if t is not None else None
        if who is None or str(who) in {*PERSONS_NAMES, SYSTEM}:
            return None
        # …a name no roster reads as a machine is a person's, the roster unpublished or not: his door is never shut on a guess
        return (str(who) if AgentId(who) in self.workforce.executor_pool()
                or party_kind(self._graph, str(who), self._graph.roster) == "machine" else None)

    def mover(self, node, role: Optional[str]) -> Optional[str]:
        """Who makes a move on `node` without being asked — the party it is locked to (`mode_holder`), or the system party
        where it issues for the person, his door open beside it — or None: it waits on its owner."""
        issues = (node and role == "issuer" and self._systems_over(node) and not self.held_above(node)
                  and not self.check_waits_on(node, PERSON))
        return SYSTEM if issues else self.mode_holder(node, role)

    def owner_of(self, node, role: Optional[str]) -> Optional[str]:
        """The party a door takes a move on `node` from: its issuer for the issuer's — the person over the system party
        acting for him (`persons_over`) —, its Del for the split's."""
        t = self._graph.get_task(TaskId(node)) if node else None
        return None if t is None or role is None else persons_over(self._holder(t, role))

    def _holder(self, t: Task, role: str) -> Optional[AgentId]:
        """Who holds `role` on `t` as recorded — its issuer for the issuer's, its Del for the split's."""
        return self._graph.issuer_of(t.id) if role == "issuer" else t.assignee

    def offer(self, *moves: Move, sep: str = ", or ", lead: str = "") -> str:
        """THE ONE WAY A SENTENCE OFFERS A MOVE: the words of each move the door takes (after `lead`), and for those the
        mode holds, whose they are and that they are made without the asker (`moves.door_holder`, the doors' own
        lock). Prose that named its moves by hand offered the customer refused ones three times over (critics over
        9853468 and 25faf94). A move the system never makes (`Move.unmade`) is not said to be made: it has no mover there.
        A reopen R′'s gate shuts is said refused, with the gate's own words (`reopen_refusal`): offered under "if it is
        not consumed", it sent the reader to a reopen the verb then refused."""
        free, held, shut = [], {}, []
        for m in moves:
            if m.verb == "reopen" and self._graph.get_task(TaskId(m.node)) is not None \
                    and (why := self.reopen_refusal(TaskId(m.node))):
                shut.append(f"a reopen of '{m.node}' is refused: {why.rstrip('.')}")
            elif (h := door_holder(self, m.verb, m.node, m.signal)) is None:
                free.append(m.say)
            else:
                held.setdefault((h, m.unmade), {}).setdefault(f"{m.signal or m.verb} on '{m.node}'", None)
        notes = [f"{', '.join(v)} {'is' if len(v) == 1 else 'are'} {h}'s, a machine's role the system moves (§10.4) "
                 f"— the door refuses {'it' if len(v) == 1 else 'them'} from anyone else, "
                 + (f"and nothing in the system makes {'it' if len(v) == 1 else 'them'}: no party holds this move "
                    f"here" if unmade else
                    f"so {'it is' if len(v) == 1 else 'they are'} made without you") for (h, unmade), v in held.items()]
        return "; ".join(([lead + sep.join(free)] if free else []) + notes + shut)

    def holder_signs(self, task_id: TaskId) -> bool:
        """Is this node's verdict its HOLDER's to sign on the observation? Under a mode, where its issuer is one the
        system makes no moves for — the person, or an agent under its own name — the verdict is its decision, not the
        instrument's: the issuer decides, the validator observes (the author, 2026-09-27). The instrument still runs and
        records. The system party's and its executors' are the system's to sign."""
        return not self.system_moves_for(self._graph.issuer_of(task_id))

    def validated_by_instrument(self, task_id: TaskId) -> bool:
        """Will a registered instrument validate this node's delivery without being asked?

        Two facts, and both live here: an instrument is published to the graph (the dispatcher does
        it each round), and the node's ISSUER is automated — a person's node is validated FOR them and
        then waits for their signature, so only an automated issuer makes the instrument's verdict
        the signal too. Asked as one question because every surface that answers "wait" or "act"
        needs the same one, and a door that composed it for itself would reach past this object into
        the graph (and, in its first spelling, into the delegation layer the layer gate forbids it).
        """
        task = self._graph.get_task(task_id)
        return (task is not None and self.workforce.has_an_instrument() and not outside_the_scopes(self._graph, task)
                and self.issuer_kind(task_id) == "machine")

    def record_session_fit(self, task_id: TaskId, volume: str, fits: Optional[bool],
                           after: Optional[dict] = None, own_split: bool = False) -> None:
        """The decomposer's count of a node's work and its judgement that one executor session builds and
        checks it — kept beside the contract, not in it: a changed estimate is not a revision (Inv-1). `after`
        ({producers, why}) defers its split until those parts' results stand (FM-6's remedy, §8.6): a node whose split
        waits is not a leaf, so its split is owed. Refused unless every producer it names is a ground the split can
        wait on (`deferral_refused`), its lift naming one or splitting now (§12.16 (ii)); a record already standing
        on the same producers is the same fixing read back (its reason re-worded by a fold), not a new one.
        `own_split`: the node's own split recording its count as a whole — the deferral its parent's plan declared is
        used, not rewritten, so it is kept as `declared_after` for the parent's review to read as it was (`review_read`);
        only the parent's plan, listing the node, sets or clears it."""
        old = _session_fit(self._graph, task_id) or {}
        if after and (old.get("after") or {}).get("producers") != after.get("producers") and (
                why := _deferral_refused(self._graph, task_id, after)):
            raise ValueError(why)
        declared = (old.get("after") or old.get("declared_after")) if own_split and not after else None
        self._storage.store_setting(f"{SESSION_FIT}{task_id}", json.dumps(
            {"volume": volume, "fits": False if after else fits} | ({"after": after} if after else {})
            | ({"declared_after": declared} if declared else {})))
        # …and its deferral is a part of its parent's plan, read by the parent's review (`review_read`)
        if (t := self._graph.get_task(task_id)) is not None:
            retire_if_moved(self._graph, t.parent_id, unstamped=False)

    def split_waits_on(self, task_id: TaskId, *, standing: bool = False) -> list[str]:
        """The parts this node's deferred split waits on whose results do not yet stand (`validation.split_waits_on`);
        `standing`: every part it names, the results in or not (`validation.split_after`)."""
        t = self._graph.get_task(task_id)
        return [] if t is None else _split_after(self._graph, t) if standing else _split_waits_on(self._graph, t)

    def record_seam_claim(self, task_id: TaskId, claim: dict) -> None:
        """The decomposer's claim of what a part's work touches — the files it `writes`, the parts whose code its probes
        `runs`, and, per producer, what its work `reads` of it — kept beside the contract like the session fit: it is
        the split's statement of what its Dep edges carry (form item (4), reported, never gated, §20.10), and a plan read
        back without it is checked blind (`decompose.seams`)."""
        self._storage.store_setting(f"seam_claim:{task_id}", json.dumps({**claim, "probes": self._probes_of(task_id)}))

    def seam_claim(self, task_id: TaskId) -> dict:
        """The recorded claim for a part, or {} — never validated. `runs` speaks of the probes it was written beside: a
        revision of the part's criteria by any door leaves it unsaid rather than stale (critic over the seam claim)."""
        try:
            got = json.loads(self._storage.get_setting(f"seam_claim:{task_id}") or "{}")
        except (ValueError, TypeError):
            return {}
        if got.pop("probes", None) != self._probes_of(task_id):
            got.pop("runs", None)
        return got

    def _probes_of(self, task_id: TaskId) -> list:
        t = self._graph.get_task(task_id)
        return [] if t is None else [[c.name, [p.command or p.procedure for p in c.check or ()]] for c in t.spec.criteria
                                     if not c.depends_on]

    def held_in_chat(self, task_id: TaskId) -> bool:
        """Is this node the person's agent's own, worked in its chat (`validation.held_in_chat`)?"""
        t = self._graph.get_task(task_id)
        return t is not None and _held_in_chat(self._graph, t)

    def set_checker(self, task_id: TaskId, checker: str, author: AgentId, said: str, on_his_page: bool = False) -> list:
        """Who checks `task_id`'s deliveries — "self", its issuer, or "validator", the instrument, its PASS then standing
        on that record: the issuer's appointment (§10.2) — at a node the person issues, a seam too (`his_check`): §10.3
        asks there only that the check is not the executor's, and no executor appoints it, the author being its issuer;
        elsewhere where no seam owes the instrument. The signature his either way; his words with it, where given, heard over
        the goal. At a node the person issues his agent signs as his name too, and may be its executor: his check moves
        away from the validator only `on_his_page`, his own act; to it from anywhere. Or a party by name
        (`checker_refused`: never its executor), whose record his PASS then waits on (`named_checker`). The ids whose
        issuer chose the validator."""
        if (t := self._graph.get_task(task_id)) is None:
            raise ValueError(f"task {task_id} not found")
        if not signs_as(self._graph.issuer_of(task_id), author):
            raise ValueError(f"'{author}' is not the issuer of {task_id}: who checks it is its issuer's choice — "
                             f"'{self._graph.issuer_of(task_id)}' (§10.2)")
        if t.state in TERMINAL_STATES:
            raise ValueError(f"{task_id} is settled ({t.state.name}): its verdict stands (§12.14), and who checks it is "
                             f"appointed for a delivery still to be checked — reopen it to have it checked anew")
        if (why := _checker_refused(self._graph, t, checker)) is not None:
            raise ValueError(f"not a checker of {task_id}: {why} — one of {', '.join(_checker_choices(self._graph, t))}")
        if checker != "validator" and not on_his_page and _his_check(self._graph, t) is not None:
            raise ValueError(f"{task_id} is a seam the person issues: the validator stops checking it only on his page — "
                             f"his own act; his name on a connection is his agent's too, and may be the executor's (§10.3)")
        at = _scope_at(self._graph, t)
        if _his_check(self._graph, t) is None:
            # …a validator starts at an owed node by itself only where one is staffed and reaches it; elsewhere only a
            # choice starts it, so the choice is the issuer's
            if (why := _owed_observer(self._graph, t)) is not None and self._observed_unchosen(t):
                raise ValueError(f"the validator checks every delivery of {task_id}, not its issuer's to choose: {why}")
        # …and no checker appointed past a FAIL binding this delivery — whoever recorded it, an appointee or the observer
        # the mode owes where none was appointed: the PASS gate reads it as that criterion's value (Inv-2), and a new
        # checker would sign over it, the first appointment no less than a change of one
        if (bound := observation_blocker(self._graph, t, self._audit) or {}).get("kind") == "observed_fail":
            raise ValueError(f"who checks {task_id} does not change over a FAIL standing on its delivery: "
                             f"{bound['why']}. Its lift: {bound['opens_with']} (§12.16 (ii))")
        self._record_checker(task_id, checker, author, said)
        # …and on a delivery awaiting its verdict the verdict's place is re-decided under the new appointment, as each
        # record's was when it landed (`of_record`): the appointee's standing record takes it, another's leaves it for
        # the ledger beside; a record of an earlier round, which a rework still reads, is left
        if t.state == State.VALIDATING:
            seated, prior = _of_record_now(self._graph, self._audit, t), self.get_exec_verdict(task_id)
            if seated != prior and (seated is not None or stamped_with(prior, generation_of_task(t))):
                self._storage.store_exec_verdict(task_id, json.dumps(seated, default=str) if seated else "")
        held = self.validators_chosen()
        # …heard over the top of the mode it lies under — its scope's, in a shared graph — where his words are read
        if at is not None:
            self.hear(at[1].id, "checker", said, node=str(task_id), checker=checker)
        return held

    def set_runs(self, task_id: TaskId, runs: str, author: AgentId, said: str = "", on_his_page: bool = False) -> None:
        """What a validation of `task_id` runs besides its own procedure — `EVERY_SETTLED`, the settled checks of the whole
        plan (a landing's: `validation.landing_procedure`), or `ITS_OWN`: its issuer's, as who checks it is (§10.2), on
        the record with its author, words and place in the log (Thm 11). Taken only while no consent to the version in
        force stands: what decides a delivery is part of what its executor consents to (Inv-1). At a seam the person issues
        it is lifted only on his page, as his validator is (`set_checker`)."""
        if (t := self._graph.get_task(task_id)) is None:
            raise ValueError(f"task {task_id} not found")
        if not signs_as(self._graph.issuer_of(task_id), author):
            raise ValueError(f"'{author}' is not the issuer of {task_id}: what its check runs is its issuer's choice — "
                             f"'{self._graph.issuer_of(task_id)}' (§10.2)")
        if runs not in (EVERY_SETTLED, ITS_OWN):
            raise ValueError(f"'{runs}' names nothing a validation runs — one of '{EVERY_SETTLED}', '{ITS_OWN}'")
        if runs == ITS_OWN and not on_his_page and _his_check(self._graph, t) is not None:
            raise ValueError(f"{task_id} is a seam the person issues: its landing's checks are lifted only on his page")
        key = _landing_key(task_id)
        with self._storage.one_write:       # …no ACCEPT lands between the log read and the choice written
            if consented_on_current_version(self._audit.get_entries(task_id)):
                raise ValueError(f"{task_id} is {self._graph.get_state(task_id).name}, its version in force consented to: "
                                 f"what decides its delivery is fixed before that consent (Inv-1) — revise it (`revise`), "
                                 f"and say what its check runs before the new version is accepted")
            self._storage.swap_settings(lambda get: {key: json.dumps([*json.loads(get(key) or "[]"), {
                "log_at": len(self._audit), "by": str(author), "runs": runs, "said": str(said or "").strip(),
                "at": datetime.now().isoformat()}])})

    def _record_checker(self, task_id, checker: str, author, said: str) -> None:
        """The issuer's choice of who checks `task_id`, on the record with its author, words or none, time and place in the
        signal log (Thm 11) — one write, and the only one: every reading of who checks is read off these records."""
        made = self.checker_choices(task_id)
        made.append({"log_at": len(self._audit), "by": str(author), "checker": checker, "said": str(said or "").strip(),
                     "at": datetime.now().isoformat()})
        self._storage.store_critique(checker_choices_key(task_id), json.dumps(made))

    def validators_chosen(self) -> list:
        """The ids of the nodes whose issuer chose the validator to check them (`set_checker`): each node's latest
        recorded choice, and for a node chosen before records were kept, the older chosen-set setting."""
        recorded = {k[len(checker_choices_key("")):]: json.loads(v)[-1]["checker"]
                    for k, v in self._storage.critiques_under(checker_choices_key("")).items() if json.loads(v)}
        legacy = [i for i in json.loads(self._storage.get_setting(VALIDATOR_CHOSEN) or "[]") if i not in recorded]
        return legacy + sorted(i for i, c in recorded.items() if c == "validator")

    def checker_choices(self, task_id) -> list:
        """[{log_at, by, checker, said, at}] its issuer's choices of who checks `task_id`, oldest first (`set_checker`)."""
        return json.loads(self._storage.get_critique(checker_choices_key(task_id)) or "[]")

    def _observed_unchosen(self, t: Task) -> bool:
        """With no choice made, does a staffed validator observe this node's deliveries by itself?"""
        return (self.validator_staffed() and not outside_the_scopes(self._graph, t)
                and _owed_observer(self._graph, t) is not None)

    def validator_chosen(self, task_id) -> bool:
        """Did its issuer choose the validator to check this node (`validation.validator_chosen`)? The choice alone
        starts it on each delivery, with none registered too (`validate.STANDALONE`)."""
        t = self._graph.get_task(TaskId(str(task_id)))
        return t is not None and _validator_chosen(self._graph, t)

    def validator_staffed(self) -> bool:
        """Is there a validator to observe this project's deliveries — one registered, or the system's own sessions run
        here (an executor of this project), which start a fresh one on the system's model as they start their own?"""
        return self.workforce.has_an_instrument() or bool(self.workforce.executor_pool())

    def persons_seam(self, task_id) -> bool:
        """Is this node a seam the person issues, the validator owed at it by his check (`validation.persons_seam`)?"""
        return _persons_seam(self._graph, self._graph.get_task(TaskId(str(task_id))))

    def executed_by_a_human(self, task_id) -> bool:
        """Was this node's Del a human when it was handed to it (`validation.executed_by_a_human`)?"""
        return _executed_by_a_human(self._graph, self._graph.get_task(TaskId(str(task_id))))

    def staffs_his_seam(self, task_id) -> Optional[str]:
        """The lift where `task_id` is a seam the person issues and no validator is staffed to observe it — None
        elsewhere: said at its issue and its delivery, so the check his word owes it is not found missing at his PASS."""
        return None if not self.persons_seam(task_id) or self.validator_staffed() or self.validator_chosen(
            task_id) else STAFF_HIS_SEAMS.replace(
            "<project>", self.project_name or "project")

    def checker_choosable(self, task_id: TaskId) -> bool:
        """Is who checks this node its issuer's to choose — no staffed validator observing it unchosen — or a node the
        person issues, whose check is his appointment at a seam too (`set_checker`)?"""
        t = self._graph.get_task(task_id)
        return t is not None and (_his_check(self._graph, t) is not None or not self._observed_unchosen(t))

    def checker_choices_now(self, task_id: TaskId) -> list:
        """Who its issuer may appoint to check this node now (`validation.checker_choices`)."""
        t = self._graph.get_task(task_id)
        return _checker_choices(self._graph, t) if t is not None else []

    def named_checker(self, task_id: TaskId) -> Optional[str]:
        """The party its issuer named to check this node, or None (`validation.named_checker`)."""
        return _named_checker(self._graph, self._graph.get_task(TaskId(str(task_id))))

    def appointee(self, task_id: TaskId) -> Optional[str]:
        """Who its issuer appointed to check this node — a party by name, "validator" or "self" —, or None
        (`validation.appointee`)."""
        return _appointee(self._graph, self._graph.get_task(TaskId(str(task_id))))

    def instrument_checks(self, task_id: TaskId) -> bool:
        """Is the instrument the check here — appointed, or no one is (`appointee`)? Where a party or its issuer himself
        is, the move is theirs, and an instrument run there is evidence beside it: no wait, nothing to dispatch."""
        return self.appointee(task_id) in (None, "validator")

    def fails_beside(self, task_id: TaskId) -> str:
        """The FAILs standing beside the verdict of record (`others_records`), said for the one who signs — "" where none:
        a PASS over them overrules them, and an overrule is never silent."""
        fails = [r for r in self.others_records(task_id) if str(r.get("verdict")) == Verdict.FAIL]
        return "" if not fails else (
            "beside the check its issuer appointed, " + "; ".join(
                f"{r.get('validator')} recorded FAIL on {', '.join(map(str, r.get('failed_criteria') or ['its verdict']))}"
                for r in fails) + f" — evidence, not that check: a PASS here is signed over it, and "
            f"`get_verdict(task_id={task_id})` shows it under `others`")

    def others_records(self, task_id: TaskId) -> list:
        """The standing records beside the verdict of record where a checker is appointed (`validation.others_records`)."""
        return _others_records(self._graph, self._audit, self._graph.get_task(TaskId(str(task_id))))

    def checker(self, task_id: TaskId, staffed: Optional[bool] = None) -> str:
        """Who checks this node's deliveries, read off the gates its PASS meets: the party its issuer named, its PASS
        waiting for that party's record (`named_checker`); "validator" where a staffed one observes
        each by itself, and at a seam the person issues whose check he gave it, its PASS waiting for it staffed or not
        (`persons_seam`);
        "independent" at a seam none observes — the PASS needs a verdict not the executor's (`validate_result`, or the
        issuer's own record, §10.3); else "self", its holder's self-check closing it."""
        t = self._graph.get_task(task_id)
        if t is None:
            return "self"
        # …at a node whose check is appointed — his appointment or its default, a named party — the one the gate and the
        # verdict read (`appointee`): a page reading «independent» where he checks it himself showed the wrong decider
        if (who := self.appointee(task_id)) is not None:
            return who
        return ("validator" if _persons_seam(self._graph, t) or _validator_chosen(self._graph, t) or (
            self.validator_staffed() if staffed is None else staffed) and self.observes_by_itself(task_id)
                else "independent" if self._graph.is_public(t) else "self")

    def observed_here(self, task_id: TaskId) -> bool:
        """Does the instrument observe this node's deliveries (`validation.observed_here`)?"""
        t = self._graph.get_task(task_id)
        return t is not None and _observed_here(self._graph, t)

    def outside_the_scopes(self, task_id: TaskId) -> bool:
        """Does this node lie outside every mode scope of a project with none (`validation.outside_the_scopes`)?"""
        t = self._graph.get_task(task_id)
        return t is not None and outside_the_scopes(self._graph, t)

    def observes_by_itself(self, task_id: TaskId) -> bool:
        """Does the instrument observe this node's deliveries unasked (`validation.observes_by_itself`)?"""
        t = self._graph.get_task(task_id)
        return t is not None and _observes_by_itself(self._graph, t)

    def scope_top(self, task_id: TaskId) -> Optional[Task]:
        """The top of the one-session scope this node lies in, or None (`validation.scope_top`)."""
        t = self._graph.get_task(task_id)
        return _scope_top(self._graph, t) if t is not None else None

    def lands(self, task_id: TaskId) -> bool:
        """Is this node a landing (`set_runs`)?"""
        return _landing_on(self._graph, self._graph.get_task(task_id)) is not None

    def parts_procedure(self, task_id: TaskId) -> dict:
        """{criterion: the pinned procedure of the DONE parts mapped to it} a validation of this node also runs
        over its delivered result (`validation.parts_procedure`)."""
        t = self._graph.get_task(task_id)
        return _parts_procedure(self._graph, t, self._audit) if t is not None else {}

    def validation_procedure(self, task_id: TaskId) -> tuple:
        """Every criterion whose pinned probes a validation of this node runs: its own, then its parts'."""
        t = self._graph.get_task(task_id)
        return _settled_procedure(self._graph, t, self._audit) if t is not None else ()

    def scope_members(self, top_id: TaskId) -> list[Task]:
        """The scope's nodes top-down, its top first (`validation.scope_members`)."""
        t = self._graph.get_task(top_id)
        return _scope_members(self._graph, t) if t is not None else []

    def note_failed_through_parts(self, task_id: TaskId, through: dict) -> None:
        """Record, for the FAIL just signed on this whole, which of its cited criteria it carries only through
        parts that failed ({criterion: [parts]}) — keyed to the generation that FAIL opened, so a later FAIL of
        any other origin is never read as one of these."""
        t = self._graph.get_task(task_id)
        ledger_write(self._storage, task_id, FAILED_THROUGH_PARTS,
                     {"generation": list(generation_of_task(t)), "through": through})

    def failed_through_parts(self, task_id: TaskId) -> dict:
        """{criterion: [parts]} the standing FAIL of this whole cited only through its failed parts, or {}."""
        t, rec = self._graph.get_task(task_id), ledger_read(self._storage, task_id, FAILED_THROUGH_PARTS)
        return dict(rec["through"]) if t is not None and rec and rec.get("generation") == list(
            generation_of_task(t)) else {}

    def split_owed(self, task_id: TaskId) -> Optional[dict]:
        """Why this childless node's split is owed before its work is a leaf's, or None (`validation.split_owed`)."""
        t = self._graph.get_task(task_id)
        return _split_owed(self._graph, t) if t is not None else None

    def del_for(self, parent_id: Optional[TaskId]) -> Optional[AgentId]:
        """Del of a node about to be issued under `parent_id` (None: the root), by default (`del_at`) — or None: the
        caller's own default stands. Inside a mode scope's top, its holder, Del(top)
        as the top's ASSIGN installed it: the standing agent read there sent every node of the stream elsewhere."""
        parent = self._graph.get_task(parent_id) if parent_id else None
        if parent is not None and (scoped := _scope_at(self._graph, parent)) is not None:
            return AgentId(scoped[1].assignee)
        return self.del_at(0 if parent is None else _depth_of(self._graph, parent.id) + 1,
                           parent.assignee if parent is not None else None)

    def del_by_mode(self, parent_id: Optional[str], asked: Optional[str], task_id: Optional[str] = None) -> AgentId:
        """Del of a node about to be issued or handed on (`task_id`): the one its issuer named, else its default
        (`del_for`). Asked where a packet enters by a node's making (`create_task`, `decompose`), and of every act that
        hands a standing one on (`_refuse_before_the_queue`).

        Under any record or none, a goal's holder is
        whoever its go names, and a part's whoever its parent's holder names (§10.1: Del names the role's holder; §10.4:
        switching is who occupies it) — but under a node the system moves for, only one of this project's other executors
        (`seam_keepers`): an executor under itself would verify its own work with no validator between (§10.3), so the
        system's split is a seam by its own rule, and a name that contradicts it is REFUSED (a ValueError the verbs return
        as a refusal). Inside a mode scope's top, its holder's. Never one of the system's own names, which execute nothing
        (`validation.no_holder_refusal`)."""
        if why := no_holder_refusal(asked):
            raise ValueError(why)
        parent = self._graph.get_task(TaskId(parent_id)) if parent_id else None
        scope = self.scope_at(parent_id) if parent is not None else None
        if asked and scope is None and (parent is None or not self.system_moves_for(parent.assignee)):
            return AgentId(asked)
        want = self.del_for(TaskId(parent_id) if parent_id else None)
        if want is None:
            return AgentId(asked or caller_id())
        if not asked or str(asked) == str(want):
            return want
        if scope is not None:
            raise ValueError(f"'{parent_id}' lies under {scope['top']}, a seam the person issued to {want}, who works it in its "
                             f"own chat: every node there is its holder's, {want}'s — given to {asked}, it would be a seam "
                             f"inside one holder's work (§10.3). Leave `assignee` out, or name {want}")
        keepers = [str(a) for a in self.seam_keepers(parent.assignee, TaskId(task_id) if task_id else None)]
        # …a name outside the system is a seam too, a machine's split handing work to a party of its own (§10.4); refused
        # are the parent's own Del (an executor under itself, no validator between, §10.3), a child's, and the person
        if str(asked) in keepers or str(asked) not in {str(parent.assignee), *PERSONS_NAMES, *(
                str(k.assignee) for k in self._graph.get_active_children(TaskId(task_id)) if task_id)}:
            return AgentId(asked)
        # the lift is the caller's own (§12.16 (ii)), and `reassign` takes a name it cannot leave out (critic round 10)
        raise ValueError(
            f"'{parent_id}' is held by {parent.assignee}, whose parts the system issues, each to one of this project's "
            f"executors other than its parent's — given to {asked}, it would not be a seam (§10.3). Name one of them "
            f"({', '.join(keepers) or 'none registered'}), or — where the name is optional — leave `assignee` out.")

    def seam_keepers(self, parent_del: Optional[AgentId], task_id: Optional[TaskId] = None) -> list[AgentId]:
        """THE ONE RULE for who may hold a node the system executes: this project's executors but the parent's Del and
        any of the node's own children's Del — else the node, or its child, would verify its own work (§10.3). Asked by
        every door that names a holder: the re-issue, the user's `reassign`, a build's issue."""
        kids = {str(k.assignee) for k in self._graph.get_active_children(task_id)} if task_id else set()
        return [a for a in self.workforce.executor_pool()
                if (parent_del is None or str(a) != str(parent_del)) and str(a) not in kids]

    def del_at(self, depth: int, parent_del: Optional[AgentId]) -> Optional[AgentId]:
        """Who holds a node not issued yet, under a parent held by `parent_del` that may not exist either (the
        decomposition verb issues a root and its parts in one build), where the go or the parent's holder names no one —
        None: the caller's own default. Read off who holds its parent, never off a record or the depth: of a node the
        system moves for, one of the project's other executors (`seam_keepers`: an executor under itself would verify
        its own work with no validator between, §10.3); of anyone else's node, his own — his split is his (§10.1). A
        goal stands under its plan's author (`depth` 0): one the system's planner wrote is the system party's
        (`tools_llm._the_goals_holder`), so one of the executors holds it."""
        if not self.system_moves_for(parent_del):
            return AgentId(parent_del) if parent_del is not None else None
        if not (pool := self.seam_keepers(parent_del)):
            if depth:
                return None              # …no other executor to make a seam of it: the part is named, or its holder's own
            raise ValueError("the system's planner wrote the plan, so the goal is the system's, but no registered "
                             "executor of this project can take it. Register one (`register_agent(agent_id=<id>, "
                             "kind=llm-executor, workdir=<workdir>)` in this project), or name its holder.")
        return pool[0]

    def system_moves_for(self, party) -> bool:
        """Does the system make `party`'s moves — the system party, or a role it drives (`party_kind` over the roster,
        or an executor registered for it to start)? A person, or an agent working under its own name, moves himself:
        the system splits, answers and signs nothing of his (§10.1: Del names the role's holder)."""
        return (str(party) == SYSTEM or self.workforce.is_system_executor(str(party))
                or party_kind(self._graph, str(party), self.workforce.roster()) == "machine")

    def now(self) -> float:
        """This engine's clock reading — the ClockPort's, never the wall's.

        Published because callers that WAIT need it and were reaching into `_clock` to get it: a
        fake-clock host must not be made to sit through a real wait just because a door asked the
        wrong object.
        """
        return self._clock.now()

    def unmet_producers(self, task_id: TaskId) -> list[str]:
        """The nodes this one consumes that have not passed — the reason it cannot start yet.

        §12.4 admits ACCEPT from OFFERED whatever the seams say, and the engine is not narrower than
        the canon: taking a node is allowed. What the frontier knew and the ACCEPT reply did not was
        that the work cannot begin — so a graph showed EXECUTING for nodes provably unable to run
        (CLI door, 2026-09-02). One owner for the question the frontier already asks.
        """
        # The id is compared and looked up as a STRING: a malformed edge that carried a list once
        # reached the DAG check and raised `unhashable type` inside the protocol step (2026-09-02).
        # The door refuses that value now, and a read is still not the place to fall over it.
        return [f for f in self.producers_awaited(task_id) if not settled_positive(self._graph.get_task(TaskId(f)))]

    def say_once(self, key: str) -> bool:
        """True the FIRST time this key is asked about, False afterwards — for a line that must be
        said once per node rather than once per poll.

        Owned here because the callers are not one object: the dispatcher has its own bag for its own
        notices, and a free function that needed the same thing duck-typed a private attribute onto
        this engine — which both instruments caught in the same run.
        """
        if key in self._said_once:
            return False
        self._said_once.add(key)
        return True

    def refusal_of(self, task_id: TaskId, signal: Signal, entry=None) -> SignalOutcome:
        """The system's answer to a transition that moved nothing — ONE record, every door.

        The kinds are not decoration: a signal the STATE does not admit, a signal it admits whose
        transition GUARD said no, and a signal a RULE above the FSM refused (the seam's verdict, the
        AND over children, the plan gate) are three different facts, and a caller who cannot tell
        them apart cannot tell "wrong button" from "not yet" from "not yours". The log's own entry
        is preferred when it carries the reason, because that is the sentence the engine already
        wrote for this exact attempt."""
        st = self._graph.get_state(task_id)
        _admits = [s for s in self.available_actions(task_id)]
        # THE KIND IS STRUCTURAL, AND IT IS NOT READ OFF THE SENTENCE. It used to be: an entry with
        # any error at all became `rule` whenever the state admitted the signal — so a GUARD refusal
        # that came back through the door, carrying the guard's own sentence, was relabelled `rule`
        # on the way. Probed 2026-09-07 on ASSIGN over a live node: `refusal_of(...)` called directly
        # said `guard`, and the identical refusal through `signal` said `rule`, both under the very
        # words "its transition GUARD refused it". The kind flipped on a round trip — the one
        # distinction this docstring says a caller needs.
        # The discriminator is where the refusal came FROM, and `loop.py` knows it exactly: a
        # `ValidationError` out of `validate_signal` (a rule above the FSM) or a `transition` that
        # returned None (the FSM itself). What the log carries of the second is authored by ONE
        # function, `not_admissible_here` — so an error equal to what it would say IS the FSM path,
        # and anything else is the rule layer. Which also removes the reason the drift was possible:
        # both FSM sentences were hand-copied here, a second implementation of a rule that already
        # had an owner.
        # A NODE THAT IS NOT THERE STILL OWES A SENTENCE. With no state there is no FSM sentence to
        # borrow, and an earlier spelling of this let `_why` fall through as None — so a typo'd id
        # on any door answered `{"accepted": false, "error": "", "refused_by": "state"}`: the exact
        # silence this function exists to prevent, in the most ordinary way to reach it.
        _fsm_said = (not_admissible_here(signal, st) if st is not None else
                     f"{signal.name} moved nothing: there is no task '{task_id}' in this project "
                     f"(check the id, and `project` — every verb takes one, and a graph you are not "
                     f"pointed at looks exactly like an empty one).")
        _why = entry.error if entry is not None else None
        if _why and _why != _fsm_said:
            kind = "rule"
        else:
            kind = "guard" if (st is not None and signal in _admits) else "state"
            _why = _fsm_said or _why
        # …a PASS waiting on an observation no validator will now make: its lift is said as the other surfaces say it
        if kind == "rule" and signal == Signal.PASS and (over := self._unobserved_over_a_bottom(task_id, _why)):
            return SignalOutcome(task_id=task_id, signal=signal, accepted=False, from_state=st,
                                 refusal=Refusal(kind=kind, why=over[0], route=over[1]))
        return SignalOutcome(task_id=task_id, signal=signal, accepted=False, from_state=st,
                             refusal=Refusal(kind=kind, why=_why))

    def _unobserved_over_a_bottom(self, task_id, said: str) -> Optional[tuple]:
        """(why, route) for a PASS the observation gate refused (`observation_refusal`, kind `unobserved`) on a delivery
        whose ⊥ is recorded: its gate's own reason, and in place of «wait for the validator», which no run answers now
        (`validation_spent`), the moves `undecided_moves` names. None elsewhere."""
        t = self._graph.get_task(task_id)
        ob = observation_blocker(self._graph, t, self._audit) if t is not None else None
        if not ob or ob["kind"] != "unobserved" or not self.validation_spent(task_id) \
                or not str(said).startswith(observation_refusal(task_id, ob)):
            return None
        return (f"cannot PASS {task_id}: {ob['why']}.",
                f"Its ⊥ on this delivery is recorded, so no validator run is asked of it again. Its delivery is "
                f"{self.undecided_said(task_id)} — {self.undecided_moves(task_id)}.")

    def refusal_for(self, task_id: TaskId, signal: Signal, signer: Optional[AgentId] = None,
                    spec: Optional[Spec] = None, graph: Optional[Graph] = None) -> Optional[Refusal]:
        """Would this signal be refused here, and why — the machine's own answer, asked without sending (§12.16 (ii)
        names a refusal by the requirement it operationalizes). ONE dry run over the gate the loop runs: the state, the
        rules above the FSM (`rule_refusal`), the signer (`signer_refusal`), the transition's guard. A surface that
        lists moves reads this and writes no rule again (ortho audit, D-F1: four hand mirrors offered refused moves).

        The payload is what a caller would send to make the move at all — a live deadline and the standing contract on
        an ASSIGN, a criterion of the contract on a FAIL — so what comes back is a refusal of the MOVE, not of an empty
        message. `signer` None asks as the party the move belongs to; `spec`, an ASSIGN's new contract — a revision asked
        before an act that must not write half of itself (the issuer's remap with the child's revision, critic r17).
        `graph`: over what records, by default the project's (`refusal_on_his_record`)."""
        graph = graph or self._graph
        t = graph.get_task(task_id)
        if t is None or signal not in available_signals(t.state):
            return Refusal(kind="state", why=not_admissible_here(signal, t.state) if t else f"no task '{task_id}'")
        role = required_role(signal)
        source = signer or (self._graph.issuer_of(task_id) if role == Role.ISSUER else t.assignee if role == Role.EXECUTOR
                            else None)
        if signer is None and signal == Signal.PASS and self.stands_on_his_check(t):
            source = persons_over(source)
        terminal = t.state in TERMINAL_STATES
        sd = SignalData(signal=signal, task_id=task_id, source=source,
                        spec=None if terminal else (spec or t.spec) if signal == Signal.ASSIGN else None,
                        # …a revision asked with its contract carries the deadline the revision will: none, the
                        # node's own kept — a live one invented here approved what the revision then refused (critic C1)
                        deadline=project_now(self._graph) + timedelta(hours=1) if signal == Signal.ASSIGN and spec is None else None,
                        failed_criteria=tuple(c.name for c in t.spec.criteria[:1]) if signal == Signal.FAIL else (),
                        result="the delivered result" if signal == Signal.DELIVER else None,
                        justification="why the contract stands" if signal == Signal.REJECT_CHALLENGE else None)
        if why := signer_refusal(graph, task_id, signal, source):
            return Refusal(kind="role", why=why)
        if spec is not None and signal == Signal.ASSIGN:
            try:
                refuse_a_contract_that_pins_nothing(self._graph, task_id, spec)   # what `_revise` refuses first
            except ValueError as ex:
                return Refusal(kind="rule", why=str(ex))
        if why := rule_refusal(sd, graph, self._audit):
            return Refusal(kind="rule", why=why)
        if transition(t.state, sd, _guard_context(graph, self._audit, task_id, t.state)) is None:
            return Refusal(kind="guard", why=(self.reopen_refusal(task_id) if terminal and signal == Signal.ASSIGN
                                              else None) or not_admissible_here(signal, t.state))
        return None

    def refusal_on_his_record(self, task_id: TaskId, who) -> Optional[Refusal]:
        """Would `who`'s PASS be refused once his own verdict PASS stands on this delivery, and why — None where the doors
        take both. THE ONE ANSWER to «does his record accept it»: the record's door asked unsent (`record_refusal`), then the
        gate itself (`refusal_for`) over the records as his would leave them (`Supposed`). A condition written beside the
        gate offered what it refused in two rounds of this very offer."""
        t = self._graph.get_task(task_id)
        if t is None or (why := self.record_refusal(t, Verdict.PASS, who)) is not None or self.record_waits(task_id):
            return Refusal(kind="record", why=f"no node '{task_id}'" if t is None else why or "an instrument is validating it now")
        graph = Graph(supposed := Supposed(self._storage))
        vars(graph).update({k: v for k, v in vars(self._graph).items() if not k.startswith("_")})    # …all its host published on it
        made = {"validator": str(who), "by_hand": True, "verdict": Verdict.PASS, "log_at": None}
        store_verdict(supposed, task_id, t, Verdict.PASS, (), str(who), generation_of_task(t), len(self._audit),
                      per_criterion=[{"criterion": c.name, "verdict": "pass"} for c in t.spec.criteria], by_hand=True,
                      tree=(self.delivered(task_id) or (None,))[0], of_record=_of_record_by(graph, self._audit, t, made))
        return self.refusal_for(task_id, Signal.PASS, AgentId(str(who)), graph=graph)

    def record_waits(self, task_id: TaskId) -> bool:
        """Does the hand door wait for an instrument validating this delivery now, that instrument its check?"""
        return self.claims.validation_in_flight(task_id) and self.instrument_checks(task_id)

    def check_waits_on(self, task_id: TaskId, who) -> bool:
        """Does the check of this delivery wait on `who`? The doors take his PASS on a record of his own
        (`refusal_on_his_record`), and refuse it without one — or he keeps the check and has made none. Not while a machine
        still owes its answer: the validator its verdict — owed again where another's record took its place —, or whoever it
        left the delivery undecided to (`held_above`), who is asked no more once any verdict lies on it."""
        if self.refusal_on_his_record(task_id, who) is not None:
            return False
        t, issuer, checker = self._graph.get_task(task_id), self._graph.issuer_of(task_id), self.checker(task_id)
        refused = self.refusal_for(task_id, Signal.PASS, AgentId(str(who))) is not None
        if (checker in ("self", "independent") or checker == str(issuer)) and signs_as(issuer, who):
            return refused or not any(signs_as(who, r.get("validator")) and _record_stands(self._graph, self._audit, t, r)
                                      for r in observations(self._storage, task_id))
        return refused and self.validation_spent(task_id) and (
            self.held_above(task_id) or not self.undecided_with_its_issuer(task_id))

    def reopen_refusal(self, task_id: TaskId) -> Optional[str]:
        """Why R′'s edge is shut on this settled node, or None (§12.14): the issuing condition below a root, then the
        finality gate — consumed, or its reopens spent. The FSM guard decides; this says which part bit."""
        t = self._graph.get_task(task_id)
        if why := issuing_condition(self._graph.get_parent(task_id), task_id):
            return why
        if self._graph.is_consumed(t):
            return (f"{task_id} is CONSUMED — something rests on it or the plan moved past it since it settled (its "
                    f"parent delivered over it, a Dep-consumer worked on it, a re-admission covered around it, or the "
                    f"parent's version maps it to nothing), and once logged that stands, so the terminal is final "
                    f"(§12.14). Recovery is RE-DECOMPOSITION by the issuer — auto_decompose on the parent — never a reopen.")
        if t.reopens >= t.max_reopens:
            return (f"{task_id} has spent its reopens ({t.reopens}/{t.max_reopens}) — the counter is what makes the "
                    f"reopened node finite (Inv-5). Re-decompose around it, or re-author it as a new node.")
        # …and the version it would enter OFFERED with (§2.5, §12.16) — the same owner the signal gate reads, so the
        # door that carries no deadline answers in words instead of raising (critic over session 475ba784)
        if why := no_live_deadline(self._graph, t):
            return (f"reopening {task_id} under its standing contract: {why} — `reopen` carries none; "
                    f"`revise(task_id={task_id}, deadline=<deadline>)` reopens it with one")
        return None

    def available_actions(self, task_id: TaskId, agent_id: Optional[AgentId] = None) -> list[Signal]:
        """Signals valid in this task's current state, filtered by the agent's role.

        Role is derived structurally: executor = task.assignee; issuer = parent.assignee.
        agent_id=None → all non-system signals for the state (UI shows everything).
        System signals (TIMEOUT) are never offered as actions.
        """
        task = self._graph.get_task(task_id)
        if task is None:
            return []
        sigs = [s for s in available_signals(task.state) if required_role(s) != Role.SYSTEM]
        if agent_id is None:
            return sigs
        # EVERY role the agent holds, not the first one found. One person is routinely both the
        # node's executor and (through its parent) its issuer — the ordinary solo case — and
        # resolving to EXECUTOR alone made this verb answer `[]` on a node the FSM would happily
        # move for them. Measured 2026-08-20: a person was told they had no action while `signal
        # PASS` on that same node was accepted; the affordance surface and the machine disagreed.
        # WHO SIGNS WHAT is asked of the machine's own rule (`signer_refusal`) — a hand copy here (`_roles_of`) came
        # apart from it at the root-issuer corner and the roster-instrument exception (probed 2026-09-07).
        return [s for s in sigs if signer_refusal(self._graph, task_id, s, agent_id) is None]

    def _roles_of(self, agent_id: AgentId, task: Task) -> set:
        """All roles this agent holds on the node — executor and issuer are not exclusive — read off the machine's
        signer rule (`signer_refusal`) by a signal of each role that no instrument exception touches."""
        return {r for r, sig in ((Role.EXECUTOR, Signal.ACCEPT), (Role.ISSUER, Signal.CANCEL))
                if signer_refusal(self._graph, task.id, sig, agent_id) is None}

    def _role_of(self, agent_id: AgentId, task: Task) -> Optional[Role]:
        """The single role to SHOW a caller, when one label is wanted instead of the set.

        Derived from `_roles_of` rather than re-deriving the rule: two functions answering one
        question in two hand-written copies is how the root-issuer corner above came apart in the
        first place. Executor wins the label when an agent holds both — it is the role they act in
        on the node itself."""
        roles = self._roles_of(agent_id, task)
        return Role.EXECUTOR if Role.EXECUTOR in roles else (Role.ISSUER if roles else None)

    # === Extended Query API ===

    def tasks_by_state(self, state: State) -> list[Task]:
        """Every node in that state, terminal states included."""
        return [t for t in self._storage.get_all_tasks() if t.state == state]

    def tasks_by_assignee(self, assignee: AgentId) -> list[Task]:
        """Every node held by that participant (Del), whatever state it is in."""
        return [t for t in self._storage.get_all_tasks() if t.assignee == assignee]

    def all_tasks(self) -> list[Task]:
        """Every node of this graph, including the settled ones."""
        return self._storage.get_all_tasks()

    # === Execution forcing-point ===

    def refused_report_for_this_delivery(self, task_id: TaskId) -> Optional[dict]:
        """The refused report standing on the CURRENT delivery of this node, or None.

        One owner for a record three readers need: the frontier's directive, `get_verdict`, and —
        the one that pays for it — the packet handed to the validator on its next attempt. Scoped to the
        generation, because a refusal from before a rework is about a delivery nobody made, and to the tree it
        validated (`_on_this_delivery`).

        …and, past its generation, the record's READING where the validation's whole input is the one it read
        (`validation_input`): a re-issue moves the generation without moving what a run reads, and a machine issuer
        re-presenting the same input after each lapse bought two paid runs each time, bounded by nothing but the
        deadlines. Carried, the record counts its readings alone — a ⊥ that read nothing is its own generation's —, so a
        reading whose one re-ask is still owed keeps it, and one whose re-ask was spent is recorded for its issuer.
        """
        rec = self.rejected_report(task_id)
        if self._on_this_delivery(task_id, rec):
            return rec
        if (r := (rec or {}).get("reading")) and r.get("input") == self.validation_input(task_id):
            return {**rec, "refusals": int(r["n"]), "defects": r["defects"], "per_criterion": r["per_criterion"],
                    "carried": True}
        return None

    def _on_this_delivery(self, task_id: TaskId, rec: Optional[dict]) -> bool:
        """Is `rec` about the delivery standing now — its generation, and the tree it validated where it names one? A
        check before a delivery moves no generation, so a report on one committed tree is no report on its repair
        (`validating_before_delivery`): a count kept across trees refused every new tree a check (§12.16 (ii))."""
        task = self._graph.get_task(task_id)
        return (bool(rec) and task is not None and stamped_with(rec, generation_of_task(task))
                and rec.get("tree") in (None, (self.delivered(task_id) or (None,))[0]))

    def refusals_on_this_delivery(self, task_id: TaskId) -> int:
        """How many reports on the CURRENT delivery were refused as ⊥ — 0 where none was: a count from before a rework
        or a revision is about a delivery nobody is validating now."""
        return int((self.refused_report_for_this_delivery(task_id) or {}).get("refusals", 0))

    def validation_spent(self, task_id: TaskId) -> bool:
        """Is this delivery's ⊥ recorded (`accounting.bottom_recorded`)? Then no run is asked of it again, from any door
        (`validate.after_no_verdict`), and no surface offers one."""
        return bottom_recorded(self.refused_report_for_this_delivery(task_id))

    def input_spent(self, task_id: TaskId) -> bool:
        """Was the validation's whole input as it stands now read and left ⊥, its re-ask spent (`validation_input`)? Then
        a re-presentation of it, by any issuer's re-ASSIGN, buys no run; only a change of what is read does. Else a ⊥
        recorded here read nothing, and re-presented it is run afresh."""
        r = (self.rejected_report(task_id) or {}).get("reading")
        return bool(r) and bottom_recorded({"refusals": r["n"], "defects": r["defects"]}) \
            and r["input"] == self.validation_input(task_id)

    def lapsed_from(self, task_id) -> Optional[State]:
        """The state whose bound handed this ESCALATED node to its issuer — read off how it ENTERED its decision — or
        None."""
        t = self._graph.get_task(task_id)
        if t is None or t.state != State.ESCALATED:
            return None
        entered = next((e for e in reversed(self._audit.get_entries(t.id))
                        if not e.rejected and e.new_state == State.ESCALATED), None)
        return entered.old_state if entered and entered.signal == Signal.TIMEOUT else None

    def lapse_bound(self, task_id) -> Optional[str]:
        """The bound whose firing handed this ESCALATED node to its issuer, as the log carries it (§12.2): `deadline` or
        `state:<S>`; None where it entered otherwise, or by a row written before the bound was logged."""
        if self.lapsed_from(task_id) is None:
            return None
        return next((e.bound for e in reversed(self._audit.get_entries(TaskId(str(task_id))))
                     if not e.rejected and e.new_state == State.ESCALATED), None)

    def undecided_said(self, task_id) -> str:
        """What a delivery's recorded ⊥ says to its issuer: per criterion, what was not decided and why
        (`accounting.refused_why`); or, where its validator returned no reading, that and the cause on the record."""
        t, rec = self._graph.get_task(task_id), self.refused_report_for_this_delivery(task_id) or {}
        why = " · ".join(refused_why(rec.get("per_criterion") or (), t.spec.criteria if t else (),
                                     spent=self.input_spent(task_id)))
        return (f"not decided, per criterion: {why}" if why else
                "undecided: its validator returned no reading of this delivery — the instrument's or its place's gap, not the "
                "criteria's: " + str(rec.get("defects") or "no cause recorded")[:400])

    def undecided_moves(self, task_id, lead: str = "") -> str:
        """The issuer's moves on a delivery whose ⊥ is recorded, each one its door admits (§12.16 (ii)) and each one
        changing the outcome: sign on what he observed (VALIDATING only); re-present it where what was read is not spent
        — a fresh run; rewrite what could not be decided or state what its check needs; appoint who checks it and
        re-present it; or close it. A re-presentation of the same whole input is admitted too (§12.10) and not offered:
        it buys no run (`input_spent`)."""
        return self.offer(*self.undecided_lifts(task_id), sep="; ", lead=lead)

    def undecided_lifts(self, task_id) -> list:
        """The moves `undecided_moves` offers, in its order — its first, the one lift a reader is named (`Move`)."""
        n, t = str(task_id), self._graph.get_task(task_id)
        here = t is not None and t.state == State.VALIDATING
        his, issuer = self.left_to_him(n), persons_over(self._graph.issuer_of(TaskId(n)))
        # …his own record only where the gate would then take his PASS (`refusal_on_his_record`)
        signs = self.refusal_on_his_record(TaskId(n), issuer) is None
        moves = [
            *([self._own_record(n, issuer)] if signs else []),
            *([] if self.input_spent(task_id) else
              [Move("revise", n, f"re-present it under its contract unchanged (`revise(task_id={n}, deadline=<deadline>)`): what was read "
                                 f"decided nothing yet, and a re-presentation buys a fresh run of the validator")]),
            Move("edit_criteria", n, f"rewrite a criterion its delivery could not decide, or state what its check needs "
                                     f"— the bound it runs within (`bound_s`), what it reads (`edit_criteria(task_id={n}, criteria=<criteria>)`)"),
            *([Move("set_checker", n, f"re-assign its check — appoint who checks it (`set_checker(task_id={n}, checker=self or a "
                                      f"party)`, on the person's page where the seam is his)"
                                      + ("" if here else f", then re-present it (`revise(task_id={n}, deadline=<deadline>)`)"))]
              if self.checker_choosable(TaskId(n)) else []),
            Move("signal", n, f"or close it (`signal(task_id={n}, signal=CANCEL)`, which cascades the live subtree)",
                 Signal.CANCEL.name)]
        if not his:
            return moves
        # …left to the person, first what ends it: his criterion, or the run again where none was named or its check could not run
        left = self.what_left_it(n)
        first = "revise" if left in ("", PLACE) and any(m.verb == "revise" for m in moves) else "edit_criteria"
        return [self._his_words_for(m, left, signs) for m in sorted(moves, key=lambda m: m.verb != first)]

    def _own_record(self, node, party) -> Move:
        """The record of his own that `party`'s PASS then stands on, as it is offered him."""
        name, other = ((", under the person's name,", "; a record under any other name does not accept it")
                       if str(party) in PERSONS_NAMES else ("", ""))
        return Move("record_verdict", str(node), f"record the verdict yourself{name} with what you observed (`record_verdict("
                    f"task_id={node}, verdict=<verdict>, observed=<what you observed>)`{other}), then sign it")

    def _his_words_for(self, m: Move, left: str, signs: bool) -> Move:
        """A move as it is offered to the person an undecided goal was left to, by what left it so (`what_left_it`); a check
        that ran out of its time beside that cause is given more by the same move. `signs`: is his own record offered too?
        That is how he accepts the delivery as it stands, and rewording is where it is not."""
        n, edit = m.node, f"(`edit_criteria(task_id={m.node}, criteria=<criteria>)`)"
        said = {("revise", PLACE): f"have it run again once what stopped the check is repaired (`revise(task_id={n}, deadline=<deadline>)`, its contract unchanged)",
                ("edit_criteria", PLACE): f"put another check in place of the one that could not run, its words kept {edit}",
                ("edit_criteria", REPORT): f"say the criterion again in other words, or pin its check anew {edit}: a changed contract "
                                           f"is read afresh, the same one is not",
                ("edit_criteria", WORDS): f"say what the criterion means {edit}" + (
                    ": it is delivered again and validated by your words" if signs else
                    ". That is also how you accept the delivery as it stands: reword it to say what does not matter — it is "
                    "delivered again and validated by your words")}.get((m.verb, left))
        if m.verb == "record_verdict":
            said = f"{m.say}: that is how you accept the delivery as it stands"
        late = [str(e.get("criterion")) for e in (self.refused_report_for_this_delivery(TaskId(n)) or {}).get("per_criterion") or ()
                if e.get(PAST_BOUND) and e.get(PAST_WHOLE)] if said and m.verb == "edit_criteria" else []
        more = f". The check of {', '.join(late)} ran out of its time: by the same call state the bound it needs (`bound_s`)" if late else ""
        return Move(m.verb, m.node, said + more, m.signal, m.unmade) if said else m

    def what_left_it(self, task_id) -> str:
        """What left this delivery undecided, by the report standing on it (`accounting.what_left_it`)."""
        t, rec = self._graph.get_task(TaskId(str(task_id))), self.refused_report_for_this_delivery(task_id) or {}
        return what_left_it(rec.get("per_criterion") or (), t.spec.criteria) if t is not None else ""

    def left_undecided(self, task_id) -> list[str]:
        """The criteria the report standing on this delivery left undecided, by name."""
        t, rec = self._graph.get_task(TaskId(str(task_id))), self.refused_report_for_this_delivery(task_id) or {}
        return left_undecided(rec.get("per_criterion") or (), t.spec.criteria) if t is not None else []

    def undecided_again(self, task_id) -> list[str]:
        """Those of `left_undecided` the machine issuer has already answered once (`_answered_before`), no person having acted
        on them since the ⊥: another answer of his is the same question again."""
        rec = self.refused_report_for_this_delivery(task_id) or {}
        if not (before := rec.get("left_before")):
            return []
        acts = self._settled_on(task_id, rec["log_at"])
        return [n for n in self.left_undecided(task_id) if n in before and n not in acts]

    def undecided_with_its_issuer(self, task_id) -> bool:
        """Does this delivery wait on its issuer over a ⊥: its validation ended with no verdict and none is on the record, in
        VALIDATING — where he has a move at once, its bound being the latest end of the wait (§12.2, §12.13) — or handed on
        by that bound?"""
        t = self._graph.get_task(TaskId(str(task_id)))
        return t is not None and (t.state == State.VALIDATING and self.validation_spent(t.id)
                                  and self.current_exec_verdict(t.id) is None or self.undecided_at_the_lapse(t.id))

    def undecided_at_the_lapse(self, task_id) -> bool:
        """Did VALIDATING's bound hand this node on over a ⊥ standing on its delivery (§12.2) — its re-ask spent or still
        owed? Then its issuer is told why per criterion, never that a clock ran out: the one predicate the person's
        surfaces read, as the machine issuer's packet does (`issuer.lapsed_report`)."""
        return self.lapsed_from(task_id) == State.VALIDATING and self.refused_report_for_this_delivery(task_id) is not None

    def redelivery_refusal(self, task) -> Optional[str]:
        """What the re-delivery gate would say about this node right now, or None if it would pass.

        Asked by the frontier so the directive names the repair the engine will actually accept —
        and asked THROUGH the rule the signal path enforces (`validation.redelivery_refusal`), not
        by re-assembling its condition here. The two had drifted: this one asked only "is the
        standing verdict a FAIL", the gate also asks whether that FAIL is about the delivery that
        stands (same reopens, previous iteration), and a node the gate would let through could be
        told to repair a plan that needed nothing.
        """
        try:
            return redelivery_refusal(self._graph, task, self._audit)
        except Exception:                 # a directive is never worth an exception on the frontier
            return None

    #: How many FAILs on the SAME criterion make the contract, rather than the work, the suspect.
    #: Three is where the canon already bounds the ordinary loop (§12.15: max_iterations default 3).
    CONTRACT_SUSPECT_ROUNDS = 3

    def fails_of(self, task_id: TaskId) -> list:
        """The node's FAIL verdicts under the packet version that stands, in order."""
        return [e for e in on_current_version(self._audit.get_entries(task_id)) if e.signal == Signal.FAIL]

    def accepted_delivery(self, task_id: TaskId) -> tuple:
        """(tree, commit) of the delivery the node's standing PASS accepted (§11.3: the result as it stood at DELIVER) —
        (None, None) where no PASS stands under this version; the commit None where the delivery predates its record."""
        return (e.artifact, e.commit) if (e := self._accepted_deliver(task_id)) else (None, None)

    def accepted_repository(self, task_id: TaskId) -> Optional[str]:
        """The repository a chat's DELIVER recorded the commit of `accepted_delivery` in — None for a place of the
        system's, and for a delivery recorded before the log kept it."""
        return e.repository if (e := self._accepted_deliver(task_id)) else None

    def _accepted_deliver(self, task_id: TaskId):
        handed, accepted = None, None
        for e in on_current_version(self._audit.get_entries(task_id)):
            if e.signal == Signal.DELIVER:
                handed = e
            elif e.signal == Signal.PASS:
                accepted = handed
        return accepted

    def delivered(self, *task_ids) -> "tuple | None":
        """(tree, commit, build) of the last DELIVER under this version among `task_ids` — the tree their one place stood
        at when it was last handed in (a scope's whole is delivered after its parts), and how its validator builds it — None
        where it recorded no commit. While a check before a delivery runs, the tree it validates (`validating_before_delivery`)."""
        if (validated := next((self._validating[str(t)] for t in task_ids if str(t) in self._validating), None)) is not None:
            return validated
        last = max((e for t in task_ids for e in on_current_version(self._audit.get_entries(t))
                    if e.signal == Signal.DELIVER), key=lambda e: e.timestamp, default=None)
        return (last.artifact, last.commit, last.build) if last is not None and last.commit else None

    def checks_running(self, task_id) -> list[str]:
        """The checks the machine runs on `task_id` now, of `CHECKS_RUNNING` in its order — its committed tree before
        its delivery, its plan's Level-2 review, its delivery's validation —: the one answer the graph at work and the
        held step read. A validation of the delivery counts only where the instrument is the check (`instrument_checks`):
        where a party or the issuer himself is appointed, its run is evidence beside, and the move stays theirs."""
        t = self._graph.get_task(task_id)
        return [c for c, on in (("tree", self.validates_before_delivery(task_id)),
                                ("plan", self.claims.review_in_flight(task_id)),
                                ("delivery", t is not None and t.state == State.VALIDATING
                                 and self.claims.validation_in_flight(task_id) and self.instrument_checks(task_id)))
                if on]

    def validates_before_delivery(self, task_id) -> bool:
        """Is a check of `task_id`'s committed tree before its delivery running now (`validating_before_delivery`)?"""
        return str(task_id) in self._validating

    @contextlib.contextmanager
    def validating_before_delivery(self, task_id, tree: str, commit: str):
        """A check of `task_id`'s committed tree before its DELIVER: the validation checks that commit as delivered
        (`delivered`), and its record names the tree (`record_exec_verdict`) — no state moves. At a seam the person
        issues, its DELIVER waits for that check to pass (`validation.unchecked_at_his_seam`). A claim: taken at once,
        `CheckRunning` where another holds it, and let go by its taker alone — two checks started together each set and
        cleared it, the second's end took the first's tree from under its run."""
        with self._validating_lock:
            if str(task_id) in self._validating:
                raise CheckRunning(str(task_id))
            self._validating[str(task_id)] = (tree, commit, None)
        try:
            yield
        finally:
            with self._validating_lock:
                self._validating.pop(str(task_id), None)

    def accepted_artifact(self, task_id: TaskId):
        """The tree of `accepted_delivery`."""
        return self.accepted_delivery(task_id)[0]

    def stuck_on(self, task_id: TaskId, rounds: int = CONTRACT_SUSPECT_ROUNDS) -> list[str]:
        """The criteria that failed in EVERY one of this node's last `rounds` FAILs, or [].

        A node can fail the same criterion round after round for two very different reasons — the
        work is not there yet, or the criterion cannot be met as written — and nothing distinguished
        them for either side. Measured on a live run 2026-08-22: an executor re-delivered five times
        against `unicode_and_surrogate_policy`, which asks for a round-trip of lone surrogates and is
        unsatisfiable with strict UTF-8; the artifact scored 0.972 on the held-out suite and the run
        stalled. The count is a fact in the log; this reads it out so both doors can say it.
        Only the version that stands counts — a new one resets the budget (§12.15 Φ2). The count is the contract's
        suspicion, which an unchanged re-delivery only sharpens; it measures no κ (§3.7)."""
        fails = self.fails_of(task_id)
        if len(fails) < max(2, rounds):
            return []
        sets = [set(e.failed_criteria or ()) for e in fails[-rounds:]]
        return sorted(set.intersection(*sets)) if all(sets) else []

    def rework_findings(self, task_id: TaskId) -> list[tuple[str, str, list[str]]]:
        """(criterion, the validator's evidence, the commands of the probes that refuted it) for each criterion
        the standing FAIL names — WHY the work failed, the executor's only window into it (it does not see the
        validator's probes). One owner for every door: the delegated executor's packet carried the names alone,
        so an executor re-ran its packet's own checks, found them green and re-delivered the unchanged file round
        after round (AUTO json_parser, 2026-09-27: the refuting probe `c2ffd553` never reached it)."""
        return self._rework(task_id)[0]

    def issuers_fails(self, task_id: TaskId) -> list[dict]:
        """The FAILs of this packet version its issuer signed himself, oldest first — {by, criteria, said, tree}
        (`validation.fails_on_this_version`): a FAIL of his over a delivery the validator passed carries its why in his
        words alone, so they go to the rework and to the next check, which decides each on the new tree. A FAIL the
        system made stands on the validator's record, which `rework_findings` reads."""
        task = self._graph.get_task(task_id)
        return [f for f in fails_on_this_version(self._audit, task) if not f["by_system"]] if task is not None else []

    def rework_settled(self, task_id: TaskId) -> dict:
        """{criterion: the ids of the probes behind the standing FAIL the next PASS no longer runs} — named to the
        executor as settled: an observation that also came through one still in force is shown whole, and the settled
        part of it was disputed five times over (critic r5, GB_coreutils_tmsfo4636 root.build_cat)."""
        return self._rework(task_id)[1]

    def _rework(self, task_id: TaskId) -> tuple[list, dict]:
        rec = self._graph.exec_verdict_record(task_id)
        if not rec or rec.get("verdict") != Verdict.FAIL:
            return [], {}
        per = {p.get("criterion"): p.get("evidence", "") for p in (rec.get("per_criterion") or [])}
        # …WHAT THE FAIL OBSERVED, LESS WHAT THE NEXT PASS POSITIVELY NO LONGER RUNS: a withdrawn pinned probe's run (its
        # refutation was of the probe). Shown as an order, it was disputed a dozen times (AUTO haiku coreutils,
        # root.build, 2026-10-12); what was observed goes with it once every probe it was observed through is such
        task, entries = self._graph.get_task(task_id), self._audit.get_entries(task_id)
        now = {probe_id(c.name, p) for c in task.spec.criteria for p in (c.check or ())} if task else set()
        gone = {w: c for w, c in ever_pinned(entries, task).items() if w not in now}
        # …AS WRITTEN: the verdict keeps the raw command of the probes it ran
        cmds, spent, settled = {}, set(), {}
        for pc in rec.get("per_criterion") or ():
            if spoken_verdict(pc.get("verdict")) == "fail":
                c, ps = str(pc.get("criterion")), list(probes_of(pc))
                kept = [p for p in ps if not released(p, c, gone)]
                if ps and not kept:
                    spent.add(c)
                settled.setdefault(c, []).extend(str(p.get("id") or probe_id(c, p)) for p in ps if p not in kept)
                cmds.setdefault(c, []).extend(str(p.get("command")) for p in kept if p.get("command"))
        return [(c, "" if c in spent else (per.get(c) or "").strip(), list(dict.fromkeys(cmds.get(c, []))))
                for c in rec.get("failed_criteria") or []], {c: list(dict.fromkeys(v)) for c, v in settled.items() if v}

    def next_steps(self, root_id: Optional[TaskId] = None) -> dict:
        """The parallel frontier: every currently actionable node, priority-ordered (`Frontier.next_steps`) — a read, the
        store's version asked once for it (`one_read`): asked at each kept answer, a dispatcher's walk was ~10k statements."""
        with self.one_read():
            return self.frontier.next_steps(root_id)

    def in_flight_nodes(self) -> list[dict]:
        """The nodes that are BUSY right now — being validated, or being worked on by a machine.

        The frontier lists what a caller can take; a node in VALIDATING or one held by a registered
        executor is neither takeable nor stuck, and having no name for that state is what made an
        empty frontier read as a dead graph."""
        out = self.authorings.in_flight()
        for t in self.all_tasks():
            if running := self.checks_running(t.id):
                out.append({"task_id": str(t.id), "state": t.state.name, "why": CHECKS_RUNNING[running[0]][0],
                            "opens_with": "nothing: its verdict arrives by itself"})
            elif self.undecided_with_its_issuer(t.id) and t.state == State.VALIDATING:
                # …refused at the door, a run of its validator is no move here (`validation_spent`)
                out.append({"task_id": str(t.id), "state": t.state.name,
                            "why": f"is delivered and {self.undecided_said(t.id)}: its issuer is asked now",
                            "opens_with": f"its issuer's answer: {self.undecided_moves(t.id)}"})
            elif t.state == State.VALIDATING:
                out.append({"task_id": str(t.id), "state": t.state.name,
                            # …where a party or he himself is the check, the move is theirs (`instrument_checks`)
                            **dict(zip(("why", "opens_with"), (
                                ("is delivered and waits on its issuer, who checks it himself",
                                 f"its issuer checks it and signs (`signal(task_id={t.id}, signal=<PASS or FAIL>)`)")
                                if (who := self.appointee(t.id)) == "self" else
                                ("is delivered and waits on the record of the party its issuer appointed to check it",
                                 f"{who} records its check (`record_verdict(task_id={t.id}, verdict=<verdict>, observed=<what you observed>)`), whom its issuer appointed; "
                                 f"then he signs") if not self.instrument_checks(t.id) else
                                ("is delivered and waits for its issuer's verdict",
                                 f"the issuer validates it (`validate_result(task_id={t.id})` runs the instrument)"))))})
            elif (t.state in (State.EXECUTING, State.REWORKING)
                  and self.workforce.kind_of(t.assignee) == "llm-executor"
                  and not self.parking.is_execution_parked(t)):
                out.append({"task_id": str(t.id), "state": t.state.name,
                            "why": f"is being worked on by '{t.assignee}', a registered executor",
                            "opens_with": "nothing: the dispatcher started it and its report follows"})
        # …and a passed node whose result is still being joined where its whole works (`mark_joining`)
        out += [{"task_id": t, "state": "DONE", "why": "has passed and its result is being joined where its whole "
                 "works", "opens_with": "nothing: the join ends by itself"} for t in self.joins.joining_nodes()]
        return out

    def issuer_moves_on(self, task_id) -> str:
        """The acts an ESCALATED node admits, WRITTEN ONCE because three surfaces said otherwise.

        ESCALATED is the issuer's waiting state (§12.5): the executor stopped and the decision is
        his. Every surface that met the state used to end its sentence with "a terminal node is not
        reopened and takes no revision" — which named no act at all, and an agent told that a node
        it must move admits nothing does not stop: it builds a new root beside the dead one, which
        is what a measured run did twice in one graph.

        WHICH moves, though, depends on HOW the node got here — §12.5 names three routes and only
        one of them is a spent rework loop. Written once does not mean written blind: offering
        "raise the rework bound" to a node that timed out is offering the one move that provably
        cannot help (the bound touches neither clock), and saying "its loop was exhausted" of it is
        simply false. The route is decidable: only the exhausted-loop cell carries DoneReason.FAIL.
        """
        t = self._graph.get_task(task_id)
        if t is None:
            return "the ISSUER decides — the node is gone from this graph."
        spent, n = t.done_reason == DoneReason.FAIL, str(task_id)
        unread = unread_said(self._graph, n)
        lead = unread + (f"{theirs}; the moves: " if (theirs := self.persons_answer(n))
                         else "the ISSUER decides, and has these moves: ")
        # …a delivery its validation could not decide is no clock that ran out: told per criterion why, and the moves
        # that change the outcome (`undecided_moves`)
        if self.undecided_with_its_issuer(task_id):
            asked = theirs and self.asked_of_him(n)      # …which says what is undecided itself
            return (("" if asked else f"Its delivery is {self.undecided_said(task_id)} — ") + self.undecided_moves(task_id, lead=lead) + "."
                    + (" Re-presented with the same tree and build under the same contract — its report reworded or "
                       "not —, the recorded ⊥ stands and no validator runs."
                       if self.input_spent(task_id) else "")
                    + (" VALIDATING's bound hands it to the issuer in ESCALATED." if t.state == State.VALIDATING else "")
                    + " Silence closes it too, by the state's own timeout — it never drifts to PASS.")
        first = (f"raise the rework bound (`revise(task_id={task_id}, max_iterations=N)`; "
                 f"{t.iteration}/{t.max_iterations} spent) if the forecast was short rather than "
                 f"the plan wrong"
                 if spent else
                 f"re-issue it: its deadline did not run out, {bound[6:]}'s own bound did (§12.2), and any revision — "
                 f"`revise(task_id={task_id}, deadline=<deadline>)` with the same or a later deadline, a changed contract, or "
                 f"`reassign` to another executor — is a new version that enters OFFERED with that bound afresh (§12.3)"
                 + (f"; a BLOCKER nobody cleared stays uncleared by it: RESOLVE_BLOCK is not admissible here, so "
                              f"clear it outside the graph or revise the contract around it "
                              f"(`get_graph(deps=true)`: the edges into '{task_id}' name what it was waiting on)"
                              if bound == "state:BLOCKED" else "")
                 if (bound := self.lapse_bound(task_id) or "").startswith("state:")
                 and not (t.deadline is not None and t.deadline <= project_now(self._graph)) else
                 f"give it more time (`revise(task_id={task_id}, deadline=<deadline>)`) if the clock is what ran "
                 f"out — but if what ran out was a BLOCKER nobody cleared, more time alone will not "
                 f"help: RESOLVE_BLOCK is not admissible here, so clear it outside the graph and "
                 f"revise, or revise the contract around it (`get_graph(deps=true)`: the edges into "
                 f"'{task_id}' name what it was waiting on)")
        return (self.offer(Move("revise", n, first),
                           Move("revise", n, f"change or narrow the criteria (`revise(task_id={n}, spec=<the corrected contract>)`) if the plan is what "
                                             f"is wrong"),
                           Move("signal", n, f"or close it (`signal(task_id={n}, signal=CANCEL)`, which cascades the live "
                                             f"subtree)", Signal.CANCEL.name),
                           sep="; ", lead=unread + (f"{theirs}; the three moves: " if (theirs := self.persons_answer(n))
                                                    else "the ISSUER decides, and has three moves: "))
                + "." + self.up_said(t) + " Silence closes it too, by the state's own timeout — it never drifts to PASS.")

    def why_escalated(self, task_id) -> str:
        """Why this node is waiting — the same route split, said where a reader meets the state."""
        t = self._graph.get_task(task_id)
        if t is not None and t.done_reason == DoneReason.FAIL:
            return (f"its rework loop is spent ({t.iteration}/{t.max_iterations}, §12.5) — a "
                    f"standing FAIL, and a parent's PASS is the AND over its children, so nothing "
                    f"above it completes until its issuer decides")
        if t is not None and self.undecided_at_the_lapse(task_id):
            return ("its validation decided nothing on this delivery (§2.3: ⊥ is no verdict) and VALIDATING's bound "
                    "handed it on (§12.2) — not a verdict on the work, and nothing above it completes until its issuer "
                    "decides")
        return ("it ran out of time (§12.5: a deadline missed, a block nobody cleared, or a delivery nobody "
                "validated in time) — "
                "not a verdict on the work, and nothing above it completes until its issuer decides")

    def stranded_nodes(self) -> list:
        """Nodes the graph cannot move past: settled NEGATIVE (§12.5 — the exhausted rework loop
        escalates, and ESCALATED means "this needs attention"), or cancelled.

        Read by the stuck branch AND by every ordinary frontier answer, because they were only ever
        named when NOTHING else was actionable: a root with one escalated child and one takeable
        sibling reported the sibling and said nothing about the child that had already made the root
        impossible (walked by hand 2026-08-21). A parent's PASS is the AND over its children."""
        return sorted((t for t in self.all_tasks()
                       if t.state in (State.ESCALATED, State.ABANDONED)
                       or (t.state == State.DONE and t.done_reason == DoneReason.FAIL)),
                      key=lambda t: str(t.id))

    def graph_holes(self, root_id: Optional[TaskId] = None) -> list[dict]:
        """Every UNMET structural check across the whole graph (or the subtree under root_id), each with what it does
        (`kind`, `hole_kind`): a `gate` is resolved ∨ consciously declared BEFORE execution; a `flag` (CHECK-3 past the
        admission) is the consumer's issuer's to re-ASSIGN or let run (§12.10); `advisory` holds nothing. A freshly
        `decompose`d graph can carry holes (the model isn't perfect); this is how you SEE them all at once instead of
        one refusal at a time. Returns [{task_id, name, check, kind, details}], ordered by node then check."""
        scope = self.all_tasks()
        if root_id is not None:
            keep, frontier = set(), [root_id]
            while frontier:
                nid = frontier.pop()
                if nid in keep:
                    continue
                keep.add(nid)
                frontier.extend(c.id for c in self._graph.get_active_children(nid))
            scope = [t for t in scope if t.id in keep]
        holes = []
        for t in scope:
            for c in self.get_checks(t.id):
                if not c.passed and not c.skipped:
                    holes.append({"task_id": str(t.id), "name": t.spec.name or str(t.id),
                                  "check": c.check_name, "kind": hole_kind(c.check_name), "details": c.details})
        return holes

    # === Sync Signal API ===

    def send_signal_sync(self, signal_data: SignalData, timeout: float = SYSTEM_ANSWER_S) -> AuditEntry | None:
        """Send a signal and wait for its outcome: its own entry. None — no row of it is on the log within `timeout`: its
        step failed, it named no node, or the engine has not taken it, and lands it when it does. A system's move is never
        taken back: no one sends it again, and one withdrawn was lost for good."""
        act = self._own(signal_data, timeout, Act(patient=True))
        if act.taken:
            self.waited_out(act, signal_data.task_id, signal_data.source)     # …its outcome is coming
        return act.outcome.entry

    def _own(self, signal_data: SignalData, timeout: float, act: Act) -> Act:
        """A move of the system's, sent beside whatever of its node is undecided."""
        sd = self._refuse_before_the_queue(signal_data, act)
        if not self._acting.depth:
            self._undecided.beside(sd)
        return self._sent(sd, timeout)

    def _landed(self, signal_data: SignalData) -> AuditEntry:
        """The move of an authoring verb (`assign_task`, a split, a revision), whose next write rests on it, waited on
        for as long as a door's call is (`ANSWER_S`): no row on the log by then ends the verb, `Undecided`. The same
        packet sent again while the first is undecided waits for that one and makes no second. A dropped child's CANCEL,
        which nothing rests on, stays in the queue past the wait and lands at its own pace (§12.6)."""
        sd = self._refuse_before_the_queue(signal_data, Act(patient=signal_data.signal == Signal.CANCEL))
        first, same, _ = (None, False, None) if self._acting.depth else self._undecided.enter(sd, lambda _sd: None)
        if same:
            self._answered(first.act, ANSWER_S)
            act = self._joined(sd, first)
        else:
            if first is not None:
                self._undecided.beside(sd)
            act = self._sent(sd, ANSWER_S)
        if (got := act.outcome).undecided:
            raise Undecided.of(sd, got, act.reported, self._stop.is_set() and not act.taken)
        return got.entry

    def signalled(self, signal_data: SignalData, act: Optional[Act] = None) -> Act:
        """A party's move from a door (§11.1), answered by its own outcome on the log alone, or undecided. The same move
        called again while undecided joins the first; standing on the log, it is answered from there and nothing is
        written (§12.11). Another move while one of its node is undecided is not sent, and its `Act` says so; nor is one
        its door holds back (`Act.barred`). One that sends nothing is joined by no one (`Acts.enter`); one made under
        another version (`Act.under`) repeats and joins nothing of this one's, nor is it joined. One of the system's own
        (`Act.patient`) waits another out, and goes in behind it where the engine does not come to it in time."""
        sd = self._refuse_before_the_queue(signal_data, act or Act())
        patient, beside = sd.act.patient, False
        while True:
            first, same, why = ((None, False, self._sends_nothing(sd))
                                if self._acting.depth or of_another_version(sd, self._graph) else
                                self._undecided.enter(sd, self._sends_nothing, beside))
            if why is not None:
                return sd.act.answered(why)
            if first is None:
                self._sent(sd, SYSTEM_ANSWER_S if patient else ANSWER_S)
                if patient and sd.act.taken:
                    self.waited_out(sd.act, sd.task_id, sd.source)
                return sd.act
            if patient:                       # …one withdrawn leaves this one to send
                beside = not self.waited_out(first.act, sd.task_id, sd.source)
                if same and not first.act.outcome.withdrawn:
                    return self._joined(sd, first)
                continue
            answered = self._answered(first.act, ANSWER_S)
            if same:
                return self._joined(sd, first)
            if not answered and not first.act.known.is_set():
                return sd.act.answered(Outcome(earlier=first))

    @staticmethod
    def _joined(sd: SignalData, first: SignalData) -> Act:
        """`first`'s move, which `sd` joined and so never sends: `sd`'s own act ends with its outcome — no follower of it
        (`_landing`) outlives the move."""
        first.act.then(lambda _: sd.act.answered(first.act.outcome))
        return first.act

    def _sends_nothing(self, sd: SignalData) -> Optional[Outcome]:
        """What a door's move is answered without being sent: it stands on the log already, or its door holds it back."""
        # …read before the version is: a row of another version is no repeat of what this one's session said
        if (entry := standing(self._audit, sd)) is not None and not of_another_version(sd, self._graph):
            return Outcome(entry=entry, repeated=True)
        return Outcome(barred=sd.act.barred) if sd.act.barred is not None else None

    def undecided_on(self, task_id) -> bool:
        """Is a move of the system's own on this node still with the engine? Nothing is made anew on it meanwhile."""
        return self._undecided.of_the_systems(TaskId(str(task_id)))

    def waited_out(self, act: Act, task_id, source) -> bool:
        """Wait a move out; is its outcome known? One the engine took, whatever it takes: a round stands on its outcome,
        and an engine that does not finish the step in `SYSTEM_ANSWER_S` more is on the record — a move in hand is no
        failure, a round held by one is. One it did not take by then is not waited for. A stopped engine, which finishes
        nothing more, ends every wait."""
        end, said = time.monotonic() + SYSTEM_ANSWER_S, False
        while not act.known.wait(ANSWER_S if said else min(ANSWER_S, max(0.0, end - time.monotonic()))):
            if self._stop.is_set():
                return False
            if not said and time.monotonic() >= end:
                if not act.taken:
                    return False
                said = True
                self.tech_report(f"{task_id}: the engine has not finished the step of a move by {source}; its outcome is "
                                 f"still to come, and the round waits for it", "system", SYSTEM, TaskId(str(task_id)))
        return True

    def _sent(self, sd: SignalData, timeout: float) -> Act:
        """`sd` sent and waited on for `timeout`; what the engine has not taken by then is withdrawn, but for the system's
        own (`Act.patient`)."""
        act = sd.act
        act.sent = True
        if self._acting.depth:
            self._applied_in_the_act(sd)
        else:
            put = time.perf_counter()
            self._queue.put(sd)
            # …in slices: a stopped engine takes nothing more
            while not self._answered(act, min(timeout, ANSWER_S)) and not act.known.is_set():
                if (timeout := timeout - ANSWER_S) <= 0 or self._stop.is_set():
                    act.withdraw()
                    break
            waited((act.taken_at or time.perf_counter()) - put)   # …the queue's wait: the steps ahead of it
        # …a dispute's answer that TOOK settles what a revision that took settles, from whichever door it came — in a
        # thread of its own where it lands late, as an ASSIGN whose verb is gone: it may write, and the engine's step
        # waits on nothing
        if sd.signal in VERSION_INSTALLING:
            if act.known.is_set():
                if act.outcome.accepted and sd.signal == Signal.ACCEPT_CHALLENGE:
                    self._settled_apart(sd.task_id)
            else:
                act.then(lambda ok: ok and self._runner.spawn(lambda: self._settled_apart(sd.task_id),
                                                              name="gfso-settled-revision"))
        # …and the system's own failure is reported once known, its sender still here or not; a move in hand is none
        act.then(lambda _ok: self._report_no_row(sd))
        return act

    def _report_no_row(self, sd: SignalData) -> None:
        """A tech report of a move that is not on the log for the system's own reason — marked on it once filed."""
        got = sd.act.outcome
        if (got.withdrawn or got.failed) and self.say_once(f"undecided:{move_of(sd)}:{len(self._audit)}"):
            self.tech_report(f"{sd.signal.name} by {sd.source}: " + (
                "the engine did not take it in time, so it is withdrawn — not refused, not on the log" if got.withdrawn
                else "its step failed and left no row of the log"), "system", SYSTEM, sd.task_id)
            sd.act.reported = True

    def _answered(self, act: Act, timeout: float) -> bool:
        """Did the act's step end within `timeout`? AN ACT OF SEVERAL WRITES IS THE LOG'S ONE STEP, NOT A REFUSAL: a
        signal sent while one runs lands right after it, in log order (§12.14), so its sender's `timeout` is counted
        past it, whole after its end. Bounded: each further wait is an act's, and an act runs no model and waits on no
        one."""
        running = tuple(self._acts)
        while not act.ended.wait(timeout=timeout):
            was, running = running, tuple(self._acts)
            if not (was[1] or running[1] or running[0] != was[0]):
                return False
        return True

    # === Internal ===

    @property
    def graph(self) -> Graph:
        """The Graph object itself — for a host that must read structure this facade does not expose.

        A read handle, deliberately: mutations go through the protocol (a signal), because the log is
        the single sequencer and a second writer would end the guarantee it carries."""
        return self._graph

    @property
    def validates(self) -> bool:
        """Whether this engine runs a signal through its validation gates (`validate_signals`)."""
        return self._validate

    def wait_idle(self, timeout: float = 5.0) -> None:
        """Wait for queue to drain. Useful for testing. Inside an act its own signals have landed already, and what
        the queue holds lands after it."""
        if not self._acting.depth:
            self._queue.join()

    @contextlib.contextmanager
    def one_act(self):
        """ONE ACT OF SEVERAL WRITES against the one signal path — an authoring's landing (`Authorings.landing`): no
        admission runs beside it and the loop applies no signal while it runs; its own signals are applied in its thread
        as it sends them (`_applied_in_the_act`), so what it read off the log stands when it writes (§11.5)."""
        with self._splits, self._act:
            if not self._acting.depth:
                self._acts[:] = self._acts[0] + 1, True
            self._acting.depth += 1
            try:
                yield
            finally:
                self._acting.depth -= 1
                self._acts[1] = bool(self._acting.depth)

    def _applied_in_the_act(self, sd: SignalData) -> None:
        """`sd` applied in this act's thread, as the loop would (`loop.step`), with what it sets off — a cascade's
        CANCELs — so the act lands whole."""
        self.stops.before_the_frame_turns("a signal")
        todo = queue.SimpleQueue()
        todo.put(sd)
        while not todo.empty():
            step(todo.get(), self._graph, self._agents, self._llm, todo, self._audit, self._events, self._validate)
