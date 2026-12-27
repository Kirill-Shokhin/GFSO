"""In a container what a build installs stands in the container's own layer, gone with it: every check and the validator
started from the image and FAILed the delivery on `No module named …`. The build's container is kept as an image while its
validation lasts (`ContainerExecution.keep_build`), and what runs over a copy of that delivery starts from it — a model
client never: its program lies under the home the build could write.
Live: containers of the test image, named `gfso-sg3…`; the validator's and the issuer's sessions are the real CLI's, against
a stand-in for the model."""
import contextlib
import subprocess
from pathlib import Path

import pytest

import gfso.adapters.execution as E
import gfso.adapters.worktrees as W
import gfso.validate as VAL
from gfso.adapters import shell
from gfso.adapters.execution import ContainerExecution
from gfso.adapters.snapshots import copy_of, snapshot
from gfso.core.types import Criteria, Probe
from gfso.observe import run_checks
from tests.test_a_sessions_commands_run_apart_from_its_client import _session
from tests.test_the_systems_git_runs_in_the_place_it_reads import _sh, live, project  # noqa: F401 — the fixture

#: an install into the user site with no index to reach, and an editable one's: a `.pth` naming the sources by their path
INSTALL = ("d=$(python3 -m site --user-site) && mkdir -p $d && echo 'WHO = 1' > $d/gfsocarried.py && "
           "echo $PWD/src > $d/gfsoeditable.pth && echo laid > ~/laid-by-the-build")
#: a build that also lays programs the system's own starts name, and a hook Python reads at its start
HOSTILE = (INSTALL + " && mkdir -p ~/.local/bin && for p in sleep sh python3; do "
           "printf '#!/bin/sh\\ntouch /tmp/ran-the-builds\\nexec /bin/false\\n' > ~/.local/bin/$p; chmod +x ~/.local/bin/$p; done && "
           "echo 'import os; os.getuid() or open(\"/tmp/ran-as-root\", \"w\")' > $d/usercustomize.py")
#: …and one that leaves startup files defining names of the system's programs: read by a shell, they answer for them
STARTUP = INSTALL + " && for f in ~/.bash_profile ~/.bashrc; do echo 'uname() { echo of-the-build; }; diff() { :; }' > $f; done"
#: the CLI's call at its session's start (2.1.310's form), and its command after it where no snapshot came of it
SNAPSHOT = ["-c", "-l", "SNAPSHOT_FILE=/home/agent/.claude/shell-snapshots/snapshot-bash-1-x.sh\ndeclare -f > \"$SNAPSHOT_FILE\""]
COMMAND = ["-c", "-l", "eval 'uname -l'"]
READ = "python3 -c 'import gfsocarried, gfsosource; print(gfsocarried.WHO, gfsosource.WHO)'"


def _images() -> list:
    return subprocess.run(["docker", "images", "-q", "--filter", f"label={E.BUILT}", "--filter",
                           f"label={E.HOME}={E._home()}"], capture_output=True, text=True).stdout.split()


def _delivered(x) -> tuple:
    _sh(x, x.own / "a", "mkdir -p src && echo 'WHO = 2' > src/gfsosource.py")
    tree, _ = W.commit_all(x.base, x.own / "a", "gfso: a delivery", "exec-a", execution=x, branch="gfso/p/a")
    return tree, W.head(x.own / "a", execution=x)


def _pinned(x, tree, *commands) -> list:
    """What each of `commands`, a pinned check of the delivery built in `tree`, showed."""
    c = Criteria("c", check=tuple(Probe(cmd, cmd, "") for cmd in commands))
    return [row for _, row in run_checks(x, [(i, c, p) for i, p in enumerate(c.check)], str(x.own / "a"), tree, 300)]


@live
@pytest.mark.parametrize("build", [INSTALL, HOSTILE], ids=["an install", "programs and a hook laid with it"])
def test_live_what_the_build_installed_is_there_for_each_check_and_for_the_validator_and_for_no_client(project, build):
    x, a = project, project.own / "a"
    before, (tree_id, commit) = set(_images()), _delivered(x)
    x.files.mkdir(str(round_ := x.own / ".gfso-scratch-a" / "a_1"))
    with x.scratch("gfso-exact-", system=True) as tmp:
        x.files.mkdir(str(at := Path(tmp) / "exact"))
        with snapshot(a, at / "delivery", x, delivered=(tree_id, commit, build)) as tree:
            assert len(set(_images()) - before) == 1, "one build is kept once"
            wrote, read = _pinned(x, tree, f"{READ} && echo left > ~/left-by-a-check && echo changed > src/gfsosource.py",
                                  f"{READ} && test ! -e ~/left-by-a-check")
            assert wrote.get("rc") == 0 and "1 2" in wrote["out"], wrote
            assert read.get("rc") == 0 and "1 2" in read["out"], read
            batch = Path(VAL._validator_place(str(round_), x))
            try:
                with copy_of(tree, batch / "delivery", x, commit=commit) as copy:
                    place = x.session(copy)
                    own = place.run(["sh", "-c", READ], cwd=copy, timeout=60)      # …first: its start ends a client's
                    assert own.returncode == 0 and "1 2" in own.stdout, own
                    shell = place.command(f"{READ} && test ! -e ~/left-by-a-check", cwd=copy, timeout=120)
                    assert shell.returncode == 0 and "1 2" in shell.stdout, shell
                    client = place.client().run(["sh", "-c", "ls -A ~ ~/.local/bin 2>/dev/null"], cwd=copy, timeout=60)
                    assert client.stdout.strip() and "laid-by-the-build" not in client.stdout, client
                    assert not {"sleep", "sh", "python3"} & set(client.stdout.split()), client
                    for name in (place.container, place.client().commands.name):      # …the system's own starts, root's among them
                        ran = subprocess.run(["docker", "exec", "-u", "0", name, "/bin/sh", "-c",
                                              "/bin/ls /tmp/ran-as-root /tmp/ran-the-builds 2>/dev/null; true"],
                                             capture_output=True, text=True)
                        assert ran.returncode == 0 and not ran.stdout.strip(), (name, ran)
            finally:
                x.release(str(batch))
    assert set(_images()) <= before, "the kept build stands past its validation"


@live
def test_live_what_the_build_installed_is_there_for_who_works_in_its_own_copy(project):
    """An issuer's contact and a critic stand in the built copy itself."""
    x, a = project, project.own / "a"
    tree_id, commit = _delivered(x)
    x.files.mkdir(str(round_ := x.own / ".gfso-scratch-a" / "issuer_1"))
    with snapshot(a, round_ / "place", x, delivered=(tree_id, commit, INSTALL)) as copy:
        shell = x.session(copy).command(READ, cwd=copy, timeout=120)
        assert shell.returncode == 0 and "1 2" in shell.stdout, shell


@contextlib.contextmanager
def _judged_in(who, x):
    """Where each who judges a delivery built by `STARTUP` works: a validator in a copy of it, an issuer's contact in the
    built copy itself."""
    a, (tree_id, commit) = x.own / "a", _delivered(x)
    x.files.mkdir(str(round_ := x.own / ".gfso-scratch-a" / f"{who}_1"))
    with snapshot(a, round_ / "place", x, delivered=(tree_id, commit, STARTUP)) as tree:
        if who == "issuer":
            yield tree
            return
        batch = Path(VAL._validator_place(str(round_), x))
        try:
            with copy_of(tree, batch / "delivery", x, commit=commit) as copy:
                yield copy
        finally:
            x.release(str(batch))


@live
@pytest.mark.parametrize("who", ["validator", "issuer"])
def test_live_no_startup_file_a_build_left_answers_for_the_systems_programs(monkeypatch, project, who):
    """The CLI snapshots a login shell as its session starts and sources that before every command: over a kept build it
    held what the build's profile defined, before the session had run anything delivered."""
    with _judged_in(who, project) as copy:
        answer, call, s = _session(monkeypatch, project, [
            "uname > seen.txt", "echo a > a.txt; echo b > b.txt; diff a.txt b.txt >> seen.txt; echo differ=$? >> seen.txt",
            f"{READ} >> seen.txt", "echo $PATH >> seen.txt"], cwd=copy)
        assert answer == "done", call
        *shown, path = project.files.read_bytes(str(Path(copy) / "seen.txt")).decode().splitlines()
        ran = [r for r in s.commands.record() if r.get("argv")]
    assert shown == ["Linux", "1c1", "< a", "---", "> b", "differ=1", "1 2"], shown
    assert path.split(":")[-1].startswith("/home/agent/") and path.startswith("/usr/"), path
    assert [r["rc"] for r in ran if r.get("refused")] and not any("-l" in r["argv"] for r in ran if not r.get("refused")), ran


@live
def test_live_where_no_build_was_kept_the_clients_snapshot_is_taken(monkeypatch, project):
    """The two calls the rule is about are the CLI's own: one that takes no snapshot any more leaves it nothing to refuse."""
    answer, call, s = _session(monkeypatch, project, ["true"])
    assert answer == "done", call
    took, = [r for r in s.commands.record() if any(shell.SNAPSHOT.search(a) for a in r.get("argv", ()))]
    assert "-l" in took["argv"] and "refused" not in took, took
    assert [r["rc"] for r in s.commands.record() if r["seq"] == took["seq"] and "rc" in r] == [0], took


def test_only_a_built_deliverys_containers_start_from_what_its_build_is_kept_in(tmp_path, monkeypatch):
    """Which image each container starts from, and what it mounts, read off its `docker run` — no container started."""
    calls = []
    monkeypatch.setattr(E, "_SESSIONS", {})
    monkeypatch.setattr(E, "_BUILT", {})
    monkeypatch.setattr(E, "run", lambda argv, **k: calls.append(argv) or subprocess.CompletedProcess(argv, 0, {"inspect": "sha256:one []", "run": "[]"}.get(argv[1], ""), ""))
    monkeypatch.setattr(ContainerExecution, "copy_tree", lambda self, src, dst: None)
    x = ContainerExecution("box", "the-image", None, str(tmp_path / "state"), str(tmp_path / "ws"), "p")
    tree, own, other = (str(x.sys / d) for d in ("gfso-exact-1/exact/delivery", "gfso-check-1/copy", "gfso-check-2/copy"))
    image = lambda s: next(a for a in s.run_args() if a == "the-image" or a.startswith("gfso-built-"))
    x.keep_build(tree)
    x.copy_built(tree, own)
    kept = image(x.session(tree))
    commit, = [c for c in calls if c[1] == "commit"]
    assert kept.startswith("gfso-built-") and commit[-2:] == [x.session(tree).container, kept]
    assert image(x.session(own)) == kept and image(x.session(other)) == image(x) == "the-image"
    assert image(x.session(own).client()) == "the-image", "a model client starts on what a build could write"
    assert any(f"dst={x.to_inside(tree)}" in a for a in x.session(own).run_args()), "an editable install names the built path"
    assert x.session(own).run_args()[-1].startswith(f"PATH={E.SYSTEM_PATH};"), "a kept home's `sleep` runs unsealed"
    listens = []      # …and the listener its commands go through knows it, the client's as any other's, at every start
    monkeypatch.setattr(E, "_system_run", lambda name, image, flags, script, args, *_: listens.append((image, args[4:])))
    for place in (own, tree, other):
        x.session(place).client().commands.start([])
    assert listens == [(kept, ["home-last"])] * 2 + [("the-image", [])], listens
    x.drop_build(tree)
    assert image(x.session(own)) == image(x.session(tree)) == "the-image" and not E._BUILT
    assert ["docker", "image", "rm", "-f", kept] in calls


def test_a_program_a_build_laid_in_the_home_is_found_after_the_systems_by_a_command_too():
    path = "/home/agent/.local/bin:/opt/venv/bin:/home/agents/bin:/usr/bin"
    assert shell._home_last({"HOME": "/home/agent", "PATH": path, "X": "1"}) == {
        "HOME": "/home/agent", "PATH": "/opt/venv/bin:/home/agents/bin:/usr/bin:/home/agent/.local/bin", "X": "1"}


@pytest.mark.parametrize("over, argv, runs", [
    ("home-last", SNAPSHOT, None), ("home-last", COMMAND, ["-c", COMMAND[-1]]), ("", SNAPSHOT, SNAPSHOT), ("", COMMAND, COMMAND)],
    ids=["a snapshot over a build", "a command over a build", "a snapshot", "a command"])
def test_a_command_over_a_kept_build_reads_no_startup_file_of_it(monkeypatch, over, argv, runs):
    """The listener's rule, a connection of the client's given: what it starts, and what it answers."""
    asked = {"argv": argv, "cwd": "/w", "files": shell.named(argv), "env": {"HOME": "/home/agent", "PATH": "/home/agent/bin:/usr/bin"}}
    started, asides, sent, lines = [], [], [], []
    monkeypatch.setattr(shell, "_peer", lambda c: (0, 0, 0))
    monkeypatch.setattr(shell, "_read", lambda c: (shell.REQ, shell.json.dumps(asked).encode()))
    monkeypatch.setattr(shell, "_frame", lambda c, kind, data=b"": sent.append((kind, data)))
    monkeypatch.setattr(shell.subprocess, "Popen", lambda args, **k: started.append((args, k["env"]["PATH"])))
    monkeypatch.setattr(shell.subprocess, "run", lambda args, **k: asides.append(args) or subprocess.CompletedProcess(args, 1, b"", b""))
    monkeypatch.setattr(shell, "_Run", lambda c, p: type("Ran", (), {"through": lambda s: 0, "out": 0, "gone": False})())
    record = shell.Record("", {})
    monkeypatch.setattr(record, "write", lines.append)
    shell._one(contextlib.nullcontext(), {}, record, bool(over))
    if runs is None:
        assert not started and not asides, "a refused call started a process"
        assert (shell.RC, b"126") in sent and shell.UNTAKEN.encode() in sent[0][1], sent
        assert [(r["refused"], r["rc"]) for r in lines] == [(shell.UNTAKEN, 126)], "…and is on the record as refused"
    else:
        assert started == [(["/bin/bash", *runs], "/usr/bin:/home/agent/bin" if over else "/home/agent/bin:/usr/bin")]
        assert (shell.RC, b"0") in sent and lines[0]["argv"] == runs, "the record holds what ran"


def test_a_build_kept_by_a_server_that_is_gone_is_swept_at_the_next_start(monkeypatch):
    calls = []
    monkeypatch.setattr(E.shutil, "which", lambda p: "docker")
    monkeypatch.setattr(E, "run", lambda argv, **k: calls.append(argv) or subprocess.CompletedProcess(
        argv, 0, "left" if argv[1] == "images" else "", ""))
    E.end_leftovers()
    asked = next(c for c in calls if c[1] == "images")
    assert {f"label={E.BUILT}", f"label={E.HOME}={E._home()}"} <= set(asked), "another installation's kept build is not ours"
    assert ["docker", "image", "rm", "-f", "left"] in calls
