"""The command the person's words start the result by reaches the plan's checks: the one reading of his words copies its
start, the plan's author has it before a check is written, a draft with it in no check is asked once for one more, and
what the plan did with it is told with a count. His words have one reader; the code compares letters, and nothing it does
takes a check, an option or a version away. The whole authoring runs here, by scripted answers.

CONTROLS (each run): a start taken from a document → the document test; one a single reading named taken → the readings
test; a field left out read as an empty list, or an empty list as one left out → its two cases; a range read as an empty list → its test; a copy not looked up in his sentence → the not-a-copy case; `_copied` keeping the marks → the marks case;
`starts` asked of a sentence that obliges only → the background test; the block left out of the fold → the first-draft tests;
the place's lack, or a backslash, not read → its case of the withheld test; `only_the_start_is_new` without its `expect`, its command or its `inputs`
rule → those hostile answers; the admission not asked in `_with_one_typing` → the inadmissible-draft test; the draft left out of
`history` → the history test; `agree.starts` not emptied → the one-ask test; a start told only where a check lacks it → the misread and the first-draft tests;
`typed` true of any part of a word → the whole-words cases; the request's command silenced by a note → the after-a-note test; an earlier note's command told, or the first note
taken for the last → the last-note test; the note always offered → the answered-note test."""
import json

import pytest

import gfso.decompose as D
import gfso.observe as O
import gfso.tools_llm as TL
from gfso.adapters.execution import LocalExecution
from gfso.core.graph.review import DOCUMENTS_NAMED
from gfso.core.types import TaskId
from gfso.decompose import artifact, his_command as H, planning
from gfso.mcp import server
from tests.support import make_engine, numbered_words
from tests.test_a_check_holding_on_the_base_is_shown_it_can_fail import needs_bash
from tests.test_a_leaf_goal_is_planned_without_the_search import SPLIT_PATCH, Planned
from tests.test_a_pin_that_cannot_run_is_repaired_before_the_go import _Review

HIS, THEIRS = "python exts.py", "python3 exts.py d"
SAYS = f"`{HIS} DIR` prints the count."
GOAL = f"{SAYS} It exits 1 on a missing file."
INPUTS = {"d/a.py": "x"}


def _check(command, expect="1", **more):
    return {"behaviour": "prints the count", "command": command, "expect": expect, **more}


def _crit(name, *checks, n=1):
    return {"name": name, "description": name, "asked": "prints the count", "check": list(checks), "obligations": [n]}


def _fold(*commands, second="./exts.py nofile"):
    """A leaf fold: `counts` with a check for each of `commands`, `refuses` with one that starts nothing by a launcher."""
    return {"name": "Count", "add_root_criteria": [_crit("counts", *map(_check, commands)), _crit("refuses", _check(second), n=2)]}


class Author(Planned):
    """A whole authoring by scripted answers: `starts`, {his sentence: the start copied} — one for all readings, or a list,
    one a reading, None where it leaves the field out; `added`, what the author answers when asked for a check."""
    def __init__(self, fold, starts=None, added=None, leaf=("atomic", "atomic")):
        super().__init__(list(leaf), [fold])
        self.starts, self.added = [starts or {}] if not isinstance(starts, list) else list(starts), added or {}

    def complete(self, prompt, context=""):
        out = super().complete(prompt, context)
        if not (at := numbered_words(prompt)):
            return out
        mine = self.starts[(sum(k == "obligations" for k, _ in self.calls) - 1) % len(self.starts)]
        return out if mine is None else json.dumps({**json.loads(out), "starts": [{"n": n, "start": s} for said, s in mine.items()
                                                         for n, t in at.items() if t == said]})

    def complete_structured(self, system, user, schema):
        props = schema["properties"]
        if "root_criteria" in props:
            self.calls.append(("asked", user))
            return self.added
        if schema is D.CUT_SCHEMA:          # …the checks a note's round typed anew take nothing his words ask
            return {"items": [{"n": str(i), "stated": False, "admits": ""} for i in (1, 2)]}
        if "contradictions" in props:
            self.calls.append(("agree", user))
        return super().complete_structured(system, user, schema)

    def of(self, stage):
        return [p for k, p in self.calls if k == stage]


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    """A state directory of the test's own, no plan gate."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GFSO_L2_GATE", "0")


@pytest.fixture
def planned(monkeypatch):
    """Writes the plan of `goal` by `fake`: (its file parsed, what is said of it to the person)."""
    def write(fake, goal=GOAL, lacks=(), **kw):
        monkeypatch.setattr(D, "default_llm", lambda *a, **k: fake)
        monkeypatch.setattr(planning, "llm_factory", lambda *a, **k: fake)
        monkeypatch.setattr(planning.runner, "review_decomposition", lambda *a, **k: _Review())
        monkeypatch.setattr(D, "lacks", lambda ex, programs: [p for p in programs if p in lacks])
        text = planning.author(goal, "m", **kw)
        return artifact.parse(text), TL._plan_written(text)
    return write


def _commands(plan, name="counts"):
    return [c["command"] for x in plan["spec"]["root_criteria"] if x["name"] == name for c in x["check"]]


def _starts(plan):
    return [x for s in plan["review"]["goal_reading"]["sentences"] for x in s.get("starts") or ()]


# ── read, and given before a check is written ─────────────────────────────────────────────────────────────────────

def test_the_first_draft_is_written_with_his_command_and_typed_it_costs_no_call(planned):
    fold = _fold(f"{HIS} d", second=f"{HIS} nofile")
    plain, typed = Author(fold), Author(fold, {SAYS: HIS})
    silent, _ = planned(plain)
    plan, out = planned(typed)
    asked = typed.of("fold")[0]
    assert "EVERY check that starts the result types this command, letter for letter" in asked and f"`{HIS}`" in asked
    assert "THE COMMAND THE RESULT IS STARTED BY" not in plain.of("fold")[0]
    assert _starts(plan) == [{"start": HIS}] and plan["spec"] == silent["spec"]
    assert [k for k, _ in typed.calls] == [k for k, _ in plain.calls] and not typed.of("asked")
    assert out[planning.HIS_COMMAND] == [
        f"`{HIS}` was read in the request as the command that starts the result; 2 of the plan's 2 checks have it in command or files."]


def test_the_full_paths_first_draft_is_given_it_too(planned):
    fake = Author(SPLIT_PATCH, {SAYS: HIS}, leaf=["separable"])
    planned(fake)
    assert "THE COMMAND THE RESULT IS STARTED BY" in fake.of("fold")[0] and "SEARCH FINDING" in fake.of("fold")[0]


@pytest.mark.parametrize("copies, kept", [
    ([HIS, HIS, HIS], [HIS]),
    (["`python exts.py`", "python exts.py", "«python  exts.py»"], [HIS]),       # …the marks and blanks around one copy
    ([HIS, HIS, ""], []), ([HIS, f"{HIS} DIR", HIS], []),                       # …one reading that did not say so
    ([HIS, {}, HIS], []), ([HIS, None, HIS], [HIS]), ([None] * 3, []),          # …one that said none, or was silent on it
    (["python3 exts.py"] * 3, []),                                             # …no copy of his text
], ids=["all", "marks", "one empty", "one longer", "one says none", "one leaves the field out", "all leave it out", "not a copy"])
def test_a_start_is_what_every_reading_copied_from_his_sentence(planned, copies, kept):
    plan, _ = planned(Author(_fold(f"{HIS} d"), [{SAYS: c} if isinstance(c, str) else c for c in copies]))
    assert [x["start"] for x in _starts(plan)] == kept


@pytest.mark.parametrize("n", ["1, 2", "1-2", "7", "first", None], ids=str)
def test_a_reading_that_names_no_one_sentence_for_a_command_did_not_answer(planned, n):
    class Ranged(Author):
        """…whose first reading gives the command so."""
        def complete(self, prompt, context=""):
            out = super().complete(prompt, context)
            if len(self.of("obligations")) == 1 and '"starts"' in out:
                out = json.dumps({**json.loads(out), "starts": [{"n": n, "start": "python exts.py"}]})
            return out
    plan, _ = planned(Ranged(_fold(f"{HIS} d"), {SAYS: HIS}))
    assert _starts(plan) == [{"start": HIS}]


@pytest.mark.parametrize("words", ["python  exts.py", "python\nexts.py", "python \t exts.py"], ids=["two blanks", "a line's end", "a tab"])
@pytest.mark.parametrize("copied", [HIS, None], ids=["collapsed", "as written"])
def test_a_command_is_one_whatever_blanks_stand_in_it(planned, words, copied):
    plan, _ = planned(Author(_fold(f"{HIS} d"), {f"Start it as {HIS} DIR.": copied or words}), f"Start it as {words} DIR.")
    assert _starts(plan) == [{"start": HIS}]


def test_a_sentence_no_reading_calls_a_demand_still_gives_its_command(planned):
    alone = f"Запускаю так: {HIS} КАТАЛОГ."
    plan, _ = planned(fake := Author(_fold(f"{HIS} d"), {alone: HIS}), f"Prints the count. {alone}")
    voted = [s for s in plan["review"]["goal_reading"]["sentences"] if s.get("starts")]
    assert [{v["reads"] for v in s["votes"]} for s in voted] == [{"background"}] and f"`{HIS}`" in fake.of("fold")[0]


@pytest.mark.parametrize("request_, readme", [
    ("Add a --json option to exts.py; README.md describes the tool.", "Run it: python3 exts.py DIR"),
    (f"Добавь в exts.py ключ --json, описание в README.md. Запускаю так: {HIS} КАТАЛОГ.", "Run it: python3 exts.py DIR"),
])
def test_a_documents_command_is_never_his(planned, request_, readme):
    goal = request_ + TL._under_the_goal([{"path": "README.md", "text": readme}])
    his = request_.split("README.md. ")[1] if HIS in request_ else None
    assert DOCUMENTS_NAMED in goal
    fake = Author(_fold(f"{HIS} d"), {readme: "python3 exts.py", **({his: HIS} if his else {})})
    plan, _ = planned(fake, goal)
    assert [x["start"] for x in _starts(plan)] == ([HIS] if his else [])
    assert "`python3 exts.py`" not in fake.of("fold")[0]


# ── told ──────────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("start, command, inputs, said", [
    ("node app.js", "node app.json", (), "0 of the plan's 1 checks have it in command or files."),       # …another file
    ("python exts.py", "python3 my_exts.py", (), "0 of the plan's 1 checks have it in command or files."),
    ("python exts.py", "bash {inputs}/c.sh", {"c.sh": "python\texts.py d"}, "1 of the plan's 1 checks has it in command or files."),
    ("python exts.py", "python3 {inputs}/c.py", {"c.py": "run(['python3', 'exts.py'])"}, "1 check names `exts.py`"),
    ("python .\\exts.py", "python3 exts.py", (), "1 check names `exts.py` without it"),
])
def test_a_check_has_it_or_names_its_file_by_whole_words_of_its_command_and_files(start, command, inputs, said):
    lines = H.told([{"id": "goal1.1", "starts": [{"start": start}]}],
                   {"root_criteria": [_crit("a", _check(command, inputs=inputs))], "subtasks": []})
    assert said in lines[0]


@pytest.mark.parametrize("start, draft, why", [
    ("node app.js", "nodejs app.js d", "the place asked when this plan was written had no `node`"),
    ("python .\\app.js", "python app.js d", "the command is written with a backslash"),
], ids=["the place lacks it", "a backslash"])
def test_a_start_the_plans_author_was_not_given_is_told_as_read_with_why_and_never_as_the_plans(planned, start, draft, why):
    says = f"`{start} DIR` prints the count."
    fake = Author(_fold(draft, second="./prog nofile"), {says: start})
    plan, out = planned(fake, f"{says} It exits 1 on a missing file.", lacks=["node"],
                        execution=type("Ex", (), {"files": object(), "shell": lambda self: None})())
    assert not fake.of("asked") and "THE COMMAND" not in fake.of("fold")[0]
    assert out[planning.HIS_COMMAND] == [
        f"`{start}` was read in the request as the command that starts the result; 0 of the plan's 2 checks have it in command "
        f"or files, 1 check names `app.js` without it. The plan's author was not given it: {why}."]


@pytest.mark.parametrize("start, asked", [
    ("extcount", []), ("./extcount", []), ("bin/extcount", []), ("LANG=C extcount", []),       # …the result itself: not built yet
    ("venv/bin/python exts.py", []), ("LANG=C venv/bin/python exts.py", []),                   # …a path is no name to look for
    ("LANG=C PYTHONUTF8=1 python exts.py", ["python"]), ("python exts.py", ["python"]),
])
def test_the_place_is_asked_only_of_a_launcher_named_before_a_file(planned, start, asked):
    seen, says = [], f"`{start} DIR` prints the count."
    fake = Author(_fold("./prog", second="./prog nofile"), {says: start})
    lacks = type("All", (), {"__contains__": lambda self, p: seen.append(p) or True})()
    plan, out = planned(fake, f"{says} It exits 1 on a missing file.", lacks=lacks,
                        execution=type("Ex", (), {"files": object(), "shell": lambda self: None})())
    assert seen == asked and [x["start"] for x in _starts(plan)] == [start]
    assert ("The plan's author was not given it" in out["say"]) is bool(asked) is not (f"`{start}`" in fake.of("fold")[0])
    assert len(fake.of("asked")) == (not asked and " " in start), "and of one word no other launcher is asked for"


@needs_bash
def test_the_place_says_which_programs_it_lacks_and_one_that_cannot_be_asked_says_none():
    assert O.lacks(LocalExecution(), ["bash", "python3.77"]) == ["python3.77"]
    assert O.lacks(type("Ex", (), {"shell": lambda self: None})(), ["python3.77"]) == []


REVIEW = {"by": "m", "gate_passed": True, "semantic_covered": True, "goal_reading": {"read": ["goal1"], "sentences": [
    {"id": "goal1.1", "starts": [{"start": HIS}]}]}}
LINE = (f"`{HIS}` was read in the request as the command that starts the result; 0 of the plan's 1 checks have it in command or "
        f"files, 1 check names `exts.py` without it.")
ANSWERED = [{"id": "note1", "note": "n", "by": "m", "answer": "what the round changed"}]


def _file(command=THEIRS, notes=(), review=REVIEW):
    crit = {k: v for k, v in _crit("counts", _check(command)).items() if k != "obligations"}
    return artifact.render(GOAL, {"name": "c", "root_criteria": [crit], "subtasks": [], "mappings": [], "deps": [],
                                  "accepted_risks": []}, review, list(notes))


@pytest.mark.parametrize("command, notes, refused, offered", [
    (THEIRS, (), False, True), ("python3 exts.py {inputs}/d", (), True, True), (THEIRS, ANSWERED, False, False),
    ("python3 exts.py {inputs}/d", ANSWERED, True, True),
], ids=["written", "refused by the go", "its note answered", "answered and refused"])
def test_every_answer_with_the_plan_and_the_page_say_it_and_offer_a_note_only_where_one_is_taken(command, notes, refused, offered):
    out, e = TL._plan_written(text := _file(command, notes)), make_engine()
    TL._kept.wrote(e.project_name, out["path"])
    assert bool(out.get("refused_by_the_go")) is refused and out[planning.HIS_COMMAND] == [LINE]
    assert LINE in out["say"] and ("A note can name the command" in out["say"]) is offered is (TL._answered(text) is None)
    assert TL.written_plan(e.project_name, e)[planning.HIS_COMMAND] == [LINE]


def test_a_plan_whose_reading_gave_no_command_says_nothing():
    out = TL._plan_written(_file(review={"by": "m"}))
    assert planning.HIS_COMMAND not in out and "Tell them:" not in out["say"]


def test_of_the_notes_only_the_last_ones_command_is_told_beside_the_requests():
    """…and a note that replaced the sentence of the request leaves its command told: what was read there stays so."""
    reads = [{**REVIEW["goal_reading"]["sentences"][0], "replaced_by": {"by": "note1.1", "as": "replaced"}},
             *({"id": f"note{k}.1", "starts": [{"start": f"python{k} exts.py"}]} for k in (1, 2, 3))]
    notes = [{"id": f"note{k}", "note": "n", "by": "m", "answer": "x"} for k in (1, 2, 3)]
    out = TL._plan_written(_file(notes=notes, review={**REVIEW, "goal_reading": {"sentences": reads}}))
    assert out[planning.HIS_COMMAND] == [LINE, "`python3 exts.py` was read in a note as the command that starts the result; "
                                               "1 of the plan's 1 checks has it in command or files."]


@pytest.mark.parametrize("note, copied", [
    ("проверяй через python3 exts.py, а не через python", "python3 exts.py"), ("через python3, а не через python", None),
    # …a note on something else, and the go's refusal sent back as one: the round changed the launcher all the same
    ("подкаталоги тоже считай", None), ("the go refuses: root / counts: a probe names {inputs} and pins no file", None),
], ids=["corrects it", "corrects it by its launcher alone", "of something else", "the go's refusal"])
def test_after_a_note_the_requests_command_is_told_with_the_count_as_it_then_stands(planned, monkeypatch, note, copied):
    plan, before = planned(Author(_fold(f"{HIS} d", second=f"{HIS} nofile"), {SAYS: HIS}), SAYS)
    fake = Author(None, {note: copied} if copied else {})
    monkeypatch.setattr(D, "default_llm", lambda *a, **k: fake)
    monkeypatch.setattr(planning, "llm_factory", lambda *a, **k: fake)
    typed = [{k: v for k, v in _crit(n, _check(c)).items() if k != "obligations"} for n, c in
             (("counts", THEIRS), ("refuses", "python3 exts.py nofile"))]
    monkeypatch.setattr(D, "audit_fold", lambda *a, **k: {"remove_root_criteria_names": ["counts", "refuses"], "add_root_criteria": typed})
    text = planning.refine(artifact.render(SAYS, plan["spec"], plan["review"]), note, "m")
    out, e = TL._plan_written(text), make_engine()
    TL._kept.wrote(e.project_name, out["path"])
    assert _commands(artifact.parse(text)) == [THEIRS] and "; 2 of the plan's 2 checks have it" in before["say"], "the case itself"
    told = [f"`{HIS}` was read in the request as the command that starts the result; 0 of the plan's 2 checks have it in command "
            f"or files, 2 checks name `exts.py` without it."] + ([
            f"`{copied}` was read in a note as the command that starts the result; 2 of the plan's 2 checks have it in command or "
            f"files."] if copied else [])
    assert out[planning.HIS_COMMAND] == TL.written_plan(e.project_name, e)[planning.HIS_COMMAND] == told
    assert all(x in out["say"] for x in told)


def test_a_request_planned_with_no_plan_file_says_it_at_the_go(monkeypatch):
    fake, e = Author(_fold(THEIRS), {SAYS: HIS}), make_engine()
    monkeypatch.setattr(D, "default_llm", lambda *a, **k: fake)
    e.record_llm_usage = lambda *a, **k: 0
    monkeypatch.setattr(TL, "_no_place_at_the_go", lambda *a, **k: None)
    monkeypatch.setattr(TL, "_work_place_documents", lambda *a, **k: "")
    monkeypatch.setattr(TL, "checks_over_the_base", lambda *a, **k: {})
    monkeypatch.setattr(D, "lacks", lambda ex, programs: [])
    try:
        out = TL.auto_decompose(e, request=GOAL, assignee="a")
    finally:
        e.stop()
    assert e.graph.get_task(TaskId("root")) is not None and len(out[planning.HIS_COMMAND]) == 1
    assert out[planning.HIS_COMMAND][0] in server._the_go_says(out) and "A note can" not in server._the_go_says(out)


# ── asked once, and only added to ─────────────────────────────────────────────────────────────────────────────────

def test_a_draft_with_it_in_no_check_is_asked_once_and_one_check_is_added(planned):
    clean, short = Author(_fold(f"{HIS} d")), Author(_fold(THEIRS, "python3 -W error exts.py d"), {SAYS: HIS},
                                                     {"root_criteria": [_crit("counts", _check(f"{HIS} d"))]})
    planned(clean)
    plan, out = planned(short)
    assert _commands(plan) == [THEIRS, "python3 -W error exts.py d", f"{HIS} d"], "every check that stood stands"
    assert len(short.of("asked")) == 1 and len(short.calls) == len(clean.calls) + 1
    line = (f"`{HIS}` was read in the request as the command that starts the result; 1 of the plan's 4 checks has it in "
            f"command or files, 3 checks name `exts.py` without it.")
    assert out[planning.HIS_COMMAND] == [line] and f"Tell them: {line} A note can name the command to check by." in out["say"]


@pytest.mark.parametrize("answer", [
    [_crit("counts", _check(f"{HIS} d", "2"))],                                 # …it expects something else
    [_crit("counts", _check(f"{HIS} d", exact=True))],
    [_crit("counts", _check(f"{HIS} {{inputs}}/d", inputs=INPUTS))],            # …it runs over files of its own
    [_crit("counts", _check(f"{THEIRS} # {HIS}"))],                             # …the start stands in a comment
    [_crit("counts", _check(f"cd sub && {HIS} d"))],                            # …it runs elsewhere
    [_crit("counts", _check(f"{HIS} <DIR>"))], [_crit("counts", _check(f"mkdir -p /tmp/d; {HIS} /tmp/d"))],
    [_crit("counts", _check("python3 exts.py other"))],                         # …the check that stood, edited
    [_crit("another", _check(f"{HIS} d"))], [_crit("refuses", _check(f"{HIS} d"), n=2)],    # …of no such criterion
    [_crit("counts")], [], "two", [None], [{"name": "counts", "check": "x"}],
], ids=["expect", "exact", "inputs", "comment", "elsewhere", "placeholder", "shared tmp", "edited", "no criterion",
        "other criterion", "emptied", "nothing", "no list", "null", "no checks"])
def test_nothing_else_of_the_answer_is_taken_and_he_is_told(planned, answer):
    fake = Author(_fold(THEIRS), {SAYS: HIS}, {"root_criteria": answer, "name": "Other"})
    plan, out = planned(fake)
    asked = [(c["name"], [x["command"] for x in c["check"]]) for c in plan["spec"]["root_criteria"]]
    assert asked == [("counts", [THEIRS]), ("refuses", ["./exts.py nofile"])] and plan["spec"]["name"] == "Count"
    assert len(fake.of("asked")) == 1
    assert out[planning.HIS_COMMAND] == [f"`{HIS}` was read in the request as the command that starts the result; 0 of the plan's "
                                         f"2 checks have it in command or files, 2 checks name `exts.py` without it."]


@pytest.mark.parametrize("old, new, taken", [
    ("python3 exts.py d", "python exts.py d", True), ("[ \"$(python3 exts.py d)\" = 1 ]", "[ \"$(python exts.py d)\" = 1 ]", True),
    ("timeout 5 python3 exts.py d > o; python3 exts.py e", "timeout 5 python exts.py d > o; python exts.py e", True),
    ("python3 -S exts.py d", "python exts.py d", False), ("python3 -I exts.py d", "python3 -I python exts.py d", False),
    ("cd sub; python3 ../exts.py d", "cd sub; python exts.py d", False), ("export A=1\npython3 exts.py d", "python exts.py d", False),
    ("python exts.py d", "python exts.py d", False),
])
def test_a_check_is_the_same_but_for_the_launcher(old, new, taken):
    assert H.only_the_start_is_new(_check(new), _check(old), HIS) is taken
    assert not H.only_the_start_is_new(_check(new, inputs=INPUTS), _check(old), HIS), "over other files it is another check"


def test_a_check_is_not_added_to_a_criterion_the_admission_refuses_with_it(planned):
    bad = _check("python3 exts.py {inputs}/d")          # …the draft's own check pins no file there
    fake = Author({"name": "C", "add_root_criteria": [_crit("counts", bad), _crit("refuses", _check("./exts.py nofile"), n=2)]},
                  {SAYS: HIS}, {"root_criteria": [_crit("counts", {**bad, "command": HIS + " {inputs}/d"})]})
    # …the same answer to the two repairs: that no version of the criterion was admitted is said, no check of his added
    with pytest.MonkeyPatch.context() as m:
        m.setattr(D, "_taken_back", lambda history, spec, *a, was=D._taken_back: seen.append(spec) or was(history, spec, *a))
        m.setattr(D, "_patched", lambda spec, *a: spec)
        seen = []
        planned(fake)
    assert [len(c["check"]) for c in seen[0]["root_criteria"]] == [1, 1]


def test_the_draft_before_the_ask_is_the_first_version_a_repair_can_go_back_to(planned, monkeypatch):
    seen = []
    monkeypatch.setattr(D, "_taken_back", lambda history, spec, *a, was=D._taken_back: seen.append(history) or was(history, spec, *a))
    planned(Author(_fold(THEIRS), {SAYS: HIS}, {"root_criteria": [_crit("counts", _check(f"{HIS} d"))]}))
    assert [[len(c["check"]) for c in h["root_criteria"]] for h in seen[0][:2]] == [[1, 1], [2, 1]]


def test_he_is_asked_for_once_in_the_whole_authoring():
    agree = D._Agreement(None, make_engine(), "root", GOAL, False, False)
    agree.starts, fake = [{"start": HIS}], Author(_fold(THEIRS))
    spec = {"name": "c", "root_criteria": [_crit("counts", _check(THEIRS))], "subtasks": []}
    for _ in range(3):      # …each build of the authoring comes through here: a round, a part's pins, the first draft
        D._repaired_before_build(spec, GOAL, fake, "", None, False, agree)
    assert len(fake.of("asked")) == 1


def test_a_plan_handed_in_and_a_note_on_one_ask_nothing(planned, monkeypatch):
    plan, _ = planned(Author(_fold(THEIRS), {SAYS: HIS}))
    text = artifact.render(GOAL, plan["spec"], plan["review"])
    note = "check it with python3 exts.py too"
    fake = Author(None, {note: "python3 exts.py"})
    monkeypatch.setattr(D, "default_llm", lambda *a, **k: fake)
    monkeypatch.setattr(planning, "llm_factory", lambda *a, **k: fake)
    monkeypatch.setattr(D, "audit_fold", lambda *a, **k: fake.calls.append(("fold", a[3])) or {})
    after = artifact.parse(planning.refine(text, note, "m"))
    assert after["spec"]["root_criteria"] == plan["spec"]["root_criteria"] and not fake.of("asked")
    assert "THE COMMAND THE RESULT IS STARTED BY" not in fake.of("fold")[0]


@pytest.mark.parametrize("draft, added, checks", [
    (["python exts.py d"], [THEIRS], ["python exts.py d", THEIRS]),     # …asked for, and added
    ([THEIRS], [], [THEIRS]),                                           # …typed at once by every check that starts it
], ids=["added", "in every check"])
def test_a_misread_start_the_author_obeyed_is_told_and_nothing_is_weakened(planned, draft, added, checks):
    """He refuses `python3 exts.py`, every reading copies it, and the author obeys: only the sentence shows it."""
    said = "Never start it as `python3 exts.py`."
    plan, out = planned(Author(_fold(*draft, second="./prog"), {said: "python3 exts.py"},
                               {"root_criteria": [_crit("counts", *map(_check, added))]}), f"Prints the count. {said}")
    assert _commands(plan) == checks
    assert (f"Tell them: `python3 exts.py` was read in the request as the command that starts the result; 1 of the plan's "
            f"{len(checks) + 1} checks has it") in out["say"]
