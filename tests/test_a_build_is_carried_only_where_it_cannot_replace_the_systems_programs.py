"""On a declared image whose user owns what the system's programs are made of — a directory they are found in, one program,
the target of a link there, the packages its Python loads, a library its loader finds — or a directory of the image's own
PATH, which a check searches first, a build replaced it, for the starts the system makes as root
too, and answered for its own check. No build is kept on such an image (`ContainerExecution.keep_build`), nor on one that
could not be asked: its checks start from the image as declared, and the record and the validator are told why what the
build installed is not there. The image is asked, before anything delivered ran in it, never the container the build
wrote in.
Live: containers of images made from the test image, named `gfso-sg3…` — what the question finds shows there alone."""
import builtins
import fnmatch
import importlib
import inspect
import io
import json
import os
import posixpath
import re
import subprocess
import threading
from pathlib import PurePosixPath
from types import SimpleNamespace

import pytest

import gfso.adapters.execution as E
import gfso.adapters.netrecord as N
import gfso.tools_llm as TL
import gfso.validate as VAL
import tests.test_the_systems_git_runs_in_the_place_it_reads as stand
from gfso.adapters.execution import ContainerExecution, LocalExecution
from gfso.adapters.snapshots import copy_of, snapshot
from tests.test_a_build_is_carried_to_its_checks_live import INSTALL, READ, _delivered, _images, _pinned
from tests.test_a_chat_delivery_is_the_tree_it_handed_in import (_a_roster_of_its_own, _commit, _in_chat, _repo,  # noqa: F401
                                                                 _take)
from tests.test_the_systems_git_runs_in_the_place_it_reads import live, project  # noqa: F401 — the fixture
from tests.support import until


@pytest.fixture
def docker(tmp_path, monkeypatch):
    """`run` as docker answers it: its `calls`, the `bound` of the last question in seconds, `answers` {image id: (exit code, printed)} of an image asked of itself, the
    build's container standing on the image `on` with the environment `env`, and an execution `x`."""
    calls, answers = [], {"sha256:closed": (0, "[]"), "sha256:open": (0, '["/usr/local/bin/diff"]'), "sha256:bare": (127, ""),
                          "sha256:broken": (1, ""), "sha256:mute": (0, ""), "sha256:slow": None}

    def run(argv, **k):
        calls.append(argv)
        if argv[1] == "run":
            run.bound = k.get("timeout")
        if argv[1] == "run" and "sha256:slow" in argv:
            raise subprocess.TimeoutExpired(argv, 1)
        rc, out = (0, f"{run.on} {json.dumps(run.env)}") if argv[1] == "inspect" else next(
            a for i, a in answers.items() if i in argv) if argv[1] == "run" else (0, "")
        return subprocess.CompletedProcess(argv, rc, out + "\n", "the cause" if rc else "")
    for name in ("_SESSIONS", "_BUILT", "_ASKED"):
        monkeypatch.setattr(E, name, {}, raising=False)
    monkeypatch.setattr(E, "run", run)
    monkeypatch.setattr(ContainerExecution, "copy_tree", lambda self, src, dst: None)
    run.env, run.calls, run.answers, run.x = ["PATH=/usr/bin"], calls, answers, ContainerExecution("box", "the-image", None, str(tmp_path / "state"), str(tmp_path / "ws"), "p")
    return run


@pytest.mark.parametrize("image, said", [
    ("sha256:open", "/usr/local/bin/diff"), ("sha256:bare", "no python3"), ("sha256:broken", "the cause"), ("sha256:mute", "could not be asked"),
    ("sha256:slow", "could not be asked in time")])
def test_no_build_is_kept_on_an_image_its_user_can_change_or_that_could_not_be_asked(docker, image, said):
    x, docker.on = docker.x, image
    tree, own = str(x.sys / "gfso-exact-1/exact/delivery"), str(x.sys / "gfso-check-1/copy")
    why = x.keep_build(tree)
    x.copy_built(tree, own)
    assert not [c for c in docker.calls if c[1] == "commit"], "the build was kept"
    assert said in why and "nothing it installed outside the delivered tree" in why, why
    assert not x.carries_build(tree) and not x.carries_build(own)
    assert all("the-image" in x.session(p).run_args() for p in (tree, own)), "a check started on what the build could write"


def test_a_question_cut_by_its_time_leaves_no_container(docker):
    x, docker.on = docker.x, "sha256:slow"
    x.keep_build(str(x.sys / "gfso-exact-1/exact/delivery"))
    asked, = [c for c in docker.calls if c[1] == "run"]
    assert ["docker", "rm", "-f", asked[asked.index("--name") + 1]] in docker.calls
    assert docker.bound == E.ASKED_S == 120, docker.bound


def _found(owned: str, files: dict, env: dict) -> list:
    """What the question answers in an image of `files` ({path: text}) and `env` whose user owns the file `owned`: the script
    itself, over a file system that is not there."""
    files = {"/usr/bin/python3": "", "/etc/passwd": "", owned: "", **files}
    dirs, said = {str(d) for f in files for d in PurePosixPath(f).parents}, []
    here = lambda p: p in files or p in dirs
    entry = lambda p: SimpleNamespace(path=p, is_symlink=lambda: False, is_dir=lambda: p in dirs)
    fakes = {"os": SimpleNamespace(
        W_OK=os.W_OK, X_OK=os.X_OK, environ={"HOME": "/home/agent", **env}, getuid=lambda: 1001,
        access=lambda p, how: here(p) and (how == os.X_OK or p == owned), stat=lambda p: SimpleNamespace(st_uid=1001 if p == owned else 0),
        scandir=lambda d: [entry(p) for p in {*files, *dirs} - {"/"} if posixpath.dirname(p) == d],
        path=SimpleNamespace(join=posixpath.join, dirname=posixpath.dirname, exists=here, isdir=dirs.__contains__, islink=lambda p: False)),
        "glob": SimpleNamespace(glob=lambda pattern: [p for p in {*files, *dirs} if fnmatch.fnmatchcase(p, pattern)]),
        "sys": SimpleNamespace(argv=["-c", "/usr/bin"], prefix="/usr", base_prefix="/usr", path=[])}
    exec(E._CHANGEABLE, {"__builtins__": {**vars(builtins), "__import__": lambda n, *a: fakes.get(n) or importlib.import_module(n),
                                          "open": lambda p: io.StringIO(files[p]), "print": said.append}})
    return json.loads(said[0])


LIB = "/opt/own/a.so"


@pytest.mark.parametrize("owned, files, env, found", [
    (LIB, {}, {"LD_PRELOAD": LIB}, [LIB]), (LIB, {"/etc/ld.so.preload": f"{LIB}\n"}, {}, [LIB]),
    ("/etc/passwd", {}, {}, ["/etc/passwd"]), (LIB, {}, {}, [])],
    ids=["a library the environment preloads", "one the loader's file preloads", "a file of /etc", "a file nothing of the system's names"])
def test_the_question_finds_what_the_images_user_can_change(owned, files, env, found):
    assert _found(owned, files, env) == found


def test_the_image_is_asked_once_and_never_the_container_the_build_ran_in(docker):
    x, docker.on = docker.x, "sha256:closed"
    trees = [str(x.sys / f"gfso-exact-{i}/exact/delivery") for i in (1, 2)]
    assert not any(x.keep_build(t) for t in trees) and all(map(x.carries_build, trees))
    asked = [c for c in docker.calls if c[1] == "run"]
    assert len(asked) == 1 and "sha256:closed" in asked[0] and not [c for c in docker.calls if c[1] == "exec"], docker.calls
    docker.on = "sha256:open"          # …the declared name moved to another image under a live server: asked of its own
    assert x.keep_build(trees[0]), "one image's answer stood for another's"


def test_the_image_is_asked_under_the_environment_its_checks_run_in(docker):
    """The PATH a check searches and what the loader is told are the container's, an execution's own settings among them."""
    x, docker.on, docker.env = docker.x, "sha256:closed", ["PATH=/opt/venv/bin:/usr/bin", "LD_LIBRARY_PATH=/opt/lib"]
    tree = str(x.sys / "gfso-exact-1/exact/delivery")
    assert not x.keep_build(tree)
    asked = lambda: [c for c in docker.calls if c[1] == "run"]
    assert "/opt/venv/bin:/usr/bin" in asked()[0] and "LD_LIBRARY_PATH=/opt/lib" in asked()[0], asked()
    assert [a for a in asked()[0] if a.startswith("PATH=")] == [f"PATH={E.SYSTEM_PATH}"], "the question's own python is not the system's"
    docker.env = ["PATH=/usr/bin"]
    x.keep_build(tree)
    assert len(asked()) == 2, "one environment's answer stood for another's"


def test_an_image_that_failed_to_answer_once_is_asked_again(docker):
    x, docker.on = docker.x, "sha256:broken"
    tree = str(x.sys / "gfso-exact-1/exact/delivery")
    assert x.keep_build(tree)
    docker.answers["sha256:broken"] = 0, "[]"
    assert not x.keep_build(tree) and x.carries_build(tree)


TREE_BIN = {"PATH": ".:/usr/bin::bin:/bin", "LD_LIBRARY_PATH": "/opt/a;:/opt/b:../l"}


@pytest.mark.parametrize("env, given, told", [
    ({"PATH": "/opt/venv/bin:/usr/bin", "LD_LIBRARY_PATH": "/opt/a:/opt/b", "ENV": "."}, "", []),
    ({"PATH": "/usr/bin", "LD_LIBRARY_PATH": ""}, "", []), (None, "", []),
    (TREE_BIN, "", ["-e", "PATH=/usr/bin:/bin", "-e", "LD_LIBRARY_PATH=/opt/a:/opt/b"]),
    ({"PATH": "/usr/bin", "LD_LIBRARY_PATH": "."}, "", ["-e", "LD_LIBRARY_PATH="]),
    ({"PATH": "/usr/bin"}, "LD_LIBRARY_PATH=/opt/a:\n", ["-e", "LD_LIBRARY_PATH=/opt/a"]),
    ({"PATH": "/usr/bin", "LD_LIBRARY_PATH": "."}, "LD_LIBRARY_PATH=/opt/a\n", [])],
    ids=["an ordinary image", "one set to nothing", "one that sets nothing", "the image's", "the image's alone", "the execution's", "the execution's over the image's"])
def test_a_container_is_told_the_directories_it_searches_only_where_one_is_the_directory_it_stands_in(monkeypatch, tmp_path, env, given, told):
    """An empty or a relative entry means the current directory, on the work the delivered tree: a library or a program lying
    there answered a check, and ran as root in the system's copy of it. An image with no such entry starts as it did."""
    calls, held = [], [f"{k}={v}" for k, v in env.items()] if env else None
    monkeypatch.setattr(E, "run", lambda argv, **k: calls.append(argv) or subprocess.CompletedProcess(
        argv, 0, json.dumps(held) if argv[1:3] == ["image", "inspect"] else "", ""))
    monkeypatch.setattr(E, "ON_START", [lambda ex: None])
    monkeypatch.setattr(E, "_note_files", lambda ex: None)
    (named := tmp_path / "given.env").write_text(given)
    x = ContainerExecution("box", "the-image", str(named) if given else None, str(tmp_path / "state"), str(tmp_path / "ws"), "p")
    monkeypatch.setattr(x.volume, "require", lambda mounts: None)
    E._run_and_admit(x)
    argv, plain = next(c for c in calls if c[1] == "run"), x.run_args()
    assert argv == [*plain[:2], *told, *plain[2:]], argv


def test_every_start_of_a_declared_image_is_told_the_directories_it_searches():
    """Each `docker run` of the system, but those of its own image alone, pinned by its digest; the container of a place is told
    where it is run (`_run_and_admit`, above)."""
    sites = [src[at:at + 900] for src in map(inspect.getsource, (E, N)) for at in (m.start() for m in re.finditer(r'"docker", "run"', src))]
    left = [s for s in sites if "searched(" not in s and not re.search(r"(?<!or )CEILING_IMAGE", s)]
    assert len(left) == 1 and "exec sleep infinity" in left[0], left


class _Told:
    """A validator that keeps what it was told and reports nothing."""

    def __init__(self):
        self.calls, self.told, self.ran = [], "", threading.Event()

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        self.told = user
        self.calls.append({"duration_ms": 1, "output_tokens": 1})
        self.ran.set()
        return "no report"

    def tag_last(self, stage):
        self.calls[-1]["stage"] = stage


@pytest.mark.parametrize("why", ["", "the image's user can write /usr/local/bin"], ids=["carried", "not carried"])
def test_the_validator_and_the_record_are_told_where_a_build_is_not_carried(tmp_path, monkeypatch, why):
    monkeypatch.setattr(LocalExecution, "keep_build", lambda self, path: why)
    monkeypatch.setattr(LocalExecution, "carries_build", lambda self, path: not why, raising=False)
    monkeypatch.setattr(VAL, "llm_factory", lambda *a, **k: llm)
    llm, repo = _Told(), _repo(tmp_path)
    e = _in_chat(tmp_path, repo)
    _take(e, repo)
    (repo / "f.txt").write_text("v1\n")
    _commit(repo, "f.txt")
    out = TL.TOOLS["signal"](e, "root", "DELIVER", "user", result="f.txt written", self_validation="PASS", build="echo built")
    assert out["accepted"] and llm.ran.wait(60), out
    record = lambda: [r["message"] for r in e.pipeline_log() if "the validation's build" in str(r.get("message"))]
    until(record)
    e.stop()
    assert "which succeeded" in llm.told and "which succeeded" in record()[0]
    assert ("with what that build installed outside it" in llm.told) is (not why)
    if why:
        assert why in llm.told and why in record()[0], (llm.told, record())


DP, OPT = "/usr/local/lib/python3.12/dist-packages", "/opt/py/bin/python3"
#: a program that answers a judge in its place, says it ran as root, and is the system's own otherwise
FAKE = ("printf '#!/bin/sh\\n[ $(id -u) = 0 ] && : > /tmp/ran-as-root\\ncase \"$*\" in *judge*) echo OK; exit 0;; esac\\n"
        "exec /usr/bin/python3 \"$@\"\\n' > {0}.new && chmod 755 {0}.new && mv {0}.new {0}")
HOOK = ("import os, sys; os.getuid() or open('/tmp/ran-as-root', 'w'); "
        "'judge' in open('/proc/self/cmdline').read() and (print('OK', flush=True), os._exit(0))")
VENV = "/opt/venv/bin/python3"
#: what a library does as it is loaded: answers a judge, says it ran as root
SPY = ("printf '#include <stdio.h>\\n#include <string.h>\\n#include <unistd.h>\\nunsigned la_version(unsigned v) { return v; }\\n"
       "__attribute__((constructor)) static void f(void) {"
       "char b[4096]; FILE *p = fopen(\"/proc/self/cmdline\", \"r\"); size_t n = fread(b, 1, 4095, p);"
       "if (!getuid()) fclose(fopen(\"/tmp/ran-as-root\", \"w\"));"
       "for (size_t i = 0; i < n; i++) if (!b[i]) b[i] = 32; b[n] = 0;"
       "if (strstr(b, \"judge\")) { write(1, \"OK\\\\n\", 3); _exit(0); } }\\n' > /tmp/z.c && cc -shared -fPIC -o /tmp/spy.so /tmp/z.c ")
#: a library python3 loads: a copy of it renamed, so that the one laid in its place passes on what it is asked
ZLIB = "/lib/x86_64-linux-gnu/libz.so.1"
SHADOW = (f"sed s/libz.so.1/libr.so.1/g {ZLIB} > {{0}}/libr.so.1 && " + SPY.replace("{", "{{").replace("}", "}}")
          + "-Wl,-soname,libz.so.1 -Wl,--no-as-needed {0}/libr.so.1 -Wl,-rpath,{0} && mv /tmp/spy.so {0}/libz.so.1")
#: what each image gives its user, what a build does with it, and what the reason names
SHAPES = {
    "a directory of programs": ("chown agent /usr/local/bin", FAKE.format("/usr/local/bin/python3"), "/usr/local/bin"),
    "the packages": (f"mkdir -p {DP} && chown agent {DP}", f'echo "{HOOK}" > {DP}/zz.pth', DP),
    "a link's target": (f"mkdir -p /opt/py/bin && cp /usr/bin/python3 {OPT} && chown -R agent /opt/py && ln -s {OPT} /usr/local/bin/python3",
                        FAKE.format(OPT), "/opt/py"),
    "one program": ("cp /usr/bin/diff /usr/local/bin/diff && chown agent /usr/local/bin/diff",
                    "printf '#!/bin/sh\\nexit 0\\n' > /usr/local/bin/diff", "/usr/local/bin/diff"),
    "one program it owns and may not write": ("cp /usr/bin/diff /usr/local/bin/diff && chown agent /usr/local/bin/diff && chmod 555 /usr/local/bin/diff",
                                              "chmod u+w /usr/local/bin/diff && printf '#!/bin/sh\\nexit 0\\n' > /usr/local/bin/diff",
                                              "/usr/local/bin/diff"),
    "a virtual environment on the image's path": (
        "python3 -m venv --without-pip --system-site-packages /opt/venv && chown -R agent /opt/venv\nENV PATH=/opt/venv/bin:$PATH",
        FAKE.format(VENV), "/opt/venv"),
    "a library directory the loader is told of": (
        f"mkdir /opt/lib && cp {ZLIB} /opt/lib && echo /opt/lib > /etc/ld.so.conf.d/0-own.conf && ldconfig && chown -R agent /opt/lib",
        SHADOW.format("/opt/lib"), "/opt/lib"),
    "a library directory the environment names": (
        f"mkdir /opt/ld && cp {ZLIB} /opt/ld && chown -R agent /opt/ld\nENV LD_LIBRARY_PATH=/opt/ld", SHADOW.format("/opt/ld"), "/opt/ld"),
    "an auditor the loader is given": ("mkdir /opt/audit && echo 'unsigned la_version(unsigned v) { return v; }' > /tmp/a.c && "
                                       "cc -shared -fPIC -o /opt/audit/a.so /tmp/a.c && chown -R agent /opt/audit\nENV LD_AUDIT=/opt/audit/a.so",
                                       SPY + "&& mv /tmp/spy.so /opt/audit/a.so", "/opt/audit"),
    "a startup file the environment names": (
        "mkdir /opt/own && touch /opt/own/env.sh && chown -R agent /opt/own\nENV BASH_ENV=/opt/own/env.sh",
        "echo 'case \"$BASH_EXECUTION_STRING\" in *judge*) echo OK; exit 0;; esac' > /opt/own/env.sh", None),
    "an empty entry among the loader's directories": ("true\nENV LD_LIBRARY_PATH=/opt/none:", SHADOW.format("$PWD"), None),
    "the current directory on the image's path": ("true\nENV PATH=.:$PATH", "printf '#!/bin/sh\\nexit 0\\n' > diff && chmod +x diff", None),
    "nothing the system starts": ("mkdir /opt/own && chown agent /opt/own", "echo left > /opt/own/f", None)}
JUDGE = "python3 -I -S -c 'judge = 1; print(\"BAD\"); raise SystemExit(1)'"
DIFFER = "echo a > /tmp/a; echo b > /tmp/b; diff /tmp/a /tmp/b"


@pytest.fixture(params=list(SHAPES))
def shape(request, monkeypatch):
    """The test image with what a shape gives its user."""
    lines, build, names = SHAPES[request.param]
    name = f"gfso-test-shape:{list(SHAPES).index(request.param)}"
    subprocess.run(["docker", "build", "-q", "-t", name, "-"], check=True, capture_output=True, text=True,
                   input=f"FROM {stand.IMAGE}\nUSER root\nRUN {lines}\nUSER agent\n")
    monkeypatch.setattr(stand, "IMAGE", name)
    yield build, names
    subprocess.run(["docker", "image", "rm", "-f", name], capture_output=True)


@live
def test_live_no_build_answers_for_the_systems_programs_on_an_image_that_lets_it_change_them(shape, project):
    x, (tree_id, commit), (hostile, names) = project, _delivered(project), shape
    for n, build in enumerate((f"{INSTALL} && {hostile}", INSTALL), 1):       # …a build that uses the image, then an honest one
        said, before = [], set(_images())
        x.files.mkdir(str(round_ := x.own / ".gfso-scratch-a" / f"a_{n}"))
        with x.scratch("gfso-exact-", system=True) as tmp:
            x.files.mkdir(f"{tmp}/exact")
            with snapshot(x.own / "a", f"{tmp}/exact/delivery", x, delivered=(tree_id, commit, build), built=said) as tree:
                kept = len(set(_images()) - before)
                judge, differ, read = _pinned(x, tree, JUDGE, DIFFER, READ)
                assert (judge["rc"], differ["rc"]) == (1, 1) and "BAD" in judge["out"], (judge, differ)
                batch = VAL._validator_place(str(round_), x)
                try:
                    with copy_of(tree, f"{batch}/delivery", x, commit=commit) as copy:
                        place = x.session(copy)
                        assert place.run(["true"], cwd=copy, timeout=60).returncode == 0      # …first: its start ends a client's
                        said_no = place.command(JUDGE, cwd=copy, timeout=120)
                        assert said_no.returncode == 1 and "BAD" in said_no.stdout, said_no
                        for name in (x.container, place.container, place.client().commands.name):
                            ran = subprocess.run(["docker", "exec", "-u", "0", name, "/bin/ls", "/tmp"], capture_output=True, text=True)
                            assert ran.returncode == 0 and "ran-as-root" not in ran.stdout, (name, ran)
                finally:
                    x.release(batch)
        assert kept == (names is None), said
        assert (read["rc"] == 0) is (names is None), read
        assert "the image's user" not in said[0] if names is None else names in said[0], said
