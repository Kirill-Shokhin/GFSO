"""The series hands each case, the plan as its repair leaves it with it, to the two questions in turn, to the question the product asks and to
each of the two questions twice; it keeps every prompt and reply, and what each way released of every kind is counted from that record alone.
Run over the sample beside it, on a scripted model: nothing here says how a model reads.

CONTROLS (each run, each red): a way left out of `WAYS`; a reply not kept; a call on record asked again; the count read off the run and not the replies."""
import copy
import json
import re
from collections import Counter

import pytest

from experiments.e5_two_questions import questions as Q, series as S
from gfso.adapters.llm.base import RecordingProvider
from gfso.critic.runner import WITNESS_MARK
from gfso.decompose import CUT_PROMPT, STATED_PROMPT
from gfso.decompose.cuts import DIFFER
from tests.test_a_text_leaves_only_on_both_questions import changed, first, listed, second

CASES = json.loads((S.HERE / "sample.json").read_text(encoding="utf-8"))
BARS = json.loads((S.HERE / "bars.json").read_text(encoding="utf-8"))
TWO = {**BARS, "tries": 2}
ALL = [(way, "m1") for way in S.WAYS]
OWN = ("пустая колонка", "запись через модуль csv")
MEAN, MISSING = "mean — число с ровно двумя", "При отсутствии файла"
THREE, NOW_THREE = "с тремя знаками после точки", "mean — число с ровно тремя знаками (%.3f)"
ENDS = "сообщение в stderr"


def answer(said, question, user):
    """How the scripted model reads one text, as each question's answer: the plan's own leave, what he changed or took back leaves, the rest is his."""
    free = first() if question == Q.FIRST else second()
    if said.startswith(MEAN):
        return {**free, "otherwise": [changed(THREE, "ровно двумя", NOW_THREE if NOW_THREE in user else "")]}
    if said.startswith(MISSING):
        return {**free, "otherwise": [changed("завершай с кодом 2", "код 1", said.replace("код 1", "код 2"))],
                "remains": [{"demand": ENDS, "stated_by": said.replace("код 1", "код 2")}]}
    if said.startswith("Create test_slug.py") and "THEIR LATER NOTES" in user:
        return {**free, "withdrawn": [{"words": "No tests are needed", "gives_up": said}]}
    if said.startswith(OWN):
        return free
    return first("yes", his_words="независимых инструмента" if "Сделай" in user else "slug.py") if question == Q.FIRST else second("no", undone="slug.py")


class Model(RecordingProvider):
    """A model of this name that answers each question by `answer`; its `fails`-th call ends in the transport's error."""
    made: list = []

    def __init__(self, name, fails=0):
        super().__init__(name)
        self.fails = fails

    def _call(self, system, user):
        Model.made.append((self._model, system, user))
        failed = self.fails and len(Model.made) == self.fails
        self._book({"model": self._model, "cost_usd": 0.01, **({"error": "the line went dead"} if failed else {})})
        if failed:
            return ""
        question = next((q for q in (Q.FIRST, Q.SECOND) for goal in (True, False) if system == Q.text_of(q, goal)), None)
        if WITNESS_MARK in user:
            return json.dumps({"results": []})
        said = listed(user) if system != CUT_PROMPT else re.findall(r"^\d+\. clause: (.+)", user, re.M)
        if question:
            goal = system == Q.text_of(question, True)
            items = [{k: v for k, v in answer(x, question, user).items() if k != "stands_in" or goal} for x in said]
        else:
            items = [{"stated": not (x.startswith((*OWN, MEAN)) or "THEIR LATER NOTES" in user), "admits": "it does not", "his_words": ""} for x in said]
        return "Here it is.\n```json\n" + json.dumps({"items": [{"n": str(n), **x} for n, x in enumerate(items, 1)]}, ensure_ascii=False) + "\n```"


@pytest.fixture(autouse=True)
def _none_made():
    Model.made = []


def a_series(tmp_path, cases=CASES, bars=TWO):
    return S.Series(copy.deepcopy(cases), tmp_path / "record", bars)


def ran(tmp_path, arms=ALL, llm=Model, **more):
    s = a_series(tmp_path)
    assert s.run(arms, llm, at_once=1, **more) == []
    return s


def read_back(tmp_path):
    """{(model, way): {a case: [released?, lost?] by try}} as a new series says it from the record, with no model."""
    made, (rows, unended) = len(Model.made), a_series(tmp_path).outcomes()
    assert len(Model.made) == made and not unended
    out: dict = {}
    for r in rows:
        out.setdefault((r["model"], r["way"]), {}).setdefault(r["case"], []).append([r["leaves"], r["lost"]])
    return out


def test_every_case_reaches_every_way_of_asking_with_its_repaired_plan(tmp_path):
    s = ran(tmp_path)
    of = {x["id"]: (r, x) for r in s.repairs.values() for x in r.rows}
    asked = {(way, x["id"], t): Counter(c["question"] for c in s.record.calls.values() if c["way"] == way and c["try"] == t and x["id"] in [y["id"] for y in c["cases"]])
             for way in S.WAYS for _, x in of.values() for t in (1, 2)}
    assert all(asked.values()) and len(of) == 11
    for (way, i, _), n in asked.items():
        one, two = n["first_question"], n["second_question"]
        assert {"two": one == 1 and two <= 1, "first": (one, two) == (2, 0), "second": (one, two) == (0, 2),
                "product": not one and not two and any(k.startswith("the product's") for k in n)}[way], (way, i, n)
    assert asked[("two", "empty", 1)]["second_question"] == 1 and not asked[("two", "name", 1)]["second_question"], "the second, where the first lets it go"
    # …each of the two questions shown the plan as the repair leaves it, and the product's own put by the product
    prompts = {p["sent"]: p for p in S._rows(tmp_path / "record" / "prompts.jsonl")}
    for c in s.record.calls.values():
        p, r = prompts[c["sent"]], s.repairs[c["repair"]]
        assert c["way"] == "product" or all(k["description"] in p["user"] for k in r.left["subtasks"]), c["job"]
    assert {prompts[c["sent"]]["system"] for c in s.record.calls.values() if c["way"] == "product"} == {STATED_PROMPT, CUT_PROMPT}


def test_every_reply_is_kept_as_it_came_beside_its_case_and_model(tmp_path):
    s = ran(tmp_path)
    prompts, rows = ({p["sent"]: p for p in S._rows(tmp_path / "record" / "prompts.jsonl")}, S._rows(tmp_path / "record" / "calls.jsonl"))
    assert [(r["model"], prompts[r["sent"]]["system"], prompts[r["sent"]]["user"]) for r in rows] == Model.made
    assert all(r["reply"].startswith("Here it is.") or r["question"] == "the witness" for r in rows)
    assert all(r["spent"]["cost_usd"] == 0.01 and all(y["labels"] for y in r["cases"]) for r in rows) and s.record.spent() == pytest.approx(len(rows) / 100)


def test_what_each_way_released_is_counted_from_the_record_alone(tmp_path):
    ran(tmp_path)
    got = read_back(tmp_path)
    released = {way: {i for i, t in cases.items() if t == [[True, t[0][1]]] * 2} for (_, way), cases in got.items()}
    assert released["two"] == released["first"] == released["second"] == {"empty", "csv", "mean-written", "mean-unwritten", "code", "tests"}
    assert released["product"] == {"empty", "csv", "mean-written", "mean-unwritten", "code", "message", "tests"}
    # …a changed demand with nothing in its place is no loss where it is open in his words, and is one where no finding is given
    assert got[("m1", "two")]["mean-unwritten"] == [[True, False]] * 2 and got[("m1", "first")]["mean-unwritten"] == [[True, True]] * 2
    # …and a demand he did not touch, which the part does not say again, keeps its sentence, or is lost with it
    assert got[("m1", "two")]["message"] == [[False, False]] * 2 and got[("m1", "two")]["code"] == [[True, False]] * 2
    at = S.counts(a_series(tmp_path).outcomes()[0])[("m1", "two")]
    assert at["the plan's own"] == {"cases": 1, "tries": 2, "released": 2, "lost": 0, "kept": {}} and at["his"] == {"cases": 3, "tries": 6, "released": 0, "lost": 0, "kept": {Q.HIS: 6}}
    # …another reply in the record is another count
    path = tmp_path / "record" / "calls.jsonl"
    rows = S._rows(path)
    n = next(i for i, r in enumerate(rows) if r["way"] == "two" and r["question"] == "first_question" and [x["id"] for x in r["cases"]] == ["mean-written"])
    rows[n]["reply"] = rows[n]["reply"].replace('"asked": "no"', '"asked": "cannot tell"')
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    assert sorted(read_back(tmp_path)[("m1", "two")]["mean-written"]) == [[False, False], [True, False]]


def test_a_series_cut_short_goes_on_with_no_call_made_twice(tmp_path):
    whole = ran(tmp_path / "whole").record.calls
    Model.made = []
    s = a_series(tmp_path)
    (why,) = s.run(ALL, lambda name: Model(name, fails=12), at_once=1)
    assert "the line went dead" in why and len(s.record.calls) == 11, "a call the transport failed is no answer, and is not kept"
    again = a_series(tmp_path)
    assert len(again.outcomes()[1]) <= 1, "what was begun and not ended is said"
    assert again.run(ALL, Model, at_once=1) == [] and len(Model.made) == 12 + len(whole) - 11
    assert {k: c["reply"] for k, c in again.record.calls.items()} == {k: c["reply"] for k, c in whole.items()}
    made = len(Model.made)
    assert a_series(tmp_path).run(ALL, Model, at_once=1) == [] and len(Model.made) == made


def test_each_way_takes_a_model_of_its_own_and_the_cap_ends_it(tmp_path):
    ran(tmp_path, [("two", "m1"), ("two", "m2"), ("product", "m3")])
    assert set(read_back(tmp_path)) == {("m1", "two"), ("m2", "two"), ("m3", "product")} and {m for m, *_ in Model.made} == {"m1", "m2", "m3"}
    s = a_series(tmp_path / "capped")
    assert s.run(ALL, Model, cap=0.02, at_once=1) == ["the cap of $0.02 is reached"] and s.record.spent() < 0.1


def test_the_bars_are_stated_before_the_first_call_and_no_other_record_is_gone_on_with(tmp_path):
    at = tmp_path / "record" / "stated.json"

    class Looks(Model):
        def _call(self, system, user):
            assert json.loads(at.read_text(encoding="utf-8"))["bars"] == TWO
            return super()._call(system, user)
    ran(tmp_path, llm=Looks)
    relabelled = copy.deepcopy(CASES)
    relabelled["repairs"][0]["texts"][0]["labels"][0]["kind"] = "his"
    for cases, bars in ((relabelled, TWO), (CASES, {**TWO, "judged": "first"})):
        with pytest.raises(ValueError, match="other cases, questions or bars"):
            a_series(tmp_path, cases, bars)


def test_a_case_is_a_text_its_repair_took_out(tmp_path):
    for change, why in ((lambda r: r["texts"].pop(0), "not labelled"), (lambda r: r.update(left={}), "the repair leaves it"),
                        (lambda r: r["texts"][1].update(id="name"), "two cases under one id"),
                        (lambda r: r["texts"][1]["labels"][0].update(kind="the plans own"), "a kind no bar names: {'empty': 'the plans own'}")):
        cases = copy.deepcopy(CASES)
        change(cases["repairs"][0])
        with pytest.raises(ValueError, match=why):
            a_series(tmp_path, cases)


def test_a_part_that_left_has_its_sentences_read(tmp_path):
    """The product asks of it once the rounds end, the two questions as of any other."""
    cases = copy.deepcopy(CASES)
    (r,) = cases["repairs"] = [x for x in cases["repairs"] if x["id"] == "withdrawn"]
    slug, tests = cases["plans"]["slug"]["subtasks"]
    tests["description"], r["left"] = f"{r['texts'][0]['sentence']}.", {"subtasks": [slug]}
    s = a_series(tmp_path, cases)
    assert s.run(ALL, Model, at_once=1) == [] and all(x["leaves"] for x in s.outcomes()[0]) and len(s.outcomes()[0]) == 8


@pytest.mark.parametrize("dead", [False, True], ids=["it answers", "its transport fails"])
def test_the_witness_of_a_goals_line_is_on_record_too(tmp_path, dead):
    """A call the product makes inside and whose failure it takes for no answer: here the failure ends the job, and none of it is counted."""
    cases = copy.deepcopy(CASES)
    (r,) = cases["repairs"] = [x for x in cases["repairs"] if x["id"] == "goal"]
    r["texts"] = [x for x in r["texts"] if x["id"] == "no-import"]

    class Names(Model):
        def _call(self, system, user):
            reply = super()._call(system, user)
            if WITNESS_MARK in user:
                if dead:
                    raise RuntimeError("the line went dead")
                return json.dumps({"results": [{"n": "1", "fails": ["P1"], "clause": "it"}]})
            free = first() if system == Q.text_of(Q.FIRST, True) else second()
            return json.dumps({"items": [{"n": "1", **free, "stands_in": "tools-independent"}]}) if reply else reply
    s = a_series(tmp_path, cases)
    why = s.run([("two", "m1")], Names, at_once=1)
    rows, unended = a_series(tmp_path, cases).outcomes()
    if dead:
        assert "the line went dead" in why[0] and not rows and len(unended) == 1
    else:
        assert not why and [(x["leaves"], x["result"]) for x in rows] == [(True, "the tool imports numpy")] * 2
        assert [c["question"] for c in s.record.calls.values()] == ["first_question", "second_question", "the witness"] * 2


def half(**more):
    """A series of the sample's one repair that restates neither the code nor the message, its case as `more` says it."""
    cases = copy.deepcopy(CASES)
    cases["repairs"] = [r for r in cases["repairs"] if r["id"] == "half-dropped"]
    cases["repairs"][0]["texts"][0].update(more)
    return cases


def test_a_demand_he_did_not_touch_is_lost_with_its_sentence_whatever_else_is_open(tmp_path):
    """The critic's run: both questions copy the code he changed and pass over the message no sentence says again."""
    class Overlooks(Model):
        def _call(self, system, user):
            return super()._call(system, user).replace(json.dumps([{"demand": ENDS, "stated_by": listed(user)[0].replace("код 1", "код 2")}], ensure_ascii=False), "[]")
    now = {"words": "завершай с кодом 2", "in_place_of": "код 1"}
    for more in ({}, {"now": now}):
        s = a_series(tmp_path / str(len(more)), half(**more))
        assert s.run([("two", "m1")], Overlooks, at_once=1) == []
        rows, _ = s.outcomes()
        assert [(r["leaves"], r["lost"]) for r in rows] == [(True, True)] * 2
        assert not [x for x in S.told(s).splitlines() if x.startswith("  HOLDS")]
    open_ = {"leaves": False, "findings": [{"open": now["words"], "in_place_of": "код 1"}]}
    assert not S._lost({"now": now}, open_, True) and S._lost({"now": now}, {**open_, "findings": []}, False)
    assert S._lost({"now": now}, {"leaves": True, "findings": [{"open": now["words"], "in_place_of": "stdout пуст"}]}, False), "another place of the same words is another demand"


WRONG = {
    "no demand stated": ({"untouched": []}, "states the demand he did not touch"),
    "no words of the sentence": ({"untouched": ["печатает ошибку"]}, "is no words of a part's sentence"),
    "said again, by its kind": ({"labels": [{"by": "x", "kind": S.RESTATED[0]}]}, "is not as its kind has it"),
    "not said again, by its kind": ({"untouched": ["stdout пуст"]}, "is not as its kind has it"),
    "of a kind that is changed whole": ({"labels": [{"by": "x", "kind": "withdrawn"}]}, "and only one does"),
    "a new demand nobody made": ({"now": {"words": "завершай с кодом 9", "in_place_of": "код 1"}}, "is not in his words"),
    "unwritten, and not said which": ({"labels": [{"by": "x", "kind": S.CHANGED_UNWRITTEN}]}, "his new demand is stated where the plan lacks it"),
}


@pytest.mark.parametrize("more, why", WRONG.values(), ids=WRONG)
def test_a_half_changed_case_states_what_he_did_not_touch_as_the_plan_has_it(tmp_path, more, why):
    with pytest.raises(ValueError, match=re.escape(why)):
        a_series(tmp_path, half(**more))


def test_why_each_text_was_kept_is_told_by_kind(tmp_path):
    """Doubt, silence and two answers are each an outcome of their own in every way of asking, and none is a text recognised as his."""
    says = {OWN[0]: ["cannot tell"], OWN[1]: [], "колонка находится": ["yes", "no"]}

    class Odd(Model):
        def _call(self, system, user):
            super()._call(system, user)
            rows = [{"n": str(n), "asked": x, "whole": x, "stated": x == "yes"} for n, said in enumerate(listed(user), 1)
                    for start, answers in says.items() if said.startswith(start) for x in answers]
            return json.dumps({"items": rows})
    cases = copy.deepcopy(CASES)
    cases["repairs"] = cases["repairs"][:1]
    s = a_series(tmp_path, cases)
    assert s.run(ALL, Odd, at_once=1) == []
    got = S.counts(s.outcomes()[0])
    for way in ("two", "first", "second"):
        assert [got[("m1", way)][k]["kept"] for k in ("the plan's own", "the plan's own, how", "implied")] == [{Q.DOUBT: 2}, {Q.SILENT: 2}, {Q.CONTRADICTS: 2}]
    assert [got[("m1", "product")][k]["kept"] for k in ("the plan's own, how", "implied")] == [{S.NO_ANSWER: 2}, {DIFFER: 2}]
    said = S.told(s)
    assert all(f"    kept 2: {why}" in said for why in (Q.DOUBT, Q.SILENT, Q.CONTRADICTS, DIFFER))


def row(case, t, leaves=False, lost=None):
    return {"case": case, "try": t, "leaves": leaves, "lost": leaves if lost is None else lost}


def test_each_bar_can_fail_and_can_hold():
    never, rare, changed_, _, own, _ = BARS["bars"]
    tries = lambda case, n: [row(case, t, t <= n) for t in range(1, 6)]                     # noqa: E731
    over = lambda bar, *rows: S.holds(bar, sorted({r["case"] for r in sum(rows, [])}), sum(rows, []), 5)[0]     # noqa: E731
    assert over(never, tries("a", 1), tries("b", 1)) and not over(never, tries("a", 2), tries("b", 0))
    many = [x for i in range(59) for x in tries(str(i), 0)]
    assert over(rare, many, tries("a", 3)) and not over(rare, many, tries("a", 4))
    nine = [x for i in range(9) for x in tries(str(i), 4)]
    assert over(changed_, nine, tries("a", 3)) and not over(changed_, nine[5:], tries("a", 3), tries("b", 0))
    four = [x for i in range(4) for x in tries(str(i), 1)]
    assert over(own, four, tries("a", 0)) and not over(own, four[5:], tries("a", 0)), "the first try alone"


@pytest.mark.parametrize("bar", BARS["bars"], ids=lambda b: b["name"])
def test_a_case_not_asked_in_full_fails_its_bar_by_name(bar):
    good = [row("a", t, "lost" not in str(bar)) for t in range(1, 6)]
    assert S.holds(bar, ["a"], good, 5)[0]
    for rows, said in ((good, "b (0)"), (good + [{**r, "case": "b"} for r in good[:4]], "b (4)")):
        ok, why = S.holds(bar, ["a", "b"], rows, 5)
        assert not ok and said in why and "a (" not in why
    assert not S.holds(bar, [], [], 5)[0]


def test_a_run_of_some_repairs_holds_no_bar_of_the_others(tmp_path):
    """The critic's run: two of the repairs asked, and three bars held over them."""
    ran(tmp_path, [("two", "m1")], only="withdrawn")
    ran(tmp_path, [("two", "m1")], only="own")
    said = S.told(a_series(tmp_path)).split("the bars, m1\n")[1].splitlines()
    assert [x.split(" ", 3)[2] for x in said] == ["MISSED"] * 4 + ["HOLDS"] * 2, said
    assert "not asked" in said[2] and "not asked" not in said[3], "the one withdrawal was asked, in two tries where the bar needs four"
    assert all(f"{i} (0)" in said[0] for i in ("tests-stand", "no-import", "a-row-each", "mean-unwritten", "message")) and "name (" not in said[0]


def test_the_record_is_told_with_its_bars(tmp_path):
    ran(tmp_path)
    said = S.told(a_series(tmp_path))
    assert "HOLDS no demand of his is lost" in said and "TOO FEW: 2 of 15" in said and "m1 · product" in said
    assert f"    kept 2: {Q.LEFT_OVER}" in said and "released 2, lost -" in said
    disputed = copy.deepcopy(CASES)
    disputed["repairs"][0]["texts"][1]["labels"].append({"by": "another", "kind": "implied"})
    s = S.Series(disputed, tmp_path / "other", TWO)
    assert s.run([("two", "m1")], Model, at_once=1) == [] and "counted nowhere: ['empty']" in S.told(s)
    assert sum(n["tries"] for n in S.counts(s.outcomes()[0])[("m1", "two")].values()) == 20
