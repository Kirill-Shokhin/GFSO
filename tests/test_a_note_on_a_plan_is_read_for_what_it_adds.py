"""A customer's note on a plan is read for what it ADDS to the goal's demands on the result, the goal beside it: read as a
goal, «fix only this input, keep every other check» became duties no check of the work decides, and every note of a
live in_chat run came back NOT ANSWERED (haiku, 2026-11-17: undecided 0 → 2 → 5). Measured live on haiku after the
change: those notes read to none (2/2); a note adding `sub` to a regex engine read to its 2–3 duties (2/2).

A note is one more act of his over the goal, read by the one question asked of his words and once: the goal and the notes
before it stand beside it un-numbered, what of them is still demanded named apart, and a note that corrects an earlier
one replaces its sentence (`replaces`) — read together and anew each round, every note drew new votes."""
from __future__ import annotations

import json

from gfso.critic import runner
from tests.support import numbered_words, words_read

GOAL, FIRST, NOTE = "Write wc.py.", "It must print bytes.", "Fix only the combining input; keep every other check."


def _asked(rec=None, *notes, answer=None):
    """(the prompt, its context, the reading) of the words `notes` over the goal, read over `rec`."""
    said = {}

    class Port:
        def complete(self, prompt, context):
            said.update(prompt=prompt, context=context)
            return json.dumps(words_read(prompt) | (answer or {}))
    us = [{"id": "goal1", "act": "goal", "said": GOAL, "at": 0},
          *({"id": f"note{k}", "act": "note", "said": n, "at": k} for k, n in enumerate(notes, 1))]
    return said, runner._read_words(Port(), us, rec or {})


def _record(got) -> dict:
    return {"goal_read": True, "goal_text": GOAL, "goal_obligations": [], "goal_reading": runner._words_of(got)}


def test_a_note_is_read_beside_its_goal_for_what_it_adds_and_a_goal_alone_as_before():
    alone, goal = _asked()
    assert list(numbered_words(alone["prompt"]).values()) == [GOAL] and "note1" not in alone["prompt"]
    noted, got = _asked(_record(goal), NOTE)
    assert list(numbered_words(noted["prompt"]).values()) == [NOTE], "the note alone is asked of"
    assert "\n" + GOAL in noted["prompt"] and "his note on the plan" in noted["prompt"], "the goal stands beside it"
    assert "A directive about the plan's own text" in noted["context"] and "is no demand on the result" in noted["context"]
    assert got["read"] == ["goal1", "note1"] and [s["votes"][0]["reads"] for s in got["sentences"]] == ["background"] * 2
    assert not runner._with_own_words(got, ()), "a directive about the plan is no demand"


def test_a_later_note_is_read_alone_and_replaces_what_it_corrects():
    demand = {"sentences": [{"n": "1", "reads": "demand", "why": ""}]}
    _, goal = _asked()
    _, first = _asked(_record(goal), FIRST, answer=demand)
    later = "It must print characters, not bytes."
    said, got = _asked(_record(first), FIRST, later, answer=demand | {
        "replaces": [{"n": "e1", "by": "1", "as": "replaced", "why": "characters instead"}]})
    assert list(numbered_words(said["prompt"]).values()) == [later], "the note before it is not read again"
    assert f"[e1] {FIRST}" in said["prompt"], "…and stands named among what he still asks"
    assert [g["obligation"] for g in runner._with_own_words(got, ())] == [later]
    assert [s.get("replaced_by", {}).get("by") for s in got["sentences"]] == [None, "note2.1", None]
