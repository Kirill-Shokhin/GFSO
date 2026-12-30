"""The plan's file names each sentence a repair took out of a part's description, with the part and the result it forbade,
each kept against a repair with why and what stands beside it, and each that left the plan with its part as one or the other; the answer
that hands the file over counts them: a cut said on a progress line alone is one the person gives his go without having
heard. Numbers are those of `docs/notes/GO_HOLDS_DESIGN.md` §8.

CONTROL (each run, each red — `cuts.Cuts`): `into` left out of `planning.author` or of `planning.refine` → every test of that
verb; the file's own lists not read back → the later round's; `agree.cuts.findings` not set at the authoring's check → its own;
`cuts` not handed to `repaired_before_build` → the refused file's; a cut kept over its sentence written again → the later
round's; the finding matched by shared words → the near one's; a sentence kept, ended or cut
left in the unread list too → the one named once; a cut kept over its sentence written again and gone with its part → the last; `went` never → 34, 45, and three more; `cuts_told` left out → the answers'."""
from types import SimpleNamespace

import pytest

import gfso.decompose as D
from gfso import tools_llm as TL
from gfso.critic.runner import OWN_WORDS
from gfso.decompose.cuts import CUT, ENDED, KEPT, LEFT, STATED as WHY_STATED
from tests.test_his_demand_is_not_cut_from_a_part import (COUNTS, FOREIGN, HIS, LIB, LIBRARY, NOT, STATED, TWO, Model, asked, core, drafted, filed,  # noqa: F401
                                                          folded, holds, kept, named_once, patched, plans, said, split_in_two)
from tests.test_the_go_only_adds_to_the_plan import _probe

FILES, ENCODING = "Opens files and stdin.", "Reads any file as UTF-8."
UNASKED = {LIBRARY: NOT, ENCODING: NOT}


def _found(sentence, admits, part="core"):
    return {"part": f"root.{part}", "obligation": f"[root.{part}] the part must: {sentence}", "stated_by": sentence, "admits": admits}


OPEN = {"undecided_obligations": [_found(LIBRARY[:-1], "another part's result", "io"), _found(LIBRARY[:-1], FOREIGN)]}


def test_28_two_cuts_in_two_parts_are_both_in_the_file_read_back(plans):
    plan = drafted(LIB, io=(f"{FILES} {ENCODING}",))
    both = {**patched(plan, COUNTS, ("library",)), "subtasks": [patched(plan, COUNTS, ("library",))["subtasks"][0],
                                                               patched(plan, FILES, pid="io")["subtasks"][0]]}
    p, _, _ = plans.author(plan, UNASKED, both)
    assert (said(p), said(p, "io")) == (COUNTS, FILES)
    assert p["review"][CUT] == [{"part": "core", "sentence": LIBRARY[:-1], "forbade": OWN_WORDS},
                                {"part": "io", "sentence": ENCODING[:-1], "forbade": OWN_WORDS}]


def test_28_each_with_the_result_a_finding_that_names_it_gave_and_a_later_round_keeps_it(plans):
    plan = drafted(LIB)
    p, _, text = plans.refine(filed(plan, OPEN), UNASKED, folded(plan, COUNTS, ("library",)))
    cut = [{"part": "core", "sentence": LIBRARY[:-1], "forbade": FOREIGN}]
    assert p["review"][CUT] == cut
    p, llm, text = plans.refine(text, {}, {"name": "wc three"})
    assert p["review"][CUT] == cut and llm.read == []
    p, _, _ = plans.refine(text, {}, folded(p["spec"], f"{COUNTS} {LIBRARY}"))
    assert CUT not in p["review"] and said(p) == f"{COUNTS} {LIBRARY}", "written again, it is cut no more"


def test_a_finding_of_a_near_sentence_gives_no_result(plans):
    plan, near = drafted(LIB), _found("Uses the standard library only for tests", FOREIGN)
    p, _, _ = plans.refine(filed(plan, {"undecided_obligations": [near]}), UNASKED, folded(plan, COUNTS, ("library",)))
    assert [x["forbade"] for x in p["review"][CUT]] == [OWN_WORDS]


def test_a_reading_that_names_no_sentence_of_the_part_is_taken_for_none(plans, monkeypatch):
    """The parts' reader quotes what the part does not say: its finding holds, and names no sentence."""
    complete = Model.complete
    monkeypatch.setattr(Model, "complete", lambda self, prompt, **k: complete(self, prompt, **k).replace(
        '"sentence": "Uses the', '"sentence": "It uses the'))
    p, _, _ = plans.author(drafted(), {})
    (g,) = p["review"]["undecided_obligations"]
    assert FOREIGN in g["admits"] and "stated_by" not in g


def test_a_cut_of_the_repair_a_refused_file_gets_is_listed(plans):
    plan = drafted({**LIB, "check": [_probe("cat {inputs}/none.txt")]})
    p, _, _ = plans.refine(filed(plan, OPEN), UNASKED, {}, repairs=[patched(plan, COUNTS, ("library",))])
    assert [(x["part"], x["forbade"]) for x in p["review"][CUT]] == [("core", FOREIGN)]


def test_the_result_the_authorings_own_check_named_is_listed(plans, monkeypatch):
    """The authoring's last repair answers what its checker found: that result is the one its cut forbade."""
    plan, close = drafted({**LIB, "asked": "counts lines"}), D._close_the_goals_obligations
    monkeypatch.setattr(D, "_undecided_obligations", lambda *a, **k: ({"obligation": "prints", "admits": "nothing"},))
    monkeypatch.setattr(D, "record_goal_reading", lambda *a: None)
    monkeypatch.setattr(D, "critique_node", lambda *a: SimpleNamespace(
        semantic_covered=False, criteria_verdicts=(), undecided_obligations=OPEN["undecided_obligations"]))
    folds = iter([folded(plan, COUNTS, ("library",))])
    monkeypatch.setattr(D, "audit_fold", lambda *a, **k: next(folds, {}))
    p, _, _ = plans.author(plan, UNASKED, close=close)
    assert [(x["part"], x["forbade"]) for x in p["review"][CUT]] == [("core", FOREIGN)]


def test_the_kept_lists_entry_says_why_what_it_forbade_what_stands_beside_it_and_what_lifts_nothing(plans):
    """8 and 41: the entry is the person's whole account of the sentence."""
    plan = drafted(says=(COUNTS, HIS))
    p, _, text = plans.refine(filed(plan, {"undecided_obligations": [_found(HIS[:-1], "it exits 0")]}), {HIS: STATED},
                              folded(plan, f"{COUNTS} {TWO} Prints a line."), "exit 2", his=False, finds={})
    (x,) = p["review"][KEPT]
    assert (x["part"], x["sentence"], x["why"], x["forbade"]) == ("core", HIS[:-1], WHY_STATED, "it exits 0")
    assert x["written"] == [TWO[:-1], "Prints a line"] and "not recorded as yours does not withdraw it" in x["until"]
    p, _, _ = plans.refine(text, {}, {"name": "wc three"}, "", finds={})
    assert p["review"][KEPT] == [x], "a round that touches nothing keeps it"


def test_45_a_part_split_in_two_lists_the_sentence_that_went_and_not_the_one_carried(plans):
    plan = drafted(says=(COUNTS, HIS))
    p, llm, _ = plans.refine(filed(plan), {COUNTS: NOT}, split_in_two(plan, HIS), finds={})
    assert {k["id"] for k in p["spec"]["subtasks"]} == {"bytes", "exits", "io"}, "the case itself"
    assert p["review"][CUT] == [{"part": "core", "sentence": COUNTS[:-1], "forbade": OWN_WORDS}] and asked(llm) == [[COUNTS[:-1]]] * 2
    assert not p["review"]["undecided_obligations"] and not {LEFT, KEPT} & set(p["review"]), "nothing is opened on the one carried"


def test_34_a_part_given_again_under_a_new_id_lists_what_its_new_text_leaves_out(plans):
    plan = drafted(LIB, says=(COUNTS, HIS))
    k = core({"spec": plan})
    renamed = {"remove_subtask_ids": ["core"], "subtasks": [{**k, "id": "counter", "description": COUNTS, "criteria": k["criteria"][:1]},
                                                            {**core({"spec": plan}, "io"), "criteria": [
                                                                {**c, "depends_on": "counter"} for c in core({"spec": plan}, "io")["criteria"]]}],
               "mappings": [{"criterion": "counts", "child_id": "counter"}, {"criterion": "errors", "child_id": "io"}],
               "deps": [{"from": "counter", "to": "io", "glue": "opens", "reads": ["wc.c"]}]}
    p, llm, text = plans.author(plan, {HIS: STATED}, renamed, finds={})
    assert [k["id"] for k in p["spec"]["subtasks"]] == ["counter", "io"] and asked(llm) == [[HIS[:-1]]]
    assert [(x["part"], x["sentence"], x["why"]) for x in p["review"][KEPT]] == [("core", HIS[:-1], WHY_STATED)] and not {LEFT, CUT} & set(p["review"])
    assert holds(text) == [f"undecided: [root.core] {HIS[:-1]}"]
    assert f"1 stand(s) kept against a repair (review.{KEPT}), and 0 left with a part that went" in TL._plan_written(text)["say"]
    p, _, _ = plans.refine(text, {}, folded(p["spec"], f"{COUNTS} {HIS}", pid="counter"), finds={})
    assert LEFT not in p["review"], "written again, it is with the plan"
    assert named_once(p, HIS[:-1]) == KEPT, "and its finding is of the place it came from"


@pytest.mark.parametrize("refused", [False, True], ids=["a file the go takes", "one it refuses"])
def test_the_answer_that_hands_the_file_over_counts_the_three_lists(plans, monkeypatch, refused):
    plan = drafted(says=(COUNTS, HIS, LIBRARY, "Prints a line."))
    _, _, text = plans.refine(filed(plan), {HIS: STATED, LIBRARY: NOT, "Prints a line.": NOT}, folded(plan, COUNTS), finds={})
    monkeypatch.setattr(TL._decompose, "go_refusals", lambda *a, **k: ["a hole"] * refused)
    say = TL._plan_written(text)["say"]
    assert f"repairs cut 2 sentence(s) read twice as not asked (review.{CUT}), 1 stand(s) kept" in say and "and 0 left with" in say
    _, _, text = plans.refine(filed(plan), {}, {}, finds={})
    assert "Of the parts' descriptions" not in TL._plan_written(text)["say"], "nothing to say, nothing said"


def test_a_sentence_cut_again_keeps_the_result_first_named(plans):
    """Its finding ended with the first cut, and a later repair wrote and dropped it anew within one refine."""
    plan = drafted({**LIB, "check": [_probe("cat {inputs}/none.txt")]})
    p, llm, _ = plans.refine(filed(plan, OPEN), UNASKED, folded(plan, COUNTS), repairs=[
        patched(plan, COUNTS), patched(plan, f"{COUNTS} {LIBRARY}", ("library",))])
    assert len(llm.read) == 4 and [x["forbade"] for x in p["review"][CUT]] == [FOREIGN]


def test_a_part_the_end_of_the_rounds_takes_back_leaves_its_sentences_listed(plans):
    """No version of its criteria was ever admitted: the part goes with them, and its words with it."""
    plan, bad = drafted(), {**LIB, "name": "bad", "asked": "counts lines", "check": [_probe("cat {inputs}/none.txt")]}
    plan["subtasks"].append({"id": "extra", "name": "extra", "description": f"{COUNTS} {HIS}", "criteria": [bad], "writes": ["x.c"]})
    plan["mappings"].append({"criterion": "errors", "child_id": "extra"})
    p, llm, text = plans.author(plan, {HIS: STATED}, finds={})
    assert any("extra leaves" in x for x in p["review"]["taken_back"]), "the case itself"
    assert [(x["part"], x["sentence"], x["why"]) for x in p["review"][KEPT]] == [("extra", HIS[:-1], WHY_STATED)] and asked(llm) == [[HIS[:-1]]]
    assert holds(text) == [f"undecided: [root.extra] {HIS[:-1]}"] and LEFT not in p["review"]


@pytest.mark.parametrize("read, refuses, heading", [(STATED, {}, KEPT), (STATED, {"./lib_test": "standard library"}, ENDED), (None, {}, CUT)],
                         ids=["kept, its finding open", "kept, a check ended it", "never taken out"])
def test_each_sentence_of_a_part_that_went_is_named_once_under_what_was_read_of_it(plans, read, refuses, heading):
    """The kept one was read, and is not read again; what no repair had taken out is read as it goes."""
    plan = drafted({**LIB, "asked": "counts lines"})
    text = filed(plan)
    if read:
        _, _, text = plans.refine(text, {LIBRARY: read}, folded(plan, COUNTS), finds={}, refuses=refuses)
    p, llm, text = plans.refine(text, {COUNTS: NOT, LIBRARY: NOT}, split_in_two(plan), "", finds={}, refuses=refuses)
    assert named_once(p, LIBRARY[:-1]) == heading and named_once(p, COUNTS[:-1]) == CUT
    assert asked(llm) == [[COUNTS[:-1], *[LIBRARY[:-1]] * (not read)]] * 2
    assert bool(holds(text)) is (heading == KEPT) and (heading != ENDED or list(p["review"][ENDED][0]["over"]))
    say = TL._plan_written(text)["say"]
    assert f"repairs cut {1 + (heading == CUT)} sentence(s)" in say and "and 0 left with a part that went" in say


def test_a_cut_sentence_written_again_and_gone_with_its_part_unread_is_no_cut(plans):
    plan = drafted({**LIB, "check": [_probe("cat {inputs}/none.txt")]})
    p, llm, _ = plans.refine(filed(plan), {COUNTS: NOT, LIBRARY: (NOT, NOT, STATED)}, split_in_two(drafted()), finds={}, repairs=[
        patched(plan, COUNTS), patched(plan, f"{COUNTS} {LIBRARY}", ("library",))])
    assert asked(llm) == [[LIBRARY[:-1]]] * 2 + [[COUNTS[:-1], LIBRARY[:-1]], [COUNTS[:-1]]] and named_once(p, LIBRARY[:-1]) == KEPT
