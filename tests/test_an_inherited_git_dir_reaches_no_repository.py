"""Where a git stands is never inherited: the system run under a git hook or `git bisect run` carries GIT_DIR and its
kin, and a `git init --bare` honoured them — the person's own repository made bare, every worktree broken
(measured). Every git the system starts is built at one door (`adapters/git`, held by
`test_the_systems_git_is_spelled_once`) over an environment that drops them (`config.GIT_LOCATING`); a call that means
a repository names it itself."""
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import gfso.past as P
import gfso.store as S
from gfso.adapters import git as G, worktrees as W
from gfso.config import GIT_LOCATING


def _git(where, *a):
    return subprocess.run(["git", "-C", str(where), "-c", "user.name=u", "-c", "user.email=u@x", *a], check=True,
                          capture_output=True, text=True).stdout.strip()


def _repo(at: Path) -> Path:
    at.mkdir()
    _git(at, "init", "-q", "-b", "main")
    (at / "f").write_text(at.name)
    _git(at, "add", "f")
    _git(at, "commit", "-q", "-m", at.name)
    return at


@pytest.fixture(params=["dir", "dir+work_tree"])
def tainted(request, tmp_path, monkeypatch):
    """(A, B): the process's environment points every git at A — as a hook's or `git bisect run`'s does: GIT_DIR alone,
    or with its work tree —, the system is asked about B."""
    a, b = _repo(tmp_path / "a"), _repo(tmp_path / "b")
    seen = lambda: ((a / ".git" / "config").read_bytes(), _git(a, "rev-parse", "HEAD"))
    before = seen()
    with monkeypatch.context() as m:
        m.setenv("GIT_DIR", str(a / ".git"))
        if "work_tree" in request.param:
            m.setenv("GIT_WORK_TREE", str(a))
        yield a, b
    assert seen() == before, "the inherited GIT_DIR's repository was written"


def test_a_bare_repository_is_made_and_set_where_it_is_named(tainted, tmp_path):
    bare = tmp_path / "bare"
    assert G.run(None, "init", "-q", "--bare", str(bare)).returncode == 0
    assert G.run(bare, "config", "gc.auto", "0").returncode == 0
    assert "auto = 0" in (bare / "config").read_text()


def test_the_projects_store_is_made_where_it_is_named(tainted, tmp_path, monkeypatch):
    monkeypatch.setattr(S, "data_dir", lambda: tmp_path / "data")
    at, _ = S._where(SimpleNamespace(graph=SimpleNamespace(setting=lambda k: "ab" * 16), project_name="p"), None)
    assert (Path(at) / ".git" / "HEAD").is_file()


def test_a_delivery_is_committed_in_its_place(tainted):
    _, b = tainted
    (b / "g").write_text("new")
    _, commit = W.commit_all(b, b, "delivered", "exec")
    assert _git(b, "--git-dir", str(b / ".git"), "rev-parse", "HEAD") == commit


def test_the_past_reads_the_repository_it_names(tainted):
    _, b = tainted
    own = _git(b, "--git-dir", str(b / ".git"), "rev-parse", "HEAD")
    assert P._there(b, [own]) == [own]


def test_every_variable_git_names_local_is_dropped_or_the_doors_own():
    out = subprocess.run(["git", "rev-parse", "--local-env-vars"], capture_output=True, text=True, check=True).stdout
    assert set(out.split()) <= GIT_LOCATING | G.EVERY.keys()


def test_a_repository_the_call_names_is_kept(tainted, tmp_path):
    assert "GIT_DIR" not in G.env() and G.env({"GIT_DIR": str(tmp_path)})["GIT_DIR"] == str(tmp_path)

