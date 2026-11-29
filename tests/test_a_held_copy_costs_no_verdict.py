"""A run in a copy of the delivery keeps its outcome when the copy cannot be removed after it.

Measured 2026-11-29 (ui, gfso-dev-draft 7cd95dd0): a validation's run had ended, removing its copy refused on a file a
process the run left still held (WinError 32), and that error replaced the run's outcome — no verdict, no refused report,
nothing on the record. The copy lies in a marked round; the leftovers sweep reclaims it once its lender is gone.
CONTROL: `snapshot`'s `finally` removing the copy unguarded — the first test red with the PermissionError.
"""
from __future__ import annotations

import subprocess

import pytest

from gfso.adapters.execution import LocalExecution
from gfso.adapters.snapshots import snapshot


def _git(repo, *a) -> str:
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def delivered(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "a.txt").write_text("a\n")
    _git(repo, "add", "a.txt")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "a")
    return repo, (_git(repo, "rev-parse", "HEAD^{tree}"), _git(repo, "rev-parse", "HEAD"), "")


class _Held(LocalExecution):
    """This host, with a file in the copy held by a process the run left: every removal of the copy refused."""

    def remove_tree(self, path: str) -> None:
        raise PermissionError(32, "the process cannot access the file because it is being used by another process", path)


def test_a_run_that_ended_keeps_its_outcome_when_its_copy_is_held(delivered, tmp_path):
    repo, d = delivered
    with snapshot(repo, tmp_path / "copy", _Held(), delivered=d) as at:
        outcome = (tmp_path / "copy" / "a.txt").read_text()
    assert outcome == "a\n" and at


def test_a_run_that_raised_raises_its_own_error_past_a_held_copy(delivered, tmp_path):
    repo, d = delivered
    with pytest.raises(ValueError, match="the run's own"):
        with snapshot(repo, tmp_path / "copy", _Held(), delivered=d):
            raise ValueError("the run's own")


def test_a_copy_not_held_is_removed_as_before(delivered, tmp_path):
    repo, d = delivered
    with snapshot(repo, tmp_path / "copy", LocalExecution(), delivered=d):
        pass
    assert not (tmp_path / "copy").exists()
