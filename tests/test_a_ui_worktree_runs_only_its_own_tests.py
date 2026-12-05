"""Tests run only as checks of criteria: from a ui worktree a run naming no test file — a directory, a `-k`/`-m` filter or
nothing — is refused, saying why and which files to run instead; a run of every test is CI's, on the author's push (the
author, 2026-12-02: «запускать что, полный сьют опять?»; 12-05: «тесты у нас существуют только как чеки критериев»)."""
from pathlib import Path

import pytest

import tests.conftest as C

UI = Path("C:/repo/.claude/wt/ui-fold")


def _config(root, *argv):
    """A config as pytest builds it from `argv`: its options' values are not paths, and with none given, `testpaths`."""
    class Config:
        rootpath = root
    paths = [a for i, a in enumerate(argv) if not a.startswith("-") and (i == 0 or argv[i - 1] not in ("-k", "-m"))]
    Config.args = paths or ["tests"]
    return Config


@pytest.mark.parametrize("argv", [(), ("tests",), ("tests/", str(UI / "tests")), ("-k", "x"), ("-m", "live")])
def test_a_run_naming_no_test_file_from_a_ui_worktree_is_refused_naming_why_and_what_instead(argv):
    with pytest.raises(pytest.UsageError) as got:
        C.pytest_configure(_config(UI, *argv))
    said = str(got.value)
    assert "checks of criteria" in said and "pytest tests/test_" in said and "composing node" not in said, said


@pytest.mark.parametrize("root, argv", [
    (UI, ("tests/test_form.py",)), (UI, ("tests/test_form.py::test_x", "tests")), (UI, ("tests/test_form.py", "-k", "x")),
    (Path("C:/repo/.claude/wt/infra"), ()), (Path("C:/repo"), ("tests",)), (Path("C:/ui-repo"), ())])
def test_a_run_naming_a_test_file_and_a_run_outside_a_ui_worktree_go_on(root, argv):
    assert C._no_file_named_from_ui(_config(root, *argv)) is None
