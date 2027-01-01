"""A go given again on another plan, its giver's first one held, is held on what the review of the plan it is now given on
found (§11.5: an admission is installed only over a review of the split as this act leaves it). Two plans may leave one
split and carry two reviews: read by the split alone, the second plan landed over the first one's answers, its own finding
never shown. What the other plan's review found ends where this one's read the same and did not find it; an answer given
there answers here only the same finding.

CONTROLS (each run, each red): let any review of the split through `Drafts.is_of` → every same-parts go; keep the other
plan's findings in `_over_another_plans` → the held set; keep its answers → the same criterion for another reason; drop an
unread guard → what was not read; lose the file at a withdrawal (`Drafts.drop`) → the same plan given again; take the doors' review in `_the_kept_authoring_lands` → the go its checks refused;
name the kept record's file in `held_file` → the step after such a go;
keep no `carried` with a go (`build.authoring`), or read the kept file as it is → an edited file's go, his words and his reason."""
from __future__ import annotations

import copy
import json

import pytest

from gfso import tools_llm as TL
from gfso.config import STANDING
from gfso.core.graph.review import owners_answers
from gfso.core.types import TaskId
from gfso.decompose import planning as P
from gfso.engine.authoring import KEPT
from tests.engines import _engine, _goal
from tests.support import splits_before_the_draft_gate
from tests.test_an_agents_go_starts_a_plan_with_parts import (AGENT, CLEAN, GOAL, OPEN, ROOT, SPLIT, door, gate_on, parts,  # noqa: F401
                                                              the_file)
from tests.test_every_authoring_lands_through_the_gate import Checker

WHY = "contact decides it: the parts are small, the run shows it"
READ = {**CLEAN, "goal_reading": {"open": [], "residue": [], "background": [], "closed": []}, "goal_obligations": []}


def short(**found) -> dict:
    return {**READ, "semantic_covered": False, **found}


def gap(what: str, **at) -> dict:
    return {"obligation": what, "admits": f"no {what}", **at}


def wanting(why: str) -> list:
    return [{"criterion": "g", "verdict": "insufficient", "why": why}]


#: {a plan's finding: (its review, the key it is answered by)}
FOUND = {
    "a criterion": (short(criteria_verdicts=wanting("nothing pins how a and b meet")), "g"),
    "a conflict": (short(conflicts=[{"between": ["a", "b"], "why": "both write f"}]), "conflict: a, b — both write f"),
    "the goal": (short(undecided_obligations=[gap("a header")]), "undecided: a header"),
    "a part": (short(undecided_obligations=[gap("a footer", part="a")]), "undecided: a footer"),
}
PAIRS = [(a, b) for a in FOUND for b in FOUND if a != b]
GIVERS = {"the person": (STANDING, {}), "an agent": (AGENT, dict(assignee="engineering", issuer="system"))}


@pytest.fixture(params=GIVERS)
def giver(request):
    """(the engine, a go of the giver's, his answer to a finding — is it his to give? —, his landing)."""
    who, named = GIVERS[request.param]
    e = _engine()

    def answer(key):
        undecided = key.startswith("undecided")
        out = door(who, "dispute_finding", e, "root", key, WHY, draft=True,
                   **(dict(kind="not_demanded", cites="Make g hold") if undecided else {}))
        # …what the words do not demand is the person's alone to say: a machine's go meets such a finding by its plan
        assert bool(out.get("error")) == (undecided and who is AGENT), out
        return not out.get("error")
    yield (e, lambda **kw: door(who, "auto_decompose", e, **{**named, **kw}), answer,
           lambda: door(who, "auto_decompose", e, root_id="root", land=True))
    e.stop()


def alone(go_on: str) -> list:
    """What a go on the plan file holds where nothing was held before it."""
    e = _engine()
    out = door(STANDING, "auto_decompose", e, plan=go_on)
    e.stop()
    return out.get("open_findings") or []


def reworded() -> dict:
    spec = copy.deepcopy(SPLIT)
    spec["subtasks"][0]["description"] += ", sharpened"
    return spec


def step(e) -> dict:
    it, = door(STANDING, "next_steps", e)["steps"]
    return it


@pytest.mark.parametrize("spec", [SPLIT, reworded()], ids=["the same parts", "a part reworded"])
@pytest.mark.parametrize("answered", ["before the second go", "never"])
@pytest.mark.parametrize("first,second", PAIRS, ids=[" then ".join(p) for p in PAIRS])
def test_the_go_is_held_on_the_finding_of_the_plan_it_is_given_on(giver, first, second, answered, spec):
    e, go, answer, land = giver
    (was, old), (now, new) = FOUND[first], FOUND[second]
    assert go(plan=the_file(was))["open_findings"] == [old]
    if answered != "never":
        answer(old)
    text = the_file(now, spec)
    out = go(plan=text)
    assert out.get("held") and out["open_findings"] == [new] == alone(text), out
    it = step(e)
    assert it["plan"] == str(P.kept(text)) and it["awaits"] == "answers to 1" and new in str(it), it
    out = land()
    assert out.get("refused") and new in out["open_findings"] and e.graph.get_task(ROOT) is None, out
    if not answer(new):
        return
    assert not land().get("error") and len(parts(e)) == 2
    left = {g["obligation"]: g["why"] for g in e.get_critique(ROOT)["ended"]}
    assert set(left) == ({old.split(": ")[1]} if old.startswith("undecided") else set()) and all("another plan" in w for w in left.values())


def test_an_answer_to_a_criterion_answers_another_plans_only_where_its_review_says_the_same(giver):
    e, go, answer, land = giver
    review, _ = FOUND["a criterion"]
    go(plan=the_file(review))
    answer("g")
    other = the_file(short(criteria_verdicts=wanting("b never reads what a writes")))
    out = go(plan=other)
    assert out.get("held") and out["open_findings"] == ["g"] and "whose review says another thing" in out["error"], out
    assert land().get("refused") and e.graph.get_task(ROOT) is None
    answer("g")
    out = go(plan=the_file(short(criteria_verdicts=wanting("b never reads what a writes")), reworded()))
    assert not out.get("error") and len(parts(e)) == 2, out


def test_an_answer_taken_back_with_its_go_answers_the_same_plan_given_again(giver):
    e, go, answer, _ = giver
    text = the_file(FOUND["a criterion"][0])
    go(plan=text)
    answer("g")
    assert go(root_id="root", withdraw=True).get("withdrawn")
    assert not go(plan=text).get("error") and len(parts(e)) == 2


def test_an_answer_taken_back_with_its_go_answers_no_other_plan(giver):
    e, go, answer, _ = giver
    review, _ = FOUND["a criterion"]
    go(plan=the_file(review))
    answer("g")
    assert go(root_id="root", withdraw=True).get("withdrawn")
    out = go(plan=the_file(short(criteria_verdicts=wanting("b never reads what a writes"))))
    assert out.get("held") and out["open_findings"] == ["g"], out


@pytest.mark.parametrize("unread,stays", [("plan", "a criterion"), ("plan", "a conflict"), ("parts", "a part"), ("goal", "the goal")])
def test_what_the_second_plans_review_did_not_read_ends_nothing(giver, unread, stays):
    e, go, answer, land = giver
    was, old = FOUND[stays]
    go(plan=the_file(was))
    out = go(plan=the_file(short(unread=[unread], semantic_covered=False)))
    assert out.get("held") and {old, "no verdict"} <= set(out["open_findings"]), out
    rec = e.drafts_review(ROOT)
    assert not rec["ended"], rec["ended"]
    # …a goal half read names its own list, and the earlier finding is put back on it by the net (`runner._left`)
    assert unread == "goal" or not any(g.get("lost") for g in rec["undecided_obligations"]), rec["undecided_obligations"]
    answer(old)
    out = land()
    assert (out.get("refused") or out.get("kept")) and e.graph.get_task(ROOT) is None, out


def test_a_goal_the_second_plans_file_keeps_no_reading_of_keeps_its_finding(giver):
    e, go, *_ = giver
    was, old = FOUND["the goal"]
    go(plan=the_file(was))
    out = go(plan=the_file(OPEN))
    assert out.get("held") and set(out["open_findings"]) == {"g", old} and not e.drafts_review(ROOT)["ended"], out


def test_the_first_plan_given_once_more_is_held_on_its_own_finding(giver):
    e, go, answer, land = giver
    (was, old), (now, new) = FOUND["a criterion"], FOUND["the goal"]
    first = the_file(was)
    for text, key in ((first, old), (the_file(now), new), (first, old), (first, old)):
        assert go(plan=text)["open_findings"] == [key] and step(e)["plan"] == str(P.kept(text))
    answer(old)
    assert not go(plan=first).get("error") and len(parts(e)) == 2, "the same file answers what was answered of it"


def test_a_go_held_with_no_plan_file_is_held_on_the_finding_of_the_one_given_next_too(monkeypatch, giver):
    e, go, answer, land = giver
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient", names=("g",)))
    out = go(request=GOAL, spec=copy.deepcopy(SPLIT), open_plan=True)
    assert out.get("held") and out["open_findings"] == ["g"], out
    text = the_file(FOUND["the goal"][0])
    out = go(plan=text)
    assert out.get("held") and set(out["open_findings"]) == {"g", "undecided: a header"} and step(e)["plan"] == str(P.kept(text)), out
    answer("g")
    out = land()
    assert out.get("refused") and out["open_findings"] == ["undecided: a header"] and e.graph.get_task(ROOT) is None, out


def refused_by_its_checks(monkeypatch, go, text):
    with monkeypatch.context() as m:
        m.setattr(TL, "checks_over_the_base", lambda *a, **k: (_ for _ in ()).throw(ValueError("a check can run on no work")))
        assert "no work" in go(plan=text)["error"]


@pytest.mark.parametrize("again", ["landed", "given again"])
def test_a_go_its_checks_refused_lands_over_its_own_plans_review(monkeypatch, giver, again):
    """Refused, it leaves the held one and is kept: landed, or given again, its checks running now, it meets its own finding."""
    e, go, answer, land = giver
    (was, old), (now, new) = FOUND["a criterion"], FOUND["the goal"]
    first, text = the_file(was), the_file(now)
    go(plan=first)
    answer(old)
    refused_by_its_checks(monkeypatch, go, text)
    assert step(e)["plan"] == str(P.kept(first)), "the file the held act's review is of"
    with monkeypatch.context() as m:        # …the file's findings are its person's at the landing as at the go
        m.setattr(TL._issuer, "machine_answers", lambda *a: lambda *a: pytest.fail("a machine answered the plan's finding"))
        out = land() if again == "landed" else go(plan=text)
    assert out.get("held") and out["open_findings"] == [new] and step(e)["plan"] == str(P.kept(text)), out
    assert land().get("refused")
    assert not answer(new) or not land().get("error") and len(parts(e)) == 2


@pytest.mark.parametrize("became", ["rewritten", "deleted"])
@pytest.mark.parametrize("kept", ["as it is", "before it kept what it carried"])
def test_a_go_its_checks_refused_is_held_whatever_became_of_its_file(monkeypatch, giver, became, kept):
    """The go is landed as it was given: an edited file is no planner's, and any review of the split passed for its own. A go
    kept by an earlier build, its file gone, is read by the doors."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient", names=("g",)))
    e, go, answer, land = giver
    (was, old), (now, new) = FOUND["a criterion"], FOUND["the goal"]
    go(plan=the_file(was))
    answer(old)
    path = P.kept(the_file(now))
    refused_by_its_checks(monkeypatch, go, str(path))
    path.write_text(path.read_text(encoding="utf-8").replace("part b", "part b!"), encoding="utf-8") if became == "rewritten" else path.unlink()
    if kept != "as it is":
        rec = e.authorings.kept_record(ROOT)
        rec["build"].pop("carried")
        e._storage.store_critique(TaskId(f"{KEPT}{ROOT}"), json.dumps(rec))
    out = land()
    assert out.get("held") and (new if kept == "as it is" else "g") in out["open_findings"] and e.graph.get_task(ROOT) is None, out


#: what his words at the go ask that the plan does not carry, his reason to run it as it stands
ASKED = dict(user_said="go, and it must print a total line", dispute="I check the total")


def the_go_reads(monkeypatch):
    """A scripted reader of the go's words: they ask a total line, and a banner left to contact."""
    asks = gap("a total line")
    monkeypatch.setattr(TL._critic_runner, "words_decided", lambda scratch, task, llm, review, us, only: ({
        "goal_reading": {**review["goal_reading"], "open": [asks], "read": [u["id"] for u in us]}, "residue": [gap("a banner")],
        "goal_obligations": [asks]}, (asks,)))


def on_record(e) -> dict:
    """What the goal's review keeps of his words: the demand, his answer, the words read, what acceptance is told."""
    r = e.get_critique(ROOT)
    return {"demand": [g["obligation"] for g in r["undecided_obligations"]], "told": owners_answers(r),
            "contact": [g["obligation"] for g in r["residue"]],
            "answers": {k: (d.get("kind"), d["why"], d["by"]) for k, d in r["disputes"].items()},
            "read": r["goal_reading"]["read"], "said": [(u["id"], u["said"]) for u in e.utterances_of(e.graph.get_task(ROOT))]}


@pytest.mark.parametrize("file", ["kept", "deleted"])
@pytest.mark.parametrize("held_before", ["nothing", "another plan", "the same plan"])
@pytest.mark.parametrize("second", ["clean", "a conflict"])
def test_a_go_its_checks_refused_lands_with_his_words_and_his_reason(monkeypatch, second, held_before, file):
    the_go_reads(monkeypatch)
    review, key = (READ, None) if second == "clean" else FOUND[second]
    records = []
    for refused in (False, True):
        e, text = _engine(), the_file(review)
        go = lambda e=e, **kw: door(STANDING, "auto_decompose", e, **kw)
        if held_before != "nothing":
            go(plan=text if held_before == "the same plan" and key else the_file(FOUND["a part"][0]))
        if refused:
            refused_by_its_checks(monkeypatch, lambda **kw: go(**kw, **ASKED), text)
            if file == "deleted":
                P.kept(text).unlink()
            out = go(root_id="root", land=True)
        else:
            out = go(plan=text, **ASKED)
        if key:
            assert out.get("held") and out["open_findings"] == [key], out
            door(STANDING, "dispute_finding", e, "root", key, WHY, draft=True)
            out = go(root_id="root", land=True)
        assert not out.get("error") and len(parts(e)) == 2, out
        records.append(on_record(e))
        e.stop()
    assert records[0] == records[1], records
    his = records[1]
    assert his["demand"] == ["a total line"] and his["contact"] == ["a banner"] and ("go1", ASKED["user_said"]) in his["said"] and "go1" in his["read"], his
    assert his["answers"]["undecided: a total line"] == ("explore", ASKED["dispute"], "user") and "total line" in str(his["told"]), his


def test_a_go_kept_with_his_answer_is_his_to_land(monkeypatch):
    """Landed by another, his answer would be recorded as the other's, or nowhere: refused before anything is held."""
    the_go_reads(monkeypatch)
    e, text = _engine(), the_file(READ)
    refused_by_its_checks(monkeypatch, lambda **kw: door(STANDING, "auto_decompose", e, **kw, **ASKED), text)
    was = e.authorings.kept_record(ROOT)
    out = door(AGENT, "auto_decompose", e, root_id="root", land=True)
    assert out["refused"] and "user's" in out["error"] and "refine_plan(plan=" in out["error"] and "A go of your own" not in out["error"], out
    assert not e.drafts.ids() and e.authorings.kept_record(ROOT) == was and e.graph.get_task(ROOT) is None
    assert not door(STANDING, "auto_decompose", e, root_id="root", land=True).get("error")
    assert on_record(e)["answers"]["undecided: a total line"] == ("explore", ASKED["dispute"], "user")
    e.stop()


def test_a_file_handed_in_lands_over_no_review_it_says_it_carries(monkeypatch):
    """A `[review]` line is no record that the system's review ran: refused over its checks and landed, the file is read."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient", names=("g",)))
    e, text = _engine(), the_file(READ).replace("part b", "part b as he wrote it")
    go = lambda **kw: door(STANDING, "auto_decompose", e, **kw)
    assert not TL.reviewed(text)
    refused_by_its_checks(monkeypatch, go, text)
    out = go(root_id="root", land=True)
    assert out.get("held") and out["open_findings"] == ["g"] and e.graph.get_task(ROOT) is None, out
    e.stop()


def test_a_clean_plan_its_checks_refused_replaces_the_held_go_once_they_pass(monkeypatch, giver):
    e, go, *_ = giver
    go(plan=the_file(FOUND["a criterion"][0]))
    text = the_file(READ)
    refused_by_its_checks(monkeypatch, go, text)
    assert not e.drafts.ended()
    assert not go(plan=text).get("error") and len(parts(e)) == 2
    assert e.drafts.ended()[0]["ended"].startswith("replaced by its author's go"), e.drafts.ended()


@pytest.mark.parametrize("first,second", PAIRS, ids=[" then ".join(p) for p in PAIRS])
def test_a_standing_nodes_split_is_held_on_the_second_plans_finding_too(monkeypatch, first, second):
    """A split held on a node may carry acts of its holder's beside the plan: there what was found before stands by its text."""
    e = _engine()
    with monkeypatch.context() as m:
        splits_before_the_draft_gate(m)
        _goal(e, holder="user")
    (was, old), (now, new) = FOUND[first], FOUND[second]
    go = lambda text: door(STANDING, "auto_decompose", e, plan=text, root_id="kid")
    assert go(the_file(was))["open_findings"] == [old]
    out = go(the_file(now))
    assert out.get("held") and set(out["open_findings"]) == {old, new} and not parts(e, "kid"), out
    e.stop()
