"""The person's `not_demanded` answer to an undecided obligation is his judgment of the text it was read from — the
node's goal (his words where he sets it, else its description) and scope, and for a part's obligation the part's goal
and scope with his words above the split. It carries that text (`text`, stamped from the review it answered) and rests
on one rule (`review._moved`): it stands while that text does — over a rewrite of any criterion, a re-split, a round
silent on it, his words that only add, wherever they land among his others (§12.10: a question stands on the fields it
concerns; §2.2, FM-1.f: criteria are written for the goal, never what it demands) — and goes with that text rewritten,
or where his words added since it was given state it (his demand is never counted answered), on every path: the split
as it stands, an act held, an act withdrawn and the next one held. The record says why (`answers_lapsed`), and
wherever the finding is named open again — get_review, the review's own reply, the held act's refusal and step, the
live step — it reads «re-asked because …», kept round after round until he answers again. His words added since an
answer are read for it once, also where the round reads no goal (a split reviewed as it stands). An answer recorded
before answers carried their text takes it from the record it stood on (`review.text_on`). An answer naming deciders
(decided_by) goes with them.

RED on main (50171977): an answer rested on every decider (re-asked over a criteria rewrite and a re-split; dev graph,
12-08), and one that went left no record of why. RED on 9cc17d94 (each answer resting on its round's reading): words
said at a seam landing among his others read as a rewrite; an act withdrawn left its answer no reading, and it stood
over its text rewritten; review_decomposition's reply never said why a finding was back.

CONTROL (each red): drop the not_demanded branch of `review._moved` → the rewrite and re-split tests; compare words by
prefix in `review._moved` → the seam tests; drop the stamp at the answer (`review.finding_about`) → the
withdrawn-act test; `_answers_read` reporting nothing → the restating tests; `asked_again` dropped from a door → that
door's assertion; the rests_on refusal dropped → its test; take every kind by its text in `review._moved` → the
decided_by test; `runner._with_goal_answers` skipped → the live-split demand test; the carry of `answers_lapsed`
dropped → that test and the decided_by one; `review._heard_through` dropped → the read-once test; `review.text_on`
naming nothing → the older-answer tests; the answer stamped from the round's `texts` alone (`review.finding_about`)
→ the no-goal-round test."""
import dataclasses
import json
import re

import pytest

import gfso.critic.runner as R
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.graph.review import asked_again, draft_record_key
from gfso.core.types import AgentId, TaskId
from gfso.engine.validation import DraftUnreviewed
from tests.support import numbered_words, words_asked, words_read
from tests.test_a_split_is_admitted_over_its_answered_review import Checker, _two
from tests.test_l2_converges import (FIRST, GOAL, PARTS, ROOT, Reader, _decompose, _gate_on,  # noqa: F401
                                     _kid, _review, _round, engine)

O, P = "work proceeds under the new criteria", "[k1] it logs its errors"
KEY = f"undecided: (go1.1) {O}"          # …O is read from the one sentence of his words at the go
WORDS = "Of course under the new criteria, as agreed"
GOAL_READ = "Name every obligation of the GOAL"
WHY = "his words set the criteria apart from what the result is asked to do"
K1 = TaskId("k1")


class Person(Reader):
    """The checker port, `goal` answering each reading of a node's own goal."""

    def __init__(self, goal=(O,), decide=(FIRST,), **k):
        super().__init__(GOAL, decide, **k)
        self.goal = list(goal)

    def complete(self, prompt, context=None, **kw):
        """A reading of the node's own goal answered by `goal`, of his added words by `added`; anything else as `Reader`
        answers it."""
        if asked := words_asked(prompt):
            self.prompts.append(prompt)
            self.calls.append({"cost_usd": 0.0})
            said = numbered_words(prompt).values()        # …O by the sentence that states it, where it is read again
            return json.dumps(words_read(prompt, [{"obligation": o, "admits": "it breaks", **({"sentence": WORDS} if WORDS in said else {})}
                                                  for o in self.goal]
                                         if asked == "goal" else [g for g in (self.added or {}).get("gaps", ()) if "part" not in g]))
        if GOAL_READ in prompt and PARTS not in prompt and R.STATED_MARK not in prompt:
            self.calls.append({"cost_usd": 0.0})
            return json.dumps({"gaps": [{"obligation": o, "admits": "it breaks"} for o in self.goal]})
        return super().complete(prompt, context, **kw)


def _record(e, node, draft=False):
    return (e.drafts_review(node) if draft else json.loads(e._storage.get_critique(node))) or {}


def _lapsed(e, key, node=ROOT, draft=False):
    """Why the answer to `key` went, as the record says — None where none went."""
    return ((_record(e, node, draft).get("answers_lapsed") or {}).get(key) or {}).get("moved")


def _rewrite(e, node, **spec):
    if node == ROOT and "description" in spec:      # …where he sets the goal, its text is the last he said
        e.mint(node, "goal", spec["description"])
    t = e.graph.get_task(node)
    e._graph.save_task(dataclasses.replace(t, spec=dataclasses.replace(t.spec, **spec)))


# === the root's own goal, over its split k1 + k2 ===

def _goal(e, node=ROOT, **k):
    """A round reading `node`'s own goal: does his answer to O still stand?"""
    R.review_decomposition(e, node, Person(**k), read=R._root_reading)
    return KEY in (_record(e, node).get("disputes") or {})


def _answered(e, monkeypatch, say=None, **k):
    """His words over the root, its split k1 + k2, the root's goal read to owe O, and his answer to it — `k`,
    not_demanded quoting his words by default."""
    _two(e, monkeypatch)
    (say or (lambda: e.hear(ROOT, "go", WORDS)))()
    # …the root's goal was read when it was posed: O is read from his words heard since the split's round
    R.review_decomposition(e, ROOT, Person(witness=[], added={"gaps": [{"obligation": O, "admits": "x"}]}),
                           read=R._root_reading)
    answer = lambda: e.dispute_review_finding(ROOT, KEY, WHY, AgentId("user"),
                                              **(k or {"kind": "not_demanded", "cites": WORDS}))
    if k:       # …decided_by is first a claim its witness hears, then his word held against what it found
        answer()
        R.review_decomposition(e, ROOT, Person(witness=[]), read=R._root_reading)
    answer()
    assert _record(e, ROOT)["disputes"][KEY]["kind"] == (k or {}).get("kind", "not_demanded")


def _act(e, monkeypatch, act):
    """A re-admission of the root's split by `act`, over its review."""
    with pytest.raises(DraftUnreviewed):
        act(e)
    _review(e, monkeypatch, Checker())
    e.land_a_draft(ROOT)
    e.wait_idle()


def _criteria_rewritten(e):
    T.decompose(e, "root", [{**_kid("part 1", "c1b"), "assignee": "user"}], agent="user")


def _re_split(e):
    T.decompose(e, "root", [{**_kid("part 3"), "task_id": "k3", "assignee": "user"}], drops=["k1", "k2"], agent="user")


@pytest.mark.parametrize("act", [_criteria_rewritten, _re_split])
def test_it_stands_over_a_rewrite_of_any_criterion_and_a_re_split(engine, monkeypatch, act):
    """The measured case (12-08): the decomposer's rewrite of other children's criteria, or a re-split, leaves it."""
    _answered(engine, monkeypatch)
    deciders = R._deciders(engine, engine.graph.get_task(ROOT))
    _act(engine, monkeypatch, act)
    assert R._deciders(engine, engine.graph.get_task(ROOT)) != deciders
    assert _goal(engine), "the person was asked again about his unchanged words"


def test_it_stands_over_rounds_silent_on_it(engine, monkeypatch):
    """A round that names no such finding is no change to its text."""
    _answered(engine, monkeypatch)
    R.review_decomposition(engine, ROOT, Person(goal=()), read=R._root_reading)
    assert _goal(engine) and _goal(engine)
    assert _lapsed(engine, KEY) is None


@pytest.mark.parametrize("spec, why", [({"description": "the goal, rewritten"}, "its goal was rewritten"),
                                       ({"scope": ["the docs"]}, "its scope was rewritten")])
def test_it_goes_with_the_goal_or_its_scope_rewritten_and_says_which(engine, monkeypatch, spec, why):
    """The text it judged rewritten: it goes, and the record names which part moved."""
    _answered(engine, monkeypatch)
    _rewrite(engine, ROOT, **spec)
    assert not _goal(engine, stated=lambda o: True), "his answer stood over the text it judged rewritten"
    assert _lapsed(engine, KEY) == [why]
    line = f"{KEY} — re-asked because {why}"
    assert T.get_review(engine, "root")["answers_lapsed"] == [line]


def test_his_words_that_only_add_leave_it(engine, monkeypatch):
    """His edit of the root's criteria from his page in solo/semi is heard as his words (`_the_persons_packet`)."""
    _answered(engine, monkeypatch)
    engine.hear(ROOT, "revise", "g1 now also checks the exit code")
    assert _goal(engine, added={"gaps": [{"obligation": "it checks the exit code", "admits": "x"}]})
    assert _lapsed(engine, KEY) is None


def test_his_new_words_stating_it_take_it_back_quoted(engine, monkeypatch):
    """His words added since state it: his demand is never counted answered, his words quoted."""
    _answered(engine, monkeypatch)
    engine.hear(ROOT, "revise", "and work must proceed under the new criteria, I demand it")
    assert not _goal(engine, added={"gaps": [{"obligation": O, "admits": "x"}]})
    assert _lapsed(engine, KEY) == [
        "his new words «and work must proceed under the new criteria, I demand it» state it"]


def test_an_answer_naming_deciders_goes_with_one_rewritten(engine, monkeypatch):
    """decided_by rests on the criteria it names, not on the text: one rewritten, it goes, asked again with why — at
    the act that rewrites it, whose admission the goal's finding, open again, holds (§11.5)."""
    _answered(engine, monkeypatch, kind="decided_by", decided_by=["c1"])
    with pytest.raises(DraftUnreviewed):
        _criteria_rewritten(engine)                     # …k1's c1 rewritten as c1b: the one it names is gone
    _review(engine, monkeypatch, Checker())
    assert KEY not in (_record(engine, ROOT, draft=True).get("disputes") or {})
    assert KEY in engine.open_l2_findings(ROOT, draft=True)
    assert _lapsed(engine, KEY, draft=True), "it went with no word of why"
    with pytest.raises(DraftUnreviewed, match="re-asked because"):
        engine.land_a_draft(ROOT)


def test_a_not_demanded_answer_rests_on_no_child(engine, monkeypatch):
    """rests_on narrows to children, and a not_demanded answer rests on none: refused."""
    _answered(engine, monkeypatch)
    _rewrite(engine, ROOT, description="the goal, rewritten")
    R.review_decomposition(engine, ROOT, Person(witness=[], stated=lambda o: True), read=R._root_reading)
    with pytest.raises(ValueError, match="rests on no child"):
        engine.dispute_review_finding(ROOT, KEY, WHY, AgentId("user"), kind="not_demanded",
                                      cites=WORDS, rests_on=["k1"])


# === a part's obligation: the split held for its review ===

def _part(e, monkeypatch, kid=None):
    assert "undecided: " + P in _round(e, monkeypatch, kid or _kid(), Person())
    T.dispute_finding(e, "root", "undecided: " + P, WHY, agent="user", kind="not_demanded", cites="the goal",
                      draft=True)


def _again(e, monkeypatch, **k):
    """The held split reviewed again as it stands: its open findings."""
    _review(e, monkeypatch, Person(**k))
    return e.open_l2_findings(ROOT, draft=True)


def test_a_parts_answer_stands_over_its_criteria_rewritten(engine, monkeypatch):
    """A part's answer over its own criteria rewritten."""
    _part(engine, monkeypatch)
    assert "undecided: " + P not in _round(engine, monkeypatch, _kid("part 1", "c1b"), Person())


@pytest.mark.parametrize("act", ["revise", "go"])
def test_his_criteria_edit_on_the_part_leaves_it(engine, monkeypatch, act):
    """His edit of a part's criteria, from his page or in his words, is heard on the part
    (`Engine._the_persons_packet`): no word of the text the part is read from."""
    _part(engine, monkeypatch)
    engine.hear(K1, act, "c1 now checks every error is logged")
    assert "undecided: " + P not in _again(engine, monkeypatch)
    assert _lapsed(engine, "undecided: " + P, draft=True) is None


def test_a_parts_answer_goes_with_its_own_goal_and_says_so(engine, monkeypatch):
    """A part's answer goes with its goal rewritten, saying so."""
    _part(engine, monkeypatch)
    assert "undecided: " + P in _round(engine, monkeypatch, _kid("part 1, rewritten"), Person(stated=lambda o: True))
    assert _lapsed(engine, "undecided: " + P, draft=True) == ["the part's goal was rewritten"]


def test_a_parts_answer_goes_with_its_scope_and_says_so(engine, monkeypatch):
    """A part's scope is no part of what its split's review reads (`review_read`): the split lands over the answered
    review, and the next review of the split reads the part's new text."""
    _part(engine, monkeypatch)
    kid = _kid()
    _decompose(engine, {**kid, "spec": {**kid["spec"], "scope": ["its docs"]}})
    R.review_decomposition(engine, ROOT, Person(stated=lambda o: True))
    assert "undecided: " + P in engine.open_l2_findings(ROOT)
    assert _lapsed(engine, "undecided: " + P) == ["the part's scope was rewritten"]


def test_his_words_above_the_split_that_only_add_leave_it(engine, monkeypatch):
    """Words appended above the split that add another duty leave a part's answer."""
    _part(engine, monkeypatch)
    engine.hear(ROOT, "revise", "and every part prints a summary")
    news = {"gaps": [{"part": "k1", "obligation": "it prints a summary", "admits": "x"}]}
    assert "undecided: " + P not in _again(engine, monkeypatch, added=news)
    assert _lapsed(engine, "undecided: " + P, draft=True) is None


def test_his_words_above_the_split_stating_it_take_it_back_quoted(engine, monkeypatch):
    """Words appended above the split that state it take a part's answer back."""
    _part(engine, monkeypatch)
    engine.hear(ROOT, "revise", "every part logs its errors, I demand it")
    news = {"gaps": [{"part": "k1", "obligation": "it logs its errors", "admits": "x"}]}
    assert "undecided: " + P in _again(engine, monkeypatch, added=news)
    assert _lapsed(engine, "undecided: " + P, draft=True) == ["his new words «every part logs its errors, I demand it» "
                                                               "state it"]


# === wherever its finding is named open again, he is told why ===

def test_the_held_act_says_why_he_is_asked_again(engine, monkeypatch):
    """Its refusal, get_review's draft_review, its step."""
    monkeypatch.setenv("GFSO_AGENT_ID", "user")
    _part(engine, monkeypatch)
    rewritten = _kid("part 1, rewritten")
    _round(engine, monkeypatch, rewritten, Person(stated=lambda o: True))
    why = f"undecided: {P} — re-asked because the part's goal was rewritten"
    with pytest.raises(DraftUnreviewed) as no:
        _decompose(engine, rewritten)
    assert why in str(no.value)
    assert T.get_review(engine, "root")["draft_review"]["answers_lapsed"] == [why]
    step = next(s for s in TL.next_steps(engine, actor="user")["steps"] if s.get("held"))
    assert why in step["directive"], step


def test_the_live_step_says_why_he_is_asked_again(engine, monkeypatch):
    """A split admitted before the plan gate was on, his own part held by it since: its CLOSE_GAPS step."""
    monkeypatch.setenv("GFSO_AGENT_ID", "user")
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    _decompose(engine, {**_kid(), "assignee": "user"})
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    R.review_decomposition(engine, ROOT, Person())
    T.dispute_finding(engine, "root", "undecided: " + P, WHY, agent="user", kind="not_demanded", cites="the goal")
    _rewrite(engine, K1, description="part 1, rewritten")
    R.review_decomposition(engine, ROOT, Person(stated=lambda o: True))
    step = next(s for s in TL.next_steps(engine, actor="user")["steps"] if s["task_id"] == "root")
    assert f"{P} — re-asked because the part's goal was rewritten" in step["directive"], step


def test_the_review_says_why_he_is_asked_again(engine, monkeypatch):
    """review_decomposition's own reply, where it names what is open."""
    _part(engine, monkeypatch)
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("part 1, rewritten"))
    out = _review(engine, monkeypatch, Person(stated=lambda o: True))
    why = f"undecided: {P} — re-asked because the part's goal was rewritten"
    assert out["answers_lapsed"] == [why]
    assert why in out["what_this_means"], out["what_this_means"]


# === his words said at a seam he issues land before his words above it, never only after them ===

SEAM = ["the goal", WORDS, "his words above the seam"]


def _at_the_seam(e, monkeypatch):
    """His words as `Engine.persons_words` gives them at a seam he issues: over the node, then above it."""
    words = list(SEAM)
    ids = {SEAM[0]: "goal1", SEAM[1]: "go1", SEAM[2]: "root/go1"}
    monkeypatch.setattr(type(e), "persons_words", lambda self, t: list(words))
    monkeypatch.setattr(type(e), "utterances_of", lambda self, t: [
        {"id": ids.get(w, "revise1"), "act": re.sub(r"\d", "", ids.get(w, "revise1").split("/")[-1]), "said": w, "at": 1}
        for w in words])
    return words


def test_his_words_said_at_the_seam_that_only_add_leave_a_parts_answer(engine, monkeypatch):
    """Words landing among his others that add another duty leave a part's answer."""
    words = _at_the_seam(engine, monkeypatch)
    _part(engine, monkeypatch)
    words.insert(2, "and every part prints a summary")
    news = {"gaps": [{"part": "k1", "obligation": "it prints a summary", "admits": "x"}]}
    assert "undecided: " + P not in _again(engine, monkeypatch, added=news)
    assert _lapsed(engine, "undecided: " + P, draft=True) is None


def test_his_words_said_at_the_seam_stating_it_take_a_parts_answer_back(engine, monkeypatch):
    """Words landing among his others that state it take a part's answer back, quoted."""
    words = _at_the_seam(engine, monkeypatch)
    _part(engine, monkeypatch)
    words.insert(2, "every part logs its errors, I demand it")
    news = {"gaps": [{"part": "k1", "obligation": "it logs its errors", "admits": "x"}]}
    assert "undecided: " + P in _again(engine, monkeypatch, added=news)
    assert _lapsed(engine, "undecided: " + P, draft=True) == ["his new words «every part logs its errors, I demand it» "
                                                               "state it"]


def test_his_words_said_at_the_seam_that_only_add_leave_a_goal_answer(engine, monkeypatch):
    """The same reading of grown words on the goal's answer."""
    words = _at_the_seam(engine, monkeypatch)
    words.remove(WORDS)
    _answered(engine, monkeypatch, say=lambda: words.insert(1, WORDS))
    words.insert(2, "g1 now also checks the exit code")
    assert _goal(engine, added={"gaps": [{"obligation": "it checks the exit code", "admits": "x"}]})
    assert _lapsed(engine, KEY) is None


# === an act withdrawn leaves its answers, each on the text it judged ===

def test_an_answer_an_act_withdrawn_left_goes_with_its_text_rewritten(engine, monkeypatch):
    """The answer left by a withdrawn act has no reading under it, and still goes with its text."""
    monkeypatch.setenv("GFSO_AGENT_ID", "user")
    _answered(engine, monkeypatch)
    with pytest.raises(DraftUnreviewed):
        T.edit_scope(engine, "root", ["the docs"], agent="user")
    _review(engine, monkeypatch, Person(stated=lambda o: True))
    assert KEY in engine.open_l2_findings(ROOT, draft=True)
    T.dispute_finding(engine, "root", KEY, WHY, agent="user", kind="not_demanded", cites=WORDS,
                      draft=True)
    engine.withdraw_a_draft(ROOT)
    with pytest.raises(DraftUnreviewed):
        T.edit_scope(engine, "root", ["the docs", "the website"], agent="user")
    _review(engine, monkeypatch, Person(stated=lambda o: True))
    assert KEY in engine.open_l2_findings(ROOT, draft=True), "his answer stood over its text rewritten"
    assert _lapsed(engine, KEY, draft=True) == ["its scope was rewritten"]


def test_an_answer_an_act_withdrawn_left_stands_over_the_next_acts_criteria(engine, monkeypatch):
    """…and stands over the next act's criteria rewritten."""
    monkeypatch.setenv("GFSO_AGENT_ID", "user")
    _part(engine, monkeypatch)
    engine.withdraw_a_draft(ROOT)
    assert "undecided: " + P not in _round(engine, monkeypatch, _kid("part 1", "c1b"), Person())


# === the split reviewed as it stands reads his words added over it for the goal's answer, once ===

DEMAND = "and work must proceed under the new criteria, I demand it"


def _live(e, **k):
    """The root's split reviewed as it stands: its open findings, and how many readings of his added words it made."""
    reader = Person(**k)
    R.review_decomposition(e, ROOT, reader)
    return e.open_l2_findings(ROOT), sum(words_asked(p) == "added" or "# THE PERSON'S NEW WORDS" in p
                                          for p in reader.prompts)


def test_his_words_stating_it_over_a_live_split_take_it_back(engine, monkeypatch):
    """Heard over the split as it stands, his new demand lapses the answer, his words quoted; the record keeps why
    round after round until he answers again."""
    _answered(engine, monkeypatch)
    engine.hear(ROOT, "revise", DEMAND)
    why = f"his new words «{DEMAND}» state it"
    for _ in range(2):
        _live(engine, added={"gaps": [{"obligation": O, "admits": "x"}]})
        assert KEY not in (_record(engine, ROOT).get("disputes") or {}), "his new demand stayed answered"
        assert asked_again(_record(engine, ROOT), [KEY]) == {
            KEY: f"{KEY} — re-asked because {why}"}
    engine.dispute_review_finding(ROOT, KEY, WHY, AgentId("user"), kind="not_demanded", cites=WORDS)
    _live(engine)
    assert _lapsed(engine, KEY) is None, "answered again, he was still told it was asked again"


def test_his_words_that_only_add_over_a_live_split_are_read_once(engine, monkeypatch):
    """Read once and found not to state it, his words are no longer new to the answer: the next round reads none."""
    _answered(engine, monkeypatch)
    engine.hear(ROOT, "revise", "g1 now also checks the exit code")
    news = {"gaps": [{"obligation": "it checks the exit code", "admits": "x"}]}
    # …what they add, the criteria as they stand decide; what he answered stays open
    decided = [{"decided": ["2"], "open": [{"n": "1", "admits": "no pin runs it", "kind": "unprobed_condition"}]}]
    left, reads = _live(engine, added=news, decide=decided)
    assert left == [] and reads, "his added words were not read"
    assert _live(engine, added=news, decide=decided) == ([], 0), "his words were read again for an answer they had been read for"
    assert _lapsed(engine, KEY) is None



# === an answer recorded before answers carried their text takes it from the record it stood on ===

def _old_shape(e):
    """The root's answer as recorded before answers carried their text."""
    rec = _record(e, ROOT)
    rec["disputes"][KEY].pop("text")
    e._storage.store_critique(ROOT, json.dumps(rec))


def test_an_older_answer_stands_over_a_rewrite_of_the_criteria(engine, monkeypatch):
    """The measured answer, older than this rule: the decomposer's next criteria rewrite must not lapse it."""
    _answered(engine, monkeypatch)
    _old_shape(engine)
    _act(engine, monkeypatch, _criteria_rewritten)
    assert _goal(engine), "an answer older than its stamp was asked again about unchanged words"
    assert _record(engine, ROOT)["disputes"][KEY].get("text"), "it was never stamped"


def test_an_older_answer_goes_with_its_goal_rewritten(engine, monkeypatch):
    """…and, stamped from the record it stood on, it goes with that text rewritten."""
    _answered(engine, monkeypatch)
    _old_shape(engine)
    _rewrite(engine, ROOT, description="the goal, rewritten")
    assert not _goal(engine, stated=lambda o: True)
    assert _lapsed(engine, KEY) == ["its goal was rewritten"]


def test_an_older_parts_answer_takes_its_text_from_its_parts_entry(engine, monkeypatch):
    """A part's entry keeps the words, goal and scope it was read under: the older answer stands over its criteria
    rewritten, and goes with its goal."""
    _part(engine, monkeypatch)
    at = engine.drafts.held(ROOT)
    rec = engine.drafts_review(ROOT)
    rec["disputes"]["undecided: " + P].pop("text")
    engine._storage.store_critique(TaskId(draft_record_key(at)), json.dumps(rec))
    assert "undecided: " + P not in _round(engine, monkeypatch, _kid("part 1", "c1b"), Person())
    assert "undecided: " + P in _round(engine, monkeypatch, _kid("part 1, rewritten"), Person(stated=lambda o: True))
    assert _lapsed(engine, "undecided: " + P, draft=True) == ["the part's goal was rewritten"]


def test_an_answer_given_over_a_round_that_read_no_goal_judged_what_was_read(engine, monkeypatch):
    """His words heard after the goal was last read, then his answer: it judged the text its finding was read from, not
    words no reading read — those are read for it at the next reading of his words (a split's round, which left them
    unread, now reads them)."""
    _two(engine, monkeypatch)
    engine.hear(ROOT, "go", WORDS)
    R.review_decomposition(engine, ROOT, Person(witness=[], added={"gaps": [{"obligation": O, "admits": "x"}]}),
                           read=R._root_reading)
    _live(engine)
    engine.hear(ROOT, "revise", DEMAND)
    engine.dispute_review_finding(ROOT, KEY, WHY, AgentId("user"), kind="not_demanded", cites=WORDS)
    assert not _goal(engine, added={"gaps": [{"obligation": O, "admits": "x"}]}), "his demand stood answered unread"
    assert _lapsed(engine, KEY) == [f"his new words «{DEMAND}» state it"]
