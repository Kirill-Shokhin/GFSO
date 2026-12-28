"""What bash itself says of a command's TEXT before running any of it (`bash -n`): its words refusing it, or nothing.

Why bash and not a reading of the string: a static imitation of bash's grammar refused valid commands for five
sessions (`observe`); bash's own parse refuses only a text no run of it accepts, so a check refused on it is one no
delivery can pass — and no truthful command is refused. Nothing of the text runs: no expansion, no program, no file it
names. The one reader of a command's grammar for the admission's ladder (`procedure.admission_defects`), the go over
the base (`observe.cannot_run`) and the system's run of a pin at validation (`accounting.the_systems_run`).
"""
from __future__ import annotations

import functools
import re
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Optional

from gfso.config import SHELL_STARTUP, host_env

#: bash's own refusal of a command's text — before any of it runs, whatever the work built
SYNTAX = re.compile(r"^bash: -c: line \d+: (?:syntax error|unexpected EOF)", re.M)
#: …said in all bash's lines about the text: the error, and the line it was in
SAID = re.compile(r"^bash: -c: line \d+: .*$", re.M)
#: how a bash names itself on its lines: this host's by its path, a container's as `bash`
ITSELF = re.compile(r"^[^\n]*?bash(?:\.exe)?: -c: ", re.M)


#: how a program runs on this host, called as `subprocess.run` is — a child's start is the host's, past this core's reach,
#: so set by the adapter every child goes through (`adapters.execution`, to `children.run`), as `Engine.serves_of` is by
#: its module; unset (the core embedded alone), no text is read: undecided, as where no bash is
run_here: Optional[Callable] = None


def host_bash() -> Optional[str]:
    """This host's bash: on Windows Git's own (the one Claude Code runs), never WSL's `bash.exe`, where a `C:/…` path
    does not resolve; None where there is none."""
    if (git := shutil.which("git")) and (b := Path(git).resolve().parents[1] / "bin" / "bash.exe").is_file():
        return str(b)
    return shutil.which("bash")


def said(stderr: str) -> str:
    """bash's lines about a text it refused, as a bash in a container says them."""
    return " ".join(SAID.findall(ITSELF.sub("bash: -c: ", stderr or "")))[:400]


def bash_refuses(command: str) -> Optional[str]:
    """bash's own words refusing `command`'s text, read on this host with nothing of it run — or None: it parses, or no
    bash is here to read it (undecided, never refused). extglob on, as the system's runs read it; no startup file: an
    inherited BASH_ENV is the one script a non-interactive bash would source."""
    return _refused(run_here, command) if run_here else None


@functools.lru_cache(maxsize=4096)
def _refused(run: Callable, command: str) -> Optional[str]:
    """`bash_refuses`, kept per `run`: an answer nobody was there to give is never kept for the one who comes."""
    if not (bash := host_bash()):
        return None
    try:
        r = run([bash, "--norc", "--noprofile", "-O", "extglob", "-n", "-c", command], stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", timeout=10,
                env={k: v for k, v in host_env().items() if k not in SHELL_STARTUP})
    except (OSError, subprocess.TimeoutExpired):
        return None
    err = ITSELF.sub("bash: -c: ", r.stderr or "")
    return said(err) if r.returncode == 2 and SYNTAX.search(err) else None
