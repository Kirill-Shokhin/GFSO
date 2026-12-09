"""The root the person issues to his agent, its own name its holder, is his to sign (§10.1: its issuer is him). The line saying so stood on the
feed alone, while the DELIVER's `awaiting_verdict`, `next_steps` and `get_verdict` all told the client "you sign" — it
signed the root itself and was stopped as self-approval (fresh client s22). Every text the client reads says: show the
person the validator's verdict on each criterion, with what it observed, ask, sign what they decide — no quote of theirs
asked (their word, 2026-12-04)."""
from __future__ import annotations

from gfso import tools_llm as TL
from gfso.core.types import Mode, TaskId
from tests.test_a_solo_chat_writes_its_own_plan_and_the_person_gives_the_go import (ASKED, HOLDER, _filled, _gone,
                                                                                    door, no_model)  # noqa: F401
from tests.test_the_mode_decides_who_holds_what import _engine

NOTE = "printed 2 for two lines"


def _delivered():
    """The root delivered by its holder at the door, no validator registered, no check run yet."""
    e = _engine(Mode.SOLO)
    _gone(e, _filled(TL.plan(e, ASKED)["text"]), HOLDER)
    with door(HOLDER):
        if e.graph.get_state(TaskId("root")).name == "OFFERED":
            TL.TOOLS["signal"](e, "root", "ACCEPT", HOLDER)
            e.wait_idle()
        delivered = TL.TOOLS["signal"](e, "root", "DELIVER", HOLDER, result="wc2", self_validation="PASS")
    e.wait_idle()
    return e, delivered


def _validating():
    e, delivered = _delivered()
    # …every criterion of the root spoken
    e.record_exec_verdict(TaskId("root"), "PASS", [], "val", per_criterion=[
        {"criterion": c.name, "verdict": "pass", "evidence": NOTE,
         "probe": [{"behaviour": p.behaviour, "command": p.command, "expect": p.expect} for p in c.check]}
        for c in e.graph.get_task(TaskId("root")).spec.criteria])
    return e, delivered


def _asks_the_person(said: str) -> None:
    assert "the person's" in said and "user_said" not in said and "YOU sign" not in said, said


def test_next_steps_asks_the_person_with_what_the_validator_saw(no_model):
    e, _ = _validating()
    with door(HOLDER):
        said = str(TL.TOOLS["next_steps"](e))
    _asks_the_person(said)
    assert NOTE in said, said


def test_get_verdict_says_it_too(no_model):
    e, _ = _validating()
    with door(HOLDER):
        out = TL.TOOLS["get_verdict"](e, "root")
    _asks_the_person(out.get("say", ""))
    # …the lines in the read's own fields, its `say` the ask pointing at them: repeated whole in `say`, a reading counted
    # twice and outside the read's bound (critic over 4708aa9)
    assert "`per_criterion`" in out["say"] and all(NOTE in p["evidence"] for p in out["per_criterion"])


def test_the_check_run_is_the_agents_and_the_verdict_the_persons(no_model):
    """Solo, in chat, no validator registered: after the DELIVER the move owed is the check's run, the agent's own — its
    step is `validate_result` with no person's mark and the DELIVER answers that the turn is the agent's; once the verdict
    is on the record, signing it is the person's (critic over a3bda3a1: the run was labelled «the person's»)."""
    e, delivered = _delivered()
    with door(HOLDER):
        step = next(s for s in TL.TOOLS["next_steps"](e)["steps"] if s["task_id"] == "root")
    assert step["call"]["verb"] == "validate_result" and "by" not in step["call"], step["call"]
    assert delivered.get("turn") == HOLDER, delivered
    e, _ = _validating()
    with door(HOLDER):
        step = next(s for s in TL.TOOLS["next_steps"](e)["steps"] if s["task_id"] == "root")
    assert step["call"]["signal"] in ("PASS", "FAIL", "PASS|FAIL") and step["call"]["by"] == "user", step["call"]


def test_an_auto_root_is_not_the_persons_to_sign_here():
    e = _engine(Mode.AUTO)
    assert e.persons_verdict(TaskId("root")) == ""
