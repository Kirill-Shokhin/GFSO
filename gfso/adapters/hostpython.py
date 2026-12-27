"""A copy validated on THIS host runs on an interpreter of its own (docs/notes/HOST_VALIDATOR_INTERPRETER.md).

Why a module of its own: one act — make a copy's virtual environment beside it — read by every place the system lends a
host copy a command runs in (a validation's checkout, a pinned check's copy, a derivation's scratch), and found again by
the one door every such command's environment is composed at (`config.work_env`). A model child's `pip install -e .`
from a temp copy went into the person's interpreter and took his installed package out (2026-11-28); the measure is the
environment a command starts with, never a reading of what it says.
"""
from __future__ import annotations

import errno
import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from gfso.config import COPY_PYTHON, VALIDATOR_PYTHON, copy_interpreter, env_without_secrets, validator_python, work_env
log = logging.getLogger(__name__)

#: the names a command reaches pip by, each a shim onto the copy's interpreter: left to PATH, `pip3` resolved to the
#: base's own exe, and a correct `pip3 install -e .` was refused (critic, measured)
PIP_NAMES = ("pip", "pip3", f"pip3.{sys.version_info.minor}")
VENV_S = 60
#: what an interpreter says of its own site directories there are: its purelib, platlib, and user site where it reads one
_ITS_SITES = ("import json,os,site,sysconfig;p=sysconfig.get_paths();"
              "u=[site.getusersitepackages()] if site.ENABLE_USER_SITE else [];"
              "print(json.dumps([d for d in dict.fromkeys([p['purelib'],p['platlib'],*u]) if os.path.isdir(d)]))")


_unchosen: set = set()


class Unlent(Exception):
    """The interpreter the installation declares for its validators is not there: no copy is lent one, nor any other in its
    place — a cause not the delivery's (`snapshots.Uncopied` where a copy is checked). `lasting`: no wait lifts it — the
    interpreter not there, or one that is no interpreter; a venv outrunning `VENV_S` or a full disk (its errno, or the
    venv's own `No space left`) passes."""

    def __init__(self, why: str, lasting: bool = True):
        super().__init__(why)
        self.lasting = lasting


def path_python(path: Optional[str] = None) -> str:
    """The interpreter a console whose PATH is `path` (None: this process's) reaches as `python` — the person's, not
    this process's: under a pipx install the server's own venv is not what a command finds, and a venv made from a venv
    takes the base under it, the person's packages gone from the copy's commands (critic, measured)."""
    return shutil.which("python", path=path) or shutil.which("python3", path=path) or sys.executable


def _base_python(env: dict) -> str:
    """The interpreter the installation declares (`config.validator_python`), never replaced: a declared one that is not
    there refuses the copy (`Unlent`). Declared none, the one `python` on the PATH the server was raised with — the
    raising console's, said so, unchosen."""
    if declared := validator_python():
        if not Path(declared).is_file():
            raise Unlent(f"the validators' interpreter this installation declares ({VALIDATOR_PYTHON} = {declared}) is not "
                         f"there: declare the one to validate on (`gfso setup` writes it, `data/serve.json`)")
        return declared
    if (found := path_python(env.get("PATH"))) not in _unchosen:
        _unchosen.add(found)
        log.warning(f"validators run on {found}: the python of the console that raised this server, which this installation "
                    f"never chose — `gfso setup` declares one ({VALIDATOR_PYTHON})")
    return found


def _unmade(at: str, base: str, why) -> None:
    """No interpreter of its own for `at`: held as before where the installation declares none; refused (`Unlent`)
    where it declares one — run held, the copy's commands reached the raising console's python, the very one the
    declaration is against (critic, measured)."""
    if validator_python():
        raise Unlent(f"the validators' interpreter this installation declares ({VALIDATOR_PYTHON} = {base}) made no environment "
                     f"for {at} ({why}): declare one that serves (`gfso setup` writes it, `data/serve.json`)",
                     lasting=_lasts(why))
    log.warning(f"no interpreter of its own for {at} ({why}): its commands run held, not apart")


def _lasts(why) -> bool:
    """Does no wait lift why the declared interpreter made no environment? Only what is identified as lasting: none in
    the environment it made, the interpreter not there to run, or one without `venv`. Any other failure — a timeout, a
    full disk, a file held by another process, an access refused — is asked again, the bound ending the wait (§12.2),
    so an unrecognised cause never records the delivery's ⊥ for the system's own failure."""
    return (isinstance(why, str) or isinstance(why, OSError) and why.errno == errno.ENOENT
            or "No module named venv" in str(why))


def lend_interpreter(at: str, execution) -> Optional[str]:
    """Make the copy `at`'s own interpreter beside it, `<at>.python` — `venv --system-site-packages --without-pip`,
    0.05 s measured: the person's packages stay importable, an install lands in the copy's prefix, `python -m pip`
    imported from the base — with a shim for each name pip is called by. Its path, or None where none could be made
    (the copy then runs held as before: `PIP_REQUIRE_VIRTUALENV` alone, said in SECURITY.md). Made from the interpreter
    the installation declares (`_base_python`), and refused (`Unlent`) where that one is not there or makes none."""
    venv = Path(f"{at}{COPY_PYTHON}")
    base = _base_python(env_without_secrets())
    sites = []
    try:
        if validator_python():
            sites = own_sites(base, execution, str(Path(at).parent))
        # …through the place's own execution, as every start of the system's is (`execution_of`)
        r = execution.session(str(Path(at).parent)).run(
            [base, "-m", "venv", "--system-site-packages", "--without-pip", str(venv)],
            cwd=str(Path(at).parent), timeout=VENV_S)
        if r.returncode:
            raise OSError(f"venv exited {r.returncode}: {(r.stderr or r.stdout or '')[-300:]}")
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return _unmade(at, base, e)
    if (py := _python_in(venv)) is None:
        return _unmade(at, base, f"no interpreter in {venv}")
    try:
        _see_declared(venv, sites)
    except OSError as e:
        return _unmade(at, base, e)
    bin_ = py.parent
    try:
        # …and `python3`, which a Windows venv lacks: left to PATH it reached the raising console's (critic, measured)
        for name, args in [*((n, "-m pip ") for n in PIP_NAMES), *((("python3", ""),) if os.name == "nt" else ())]:
            sh = bin_ / name
            sh.write_text(f'#!/bin/sh\nexec "{py.as_posix()}" {args}"$@"\n', encoding="utf-8", newline="\n")
            sh.chmod(0o755)
            if os.name == "nt":
                (bin_ / f"{name}.cmd").write_text(f'@"%~dp0{py.name}" {args}%*\r\n', encoding="utf-8", newline="")
    except OSError as e:                # …a shim unwritten: that name reaches the base's, refused or stray (the variable)
        log.warning(f"the shims of {venv} were not all written ({e})")
    return str(venv)


def carry_interpreter(src: str, at: str) -> Optional[str]:
    """The interpreter of the built copy `src` (`copy_interpreter`), with all its build installed there, carried as the copy
    `at`'s own, `<at>.python`: its path, or None where `src` has none. What an install writes names where it was built —
    a script its interpreter, an editable install its sources — and is respelled to the copy's: as written, a command of
    this copy ran the interpreter and the files every later copy is taken from."""
    if (built := copy_interpreter(src)) is None:
        return None
    shutil.copytree(built, venv := Path(f"{at}{COPY_PYTHON}"), symlinks=True)
    # …in each spelling an install writes: as a Python string's text, as the system's, with `/`; a link in it resolved too
    paths = {spell(frm): spell(to) for frm_, to in ((built, str(venv)), (src, str(at)))
             for frm in (str(Path(frm_)), os.path.realpath(frm_))
             for spell in (lambda p: p.replace("\\", "\\\\"), str, lambda p: p.replace("\\", "/"))}
    site = _site_of(venv)
    for f in [*_python_in(venv).parent.iterdir(), *site.glob("*.pth"), *site.glob("__editable__*.py")]:
        if f.is_symlink() or not f.is_file():
            continue
        text = was = f.read_bytes()
        for frm, to in paths.items():
            text = text.replace(frm.encode(), to.encode())
        if text != was:
            f.write_bytes(text)
    return str(venv)


def _site_of(venv: Path) -> Path:
    """The site-packages of the venv `venv`; OSError where it has none."""
    if (site := next(iter([*venv.glob("Lib/site-packages"), *venv.glob("lib/python*/site-packages")]), None)) is None:
        raise OSError(f"no site-packages in {venv}")
    return site


def _python_in(venv: Path) -> Optional[Path]:
    """The interpreter of the venv `venv`, or None."""
    bin_ = venv / ("Scripts" if os.name == "nt" else "bin")
    return next((p for p in (bin_ / "python.exe", bin_ / "python") if p.exists()), None)


def _said(python: str, code: str, execution, cwd: str, env: Optional[dict] = None):
    """What `python -c code` printed last, as JSON; OSError where it failed or said nothing."""
    r = execution.session(cwd).run([python, "-c", code], cwd=cwd, timeout=VENV_S, env=env)
    if r.returncode or not (lines := (r.stdout or "").strip().splitlines()):
        raise OSError(f"{python} exited {r.returncode} and said {(r.stderr or r.stdout or 'nothing')[-300:]}")
    return json.loads(lines[-1])


def own_sites(python: str, execution, cwd: str) -> list[str]:
    """`python`'s own site directories — purelib, platlib, its user site where it reads one —, asked of it, never
    computed: the layout is the interpreter's."""
    return _said(python, _ITS_SITES, execution, cwd)


def _see_declared(venv: Path, dirs: list[str]) -> None:
    """The declared interpreter's site directories processed as site directories in the copy's venv, after its own —
    their `.pth` files run (an editable install, pywin32, namespace packages): `venv --system-site-packages` from a
    venv's python takes its BASE's site, and a user site is off in the copy (its own `--user` refused) — the declared
    one's pytest vanished from the copy either way (critic, measured)."""
    (_site_of(venv) / "gfso-declared.pth").write_text(
        "".join(f"import site; site.addsitedir({d!r})\n" for d in dirs), encoding="utf-8")


def cannot_serve(execution) -> str:
    """Why the declared interpreter cannot serve a validated copy, or '': a copy lent from it as a validated copy is, and the
    declared interpreter's own site directories on that copy's `sys.path` (`gfso doctor`)."""
    same = lambda p: os.path.normcase(os.path.normpath(p))        # noqa: E731
    # …lent through the execution's own door, marked: a kill mid-probe is reclaimed
    with execution.scratch("gfso-serve-", system=True) as t:
        try:
            venv = lend_interpreter(probe := str(Path(t) / "probe"), execution)
            dirs = own_sites(validator_python(), execution, t)
            # …in the environment a validated copy's command starts with (`work_env`): its own user site off
            seen = {same(p) for p in _said(str(_python_in(Path(venv))), "import json,sys;print(json.dumps(sys.path))",
                                           execution, t, env=work_env(probe))}
        except Unlent as e:
            return str(e)
        except (OSError, subprocess.SubprocessError, ValueError, TypeError) as e:
            return f"a copy lent from it did not answer ({e})"
    if missing := [d for d in dirs if same(d) not in seen]:
        return f"a copy lent from it does not see its own packages ({', '.join(missing)})"
    return ""
