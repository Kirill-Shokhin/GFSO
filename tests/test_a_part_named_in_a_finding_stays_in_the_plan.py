"""A part the answer of a repair or of a fold leaves out stays in the plan, also where the findings the round answers mention
that part's id; a part leaves only where the answer itself removes it, said by its id in the planning's progress. Measured on a live two-part plan (2026-12-28): every finding about a part
names it, so a repair that wrote again only `tocsv` deleted `stats` whole."""
import pytest

import gfso.decompose as D
from tests.support import make_engine


def crit(name, command="./prog", **kw):
    return {"name": name, "description": name, "check": [{"behaviour": "b", "command": command, "expect": "0"}], **kw}


def part(pid, *criteria):
    return {"id": pid, "name": pid, "description": pid, "writes": [f"{pid}.py"], "criteria": list(criteria)}


#: …it reads a file no input pins: the admission refuses it, the refusal naming its part
REFUSED = crit("rounds", "cat {inputs}/none.txt")


RISKS = [{"item": "outage", "predictability": "STATISTICAL", "justification": "P<1%", "invalidation": "seen", "p": 0.01,
          "impact": "waits"}]


def plan():
    return {"name": "g", "root_criteria": [crit("three lines"), crit("csv")], "accepted_risks": RISKS, "deps": [], "denial": {"p": 0.1, "justification": "j"},
            "subtasks": [part("stats", crit("mean"), REFUSED), part("tocsv", crit("numbers"))],
            "mappings": [{"criterion": "three lines", "child_id": "stats"}, {"criterion": "csv", "child_id": "tocsv"}]}


def repaired(monkeypatch, *answers, spec=None):
    """The repair rounds before the build over `spec`, the repairer answering `answers`: (plan, findings, progress)."""
    told, said, answers = [], [], iter(answers)
    monkeypatch.setattr(D, "audit_fix", lambda llm, req, sp, problems, ex, **_: told.append(problems) or next(answers, {}))
    out = D._repaired_before_build(spec or plan(), "req", None, "", said.append, False,
                                   D._Agreement(None, make_engine(), "root", "req", False, False))
    return out, told, said


def folded(monkeypatch, spec, patch):
    """One refine round over `spec` as built, its fold answering `patch`: (plan, progress)."""
    said, e = [], make_engine()
    e.start()
    try:
        D._build_verified(spec, "req", e, "root", "user", llm=None)
        monkeypatch.setattr(D, "audit_fold", lambda *a, **k: patch)
        monkeypatch.setattr(D, "audit_fix", lambda *a, **k: {})
        _, spec, _ = D._refine_round(e, "req", "root", "user", None, progress=said.append, findings="stats's criteria do not secure three lines",
                                     agree=D._Agreement(None, e, "root", "req", False, False))
    finally:
        e.stop()
    return spec, said


ids = lambda spec: [k["id"] for k in spec["subtasks"]]


def test_a_part_every_finding_names_stays_where_the_answer_leaves_it_out(monkeypatch):
    spec, told, _ = repaired(monkeypatch, {"subtasks": [part("tocsv", crit("numbers", "./prog --n"))]})
    assert any("stats" in x for x in told[0]), "the case itself: the finding names the part"
    assert sorted(ids(spec)) == ["stats", "tocsv"]
    assert "mean" in [c["name"] for k in spec["subtasks"] if k["id"] == "stats" for c in k["criteria"]]


def test_a_root_criterion_a_finding_names_stays_too(monkeypatch):
    spec, told, _ = repaired(monkeypatch, {"root_criteria": [crit("csv", "./prog --csv")]},
                             spec={**plan(), "root_criteria": [crit("rounds"), crit("csv")]})
    assert any("rounds" in x for x in told[0]), "the case itself"
    assert sorted(c["name"] for c in spec["root_criteria"]) == ["csv", "rounds"]


@pytest.mark.parametrize("again", [{}, {"subtasks": [part("tocsv", crit("numbers", "./prog --n"))]}])
def test_a_part_leaves_with_its_mappings_and_said_by_name_where_the_answer_removes_it(monkeypatch, again):
    spec, _, said = repaired(monkeypatch, {"remove_subtask_ids": ["stats"], **again})
    assert ids(spec) == ["tocsv"] and [m["child_id"] for m in spec["mappings"]] == ["tocsv"]
    assert any(x.startswith("repair: removed by the patch") and "-D stats" in x for x in said), said


BUILT = {**plan(), "subtasks": [part("stats", crit("mean")), part("tocsv", crit("numbers"))]}
#: …a fold's answer names a part as the graph's projection does
TOCSV = {**part("tocsv", crit("numbers", "./prog --n")), "id": "root.tocsv"}


def test_a_part_a_folds_answer_leaves_out_stays(monkeypatch):
    spec, said = folded(monkeypatch, BUILT, {"update_subtasks": [TOCSV]})
    assert sorted(ids(spec)) == ["stats", "tocsv"] and any("ops: ~D tocsv" in x for x in said), said
    (stats,) = (k for k in spec["subtasks"] if k["id"] == "stats")
    assert [c["name"] for c in stats["criteria"]] == ["mean"]


def test_a_part_a_folds_answer_removes_leaves_and_is_said_by_its_id(monkeypatch):
    spec, said = folded(monkeypatch, BUILT, {
        "remove_subtask_ids": ["root.stats"], "update_subtasks": [TOCSV],
        "add_mappings": [{"criterion": "three lines", "child_id": "root.tocsv"}]})
    assert ids(spec) == ["tocsv"] and {m["child_id"] for m in spec["mappings"]} == {"tocsv"}
    assert any("-D stats" in x for x in said), said


@pytest.mark.parametrize("beside", [[REFUSED], []], ids=["another still refused", "nothing else refused"])
def test_a_part_whose_every_criterion_the_answer_removes_stays(monkeypatch, beside):
    """Removing each criterion of a part is not removing the part: at the end of the rounds what of it was admitted
    comes back, said, and the part is built — left empty, it went unsaid with its mapping (a critic's probe)."""
    empties = {"remove_subtask_criteria": [{"child_id": "stats", "criterion": n} for n in ("mean", "rounds")]}
    spec, _, said = repaired(monkeypatch, {}, empties, spec={**plan(), "subtasks": [
        plan()["subtasks"][0], part("tocsv", crit("numbers"), *beside)]})
    assert [(k["id"], [c["name"] for c in k["criteria"]]) for k in spec["subtasks"]] == [("stats", ["mean"]), ("tocsv", ["numbers"])]
    assert {m["child_id"] for m in spec["mappings"]} == {"stats", "tocsv"} and "stats / mean comes back" in said[-1], said


@pytest.mark.parametrize("beside", [[REFUSED], []], ids=["another still refused", "nothing else refused"])
def test_a_criterion_the_admission_refused_does_not_come_back(monkeypatch, beside):
    empties = {"remove_subtask_criteria": [{"child_id": "stats", "criterion": n} for n in ("mean", "rounds")]}
    spec, _, said = repaired(monkeypatch, {}, empties, spec={**plan(), "subtasks": [
        plan()["subtasks"][0], part("tocsv", crit("numbers"), *beside)]})
    assert not D.admission_refusals(spec) and "stats / rounds leaves" in said[-1] and "rounds comes back" not in said[-1], said


@pytest.mark.parametrize("answers", [(), ({}, {"subtasks": [part("tocsv", crit("numbers", "./prog --n"))]})],
                         ids=["no answer", "an answer about another part"])
def test_a_part_written_with_no_criterion_is_given_none_of_its_namesakes(monkeypatch, answers):
    """No answer emptied it: written so beside a part of the same id, it was read as emptied and took that one's criteria,
    and a plan the admission refused was built (2026-12-29). It stays empty, and the build refuses it (§2.2)."""
    twice = {**plan(), "subtasks": [part("stats", crit("mean")), part("stats"), part("tocsv", crit("numbers"))]}
    spec, _, said = repaired(monkeypatch, *answers, spec=twice)
    assert [] in [k["criteria"] for k in spec["subtasks"] if k["id"] == "stats"], spec["subtasks"]
    assert any("no criterion" in x for x in D.admission_refusals(spec)) and "comes back" not in "".join(said)


@pytest.mark.parametrize("stats", [[REFUSED], []], ids=["its one criterion refused, then removed", "never had one"])
def test_a_part_with_nothing_ever_admitted_is_said_by_its_id(monkeypatch, stats):
    spec, _, said = repaired(monkeypatch, {}, {"remove_subtask_criteria": [{"child_id": "stats", "criterion": "rounds"}]},
                             spec={**plan(), "subtasks": [part("stats", *stats), part("tocsv", crit("numbers"), REFUSED)]})
    assert ids(spec) == ["tocsv"] and "stats leaves: the part goes with it" in said[-1], said


def test_a_removal_from_what_the_plan_does_not_carry_is_none():
    bare = {k: v for k, v in plan().items() if k not in ("mappings", "deps")}
    assert D._patched(bare, {"remove_mappings": [{"criterion": "csv", "child_id": "tocsv"}],
                             "remove_deps": [{"from": "stats", "to": "tocsv"}]}) == bare


def test_a_finding_about_what_the_answer_removed_is_not_handed_to_the_next_round():
    """CONTROL: drop `agree.forget_gone(spec)` after the patch and the next round is told of a criterion that is gone."""
    agree = D._Agreement(None, make_engine(), "root", "req", False, False)
    agree.found[("stats", "mean")] = ("stats / criterion mean: denied by its own check", "check")
    with pytest.MonkeyPatch.context() as m:
        told, answers = [], iter([{"remove_subtask_criteria": [{"child_id": "stats", "criterion": n} for n in ("mean", "rounds")]}])
        m.setattr(D, "audit_fix", lambda llm, req, sp, problems, ex, **_: told.append(problems) or next(answers, {}))
        D._repaired_before_build({**plan(), "subtasks": [part("stats", crit("mean"), REFUSED, crit("max")), plan()["subtasks"][1]]},
                                 "req", None, "", None, False, agree)
    assert len(told) == 1, told
