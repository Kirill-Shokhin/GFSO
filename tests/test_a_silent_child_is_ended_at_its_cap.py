"""A model call is ended at its cap whether or not the child speaks.

The cap was checked only as a line of the stream arrived, so a child that goes silent holds the read past any cap —
only the node's own state bound (T_validate, §12.2) ends the wait around it. Seen as a root validation that stood
340 minutes with no answer across a sleep of the machine (AUTO json_parser, 2026-09-28).
"""
import subprocess
import sys
import threading
import time

from gfso.adapters.llm.headless import ClaudeCodeProvider
from tests.support import until


def test_a_child_that_writes_nothing_is_killed_at_the_cap(monkeypatch):
    given, timer = [], threading.Timer
    monkeypatch.setattr(threading, "Timer", lambda interval, *a, **k: given.append(interval) or timer(interval, *a, **k))
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdout=subprocess.PIPE, text=True)
    envelope, text, _ = ClaudeCodeProvider()._read_stream(proc, time.monotonic(), 2)
    # …what ended the read is read off the child: ended by the cap, not exited when it chose to (its own exit is 0)
    assert until(lambda: proc.poll() is not None) and proc.returncode != 0, "the read ended when the child chose to"
    assert envelope is None and text == []
    assert given and max(given) <= 2, f"the cap's timer was set {given} s for a cap of 2"
