"""Every program the system hands an interpreter by `-c` runs isolated (`-I`) and with no installed package (`-S`): each
is the standard library's alone, and a package's `.pth` runs at any other start. `python -c` imports from its cwd first,
and the system runs such programs in an agent's tree — a validator's copy of a delivery, a validator's place — where a
delivered `json.py` exiting 0 passed a changed copy as the delivery (the live case in
`test_a_judge_judges_what_was_delivered`)."""
import re
from pathlib import Path

import gfso

#: an interpreter of the system's — `.python`, `python3` (an image's entrypoint too), `sys.executable` — handed a program by `-c`
_CALL = re.compile(r'(?:\.python|"python3?"(?:\s*,\s*image)?|sys\.executable)\s*,\s*((?:"-[A-Za-z]+"\s*,\s*)*)"-c"')
#: …and what one started reading its packages runs: the installation's own build, the question of what those packages are
_READS_PACKAGES = ("from gfso", "_CHANGEABLE")


def test_every_program_the_system_hands_python_by_c_runs_isolated():
    root = Path(gfso.__file__).parent
    calls = [(p.relative_to(root), m) for p in root.rglob("*.py") for m in _CALL.finditer(p.read_text(encoding="utf-8"))]
    assert len(calls) >= 3, "the guard finds the calls it guards (`_OWN_GIT`, `_CHECKOUT`, `_FIND`)"
    assert not [str(p) for p, m in calls if not {'"-I"', '"-S"'} <= set(re.findall(r'"-\w"', m[1]))
                and not any(x in m.string[m.end():m.end() + 60] for x in _READS_PACKAGES)], "a `-c` program run without `-I -S`"


def test_every_program_the_system_starts_in_a_shells_words_runs_isolated():
    """The system's containers' own programs, the commands' client and the LFS filter: each names its python in a string."""
    root = Path(gfso.__file__).parent / "adapters"
    calls = [(p.name, m[0]) for p in root.glob("*.py") for m in re.finditer(r"(?:python3|\{python\}) -I[^\n]{0,4}", p.read_text(encoding="utf-8"))]
    assert {"execution.py", "lfs.py"} <= {n for n, _ in calls}, calls
    assert not [c for c in calls if not re.search(r"-I -S\b", c[1])], calls


def test_the_guard_reads_a_call_without_isolation():
    assert _CALL.search('"--entrypoint", "python3", image, "-u", "-c", _X')[1] == '"-u", '
    assert _CALL.search('ex.run([ex.python, "-c", _X])')[1] == ""
    assert '"-I"' in _CALL.search('ex.run([ex.python, "-I", "-c", _X])')[1]
