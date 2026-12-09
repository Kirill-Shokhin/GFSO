"""A plan file the system writes reads back through its own reader. The one probe writer (`Probe.to_dict`) says what
decides a command check with no expect (`decided`, since a check is decided by its exit), and the plan file's reader
did not know that field: every plan the planner wrote with such a check was refused as malformed at its own go (the
first auto run of one of the dev graph's nodes, 2026-12-09).

CONTROL: drop `decided` from the probe's fields in `artifact._ROWS` → the exit-decided case is red."""
import copy

import pytest

from gfso.core.types.primitives import Probe
from gfso.decompose import artifact as A
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan


def _with(probe: dict) -> dict:
    """The shared plan with its `errors` criterion checked by `probe` as the one writer writes it."""
    spec = copy.deepcopy(_plan())
    spec["root_criteria"][1]["check"] = [Probe.of(probe).to_dict()]
    return spec


def test_a_check_decided_by_its_exit_reads_back_decided_by_its_exit():
    written = _with({"behaviour": "the missing file exits 1", "command": "./wc2 nope"})
    assert "decided" in written["root_criteria"][1]["check"][0], "the writer no longer says what decides the check"
    back = A.parse(A.render(GOAL, written))["spec"]["root_criteria"][1]["check"][0]
    assert Probe.of(back).by_exit and Probe.of(back).command == "./wc2 nope"


def test_a_check_with_an_expect_reads_back_as_written():
    back = A.parse(A.render(GOAL, _with({"behaviour": "b", "command": "./wc2 nope; echo $?", "expect": "1"})))
    assert Probe.of(back["spec"]["root_criteria"][1]["check"][0]).expect == "1"


def test_a_field_no_writer_writes_is_still_refused_by_name():
    spec = _with({"behaviour": "b", "command": "./wc2 nope"})
    spec["root_criteria"][1]["check"][0]["decidd"] = "exit"
    with pytest.raises(ValueError, match=r"decidd: no field of a probe"):
        A.parse(A.render(GOAL, spec))
