"""A pinned check the system ran on this delivery and recorded as holding observes for the validator that cites it, with
or without a shell of its own: its packet hands that run and says «never run it again».

Measured twice: a report validating every criterion from the system's runs was refused — «this validation run's tool ledger
records no shell at all» — though it carried those runs `held: true`. The packet shows no output of a run decided by its
exit code or matched whole («it exited 0», «it MATCHED»), so the citation quoted none, and only one quoting a part of
the output read as the system's run (`system_ran`). Read by the command and the record of this delivery's run, never by
the report's words; the recorded outcome stands beside them.

The rule it narrows (`unrun_probes`): a PASS on a command nobody ran is no PASS. CONTROLS, each turning its test red: drop
the `by_record` arm of `_as_the_systems` — the citation tests; drop `not_held` or `rowless` of `_held_commands`, or let a
group's last row speak in `_held` — the failing run, the two bounds, the other inputs; read `_as_run` with its spaces
merged — the other spaces; match a part of the command — the other command's; write over the report's words, or over a
FAIL's — the words'; `near_pins` → "" — the near citation."""
from __future__ import annotations

import pytest

from gfso.core.protocol.accounting import as_recorded, with_engine_observations
from gfso.core.protocol.invariants import underprobed, unrun_probes, verdict_report_defects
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


def _laid(pin, row, command=CMD, printed="exit 0", verdict="pass"):
    """The report on `one`, which rests on `pin`, and on `two`, which pins nothing, both citing `command`."""
    crits = [Criteria("one", "it checks", check=(pin,)), Criteria("two", "it checks all")]
    said = [as_recorded({"criterion": c.name, "verdict": verdict, "evidence": "the system's run", "divergences": [],
                         "observations": [{"behaviour": "it checks", "command": command, "printed": printed}]})
            for c in crits]
    return with_engine_observations(said, crits, {}, {probe_id("one", pin): row} if row else {})


@pytest.mark.parametrize("pin, row", [("exit", HELD), ("exit", QUIET), ("exact", HELD), ("text", HELD)])
@pytest.mark.parametrize("printed", ["exit 0", "MATCHED — decided, it holds", "3 passed", ""])
def test_a_citation_of_a_run_that_held_is_observed_with_no_shell(pin, row, printed):
    whole = _laid(PINS[pin], row, printed=printed)
    assert [e["verdict"] for e in whole] == ["pass", "pass"]
    assert unrun_probes(whole, NO_SHELL) == [] and underprobed(whole) == {}, whole


def test_the_records_outcome_stands_beside_the_validators_words():
    """«FAILED (failures=3)» over a held run: the record decides, the words are not erased; none quoted, it is the record's."""
    (said, *_), _ = (e["probe"] for e in _laid(PINS["text"], HELD, printed="FAILED (failures=3)"))
    assert said["expect"] == "FAILED (failures=3)" and said["system_held"] == "passed" and "system_ran" not in said, said
    (silent, *_), _ = (e["probe"] for e in _laid(PINS["exit"], QUIET, printed=""))
    assert silent["expect"] == silent["system_held"] == "exit 0"
    (quoted, *_), _ = (e["probe"] for e in _laid(PINS["text"], HELD, printed="3 passed"))
    assert quoted["expect"] == "3 passed" and quoted["system_ran"]


def test_a_validator_with_a_shell_that_saw_otherwise_is_not_overruled():
    """Its divergence refutes its PASS and its FAIL stands, over a run recorded held; its own words reach the record."""
    c = Criteria("one", "it checks", check=(PINS["text"],))
    pid = probe_id("one", PINS["text"])
    entry = lambda v, d: as_recorded({"criterion": "one", "verdict": v, "evidence": "my run: FAILED (failures=3)",
                                      "divergences": d, "observations": [{"behaviour": "it checks", "command": CMD,
                                                                          "printed": "FAILED (failures=3)"}]})
    (failed,) = with_engine_observations([entry("fail", [])], [c], {}, {pid: HELD})
    assert failed["verdict"] == "fail" and failed["probe"][0]["expect"] == "FAILED (failures=3)"
    assert "system_held" not in failed["probe"][0]
    whole = with_engine_observations([entry("pass", ["3 failures"])], [c], {}, {pid: HELD})
    assert verdict_report_defects(["one"], "PASS", whole, [], require_probe=True), "its divergence was passed over"


@pytest.mark.parametrize("order", [0, 1])
@pytest.mark.parametrize("late", [{"note": "did not finish within 10 s", "timed_out": True, "whole": True}, BROKE,
                                  {"note": "not run: no shell"}])
def test_a_command_pinned_with_two_bounds_is_held_only_where_each_row_held(late, order):
    """Grouped by the probe without its bound, the last row spoke for both: a run past its bound was listed as held."""
    short, long = Probe("it checks", CMD, "passed", bound_s=10), Probe("it checks", CMD, "passed", bound_s=100)
    crits = [Criteria("a", "quick", check=(short,)), Criteria("b", "slow", check=(long,)), Criteria("two", "all")]
    said = [as_recorded({"criterion": c.name, "verdict": "pass", "evidence": "the system's run", "divergences": [],
                         "observations": [{"behaviour": "it checks", "command": CMD, "printed": "exit 0"}]}) for c in crits]
    rows = [(probe_id("a", short), late), (probe_id("b", long), HELD)]
    a, b, two = with_engine_observations(said, crits, {}, dict(rows[::-1] if order else rows))
    assert a["verdict"] != "pass" and not any(p.get("held") for p in a["probe"]), a
    assert "two" in unrun_probes([a, two], NO_SHELL), two
    if late is not BROKE:       # …a copy's failing run is the delivery's fail under both
        assert b["verdict"] == "pass" and any(p.get("held") for p in b["probe"]), "its own row held"
        said[1]["probe"][0]["expect"] = "3 passed"
        _, b, _ = with_engine_observations(said, crits, {}, dict(rows[::-1] if order else rows))
        assert b["probe"][0].get("system_ran"), "a quote of its own row is that run"


@pytest.mark.parametrize("printed", ["exit 0", "3 passed"])
def test_a_pin_over_other_inputs_is_not_observed_by_its_namesakes_run(printed):
    mine, other = (Probe("it checks", "check {inputs}/f", "passed", inputs=(("f", x),)) for x in "xy")
    crits = [Criteria("one", "it checks", check=(mine,)), Criteria("three", "it checks y", check=(other,))]
    said = [as_recorded({"criterion": c.name, "verdict": "pass", "evidence": "the system's run", "divergences": [],
                         "observations": [{"behaviour": "it checks", "command": mine.command, "printed": printed}]})
            for c in crits]
    whole = with_engine_observations(said, crits, {}, {probe_id("one", mine): HELD})
    assert "three" in unrun_probes(whole, NO_SHELL), whole
    both = with_engine_observations(said, crits, {}, {probe_id("one", mine): HELD, probe_id("three", other): HELD})
    assert unrun_probes(both, NO_SHELL) == [], "each over its own inputs ran and held"


@pytest.mark.parametrize("printed", ["exit 0", "3 passed"])
def test_a_command_with_other_spaces_is_another_command(printed):
    pin = Probe("it checks", "grep 'a b' f", "passed")
    whole = _laid(pin, HELD, command="grep 'a  b' f", printed=printed)
    assert unrun_probes(whole, NO_SHELL) == ["one", "two"], whole
    assert unrun_probes(_laid(pin, HELD, command=" grep 'a b' f\n", printed=printed), NO_SHELL) == []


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
        {"behaviour": "it checks", "command": CMD, "expect": "exit 0", "held": True, "system_ran": True, "system_held": "exit 0"}]}]
    whole = with_engine_observations(said, crits, {}, {probe_id("one", PINS["exit"]): BROKE})
    assert unrun_probes(whole, NO_SHELL) == ["two"]


def test_a_refutation_keeps_its_own_words():
    """A FAIL's observation is its evidence: a validator's own run that differed is not written over by the system's."""
    whole = _laid(PINS["text"], HELD, printed="IndexError", verdict="fail")
    assert [e["probe"][0]["expect"] for e in whole] == ["IndexError", "IndexError"], whole
    assert _laid(PINS["text"], HELD, printed="", verdict="fail")[1]["probe"][0]["expect"] == ""


@pytest.mark.parametrize("pin, said, near", [
    ("make -s prog\n./prog --all", "make -s prog ./prog --all", True), ("grep  -c x f", "grep -c x f", True),
    (CMD, "ls", False)])
def test_the_refusal_of_a_near_citation_names_the_pin_as_recorded(pin, said, near):
    e = _eng()
    T.create_task(e, "n", {"description": "x", "criteria": [
        {"name": "one", "description": "it checks", "check": [{"behaviour": "it checks", "command": pin}]}]}, "alice")
    T.signal(e, "n", "ACCEPT", "alice")
    T.signal(e, "n", "DELIVER", "alice", result="check.py checks all three")
    t = e.graph.get_task("n")
    whole = with_engine_observations([as_recorded({
        "criterion": "one", "verdict": "pass", "evidence": "the system's run held", "divergences": [],
        "observations": [{"behaviour": "it checks", "command": said, "printed": "exited 0"}]})],
        t.spec.criteria, {}, {probe_id("one", t.spec.criteria[0].check[0]): QUIET})
    with pytest.raises(ValueError) as refused:
        e.record_exec_verdict("n", "PASS", [], "val-1", per_criterion=whole, tools_used=NO_SHELL, require_probe=True)
    assert "no shell" in str(refused.value)
    assert (repr(t.spec.criteria[0].check[0].command) in str(refused.value)) == near, refused.value
    e.stop()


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
