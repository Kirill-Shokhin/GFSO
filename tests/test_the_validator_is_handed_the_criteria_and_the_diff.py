"""The validator is the one model call of a validation, over the written criteria (§2.3, §10.2): its packet holds the
criteria, the goal's text, the DELIVER claim and the diff, and its prompt asks each written criterion decided on the
delivery and nothing else — no goal question, no `outside` duty (FM-1.f is read at contact and at L2, §8.3, never in V).

Measured (replay r3, sonnet): handed the goal, the delivery and its diff, a reader found and probed the defect 2/2;
without the diff the validator named it 2/4. So the diff stays in the validator's packet, and the copy it works in holds
the delivered commit alone: its prompt says to read the diff there, never by git against a base.

CONTROL: drop `changes` from `validator_packet`'s text and the diff test goes red; put a goal question back into
validator.md and the prompt test goes red."""
from __future__ import annotations

import gfso.packets as P
import gfso.validate as VAL
from gfso.core.types import TaskId
from tests.test_a_small_task_takes_the_canons_acts import ASKED, HOLDER, WORDS, _filled, _in_its_chat, _set_up, chat, pytestmark

__all__ = ["chat", "pytestmark"]


def test_the_validators_prompt_asks_the_written_criteria_alone():
    prompt = VAL._prompt("validator.md")
    for asked in ("You decide each written criterion", "read the diff in the packet, never by git against a base",
                  "`not_decidable`", "not whether the criteria are complete, not what lies outside them"):
        assert asked in prompt, asked
    for gone in ("Does the delivery answer the goal?", "`outside`", "scratch copy", "<!--"):
        assert gone not in prompt, gone


def _the_go(e, call, repo):
    _set_up(call, repo)
    _in_its_chat(e)
    call("auto_decompose", plan=call("plan", plan=_filled(call("plan", ASKED, who=HOLDER)["text"]))["path"],
         user_said=WORDS, assignee=HOLDER, who="user")


def test_the_validators_packet_holds_the_criteria_the_claim_and_the_diff(chat):
    e, repo, call, _ = chat
    _the_go(e, call, repo)
    task = e.graph.get_task(TaskId("root"))
    changed = P.change_text("c" * 40, "b" * 40, ("f.txt | 1 +", "+v1"))
    text = P.validator_packet(e, task, "f.txt written", str(repo), changes={"root": changed})
    for held in (task.spec.description, "f.txt written", "f.txt | 1 +", "+v1",
                 *(c.description for c in task.spec.criteria)):
        assert held in text, held
    assert "+v1" not in P.validator_packet(e, task, "f.txt written", str(repo)), "a diff shown with none read"
    scope = P.scope_validator_packet(e, [(task, "f.txt written", task.spec.criteria)], str(repo), None,
                                     frozenset({"root"}), changes={"root": changed})
    assert "+v1" in scope, scope
