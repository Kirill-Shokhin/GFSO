"""A move as the door takes it — a verb on a node, keyed by the role the door reads there — and who the project's mode
gives it to. ONE table: the doors lock by it (`tools_llm._mode_lock`), the lists read it (`available_actions`, the
frontier's `mine`), and every sentence that offers a move is built from it (`Engine.offer`), so no surface can name a
move without the door's own key for it. Prose that named moves by hand read the lock one sentence at a time and
offered the customer refused moves three times over (critics over 9853468 and 25faf94)."""
from __future__ import annotations

from typing import NamedTuple, Optional

from gfso.core.graph.model import persons_over
from gfso.core.protocol.validation import SIGNAL_ROLES, Role
from gfso.core.types import AgentId, Signal, TaskId, Verdict

#: a re-ASSIGN that hands the node to an executor (`reassign`): its packet unchanged, so no packet gate asks for it
REASSIGN = "REASSIGN"
#: the issuer's moves on a node (§11.2) — its verdict, its answer to a dispute or a block, its cancel, its re-issue: where
#: the person issues it, his (`tools.persons_move`, `frontier.NodeSteps._whose`); a check's run is none of them
PERSONS_MOVES = (Verdict.PASS.value, Verdict.FAIL.value, Signal.ACCEPT_CHALLENGE.name, Signal.REJECT_CHALLENGE.name,
                 Signal.RESOLVE_BLOCK.name, Signal.CANCEL.name, Signal.ASSIGN.name, REASSIGN)

#: the executor's signals, read off the one table of who sends what (§11.2) — a hand copy was the second list (D-F18)
EXECUTOR_SIGNALS = frozenset(s.name for s, r in SIGNAL_ROLES.items() if r is Role.EXECUTOR)

# WHO MAY MOVE WHAT UNDER A MODE. Each verb names the node its move is about and whose move it is there: the ISSUER's
# (the node's contract, its verdict, its Del) or the SPLIT's (the node's decomposition — its executor's act, §11.5).
DOOR_KEYS = {
    "edit_criteria": ("task_id", "issuer"), "revise": ("task_id", "issuer"),
    "reassign": ("task_id", "issuer"), "reopen": ("task_id", "issuer"),
    "record_verdict": ("task_id", "issuer"),
    "map_criterion": ("parent_id", "split"), "dispute_finding": ("task_id", "split"),
    # the split's register where its Del writes over a split, else the packet's pre-fill — the issuer's (§9.2, §10.1)
    "edit_accepted_risks": ("task_id", "risks"), "create_task": ("parent_id", "split"),
    "decompose": ("parent_id", "split"), "auto_decompose": ("root_id", "split"),
    "signal": ("task_id", "signal"),
    "validate_result": ("task_id", "issuer"), "edit_scope": ("task_id", "issuer"),
    "set_checker": ("task_id", "issuer"),
    "review_decomposition": ("task_id", "split"),
    "add_dependency": ("to_id", "issuer"), "remove_dependency": ("to_id", "issuer"),
    # the roster names no node: under AUTO re-staffing the validator is a move on the work, below it is free
    "register_agent": (None, None), "unregister_agent": (None, None),
}


class Move(NamedTuple):
    """`verb` on `node` (`signal` for a signal) and the words that offer it to whoever may make it. `unmade`: where the
    mode locks it nothing in the system makes it either — a settled node's way back, which no question asks."""
    verb: str
    node: Optional[str]
    say: str
    signal: Optional[str] = None
    unmade: bool = False


def signal_role(sig: str) -> str:
    """The role the door keys a signal by: the split's for the executor's signals, else the issuer's."""
    return "split" if str(sig).upper() in EXECUTOR_SIGNALS else "issuer"


#: the argument a structural move is signed by at a door — the name the MCP door pins to its connection
SIGNER = "agent"
#: …where a verb signs by another argument, the one the doors pin for it: a split the system authors names its author
SIGNED_BY = {"auto_decompose": "author"}


def signer_arg(verb: str) -> str:
    """The argument `verb` is signed by at a door."""
    return SIGNED_BY.get(verb, SIGNER)


#: EVERY VERB'S SIGNER ARGUMENTS, the one table every door reads: the name a move is signed by is the call's credential's,
#: never the caller's word (docs/notes/SIGN_IN.md). The MCP door drops them from its schema; at every door a name the
#: credential may not sign as is refused, and an omitted one is its default (`tools_llm._signed`). A verb's READ of
#: "whose view" (`next_steps.actor`, `available_actions.agent`) signs nothing and is not here.
SIGNERS = {"signal": ("source",), "record_verdict": ("reviewer",), "stop_project": ("by",), "start_project": ("by",),
           "tech_report": ("actor",), "resolve_report": ("actor",), **{v: (a,) for v, a in SIGNED_BY.items()},
           **{v: (SIGNER,) for v in ("revise", "edit_accepted_risks", "edit_criteria", "set_mode", "reopen",
                                     "decompose", "reassign", "map_criterion",
                                     "add_dependency", "remove_dependency", "dispute_finding", "create_task",
                                     "edit_scope", "set_checker", "critique")}}

#: the verbs that change nothing a party answers for — the rest are moves, refused to a call no credential signs
#: verbs that write nothing and make no project — what a call no credential names may still call. `probe_inputs` is
#: not one: it lays the pinned inputs down as files (a hand validator's preparation, signed like any check)
READS = frozenset({"get_task", "project", "get_checks", "get_graph", "list_holes", "get_review", "get_verdict",
                   "available_actions", "metrics", "usage", "claim_drift", "next_steps", "tech_reports",
                   "list_agents", "canon"})


#: checks, not moves: anyone may run a check on a delivery (§10.2) — the signature is the issuer's signal
CHECKS = frozenset({"validate_result", "review_decomposition", "record_verdict"})


#: what lifts an act held for its review: its party's, or his person's, read where it is made, in any mode
#: (`Engine.answers_for`) — with `auto_decompose(land=true)`, which authors nothing (`tools_llm._mode_lock`)
LIFTS = frozenset({"review_decomposition", "dispute_finding"})


#: the two registers an ACCEPTED_RISKS edit can mean, each with the role that signs it: the split's, its decomposer Del(t)'s
#: statement about his own split, changed only by his admission (§9.2, §11.5); the packet's pre-fill, task data, changed only
#: by its issuer's revision (§10.1, Inv-1)
REGISTER_ROLES = {"split": "split", "packet": "issuer"}
#: …and what each is, as an answer says which one an edit wrote
REGISTER_SAID = {"split": "the split's register (its decomposer's, §9.2)",
                 "packet": "the packet's pre-filled ACCEPTED_RISKS (its issuer's, a revision, §10.1)"}


def _holder(engine, t, role: str) -> str:
    """Who holds `role` on `t` at a door: the person over its issuer for the issuer's, its Del for the split's."""
    return str(persons_over(engine.graph.issuer_of(t.id)) if role == "issuer" else t.assignee or "")


def registers(engine, node) -> dict:
    """The registers `node` has, each with who signs it — a leaf's split register is vacuous (§9.2): it has none."""
    t = engine.graph.get_task(TaskId(node)) if engine is not None and node else None
    if t is None:
        return {}
    return {r: _holder(engine, t, role) for r, role in REGISTER_ROLES.items()
            if r == "packet" or engine.graph.get_active_children(t.id)}


def register_meant(engine, node, caller: Optional[str] = None, register: Optional[str] = None) -> Optional[tuple]:
    """THE ONE RULE for which register an ACCEPTED_RISKS edit on `node` means and who signs it — (register, signer), or
    None where the node has no such register. The one named; omitted, the one `caller` signs, the split's first: over a
    split its Del's word is his statement of it (§9.2), the issuer's only the packet's (§10.1) — and where he holds both
    (a self-issued root, every split under SOLO) the split's, the register CHECK-4/5 read, the packet's reached by naming
    it. Where he signs neither, the packet's: its issuer's, the signer a refusal names. No caller (a page's call naming no
    signer, the any-role list): the split's where its Del signs at a door — a person —, else the packet's; a machine Del
    moves in process, never through one. That no-caller branch is the PAGE'S INTERIM DEFAULT, not the canon's rule — with
    no caller the canon gives two registers and two signers (`registers`) — kept while the page reads the single
    `moves.edit_accepted_risks` and posts no register; it goes when the page reads `available_actions.registers`.
    The door's signer, the verb's write and the list all read this."""
    regs = registers(engine, node)
    if register is None:
        machine = lambda n: AgentId(n) in engine.workforce.executor_pool()
        register = next((r for r in ("split", "packet") if r in regs and (
            regs[r] == str(caller) if caller is not None else not machine(regs[r]))), "packet")
    return (register, regs[register]) if register in regs else None


def door_role(engine, verb: str, node, signal: Optional[str] = None, register: Optional[str] = None,
              caller: Optional[str] = None) -> Optional[str]:
    """The role `verb` on `node` is keyed by at the door — "issuer" or "split" — or None where it names no node.
    `edit_accepted_risks`: the role that signs the register `caller` means (`register_meant`)."""
    side = DOOR_KEYS[verb][1]
    if side == "signal":
        return signal_role(str(signal or "").upper())
    if side == "risks":
        meant = register_meant(engine, node, caller, register) if engine is not None else None
        return None if meant is None else REGISTER_ROLES[meant[0]]
    return side


def door_holder(engine, verb: str, node, signal: Optional[str] = None, register: Optional[str] = None,
                caller: Optional[str] = None, draft: bool = False) -> Optional[str]:
    """The machine `verb` on `node` is a role of, where the door refuses it from anyone else — None: the door takes it."""
    if verb not in DOOR_KEYS or (verb == "auto_decompose" and not engine.all_tasks()):
        return None                              # stating the goal is the customer's one act
    if lifts_what_is_held(engine, verb, node, draft):
        return None                              # …the question asked of him by what is held is his to answer
    if DOOR_KEYS[verb][0] is None and engine.nothing_left():
        return None                              # the roster outlives a goal that ended: its roles are anyone's to free
    if (role := door_role(engine, verb, node, signal, register, caller)) is None and DOOR_KEYS[verb][1] == "risks":
        role = REGISTER_ROLES["packet"]          # a register the node has not: the mode asked on the one it has, so its
    return engine.mode_holder(node, role)        # refusal speaks where that is locked, the verb's where it is open


def lifts_what_is_held(engine, verb: str, node, draft: bool = False) -> bool:
    """Is `verb` on `node` the lift of an act held there for its review (`LIFTS`) — a call that names the draft? One
    that does not reads the live node, whose owner alone answers it (Inv-8)."""
    return draft and verb in LIFTS and bool(node) and engine is not None and bool(engine.drafts.ids(node))


def signer_due(engine, verb: str, node, register: Optional[str] = None, caller: Optional[str] = None,
               draft: bool = False) -> Optional[str]:
    """Who alone may sign `verb` on `node` at a door: the holder of the role the verb is keyed by — the node's issuer
    for its contract, its Del for its split (§10.1, Inv-8: a state moves only by its owner's moves) — or None where the
    verb is a check, a signal (its `source` is checked by the engine) or names no node that stands."""
    if verb not in DOOR_KEYS or verb in CHECKS or DOOR_KEYS[verb][1] in (None, "signal") or (
            lifts_what_is_held(engine, verb, node, draft)):
        return None
    return role_holder(engine, verb, node, register=register, caller=caller)


def role_holder(engine, verb: str, node, signal: Optional[str] = None, register: Optional[str] = None,
                caller: Optional[str] = None) -> Optional[str]:
    """Who holds the role `verb` on `node` is keyed by — the node's issuer, or its Del for a split — or None where the
    verb names no node that stands. A page session's omitted signer defaults to it where the person owns the name."""
    t = engine.graph.get_task(TaskId(node)) if engine is not None and node else None
    if t is None or (role := door_role(engine, verb, node, signal, register, caller)) is None:
        return None
    return _holder(engine, t, role) or None


def register_lift(engine, node, caller: str, register: Optional[str] = None) -> str:
    """THE ONE HINT every refusal of `caller`'s ACCEPTED_RISKS edit takes — the door's, the mode's, the verb's: the
    register he signs, other than the one his call meant, whose door the mode leaves open (§12.16 (ii)) — empty where
    none does, so no refusal names a register its sender cannot reach."""
    meant = register_meant(engine, node, caller, register)
    lift = next((r for r, s in registers(engine, node).items() if s == str(caller) and (meant is None or r != meant[0])
                 and door_holder(engine, "edit_accepted_risks", node, register=r, caller=caller) is None), None)
    return "" if lift is None else f" — name `register=\"{lift}\"`: {REGISTER_SAID[lift]} is yours to write"
