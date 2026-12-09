"""A held go's refusal tells its reader to read `get_review('root')`; on a project whose root's creation is held for its
review no root exists yet, and the read answered «unknown task root» before it reached the held act — the one read the
refusal names told nothing of what it holds (AUTO on Haiku, 2026-12-09). It answers that act's review with its open
findings; a task that neither exists nor holds an act is still unknown.

CONTROL (run): answer «unknown task» for every absent node in `tools.get_review` again and the first test goes red."""
from __future__ import annotations

from gfso import tools as T, tools_llm as TL
from gfso.core.graph.review import undecided_key
from gfso.core.types import Mode, TaskId
from gfso.decompose import artifact as A
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from tests.test_the_mode_decides_who_holds_what import _engine

OPEN = {"obligation": "it counts empty lines", "admits": "a count that skips empty lines passes every check"}


def test_the_held_roots_review_is_read_by_the_read_its_refusal_names(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e = _engine(Mode.AUTO)
    text = A.render(GOAL, _plan(), {"by": "m", "gate_passed": True, "semantic_covered": False,
                                    "undecided_obligations": [OPEN]})
    TL._planning.mark_reviewed(text)
    out = TL.auto_decompose(e, plan=text)
    assert out.get("held") and "get_review(task_id=root)" in out["say"] and e.graph.get_task(TaskId("root")) is None, out
    got = T.get_review(e, "root")
    assert "error" not in got, got
    assert got["draft_review"]["open_findings"] == [undecided_key(OPEN)], got
    e.stop()


def test_a_task_neither_there_nor_held_is_unknown():
    e = _engine(Mode.AUTO)
    assert T.get_review(e, "root") == {"error": "unknown task root"}
    e.stop()
