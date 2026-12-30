"""A change that takes from a goal criterion a demand its words or an admitted check make, and that the person's words are read to
state, or on which the two readings differ or give no answer, leaves the criterion as it was and its finding open until it
ends otherwise: the goal's criteria are a draft of his words (§2.2, §17.4). A demand the admission takes no check of is not
dropped either: the plan stands whole in its file, nothing is built of less, and the go names whose move lifts it.

Histories: G2, G5, G8, G9, G14 (kept), G16–G24, G30–G34, G38–G41, GF4 of the design's list.

CONTROLS (each run, each red): one reading in place of two; the goal compared once, not until nothing is given back; the
comparison left out after the fold, after a repair before the build, after one over the built plan, after the return at the
end of the rounds, after the clause rule; what decides nothing not marked; a criterion given back without what was mapped to
it; the goal's list rebuilt by name; a plan built without its kept criterion; the file written from a build; the note not
given to the repair before the build; the comparison off for a plan handed in open; `_beyond` sending a recorded line away."""
from __future__ import annotations

import copy
import random

import pytest

import gfso.decompose as D
from gfso import tools_llm as TL
from gfso.critic import runner as R
from gfso.critic.runner import criterion_digest
from gfso.decompose import artifact as A, goal_cuts as G, planning
from gfso.core.protocol.invariants import as_demanded
from tests import test_his_demand_is_not_cut_from_a_part as PARTS
from tests.engines import _engine
from tests.support import written
from tests.test_an_atomic_goals_words_are_read_once import OBLIGATION
from tests.test_an_over_strict_goal_is_repaired_at_the_goal import (  # noqa: F401 — the fixtures
    ALIGN, BOTH_HIS, COLUMNS, COUNTS, GAP, HIS_NOTES, OTHERS, REFUSED, STRICT, WC, Model, answer_of, author, crit, cuts_in, fold, goal_of, held, kept_in,
    mended, perfect, plan_of, refine, review, rows_of, said_of, scripted, standing, turns)
from tests.test_his_demand_is_not_cut_from_a_part import plans  # noqa: F401 — the fixture
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan, _probe

DROP = {"remove_root_criteria_names": ["columns"]}
BOTH = plan_of(COLUMNS, COUNTS)


def names(text) -> list:
    return sorted(goal_of(text))


def why_kept(text) -> set:
    return {k["why"] for k in kept_in(text)}


# ── one line ──────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("said, why", [((True,), G.STATED), ((False, True), G.DIFFER), (((False, True),), G.DIFFER),
                                       ((None, None, None), G.NO_ANSWER), ((False, None, None), G.NO_ANSWER), ((None, True), G.STATED)],
                         ids=["stated", "the readings differ", "both ways", "silent", "one no, then silent", "silent, then stated"])
@pytest.mark.parametrize("change", [DROP, fold(crit("columns", "columns line up", WC)), fold(crit("columns", "something", ALIGN))],
                         ids=["the criterion", "its check", "its words"])
def test_a_line_not_twice_read_as_unasked_is_kept_and_its_finding_stays(refine, change, said, why):
    """G2, G5: put back as it stood, whatever of it the change took, the later «sufficient» of the parts ending nothing."""
    llm = Model([change], cut=turns(*said))
    text = refine(llm, BOTH, ["columns"])
    assert goal_of(text) == goal_of(A.render(GOAL, BOTH)) and held(text) == {"columns": GAP} and cuts_in(text) == []
    assert why_kept(text) == {why} and llm.cut.left == [] and "UNDONE" in answer_of(text)
    assert {"criterion": "columns", "child_id": "core"} in A.parse(text)["spec"]["mappings"]
    (k, *_) = kept_in(text)
    assert k["criterion"] == "columns" and ("words" in k) is (why != G.NO_ANSWER) and k["until"] == (G.UNTIL if "words" in k else G.UNTIL_UNREAD)
    assert k["left"] == ([] if change is DROP else D.goal_cuts.said_of(change["add_root_criteria"][0]))


def test_a_note_of_anothers_withdraws_nothing(refine):
    """G8: shown apart, it takes nothing back, and a kept line is not read anew for it."""
    first = refine(Model([DROP], cut=turns(True)), BOTH)
    llm = Model([DROP], cut=turns())
    text = refine(llm, first, note="drop the columns")
    assert "columns" in names(text) and llm.cuts_read == [] and G.UNTIL[1:] in answer_of(text)
    llm = Model([DROP], cut=turns(True))
    refine(llm, BOTH, note="drop the columns")
    assert "drop the columns" in llm.cuts_read[0].split(OTHERS)[1] and HIS_NOTES not in llm.cuts_read[0]


@pytest.mark.parametrize("said, stays", [((False, False), False), ((True,), True), ((None,) * 3, True)], ids=["not asked", "stated", "silent"])
def test_his_own_note_is_read_with_his_words(refine, said, stays):
    """G9."""
    llm = Model([DROP], cut=turns(*said))
    text = refine(llm, BOTH, note="the columns need not line up", his=True)
    assert ("columns" in names(text)) is stays and "need not line up" in llm.cuts_read[0].split(HIS_NOTES)[1]
    if stays:
        assert ("The note is the person's own" if said[0] else G.UNTIL_UNREAD[1:]) in answer_of(text)
        # …taken again under the same words: a recorded answer is read no more, no answer is asked again
        again = Model([DROP], cut=turns(*(() if said[0] else (None,) * 3)))
        assert "columns" in names(refine(again, text)) and again.cut.left == []


def test_a_longer_bound_his_words_do_not_allow_is_put_back(refine):
    """G14, kept."""
    fast, slow = (crit("counts", "counts match wc", {**WC, "bound_s": b}) for b in (5, 600))
    text = refine(Model([fold(slow)], cut=turns(True)), plan_of(fast))
    assert goal_of(text)["counts"] == said_of(fast) != said_of(slow) and cuts_in(text) == []


# ── several criteria in one repair ────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("words", ["the table is aligned", "columns line up"], ids=["G16", "G17"])
def test_a_demand_moved_into_a_criterion_that_is_put_back_is_read_again(refine, words):
    llm = Model([fold(crit("counts", words, ALIGN), drop=["columns"])], cut=BOTH_HIS)
    text = refine(llm, BOTH)
    assert goal_of(text) == goal_of(A.render(GOAL, BOTH)) and cuts_in(text) == []
    assert "`./wc2 a | ./aligned`" not in standing(llm.cuts_read[-1]), "the reading that decided was over the goal that stands"


@pytest.mark.parametrize("built", [True, False], ids=["over the built plan", "before the build"])
@pytest.mark.parametrize("words", ["counts match wc", "columns line up"])
def test_a_demand_moved_into_a_draft_that_goes_back_is_read_again(author, built, words):
    """G18."""
    fix = {**DROP, "root_criteria": [crit("counts", words, WC, ALIGN, {**REFUSED, "command": "./other | cat"})]}
    drafted = plan_of(COLUMNS, COUNTS, broken=not built)
    if built:
        drafted["mappings"].remove({"criterion": "errors", "child_id": "io"})
        fix["mappings"] = [m for m in BOTH["mappings"] if m["criterion"] != "columns"]
    text = author(Model(fixes=[fix] if built else [{}, {**fix, "subtasks": mended()}], cut=BOTH_HIS), drafted)
    assert goal_of(text) == goal_of(A.render(GOAL, BOTH)) and cuts_in(text) == []
    assert {"criterion": "columns", "child_id": "core"} in A.parse(text)["spec"]["mappings"]


@pytest.mark.parametrize("gone", [[], ["errors"]], ids=["nothing put back", "beside one put back"])
def test_two_criteria_given_one_name_are_refused(refine, gone):
    """G19."""
    dup = fold(crit("counts", "counts", WC), crit("counts", "columns", ALIGN), drop=["columns", *gone])
    his = perfect(columns=ALIGN["command"], counts=WC["command"], missing="./wc2 nope; echo $?")
    with pytest.raises(ValueError, match="'counts' appears twice"):
        A.parse(refine(Model([dup], cut=his), BOTH))


@pytest.mark.parametrize("built", [False, True], ids=["before the build", "over the built plan"])
@pytest.mark.parametrize("place", ["file", "project"])
def test_two_versions_of_one_criterion_wanted_back_stand_under_two_names(author, scripted, built, place):
    """A repair gives `alpha` a new check that is his too, and moves the old one into `xi` beside a check the admission
    refuses. `xi` goes back, so the old `alpha` returns; the new check is his as well, and stands beside it under a free name."""
    new, own = {"behaviour": "bytes", "command": "./b", "expect": "1"}, _probe("./x1", "1")
    alpha, xi = crit("alpha", "alpha words", ALIGN), crit("xi", "xi words", own)
    fix = {"root_criteria": [crit("alpha", "alpha words", new), crit("xi", "xi words", own, ALIGN, {**REFUSED, "command": "./other | cat"})]}
    drafted = plan_of(alpha, xi, broken=not built)
    if built:
        drafted["mappings"].remove({"criterion": "errors", "child_id": "io"})
        fix["mappings"] = plan_of(alpha, xi)["mappings"]
    llm = Model(fixes=[fix] if built else [{}, {**fix, "subtasks": mended()}],
                cut=perfect(columns=ALIGN["command"], bytes="./b", x1="./x1"))
    if place == "file":
        spec = A.parse(author(llm, drafted))["spec"]
    else:
        scripted(llm, drafted)
        spec = D.decompose_into(_engine(), GOAL, llm=llm).spec
    goal = {c["name"]: said_of(c) for c in spec["root_criteria"]}
    assert len(goal) == len(spec["root_criteria"]) == 4 and goal["alpha"] == said_of(alpha) and goal["alpha (2)"] == said_of(crit("", "alpha words", new))
    assert goal["xi"] == said_of(xi) and D.go_refusals(spec, GOAL) == []
    assert {(m["criterion"], m["child_id"]) for m in spec["mappings"]} >= {("alpha", "core"), ("alpha (2)", "core")}


def _agree(llm):
    return D._Agreement(llm, _engine(), "root", GOAL, True, False)


def _goal(*crits) -> dict:
    return {"root_criteria": list(crits), "subtasks": [], "mappings": []}


def test_a_chain_of_demands_each_carried_by_the_next_loses_none():
    """G20: as many passes as criteria, each given back once."""
    n = 12
    was = _goal(*(crit(f"c{i}", f"demand{i}.", _probe(f"./t{i}", "1")) for i in range(n)))
    llm = Model(cut=perfect(**{f"demand{i}.": f"./t{i}" for i in range(n)}))
    out = _agree(llm).goal_held(was, _goal(*(crit(f"c{i}", f"demand{i}.", _probe(f"./t{i + 1}", "1")) for i in range(n - 1))))
    assert sorted(map(str, out["root_criteria"])) == sorted(map(str, was["root_criteria"])) and len(llm.cuts_read) <= n


def test_a_line_of_the_plans_own_beside_a_kept_one_is_put_back_unrecorded(refine):
    """G21."""
    mixed = crit("columns", "columns line up", ALIGN, _probe("./green", "1"))
    his = perfect(columns=ALIGN["command"])
    first = refine(Model([fold(crit("columns", "columns line up", WC))], cut=his), plan_of(mixed, COUNTS))
    assert goal_of(first)["columns"] == said_of(mixed) and all("green" not in k["line"] for k in kept_in(first)) and cuts_in(first) == []
    text = refine(second := Model([fold(COLUMNS)], cut=turns(False, False)), first)
    assert goal_of(text)["columns"] == said_of(COLUMNS) and second.cut.left == [] and len(cuts_in(text)) == 1


def test_no_demand_of_his_leaves_a_goal_however_many_criteria_a_repair_touches():
    """GF4: three criteria whose lines are left, removed, moved or replaced at random, each line his or the plan's own."""
    probe = {k: _probe(f"./t_{k}", "1") for k in "abcxyz"}
    engine, was = _engine(), _goal(*(crit(n, f"own words of {n}", *(probe[k] for k in ks)) for n, ks in (("A", "ax"), ("B", "by"), ("C", "cz"))))
    for seed in range(2000):
        r = random.Random(seed)
        his = {k for k in "abcxyz" if r.random() < .5}
        new = _goal(*(crit(n, f"own words of {n}" if r.random() < .5 else f"other words of {n}", *(probe[k] for k in r.sample("abcxyz", r.randint(1, 3))))
                      for n in "ABC" if r.random() < .75))
        llm = Model(cut=perfect(**{f"./t_{k}": f"./t_{k}" for k in his}))
        agree = D._Agreement(llm, engine, "root", GOAL, True, False)
        agree.goal.begin(was)
        out = agree.goal_held(was, new)
        stand = {q["command"] for c in out["root_criteria"] for q in c["check"]}
        assert {f"./t_{k}" for k in his} <= stand, (seed, his, out)
        gone = {x.id: x for c in was["root_criteria"] for x in G.lines(c)
                if x.id not in {y.id for k in out["root_criteria"] for y in G.lines(k)}}
        told = {g["id"]: g for e in agree.goal.entries(out) for g in e["gone"]}
        assert set(told) == set(gone) and all(g["said"] == G.CHANGED for g in told.values())
        assert len(llm.cuts_read) <= len(was["root_criteria"]) + 2, "a pass for each criterion given back, two readings for what leaves"
        if gone:        # …both over the goal that finally stands
            assert all(standing(u) == standing(llm.cuts_read[-1]) and set(rows_of(u).values()) == {x.said for x in gone.values()}
                       for u in llm.cuts_read[-2:])


# ── what is read is what is installed ─────────────────────────────────────────────────────────────────────────────

BARE = crit("columns", "columns line up", REFUSED)


def test_a_criterion_with_no_admitted_check_is_kept_for_the_round_that_mends_it(author):
    """G22: removed in the first round, it comes back with the check that was refused, and the next round is told."""
    llm = Model(fixes=[DROP, {"root_criteria": [COLUMNS]}], cut=turns(True))
    text = author(llm, plan_of(BARE, COUNTS))
    assert names(text) == ["columns", "counts", "errors"] and goal_of(text)["columns"] == said_of(COLUMNS) and len(A.parse(text)["spec"]["subtasks"]) == 2
    assert "is kept as it stood" in llm.fixed[1] and "columns line up" in llm.fixed[1] and D.go_refusals(A.parse(text)["spec"], GOAL) == []


def test_in_a_notes_round_its_finding_stays_too(refine):
    """G23."""
    text = refine(Model(fixes=[DROP, {"root_criteria": [COLUMNS]}], cut=turns(True)), plan_of(BARE, COUNTS), ["columns"])
    assert held(text) == {"columns": GAP} and goal_of(text)["columns"] == said_of(COLUMNS)


def test_where_no_round_mends_it_its_finding_stands_in_the_unbuilt_file(refine):
    """G23, on to G30: no review is made, and what the last one left open is open."""
    text = refine(Model(fixes=[DROP], cut=turns(True)), plan_of(BARE, COUNTS), ["columns"])
    assert held(text) == {"columns": GAP} and A.parse(text)["review"]["not_read"] == G.UNADMITTED and "NOT BUILT" in answer_of(text)


def test_an_idle_check_added_later_ends_neither_the_record_nor_the_finding(refine):
    """G24, over two rounds: the first keeps the line, the second adds a check to its criterion."""
    first = refine(Model([DROP], cut=turns(True)), BOTH, ["columns"])
    idle = crit("columns", "columns line up", ALIGN, _probe("./wc2 --idle", "x"))
    text = refine(Model([fold(idle)]), first)
    assert goal_of(text)["columns"] == said_of(idle) and held(text) == {"columns": GAP} and why_kept(text) == {G.STATED}


@pytest.mark.parametrize("change, kept", [(crit("counts", "counts match wc", {**REFUSED, "command": "./wc3 | cat"}), "G40"), (crit("counts", "counts match wc"), "G41")],
                         ids=["its check replaced by a refused one", "its check removed, its words left"])
def test_what_no_admitted_check_decides_demands_nothing(refine, change, kept):
    """G40, G41: the reader is shown it so, and the check that decided it is given back."""
    llm = Model(fixes=[{}, {}, {}], folds=[fold(change)], cut=perfect(counts=WC["command"]))
    text = refine(llm, plan_of(COLUMNS, COUNTS))
    shown = llm.cuts_read[0].split("AS THEY WOULD STAND")[1]
    assert "counts match wc [decides nothing" in shown and goal_of(text)["counts"] == said_of(COUNTS)
    if kept == "G40":
        assert "./wc3" in shown and "[decides nothing: the admission refuses it]" in shown


def test_a_repair_undone_for_a_refused_check_is_told_why_it_was_refused(author):
    llm = Model(fixes=[{"root_criteria": [crit("counts", "counts match wc", {**REFUSED, "command": "./wc3 | cat"})]}, {"subtasks": mended()}],
                cut=perfect(counts=WC["command"]))
    author(llm, plan_of(COUNTS, broken=True))
    assert "the check that would have carried it is refused" in llm.fixed[1] and "a pipe exits with its last stage" in llm.fixed[1]


def clauses(monkeypatch, loose):
    """The clause rule's split: each piece of a criterion's words between `; `, `loose` ones refused by no check of it."""
    monkeypatch.setattr(D, "unpinned_clauses", lambda e, t, llm, crits, read, stage: {criterion_digest(c): [
        {"clause": x, "admits": f"not: {x}", "pinned": x not in loose} for x in c.description.split("; ")] for _, c in crits})


def test_a_kept_line_is_told_where_it_stands(refine):
    """The page and the door name the criterion that says it now, whatever it was called when it was kept."""
    first = refine(Model([DROP], cut=turns(True)), BOTH)
    renamed = {**fold(drop=["columns"]), "add_root_criteria": [{**COLUMNS, "name": "table"}], "add_mappings": [{"criterion": "table", "child_id": "core"}]}
    assert {k["criterion"] for k in TL._plan_written(refine(Model([renamed]), first))["goal_kept"]} == {"table"}


# ── his note, and the plan's own lines sent as one ────────────────────────────────────────────────────────────────

def through_the_door(monkeypatch, llm, text, note, his=True) -> dict:
    """`refine_plan` over the file `text`, as its verb answers."""
    monkeypatch.setattr(D, "default_llm", lambda *a, **k: llm)
    monkeypatch.setattr(planning, "llm_factory", lambda *a, **k: llm)
    monkeypatch.setattr(planning, "signed_by_the_person", lambda: his)
    monkeypatch.setattr(TL, "signed_by_the_person", lambda: his)
    monkeypatch.setattr(TL, "open_the_page", lambda *a, **k: False)
    monkeypatch.setattr(TL, "_PLANNING", {})
    planning.mark_reviewed(text)
    e = _engine()
    e.record_llm_usage = lambda *a, **k: 0
    return written(TL.refine_plan, e, str(planning.kept(text)), note)


BACK = {**fold(COLUMNS), "add_mappings": [{"criterion": "columns", "child_id": "core"}]}


@pytest.mark.parametrize("said, folds, note", [((False, False), [BACK], "put the columns back"), ((True,), [DROP], "the columns need not line up")],
                         ids=["a cut asked back", "a kept line given up"])
def test_a_note_he_signs_is_taken_though_one_was_answered_and_the_go_is_free(refine, monkeypatch, said, folds, note):
    first = refine(Model([DROP], cut=turns(*said)), BOTH, note="count bytes too")
    assert held(first) == {} and "NOT ANSWERED" not in answer_of(first)
    out = through_the_door(monkeypatch, Model(folds, cut=turns(False, False)), first, note)
    assert not out.get("refused") and ("columns" in names(out["text"])) is (folds == [BACK]), out
    # …another's note, and any note where nothing of the goal was cut or kept, is refused as before
    assert through_the_door(monkeypatch, Model(), first, note, his=False)["refused"]
    plain = refine(Model([{"add_scope": [{"item": "o", "why_out": ""}]}]), BOTH, note="count bytes too")
    assert through_the_door(monkeypatch, Model(), plain, note)["refused"]


def advised(text, kind) -> str:
    """The plan's own lines as the product tells its reader to send them."""
    planning.mark_reviewed(text)
    p, holds = A.parse(text), TL.holds_the_go(text)
    return {"the go's hold": lambda: TL._held_by_its_review(text, holds)["lifts"]["refine"]["note"],
            "the review's lines": lambda: "\n".join(f"- {x}" for x in p["review"]["semantic_findings"].splitlines()),
            "in plain dashes": lambda: p["review"]["semantic_findings"].replace("—", "-"),
            "its answer": lambda: answer_of(text),
            "the go's refusal": lambda: "\n".join(TL._plan_written(text)["refused_by_the_go"]),
            "the refusals, joined": lambda: " | ".join(TL._plan_written(text)["refused_by_the_go"])}[kind]()


@pytest.mark.parametrize("kind", ["the go's hold", "the review's lines", "in plain dashes", "its answer"])
def test_the_plans_own_lines_sent_as_his_note_are_no_words_of_his(refine, kind):
    """The product tells its reader to send them; signed as his, they reopen no record and are shown as nobody's words."""
    first = refine(Model([DROP], cut=turns(True)), BOTH, ["columns"])
    text = refine(Model([DROP]), first, note=advised(first, kind), his=True)
    assert "columns" in names(text) and held(text) == {"columns": GAP}, "no reading: the record stands"
    assert A.parse(text)["notes"][-1]["note"] == advised(first, kind), "the note is kept as it was sent"
    # …and in the rounds after, though the file they were lines of is gone
    again = refine(Model([DROP]), text, note="and another", his=False)
    assert "columns" in names(again)


@pytest.mark.parametrize("kind", ["the go's refusal", "the refusals, joined"])
def test_a_refusal_sent_as_his_note_reopens_nothing(author, refine, kind):
    first, _ = unmended(author, drafted=plan_of(COLUMNS, COUNTS))
    llm = Model(fixes=[DROP])
    text = refine(llm, first, note=advised(first, kind), his=True)
    assert "columns" in names(text) and llm.cuts_read == [] and "Note 1: " in llm.fixed[0].split("THE CUSTOMER'S NOTES")[1], "the repair is given the note all the same"


def test_a_line_of_his_beside_the_plans_is_his(refine):
    first = refine(Model([DROP], cut=turns(True)), BOTH, ["columns"])
    llm = Model([DROP], cut=turns(False, False))
    text = refine(llm, first, note=f"{advised(first, 'the go' + chr(39) + 's hold')}\nthe columns need not line up", his=True)
    his = llm.cuts_read[0].split(HIS_NOTES)[1].split("# THE GOAL'S")[0]
    # …the plan's stand among his marked as the plan's, for what he says of them is said of nothing without them
    assert "columns" not in names(text) and "need not line up" in his and f"no word of theirs: columns — {GAP}]" in his


def test_the_plans_own_lines_make_no_criterion_his(refine):
    """A criterion that quotes the note is asked by it only where the words quoted are his."""
    first = refine(Model([DROP], cut=turns(True)), BOTH, ["columns"])
    quoting = {**crit("wide", "prints wide", _probe("./wide", "1")), "asked": GAP}
    new = {"add_root_criteria": [quoting], "add_mappings": [{"criterion": "wide", "child_id": "core"}]}
    for beside in ("", "\ncount bytes too"):
        text = refine(Model([new]), first, note=advised(first, "the go's hold") + beside, his=True)
        assert any("wide" in x for x in A.parse(text)["review"]["beyond_the_request"])


def test_a_note_of_his_can_give_an_unread_line_up(refine):
    """As the page says of it: the round his note is given to takes it out, and it is read with the note among his words."""
    first = refine(Model([DROP], cut=turns(None, None, None)), BOTH)
    llm = Model([DROP], cut=lambda user: turns("need not line up" not in user)(user))
    assert "columns" not in names(refine(llm, first, note="the columns need not line up", his=True))


def test_an_unread_line_says_what_is_true_of_it(refine):
    text = refine(Model([DROP], cut=turns(None, None, None)), BOTH, his=True)
    assert {k["until"] for k in kept_in(text)} == {G.UNTIL_UNREAD} and "any other note does not" not in answer_of(text)
    assert G.UNTIL_UNREAD[1:] in answer_of(text) and "it was read with his other words" not in answer_of(text)


@pytest.mark.parametrize("said, stays", [((False, True), True), ((False, False), False)], ids=["the readings differ", "not asked"])
def test_what_the_clause_rule_trims_of_a_standing_criterion_is_read_as_any_line(refine, monkeypatch, said, stays):
    """G38: the fold sharpens the criterion, the rule trims its words."""
    clauses(monkeypatch, ["in green"])
    was, sharper = crit("counts", "counts match wc; in green", WC), crit("counts", "counts match wc; in green", WC, _probe("./wc2 b", "2"))
    llm = Model([fold(sharper)], cut=turns(*said))
    text = refine(llm, plan_of(was))
    assert goal_of(text)["counts"] == said_of(sharper if stays else {**sharper, "description": "counts match wc"}) and llm.cut.left == []
    assert "in green" in llm.cuts_read[0].split("as it would stand:")[0]


def test_a_recorded_criterion_is_not_sent_for_removal_again(author):
    """G39: quoting nothing of the request, it is sent once; kept as stated, the next round has no line sending it."""
    odd = {**COLUMNS, "asked": "columns line up"}
    llm = Model(fixes=[DROP, {"subtasks": mended()}], cut=turns(True))
    text = author(llm, plan_of(odd, COUNTS, broken=True))
    sent = "criterion columns: states nothing the request asks"
    assert sent in llm.fixed[0] and sent not in llm.fixed[1] and "columns" in names(text)


# ── a kept criterion no admission takes ───────────────────────────────────────────────────────────────────────────

def unmended(author, cut=None, drafted=None):
    """G30's file: the draft's own criterion refused, the only one a part serves, and no repair mends it."""
    plan = drafted or plan_of(COUNTS)
    plan["root_criteria"][0]["check"] = [REFUSED]
    return author(llm := Model(cut=cut or turns(True)), plan), llm


def test_the_plan_stands_whole_in_its_file_and_the_go_names_the_lifts(author):
    """G30."""
    text, llm = unmended(author)
    p, out = A.parse(text), TL._plan_written(text)
    assert [k["id"] for k in p["spec"]["subtasks"]] == ["core", "io"] and sorted(map(str, p["spec"]["mappings"])) == sorted(map(str, plan_of(COUNTS)["mappings"]))
    assert goal_of(text)["counts"] == said_of(crit("counts", "counts match wc", REFUSED)) and not any("LEVEL UNDER CHECK" in str(c) for c in llm.calls)
    (r,) = p["review"]["goal_refused"]
    assert r["criterion"] == "counts" and "./aligned" in r["checks"][0] and "a pipe exits" in r["reason"] and r["kept"] == G.STATED
    assert p["review"]["not_read"] == G.UNADMITTED and "criteria_verdicts" not in p["review"] and list(held(text).values()) == [G.UNADMITTED]
    (said,) = out["refused_by_the_go"]
    assert "criterion counts" in said and "a pipe exits" in said and G.STATED in said and "refine_plan" in said and "gives the demand up" in said
    assert "open_plan" not in str(out)
    # …the go itself: closed, refused by the same words; and no one is sent to hand it in open
    with pytest.raises(ValueError) as no:
        TL.auto_decompose(_engine(), plan=text)
    assert said in str(no.value) and "open_plan" not in str(no.value)


def test_read_twice_as_not_asked_it_leaves_and_is_listed(author):
    text, _ = unmended(author, turns(False, False), plan_of(COLUMNS, COUNTS))
    assert names(text) == ["counts", "errors"] and [(e["criterion"], e["after"]) for e in cuts_in(text)] == [("columns", [])]
    assert "taken_back" not in A.parse(text)["review"] and TL._plan_written(text).get("refused_by_the_go") is None


def test_a_note_that_mends_it_goes_on_with_the_whole_plan(author, refine):
    """G31."""
    text = refine(llm := Model(fixes=[{"root_criteria": [COUNTS]}]), unmended(author)[0], note="repair the check")
    p = A.parse(text)
    assert [k["id"] for k in p["spec"]["subtasks"]] == ["core", "io"] and p["review"]["semantic_covered"] is True and held(text) == {}
    assert TL._plan_written(text).get("refused_by_the_go") is None and "goal_refused" not in p["review"] and llm.cuts_read == []


@pytest.mark.parametrize("fixes, built", [([DROP], True), ([DROP, {}], True), ([], False)], ids=["removed", "removed first", "still refused"])
def test_his_note_that_gives_it_up_reaches_the_repair_before_the_build(author, refine, fixes, built):
    """G32: with the note's words the repair removes it; where it does not, the round ends there and the file is the plan's."""
    first, _ = unmended(author, drafted=plan_of(COLUMNS, COUNTS))
    llm = Model(fixes=copy.deepcopy(fixes), cut=turns(*((False, False) if built else (True,))))
    text = refine(llm, first, note="do not check the alignment", his=True)
    assert "do not check the alignment" in llm.fixed[0] and "do not check the alignment" in llm.cuts_read[0].split(HIS_NOTES)[1]
    p = A.parse(text)
    assert ("columns" not in names(text)) is built and [k["id"] for k in p["spec"]["subtasks"]] == ["core", "io"]
    if built:
        (entry,) = cuts_in(text)
        assert "kept_before" in entry["gone"][0] and TL._plan_written(text).get("refused_by_the_go") is None
    else:
        assert "NOT BUILT" in answer_of(text) and p["notes"][-1]["note"] == "do not check the alignment" and llm.told == [], "no fold over it"


def _project(monkeypatch, llm, **kw):
    """`auto_decompose` straight into a project, `llm` its planner: (its answer, the engine)."""
    e = _engine()
    monkeypatch.setattr(D, "default_llm", lambda *a, **k: llm)
    monkeypatch.setattr(TL, "_no_place_at_the_go", lambda *a, **k: None)
    monkeypatch.setattr(TL, "_work_place_documents", lambda *a, **k: "")
    monkeypatch.setattr(TL, "checks_over_the_base", lambda *a, **k: {})
    monkeypatch.setattr(TL, "open_the_page", lambda *a, **k: False)
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e.record_llm_usage = lambda *a, **k: 0
    return TL.auto_decompose(e, assignee="a", **kw), e


@pytest.mark.parametrize("way", ["planned into it", "its file handed in open", "its plan handed in open"])
def test_with_no_file_the_plan_is_handed_over_as_one(author, refine, monkeypatch, way):
    """G33, G34: nothing is built of a plan less than the whole, no paid authoring is thrown away, and its file goes on."""
    first, _ = unmended(author)
    if way == "planned into it":
        plan = plan_of(COUNTS)
        plan["root_criteria"][0]["check"] = [REFUSED]
        monkeypatch.setattr(D, "decompose_spec", lambda *a, **k: copy.deepcopy(plan))
        monkeypatch.setattr(planning, "llm_factory", lambda *a, **k: Model())
    kw = {"planned into it": dict(request=GOAL), "its file handed in open": dict(plan=first, open_plan=True),
          "its plan handed in open": dict(request=GOAL, spec=A.parse(first)["spec"], open_plan=True)}[way]
    llm = Model(cut=turns(*(() if way == "its file handed in open" else (True,))))
    out, e = _project(monkeypatch, llm, **kw)
    assert e.graph.get_task(D.TaskId("root")) is None and out["root_id"] is None and llm.cut.left == []
    p = A.parse(out["text"])
    assert "counts" in names(out["text"]) and [k["id"] for k in p["spec"]["subtasks"]] == ["core", "io"] and p["goal"] == GOAL
    assert "Call auto_decompose again" not in str(out) and "open_plan" not in str(out)
    text = refine(Model(fixes=[{"root_criteria": [COUNTS]}]), out["text"], note="repair the check")
    assert TL._plan_written(text).get("refused_by_the_go") is None and len(A.parse(text)["spec"]["subtasks"]) == 2


@pytest.mark.parametrize("built", [True, False], ids=["built", "kept whole in its file"])
def test_one_repair_that_takes_from_the_goal_and_from_a_part_is_held_to_both(refine, built):
    """The goal's line and the part's sentence are each read and each kept, and each stands in the file — of a plan nothing was
    built of too, the kept sentence a finding that is open there."""
    core = {**mended()[0], "description": "counts the words"}
    fix = {**DROP, **({"update_subtasks": [core]} if built else {"subtasks": [core]})}
    llm = Model(**({"folds": [fix]} if built else {"fixes": [fix]}), cut=turns(True), clause=True)
    text = refine(llm, plan_of(COLUMNS if built else BARE, COUNTS))
    p = A.parse(text)
    assert "columns" in names(text) and why_kept(text) == {G.STATED} and ("not_read" in p["review"]) is not built
    (kept,) = p["review"]["kept_in_parts"]
    assert kept["sentence"] == "the counter" and "the counter" in p["spec"]["subtasks"][0]["description"]
    assert any("the counter" in k for k in held(text)), held(text)


@pytest.mark.parametrize("stated", [True, False], ids=["his", "not his"])
@pytest.mark.parametrize("verb", ["author", "refine"])
def test_a_plan_kept_whole_in_its_file_keeps_its_goals_line_its_parts_sentence_and_that_of_a_part_that_left(author, refine, verb, stated):
    """All three are read though nothing is built, the last over the plan the file holds; each kept is an open finding there."""
    plan = plan_of(BARE, COUNTS, broken=verb == "author")
    plan["subtasks"][1]["description"] = "keeps the old flags"
    fix = {**DROP, "subtasks": [{**mended()[0], "description": "counts the words"}], "remove_subtask_ids": ["io"]}
    llm = Model(fixes=[fix], cut=turns(True), clause=lambda c: stated or c != "keeps the old flags")
    text = author(llm, plan) if verb == "author" else refine(llm, plan)
    p = A.parse(text)
    assert p["review"]["not_read"] == G.UNADMITTED and [k["id"] for k in p["spec"]["subtasks"]] == ["core"]
    assert why_kept(text) == {G.STATED} and [x["part"] for x in p["review"]["kept_in_parts"]] == (["core", "io"] if stated else ["core"])
    assert llm.clauses_read.count("keeps the old flags") == (1 if stated else 2) and "left_with_its_part" not in p["review"]
    assert ("keeps the old flags" in str(held(text))) is stated and "the counter" in str(held(text))
    assert [x["sentence"] for x in p["review"].get("cut_from_parts", ())] == ([] if stated else ["keeps the old flags"])


# ── the return at the end of the rounds ──────────────────────────────────────────────────────────────────────────

BESIDE = {**REFUSED, "command": "./other | cat"}
WEAK = _probe("./wc2 a | head -1", "1")
#: …the repair moves the alignment into `counts`, beside a check the admission refuses, and nobody mends that
MOVED = {"root_criteria": [{**COUNTS, "check": [WC, ALIGN, BESIDE]}, {**COLUMNS, "check": [WEAK]}]}


@pytest.mark.parametrize("before", ["on record", "nothing on record", "beside a refused check"])
def test_a_demand_moved_beside_a_refused_check_is_compared_with_the_goal_the_round_took_up(refine, before):
    """The fold gives `columns` a check the admission refuses, so its text is a draft; the repair moves the alignment; at the end
    `counts` goes back without it. The goal the round took up said it, and no version of these repairs did in an admitted criterion."""
    given = BOTH
    if before == "on record":
        given = refine(Model([DROP], cut=BOTH_HIS), BOTH, note="count bytes too", his=True)
    elif before == "beside a refused check":
        given = refine(Model([fold({**COLUMNS, "check": [ALIGN, BESIDE]})], cut=BOTH_HIS), plan_of({**COLUMNS, "check": [BESIDE]}, COUNTS))
        assert A.parse(given)["review"]["not_read"], "the case itself: the file keeps the demand in a criterion it refuses"
    llm = Model([{**fold({**COLUMNS, "check": [ALIGN, BESIDE]}), "add_mappings": [{"criterion": "columns", "child_id": "core"}]}],
                fixes=[MOVED, {}], cut=BOTH_HIS)
    text = refine(llm, given, note="and lines")
    assert f"`{ALIGN['command']}`" in str(goal_of(text)), goal_of(text)
    assert G.NO_RECORD not in str(cuts_in(text)) and {k["criterion"] for k in kept_in(text)} == {"columns"}


def test_a_demand_the_file_holds_beside_a_refused_check_is_compared_with_nothing_on_record(refine):
    """The round takes up a file the admission refuses: his demand stands there in a criterion that is no admitted text."""
    text = refine(llm := Model(fixes=[MOVED, {}], cut=BOTH_HIS), plan_of({**COLUMNS, "check": [ALIGN, BESIDE]}, COUNTS))
    assert f"`{ALIGN['command']}`" in str(goal_of(text)), goal_of(text)
    assert G.NO_RECORD not in str(cuts_in(text)) and llm.cuts_read


def test_what_the_refused_draft_added_of_its_own_is_not_compared(author):
    """G25 beside it: a check a repair wrote into the draft stood in no admitted text, and the plan starts with no reading."""
    more = {"root_criteria": [{**COUNTS, "check": [WC, _probe("./wc2 -x", "1"), BESIDE]}], "subtasks": mended()}
    text = author(llm := Model(fixes=[{}, more], cut=turns()), plan_of(COUNTS, broken=True))
    assert goal_of(text)["counts"] == said_of(COUNTS) and llm.cuts_read == [] and held(text) == {}


PARTS_MODEL = PARTS.Model
SAID = [f"Sentence number {i} says so." for i in range(8)]
PROBES = {k: {**_probe(f"./t_{k}", "1"), "behaviour": f"b_{k}"} for k in "abcxyz"}


def random_plan(seed, plans, monkeypatch):
    """The files of a random authoring and of two notes' rounds on it, their repairs given at random — goal criteria over six
    checks, some beside one the admission refuses, parts dropped and described anew —, a perfect reader of what is his:
    (his checks, [the file after each])."""
    r = random.Random(seed)
    his_said, his = {as_demanded(s) for s in SAID if r.random() < .5}, {k for k in "abcxyz" if r.random() < .5}
    read = perfect(**{f"./t_{k}": f"./t_{k}" for k in his})

    class Both(PARTS_MODEL):
        def complete_structured(self, system, user, schema):
            return read(user) if schema is D.CUT_SCHEMA else super().complete_structured(system, user, schema)
    monkeypatch.setattr(PARTS, "Model", Both)
    base = PARTS.drafted(says=SAID[:3])
    base["subtasks"][1]["description"] = " ".join(SAID[3:5])
    base["root_criteria"] = [crit(m, f"own words of {m}", PROBES[k]) for m, k in zip("ABC", "abc")]
    base["subtasks"] = [{**k, "criteria": [{x: v for x, v in c.items() if x != "depends_on"} for c in k["criteria"]]} for k in base["subtasks"]]
    base["mappings"] = [{"criterion": m, "child_id": r.choice(["core", "io"])} for m in "ABC"]

    def given(as_fold=False):
        """A repair's answer, or a fold's."""
        crits = [crit(m, f"own words of {m}", *(PROBES[k] for k in r.sample("abcxyz", r.randint(1, 2))), *([BESIDE] if r.random() < .25 else []))
                 for m in "ABC" if r.random() < .8]
        parts, gone = [], []
        for k in base["subtasks"]:
            if (z := r.random()) < .2:
                gone.append(k["id"])
            elif z < .75:
                parts.append({**k, "description": " ".join(r.sample(SAID, r.randint(1, 4)))})
        maps = [{"criterion": c["name"], "child_id": r.choice(["core", "io"])} for c in crits]
        fields = ("add_root_criteria", "update_subtasks", "add_mappings") if as_fold else ("root_criteria", "subtasks", "mappings")
        return {"remove_root_criteria_names": ["A", "B", "C"], "remove_subtask_ids": gone[:1], **dict(zip(fields, (crits, parts, maps)))}
    says, drafted = lambda row, c: (as_demanded(c) in his_said,), copy.deepcopy(base)
    if r.random() < .7:
        drafted["subtasks"][0]["criteria"][0]["check"] = []
    texts = [plans.author(drafted, says, given(), given())[2]]
    for i in range(2):
        whole, whose, repairs, touched = given(True), r.random() < .5, [given(), given()], (r.random() < .5,)
        texts.append(plans.refine(texts[-1], says, whole, f"note {i} about it", his=whose, repairs=repairs, touched=touched)[2])
    return his, texts


def loses(his, text) -> list:
    """What the file `text` lost of the first draft's demands: his that its goal says no more, any other that it does not list —
    and a line it says no reading was made of."""
    p = A.parse(text)
    stand = " ".join(x.said for c in p["spec"]["root_criteria"] for x in G.lines(c))
    gone, told = {k for k in "abc" if f"`./t_{k}`" not in stand}, str(cuts_in(text))
    twice = [c["name"] for c in p["spec"]["root_criteria"]]
    return [*sorted(gone & his), *(k for k in sorted(gone - his) if f"./t_{k}`" not in told), *([G.NO_RECORD] if G.NO_RECORD in told else []),
            *(["one name twice"] if len(set(twice)) < len(twice) else [])]


@pytest.mark.parametrize("seed", [364, 439])
def test_the_two_plans_whose_demand_stood_beside_a_refused_check_in_the_file(plans, monkeypatch, tmp_path, seed):
    monkeypatch.setattr(planning, "data_dir", lambda: tmp_path)
    his, texts = random_plan(seed, plans, monkeypatch)
    assert [loses(his, t) for t in texts] == [[], [], []]


# ── a clause of the goal that his words do not ask and no check refuses ──────────────────────────────────────────

GREEN, SPLIT = "prints the count of lines, words and bytes, in green", ["prints the count of lines, words and bytes", "the output is green"]


def splits(monkeypatch, words, clauses, loose):
    """The split of a criterion's `words` into `clauses`, `loose` refused by no check, any other text one clause that is — for the
    authoring's rule and for the plan's review alike, each taking what is read of a text already as it stands."""
    def rule(e, t, llm, crits, read, stage):
        return {d: read[d] if d in read else [{"clause": x, "admits": f"not: {x}", "pinned": x != loose}
                                              for x in (clauses if c.description == words else [c.description])]
                for _, c in crits for d in [criterion_digest(c)]}
    monkeypatch.setattr(D, "unpinned_clauses", rule)
    monkeypatch.setattr(R, "unpinned_clauses", rule)


@pytest.fixture
def split(monkeypatch):
    """The split of GREEN, its second clause in words of the splitter's own."""
    splits(monkeypatch, GREEN, SPLIT, SPLIT[1])


@pytest.mark.parametrize("words", [GREEN, "counts match wc and in green"], ids=["in the splitter's own words", "joined by «and»"])
def test_a_clause_not_asked_that_cannot_be_taken_out_holds_no_go_and_is_the_repairs_once(author, refine, monkeypatch, words):
    """An ordinary plan of two parts, no note: it starts, and the repair is asked once to take the clause out."""
    loose = SPLIT[1] if words == GREEN else "in green"
    splits(monkeypatch, words, ["the count is right", loose], loose)
    llm = Model(clause=lambda c: c != loose)
    text = author(llm, plan_of(crit("counts", words, WC)))
    assert held(text) == {} and A.parse(text)["review"]["semantic_covered"] is True and goal_of(text)["counts"][0] == words
    (asked,) = llm.fixed
    assert f"«{loose}», which the person's words do not ask" in asked and "Take it out of the words" in asked and llm.clauses_read.count(loose) == 1
    # …nor in the rounds after, an agent's or his own: read again only over new words of his
    for his, readings in ((False, 0), (True, 1)):
        text = refine(later := Model(clause=False), text, note="count bytes too", his=his)
        assert held(text) == {} and later.fixed == [] and later.clauses_read.count(loose) == readings
    text = refine(Model(clause=True), text, note="in green, please", his=True)
    assert loose in str(held(text)), "asked by his words now, it holds as any clause of his no check decides"


def test_it_holds_nothing_after_a_round_of_the_authoring_that_wrote_another_criterion(author, split, monkeypatch):
    """The authoring keeps what it read of the criteria it wrote last; the review is told of the clause all the same."""
    monkeypatch.setattr(R, "SUFFICIENCY_READINGS", 1)
    more = {"add_root_criteria": [COLUMNS], "add_mappings": [{"criterion": "columns", "child_id": "core"}]}
    text = author(llm := Model([more], clause=lambda c: c != SPLIT[1], gaps=[OBLIGATION]), plan_of(crit("counts", GREEN, WC)))
    assert len(llm.told) == 1 and "columns" in goal_of(text) and SPLIT[1] not in str(held(text)), held(text)


def test_what_the_repair_takes_out_of_the_words_is_read_as_any_line(author, split):
    plain = crit("counts", SPLIT[0], WC)
    for said, stands in (((False, False), SPLIT[0]), ((True,), GREEN)):
        text = author(llm := Model(fixes=[{"root_criteria": [plain]}], cut=turns(*said)), plan_of(crit("counts", GREEN, WC)))
        assert goal_of(text)["counts"][0] == stands and llm.cut.left == [] and bool(cuts_in(text)) is (stands == SPLIT[0]) and held(text) == {}


def test_the_same_clause_asked_by_his_words_still_holds(author, split):
    text = author(llm := Model(clause=True), plan_of(crit("counts", GREEN, WC)))
    assert SPLIT[1] in str(held(text)) and "Pin a check of it" in llm.fixed[0] and goal_of(text)["counts"][0] == GREEN


def test_a_parts_criterion_keeps_mains_rule(author, split):
    """Its description is the clauses that stay: a demand nobody can decide does not stand in its contract."""
    plan = plan_of(COUNTS)
    plan["subtasks"][0]["criteria"][0]["description"] = GREEN
    text = author(llm := Model(), plan)
    (c, *_) = A.parse(text)["spec"]["subtasks"][0]["criteria"]
    assert c["description"] == SPLIT[0] and llm.fixed == [] and held(text) == {}


def test_a_contract_as_issued_is_no_goal_to_cut():
    agree = D._Agreement(None, _engine(), "root", GOAL, True, True)
    assert agree.goal is None and agree.goal_held(_goal(COLUMNS), _goal(COUNTS)) == _goal(COUNTS)
