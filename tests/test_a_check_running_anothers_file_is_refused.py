"""A part's check that runs another part's code holds the go: the part is checked in a place without it and cannot pass
(§2.7). A pinned file is what the check runs, unless the whole command is proven to do no more than hand it to a pinned
program."""
import pytest

from gfso import tools_llm as TL
from gfso.decompose import artifact as A, go_refusals
from gfso.decompose.seams import RUNS, seam_problems
from tests.engines import _engine
from tests.test_a_sample_a_check_hands_to_a_program_is_data import JUDGE, ran, refused_plan, two_tools

SAMPLE = {"form.txt": "import tocsv\n", "judge.py": JUDGE, "render.py": "import sys\nprint(open(sys.argv[1]).read())\n"}
PIN = {"pin.py": "import tocsv\n"}
SCRIPT = {"run.sh": "python - <<'E'\nimport tocsv\nE\n"}
RENDER = "python {inputs}/render.py {inputs}/form.txt"

RUNS_IT = {
    "the file": ("python stats.py; ./tocsv.py", {}),
    "a pinned program": ("PYTHONPATH=. python {inputs}/pin.py", PIN),
    "a pinned program behind a wrapper": ("timeout -s KILL 5 {inputs}/pin.py", PIN),
    "a pinned program behind an option": ("python -W ignore {inputs}/pin.py", PIN),
    "a pinned program profiled": ("python -m cProfile {inputs}/pin.py", PIN),
    "a pinned test": ("python -m pytest {inputs}/pin.py", PIN),
    "a pinned test by its runner": ("pytest -q {inputs}/pin.py", PIN),
    "a pinned script": ("bash {inputs}/run.sh", SCRIPT),
    "a pinned script sourced": (". {inputs}/run.sh", SCRIPT),
    "a pinned script by itself": ("{inputs}/run.sh", SCRIPT),
    "a pinned script in a loop": ("for i in 1 2; do {inputs}/run.sh $i; done", SCRIPT),
    "a pinned script given an interpreter": ("{inputs}/run.sh python stats.py", SCRIPT),
    "inside a shell's text": ("bash -c 'python {inputs}/pin.py'", PIN),
    "inside a substitution": ('x=$(python {inputs}/pin.py); echo "$x"', PIN),
    "a module beside the program": ("PYTHONPATH={inputs} python -c 'import pin'", PIN),
    "a pin never named": ("python stats.py", PIN),
    "a sample also run": (RENDER + "; python {inputs}/form.txt", SAMPLE),
    "a sample run in a loop": (RENDER + "; for f in {inputs}/*.txt; do python $f; done", SAMPLE),
    "a sample fed to python": (RENDER + "; python < {inputs}/form.txt", SAMPLE),
    "a sample piped to python": ("cat {inputs}/form.txt | python", SAMPLE),
    "a sample beside a pipe": ("cat {inputs}/form.txt | python {inputs}/judge.py tocsv {inputs}/form.txt", SAMPLE),
    "a sample beside a copy": ("cp {inputs}/form.txt y; python {inputs}/judge.py tocsv {inputs}/form.txt", SAMPLE),
    "a sample as an option's value": ("env -C {inputs} python {inputs}/judge.py tocsv {inputs}/form.txt", SAMPLE),
    "a judge of the tree's own": ("python stats.py {inputs}/form.txt", SAMPLE),
    "a judge that imports it": ("PYTHONPATH=. python {inputs}/pin.py {inputs}/form.txt", {**PIN, "form.txt": "x"}),
    "a sample's text as code": (RENDER + '; python -c "$(cat {inputs}/form.txt)"', SAMPLE),
    "a sample's text in a variable": ('x=$(cat {inputs}/form.txt); python -c "$x"', SAMPLE),
    "a sample copied and run": ("cp {inputs}/form.txt x.py; python x.py", SAMPLE),
    "a sample copied and imported": ("cp {inputs}/form.txt x.py; python -c 'import x'", SAMPLE),
    "a sample copied, moved and run": ("cp {inputs}/form.txt a; mv a x.py; python x.py", SAMPLE),
    "the samples' directory copied": (RENDER + "; cp -r {inputs} t; python t/*.txt", SAMPLE),
    "output piped to python": (RENDER + " | PYTHONPATH=. python", SAMPLE),
    "output piped to python by its dash": (RENDER + " | python -", SAMPLE),
    "output piped to xargs": (RENDER + " | xargs -I% python %", SAMPLE),
    "output redirected and run": (RENDER + " > t.py; python t.py", SAMPLE),
    "output redirected and run elsewhere": ("d=$(mktemp -d); " + RENDER + " > $d/t.py; cd $d; python -m t", SAMPLE),
    "output redirected and run by a pattern": (RENDER + " > d/o.py; cd d; python *.py", SAMPLE),
    "a loop over several names": ("for f in {inputs}/judge.py {inputs}/form.txt; do python $f; done; "
                                  "python {inputs}/judge.py tocsv {inputs}/form.txt", SAMPLE),
    "a program given by an option": ("python -m trace {inputs}/judge.py {inputs}/form.txt", SAMPLE),
    "a sample a substitution runs": ('python {inputs}/judge.py "$(python {inputs}/form.txt)" {inputs}/form.txt', SAMPLE),
    "output handed on by a pipe": (RENDER + " | python {inputs}/judge.py tocsv /dev/stdin", SAMPLE),
    "output kept in a file": (RENDER + " > t.py", SAMPLE),
    "a sample beside a substitution": ("python {inputs}/judge.py $(./list) {inputs}/form.txt", SAMPLE),
    "a sample beside its whole directory": ("python {inputs}/judge.py {inputs} {inputs}/form.txt", SAMPLE),
    "a sample under a starter not recognised": ("pypy3 {inputs}/judge.py tocsv {inputs}/form.txt", SAMPLE),
    "a pinned wrapper before the program": ("{inputs}/env python {inputs}/judge.py {inputs}/env",
                                            {"env": "python - <<'E'\nimport tocsv\nE\n", "judge.py": JUDGE}),
    "a pin Python reads at its start": ("PYTHONPATH=. PYTHONUSERBASE={inputs} python {inputs}/judge.py "
                                        "{inputs}/Python311/site-packages/x.pth",
                                        {"Python311/site-packages/x.pth": "import tocsv\n", "judge.py": JUDGE}),
    "a sample run inside an expansion": ("for f in {inputs}/form.txt; do python {inputs}/judge.py "
                                         '"${x:-$(PYTHONPATH=. python ${f%})}" $f; done', SAMPLE),
    "a sample beside a substitution inside an arithmetic": ("python {inputs}/judge.py $[ $(./list) ] {inputs}/form.txt",
                                                            SAMPLE),
    "output teed and run": (RENDER + " | tee t.py; python t.py", SAMPLE),
    "output named and run": (RENDER + " t.py; python t.py", SAMPLE),
    "a sample handed to a function that runs it": ('f() { python "$1"; }; f {inputs}/form.txt', SAMPLE),
}

#: ways a check runs a pinned file that a reader listing the ways to run one missed, each by the name of its one pin
#: (`import tocsv`) — a copy a runner finds by itself, what a command made of the file, an interpreter
#: not recognised, inline code that executes its input
MISSED = {
    "x.py": [
        "tee y.py < {inputs}/x.py; python y.py",
        "o=t.py; cat {inputs}/x.py > \"${o}\"; python t.py",
        "o=t.py; cp {inputs}/x.py $o; python t.py",
        "pypy3 {inputs}/x.py",
        "ipython {inputs}/x.py",
        "pythonw {inputs}/x.py",
        "P=python; $P {inputs}/x.py",
        "\"${PYTHON:-python}\" {inputs}/x.py",
        "python -c \"import sys;exec(sys.stdin.read())\" < {inputs}/x.py",
        "parallel python ::: {inputs}/x.py",
        "strace -f {inputs}/x.py",
        "flock l {inputs}/x.py",
        "unbuffer {inputs}/x.py",
        "script -qc '{inputs}/x.py'",
        "tox {inputs}/x.py",
        "nosetests {inputs}/x.py",
        "trap '{inputs}/x.py' EXIT",
        "coproc {inputs}/x.py",
        "ionice -c3 {inputs}/x.py",
        "taskset 1 {inputs}/x.py",
        "prlimit --as=1 {inputs}/x.py",
        "chroot . {inputs}/x.py",
        "read -r s < {inputs}/x.py; python -c \"$s\"",
        "mapfile s < {inputs}/x.py; python -c \"${s[*]}\"",
        "exec 3< {inputs}/x.py; python /dev/fd/3",
        "while read l; do python -c \"$l\"; done < {inputs}/x.py",
        "sed 'w y.py' {inputs}/x.py; python y.py",
        "mkdir p; cp {inputs}/x.py p/__init__.py; python -c 'import p'",
        "cp {inputs}/x.py helper.py; python stats.py",
        "cp {inputs}/x.py t_x.py; ./run_all",
        "for i in 1 2; do python y.py; cp {inputs}/x.py y.py; done",
        "g() { python y.py; }; cp {inputs}/x.py y.py; g",
        "npm test -- {inputs}/x.py",
        "P=python; PYTHONPATH=. $P {inputs}/x.py",
        "PYTHONPATH=. \"${PYTHON:-python}\" {inputs}/x.py",
        "trap 'PYTHONPATH=. python {inputs}/x.py' EXIT",
    ],
    "test_x.py": [
        "cp {inputs}/test_x.py . && python -m unittest",
        "cp {inputs}/test_x.py . && python -m pytest -q",
        "cp {inputs}/test_x.py . && pytest -q",
        "mkdir t && cp {inputs}/test_x.py t && cd t && pytest -q",
    ],
    "x.js": ["node {inputs}/x.js"],
    "x.mk": ["make -f {inputs}/x.mk"],
    "x.pl": ["perl {inputs}/x.pl"],
    "x.sh": ["fish {inputs}/x.sh", "builtin source {inputs}/x.sh"],
    "conftest.py": [
        "cp {inputs}/conftest.py .; python -m pytest",
    ],
    "sitecustomize.py": [
        "cp {inputs}/sitecustomize.py .; PYTHONPATH=. python stats.py",
    ],
}


@pytest.mark.parametrize("command, pins", RUNS_IT.values(), ids=RUNS_IT)
def test_a_check_running_what_another_part_writes_draws_the_finding_and_holds_the_go(command, pins):
    assert ran(command, pins) == ["stats"]
    refused = go_refusals(two_tools([(command, "ok", pins)]), "two tools", assignee="user")
    assert any(r.startswith("stats's probes run the code of tocsv") for r in refused)


@pytest.mark.parametrize("suffix", [".py", ".txt"])
@pytest.mark.parametrize("pin, command", [(pin, c) for pin, cs in MISSED.items() for c in cs])
def test_no_way_to_run_a_pinned_file_makes_it_data(pin, command, suffix):
    """Under a name no import reaches too: what refuses these is the command, not the pin's suffix alone."""
    stem, ext = pin.rsplit(".", 1)
    renamed = stem + (suffix if ext == "py" else "." + ext)
    assert ran(command.replace(pin, renamed), {renamed: "import tocsv\n"}) == ["stats"]


@pytest.mark.parametrize("command", ["PYTHONPATH=. python {inputs}/judge.py {inputs}/x.py",
                                     "python {inputs}/judge.py; wc -l {inputs}/x.py"])
def test_a_pin_the_pinned_program_can_import_is_code(command):
    assert ran(command, {"x.py": "import tocsv\n", "judge.py": "import x\n"}) == ["stats"]


@pytest.mark.parametrize("command", [
    "echo x > ./tocsv.py; python stats.py",
    "d=$(mktemp -d); sed 's/a/a/' tocsv.py > $d/tocsv.py; cd $d; python ./tocsv.py",
    "cp tocsv.py bak; echo 'print(0)' > tocsv.py; python stats.py; mv bak tocsv.py; python ./tocsv.py",
    "R=$PWD; d=$(mktemp -d); echo 'Y=1' > $d/tocsv.py; cd $d; python -c \"import sys; sys.path.insert(0, '$R'); import tocsv\"",
])
def test_a_file_the_check_lays_under_anothers_name_excuses_nothing(command):
    assert ran(command) == ["stats"]


def test_the_go_itself_refuses_it_with_nothing_built():
    spec = refused_plan()
    spec["subtasks"][0]["criteria"][0]["check"].append(
        {"behaviour": "runs it", "command": "python stats.py; ./tocsv.py", "expect": "x", "exact": True})
    e = _engine()
    with pytest.raises(ValueError, match="stats's probes run the code of tocsv"):
        TL.auto_decompose(e, plan=A.render("two tools", spec, {"by": "m", "gate_passed": True}))
    assert not e.graph.get_active_children("root")


def _parts(parts: dict) -> list[str]:
    """The parts said to run another's code, of {id: (writes, runs, command, pins)} with no seam between them."""
    return [f.part for f in seam_problems({"subtasks": [
        {"id": i, "writes": w, "runs": r, "criteria": [{"name": "c", "check": [{"command": c, "expect": "ok", "inputs": p}]}]}
        for i, (w, r, c, p) in parts.items()], "deps": []}) if f.kind == RUNS]


def test_the_recorded_cases_stay_refused():
    """The sql lexer probing `./sql_database`; the c_compiler plumbing on the program ten others said runs the front end;
    a regex engine's pins importing the package a later part writes, also past an `__init__` the check lays down."""
    assert _parts({"lexer": (["lexer.c"], ["parser"], "./sql_database {inputs}/q.sql", {"q.sql": "SELECT 1"}),
                   "parser": (["parser.c"], [], "make parser", {})}) == ["lexer"]
    assert _parts({"codegen": (["codegen.c"], ["root.codegen"], "./c_compiler {inputs}/m.c", {"m.c": "int main;"}),
                   "plumbing": (["Makefile"], [], "./c_compiler {inputs}/m.c", {"m.c": "int main;"})}) == ["plumbing"]
    lay = ": > myre/__init__.py; PYTHONPATH=. python {inputs}/pin.py"
    for command, pin in (("PYTHONPATH=. python {inputs}/pin.py", "import myre\nprint(myre.compile('a'))\n"),
                         (lay, "from myre.parser import parse\n")):
        assert _parts({"lexer": (["myre/lexer.py"], [], command, {"pin.py": pin}),
                       "api": (["myre/__init__.py", "myre/parser.py"], [], "true", {})}) == ["lexer"]
