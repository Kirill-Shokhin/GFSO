"""A process the server spawns does not outlive the server.

Measured 2026-09-22: a delegated run's server was killed at its ceiling and four `opus` validators it
had started went on running and spending, with nobody left to receive what they found. On Windows
the parent is killed HARD — no exit handler runs — and its child and that child's own child must be
gone. On POSIX a hard kill is the named residue (`gfso.adapters.children`); what is pinned there is
the exit the server itself takes, `os._exit` after `reap`.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time

import pytest

from gfso.adapters import children

GRAND = ("import subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c','import time; "
         "time.sleep(60)']); print(p.pid, flush=True); time.sleep(60)")

PARENT = r"""
import os, subprocess, sys, time
from gfso.adapters import children
children.bind_this_process()
child = children.adopt(subprocess.Popen([sys.executable, "-c", GRAND], stdout=subprocess.PIPE,
                                        text=True, **children.spawn_kw()))
print(child.pid, child.stdout.readline().strip(), flush=True)
if os.name != "nt":
    time.sleep(0.5)
    children.reap()
    os._exit(0)
time.sleep(60)
""".replace("GRAND", repr(GRAND))


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:                                                     # a zombie is not a live child
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split(")")[-1].split()[0] != "Z"
    except OSError:          # with /proc, the zombie was reaped between the two looks; without it, the kill decides
        return not os.path.isdir("/proc")


class _Process:
    """One process watched from while it lived. On Windows by its handle, never by its number: of 3000 processes started
    here 1517 got a number used before, some within a second (measured 2026-12-03), so a number still listed is no sign
    that this process lives."""

    def __init__(self, pid: int):
        self.pid, self._handle = pid, None
        if os.name == "nt":
            k = self._k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.OpenProcess.restype = ctypes.c_void_p
            k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            k.CloseHandle.argtypes = [ctypes.c_void_p]
            self._handle = k.OpenProcess(0x00100000, False, pid)                # SYNCHRONIZE
            assert self._handle, f"process {pid} is not there to watch: error {ctypes.get_last_error()}"

    def alive(self) -> bool:
        return _alive(self.pid) if self._handle is None else self._k.WaitForSingleObject(self._handle, 0) == 0x102

    def ends(self, within: float = 10) -> bool:
        deadline = time.time() + within
        while time.time() < deadline and self.alive():
            time.sleep(0.2)
        return not self.alive()

    def close(self):
        if self._handle:
            self._k.CloseHandle(self._handle)


@pytest.mark.skipif(not os.path.isdir("/proc"), reason="the race is between the kill and the /proc read")
def test_a_child_reaped_between_the_two_looks_is_not_alive(monkeypatch):
    """Measured on ubuntu 3.11, 2026-10-18: the kill found the zombie, its reaper took it before /proc was read, and
    the failed read was taken for a live child — the main test's last look failed on a child already gone."""
    monkeypatch.setattr(os, "kill", lambda pid, sig: None)
    monkeypatch.setattr("builtins.open", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError(a[0])))
    assert not _alive(4242)


def test_the_servers_children_and_theirs_die_with_it():
    parent = subprocess.Popen([sys.executable, "-c", PARENT], stdout=subprocess.PIPE, text=True,
                              cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    child, grand = (_Process(int(x)) for x in parent.stdout.readline().split())
    if os.name == "nt":
        assert child.alive() and grand.alive()
        parent.kill()                                        # hard: nothing of the parent runs
    parent.wait()
    assert child.ends(), "the child outlived the process that spawned it"
    assert grand.ends(), "the child's own child outlived it"
    child.close(), grand.close()


def test_ending_a_call_ends_what_the_call_started():
    """A timed-out or finished `claude` call is ended with its own shells: killing the leader alone
    left them running (on POSIX they sat in a group nobody remembered once the leader was gone)."""
    leader = children.adopt(subprocess.Popen([sys.executable, "-c", GRAND], stdout=subprocess.PIPE,
                                             text=True, **children.spawn_kw()))
    grand = _Process(int(leader.stdout.readline()))
    if os.name != "nt":                   # the leader dies first; its group must still be taken
        os.kill(leader.pid, 9)
        leader.wait()
    children.kill_tree(leader)
    children.release(leader)
    assert grand.ends(), "the call's own child outlived the call"
    grand.close()


LATE = r"""
import subprocess, sys, time
from gfso.adapters import children
children.bind_this_process()
children.reap()                                # the server has begun to stop
p = children.adopt(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                    **children.spawn_kw()))
time.sleep(1)
print(p.poll() is not None, flush=True)
"""


def test_a_child_started_after_the_server_reaped_is_ended_at_once():
    """POSIX: a worker thread still running when the server reaps may start the next `claude` call
    a moment later; nothing after the reap would end it. (Windows: the job ends it with the process.)"""
    if os.name == "nt":
        pytest.skip("the job object ends it with the process on Windows")
    out = subprocess.run([sys.executable, "-c", LATE], capture_output=True, text=True,
                         cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).stdout
    assert out.strip() == "True", "a child adopted after the reap was left running"
