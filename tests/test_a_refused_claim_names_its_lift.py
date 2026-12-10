"""A claim the witness does not uphold names its lift: what the criteria it names state that no pin of their own refuses
(§2.2: a criterion is what its pins decide; §12.16 (ii): a pin that refuses is the lift). The witness itself is shown
the pins under neutral labels, never a criterion's name, which carries prose.

RED before: the refusal said only that the witness ran and none refused, naming no clause — measured 12-10, obligations
read from the person's own description could be lifted only by his word.

CONTROL: drop `_unpinned_named` from `_witnessed` → the first test; show `[node] name` in `_pins_only` → its last
assertion."""
import json
import re

import pytest

import gfso.tools as T
from gfso.core.graph.review import finding_pool
from tests.test_a_split_is_admitted_over_its_answered_review import RISKS, engine, _gate_on  # noqa: F401
from tests.test_l2_converges import CLAUSES, FIRST, GOAL, ROOT, WITNESS, Reader, _first, _kid, _record, _review, _round

KEY = "undecided: [k1] it logs its errors"
STATED = "the error is written to the log file"


class Criteria(Reader):
    """`Reader`, and the description stating `STATED` split into that one clause."""

    def complete(self, prompt, context=None, **kw):
        if CLAUSES in prompt and STATED in prompt and " it is broken by: " not in prompt:
            self.calls.append({"cost_usd": 0.0})
            listed = re.findall(r"^(\d+)\. ", prompt.split(CLAUSES, 1)[1], re.M)
            return json.dumps({"items": [{"n": n, "clauses": [{"clause": STATED, "admits": "no log file is written"}]}
                                         for n in listed]})
        return super().complete(prompt, context, **kw)


def _claimed_by_a_machine(e):
    rec = _record(e)
    return e._answer_of(ROOT, rec, KEY, "decided_by", ["x_logs_to_file"], None, "exec-1", pool=finding_pool(rec, KEY)[1])


def _with_x(pinned=False):
    kid = _kid("part 1", "c1", "x_logs_to_file")
    x = kid["spec"]["criteria"][1]
    x["description"] = f"x logs to file: {STATED}"
    if pinned:
        x["check"] = [*x["check"], {**x["check"][0], "behaviour": STATED, "command": "test -s errors.log"}]
    return kid


def test_a_claim_not_upheld_names_the_unpinned_clause_and_a_refusing_pin_closes_it(engine, monkeypatch):
    _first(engine, monkeypatch)
    _round(engine, monkeypatch, _with_x(), Reader(GOAL, [FIRST], witness=[]))
    assert "claim" in _claimed_by_a_machine(engine)
    T.dispute_finding(engine, "root", KEY, "x logs to file", agent="user", kind="decided_by",
                      decided_by=["x_logs_to_file"], draft=True)
    _review(engine, monkeypatch, r := Criteria(GOAL, [FIRST], witness=[]))
    held = next(g for g in _record(engine)["undecided_obligations"] if g["obligation"] == "[k1] it logs its errors")
    lift = f"x_logs_to_file states «{STATED}» that no pin of it refuses — pin it there"
    assert lift in (held.get("unpinned") or ()) and lift in held["admits"], f"the finding names no lift: {held['admits']}"
    with pytest.raises(ValueError, match=re.escape(lift)):
        _claimed_by_a_machine(engine)
    # …its pin added, the round that reads it decided by x closes it
    by_x = {**FIRST, "decided": ["1", "2"], "open": [], "decided_by": [{"n": "1", "by": ["x_logs_to_file"]}]}
    assert _round(engine, monkeypatch, _with_x(pinned=True), Criteria(GOAL, [by_x])) == []
    shown = [p.split(WITNESS, 1)[0] for p in r.prompts if WITNESS in p]
    # …each check headed by its label: the scaffold's pins say their criterion's name in their own words
    assert shown and not [p for p in shown if re.search(r"^- .*x_logs_to_file", p, re.M)], (
        "the witness was shown a criterion's name")
