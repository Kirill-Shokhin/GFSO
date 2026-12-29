"""Below a root, an undecided validation its issuer's answer does not settle stands with the party above him: where the answer
leaves the undecided criterion as it was, and where it changed it and the next validation leaves that criterion undecided again.

By what was left undecided, never by how many turns were taken (§12.15 Φ3): what is compared is the criterion itself — its text,
its checks, their bounds —, and the criteria already answered once accumulate until a person acts on them, whatever tree
is delivered meanwhile.
A block that carries it is answered by no machine: a RESOLVE_BLOCK of the system's changes nothing for the part, so the question
goes on up to the person.

CONTROLS (run): the comparison of the whole contract in place of the criterion's — the beside case goes red; `left_before` the
last ⊥ alone — the alternation; `undecided_below` answering nothing — the person's cases."""
from __future__ import annotations

import pytest

from gfso import issuer as I, tools as T
from gfso.core.types import State, TaskId
from gfso.engine import FREE_ANSWERS
from gfso.engine.audit import standing_block
from gfso.engine.validation import REPLAN
from tests.engines import _admit, _kid
from tests.support import committed
from tests.undecided import (KA, KB, OPEN, PART, READ, ROOT, UNSEEN, Run, check, held_for_the_person, holds, kept, reissue,
                             report)

NOT_READ = "I am done here"


def _above(run, *said: str) -> str:
    """The words the node above stands blocked with, `said` in them."""
    assert run.state(ROOT) == State.BLOCKED, run.signals()
    words = standing_block(run.e.audit_log(ROOT)).reason
    assert all(s in words for s in ("root.a", *said)), words
    return words


@pytest.mark.parametrize("answer", [
    {"move": "reassign", "justification": "again", "extend_hours": 30}, reissue(KA, KB),
    reissue(KA, KB, holds("kc", "C holds")), reissue(KB)], ids=["no criteria", "echoed", "another beside it", "dropped"])
def test_an_answer_that_leaves_it_as_it_was_climbs(tmp_path, answer):
    """Refused once with the criterion named; given again, it is no answer and the question stands above."""
    run = Run(tmp_path, KA, KB)
    run.validated(report(ka="undecidable", kb="pass"))
    run.machine(answer)
    I.settle(run.e, run.agents, PART, "escalation", str(run.e.graph.issuer_of(PART)), run.verbs)
    run.e.wait_idle()
    assert len(run.packets) == 2 and "ka" in run.packets[1].split("REFUSED")[-1], run.packets[-1][-1500:]
    _above(run, "ka — undecidable", UNSEEN)
    assert run.state() == State.VALIDATING and (PART, "escalation") not in I.open_questions(run.e)
    assert not [r for r in run.e.audit_log(PART) if r.rejected and r.signal.name != "ASSIGN"]
    run.e.stop()


def test_told_what_is_missing_the_issuer_may_still_answer(tmp_path):
    run = Run(tmp_path, KA)
    run.validated(report(ka="undecidable"))
    run.machine(reissue(kept(KA)), reissue(kept(KA, check(3))))
    assert run.swept(1) == 2 and run.state() == State.OFFERED and run.state(ROOT) != State.BLOCKED
    assert run.e.graph.get_task(PART).spec.criteria[0].description == "A holds"
    run.e.stop()


def _answered(run, n: int, undecided: str, *names: str) -> None:
    """A validation leaving `undecided` undecided, the machine rewording each of `names`, and the tree delivered again."""
    run.validated(report(**{k: "undecidable" if k == undecided else "pass" for k in names}))
    run.machine(reissue(*(holds(k, f"{k} holds, reading {n}", i) for i, k in enumerate(names, 1))))
    assert run.swept(1) == 1 and run.state() == State.OFFERED, (run.state(), [p.split("REFUSED")[1:] for p in run.packets])
    run.deliver()


def test_the_same_criterion_undecided_again_climbs_with_no_machine_turn(tmp_path):
    run = Run(tmp_path, KA)
    _answered(run, 1, "ka", "ka")
    run.validated(report(ka="undecidable"))
    assert run.swept(1) == 0
    _above(run, "ka — undecidable", UNSEEN)
    run.e.stop()


def test_a_criterion_left_undecided_two_answers_ago_climbs(tmp_path):
    """ka, kb, ka: ended by what was left undecided, in three validations and two turns."""
    run = Run(tmp_path, KA, KB)
    _answered(run, 1, "ka", "ka", "kb")
    _answered(run, 2, "kb", "ka", "kb")
    run.validated(report(ka="undecidable", kb="pass"))
    assert run.swept(1) == 0 and len(run.packets) == 2 < FREE_ANSWERS and not run.e.spent(PART)
    _above(run, "ka")
    run.e.stop()


def test_a_delivery_that_changed_leaves_the_question_the_same(tmp_path):
    """An executor's new session touches a file: the criterion its issuer answered is undecided again all the same."""
    run = Run(tmp_path, KA)
    run.validated(report(ka="undecidable"))
    run.machine(reissue(holds("ka", "a.py assigns x")))
    assert run.swept(1) == 1
    (tmp_path / "a.py").write_text("x = 2\n")
    run.deliver(committed(tmp_path))
    run.validated(report(ka="undecidable"))
    assert run.swept(1) == 0
    _above(run, "ka — undecidable", UNSEEN)
    run.e.stop()


def test_a_person_acting_on_another_matter_resets_nothing(tmp_path):
    """Only his act on that criterion makes it a new question: a block of the goal he ends over something else of the part
    does not."""
    run = Run(tmp_path, KA)
    _answered(run, 1, "ka", "ka")
    assert T.signal(run.e, "root", "ACCEPT", "exec-1")["accepted"]
    assert T.signal(run.e, "root", "BLOCK", "exec-1", reason="root.a: which vault key does it read?")["accepted"]
    assert T.signal(run.e, "root", "RESOLVE_BLOCK", "user", external=True, action="the old key")["accepted"]
    run.validated(report(ka="undecidable"))
    assert run.swept(1) == 0
    _above(run, "ka — undecidable")
    run.e.stop()


def test_a_criterion_a_verdict_decided_in_between_is_a_new_question(tmp_path):
    """Undecided, changed, FAILed, reworked: what is undecided now was decided since, and its issuer is asked."""
    run = Run(tmp_path, KA)
    _answered(run, 1, "ka", "ka")
    assert T.signal(run.e, "root.a", "FAIL", str(run.e.graph.issuer_of(PART)), failed_criteria=["ka"])["accepted"]
    (tmp_path / "a.py").write_text("x = 9\n")
    again = committed(tmp_path)
    out = T.signal(run.e, "root.a", "DELIVER", str(run.e.graph.get_task(PART).assignee), result="reworked", _recorded=again)
    assert out["state"] == "VALIDATING", out
    run.validated(report(ka="undecidable"))
    run.machine(reissue(holds("ka", "ka holds, reading 2")))
    assert run.swept(1) == 1 and run.state() == State.OFFERED
    run.deliver()
    run.validated(report(ka="undecidable"))
    assert run.swept(1) == 0, "…and from there the same one again climbs"
    _above(run, "ka")
    run.e.stop()


def test_answers_refused_until_the_count_ends_them_climb(tmp_path):
    """A check no derivation shows, over and over: the machine's to lift, and when its turns run out the question goes up."""
    run = Run(tmp_path, KA)
    run.validated(report(ka="undecidable"))
    run.machine({**reissue(holds("ka", "A holds", 3)), "derivations": []})
    run.swept(FREE_ANSWERS)
    _above(run, "ka", str(FREE_ANSWERS))
    held_for_the_person(run, "root.a", "RESOLVE_BLOCK")
    run.e.stop()


def test_a_report_nobody_could_read_climbs_at_once_with_its_cause(tmp_path):
    """No criterion is named by it, so no re-pin answers it."""
    run = Run(tmp_path, KA)
    run.validated(NOT_READ)
    run.machine(reissue(KA))
    assert run.swept(1) == 0
    _above(run, "no reading of this delivery")
    assert T.signal(run.e, "root", "RESOLVE_BLOCK", "user", external=True, action="run it again")["accepted"]
    run.e.wait_idle()
    run.machine(reissue(kept(KA)))
    assert run.swept(1) == 1 and run.state() == State.OFFERED, "his word is acted on: what read nothing is read afresh"
    run.e.stop()


def test_words_that_read_two_ways_are_the_systems_own_to_rewrite_below_the_goal(tmp_path):
    run = Run(tmp_path, KA)
    run.validated(report(ka="not_decidable"))
    run.machine(reissue(holds("ka", "code-point order")))
    assert run.swept(1) == 1 and OPEN in run.packets[0] and run.state() == State.OFFERED
    run.e.stop()


def test_no_machine_answers_the_block_that_carries_it_and_the_person_does(tmp_path):
    """The block on the goal, and his words back: they reach the part's issuer, who is asked afresh."""
    run = Run(tmp_path, KA)
    run.validated(report(ka="undecidable"))
    run.machine(reissue(KA), reissue(KA), {"move": "resolve_block", "justification": "go on", "prerequisites": []})
    assert run.swept() == 2, "the part's issuer twice, no machine over the block"
    assert "RESOLVE_BLOCK" not in run.signals(ROOT)
    held_for_the_person(run, "ka — undecidable", UNSEEN, "RESOLVE_BLOCK")
    assert T.signal(run.e, "root", "RESOLVE_BLOCK", "user", external=True, action="two equal counts: any order will do")["accepted"]
    run.e.wait_idle()
    run.machine(reissue(holds("ka", "equal counts in any order")))
    assert run.swept(1) == 1 and "any order will do" in run.packets[-1] and run.state() == State.OFFERED
    run.e.stop()


def test_it_climbs_one_issuer_at_a_time_and_the_answer_comes_back_down(tmp_path):
    """Two levels under the goal: every block on the way is passed on by the system with no turn, and the person's words
    release the way down to the issuer who asked."""
    run = Run(tmp_path, KA, deliver=False)
    leaf = TaskId("root.a.b")
    assert T.signal(run.e, "root.a", "ACCEPT", str(run.e.graph.get_task(PART).assignee))["accepted"]
    _admit(run.e, "root.a", _kid(str(leaf), ["ka"], holds("kl", "L holds")))
    run.node = leaf
    run.deliver()
    run.validated(report(kl="undecidable"))
    run.machine(reissue(holds("kl", "L holds")))
    assert run.swept() == 2 and [run.state(n) for n in (ROOT, PART, leaf)] == [State.BLOCKED, State.BLOCKED, State.VALIDATING]
    held_for_the_person(run, str(leaf), "kl — undecidable")
    assert T.signal(run.e, "root", "RESOLVE_BLOCK", "user", external=True, action="read it as code points")["accepted"]
    run.e.wait_idle()
    run.machine({"move": "resolve_block", "justification": "he said so", "action": "code points", "prerequisites": []},
                reissue(holds("kl", "L holds by code points")))
    assert run.swept(2) == 2 and "read it as code points" in run.packets[-1] and run.state() == State.OFFERED
    run.e.stop()


def test_a_second_part_waits_behind_the_block_the_first_raised(tmp_path):
    """The goal already blocked by another matter: the part's question waits, no turn paid, and is asked once it resumes."""
    run = Run(tmp_path, KA)
    assert T.signal(run.e, "root", "ACCEPT", "exec-1")["accepted"]
    assert T.signal(run.e, "root", "BLOCK", "exec-1", reason="which vault key?")["accepted"]
    run.validated(report(ka="undecidable"))
    run.machine(reissue(KA))
    I.settle(run.e, run.agents, PART, "escalation", str(run.e.graph.issuer_of(PART)), run.verbs)
    run.e.wait_idle()
    assert run.e.held_above(PART) and (PART, "escalation") not in I.open_questions(run.e)
    assert T.signal(run.e, "root", "RESOLVE_BLOCK", "user", external=True, action="the old key")["accepted"]
    run.e.wait_idle()
    assert (PART, "escalation") in I.open_questions(run.e)
    run.e.stop()


def test_a_stop_asks_nobody_and_the_question_stands_after_it(tmp_path, monkeypatch):
    run = Run(tmp_path, KA)
    run.validated(report(ka="undecidable"))
    run.machine(reissue(holds("ka", "a.py assigns x = 1")))
    d = run.dispatcher(monkeypatch)
    run.e.stops.pause("user")
    d.dispatch_once()
    assert not run.packets and (PART, "escalation") in I.open_questions(run.e)
    run.e.stop()


def test_the_bound_passed_the_question_is_the_same_one(tmp_path):
    """Carried above before VALIDATING's bound, it is asked of no machine again after it."""
    run = Run(tmp_path, KA)
    run.validated(report(ka="undecidable"))
    run.machine(reissue(KA))
    run.swept()
    run.lapse()
    assert run.swept() == 0 and (PART, "escalation") not in I.open_questions(run.e)
    run.e.stop()


@pytest.mark.parametrize("his,other", [(True, False), (True, True), (False, False)],
                         ids=["his plan", "his plan, another matter's block", "the system's cut"])
def test_what_was_read_whole_is_not_issued_again_on_his_word(tmp_path, monkeypatch, his, other):
    """A re-issue of an input already read buys no run, so his RESOLVE_BLOCK starts none: re-issued all the same, the part was
    delivered 25 times with no validator run, and a count ended it."""
    run = Run(tmp_path, READ, plan_is_his=his)
    if other:
        assert T.signal(run.e, "root", "ACCEPT", "exec-1")["accepted"]
        assert T.signal(run.e, "root", "BLOCK", "exec-1", reason="which vault key?")["accepted"]
    run.passed_in_an_edited_copy(monkeypatch)
    run.machine({"move": "reassign", "justification": "again", "extend_hours": 30})
    if not other:                 # …swept, the machine would answer the other matter by a re-issue of the goal
        run.swept()
        _above(run)
    out = T.signal(run.e, "root", "RESOLVE_BLOCK", "user", external=True, action="go on, run it again")
    assert out["accepted"] or his and not other, out
    run.e.wait_idle()
    turns, sent, runs = run.passes(monkeypatch)
    assert (sent, runs) == (0, 0) and turns <= (1 if his else 2), (turns, sent, runs)
    assert "answers on this split" not in _above(run, "ka — undecidable")
    held_for_the_person(run, "ka — undecidable")
    run.e.stop()


def test_his_step_promises_no_run_where_none_is_bought(tmp_path, monkeypatch):
    """The input is spent: his step names the act that changes it, and words alone are refused with that act."""
    run = Run(tmp_path, READ, plan_is_his=True)
    run.passed_in_an_edited_copy(monkeypatch)
    run.machine(reissue(kept(KA)))
    assert run.swept() == 0
    step = held_for_the_person(run, "ka — undecidable", REPLAN)
    assert "has it run again" not in step["directive"], step["directive"]
    out = T.signal(run.e, "root", "RESOLVE_BLOCK", "user", external=True, action="run it again")
    assert not out["accepted"] and REPLAN in out["error"], out
    run.e.stop()
