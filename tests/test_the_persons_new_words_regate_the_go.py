"""The person's words are carried and read where they set the goal (§2.2, §9.1, §12.10): a revision keeps a criterion's
`asked` unless it says other words; a go whose words oblige what no criterion carries is refused before anything is
built — read by Level 2's goal-obligation reading over those words against the plan's criteria as written
(`critic.runner.heard_obligations`), never by a list of words: an approval in any phrasing is admitted with no second
review, an ask refuses the go naming it, lifted by the person's own act (a refine, or the go again with his
reason, recorded as his answer); and words heard at a go whose build made no root are not left on its id.

Found by a critic over 82a71be2: `edit_criteria` and `revise` dropped `asked`; a plan file reviewed in `plan()`'s scratch
engine stood at a go whose words asked for more; words of a failed build stayed on the unbuilt root's id. And by a critic
over 8abe462b: a closed list of approval words re-gated «go ahead», «LGTM, ship it», «ок, делай» and was blind to an ask
reusing the description's words.

CONTROLS (each red on the code before this change, run): drop the carry in `Engine.revise` and the two `asked` tests go
red; drop the reading from `tools_llm._built_from_a_file` and the plan-file tests go red (the adding go admitted, the
reader never called); drop `hold_the_go` there and the adding go is admitted; the approval word list (8abe462b) gated
five of the six approvals (and its stamp test goes red); drop `heard_back` from `auto_decompose` and the failed-build test goes red. And the B6 rules
the critic's mutations showed untested: `persons_goal` without `his_seam`; `goal_key` or `_goal_changed` ignoring
`goal`; `_heard_at_the_go` after the build on the request route."""
from __future__ import annotations

import json

import pytest

from gfso import issuer as I, tools as T, tools_llm as TL
from gfso.core.graph.review import goal_key, read_stamp, undecided_key
from gfso.core.types import Mode, TaskId
from gfso.critic import runner as R
from gfso.decompose import artifact as A
from gfso.engine.validation import admitted_over_its_review, persons_goal
from tests.support import REGISTER, criterion, make_engine
from tests.test_a_validator_signs_only_for_a_machine_issuer import _RISK
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan
from tests.test_the_mode_decides_who_holds_what import _engine

SAID = "да, всё так — и пусть ещё считает пустые строки"
ASKED_WORDS = "it prints the number of lines it reads"


def _root(e, **kw):
    T.TOOLS["create_task"](e, "root", {"description": "Build ./wc2", "criteria": [
        {**criterion("counts", "prints the line count"), "asked": ASKED_WORDS}]}, **kw)
    e.wait_idle()
    return e.graph.get_task(TaskId("root"))


def _crit(task, **over):
    c = task.spec.criteria[0]
    return {"name": c.name, "description": c.description, "check": [p.to_dict() for p in c.check], **over}


# === (a) a revision carries the person's words a criterion states ===

def test_edit_criteria_keeps_the_words_a_criterion_states():
    e = make_engine()
    e.start()
    root = _root(e)
    T.edit_criteria(e, "root", [_crit(root, description="prints the count of lines")], agent="user")
    e.wait_idle()
    assert e.graph.get_task(TaskId("root")).spec.criteria[0].asked == ASKED_WORDS
    T.edit_criteria(e, "root", [_crit(root, asked="it prints lines and empty lines")], agent="user")   # …control
    e.wait_idle()
    assert e.graph.get_task(TaskId("root")).spec.criteria[0].asked == "it prints lines and empty lines"
    e.stop()


def test_revise_keeps_the_words_a_criterion_states():
    e = make_engine()
    e.start()
    root = _root(e)
    assert T.get_task(e, "root")["criteria"][0]["asked"] == ASKED_WORDS, "the read a revision is written from"
    T.revise(e, "root", {"description": root.spec.description, "criteria": [_crit(root)]}, agent="user")
    e.wait_idle()
    assert e.graph.get_task(TaskId("root")).spec.criteria[0].asked == ASKED_WORDS
    e.stop()


# === (b) a go's words are read for what they oblige; an approval in any words is admitted ===

APPROVALS = ("go ahead", "yes, proceed", "LGTM, ship it", "давай, погнали", "ок, делай", "да")
ADDS = "да, и пусть ещё считает пустые строки"
EMPTY_LINES = {"obligation": "it counts empty lines", "admits": "a count that skips empty lines passes every check"}


def test_the_reviews_read_holds_no_words_of_the_person():
    """Whether words add an obligation is the reading's to say: the review's stamp moves on no utterance, an ask or an
    approval — under the word list it moved on «go ahead»."""
    e = make_engine()
    e.start()
    root = _root(e)
    before = read_stamp(e.graph, root)
    for said in (*APPROVALS, ADDS):
        e.hear("root", "go", said)
        assert read_stamp(e.graph, root) == before, said
    e.stop()


def _a_files_go(said: str, monkeypatch, found=(), dispute: str = ""):
    """The go on a reviewed plan file, its words read by a reader answering `found`; what it was asked, on `asked`."""
    asked = []

    def reader(engine, task, llm, words):
        asked.append((str(task.id), words))
        return tuple(found)
    monkeypatch.setattr(R, "heard_obligations", reader)
    e = _engine(Mode.AUTO)
    # …a review with its verdict: a silent one is named to nobody at the go, so the go does not answer it
    text = A.render(GOAL, _plan(), {"by": "m", "gate_passed": True, "semantic_covered": True})
    TL._planning.mark_reviewed(text)                # …the review `plan` ran over this file, in its scratch engine
    out = TL.auto_decompose(e, plan=text, user_said=said, dispute=dispute)
    return e, e.graph.get_task(TaskId(out["root_id"] or "root")), asked, out


def _on_the_files_review(e, root) -> bool:
    """Does the plan stand on its file's review — every part issued over it, no second review run?"""
    kids = e.graph.get_active_children(root.id)
    return bool(kids) and all(admitted_over_its_review(e.graph, k) for k in kids) and not (
        e.get_critique(root.id) or {}).get("model")


@pytest.mark.parametrize("said", APPROVALS)
def test_an_approval_in_any_words_is_read_and_admitted_with_no_second_review(monkeypatch, said):
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e, root, asked, out = _a_files_go(said, monkeypatch)
    assert asked == [("root", said)], "the go's words were not read"
    assert _on_the_files_review(e, root) and "held_by_the_go" not in out, said
    e.stop()


def test_a_go_whose_words_oblige_what_no_criterion_carries_is_refused_before_the_build(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e, root, asked, out = _a_files_go(ADDS, monkeypatch, found=[EMPTY_LINES])
    assert asked == [("root", ADDS)]
    assert root is None and out["root_id"] is None, "built before the words were read"
    assert EMPTY_LINES["obligation"] in out["held_by_the_go"][0] and "dispute=" in out["say"], out
    e.stop()


def test_the_person_lifts_it_with_his_reason_recorded(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e, root, asked, out = _a_files_go(ADDS, monkeypatch, found=[EMPTY_LINES], dispute="run it, the count shows it")
    assert root is not None and _on_the_files_review(e, root), out
    said = e.get_critique(root.id)["disputes"][undecided_key(EMPTY_LINES)]
    assert said["why"] == "run it, the count shows it" and said["by"] == "user", said
    e.stop()


def test_a_go_with_no_words_reads_nothing(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e, root, asked, out = _a_files_go("", monkeypatch, found=[EMPTY_LINES])
    assert asked == [] and _on_the_files_review(e, root)
    e.stop()


# === (c) a failed build leaves no words on an unbuilt root ===

def test_words_heard_at_a_go_whose_build_failed_are_not_kept(monkeypatch):
    e = _engine(Mode.AUTO)

    def no_plan(*a, **k):
        raise TL.NoPlan("no plan", [])
    monkeypatch.setattr(TL, "decompose_into", no_plan)
    e.hear("root", "request", "Build ./wc2")
    out = TL.auto_decompose(e, "Build ./wc2", user_said=SAID)
    assert out.get("error") and e.graph.get_task(TaskId("root")) is None, out
    assert [h["said"] for h in json.loads(e.graph.setting("heard_on:root") or "[]")] == ["Build ./wc2"]
    e.stop()


# === the B6 rules the critic's mutations showed untested ===

@pytest.mark.parametrize("issuer,his", [("user", True), ("exec-0", False)], ids=["his-seam", "control-a-machines"])
def test_a_seam_the_person_issues_is_where_he_sets_the_goal(issuer, his):
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "g", "criteria": [criterion("g")], "accepted_risks": _RISK},
                  assignee=issuer)
    T.decompose(e, "root", [{"task_id": "seam", "spec": {"description": "a part", "criteria": [criterion("k")]},
                             "assignee": "exec-1", "covers": ["g"]}], accepted_risks=REGISTER)
    e.wait_idle()
    seam = e.graph.get_task(TaskId("seam"))
    assert seam is not None and str(e.graph.issuer_of(seam.id)) == issuer
    assert persons_goal(e.graph, seam) is his
    e.stop()


def test_the_goal_key_reads_the_goal_it_is_given():
    task = type("T", (), {"id": "root", "spec": type("S", (), {"description": "Build ./wc2", "scope": ()})()})()
    assert goal_key(task, "Build ./wc2") != goal_key(task, "Build ./wc2\n\nand count empty lines")
    assert goal_key(task) == goal_key(task, "Build ./wc2")


def test_a_goal_changed_by_his_words_is_read_again():
    task = type("T", (), {"id": "root", "spec": type("S", (), {"description": "Build ./wc2", "scope": ()})()})()
    prior = {"goal_read": True, "goal_text": "Build ./wc2", "goal_key": goal_key(task, "Build ./wc2"), "goal_obligations": [{"x": 1}]}
    assert not R._goal_changed(prior, task, "Build ./wc2")
    assert R._goal_changed(prior, task, "Build ./wc2\n\nand count empty lines")


def test_the_go_words_are_read_during_the_build_on_the_request_route(monkeypatch):
    """The request route: the root's goal reading runs inside the build (`_close_the_goals_obligations`), so the go's
    words must be heard before it — heard after, the reading read the goal without them."""
    e = _engine(Mode.AUTO)
    seen = []
    real = R.goal_of
    monkeypatch.setattr(R, "goal_of", lambda en, t: seen.append(real(en, t)) or real(en, t))

    def build(engine, request, root_id="root", **k):
        T.TOOLS["create_task"](engine, root_id, {"description": request, "criteria": [criterion("c", "C")]})
        engine.wait_idle()
        seen.append(R.goal_of(engine, engine.graph.get_task(TaskId(root_id))))
        raise TL.NoPlan("stop here", {})
    monkeypatch.setattr(TL, "decompose_into", build)
    TL.auto_decompose(e, "Build ./wc2", user_said=SAID)
    assert seen and SAID in seen[0], seen
    e.stop()
