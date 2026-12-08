"""A hand verdict by a party who is neither the node's issuer nor its appointed checker is a check (§10.2: anyone may run
one), so it is recorded — but beside the verdict of record, not as it: the issuer's signature reads the check he
appointed. The reply said `recorded: true` and "Signal it", the verdict read None and the PASS was then refused: an act
that took no verdict's place answered as if it had. Whatever it took, the reply says it (§12.16)."""
from __future__ import annotations

import pytest

import gfso.tools as T
from gfso.core.types import TaskId
from tests.test_a_named_party_checks_a_seam import (  # noqa: F401 — `_home`: its autouse fixture
    CHECKER, HOLDER, OTHER, SEAM, _his_pass, _home, _issued, _record)


def _delivered(tmp_path, checker):
    e = _issued(tmp_path, checker=checker)
    assert T.signal(e, SEAM, "DELIVER", HOLDER, result="it holds", self_validation="PASS").get("accepted")
    e.wait_idle()
    return e


@pytest.mark.parametrize("checker", ["validator", "self", CHECKER, None])
def test_a_passers_by_verdict_is_said_to_stand_beside_the_appointed_check(tmp_path, checker):
    e = _delivered(tmp_path, checker)
    out = _record(e, OTHER)
    assert out["recorded"] and out.get("of_record") is False, out
    who = {"validator": "instrument", "self": "issuer's own"}.get(e.appointee(TaskId(SEAM)), e.appointee(TaskId(SEAM)))
    assert "BESIDE" in out["beside"] and who in out["beside"] and "§10.2" in out["beside"], out
    assert "Signal it" not in out["next"], out
    assert [o["validator"] for o in T.get_verdict(e, SEAM)["others"]] == [OTHER]
    if e.appointee(TaskId(SEAM)) == "self":       # …his own PASS is his check: it was never waiting on this record
        assert "himself" in out["next"] and _his_pass(e)["state"] == "DONE", out
    else:
        assert who in out["next"] and not _his_pass(e).get("accepted"), out


def test_the_appointees_own_record_is_said_to_be_the_verdict(tmp_path):
    e = _delivered(tmp_path, CHECKER)
    out = _record(e, CHECKER)
    assert out["recorded"] and out.get("of_record") is not False and "beside" not in out, out
    assert _his_pass(e)["state"] == "DONE"


def test_what_the_reply_says_is_read_off_the_record_that_just_landed(tmp_path):
    """The issuer's hand PASS stands beside the instrument's check he appointed; his FAIL is seated as the verdict. The
    reply to the FAIL says so — read off any standing record of his, it said «beside», «waits on the instrument's»."""
    e = _delivered(tmp_path, "validator")
    assert _record(e, "user").get("of_record") is False
    out = _record(e, "user", "FAIL")
    assert T.get_verdict(e, SEAM)["verdict"] == "FAIL", T.get_verdict(e, SEAM)
    assert out["recorded"] and out.get("of_record") is not False and "beside" not in out, out
