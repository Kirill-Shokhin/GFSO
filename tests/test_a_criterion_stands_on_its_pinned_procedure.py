"""A criterion passes only on what observed every behaviour its words state — a pinned procedure run whole included.

Measured on AUTO coreutils (2026-10-10, every role on one cheap model): 7 of 19 validations decided nothing. Four
named behaviours (`\\0NNN`, a mid-line `\\r`, LANG variants) that the criterion's OWN pinned probe exercises, run and
cited by id, and labelled that probe with one behaviour; the report that passed repeated the same command once per
label. Two put a seam criterion only under the free-text `seams` note. Two did not parse over a top-level
`failed_criteria` the record derives from the entries anyway.

The first cure exempted such a criterion — its pin ran whole, so what was named past it passed as «named but not
separately observed». That is a PASS over behaviours observed by nothing (§2.3, §12.8: any other status is ⊥ until
decided), so it went: a behaviour named and observed by no probe leaves its criterion ⊥, and the cure of the coreutils
class is the label — one command observing several behaviours carries each (`behaviour`).

CONTROL: put the exemption back (filter `underprobed`'s gaps on a pinned procedure run whole in
`accounting.unaccounted_for`) and the first test goes red.
"""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso.adapters.llm.structured import parse_structured
from gfso.core.protocol.invariants import verdict_report_defects
from gfso.core.protocol.procedure import probe_id
from gfso.core.protocol.accounting import unaccounted_for
from gfso.core.types import TaskId
from gfso.packets import validator_packet
from gfso.validate import _VALIDATOR_SCHEMA
from tests.support import DENIAL_ENTRY, UNMODELLED_FAULT, criterion, make_engine, REGISTER

#: every round stands: these findings name none the system removed
_STANDS = lambda r: True

_RISK = [{"item": UNMODELLED_FAULT.item, "predictability": "EXTRAORDINARY", "justification": "no precedent",
          "invalidation_condition": "one occurs", "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY]
ESC = "Escape decoding"
SWEEP = {"behaviour": "escapes match GNU", "command": ". h.sh; for s in '\\0101' '\\01011' 'a\\rb'; do c echo -e $s; done; echo ok",
         "expect": "ok"}
OTHER = {"behaviour": "\\c stops output", "command": ". h.sh; c echo -e 'a\\cb'; echo ok", "expect": "ok"}
NAMED = ["\\c stops output and every escape matches GNU", "\\0NNN with up to 3 octal digits after the 0 matches GNU"]


@pytest.fixture(autouse=True)
def _no_l2(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


@pytest.fixture
def engine():
    made = []

    def _make(*checks):
        e = make_engine()
        e.start()
        T.create_task(e, "root", {"description": "echo", "accepted_risks": _RISK,
                                  "criteria": [{"name": ESC, "description": "echo -e decodes as GNU does",
                                                "check": list(checks)}]}, assignee="me")
        T.signal(e, "root", "ACCEPT", "me")
        T.signal(e, "root", "DELIVER", "me", result="built it")
        e.wait_idle()
        made.append(e)
        return e
    yield _make
    for e in made:
        e.stop()


def _ran(probe, label=NAMED[0], **kw):
    return {"id": probe_id(ESC, probe).split("#", 1)[1], "command": probe["command"], "expect": "ok",
            "behaviour": label, **kw}


def _entry(*probes, verdict="pass", **kw):
    return {"criterion": ESC, "verdict": verdict, "evidence": "the pinned sweep printed only ok",
            "behaviours": list(NAMED), "probe": list(probes), "divergences": [], **kw}


# === (a) a behaviour observed by nothing leaves its criterion ⊥, a pin run whole or not ===

def test_a_named_behaviour_the_whole_pinned_procedure_ran_over_unlabelled_is_undecided(engine):
    """The root.echo shape: one pinned sweep, run and cited by id, labelled with the first behaviour only — the second
    is observed by nothing on the record, so no PASS, and with nothing refuted no verdict."""
    e = engine(SWEEP)
    with pytest.raises(ValueError) as ex:
        e.record_exec_verdict("root", "PASS", [], "validator", per_criterion=[_entry(_ran(SWEEP))],
                              require_probe=True)
    assert "⊥" in str(ex.value) and NAMED[1] in str(ex.value), str(ex.value)
    assert e.get_exec_verdict(TaskId("root")) is None


def test_the_label_is_the_cure_one_command_observing_both(engine):
    """The same sweep cited once per behaviour it observes: the PASS stands, and the record names no exemption."""
    e = engine(SWEEP)
    out = e.record_exec_verdict("root", "PASS", [], "validator", require_probe=True,
                                per_criterion=[_entry(_ran(SWEEP), _ran(SWEEP, NAMED[1]))])
    assert out["verdict"] == "PASS", out
    assert "named_beyond_the_procedure" not in e.get_exec_verdict(TaskId("root"))


def test_a_procedure_run_short_keeps_the_label_rule(engine):
    """CONTROL — two pinned probes, one run: the unlabelled behaviour is still unobserved, and the refusal says so
    together with the probe the procedure pinned and the report skipped."""
    e = engine(SWEEP, OTHER)
    with pytest.raises(ValueError) as ex:
        e.record_exec_verdict("root", "PASS", [], "validator", per_criterion=[_entry(_ran(SWEEP))],
                              require_probe=True)
    assert NAMED[1] in str(ex.value) and "PINS" in str(ex.value), str(ex.value)


def test_a_procedure_the_ledger_says_was_never_run_keeps_the_refusal(engine):
    """CONTROL — the probe is cited, the run's tools show no shell: nothing of the procedure ran here."""
    e = engine(SWEEP)
    with pytest.raises(ValueError) as ex:
        e.record_exec_verdict("root", "PASS", [], "validator", per_criterion=[_entry(_ran(SWEEP))],
                              require_probe=True, tools_used={"Read": 3})
    assert "no shell" in str(ex.value)


def test_a_named_behaviour_with_an_observed_divergence_is_a_fail(engine):
    """CONTROL — a divergence under the behaviour named past the procedure is that criterion's value (Inv-2): marked
    pass beside it the report is no verdict, and spoken as fail it is the FAIL, recorded."""
    e = engine(SWEEP)
    seen = ["\\0101 printed A1 where GNU prints A"]
    with pytest.raises(ValueError) as ex:
        e.record_exec_verdict("root", "PASS", [], "validator", require_probe=True,
                              per_criterion=[_entry(_ran(SWEEP), divergences=seen)])
    assert "divergence" in str(ex.value)
    out = e.record_exec_verdict("root", "FAIL", [ESC], "validator", require_probe=True,
                                per_criterion=[_entry(_ran(SWEEP), verdict="fail", divergences=seen)])
    assert out == {"verdict": "FAIL", "failed_criteria": [ESC]}


# === (b) a seam criterion is answered in its own entry ===

def test_a_seam_criterion_left_to_the_seams_note_is_refused_saying_what_to_add():
    """The root.build shape: `dep__root.cat_core` covered only under the free-text `seams`, which carries no verdict
    word and no probe — so the record cannot read a verdict there, and the refusal names the entry to write."""
    d = verdict_report_defects(["Build", "dep__root.cat_core"], "PASS",
                               [{"criterion": "Build", "verdict": "pass"}], [])
    assert len(d) == 1 and "own `per_criterion` entry" in d[0] and "criterion: 'dep__root.cat_core'" in d[0], d


def _consumer(check=None):
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "root", "criteria": [criterion("g", "G")]}, assignee="user")
    T.decompose(e, "root", [{"task_id": k, "spec": {"description": k, "criteria": [criterion("k" + k, k.upper())]},
                             "assignee": "worker", "covers": ["g"]} for k in ("a", "b")], accepted_risks=REGISTER)
    T.add_dependency(e, "a", "b", glue="b reads a", check=check)
    e.wait_idle()
    return e, e.graph.get_task(TaskId("b"))


def test_a_dep_edge_is_no_criterion_and_the_validator_is_not_asked_for_it():
    """A Dep is a relation, not a predicate on the consumer's result (§2.7): its glue was a sentence a validator passed
    or failed by reading it (9 of 416 archived FAILs rested on one alone). It is an edge record, not in `criteria`, and
    the validator's packet carries the criteria alone: a verdict over the node's own criteria stands."""
    e, b = _consumer()
    assert [c.name for c in b.spec.criteria] == ["kb"] and [(x.from_id, x.glue) for x in e.get_dependencies()] == [("a", "b reads a")]
    text = validator_packet(e, b, "built it", ".")
    assert "**dep__a**" not in text and "b reads a" not in text, text
    e.stop()


def test_a_seam_that_pins_a_consumer_side_check_is_a_conjunct():
    e, b = _consumer(check=[{"behaviour": "reads a", "command": "grep -q a b.txt && echo ok", "expect": "ok"}])
    assert sorted(c.name for c in b.spec.criteria) == ["dep__a", "kb"]
    e.stop()


# === (c) a report cut short is not read ===





def test_a_criterion_short_on_another_count_is_refused_for_everything_it_is_short_of(engine):
    """CONTROL — the whole pinned procedure ran: the behaviour named past the procedure is named in its refusal as
    before. (A probe that refuted it before is the system's to run since B4: no count of the report's asks for it.)"""
    e = engine(SWEEP)
    gaps = unaccounted_for(e.graph.get_task(TaskId("root")), [_entry(_ran(SWEEP))], False, "validator")
    assert NAMED[1] in gaps[ESC], gaps
