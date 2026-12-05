"""A pinned command check with no `expect` is decided by its exit code: held exactly when its run exits 0, whatever it
prints, and not held at any other code, whatever it prints. Its issuer then need not write down how a program words its
success — every pinned suite was `…; echo "pytest exit=$?"` → `pytest exit=0`, the shell made to say the exit code as
text, and a summary line pinned as text breaks on the program's next version. A check with an expected text is decided
by that text as before, and an `exact` empty `expect` still pins an empty output. The run's record says which decided
it (`decided`), and an exit-decided pin holds only on the system's own run of it, never on the validator's word.

CONTROLS (each breaks its tests): `observe.holds` → `printed(…)` alone — the exit-0 and record tests; → True for an exit
pin — the exit-1 and record tests; → `rc == 0` for every pin — the text and exact-empty tests; drop `p.by_exit` from
`accounting.the_systems_run` — the exit-1 test; `_pin_row` carrying `p.expect` for `p.outcome` — the exit-0 test; drop
`decided` from `observe.run_checks`' row — the record test; `Probe.by_exit` ignoring `exact` — the exact-empty test;
exit pins out of `blind` in `with_engine_observations` — the own-run test; a command check refused without `expect` in
`procedure.criteria_without_procedure` — the admission test; `the_systems_run` reading a program not found as DECIDED —
the bare-program, not-found and packet tests, without its 126/127 guard for text pins — the text not-found test, or
reading a program the delivery lacks by its path as undecided — the path tests; `procedure.piped_exits` out of the
admission — the pipe tests, or `pipes_its_exit` reading every `|` — the admitted tests,
or a subshell `( … )` as a substitution — the subshell pipe tests; `must_show` telling a run that
decided nothing «does not hold» — the packet tests; `same_probe` without `by_exit` — the two-checks test;
`procedure.cannot_fail` without its exit arm — the constant-exit tests, with it for text pins too — the text-tail test;
`invariants.exits_0_always` reading no earlier exit — the admitted tests; the issuer's re-pin `pair` without `by_exit`
— the re-pin test."""
from __future__ import annotations

import json

import pytest

import gfso.decompose as DEC
import tests.test_a_root_expectation_is_derived_without_the_work as R

from gfso.core.protocol.accounting import the_systems_run, with_engine_observations
from gfso.core.protocol.procedure import admission_defects, probe_id, same_probe
from gfso.core.types import Criteria, Probe
from gfso.observe import observe_place
from gfso.packets import must_show
from gfso.workspaces import execution_of
from tests.support import committed
from tests.test_the_executor_starts_from_what_its_checks_print import _node
from tests.test_the_system_runs_an_exact_check_itself import _validated
import gfso.validate as VAL

#: prints what reads as a failure, and exits 0
GREEN_WORDED_RED = "cat out.txt && test -s out.txt"
#: prints what reads as a success, and exits 1
RED_WORDED_GREEN = "cat out.txt; exit 1"


def test_exit_0_holds_whatever_it_prints(tmp_path):
    out = _validated(tmp_path, "FAILED: 3 errors (a word of the program's, not its exit)", exact=False,
                     cmd=GREEN_WORDED_RED, expect="", cite="")
    assert out["verdict"] == "PASS", out


def test_exit_1_does_not_hold_whatever_it_prints(tmp_path):
    out = _validated(tmp_path, "5 passed in 0.1s ok pytest exit=0", exact=False, cmd=RED_WORDED_GREEN, expect="",
                     cite="5 passed in 0.1s ok pytest exit=0")
    assert out["verdict"] == "FAIL" and out["failed_criteria"] == ["c"], out
    assert "exited 1, not 0" in json.dumps(out), out


def test_a_text_expect_is_decided_by_its_text_as_before(tmp_path):
    """Its exit code decides nothing: a pin of text over a run that exits 1 and shows it holds."""
    assert _validated(tmp_path, "hello", exact=False, cmd="cat out.txt; exit 1")["verdict"] == "PASS"
    assert _validated(tmp_path / "2", "goodbye", exact=True, cmd="cat out.txt; exit 0")["verdict"] == "FAIL"


def test_an_exact_empty_expect_still_pins_an_empty_output(tmp_path):
    (tmp_path / "out.txt").write_text("")
    committed(tmp_path)
    e, t = _node({"behaviour": "silent", "command": "cat out.txt; exit 1", "expect": "", "exact": True})
    (row,) = observe_place(e, [t], str(tmp_path))["root"]
    assert row["decided"] == "text" and row["matched"] is True, row


def test_the_record_says_what_decided_it(tmp_path):
    (tmp_path / "out.txt").write_text("hello\n")
    committed(tmp_path)
    e, t = _node({"behaviour": "exits", "command": "cat out.txt"},
                 {"behaviour": "exits not", "command": "cat out.txt; exit 3"},
                 {"behaviour": "greets", "command": "cat out.txt", "expect": "hello"})
    rows = observe_place(e, [t], str(tmp_path))["root"]
    assert [(r["decided"], r["matched"]) for r in rows] == [("exit", True), ("exit", False), ("text", True)], rows
    # …and what the validator is told of it: its exit code, not a text
    p = t.spec.criteria[1].check[0]
    assert must_show(p, rows[1]).startswith("must exit 0") and "exited 3" in must_show(p, rows[1])


def test_an_exit_pin_holds_only_on_the_system_s_own_run(tmp_path, monkeypatch):
    """No system run of it: the validator's PASS decides nothing (N7), as for any pin."""
    def _no_shell(e):
        real, kind = VAL._observe_pins, type(execution_of(e))

        def _shell_less(*a, **k):
            with monkeypatch.context() as m:
                m.setattr(kind, "shell", lambda self: None)
                return real(*a, **k)
        monkeypatch.setattr(VAL, "_observe_pins", _shell_less)
    out = _validated(tmp_path, "anything", exact=False, cmd=GREEN_WORDED_RED, expect="", cite="anything", before=_no_shell)
    assert out["verdict"] is None, out
    assert f"pinned check {probe_id('c', {'command': GREEN_WORDED_RED})} did not decide it" in out["verdict_defects"]


def test_a_command_check_without_expect_is_admitted_and_a_bare_behaviour_is_not():
    exit_pin = Criteria("c", "the suite passes", check=(Probe("suite", "python -m pytest -q tests/x.py"),))
    assert admission_defects([exit_pin]) == []
    assert "would pin no check" in " ".join(admission_defects([Criteria("c", "d", check=(Probe("suite"),))]))
    e, t = _node({"behaviour": "suite", "command": "python -m pytest -q tests/x.py"})
    assert t.spec.criteria[0].check[0].by_exit
    e.stop()


# A program the system's place lacks, named bare, is the place's, not the work's: ⊥ for an exit-decided pin and an exact
# one alike; one the delivery had to put there, named by its path, is its FAIL as before.

@pytest.mark.parametrize("exact, expect", [(False, ""), (True, "hello")])
def test_a_bare_program_the_shell_did_not_find_is_no_verdict(tmp_path, exact, expect):
    out = _validated(tmp_path, "hello", exact=exact, cmd="no_such_tool_here -q", expect=expect, cite="hello")
    assert out["verdict"] is None and "the shell could not run the program" in out["verdict_defects"], out


@pytest.mark.parametrize("p", [Probe("b", "no_such_tool_here -q"), Probe("b", "no_such_tool_here", "hello", exact=True)])
def test_the_validator_is_not_told_such_a_pin_does_not_hold(p):
    row = {"rc": 127, "matched": False, "out": "[stderr] bash: no_such_tool_here: command not found",
           "printed": "\nbash: no_such_tool_here: command not found"}
    assert "does not hold" not in must_show(p, row), must_show(p, row)


@pytest.mark.parametrize("exact, expect", [(False, ""), (True, "hello")])
def test_a_program_the_delivery_lacks_fails(tmp_path, exact, expect):
    out = _validated(tmp_path, "hello", exact=exact, cmd="./prog", expect=expect, cite="hello")
    assert out["verdict"] == "FAIL" and out["failed_criteria"] == ["c"], out


def test_an_exact_empty_pin_and_an_exit_pin_of_one_command_are_two_checks():
    """`grep -n TODO *.c` over work with no TODO: exit 1, nothing printed — the exact empty pin holds, the exit pin not;
    taken for one observation, one run's row was laid over both."""
    cmd = "grep -n TODO *.c"
    quiet, by_exit = Probe("no TODO", cmd, "", exact=True), Probe("a TODO", cmd)
    assert same_probe(quiet) != same_probe(by_exit)
    cs = [Criteria("quiet", "no TODO", check=(quiet,)), Criteria("found", "a TODO", check=(by_exit,))]
    row = {"rc": 1, "printed": "\n", "out": ""}
    seen = {probe_id("quiet", quiet): {**row, "matched": True}, probe_id("found", by_exit): {**row, "matched": False}}
    said = [{"criterion": c.name, "verdict": "pass", "evidence": "ran it"} for c in cs]
    got = with_engine_observations(said, cs, None, seen)
    assert [e["verdict"] for e in got] == ["pass", "fail"], got


@pytest.mark.parametrize("cmd", [":", "exit 0", "true", "pytest -q; true", "pytest -q || true", "pytest -q; exit 0",
                                 'pytest -q; echo "exit=$?"'])
def test_an_exit_pin_whose_exit_is_constant_is_refused(cmd):
    said = " ".join(admission_defects([Criteria("c", "d", check=(Probe("suite", cmd),))]))
    assert "emits a constant" in said, said


@pytest.mark.parametrize("cmd", ["python -m pytest -q", "pytest -q || exit 1; echo ok", "pytest -q", "a || b",
                                 "set -o pipefail; pytest -q | tail -3", 'test "$(ls | wc -l)" -gt 2',
                                 "grep -q 'a|b' f"])
def test_an_exit_pin_that_can_exit_otherwise_is_admitted(cmd):
    assert admission_defects([Criteria("c", "d", check=(Probe("suite", cmd),))]) == []


# A pipe exits with its last stage: `pytest -q | tail -3` over a red suite exits tail's 0. Which stage decides is the
# command's meaning — under a `pipefail` the system imposed, `yes | head -1` failed correct work (141) — so the pin is
# refused, its issuer told the lifts.

@pytest.mark.parametrize("cmd", ["pytest -q 2>&1 | tail -3", "pytest -q | tee log", "make check |& tail",
                                 "(pytest -q | tail -3)", "cd sub && (pytest -q | tail -3)"])
def test_an_exit_pin_ending_in_a_pipe_is_refused_with_its_lifts(cmd):
    said = " ".join(admission_defects([Criteria("c", "d", check=(Probe("suite", cmd),))]))
    assert "ends in a pipe" in said and "set -o pipefail;" in said and "`expect`" in said, said


def test_an_exit_pin_holding_on_the_base_is_named_a_guard_that_must_be_shown_it_can_fail(monkeypatch):
    """`pytest -q` green before any work is a suite the work must keep green: a guard — and, like any check, one shown it
    can fail (`tests/test_a_check_holding_on_the_base_is_shown_it_can_fail.py`)."""
    c = Criteria("c", "the suite stays green", check=(Probe("suite", "pytest -q"),))
    pins = DEC.PinsOnTheBase(type("Place", (), {"files": "volume"})(), "/b")
    monkeypatch.setattr(pins, "_rows", lambda spec: [("root", c, c.check[0], {"rc": 0, "stdout": "1 passed"})])
    (said,) = pins.review({})["not_shown_to_fail"]
    assert "guards the work against breaking" in said and "`mutation`" in said, said
    assert admission_defects([c]) == []


def test_a_text_pin_may_pipe():
    assert admission_defects([Criteria("c", "d", check=(Probe("suite", "pytest -q | tail -3", "passed"),))]) == []


# A program not found (126/127) by no path of the delivery's: the place it runs in or the delivery may lack it, and
# which is undecided — ⊥, with that said; one the delivery had to put there, named by its path, is its FAIL.

@pytest.mark.parametrize("cmd", ["timeout 5 no_such_tool_here -q",
                                 r"printf 'echo hullo\nno_such_tool_here\n' > s.sh; bash s.sh"])
@pytest.mark.parametrize("exact, expect", [(False, ""), (True, "hello")])
def test_a_program_not_found_is_no_verdict_and_says_whose_is_undecided(tmp_path, cmd, exact, expect):
    out = _validated(tmp_path, "hello", exact=exact, cmd=cmd, expect=expect, cite="hello")
    assert out["verdict"] is None, out
    said = out["verdict_defects"]
    assert "`no_such_tool_here`" in said and "the delivery lacks it is undecided" in said, said


def test_a_text_pin_over_a_program_not_found_is_no_verdict_as_before(tmp_path):
    out = _validated(tmp_path, "hello", exact=False, cmd="timeout 60 no_such_tool_here -q", expect="hello", cite="hello")
    assert out["verdict"] is None, out
    # …the system's run is no output the validator decides from either (`PRINTED`): nothing of the delivery ran
    row = {"rc": 127, "matched": False, "printed": "timeout: failed to run command 'no_such_tool_here': No such file"}
    assert the_systems_run(Probe("b", "timeout 60 no_such_tool_here -q", "hello"), row) is None


def test_the_same_tail_under_a_text_expect_is_the_text_s_to_decide():
    assert admission_defects([Criteria("c", "d", check=(Probe("suite", "pytest -q; exit 0", "passed"),))]) == []


def test_an_issuer_re_pin_switching_an_empty_expect_to_exact_is_a_new_check(monkeypatch):
    """Exit code ↔ empty output: the re-pin decides the run otherwise, and under AUTO it is derived as any new pin."""
    monkeypatch.setattr(R, "OLD", {"behaviour": "b", "command": "./engine < q.sql"})
    out, t = R._accept(R._disputed(), probe={"behaviour": "b", "command": "./engine < q.sql", "expect": "",
                                             "exact": True})
    assert out["status"] == "would_narrow" and "derived_by" in out["why"], out
    assert t.spec.criteria[0].check[0].by_exit, "the user's check stands"
