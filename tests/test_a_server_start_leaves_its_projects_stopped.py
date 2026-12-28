"""A server's start leaves every project that stood held until its Start (PROJECT_CLOCK.md case 16), whoever holds it: the
system starts nothing there by itself (`test_a_server_start_holds_every_project_that_stood.py` dispatches under it).

The author, 2026-10-29: «разве они не должны все в стопед переводиться автоматически?» — and, on a «resume all»: «вряд ли
у юзера будет много проектов разом … если нет сложных развилок и проблем то сделай». Engines load lazily, so a project
left running did not run after a restart until something read it, then fired its overdue clock at once. Only the
serving process stops them: a stdio MCP process builds engines on the same files."""
import inspect
import json

import pytest

import gfso.cli as cli
from gfso import tools as T
from gfso.roster import default_agents
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.config import SERVES_ENV, serves, subprocess_env
from gfso.engine import MODE_RECORD_READ, SYSTEM_PARTY_READ
from gfso.core.types import State
from gfso.runtime import ProjectRegistry
from tests.support import criterion, make_engine


def _stood(path, mode: str | None = "auto", perform: str | None = None):
    """A project an earlier build left standing when the server started, its live root issued by the person: under AUTO
    set for another name, else held by the standing agent. Its old record is read into the root at the opening
    (docs/notes/MODE_ON_THE_NODE.md steps 4, 6): under AUTO the system party accepts it, under a dispatched SOLO its hands
    perform it; held in the chat, or with no record, people hold it."""
    e = make_engine(storage=SqliteStorage(str(path)))
    if mode:
        e.graph.store_setting("mode", json.dumps({"mode": mode, **({"perform": perform} if perform else {}),
                                                  **({"hands": "exec-1"} if perform == "dispatch" else {})}))
    e.start()
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]},
                  assignee="kirill" if mode == "auto" else "user", agent="user")
    e.wait_idle()
    for read in (SYSTEM_PARTY_READ, MODE_RECORD_READ):
        e._storage.store_setting(read, "")                 # …as an earlier build left it: read at its next opening
    e.stop()
    return e


def _registry(monkeypatch, tmp_path, serving=True):
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    monkeypatch.setenv(SERVES_ENV, "1") if serving else monkeypatch.delenv(SERVES_ENV, raising=False)
    return ProjectRegistry()


def test_a_project_that_stood_opens_stopped_and_one_made_after_runs(monkeypatch, tmp_path):
    _stood(tmp_path / "old.db")
    reg = _registry(monkeypatch, tmp_path)
    stop = reg.engine("old").stops.paused()
    assert stop and stop["by"] == "system" and not stop.get("until") and not stop.get("place")
    assert reg.engine("new").stops.paused() is None, "a project made after the start runs"


def test_only_the_serving_process_stops_them(monkeypatch, tmp_path):
    _stood(tmp_path / "old.db")
    assert _registry(monkeypatch, tmp_path, serving=False).engine("old").stops.paused() is None


def test_a_person_s_stop_stays_his_and_a_start_runs_it(monkeypatch, tmp_path):
    e = make_engine(storage=SqliteStorage(str(tmp_path / "old.db")))
    e.stops.pause("someone", "reading it")
    e.stop()
    eng = _registry(monkeypatch, tmp_path).engine("old")
    assert eng.stops.paused()["by"] == "someone"
    eng.stops.resume("someone")
    assert eng.stops.paused() is None


def test_the_mark_gfso_serve_sets_is_the_one_read_and_no_child_inherits_it(monkeypatch, tmp_path):
    assert "mark_the_server()" in inspect.getsource(cli._serve), "the server marks itself on its own path"
    monkeypatch.delenv(SERVES_ENV, raising=False)
    _stood(tmp_path / "old.db")
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    monkeypatch.setenv(SERVES_ENV, "1")   # what `mark_the_server` sets, restored after the test
    assert serves() and ProjectRegistry().engine("old").stops.paused() is not None
    assert SERVES_ENV not in subprocess_env(), "an agent's own gfso is no server: it must not stop the live one's"


def test_a_project_made_again_after_the_start_runs(monkeypatch, tmp_path):
    st = _stood(tmp_path / "old.db").graph._storage
    st.close()                       # …else Windows keeps the file it then deletes
    reg = _registry(monkeypatch, tmp_path)
    assert reg.engine("old").stops.paused() is not None
    root = reg.engine("old").graph.get_task("root")
    root.state = State.ABANDONED                # …its work ended, as a project is deleted only then
    reg.engine("old").graph.save_task(root)
    reg.delete("old")
    assert reg.engine("old").stops.paused() is None


def test_the_list_says_a_project_that_stood_is_stopped_before_it_is_opened(monkeypatch, tmp_path):
    """Its file says nothing of the stop until its first opening makes it, and the project list read it running."""
    _stood(tmp_path / "old.db")
    e = make_engine(storage=SqliteStorage(str(tmp_path / "held.db")))
    e.stops.pause("someone", "reading it")
    e.stop()
    reg = _registry(monkeypatch, tmp_path)
    about = reg.about(["old", "held"])
    assert about["old"]["stopped"]["by"] == "system", "a project that stood is listed stopped before it is opened"
    assert about["held"]["stopped"]["by"] == "someone", "a stop already on file is said as it stands"
    reg.engine("old").stops.resume("someone")
    assert reg.about(["old"])["old"]["stopped"] is None, "opened and started, it is listed running"
    assert _registry(monkeypatch, tmp_path, serving=False).about(["held", "old"])["old"]["stopped"] is None


def _own_root(path):
    """The person's own root, under an AUTO record not read yet — it hands nothing of his to the system."""
    e = make_engine(storage=SqliteStorage(str(path)))
    e.graph.store_setting("mode", json.dumps({"mode": "auto"}))
    e.start()
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]}, assignee="user", agent="user")
    e.wait_idle()
    e.stop()


@pytest.mark.parametrize("left", [
    lambda p: _stood(p, mode=None), lambda p: _stood(p, mode="solo", perform="in_chat"),
    lambda p: _stood(p, mode="solo", perform="dispatch"), lambda p: _stood(p, mode="semi", perform="in_chat"),
    lambda p: _stood(p, mode="auto"), _own_root, lambda p: make_engine(storage=SqliteStorage(str(p))).stop()],
    ids=["people's", "solo in the chat", "solo dispatched", "semi", "auto", "his own root under an auto record", "empty"])
def test_whoever_holds_it_and_whatever_its_old_record_says_it_is_held_and_listed_so(monkeypatch, tmp_path, left):
    """No question is asked of its nodes. The hold stops no party and, where a person shares the clock, no deadline:
    `test_a_servers_hold_stops_no_party.py`. CONTROL: the hold only where the system would start a session now — the
    people's, the chat's and the empty one run on, and what starts there later meets no hold."""
    left(tmp_path / "old.db")
    reg = _registry(monkeypatch, tmp_path)
    listed = reg.about(["old"])["old"]["stopped"]
    assert listed["hold"] and "until Start" in listed["why"], "listed before it is opened"
    assert reg.engine("old").stops.paused()["hold"], "opened"


def test_a_node_a_registered_executor_holds_stops_its_project_at_the_start(monkeypatch, tmp_path):
    """No mode, a node held by a registered executor: the roster was published by the dispatcher's first round, after the
    stop's question, so the node read as a person's and its paid session started unattended (critic over 880df12)."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path / "home"))
    e = make_engine(storage=SqliteStorage(str(tmp_path / "bobs.db")))
    e.start()
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]}, assignee="bob", agent="alice")
    e.wait_idle()
    e.stop()
    e.graph._storage.close()
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    default_agents().register("bob", "llm-executor", workdir=str(tmp_path))   # …on the roster the server starts over
    reg = _registry(monkeypatch, tmp_path)
    assert reg.about(["bobs"])["bobs"]["stopped"]["by"] == "system", "listed stopped before it is opened, with no record"
    assert reg.engine("bobs").stops.paused()["by"] == "system", "a machine holds its node: stopped until the person's Start"
