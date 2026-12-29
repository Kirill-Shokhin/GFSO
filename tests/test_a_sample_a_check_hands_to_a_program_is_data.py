"""A pinned sample a check hands to a program is data: what it says is no code the check runs.

A request for two independent tools, `stats.py` and `tocsv.py`, was planned into two parts, each with a truthful «does
not import the other»: a pinned judge that reads the part's source for an import, tried on samples of one. The go
refused the plan, each part «runs the code of» the other, for the samples' `import tocsv` (2026-12-28); the build, which
read the same pins in another shape, had called it clean."""
import pytest

from gfso.decompose import admission_refusals, artifact as A, go_refusals
from gfso.decompose.seams import RUNS, seam_problems
from tests.support import UNMODELLED_FAULT
from tests.test_the_go_only_adds_to_the_plan import go  # noqa: F401 — `go` is a fixture

#: the refused plan's own checks, copied from its file (6d59d69f8d0d)
JUDGE = r"""import ast
import re
import sys

word = sys.argv[1]
path = sys.argv[2]
with open(path, encoding='utf-8') as f:
    tree = ast.parse(f.read(), path)
pat = re.compile(r'\b' + re.escape(word) + r'\b')
bad = False
for node in ast.walk(tree):
    if isinstance(node, ast.Import):
        if any(a.name.split('.')[0] == word for a in node.names):
            bad = True
    elif isinstance(node, ast.ImportFrom):
        if node.module and node.module.split('.')[0] == word:
            bad = True
        if any(a.name == word for a in node.names):
            bad = True
    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
        if pat.search(node.value):
            bad = True
print('bad' if bad else 'ok')
"""
STUBBED = {
    "stats": (r"""O=$(mktemp -d); d=nocall_$$; mkdir $d; cp stats.py $d/; printf 'import os\nopen(os.environ["MARK"], "w").close()\n' > $d/tocsv.py; cd $d && MARK=$O/mark python stats.py {inputs}/marker_nums.csv score 2>&1; echo "rc $?"; cd ..; rm -rf $d; if [ -e $O/mark ]; then echo called; else echo none; fi""",
              "min -2.5\nmax 7\nmean 2.25\nrc 0\nnone", {"marker_nums.csv": "score\n-2.5\nx\n7\n"}),
    "tocsv": (r"""O=$(mktemp -d); d=tocsv_nc_$$; mkdir $d; cp tocsv.py $d/; printf 'import os\nprint("EXTRA")\nopen(os.environ["MARK"], "w").close()\n' > $d/stats.py; cd $d && MARK=$O/mark python tocsv.py {inputs}/numbers.json $O/out.csv > $O/so 2>&1; echo "rc $?"; cd ..; rm -rf $d; cat $O/out.csv; cat $O/so; if [ -e $O/mark ]; then echo called; else echo none; fi""",
              "rc 0\na,b,c\n45.5,12,80\nnone", {"numbers.json": '[{"a": 45.5, "b": 12, "c": 80}]\n'})}


def judged(other: str, own: str) -> tuple:
    return (f"python3 -I -S {{inputs}}/judge.py {other} {own}.py; for f in {{inputs}}/form_*.txt; "
            f"do python3 -I -S {{inputs}}/judge.py {other} $f; done", "ok\nbad\nbad\nbad",
            {"form_exec.txt": f"exec('import {other}')\n", "form_from.txt": f"from {other} import main\n",
             "form_import.txt": f"import {other}\n", "judge.py": JUDGE})


def two_tools(stats: list, tocsv: list = ()) -> dict:
    """Two independent parts, each writing its one program, with these (command, expect, pins) as their checks."""
    def crit(name, checks):
        return {"name": name, "description": name, "check": [
            {"behaviour": f"{name} {n}", "command": c, "expect": e, "exact": True, **({"inputs": i} if i else {})}
            for n, (c, e, i) in enumerate(checks)]}
    parts = {"stats": stats, "tocsv": list(tocsv) or [("python tocsv.py", "usage", {})]}
    return {"name": "two tools", "root_criteria": [crit(f"{i} works", [(f"python {i}.py", "usage", {})]) for i in parts],
            "subtasks": [{"id": i, "name": i, "description": f"{i}.py", "criteria": [crit(f"{i} alone", checks)],
                          "volume": "~50 lines", "fits_one_session": True, "writes": [f"{i}.py"], "runs": []}
                         for i, checks in parts.items()],
            "mappings": [{"criterion": f"{i} works", "child_id": i} for i in parts], "deps": [],
            "accepted_risks": [UNMODELLED_FAULT.to_dict()], "denial": {"p": 0.1, "justification": "two may not compose"},
            "scope": [{"item": "a third tool — not asked", "why_out": ""}],
            "whole_volume": "~100 lines", "whole_fits_one_session": False}


def ran(command: str, pins: dict | None = None) -> list[str]:
    """The parts whose code the check of `stats` is said to run without waiting for them."""
    return [f.part for f in seam_problems(two_tools([(command, "ok", pins or {})])) if f.kind == RUNS]


def refused_plan() -> dict:
    return two_tools([STUBBED["stats"], judged("tocsv", "stats")], [STUBBED["tocsv"], judged("stats", "tocsv")])


def test_the_refused_plans_own_checks_are_no_finding_and_its_go_is_given(go):
    assert seam_problems(refused_plan()) == []
    assert go_refusals(refused_plan(), "two tools", assignee="user") == []
    e = go(A.render("two tools", refused_plan(), {"by": "m", "gate_passed": True}))
    assert len(e.graph.get_active_children("root")) == 2


@pytest.mark.parametrize("command", [
    "python {inputs}/judge.py tocsv {inputs}/form.txt",
    "PYTHONPATH=. timeout 5 python3 -I -X utf8 {inputs}/judge.py tocsv {inputs}/form.txt",
    "python {inputs}/judge.py tocsv stats.py && for f in {inputs}/form*.txt; do python {inputs}/judge.py tocsv $f; done",
])
def test_a_sample_only_handed_to_a_pinned_program_is_data(command):
    pins = {"form.txt": "import tocsv\n", "judge.py": JUDGE}
    assert ran(command, pins) == []
    assert go_refusals(two_tools([(command, "ok", pins)]), "two tools", assignee="user") == []


@pytest.mark.parametrize("pins", [{"form.txt": "import tocsv\n", "judge.py": JUDGE}, {"judge.py": "import tocsv\n"}],
                         ids=["a sample", "code"])
def test_the_build_and_the_go_give_one_answer_on_one_plan(pins):
    """The build reads the model's answer, its pins a list of {path, content}; the go reads the file, a map."""
    command = "PYTHONPATH=. python {inputs}/judge.py tocsv {inputs}/form.txt" if len(pins) > 1 else "python {inputs}/judge.py"
    listed = [{"path": n, "content": b} for n, b in pins.items()]
    built, handed = (admission_refusals(two_tools([(command, "ok", p)])) for p in (listed, pins))
    assert built == handed and any("run the code of tocsv" in r for r in built) == (len(pins) == 1)
