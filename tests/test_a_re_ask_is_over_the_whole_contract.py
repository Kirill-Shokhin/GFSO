"""The one re-ask of a validator is over the WHOLE contract: a verdict stands on one report's value for every criterion
(§2.3, Inv-2 §12.8), so a report on the gap alone is no verdict again.

Measured 2026-12-27 (AUTO, haiku): a report left one criterion of six undecided; the re-ask quoted that gap alone, the
validator passed that one and left out the other five, and the ⊥ recorded parked the node for VALIDATING's whole bound.

CONTROLS (each breaks its tests): drop `EACH_REPORTED` or the names from `packets._refused_line` — the re-ask test; name one
missing criterion alone in `invariants.coverage_said`, or drop its line from `accounting.refused_why` — the refusal test."""
from __future__ import annotations

import pytest

import gfso.tools as T
import gfso.validate as VAL
from gfso import packets
from gfso.core.types import TaskId
from tests.support import criterion, make_engine
from tests.test_validate_result import _ValidatorLLM, _fenced

NAMES = ("counts", "sorts", "labels")
GAP = "a dotfile's label was not probed"


@pytest.fixture
def e():
    e = make_engine(check_interval=10_000)
    e.start()
    T.create_task(e, "n", {"description": "leaf", "criteria": [criterion(c, c.upper()) for c in NAMES]},
                  assignee="worker")
    T.signal(e, "n", "ACCEPT", "worker")
    T.signal(e, "n", "DELIVER", "worker", result="did it")
    yield e
    e.stop()


def _validated(e, names, unobserved=()):
    """One validation whose validator passes `names`, the last with `unobserved` beside it: (the answer, its packet)."""
    llm = _ValidatorLLM(_fenced({"per_criterion": [
        {"criterion": c, "verdict": "pass", "evidence": "ran it", "divergences": [],
         "unobserved": list(unobserved) if c == names[-1] else [],
         "observations": [{"behaviour": f"{c} holds", "command": f"check {c}", "printed": "it holds"}]}
        for c in names]}))
    return VAL.validate_result(e, "n", _llm=llm), llm.seen["user"]


def _single(e):
    return _validated(e, NAMES)[1]


def _scope(e):
    t = e.graph.get_task(TaskId("n"))
    return packets.scope_validator_packet(e, [(t, "did it", t.spec.criteria)], None, None, frozenset({"n"}))


@pytest.mark.parametrize("packet", [_single, _scope])
def test_a_re_ask_over_one_undecided_criterion_asks_for_every_criterion_by_name(e, packet):
    out, first = _validated(e, NAMES, [GAP])
    assert out["verdict"] is None and "not admitted" not in first, out
    # …the re-ask's own line, apart from the contract the packet lists below it
    line, = [x for x in packet(e).splitlines() if x.startswith("The last report on this delivery was not admitted")]
    ask, _, gap = line.partition("What it left undecided, and why — look there first: ")
    assert "report on every criterion listed, each in its own entry" in ask and all(f"'{c}'" in ask for c in NAMES), line
    assert f"criterion 'labels' — unobserved: the report says nothing observed it: {GAP}" in gap, line
    assert "criterion 'counts'" not in gap and "criterion 'sorts'" not in gap, line


def test_the_re_ask_answered_over_the_whole_contract_is_the_verdict(e):
    _validated(e, NAMES, [GAP])
    assert _validated(e, NAMES)[0]["verdict"] == "PASS"


def test_a_re_asked_report_on_the_gap_alone_is_refused_naming_what_it_left_out(e):
    _validated(e, NAMES, [GAP])
    out, _ = _validated(e, ["labels"])
    said = "the report covered 1 of 3 criteria, no entry on: 'counts', 'sorts'"
    assert out["verdict"] is None and out["verdict_defects"].count(said) == 1, out
    # …on the node's record, for whoever reads it: the validator did return a reading, short of the contract
    read = T.get_verdict(e, "n")
    assert said in read["refused_report"]["why_it_is_not_a_verdict"], read
    assert said in e.undecided_said("n") and "no reading" not in e.undecided_said("n"), e.undecided_said("n")
    assert said in packets._refused_line(e, e.graph.get_task(TaskId("n")))
