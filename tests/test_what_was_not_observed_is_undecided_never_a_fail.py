"""What a report did not observe leaves its criterion undecided (⊥, §2.3) — never a divergence, never worded as a fail.

Measured 2026-12-05 (op_a_machine_issuers_dead_end_reaches_the_person): the validator passed a criterion and wrote
under `divergences` «I did not probe a revision or re-ASSIGN in the other states»; the refusal told the person «that
divergence IS the criterion's value, and it is fail». Nothing had been observed not holding: the criterion was ⊥, and ⊥
is no signal (§12.2) — a FAIL names only what was observed not to hold (Inv-3). So what was not observed has its own
field, `unobserved`, read by the one gap reader every door passes (`accounting.unaccounted_for`), and the refusal of a
pass beside a divergence names both places a gap and a refutation belong instead of calling the gap a fail.

CONTROLS (each breaks its tests): drop the `unobserved` clause of `unaccounted_for` — the record and door tests; drop
`unobserved` from `as_recorded`'s keys — the validator-door test; drop it from the hand door's `_entry` — the hand test;
restore «and it is fail» in `verdict_report_defects`, or drop either of `refused_why`'s two new lines — the wording
and door tests."""
from __future__ import annotations

import pytest

from gfso import tools as T
from gfso.core.protocol.accounting import as_recorded, refused_why
from gfso.core.protocol.invariants import verdict_report_defects
import gfso.validate as VAL
from tests.support import criterion, make_engine
from tests.test_validate_result import _ValidatorLLM, _delivered_node, _eng, _fenced

GAP = "a revision in the other states was not probed"


def _entry(name="c", word="pass", **kw):
    return {"criterion": name, "verdict": word, "evidence": "ran it", "behaviours": [f"{name} holds"],
            "probe": [{"behaviour": f"{name} holds", "command": f"check {name}", "expect": "it holds"}],
            "divergences": [], **kw}


def _delivered(*names):
    e = make_engine(check_interval=10_000)
    e.start()
    T.create_task(e, "n", {"description": "leaf", "criteria": [criterion(n, n.upper()) for n in names]},
                  assignee="worker")
    T.signal(e, "n", "ACCEPT", "worker")
    T.signal(e, "n", "DELIVER", "worker", result="did it")
    return e


def _no_fail_word(text: str) -> None:
    assert "it is fail" not in text and "IS the criterion's value" not in text, text


def test_a_pass_beside_a_divergence_is_refused_without_calling_what_was_not_observed_a_fail():
    defects = verdict_report_defects(["c"], "PASS", [_entry(divergences=[GAP])], [])
    assert defects and "Inv-2" in defects[0] and "ACCEPTED_RISKS" in defects[0], defects
    assert "`unobserved`" in defects[0] and "⊥" in defects[0], defects[0]
    _no_fail_word(defects[0])
    assert defects[0].index("⊥") < defects[0].index("`fail`"), "cut short, the refusal must still say undecided"
    why = refused_why([_entry(divergences=[GAP])])       # …the issuer's and the person's one rendering names it too
    assert why and "not observed or refuted" in why[0] and GAP in why[0], why
    _no_fail_word(why[0])


def test_the_instruments_pass_naming_what_it_did_not_observe_is_undecided_and_refused_as_bottom():
    e = _delivered("c")
    with pytest.raises(ValueError) as bottom:
        e.record_exec_verdict("n", "PASS", [], "val-1", require_probe=True,
                              per_criterion=[_entry(unobserved=[GAP])])
    said = str(bottom.value)
    assert "⊥" in said and GAP in said, said
    _no_fail_word(said)
    assert e.get_exec_verdict("n") is None and e.graph.get_task("n").state.name == "VALIDATING"
    e.stop()


def test_beside_a_refutation_it_is_recorded_undecided_and_only_the_refuted_criterion_fails():
    e = _delivered("a", "b")
    out = e.record_exec_verdict("n", "FAIL", ["b"], "val-1", require_probe=True, per_criterion=[
        _entry("a", unobserved=[GAP]), _entry("b", "fail", evidence="check b printed nothing")])
    assert out == {"verdict": "FAIL", "failed_criteria": ["b"]}, out
    read = T.get_verdict(e, "n")
    assert read["undecidable"] == ["a"], read
    a = next(x for x in read["per_criterion"] if x["criterion"] == "a")
    assert a["verdict"] == "undecidable" and a["unobserved"] == [GAP] and not a.get("divergences"), a
    e.stop()


def test_the_hand_door_reads_it_the_same():
    e = _delivered("c")
    out = T.record_verdict(e, "n", "PASS", reviewer="somebody",
                           observed={"c": {"note": "ran it", "ran": ["check c"], "unobserved": [GAP]}})
    assert not out.get("recorded") and GAP in str(out.get("error")), out
    _no_fail_word(str(out))
    e.stop()


def test_the_validators_door_reads_it_the_same_and_its_refusal_says_undecided():
    assert "unobserved" in VAL._VALIDATOR_SCHEMA["properties"]["per_criterion"]["items"]["required"]
    e = _eng()
    _delivered_node(e)
    obs = lambda c: [{"behaviour": f"{c} holds", "command": f"check {c}", "printed": "it holds"}]
    llm = _ValidatorLLM(_fenced({"per_criterion": [
        {"criterion": "flush", "verdict": "pass", "evidence": "ran it", "observations": obs("flush"),
         "divergences": [], "unobserved": [GAP]},
        {"criterion": "holds", "verdict": "pass", "evidence": "ran it", "observations": obs("holds"),
         "divergences": [], "unobserved": []}]}))
    out = VAL.validate_result(e, "n1", _llm=llm)
    assert out["verdict"] is None and GAP in str(out.get("verdict_defects")), out
    _no_fail_word(str(out.get("verdict_defects")))
    kept = [as_recorded(x) for x in [{"criterion": "flush", "verdict": "pass", "evidence": "ran it",
                                       "observations": obs("flush"), "divergences": [], "unobserved": [GAP]}]]
    why = refused_why(kept)
    assert why and "undecided" in why[0] and GAP in why[0], why
    _no_fail_word(why[0])
    e.stop()
