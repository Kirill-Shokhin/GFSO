"""The vocabulary the whole system speaks: primitives, enums, effects, ports.

One spelling per notion, on purpose — a word with two definitions is how two halves of a rule
come to disagree, which this package exists to prevent.
"""
from .enums import (
    State, Signal, Action, CriticVerdict, DoneReason, Verdict, Stage, FM,
    AutonomyLevel, MutationType, Predictability, RevisionReason,
    TERMINAL_STATES, NON_TERMINAL_STATES, WORK_STATES, EXECUTOR_STATES, REASSIGNABLE_STATES, QUASI_TERMINAL_STATES,
    RETIRED_STATES, state_named,
    EXECUTOR_ACTIONS, SPAWNABLE_ACTIONS,
)
from .primitives import (
    TaskId, AgentId, DEFAULT_MAX_ITERATIONS,
    Criteria, Probe, INPUTS_TOKEN, Spec, Task, AcceptedRiskItem, Register, register_of, set_aside_of,
    CriterionMapping, RiskMapping, DepEdge, seams_apart,
    GuardContext, CheckResult, Recommendation,
    GraphContext, SignalData, DispatchPayload, Refusal, SignalOutcome, Wait,
    passed, settled_positive, system_decides, the_system_decides,
    consents_in, consenting,
)
from .effects import (
    MutateGraph, RunChecks, Recommend, Dispatch, EmitSignal, Effect,
)
from .ports import (StoragePort, LLMProviderPort, ExecutionPort, IN_THE_WORKS_PATH, AgentsRefused, PlaceUnavailable, RecordUnread, HeldForItsIssuer, RoleLost, TurnOver, STRUCTURAL, PLACE_DOWN, THIS_HOST, WORK_PATH, AgentPort, VerifierPort,
                    BATCH, CONTACT_ROUND, LAID, FilesPort, HOST, HostFiles, MADE, NODES, OWNER, PROJECT_ID, SCRATCH, VOLUME, base_named, base_of_nodes, files_at, hold_places, laid_beside, nodes_dir, nodes_root, PLACES, ROUNDS, place_name, unprojected,
                    ClockPort, SystemClock, RunnerPort, ThreadRunner)
