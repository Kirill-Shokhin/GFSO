"""WHERE A NODE'S WORK RUNS (docs/notes/EXECUTION_IS_THE_PERFORMERS_DESIGN.md §A; §10.4: autonomy is per task and role): one
rule (`placed`), read with the node by every act on it — its place, its checks, its validation. ONE RECORD SAYS IT, THE ACCEPT
its version in force stands on (§12.11). In a project that has a container, this host runs a command, and hands a sentence to
a model, only of a version a chat on this host accepted itself, or one consented to before that container; everything else is
the container's: a version nobody has accepted yet, one a session or the system did, every session and every turn of the
system's (`before_consent`, `turn`). Who wrote a text is asked nowhere: rounds that kept its author, per row, draft or check,
gave it to the last writer. What no session performs, a chat's own deliveries, runs at the project's HOME (`home_at`), settled
once. One object per (execution, project, place), bound to the project's record, gone with the project (`drop_execution`). The
executions themselves are `adapters.execution`'s; which place a node works in is `workspaces`'."""
from __future__ import annotations

import contextlib
import json
import os
from contextvars import ContextVar

from gfso.adapters.execution import (ContainerExecution, LocalExecution, drop_volumes, execution_mounting, held_as_tree, network_of,
                                     stricter)
from gfso.adapters.netrecord import forget
from gfso.config import executions
from gfso.core.graph.model import CONTAINER_KEY, HOME_KEY, consent_in_force, performed_at, root_of, the_containers_record
from gfso.core.types import (THIS_HOST, VOLUME, HeldForItsIssuer, PlaceUnavailable, RoleLost, Signal, TaskId, TurnOver, consenting,
                             hold_places)
from gfso.engine.workforce import said_lost
from gfso.llm import ASKED_FIRST
from gfso.made import carried
from gfso.places import same_place
from gfso.roster import AgentRegistry, default_agents

#: one object per (execution, project, place): its container is started once and every call of the project goes through it
_EXECUTIONS: dict = {}


def home_at(engine, agents: "AgentRegistry | None" = None) -> dict:
    """{execution, workdir} of the project's HOME — `execution` None: this host —, settled once, when its first goal is
    made, and moved by no later registration (`HOME_KEY`): read live off the roster, it turned every chat's delivery and
    validation into the container of a role registered for one node (IN_GRAPH_AUTO_FINDINGS F1). A project from before
    settles at its first reading as the project-wide rule answered: the container its volumes are recorded for, else the
    one a role declares, else this host. Before a goal: that answer, not kept. A container is home with every role gone
    too: the work goes on in it, this host excluded by the record; only volumes no declared execution mounts refuse."""
    if kept := engine.graph.setting(HOME_KEY):
        return json.loads(kept)
    at = _of_the_volumes(engine) or _of_a_role(engine, agents)
    if at is None and engine.graph.setting(VOLUME + "places"):
        raise PlaceUnavailable(THIS_HOST, "this project's places stand in volumes no declared execution mounts, and none of "
                                          "its roles declares one: declare it back, or register a role with it")
    home = at or {"execution": None, "workdir": None}
    if engine.all_tasks():
        # …of two settling at once, the first stands
        engine.graph.swap_settings(lambda get: {} if get(HOME_KEY) else {HOME_KEY: json.dumps(home)})
        return json.loads(engine.graph.setting(HOME_KEY))
    return home


def _of_the_volumes(engine) -> "dict | None":
    """The declared execution that mounts the volumes this project's record names."""
    if not engine.graph.setting(VOLUME + "places"):
        return None
    try:
        return execution_mounting(engine.project_name, engine.graph.setting)
    except ValueError:                  # …an unreadable declaration: raised where the execution is bound (`_bound`)
        return None


def _of_a_role(engine, agents: "AgentRegistry | None" = None) -> "dict | None":
    """The execution a role of this project declares, whether or not the declaration reads now."""
    return next(({"execution": c["execution"], "workdir": c["workdir"]} for c in (agents or default_agents()).list().values()
                 if c.get("execution") and c.get("project") == engine.project_name and c.get("workdir")), None)


def _recorded(engine) -> "dict | None":
    """The project's one container by its own record — its volumes', from its first start; its home's; the first ACCEPT that
    names it (`model.the_containers_record`)."""
    home = json.loads(engine.graph.setting(HOME_KEY) or "{}")
    return _of_the_volumes(engine) or (home if home.get("execution") else json.loads(engine.graph.setting(CONTAINER_KEY) or "null"))


def container_at(engine, agents: "AgentRegistry | None" = None) -> "dict | None":
    """{execution, workdir} of the project's one container, or None: by its record, else by a role that declares it before
    anything of it ran — asked of the roster alone, a role gone lost the project its container."""
    at = _recorded(engine) or _of_a_role(engine, agents)
    return at and {k: at[k] for k in ("execution", "workdir")}


def container_of(engine, agents: "AgentRegistry | None" = None) -> "ContainerExecution | None":
    """The project's one container, for an act on its volume or its containers and none on a node's work."""
    return _bound(engine, at) if (at := container_at(engine, agents)) else None


def two_machines(engine, agents: "AgentRegistry | None" = None) -> bool:
    """Is the project's home this host, with a container beside it?"""
    return not home_at(engine, agents)["execution"] and bool(engine.graph.setting(VOLUME + "places") or container_at(engine, agents))


def _the_container(engine, agents: "AgentRegistry | None") -> dict:
    """`container_at` of a project that has one; refused where its volumes stand and nothing says which execution mounts them."""
    if (at := container_at(engine, agents)) is None:
        raise PlaceUnavailable(THIS_HOST, "this project's volumes are recorded and no declared execution mounts them: declare "
                                          "it back, or register a role with it")
    return at


def before_consent(engine, agents: "AgentRegistry | None" = None) -> dict:
    """{execution, workdir} where what no consent covers runs, read as it stands now: a version being written and its bar,
    whoever writes it; one still offered; every session and every turn of the system's. The project's container if it has
    one, else its home."""
    return _the_container(engine, agents) if two_machines(engine, agents) else _only_place(home_at(engine, agents))


#: the turn of the system's this context is in: (its engine, `before_consent` as it entered), None outside one
_TURN: ContextVar = ContextVar("turn", default=None)


class _Over(BaseException):
    """`TurnOver` on its way out of the turn, past every handler that takes a model's failure for its silence."""


@contextlib.contextmanager
def turn(engine):
    """A TURN OF THE SYSTEM'S — any model of its but a session and a delivery's validator: criteria, checks, a plan, the
    answer to a dispute, a review, a critique, whoever asked for it. Its place is ONE VALUE FOR ITS WHOLE LIFE, read as it
    enters; every model call, contact and derivation of it takes that value (`turns_execution`). The project given a
    container meanwhile, its next model call does not start and the turn ends, nothing of it written (`TurnOver`): read
    again at each call, its place moved under it, and a command the container's model wrote was barred on this host. One
    inside another is that one: a scratch copy of the project declares nothing."""
    at = None
    with contextlib.suppress(PlaceUnavailable):         # …one that cannot be told is each call's to meet, as outside a turn
        at = before_consent(engine)
    if _TURN.get() is not None or at is None:
        yield
        return
    now = (engine, at)
    token, asked = _TURN.set(now), ASKED_FIRST.set(lambda: _still(now))
    try:
        yield
    except _Over as e:
        raise TurnOver(THIS_HOST, str(e)) from None
    finally:
        _TURN.reset(token)
        ASKED_FIRST.reset(asked)


def _still(entered: tuple) -> None:
    """Asked before each model call of a turn: does its project run in what it entered with?"""
    engine, at = entered
    try:
        now = before_consent(engine)
    except PlaceUnavailable:            # …a place that cannot be told is its own call's to meet
        return
    if now["execution"] != at["execution"] or at["execution"] and not same_place(now["workdir"], at["workdir"]):
        raise _Over(f"the project runs in {_said(now)} since this began, and it began in {_said(at)}: nothing of it was "
                    f"written or kept — ask again")


def in_a_turn() -> bool:
    """Is this context inside a turn of the system's?"""
    return _TURN.get() is not None


def _only_place(at: dict) -> dict:
    return {k: at.get(k) for k in ("execution", "workdir")}


def refuses(engine, agent_id: str, kind: str, execution: str, workdir) -> "str | None":
    """Why this project takes no role declaring `execution` over `workdir`, or None: its record holds another container —
    a role gone and another registered elsewhere made a second one, stopped at its first start (critic) —, or a validator
    names one its home is not: a delivery is validated where its node is performed, so the word would be ignored unsaid."""
    home = json.loads(engine.graph.setting(HOME_KEY) or "null")
    if kind != "llm-executor":
        return (f"registering {agent_id!r}: a delivery is validated where its node is performed, so a validator's "
                f"`execution` moves none, and this project's home is {_said(home)}: register it naming none"
                ) if home and home["execution"] != execution else None
    if (at := _recorded(engine)) and (at["execution"] != execution or not same_place(at["workdir"], workdir)):
        return (f"registering {agent_id!r}: this project's work stands in {at['execution']!r} over {at['workdir']} — one "
                f"project runs in one execution: register it there (execution={at['execution']!r}, "
                f"workdir='{at['workdir']}'), or make another project over {workdir}")
    return None


def _said(home: dict) -> str:
    return f"the container {home['execution']!r}" if home["execution"] else "this host"


def said_of_home(engine, agent_id: str, agents: "AgentRegistry | None" = None) -> str:
    """What the registration of a container executor answers: which of the two the project now has — by whether it came
    before the first goal (critic: the order decided it and nothing said so)."""
    home = home_at(engine, agents)
    if home["execution"]:
        return (f"the whole project runs in {_said(home)}: its chats' own deliveries, their validation and its plan too, "
                + ("as its first goal was made" if engine.graph.setting(HOME_KEY) else "fixed once its first goal is made"))
    return (f"every agent the system starts works in the project's container now: what {agent_id} and any other executor "
            f"performs (`perform=` on a node's ACCEPT, or a node assigned to it), and each plan, review and answer the system "
            f"writes, whoever asks for it. The first goal was made with no container, so the chats' own deliveries and their "
            f"validation stay on this host, each version once its chat ACCEPTs it; until then its checks are tried in the container. "
            f"No session starts on this host now, whatever the person's word: a node a role took here before this container keeps what "
            f"it delivered, and its next round waits for its issuer's re-issue")


def held_here(engine, agents: "AgentRegistry | None" = None) -> list[str]:
    """The live nodes a role performs on this host in a project that has a container: consented to before it had one."""
    return sorted(str(t.id) for t in engine.graph.active_tasks() if (performed_at(engine.graph, t) or {}).get("hands")
                  and not placed(engine, agents, t)["execution"]) if two_machines(engine, agents) else []


def role_at(engine, agents: "AgentRegistry | None", name: str) -> "dict | None":
    """{execution, workdir} the sessions of the registered role `name` run in — the project's container if it has one,
    whether or not the role names it, else this host over its own workdir —, or None: no role of this project."""
    if (role := _role(engine, agents or default_agents(), name)) is None:
        return None
    at = before_consent(engine, agents)
    return at if at["execution"] else {"execution": None, "workdir": role.get("workdir")}


def ours(engine, cfg: "dict | None") -> bool:
    """Is the roster's entry `cfg` a role this project may use — its own, or one of no project?"""
    return bool(cfg) and (cfg.get("project") in (None, "") or engine.project_name is None or cfg["project"] == engine.project_name)


def _role(engine, agents, name: str) -> "dict | None":
    """The executor `name` of this project, as registered, else as last published to the engine — or None."""
    if (cfg := agents.get(name)) is None:
        return engine.workforce.place_of(name)
    return cfg if ours(engine, cfg) and cfg.get("kind") in (None, "llm-executor") else None


def placed(engine, agents: "AgentRegistry | None" = None, task=None) -> dict:
    """WHERE THE WORK OF `task` RUNS — {execution (None: this host), workdir}: the first of these that answers.
    0. One machine — the home a container, or no container at all —: the home. No log is read.
    1. The ACCEPT its version in force stands on proves this host (`_proves_this_host`): this host.
    2. Everything else: the container — no consent yet, a session's or a chat's for its hands, the system's, one made after
    the container that says no place. The safe side is the remainder: a state this rule does not know lands there.
    None: the home."""
    if task is None or not two_machines(engine, agents):
        return _only_place(home_at(engine, agents))
    t = engine.graph.get_task(TaskId(task)) if isinstance(task, str) else task
    if t is not None and (mine := consenting(t.id)) is not None:        # …in the call making the consent, the one it makes
        return _only_place(mine)
    i, row = consent_in_force(engine.graph, t)
    if row is None or not _proves_this_host(engine, i, row.ran or {}):
        return _the_container(engine, agents)
    return {"execution": None, "workdir": (row.ran or home_at(engine, agents)).get("workdir")}


def _proves_this_host(engine, i: int, ran: dict) -> bool:
    """Does the ACCEPT at the log's place `i`, whose row says `ran`, prove this host: (a) a chat's own, naming it, or (b) one
    that does not name the container and stands below the container's record (`model.the_containers_record`) — the project
    had one machine then. No record yet: every such ACCEPT is older; one with no `log_at`: none is."""
    if ran.get("execution"):
        return False
    if ran.get("by") == "chat" and "execution" in ran:
        return True
    rec = json.loads(engine.graph.setting(CONTAINER_KEY) or "null")
    return not engine.graph.setting(VOLUME + "places") if rec is None else i < rec.get("log_at", 0)


def a_role_worked_here(engine, task) -> "dict | None":
    """The `ran` of the last ACCEPT on `task`'s log, of whatever version, that was a role's to perform on this host — nothing
    handed in by a later one's performer since —, else None."""
    delivered = False
    for i, e in reversed(engine.graph.audit.placed(task.id)):
        if e.rejected or e.signal not in (Signal.ACCEPT, Signal.DELIVER):
            continue
        if e.signal == Signal.ACCEPT:
            if (ran := e.ran or {}).get("hands") and _proves_this_host(engine, i, ran):
                return ran
            if delivered:
                return None
        delivered |= e.signal == Signal.DELIVER
    return None


def performed_in(engine, agents: "AgentRegistry | None", task) -> "dict | None":
    """Who performs `task` and where: {hands, execution, workdir, lost} — `lost`: the role is no role of this project now — or
    None: its holder in its own chat, a person, or an offer whose Del is no role."""
    if (t := engine.graph.get_task(TaskId(task)) if isinstance(task, str) else task) is None:
        return None
    rec = performed_at(engine.graph, t)
    if rec and not rec.get("hands"):
        return None
    role = _role(engine, agents or default_agents(), name := str(rec["hands"] if rec else t.assignee or ""))
    if rec is None and role is None:
        return None
    at = placed(engine, agents, t)
    return {"hands": name, "lost": role is None, "execution": at["execution"],
            "workdir": at["workdir"] if at["execution"] else (role or rec).get("workdir") or at["workdir"]}


def execution_of(engine, agents: "AgentRegistry | None" = None, task=None):
    """The execution the work of `task` (a node or its id; None: what no session performs) runs in (`placed`) — the one
    reading every act that binds work makes. BY THE RECORD, whatever became of the role: what a node delivered is checked where
    it was made (§10.2), and its validator needs nothing of a role that is gone; what does need it asks `refuse_lost`. Never a
    volume that holds its base as a live tree (`held_as_tree`): its plan reader, validator and issuer's contact each read it,
    one call site found at a time (critics)."""
    return _no_live_tree(where_it_runs(engine, agents, task))


def execution_at(engine, at: dict):
    """The execution `at` names (`before_consent`), as `execution_of` binds a node's."""
    return _no_live_tree(_bound(engine, at) if at["execution"] else LocalExecution())


def turns_execution(engine, agents: "AgentRegistry | None" = None):
    """Where a turn of the system's runs (`turn`): the place it entered with, asked whether it still is the project's; outside
    one, where one would begin now."""
    if (entered := _TURN.get()) is not None:
        _still(entered)
    return execution_at(engine, entered[1] if entered is not None else before_consent(engine, agents))


def _no_live_tree(ex):
    if isinstance(ex, ContainerExecution) and (why := held_as_tree(ex)):
        raise PlaceUnavailable(str(ex.base), why)
    return ex


def refuse_lost(engine, agents: "AgentRegistry | None", task) -> None:
    """The acts a node's performer makes — a session's start, a chat's delivery in its place — refused where it was
    consented to for a container's role that is gone (`RoleLost`)."""
    if (at := performed_in(engine, agents, task)) and at["lost"] and at["execution"]:
        raise RoleLost(at["execution"], said_lost(task if isinstance(task, str) else task.id, at["hands"], at))


def refuse_a_session_here(engine, agents: "AgentRegistry | None", task) -> None:
    """No session starts on this host in a project that has a container: one works a node here only by a role's consent from
    before it, and its next round is its issuer's to re-issue."""
    if two_machines(engine, agents) and not placed(engine, agents, task)["execution"]:
        tid = task if isinstance(task, str) else task.id
        raise HeldForItsIssuer(THIS_HOST, f"no session of {tid} starts on this host: the project has a container, and the "
                                          f"consent {tid} stands on is from before it — its issuer re-issues it "
                                          f"(`reassign` to its own executor keeps the packet), and its next consent works there; "
                                          f"what it delivered stays validated here")


def where_it_runs(engine, agents: "AgentRegistry | None" = None, task=None):
    """`execution_of` read bare: to end or free what runs, and to read or join what a node already handed in — a role gone
    after its node's PASS leaves its work in the volume it was made in. Work is bound through `execution_of`."""
    at = placed(engine, agents, task)
    try:
        return _bound(engine, at) if at["execution"] else LocalExecution()
    except KeyError:
        if task is None:
            raise
        raise PlaceUnavailable(at["execution"], f"{task if isinstance(task, str) else task.id} is performed in the execution "
                                                f"{at['execution']!r}, which is not declared now: declare it back") from None


def contained(engine, agents: "AgentRegistry | None", task) -> bool:
    """Is `task`'s work in the project's container — by the records, nothing started; one that cannot be told is not here."""
    try:
        return bool(placed(engine, agents, task)["execution"])
    except PlaceUnavailable:
        return True


# ── handed down to the engine, which may not reach up here (the layer gate) ─────────────────────

class Places:
    """What the engine's own layer asks of where work runs (`Graph.places`)."""

    def __init__(self, engine):
        self._engine = engine

    def here(self, node) -> bool:
        """Is `node`'s work this host's — False too where its place cannot be told?"""
        try:
            return not placed(self._engine, None, node)["execution"]
        except PlaceUnavailable:
            return False

    def one_place(self, a, b) -> bool:
        """Do both nodes' works run in one place?"""
        return self.here(a) == self.here(b)


def hand_down(engine) -> None:
    """`engine` handed where its work runs: a scope is one place's (`validation.performed_alike`), and a validation reads each
    check it owes with the place of the node that carries it (`claims.begin_validation`)."""
    engine.graph.places = Places(engine)


def machine(ex) -> str:
    """What tells one place work runs in from another: its container's name, '' for this host."""
    return ex.container if isinstance(ex, ContainerExecution) else ""


def _bound(engine, at: dict) -> ContainerExecution:
    """The object of the execution `at` names over its base — made once per (execution, project, place), bound to the
    project's record: its volume's making is that record's (`Volume.record`), a volume lost under it the place down, never
    refilled."""
    project = engine.project_name
    key = (at["execution"], project, os.path.normcase(os.path.realpath(at["workdir"])))
    try:
        d = executions()[at["execution"]]
    except (ValueError, KeyError):
        # a declaration that does not read shuts the way out it switched: an operator closing it in a hurry made a typo
        if key in _EXECUTIONS:
            _EXECUTIONS[key].switch({"mode": "off"})
        raise
    if key not in _EXECUTIONS:
        _EXECUTIONS[key] = ContainerExecution(at["execution"], d["image"], d.get("env_file"), d["state"], at["workdir"], project)
        hold_places(_EXECUTIONS[key].files)
    ex = _EXECUTIONS[key]
    ex.volume.record = (engine.graph.setting, lambda key, value: _recorded_by_its_start(engine, at, key, value))
    ex.volume.carried = lambda dirs: carried(engine, dirs)
    ex.volume.root = lambda: root_key(engine)
    ex.volume.said = lambda text: engine.emit_info("execution", text)
    # the switch as set NOW — the more closed of its execution's declaration and the project's own (`set_mode`), the
    # declaration a ceiling — kept by the container: every holder of any object of it starts it under this one
    own = engine.graph.setting("network")
    try:
        mode, hosts = stricter(network_of(d.get("network")), network_of(json.loads(own)) if own else None)
        network = {"mode": mode, "hosts": list(hosts)}
    except ValueError:
        network = {"mode": "unreadable"}   # either one unreadable shuts the way out, as an unreadable declaration does
    ex.switch(network)
    return ex


def _recorded_by_its_start(engine, at: dict, key: str, value: str) -> None:
    """A setting of the volume's own record kept — the first of its places, with the project's container (`CONTAINER_KEY`)."""
    if key != VOLUME + "places":
        return engine.graph.store_setting(key, value)
    engine.graph.swap_settings(lambda get: {**the_containers_record(get, at, len(engine.audit_log())), key: value})


def root_key(engine) -> str | None:
    """The project's root as its base's import is keyed (`Volume.import_base`): its id and its making — a root made
    again under the id is another."""
    return root_key_of(r) if (r := root_of(engine.all_tasks())) is not None else None


def root_key_of(root) -> str:
    """A root as its base's import is keyed: its id and its making — a root made again under the id is another."""
    return f"{root.id}@{root.created_at.isoformat()}"


def drop_execution(project: str) -> None:
    """The project is gone: its containers go, and the objects that held them, and every volume of it by its label
    (`drop_volumes`) — the one removal of its places in volumes, its roster read or not (those on this machine go at
    the deletion's end, `workspaces.drop_host_files`)."""
    for key in [k for k in _EXECUTIONS.copy() if k[1] == project]:   # …a copy: other threads make executions
        if not (ex := _EXECUTIONS.pop(key, None)):
            continue
        ex.stop()
        hold_places(ex.files, False)
    drop_volumes(project)
    forget(project)
