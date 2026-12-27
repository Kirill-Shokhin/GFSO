"""An objection of the deciding call never releases an obligation, in whatever form it is worded (§2.2: a criterion is a
decidable predicate, and a demand no pin decides is an unwritten one, FM-1.f, §8.3). The call answers on the numbers of its
list, so a number is all that is read: an objection carrying one holds that line whatever `decided` says of it, and one
carrying none leaves the whole answer unread — asked once more, then ⊥, which closes nothing (§11.2). Read as naming
nothing, an objection in the person's own words left its obligation counted decided by the same answer.

Asked once more, the second answer is read, and the first is not forgotten: a line it did not call decided stays objected
to, by that objection. One with neither a line nor a counter-example («none») objects to nothing.

What one batch of the list could not be read for, the others do not answer: every held finding they were asked of stays
open, at authoring as on a stored review — closed by no witness, it left every list.

CONTROLS (each run, each red): the first answer forgotten (`_line_answer`) → the clean-second tests; a filler
kept for an objection → its test; an objection naming no line passed over (`_decide`) → the nameless cases; `_objected` reading a
leading number whatever follows it → «10 000 файлов»; a dotted number read under `decided` → its test; the held findings of
the other batches dropped (`_still_undecided`) → the two-batches tests; `_lost` not run on a goal's round → its test."""
from __future__ import annotations

import json

import pytest

from gfso.core.types import AgentId, TaskId
from gfso.critic import runner as R
from tests.support import make_engine, spec
from tests.test_the_go_only_adds_to_the_plan import _plan
from tests.test_what_is_read_at_contact_reaches_him import LEAF, Reader, _go

LISTED = "AS ITS READING NAMED THEM"

#: a demand of the person's that states a checkable bound, as a reading named it, and one objection to it said four ways
DEMANDS = {
    "без внешних зависимостей": ("It imports only the standard library.", "no third-party packages",
                                 "утилита тянет requests", "ничего не устанавливать через pip"),
    "одним файлом": ("The program is one file.", "a single module", "утилита лежит в трёх модулях", "всё в одном модуле"),
    "не дольше секунды на 10 000 файлов": ("It finishes within a second on 10,000 files.", "one second at most",
                                           "обход идёт полминуты", "успевает за секунду"),
}
#: how the objection says what it is about: his words, the recorded clause, a paraphrase, the other language, nothing usable
FORMS = {"his words": lambda d, x: d, "the clause": lambda d, x: x[0], "the other language": lambda d, x: x[1],
         "a paraphrase": lambda d, x: x[3], "the only clause": lambda d, x: "the only clause", "first": lambda d, x: "first",
         "a": lambda d, x: "a", "empty": lambda d, x: "", "his words, a number in them": lambda d, x: "10 000 файлов за секунду",
         "a number of no line": lambda d, x: "17"}


class Port:
    """A model answering the deciding call by `answer(prompt, nth)`; every other question gets no usable answer."""
    _model, stage_hint, on_tick, parallel_safe = "fake", "", None, False

    def __init__(self, answer):
        self.answer, self.calls, self.asked = answer, [], []

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        if LISTED not in prompt:
            return ""
        self.asked.append(prompt)
        said = self.answer(prompt, len(self.asked))
        return said if isinstance(said, str) else json.dumps(said)


@pytest.fixture
def node():
    """An engine with one node of one criterion."""
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    e.assign_task(TaskId("root"), spec("the goal", "c1"), AgentId("user"))
    e.wait_idle()
    yield e, e.graph.get_task(TaskId("root"))
    e.stop()


def _open(left) -> list:
    return [g["obligation"] for g in left]


def _numbers(prompt) -> list:
    """The numbers of the list the call was given."""
    listed = prompt.split(LISTED, 1)[1].split("\n\nEach numbered line", 1)[0].split("\n\nFor EACH", 1)[0]
    return [x.split(".", 1)[0].strip() for x in listed.splitlines() if x.split(".", 1)[0].strip().isdigit()]


def _objecting(n, admits, **more):
    """A model that calls every line decided and, in the same answer, objects under `n`."""
    return Port(lambda prompt, _: {"decided": _numbers(prompt), "open": [{"n": n, "admits": admits, **more}]})


@pytest.mark.parametrize("held", [False, True], ids=["fresh", "held"])
@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("demand", DEMANDS)
def test_a_real_demand_objected_to_in_any_form_stays_open(node, demand, form, held):
    said = DEMANDS[demand]
    llm = _objecting(FORMS[form](demand, said), said[2])
    left = R._still_undecided(*node, llm, ({"obligation": demand, "admits": said[2], "carried": held},))
    assert _open(left) == [demand] and not left.closed and not left.residue


@pytest.mark.parametrize("n", ["без внешних зависимостей", "", "first", "10 000 файлов за секунду", "1 секунда на файл",
                               "1.5 секунды", "1.5", "3.11", "1.1", "7", "1-7"])
def test_an_objection_naming_no_line_decides_nothing(node, n):
    llm = _objecting(n, "it imports requests")
    left = R._still_undecided(*node, llm, ({"obligation": "x is done", "admits": "a"},))
    assert _open(left) == ["x is done"] and left[0]["rechecked"] is False, "an answer that could not be read decided it"
    assert len(llm.asked) == 2, "asked once more, and once"


@pytest.mark.parametrize("n", ["1", 1, "[1]", " 1 ", "1.", "1:", "1)", 1.0, "1.1)", "1: the first", "1. без зависимостей", "1.2: x"])
def test_a_number_is_read_whole_or_where_a_mark_ends_it(node, n):
    llm = _objecting(n, "it imports requests")
    left = R._still_undecided(*node, llm, ({"obligation": "x is done", "admits": "a"},))
    assert _open(left) == ["x is done"] and left[0]["rechecked"] is True and "it imports requests" in left[0]["admits"]
    assert len(llm.asked) == 1


#: `n` of an objection that names no line a reader could tell: a word before the number, brackets of its own, his words
NAMELESS = ["строка 1", "(1)", "#1", "line 1", "1 — нет теста", "без внешних зависимостей", "no third-party packages", "", None]


@pytest.mark.parametrize("held", [False, True], ids=["fresh", "held"])
@pytest.mark.parametrize("n", NAMELESS)
def test_a_clean_second_answer_releases_nothing_the_first_left_undecided(node, n, held):
    llm = Port(lambda prompt, nth: {"decided": _numbers(prompt)} if nth > 1 else {"decided": ["1"], "open": [{"n": n, "admits": "it imports requests", "kind": R.FURTHER}]})
    gs = tuple({"obligation": o, "admits": "a", "carried": held} for o in ("x is done", "no dependencies"))
    left = R._still_undecided(*node, llm, gs)
    # …the one it did not call decided is what it objected to; the other, no witness here to close it, stands where held
    assert not left.closed and not left.residue
    left = sorted(left, key=lambda g: _open(gs).index(g["obligation"]))
    assert _open(left) == _open(gs)[0 if held else 1:] and len(llm.asked) == 2
    assert "it imports requests" in left[-1]["admits"] and left[-1]["raised"] == ["it imports requests"]


@pytest.mark.parametrize("filler", [{"n": "none"}, {"n": "none", "admits": ""}, {"n": "", "admits": " "}, {}, "none"])
def test_a_filler_objects_to_nothing(node, filler):
    llm = Port(lambda prompt, _: {"decided": ["1"], "open": [{"n": "2", "admits": "three files"}, filler]})
    left = R._still_undecided(*node, llm, ({"obligation": "x is done", "admits": "a"}, {"obligation": "one file", "admits": "b"}))
    assert _open(left) == ["one file"] and len(llm.asked) == 1 and left[0]["rechecked"] is True


def test_one_gap_said_twice_then_once_holds_its_line_alone(node):
    llm = Port(lambda prompt, nth: {"decided": ["1"], "open": [{"n": "2", "admits": "3 s"}, {"n": "within 1.5 s", "admits": "slow"}][:3 - nth]})
    left = R._still_undecided(*node, llm, ({"obligation": "x is done", "admits": "a"}, {"obligation": "within 1.5 s", "admits": "b"}))
    assert _open(left) == ["within 1.5 s"] and left[0]["rechecked"] is True


def test_a_line_the_unread_answer_named_stays_objected_to(node):
    """…beside an objection that named none, the second answer giving two and forgetting it."""
    gs = tuple({"obligation": o, "admits": "a"} for o in ("x is done", "one file", "no dependencies"))
    two = lambda *ns: {"decided": ["1", "2", "3"], "open": [{"n": n, "admits": f"at {n}"} for n in ns]}
    left = R._still_undecided(*node, Port(lambda prompt, nth: two("1", "his words") if nth == 1 else two("2", "3")), gs)
    assert _open(left) == _open(gs) and "at 1" in left[0]["admits"]


@pytest.mark.parametrize("shape", [LEAF, _plan()], ids=["leaf", "split"])
def test_a_go_objected_to_without_a_line_is_held_whatever_is_said_next(monkeypatch, shape):
    class Then(Reader):
        """…its first answer objects in his words; asked again, everything is decided."""
        def complete(self, prompt, context=None, **kw):
            if LISTED not in prompt:
                return super().complete(prompt, context, **kw)
            self.calls.append({"cost_usd": 0.0})
            first = sum(LISTED in p for p in self.asked) == 0
            self.asked.append(prompt)
            return json.dumps({"decided": _numbers(prompt) if not first else [],
                               "open": [{"n": "без внешних зависимостей", "admits": "it imports requests"}] * first})

        def __init__(self):
            super().__init__()
            self.asked = []
    e, out = _go(monkeypatch, shape, said="Без внешних зависимостей.", llm=Then())
    assert out["root_id"] is None and out["held_by_the_go"] and e.graph.get_task(TaskId("root")) is None, out
    e.stop()


def test_a_decimal_holds_no_other_obligation_under_its_name(node):
    """«1.5» — his «не дольше 1.5 секунды» — was read as line 1, and the one it was said of was released."""
    llm = Port(lambda prompt, nth: {"decided": ["1", "2"], "open": [{"n": "1.5" if nth == 1 else "2", "admits": "it takes 3 s"}]})
    left = R._still_undecided(*node, llm, ({"obligation": "x is done", "admits": "a"}, {"obligation": "within 1.5 s", "admits": "b"}))
    assert _open(left) == ["within 1.5 s"]


def test_an_answer_read_at_the_second_asking_is_the_answer(node):
    llm = Port(lambda prompt, nth: {"decided": ["1", "2"], "open": [{"n": "одним файлом" if nth == 1 else "2", "admits": "three files"}]})
    left = R._still_undecided(*node, llm, ({"obligation": "x is done", "admits": "a"}, {"obligation": "one file", "admits": "b"}))
    assert _open(left) == ["one file"] and "three files" in left[0]["admits"] and len(llm.asked) == 2


def test_what_is_decided_is_named_by_its_line_never_by_a_part_of_it(node):
    gs = ({"obligation": "x is done", "admits": "a"}, {"obligation": "one file", "admits": "b"})
    left = R._still_undecided(*node, Port(lambda *_: {"decided": ["1: wc -c counts it", "2.1"], "open": []}), gs)
    assert _open(left) == ["one file"]


def _held(n):
    return [{"obligation": f"it does thing {k}", "admits": f"thing {k} is not done", "carried": True} for k in range(1, n + 1)]


def _second_unread(prompt, _):
    """Every line decided — save of the batch whose first obligation is the last one, which gives no answer."""
    return "" if f"it does thing {R.DECIDE_BATCH + 1}" in prompt.split(LISTED, 1)[1] else {"decided": _numbers(prompt)}


def test_an_unread_batch_leaves_every_held_finding_of_the_others_open(node):
    gs = _held(R.DECIDE_BATCH + 1)
    left = R._still_undecided(*node, Port(_second_unread), tuple(gs))
    assert sorted(_open(left)) == sorted(g["obligation"] for g in gs) and not left.closed
    assert all(g["rechecked"] is False and g["carried"] for g in left)


def _read_already(e, task, gs):
    """The goal's reading on record as its authoring made it: every word read, `gs` held open."""
    mined = R._Reading(gs)
    mined.whole, mined.words = tuple(gs), {"read": [u["id"] for u in R._his(e, task)], "sentences": [], "unplaced": []}
    R.record_goal_reading(e, task, mined)


@pytest.mark.parametrize("stored", [False, True], ids=["authoring", "a stored review"])
def test_an_unread_batch_empties_no_list_of_the_goal(node, stored):
    e, task = node
    gs = _held(R.DECIDE_BATCH + 1)
    _read_already(e, task, gs)
    llm = Port(_second_unread)
    if stored:
        left = R._root_reading(e, task.id, llm)
        R.review_decomposition(e, task.id, llm=Port(_second_unread), read=lambda *_: left)
        rec = R._prior_review(e, task)
        assert not any(g.get("lost") for g in rec["undecided_obligations"]), "the round lost them, and the record's guard put them back"
        left = rec["undecided_obligations"]
    else:
        left = R._undecided_obligations(e, task, llm, stage=R.Stage.AUTHORING_OBLIGATIONS)
    assert sorted(_open(left)) == sorted(g["obligation"] for g in gs)


def test_a_finding_a_goals_round_lost_is_open_at_authoring_too(node, monkeypatch, caplog):
    e, task = node
    gs = _held(2)
    _read_already(e, task, gs)
    monkeypatch.setattr(R, "_still_undecided", lambda *a, **k: R._Reading())
    left = R._undecided_obligations(e, task, Port(lambda *_: ""), stage=R.Stage.AUTHORING_OBLIGATIONS)
    assert _open(left) == _open(gs) and all(g["lost"] for g in left) and "by no move" in caplog.text
