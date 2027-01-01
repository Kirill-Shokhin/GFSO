"""Level 2 converges: a round that changes only a part's criteria names nothing new, and what it gates is what a finite
pin could decide (scratchpad/devgraph/l2_converge_design_1205.md, measured in l2_convergence_1205.md).

- C1: a part keeps its reading while its goal stands. A criteria edit re-checks the list on record and never re-reads
  the goal; a goal edit re-reads it, and an open finding stands while the new text states it: one every reading of
  it says the text no longer does ends, listed (tests/test_an_obligation_leaves_with_the_text_it_was_read_from.py).
- C2: a finding says its kind. `unprobed_condition` gates. `further_instance` is residue read at contact (A1(ii),
  Lemma 1, §9.9) and gates nothing. A finding with no kind gates, and one already open leaves only by being decided,
  never by a relabel.
- C3: `background` obliges nothing, and is listed.
- C5: an answer to a part's obligation carries over a criteria-only round.
- I1: a round that did not measure writes nothing of the reading: the record is carried as one value.
- Closing a held finding: tests/test_a_held_finding_closes_by_a_judge_of_its_own.py.
- I3: nothing leaves the gate unlisted: residue stands on the record while its part's reading does.
- EXPLORE is the issuer's answer (§9.9), by a dispute: the machine files none.

CONTROL (each red):
- C1: drop the re-check branch in `runner._parts_undecided` (read every moved part afresh) → the first two tests.
- C2: `runner.gates` → True → the residue test; take the re-check's kind for an open one → the relabel test.
- C3: route `background` to residue, or drop it unlisted (`_beside` without it) → its tests.
- C5 rides on C1.
- A deciding call with no answer: drop the `rechecked is False` return in `_parts_undecided` → its test.
- A round that read nothing: compare against the record's `read` instead of each part's own entry → its test.
- An open finding across a fresh reading of a standing goal: drop the `stood` fold → its test; take `stood` from a
  record whose parts were not read (M6) → `test_m6_…`.
- I1: drop the carry of `_before` on an unmeasured round in `review_decomposition` → the silent-round tests.
- I3: carry no residue over a grown part (`same | grew` → `same`) → its test.
- M8: compare deciders monotonically in `review.carried_findings` → the added-pin test."""
import json
import re

import pytest

import gfso.critic.runner as R
import gfso.tools as T
from gfso.core.graph.review import draft_record_key
from gfso.core.types import TaskId
from gfso.engine.validation import DraftUnreviewed
from tests.support import criterion, on_lines
from tests.test_a_split_is_admitted_over_its_answered_review import (Checker, RISKS, ROOT, _decompose, _review,  # noqa: F401
                                                                     engine, _gate_on)

PARTS, RECHECK = "# ITS PARTS", "AS ITS READING NAMED THEM"


def _kid(desc="part 1", *crit):
    return {"task_id": "k1", "assignee": "bob", "covers": ["g1", "g2"],
            "spec": {"description": desc, "accepted_risks": RISKS, "criteria": [criterion(c) for c in crit or ("c1",)]}}


WITNESS, CLAUSES, STATED = R.WITNESS_MARK, R.CLAUSES_MARK, R.STATED_MARK


def _numbered(prompt, mark):
    """How many numbered lines follow `mark` in `prompt`."""
    return len(re.findall(r"^\d+\. ", prompt.split(mark, 1)[1], re.M))


class Reader(Checker):
    """The checker port: `parts` answers each goal-alone reading of the parts, `decide` each deciding call in turn (the
    last repeats), told of the obligations by their place and answered on their lines (`on_lines`), `extra` the plan's criteria by name; `witness` names, for each result, the checks it fails — by
    default every check shown (the falsifier refused) —; `added` answers a reading of the person's added words;
    `stated(obligation)` whether a rewritten part's new text still states a held finding — by default no answer."""

    def __init__(self, parts=None, decide=(), extra=None, witness=None, added=None, stated=None):
        super().__init__()
        self.parts, self.decide, self.extra, self.prompts = parts or {"gaps": []}, list(decide), extra or {}, []
        self.witness, self.added, self.stated = witness, added, stated

    def complete(self, prompt, context=None, **kw):
        self.prompts.append(prompt)
        if STATED in prompt and self.stated is not None:
            self.calls.append({"cost_usd": 0.0})
            listed = re.findall(r"^(\d+)\. \[[\w.-]+\] (.*)$", prompt.split(STATED, 1)[1], re.M)
            return json.dumps({"items": [{"n": n, "states": self.stated(o)} for n, o in listed]})
        if WITNESS in prompt:
            self.calls.append({"cost_usd": 0.0})
            shown = re.findall(r"^- ((?:\[[\w.-]+\] )?[\w.-]+):", prompt.split(WITNESS, 1)[0], re.M)
            fails = lambda i: shown if self.witness is None else self.witness(i) if callable(self.witness) else self.witness
            return json.dumps({"results": [{"n": str(i + 1), "fails": list(fails(i)), "clause": "its command"}
                                           for i in range(_numbered(prompt, WITNESS))]})
        if CLAUSES in prompt:       # …an obligation's, never a criterion's own words: theirs have a test of their own
            self.calls.append({"cost_usd": 0.0})
            listed = re.findall(r"^(\d+)\. .* it is broken by: (.*)$", prompt.split(CLAUSES, 1)[1], re.M)
            return json.dumps({"items": [{"n": n, "clauses": [  # …each clause it is given owed one of its own
                {"clause": f"the whole of {k}", "admits": f"it breaks {k}", "of": k} for k in re.findall(r"\((\d+)\) ", said)]
                or [{"clause": "the whole", "admits": "it breaks"}]} for n, said in listed]})
        if "# THE PERSON'S NEW WORDS" in prompt or "CUSTOMER'S NOTES" in prompt:
            self.calls.append({"cost_usd": 0.0})
            return json.dumps(self.added or {"gaps": []})
        if PARTS in prompt:
            self.calls.append({"cost_usd": 0.0})
            return json.dumps(self.parts)
        if RECHECK in prompt and self.decide:
            self.calls.append({"cost_usd": 0.0})
            return json.dumps(on_lines(prompt, self.decide.pop(0) if len(self.decide) > 1 else self.decide[0]))
        if "Assess EVERY parent criterion" in prompt and self.extra:
            self.calls.append({"cost_usd": 0.0})
            return json.dumps({"criteria": [{"criterion": n, "why": "read", **self.extra.get(n, {"verdict": "sufficient"})}
                                            for n in ("g1", "g2")], "conflicts": []})
        return super().complete(prompt, context, **kw)


def ob(obligation, kind=None, part="k1"):
    return {"part": part, "obligation": obligation, "admits": "a result that breaks it", **({"kind": kind} if kind else {})}


def still(*open_, decided=()):
    return {"decided": list(decided), "open": [{"n": n, "admits": "no pin runs it", **({"kind": k} if k else {})}
                                                for n, k in open_]}


def _round(e, monkeypatch, kid, reader):
    with pytest.raises(DraftUnreviewed):
        _decompose(e, kid)
    _review(e, monkeypatch, reader)
    return e.open_l2_findings(ROOT, draft=True)


def _record(e):
    return e.drafts_review(ROOT)


GOAL = {"gaps": [ob("it logs its errors"), ob("it exits 0")]}
REWORDED = {"gaps": [ob("it logs its errors in general, under every route")]}
FIRST = still(("1", "unprobed_condition"), decided=["2"])


def _first(e, monkeypatch):
    assert _round(e, monkeypatch, _kid(), Reader(GOAL, [FIRST])) == ["undecided: [k1] it logs its errors"]


def test_a_criteria_only_round_names_nothing_new(engine, monkeypatch):
    _first(engine, monkeypatch)
    r = Reader(REWORDED, [still(("1", "unprobed_condition"))])
    assert _round(engine, monkeypatch, _kid("part 1", "c1", "c1b"), r) == ["undecided: [k1] it logs its errors"]
    assert not [p for p in r.prompts if PARTS in p], "the part's goal was read again over a criteria-only edit"


def test_a_criteria_only_round_closes_what_its_new_pin_decides(engine, monkeypatch):
    _first(engine, monkeypatch)
    assert _round(engine, monkeypatch, _kid("part 1", "c1", "c1b"), Reader(REWORDED, [still(decided=["1"])])) == []


def test_a_changed_goal_is_read_again(engine, monkeypatch):
    _first(engine, monkeypatch)
    r = Reader(REWORDED, [still(("1", None))])
    out = _round(engine, monkeypatch, _kid("part 1, now also on stderr"), r)
    assert [p for p in r.prompts if PARTS in p], "a rewritten goal was not read again"
    # …the fresh reading's wording of the same obligation folds into the one held open (`_fold`): one finding, its key kept
    assert out == ["undecided: [k1] it logs its errors"]


def test_the_parts_goal_is_read_without_its_pins(engine, monkeypatch):
    _round(engine, monkeypatch, _kid(), r := Reader(GOAL, [FIRST]))
    read = [p for p in r.prompts if PARTS in p]
    assert read and "check c1" not in read[0], "the goal reading was shown the pins it is decided against"


def test_a_rewritten_pin_rechecks_the_whole_reading(engine, monkeypatch):
    _first(engine, monkeypatch)
    kid = _kid()
    kid["spec"]["criteria"][0]["check"][0]["command"] = "another command"
    r = Reader(REWORDED, [still(("2", "unprobed_condition"), decided=["1"])])
    assert _round(engine, monkeypatch, kid, r) == ["undecided: [k1] it exits 0"]
    asked = [p for p in r.prompts if RECHECK in p]
    assert asked and "it logs its errors" in asked[0] and "it exits 0" in asked[0], "only the open list was re-checked"


def test_a_further_instance_is_residue_read_at_contact(engine, monkeypatch):
    reading = {"gaps": [ob("it holds under every other route"), ob("it holds under load")]}
    r = Reader(reading, [still(("1", "further_instance"), ("2", "unprobed_condition"))])
    assert _round(engine, monkeypatch, _kid(), r) == ["undecided: [k1] it holds under load"]
    rec = _record(engine)
    assert [g["obligation"] for g in rec["residue"]] == ["[k1] it holds under every other route"]
    assert "[residue — read at contact, not gating]" in rec["semantic_findings"]


def test_an_open_finding_leaves_only_by_being_decided(engine, monkeypatch):
    _round(engine, monkeypatch, _kid(), Reader({"gaps": [ob("it holds under load")]}, [still(("1", "unprobed_condition"))]))
    r = Reader(REWORDED, [still(("1", "further_instance"))])
    assert _round(engine, monkeypatch, _kid("part 1", "c1", "c1b"), r) == ["undecided: [k1] it holds under load"]


def test_a_finding_with_no_kind_gates(engine, monkeypatch):
    assert _round(engine, monkeypatch, _kid(), Reader({"gaps": [ob("it logs")]}, [still(("1", None))])) == \
        ["undecided: [k1] it logs"]


def test_background_obliges_nothing_and_is_listed(engine, monkeypatch):
    reading = {"gaps": [ob("it was measured at 40 s on 11-20", "background"), ob("it logs its errors")]}
    assert _round(engine, monkeypatch, _kid(), Reader(reading, [still(decided=["1"])])) == []
    rec = _record(engine)
    assert not rec.get("residue") and [g["obligation"] for g in rec["background"]] == ["it was measured at 40 s on 11-20"]
    assert "[background — obliges nothing, not gating] 1 sentence(s)" in rec["semantic_findings"]
    _round(engine, monkeypatch, _kid("part 1", "c1", "c1b"), Reader(REWORDED, [still(decided=["1"])]))
    assert [g["part"] for g in _record(engine)["background"]] == ["k1"], "what was set aside left unseen with no re-read"


def test_an_answer_to_a_parts_obligation_carries_over_a_criteria_only_round(engine, monkeypatch):
    _first(engine, monkeypatch)
    T.dispute_finding(engine, "root", "undecided: [k1] it logs its errors", "the split's goal asks no log of this part",
                      agent="user", kind="not_demanded", cites="the goal", draft=True)
    r = Reader(REWORDED, [still(("1", "unprobed_condition"))])
    assert _round(engine, monkeypatch, _kid("part 1", "c1", "c1b"), r) == []


class Silent(Reader):
    """The checker port whose first `silent` calls of a kind (`which`, a prompt marker) answer nothing readable."""

    def __init__(self, *a, which=RECHECK, silent=1, **k):
        super().__init__(*a, **k)
        self.which, self.silent = which, silent

    def complete(self, prompt, context=None, **kw):
        if self.which in prompt and self.silent:
            self.silent -= 1
            self.prompts.append(prompt)
            self.calls.append({"cost_usd": 0.0})
            return "not json"
        return super().complete(prompt, context, **kw)


def test_a_deciding_call_with_no_answer_is_no_verdict_and_the_next_round_decides(engine, monkeypatch):
    assert _round(engine, monkeypatch, _kid(), Silent(GOAL, [FIRST])) is None
    _review(engine, monkeypatch, Reader(GOAL, [FIRST]))
    assert engine.open_l2_findings(ROOT, draft=True) == ["undecided: [k1] it logs its errors"], "a decided obligation stayed open"


def test_a_round_that_read_nothing_resets_no_parts_reading(engine, monkeypatch):
    _first(engine, monkeypatch)
    _review(engine, monkeypatch, Silent(GOAL, [FIRST], **SILENT_PLAN))
    r = Reader(REWORDED, [still(("1", "unprobed_condition"))])
    assert _round(engine, monkeypatch, _kid("part 1", "c1", "c1b"), r) == ["undecided: [k1] it logs its errors"]
    assert not [p for p in r.prompts if PARTS in p], "the part's goal was read again after a round that read nothing"


def test_an_open_finding_outlives_a_fresh_reading_of_its_standing_goal(engine, monkeypatch):
    _first(engine, monkeypatch)
    store, key = engine._graph._storage, TaskId(draft_record_key(engine.drafts.held(TaskId(ROOT))))
    stored = json.loads(store.get_critique(key))
    del stored["parts_obligations"]                # …a record from before the parts kept their own readings
    store.store_critique(key, json.dumps(stored))
    r = Reader({"gaps": [ob("it does its work")]}, [still(("1", "unprobed_condition"), decided=["2"])])
    assert _round(engine, monkeypatch, _kid("part 1", "c1", "c1b"), r) == ["undecided: [k1] it logs its errors"]


#: a round whose plan is read by nothing: the one call of it, and the one more an unread reply is asked by
SILENT_PLAN = dict(which="Assess EVERY parent criterion", extra={"g1": {}}, silent=2)


def test_an_old_goals_finding_never_enters_the_new_goals_list(engine, monkeypatch):
    _first(engine, monkeypatch)
    moved = _kid("part 1, now a different part entirely")
    _round(engine, monkeypatch, moved, Silent(GOAL, [FIRST], **SILENT_PLAN))
    r = Reader({"gaps": [ob("it does its work")]}, [still(("1", "unprobed_condition"))], stated=lambda o: False)
    # …the new text no longer states it: it ends, listed with why, and never enters the new goal's list
    # (tests/test_an_obligation_leaves_with_the_text_it_was_read_from.py)
    assert _round(engine, monkeypatch, moved, r) == ["undecided: [k1] it does its work"]
    rec = _record(engine)
    assert [g["obligation"] for g in rec["parts_obligations"][0]["obligations"]] == ["it does its work"]
    assert [g["obligation"] for g in rec["ended"]] == ["[k1] it logs its errors"]


def test_a_decided_finding_is_not_carried_back_over_a_silent_round(engine, monkeypatch):
    _first(engine, monkeypatch)
    grown = _kid("part 1", "c1", "c1b")
    _round(engine, monkeypatch, grown, Silent(GOAL, [FIRST], **SILENT_PLAN))
    assert _round(engine, monkeypatch, grown, Reader(REWORDED, [still(decided=["1"])])) == []
    _review(engine, monkeypatch, Reader(REWORDED, [still(decided=["1"])]))
    assert engine.open_l2_findings(ROOT, draft=True) == []


def test_a_silent_round_writes_nothing_of_the_reading(engine, monkeypatch):
    _first(engine, monkeypatch)
    kept = ("parts_obligations", "undecided_obligations", "residue", "background", "read", "read_stamp", "parts_words")
    was = {k: _record(engine).get(k) for k in kept}
    _round(engine, monkeypatch, _kid("part 1, now a different part entirely"), Silent(GOAL, [FIRST], **SILENT_PLAN))
    rec = engine.drafts_review(ROOT, stale=True)
    assert {k: rec.get(k) for k in kept} == was and rec["measured"] is False


def test_residue_stands_while_its_parts_reading_does(engine, monkeypatch):
    reading = {"gaps": [ob("it holds under every other route"), ob("it holds under load")]}
    _round(engine, monkeypatch, _kid(), Reader(reading, [still(("1", "further_instance"), ("2", "unprobed_condition"))]))
    _round(engine, monkeypatch, _kid("part 1", "c1", "c1b"), Reader(reading, [still(("1", "unprobed_condition"))]))
    assert [g["obligation"] for g in _record(engine)["residue"]] == ["[k1] it holds under every other route"]


def test_m6_a_record_whose_parts_were_not_read_is_no_base(engine):
    open_ = {"part": "k1", "obligation": "[k1] it logs", "admits": "a"}
    prior = {"parts_words": "w", "read": {"children": {"k1": {"goal": "g"}}}, "undecided_obligations": [open_]}
    for read, held in ((False, []), (True, ["it logs"])):
        now = {"k1": []}
        R._still_open({**prior, "parts_read": read}, {"k1": {"goal": "g"}}, now, set(), {"k1": []})
        assert [g["obligation"] for g in now["k1"]] == held
