"""Which repository a directory stands in (`past.repository`) is read off git's own files where they stand whole, and asked
of git wherever they do not: the answer is git's on every layout, and a damaged one never raises — it broke the metrics
of every project this server holds."""
import os
import subprocess
from pathlib import Path

import pytest

import gfso.past as P
from gfso.adapters import git as G
from gfso.adapters import worktrees as W


def _git(where, *a):
    return subprocess.run(["git", "-C", str(where), "-c", "user.name=u", "-c", "user.email=u@x", "-c",
                           "protocol.file.allow=always", *a], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")
    (r / "f").write_text("x")
    _git(r, "add", "f")
    _git(r, "commit", "-q", "-m", "start")
    _git(r, "worktree", "add", "-q", str(tmp_path / "linked"), "-b", "side")
    return r


def _by_git(path):
    r = W.git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return os.path.normcase(str(Path(r.stdout.strip()).resolve())) if r.returncode == 0 and r.stdout.strip() else None


def _linked(repo):
    return repo.parent / "linked"


def _own(repo):
    return repo / ".git" / "worktrees" / "linked"


def _file(path, data):
    path.unlink()                                # …git hides its `.git` file on Windows, and a hidden one is not rewritten
    path.write_bytes(data if isinstance(data, bytes) else data.encode())


def _config(line):
    def damage(repo):
        with open(repo / ".git" / "config", "a", encoding="utf-8", newline="\n") as f:
            f.write(line)
        return repo
    return damage


def _commondir(data):
    def damage(repo):
        _file(_own(repo) / "commondir", data(repo) if callable(data) else data)
        return _linked(repo)
    return damage


def _gitfile(data):
    def damage(repo):
        _file(_linked(repo) / ".git", data(repo) if callable(data) else data)
        return _linked(repo)
    return damage


def _head_only(nested):
    def damage(repo):
        top = (repo if nested else repo.parent) / "bare"
        (top / ".git").mkdir(parents=True)
        (top / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
        return top
    return damage


def _without(name):
    def damage(repo):
        (repo / ".git" / name).rename(repo.parent / name)
        return repo
    return damage


def _head(data):
    def damage(repo):
        _file(repo / ".git" / "HEAD", data)
        return repo
    return damage


def _fake(repo):
    (repo.parent / "fake").mkdir()
    return str(repo.parent / "fake") + "\n"


def _submodule(repo):
    _git(repo, "submodule", "add", "-q", str(_other(repo)), "sub")
    return repo / "sub"


def _other(repo):
    other = repo.parent / "other"
    _git(repo.parent, "clone", "-q", str(repo), str(other))
    return other


def _bare(repo):
    _git(repo.parent, "clone", "-q", "--bare", str(repo), str(repo.parent / "b.git"))
    return repo.parent / "b.git"


def _inside(repo):
    (repo / "d").mkdir()
    return repo / "d"


def _detached(repo):
    _git(repo, "checkout", "-q", "--detach")
    return repo


HEALTHY = {"main": lambda r: r, "linked": _linked, "clone": _other, "detached": _detached}
#: whole to git, and read by it in a way the files alone do not say
GITS = {"inside": _inside, "bare": _bare, "submodule": _submodule, "none": lambda r: r.parent}
DAMAGED = {
    "a .git of a HEAD alone": _head_only(False),
    "a .git of a HEAD alone, inside a repository": _head_only(True),
    "a config git cannot read": _config("[core\n"),
    "a config of a value git refuses": _config("[core]\n\tbare = maybe\n"),
    "a format git does not know": _config("[core]\n\trepositoryformatversion = 9\n"),
    "a commondir empty": _commondir(""),
    "a commondir of nowhere": _commondir("../nowhere\n"),
    "a commondir of no repository": _commondir(_fake),
    "a commondir of two lines": _commondir("../..\n../..\n"),
    "a commondir after a newline": _commondir("\n../..\n"),
    "a commondir after a byte-order mark": _commondir(b"\xef\xbb\xbf../..\n"),
    "a commondir of no text": _commondir(b"\xff\xfe\x80\n"),
    "a commondir with a NUL": _commondir(b"../..\x00x\n"),
    "a .git file with no prefix": _gitfile(lambda r: f"{_own(r)}\n"),
    "a .git file with no space": _gitfile(lambda r: f"gitdir:{_own(r)}\n"),
    "a .git file of no text": _gitfile(b"gitdir: \xff\xfe\x80\n"),
    "a .git file of two lines": _gitfile(lambda r: f"gitdir: {_own(r)}\nmore\n"),
    "no objects": _without("objects"),
    "no refs": _without("refs"),
    "a HEAD of nothing": _head(""),
    "a HEAD of no ref": _head("main\n"),
}


@pytest.mark.parametrize("make", [*HEALTHY.values(), *GITS.values()], ids=[*HEALTHY, *GITS])
def test_a_whole_layout_is_named_as_git_names_it(repo, make):
    path = make(repo)
    assert P.repository(path) == _by_git(path)


@pytest.mark.parametrize("damage", DAMAGED.values(), ids=DAMAGED)
def test_a_damaged_layout_is_named_as_git_names_it_and_never_raises(repo, damage):
    path = damage(repo)
    assert P.repository(path) == _by_git(path)
    W.main_worktree(path)


@pytest.mark.parametrize("make", HEALTHY.values(), ids=HEALTHY)
def test_a_plain_layout_runs_no_git(repo, monkeypatch, make):
    path = make(repo)
    want = _by_git(path)
    ran, run = [], G.run
    monkeypatch.setattr(G, "run", lambda *a, **k: ran.append(a) or run(*a, **k))
    assert P.repository(path) == want and not ran
