"""The root's accepted result is named by its commit id and carried out of the place as a bundle: the person's repository
fetches it by the ref the bundle holds it under. A bare commit is bundled under a name of its own; fetched as `HEAD`,
which the bundle does not hold, every landing by commit id was refused («couldn't find remote ref HEAD») while the
root stood at PASS. The landing itself, in a container, is the live group `landing`."""
import subprocess

import pytest

import gfso.adapters.hostrepo as H
import gfso.adapters.worktrees as W


def _git(d, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=d, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def two(tmp_path):
    src, dst = tmp_path / "place", tmp_path / "person"
    for d in (src, dst):
        d.mkdir()
        _git(d, "init", "-q")
        _git(d, "commit", "-q", "--allow-empty", "-m", "start")
    (src / "exts.py").write_text("print('done')\n")
    _git(src, "add", "exts.py")
    _git(src, "commit", "-q", "-m", "work")
    return src, dst, _git(src, "rev-parse", "HEAD")


@pytest.mark.parametrize("by", ["commit", "branch"])
def test_a_result_is_fetched_whole_by_the_ref_its_bundle_holds(two, by):
    src, dst, sha = two
    rev = sha if by == "commit" else _git(src, "rev-parse", "--abbrev-ref", "HEAD")
    assert H.fetched(dst, *W._bundled(src, rev, [], None)) == ""
    assert _git(dst, "cat-file", "-t", sha) == "commit"
    assert "?" not in _git(dst, "rev-list", "--objects", "--missing=print", sha), "every object present"


def test_a_bare_commit_travels_under_a_ref_of_its_own_and_leaves_none_behind(two):
    src, dst, sha = two
    data, ref = W._bundled(src, sha, [], None)
    assert ref.startswith("refs/gfso-carry/") and ref.encode() in data
    assert _git(src, "for-each-ref", "refs/gfso-carry") == "", "the carrying ref is not left in the place"
    assert "couldn't find remote ref HEAD" in H.fetched(dst, data, "HEAD"), "HEAD is no ref such a bundle holds"


def test_a_commit_the_place_does_not_hold_is_still_refused(two):
    src, _, _ = two
    with pytest.raises(OSError, match="could not bundle " + "0" * 40):
        W._bundled(src, "0" * 40, [], None)
