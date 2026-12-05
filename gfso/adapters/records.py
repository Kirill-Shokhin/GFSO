"""What the system's own records have in common: a file on this installation's data, which no session mounts, turning over,
and how a reading of many changed paths is said in a bounded line whatever a session chose to change."""
from __future__ import annotations

import collections
import contextlib
import json
import logging
import os
import time
from pathlib import Path

try:
    import fcntl
    msvcrt = None
except ImportError:
    fcntl = None
    import msvcrt

log = logging.getLogger(__name__)
#: a record turns over at this size, its last turn kept: what a session asks for fills no disk, and what it turns out is said
CAP = 16 * 2 ** 20
#: of one reading: the paths named, each at most this long, and the directories counted where not all could be named
NAMES, NAME_CUT, COUNTED = 200, 300, 50


def append(path: Path, row: dict, cap: "int | None" = None) -> None:
    """`row` on the record at `path`, turned over past `cap` with its last turn kept; a file a reader holds open just now
    goes on growing: a row is worth more than the size."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with one_at_a_time(path.with_suffix(".lock")):
        turned = False
        if path.exists() and path.stat().st_size >= (CAP if cap is None else cap):
            try:
                os.replace(path, path.with_suffix(".jsonl.1"))
                turned = True
            except OSError as e:
                log.warning(f"the record {path.name} did not turn over now ({e}): it goes on growing")
        with path.open("a", encoding="utf-8") as f:
            f.write((json.dumps({"at": row["at"], "turned": "what came before the last turn is gone"}) + "\n" if turned else "") + json.dumps(row) + "\n")


def rows_of(path: Path) -> tuple:
    """(the rows of the record at `path`, how many of its lines could not be read): one torn line stops no reader."""
    rows, bad = [], 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if path.exists() else ():
        try:
            row = json.loads(line)
        except ValueError:
            row = None
        if isinstance(row, dict):        # …a torn line can read as a number: every reader takes objects
            rows.append(row)
        else:
            bad += 1
    return rows, bad


_HELD: dict = {}      # lock path → the open file holding it, for this process's life or until let go


def _taken(f) -> bool:
    """`f`'s lock taken now, or False where another holds it."""
    try:
        if fcntl:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        return True
    except OSError:
        return False


def _held(path: Path, patience: float = 0.0) -> bool:
    """This process holds `path`'s lock until it ends — the OS dropping it however it does — or lets it go (`_let_go`);
    False where another holds it past `patience`."""
    if str(path) in _HELD:
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+b")
    end = time.time() + patience
    while not _taken(f):
        if time.time() >= end:
            f.close()
            return False
        time.sleep(0.2)
    _HELD[str(path)] = f
    return True


def _let_go(path: Path) -> None:
    """`path`'s lock let go, where this process holds it."""
    if (f := _HELD.pop(str(path), None)) is not None:
        f.close()       # …the OS drops a lock with its handle


def hold_the_home(home, patience: float = 5.0) -> bool:
    """This process is the one server of `home` until it ends, the OS dropping the lock however it does; False where
    another holds it past `patience`, the time a server just told to stop takes to go."""
    return _held(Path(home) / "serve.lock", patience)


def home_served(home) -> bool:
    """Does a process — this one or another — hold `home` as its server (`hold_the_home`)? Asked by taking the lock and
    letting it go at once: a server starting meanwhile waits that instant out in its patience."""
    path = Path(home) / "serve.lock"
    if str(path) in _HELD:
        return True
    if not path.exists():
        return False
    with open(path, "a+b") as f:
        if not _taken(f):
            return True
        if fcntl:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        else:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        return False


def hold_the_clock(home) -> bool:
    """This process keeps `home`'s clock among the processes that do not serve it (`runtime.Clocks`), until it ends or
    lets it go (`let_the_clock_go`); False where another keeps it."""
    return _held(Path(home) / "clock.lock")


def let_the_clock_go(home) -> None:
    """`home`'s clock let go, where this process kept it (`hold_the_clock`)."""
    _let_go(Path(home) / "clock.lock")


def _lock(f) -> None:
    """Back once this holds `f`'s lock, across processes and across two opens in one."""
    if fcntl:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        return
    while True:
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            return
        except OSError:
            time.sleep(0.02)


@contextlib.contextmanager
def one_at_a_time(path: Path):
    """No other process or thread holds `path` while this runs: two writers on Windows tore rows and lost them (critic, ran)."""
    with open(path, "a+b") as f:
        _lock(f)
        yield


def said_of(entries: list) -> dict:
    """`entries` (`<type> <path>`) as one bounded line: the quietest directories named first, so what a session stamps over
    and over in one place displaces nothing elsewhere (critic, ran: 3000 files a second hid every other write), and where
    not all could be named, how many under each of the busiest."""
    by_dir = collections.defaultdict(list)
    for e in entries:
        by_dir[e.rpartition("/")[0]].append(e)
    named = [e[:NAME_CUT] for _, group in sorted(by_dir.items(), key=lambda kv: len(kv[1])) for e in group][:NAMES]
    busiest = sorted(by_dir.items(), key=lambda kv: -len(kv[1]))[:COUNTED]
    return {"changed": named, "changed_n": len(entries),
            **({"under": {d[:NAME_CUT]: len(g) for d, g in busiest}} if len(named) < len(entries) else {})}
