"""Each goal criterion a repair removed, reworded or loosened since the plan's first draft stands where the go is given — the
plan's file, the answer that hands the plan over, its page — with its text before and after and the result it no longer
refuses, or that the readings named none: he accepts the goal's criteria by his go, so he sees what left them (§10.1). By
identity: no change is hidden by a label or by what a reply left blank, and what the admission never took was no part of it.

Histories: G6, G11, G13, G14, G15, G25–G29, G35, G36, G37, G44 of the design's list.

CONTROLS (each run, each red): the key left out of the file, of either answer, of the page, of the MCP text, of the answer that
builds a project; an entry dropped where no result was named; a longer bound read as standing; a shorter one as taken; a
refused check counted as a line; the drafting's trim listed; a description rebuilt from the clauses named."""
from __future__ import annotations

import copy
import html

import pytest

import gfso.decompose as D
from gfso import tools_llm as TL
from gfso.critic.runner import criterion_digest
from gfso.decompose import artifact as A, goal_cuts as G
from gfso.mcp.server import _the_go_says
from gfso.mcp.text import answer, answer_text
from tests.engines import _engine
from tests.test_a_goals_cut_never_goes_below_his_words import BOTH, DROP, _project, clauses, names
from tests.test_an_over_strict_goal_is_repaired_at_the_goal import (  # noqa: F401 — the fixtures
    ALIGN, BOTH_HIS, COLUMNS, COUNTS, REFUSED, RESULT, STRICT, WC, Model, author, crit, cuts_in, fold, goal_of, held, kept_in, mended,
    plan_of, refine, said_of, scripted, turns)
from tests.test_the_answers_keep_their_regulation import _regulation, budget
from tests.test_the_go_only_adds_to_the_plan import GOAL, _probe
from tests.test_the_plan_page_says_what_the_review_left import sections

HEAD, KEPT = "What a repair cut from the goal's criteria — a note can ask for it back", "What of the goal was kept against a repair"


HIS_MOVE = ("It stays while your words are those it was read under. After any later note of yours, a repair that tries to cut it has it "
            "read again over all your words. A note of yours can give it up, sent in the client the plan was asked in")
UNSETTLED = ("It stays: whether your words ask for it was not settled. A repair that tries to cut it again has it read again, or a note of "
             "yours gives it up")
raw_page = lambda x: html.escape(html.unescape(x), quote=False).replace("&lt;", "<").replace("&gt;", ">")


def blank(user):
    """A reader that finds the line not asked and names no result."""
    return {"items": [{"n": str(i), "stated": False, "admits": ""} for i in range(1, 9)]}


def everywhere(tmp_path, monkeypatch, text) -> list:
    """The cuts the file `text` names — the same in the answer that hands it over, in that answer's text at the MCP door though
    the file is too long for it, and on its page, each with both its texts and what decided each line."""
    # …TOML has no null: what was not read is left out of the file, and null where it is served
    cuts, kept = [{"no_longer_checked": None, **e} for e in cuts_in(text)], [k for k in kept_in(text) if "left" in k]
    out = TL._plan_written(text)
    assert (out.get("goal_cuts") or []) == cuts and (out.get("goal_kept") or []) == kept
    assert ("goal_cuts" in out["say"]) == bool(cuts) and (f"{len(kept)} line(s) of the goal stand kept" in out["say"]) == bool(kept)
    said = answer_text("plan", {k: v for k, v in out.items() if k != "text"}, {})
    monkeypatch.setattr(TL._kept, "written", lambda project: {"path": out["path"], "at": 0, "text": text})
    served = TL.written_plan("p")
    assert served["goal_cuts"] == cuts and served["goal_kept"] == kept
    page = sections(tmp_path, **{k: v for k, v in served.items() if k not in ("goal", "written_at")})[0]
    assert (HEAD in page) == bool(cuts) and (KEPT in page) == bool(kept), page.keys()
    for e in cuts:
        assert set(e) == {"criterion", "before", "after", "no_longer_checked", "gone"} and e["before"] and e["gone"]
        checked = e["no_longer_checked"]
        for where in (said, page[HEAD]):
            assert all(x in where for x in [e["criterion"], checked or "", *e["before"], *(e["after"] or ["(removed)"]),
                                            *(g["said"] for g in e["gone"])]), where
            assert ("no longer checked: " in where) == any(x["no_longer_checked"] for x in cuts)
            assert ("what is no longer checked was not read" in where) == any(x["no_longer_checked"] is None for x in cuts)
            assert "used to refuse" not in where and "accepts the goal" not in where and "puts it back" not in where
    for k in kept:
        assert all(x in page[KEPT] for x in [k["criterion"], k["line"], k["why"], *(k["left"] or ["(removed)"])]), page[KEPT]
        # …his move in his own terms, not an agent's call; the row without the mark its line starts with
        assert "act_as" not in page[KEPT] and f"<span>{html.escape(k['criterion'] + ': ' + k['line'].removeprefix('- '), quote=False)}" in raw_page(page[KEPT])
        assert (HIS_MOVE if "words" in k else UNSETTLED) in page[KEPT]
    if kept:
        assert list(page).index(KEPT) == list(page).index("What the goal is accepted by — agreed before the go") + 1
    return cuts


def test_a_line_read_twice_as_not_asked_is_shown_with_its_result(refine, tmp_path, monkeypatch):
    """G6, G15."""
    (e,) = everywhere(tmp_path, monkeypatch, refine(Model([fold(COUNTS)], cut=turns(False, False)), plan_of(STRICT)))
    assert (e["before"], e["after"], e["no_longer_checked"]) == (said_of(STRICT), said_of(COUNTS), RESULT)
    assert [(g["said"], "kept_before" in g) for g in e["gone"]] == [(G.CUT, False)]
    (e,) = everywhere(tmp_path, monkeypatch, refine(Model([DROP], cut=turns(False, False)), BOTH))
    assert e["after"] == [] and e["before"] == said_of(COLUMNS) and len(e["gone"]) == 2


@pytest.mark.parametrize("now", [{**WC, "expect": "o"}, {**WC, "command": "make -s && ./wc2 {inputs}/a.c"}, {**WC, "exact": False}],
                         ids=["G11 loosened", "G13 respelled", "a part for the whole"])
def test_a_change_no_result_was_named_for_is_shown_as_that(author, tmp_path, monkeypatch, now):
    """Under the same label, the reader's `admits` left blank: in no list before."""
    fix = {"root_criteria": [crit("counts", "counts match wc", now)], "subtasks": mended()}
    (e,) = everywhere(tmp_path, monkeypatch, author(Model(fixes=[fix], cut=blank), plan_of(COUNTS, broken=True)))
    assert e["no_longer_checked"] == "" and [g["said"] for g in e["gone"]] == [G.CHANGED]
    assert e["before"] == said_of(COUNTS) and e["after"] == said_of(crit("counts", "counts match wc", now))


def test_words_changed_are_shown(refine, tmp_path, monkeypatch):
    (e,) = everywhere(tmp_path, monkeypatch, refine(Model([fold({**COUNTS, "description": "prints the counts"})], cut=blank), plan_of(COUNTS)))
    assert (e["before"][0], e["after"][0]) == ("counts match wc", "prints the counts")


@pytest.mark.parametrize("was, now, told", [(5, 600, "600 s, and it was 5 s"), (None, 600, "600 s, and it was 60 s"), (5, None, "60 s, and it was 5 s"),
                                            (600, 5, None), (600, None, None), (60, None, None), (None, 60, None)])
def test_a_bound_made_longer_is_read_and_shown_with_both(author, tmp_path, monkeypatch, was, now, told):
    """G14."""
    at = lambda b: crit("counts", "counts match wc", {**WC, **({"bound_s": b} if b else {})})
    llm = Model(fixes=[{"root_criteria": [at(now)], "subtasks": mended()}], cut=blank)
    cuts = everywhere(tmp_path, monkeypatch, author(llm, plan_of(at(was), broken=True)))
    assert bool(llm.cuts_read) == bool(told) and [told in g["said"] for e in cuts for g in e["gone"]] == ([True] if told else [])


def test_a_line_that_moved_to_another_criterion_stands(refine, tmp_path, monkeypatch):
    """By identity, whatever its criterion is called: nothing read, nothing listed; a label is no part of a check."""
    renamed = {**fold(drop=["columns"]), "add_root_criteria": [{**COLUMNS, "name": "table", "check": [{**ALIGN, "behaviour": "the table"}]}],
               "add_mappings": [{"criterion": "table", "child_id": "core"}]}
    text = refine(Model([renamed], cut=turns()), BOTH)
    assert "table" in names(text) and everywhere(tmp_path, monkeypatch, text) == []


def test_what_is_kept_is_shown_with_why_and_what_the_repair_would_have_left(refine, tmp_path, monkeypatch):
    for said in ((True,), (None, None, None)):
        text = refine(Model([fold(COUNTS)], cut=turns(*said)), plan_of(STRICT))
        assert everywhere(tmp_path, monkeypatch, text) == [] and [k["left"] for k in kept_in(text)] == [said_of(COUNTS)]


# ── a draft the admission refuses ────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("cut", [BOTH_HIS, turns(None, None, None)], ids=["perfect", "silent"])
@pytest.mark.parametrize("place", ["file", "project"])
def test_a_refused_addition_goes_back_to_the_admitted_text_and_the_plan_starts(author, monkeypatch, tmp_path, cut, place):
    """G25."""
    fix = {"root_criteria": [crit("counts", "counts match wc", WC, REFUSED)], "subtasks": mended()}
    llm, drafted = Model(fixes=[fix, fix], cut=cut), plan_of(COUNTS, broken=True)
    if place == "file":
        text = author(llm, drafted)
        assert everywhere(tmp_path, monkeypatch, text) == [] and goal_of(text)["counts"] == said_of(COUNTS) and held(text) == {}
        assert A.parse(text)["review"]["taken_back"] == ["root / counts goes back to its admitted text"]
        assert len(A.parse(text)["spec"]["subtasks"]) == 2 and TL._plan_written(text).get("refused_by_the_go") is None
    else:
        monkeypatch.setattr(D, "decompose_spec", lambda *a, **k: copy.deepcopy(drafted))
        res = D.decompose_into(_engine(), GOAL, llm=llm)
        assert len(res.spec["subtasks"]) == 2 and res.goal_cuts == {}
    assert llm.cuts_read == []


def test_a_check_replaced_by_one_the_admission_refuses_returns_and_is_no_cut(author, tmp_path, monkeypatch):
    """G26: even where the readings let it go."""
    fix = {"root_criteria": [crit("counts", "counts match wc", REFUSED)], "subtasks": mended()}
    text = author(Model(fixes=[{}, fix], cut=turns(False, False)), plan_of(COUNTS, broken=True))
    assert goal_of(text)["counts"] == said_of(COUNTS) and everywhere(tmp_path, monkeypatch, text) == []


@pytest.mark.parametrize("asked", [True, False], ids=["stated", "not asked"])
def test_a_new_criterion_never_admitted(refine, tmp_path, monkeypatch, asked):
    """G27: on «stated» the plan is kept whole and refused; else it leaves, said as what no admission took."""
    new = {"add_root_criteria": [crit("columns", "columns line up", REFUSED)], "add_mappings": [{"criterion": "columns", "child_id": "core"}]}
    text = refine(Model([new], cut=turns(*((True,) if asked else (False, False)))), plan_of(COUNTS))
    assert ("columns" in names(text)) is asked and everywhere(tmp_path, monkeypatch, text) == []
    p = A.parse(text)["review"]
    assert ("goal_refused" in p) is asked and any("columns leaves" in x for x in p.get("taken_back") or ()) is not asked


@pytest.mark.parametrize("said", [(None,) * 3, (True, False, False), (False, False)], ids=["silent", "stated, then not", "not stated"])
@pytest.mark.parametrize("parts", [False, True], ids=["one node", "two parts"])
def test_a_mend_takes_nothing(author, tmp_path, monkeypatch, parts, said):
    """G28, G29: the draft's one refused check given again in a form the admission takes — no reading, and the plan is main's."""
    drafted = plan_of(crit("counts", "counts match wc", WC, REFUSED), parts=parts)
    llm = Model(fixes=[{"root_criteria": [STRICT]}], cut=turns(*said))
    text = author(llm, drafted)
    assert llm.cuts_read == [] and everywhere(tmp_path, monkeypatch, text) == [] and goal_of(text)["counts"] == said_of(STRICT)
    assert len(A.parse(text)["spec"]["subtasks"]) == (2 if parts else 0) and not any(k.startswith("goal_") and k not in (
        "goal_reading", "goal_obligations") for k in A.parse(text)["review"])
    monkeypatch.setattr(D, "decompose_spec", lambda *a, **k: copy.deepcopy(drafted))
    again = Model(fixes=[{"root_criteria": [STRICT]}], cut=turns(*said))
    assert [len(c["check"]) for c in D.decompose_into(_engine(), GOAL, llm=again).spec["root_criteria"]] == [2, 1] and again.cuts_read == []


# ── in a project, and what stays as it is ────────────────────────────────────────────────────────────────────────

def test_the_answer_that_builds_a_project_tells_the_cut(scripted, monkeypatch):
    """G35: no go stood between the cut and the build."""
    llm = Model(fixes=[{**DROP, "subtasks": mended()}], cut=turns(False, False))
    scripted(llm, plan_of(COLUMNS, COUNTS, broken=True))
    out, e = _project(monkeypatch, llm, request=GOAL)
    assert e.graph.get_task(D.TaskId("root")) is not None and [x["criterion"] for x in out["goal_cuts"]] == ["columns"]
    assert "«columns» was removed" in _the_go_says(out) and RESULT in _the_go_says(out)


def test_the_answer_of_a_plan_nothing_was_built_of_names_its_file_and_what_the_go_refuses(scripted, monkeypatch):
    """The move its `say` names is made from the answer the agent reads: the plan's path and the refusals are its note's. A go
    or an authoring that built names no file, and is said as a build."""
    drafted = plan_of(COUNTS)
    drafted["root_criteria"][0]["check"] = [REFUSED]
    scripted(llm := Model(cut=turns(True)), drafted)
    out, e = _project(monkeypatch, llm, request=GOAL)
    assert e.graph.get_task(D.TaskId("root")) is None and "plan=path" in out["say"]
    said = answer_text("auto_decompose", out)
    (refused,) = out["refused_by_the_go"]
    assert out["path"] in said and f"refused by the go: {refused}" in said and out["text"] in said and "accepted" not in said.splitlines()
    form, (_, room, _) = answer("auto_decompose", out), _regulation()[1]["plan"]
    assert out["holes"] == [] and form.form == "plan" and len(said) <= budget(room, form.units) + form.units["say"]
    for kw in (dict(request=GOAL), dict(plan=A.render(GOAL, plan_of(COUNTS)))):
        scripted(llm := Model(), plan_of(COUNTS))
        built, _ = _project(monkeypatch, llm, **kw)
        assert built["root_id"] == "root" and "path" not in built
        assert answer_text("auto_decompose", built).splitlines()[-1] == "accepted · parts 2"


@pytest.mark.parametrize("drafted, authored, refined", [(plan_of(COUNTS, parts=False), 9, 8), (plan_of(COUNTS), 12, 11)],
                         ids=["G36 one node", "G37 two parts"])
def test_a_plan_no_repair_cuts_pays_nothing_and_its_file_is_as_before(author, refine, drafted, authored, refined):
    """The counts are those of the build before the goal's record was kept; no key of it stands in the file."""
    text = author(first := Model(), drafted)
    later = refine(second := Model([{"add_scope": [{"item": "options", "why_out": ""}]}]), text)
    assert (len(first.calls), len(second.calls)) == (authored, refined) and first.cuts_read == second.cuts_read == first.passed == second.passed == []
    assert not any(k in x for x in (text, later) for k in ("goal_cuts", "goal_base", "goal_kept", "goal_findings", "goal_refused"))


@pytest.mark.parametrize("words, named, left", [
    ("counts match wc; in green", ["counts match wc", "in green"], "counts match wc"),
    ("counts match wc; its columns line up; in green", ["counts match wc", "in green"], "counts match wc; its columns line up"),
    ("counts match wc, in green, as the goal states", ["counts match wc", "in green"], "counts match wc, as the goal states"),
    ("counts match wc in Green", ["counts match wc", "in green"], "counts match wc in Green"),
    ("counts match wc; not in green; in green", ["counts match wc", "not in green", "in green"], "counts match wc; not in green"),
    ("counts match wc; in greenish; in green", ["counts match wc", "in greenish", "in green"], "counts match wc; in greenish"),
    ("counts match wc in green", ["counts match wc", "in green"], "counts match wc in green"),
    ("in green. Counts match wc.", ["Counts match wc", "in green"], "Counts match wc."),
    ("Counts match wc. in green. Aligned.", ["Counts match wc.", "in green.", "Aligned."], "Counts match wc. Aligned.")],
    ids=["G36 its own", "G44 beside one the split left out", "between commas", "not there word for word", "the end of another clause",
         "the start of another clause", "no clause of its own", "the first sentence", "a sentence with its stop"])
def test_the_drafting_takes_a_clauses_own_words_and_no_more(author, tmp_path, monkeypatch, words, named, left):
    """…and what it trims before the goal first goes to the admission is no cut: it stood in no plan."""
    monkeypatch.setattr(D, "unpinned_clauses", lambda e, t, llm, crits, read, stage: {criterion_digest(c): [
        {"clause": x, "admits": f"not: {x}", "pinned": x.strip(".") != "in green"} for x in named] for _, c in crits if c.name == "counts"})
    text = author(Model(), plan_of(crit("counts", words, WC), parts=False))
    assert goal_of(text)["counts"][0] == left and everywhere(tmp_path, monkeypatch, text) == []
