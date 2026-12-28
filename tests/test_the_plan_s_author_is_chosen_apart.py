"""The plan's AUTHOR runs on a model the project names apart from the system's (`set_mode(planner_model=)`): a split's
content is its author's (§4.5) and the form the apparatus's — a plan authored once by a stronger model, then executed,
reviewed and repaired by the system's (measured 2026-11-01: sonnet's plans lead haiku's on structure, haiku's pipeline
leads on pins). Unset, the author is the system's model, as before."""
import threading

from types import SimpleNamespace

import pytest

import gfso.tools_llm as TL
from gfso import issuer as I
from gfso.decompose import planning
from gfso.engine.validation import l2_gate_on
from tests.engines import _engine
from tests.support import make_engine, written


def _e():
    return make_engine()


def test_unset_the_author_is_the_systems_model():
    e = _e()
    TL.set_mode(e, system_model="claude-haiku-5-5")
    assert e.planner_model() == "claude-haiku-5-5"


def test_named_the_author_runs_on_it_and_the_rest_stays_the_systems():
    e = _e()
    TL.set_mode(e, system_model="claude-haiku-5-5", planner_model="claude-sonnet-5-5")
    assert e.planner_model() == "claude-sonnet-5-5" and e.system_model() == "claude-haiku-5-5"
    assert e.settings()["planner_model"] == "claude-sonnet-5-5"


def test_the_authoring_verb_asks_the_authors_model(monkeypatch):
    e = _engine()                         # …executors to hold the goal its planner writes
    TL.set_mode(e, system_model="claude-haiku-5-5", planner_model="claude-sonnet-5-5")
    asked = []
    monkeypatch.setattr(TL._decompose, "default_llm", lambda model, **k: asked.append(model) or (_ for _ in ()).throw(
        RuntimeError("stop after the model is chosen")))
    with pytest.raises(RuntimeError, match="stop after the model is chosen"):
        TL.auto_decompose(e, request="sort a file")
    assert asked == ["claude-sonnet-5-5"]


@pytest.mark.parametrize("verb", ["plan", "refine_plan"])
def test_the_plan_file_is_reviewed_on_the_systems_model_not_its_authors(monkeypatch, verb):
    """A planner named stronger authors the file; its Level-2 review stays the system's — else naming opus as the
    author paid opus for every review too (critic)."""
    e = _e()
    TL.set_mode(e, system_model="claude-haiku-5-5", planner_model="claude-sonnet-5-5")
    got = {}
    monkeypatch.setattr(TL._planning, "author", lambda req, model, ex, depth, review, *a, **k: got.update(
        author=model, review=review) or "")
    monkeypatch.setattr(TL._planning, "refine", lambda text, note, model, review, *a, **k: got.update(
        author=model, review=review) or "")
    monkeypatch.setattr(TL._planning, "text_of", lambda p: p)
    monkeypatch.setattr(TL, "_plan_written", lambda text, *_: {})
    written(TL.plan, e, "sort a file") if verb == "plan" else written(TL.refine_plan, e, "x", "a note")
    assert got == {"author": "claude-sonnet-5-5", "review": "claude-haiku-5-5"}


def test_what_a_plan_spends_is_on_the_book_of_the_project_that_asked(monkeypatch):
    """The plan holds no node and its own engine goes with its verb: nothing booked the provider's calls, and a person
    read $0.00 spent over ten minutes of planning (rehearsal, 2026-11-03). Booked though the authoring fail."""
    e = _e()
    llm = type("L", (), {"calls": [{"model": "m", "input_tokens": 1, "output_tokens": 1, "cost_usd": 0.5}]})()
    monkeypatch.setattr(planning._decompose, "default_llm", lambda *a, **k: llm)
    monkeypatch.setattr(planning._decompose, "decompose_into", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("cut")))
    with pytest.raises(RuntimeError, match="cut"):
        planning.author("sort a file", "m", ledger=e.record_llm_usage)
    assert sum(r.get("cost_usd") or 0 for r in e.graph._storage.get_usage()) == 0.5


def test_a_plan_asked_again_is_the_one_under_way_and_reads_the_one_written(monkeypatch):
    """Each resend paid a whole plan: one writing per call's arguments, read by every call after it."""
    monkeypatch.setattr(TL, "_PLANNING", {})
    calls, release = [], threading.Event()

    def write():
        calls.append(1)
        release.wait(60)            # …held until the test lets it go: the second call reads it under way
        return {"path": "p"}
    once = lambda: TL._once(("plan", "p"), write)
    assert once()["started"] and not once()["started"]
    release.set()
    assert written(once) == once() == {"path": "p"} and len(calls) == 1


def test_a_plan_that_failed_is_written_again(monkeypatch):
    monkeypatch.setattr(TL, "_PLANNING", {})
    calls = []
    assert written(TL._once, ("plan", "p"), lambda: calls.append(1) or {"error": "no"}) == {"error": "no"}
    assert written(TL._once, ("plan", "p"), lambda: calls.append(1) or {"path": "p"}) == {"path": "p"} and len(calls) == 2


def test_a_plan_its_writing_broke_answers_why_and_is_written_again(monkeypatch):
    monkeypatch.setattr(TL, "_PLANNING", {})
    out = written(TL._once, ("plan", "p"), lambda: (_ for _ in ()).throw(ValueError("no such file")))
    assert out == {"error": "no such file", "refused": True} and ("plan", "p") not in TL._PLANNING


def test_the_go_on_a_plan_file_stands_on_the_review_in_the_file(monkeypatch):
    """A second review of the same file could only stop a plan that is now the user's, with no move left to anyone: under
    AUTO a finding there ended the run (critic over the path; no row had ever run it with the gate on)."""
    e = _e()
    TL.set_mode(e, system_model="claude-haiku-5-5")
    assert l2_gate_on(e.graph) is True or e.graph.setting("l2_gate") is None
    monkeypatch.setattr(TL._artifact, "parse", lambda text: {"goal": "the goal", "spec": {"subtasks": []}})
    monkeypatch.setattr(TL._planning, "text_of", lambda p: p)
    assert TL._the_go(e, "a file", "", None) == ("the goal", {"subtasks": []})
    # …the file's own review lands its plan alone (`_the_files_review`), never the project's switch for every goal
    assert e.graph.setting("l2_gate") is None, "the go turned the project's own gate"


def test_a_dispute_a_closed_plan_cannot_answer_waits_for_the_user_and_says_why(monkeypatch):
    """Its issuer's right answer was thrown away and the model asked again, no line said (tracker, 2026-11-03)."""
    e = _e()
    monkeypatch.setattr(I, "_still_open", lambda *a: True)
    monkeypatch.setattr(I, "episode", lambda t: None)
    monkeypatch.setattr(I, "review_due", lambda *a: False)
    monkeypatch.setattr(I, "refused_on_this_version", lambda *a: "")
    monkeypatch.setattr(I, "issuer_turn", lambda *a, **k: {"status": "unparsed", "why": "changed no criterion"})
    monkeypatch.setattr(I, "users_plan", lambda graph: True)
    monkeypatch.setattr(I, "users_criteria", lambda graph, task: True)
    monkeypatch.setattr(e, "challenge_reason", lambda t: "the check contradicts the spec")
    monkeypatch.setattr(e, "spent", lambda *a: False)
    monkeypatch.setattr(e, "climbs_to", lambda t: None)
    monkeypatch.setattr(e.graph, "get_task", lambda t: SimpleNamespace(id="t", state=None, parent_id=None))
    out = I.settle(e, {}, "t", "dispute", "a", None)
    assert out["status"] == "users" and "the check contradicts the spec" in out["why"] and not e.stops.paused()


def test_a_round_that_left_a_check_as_it_was_leaves_it_exact():
    """A note about two checks silently loosened six others: the model re-emitted them without the flag (tracker, Sonnet,
    2026-11-03). A check the round did change is the round's own."""
    def spec(*checks):
        return {"root_criteria": [], "subtasks": [{"id": "a", "criteria": [{"name": "c", "check": list(checks)}]}]}
    same, changed = {"command": "x", "expect": "1"}, {"command": "y", "expect": "new"}
    out = planning._exact_kept(spec({**same, "exact": True}, {"command": "y", "expect": "old", "exact": True}),
                               spec(dict(same), dict(changed)))
    (kept, other) = out["subtasks"][0]["criteria"][0]["check"]
    assert kept.get("exact") is True and other.get("exact") is None
