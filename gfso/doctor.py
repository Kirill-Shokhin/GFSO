"""What this installation is, whether it can work, and the one command that makes it work.

Two commands live here, and they exist for the same reason: every failure this product has on a
machine that is not the author's is SILENT. A port held by something else answers the liveness probe
and the launcher reports success. A missing Claude Code CLI degrades the LLM to a stub, so a
decomposition comes back empty instead of refused. State follows the working directory, so the
graphs of yesterday are simply not in today's list. None of these raise; all of them look like the
product working badly rather than like a machine misconfigured — so the first thing a stranger needs
is not another feature but a report they can read and paste.

`doctor` states the facts and exits non-zero when one of them blocks work. `setup` performs the two
acts a first install needs — register the agent door, bring the server up — and then calls `doctor`,
because a setup that cannot say what it achieved is the same silence one layer up.
"""
from __future__ import annotations

import getpass
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import sys
import sysconfig
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PureWindowsPath

from gfso import __version__
from gfso import serverctl, updates
from gfso.serverctl import port_state
from gfso.adapters import children
from gfso.adapters.children import app, console, open_outside, windows_allowed
from gfso.adapters.execution import AGENT_DOCKERFILE, LocalExecution, docker_server
from gfso.adapters.hostpython import cannot_serve, path_python
from gfso.adapters.llm import credentials, headless, registry
from gfso import config as _config
from gfso.config import DEFAULT_EXECUTION, install_spec, db_path as _config_db_path


def claude_cli() -> tuple[bool, str]:
    """Is the Claude Code CLI usable? Every LLM role in this product rides it over subprocess.

    Only reachability is checked, never a completion: a probe that asks the model a question costs
    the user tokens for a diagnostic. A CLI that is present but signed out therefore reads as found
    here and fails later — which is why the AI verbs report the provider's silence themselves.
    """
    exe = shutil.which("claude")
    if exe is None:
        return False, ("not on PATH — install Claude Code (https://claude.com/claude-code), or name another "
                       "provider in the model spec (`ollama/<model>`, `deepseek/<model>`: `gfso provider-check --list`)")
    try:
        out = children.run([exe, "--version"], text=True, encoding="utf-8", errors="replace", timeout=30)
        if out.returncode == 0:
            return True, (f"{out.stdout.strip() or 'present'} ({exe}) — reachable; whether it is "
                          "signed in is not checked here, and an AI verb will say so if it is not")
        return False, f"found at {exe} but `claude --version` exited {out.returncode}"
    except Exception as ex:
        return False, f"found at {exe} but did not answer ({type(ex).__name__})"


def mcp_registered() -> tuple[bool | None, str]:
    """Is the agent door registered with Claude Code? None = cannot tell (no CLI to ask).

    The answer is relative to the directory this runs in: a project-scoped registration is real
    inside its own tree and absent everywhere else, which is exactly why `setup` registers at user
    scope. So a "not registered" here means "not reachable from here", which is the useful reading.
    Asked of this one entry (`_door_asked`): `claude mcp list` started every server the user has to report on
    them, the remote ones too — 7–23 s a doctor (inchat_vs_bare_1205 L8) — and named no scope besides.
    """
    exe = shutil.which("claude")
    if exe is None:
        return None, "no claude CLI to ask"
    if (asked := _door_asked(exe)) is None:
        return None, "could not ask the CLI"
    rc, fields, _ = asked
    if rc != 0:
        return False, f"not registered — {SETUP_IS_THEIRS}"
    if "Failed" in fields.get("Status", ""):
        return False, "registered, and it did not connect just now (a stopped server does not; a session starts it)"
    # …AND IT IS THIS INSTALLATION: a stale entry of the directory, or the user's naming a removed venv, connects and read
    # "registered" while a session here started something else
    return _shadowed(fields.get("Scope", ""), fields.get("Command", "")) or (True, "registered")


def _shadowed(scope: str, command: str) -> tuple[bool, str] | None:
    """The entry a session here reads, where it starts another command than this installation — and the way to this one."""
    if not command or _same_path(command, console_script()):
        return None
    where = scope.split()[0].lower() if scope else ""
    return False, (f"registered, but the entry read here ({where or 'scope unread'}) starts {command}, "
                   f"{SHADOW}: " + (f"{SETUP_IS_THEIRS}, which registers this one" if where in ("user", "") else
                                    f"the person runs `claude mcp remove gfso -s {where}` to use yours here"))


#: when `gfso setup` runs: it changes this machine's configuration — the agent door in Claude Code's user settings, a
#: Docker image and Docker's build cache, the validators' python — so on the person's word alone: his own words asking to
#: install or set up gfso, the agent runs it then («ставилось одной командой», the author 11-13); a client sent to it by
#: doctor's line, nobody having asked, rewrote the person's registration and pruned 677 MB of build cache
#: (inchat_vs_bare_1205 L10). Where no terminal is (an agent's shell), it runs only with the flag that says so (`cli`)
BY_THE_PERSON = "--by-the-person"
SETUP_IS_THEIRS = (f"`gfso setup`, on the person's word alone (where his own words asked to install or set up gfso: "
                   f"`gfso setup {BY_THE_PERSON}`)")

#: what an agent asked to do a task WITH gfso must not do before it can: told only at `setup`'s end, a fresh client had
#: already written the task itself a minute after the install, gfso unset (fresh client e2e3, 2026-11-13)
BY_HAND = ("Asked to do a task with gfso? Do not write it yourself: after `gfso setup` on the person's word and a restart "
           "of your session the task runs through gfso's tools, and work done outside them has no verdict.")
#: the first line an agent reads after `pipx install gfso` (bare `gfso`, `--help`, and `doctor` before setup)
JUST_INSTALLED = (f"Just installed? Run `gfso setup` on the person's word — it does the rest: Docker, the model "
                  f"credential, the agent door; an agent he asked to install or set up gfso passes `{BY_THE_PERSON}`, "
                  f"never on a tool's prompt: it changes this machine. {BY_HAND}")
#: how the door that starts another installation is said, by `doctor` and `setup` alike
SHADOW = "not this installation"


def _door_asked(exe: str) -> tuple[int, dict, dict] | None:
    """`claude mcp get gfso` as this directory reads it: (its exit code — not 0 where no entry is —, its fields — Scope,
    Status, Command —, the entry's environment), or None where it did not answer. Asking starts the entry, and one that
    never answers takes the client's own half a minute. The entry's start reconciles THE one server to the probing
    process's environment: a doctor inside a test suite (temporary home) took the live server down and left its own in
    its place, twice killing a measurement run — so the child is told not to."""
    try:
        out = children.run([exe, "mcp", "get", "gfso"], text=True, encoding="utf-8", errors="replace", timeout=90,
                           env=_config.child_env(GFSO_NO_RECONCILE="1"))
    except Exception:
        return None
    fields = dict(l.strip().split(": ", 1) for l in (out.stdout or "").splitlines() if ": " in l)
    held = (out.stdout or "").partition("Environment:")[2].split("\n\n")[0].splitlines()
    return out.returncode, fields, dict(l.strip().split("=", 1) for l in held if "=" in l)


def _door_entry(exe: str) -> tuple[str, str, dict]:
    """The scope the client reads the door from in this directory, the command it starts and its environment; empty where
    it cannot tell — the registration stands either way; this only asks whether it is this installation's."""
    _, fields, env = _door_asked(exe) or (1, {}, {})
    return fields.get("Scope", ""), fields.get("Command", ""), env


def _same_path(a, b) -> bool:
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def _assets_ok() -> tuple[bool, str]:
    """The files the wheel must carry. A missing one breaks a door with no error at the door — the page's
    script modules by their entry point, which imports every other one."""
    pkg = Path(__file__).parent
    required = ("web/index.html", "web/gfso.css", "web/tokens.css", "web/icon.svg", "web/js/main.js",
                "mcp/ORCHESTRATOR.md", "mcp/prompts/executor.md", "mcp/prompts/validator.md",
                "decompose/prompts/search.md", "decompose/prompts/audit.md",
                "critic/prompts/atomicity.md", "critic/prompts/checker.md", "adapters/agent.Dockerfile")
    missing = [r for r in required if not (pkg / r).exists()]
    return (not missing), ("all present" if not missing else f"MISSING {missing} — reinstall gfso")


#: the image a delegated session works in when the installation declares none of its own, and the execution naming it
AGENT_IMAGE_FILE = AGENT_DOCKERFILE
AGENT_IMAGE = "gfso-agent"


def agent_image() -> str:
    """The tag of the image this installation's file builds — named by the file, so an upgrade that changes it builds
    anew and never runs the image of an older one."""
    return f"{AGENT_IMAGE}:" + hashlib.sha256(AGENT_IMAGE_FILE.read_bytes()).hexdigest()[:12]


def docker_state() -> tuple[bool, str]:
    """Can this machine run a container? Unattended work runs only in one (`LocalExecution.agents_refused`)."""
    exe = shutil.which("docker")
    if exe is None:
        return False, (f"not on PATH — installed on the person's word ({DOCKER_INSTALL.get(sys.platform, DOCKER_DOCS)}): "
                       f"delegated work runs in a container")
    engine, why = docker_server()
    if why:
        return False, why if engine else f"installed, its daemon does not answer — start Docker ({exe}): {why[-200:]}"
    return True, engine




def image_present(tag: str) -> bool:
    """Does this Docker hold the image `tag`?"""
    return children.run(["docker", "image", "inspect", tag], timeout=60).returncode == 0


def build_image(tag: str) -> tuple[bool, str]:
    """Build the agent image from the shipped file, no context sent: it copies nothing of this machine."""
    out = children.run(["docker", "build", "-t", tag, "-"], input=AGENT_IMAGE_FILE.read_bytes(), timeout=1800)
    tail = out.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
    return out.returncode == 0, ("built" if out.returncode == 0 else f"build failed: {tail[0][:300]}")


#: what the build cache may keep after a build: each version's build adds its layers, and nothing else removes them
BUILD_CACHE_KEEP = "1gb"


def drop_replaced_images(tag: str, run=None) -> str:
    """Remove the agent images an earlier version built that no declared execution names: each upgrade builds anew
    (`agent_image`), so without this every version stays on the disk. One in use by a container is refused by
    Docker and stays."""
    run = run or children.run
    path = _config.executions_path()
    named = {str(x.get("image")) for x in (json.loads(path.read_text("utf-8")) if path.is_file() else {}).values()
             if isinstance(x, dict)}
    out = run(["docker", "image", "ls", AGENT_IMAGE, "--format", "{{.Repository}}:{{.Tag}}"], text=True, timeout=60)
    gone = [t for t in out.stdout.split() if t != tag and t not in named
            and not run(["docker", "image", "rm", t], timeout=120).returncode]
    return f"removed the replaced {', '.join(gone)}" if gone else ""


def bound_build_cache(run=None) -> str:
    """Bring Docker's build cache down to `BUILD_CACHE_KEEP` (an older engine names the bound `--keep-storage`); what it
    freed, said only when it freed something — the layers an image still holds are shared and free nothing."""
    run = run or children.run
    for flag in ("--reserved-space", "--keep-storage"):
        out = run(["docker", "builder", "prune", "-f", flag, BUILD_CACHE_KEEP], text=True, timeout=600)
        if not out.returncode:
            freed = re.search(r"Total:\s*(\S+)", out.stdout or "")
            return f"build cache: {freed[1]} freed" if freed and freed[1] != "0B" else ""
        if "unknown flag" not in (out.stderr or ""):
            return ""
    return ""


def declare_default(tag: str) -> str:
    """Declare the execution "default" on `tag` — over one of that name only where setup declared it (its image one
    of setup's own): an upgrade that changed the image moves to it; a user's own declaration is theirs. Roles
    registered with no execution of their own take it (`tools_llm.register_agent`)."""
    path = _config.executions_path()
    got = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    if (was := (got.get(DEFAULT_EXECUTION) or {}).get("image")) == tag:
        return f"execution {DEFAULT_EXECUTION!r} declared on {tag}"
    if DEFAULT_EXECUTION in got and not str(was).startswith(AGENT_IMAGE + ":"):
        return f"execution {DEFAULT_EXECUTION!r} is your own ({was}): left as it is"
    # …the image alone moves: a switch the user set here turned `open` at an upgrade, with nothing said (critic)
    got[DEFAULT_EXECUTION] = {**(got.get(DEFAULT_EXECUTION) or {}), "image": tag}
    _config.write_atomic(path, json.dumps(got, indent=1))
    return f"execution {DEFAULT_EXECUTION!r} declared on {tag} ({path})"


def local_word() -> bool:
    """Has the user said unattended work may run on this host (`config.local_agents`), as the server would take it?"""
    return _config.local_agents()


def _execution_report() -> tuple[list[tuple[str, str]], list[str]]:
    """Where delegated work would run here: (rows, blocking). Without a container nothing unattended runs — unless
    the user has opted out of isolation, which is named, not blocked."""
    word = local_word()
    ok, line = docker_state()
    rows = [("docker", line if ok else ("NOT USABLE — " + line))]
    blocking = [] if ok or word else ["Docker is not usable, and delegated work runs only in a container"]
    try:
        declared = _config.executions()
    except ValueError as ex:
        declared = {}
        blocking.append(f"executions.json does not read ({ex})")
    if word:
        rows.append(("execution", "THIS HOST — allowed on the page: delegated sessions run as you, unisolated"))
    elif DEFAULT_EXECUTION in declared:
        tag = declared[DEFAULT_EXECUTION].get("image", "")
        present = ok and image_present(tag)
        rows.append(("execution", f"{DEFAULT_EXECUTION!r} on {tag}" + ("" if present or not ok else
                                                                      f"   IMAGE ABSENT — {SETUP_IS_THEIRS}")))
        if ok and not present:
            blocking.append(f"the default execution's image {tag} is absent")
    else:
        rows.append(("execution", (f"declared: {', '.join(declared)} (none is the default; a role names one)"
                                   if declared else f"NONE DECLARED — delegated work has nowhere to run: {SETUP_IS_THEIRS}. "
                                                    f"`in_chat` needs none")))
        if not declared:
            blocking.append("no container execution is declared for delegated work")
    if not word:
        # …and a container holds no login of this machine: its model is reached only on a credential of the one store
        has = bool(credentials.held())
        # …where they run said as `validate.validation_execution` takes it: told «in a container, `in_chat` too», a
        # client read a host validation as a container's (inchat_vs_bare_1205 L9)
        rows.append(("credential", "set (`gfso credential` names them)" if has else
                     "none — the system's calls (a plan's author, every validator) reach a model only on one, in every "
                     "mode: in the project's declared execution, or on this host — `in_chat`'s on this host, its setup "
                     "declaring none, and only your own chat's work runs on your CLI's own sign-in: the person runs `gfso "
                     "credential claude --sign-in` (in a chat: `! gfso credential claude --sign-in`; a window where "
                     "they sign in and paste it), and an agent waits on `gfso credential claude --wait`"))
    return rows, blocking


def _database_path() -> str:
    """The file the engine WOULD open — through the same resolution the engine uses.

    It was composed here by hand as `home/data/gfso.db`, which ignores `GFSO_DB_PATH` and
    `GFSO_DATA_DIR`; measured with a `GFSO_DB_PATH` on another drive, doctor named the home path
    while the server died on the real one. A diagnostic that composes its own answer is the class
    this module exists to close.
    """
    return str(_config_db_path())


def _home_report() -> tuple[bool, str, Path]:
    home, data = _config.home(), _config.data_dir()
    why = ("GFSO_HOME" if os.environ.get("GFSO_HOME") else
           "a source checkout — state stays in the tree" if (home / "pyproject.toml").exists() else
           "the default for an installed package")
    try:
        data.mkdir(parents=True, exist_ok=True)
        probe = data / ".writable"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
        return True, f"{home}  ({why})", home
    except OSError as ex:
        return False, f"{home}  ({why}) — NOT WRITABLE: {ex}", home


def _print_report(serverctl, home_line, assets_line, port_line, claude_line, reg_line,
                  live_notes, live, has_claude, home, script, where=()) -> None:
    """Print what this installation IS — one aligned row per fact.

    `doctor` does two things: it establishes the facts (home, assets, port, CLI, registration,
    what the live server is serving) and it prints them. The printing is the part a bug report
    carries, so it is its own function and reads as the report it is."""
    rows = [
        ("gfso", f"{__version__}   (canon v4.1 is a separate line and is not this number)"),
        ("python", f"{platform.python_version()}  {sys.executable}"),
        ("executable", f"{script}" + ("" if script.exists() else "   MISSING")),
        ("platform", f"{platform.system()} {platform.release()}"),
        ("state home", home_line),
        ("database", _database_path()),
        ("address", f"{serverctl.BASE}  — {port_line}"),
        ("live server", "; ".join(live_notes) if live_notes else
         ("matches this installation" if live else "none running")),
        ("assets", assets_line),
        ("claude CLI", claude_line if has_claude else f"NOT USABLE — {claude_line}"),
        ("agent door", reg_line),
        *where,
    ]
    width = max(len(k) for k, _ in rows)
    print("gfso doctor")
    for key, value in rows:
        print(f"  {key.ljust(width)}  {value}")


def _live_server_report(serverctl, home) -> tuple[dict, list[str], list[str]]:
    """What the LIVE server is, when it is not what this installation would start.

    Not the same question as "what would this process do": a server started from a different
    installation serves a different database, and a diagnostic that prints its own paths as if they
    were the server's asserts a lie with a straight face. Returns (runtime, the notes, the drift line).
    """
    live = serverctl.runtime() or {}
    notes: list[str] = []
    if not live:
        return live, notes, []
    if live.get("version") and live["version"] != __version__:
        notes.append(f"it is version {live['version']}, this is {__version__}")
    if live.get("home") and Path(live["home"]) != home:
        notes.append(f"its state home is {live['home']}, not this one")
    if live.get("code_version") and live["code_version"] != serverctl.source_fingerprint():
        notes.append("it is running older code than is installed — `gfso up` reconciles it")
    if live.get("with_mcp") is False:
        notes.append("it has NO agent door mounted — agent sessions will not reach it")
    if not notes:
        return live, notes, []
    # DRIFT IS NOT A BLOCK. A server running older code answers every verb — the product works — and
    # calling that "blocking" made a first-time user believe nothing would work and reach for
    # `gfso up`, which restarts a server that may be carrying someone else's live runs (measured
    # 2026-08-21: "I was wrong — everything worked"). What STOPS the product and what is merely out
    # of date are two different lines.
    return live, notes, ["the running server is not this installation (" + "; ".join(notes)
                         + "). Everything still works; `gfso up` reconciles it, and refuses while "
                           "another session's run is in flight"]


#: whose acts the things a doctor finds left are: it reads and changes nothing, and an agent reading it is told so —
#: sent by doctor to `gfso setup`, a client changed the person's machine on its own (inchat_vs_bare_1205 L10)
WHOSE = ("What is left changes this machine, so it is done on the person's word alone: where his own words asked to "
         f"install or set up gfso (or Docker), run it (`gfso setup {BY_THE_PERSON}`); otherwise tell him what and why, "
         "and run nothing of it — this report is no one's word.")


def doctor() -> int:
    """Print the state of this installation; exit non-zero if something blocks work."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass  # a non-console host has nothing to reconfigure — the report below prints either way

    blocking: list[str] = []
    drift: list[str] = []      # true, and in nobody's way
    home_ok, home_line, home = _home_report()
    assets_ok, assets_line = _assets_ok()
    # …the questions that wait on another program, asked at once: one after another they summed to a doctor's seconds
    with ThreadPoolExecutor(5) as pool:
        asked = [pool.submit(f) for f in (port_state, claude_cli, mcp_registered, _execution_report, validator_python_row)]
    (port, port_line), (has_claude, claude_line), (registered, reg_line), (where, unrun), (validator, unvalidatable) = (
        f.result() for f in asked)

    if not home_ok:
        blocking.append("state directory is not writable")
    if not assets_ok:
        blocking.append("runtime assets are missing from the installation")
    if port == "foreign":
        blocking.append("the address is held by something that is not gfso")

    script = console_script()
    if not script.exists():
        blocking.append("the gfso executable is not where this installation says it is")

    where, blocking = [*where, validator], blocking + unrun + unvalidatable

    live, live_notes, live_drift = _live_server_report(serverctl, home)
    drift += live_drift
    drift += [n for n in [updates.newer()] if n]

    _print_report(serverctl, home_line, assets_line, port_line, claude_line, reg_line,
                  live_notes, live, has_claude, home, script, where)

    if not has_claude:
        print("\nThe engine, the UI, the gate and `gfso demo human_only` work without any model.")
        print("What needs the Claude Code CLI: auto_decompose, review_decomposition,")
        print("validate_result, and delegation to agent executors.")
    if drift:
        print("\nout of date (not blocking): " + "; ".join(drift))
    if blocking:
        print("\nblocking: " + "; ".join(blocking))
    left = [*blocking, *([] if has_claude else ["the Claude Code CLI"]),
            *([f"the agent door ({SETUP_IS_THEIRS})"] if reg_line.startswith("not registered") else
              [f"the agent door ({reg_line.rpartition(': ')[2]})"] if SHADOW in reg_line else []),
            *([] if local_word() or credentials.held() else ["a credential (`gfso credential claude --sign-in`)"])]
    if left:
        print(f"\n{WHOSE}")
    print("\n" + (f"{len(left)} thing{'s' * (len(left) > 1)} left: " + "; ".join(left) if left else "ready"))
    if reg_line.startswith("not registered"):
        print(JUST_INSTALLED)
    return 1 if blocking else 0


def desktop_config_path() -> Path | None:
    """Where Claude Desktop keeps its configuration on this platform, if it is installed here."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "Claude"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "Claude"
    else:
        base = Path.home() / ".config" / "Claude"
    return base if base.is_dir() else None


def desktop_entry() -> dict:
    """The `mcpServers` entry Claude Desktop needs for this installation.

    `GFSO_HOME` is named outright because Desktop starts its servers in a directory of its own
    choosing, and the command is the absolute console script because Desktop resolves no PATH of
    ours. Built as a dict and rendered by a JSON encoder — interpolated by hand, a Windows path is
    not JSON, and the block offered for pasting could not be parsed by the application it was for.
    """
    # …and the client kind outright: Desktop's own name at `initialize` is unrecorded, and its gfso verbs are all it has
    env = {"GFSO_HOME": str(_config.home()), "GFSO_CLIENT": "chat"}
    if url := _door_url():
        # Desktop inherits no shell environment, so an address that is not the default has to be
        # written into the entry or its `gfso connect` would go on talking to :8000.
        env["GFSO_SHARED_URL"] = url
    return {"command": str(console_script()), "args": ["connect"], "env": env}


def _door_url() -> str:
    """The address a door's entry must name; empty on the default."""
    return os.environ.get("GFSO_SHARED_URL", "")


def console_script() -> Path:
    """The absolute path of THIS installation's `gfso` executable.

    THIS installation's, not whatever the PATH happens to resolve. Two wrong answers were measured
    on the way here: `Path(sys.executable).parent / "gfso"` names a file that does not exist outside
    a virtualenv (on conda, a python.org install or `pip install --user`, scripts live in a separate
    directory), and `shutil.which` names a DIFFERENT installation whenever one is earlier on PATH —
    it reported the development copy while running from a freshly installed venv. Claude Desktop,
    handed either, starts a server that is not this one, or none at all.

    So: this interpreter's own scripts directory, and `which` only as the fallback for an
    installation whose layout `sysconfig` does not describe.
    """
    name = "gfso.exe" if sys.platform == "win32" else "gfso"
    mine = Path(sysconfig.get_path("scripts")) / name
    if mine.exists():
        return mine
    found = shutil.which("gfso")
    return Path(found) if found else mine


def install_desktop() -> str:
    """Merge the gfso entry into `claude_desktop_config.json`, keeping a backup. Returns a report.

    This edits another application's file, so it happens only when asked for by name
    (`gfso setup --desktop`): the existing configuration is read, only the `mcpServers.gfso` key is
    touched, and the previous file is kept beside it as `.gfso-backup`. Claude Desktop reads the
    file at start, so it has to be restarted afterwards.
    """
    base = desktop_config_path()
    if base is None:
        return "Claude Desktop does not appear to be installed for this user — nothing written."
    path = base / "claude_desktop_config.json"
    try:
        current = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(current, dict):
            return f"{path} does not contain a JSON object — left untouched."
    except (OSError, ValueError) as ex:
        return f"{path} could not be read ({ex}) — left untouched."
    entry = desktop_entry()
    if current.get("mcpServers", {}).get("gfso") == entry:
        return f"Claude Desktop: already configured ({path})."
    if path.exists():
        # The FIRST backup is the one worth having — it is the file as the user wrote it. Overwriting
        # it on every later run would mean a second `--desktop` (after gfso had already edited the
        # file once) replaces the user's original with our own output, and the restore instruction in
        # the README then restores nothing.
        backup = base / "claude_desktop_config.json.gfso-backup"
        if not backup.exists():
            backup.write_bytes(path.read_bytes())
    current.setdefault("mcpServers", {})["gfso"] = entry
    _config.write_atomic(path, json.dumps(current, indent=2))
    return (f"Claude Desktop: written to {path} (previous file kept as "
            f"claude_desktop_config.json.gfso-backup). Restart Desktop to load it.")


#: How Docker is installed where it is not: the command an agent runs for the person on his word — he asked to install
#: gfso or Docker —, the person confirming the installer's own prompt (the author: «сам ставит докер»; an installer asks
#: for an administrator and its licence on first start). Never on a tool's prompt alone (inchat_vs_bare_1205 L10).
DOCKER_DOCS = "https://docs.docker.com/get-docker/"
DOCKER_INSTALL = {"win32": "`winget install -e --id Docker.DockerDesktop --source winget --accept-source-agreements --accept-package-agreements` (minutes, behind the installer's administrator prompt), then start Docker Desktop once and accept it",
                  "darwin": "Docker Desktop from https://docs.docker.com/desktop/setup/install/mac-install/, then open it once and accept it"}


#: the longest one `gfso setup` step waits: an agent's shell call ends at about two minutes, and a setup cut there by its
#: caller looked failed while its step ran on (a tester's install note, 2026-11-13). A longer step goes on detached and
#: the next `gfso setup` picks it up where it stands.
STEP_WAIT_S = 40          # two of them (Docker's start, the image) and the rest of setup stay under the call


def start_docker(wait_s: int = STEP_WAIT_S) -> bool:
    """Start an installed Docker Desktop whose daemon is down, waiting for it: a fresh client stopped there and handed
    the person a step a command does (measured, 2026-11-08). Docker Engine on Linux starts under `sudo`: not here."""
    exe = shutil.which("docker")
    if exe is None or sys.platform not in ("win32", "darwin"):
        return False
    if not windows_allowed():
        # …said as so: told «starting», a fresh client told the person a start was tried and failed (s24g1)
        print("Docker: its daemon does not answer; Docker Desktop is not started from here (no windows on this machine)",
              flush=True)
        return docker_state()[0]
    print(f"Docker: its daemon does not answer; starting Docker Desktop (up to {wait_s} s)…", flush=True)
    try:
        app([exe, "desktop", "start", "--timeout", str(wait_s)], wait_s + 30)
    # a Docker with no `desktop` command or a start that hangs: the state below says what is so
    except Exception:
        pass
    return docker_state()[0]


def validator_python_row() -> tuple[tuple[str, str], list[str]]:
    """Which interpreter a validator's commands on this host start with (`hostpython._base_python`): (the row, blocking)."""
    if d := _config.validator_python():
        if not Path(d).is_file():
            return ("validator python", d + "   NOT THERE — every copy validated on this host is refused"), \
                [f"the declared validator python {d} is not there"]
        # …a copy lent as a validated copy is, its own packages seen there: a file there that makes no environment, or one
        # whose packages the copy does not see, serves no validator all the same
        if why := cannot_serve(LocalExecution()):
            return ("validator python", f"{d}   CANNOT SERVE — every copy validated on this host is refused"), [why]
        return ("validator python", d), []
    return ("validator python", f"none declared — whatever `python` the console that raises the server finds (this one's: "
                            f"{path_python()}); the person's `gfso setup` declares it"), \
        ["no validator python declared: validators on this host run on the python of whichever console raised the server — "
         "the person's `gfso setup` declares one"]


def declare_validator_python() -> str:
    """Declare, where none is, the interpreter this console finds as `python` as the one every validator on this host runs
    on (`config.VALIDATOR_PYTHON`): the person's own, chosen once by the installation, never the PATH of whichever console
    raises the shared server later (2026-11-26). One it finds no file of is not declared."""
    if d := _config.validator_python():
        return f"validators on this host run on {d} (declared)"
    if not Path(py := path_python()).is_file():
        return f"no validator python declared: `python` here is {py!r}, no file — {_config.VALIDATOR_PYTHON} in " \
               f"{serverctl.declared_path()} names one"
    serverctl.declare(_config.VALIDATOR_PYTHON, py)
    return (f"validators on this host run on {py}: the python this console finds, now declared for this installation "
            f"({_config.VALIDATOR_PYTHON} in {serverctl.declared_path()}; change it there)")


def install_execution() -> str:
    """The container delegated work runs in: Docker required, the agent image built, the execution "default" declared.
    Docker is part of the installation (the author, 2026-10-30): without it nothing unattended runs."""
    ok, line = docker_state()
    if not ok and shutil.which("docker") and start_docker():
        ok, line = docker_state()
    if not ok:
        return (f"Docker: {line}. Delegated work will not start until it runs; then `gfso setup` again. "
                "(the person can allow it on this host instead from the page's projects list, unisolated.)")
    tag = agent_image()
    if not image_present(tag) and (left := image_built_detached(tag)):
        return left
    # …and after the declaration moved to it: the image it replaced is named by nothing now, and goes
    return f"agent image: {tag}; " + "; ".join(s for s in (declare_default(tag), drop_replaced_images(tag),
                                                            bound_build_cache()) if s)


def image_built_detached(tag: str, wait_s: float = STEP_WAIT_S, spawn=None, present=image_present) -> str:
    """The agent image built by a process of its own, which outlives this setup: waited on for `wait_s`, then left to
    run — '' once the image is there, else what to do. A build already running (its log still growing) is waited on,
    never started twice; one that ended without the image is said, with its last line, and started again."""
    log = _config.data_dir() / "image-build.log"
    running = log.is_file() and time.time() - log.stat().st_mtime < 120
    ended = "" if running or not log.is_file() else (log.read_text("utf-8", "replace").strip().splitlines()[-1:] or [""])[0]
    if not running:
        print(f"agent image: building {tag} (once per version; a few minutes), in a process of its own…", flush=True)
        (spawn or _spawn_build)(tag, log)
    end = time.monotonic() + wait_s
    while time.monotonic() < end:
        if present(tag):
            return ""
        time.sleep(min(3.0, max(0.0, end - time.monotonic())))
    return (f"agent image: still building {tag} in the background (its log: {log})"
            + (f"; the last build ended: {ended[:200]}" if ended else "")
            + ". Run `gfso setup` again: it waits on that build, it does not start another")


def _spawn_build(tag: str, log: Path) -> None:
    """`build_image` in a detached process writing `log`: a step longer than the caller's shell call."""
    children.detached([sys.executable, "-I", "-c", "import sys; from gfso.doctor import build_image; "
                       "ok, said = build_image(sys.argv[1]); print(said, flush=True); sys.exit(0 if ok else 1)", tag],
                      open(log, "w", encoding="utf-8"))


def _register_door(exe: str) -> bool:
    """Register the agent door for this user, naming this installation; whether a new session has it."""
    # --scope user, deliberately. `claude mcp add` defaults to the project the caller stands
    # in, and this door is not a property of one repository: registered locally, it is
    # invisible from every other directory — measured, while a `claude mcp list` run inside
    # the source tree reported it connected.
    # ASKED BY ADDING, never by `mcp list`: the list names no scope, so a local entry read as this
    # one and no user's was added; the add refuses only that scope's own entry, and starts no server.
    # The ABSOLUTE console script, not the bare name: a user-scoped registration is used
    # from every directory and from clients that do not share this PATH — `pip install
    # --user` on Windows puts Scripts\ off PATH entirely, and a venv the user later leaves
    # takes the name with it. The entry would then name a command that does not resolve,
    # and the session would simply have no gfso tools, silently.
    # …a server on another address is told by the entry: a client started without the variable would go to the default
    url = _door_url()
    add = [exe, "mcp", "add", "--scope", "user", "gfso", *(["-e", f"GFSO_SHARED_URL={url}"] if url else []), "--",
           str(console_script()), "connect"]
    out = children.run(add, text=True, encoding="utf-8", errors="replace", timeout=120)
    door = out.returncode == 0 or "already exists" in out.stdout + out.stderr
    print("agent door: " + ("registered for your user, so it is there in every directory"
                            if out.returncode == 0 else
                            "already registered for your user" if door else
                            f"could not register ({out.stderr.strip()[:200]}); "
                            f"run `claude mcp add --scope user gfso -- "
                            f"{console_script()} connect` yourself"))
    scope, command, env = _door_entry(exe) if door else ("", "", {})
    if not command or (_same_path(command, console_script()) and (not url or env.get("GFSO_SHARED_URL") == url)):
        return door
    where = scope.split()[0].lower()
    if where != "user":
        print(f"agent door: in this directory its own entry goes first and starts {command}, {SHADOW}: "
              f"`claude mcp remove gfso -s {where}` to use yours here")
        return False      # …a session started here has another installation's tools: no restart to tell the person
    # …this command means this installation, on this address: a person's check would run on the old one. What else the
    # person set on the entry stays
    keep = {**env, **({"GFSO_SHARED_URL": url} if url else {})}
    again = ["mcp", "add", "--scope", "user", "gfso", *[x for k, v in keep.items() for x in ("-e", f"{k}={v}")], "--",
             str(console_script()), "connect"]
    children.run([exe, "mcp", "remove", "gfso", "-s", "user"], timeout=120)
    door = children.run([exe, *again], timeout=120).returncode == 0
    print(f"agent door: it started {command}; " + ("it now starts this installation" if door else
          f"it could not be registered again, and has no entry now: `claude {' '.join(again)}`"))
    return door


def throwaway(prefix: str) -> str | None:
    """`pipx` or `uv` when this interpreter is one of their throwaway environments (`pipx run`, `uvx`), else None."""
    parts = [p.lower() for p in PureWindowsPath(prefix).parts]   # either separator, whatever the host
    if ".cache" in parts and "pipx" in " ".join(parts):
        return "pipx"
    return "uv" if "archive-v0" in parts else None


def stay(tool: str, desktop: bool, run=None) -> int:
    """ONE COMMAND INSTALLS AND SETS UP: `pipx run gfso setup` (or `uvx gfso setup`) installs this release to stay with
    the same tool, then runs the installed `gfso setup` — the agent door must name an executable that outlives the
    throwaway environment. The author, 2026-11-13: «должно ставиться одной командой … вне ведения инструкцией»."""
    spec, run = install_spec(__version__), run or children.run
    if tool == "pipx":
        got = run(["pipx", "install", "--force", spec], timeout=None, shown=True)
        bins = run(["pipx", "environment", "--value", "PIPX_BIN_DIR"], timeout=60, text=True)
    else:
        got = run(["uv", "tool", "install", "--force", spec], timeout=None, shown=True)
        bins = run(["uv", "tool", "dir", "--bin"], timeout=60, text=True)
    if got.returncode != 0:
        print(f"gfso setup: `{tool}` could not install {spec} to stay — `{tool} install gfso`, then `gfso setup`")
        return got.returncode or 1
    bin_dir = bins.stdout.strip()
    # …AND THE BARE NAME RESOLVES: both tools put their bin dir off a fresh PATH, and every next line setup prints says
    # `gfso …` (rehearsed clean: «gfso: not found»). The tool's own fix for new shells, and this setup's own PATH now.
    run(["pipx", "ensurepath"] if tool == "pipx" else ["uv", "tool", "update-shell"], timeout=None, shown=True)
    exe = Path(bin_dir) / ("gfso.exe" if sys.platform == "win32" else "gfso")
    # …past the gate already (`cli`): the person ran this one
    return run([str(exe), "setup", BY_THE_PERSON, *(["--desktop"] if desktop else [])], timeout=None, shown=True,
               env=_config.child_env(PATH=bin_dir + os.pathsep + _config.child_env().get("PATH", ""))).returncode


def setup(desktop: bool = False) -> int:
    """Register the agent door, bring the one server up, open the UI, then report. Idempotent."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass  # as in `doctor`: nothing to reconfigure is not a failed setup
    if tool := throwaway(sys.prefix):
        return stay(tool, desktop)

    port, port_line = port_state()
    if port == "foreign":                      # refuse rather than spend two minutes proving it
        print(f"gfso setup: {port_line}")
        return 1

    exe, door = shutil.which("claude"), False
    if exe is None:
        print("Claude Code CLI not found, so the agent door was not registered. After installing it:")
        print(f"  claude mcp add --scope user gfso -- {console_script()} connect")
    else:
        door = _register_door(exe)

    # Claude Desktop is a separate application with a configuration file of its own, so it is
    # written ONLY when named: `--desktop`. Offered with its JSON, a fresh client wrote the person's real file unasked
    # (e2e1, 2026-11-09), so the offer is one line.
    if desktop:
        print("\n" + install_desktop())
    elif desktop_config_path() is not None:
        print("\nClaude Desktop not touched; `gfso setup --desktop` only if the person names it.")

    print("\n" + install_execution())
    print(declare_validator_python())

    # LEFT: `gfso.mcp.connect` imports the third-party `mcp` SDK at module level, and doctor is
    # the command that must still run on an installation where that dependency is missing.
    from gfso.mcp.connect import ensure_correct
    ensure_correct()
    print(f"\nThe UI is at {serverctl.BASE} — the same graphs, whichever door you came in by.")
    try:
        open_outside(serverctl.BASE)
    # the UI address is printed above; a box with no browser to open is a missing convenience, not a
    # broken install
    except Exception:
        pass
    print()
    code = doctor()
    # …said as what is left, not as done: told "installed", a fresh client stopped before setup, and after it handed the
    # person steps the person had to ask for (11-08). In one list under "tell the person", the commands went to the person too (11-09)
    held = credentials.held()
    do_now = [*([f"what `gfso doctor` names above as blocking, on the person's word, then `gfso setup {BY_THE_PERSON}` "
                 "again"] if code != 0 else []),
              *([] if held else ["the person runs `gfso credential claude --sign-in` themselves (in the chat: `! gfso credential claude "
                                 "--sign-in`): it opens a window (it may open behind this one) where they sign in and paste the token, "
                                 "never in the chat; you wait on `gfso credential claude --wait`, again until it is held"]),
              "`gfso demo human_only`: a look that spends no model (the gate refusing a PASS that reads no check, and "
              "the executor's own PASS landing over another's per-criterion record)"]
    if door and code == 0:
        print("\nWhat it is: a task said in words becomes a plan whose checks are fixed before the work; agents in Docker "
              "carry it out unattended, a verdict at every seam is signed by someone other than the executor, and the result comes as a "
              "branch, the person's own untouched. Its tools explain the rest.")
    print("\nDo now yourself, without asking:\n" + "\n".join(f"- {x}" for x in do_now))
    if door:                     # …a client reads its servers at its start: a session already open has no gfso tools
        # …measured: an open session never gets the tools, even by `/mcp`; left to itself a client did the task through
        # `gfso run` here, no container, no branch (11-09). `claude -c` continues the conversation and has them.
        print("\nTell the person:\n- Two commands, one after the other: `/exit`, then `claude -c`. An open session has no gfso "
              "tools; the continued one does.\nThen stop: a task the person asked gfso to do is not done in this session — not by "
              "hand, not through `gfso run`; it is done with those tools after the restart, and said so to the person now.")
    if code == 0 and held:
        print("\nInstalled.")
    return code


def what_for() -> str:
    """Why gfso asks for the token at all, said before it is asked (the author: «ничего не написано куда идет токен что
    это вообще для gfso»)."""
    return ("What it is for: gfso's model calls — its agents working unattended in Docker, its planner on this machine — "
            "never use your own Claude login; they reach Claude through this token, on your subscription's usage, as "
            "Claude Code does.")


def kept_where() -> str:
    """What the person is told of the token they hand over: where it lies, what reads it, how it goes."""
    return (f"gfso keeps the token in {credentials.where()}, readable by you alone. Only the claude processes gfso starts "
            f"on this machine and each project's model door use it, to call {headless.UPSTREAM}; no agent's container is given it. "
            f"`gfso credential {headless.PROVIDER} --remove` deletes it.")


def sign_in(gfso_cmd: str) -> bool:
    """Open a window of its own where the person signs in and carries the subscription's token across: started from an
    agent's tool, `claude setup-token` prints nothing to a pipe (measured, 2026-11-08), and its token must not pass the
    chat (the author: «почему это не может инициировать агент?»; «чтобы не складывалось впечатление что gfso ворует
    токены»). The window runs one gfso command, `sign_in_here`, so no shell text is generated per system; this returns
    at once, an agent's call bounded below the person's pace. Linux: no window to open — the caller says the steps."""
    here = [str(gfso_cmd), "credential", headless.PROVIDER, "--sign-in-here"]
    if sys.platform == "win32":
        return console(here)
    if sys.platform == "darwin":            # …waited for: a refused Automation permission opens no window
        line = " ".join(shlex.quote(x) for x in here)
        script = f'tell application "Terminal" to do script {json.dumps(line, ensure_ascii=False)}'
        return app(["osascript", "-e", script, "-e", 'tell application "Terminal" to activate'], 60)
    return False


#: under a client's own limit on one command (two minutes by default), so `--wait` always answers it
WAIT_S = 100


def wait_signed_in(provider: str, every_s: float = 2.0) -> bool:
    """Until `provider` holds a credential, at most WAIT_S: `--sign-in` returns at once, and the agent then waited for the
    person to say "done" (fresh client, 2026-11-09), though the window writes the one store this reads."""
    end = time.monotonic() + WAIT_S
    while credentials.get(provider) is None:
        if time.monotonic() >= end:
            return False
        time.sleep(every_s)
    return True


def sign_in_here(claude_cmd: str = "claude", attempts: int = 3) -> int:
    """The window's side: Claude's own `claude setup-token` in this terminal, then the paste at a hidden prompt, each
    step said where it is taken (the author: «токен получил а дальше не понятно что»; «может я дважды скопировал»)."""
    print(what_for() + "\n\nStep 1 of 2: sign in to Claude in the browser that opens.\n", flush=True)
    # …a sign-in that did not finish leaves no token to paste: said here, the window kept open to be read
    try:
        signed = children.run([shutil.which(claude_cmd) or claude_cmd, "setup-token"], timeout=None,
                              shown=True).returncode == 0
    except OSError as ex:
        print(f"Claude Code could not be started here ({ex}).")
        signed = False
    if not signed:
        input("The sign-in did not finish, so nothing was kept. Press Enter to close, and ask your agent again.")
        return 1
    print("\nStep 2 of 2: copy the token shown above (it starts with sk-ant-oat) and paste it below, then press Enter. "
          "Nothing appears as you paste.", flush=True)
    for _ in range(attempts):
        value = getpass.getpass("token: ").strip()
        try:
            registry.set_credential(headless.PROVIDER, "token", value)
        except ValueError as ex:
            print(ex, flush=True)
            continue
        print(f"\nDone: {registry.shown(value)}. {kept_where()}\nClose this window and go back to your chat; your agent sees this by itself.")
        input("Press Enter to close.")
        return 0
    input("Nothing was kept. Press Enter to close, and ask your agent to open the window again.")
    return 1


