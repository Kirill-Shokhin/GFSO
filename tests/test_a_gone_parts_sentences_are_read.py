"""A sentence of a part that left the plan, standing word for word in no part of it, is read over the person's words once, over the
plan the rounds leave: listed as cut where they are twice read as not stating it, and otherwise an open finding of the plan that holds
the go until a check is found to refuse its result. Listed unread, making the part again was the cheapest way to drop his demand.

CONTROL (each run, each red — `cuts.Cuts`, `_Agreement.heard_again`): `planning.author` not calling `heard_again` → every authoring's; a part
a repair took out not noted → the one node's; what stands in another part read too → the split's; a kept one read again → the recorded
one's; one reading enough → «a no then …»; not kept after its answer → every kept one; what was not built not noted, by `_build_verified` →
the authorings' of a refused split, by `_refined` → a refine's; noted where the rounds end alone → those of a next round; noted from the file, not from
what was to be built → the one a repair wrote; only the parts
these rounds took out asked of → the four of a later round; parts told apart by their id alone → the one id's; which of that id not written → its later
round's; what was asked of a gone part asked again → «not asked again» of the silence's. That a part back in the plan is asked nothing as gone is held by `test_a_part_removed_and_given_again_within_one_refine_too`."""
import functools

import pytest

import gfso.decompose as D
from gfso import tools_llm as TL
from gfso.critic.runner import OWN_WORDS
from gfso.decompose import planning
from gfso.decompose.cuts import CUT, DIFFER, ENDED, GONE, KEPT, LEFT, NO_ANSWER, STATED as WHY_STATED
from tests.test_his_demand_is_not_cut_from_a_part import (BAD, BOTH, COUNTS, EXIT2, HIS, NO_PARTS, NOT, OPENS, OWN, SILENT, STATED, YES, asked,  # noqa: F401
                                                          core, cut, drafted, filed, folded, holds, kept, named_once, patched, plans, said,
                                                          split_in_two)
from tests.test_an_over_strict_goal_is_repaired_at_the_goal import ALIGN, REFUSED, crit
from tests.test_the_go_only_adds_to_the_plan import _probe

OUT = "Prints the count on one line."
HELD = [f"undecided: [root.core] {HIS[:-1]}"]
EXIT1 = {**EXIT2, "description": "exits 1 on a missing file", "check": [_probe("./miss_test", "1")]}
READS = pytest.mark.parametrize("read, why, calls", [(STATED, WHY_STATED, 1), (BOTH, DIFFER, 1), ((NOT, STATED), DIFFER, 2), (SILENT, NO_ANSWER, 2),
                                                     ((NOT, SILENT), NO_ANSWER, 3), (NOT, None, 2)],
                                ids=["stated", "both ways", "a no then a yes", "no answer", "a no then none", "two noes"])


def _ends(p, llm, text, why, calls, sentence=HIS[:-1]):
    readings = [xs for xs in asked(llm) if sentence in xs]
    assert len(readings) == calls and all("⟦" in w for w, _ in llm.read) and LEFT not in p["review"]
    if why:
        (x,) = p["review"][KEPT]
        assert (x["part"], x["sentence"], x["why"], x["forbade"]) == ("core", sentence, why, OWN_WORDS) and named_once(p, sentence) == KEPT
        assert holds(text) == HELD and p["review"]["semantic_covered"] is False
        assert "The go is held by" in TL._plan_written(text)["say"]
    else:
        assert named_once(p, sentence) == CUT and not holds(text)


@READS
def test_a_split_parts_sentence_leaves_on_two_noes_alone(plans, read, why, calls):
    plan = drafted(says=(COUNTS, HIS))
    p, llm, text = plans.refine(filed(plan), {HIS: read, **OWN}, split_in_two(plan, COUNTS), finds={})
    _ends(p, llm, text, why, calls)
    assert not any(COUNTS[:-1] in xs for xs in asked(llm)), "it stands word for word in another part: it has not left"
    assert f"{COUNTS} ⟦{HIS[:-1]}⟧." in llm.read[0][0] and "«counting»" in llm.read[0][0], "asked in its place"


@READS
def test_so_does_one_of_a_plan_an_authoring_leaves_as_one_node(plans, read, why, calls):
    plan = drafted(BAD, says=(COUNTS, HIS))
    p, llm, text = plans.author(plan, {HIS: read, **OWN}, NO_PARTS, finds={})
    assert not p["spec"].get("subtasks"), "the case itself"
    _ends(p, llm, text, why, calls)
    assert asked(llm)[0] == [COUNTS[:-1], HIS[:-1], OPENS] and all(xs != [OPENS] for xs in asked(llm)), "one call for all"
    assert len(llm.read) == (3 if read in (SILENT, (NOT, SILENT)) else 2), "one more for those with a no, and one for a silence"
    assert {("core", COUNTS[:-1]), ("io", OPENS)} <= set(cut(p))


def test_its_finding_ends_on_a_check_found_to_refuse_it_and_no_sooner(plans):
    plan = drafted(says=(COUNTS, HIS))
    p, _, text = plans.refine(filed(plan), {HIS: STATED, **OWN}, split_in_two(plan, COUNTS), finds={})
    fold = folded(p["spec"], pid="exits", more=[{**EXIT1, "asked": HIS}])
    p, llm, held = plans.refine(text, {HIS: NOT}, fold, "", finds={})
    assert holds(held) == HELD and llm.read == [], "one that refuses nothing of it"
    p, llm, text = plans.refine(text, {HIS: NOT}, fold, "", finds={}, refuses={"./miss_test": "missing file"})
    assert not holds(text) and named_once(p, HIS[:-1]) == ENDED and llm.read == []


def test_a_silence_is_asked_again_and_an_answer_is_not(plans):
    plan = drafted(says=(COUNTS, HIS))
    fold = split_in_two(plan, COUNTS)
    _, _, silent = plans.refine(filed(plan), {HIS: SILENT}, fold, finds={})
    p, llm, text = plans.refine(silent, {HIS: NOT}, {"name": "x"}, "", finds={})
    assert len(llm.read) == 2 and named_once(p, HIS[:-1]) == CUT and not holds(text)
    _, _, stated = plans.refine(filed(plan), {HIS: STATED}, fold, finds={})
    p, llm, text = plans.refine(stated, {HIS: NOT}, {"name": "x"}, "", finds={})
    assert llm.read == [] and holds(text) == HELD
    p, llm, text = plans.refine(stated, {HIS: NOT}, {"name": "x"}, "a missing file is nobody's concern", finds={}, touched=YES)
    assert len(llm.read) == 2 and cut(p) == [("core", HIS[:-1])] and not holds(text), "his note, read twice, gives it up"


def test_one_kept_before_its_part_went_is_not_read_again(plans):
    plan = drafted(says=(COUNTS, HIS))
    p, _, text = plans.refine(filed(plan), {HIS: STATED}, folded(plan, COUNTS), finds={})
    p, llm, text = plans.refine(text, {HIS: NOT, **OWN}, split_in_two(p["spec"]), "", finds={})
    assert holds(text) == HELD and asked(llm) == [[COUNTS[:-1]]] * 2


def test_the_result_a_finding_named_is_the_one_the_gone_sentence_forbade(plans):
    plan = drafted(says=(COUNTS, HIS))
    found = {"part": "root.core", "obligation": f"[root.core] the part must: {HIS}", "stated_by": HIS[:-1], "admits": "it exits 0"}
    p, _, _ = plans.refine(filed(plan, {"undecided_obligations": [found]}), {HIS: STATED}, split_in_two(plan, COUNTS), finds={})
    assert [x["forbade"] for x in p["review"][KEPT]] == ["it exits 0"]


def test_a_removal_the_rounds_do_not_leave_is_asked_nothing(plans, monkeypatch):
    """The fold takes the part out and builds no plan: the part stands in the plan the rounds leave."""
    plan = drafted(says=(COUNTS, HIS))

    def no_plan(*a, **k):
        raise D.NoPlan("a node with no criterion", [])
    monkeypatch.setattr(D, "_no_plan", no_plan)
    p, llm, text = plans.refine(filed(plan), {}, split_in_two(plan), finds={})
    assert core(p)["description"] == f"{COUNTS} {HIS}", "the case itself"
    assert llm.read == [] and not {CUT, KEPT, LEFT, GONE} & set(p["review"]) and not holds(text)


@pytest.mark.parametrize("verb", ["author", "refine"])
def test_so_does_one_of_a_split_the_admission_refuses_and_no_repair_mends(plans, verb):
    """Its parts wait on each other: the file is written without them, no repair having taken one out."""
    plan = drafted(says=(COUNTS, HIS))
    plan["deps"].append({"from": "io", "to": "core", "glue": "x", "reads": ["wc.c"]})
    says = {HIS: STATED, **OWN}
    p, llm, text = plans.author(plan, says, finds={}) if verb == "author" else plans.refine(filed(plan), says, {}, finds={})
    assert not p["spec"].get("subtasks"), "the case itself"
    _ends(p, llm, text, WHY_STATED, 1)


def refused(*says):
    """A plan whose two parts wait on each other: the admission takes no such split, and nothing is built of its parts."""
    plan = drafted(says=says)
    plan["deps"].append({"from": "io", "to": "core", "glue": "x", "reads": ["wc.c"]})
    return plan


#: a fold after which the plan is built of nothing: the criterion it adds to the goal is kept, and the admission refuses its check
KEEPS_A_REFUSED_ONE = {"add_root_criteria": [crit("columns", "columns line up", REFUSED)], "add_mappings": [{"criterion": "columns", "child_id": "core"}]}
MENDED = {"root_criteria": [crit("columns", "columns line up", ALIGN)]}


@pytest.mark.parametrize("says, wrote", [((COUNTS, HIS), None), ((COUNTS, HIS), f"{HIS} {COUNTS}"), ((COUNTS,), f"{COUNTS} {HIS}")],
                         ids=["no repair touches it", "a repair gives its part again", "a repair wrote it"])
@pytest.mark.parametrize("fold", [KEEPS_A_REFUSED_ONE, {"name": "x"}], ids=["a plan nothing is built of", "a plan built as one node"])
def test_so_does_one_of_a_split_refused_before_the_note_is_folded(plans, says, wrote, fold):
    """The fold is over what was built, and the rounds may end in a plan that is not: noted at their end alone, it left unread."""
    plan = refused(*says)
    repairs = [patched(plan, wrote)] if wrote else []
    p, llm, text = plans.refine(filed(plan), {HIS: STATED, **OWN}, fold, "line the columns up", repairs=repairs, finds={})
    assert not p["spec"].get("subtasks") and ("not_read" in p["review"]) is (fold is KEEPS_A_REFUSED_ONE), "the case itself"
    _ends(p, llm, text, WHY_STATED, 1)
    p, llm, text = plans.refine(text, {HIS: NOT, **OWN}, {"name": "y"}, "", repairs=[MENDED], finds={})
    assert "not_read" not in p["review"] and llm.read == [] and holds(text) == HELD, "the next round builds it, and asks nothing again"


@pytest.mark.parametrize("fold", [KEEPS_A_REFUSED_ONE, {"name": "x"}], ids=["a plan nothing is built of", "a plan built as one node"])
def test_so_does_one_of_a_first_split_refused_before_an_authorings_next_round(plans, monkeypatch, fold):
    monkeypatch.setattr(planning, "author", functools.partial(planning.author, depth=2))
    monkeypatch.setattr(D, "audit_fold", lambda *a, **k: fold)
    p, llm, text = plans.author(refused(COUNTS, HIS), {HIS: STATED, **OWN}, finds={})
    assert not p["spec"].get("subtasks") and ("not_read" in p["review"]) is (fold is KEEPS_A_REFUSED_ONE), "the case itself"
    _ends(p, llm, text, WHY_STATED, 1)


def test_of_a_part_the_next_round_writes_anew_both_texts_are_read(plans):
    """Its split refused twice: what the fold left out of the part is asked against the first text, what it wrote in, of the second."""
    first, then = refused(COUNTS, HIS), refused(COUNTS, OUT)
    fold = {"add_subtasks": then["subtasks"], "add_mappings": then["mappings"], "add_deps": then["deps"]}
    p, llm, text = plans.refine(filed(first), {HIS: STATED, OUT: STATED, **OWN}, fold, "", finds={})
    assert not p["spec"].get("subtasks") and [x["sentence"] for x in p["review"][KEPT]] == [HIS[:-1], OUT[:-1]], "the case itself, and each kept"
    assert [sum(s[:-1] in xs for xs in asked(llm)) for s in (HIS, OUT)] == [1, 1]


@pytest.mark.parametrize("plan, repair", [({**drafted(), "subtasks": [], "mappings": [], "deps": [], "accepted_risks": []}, {}), (drafted(), {}),
                                          (drafted(), patched(drafted(), name="wc two"))], ids=["one node", "two parts", "a repair that removes nothing"])
def test_where_no_part_left_nothing_is_read_and_nothing_listed(plans, plan, repair):
    for p, llm, _ in (plans.author(plan, {}, repair, finds={}), plans.refine(filed(plan), {}, repair and folded(plan), "", finds={})):
        assert llm.read == [] and not {CUT, KEPT, ENDED, LEFT, GONE} & set(p["review"])


#: «THEN» is his where it speaks of a missing file, the plan's own of an unknown column: only its place tells
CASE, THEN, TWIN = "On a missing file prints Error.", "It exits 1 then.", "On an unknown column prints Usage."


def by_place(row, sentence):
    return STATED if sentence == THEN[:-1] and "missing file" in row else NOT


@pytest.mark.parametrize("twin", ["already in the other part", "carried by the split", "its part removed"])
def test_one_that_stood_in_another_part_is_asked_in_its_own_place_once_it_stands_in_none(plans, twin):
    """Read in that other part alone, it left by the answer to another case — two rounds for what one round does not let through."""
    there = twin == "already in the other part"
    plan = drafted(says=(CASE, THEN), io=(f"{TWIN} {THEN}",) if there else None)
    p, llm, text = plans.refine(filed(plan), by_place, split_in_two(plan, *[TWIN, THEN] * (not there)), "", finds={})
    assert not any(THEN[:-1] in xs for xs in asked(llm)) and not holds(text), "it stands word for word in another part"
    fold = {"remove_subtask_ids": ["exits"]} if twin == "its part removed" else folded(p["spec"], TWIN, pid="io" if there else "exits")
    p, llm, text = plans.refine(text, by_place, fold, "", finds={})
    assert [(x["part"], x["sentence"], x["why"]) for x in p["review"][KEPT]] == [("core", THEN[:-1], WHY_STATED)]
    assert holds(text) == [f"undecided: [root.core] {THEN[:-1]}"] and f"{CASE} ⟦{THEN[:-1]}⟧." in llm.read[-1][0] + llm.read[-2][0]
    p, llm, text = plans.refine(text, {}, {"name": "x"}, "", finds={})
    assert llm.read == [] and holds(text), "what was asked of it is not asked again"


def test_one_an_earlier_build_listed_unread_is_read_at_the_next_round(plans):
    plan = drafted(says=(COUNTS,))
    text = filed(plan, {LEFT: [{"part": "went", "sentence": HIS[:-1], "why": "not read against your words"}]})
    p, llm, text = plans.refine(text, {HIS: STATED}, {"name": "x"}, "", finds={})
    assert asked(llm) == [[HIS[:-1]]] and named_once(p, HIS[:-1]) == KEPT and holds(text) == [f"undecided: [root.went] {HIS[:-1]}"]


@pytest.mark.parametrize("carried", [False, True], ids=["it stands nowhere", "it stands in another part till a later round"])
def test_of_two_parts_under_one_id_the_one_that_went_is_read(plans, carried):
    plan = drafted(BAD, says=(COUNTS,), io=(HIS,) if carried else None)
    plan["subtasks"].insert(1, {**core({"spec": plan}), "description": HIS})
    one = {**core({"spec": plan}), "criteria": core({"spec": drafted()})["criteria"]}
    p, llm, text = plans.author(plan, {HIS: STATED, **OWN}, {"remove_subtask_ids": ["core"], "subtasks": [one, core({"spec": plan}, "io")],
                                                             "mappings": plan["mappings"], "deps": plan["deps"]}, finds={})
    assert [k["id"] for k in p["spec"]["subtasks"]].count("core") == 1 and said(p) == COUNTS, "the case itself"
    if carried:
        assert llm.read == [] and not holds(text)
        p, llm, text = plans.refine(text, lambda row, s: STATED if "«counting»" in row else NOT, folded(p["spec"], OPENS, pid="io"), "", finds={})
    assert holds(text) == HELD and [(x["part"], x["sentence"]) for x in p["review"][KEPT]] == [("core", HIS[:-1])] and LEFT not in p["review"]
    assert cut(p) == [("io", HIS[:-1])] * carried, "each by its own place"
