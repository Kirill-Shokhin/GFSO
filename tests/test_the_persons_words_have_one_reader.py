"""The person's words are acts on the log (§11.1), and each is read once, sentence by sentence, by several readings in one
round; no later round votes on it. An utterance is minted where its act takes effect, under an id of its own; a sentence's
reading is every reading's explicit verdict; what a sentence obliges is a function of those votes and of his later sentences.
Two readers of his words, one numbering his sentences and one not, and an obligation keyed by its text were what three
builds failed on (docs/notes/L2_UNSETTLED_FINDINGS.md): a demand he repeated was un-gated by a decomposer rewording a part,
one reading's citation stripped a gate, a refine and a go dropped what the goal had been read to oblige.

Until his answers to a sentence stand, a sentence the readings split on gates as a demanded one.

The port answers by his sentences' own words (`reading`), numbered as the prompt numbers them, so what is pinned is which
sentence each reading spoke of, never a number.

CONTROLS (each run): `Engine.mint` at the call instead of on the landed act → the held and the withdrawn tests; ids shared
by text → the repeated-sentence test; an edited goal's kept sentences left out of
the round, their votes carried (`_read_words`, `_aligned`) → the edited-goal test; no second asking in
`_words_round` → the verdicts test; a finding with no sentence taken → the unnumbered test; `with_own_words` returning
the findings alone → the own-words and the split tests; `sentence_state` taking a replacer that is itself replaced as gone
→ the chain test; `_unread` always whole → the once and the refine tests; `_unread` without its old-record rule → the old
record's; the split lines left out of `_obligations_first`, or owed in `_leaf_unmet` → the first fold's; `stood_on` keeping
nothing → the read-once-before-the-plan test; `_READING_KEYS` empty → the refine and the go tests; `_ONE_READING` empty →
the note-and-go test; `_ranged` reading one number or range alone → the two list tests; a finding dropped where its own
reading calls the sentence background (`_words_reading`) → the own-reading test; `_examples` finding none → the example
tests; its `_RESUMES` never matching → the prose-under-an-example cases; a reading's findings given to `_fold` one at a
time (`_read_words`, `_new_ones`) → each the tests of two duties of one reading; `_fold` by
the first line alike, not the nearest → the nearest-line test, its same words not before the like ones → the own-words test; `_as_decided` by the first line that holds the words
→ the shown-once test."""
from __future__ import annotations

import copy
import dataclasses
import itertools
import json
import re
import threading

import pytest

import gfso.decompose as D
import gfso.decompose.loop as L
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.config import CALLER, Principal
from gfso.core.graph import review as V
from gfso.core.graph.review import digest, goal_key, undecided_key
from gfso.core.types import AgentId, CriterionMapping, TaskId
from gfso.critic import runner as R
from gfso.decompose import artifact as A, decompose_into, planning as P
from tests.engines import _engine
from tests.support import REGISTER, REGISTER_SPLIT, criterion, make_engine, numbered_words, spec
from tests.test_the_go_only_adds_to_the_plan import GOAL as WC2, _plan

ROOT = TaskId("root")
ASKED = "Answer `sentences`"
FAST, ORDER, LAST = "The export takes under 2 s.", "The rebuild happens after the regroup.", "It was slow last year."
GOAL = f"{FAST} {ORDER} {LAST}"


def gap(sentence, obligation=None, **kw):
    """A finding on his `sentence`, in its own words unless `obligation` says others."""
    return {"sentence": sentence, "obligation": obligation or sentence, "admits": "a result that breaks it", **kw}


def reading(*gaps, demand=(), background=(), replaces=()):
    """One reading: the sentences it calls demand and background, its findings, and (earlier, as, by) of `replaces`."""
    return {"gaps": list(gaps), "sentences": [{"n": t, "reads": r, "why": r} for r, ts in
                                              (("demand", demand), ("background", background)) for t in ts],
            "replaces": [{"n": e, "as": how, "by": by, "why": "he says so"} for e, how, by in replaces]}


def _said(prompt) -> dict:
    """{sentence: its label} of the prompt's numbered sentences and of those said before."""
    flat = " ".join(prompt.split("# DECLARED SCOPE", 1)[0].split()) + " " + " ".join(
        prompt.partition("STILL ASKED OF THE RESULT")[2].partition("Under `replaces`")[0].split())
    cut = re.split(r"\[(e?\d+)\] ", flat)
    return {t.split(" ## ")[0].strip(): n for n, t in zip(cut[1::2], cut[2::2])}


def _answer(prompt, r: dict) -> dict:
    at = _said(prompt)
    to = lambda t: at.get(t, t)
    asked = lambda t: t in at or not any(t in s for s in at)
    return {"gaps": [{**g, "sentence": to(g["sentence"])} if "sentence" in g else g for g in r["gaps"] if asked(g.get("sentence", "no sentence"))],
            "sentences": [{**v, "n": to(v["n"])} for v in r["sentences"] if v["n"] in at],
            "replaces": [{**x, "n": to(x["n"]), "by": to(x["by"])} for x in r["replaces"] if x["n"] in at]}


class Port:
    """A model answering the n-th reading of his words with `readings[n % len]`; asked whether a text still states an
    obligation, `stated`; asked to decide, every one open. Keeps each prompt that asked of his words, on any build."""
    _model, stage_hint, on_tick, parallel_safe = "fake", "", None, False

    def __init__(self, *readings, stated=False):
        self.readings, self.n, self.lock = readings, itertools.count(), threading.Lock()
        self.stated, self.calls, self.words, self.prompts = stated, [], [], []

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        self.prompts.append(prompt)
        if R.STATED_MARK in prompt:
            return json.dumps({"items": [{"n": n, "states": self.stated} for n in re.findall(r"^(\d+)\. ", prompt, re.M)]})
        if ASKED in prompt or "Name every obligation of the GOAL" in prompt or "# THE CUSTOMER'S NOTES" in prompt:
            with self.lock:
                self.words.append(prompt)
                r = self.readings[next(self.n) % len(self.readings)] if self.readings else reading()
            return json.dumps(_answer(prompt, r))
        return json.dumps({"verdict": "atomic", "why": "one", "fits_one_session": True, "gaps": [], "decided": [], "open": [],
                           "items": [], "results": [], "contradictions": [],
                           "criteria": [{"criterion": n, "verdict": "sufficient", "why": "read"}
                                        for n in ("c1", "counts", "errors") if n in prompt], "conflicts": []})

    def complete_structured(self, system, user, schema):
        self.calls.append({"cost_usd": 0.0})
        return {}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


ALL = reading(demand=[FAST, ORDER], background=[LAST])


@pytest.fixture
def make(monkeypatch):
    """An engine whose root the person set, its goal the text given; the gate off, so nothing is held for its review."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    monkeypatch.setattr(R, "SUFFICIENCY_READINGS", 3)
    made = []

    def _make(goal=GOAL):
        e = make_engine(llm=None, check_interval=10_000)
        e.start()
        made.append(e)
        e.assign_task(ROOT, spec(goal, "c1"), AgentId("user"))
        e.wait_idle()
        return e
    yield _make
    [e.stop() for e in made]


def _root(e):
    return e.graph.get_task(ROOT)


def _review(e, port) -> dict:
    """One review round of the root's goal, as its record stands after it."""
    R.review_decomposition(e, ROOT, port, read=R._root_reading)
    return e.get_critique(ROOT)


def _open(rec) -> list:
    return [g["obligation"] for g in rec["undecided_obligations"]]


def _states(rec) -> dict:
    ss = {s["id"]: s for s in rec["goal_reading"]["sentences"]}
    return {i: V.sentence_state(s, ss) for i, s in ss.items()}


def _reads(rec) -> dict:
    return {s["id"]: [v["reads"] for v in s["votes"]] for s in rec["goal_reading"]["sentences"]}


# === an utterance is an act of his, said where it takes effect ===

@pytest.fixture
def held(monkeypatch):
    """A root the person issues to his agent, standing over its answered review, and `revise(words, desc)`: his revision of
    it through a door, held at the bar."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Port(reading(background=["The goal.", "Another goal.", "And count the empty lines.", "Another word."])))
    create = lambda: T.create_task(e, "root", {"description": "The goal.", "accepted_risks": REGISTER,
                                               "criteria": [criterion("c1")]}, "engineering")
    create()
    TL.review_decomposition(e, "root", draft=True)
    create()
    e.wait_idle()
    assert _root(e) is not None

    def revise(words, desc="Another goal."):
        token = CALLER.set(Principal("user", ("user",), "tok-user", "token"))
        try:
            return TL.TOOLS["revise"](e, task_id="root", agent="user", user_said=words, spec={
                "description": desc, "accepted_risks": REGISTER, "criteria": [criterion("c1")]})
        finally:
            CALLER.reset(token)
            e.wait_idle()
    yield e, revise
    e.stop()


def _heard(e, act) -> list:
    return [(h.get("id"), h["said"]) for h in json.loads(e.graph.setting("heard_on:root") or "[]") if h["act"] == act]


def test_one_act_is_one_utterance_however_often_sent(held, monkeypatch):
    e, revise = held
    for _ in range(3):
        assert revise("And count the empty lines.").get("held")
        assert _heard(e, "revise") == [], "an act still held has said nothing"
    TL.review_decomposition(e, "root", draft=True)
    out = revise("And count the empty lines.")
    assert not out.get("held") and _root(e).spec.description == "Another goal.", out
    assert _heard(e, "revise") == [("revise1", "And count the empty lines.")]
    assert [i for i, _ in _heard(e, "goal")] == ["goal1", "goal2"], "the goal's new text is his act too"
    assert [u["id"] for u in e.utterances_of(_root(e))] == ["goal2", "revise1"], "its old text is not read beside the new"

    monkeypatch.setattr(TL, "holds_its_work", lambda *a, **k: True)
    fresh = _engine()
    for _ in range(3):
        TL.plan(fresh, "Count the lines. In C.")
    asked = json.loads(fresh.graph.setting("heard_on:root"))
    assert [(h["id"], h.get("pending")) for h in asked if h["act"] == "request"] == [("request1", True)], "a poll says nothing new"
    T.create_task(fresh, "root", {"description": "Count the lines.", "criteria": [criterion("c1")]}, "user")
    fresh.wait_idle()
    if fresh.graph.get_task(ROOT) is None:              # …held for the reading of its criteria: said once it lands
        monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Port(reading(background=["Count the lines.", "In C."])))
        TL.review_decomposition(fresh, "root", draft=True)
        T.create_task(fresh, "root", {"description": "Count the lines.", "criteria": [criterion("c1")]}, "user")
        fresh.wait_idle()
    assert [(u["id"], u["said"]) for u in fresh.utterances_of(fresh.graph.get_task(ROOT))] == [
        ("goal1", "Count the lines."), ("request1", "In C.")], "what the goal holds is not said twice"
    fresh.stop()


def test_a_repeated_sentence_is_a_new_utterance(make):
    e = make()
    e.hear(ROOT, "go", FAST)
    e.hear(ROOT, "go", FAST)
    assert [u["id"] for u in e.utterances_of(_root(e))] == ["goal1", "go1", "go2"]
    rec = _review(e, Port(ALL))
    keys = [undecided_key(g) for g in rec["undecided_obligations"] if g["obligation"] == FAST]
    assert keys == [f"undecided: ({i}.1) {FAST}" for i in ("goal1", "go1", "go2")], "an answer to one answers no repetition"


def test_an_act_withdrawn_says_nothing(held):
    e, revise = held
    assert revise("And count the empty lines.").get("held")
    e.withdraw_a_draft("root")
    assert _heard(e, "revise") == [] and e.persons_words(_root(e)) == ["The goal."]
    revise("Another word.")
    TL.review_decomposition(e, "root", draft=True)
    revise("Another word.")
    assert _heard(e, "revise") == [("revise1", "Another word.")]


# === the one round, and what a sentence is ===

def test_an_edited_goal_is_read_whole_and_carries_no_votes(make):
    """The bullets' text stands while the line that parked them goes: a sentence is read by its neighbours."""
    parked, a, b = "Phase 2 is parked for now:", "- export to CSV", "- export to XML"
    e = make(f"{FAST}\n{parked}\n{a}\n{b}\n")
    was = _review(e, Port(reading(demand=[FAST], background=[parked, a, b])))
    assert _open(was) == [FAST] and _states(was)["goal1.3"] == "set aside"
    e.revise(ROOT, spec(f"{FAST}\n{a}\n{b}\n", "c1"), AgentId("user"))
    e.wait_idle()
    port = Port(reading(demand=[FAST, a, b]))
    rec = _review(e, port)
    assert len(port.words) == 3 and all(s in p for p in port.words for s in (FAST, a, b)), "read whole, in one round"
    assert _reads(rec) == {i: ["demand"] * 3 for i in ("goal1.1", "goal1.3", "goal1.4")}, "their ids kept, no old vote"
    assert _open(rec) == [FAST, a, b], "un-parked by his edit, they gate"


def test_every_sentence_has_a_verdict_of_every_reading(make):
    left_out, whole = reading(demand=[FAST], background=[LAST]), reading(demand=[FAST, ORDER], background=[LAST])
    port = Port(left_out, whole, whole, whole)
    rec = _review(make(), port)
    assert len(port.words) == 4 and "left out the sentence(s) [2]" in port.words[1], "asked again, for that one alone"
    assert _reads(rec) == {"goal1.1": ["demand"] * 3, "goal1.2": ["demand"] * 3, "goal1.3": ["background"] * 3}


class Listing(Port):
    """…that names the sentences reading the same in one entry, by a comma list of their numbers."""

    def complete(self, prompt, context=None, **kw):
        out = json.loads(super().complete(prompt, context, **kw))
        if out.get("sentences"):
            of = lambda r: ", ".join(v["n"] for v in out["sentences"] if v["reads"] == r)
            out["sentences"] = [{"n": of(r), "reads": r, "why": r} for r in ("demand", "background") if of(r)]
        return json.dumps(out)


def test_sentences_named_by_a_list_of_numbers_each_have_their_verdict(make):
    history = "It was rewritten twice."
    port = Listing(reading(demand=[FAST, ORDER], background=[LAST, history]))
    rec = _review(make(f"{FAST} {LAST} {ORDER} {history}"), port)
    assert len(port.words) == 3, "an answer by a list was asked again"
    assert _open(rec) == [FAST, ORDER], "history gates"
    assert _states(rec) == {"goal1.1": "demanded", "goal1.2": "set aside", "goal1.3": "demanded", "goal1.4": "set aside"}


@pytest.mark.parametrize("said, names", [(3, [3]), ("[3]", [3]), ("3-5", [3, 4, 5]), ("2, 4", [2, 4]), ("[2], [4]", [2, 4]),
                                         ("1, 3-5", [1, 3, 4, 5]), ("1, the last", []), ("", []), ("2,", [])])
def test_what_one_number_field_names(said, names):
    assert R._ranged(said) == names


@pytest.mark.parametrize("sentence", ["1, 2", "1-2", "1, 9"])
def test_a_finding_or_a_replacement_named_by_several_sentences_is_not_taken(sentence):
    answer = {"sentences": [{"n": "1, 2", "reads": "demand"}], "gaps": [{"sentence": sentence, "obligation": "o", "admits": "x"}],
              "replaces": [{"n": "e1", "by": sentence, "as": "replaced"}]}
    got = R._words_reading(lambda more="": answer, {1: "go1.1", 2: "go1.2"}, {"e1": "goal1.1"}, "root")
    assert got["found"] == [] and [g["obligation"] for g in got["unplaced"]] == ["o"] and got["replaces"] == {}


def test_a_finding_on_a_sentence_its_own_reading_set_aside_gates_while_the_sentence_does(make):
    """The verdicts say what the finding does, never the reading it came from: kept in its own words, it is what is asked."""
    odd = reading(gap(ORDER, "no rebuild before the regroup"), demand=[FAST], background=[ORDER, LAST])
    rec = _review(make(), Port(odd, ALL, ALL))
    assert _states(rec)["goal1.2"] == "unsettled"
    assert _open(rec) == ["no rebuild before the regroup", FAST], "the finding was dropped with its reading's verdict"


def test_an_unnumbered_finding_is_not_accepted(make):
    """Plain history, filed by a finding that names no sentence of his: no gate he could not answer, and nothing lost."""
    stray = {"obligation": "it was slow", "admits": "x"}
    rec = _review(make(), Port(reading(stray, gap("Of no sentence he said.", "it is fast"), demand=[FAST, ORDER], background=[LAST])))
    assert _open(rec) == [FAST, ORDER]
    assert {g["obligation"] for g in rec["goal_reading"]["unplaced"]} == {"it was slow", "it is fast"}


def test_a_demanded_sentence_with_no_finding_gates_in_its_own_words(make):
    rec = _review(make(), Port(reading(gap(FAST, "under 2 s"), demand=[FAST, ORDER], background=[LAST])))
    assert [(g["sentence"], g["obligation"]) for g in rec["undecided_obligations"]] == [("goal1.1", "under 2 s"), ("goal1.2", ORDER)]


ZERO, MALFORMED = (f"the evaluator raises ValueError on {x}" for x in ("division by zero", "malformed input"))
RAISES = "the evaluator raises a ValueError"


def _found(*obligations):
    """A reading that names those obligations on `FAST`."""
    return reading(*(gap(FAST, o) for o in obligations), demand=[FAST, ORDER], background=[LAST])


def _on_fast(rec) -> list:
    return [g["obligation"] for g in rec["goal_obligations"] if g["sentence"] == "goal1.1"]


def test_two_duties_one_reading_names_are_both_asked_of_the_plan(make):
    """All three readings told them apart, and the deciding call never saw the second."""
    port = Port(_found(ZERO, MALFORMED))
    rec = _review(make(), port)
    assert _on_fast(rec) == [ZERO, MALFORMED], "each once: the readings' own two, never six"
    decided = [p for p in port.prompts if "AS ITS READING NAMED THEM" in p]
    assert decided and all(o in decided[0] for o in (ZERO, MALFORMED))


def test_one_duty_two_readings_name_is_one(make):
    assert _on_fast(_review(make(), Port(_found(ZERO), _found("the evaluator raises ValueError when dividing by zero"), _found(RAISES)))) == [ZERO]


def test_a_finding_that_overlaps_two_of_one_reading_joins_one_and_loses_neither(make):
    rec = _review(make(), Port(_found(ZERO, MALFORMED), _found(RAISES), _found(RAISES)))
    assert _on_fast(rec) == [ZERO, MALFORMED]
    assert [g.get("also_phrased") for g in L._as_decided([], R._read_words(
        Port(_found(ZERO, MALFORMED), _found(RAISES)), [{"id": "goal1", "act": "goal", "said": GOAL}], {}, n=2))[1]
            if g["sentence"] == "goal1.1"] == [[RAISES], None]


def test_a_line_is_first_its_own_words(make):
    """A finding is keyed by its sentence and its words: a like one before it takes no line they are the words of."""
    assert _on_fast(_review(make(), Port(_found(ZERO), _found(MALFORMED, ZERO), _found(ZERO, ZERO)))) == [ZERO, MALFORMED]


@pytest.mark.parametrize("turn", [1, -1], ids=["the exit first", "the message first"])
def test_a_finding_joins_the_nearest_line_so_the_other_duty_keeps_its_own(turn):
    """By the first match «exits 1» took the message's line, the message came twice and «exits 1» reached nobody."""
    error, *both = ("prints an error message when the file is missing", "exits 1 when the file is missing",
                    "prints a message when the file is missing")
    round_ = R._read_words(Port(_found(error), *[_found(*both[::turn])] * 2), [{"id": "goal1", "act": "goal", "said": GOAL}], {}, n=3)
    assert [g["obligation"] for g in round_["found"]] == [error, both[0]], "what the deciding call is asked"
    owed, beside = L._as_decided(L._obligations_first(round_), round_)
    assert [g["obligation"] for g in [*owed, *beside] if g["sentence"] == "goal1.1"] == [error, both[0]], "what the author is shown"


def test_of_two_duties_read_again_over_a_line_alike_to_both_only_one_gets_a_line(make):
    """…and the other, `ZERO`, is one more wording of a line that says less: what stays open of the join by words."""
    e = make()
    assert _on_fast(_review(e, Port(_found(RAISES)))) == [RAISES]
    e.revise(ROOT, dataclasses.replace(spec(GOAL, "c1"), scope=("the docs",)), AgentId("user"))
    e.wait_idle()
    assert _on_fast(_review(e, Port(_found(ZERO, MALFORMED)))) == [RAISES, MALFORMED]


def test_the_fold_is_shown_a_duty_once_where_another_reading_joined_it():
    """The second reading's one finding joined the first's line; the third, whose list the fold is given, names both apart."""
    both = reading(gap(FAST, ZERO), gap(FAST, MALFORMED), gap(ORDER), demand=[FAST, ORDER], background=[LAST])
    round_ = R._read_words(Port(_found(ZERO), _found(MALFORMED), both), [{"id": "goal1", "act": "goal", "said": GOAL}], {}, n=3)
    lines, beside = L._as_decided(L._obligations_first(round_), round_)
    assert [g["obligation"] for g in lines] == [ZERO, MALFORMED, ORDER] and beside == []


def test_a_replaced_sentence_stays_replaced_along_its_chain(make):
    js, csv, xml = "Print JSON.", "Print CSV, not JSON.", "Print XML, not CSV."
    e = make(js)
    assert _open(_review(e, Port(reading(demand=[js])))) == [js]
    e.hear(ROOT, "revise", csv)
    rec = _review(e, Port(reading(demand=[csv], replaces=[(js, "replaced", csv)])))
    assert _open(rec) == [csv] and [g["obligation"] for g in rec["ended"]] == [js]
    e.hear(ROOT, "revise", xml)
    port = Port(reading(demand=[xml], replaces=[(csv, "replaced", xml)]))
    rec = _review(e, port)
    assert _open(rec) == [xml] and _states(rec) == {"goal1.1": "replaced", "revise1.1": "replaced", "revise2.1": "demanded"}
    assert not any(js in p.partition("# WHAT HE SAID BEFORE")[2] for p in port.words), "what is replaced is asked of no more"
    ss = {s["id"]: dict(s) for s in rec["goal_reading"]["sentences"]}
    ss["revise2.1"]["answered"] = {"as": "not_demanded"}
    assert [V.sentence_state(ss[i], ss) for i in ("goal1.1", "revise1.1", "revise2.1")] == ["replaced", "demanded", "answered"], \
        "XML taken back brings CSV back, never JSON"
    # …a withdrawal with nothing in its place, and a replacement not every reading saw, end no demand of his
    e.hear(ROOT, "revise", "Never mind the XML.")
    rec = _review(e, Port(reading(background=["Never mind the XML."], replaces=[(xml, "withdrawn", "Never mind the XML.")])))
    assert _open(rec) == [csv, xml] or set(_open(rec)) == {xml, csv}, _open(rec)


def test_an_utterance_is_read_once_over_every_round(make):
    e = make()
    e.decompose_task(ROOT, [(TaskId("kid"), spec("a part", "k1"), AgentId("user"))],
                     [CriterionMapping("c1", TaskId("kid"))], register=REGISTER_SPLIT)
    e.wait_idle()
    _review(e, Port(ALL))
    e.hear(ROOT, "revise", "It logs each step.")
    port = Port(reading(gap("It logs each step."), demand=["It logs each step."]))
    for _ in range(3):
        R.review_decomposition(e, ROOT, port)
    asked = [p for p in port.words if "[1] It logs each step." in p]
    assert len(asked) == len(port.words) == 3, "one round, three readings, whatever rounds follow"
    rec = e.get_critique(ROOT)
    assert "It logs each step." in _open(rec) and rec["goal_reading"]["read"] == ["goal1", "revise1"]
    assert all(f"[1] {FAST}" not in p for p in port.words), "what was read before is shown, not asked"


@pytest.mark.parametrize("record", ["none", "no goal_words", "words grown"])
def test_an_old_record_reads_nothing_as_unread(make, record):
    e = make()
    e._storage.store_setting("heard_on:root", json.dumps([{"act": "go", "said": "yes, go"}]))      # …as an earlier build kept it
    us = e.utterances_of(_root(e))
    assert [u["id"] for u in us] == ["goal1", "go1"]
    if record == "none":
        assert R._unread(None, us) == []
        e.hear(ROOT, "revise", "And log it.")
        assert R._unread(None, e.utterances_of(_root(e))) == ["revise1"], "what he says from now on is new"
        return
    goal = R.goal_of(e, _root(e)) if record == "words grown" else GOAL
    old = {"goal_read": True, "goal_text": goal, "goal_key": goal_key(_root(e), goal), "goal_scope": [], "measured": True,
           "semantic_covered": True, "goal_obligations": [{"obligation": FAST, "admits": "a"}], "goal_reading": {"open": []},
           "deciders": R._deciders(e, _root(e)), **({"goal_words": [digest(u["said"]) for u in us]} if record == "words grown" else {})}
    e._storage.store_critique(ROOT, json.dumps(old))
    port = Port(ALL)
    rec = _review(e, port)
    assert not port.words and [g["obligation"] for g in rec["goal_obligations"]] == [FAST], "nothing of it is reviewed anew"
    assert undecided_key(rec["goal_obligations"][0]) == f"undecided: {FAST}", "its key as it was"
    e.hear(ROOT, "revise", "And log it.")
    port = Port(reading(demand=["And log it."]))
    assert _open(_review(e, port)) == ["And log it."] and len(port.words) == 3 and "[2]" not in port.words[0]


# === every door by that reader ===

def _crit(name):
    return {"name": name, "description": name, "asked": name, "check": [{"behaviour": name, "command": "./prog", "expect": "1"}]}


class Author(Port):
    """…that writes a leaf's plan: its fold's criteria each naming the obligation(s) `answers` says; its folds' prompts kept."""

    def __init__(self, *readings, answers=(1, 2)):
        super().__init__(*readings)
        self.answers, self.folds = answers, []

    def complete_structured(self, system, user, schema):
        self.calls.append({"cost_usd": 0.0})
        if "add_root_criteria" not in schema["properties"]:
            return {}
        self.folds.append((user, len(self.words)))
        return {"name": "It", "add_root_criteria": [_crit(f"c{n}") | {"obligations": [n]} for n in self.answers]}


SPLIT_ON_ORDER = (reading(gap(FAST, "under 2 s"), demand=[FAST, ORDER], background=[LAST]),
                  reading(gap(FAST, "faster than 2 s"), gap(FAST, "two seconds at the most, ever"), demand=[FAST], background=[ORDER, LAST]),
                  reading(gap(FAST, "under 2 s"), demand=[FAST], background=[ORDER, LAST]))


@pytest.mark.parametrize("answers", [(1, 3, 4), (1, 2, 3, 4)], ids=["not answered", "answered"])
def test_the_first_fold_hears_a_split_sentence_and_owes_it_nothing(monkeypatch, answers):
    monkeypatch.setattr(R, "SUFFICIENCY_READINGS", 3)
    e, llm = make_engine(llm=None, check_interval=10_000), Author(*SPLIT_ON_ORDER, answers=answers)
    e.start()
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    decompose_into(e, GOAL, llm=llm)
    assert len(llm.folds) == 1, "the leaf's one fold holds, the split sentence answered or not"
    listed = llm.folds[0][0].split("# THE GOAL'S OBLIGATIONS", 1)[1]
    owed, _, welcome = listed.partition("a check here is welcome, none is owed")
    assert "1. under 2 s" in owed and "2." not in re.sub(r"2 s", "", owed), "one reading's list first, never the three's union"
    assert f"2. {ORDER}" in welcome, "a demand one reading saw is offered to the author"
    assert re.findall(r"^[0-9]\. (.*)$", welcome.partition(L.BESIDE)[2], re.M) == [
        "faster than 2 s", "two seconds at the most, ever"], "…and what the others said of a demand is listed after it"
    assert _root(e) is not None
    e.stop()


def test_the_goal_is_read_once_before_its_plan(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    monkeypatch.setattr(R, "SUFFICIENCY_READINGS", 3)
    e, llm = make_engine(llm=None, check_interval=10_000), Author(reading(gap(FAST), gap(ORDER), demand=[FAST, ORDER], background=[LAST]))
    e.start()
    decompose_into(e, GOAL, llm=llm)
    assert [n for _, n in llm.folds] == [3] and len(llm.words) == 3, "one round, before the plan; its close decides"
    rec = e.get_critique(ROOT)
    assert _open(rec) == [FAST, ORDER] and rec["goal_reading"]["read"] == ["goal1"]
    assert _reads(rec)["goal1.3"] == ["background"] * 3
    e.stop()


# === an example is one sentence ===

HEAD, COMMAND, ERRORS = "Write exts.py: it counts a directory's files by extension, the most first.", "$ python exts.py demo", "Errors go to stderr."
OUTPUT = ["3 .txt", "2 .md", "2 .py", "1 (none)"]
COUNTED = "\n".join([HEAD, COMMAND, *OUTPUT, ERRORS])
COUNTED_FOUND = [(HEAD, "counts files by extension"), (HEAD, "the most first"), (COMMAND, "the demo prints its four lines"),
                 (COMMAND, "a file of no extension is (none)"), (ERRORS, "errors go to stderr")]


class Demanding(Author):
    """…every numbered sentence read a demand, each of `found` (words of his, the obligation) a finding on the sentence
    that holds those words."""

    def __init__(self, found, answers=()):
        super().__init__(answers=answers)
        self.found = found

    def complete(self, prompt, context=None, **kw):
        if not (at := numbered_words(prompt)):
            return super().complete(prompt, context, **kw)
        self.calls.append({"cost_usd": 0.0})
        self.words.append(prompt)
        return json.dumps({"sentences": [{"n": n, "reads": "demand"} for n in at], "gaps": [
            gap(next(n for n, t in at.items() if said in t), o) for said, o in self.found]})


def _owed(goal, found) -> list:
    """The obligations the first fold of `goal`'s plan is owed."""
    return [g["obligation"] for g in L._obligations_first(R.contract_read(Demanding(found), goal)) if not g.get("welcome")]


def _cut(text) -> list:
    return [t for *_, t in V.sentences_of(text)]


def test_a_worked_example_owes_the_first_fold_only_what_was_found_in_it(monkeypatch):
    assert _owed(COUNTED, COUNTED_FOUND) == [o for _, o in COUNTED_FOUND], "5: a line of output is no demand of its own"
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e, llm = make_engine(llm=None, check_interval=10_000), Demanding(COUNTED_FOUND, answers=(1, 2, 3, 4, 5))
    e.start()
    decompose_into(e, COUNTED, llm=llm)
    assert len(llm.folds) == 1, "the fold that answered the example once was asked again"
    e.stop()


@pytest.mark.parametrize("lines", [4, 10, 20])
def test_an_examples_length_owes_nothing(lines):
    goal = "\n".join([HEAD, COMMAND, *(f"| .e{n} | {n} |" for n in range(lines))])
    assert _owed(goal, [COUNTED_FOUND[0], COUNTED_FOUND[2]]) == [COUNTED_FOUND[0][1], COUNTED_FOUND[2][1]]


@pytest.mark.parametrize("output", [OUTPUT, ["txt 3", "md 2"], ["| txt | 3 |", "| md | 2 |"], ["Total: 7", "Done"]],
                         ids=["number first", "lower case", "table", "upper case"])
def test_every_shape_of_output_is_cut_with_its_command(output):
    example, one = "\n".join([COMMAND, *output]), " ".join([COMMAND, *output])
    assert _cut(f"{HEAD}\n{example}\n{ERRORS}") == [HEAD, one, ERRORS]
    assert _cut(f"{HEAD}\n\n{example}\n\nkeep it small") == [HEAD, one, "keep it small"]
    assert _cut(f"{HEAD}\n```\n{example}\n\nThe end. Of it.\n```\n{ERRORS}") == [HEAD, f"``` {one} The end. Of it. ```", ERRORS]


@pytest.mark.parametrize("after", ["Errors go to stderr and\nthe exit code is 1.", "Ошибки идут в stderr.",
                                   "Exit 1 on an error. Nothing else",
                                   "The exts.py tool reads no config."], ids=["wrapped", "russian", "two", "a file's name"])
def test_his_prose_under_an_example_is_cut_as_prose(after):
    assert _cut(f"{COMMAND}\n3 .txt\n{after}") == [f"{COMMAND} 3 .txt", *_cut(after)]
    assert _cut(f"{COMMAND}\n3 .txt\n{after}\n{COMMAND}\n2 .md") == [f"{COMMAND} 3 .txt", *_cut(after), f"{COMMAND} 2 .md"]


def test_prose_is_cut_by_line_and_stop_as_it_was():
    assert _cut("It reads a file, e.g. a log. It prints\nthe count.\n1. One\n2. Two\nIt costs $5 a run") == [
        "It reads a file, e.g. a log.", "It prints the count.", "1. One", "2. Two", "It costs $5 a run"]


WC2_SENTENCES = ["Build ./wc2.", "It counts lines, words and bytes; a missing file exits 1."]
NOTE = "It must offer --bytes."


def _wc2_file(monkeypatch) -> str:
    """A plan file whose goal the planner's review read: both sentences a demand, the second open."""
    monkeypatch.setattr(R, "SUFFICIENCY_READINGS", 3)
    e = P.scratch()
    _, rid, _ = D.build_graph_live(_plan(), WC2, e, root_id="root", assignee="user")
    monkeypatch.setattr(P, "llm_factory", lambda *a, **k: Port(reading(demand=WC2_SENTENCES)))
    if hasattr(R, "read_his_words"):
        R.read_his_words(e, rid, Port(reading(demand=WC2_SENTENCES)))
    text = A.render(WC2, _plan(), P._review(e, rid, "m"))
    e.stop()
    return text


def _refined(monkeypatch, text, note, port) -> dict:
    monkeypatch.setattr(D, "default_llm", lambda *a, **k: port)
    monkeypatch.setattr(P, "llm_factory", lambda *a, **k: port)
    monkeypatch.setattr(D, "repaired_before_build", lambda s, *a, **k: s)
    monkeypatch.setattr(D, "refine_with", lambda *a, **k: (False, None, []))
    monkeypatch.setattr(P, "extract_spec", lambda *a, **k: copy.deepcopy(_plan()))
    return A.parse(P.refine(text, note, "m"))


def test_refine_keeps_what_the_goal_was_read_to_oblige(monkeypatch):
    port = Port(reading(demand=[NOTE]))
    doc = _refined(monkeypatch, _wc2_file(monkeypatch), NOTE, port)
    assert [g["obligation"] for g in doc["review"]["undecided_obligations"]] == [*WC2_SENTENCES, NOTE]
    assert all("[1] It must offer --bytes." in p and "[2]" not in p for p in port.words), "only the note is read"
    assert doc["review"]["goal_reading"]["read"] == ["goal1", "note1"] and doc["notes"][0]["id"] == "note1"
    assert "NOT ANSWERED" in doc["notes"][0]["answer"] and A.parse(A.render(doc["goal"], doc["spec"], doc["review"], doc["notes"])) == doc


def test_the_file_carries_the_reading_through_its_go(monkeypatch):
    text = _wc2_file(monkeypatch)
    assert [s["id"] for s in A.parse(text)["review"]["goal_reading"]["sentences"]] == ["goal1.1", "goal1.2"]
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    P.mark_reviewed(text)
    e, port = _engine(), Port(reading(background=["yes, go."]))
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: port)
    out = TL.auto_decompose(e, plan=text, user_said="yes, go.")
    assert out.get("held") and _root(e) is None, "what the file left open holds a split's go"
    for k in out["open_findings"]:
        T.dispute_finding(e, "root", k, "contact decides it, the run prints what it did", agent="user", kind="explore", draft=True)
    out = TL.auto_decompose(e, root_id="root", land=True)
    assert not out.get("error"), out
    e.wait_idle()
    rec = e.get_critique(ROOT)
    assert _root(e) is not None and rec["goal_reading"]["read"] == ["goal1", "go1"], rec["goal_reading"].get("read")
    assert _states(rec) == {"goal1.1": "demanded", "goal1.2": "demanded", "go1.1": "set aside"}
    assert [undecided_key(g) for g in rec["goal_obligations"]] == [f"undecided: (goal1.{n}) {t}" for n, t in enumerate(WC2_SENTENCES, 1)]
    assert R._unread(rec, e.utterances_of(_root(e))) == [], "what the go stood on is not new after it"
    e.stop()


def test_a_note_and_a_go_are_read_by_one_reading(monkeypatch):
    port = Port(reading(demand=[NOTE]))
    text = _refined(monkeypatch, _wc2_file(monkeypatch), NOTE, port)
    assert len(port.words) == 1
    file = A.render(text["goal"], text["spec"], text["review"], text["notes"])
    P.mark_reviewed(file)
    e, port = _engine(), Port(reading(demand=["And count empty lines."]))
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: port)
    out = TL.auto_decompose(e, plan=file, user_said="And count empty lines.")
    assert len(port.words) == 1 and [x.split(" — ")[0] for x in out["held_by_the_go"]] == ["And count empty lines."], out
    assert e.graph.setting("heard_on:root") in (None, "", "[]"), "a go refused has said nothing"
    # …and what the go says instead of the note stands in its place: the note's demand holds the go no more
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    chars = "It must offer --chars, not --bytes."
    port = Port(reading(demand=[chars], replaces=[(NOTE, "replaced", chars)]))
    out = TL.auto_decompose(e, plan=file, user_said=chars, dispute="contact decides it, the run prints what it did")
    assert out["open_findings"] == [f"undecided: (goal1.{n}) {t}" for n, t in enumerate(WC2_SENTENCES, 1)], out
    e.stop()


def test_an_approval_whose_sentences_are_set_aside_by_a_list_is_not_refused(monkeypatch):
    text = _wc2_file(monkeypatch)
    P.mark_reviewed(text)
    e, port = _engine(), Listing(reading(background=["Looks good.", "Go."]))
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: port)
    out = TL.auto_decompose(e, plan=text, user_said="Looks good. Go.")
    assert not out.get("held_by_the_go") and len(port.words) == 1, out
    e.stop()


def test_a_split_sentence_still_gates(make):
    rec = _review(make(), Port(*SPLIT_ON_ORDER))
    assert _states(rec) == {"goal1.1": "demanded", "goal1.2": "unsettled", "goal1.3": "set aside"}
    assert ORDER in _open(rec) and rec["semantic_covered"] is False
