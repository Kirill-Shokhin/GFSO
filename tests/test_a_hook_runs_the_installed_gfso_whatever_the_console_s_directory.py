"""A console's hook runs this installation's gfso, whatever directory the console stands in.

Measured 2026-11-29: Claude Code runs a hook in the console's current directory, and a console working in a git worktree
of this repository ran `python -m gfso.hold` there — the worktree's copy of the package, whose data directory holds no
console records — so the Stop hook found no lease and read «this console signs as no one» at every stop taken there,
while the same console's shell, at the repository's top, signed as its name. `-I` keeps the current directory off the
import path.

CONTROL: drop `-I` from `hook_command` → the shadowing package is imported and the test fails."""
import shlex
import subprocess

from gfso.witness import hook_command


def test_the_hook_command_imports_the_installed_package_not_one_in_its_directory(tmp_path):
    (pkg := tmp_path / "gfso").mkdir()
    (pkg / "__init__.py").write_text("SHADOW = True\n")
    (pkg / "probe_mod.py").write_text("import gfso; print('shadow' if getattr(gfso, 'SHADOW', False) else 'installed')\n")
    argv = shlex.split(hook_command("gfso.probe_mod"))
    real = subprocess.run(shlex.split(hook_command("gfso.witness"))[:-2] + ["-c", "import gfso; print(gfso.__file__)"],
                          cwd=str(tmp_path), capture_output=True, text=True)
    got = subprocess.run(argv, cwd=str(tmp_path), capture_output=True, text=True)
    assert "shadow" not in got.stdout, (argv, got.stdout, got.stderr)
    assert str(tmp_path) not in real.stdout, real.stdout
