"""A copy judged on THIS host runs on an interpreter of its own (docs/notes/HOST_JUDGE_INTERPRETER.md).

Why a module of its own: one act — make a copy's virtual environment beside it — read by every place the system lends a
host copy a command runs in (a validation's checkout, a pinned check's copy, a derivation's scratch), and found again by
the one door every such command's environment is composed at (`config.work_env`). A model child's `pip install -e .`
from a temp copy went into the person's interpreter and took his installed package out (2026-11-28); the measure is the
environment a command starts with, never a reading of what it says.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from gfso.config import COPY_PYTHON, env_without_secrets

log = logging.getLogger(__name__)

#: the names a command reaches pip by, each a shim onto the copy's interpreter: left to PATH, `pip3` resolved to the
#: base's own exe, and a correct `pip3 install -e .` was refused (critic, measured)
PIP_NAMES = ("pip", "pip3", f"pip3.{sys.version_info.minor}")
VENV_S = 60


def _base_python(env: dict) -> str:
    """The interpreter the copy's commands would reach as `python` by PATH — the person's — not this process's: under a
    pipx install the server's own venv is not what a command finds, and a venv made from a venv takes the base under it,
    the person's packages gone from the copy's commands (critic, measured)."""
    return shutil.which("python", path=env.get("PATH")) or shutil.which("python3", path=env.get("PATH")) or sys.executable


def lend_interpreter(at: str, execution) -> Optional[str]:
    """Make the copy `at`'s own interpreter beside it, `<at>.python` — `venv --system-site-packages --without-pip`,
    0.05 s measured: the person's packages stay importable, an install lands in the copy's prefix, `python -m pip`
    imported from the base — with a shim for each name pip is called by. Its path, or None where none could be made
    (the copy then runs held as before: `PIP_REQUIRE_VIRTUALENV` alone, said in SECURITY.md)."""
    venv = Path(f"{at}{COPY_PYTHON}")
    try:
        # …through the place's own execution, as every start of the system's is (`execution_of`)
        r = execution.session(str(Path(at).parent)).run(
            [_base_python(env_without_secrets()), "-m", "venv", "--system-site-packages", "--without-pip", str(venv)],
            cwd=str(Path(at).parent), timeout=VENV_S)
        if r.returncode:
            raise OSError(f"venv exited {r.returncode}: {(r.stderr or r.stdout or '')[-300:]}")
    except (OSError, subprocess.SubprocessError) as e:
        log.warning(f"no interpreter of its own for {at} ({e}): its commands run held, not apart")
        return None
    bin_ = venv / ("Scripts" if os.name == "nt" else "bin")
    py = next((p for p in (bin_ / "python.exe", bin_ / "python") if p.exists()), None)
    if py is None:
        return None
    try:
        for name in PIP_NAMES:
            sh = bin_ / name
            sh.write_text(f'#!/bin/sh\nexec "{py.as_posix()}" -m pip "$@"\n', encoding="utf-8", newline="\n")
            sh.chmod(0o755)
            if os.name == "nt":
                (bin_ / f"{name}.cmd").write_text(f'@"%~dp0{py.name}" -m pip %*\r\n', encoding="utf-8", newline="")
    except OSError as e:                # …a shim unwritten: that name reaches the base's pip, which refuses (the variable)
        log.warning(f"the pip shims of {venv} were not all written ({e})")
    return str(venv)
