"""A pinned check whose own text bash cannot parse, run by the system at a validation, observed nothing of the delivery:
bash refused it before any of it ran, so no delivery could make it pass (FM-3). Its criterion is undecided (§2.3), the
defect said as the check's as written — never the delivery's FAIL.

Measured on a live graph: a contract in force pinned `прочитать запись итогов созвона (фоллоуап PM)` as a command; the
validator observed the held meeting and passed it, and the system's own run of the pin — bash: «syntax error near
unexpected token `('» — turned that PASS into a FAIL. The admission now refuses such a text
(`test_a_command_bash_cannot_parse_is_not_admitted.py`); this covers what it admitted before, and engines that read no
bash at the admission.

CONTROL: drop the `UNPARSED` condition of `accounting.the_systems_run` — both tests go red (the run reads DECIDED, the
PASS becomes the system's FAIL); drop `_unparsed` from `observe._fresh_run` — the same; file an unparsed pin under
`SYSTEM_UNDECIDED` — the reading test does; read a matched unparsed row as held (`_ran_held`) — the line-by-line test."""
from __future__ import annotations

import sys

import pytest

from gfso import config
from gfso.adapters.execution import LocalExecution
from gfso.core.protocol.accounting import the_systems_run, undecided_why, with_engine_observations
from gfso.core.protocol.invariants import ON_NO_DELIVERY, SYSTEM_UNDECIDED
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import Criteria, Probe
from gfso.observe import run_checks

UNPARSED = "прочитать запись итогов созвона (фоллоуап PM)"
PIN = Probe("созвон прошёл, его итог записан", UNPARSED, "передача, замечания")
CRIT = Criteria("wall_call", "the call held, its outcome written", check=(PIN,))

pytestmark = pytest.mark.skipif(LocalExecution().shell() is None, reason="no bash on this host to run a check")


@pytest.fixture
def row(tmp_path, monkeypatch):
    """The system's own run of the pin over a delivered tree, as a validation runs it."""
    monkeypatch.setenv(config.VALIDATOR_PYTHON, sys.executable)
    (tree := tmp_path / "tree").mkdir()
    (tree / "meeting.md").write_text("передача, замечания: записаны", encoding="utf-8")
    ((_, o),) = run_checks(LocalExecution(), [("k", CRIT, PIN)], str(tree), str(tree), 60)
    assert o.get("rc") == 2 and "syntax error" in o.get("printed", ""), o       # …it ran, and bash refused its text
    return o


def test_the_systems_run_of_a_text_bash_cannot_parse_decides_nothing(row):
    assert the_systems_run(PIN, row) is None, row
    assert "bash cannot parse" in (why := undecided_why(row, PIN.command)) and "not of the work" in why, why


def test_a_validators_pass_over_it_is_undecided_never_the_deliverys_fail(row):
    said = [{"criterion": "wall_call", "verdict": "pass", "evidence": "meeting.md records the call as held"}]
    (got,) = with_engine_observations(said, [CRIT], None, {probe_id("wall_call", PIN): row})
    assert got["verdict"] == "undecidable" and "bash cannot parse" in got["evidence"], got


def test_its_report_is_a_reading_of_the_input_never_a_transient_of_the_systems(row):
    """No run of the system's lifts a text bash cannot parse: the report read the delivery, so it is not re-presented for a
    fresh run (`Engine.input_spent`), whose answer is the same ⊥ paid again (§12.16 (ii)) — its lift is the issuer's re-pin."""
    said = [{"criterion": "wall_call", "verdict": "pass", "evidence": "meeting.md records the call as held"}]
    (got,) = with_engine_observations(said, [CRIT], None, {probe_id("wall_call", PIN): row})
    assert got["verdict"] == "undecidable" and not got.get(SYSTEM_UNDECIDED) and got.get(ON_NO_DELIVERY), got
    assert "re-runs" not in got["evidence"] and "re-pins" in got["evidence"], got


def test_a_line_before_the_one_bash_refuses_holds_nothing(tmp_path, monkeypatch):
    """bash runs `-c` line by line: an earlier line prints what the pin expects, a later one fails to parse — the pin's
    text never ran whole, so no PASS stands on what its first line printed."""
    monkeypatch.setenv(config.VALIDATOR_PYTHON, sys.executable)
    (tree := tmp_path / "tree").mkdir()
    pin = Probe("the outcome is written", "echo передача\nпрочитать итог (PM)", "передача")
    crit = Criteria("wall_call", "the call held", check=(pin,))
    ((_, o),) = run_checks(LocalExecution(), [("k", crit, pin)], str(tree), str(tree), 60)
    assert o.get("matched") is True and o.get("rc") == 2, o           # …its first line printed what it pins
    said = [{"criterion": "wall_call", "verdict": "pass", "evidence": "the outcome is written"}]
    (got,) = with_engine_observations(said, [crit], None, {probe_id("wall_call", pin): o})
    assert got["verdict"] == "undecidable", got
