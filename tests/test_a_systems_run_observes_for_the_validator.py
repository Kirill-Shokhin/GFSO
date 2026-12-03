"""A pinned check the system ran on this delivery and recorded as holding observes for the validator that cites it, with
or without a shell of its own: its packet hands that run and says «never run it again».

Measured twice: a report judging every criterion from the system's runs was refused — «this validation run's tool ledger
records no shell at all» — though it carried those runs `held: true`. The packet shows no output of a run decided by its
exit code or matched whole («it exited 0», «it MATCHED»), so the citation quoted none, and only one quoting a part of
the output read as the system's run (`system_ran`). Read by the command and the record of this delivery's run, never by
the report's words; what it printed stands as the record has it.

The rule it narrows (`unrun_probes`): a PASS on a command nobody ran is no PASS. CONTROLS, each turning its test red: drop
the `by_record` arm of `_as_the_systems` — the citation tests; build `_held_commands` over the failing runs too — the
run that did not hold, or not over `not_held` — the command pinned twice; match a part of the command — the other
command's; keep the report's words — the record's; read a FAIL's citation so — the refutation's."""
from __future__ import annotations

import pytest

from gfso.core.protocol.accounting import as_recorded, with_engine_observations
from gfso.core.protocol.invariants import underprobed, unrun_probes
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import Criteria, Probe
from gfso import tools as T
from tests.test_validate_result import _eng

NO_SHELL = {"Read": 2, "StructuredOutput": 1}
CMD = "python check.py --all"
HELD = {"rc": 0, "out": "3 passed", "printed": "3 passed\n", "matched": True}
QUIET = {"rc": 0, "out": "", "printed": "", "matched": True}
BROKE = {"rc": 1, "out": "Traceback", "printed": "Traceback\n", "matched": False}
PINS = {"exit": Probe("it checks", CMD), "exact": Probe("it checks", CMD, "3 passed", exact=True),
        "text": Probe("it checks", CMD, "passed")}


def _laid(pin, row, command=CMD, printed="exit 0", verdict="pass", extra=(), rows=None):
    """The report on `one`, which rests on `pin`, and on `two`, which pins nothing, both citing `command`."""
    crits = [Criteria("one", "it checks", check=(pin, *extra)), Criteria("two", "it checks all")]
    said = [as_recorded({"criterion": c.name, "verdict": verdict, "evidence": "the system's run", "divergences": [],
                         "observations": [{"behaviour": "it checks", "command": command, "printed": printed}]})
            for c in crits]
    seen = {probe_id("one", pin): row} if row else {}
    return with_engine_observations(said, crits, {}, {**seen, **(rows or {})})


@pytest.mark.parametrize("pin, row", [("exit", HELD), ("exit", QUIET), ("exact", HELD), ("text", HELD)])
@pytest.mark.parametrize("printed", ["exit 0", "MATCHED — decided, it holds", "3 passed", ""])
def test_a_citation_of_a_run_that_held_is_observed_with_no_shell(pin, row, printed):
    whole = _laid(PINS[pin], row, printed=printed)
    assert [e["verdict"] for e in whole] == ["pass", "pass"]
    assert unrun_probes(whole, NO_SHELL) == [] and underprobed(whole) == {}, whole


def test_what_the_record_says_it_printed_stands_where_the_reports_words_are_not_in_it():
    whole = _laid(PINS["text"], HELD, printed="999 passed, all perfect")
    assert "999" not in str([e["probe"] for e in whole]), whole
    (quoted, *_), _ = (e["probe"] for e in _laid(PINS["text"], HELD, printed="3 passed"))
    assert quoted["expect"] == "3 passed" and quoted["system_ran"]


@pytest.mark.parametrize("row", [BROKE, {"note": "not run: no shell"}, {**BROKE, "rc": 127, "printed": ""}, None])
@pytest.mark.parametrize("pin", list(PINS))
def test_a_run_that_did_not_hold_or_decided_nothing_observes_no_pass(pin, row):
    whole = _laid(PINS[pin], row)
    assert "two" in unrun_probes(whole, NO_SHELL), whole
    assert row is None or whole[0]["verdict"] != "pass"


@pytest.mark.parametrize("command", ["python check.py", f"{CMD}; true", f"cd x && {CMD}", "ls"])
def test_a_command_neither_ran_is_unobserved_whatever_its_words_quote(command):
    whole = _laid(PINS["exit"], HELD, command=command, printed="3 passed")
    assert unrun_probes(whole, NO_SHELL) == ["one", "two"], whole
    assert unrun_probes(whole, {**NO_SHELL, "Bash": 1}) == []


def test_a_command_pinned_twice_is_a_run_that_held_only_where_every_pin_of_it_held():
    """One command under two expectations: one holds, one does not — its record does not say it held."""
    other = Probe("it is clean", CMD, "0 warnings")
    whole = _laid(PINS["text"], HELD, printed="exit 0", extra=(other,))
    assert unrun_probes(whole, NO_SHELL) == []          # …the other not run: no record of it
    c = Criteria("three", "it is clean", check=(other,))
    crits = [Criteria("one", "it checks", check=(PINS["text"],)), c, Criteria("two", "it checks all")]
    said = [as_recorded({"criterion": "two", "verdict": "pass", "evidence": "x", "divergences": [], "observations": [
        {"behaviour": "it checks", "command": CMD, "printed": "exit 0"}]})]
    whole = with_engine_observations(said, crits, {}, {probe_id("one", PINS["text"]): HELD,
                                                       probe_id("three", other): {**HELD, "matched": False}})
    assert unrun_probes(whole, NO_SHELL) == ["two"], whole


def test_a_report_cannot_say_a_run_held():
    crits = [Criteria("one", "it checks", check=(PINS["exit"],)), Criteria("two", "it checks all")]
    said = [{"criterion": "two", "verdict": "pass", "evidence": "x", "behaviours": ["it checks"], "probe": [
        {"behaviour": "it checks", "command": CMD, "expect": "exit 0", "held": True, "system_ran": True}]}]
    whole = with_engine_observations(said, crits, {}, {probe_id("one", PINS["exit"]): BROKE})
    assert unrun_probes(whole, NO_SHELL) == ["two"]


def test_a_refutation_keeps_its_own_words():
    """A FAIL's observation is its evidence: a validator's own run that differed is not written over by the system's."""
    whole = _laid(PINS["text"], HELD, printed="IndexError", verdict="fail")
    assert [e["probe"][0]["expect"] for e in whole] == ["IndexError", "IndexError"], whole


def test_a_shell_less_verdict_over_the_systems_runs_is_recorded():
    """The measured refusal, through the record."""
    e = _eng()
    T.create_task(e, "n", {"description": "x", "criteria": [
        {"name": "one", "description": "it checks", "check": [{"behaviour": "it checks", "command": CMD}]}]}, "alice")
    T.signal(e, "n", "ACCEPT", "alice")
    T.signal(e, "n", "DELIVER", "alice", result="check.py checks all three")
    t = e.graph.get_task("n")
    said = [as_recorded({"criterion": "one", "verdict": "pass", "evidence": "the system's run held", "divergences": [],
                         "observations": [{"behaviour": "it checks", "command": CMD, "printed": "exited 0"}]})]
    whole = with_engine_observations(said, t.spec.criteria, {}, {probe_id("one", t.spec.criteria[0].check[0]): QUIET})
    e.record_exec_verdict("n", "PASS", [], "val-1", per_criterion=whole, tools_used=NO_SHELL, require_probe=True)
    assert e.get_exec_verdict("n")["verdict"] == "PASS"
    e.stop()
