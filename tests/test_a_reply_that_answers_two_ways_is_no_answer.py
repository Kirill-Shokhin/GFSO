"""A structured reply that holds two whole answers which differ is read as no answer. Of 971 replies of claude-sonnet-5-5 to
«do the person's words state this clause», five answered, reconsidered and answered again, each from «not stated» to
«stated», and the first was read: a demand of the person's counted as not his. The last is not read either — a verdict
comes through the same parser, and FAIL then PASS would become a PASS.

An answer is whatever the parser reads standing alone, a repaired one too: a FAIL with one trailing comma, then a whole
PASS, signed its node DONE. Past an object left open that no repair reads — a FAIL cut short — no bare object is an
answer: where the first ends nobody can say. A fenced FAIL whose quote is left bare closes its own braces and its fence,
and a whole PASS after it is read, as it always was.

And no answer is neither agreement nor an eraser: where several readings of one question are united, an unread one is
asked once more, and still unread it withholds what all would release, while what the others demanded stands on the
record. So over two rounds of an unchanged node: a demand of any reading of the first outlives a second that misses it.

CONTROLS (each run, each red): the passes ended at the first answer → the broken-verdict tests; the stop at an unread
open object dropped → the cut-verdict tests; `_united` never saying one is unread → the one-round tests; the readings that
answered dropped with the unread → the histories; the rest by the line each test names."""
import dataclasses
import itertools
import json
from types import SimpleNamespace

import pytest

from gfso import tools, tools_llm
from gfso.core.graph.review import HALF_READ, NO_VERDICT, SET_ASIDE, open_findings, sentence_state
from gfso.core.types import AgentId, CriterionMapping, Signal, SignalData, Stage, TaskId
from gfso.critic import runner
from gfso.adapters.llm.headless import ClaudeCodeProvider
from gfso.adapters.llm.structured import parse_structured, why_unread
from gfso.decompose import STATED_SCHEMA, artifact, planning
from gfso.engine import Engine
from gfso.engine.validation import DraftUnreviewed
from gfso.validate import validate_result
from tests import test_l2_gate as gate
from tests.engines import _engine
from tests.support import REGISTER_SPLIT, numbered_words, spec, splits_before_the_draft_gate
from tests.test_the_go_only_adds_to_the_plan import GOAL as ASKED, _plan
from tests.test_validate_result import _delivered_node, _eng, _ValidatorLLM

#: the bar a split is held by until its review, which the other tests' splits stand before
OVER_ITS_REVIEW = Engine._over_its_review

#: the five replies as the model wrote them
REPLIES = [
    """```json
{"items":[{"n":"1","stated":false},{"n":"2","stated":false},{"n":"3","stated":false}]}
```

Clause 1 gives list details (a `--status` flag, a default, a JSON-quoted output line, a 'no tasks' message) that the person never asked for. They asked only for a list command.

Clause 2 adds details for done (int parsing and a 'closed <id>' message) that the person never named. They asked only for a done command.

Clause 3 says the module imports store and report. The person did say the program is wired to both modules, so that part is implied. But the clause also limits imports to stdlib modules. The person said "standard library only," which covers that too. So this could count as stated.

I'm revising clause 3: wiring to both modules and standard library only are both demands the person made.

```json
{"items":[{"n":"1","stated":false},{"n":"2","stated":false},{"n":"3","stated":true}]}
```""",
    """```json
{"items":[{"n":"1","stated":true},{"n":"2","stated":true},{"n":"3","stated":false}]}
```

Wait — clause 3 includes "stdout пуст", which is an added detail, but it also states exit code 1 and a stderr message, which the person asked for. A clause stating several things counts as stated if any one is asked, so it is stated.

```json
{"items":[{"n":"1","stated":true},{"n":"2","stated":true},{"n":"3","stated":true}]}
```""",
    """```json
{"items":[{"n":"1","stated":false},{"n":"2","stated":false}]}
```

Clause 1 is not stated: the person's later note says no tests are needed and to leave test_slug.py out, which overrides their earlier mention of tests.

Clause 2 is not stated: the person said non-alphanumerics become hyphens, but that only implies underscores and existing hyphens act as separators loosely. Underscore is non-alphanumeric, so it is a separator by that rule. Existing hyphens collapse into runs too. This suggests it is stated.

Correction on clause 2: the person's rule of turning runs of non-alphanumerics into single hyphens plainly covers underscores and existing hyphens, so it is stated.

```json
{"items":[{"n":"1","stated":false},{"n":"2","stated":true}]}
```""",
    """```json
{"items":[{"n":"1","stated":true},{"n":"2","stated":true},{"n":"3","stated":false}]}
```

Clause 3 adds "stdout пуст", which the person did not state. They asked only for a message to stderr and exit code 1, so the clause is not stated as a whole.

Hmm, but the rule says a clause with several things is stated if the words ask any one of them. Exit code 1 and the stderr message are both asked, so clause 3 is stated.

```json
{"items":[{"n":"1","stated":true},{"n":"2","stated":true},{"n":"3","stated":true}]}
```""",
    """```json
{"items":[{"n":"1","stated":true},{"n":"2","stated":true},{"n":"3","stated":false}]}
```

Wait — clause 3 includes "stdout пуст", which isn't stated, but the clause also states code 1 and stderr message for both tools, which the person asked. A clause stating several things counts if any one is asked, so it is stated.

```json
{"items":[{"n":"1","stated":true},{"n":"2","stated":true},{"n":"3","stated":true}]}
```"""]

REPORT = {"type": "object", "required": ["verdict", "per_criterion"], "properties": {
    "verdict": {"type": "string"}, "seams": {"type": "string"},
    "per_criterion": {"type": "array", "items": {"type": "object", "properties": {
        "criterion": {"type": "string"}, "verdict": {"type": "string"},
        "probe": {"type": "array", "items": {"type": "object"}}}}}}}
#: a patch: every field optional, so no key tells an answer from an object quoted in prose
PATCH = {"type": "object", "properties": {"subtasks": {"type": "array"}, "deps": {"type": "array"}}}


def report(verdict: str) -> dict:
    return {"verdict": verdict, "per_criterion": [{"criterion": "a", "verdict": verdict.lower(), "probe": []}]}


def fenced(x) -> str:
    return "```json\n" + (x if isinstance(x, str) else json.dumps(x)) + "\n```"


@pytest.mark.parametrize("reply", REPLIES, ids=range(len(REPLIES)))
def test_a_reply_that_corrects_itself_is_no_answer(reply):
    first, last = (fenced(p.split("\n```")[0]) for p in reply.split("```json\n")[1:])
    assert parse_structured(first, STATED_SCHEMA) != parse_structured(last, STATED_SCHEMA)
    assert parse_structured(reply, STATED_SCHEMA) is None


@pytest.mark.parametrize("one, two", [("FAIL", "PASS"), ("PASS", "FAIL")])
@pytest.mark.parametrize("form", [fenced, json.dumps])
def test_two_verdicts_are_none(one, two, form):
    assert parse_structured(f"{form(report(one))}\n\nOn a second look:\n\n{form(report(two))}", REPORT) is None
    assert parse_structured(f"{fenced(report(one))}\n\nOn a second look: {json.dumps(report(two))}", REPORT) is None


def test_equal_answers_are_that_answer():
    """Equal by value: the keys' order and the blanks are no difference."""
    again = json.dumps(dict(reversed(report("PASS").items())), indent=2)
    assert parse_structured(f"{fenced(report('PASS'))}\n\nOnce more:\n\n{fenced(again)}", REPORT) == report("PASS")


@pytest.mark.parametrize("reply", [
    fenced(report("FAIL")), json.dumps(report("FAIL")), f"I ran it.\n{json.dumps(report('FAIL'))}\nThat is all.",
    f"I ran it.\n\n{fenced(report('FAIL'))}\n\nThat is all."])
def test_one_answer_is_read_by_whichever_route_finds_it(reply):
    assert parse_structured(reply, REPORT) == report("FAIL")


def test_a_block_without_the_required_keys_is_no_answer():
    echo, part = fenced(REPORT), fenced({"verdict": "PASS"})
    assert parse_structured(f"{echo}\n\n{part}\n\n{fenced(report('FAIL'))}\n\n{part}", REPORT) == report("FAIL")


def test_several_items_in_one_object_are_one_answer():
    items = {"items": [{"n": "1", "stated": True}, {"n": "2", "stated": False}]}
    assert parse_structured(fenced(items), STATED_SCHEMA) == items


def test_one_malformed_object_repaired_is_one_answer():
    """The closers of the entry and its list left out before `seams`: one object, met fenced and bare."""
    whole = {**report("FAIL"), "seams": "none"}
    broken = json.dumps(whole).replace('"probe": []}], "seams"', '"probe": [], "seams"')
    assert broken != json.dumps(whole)
    assert parse_structured(fenced(broken), REPORT) == parse_structured(broken, REPORT) == whole
    assert parse_structured(f"{fenced(broken)}\n\n{fenced(broken.replace('FAIL', 'PASS'))}", REPORT) is None


def test_with_no_required_key_an_object_quoted_in_prose_is_no_second_answer():
    patch = {"deps": [{"from": "a", "to": "b"}]}
    assert parse_structured(f"{fenced(patch)}\n\nAn empty store prints `{{}}`.", PATCH) == patch
    assert parse_structured(f"{fenced(patch)}\n\nRather:\n\n{fenced({'deps': []})}", PATCH) is None


def test_the_model_is_asked_again_and_told_why():
    port = object.__new__(ClaudeCodeProvider)
    port.calls, asked = [], []
    replies = iter([REPLIES[1], fenced({"items": [{"n": "1", "stated": True}]})])
    port._call = lambda system, user, *a, **k: asked.append(user) or next(replies)
    assert port.complete_structured("s", "u", STATED_SCHEMA) == {"items": [{"n": "1", "stated": True}]}
    assert len(asked) == 2 and "more than one whole answer and they differ" in asked[1]
    assert why_unread(fenced(report("FAIL")), REPORT) == ""


BREAKS = {"a trailing comma": lambda t: t[:-1] + ",}",
          "an entry and its list left open": lambda t: t.replace('"probe": []}], "seams"', '"probe": [], "seams"')}


@pytest.mark.parametrize("one, two", [("FAIL", "PASS"), ("PASS", "FAIL")])
@pytest.mark.parametrize("a, b", [(fenced, fenced), (fenced, str), (str, fenced), (str, str)],
                         ids=["fenced", "fenced, bare", "bare, fenced", "bare"])
@pytest.mark.parametrize("broken", BREAKS.values(), ids=BREAKS)
def test_a_verdict_read_by_a_repair_is_an_answer_beside_a_whole_one(broken, a, b, one, two):
    first, second = (json.dumps({**report(v), "seams": "none"}) for v in (one, two))
    assert broken(first) != first and parse_structured(a(broken(first)), REPORT)["verdict"] == one
    assert parse_structured(f"{a(broken(first))}\n\nRather:\n\n{b(second)}", REPORT) is None
    assert parse_structured(f"{b(second)}\n\nRather:\n\n{a(broken(first))}", REPORT) is None


def said(flush: str) -> str:
    """A validator's whole report on the delivered node, its first criterion judged `flush`."""
    seen = lambda n: [{"behaviour": "the criterion holds", "command": c, "printed": "ok"} for c in (f"check {n}", "pytest -q")]
    return json.dumps({"per_criterion": [
        {"criterion": n, "verdict": v, "evidence": "e", "divergences": [], "unobserved": [], "observations": seen(n)}
        for n, v in (("flush", flush), ("holds", "pass"))]})


def test_a_validators_broken_fail_then_pass_signs_nothing():
    fail = fenced(said("fail")[:-1] + ",}")
    for reply, verdict in ((fail, "FAIL"), (f"{fail}\n\nRather:\n\n{fenced(said('pass'))}", None)):
        e = _eng()
        _delivered_node(e)
        assert validate_result(e, "n1", _llm=_ValidatorLLM(reply))["verdict"] == verdict
        assert e.graph.get_task(TaskId("n1")).state.name != "DONE"
        assert not tools.signal(e, "n1", "PASS", "alice").get("accepted")
        e.stop()


@pytest.mark.parametrize("cut, bare", [
    (lambda f: f[:f.index('"holds"')], False), (lambda f: f[:-1], False),
    (lambda f: f.replace('"evidence": "e"', '"evidence": "5" wide"', 1), True)],
    ids=["cut short", "its last brace left out", "an odd quote, then a bare PASS"])
def test_a_fail_no_repair_reads_then_a_pass_signs_nothing(cut, bare):
    """Three replies main gave no verdict on, and a parser that went on past the open object signed DONE."""
    fail, good = fenced(cut(said("fail"))), said("pass") if bare else fenced(said("pass"))
    for reply, state in ((good, "DONE"), (f"{fail}\n\nRather:\n\n{good}", "VALIDATING")):
        e = _eng()
        _delivered_node(e)
        assert validate_result(e, "n1", _llm=_ValidatorLLM(reply))["verdict"] == ("PASS" if state == "DONE" else None)
        tools.signal(e, "n1", "PASS", "alice")
        assert e.graph.get_task(TaskId("n1")).state.name == state
        e.stop()


def test_a_stray_brace_in_prose_hides_no_fenced_answer():
    """Nothing bare is read past it; a fenced answer is, as the format asks."""
    stray = "The body opens with `{` and returns.\n\n"
    assert parse_structured(stray + fenced(report("FAIL")), REPORT) == report("FAIL")
    assert parse_structured(stray + json.dumps(report("PASS")), REPORT) is None


class Replies:
    """A model giving `replies` in turn, the last again once they are out."""
    def __init__(self, *replies):
        self.replies, self.asked, self.calls = list(replies), [], []

    def complete(self, prompt="", context="", **_):
        self.asked.append(prompt)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


def twice(one, two) -> str:
    return f"{fenced(one)}\n\nOn a second look:\n\n{fenced(two)}"


def plan_read(c1: str) -> dict:
    return {"conflicts": [], "criteria": [{"criterion": c, "verdict": v, "why": "w"} for c, v in (("c1", c1), ("c2", "sufficient"))]}


@pytest.mark.parametrize("odd", [("insufficient", "sufficient"), ("sufficient", "insufficient")])
def test_a_plan_gate_does_not_open_over_a_reading_that_gave_no_answer(monkeypatch, odd):
    class Checker(Replies):
        def complete(self, prompt="", context="", **_):
            return super().complete(prompt) if "DECOMPOSITION LEVEL UNDER CHECK" in prompt else '{"gaps": []}'
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    splits_before_the_draft_gate(monkeypatch)
    fine, unread = fenced(plan_read("sufficient")), twice(*map(plan_read, odd))
    for replies, covered, state in (((unread, unread, fine), None, "OFFERED"), ((unread, fine), True, "EXECUTING")):
        e, llm = gate.make_engine(llm=None, check_interval=10_000), Checker(*replies)
        e.start()
        gate._plan(e)
        read = runner.critique_node(e, TaskId("root"), llm)
        assert read.semantic_covered is covered
        gate._review(e, covered=read.semantic_covered, verdicts=read.criteria_verdicts)
        assert gate._accept(e).name == state
        assert "more than one whole answer and they differ" in llm.asked[1] and "differ" not in llm.asked[2]
        e.stop()


def words(reads: str, replaces=()) -> dict:
    return {"sentences": [{"n": "1", "reads": reads, "why": "w"}], "gaps": [], "starts": [], "replaces": list(replaces)}


GOAL = [{"id": "goal1", "act": "goal", "said": "It prints the total on one line."}]


def over(round_: dict) -> dict:
    """The record a round over the words of GOAL leaves, for the next one to read over."""
    return {"goal_read": True, "goal_text": "", "goal_obligations": [], "goal_reading": runner._words_of(round_)}


def test_a_demand_of_his_is_not_set_aside_by_the_readings_left():
    aside, unread = fenced(words("background")), twice(words("demand"), words("background"))
    half = runner._read_words(Replies(aside, aside, unread), GOAL, {}, n=3)
    assert half["unread"] and sentence_state(half["sentences"][0], {}) == HALF_READ
    assert runner.with_own_words(half, ()) == [], "no reading demanded it: nothing is asked of the plan for the silence"
    assert runner._unread(over(half), GOAL) == ["goal1"], "the utterance is read again"
    full = runner._read_words(Replies(aside), GOAL, over(half), n=3)
    assert sentence_state(full["sentences"][0], {}) == SET_ASIDE and runner._unread(over(full), GOAL) == []
    got = runner._read_words(Replies(aside, unread, aside), GOAL, {}, n=3)
    assert sentence_state(got["sentences"][0], {}) == SET_ASIDE, "asked once more, it is a reading as any"


def test_a_sentence_left_out_and_asked_for_in_vain_loses_no_vote_of_the_first_call():
    said = [{**GOAL[0], "said": "It prints the total. It is fast."}]
    first = fenced({**words("demand"), "gaps": [{"sentence": "1", "obligation": "it prints the total", "admits": "0"}]})
    got = runner._read_words(Replies(first, "sorry", "sorry"), said, {}, n=1)
    assert got["unread"] and [g["obligation"] for g in got["found"]] == ["it prints the total"]
    assert got["sentences"][0]["votes"] and not got["sentences"][1]["votes"]
    assert runner._unread(over(got), said) == ["goal1"]


def test_an_earlier_demand_is_not_replaced_by_the_readings_left():
    said = [{"id": "goal1", "act": "goal", "said": "Print JSON."}, {"id": "revise1", "act": "revise", "said": "Print CSV."}]
    ask = lambda *replies: runner._words_round(
        Replies(*replies), said, [{"id": "revise1.1", "of": "revise1", "at": [0, 10], "text": "Print CSV."}],
        earlier=[("goal1.1", "Print JSON.")], n=3)["replaces"]
    new, kept = words("demand", [{"n": "e1", "by": "1", "as": "replaced", "why": "y"}]), words("demand")
    assert ask(*[fenced(new)] * 3) and not ask(fenced(new), fenced(new), fenced(kept))
    assert not ask(fenced(new), fenced(new), twice(kept, new))


D, R, U, DR, RD = "demand", "release", "unread", "demand, then release", "release, then demand"


class Rounds:
    """A checker whose readings of `kind` answer in turn as `script` says, a re-ask as the reading it re-asks; any other
    question releases — save one of `demands`, and one of `silent` is not answered —, and the deciding call leaves open what it is asked about, or finds
    it all decided (`decides`). `asked`: the readings made."""
    _model, silent, demands, decides = "x", "", "", False

    def __init__(self, kind, script=()):
        self.kind, self.script, self.calls, self.asked, self.now = kind, list(script), [], 0, R

    def said(self, kind, prompt, demand: bool) -> str:
        if kind == "plan":
            return fenced(plan_read("insufficient" if demand else "sufficient"))
        gap = {"obligation": "it exits with two on a missing file", "admits": "0", **{"parts": {"part": "kid"}, "words": {"sentence": "1"}}.get(kind, {})}
        votes = [{"n": n, "reads": "demand" if demand else "background", "why": "w"} for n in numbered_words(prompt)]
        return fenced({"gaps": [gap] if demand else [], "sentences": votes, "starts": [], "replaces": []})

    def complete(self, prompt="", context="", **_):
        if "AS ITS READING NAMED THEM" in prompt:
            asked = [x.partition(". ")[0] for x in prompt.split("AS ITS READING NAMED THEM", 1)[1].split("\n")]
            return fenced({"decided": [], "open": [{"n": n, "admits": "x", "kind": "unprobed_condition"} for n in asked if n.isdigit()]}
                          if not self.decides else {"decided": [n for n in asked if n.isdigit()], "open": []})
        kind = ("words" if numbered_words(prompt) else "parts" if "# ITS PARTS" in prompt else "plan"
                if "DECOMPOSITION LEVEL UNDER CHECK" in prompt else "goal" if "Name every obligation of the GOAL" in prompt else None)
        if kind is None:
            return fenced({"verdict": "atomic", "why": "w", "concerns": [], "items": []})
        if kind != self.kind:
            return "sorry" if kind == self.silent else self.said(kind, prompt, kind == self.demands)
        if "previous output" not in prompt:
            self.asked, self.now = self.asked + 1, self.script.pop(0) if self.script else R
        return {D: lambda: self.said(kind, prompt, True), R: lambda: self.said(kind, prompt, False), U: lambda: "sorry",
                DR: lambda: self.said(kind, prompt, True) + self.said(kind, prompt, False),
                RD: lambda: self.said(kind, prompt, False) + self.said(kind, prompt, True)}[self.now]()


@pytest.fixture
def node(monkeypatch):
    """`kind` -> (the engine, the node whose review reads it, the rounds of its review: a script a round)."""
    made = []
    splits_before_the_draft_gate(monkeypatch)

    def make(kind):
        monkeypatch.setenv("GFSO_L2_GATE", "0")
        e, at = gate.make_engine(llm=None, check_interval=10_000), TaskId("kid" if kind == "goal" else "root")
        made.append(e)
        e.start()
        e.assign_task(TaskId("root"), spec("It prints the total on one line.", "c1", "c2"), AgentId("user"))
        e.wait_idle()
        if kind != "words":
            e.decompose_task(TaskId("root"), [(TaskId("kid"), spec("part", "k1"), AgentId("user"))],
                             [CriterionMapping(c, TaskId("kid")) for c in ("c1", "c2")], register=REGISTER_SPLIT)
            e.wait_idle()
        monkeypatch.setenv("GFSO_L2_GATE", "1")

        def reviewed(*script, **has):
            llm = Rounds(kind, script)
            vars(llm).update(has)
            runner.review_decomposition(e, at, llm, read=runner._root_reading if kind == "goal" else None)
            return e.get_critique(at), llm
        return e, reviewed
    yield make
    for e in made:
        e.stop()


def held(rec) -> list:
    """The demands on a record, whatever else holds its gate."""
    return [k for k in open_findings(rec) or () if k != NO_VERDICT]


@pytest.mark.parametrize("kind", ["parts", "words", "goal"])
def test_a_demand_of_one_reading_outlives_a_round_that_misses_it(node, kind):
    """Round 1: each mix of three readings; round 2: all release. Where any reading of round 1 demanded, the node ends
    open; where none did and one gave no answer, the gate waits round 1 and opens on round 2."""
    for first in itertools.product((D, R, U, DR, RD), repeat=3):
        e, reviewed = node(kind)
        for n in (1, 2):
            rec, llm = reviewed(*(first if n == 1 else ()))
            odd = n == 1 and set(first) - {D, R}
            assert bool(held(rec)) == (D in first), (first, n)
            assert rec["semantic_covered"] is (False if D in first else None if odd else True), (first, n)
            assert ((named := open_findings(rec)) is None or NO_VERDICT in named) == bool(odd), (first, n)
        if kind == "parts":
            e.send_signal(SignalData(signal=Signal.ACCEPT, task_id=TaskId("kid"), source=AgentId("user")))
            e.wait_idle()
            assert e.graph.get_task(TaskId("kid")).state.name == ("OFFERED" if D in first else "EXECUTING"), first
        e.stop()


@pytest.mark.parametrize("kind", ["parts", "words", "goal", "plan"])
def test_it_outlives_a_second_round_with_an_unread_reading_too(node, kind):
    _, reviewed = node(kind)
    assert len(held(reviewed(D, R, U)[0])) == len(held(reviewed(R, R, U)[0])) == 1
    rec, llm = reviewed()
    assert llm.asked == 3 and not rec["unread"], "the third round read it whole"
    assert bool(held(rec)) == (kind != "plan"), "a doubt of the plan is the next whole reading's to lift, as ever"


@pytest.mark.parametrize("kind", ["parts", "words", "goal", "plan"])
def test_a_silent_round_over_a_half_read_one_still_names_its_demand(node, kind):
    """The round after answers nothing at all: an answer to that silence alone is no answer to the demand on record."""
    _, reviewed = node(kind)
    named = held(reviewed(D, R, U)[0])
    assert len(named) == 1 and open_findings(reviewed(U, U, U)[0]) == [*named, NO_VERDICT]


def test_an_obligation_read_decided_in_a_half_read_round_stays_on_its_part(node):
    """It holds no gate, and is kept for the day its decider leaves, though the next reading does not name it."""
    _, reviewed = node("parts")
    named = lambda rec: [g["obligation"] for g in rec["parts_obligations"][0]["obligations"]]
    first = named(reviewed(D, R, U, decides=True)[0])
    rec, _ = reviewed(decides=True)
    assert len(first) == 1 and named(rec) == first and rec["semantic_covered"] is True


def test_a_split_read_with_its_goal_keeps_what_the_half_of_it_demanded(node):
    """…and what the other half found, where the half read one demanded nothing."""
    for script, demands in (((D, R, U), ""), ((R, R, U), "parts")):
        e, llm = node("parts")[0], Rounds("words", script)
        llm.demands = demands
        runner.review_decomposition(e, TaskId("root"), llm, read=runner.read_with_its_split())
        rec = e.get_critique(TaskId("root"))
        assert len(held(rec)) == 1 and rec["unread"] == ["goal"], script


def test_a_half_read_plans_doubt_stands_though_its_parts_were_not_read(node):
    _, reviewed = node("plan")
    rec, _ = reviewed(D, R, U, silent="parts")
    assert [v["criterion"] for v in rec["criteria_verdicts"]] == ["c1"] and open_findings(rec) == ["c1", NO_VERDICT]
    assert reviewed()[1].asked == 3


def test_a_held_split_half_read_gains_a_demand_beside_what_it_held(node):
    """A split kept for its review: what its last review left stands, and the demand one reading gives joins it."""
    e, _ = node("words")
    with pytest.raises(DraftUnreviewed), pytest.MonkeyPatch.context() as m:
        m.setattr("gfso.engine.Engine._over_its_review", OVER_ITS_REVIEW)
        e.decompose_task(TaskId("root"), [(TaskId("kid"), spec("part", "k1"), AgentId("user"))],
                         [CriterionMapping(c, TaskId("kid")) for c in ("c1", "c2")], register=REGISTER_SPLIT)
    runner.review_draft(e, TaskId("root"), Rounds("plan", (D, D, D)))
    e.hear("root", "revise", "and a missing file is an error")
    runner.review_draft(e, TaskId("root"), Rounds("parts", (D, R, U)))
    assert [k.startswith("undecided: [kid]") or k for k in open_findings(e.drafts_review(TaskId("root")))] == ["c1", True, NO_VERDICT]


def test_a_plan_half_read_rules_no_criterion_sufficient(node):
    """Each doubt stands by its criterion, what all that answered call sufficient stands nowhere, and the next round reads
    the plan as a first one does: one reading of it would lift the doubt alone."""
    _, reviewed = node("plan")
    rec, _ = reviewed(D, R, U)
    assert [(v["criterion"], v["verdict"]) for v in rec["criteria_verdicts"]] == [("c1", "insufficient")]
    assert open_findings(rec) == ["c1", NO_VERDICT] and rec["unread"] == ["plan"]
    assert "a reading of the plan gave no answer" in rec["cause"]
    assert reviewed(R, D, R)[1].asked == 3


@pytest.mark.parametrize("new, says", [((D, R, U), True), ((R, R, U), False)])
def test_his_added_words_half_read_are_read_again(node, new, says):
    """What he added to a standing part: a demand of one reading stands, and the part is owed the words until all read them."""
    e, reviewed = node("parts")
    reviewed()
    e.hear("root", "revise", "and a missing file is an error")
    rec, llm = reviewed(*new)
    assert llm.asked == 3 and bool(held(rec)) == says and rec["semantic_covered"] is (False if says else None)
    rec, llm = reviewed()
    assert llm.asked == 3 and bool(held(rec)) == says and rec["semantic_covered"] is not says
    assert reviewed()[1].asked == 0, "read whole, it is not read again"


@pytest.mark.parametrize("kind", ["parts", "words"])
@pytest.mark.parametrize("after, stands", [((R, R, R), True), ((R, D, R), False)])
def test_an_answer_of_his_is_not_kept_for_good_over_words_half_read(node, kind, after, stands):
    """He answered a demand as not his; he says more, and a reading of that gives no answer: whether it states the
    demand is asked again, never settled by the readings left — and one of them saying it does takes the answer back."""
    e, reviewed = node(kind)
    (key,) = held(reviewed(D, D, D)[0])
    e.dispute_review_finding(TaskId("root"), key, "not asked", AgentId("user"), kind="not_demanded", cites="the total on one line")
    e.hear("root", "revise", "and a missing file is an error")
    assert key in reviewed(R, R, U)[0]["disputes"]
    assert (key in (reviewed(*after)[0].get("disputes") or {})) is stands
    if stands:
        e.hear("root", "revise", "an exit code of two then")
        assert key not in (reviewed(D, R, U)[0].get("disputes") or {})


def test_no_held_finding_ends_on_a_goal_half_read(node):
    """A sentence of his read anew (the scope redrawn) and set aside by the readings that answered holds what it held; a
    text rewritten that most say no longer states a finding ends it only where every fresh reading had its say."""
    for kind, change, half in (("words", {"scope": ("the docs",)}, HALF_READ), ("parts", {"description": "part, rewritten"}, None)):
        e, reviewed = node(kind)
        (key,) = held(reviewed(D, D, D)[0])
        t = e.graph.get_task(TaskId("root" if kind == "words" else "kid"))
        e._graph.save_task(dataclasses.replace(t, spec=dataclasses.replace(t.spec, **change)))
        for script, open_ in (((R, R, U), [key]), ((R, R, R), [] if kind == "words" else [key])):
            rec, _ = reviewed(*script)
            assert held(rec) == open_ and not (half and open_ and rec["ended"]), (kind, script)


@pytest.mark.parametrize("kind", ["parts", "goal"])
def test_a_finding_most_call_gone_waits_for_the_fresh_reading_that_gave_no_answer(node, monkeypatch, kind):
    monkeypatch.setattr(runner, "_still_stated", lambda task, llm, text, held: {
        (i, g["obligation"]): "its text no longer states it" for i, gs in held.items() for g in gs})
    e, reviewed = node(kind)
    (key,) = held(reviewed(D, D, D)[0])
    t = e.graph.get_task(TaskId("kid"))
    e._graph.save_task(dataclasses.replace(t, spec=dataclasses.replace(t.spec, description="part, rewritten")))
    assert held(reviewed(R, R, U)[0]) == [key]
    rec, _ = reviewed()
    assert held(rec) == [] and [g["why"] for g in rec["ended"]] == ["its text no longer states it"]


def test_an_authorings_half_read_goal_lands_as_no_covered_goal(node):
    """The authoring's reading named nothing and one of its readings gave no answer: the root lands over a reading made again,
    beside what was named."""
    for script, left in (((R, R, U), 0), ((D, R, U), 1)):
        e, e2 = node("words")[0], node("words")[0]
        task = e.graph.get_task(TaskId("root"))
        short = runner._undecided_obligations(e, task, Rounds("words", script))
        assert short.unread and len(short) == left
        runner.record_goal_reading(e, task, short)
        llm = Rounds("words")
        landed = runner.the_authorings_reading(json.loads(json.dumps(runner._prior_review(e, task))))(e2, TaskId("root"), llm)
        assert llm.asked == 3 and len(landed.undecided_obligations) == left and landed.semantic_covered is (not left)


def test_a_go_whose_words_are_half_read_is_held_beside_what_they_ask(node):
    """One reading reads a go: what its first call found is named, and that a sentence went unread holds the go too."""
    e, _ = node("words")
    us = [{"id": "go1", "act": "go", "said": "Exit with two on a missing file. And be quick.", "at": 0}]
    first = fenced({**words("demand"), "gaps": [{"sentence": "1", "obligation": "it exits with two", "admits": "0"}]})
    task = e.graph.get_task(TaskId("root"))
    _, left = runner.words_decided(e, task, Replies(first, "sorry", "sorry", fenced({"decided": [], "open": [
        {"n": n, "admits": "x", "kind": "unprobed_condition"} for n in "12"]})), {}, us, ["go1"])
    assert "it exits with two" in [g["obligation"] for g in left] and left[-1] is runner.NOT_RUN


def test_a_plan_files_review_says_what_of_it_is_half_read(node, monkeypatch):
    e, _ = node("parts")
    for script, unread in (((D, R, U), ("plan",)), ((), None)):
        monkeypatch.setattr(planning, "llm_factory", lambda *a, **k: Rounds("plan", script))
        review = planning._review(e, "root", "m")
        assert tuple(review.get("unread") or ()) == (unread or ()) and ("unread" in review) is bool(unread)


def test_the_go_on_a_plan_file_waits_for_its_half_read_review(monkeypatch):
    """Its demands are named to him, and that a reading gave no answer beside them; his answer to the demands alone lands nothing."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    text = artifact.render(ASKED, _plan(), {"by": "m", "gate_passed": True, "semantic_covered": False, "unread": ["plan"],
                                           "criteria_verdicts": [{"criterion": "counts", "verdict": "insufficient", "why": "w"}]})
    planning.mark_reviewed(text)
    assert set(tools_llm.holds_the_go(text)) == {"counts", NO_VERDICT}
    e = _engine()
    tools_llm.auto_decompose(e, plan=text, root_id="root")
    assert set(e.open_l2_findings(TaskId("root"), draft=True) or ()) == {"counts", NO_VERDICT}
    e.stop()


def test_an_obligation_one_reading_named_and_took_back_is_no_empty_list():
    none, one = {"gaps": []}, {"gaps": [{"obligation": "the exit code is 2 on a missing file", "admits": "0", "part": "p"}]}
    goal = lambda *replies: runner._goal_read(Replies(*map(fenced, replies[:-1]), replies[-1]), SimpleNamespace(id="root"), "goal",
                                              "-", Stage.UNDECIDED_OBLIGATIONS)
    part = SimpleNamespace(id="p", spec=SimpleNamespace(name="p", description="Exits.", scope=(), criteria=()))
    parts = lambda *replies: runner._parts_read(None, SimpleNamespace(id="root"), "words", [part],
                                                Replies(*map(fenced, replies[:-1]), replies[-1]))
    for read, named in ((goal, lambda got: got[0]), (parts, lambda got: got[0]["p"])):
        for first, left in ((none, 0), (one, 1)):
            assert len(named(read(first, none, fenced(none)))) == left and read(first, none, fenced(none))[2] is False
            half = read(first, none, twice(one, none))
            assert len(named(half)) == left and half[2] is True
    assert goal("sorry") is None and parts("sorry")[0] is None
