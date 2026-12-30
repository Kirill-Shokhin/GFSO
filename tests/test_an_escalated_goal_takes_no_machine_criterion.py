"""At a goal the system accepts for the person, its rework rounds spent on a FAIL, the machine's decision installs no criterion
and no check: what it would change is his step, as it proposes it.

Spent rounds hand the issuer a question, not a verdict (§12.15 Φ3), and the contract it is about is the person's (§10.1). A
criterion his validation left undecided beside the failed one is a defect of his spec (§7.1): one the machine added «by code
point» chose the reading for him, the next validation passed on it, and his goal closed DONE with nobody asked.

CONTROLS (run): `_rounds_spent_on_his_goal` False — every proposal is installed; without `is_auto_root` — the part below;
`_taken_up` as it was — what a `block` proposes; `_rounds_left` without its undecided — the criterion beside."""
from __future__ import annotations

import json

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso import issuer as I
from gfso.core.types import State
from tests.disputes import as_the_person
from tests.support import BREAKS, committed, criterion, until
from tests.undecided import KA, PART, ROOT, Run, check, held_for_the_person, holds, kept, reissue, repin, report

READS = ["mixed case was not probed"]
KB = {"name": "kb", "description": "a.py assigns x = 2",
      "check": [{"behaviour": "a.py assigns 2", "command": "cat a.py", "expect": "x = 2", "mutation": BREAKS}]}
CHOSEN = {**check(7), "behaviour": "Txt comes before abc"}
ORDER = holds("kz", "the order is by code point", 7)


def _spent(tmp_path, ka=READS, part: bool = False) -> Run:
    """The goal, or a part of it, delivered and failed on `kb` until its rounds are spent, its last validation saying `ka`."""
    def goal(e):
        """Its bound one round."""
        T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")] if part
                                           else [KA, KB]}, assignee="exec-1")
        e.wait_idle()
    run = Run(tmp_path, KA, KB, part=part, goal=goal, deliver=False)
    issuer = str(run.e.graph.issuer_of(run.node))
    T.TOOLS["revise"](run.e, str(run.node), max_iterations=1, agent=issuer)
    run.e.wait_idle()
    run.deliver()
    for n in range(2):
        if n:
            (tmp_path / "a.py").write_text("x = 5\n")
            T.signal(run.e, str(run.node), "DELIVER", str(run.e.graph.get_task(run.node).assignee), result="again",
                     _recorded=committed(tmp_path))
            run.e.wait_idle()
            said = json.loads(report(ka=ka, kb="fail").split("```json\n")[1].split("\n```")[0])
            said["per_criterion"][1]["observations"] = [{"behaviour": "kb", "command": "cat a.py", "printed": "x = 5"}]
            run.validated("```json\n" + json.dumps(said) + "\n```")
        T.signal(run.e, str(run.node), "FAIL", issuer, failed_criteria=["kb"])
        run.e.wait_idle()
    assert run.state() == State.ESCALATED and dict(I.open_questions(run.e)) == {run.node: "escalation"}
    return run


def _contract(run) -> tuple:
    """What the node demands."""
    return run.e.graph.get_task(run.node).spec.criteria


ANSWERS = {
    "a new criterion": (reissue(kept(KA), kept(KB), ORDER, max_iterations=9), "a new criterion «kz»"),
    "a further check": (reissue(kept(KA, CHOSEN), kept(KB)), "«ka» would be checked by"),
    "a check for a check": (repin(KA, 3, kept(KB)), "echo 3"),
    "another text": (reissue({**KA, "description": "A holds in code-point order"}, kept(KB)),
                     "would read «A holds in code-point order»"),
    "a block that proposes": ({**reissue(kept(KA), kept(KB), ORDER), "move": "block", "justification": "which order is meant?"},
                              "a new criterion «kz»")}


@pytest.mark.parametrize("name", ANSWERS)
def test_what_the_machine_would_demand_is_put_to_him_and_nothing_is_installed(tmp_path, name):
    answer, proposed = ANSWERS[name]
    run = _spent(tmp_path)
    was = _contract(run)
    run.machine(answer)
    assert run.swept() == 1, "one turn, and it is his"
    assert "goes to them as your proposal, nothing installed" in run.packets[-1], "and it was told so"
    assert _contract(run) == was and run.state() == State.ESCALATED
    held_for_the_person(run, proposed, "kb — fail", "x = 5", "ka — undecidable", READS[0], "rounds are spent (1/1)")
    run.e.stop()


def test_with_nothing_undecided_beside_the_failure_it_is_his_as_well(tmp_path):
    run = _spent(tmp_path, ka="pass")
    was = _contract(run)
    run.machine(ANSWERS["a new criterion"][0])
    assert run.swept() == 1 and _contract(run) == was
    step = held_for_the_person(run, "a new criterion «kz»", "kb — fail")
    assert "ka — " not in step["directive"], step["directive"]
    run.e.stop()


def test_a_criterion_added_on_the_goals_plan_question_installs_nothing_either(tmp_path):
    """The other move that writes the goal's contract."""
    run = _spent(tmp_path)
    was = _contract(run)
    run.machine(ANSWERS["a new criterion"][0])
    done, why = I.apply_move(run.e, ROOT, "plan", "system", {**reissue(ORDER), "move": "add_criterion"}, run.verbs)
    run.e.wait_idle()
    assert not done and "a new criterion «kz»" in why and _contract(run) == was and run.state() == State.ESCALATED
    held_for_the_person(run, "a new criterion «kz»")
    run.e.stop()


def test_the_products_own_pass_asks_him(tmp_path, monkeypatch):
    run = _spent(tmp_path)
    was = _contract(run)
    run.machine(ANSWERS["a new criterion"][0])
    d = run.dispatcher(monkeypatch)
    until(lambda: (d.dispatch_once(), run.e.wait_idle(), run.e.asked_of_him(ROOT))[2], every=0.05)
    assert _contract(run) == was and run.state() == State.ESCALATED
    held_for_the_person(run, "a new criterion «kz»")
    run.e.stop()


def _his(run, verb: str, *a, **kw):
    """A move of his through the door."""
    out = as_the_person(TL.TOOLS[verb], run.e, "root", *a, agent="user", **kw)
    run.e.wait_idle()
    return out


MOVES = {
    "rewords": (lambda run: _his(run, "edit_criteria", [{**KA, "description": "A holds, any order"}]), State.OFFERED),
    "gives more rounds": (lambda run: _his(run, "revise", max_iterations=4), State.OFFERED),
    "closes": (lambda run: as_the_person(TL.TOOLS["signal"], run.e, "root", "CANCEL", "user", reason="enough"), State.CANCELLING)}


@pytest.mark.parametrize("name", MOVES)
def test_each_move_his_step_offers_lands(tmp_path, name):
    move, to = MOVES[name]
    run = _spent(tmp_path)
    run.machine(ANSWERS["a new criterion"][0])
    run.swept()
    offered = run.persons_step()["directive"]
    assert all(m in offered for m in ("max_iterations=N", "spec=<the corrected contract>", "signal=CANCEL")), offered
    out = move(run)
    run.e.wait_idle()
    assert run.state() == to, out
    assert not run.e.asked_of_him(ROOT)
    run.e.stop()


def test_more_rounds_under_his_contract_stay_the_machines_and_what_stays_undecided_is_his(tmp_path):
    """No counter ends the goal: the rounds go on over what he demands, and once the failure is gone the open reading asks him."""
    run = _spent(tmp_path)
    was = _contract(run)
    run.machine({"move": "reassign", "justification": "the work can be repaired", "max_iterations": 2})
    assert run.swept(1) == 1 and run.state() == State.OFFERED and _contract(run) == was
    (tmp_path / "a.py").write_text("x = 2\n")
    run.deliver(committed(tmp_path))
    run.validated(report(ka=READS, kb="pass"))
    assert run.swept() == 0 and _contract(run) == was
    held_for_the_person(run, "ka", READS[0])
    run.e.stop()


def test_below_the_goal_the_machine_issuers_decision_is_its_own(tmp_path):
    run = _spent(tmp_path, part=True)
    assert run.node == PART
    run.machine(ANSWERS["a new criterion"][0])
    assert run.swept(1) == 1 and run.state() == State.OFFERED
    assert [c.name for c in _contract(run)] == ["ka", "kb", "kz"]
    run.e.stop()
