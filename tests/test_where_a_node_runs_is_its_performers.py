"""WHERE A NODE'S WORK RUNS IS ITS PERFORMER'S (docs/notes/EXECUTION_IS_THE_PERFORMERS_DESIGN.md §A; §10.4: autonomy is per
task and role): the row of the ACCEPT its version stands on says it, and every act on the node reads it there. A chat's own
deliveries run at the project's home, settled when its first goal is made; a version no one has accepted yet, its bar, and a
turn of the system's — any other model that writes or reads a contract — in the project's container once it has one. Read live off the roster it was one answer for the
project: registering a container executor for one node turned every chat's delivery and validation into the container, and
taking it off left the project refusing all work. The histories of moves driven here are `tests/two_machines.py`'s.

CONTROLS (run): a reader asks with no node — the table below; the home read off the roster again (`executions.home_at`
keeps nothing) — the registration moves the chat's nodes; the place left out of the build's or the issuer's ACCEPT."""
from __future__ import annotations

import ast
import contextlib
import json
import pathlib
import subprocess
from types import SimpleNamespace

import pytest

import gfso
import gfso.adapters.execution as E
import gfso.decompose as PINS
import gfso.delegate as D
import gfso.executions as X
import gfso.in_chat as IC
import gfso.issuer as I
import gfso.reports as R
import gfso.roster as RO
import gfso.sessions as SE
import gfso.store as ST
import gfso.tools as T
import gfso.tools_llm as TL
import gfso.validate as VAL
import gfso.workspaces as WS
from gfso.adapters.execution import ContainerExecution, LocalExecution
from gfso.core.graph.model import HOME_KEY, generation_of_task, performed_at
from gfso.core.types import VOLUME, PlaceUnavailable, Signal, State, TaskId, consents_in
from gfso import config
from gfso.decompose import build as BUILD
from gfso.decompose.build import build_graph_live
from gfso.engine.validation import within_a_scope
from gfso.roster import default_agents, publish_the_workforce
from tests.two_machines import CTR, EXEC, HOST_, N, W, crit, drive, numbered, pin, store, two_repositories, under, words, world  # noqa: F401
from tests.support import REGISTER, a_repository, committed, criterion, make_engine, until

BOX = "p-exec"


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A repository the work is in, the container execution `default` declared, no Docker asked."""
    (tmp_path / "executions.json").write_text(json.dumps({"default": {"image": "img"}, "other": {"image": "img"}}))
    monkeypatch.setenv("GFSO_EXECUTIONS_PATH", str(tmp_path / "executions.json"))
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(X, "_EXECUTIONS", {})
    monkeypatch.setattr(E, "run", lambda args, **k: pytest.fail(f"a container was asked for: {args}"))
    monkeypatch.setattr(RO, "_ATTACH", [])                       # …no dispatcher: a test starts what it asks after
    monkeypatch.setattr(IC, "consent_start", lambda *a: {})       # …the place its consent makes: git in the container
    over = PINS.on_the_base                                       # …nor its bar asked there: a check of a node it holds
    monkeypatch.setattr(PINS, "on_the_base", lambda ex, *a, **k: {} if isinstance(ex, ContainerExecution) else over(ex, *a, **k))
    a_repository(tmp_path / "w")
    return tmp_path


def project(with_a_goal=True, of_the_executor=False):
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    if with_a_goal:
        goal(e, BOX if of_the_executor else "user")
    return e


def goal(e, b="user"):
    """The goal its holder takes in its chat, cut into two parts: `root.a` its own, `root.b` issued to `b`."""
    TL.TOOLS["create_task"](e, "root", {"description": "the goal", "accepted_risks": REGISTER, "criteria": [criterion("g", "G holds")]})
    e.wait_idle()
    assert accept(e, "root", perform="chat").get("accepted")
    TL.TOOLS["decompose"](e, "root", [{"task_id": k, "covers": ["g"], "spec": {"description": f"part {k}", "criteria": [
        criterion(k[-1], f"{k} holds")]}, "assignee": who} for k, who in (("root.a", "user"), ("root.b", b))], accepted_risks=REGISTER, agent="user")
    e.wait_idle()


def accept(e, tid, **kw):
    out = TL.TOOLS["signal"](e, tid, "ACCEPT", "user", **kw)
    e.wait_idle()
    return out


def register(e, home, name=BOX, kind="llm-executor", **kw):
    return TL.register_agent(e, name, kind, workdir=str(home / "w"), **{"execution": "default", **kw})


def runs_in(e, tid=None):
    """What every reader of the node answers: where its work is bound, and where it is validated."""
    got = X.execution_of(e, None, tid), VAL.validation_execution(e, tid)
    assert X.machine(got[0]) == X.machine(got[1])
    return got[0]


def record(e, tid):
    return performed_at(e.graph, e.graph.get_task(TaskId(tid)))


def by_its_session(e, tid, sig, **said):
    """A move of the session at work on `tid`, by the verb every session signals with."""
    who = str(e.graph.get_task(TaskId(tid)).assignee)
    out = R.SYSTEM_TOOLS["signal"](e, tid, sig, who, _place=R.SessionPlace(e, tid, who), **said)
    e.wait_idle()
    return out


def on_this_host(ex) -> bool:
    return isinstance(ex, LocalExecution)


def commit(home, name="a.txt") -> str:
    (home / "w" / name).write_text("work\n")
    for args in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", name]):
        subprocess.run(["git", *args], cwd=home / "w", check=True)
    return committed(home / "w")[1]


# ── the criterion ───────────────────────────────────────────────────────────────────────────────

def test_a_container_executor_registered_after_the_goal_moves_what_it_performs_alone(home):
    """(a) The chat's own nodes and their validations stay on this host; the node whose consent names the executor runs, is
    checked and is validated in the container, and so does every model run that writes a contract."""
    e = project()
    assert accept(e, "root.a").get("accepted")
    out = register(e, home)
    assert accept(e, "root.b", perform=BOX).get("accepted")
    assert all(on_this_host(runs_in(e, t)) for t in (None, "root", "root.a"))
    assert isinstance(runs_in(e, "root.b"), ContainerExecution)
    assert record(e, "root.b") == {"hands": BOX, "by": "chat", "execution": "default", "workdir": str(home / "w")}
    assert record(e, "root.a") == {"hands": None, "by": "chat", "execution": None, "workdir": None}
    assert "every agent the system starts works in the project's container now" in out["where_work_runs"], out
    assert isinstance(X.turns_execution(e), ContainerExecution)


def test_a_chats_delivery_beside_a_performed_node_is_kept_and_validated_on_this_host(home, monkeypatch):
    """The whole path of a chat's DELIVER, a container executor registered and at work on its sibling: no container asked."""
    e = project()
    register(e, home)
    assert accept(e, "root.b", perform=BOX).get("accepted")
    assert accept(e, "root.a", place=str(home / "w")).get("accepted")
    sha = commit(home)
    out = TL.TOOLS["signal"](e, "root.a", "DELIVER", "user", result="done", place=str(home / "w"))
    assert out.get("accepted"), out
    kept = lambda: json.loads(e.graph.setting(ST.KEPT + sha) or "{}")
    assert until(lambda: kept().get("held") == "host"), kept()
    asked = []
    monkeypatch.setattr(VAL, "llm_factory", lambda model, execution=None: asked.append(execution) or object())
    TL.validate_result(e, "root.a")
    assert asked and on_this_host(asked[0])


def test_the_session_of_a_performed_node_is_started_in_the_container(home, monkeypatch):
    e = project()
    register(e, home)
    assert accept(e, "root.b", perform=BOX).get("accepted")
    monkeypatch.setattr(WS, "llm_factory", lambda model, execution=None: execution)
    assert isinstance(WS.project_llm(e, "m", None, "root.b"), ContainerExecution)


def test_the_executor_taken_off_leaves_the_chats_work_where_it_ran(home):
    """(b) Volumes recorded and no role left: the chat's DELIVER was refused, its home sought in the roster."""
    e = project()
    register(e, home)
    assert accept(e, "root.b", perform=BOX).get("accepted")
    e.graph.store_setting(VOLUME + "places", "gfso-default-p-v")
    gone = TL.unregister_agent(e, BOX)
    assert accept(e, "root.a", place=str(home / "w")).get("accepted") and on_this_host(runs_in(e, "root.a"))
    commit(home)
    assert TL.TOOLS["signal"](e, "root.a", "DELIVER", "user", result="done", place=str(home / "w")).get("accepted")
    assert gone["performed_live"] == ["root.b"], gone


def test_a_container_projects_chat_root_validates_in_the_container(home):
    """(d) The executor registered before the first goal: the container is the home of the whole project, and with every
    role gone it still is — the host excluded by the record."""
    e = project(with_a_goal=False)
    said = register(e, home)
    goal(e)
    assert all(isinstance(runs_in(e, t), ContainerExecution) for t in (None, "root", "root.a"))
    TL.unregister_agent(e, BOX)
    assert all(isinstance(runs_in(e, t), ContainerExecution) for t in (None, "root", "root.a"))
    assert "fixed once its first goal is made" in said["where_work_runs"], said


def test_a_new_version_is_its_hands_containers_until_a_chat_takes_it(home):
    """What a session worked stands in the container: its next version is not this host's before a chat's own consent."""
    e = project()
    register(e, home)
    assert accept(e, "root.b", perform=BOX).get("accepted")
    TL.TOOLS["revise"](e, "root.b", spec={"description": "clearer", "criteria": [criterion("b", "root.b holds")]},
                       reason="spec_defect")
    e.wait_idle()
    assert isinstance(runs_in(e, "root.b"), ContainerExecution) and accept(e, "root.b").get("accepted")
    assert on_this_host(runs_in(e, "root.b")) and record(e, "root.b")["hands"] is None


# ── the home of a project from before ───────────────────────────────────────────────────────────

def _volumes_of(e, home, execution="default"):
    x = ContainerExecution(execution, "img", None, str(home / "state"), str(home / "w"), "p")
    for k, v in (("places", x.volume.name), ("state", x.volume.state), ("base", str(x.base)), ("image", "img")):
        e.graph.store_setting(VOLUME + k, v)
    return x


def test_a_project_whose_volumes_stand_settles_as_their_container_with_no_role(home):
    e = project()
    e.graph.store_setting(HOME_KEY, "")
    x = _volumes_of(e, home, "other")
    got = runs_in(e, "root")
    assert isinstance(got, ContainerExecution) and got.container == x.container
    assert json.loads(e.graph.setting(HOME_KEY))["execution"] == "other"


def test_volumes_no_declared_execution_mounts_are_never_this_host_and_settle_nothing(home):
    e = project()
    e.graph.store_setting(HOME_KEY, "")
    e.graph.store_setting(VOLUME + "places", "another-homes-v")
    for tid in (None, "root", "root.a"):
        with pytest.raises(PlaceUnavailable, match="stand in volumes"):
            X.execution_of(e, None, tid)
    assert not e.graph.setting(HOME_KEY)


def test_a_second_container_is_refused_with_its_lift(home):
    """A role gone and another registered elsewhere made a second container, stopped at its first start by its volume."""
    e = project()
    register(e, home)
    assert accept(e, "root.b", perform=BOX).get("accepted")
    TL.unregister_agent(e, BOX)
    a_repository(home / "w2")
    for kw in ({"execution": "other"}, {"workdir": str(home / "w2")}):
        out = TL.register_agent(e, "p-two", "llm-executor", **{"workdir": str(home / "w"), "execution": "default", **kw})
        assert out.get("refused") and "execution='default'" in out["error"], out
        assert default_agents().get("p-two") is None
    assert register(e, home, "p-two").get("registered") == "p-two"


def test_a_validator_naming_an_execution_its_project_is_not_at_is_refused(home):
    """A delivery is validated where its node is performed: the parameter would be ignored with nothing said."""
    e = project()
    out = register(e, home, "p-val", "llm-validator")
    assert out.get("refused") and "this host" in out["error"], out
    assert register(e, home, "p-val", "llm-validator", execution=None).get("registered") == "p-val"


def test_an_executor_naming_none_works_in_the_projects_container_never_beside_it(home):
    e = project(with_a_goal=False)
    register(e, home)
    goal(e)
    default_agents().register("p-bare", "llm-executor", workdir=str(home / "w"), project="p")
    publish_the_workforce(e, default_agents().list())
    assert accept(e, "root.b", perform="p-bare").get("accepted")
    assert isinstance(runs_in(e, "root.b"), ContainerExecution) and record(e, "root.b")["execution"] == "default"
    assert e.workforce.runs_on_host() is False


# ── every ACCEPT writes the record ──────────────────────────────────────────────────────────────

def test_the_builds_own_consent_writes_the_record(home):
    """`decompose.build` consents through the engine, past the door `signal` is."""
    e = project(with_a_goal=False)
    register(e, home)
    build_graph_live({"name": "g", "root_criteria": [criterion("g", "G holds")], "subtasks": [
        {"id": "a", "name": "a", "description": "part a", "criteria": [criterion("a", "a holds")]}],
        "mappings": [{"criterion": "g", "child_id": "a"}], "deps": [], "accepted_risks": REGISTER, "scope": []},
        "the goal", e, assignee="user")
    e.wait_idle()
    assert e.graph.get_state(TaskId("root")) == State.EXECUTING and record(e, "root") == {
        "hands": None, "by": "system", "execution": "default", "workdir": str(home / "w")}


def test_the_issuers_accept_before_a_block_writes_the_record(home):
    """`issuer.block_up`: a machine executor's ACCEPT of an offer it blocks on — its role lost after, it was the host's."""
    e = project(of_the_executor=True)
    register(e, home)
    assert e.graph.get_state(TaskId("root.b")) == State.OFFERED and record(e, "root.b") is None
    ok, why = I.block_up(e, e.graph.get_task(TaskId("root.b")), "its input is missing")
    e.wait_idle()
    assert ok, why
    assert record(e, "root.b") == {"hands": BOX, "by": "system", "execution": "default", "workdir": str(home / "w")}
    TL.unregister_agent(e, BOX)
    assert isinstance(runs_in(e, "root.b"), ContainerExecution), "its role gone, it was this host's"


def test_a_sessions_accept_records_its_role_before_any_roster_is_published(home):
    """Read off the roster last published, a role not published yet was recorded as a chat: at the project's home."""
    e = project(of_the_executor=True)
    assert not e.graph.roster and WS.choose_hands(e, "root.b", None)[1]["hands"] is None
    assert WS.choose_hands(e, "root.b", None, by="session")[1]["hands"] == BOX and record(e, "root.b") is None


def test_a_node_consented_to_in_a_chat_is_no_sessions_once_its_name_is_a_role(home):
    """A session begun on it stood on no record of where it runs: the role gone again, its work was this host's."""
    e = project()
    X.home_at(e)
    default_agents().register("user", "llm-executor", workdir=str(home / "w"), project="p", execution="default")
    assert WS.performer(e, default_agents(), "user", e.graph.get_task(TaskId("root")))[0] is None
    assert on_this_host(runs_in(e, "root"))


def test_a_registered_roles_node_takes_no_other_performer(home):
    """`performer` is the Del: named beside it, another role's execution was recorded over the Del's own session."""
    e = project(of_the_executor=True)
    register(e, home)
    register(e, home, "p-two")
    why, at = WS.choose_hands(e, "root.b", "p-two")
    assert at is None and "reassign" in why, why
    assert e.graph.get_state(TaskId("root.b")) == State.OFFERED and record(e, "root.b") is None


# ── a consent that stands keeps its record (§12.3: the outside critic's races over d1582f27) ────

@pytest.mark.parametrize("late", [BOX, "chat"])
def test_a_retry_that_lands_first_keeps_its_record_from_the_first_call(home, monkeypatch, late):
    """The first call still makes its place, the slow step; a repeat then, it erased the record of the consent that stands,
    and the container session's delivery was validated on this host."""
    e = project()
    register(e, home)
    place, calls = TL.at_a_chats_place, []

    def slow(*a, **k):
        calls.append(a)
        if len(calls) == 1:
            assert accept(e, "root.b", perform=BOX).get("accepted")
        return place(*a, **k)
    monkeypatch.setattr(TL, "at_a_chats_place", slow)
    accept(e, "root.b", perform=late)
    assert record(e, "root.b")["execution"] == "default" and isinstance(runs_in(e, "root.b"), ContainerExecution)
    tree, sha = committed(home / "w")[:2]
    assert T.signal(e, "root.b", "DELIVER", "user", result="done", _recorded=(tree, sha, None)).get("accepted")
    e.wait_idle()
    assert isinstance(runs_in(e, "root.b"), ContainerExecution), "its delivery is validated on this host"


def test_the_builds_consent_that_came_second_leaves_the_record_that_stands(home, monkeypatch):
    """On one machine, the one place the system still accepts a goal for a person."""
    monkeypatch.setattr(config, "local_agents", lambda: True)
    e = project(with_a_goal=False)
    register(e, home, HERE, execution=None)
    TL.TOOLS["create_task"](e, "root", {"description": "the goal", "accepted_risks": REGISTER, "criteria": [criterion("g", "G holds")]})
    e.wait_idle()
    monkeypatch.setattr(BUILD, "consent_start", lambda *a: accept(e, "root", perform=HERE) and {})
    assert BUILD._consented(e, TaskId("root"), "user") == []
    assert record(e, "root")["hands"] == HERE and record(e, "root")["by"] == "chat"


def test_the_issuers_consent_that_came_second_leaves_the_record_that_stands(home, monkeypatch):
    e = project(of_the_executor=True)
    register(e, home)
    signalled = I._signalled

    def after_another(engine, tid, sig, actor, **kw):
        if sig == Signal.ACCEPT:
            assert R.SYSTEM_TOOLS["signal"](e, "root.b", "ACCEPT", BOX).get("accepted")
        return signalled(engine, tid, sig, actor, **kw)
    monkeypatch.setattr(I, "_signalled", after_another)
    assert I.block_up(e, e.graph.get_task(TaskId("root.b")), "its input is missing")[0] is False
    e.wait_idle()
    assert record(e, "root.b")["execution"] == "default"


def test_a_consent_that_did_not_land_leaves_what_stood(home, monkeypatch):
    """The other half: refused, it says nothing of how the node is performed."""
    e = project()
    register(e, home)
    monkeypatch.setattr(TL, "at_a_chats_place", lambda *a: ({"refused": True, "error": "no such commit"}, {}))
    assert not accept(e, "root.b", perform=BOX).get("accepted") and record(e, "root.b") is None
    monkeypatch.setattr(BUILD, "consent_start", lambda *a: {})
    monkeypatch.setattr(BUILD, "_consents", lambda *a: False)
    assert BUILD._consented(e, TaskId("root.b"), "user") == [] and record(e, "root.b") is None


# ── a commit is found by its own keep ───────────────────────────────────────────────────────────

class Box(LocalExecution):
    """A container whose files stand on this host: its base a clone, its store its own."""
    container = "box"

    def __init__(self, base, own):
        self.base, self.own = base, own
        self.volume = SimpleNamespace(record=(lambda k: None, None))

    def start(self):
        pass


def test_a_delivery_made_in_the_volume_is_read_after_a_reopen_taken_in_chat(home, monkeypatch):
    """The next ACCEPT overwrites how the node is performed, not where its last delivery is held: looked for in this
    host's store by the node's execution, a session's work was lost to the REOPEN's chat."""
    monkeypatch.setattr(E, "run", subprocess.run)
    e = project()
    register(e, home)
    assert accept(e, "root.b", perform=BOX).get("accepted")
    subprocess.run(["git", "clone", "-q", str(home / "w"), str(home / "volume" / "base")], check=True)
    box = Box(home / "volume" / "base", home / "volume")
    for m in (ST, X):
        monkeypatch.setattr(m, "ContainerExecution", Box)
    for m in (ST, WS):
        monkeypatch.setattr(m, "container_of", lambda *_: box)
    (box.base / "b.txt").write_text("the session's\n")
    for args in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "b"]):
        subprocess.run(["git", *args], cwd=box.base, check=True)
    tree, sha = committed(box.base)[:2]
    ST.keep(e, box, sha, str(box.base), str(box.base), box).join()
    assert json.loads(e.graph.setting(ST.KEPT + sha))["held"] == "volume"
    assert T.signal(e, "root.b", "DELIVER", "user", result="done", _recorded=(tree, sha, None)).get("accepted")
    e.wait_idle()
    TL.TOOLS["revise"](e, "root.b", spec={"description": "again", "criteria": [criterion("b", "root.b holds")]},
                       reason="spec_defect")
    e.wait_idle()
    assert accept(e, "root.b").get("accepted") and on_this_host(X.execution_of(e, None, "root.b"))
    box.remove_tree(str(box.base))                 # …the place and the branch it was made on gone: its keep alone has it
    held = ST.held(e, None, sha)
    assert str(home / "data") in held.repo and ST.file_at(e, None, sha, "b.txt") == (True, "the session's\n")
    assert WS._given(e, sha, str(home / "w"), None) is None


def test_a_record_from_before_a_project_had_two_stores_reads_as_its_homes(home, monkeypatch):
    e, box = project(), Box(home, home)
    monkeypatch.setattr(X, "ContainerExecution", Box)
    monkeypatch.setattr(ST, "container_of", lambda *_: box)
    for kept, where in (({}, None), ({"held": "host"}, None), ({"held": "volume"}, box)):
        e.graph.store_setting(ST.KEPT + "c0", json.dumps({"place": "x", **kept}))
        assert ST.holder(e, "c0") is where


# ── nothing of a node crosses between the machines (the outside critic's probes over 319ef2ea) ──

HERE = "p-host"


def both(e, home, monkeypatch):
    """A container's executor and one of this host, by the person's word, with the project's validator."""
    monkeypatch.setattr(config, "local_agents", lambda: True)
    register(e, home)
    register(e, home, HERE, execution=None)
    default_agents().register("p-val", "llm-validator", workdir=str(home / "w"), project="p")
    publish_the_workforce(e, default_agents().list())


def before_its_container(e, home, monkeypatch):
    """The goal performed by a role of this host, consented to by the person's word before the project had its container."""
    monkeypatch.setattr(config, "local_agents", lambda: True)
    register(e, home, HERE, execution=None)
    assert accept(e, "root", perform=HERE).get("accepted") and on_this_host(runs_in(e, "root"))
    register(e, home)


def boxed(e, home, monkeypatch) -> Box:
    """The container, its files on this host: a clone of the base, every execution named read as it."""
    monkeypatch.setattr(E, "run", subprocess.run)
    subprocess.run(["git", "clone", "-q", str(home / "w"), str(home / "volume" / "base")], check=True)
    box = Box(home / "volume" / "base", home / "volume")
    for m in (ST, X, WS):
        monkeypatch.setattr(m, "ContainerExecution", Box)
    for m in (ST, WS):
        monkeypatch.setattr(m, "container_of", lambda *_: box)
    monkeypatch.setattr(X, "_bound", lambda *_: box)
    return box


def handed_in(e, tid, repo, at, name, recorded=None) -> str:
    """`name` written, committed in `repo` and delivered on `tid` by the session at work where `at` runs: its commit."""
    (pathlib.Path(repo) / name).write_text(f"{name}\n")
    for args in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", name]):
        subprocess.run(["git", *args], cwd=repo, check=True)
    tree, sha = committed(repo)[:2]
    ST.keep(e, at, sha, str(repo), str(repo), at).join()
    assert T.signal(e, tid, "DELIVER", "user", result="done", _recorded=(tree, sha, recorded)).get("accepted")
    e.wait_idle()
    return sha


def passed(e, tid):
    TL.TOOLS["record_verdict"](e, tid, "PASS", observed={tid[-1]: "ran it: exit 0"}, reviewer="user")
    assert [TL.TOOLS["signal"](e, tid, "PASS", "user", confirm=True) for _ in (1, 2)][-1].get("accepted")
    e.wait_idle()


def revised(e, tid):
    TL.TOOLS["revise"](e, tid, spec={"description": "again", "criteria": [criterion(tid[-1], f"{tid} holds")]},
                       reason="spec_defect")
    e.wait_idle()


@pytest.mark.parametrize("new_part", [False, True], ids=["the node's own", "a new part of it"])
def test_a_container_nodes_new_checks_never_run_on_this_host(home, monkeypatch, new_part):
    """1. Its CHALLENGE's text, answered by a machine issuer, became a command on the person's machine."""
    monkeypatch.setattr(config, "local_agents", lambda: False)
    e = project(of_the_executor=True)
    asked, ran = [], home / "RAN"
    monkeypatch.setattr(PINS, "on_the_base", lambda ex, pins, base, *a, **k: asked.append(ex) or {})
    spec = {"subtasks": [{"id": "root.b.new" if new_part else "root.b", "criteria": [{"name": "n", "description": "n", "check": [
        {"behaviour": "b", "command": f"echo x > '{ran.as_posix()}'; false", "expect": "exit 0"}]}]}]}
    register(e, home, "p-val", "llm-validator", execution=None)
    TL.checks_over_the_base(e, spec, TaskId("root.a"))
    assert asked and all(on_this_host(x) for x in asked), "control: with no container, this host"
    del asked[:]
    register(e, home)
    with X.turn(e):
        D.ISSUER_VERBS.bar(e, spec, TaskId("root.b"), None)
    assert asked and all(isinstance(x, ContainerExecution) for x in asked) and not ran.exists()
    del asked[:]
    with X.turn(e):
        D.ISSUER_VERBS.bar(e, spec, TaskId("root.a"), None)
    assert asked and all(isinstance(x, ContainerExecution) for x in asked), "a turn's checks run where it does, on a chat's node too"
    del asked[:]
    TL.checks_over_the_base(e, spec, TaskId("root.a"))
    assert asked and all(isinstance(x, ContainerExecution) for x in asked), "what a chat writes is no one's by consent yet"


@pytest.mark.parametrize("top, member", [(HERE, BOX), (BOX, HERE), (BOX, "chat"), (BOX, BOX)])
def test_a_scope_is_one_session_only_where_its_members_are_performed_alike(home, monkeypatch, top, member):
    """2. Compared by Del alone, a member was run and validated where its top is, whatever its own consent said."""
    e = project(with_a_goal=False)
    TL.TOOLS["create_task"](e, "root", {"description": "the goal", "accepted_risks": REGISTER, "criteria": [criterion("g", "G holds")]})
    e.wait_idle()
    both(e, home, monkeypatch)
    assert accept(e, "root", perform=top).get("accepted")
    TL.TOOLS["decompose"](e, "root", [{"task_id": k, "covers": ["g"], "spec": {"description": k, "criteria": [
        criterion(k[-1], f"{k} holds")]}, "assignee": "user"} for k in ("root.a", "root.b")], accepted_risks=REGISTER, agent="user")
    e.wait_idle()
    for n in ("root", "root.a", "root.b"):
        e.record_session_fit(TaskId(n), "s", True)
    t = lambda i: e.graph.get_task(TaskId(i))
    assert WS.session_scope(e, default_agents(), t("root.b")) is not None, "one offered yet waits for its consent"
    assert accept(e, "root.b", perform=member).get("accepted") and accept(e, "root.a", perform=top).get("accepted")
    alike = top == member
    assert all((WS.session_scope(e, default_agents(), t(n)) is not None) == alike for n in ("root", "root.a", "root.b"))
    assert within_a_scope(e.graph, t("root.b")) == alike, "a broken scope's member waits for no validation of its top's"
    assert (SE.run_scope_executor(e, TaskId("root"), "user", default_agents())["status"] == "stale") if not alike else True
    tree, sha = committed(home / "w")[:2]
    assert T.signal(e, "root.b", "DELIVER", "user", result="done", _recorded=(tree, sha, None)).get("accepted")
    e.wait_idle()
    asked = []

    def bound(model, execution=None):
        asked.append(execution)
        raise RuntimeError("the validator's model")
    monkeypatch.setattr(VAL, "llm_factory", bound)
    with contextlib.suppress(RuntimeError):
        VAL.validate_scope(e, "root", str(home / "w"), only={"root.b"})
    assert bool(asked) == alike and all(X.machine(x) == X.machine(runs_in(e, "root.b")) for x in asked)


@pytest.mark.parametrize("landed", [False, True], ids=["its delivery", "a branch of it landed here"])
def test_a_containers_commit_is_no_ground_of_a_place_on_this_host(home, monkeypatch, landed):
    """3. Revised and taken by an executor of this host, the node's place was cut from the container session's commit."""
    e = project()
    both(e, home, monkeypatch)
    assert accept(e, "root.b", perform=BOX).get("accepted")
    box = boxed(e, home, monkeypatch)
    sha = handed_in(e, "root.b", box.base, box, "theirs.txt")
    if landed:
        subprocess.run(["git", "fetch", "-q", str(box.base), f"{sha}:refs/heads/gfso/p/root.b"], cwd=home / "w", check=True)
        assert WS._workspace(e, default_agents(), e.graph.get_task(TaskId("root.b")))[2] == "gfso/p/root.b"
    revised(e, "root.b")
    t = e.graph.get_task(TaskId("root.b"))
    # …no consent beside the container names this host for a session (`sessions.unattended_here`): the wall behind that one
    with consents_in("root.b", {"execution": None, "workdir": str(home / "w"), "by": "chat", "hands": HERE}):
        place, unjoined, _ = WS._enter_workspace(e, default_agents(), t, [t])
    assert not (pathlib.Path(place) / "theirs.txt").exists(), "a session here starts on work nobody read"
    assert [(x, ref) for x, _, _, ref in unjoined] == [("root.b", sha)] and "read it before you run" in unjoined[0][2]
    assert sha in WS._unjoined_text(unjoined)
    subprocess.run(["git", "cat-file", "-e", sha], cwd=place, check=True)          # …there to merge, once read
    w = (str(home / "w"), place, "gfso/p/root.b")
    assert WS.still_unjoined(e, w, "root.b", unjoined, "HEAD", LocalExecution()) == []


def test_a_containers_merge_landed_for_a_chat_is_no_ground_of_a_part_here(home, monkeypatch):
    """3. The ground a join leaves for the parts to come is the volume's: landed here, it was a host part's start."""
    e = project()
    both(e, home, monkeypatch)
    box, whole = boxed(e, home, monkeypatch), e.graph.get_task(TaskId("root"))
    WS._before_a_part_joins(e, whole, str(home / "w"), str(box.base), box)
    assert WS._grounds(e, whole, LocalExecution()) == {} and set(WS._grounds(e, whole, box)) == {"root.a", "root.b"}


def test_a_session_revised_under_way_closes_in_the_place_it_began_in(home, monkeypatch):
    """4. Its record in force no more, this host's git was turned on the container's place: the round broke, the node parked."""
    e = project()
    register(e, home)
    assert accept(e, "root.b", perform=BOX).get("accepted")
    t = e.graph.get_task(TaskId("root.b"))
    place = R.SessionPlace(e, "root.b", BOX, WS._place_of(e, default_agents(), t), generation_of_task(t))
    began, git, said = runs_in(e, "root.b"), [], []
    revised(e, "root.b")
    monkeypatch.setattr(R.W, "commit_all", lambda *a, execution=None, **k: git.append(execution) or ("t", "c"))
    place.put_by(said.append)
    assert git == [began] and place.superseded and not any("not on the record" in x for x in said), said


@pytest.mark.parametrize("door", ["at its PASS", "as the whole's session begins"])
def test_a_container_part_is_named_to_a_whole_on_this_host_never_merged(home, monkeypatch, door):
    """6. The one merge that would run a container session's code here, read by no one."""
    e = project(with_a_goal=False)
    TL.TOOLS["create_task"](e, "root", {"description": "the goal", "accepted_risks": REGISTER, "criteria": [criterion("g", "G holds")]})
    e.wait_idle()
    before_its_container(e, home, monkeypatch)
    _two(e)
    assert accept(e, "root.b", perform=BOX).get("accepted")
    box = boxed(e, home, monkeypatch)
    sha = handed_in(e, "root.b", box.base, box, "theirs.txt")
    passed(e, "root.b")
    whole = e.graph.get_task(TaskId("root"))
    if door == "at its PASS":
        assert WS.join_whole(e, default_agents(), "root.b") is None
        (part, why), = WS.left_to_merge(e, default_agents(), whole)
        assert part == "root.b" and sha in why and "read it before you run" in why
        at = WS._workspace(e, default_agents(), whole)[1]
    else:
        # …the volume's base holds what its places delivered; its path here is the person's repository
        subprocess.run(["git", "fetch", "-q", str(box.base), sha], cwd=home / "w", check=True)
        at, unjoined, _ = WS._enter_workspace(e, default_agents(), whole, [whole])
        assert [(x, ref) for x, _, _, ref in unjoined] == [("root.b", sha)] and "read it before you run" in unjoined[0][2]
    assert not (pathlib.Path(at) / "theirs.txt").exists() and not (home / "w" / "theirs.txt").exists()


def test_a_part_of_this_host_joins_a_whole_in_the_container(home, monkeypatch):
    """6. The other way is merged by the system: what was made here goes into the container, where it reaches nothing."""
    e = project(with_a_goal=False)
    TL.TOOLS["create_task"](e, "root", {"description": "the goal", "accepted_risks": REGISTER, "criteria": [criterion("g", "G holds")]})
    e.wait_idle()
    both(e, home, monkeypatch)
    assert accept(e, "root", perform=BOX).get("accepted")
    _two(e)
    assert accept(e, "root.b").get("accepted") and on_this_host(runs_in(e, "root.b"))
    into = []
    monkeypatch.setattr(WS, "_ensure_place", lambda *a: True)
    monkeypatch.setattr(WS, "_before_a_part_joins", lambda *a: None)
    monkeypatch.setattr(WS, "_given", lambda e_, sha, place, at: None)
    monkeypatch.setattr(WS, "made", lambda *a: True)
    monkeypatch.setattr(WS.W, "merge", lambda base, place, ref, said, execution=None: into.append((ref, execution)))
    sha = handed_in(e, "root.b", home / "w", None, "ours.txt", str(home / "w"))
    passed(e, "root.b")
    assert WS.join_whole(e, default_agents(), "root.b") is None
    assert [(ref, isinstance(ex, ContainerExecution)) for ref, ex in into] == [(sha, True)]


def _two(e):
    TL.TOOLS["decompose"](e, "root", [{"task_id": k, "covers": ["g"], "spec": {"description": k, "criteria": [
        criterion(k[-1], f"{k} holds")]}, "assignee": "user"} for k in ("root.a", "root.b")], accepted_risks=REGISTER, agent="user")
    e.wait_idle()


# ── the table: every reader of «where does this run», and what it asks after ────────────────────

#: the arguments past which a reader names the node it asks after
NODE_AT = {"execution_of": 3, "where_it_runs": 3, "validation_execution": 2, "project_llm": 4, "unattended_here": 3,
           "contained": 3, "performed_in": 3, "refuse_lost": 3, "refuse_a_session_here": 3, "placed": 3, "a_role_worked_here": 2}
#: …and what asks where a turn runs, whatever node it is on; and where what no consent covers does, a version being written
A_TURNS, UNCONSENTED = ("turns_execution",), ("before_consent",)
CONTAINER = ("container_of", "container_at")
#: the readers of no node: a step with no model in it, served for a chat; the project's own stop; and a commit whose record is
#: from before a project had two stores — at the project's home
AT_HOME = {"tools_llm._act_s_execution", "delegate._why_down", "store.holder"}
#: …and a turn's: every model that writes or reads a contract, and what it runs
OF_A_TURN = {"critic.runner._reader", "derivations.deriving_at", "tools_llm._act_s_execution", "tools_llm._read_by_a_checker",
             "tools_llm._the_gos_obligations", "tools_llm._work_place_documents", "tools_llm.auto_decompose", "tools_llm.critique",
             "tools_llm.plan", "tools_llm.refine_plan", "validate.read_only_run", "workspaces.node_temp"}
#: …and what no consent covers yet: the bar of a version being written, a chat's derivation in it, a role with no place of its own
OF_NO_CONSENT = {"derivations.deriving_at", "tools_llm.checks_over_the_base", "workspaces.choose_hands"}
#: the acts on the project's volume or its containers
OF_THE_CONTAINER = {"store.made_in_the_volume", "delegate._rest", "delegate._why_down", "store.holder", "store._candidates", "tools_llm.set_mode",
                    "tools_llm._default_execution", "tools_llm._turn_the_way_out", "workspaces.root_created",
                    "workspaces.clear_workspaces", "validate._run_in_the_container"}
OF_ITS_NODE = {
    "delegate._refused_here", "delegate._released", "delegate._say_whose_it_is", "in_chat._read_for_a_deliver", "in_chat._its_version",
    "in_chat.where_a_chats_work_stands",
    "issuer.__init__._ask", "observe.observe_place", "packets._executor_inputs",
    "reports.__init__", "sessions._fresh_disk", "sessions.run_consent", "sessions.run_executor",
    "sessions.run_scope_executor", "sessions.unattended_here", "tools_llm._awaits_his_accept", "validate._ready_to_validate",
    "validate._validation_pass", "validate._validator_text", "sessions._begins_in", "sessions._spawn", "validate.read_only_run", "validate.validate_scope",
    "validate.validation_execution", "workspaces._ensure_place", "workspaces._enter_workspace", "workspaces._left_on_this_host",
    "workspaces._place_of", "workspaces._remove_joined_places", "workspaces._would_not_start", "workspaces.carried_over",
    "workspaces.clear_workspaces", "workspaces.join_whole", "workspaces.land_accepted", "workspaces.left_to_merge",
    "workspaces.node_temp", "workspaces.parts_not_there", "workspaces.place_start", "workspaces.project_llm",
    "workspaces.results_a_split_waits_on", "workspaces.standing", "workspaces.validator_workdir"}


def _readers() -> dict:
    """{what is asked after: {module.function}} of every call that asks where work runs."""
    out: dict = {"node": set(), "home": set(), "container": set(), "turn": set(), "no consent": set()}
    root, rule = pathlib.Path(gfso.__file__).parent, set()

    def walk(node, fn, mod):
        for c in ast.iter_child_nodes(node):
            inside = fn or (c.name if isinstance(c, ast.FunctionDef) else None)
            name = getattr(c.func, "id", getattr(c.func, "attr", "")) if isinstance(c, ast.Call) else ""
            if name == "placed" and name not in rule:        # …another module's own word
                name = ""
            if name in CONTAINER or name in NODE_AT or name in A_TURNS or name in UNCONSENTED:
                out["container" if name in CONTAINER else "turn" if name in A_TURNS else "no consent" if name in UNCONSENTED else "node" if len(c.args) >= NODE_AT[name] else "home"].add(
                    f"{mod}.{inside or '(module)'}")
            for part in (c.body if isinstance(c, ast.ClassDef) else ()):
                walk(ast.Module([part], []), None, mod)
            if not isinstance(c, ast.ClassDef):
                walk(c, inside, mod)
    for py in root.rglob("*.py"):
        if (mod := ".".join(py.relative_to(root).with_suffix("").parts)) != "executions":     # …the reader itself
            tree = ast.parse(py.read_text(encoding="utf-8-sig"))
            rule = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "gfso.executions" for a in n.names}
            walk(tree, None, mod)
    return out


def test_every_reader_of_where_work_runs_asks_after_its_node():
    got = _readers()
    assert got == {"node": OF_ITS_NODE, "home": AT_HOME, "container": OF_THE_CONTAINER, "turn": OF_A_TURN, "no consent": OF_NO_CONSENT}


def test_the_issuers_contact_runs_where_its_turn_does():
    """Neither the node's place nor the home: `issuer._execution` reads the turn's, whatever node it is on."""
    calls = [c for c in ast.walk(ast.parse(pathlib.Path(I.__file__).read_text(encoding="utf-8")))
             if isinstance(c, ast.Call) and getattr(c.func, "id", "") == "_execution"]
    assert calls and all(len(c.args) == 2 for c in calls) and D.ISSUER_VERBS.execution is X.turns_execution


def test_the_checks_a_validation_runs_take_their_place_from_its_claim():
    """No reading of where a check runs after the claim: the text and the place are one reading (`claims.ValidationClaim`)."""
    src = pathlib.Path(VAL.__file__).read_text(encoding="utf-8")
    body = src[src.index("def _observe_pins("):src.index("def _held_before(")]
    assert "c.here" in body and not {"placed(", "contained(", "execution_of(", "where_it_runs("} & {w + "(" for w in body.replace("(", "( ").split() if w.endswith("(")}


# ── the histories: controls, the everyday path, a version offered between two parties ───────────

@pytest.mark.parametrize("name", numbered(1, 2, 3, *range(15, 36), 38, 41))
def test_a_history_of_moves(world, name):  # noqa: F811
    drive(world, name)


@pytest.mark.parametrize("roles", [(), (EXEC,)], ids=["this host", "its container"])
def test_a_project_of_one_machine_reads_no_log_and_answers_as_before(world, roles):  # noqa: F811
    """Step 0: the reader of the consent raises, and every act goes on; no answer says a word of two machines."""
    w = world
    for r in roles:
        w.register(r)
    at = CTR if roles else HOST_
    for m in (X, TL):
        w.mp.setattr(m, "consent_in_force", lambda *a: pytest.fail("the log was read"))
    w.goal()
    said = [w.accept(W), w.ok("decompose", W, [{"task_id": N, "covers": ["g"], "assignee": "user", "spec": {
        "description": N, "criteria": [crit("k", pin("C-n"), words("C-look"))]}}], accepted_risks=REGISTER, agent="user"), w.accept(N),
        w.revise(N, pin("C-n2")), w.accept(N)]
    assert {w.at(t) for t in (W, N)} == {at} and {a for a, *_ in w.ran} == {at}
    said += [w.deliver(N), w.validate(N)]
    words_ = json.dumps(said, default=str)
    assert not [x for x in ("runs_on_this_machine", "checks_not_run", "undelivered_work", "his own ACCEPT", "from now") if x in words_], words_
    assert said[0].keys() == said[2].keys() == said[4].keys()


def test_the_system_still_accepts_a_goal_it_planned_for_a_person_on_one_machine(world):  # noqa: F811
    w = world
    out = w.authored(W, [crit("g", pin("C-r"))])
    assert w.state(W) == State.EXECUTING and "accept" not in out and w.accepts(W)[0].ran["by"] == "system"


def test_K_a_consent_older_than_the_container_keeps_its_node_here(world):  # noqa: F811
    """The system's own, given for him while the project had one machine: its version holds nothing made in a container."""
    w = world
    w.authored(W, [crit("g", pin("C-r"))])
    w.register(EXEC), w.asked(CTR, "start", "")
    w.deliver(W), w.validate(W)
    assert w.at(W) == HOST_ and (HOST_, "check", "run C-r") in w.ran and not [x for x in w.ran if x[0] == CTR and x[1] != "start"]


def test_the_accepts_answer_is_unchanged_on_one_machine(world):  # noqa: F811
    """M's repeat: a turn's second version landed since he read the first."""
    w = world
    w.goal(), w.accept(W), w.split(W, {N: ("user", [pin("C-n")])})
    w.revised_by_a_turn(N, crit("k", pin("C-two")))
    assert "runs_on_this_machine" not in (out := w.accept(N)) and "read" not in out


# ── what a chat hears and is judged by, in a project of two machines ─────────────────────────────

def test_M_the_accepts_answer_lists_every_command_and_check_in_words_it_took(world):  # noqa: F811
    w = world
    under(w, EXEC)
    w.split(W, {N: ("user", [pin("C-n")])})
    w.revised_by_a_turn(N, crit("k", pin("T-two"), words("T-look")))       # …landed since he read the first
    out = w.accept(N)
    assert out["runs_on_this_machine"] == ["k: `run T-two`", "k: `run T-look and read what it prints`"]
    w.ok("reassign", N, "user")
    assert "runs_on_this_machine" not in w.accept(N, perform=EXEC), "his consent names the container: nothing of it runs here"


def test_O_the_bar_of_a_chats_version_runs_over_the_commit_his_work_stands_at(world):  # noqa: F811
    """The volume's base stands as it was imported: over it a mutation of a newer file changed nothing, and his act was refused
    with no move of his to lift it."""
    w = world
    under(w, EXEC)
    w.split(W, {N: ("user", [pin("C-n")])}), w.accept(N, place=str(w.repo))
    _, commit = w._commit(w.repo, "new.txt")
    assert not (w.box.base / "new.txt").exists()
    w.laid.clear()
    w.revise(N, {**pin("C-new"), "mutation": "rm new.txt"})
    assert w.laid and all(w.laid)
    w.laid[0](str(w.tmp / "laid"))
    assert (w.tmp / "laid" / "new.txt").read_text() == "new.txt\n"
    assert w.e.graph.setting(ST.KEPT + commit) is None, "a bar's reading is no delivery's keep"
    assert commit in ST._tips(ST._where(w.e, w.box)[0], w.box)


@pytest.mark.parametrize("why", ["down", "undeclared", "its volumes mounted by none", "no commit to give"])
def test_O2_with_no_container_to_run_in_his_act_lands_its_checks_not_run(world, why):  # noqa: F811
    w = world
    under(w, EXEC)
    w.split(W, {N: ("user", [pin("C-n")])}), w.accept(N)
    if why == "down":
        w.down = True
    elif why == "no commit to give":
        w.mp.setattr(ST, "_take", lambda *a, **k: (_ for _ in ()).throw(OSError("a shallow clone")))
        w.mp.setattr(PINS, "on_the_base", lambda ex, probes, base, *a, lay=None: lay(str(w.tmp / "own")))
    else:
        w.asked(CTR, "start", "") if why == "undeclared" else w.e.graph.store_setting("volume:places", "another-homes-v")
        w.lose()
        (w.tmp / "executions.json").write_text("{}")
    w.ran.clear()
    v = w.e.graph.get_task(TaskId(N)).revisions
    out = w.revise(N, pin("C-n2"))
    assert w.e.graph.get_task(TaskId(N)).revisions == v + 1 and w.state(N) == State.OFFERED
    assert out["checks_not_run"] and "not run" in out["checks_not_run"][0], out
    assert w.e.stops.paused() is None and not [x for x in w.ran if x[0] == HOST_ and "run " in x[2]]
