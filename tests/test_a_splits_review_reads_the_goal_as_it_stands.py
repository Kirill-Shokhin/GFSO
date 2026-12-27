"""A split's review reads the node's goal as it stands (§8.3): where the reading of the goal on the node's record is of a
text the goal no longer is — a goal re-authored by its parent's split, which reads it only as a part —, the split is read
with its node's own goal, and each obligation of the old text is asked of the new one: kept where the new text still
states it, ended with why where it does not. Carried unread, the old text's obligations stood open over a goal that no
longer said them, and held the split's admission (dev graph, a held split re-sent on a node its parent re-authored,
2026-12-09). Where the goal stands, its reading is kept and nothing of it is read again: each goal is read once. Words of
the person that only grow over it leave it standing — what they add is read for his answers, as it was. A record older
than the whole reading whose open list holds obligations of an old text is read once, as any.

CONTROL (`runner._read_of_another_text`): never read the goal → the changed-goal tests are red; read the goal whenever
the record holds a reading → the unchanged-goal tests are red; drop the `_goal_grew` clause → the
grown-words test is red; drop the open-list clause → the older-record test is red; every utterance
unread each round (`runner._unread`), or the whole reading asked again (`runner._to_recheck`) → the grown-words test is red."""
import json
import re

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import TaskId
from gfso.critic import runner as R
from gfso.critic.runner import goal_key, goal_of
from tests.support import words_asked, criterion
from tests.test_a_split_is_admitted_over_its_answered_review import RISKS
from tests.test_a_not_demanded_answer_stands_on_the_text_it_judged import Person, _answered, engine  # noqa: F401
from tests.test_l2_converges import PARTS, RECHECK, ROOT
from tests.test_every_authoring_lands_through_the_gate import Checker, _engine, _gate_on, _root  # noqa: F401

OLD = "Design the note. State 11-17: owed: the build after 0.4.0."
NEW = "Design the note. The design is the note docs/notes/X.md."
OWED = "Owed: the build after 0.4.0"
GOAL_READ = "Name every obligation of the GOAL"
K = TaskId("k")


class Model(Checker):
    """Every Level-2 reading answered as `Checker` does over the root's and `k`'s criteria; a reading of a goal alone
    finds nothing; `stated(obligation)` answers whether a rewritten goal still states a held obligation, by default
    no answer. Counts the calls that read a goal: afresh, its held obligations re-checked, or asked of its new text."""

    def __init__(self, stated=None):
        super().__init__(names=("counts", "errors", "kc", "kd"))
        self.stated, self.goal_reads = stated, []

    def complete(self, prompt, context=None, **kw):
        if R.STATED_MARK in prompt:
            self.goal_reads.append(prompt)
            listed = re.findall(r"^(\d+)\. \[[\w.-]+\] (.*)$", prompt.split(R.STATED_MARK, 1)[1], re.M)
            if self.stated is not None:
                self.calls.append({"cost_usd": 0.0})
                return json.dumps({"items": [{"n": n, "states": self.stated(o)} for n, o in listed]})
        elif words_asked(prompt) or GOAL_READ in prompt or RECHECK in prompt and PARTS not in prompt:
            self.goal_reads.append(prompt)
        return super().complete(prompt, context, **kw)


def _land(e, parent, children, **kw):
    """A hand split held, reviewed — its open findings answered by the person — and sent again: it lands."""
    TL.TOOLS["decompose"](e, parent, children, accepted_risks=RISKS, **kw)
    TL.review_decomposition(e, parent, draft=True)
    for f in e.open_l2_findings(TaskId(parent), draft=True):
        T.dispute_finding(e, parent, f, "criterion kd of part k.x carries it: its pinned check runs the build after "
                          "0.4.0 on the delivered product", draft=True, kind="not_demanded", cites="State 11-17",
                          agent="user")
    TL.TOOLS["decompose"](e, parent, children, accepted_risks=RISKS, **kw)
    assert e.draft(TaskId(parent)) is None, f"{parent}'s split did not land"


def _node_with_its_goal_read(monkeypatch, model, now):
    """`k` posed with goal OLD, its goal read to carry OWED, split into k.x and k.y; then its goal `now`, re-authored by
    its parent's split where that is another text."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: model)
    e = _engine()
    _root(e)
    TL.review_decomposition(e, "root", draft=True)
    _root(e)
    kid = lambda d: {"task_id": "k", "assignee": "user", "covers": ["counts", "errors"],
                     "spec": {"description": d, "criteria": [criterion("kc"), criterion("kd")]}}
    part = lambda i, c: {"task_id": i, "assignee": "exec-1", "covers": c,
                         "spec": {"description": f"a part {i}", "criteria": [criterion(f"{i}c")]}}
    _land(e, "root", [kid(OLD)])
    R.record_goal_reading(e, e.graph.get_task(K), [{"obligation": OWED, "admits": "no build"}])
    _land(e, "k", [part("k.x", ["kc", "kd"]), part("k.y", ["kc"])], agent="user")
    if now != OLD:
        _land(e, "root", [kid(now)])
    assert goal_of(e, e.graph.get_task(K)) == now
    return e


def _reviewed(e, model, draft):
    """`k`'s split reviewed — a re-admission adding one mapping, held, where `draft` —; the record its review wrote."""
    if draft:
        TL.TOOLS["decompose"](e, "k", [], mappings=[{"criterion_name": "kd", "child_id": "k.y"}], accepted_risks=RISKS,
                              agent="user")
    model.goal_reads.clear()
    TL.review_decomposition(e, "k", draft=draft)
    return json.loads(e._storage.get_critique(TaskId(f"draft:{e.drafts.held(K)}")) or "{}") if draft else e.get_critique(K)


def _open(rec):
    return [g["obligation"] for g in rec.get("undecided_obligations") or ()]


@pytest.mark.parametrize("draft", [True, False], ids=["held draft", "live review"])
def test_a_goal_re_authored_by_its_parents_split_is_read_as_it_stands(monkeypatch, draft):
    model = Model()
    e = _node_with_its_goal_read(monkeypatch, model, NEW)
    rec = _reviewed(e, model, draft)
    k = e.graph.get_task(K)
    assert rec["goal_text"] == NEW and rec["goal_key"] == goal_key(k, NEW), "the old goal's reading was carried unread"
    assert [p for p in model.goal_reads if R.STATED_MARK in p and OWED in p], "the old text's obligation was not asked"
    e.stop()


@pytest.mark.parametrize("draft", [True, False], ids=["held draft", "live review"])
def test_a_goal_that_stands_keeps_its_reading_and_is_not_read_again(monkeypatch, draft):
    model = Model()
    e = _node_with_its_goal_read(monkeypatch, model, OLD)
    rec = _reviewed(e, model, draft)
    assert rec["goal_text"] == OLD and OWED in _open(rec), "the reading of a goal that stands was not kept"
    assert model.goal_reads == [], "a goal that stands was read again"
    e.stop()


@pytest.mark.parametrize("draft", [True, False], ids=["held draft", "live review"])
def test_an_obligation_the_new_text_still_states_stays_open(monkeypatch, draft):
    model = Model(stated=lambda o: True)
    e = _node_with_its_goal_read(monkeypatch, model, NEW)
    rec = _reviewed(e, model, draft)
    assert rec["goal_text"] == NEW, "the old goal's reading was carried unread"
    assert OWED in _open(rec), "an obligation the new text still states left"
    e.stop()


@pytest.mark.parametrize("draft", [True, False], ids=["held draft", "live review"])
def test_an_obligation_the_new_text_no_longer_states_is_ended_with_why(monkeypatch, draft):
    model = Model(stated=lambda o: False)
    e = _node_with_its_goal_read(monkeypatch, model, NEW)
    rec = _reviewed(e, model, draft)
    assert OWED not in _open(rec), "an obligation of a text that is gone held the split open"
    assert [g for g in rec.get("ended") or () if g.get("obligation") == OWED and "no longer states" in g.get("why", "")], \
        f"it left without its why: {rec.get('ended')}"
    e.stop()


def test_words_that_only_grow_over_the_goal_are_read_for_what_they_add_not_as_a_new_goal(engine, monkeypatch):
    """His words added over the root's goal, his answer standing on it: the split reviewed as it stands reads them for
    the answer, and reads the goal as a whole no more than before: one deciding call, over what is open and what they add."""
    _answered(engine, monkeypatch)
    rec = engine.get_critique(ROOT)         # …with one of his words a pin decided before
    rec["goal_obligations"].append({"obligation": "it exits 0", "admits": "it exits 1", "sentence": "go1.1"})
    engine._storage.store_critique(ROOT, json.dumps(rec))
    was_open = _open(rec)
    engine.hear(ROOT, "revise", "g1 now also checks the exit code")
    reader = Person(added={"gaps": [{"obligation": "it checks the exit code", "admits": "x"}]}, decide=[
        {"decided": ["2"], "open": [{"n": "1", "admits": "no pin runs it"}]}])      # …what they add, a pin decides
    R.review_decomposition(engine, ROOT, reader)
    added = lambda p: words_asked(p) == "added" or "# THE PERSON'S NEW WORDS" in p
    assert [p for p in reader.prompts if added(p)], "his added words were not read"
    assert not [p for p in reader.prompts if not added(p) and PARTS not in p and (
        words_asked(p) == "goal" or GOAL_READ in p or R.STATED_MARK in p)], "words that only grew read the goal as a new one"
    asked = [re.findall(r"^\d+\. (.*)$", p.split(RECHECK, 1)[1], re.M) for p in reader.prompts if RECHECK in p]
    assert asked == [[*was_open, "it checks the exit code"]], "decided in one call, what a pin decided before not among them"
    assert engine.open_l2_findings(ROOT) == []


@pytest.mark.parametrize("draft", [True, False], ids=["held draft", "live review"])
def test_a_record_older_than_the_whole_reading_is_read_once_over_an_old_text(monkeypatch, draft):
    """`k`'s record as written before the whole reading was kept — its open list only — over the goal re-authored."""
    model = Model(stated=lambda o: False)
    e = _node_with_its_goal_read(monkeypatch, model, NEW)
    rec = e.get_critique(K)
    for k in ("goal_obligations", "goal_read", "goal_reading"):
        rec.pop(k, None)
    assert OWED in _open(rec)
    e._storage.store_critique(K, json.dumps(rec))
    rec = _reviewed(e, model, draft)
    assert OWED not in _open(rec) and [g for g in rec.get("ended") or () if g.get("obligation") == OWED],         "an older record's obligation of a text that is gone held the split open"
    assert rec["goal_text"] == NEW
    model.goal_reads.clear()
    TL.review_decomposition(e, "k", draft=draft)
    assert model.goal_reads == [], "read once, the goal was read again"
    e.stop()
