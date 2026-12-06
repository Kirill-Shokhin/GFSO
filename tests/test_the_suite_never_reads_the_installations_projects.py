"""A module that reads a path as it is imported reads it at collection, ahead of every fixture: the server module's own
registry took the checkout's `data/` — the live server's projects — and `past.OPEN` handed them to a test reading the
past (tests/conftest.py says where the suite's home is laid). Imported here at the top, as collection imports it.
CONTROL: the home set in the session fixture, as it was — the registry's directory is the checkout's `data/`.
What `past.OPEN` hands is asked of the CHECKOUT's `data/` alone, not «everything under the suite's home»: a test before
this one in its worker opens projects in its own `tmp_path` (`.tmp/<pid>/<n>/t0/Alpha.db`, measured 2026-11-28 at -n 16),
which is no project of this machine."""
from pathlib import Path

import gfso.api.server as S
import gfso.past as P
from gfso import config
import tests.conftest as C

_LIVE = (Path(__file__).resolve().parents[1] / "data").resolve()


def test_the_server_modules_registry_reads_the_suites_home():
    home = Path(config.home()).resolve()
    reg = S.app.state.registry                     # the server module's own, built as it is imported
    assert Path(reg._dir).resolve().is_relative_to(home), reg._dir
    assert not any(Path(x).resolve().is_relative_to(_LIVE) for x in P.OPEN() if isinstance(x, str)), list(P.OPEN())


def test_a_home_its_own_run_removes_under_the_sweep_is_passed_by(tmp_path):
    """A suite's start sweeps the homes of runs cut short; a home its own run's exit removes under that read is gone,
    not cut. Its age read there erred the session at its first test (`conftest._cut_short`)."""
    assert C._cut_short(tmp_path / (C.HOME + "gone")) is False
