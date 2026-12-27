"""A copy of a built delivery holds what the build left outside its tree, on this host (`ExecutionPort.copy_built`): a
build that installed what the pinned checks import was undone by the copy each check starts from — the tree alone —, and
the delivery FAILed on `No module named …` over a build that had succeeded. The delivery is built once; each copy takes
that build's interpreter environment as its own, so an install in one reaches no other.

CONTROL: make `LocalExecution.copy_built` lend an empty interpreter instead of carrying the built one → every test here
but the last goes red; carry it by a link to the built one → the isolation test; leave the paths it holds as they were →
the script's and the editable install's."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from gfso.adapters.execution import LocalExecution
from gfso.adapters.snapshots import copy_of, snapshot
from gfso.config import COPY_PYTHON, work_env
from gfso.core.protocol.bash_grammar import host_bash
from gfso.core.types import Criteria, Probe
from gfso.observe import run_checks

pytestmark = pytest.mark.skipif(host_bash() is None, reason="the system runs a copy's commands through bash")

#: what a build does to a site-packages with no index to reach: a module laid where an install lays it
_INSTALL = "import sysconfig, pathlib; pathlib.Path(sysconfig.get_path('purelib'), '{}.py').write_text('WHO = 1')"
LAY = f'python -c "{_INSTALL.format("gfsocarried")}"'
READ = 'python -c "import gfsocarried; print(gfsocarried.WHO)"'
PKG = "gfsocarriedpkg"
_FILES = {f"src/{PKG}/__init__.py": "import sys\n\n\ndef main():\n    print(sys.prefix)\n    print(__file__)\n",
          "pyproject.toml": f'[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n'
                            f'[project]\nname = "{PKG}"\nversion = "0.1"\n[project.scripts]\ngfsocarriedtool = "{PKG}:main"\n'
                            f'[tool.setuptools.packages.find]\nwhere = ["src"]\n'}


def _git(at, *args) -> str:
    r = subprocess.run(["git", "-C", str(at), "-c", "user.name=t", "-c", "user.email=t@t", *args], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture
def built(tmp_path):
    """`built(build)`: the context of a delivery built by `build`, as a validation builds it."""
    for name, text in _FILES.items():
        (f := tmp_path / "repo" / name).parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    _git(repo := tmp_path / "repo", "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "delivered")
    return lambda build: snapshot(repo, tmp_path / "exact" / "delivery", LocalExecution(),
                                  delivered=(_git(repo, "rev-parse", "HEAD^{tree}"), _git(repo, "rev-parse", "HEAD"), build))


def _pinned(tree, *commands) -> list:
    """What each of `commands`, a pinned check of the delivery built in `tree`, showed."""
    c = Criteria("c", check=tuple(Probe(cmd, cmd, "") for cmd in commands))
    return [row for _, row in run_checks(LocalExecution(), [(i, c, p) for i, p in enumerate(c.check)], "place", tree, 120)]


def _validators(copy, command) -> subprocess.CompletedProcess:
    """`command` as a validator's shell runs it in its copy."""
    return LocalExecution().run([host_bash(), "-c", command], cwd=copy, timeout=60, env=work_env(copy, host=True))


def test_what_the_build_installed_is_there_for_each_check_and_for_the_validator(built, tmp_path):
    count = tmp_path / "builds"
    with built(f"echo built >> '{count.as_posix()}' && {LAY}") as tree:
        rows = _pinned(tree, READ, f"{READ} # again")
        with copy_of(tree, tmp_path / "round" / "delivery", LocalExecution()) as copy:
            validator = _validators(copy, READ)
    assert [r.get("rc") for r in rows] == [0, 0], rows
    assert validator.returncode == 0 and validator.stdout.strip() == "1", validator.stderr
    assert count.read_text().split() == ["built"], "the delivery is built once, whoever reads it"
    assert not Path(f"{tmp_path / 'round' / 'delivery'}{COPY_PYTHON}").exists(), "what was carried goes with its copy"


def test_what_one_check_installs_is_in_no_later_copy(built, tmp_path):
    left = 'python -c "import gfsoleft"'
    with built(LAY) as tree:
        wrote, read, still = _pinned(tree, f'python -c "{_INSTALL.format("gfsoleft")}" && {left}', left, READ)
        with copy_of(tree, tmp_path / "round" / "delivery", LocalExecution()) as copy:
            validator = _validators(copy, left)
    assert wrote["rc"] == 0, wrote
    assert read["rc"] != 0 and "gfsoleft" in read["out"], read
    assert validator.returncode != 0, "a check's install reached the validator's copy"
    assert still["rc"] == 0, still


def test_an_editable_install_and_its_script_are_the_copys_own(built, tmp_path):
    """An installed script names its interpreter and an editable install its sources by the path they were built at: carried
    as written, a check ran the built copy's own files, which every later check is copied from."""
    with built("pip install --no-deps --no-build-isolation -q -e .") as tree:
        (row,) = _pinned(tree, "gfsocarriedtool")
        with copy_of(tree, tmp_path / "round" / "delivery", LocalExecution()) as copy:
            validator = _validators(copy, "gfsocarriedtool")
            prefix, source = map(Path, validator.stdout.splitlines())
            assert prefix.samefile(f"{copy}{COPY_PYTHON}") and source.is_relative_to(copy), validator
    assert row["rc"] == 0 and "exact" not in row["out"], row


def test_a_delivery_that_builds_nothing_is_checked_as_before(built):
    with built("") as tree:
        ran, missing = _pinned(tree, 'python -c "print(1)"', READ)
    assert ran["rc"] == 0 and missing["rc"] != 0, (ran, missing)
