"""Under `solo` with `perform="in_chat"` the person's own agent holds the work, so the plan's criteria are its own,
written with the person (§4.5, §11.5): `plan(request)` calls no model and hands the file to fill, and the go on it calls
none either. The go under `solo` and `semi` is the person's, signed by his login — his page or his agent logged in as
him —, refused to any other name; his words with it are recorded where given, never demanded (the author, 2026-12-04:
«принимать по цитате — такого шага в каноне нет»). The work goes on the
branch the system names, said where the repository stands on one of theirs. AUTO keeps the system's planner.

Measured (s20g1, 2026-11-19): bare agent 0.5 min; solo in_chat 17.8 min, 10.25 of them the system writing a plan whose 9
criteria grew from 3 asked."""
from __future__ import annotations

import contextlib
import json
import subprocess
import time

import pytest

from gfso import config, decompose as DEC, tools_llm as TL
from gfso.config import CALLER, Principal
from gfso.adapters import execution as E
from gfso.core.types import Mode, TaskId
from gfso.decompose import artifact as A
from tests.test_the_mode_decides_who_holds_what import _engine
import gfso.in_chat as IC
from tests.support import until

#: a stream's console signing by its own token: a name that is not the person's
CONSOLE = Principal("engineering", ("engineering",), "tok-eng", "token")

ASKED = "Build ./wc2: it prints the number of lines it reads."
FILLED = {'name = ""\n\n#': 'name = "wc2"\n\n#', 'name = ""\ndescription = ""': 'name = "counts"\ndescription = "prints the line count"',
          'behaviour = ""': 'behaviour = "two lines in, 2 out"', 'command = ""': "command = 'seq 2 | ./wc2'",
          'expect = ""': 'expect = "2"'}


@pytest.fixture
def no_model(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the system's planner was asked")
    monkeypatch.setattr(TL._planning, "author", refuse)
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: type("NoModel", (), {"calls": []})())


def _filled(text: str) -> str:
    for a, b in FILLED.items():
        assert a in text, a
        text = text.replace(a, b, 1)
    return text


def test_plan_in_a_solo_chat_hands_the_file_to_fill_and_calls_no_model(no_model):
    out = TL.plan(_engine(Mode.SOLO), ASKED)
    assert out["yours"] and "auto_decompose(plan=" in out["say"] and "user_said" not in out["say"], out
    with pytest.raises(ValueError):
        A.parse(out["text"])                            # …unfilled, the go's own reading refuses it
    assert A.parse(_filled(out["text"]))["goal"] == ASKED, "the goal stays the person's words"


def _signed(p, fn, *a, **kw):
    token = config.CALLER.set(p)
    try:
        return fn(*a, **kw)
    finally:
        config.CALLER.reset(token)


def test_the_go_on_the_filled_file_is_the_persons_and_calls_no_model(no_model):
    """The go is signed by the person's login, no words of his demanded; another name's go is refused, nothing built.
    CONTROL: return None first in `_a_new_roots_go` past its file route and the console's go builds the root."""
    e = _engine(Mode.SOLO)
    text = _filled(TL.plan(e, ASKED)["text"])
    with pytest.raises(ValueError, match="the go is the person's.*'engineering'"):
        _signed(CONSOLE, TL.auto_decompose, e, plan=text, user_said="да, делай так")
    assert not e.all_tasks(), "nothing is built on a go another name signed, whatever words it carried"
    out = _signed(config.STANDING, TL.auto_decompose, e, plan=text)
    root = e.graph.get_task(TaskId(out["root_id"]))
    assert [c.name for c in root.spec.criteria] == ["counts"], "the plan's criteria, none of the system's"
    assert not e.graph.get_active_children(root.id)
    assert root.spec.criteria[0].check[0].command == "seq 2 | ./wc2", "the check the person agreed is fixed as written"
    assert "user_said" not in out and "gfso/p/work" in out["say"], out


def test_auto_keeps_the_systems_planner(monkeypatch):
    asked = []

    def author(request, *a, **k):
        # …no plan, so none is kept: an empty one landed in the suite's state directory after this test ended, and the
        # form check of every kept plan failed on it (the writing thread outlives any per-test home)
        asked.append(request)
        raise DEC.NoPlan("no plan in this test", [])
    monkeypatch.setattr(TL._planning, "author", author)
    TL.plan(_engine(Mode.AUTO), ASKED)
    TL.plan(_engine(Mode.SOLO), ASKED, model="claude-haiku-5-5")      # …and a solo chat that names a model
    until(lambda: len(asked) == 2)
    assert len(asked) == 2, asked


def test_a_chat_on_their_branch_hears_the_systems_branch(tmp_path):
    git = lambda *a: subprocess.run(["git", "-C", str(tmp_path), *a], capture_output=True, text=True, check=True)
    git("init", "-q", "-b", "main")
    git("-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "start")
    e = _engine(Mode.SOLO)
    said = IC.on_their_branch(e, str(tmp_path))
    assert "`main`" in said and "git switch -c gfso/p/work" in said and "switch it back" in said, said
    git("switch", "-q", "-c", "gfso/p/work")
    assert IC.on_their_branch(e, str(tmp_path)) == ""


def _gone(e, text, holder=None):
    """The person's go on `text`; `holder`: the name it hands the root to — his agent's own, a seam of his (§10.1)."""
    out = TL.auto_decompose(e, plan=text, user_said="да, делай так", **({"assignee": holder} if holder else {}))
    return e.graph.get_task(TaskId(out["root_id"])), out


#: the name the person's agent works under in its chat (docs/notes/MODE_ON_THE_NODE.md step 1)
HOLDER = "engineering"


@contextlib.contextmanager
def door(name="user"):
    """A call through a door, signed as `name`: one no door served is no connection of his (`Engine.guards_his_word`)."""
    token = CALLER.set(Principal(name, (name,), "tok", "token"))
    try:
        yield
    finally:
        CALLER.reset(token)


def test_a_change_of_the_agreed_checks_is_the_logins_and_on_the_feed(no_model):
    """Who may revise is decided by the login; a change made with no words of his is said on the feed as that."""
    e = _engine(Mode.SOLO)
    root, _ = _gone(e, _filled(TL.plan(e, ASKED)["text"]), HOLDER)
    weaker = [{"name": "counts", "description": "prints the line count",
               "check": [{"behaviour": "two", "command": "seq 2 | wc -l", "expect": "2", "exact": True}]}]
    said = []
    real = e.emit_info
    e.emit_info = lambda kind, msg, *a, **k: (said.append(msg), real(kind, msg, *a, **k))[1]
    with door():
        TL.TOOLS["edit_criteria"](e, "root", weaker)
    assert e.graph.get_task(root.id).spec.criteria[0].check[0].command == "seq 2 | wc -l"
    assert any("signed in as him" in m for m in said), said
    with door():
        TL.TOOLS["edit_criteria"](e, "root", [{**weaker[0], "description": "the count"}], user_said="да, так проще")
    assert any("да, так проще" in m for m in said), said


def test_every_route_of_a_new_roots_go_passes_one_gate(no_model):
    e = _engine(Mode.SOLO)
    out = TL.auto_decompose(e, ASKED)
    assert out.get("yours") and not e.all_tasks(), "the request route in a solo chat asks no model either"
    spec = A.parse(_filled(out["text"]))["spec"]
    with pytest.raises(ValueError, match="the go is the person's"):
        _signed(CONSOLE, TL.auto_decompose, e, ASKED, spec=spec)
    assert not e.all_tasks()


def test_the_go_says_its_checks_did_not_run_where_no_place_holds_the_work(no_model):
    e = _engine(Mode.SOLO)
    _, out = _gone(e, _filled(TL.plan(e, ASKED)["text"]))
    assert "no directory is registered" in str(out[TL._planning.PINS]["not_run"]), out


def test_a_check_that_already_holds_on_the_base_is_named(monkeypatch):
    monkeypatch.setattr(DEC, "on_the_base", lambda ex, todo, *_: {
        (p.command, p.inputs): {"rc": 0, "stdout": "2\n", "stderr": "", "out": "2\n"} for _, p in todo})
    spec = A.parse(_filled(TL.YOURS.format(goal='"x"')).replace("./wc2", "wc -l"))["spec"]
    review = DEC.PinsOnTheBase(type("Place", (), {"files": "volume"})(), "/b").review(spec)
    assert "prints what it expects before any work" in review["not_shown_to_fail"][0], review


def test_the_accepted_branch_is_not_the_works(tmp_path):
    git = lambda *a: subprocess.run(["git", "-C", str(tmp_path), *a], capture_output=True, text=True, check=True)
    git("init", "-q", "-b", "gfso/p/accepted")
    git("-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "start")
    assert "switch it back" in IC.on_their_branch(_engine(Mode.SOLO), str(tmp_path))


def test_the_filled_file_is_on_the_page_before_the_go(no_model):
    """«юзер видит задумку сходу»: the file a solo chat filled reached the system only at its go, and the person's page
    (`written_plan`, GET /api/plan) showed nothing before. Handed in through the plan door, it shows as a written plan."""
    e = _engine(Mode.SOLO)
    told = []
    real = e.emit_info
    e.emit_info = lambda kind, msg, *a, **k: (told.append(kind), real(kind, msg, *a, **k))[1]
    text = _filled(TL.plan(e, ASKED)["text"])
    out = TL.plan(e, plan=text)
    assert out["refused_by_the_go"] == [] and "plan_written" in told and not e.all_tasks(), out
    shown = TL.written_plan(e.project_name)
    assert shown["goal"] == ASKED and [c["name"] for c in shown["root_criteria"]] == ["counts"] and shown["refused_by_the_go"] == [], shown
    built = TL.auto_decompose(e, plan=out["path"], user_said="да")
    assert built["root_id"] == "root" and json.loads(e.graph.setting("at_the_go"))["user_said"] == "да"


def test_a_go_on_a_text_not_shown_is_shown_as_it_is_built(no_model):
    e = _engine(Mode.SOLO)
    text = _filled(TL.plan(e, ASKED)["text"])
    TL.plan(e, plan=text)
    other = text.replace('description = "prints the line count"', 'description = "prints how many lines it read"')
    assert other != text
    TL.auto_decompose(e, plan=other, user_said="да")
    assert TL._kept.written(e.project_name)["text"] == other


def test_each_goal_keeps_its_own_words_at_the_go():
    """Two parentless nodes are two goals (§15.2): one `at_the_go` per project showed the first goal the second's words."""
    e = _engine(Mode.SOLO)
    TL.recorded_at_the_go(e, "count lines", "да, первое", "root")
    TL.recorded_at_the_go(e, "count words", "да, второе", "other")
    heard = TL._tools.heard(e)
    assert heard["by_root"]["root"]["user_said"] == "да, первое" and heard["by_root"]["root"]["goal_as_given"] == "count lines"
    assert heard["by_root"]["other"]["user_said"] == "да, второе" and heard["user_said"] == "да, второе", heard


def test_a_record_made_before_roots_were_told_apart_is_its_one_roots(no_model):
    e = _engine(Mode.SOLO)
    _gone(e, _filled(TL.plan(e, ASKED)["text"]))
    e.graph.store_setting("at_the_go", json.dumps({"goal_as_given": ASKED, "user_said": "старое", "not_imported": []}))
    assert TL._tools.at_the_go(e)["by_root"] == {"root": {"goal_as_given": ASKED, "user_said": "старое", "not_imported": []}}


def _a_repository(at):
    for a in (["init", "-q"], ["-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "s"]):
        subprocess.run(["git", "-C", str(at), *a], check=True, capture_output=True)
    (at / "untracked.txt").write_text("not committed")
    return at


def _over_a_base(monkeypatch, at):
    """A project whose work stands in the repository `at`, on this host."""
    monkeypatch.setattr(TL, "execution_of", lambda *a, **k: E.LocalExecution())
    monkeypatch.setattr(TL, "_work_places", lambda *a: [_a_repository(at)])
    return _engine(Mode.SOLO)


def _plan_file(e, command):
    return _filled(TL.plan(e, ASKED)["text"]).replace("command = 'seq 2 | ./wc2'", command, 1)


needs_bash = pytest.mark.skipif(not E.LocalExecution().shell(), reason="no bash on this host")


@needs_bash
def test_on_this_host_a_check_bash_refuses_refuses_the_go_naming_it(no_model, monkeypatch, tmp_path):
    """A check that can run on no work refuses the go, and nothing is built — said already as the plan is read: bash
    cannot parse its text, the admission's own ladder (`procedure.unparsed_commands`)."""
    e = _over_a_base(monkeypatch, tmp_path)
    text = _plan_file(e, "command = \"printf 'x | ./wc2\"")
    assert any("counts" in r and "bash cannot parse" in r for r in TL.plan(e, plan=text)["refused_by_the_go"])
    with pytest.raises(ValueError, match="counts.*bash cannot parse"):
        _gone(e, text)
    assert e.graph.get_task(TaskId("root")) is None


@needs_bash
def test_on_this_host_a_check_runs_once_over_the_committed_base_at_the_go(no_model, monkeypatch, tmp_path):
    """…over what the person committed, never their tree as it stands; one that already holds runs once more, over the
    base its mutation broke (`tests/test_a_check_holding_on_the_base_is_shown_it_can_fail.py`)."""
    (tmp_path / "w").mkdir()
    e = _over_a_base(monkeypatch, tmp_path / "w")
    mark = tmp_path / "ran"
    text = _plan_file(e, f"command = \"echo x >> '{mark.as_posix()}'; test ! -e untracked.txt && echo 2\"\n"
                         "mutation = 'touch untracked.txt'")
    TL.plan(e, plan=text)
    assert not mark.exists(), "a check ran before the go"
    _, out = _gone(e, text)
    pins = out[TL._planning.PINS]
    assert mark.read_text().count("x") == 2 and pins["run"] >= 1 and not pins["cannot_run"], pins
    assert "fails under its mutation" in pins["shown_to_fail"][0], pins


@needs_bash
def test_a_hand_splits_new_check_meets_the_same_go(no_model, monkeypatch, tmp_path):
    e = _over_a_base(monkeypatch, tmp_path)
    root, _ = _gone(e, _filled(TL.plan(e, ASKED)["text"]))
    bad = {"task_id": "k", "covers": [c.name for c in root.spec.criteria], "spec": {"description": "k", "criteria": [
        {"name": "k", "description": "k", "check": [{"behaviour": "b", "command": "printf 'x | ./k", "expect": "e"}]}]}}
    out = TL.TOOLS["decompose"](e, str(root.id), [bad])
    assert out.get("refused") and "bash cannot parse" in out["error"], out
    assert not e.graph.get_active_children(root.id)
