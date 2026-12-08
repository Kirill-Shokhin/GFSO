"""A validator's interpreter on this host is the one the installation declares (`config.VALIDATOR_PYTHON`, `data/serve.json`,
written by `gfso setup`), never the `python` on the PATH of whichever console raised the shared server: a `gfso connect`
from a console on another conda env raised it, every validated copy's venv was made from that env's python, and a delivery
green on its own run got «No module named pytest» from its validator (2026-11-26). Declared none, the raiser's python stays
the fallback, said so; a declared one that is not there refuses the copy, never replaced by the PATH's.

CONTROL: `_base_python` back to `path_python(env.get("PATH"))` alone (the code before this fix) — the two declared-over-
the-raiser tests go red (the stray python is the one called) and the not-there test does (no refusal).
`hostpython._unmade` back to a quiet None — the makes-no-environment test goes red (the copy runs held, on the raiser's
python). `_see_declared` skipped — the declared-venv, `.pth` and user-site tests go red (its packages vanish in the
copy); its lines bare directories instead of `site.addsitedir` — the `.pth` test does.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from gfso import config, doctor
from gfso.adapters.execution import LocalExecution
from gfso.adapters import hostpython
from gfso.adapters.hostpython import Unlent, lend_interpreter


@pytest.fixture
def raiser(tmp_path, monkeypatch):
    """A server-like process raised from a stray console: a `python` first on its PATH that is not the installation's —
    it leaves a mark where it is called and makes nothing — and an installation state of its own."""
    stray = tmp_path / "lancet" / "bin"
    stray.mkdir(parents=True)
    mark = tmp_path / "stray-called"
    (stray / "python").write_text(f'#!/bin/sh\necho stray > "{mark.as_posix()}"\nexit 3\n', newline="\n")
    (stray / "python").chmod(0o755)
    (stray / "python.cmd").write_text(f'@echo stray> "{mark}"\r\n@exit /b 3\r\n', newline="")
    monkeypatch.setenv("PATH", str(stray) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv(config.VALIDATOR_PYTHON, raising=False)
    (tmp_path / "data").mkdir()
    (at := tmp_path / "round" / "delivery").mkdir(parents=True)
    return at, mark, tmp_path / "data" / "serve.json"


def _declare(serve: Path, value: str) -> None:
    serve.write_text(json.dumps({config.VALIDATOR_PYTHON: value}), encoding="utf-8")


def test_a_raiser_console_s_python_is_not_the_validators_where_the_installation_declares_one(raiser):
    at, mark, serve = raiser
    _declare(serve, sys.executable)
    venv = lend_interpreter(str(at), LocalExecution())
    assert venv and not mark.exists(), "the validator's interpreter was made from the raising console's python"


def test_a_raiser_console_s_export_of_the_declaration_wins_over_the_file(raiser, monkeypatch):
    at, mark, serve = raiser
    _declare(serve, str(at / "nowhere" / "python"))
    monkeypatch.setenv(config.VALIDATOR_PYTHON, sys.executable)
    assert lend_interpreter(str(at), LocalExecution()) and not mark.exists()


def test_a_declared_python_not_there_refuses_the_copy_never_the_raiser_s(raiser):
    at, mark, serve = raiser
    _declare(serve, str(at / "nowhere" / "python"))
    with pytest.raises(Unlent, match="not there"):
        lend_interpreter(str(at), LocalExecution())
    assert not mark.exists()


def test_declared_none_the_raiser_s_python_is_the_fallback_said_unchosen(raiser, caplog):
    at, mark, _ = raiser
    assert lend_interpreter(str(at), LocalExecution()) is None and mark.exists()   # …the stray one makes nothing
    assert "never chose" in caplog.text


def test_setup_declares_its_console_s_python_once_and_doctor_names_it(raiser):
    _, _, serve = raiser
    # …blocking: an installation that never declared one validators on whichever console raised the server
    (row, blocking) = doctor.validator_python_row()
    assert "none declared" in row[1] and any("gfso setup" in b for b in blocking), (row, blocking)
    said = doctor.declare_validator_python()
    py = json.loads(serve.read_text(encoding="utf-8"))[config.VALIDATOR_PYTHON]
    assert py in said and "declared" in said
    assert doctor.validator_python_row()[0][1].startswith(py)          # …named; the stray one makes no venv (the test below)
    _declare(serve, sys.executable)
    assert doctor.validator_python_row() == (("validator python", sys.executable), [])
    _declare(serve, str(serve.parent / "gone" / "python"))
    (row, blocking) = doctor.validator_python_row()
    assert "NOT THERE" in row[1] and blocking
    assert "(declared)" in doctor.declare_validator_python()          # …never overwritten by a later console


def test_a_declared_python_that_makes_no_environment_refuses_the_copy_never_the_raiser_s(raiser):
    """There but no interpreter (a broken env, a stray file): no venv comes of it, and the copy run held instead ran on
    the raising console's python again — the defect the declaration exists against (critic, measured)."""
    at, mark, serve = raiser
    (broken := at.parent / "broken" / "python.exe").parent.mkdir()
    broken.write_text("not an interpreter\n")
    _declare(serve, str(broken))
    with pytest.raises(Unlent, match="made no environment"):
        lend_interpreter(str(at), LocalExecution())
    assert not mark.exists()
    (row, blocking) = doctor.validator_python_row()
    assert "CANNOT SERVE" in row[1] and blocking


def test_a_bare_tool_name_on_a_validated_copy_reaches_the_declared_interpreter_never_the_raiser_s_path(raiser, tmp_path):
    """The copy's venv is made without pip and holds no console scripts (no `python3` on Windows): `pytest -q` or
    `python3 -c …` went on down the inherited PATH to the raising console's env first (critic, measured). The declared
    environment is built here, its own `pytest` in its scripts: declared as the interpreter the test runs under, it
    passed in a console whose env holds pytest and failed in a validated copy's venv, which holds none (measured)."""
    at, mark, serve = raiser
    stray = Path(os.environ["PATH"].split(os.pathsep)[0])
    for name in ("pytest", "python3"):
        (stray / name).write_text(f'#!/bin/sh\necho {name} > "{mark.as_posix()}"\nexit 3\n', newline="\n")
        (stray / name).chmod(0o755)
    v = tmp_path / "decl"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(v)], check=True, timeout=120)
    py = next(p for p in (v / "Scripts" / "python.exe", v / "bin" / "python") if p.exists())
    (own := py.parent / "pytest").write_text("#!/bin/sh\necho declared-pytest\n", newline="\n")
    own.chmod(0o755)
    _declare(serve, str(py))
    assert lend_interpreter(str(at), LocalExecution())
    r = subprocess.run([LocalExecution().shell(), "-c", "pytest && python3 -c 'print(7)'"], cwd=str(at),
                       env={**os.environ, **config.work_env(str(at))}, capture_output=True, text=True, timeout=60)
    assert not mark.exists(), mark.read_text()
    assert r.returncode == 0 and "declared-pytest" in r.stdout and r.stdout.strip().endswith("7"), (r.stdout, r.stderr)


def _purelib(py) -> Path:
    return Path(subprocess.run([str(py), "-c", "import sysconfig;print(sysconfig.get_paths()['purelib'])"],
                               capture_output=True, text=True, check=True).stdout.strip())


@pytest.fixture
def declared_venv(raiser, tmp_path):
    """A venv declared as the validators' interpreter — what `gfso setup` declares run in one, or a pipx install's own —
    holding a module its base does not: (the delivery, its site-packages)."""
    v = tmp_path / "declv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(v)], check=True, timeout=120)
    py = next(p for p in (v / "Scripts" / "python.exe", v / "bin" / "python") if p.exists())
    (site := _purelib(py)).joinpath("onlyv1.py").write_text("print('ONLYV1')\n")
    _declare(raiser[2], str(py))
    return raiser[0], site


def _on_the_copy(at, *args, env=None):
    """`python <args>` run on the interpreter lent to the validated copy `at`, as its commands start."""
    venv = lend_interpreter(str(at), LocalExecution())
    py = next(p for p in (Path(venv) / "Scripts" / "python.exe", Path(venv) / "bin" / "python") if p.exists())
    return subprocess.run([str(py), *args], capture_output=True, text=True, timeout=120, cwd=str(at),
                          env={**os.environ, **config.work_env(str(at)), **(env or {})})


def test_a_declared_venv_s_own_packages_are_seen_from_a_validated_copy(declared_venv):
    """`venv --system-site-packages` from a venv's python takes its BASE's site: the declared venv's pytest vanished in
    the copy, «No module named» read as decided on the declared interpreter — the incident back (critic, measured)."""
    r = _on_the_copy(declared_venv[0], "-m", "onlyv1")
    assert r.stdout.strip() == "ONLYV1", (r.stdout, r.stderr)


def test_a_declared_site_s_own_pth_files_run_in_the_copy(declared_venv, tmp_path):
    """Its directory alone on the copy's path, the `.pth` files in it never ran: an editable install, pywin32 and
    namespace packages gone from the copy (critic, measured)."""
    at, site = declared_venv
    (outside := tmp_path / "editable").mkdir()
    (outside / "xmod.py").write_text("print('XMOD')\n")
    (site / "__editable__.x.pth").write_text(f"{outside}\n")
    r = _on_the_copy(at, "-m", "xmod")
    assert r.stdout.strip() == "XMOD", (r.stdout, r.stderr)


def test_a_declared_interpreter_s_user_site_is_seen_from_the_copy_whose_own_user_installs_stay_refused(
        raiser, tmp_path, monkeypatch):
    """A per-user `pip install` — the default of a python.org install without admin — was invisible in the copy, its
    «No module named» decided on the declared interpreter (critic, measured). The copy's own `--user` stays refused."""
    at, _, serve = raiser
    monkeypatch.setenv("PYTHONUSERBASE", str(tmp_path / "userbase"))
    monkeypatch.delenv("PYTHONNOUSERSITE", raising=False)
    user = Path(subprocess.run([sys.executable, "-c", "import site;print(site.getusersitepackages())"],
                               capture_output=True, text=True, check=True).stdout.strip())
    user.mkdir(parents=True)
    (user / "umod.py").write_text("print('UMOD')\n")
    _declare(serve, sys.executable)
    r = _on_the_copy(at, "-m", "umod")
    assert r.stdout.strip() == "UMOD", (r.stdout, r.stderr)
    r = _on_the_copy(at, "-m", "pip", "install", "--user", "--no-index", "nothing-at-all")
    assert r.returncode and "user" in (r.stdout + r.stderr).lower(), (r.stdout, r.stderr)
    assert doctor.validator_python_row()[1] == []
    monkeypatch.setattr(hostpython, "_see_declared", lambda *a: None)
    assert "CANNOT SERVE" in doctor.validator_python_row()[0][1]


def test_a_declared_python_that_says_nothing_of_its_site_refuses_the_copy(raiser):
    at, mark, serve = raiser
    silent = at.parent / ("silent.cmd" if os.name == "nt" else "silent")
    silent.write_text("@exit /b 0\r\n" if os.name == "nt" else "#!/bin/sh\nexit 0\n", newline="")
    silent.chmod(0o755)
    _declare(serve, str(silent))
    with pytest.raises(Unlent):
        lend_interpreter(str(at), LocalExecution())


def test_doctor_says_a_declared_python_whose_packages_a_copy_cannot_see_cannot_serve(declared_venv, monkeypatch):
    assert doctor.validator_python_row()[1] == []
    monkeypatch.setattr(hostpython, "_see_declared", lambda *a: None)   # …the copy as `venv` alone makes it
    (row, blocking) = doctor.validator_python_row()
    assert "CANNOT SERVE" in row[1] and blocking, (row, blocking)


@pytest.mark.parametrize("marker, first", [(None, False), ("pyvenv.cfg", True), ("conda-meta", True)])
def test_on_posix_a_declared_base_s_bin_goes_first_only_where_it_is_its_own_environment_s(tmp_path, marker, first):
    """`/usr/bin` ahead of `/usr/local/bin`, nvm's, cargo's: a person's own tools shadowed by the distro's (critic)."""
    (bin_ := tmp_path / "prefix" / "bin").mkdir(parents=True)
    if marker:
        (tmp_path / "prefix" / marker).touch()
    assert (config.own_scripts(str(bin_ / "python3"), nt=False) == str(bin_)) is first
