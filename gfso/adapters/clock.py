"""The time the system ran (§12.13), as this process reads it — the one clock every cap of a call it makes runs on.

A machine's wait ages only on the time the system ran it, and a call's cap is such a wait. The project's clock tells that
time by ONE rule (`model.nobody_ran`): a gap between two ticks longer than any tick leaves (`NO_TICK_S`) is time nobody
ran — a host asleep, a process frozen through a Modern Standby, which no OS counter leaves out (Windows' unbiased
interrupt time drops S3/S4 only). This clock reads the same rule over its own ticks: a ticker reads `time.monotonic`
every `TICK_S`, well inside `NO_TICK_S` under any load, and each step is counted whole, or not at all where nobody ran
it. On the wall an L2 checker's call spanning a 3361 s standby was ended 3 s after the wake, 0 tokens, no verdict
(Kernel-Power 507, 2026-12-08). The ticker starts at the first read: a process that never sets a cap runs none."""
from __future__ import annotations

import threading
import time

from gfso.core.graph.model import NO_TICK_S, nobody_ran

#: how often the ticker reads the base clock: a quarter of the gap no tick leaves, so a loaded machine's late tick is
#: still a tick
TICK_S = NO_TICK_S / 4


class Running:
    """Seconds run since made, read off `base` (`time.monotonic`), a step nobody ran (`nobody_ran`) counted as none;
    ticked every `tick` seconds by a thread of its own, started at the first read (None: no ticker), until `stop`."""

    def __init__(self, base=time.monotonic, tick: float | None = TICK_S):
        self._base, self._tick, self._lock, self._stop = base, tick, threading.Lock(), threading.Event()
        self._last, self._ran, self._ticking = base(), 0.0, False

    def __call__(self) -> float:
        with self._lock:
            if self._tick and not self._ticking:
                self._ticking = True
                threading.Thread(target=self._run, name="gfso-running-clock", daemon=True).start()
            now = self._base()
            step, self._last = max(0.0, now - self._last), now
            self._ran += 0.0 if nobody_ran(step) else step
            return self._ran

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self._tick):
            self()


_RUNNING = Running()


def awake() -> float:
    """The time this process ran, in seconds — read by every cap as `clock.awake()`, never bound by name: a test holds
    it here (`tests.support.held_awake`)."""
    return _RUNNING()

