"""A client sent by `gfso doctor`'s «run `gfso setup`» and setup's «Do now yourself, without asking» ran setup on its own:
it rewrote the person's user-scope door in Claude Code's settings and pruned 677 MB of Docker's build cache
(inchat_vs_bare_1205 L10), nobody having asked. The machine changes on the person's word alone now: asked by him to
install or set up gfso, the agent runs setup itself (`--by-the-person`) — one command, as the author settled it
(11-13) —; never on a tool's prompt: doctor and setup name what is missing as his to decide, and setup, where no
terminal is, runs only with that flag. The served step says the same, and when doctor is run. Doctor asks one entry of the client, not every server it has (L8: 7–23 s a run), and says where
`in_chat`'s validators run as the code runs them (L9)."""
from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest

from gfso import cli, doctor as D
from gfso.mcp import protocol


def _cli(monkeypatch, argv, tty):
    """`gfso <argv>` with stdin a terminal or not: (its exit, whether setup ran)."""
    ran = []
    monkeypatch.setattr(cli, "setup", lambda **kw: ran.append(kw) or 0)
    monkeypatch.setattr(cli, "_protected", lambda args: None)
    monkeypatch.setattr(sys, "argv", ["gfso", *argv])
    monkeypatch.setattr(cli, "at_a_terminal", lambda: tty)
    with pytest.raises(SystemExit) as out:
        cli.main()
    return out.value.code, bool(ran)


def test_setup_runs_from_a_terminal_or_on_the_persons_flag_and_never_from_an_agents_shell(monkeypatch):
    """CONTROL: drop the gate in `cli.main` and the shell's setup runs — the red of this test."""
    code, ran = _cli(monkeypatch, ["setup"], tty=False)
    assert not ran and "person" in str(code) and D.BY_THE_PERSON in str(code), code
    assert _cli(monkeypatch, ["setup"], tty=True) == (0, True)
    assert _cli(monkeypatch, ["setup", D.BY_THE_PERSON], tty=False) == (0, True)


def test_the_null_device_is_no_terminal(monkeypatch):
    """Windows' `isatty` is true of NUL: an agent's shell with its input closed read as a person at a console."""
    with open(os.devnull) as null:
        monkeypatch.setattr(sys, "stdin", null)
        assert cli.at_a_terminal() is False


def test_a_throwaway_setup_hands_its_installed_one_the_persons_word():
    calls = []
    D.stay("pipx", False, lambda argv, **kw: calls.append(argv) or type("R", (), {"returncode": 0, "stdout": "/b\n"}))
    assert calls[-1][1:] == ["setup", D.BY_THE_PERSON], calls[-1]


def _report(monkeypatch, capsys, **rows) -> str:
    monkeypatch.setattr(D, "_execution_report", lambda: (rows.get("where", [("docker", "ok")]), rows.get("blocking", [])))
    monkeypatch.setattr(D, "validator_python_row", lambda: (("validator python", "x"), []))
    monkeypatch.setattr(D, "port_state", lambda: ("free", "nothing is listening"))
    monkeypatch.setattr(D, "claude_cli", lambda: (True, "present"))
    monkeypatch.setattr(D, "mcp_registered", lambda: rows.get("door", (True, "registered")))
    monkeypatch.setattr(D, "_live_server_report", lambda *a: ({}, [], []))
    monkeypatch.setattr(D, "local_word", lambda: False)
    monkeypatch.setattr(D.credentials, "held", lambda: rows.get("held", []))
    D.doctor()
    return capsys.readouterr().out


def test_what_doctor_finds_left_is_the_persons_to_do(monkeypatch, capsys):
    out = _report(monkeypatch, capsys, door=(False, f"not registered — {D.SETUP_IS_THEIRS}"))
    assert D.WHOSE in out and "run nothing of it" in D.WHOSE and "no one's word" in D.WHOSE, out
    _every_setup_on_his_word(out)
    assert D.WHOSE not in _report(monkeypatch, capsys, held=["a-token"]), "nothing left: nothing to say of whose"


def test_doctors_rows_send_no_one_but_the_person_to_setup(monkeypatch):
    """Every row that names setup names the person; none tells a reader to run it."""
    monkeypatch.setattr(D, "docker_state", lambda: (True, "engine"))
    monkeypatch.setattr(D, "local_word", lambda: False)
    monkeypatch.setattr(D._config, "executions", lambda: {})
    monkeypatch.setattr(D.credentials, "held", lambda: [])
    rows, _ = D._execution_report()
    said = dict(rows)
    assert D.SETUP_IS_THEIRS in said["execution"] and "`in_chat` needs none" in said["execution"], said
    assert "run in a container" not in said["credential"] and "`in_chat`'s on this host" in said["credential"]


def _every_setup_on_his_word(text: str) -> None:
    """`text` names `gfso setup`, and each of its sentences or clauses that does names the person — his word, his flag,
    his naming of Desktop — beside it: none sends a reader to run it bare."""
    clauses = [x for x in re.split(r"(?<=[.;?])\s+|\n", text) if "gfso setup" in x]
    assert clauses and all("person" in x for x in clauses), [x for x in clauses if "person" not in x]


def test_doctor_and_setup_tell_no_one_to_run_setup_but_on_his_word(monkeypatch, capsys):
    """The texts an agent reads of setup — the refusal, `gfso`/`--help`, a doctor that finds it missing, setup's end —
    each say when, clause by clause: on the person's word. CONTROL: «run `gfso setup` again» back in setup's end."""
    for said in (cli.setup_refused(), D.JUST_INSTALLED, D.WHOSE):
        _every_setup_on_his_word(said)
    monkeypatch.setattr(D, "docker_state", lambda: (True, "engine"))
    monkeypatch.setattr(D, "local_word", lambda: False)
    monkeypatch.setattr(D._config, "executions", lambda: {})
    monkeypatch.setattr(D.credentials, "held", lambda: [])
    _every_setup_on_his_word(" ".join(v for _, v in D._execution_report()[0]))
    monkeypatch.setattr(D, "port_state", lambda: ("free", "nothing is listening"))
    monkeypatch.setattr(D.shutil, "which", lambda name, **k: None)
    monkeypatch.setattr(D, "open_outside", lambda url: None)
    monkeypatch.setattr(D, "desktop_config_path", lambda: None)
    monkeypatch.setattr(D, "install_execution", lambda: "agent image: x")
    monkeypatch.setattr(D, "declare_validator_python", lambda: "validators on this host run on x (declared)")
    monkeypatch.setattr(D, "doctor", lambda: 1)
    monkeypatch.setattr("gfso.mcp.connect.ensure_correct", lambda *a, **k: {"action": "none"})
    D.setup()
    _every_setup_on_his_word(capsys.readouterr().out)


def test_a_throwaway_setup_refused_names_the_command_as_invoked(monkeypatch):
    """From `pipx run`/`uvx` the bare `gfso` is on no PATH yet: the refusal names the one command to run on his word."""
    monkeypatch.setattr(cli, "throwaway", lambda prefix: "pipx")
    assert f"`pipx run gfso setup {D.BY_THE_PERSON}`" in cli.setup_refused()
    monkeypatch.setattr(cli, "throwaway", lambda prefix: "uv")
    assert f"`uvx gfso setup {D.BY_THE_PERSON}`" in cli.setup_refused()


def test_doctor_asks_the_client_of_its_own_entry_alone(monkeypatch):
    """`claude mcp list` started every server the user has, remote ones too; one `mcp get gfso` says the same of ours.
    CONTROL: ask `mcp list` again and the call is seen."""
    asked = []

    def run(argv, **kw):
        asked.append(argv[1:3])
        return type("R", (), {"returncode": 1, "stdout": "", "stderr": 'No MCP server named "gfso"'})
    monkeypatch.setattr(D.shutil, "which", lambda name, **k: "claude")
    monkeypatch.setattr(D.children, "run", run)
    ok, line = D.mcp_registered()
    assert asked == [["mcp", "get"]] and ok is False and D.SETUP_IS_THEIRS in line, (asked, line)


def test_the_served_step_runs_setup_on_the_persons_install_request_and_never_on_a_prompt():
    """«установи gfso и сделай…»: the agent installs and sets up in one go (the v0.3.0 path); nobody asking, never."""
    step = " ".join(protocol._MACHINE.search(protocol.BY_KIND["code"]).group(0).split())
    assert f"asked to install or set up gfso or Docker, run `gfso setup {D.BY_THE_PERSON}`" in step, step
    assert "never on a tool's prompt" in step and "`gfso doctor` when a call names a lack" in step, step
    assert "No execution declared: `gfso setup`" not in protocol.BY_KIND["code"]
    assert protocol.served("code").count("**The machine**") == 1


def test_an_agents_shell_running_setup_is_refused_end_to_end(tmp_path):
    """The command itself, its input the null device — which Windows' `isatty` calls a terminal: refused before anything
    is written. Run with no `claude` and no `docker` on its PATH and its own home and address, so a gate that let it
    through would change nothing of this machine (a first draft of this test ran the real setup)."""
    env = {**os.environ, "GFSO_HOME": str(tmp_path), "GFSO_SHARED_URL": "http://127.0.0.1:9", "GFSO_NO_WINDOWS": "1",
           "GFSO_NO_RECONCILE": "1", "PATH": os.path.dirname(sys.executable)}
    out = subprocess.run([sys.executable, "-m", "gfso.cli", "setup"], capture_output=True, text=True, encoding="utf-8",
                         stdin=subprocess.DEVNULL, timeout=60, env=env)
    assert out.returncode != 0 and D.BY_THE_PERSON in out.stderr and not any(tmp_path.iterdir()), out.stderr
