"""A pinned check not `exact` is decided by the system itself: its `expect` is a part of what a passing run prints, so
a run that printed no such part — some other text, or nothing — failed it, whatever the validator says; no reader
guesses (§10.2's check is the system's run where it decides). Measured (wc4, 12-05): a pin whose `expect` said in words
what its own `2>/dev/null` threw away printed nothing; read as nothing decided, it went ⊥ twice and the validation gave
up, the root left in VALIDATING. Against a crooked check the executor's move is CHALLENGE, never a reader's guess.

CONTROL: give `the_systems_run` back its reading of a non-exact pin's miss as the validator's (`return None` for it)
and every case here is ⊥, not FAIL."""
import pytest

from gfso.core.protocol.accounting import with_engine_observations
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import Criteria, Probe

PIN = Probe(behaviour="the check passes", command="python check.py", expect="ok")
ONE = Criteria("one", "it checks", check=(PIN,))
PID = probe_id("one", PIN)


def _row(printed: str) -> dict:
    return {"rc": 1, "out": printed, "printed": printed + "\n" if printed else "", "stdout": printed, "stderr": "",
            "matched": False}


def _laid(command: str, printed: str, system: str | None, crits=(ONE,), parts=None, pid=PID, verdict="pass"):
    said = [{"criterion": "one", "verdict": verdict, "evidence": "it holds", "probe": [
        {"behaviour": "the check passes", "command": command, "expect": printed}]}]
    (e,) = with_engine_observations(said, list(crits), parts, {pid: _row(system) if system is not None else
                                                                     {"note": "not run: the place is down"}})
    return e


@pytest.mark.parametrize("command, quoted, ran", [
    ("ls", "check.py", "bad"),                                                  # a pass quoting another command
    ("python check.py", "ok", "Traceback: 3 failed"),                           # an invented output under the pin's
    ("python check.py", "3 passed", "3 passed, 0 errors"),                      # its run quoted, no part of `ok` in it
    ("ls | grep -c tmp", "0", "Ran 10 tests in 0.01s\nFAILED (failures=3)"),    # an unrelated substring
])
def test_a_run_printing_no_part_of_its_expect_is_the_deliverys_fail_over_any_pass(command, quoted, ran):
    e = _laid(command, quoted, ran)
    assert e["verdict"] == "fail" and e.get("over_a_pass") and PID in str(e["divergences"]), e


def test_a_parts_run_is_read_by_the_same_rule():
    part = Criteria("p", "the part checks", check=(PIN,))
    e = _laid("ls", "check.py", "bad", crits=(Criteria("one", "it holds"),), parts={"one": [part]},
              pid=probe_id("p", PIN))
    assert e["verdict"] == "fail", e


def test_wc4_a_pin_whose_expect_its_own_command_throws_away_is_a_fail_never_undecided():
    wc4 = Probe(behaviour="a missing file is an error", command="python wc.py no_such_file.txt 2>/dev/null",
                expect="stdout is empty and the error message appears on stderr")
    one = Criteria("one", "a missing file is an error", check=(wc4,))
    e = _laid(wc4.command, wc4.expect, "", crits=(one,), pid=probe_id("one", wc4))
    assert e["verdict"] == "fail", e


def test_a_run_the_system_could_not_make_still_decides_nothing():
    e = _laid("python check.py", "ok", None)
    assert e["verdict"] == "undecidable", e
