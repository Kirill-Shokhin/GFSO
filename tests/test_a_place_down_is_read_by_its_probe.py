"""A place is down when its own probe says so, never on words alone. The stderr of a copy, a check's run or a file
operation carries what the session's code printed and the names of the delivery's files: read by the words alone, a
delivery naming a directory «error during connect» turned its own FAIL into the project's stop (critic over cd3347a3,
reproduced); and a daemon lost DURING a copy or a run, its words not read at all, was the delivery's FAIL / a pin's rc 1
(canon audit 2026-12-01, X1's rest). One predicate (`place_down`): the words ask, the probe (`unavailable`) decides."""
from types import SimpleNamespace

import pytest

import gfso.adapters.execution as E
from gfso.core.types import PlaceUnavailable

DAEMON = "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?"
A_NAME = "cp: cannot create directory '/w/copy/a/error during connect/z': File name too long"
CASES = {"the daemon gone, its probe agreeing": (DAEMON, "the daemon does not answer", PlaceUnavailable),
         "the same words, the place answering": (DAEMON, None, None),
         "a delivery's file named so, the place answering": (A_NAME, None, None)}


def _box(probe, stderr: str):
    box = E.ContainerExecution.__new__(E.ContainerExecution)
    box.name, box.python, box.container = "box", "python3", "gfso-box"
    box.unavailable = lambda storage=False: probe
    box.bytes_call = lambda *a, **k: SimpleNamespace(returncode=1, stderr=stderr.encode(), stdout=b"")
    return box


@pytest.mark.parametrize("case", CASES)
def test_a_copy_reads_the_place_down_by_its_probe(case):
    said, probe, raised = CASES[case]
    with pytest.raises(OSError) as got:
        _box(probe, said).copy_tree("/src", "/dst")
    assert type(got.value) is (raised or OSError), f"{case}: {type(got.value).__name__} — {got.value}"


@pytest.mark.parametrize("case", CASES)
def test_a_checks_run_reads_the_place_down_by_its_probe(monkeypatch, case):
    said, probe, raised = CASES[case]
    box = _box(probe, said)
    box._exec_argv = lambda *a, **k: (["docker", "exec"], {})
    box.to_outside = lambda s: s
    box.parent = "/"
    monkeypatch.setattr(E, "run_printing", lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr=said))
    if raised:
        with pytest.raises(PlaceUnavailable):
            box.run(["true"], cwd="/w", timeout=10)
    else:
        assert box.run(["true"], cwd="/w", timeout=10).returncode == 1, "the run's own outcome, as it printed"


@pytest.mark.parametrize("case", CASES)
def test_a_file_operation_reads_the_place_down_by_its_probe(case):
    said, probe, raised = CASES[case]
    box = _box(probe, said)
    calls, answer = [], box.bytes_call
    box.bytes_call = lambda *a, **k: (calls.append(1), answer())[1]
    files = E.ContainerFiles(box)
    if raised:
        with pytest.raises(PlaceUnavailable):
            files._run(box, "/w", "is_dir", "/w/x")
    else:
        assert files._run(box, "/w", "is_dir", "/w/x").returncode == 1, "not there: the operation's own answer"
        # …asked once more first: a daemon back between the call and its probe answers the truth the second time
        assert len(calls) == 2, calls
