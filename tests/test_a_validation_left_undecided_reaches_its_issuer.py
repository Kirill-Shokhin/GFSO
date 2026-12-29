"""A validation that returns no verdict is its issuer's question in the same pass, the undecided criterion named — not a wait for
VALIDATING's bound to hand the node on.

⊥ is no event of the machine and the bound is the latest end of the wait (§12.2); VALIDATING's owner is the issuer and he has a
move at once (§12.13). user-path-20261228-160302 stood silent for 31 minutes with that move untaken. Every bound is off here
(`state_timeout=0`): what is asked is asked by the ⊥ itself.

CONTROL (run): `Engine.undecided_with_its_issuer` answering False in VALIDATING — every case but the controls goes red."""
from __future__ import annotations

import pytest

from gfso import issuer as I
from gfso.core.types import Signal, State
import gfso.tools as T
import gfso.validate as VAL
from tests.support import until
from tests.undecided import (KA, KB, PART, ROOT, UNSEEN, Run, held_for_the_person, holds, kept, reissue, repin, report,
                             seconds)

WHERE = pytest.mark.parametrize("part", [True, False], ids=["a part", "the goal"])
UNDECIDED = report(ka="undecidable", kb="pass")


def _asked(run) -> dict:
    return dict(I.open_questions(run.e))


def test_the_pass_that_records_it_asks_the_issuer_by_the_criterions_name(tmp_path, monkeypatch):
    """Through the product's own pass, on a part the system issues: the ⊥ recorded, its issuer is asked with the criterion and
    why, his answer lands."""
    run = Run(tmp_path, KA, KB)
    run.validator.answers = (UNDECIDED,)
    run.machine(repin(KA, 3, kept(KB)))
    d = run.dispatcher(monkeypatch)
    assert until(lambda: (d.dispatch_once(), run.state() == State.OFFERED)[1], every=0.1), (run.state(), run.packets)
    packet = run.packets[0]
    assert "- ka — undecidable" in packet and UNSEEN in packet and "- kb — " not in packet, packet[-2500:]
    assert "TIMEOUT" not in run.signals() and len(run.validator.calls) == 2
    run.e.stop()


def test_at_the_goal_the_pass_that_records_it_asks_the_person_with_no_machine_turn(tmp_path, monkeypatch):
    """The issuer there is the system for him, the criterion his: his step stands in the same passes, no model asked."""
    run = Run(tmp_path, KA, KB, part=False)
    run.validator.answers = (UNDECIDED,)
    run.machine(repin(KA, 3, kept(KB)))
    d = run.dispatcher(monkeypatch)
    assert until(lambda: (d.dispatch_once(), run.e.asked_of_him(ROOT))[1], every=0.1), run.state()
    held_for_the_person(run, "ka — undecidable", UNSEEN)
    assert not run.packets and "TIMEOUT" not in run.signals() and len(run.validator.calls) == 2
    run.e.stop()


@WHERE
@pytest.mark.parametrize("reports", [(report(ka="pass"),), (report(ka=["an empty directory was not probed"]), report(ka="pass"))],
                         ids=["a clean pass", "a remark its re-ask clears"])
def test_what_is_decided_in_the_end_asks_nobody(tmp_path, monkeypatch, part, reports):
    """The controls: as before this question existed."""
    run = Run(tmp_path, KA, part=part)
    run.machine(reissue(kept(KA)))
    run.validator.answers = reports
    d = run.dispatcher(monkeypatch)
    assert until(lambda: (d.dispatch_once(), run.state() == State.DONE)[1], every=0.1), run.state()
    assert not run.packets and not run.e.asked_of_him(ROOT) and len(run.validator.calls) == len(reports)
    run.e.stop()


@WHERE
def test_the_question_stands_while_the_delivery_waits_and_its_packet_says_so(tmp_path, part):
    run = Run(tmp_path, KA, KB, part=part)
    assert run.node not in _asked(run)
    assert run.validated(UNDECIDED) == VAL.BOTTOM and run.state() == State.VALIDATING
    assert _asked(run) == {run.node: "escalation"}
    packet = I.issuer_context(run.e, run.node, "escalation")
    assert "- ka — undecidable" in packet and "VALIDATING" in packet and "is ESCALATED" not in packet, packet[-2500:]
    run.e.stop()


def test_a_pass_over_what_nothing_observed_is_asked_alike(tmp_path):
    """The measured run: every word `pass`, one behaviour said unobserved."""
    run = Run(tmp_path, KA, KB)
    assert run.validated(report(ka=["mixed case was not probed"], kb="pass")) == VAL.BOTTOM
    assert _asked(run) == {PART: "escalation"} and "mixed case was not probed" in I.issuer_context(run.e, PART, "escalation")
    run.e.stop()


def test_the_step_of_the_node_names_the_criterion(tmp_path):
    run = Run(tmp_path, KA, KB)
    run.validated(UNDECIDED)
    (step,) = [s for s in T.next_steps(run.e)["steps"] if s["task_id"] == "root.a"]
    assert "ka — undecidable" in step["directive"] and "kb — " not in step["directive"], step
    assert all("validate_result" not in str(w["opens_with"]) for w in run.e.in_flight_nodes()), run.e.in_flight_nodes()
    run.e.stop()


def test_none_is_asked_while_the_one_re_ask_is_owed(tmp_path):
    """The control: a validation not ended is no question yet."""
    run = Run(tmp_path, KA, KB)
    run.validator.answers = (UNDECIDED,)
    assert VAL.auto_validate(run.e, PART, run.agents, _llm=run.validator) == VAL.ASK_AGAIN
    assert _asked(run) == {}
    run.e.stop()


def test_none_is_asked_once_a_verdict_is_on_the_record(tmp_path):
    """The control: decided, it is to be signed."""
    run = Run(tmp_path, KA)
    assert run.validated(report(ka="pass")) not in (VAL.BOTTOM, VAL.ASK_AGAIN)
    assert _asked(run) == {}
    run.e.stop()


@WHERE
def test_a_check_that_ran_past_its_bound_is_the_machines_by_the_seconds_it_needs(tmp_path, part):
    """The record shows the system's own run of it cut: the seconds answer it, on the person's goal too, and nobody is asked."""
    run = Run(tmp_path, KA, part=part)
    run.cut("ka")
    run.machine(reissue(seconds(KA)))
    assert run.swept(1) == 1 and run.state() == State.OFFERED, run.packets[-1][-900:]
    assert run.e.graph.get_task(run.node).spec.criteria[0].check[0].bound_s == 600
    run.e.stop()


def test_over_an_unjudged_delivery_a_part_is_offered_its_reissue_and_the_way_up_alone(tmp_path):
    """§12.16 (ii), §16.9 exception 4: no move discards a delivery nobody indicted, nor gives it to another executor."""
    run = Run(tmp_path, KA)
    run.validated(report(ka="undecidable"))
    task, by = run.e.graph.get_task(PART), str(run.e.graph.issuer_of(PART))
    assert I.moves_for(run.e, task, "escalation") == ("reassign", "block")
    who = str(task.assignee)
    run.machine(reissue(holds("ka", "a.py assigns x = 1"), another_executor=True))
    I.settle(run.e, run.agents, PART, "escalation", by, run.verbs)
    run.e.wait_idle()
    assert run.state() == State.OFFERED and str(run.e.graph.get_task(PART).assignee) == who
    run.e.stop()


def test_his_answer_is_read_by_the_next_validation(tmp_path):
    """The loop closes: re-pinned, re-delivered, decided."""
    run = Run(tmp_path, KA)
    run.validated(report(ka="undecidable"))
    run.machine(reissue(holds("ka", "a.py assigns x = 1")))
    run.swept(1)
    run.deliver()
    assert run.validated(report(ka="pass")) not in (VAL.BOTTOM, VAL.ASK_AGAIN)
    assert run.e.current_exec_verdict(PART)["verdict"] == "PASS" and run.state(ROOT) != State.BLOCKED
    assert Signal.TIMEOUT.name not in run.signals()
    run.e.stop()
