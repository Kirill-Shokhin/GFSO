"""A validator that cites a pinned check the system's own run matched — as its packet asks: «cite it, never run it
again» — ran nothing and owes no shell: that probe is the system's observation (`SYSTEM_RAN`), not a command of the
role's, and `unrun_probes` does not read it. Measured live (ui stream, 2026-11-29): such a PASS was refused ⊥ — «its
probe names a command, and this validation run's tool ledger records no shell at all». A pass with any other command
probe in a shell-less run is still refused, and a report cannot mark its own probes so.

CONTROL: `unrun_probes` reading every command probe (main, 79f3086e) — the first test goes red."""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso.core.protocol.accounting import with_engine_observations
from gfso.core.protocol.invariants import SYSTEM_RAN
from tests.test_a_pinned_check_the_system_ran_is_observed_once import CMD, node  # noqa: F401 — the fixture
from gfso.core.types import Criteria, Probe
from gfso.core.protocol.invariants import unrun_probes
from gfso.core.protocol.procedure import probe_id

NO_SHELL = {"Read": 2, "Grep": 1}


def _recorded(e, t, pid, probe: dict):
    T.signal(e, "root", "ACCEPT", "me")
    T.signal(e, "root", "DELIVER", "me", result="built it")
    said = [{"criterion": "suite", "verdict": "pass", "evidence": "the system's run printed 5 passed, 0 failed",
             "behaviours": ["the suite"], "divergences": [], "probe": [probe]}]
    whole = with_engine_observations(said, t.spec.criteria, {}, {pid: {"matched": True, "rc": 0,
                                                                         "printed": "5 passed, 0 failed",
                                                                         "out": "5 passed, 0 failed"}})
    return e.record_exec_verdict("root", "PASS", [], "val-1", per_criterion=whole, tools_used=NO_SHELL,
                                 require_probe=True)


@pytest.mark.parametrize("by", ["id", "command"])
def test_a_pass_citing_the_systems_matched_run_is_recorded_with_no_shell(node, by):  # noqa: F811
    e, t, pid = node
    cite = {"id": pid} if by == "id" else {"command": CMD}
    _recorded(e, t, pid, {**cite, "behaviour": "the suite", "expect": "0 failed", "held": True})
    assert e.get_exec_verdict("root")["verdict"] == "PASS"


def test_a_pass_on_a_command_the_system_did_not_run_is_still_refused(node):  # noqa: F811
    e, t, pid = node
    with pytest.raises(ValueError) as ex:
        _recorded(e, t, pid, {"behaviour": "the suite", "command": "python -m pytest -q tests/other.py",
                              "expect": "0 failed"})
    assert "records no shell" in str(ex.value), str(ex.value)


def test_a_report_cannot_mark_its_own_probe_the_systems_run():
    c = Criteria("suite", "the suite passes", check=(Probe("the suite", CMD, "0 failed"),))
    forged = [{"criterion": "suite", "verdict": "pass", "evidence": "x",
               "probe": [{"command": "echo 0 failed", "expect": "0 failed", SYSTEM_RAN: True}]}]
    (got,) = with_engine_observations(forged, [c], {}, {})
    assert SYSTEM_RAN not in got["probe"][0], got


def test_another_criterions_pin_id_under_a_command_of_its_own_is_no_run_of_the_systems():
    """Critic over N7: a probe on an UNPINNED criterion carrying a matched pin's id beside its own command was marked the
    system's run, and a PASS with no shell went through on a command nobody ran. The mark is the pin's own, cited as
    itself, on the criterion it rests on."""
    a = Criteria("a", "A holds", check=(Probe("a", CMD, "0 failed"),))
    b = Criteria("b", "B holds")
    pid = probe_id("a", a.check[0])
    said = [{"criterion": "a", "verdict": "pass", "evidence": "cited", "probe": [{"id": pid}]},
            {"criterion": "b", "verdict": "pass", "evidence": "ran it",
             "probe": [{"id": pid, "command": "python -c 'print(42)'", "expect": "42"}]},
            ]
    whole = with_engine_observations(said, [a, b], {}, {pid: {"matched": True, "rc": 0, "printed": "0 failed",
                                                              "out": "0 failed"}})
    assert unrun_probes(whole, NO_SHELL) == ["b"], whole
    same = [{"criterion": "a", "verdict": "pass", "evidence": "cited",
             "probe": [{"id": pid, "command": "python -c 'print(42)'", "expect": "42"}]}]
    assert unrun_probes(with_engine_observations(same, [a, b], {}, {pid: {"matched": True, "rc": 0, "printed": "0 failed",
                                                                           "out": "0 failed"}}), NO_SHELL) == ["a"]
