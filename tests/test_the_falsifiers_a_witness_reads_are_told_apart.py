"""The falsifiers a witness reads are told apart: a finding is closed by the witness only over clauses a split gave and
told apart. No two clauses of one finding carry the same falsifier — a finding split so, fresh or as stored, is split
again before any witness reads it, and its stored clauses are the ones re-split; one whose split fails, leaves it out or
keeps repeating a falsifier, after two more tries, stays open with no clause and its why — never closed on its first
reading.

The witness reads each clause's `admits` alone, never the obligation's words; five clauses read «Not scored» were five
copies of a result with no subject, and no truthful pin could close them (dir_operational/fx_exts, 2026-12-07). The
first reading is a disjunction: as one clause, one pin refusing one disjunct closed a seven-clause finding (critic).

CONTROL (each red alone):
- `_clauses_of` keeping clauses that share a falsifier → the unit test and the split tests;
- `_clauses` taking the record's raw clauses (`_said` for `_clauses_of` on entry) → the stored record's test;
- any first-reading clause back where a split gave none → the open-finding tests;
- `CLAUSES_RETRIES = 0` → `test_a_split_is_tried_again` and the repeating test;
- an unsplit finding recording every pin as `unrefuted_by`, or its `unsplit` dropped where a claim kept it open →
  `test_a_claim_over_an_unsplit_finding_stays_a_claim`;
- a retry not told which falsifiers repeated → `test_a_retry_is_told_the_falsifiers_that_repeated`;
- the ask without its sentence → `test_the_split_is_told_admits_is_read_alone`."""
import json
import re

import gfso.critic.runner as R
import gfso.tools as T
from tests.test_a_held_finding_closes_by_a_judge_of_its_own import GROWN, _decided_by
from tests.test_a_split_is_admitted_over_its_answered_review import engine, _gate_on  # noqa: F401
from tests.test_l2_converges import CLAUSES, ROOT, WITNESS, Reader, _kid, _record, _review, _round, ob, still

SAME = [{"clause": "Scores counts per extension", "admits": "Not scored"},
        {"clause": "Scores the no-extension count", "admits": "not  scored."},
        {"clause": "Reports the rest", "admits": "Other checks are silently dropped"}]
HELD = {"gaps": [{**ob("it scores only the two checks"), "clauses": SAME}]}
KEY = "undecided: [k1] it scores only the two checks"
#: what `Reader`'s split makes of `SAME` and of what its round held it on beyond them («no pin runs it»): a falsifier each
SPLIT = [{"clause": f"the whole of {k}", "admits": f"it breaks {k}"} for k in (1, 2, 3, 4)]
APART = [{**c, "admits": f"no line of «{c['clause']}»"} for c in [*SAME, {"clause": "no pin runs it"}]]
told = lambda said: len({" ".join(x.casefold().strip(" .").split()) for x in said}) == len(said)


FAIL, OMIT = "not json", {"items": []}


class Splitter(Reader):
    """A `Reader` whose split calls answer `answers` in turn, the last repeating: clauses for item 1, `FAIL` (no
    structured answer) or `OMIT` (an answer leaving the item out)."""

    def __init__(self, *a, answers=(), **k):
        super().__init__(*a, **k)
        self.answers = list(answers)

    def complete(self, prompt, context=None, **kw):
        if CLAUSES in prompt and self.answers and "it is broken by: " in prompt:     # …an obligation's, as `Reader`'s
            self.prompts.append(prompt)
            self.calls.append({"cost_usd": 0.0})
            x = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
            return x if isinstance(x, str) else json.dumps(x if isinstance(x, dict) else {"items": [{"n": "1", "clauses": x}]})
        return super().complete(prompt, context, **kw)


def _held(engine, monkeypatch, gaps=HELD, raw=False):
    with monkeypatch.context() as m:     # …`raw`: a record written before the guard, its reading kept repeated falsifiers
        if raw:
            m.setattr(R, "_clauses_of", R._said)
        assert _round(engine, monkeypatch, _kid(), Reader(gaps, [still(("1", "unprobed_condition"))])) == [KEY]


def _witness_round(engine, monkeypatch, r):
    out = _round(engine, monkeypatch, _kid(*GROWN), r)
    shown = [re.findall(r"^\d+\. (.*)$", p.split(WITNESS, 1)[1], re.M) for p in r.prompts if WITNESS in p]
    assert all(told(s) for s in shown), f"the witness was shown one falsifier twice: {shown}"
    return out, [p for p in r.prompts if CLAUSES in p and "it is broken by: " in p]     # …the held findings' splits


def _stored(e):
    return next(g for g in _record(e)["undecided_obligations"] if g["obligation"].endswith("the two checks"))


def _left_open(engine, monkeypatch, answers, why, calls=3, **held):
    _held(engine, monkeypatch, **held)
    out, split = _witness_round(engine, monkeypatch, Splitter(HELD, [_decided_by("c1b")], answers=answers))
    assert len(split) == calls, f"split {len(split)} times"
    assert out == [KEY], "a finding with no clauses told apart was closed"
    g = _stored(engine)
    assert not R._clauses_of(g) and "told" not in g and g["unsplit"] == why and "NOT SPLIT INTO CLAUSES TOLD APART" in g["admits"]
    assert g["first_reading"] == "a result that breaks it", "the note stacked on the first reading"
    assert g["unrefuted_by"] == [], "no witness ran it, yet its pins were recorded as not refusing it"
    return split


def test_clauses_one_falsifier_cannot_tell_apart_are_split_again():
    got = R._clauses_of({"obligation": "[k] it scores only the two checks", "part": "k", "clauses": SAME})
    assert told([c["admits"] for c in got]), "a witness reading results alone cannot tell them apart"
    assert R._clauses_of({"clauses": SAME[1:]}) == SAME[1:]


def test_a_finding_whose_falsifiers_repeat_is_split_again_before_the_witness(engine, monkeypatch):
    _held(engine, monkeypatch)
    out, split = _witness_round(engine, monkeypatch, Reader(HELD, [_decided_by("c1b")]))
    assert split and out == [], "the finding was not split again"
    closed = _record(engine)["closed"][0]
    assert closed["told"] == SPLIT and closed["clauses"] == SAME, "what its reading said was replaced by the split"


def test_a_stored_record_whose_falsifiers_repeat_is_split_again(engine, monkeypatch):
    _held(engine, monkeypatch, raw=True)
    assert not told([c["admits"] for c in _stored(engine)["clauses"]])
    out, split = _witness_round(engine, monkeypatch, Reader(HELD, [_decided_by("c1b")]))
    assert split and out == [], "the stored clauses reached the witness unsplit"
    closed = _record(engine)["closed"][0]
    assert closed["told"] == SPLIT and closed["clauses"] == SAME, "what its reading said was replaced by the split"


def test_a_split_is_tried_again(engine, monkeypatch):
    _held(engine, monkeypatch)
    out, split = _witness_round(engine, monkeypatch, Splitter(HELD, [_decided_by("c1b")], answers=[SAME, APART]))
    assert len(split) == 2 and out == []
    assert _record(engine)["closed"][0]["told"] == APART


def test_a_split_that_keeps_repeating_a_falsifier_leaves_the_finding_open(engine, monkeypatch):
    _left_open(engine, monkeypatch, [SAME], "repeated a falsifier")


def test_a_split_that_repeats_then_fails_leaves_the_finding_open(engine, monkeypatch):
    _left_open(engine, monkeypatch, [SAME, FAIL], "the split failed")


def test_a_stored_record_whose_one_split_fails_is_left_open(engine, monkeypatch):
    _left_open(engine, monkeypatch, [FAIL], "the split failed", raw=True)


def test_a_retry_that_leaves_the_finding_out_leaves_it_open(engine, monkeypatch):
    _left_open(engine, monkeypatch, [SAME, OMIT], "the split failed")


def test_a_never_split_finding_whose_split_fails_is_left_open(engine, monkeypatch):
    """Was: one clause, its first reading's falsifier — a failed call made the finding closable on one disjunct."""
    _left_open(engine, monkeypatch, [FAIL], "the split failed", gaps={"gaps": [ob("it scores only the two checks")]})


def test_the_split_is_told_admits_is_read_alone(engine, monkeypatch):
    _held(engine, monkeypatch)
    _, split = _witness_round(engine, monkeypatch, Reader(HELD, [_decided_by("c1b")]))
    assert "`admits` is read alone, without its clause: it names what it is about" in split[0]


def test_a_retry_is_told_the_falsifiers_that_repeated(engine, monkeypatch):
    split = _left_open(engine, monkeypatch, [SAME, FAIL], "the split failed")
    assert R.REPEATED not in split[0]
    assert all(f"{R.REPEATED}: Not scored; name what each is about" in p for p in split[1:]), split[1]


def test_a_claim_over_an_unsplit_finding_stays_a_claim(engine, monkeypatch):
    _held(engine, monkeypatch)
    claim = lambda: T.dispute_finding(engine, "root", KEY, "the part's pin c1 scores it", agent="user",
                                      kind="decided_by", decided_by=["c1"], draft=True)
    assert claim().get("claimed") == KEY
    _review(engine, monkeypatch, Splitter(HELD, [still(("1", "unprobed_condition"))], answers=[SAME]))
    g = _stored(engine)
    assert (R._clauses_of(g), g["unsplit"], g["unrefuted_by"]) == ([], "repeated a falsifier", [])
    assert claim().get("claimed") == KEY and engine.open_l2_findings(ROOT, draft=True) == [KEY], "held against a witness never run"
    assert "claim" in engine._answer_of(ROOT, _record(engine), KEY, "decided_by", ["c1"], None, "exec-1")
