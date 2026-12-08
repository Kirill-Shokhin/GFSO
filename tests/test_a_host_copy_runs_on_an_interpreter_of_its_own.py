"""A copy validated on this host runs on an interpreter of its own (docs/notes/HOST_VALIDATOR_INTERPRETER.md): a validation's
`pip install -e .` from a temp copy went into the person's environment and took his installed package out of it
(2026-11-28). Every command on a host copy the system lent starts with the copy's venv first (`config.work_env`), so an
install by the ordinary names lands there and the person's interpreter stays as it was.

CONTROL: make `config.copy_interpreter` return None → the install test goes red (the build's install is refused by the
variable, or, without it, lands in the base); drop `PYTHONNOUSERSITE` from `apart_env` → the user-site test.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from gfso.adapters.execution import LocalExecution
from gfso.adapters.hostpython import PIP_NAMES, lend_interpreter
from gfso.adapters.leftovers import _copies
from gfso import config
from gfso.config import COPY_PYTHON, copy_interpreter, work_env

PKG = "gfsotinyapart"

pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="the system runs a copy's commands through sh")


def _copy(tmp_path) -> Path:
    at = tmp_path / "round" / "delivery"
    (at / "src" / PKG).mkdir(parents=True)
    (at / "src" / PKG / "__init__.py").write_text("WHERE = 'copy'\n")
    (at / "pyproject.toml").write_text(
        f'[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n'
        f'[project]\nname = "{PKG}"\nversion = "0.1"\n[tool.setuptools.packages.find]\nwhere = ["src"]\n')
    return at


def _sh(cmd: str, at: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", "-c", cmd], cwd=str(at), env=work_env(str(at)), capture_output=True, text=True,
                          timeout=240)


def _base_has(name: str) -> bool:
    r = subprocess.run([sys.executable, "-m", "pip", "show", name], capture_output=True, text=True, timeout=120)
    return r.returncode == 0


def test_an_install_from_a_host_copy_lands_in_its_own_interpreter_and_not_the_persons(tmp_path):
    at = _copy(tmp_path)
    venv = lend_interpreter(str(at), LocalExecution())
    assert venv and copy_interpreter(str(at / "src")) == venv
    r = _sh("pip install --no-deps --no-build-isolation -q -e .", at)
    assert r.returncode == 0, r.stdout + r.stderr
    r = _sh(f'python -c "import sys, {PKG}; print(sys.prefix); print({PKG}.WHERE)"', at)
    assert r.returncode == 0 and Path(r.stdout.split()[0]).resolve() == Path(venv).resolve(), r.stdout + r.stderr
    assert not _base_has(PKG), "the copy's install reached the person's interpreter"


@pytest.mark.parametrize("name", PIP_NAMES)
def test_every_name_pip_is_called_by_is_the_copys(tmp_path, name):
    at = _copy(tmp_path)
    venv = lend_interpreter(str(at), LocalExecution())
    r = _sh(f"command -v {name}; {name} --version", at)
    assert r.returncode == 0, r.stdout + r.stderr
    where = r.stdout.splitlines()[0].lower().replace("\\", "/")
    assert "delivery.python" in where, f"{name} resolves to {where}, not the copy's shim"


def test_the_user_site_is_closed_to_a_copys_install(tmp_path):
    at = _copy(tmp_path)
    lend_interpreter(str(at), LocalExecution())
    r = _sh("python -m pip install --user --no-deps --no-build-isolation --dry-run -q .", at)
    assert r.returncode != 0, "a --user install from the copy reaches the person's user site"


def test_a_copys_interpreter_is_reclaimed_with_the_copy(tmp_path):
    at = _copy(tmp_path)
    lend_interpreter(str(at), LocalExecution())
    assert Path(f"{at}{COPY_PYTHON}") in _copies(at.parent)


def test_with_no_interpreter_lent_a_models_commands_stay_held(tmp_path, monkeypatch):
    # …none lent here, whatever copy this suite itself runs in (a validator's pinned run of it lies under one)
    monkeypatch.setattr(config, "copy_interpreter", lambda cwd: None)
    env = work_env(str(tmp_path), host=True)
    assert env.get("PIP_REQUIRE_VIRTUALENV") == "1" and "VIRTUAL_ENV" not in env
    assert "PIP_REQUIRE_VIRTUALENV" not in work_env(str(tmp_path))
