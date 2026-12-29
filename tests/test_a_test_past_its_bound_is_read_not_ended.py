"""A test past `conftest.HUNG_S` has its threads' stacks written, and goes on: one that is only long must not end the process it
runs in. Written by `faulthandler`'s own timer, a running thread's frames were read as they changed, and Python ended with an access
violation, every other test of that process with it."""
import subprocess
import sys
from pathlib import Path

#: the suite's own watch around a test at work, each watched until its stacks are written
WATCHED = '''
import os, pathlib, sys
from types import SimpleNamespace as NS
import tests.conftest as C
C.HUNG_S = 0.002
fixture = C._a_hang_leaves_its_stacks
watch = getattr(fixture, "__wrapped__", None) or fixture.__pytest_wrapped__.obj
at = C._TMP / f"hung-{os.getpid()}.txt"

def deep(n):
    return pathlib.Path(os.path.realpath(".")).resolve() if n == 0 else deep(n - 1)

for k in range(int(sys.argv[1])):
    w = watch(NS(node=NS(nodeid="a long test")))
    next(w)
    said = ""
    while "<module>" not in said:           # …the outermost frame of the thread at work, whatever it was at
        for n in range(20):
            deep(20 + n)
        said = at.read_text(encoding="utf-8")
    next(w, None)
assert "a long test" in said, said
print("went on", k + 1)
'''


def test_a_long_test_is_read_while_it_runs_and_goes_on():
    out = subprocess.run([sys.executable, "-c", WATCHED, "1500"], cwd=Path(__file__).parents[1], capture_output=True, text=True, encoding="utf-8")
    assert (out.returncode, out.stdout.strip()) == (0, "went on 1500"), (out.returncode, out.stderr[-600:])
