"""A part given again under its own id in a later round than the one that removed it is compared with its text as the person was last
shown it: each sentence that text has lost is one a repair took out, kept where it stood unless his words are twice read as not stating
it. Compared with nothing, the way round «no sentence leaves a part unread» was two rounds long.

CONTROL (each run, each red — `cuts.Cuts`): the parts that left not written in the file (`GONE`), or not read from it → every one; what was
cut of it since asked again → the cut one's, or taken out of the text it is asked in → the whole text's;
the sentences listed unread by an earlier build not taken for its text → the
earlier build's; a «not stated» of one going kept for the next → the last."""
import pytest

from gfso.decompose.cuts import CUT, GONE, KEPT, LEFT, STATED as WHY_STATED
from tests.test_a_gone_parts_sentences_are_read import CASE, HELD, READS, THEN, by_place
from tests.test_his_demand_is_not_cut_from_a_part import (BAD, COUNTS, HIS, NOT, OWN, SILENT, STATED, asked, core, cut, drafted, filed,  # noqa: F401
                                                          holds, kept, named_once, plans, said, split_in_two)


def given_back(plan, says):
    """A fold that puts `core` of `plan` back, described as `says`, for the two parts `split_in_two` made of it."""
    io = core({"spec": plan}, "io")
    return {"remove_subtask_ids": ["bytes", "exits"], "add_subtasks": [{**core({"spec": plan}), "description": says}], "update_subtasks": [io],
            "add_mappings": plan["mappings"], "add_deps": plan["deps"]}


def _split(plans, read, *carried, says=(COUNTS, HIS)):
    plan = drafted(says=says)
    p, llm, text = plans.refine(filed(plan), {**OWN, HIS: read}, split_in_two(plan, *carried), finds={})
    assert "core" not in {k["id"] for k in p["spec"]["subtasks"]}, "the case itself"
    return plan, p, llm, text


@READS
@pytest.mark.parametrize("between", [0, 1], ids=["the next round", "one between"])
def test_what_it_lost_while_it_stood_in_another_part_is_read_and_kept_where_it_stood(plans, read, why, calls, between):
    plan, p, llm, text = _split(plans, NOT, COUNTS, HIS)
    assert llm.read == [] and not {CUT, KEPT} & set(p["review"]), "carried word for word, nothing has left"
    for _ in range(between):
        p, llm, text = plans.refine(text, {}, {"name": "x"}, "", finds={})
        assert llm.read == []
    p, llm, text = plans.refine(text, {HIS: read, "Reads a file.": NOT}, given_back(plan, COUNTS), "", finds={})
    assert {k["id"] for k in p["spec"]["subtasks"]} == {"core", "io"}
    place = [w for w, xs in llm.read if HIS[:-1] in xs]
    assert f"{COUNTS} ⟦{HIS[:-1]}⟧." in place[0] and "«counting»" in place[0], "asked in the text he was shown"
    assert said(p) == (f"{COUNTS} {HIS}" if why else COUNTS) and kept(p, text) == [HIS[:-1]] * bool(why)
    assert (("core", HIS[:-1]) in cut(p)) is not bool(why) and GONE in p["review"], "the two that went in their turn"
    assert {x["id"] for x in p["review"][GONE]} == {"bytes", "exits"}


def test_one_kept_when_its_part_went_stands_in_it_again_unread(plans):
    plan, p, _, text = _split(plans, STATED, COUNTS)
    assert holds(text) == HELD
    p, llm, text = plans.refine(text, {HIS: NOT, "Reads a file.": NOT, "Counts every byte.": NOT}, given_back(plan, COUNTS), "", finds={})
    assert said(p) == f"{COUNTS} {HIS}" and kept(p, text) == [HIS[:-1]] and p["review"][KEPT][0]["why"] == WHY_STATED
    assert not any(HIS[:-1] in xs for xs in asked(llm)), "the record stands"


def test_one_cut_when_its_part_went_had_its_two_readings(plans):
    plan, p, _, text = _split(plans, NOT, COUNTS)
    assert cut(p) == [("core", HIS[:-1])]
    p, llm, text = plans.refine(text, {HIS: STATED, "Reads a file.": NOT, "Counts every byte.": NOT}, given_back(plan, COUNTS), "", finds={})
    assert said(p) == COUNTS and named_once(p, HIS[:-1]) == CUT and not holds(text) and not any(HIS[:-1] in xs for xs in asked(llm))


def test_one_kept_on_a_silence_is_asked_again_as_it_returns(plans):
    plan, _, _, text = _split(plans, SILENT, COUNTS)
    p, llm, text = plans.refine(text, {HIS: STATED, "Reads a file.": NOT, "Counts every byte.": NOT}, given_back(plan, COUNTS), "", finds={})
    assert said(p) == f"{COUNTS} {HIS}" and kept(p, text) == [HIS[:-1]] and p["review"][KEPT][0]["why"] == WHY_STATED


def test_given_back_whole_it_is_asked_nothing_and_its_text_is_the_repairs(plans):
    plan, _, _, text = _split(plans, NOT, COUNTS, HIS)
    whole = f"{HIS}  {COUNTS} Prints a line."
    p, llm, text = plans.refine(text, {"Reads a file.": NOT, "Counts every byte.": NOT}, given_back(plan, whole), "", finds={})
    assert said(p) == whole and not kept(p, text) and {s for xs in asked(llm) for s in xs} == {"Reads a file", "Counts every byte"}


@pytest.mark.parametrize("read, stays", [(STATED, True), (NOT, False)], ids=["stated", "two noes"])
def test_one_an_earlier_build_listed_unread_is_read_as_its_part_returns(plans, read, stays):
    plan = drafted(says=(COUNTS, HIS))
    p, _, _ = plans.refine(filed(plan), OWN | {HIS: NOT}, split_in_two(plan, COUNTS), finds={})
    text = filed(p["spec"], {LEFT: [{"part": "core", "sentence": HIS[:-1], "why": "not read against your words"}]})
    p, llm, text = plans.refine(text, {HIS: read, "Reads a file.": NOT, "Counts every byte.": NOT}, given_back(plan, COUNTS), "", finds={})
    assert any(HIS[:-1] in xs for xs in asked(llm)) and named_once(p, HIS[:-1]) == (KEPT if stays else CUT)
    assert (HIS[:-1] in said(p)) is stays and bool(holds(text)) is stays


def test_it_is_asked_in_the_whole_text_he_was_shown_what_was_cut_of_it_since_included(plans):
    """Shown less the sentence it speaks of, «It exits 1 then» was no one's words, and left."""
    plan = drafted(says=(CASE, THEN))
    p, _, text = plans.refine(filed(plan), by_place, split_in_two(plan, THEN), "", finds={})
    assert cut(p) == [("core", CASE[:-1])] and not kept(p, text, "exits")
    p, llm, text = plans.refine(text, by_place, given_back(plan, COUNTS), "", finds={})
    assert [w for w, xs in llm.read if THEN[:-1] in xs][0].count(f"{CASE} ⟦{THEN[:-1]}⟧.") == 1
    assert said(p) == f"{THEN}\n\n{COUNTS}" and kept(p, text) == [THEN[:-1]], "kept where it stood, what was cut staying cut"
    assert not any(CASE[:-1] in xs for xs in asked(llm)) and named_once(p, CASE[:-1]) == CUT


def test_one_cut_as_its_part_went_and_written_again_has_two_readings_of_its_own_as_it_goes_again(plans):
    """Back with the sentence and out again within one refine: no «not stated» is used twice."""
    plan, p, _, text = _split(plans, NOT, COUNTS)
    assert cut(p) == [("core", HIS[:-1])]
    back = given_back(plan, f"{COUNTS} {HIS}")
    back["add_subtasks"][0]["criteria"] = [*back["add_subtasks"][0]["criteria"], BAD]
    again = split_in_two(plan, COUNTS)
    again = {"remove_subtask_ids": ["core"], "subtasks": again["add_subtasks"] + again["update_subtasks"], "mappings": again["add_mappings"] + [
        m for m in plan["mappings"] if m["child_id"] == "io"], "deps": again["add_deps"]}
    p, llm, text = plans.refine(text, {HIS: STATED, **OWN}, back, "", finds={}, repairs=[again])
    assert {k["id"] for k in p["spec"]["subtasks"]} == {"bytes", "exits", "io"}, "the case itself"
    assert asked(llm) == [[HIS[:-1]]] and named_once(p, HIS[:-1]) == KEPT and holds(text) == HELD
