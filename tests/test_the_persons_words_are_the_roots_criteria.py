"""The person's words are the root's criteria: the go writes the criteria the plan carries and none of the system's. A
criterion read by the validator «including what the written criteria do not carry» was FM-1.f moved into the validator
(§8.3); the author, 2026-11-29: «у валидатора нет назначения искать полноту никогда … Если Критик ищет полноту то это
L2». Completeness is the Level-2 goal reading's: where the person sets the goal it reads his words — the request as he
asked it, his words at the go and on revisions —, an obligation of them that no criterion decides holds the go, and a
criterion in words whose `asked` quotes it decides it. The validator reads the criteria alone.

CONTROL (run): read `task.spec.description` in `goal_of` and the narrowed-goal and L2 cases go red; drop the `asked`
line from `criterion_blocks` and the in-words and L2 cases go red."""
from __future__ import annotations

import inspect
import json
import re

from gfso.engine.validation import project_mode
from gfso import tools as T, tools_llm as TL
from gfso.critic import runner as R
from gfso.core.types import TaskId
from gfso.decompose import artifact as A
from gfso.packets import validator_packet
from tests.test_a_solo_chat_writes_its_own_plan_and_the_person_gives_the_go import (ASKED, HOLDER, _filled, door,  # noqa: F401
                                                                                    no_model)
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from tests.engines import _chat, _engine, its_plan

SAID = "да, всё так — и пусть ещё считает пустые строки"
#: the request as the person asked it, wider than the plan's goal (ASKED)
WIDER = "Build ./wc2: it prints the number of lines it reads, and it counts the empty lines too."


def _gone(text=None, said=SAID, asked=None, holder=None):
    e = _chat()
    text = text or _filled(its_plan(e, asked or ASKED)["text"])
    if asked:       # …the plan's goal narrowed to ASKED: the file is the agent's
        text = text.replace(f'goal = "{asked}"', f'goal = "{ASKED}"')
    # …his request in his own words at his go: his agent's call on it is no word of his (`Engine.hear`)
    out = TL.auto_decompose(e, plan=text, user_said=f"{asked}\n{said}" if asked else said,
                            **({"assignee": holder} if holder else {}))
    return e, e.graph.get_task(TaskId(out["root_id"]))


def _names(task):
    return [c.name for c in task.spec.criteria]


def test_the_go_writes_the_plans_criteria_alone(no_model):
    _, root = _gone()
    assert _names(root) == ["counts"], _names(root)
    e, root = _gone(text=A.render(GOAL, _plan(), {}))
    assert _names(root) == [c["name"] for c in _plan()["root_criteria"]], _names(root)
    assert {m.criterion_name for m in root.criterion_mappings} <= set(_names(root))


def test_the_plans_answer_adds_nothing(no_model):
    e = _chat()
    out = TL.plan(e, plan=_filled(its_plan(e, ASKED)["text"]))
    assert "added_at_the_go" not in out, out
    assert all(set(c) == {"name", "description", "check"} for c in TL.written_plan(e.project_name, e)["root_criteria"])


def test_no_switch_turns_a_words_criterion(no_model):
    e = _chat()
    assert "intent_check" not in inspect.signature(TL.set_mode).parameters
    assert "intent_check" not in (project_mode(e.graph) or {}) and "intent_check" not in T.TOOLS["get_graph"](e)["heard"]


def test_a_root_made_by_hand_carries_its_own_criteria(no_model):
    e = _chat()
    TL.TOOLS["create_task"](e, "root", {"description": ASKED, "criteria": [
        {"name": "counts", "description": "prints the line count",
         "check": [{"behaviour": "two lines", "command": "seq 2 | ./wc2", "expect": "2", "exact": True}]}]})
    root = e.graph.get_task(TaskId("root"))
    assert _names(root) == ["counts"] and ASKED in R.goal_of(e, root)


def test_the_validators_packet_carries_no_persons_words(no_model):
    e, root = _gone(asked=WIDER)
    packet = validator_packet(e, root, "delivered", None)
    assert 'name = "counts"' not in packet and "counts" in packet, "the criteria, not the agreed plan's text"
    assert SAID not in packet and WIDER not in packet and "recorded words" not in packet, packet


def test_the_roots_reading_reads_the_request_and_his_words_not_the_narrowed_goal(no_model):
    e, root = _gone(asked=WIDER, holder=HOLDER)              # …his seam: the root his agent holds (step 7)
    assert root.spec.description.strip() == ASKED
    goal = R.goal_of(e, root)
    assert WIDER in goal and SAID in goal, goal
    assert "format = " not in goal, "the plan is the agent's text, never the goal"
    # …and his words at a second go, and on a revision of the criteria (§12.10), through his door
    with door():
        TL.TOOLS["auto_decompose"](e, plan=_filled(TL.YOURS.format(goal=json.dumps(ASKED))),
                                   user_said="да, ещё раз, и слова тоже")
        crits = [{"name": c.name, "description": c.description, "check": [p.to_dict() for p in c.check]}
                 for c in root.spec.criteria]
        TL.TOOLS["edit_criteria"](e, "root", [{**crits[0], "description": "prints the count of lines"}],
                                  user_said="считать надо строки, не символы")
    goal = R.goal_of(e, e.graph.get_task(root.id))
    assert "и слова тоже" in goal and "считать надо строки, не символы" in goal, goal


def test_a_parts_reading_reads_its_issuers_words(no_model):
    e, _ = _gone(text=A.render(GOAL, _plan(), {}))
    part = e.graph.get_task(TaskId("root.core"))
    assert e.persons_words(part) is None and R.goal_of(e, part) == part.spec.description


def test_a_criterion_in_words_is_shown_to_the_decider_with_its_asked(no_model):
    e, root = _gone()
    seen = []

    class _Decider:
        calls = []

        def complete(self, prompt, context=None, **kw):
            seen.append(prompt)
            return json.dumps({"decided": [], "open": []})

    task = type("T", (), {"id": root.id, "spec": type(root.spec)(
        root.spec.description, (type(root.spec.criteria[0])(
            "empty_lines", "counts the empty lines", asked="it counts the empty lines",
            check=(type(root.spec.criteria[0].check[0])(behaviour="read against the request",
                                                         procedure="read the delivery: it counts empty lines"),)),),
        (), scope=()), "criterion_mappings": ()})()
    R._decide(e, task, _Decider(), ({"obligation": "it counts the empty lines", "admits": "x"},))
    assert "asked: «it counts the empty lines»" in seen[0] and "IN WORDS" in seen[0], seen[0]


class _Reader:
    """A goal reading that names one obligation per clause of the GOAL it is shown, and decides an obligation where a
    criterion's `asked` quotes it, as the deciding rule says (`PINS_DECIDE`)."""
    calls: list = []

    def complete(self, prompt, context=None, **kw):
        if "THE GOAL'S OBLIGATIONS, AS ITS READING NAMED THEM" in prompt:
            listed = re.findall(r"^(\d+)\. (.*)$", prompt.split("THE GOAL'S OBLIGATIONS, AS ITS READING NAMED THEM")[1],
                                re.M)
            asked = re.findall(r"asked: «(.*?)»", prompt)
            return json.dumps({"decided": [n for n, o in listed if any(o in a for a in asked)],
                               "open": [{"n": n, "admits": "no criterion asks it"} for n, o in listed
                                        if not any(o in a for a in asked)]})
        if "Name every obligation of the GOAL" in prompt:
            goal = prompt.split("# GOAL\n")[1].split("\n\n# DECLARED SCOPE")[0]
            return json.dumps({"gaps": [{"obligation": o, "why": "stated", "admits": f"a result without: {o}"}
                                        for o in ("it prints the number of lines it reads", "it counts the empty lines")
                                        if o in goal]})
        return json.dumps({"verdict": "atomic", "why": "one unit"})


def test_an_obligation_of_the_request_no_criterion_asks_holds_the_go(no_model, monkeypatch):
    e = _chat()
    one = 'description = "prints the line count"'
    spec = A.parse(_filled(its_plan(e, WIDER)["text"]).replace(
        one, f'{one}\nasked = "it prints the number of lines it reads"', 1))["spec"]
    # …a plan given as a closed spec: admitted by its go, no Level-2 review run over it (`_admitted_by_its_go`);
    # its goal narrowed to ASKED, his request heard as he asked it at his go
    root = e.graph.get_task(TaskId(TL.auto_decompose(e, ASKED, spec=spec, user_said=f"{WIDER}\n{SAID}")["root_id"]))
    assert root.spec.criteria[0].asked == "it prints the number of lines it reads"
    assert "empty lines" not in root.spec.description
    R.review_decomposition(e, root.id, llm=_Reader())
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    review = T.get_review(e, "root")
    assert review["open_findings"] == ["undecided: it counts the empty lines"], review
    assert review["execution_admitted"] is False, review
