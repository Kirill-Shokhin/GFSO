"""ACCEPT_CHALLENGE(new_spec) is the dispute's positive closure (§11.2) and installs a packet exactly as an ASSIGN does
(§11.3). The FSM applied a `new_spec` and the machine issuer sent one, but the signal door took none, so a person or an
agent accepting a challenge could install the corrected contract only by a separate re-ASSIGN — which supersedes the
open challenge with no answering signal (§16.9 exc. 10). Canon audit 2026-12-01, W5's engine half."""
from __future__ import annotations

import dataclasses

import gfso.tools as T
from gfso.core.types import AgentId, Criteria, Signal, SignalData, State, TaskId
from tests.support import criterion
from tests.test_a_dispute_against_oneself_is_its_holders import _root
from tests.test_an_auto_roots_dispute_is_the_systems import _challenged
from tests.test_the_mode_decides_who_holds_what import _engine

FIXED = {"description": "the goal", "criteria": [criterion("g", "G holds, as the dispute reads it")]}


def _disputed():
    e = _engine()
    _root(e)
    _challenged(e, "root")
    return e


def test_the_accepted_dispute_installs_its_corrected_contract_in_one_act():
    e = _disputed()
    out = T.signal(e, "root", "ACCEPT_CHALLENGE", "user", justification="the dispute is right", new_spec=FIXED)
    e.wait_idle()
    t = e.graph.get_task(TaskId("root"))
    assert out["accepted"] and t.state == State.OFFERED, out
    assert [c.description for c in t.spec.criteria] == ["G holds, as the dispute reads it"], t.spec.criteria
    assert [x.signal for x in e.audit_log(TaskId("root"))][-1] == Signal.ACCEPT_CHALLENGE, \
        "one act: the answering signal installs it, no re-ASSIGN beside it"
    e.stop()


def test_a_new_spec_omitting_the_criteria_is_refused_and_nothing_moves():
    e = _disputed()
    out = T.signal(e, "root", "ACCEPT_CHALLENGE", "user", new_spec={"description": "the goal"})
    e.wait_idle()
    assert out.get("refused") and out["would_delete"] == ["criteria"], out
    assert e.graph.get_state(TaskId("root")) == State.CHALLENGED
    e.stop()


def test_the_persons_words_stay_on_a_criterion_the_answer_re_sends_without_them():
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal",
                                       "criteria": [{**criterion("g", "G holds"), "asked": "his words"}]})
    e.wait_idle()
    _challenged(e, "root")
    out = T.signal(e, "root", "ACCEPT_CHALLENGE", "user", new_spec={"description": "the goal",
                                                                     "criteria": [criterion("g", "G holds, sharper")]})
    e.wait_idle()
    t = e.graph.get_task(TaskId("root"))
    assert out["accepted"] and [c.asked for c in t.spec.criteria] == ["his words"], (out, t.spec.criteria)
    e.stop()


def test_a_criterion_with_no_check_is_refused_by_name_and_nothing_moves():
    e = _disputed()
    out = T.signal(e, "root", "ACCEPT_CHALLENGE", "user",
                   new_spec={"description": "the goal", "criteria": [{"name": "g", "description": "G holds"}]})
    e.wait_idle()
    assert not out["accepted"] and "GUARD" not in out.get("error", "") and out.get("error"), out
    assert e.graph.get_state(TaskId("root")) == State.CHALLENGED
    e.stop()


def test_the_systems_own_answer_pinning_nothing_is_refused_on_the_log_by_name():
    """The refusal is the loop's invariant, on the log, where every installed packet lands — and the sender hears it
    by name at once: raised before the queue, the system's own issuer lost the logged refusal its next turn reads."""
    e = _disputed()
    t = e.graph.get_task(TaskId("root"))
    bare = dataclasses.replace(t.spec, criteria=(Criteria("g", "G holds"),))
    entry = e.send_signal_sync(SignalData(signal=Signal.ACCEPT_CHALLENGE, task_id=TaskId("root"),
                                          source=AgentId("user"), new_spec=bare))
    assert entry is not None and entry.rejected and "not admitted" in (entry.error or ""), entry
    assert e.graph.get_state(TaskId("root")) == State.CHALLENGED
    e.stop()


def test_an_answer_dropping_the_register_says_so_with_an_empty_list():
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")],
                                       "accepted_risks": [{"item": "a vendor outage", "predictability": "STATISTICAL",
                                                           "p": 0.1, "impact": "a day", "justification": "seen once",
                                                           "invalidation_condition": "the vendor answers"}]})
    e.wait_idle()
    _challenged(e, "root")
    out = T.signal(e, "root", "ACCEPT_CHALLENGE", "user", new_spec={**FIXED, "accepted_risks": []})
    e.wait_idle()
    assert out["accepted"] and not e.graph.get_task(TaskId("root")).spec.accepted_risks, out
    e.stop()


def test_a_bare_depends_on_entry_is_refused_naming_the_act_that_declares_an_edge():
    e = _disputed()
    T.TOOLS["create_task"](e, "other", {"description": "another goal", "criteria": [criterion("o", "O holds")]})
    e.wait_idle()
    out = T.signal(e, "root", "ACCEPT_CHALLENGE", "user", new_spec={
        "description": "the goal", "criteria": [*FIXED["criteria"], {"name": "o_first", "depends_on": "other"}]})
    e.wait_idle()
    assert not out["accepted"] and "add_dependency" in out["error"], out
    assert e.graph.get_state(TaskId("root")) == State.CHALLENGED
    e.stop()


def test_a_new_spec_rides_accept_challenge_alone():
    e = _disputed()
    out = T.signal(e, "root", "REJECT_CHALLENGE", "user", justification="no", new_spec=FIXED)
    e.wait_idle()
    assert out.get("refused") and "ACCEPT_CHALLENGE" in out["error"], out
    assert e.graph.get_state(TaskId("root")) == State.CHALLENGED
    e.stop()
