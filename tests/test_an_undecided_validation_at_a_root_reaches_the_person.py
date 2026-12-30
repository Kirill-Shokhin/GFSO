"""At the goal the system accepts for the person, an undecided validation the machine cannot settle is his step at once, the
criterion named: where the machine's answers leave it as it was, and where it changed and is undecided again.

Whoever cannot decide pass or fail has found a defect of the spec (§7.1), and the goal's spec is his, whoever typed it: over his
criterion the machine makes no move of content, for each such answer passed the next validation on a reading he never chose.
Its one move there is the time of a check that ran out of it; whatever else it states goes to him as proposed. So «as it was»
and «changed» are reached at the goal through that move alone, and everything else is his before any answer. His step opens
with his criterion, never with a verdict his agent is told to record (§12.13, §12.10).

CONTROLS (run): `his_to_make` without VALIDATING — every held case goes red; `undecided_lifts` in the old order — the first
move; `_wait_began` without the undecided lapse — the bound's case; `_asks_what_is_his` False — the proposals."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

import gfso.validate as VAL
from gfso import issuer as I, tools as T, tools_llm as TL
from gfso.core.types import State
from gfso.decompose import artifact as A
from gfso.engine import FREE_ANSWERS
from tests.disputes import as_the_person
from tests.support import BREAKS, REGISTER, committed
from tests.undecided import (ABSENT, KA, KB, OPEN, READ, ROOT, UNSEEN, Run, check, held_by, held_for_the_person, holds, kept, reissue,
                             repin, report, seconds)


def _his(run, *said: str) -> dict:
    """The goal still waits with its delivery, its contract untouched, and the step is his by his criterion."""
    was = [c.description for c in run.e.graph.get_task(ROOT).spec.criteria]
    step = held_for_the_person(run, "ka", *said)
    assert run.state() == State.VALIDATING and was[0] == "A holds"
    assert step["call"]["verb"] == "edit_criteria" and step["call"]["by"] == "user", step["call"]
    assert "NOT YOURS" not in step["directive"] and "keep waiting" not in step["directive"], step["directive"]
    assert "move(s) are yours" in str(TL.needs_its_customer(as_the_person(T.next_steps, run.e)))
    return step


def test_it_is_his_at_once_with_no_machine_turn(tmp_path):
    """Undecided by what nothing observed: the criterion is his, so there is no machine answer to leave it as it was."""
    run = Run(tmp_path, KA, KB, part=False)
    run.validated(report(ka="undecidable", kb="pass"))
    run.machine(reissue(kept(KA), kept(KB)))
    assert run.swept() == 0
    _his(run, "ka — undecidable", UNSEEN)
    run.e.stop()


def test_left_as_it_was_twice_it_is_his(tmp_path):
    """Where a check only ran out of time the machine is asked for its seconds; giving none, it hands the question on."""
    run = Run(tmp_path, KA, KB, part=False)
    run.cut("ka")
    run.machine(reissue(kept(KA), kept(KB)))
    assert run.swept() == 2
    _his(run, "ka — undecidable", "past")
    run.e.stop()


@pytest.mark.parametrize("touched", [False, True], ids=["the same tree", "a file changed"])
@pytest.mark.parametrize("cut", [True, False], ids=["out of time again", "nothing observed it"])
def test_changed_and_undecided_again_it_is_his_with_no_further_turn(tmp_path, touched, cut):
    run = Run(tmp_path, KA, KB, part=False)
    run.cut("ka")
    run.machine(reissue(seconds(KA), kept(KB)))
    assert run.swept() == 1 and run.state() == State.OFFERED
    (tmp_path / "a.py").write_text("x = 2\n")
    run.deliver(committed(tmp_path) if touched else None)
    run.cut("ka") if cut else run.validated(report(ka="undecidable", kb="pass"))
    assert run.swept() == 0
    _his(run, "ka — undecidable", "undecided again")
    run.e.stop()


def test_the_criteria_left_undecided_by_turns_reach_him_by_content(tmp_path):
    """ka, kb, ka at the goal, each time a check out of its time."""
    run = Run(tmp_path, KA, KB, part=False)
    for left, answer in (("ka", reissue(seconds(KA), kept(KB))), ("kb", reissue(kept(KA), seconds(KB)))):
        run.cut(left)
        run.machine(answer)
        assert run.swept() == 1 and run.state() == State.OFFERED, run.packets[-1][-900:]
        run.deliver()
    run.cut("ka")
    assert run.swept() == 0
    _his(run, "ka: undecided again")
    run.e.stop()


def test_words_of_his_that_read_two_ways_are_his_at_once(tmp_path):
    """No machine turn: a check it pinned would choose the reading for him."""
    run = Run(tmp_path, KA, part=False)
    run.validated(report(ka="not_decidable"))
    run.machine(repin(KA, 3))
    assert run.swept() == 0
    _his(run, OPEN)
    run.e.stop()


def test_what_the_machine_says_it_cannot_answer_goes_with_the_criterion_named(tmp_path):
    run = Run(tmp_path, KA, part=False)
    run.cut("ka")
    run.machine({"move": "block", "justification": "which order is meant?", "criteria": [
        {"name": "ka", "description": "A holds, any order", "check": KA["check"]}]})
    assert run.swept() == 1
    _his(run, "which order is meant?", "ka — undecidable", "would read «A holds, any order»")
    run.e.stop()


def test_a_report_nobody_could_read_is_his_with_its_cause(tmp_path):
    run = Run(tmp_path, KA, part=False)
    run.validated("nothing to parse")
    run.machine(reissue(kept(KA)))
    assert run.swept() == 0
    step = held_for_the_person(run, "no reading of this delivery")
    assert step["call"]["verb"] == "revise", "what read nothing buys a fresh run as it stands"
    run.e.stop()


@pytest.mark.parametrize("words,said", [("not_decidable", OPEN), ("undecidable", UNSEEN), (None, "past")])
def test_silent_he_is_asked_it_still_once_the_bound_passed(tmp_path, words, said):
    """One wait: no machine is asked his question again."""
    run = Run(tmp_path, KA, part=False)
    run.validated(report(ka=words)) if words else run.cut("ka")
    run.machine(reissue(kept(KA)))
    run.swept()
    run.lapse()
    assert run.swept() == 0
    step = held_for_the_person(run, "ka", said)
    assert step["call"]["verb"] == "edit_criteria", step["call"]
    run.e.stop()


def test_his_text_is_a_new_contract_and_the_machine_is_asked_afresh_over_it(tmp_path):
    run = Run(tmp_path, KA, part=False)
    run.validated(report(ka="not_decidable"))
    run.machine(reissue(kept(KA)))
    run.swept()
    out = as_the_person(TL.TOOLS["edit_criteria"], run.e, "root", [{**KA, "description": "A holds in code-point order"}], agent="user")
    run.e.wait_idle()
    assert run.state() == State.OFFERED and not run.e.asked_of_him(ROOT), out
    run.deliver()
    run.cut("ka")
    assert dict(I.open_questions(run.e)) == {ROOT: "escalation"}
    run.machine(reissue(seconds(KA)))
    assert run.swept() == 1 and run.state() == State.OFFERED
    run.e.stop()


def test_below_the_goal_both_cases_reach_him_through_the_block_that_carries_them(tmp_path):
    """The part's issuer executes the goal: his BLOCK stands on it, and the goal's step is the person's."""
    for n, again in enumerate((False, True)):
        d = tmp_path / str(n)
        d.mkdir()
        run = Run(d, KA)
        run.validated(report(ka="undecidable"))
        run.machine(reissue(holds("ka", "a.py assigns x = 1") if again else KA))
        run.swept(1)
        if again:
            run.deliver()
            run.validated(report(ka="undecidable"))
        run.swept()
        assert run.state(ROOT) == State.BLOCKED
        held_for_the_person(run, "root.a", "ka — undecidable", UNSEEN)
        run.e.stop()


#: what a validator says of words that leave a reading open where it calls the criterion a pass: the measured run's remark
READS = ["case-sensitivity of «alphabetical» is not stated by the criterion; mixed case was not probed"]
CHOSEN = {**check(7), "behaviour": "Txt comes before abc"}
ORDER = holds("kz", "the order is by code point", 7)


def by_file(name: str) -> dict:
    """A check decided by a named test file, which owes no derivation (`blind.runs_tests`)."""
    return {"behaviour": f"{name} passes", "command": f"python -m pytest -q tests/{name}.py", "expect": ""}


def _swap(new: dict, *derived: tuple) -> dict:
    """The machine's answer putting `new` in place of the check of `ka`, with these derivations."""
    return {"move": "reassign", "justification": "the old check is false", "derivations": [
        {"criterion": "ka", "probe": c, "derived_by": d} for c, d in derived],
        "criteria": [{"name": "ka", "description": "", "check": [new]}]}


FILE = {**KA, "check": [{**by_file("test_his"), "mutation": BREAKS}]}
WERE = KA["check"][0]["command"]
#: name → (the criterion as it stands, the machine's answer, what of it he reads as proposed)
ANSWERS = {
    "a further check": (KA, reissue(kept(KA, CHOSEN)), "«ka» would be checked by"),
    "a new criterion": (KA, reissue(kept(KA), ORDER), "a new criterion «kz»"),
    "a check and a criterion": (KA, reissue(kept(KA, CHOSEN), ORDER), "a new criterion «kz»"),
    "another text": (KA, reissue({**KA, "description": "A holds in code-point order"}), "would read «A holds in code-point order»"),
    "a test file for a test file, underived": (FILE, _swap(by_file("test_mine")), "tests/test_mine.py"),
    "a check for a check, by constants": (KA, _swap(CHOSEN, (CHOSEN["command"], "echo 7"), (WERE, "echo 'not 1'")), "echo 7"),
    "a test file for a check": (KA, _swap(by_file("test_mine"), (WERE, "echo 'not 1'")), "tests/test_mine.py"),
    "the same check under another label": (KA, _swap({**KA["check"][0], "behaviour": "sorts by code point"}), ""),
    "seconds for a check that ran": (KA, reissue(seconds(KA)), None)}
GOALS = pytest.mark.parametrize("where", ["the goal", "a part of his plan"])


@GOALS
@pytest.mark.parametrize("name", ANSWERS)
def test_no_answer_of_the_machines_chooses_what_his_words_leave_open(tmp_path, monkeypatch, where, name):
    """Each would have the next validation pass over a reading he never chose. He is asked at once and no machine is; the
    same answer made as a move all the same installs nothing."""
    stands, answer, proposed = ANSWERS[name]
    (tmp_path / "tests").mkdir()
    (tmp_path / "pytest.ini").write_text("[pytest]\n")    # …its own root: read from the temp's above, it met others' files going
    for file in ("test_his", "test_mine"):
        (tmp_path / "tests" / f"{file}.py").write_text("def test_it():\n    pass\n")
    run = Run(tmp_path, stands, part=where != "the goal", plan_is_his=where != "the goal")
    was = run.e.graph.get_task(run.node).spec
    run.validated(report(ka=READS))
    run.machine(answer)
    assert run.swept() == 0
    held_for_the_person(run, READS[0])
    if proposed is not None:
        assert not I.apply_move(run.e, run.node, "escalation", str(run.e.graph.issuer_of(run.node)), answer)[0]
        run.e.wait_idle()
    assert run.e.graph.get_task(run.node).spec == was and not run.ended(monkeypatch) and run.state() == State.VALIDATING
    run.e.stop()


@GOALS
@pytest.mark.parametrize("name", [n for n in ANSWERS if ANSWERS[n][2] is not None])
def test_asked_only_for_seconds_it_proposes_the_rest_and_installs_nothing(tmp_path, where, name):
    """The one turn it has over his criterion, a check out of its time: whatever else it states goes to him as proposed."""
    stands, answer, said = ANSWERS[name]
    run = Run(tmp_path, stands, part=where != "the goal", plan_is_his=where != "the goal")
    was = run.e.graph.get_task(run.node).spec
    run.cut("ka")
    run.machine(answer)
    assert run.swept() == 1
    assert run.e.graph.get_task(run.node).spec == was and run.state() == State.VALIDATING
    held_for_the_person(run, "ka", said)
    run.e.stop()


@GOALS
@pytest.mark.parametrize("says", ["not_decidable", "undecidable"])
def test_a_word_of_the_validators_beside_a_cut_check_is_his_and_no_seconds_answer_it(tmp_path, monkeypatch, where, says):
    """The system's run of the check is cut AND the validator says it cannot decide: its word is kept beside the cut, so time
    is not all that stands against the criterion. Overwritten, the seconds were given and the next validation passed."""
    run = Run(tmp_path, KA, part=where != "the goal", plan_is_his=where != "the goal")
    was = run.e.graph.get_task(run.node).spec
    assert run.cut("ka", says=says) == VAL.BOTTOM
    run.machine(reissue(seconds(KA)))
    assert run.swept() == 0
    step = held_for_the_person(run, {"not_decidable": OPEN, "undecidable": UNSEEN}[says], "only they say what it means")
    assert says == "undecidable" or "own word is `not_decidable`" in step["directive"], step["directive"]
    assert run.e.graph.get_task(run.node).spec == was and not run.ended(monkeypatch) and run.state() == State.VALIDATING
    run.e.stop()


@GOALS
def test_seconds_past_what_a_check_may_have_are_no_answer(tmp_path, where):
    """The door refuses them each time: his at the first, with what is true, not after the turns run out."""
    run = Run(tmp_path, KA, part=where != "the goal", plan_is_his=where != "the goal")
    run.cut("ka")
    run.machine(reissue(seconds(KA, 100_000)))
    assert run.swept() == 1
    held_for_the_person(run, "ka: its check does not finish within the time a check may have")
    run.e.stop()


def test_a_check_the_system_could_not_run_is_said_as_that(tmp_path, monkeypatch):
    """His words are not in question: he reads why it did not run, and first what ends it — the run again."""
    run = Run(tmp_path, KA, part=False)
    run.cut("ka", row=ABSENT)
    run.machine(reissue(kept(KA)))
    assert run.swept() == 0
    step = held_for_the_person(run, "could not run", "mytool", "not in question", "once what stopped the check is repaired")
    assert "only they say what it means" not in step["directive"] and step["call"]["verb"] == "revise", step
    out = as_the_person(TL.TOOLS["revise"], run.e, "root", agent="user", deadline=(
        datetime.now() + timedelta(days=2)).isoformat(timespec="seconds"))
    assert "deadline" in step["call"] and not out.get("refused"), (step["call"], out)
    run.e.wait_idle()
    assert run.state() == State.OFFERED and run.ended(monkeypatch)
    run.e.stop()


def test_on_a_part_of_his_plan_his_go_on_runs_that_check_again(tmp_path, monkeypatch):
    """No new cut of his plan is asked for; his answer to the block is acted on."""
    run = Run(tmp_path, KA, plan_is_his=True)
    run.cut("ka", row=ABSENT)
    run.machine(reissue(kept(KA)))
    assert run.swept() == 0
    step = held_for_the_person(run, "root.a", "mytool", "not in question", "RESOLVE_BLOCK has it run again")
    assert "new cut" not in step["directive"], step["directive"]
    assert T.signal(run.e, "root", "RESOLVE_BLOCK", "user", external=True, action="installed, run it again")["accepted"]
    run.e.wait_idle()
    assert run.swept() == 1 and run.state() == State.OFFERED and "installed, run it again" in run.packets[-1]
    assert run.ended(monkeypatch)
    run.e.stop()


def test_a_criterion_the_report_left_out_is_said_as_the_instruments_gap(tmp_path):
    run = Run(tmp_path, KA, KB, part=False)
    run.validated(report(kb="pass"))
    run.machine(reissue(kept(KA), kept(KB)))
    assert run.swept() == 0
    step = held_for_the_person(run, "'ka'", "did not cover it", "the instrument's gap")
    assert "only they say what it means" not in step["directive"], step["directive"]
    run.e.stop()


def test_every_move_his_step_offers_is_one_the_door_takes(tmp_path):
    """Rewording comes first, and recording his own verdict is how he accepts the delivery as it stands."""
    run = Run(tmp_path, KA, part=False)
    run.validated(report(ka=READS))
    run.machine(reissue(kept(KA)))
    run.swept()
    step = held_for_the_person(run, "how you accept the delivery as it stands")
    assert [m.verb for m in run.e.undecided_lifts(ROOT)] == ["edit_criteria", "record_verdict", "signal"]
    assert "record_verdict" in step["directive"], step["directive"]
    as_the_person(TL.TOOLS["edit_criteria"], run.e, "root", [{**KA, "description": "A holds; case does not matter"}], agent="user")
    run.e.wait_idle()
    assert run.state() == State.OFFERED
    run.e.stop()


@pytest.mark.parametrize("kind", ["human", "external"])
def test_every_move_his_step_offers_is_one_the_door_takes_whoever_executes(tmp_path, kind):
    """Where no machine executes, a PASS on his own record is refused, so recording one is not offered; what is offered moves
    the goal."""
    run = Run(tmp_path, KA, part=False, goal=held_by("colleague", kind), deliver=False)
    run.delivered_by_hand("colleague")
    run.validated(report(ka=READS))
    run.machine(reissue(kept(KA)))
    run.swept()
    step = held_for_the_person(run, "DECIDE on 'root'")
    assert {m.verb for m in run.e.undecided_lifts(ROOT)} == {"revise", "edit_criteria", "signal"}
    assert "record_verdict" not in step["directive"], step
    as_the_person(TL.TOOLS["edit_criteria"], run.e, "root", [{**KA, "description": "A holds; case does not matter"}], agent="user")
    run.e.wait_idle()
    assert run.state() == State.OFFERED
    run.e.stop()


def test_past_the_bound_his_step_says_how_he_accepts_the_delivery(tmp_path):
    """No PASS is admitted in ESCALATED (§12.4): rewording is how he accepts it, and his step says so."""
    run = Run(tmp_path, KA, part=False)
    run.validated(report(ka=READS))
    run.machine(reissue(kept(KA)))
    run.swept()
    assert "reword it to say what does not matter" not in run.persons_step()["directive"], "…said once, of his record"
    run.lapse()
    step = run.persons_step()
    assert "record_verdict" not in {m.verb for m in run.e.undecided_lifts(ROOT)}
    assert "how you accept the delivery as it stands: reword it" in step["directive"], step
    run.e.stop()


def _judged_his_way(e) -> None:
    """The goal with a judge's file, that file then re-pinned under the same command by the person's signed edit."""
    pin = {"behaviour": "judge", "command": "sh {inputs}/j.sh", "expect": "1", "mutation": BREAKS}
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [{**KA, "check": [
        {**pin, "inputs": {"j.sh": "echo 1\n"}}]}]}, assignee="exec-1")
    as_the_person(TL.TOOLS["edit_criteria"], e, "root", [{**KA, "check": [{**pin, "inputs": {"j.sh": "echo 1 # his\n"}}]}],
                  agent="user")
    e.wait_idle()


def _by_a_file_he_wrote(e) -> None:
    """The go on a plan file written by hand, naming an executor: the ASSIGN is signed `system` all the same."""
    plan = {"name": "g", "root_criteria": [KA], "subtasks": [], "mappings": [], "deps": [], "accepted_risks": REGISTER, "scope": [],
            "whole_volume": "~20 lines", "whole_fits_one_session": True}
    out = as_the_person(TL.TOOLS["auto_decompose"], e, plan=A.render("Make A hold.", plan, {}), assignee="exec-1")
    e.wait_idle()
    assert e.graph.get_task(ROOT) is not None, out


@pytest.mark.parametrize("goal", [_judged_his_way, _by_a_file_he_wrote, None], ids=["his judge's file", "his plan file", "create_task"])
def test_the_goal_is_his_whoever_typed_its_checks(tmp_path, monkeypatch, goal):
    run = Run(tmp_path, KA, part=False, goal=goal)
    was = run.e.graph.get_task(ROOT).spec
    run.validated(report(ka=READS))
    run.machine(_swap(CHOSEN, (CHOSEN["command"], "echo 7"), (was.criteria[0].check[0].command, "echo no")))
    assert run.swept() == 0 and not run.ended(monkeypatch) and run.e.graph.get_task(ROOT).spec == was
    _his(run, READS[0])
    run.e.stop()


def test_words_of_his_plan_that_read_two_ways_are_his_at_once(tmp_path):
    run = Run(tmp_path, KA, plan_is_his=True)
    run.validated(report(ka="not_decidable"))
    run.machine(reissue(kept(KA)))
    assert run.swept() == 0
    held_for_the_person(run, "root.a", OPEN)
    run.e.stop()


def test_answers_refused_until_the_count_ends_them_show_him_his_criterion(tmp_path):
    """Asked for the seconds, the machine gives no move of the question: its turns run out, and he is asked his criterion,
    never PASS or FAIL."""
    run = Run(tmp_path, KA, part=False)
    run.cut("ka")
    run.machine({"move": "cancel", "justification": "no"})
    assert run.swept(FREE_ANSWERS) == FREE_ANSWERS
    assert as_the_person(run.e.his_to_make, ROOT)
    _his(run, "ka — undecidable")
    run.e.stop()


def test_a_check_of_the_systems_own_stays_the_machines(tmp_path, monkeypatch):
    """Whose the criterion is decides, never who typed its check. On the goal nothing of the machine's is installed and he is
    asked at once; on a part of the system's own cut it re-pins and adds, nobody is asked, and the work ends decided."""
    for n, (part, answer) in enumerate(((False, repin(KA, 3)), (True, repin(KA, 3)), (True, reissue(kept(KA, check(3)))))):
        (tmp_path / str(n)).mkdir()
        run = Run(tmp_path / str(n), KA, part=part)
        was = run.e.graph.get_task(run.node).spec
        run.validated(report(ka="undecidable"))
        run.machine(answer)
        assert run.swept() == int(part)
        if part:
            assert run.state() == State.OFFERED and not run.persons_step()["mine"] and run.ended(monkeypatch)
        else:
            assert run.e.graph.get_task(ROOT).spec == was
            _his(run, UNSEEN)
        run.e.stop()


def test_his_goal_re_presented_as_it_was_read_is_his_again_at_once(tmp_path, monkeypatch):
    """The same whole input buys no run, and no machine issues it again: it did, 24 times, on his one revision."""
    run = Run(tmp_path, READ, part=False)
    run.passed_in_an_edited_copy(monkeypatch)
    run.machine({"move": "reassign", "justification": "again", "extend_hours": 30})
    assert run.swept() == 0
    as_the_person(TL.TOOLS["revise"], run.e, "root", agent="user", deadline=(
        datetime.now() + timedelta(days=2)).isoformat(timespec="seconds"))
    run.e.wait_idle()
    assert run.state() == State.OFFERED
    assert run.passes(monkeypatch) == (0, 1, 0)
    _his(run, "ka — undecidable")
    assert "revise" not in [m.verb for m in run.e.undecided_lifts(ROOT)]
    run.e.stop()


@pytest.mark.parametrize("says", ["undecidable", "not_decidable"])
def test_beside_a_cut_check_his_first_move_names_its_time(tmp_path, says):
    """The validator's word may only repeat the cut, and the record does not tell: the question stays what his words mean, and
    the move names the seconds too, which the door takes from him."""
    run = Run(tmp_path, KA, part=False)
    run.cut("ka", says=says)
    run.machine(reissue(seconds(KA)))
    assert run.swept() == 0
    step, first = _his(run, "ka — undecidable", "did not finish within 60 s"), run.e.undecided_lifts(ROOT)[0]
    assert "bound_s" in first.say and first.say in step["directive"], step["directive"]
    given = {**KA, "check": [{**KA["check"][0], "bound_s": 600}]}
    out = as_the_person(TL.TOOLS[step["call"]["verb"]], run.e, step["call"]["task_id"], [given], agent=step["call"]["by"])
    run.e.wait_idle()
    (c,) = run.e.graph.get_task(ROOT).spec.criteria
    assert run.state() == State.OFFERED and (c.description, c.check[0].bound_s) == ("A holds", 600), out
    run.e.stop()


def test_where_no_check_ran_out_of_time_none_is_offered_more(tmp_path):
    run = Run(tmp_path, KA, part=False)
    run.validated(report(ka="undecidable"))
    run.machine(reissue(kept(KA)))
    assert run.swept() == 0 and run.e.left_to_him("root")
    assert "bound_s" not in run.e.undecided_lifts(ROOT)[0].say
    run.e.stop()
