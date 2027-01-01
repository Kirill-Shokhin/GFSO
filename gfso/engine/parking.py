"""What waits on a decision nobody has made yet: a node whose automatic validation gave up, one whose executor stopped
without a signal, one whose executor disputes its contract from a state where CHALLENGE is not admissible.

The two parks are in memory on purpose — each is exactly as durable as the decision behind it, and a restart re-tries.
So is a round's wait for its next try, where the account's limit or the place down refused it and the project goes on.
The dispute is not a park: it is the executor's word, on the log as its refused CHALLENGE, and read from there. It was
three fields and eight methods inside `Engine`, beside the signal machine (sync audit, D-F10)."""
from __future__ import annotations

import time
from typing import Callable, Optional

from gfso.core.graph.model import Graph, generation_of_task, is_its_executor
from gfso.core.protocol.fsm import CHALLENGE_FROM
from gfso.core.types import TERMINAL_STATES, Signal, State, Task, TaskId
from gfso.engine.audit import VERSION_INSTALLING

#: The states whose entry answers a dispute: the CANCEL's, and the terminals, where no contract is left to dispute
_ANSWERED = TERMINAL_STATES | {State.CANCELLING}
#: …and those where a refused CHALLENGE is no such dispute: where it is admitted it was refused for something else, which
#: its refusal names; in CHALLENGED the standing CHALLENGE carries it
_CARRIED = frozenset(CHALLENGE_FROM) | {State.CHALLENGED} | _ANSWERED


class Parking:
    """The parked nodes of one engine's graph — the issuer's to decide, said on every surface."""

    def __init__(self, graph: Graph, moves: Callable[[TaskId], int]):
        self._graph, self._moves = graph, moves
        # Nodes where AUTOMATIC validation gave up (two reports, no verdict). The dispatcher says so
        # in the log and the node then sits in VALIDATING forever with the frontier still printing
        # "VALIDATE this" — measured 2026-08-20: two nodes stood 9 and 5 minutes, and only a hand
        # `validate_result` moved them. In-memory on purpose: a restarted dispatcher re-tries the
        # validation from scratch, so the parking is exactly as durable as the decision behind it.
        self._validation_parked: set = set()
        # …and nodes whose EXECUTOR's rounds ended with nothing signalled (a run cut at its turn
        # cap, an unreadable report, a crash, a session that gave up past a refusal). The node stays in EXECUTING, where only the deadline
        # moves it; measured on the delegated coreutils run, a leaf sat there to the run's ceiling
        # while its issuer read "executor's move". In memory for the same reason as above.
        # Keyed to the node's Del, generation, state and count of accepted transitions at the park: a
        # park describes THAT executor on THAT packet version with nothing moved since, so a reassign, a
        # revision, or any transition (a BLOCK and its resolution included) ends it by itself — no exit
        # has to remember to clear it.
        self._execution_parked: dict[str, tuple] = {}
        self._refused: dict[str, tuple] = {}      # what refused a round of the node, and until when (`refused`)
        self._retries: dict[str, dict] = {}       # …and its wait for the next, keyed as a park is (`wait_for_retry`)

    def park_validation(self, task_id) -> None:
        """The dispatcher's record: automatic validation of this node gave up (two reports, no verdict)."""
        self._validation_parked.add(str(task_id))

    def unpark_validation(self, task_id) -> None:
        """A fresh validation attempt has started — the park no longer describes it."""
        self._validation_parked.discard(str(task_id))
        self._refused.pop(str(task_id), None)

    def refused(self, task_id, by: str, why: str, until: Optional[float] = None, **lifts) -> None:
        """What refused a call of this node — the limit, the account, its place — where that is no stop of the project:
        `Stops.pause`'s arguments, landed on the node."""
        if task_id is not None:
            self._refused[str(task_id)] = (why, until)

    def what_refused(self, task_id) -> tuple:
        """(why, until) its round was refused, taken by whoever gives the round back; (None, None) where nothing was."""
        return self._refused.pop(str(task_id), (None, None))

    def wait_for_retry(self, task_id, why: str, at: float) -> None:
        """Its round is tried again at `at`, refused for `why`; `since` is the first refusal's while nothing moved and no
        call of it answered between (`answered`)."""
        if (t := self._graph.get_task(TaskId(str(task_id)))) is not None:
            was, key = self._retries.get(str(task_id)) or {}, self._park_key(t)
            self._retries[str(task_id)] = {"key": key, "why": why, "at": at,
                                           "since": was["since"] if was.get("key") == key else time.time()}

    def retry_of(self, t: Task) -> Optional[dict]:
        """{why, since, at} while the node waits for its round's next try, else None."""
        rec = self._retries.get(str(t.id))
        return rec if rec and rec["at"] > time.time() and rec["key"] == self._park_key(t) else None

    def answered(self, task_id) -> None:
        """A call of the node's round answered: what is refused after it is a wait of its own."""
        if (rec := self._retries.get(str(task_id))) and rec["at"] <= time.time():
            self._retries.pop(str(task_id), None)

    def contested_reason(self, task_id: TaskId, since: int = 0) -> Optional[str]:
        """Why this node's executor disputes its contract from a state where CHALLENGE is not admissible (§12.4 admits
        it from OFFERED, EXECUTING and REWORKING), or None. `since`: only a dispute refused at or after this place in the
        node's log — what one session of his raised (`delegate.session_moved_nothing`).

        A dispute is the executor's report. It is open from his CHALLENGE refused in a state where CHALLENGE is
        inadmissible, until either the issuer's answering act — a new version (ASSIGN, ACCEPT_CHALLENGE), a CANCEL, a
        terminal state — or the executor's own first accepted act in a state where CHALLENGE was his channel: a
        CHALLENGE there carries it, now a dispute with its two answers (§12.4, §16.12); a DELIVER or BLOCK there
        withdraws it — he had the channel and chose to meet the criteria. Refused in CHALLENGED it is none: the standing
        CHALLENGE carries it and REJECT_CHALLENGE answers it.

        Read off the log, where the refused CHALLENGE stands with its signer and reason (Inv-7): one record, which a
        restart reads back the same — a copy in memory died with the process and the issuer's step with it (§11.1,
        Thm 11). Settled is not erased: the refused row stays on the log as history."""
        t, audit = self._graph.get_task(task_id), self._graph.audit
        log = audit.get_entries(task_id) if t is not None and audit is not None else []
        for i in range(len(log) - 1, -1, -1):
            e = log[i]
            if not e.rejected and (e.signal in VERSION_INSTALLING or e.new_state in _ANSWERED
                                   or e.old_state in CHALLENGE_FROM and is_its_executor(t, e.source)):
                return None
            if (e.rejected and e.signal == Signal.CHALLENGE and e.old_state not in _CARRIED
                    and is_its_executor(t, e.source)):
                return (e.reason or "no reason given")[:600] if i >= since else None
        return None

    def with_the_issuer(self, task_id: TaskId, since: int = 0) -> Optional[str]:
        """The open dispute while it is the issuer's alone — the node stands where CHALLENGE is not admissible, so its
        executor has no signal to carry it; in a state that admits it the node is its executor's, his first act there
        carrying or withdrawing it."""
        t = self._graph.get_task(task_id)
        return self.contested_reason(task_id, since) if t is not None and t.state not in CHALLENGE_FROM else None

    def parked_validations(self) -> frozenset:
        """Nodes whose automatic validation has GIVEN UP — read by the doors, written by the dispatcher.

        Asked through a method because a door reaching for the field by `getattr` with a default is
        the duck-typed private reach the coupling ratchet counts, and because the default silently
        turns "the engine has no such idea" into "nothing is parked" — the two are not the same
        answer and only one of them is true."""
        return frozenset(self._validation_parked)

    def park_execution(self, task_id: TaskId, past_disk: Optional[str] = None, note: Optional[str] = None) -> None:
        """The dispatcher's record: this node's executor stopped without a signal, `note` how. The executor's state is
        its issuer's to end by any of the catch-alls (§12.13) — but where `past_disk` says why its place is past its disk
        bound, which no session there lifts."""
        t = self._graph.get_task(task_id)
        if t is not None:
            self._execution_parked[str(task_id)] = self._park_key(t) + (past_disk, note)

    def execution_park_reason(self, t: Task) -> Optional[str]:
        """Why the parked node's place is past its disk bound, or None where that is not what parked it."""
        return self._execution_parked[str(t.id)][-2] if self.is_execution_parked(t) else None

    def execution_park_note(self, t: Task) -> Optional[str]:
        """How the parked node's rounds ended with nothing signalled, or None where its park does not say."""
        return self._execution_parked[str(t.id)][-1] if self.is_execution_parked(t) else None

    def execution_park_said(self, t: Task) -> Optional[str]:
        """What a park past the disk bound means, said once for every reader — the frontier's step and the machine
        issuer's question: its place's directories hold more than its bound, so no session in that place lifts it."""
        if (why := self.execution_park_reason(t)) is None:
            return None
        return (f"{why}, so every session started in that place — a new packet version's included — is ended again; "
                f"its work so far is kept on disk")


    def unpark_execution(self, task_id: TaskId) -> None:
        """A fresh executor run has started on the node — the park no longer describes it."""
        self._execution_parked.pop(str(task_id), None)
        self._refused.pop(str(task_id), None)

    def _park_key(self, t: Task) -> tuple:
        return (str(t.assignee), generation_of_task(t), t.state, self._moves(t.id))

    def is_execution_parked(self, t: Task) -> bool:
        """Parked = in the work-state visit, under the Del and packet version, the park was recorded for."""
        key = self._execution_parked.get(str(t.id))
        return (key is not None and t.state in (State.OFFERED, State.EXECUTING, State.REWORKING)
                and key[:-2] == self._park_key(t))

    def parked_executions(self) -> frozenset:
        """Nodes whose delegated executor stopped without a signal — the issuer's to decide."""
        return frozenset(str(t.id) for t in self._graph.subtree(None) if self.is_execution_parked(t))


#: what only the user does to lift a place past its disk bound — the frontier's step and the machine executor's BLOCK say it
USERS_WAY = ("only the user lifts it: a server restart counts the place again from what it then holds (GFSO_NODE_DISK "
             "and GFSO_NODE_FILES set the bound), then answer the BLOCK; or hand a corrected plan (`auto_decompose` with `spec`, or "
             "`refine_plan` on its file, then `auto_decompose(plan=path)` on a new project); or close the goal")
