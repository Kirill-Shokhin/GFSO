"""How an executor the system runs makes its moves: by the chat's own verb (`tools_llm.SYSTEM_TOOLS["signal"]`), the
system adding the name, the node and the place. `SessionPlace` is the place's half of that verb; `SessionCalls` what a
session may call over its own pipe; a session with no pipe back says its move in its final text, which is read into the
same verb's arguments (`report_into_signals`, `scope_report_into_signals`). `_settle_internal` closes an internal node
on its own self-check. An undecided report sends no delivery."""
from __future__ import annotations

import contextlib
import inspect
import json
import logging
import threading
import typing
import uuid

import psutil

from gfso import store
from gfso.adapters import worktrees as W
from gfso.adapters.llm.stats import stat_line
from gfso.core.protocol.invariants import verdict_word
from gfso.core.graph.model import generation_of_task
from gfso.core.types import EXECUTOR_STATES, State, TaskId, Signal, Verdict
from gfso.issuer import signal_ok as _signal
from gfso.packets import DELIVERED, HELD, TECH_REPORT
from gfso.engine import unread
from gfso.engine.acts import SUPERSEDED, Act
from gfso.engine.audit import stands_re_issued
from gfso.engine.events import quoted
from gfso.engine.loop import read_clean
from gfso.executions import execution_of
from gfso.in_chat import IN_WORK
from gfso.signin import alive, stamp
from gfso.tools import ill_typed
from gfso.tools_llm import SYSTEM_TOOLS
from gfso.workspaces import still_unjoined

log = logging.getLogger(__name__)


def _decided_self_check(raw) -> "Verdict | None":
    """The executor's OWN verdict from its report — PASS, FAIL, or nothing decided.

    §11.2 puts a WORD here and the human door has always insisted on it (`_self_check_verdict` in
    `gfso/tools.py` raises on anything else). The delegated door took a free string and asked only
    whether it was empty, which is not the same question and gave the opposite answer: probed
    2026-09-05, an executor whose `self_validation` read `FAIL` reached DONE with a recorded verdict
    of PASS, and so did `checked`.

    Prose that decides nothing is ⊥, not a pass (§2.3): the node waits for its issuer, exactly as an
    empty field already did. A leading verdict word with a reason after it (`PASS — all green`) is a
    decision and is read as one; anything else is not guessed at.
    """
    return verdict_word(raw, lenient=True)


def decided_status(raw) -> "str | None":
    """Which of the three the executor reported — or nothing, when it reported something else.

    §11.2 gives an executor three moves after it has worked: it delivered, it is blocked, or it
    disputes the contract. The schema says so (`EXECUTOR_SCHEMA`'s `enum`) and the schema is not
    enforced: `parse_structured` validates the presence of KEYS, never their types or their
    enumerations — so the declaration reads as a guarantee and is a comment.

    Six of the seven `enum`s in this package fail CLOSED when a model answers outside them (an
    unknown word becomes not-SUFFICIENT, not-`atomic`, not-PASS). This one failed OPEN, because the
    dispatch below is `if challenge / elif blocked / else`, and `else` is DELIVERED. Probed
    2026-09-08: `{"status": "failed", "summary": "could not do it"}` parses, takes the else, and
    sends DELIVER — an executor saying it could not do the work moves its node to VALIDATING as a
    delivery, where a validator is then paid to validate an artifact its own author disclaimed.

    A word the contract does not define decides nothing, and ⊥ is not a delivery (§2.3). The caller
    routes `None` into the branch that already exists for a report that did not parse: no signal is
    forged, the node stays where it is, and the issuer is told. `"DELIVERED"`, `" blocked "` and the
    like are the same three words and are read as such — what is refused is a fourth meaning.
    """
    word = str(raw or "").strip().lower()
    return word if word in ("delivered", "blocked", "challenge") else None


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

    THE THREE CONDITIONS, each from the same passage and none of them negotiable:
      · INTERNAL only. A public node — any root, or any Del ≠ parent's Del — is the seam where the
        independent verdict is the whole point (§10.3: "self-delegation is legitimate iff the
        validating Issuer is independent"). Never relayed there.
      · A DECIDED self-check only. `self_validation` empty ⇒ nothing was checked, and ⊥ is not a
        pass (§2.3). The node then waits for its issuer, and the dispatcher says so.
      · Not when an observer IS bound to it (`observed`: the system observes every delivery by
        default, `GFSO_VALIDATE_INTERNAL`) — there the verdict stands on the instrument's record, and
        relaying the executor's own word would race it. With no instrument in the roster, the
        self-check is still the only record there is.
    """
    task = engine.graph.get_task(task_id)
    if task is None or engine.graph.is_public(task):
        return
    if observed:
        return
    if self_check is None:
        return
    issuer = str(engine.graph.issuer_of(task_id))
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
            f"(`get_verdict {task_id}`).")
        return
    if _signal(engine, task_id, Signal.PASS, issuer):
        _cb(f"{task_id}: internal node — PASSED on its own self-check (§10.3: its guarantee is "
            f"carried by the validation of the public result above it)")


#: an executor's moves in its work (§11.2), and what of the common verb's arguments its session may say: the name, the
#: node, the place and everything else are the system's (`SessionCalls`)
MOVES = {"delivered": "DELIVER", "blocked": "BLOCK", "challenge": "CHALLENGE"}
FIELDS = ("signal", "result", "self_validation", "reason", "blocker_task_id", "blocker_task_ids", "build")
#: …and what of the common answer is its own: never the graph's next move nor another node's commands
ANSWER = ("accepted", "already", "delivered", "state", "error", "undecided", "sent", "why", "not_delivered", "failing_checks")
#: what a session is told of a fault of the system's: the fault itself is on the system's record alone
FAULT = ("the system failed while it answered this call; nothing of yours is refused, and what failed is on its record. "
         "Call once more; if it fails again, end your turn")
#: the sessions of this process whose round still runs: each reads its own stream to its end
RUNNING: set = set()


def running_still(rec: dict) -> bool:
    """Is the session of an unread move (`unread`) still running — here, or in a process that lives?"""
    return rec["session"] in RUNNING if rec["process"] == stamp(psutil.Process()) else alive(rec["process"])


def last_move(engine, task_id):
    """The node's last accepted entry of the log, or None."""
    return next((e for e in reversed(engine.audit_log(TaskId(str(task_id)))) if not e.rejected), None)


def move(engine, task_id, sig: Signal, executor_id: str, place: "SessionPlace", then=None, **said) -> dict:
    """One move of an executor the system runs, by the one verb every executor signals with — its place the system's. Its
    outcome is the log's, waited for as any sender of the system's own does (`Act.patient`); `then`: what follows its
    landing where that is past the wait."""
    act = Act(patient=True, under=place.started_on)
    out = SYSTEM_TOOLS["signal"](engine, str(task_id), sig.name, str(executor_id), _place=place, _act=act, **said)
    if then is not None and out.get("undecided"):     # …in a thread of its own: the engine's step waits on nothing
        act.then(lambda ok: ok and threading.Thread(target=then, daemon=True).start())
    return out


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
                 unjoined: list = (), start: dict | None = None):
        self.engine, self.task_id, self.executor_id = engine, TaskId(str(task_id)), str(executor_id)
        self.workspace, self.started_on, self.unjoined = workspace, started_on, unjoined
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
        ex = execution_of(self.engine)
        # …A MERGE LEFT HALF-DONE IS NO RESULT: committed, it concluded with the conflict markers in the files, and the
        # tree then contained the part's branch, so the hold below let it through (finder over 190f4db)
        if W.merging(self.workspace[0], self.workspace[1], execution=ex):
            return self._no("a merge left unfinished in its tree (conflicts unresolved): resolve each conflicted file "
                            "and commit the merge")
        (artifact, carried), unstaged = committed_place(self.engine, self.executor_id, self.workspace,
                                                        f"gfso: {self.task_id} delivery")
        if why := unstaged or _not_handed_in(self.engine, self.task_id, self.workspace, carried, self.unjoined):
            return self._no(why)
        if self.act is not None and self.act.outcome.withdrawn:
            return self._no("its session ended while it was prepared; the work stands in its place")
        return None, {"_recorded": (artifact, carried, None),
                      **({"keep": lambda: store.keep(self.engine, ex, carried, self.workspace[1], self.workspace[1], ex),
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
                                  f"gfso: {self.task_id} work under a superseded version")[1]:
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


class SessionCalls:
    """WHAT A SESSION MAY CALL OVER ITS OWN PIPE (`headless._Pipe`): the verbs a chat calls, by the same names, answered in
    the turn that called them — so an executor reads there whether its move is on the log (§12.11) and what a refusal asks
    it to lift (§12.16 ii). The name, the node, the version and the place are the system's, fixed as the session was
    spawned; whatever else it passes is refused, and the answer carries only what is its own. No move of it counts by a
    flag kept here: the round is over where the LOG holds its node moved, or revised, since the session began."""

    tools = (_cut("signal", FIELDS, ("signal",), "Make your move on your node: DELIVER with `result` and "
                  "`self_validation`, BLOCK or CHALLENGE with `reason`. The answer says at once whether the move is "
                  "on the record (`accepted`) and, if it is not, why (`error`): lift that and call again.",
                  {"signal": MOVES.values(), "self_validation": (Verdict.PASS.value, Verdict.FAIL.value)}),
             _cut("tech_report", ("text",), ("text",), TECH_REPORT["description"], {}))

    def __init__(self, place: SessionPlace, cap: int | None = None):
        self.place, self.engine, self.task_id, self.executor_id = place, place.engine, place.task_id, place.executor_id
        self._mark = self.engine.accepted_moves(self.task_id)
        self._deciding = threading.Lock()     # held while a call is decided: whoever ends the round waits its outcome
        self._acts: list[Act] = []            # its moves whose outcome is not known yet
        self._closed = False                  # the round is over: nothing it asks is served any more
        self.unheard = False                  # the engine stopped on a move it took: what became of it is not known
        self.refused: str | None = None       # why the last call moved nothing
        self.failed: str | None = None        # the system's own fault answering a call, for the round's outer door
        self.distrust: str | None = None      # why the session's stream is not its own word (`headless._refusal`)
        self.checked = False                  # …and was that read again at its process's end? Durably: `unread`
        self.session = {"executor": self.executor_id, "session": uuid.uuid4().hex, "cap": cap,
                        "process": stamp(psutil.Process())}
        RUNNING.add(self.session["session"])

    def __call__(self, verb: str, args: dict, running: tuple = (), untrusted=lambda: None) -> dict:
        """The answer to one call — `accepted` true only where the log holds the move. `untrusted()`: why the stream the
        call came in is not the session's own word, read before anything is signed."""
        with self._deciding:
            if self._closed:
                return {"accepted": False, "error": "this session's round is over: nothing it asks is served any more"}
            try:
                out = self._answer(verb, args if isinstance(args, dict) else {}, running, untrusted)
            except Exception as e:                       # noqa: BLE001 — answered, then taken by the round's outer door
                log.exception(f"{self.task_id}: a session's call failed in the system")
                out = {"error": f"{type(e).__name__}: {e}", "unexpected": True}
            if out.get("unexpected"):
                self.failed = str(out["error"])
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
        if verb == "tech_report":
            if not (said := (args.get("text") or "").strip()):
                return {"accepted": False, "error": "`text` must say what the report is"}
            self.engine.tech_report(said, "executor", self.executor_id, self.task_id)
            return {"filed": True}            # …its number, its addressee and the host's time are the project's
        sig = str(args.get("signal") or "").strip().upper()
        if sig not in MOVES.values():
            return {"accepted": False, "error": f"this session's moves are {', '.join(MOVES.values())} (§11.2)"}
        if why := untrusted():
            self.distrust = why
            return {"accepted": False, "error": f"nothing is signed over this session's stream: {why}"}
        self.place.running, self.place.act = running, (act := Act(under=self.place.started_on, session=self.session))
        self._acts = [a for a in self._acts if not a.known.is_set()] + [act]
        try:
            out = SYSTEM_TOOLS["signal"](self.engine, str(self.task_id), sig, self.executor_id, _place=self.place, _act=act,
                                         **{k: v for k, v in args.items() if k != "signal"})
        finally:
            act.withdraw()                    # …however the verb ended: nothing where the engine took it
        return {k: out[k] for k in (*ANSWER, "refused", "unexpected") if k in out}

    @property
    def moved(self):
        """The session's own accepted move on the log, or None."""
        log_ = [e for e in self.engine.audit_log(self.task_id) if not e.rejected][self._mark:]
        return next((e for e in reversed(log_) if e.signal.name in MOVES.values()
                     and str(e.source) == self.executor_id), None)

    def settle(self, _cb, observed: bool) -> None:
        """What its accepted move sets moving once its process is gone and its stream was read to its end."""
        if read_clean(self.engine.graph, TaskId(str(self.task_id)), self.session["session"]) and (
                m := last_move(self.engine, self.task_id)).signal == Signal.DELIVER:
            _settle_internal(self.engine, self.task_id, _decided_self_check(m.self_validation), _cb, observed)

    def held(self, why: str, stop: bool) -> bool:
        """Its move, where it still stands, left to its issuer: `why` its stream is not taken as its own word; `stop`: the
        project stopped on it for a person, in the same act."""
        note = lambda: unread.note(self.engine.graph, self.task_id, self.session["session"], ended=why)
        return self.engine.stops.stop_for_the_moves(note) if stop else note()

    @contextlib.contextmanager
    def round(self, _cb):
        """The round it serves: a fault of the system's raised in it leaves its move, where one stands, held on its node;
        one met again on a version the system re-issued after such a move stops the project: each Start buys one round."""
        try:
            yield
        except Exception as e:
            self.over()
            why = f"the system failed ({type(e).__name__}) before that session's stream was read to its end"
            if self.held(why, stop=stands_re_issued(self.engine.audit_log(self.task_id))):
                _cb(f"{self.task_id}: its move stands on the record and nothing is settled on it: {why}")
            raise
        finally:
            RUNNING.discard(self.session["session"])

    def close(self) -> None:
        """The round is over: a call being decided is taken back unless the engine took it, and none is served after."""
        for act in self._acts:
            act.withdraw()
        with self._deciding:
            self._closed = True

    def over(self) -> bool:
        """Is the round over by the log — its node moved or was revised since the session began? Asked before every
        process of the round starts, at each end of its turns and once its process is gone — where nobody reads the answer
        of a call still being decided: its move is withdrawn, unless the engine took it, and then its outcome is the
        round's (`Engine.waited_out`): not known where the engine stopped on it, and no process starts over that."""
        for act in self._acts:
            act.withdraw()
        with self._deciding:
            for act in self._acts:
                act.withdraw()
                self.unheard |= not self.engine.waited_out(act, self.task_id, self.executor_id)
            self._closed |= (over := self.unheard or self.place.superseded
                             or self.engine.accepted_moves(self.task_id) != self._mark)
        return over


def report_into_signals(engine, task_id, executor_id, task, report: dict, status: str, llm, _cb, observed: bool = False,
                        workspace: tuple | None = None, started_on: tuple | None = None, unjoined: list = (),
                        start: dict | None = None) -> None:
    """A session's final text as the arguments of the one verb (`move`) — a session with no pipe back to the system: a
    scope's, a tool loop's. Its consent to a node still OFFERED is its report (Inv-1)."""
    place = SessionPlace(engine, task_id, executor_id, workspace, started_on, unjoined, start)
    if place.superseded:
        return place.put_by(_cb)
    if (sig := MOVES.get(status)) is None:
        # THE GUARD SITS WITH THE DISPATCH IT GUARDS: every word that is neither `challenge` nor `blocked` was once read
        # as a delivery (§11.2; probed 2026-09-08)
        _cb(f"{task_id}: executor reported status {quoted(status, 80)}, which is none of delivered / blocked "
            f"/ challenge (§11.2) — no signal sent, the node stays where it is; issuer attention "
            f"needed · {stat_line(llm)}")
        engine.emit_info("delegate", f"{task_id}: undecided status {quoted(status, 80)} — no signal forged")
        return
    if task.state.name == "OFFERED" and sig != "CHALLENGE":
        move(engine, task_id, Signal.ACCEPT, executor_id, place)
    # WHAT IT SAID, not whether it said anything: an executor reporting "FAIL" on its own work once closed its node DONE
    # with a recorded verdict of PASS (2026-09-05). Prose that decides nothing is no word (§2.3)
    self_check = _decided_self_check(report.get("self_validation"))
    said = ({"result": report.get("summary"), "self_validation": self_check and str(self_check.value),
             "build": build if isinstance(build := report.get("build"), str) else None} if sig == "DELIVER" else
            {"reason": report.get("reason", "")})
    if sig == "BLOCK":
        # …a list of none named as null: it names no blocker
        said |= {"blocker_task_id": report.get("blocker_task_id") or None, "blocker_task_ids": (
            [b for b in ids if b] if isinstance(ids := report.get("blocker_task_ids"), list) else ids)}
    spent = stat_line(llm)

    def landed() -> None:
        """What its accepted move says and sets moving, however late it lands."""
        _cb(f"{task_id}: {DELIVERED if sig == 'DELIVER' else f'executor signalled {sig}'}"
            + (f" ({quoted(report.get('reason') or '', 80)})" if sig != "DELIVER" else "") + f" · {spent}")
        if sig == "DELIVER":
            _settle_internal(engine, TaskId(str(task_id)), self_check, _cb, observed)
    out = move(engine, task_id, Signal[sig], executor_id, place, then=landed, **said)
    if out.get("accepted"):
        return landed()
    if out.get("undecided"):              # …neither refused nor handed in: no next session is told of a refusal
        return _cb(f"{task_id}: {out['why']} · {spent}")
    why = str(out.get("error") or "the system has not answered")
    _cb(f"{task_id}: its {sig} was not taken — {why} · {spent}")
    # …the next session's packet says a refused delivery's cause; a refused dispute is the issuer's step, on the log
    # (`Parking.contested_reason`)
    engine.emit_info("delegate", f"{task_id}: {HELD}{why}" if sig == "DELIVER" else
                     f"{task_id}: {sig} refused during {task.state.name} — {quoted(report.get('reason') or '', 200)}")


def committed_place(engine, executor_id, workspace: tuple | None, message: str) -> tuple:
    """((tree, commit), None) of the node's place committed whole (`W.commit_all`) — of Nones with no place —, or with why
    where its files could not be staged: nothing is then committed, nor handed in as though it were."""
    if workspace is None:
        return (None, None), None
    try:
        return W.commit_all(workspace[0], workspace[1], message, executor_id, execution=execution_of(engine),
                            branch=workspace[2]), None
    except (W.NotStaged, W.NotCarried) as e:
        return (None, None), str(e)


def _not_handed_in(engine, task_id, workspace: tuple | None, commit: str | None, unjoined: list) -> str | None:
    """Why `commit` of the node's place is no delivery its executor may hand in — the cause it
    reads and lifts by its own moves (§12.16 ii) — or None."""
    # …ITS FILES IN ITS TREE: a nested repository is recorded as a commit, its files no part of the delivery, so no
    # judge's copy could be held to it — refused here, where its executor can still lift it, not at the copy, where the
    # node was re-asked blind until it escalated
    if commit and (inner := W.nested(workspace[1], commit, execution=execution_of(engine))):
        return W.nested_cause(inner)
    # …AND IT CARRIES ITS PARTS' WORK. Told in its packet to merge four parts that conflicted, a root's executor
    # rewrote their files instead, never merged, and delivered a tree without the JOINs a part had passed on; its
    # deliveries failed until the run's ceiling (GB_sql_database_tn03ao788, 2026-10-16). Merging is its own move.
    if left := still_unjoined(engine, workspace, task_id, unjoined, commit):
        return (f"its tree does not contain the work of part(s) {', '.join(left)}, whose branch did not merge here: a "
                f"whole is handed in as the integration of its parts (`git merge` each, resolve)")
    return None


def scope_report_into_signals(engine, order: list, executor_id: str, report: dict, llm, _cb,
                               workspace: tuple | None = None, started_on: dict | None = None,
                               unjoined: list = (), start: dict | None = None) -> None:
    """The scope session's report, wrapped into each node's own signals in build order, parts first. The
    deliveries are not self-settled: they wait in VALIDATING for the scope's one validation. A whole is
    delivered only over parts that are delivered or done — never over a part that blocked, disputed, or was
    not reported on."""
    by = {str(e.get("task_id")): e for e in report.get("nodes") or () if isinstance(e, dict)}
    for t in order:
        t = engine.graph.get_task(t.id)
        if t is None or t.state.name not in EXECUTOR_STATES:
            continue
        entry = by.get(str(t.id))
        # a whole is handed in with its parts — in rework too, in the same session that reworks them. Waiting for
        # the parts to pass first cost one more session and one more validation per failed round than the same
        # task posed as a leaf, and one task must cost the same wherever the seam falls (the author's honesty
        # condition). A part that fails again fails the whole again and spends the whole's rounds: so does the
        # leaf's every failing round — the whole's budget is its issuer's forecast of rounds, and a round of the
        # whole is one session of the scope.
        short = [str(k.id) for k in engine.graph.get_active_children(t.id) if k.state.name not in ("VALIDATING", "DONE")]
        status = decided_status(entry.get("status")) if entry is not None else None
        if entry is None or (short and status == "delivered"):
            _cb(f"{t.id}: not signalled — " + (f"its part(s) {', '.join(short)} were not delivered, and a whole "
                                                f"is handed in with its parts" if entry is not None else
                                                "the scope session reported nothing on it"))
            continue
        if status == "blocked":
            # A BLOCK ON A NODE OF THE SAME SCOPE IS NOT A BLOCK: that node is this session's own work, and a
            # block resolves only when its blocker is DONE — which inside the scope waits on the scope's own
            # validation, which waits on this node. Measured: the whole BLOCKED on its part, the part on its
            # sibling, and the scope stood with nothing to run. Only blockers outside the scope are signalled;
            # a node blocked on its own scope alone stays open for the scope's next session.
            inside = {str(m.id) for m in order}
            outside = [b for b in (entry.get("blocker_task_ids") or ()) if b and str(b) not in inside]
            one = entry.get("blocker_task_id")
            if one and str(one) in inside:
                one = None
            if not outside and not one and ((entry.get("blocker_task_ids") or ())
                                            or entry.get("blocker_task_id")):
                _cb(f"{t.id}: not signalled — it named only nodes of its own scope as blockers, which this "
                    f"scope's sessions build; it stays open for the next one")
                continue
            entry = {**entry, "blocker_task_ids": outside, "blocker_task_id": one}
        report_into_signals(engine, t.id, executor_id, t, {**entry, "summary": str(entry.get("summary") or "")},
                             decided_status(entry.get("status")) or str(entry.get("status")), llm, _cb,
                             observed=True, workspace=workspace,
                             started_on=(started_on or {}).get(str(t.id)), unjoined=unjoined, start=start)
