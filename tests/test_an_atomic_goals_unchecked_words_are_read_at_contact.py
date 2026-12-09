"""At an atomic root no validation uses the edge from the written criteria to the goal: a requirement of the goal's words
that no criterion writes is no failure mode of that validation but a faithfulness failure of the goal's setting, read
only at contact (§8.3). The authoring already says it so (`decompose._close_the_goals_obligations`: a leaf has no split
to secure); the go on a plan file filed the same obligation as open, its machine could not answer it, and the go waited
on the person — «маленькую утилиту» read as «the program stays small and simple», no check deciding it (AUTO on Haiku,
2026-12-09). A goal with a split keeps holding its go on such an obligation: there it is the split's to secure.

CONTROL (run): file the leaf's obligations under `owed` again in `tools_llm._the_files_review` and the first test goes
red on the held go; file every root's so and the second goes red on a split's go admitted. The validator reads the criteria alone (the author, 2026-11-29): the residue
stays out of its packet."""
from __future__ import annotations

from gfso import tools as T, tools_llm as TL
from gfso.core.graph.review import undecided_key
from gfso.core.types import Mode, TaskId
from gfso.decompose import artifact as A
from gfso.packets import validator_packet
from tests.test_the_go_only_adds_to_the_plan import _plan
from tests.test_the_mode_decides_who_holds_what import _engine

GOAL = "Сделай маленькую утилиту ./wc2: она считает строки, слова и байты.\n"
SMALL = {"obligation": "the program stays small and simple", "admits": "a 5000-line wc2 passes every check"}


def _atomic() -> dict:
    return {**_plan(), "subtasks": [], "mappings": [], "deps": []}


def _go(monkeypatch, spec: dict):
    """The go on a plan file whose review left `SMALL` open, under AUTO."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e = _engine(Mode.AUTO)
    text = A.render(GOAL, spec, {"by": "m", "gate_passed": True, "semantic_covered": False,
                                 "undecided_obligations": [SMALL]})
    TL._planning.mark_reviewed(text)
    return e, TL.auto_decompose(e, plan=text)


def test_the_go_lands_an_atomic_root_its_obligation_read_at_contact(monkeypatch):
    e, out = _go(monkeypatch, _atomic())
    assert not out.get("held") and e.graph.get_task(TaskId("root")) is not None, out.get("error")
    rec = e.get_critique(TaskId("root"))
    assert rec["residue"] == [SMALL] and not rec["undecided_obligations"], rec
    assert undecided_key(SMALL) not in (T.get_review(e, "root").get("open_findings") or ())
    e.stop()


def test_the_obligation_stays_on_the_record_and_out_of_the_validators_packet(monkeypatch):
    e, out = _go(monkeypatch, _atomic())
    review = T.get_review(e, "root")
    assert review.get("review"), review
    assert review["review"]["residue"] == [SMALL], review
    assert SMALL["obligation"] in review["review"]["semantic_findings"] and "read at contact" in review["review"][
        "semantic_findings"], review
    packet = validator_packet(e, e.graph.get_task(TaskId("root")), "delivered", None)
    assert SMALL["obligation"] not in packet and SMALL["admits"] not in packet and "residue" not in packet, packet
    e.stop()


def test_a_split_goal_still_holds_its_go_on_it(monkeypatch):
    e, out = _go(monkeypatch, _plan())
    assert out.get("held") and e.graph.get_task(TaskId("root")) is None, out
    assert undecided_key(SMALL) in out["open_findings"], out
    e.stop()
