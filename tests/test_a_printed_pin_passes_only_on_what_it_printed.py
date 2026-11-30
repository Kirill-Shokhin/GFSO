"""A pinned check the system ran whose output its `expect` — a substring proxy — does not match (PRINTED) is the
validator's to decide from that output (§10.2): its criterion passes only where an observation of the report quotes, in
`printed`, a part of what that run printed. With nothing replacing `_reproduced` (B3), a validator passed it on its word
alone: on `ls → check.py`, or on the pin's own command with an invented `printed: ok` over a run that printed
`Traceback: 3 failed` (critic over B3). A validator's observation is the system's run (`system_ran`) only where what
it says printed is in that run's output.

CONTROLS: drop the `bare` rule in `with_engine_observations` — the two critic cases pass, red; stamp `system_ran` by the
command alone — the invented output reads as the system's, red."""
from gfso.core.protocol.accounting import with_engine_observations
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import Criteria, Probe

PIN = Probe(behaviour="the check passes", command="python check.py", expect="ok")
ONE = Criteria("one", "it checks", check=(PIN,))
PID = probe_id("one", PIN)


def _row(printed: str) -> dict:
    return {"rc": 1, "out": printed, "printed": printed + "\n", "stdout": printed, "stderr": "", "matched": False}


def _laid(command: str, printed: str, system: str, crits=(ONE,), parts=None, pid=PID):
    said = [{"criterion": "one", "verdict": "pass", "evidence": "it holds", "probe": [
        {"behaviour": "the check passes", "command": command, "expect": printed}]}]
    (e,) = with_engine_observations(said, list(crits), parts, {pid: _row(system)})
    return e


def test_a_pass_quoting_nothing_the_run_printed_is_undecided():
    e = _laid("ls", "check.py", "bad")
    assert e["verdict"] == "undecidable" and PID in str(e["on_no_delivery"]), e


def test_an_invented_output_under_the_pins_command_is_neither_the_systems_nor_a_pass():
    e = _laid("python check.py", "ok", "Traceback: 3 failed")
    assert e["verdict"] == "undecidable", e
    assert not any(p.get("system_ran") for p in e["probe"] if p.get("expect") == "ok"), e["probe"]


def test_a_pass_quoting_the_runs_output_stands_and_reads_as_that_run():
    e = _laid("python check.py", "3 passed", "3 passed, 0 errors")
    assert e["verdict"] == "pass", e
    assert any(p.get("system_ran") for p in e["probe"] if p.get("expect") == "3 passed"), e["probe"]


def test_a_parts_printed_row_is_read_by_the_same_rule():
    part = Criteria("p", "the part checks", check=(PIN,))
    e = _laid("ls", "check.py", "bad", crits=(Criteria("one", "it holds"),), parts={"one": [part]},
              pid=probe_id("p", PIN))
    assert e["verdict"] == "undecidable", e


def test_an_unrelated_observation_quoting_a_substring_does_not_pass_the_pin():
    """Only an observation of the pin's own command quotes its run: any observation's `printed` counted, and `ls | grep
    -c tmp` → `0` passed a run that printed `Ran 10 tests` / `FAILED (failures=3)` (critic over 156d05c3)."""
    e = _laid("ls | grep -c tmp", "0", "Ran 10 tests in 0.01s\nFAILED (failures=3)")
    assert e["verdict"] == "undecidable" and PID in str(e["on_no_delivery"]), e
