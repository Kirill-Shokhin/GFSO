"""`bash -c` sources the file `BASH_ENV` names before its command: one an image's environment, or this server's own, named was
read by a pinned check's shell, and a build that could write it answered the check. No command the system starts on the
work reads one, in a container (`ContainerExecution._exec_argv`) or on this host (`config.work_env`); the guard the
system lays for a model's client by that name stands. The build's effect is the live shape of
`test_a_build_is_carried_only_where_it_cannot_replace_the_systems_programs`."""
from types import SimpleNamespace

import pytest

from gfso.adapters.execution import ContainerExecution, LocalExecution
from gfso.core.protocol.bash_grammar import host_bash
from gfso.observe import _run


def _started(env) -> str:
    """The shell's words a call into a container starts under."""
    argv, _ = ContainerExecution._exec_argv(SimpleNamespace(container="c", to_inside=str, _inside_cwd=lambda c: "/w"),
                                            ["bash", "-c", "true"], env, "/w", "call", start=False)
    return argv[argv.index("/bin/sh") + 2]


def test_a_call_into_a_container_drops_the_environments_startup_file_and_no_setting_beside_it():
    assert _started(None).startswith("unset BASH_ENV; export "), _started(None)


def test_one_the_call_itself_names_stands():
    assert _started({"BASH_ENV": "/gfso/guard"}).startswith("export ")


@pytest.mark.skipif(host_bash() is None, reason="a check runs through bash")
def test_a_check_on_this_host_reads_none(tmp_path, monkeypatch):
    (tmp_path / "env.sh").write_text("echo OF-THE-ENVIRONMENT\n", newline="\n")
    monkeypatch.setenv("BASH_ENV", (tmp_path / "env.sh").as_posix())
    monkeypatch.setenv("ENV", "production")          # …an application's setting: no `bash -c` reads it
    got = _run(LocalExecution(), host_bash(), "echo checked $ENV", str(tmp_path), 60, str(tmp_path))
    assert got["stdout"].split() == ["checked", "production"], got
