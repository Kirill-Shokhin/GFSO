"""A plan one of whose review's readings gave no answer is held from the go until a round reads it whole, and its page said
«a note or the go is given». The read of the plan (`GET /api/plan`) now says, in one sentence for a person, what was not
read and that a note on the plan has it read again. The plan is written, read and noted by the product's own functions;
only the model is scripted.
CONTROLS (each run, each red): the sentence read off the record alone → the two whose go is not held; the project's own gate
not asked → the one with it off; `unread` not looked at → the scripted rounds; a plan the admission refuses not told apart
→ the sentence's own."""
import re
from pathlib import Path

import pytest

from gfso import tools_llm as TL
from gfso.critic import runner
from gfso.decompose import artifact as A, planning
from gfso.decompose.goal_cuts import NOT_READ, UNADMITTED
from tests.support import written
from tests.test_a_plan_s_answer_holds_its_text import _authored, home  # noqa: F401 — `home` is a fixture
from tests.test_a_reply_that_answers_two_ways_is_no_answer import D, R, U, Rounds, fenced
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from tests.test_what_the_person_must_hear_is_the_systems_to_show import _client

REVIEW = planning._review
#: what a call written for an agent looks like: a verb, an argument, code
CALL = re.compile(r"[`()_=]")


class Checker(Rounds):
    """`Rounds` over the plan of `_plan`: its own criteria and parts."""
    def said(self, kind, prompt, demand):
        if kind == "plan":
            return fenced({"conflicts": [], "criteria": [
                {"criterion": c["name"], "verdict": "insufficient" if demand else "sufficient", "why": "w"} for c in _plan()["root_criteria"]]})
        return super().said(kind, prompt, demand).replace('"kid"', '"core"')


@pytest.fixture
def page(home, monkeypatch, tmp_path):  # noqa: F811
    """(the engine, its plan's read, `reads(kind, *script)`: the next round's readings of `kind` answer so), the review real."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e, client = _client(monkeypatch, tmp_path)
    monkeypatch.setattr(planning, "_review", REVIEW)

    def reads(kind, *script):
        monkeypatch.setattr(planning, "llm_factory", lambda *a, **k: Checker(kind, script))

        def authored(at, request, root_id, **_):
            """The plan built, its goal read as its authoring reads it."""
            res = _authored(at, request, root_id)
            root = at.graph.get_task(res.root_id)
            runner.record_goal_reading(at, root, runner._undecided_obligations(at, root, Checker(kind, script)))
            return res
        monkeypatch.setattr(planning._decompose, "decompose_into", authored)
    return e, lambda: client.get("/api/plan").json(), reads


@pytest.mark.parametrize("script", [(R, R, U), (D, R, U)], ids=["nothing demanded", "a demand beside it"])
@pytest.mark.parametrize("kind, named", [("plan", "plan"), ("parts", "parts"), ("words", "goal")])
def test_what_was_not_read_is_said_until_a_note_has_it_read_again(page, kind, named, script):
    e, read, reads = page
    reads(kind, *script)
    path = written(TL.plan, e, GOAL)["path"]
    got = read()
    assert got["path"] == path and got["unread_told"] == (
        f"In its review, a reading of the {named} gave no answer that could be read; a note on the plan has it read again.")
    assert not got["refused_by_the_go"] and TL.NO_VERDICT in TL.holds_the_go(path), "the go is held on it, as the page says"
    reads(kind)
    after = written(TL.refine_plan, e, path, "read it again")["path"]
    assert after != path and (got := read())["path"] == after and got["unread_told"] == ""
    assert TL.NO_VERDICT not in TL.holds_the_go(after)


def test_a_note_over_an_answered_note_is_taken_while_something_is_not_read(page):
    """A round whose own review a reading gave no answer in is not the last: the move the sentence names is never refused."""
    e, read, reads = page
    reads("plan", R, R, U)
    path = written(TL.plan, e, GOAL)["path"]
    noted = written(TL.refine_plan, e, path, "read it again")
    assert "NOT ANSWERED" not in A.parse(noted["text"])["notes"][-1]["answer"] and read()["unread_told"]
    reads("plan")
    assert written(TL.refine_plan, e, noted["path"], "read it again")["path"] and read()["unread_told"] == ""


def test_a_plan_read_whole_says_nothing(page):
    e, read, reads = page
    reads("plan")
    path = written(TL.plan, e, GOAL)["path"]
    assert read()["unread_told"] == "" and not TL.holds_the_go(path)


@pytest.mark.parametrize("why", ["the gate is off in the project", "the file is edited by hand"])
def test_nothing_is_said_where_the_go_is_not_held_on_it(page, why):
    """The engine's rule decides, not the record: the file still says a reading gave no answer, and the go builds it."""
    e, read, reads = page
    reads("plan", R, R, U)
    path = written(TL.plan, e, GOAL)["path"]
    assert read()["unread_told"]
    if "gate" in why:
        e.graph.store_setting("l2_gate", "0")
    else:
        text = Path(path).read_text(encoding="utf-8")
        assert (edited := text.replace("counts match wc", "counts match wc exactly")) != text
        Path(path).write_text(edited, encoding="utf-8")
    assert A.parse(Path(path).read_text(encoding="utf-8"))["review"]["unread"] == ["plan"] and read()["unread_told"] == ""
    assert TL.auto_decompose(e, plan=path, assignee="user")["root_id"] == "root" and e.graph.get_task("root") is not None


def _read_of(e, read, **review) -> str:
    """The sentence of a plan file whose review says `review`."""
    TL._shown(e, TL._plan_written(A.render(GOAL, _plan(), {"by": "m", "gate_passed": True, **review})))
    return read()["unread_told"]


def test_the_sentence_is_for_a_person_whatever_was_not_read(page):
    """All of it in one sentence, a review none of whose readings answered too; of a plan the admission refuses no reading was
    asked for, and the refusal says so."""
    e, read, _ = page
    both = _read_of(e, read, semantic_covered=False, unread=["plan", "parts", "goal"])
    assert both == (f"In its review, {runner.unread_said(['plan', 'parts', 'goal'])}; a note on the plan has it read again.")
    never = _read_of(e, read)
    assert never == "Its review could not be had; a note on the plan has it read again."
    assert _read_of(e, read, semantic_covered=True) == _read_of(e, read, **{NOT_READ: UNADMITTED}) == ""
    assert not any(CALL.search(x) or x.count(".") != 1 for x in (both, never))
