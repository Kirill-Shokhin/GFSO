"""A test run its exit status decides owes no derivation, however late it is pinned; a value in the command still does.

A derivation shows an expectation blind to the delivered work by computing it (`engine.blind`). Of the test runner over
named test files, decided by its exit — `pytest …; echo "pytest exit=$?"` expecting `pytest exit=0`, or with no `expect`
— it could only print the constant `0`: «these tests pass» is not computed without running them, and `echo 0` lifted the
demand as well as any. So such a pin is admitted with no derivation (`blind.runs_tests`). A claim written into the
command (`test "$(prog)" = 7`, `| grep -qx rows=3`, an `assert` in `python -c`), echoed or not — beside a real test file
too: chained, on the next line, in a pinned input, in an option or a `-k` selection —, a run naming no test file, an
expectation on the output, an echo the `expect` does not mirror, and an `exact` one still owe theirs.
"""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso.core.types import State, TaskId
from tests.support import criterion
from tests.test_a_re_pin_is_written_blind_to_the_delivered_work import SIX
from tests.test_the_mode_decides_who_holds_what import _RISK, _engine, _kid

SIX_RUN = SIX["check"][0]["command"]
RUN, ECHO = "python -m pytest -q -p no:cacheprovider tests/test_restart.py", '; echo "pytest exit=$?"'
SUITE = RUN + ECHO
WAS = {"behaviour": "the suite passes", "command": SUITE.replace("restart", "start"), "expect": "pytest exit=0"}
BY_ITS_EXIT = {**WAS, "command": SUITE}
ON_ITS_OUTPUT = {"behaviour": "three rows", "command": "python count_rows.py", "expect": "rows=3"}
STILL_OWE = {
    "output": ON_ITS_OUTPUT,
    "value_in_test": {"behaviour": "b", "command": 'test "$(python prog.py)" = 7', "expect": ""},
    "value_in_grep": {"behaviour": "b", "command": "python count_rows.py | grep -qx rows=3", "expect": ""},
    "value_in_assert": {"behaviour": "b", "command": 'python -c "import m; assert m.f()==7"', "expect": ""},
    "value_in_test_echoed": {"behaviour": "b", "command": 'test "$(python prog.py)" = 7; echo "r=$?"', "expect": "r=0"},
    "value_in_assert_echoed": {"behaviour": "b", "command": 'python -c "import m; assert m.f()==7"; echo "r=$?"',
                               "expect": "r=0"},
    "expect_not_the_echo": {**BY_ITS_EXIT, "expect": "passed"},
    # …a value beside a real test file: before it, after it, on the next line, in a pinned file, in an option
    "value_then_tests": {"behaviour": "b", "command": f'test "$(python prog.py)" = 7 && {RUN}', "expect": ""},
    "tests_then_value": {"behaviour": "b", "command": f'{RUN} && test "$(python prog.py)" = 7', "expect": ""},
    "value_on_the_next_line": {**BY_ITS_EXIT, "command": f'{RUN}\ntest "$(python prog.py)" = 7{ECHO}'},
    "value_in_an_input": {**BY_ITS_EXIT, "command": f"python -m pytest -q {{inputs}}/test_rows.py{ECHO}",
                          "inputs": {"test_rows.py": "def test_rows():\n    assert 3 == 3\n"}},
    "inputs_named_unpinned": {**BY_ITS_EXIT, "command": f"python -m pytest -q {{inputs}}/test_rows.py{ECHO}"},
    "inputs_pinned_beside":{**BY_ITS_EXIT, "inputs": {"rows.txt": "3\n"}},
    "value_in_an_option":{**BY_ITS_EXIT, "command": f"{RUN} --rows=3{ECHO}"},
    "value_in_a_selection": {**BY_ITS_EXIT, "command": f"{RUN} -k rows_3{ECHO}"},
    "no_named_file": {**BY_ITS_EXIT, "command": f"python -m pytest -q{ECHO}"},
    "exact": {**BY_ITS_EXIT, "exact": True},
}


def _checked_by(probe):
    return {**SIX, "check": [probe]}


def _beside_a_done_sibling():
    """`a` and `c` co-cover `ta`, `c` pinned by a suite's exit; `a` delivered and passed: DONE, its work what `c`'s
    check of `ta` validates. All held by `engineering`, an agent under its own name — no machine, whose roles the door
    locks (§10.4) and whose parts go to another executor (§10.3)."""
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("ta", "A")]},
                           assignee="engineering")
    e.wait_idle()
    assert T.signal(e, "root", "ACCEPT", "engineering").get("accepted")
    T.decompose(e, "root", [{**_kid(k, ["ta"], spec, description=f"part {k}"), "assignee": "engineering"}
                            for k, spec in (("a", SIX), ("c", _checked_by(WAS)))], accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    assert _pins(e) == [WAS["command"]]
    for sig, kw in (("ACCEPT", {}), ("DELIVER", {"result": "done"})):
        assert T.signal(e, "a", sig, "engineering", **kw).get("accepted"), sig
        e.wait_idle()
    T.record_verdict(e, "a", "PASS", reviewer="validator", observed={"g": {"note": f"ran {SIX_RUN} and read 6",
                                                                          "ran": [SIX_RUN]}})
    assert T.signal(e, "a", "PASS", "engineering").get("accepted")
    e.wait_idle()
    assert e.graph.get_task(TaskId("a")).state == State.DONE
    return e


def _re_pin_c(e, probe):
    return T.decompose(e, "root", [{**_kid("c", ["ta"], _checked_by(probe), description="part c"),
                                    "assignee": "engineering"}], accepted_risks=_RISK, agent="engineering")


def _pins(e):
    return [p.command for p in e.graph.get_task(TaskId("c")).spec.criteria[0].check]


def test_a_re_pin_its_exit_decides_is_admitted_with_no_derivation(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _beside_a_done_sibling()
    _re_pin_c(e, BY_ITS_EXIT)
    assert _pins(e) == [SUITE]


@pytest.mark.parametrize("probe", STILL_OWE.values(), ids=STILL_OWE)
def test_a_re_pin_whose_value_a_derivation_computes_still_owes_it(monkeypatch, probe):
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _beside_a_done_sibling()
    with pytest.raises(ValueError, match="derived_by") as refused:
        _re_pin_c(e, probe)
    assert probe["command"][:80] in str(refused.value)
    assert _pins(e) == [WAS["command"]]
