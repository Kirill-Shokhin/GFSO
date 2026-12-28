"""An obligation's clauses are every one any reading of its words gave, as said, never replaced (§2.2: each is a demand of
its own; one lost is a criterion nobody will miss, FM-1.f). Two readings that give one falsifier name one test (§1.3 (i)),
so they are one clause showing both texts; one reading giving one falsifier to two clauses told nothing apart. What the
witness runs is that list where its falsifiers are told apart, judged once, after the last reading; else one split of it,
which owes every clause of the list a falsifier of its own — a clause left without one, and nothing closes.

The first reading's list alone was kept: a second reading's «без внешних зависимостей» was lost, a list with one «X, or Y»
was dropped whole, and a held finding closed over what was left.

CONTROLS (each run, each red): `_fold` without `joined_clauses` → the orderings; `clauses_of` where a reading is kept
(`_words_reading`) → «or»; a falsifier repeated within one reading joined too → its test; a split taken without every clause
of the list (`_clauses`) → the left-out test; `told` kept over a list that grew (`_fold`) → its test."""
from __future__ import annotations

import itertools
import json
import re

import pytest

from gfso.core.graph.review import clauses_of
from gfso.core.types import AgentId, TaskId
from gfso.critic import runner as R
from tests.support import make_engine, spec, words_asked, words_read

ASK = "Сделай маленькую утилиту на питоне без внешних зависимостей, одним файлом."
PYTHON = {"clause": "Утилита написана на Python", "admits": "Программа на другом языке."}
IN_PYTHON = {"clause": "на питоне", "admits": "программа на другом языке"}
DEPS = {"clause": "без внешних зависимостей", "admits": "Утилита импортирует requests."}
ONE = {"clause": "одним файлом", "admits": "Утилита лежит в трёх модулях."}
EITHER = {"clause": "пустой каталог не ошибка", "admits": "На пустом каталоге код 1, или трассировка."}
LISTED = "AS ITS READING NAMED THEM"


class Model:
    """The n-th reading of his words gives `readings[n]`'s clauses; the witness fails the results `refused` names; a split
    answers `split`; the deciding call answers `decide`, by default every line decided."""
    _model, stage_hint, on_tick, parallel_safe = "fake", "", None, False

    def __init__(self, *readings, refused=lambda said: True, split=(), decide=None):
        self.readings, self.n, self.calls, self.prompts = readings, itertools.count(), [], []
        self.refused, self.split, self.decide = refused, split, decide

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        self.prompts.append(prompt)
        if words_asked(prompt):
            cs = self.readings[next(self.n) % len(self.readings)]
            return json.dumps(words_read(prompt, [{"obligation": ASK, "admits": "x", "clauses": cs}]))
        if R.WITNESS_MARK in prompt:
            rows = re.findall(r"^(\d+)\. (.*)$", prompt.split(R.WITNESS_MARK, 1)[1], re.M)
            return json.dumps({"results": [{"n": n, "fails": ["P1"] if self.refused(said) else []} for n, said in rows]})
        if R.CLAUSES_MARK in prompt:
            return json.dumps({"items": [{"n": "1", "clauses": list(self.split)}]})
        listed = [x.split(".")[0] for x in prompt.partition(LISTED)[2].splitlines() if x[:1].isdigit()]
        return json.dumps(self.decide or {"decided": listed})

    def asked(self, mark) -> list:
        return [p for p in self.prompts if mark in p]


@pytest.fixture
def node():
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    e.assign_task(TaskId("root"), spec(ASK, "c1"), AgentId("user"))
    e.wait_idle()
    yield e, e.graph.get_task(TaskId("root"))
    e.stop()


def _texts(g) -> str:
    return " · ".join(c["clause"] for c in g["clauses"])


@pytest.mark.parametrize("order", list(itertools.permutations([[PYTHON], [IN_PYTHON, DEPS, ONE], [PYTHON]]))[:3]
                         + [([PYTHON], [DEPS], [ONE]), ([IN_PYTHON, DEPS], [PYTHON, ONE], [PYTHON])],
                         ids=["the fullest second", "the fullest last", "the fullest first", "one each", "a shared falsifier"])
def test_every_readings_clauses_are_on_the_record(node, monkeypatch, order):
    monkeypatch.setattr(R, "SUFFICIENCY_READINGS", 3)
    found = R._undecided_obligations(*node, Model(*order))
    (g,) = found.whole
    assert DEPS["clause"] in _texts(g) and ONE["clause"] in _texts(g) and len(g["clauses"]) == 3, g
    if any(IN_PYTHON in cs for cs in order):
        assert any({PYTHON["clause"], IN_PYTHON["clause"]} == set(c["clause"].split(" / ")) for c in g["clauses"]), g
    assert clauses_of(g) == g["clauses"], "told apart, they are what the witness runs"
    (kept,) = R._goal_record(*node, found, None, found.whole)["goal_obligations"]
    assert kept["clauses"] == g["clauses"]


def test_a_list_with_joined_results_is_kept_whole(node, monkeypatch):
    monkeypatch.setattr(R, "SUFFICIENCY_READINGS", 2)
    (g,) = R._undecided_obligations(*node, Model([PYTHON, EITHER], [DEPS])).whole
    assert [c["clause"] for c in g["clauses"]] == [PYTHON["clause"], EITHER["clause"], DEPS["clause"]]
    assert clauses_of(g) == [], "one of its falsifiers names two results: no witness runs it"


def test_a_falsifier_one_reading_gives_twice_tells_nothing_apart(node, monkeypatch):
    monkeypatch.setattr(R, "SUFFICIENCY_READINGS", 2)
    twice = [{**DEPS, "admits": "not done"}, {**ONE, "admits": "not done"}]
    python = [{**PYTHON, "admits": "not done"}]
    for order in ([PYTHON], twice), (twice, python), (python, twice):
        (g,) = R._undecided_obligations(*node, Model(*order)).whole
        assert DEPS["clause"] in _texts(g) and ONE["clause"] in _texts(g) and clauses_of(g) == [], g


HELD = {"obligation": ASK, "admits": "x", "carried": True}


def test_a_held_finding_closes_over_every_readings_clause(node, monkeypatch):
    monkeypatch.setattr(R, "SUFFICIENCY_READINGS", 2)
    (g,) = R._undecided_obligations(*node, Model([PYTHON], [DEPS])).whole
    held = ({**g, "carried": True},)
    only_python = Model(refused=lambda said: "другом языке" in said)
    left = R._still_undecided(*node, only_python, held)
    assert len(left) == 1 and not left.closed and DEPS["admits"] in left[0]["admits"], "closed over «на Python» alone"
    assert R._still_undecided(*node, Model(), held).closed
    assert not only_python.asked(R.CLAUSES_MARK), "a list told apart was split again"


LIST = {**HELD, "clauses": [DEPS, EITHER]}
SPLIT = [{"clause": "без внешних зависимостей", "admits": "импортирует requests", "of": "1"},
         {"clause": "пустой каталог даёт код 0", "admits": "код 1", "of": "2"}, {"clause": "без трассировки", "admits": "трассировка", "of": "2"}]


def test_a_split_of_the_list_owes_every_clause_a_falsifier(node):
    whole = Model(split=SPLIT)
    left = R._still_undecided(*node, whole, (LIST,))
    asked = whole.asked(R.CLAUSES_MARK)[0]
    assert f"(1) {DEPS['clause']}" in asked and f"(2) {EITHER['clause']}" in asked, "the split was not given the list"
    assert left.closed and left.closed[0]["clauses"] == LIST["clauses"], "the clauses as said were replaced by the split's"
    short = Model(split=SPLIT[1:])
    left = R._still_undecided(*node, short, (LIST,))
    assert len(left) == 1 and not left.closed and DEPS["clause"] in left[0]["unsplit"], "a clause with no falsifier closed"
    assert not short.asked(R.WITNESS_MARK)


def test_a_split_made_is_kept_beside_the_clauses(node):
    left = R._still_undecided(*node, Model(split=SPLIT, refused=lambda said: False), (LIST,))
    assert left[0]["clauses"] == LIST["clauses"] and [c["clause"] for c in left[0]["told"]] == [c["clause"] for c in SPLIT]
    again = Model()
    assert R._still_undecided(*node, again, tuple(left)).closed and not again.asked(R.CLAUSES_MARK)


def test_a_list_that_grew_is_split_again(node):
    held = {**LIST, "told": [{k: c[k] for k in ("clause", "admits")} for c in SPLIT]}
    found = [dict(held)]
    R._fold(found, [{"obligation": ASK, "admits": "x", "clauses": [ONE]}])
    assert ONE in found[0]["clauses"] and "told" not in found[0]
    R._fold(same := [dict(held)], [{"obligation": ASK, "admits": "x", "clauses": [DEPS]}])
    assert same[0]["told"] == held["told"]


@pytest.mark.parametrize("n", ["1", "без внешних зависимостей", "no third-party packages", "одним файлом", ""])
@pytest.mark.parametrize("demand", [DEPS, ONE], ids=["no dependencies", "one file"])
def test_a_real_demand_only_a_later_reading_split_off_stays_open(node, monkeypatch, demand, n):
    monkeypatch.setattr(R, "SUFFICIENCY_READINGS", 2)
    objected = {"decided": ["1", "2", "3"], "open": [{"n": n, "admits": demand["admits"]}]}
    left = R._undecided_obligations(*node, Model([PYTHON], [PYTHON, demand], decide=objected))
    assert [g["obligation"] for g in left] == [ASK] and not left.residue and demand["clause"] in _texts(left[0])
