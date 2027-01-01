"""The frontier: what the graph owes next, and to whom — the engine's answer to "what now?" (`next_step(s)`).

One reader over the engine's state, never a writer: every step it names is a move some party makes through the
engine's doors, and every wait it names is read off the graph and the log. It was ~1100 lines inside `Engine`, a
second concern in the class that applies the signals (sync audit 2026-10-04, D-F10)."""
from __future__ import annotations

import weakref
from datetime import datetime
from typing import NamedTuple, Optional

from gfso.engine.joins import NOT_ON_ITS_BRANCH
from gfso.config import ONE_CALL, PERSONS_NAMES, VERDICT_FIELD_CHARS, how_it_is_waited
from gfso.core.graph.model import is_its_executor, party_kind, root_of
from gfso.core.graph.review import asked_again, at_contact, is_undecided, owners_answers
from gfso.core.protocol.fsm import CHALLENGE_FROM_SAID
from gfso.core.types import (EXECUTOR_STATES, Action, DoneReason, Signal, State, TERMINAL_STATES, WORK_STATES, Task, TaskId,
                             Verdict, Wait, settled_positive)
from .audit import standing_block
from .moves import PERSONS_MOVES, REASSIGN, Move, door_holder, door_role
from .parking import USERS_WAY
from .unread import blocker as unread_blocker
from .validation import JOINED_AFTER_START, START, is_auto_root, users_criteria, hole_kind, l2_gate_on, observation_blocker
from .closures import (auto_accepted_closures, closed_over_an_open_plan_review, how_closed, closures_by_hand,
                       hand_overruled_closures, nodes_with_a_refused_report, open_nodes, passes_over_open_parts,
                       refuted_passes)

#: Actions whose signal is the ISSUER's to give (§11.2) — everything else is the executor's.


def _ancestors_of_work(tasks) -> set:
    """Ids of every node with work under way somewhere beneath it, in one pass over the parent edges."""
    parent = {str(t.id): str(t.parent_id) for t in tasks if t.parent_id}
    out: set = set()
    for t in tasks:
        if t.state in WORK_STATES:
            p = parent.get(str(t.id))
            while p and p not in out:
                out.add(p)
                p = parent.get(p)
    return out


#: the step an owed observation of a delivery opens (`observation_blocker` "unobserved") — read by the door that says
#: whose it is (`tools._mark_mine`)
OBSERVE = "OBSERVE THIS DELIVERY"


def step_role(engine, task: Optional[Task], action) -> str:
    """WHOSE ROLE a step's move is (§12.13, the state's owner) — `issuer` or `executor` — read once for every reader
    (the step's `role` and `signed_by`, `tools._mark_mine`'s owner): validation and a block's ruling are the issuer's,
    and so is a revision of an ESCALATED node or one whose execution is parked; a split owed, a plan repair and a plan
    check are the node's executor's own act (§11.5). Two readings of it disagreed: a leaf owing its split was the
    issuer's on the step and its executor's in `performed_by` (critic over 70452b2)."""
    if action in (Action.VALIDATE, Action.RESOLVE):
        return "issuer"
    if action == Action.REVISE and task is not None and (
            task.state == State.ESCALATED or engine.parking.is_execution_parked(task)):
        return "issuer"
    return "executor"


#: The words of the frontier's commonest moves, one text each by its name. The engine says them filled (`said`), and
#: the agents' door (`gfso.mcp.text`) counts each list they carry — read off the variables the directive was said
#: with, never off its text.
SAYS = {
    "CARRY_ON": "CARRY ON '{id}' ({name}): taken, and a part of it is yours to start now: {parts} — ACCEPT the one whose "
                "work starts (split it first where its take asks a split; issue one not yet issued). The whole's own "
                "moves stay yours: DELIVER it when it holds, BLOCK on what stops it, CHALLENGE its contract.",
    "EXECUTE_LEAF": "EXECUTE leaf '{id}' ({name}): do the actual work so criteria {criteria} hold. Then BEFORE you "
                    "DELIVER, self-check by RUNNING: for each criterion write a tiny check, run it, read the ACTUAL "
                    "output, and signal from what you OBSERVED — not from 'I implemented it' (an optimistic self-pass "
                    "the root later fails drops q_D). DELIVER with, per criterion, the check you ran and what it printed, "
                    "and `serves`: the criteria your change serves.",
    "TAKE_SPLIT": "TAKE '{id}' ({name}) when you start its work: signal ACCEPT (or CHALLENGE if its spec is wrong). Its "
                  "split stands{parts}",
    "TAKE_LEAF": "TAKE '{id}' ({name}): signal ACCEPT (or CHALLENGE if its spec is wrong). Then decide by the criteria "
                 "{criteria}: DECOMPOSE it into subtasks if that fits the goal (their number is YOUR call — then "
                 "review_decomposition checks the split for causal gaps), or execute it directly as a leaf.",
    "DEADLINE_FLAG": " | DEADLINE FLAG (§12.10): {flags} — the issuer of the node due too late re-ASSIGNs it with a "
                     "deadline before its consumer's or its parent's, or lets it run on its own; nothing is refused",
    # …and a step the reader does not hold, said over its own words (`tools._mark_mine`)
    "NOT_YOURS_HUMAN": "NOT YOURS (Del={holder}) — do NOT execute or signal for it; the graph WAITS for that executor "
                       "(a human via the UI, or an external system by its own signals). Work your `mine` steps; "
                       "surface this one to the user if the wait blocks you. | contract was: ",
    "NOT_YOURS_MACHINE": "NOT YOURS (Del={holder}) — do NOT execute or signal for it; the graph WAITS for that executor "
                         "(a registered {kind} — the dispatcher starts it by itself, so this node is in hand, not "
                         "stuck). Work your `mine` steps; surface this one to the user if the wait blocks you. | "
                         "contract was: ",
    "HELD_BY_MODE": "NOT YOURS — {held} holds this move by the role it holds on this node, and the door refuses it "
                    "from anyone else; it is made without you. | contract was: ",
    "MADE_FOR_HIM": "NOT YOURS — {held} makes this move for the person, without you; he may make it himself, on his page "
                    "or through an agent signed in as him. | contract was: ",
    # …and one the system makes by itself, while a server's start holds the project (`tools._wait_for_start`)
    "WAITS_FOR_START": "WAITS FOR START — the system starts nothing here by itself until Start (`start_project`, or Start "
                       "on the page). After it: ",
    # …and a delivery its validator takes by itself after that Start, a party's to check meanwhile (`tools._wait_for_start`)
    "CHECKED_AFTER_START": "WAITS FOR START — the project's validator takes this delivery by itself after Start "
                           "(`start_project`, or Start on the page); before it, the check is a party's own: ",
    # …and what opens a consumer's wait on its producers
    "DEP_WAIT_OPENS": "finish {producers} — or, if this node's contract does not really need what they produce, ",
    "DEP_WAIT_DROP": "its ISSUER can `remove_dependency(from_id={p}, to_id={t})` and revise it",
    # …and a plan's review owed: its gaps closed, its held act answered
    "CHECK_PLAN": "CHECK THE PLAN of '{id}' ({name}): its children cannot start until the decomposition has a current "
                  "Level-2 verdict — call review_decomposition(task_id={id}) (do the mapped children's criteria causally carry "
                  "{criteria}?).",
    "CLOSE_GAPS": "CLOSE THE PLAN GAPS of '{id}' ({name}): the Level-2 review named {n} finding(s) not carried by the "
                  "mapped children — {listed}. One reason can answer several: `dispute_finding(task_id={id}, "
                  "criterion=[<keys>], why=<why>)`. Fix the plan (edit_criteria / map_criterion / add a child) and re-run "
                  "review_decomposition(task_id={id}), or record why the finding is wrong (dispute_finding). Reasons: "
                  "get_review(task_id={id}).",
    "UNDECIDED_NOTE": " NOTE — the `undecided` findings ({undecided}) are obligations of '{id}'s goal that no pinned "
                      "check its validation runs decides — its own, or a mapped child's on the delivered product: a NEW pinned "
                      "check of what each still admits closes it, on '{id}' or on the child mapped to it.",
    "HELD_ON": "{kind} ON '{id}' IS HELD until its review is answered, nothing of it issued: ",
    "KEPT": "THE PLAN OF '{id}' IS WRITTEN AND KEPT, nothing of it issued: ",
    "REVIEW_UNANSWERED": "unanswered in its review: {listed}. Answer each with your reason — `dispute_finding(task_id={id}, "
                         "criterion=<key>, why=<why>, draft=true)` —, or send the act again repaired; then",
    # …and where the answers are not all its poser's: each reader told his own moves, none the door refuses him
    "YOURS_TO_ANSWER": "unanswered in its review, yours to answer: {listed}. Answer each with your reason — "
                       "`dispute_finding(task_id={id}, criterion=<key>, why=<why>, draft=true)`. ",
    "THEIRS_TO_ANSWER": "open in its review, {whose}'s to answer: {listed}. ",
    "REVIEW_UNHAD": "its review could not be had ({cause}): `{again}` reads it again, or it is answered EXPLORE, contact "
                    "deciding (§9.9) — ",
    "GIVEN_AGAIN": "Your go is yours to give again on the plan repaired, in place of this one — `{go}` — or to take back, "
                   "nothing of it issued: `{withdraw}`.",
    "THEN_ITS_POSER": "Then {poser}, whose act it is, lands it.",
    "REVIEW_UNREAD": "no review has read it. Run `review_decomposition(task_id={id}, draft=true)`, answer what it names, then",
    "LANDS_SENT": " `auto_decompose(root_id='{id}', land=true)` makes it as it was sent; `withdraw=true` takes it back, "
                  "nothing of it issued.",
    "LANDS_KEPT": " `auto_decompose(root_id='{id}', land=true)` lands it with no new authoring; words changed or "
                  "sharpened are a new one.",
    "UNTIL": " Until {until}: then it is let go.",
    # …and a list that grows with the graph (a review's findings, a plan's holes): said whole, counted by the digest
    # beside the call that lists it (`listed`)
    "LISTED": "{listed}",
}
PARTS_TAKEN = "; its parts are taken as their work starts."
#: why a consumer waits on a producer that has not passed — the wait that is no move of its reader's
DEP_WAIT_WHY = ("it consumes what those nodes produce (§2.7: a Dep is criteria content — this node's criteria name their "
                "result), and they have not passed")


class Said(str):
    """A directive with what it was said by: `parts`, in order, each (a `SAYS` name and the variables it was filled
    with) or (None, text said by no template). Serialised it is the string itself, byte for byte; a rewrite of it is a
    plain `str` again, said by nothing."""
    parts: tuple = ()

    def __add__(self, more):
        out = Said(str.__add__(self, more))
        out.parts = self.parts + (more.parts if isinstance(more, Said) else ((None, str(more)),))
        return out


def said(template: str, /, **v) -> Said:
    """`SAYS[template]` filled with `v`; a variable named with a leading `_` is the field's own value, kept, not said."""
    out = Said(SAYS[template].format(**v))
    out.parts = ((template, v),)
    return out


def plain(text: str) -> Said:
    """Words said by no template, which what is added to them keeps its parts beside."""
    out = Said(text)
    out.parts = ((None, text),)
    return out


def listing(said_as: str, items, call: str, outcome: bool = False) -> dict:
    """A template's variable `listed`: `items` said as `said_as`, kept with the call that lists them — the digest names
    their count and that call; where they are the move's own `outcome` (what an act changed), only past what fits."""
    return {"listed": said_as, "_listed": list(items), "_call": call, **({"_outcome": True} if outcome else {})}


def listed(said_as: str, items, call: str, outcome: bool = False) -> Said:
    """`items` said as `said_as` by no template of their own (`listing`)."""
    return said("LISTED", **listing(said_as, items, call, outcome))


def call(verb: str, **args) -> dict:
    """The one move a step's directive names, as data — chosen where the directive is, so the two cannot disagree: its
    verb and arguments, in a lift's shape (`tools.lift_call` writes it). A reader that named the move from the step's
    `action` alone called a taken whole's part ACCEPT its DELIVER, and a FAIL on the record a PASS (12-10)."""
    return {"verb": verb, **args}


def signal(node, sig: str, **more) -> dict:
    """The signal `sig` on `node` as a step's call (`call`)."""
    return call("signal", task_id=str(node), signal=sig, **more)


def call_of(m: Move) -> dict:
    """A `Move` offered in a directive's words as a step's call (`call`): the node by the argument its verb takes."""
    if m.signal:
        return signal(m.node, m.signal)
    # …a revision with no field to change is refused at the door: its deadline is the one that leaves the contract as it stands
    more = {"record_verdict": {"verdict": VERDICT}, "revise": {"deadline": "<deadline>"}}.get(m.verb, {})
    return call(m.verb, **{{"decompose": "parent_id", "auto_decompose": "root_id"}.get(m.verb, "task_id"): m.node}, **more)


def first_call(engine, moves) -> Optional[dict]:
    """The call of the first of `moves` its asker's door takes — the order `Engine.offer` says them in."""
    free = [m for m in moves if door_holder(engine, m.verb, m.node, m.signal) is None] or list(moves)
    return call_of(free[0]) if free else None


#: the call of a step whose directive asks the reader's judgment of a delivery: his verdict, either way
VERDICT = f"{Signal.PASS.name}|{Signal.FAIL.name}"
#: what a call's reader writes in it: a delivery's result, a dispute's corrected contract, a reason, the person's words
RESULT, NEW_SPEC, WHY, CRITERIA = "<result>", "<the whole corrected contract>", "<why>", "<the failed criteria>"


def persons(by: str) -> str:
    """What every reader of a move that is the person's own is told beside it (`NodeSteps._whose`) — his own agent
    included: told only whose it was, it answered his dispute in his name (critic over f908e0a4). No quote of his is
    asked: his login signs it, by the criteria (his word, 12-04)."""
    return f"{by}'s, the person's: show them, and send what they decide"


def _dep_wait_opens(engine, t, own: list, open_prod) -> "Said":
    """What opens a consumer's wait on its producers: their PASS, or its issuer's retraction of an edge of its own (the
    producers `own`) — said with whose move that is (`_issuer`) and the producers whose edge the door offers him freely
    (`_free`), where the offer is no more than those (`_plain`)."""
    moves = [Move("remove_dependency", str(t.id), SAYS["DEP_WAIT_DROP"].format(p=p, t=t.id)) for p in own]
    free = [p for p, m in zip(own, moves) if engine.offer(m) == m.say]
    offered = engine.offer(*moves)
    return said("DEP_WAIT_OPENS", producers=", ".join(open_prod), _issuer=str(engine.graph.issuer_of(t.id)),
                _free=free, _plain=offered == ", or ".join(m.say for p, m in zip(own, moves) if p in free)) + offered


def _carry_on(engine, t, kids, nm, _deps_ready, gated: bool):
    """THE MOVE A TAKEN WHOLE'S EXECUTOR CAN MAKE NOW (Inv-8: EXECUTING's owner is the executor) — or None. The
    frontier read every taken node with unfinished parts as "its frontier is elsewhere": nine of his seams taken by a
    stream gave zero steps, and the hold reading the frontier let the console go with every one owed (the author,
    2026-11-23: «держать хук должен на шве»). The move is the work's own, read off the states: a part offered to
    this holder that he can take now — its producers passed, its parent's plan not holding it — or one not yet
    issued, whatever stands offered to others or is in work beside it. With none, his moves wait on another's
    (a part's consent, delivery or producer: their clock, their steps, or the walk's own end naming who waits on
    whom) — DELIVER, BLOCK and CHALLENGE stay open to him, and nothing holds him on them."""
    takeable = [str(k.id) for k in kids if k.state == State.IDLE or (
        k.state == State.OFFERED and k.assignee == t.assignee and _deps_ready(k.id)
        and not (gated and engine.execution_blocked_by(k.id) is not None))]
    if not takeable:
        return None
    # …its move is the part's: the ACCEPT of one offered to him, else the issue of one not yet issued — never the
    # whole's DELIVER, which the engine takes over parts unfinished (12-10)
    first = next((k for k in kids if str(k.id) in takeable and k.state == State.OFFERED), None)
    return (6, t, Action.EXECUTE, said("CARRY_ON", id=str(t.id), name=nm, _parts=takeable[:5], _more=len(takeable) > 5,
                                       parts=f"{', '.join(takeable[:5])}{' …' if len(takeable) > 5 else ''}"),
            signal(first.id, "ACCEPT") if first is not None else signal(takeable[0], "ASSIGN"))


class NodeSteps:
    """The move one node owes now, and its words: whose it is, which verb, what the directive says — read off the node,
    its children and its record. The frontier asks it per node; it walks nothing."""

    def __init__(self, engine):
        self.engine = engine

    def fails_through_parts(self, t) -> dict:
        """{criterion of this whole: [its parts that FAILed on their current version]} — the criteria its FAIL through
        them names (Inv-3), empty where no part mapped to a criterion is in rework."""
        failing = {str(k.id) for k in self.engine.graph.get_active_children(t.id) if self.engine.in_rework(k)}
        out: dict = {}
        for m in t.criterion_mappings:
            if str(m.child_id) in failing:
                out.setdefault(m.criterion_name, []).append(str(m.child_id))
        return out

    def _plan_repair_before_signing(self, t, nm):
        """The step for a delivered node whose PASS is refused by rule — or None if none is.

        `pass_blocked_by` is the one owner of "why a PASS here is refused whoever signs it", and the
        VALIDATING branch — the only branch that ever advises a PASS — did not consult it. A parent
        whose children have all settled but whose own plan has since gone red (a covering child
        CANCELled, a criterion added) was told "signal PASS if every criterion holds" and had every
        PASS refused: `cannot PASS root: its own decomposition does not pass the Syntactic level NOW
        (§9.5)`. The repair is the step, exactly as it is for a re-delivery a plan cannot save.
        """
        # an observation ground is not a plan repair (`_observation_step`), and a verdict on the record is signed
        # before one; a split owed is the step whatever is recorded — observing the delivery first was paid for
        # and then refused, and after a FAIL the re-delivery is refused until the split (critic, 2026-09-28)
        blocked = self.engine.pass_blocked_by(t.id)
        if blocked is None or blocked.get("kind") in ("observed_fail", "unobserved") or (
                blocked.get("kind") != "split_owed" and self.engine.current_exec_verdict(t.id) is not None):
            return None
        return (1, t, Action.VALIDATE,
                f"REPAIR THE PLAN of '{t.id}' ({nm}) before signing anything: {blocked['why']} "
                f"A PASS here is refused by rule whoever signs it. {blocked['opens_with']}",
                call("auto_decompose", root_id=str(t.id)) if blocked.get("kind") == "split_owed" else
                call("decompose", parent_id=str(t.id)))

    def _step_for_a_delivered_node(self, t, nm, crits):
        """What is owed on a node whose delivery is waiting for a verdict — or None.

        The largest of `step_for`'s seven answers, and the only one that ever advises a
        PASS: sign a verdict already on the record, repair a plan that refuses one, or validate
        a delivery nothing has validated yet. It sat inside the seven-way body and made that
        function answer more than one question at a time.
        """
        # …AND IF A PASS HERE IS REFUSED BY RULE, SAY THAT FIRST. `pass_blocked_by` is the one
        # owner of "why a PASS on this node would be refused whoever signs it", and this branch
        # — the only branch that ever advises a PASS — did not consult it. A parent whose
        # children have all settled but whose own plan has since gone red (a covering child
        # CANCELled, a criterion added) was told "signal PASS if every criterion holds" and had
        # every PASS refused: `cannot PASS root: its own decomposition does not pass the
        # Syntactic level NOW (§9.5)`. The repair is the step, exactly as it is for a
        # re-delivery a plan cannot save.
        # …BUT NOT AHEAD OF A VERDICT ALREADY ON THE RECORD. `pass_blocked_by` answers about a PASS,
        # and a FAIL is not gated by it — so this step, put first, replaced "advising a signal the
        # engine refuses" with something worse: it hid the FAIL the engine ACCEPTS behind a repair
        # the engine refuses. Measured: a root with a recorded FAIL and a cancelled coverer was told
        # to map the criterion (refused then — the child was DONE and a `covers` read as its revision), or to
        # edit the contract (refused then — `would_destroy_coverage`), while `signal FAIL` was accepted
        # and moved the node to REWORKING. The recorded verdict is the step whenever there is one.
        # …AND A WHOLE OVER A PART THAT FAILED HAS ITS VERDICT ALREADY: a whole is not attained while a part fails
        # (Thm 1). Listed as a wait for the part's rework, it waited in VALIDATING across that rework past T_validate
        # and escalated, its holder never told the move (critic, 2026-09-28, SEMI).
        if (through := self.fails_through_parts(t)):
            _parts = sorted({k for ks in through.values() for k in ks})
            return (1, t, Action.VALIDATE,
                    f"SIGN THE VERDICT on '{t.id}' ({nm}) — FAIL on {', '.join(through)}: its part(s) "
                    f"{', '.join(_parts)} failed their own criteria, and a whole is not attained while a part fails "
                    f"(Thm 1). `signal(task_id={t.id}, signal=FAIL, failed_criteria={list(through)})`"
                    + (" — the verdict is the person's: show them, and sign what they decide"
                       if self.engine.persons_verdict(t.id) else "")
                    + "; it is re-delivered once those parts have passed.",
                    signal(t.id, Signal.FAIL.name, failed_criteria=list(through)))
        if (_repair := self._plan_repair_before_signing(t, nm)) is not None:
            return _repair
        if self.engine.left_to_him(t.id) and self.engine.his_to_make(t.id):
            # …left to the person by the machine that issues for him: the question is answered, no verdict is signed
            return (1, t, Action.RESOLVE, f"DECIDE on '{t.id}' ({nm}): {self.engine.issuer_moves_on(t.id)}",
                    first_call(self.engine, self.engine.undecided_lifts(t.id)))
        # …AND WHETHER AN INSTRUMENT HAS ALREADY TRIED AND COME BACK WITH NOTHING. The engine
        # stores every refused report on the node, with a count, and tells the CALLER of
        # `validate_result` what it means — but the caller of a hand-driven validation is not
        # the person who comes back to the graph later, and the step they read said "VALIDATE
        # this" as though nothing had happened. Three doors measured the consequence as the same
        # symptom: a node sitting in VALIDATING for twelve minutes, forty-five minutes, or
        # "forever", with the frontier cheerfully naming a step that was never going to
        # complete (wave 23, 2026-09-03). The dispatcher's own path has said this since August
        # (`_validation_parked`); the hand-driven one had the fact and no reader.
        _bot = self._bottom_attempts(t)
        _bot_note = (f" NOTE: {_bot} instrument report(s) on THIS delivery produced no verdict "
                     f"(⊥ is not a pass, §2.3) — `get_verdict(task_id={t.id})` shows what they did "
                     f"manage to check. "
                     + ("Re-running the same tier usually returns the same gap: try a stronger "
                        "model, or record your own verdict with what you observed."
                        if not self.engine.validation_spent(t.id) else
                        "Do NOT run the same tier again, nor another: its ⊥ is recorded, and no validator runs "
                        "on it again. Its delivery is "
                        + self.engine.undecided_said(t.id) + " — " + self.engine.undecided_moves(t.id) + ".")
                     if _bot else "")
        # …and said on the OBSERVE step too: a delivery no appointed observer has read is exactly the one an
        # instrument came back from with ⊥, and that step returned before the note was ever built — the same
        # "VALIDATE this" silence, one branch earlier.
        # …AND WHAT THE OBSERVATION OF THIS DELIVERY ALLOWS, from the same predicate the PASS gate reads:
        # a record on file is not always one a PASS may stand on (the executor's self-check, a passer-by's
        # hand), and an appointed observer's FAIL stands whatever was recorded after it.
        _cur = self.engine.current_exec_verdict(t.id)
        if (_ob := observation_blocker(self.engine.graph, t, self.engine.graph.audit)) is not None and (
                (_ob["kind"] == "observed_fail" and str((_cur or {}).get("verdict")) != Verdict.FAIL)
                or _ob["kind"] == "unobserved"):
            return (1, t, Action.VALIDATE,
                    (f"SIGN THE VERDICT on '{t.id}' ({nm}) — FAIL: " if _ob["kind"] == "observed_fail"
                     else f"{OBSERVE} of '{t.id}' ({nm}) before any PASS: ")
                    + f"{_ob['why']}. "
                    # …but no validator observes a delivery whose ⊥ is recorded: the door refuses it (`validation_spent`)
                    + (_bot_note.lstrip()
                       if _ob["kind"] == "unobserved" and self.engine.validation_spent(t.id) and _bot_note else
                       f"Its ⊥ on this delivery is recorded, so no validator run is asked of it again. Its delivery is "
                       f"{self.engine.undecided_said(t.id)} — {self.engine.undecided_moves(t.id)}."
                       if _ob["kind"] == "unobserved" and self.engine.validation_spent(t.id) else
                       f"{_ob['opens_with'][:1].upper()}{_ob['opens_with'][1:]}."
                       + (_bot_note if _ob["kind"] == "unobserved" else "")),
                    signal(t.id, Signal.FAIL.name, failed_criteria=list(_ob.get("fails") or ())) if _ob["kind"] == "observed_fail"
                    else first_call(self.engine, self.engine.undecided_lifts(t.id)) if self.engine.validation_spent(t.id)
                    else call("validate_result", task_id=str(t.id)))
        # On a SEAM, say what a PASS costs before it is refused. The directive read "signal
        # PASS if every criterion holds" to everyone, including the very executor whose PASS
        # the gate rejects (§10.3) — so a person following it literally walked into the
        # refusal, and one who happened to hold both roles walked into the belief that they
        # had signed something. The instrument is named here, where the reader already is.
        seam = self.engine.graph.is_public(t)
        if (_rec := self.engine.current_exec_verdict(t.id)) is not None:
            # THE VALIDATION IS DONE; ONLY THE SIGNATURE IS MISSING. The step still read "check
            # the deliverable against criteria …" after the validator had reported on THIS
            # delivery, so the reader either ran a second instrument over the same artifact
            # or waited for a report already on the record (measured on the human door
            # 2026-08-22). What is owed here is the signal, and the record is what it is
            # signed on — `get_verdict` reads it in full.
            _f = _rec.get("failed_criteria") or []
            # …a session's one-word FAIL names no criterion, and is a FAIL
            _failed = _rec.get("verdict") == Verdict.FAIL
            cand = (1, t, Action.VALIDATE,
                    # …AND CALL IT WHAT IT IS. On an internal node the record is legitimately
                    # the executor's own self-check (§10.3) — and this sentence called that
                    # "an independent verdict … by agent", where `agent` was the executor who
                    # had just delivered it (agent door, 2026-09-02). The record says which kind
                    # of party produced it; the directive has to read the same field.
                    f"SIGN THE VERDICT on '{t.id}' ({nm}): "
                    + ("the executor's own self-check for THIS delivery is on the record "
                       "(§10.3 lets an internal node self-verify)"
                       if is_its_executor(t, _rec.get("validator"))
                       else "the person's own verdict on THIS delivery stands on the record"
                       if str(_rec.get("validator")) in PERSONS_NAMES
                       else "an independent verdict for THIS delivery is already on the record")
                    + (f" by {_rec['validator']}" if _rec.get("validator") and str(_rec["validator"]) not in PERSONS_NAMES else "")
                    + (f", made by {hands}'s unattended session" if (hands := _rec.get("performed_by")) else "")
                    + " — " + (f"{Verdict.FAIL} on {', '.join(map(str, _f))}" if _f
                                else f"{Verdict.FAIL}, naming no criterion" if _failed else str(Verdict.PASS))
                    # …and a check of the same delivery that decided nothing stands beside a self-check, never under
                    # it: ⊥ is no verdict and does not displace the record (§11.3, §12.2), nor is it a pass (§2.3)
                    + (f" — beside it, a check of THIS delivery left it {self.engine.undecided_said(t.id)} (⊥)"
                       if is_its_executor(t, _rec.get("validator"))
                       and self.engine.refused_report_for_this_delivery(t.id) is not None else "")
                    + (f". {theirs}." if (theirs := self.engine.persons_verdict(t.id)) else
                       f". Read it with `get_verdict(task_id={t.id})`, then signal "
                       + (f"{Verdict.FAIL} with those criteria." if _f else
                          f"{Verdict.FAIL} with the criteria it is about." if _failed else f"{Verdict.PASS}."))
                    + (" `validate_result` checks it first if you want it checked."
                       if is_its_executor(t, _rec.get("validator")) and self.engine.held_in_chat(t.id)
                       else "" if is_its_executor(t, _rec.get("validator")) else
                       " Validating it again would validate the same artifact twice.")
                    + (f" NOTE: {_beside}." if (_beside := self.engine.fails_beside(t.id)) else "")
                    + self._answered_note(t),
                    signal(t.id, Signal.FAIL.name, failed_criteria=list(map(str, _f)) or CRITERIA)
                    if _f or _failed else signal(t.id, Signal.PASS.name))
            return cand
        # …and the ISSUER's own share of the same fact: a criterion that has failed round
        # after round is a criterion to re-read, not only a delivery to validate. The engine
        # knows the count; whoever holds the verdict was never told it.
        _stuck_note = (f" NOTE: {', '.join(_st)} has failed {self.engine.CONTRACT_SUSPECT_ROUNDS} "
                       f"rounds running here. If the criterion cannot be met as written, the "
                       f"repair is the CONTRACT — `edit_criteria(task_id={t.id}, criteria=<criteria>)` (a revision, "
                       f"Inv-1) — not another FAIL."
                       if (_st := self.engine.stuck_on(t.id)) else "")
        if seam and self.engine.validation_spent(t.id):
            # …the seam's validation spent: no check is left to run or sign on, and the step names the lift its call
            # makes — one move, its head and its call (§12.16 (ii))
            return (1, t, Action.REVISE, f"DECIDE on '{t.id}' ({nm}): its delivery is {self.engine.undecided_said(t.id)}"
                    f" — {self.engine.undecided_moves(t.id)}." + _stuck_note + self._answered_note(t),
                    first_call(self.engine, self.engine.undecided_lifts(t.id)))
        cand = (1, t, Action.VALIDATE,
                f"VALIDATE '{t.id}' ({nm}): check the deliverable against criteria {crits}; signal "
                f"PASS if every criterion holds, else FAIL with the failed criteria."
                + _bot_note
                + _stuck_note
                + (f" NOTE: {_beside}." if (_beside := self.engine.fails_beside(t.id)) else "")
                + (f" This node is a SEAM, so its own executor ({t.assignee}) cannot sign a "
                   f"PASS until an INDEPENDENT verdict is on the record for this delivery — "
                   + ("" if self.engine.validation_spent(t.id) else
                      "`validate_result` (a fresh read-only agent that RUNS the criteria) or ")
                   + f"`record_verdict` by another person. With one recorded, the signal is "
                   f"accepted from them as usual." if seam else "")
                + self._answered_note(t),
                # …at a seam no PASS stands before an independent verdict on the record (§10.3): that is the move
                call("validate_result", task_id=str(t.id)) if seam else signal(t.id, VERDICT))
        return cand

    def _answered_note(self, t) -> str:
        """What of the node's Level-2 review its owner answered rather than a pin, for the verdict that signs it: the
        owner's judgment is carried, its independent reader the issuer at this seam (§10.3), where an unwritten criterion
        is read (§8.3) — said at the verdict, never gating it."""
        up = self.engine.graph.get_parent(t.id)
        if not (said := owners_answers(self.engine.get_critique(t.id))
                + owners_answers(self.engine.get_critique(up.id) if up is not None else None, part=str(t.id))
                + self.engine.reopened(t)):
            return ""
        return (f" NOTE (§10.3): {len(said)} finding(s) of the review of '{t.id}' were answered by its owner, not by a "
                f"pin — {'; '.join(said[:5])}" + (f"; and {len(said) - 5} more" if len(said) > 5 else "")
                + f". Read them at your verdict: `get_review(task_id={t.id})`.")

    def _parked_step(self, t, nm):
        """The issuer's step on a node whose executor is parked — its place past its disk bound, the user's alone
        to lift or its issuer's to cancel; or stopped without a signal — else None."""
        if (past := self.engine.parking.execution_park_said(t)) and users_criteria(self.engine.graph, t):
            # …the user's (`users_criteria`: an AUTO root, a part of their plan): no system move lifts it, none offered
            # (critic: CANCEL offered as the system's, while the machine issuer stopped the run telling the user to restart)
            return (2, t, Action.REVISE, f"ITS EXECUTOR CANNOT GO ON on '{t.id}' ({nm}): {past}; {USERS_WAY}.", None)
        if past:
            # ITS PLACE IS PAST ITS DISK BOUND — a new version or another executor works in the same place, whose
            # charge stands, and is ended again within seconds: the parked directive below offered exactly those moves
            cancel = Move("signal", str(t.id), f"`signal(task_id={t.id}, signal=CANCEL)` " + (
                "(it abandons the goal: nothing above it re-issues the work)"
                if self.engine.graph.get_parent(t.id) is None else
                "(its parent's split can issue the work anew, in a place of its own)"), Signal.CANCEL.name)
            return (2, t, Action.REVISE,
                    f"ITS EXECUTOR CANNOT GO ON on '{t.id}' ({nm}): {past}. " + self.engine.offer(
                        cancel, lead="The move is its issuer's: ") + " Else only the installation's user lifts it: a "
                    "server restart counts the place again from what it then holds (the bound, GFSO_NODE_DISK and "
                    "GFSO_NODE_FILES, is theirs too).", first_call(self.engine, [cancel]))
        if self.engine.parking.is_execution_parked(t):
            # ITS EXECUTOR STOPPED — the step is the ISSUER's, not a wait on the executor: the door
            # otherwise showed "NOT YOURS … in hand, not stuck" and a waiting issuer never returned.
            moves = (Move("revise", str(t.id), f"`revise(task_id={t.id}, spec=<the corrected contract>)` (a new packet version starts a fresh run "
                                               f"over what is already there — narrow or split the contract if one "
                                               f"run cannot carry it)"), *_handed_on(t))
            return (2, t, Action.REVISE,
                    f"ITS EXECUTOR STOPPED WITHOUT A SIGNAL on '{t.id}' ({nm})"
                    + (f": {note}. " if (note := self.engine.parking.execution_park_note(t)) else
                       ", twice: each run ended with no readable report (a run cut at its turn cap, a crash, a malformed "
                       "answer). ") + "Nothing was signalled and nothing will be — only the deadline would move it. "
                    f"Its work so far is on disk. " + self.engine.offer(*moves, lead="The moves are its issuer's: ") + ".",
                    first_call(self.engine, moves))
        return None

    def step_for(self, t, kids, crits, nm, cands, held, _deps_ready, _passed, work_beneath=False):
        """What the holder of this node is asked to do next — one answer per state.

        Sign a verdict already on the record · validate one that is not · repair a plan a
        re-delivery cannot save · fix what failed · take the node · aggregate · confirm a
        cancellation. Seven answers to one question, which is not the question the plan gate
        answers, and they shared a body with it. None = nothing to offer for this node."""
        if not kids and t.state in (State.OFFERED, State.EXECUTING, State.REWORKING) and (
                owed := self.engine.split_owed(t.id)):
            # ITS SPLIT IS OWED — its DELIVER as a leaf is refused and no session is spent on it, so the step is the
            # split; said as such, where the parked directive blamed a crash and offered moves that bought two more
            # refused sessions each (critic, 2026-09-28)
            return (2, t, Action.REVISE,
                    f"ITS SPLIT IS OWED on '{t.id}' ({nm}): {owed['why']}. It is not delivered as a leaf and no "
                    f"executor session is started on it. The step: {owed['opens_with']}.", call("auto_decompose", root_id=str(t.id)))
        if (parked := self._parked_step(t, nm)) is not None:
            cand = parked
        elif t.state == State.VALIDATING:
            return self._step_for_a_delivered_node(t, nm, crits)
        elif self.engine.in_rework(t) and (_refusal := self.engine.redelivery_refusal(t)):
            # THE DIRECTIVE MUST NOT ASK FOR A DELIVERY THE GATE WILL REFUSE. When the failed
            # criteria are covered by children nobody touched, contact refuted the DECOMPOSITION
            # and a re-DELIVER is rejected on arrival (§15.4 q_D, FM-1.d/f) — but the step still
            # read "fix exactly what failed, then DELIVER again". Measured 2026-08-20 on a
            # measurement run: three full rework rounds against that wall, ~13 minutes and two
            # executor calls each, and the run ended `redelivery_refused` with the graph exactly
            # where it started. The engine already knows the repair; this is it, said BEFORE the
            # work rather than after.
            cand = (2, t, Action.REVISE,
                    f"REPAIR THE PLAN of '{t.id}' ({nm}) — a re-DELIVER here is REFUSED, and "
                    f"redoing the aggregate cannot help: {_refusal}", call("decompose", parent_id=str(t.id)))
        elif self.engine.in_rework(t):
            if not _deps_ready(t.id):
                return None  # same dep order as EXECUTING: a rework against an input that does not
                          # exist yet can only re-BLOCK (the directive used to send it anyway)
            # …AND THE OTHER ROUTE, WHEN IT IS THE CONTRACT THAT CANNOT HOLD. The directive said
            # "fix exactly what failed, then DELIVER again" and nothing else, so an executor
            # facing an unsatisfiable criterion obeyed it five times over (measured 2026-08-22).
            # The channel for "this criterion is wrong" is CHALLENGE, admitted from REWORKING
            # since v4.1 (§12.4) precisely because that is where such a defect is met — and it
            # carries the dispute's own two closures, which BLOCK does not.
            _stuck = self.engine.stuck_on(t.id)
            # …AND NAME WHAT FAILED, or stop claiming a failure. "Fix exactly what failed" is
            # unfollowable when nothing on the record says what did — and a wave read exactly that
            # on a node whose reports carried an empty `failed_criteria` (agent door, 2026-09-02).
            # Inv-3 makes a FAIL name its criteria, so a rework with none named is a state to
            # explain, not a verdict to relay.
            _failed, head = self._fix_head(t, nm)
            cand = (2, t, Action.FIX,
                    head + self._checked_first(t) + f"{self._rework_feedback(t.id)}"
                    + (f" | {', '.join(_stuck)} has now failed {self.engine.CONTRACT_SUSPECT_ROUNDS} "
                       f"rounds running. If it cannot be met AS WRITTEN, do not deliver against "
                       f"it a fourth time — send "
                       f"CHALLENGE(reason=\"<why the criterion cannot hold>\"), naming that "
                       f"criterion: the issuer answers it either by ACCEPT_CHALLENGE, which "
                       f"changes the contract and returns this node to OFFERED for your consent "
                       f"(Inv-1), or by REJECT_CHALLENGE with his justification. BLOCK is for a "
                       f"blocker outside the contract; it has neither of those closures."
                       if _stuck else ""), signal(t.id, "DELIVER", result=RESULT))
        elif t.state == State.EXECUTING and not kids:
            if not _deps_ready(t.id):
                return None  # a consumer waits until its producers PASS — do them first (dep order)
            cand = (3, t, Action.EXECUTE,
                    said("EXECUTE_LEAF", id=str(t.id), name=nm, criteria=crits) + self._checked_first(t),
                    signal(t.id, "DELIVER", result=RESULT))
        elif t.state == State.OFFERED and kids and work_beneath:
            # a re-authored parent dropped back to OFFERED while work goes on beneath it — re-ACCEPT it BEFORE driving
            # its subtree, so the graph doesn't finish all children while the parent still shows 'accept' (obs: odd
            # ordering). With nothing under way beneath, it is a standing offer like any other (below): its owner may
            # abstain (§12.9), so it never outranks work already consented (a person-held graph, 2026-11-18)
            cand = (0, t, Action.ACCEPT,
                    f"RE-ACCEPT '{t.id}' ({nm}): it was re-authored → signal ACCEPT to put it back to work "
                    f"(its existing subtree is retained). Then its children proceed.", signal(t.id, "ACCEPT"))
        elif t.state == State.OFFERED:
            if not kids and not _deps_ready(t.id):
                return None  # a leaf whose producers have not passed is not takeable yet — the
                          # frontier used to hand it out anyway, and whoever took it discovered
                          # the missing input by BLOCKing on it. (The re-ACCEPT of a PARENT above
                          # is deliberately not gated: consent to resume is what lets its subtree
                          # run at all.)
            if self.engine.validates and (_shut := self.engine.execution_blocked_by(t.id)) is not None:
                # THE FRONTIER MUST NOT OFFER WHAT THE ENGINE REFUSES. This node's ACCEPT is
                # gated on its PARENT's plan being checked (§11.5), and the step above says so —
                # but the child was still listed as takeable, `mine: true`, with a directive to
                # signal ACCEPT. Whoever obeyed spent the call to be told no (measured on the MCP
                # door 2026-08-21). The parent's plan step is the real one; this reappears the
                # moment it is discharged.
                held.append(Wait(task_id=str(t.id), state=t.state.name, assignee=t.assignee,
                                 kind="plan",
                                 waits_on=(_shut.get("waits_on") or f"the plan of '{_shut['parent_id']}'",),
                                 why=_shut["why"], opens_with=_shut["opens_with"]).as_dict())
                return None
            cand = (4, t, Action.ACCEPT,
                    said("TAKE_SPLIT", id=str(t.id), name=nm, parts=parts_said(self.engine, kids, _passed)) if kids else
                    said("TAKE_LEAF", id=str(t.id), name=nm, criteria=crits), signal(t.id, "ACCEPT"))
        elif t.state == State.BLOCKED:
            # …AND THE MOVES NAMED HERE ARE THE OWNER'S OWN. BLOCKED's owner is the ISSUER (Inv-8),
            # and this line said only "clear the blocker" — an act of another executor and another
            # issuer, which §12.16's conformance clause (ii) excludes as a lift ("never only by the
            # counterparty"). The refusal inside `RESOLVE_BLOCK` was repaired first and is read only
            # AFTER someone has sent the signal and been told no; this is the text a driving agent
            # reads on every `next_steps` loop, so the stale sentence sat at the door that matters.
            # Found by an outside review of that very repair (2026-09-23) — a rule fixed at one door
            # and not the next, which is this repository's own recurring class.
            _bl = self.open_blockers(t)
            cand = (5, t, Action.RESOLVE,
                    f"'{t.id}' ({nm}) is BLOCKED"
                    + (f" on {', '.join(_bl)}" if _bl else "")
                    + (f" with a delivery of its own undecided — «{standing_block(self.engine.audit_log(t.id)).reason}»"
                       if not self.engine.asked_of_him(t.id) and self.engine.undecided_below(t.id) else "")
                    + (f". {theirs} (Inv-8: BLOCKED's owner is the issuer). If the "
                       if (theirs := self.engine.persons_answer(t.id)) else
                       ". It is YOURS to move (Inv-8: BLOCKED's owner is the issuer). If the ")
                    + "blocker is genuinely gone: RESOLVE_BLOCK. If you worked around it: "
                      "RESOLVE_BLOCK(external=true). If the edge was misattributed: RESOLVE_BLOCK "
                      "with a corrected `blocker_task_ids`. If the contract no longer needs that "
                      "input: `remove_dependency` and then revise it. If the goal is off: CANCEL. "
                      "Otherwise this is an honest wait — the state is bounded and hands you the "
                      "decision at ESCALATED."
                    + self.engine.up_said(t) + (f" But no wait ends this one: {_order} — answer the block (refute what it names "
                       f"with RESOLVE_BLOCK external=true, re-issue it, or CANCEL), or reshape the split." if (
                        _order := self.engine.order_refuted_by(t.id)) else ""),
                    # …refused while a producer it names stands open: then its move is that producer's (`by_producers`)
                    None if _bl else signal(t.id, "RESOLVE_BLOCK"))
        elif t.state == State.CHALLENGED:
            # The dispute is the ISSUER's to close (Inv-8, §12.13), and it has exactly two closures.
            # Before v4.1 this state was reachable only before consent, so the frontier never listed
            # it and a post-consent challenge would now stop the subtree with nobody told whose move
            # it was — the ownerless gap this whole revision exists against, one state over.
            system = is_auto_root(self.engine.graph, t) and not self.engine.stops.paused() \
                and not self.engine.held_above(t.id)
            cand = (2, t, Action.RESOLVE,
                    f"'{t.id}' ({nm}) is CHALLENGED — its executor disputes the contract: "
                    f"\"{(self.engine.challenge_reason(t.id) or '')[:VERDICT_FIELD_CHARS]}\". "
                    # …AND AT AN AUTO ROOT THE SYSTEM ANSWERS THE DISPUTE while the run runs: told "nothing moves until you
                    # close it", a customer stopped the whole run to ask the person what the system closed a minute later
                    # (fresh install, run B, 2026-11-04)
                    + ("The system answers this dispute by itself and the work goes on: keep waiting."
                       if system else
                    # …AND WHERE THE ISSUER IS THE PERSON, THE ANSWER IS THEIRS: told "This is YOURS", their agent
                    # answered the question it had put to them by its own CHALLENGE, in their name (critic, in-process)
                       f"{theirs}; nothing moves until it is closed: ACCEPT_CHALLENGE with the new spec if they find "
                       f"the dispute right, REJECT_CHALLENGE with their justification if the contract stands, or CANCEL "
                       f"if the goal is off."
                       if (theirs := self.engine.persons_answer(t.id)) else
                       f"This is YOURS and nothing moves until you close it: ACCEPT_CHALLENGE with the new spec if "
                       f"the dispute is right (the node returns to OFFERED and its executor consents afresh), or "
                       f"REJECT_CHALLENGE with the justification if the contract stands." + self.engine.up_said(t)),
                    # …each closure with what it must carry: never a bare call that closes the dispute empty — an
                    # ACCEPT_CHALLENGE with no contract leaves it unchanged, a REJECT_CHALLENGE with no reason is refused
                    None if system else signal(t.id, "ACCEPT_CHALLENGE|REJECT_CHALLENGE",
                                               new_spec=NEW_SPEC, justification=WHY))
        elif t.state == State.EXECUTING and kids and all(_passed(k) for k in kids):
            cand = self._aggregate_or_repair(t, nm, crits)
        elif t.state == State.CANCELLING:
            # settlement of the cancellation handshake (§12.6) — never preempts real work (lowest priority)
            cand = (7, t, Action.CONFIRM_CANCEL,
                    f"CONFIRM cancellation of '{t.id}' ({nm}): signal CONFIRM_CANCEL, reporting the in-flight "
                    f"state at cancellation (what was done/undone) via `in_flight`.", signal(t.id, "CONFIRM_CANCEL"))
        else:
            # EXECUTING with unfinished children: its holder's move where he can make one now (`_carry_on`), else
            # elsewhere; terminal or IDLE: none
            return _carry_on(self.engine, t, kids, nm, _deps_ready, self.engine.validates) if t.state == State.EXECUTING and kids else None

        return cand

    def open_blockers(self, t) -> list[str]:
        """The producers a BLOCKED node's Dep edges name that have not passed — its RESOLVE_BLOCK is refused while any
        stands."""
        return sorted({str(e.from_id) for e in self.engine.graph.dep_edges() if str(e.to_id) == str(t.id)
                       and not settled_positive(self.engine.graph.get_task(e.from_id))})

    def by_producers(self, cands: list) -> list:
        """The candidates, a block waiting on its own issuer's open producer given that producer's move as its call — the
        one move that ends it; on another's producer it stays a wait (None)."""
        own = lambda c: self.engine.owner_of(str(c[1].id), "issuer" if step_role(self.engine, c[1], c[2]) == "issuer"
                                             else "split")
        mine = {str(c[1].id): c for c in cands if c[4] is not None}
        out = []
        for c in cands:
            if c[2] == Action.RESOLVE and c[1].state == State.BLOCKED and c[4] is None:
                who = self.engine.owner_of(str(c[1].id), "issuer")
                c = (*c[:4], next((mine[p][4] for p in self.open_blockers(c[1]) if p in mine and own(mine[p]) == who),
                                  None))
            out.append(c)
        return out

    def plan_gate_step(self, t, kids, crits, nm, cands, held, _passed) -> bool:
        """Whether this node's PLAN, not its own state, decides what happens here (§11.5).

        A parent whose decomposition has an open Syntactic hole or an undischarged Level-2
        finding gates its children's ACCEPT, so the repair is the step ITSELF; a check already
        in flight is not a step at all. Appends to `cands`/`held` exactly as the frontier would
        and answers whether the node is accounted for — the frontier asks nothing else of it.
        """
        # A plan whose causal check is not discharged is the actionable step ITSELF, ahead of the
        # work it gates (§11.5): the engine will refuse those children's ACCEPT, so an agent driving
        # the frontier must be TOLD to review — a gate that only refuses is a wall to walk into.
        # Ordered after validate/rework (finishing delivered work is never blocked by a plan check)
        # and before execute/accept (which it gates). Only while it still gates something: some
        # active child sitting in OFFERED, waiting to start.
        # THE PLAN STEP IS ABOUT THE PLAN, NOT ABOUT WHERE THE PARENT STANDS. This asked for
        # EXECUTING, and a parent that has DELIVERED sits in VALIDATING — so a repair made from
        # REWORKING (revise the plan, re-open the children, re-deliver) landed in exactly the
        # state where no step existed at all: the children were held by the gate, the parent's
        # own validation is skipped while they are unsettled, and the frontier went empty.
        # Measured on the E3 arm 2026-08-21: 51 minutes of a live run with nothing to do and
        # nothing said. Any non-terminal parent whose children wait on its plan gets the step.
        # …AND A NODE WAITING FOR ITS ISSUER IS NOT ASKING FOR ITS PLAN TO BE CHECKED. An ESCALATED parent
        # was told to `review_decomposition`, an act its state does not admit at all (CANCEL and
        # ASSIGN are), while the decision that would actually move it went unnamed — and precisely
        # when the node HAS a subtree, which is the delegated case this whole rule is for. A door
        # may not name an act the FSM refuses; the first thing here is whose move it is.
        if t.state == State.ESCALATED:
            cands.append((0.5, t, Action.REVISE,
                          f"DECIDE on '{t.id}' ({nm}): {self.engine.issuer_moves_on(t.id)}",
                          first_call(self.engine, self.engine.undecided_lifts(t.id))
                          if self.engine.undecided_at_the_lapse(t.id) else call("revise", task_id=str(t.id))))
            return True
        # …nor a CHALLENGED one: the dispute is its issuer's to close (Inv-8, §12.13), and the contract the split is
        # read against may change by that closure (ACCEPT_CHALLENGE installs a new packet, §11.3). Told to close its plan's
        # gaps, the executor was held on repairs it does not owe while the issuer's step went unnamed (12-06, ten
        # directions of the dev graph): the state's own step names the move
        if t.state == State.CHALLENGED:
            return _its_answer_is_held(self.engine, t, held)
        # …where the plan gate HOLDS a child — the decomposer's own, or one the system would start (C9-L2): a child
        # another party takes may ACCEPT, so a step "its children cannot start" there says more than the gate (r13)
        _gating = (kids and self.engine.validates and not _passed(t)
                   and any(k.state == State.OFFERED and self.engine.execution_blocked_by(k.id) is not None
                           for k in kids))
        if kids and not _passed(t) and (_holes := self.engine.split_holes(t.id)):
            # A HOLE OPENED AFTER THE ADMISSION — a revision of the contract, a child cancelled — is a flag on the plan
            # for its decomposer (§12.10), not a hold on work already issued: the Syntactic level gates the admission,
            # where he can lift it (corner 9). The repair is named. With the Level-2 gate on, his OWN children still
            # wait for a current review, which runs once these are repaired (C9-L2); another executor's child goes on.
            cands.append((2.5, t, Action.CHECK_PLAN,
                          plain(f"REPAIR THE PLAN of '{t.id}' ({nm}): its decomposition no longer passes the "
                                f"Syntactic level (§9.5) — ")
                          + listed("; ".join(f"{h.check_name}: {h.details}" for h in _holes), _holes, "list_holes")
                          + f". `list_holes` shows them across the graph.", call("decompose", parent_id=str(t.id))))
        if _gating and l2_gate_on(self.engine.graph) and "plan" in self.engine.checks_running(t.id):
            return _held_by_check(t, "plan", held)
        if _gating and l2_gate_on(self.engine.graph) and not self.engine.split_holes(t.id):
            open_l2 = self.engine.open_l2_findings(t.id)
            if open_l2 is None:
                cands.append((2.5, t, Action.CHECK_PLAN,
                              said("CHECK_PLAN", id=str(t.id), name=nm, criteria=crits),
                              call("review_decomposition", task_id=str(t.id))))
                return True
            if open_l2:
                _own, why = [g for g in open_l2 if is_undecided(g)], asked_again(self.engine.get_critique(t.id), open_l2)
                cands.append((2.5, t, Action.CHECK_PLAN,
                              # …AS A COUNT AND A LIST, not as a paragraph of interpolated
                              # findings. Eleven were pasted into one wall of text and a reader
                              # counted eleven problems where there were five — the checker's own
                              # fold had already marked some as one obligation in several
                              # wordings (agent door, 2026-09-02).
                              said("CLOSE_GAPS", id=str(t.id), name=nm, n=len(open_l2),
                                   **listing("; ".join(f"({i + 1}) {why.get(g, g)}" for i, g in enumerate(open_l2)), open_l2,
                                              f"get_review(task_id={t.id})"))
                              + (said("UNDECIDED_NOTE", undecided=len(_own), id=str(t.id)) if _own else ""),
                              call("dispute_finding", task_id=str(t.id), criterion=list(open_l2), why=WHY)))
                return True
        return False

    def _fix_head(self, t, nm: str) -> tuple[list, str]:
        """(the criteria the standing FAIL names, the rework step's opening) — the validator's FAIL, else its issuer's own
        over a delivery the validator passed; with none named, a rework to explain, not a verdict to relay (Inv-3)."""
        failed = list((self.engine.current_exec_verdict(t.id) or {}).get("failed_criteria") or ())
        his = list(dict.fromkeys(c for f in self.engine.issuers_fails(t.id) for c in f["criteria"]))
        if failed or his:
            return failed or his, (f"FIX AND RE-DELIVER '{t.id}' ({nm}): {'the validator' if failed else 'its issuer'} "
                                   f"FAILED it on {', '.join(map(str, failed or his))}. Fix exactly that, then DELIVER "
                                   f"again.")
        return [], (f"RE-DELIVER '{t.id}' ({nm}): it is in rework, and no current verdict names a failed criterion — "
                    f"read `get_verdict(task_id={t.id})` before changing anything, because there may be nothing here to fix.")

    def _checked_first(self, t) -> str:
        """The check a DELIVER at a seam the person issued waits for, said in the step that asks for the DELIVER — ""
        elsewhere, and where a registered machine holds it (observed after it lands, `validation.unchecked_at_his_seam`)."""
        if not self.engine.persons_seam(t.id) or party_kind(self.engine.graph, str(t.assignee),
                                                            self.engine.graph.roster or {}) == "machine":
            return ""
        # …and the check that landed last, named: a wait woken by it read the same step for a PASS and a FAIL
        rec = self.engine.current_exec_verdict(t.id) or {}
        tree, verdict, failed = str(rec.get("tree") or ""), rec.get("verdict") or "undecided (⊥)", \
            ", ".join(map(str, rec.get("failed_criteria") or ()))
        landed = (f" The last check, of tree {tree[:12]}, is {verdict}" + (f" on {failed}" if failed else "")
                  + f" (`get_verdict(task_id={t.id})`)." if tree else "")
        return (f" Its DELIVER waits for the validator's check of the tree you hand in: commit the work, have it "
                f"checked — `validate_result(task_id={t.id})` validates your committed tree — and DELIVER that tree once its "
                f"check passes; a tree a FAIL named is not handed in again." + landed)

    def _bottom_attempts(self, task) -> int:
        """How many instrument reports on THIS delivery were refused as ⊥, or 0.

        One reader for a fact three surfaces need: the frontier's directive, `get_verdict`, and
        whoever comes back to a node that has been sitting in VALIDATING. Scoped to the current
        generation, because a count carried across a rework is advice about a delivery nobody made.
        """
        return self.engine.refusals_on_this_delivery(task.id)

    def _aggregate_or_repair(self, t, nm: str, crits) -> tuple:
        """The step for a parent whose children have all passed: integrate them, or repair the plan.

        The second half exists because the two answers were given at once. When contact refuted the
        DECOMPOSITION — the parent's criteria failed while the children covering them are untouched
        since that FAIL — a re-DELIVER is refused on arrival, and this branch was telling the
        executor to aggregate and deliver anyway. Measured on a live run (2026-09-06,
        `http2_protocol`): the refusal and the "AGGREGATE … DELIVER" directive were emitted in the
        same second, the executor obeyed the directive, was refused twice, and the run ended with
        the root still EXECUTING after 93 minutes. The REWORKING branch had learnt this a fortnight
        earlier; the rule has one owner and both branches ask it.
        """
        if (wall := self.engine.redelivery_refusal(t)) is not None:
            return (6, t, Action.REVISE,
                    f"REPAIR THE PLAN of '{t.id}' ({nm}) — do NOT re-deliver it: {wall}",
                    call("decompose", parent_id=str(t.id)))
        left = self.engine.joins.unjoined_parts(t)
        merge = [(k, why) for k, why in left if NOT_ON_ITS_BRANCH not in why]
        lost = [(k, why) for k, why in left if NOT_ON_ITS_BRANCH in why]
        return (6, t, Action.DELIVER,
                f"AGGREGATE '{t.id}' ({nm}): all its children PASSED — integrate them. "
                + (f"These did NOT merge where it works — merge each and resolve, that is this whole's work: "
                   + "; ".join(f"'{k}': {why}" for k, why in merge) + ". " if merge else "")
                + ("These are NOT to be merged — what their PASS accepted is gone from their branch; reopen each: "
                   + "; ".join(f"'{k}': {why}" for k, why in lost) + ". " if lost else "")
                + f"Before you DELIVER, self-check the WHOLE by running: each parent criterion {crits} must hold "
                f"over the REAL integrated result (not mocks, not the children's word for it). "
                f"Signal from what the run actually shows, and name in `serves` the criteria your change serves.",
                signal(t.id, "DELIVER", result=RESULT))

    def _rework_feedback(self, task_id: TaskId) -> str:
        """The validator's failure detail for the current REWORKING, short, for a directive (`rework_findings`)."""
        lines = []
        for c, ev, _ in self.engine.rework_findings(task_id):
            ev = ev.replace("\n", " ")
            # …CUT AT A WORD, AND SAID SO. This sliced at 300 characters mid-token — a directive
            # ending `On column name = ['Al` — so a reader could not tell a truncation from a
            # garbled record, and the rest was reachable only through a verb nobody named it
            # (measured on the agent door 2026-08-22).
            if ev and ev != "passed":
                _short = (ev if len(ev) <= 300 else ev[:300].rsplit(" ", 1)[0]
                          + f"… (the rest: `get_verdict(task_id={task_id})`)")
                lines.append(f"\n  - {c}: {_short}")
            else:
                lines.append(f"\n  - {c}")
        # …and why its issuer FAILed it, in his words: what the repair answers and the next check decides
        lines += [f"\n  - {', '.join(f['criteria']) or 'its verdict'}, FAILed by {f['by']}: {f['said']}"
                  for f in self.engine.issuers_fails(task_id) if f["said"]]
        return " Failed:" + "".join(lines) if lines else ""

    def _whose(self, t, role: str, move: Optional[dict]) -> Optional[dict]:
        """The call, with whose move it is (`by`) where it is one of the person's own on this node (`PERSONS_MOVES`,
        `Engine.his_to_make`): told only the call, an agent signed the person's verdict itself (critic over 92e50175). A
        check's run stays the agent's: labelled the person's, the run he is told to make was held back (over a3bda3a1)."""
        named = (REASSIGN,) if (move or {}).get("verb") == "reassign" else \
            (Signal.ASSIGN.name,) if (move or {}).get("verb") == "edit_criteria" else \
            str((move or {}).get("signal") or "").split("|") if (move or {}).get("verb") == "signal" else ()
        if move is None or role != "issuer" or move.get("task_id", str(t.id)) != str(t.id) or not named \
                or not set(named) <= set(PERSONS_MOVES) or not self.engine.his_to_make(t.id):
            return move
        return {**move, "by": str(self.engine.owner_of(str(t.id), "issuer"))}

    def step_out(self, t: Task, action: str, directive: str, move: Optional[dict] = None) -> dict:
        """The step as the frontier answers it: the node's move — its directive and the call it names (`call`; None where
        it names none of the reader's, the system's or the person's own way) — with the checks it has not met."""
        # Surface unmet checks, split by what the engine actually does with them. The Syntactic level gates the
        # ADMISSION (§11.5); one met after it — a revision, a child cancelled — is a flag on the decomposer's plan that
        # holds no issued work (§12.10), his to repair by a re-admission. CHECK-3 past the admission that
        # set the deadlines is a FLAG for the consumer's issuer (§12.10) — this node's holder, the issuer of the
        # children its checks read — and says so with his two moves. What stays advisory is what the canon puts on
        # no level: the anti-mock CHECK-1c, an engineering addition with no canon row (see the gate's own note).
        directive = Said() + directive      # …each suffix below kept apart from the head it is said after
        allc = [c for c in self.engine.get_checks(t.id) if not c.passed and not c.skipped]
        unmet, flags, advisory = ([f"{c.check_name}: {c.details}" for c in allc if hole_kind(c.check_name) == k]
                                  for k in ("gate", "flag", "advisory"))
        if str(t.id) in self.engine.parking.parked_validations():
            directive += (" | AUTOMATIC VALIDATION GAVE UP here: its ⊥ on this delivery is recorded — the "
                          "one re-ask spent, or a ⊥ no re-ask changes — so no automatic verdict is coming, and when VALIDATING's own bound "
                          "passes the delivery is handed to you in ESCALATED unvalidated (§2.3: ⊥ is not "
                          "pass; §16.14). "
                          # …only moves the doors admit: `validate_result` is refused on a recorded ⊥ (`validation_spent`)
                          + self.engine.undecided_moves(t.id, lead="Act before that: ") + "."
                          + (" What the validator DID observe before it gave up is on the record: "
                             "`get_verdict` shows it under `refused_report` — evidence, not a "
                             "verdict." if self.engine.rejected_report(t.id) else "")
                          # …and why, per criterion not passed, with what each asks of them (`accounting.refused_why`)
                          + f" Its delivery is {self.engine.undecided_said(t.id)}.")
            if (move or {}).get("verb") == "validate_result":     # …refused on a recorded ⊥ (`validation_spent`)
                move = first_call(self.engine, self.engine.undecided_lifts(t.id))
        if (_why := self.engine.parking.contested_reason(t.id)):
            # …open until the issuer answers it or its executor's first act where CHALLENGE is his carries or withdraws
            # it (`Parking.contested_reason`); said as what moves the node meanwhile: its executor where the state admits
            # CHALLENGE (his packet asks for it, `packets.open_dispute`), its validation in VALIDATING, else nobody
            held = self.engine.parking.with_the_issuer(t.id) and t.state == State.ESCALATED
            directive += (f" | ITS EXECUTOR DISPUTES THE CONTRACT and could not say so in a signal "
                          f"(refused where CHALLENGE is not admitted — §12.4 admits it from {CHALLENGE_FROM_SAID}): "
                          f"\"{_why}\". "
                          + self.engine.offer(
                              Move("revise", str(t.id), f"`revise(task_id={t.id}, spec=<the corrected contract>)` if the dispute is right (that returns "
                                                        f"it to OFFERED, where its executor takes it again under the "
                                                        f"new contract)"),
                              Move("reassign", str(t.id), f"`reassign(task_id={t.id}, assignee=<assignee>)` if the contract stands and this "
                                                          f"executor cannot do it"),
                              lead=("This is YOURS — nothing will move until you settle it: " if held else
                                    "Its validation moves the node meanwhile — a FAIL with rounds left returns it to its "
                                    "executor, whose first act there raises the dispute as a CHALLENGE for you to answer "
                                    "or withdraws it; a PASS ends it. Yours to settle first: "
                                    if t.state == State.VALIDATING else
                                    "Your RESOLVE_BLOCK returns it to its executor, whose first act in EXECUTING raises "
                                    "the dispute as a CHALLENGE for you to answer or withdraws it. Yours to settle "
                                    "first: " if t.state == State.BLOCKED else
                                    f"{t.state.name} admits CHALLENGE, and its executor's packet asks it to raise the "
                                    f"dispute as one, for you to answer, or to withdraw it by meeting the criteria; "
                                    f"until then it stays open, yours to settle first: "))
                          + (". Re-running the same executor under the same contract reproduces the dispute and "
                             "pays for it." if held else "."))
        if unmet:
            # …the holes as the frontier says a list (`listed`): the agents' door counts them, `list_holes` lists them
            directive += (plain(" | PLAN HOLES since its admission (§12.10 — a flag, no refusal of the children's "
                                "moves): ") + listed(str(unmet), unmet, f"list_holes(root_id='{t.id}')") + " — "
                          + self.engine.offer(Move(
                              "decompose", str(t.id), f"the decomposer repairs them by re-admitting the split "
                                                      f"(`decompose(parent_id={t.id}, children=<children>)` with the new or changed children "
                                                      f"and their `covers`, `accepted_risks` and `drops`; a child "
                                                      f"named unchanged keeps working)"))
                          + ("; until then no Level-2 review runs, and children the decomposer executes himself "
                             "wait for one" if l2_gate_on(self.engine.graph) else ""))
        if flags:
            directive += said("DEADLINE_FLAG", flags=flags,
                              _kinds=[c.check_name for c in allc if hole_kind(c.check_name) == "flag"])
        if advisory:
            directive += f" | advisory (optional): {advisory}"
        # …AND AN AUTHORING WRITING OVER IT, said, not hidden: the move is its owner's and lands now (Inv-8), and the
        # authoring's landing keeps what it does (`Authorings.landing`) — hidden, he waited on someone else's act for no
        # move of his that waits on it
        if (w := self.engine.authorings.over(t.id)) is not None:
            directive += (f" | AN AUTHORING IS WRITING {w[0]} over this node now: this move lands as any does, and its "
                          f"landing keeps what the move did rather than writing its plan over it")
        # …AND WHO THE SIGNAL WOULD BE SIGNED BY. A directive names the exact next command — "signal
        # ACCEPT to put it back to work" — and on a door where `source` is required that command is
        # incomplete: the caller sent it, got "signal needs source", and had to go read the help
        # (CLI door, 2026-09-02). The engine knows whose move it is; the step says so, and a door
        # that takes the signer as an argument can copy it.
        return {"complete": False, "task_id": str(t.id), "name": t.spec.name or str(t.id),
                "state": t.state.name, "action": action, "assignee": t.assignee, "unmet_checks": unmet, "flags": flags,
                "signed_by": (str(self.engine.graph.issuer_of(t.id)) if (role := step_role(self.engine, t, action))
                              == "issuer" else str(t.assignee or "")),
                # …and in which ROLE (§12.13: the state's owner): where one party holds both, the name alone cannot say
                "role": role,
                # ALL of them: V is the conjunction over the whole contract (§2.3), and `record_verdict`
                # enforces that — so a step that lists fewer is a step whose instruction cannot be followed.
                "criteria": [c.name for c in t.spec.criteria], "directive": directive, "call": self._whose(t, role, move),
                **({"written_over": w[0]} if w is not None else {}),
                **({"waits_for_retry": why} if (why := retry_said(self.engine, t)) else {})}


def _handed_on(t, own: str = "") -> tuple:
    """Its issuer's moves on a node whose session does not come: another consent, or its end. `own`: what the first says
    besides."""
    return (Move("reassign", str(t.id), f"`reassign(task_id={t.id}, assignee=<assignee>)`{own}"),
            Move("signal", str(t.id), f"`signal(task_id={t.id}, signal=CANCEL)`", Signal.CANCEL.name))


def retry_said(engine, t: Task) -> Optional[str]:
    """Why the node waits for its round's next try, since when, when that is, and its issuer's moves meanwhile — for its
    read and its step; None where it waits for none (`Parking.retry_of`)."""
    if (w := engine.parking.retry_of(t)) is None:
        return None
    since, at = (f"{datetime.fromtimestamp(w[k]):%Y-%m-%d %H:%M}" for k in ("since", "at"))
    when = (f"the project is stopped, and its wait goes on once that is started (`start_project`), its next try not before {at}"
            if engine.stops.paused() else f"the system tries it again by itself at {at}")
    # …on a delivery not his PASS, which its validator's record may be owed (`validation.observation_blocker`)
    fail = () if t.state.name in EXECUTOR_STATES else (Move(
        "signal", str(t.id), f"`signal(task_id={t.id}, signal=FAIL, failed_criteria=<criteria>)`", Signal.FAIL.name),)
    return (f"{w['why']}. It waits since {since}; {when}, nothing of it spent, its deadline running. "
            + engine.offer(*fail, *_handed_on(t, " (to its own executor: the packet and the work are kept, and his next ACCEPT "
                                                 "may take it into his own chat, `perform=\"chat\"`)"),
                           lead="Its issuer need not wait: ") + ".")


def _not_complete_while_joining(engine, root) -> dict:
    """The root has passed and its result does not yet stand in the base: refused (the base must take it — the
    host retries the join, backing off, and a hand merge of the branch counts), waiting for the run's start
    (`Engine.joins_until_start`), or being joined (poll)."""
    waits = str(root.id) in engine.joins_until_start()
    if (why := engine.joins.unjoined_roots().get(str(root.id))) is not None and NOT_ON_ITS_BRANCH in why:
        return {"complete": False, "stuck": True, "steps": [],
                "directive": f"The root '{root.id}' has passed, but {why}. Do not merge its branch into the base: "
                             f"reopen the root and deliver its work again."}
    if why is not None:
        return {"complete": False, "stuck": True, "steps": [],
                "directive": f"The root '{root.id}' has passed, but its result did not land in the base: "
                             f"{why}. Make the base take it — clear what blocks the merge (an untracked or "
                             f"edited file it would overwrite), or merge the named branch by hand; the join is "
                             + (f"tried again after {START}." if waits else
                                "tried again, less often each time it is refused.")}
    if waits:
        return {"complete": False, "stuck": False, "steps": [],
                "directive": JOINED_AFTER_START.format(root=root.id) + " Complete follows the join."}
    return {"complete": False, "stuck": False, "steps": [], "in_flight": engine.in_flight_nodes(),
            "directive": f"The root '{root.id}' has passed; its result is being joined into the base: complete "
                         f"follows the join."}


def _not_complete_while_open(engine, open_now: list[str]) -> dict:
    """Nodes still open under a passed root (Thm 1): the answer, and the move that earns its verdict again (§12.14)."""
    # …a part a re-admission dropped settles by itself, and a whole may pass while it does: no move is owed over it
    closed = {str(p.id) for n in open_now if (p := engine.graph.get_parent(TaskId(n))) is not None and p.state == State.DONE
              and engine.graph.get_state(TaskId(n)) != State.CANCELLING}
    return {"complete": False, "open_nodes": open_now,
            "directive": (f"NOT COMPLETE — the root(s) passed, but {', '.join(open_now)} "
                          f"{'is' if len(open_now) == 1 else 'are'} still open. A "
                          f"parent's result is the AND over its children (Thm 1), so a "
                          f"node attached after its parent closed leaves that parent's "
                          f"verdict standing on work nobody has done. "
                          + "; ".join(engine.offer(Move("reopen", n, f"`reopen(task_id={n})` earns it again", unmade=True), lead="")
                                      for n in sorted(closed)))}


#: the last walk each frontier made in a door call, and what it was keyed on (`walked_once`)
_WALKED: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def beneath(tasks, root_id) -> list:
    """`tasks` within `root_id`'s subtree, itself included, in one pass over the parent edges — every task where none."""
    if not root_id:
        return list(tasks)
    parent = {str(t.id): str(t.parent_id) for t in tasks if t.parent_id}
    inside, outside = {str(root_id)}, set()
    def _in(i):
        path = []
        while i not in inside and i not in outside:
            path.append(i)
            if (i := parent.get(i)) is None:
                break
        (inside if i in inside else outside).update(path)
        return path[0] in inside if path else i in inside
    return [t for t in tasks if _in(str(t.id))]


def walked_once(frontier, root_id, walk):
    """`walk()` once per door call (`ONE_CALL`) of a graph nothing wrote meanwhile: a move's reply and the news beside
    it each walked the whole graph for one answer (measured 2026-11-18). Outside a call every walk is fresh — what a
    walk reads besides the store (the claims, the clock) moves without a write."""
    if (call := ONE_CALL.get()) is None:
        return walk()
    key = (call, root_id and str(root_id), frontier.engine.graph.kept(("written",), object))
    if (last := _WALKED.get(frontier)) is None or last[0] != key:
        _WALKED[frontier] = last = (key, walk())
    return last[1]


def _parent_of(engine, tid) -> str:
    """The id of the node's parent — its own where it is the goal."""
    p = engine.graph.get_parent(TaskId(tid))
    return str(p.id if p is not None else tid)


class Refuted(NamedTuple):
    """A pass its own later FAIL refutes (q_V's later fail, §15.4), read where its recovery stands: `at` the node a
    reopen would unmake — the refuted node, or the nearest settled whole above it whose parent still moves, since a
    part under a settled whole is not reopened (§12.7's issuing condition) —, `mover` that parent (its holder is
    `at`'s issuer, whose move the reopen is, §10.1), `open` whether R′'s gate on `at` is still open, `above` the
    ancestors of `at`, `consumers` the Dep consumers of the refuted node and of `at`, `over` the ancestor whose PASS
    was re-earned over it (`re_earned_over`) — then nothing is open on it."""
    node: str
    at: Task
    mover: Optional[Task]
    open: bool
    above: frozenset
    consumers: frozenset
    over: Optional[str] = None


def re_earned_over(engine, n) -> Optional[str]:
    """The nearest ancestor whose standing PASS rests on a delivery made after the record refuting `n` — its verdict
    re-earned by fresh contact over the whole `n` is in (§12.14: a REOPEN leads into OFFERED, not DONE) — or None. Read
    by the log's order (`log_at`), never the clock; without the log or the record's place, None: the stricter side."""
    g = engine.graph
    rec, audit = g.exec_verdict_record(TaskId(n)) or {}, g.audit
    if audit is None or "log_at" not in rec:
        return None
    a = g.get_parent(TaskId(n))
    while a is not None and not (settled_positive(a) and not (how_closed(engine, a.id) or {}).get("refuted")
                                 and audit.last_at(a.id, signal=Signal.DELIVER) > int(rec["log_at"])):
        a = g.get_parent(a.id)
    return str(a.id) if a is not None else None


def refuted_reading(engine, ids) -> list:
    """`Refuted` for each id."""
    deps, out = engine.adopted_dependencies(), []
    for n in ids:
        m = engine.graph.get_task(TaskId(n))
        while (p := engine.graph.get_parent(m.id)) is not None and p.state in TERMINAL_STATES:
            m = p
        above, a = set(), p
        while a is not None:
            above.add(str(a.id))
            a = engine.graph.get_parent(a.id)
        on, over = {n, str(m.id)}, re_earned_over(engine, n)
        out.append(Refuted(n, m, p, not over and not engine.graph.is_consumed(m) and m.reopens < m.max_reopens,
                           frozenset(above), frozenset(str(e.to_id) for e in deps if str(e.from_id) in on), over))
    return out


def uncovered(engine, root_id=None) -> list[str]:
    """The refuted passes the split has not moved past (§12.14's plan legs) and no ancestor's PASS was re-earned over
    (`re_earned_over`): what COMPLETE is never answered over. A re-admission covering around one, or a version mapping
    it to nothing, has left it out of what the goal rests on; a whole reopened and passed again over a fresh delivery
    has re-earned what rested on it. Its record stays on the log for good, but no answer waits on it any more."""
    return [n for n in refuted_passes(engine, root_id)
            if not engine.graph.is_consumed(engine.graph.get_task(TaskId(n)), resting=False)
            and not re_earned_over(engine, n)]


def withheld_over(rs: list, tid) -> list:
    """The refuted passes of `rs` whose reopen is open below `tid`: a PASS on `tid` signs over them (§12.8) — the one
    reading the frontier's SIGN NO PASS and the machine issuer's own signature share (`issuer.signal_ok`)."""
    return [r for r in rs if r.open and str(tid) in r.above]


def reopen_is_the_systems(engine, r: Refuted, registered=None) -> bool:
    """Is the reopen of `r.at` the system's own move — `at`'s issuer a machine (`party_kind`)? REOPEN is the issuer's
    re-ASSIGN (§12.14), so who makes it is read off who holds the issuer role (§10.1), never a count or a mode."""
    return engine.issuer_kind(r.at.id, registered) == "machine"


def recovery_said(engine, r: Refuted) -> str:
    """The one recovery a refuted pass has now, in the words the door takes (`Engine.offer`): the reopen of `at` while
    R′'s gate is open; past it, its issuer's re-decomposition around it — at a root, a new goal (§12.14); none once an
    ancestor's PASS was re-earned over it."""
    under = "" if str(r.at.id) == r.node else f" ('{r.node}' stands under it)"
    if r.over:
        return (f"for '{r.node}', '{r.over}' re-earned its PASS over it by fresh contact on a later delivery "
                f"(§12.14): nothing waits on it")
    if r.open:
        return engine.offer(Move("reopen", str(r.at.id), f"`reopen(task_id={r.at.id})`{under}, its issuer's move",
                                 unmade=not reopen_is_the_systems(engine, r)), lead=f"for '{r.node}', recovery is ") + (
            "; it is made without you, and is yours to make too" if reopen_is_the_systems(engine, r)
            and door_holder(engine, "reopen", str(r.at.id)) is None else "")
    if r.mover is None:
        return f"for '{r.node}', past its reopen recovery is a new goal (`use_project`)"
    return engine.offer(Move("decompose", str(r.mover.id), f"re-decomposition of '{r.mover.id}' around "
                                                          f"'{r.at.id}'{under}", unmade=True),
                        lead=f"for '{r.node}', past its reopen recovery is ")


#: what a refuted pass withholds, said once for every surface that names one
WITHHOLDS = ("While it can be reopened, what rests on it waits for that — no DELIVER above it, no PASS over it, no Dep "
             "consumer started on it — since each of those consumes it and shuts the reopen; a FAIL above it signs "
             "over nothing and stays open (§12.8, §12.14). Past its reopen nothing waits on it: its issuer may "
             "re-decompose around it, a move the graph does not wait on")


def _not_the_customers(engine, verb: str, node: str) -> bool:
    """Is `verb` on `node` no move of the customer's: locked at the door, or — in a goal the system accepts for him —
    held by another person, whom the customer may have to tell?"""
    role = door_role(engine, verb, node)
    return door_holder(engine, verb, node) is not None or (
        is_auto_root(engine.graph, root_of(engine.graph.all_tasks())) and str(engine.owner_of(node, role))
        not in PERSONS_NAMES)


def refuted_said(engine, root_id=None) -> dict:
    """`refuted_passes` beside any frontier answer, as data, and their recoveries in one note — and `reopen_unmade`, the
    open reopens that are not the customer's and the system does not make, and `recovery_unmade`, the ones past their
    reopen the goal still rests on (`uncovered`), whose re-decomposition around them — at a root, a new goal — nothing
    in the system makes and the mode locks at the door: no party in the graph can make either, so they are the run's
    customer's to hear (`tools_llm.needs_its_customer`); unsaid, COMPLETE never came and the run stood silent. And
    `reopen_yours`, the open reopens that are the customer's own — the goal's issuer the person — which no step offers.
    `reopen_by_system`: the refuted nodes whose reopen the system makes by itself — what waits for Start under a hold."""
    if not (ids := refuted_passes(engine, root_id)):
        return {}
    rs, held = refuted_reading(engine, ids), set(uncovered(engine, root_id))
    ours = [r.node for r in rs if r.open and reopen_is_the_systems(engine, r)]
    others = [r for r in rs if r.open and r.node not in ours]
    unmade = [f"'{r.at.id}' for '{r.node}'" for r in others if _not_the_customers(engine, "reopen", str(r.at.id))]
    # …and the customer's own, a goal he accepts: no step offers a reopen, so unsaid it is a move of his nobody wakes him to
    yours = [f"'{r.at.id}' for '{r.node}'" for r in others if f"'{r.at.id}' for '{r.node}'" not in unmade]
    past = [f"'{r.node}' — " + (f"a new goal (`use_project`)" if r.mover is None else
                                f"a re-decomposition of '{r.mover.id}' around '{r.at.id}'")
            for r in rs if r.node in held and not r.open
            and (r.mover is None or _not_the_customers(engine, "decompose", str(r.mover.id)))]
    return {"refuted_passes": ids,
            "refuted_passes_note": (f"{', '.join(ids)} stand(s) at PASS while the current recorded verdict for it is "
                                    f"FAIL (`get_verdict`); the record stays on the log (q_V's later fail, §15.4). "
                                    + "; ".join(recovery_said(engine, r) for r in rs) + f". {WITHHOLDS}."),
            **({"reopen_by_system": ours} if ours else {}), **({"reopen_unmade": unmade} if unmade else {}), **({"reopen_yours": yours} if yours else {}),
            **({"recovery_unmade": past} if past else {})}


#: the steps on the ancestors of a reopenable refuted pass that carry it upward — a verdict there is answered apart
_CARRY_UP = (Action.DELIVER, Action.FIX)
#: …and on a Dep consumer of it, each step that puts the consumer into work or validation (§12.14's Dep leg)
_BUILD_ON = (Action.ACCEPT, Action.EXECUTE, Action.FIX, Action.DELIVER, Action.VALIDATE)


def _no_pass_over(engine, a, over: list) -> tuple:
    """The verdict step on a whole over a reopenable refuted pass: its FAIL, never its PASS (rule of §12.8 — a FAIL
    signs over nothing; a PASS settles the whole the part would be reopened under)."""
    under = {str(r.at.id) for r in over}
    crits = ([m.criterion_name for m in a.criterion_mappings if str(m.child_id) in under]
             or [c.name for c in a.spec.criteria])
    return (1, a, Action.VALIDATE,
            f"SIGN NO PASS on '{a.id}' ({a.spec.name or a.id}): {', '.join(r.node for r in over)} below it stand(s) at "
            f"PASS while the current recorded verdict for it is FAIL (`get_verdict`), and can still be reopened — a "
            f"PASS here signs over it and settles the whole it would be reopened under. Its FAIL signs over nothing: "
            f"`signal(task_id={a.id}, signal=FAIL, failed_criteria={crits})`"
            + (" — the verdict is the person's: show them, and sign what they decide"
               if engine.persons_verdict(a.id) else "")
            + "; or let the part be recovered first: " + "; ".join(recovery_said(engine, r) for r in over) + ".",
            signal(a.id, Signal.FAIL.name, failed_criteria=crits))


def _waits_on_recovery(engine, t, on: list) -> dict:
    """A Dep consumer held back from a reopenable refuted pass, said as the wait on its producer that it is."""
    return Wait(task_id=str(t.id), state=t.state.name, assignee=t.assignee, kind="dependency",
                waits_on=tuple(r.node for r in on),
                why="it consumes what a pass produced that its own later FAIL refutes; started now, it would consume "
                    "that pass, and the pass's reopen would be refused (§12.14)",
                opens_with="the producer's recovery: " + "; ".join(recovery_said(engine, r) for r in on)).as_dict()


def _recoveries(engine, live: list, inside: set) -> list:
    """Each reopenable refuted pass's recovery, as ONE step of the party who can make it: on `mover`, by its holder."""
    movers: dict = {}
    for r in live:
        if r.mover is not None and str(r.mover.id) in inside:
            movers.setdefault(str(r.mover.id), (r.mover, []))[1].append(r)
    return [(1, p, Action.REVISE,
             f"RECOVER UNDER '{p.id}' ({p.spec.name or p.id}): {', '.join(r.node for r in rs)} stand(s) at PASS while "
             f"the current recorded verdict for it is FAIL — read `get_verdict` on it. Its recovery is yours: "
             + "; ".join(recovery_said(engine, r) for r in rs) + f". {WITHHOLDS}.",
             call("reopen", task_id=str(rs[0].at.id)))
            for p, rs in movers.values()]


def over_refuted_passes(engine, cands: list, tasks, held: list) -> list:
    """The walk's steps less what rests on a refuted pass, plus its recovery. One such record answered the whole graph
    with no step, and the stop hook let every console go with its moves owed (dev graph, 2026-11-23); offered as they
    were, the parent's DELIVER or a consumer's ACCEPT consumed the part and shut its reopen (§12.14). So: while the
    reopen is open, the steps that carry it upward or build on it wait and a PASS over it is turned into the FAIL that
    signs over nothing; past it, nothing waits — the parent's own check reads its delivered result (§12.8) — and the
    steps over it carry the record as data. Every other node's steps stay."""
    rs = [r for r in refuted_reading(engine, refuted_passes(engine)) if not r.over]
    live, kept, waits = [r for r in rs if r.open], [], {}
    for c in cands:
        tid = str(c[1].id)
        over = withheld_over(live, tid)
        if (on := [r for r in live if tid in r.consumers]) and c[2] in _BUILD_ON:
            waits[tid] = _waits_on_recovery(engine, c[1], on)
        elif over and c[2] in _CARRY_UP:
            continue
        elif over and c[2] == Action.VALIDATE:
            kept.append(_no_pass_over(engine, c[1], over))
        elif (past := [r.node for r in rs if not r.open and tid in r.above]) and c[2] in (*_CARRY_UP, Action.VALIDATE):
            kept.append((*c[:3], c[3] + f" | BELOW IT {', '.join(past)} stand(s) at PASS over a later FAIL "
                                       f"(`get_verdict`), past its reopen: what that FAIL found is in what is handed "
                                       f"in or signed here unless the whole repaired it (§8.4, §12.8).", c[4]))
        else:
            kept.append(c)
    held += waits.values()
    return kept + _recoveries(engine, live, {str(t.id) for t in tasks})


def parts_said(engine, kids, _passed) -> str:
    """How a taken whole's split stands, for its TAKE: a part whose pass its own later FAIL refutes is not passed."""
    if not all(_passed(k) for k in kids):
        return PARTS_TAKEN
    if bad := [str(k.id) for k in kids if (how_closed(engine, k.id) or {}).get("refuted")]:
        return (f", but {', '.join(bad)} stand(s) at PASS over a later FAIL: take it to recover "
                f"{'that part' if len(bad) == 1 else 'those parts'} before the whole is handed in.")
    return ", every part passed: take it to hand the whole in."


#: a check the machine runs on a node, by what it checks: (what the node is doing, as `in_flight_nodes` says it after its
#: name; the wait's kind and what it waits on; why no step is offered while it runs; what opens it) — one text per check
#: for both projections, the graph at work and the step held (`Engine.checks_running` says which run)
CHECKS_RUNNING = {
    "tree": ("has its committed tree checked before its delivery — a validation is running", "validator",
             "the check of its committed tree before its delivery", "a validation of the tree its holder will hand in "
             "is running", "nothing: its verdict arrives by itself, `get_verdict(task_id={task})` reads it"),
    "plan": ("has its plan being checked — a Level-2 review of this version is running", "plan",
             "the Level-2 check already running on this version of the plan", "its causal check is in flight — a "
             "second one would validate the same plan twice and cost twice", "nothing: its verdict arrives by itself"),
    "delivery": ("is being validated — an independent validation of this delivery is running", "validator",
                 "the validator already running on this delivery", "an independent validation of THIS generation is in "
                 "flight — a second one would validate the same delivery twice and cost twice",
                 "nothing: its verdict arrives by itself"),
}


def _held_by_check(t, check: str, held: list) -> bool:
    """`t`'s step held on the check the machine runs on it (`CHECKS_RUNNING`): a check already running is not a step —
    the frontier kept saying "call review_decomposition", or "VALIDATE this", while one was mid-flight, and a caller
    who obeyed paid a second round over what had not changed or waited minutes not knowing whether silence meant work
    or nobody (measured 2026-08-21)."""
    _, kind, waits_on, why, opens_with = CHECKS_RUNNING[check]
    held.append(Wait(task_id=str(t.id), state=t.state.name, assignee=t.assignee, kind=kind, waits_on=(waits_on,),
                     why=why, opens_with=opens_with.format(task=t.id)).as_dict())
    return True


def _its_answer_is_held(engine, t, held: list) -> bool:
    """Is `t`'s dispute answered by a contract held for the person's answers? Recorded in `held`, no step of the dispute's:
    `tools.with_the_kept` offers him that one, and told beside it that the system answers by itself he waited on himself."""
    if ats := engine.drafts_its_person_answers(t.id):
        held.append(Wait(task_id=str(t.id), state=t.state.name, assignee=t.assignee, kind="plan", waits_on=tuple(ats),
                         why="its dispute is answered by a corrected contract held for the person's answers",
                         opens_with="those answers: the contract lands with them").as_dict())
    return bool(ats)


def _waits_on_a_question_above(engine, t, held, memo: dict) -> bool:
    """Whether `t`'s BLOCK waits on an open question it names (`Engine.asked_above`): recorded in `held` with whose
    answer it is and the issuer's own moves, never a RESOLVE_BLOCK step."""
    if not (asked := engine.asked_above(t, memo)):
        return False
    # …told to RESOLVE_BLOCK, its issuer was held on every stop to say gone a blocker that is not (12-09)
    n = str(t.id)
    held.append(Wait(task_id=n, state=t.state.name, assignee=t.assignee, kind="blocker",
                     waits_on=tuple(str(u.id) for u, _ in asked),
                     why=("its BLOCK names the open question it waits on — " + ", ".join(
                         f"'{u.id}' {u.state.name}, whose answer is {who}'s" for u, who in asked)
                          + ": the blocker is that question, and a RESOLVE_BLOCK would say it gone (§12.9 (3))"),
                     opens_with=("that answer, after which RESOLVE_BLOCK is the step again. Nothing holds him on "
                                 "the wait: " + engine.offer(
                                     Move("signal", n, "RESOLVE_BLOCK(external=true) if he works around it",
                                          Signal.RESOLVE_BLOCK.name),
                                     Move("revise", n, f"re-issue it under a contract that no longer needs "
                                                       f"that answer (`revise(task_id={n}, spec=<the corrected contract>)`)"),
                                     Move("signal", n, f"or close it (`signal(task_id={n}, signal=CANCEL)`)",
                                          Signal.CANCEL.name), sep="; ") + ".")).as_dict())
    return True


def _waits_for_its_session(engine, t, nm, held, cands) -> bool:
    """Is nothing settled on this node's move yet (`unread`)? A wait while its session runs; after it, its issuer's step."""
    ob = unread_blocker(engine.graph, t.id)
    if ob and ob["ended"]:
        cands.append((1, t, Action.RESOLVE,
                      f"NOTHING IS SETTLED on '{t.id}' ({nm}): {ob['why']}. {ob['opens_with']}.",
                      call("reassign", task_id=str(t.id), assignee=str(t.assignee))))
    elif ob:
        held.append(Wait(task_id=str(t.id), state=t.state.name, assignee=t.assignee, kind="unread",
                         waits_on=(f"the session of '{t.id}'",), why=ob["why"], opens_with=ob["opens_with"]).as_dict())
    return bool(ob)


def _at_work(engine, running: list, held: list) -> dict:
    """Nothing to take: the graph is working on `running` (`Engine.in_flight_nodes`), `held` waiting."""
    return {"complete": False, "stuck": False, "steps": [], "in_flight": running,
            **({"waiting": list(held)} if held else {}),
            "directive": (
                "Nothing to take right now — the graph is working: "
                + "; ".join(f"'{w['task_id']}' {w['why']}" for w in running)
                + ". Those arrive by themselves; a second instrument on the same "
                  "delivery would validate it twice; what lands may be yours to sign. "
                + how_it_is_waited(engine.project_name, "one is yours"))}


class Frontier:
    """The walk over the graph: every node that owes a move, in order, and — when none does — why nothing is open, how
    the root closed, or what holds it (`next_step(s)`)."""

    def __init__(self, engine):
        self.engine = engine
        self.steps = NodeSteps(engine)
        self._held_by_plan: list = []     # the last walk's plan-gated nodes (not steps, not silence)

    def _never_passes(self, task_id) -> list:
        """The node's ACTIVE children that are terminal and did not settle positive.

        The one predicate for "this child will never satisfy its parent's AND (Thm 1)", because
        two guards spelled it two ways and BOTH were wrong at the edges. They asked
        `not passed(k) and k.state in TERMINAL_STATES` over `get_children`:

        * `passed` refuses `AUTO_PASS`, while the PASS gate reads such a legacy row as accepted
          (`settled_positive`). So a child an older build closed by the clock was read as "settled WITHOUT passing", and the frontier told the operator the
          run could never close and prescribed FAIL + re-decompose over a node whose very next PASS
          the engine accepts. A destructive instruction, minted by the guard that exists to prevent
          a silent stall.
        * `get_children` includes ABANDONED tombstones, which §11.5 keeps as provenance and which
          have LEFT the decomposition — its sibling guard reads `get_active_children` and does not
          see them. One cancelled child therefore turned a live `validate` step into "stuck, FAIL
          the parent" one second later, while an independent verdict was mid-flight.
        """
        return [k for k in self.engine.graph.get_active_children(task_id)
                if not settled_positive(k) and k.state in TERMINAL_STATES]

    def _nothing_to_take(self, tasks, waits, _deps_ready) -> dict:
        """The answer when no node is takeable: working, blocked by dep order, or stuck.

        Three different facts share one silence — an instrument is running, a producer has
        not passed, or a settled-negative node has stopped the graph — and telling them
        apart is the whole value of this branch. It lived inside `_frontier`, which made
        that function answer two unrelated questions in ninety statements."""
        # NAME WHAT IS IN THE WAY. "Inspect node states" is true and useless: the caller is
        # looping `next_steps` under an instruction that says loop until complete, and the one
        # thing it needs — which node made completion impossible — is the thing it was not
        # told. Measured live (2026-08-20): two leaves escalated under a root, the frontier
        # returned no steps, and the driving agent tried four recovery verbs against a node it
        # had to find by reading the raw graph. A settled-negative node is exactly where the
        # canon sends the issuer (§12.5: exhausting the bounded FAIL↔REWORKING loop IS the
        # escalation trigger, and ESCALATED means "this needs attention"), so the frontier says
        # so by name rather than making the reader look.
        # NOTHING TO TAKE IS NOT THE SAME AS STUCK. A node being validated, or an executor
        # working, is the graph doing exactly what it should — and this branch called it a
        # block, told the reader the dependency order was at fault, and prescribed
        # `remove_dependency` on a correct edge. Measured on BOTH doors 2026-08-22: four
        # occurrences in one run with a validator mid-flight (`list_holes` empty, producers
        # DONE), and ten minutes of polling on the other while the verdict was already on the
        # record. What is running is a fact the engine holds; it is said here first.
        # A WAIT WHOSE OBJECT HAS ALREADY SETTLED WITHOUT PASSING IS NOT "THE GRAPH WORKING".
        # A delivered parent counts as in-flight below — correctly, its verdict normally arrives by
        # itself — but when one of its children is ESCALATED or ABANDONED, the AND over the children
        # (Thm 1) can never be satisfied and that verdict will never come. Answered as "poll again
        # in a minute", this is a run that polls for ever: measured on a root delivered over one
        # ESCALATED child and one DONE one, where the only move — the issuer's own FAIL — was named
        # nowhere. Asked BEFORE the in-flight branch, because that branch is what hid it.
        _dead_waits, _ways = [], []
        for t in tasks:
            if t.state != State.VALIDATING:
                continue
            _gone = self._never_passes(t.id)
            if _gone or any(k.state == State.ESCALATED for k in self.engine.graph.get_active_children(t.id)):
                _ways.append(self._out_of_a_dead_wait(t, _gone))
            if _gone:
                _dead_waits.append(
                    f"'{t.id}' is delivered and waits on "
                    + ", ".join(f"'{k.id}' ({k.state.name})" for k in _gone)
                    + " — settled WITHOUT passing")
            # …and a child in ESCALATED is NOT that case, though it stops the parent just as hard.
            # It is not settled: it is waiting for its issuer, and saying "settled without passing"
            # there prescribed FAIL-and-re-decompose over a node one revision away from running.
            for k in self.engine.graph.get_active_children(t.id):
                if k.state == State.ESCALATED:
                    _dead_waits.append(
                        f"'{t.id}' is delivered and waits on '{k.id}', which is ESCALATED — "
                        + self.engine.issuer_moves_on(k.id))
        if _dead_waits:
            return {"complete": False, "stuck": True, "steps": [],
                    "directive": (
                        "; ".join(_dead_waits)
                        + ". The AND over a node's children (Thm 1) can never be satisfied while "
                          "one of them is settled and not passed, so no verdict will arrive here "
                          "on its own — this is not a wait that ends. " + "; ".join(_ways) + ".")}
        # A STRANDED NODE IS A FACT NO RUNNING WORK CAN CHANGE, so it is asked BEFORE what is in
        # flight — the in-flight branch was what hid it. That branch's own test is `state in
        # (EXECUTING, REWORKING) and the roster calls the assignee an executor`, which is a property
        # of Del rather than of anything actually running: a parent merely ASSIGNED to a registered
        # executor made every settled-negative node in the graph invisible, and the answer was
        # `stuck: false`, "poll again in a minute", for ever — over a node `stranded_nodes()` names
        # one call away. What is in flight is still reported, because both facts are true at once.
        stranded = self._blocking_stranded_nodes()
        _running = self.engine.in_flight_nodes()
        # …AND ONLY A NODE THAT CAN ACTUALLY BLOCK PRE-EMPTS LIVE WORK. `stranded_nodes` also names
        # ABANDONED ones, and cancellation is an ORDINARY event — a child refused after the goal was
        # revised leaves a tombstone that §11.5 keeps as provenance and `get_active_children` does
        # not see. Letting a tombstone pre-empt the in-flight branch made every poll for the rest of
        # a healthy run answer `stuck: true` and advise re-decomposing around a node somebody had
        # deliberately cancelled — while an independent verdict was arriving. It is the same reading
        # `_never_passes` was corrected for one screen above, and it has to hold in both places.
        if _running and not stranded:
            return _at_work(self.engine, _running, self._held_by_plan)
        where = "; ".join(f"'{t.id}' ({t.spec.name or t.id}) is {t.state.name}"
                          for t in stranded)
        _held_up = [t for t in tasks if t.state in (State.OFFERED, State.EXECUTING, State.REWORKING)
                    and not _deps_ready(t.id)]
        waiting = [f"'{t.id}' waits on " + ", ".join(f"'{p}'" for p in self._open_producers(t.id, waits))
                   for t in _held_up]
        _redo = [f"for '{t.id}', " + self._around(t) for t in stranded if t.state != State.ESCALATED]
        return {"complete": False, "stuck": True,
                "blocked_by": [str(t.id) for t in stranded],
                **({"in_flight": _running} if _running else {}),
                "directive": (
                    f"Stuck: no actionable node, and the root is not DONE/PASS. {where} — a "
                    f"node the graph cannot move past, and the canon hands that to the "
                    f"ISSUER (§12.5). "
                    + "; ".join(f"on '{t.id}' {self.engine.issuer_moves_on(t.id)}"
                                for t in stranded if t.state == State.ESCALATED)
                    + (" For a node settled for good: " + "; ".join(_redo) + "." if _redo else "")
                    if stranded else
                    # …and when the hold IS the dependency order, name the pair. The frontier
                    # now gates OFFERED and REWORKING on producers too (a leaf handed out before
                    # its input exists can only BLOCK), so this branch is reachable with every
                    # node simply waiting — and "check the Dep producers" would leave the reader
                    # to work out which, exactly as the ESCALATED case used to.
                    (f"Stuck: no actionable node, and the root is not DONE/PASS. What is waiting "
                     f"is the dependency order: " + "; ".join(waiting) + ". Those producers are "
                     f"not PASSED, and nothing else can run meanwhile. "
                     + "; ".join(self.engine.offer(*self._edges_into(t), lead=f"For '{t.id}': drive them, or ")
                                 for t in _held_up) + "."
                     if waiting else
                     self._why_nothing_is_open()))}

    def _why_nothing_is_open(self) -> str:
        """The LAST answer, when no node is takeable and no dependency explains it.

        It used to assert "nothing is settled-negative either, so the block is structural: check
        `list_holes` and the nodes' Dep producers" — and it said that over a deliberately CLOSED
        root, where `list_holes` answers empty, the claim is false, and the act that exists
        (`reopen`, which `available_actions` names) went unmentioned. A door that gives no act and
        no owner is the hole this release is about; the last branch is where one hides.
        """
        root = root_of(self.engine.all_tasks())
        if root is not None and root.state in (State.ABANDONED, State.DONE):
            what = ("abandoned" if root.state == State.ABANDONED else
                    "closed on a FAIL" if root.done_reason == DoneReason.FAIL else "done")
            if root.state == State.DONE and root.done_reason != DoneReason.FAIL:
                return (f"Nothing is open because the goal is finished: '{root.id}' is DONE. "
                        + self.engine.offer(Move("reopen", str(root.id),
                                                 f"If it should not be, `reopen(task_id={root.id})` puts it back to OFFERED "
                                                 f"while nothing has been staked on it and reopens remain (§12.14)",
                                                 unmade=True))
                        + ".")
            left = max(0, root.max_reopens - root.reopens)
            return (f"Nothing is open, and that is not a block: the goal itself is settled — "
                    f"'{root.id}' is {root.state.name} ({what}). Nothing below a settled root can "
                    + (f"move it. " + self.engine.offer(Move(
                        "reopen", str(root.id), f"To take the goal up again: `reopen(task_id={root.id})` ({left} of "
                                                f"{root.max_reopens} reopens left), which returns it to OFFERED to be "
                                                f"re-earned by fresh contact", unmade=True))
                       + ". To start a different goal, open another project (`use_project`)." if left else
                       f"move it, and its reopens are spent ({root.reopens}/{root.max_reopens}) — "
                       f"this goal is over. A different goal belongs in another project "
                       f"(`use_project`)."))
        return ("Stuck: no actionable node, and no dependency explains it. The usual cause is a "
                "plan that does not admit its own children — `list_holes` names any open structural "
                "hole, and `available_actions(task_id=<node>)` says, for one node, what its state admits "
                "and who may send it.")

    def _not_complete_because_refuted(self, refuted: list[str]) -> dict:
        """The one answer given about nodes standing at PASS over their own FAIL.

        Written twice — once for the whole graph, once for a named root — is how the scoped door came
        to answer COMPLETE about a node the unscoped one called contradicted."""
        return {"complete": False,
                # named as DATA as well as prose: the CLI marks these nodes in its tree, and
                # parsing them back out of a sentence is a second spelling of one fact.
                "refuted_passes": refuted,
                "directive": (f"NOT COMPLETE — {', '.join(refuted)} stand(s) at PASS while the "
                              f"current recorded verdict for it is FAIL. A signature landed "
                              f"before the instrument's verdict did, and the graph is showing "
                              f"the signature. Read `get_verdict` on it, and then: "
                              + "; ".join(recovery_said(self.engine, r)
                                          for r in refuted_reading(self.engine, refuted)) + ".")}

    def _how_this_closed(self, root_id: "Optional[TaskId]" = None) -> dict:
        """The facts a reader must weigh about a graph that answers COMPLETE.

        ONE owner, because there are TWO completion answers — the whole-graph one and the per-root
        one — and only the first carried them. Asking about a root BY NAME is what `next_step(<id>)`
        does, what every signal reply calls, and what the documentation's own loop runs; it answered
        a bare `complete: true` while the unscoped call carried the contradiction (HTTP door, wave
        26, 2026-09-06). The comment on the refutation check ten lines above says the same lesson
        about the same pair of paths, written when THAT rule was found missing from this one: a rule
        that holds at one door and not at the next is the class this product keeps finding in itself.
        None of these withholds COMPLETE. Overruling an instrument is the issuer's act (§10.2) and no
        check can establish that a self-named reviewer is independent (§15.7) — so a correct override
        must stay finishable. What must not happen is that it finishes SILENTLY.
        """
        root = root_id if root_id is not None else (r.id if (r := root_of(self.engine.all_tasks())) is not None else None)
        extra: dict = at_contact(self.engine.get_critique(root)) if root is not None else {}
        if _open_plan := closed_over_an_open_plan_review(self.engine, root_id):
            extra |= {"closed_over_an_open_plan_review": _open_plan,
                      "closed_over_an_open_plan_review_note":
                          (f"{', '.join(_open_plan)} passed while its own Level-2 review still "
                           f"names findings nobody answered \u2014 `get_review` lists them. On a node "
                           f"with children the gate would have held them; on a leaf there is "
                           f"nothing to hold, so the review is advice and this is the only place "
                           f"it is said. The checker is an approximation (\u00a79.9) and contact is "
                           f"the real verdict \u2014 read both.")}
        if _auto := auto_accepted_closures(self.engine, root_id):
            extra |= {"auto_accepted_closures": _auto,
                      "auto_accepted_note":
                          (f"{', '.join(_auto)} reached DONE on the CLOCK under an older build — its "
                           f"issuer did not answer in time and that build closed the delivery as accepted. "
                           f"The protocol makes no such close now (v4.1: a VALIDATING timeout goes to "
                           f"ESCALATED, §12.4, §16.14), but the record stands, and the conjunction above "
                           f"still stands on it as on an accepted child. Nobody validated it, which is "
                           f"exactly why it is named here: the one thing to weigh about this result is "
                           f"that a part of it was never checked.")}
        if _over := passes_over_open_parts(self.engine, root_id):
            extra |= {"passes_over_open_parts": _over,
                      "passes_over_open_parts_note":
                          (f"{', '.join(_over)} passed while a part of it was not accepted: its issuer's check "
                           f"read the delivered result, not its children (§12.8), so the departure from AND is "
                           f"on the record, not refused. If the PASS is untrue it is FM-4's; if the check showed "
                           f"the part unneeded, the split's denial goes to its decomposer.")}
        if _byhand := closures_by_hand(self.engine, root_id):
            extra |= {"closures_by_hand": _byhand,
                      "closures_by_hand_note":
                          (f"{', '.join(_byhand)} closed on a verdict ASSERTED BY HAND. That is a "
                           f"legitimate path \u2014 \u00a710.2 keeps the verdict the issuer's act, and the "
                           f"solo human door has no one else to ask \u2014 and it is the one thing "
                           f"here no check can establish (\u00a715.7): the engine cannot tell whether "
                           f"the reviewer was independent or whether the observations happened. "
                           f"`get_verdict` carries who asserted it and what they said they saw.")}
        if _hand := hand_overruled_closures(self.engine, root_id):
            extra |= {"hand_overruled_closures": _hand,
                      "hand_overruled_note":
                          (f"{', '.join(_hand)} closed on a verdict ASSERTED BY HAND that "
                           f"replaced an instrument's opposite verdict on the same delivery. "
                           f"That is a legitimate act \u2014 the verdict is the issuer's (\u00a710.2) \u2014 "
                           f"and it is the one thing here nothing can check (\u00a715.7): read both "
                           f"with `get_verdict`, which carries the displaced one under "
                           f"`overruled`.")}
        return extra

    def _frontier_terminal(self, tasks, root_id):
        """The whole-graph answers that are not steps: no graph at all, or a finished root.

        Returns (terminal_dict, root). Both answers are about the WHOLE graph rather than about
        any candidate, and keeping them inside the collecting loop made that loop look as though
        it might return a terminal from anywhere in its body.
        """
        # SETTLED POSITIVE, not `passed`. A root an older build closed by the clock (a legacy
        # DONE(AUTO_PASS) row — v4.1 writes none; `_how_this_closed` below annotates it) failed the strict test, so a FINISHED run was answered `stuck: true`, "the block is
        # structural: check `list_holes`" — with `blocked_by: []`, an empty `list_holes`, and no
        # signal any party could send except a REOPEN the finality gate may refuse. The completion
        # answer says HOW it closed; it must not deny that it did.
        _passed = settled_positive
        if not tasks:
            # …and a root being written: no graph yet, and no plan to ask for
            return (_at_work(self.engine, running, self._held_by_plan) if (running := self.engine.in_flight_nodes()) else
                    {"complete": False,
                    # The protocol handed to an agent says `auto_decompose` authors the root from
                    # the request itself, with no hand-made `create_task` — so this directive, the
                    # first thing a session is told on an empty project, contradicted it.
                    # …AND THE ONE ACT: no mode is asked first (§10.4: autonomy is per task and role), and the manual
                    # path offered beside it was taken by a customer, refused, who set about writing the code itself and
                    # quit (GB_spreadsheet_engine_tmpekc132, 2026-10-11)
                    "directive": "No graph yet — `plan(request=request)` with the user's request writes the plan, you "
                                 "read it whole, and `auto_decompose(plan=path)` is the go: the system does the work and "
                                 "validates it, and you read its status."}, None)
        if root_id:
            root = self.engine.graph.get_task(root_id)
            if root is not None and _passed(root):
                # …UNLESS THAT ROOT IS A GREEN THAT IS NOT GREEN. The refutation test below was
                # installed on the WHOLE-GRAPH answer only, so asking about a node BY NAME — which is
                # what `next_step(<id>)` does, and what every signal reply calls — walked past it:
                # `gfso status` printed `[X] PASS CONTRADICTED` and `next_steps <id>` answered
                # `complete: true` about the same node in the same second, with no `refuted_passes`
                # key at all (CLI door, wave 23, 2026-09-03; reproduced directly). One question, one
                # predicate, both ways of asking it — a rule that holds at one door and not at the
                # next is the class this product keeps finding in itself.
                if not_yet := (self._not_complete_because_refuted(r) if (r := uncovered(self.engine, root_id)) else
                               _not_complete_while_open(self.engine, o) if (o := open_nodes(self.engine, root_id)) else None):
                    return (not_yet, None)
                if not self.engine.joins.root_landed(root):
                    return (_not_complete_while_joining(self.engine, root), None)
                return ({"complete": True,
                         "directive": f"COMPLETE — root '{root.id}' is DONE/PASS. "
                                      f"Execution finished.",
                         **self._how_this_closed(root_id)}, None)
            return None, root
        # A PROJECT MAY BE A FOREST, and "complete" is a claim about ALL of it. This took the FIRST
        # parentless node and, if that one had passed, announced that execution was finished — while
        # another root sat mid-flight with work owed on it (measured on the MCP door 2026-09-02,
        # where a second root had been created deliberately). Saying a graph is done while it is not
        # is the one kind of wrong answer this product exists to make impossible.
        roots = [t for t in tasks if t.parent_id is None] or [tasks[0]]
        if all(_passed(r) for r in roots):
            # A GREEN THAT IS NOT GREEN IS NOT COMPLETE. A node can stand at PASS while its own current
            # record says FAIL — the signature landed first and the instrument's verdict was refused on a
            # node already terminal. Answering COMPLETE over that is the false green this product exists
            # to refuse, and it is the one answer a person cannot check for themselves. Below an open
            # root it is no answer about the graph: the walk withholds what rests on it and offers its
            # recovery (`over_refuted_passes`) — answered here, one record anywhere took every step from
            # every holder, and the stop hook let each console go (dev graph, 2026-11-23).
            if refuted := uncovered(self.engine):
                return (self._not_complete_because_refuted(refuted), None)
            # …AND NOT WHILE ANYTHING IS STILL OPEN. A child can be attached to a node that has
            # already closed — which the canon's own recovery path needs, since re-decomposition
            # AROUND a consumed terminal is how a defect found later is repaired — and the roots
            # stay passed, so this answered COMPLETE over a graph with an unstarted node visibly in
            # it (HTTP door, 2026-09-02: "5 Done · 1 Not started · root DONE — the goal is met" on
            # one line). V(parent) is the AND over its children (Thm 1), so a passed parent with an
            # unsettled child is a claim that no longer holds; the honest answer is what is open.
            if open_now := open_nodes(self.engine):
                return (_not_complete_while_open(self.engine, open_now), None)
            # …and a ⊥ that landed anyway is SAID, never used to withhold the answer. A validator that
            # could not decide is not a validator that decided against: withholding COMPLETE over one
            # would be reading ⊥ as fail, which §2.3 forbids in those words.
            unresolved = nodes_with_a_refused_report(self.engine)
            extra = ({"unresolved_reports": unresolved,
                      # …AND THE MACHINE-READABLE HALF OF THE SAME SENTENCE. The note below says
                      # this does not make the graph unfinished; a dashboard keying on the LIST
                      # still painted a finished root red (HTTP door, wave 27, 2026-09-06). The
                      # answer to "does this block completion" is a boolean, not a paragraph.
                      "unresolved_reports_block_completion": False,
                      "unresolved_reports_note":
                          (f"a validator ran on {', '.join(unresolved)} and the engine REFUSED its "
                           f"report as ⊥ — evidence, not a verdict, and NOT a reason this is "
                           f"unfinished (§2.3: ⊥ is not fail). `get_verdict` shows what it managed "
                           f"to observe, if you want to decide it yourself.")}
                     if unresolved else {})
            # …and a delivery two parties validated in OPPOSITE directions, where the one left standing
            # was asserted by hand. Beside the answer, never instead of it: overruling an instrument
            # is the issuer's right (§10.2) and no check can establish that a self-named reviewer is
            # independent (§15.7), so withholding COMPLETE would make a correct override unfinishable.
            # What the reader must not be able to miss is that the closure was contested at all —
            # measured on the CLI door (wave 24, 2026-09-04): a hand PASS displaced an instrument's
            # FAIL on a node where nothing had been built, and four of the five surfaces a person
            # reads showed an earned green.
            # …AND HOW THE PASSED ROOTS WERE VALIDATED AT ALL. Three doors asked for this line in two
            # waves: a hand-asserted verdict and an instrument's produce the same `[x]` and the same
            # `complete: true`, and the difference is the whole of what this product measures.
            # SCOPED TO THE ROOT THE CALLER ASKED ABOUT. These three facts were computed over the
            # WHOLE graph while the answer around them is about one root — so `next_steps(root_id=X)`,
            # the loop the documentation tells you to run, carried none of them for X. Measured on
            # the HTTP door (wave 26, 2026-09-06): a hand PASS displaced an instrument's FAIL, and
            # the per-root call answered a bare `complete: true` while the unscoped one carried the
            # contradiction. The documented call was the one that hid it.
            extra = {**extra, **self._how_this_closed(root_id)}
            if len(roots) == 1 and not self.engine.joins.root_landed(roots[0]):
                return (_not_complete_while_joining(self.engine, roots[0]), None)
            if len(roots) == 1:
                return ({"complete": True,
                         "directive": f"COMPLETE — root '{roots[0].id}' is DONE/PASS. "
                                      f"Execution finished.", **extra}, None)
            # SEVERAL ROOTS IS NOT A SHAPE THIS PROJECT HAS ANY MORE, so "every root is DONE/PASS"
            # is not a verdict on a goal — there is no object saying what the PROJECT achieved when
            # nothing composes them (V(parent) = AND(children) needs a parent). Such a graph can only
            # predate the rule; the measured run that motivated it left exactly this on disk, with
            # the real work under a dead root and the green on a childless one. Say what it is
            # instead of reporting a completion no rule backs.
            named = ", ".join(f"'{r.id}'" for r in roots)
            return ({"complete": False, "multi_root": [str(r.id) for r in roots],
                     "directive": (
                         f"{len(roots)} parentless nodes ({named}) are all DONE/PASS, and that is "
                         f"NOT a completed goal: a project has exactly one root, because the root "
                         f"carries the goal's criteria and V(root) is the project's verdict — with "
                         f"several there is no rule composing them and nothing says what was "
                         f"achieved. This graph predates that rule. Decide which of them is the "
                         f"goal and hang the others under it (`revise`/`map_criterion`), or move "
                         f"the separate goals into their own projects (`use_project`)."),
                     **extra}, None)
        # …and the root handed on is one with work LEFT, never a finished one, or the step search
        # below starts from a node whose subtree is already closed.
        return None, next((r for r in roots if not _passed(r)), roots[0])

    def _frontier(self, root_id: Optional[TaskId] = None):
        """Collect ALL currently actionable candidates, priority-ordered (children before parents,
        dep order respected). Returns either a terminal dict ({complete}/{stuck}/empty-graph) or a list of
        (priority, task, action, directive, call) tuples: what `next_steps` answers."""
        _passed = self.engine.joins.landed     # one owner for "did this node earn a pass" — and does it stand where it is read
        # …and the nodes the PLAN GATE holds back: not steps, but not silence either. Kept beside the
        # frontier so `next_steps` can say what they wait on and the dispatcher can say it once per
        # node, without either of them offering an ACCEPT the engine would refuse. Reset per call.
        self._held_by_plan = held = []
        asked = {}     # …each node's wait and party settled once a walk (`Engine.asked_above`), never kept past it

        tasks = self.engine.all_tasks()
        terminal, root = self._frontier_terminal(tasks, root_id)
        if terminal is not None:
            return terminal

        waits = self.engine.start_waits()     # read once per walk (`Engine.producers_awaited`)
        def _deps_ready(tid: TaskId) -> bool:
            """A consumer is executable only once every producer it depends on has PASSED (dep order)."""
            return not self._open_producers(tid, waits)

        under_way = _ancestors_of_work(tasks)   # once per walk: a question must not grow with the graph

        cands = []  # (priority, task, action, directive, call); lower priority acts first
        # …only beneath the node asked: walking every task handed one stream's holder another's verdict to sign
        for t in (tasks := beneath(tasks, root_id)):
            kids = self.engine.graph.get_active_children(t.id)
            # EVERY criterion: V is the conjunction over ALL of them (§2.3), which is what `record_verdict`
            # enforces — a directive listing fewer had a person refused for the one it left out (human door
            # 2026-08-22, two round-trips). Following the instruction has to be enough.
            crits = [c.name for c in t.spec.criteria]
            nm = t.spec.name or str(t.id)
            unread = _waits_for_its_session(self.engine, t, nm, held, cands)
            if self.steps.plan_gate_step(t, kids, crits, nm, cands, held, _passed) or unread:
                continue
            if self._waits_on_work_in_progress(t, kids, held, _passed, asked):
                continue
            _c = self.steps.step_for(t, kids, crits, nm, cands, held, _deps_ready, _passed,
                                      str(t.id) in under_way)
            if _c is not None:
                cands.append(_c)

        if not (cands := over_refuted_passes(self.engine, cands, tasks, held)):
            return self._nothing_to_take(tasks, waits, _deps_ready)
        return sorted(self.steps.by_producers(cands), key=lambda c: (c[0], str(c[1].id)))

    def _waits_on_work_in_progress(self, t, kids, held, _passed, asked: dict) -> bool:
        """Whether this node can take no step because something else must finish first.

        Two cases, both of which a verdict here would be refused for: children of its own have
        not passed (a parent's result is the AND over them, Thm 1), or an independent validator
        is already validating THIS delivery. Both are recorded in `held` with what they wait on,
        because a node in neither list is a node the frontier never mentions."""
        if t.state == State.VALIDATING and kids and not all(_passed(k) for k in kids):
            # …AND SAY WHERE IT WENT. Skipping the parent is right — a verdict on it would be
            # refused (Thm 1) — but it left the node in NO list at all: a person who delivered a
            # parent early watched it sit in VALIDATING for an hour, absent from `steps` and from
            # `waiting`, with the frontier that exists to say what to do never mentioning it
            # (measured on the human door 2026-08-21).
            if self.steps.fails_through_parts(t):
                return False           # not a wait: its FAIL is true now and is the step (`_step_for_a_delivered_node`)
            # A WAIT WHOSE OBJECT CAN NEVER ARRIVE IS NOT A WAIT. A child that settled without
            # passing — ESCALATED (its rework bound spent) or ABANDONED (cancelled) — is terminal,
            # so the parent's AND (Thm 1) can never be satisfied and no verdict will ever become
            # possible here. Reported as an ordinary wait, that is a run which polls "the graph is
            # working, poll again in a minute" for ever: measured on a root delivered over one
            # ESCALATED child and one DONE one. The move that exists is the issuer's own FAIL, and
            # nothing named it.
            _dead = self._never_passes(t.id)
            if _dead:
                _names = ", ".join(f"'{k.id}' is {k.state.name}" for k in _dead)
                held.append(Wait(
                    task_id=str(t.id), state=t.state.name, assignee=t.assignee, kind="children",
                    waits_on=tuple(str(k.id) for k in _dead),
                    why=(f"it was delivered while {_names} — settled WITHOUT passing, so the AND "
                         f"over its children (Thm 1) can never be satisfied and no verdict can "
                         f"ever be given here. This is not a wait that ends by itself"),
                    opens_with=self._out_of_a_dead_wait(t, _dead)).as_dict())
                return True
            held.append(Wait(task_id=str(t.id), state=t.state.name, assignee=t.assignee,
                             kind="children",
                             waits_on=tuple(str(k.id) for k in kids if not _passed(k)),
                             why=("it was delivered while children of its own have not passed, "
                                  "and a parent's verdict is the AND over them (Thm 1) — so no "
                                  "verdict can be given here yet"),
                             opens_with="finish those children; validation follows by itself").as_dict())
            # A VERDICT NOW WOULD BE REFUSED, so this is not the step. The parent's result is
            # the AND over its children (Thm 1) and the PASS gate knows it; offering `validate`
            # here put the highest-priority step on the one node that cannot move, and whoever
            # took it waited on a verdict nobody could give. Measured 2026-08-20 on a live run:
            # a root sat nineteen minutes in VALIDATING after its own plan repair added a child,
            # while that child's `accept` step sat below it on the same frontier. Skipping the
            # parent surfaces the children — and if they cannot move either, the stuck branch
            # below names them.
            return True
        if (up := self.engine.owed_above(t)) is not None:
            # …and a delivery whose check left a clause ⊥ while its issuer's own BLOCK above carries the observation:
            # told to sign the self-check, he was held on every stop to a PASS that would be untrue (12-09)
            who = self.engine.graph.issuer_of(up.id)
            held.append(Wait(task_id=str(t.id), state=t.state.name, assignee=t.assignee, kind="blocker",
                             waits_on=(str(up.id),),
                             why=(f"its delivery is {self.engine.undecided_said(t.id)} (⊥, §2.3), and the observation "
                                  f"it waits on is carried by the BLOCK standing on '{up.id}', whose move is {who}'s: "
                                  f"a PASS would sign what nobody observed and a FAIL what nobody refuted (§12.9 (3))"),
                             opens_with=(f"{who}'s answer to the BLOCK on '{up.id}' — the observation made, the "
                                         f"verdict is signed on it; VALIDATING's bound hands it to its issuer "
                                         f"meanwhile (§12.2). Nothing holds him on the wait: "
                                         + self.engine.undecided_moves(t.id) + ".")).as_dict())
            return True
        if _waits_on_a_question_above(self.engine, t, held, asked):
            return True
        # …and a check of the holder's committed tree before its delivery: its DELIVER is refused while it runs, so the
        # step is no move, and the server's wait waits on the verdict rather than answering this step again
        # (a plan's review holds a step only where the Level-2 gate offers one — `NodeSteps` holds it there)
        running = [c for c in self.engine.checks_running(t.id) if c != "plan"]
        return bool(running) and _held_by_check(t, running[0], held)

    def next_steps(self, root_id: Optional[TaskId] = None) -> dict:
        """The PARALLEL frontier (v2): every currently actionable node, priority-ordered, with a
        `parallel_ok` marker on the execute-class steps.

        All returned `execute` steps are pairwise independent by construction: each is a leaf whose Dep
        producers have PASSED (§2.7 dep order), and distinct ready leaves share no unresolved edge — so the
        orchestrator may delegate them to executors CONCURRENTLY. Non-execute steps (accept / validate /
        rework / resolve / deliver / confirm_cancel) are issuer-side and cheap — do them in the returned order
        before/between delegations. Returns {complete, steps: [step...]} (each step: {task_id, name, state, action,
        criteria, directive} + `parallel_ok`)."""
        result = walked_once(self, root_id, lambda: self._frontier(root_id))
        if isinstance(result, dict):
            # …the waits in EVERY answer: given only beside steps, a consumer's wait on its producer vanished for the
            # length of every validation, stuck or join (UI stream 2026-10-26)
            return (result if result.get("complete") else
                    {**refuted_said(self.engine, root_id), **result, "steps": result.get("steps", []),
                     **self._waiting_on([], root_id)})
        steps = []
        for _, t, action, directive, move in result:
            step = self.steps.step_out(t, action, directive, move)
            # …a leaf's alone: a taken parent carried on through its parts is no work to hand a subagent
            step["parallel_ok"] = action == "execute" and not self.engine.graph.get_active_children(t.id)
            steps.append(step)
        # …AND WHAT IS WAITING, which the list alone never showed. A node held by the dependency
        # order is simply ABSENT from the steps — correct, it is not actionable — so a reader saw
        # one step and no reason for the rest of the graph's silence. Measured 2026-08-20 through
        # the MCP door: two of three children were dep-blocked and appeared nowhere, while
        # `get_dependencies` had every edge and glue note. The pairs go in the answer, not in a
        # second verb the reader has to know about.
        out = {"complete": False, "steps": steps, **self._waiting_on(steps, root_id), **refuted_said(self.engine, root_id),
               # …and an authoring beside the steps: what it holds is no one's idle move
               **({"in_flight": w} if (w := self.engine.authorings.in_flight()) else {})}
        if stranded := [t for t in self.engine.stranded_nodes() if t.state != State.ABANDONED]:
            # …AND WHAT THE GRAPH CANNOT MOVE PAST, whether or not something else is actionable.
            out["stranded"] = [
                {"task_id": str(t.id), "state": t.state.name,
                 "why": (self.engine.why_escalated(t.id) if t.state == State.ESCALATED else
                         f"its rework loop was exhausted (§12.5) — a settled FAIL, and a parent's "
                         f"PASS is the AND over its children, so nothing above it can complete"),
                 "opens_with": (self.engine.issuer_moves_on(t.id) if t.state == State.ESCALATED else
                                self._around(t) + ". A terminal node is not reopened and takes no revision.")}
                for t in stranded]
        return out

    def _blocking_stranded_nodes(self) -> list:
        """The stranded nodes that can actually stop the graph — every one except a tombstone.

        `stranded_nodes` also names ABANDONED ones, and cancellation is an ORDINARY event: the node
        leaves the decomposition (§12.6) and `get_active_children` stops seeing it, so it satisfies
        no conjunction and blocks nothing. Read as a blocker it made the frontier answer
        `stuck: true` for the rest of a healthy run and advise re-decomposing around a node somebody
        had deliberately cancelled. This is the same reading `_never_passes` carries one screen
        above, and it has to hold everywhere the stuck answer is BUILT — the first repair put it
        only on the pre-emption test, and the directive and `blocked_by` beside it went on naming
        the tombstone.
        """
        return [t for t in self.engine.stranded_nodes() if t.state is not State.ABANDONED]

    def _waiting_on(self, steps: list, root_id=None) -> dict:
        """`waiting`: the nodes within the read's root not on the frontier because a producer of theirs has not passed,
        and what the last walk's plan gate held back — a wait outside the root is no part of its read, and the walk
        costs the subtree, not the graph."""
        shown = {s["task_id"] for s in steps}
        waits = self.engine.start_waits()
        out = []
        tasks = beneath(self.engine.all_tasks(), root_id)
        inside = {str(t.id) for t in tasks}
        for t in tasks:
            if str(t.id) in shown or t.state.name in ("DONE", "ABANDONED", "ESCALATED"):
                continue
            if open_prod := self._open_producers(t.id, waits):
                # The SAME shape as a plan-gated wait, because the two sat side by side in one answer
                # with only one of them explaining itself (measured on the human door 2026-08-21).
                out.append(Wait(task_id=str(t.id), state=t.state.name, assignee=t.assignee,
                                kind="dependency", waits_on=tuple(open_prod),
                                why=DEP_WAIT_WHY,
                                # …AND THE NODE'S OWN ISSUER HAS MOVES BESIDES WAITING. "finish X"
                                # is another party's act; where the consumer's contract no longer
                                # needs that input, its issuer retracts the edge and revises rather
                                # than waiting on work nobody is doing (§12.16(ii): a lift held only
                                # by the counterparty is not a lift).
                                opens_with=_dep_wait_opens(self.engine, t, self._own_open(t), open_prod)).as_dict())
        # …AND THE WAIT NOT TAKEN, said where waits are: a node starting before a producer its whole reads
        for (tid, p), cycle in sorted(self.engine.waits_not_taken().items()):
            if tid in inside and (t := self.engine.graph.get_task(TaskId(tid))) is not None:
                out.append(Wait(task_id=tid, state=t.state.name, assignee=t.assignee, kind="dependency",
                                waits_on=(p,), why=(f"not waited: would close a cycle with {' → '.join(cycle)} → {tid} "
                                                    f"— its whole reads {p}, and no order ends that wait"),
                                opens_with=f"nothing to wait for: if '{tid}' needs '{p}''s result, its BLOCK says so"
                                ).as_dict())
        out += [w for w in self._held_by_plan if w["task_id"] in inside]
        return {"waiting": out} if out else {}

    def _open_producers(self, tid, waits) -> list[str]:
        """The producers `tid` waits on (`Engine.producers_awaited`, over the walk's `waits`) that have not landed (`joins.landed`) — a producer not yet
        created counts as open. ONE reading for the dep gate and every wait reported over it: the gate read the join,
        the waits the bare pass, so a consumer whose producer was being joined was neither a step nor a wait."""
        return [f for f in self.engine.producers_awaited(tid, waits)
                if not ((p := self.engine.graph.get_task(TaskId(f))) is not None and self.engine.joins.landed(p))]

    def _edges_into(self, t, say: str = "drop the edge (`remove_dependency(from_id={p}, to_id={t})`) if it was declared "
                                                "in error") -> list:
        """Dropping each edge of its own `t` waits on: a move of the consumer's issuer (`remove_dependency`, keyed on
        `to_id`). A wait taken from its whole is lifted on the whole's edge, not here."""
        return [Move("remove_dependency", str(t.id), say.format(p=p, t=t.id)) for p in self._own_open(t)]

    def _own_open(self, t) -> list[str]:
        """The open producers of `t`'s own Dep edges — the edges its issuer may drop."""
        return self._open_producers(t.id, {str(t.id): {str(e.from_id) for e in self.engine.adopted_dependencies()
                                                       if str(e.to_id) == str(t.id)}})


    def _around(self, t) -> str:
        """The way out of a node settled for good: its parent's split re-admitted around it — the split's own act
        (§11.5), keyed on the parent's Del, not its issuer (critic over 25faf94) — or, for the goal itself, nothing in
        this project."""
        p = _parent_of(self.engine, t.id)
        if p == str(t.id):
            return (f"'{t.id}' is the goal, and nothing above it can carry what it left uncovered: a different goal "
                    f"belongs in another project (`use_project`)")
        return self.engine.offer(Move("map_criterion", p, f"re-decompose '{p}' around it: add a child that carries what "
                                                          f"'{t.id}' left uncovered (`create_task(task_id=<task_id>, parent_id={p}, spec=<spec>, covers=<covers>)`) "
                                                          f"and map it (`map_criterion(parent_id={p}, child_id=<child_id>, criterion_name=<criterion_name>)`)"))

    def _out_of_a_dead_wait(self, t, dead) -> str:
        """The ways out of a delivery whose parts settled without passing: its issuer's FAIL and a re-decomposition
        around the hole, or a REOPEN of a settled part (§12.14) — each its own holder's."""
        return self.engine.offer(
            Move("signal", str(t.id), f"`signal(task_id={t.id}, signal=FAIL)`", Signal.FAIL.name),
            # …the re-decomposition is the split's move, keyed on the node's own split — never folded into the FAIL's words
            Move("decompose", str(t.id), f"re-decompose around the hole (`decompose(parent_id='{t.id}', children=<children>)`)"),
            *(Move("reopen", str(k.id), f"`reopen(task_id={k.id})` if it still has reopens left (§12.14)")
              for k in dead if k.state != State.ESCALATED),
            lead="either ")
