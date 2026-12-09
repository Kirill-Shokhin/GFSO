"""The log does not say what became of a move: neither made nor refused. How it is said, at every door, and the exception
an authoring verb ends by when the packet it rests on is such a move."""
from __future__ import annotations

import contextlib
from typing import Sequence

from gfso.core.types import Signal, SignalData

from .acts import Outcome


def what_is_known(move: str, got: Outcome, reported: bool, repair: str, meanwhile: str) -> str:
    """An undecided move in words; `repair`: what to do after a failed step, `meanwhile`: while the engine is on it."""
    return (f"{move} was not taken by the engine in time and is withdrawn: it is not on the log and will not be. Nothing "
            f"refused it — send it again" if got.withdrawn else
            f"{move} is not on the log: the system's step failed and left no row" + (" (a tech report is filed)" if reported else "")
            + f". Nothing refused it and nothing accepted it" + (f". {repair}" if repair else "") if got.failed else
            f"{move} is with the engine and its outcome is not on the log yet. {meanwhile}")


class Undecided(Exception):
    """Not a ValueError: a verb's refusals are, and what handles a refusal must not take this for one. `stands` / `left`:
    the writes of the same act made before it, and those not made because of it; each act it passes through adds its own."""

    def __init__(self, said: str, sent: bool, task_id: str = "", failed: bool = False):
        super().__init__(said)
        self.said, self.sent, self.task_id, self.failed = said, sent, str(task_id), failed
        self.stands, self.left, self.then = [], [], "Send it again" if failed else ""
        self.whole = False                        # every write of the act stands: what is not known follows it

    @classmethod
    def of(cls, sd: SignalData, got: Outcome, reported: bool, stopped: bool = False) -> "Undecided":
        """`sd`, a packet an authoring verb sent, by the outcome it has now; `stopped`: its engine ends with what its queue holds."""
        if stopped and not got.known:
            return cls(f"{sd.signal.name} of {sd.task_id} is not on the log yet, and its engine is stopping: it lands if it "
                       f"was sent before the stop, else not at all. Nothing refused it", True, sd.task_id)
        return cls(what_is_known(
            f"{sd.signal.name} of {sd.task_id}", got, reported, "",
            "It lands when the engine takes it" if sd.signal == Signal.CANCEL else
            f"Read `get_task(task_id={sd.task_id})` before it is sent again, and send it under this same id: under another it "
            f"makes a second copy"), not got.withdrawn, sd.task_id, got.failed)

    def amid(self, stands: Sequence[str] = (), left: Sequence[str] = (), then: str = "") -> "Undecided":
        """Itself, with the writes of an act it passes through, and what to do of that act."""
        self.stands, self.left, self.then = [*stands, *self.stands], [*self.left, *left], then or self.then
        return self

    @property
    def why(self) -> str:
        """What is known of the move, then which writes of its act stand, which were not made, and what to do."""
        return (self.said + (f". Made by this call and standing: {'; '.join(self.stands)}" if self.stands else "")
                + (f". Not made: {'; '.join(self.left)}" if self.left else "")
                + (f". {self.then}" if self.then else ""))

    def __str__(self) -> str:
        return self.why

    def answer(self) -> dict:
        """The one shape an undecided move is answered in (`tools.signal`), and which writes of the act stand."""
        return {"accepted": None, "undecided": True, "sent": self.sent, "why": self.why,
                **({"task_id": self.task_id} if self.task_id else {}), "stands": self.stands, "not_made": self.left}


@contextlib.contextmanager
def amid(stands: Sequence[str] = (), left: Sequence[str] = (), then: str = ""):
    """Inside an act: what already stands, and what is left, if a move here stays undecided."""
    try:
        yield
    except Undecided as u:
        raise u.amid(stands, left, then)
