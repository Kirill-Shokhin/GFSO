"""The canon audit of 2026-12-01, its grade-C rows: what a text, a recorded cause or a shipped adapter says, made true.
F5 a gap in the executor's own split is his re-admission, not a challenge to the issuer (§11.5); F6 a scope narrowed is
no scope expansion on the record (§16.9 exc. 7); R4 a criterion nothing observed is not passed (Inv-2); R5 the seam's
promise said as the canon states it (§10.3); N4 the machine issuer's caps grounded as forecasts (§12.15)."""
from pathlib import Path

import gfso
import gfso.tools as T
from gfso.adapters.verifiers.subprocess_verifier import SubprocessVerifier
from gfso.core.types import Criteria, TaskId
from tests.test_a_dispute_against_oneself_is_its_holders import _root
from tests.test_the_mode_decides_who_holds_what import _engine

PKG = Path(gfso.__file__).parent


def test_a_gap_goes_where_its_source_is():
    """A criterion the contract lacks is the packet's — a challenge (§9.7, §11.5); a gap the split leaves while every
    criterion is written is the split's, named in `tech_report` (the consent reader cannot re-admit a split)."""
    text = (PKG / "mcp" / "prompts" / "consent.md").read_text(encoding="utf-8")
    challenge = text.split("**CHALLENGE**")[1].split("\n\n")[0]
    assert "the contract lacks" in challenge and "`tech_report`" in challenge
    assert "work the split leaves to nobody. The issuer answers" not in challenge


def _cause(e):
    return [x.revision_reason for x in e.audit_log(TaskId("root")) if x.signal.name == "ASSIGN"][-1]


def test_a_narrowed_scope_is_no_expansion_on_the_record():
    e = _engine()
    _root(e)
    T.edit_scope(e, "root", ["no network — offline only"], agent="user")
    e.wait_idle()
    assert str(_cause(e)).lower().endswith("other"), _cause(e)
    T.edit_scope(e, "root", [], agent="user")
    e.wait_idle()
    assert str(_cause(e)).lower().endswith("scope_expansion"), _cause(e)
    e.stop()


def test_a_criterion_nothing_observed_is_not_passed(tmp_path):
    v = SubprocessVerifier.__new__(SubprocessVerifier)
    v._generate_scaled_input = lambda n: None
    got = v._check_performance("print(1)", Criteria("fast", "fast enough"))
    assert not got.passed and got.skipped, got


def test_the_doctors_promise_is_the_seams():
    text = (PKG / "doctor.py").read_text(encoding="utf-8")
    assert "someone other than the executor signs each verdict" not in text
