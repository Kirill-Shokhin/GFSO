"""A NODE CONSENTED TO FOR A CONTAINER'S EXECUTOR IS NEVER THIS HOST'S, WHATEVER BECOMES OF THE ROLE (docs/notes/
EXECUTION_IS_THE_PERFORMERS_DESIGN.md §A; EXECUTION_DESIGN_CRITIC_1 correction 1). The record of its consent says where it
ran. The role lost, what needs it is refused naming it and its lift — a session, a chat's delivery in its place —, no
input of the node spent and no stop of the project; what it had delivered is checked and validated in that container, the
validator needing nothing of it (§10.2). Registered back, its work goes on with no re-issue. Read off the roster, the lost
role read as no container, and a session's code was validated on the person's machine. The histories of a lost role, and of a
role of this host beside a container, are `tests/two_machines.py`'s, driven here.

CONTROLS (run): the lost role read as the home's (`executions.performed_in`); the refusal of a start a place down
(`delegate._the_place_is_down`), or the system's fault (`delegate._door`)."""
from __future__ import annotations

import contextlib

import pytest

import gfso.decompose as PINS
import gfso.delegate as D
import gfso.issuer as I
import gfso.reports as R
import gfso.sessions as S
import gfso.tools as T
import gfso.tools_llm as TL
import gfso.validate as VAL
import gfso.workspaces as WS
import gfso.executions as X
from gfso.adapters.execution import ContainerExecution
from gfso import config
from gfso.core.graph.model import generation_of_task
from gfso.core.types import VOLUME, HeldForItsIssuer, RoleLost, State, TaskId
from gfso.roster import default_agents, publish_the_workforce
from tests.support import REGISTER, committed, criterion, until
from tests.two_machines import CTR, EXEC, HERE as THERE, HOST_, W, drive, numbered, store, two_repositories, world  # noqa: F401
from tests.test_a_check_holding_on_the_base_is_shown_it_can_fail import _IssuerLLM
from tests.test_where_a_node_runs_is_its_performers import (BOX, HERE, accept, by_its_session, commit,  # noqa: F401
                                                            goal, home, on_this_host, project, record, register, revised, runs_in)

N = "root.b"


@pytest.fixture
def lost(home):  # noqa: F811
    """`root.b` consented to for the container's executor, that role gone; `root.a` in its holder's chat, on this host."""
    e = project()
    register(e, home)
    assert accept(e, N, perform=BOX).get("accepted")
    assert accept(e, "root.a", place=str(home / "w")).get("accepted")
    TL.unregister_agent(e, BOX)
    return e


def _delivered(e, home):  # noqa: F811
    tree, sha = committed(home / "w")[:2]
    assert T.signal(e, N, "DELIVER", "user", result="done", _recorded=(tree, sha, None)).get("accepted")
    e.wait_idle()
    assert e.graph.get_state(TaskId(N)) == State.VALIDATING


def test_every_reading_of_its_work_is_its_containers_and_no_session_starts(lost, monkeypatch):
    e, t = lost, lost.graph.get_task(TaskId(N))
    for ask in (lambda: X.execution_of(e, None, N), lambda: VAL.validation_execution(e, N), lambda: X.where_it_runs(e, None, N),
                lambda: D.ISSUER_VERBS.execution(e)):
        assert isinstance(ask(), ContainerExecution)
    for start in (lambda: WS.project_llm(e, "m", None, N), lambda: S.unattended_here(e, default_agents(), N)):
        with pytest.raises(RoleLost, match=f"{N} was consented to for {BOX}.*register_agent. {BOX} back"):
            start()
    assert WS._place_of(e, default_agents(), t) is not None, "the role gone lost the place its work stands in"


def test_what_it_delivered_is_validated_in_its_container(lost, home, monkeypatch):  # noqa: F811
    """(c) Lost while the node is VALIDATING: refused, it was recorded as asked, and the role back lifted nothing (critic)."""
    e, asked = lost, []
    _delivered(e, home)
    default_agents().register("p-val", "llm-validator", workdir=str(home / "w"), project="p")

    def bound(model, execution=None):
        asked.append(execution)
        raise RuntimeError("the validator's model")
    monkeypatch.setattr(VAL, "llm_factory", bound)
    monkeypatch.setattr(VAL, "_refuse_validation", lambda e_, tid, *a: (None, e.graph.get_task(TaskId(N)), "done"))
    with contextlib.suppress(RuntimeError):
        VAL.auto_validate(e, TaskId(N), default_agents())
    assert asked and all(isinstance(x, ContainerExecution) for x in asked)
    assert e.refused_report_for_this_delivery(TaskId(N)) is None and e.stops.paused() is None


def test_no_session_of_it_starts_until_the_role_is_back_and_then_with_no_re_issue(lost, home):  # noqa: F811
    e, ran = lost, []
    d = D.Dispatcher(e, default_agents(), poll=30, runner=lambda en, t, *a, **k: ran.append(str(t)) or {"status": "too_late"})
    for _ in range(3):
        d.dispatch_once()
    said = [m["message"] for m in e.pipeline_log(500) if BOX in str(m.get("message")) and "not started" in str(m.get("message"))]
    assert ran == [] and len(said) == 1, said
    assert d._refused_here(TaskId(N)) is True and e.stops.paused() is None
    key = d._round_key(e.graph.get_task(TaskId(N)))
    d._seen.add(key)

    def gone():
        X.refuse_lost(e, default_agents(), N)
    d._door(TaskId(N), key, gone)               # …gone between its round's claim and its session
    assert key not in d._seen and not e.parking.is_execution_parked(e.graph.get_task(TaskId(N)))
    version = e.graph.get_task(TaskId(N)).revisions
    register(e, home)
    d._refused_here = lambda task_id: False     # …the container answers: none is asked here
    d.dispatch_once()
    assert until(lambda: ran == [N]) and e.graph.get_task(TaskId(N)).revisions == version


def test_its_holder_reads_that_the_role_is_gone_and_what_lifts_it(lost, home):  # noqa: F811
    step = lambda: next(s for s in TL.TOOLS["next_steps"](lost)["steps"] if s["task_id"] == N)["directive"]
    assert step().startswith("ITS PERFORMER IS GONE") and f"`register_agent` {BOX} back" in step(), step()
    register(lost, home)
    assert step().startswith(f"PERFORMED BY {BOX}")


def test_a_chat_does_not_deliver_in_its_place(lost, home):  # noqa: F811
    commit(home)
    out = TL.TOOLS["signal"](lost, N, "DELIVER", "user", result="done", place=str(home / "w"))
    assert not out.get("accepted") and BOX in out["error"], out
    assert lost.graph.get_state(TaskId(N)) == State.EXECUTING


def test_the_projects_other_nodes_go_on_where_they_ran(lost, home, monkeypatch):  # noqa: F811
    e = lost
    _delivered(e, home)
    commit(home)
    assert TL.TOOLS["signal"](e, "root.a", "DELIVER", "user", result="done", place=str(home / "w")).get("accepted")
    asked = []
    monkeypatch.setattr(VAL, "llm_factory", lambda model, execution=None: asked.append(execution) or object())
    VAL.validate_result(e, "root.a")
    assert asked and on_this_host(asked[0]) and e.stops.paused() is None
    assert all(on_this_host(runs_in(e, t)) for t in (None, "root", "root.a"))


def test_registered_back_it_goes_on_in_its_container(lost, home):  # noqa: F811
    register(lost, home)
    assert isinstance(runs_in(lost, N), ContainerExecution)


def test_another_projects_role_of_the_name_is_not_its_performer(lost, home):  # noqa: F811
    default_agents().register(BOX, "llm-executor", workdir=str(home / "w"), project="q", execution="default")
    with pytest.raises(RoleLost, match=BOX):
        X.refuse_lost(lost, None, N)


def test_a_refused_repeat_of_its_consent_moves_no_record(lost):
    """Rewritten for the instant before the engine refused it, the record sent the node's validation to this host."""
    was = record(lost, N)
    out = accept(lost, N, perform="chat")
    assert "ACCEPT stands" in out["already"] and "runs_on_this_machine" not in out and record(lost, N) == was
    assert isinstance(runs_in(lost, N), ContainerExecution)


def test_what_it_handed_in_is_still_read_where_it_was_made(lost):
    """The way back (design §A): the role taken off, what it performed is read, joined and cleared in its volume."""
    assert isinstance(X.where_it_runs(lost, None, N), ContainerExecution) and X.contained(lost, None, N)


def test_a_containers_work_is_merged_by_the_system_into_no_place_on_this_host(lost):
    """A project of two places: merged by itself into a whole worked here, a session's code would run here read by no one."""
    box, here = X.where_it_runs(lost, None, N), X.where_it_runs(lost, None, "root.a")
    assert not WS._joins_there(box, here)
    assert WS._joins_there(here, box) and WS._joins_there(here, here) and WS._joins_there(box, box)


# ── a command its session dictated (the outside critic's dispute over d1582f27) ─────────────────

CMD = "echo x > '{}'; false"


def lose(e, home, how):  # noqa: F811
    """The container's role gone as `how` says."""
    if how == "unregistered":
        TL.unregister_agent(e, BOX)
    elif how == "taken by another project":
        default_agents().unregister(BOX)
        default_agents().register(BOX, "llm-executor", workdir=str(home / "w"), project="q")
        publish_the_workforce(e, default_agents().list())


def disputed(home, below=True):  # noqa: F811
    """A part the container's role was offered and its session disputed before any consent: of a whole the role consented
    to (`below`), or of the chat's own."""
    e = project(of_the_executor=True)
    register(e, home)
    tid = N
    if below:
        assert by_its_session(e, N, "ACCEPT").get("accepted")
        tid = f"{N}.1"
        with X.turn(e):
            T.decompose(e, N, [{"task_id": tid, "covers": ["b"], "spec": {"description": "leaf", "criteria": [criterion("k", "K holds")]},
                                "assignee": BOX}], accepted_risks=REGISTER, agent=BOX)
        e.wait_idle()
    assert by_its_session(e, tid, "CHALLENGE", reason="k is undecidable").get("accepted")
    return e, tid


@pytest.mark.parametrize("how", ["kept", "unregistered", "taken by another project"])
def test_a_command_its_session_proposed_is_never_run_on_this_host(home, monkeypatch, how):  # noqa: F811
    """The machine issuer's answer pins what the disputing session asked for: with its role gone it ran here."""
    monkeypatch.setattr(config, "local_agents", lambda: False)
    e, tid = disputed(home)
    lose(e, home, how)
    ran, asked = home / "RAN", []
    monkeypatch.setattr(PINS, "on_the_base", lambda ex, pins, base, *a, **k: asked.append(ex) or {})
    llm = _IssuerLLM({"decision": "accept", "justification": "undecidable as written", "criteria": [
        {"name": "k", "description": "K holds, decidable", "check": [
            {"behaviour": "b", "command": CMD.format(ran.as_posix()), "expect": ""}]}]})
    I.answer_the_challenge(e, TaskId(tid), BOX, _llm=llm, verbs=D.ISSUER_VERBS)
    assert asked and all(isinstance(x, ContainerExecution) for x in asked) and not ran.exists()
    assert isinstance(runs_in(e, tid), ContainerExecution) and X.contained(e, None, tid)


@pytest.mark.parametrize("how", ["unregistered", "taken by another project"])
def test_a_disputed_offer_of_a_lost_role_is_no_ones_to_start_and_its_issuers_revision_is_barred_in_the_container(home, how):  # noqa: F811
    """An offer nobody consented to is the container's: nothing refuses its issuer, and no other project's role of the name
    takes it."""
    e, _ = disputed(home, below=False)
    X._recorded_by_its_start(e, {"execution": "default", "workdir": str(home / "w")}, VOLUME + "places", "a-volume")     # …its session ran there
    lose(e, home, how)
    ran = []
    d = D.Dispatcher(e, default_agents(), poll=30, runner=lambda en, t, *a, **k: ran.append(str(t)) or {"status": "too_late"})
    d.dispatch_once()
    assert ran == [] and d._refused_here(TaskId(N)) is True and e.stops.paused() is None
    assert isinstance(runs_in(e, N), ContainerExecution)
    crits = [{"name": "b", "description": "b holds", "check": [{"behaviour": "b", "command": "false", "expect": ""}]}]
    out = TL.TOOLS["edit_criteria"](e, N, crits)
    assert not out.get("error"), out
    assert accept(e, "root.a").get("accepted")
    assert all(on_this_host(runs_in(e, t)) for t in (None, "root", "root.a")), "the project's other nodes go on"


def test_what_hands_of_this_host_worked_is_read_here_until_it_is_re_issued(home, monkeypatch):  # noqa: F811
    """The control: its consent is from before the project had its container; a new version stands on no old consent."""
    e = project()
    monkeypatch.setattr(config, "local_agents", lambda: True)
    register(e, home, HERE, execution=None)
    assert accept(e, N, perform=HERE).get("accepted")
    _delivered(e, home)
    register(e, home)
    assert on_this_host(runs_in(e, N))
    revised(e, N)
    assert isinstance(runs_in(e, N), ContainerExecution) and accept(e, N, perform=HERE).get("accepted")
    assert isinstance(runs_in(e, N), ContainerExecution), "its next consent is the container's"


def test_a_role_of_this_host_gone_is_said_as_its_door_answers(home, monkeypatch):  # noqa: F811
    """It said «no chat delivers in its place», and the chat's DELIVER was accepted."""
    e = project()
    monkeypatch.setattr(config, "local_agents", lambda: True)
    register(e, home, HERE, execution=None)
    assert accept(e, N, perform=HERE).get("accepted")
    TL.unregister_agent(e, HERE)
    said = next(s for s in TL.TOOLS["next_steps"](e)["steps"] if s["task_id"] == N)["directive"]
    assert "its holder may do the work and DELIVER it from its own chat" in said and "no chat delivers" not in said, said
    commit(home)
    assert TL.TOOLS["signal"](e, N, "DELIVER", "user", result="done", place=str(home / "w")).get("accepted")


def test_a_role_taken_by_another_project_reads_as_gone_to_its_holder(lost, home):  # noqa: F811
    lose(lost, home, "taken by another project")
    said = next(s for s in TL.TOOLS["next_steps"](lost)["steps"] if s["task_id"] == N)["directive"]
    assert said.startswith("ITS PERFORMER IS GONE") and "no chat delivers in its place" in said, said


# ── the histories of a lost role, and of a role of this host beside a container ─────────────────

@pytest.mark.parametrize("name", numbered(*range(4, 15), 36, 37, 39, 40))
def test_a_history_of_moves(world, name):  # noqa: F811
    drive(world, name)


def _worked_here(w):
    """W, worked by a role of this host by the person's word, its place on this host holding work not delivered."""
    w.word = True
    w.register(THERE, None)
    w.goal(who=THERE)
    w.session(W, "ACCEPT")
    t = w.e.graph.get_task(TaskId(W))
    at = WS._place_of(w.e, default_agents(), t)
    assert WS._ensure_place(w.e, default_agents(), t, at)
    (WS.Path(at[1]) / "half.txt").write_bytes(b"half done\n")
    return t, at


@pytest.mark.parametrize("carried, by_the_system", [(True, False), (False, False), (True, True)],
                         ids=["committed and carried", "it cannot be", "re-issued by the system that issued it"])
def test_H_a_host_roles_undelivered_work_is_carried_to_its_next_place(world, carried, by_the_system):  # noqa: F811
    """Its next round is its issuer's to re-issue; what stood in its place on this host is where the container's begins, or is
    named where it stays."""
    w = world
    t, (base, place, branch) = _worked_here(w)
    w.register(EXEC)
    with pytest.raises(HeldForItsIssuer, match="re-issues it"):
        S.unattended_here(w.e, default_agents(), TaskId(W))
    assert w.at(W) == HOST_
    if not carried:
        w.mp.setattr(WS.W, "commit_all", lambda *a, **k: (_ for _ in ()).throw(WS.W.NotStaged("a file it may not read")))
    if by_the_system:
        w.rounds(W)
        out = {"undelivered_work": next(m["message"] for m in w.e.pipeline_log(500) if "re-issued — " in str(m.get("message")))}
        assert not [x for x in w.ran if x[1] == "agent"], "a session started on this host"
    else:
        out = w.ok("reassign", W, THERE)
    assert w.at(W) == CTR
    if not carried:
        assert place in out["undelivered_work"] and branch in out["undelivered_work"] and "a file it may not read" in out["undelivered_work"]
        assert (WS.Path(place) / "half.txt").exists()
        return
    commit = WS.W.head(place)
    assert commit[:12] in out["undelivered_work"] and "starts from it" in out["undelivered_work"]
    began = []
    w.mp.setattr(WS.W, "ensure", lambda base, place, branch, start, execution=None, ground=lambda: None, anew=False: began.append(
        (w.where(execution), ground(), anew)) or True)
    w.session(W, "ACCEPT")
    t = w.e.graph.get_task(TaskId(W))
    WS._ensure_place(w.e, default_agents(), t, WS._place_of(w.e, default_agents(), t))
    assert began == [(CTR, commit, True)]
    got = WS.W.git(w.box.base, "show", f"{commit}:half.txt", execution=w.box)
    assert got.stdout == "half done\n", got.stderr


def test_J_a_registration_during_a_host_session_lets_its_round_end_where_it_began(world):  # noqa: F811
    w = world
    w.word = True
    w.register(THERE, None)
    w.goal(who=THERE)
    w.session(W, "ACCEPT")
    place = R.SessionPlace(w.e, W, THERE, ("b", "p", "g"), started_on=generation_of_task(w.e.graph.get_task(TaskId(W))))
    w.register(EXEC)
    assert w.where(place.execution) == HOST_
    w.session(W, "DELIVER")
    w.ran.clear()
    w.validate(W)
    assert w.at(W) == HOST_ and (HOST_, "check", "run C-w") in w.ran and not [x for x in w.ran if x[0] == CTR]
    with pytest.raises(HeldForItsIssuer):           # …its continuation is a new start
        WS.project_llm(w.e, "m", None, W)
