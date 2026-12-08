"""A part's obligations are read from the part's own sent text, the person's words only interpreting it.

A split answers jointly for its node's criteria (§2.4); each node carries its own claim (§4.3); what a part's goal
requires and no criterion of it writes is the part's FM-1.f (§8.3). Measured on the dev graph (12-08): a part's
obligations included its parent's goal, and lines of the reader's own instructions. Asked whether the part's text still
states a held finding, the question was shown the person's words above the split, the split's description and the
part's id beside the part's text — so it answered «yes» for the parent's goal, and stamped it onto the part's current
text, where it stood unasked from then on. And a withdrawn act's review seeded the next act's at the same slot: its
reading taken as the new act's.

- The question whether a part's text still states a finding is asked of that text alone, under a neutral label.
- A finding stamped by the earlier question (a stamp headed by the part's id) is asked again, once.
- The parts reading is sent no split description, and its discipline says the person's words over the split are the
  split's demand, not a part's: they only interpret a part's own goal.
- A finding whose text is a line of the reader's own instructions, not of the part's text, is no obligation: it is set
  aside on the record, listed; one the part's text carries half the words of is the part's own, reworded.
- A withdrawn act's review leaves its slot but the answers it carried.

CONTROL (each red on cf206099): the person's words or the split's description back in `_asked_of_its_text`'s question
→ the first test; old stamps compared as current (`OLD_STAMP` dropped from `_text_moved`) → the second; the split's
description back in `_parts_read`'s prompt, or the discipline line dropped → the third; `_echoes` → False, or an echo
dropped unlisted → the fourth; `Drafts.drop` leaving the review record whole → the withdrawn act's; `_echoes`' bound on
the part's own text back to «nearer the instructions» → the reworded sentence's; that bound lowered under 0.44 → the
last."""
import json
from pathlib import Path

import gfso.critic.runner as R
import gfso.tools as T
from gfso.core.graph.review import draft_record_key
from gfso.core.types import TaskId
from tests.test_an_obligation_leaves_with_the_text_it_was_read_from import (EXITS, KEY, LOGS, OLD, READ, YES,  # noqa: F401
                                                                            Decider, _ended, _first)
from tests.test_l2_converges import PARTS, ROOT, _gate_on, _kid, _record, _round, engine, ob  # noqa: F401

STATED = R.STATED_MARK
#: the parent's demand, said by the person above the split
PARENT = "Every part: it logs its errors."


class Shown(Decider):
    """The checker port whose question «still stated?» answers from what it is shown: yes where the obligation's words
    appear in the text above the listed findings — the parent's goal included, if it is shown —, every call's context
    kept."""

    def __init__(self, parts, **kw):
        super().__init__(parts, stated=lambda o: o.lower() in self.shown.lower(), **kw)
        self.shown, self.contexts = "", []

    def complete(self, prompt, context=None, **kw):
        self.contexts.append(context or "")
        if STATED in prompt:
            self.shown = prompt.split(STATED, 1)[0]
        return super().complete(prompt, context, **kw)


def _store(e, rec):
    e._storage.store_critique(TaskId(draft_record_key(e.drafts.held(ROOT))), json.dumps(rec))


def test_whether_a_parts_text_still_states_a_finding_is_asked_of_that_text_alone(engine, monkeypatch):
    engine.hear(ROOT, "go", PARENT)
    _first(engine, monkeypatch)
    r = Shown(EXITS)
    assert _round(engine, monkeypatch, _kid("part 1. It exits 0."), r) == [], \
        "the parent's demand, shown beside the part's text, was stamped onto it as the part's obligation"
    assert f"[k1] {LOGS}" in _ended(engine)
    asked = [p for p in r.prompts if STATED in p]
    assert asked and all(PARENT not in p and "the goal" not in p.split(STATED)[0] for p in asked), \
        "the question was shown the person's words or the split's description"
    assert all("k1" not in p and "## PART P1\npart 1. It exits 0." in p for p in asked), "the part's id was shown"


def test_a_finding_stamped_by_the_earlier_question_is_asked_again_once(engine, monkeypatch):
    _first(engine, monkeypatch)
    rec = _record(engine)
    rec["parts_obligations"][0]["open"][0]["read_from"] = f"## PART k1\n{OLD}"
    _store(engine, rec)
    r = Decider(READ, stated=YES)
    assert _round(engine, monkeypatch, _kid(OLD), r) == [KEY]
    assert len([p for p in r.prompts if STATED in p]) == 3, "a finding stamped by the earlier question was not asked"
    r = Decider(READ, stated=YES)
    assert _round(engine, monkeypatch, _kid(OLD), r) == [KEY]
    assert not [p for p in r.prompts if STATED in p], "asked again after its text answered it"


def test_the_parts_reading_is_sent_no_split_description_and_reads_the_person_as_interpreting(engine, monkeypatch):
    r = Shown(READ)
    _round(engine, monkeypatch, _kid(OLD), r)
    read = [p for p in r.prompts if PARTS in p]
    assert read and not [p for p in read if "# THE SPLIT OF" in p], "the split's own goal was sent as a source"
    system = (Path(R.__file__).parent / "prompts" / "parts.md").read_text(encoding="utf-8")
    assert "A part answers for its own goal." in system and "no obligation of that part" in system
    assert "## The discipline" in system and system in r.contexts


ECHOED = ["Name, for each part, every obligation of its goal, each with the result that would break it.",
          "`admits` names ONE result; alternatives («X, or Y») are two clauses, each with its own admits; one state "
          "named by a set of words is one result."]


def test_a_line_of_the_readers_own_instructions_is_no_obligation(engine, monkeypatch):
    _round(engine, monkeypatch, _kid(OLD), Decider({"gaps": READ["gaps"] + [ob(x) for x in ECHOED]}))
    parts = _record(engine)["parts_obligations"]
    listed = {g["obligation"] for p in parts for g in p["obligations"]}
    assert listed == {LOGS, "it exits 0"}, f"the reader's own instructions were listed as obligations: {listed}"
    aside = {g["obligation"] for p in parts for g in p.get("background") or () if g.get("echo")}
    assert aside == set(ECHOED), f"an echo set aside is not listed on the record: {aside}"


def test_a_line_the_parts_own_text_states_is_its_obligation(engine, monkeypatch):
    own = f"part 1. {ECHOED[0]}"
    _round(engine, monkeypatch, _kid(own), Decider({"gaps": [ob(ECHOED[0])]}))
    assert [g["obligation"] for g in _record(engine)["parts_obligations"][0]["obligations"]] == [ECHOED[0]]


def test_a_reworded_sentence_of_the_parts_own_text_is_its_obligation(engine, monkeypatch):
    # …the part's text carries 5 of the finding's 9 words, an instruction all 9
    _round(engine, monkeypatch, _kid("part 1. Each part names every obligation of its goal."),
           Decider({"gaps": [ob(ECHOED[0])]}))
    assert [g["obligation"] for g in _record(engine)["parts_obligations"][0]["obligations"]] == [ECHOED[0]], \
        "a rewording of the part's own sentence was dropped as the reader's echo"


def test_an_instruction_line_sharing_under_half_its_words_with_the_part_is_an_echo(engine, monkeypatch):
    # …the part's text carries 4 of the finding's 9 words: below the bound, the reader's line still
    _round(engine, monkeypatch, _kid("part 1. Every goal result is logged."), Decider({"gaps": [ob(ECHOED[0])]}))
    assert not _record(engine)["parts_obligations"][0]["obligations"], \
        "an instruction line the part's text carries under half of was listed as the part's obligation"


def test_a_withdrawn_acts_review_is_no_prior_beyond_its_answers(engine, monkeypatch):
    _first(engine, monkeypatch)
    T.dispute_finding(engine, "root", KEY, "contact decides it: the log is read at k1's validation", agent="user",
                      draft=True)
    engine.drafts.drop(engine.drafts.held(ROOT), "withdrawn by its author: nothing of it was issued", "user")
    assert _round(engine, monkeypatch, _kid(OLD), Decider(EXITS)) == [], \
        "the withdrawn act's reading was taken as the next act's"
    assert KEY in _record(engine)["disputes"], "the answer the withdrawn act carried was dropped"
