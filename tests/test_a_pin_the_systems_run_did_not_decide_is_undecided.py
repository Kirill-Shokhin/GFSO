"""A pinned check the system's own run on the delivery did not decide — not run, a bare-named program the shell did not
find — leaves every criterion resting on it ⊥ with the system's reason, whatever the validator ran
or cited (A1 (i), §2.3; Inv-2, §12.8): the role's run is another instrument than the one the record names (design N7,
traced r1: ~10 min of the role re-running a suite the system had not decided). A FAIL the validator showed with its
own evidence stands — a refutation is the text's, not the pin's. With no system run at all the role is the instrument.
The packet hands such a pin as undecided, never as a command to run. A run that ran and printed nothing decided: no part
of its `expect` printed, it failed the pin, exact or not (`accounting.the_systems_run`; wc4,
`test_a_printed_pin_passes_only_on_what_it_printed`) — the delivery's FAIL over the validator's PASS, never ⊥. Through a
whole validation: `test_the_system_runs_an_exact_check_itself` (no shell, a bare name not found, an empty output).

CONTROLS: main's `with_engine_observations` (79f3086e) — the three ⊥ tests go red; drop the evidenced-FAIL clause of its
⊥ branch — the FAIL tests; read a pin with no row as undecided — the no-system-run tests; main's `packets.py` — the
packet test; give `the_systems_run` back its ⊥ for a run that printed nothing (`return None` for it) — the silent-run
tests."""
from __future__ import annotations

import pytest

from gfso.core.protocol.accounting import with_engine_observations
from gfso.core.protocol.invariants import ON_NO_DELIVERY, PAST_BOUND
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import Criteria, Probe
from gfso.packets import validator_packet
from tests.test_a_pinned_check_the_system_ran_is_observed_once import CMD, node  # noqa: F401 — the fixture
from gfso.core.protocol.accounting import no_ask_changes

C = Criteria("c", "the suite passes", check=(Probe("the suite", CMD, "0 failed"),))
PID = probe_id("c", C.check[0])
PASS = [{"criterion": "c", "verdict": "pass", "evidence": "I ran it: 0 failed",
         "probe": [{"id": PID, "held": True, "expect": "0 failed"}]}]
FAIL = [{"criterion": "c", "verdict": "fail", "evidence": "test_x fails: AssertionError at x.py:3",
         "probe": [{"id": PID, "held": False}]}]
NOT_RUN = {"note": "not run: the delivery could not be copied"}
UNDECIDED = {"program not found": {"rc": 127, "printed": "pytest: command not found", "out": "", "matched": False}}
SILENT = {"rc": 0, "printed": "", "out": "", "matched": False}


def test_a_pass_over_a_pin_the_system_did_not_run_is_undecided():
    (got,) = with_engine_observations(PASS, [C], None, {PID: NOT_RUN})
    assert got["verdict"] == "undecidable" and PAST_BOUND not in got, got
    assert "could not be copied" in " ".join(got[ON_NO_DELIVERY]) and "could not be copied" in got["evidence"]


@pytest.mark.parametrize("why", list(UNDECIDED))
def test_a_pass_over_a_pin_whose_run_decided_nothing_is_undecided(why):
    (got,) = with_engine_observations(PASS, [C], None, {PID: UNDECIDED[why]})
    assert got["verdict"] == "undecidable" and got.get(ON_NO_DELIVERY), got


def test_a_pass_over_a_pin_whose_run_printed_nothing_is_the_deliverys_fail():
    (got,) = with_engine_observations(PASS, [C], None, {PID: SILENT})
    assert got["verdict"] == "fail" and got.get("over_a_pass") and ON_NO_DELIVERY not in got, got


@pytest.mark.parametrize("row", [NOT_RUN, *UNDECIDED.values(), SILENT])
def test_a_fail_the_validator_showed_stands(row):
    (got,) = with_engine_observations(FAIL, [C], None, {PID: row})
    assert got["verdict"] == "fail" and ON_NO_DELIVERY not in got, got


@pytest.mark.parametrize("observed", [None, {}])
def test_with_no_system_run_the_role_is_the_instrument(observed):
    (got,) = with_engine_observations(PASS, [C], None, observed)
    assert got["verdict"] == "pass", got


def test_the_packet_hands_an_undecided_pin_as_undecided_never_to_run(node):  # noqa: F811
    e, t, pid = node
    for s in (NOT_RUN, *UNDECIDED.values()):
        text = validator_packet(e, t, "built it", ".", seen={("root", pid): s})
        assert "NOT DECIDED by the system's run" in text and "undecided on the record whatever you run" in text, text
        assert f"run `{CMD}`" not in text, text
    silent = validator_packet(e, t, "built it", ".", seen={("root", pid): SILENT})
    assert "it does not hold" in silent and "NOT DECIDED by the system's run" not in silent, silent
    assert f"run `{CMD}`" in validator_packet(e, t, "built it", ".", seen=None)


def test_a_pin_the_system_could_not_run_takes_the_one_re_ask_as_any_undecided_entry():
    """Its cause is the system's — no shell, a copy not made, a program missing where it runs: an undecided entry, so
    the one ⊥ rule's one re-ask, then the ⊥ recorded by the count (`validate.after_no_verdict`), never re-asked to the
    end of VALIDATING's bound (critic over N7); it is no class recorded at once (`no_ask_changes`)."""
    c = Criteria("suite", "the suite passes", check=(Probe("the suite", "python -m pytest -q", "0 failed"),))
    pid = probe_id("suite", c.check[0])
    said = [{"criterion": "suite", "verdict": "pass", "evidence": "ran it", "behaviours": ["the suite"],
             "probe": [{"id": pid, "held": True}]}]
    (e,) = with_engine_observations(said, [c], {}, {pid: {"note": "not run: no shell to run it in"}})
    gaps = {"suite": list(e["on_no_delivery"])}
    assert gaps["suite"] and no_ask_changes(gaps, [e]) == "", "recorded at once, with no re-ask"
