"""How an executor the system runs makes its moves: by the chat's own verb (`tools_llm.SYSTEM_TOOLS["signal"]`), the
system adding the name, the node and the place. `SessionPlace` is the place's half of that verb; `SessionCalls` what a
session may call of the system. `_settle_internal` closes an internal node
of the system's own on its self-check."""
from __future__ import annotations

import contextlib
import inspect
import logging
import threading
import typing
import uuid

from gfso import past, store
from gfso.adapters import worktrees as W
from gfso.core.protocol.invariants import verdict_word
from gfso.core.graph.model import generation_of_task
from gfso.core.types import PLACE_DOWN, State, TaskId, Signal, Verdict
from gfso.issuer import signal_ok as _signal
from gfso.packets import TECH_REPORT
from gfso.engine import unread
from gfso.engine.acts import SUPERSEDED, Act
from gfso.engine.audit import stands_re_issued
from gfso.engine.events import quoted
from gfso.engine.loop import read_clean
from gfso.executions import execution_of
from gfso.in_chat import IN_WORK
from gfso.signin import THIS_PROCESS, alive
from gfso.tools import ill_typed
from gfso.tools_llm import SYSTEM_TOOLS
from gfso.workspaces import still_unjoined

log = logging.getLogger(__name__)


def _settle_internal(engine, task_id: TaskId, self_check, _cb, observed: bool = False) -> None:
    """An INTERNAL node completes on its own self-check — §10.3, read literally.

    The canon does not leave this open. An internal node is one whose Del equals its parent's, and
    of it §10.3 says: it "**self-verifies** — DELIVER carries `self_validation`" — and is "**not**
    independently validated", because "the guarantee for the whole internal decomposition is carried
    by the validation of the agent's public result" (Thm 1, non-redundancy). The agent "stakes all
    internal work on one public validation". There is no second party owed a verdict here: the
    issuer of an internal node IS the same scope as its executor, by the definition that makes the
    node internal. So the PASS the FSM needs is not the system inventing a verdict — it is the
    executor's own verdict, already in the delivery packet, arriving as the signal.

    Without it a subtree delegated to ONE role deadlocks: nothing independent fires (correctly), and
    nothing signs (measured 2026-08-20 on the shipped autonomous demo — a delivery in 57 seconds,
    then half an hour of stillness). Making it wait invents a seam §10.3 says is not there.

    THE CONDITIONS, none of them negotiable:
      · INTERNAL only. A public node — any root, or any Del ≠ parent's Del — is the seam where the
        independent verdict is the whole point (§10.3: "self-delegation is legitimate iff the
        validating Issuer is independent"). Never relayed there.
      · A DECIDED self-check only. `self_validation` empty ⇒ nothing was checked, and ⊥ is not a
        pass (§2.3). The node then waits for its issuer, and the dispatcher says so.
      · Not when an observer IS bound to it (`observed`: the system observes every delivery by
        default, `GFSO_VALIDATE_INTERNAL`) — there the verdict stands on the instrument's record, and
        relaying the executor's own word would race it. With no instrument in the roster, the
        self-check is still the only record there is.
      · Not where its HOLDER signs (`holder_signs`): a session performed it in the name of a party whose moves the
        system does not make, and its report is no signature of his (§10.2). The node waits in VALIDATING for him.
    """
    task = engine.graph.get_task(task_id)
    if task is None or engine.graph.is_public(task):
        return
    if observed:
        return
    if self_check is None:
        return
    issuer = str(engine.graph.issuer_of(task_id))
    if engine.holder_signs(task_id):
        _cb(f"{task_id}: delivered in {issuer}'s name, its self-check {self_check}; the verdict is {issuer}'s to sign "
            f"(§10.2) — `get_verdict(task_id={task_id})`, then PASS or FAIL")
        return
    # …AND IT GOES ON THE RECORD, because a verdict nobody can read afterwards is not evidence that
    # anything was checked. The executor's own words per criterion are what §10.3 asks an internal
    # node to carry, and what the PASS gate below now looks for (measured on the human door
    # 2026-08-21: DELIVER → PASS eight seconds apart, DONE, and `get_verdict` answering "it has not
    # been validated" about the same node).
    # …ONCE. The DELIVER that carried `self_validation` is already recorded by the engine as ONE
    # self-report (`engine/loop.py`), which is what the executor actually said: one word about the
    # delivery as a whole. Re-recording it here fanned that word out into a row per criterion — a
    # stronger claim than the evidence, written over the truthful record, with which of the two
    # survived decided by the route the delivery took (register 2026-08-22, finding 3). So this
    # writes only when nothing is on the record for this delivery.
    if engine.current_exec_verdict(task_id) is None:
        try:
            engine.record_reviewer_verdict(task_id, self_check, [], reviewer=str(task.assignee),
                                           observed={c.name: str(self_check)
                                                     for c in task.spec.criteria})
        except Exception:
            log.warning(f"could not record the internal self-check on {task_id}", exc_info=True)
    # BOTH DECISIONS, or this is not a relay of the executor's verdict but a filter on it. §10.3
    # rests an internal node's completion on the self-check; reading only the affirmative half meant
    # a node whose executor said its own work had FAILED was closed DONE anyway (probed 2026-09-05).
    if self_check != Verdict.PASS:
        # AND THE NEGATIVE HALF STOPS HERE, DELIBERATELY. A self-FAIL is one word about the delivery
        # as a whole and names no criteria, while Inv-3 (§12.8) requires a FAIL to say WHICH — so
        # relaying it would mean inventing that set on the executor's behalf, which is the same
        # manufacture-a-verdict move in the other direction. The refusal is on the record and the
        # node waits for the party who can name them.
        _cb(f"{task_id}: its executor FAILED its own delivery (§11.2 self_validation). The node "
            f"stays in VALIDATING and its ISSUER decides: a FAIL must name the criteria it is "
            f"about (Inv-3), and a one-word self-check names none. The report is on the record "
            f"(`get_verdict(task_id={task_id})`).")
        return
    if _signal(engine, task_id, Signal.PASS, issuer):
        _cb(f"{task_id}: internal node — PASSED on its own self-check (§10.3: its guarantee is "
            f"carried by the validation of the public result above it)")


#: an executor's moves in its work (§11.2), and over an offer that asks his consent alone: {what a round ended as: its move}
MOVES = {"delivered": "DELIVER", "blocked": "BLOCK", "challenge": "CHALLENGE"}
CONSENT = {"accepted": "ACCEPT", "challenged": "CHALLENGE"}
#: …and what of the common verb's arguments each move says: the name, the node, the place and everything else are the
#: system's (`SessionCalls`)
SAYS = {"DELIVER": ("result", "self_validation", "serves", "build"), "BLOCK": ("reason", "blocker_task_id", "blocker_task_ids"),
        "CHALLENGE": ("reason",), "ACCEPT": ()}
#: …and what of the common answer is its own: never the graph's next move nor another node's commands
ANSWER = ("accepted", "already", "delivered", "state", "error", "undecided", "sent", "why", "not_delivered", "failing_checks")
#: what a session is told of a fault of the system's: the fault itself is on the system's record alone
FAULT = ("the system failed while it answered this call; nothing of yours is refused, and what failed is on its record. "
         "Call once more; if it fails again, end your turn")
#: the sessions of this process whose round still runs: each reads its own stream to its end
RUNNING: set = set()


def gone(rec: dict) -> str:
    """Why the session of an unread move (`unread`) runs no more — here, or its process dead —, or "" while it does."""
    here = rec["process"] == THIS_PROCESS
    if rec["session"] in RUNNING if here else alive(rec["process"]):
        return ""
    return f"{'its round' if here else 'the server that ran it'} ended before that session's stream was read to its end"


unread.gone = gone


def last_move(engine, task_id):
    """The node's last accepted entry of the log, or None."""
    return next((e for e in reversed(engine.audit_log(TaskId(str(task_id)))) if not e.rejected), None)


def move(engine, task_id, sig: Signal, executor_id: str, place: "SessionPlace", **said) -> dict:
    """One move the system makes for an executor of its own (the dispatcher's ACCEPT), by the one verb every executor signals
    with — its place the system's. Its outcome is the log's, waited for as any sender of the system's own does
    (`Act.patient`)."""
    act = Act(patient=True, under=place.started_on)
    return SYSTEM_TOOLS["signal"](engine, str(task_id), sig.name, str(executor_id), _place=place, _act=act, **said)


class SessionPlace:
    """THE PLACE OF A NODE THE SYSTEM WORKS, as `signal` asks it (`in_chat.at_a_chats_place` answers for a chat): what an
    ACCEPT starts from (`start`, the commit the place stood at: `workspaces.place_start`), and for a DELIVER either why
    it is refused — a cause its executor lifts by its own moves (§12.16 ii), read in that call — or the place committed
    whole: the result as it stands at DELIVER (§11.3), fixed before the signal, since a PASS may join it at once.

    `workspace`: (base, place, branch), None where the node has none. `started_on`: the node's version as the session
    began; any other standing now, no session of it answers (Inv-1). `unjoined`: the parts whose branch did not merge
    into the place as it began; a whole still lacking one is no delivery (§4.3, §8.7). `running`: the session's own
    background commands, where its stream tells them."""

    def __init__(self, engine, task_id, executor_id, workspace: tuple | None = None, started_on: tuple | None = None,
                 unjoined: list = (), start: dict | None = None, execution=None):
        self.engine, self.task_id, self.executor_id = engine, TaskId(str(task_id)), str(executor_id)
        self.workspace, self.started_on, self.unjoined = workspace, started_on, unjoined
        # …WHERE IT BEGAN, for every act of the session's to its end: read again after a revision, its record in force no
        # more, this host's git was turned on the container's place and the round broke, its node parked (critic)
        self.execution = (execution or execution_of(engine, None, self.task_id)) if workspace is not None else None
        self.start, self.running, self.act = start or {}, (), None      # …`act`: the move being prepared, a session's

    @property
    def superseded(self) -> bool:
        """Was the contract revised since the session began?"""
        now = self.engine.graph.get_task(self.task_id)
        return (self.started_on is not None and now is not None
                and tuple(generation_of_task(now)) != tuple(self.started_on))

    def __call__(self, sig: str) -> tuple:
        """What `signal` asks of a place. No rule of a session's is said here by raising: whatever raises is a fault of the
        system's, and none of the kinds its door reads as a refusal."""
        try:
            return self._asked(sig)
        except (ValueError, KeyError, TypeError) as e:
            raise RuntimeError(f"{type(e).__name__}: {e}") from e

    def _asked(self, sig: str) -> tuple:
        if self.superseded:
            return {"refused": True, "error": SUPERSEDED}, {}
        if sig == "ACCEPT" and self.start.get("commit"):
            return None, {"_recorded": (None, self.start["commit"], None)}
        if sig != "DELIVER" or self.workspace is None:
            return None, {}
        # …nothing committed for a move §12.4 does not admit: it moved the branch a validation of the last delivery reads.
        # A repeat of the delivery that stands is known by its words, and answered with that one's commit (`acts.repeats`);
        # any other is the state's own refusal and is not sent: the work back in hand meanwhile, it landed with no commit
        # …but for the state its own ACCEPT, still with the engine, opens before this one
        if ((st := self.engine.graph.get_state(self.task_id)) not in IN_WORK
                and not (st == State.OFFERED and self.engine.undecided_on(self.task_id))):
            return self.engine.refusal_of(self.task_id, Signal.DELIVER).as_dict(), {}
        # …A FILE STILL BEING WRITTEN IS NO RESULT. Its lift is named as its tools make it: told only "stop it", a session
        # wrote «I cannot stop the dev server» and gave up
        if self.running:
            return self._no(f"a background command of yours is still running ({'; '.join(map(str, self.running))[:300]}): "
                            f"wait for its notification or stop it — through Bash, kill its process (`pkill -f "
                            f"'<its command line>'`, or `kill <its pid>`) — then call again")
        ex = self.execution
        # …A MERGE LEFT HALF-DONE IS NO RESULT: committed, it concluded with the conflict markers in the files, and the
        # tree then contained the part's branch, so the hold below let it through (finder over 190f4db)
        if W.merging(self.workspace[0], self.workspace[1], execution=ex):
            return self._no("a merge left unfinished in its tree (conflicts unresolved): resolve each conflicted file "
                            "and commit the merge")
        (artifact, carried), unstaged = committed_place(self.engine, self.executor_id, self.workspace,
                                                        f"gfso: {self.task_id} delivery", ex)
        if why := unstaged or _not_handed_in(self.engine, self.task_id, self.workspace, carried, self.unjoined, ex):
            return self._no(why)
        if self.act is not None and self.act.outcome.withdrawn:
            return self._no("its session ended while it was prepared; the work stands in its place")
        return None, {"_recorded": (artifact, carried, None),
                      "range": carried and past.range_at_delivery(self.engine, self.workspace[1], ex, self.task_id,
                                                                  carried),
                      **({"keep": lambda: store.keep(self.engine, ex, carried, self.workspace[1], self.workspace[1], ex,
                                                     then=lambda: past.record_ranges(self.engine, ex, carried)),
                          "drop": lambda: None} if carried else {})}

    @staticmethod
    def _no(why: str) -> tuple:
        return {"refused": True, "error": f"NOT delivered — {why}"}, {}

    def put_by(self, _cb) -> None:
        """What a session of a superseded version wrote goes on the record as that version's, never into a later
        delivery."""
        _cb(f"{self.task_id}: its session's contract was revised while it worked — nothing signalled; the node waits "
            f"under its new version")
        if why := committed_place(self.engine, self.executor_id, self.workspace,
                                  f"gfso: {self.task_id} work under a superseded version", self.execution)[1]:
            _cb(f"{self.task_id}: its work under the superseded version is not on the record — {why}")


def _cut(verb: str, fields: tuple, required: tuple, said: str, words: dict) -> dict:
    """A verb of the one registry as a session's tool: its own arguments, cut to `fields` (`words`: the ones that take
    only certain words)."""
    hints = typing.get_type_hints(inspect.unwrap(SYSTEM_TOOLS[verb]))
    kinds = {f: {"type": "array", "items": {"type": "string"}} if list in typing.get_args(hints[f]) else {"type": "string"}
             for f in fields}
    return {"name": verb, "description": said, "inputSchema": {
        "type": "object", "required": list(required), "additionalProperties": False,
        "properties": {f: {**kinds[f], **({"enum": list(words[f])} if f in words else {})} for f in fields}}}


def tools_of(moves: dict, named: bool = False) -> tuple:
    """What a session whose moves are `moves` may call, as its tools; `named`: each move names its node, one of several."""
    own = ("signal", "task_id") if named else ("signal",)
    fields = tuple(dict.fromkeys(f for m in moves.values() for f in SAYS[m]))
    said = {m: " and ".join(f"`{f}`" for f in SAYS[m][:3 if m == "DELIVER" else 1]) for m in moves.values()}
    return (_cut("signal", (*own, *fields), own, ("Make your move on the node `task_id` names, yours: " if named else "Make your move on your node: ")
                 + ", or ".join(m + (f" with {w}" if w else "") for m, w in said.items())
                 + ". The answer says at once whether the move is on the record (`accepted`) and, if it is not, why "
                   "(`error`): lift that and call again.",
                 {"signal": moves.values(), "self_validation": (Verdict.PASS.value, Verdict.FAIL.value)}),
            _cut("tech_report", ("text",), ("text",), TECH_REPORT["description"], {}))


class SessionCalls:
    """WHAT A SESSION MAY CALL OF THE SYSTEM — over its own pipe (`headless._Pipe`), from the tool loop (`ToolLoop`): the verbs a chat calls, by the same names, answered in
    the turn that called them — so an executor reads there whether its move is on the log (§12.11) and what a refusal asks
    it to lift (§12.16 ii). The name, the node, the version and the place are the system's, fixed as the session was
    spawned; whatever else it passes is refused, and the answer carries only what is its own. No move of it counts by a
    flag kept here: the round is over where the LOG holds each of its nodes moved, or revised, since the session began.

    A session that carries several nodes (`inside`: every node of their scope; `node`: whose session it is) names the one
    each move is on. A whole is handed in with its parts, and a node of the scope is no blocker: it is this session's own
    work, and a block on it waits on the scope's one validation, which waits on the blocked node."""

    def __init__(self, *places: SessionPlace, cap: int | None = None, moves: dict = MOVES, node=None, inside=()):
        self.places, self.engine, self.executor_id = {str(p.task_id): p for p in places}, places[0].engine, places[0].executor_id
        self.task_id = TaskId(str(node)) if node is not None else places[0].task_id
        self.moves, self.inside, self.tools = moves, frozenset(map(str, inside)), tools_of(moves, bool(inside))
        self._marks = {tid: self.engine.accepted_moves(TaskId(tid)) for tid in self.places}
        self._deciding = threading.Lock()     # held while a call is decided: whoever ends the round waits its outcome
        self._acts: list[tuple] = []          # (its moves whose outcome is not known yet, the node of each)
        self._closed = False                  # the round is over: nothing it asks is served any more
        self.unheard = False                  # the engine stopped on a move it took: what became of it is not known
        self.refused: str | None = None       # why the last call moved nothing
        self.place_down: list | None = None   # …[its place, why], where that was down under it
        self.held_back: dict = {}             # {node: why its last DELIVER was not taken}
        self.failed: str | None = None        # the system's own fault answering a call, for the round's outer door
        self.distrust: str | None = None      # why the session's stream is not its own word (`headless._refusal`)
        self.checked = False                  # …and was that read again at its process's end? Durably: `unread`
        self.session = {"executor": self.executor_id, "session": uuid.uuid4().hex, "cap": cap,
                        "process": THIS_PROCESS}
        RUNNING.add(self.session["session"])

    def __call__(self, verb: str, args: dict, running: tuple = (), untrusted=lambda: None) -> dict:
        """The answer to one call — `accepted` true only where the log holds the move. `untrusted()`: why the stream the
        call came in is not the session's own word, read before anything is signed or filed."""
        with self._deciding:
            if self._closed:
                return {"accepted": False, "error": "this session's round is over: nothing it asks is served any more"}
            try:
                out = self._answer(verb, args if isinstance(args, dict) else {}, running, untrusted)
            except Exception as e:                       # noqa: BLE001 — answered, then taken by the round's outer door
                log.exception(f"{self.task_id}: a session's call failed in the system")
                out = {"error": f"{type(e).__name__}: {e}", "unexpected": True}
            if out.get("unexpected"):
                self.failed = "; ".join(filter(None, (self.failed, str(out["error"]))))   # …every fault, in order
            if verb == "signal":
                self.place_down = out.get(PLACE_DOWN)
            # …what no rule of the system's said is a fault's own text: it names the host's files, and is the record's alone
            if not {"accepted", "filed", "refused"} & out.keys():
                out = {"accepted": False, "error": FAULT}
            if verb == "signal" and not out.get("accepted"):
                self.refused = str(out.get("error") or "the system has not answered")
            return out

    def _answer(self, verb: str, args: dict, running: tuple, untrusted) -> dict:
        tool = next((t for t in self.tools if t["name"] == verb), None)
        mine = tuple(tool["inputSchema"]["properties"]) if tool else ()
        if why := ill_typed(args):
            return {"accepted": False, "error": f"{why}: nothing was sent"}
        # …a field that is not its own is named, quoted, its value never said back
        if foreign := sorted(k for k in args if k not in mine):
            return {"accepted": False, "error": f"this session says only {', '.join(mine)}; not {quoted(', '.join(foreign), 200)}: "
                                                f"its node, its name and its place are the system's"}
        if why := untrusted():
            self.distrust = why
            return {"accepted": False, "error": f"nothing is signed or filed over this session's stream: {why}"}
        if verb == "tech_report":
            if not (said := (args.get("text") or "").strip()):
                return {"accepted": False, "error": "`text` must say what the report is"}
            self.engine.tech_report(said, "executor", self.executor_id, self.task_id)
            return {"filed": True}            # …its number, its addressee and the host's time are the project's
        sig = str(args.get("signal") or "").strip().upper()
        if sig not in self.moves.values():
            return {"accepted": False, "error": f"this session's moves are {', '.join(self.moves.values())} (§11.2)"}
        tid = str(args.get("task_id")) if self.inside else str(self.task_id)
        out = {"accepted": False, "error": why} if (why := self._not_so(tid, sig, args)) else self._sent(tid, sig, args,
                                                                                                         running)
        if sig == "DELIVER" and tid in self.places:
            self.held_back.pop(tid, None)
            if out.get("error"):
                self.held_back[tid] = str(out["error"])
        return {k: out[k] for k in (*ANSWER, "refused", "unexpected", PLACE_DOWN) if k in out}

    def _sent(self, tid: str, sig: str, args: dict, running: tuple) -> dict:
        """The verb's own answer to the move, made in its node's place."""
        place = self.places[tid]
        place.running, place.act = running, (act := Act(under=place.started_on, session=self.session))
        self._acts = [(a, t) for a, t in self._acts if not a.known.is_set()] + [(act, place.task_id)]
        try:
            return SYSTEM_TOOLS["signal"](self.engine, tid, sig, self.executor_id, _place=place, _act=act,
                                          **{k: v for k, v in args.items() if k not in ("signal", "task_id")})
        finally:
            act.withdraw()                    # …however the verb ended: nothing where the engine took it

    def _not_so(self, tid: str, sig: str, args: dict) -> str | None:
        """Why this move is none of this session's, whatever the engine would say of it, or None."""
        if tid not in self.places:
            return f"`task_id` names one of this session's nodes ({', '.join(self.places)}), not {quoted(tid, 80)}"
        if sig == "DELIVER" and (short := [str(k.id) for k in self.engine.graph.get_active_children(TaskId(tid))
                                           if str(k.id) in self.inside and k.state not in (State.VALIDATING, State.DONE)]):
            return (f"NOT delivered — its part(s) {', '.join(short)} are not delivered: a whole is handed in with its parts, "
                    f"after them. Where you disputed or blocked one, leave the whole: a later session hands it in")
        if sig == "BLOCK" and (ours := self.inside & {str(b) for b in (args.get("blocker_task_id"),
                                                                       *(args.get("blocker_task_ids") or ()))}):
            return (f"{', '.join(sorted(ours))}: no blocker, a node of this session's own scope — build and deliver it "
                    f"first; name only what stands outside: nothing was sent")
        return None

    @property
    def moved(self) -> dict:
        """{node: the session's own accepted move on the log}."""
        out = {}
        for tid, mark in self._marks.items():
            log_ = [e for e in self.engine.audit_log(TaskId(tid)) if not e.rejected][mark:]
            if e := next((e for e in reversed(log_) if e.signal.name in self.moves.values()
                          and str(e.source) == self.executor_id), None):
                out[tid] = e
        return out

    def settle(self, _cb, observed: bool) -> None:
        """What its accepted moves set moving once its process is gone and its stream was read to its end."""
        for tid in self.moved:
            if read_clean(self.engine.graph, TaskId(tid), self.session["session"]) and (
                    m := last_move(self.engine, tid)).signal == Signal.DELIVER:
                _settle_internal(self.engine, TaskId(tid), verdict_word(m.self_validation), _cb, observed)

    def held(self, why: str, stop: bool) -> bool:
        """Its moves, where they still stand, left to their issuers: `why` its stream is not taken as its own word; `stop`:
        the project stopped on them for a person, in the same act."""
        note = lambda: any([unread.note(self.engine.graph, TaskId(tid), self.session["session"], ended=why)
                            for tid in self.places])
        return self.engine.stops.stop_for_the_moves(note) if stop else note()

    @contextlib.contextmanager
    def round(self, _cb):
        """The round it serves: a fault of the system's raised in it leaves its move, where one stands, held on its node;
        one met again on a version the system re-issued after such a move stops a project a machine holds: each Start buys
        one round."""
        try:
            yield
        except Exception as e:
            self.over()
            why = f"the system failed ({type(e).__name__}) before that session's stream was read to its end"
            if self.held(why, stop=self.engine.a_machine_holds() and any(
                    stands_re_issued(self.engine.audit_log(TaskId(t))) for t in self.places)):
                _cb(f"{', '.join(self.places)}: what it moved stands on the record and nothing is settled on it: {why}")
            raise
        finally:
            RUNNING.discard(self.session["session"])

    def close(self) -> None:
        """The round is over: a call being decided is taken back unless the engine took it, and none is served after."""
        for act, _ in self._acts:
            act.withdraw()
        with self._deciding:
            self._closed = True

    def over(self) -> bool:
        """Is the round over by the log — each of its nodes moved or revised since the session began? Asked before every
        process of the round starts, at each end of its turns and once its process is gone — where nobody reads the answer
        of a call still being decided: its move is withdrawn, unless the engine took it, and then its outcome is the
        round's (`Engine.waited_out`): not known where the engine stopped on it, and no process starts over that."""
        for act, _ in self._acts:
            act.withdraw()
        with self._deciding:
            for act, tid in self._acts:
                act.withdraw()
                self.unheard |= not self.engine.waited_out(act, tid, self.executor_id)
            self._closed |= (over := self.unheard or all(
                p.superseded or self.engine.accepted_moves(p.task_id) != self._marks[tid] for tid, p in self.places.items()))
        return over


def committed_place(engine, executor_id, workspace: tuple | None, message: str, execution) -> tuple:
    """((tree, commit), None) of the node's place committed whole (`W.commit_all`) — of Nones with no place —, or with why
    where its files could not be staged: nothing is then committed, nor handed in as though it were."""
    if workspace is None:
        return (None, None), None
    try:
        return W.commit_all(workspace[0], workspace[1], message, executor_id, execution=execution,
                            branch=workspace[2]), None
    except (W.NotStaged, W.NotCarried) as e:
        return (None, None), str(e)


def _not_handed_in(engine, task_id, workspace: tuple | None, commit: str | None, unjoined: list, execution) -> str | None:
    """Why `commit` of the node's place is no delivery its executor may hand in — the cause it
    reads and lifts by its own moves (§12.16 ii) — or None."""
    # …ITS FILES IN ITS TREE: a nested repository is recorded as a commit, its files no part of the delivery, so no
    # validator's copy could be held to it — refused here, where its executor can still lift it, not at the copy, where the
    # node was re-asked blind until it escalated
    if commit and (inner := W.nested(workspace[1], commit, execution=execution)):
        return W.nested_cause(inner)
    # …AND IT CARRIES ITS PARTS' WORK. Told in its packet to merge four parts that conflicted, a root's executor
    # rewrote their files instead, never merged, and delivered a tree without the JOINs a part had passed on; its
    # deliveries failed until the run's ceiling (GB_sql_database_tn03ao788, 2026-10-16). Merging is its own move.
    if left := still_unjoined(engine, workspace, task_id, unjoined, commit, execution):
        return (f"its tree does not contain the work of part(s) {', '.join(left)}, whose branch did not merge here: a "
                f"whole is handed in as the integration of its parts (`git merge` each, resolve)")
    return None
