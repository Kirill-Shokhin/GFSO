"""An empty pinned file is refused only where the probe's command names it: a file that merely stands in a directory
the command is given is a fixture, whatever its name.

Measured (the everyday path, haiku, 2026-12-26): a plan for a utility counting a directory's files by extension pinned
empty `d1/e.py`, `d1/f.py`, `d3/run.sh` beside `python3 exts.py {inputs}/d1`; the admission refused them as code the
probe runs over nothing, and the repair round with its re-agreement cost the plan about four of its eight minutes.

CONTROL: read a file as code by its name alone and the first test goes red; the rest hold what the refusal was for.
"""
from __future__ import annotations

import pytest

from gfso.core.protocol.procedure import empty_inputs
from gfso.core.types import Criteria, Probe


def _refused(command: str, inputs: dict) -> list:
    probe = Probe.of({"behaviour": "b", "command": command, "expect": "x", "inputs": inputs})
    return empty_inputs([Criteria("c", check=(probe,))]).get("c", [])


def test_an_empty_file_in_a_directory_the_command_is_given_is_a_fixture():
    assert _refused("python3 exts.py {inputs}/d1 > out && cat out",
                    {"d1/e.py": "", "d1/f.py": "", "d1/run.sh": "", "d1/a.txt": ""}) == []


@pytest.mark.parametrize("command, name", [
    ("cc {inputs}/a.c -o a && ./a", "a.c"),
    ("sqlite3 db < {inputs}/q.sql", "q.sql"),
    ("python3 {inputs}/t.py", "t.py"),
    ("bash {inputs}/run.sh", "run.sh"),
    ("cat {inputs}/d1/e.py | python3 -", "d1/e.py"),
    ("python3 prog.py < {inputs}/data.txt", "data.txt"),
    ("cc {inputs}/*.c -o a && ./a", "a.c"),
    ("for f in a b; do ./cc {inputs}/$f.c -o $T/$f && $T/$f </dev/null; done", "a.c"),
    ("for f in kw lit; do $T/lx < {inputs}/${f}.sql; done", "kw.sql"),
    ("D={inputs}/t; ./cc $D/a.c", "t/a.c"),
    ("for f in {inputs}/q/*.sql; do sqlite3 db \"$(cat $f)\"; done", "q/one.sql"),
])
def test_an_empty_file_the_command_names_as_code_or_feeds_is_refused(command, name):
    assert _refused(command, {name: ""}) == [name]


def test_a_file_with_content_is_never_refused():
    assert _refused("cc {inputs}/a.c -o a && ./a", {"a.c": "int main(void){return 0;}"}) == []
