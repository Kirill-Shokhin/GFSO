"""The command the person's words start the result by reaches the plan's checks: the one reading of his words copies its
start, the plan's author has it before a check is written, and what the plan did with it is told with a count. His words have one reader; the code compares letters, and nothing it does
takes a check, an option or a version away. The whole authoring runs here, by scripted answers.

CONTROLS (each run): a start taken from a document → the document test; one a single reading named taken → the readings
test; a copy not looked up in his sentence → the not-a-copy case; `_copied` keeping the marks → the marks case;
`starts` asked of a sentence that obliges only → the background test; the block left out of the fold → the first-draft tests;
the place's lack not read → the lacking test; `names` true of any part of a word → the whole-words cases; the note always offered → the answered-note test."""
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
    one a reading; `added`, what the author answers when asked for a check."""
    def __init__(self, fold, starts=None, added=None, leaf=("atomic", "atomic")):
        super().__init__(list(leaf), [fold])
        self.starts, self.added = [starts or {}] if not isinstance(starts, list) else list(starts), added or {}

    def complete(self, prompt, context=""):
        out = super().complete(prompt, context)
        if not (at := numbered_words(prompt)):
            return out
        mine = self.starts[(sum(k == "obligations" for k, _ in self.calls) - 1) % len(self.starts)]
        return json.dumps({**json.loads(out), "starts": [{"n": n, "start": s} for said, s in mine.items()
                                                         for n, t in at.items() if t == said]})

    def complete_structured(self, system, user, schema):
        props = schema["properties"]
        if "root_criteria" in props:
            self.calls.append(("asked", user))
            return self.added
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
    assert planning.HIS_COMMAND not in out and "Tell them:" not in out["say"]


def test_the_full_paths_first_draft_is_given_it_too(planned):
    fake = Author(SPLIT_PATCH, {SAYS: HIS}, leaf=["separable"])
    planned(fake)
    assert "THE COMMAND THE RESULT IS STARTED BY" in fake.of("fold")[0] and "SEARCH FINDING" in fake.of("fold")[0]


@pytest.mark.parametrize("copies, kept", [
    ([HIS, HIS, HIS], [HIS]),
    (["`python exts.py`", "python exts.py", "«python  exts.py»"], [HIS]),       # …the marks and blanks around one copy
    ([HIS, HIS, ""], []), ([HIS, f"{HIS} DIR", HIS], []),                       # …one reading that did not say so
    (["python3 exts.py"] * 3, []),                                             # …no copy of his text
], ids=["all", "marks", "one silent", "one longer", "not a copy"])
def test_a_start_is_what_every_reading_copied_from_his_sentence(planned, copies, kept):
    plan, _ = planned(Author(_fold(f"{HIS} d"), [{SAYS: c} for c in copies]))
    assert [x["start"] for x in _starts(plan)] == kept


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
    ("node app.js", "node app.json", (), None),                                  # …another file: nothing is said of either
    ("python exts.py", "python3 my_exts.py", (), None),
    ("python exts.py", "bash {inputs}/c.sh", {"c.sh": "python\texts.py d"}, None),
    ("python exts.py", "python3 {inputs}/c.py", {"c.py": "run(['python3', 'exts.py'])"}, "1 check names `exts.py`"),
    ("python .\\exts.py", "python3 exts.py", (), "1 check names `exts.py` without it"),
])
def test_a_check_has_it_or_names_its_file_by_whole_words_of_its_command_and_files(start, command, inputs, said):
    lines = H.told([{"id": "goal1.1", "starts": [{"start": start}]}],
                   {"root_criteria": [_crit("a", _check(command, inputs=inputs))], "subtasks": []})
    assert (said in lines[0] if said else lines == [])


def test_a_start_the_place_lacks_the_program_of_is_given_to_no_one_and_told(planned, monkeypatch):
    says = "`node app.js DIR` prints the count."
    fake = Author(_fold("nodejs app.js d", second="./prog nofile"), {says: "node app.js"})
    plan, out = planned(fake, f"{says} It exits 1 on a missing file.", lacks=["node"],
                        execution=type("Ex", (), {"files": object(), "shell": lambda self: None})())
    assert not fake.of("asked") and "THE COMMAND" not in fake.of("fold")[0]
    assert out[planning.HIS_COMMAND] == [
        "The plan takes `node app.js` from the request as the command that starts the result; 0 of its 2 checks have it in "
        "command or files, 1 check names `app.js` without it. The place asked when this plan was written had no `node`."]


@needs_bash
def test_the_place_says_which_programs_it_lacks_and_one_that_cannot_be_asked_says_none():
    assert O.lacks(LocalExecution(), ["bash", "python3.77"]) == ["python3.77"]
    assert O.lacks(type("Ex", (), {"shell": lambda self: None})(), ["python3.77"]) == []


REVIEW = {"by": "m", "gate_passed": True, "semantic_covered": True, "goal_reading": {"read": ["goal1"], "sentences": [
    {"id": "goal1.1", "starts": [{"start": HIS}]}]}}
LINE = (f"The plan takes `{HIS}` from the request as the command that starts the result; 0 of its 1 checks have it in command "
        f"or files, 1 check names `exts.py` without it.")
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
    for review in ({"by": "m"}, {**REVIEW, "goal_reading": {"sentences": [{**REVIEW["goal_reading"]["sentences"][0],
                                                                         "replaced_by": {"by": "note1.1", "as": "replaced"}}]}}):
        out = TL._plan_written(_file(review=review))
        assert planning.HIS_COMMAND not in out and "Tell them:" not in out["say"]


def test_a_notes_command_is_told_as_a_notes():
    review = {**REVIEW, "goal_reading": {"sentences": [{"id": "note1.1", "starts": [{"start": HIS}]}]}}
    assert "from a note as" in TL._plan_written(_file(review=review))[planning.HIS_COMMAND][0]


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
    assert out[planning.HIS_COMMAND][0] in server._the_go_says(out) and "note" not in server._the_go_says(out)
