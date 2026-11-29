"""What the check of a seam's delivery saw outside the written criteria, and the system's own run of its probe observed,
holds the issuer's PASS until he answers it (VALIDATOR_AS_CRITIC.md N3, slice 1). Measured: the validator's outside
reader named a defect no criterion covers (FM-1.f, §8.3), the system re-ran its probe and marked it «observed», and the
issuer's PASS was signed anyway — the node closed DONE with the defect beside it, where the kit's critic stops the
hand-off. No requirement nobody wrote fails V (§2.3, §7.1); the signature is the issuer's (§10.2), so the find is his
before he signs, and he lifts the hold by his own moves (§12.16 (ii)): PASS with a `justification` (kept on the log and
retiring the rows), FAIL (a new delivery has its own rows), or a revision adding the criterion (§12.10). Not held: a
row «read, not observed», a machine issuer (no answering move yet — N8), an internal node (it self-verifies, §10.3).

CONTROL (each run, each red): return `[]` from `outside_holding` → the held test; drop `startswith(f"{OBSERVED}:")`
there → the «read, not observed» test; drop the `party_kind … == "machine"` clause → the machine test; drop
`not graph.is_public(task)` → the internal test; drop `record_stands` → the re-delivery test checked by himself; drop
`_keep_the_signers_answer`'s call → the answered test's retired read.
"""
from __future__ import annotations

import threading

import pytest

import gfso.tools as T
from gfso.core.types import AgentId, State, TaskId
from gfso.engine.verdicts import BEING_OBSERVED, OUTSIDE_RUN, READ_NOT_OBSERVED
from tests.support import criterion, instrument_passes, make_engine, REGISTER

FIND = "a tar.gz is counted as .gz"
SEEN = "observed: `./count x.tar.gz` printed «.gz 1»"
WHY = "the goal counts by last suffix; a .tar.gz read as .gz is what was asked"


@pytest.fixture(autouse=True)
def _no_gate(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    monkeypatch.delenv("GFSO_VALIDATE_INTERNAL", raising=False)


def _delivered(holder="user", executor="exec-1", roster=None, seen=SEEN):
    """`root` held by `holder` over one part `kid` executed by `executor`, delivered and validated, its validator's
    outside row given `seen` by the system's run (`see_outside`)."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    if roster is not None:
        e.workforce.publish_roster(roster)
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]}, assignee=holder)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "part", "criteria": [criterion("k")]},
                             "assignee": executor, "covers": ["g"]}], accepted_risks=REGISTER, agent=holder)
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", holder)
    T.signal(e, "kid", "ACCEPT", executor)
    _deliver(e, executor, seen)
    return e


def _deliver(e, executor, seen, outside=True):
    T.signal(e, "kid", "DELIVER", executor, result="count written", self_validation="PASS")
    e.wait_idle()
    instrument_passes(e, TaskId("kid"), validator="val-1",
                      outside=[{"what": FIND, "evidence": "ran it", "row": 0}] if outside else ())
    if outside:
        e.see_outside(TaskId("kid"), {0: seen})


def test_an_observed_outside_row_holds_the_persons_pass():
    e = _delivered()
    r = T.signal(e, "kid", "PASS", "user")
    assert not r.get("accepted"), r
    said = str(r)
    assert FIND in said and "./count x.tar.gz" in said, said
    assert "justification" in said and "FAIL" in said and "§12.10" in said, "the refusal names no lift"
    assert e.graph.get_state(TaskId("kid")) == State.VALIDATING
    e.stop()


def test_a_pass_answering_the_rows_is_admitted_with_its_answer_on_the_log():
    e = _delivered()
    assert T.signal(e, "kid", "PASS", "user", justification=WHY).get("accepted")
    assert e.graph.get_state(TaskId("kid")) == State.DONE
    (passed,) = [a for a in e.audit_log(TaskId("kid")) if a.signal.name == "PASS" and not a.rejected]
    assert passed.justification == WHY
    assert e.outside_of_this_delivery("kid") == [], "the answered row is asked again"
    e.stop()


def test_a_row_read_not_observed_does_not_hold():
    e = _delivered(seen=f"{READ_NOT_OBSERVED}: `./count x.tar.gz` printed «.tgz 1», not its expect «.gz»")
    assert T.signal(e, "kid", "PASS", "user").get("accepted")
    e.stop()


def test_a_row_still_being_observed_holds_while_its_run_lives_and_not_after():
    """Signed while the system's run of its probe is under way, the find would land after the signature it was for; a
    run that ended unfinished (a server stopped) leaves the label, which then reads «read, not observed» and holds
    nothing — held, the row would hold the signature for good (critic)."""
    e = _delivered(seen=BEING_OBSERVED)
    stop = threading.Event()
    run = threading.Thread(target=stop.wait, name=f"{OUTSIDE_RUN}root", daemon=True)
    run.start()
    try:
        r = T.signal(e, "kid", "PASS", "user")
        assert not r.get("accepted")
        assert "still observing" in str(r) and "run of each probe observed" not in str(r), \
            "a row still in the system's run is told as observed"
    finally:
        stop.set()
        run.join()
    assert T.signal(e, "kid", "PASS", "user").get("accepted")
    e.stop()


def test_a_machine_issuer_is_not_held():
    e = _delivered(holder="exec-m", executor="exec-2", roster={"exec-m": "llm-executor", "exec-2": "llm-executor"})
    assert T.signal(e, "kid", "PASS", "exec-m").get("accepted")
    e.stop()


def test_an_internal_node_is_not_held():
    e = _delivered(executor="user")
    assert T.signal(e, "kid", "PASS", "user").get("accepted")
    e.stop()


@pytest.mark.parametrize("checked_by", ["validator", "self"])
def test_a_new_delivery_ends_the_old_rows_hold(checked_by):
    """…validated again, its record has its own rows; checked by its issuer himself, the old record stands beside the
    new delivery unreplaced and holds nothing."""
    e = _delivered()
    assert not T.signal(e, "kid", "PASS", "user").get("accepted")
    assert T.signal(e, "kid", "FAIL", "user", failed_criteria=["k"]).get("accepted")
    if checked_by == "self":
        e.set_checker(TaskId("kid"), "self", AgentId("user"), "я проверю сам", on_his_page=True)
    T.signal(e, "kid", "ACCEPT", "exec-1")
    if checked_by == "self":
        T.signal(e, "kid", "DELIVER", "exec-1", result="count written again", self_validation="PASS")
        e.wait_idle()
        assert e.graph.exec_verdict_record(TaskId("kid"))["outside"], "the old record was replaced: nothing tested"
    else:
        _deliver(e, "exec-1", SEEN, outside=False)
    r = T.signal(e, "kid", "PASS", "user")
    assert r.get("accepted"), r
    e.stop()


def test_the_refusal_and_the_verdict_carry_the_holding_rows_as_data():
    """A page lists the rows and asks the answer without parsing the sentence (ui's request, 2026-11-29)."""
    e = _delivered()
    assert [o["holds"] for o in e.outside_of_this_delivery("kid")] == [True]
    r = T.signal(e, "kid", "PASS", "user")
    assert r.get("needs") == "justification" and [o["what"] for o in r["outside"]] == [FIND], r
    assert r["outside"][0]["run_in_course"] is False
    e.stop()


def test_the_verdicts_rows_say_holds_and_run_in_course_as_the_refusal_does():
    """get_verdict's rows carry what the refusal's rows carry (ui's critic, 2026-11-29): `run_in_course`, so a page tells
    «wait, the run is still observing it» from «answer it» before the press; and `holds` for a contact claim on a
    criterion, whose `what` is said «contradicts `k`: …» while the hold is keyed by the row's own text."""
    e = _delivered(seen=BEING_OBSERVED)
    stop = threading.Event()
    run = threading.Thread(target=stop.wait, name=f"{OUTSIDE_RUN}root", daemon=True)
    run.start()
    try:
        assert [(o["holds"], o["run_in_course"]) for o in e.outside_of_this_delivery("kid")] == [(True, True)]
    finally:
        stop.set()
        run.join()
    e.stop()
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]}, assignee="user")
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "part", "criteria": [criterion("k")]},
                             "assignee": "exec-1", "covers": ["g"]}], accepted_risks=REGISTER, agent="user")
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "kid", "ACCEPT", "exec-1")
    T.signal(e, "kid", "DELIVER", "exec-1", result="count written", self_validation="PASS")
    e.wait_idle()
    instrument_passes(e, TaskId("kid"), validator="val-1",
                      outside=[{"what": FIND, "evidence": "ran it", "row": 0, "bears_on": "k"}])
    e.see_outside(TaskId("kid"), {0: SEEN})
    rows = e.outside_of_this_delivery("kid")
    assert [o["what"] for o in rows] == [f"contradicts `k`: {FIND}"] and [o["holds"] for o in rows] == [True], rows
    e.stop()
