"""Is a wait on an issuer the same wait again? Read off the log alone, so a restart changes nothing.

A node stood BLOCKED (or ESCALATED), was answered, and stands there again with nothing changed: the answer that changed
nothing was no answer. What CHANGES a node is something it has not had before: its contract's words and checks, its
executor, the split under it, a producer, a delivered tree. A new deadline or rework bound is no change; neither is a
return to a contract or an executor it already had. A contract the system rewords by itself counts once: its second
unproductive rewording is the same wait again.

An issuer who cannot answer his parts BLOCKs on the node he executes. Which parts raised that BLOCK no field says: they
are the ones standing then (`stood`), and it repeats an earlier answered one where each of them stood at that one and
nothing changed for it since."""
from __future__ import annotations

import json
from typing import Callable, Iterable, Optional

from gfso.core.types import Signal, State
from gfso.engine.audit import VERSION_INSTALLING, AuditEntry, block_after, words_of

#: the states a node waits on its issuer in, with a question he may be unable to answer
STANDING = frozenset({State.BLOCKED, State.CHALLENGED, State.ESCALATED})
#: the states a holder may say BLOCK from (§12.4) — an offer he takes first
CAN_BLOCK = frozenset({State.OFFERED, State.EXECUTING, State.REWORKING})
#: the moves that answer a wait and let the node go on
_ANSWERS = frozenset({Signal.RESOLVE_BLOCK, Signal.ASSIGN})


def contract_of(d: dict) -> str:
    """The contract's words and checks of a logged packet: not its deadline, its bound or its executor."""
    return json.dumps([d.get("description"), d.get("criteria"), d.get("scope"), d.get("accepted_risks")], sort_keys=True)


def _facts(e: AuditEntry, node: str, parts: set, producers: set) -> Iterable[tuple]:
    """(the fact, whether the system's own rewording made it) of one accepted entry, for `node`."""
    tid = str(e.task_id)
    packet = json.loads(e.spec) if e.spec and e.signal in VERSION_INSTALLING else None
    if tid == node and packet is not None:
        yield ("contract", contract_of(packet)), e.by_system
        yield ("executor", packet.get("assignee")), False
    if tid == node and e.signal == Signal.DELIVER and (tree := e.artifact or e.commit):
        yield ("tree", tree, e.build), False
    if tid in parts:
        if e.signal == Signal.DELIVER and (tree := e.artifact or e.commit):
            yield ("part's tree", tid, tree, e.build), False
        if packet is not None:
            yield ("part", tid), False
            yield ("part", tid, contract_of(packet)), e.by_system
        elif e.new_state == State.CANCELLING:
            yield ("part gone", tid), False
    if tid in producers:
        if packet is not None:
            yield ("producer", tid), False
        elif e.new_state == State.DONE:
            yield ("passed", tid, e.artifact or ""), False


class Waits:
    """The log read for the waits of its nodes. `parts_of(node)`: the ids ever in its split; `producers_of(node)`: the
    ids it waits on along Dep; `holds(node)`: the nodes whose issuer executes `node` and may carry their question up
    to it."""

    def __init__(self, entries: list[AuditEntry], parts_of: Callable, producers_of: Callable, holds: Callable):
        self._log = [(i, e) for i, e in enumerate(entries) if not e.rejected]
        self._parts, self._producers, self._holds = parts_of, producers_of, holds

    def visits(self, node, state: State) -> list[tuple[int, Optional[int]]]:
        """Every entry of `node` into `state` — (where, where it was answered, or None) —, oldest first."""
        out, waits = [], False
        for i, e in ((i, e) for i, e in self._log if str(e.task_id) == str(node)):
            if waits and e.signal in _ANSWERS:
                out[-1] = (out[-1][0], i)
            # …a wait that lapsed into the issuer's decision is answered by the decision
            waits = e.new_state == state or waits and e.signal == Signal.TIMEOUT and e.new_state == State.ESCALATED
            if e.new_state == state and e.old_state != state:
                out.append((i, None))
        return out

    def stood(self, node, at: int) -> frozenset:
        """The nodes whose question `node`'s holder had when the log stood at `at`."""
        mine, state = set(map(str, self._holds(node))), {}
        for i, e in self._log:
            if i >= at:
                break
            if str(e.task_id) in mine and e.new_state is not None:
                state[str(e.task_id)] = e.new_state
        return frozenset(t for t, s in state.items() if s in STANDING)

    def _unchanged(self, node, at: int, now: int, before: Optional[int] = None) -> bool:
        """Did nothing new come to `node` in the log between `at` and `now` — the system's own rewording of it aside
        where it already answered the wait before this one (`before`) by nothing but that?"""
        hard, soft = self._new(node, at, now)
        if hard:
            return False
        return not soft or before is not None and not self._new(node, before, at)[0]

    def _new(self, node, at: int, now: int, split: bool = True) -> tuple[bool, bool]:
        """(a change, a rewording of the system's own) `node` had between `at` and `now` and never before `at`; its
        split's left out where not `split`: a part's change is that part's."""
        seen, hard, soft = set(), False, False
        parts, prods = set(map(str, self._parts(node) if split else ())), set(map(str, self._producers(node)))
        for i, e in self._log:
            if i >= now:
                break
            for fact, own in _facts(e, str(node), parts, prods):
                if i > at and fact not in seen:
                    hard, soft = hard or not own, soft or own
                seen.add(fact)
        return hard, soft

    def repeated(self, node, state: State, above: Iterable = ()) -> bool:
        """Does `node` stand in `state` again with nothing changed since an earlier answered visit? `above`: the nodes over
        it, where an answer in words given after it came to stand is a change."""
        visits = self.visits(node, state)
        if not visits or visits[-1][1] is not None:
            return False
        now = visits[-1][0]
        if self.told_since(now, above):
            return False
        answered = [at for at, answer in visits[:-1] if answer is not None]
        if not answered:
            return False
        standing = self.stood(node, now) if state == State.BLOCKED else frozenset()
        if not standing:
            return self._unchanged(node, answered[-1], now, answered[-2] if len(answered) > 1 else None)
        for part in standing:
            with_it = [at for at in answered if part in self.stood(node, at)]
            if not with_it or not self._unchanged(part, with_it[-1], now, with_it[-2] if len(with_it) > 1 else None):
                return False
            if self._new(node, with_it[-1], now, split=False)[0]:
                return False
        return True

    def told_since(self, at: int, above: Iterable) -> bool:
        """Was one of `above` answered in words after the log stood at `at`, its block or its decision?"""
        above, block, escalated = set(map(str, above)), {}, set()
        for i, e in self._log:
            if (t := str(e.task_id)) not in above:
                continue
            was = block.get(t) is not None or t in escalated
            block[t] = block_after(e, block.get(t))
            (escalated.add if e.new_state == State.ESCALATED else escalated.discard)(t)
            if i > at and was and e.signal in _ANSWERS and (words_of(e) or e.signal == Signal.ASSIGN):
                return True
        return False

    def reworded(self, node, state: State) -> bool:
        """Did the system reword `node`'s contract since the last visit of `state` that was answered?"""
        visits = self.visits(node, state)
        answered = [at for at, answer in visits[:-1] if answer is not None]
        return bool(answered) and self._new(node, answered[-1], visits[-1][0])[1]

    def seen(self, node) -> tuple[set, set]:
        """(every contract, every executor) `node` has had."""
        facts = [f for _, e in self._log for f, _ in _facts(e, str(node), set(), set())]
        return {f[1] for f in facts if f[0] == "contract"}, {f[1] for f in facts if f[0] == "executor"}
