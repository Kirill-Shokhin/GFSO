"""A validated copy's lent interpreter is for a command on THIS host, never a container's (`config.work_env`). Inside a copy
the validator made of this repository, a live test's place lay under the copy's `.tmp`, `copy_interpreter` found the copy's
`delivery.python` above it, and its Windows venv went first on PATH of a command run in a container — `docker exec -e
PATH=…` (`ContainerExecution._exec_argv`), the container then finding no `ls` (exit 127): 10 tests of the `commands` live
group failed only in a validated copy (live-diag, 2026-12-02). The depth here is the validated copy's: the place seven levels
under the copy, as the live test's was.

CONTROL: in `work_env` look the interpreter up whatever `host` says → the container tests go red.
"""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from gfso import config
from gfso.adapters.execution import ContainerExecution
from gfso.adapters.llm.toolloop import Place
from gfso.config import COPY_PYTHON, subprocess_env, work_env


@pytest.fixture
def place(tmp_path) -> tuple[str, str]:
    """(a place under a validated copy at the validator's depth, the copy's lent venv)."""
    copy = tmp_path / "r" / "batch1" / "delivery"
    venv = Path(f"{copy}{COPY_PYTHON}")
    (venv / ("Scripts" if os.name == "nt" else "bin")).mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text("home = x\n")
    at = copy / ".tmp" / "5788" / "t3" / "w" / ".gfso-nodes-ws" / "p" / "a"
    at.mkdir(parents=True)
    assert config.copy_interpreter(str(at)) == str(venv)
    return str(at), str(venv)


class _Container:
    """A container session: its files not this host's, its commands' environments kept."""
    files = tool_files = object()

    def __init__(self):
        self.envs = []

    def session(self, cwd, agent=None):
        return self

    def temp_root(self):
        return os.getcwd()

    def command(self, command, *, cwd, timeout, env=None):
        self.envs.append(env)
        return SimpleNamespace(stdout="", stderr="", returncode=0)


def _clean(env: dict) -> bool:
    return "VIRTUAL_ENV" not in env and env.get("PATH") == os.environ.get("PATH")


def test_a_models_command_in_a_container_gets_no_host_path(place):
    at, _ = place
    ex = _Container()
    Place(ex, at).Bash("ls")
    assert _clean(ex.envs[0]), ex.envs[0].get("PATH")
    # …and so `docker exec` sets no PATH of the host's: the container keeps its own
    argv, _ = ContainerExecution._exec_argv(SimpleNamespace(container="c", to_inside=str, _inside_cwd=lambda c: "/w"),
                                            ["sh"], ex.envs[0], at, "call", start=False)
    assert not any(a.startswith(("PATH=", "VIRTUAL_ENV=")) for a in argv), argv


def test_a_cli_child_in_a_container_gets_no_host_path(place):
    # …as `headless` composes it for a container execution: `sep=path_sep`, `host=on_host`
    assert _clean(subprocess_env(cwd=place[0], sep=":", host=False))


@pytest.mark.parametrize("host", [None, True])
def test_a_command_on_this_host_still_runs_on_the_copys_interpreter(place, host):
    at, venv = place
    env = work_env(at, host=host)
    assert env["VIRTUAL_ENV"] == venv and env["PATH"].split(os.pathsep)[0].startswith(venv)
