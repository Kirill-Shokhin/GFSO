"""A cut of a goal criterion stays in the plan's file, in the answer that hands the plan over and on its page through later
rounds, until its lines stand again: counted from the plan's first draft, not from the file the last round was given — an agent
may refine without him, and he would give the go on a list that does not name it.

History: G42 of the design's list. CONTROLS (each run, each red): the base taken from the file given; the base not written; what
decided a line not handed on; an entry kept though its lines stand again."""
from __future__ import annotations

import pytest

from gfso import tools_llm as TL
from gfso.decompose import artifact as A, goal_cuts as G, planning
from tests.test_a_goals_cut_never_goes_below_his_words import BOTH, DROP, loses, random_plan
from tests.test_an_over_strict_goal_is_repaired_at_the_goal import (  # noqa: F401 — the fixtures
    ALIGN, COLUMNS, COUNTS, RESULT, WC, Model, author, crit, cuts_in, fold, mended, plan_of, refine, scripted, turns)
from tests.test_each_cut_of_the_goal_is_shown_at_the_go import everywhere
from tests.test_his_demand_is_not_cut_from_a_part import plans  # noqa: F401 — the fixture
from tests.test_the_go_only_adds_to_the_plan import _probe


@pytest.mark.parametrize("way", ["drafted", "held"])
def test_a_cut_is_still_listed_after_later_rounds(author, refine, tmp_path, monkeypatch, way):
    """G42: cut in a first authoring or in a note's round; the later rounds, an agent's, are about something else."""
    text = (author(Model(fixes=[{**DROP, "subtasks": mended()}], cut=turns(False, False)), plan_of(COLUMNS, COUNTS, broken=True))
            if way == "drafted" else refine(Model([DROP], cut=turns(False, False)), BOTH))
    was = everywhere(tmp_path, monkeypatch, text)
    assert [e["criterion"] for e in was] == ["columns"] and was[0]["no_longer_checked"] == RESULT
    for more in ({"scope": [], "add_scope": [{"item": "options", "why_out": "not asked"}]}, {}):
        text = refine(Model([more]), text, note="say what is out of scope")
        assert everywhere(tmp_path, monkeypatch, text) == was
    # …a second cut is listed beside it, and one whose lines stand again is gone
    bytes_ = crit("counts", "counts match wc", _probe("./wc2 -c", "29"))
    text = refine(Model([fold(bytes_)], cut=turns(False, False)), text)
    assert sorted(e["criterion"] for e in everywhere(tmp_path, monkeypatch, text)) == ["columns", "counts"]
    text = refine(Model([{**fold(COLUMNS), "add_mappings": [{"criterion": "columns", "child_id": "core"}]}]), text)
    assert [e["criterion"] for e in everywhere(tmp_path, monkeypatch, text)] == ["counts"]
    text = refine(Model([fold(crit("counts", "counts match wc", WC, _probe("./wc2 -c", "29")))]), text)
    assert everywhere(tmp_path, monkeypatch, text) == [] and "goal_base" not in A.parse(text)["review"]


def test_the_text_after_is_the_one_that_stands_now(refine):
    """The entry is made over the goal of each file: what a later round writes under that name is its text after."""
    text = refine(Model([fold(crit("columns", "columns line up", WC))], cut=turns(False, False)), BOTH)
    text = refine(Model([fold(crit("columns", "columns line up", WC, _probe("./more", "1")))]), text)
    (e,) = cuts_in(text)
    assert any("./more" in x for x in e["after"]) and [g["line"] for g in e["gone"]] == [G.lines({"check": [ALIGN]})[0].said]


def test_a_file_the_go_refuses_hands_it_over_too(refine, tmp_path, monkeypatch):
    p = A.parse(refine(Model([DROP], cut=turns(False, False)), BOTH))
    text = A.render(p["goal"], {**p["spec"], "mappings": p["spec"]["mappings"][:1]}, p["review"])
    assert TL._plan_written(text)["refused_by_the_go"] and len(everywhere(tmp_path, monkeypatch, text)) == 1


def test_what_a_hand_took_from_the_file_is_told_as_no_reading(refine, tmp_path, monkeypatch):
    text = refine(Model([DROP], cut=turns(False, False)), BOTH)
    p = A.parse(text)
    counts = next(c for c in p["spec"]["root_criteria"] if c["name"] == "counts")
    counts["check"] = [_probe("./other", "1")]
    out = TL._plan_written(text := A.render(p["goal"], p["spec"], p["review"], p["notes"]))
    # …served as null: not read, which is not «read, and nothing given up»
    assert {e["criterion"]: e["no_longer_checked"] for e in out["goal_cuts"]} == {"columns": RESULT, "counts": None}
    assert "what is no longer checked was not read" in out["say"]
    kept = A.parse(refine(Model([{}]), text))["review"]["goal_cuts"]
    assert all("no_longer_checked" in e for e in kept if e["criterion"] == "columns") and not any("no_longer_checked" in e for e in kept if e["criterion"] == "counts")
    everywhere(tmp_path, monkeypatch, refine(Model([{}]), text))
    assert {g["said"] for e in out["goal_cuts"] if e["criterion"] == "counts" for g in e["gone"]} == {G.NO_RECORD}


def test_no_random_plan_loses_a_demand_of_his_nor_a_line_unlisted(plans, monkeypatch, tmp_path):
    """500 authorings, two notes each: his demands stand in each file, and every other line gone is listed, by what a reading said
    of it. The review is not what is tested, and is left out; what the admission says of the same few criteria is asked once each."""
    said, defects = {}, G.admission_defects
    monkeypatch.setattr(G, "admission_defects", lambda cs: said[k] if (k := repr(cs)) in said else said.setdefault(k, defects(cs)))
    monkeypatch.setattr(planning, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(planning, "_review", lambda *a, **k: {"by": "m", "semantic_covered": True})
    for seed in range(500):
        his, texts = random_plan(seed, plans, monkeypatch)
        assert [loses(his, t) for t in texts] == [[], [], []], seed
