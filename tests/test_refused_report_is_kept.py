"""A report the engine refuses as a verdict is KEPT — on the node, the one store its readers read.

⊥ is not pass (§2): a refused report stops the node's automatic progress and hands the decision to
the issuer — so that report is precisely the evidence the issuer needs, and it was the one thing
thrown away. `validate_result` returned it to its caller; under delegation the caller is the
dispatcher, which reads a verdict and drops the rest, while its log line said the report was "kept in
the validate_result output" — a place nobody could look. Measured 2026-08-19: a run stopped at its
first delivery on a refused report, and reconstructing WHY cost a fresh paid validation.
"""
from __future__ import annotations

import json

import gfso.tools as T
import gfso.tools_llm as TL
from tests.test_validate_result import _ValidatorLLM, _delivered_node, _eng, _fenced
import gfso.validate as VAL


def _refusable_report() -> str:
    # A PASS that leaves a criterion unspoken (V = AND over ALL criteria, §2). The engine refuses to
    # record it — which is the condition under test, not the defect under test.
    return _fenced({"verdict": "PASS",
                    "per_criterion": [
                        {"criterion": "flush", "verdict": "pass", "evidence": "flush ok",
                         "behaviours": ["the criterion holds"],
                         "probe": [{"command": "pytest -q", "expect": "passed"}]}],
                    "failed_criteria": []})


def test_a_refused_report_is_kept_on_the_node(tmp_path, monkeypatch):
    """One store, the node's ledger — the one `get_verdict` reads and the one ⊥ rule counts (`validate.after_no_verdict`):
    WHY it was refused and WHAT was observed, both."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    e = _eng()
    _delivered_node(e)
    out = VAL.validate_result(e, "n1", _llm=_ValidatorLLM(_refusable_report()))
    assert out["verdict"] is None                       # the precondition: it was refused
    kept = T.get_verdict(e, "n1")["refused_report"]
    assert out["verdict_defects"][:40] in kept["why_it_is_not_a_verdict"] and "flush ok" in json.dumps(kept), kept
    assert not (tmp_path / "rejected_verdicts").exists(), "a second, disk copy of the same report"
    e.stop()


def test_the_log_says_the_report_was_not_a_verdict(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    e = _eng()
    _delivered_node(e)
    VAL.validate_result(e, "n1", _llm=_ValidatorLLM(_refusable_report()))
    lines = [r.get("message", "") for r in e.pipeline_log(limit=50)]
    assert any("NOT a verdict" in m for m in lines), lines
    e.stop()
