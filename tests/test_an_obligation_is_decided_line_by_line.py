"""The deciding call is asked a numbered list: each clause a reading gave of an obligation, and under them one line more,
what else its words ask of the result (§2.2: each a decidable predicate of its own). An obligation is decided when every line
of it is; an objection holds its line and is never interpreted. So a clause every reading missed can still be named, and one
that stands is not split again by the call that decides it.

What a line held an obligation on beyond its clauses is remembered (`raised`): shown under that line next round, to be
decided by name, and its counter-example run by the witness with the clauses' falsifiers. Forgotten, a finding held on «без
внешних зависимостей» closed as soon as one call said decided and the witness refused «not in Python». A line the answer
leaves out is asked once more, alone: held unasked, it gave no counter-example any pin could refuse (§12.16 (ii)).

CONTROLS (each run, each red): an obligation decided by any line (`_decide`: `all` → `any`) → the every-line test; `raised`
not kept → the witness's and the next round's; `raised` left out of `clauses_of` → the witness's; no second asking → the
left-out line's; a further instance taken where one line says so → its test; the batches cut by obligations alone → its test."""
from __future__ import annotations

import json
import re

import pytest

from gfso.core.graph.review import clauses_of
from gfso.critic import runner as R
from tests.test_the_go_only_adds_to_the_plan import _plan
from tests.test_what_is_read_at_contact_reaches_him import LEAF, ROOT, Reader as Said, _go
from tests.test_an_objection_releases_nothing import DEMANDS, FORMS, LISTED, _numbers, _open, node  # noqa: F401

SMALL = "Сделай маленькую утилиту на питоне без внешних зависимостей"
PYTHON = {"clause": "Утилита написана на Python.", "admits": "Программа на другом языке."}
DEPS = "утилита импортирует requests"
COUNTS = {"obligation": "it counts the lines and the words", "admits": "it counts nothing", "clauses": [
    {"clause": "it counts the lines", "admits": "no count of lines"}, {"clause": "it counts the words", "admits": "no count of words"}]}
WHOLE = {"obligation": "one file", "admits": "three files"}


class Port:
    """The deciding call answered by `decide(prompt, nth)`; the witness fails every result `refused` says; a split gives every
    clause it is handed its own falsifier, the obligation's own words among them."""
    _model, stage_hint, on_tick, parallel_safe = "fake", "", None, False

    def __init__(self, decide=None, refused=lambda said: True):
        self.decide, self.refused, self.calls, self.prompts = decide or (lambda p, _: {"decided": _numbers(p)}), refused, [], []

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        self.prompts.append(prompt)
        if R.WITNESS_MARK in prompt:
            rows = re.findall(r"^(\d+)\. (.*)$", prompt.split(R.WITNESS_MARK, 1)[1], re.M)
            return json.dumps({"results": [{"n": n, "fails": ["P1"] if self.refused(said) else []} for n, said in rows]})
        if R.CLAUSES_MARK in prompt:
            given = re.findall(r"\((\d+)\) ([^()]*)", prompt.split(R.CLAUSES_MARK, 1)[1].splitlines()[1])
            return json.dumps({"items": [{"n": "1", "clauses": [{"clause": said, "admits": f"breaks: {said.replace(', or', ' and')}", "of": k}
                                                                for k, said in given] or [{"clause": "whole", "admits": "breaks it"}]}]})
        return json.dumps(self.decide(prompt, len(self.asked(LISTED))))

    def asked(self, mark) -> list:
        return [p for p in self.prompts if mark in p]


def _list(prompt) -> list:
    return [x for x in prompt.split(LISTED, 1)[1].split("\n\nEach numbered line", 1)[0].splitlines() if x.strip()]


def _objecting(*n_admits, **more):
    return lambda p, _: {"decided": _numbers(p), "open": [{"n": n, "admits": a, **more} for n, a in n_admits]}


def _small(**more):
    return {"obligation": SMALL, "admits": "x", "clauses": [PYTHON], **more}


def test_the_call_is_asked_every_clause_and_what_else_the_words_ask(node):
    llm = Port()
    assert not R._still_undecided(*node, llm, (COUNTS, WHOLE, _small()))
    (prompt,) = llm.asked(LISTED)
    assert _list(prompt) == ["## it counts the lines and the words", "1. it counts the lines", "2. it counts the words",
                             f"3. {R.REST}", "4. one file", f"## {SMALL}", "5. Утилита написана на Python.", f"6. {R.REST}"]


@pytest.mark.parametrize("n, said", [("1", "it counts the lines: x"), ("2", "it counts the words: x"), ("3", "Still admitted now: x"),
                                     ("2-3", "it counts the words: x"), ("1.1)", "it counts the lines: x")])
def test_an_obligation_is_decided_when_every_line_of_it_is(node, n, said):
    left = R._still_undecided(*node, Port(_objecting((n, "x"))), (COUNTS, WHOLE))
    assert _open(left) == [COUNTS["obligation"]] and said in left[0]["admits"], left


@pytest.mark.parametrize("held", [False, True], ids=["fresh", "held"])
@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("demand", DEMANDS)
def test_a_real_demand_with_its_clause_on_record_stays_open(node, demand, form, held):
    said = DEMANDS[demand]
    g = {"obligation": demand, "admits": said[2], "clauses": [{"clause": said[0], "admits": said[2]}], "carried": held}
    left = R._still_undecided(*node, Port(_objecting((FORMS[form](demand, said), said[2]))), (g, WHOLE))
    assert demand in _open(left) and not left.closed and not left.residue


@pytest.mark.parametrize("n", ["1", "1.1", "2", "без внешних зависимостей", "no third-party packages", ""])
@pytest.mark.parametrize("shape", [LEAF, _plan()], ids=["leaf", "split"])
def test_a_real_demand_of_the_go_with_its_clause_on_record_refuses_it(monkeypatch, shape, n):
    llm = Said(kind=None, n=n)
    llm.gaps = [{"obligation": "без внешних зависимостей", "admits": DEPS, "clauses": [{"clause": "only the standard library", "admits": DEPS}]}]
    e, out = _go(monkeypatch, shape, said="Без внешних зависимостей.", llm=llm)
    assert out["root_id"] is None and "без внешних зависимостей" in out["held_by_the_go"][0] and e.graph.get_task(ROOT) is None, out
    e.stop()


def test_what_a_finding_was_held_on_is_decided_by_name(node):
    (held,) = R._still_undecided(*node, Port(_objecting(("2", DEPS))), (_small(),))
    assert held["raised"] == [DEPS] and "told" not in held
    only_python = Port(refused=lambda said: "другом языке" in said)
    left = R._still_undecided(*node, only_python, (held,))
    shown = _list(only_python.asked(LISTED)[0])
    assert shown[-2].endswith(R.REST) and DEPS in shown[-1], "the next round was not told what it was held on"
    assert len(left) == 1 and not left.closed and DEPS in left[0]["admits"], "closed over «на Python» alone"
    closed = R._still_undecided(*node, Port(), tuple(left)).closed
    assert closed and {DEPS, PYTHON["admits"]} == {w["admits"] for w in closed[0]["witness"]}


def test_every_thing_it_was_held_on_stays_owed(node):
    held = R._still_undecided(*node, Port(_objecting(("2", DEPS))), (_small(),))
    held = R._still_undecided(*node, Port(_objecting(("2", "она лежит в трёх файлах"))), tuple(held))
    assert held[0]["raised"] == [DEPS, "она лежит в трёх файлах"]
    left = R._still_undecided(*node, Port(refused=lambda said: said != DEPS), tuple(held))
    assert len(left) == 1 and not left.closed


@pytest.mark.parametrize("refused, closes", [(lambda s: True, True), (lambda s: "three files" in s, False), (lambda s: "whole" in s, False)],
                         ids=["every one", "its own words alone", "what was raised alone"])
def test_an_obligation_with_no_clause_owes_its_words_and_what_it_was_held_on(node, refused, closes):
    raised = "it needs a config beside it"
    held = R._still_undecided(*node, Port(_objecting(("1", raised))), (WHOLE,))
    assert held[0]["raised"] == [raised] and clauses_of(held[0]) == [], "the first reading alone is no split of it"
    split = Port(refused=lambda said: refused(said.replace("one file", "three files").replace(raised, "whole")))
    left = R._still_undecided(*node, split, tuple(held))
    assert bool(left.closed) == closes and bool(left) != closes


def test_a_joined_counter_example_is_split_before_the_witness(node):
    held = R._still_undecided(*node, Port(_objecting(("2", "it imports requests, or it lies in three files"))), (_small(),))
    llm = Port()
    assert R._still_undecided(*node, llm, tuple(held)).closed and len(llm.asked(R.CLAUSES_MARK)) == 1


def test_a_claim_hears_what_the_same_round_raised(node):
    g = _small(carried=True)
    claims = {R.finding_key(g): {"by": ["c1"]}}
    llm = Port(_objecting(("2", DEPS)), refused=lambda said: said != DEPS)
    left = R._still_undecided(*node, llm, (g,), claims=claims)
    assert len(left) == 1 and not left.closed, "a claim closed over the objection of its own round"
    assert R._still_undecided(*node, Port(_objecting(("2", DEPS))), (g,), claims=claims).closed


def test_a_line_left_out_is_asked_once_more_alone(node):
    said = lambda p, nth: {"decided": ["1", "2", "4"]} if nth == 1 else {"decided": ["3"]}
    llm = Port(said)
    assert not R._still_undecided(*node, llm, (COUNTS, WHOLE))
    assert _list(llm.asked(LISTED)[1]) == ["## it counts the lines and the words", f"3. {R.REST}"] and len(llm.asked(LISTED)) == 2
    objected = R._still_undecided(*node, Port(lambda p, nth: said(p, nth) if nth == 1 else
                                              {"decided": [], "open": [{"n": "3", "admits": "it skips blank ones"}]}), (COUNTS, WHOLE))
    assert _open(objected) == [COUNTS["obligation"]] and objected[0]["raised"] == ["it skips blank ones"]


@pytest.mark.parametrize("again", [{"decided": []}, {"decided": [], "open": [{"n": "his words", "admits": "x"}]}])
def test_a_line_left_out_twice_holds_and_says_so(node, again):
    llm = Port(lambda p, nth: {"decided": ["1", "2", "4"]} if nth == 1 else again)
    left = R._still_undecided(*node, llm, (COUNTS, WHOLE))
    assert _open(left) == [COUNTS["obligation"]] and "no answer" in left[0]["admits"] and R.REST in left[0]["admits"]
    assert left[0]["rechecked"] is True, "one line left out is no silence over the list"


def test_a_further_instance_is_one_only_where_every_open_line_is(node):
    also = lambda kind: Port(lambda p, _: {"decided": ["1"], "open": [{"n": "2", "admits": "a", "kind": R.FURTHER},
                                                                      {"n": "3", "admits": "b", **kind}]})
    assert _open(R._still_undecided(*node, also({}), (COUNTS,))) == [COUNTS["obligation"]]
    left = R._still_undecided(*node, also({"kind": R.FURTHER}), (COUNTS,))
    assert not left and _open(left.residue) == [COUNTS["obligation"]] and not left.residue[0].get("raised")


def test_what_the_first_asking_was_decided_by_is_kept(node):
    llm = Port(lambda p, _: {"decided": _numbers(p), "decided_by": [{"n": "1", "by": ["c1"]}, {"n": "3", "by": ["c2"]}]})
    got = R._still_undecided(*node, llm, (COUNTS, WHOLE))
    whole = R._with_over([COUNTS, WHOLE], got.decided)
    assert whole[0]["by"] == ["c1", "c2"] and "by" not in whole[1]
    kept = R._goal_record(*node, got, None, whole)["goal_obligations"]
    assert kept[0]["by"] == ["c1", "c2"]


def test_what_was_raised_outlives_the_closing_it_was_answered_by(node):
    held = R._still_undecided(*node, Port(_objecting(("2", DEPS))), (_small(),))
    closed = R._still_undecided(*node, Port(), tuple(held))
    (whole,) = R._with_over([_small()], closed.decided)
    assert whole["raised"] == [DEPS] and whole["over"]
    assert R._goal_record(*node, closed, None, [whole])["goal_obligations"][0]["raised"] == [DEPS]


def test_a_call_is_asked_forty_lines_at_most(node):
    gs = tuple({"obligation": f"o{k}", "admits": "x", "clauses": [{"clause": f"c{k}.{j}", "admits": f"a{k}.{j}"} for j in range(4)]}
               for k in range(17))
    llm = Port()
    assert not R._still_undecided(*node, llm, gs)
    assert [len(_numbers(p)) for p in llm.asked(LISTED)] == [40, 40, 5]
