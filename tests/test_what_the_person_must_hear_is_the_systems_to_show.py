"""What the person must hear before the work runs reached them only in the client's words: the plan (what it splits into,
what its repair took back, what stays open), where the work runs, what of their repository the agents lack, the goal the
work is held to. The system now shows the plan on the project's page when it is written, records the go's facts where
the page reads them, and keeps the switches that are the person's (the mode, `in_chat`) to the person's own page."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from gfso import config, serverctl, signin, tools_llm as TL
from gfso.adapters.execution import LocalExecution
from gfso.api.server import create_app
from gfso.core.protocol import procedure
from gfso.decompose import BEFORE_THE_GO, NO_BASH, PinsOnTheBase, artifact as A, planning
from gfso.mcp.server import _with_ui_link
from gfso.mcp.text import answer_text
from gfso.runtime import ProjectRegistry
from tests.support import criterion, make_engine, written
from tests.test_a_check_holding_on_the_base_is_shown_it_can_fail import _over, needs_bash
from tests.test_a_plan_s_answer_holds_its_text import home  # noqa: F401 — the fixture
from tests.test_a_plan_the_go_refuses_says_so import _by_build
from tests.test_a_solo_chat_writes_its_own_plan_and_the_person_gives_the_go import no_model  # noqa: F401 — the fixture
from tests.test_his_demand_is_not_cut_from_a_part import NOT, Model
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan, go  # noqa: F401 — `go` is a fixture
from tests.engines import _engine
from gfso.roster import publish_the_workforce

KEYS = {"path", "written_at", "given_at", "goal", "executor", "parts", "root_criteria", "deps", "open", "taken_back", "goal_cuts", "goal_kept",
        "refused_by_the_go", "undecided", "undecided_told", "undecided_named", "unread_told", "cannot_run", "beyond", "not_run", "at_contact",
        "his_command", "notes", "documents"}


def _client(monkeypatch, tmp_path):
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    monkeypatch.setenv("GFSO_STORAGE", "memory")
    reg = ProjectRegistry()
    return reg.engine(), TestClient(create_app(reg.engine(), registry=reg))


def test_a_written_plan_is_told_on_the_feed_and_read_by_the_page(home, monkeypatch, tmp_path):
    """CONTROL: drop `_kept.wrote` in `_shown` and the read answers {}; drop the frame's branch and no `plan_written`."""
    e, client = _client(monkeypatch, tmp_path)
    assert client.get("/api/plan").json() == {}
    with client.websocket_connect("/ws/events") as ws:
        out = written(TL.plan, e, GOAL)
        e.emit_info("end", "of this test's frames")      # …read up to it: a frame never sent would block the read
        frames = []
        while (frames := frames + [ws.receive_json()])[-1].get("source") != "end":
            pass
    assert [f["msg"] for f in frames if f["type"] == "plan_written"] == [f"the plan is written: {out['path']}"]
    got = client.get("/api/plan").json()
    assert set(got) == KEYS and got["path"] == out["path"] and got["goal"] == GOAL and got["documents"] == []
    assert [p["id"] for p in got["parts"]] == [s["id"] for s in _plan()["subtasks"]]
    assert all(set(p) == {"id", "name", "description", "criteria", "split_after"} for p in got["parts"])
    assert [c["name"] for c in got["root_criteria"]] == [c["name"] for c in _plan()["root_criteria"]] and got["refused_by_the_go"] == []
    assert got["deps"] == [[d["from"], d["to"]] for d in _plan()["deps"]]
    with open(out["path"], "w", encoding="utf-8") as f:
        f.write("not a plan file [")
    assert client.get("/api/plan").json() == {}, "a kept file that no longer reads is no plan"   # CONTROL: drop the try
    TL._kept.forget_project(e.project_name)
    assert client.get("/api/plan").json() == {}, "a deleted project shows no plan"


def test_the_page_is_told_what_the_review_left_undecided_in_the_doors_words(home, monkeypatch):
    """Two left undecided, one with no usable answer: the page has the door's sentence whole, not a bare count.
    CONTROL: give the page `len(...)` alone and the tail «with no usable answer» is gone."""
    e = _engine()
    written(TL.plan, e, GOAL)
    left = [{"obligation": "a", "admits": "b"}, {"obligation": "c", "admits": "d", "rechecked": False}]
    parse = TL._artifact.parse
    monkeypatch.setattr(TL._artifact, "parse", lambda text: (lambda p: {**p, "review": {**p["review"], "undecided_obligations": left}})(parse(text)))
    got = TL.written_plan(e.project_name, e)
    assert got["undecided"] == 2 and got["undecided_told"] == TL.undecided_count({"undecided_obligations": left})
    assert got["undecided_told"].endswith("1 of them with no usable answer this round")


TOLD = ("undecided_named", "cannot_run", "beyond", "not_run")
#: a text bash refuses, and two a run ends before bash reaches: the go takes them
BAD = "touch y.(none)"
ENDS_BEFORE = f"test -e nothing || exit 1\n{BAD}"


def _counts(command: str, *more: dict, name="counts") -> dict:
    """A plan of one criterion checked by `command`, and those of `more`."""
    return {"name": "p", "root_criteria": [{"name": name, "description": "prints the count", "asked": GOAL.strip(), "check": [
        {"behaviour": "b", "command": command, "expect": "2", "exact": True}]}, *more], "subtasks": [], "mappings": [],
            "deps": [], "accepted_risks": []}


UTF8 = {"name": "utf8", "description": "reads UTF-8", "check": [
    {"behaviour": "b", "command": "./wc2 u", "expect": "2", "exact": True}]}


@pytest.fixture
def handed(no_model, monkeypatch, tmp_path):
    """`handed(spec, edited, notes)`: a plan of `spec`, its review as its writing makes it, kept — then its file `edited`
    by hand — as (the text the client receives, the page's read, what the go on the file did: None, or its refusal)."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path / "d"))
    e = _over(monkeypatch, tmp_path / "w")

    def run(spec, edited=None, notes=(), **review):
        review = {"by": "m", planning.PINS: PinsOnTheBase(LocalExecution()).review(spec),
                  planning.BEYOND: planning.beyond_said(spec, GOAL), **review}
        out = TL._shown(e, TL._plan_written(A.render(GOAL, spec, review, notes=list(notes))))
        if edited:
            text = Path(out["path"]).read_text(encoding="utf-8")
            Path(out["path"]).write_text(edited(text) if callable(edited) else A.render(GOAL, edited, review), encoding="utf-8")
        page = TL.written_plan(e.project_name, e)
        try:
            assert TL.auto_decompose(e, plan=Path(out["path"]).read_text(encoding="utf-8"))["root_id"] == "root"
        except ValueError as no:
            return answer_text("plan", out), page, str(no)
        return answer_text("plan", out), page, None
    return run


@pytest.fixture
def no_bash_on_the_server(monkeypatch):
    """The admission reads no check's text: the plan's own flags are all that is said of it before the go."""
    monkeypatch.setattr(procedure, "bash_refuses", lambda command: None)


def test_the_page_names_each_obligation_left_undecided(handed):
    """CONTROL: feed the page's `undecided_named` from `undecided_line` and it is red."""
    client, page, _ = handed(_counts("./wc2 x"), undecided_obligations=[
        {"obligation": "it sorts", "admits": "an unsorted print"}, {"obligation": "it exits 2", "admits": "", "rechecked": False}])
    assert page["undecided_named"] == [
        "the review found no check that decides «it sorts»; in the review's words: «an unsorted print»",
        "the review has no usable answer for «it exits 2» this round"]
    assert page["undecided_told"] in client and page["undecided_named"][0] not in client.split("text:\n")[0]


@needs_bash
@pytest.mark.parametrize("notes", [(), [{"note": "n", "answer": "what changed"}]], ids=["written", "its note answered"])
@pytest.mark.parametrize("command, refused", [(BAD, True), (ENDS_BEFORE, False)], ids=["met", "ended before"])
def test_a_check_whose_text_bash_refuses_is_said_as_that_and_no_refusal_foretold(handed, no_bash_on_the_server, command, refused, notes):
    """The go refuses the one its run meets and takes the one that ends before it: what is said is true of both.
    CONTROL: say «the go refuses them» in `_text_refused`, or «cannot run on any work» in the line, and it is red."""
    client, page, went = handed(_counts(command), notes=notes)
    said, line = page["cannot_run"]
    assert bool(went) is refused and page["refused_by_the_go"] == [], went
    assert said == "bash refuses the text of 1 pinned check(s)" and said in client.split("text:\n")[0]
    assert line.startswith(f"root / criterion counts: its check `{command}` is text bash refuses: bash: ")
    for x in (said, line, client.split("text:\n")[0]):
        assert "the go refuses" not in x and "cannot run on any work" not in x and "no work can" not in x, x
    assert line in client and "cannot run on any work" not in client, "nor does the file, which the client reads whole"


@needs_bash
def test_a_text_the_go_itself_refuses_is_said_by_its_own_function_alone(handed):
    """CONTROL: leave the admission's defects out of `PinsOnTheBase._pins` and the check is said twice."""
    _, page, went = handed(_counts(BAD))
    assert page["cannot_run"] == [] and page["refused_by_the_go"] and all(x in went for x in page["refused_by_the_go"])


@needs_bash
def test_a_long_check_repaired_at_its_end_is_not_said_refused(handed, no_bash_on_the_server):
    """CONTROL: key `REFUSED_TEXTS` by the command cut at 300, where it is written, read or both, and it is red."""
    long = "echo " + "a" * 310 + "; "
    assert len(handed(_counts(long + BAD))[1]["cannot_run"]) == 2, "unrepaired it is said"
    for edited in (_counts(long + "./wc2 nope"), lambda text: text.replace(BAD, "./wc2 nope")):    # …its review's lines too
        _, page, went = handed(_counts(long + BAD), edited)
        assert page["cannot_run"] == [] and went is None, went


@needs_bash
def test_a_bad_check_under_a_renamed_criterion_is_still_said_under_its_new_name(handed, no_bash_on_the_server):
    """CONTROL: give the page the lines its writing stored (`pins["cannot_run"]`) and it is red."""
    _, page, went = handed(_counts(BAD), _counts(BAD, name="lines"))
    assert went and page["cannot_run"][1].startswith(f"root / criterion lines: its check `{BAD}`")


@needs_bash
def test_with_no_directory_registered_nothing_is_said_to_run_at_the_go(handed, no_bash_on_the_server, monkeypatch):
    """CONTROL: say «they run once over the base at the go» in `BEFORE_THE_GO`, or a refusal in `_text_refused`: red."""
    monkeypatch.setattr(TL, "_work_places", lambda *a: [])
    monkeypatch.setattr(TL, "validator_workdir", lambda *a, **k: None)
    client, page, went = handed(_counts(BAD))
    assert went is None and page["not_run"] == [f"pins not run before the go: {BEFORE_THE_GO}"]
    assert page["not_run"][0] in client and page["cannot_run"][0] in client
    assert not any("at the go" in x or "the go refuses" in x for x in [client, *page["not_run"], *page["cannot_run"]])
    assert "at the go" not in PinsOnTheBase(None).not_run


#: how the files written before said it, with bash and without
FORETOLD = "a plan's checks are text its issuer has not read yet: bash read each one, running nothing of it — they run once over the base at the go"


@pytest.mark.parametrize("record, why", [({"parsed": 1, "cannot_run": []}, BEFORE_THE_GO), ({}, NO_BASH)], ids=["read", "no bash"])
def test_a_file_written_with_the_run_foretold_is_said_in_todays_words(handed, monkeypatch, record, why):
    """CONTROL: give the page and the door the stored `not_run` and it is red."""
    monkeypatch.setattr(TL, "_work_places", lambda *a: [])
    monkeypatch.setattr(TL, "validator_workdir", lambda *a, **k: None)
    client, page, went = handed(_counts("./wc2 x"), **{planning.PINS: {**record, "not_run": [
        f"pins not run before the go: {FORETOLD}", "`./wc2 x`: not run: bash could not read it"]}})
    assert went is None and page["not_run"] == [f"pins not run before the go: {why}", "`./wc2 x`: not run: bash could not read it"]
    assert page["not_run"][0] in client and "run once over the base at the go" not in client.split("text:\n")[0]


def test_a_check_edited_since_is_not_said_read(handed, no_bash_on_the_server):
    """Sound as it was written, spoiled by hand where no bash reads it again: the go refuses, and the line says when the
    reading was. CONTROL: drop «as the plan was written» and it is red."""
    _, page, went = handed(_counts("./wc2 x"), _counts(BAD))
    assert went and page["cannot_run"] == [] and "bash read each one as the plan was written" in page["not_run"][0]


def test_a_plan_answer_with_no_text_of_the_file_still_says_what_it_has(handed, monkeypatch, tmp_path):
    """A plan handed in, and one past what an answer holds. CONTROL: read `out["text"]` in `text.plan` and both raise."""
    unmapped = {**_counts("./wc2 x"), "subtasks": [{"id": "part", "name": "part", "description": "d", "criteria": [UTF8]}]}
    out = TL.handed_in(_engine(), A.render(GOAL, unmapped, {}))
    client = answer_text("plan", out)
    assert out["refused_by_the_go"] and f"refused by the go: {out['refused_by_the_go'][0]}" in client and out["say"] in client
    monkeypatch.setattr(TL, "PLAN_TEXT_MAX", 10)
    client, page, _ = handed(_counts("./wc2 x", UTF8))
    assert "beyond: root / utf8: reads UTF-8" in client and page["beyond"][0] in client and "read `text` whole" in client
    assert "text:\n" not in client


@pytest.mark.parametrize("texts", ["x", 5, ["x"]], ids=str)
def test_a_spoiled_record_of_the_refused_texts_reads_as_none(handed, texts):
    """CONTROL: hand `still_refused` the record unread and the page raises."""
    assert handed(_counts("./wc2 x"), **{planning.PINS: {"parsed": 1, "refused_texts": texts}})[1]["cannot_run"] == []


@pytest.mark.parametrize("edited", [_counts("./wc2 x"), _counts("./wc2 x", {**UTF8, "asked": GOAL.strip()}),
                                    _counts("./wc2 x", {**UTF8, "description": "reworded"})], ids=["struck", "asked", "reworded"])
def test_the_criteria_nobody_asked_for_reach_the_client_and_the_page_while_the_file_has_them(handed, edited):
    """CONTROL: read `out["beyond"]` in `text.plan` and the client's text has no line; drop `still_beyond` and the edited
    file's page keeps it."""
    client, page, _ = handed(spec := _counts("./wc2 x", UTF8))
    said, line = page["beyond"]
    assert line == "root / utf8: reads UTF-8" and "the system's own requirements" in said
    assert said in client and f"beyond: {line}" in client.split("text:\n")[0]
    assert handed(spec, edited)[1]["beyond"] == []


def test_a_plan_with_nothing_of_these_to_say_gives_the_page_empty_lists(handed):
    client, page, _ = handed(_counts("./wc2 x"), **{planning.PINS: {}})
    assert {k: page[k] for k in TOLD} == dict.fromkeys(TOLD, []) and "beyond:" not in client


@pytest.fixture
def opened(monkeypatch):
    """The pages opened, none really: windows allowed, the server on loopback, nothing opened yet in this process."""
    got = []
    monkeypatch.setattr(serverctl, "open_outside", got.append)
    monkeypatch.setattr(serverctl, "_OPENED", set())
    monkeypatch.setenv("GFSO_OPEN_PAGE", "1")
    monkeypatch.setenv("GFSO_SERVING", "1")
    monkeypatch.delenv("GFSO_NO_WINDOWS", raising=False)
    return got


def test_the_page_opens_once_when_the_plan_is_written(home, opened):
    """The plan the system writes is the person's to read, so its write opens the page, as the go on a goal the system
    accepts does — once: the page re-reads itself, and a plan, its note and the go opened three tabs. A chat's own plan
    is the person's in that chat. CONTROL: drop `open_the_page` in `_shown` and nothing opens; drop the `_OPENED` check
    and the second write opens a second tab."""
    e = make_engine()
    written(TL.plan, e, GOAL)
    written(TL.plan, e, GOAL + "Again.\n")         # …another request: the same one answers its kept writing
    assert opened == [serverctl.ui_link(e.project_name)]
    e.graph.issuer_of = lambda t: "system"                  # …the go on a goal the system accepts: no second tab
    out = _with_ui_link("auto_decompose", {"root_id": "root", "goal_as_given": GOAL}, e.project_name, e)
    assert "page_opened" not in out and "open in their browser" not in out["say"] and out["ui"] in out["say"]


def test_with_no_windows_the_page_is_not_said_open(opened, monkeypatch):
    """`GFSO_NO_WINDOWS` opened nothing, and the go said "it is open in their browser now". CONTROL: drop
    `windows_allowed()` in `open_the_page` and it is said open."""
    monkeypatch.setenv("GFSO_NO_WINDOWS", "1")
    assert serverctl.open_the_page("p") is False
    out = _with_ui_link("auto_decompose", {"root_id": "root", "goal_as_given": GOAL}, "p", _engine())
    assert "page_opened" not in out and "open in their browser" not in out["say"] and opened == []


def _noted(answer: str, spec=None) -> str:
    return A.render(GOAL, spec or _plan(), {"by": "m", "gate_passed": True}, notes=[{"note": "n", "answer": answer}])


def test_a_second_round_over_an_answered_note_is_refused_unless_the_go_refuses_the_file(home, monkeypatch):
    """Three rounds of notes on a plan with nothing undecided: 8:28 of a 17-minute run, and worse (2026-11-09).
    CONTROL: return None first in `_answered` and the first assertion is red."""
    reader = Model({p["description"]: NOT for p in _by_build()["subtasks"]})     # …the refused split's parts leave: what they said is read
    monkeypatch.setattr(planning._decompose, "default_llm", lambda *a, **k: reader)
    e = make_engine()
    no = TL.TOOLS["refine_plan"](e, _noted("what changed"), "another point")
    assert no.get("refused") and "answered note" in no["error"] and "plan(request=" in no["error"], no
    assert "path" in written(TL.refine_plan, e, _noted("x\nNOT ANSWERED — still open: y"), "sharper"), "not spent"
    assert "path" in written(TL.refine_plan, e, _noted("what changed", _by_build()), "the go's points"), "go refuses"


def test_once_there_is_work_a_setting_is_signed_by_the_persons_login_not_by_his_words():
    """Who signs is the login: a setting is the person's, his agent logged in as him sets it with no words of his, and a
    console of another name is refused whatever words it carries (the author, 2026-12-04: «принимать по цитате — такого
    шага в каноне нет»). CONTROL: return None first in `_not_the_persons` and the console's switch goes through."""
    def setting(caller, **said):
        e = _engine()
        TL.TOOLS["create_task"](e, "root", {"description": "goal", "criteria": [criterion("a", "A")]}, assignee="user")
        token = config.CALLER.set(caller)
        try:
            return TL.TOOLS["set_mode"](e, deadline_s=3600, **said)
        finally:
            config.CALLER.reset(token)
    out = setting(config.Principal("engineering", ("engineering",), "tok-eng", "token"), user_said="the person wants it")
    assert out.get("refused") and "settings are the person's" in out["error"] and "'engineering'" in out["error"], out
    out = setting(config.STANDING)
    assert not out.get("refused"), out


def test_the_go_records_where_it_runs_what_is_left_out_and_the_goal_as_given(go):
    """Said only if the client read `list_agents` and named `not_imported`: the go's answer and the graph read now carry
    both, and the goal verbatim, by the same reading; the go's `say` leads with the host. CONTROL: publish no `on_host`
    in `publish_the_workforce` and every assertion on it is red."""
    e = _engine()
    publish_the_workforce(e, {f"exec-{n}": {"kind": "llm-executor", "project": "p"} for n in (1, 2)})
    out = TL.auto_decompose(e, plan=A.render(GOAL, _plan(), {"by": "m", "gate_passed": True}))
    said = {"runs_on_host": True, "not_imported": [], "goal_as_given": GOAL}
    assert {k: out[k] for k in said} == said
    assert {k: TL.TOOLS["get_graph"](e)["heard"][k] for k in said} == said
    assert _with_ui_link("auto_decompose", out, "p", e)["say"].startswith("First: this project's work runs on this machine")


def test_where_the_work_runs_is_on_the_graph_before_the_go():
    """The page says the work runs on this machine as soon as the roster says so, not only from the go's record.
    CONTROL: publish no `on_host` in `publish_the_workforce` and the first assertion is red."""
    e = _engine()
    for execution, on_host in ((None, True), ("default", False)):
        publish_the_workforce(e, {"exec-1": {"kind": "llm-executor", "project": "p",
                                                              **({"execution": execution} if execution else {})}})
        assert TL._tools.graph_read(e)["heard"]["runs_on_host"] is on_host


def test_where_the_work_runs_is_said_with_no_mode_too():
    """A project with no mode, its executors on this machine: the graph's `heard` says so (ui critic, 2026-11-17).
    CONTROL: drop `heard` from `graph_read` and it is red."""
    e = _engine(None)
    publish_the_workforce(e, {"exec-1": {"kind": "llm-executor", "project": "p"}})
    assert TL._tools.graph_read(e)["mode"] is None and TL._tools.graph_read(e)["heard"]["runs_on_host"] is True


@pytest.mark.parametrize("mode", [None, "solo", "semi", "auto"])
def test_every_fresh_go_says_where_it_runs_and_what_its_copy_lacks(mode):
    """Outside AUTO the go said nothing, and the struck instruction was the only carrier of both lines (critic).
    CONTROL: drop the `elif` branch in `_link_and_say` and every mode but AUTO is red."""
    out = _with_ui_link("auto_decompose", {"root_id": "root", "runs_on_host": True, "not_imported": ["a.txt"],
                                           "goal_as_given": GOAL}, "p", _engine(mode))
    assert out["say"].startswith(TL.ON_HOST) and "a.txt" in out["say"] and "goal_as_given" in out["say"]


def test_the_plan_says_where_its_work_will_run(home):
    """CONTROL: drop the `runs_on_host` line in `_shown` and the first assertion is red."""
    e = _engine()
    publish_the_workforce(e, {"exec-1": {"kind": "llm-executor", "project": "p"}})
    assert written(TL.plan, e, GOAL)["say"].startswith(TL.ON_HOST)
    publish_the_workforce(e, {"exec-1": {"kind": "llm-executor", "project": "p", "execution": "d"}})
    assert not written(TL.plan, e, GOAL + "In a container.\n")["say"].startswith(TL.ON_HOST)


def test_the_page_reads_the_goals_documents_as_composed_not_split_off_its_text(home, monkeypatch, tmp_path):
    """A document's own `## ` heading reads as a boundary in the goal's text: the page gets the list the goal was
    composed from, refined plans of that goal included. CONTROL: drop `_kept.keep_documents` in `plan` and it is []."""
    doc = {"path": "spec.md", "text": "The spec.\n\n## Its own heading\n\nMore of it.\n"}
    monkeypatch.setattr(TL, "_documents_named", lambda engine, request: [doc])
    e, client = _client(monkeypatch, tmp_path)
    out = written(TL.plan, e, GOAL)
    got = client.get("/api/plan").json()
    assert got["documents"] == [doc] and got["goal"].startswith(GOAL) and "## Its own heading" in got["goal"]
    written(TL.refine_plan, e, out["path"], "a note")
    assert client.get("/api/plan").json()["documents"] == [doc], "a refined plan of the goal carries them too"
