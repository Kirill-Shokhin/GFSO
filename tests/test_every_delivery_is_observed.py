"""Every delivery is observed, whoever holds the node; the observation of an appointed observer binds.

SOLO used to observe nothing below the root: its own protocol text called a validator on an internal node
"pure overhead", the dispatcher observed only where a registered validator was bound, and an internal node
closed on its executor's own word — the bare arm with a log. §10.3 decides who SIGNS an internal node, not
whether anyone observes it, and an observer that is a separate instance costs no independence. So:
the instrument observes every delivery by default, a mode needs one staffed, a PASS under a mode stands on
the observer's record and not on the executor's self-check (the refusal is lifted by the issuer's own move,
`validate_result`, §12.16 (ii)), and where the node's issuer is its executor a divergence an appointed
observer recorded is the criterion's value — no later record turns it into a pass (Inv-2). At a seam
binding would leave the issuer no lift of his own (§12.16 (ii)), so there his own observation stands past it
as a logged disagreement — and only his: another instrument run does not undo a refutation (§10.2). The executor's self-report binds nothing, and neither does a
hand record by a party nobody appointed.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.api.server import create_app
from gfso.config import CALLER, Principal
from gfso.core.types import AgentId, Mode, TaskId
from gfso.engine.verdicts import observations
from tests.support import committed, criterion, instrument_passes, make_engine, parts_held, REGISTER
from tests.test_delegate import _agents, _dispatch_validate

_RISK = REGISTER


def _split(e, executor="user", holder=None):
    """`root` over one part `kid` covering its criterion, the split admitted whole with its register (§11.5, §9.2)."""
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]}, assignee=holder)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "part", "criteria": [criterion("k")]},
                             "assignee": executor, "covers": ["g"]}], accepted_risks=_RISK,
                **({"agent": holder} if holder else {}))

@pytest.fixture(autouse=True)
def _observed(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    monkeypatch.delenv("GFSO_VALIDATE_INTERNAL", raising=False)


def _solo_delivered_kid(mode=Mode.SOLO, required=True, at=None):
    """…the validator chosen by its issuer to check it where `required`: under solo the person's agent holds every node,
    so below the root's seam a part self-verifies unless its issuer chooses the validator (the author, 2026-11-20)."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    if mode is not None:
        e.set_mode(mode, None, AgentId("user"))
    _split(e)
    e.wait_idle()
    if required:
        e.set_checker(TaskId("kid"), "validator", AgentId("user"), "проверяй эту часть каждый раз")
    for s in ("ACCEPT",):
        T.signal(e, "root", s, "user")
        T.signal(e, "kid", s, "user")
    T.signal(e, "kid", "DELIVER", "user", result="ran `check k`: it printed OK", self_validation="PASS",
             _recorded=committed(at) if at else None)
    e.wait_idle()
    return e


def _fail(e, tid, validator="val-1", **kw):
    return e.record_exec_verdict(TaskId(tid), "FAIL", ["k"], validator, per_criterion=[
        {"criterion": "k", "verdict": "fail", "evidence": "ran check k: it printed NO",
         "divergences": ["printed NO where K holds"]}], **kw)


def test_under_a_mode_an_internal_node_does_not_close_on_its_executors_own_word():
    e = _solo_delivered_kid()
    r = T.signal(e, "kid", "PASS", "user")
    assert not r.get("accepted") and "validate_result" in str(r), r
    assert e.graph.get_state(TaskId("kid")).name == "VALIDATING"
    e.stop()


def test_the_observers_record_opens_it():
    e = _solo_delivered_kid()
    instrument_passes(e, TaskId("kid"), validator="val-1")
    assert T.signal(e, "kid", "PASS", "user")["state"] == "DONE"
    e.stop()


def test_with_no_mode_the_self_check_still_closes_an_internal_node():
    """No mode, no staffed instrument: the executor's word is the only record there is (§10.3)."""
    e = _solo_delivered_kid(mode=None, required=False)
    assert T.signal(e, "kid", "PASS", "user")["state"] == "DONE"
    e.stop()


def test_an_observed_fail_is_not_overruled_by_a_later_instrument_pass():
    e = _solo_delivered_kid()
    _fail(e, "kid")
    with pytest.raises(ValueError) as ex:
        instrument_passes(e, TaskId("kid"), validator="val-2")
    assert "Inv-2" in str(ex.value)
    assert e.get_exec_verdict(TaskId("kid"))["verdict"] == "FAIL"
    e.stop()


def test_a_first_appointment_does_not_sign_over_a_fail_the_mode_s_observer_recorded():
    """Where no checker was appointed the mode's observer's FAIL binds just as an appointee's: naming a checker after it
    would seat his PASS over that criterion's value (Inv-2) and close the node DONE over a refuted delivery."""
    e = _solo_delivered_kid(required=False)
    e.workforce.publish_roster({"val-1": "llm-validator"})
    _fail(e, "kid")
    with pytest.raises(ValueError, match="does not change over a FAIL"):
        e.set_checker(TaskId("kid"), "carol", AgentId("user"), "carol checks it")
    assert not T.signal(e, "kid", "PASS", "user").get("accepted")
    assert e.graph.get_state(TaskId("kid")).name == "VALIDATING"
    e.stop()


def test_the_executors_own_fail_binds_nothing():
    e = _solo_delivered_kid()
    e.record_reviewer_verdict(TaskId("kid"), "FAIL", ["k"], reviewer="user", observed={"k": "printed NO"})
    assert instrument_passes(e, TaskId("kid"), validator="val-1")["verdict"] == "PASS"
    e.stop()


def test_a_hand_fail_by_a_party_nobody_appointed_is_a_report_and_binds_nothing():
    e = _solo_delivered_kid()
    e.record_reviewer_verdict(TaskId("kid"), "FAIL", ["k"], reviewer="passer-by", observed={"k": "printed NO"})
    assert instrument_passes(e, TaskId("kid"), validator="val-1")["verdict"] == "PASS"
    e.stop()


def test_a_rework_ends_the_binding():
    e = _solo_delivered_kid()
    _fail(e, "kid")
    T.signal(e, "kid", "FAIL", "user", failed_criteria=["k"])
    T.signal(e, "kid", "DELIVER", "user", result="fixed: `check k` now prints OK", self_validation="PASS")
    e.wait_idle()
    assert instrument_passes(e, TaskId("kid"), validator="val-1")["verdict"] == "PASS"
    e.stop()


def test_a_revision_that_corrects_the_observers_procedure_lets_the_good_delivery_through():
    """Against a deterministic observer — a pinned probe — a re-delivery repairs nothing; the remedy is a
    revision correcting that probe (Inv-1). The re-delivery gate read only the criterion TEXT, so it
    refused that revision as "contact refuted the DECOMPOSITION" and a good delivery after a false
    observation had no way through."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    _split(e)
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "kid", "ACCEPT", "user")
    T.signal(e, "kid", "DELIVER", "user", result="ran `check k`: it printed OK", self_validation="PASS")
    e.wait_idle()
    assert T.signal(e, "kid", "PASS", "user")["state"] == "DONE"
    T.signal(e, "root", "DELIVER", "user", result="aggregate: ran `check g`: it printed OK")
    e.record_exec_verdict(TaskId("root"), "FAIL", ["g"], "val-1", per_criterion=[
        {"criterion": "g", "verdict": "fail", "evidence": "the pinned probe quoted the input wrongly",
         "divergences": ["printed NO"], "probe": parts_held(e, "root", "g")}])
    T.signal(e, "root", "FAIL", "user", failed_criteria=["g"])
    e.wait_idle()
    assert not T.signal(e, "root", "DELIVER", "user", result="same aggregate").get("accepted")
    fixed = criterion("g")
    fixed["check"] = [dict(fixed["check"][0], command=fixed["check"][0]["command"] + " --quoted-right")]
    T.edit_criteria(e, "root", [fixed])
    T.signal(e, "root", "ACCEPT", "user")
    r = T.signal(e, "root", "DELIVER", "user", result="same aggregate, observed by the corrected probe")
    assert r.get("accepted") and r["state"] == "VALIDATING", r
    e.stop()


def test_a_hand_pass_by_a_party_nobody_appointed_does_not_open_the_solo_gate():
    e = _solo_delivered_kid()
    e.record_reviewer_verdict(TaskId("kid"), "PASS", [], reviewer="bob",
                              observed={"k": {"note": "ran `check k`, it printed OK", "ran": ["check k"]}})
    assert not T.signal(e, "kid", "PASS", "user").get("accepted")
    e.stop()


def test_a_procedure_only_revision_still_waits_for_the_plan_re_check(monkeypatch):
    """The revision is the remedy against a wrong probe — and a probe loosened to what the result already
    prints is the cheapest false close, so it passes the same re-check an edited text does."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    _split(e)
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "kid", "ACCEPT", "user")
    T.signal(e, "kid", "DELIVER", "user", result="ran `check k`: it printed OK", self_validation="PASS")
    e.wait_idle()
    T.signal(e, "kid", "PASS", "user")
    T.signal(e, "root", "DELIVER", "user", result="aggregate: ran `check g`: it printed OK")
    e.record_exec_verdict(TaskId("root"), "FAIL", ["g"], "val-1", per_criterion=[
        {"criterion": "g", "verdict": "fail", "evidence": "printed NO", "divergences": ["printed NO"]}])
    T.signal(e, "root", "FAIL", "user", failed_criteria=["g"])
    loose = criterion("g")
    loose["check"] = [{"behaviour": loose["check"][0]["behaviour"], "command": "test -d . && echo ok", "expect": "ok"}]
    T.edit_criteria(e, "root", [loose])
    T.signal(e, "root", "ACCEPT", "user")
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    r = T.signal(e, "root", "DELIVER", "user", result="same aggregate")
    assert not r.get("accepted") and "Level-2" in str(r), r
    e.stop()


def test_under_solo_the_instrument_observes_and_the_holder_signs(tmp_path, monkeypatch):
    """The issuer decides, the validator observes: under SOLO/SEMI, where the user's agent is a node's issuer,
    the dispatcher runs the instrument and records — and leaves the signature to the agent."""
    e = _solo_delivered_kid(at=tmp_path)
    agents = _agents(tmp_path, ("p-val", "llm-validator"))
    agents._agents["p-val"]["project"] = "p"
    started, _ = _dispatch_validate(e, agents, {"verdict": "PASS", "failed_criteria": [], "per_criterion": [
        {"criterion": "k", "verdict": "pass", "evidence": "ran `check k`: OK", "divergences": [],
         "observations": [{"behaviour": "the criterion holds", "command": "check k", "printed": "it holds"}]}]})
    assert "validate:kid" in started
    assert e.graph.get_state(TaskId("kid")).name == "VALIDATING"            # observed, not signed
    assert e.get_exec_verdict(TaskId("kid"))["verdict"] == "PASS"
    assert T.signal(e, "kid", "PASS", "user")["state"] == "DONE"      # the issuer's own decision
    e.stop()


def test_a_later_hand_fail_does_not_launder_the_instruments_fail_away():
    """Every observation of the delivery is read, not the latest record: instrument FAIL → a passer-by's
    FAIL → a PASS used to land, because the guard compared against the record just before it."""
    e = _solo_delivered_kid()
    _fail(e, "kid")
    e.record_reviewer_verdict(TaskId("kid"), "FAIL", ["k"], reviewer="passer-by", observed={"k": "printed NO"})
    with pytest.raises(ValueError, match="Inv-2"):
        instrument_passes(e, TaskId("kid"), validator="val-2")
    assert not T.signal(e, "kid", "PASS", "user").get("accepted")
    e.stop()


def test_under_solo_the_root_does_not_close_on_a_hand_pass_nobody_appointed():
    e = _solo_delivered_kid()
    instrument_passes(e, TaskId("kid"), validator="val-1")
    T.signal(e, "kid", "PASS", "user")
    T.signal(e, "root", "DELIVER", "user", result="aggregate: ran `check g`: it printed OK")
    e.record_reviewer_verdict(TaskId("root"), "PASS", [], reviewer="bob",
                              observed={"g": {"note": "ran `check g`, it printed OK", "ran": ["check g", "check k"]}})
    assert not T.signal(e, "root", "PASS", "user").get("accepted")
    step = next((s for s in e.next_steps()["steps"] if s["task_id"] == "root"), None)
    assert step and "validate_result" in step["directive"], step        # the surface says what the gate says
    instrument_passes(e, TaskId("root"), validator="val-1")
    assert T.signal(e, "root", "PASS", "user")["state"] == "DONE"
    e.stop()


def test_where_the_system_signs_a_binding_fail_is_signed_not_left_standing(tmp_path):
    """The issuer's own hand FAIL binds (he is not the executor); the replay of standing verdicts skips hand
    records, so where the system makes the issuer's moves the node sat in VALIDATING with a validation paid
    every round and no move of the system's (reproduced under AUTO with the system issuer's name)."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    agents = _agents(tmp_path, ("exec-1", "llm-executor"), ("exec-2", "llm-executor"), ("p-val", "llm-validator"))
    agents._agents["p-val"]["project"] = "p"
    # …the kid's issuer a machine (`exec-1` holds the root): the system makes none of a person's issuer moves (§10.1)
    _split(e, "exec-2", holder="exec-1")
    e.wait_idle()
    T.signal(e, "kid", "ACCEPT", "exec-2")
    T.signal(e, "kid", "DELIVER", "exec-2", result="ran `check k`: it printed OK", self_validation="PASS")
    e.wait_idle()
    e.record_reviewer_verdict(TaskId("kid"), "FAIL", ["k"], reviewer="exec-1", observed={"k": "printed NO"})
    started, _ = _dispatch_validate(e, agents, {"verdict": "PASS", "failed_criteria": [], "per_criterion": []})
    assert "fail:kid" in started and not any(s == "validate:kid" for s in started), started
    assert e.graph.get_state(TaskId("kid")).name == "REWORKING"
    e.stop()


#: the issuer of a seam that is no person's: at one he issues the validator's FAIL binds him
#: (`test_a_seam_he_issues_is_checked_by_the_validator`)
BOSS = "boss"


def _seam_delivered_kid():
    """A child its issuer does not execute: a seam (§10.3), the issuer `boss`, the executor `exec-1`."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    _split(e, "exec-1", holder=BOSS)
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", BOSS)
    T.signal(e, "kid", "ACCEPT", "exec-1")
    T.signal(e, "kid", "DELIVER", "exec-1", result="ran `check k`: it printed OK", self_validation="PASS")
    e.wait_idle()
    return e


def test_at_a_seam_the_issuer_signs_on_his_own_observation_and_the_instruments_divergence_stays_on_record():
    """§16.13: whether a refutation binds the signature is the implementation's, within §12.16 (ii). At a seam
    binding would leave the issuer no lift of his own — a revision needs the executor's re-consent — so the
    signature reads the latest appointed record; an earlier divergence is a logged disagreement."""
    e = _seam_delivered_kid()
    _fail(e, "kid")
    r = T.signal(e, "kid", "PASS", BOSS)
    assert not r.get("accepted"), r                         # his PASS must read a check, and the last one fails
    T.record_verdict(e, "kid", "PASS", reviewer=BOSS,
                     observed={"k": {"note": "ran check k myself: it printed OK", "ran": ["check k"]}})
    assert T.signal(e, "kid", "PASS", BOSS)["state"] == "DONE"
    assert any(str(o.get("verdict")) == "FAIL" for o in observations(e._graph._storage, TaskId("kid")))
    e.stop()


def test_at_a_seam_another_instrument_run_does_not_undo_a_refutation():
    """Only the issuer's own observation is the lift §12.16 (ii) requires; re-running the validator until it
    passes is not one (the `floor_17` false close)."""
    e = _seam_delivered_kid()
    _fail(e, "kid")
    with pytest.raises(ValueError, match="Inv-2"):
        instrument_passes(e, TaskId("kid"), validator="val-1")
    assert not T.signal(e, "kid", "PASS", BOSS).get("accepted")
    e.stop()


def test_at_a_seam_an_instrument_pass_does_not_undo_the_issuer_s_own_fail():
    e = _seam_delivered_kid()
    e.record_reviewer_verdict(TaskId("kid"), "FAIL", ["k"], reviewer=BOSS,
                              observed={"k": "ran `check k` myself: it printed NO"})
    with pytest.raises(ValueError, match="Inv-2"):
        instrument_passes(e, TaskId("kid"), validator="val-1")
    e.stop()


def test_an_instrument_run_recorded_under_the_issuer_s_name_is_still_an_instrument_run():
    """`validate_result(validator=<the issuer's id>)` records the instrument under his name; it is not his
    observation and does not undo a refutation — the re-roll the seam rule exists to exclude."""
    e = _seam_delivered_kid()
    _fail(e, "kid")
    with pytest.raises(ValueError, match="Inv-2"):
        instrument_passes(e, TaskId("kid"), validator=BOSS)
    e.stop()


def test_every_verdict_is_served_with_what_each_criterion_read():
    """A past FAIL says which criteria passed under it: the node's record holds only the latest verdict, so the history
    is the observations, each with its per-criterion values and the delivery it answers, served beside its verdict."""
    e = _seam_delivered_kid()
    _fail(e, "kid")
    T.record_verdict(e, "kid", "PASS", reviewer=BOSS,
                     observed={"k": {"note": "ran check k myself: it printed OK", "ran": ["check k"]}})
    with TestClient(create_app(e)) as c:
        many = c.post("/api/verdicts", json=["kid", "nosuch"]).json()
    got = many["kid"]["history"]
    assert "nosuch" not in many, many
    assert [str(o["verdict"]) for o in got] == ["FAIL", "PASS"], got
    assert got[0]["per_criterion"][0]["verdict"] == "fail" and got[1]["per_criterion"], got
    assert all("log_at" in o and "iteration" in o for o in got), got
    e.stop()


def test_the_page_reads_many_verdicts_at_once_with_each_nodes_own_answers():
    e = _seam_delivered_kid()
    _fail(e, "kid")
    with TestClient(create_app(e)) as c:
        many = c.post("/api/verdicts", json=["kid", "nosuch", "root"]).json()
        for i in ("kid", "root"):
            assert many[i] == {**c.get(f"/api/tasks/{i}/verdict").json(), "history": many[i]["history"]}
        assert many["kid"]["verdict"] and many["kid"]["history"], many
        assert "nosuch" not in many and c.post("/api/verdicts", json=[]).json() == {}
    e.stop()


def test_under_solo_a_part_its_issuer_left_to_himself_closes_on_its_holders_self_check():
    """Below the root's seam a part of the person's agent self-verifies (§10.3): no seam, no appointed observer owed."""
    e = _solo_delivered_kid(required=False)
    assert not e.observed_here(TaskId("kid")) and e.observed_here(TaskId("root"))
    assert T.signal(e, "kid", "PASS", "user")["state"] == "DONE"
    e.stop()


def test_who_checks_is_the_issuers_act_signed_by_his_name_not_by_words():
    """Who signs is the login (the author, 2026-12-04: «принимать по цитате — такого шага в каноне нет»): its issuer's
    name appoints with no words of his, one not its issuer is refused whatever words it carries — at the door its
    credential too. CONTROL: drop the issuer check in `Engine.set_checker` and the stranger's appointment is written."""
    e = _solo_delivered_kid(required=False)
    assert TL.set_checker(e, "kid", user_said="проверяй", agent="someone").get("refused"), "by one not its issuer"
    token = CALLER.set(Principal("exec-1", ("exec-1",), "tok-1", "token"))      # …a console of another name, at a door
    try:
        assert TL.TOOLS["set_checker"](e, "kid", user_said="проверяй").get("refused"), "a credential not its issuer's"
    finally:
        CALLER.reset(token)
    assert TL.set_checker(e, "kid", "nobody", agent="user").get("refused"), "a checker not named"
    assert not e.observed_here(TaskId("kid")), "a refused choice wrote it"
    assert TL.set_checker(e, "kid", agent="user")["checker"] == "validator", "its issuer's name, no words of his"
    assert e.observed_here(TaskId("kid"))
    assert not T.signal(e, "kid", "PASS", "user").get("accepted"), "the validator's check was skipped for the self-check"
    assert TL.set_checker(e, "kid", "self", user_said="хватит", agent="user") and not e.observed_here(TaskId("kid"))
    e.stop()


def test_who_checks_is_read_on_the_node():
    """The page draws the box from the node: a setting it could not read redrew it unticked (ui, 64ef46d) — and the
    root, a seam, reads the validator, which it always has."""
    e = _solo_delivered_kid(required=True)
    assert T.get_task(e, "kid")["checker"] == "validator" and T.get_task(e, "root")["checker"] == "validator"
    nodes = {n["id"]: n for n in T.get_graph(e, "root", whole=True)["nodes"]}
    assert nodes["kid"].get("checker") == "validator" and nodes["root"].get("checker") == "validator"
    TL.set_checker(e, "kid", "self", user_said="сам", agent="user")
    assert T.get_task(e, "kid")["checker"] == "self" and "checker" not in {n["id"]: n for n in T.get_graph(e, "root", whole=True)["nodes"]}["kid"]
    e.stop()


def test_at_a_seam_he_issues_who_checks_is_his_appointment():
    """A part a registered executor holds is a seam: issued by the person, who checks it is his appointment there too
    (the author, 2026-11-23: «издатель назначает валидатора и точка») — the system's validator over an agent of the
    system by default, its PASS waiting for it, never for the executor's self-check; on his words himself, his bare
    PASS then being check and signature (§10.2). The choice is offered at the seam, and its executor appoints nothing."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    e.workforce.publish_roster({"exec-1": "llm-executor"})
    _split(e, executor="exec-1")
    e.wait_idle()
    assert T.get_task(e, "kid")["checker"] == "validator", "an agent of the system: the validator by default"
    assert not T.signal(e, "kid", "ACCEPT", "exec-1").get("refused")
    T.signal(e, "kid", "DELIVER", "exec-1", result="ran `check k`: OK", self_validation="PASS")
    assert not T.signal(e, "kid", "PASS", "user").get("accepted"), "the seam's PASS stood on the executor's self-check"
    assert T.available_actions(e, "kid", agent="user")["moves"].get("set_checker") == "user"
    assert TL.set_checker(e, "kid", "self", user_said="сам", agent="exec-1").get("refused"), "its executor appoints nothing"
    assert TL.set_checker(e, "kid", "self", user_said="сам", agent="user").get("refused"), "his name, not his page"
    token = CALLER.set(Principal("user", ("user",), "session", "signed in", "local"))      # …his page
    try:
        assert TL.set_checker(e, "kid", "self", agent="user")["checker"] == "self"
    finally:
        CALLER.reset(token)
    assert T.get_task(e, "kid")["checker"] == "self" and not e.observed_here(TaskId("kid"))   # …his choice, as the gate reads it
    assert T.signal(e, "kid", "PASS", "user")["state"] == "DONE"
    e.stop()


def test_with_no_mode_a_registered_validator_checks_an_internal_node_only_where_its_issuer_set_it(tmp_path):
    """An internal node (Del(child) = Del(parent), §10.3) self-verifies: a registered validator does not observe it unasked,
    and the node says so — who checks it is its issuer's setting on the node (§10.2), never a record nor what is
    registered. Set to the validator, the validator observes it and its FAIL holds the PASS, the node saying so (critic
    over the chooser: it said "self" where the validator observed)."""
    e = _solo_delivered_kid(mode=None, required=False, at=tmp_path)
    agents = _agents(tmp_path, ("p-val", "llm-validator"))
    agents._agents["p-val"]["project"] = "p"
    started, _ = _dispatch_validate(e, agents, {"verdict": "FAIL", "failed_criteria": ["k"], "per_criterion": []})
    assert T.get_task(e, "kid")["checker"] == "self" and "validate:kid" not in started, started
    assert not TL.set_checker(e, "kid", "validator", user_said="проверяй", agent="user").get("refused")
    _dispatch_validate(e, agents, {"verdict": "FAIL", "failed_criteria": ["k"], "per_criterion": [
        {"criterion": "k", "verdict": "fail", "evidence": "ran `check k`: NO", "divergences": ["printed NO where k holds"],
         "observations": [{"behaviour": "the criterion holds", "command": "check k", "printed": "NO",
                           "refutes": True}]}]})
    assert T.get_task(e, "kid")["checker"] == "validator"
    assert not T.signal(e, "kid", "PASS", "user").get("accepted")
    e.stop()


def test_the_choice_is_offered_where_it_exists():
    e = _solo_delivered_kid(required=False)
    assert T.available_actions(e, "kid", agent="user")["moves"].get("set_checker") == "user"
    e.stop()


def test_the_sign_off_offers_a_check_only_where_the_check_is_taken():
    """`validate_result` checks a part the person's chat holds; inside a scope one session carries it is refused, and
    the sign-off offered it there on every self-verified delivery (second critic over 3d28080)."""
    def _step(e):
        return next(s for s in T.next_steps(e)["steps"] if s["task_id"] == "kid")["directive"]
    chat = _solo_delivered_kid(required=False)
    assert "validate_result" in _step(chat)
    chat.stop()
    bare = _solo_delivered_kid(mode=None, required=False)
    assert "SIGN THE VERDICT" in _step(bare), "control: the sign-off step it is about"
    assert "validate_result" not in _step(bare)
    bare.stop()
