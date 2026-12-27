"""A derivation refused for its exit says what it printed and how it is written instead.

The proof that a judge script's pin is wrong is the judge refusing what correct work prints — and a judge refuses by its
exit code, its reason on stdout. Quoted `exited 1: ''`, the refusal named neither, and an issuer re-sent the same correct
proof five times: a refusal names a lift its sender can make truthfully (§12.16 (ii)). The lift is run here as it is
taught: it shows a wrong pin wrong and a right one right, and masks no step that broke before the judge.
"""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from gfso.core.protocol.procedure import DERIVED_EXITS_0
from gfso.core.types import Criteria, Probe
from gfso.derivations import derivation
from gfso.engine.blind import unshown

#: Judges that refuse by their exit: one says why on stdout, one says nothing.
TALKING = 'read got < "$1"; [ "$got" = "$2" ] && echo ok || { echo "want $2, got $got"; exit 1; }\n'
SILENT = 'read got < "$1"; [ "$got" = "$2" ]\n'

#: The forms the sentence teaches, in its order: for a pin with an `expect`, for one its exit code decides.
BY_TEXT, BY_EXIT = re.findall(r"`([^`]*<judge>[^`]*)`", DERIVED_EXITS_0) or ("", "")
BROKEN = "python3 -c 'print(1/0)'"


def _judged(want, judge=TALKING, expect="ok"):
    return Criteria("g", "counts the files", check=(Probe.of({
        "behaviour": "counts", "command": f"./count > out; sh {{inputs}}/check.sh out {want}", "expect": expect,
        "inputs": [{"path": "check.sh", "content": judge}]}),))


def _as_taught(form, pin, prints="echo 2"):
    """The taught form over `pin`'s own judge, handed what correct work prints."""
    assert form, DERIVED_EXITS_0
    return form.replace("…", prints).replace("<judge>", f"sh {{inputs}}/check.sh out {pin.check[0].command[-1]}")


def _read(old, new, *hows):
    pins = [new, *([old] if old else [])]
    return unshown((old,) if old else (), SimpleNamespace(criteria=(new,)), derivation(
        [{"criterion": "g", "probe": c.check[0].command, "derived_by": how} for c, how in zip(pins, hows)]))


#: The pin counted the tool's own output file; correct work prints 2.
WRONG, RIGHT = _judged("3"), _judged("2")
BARE = "echo 2 > out; sh {inputs}/check.sh out "
#: A pin put in place of a right one, itself honestly shown.
OTHER = Criteria("g", "counts the files", check=(Probe.of({"behaviour": "b", "command": "./count --all", "expect": "hi"}),))


def test_the_refusal_carries_what_the_judge_printed_and_the_lift():
    why = _read(WRONG, RIGHT, BARE + "2", BARE + "3")
    assert "exited 1, not 0, printing 'want 3, got 2'" in why, why
    assert why.count(DERIVED_EXITS_0) == 1, why


def test_a_derivation_that_could_not_run_still_says_its_errors():
    why = _read(None, RIGHT, "echo broken >&2; exit 3")
    assert "exited 3, not 0, printing ''" in why and "'broken'" in why, why


@pytest.mark.parametrize("form,judge,expect", [(BY_TEXT, TALKING, "ok"), (BY_EXIT, TALKING, ""), (BY_EXIT, SILENT, "")],
                         ids=["a text pin", "an exit pin, its judge talking", "an exit pin, its judge silent"])
def test_the_form_taught_lifts_the_true_proof_and_no_other(form, judge, expect):
    wrong, right = _judged("3", judge, expect), _judged("2", judge, expect)
    assert _read(wrong, right, _as_taught(form, right), _as_taught(form, wrong)) is None
    assert "was right" in _read(right, OTHER, "echo hi", _as_taught(form, right))
    assert "not the expectation" in _read(None, wrong, _as_taught(form, wrong))


@pytest.mark.parametrize("form,expect", [(BY_TEXT, "ok"), (BY_EXIT, "")], ids=["a text pin", "an exit pin"])
def test_a_step_that_breaks_before_the_judge_is_not_masked(form, expect):
    right = _judged("2", expect=expect)
    why = _read(right, OTHER, "echo hi", _as_taught(form, right, BROKEN))
    assert why and "exited 1, not 0" in why and "ZeroDivisionError" in why, why
