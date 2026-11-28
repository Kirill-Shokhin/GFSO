"""What a process of the system lent itself in this host's temp is reclaimed once that process is gone.

`ExecutionPort.scratch` lends a directory and removes it in a `finally`; a process killed inside it — a server stopped
mid-check, a hard kill, a reboot — runs no `finally`, and on this host the directory stayed: one check's copy of a
delivery, 8.2 GB, 30.9k files, from a server restarted mid-check (2026-11-27), with forty never-removed directories of
the inputs an executor is laid, from 1–4 November. No start reclaimed them, and a sweep of every `gfso-*` there would
take a directory a live run still holds — this server's, another server's, a test suite's beside it.

So every directory this host lends (`HostFiles.mkdtemp`, the one door — the base's import and the accepted bundle's
landing lent theirs by `tempfile` past it, unmarked, until a critic found them) names its lender beside it (`OWNER`: the
pid, in the core, which has no process table). Swept: this host's temp, and each judge's scratch in the rounds for a
contact's round (`CONTACT_ROUND`) — out of the rounds' own pruning, it stood until its project closed when its reader
was killed; a validation's round there is the pruning's, kept as the evidence a finding names. `reclaim` removes one whose lender is gone and keeps one whose lender lives,
whatever that process is: the lender lives where a process of that pid exists and started no later than the mark was
written (within `SLACK_S`) — a pid taken over since started after the mark, so its directory is reclaimed. It removes by
the system's own removal (`remove`: a copied git's read-only files included; plain `rmtree` left them, and the 8.2 GB
copy would never have gone whole — critic, measured). It takes only what carries a mark: a directory with none, lent
before marks or by anything else under a `gfso-` name, is not its to judge.

The cases, each in tests/test_a_killed_runs_scratch_is_reclaimed.py: killed mid-check → reclaimed at the next start ·
held by this process → kept · held by another live process (a second server, a suite) → kept · its pid taken by a
process started later → reclaimed · host slept with the lender alive → kept · a copy holding read-only files, its lender
gone → reclaimed whole · unmarked, of any age → kept · a mark that does not read (written this instant): young → kept,
past `UNREAD_S` → reclaimed · a mark whose directory is gone → the mark removed · what was laid beside a reclaimed
directory (`LAID`) → removed with it · a contact's round left by a killed reader → reclaimed, a validation's round → kept.
Not covered: a wall clock stepped back past the lender's age at its marking reads a live lender as gone; directories
lent before marks (this host's temp held 271 MB of them on 2026-11-28) stay, removed once by hand.
"""
from __future__ import annotations

import contextlib
import os
import time
from pathlib import Path

import psutil

from gfso.core.types import CONTACT_ROUND, LAID, OWNER
from gfso.config import COPY_PYTHON

#: what this host lends itself in its temp: `ExecutionPort.scratch` and every `mkdtemp` caller name theirs so
LENT = "gfso-"
#: how old a lent directory whose mark does not read must be to be taken for an orphan: past any bound set on a run
UNREAD_S = 24 * 3600
#: how far a lender's start may read past its mark's writing: Linux reads a start off a boot time that moves (NTP,
#: suspend), and a live lender must never read as gone
SLACK_S = 2.0


def lender_lives(pid: int, marked_at: float) -> bool:
    """Is the process that wrote a mark at `marked_at` naming `pid` still running?"""
    try:
        return psutil.Process(pid).create_time() <= marked_at + SLACK_S
    except psutil.Error:
        return False


def _lender(path: Path):
    """(pid, when the mark was written) of `path`'s mark; None where it has none, () where it does not read."""
    m = Path(str(path) + OWNER)
    try:
        return int(m.read_text(encoding="ascii").strip()), m.stat().st_mtime
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return ()


def reclaim(root: str, remove, now: float | None = None, lent: str = LENT, keep: bool = False) -> list[str]:
    """Every directory lent under `root` (named `lent…`) whose lender is gone, removed by `remove` with its mark and
    what the system laid beside it (`LAID`, as `scratch` removes the pair: a standing finding's files laid beside an
    issuer's inputs outlived them, critic); a mark left with no directory removed. `keep`: a validation's round, kept
    for the rounds' own rotation as the evidence a finding names — only the copies of the delivery its killed run
    left in it and beside it (`COPY`) are removed, then its mark. Returns what it removed. Each removal on its own: one
    that fails is tried again at the next."""
    now, gone = time.time() if now is None else now, []
    try:
        entries = list(Path(root).iterdir())
    except OSError:
        return gone                     # …no temp to read: nothing of it reclaimed this time, nothing lost
    for p in entries:
        if not p.name.startswith(lent) or p.name.endswith(LAID) or (keep and p.name.startswith(CONTACT_ROUND)):
            continue                     # …a contact's round is reclaimed whole, never as a validation's (critic 3)
        if p.name.endswith(OWNER):
            if not Path(str(p)[:-len(OWNER)]).exists():
                with _quietly():
                    os.remove(p)
            continue
        if not p.is_dir() or p.is_symlink() or (lender := _lender(p)) is None:
            continue                     # …unmarked: not what this host lent itself
        try:
            young = now - p.stat().st_mtime < UNREAD_S
        except OSError:
            continue                     # …gone while read
        # …a mark that does not read (half written by its lender this instant) is no lender's death until past the bound
        if (lender_lives(*lender) if lender else young):
            continue
        for d in (_copies(p) + _copies(Path(str(p) + LAID)) if keep else (Path(str(p) + LAID), p)):
            with _quietly():
                remove(str(d))
        if not (_copies(p) + _copies(Path(str(p) + LAID)) if keep else p.exists()):
            with _quietly():
                os.remove(str(p) + OWNER)
            gone.append(str(p))
    return gone


#: what a validation's round holds of the delivery: its copy (`<round>/delivery`, `<round>/batch<N>/delivery`,
#: `<round>/contact…/delivery`), removed by `snapshot`'s `finally` a killed run never runs
COPY = "delivery"


def _copies(rnd: Path) -> list:
    """The copies of the delivery in a round: its own and one level below it."""
    tops = (rnd, *(x for x in (rnd.iterdir() if rnd.is_dir() else ()) if x.is_dir()))
    # …and each copy's own interpreter beside it (`hostpython.lend_interpreter`), what its installs put there with it
    return [d for x in tops for d in (x / COPY, x / f"{COPY}{COPY_PYTHON}") if d.is_dir() and not d.is_symlink()]


def _quietly():
    """One removal's failure kept to itself: the next start tries it again."""
    return contextlib.suppress(OSError)
