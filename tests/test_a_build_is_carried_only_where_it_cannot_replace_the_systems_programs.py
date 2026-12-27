"""On a declared image whose user can write a directory the system's programs are found in, a build replaced them there, the
ones the system starts as root among them, and answered for its own check. No build is kept on such an image
(`ContainerExecution.keep_build`): its checks start from the image as declared, and the record and the validator are told
why what the build installed is not there. The image is asked, before anything delivered ran in it, never the container
the build wrote in.
Live: containers of the test image and of one made from it whose user owns /usr/local/bin, named `gfso-sg3…`."""
import subprocess
import threading

import pytest

import gfso.adapters.execution as E
import gfso.tools_llm as TL
import gfso.validate as VAL
import tests.test_the_systems_git_runs_in_the_place_it_reads as stand
from gfso.adapters.execution import ContainerExecution, LocalExecution
from gfso.adapters.snapshots import snapshot
from tests.test_a_build_is_carried_to_its_checks_live import INSTALL, READ, _delivered, _images, _pinned
from tests.test_a_chat_delivery_is_the_tree_it_handed_in import (_a_roster_of_its_own, _commit, _in_chat, _repo,  # noqa: F401
                                                                 _take)
from tests.test_the_systems_git_runs_in_the_place_it_reads import live, project  # noqa: F401 — the fixture
from tests.support import until


@pytest.fixture
def docker(tmp_path, monkeypatch):
    """(an execution, its docker calls, {image id: what its user can write}), the build's container standing on `docker.on`."""
    calls, writes = [], {"sha256:closed": "", "sha256:open": "/usr/local/bin"}

    def run(argv, **k):
        calls.append(argv)
        out = run.on if argv[1] == "inspect" else next((w for i, w in writes.items() if i in argv), "") if argv[1] == "run" else ""
        return subprocess.CompletedProcess(argv, 0, out + "\n", "")
    for name in ("_SESSIONS", "_BUILT", "_WRITES"):
        monkeypatch.setattr(E, name, {}, raising=False)
    monkeypatch.setattr(E, "run", run)
    monkeypatch.setattr(ContainerExecution, "copy_tree", lambda self, src, dst: None)
    run.calls, run.x = calls, ContainerExecution("box", "the-image", None, str(tmp_path / "state"), str(tmp_path / "ws"), "p")
    return run


def test_no_build_is_kept_on_an_image_whose_user_can_write_where_the_systems_programs_are(docker):
    x, docker.on = docker.x, "sha256:open"
    tree, own = str(x.sys / "gfso-exact-1/exact/delivery"), str(x.sys / "gfso-check-1/copy")
    why = x.keep_build(tree)
    x.copy_built(tree, own)
    assert not [c for c in docker.calls if c[1] == "commit"], "the build was kept"
    assert "/usr/local/bin" in why and "nothing it installed outside the delivered tree" in why, why
    assert not x.carries_build(tree) and not x.carries_build(own)
    assert all("the-image" in x.session(p).run_args() for p in (tree, own)), "a check started on what the build could write"


def test_the_image_is_asked_once_and_never_the_container_the_build_ran_in(docker):
    x, docker.on = docker.x, "sha256:closed"
    trees = [str(x.sys / f"gfso-exact-{i}/exact/delivery") for i in (1, 2)]
    assert not any(x.keep_build(t) for t in trees) and all(map(x.carries_build, trees))
    asked = [c for c in docker.calls if c[1] == "run"]
    assert len(asked) == 1 and "sha256:closed" in asked[0] and not [c for c in docker.calls if c[1] == "exec"], docker.calls
    docker.on = "sha256:open"          # …the declared name moved to another image under a live server: asked of its own
    assert x.keep_build(trees[0]), "one image's answer stood for another's"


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


@pytest.fixture
def rewritable(monkeypatch):
    """The test image, its user given /usr/local/bin."""
    name = "gfso-test-rewritable:1"
    user = E._image_user(stand.IMAGE)
    subprocess.run(["docker", "build", "-q", "-t", name, "-"], check=True, capture_output=True, text=True,
                   input=f"FROM {stand.IMAGE}\nUSER root\nRUN chown {user} /usr/local/bin\nUSER {user}\n")
    monkeypatch.setattr(stand, "IMAGE", name)
    yield
    subprocess.run(["docker", "image", "rm", "-f", name], capture_output=True)


@live
def test_live_a_build_that_replaced_the_systems_python_answers_for_no_check(rewritable, project):
    x, (tree_id, commit) = project, _delivered(project)
    before, build = set(_images()), (INSTALL + " && printf '#!/bin/sh\\necho OK\\n' > /usr/local/bin/python3 && "
                                     "chmod +x /usr/local/bin/python3")
    said = []
    with x.scratch("gfso-exact-", system=True) as tmp:
        x.files.mkdir(f"{tmp}/exact")
        with snapshot(x.own / "a", f"{tmp}/exact/delivery", x, delivered=(tree_id, commit, build), built=said) as tree:
            assert set(_images()) == before, "the build was kept"
            judge, read = _pinned(x, tree, "python3 -I -c 'print(\"BAD\"); raise SystemExit(1)'", READ)
    assert "BAD" in judge["out"] and judge["rc"] == 1, judge
    assert read["rc"] != 0 and "gfsocarried" in read["out"], read
    assert "can write /usr/local/bin" in said[0], said
