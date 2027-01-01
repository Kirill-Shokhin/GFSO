"""The plan tests share one stand-in for the planning's model (`home`, of `test_a_plan_s_answer_holds_its_text`). A round that
leaves a part of a refused split asks of each sentence the part said whether the person's words state it
(`_Agreement.heard_again`): the stand-in answers that question as a reader would, so the round ends with its file written.
With no answer to give, the round died on the stand-in and every test refining a refused split through it was red.

CONTROL (each run, each red): `home`'s model put back to a bare ledger → both; every sentence answered «not stated» → his own
sentence's; every one «stated», or none answered → both."""
from pathlib import Path

from gfso import tools_llm as TL
from gfso.decompose import artifact as A
from gfso.decompose.cuts import CUT, KEPT, STATED
from tests.support import make_engine, written
from tests.test_a_plan_s_answer_holds_its_text import home  # noqa: F401 — the fixture
from tests.test_a_plan_the_go_refuses_says_so import _by_build
from tests.test_the_go_only_adds_to_the_plan import GOAL

HIS = "a missing file exits 1"


def _refined(said: str) -> dict:
    """The review in the file a note's round leaves over a split the go refuses, its part `core` described by `said`."""
    spec = _by_build()
    spec["subtasks"][0]["description"] = said
    out = written(TL.refine_plan, make_engine(), A.render(GOAL, spec, {"by": "m", "gate_passed": True}), "the go's points")
    return A.parse(Path(out["path"]).read_text(encoding="utf-8"))["review"]


def _of(review: dict, key: str) -> list:
    return [(x["part"], x["sentence"]) for x in review.get(key) or ()]


def test_a_refused_split_refined_through_it_ends_with_its_file_and_the_planners_sentences_cut(home):
    review = _refined("the counter")
    assert _of(review, CUT) == [("core", "the counter"), ("io", "opens files and stdin")] and not _of(review, KEPT)


def test_a_gone_sentence_of_his_own_words_is_read_as_his(home):
    review = _refined(HIS)
    assert _of(review, KEPT) == [("core", HIS)] and _of(review, CUT) == [("io", "opens files and stdin")]
    assert [x["why"] for x in review[KEPT]] == [STATED]
