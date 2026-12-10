"""A server's start leaves every project that stood, where the system carries its work, stopped until its Start
(PROJECT_CLOCK.md case 16); a graph people hold runs on — its deadlines are the people's, never suspended (§12.2).

The author, 2026-10-29: «разве они не должны все в стопед переводиться автоматически?» — and, on a «resume all»: «вряд ли
у юзера будет много проектов разом … если нет сложных развилок и проблем то сделай». Engines load lazily, so a project
left running did not run after a restart until something read it, then fired its overdue clock at once. Only the
serving process stops them: a stdio MCP process builds engines on the same files."""
import inspect
import json

import gfso.cli as cli
from gfso import tools as T
from gfso.roster import default_agents
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.config import SERVES_ENV, serves, subprocess_env
from gfso.engine import MODE_RECORD_READ, SYSTEM_PARTY_READ
from gfso.core.types import State
from gfso.runtime import HELD_AT_START, ProjectRegistry
from tests.support import criterion, make_engine


def _stood(path, mode: str | None = "auto", perform: str | None = None):
    """A project an earlier build left standing when the server started, its live root issued by the person: under AUTO
    set for another name, else held by the standing agent. Its old record is read into the root at the opening
    (docs/notes/MODE_ON_THE_NODE.md steps 4, 6): under AUTO the system party accepts it, under a dispatched SOLO its hands
    perform it — the system carries its work —; held in the chat, or with no record, people hold it. No record decides
    a start's stop by itself any more: an empty project carries nothing of the system's."""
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


def test_a_graph_people_hold_runs_on_at_the_server_s_start(monkeypatch, tmp_path):
    """The author, 2026-11-15: «там очевидно и часы вести не для кого» — no mode and no node a machine holds: nothing of
    the system's runs there, and a stop would only stand the people's deadlines still."""
    _stood(tmp_path / "people.db", mode=None)
    reg = _registry(monkeypatch, tmp_path)
    assert reg.about(["people"])["people"]["stopped"] is None, "listed running before it is opened"
    assert reg.engine("people").stops.paused() is None, "opened running"


def test_the_stop_an_earlier_start_left_on_a_people_s_graph_comes_off(monkeypatch, tmp_path):
    """A graph people hold, stopped by an earlier server's start before it was told apart: nobody made that stop, and it
    stood their deadlines still — the author's graphs kept it (critic, 2026-11-15). A person's own stop stays his."""
    for name, by in (("people", "system"), ("own", "someone")):
        e = make_engine(storage=SqliteStorage(str(tmp_path / f"{name}.db")))
        e.stops.pause(by, HELD_AT_START if by == "system" else "reading it")
        e.stop()
    reg = _registry(monkeypatch, tmp_path)
    assert reg.about(["people"])["people"]["stopped"] is None, "listed as its opening will leave it"
    assert reg.engine("people").stops.paused() is None, "the start's stop comes off at its opening"
    assert reg.engine("own").stops.paused()["by"] == "someone", "a person's stop is never lifted for him"


def test_solo_performed_in_the_chat_runs_on_and_the_modes_the_system_works_stand(monkeypatch, tmp_path):
    """SOLO in the chat starts no session of the system's: a restart left the person's project «Stopped» over the nodes
    their agent works, for nothing (ui's critic, 2026-11-18 — the author's next project runs exactly so). Where the
    system starts sessions — AUTO, a dispatched SOLO — the start's stop stands as before. A SEMI root the person holds is
    his: its parts are whoever the go names, no record's (MODE_ON_THE_NODE.md step 6), so with none a machine's it runs
    on once opened; the list before the opening still reads the record (that note's step 10)."""
    for name, mode, perform in (("chat", "solo", "in_chat"), ("hands", "solo", "dispatch"), ("semi", "semi", "in_chat"),
                                ("auto", "auto", None)):
        _stood(tmp_path / f"{name}.db", mode=mode, perform=perform)
    reg = _registry(monkeypatch, tmp_path)
    about = reg.about(["chat", "hands", "semi", "auto"])
    assert about["chat"]["stopped"] is None and reg.engine("chat").stops.paused() is None, "solo in the chat runs on"
    assert reg.engine("semi").stops.paused() is None, "a semi root the person holds, no part a machine's, runs on"
    for name in ("hands", "auto"):
        assert about[name]["stopped"]["by"] == "system", f"{name}: listed stopped before it is opened"
        assert reg.engine(name).stops.paused()["by"] == "system", f"{name}: opened stopped"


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


def test_a_people_s_graph_with_a_node_on_the_standing_agent_runs_on_until_the_system_has_hands_there(monkeypatch, tmp_path):
    """No mode, a live node on the standing agent's name — the person's page signs as it: with no executor and no
    instrument of the project's own, nothing of the system's runs there, and the graph read «Stopped» after every restart
    (the author's root re-offered to his page's name, 2026-11-20). With a validator of its own the system has hands
    there and the start's stop stands, or its validation would start unattended."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path / "home"))
    for name in ("mine", "watched"):
        e = make_engine(storage=SqliteStorage(str(tmp_path / f"{name}.db")))
        e.start()
        T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]}, assignee="user", agent="user")
        e.wait_idle()
        e.stop()
        e.graph._storage.close()
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    default_agents().register("w-val", "llm-validator", workdir=str(tmp_path), project="watched")
    reg = _registry(monkeypatch, tmp_path)
    assert reg.engine("mine").stops.paused() is None, "nothing of the system's runs there"
    assert reg.engine("watched").stops.paused()["by"] == "system", "its own validator would run unattended"


def test_a_node_the_person_issues_to_another_runs_on(monkeypatch, tmp_path):
    """No mode, nothing registered, a live node the standing agent issued to another person: the issuer is the person,
    and the system holds no role there to answer his dispute for him (§10.1) — people hold the whole graph, so it runs
    on after a restart."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path / "home"))
    e = make_engine(storage=SqliteStorage(str(tmp_path / "given.db")))
    e.start()
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]}, assignee="kirill", agent="user")
    e.wait_idle()
    e.stop()
    e.graph._storage.close()
    assert _registry(monkeypatch, tmp_path).engine("given").stops.paused() is None


def test_a_seam_the_person_issued_to_another_is_held_where_its_validator_would_check_it(monkeypatch, tmp_path):
    """No mode, a root the person set for another person — offered, or delivered and waiting on its check: where the
    project's validator is registered, the seam's validation would start unattended at the start, so the project is
    held; with an executor alone nothing of the system's runs on his seam, and it runs on (critic over the join of
    12-05: a delivered seam's paid validation dispatched by a restart)."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path / "home"))
    for name in ("off_v", "dlv_v", "off_x", "dlv_x"):
        e = make_engine(storage=SqliteStorage(str(tmp_path / f"{name}.db")))
        e.start()
        T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]}, assignee="kirill", agent="user")
        e.wait_idle()
        if name.startswith("dlv"):
            T.signal(e, "root", "ACCEPT", "kirill")
            T.signal(e, "root", "DELIVER", "kirill", result="done")
            e.wait_idle()
            assert e.graph.get_state("root").name == "VALIDATING"
        e.stop()
        e.graph._storage.close()
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    for name in ("off_v", "dlv_v"):
        default_agents().register(f"{name}-val", "llm-validator", workdir=str(tmp_path), project=name)
    for name in ("off_x", "dlv_x"):
        default_agents().register(f"{name}-exec", "llm-executor", workdir=str(tmp_path), project=name)
    reg = _registry(monkeypatch, tmp_path)
    for name in ("off_v", "dlv_v"):
        assert (reg.engine(name).stops.paused() or {}).get("by") == "system", f"{name}: its validator would run unattended"
    for name in ("off_x", "dlv_x"):
        assert reg.engine(name).stops.paused() is None, f"{name}: nothing of the system's runs on his seam"


def test_a_solo_chat_with_its_own_validator_runs_on(monkeypatch, tmp_path):
    """The root the person issues to his agent working in its chat, the project's validator registered: his
    agent carries the work and its check is that agent's call, so nothing of the system's starts by itself and the
    project runs on after a restart, offered or delivered (critic over the join of 12-06: it opened «Stopped»)."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path / "home"))
    for name in ("chat_off", "chat_dlv"):
        e = make_engine(storage=SqliteStorage(str(tmp_path / f"{name}.db")))
        e.start()
        e.performs_in_chat("engineering")          # …his agent, its own connection taking its name
        T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]}, assignee="engineering",
                      agent="user")
        e.wait_idle()
        if name == "chat_dlv":
            T.signal(e, "root", "ACCEPT", "engineering")
            T.signal(e, "root", "DELIVER", "engineering", result="done")
            e.wait_idle()
        e.stop()
        e.graph._storage.close()
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    for name in ("chat_off", "chat_dlv"):
        default_agents().register(f"{name}-val", "llm-validator", workdir=str(tmp_path), project=name)
    reg = _registry(monkeypatch, tmp_path)
    for name in ("chat_off", "chat_dlv"):
        assert reg.engine(name).stops.paused() is None, f"{name}: his agent carries it in the chat"


def test_an_unread_auto_record_over_a_root_the_person_holds_himself_lists_it_running(monkeypatch, tmp_path):
    """An earlier build's AUTO record hands to the system only a root the person issues to another (its one-time
    reading, `Engine.read_the_old_mode_record`): over his own root it hands nothing, so the list says what the opening
    will — running, nothing of the system's to start."""
    e = make_engine(storage=SqliteStorage(str(tmp_path / "own.db")))
    e.graph.store_setting("mode", json.dumps({"mode": "auto"}))
    e.start()
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]}, assignee="user", agent="user")
    e.wait_idle()
    for read in (SYSTEM_PARTY_READ, MODE_RECORD_READ):
        e._storage.store_setting(read, "")
    e.stop()
    e.graph._storage.close()
    reg = _registry(monkeypatch, tmp_path)
    assert reg.about(["own"])["own"]["stopped"] is None, "listed stopped over a root the person holds"
    assert reg.engine("own").stops.paused() is None, "opened stopped"
