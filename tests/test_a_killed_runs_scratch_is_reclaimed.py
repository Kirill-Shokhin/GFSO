"""A directory this host lends the system is reclaimed once its lender is gone, and never while it lives.

Measured 2026-11-28: one check's copy of a delivery, 8.2 GB, outlived a server restarted mid-check — `scratch` removes
its directory in a `finally` a killed process never runs. Each case of the lender's life, with its outcome (`leftovers`).

CONTROL: drop the mark from `HostFiles.mkdtemp` → the killed-lender case keeps its directory (unmarked, not the
sweep's); let `reclaim` skip `lender_lives` → the live-lender cases lose their directories; hand `reclaim` plain
`shutil.rmtree` → the read-only copy stays (critic, measured on the real leftover: 3,404 read-only files of a git).
"""
import inspect
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import psutil

from gfso import cli
from gfso.adapters import leftovers as L
from gfso.adapters.execution import LocalExecution
from gfso.core.types import HOST, OWNER

LEND = ("import sys, time\n"
        "sys.path.insert(0, sys.argv[2])\n"
        "from gfso.adapters.execution import LocalExecution\n"
        "with LocalExecution().scratch('gfso-check-', dir=sys.argv[3]) as d:\n"
        "    open(sys.argv[1], 'w').write(d)\n"
        "    time.sleep(120)\n")
REMOVE = LocalExecution().remove_tree


def _lent(root: Path, name: str, pid=None, marked_at: float | None = None, age_s: float = 0) -> Path:
    """A lent directory under `root` with a file in it, its lender `pid` (or text) marked beside it at `marked_at`."""
    (d := root / name).mkdir()
    (d / "f").write_text("x")
    if pid is not None:
        (m := Path(str(d) + OWNER)).write_text(str(pid))
        if marked_at is not None:
            os.utime(m, (marked_at, marked_at))
    if age_s:
        t = time.time() - age_s
        os.utime(d, (t, t))
    return d


def _gone_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    p.kill()
    p.wait()
    return p.pid


def test_a_lender_killed_inside_its_scratch_leaves_it_to_the_next_reclaim(tmp_path):
    said = tmp_path / "said.txt"
    lender = subprocess.Popen([sys.executable, "-c", LEND, str(said), str(Path(__file__).parents[1]), str(tmp_path)])
    try:
        for _ in range(300):
            if said.exists() and said.read_text():
                break
            time.sleep(0.05)
        d = said.read_text()
        assert Path(d).is_dir() and Path(d + OWNER).exists(), "the lent directory carries no lender mark"
        kept = d not in L.reclaim(str(tmp_path), REMOVE)
        assert kept and Path(d).is_dir(), "a live lender's directory was reclaimed"
    finally:
        lender.kill()
        lender.wait()
    assert Path(d).is_dir(), "the kill itself removed it: this case measures nothing"
    assert d in L.reclaim(str(tmp_path), REMOVE)
    assert not Path(d).exists() and not Path(d + OWNER).exists()


def test_each_case_of_the_lenders_life(tmp_path):
    me, started = os.getpid(), psutil.Process().create_time()
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        cases = {
            "held by this process": (_lent(tmp_path, "gfso-check-mine", me), True),
            "held by another live process (a second server, a suite)": (_lent(tmp_path, "gfso-check-theirs", other.pid),
                                                                         True),
            "host slept, its lender alive (an old directory)": (_lent(tmp_path, "gfso-check-slept", me,
                                                                       age_s=3 * L.UNREAD_S), True),
            "its start read a second past the mark (Linux boot time moved)": (_lent(tmp_path, "gfso-check-drift", me,
                                                                                    started - 1.0), True),
            "its lender gone": (_lent(tmp_path, "gfso-check-killed", _gone_pid()), False),
            "its pid taken by a process started after the mark": (_lent(tmp_path, "gfso-check-reused", me,
                                                                        started - 3600), False),
            "unmarked and young": (_lent(tmp_path, "gfso-check-young"), True),
            "unmarked and old (lent before marks, or by anyone else)": (_lent(tmp_path, "gfso-media-old",
                                                                               age_s=L.UNREAD_S + 60), True),
            "a mark that does not read (being written), young": (_lent(tmp_path, "gfso-check-half", "[12"), True),
            "a mark that does not read, past the bound": (_lent(tmp_path, "gfso-check-half-old", "[12",
                                                                age_s=L.UNREAD_S + 60), False),
            "not the system's (no gfso- name), its lender gone": (_lent(tmp_path, "pytest-of-x", _gone_pid()), True),
        }
        ro = _lent(tmp_path, "gfso-check-git-copy", _gone_pid())
        (pack := ro / ".git" / "objects" / "pack").mkdir(parents=True)
        (pack / "p.pack").write_text("x")
        os.chmod(pack / "p.pack", stat.S_IREAD)
        cases["a copied git's read-only files, its lender gone"] = (ro, False)
        Path(str(tmp_path / "gfso-check-nodir") + OWNER).write_text(str(me))
        L.reclaim(str(tmp_path), REMOVE)
        for why, (d, kept) in cases.items():
            assert d.is_dir() == kept, f"{why}: {'removed' if kept else 'kept'}"
        assert not Path(str(tmp_path / "gfso-check-nodir") + OWNER).exists(), "a mark with no directory stayed"
    finally:
        other.kill()
        other.wait()


def test_plain_rmtree_leaves_a_read_only_copy_the_systems_removal_takes(tmp_path):
    """The control the critic measured: the removal handed in decides whether a copied git goes whole."""
    ro = _lent(tmp_path, "gfso-check-git", _gone_pid())
    (ro / "o").write_text("x")
    os.chmod(ro / "o", stat.S_IREAD)
    L.reclaim(str(tmp_path), lambda d: shutil.rmtree(d, ignore_errors=True))
    assert ro.exists() == (os.name == "nt"), "plain rmtree's reach on this platform changed: re-read the control"
    L.reclaim(str(tmp_path), REMOVE)
    assert not ro.exists()


def test_the_one_door_marks_and_the_removal_unmarks(tmp_path):
    d = HOST.mkdtemp("gfso-check-", str(tmp_path))
    assert Path(d + OWNER).read_text() == str(os.getpid())
    REMOVE(d)
    assert not Path(d).exists() and not Path(d + OWNER).exists()
    with LocalExecution().scratch("gfso-check-", dir=str(tmp_path)) as s:
        assert Path(s + OWNER).exists()
    assert not Path(s).exists() and not Path(s + OWNER).exists()


def test_a_server_reclaims_at_its_start():
    assert "reclaim_lent()" in inspect.getsource(cli._serve)
