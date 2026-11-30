"""A validator that labels a criterion "Name: what it requires" speaks to that criterion.

Measured on GB_sql_database_tn03ao788 (AUTO, haiku 4.5, 2026-10-16): thirty root reports labelled each criterion by its
name with its description appended were refused whole as naming "a criterion not of this node", four more as
contradicting their own failed list (the list used the bare name), and two root deliveries lapsed with no verdict —
~$120 of validation deciding nothing. Only a label that IS a contract name followed by a separator is read as that name;
anything else stays as written and is refused as before.
"""
from __future__ import annotations

import json
from types import SimpleNamespace as NS

from gfso.core.protocol.invariants import criterion_meant
from gfso.validate import _SCOPE_VALIDATOR_SCHEMA, _VALIDATOR_SCHEMA, _entries_by_node
from tests.support import FakeSpec

NAMES = ["Lexer and parser functionality", "INNER JOIN operations", "INNER JOIN operations chained"]


def _parts(*names_by_node, kept=()):
    """(node, _, criteria left to validate) — `kept` names are in the contract but kept from a refused attempt."""
    return [(NS(id=tid, spec=FakeSpec(criteria=[NS(name=n) for n in (*names, *kept)])), None, [NS(name=n) for n in names])
            for tid, names in names_by_node]


def _report(entries, verdict="FAIL", failed=None):
    return json.dumps({"verdict": verdict, "per_criterion": entries,
                       "failed_criteria": failed if failed is not None else
                       [e["criterion"] for e in entries if e["verdict"] != "pass"]})


def _e(label, verdict="fail", **kw):
    return {"criterion": label, "verdict": verdict, "evidence": "ran it", **kw}


def test_the_decorated_label_is_read_as_its_criterion_on_one_nodes_report():
    out, said = _entries_by_node(_report([_e("Lexer and parser functionality: All SQL statement types parsed", "pass"),
                                          _e("INNER JOIN operations — ON conditions")]),
                                 _parts(("root", NAMES)), _VALIDATOR_SCHEMA, own=True)
    assert [e["criterion"] for e in out["root"]] == ["Lexer and parser functionality", "INNER JOIN operations"]
    assert said["root"]["failed_criteria"] == ["INNER JOIN operations"]


def test_a_scope_report_places_the_decorated_label_and_does_not_contradict_itself():
    report = _report([_e("INNER JOIN operations: joins two tables", task_id="a"), _e("Lexer and parser functionality",
                                                                                   "pass", task_id="b")],
                     failed=["INNER JOIN operations"])
    out, said = _entries_by_node(report, _parts(("a", NAMES[1:2]), ("b", NAMES[:1])), _SCOPE_VALIDATOR_SCHEMA,
                                 own=False)
    assert [e["criterion"] for e in out["a"]] == ["INNER JOIN operations"]
    assert said["a"]["failed_criteria"] == ["INNER JOIN operations"], said["a"]


def test_only_an_exact_name_before_a_separator_is_identified():
    assert criterion_meant("INNER JOIN operations chained: x", NAMES) == "INNER JOIN operations chained"  # the longest
    assert criterion_meant("INNER JOIN operations (ON)", NAMES) == "INNER JOIN operations"
    # a name the contract lacks that merely starts with one it has stays foreign (critic: `Build-cache` read as `Build`)
    # …and markup or case, where exactly one criterion is meant (the packet lists criteria as `**Name**: description`)
    for decorated in ("**INNER JOIN operations**", "`INNER JOIN operations`: joins", "inner join operations: x",
                      "1. INNER JOIN operations."):
        assert criterion_meant(decorated, NAMES) == "INNER JOIN operations", decorated
    for foreign in ("INNER JOIN operationsX", "Lexer: parsed", "the tests",
                    "INNER JOIN operations-v2", "INNER JOIN operations(debug)"):
        assert criterion_meant(foreign, NAMES) == foreign
    assert criterion_meant(None, NAMES) is None





def test_an_entry_naming_a_node_outside_the_validation_is_credited_to_no_node_by_name():
    report = _report([_e("dep__a", "pass", task_id="C")], verdict="PASS", failed=[])
    out, _ = _entries_by_node(report, _parts(("B", ["dep__a"])), _SCOPE_VALIDATOR_SCHEMA, own=False)
    assert out["B"] == [], out




def test_a_criterion_kept_from_a_refused_attempt_still_has_its_owner():
    """Critic r5: `b_ok` passed in a refused attempt and kept; the next report fails it with no task_id — with `owners`
    built from the criteria left to validate, nothing held it and the kept pass was recorded."""
    unrouted = _report([_e("dep__a", "pass", task_id="B"), _e("b_ok", "fail")], failed=[])
    out, said = _entries_by_node(unrouted, _parts(("B", ["dep__a"]), kept=["b_ok"]), _SCOPE_VALIDATOR_SCHEMA, own=False)
    assert [e["criterion"] for e in out["B"]] == ["dep__a", "b_ok"], out
