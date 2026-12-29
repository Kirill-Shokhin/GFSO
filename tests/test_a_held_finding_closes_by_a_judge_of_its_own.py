"""A held Level-2 finding leaves the open list only by a move of its own, each recorded with who made it
(docs/notes/L2_CLOSING_DESIGN.md):

- CLOSED: its deciders named — by the re-check's `decided_by` or its owner's claim — and the witness rules that a named
  pin refuses the falsifier of EVERY clause of it, the clauses fixed from the text alone; signed by the act that lands
  over the review (`signed:<node>`, and a split's admission record). Three samples of the deciding call are no closing:
  a reader wrong one way is wrong that way in every sample.
- ANSWERED by its owner, by kind: `not_demanded` with a cite — checked only in text he does not write —, or
  `decided_by` held against the witness; listed for the seam above.
- ENDED with its part — dropped from the split or settled —, or with the text it was read from: every reading asked of
  its part's new text says it no longer states it (tests/test_an_obligation_leaves_with_the_text_it_was_read_from.py).

No criteria edit, no growth of the person's words (A1), no reading that does not own it (A2) removes one.

CONTROL (each red alone):
- close on the re-check alone (`_still_undecided` without `_witnessed`) → the witness tests;
- show the obligation's words in the witness prompt → `test_the_witness_is_shown_the_results_and_pins_not_the_obligation`;
- close on one clause refused (`all` → `any` in `_witnessed`) → `test_every_clause_must_fall`;
- key a part's reading on the words' one digest again (`_parts_standing`: `was == heard` only) → the A1 tests;
- `_to_recheck` reading the flat list → the A2 tests;
- a cite counted checked in the owner's own text (`others` ∪ `own` in `Engine._answer_of`) → the self-cite test;
- `took_the_drafts_review` writing no `signed:` record → the signature test."""
import json
import subprocess
from types import SimpleNamespace as N

import pytest

import gfso.critic.runner as R
import gfso.store as S
import gfso.tools as T
from gfso.core.graph.review import digest, goal_key, names_in, open_findings
from gfso.core.types import TaskId
from gfso.engine.frontier import NodeSteps
from gfso.engine.validation import last_admission
from gfso.packets import validator_packet
from gfso.engine import DraftUnreviewed
from tests.test_a_split_is_admitted_over_its_answered_review import RISKS, _decompose, engine, _gate_on  # noqa: F401
from tests.support import words_asked, words_read, criterion
from tests.test_l2_converges import (CLAUSES, GOAL, PARTS, RECHECK, ROOT, WITNESS, FIRST, Reader, _first, _kid, _record,
                                     _review, _round, ob, still)

KEY = "undecided: [k1] it logs its errors"
GROWN = ("part 1", "c1", "c1b")


def _decided_by(*pins):
    return {**still(decided=["1"]), "decided_by": [{"n": "1", "by": list(pins)}]}


def test_a_held_finding_ruled_decided_closes_only_when_its_falsifier_fails_a_pin(engine, monkeypatch):
    _first(engine, monkeypatch)
    assert _round(engine, monkeypatch, _kid(*GROWN), Reader(GOAL, [_decided_by("c1b")], witness=[])) == [KEY]
    held = next(g for g in _record(engine)["undecided_obligations"] if g["obligation"] == "[k1] it logs its errors")
    assert held["unrefuted_by"] == ["c1", "c1b", "g1", "g2"] and "no pin refuses" in held["admits"]
    assert _round(engine, monkeypatch, _kid("part 1", "c1", "c1b", "c1c"), Reader(GOAL, [_decided_by("c1b")])) == []
    closed = _record(engine)["closed"]
    assert [(g["obligation"], g["by"], g["claimed_by"]) for g in closed] == [("[k1] it logs its errors", ["c1", "c1b", "c1c", "g1", "g2"], "reading")]
    assert closed[0]["witness"] and closed[0]["witness"][0]["fails"] == ["c1", "c1b", "c1c", "g1", "g2"]


def test_closing_asks_one_deciding_call_and_one_witness(engine, monkeypatch):
    _first(engine, monkeypatch)
    r = Reader(GOAL, [_decided_by("c1b")])
    assert _round(engine, monkeypatch, _kid(*GROWN), r) == []
    assert len([p for p in r.prompts if RECHECK in p]) == 1, "the same question was sampled again to close"
    assert len([p for p in r.prompts if WITNESS in p]) == 1


def test_the_witness_is_shown_the_results_and_pins_not_the_obligation(engine, monkeypatch):
    _first(engine, monkeypatch)
    r = Reader(GOAL, [_decided_by("c1b")])
    _round(engine, monkeypatch, _kid(*GROWN), r)
    shown = next(p for p in r.prompts if WITNESS in p)
    assert "c1b" in shown and "it breaks" in shown
    assert "it logs its errors" not in shown and "part 1" not in shown, "the witness read the obligation's words"
    assert "c1b description" not in shown, "the witness read the criterion's prose, not its pins"


def test_every_clause_must_fall(engine, monkeypatch):
    two = {"gaps": [{**ob("the reply carries the refusal and its reason"), "clauses": [
        {"clause": "the refusal", "admits": "a reply with no refusal"},
        {"clause": "its reason", "admits": "a reply with the refusal and no reason"}]}]}
    assert _round(engine, monkeypatch, _kid(), Reader(two, [still(("1", "unprobed_condition"))])) == \
        ["undecided: [k1] the reply carries the refusal and its reason"]
    held = Reader(two, [_decided_by("c1b")], witness=lambda i: ["c1b"] if i == 0 else [])
    assert _round(engine, monkeypatch, _kid(*GROWN), held) == ["undecided: [k1] the reply carries the refusal and its reason"]
    assert "its reason: a reply with the refusal and no reason" in _record(engine)["undecided_obligations"][0]["admits"]


def test_a_held_finding_with_no_clauses_is_split_from_its_words_alone(engine, monkeypatch):
    _first(engine, monkeypatch)
    r = Reader(GOAL, [_decided_by("c1b")])
    _round(engine, monkeypatch, _kid(*GROWN), r)
    split = next(p for p in r.prompts if CLAUSES in p)
    assert "it logs its errors" in split and "check c1" not in split and "c1b" not in split, "the split saw the pins"


def test_an_owner_claim_is_checked_not_taken(engine, monkeypatch):
    _first(engine, monkeypatch)
    out = T.dispute_finding(engine, "root", KEY, "the part's pin c1 prints the error it logs", agent="user",
                            kind="decided_by", decided_by=["c1"], draft=True)
    assert out.get("claimed") == KEY and engine.open_l2_findings(ROOT, draft=True) == [KEY], "a claim discharged on its word"
    _review(engine, monkeypatch, Reader(GOAL, [still(("1", "unprobed_condition"))], witness=[]))
    assert engine.open_l2_findings(ROOT, draft=True) == [KEY]
    T.dispute_finding(engine, "root", KEY, "the part's pin c1b prints the error it logs", agent="user",
                      kind="decided_by", decided_by=["c1"], draft=True)
    assert engine.open_l2_findings(ROOT, draft=True) == [], "maintained against the witness, it is the owner's answer"
    assert _record_disputes(engine)[KEY]["against_the_witness"] == ["c1", "g1", "g2"]


def test_an_owner_claim_the_witness_confirms_closes(engine, monkeypatch):
    _first(engine, monkeypatch)
    T.dispute_finding(engine, "root", KEY, "the part's pin c1 prints the error it logs", agent="user",
                      kind="decided_by", decided_by=["c1"], draft=True)
    _review(engine, monkeypatch, Reader(GOAL, [still(("1", "unprobed_condition"))]))
    assert engine.open_l2_findings(ROOT, draft=True) == []
    assert [g["claimed_by"] for g in _record(engine)["closed"]] == ["owner"]


def _record_disputes(e):
    return e.drafts_review(ROOT).get("disputes") or {}


def test_an_undecided_finding_is_answered_by_its_kind(engine, monkeypatch):
    _first(engine, monkeypatch)
    with pytest.raises(ValueError, match="by its kind"):
        T.dispute_finding(engine, "root", KEY, "the part's pin c1 prints the error it logs", agent="user", kind="fine", draft=True)
    with pytest.raises(ValueError, match="none of the texts"):
        T.dispute_finding(engine, "root", KEY, "nobody asked for a log", agent="user", kind="not_demanded",
                          cites="nobody ever asked for it", draft=True)
    T.dispute_finding(engine, "root", KEY, "the split's goal asks no log of this part", agent="user",
                      kind="not_demanded", cites="the goal", draft=True)
    assert engine.open_l2_findings(ROOT, draft=True) == [] and _record_disputes(engine)[KEY]["quote_in"] == "above"


def test_the_persons_answer_with_no_kind_is_his_explore(engine, monkeypatch):
    _first(engine, monkeypatch)
    T.dispute_finding(engine, "root", KEY, "contact decides it: the run prints what it logs", agent="user", draft=True)
    assert _record_disputes(engine)[KEY]["kind"] == "explore"


def test_a_cite_of_the_owners_own_text_is_said_as_his_own(engine, monkeypatch):
    kid = _kid("the part writes its log and nothing else")
    assert _round(engine, monkeypatch, kid, Reader(GOAL, [FIRST])) == [KEY]
    T.dispute_finding(engine, "root", KEY, "the part's goal names only its log", agent="user", kind="not_demanded",
                      cites="writes its log and nothing else", draft=True)
    d = _record_disputes(engine)[KEY]
    assert d["quote_in"] == "own"


def test_the_landing_signs_what_it_closed(engine, monkeypatch):
    _first(engine, monkeypatch)
    _round(engine, monkeypatch, _kid(*GROWN), Reader(GOAL, [_decided_by("c1b")]))
    _decompose(engine, _kid(*GROWN))
    assert engine.graph.get_task(TaskId("k1")) is not None, "the split did not land"
    assert [c["key"] for c in last_admission(engine._graph, ROOT)["signs"]["closed"]] == [KEY]
    signed = json.loads(engine._graph._storage.get_critique(TaskId("signed:root")))
    assert [c["key"] for c in signed[-1]["closed"]] == [KEY]


# — A1: the person's words growing drop nothing —

def test_an_open_part_finding_outlives_the_persons_words_growing(engine, monkeypatch):
    _first(engine, monkeypatch)
    engine.hear(ROOT, "go", "and it prints a summary at the end")
    r = Reader(GOAL, [still(("1", "unprobed_condition"))], added={"gaps": [ob("it prints a summary at the end")]})
    assert _round(engine, monkeypatch, _kid(), r) == [KEY, "undecided: [k1] it prints a summary at the end"]
    whole = [p for p in r.prompts if PARTS in p]
    assert whole and all("# THE PERSON'S NEW WORDS" in p for p in whole), "the part's goal was read again whole"


def test_the_roots_open_finding_outlives_the_persons_words_growing(engine):
    task = engine.graph.get_task(ROOT)
    said = R.utterances(engine, task)
    engine._graph._storage.store_critique(ROOT, json.dumps({
        "goal_read": True, "goal_text": R.goal_of(engine, task), "goal_key": goal_key(task, R.goal_of(engine, task)),
        "goal_obligations": [{"obligation": "it logs its errors", "admits": "a"}], "deciders": R._deciders(engine, task),
        "goal_words": [digest(u) for u in said], "goal_scope": list(task.spec.scope),
        "goal_reading": {"read": ["goal1"], "open": [{"obligation": "it logs its errors", "admits": "a", "carried": True}]},
        "undecided_obligations": [{"obligation": "it logs its errors", "admits": "a", "carried": True}]}))
    engine.hear(ROOT, "go", "and it prints a summary at the end")

    class Added(Reader):
        """…his added words read by the one question asked of his words."""

        def complete(self, prompt, context=None, **kw):
            if not words_asked(prompt):
                return super().complete(prompt, context, **kw)
            self.prompts.append(prompt)
            return json.dumps(words_read(prompt, self.added["gaps"]))
    r = Added(decide=[still(("1", "unprobed_condition"), ("2", "unprobed_condition"))],
              added={"gaps": [{"obligation": "it prints a summary at the end", "admits": "b"}]})
    found = R._undecided_obligations(engine, task, r)
    assert [g["obligation"] for g in found] == ["it logs its errors", "it prints a summary at the end"]
    assert not [p for p in r.prompts if words_asked(p) == "goal" or "Name every obligation of the GOAL" in p
                and not words_asked(p)], "the goal was read again whole"


def test_nothing_leaves_the_open_list_unlisted(engine, monkeypatch):
    _first(engine, monkeypatch)
    before, ended = {KEY}, {}
    steps = [(_kid(*GROWN), Reader(GOAL, [still(("1", "unprobed_condition"))])),
             ("hear", None),
             (_kid(*GROWN), Reader(GOAL, [still(("1", "unprobed_condition"))])),
             (_kid("part 1, rewritten", *GROWN[1:]), Reader({"gaps": [ob("it does its work")]},
                                                            [still(("1", "unprobed_condition"))],
                                                            stated=lambda o: False)),
             ({**_kid(*GROWN), "task_id": "k2"}, Reader({"gaps": [ob("it does its work", part="k2")]},
                                                        [still(("1", "unprobed_condition"))]))]
    for kid, r in steps:
        if kid == "hear":
            engine.hear(ROOT, "go", "and it prints a summary at the end")
            continue
        if kid.get("task_id") == "k2":      # …a later act composes over the held one (held-act): k1 leaves by its drop
            with pytest.raises(DraftUnreviewed):
                T.decompose(engine, "root", [kid], accepted_risks=RISKS, agent="user", drops=["k1"])
            _review(engine, monkeypatch, r)
        else:
            _round(engine, monkeypatch, kid, r)
        rec = _record(engine)
        listed = {R.finding_key(g) for k in ("undecided_obligations", "closed", "ended") for g in rec.get(k) or ()}
        assert before <= listed, f"left unlisted: {before - listed}"
        assert not [g for g in rec["undecided_obligations"] if g.get("lost")]
        before = {R.finding_key(g) for g in rec["undecided_obligations"]}
        ended.update({R.finding_key(g): g["why"] for g in rec.get("ended") or ()})
    assert ended == {KEY: "its text no longer states it: 3 of 3 readings and the fresh reading",
                     "undecided: [k1] it does its work": "its part left the split"}


# — A2: a split root re-checks only its own goal's findings —

def test_a_split_root_never_rechecks_its_parts_findings(engine):
    task = engine.graph.get_task(ROOT)
    own, part = {"obligation": "it holds", "admits": "a"}, {"obligation": "[k1] it logs", "admits": "b", "part": "k1"}
    for prior in ({"undecided_obligations": [own, part]},
                  {"undecided_obligations": [own, part], "goal_reading": {"open": [own]}}):
        asked, _ = R._to_recheck(engine, task, prior)
        assert [g["obligation"] for g in asked] == ["it holds"]


def test_each_reading_owns_its_entries_and_the_flat_lists_are_derived():
    rec = {"goal_reading": {"open": [{"obligation": "it holds"}]},
           "parts_obligations": [{"part": "k1", "open": [{"obligation": "[k1] it logs", "part": "k1"}]}]}
    R._flat(rec)
    assert [g["obligation"] for g in rec["undecided_obligations"]] == ["it holds", "[k1] it logs"]
    rec["undecided_obligations"].append({"obligation": "[k1] stray", "part": "k1"})
    R._flat(rec)
    assert [g["obligation"] for g in rec["undecided_obligations"]] == ["it holds", "[k1] it logs"]


def test_a_finding_that_left_by_no_move_is_kept_open_and_marked():
    before = {"undecided_obligations": [{"obligation": "it holds"}, {"obligation": "[k1] it logs", "part": "k1"},
                                        {"obligation": "it ends"}]}
    rec = {"goal_reading": {"open": []}, "parts_obligations": [{"part": "k1", "open": []}],
           "ended": [{"obligation": "it ends", "why": "its part left the split"}], "semantic_covered": True}
    R._flat(rec)
    R._left(before, rec)
    assert [(g["obligation"], g.get("lost")) for g in rec["undecided_obligations"]] == [("it holds", True),
                                                                                          ("[k1] it logs", True)]
    assert open_findings(rec) == ["undecided: it holds", "undecided: [k1] it logs"], "the gate opened over what was lost"


def test_a_check_the_witness_names_its_own_way_is_read_by_its_name():
    said = ["each_item_settled: pinned check in words — the other items", "[k1] c1b", "k1/c1", "c1bx", "not a check"]
    assert names_in(["c1", "c1b", "each_item_settled", "c2"], said) == ["c1", "c1b", "each_item_settled"]


def test_a_check_the_witness_names_by_its_pins_behaviour_is_read():
    c1 = N(name="c1", check=(N(behaviour="the delivery is the PASS, by commit"),))
    c2 = N(name="c2", check=(N(behaviour="it opens files"),))
    assert R._checks_in([("k1", c1), ("k1", c2)], ["pinned check — the delivery is the PASS, by commit (tests/t.py)"]) \
        == [("k1", "c1")]


def test_a_check_named_after_a_path_is_read_by_its_name():
    """A qualifier that names no node of the pool is no node's: `tests/…` read as one, the refusal was lost."""
    c1, c2 = N(name="c1", check=()), N(name="c2", check=())
    assert R._checks_in([("k1", c1), ("k2", c2)], ["tests/test_logs.py::test_it - c2"]) == [("k2", "c2")]
    assert R._checks_in([("k1", c1), ("k2", c2)], ["k1/c2"]) == [], "a node's qualifier read as no node's"


# — the witness reads the test a pin runs, as the base committed it —

BODY = '''import pytest


@pytest.fixture
def log():
    return []


def test_it_logs(log):
    assert run(log) and log == ["error: it failed"]


def test_unrelated():
    assert 1
''' + "\n# padding\n" * 800


def _repo(tmp_path, body):
    """A repository whose first commit holds `tests/test_logs.py` as `body` — the project's base."""
    git = lambda *a: subprocess.run(["git", "-C", str(tmp_path), *a], capture_output=True, text=True, check=True).stdout
    git("init", "-q")
    git("config", "user.email", "t@t"), git("config", "user.name", "t")
    (tmp_path / "tests").mkdir(exist_ok=True)
    (tmp_path / "tests" / "test_logs.py").write_text(body, encoding="utf-8")
    git("add", "-A"), git("commit", "-qm", "base")
    return git, git("rev-parse", "HEAD").strip()


def _kept_in(monkeypatch, repo):
    """The project's store, read as the repository `repo` holds its commits (`store.file_at`)."""
    def read(engine, ex, commit, path):
        got = subprocess.run(["git", "-C", str(repo), "show", f"{commit}:{path}"], capture_output=True, text=True)
        return (True, got.stdout) if got.returncode == 0 else (bool(commit), None)
    monkeypatch.setattr(S, "file_at", read)


RUN = {"behaviour": "it logs", "command": "python -m pytest -q tests/test_logs.py::test_it_logs", "expect": "passed"}


def test_the_witness_reads_the_test_its_pin_runs_at_the_base_commit(engine, monkeypatch, tmp_path):
    git, base = _repo(tmp_path, BODY)
    (tmp_path / "tests" / "test_logs.py").write_text(BODY.replace("error: it failed", "LATER WORK"), encoding="utf-8")
    git("commit", "-qam", "a delivery on the work branch")
    _kept_in(monkeypatch, tmp_path)
    monkeypatch.setattr(R, "base_commit", lambda e, t: base)
    _first(engine, monkeypatch)
    kid = _kid()
    kid["spec"]["criteria"].append(criterion("c1b", check=[RUN]))
    r = Reader(GOAL, [_decided_by("c1b")])
    _round(engine, monkeypatch, kid, r)
    shown = next(p for p in r.prompts if WITNESS in p)
    assert "def test_it_logs(log):" in shown and "def log():" in shown, "the test's body and its fixture"
    assert "error: it failed" in shown and "LATER WORK" not in shown, "read at the head, not the go's commit"
    assert "test_unrelated" not in shown and "padding" not in shown, "a large file is shown by the function it runs"
    assert "it logs its errors" not in shown
    closed = _record(engine)["closed"][0]
    assert list(closed["bodies"]) == ["tests/test_logs.py::test_it_logs"]


def test_a_pin_the_base_cannot_resolve_reads_only_its_stated_behaviour(monkeypatch, tmp_path):
    _, base = _repo(tmp_path, BODY)
    _kept_in(monkeypatch, tmp_path)
    monkeypatch.setattr(R, "base_commit", lambda e, t: base)
    monkeypatch.setattr(R, "turns_execution", lambda *_: None)
    pin = lambda cmd: [N(name="c", check=(N(command=cmd),))]
    said = lambda cmd: R._tests_run(N(all_tasks=list), None, pin(cmd))
    assert "the work writes it" in said("python -m pytest tests/test_not_yet.py")
    missing = said("python -m pytest tests/test_logs.py::test_not_written_yet")
    assert "the work writes it" in missing and "test_unrelated" not in missing, "a sibling read for a function not there"
    selected = said("python -m pytest tests/test_logs.py -k it_logs")
    assert "`-k`" in selected and "def test_it_logs" not in selected
    monkeypatch.setattr(R, "base_commit", lambda e, t: None)
    assert "no base commit is recorded" in said("python -m pytest tests/test_logs.py::test_it_logs")
    monkeypatch.setattr(R, "base_commit", lambda e, t: base)
    monkeypatch.setattr(S, "file_at", lambda e, ex, commit, path: (False, None))
    assert "the base commit could not be read" in said("python -m pytest tests/test_logs.py::test_it_logs")


CLOSED_ON_LOGS = {"closed": [{"obligation": "[k1] it logs its errors", "part": "k1",
                               "bodies": {"tests/test_logs.py::test_it_logs": R.digest(R._named_test(BODY, "test_it_logs"))}}]}


def test_a_delivery_that_changes_a_test_a_closing_read_reopens_it():
    said = lambda read: R.moved_closings(CLOSED_ON_LOGS, read, part="k1")
    assert said(lambda path: (True, BODY)) == []
    moved = said(lambda path: (True, BODY.replace("assert run(log) and", "assert")))
    assert len(moved) == 1 and moved[0].startswith(KEY) and "REOPENED" in moved[0]
    unread = said(lambda path: (False, None))
    assert len(unread) == 1 and "NOT READ" in unread[0] and "REOPENED" not in unread[0], "a delivery not read is no change"


def test_a_delivery_is_read_in_the_store_it_is_kept_in(engine, monkeypatch, tmp_path):
    """…never in a place's clone: an unchanged test read as REOPENED for a commit the base repository does not hold."""
    _repo(tmp_path, BODY)      # …a clone that holds no delivery: never read
    engine._graph._storage.store_critique(ROOT, json.dumps(CLOSED_ON_LOGS))
    monkeypatch.setattr(type(engine), "delivered", lambda self, *ids: ("tree", "f" * 40, None))
    asked = []
    monkeypatch.setattr(S, "file_at", lambda e, ex, commit, path: asked.append((commit, path)) or (True, BODY))
    k1 = type("T", (), {"id": TaskId("k1")})()
    monkeypatch.setattr(engine.graph, "get_parent", lambda tid: None if tid == ROOT else engine.graph.get_task(ROOT))
    assert R.reopened(engine, k1) == [] and asked == [("f" * 40, "tests/test_logs.py")]


POOL = [("root", "c1"), ("root", "c2")]


def test_a_machine_does_not_hold_its_claim_against_the_witness(engine):
    rec = {"undecided_obligations": [{"obligation": "it logs", "unrefuted_by": ["c1"],
                                      "clauses": [{"clause": "it logs", "admits": "nothing is logged"}]}]}
    with pytest.raises(ValueError, match="a pin that refuses them"):
        engine._answer_of(ROOT, rec, "undecided: it logs", "decided_by", ["c1"], None, "exec-1", pool=POOL)
    for machine in ("exec-1", "system"):        # …a machine never discharges a finding by words
        with pytest.raises(ValueError, match="never a machine"):
            engine._answer_of(ROOT, rec, "undecided: it logs", "not_demanded", None, "the goal", machine)
        with pytest.raises(ValueError, match="the person's choice"):
            engine._answer_of(ROOT, rec, "undecided: it logs", "explore", None, None, machine)
    held = engine._answer_of(ROOT, rec, "undecided: it logs", "decided_by", ["c1"], None, "user", pool=POOL)
    assert held["against_the_witness"] == ["c1"]
    assert "claim" in engine._answer_of(ROOT, rec, "undecided: it logs", "decided_by", ["c2"], None, "exec-1", pool=POOL)


def test_the_validator_reads_what_the_owner_answered(engine, monkeypatch):
    _first(engine, monkeypatch)
    T.dispute_finding(engine, "root", KEY, "the split's goal asks no log of this part", agent="user",
                      kind="not_demanded", cites="the goal", draft=True)
    _decompose(engine, _kid())
    packet = validator_packet(engine, engine.graph.get_task(TaskId("k1")), "the delivery", None)
    assert KEY in packet and "the quote «the goal» is found in the words above its owner" in packet
    assert "checked" not in packet.split("answered, not a pin")[1]


def test_a_parts_scope_rewritten_is_its_goal_rewritten(engine, monkeypatch):
    _first(engine, monkeypatch)
    scoped = _kid()
    scoped["spec"]["scope"] = [{"item": "logging to stderr", "why_out": "the parent logs"}]
    r = Reader({"gaps": [ob("it does its work")]}, [still(("1", "unprobed_condition"))],
               stated=lambda o: False)
    assert _round(engine, monkeypatch, scoped, r) == ["undecided: [k1] it does its work"]
    assert [R.finding_key(g) for g in _record(engine)["ended"]] == [KEY], "the old text's finding left unlisted"
    assert [p for p in r.prompts if PARTS in p], "a part whose scope moved was not read again"
    assert _record(engine)["parts_obligations"][0]["scope"]


# — case 15: the owner's answers at the verdict that signs the node (§10.3) —

def test_the_verdict_step_reads_what_the_owner_answered(engine, monkeypatch):
    _first(engine, monkeypatch)
    T.dispute_finding(engine, "root", KEY, "the split's goal asks no log of this part", agent="user",
                      kind="not_demanded", cites="the goal", draft=True)
    _decompose(engine, _kid())
    assert engine.graph.get_task(TaskId("k1")) is not None, "the split did not land"
    # …its part's own verdict, which the step would ask first, stands outside what is read here
    monkeypatch.setattr(NodeSteps, "_plan_repair_before_signing", lambda *a: None)
    step = NodeSteps(engine)._step_for_a_delivered_node(engine.graph.get_task(ROOT), "root", "g1, g2")
    assert "answered by its owner, not by a pin" in step[3] and KEY in step[3]
    assert "the quote «the goal» is found in the words above its owner" in step[3]
    engine.read_reopened_with(lambda t: [f"{KEY} — REOPENED — read its clauses against what the test runs now"])
    step = NodeSteps(engine)._step_for_a_delivered_node(engine.graph.get_task(ROOT), "root", "g1, g2")
    assert "REOPENED" in step[3], "the issuer at the seam is not told what a delivery reopened"
