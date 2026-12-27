"""A place that goes down while the system copies a built delivery is its project's stop, as it is at the checkout —
never the delivery's FAIL (§12.2: ⊥ is not an event; §12.8: a fail is an observed divergence). `PlaceUnavailable` is an
OSError, and the copy for the validator turned it into `NotTheDelivery` (a FAIL on every criterion, a round of the
executor's budget spent), the copy for a pinned check into rc 1 (canon audit 2026-12-01, X1)."""
import contextlib
from types import SimpleNamespace

import pytest

import gfso.adapters.execution as E
import gfso.observe as O
from gfso.adapters.snapshots import NotTheDelivery, copy_of
from gfso.core.types import Criteria, PlaceUnavailable, Probe

PIN = Criteria("c", check=(Probe("prints what is pinned", "echo OK", "OK"),))
CAUSES = {"the place down": lambda: PlaceUnavailable("box", "the daemon does not answer"),
          "the copy itself failing": lambda: OSError("a path past the system's limit")}


def _execution(tmp_path, cause):
    def copy_built(src, dst):
        raise cause()

    @contextlib.contextmanager
    def scratch(*a, **k):
        yield str(tmp_path)

    files = SimpleNamespace(mkdir=lambda p: None, is_dir=lambda p: False, seal_files=lambda base, laid: None)
    return SimpleNamespace(release=lambda tree: None, files=files, copy_built=copy_built, remove_tree=lambda p: None,
                           system_writes=E.ExecutionPort.system_writes.__get__(object()), scratch=scratch)


@pytest.mark.parametrize("cause", CAUSES)
def test_the_validators_copy_of_a_place_down_is_the_stop(tmp_path, cause):
    ex = _execution(tmp_path, CAUSES[cause])
    raised = PlaceUnavailable if cause == "the place down" else NotTheDelivery
    with pytest.raises((PlaceUnavailable, NotTheDelivery)) as got:
        with copy_of(tmp_path / "built", tmp_path / "copy", ex):
            pass
    assert type(got.value) is raised, f"{cause}: {type(got.value).__name__} — {got.value}"


@pytest.mark.parametrize("cause", CAUSES)
def test_a_pinned_checks_copy_of_a_place_down_reads_no_rc(tmp_path, cause):
    ex = _execution(tmp_path, CAUSES[cause])
    run = lambda: O._fresh_run(ex, "bash", PIN, PIN.check[0], str(tmp_path), 10, str(tmp_path), [])  # noqa: E731
    if cause == "the place down":
        with pytest.raises(PlaceUnavailable):
            run()
    else:
        assert run()["rc"] == 1, "a copy the delivery made impossible stays its FAIL, the cause said"


def _copied(tmp_path, run):
    ex = _execution(tmp_path, lambda: None)
    ex.copy_built = lambda src, dst: None
    ex.session = lambda tree: SimpleNamespace(run=run)
    return ex


@pytest.mark.parametrize("step", ["its inputs laid", "its command run"])
def test_every_later_step_of_a_check_lets_the_place_down_through(tmp_path, monkeypatch, step):
    """One door for the stop: past the copy, laying a check's inputs and running it raised the same `PlaceUnavailable`
    into «not run» / «could not run» rows — no verdict recorded as if the place had answered (critic over fa041604)."""
    down = PlaceUnavailable("box", "the daemon does not answer")

    def fail(*a, **k):
        raise down
    if step == "its inputs laid":
        monkeypatch.setattr(O, "materialize_inputs", fail)
    ex = _copied(tmp_path, fail if step == "its command run" else lambda *a, **k: SimpleNamespace(
        returncode=0, stdout="OK\n", stderr=""))
    with pytest.raises(PlaceUnavailable):
        O._fresh_run(ex, "bash", PIN, PIN.check[0], str(tmp_path), 10, str(tmp_path), [])
