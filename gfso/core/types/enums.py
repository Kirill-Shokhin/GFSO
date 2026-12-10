"""The closed vocabularies: states, signals, verdicts, failure modes, actions, stages.

Closed on purpose. A word that can be spelled two ways is how one rule becomes two rules that
disagree — this package holds each of them exactly once, and the canon's own tables are checked
against these names by a test.
"""
from enum import Enum, StrEnum, auto


class State(Enum):
    IDLE = auto()
    OFFERED = auto()
    CHALLENGED = auto()
    EXECUTING = auto()
    BLOCKED = auto()
    VALIDATING = auto()
    REWORKING = auto()
    CANCELLING = auto()   # cancellation handshake in flight (§12.6): CANCEL received, CONFIRM_CANCEL pending
    DONE = auto()
    ABANDONED = auto()    # terminal, V=⊥ — task abandoned (§12.6), distinct from DONE(pass/fail)
    ESCALATED = auto()


# TERMINAL = the work is OVER: passed (DONE) or abandoned by authority (ABANDONED, V=⊥). Nothing
# else belongs here. ESCALATED used to, and that was the conflation this vocabulary exists to
# prevent: a SETTLEMENT (the work ended) and a HANDOVER (the executor's contract ended and the
# issuer's decision begins) are different things, and ESCALATED is the second. It is the issuer's
# waiting state, symmetric to OFFERED — where the EXECUTOR owes an answer — and Inv-4 makes the two
# parties equally accountable to the protocol, so a machine with one and not the other is asymmetric
# in the invariant's own terms. The old reading ("its resolution is outside the FSM") treated one
# issuer act as extra-protocol while ASSIGN, PASS, FAIL, CANCEL and REJECT_CHALLENGE are all inside
# it; nothing in §12.4 derives that, and §13.3's "free decoration" verdict is a verdict about the
# machine in which the issuer owes no answer. Once the obligation exists, ESCALATED is forced by IC
# exactly as CANCELLING is (§13.3: "CANCELLING is forced by IC (Inv-4), not by deadlock").
TERMINAL_STATES = frozenset({State.DONE, State.ABANDONED})
NON_TERMINAL_STATES = frozenset(s for s in State if s not in TERMINAL_STATES)
# §12.1: consented work, REWORKING entered through a FAIL taken into rework — the executor still acting; the waits on an
# issuer are steps of their own
WORK_STATES = frozenset({State.EXECUTING, State.REWORKING})
#: The states in which a node's work is still to be done — what an executor session is handed (by name).
EXECUTOR_STATES = ("OFFERED", "EXECUTING", "REWORKING")

# R′ (§12.14 "Финальность"): DONE and ABANDONED are QUASI-terminal — a named extension of the
# admissible set (Inv-6): re-ASSIGN (REOPEN) is admitted under a double gate (finality-gate of
# consumption + max_reopens). ESCALATED is not here and needs nothing from R′: finality is a property
# of settlements, and a handover is not one — its exits are ordinary live-node edges.
QUASI_TERMINAL_STATES = frozenset({State.DONE, State.ABANDONED})

# States a live node can be re-ASSIGNed (revised) from — §12.3 Inv-1: revision = re-ASSIGN same id → OFFERED.
# Every non-terminal but two: IDLE has no packet yet (its ASSIGN is the first, not a revision) and
# CANCELLING's sole staffed exit is CONFIRM_CANCEL (§12.6). ESCALATED is here because re-ASSIGN is
# exactly what two of the issuer's three moves ARE — raising the rework bound and changing or narrowing
# the criteria are both packet fields, and Inv-1 types any packet change as a re-ASSIGN. The third move
# (close it) is the universal CANCEL, which ESCALATED carries by being non-terminal.
REASSIGNABLE_STATES = NON_TERMINAL_STATES - {State.IDLE, State.CANCELLING}

# A state name a database may still carry from a machine that had it, and the state it now is. Read
# once, at open, and rewritten there (`SqliteStorage`); the audit log keeps its rows as written and
# reads the name through this map. OVERDUE was the transit between a wait's first timeout and the
# handover: the handover now happens at the first timeout.
RETIRED_STATES = {"OVERDUE": State.ESCALATED}


def state_named(name: str) -> State:
    """The State a stored name denotes — including a retired one, read as what it became."""
    return RETIRED_STATES.get(name) or State[name]


class Action(StrEnum):
    """What the frontier asks of whoever holds a node — the nine directives it can issue.

    A vocabulary, not a protocol alphabet: `Signal` is what the FSM accepts, this is what a step
    TELLS someone to do, and the two are different sizes on purpose (`review` and `revise` move no
    signal of their own; `execute` is work, not a transition). It lived as bare strings in three
    places that had to agree and did not: the frontier authored them, the dispatcher compared
    against four of them, and a third list in the tool surface named five.

    A `StrEnum`, so the wire form is unchanged down to the byte — the measurement arm dispatches on
    these exact strings and a new spelling would end its runs silently. Two members are therefore
    named for what the directive DOES rather than after their own value: `FIX` ("rework") and
    `CHECK_PLAN` ("review"). Those two words are retired STATE names in v4 (v3.9 spelled OFFERED and
    REWORKING that way), and an identifier carrying them re-creates the verb-against-state collision
    the naming guard exists to catch — it caught this one."""
    ACCEPT = "accept"
    EXECUTE = "execute"
    DELIVER = "deliver"
    FIX = "rework"
    REVISE = "revise"
    VALIDATE = "validate"
    CHECK_PLAN = "review"
    RESOLVE = "resolve"
    CONFIRM_CANCEL = "confirm_cancel"


# The three SUBSETS, named where the vocabulary is — and deliberately NOT collapsed into one. They
# answer different questions and the arm's own dispatch depends on the difference (run sheet, hard
# constraint on the action vocabulary): what an EXECUTOR is asked to do, what the dispatcher can
# spawn work for, and what a step means when it belongs to someone else.
EXECUTOR_ACTIONS = frozenset({Action.ACCEPT, Action.EXECUTE, Action.DELIVER, Action.FIX,
                              Action.CONFIRM_CANCEL})
SPAWNABLE_ACTIONS = frozenset({Action.ACCEPT, Action.EXECUTE, Action.FIX, Action.DELIVER})


class Signal(Enum):
    # Executor → Issuer
    ACCEPT = auto()
    CHALLENGE = auto()
    BLOCK = auto()
    DELIVER = auto()
    CONFIRM_CANCEL = auto()
    # Issuer → Executor
    ASSIGN = auto()
    ACCEPT_CHALLENGE = auto()
    REJECT_CHALLENGE = auto()
    PASS = auto()
    FAIL = auto()
    CANCEL = auto()
    RESOLVE_BLOCK = auto()
    # System (finiteness invariant)
    TIMEOUT = auto()


class DoneReason(Enum):
    PASS = auto()
    FAIL = auto()
    AUTO_PASS = auto()  # legacy only: v4.0's VALIDATING timeout close, removed in v4.1 (§12.4, §16.14); nothing writes it
    CANCELLED = auto()  # legacy only (pre-v3.7 DBs stored cancellation as DONE(cancelled)); new cancellations end in State.ABANDONED


class Verdict(StrEnum):
    """V's two values, §7.1 — the WORD, owned once.

    A `StrEnum`: the wire form is the same byte string every record, report and signal already
    carries ("PASS" / "FAIL"), so nothing serialized changes and a comparison against a stored
    verdict works unchanged. It was an `auto()` Enum, which is why eleven modules spelled the word
    themselves instead — and an `== Verdict.FAIL` against a stored record silently meant `== 2`."""

    PASS = "PASS"
    FAIL = "FAIL"


class CriticVerdict(StrEnum):
    """What the Level-2 checker says about ONE criterion of a plan (§9.1) — the word, owned once.

    Only `SUFFICIENT` closes a finding; both other values leave it open, and that asymmetry was
    written as `!= "sufficient"` in four modules — the checker, the gate, the frontier and the
    read surface — each of which would have had to be found and changed together. The values are
    the enum of the schema the model answers in, so nothing on the wire moves."""

    SUFFICIENT = "sufficient"
    INSUFFICIENT = "insufficient"
    UNCERTAIN = "uncertain"


class Stage(StrEnum):
    """The ROLE a paid call played, as the spend ledger records it — the word, owned once.

    Two sides of one accounting already disagreed about the same spend (`validate_result` against
    `validator`), and a stage nobody spelled at the recording site never appeared in the ledger at
    all — which is how the sufficiency check looked like it had never run. The values are the exact
    strings already in every database and every measurement script; a `StrEnum` changes no byte.
    Stages that repeat per round carry the round number appended (`audit-fix-1`)."""

    SEARCH = "search-1"
    AUDIT_FOLD = "audit-fold-1"
    AUDIT_FIX = "audit-fix"                # + "-<round>"
    SEARCH_REFINE = "search-refine"
    AUDIT_FOLD_REFINE = "audit-fold-refine"
    DECOMPOSER = "decomposer"
    EXECUTOR = "executor"
    # an executor reading a contract to consent to it or not: its session, not execution — booked apart since
    # 2026-10-25, when "executed by x37" counted consents as work (earlier rows say `executor`)
    CONSENT = "consent"
    # …named for what it does, like `Action.CHECK_PLAN`: the identifier may not carry a word
    # v4 retired (the naming guard catches it), while the VALUE is the byte string already
    # in every database and measurement script and must not move.
    L2_CHECK_PLAN = "l2_review"
    L2_CHECKER = "l2-checker"
    L2_ATOMICITY = "l2-atomicity"
    UNDECIDED_OBLIGATIONS = "undecided-obligations"
    # The SAME question asked at authoring time, before the plan is handed over — a different act
    # with a different payer, so it gets a different name. It shared the tag above until 2026-09-02,
    # which made the authoring pass unmeasurable: it was justified as the most expensive open item
    # and its cost was indistinguishable in the ledger from the gate's own check.
    AUTHORING_OBLIGATIONS = "authoring-obligations"
    # The leaf test (§3.7) asked of the goal before any split is searched for, and of the leaf plan's criteria after.
    AUTHORING_LEAF = "authoring-leaf"
    # Whether a criterion the system just wrote says what its own checks deny — asked before the build.
    AUTHORING_AGREE = "authoring-agree"
    # The system's planner at the go, writing a witness for each of its checks that already holds over the base.
    AUTHORING_MUTATIONS = "authoring-mutations"
    VALIDATE_RESULT = "validate_result"
    VALIDATOR = "validator"
    # The ISSUER answering a dispute (§12.4's two exits of CHALLENGED). Its own line in the ledger
    # because it is its own act by its own party: a run where the disputes cost more than the work
    # is a statement about the plan, and it is unreadable if the adjudication hides inside the
    # executor's or the validator's spend.
    ISSUER = "issuer"
    # The critic a party mounts on its own node at the executor's point (§17.4) — findings, no check.
    CRITIQUE = "critique"


class RevisionReason(Enum):
    """Causal type of a revision (re-ASSIGN, §12.3 Inv-1) — §15.4: the causally-typed members of
    q_T («criteria изменены по дефекту спеки») and q_Del (re-ASSIGN(capability_mismatch)) require
    the revision reason typed in the packet. Optional: the type is the issuer's (§15.6 dial 3), and an
    untyped revision is in neither numerator (q_T then counts its challenges only, q_Del nothing)."""
    SPEC_DEFECT = auto()          # criteria changed because the contract itself was defective → q_T member
    SCOPE_EXPANSION = auto()      # sanctioned goal re-ASSIGN with new criteria (§12.3/§15.4) — NOT a defect
    CAPABILITY_MISMATCH = auto()  # Del change because the executor could not do the work → q_Del member
    OTHER = auto()                # routine (load, handoff, restructure) — counted by neither metric


class FM(Enum):
    """The six failure modes, a complete basis modulo CA1 (Ch. 8) — FM-1 … FM-6 in order."""
    CORRESPONDENCE = auto()
    CONSISTENCY = auto()
    VERACITY = auto()
    PROPAGATION = auto()
    FRESHNESS = auto()
    FEASIBILITY = auto()


class Mode(StrEnum):
    """WHO HOLDS WHICH NODES — the user's one choice, a depth boundary b over the goal's tree.

    The user-agent holds the levels above b, registered system executors hold b and below; the only
    consistent assignments are a connected top part of the tree (else a machine would be the issuer
    of the agent). SOLO is b = ∞, AUTO is b = 0, SEMI holds the top half of the plan's actual depth
    unless the user moves b. The user-agent is the root's issuer — the customer — in every mode."""
    SOLO = "solo"
    SEMI = "semi"
    AUTO = "auto"


def mode_starts_sessions(mode: "dict | None") -> bool:
    """Does this mode record (the project's `mode` setting) have the system start sessions of its own — SEMI and AUTO
    hold nodes, a dispatched SOLO performs the user-agent's nodes in the system's sessions; a SOLO performed in the chat
    starts none of its own: the user-agent works, and the system only validates what it hands in — a validation of a
    delivery waiting at a restart runs, one session the user asked for by delivering, its verdict theirs to sign."""
    return bool(mode) and (mode.get("mode") != Mode.SOLO or mode.get("perform") == "dispatch")



class AutonomyLevel(Enum):
    MANUAL = auto()
    ASSISTED = auto()
    AUTONOMOUS = auto()


class Predictability(Enum):
    """STD-2 (§9.3): predictability class of an accepted-risk factor.

    ORDINARY      — regular in domain, P estimable → MUST be in decomposition (never acceptable as a risk).
    STATISTICAL   — P estimable but rare → acceptable as a risk only WITH justification.
    EXTRAORDINARY — no precedent AND not derivable from known models → acceptable as a risk.
    """
    ORDINARY = auto()
    STATISTICAL = auto()
    EXTRAORDINARY = auto()


class MutationType(Enum):
    CREATE_TASK = auto()
    SET_STATE = auto()
    APPLY_SPEC = auto()       # sanctioned spec revision via ACCEPT_CHALLENGE (§11.2/§14.3) — may change criteria
    INCREMENT_ITERATION = auto()
    STORE_CHECK_RESULTS = auto()
    STORE_RECOMMENDATION = auto()
    RECORD_DEP = auto()       # BLOCK named a prerequisite node → provisional discovered-Dep edge (§11.3/§15.5)
    ADJUDICATE_DEP = auto()   # RESOLVE_BLOCK adjudicates the provisional: confirm / re-attribute / retract (§11.3)
    REOPEN = auto()           # R′ (§12.14): gated re-ASSIGN out of a quasi-terminal — spends a reopen,
                              # drops the stale verdict (V=pass is re-earned in OFFERED, never carried forward)
