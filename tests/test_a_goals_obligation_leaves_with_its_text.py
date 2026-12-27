"""An obligation read from a node's own goal stands only while the text it was read from does.

Each obligation the goal was read to carry, open or decided, stands on its own `read_from` — the `goal_key` it was
read under —, the record's where it has none. Its text stands while the goal as it now is still holds it: the record's
text, its utterances all still there in order (words said since may land before older ones: at a seam the person
issues, his words over it come before his words above it), or any leading run of his words, the scope as it stands.
One whose text is gone is asked of the goal as it now stands — the text its fresh reading reads —: a majority «no»
the fresh reading does not answer by restating it ends it, listed with why and dropped from the reading the record keeps; a unanimous «yes» stamps it with the
current text. Where the readings split or did not answer, or one ended, the goal is read afresh — as it is anyway where
it was rewritten —: one that reading still states comes back, or stays, under its key on the current text, the net for
a false «no»; one it does not keeps its own stamp, asked again, its unsettled rounds counted and named from the second
(a false «yes» among split readings had kept a removed sentence's obligation for good: haiku, «status on_hold» F,F,T).
Over a goal whose text stands, that reading is the net and nothing else. A record that held nothing of the goal's own
but its parts' findings is read afresh once (seven dev-graph roots: 19→0 obligations). An obligation of an unchanged
goal is held without being asked. Measured on five dev-graph directions (2026-12-07): history, hold and order
sentences removed from a goal left their obligations open beside the new reading, closable only by a pin or the
person's answer — no truthful lift (§12.16 (ii)) — and a part's finding already ended came back through the goal.

CONTROL (`runner._undecided_obligations`, `_goal_grew`, `_without_parts`, `_goal_record`, `critique_node` with `root`):
nothing asked (`moved` empty) → the rewrite, stale-stamp and decided tests; the leading runs dropped from what stands →
the prefix test; growth only as appended words → the seam test; the net dropped → both false-no tests; a goal whose
text stands taking the fresh reading's new ones → the stale-stamp test; decided ones not asked → the decided tests; an
unanswered one stamped with the current text → the failures test; ended ones kept in the reading the record keeps →
the record test; `_without_parts` keeping them → the part test; the split root's record from the flat list, not the
goal's own reading → the split-root test; one «yes» enough → the split-vote test (a majority «yes» kept); a split vote not sent to the net →
the split-restated test; a record stripped to nothing kept as read → the stripped-record test."""
import functools
import json
import re

import gfso.critic.runner as R
from gfso.core.graph.review import digest, goal_key
from gfso.critic.types import NodeCritique
from tests.support import numbered_words, words_asked, words_read
from tests.test_l2_converges import RECHECK, Reader
from tests.test_the_goal_reading_counts_the_split import engine, _root  # noqa: F401

LOGS, OLD, SORTS, KEEP = "it logs its errors", "the goal, with a sentence about logging since removed", "it sorts", \
    "it keeps its input"
YES, NO = (lambda o: True), (lambda o: False)
GOAL_READ = "Name every obligation of the GOAL"
WHY = "its text no longer states it: 3 of 3 readings and the fresh reading"


class Goal(Reader):
    """The checker port: `goal` answers each reading of the goal, every deciding call leaves all it is shown open, and
    `stated` answers whether the goal's text still states a held obligation."""

    def __init__(self, goal=(), stated=None, added=None):
        super().__init__(stated=stated, added=added)
        self.goal = list(goal)

    def complete(self, prompt, context=None, **kw):
        if asked := words_asked(prompt):
            self.prompts.append(prompt)
            self.calls.append({"cost_usd": 0.0})
            return json.dumps(words_read(prompt, [{"obligation": o, "admits": "it breaks"} for o in self.goal]
                                         if asked == "goal" else (self.added or {}).get("gaps", ())))
        if GOAL_READ in prompt and R.STATED_MARK not in prompt:
            self.prompts.append(prompt)
            self.calls.append({"cost_usd": 0.0})
            return json.dumps({"gaps": [{"obligation": o, "admits": "it breaks"} for o in self.goal]})
        if RECHECK in prompt:
            self.prompts.append(prompt)
            self.calls.append({"cost_usd": 0.0})
            listed = re.findall(r"^(\d+)\. ", prompt.split(RECHECK, 1)[1], re.M)
            return json.dumps({"decided": [], "open": [{"n": n, "admits": "no pin runs it", "kind": "unprobed_condition"}
                                                       for n in listed]})
        return super().complete(prompt, context, **kw)


def _prior(e, key, open_, closed=(), deciders=None, t=None, words=None):
    """`t`'s record (the root's): its goal read under `key` over the utterances `words` (by default those of the text
    the key names: `OLD`, or the goal's as now), `open_` open on it, `closed` decided."""
    t = t or _root(e)
    words = words or ([OLD] if key == _was(e) else R.utterances(e, t))
    e._graph._storage.store_critique(t.id, json.dumps({
        "goal_read": True, "goal_text": R.goal_of(e, t), "goal_key": key,
        "goal_obligations": [{"obligation": g["obligation"], "admits": "a"} for g in [*open_, *closed]],
        "deciders": R._deciders(e, t) if deciders is None else deciders,
        "goal_words": [digest(u) for u in words],
        "goal_scope": list(t.spec.scope),
        "goal_reading": {"read": [u["id"] for u in e.utterances_of(t) or () if u["said"] in words],
                         "open": [{"admits": "a", "carried": True, **g} for g in open_],
                         "closed": [{"admits": "a", **g} for g in closed]}}))


def _now(e):
    return goal_key(_root(e), R.goal_of(e, _root(e)))


def _was(e):
    return goal_key(_root(e), OLD)


def _asked(r):
    return [p for p in r.prompts if R.STATED_MARK in p]


def _read_afresh(r):
    return [p for p in r.prompts if words_asked(p) == "goal" or not words_asked(p) and GOAL_READ in p and R.STATED_MARK not in p]


def _read_added(r):
    return [p for p in r.prompts if words_asked(p) == "added"]


def _open(found):
    return {g["obligation"]: g for g in found}


def _names(gs):
    return [g["obligation"] for g in gs]


def _land(e, r, read=None):
    """One review round of the root as `review_decomposition` lands it; its stored record."""
    R.review_decomposition(e, _root(e).id, r, read=read or R._root_reading)
    return R._prior_review(e, _root(e))


# --- the criterion -----------------------------------------------------------------------------------------------------

def test_an_obligation_a_rewritten_goal_no_longer_states_ends_listed(engine):
    engine.hear(_root(engine).id, "go", "the person says errors matter")
    _prior(engine, _was(engine), [{"obligation": LOGS}])
    r = Goal([SORTS], stated=NO)
    found = R._undecided_obligations(engine, _root(engine), r)
    assert list(_open(found)) == [SORTS]
    assert {g["obligation"]: g["why"] for g in found.ended} == {LOGS: WHY}
    asked = _asked(r)
    assert len(asked) == 3 and all(LOGS in p and R.goal_of(engine, _root(engine)) in p for p in asked)
    assert all("the person says errors matter" in p for p in asked), "the question was not shown the person's words"


def test_one_the_new_text_still_states_stays_under_its_key_on_the_current_text(engine):
    _prior(engine, _was(engine), [{"obligation": LOGS}])
    found = R._undecided_obligations(engine, _root(engine), Goal([], stated=YES))
    assert _open(found)[LOGS]["read_from"] == _now(engine) and not found.ended


def test_an_obligation_of_an_unchanged_goal_is_held_unasked(engine):
    _prior(engine, _now(engine), [{"obligation": LOGS}])
    r = Goal([SORTS], stated=NO)
    found = R._undecided_obligations(engine, _root(engine), r)
    assert list(_open(found)) == [LOGS] and not found.ended
    assert not _asked(r) and not _read_afresh(r), "an obligation whose text stands was asked, or the goal read again"


def test_a_parts_finding_the_goal_holds_never_comes_back_through_it(engine):
    part = "[kid] it prints a summary"
    _prior(engine, _now(engine), [{"obligation": SORTS}, {"obligation": part}], closed=[{"obligation": "[aside] it"}],
           deciders=["gone@0"])
    r = Goal([])
    found = R._undecided_obligations(engine, _root(engine), r)
    assert list(_open(found)) == [SORTS] and _names(found.whole) == [SORTS] and not _read_afresh(r)
    assert [(g["obligation"], g["why"]) for g in found.ended] == [
        (part, "a part's finding, not the goal's: its part's own reading decides it")]
    assert not [p for p in r.prompts if RECHECK in p and "prints a summary" in p], "a part's finding was asked"


def test_a_split_roots_record_keeps_its_goals_own_reading_never_its_parts(engine, monkeypatch):
    part = {"part": "kid", "obligation": "[kid] it prints a summary", "admits": "a"}
    monkeypatch.setattr(R, "_split_reading", lambda e, n, llm=None: NodeCritique(
        str(n), gate_passed=True, semantic_covered=False, undecided_obligations=(part,), parts_read=True,
        parts_obligations=({"part": "kid", "open": [part]},)))
    rec = _land(engine, Goal([SORTS, KEEP]), read=functools.partial(R.critique_node, root=True))
    assert _names(rec["goal_obligations"]) == [SORTS, KEEP], "the goal's record took a part's finding as its own"
    assert "goal_whole" not in rec


# --- the critic's findings ---------------------------------------------------------------------------------------------

def test_1_a_false_no_on_a_rewrite_is_returned_under_its_key_and_kept_on_record(engine):
    _prior(engine, _was(engine), [{"obligation": LOGS, "witnessed": "its trail"}])
    r = Goal([LOGS, SORTS], stated=NO)
    found = R._undecided_obligations(engine, _root(engine), r)
    assert not found.ended, "a false «no» the fresh reading caught stayed listed as ended"
    assert _open(found)[LOGS]["witnessed"] == "its trail", "returned, it lost its key and what it carried"
    assert _names(found.whole) == [LOGS, SORTS], "returned, it dropped from the record"


def test_2_a_rewrite_asks_what_was_decided_with_what_was_open(engine):
    _prior(engine, _was(engine), [{"obligation": LOGS}], closed=[{"obligation": SORTS}, {"obligation": KEEP}])
    r = Goal([], stated=lambda o: o != KEEP)
    found = R._undecided_obligations(engine, _root(engine), r)
    assert _asked(r) and all(SORTS in p and KEEP in p for p in _asked(r)), "a decided obligation was not asked"
    assert _names(found.whole) == [LOGS, SORTS], "a decided obligation the new text states was dropped, or one it no " \
                                                 "longer states kept"
    assert _names(found.closed_before) == [SORTS]
    assert [(g["obligation"], g["why"]) for g in found.ended] == [(KEEP, WHY)]


def test_3_words_said_before_older_ones_only_grew_the_goal(engine, monkeypatch):
    words = ["goal", "over the seam", "above it"]
    ids = {"goal": "goal1", "over the seam": "go1", "said at the seam since": "go2", "above it": "root/go1"}
    monkeypatch.setattr(engine, "persons_words", lambda t: list(words))
    monkeypatch.setattr(engine, "utterances_of", lambda t: [
        {"id": ids[w], "act": "goal" if w == "goal" else "go", "said": w, "at": 1} for w in words])
    _prior(engine, _now(engine), [{"obligation": LOGS}], closed=[{"obligation": SORTS}])
    words.insert(2, "said at the seam since")
    r = Goal([KEEP], stated=NO, added={"gaps": [{"obligation": "it says so", "admits": "b"}]})
    found = R._undecided_obligations(engine, _root(engine), r)
    assert not _asked(r) and not _read_afresh(r), "words that only grew were taken for a rewrite"
    notes = _read_added(r)
    assert notes and all(list(numbered_words(p).values()) == ["said at the seam since"] and "\nabove it" in p
                         for p in notes), "the added words were not read for what they add"
    assert list(_open(found)) == [LOGS, "it says so"] and _names(found.whole) == [LOGS, SORTS, "it says so"]


def test_4_a_stale_stamp_on_an_unchanged_goal_lets_in_only_what_it_returns(engine):
    _prior(engine, _now(engine), [{"obligation": LOGS, "read_from": _was(engine)}, {"obligation": KEEP,
                                                                                    "read_from": _was(engine)}])
    r = Goal([KEEP, SORTS], stated=NO)
    found = R._undecided_obligations(engine, _root(engine), r)
    assert _read_afresh(r), "a «no» ended one with no net under it"
    assert list(_open(found)) == [KEEP], "the fresh reading entered a goal whose text stands"
    assert _names(found.ended) == [LOGS] and _names(found.whole) == [KEEP]


# --- the earlier rounds' findings --------------------------------------------------------------------------------------

def test_one_read_before_the_persons_words_grew_stands_on_the_grown_goal(engine):
    engine.hear(_root(engine).id, "go", "and it prints a summary")
    _prior(engine, _now(engine), [{"obligation": LOGS, "read_from": goal_key(_root(engine), "goal")}])
    r = Goal([SORTS], stated=NO)
    found = R._undecided_obligations(engine, _root(engine), r)
    assert list(_open(found)) == [LOGS] and not found.ended and _open(found)[LOGS]["read_from"] == _now(engine)
    assert not _asked(r) and not _read_afresh(r), "a stamp of a leading run of his words was taken for a rewrite"


def test_words_that_grew_ask_what_moved_and_drop_nothing_decided(engine):
    _prior(engine, goal_key(_root(engine), "goal"), [{"obligation": LOGS, "read_from": _was(engine)},
                                                     {"obligation": KEEP}], closed=[{"obligation": SORTS}])
    engine.hear(_root(engine).id, "go", "and it prints a summary")
    r = Goal([], stated=NO)
    found = R._undecided_obligations(engine, _root(engine), r)
    assert _names(found.ended) == [LOGS] and list(_open(found)) == [KEEP]
    assert _names(found.closed_before) == [SORTS] and _names(found.whole) == [KEEP, SORTS]
    assert _read_added(r), "the grown goal was not read for its added words"


def test_a_false_no_where_the_words_grew_is_returned_by_a_fresh_reading(engine):
    _prior(engine, goal_key(_root(engine), "goal"), [{"obligation": LOGS, "read_from": _was(engine)}],
           closed=[{"obligation": SORTS}])
    engine.hear(_root(engine).id, "go", "and it prints a summary")
    found = R._undecided_obligations(engine, _root(engine), Goal([LOGS, "it does something else"], stated=NO))
    assert list(_open(found)) == [LOGS] and not found.ended, "only what it states comes back, and nothing ends"
    assert _names(found.whole) == [LOGS, SORTS]


def test_one_no_among_failed_readings_keeps_it_on_its_own_text(engine):
    def down(o):
        raise RuntimeError("the provider is down")
    _prior(engine, _was(engine), [{"obligation": LOGS}], closed=[{"obligation": SORTS}])
    said = iter([NO, NO, down, down, down, down])
    found = R._undecided_obligations(engine, _root(engine), Goal([], stated=lambda o: next(said)(o)))
    assert _open(found)[LOGS]["read_from"] == _was(engine) and not found.ended
    assert {g["obligation"]: g.get("read_from") for g in found.whole}[SORTS] == _was(engine)


def test_one_ended_leaves_the_record_and_a_decider_changing_does_not_reopen_it(engine):
    _prior(engine, _now(engine), [{"obligation": LOGS, "read_from": _was(engine)}], closed=[{"obligation": SORTS}])
    rec = _land(engine, Goal([], stated=NO))
    assert _names(rec["ended"]) == [LOGS] and _names(rec["goal_obligations"]) == [SORTS]
    engine._graph._storage.store_critique(_root(engine).id, json.dumps({**rec, "deciders": ["gone@0"]}))
    r = Goal([], stated=NO)
    rec = _land(engine, r)
    assert _names(rec["undecided_obligations"]) == [SORTS], "a decider changing asked the decided ones, and only them"
    assert not [p for p in r.prompts if RECHECK in p and LOGS in p], "an ended obligation was asked again"


def test_a_record_carries_a_stamp_only_where_it_is_not_the_goals_now(engine):
    rec = R._goal_record(engine, _root(engine), (), None, ({"obligation": LOGS, "read_from": _now(engine)},
                                                          {"obligation": SORTS, "read_from": _was(engine)}))
    assert rec["goal_obligations"] == [{"obligation": LOGS, "admits": ""},
                                       {"obligation": SORTS, "admits": "", "read_from": _was(engine)}]


def test_the_critique_carries_what_ended_on_the_goal(engine):
    _prior(engine, _was(engine), [{"obligation": LOGS}])
    c = R._root_reading(engine, _root(engine).id, Goal([SORTS], stated=NO))
    assert _names(c.ended) == [LOGS] and _names(c.goal_whole) == [SORTS]


# --- the second critic's findings --------------------------------------------------------------------------------------

def test_a_split_vote_keeps_its_old_stamp_asked_again_and_named_from_the_second_round(engine):
    _prior(engine, _now(engine), [{"obligation": LOGS, "read_from": _was(engine)}])
    votes = iter([True, True, False, True, False, True])
    r = Goal([SORTS], stated=lambda o: next(votes))
    rec = _land(engine, r)
    held = _open(rec["goal_reading"]["open"])[LOGS]
    assert held["read_from"] == _was(engine) and held["unsettled"] == 1 and not rec["ended"], "a majority «yes» settled it"
    rec = _land(engine, r)
    held = _open(rec["goal_reading"]["open"])[LOGS]
    assert len(_asked(r)) == 6 and held["read_from"] == _was(engine) and held["unsettled"] == 2
    assert f"[asked again — the readings split 2 rounds on whether the text it was read from still states it; it ends " \
           f"where most readings say no and the fresh reading does not restate it] {LOGS}" in rec["semantic_findings"]


def test_a_majority_no_the_fresh_reading_does_not_restate_ends_it(engine):
    _prior(engine, _was(engine), [{"obligation": LOGS}])
    votes = iter([False, True, False])
    found = R._undecided_obligations(engine, _root(engine), Goal([SORTS], stated=lambda o: next(votes)))
    assert list(_open(found)) == [SORTS], "one «yes» of three held a removed sentence's obligation open"
    assert {g["obligation"]: g["why"] for g in found.ended} == {
        LOGS: "its text no longer states it: 2 of 3 readings and the fresh reading"}


def test_a_split_vote_the_fresh_reading_restates_is_stamped_with_the_current_text(engine):
    _prior(engine, _now(engine), [{"obligation": LOGS, "read_from": _was(engine), "unsettled": 1}])
    votes = iter([False, True, False])
    r = Goal([LOGS, SORTS], stated=lambda o: next(votes))
    found = R._undecided_obligations(engine, _root(engine), r)
    assert _read_afresh(r), "a split vote was not sent to the fresh reading"
    assert _open(found)[LOGS]["read_from"] == _now(engine) and "unsettled" not in _open(found)[LOGS]
    assert list(_open(found)) == [LOGS], "the fresh reading entered a goal whose text stands"


def test_a_record_holding_only_its_parts_findings_reads_the_goal_afresh(engine):
    part = "[kid] it prints a summary"
    _prior(engine, _now(engine), [{"obligation": part}])
    r = Goal([SORTS, KEEP])
    found = R._undecided_obligations(engine, _root(engine), r)
    assert _read_afresh(r), "a goal stripped to nothing of its own was never read again"
    assert _names(found.whole) == [SORTS, KEEP] and _names(found.ended) == [part]


def test_the_question_reads_the_goal_its_fresh_reading_reads(engine):
    kid = engine.graph.get_task(engine.graph.get_children(_root(engine).id)[0].id)
    engine.hear(_root(engine).id, "go", "the person says errors matter")
    _prior(engine, goal_key(kid, OLD), [{"obligation": LOGS}], t=kid, words=[OLD])
    r = Goal([], stated=NO)
    R._undecided_obligations(engine, kid, r)
    asked, read = _asked(r), _read_afresh(r)
    assert asked and read and all(kid.spec.description in p and "errors matter" not in p for p in asked + read)
