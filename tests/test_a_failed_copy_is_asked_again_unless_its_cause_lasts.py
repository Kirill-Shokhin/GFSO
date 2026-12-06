"""A copy of the delivery that failed (`snapshots.Uncopied`) is no verdict on it. For a cause a wait lifts — a Docker or
git error, a pack outrunning its time, a full disk — the validation is not started (`NOT_STARTED`), nothing recorded, the
validator asked again until VALIDATING's bound ends the wait (§2.3, §12.2), the wait named by no usage limit. For a cause no
wait lifts — no commit recorded, the delivery in no store, an object of it missing, the declared interpreter not there —
it is ⊥ at once, its cause for the issuer: asked again, it waited out VALIDATING's whole bound. Which cause lasts is said
where it is raised (`Uncopied.lasting`), where it is known.

CONTROLS (run): mark every `uncopied` call `STRUCTURAL` (as before) and the asked-again test goes red, mark none and the
no-wait test goes red; drop the `lasting` of `Unlent` or of `store.Absent`'s raise and the which-causes test goes red."""
from __future__ import annotations

import errno
import subprocess
from pathlib import Path

import pytest

import gfso.adapters.hostpython as HP
import gfso.adapters.snapshots as S
import gfso.delegate as D
import gfso.store as ST
import gfso.validate as VAL
from gfso.adapters.hostpython import Unlent
from gfso.adapters.snapshots import Uncopied
from gfso.store import Absent
from gfso.core.types import TaskId
from tests.test_a_door_refusal_ends_at_once_with_its_cause import _delivered, _recorded
from tests.test_an_account_limit_is_no_answer import _LimitedProvider


def test_a_copy_failed_for_a_cause_not_the_deliverys_is_asked_again_and_records_nothing(tmp_path, monkeypatch):
    e, agents = _delivered(tmp_path)

    def uncopied(*a, **k):
        raise Uncopied("docker exec: the daemon did not answer")
    monkeypatch.setattr(VAL, "_the_build", uncopied)
    said = []
    e.emit_info = lambda src, msg: said.append(msg)
    assert VAL.auto_validate(e, "kid", agents, _llm=_LimitedProvider()) == VAL.NOT_STARTED
    assert e.rejected_report("kid") is None and any("could not be copied" in m for m in said), said
    D.Dispatcher(e, agents, runner=lambda *a: None)._after_no_verdict(TaskId("kid"), "k", VAL.NOT_STARTED, "the validator's")
    assert "usage limit" not in said[-1] and "asked again" in said[-1], said[-1]
    e.stop()


def test_a_copy_failed_for_a_cause_no_wait_lifts_ends_at_once_with_its_cause(tmp_path, monkeypatch):
    e, agents = _delivered(tmp_path)

    def absent(*a, **k):
        raise Absent("the delivery 0123456789ab is in no store and no place gives it whole")
    monkeypatch.setattr(VAL, "_the_build", absent)
    assert VAL.auto_validate(e, "kid", agents, _llm=_LimitedProvider()) == VAL.BOTTOM
    assert _recorded(e, "is in no store"), e.rejected_report("kid")
    e.stop()


def test_which_causes_of_no_copy_last_is_said_where_each_is_raised(monkeypatch):
    with pytest.raises(Uncopied) as no_commit:
        with S.snapshot("a", "b", None, delivered=None):
            pass
    assert no_commit.value.lasting
    monkeypatch.setattr(HP, "judge_python", lambda: "py")
    for why, lasting in ((subprocess.TimeoutExpired("venv", 60), False), (OSError(errno.ENOSPC, "no space"), False),
                         (OSError("venv exited 1: [Errno 28] No space left on device"), False),
                         (OSError("venv exited 1"), False), (OSError(errno.EACCES, "held by another process"), False),
                         (FileNotFoundError(errno.ENOENT, "no such interpreter"), True),
                         (OSError("venv exited 1: No module named venv"), True), ("no interpreter in it", True)):
        with pytest.raises(Unlent) as unlent:
            HP._unmade("at", "py", why)
        assert unlent.value.lasting is lasting, why
        monkeypatch.setattr(S, "on_host", lambda _: True)
        monkeypatch.setattr(S, "lend_interpreter", lambda *_: (_ for _ in ()).throw(unlent.value))
        with pytest.raises(Uncopied) as copy:
            S.lend_to_copy(Path("at"), None)
        assert copy.value.lasting is lasting, why
    monkeypatch.setattr(ST, "_where", lambda *_: ("store", None))
    monkeypatch.setattr(ST, "_kept_first", lambda *_: None)
    monkeypatch.setattr(ST, "_whole", lambda *_: False)
    monkeypatch.setattr(ST, "_candidates", lambda *_: [("base", None)])
    gone, docker = "fatal: missing blob object 0123", "docker exec: the daemon did not answer"
    for said, lasting in (((gone, gone), True), (("not whole there", gone), True), ((gone, docker), False)):
        answers = iter(said)
        monkeypatch.setattr(ST, "_keep", lambda *_: (_ for _ in ()).throw(OSError(next(answers))))
        with pytest.raises(Absent) as absent:
            ST.held(None, None, "0123456789ab", ("place", None))
        assert absent.value.lasting is lasting, said


def test_a_copy_that_cannot_take_its_streamed_objects_is_no_loss_of_the_store(tmp_path):
    """A pack stream cut after its header — the copy's disk full, the pipe ended, its pack side dead — is a cause a wait
    lifts: the take exits with its own code, never the missing object's 7 that `_checkout` reads as `Lost`.
    CONTROL: on 9cb8a42e (index-pack's failure exited 7) red."""
    import subprocess, sys
    from gfso.adapters import snapshots
    cut = b"PACK\x00\x00\x00\x02\x00\x00\x00\x05"
    r = subprocess.run([sys.executable, "-I", "-c", snapshots._CHECKOUT, "take", str(tmp_path / "copy"), "0" * 40,
                        "0" * 40], input=cut, capture_output=True)
    assert r.returncode == 8, (r.returncode, r.stdout, r.stderr)
    assert "could not be taken into the copy" in r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace")
