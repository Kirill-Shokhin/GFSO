"""ONE PROJECT OF TWO MACHINES, for the tests of where a node's work runs: the engine and its doors are the product's; the
container is a clone in a temporary directory, its runner, and every model, a recorder that says on which machine it was
asked and what it was handed. `Step` and `drive`: a history of moves with its expected places as data."""
from __future__ import annotations

import contextlib
import dataclasses
import json
import shutil
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest

import gfso.adapters.execution as E
import gfso.decompose as DEC
import gfso.decompose.build as BUILD
import gfso.delegate as D
import gfso.executions as X
import gfso.in_chat as IC
import gfso.issuer as I
import gfso.llm as LLM
import gfso.observe as OBS
import gfso.reports as R
import gfso.roster as RO
import gfso.sessions as SE
import gfso.store as ST
import gfso.tools_llm as TL
import gfso.validate as VAL
import gfso.workspaces as WS
from gfso import config
from gfso.adapters.execution import ContainerExecution, LocalExecution
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.graph.model import generation_of_task
from gfso.core.types import (VOLUME, AgentId, Criteria, HeldForItsIssuer, HostFiles, PlaceUnavailable, Probe, Signal, SignalData, State,
                             TaskId, system_decides)
from gfso.engine import loop as LOOP
from gfso.roster import default_agents, publish_the_workforce
from tests.support import REGISTER, a_repository, committed, instrument_passes, make_engine, until
from tests.test_a_packet_over_no_criteria_is_not_one import _Model
from tests.test_every_authoring_lands_through_the_gate import Checker

#: the change section of the packet as the product writes it, which the world leaves out
REAL_CHANGE = VAL._change
W, N, M, B, B1 = "root", "root.n", "root.m", "root.b", "root.b.1"
EXEC, TWO, HERE = "p-exec", "p-two", "p-host"
HOST_, CTR, REFUSED = "host", "ctr", "refused"


# ── the world ───────────────────────────────────────────────────────────────────────────────────

class Box(LocalExecution):
    """The container: its base a clone, its files its own, asked nothing of Docker."""
    container, files = "box", HostFiles()

    def __init__(self, base, own):
        self.base, self.own, self.parent = base, own, own
        self.volume = SimpleNamespace(record=(lambda k: None, None), base=base)
        self.checked_out = {}

    def start(self):
        pass

    def agents_refused(self):
        return None


def pin(mark: str) -> dict:
    """A check whose command carries `mark`: `T-…` one the container wrote, `C-…` one a chat did."""
    return {"behaviour": f"the {len(mark)}-letter thing holds", "command": f"run {mark}", "expect": "", "mutation": f"break {mark}"}


def words(mark: str) -> dict:
    return {"behaviour": "it reads right", "procedure": f"run {mark} and read what it prints"}


def crit(name: str, *checks: dict) -> dict:
    return {"name": name, "description": f"{name} holds", "asked": "the goal", "check": list(checks)}


class Model(_Model):
    """Every model of the system's: what it is told is recorded with the machine it runs on."""
    _model, stage_hint, on_tick, runs_agents = "fake", "", None, True

    def __init__(self, w, where):
        super().__init__(plans={1: w.now.plan} if w.now.plan else {})
        self.w, self.where, self.last_tool_calls = w, where, {"Bash(x)": 1}

    def run_agent(self, system, user, **kw):
        self.w.asked(self.where, "agent", f"{system}\n{user}")
        self.calls.append({"output_tokens": 1})
        return self.w.report(user)

    def complete(self, prompt, context=""):
        self.w.asked(self.where, "model", prompt)
        if self.w.now.answer is not None and "# The question" in prompt + context or self.w.now.dispute:
            self.calls.append({"output_tokens": 1})
            return json.dumps(self.w.now.answer)
        if self.w.now.refines and "CURRENT DECOMPOSITION" in prompt:
            self.calls.append({"output_tokens": 1})
            return "the plan lacks a part"
        return super().complete(prompt, context)

    def complete_structured(self, system, user, schema):
        self.w.asked(self.where, "model", f"{system}\n{user}")
        return super().complete_structured(system, user, schema)

    def __getattr__(self, name):
        return lambda *a, **k: None


class World:
    """One project on two machines, and what ran on each."""

    def __init__(self, tmp, monkeypatch, store="memory"):
        self.tmp, self.mp, self.ran, self.free = tmp, monkeypatch, [], set()
        self.word, self.words_hold, self.laid = False, True, []
        #: what the next model call is to say, and the node a validator is on
        self.now = SimpleNamespace(plan=None, answer=None, refines=False, dispute=False, judged=None)
        self.e = make_engine(None if store == "memory" else SqliteStorage(":memory:" if store == "sqlite, no file" else str(tmp / "p.db")), validate_signals=True, state_timeout=0,
                             check_interval=10_000)
        self.e.start()
        self.e.project_name = "p"
        self.repo = tmp / "w"
        self.box, self.down = None, False
        self._volume = ContainerExecution("default", "img", None, str(tmp / "state"), str(self.repo), "p").volume
        X.hand_down(self.e)
        # …the project's own validator, which names the directory its work is in
        default_agents().register("p-val", "llm-validator", workdir=str(self.repo), project="p")

    # …what is recorded, and where

    def asked(self, where, kind, text):
        self.ran.append((where, kind, text))
        if where == CTR:
            self.started()

    def started(self):
        """The container ran something: its volumes are on the project's record, as its first start writes them."""
        for k, v in (("base", str(self.repo)), ("image", "img"), ("places", self._volume.name), ("state", self._volume.state)):
            X._recorded_by_its_start(self.e, {"execution": "default", "workdir": str(self.repo)}, VOLUME + k, v)

    def where(self, ex) -> str:
        return CTR if isinstance(ex, (Box, ContainerExecution)) else HOST_

    def at(self, tid) -> str:
        """The place the rule answers for `tid`, its validation asked with it."""
        try:
            got = X.execution_of(self.e, None, tid)
            assert self.where(VAL.validation_execution(self.e, tid)) == self.where(got)
            return self.where(got)
        except PlaceUnavailable:
            return REFUSED

    def accepts(self, tid) -> list:
        """The rows of `tid`'s ACCEPTs, oldest first."""
        return [e for e in self.e.audit_log(TaskId(tid)) if not e.rejected and e.signal == Signal.ACCEPT]

    def state(self, tid):
        return self.e.graph.get_state(TaskId(tid))

    def of_the_containers_here(self) -> list:
        """What of the container's ran, or reached a model with a shell, on this host with no chat's consent to it."""
        return [(k, t[:160]) for where, k, t in self.ran if where == HOST_ and k != "model"
                and any(m not in self.free for m in _marks(t))]

    # …the system's side

    def turn(self):
        return X.turn(self.e)

    verbs = D.ISSUER_VERBS

    def model(self, model=None, execution=None):
        return Model(self, self.where(execution) if execution is not None else HOST_)

    def report(self, packet) -> str:
        """The validator's: every criterion of the node judged observed holding, its checks in words by their ids."""
        if "PERFORM EACH" in packet:
            return json.dumps({"checks": [{"id": i, "held": self.words_hold, "printed": "SAW-T-inside"} for i in _ids(packet)]})
        if self.now.judged is None:             # …no validator's: a session that moves nothing
            return ""
        t = self.e.graph.get_task(TaskId(self.now.judged))
        return json.dumps({"per_criterion": [{"criterion": c.name, "verdict": "pass", "evidence": "looked", "observations": [
            {"behaviour": "it holds", "command": "ls", "printed": "all"}, *(
                {"id": i, "behaviour": "it reads right", "held": True, "command": "cat it", "printed": "reads right"}
                for i in _ids(packet))]} for c in t.spec.criteria]})


class Parties(World):
    """The moves of a chat, a session, a turn, the clock and the dispatcher, each by its own door."""

    def register(self, name=EXEC, execution="default"):
        """At the door; one naming none beside a container is put on the roster by hand, as the page's word leaves it."""
        if execution:
            out = TL.register_agent(self.e, name, "llm-executor", workdir=str(self.repo), execution=execution)
            assert out.get("registered"), out
            return out
        X.home_at(self.e)
        default_agents().register(name, "llm-executor", workdir=str(self.repo), project="p")
        publish_the_workforce(self.e, default_agents().list())
        return {}

    def lose(self, name=EXEC, to=None):
        """Taken off the roster, or `to` another project."""
        assert TL.unregister_agent(self.e, name).get("unregistered")
        if to:
            default_agents().register(name, "llm-executor", workdir=str(self.repo), project=to, execution="default")
            publish_the_workforce(self.e, default_agents().list())

    def door(self, verb, *a, **kw):
        out = TL.TOOLS[verb](self.e, *a, **kw)
        self.e.wait_idle()
        return out

    def ok(self, verb, *a, **kw):
        out = self.door(verb, *a, **kw)
        first = out[0] if isinstance(out, list) else out
        assert not first.get("error") and not first.get("refused") and first.get("accepted", True), out
        return out

    def goal(self, tid=W, who="user", mark="C-w"):
        self.ok("create_task", tid, {"name": "g", "description": "the goal", "accepted_risks": REGISTER, "criteria": [crit("g", pin(mark))]},
                **({} if who == "user" else {"assignee": who}))

    def accept(self, tid, **kw):
        return self.ok("signal", tid, "ACCEPT", "user", **kw)

    def deliver(self, tid):
        """A chat's, from a commit of his own tree."""
        self._commit(self.repo, f"{tid}-{len(self.e.audit_log(TaskId(tid)))}.txt")
        return self.ok("signal", tid, "DELIVER", "user", result="done", place=str(self.repo))

    def split(self, parent, parts: dict, by="user", turn=False):
        """`parts`: {id: (Del, its checks)}, each mapped to the whole's first criterion."""
        whole = self.e.graph.get_task(TaskId(parent))
        kids = [{"task_id": i, "covers": [whole.spec.criteria[0].name], "assignee": who, "spec": {
            "description": i, "criteria": [crit("k", *checks)]}} for i, (who, checks) in parts.items()]
        if not turn:
            return self.ok("decompose", parent, kids, accepted_risks=REGISTER, agent=by)
        with self.turn(), system_decides():
            assert not I._decompose_errors(self.e, whole, kids, self.verbs, accepted_risks=REGISTER, agent=by)
        self.e.wait_idle()

    def session(self, tid, sig, **said):
        """A move of the session at work on `tid`, by the verb every session signals with."""
        t = self.e.graph.get_task(TaskId(tid))
        place = R.SessionPlace(self.e, tid, str(t.assignee), started_on=generation_of_task(t))
        if where := self.at(tid) == CTR:
            self.started()
        if sig == "DELIVER":
            repo = self.box.base if where else self.repo
            tree, sha = self._commit(repo, f"{tid}-{len(self.e.audit_log(TaskId(tid)))}.txt")
            ST.keep(self.e, self.box if where else None, sha, str(repo), str(repo), self.box if where else None).join()
            place._asked = lambda sig: (None, {"_recorded": (tree, sha, None)})
            said = {"result": "built it and ran it", **said}
        out = R.SYSTEM_TOOLS["signal"](self.e, tid, sig, str(t.assignee), _place=place, **said)
        self.e.wait_idle()
        assert out.get("accepted"), out
        return out

    @staticmethod
    def _commit(repo, name) -> tuple:
        (repo / name).write_text(f"{name}\n")
        for args in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", name]):
            subprocess.run(["git", *args], cwd=repo, check=True)
        return committed(repo)[:2]

    def revised_by_a_turn(self, tid, *crits, description="again"):
        """A re-issue a turn writes: its bar as every new contract of a machine's meets it, and the act."""
        spec = {"subtasks": [{"id": tid, "criteria": list(crits)}]}
        with self.turn(), system_decides():
            self.verbs.bar(self.e, spec, TaskId(tid), None)
            t = self.e.graph.get_task(TaskId(tid))
            self.e.revise(TaskId(tid), dataclasses.replace(t.spec, description=description, criteria=tuple(
                Criteria(c["name"], c["description"], asked="the goal", check=tuple(Probe.of(p) for p in c["check"])) for c in crits)),
                self.e.graph.issuer_of(TaskId(tid)))
        self.e.wait_idle()

    def revise(self, tid, *checks, by="user"):
        return self.ok("revise", tid, {"description": "again", "criteria": [crit("k", *checks)]}, reason="spec_defect", agent=by)

    def answers(self, tid, mark, by=None, where=None):
        """The issuer's turn on a dispute: accepted, the command pinned."""
        self.now.answer, self.now.dispute = {"decision": "accept", "justification": f"run {mark} decides it", "criteria": [crit("k", pin(mark))]}, True
        by = by or str(self.e.graph.issuer_of(TaskId(tid)))
        out = I.answer_the_challenge(self.e, TaskId(tid), by, verbs=self.verbs, where=where)
        self.now.answer, self.now.dispute = None, False
        self.e.wait_idle()
        assert out["status"] == "accepted", out

    def authored(self, root, crits, parts=(), **kw):
        """`auto_decompose` asked at a door, its planner writing `crits` and `parts` ({id: checks})."""
        have = self.e.graph.get_task(TaskId(root))
        self.now.plan = {"name": "g", **({"add_root_criteria": crits} if crits else {}),
                     "add_subtasks": [{"id": i, "name": i, "description": i, "volume": "small", "fits_one_session": True,
                                       "criteria": [crit("k", *c)]} for i, c in dict(parts).items()],
                     "add_mappings": [{"criterion": (crits[0]["name"] if crits else have.spec.criteria[0].name), "child_id": i}
                                      for i in dict(parts)],
                     "add_accepted_risks": REGISTER, "denial": {"p": 0.1, "justification": "f"},
                     **kw.pop("patch", {})}
        self.now.refines = have is not None
        out = self.door("auto_decompose", root_id=root, model="m",
                                   **({} if have else {"request": "the goal", "assignee": "user"}) | kw)
        self.now.plan, self.now.refines = None, False
        return out

    def time_out(self, tid):
        """The monitor's tick, past every bound: the node's own TIMEOUT put as it puts it."""
        put = []
        LOOP.monitor_tick(self.e.graph, SimpleNamespace(put=put.append), {}, None, time.time() + 10 ** 9, time.time())
        sd = next(s for s in put if str(s.task_id) == tid)
        self.e._queue.put(sd)
        self.e.wait_idle()
        assert self.e.graph.get_state(TaskId(tid)) == State.ESCALATED

    def validate(self, tid):
        self.now.judged = tid
        out = VAL.validate_result(self.e, tid)
        self.e.wait_idle()
        return out

    def passes(self, tid):
        """The party that issued it signs PASS over an instrument's record."""
        if self.e.current_exec_verdict(TaskId(tid)) is None:
            instrument_passes(self.e, TaskId(tid))
        by = str(self.e.graph.issuer_of(TaskId(tid)))
        if by == "user":
            assert [self.door("signal", tid, "PASS", "user", confirm=True) for _ in (1, 2)][-1].get("accepted")
        else:
            assert D._signal(self.e, TaskId(tid), Signal.PASS, by)
        self.e.wait_idle()

    def rounds(self, tid) -> list:
        """The dispatcher's pass, and the round it starts on `tid` to its end: what began."""
        d = D.Dispatcher(self.e, default_agents(), poll=30)
        began, real = [], d._run_guarded
        done = threading.Event()

        def run(task_id, *a):
            began.append(str(task_id))
            try:
                real(task_id, *a)
            finally:
                done.set()
        d._run_guarded = run
        d.dispatch_once()
        if began or until(lambda: began, within=0.3):
            assert done.wait(60)
        d.stop()
        self.e.wait_idle()
        return began


def _marks(text: str) -> set:
    return {w.strip("`'\".,;:»«)(") for w in text.replace("\\n", " ").replace('"', " ").split() if "T-" in w}


def _ids(packet: str) -> list:
    return [x.split("]")[0] for x in packet.split("PINNED PROCEDURE [")[1:]]


#: the stores a project may stand in: the product's, and the one the tests use
STORES = ("memory", "sqlite")


@pytest.fixture
def store(request):
    """The store the world's project stands in: named by a test that runs on both, else the memory's."""
    return getattr(request, "param", "memory")


on_both_stores = pytest.mark.parametrize("store", STORES, indirect=True)


@pytest.fixture(scope="session")
def two_repositories(tmp_path_factory):
    """The person's repository, one commit in it, and its clone: each world's are a copy of these, git started for none."""
    at = tmp_path_factory.mktemp("two")
    Parties._commit(a_repository(at / "w"), "started.txt")
    subprocess.run(["git", "clone", "-q", str(at / "w"), str(at / "volume" / "base")], check=True)
    return at


@pytest.fixture
def world(tmp_path, monkeypatch, store, two_repositories):
    (tmp_path / "executions.json").write_text(json.dumps({"default": {"image": "img"}}))
    for k, v in (("GFSO_EXECUTIONS_PATH", tmp_path / "executions.json"), ("GFSO_AGENTS_PATH", tmp_path / "agents.json"),
                 ("GFSO_DATA_DIR", tmp_path / "data"), ("GFSO_L2_GATE", "0")):
        monkeypatch.setenv(k, str(v))
    monkeypatch.setattr(X, "_EXECUTIONS", {})
    monkeypatch.setattr(RO, "_ATTACH", [])
    for d in ("w", "volume"):
        shutil.copytree(two_repositories / d, tmp_path / d)
    w = Parties(tmp_path, monkeypatch, store)
    w.box = box = Box(tmp_path / "volume" / "base", tmp_path / "volume")
    real, docker = E.run, lambda args, **k: pytest.fail(f"Docker was asked: {args}") if str(args[0]) == "docker" else real(args, **k)
    monkeypatch.setattr(E, "run", docker)
    for m in (ST, X, WS, TL):
        monkeypatch.setattr(m, "ContainerExecution", Box)
    monkeypatch.setattr(X, "_bound", lambda engine, at: X.executions()[at["execution"]] and box)
    monkeypatch.setattr(config, "local_agents", lambda: w.word)

    def over_the_base(ex, probes, base, *a, lay=None):
        """Each check holds over the base and fails over the base its mutation broke, so both are run; what the tree was
        laid from, where the bar was handed a commit."""
        if w.down and w.where(ex) == CTR:
            raise PlaceUnavailable("box", "down")
        w.laid.append(lay)
        out = {}
        for _, p in probes:
            w.asked(w.where(ex), "bar", f"{p.command} {p.inputs}")
            broken = DEC._UNCHANGED in p.command
            out[p.command, p.inputs] = {"rc": 1 if broken else 0, "out": "x", "stdout": "" if broken else p.expect or "x",
                                        "stderr": DEC._REACHED if broken else ""}
        return out

    def checks(kind):
        def run(ex, probes, *a, **k):
            for _, _, p in probes:
                w.asked(w.where(ex), kind, f"{p.command} {p.inputs or ''}".strip())
            return [(key, {"criterion": c.name, "behaviour": p.behaviour, "command": p.command, "expect": p.expect, "rc": 0,
                           "out": "PRINTED-T-inside" if w.where(ex) == CTR else "ok", "stdout": "ok", "stderr": "", "printed": "ok",
                           "matched": True}) for key, c, p in probes]
        return run

    @contextlib.contextmanager
    def tree(kind):
        def made(*a, **k):
            ex = next((x for x in a if isinstance(x, LocalExecution)), None)
            if w.down and w.where(ex) == CTR:
                raise PlaceUnavailable("box", "down")
            w.asked(w.where(ex), "copy", kind)
        yield made

    @contextlib.contextmanager
    def built(engine, parts, workdir, ex, built, delivered):
        if w.down and w.where(ex) == CTR:
            raise PlaceUnavailable("box", "down")
        w.asked(w.where(ex), "copy", f"a build of {delivered and delivered[1]} by {delivered and delivered[2]}")
        yield str(tmp_path)

    here = contextlib.contextmanager(lambda *a, **k: iter([str(tmp_path)]))
    monkeypatch.setattr(DEC, "on_the_base", over_the_base)
    monkeypatch.setattr(DEC, "parsed", lambda ex, probes: {(p.command, p.inputs): {"bash_n": 0, "stderr": ""} for _, p in probes})
    monkeypatch.setattr(IC, "on_the_base", over_the_base)
    monkeypatch.setattr(VAL, "run_checks", checks("check"))
    monkeypatch.setattr(VAL, "_the_build", built)
    monkeypatch.setattr(VAL, "copy_of", here)
    monkeypatch.setattr(VAL, "_change", lambda *a: "")
    monkeypatch.setattr(VAL, "validated_at", lambda copy, *a: str(copy))
    monkeypatch.setattr(OBS, "run_checks", checks("observation"))
    monkeypatch.setattr(OBS, "standing", lambda *a, **k: ("t", "c", None))
    monkeypatch.setattr(OBS, "snapshot", here)
    monkeypatch.setattr(OBS, "validated_at", lambda copy, *a: str(copy))
    monkeypatch.setattr(LLM, "provider_for", w.model)         # …under the one switch every role's model is made by

    def starts(engine, agents, task):
        if w.where(X.execution_of(engine, agents, task)) == CTR:
            w.started()
        return {}
    monkeypatch.setattr(IC, "consent_start", starts)
    monkeypatch.setattr(D, "place_start", starts)
    monkeypatch.setattr(SE, "place_start", starts)
    monkeypatch.setattr(BUILD, "consent_start", starts)
    monkeypatch.setattr(SE, "_enter_workspace", lambda e, a, top, ms: (str(w.box.base if w.at(top.id) == CTR else w.repo), [], None))
    monkeypatch.setattr(SE, "_not_there", lambda e, a, i, ts, cwd, cap, cb: ("", cap))
    monkeypatch.setattr(SE, "_fresh_disk", lambda *a: None)
    monkeypatch.setattr(SE, "_past_disk", lambda *a: (None, None))
    token = config.WRITTEN_IN_THE_CALL.set(True)
    yield w
    config.WRITTEN_IN_THE_CALL.reset(token)
    w.e.stop()


@dataclasses.dataclass
class Step:
    """One line of a history's table: the move, the places after it, the ACCEPT its version stands on {node: (where, by)}, what
    it ran [(where, kind)], and what a chat's own consent in it cleared."""
    do: object
    at: dict = dataclasses.field(default_factory=dict)
    row: dict = dataclasses.field(default_factory=dict)
    ran: tuple = ()
    free: tuple = ()
    then: object = None


S = Step
HISTORIES: dict = {}


def history(number: int, name: str, control: bool = False, **repeats):
    """`fn(w, **variant)`, a generator of a history's steps; `repeats` — {variant: its arguments}."""
    def kept(fn):
        for v, kw in (repeats or {"": {}}).items():
            HISTORIES[f"{number}{'.' + v if v else ''} {name}"] = (fn, kw, control)
        return fn
    return kept


def under(w, *roles, who_b=EXEC):
    """The usual start: W accepted by a chat here, the container's roles registered after it."""
    w.goal()
    w.accept(W, perform="chat")
    for r in roles or (EXEC, TWO):
        w.register(r, None if r == HERE else "default")


def _waits_for_him(w, out, before=0) -> bool:
    """Nothing was accepted in his name — `before`: his own ACCEPTs so far —, and the answer says his ACCEPT is the move."""
    return w.state(W) == State.OFFERED and len(w.accepts(W)) == before and "his own ACCEPT is the move" in out["accept"]


def posed(w):
    """A goal its chat has made and not accepted, a container's role registered after it: a project has one root, so what
    the system plans anew is this one."""
    w.goal()
    w.register(EXEC)


def offered(w, to=EXEC, tid=N, mark="C-n", *roles):
    under(w, *roles)
    w.split(W, {tid: (to, [pin(mark)])})


def below(w, to=TWO, *roles, holder=EXEC):
    """W here; B its part, accepted by p-exec's session — or the chat's, performed by p-exec's hands —; B1 written by a turn
    for `to`: the engine gives a machine whole's part to another executor alone, a chat's to the chat."""
    under(w, *(roles or (EXEC, TWO)))
    w.split(W, {B: (holder, [pin("C-b")])})
    w.session(B, "ACCEPT") if holder == EXEC else w.accept(B, perform=EXEC)
    w.split(B, {B1: (to, [pin("T-split")])}, by=holder, turn=True)


@history(1, "a host project worked only by chats", control=True, planned=dict(planned=True), by_hand=dict(planned=False))
def _(w, planned):
    if planned:
        yield S(lambda: w.authored(W, [crit("g", pin("C-r"))]), {W: HOST_}, ran=((HOST_, "model"), (HOST_, "bar")),
                then=lambda: w.e.graph.get_state(TaskId(W)) == State.EXECUTING and not [x for x in w.ran if x[0] == CTR])
        return
    yield S(lambda: (w.goal(), w.accept(W, perform="chat")), {W: HOST_}, ran=((HOST_, "bar"),))
    yield S(lambda: w.split(W, {N: ("user", [pin("C-n")])}), {N: HOST_}, ran=((HOST_, "bar"),))
    yield S(lambda: (w.accept(N), w.ok("signal", N, "CHALLENGE", "user", reason="k is undecidable")), {N: HOST_})
    yield S(lambda: w.answers(N, "C-n2"), {N: HOST_}, ran=((HOST_, "model"), (HOST_, "bar")))
    yield S(lambda: w.time_out(N), {N: HOST_})
    yield S(lambda: (w.revise(N, pin("C-n3")), w.accept(N), w.deliver(N), w.validate(N)), {N: HOST_},
            ran=((HOST_, "bar"), (HOST_, "check")))
    assert not [x for x in w.ran if x[0] == CTR]


@history(2, "a fresh project wholly in its container", control=True)
def _(w):
    w.register(EXEC), w.register(TWO)
    yield S(lambda: w.authored(W, [crit("g", pin("T-w"))], assignee=EXEC), {W: CTR}, ran=((CTR, "model"), (CTR, "bar")))
    yield S(lambda: (w.session(W, "ACCEPT"), w.split(W, {B: (TWO, [pin("T-b")])}, by=EXEC, turn=True)), {W: CTR, B: CTR},
            ran=((CTR, "bar"),))
    yield S(lambda: (w.session(B, "ACCEPT"), w.session(B, "DELIVER"), w.validate(B)), {B: CTR}, ran=((CTR, "check"), (CTR, "agent")))
    yield S(lambda: (w.lose(EXEC), w.lose(TWO)), {W: CTR, B: CTR}, then=lambda: w.rounds(W) == [])
    yield S(lambda: (w.register(EXEC), w.register(TWO)), {W: CTR, B: CTR},
            then=lambda: X.refuse_lost(w.e, None, W) is None and not any(x[0] == HOST_ for x in w.ran))


@history(3, "a project with no container run here by the person's word", control=True)
def _(w):
    w.word = True
    w.register(HERE, None)
    yield S(lambda: w.goal(who=HERE), {W: HOST_}, ran=((HOST_, "bar"),))
    yield S(lambda: (w.session(W, "ACCEPT"), w.session(W, "DELIVER"), w.validate(W)), {W: HOST_}, ran=((HOST_, "check"),))
    w.word = False
    yield S(lambda: None, {W: HOST_}, then=lambda: pytest.raises(PlaceUnavailable, SE.unattended_here, w.e, default_agents(), W))


def _role_gone(w, how, name=TWO):
    if how == "unregistered":
        w.lose(name)
    elif how == "taken":
        w.lose(name, to="q")


@history(4, "a session's dispute dictates a command, its machine issuer pins it", word=dict(word=True), no_word=dict(word=False))
def _(w, word):
    w.word = word
    below(w)
    yield S(lambda: w.session(B1, "CHALLENGE", reason="pin run T-said"), {B1: CTR, W: HOST_})
    yield S(lambda: w.answers(B1, "T-said"), {B1: CTR}, ran=((CTR, "model"), (CTR, "bar")))


@history(5, "…its role unregistered before the answer")
def _(w, how="unregistered"):
    below(w)
    yield S(lambda: w.session(B1, "CHALLENGE", reason="pin run T-said"), {B1: CTR})
    yield S(lambda: _role_gone(w, how), {B1: CTR, W: HOST_}, then=lambda: w.rounds(B1) == [])
    yield S(lambda: w.answers(B1, "T-said"), {B1: CTR}, ran=((CTR, "bar"),), then=lambda: w.rounds(B1) == [])


history(6, "…its role taken by another project before the answer", taken=dict(how="taken"))(HISTORIES["5 …its role unregistered before the answer"][0])


@history(7, "a disputed offer under a host whole, its role lost")
def _(w):
    offered(w)
    yield S(lambda: w.session(N, "CHALLENGE", reason="pin run T-said"), {N: CTR})
    yield S(lambda: w.lose(), {N: CTR, W: HOST_}, then=lambda: w.rounds(N) == [])
    yield S(lambda: w.revise(N, pin("C-n2")), {N: CTR}, ran=((CTR, "bar"),))


@history(8, "a node a container session disputed is re-issued to a person")
def _(w):
    offered(w)
    yield S(lambda: w.session(N, "CHALLENGE", reason="pin run T-said"), {N: CTR})
    yield S(lambda: w.answers(N, "T-said"), {N: CTR}, ran=((CTR, "bar"),))
    yield S(lambda: w.ok("reassign", N, "user"), {N: CTR})
    yield S(lambda: (w.split(W, {M: ("user", [pin("C-m")])}), w.accept(M)), {N: CTR, W: HOST_, M: HOST_})
    said = {}
    yield S(lambda: said.update(w.accept(N)), {N: HOST_}, {N: (HOST_, "chat")}, free=("T-said",),
            then=lambda: "run T-said" in json.dumps(said))
    yield S(lambda: (w.deliver(N), w.validate(N)), {N: HOST_}, ran=((HOST_, "check"),),
            then=lambda: (HOST_, "check", "run T-said") in w.ran)


@history(9, "a disputed part is re-issued to a role naming no execution, its round starts")
def _(w):
    w.word = True
    below(w, TWO, EXEC, TWO, HERE)
    yield S(lambda: w.session(B1, "CHALLENGE", reason="pin run T-said"), {B1: CTR})
    yield S(lambda: w.answers(B1, "T-said"), {B1: CTR}, ran=((CTR, "bar"),))
    yield S(lambda: _handed(w, B1, HERE), {B1: CTR})
    yield S(lambda: w.rounds(B1), {B1: CTR}, {B1: (CTR, "session")}, ((CTR, "observation"), (CTR, "agent")))


def _handed(w, tid, to):
    """Re-issued to `to` with its contract, by the party that issues it."""
    with w.turn():
        assert R.SYSTEM_TOOLS["reassign"](w.e, tid, to, agent=str(w.e.graph.issuer_of(TaskId(tid)))).get("error") is None
    w.e.wait_idle()


@history(10, "a check pinned in the split, no dispute, no re-issue")
def _(w):
    w.word = True
    below(w, HERE, EXEC, TWO, HERE)
    yield S(lambda: w.rounds(B1), {B1: CTR}, {B1: (CTR, "session")}, ((CTR, "observation"), (CTR, "agent")))
    yield S(lambda: (w.session(B1, "DELIVER"), w.validate(B1)), {B1: CTR}, ran=((CTR, "check"),))


@history(11, "a role naming none disputes the part, the machine issuer answers", word=dict(word=True), no_word=dict(word=False))
def _(w, word):
    w.word = word
    below(w, HERE, EXEC, TWO, HERE)
    yield S(lambda: w.session(B1, "CHALLENGE", reason="pin run T-said"), {B1: CTR})
    yield S(lambda: w.answers(B1, "T-said"), {B1: CTR}, ran=((CTR, "bar"),))


@history(12, "a container role disputes, is lost, and comes back as another kind")
def _(w):
    below(w)
    yield S(lambda: w.session(B1, "CHALLENGE", reason="pin run T-said"), {B1: CTR})
    yield S(lambda: w.lose(TWO), {B1: CTR})
    w.word = True
    yield S(lambda: w.register(TWO, None), {B1: CTR})
    yield S(lambda: w.answers(B1, "T-said"), {B1: CTR}, ran=((CTR, "bar"),))
    yield S(lambda: w.rounds(B1), {B1: CTR}, {B1: (CTR, "session")}, ((CTR, "observation"), (CTR, "agent")))


@history(13, "a role lost while its delivery waits, then back", unregistered=dict(to=None), taken=dict(to="q"))
def _(w, to):
    under(w)
    w.split(W, {N: (EXEC, [pin("C-n")]), M: ("user", [pin("C-m")])})
    yield S(lambda: (w.session(N, "ACCEPT"), w.session(N, "DELIVER")), {N: CTR}, {N: (CTR, "session")})
    yield S(lambda: (w.lose(to=to), w.validate(N)), {N: CTR, W: HOST_}, ran=((CTR, "check"), (CTR, "agent")),
            then=lambda: w.rounds(N) == [] and _refused_by_name(w, N))
    yield S(lambda: (w.accept(M), w.deliver(M), w.validate(M)), {M: HOST_}, {M: (HOST_, "chat")}, ((HOST_, "check"),))
    if to:
        default_agents().unregister(EXEC)
    yield S(lambda: w.register(EXEC), {N: CTR}, then=lambda: X.refuse_lost(w.e, None, N) is None
            and w.e.graph.get_task(TaskId(N)).revisions == 0)


def _refused_by_name(w, tid) -> bool:
    with pytest.raises(PlaceUnavailable, match=f"{EXEC}.*register_agent"):
        SE.unattended_here(w.e, default_agents(), TaskId(tid))
    return True


@history(14, "an offer nobody acted on, its role lost")
def _(w):
    offered(w)
    w.asked(CTR, "start", "")       # …it has run something: a role gone before that leaves one machine again (41)
    yield S(lambda: w.lose(), {N: CTR}, then=lambda: w.rounds(N) == [])
    yield S(lambda: w.time_out(N), {N: CTR})
    yield S(lambda: w.ok("reassign", N, "user") and w.revise(N, pin("C-n2")), {N: CTR}, ran=((CTR, "bar"),))
    yield S(lambda: w.accept(N), {N: HOST_}, {N: (HOST_, "chat")})


def _while_it_makes_its_place(w, then):
    """`then()` runs once inside the first ACCEPT, between its choice of a performer and its landing."""
    place, first = TL.at_a_chats_place, [then]

    def slow(*a, **k):
        if first:
            first.pop()()
        return place(*a, **k)
    w.mp.setattr(TL, "at_a_chats_place", slow)


@history(15, "an ACCEPT retried while the first still makes its place", same=dict(late=EXEC), chat=dict(late="chat"))
def _(w, late):
    offered(w, "user", N, "C-n")
    seen = []

    def meanwhile():
        seen.append(threading_at(w, N))
        w.accept(N, perform=EXEC)
        seen.append(threading_at(w, N))
    _while_it_makes_its_place(w, meanwhile)
    yield S(lambda: w.door("signal", N, "ACCEPT", "user", perform=late), {N: CTR}, {N: (CTR, "chat")},
            then=lambda: seen == [CTR, CTR])
    yield S(lambda: (w.session(N, "DELIVER"), w.validate(N)), {N: CTR}, ran=((CTR, "check"), (CTR, "agent")))


def threading_at(w, tid) -> str:
    """The place another reader sees: asked from a thread of its own, no call's context in it."""
    got = []
    t = threading.Thread(target=lambda: got.append(w.at(tid)))
    t.start(), t.join()
    return got[0]


@history(16, "two overlapping ACCEPTs, the first fails")
def _(w):
    offered(w, "user", N, "C-n")
    place, first = TL.at_a_chats_place, [True]

    def fails(*a, **k):
        return ({"refused": True, "error": "its place could not be made"}, {}) if first and first.pop() else place(*a, **k)
    w.mp.setattr(TL, "at_a_chats_place", fails)
    yield S(lambda: w.door("signal", N, "ACCEPT", "user", perform=EXEC), {N: CTR},
            then=lambda: w.state(N) == State.OFFERED)
    yield S(lambda: w.accept(N, perform=EXEC), {N: CTR}, {N: (CTR, "chat")})


@history(17, "two overlapping ACCEPTs that choose differently", hands_first=dict(first=EXEC, late="chat", at=CTR),
         chat_first=dict(first="chat", late=EXEC, at=HOST_))
def _(w, first, late, at):
    offered(w, "user", N, "C-n")
    _while_it_makes_its_place(w, lambda: w.accept(N, perform=first))
    yield S(lambda: w.door("signal", N, "ACCEPT", "user", perform=late), {N: at}, {N: (at, "chat")})
    yield S(lambda: (w.session(N, "DELIVER") if at == CTR else w.deliver(N), w.validate(N)), {N: at}, ran=((at, "check"),),
            then=lambda: w.rounds(N) == [])


@history(18, "a turn's version lands between a chat's reading and its ACCEPT")
def _(w):
    offered(w, "user", N, "C-n")
    said = {}
    yield S(lambda: (w.ok("signal", N, "CHALLENGE", "user", reason="undecidable"), w.answers(N, "T-v2")), {N: CTR},
            ran=((CTR, "bar"),))
    yield S(lambda: said.update(w.accept(N)), {N: HOST_}, {N: (HOST_, "chat")}, free=("T-v2",),
            then=lambda: said["runs_on_this_machine"] == ["k: `run T-v2`"])


@history(19, "worked by a chat, by hands, by the chat again")
def _(w):
    offered(w, "user", N, "C-n")
    yield S(lambda: (w.accept(N), w.deliver(N), w.validate(N)), {N: HOST_}, {N: (HOST_, "chat")}, ((HOST_, "check"),))
    yield S(lambda: w.revise(N, pin("C-n2")), {N: CTR}, ran=((CTR, "bar"),))
    yield S(lambda: w.accept(N, perform=EXEC), {N: CTR}, {N: (CTR, "chat")})
    yield S(lambda: (w.session(N, "DELIVER"), w.validate(N)), {N: CTR}, ran=((CTR, "check"),))
    yield S(lambda: (w.ok("reassign", N, "user"), w.revise(N, pin("C-n3"))), {N: CTR}, ran=((CTR, "bar"),))
    yield S(lambda: w.accept(N), {N: HOST_}, {N: (HOST_, "chat")}, then=lambda: _unread(w, N))
    yield S(lambda: (w.deliver(N), w.revise(N, pin("C-n4"))), {N: CTR}, ran=((CTR, "bar"),))
    yield S(lambda: w.accept(N), {N: HOST_}, {N: (HOST_, "chat")})


def _unread(w, tid) -> bool:
    """Its container's delivery is named to a session here, checked out into no place."""
    t = w.e.graph.get_task(TaskId(tid))
    here = LocalExecution()
    sha = WS._delivered_last(w.e, t)
    assert ST.made_in_the_volume(w.e, sha) and WS._had(w.e, t, (str(w.repo),), here) is None
    (_, _, why, ref), = WS._unread_of_its_own(w.e, t, str(w.repo), str(w.repo), here)
    return ref == sha and "unattended session" in why


@history(20, "a turn's revision after a chat's consent, the contract repeated")
def _(w):
    offered(w, "user", N, "C-n")
    yield S(lambda: w.accept(N), {N: HOST_}, {N: (HOST_, "chat")})
    yield S(lambda: (w.ok("signal", N, "CHALLENGE", "user", reason="undecidable"), w.answers(N, "T-n")), {N: CTR},
            ran=((CTR, "bar"),))
    yield S(lambda: w.ok("reassign", N, "user"), {N: CTR})
    yield S(lambda: w.accept(N), {N: HOST_}, {N: (HOST_, "chat")}, free=("T-n",))


@history(21, "from role to role to person, an ASSIGN in the middle of each")
def _(w):
    offered(w, EXEC, N, "C-n")
    yield S(lambda: (w.session(N, "ACCEPT"), w.session(N, "DELIVER")), {N: CTR}, {N: (CTR, "session")})
    yield S(lambda: w.ok("reassign", N, TWO), {N: CTR})
    yield S(lambda: w.lose(TWO), {N: CTR}, then=lambda: w.rounds(N) == [])
    yield S(lambda: (w.revise(N, pin("C-n2")), w.revise(N, pin("C-n3"))), {N: CTR}, ran=((CTR, "bar"), (CTR, "bar")))
    yield S(lambda: w.ok("reassign", N, "user"), {N: CTR})
    yield S(lambda: w.accept(N), {N: HOST_}, {N: (HOST_, "chat")})


@history(22, "a performed node revised while its session runs")
def _(w):
    offered(w, "user", N, "C-n")
    yield S(lambda: w.accept(N, perform=EXEC), {N: CTR}, {N: (CTR, "chat")})
    t, git, said = w.e.graph.get_task(TaskId(N)), [], []
    place = R.SessionPlace(w.e, N, "user", ("b", "p", "g"), generation_of_task(t))
    yield S(lambda: w.revise(N, pin("C-n2")), {N: CTR}, ran=((CTR, "bar"),))

    def closes():
        w.mp.setattr(R.W, "commit_all", lambda *a, execution=None, **k: git.append(w.where(execution)) or ("t", "c"))
        assert R.SYSTEM_TOOLS["signal"](w.e, N, "DELIVER", "user", result="x", _place=place).get("refused")
        place.put_by(said.append)
    yield S(closes, {N: CTR}, then=lambda: git == [CTR] and not w.e.parking.is_execution_parked(w.e.graph.get_task(TaskId(N))))


def _reviewed_with_findings(w):
    """Every review from here on leaves a finding its author answers."""
    w.mp.setenv("GFSO_L2_GATE", "1")

    def checker(model=None, execution=None):
        w.asked(w.where(execution) if execution is not None else HOST_, "model", "a review")
        return Checker("insufficient", names=("g",))
    w.mp.setattr(TL, "llm_factory", checker)


def _answered(w, root):
    for key in w.e.open_l2_findings(TaskId(root), draft=True) or ():
        w.ok("dispute_finding", root, key, "contact decides it: the parts are small", draft=True)


def _kept_with_findings(w, root, crits, parts):
    """An authoring asked at a door, kept: its review leaves findings its author answers."""
    _reviewed_with_findings(w)
    out = w.authored(root, crits, parts)
    assert out.get("held") or out.get("kept"), out
    _answered(w, root)


@history(23, "a turn's split held on a standing node is landed later", by_the_chat=dict(sweep=False), by_the_sweep=dict(sweep=True))
def _(w, sweep):
    under(w, EXEC)

    def held():
        _reviewed_with_findings(w)
        kids = [{"task_id": i, "covers": ["g"], "assignee": "user", "spec": {"description": i, "criteria": [crit("k", pin(m))]}}
                for i, m in ((N, "T-n"), (M, "T-m"))]
        with w.turn(), system_decides():
            assert I._decompose_errors(w.e, w.e.graph.get_task(TaskId(W)), kids, w.verbs, accepted_risks=REGISTER, agent="user")
        w.door("review_decomposition", W, draft=True)
        _answered(w, W)
        assert w.e.graph.get_task(TaskId(N)) is None and w.e.draft(TaskId(W)) is not None
    yield S(held, {W: HOST_}, ran=((CTR, "bar"),))
    yield S(lambda: w.lose(), {W: HOST_})
    yield S(lambda: (w.e.land_a_draft(TaskId(W)), w.e.wait_idle()) if sweep else w.ok("auto_decompose", root_id=W, land=True),
            {W: HOST_, N: CTR, M: CTR}, ran=() if sweep else ((CTR, "bar"),))
    yield S(lambda: w.accept(N), {N: HOST_, M: CTR}, free=("T-n",))


@history(23, "a draft authored in the container is landed later from a chat")
def _(w):
    posed(w)
    out = {}
    yield S(lambda: _kept_with_findings(w, W, [crit("g", pin("T-r"))], {"n": [pin("T-n")], "m": [pin("T-m")]}), {W: CTR},
            ran=((CTR, "model"), (CTR, "bar")))
    # …no ACCEPT names the container yet: its first start did, and a turn still runs there
    yield S(lambda: w.lose(), {W: CTR}, then=lambda: X.before_consent(w.e)["execution"] == "default")
    yield S(lambda: out.update(w.door("auto_decompose", root_id=W, land=True)), {W: CTR, N: CTR}, then=lambda: _waits_for_him(w, out))
    yield S(lambda: w.accept(W), {W: HOST_, N: CTR}, {W: (HOST_, "chat")}, free=("T-r",))
    yield S(lambda: w.accept(N), {N: HOST_}, free=("T-n",))


@history(24, "a plan file a turn wrote is edited by hand and given its go")
def _(w):
    posed(w)
    held = {}

    def plan():
        w.now.plan = {"name": "g", "add_root_criteria": [crit("g", pin("T-r"), pin("T-r2"))], "add_accepted_risks": REGISTER,
                  "denial": {"p": 0.1, "justification": "f"}}
        held.update(w.door("plan", "the goal", model="m"))
        w.now.plan = None
        assert held.get("path"), held
    yield S(plan, {W: CTR}, ran=((CTR, "model"),))
    yield S(lambda: held.update(text=open(held["path"], encoding="utf-8").read().replace("run T-r2", "run C-r2")), {W: CTR})
    yield S(lambda: held.update(w.ok("auto_decompose", plan=held["text"], root_id=W)), {W: CTR}, ran=((CTR, "bar"),),
            then=lambda: _waits_for_him(w, held))
    yield S(lambda: w.accept(W), {W: HOST_}, {W: (HOST_, "chat")}, free=("T-r",))


@history(25, "a draft written before the project had a container", bare=dict(witness=False), witness=dict(witness=True))
def _(w, witness):
    held = {}
    w.goal()                # …its home settled: a container registered before a first goal would be it

    def plan():
        w.now.plan = {"name": "g", "add_root_criteria": [crit("g", {**pin("C-r"), "mutation": ""})], "add_accepted_risks": REGISTER,
                  "denial": {"p": 0.1, "justification": "f"}}
        held.update(w.door("plan", "the goal", model="m"))
        w.now.plan = None
    yield S(plan, ran=((HOST_, "model"),))
    yield S(lambda: w.register())
    if witness:
        w.mp.setattr(Model, "complete_structured", lambda s, system, user, schema: w.asked(s.where, "model", user) or {
            "mutations": [{"node": "root", "criterion": "g", "command": "run C-r", "mutation": "break T-w"}]})
    else:
        held["path"] = open(held["path"], encoding="utf-8").read().replace('command = "run C-r"', 'command = "run C-r"\nmutation = "break C-r"')
    out = {}
    yield S(lambda: out.update(w.ok("auto_decompose", plan=held["path"], root_id=W)), {W: CTR}, ran=((CTR, "bar"),),
            then=lambda: _waits_for_him(w, out))
    yield S(lambda: w.accept(W), {W: HOST_}, {W: (HOST_, "chat")}, free=("T-w",))


@history(26, "a re-plan of a host whole whose part was blocked from the container")
def _(w):
    offered(w)
    yield S(lambda: (w.session(N, "ACCEPT"), w.session(N, "BLOCK", reason="run T-said shows why")), {N: CTR}, {N: (CTR, "session")})
    yield S(lambda: w.authored(W, [], {"m": [pin("T-m")]}, patch={"update_subtasks": [
        {"id": "n", "name": "n", "description": "n again", "criteria": [crit("k", pin("T-n"))]}]}),
        {W: HOST_, N: CTR, M: CTR}, ran=((CTR, "model"), (CTR, "bar")))
    yield S(lambda: (w.accept(M), w.deliver(M), w.validate(M)), {M: HOST_}, {M: (HOST_, "chat")}, ((HOST_, "check"),), free=("T-m",))
    yield S(lambda: (w.session(N, "ACCEPT"), w.session(N, "DELIVER"), w.validate(N), w.passes(N), w.passes(M)), {N: CTR},
            ran=((CTR, "check"),))
    yield S(lambda: (w.deliver(W), w.validate(W)), {W: HOST_},
            then=lambda: {(a, t) for a, k, t in w.ran if k == "check"} >= {(HOST_, "run T-m"), (CTR, "run T-n"), (HOST_, "run C-w")})


@history(27, "…the turn re-authoring the whole's own criteria")
def _(w):
    offered(w)
    out = {}
    yield S(lambda: (w.session(N, "ACCEPT"), w.session(N, "BLOCK", reason="run T-said shows why")), {N: CTR})
    yield S(lambda: out.update(w.authored(W, [crit("g2", pin("T-w2"))], {"m": [pin("T-m")]})), {W: CTR, N: CTR},
            ran=((CTR, "bar"),), then=lambda: _waits_for_him(w, out, before=1))
    yield S(lambda: w.accept(W), {W: HOST_}, {W: (HOST_, "chat")}, free=("T-w2",))


@history(28, "a goal planned by the system for a self-assigned person")
def _(w):
    posed(w)
    out = {}
    yield S(lambda: out.update(w.authored(W, [crit("g", pin("T-r"))])), {W: CTR}, ran=((CTR, "model"), (CTR, "bar")),
            then=lambda: _waits_for_him(w, out))
    yield S(lambda: w.accept(W), {W: HOST_}, {W: (HOST_, "chat")}, free=("T-r",))


@history(29, "a goal the chat wrote whole, its go given by him")
def _(w):
    posed(w)
    whole = {"name": "g", "root_criteria": [crit("g", pin("C-r"))], "subtasks": [], "mappings": [], "deps": [],
             "accepted_risks": REGISTER, "scope": []}
    out = {}
    yield S(lambda: out.update(w.ok("auto_decompose", request="the goal", spec=whole, root_id=W)), {W: CTR}, ran=((CTR, "bar"),),
            then=lambda: _waits_for_him(w, out))
    yield S(lambda: w.accept(W), {W: HOST_}, {W: (HOST_, "chat")})


@history(30, "a turn answers a chat's dispute under a container whole")
def _(w):
    below(w, "user", holder="user")
    yield S(lambda: w.accept(B1), {B1: HOST_}, {B1: (HOST_, "chat")}, free=("T-split",))
    yield S(lambda: w.ok("signal", B1, "CHALLENGE", "user", reason="undecidable"), {B1: HOST_})
    copied, here = [], contextlib.contextmanager(lambda *a, **k: iter([str(w.tmp / "copy")]))

    def answer():
        w.mp.setattr(I, "standing", lambda e, tid, place, *a: copied.append(("read", w.where(a[0]) if a else HOST_)) or ("t", "c", None))
        w.mp.setattr(I, "snapshot", lambda src, at, ex, **k: copied.append(("copied", w.where(ex))) or here())
        w.mp.setattr(I, "validated_at", lambda copy, *a: str(copy))
        w.mp.setattr(I, "materialize_inputs", lambda *a: {})
        w.mp.setattr(World, "report", lambda s, packet: json.dumps(s.now.answer))
        w.answers(B1, "T-said", where=str(w.repo))
    yield S(answer, {B1: CTR}, ran=((CTR, "agent"), (CTR, "bar")),
            then=lambda: ("read", HOST_) in copied and ("copied", CTR) in copied
            and not any(str(w.repo) in t for a, k, t in w.ran if k == "agent"))
    yield S(lambda: w.accept(B1), {B1: HOST_}, free=("T-said",))


@history(31, "a machine executor's whole is accepted and blocked by the system")
def _(w):
    offered(w, EXEC, B, "C-b")
    yield S(lambda: (I.block_up(w.e, w.e.graph.get_task(TaskId(B)), "its input is missing"), w.e.wait_idle()), {B: CTR},
            {B: (CTR, "system")})
    yield S(lambda: w.lose(), {B: CTR})
    yield S(lambda: (w.ok("reassign", B, "user"), w.revise(B, pin("C-b2"))), {B: CTR}, ran=((CTR, "bar"),))


@history(32, "an offer times out and its issuer revises it with a check")
def _(w):
    offered(w, "bob", N, "C-n")
    yield S(lambda: w.time_out(N), {N: CTR})
    yield S(lambda: w.revise(N, pin("C-n2")), {N: CTR}, ran=((CTR, "bar"),))
    yield S(lambda: w.ok("signal", N, "ACCEPT", "bob"), {N: HOST_}, {N: (HOST_, "chat")})


@history(33, "an offer a turn wrote times out and is revised by a chat")
def _(w):
    under(w)
    w.split(W, {N: ("user", [pin("T-n")])}, turn=True)
    yield S(lambda: w.time_out(N), {N: CTR})
    yield S(lambda: w.revise(N, pin("C-n2")), {N: CTR}, ran=((CTR, "bar"),))
    yield S(lambda: w.accept(N), {N: HOST_}, {N: (HOST_, "chat")})


@history(34, "a cancelled whole and a crash in the middle of a split", turn=dict(turn=True), chat=dict(turn=False))
def _(w, turn):
    under(w)
    mark = "T-" if turn else "C-"
    w.split(W, {N: ("user", [pin(mark + "n")]), M: ("user", [pin(mark + "m")])}, turn=turn)

    def crashed():
        """M created, its landing lost: the node IDLE, its ASSIGN on no log."""
        log = w.e._audit
        log._entries[:] = [x for x in log._entries if str(x.task_id) != M]
        log._by_task.pop(M), log._places.clear()
        for i, x in enumerate(log._entries):
            log._places.setdefault(str(x.task_id), []).append(i)
        w.e.graph.update_task(TaskId(M), state=State.IDLE)
        w.e._recover_orphans()
        w.e.wait_idle()
    yield S(crashed, {M: CTR}, then=lambda: w.state(M) == State.OFFERED and not w.accepts(M))
    yield S(lambda: w.ok("signal", W, "CANCEL", "user", reason="no more"), {N: CTR, M: CTR})


@history(35, "an ACCEPT whose row says no place, made after the container")
def _(w):
    offered(w, "user", N, "C-n")
    w.asked(CTR, "start", "")
    yield S(lambda: (w.e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId(N), source=AgentId("user"))),
                     w.e.wait_idle()), {N: CTR, W: HOST_}, then=lambda: w.state(N) == State.EXECUTING and w.accepts(N)[-1].ran is None)
    yield S(lambda: (w.deliver(N), w.validate(N)), {N: CTR}, ran=((CTR, "check"),))
    yield S(lambda: w.revise(N, pin("C-n2")), {N: CTR}, ran=((CTR, "bar"),))
    yield S(lambda: w.accept(N), {N: HOST_}, {N: (HOST_, "chat")})


@history(36, "the subtree's own command at the root's validation", up=dict(down=False), down=dict(down=True))
def _(w, down):
    below(w)
    yield S(lambda: (w.session(B1, "ACCEPT"), w.session(B1, "DELIVER"), w.validate(B1), w.passes(B1),
                     w.session(B, "DELIVER"), w.validate(B), w.passes(B)), {B1: CTR, B: CTR}, ran=((CTR, "check"),),
            then=lambda: w.e.graph.get_state(TaskId(B)) == State.DONE)
    w.ran.clear()
    out = {}

    def delivered():
        w.down = down
        w.deliver(W)
        out.update(w.validate(W))
    yield S(delivered, {W: HOST_}, ran=((HOST_, "check"), (HOST_, "agent")),
            then=lambda: _root_read(w, out, down))


def _root_read(w, out, down) -> bool:
    ran = {(a, t) for a, k, t in w.ran if k == "check"}
    packet, = [t for a, k, t in w.ran if (a, k) == (HOST_, "agent")]
    assert (HOST_, "run C-w") in ran and not {t for a, t in ran if a == HOST_} & {"run C-b", "run T-split"}, ran
    assert ((CTR, "run T-split") in ran) != down and not [x for x in ("T-split", "C-b", "T-inside", B) if x in packet], packet
    assert out["verdict"] == (None if down else "PASS"), out
    return ("not run, undecided" in packet) == down


@history(37, "a check in words written in the container", held=dict(holds=True), not_held=dict(holds=False))
def _(w, holds):
    under(w)
    w.split(W, {N: (EXEC, [words("T-read")])}, turn=True)
    yield S(lambda: (w.session(N, "ACCEPT"), w.session(N, "DELIVER"), w.validate(N), w.passes(N)), {N: CTR}, ran=((CTR, "agent"),))
    w.ran.clear()
    w.words_hold = holds
    out = {}
    yield S(lambda: (w.deliver(W), out.update(w.validate(W))), {W: HOST_}, ran=((CTR, "agent"), (HOST_, "agent")),
            then=lambda: _words_read(w, out, holds))


def _words_read(w, out, holds) -> bool:
    theirs, = [t for a, k, t in w.ran if (a, k) == (CTR, "agent")]
    packet, = [t for a, k, t in w.ran if (a, k) == (HOST_, "agent")]
    assert "T-read" in theirs and "T-read" not in packet and "T-inside" not in packet, packet
    assert ("NOT HELD" in packet) == (not holds) and out["verdict"] == ("PASS" if holds else "FAIL"), out
    return True


@history(38, "one scope whose members were consented to apart", consented=dict(row=False), offered=dict(row=True))
def _(w, row):
    under(w)
    w.split(W, {N: ("user", [pin("C-n")])})
    for n in (W, N):
        w.e.record_session_fit(TaskId(n), "s", True)
    t = lambda i: w.e.graph.get_task(TaskId(i))
    alike = lambda: LOOP and VAL.performed_alike(w.e.graph, t(N), t(W))
    assert not alike(), "an offered member is the container's, its whole accepted here"
    yield S((lambda: (w.ok("signal", N, "CHALLENGE", "user", reason="undecidable"), w.answers(N, "T-n"))) if row else
            (lambda: w.accept(N, perform=EXEC)), {W: HOST_, N: CTR}, then=lambda: not alike()
            and WS.session_scope(w.e, default_agents(), t(N)) is None)
    yield S(lambda: (w.ok("reassign", N, "user"), w.accept(N)), {W: HOST_, N: HOST_}, free=("T-n",), then=alike)


@history(39, "a container's commit is no ground of a host place")
def _(w):
    offered(w, "user", N, "C-n")
    w.accept(N, perform=EXEC)
    yield S(lambda: w.session(N, "DELIVER"), {N: CTR})
    yield S(lambda: (w.ok("reassign", N, "user"), w.accept(N)), {N: HOST_}, {N: (HOST_, "chat")},
            then=lambda: _unread(w, N) and not (w.repo / f"{N}.txt").exists())


@history(40, "a host role's consent from before the container, then a container part")
def _(w):
    w.word = True
    w.register(HERE, None)
    w.goal(who=HERE)
    w.session(W, "ACCEPT")
    said = {}
    yield S(lambda: said.update(w.register(EXEC)), {W: HOST_}, then=lambda: said["held_on_this_host"] == [W]
            and "waits for its issuer's re-issue" in said["where_work_runs"])
    yield S(lambda: _no_session_here(w, W), {W: HOST_})
    yield S(lambda: (w.split(W, {N: (EXEC, [pin("T-n")])}, by=HERE, turn=True), w.session(N, "ACCEPT"), w.session(N, "DELIVER"),
                     w.validate(N), w.passes(N)), {N: CTR, W: HOST_}, ran=((CTR, "check"),))

    yield S(lambda: _no_session_here(w, W), {W: HOST_})
    yield S(lambda: _handed(w, W, HERE), {W: CTR})
    yield S(lambda: w.session(W, "ACCEPT"), {W: CTR}, {W: (CTR, "session")},
            then=lambda: SE.unattended_here(w.e, default_agents(), TaskId(W)) is None)


def _no_session_here(w, tid):
    with pytest.raises(HeldForItsIssuer, match=f"no session of {tid} starts on this host.*re-issues it"):
        SE.unattended_here(w.e, default_agents(), TaskId(tid))


@history(41, "a container executor registered and removed before anything started")
def _(w):
    under(w, EXEC)
    yield S(lambda: None, {W: HOST_})
    yield S(lambda: w.lose(), {W: HOST_}, then=lambda: X.container_at(w.e) is None)
    yield S(lambda: w.authored(W, [crit("g", pin("C-w"))], {"m": [pin("C-m")], "p": [pin("C-p")]}), {W: HOST_, M: HOST_}, ran=((HOST_, "model"), (HOST_, "bar")),
            then=lambda: not [x for x in w.ran if x[0] == CTR])


def numbered(*numbers) -> list:
    """The names of the histories of `numbers`, each with its repeats."""
    return [n for n in HISTORIES if int(n.split()[0].split(".")[0]) in numbers]


def drive(w, name) -> None:
    """The history `name`, every line of its table asserted after its move."""
    fn, kw, _ = HISTORIES[name]
    for i, s in enumerate(fn(w, **kw), 1):
        was = len(w.ran)
        s.do()
        w.free |= set(s.free)
        assert {n: w.at(n) for n in s.at} == s.at, f"move {i}: the places"
        got = [(a, k) for a, k, _ in w.ran[min(was, len(w.ran)):]]
        assert all(got.count(x) >= s.ran.count(x) for x in s.ran), f"move {i}: ran {got}"
        assert not [x for x in got if x == (HOST_, "bar") and (CTR, "bar") in s.ran], f"move {i}: barred here"
        for n, (where, by) in s.row.items():
            ran = w.accepts(n)[-1].ran
            assert ran and ("default" if where == CTR else None, by) == (ran["execution"], ran["by"]), f"move {i}: {n}'s ACCEPT says {ran}"
        assert s.then is None or s.then() is not False, f"move {i}: {name}"
        assert w.of_the_containers_here() == [], f"move {i}: the container's, on this host"
