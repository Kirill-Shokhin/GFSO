"""A repair takes a sentence out of a part's description only where the person's words are read twice as neither stating nor
implying it: read to state it, read both ways, or with no answer, the sentence stays where it stood beside what the repair
wrote, and a finding on it holds the go until a check of the plan is found to refuse its result. Measured (2026-12-29): of
four criteria a repair removed as «not asked», one was the person's demand. Each test is a whole history of a plan's file,
its number that of `docs/notes/GO_HOLDS_DESIGN.md` §8.

CONTROL (each run, each red — `cuts.Cuts`, `_Agreement.described`, `_why_kept`, `planning._review`): a «not stated» recorded and
reused → 37; the second reading dropped → 3, 4; the record keyed without its part → 37; a note not his counted among his words → 41;
a kept sentence's finding left to the next review → 43; a kept sentence put in a written one's place → 7–14, 18, 21; the
place left out of the question → 40; the text the repair's where a sentence was kept before → 38; sentences counted once → 36; one line break between the kept text and
the repair's, or a part of a text not parted from the next → the two of lower case, the one read back; a part that comes back not compared
with what it was → its two; a plan with no parts left to contact → its own; what ended a finding not kept, or not read again → the
check's; his new words not read over a kept sentence → the four of them; a silence recorded → the silent one's; his notes as a set → the repeated note's."""
import copy
import json
import random
import re
from collections import Counter

import pytest

import gfso.decompose as D
from gfso import tools_llm as TL
from gfso.config import CALLER, STANDING, Principal
from gfso.core.types import TaskId
from gfso.core.graph.review import pieces_of
from gfso.core.protocol.invariants import as_demanded
from gfso.critic.runner import CLAUSES_MARK, OWN_WORDS, WITNESS_MARK
from gfso.decompose import artifact as A, planning
from gfso.decompose.cuts import CUT, ENDED, GIVEN_UP, KEPT, LEFT, STATED as WHY_STATED, Rewritten, _text, _without
from tests.engines import _engine
from tests.support import numbered_words, words_read
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan, _probe

YES, NO = [True], [False]
COUNTS, LIBRARY = "Counts bytes.", "Uses the standard library only."
FOREIGN = "it imports numpy"
LIB = {"name": "library", "description": "uses the standard library only", "asked": "", "check": [_probe("./lib_test")]}
#: how his words may be read on a sentence: the values its items in one reply carry
STATED, NOT, BOTH, SILENT = [True], [False], [False, True], []


class Model:
    """The planning's model. `says`: {sentence: how the person's words are read on it, or a tuple of that reading after
    reading, the last standing}, or a function of (what the question shows of it, the sentence); `finds`: {sentence: the result a reading of the parts
    names on it wherever a part states it}; `splits`: {sentence: its clauses}, else itself; `refuses`: {a pinned command: the results its check refuses, by their words, or a function of
    what the witness is shown of the result}; `touched`: whether his note withdraws or changes a demand, as `says` gives a reading. Every
    other call answers that nothing is missing."""
    _model, stage_hint, on_tick, parallel_safe = "fake", "", None, False

    def __init__(self, says, finds=None, refuses=None, splits=None, touched=()):
        self.says = says if callable(says) else {as_demanded(k): v if isinstance(v, tuple) else (v,) for k, v in says.items()}
        self.finds, self.refuses, self.splits = {LIBRARY: FOREIGN} if finds is None else finds, refuses or {}, splits or {}
        self.calls, self.read, self.told, self.parts_read, self.touched, self.noted, self.asked = [], [], [], 0, touched, [], []

    def complete(self, prompt, context=None, **kw):
        self.calls.append({"cost_usd": 0.0})
        self.asked.append(prompt)
        if "# ITS PARTS" in prompt:
            self.parts_read += 1
            parts = re.split(r"^## PART ", prompt.split("# ITS PARTS", 1)[1], flags=re.M)[1:]
            return json.dumps({"gaps": [{"part": p.split("\n", 1)[0], "obligation": f"the part must: {s}", "sentence": s, "admits": r}
                                        for p in parts for s, r in self.finds.items() if as_demanded(s) in as_demanded(p)]})
        if "DECOMPOSITION LEVEL UNDER CHECK" in prompt:
            return json.dumps({"criteria": [{"criterion": c, "verdict": "sufficient", "why": "w"} for c in ("counts", "errors")],
                               "conflicts": [], "deferrals": []})
        if numbered_words(prompt):
            return json.dumps(words_read(prompt, ()))
        if CLAUSES_MARK in prompt:
            listed = re.findall(r"^(\d+)\. (.+?) — it is broken by: ", prompt, re.M)
            return json.dumps({"items": [{"n": n, "clauses": [{"clause": c, "admits": f"work that breaks «{c}»"} for c in self.splits.get(s, [s])]}
                                         for n, s in listed]})
        if WITNESS_MARK in prompt:
            checks = re.findall(r"^- (P\d+):(.*?)(?=^- P\d+:|^\S|\Z)", prompt.split("# THE CHECKS\n", 1)[1], re.M | re.S)
            shown = re.split(r"^(\d+)\. ", prompt.split(WITNESS_MARK, 1)[1].split("\n\nFor EACH", 1)[0], flags=re.M)[1:]
            results, catches = list(zip(shown[::2], shown[1::2])), lambda words, r: words(r) if callable(words) else words in r.split("\n")[0]
            return json.dumps({"results": [{"n": n, "clause": "it", "fails": [
                p for p, body in checks for cmd, words in self.refuses.items() if cmd in body and catches(words, r)]} for n, r in results]})
        if "AS ITS READING NAMED THEM" in prompt:
            asked = re.findall(r"^(\d+)\. ", prompt.split("AS ITS READING NAMED THEM\n", 1)[1].split("\n\nEach numbered", 1)[0], re.M)
            return json.dumps({"decided": [], "open": [{"n": n, "admits": FOREIGN, "kind": "unprobed_condition"} for n in asked]})
        return json.dumps({"verdict": "atomic", "why": "one", "gaps": [], "items": [], "results": [], "criteria": []})

    def complete_structured(self, system, user, schema):
        self.calls.append({"cost_usd": 0.0})
        if system == D.NOTE_PROMPT:
            rows = re.findall(r"^(\d+)\. clause: (.+)$", user.split("# CLAUSES\n", 1)[1], re.M)
            self.noted.append((user, [c for _, c in rows]))
            return {"items": [{"n": n, "changes": v} for n, c in rows for v in self.touched]}
        if system != D.STATED_PROMPT:
            return {"contradictions": [], "items": [], "add_criteria": []}
        rows = re.findall(r"^(\d+)\. clause: (.+)$", user.split("# CLAUSES\n", 1)[1], re.M)
        self.read.append((user, [c for _, c in rows]))
        shown = re.split(r"^\d+\. clause: ", user, flags=re.M)[1:]
        return {"items": [{"n": n, "stated": v} for (n, c), row in zip(rows, shown) for v in self._on(row, c)]}

    def _on(self, row, clause):
        if callable(self.says):
            return self.says(row, clause)
        first, *rest = self.says.get(as_demanded(clause), (SILENT,))
        self.says[as_demanded(clause)] = tuple(rest) or (first,)
        return first

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


def drafted(*criteria, says=(COUNTS, LIBRARY), io=None):
    """`_plan`, its part `core` described by the sentences `says` and holding `criteria` beside its own; `io`: that part's."""
    s = copy.deepcopy(_plan())
    core, other = s["subtasks"]
    core["description"], core["criteria"] = " ".join(says), [*core["criteria"], *copy.deepcopy(criteria)]
    if io:
        other["description"], other["criteria"] = io[0], [*other["criteria"], *copy.deepcopy(io[1:])]
    for c in [*s["root_criteria"], *(c for k in s["subtasks"] for c in k["criteria"])]:
        c.setdefault("asked", "counts lines")
    return s


def filed(plan, review=None):
    """The plan's file as a review with nothing open left it."""
    return A.render(GOAL, plan, {"by": "m", **(review or {})})


def patched(plan, says=None, gone=(), pid="core", more=(), **fields):
    """A repair's answer giving `pid` of `plan` again, described as `says` where given, less its criteria `gone`, with `more`."""
    (k,) = (k for k in plan["subtasks"] if k["id"] == pid)
    names = {c["name"] for c in more}
    return {"subtasks": [{**k, "criteria": [*(c for c in k["criteria"] if c["name"] not in {*gone, *names}), *more],
                          **({"description": says} if says is not None else {})}],
            "remove_subtask_criteria": [{"child_id": pid, "criterion": n} for n in gone], **fields}


def folded(plan, *a, **k):
    """`patched` as a fold answers it."""
    answer = patched(plan, *a, **k)
    return {"update_subtasks": answer.pop("subtasks"), **answer}


@pytest.fixture
def plans(monkeypatch):
    """`author(plan, says, *repairs)` and `refine(text, says, fold, note, his=)`, each (the file read back, its model, its text)."""
    def behind(llm, repairs):
        repairs = iter(repairs)
        for at, name in ((D, "default_llm"), (planning, "llm_factory")):
            monkeypatch.setattr(at, name, lambda *a, **k: llm)
        monkeypatch.setattr(D, "unpinned_clauses", lambda *a: {})
        monkeypatch.setattr(TL, "l2_gate_on", lambda *a: True)
        monkeypatch.setattr(D, "audit_fix", lambda l, req, sp, problems, ex, **_: llm.told.append(problems) or next(repairs, {}))
        return llm

    class Plans:
        @staticmethod
        def author(plan, says, *repairs, close=lambda e, q, r, a, l, spec, holes, *x, **k: (spec, holes, ()), **model):
            llm = behind(Model(says, **model), repairs)
            monkeypatch.setattr(D, "decompose_spec", lambda *a, **k: copy.deepcopy(plan))
            monkeypatch.setattr(D, "_close_the_goals_obligations", close)
            text = planning.author(GOAL, "m")
            return A.parse(text), llm, text

        @staticmethod
        def refine(text, says, fold, note="look again", his=True, repairs=(), **model):
            llm = behind(Model(says, **model), repairs)
            monkeypatch.setattr(planning, "signed_by_the_person", lambda: his)
            monkeypatch.setattr(D, "audit_fold", lambda l, req, view, holes, **k: llm.told.append(holes) or copy.deepcopy(fold))
            out = planning.refine(text, note, "m")
            return A.parse(out), llm, out
    return Plans


def core(p, pid="core"):
    return next(k for k in p["spec"]["subtasks"] if k["id"] == pid)


def said(p, pid="core"):
    return core(p, pid)["description"]


def kept(p, text, pid="core"):
    """The sentences the file holds kept in `pid`, each standing in its description, an open finding of the review and one the
    go's gate counts — all three, or the test fails."""
    listed = [x["sentence"] for x in p["review"].get(KEPT, ()) if x["part"] == pid]
    found = [g for g in p["review"]["undecided_obligations"] if g.get("kept") and g["part"] == f"root.{pid}"]
    assert [g["stated_by"] for g in found] == listed and all(g["admits"] for g in found), p["review"]
    stand = [as_demanded(s) for s, _ in pieces_of(said(p, pid))[1]]
    assert all(as_demanded(s) in stand for s in listed), (listed, said(p, pid))
    planning.mark_reviewed(text)
    held = TL.holds_the_go(text)
    assert all(any(s in k for k in held) for s in listed) and not (listed and p["review"]["semantic_covered"]), held
    return listed


def cut(p):
    return [(x["part"], x["sentence"]) for x in p["review"].get(CUT, ())]


def asked(llm):
    return [c for _, c in llm.read]


READINGS = pytest.mark.parametrize("read, calls", [(STATED, 1), (BOTH, 1), (SILENT, 2), ((NOT, STATED), 2), ((NOT, BOTH), 2),
                                                   ((NOT, SILENT), 3)],
                                   ids=["stated", "read both ways", "no answer", "a no then a yes", "a no then both", "a no then none"])


@READINGS
@pytest.mark.parametrize("gone", [(), ("library",)], ids=["alone", "with its criterion"])
def test_04_a_first_authorings_cut_of_what_may_be_his_is_undone_and_its_finding_holds(plans, read, calls, gone):
    plan = drafted(LIB)
    p, llm, text = plans.author(plan, {LIBRARY: read}, patched(plan, COUNTS, gone))
    assert said(p) == f"{COUNTS} {LIBRARY}" and kept(p, text) == [LIBRARY[:-1]] and not cut(p)
    assert ("library" in [c["name"] for c in core(p)["criteria"]]) is not bool(gone), "the repair itself landed"
    assert asked(llm) == [[LIBRARY[:-1]]] * calls and p["review"]["semantic_covered"] is False


@READINGS
def test_a_folds_cut_of_what_may_be_his_is_undone_too(plans, read, calls):
    plan = drafted(LIB)
    p, llm, text = plans.refine(filed(plan), {LIBRARY: read}, folded(plan, COUNTS, ("library",)))
    assert said(p) == f"{COUNTS} {LIBRARY}" and kept(p, text) == [LIBRARY[:-1]] and not cut(p) and len(llm.read) == calls


def test_the_second_reading_is_a_call_of_its_own_not_shown_the_first(plans):
    """Both sentences read «not stated» are asked again together; one read «stated» is not."""
    plan = drafted(LIB, says=(COUNTS, LIBRARY, "Prints a line."))
    _, llm, _ = plans.author(plan, {LIBRARY: NOT, "Prints a line.": STATED}, patched(plan, COUNTS))
    (first, a), (second, b) = llm.read
    assert (a, b) == ([LIBRARY[:-1], "Prints a line"], [LIBRARY[:-1]])
    assert second.split("# CLAUSES")[0] == first.split("# CLAUSES")[0], "told nothing of the first"


def test_01_a_sentence_kept_and_dropped_again_in_one_refine_is_read_once(plans):
    """The repair before the build and the fold read his words in two agreements."""
    plan = drafted({**LIB, "check": [_probe("cat {inputs}/none.txt")]})
    p, llm, text = plans.refine(filed(plan), {LIBRARY: (STATED, NOT)}, folded(plan, COUNTS),
                                repairs=[patched(plan, COUNTS, ("library",))])
    assert kept(p, text) == [LIBRARY[:-1]] and asked(llm) == [[LIBRARY[:-1]]] and not cut(p)


@pytest.mark.parametrize("note", ["", "look"], ids=["no note", "the same note"])
def test_02_a_later_refine_with_no_new_words_of_his_keeps_what_the_file_records(plans, note):
    plan = drafted(LIB)
    _, _, text = plans.refine(filed(plan), {LIBRARY: STATED}, folded(plan, COUNTS), "look")
    p, llm, text = plans.refine(text, {LIBRARY: NOT}, folded(plan, COUNTS), note)
    assert said(p) == f"{COUNTS} {LIBRARY}" and kept(p, text) == [LIBRARY[:-1]] and not cut(p) and llm.read == []


@pytest.mark.parametrize("touched, read, stays, readings", [(NO, NOT, True, 0), (BOTH, NOT, True, 0), (SILENT, NOT, True, 0),
                                                             (YES, (NOT, STATED), True, 2), (YES, NOT, False, 2)],
                         ids=["it does not", "both ways", "no answer", "it does, a no then a yes", "it does, two noes"])
def test_03_a_note_of_his_is_asked_first_whether_it_touches_the_demand(plans, touched, read, stays, readings):
    plan, note = drafted(LIB), "print a trailing newline"
    text = filed(plan)
    for before in ("look", ""):
        _, _, text = plans.refine(text, {LIBRARY: STATED}, folded(plan, COUNTS), before)
    p, llm, text = plans.refine(text, {LIBRARY: read}, folded(plan, COUNTS), note, touched=touched)
    assert len(llm.read) == readings and kept(p, text) == [LIBRARY[:-1]] * stays and bool(holds(text)) is stays
    assert said(p) == (f"{COUNTS} {LIBRARY}" if stays else COUNTS)
    assert p["review"].get(CUT, []) == ([] if stays else [
        {"part": "core", "sentence": LIBRARY[:-1], "forbade": FOREIGN, "given_up_by": note}]), "cut, and by which note"
    assert len(llm.noted) == (2 if touched is SILENT else 1), "one call, a silent one asked once more"
    asked_, rows = llm.noted[0]
    assert rows == [LIBRARY[:-1]] and f"# THE PERSON'S NOTE\n{note}\n" in asked_ and f"{COUNTS} ⟦{LIBRARY[:-1]}⟧" in asked_, "that note alone, and its place"
    if stays:
        _, llm, _ = plans.refine(text, {LIBRARY: NOT}, folded(plan, COUNTS), "", touched=YES)
        assert (llm.read, bool(llm.noted)) == ([], False) if touched is not SILENT else bool(llm.noted), "asked once of a note, save on a silence"


def written_over(plans, says, wrote, read, note="look", finds=None):
    """The plan described by `says`, its text written as `wrote` by a fold, his words read as `read`."""
    plan = drafted(says=says)
    return plans.refine(filed(plan), read, folded(plan, wrote), note, finds=finds or {})


#: …of the stored plan b181878ae194: what its parts say where a file is missing, and of the mean
MISSING = "При отсутствии файла, неверном JSON или неверной структуре: сообщение в stderr, код 1, stdout пуст."
MEAN = "mean — число с ровно двумя знаками (%.2f)."
COLUMN = "При отсутствии входного файла печатает сообщение в stderr и завершается с кодом 1."
#: …and of 9c4ed38e1534, whose refine 235d029ed32b put the note's words into it
FINDALL = "findall returns all non-overlapping group-0 texts."
OVER = [(7, MISSING, MISSING.replace("отсутствии файла, ", "").replace("структуре", "структуре входа")),
        (8, MISSING, MISSING.replace("код 1", "код 0")), (9, MEAN, MEAN.replace("ровно двумя", "любыми")),
        (10, COLUMN, COLUMN.replace("входного файла", "указанной колонки")), (11, LIBRARY, "Uses the numpy library only."),
        (12, "Calls the other tool.", "Calls not the other tool."), (13, "Exits 1 on a missing file.", "Exits 2 on a missing file."),
        (18, COUNTS, "Counts bytes and lines."),
        (21, FINDALL, FINDALL.replace("texts.", "texts (one group: the group's texts; several: tuples)."))]


@pytest.mark.parametrize("n, old, new", OVER, ids=[str(n) for n, *_ in OVER])
def test_a_kept_sentence_stands_where_it_stood_and_what_the_repair_wrote_stands_too(plans, n, old, new):
    p, llm, text = written_over(plans, ("Reads a file.", old, "Prints a line."), f"Reads a file. {new} Prints a line.",
                                {old: SILENT if n == 13 else STATED})
    assert said(p) == f"Reads a file. {old} Prints a line.\n\n{new}", "no written one leaves, none takes its place"
    assert kept(p, text) == [old[:-1]] and not cut(p) and asked(llm) == [[old[:-1]]] * (2 if n == 13 else 1)
    (x,) = p["review"][KEPT]
    assert x["written"] == [new[:-1]] and x["forbade"] == OWN_WORDS, "the entry names what stands beside it"


@pytest.mark.parametrize("n, old, new", OVER, ids=[str(n) for n, *_ in OVER])
def test_the_plans_own_sentence_leaves_for_what_the_repair_wrote_and_is_listed(plans, n, old, new):
    """11's other end, for each: read twice as not asked, the old one leaves and the new one stands, the text the repair's."""
    wrote = f"Reads a file. {new}  Prints a line."
    p, llm, _ = written_over(plans, ("Reads a file.", old, "Prints a line."), wrote, {old: NOT})
    assert said(p) == wrote and cut(p) == [("core", old[:-1])] and len(llm.read) == 2
    assert set(p["review"][CUT][0]) == {"part", "sentence", "forbade"}, "nothing guessed is listed"


def test_11_the_review_reads_the_new_sentence_as_the_repairs_own(plans):
    new = "Uses the numpy library only."
    p, _, text = written_over(plans, (COUNTS, LIBRARY), f"{COUNTS} {new}", {LIBRARY: STATED}, finds={new: "it uses another"})
    assert kept(p, text) == [LIBRARY[:-1]]
    assert [g.get("stated_by") for g in p["review"]["undecided_obligations"]] == [LIBRARY[:-1], new[:-1]], "each its own finding"


def test_14_two_of_his_dropped_for_one_near_both(plans):
    a, b = "Exits 1 on a missing file.", "Prints a message on a missing file."
    wrote = ["Exits with a message on a missing file.", "Exits 0 where the input is absent."]
    p, llm, text = written_over(plans, (a, COUNTS, b), " ".join([wrote[0], COUNTS, wrote[1]]), {a: STATED, b: STATED})
    assert said(p) == f"{a} {COUNTS} {b}\n\n{wrote[0]} {wrote[1]}" and kept(p, text) == [a[:-1], b[:-1]] and len(llm.read) == 1


HIS, READABLE = "Exits 1 on a missing file.", "Exits 3 on an unreadable column."


def test_15_a_cut_sentence_does_not_return_with_a_criterion_nor_displace_his(plans):
    p, _, text = written_over(plans, (COUNTS, READABLE), f"{COUNTS} {HIS}", {READABLE: NOT})
    assert said(p) == f"{COUNTS} {HIS}"
    states = {**LIB, "name": "column", "description": READABLE, "asked": "counts lines"}
    p, llm, _ = plans.refine(text, {}, folded(p["spec"], more=[states]), "", finds={})
    assert "column" in [c["name"] for c in core(p)["criteria"]], "the case itself"
    assert said(p) == f"{COUNTS} {HIS}" and cut(p) == [("core", READABLE[:-1])] and llm.read == []


def test_16_nor_with_a_criterion_the_end_of_the_rounds_gives_back(plans):
    refused = {**LIB, "name": "bad", "description": "never swaps", "asked": "counts lines", "check": [_probe("cat {inputs}/none.txt")]}
    plan = drafted({**LIB, "description": READABLE}, refused, says=(COUNTS, READABLE))
    p, llm, _ = plans.author(plan, {READABLE: NOT}, {}, patched(plan, f"{COUNTS} {HIS}", ("library",)), finds={})
    assert any("library comes back" in x for x in p["review"]["taken_back"]), "the case itself"
    assert said(p) == f"{COUNTS} {HIS}" and cut(p) == [("core", READABLE[:-1])] and len(llm.read) == 2


EXIT2 = {"name": "missing", "description": "exits 2 on a missing file", "asked": "a missing file exits", "check": [_probe("./miss_test", "2")]}
NOTE, TWO = "a missing file exits 2, not 1", "Exits 2 on a missing file."


def exit_changed(plans, read, **k):
    """His note changes the exit code; the fold writes it into the text and the criterion."""
    plan = drafted({**EXIT2, "description": "exits 1 on a missing file", "check": [_probe("./miss_test", "1")]}, says=(COUNTS, HIS))
    fold = folded(plan, f"{COUNTS} {TWO}", more=[EXIT2])
    return (*plans.refine(filed(plan), {HIS: read}, fold, NOTE, finds={}, **k), fold)


def test_19_his_note_read_as_withdrawing_the_old_demand_lets_it_leave(plans):
    p, llm, text, _ = exit_changed(plans, NOT)
    assert said(p) == f"{COUNTS} {TWO}" and cut(p) == [("core", HIS[:-1])] and not kept(p, text)
    assert all(NOTE in w and "a later one overrides an earlier word" in w for w, _ in llm.read) and len(llm.read) == 2


@pytest.mark.parametrize("read", [STATED, BOTH, SILENT], ids=["stated", "both ways", "no answer"])
def test_20_a_note_not_read_so_leaves_both_and_sent_again_changes_nothing(plans, read):
    p, _, text, fold = exit_changed(plans, read)
    both = f"{COUNTS} {HIS}\n\n{TWO}"
    assert said(p) == both and kept(p, text) == [HIS[:-1]]
    assert next(c for c in core(p)["criteria"] if c["name"] == "missing")["description"] == EXIT2["description"]
    p, llm, text = plans.refine(text, {HIS: read}, fold, "", finds={})
    assert said(p) == both and kept(p, text) == [HIS[:-1]] and len(llm.read) == (2 if read is SILENT else 0) and p["review"][KEPT][0]["written"] == [TWO[:-1]]
    p, llm, text = plans.refine(text, {HIS: read}, fold, NOTE, finds={}, touched=YES)
    assert said(p) == both and kept(p, text) == [HIS[:-1]] and len(llm.read) == (2 if read is SILENT else 1), "sent again it is new words of his"
    p, _, text = plans.refine(text, {HIS: NOT}, folded(p["spec"], f"{COUNTS} {TWO}"), "2 it is, 1 is withdrawn", finds={}, touched=YES)
    assert said(p) == f"{COUNTS} {TWO}" and not kept(p, text) and cut(p) == [("core", HIS[:-1])], "a new note of his is the lift"


UNDER = "Not required of this part:"


@pytest.mark.parametrize("later", [False, True], ids=["22 dropped under it", "38 moved under it by the next repair"])
def test_no_heading_a_repair_writes_stands_over_a_kept_sentence(plans, later):
    plan = drafted(says=(COUNTS, HIS))
    p, _, text = plans.refine(filed(plan), {HIS: STATED}, folded(plan, COUNTS if later else f"{COUNTS}\n{UNDER}"), finds={})
    if later:
        assert said(p) == f"{COUNTS} {HIS}"
        p, llm, text = plans.refine(text, {HIS: NOT}, folded(plan, f"{COUNTS}\n{UNDER}\n{HIS}"), "", finds={})
        assert llm.read == [], "it stands: nothing was taken out"
    assert said(p) == f"{COUNTS} {HIS}\n\n{UNDER}" and kept(p, text) == [HIS[:-1]]


def test_36_the_same_words_twice_in_a_part_one_dropped(plans):
    says = "On a missing file prints Error; exits 1. On an unknown column prints Error; exits 1."
    once = "On a missing file prints Error. On an unknown column prints Error; exits 1."
    p, llm, text = written_over(plans, (says,), once, {"exits 1": STATED})
    assert said(p) == says and kept(p, text) == ["exits 1"] and asked(llm) == [["exits 1"]]
    assert llm.read[0][0].count("⟦exits 1⟧") == 2, "shown at each place it stood"
    p, _, _ = written_over(plans, (says,), once, {"exits 1": NOT})
    assert said(p) == once and p["review"][CUT] == [{"part": "core", "sentence": "exits 1", "forbade": OWN_WORDS, "still_stands": 1}]


def test_36_the_occurrence_that_left_is_the_one_a_cut_beside_a_kept_sentence_takes(plans):
    says = f"{HIS} Prints A; exits 3. Prints B; exits 3."
    p, _, text = written_over(plans, (says,), "Prints A. Prints B; exits 3.", {HIS: STATED, "exits 3": NOT})
    assert said(p) == f"{HIS} Prints A. Prints B; exits 3." and kept(p, text) == [HIS[:-1]] and cut(p) == [("core", "exits 3")]


@pytest.mark.parametrize("rounds", [["io core"], ["io", "core"], ["core", "io"]], ids=["in one repair", "his last", "his first"])
def test_37_one_sentence_in_two_parts_his_in_one(plans, rounds):
    """Read by the part the question names: his words ask it of the counter alone."""
    his_in_core = lambda row, s: STATED if "it stood in the part «counting»" in row else NOT
    plan = drafted(io=(f"Opens files. {LIBRARY}",))
    drop = {k: folded(plan, t, pid=k)["update_subtasks"] for k, t in (("io", "Opens files."), ("core", COUNTS))}
    text = filed(plan)
    for pids in rounds:
        p, llm, text = plans.refine(text, his_in_core, {"update_subtasks": [x for k in pids.split() for x in drop[k]]}, "look")
    assert (said(p, "io"), said(p)) == ("Opens files.", f"{COUNTS} {LIBRARY}")
    assert cut(p) == [("io", LIBRARY[:-1])] and kept(p, text) == [LIBRARY[:-1]] and not kept(p, text, "io")


def test_37_nor_does_a_no_of_one_round_answer_for_the_next_in_one_refine(plans):
    """The repair before the build cuts it from the files part; its fold drops it from the counter, where his words ask it."""
    plan = drafted({**LIB, "check": [_probe("cat {inputs}/none.txt")]}, io=(f"Opens files. {LIBRARY}",))
    repair = {**patched(plan, "Opens files.", pid="io"), "remove_subtask_criteria": [{"child_id": "core", "criterion": "library"}]}
    p, llm, text = plans.refine(filed(plan), {LIBRARY: (NOT, NOT, STATED)}, folded(plan, COUNTS), repairs=[repair])
    assert len(llm.read) == 3 and cut(p) == [("io", LIBRARY[:-1])] and kept(p, text) == [LIBRARY[:-1]]


def test_39_a_next_repair_that_drops_nothing_reads_and_lists_nothing(plans):
    plan = drafted(says=(COUNTS, HIS))
    p, _, text = plans.refine(filed(plan), {HIS: STATED}, folded(plan, COUNTS), finds={})
    was = p["review"][KEPT]
    p, llm, text = plans.refine(text, {}, folded(p["spec"], f"{COUNTS} {HIS} Prints a line."), "", finds={})
    assert said(p) == f"{COUNTS} {HIS}\n\nPrints a line." and kept(p, text) == [HIS[:-1]] and p["review"][KEPT] == was and llm.read == []


@pytest.mark.parametrize("says, drop", [("Both tools read a missing file as an error. They exit 1 then.", "They exit 1 then"),
                                        ("On a missing file prints Error; exits 1.", "exits 1")], ids=["they", "after a semicolon"])
def test_40_a_sentence_that_says_nothing_alone_is_asked_in_its_place(plans, says, drop):
    seen = lambda row, s: STATED if "missing file" in row else NOT
    p, llm, text = written_over(plans, (says,), says.split(drop)[0].rstrip("; "), seen)
    assert said(p) == says and kept(p, text) == [drop]
    assert "«counting»" in llm.read[0][0] and says.replace(drop, f"⟦{drop}⟧") in llm.read[0][0]


def test_40_both_readings_are_shown_the_place(plans):
    _, llm, _ = written_over(plans, (COUNTS, "They exit 1 then."), COUNTS, {"They exit 1 then.": NOT})
    assert len(llm.read) == 2 and all(f"{COUNTS} ⟦They exit 1 then⟧." in w for w, _ in llm.read)


@pytest.mark.parametrize("note", ["drop the missing-file text from core", "print a trailing newline"], ids=["withdraws", "of something else"])
def test_41_a_note_not_recorded_as_his_withdraws_nothing_and_is_no_new_word(plans, note):
    plan = drafted(says=(COUNTS, HIS))
    _, _, text = plans.refine(filed(plan), {HIS: STATED}, folded(plan, COUNTS), finds={})
    p, llm, text = plans.refine(text, {HIS: NOT}, folded(plan, f"{COUNTS} {TWO}"), note, his=False, finds={})
    assert llm.read == [] and said(p) == f"{COUNTS} {HIS}\n\n{TWO}" and kept(p, text) == [HIS[:-1]]
    (x,) = p["review"][KEPT]
    assert x["written"] == [TWO[:-1]] and "stands beside it until you sign that note" in x["until"]


def test_41_a_first_reading_is_shown_another_note_apart_from_his(plans):
    plan = drafted(says=(COUNTS, HIS))
    _, _, text = plans.refine(filed(plan), {}, {}, "keep it small", finds={})
    _, llm, _ = plans.refine(text, {HIS: STATED}, folded(plan, COUNTS), "drop the missing-file text", his=False, finds={})
    words = llm.read[0][0].split("# CLAUSES")[0]
    his, others = words.split("NOTES NOT RECORDED AS THEIRS")
    assert "keep it small" in his and "drop the missing-file text" not in his
    assert "none withdraws" in others and "drop the missing-file text" in others


def test_42_keeping_a_sentence_no_finding_was_read_from_opens_one(plans):
    """Its check changed in the same repair: the sentence was decided, and nothing named it."""
    p, _, text, _ = exit_changed(plans, STATED)
    assert kept(p, text) == [HIS[:-1]] and p["review"][KEPT][0]["forbade"] == OWN_WORDS


def test_43_its_finding_stays_though_no_later_review_repeats_it(plans):
    plan = drafted()
    p, _, text = plans.refine(filed(plan), {LIBRARY: STATED}, folded(plan, COUNTS))
    assert p["review"][KEPT][0]["forbade"] == FOREIGN, "the result the reading that named the sentence gave"
    for _ in range(2):
        p, llm, text = plans.refine(text, {}, {"name": "wc three"}, "", finds={})
        assert llm.parts_read and kept(p, text) == [LIBRARY[:-1]] and len(p["review"]["undecided_obligations"]) == 1
    assert any("KEPT AGAINST A REPAIR" in str(x) and LIBRARY[:-1] in str(x) for x in llm.told), "the round is handed it"


def test_a_check_found_to_refuse_its_result_ends_the_finding_and_no_answer_does_not(plans):
    plan = drafted(says=(COUNTS, LIBRARY))
    _, _, text = plans.refine(filed(plan), {LIBRARY: STATED}, folded(plan, COUNTS), finds={})
    pinned = folded(plan, f"{COUNTS} {LIBRARY}", more=[{**LIB, "asked": LIBRARY}])
    p, _, held = plans.refine(text, {}, pinned, "", finds={})
    assert kept(p, held) == [LIBRARY[:-1]], "a check that refuses nothing of it"
    p, _, held = plans.refine(text, {}, pinned, "", finds={}, refuses={"./lib_test": "standard library"})
    assert not kept(p, held) and KEPT not in p["review"] and said(p) == f"{COUNTS} {LIBRARY}" and p["review"][ENDED][0]["over"]
    planning.mark_reviewed(held)
    assert TL.holds_the_go(held) == {}


def test_31_a_finding_read_from_a_description_no_repair_touched_holds_the_go(plans):
    p, llm, text = plans.author(drafted(), {})
    assert [(g["part"], g["stated_by"]) for g in p["review"]["undecided_obligations"]] == [("root.core", LIBRARY[:-1])] and not kept(p, text)
    assert len(TL.holds_the_go(text)) == 1 and llm.read == []


def test_a_kept_sentence_whose_part_is_split_is_still_asked_of_the_place_it_came_from(plans):
    """It stands word for word in one of the two: that one does not take the finding over."""
    plan = drafted(says=(COUNTS, HIS))
    p, _, text = plans.refine(filed(plan), {HIS: STATED}, folded(plan, COUNTS), finds={})
    p, llm, text = plans.refine(text, OWN, split_in_two(p["spec"], HIS), "", finds={})
    assert HIS in said(p, "exits") and [(x["part"], x["stood"]) for x in p["review"][KEPT]] == [("core", f"{COUNTS} ⟦{HIS[:-1]}⟧.")]
    assert holds(text) == [f"undecided: [root.core] {HIS[:-1]}"] and asked(llm) == [[COUNTS[:-1]]] * 2 and cut(p) == [("core", COUNTS[:-1])]


def split_in_two(plan, *carried):
    """A fold that gives `core` as two parts, `bytes` and `exits`, the second stating `carried`."""
    k = core({"spec": plan})
    two = [{**k, "id": i, "name": i, "description": " ".join(t), "writes": [f"{i}.c"], "criteria": [{**c, "name": f"{i}_{c['name']}"} for c in k["criteria"]]}
           for i, t in (("bytes", ("Counts every byte.",)), ("exits", ("Reads a file.", *carried)))]
    io = {**core({"spec": plan}, "io")}
    io["criteria"] = [{**c, "depends_on": "bytes"} if c.get("depends_on") else c for c in io["criteria"]]
    return {"remove_subtask_ids": ["core"], "add_subtasks": two, "update_subtasks": [io],
            "add_mappings": [{"criterion": "counts", "child_id": i} for i in ("bytes", "exits")],
            "add_deps": [{"from": "bytes", "to": "io", "glue": "opens", "reads": ["bytes.c"]}]}


#: …of the stored plan 843840a2188b, its `;` strung inside brackets: the command is his, the rest the plan's own
MIXED = ("calc/__main__.py implements python -m calc EXPR (prints str(result), exit 0; errors print a message to stderr, exit 1, "
         "no traceback; no argument or more than one argument prints usage mentioning quoting to stderr, exit 2; importing "
         "calc.__main__ is silent).")


def test_a_sentence_mixing_his_demand_with_the_plans_own_is_asked_whole_and_stays_whole(plans):
    """The reader answers as it is told: a clause of several things by any one of them only where the question says so."""
    told = STATED if "states several things is stated if the words ask any one of them" in D.STATED_PROMPT else NOT
    p, llm, text = written_over(plans, (COUNTS, MIXED), COUNTS, {MIXED: told})
    assert asked(llm) == [[MIXED[:-1]]] and said(p) == f"{COUNTS} {MIXED}" and kept(p, text) == [MIXED[:-1]]


def test_a_repair_before_the_build_reads_his_notes_too(plans):
    """A file the admission refuses is repaired before its round: the note it came with is his word there as well."""
    plan = drafted({**LIB, "check": [_probe("cat {inputs}/none.txt")]})
    p, llm, _ = plans.refine(filed(plan), {LIBRARY: STATED}, {}, "no numpy please", repairs=[patched(plan, COUNTS, ("library",))])
    assert LIBRARY in said(p) and "no numpy please" in llm.read[0][0], llm.read


def test_a_cut_whose_round_built_no_plan_ends_no_finding(plans, monkeypatch):
    """The fold's cut is read twice as not asked, and the round then leaves the plan as it stood."""
    plan = drafted(says=(COUNTS, HIS))
    _, _, text = plans.refine(filed(plan), {HIS: STATED}, folded(plan, COUNTS), finds={})

    def none(*a, **k):
        raise D.NoPlan("no contract", [])
    monkeypatch.setattr(D, "_build_verified", none)
    p, llm, text = plans.refine(text, {HIS: NOT}, folded(plan, COUNTS), "another word", finds={}, touched=YES)
    assert "given up" not in p["notes"][-1]["answer"], "it is kept and holds: nothing says it is given up"
    assert len(llm.read) == 2 and said(p) == f"{COUNTS} {HIS}" and kept(p, text) == [HIS[:-1]] and not cut(p)


def test_26_a_repair_that_drops_nothing_is_its_own_text_and_asks_nothing(plans):
    plan, wrote = drafted(LIB), f"{LIBRARY}\n\n  {COUNTS}   Prints a line ."
    p, llm, _ = plans.author(plan, {}, patched(plan, wrote, ("library",)))
    assert llm.told and said(p) == wrote and llm.read == []
    base = len(plans.author(plan, {}, patched(plan))[1].calls)
    assert len(llm.calls) == base, "no call beside those of a repair of its criteria"


def test_27_a_plan_with_no_parts_pays_no_call(plans):
    plan = drafted()
    leaf = {**plan, "root_criteria": [*plan["root_criteria"], LIB], "subtasks": [], "mappings": [], "deps": [], "accepted_risks": []}
    p, llm, _ = plans.author(leaf, {}, {"remove_root_criteria_names": ["library"]})
    assert llm.told and llm.read == [] and not llm.parts_read and not {KEPT, CUT, ENDED} & set(p["review"])


@pytest.mark.parametrize("text, out, left", [
    ("Reads A. Reads B.\n- Reads C.", {1}, "Reads A.\n- Reads C."),
    ("reads A; reads B; reads C. Then D.", {2}, "reads A; reads B. Then D."),
    ("reads A; reads B", {1}, "reads A"),
    ("reads A (as x; or y); reads B.", {0}, "reads B."),
    ("Reads A. Reads A. Reads B.", {1}, "Reads A. Reads B."),
])
def test_a_cut_takes_its_sentence_alone(text, out, left):
    lead, sentences = pieces_of(text)
    assert lead + "".join(map("".join, sentences)) == text, "nothing of a text is lost by reading it"
    assert _text(lead, _without(sentences, out)) == left


LOWER = "counts bytes; exits 1 on a missing file"
CODE = "exits 1 on a missing file"


@pytest.mark.parametrize("later", [NOT, STATED], ids=["a reader would say no", "stated"])
def test_a_kept_sentence_with_no_stop_is_read_back_apart_from_what_the_repair_wrote(plans, later):
    """No stop, and the repair's opens in lower case: on one line break the two were read back as one, and his was asked anew."""
    plan, wrote = drafted(says=(LOWER,)), LOWER.replace("1", "2")
    p, _, text = plans.refine(filed(plan), {CODE: STATED}, folded(plan, wrote), finds={})
    stand = [s for s, _ in pieces_of(said(p))[1]]
    assert stand == ["counts bytes", CODE, CODE.replace("1", "2")] and kept(p, text) == [CODE]
    p, llm, text = plans.refine(text, lambda row, s: later, folded(plan, wrote), "", finds={})
    assert llm.read == [] and [s for s, _ in pieces_of(said(p))[1]] == stand and kept(p, text) == [CODE]
    pin = {**EXIT2, "description": CODE, "asked": CODE}
    p, _, text = plans.refine(text, {}, folded(p["spec"], more=[pin]), "", finds={}, refuses={"./miss_test": CODE})
    assert not kept(p, text), "its one check is the planner's lift"


def test_what_a_part_says_is_read_back_as_what_was_written_of_it():
    """Whatever the punctuation: every sentence the repair may not take or wrote is a sentence of the text, and no other is."""
    rnd, keys = random.Random(7), lambda text: Counter(as_demanded(s) for s, _ in pieces_of(text)[1])
    pool = ["Exits 1 on a missing file", "exits 1", "prints Error", "reads (a; b)", "- counts bytes", "2. sums", "e.g. a", "«sums»", "$ ./wc a", "Sums:"]
    ends = [". ", "; ", ".\n", "\n", "\n- ", "! ", " ", "\n\n"]
    text = lambda: "".join(rnd.choice(pool) + rnd.choice(ends) for _ in range(rnd.randint(0, 6))).strip()
    for _ in range(4000):
        r = Rewritten({"id": "a", "description": (was := text())}, {"id": "a", "name": "a", "description": (now := text())})
        cut = {k for k in r.out if rnd.random() < .4}
        want = {k: max(n, keys(now)[k]) if k not in cut else keys(now)[k] for k, n in (keys(was) | keys(now)).items()}
        assert keys(r.description(cut, True)) == +Counter(want), (was, now, cut)


BAD = {**LIB, "name": "bad", "asked": "counts lines", "check": [_probe("cat {inputs}/none.txt")]}
OWN_ID = pytest.mark.parametrize("read, stays", [(STATED, True), (SILENT, True), (NOT, False)], ids=["stated", "no answer", "not stated"])


def _came_back(p, llm, text, stays, calls):
    assert said(p) == (f"{COUNTS} {HIS}" if stays else COUNTS) and kept(p, text) == [HIS[:-1]] * stays
    assert cut(p) == [("core", HIS[:-1])] * (not stays) and LEFT not in p["review"], "the part stands: nothing left with it"
    assert len(llm.read) == calls


@OWN_ID
def test_a_part_taken_back_and_given_again_under_its_id_is_the_part_it_was(plans, read, stays):
    plan = drafted(says=(COUNTS, HIS))
    k, good = core({"spec": plan}), core({"spec": drafted()})["criteria"]
    k["criteria"] = [{**BAD, "name": "c1"}]
    back = {"subtasks": [{**k, "description": COUNTS, "criteria": good}, core({"spec": plan}, "io")], "mappings": plan["mappings"], "deps": plan["deps"]}
    p, llm, text = plans.author(plan, {HIS: read}, {}, {}, back, finds={})
    assert len(llm.told) == 3, "the case itself: the third is the repair after the build, the part gone from what was built"
    _came_back(p, llm, text, stays, 1 if read is STATED else 2)


@OWN_ID
def test_a_part_removed_and_given_again_within_one_refine_too(plans, read, stays):
    plan = drafted(says=(COUNTS, HIS))
    k, io = core({"spec": plan}), core({"spec": plan}, "io")
    fold = {"remove_subtask_ids": ["core"], "add_subtasks": [{**k, "id": "tmp", "description": COUNTS, "criteria": [*k["criteria"], BAD]}],
            "add_mappings": [{"criterion": "counts", "child_id": "tmp"}],
            "update_subtasks": [{**io, "criteria": [{**c, **({"depends_on": "tmp"} if c.get("depends_on") else {})} for c in io["criteria"]]}],
            "add_deps": [{"from": "tmp", "to": "io", "glue": "opens", "reads": ["wc.c"]}]}
    back = {"remove_subtask_ids": ["tmp"], "subtasks": [{**k, "description": COUNTS}, io], "mappings": plan["mappings"], "deps": plan["deps"]}
    p, llm, text = plans.refine(filed(plan), {HIS: read}, fold, "", finds={}, repairs=[back])
    _came_back(p, llm, text, stays, 1 if read is STATED else 2)


NO_PARTS = {"remove_subtask_ids": ["core", "io"], "mappings": [], "deps": []}


#: the plan's own sentences of `drafted`'s two parts, read so where a part of it leaves
OPENS = "opens files and stdin"
OWN = {COUNTS: NOT, OPENS: NOT}


def to_a_leaf(plans, read, **k):
    """An authoring that keeps his sentence, its next repair taking out every part."""
    plan = drafted(BAD, says=(COUNTS, HIS))
    p, llm, text = plans.author(plan, {HIS: read, **OWN}, patched(plan, COUNTS), NO_PARTS, finds={}, **k)
    assert not p["spec"].get("subtasks"), "the case itself"
    return p, llm, text


def holds(text):
    planning.mark_reviewed(text)
    return list(TL.holds_the_go(text))


@pytest.mark.parametrize("read", [STATED, BOTH, SILENT], ids=["stated", "read both ways", "no answer"])
def test_a_plan_repaired_down_to_one_node_is_held_by_it_and_says_what_lifts_it(plans, monkeypatch, read):
    _, _, text = to_a_leaf(plans, read)
    assert holds(text) == [f"undecided: [root.core] {HIS[:-1]}"]
    said_ = TL._plan_written(text)["say"]
    assert f"The go is held by «{HIS[:-1]}»" in said_ and "own go over it" in said_ and "give the go" not in said_
    assert ("a check of the goal that quotes their words" in said_) is (read is STATED), "the lift is one that is there"
    monkeypatch.setattr(TL, "l2_gate_on", lambda *a: False)
    said_ = TL._plan_written(text)["say"]
    assert "1 stand(s) kept" in said_ and "The go is held" not in said_, "with the gate off nothing holds, and nothing says so"


def test_and_in_a_refine_of_a_file_with_a_refused_check(plans):
    plan = drafted(BAD, says=(COUNTS, HIS))
    entry = {"part": "core", "sentence": HIS[:-1], "why": WHY_STATED, "forbade": OWN_WORDS, "written": [], "until": "u", "stood": f"{COUNTS} ⟦{HIS[:-1]}⟧.",
             "words": D.Cuts().said.over(GOAL)}
    _, llm, text = plans.refine(filed(plan, {KEPT: [entry]}), OWN, {}, "", finds={}, repairs=[NO_PARTS])
    assert holds(text) == [f"undecided: [root.core] {HIS[:-1]}"] and asked(llm) == [[COUNTS[:-1], OPENS]] * 2


def test_a_check_of_the_goal_that_quotes_his_words_ends_it_there(plans):
    p, _, text = to_a_leaf(plans, STATED)
    pin = {**EXIT2, "check": [_probe("./miss_test", "1")]}
    fold = {"add_root_criteria": [pin]}
    p, _, held = plans.refine(text, {}, fold, "", finds={})
    assert holds(held), "one that refuses nothing of it"
    p, llm, text = plans.refine(text, {}, fold, "", finds={}, refuses={"./miss_test": "missing file"})
    assert not holds(text) and not any("states nothing the request asks" in str(x) for x in llm.told)
    assert "The go is held" not in TL._plan_written(text)["say"] and "ive the go" in TL._plan_written(text)["say"]


def _as(who, verb, e, **k):
    token = CALLER.set(who)
    try:
        return TL.TOOLS[verb](e, **k)
    finally:
        CALLER.reset(token)


def test_an_agents_go_over_it_is_refused_and_the_persons_is_his_choice_on_record(plans, monkeypatch):
    _, _, text = to_a_leaf(plans, SILENT)
    planning.mark_reviewed(text)
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e, root = _engine(), TaskId("root")
    out = _as(Principal("engineering", ("engineering",), "tok-eng", "token"), "auto_decompose", e, plan=text)
    assert out["refused"] and HIS[:-1] in out["error"] and "own go over it" in out["error"] and e.graph.get_task(root) is None
    out = _as(STANDING, "auto_decompose", e, plan=text)
    (key,) = out["open_findings"]
    assert HIS[:-1] in key and e.graph.get_task(root) is None, "his go names it to him, nothing issued"
    _as(STANDING, "dispute_finding", e, task_id="root", criterion=key, why="contact will show it", kind="explore", draft=True)
    out = _as(STANDING, "auto_decompose", e, root_id="root", land=True)
    assert not out.get("error") and e.graph.get_task(root) is not None, out
    assert e.get_critique(root)["disputes"][key]["why"] == "contact will show it"
    e.stop()


def test_a_one_node_plan_that_keeps_nothing_says_and_holds_what_it_did(plans):
    leaf = {**drafted(), "subtasks": [], "mappings": [], "deps": [], "accepted_risks": []}
    p, _, text = plans.author(leaf, {})
    assert not holds(text) and not {CUT, KEPT, ENDED, LEFT} & set(p["review"]) and "Of the parts'" not in TL._plan_written(text)["say"]


@pytest.mark.parametrize("change", ["removed", "its check changed", "only reworded"])
def test_what_ended_the_finding_gone_or_changed_it_is_open_again(plans, change):
    plan, refuses = drafted(), {"./lib_test": "standard library"}
    _, _, text = plans.refine(filed(plan), {LIBRARY: STATED}, folded(plan, COUNTS), finds={})
    p, _, text = plans.refine(text, {}, folded(drafted(), more=[{**LIB, "asked": LIBRARY}]), "", finds={}, refuses=refuses)
    assert not holds(text) and p["review"][ENDED][0]["sentence"] == LIBRARY[:-1]
    assert planning.BEYOND not in p["review"], "the file does not invite its removal"
    p, _, _ = plans.refine(text, {LIBRARY: NOT}, folded(p["spec"], COUNTS), "any library will do", finds={}, refuses=refuses, touched=YES)
    assert cut(p) and p["review"][planning.BEYOND] == ["core / library: uses the standard library only"], "asked by nothing once it is cut"
    p, llm, same = plans.refine(text, {}, {"name": "wc three"}, "", finds={}, refuses=refuses)
    assert not holds(same) and p["review"][ENDED]
    fold = {"removed": folded(p["spec"], gone=("library",)),
            "its check changed": folded(p["spec"], more=[{**LIB, "asked": LIBRARY, "check": [_probe("./other_test")]}]),
            "only reworded": folded(p["spec"], more=[{**LIB, "asked": LIBRARY, "description": "imports nothing else"}])}[change]
    p, llm, text = plans.refine(same, {}, fold, "", finds={}, refuses=refuses)
    assert llm.read == [] and said(p) == f"{COUNTS} {LIBRARY}"
    assert kept(p, text) == [LIBRARY[:-1]] * (change != "only reworded") and bool(p["review"].get(ENDED)) is (change == "only reworded")
    p, _, text = plans.refine(text, {}, folded(p["spec"], more=[{**LIB, "asked": LIBRARY}]), "", finds={}, refuses=refuses)
    assert not holds(text), "and a check that refuses it ends it again"


WITHDRAWN = "a missing file is nobody's concern: withdrawn"


def nowhere(plans):
    """His sentence kept, its part split, and in neither of the two."""
    plan = drafted(says=(COUNTS, "It names the file.", "They exit 1 then."))
    p, _, text = plans.refine(filed(plan), {"They exit 1 then.": STATED}, folded(plan, f"{COUNTS} It names the file."), finds={})
    p, llm, text = plans.refine(text, {**OWN, "It names the file.": NOT}, split_in_two(p["spec"]), "", finds={})
    assert [x["sentence"] for x in p["review"][KEPT]] == ["They exit 1 then"] and holds(text)
    assert asked(llm) == [[COUNTS[:-1], "It names the file"]] * 2, "the kept one has its answer"
    return p, text


@pytest.mark.parametrize("read, ends", [(NOT, True), (STATED, False), ((NOT, STATED), False), (SILENT, False)],
                         ids=["two noes", "stated", "a no then a yes", "no answer"])
def test_a_kept_sentence_that_stands_nowhere_is_read_over_his_new_words(plans, read, ends):
    _, text = nowhere(plans)
    p, llm, text = plans.refine(text, {"They exit 1 then.": read}, {"name": "again"}, WITHDRAWN, finds={}, touched=YES)
    assert bool(holds(text)) is not ends and len(llm.read) == (1 if read is STATED else 2)
    assert all(WITHDRAWN in w and "It names the file. ⟦They exit 1 then⟧" in w for w, _ in llm.read), "shown where it stood"
    assert (("core", "They exit 1 then") in cut(p)) is ends and named_once(p, "They exit 1 then") == (CUT if ends else KEPT)
    p, llm, text = plans.refine(text, {"They exit 1 then.": NOT}, {"name": "once more"}, "", finds={}, touched=YES)
    assert len(llm.read) == (2 if read is SILENT else 0), "an answer stands for the same words; a silence was none"


@pytest.mark.parametrize("touched, his, read, ends", [(YES, True, NOT, True), (YES, True, STATED, False), (NO, True, NOT, False),
                                                      (SILENT, True, NOT, False), (YES, False, NOT, False)],
                         ids=["it withdraws, two noes", "it withdraws, stated", "of something else", "no answer", "a note not his"])
@pytest.mark.parametrize("raised", [False, True], ids=["", "a review names it too"])
def test_one_that_stands_ends_by_his_note_alone_and_is_listed_as_given_up(plans, touched, his, read, ends, raised):
    plan, finds = drafted(says=(COUNTS, HIS)), {HIS: "exit 0"} if raised else {}
    _, _, text = plans.refine(filed(plan), {HIS: STATED}, folded(plan, COUNTS), finds={})
    p, llm, text = plans.refine(text, {HIS: read}, {"name": "again"}, WITHDRAWN, his=his, finds=finds, touched=touched)
    assert said(p) == f"{COUNTS} {HIS}" and not cut(p), "no repair took it out: it stands"
    assert kept(p, text) == [HIS[:-1]] * (not ends) and len(llm.read) == (0 if not his or touched is not YES else 2 if ends else 1)
    assert p["review"].get(GIVEN_UP, []) == [{"part": "core", "sentence": HIS[:-1], "forbade": OWN_WORDS, "given_up_by": WITHDRAWN}] * ends
    assert (f"given up by the person's note, holding the go no more: «{HIS[:-1]}»" in p["notes"][-1]["answer"]) is ends
    assert (f"1 more stand(s) in the text and hold(s) nothing, given up by a note of theirs (review.{GIVEN_UP})" in TL._plan_written(text)["say"]) is ends
    if ends:
        p, _, _ = plans.refine(text, {HIS: NOT}, folded(p["spec"], COUNTS), "", finds={})
        assert cut(p) == [("core", HIS[:-1])] and GIVEN_UP not in p["review"], "taken out later, it is cut"


LISTS = (CUT, KEPT, ENDED, GIVEN_UP, LEFT)


def named_once(p, sentence):
    """The one list of the file that names the sentence; more than one, or none, fails."""
    (name,) = [n for n in LISTS for x in p["review"].get(n, ()) if x["sentence"] == sentence]
    return name


def test_a_silence_keeps_the_sentence_for_its_repair_and_is_asked_again(plans):
    heart = "This part is the heart of the tool."
    plan = drafted(says=(COUNTS, heart))
    p, _, text = plans.refine(filed(plan), {heart: SILENT}, folded(plan, COUNTS), finds={})
    assert kept(p, text) == [heart[:-1]]
    p, llm, text = plans.refine(text, {heart: NOT}, {"name": "x"}, "", finds={})
    assert kept(p, text) == [heart[:-1]] and llm.read == [], "it stands, and no repair took it out: a taking out asks it"
    p, llm, text = plans.refine(text, {heart: (NOT, SILENT)}, folded(plan, COUNTS), "", finds={})
    assert kept(p, text) == [heart[:-1]] and len(llm.read) == 3, "one no and a silence are not two noes"
    p, llm, text = plans.refine(text, {heart: NOT}, folded(plan, COUNTS), "", finds={})
    assert not kept(p, text) and said(p) == COUNTS and cut(p) == [("core", heart[:-1])] and len(llm.read) == 2


def test_a_silence_over_his_new_words_leaves_the_answer_he_had_and_is_asked_once_a_round(plans):
    plan = drafted(says=(COUNTS, HIS))
    _, _, text = plans.refine(filed(plan), {HIS: STATED}, folded(plan, COUNTS), finds={})
    p, llm, text = plans.refine(text, {HIS: SILENT}, folded(plan, COUNTS), "print a trailing newline", finds={}, touched=YES)
    assert kept(p, text) == [HIS[:-1]] and p["review"][KEPT][0]["why"] == WHY_STATED and len(llm.read) == 2


def test_his_note_repeated_after_its_opposite_is_new_words(plans):
    plan, ignored = drafted(says=(COUNTS, HIS)), "a missing file is ignored"
    text = filed(plan)
    for note in (ignored, "a missing file exits 1 after all"):
        p, llm, text = plans.refine(text, {HIS: STATED}, folded(plan, COUNTS), note, finds={}, touched=YES)
        assert len(llm.read) == 1
    p, llm, text = plans.refine(text, {HIS: NOT}, folded(plan, COUNTS), ignored, finds={}, touched=YES)
    assert len(llm.read) == 2 and not kept(p, text) and cut(p) == [("core", HIS[:-1])]


def _the_case(block):
    """What a reader who obeys the place says of a check of an unknown column: it refuses the result where every marked place is of that
    case, by the case named last before it — and where it is shown no place, by the words alone."""
    text = block.partition("\n   | ")[2]
    return all(text.rfind("unknown column", 0, m.start()) > text.rfind("missing file", 0, m.start()) for m in re.finditer("⟦", text))


COLUMN_CHECK = {**LIB, "name": "col", "description": "an unknown column exits 1", "asked": "counts lines", "check": [_probe("./col_test", "1")]}
TWINS = "On a missing file prints Error; exits 1. On an unknown column prints Usage; exits 1."


@pytest.mark.parametrize("says, wrote, sentence", [
    ((TWINS,), "On a missing file prints Error. On an unknown column prints Usage; exits 1.", "exits 1"),
    ((TWINS,), "On a missing file prints Error to stderr. On an unknown column prints Usage to stderr; exits 1.", "exits 1"),
    (("A missing file is an error.", "They exit 1 then."), "A missing file is an error.", "They exit 1 then")],
    ids=["its twin in the part is checked", "both neighbours rewritten", "a pronoun"])
def test_a_check_of_another_case_does_not_end_the_hold(plans, says, wrote, sentence):
    """The witness and the splitter are shown the sentence where it stood: «exits 1» alone, the check of an unknown column refused it.
    Of two alike no order tells which left, so both places are marked: by order, the column's was, and its check rightly refused that."""
    plan = drafted(COLUMN_CHECK, says=says)
    p, llm, text = plans.refine(filed(plan), {"On a missing file prints Error": NOT, "On an unknown column prints Usage": NOT, sentence: STATED},
                                folded(plan, wrote), "", finds={}, refuses={"./col_test": _the_case})
    assert kept(p, text) == [sentence]
    marked_ = says[0].replace("exits 1", "⟦exits 1⟧") if says == (TWINS,) else f"{says[0]} ⟦{sentence}⟧."
    assert p["review"][KEPT][0]["stood"] == marked_, "marked at every place it stood"
    shown = [x for x in llm.asked if re.search(rf"^1\. ({sentence} — it is broken|work that breaks «{sentence}»)", x, re.M)]
    assert len(shown) == 2 and all(marked_ in x for x in shown)
    _, llm, _ = plans.refine(text, {}, {"name": "x"}, "", finds={})
    assert f"breaks if: {OWN_WORDS}; the sentence between ⟦ and ⟧ of: {marked_}" in llm.told[-1], "and so is the planner, who owes its check"


def test_nor_does_the_check_of_a_part_where_it_stands_word_for_word(plans):
    first = "On a missing file prints Error"
    plan = drafted(says=(f"{first}; exits 1.",), io=("On an unknown column prints Usage; exits 1.",))
    _, _, text = plans.refine(filed(plan), {"exits 1": STATED}, folded(plan, f"{first}."), finds={})
    fold = split_in_two(plan, f"{first}.")
    fold["update_subtasks"][0]["criteria"] += [COLUMN_CHECK]
    p, llm, text = plans.refine(text, {}, fold, "", finds={}, refuses={"./col_test": _the_case})
    assert holds(text) == ["undecided: [root.core] exits 1"] and llm.read == [] and named_once(p, "exits 1") == KEPT


def test_a_place_it_came_to_later_is_held_beside_the_first(plans):
    """A repair writes the sentence for another case, and a later one drops that: the finding is of both texts."""
    first, second = "On a missing file prints Error; exits 1.", "On an unknown column prints Usage; exits 1."
    plan = drafted(COLUMN_CHECK, says=(first,))
    p, _, text = plans.refine(filed(plan), {"exits 1": STATED}, folded(plan, "On a missing file prints Error."), "", finds={})
    p, _, text = plans.refine(text, {}, folded(p["spec"], f"{first} {second}"), "", finds={})
    p, _, text = plans.refine(text, {}, folded(p["spec"], f"{first} On an unknown column prints Usage."), "", finds={}, refuses={"./col_test": _the_case})
    assert kept(p, text) == ["exits 1"] and [s for s, _ in pieces_of(said(p))[1]].count("exits 1") == 2
    assert p["review"][KEPT][0]["stood"] == "\n\n".join(x.replace("exits 1", "⟦exits 1⟧") for x in (first, first, second))


def test_the_plans_findings_sent_back_as_the_note_are_no_words_of_his(plans):
    """His agent, on his login, does what the answer over a held plan says; a reader by the letter answers by what it is shown."""
    heart = "This part is the heart of the tool."
    plan, told = drafted(says=(COUNTS, heart)), {}
    p, _, text = plans.refine(filed(plan), {heart: SILENT}, folded(plan, COUNTS), "", finds={})
    review, key = p["review"], holds(text)[0]
    for note in (key, f"{key} — admits: {OWN_WORDS}", review["semantic_findings"]):
        p, llm, after = plans.refine(text, {heart: NOT}, folded(plan, COUNTS), note, finds={}, touched=YES)
        assert cut(p) == [("core", heart[:-1])] and not holds(after) and not llm.noted
        assert heart[:-1] not in llm.read[0][0].split("# CLAUSES")[0], "it is not shown as his"
        assert p["notes"][-1]["note"] == note and p["notes"][-1]["words"] == "", "the note stands as sent, his words beside it"
    p, llm, _ = plans.refine(text, {heart: STATED}, folded(plan, COUNTS), f"{key}; keep it, it matters", finds={})
    quoted = f"[quoted from the plan, no word of theirs: {key}]"
    assert f"- {quoted}; keep it, it matters" in llm.read[0][0], "what he adds is his, and of what he says it"


def test_a_finding_he_quotes_to_answer_it_stays_in_his_note_marked_as_the_plans(plans):
    """«Withdrawn: …» less what it quotes withdrew nothing a reader could name, and of two he answers which was which was lost."""
    plan = drafted(says=(COUNTS, HIS, LIBRARY))
    _, _, text = plans.refine(filed(plan), {HIS: STATED, LIBRARY: STATED}, folded(plan, COUNTS), finds={})
    a, b = holds(text)
    qa, qb = (f"[quoted from the plan, no word of theirs: {k}]" for k in (a, b))
    for note, words in ((f"Withdrawn: {a}", f"Withdrawn: {qa}"), (f"{a} — not needed. {b} — keep it.", f"{qa} — not needed. {qb} — keep it."),
                        (f"{a} — admits: {OWN_WORDS}. {a}: withdrawn", f"[quoted from the plan, no word of theirs: {a} — admits: {OWN_WORDS}]. {qa}: withdrawn")):
        p, llm, _ = plans.refine(text, {}, {"name": "x"}, note, finds={}, touched=NO)
        assert p["notes"][-1]["words"] == words and f"# THE PERSON'S NOTE\n{words}\n" in llm.noted[0][0]


def test_one_kept_on_no_answer_that_stands_in_no_part_is_asked_at_every_refine(plans):
    _, _, text = to_a_leaf(plans, SILENT)
    p, llm, text = plans.refine(text, {HIS: SILENT}, {"name": "x"}, "", finds={})
    assert holds(text) and len(llm.read) == 2 and named_once(p, HIS[:-1]) == KEPT
    p, llm, text = plans.refine(text, {HIS: (NOT, STATED)}, {"name": "x"}, "", finds={})
    assert holds(text) and p["review"][KEPT][0]["why"] != WHY_STATED and len(llm.read) == 2
    p, llm, text = plans.refine(text, {HIS: NOT}, {"name": "x"}, "", finds={})
    assert holds(text) and llm.read == [], "the readings that differed are an answer"
    _, _, text = to_a_leaf(plans, SILENT)
    p, llm, text = plans.refine(text, {HIS: NOT}, {"name": "x"}, "", finds={})
    assert not holds(text) and named_once(p, HIS[:-1]) == CUT


@pytest.mark.parametrize("refuses, ends", [({"./enc_test": "utf-8-sig"}, False), ({"./enc_test": "utf-8-sig", "./nl_test": "newline"}, True)],
                         ids=["half of it", "the whole of it"])
def test_a_sentence_of_two_demands_ends_on_a_check_that_refuses_both(plans, refuses, ends):
    csv = "Reads CSV (utf-8-sig, newline='')."
    plan = drafted(says=(COUNTS, csv))
    p, _, text = plans.refine(filed(plan), {csv: STATED}, folded(plan, COUNTS), finds={}, splits={csv[:-1]: ["utf-8-sig", "newline=''"]})
    pin = {**LIB, "name": "csv", "description": "reads CSV", "asked": csv, "check": [_probe("./enc_test"), _probe("./nl_test")]}
    p, llm, text = plans.refine(text, {}, folded(p["spec"], more=[pin]), "", finds={}, refuses=refuses)
    assert kept(p, text) == [csv[:-1]] * (not ends) and "csv" in [c["name"] for c in core(p)["criteria"]]
