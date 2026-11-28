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
from gfso.adapters import execution as E, leftovers as L
from gfso.adapters.execution import LocalExecution
from gfso.core.types import CONTACT_ROUND, HOST, LAID, OWNER, ROUNDS, SCRATCH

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
    # …the interpreter itself: a venv's python.exe on Windows is a launcher, and killing it leaves the lender running
    lender = subprocess.Popen([getattr(sys, "_base_executable", sys.executable), "-c", LEND, str(said), str(Path(__file__).parents[1]), str(tmp_path)])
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


def test_what_was_laid_beside_a_lent_directory_goes_with_it(tmp_path):
    """`scratch` removes the pair (`LAID`); a standing finding's files laid beside an issuer's inputs outlived a killed
    lender's directory (critic over 688f909d, measured)."""
    gone = _lent(tmp_path, "gfso-issuer-inputs-dead", _gone_pid())
    (laid := Path(str(gone) + LAID)).mkdir()
    (laid / "finding.txt").write_text("x")
    live = _lent(tmp_path, "gfso-issuer-inputs-live", os.getpid())
    (live_laid := Path(str(live) + LAID)).mkdir()
    L.reclaim(str(tmp_path), REMOVE)
    assert not gone.exists() and not laid.exists(), "the laid sibling of a reclaimed directory stayed"
    assert live.is_dir() and live_laid.is_dir(), "a live lender's laid files were taken"


def test_a_killed_contact_round_is_reclaimed_and_a_killed_validation_round_loses_its_copies_alone(tmp_path, monkeypatch):
    """A contact's round in a judge's scratch is out of the rounds' pruning (it removes itself): killed mid-reading it
    stood until its project closed (critic). A validation round is the pruning's, kept as evidence a finding names; the
    copies of the delivery its killed run left in it went nowhere either (second critic)."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path / "data"))
    (scratch := tmp_path / "data" / ROUNDS / "0a1b2c3d" / (SCRATCH + "deadbeef")).mkdir(parents=True)
    dead = _lent(scratch, CONTACT_ROUND + "dead", _gone_pid())
    live = _lent(scratch, CONTACT_ROUND + "live", os.getpid())
    vround = _lent(scratch, "root_1795800000", _gone_pid())
    for at in (vround / "delivery", vround / "batch1" / "delivery", vround / "contact_again" / "delivery",
               Path(str(vround) + LAID) / "batch1" / "delivery"):
        at.mkdir(parents=True)
        (at / "copied.py").write_text("x")
    (vround / "batch1" / "report.json").write_text("{}")
    held = _lent(scratch, "root_1795800001", os.getpid())
    (held / "delivery").mkdir()
    (temp := tmp_path / "temp").mkdir()
    orphan = _lent(temp, "gfso-check-dead", _gone_pid())

    class Host:
        remove_tree = staticmethod(REMOVE)
        files = HOST

        @staticmethod
        def temp_root():
            return str(temp)

    E._reclaim_all(Host)
    assert not dead.exists() and not orphan.exists(), "a killed lender's round or temp copy stayed"
    assert live.is_dir() and vround.is_dir(), "a live round or a validation round (the pruning's) was taken"
    assert not list(vround.rglob("delivery")) and not list(Path(str(vround) + LAID).rglob("delivery")),         "a killed validation's copies of the delivery stayed in its round"
    assert (vround / "batch1" / "report.json").exists() and not Path(str(vround) + OWNER).exists()
    assert (held / "delivery").is_dir(), "a live validation's copy was taken"


def test_a_contact_round_whose_removal_failed_keeps_its_mark_for_the_next_start(tmp_path, monkeypatch):
    """The validation rounds' pass took a contact's round too and dropped its mark whatever the removal did: one that
    failed once (a file held on Windows) was left unmarked for good (critic 3, measured)."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path / "data"))
    (scratch := tmp_path / "data" / ROUNDS / "0a1b2c3d" / (SCRATCH + "deadbeef")).mkdir(parents=True)
    dead = _lent(scratch, CONTACT_ROUND + "dead", _gone_pid())
    (temp := tmp_path / "temp").mkdir()

    class Failing:
        files = HOST

        @staticmethod
        def remove_tree(p):
            raise PermissionError(p)

        @staticmethod
        def temp_root():
            return str(temp)

    E._reclaim_all(Failing)
    assert dead.is_dir() and Path(str(dead) + OWNER).exists(), "a failed removal lost the round's mark"

    class Host:
        files = HOST
        remove_tree = staticmethod(REMOVE)

        @staticmethod
        def temp_root():
            return str(temp)

    E._reclaim_all(Host)
    assert not dead.exists(), "the next start did not take the round"


def test_the_system_lends_a_temp_directory_only_through_the_marking_door():
    """Every directory the system lends itself on this host carries its lender's mark (`HostFiles.mkdtemp`): the base's
    import and the accepted bundle's landing lent theirs by `tempfile`, unmarked, and a kill mid-import left them for
    good (critic over 688f909d). The examples' demo directory is the person's, not the system's."""
    root = Path(cli.__file__).parent
    found = [f"{p.relative_to(root)}:{n}" for p in root.rglob("*.py") if "examples" not in p.parts
             for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
             if "TemporaryDirectory(" in line or "tempfile.mkdtemp(" in line]
    assert not found, f"a temp directory lent past the marking door: {found}"


def test_a_server_reclaims_at_its_start():
    assert "reclaim_lent()" in inspect.getsource(cli._serve)
