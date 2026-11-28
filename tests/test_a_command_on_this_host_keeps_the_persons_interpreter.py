"""A model's command run on this host does not install into the person's interpreter by default; the system's own runs
and a container's commands are not held.

Measured 2026-11-28 (rh1, rh3): a contact reader on haiku-5-5, its copy «NOT built: build … yourself», ran
`pip install -e .[dev]` from that copy into the person's conda environment, and this installation's `gfso` was gone from
it — twice in two runs. `config.KEEP_THE_INTERPRETER` is in what a model's commands start with on this host (the model
doors pass `host=on_host(...)` to `work_env`): pip refuses an install outside a virtual environment, one made in the
run's own copy still installs. The system's own pinned checks and builds are not held: a check or a build whose command
installs FAILed a correct delivery on it (critics 2 and 3).

CONTROL: drop `KEEP_THE_INTERPRETER` from `work_env` → the refusal test installs (dry run) and fails; default `host` to
True → the system's-own test fails; drop `host=on_host(...)` from either model door → its wiring test fails.
"""
import inspect
import subprocess
import sys

import pytest

from gfso import config
from gfso.adapters import snapshots
from gfso.adapters.execution import LocalExecution, on_host
from gfso.adapters.llm import headless, toolloop
from gfso.config import KEEP_THE_INTERPRETER, subprocess_env, work_env
from gfso.observe import _run


@pytest.fixture(autouse=True)
def _no_copy_lent_here(monkeypatch):
    """These are the cases with no interpreter of its own lent (`config.copy_interpreter`): run as a judge's pinned check
    of this repository, a test's temp lies under that judge's copy, and the copy's own venv was found from it (aps-2)."""
    monkeypatch.setattr(config, "copy_interpreter", lambda cwd: None)


@pytest.mark.skipif(sys.prefix != sys.base_prefix, reason="this interpreter is itself a virtual environment")
def test_pip_run_by_a_model_on_this_host_refuses_an_install_into_the_interpreter(tmp_path):
    got = LocalExecution().command(f'"{sys.executable}" -m pip install --dry-run --no-index --no-deps six',
                                   cwd=str(tmp_path), timeout=120, env=work_env(str(tmp_path), host=True))
    said = (got.stdout or "") + (got.stderr or "")
    assert got.returncode != 0 and "virtualenv" in said, said


def test_the_systems_own_runs_and_a_container_are_not_held(tmp_path):
    for env in (work_env(str(tmp_path)), work_env(str(tmp_path), ":", host=False), subprocess_env(cwd=str(tmp_path))):
        assert not set(KEEP_THE_INTERPRETER) & set(env)
    assert on_host(LocalExecution())


def test_both_model_doors_say_where_their_commands_run():
    assert "host=on_host(self._exec)" in inspect.getsource(headless)
    assert "on_host(self.exec)" in inspect.getsource(toolloop)


def test_the_systems_own_build_is_not_held(tmp_path):
    """The build DELIVER declared is the system's own act on a copy: the executor's prompts name `pip install -e .`
    as one, and held, a correct delivery FAILed on it (critic 2). SECURITY.md says what that leaves."""
    seen = {}

    class Ex:
        def session(self, at):
            return self

        def shell(self):
            return "sh"

        def run(self, argv, cwd, timeout, env):
            seen.update(env)
            return subprocess.CompletedProcess(argv, 0, "", "")

        class files:
            @staticmethod
            def exists(p):
                return False
    snapshots._build(tmp_path, "pip install -e .", Ex())
    assert "PIP_REQUIRE_VIRTUALENV" not in seen, "the system's own build was held off the interpreter"


@pytest.mark.skipif(sys.prefix != sys.base_prefix, reason="this interpreter is itself a virtual environment")
def test_a_models_probe_the_system_runs_on_this_host_is_held_as_its_other_commands_are(tmp_path):
    """A validator's probe outside the criteria is a model's command the system runs for it (`_observe_outside`): it
    decides no verdict, so held it costs a correct delivery nothing; a pinned check stays the system's own."""
    ex, py = LocalExecution(), sys.executable.replace("\\", "/")
    cmd = f'"{py}" -m pip install --dry-run --no-index --no-deps six; echo "pip exit=$?"'
    held = _run(ex, ex.shell(), cmd, str(tmp_path), 120, str(tmp_path), models=True)
    own = _run(ex, ex.shell(), cmd, str(tmp_path), 120, str(tmp_path))
    assert "virtualenv" in (held.get("out") or "") and "pip exit=0" not in (held.get("out") or ""), held
    assert "virtualenv" not in (own.get("out") or ""), own
