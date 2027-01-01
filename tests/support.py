"""The suite's construction kit — one owner for the objects the tests keep building by hand.

Fifty-four test bodies built an `Engine` themselves, in five drifting spellings of the same three
decisions (which storage, whether signals are validated, how often the monitor wakes). That is the
off-diagonal element the FORM ratchet counts as `T1_engine_built_by_hand`: a constructor argument
that gains a meaning — as `state_timeout` and `runner` both did — has to be found in fifty-four
places, and the ones that are only *nearly* the same are exactly where a test stops testing what its
name says. The same happened to the Spec builder: `_spec` existed six times with four signatures.

The defaults here are the ENGINE's own defaults, deliberately: this module owns the *spelling* of
construction, not the policy of any test. A test that wants a non-default engine still says so, and
now says so in one vocabulary.
"""
from __future__ import annotations

import ast
import dataclasses
import json
import re
import subprocess
import tarfile
import threading
import time
import sysconfig
import pytest
from pathlib import Path
from typing import Optional

import gfso.adapters.execution as E
from gfso.adapters import clock
import gfso.engine.loop as loop
import gfso.adapters.hostrepo as H
from gfso import issuer
from gfso.adapters.agents.human import HumanAgent
from gfso.adapters.llm import credentials
from gfso.adapters.storage.memory import MemoryStorage
from gfso.core.types.ports import ClockPort, RunnerPort, StoragePort
from gfso.critic.runner import WORDS_MARK
from gfso import tools as T
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import TaskId, AgentId, Probe, AcceptedRiskItem, Criteria, Predictability, Register, Spec
from gfso.engine import Engine
from gfso.derivations import deriving_at
from gfso.roster import default_agents
from gfso.core.graph.model import consent_in_force, consented_version, generation_of_task, perform_key
from gfso.reports import RUNNING, SessionCalls, SessionPlace
from types import SimpleNamespace

#: What a decomposition declares it knowingly does not cover. Every split the engine admits carries a register
#: with each entry's estimate and its own denial by S (STD-1, CHECK-4, §9.5), so the suite carries one rather than
#: inventing it per file: `REGISTER` in the written form the doors take, `REGISTER_ITEMS` as the engine holds it.
UNMODELLED_FAULT = AcceptedRiskItem("an unmodelled environment fault", Predictability.EXTRAORDINARY,
                                    "no precedent in this environment", "one occurs", 0.01,
                                    "the run stops and is resumed")
DENIAL = AcceptedRiskItem.denial_of(0.1, "the suite's stated estimate for a fixture split")
REGISTER_ITEMS = (UNMODELLED_FAULT, DENIAL)
REGISTER = [n.to_dict() for n in REGISTER_ITEMS]
#: the same register as the split's own carrier, for the engine's admission (`decompose_task(register=…)`)
REGISTER_SPLIT = Register(REGISTER_ITEMS)
DENIAL_ENTRY = DENIAL.to_dict()


def declare(e, producer: str, consumer: str, **kw) -> dict:
    """`add_dependency` as the consumer's issuer makes it (§11.5) — a fixture staging an edge in a split another party
    holds (an AUTO executor, a delegate) stages that holder's act, not the person's."""
    return T.add_dependency(e, producer, consumer, agent=str(e.graph.issuer_of(TaskId(consumer))), **kw)


def undeclare(e, producer: str, consumer: str) -> dict:
    """`remove_dependency` as the consumer's issuer makes it."""
    return T.remove_dependency(e, producer, consumer, agent=str(e.graph.issuer_of(TaskId(consumer))))


def dep_edges(e) -> list[dict]:
    """The Dep edges as `get_graph(deps=true)` answers them."""
    return T.get_graph(e, deps=True)["deps"]


def first_step(e, root_id: Optional[str] = None, actor: Optional[str] = None, verb=T.next_steps) -> dict:
    """The frontier's first step as `next_steps` answers it, or its answer where no step stands."""
    out = verb(e, root_id, actor)
    return {"complete": False, **out["steps"][0]} if out.get("steps") else out


def head_step(e, root_id=None) -> dict:
    """The engine frontier's own first step (`Engine.next_steps`), or its answer where no step stands."""
    return first_step(e, root_id, verb=lambda e, r, _: e.next_steps(TaskId(r) if isinstance(r, str) else r))


def a_repository(base: Path) -> Path:
    """`base` made the top of a git repository with a commit: the only base a container carries in (`hostrepo.carried_in`)."""
    base.mkdir(parents=True, exist_ok=True)
    for a in (["init", "-q"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "start"]):
        subprocess.run(["git", "-C", str(base), *a], check=True, capture_output=True)
    return base


def committed(place) -> tuple:
    """(tree, commit, None) of everything in `place` committed — a git of its own made where it has none —: what a
    DELIVER records (`_recorded`), and what every validator reads by its id: a directory is never validated as it stands."""
    git = lambda *a: subprocess.run(["git", "-C", str(place), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                                    check=True, capture_output=True, text=True).stdout.strip()
    if not (Path(place) / ".git").exists():
        git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "--allow-empty", "-m", "delivery")
    return git("rev-parse", "HEAD^{tree}"), git("rev-parse", "HEAD"), None


def a_place(place) -> str:
    """`place` as a reader by id reads it — what stands there committed (`committed`) — named as a contact names it."""
    committed(place)
    return str(place)


def carry_nothing_in(monkeypatch) -> None:
    """For a fake of the docker client, whose host git is no git: an empty bundle carried in (`hostrepo.carried_in`), and no base
    refused for what that git cannot say (`_refused_over` keeps its own record's refusal)."""
    def carried(base, project, d):
        tarfile.open(d / "in.tar", "w").close()
        return "c0ffee", d / "in.tar", []
    monkeypatch.setattr(H, "carried_in", carried)
    monkeypatch.setattr(E, "_refused_over", E.held_as_tree)


def imports_of(py: Path, repo: Path) -> list:
    """Every import a file makes, RESOLVED: (line, module, name). `from gfso import tools` is ("gfso", "tools"),
    `from .loop import x` inside `gfso/engine` is ("gfso.engine.loop", "x"), `import a.b` is ("a.b", None). Read as
    written, a relative import did not start with `gfso` and `from gfso import X` reduced to `gfso`: the layer gate, the
    core dist's closure and the private-import ratchet were each blind to both (D-F17) — one reading for all three."""
    package = py.relative_to(repo).with_suffix("").parts[:-1]   # a module's own package; an __init__'s is its directory
    out = []
    for n in ast.walk(ast.parse(py.read_text(encoding="utf-8-sig"))):
        if isinstance(n, ast.Import):
            out += [(n.lineno, a.name, None) for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            base = ".".join(package[:len(package) - n.level + 1]) if n.level else ""
            out += [(n.lineno, ".".join(x for x in (base, n.module or "") if x), a.name) for a in n.names]
    return out


def module_reached(repo: Path, module: str, name: Optional[str]) -> str:
    """The module an import reaches: `module.name` where that name is itself a module or package of `module`."""
    sub = repo / module.replace(".", "/") / (name or "")
    return f"{module}.{name}" if name and (sub.with_suffix(".py").exists() or sub.is_dir()) else module


def hold_a_credential(monkeypatch, root: Path) -> None:
    """The Claude provider's one place, under `root`, holding the credential a test's calls run on: with none in force
    no call runs (`headless._in_force`), so a test of what a call does gives it one — never in the suite's shared home."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(root / "data"))
    credentials.put("claude", "token", "t-held", name="held")


def issuer_sweep(*args, **kw) -> list:
    """`answer_open_questions` with every issuer turn it started waited out. A turn cut at a 5 s bound left its ledger
    unwritten under a loaded suite: the next sweep asked the same question again and the counts went off (51 of 72)."""
    before = set(threading.enumerate())
    started = issuer.answer_open_questions(*args, **kw)
    for th in set(threading.enumerate()) - before:
        if th.name.endswith("(_run)"):          # the turn's own thread; another test's leftovers are not ours to wait
            th.join(120)
            assert not th.is_alive(), "an issuer turn did not end"
    return started


def until(pred, within: float = 60.0, every: float = 0.02):
    """`pred()` once it is truthy, or its last value at `within` seconds: the caller asserts what it waited on.

    A test of a sixteen-wide suite waits on the state it asserts, never a fixed sleep: a loaded machine outlasts any
    sleep, while the bound here only ends a wait that will never succeed."""
    end = time.monotonic() + within
    while not (got := pred()) and time.monotonic() < end:
        time.sleep(every)
    return got


def held_clock(monkeypatch, module) -> list:
    """`module`'s `time.monotonic()` reading `at[0]`, held there until the test moves it; its other `time` names the real
    ones. A wait the module measures passes only when the test says its seconds passed, never by a loaded machine's."""
    at = [time.monotonic()]
    monkeypatch.setattr(module, "time", type("Held", (), {"monotonic": staticmethod(lambda: at[0]),
                                                          "__getattr__": lambda _s, n: getattr(time, n)})())
    return at


def held_monotonic(monkeypatch, module) -> float:
    """`module`'s `time.monotonic()` held at one reading: a wait it sets is read back as the very seconds it set, not
    those less whatever a loaded machine spent before the read."""
    return held_clock(monkeypatch, module)[0]


def held_awake(monkeypatch) -> list:
    """The machine's running time (`clock.awake`), every cap's clock, reading `at[0]`, held there until the test moves
    it: a wait a cap sets passes only when the test says the machine ran its seconds."""
    at = [clock.awake()]
    monkeypatch.setattr(clock, "awake", lambda: at[0])
    return at


def reached(e, tid: str, state: str, within: float = 60.0) -> bool:
    """`tid` is in `state` within `within` seconds — a wait on the state asserted, never on a fixed sleep."""
    return until(lambda: getattr(e.graph.get_state(TaskId(tid)), "name", None) == state, within)


def written(verb, *a, **kw) -> dict:
    """A plan verb's written answer: it answers `{writing}` at once, and its same call again the plan once written."""
    while "writing" in (out := verb(*a, **kw)):
        time.sleep(0.01)
    return out


def carried_by_the_system(engine: Engine) -> Engine:
    """A project the system's roles carry, where a refused account, a limit or a dead place stops it (a graph people
    hold alone is not stopped) — the premise set as the engine's own readings (`Engine.a_machine_holds`, its stops' question, and
    `Engine.system_carries_work`, its clock's), which read the kind of the parties holding live nodes, never a mode record
    (docs/notes/MODE_ON_THE_NODE.md step 6)."""
    engine.a_machine_holds = engine.system_carries_work = lambda: True
    return engine


def performed_by(e, tid, hands) -> None:
    """`tid`'s version performed by the sessions of `hands` (None: in its holder's chat), as a project from before the place
    was the ACCEPT's own row records it — and as that row says where a consent stands."""
    t = e.graph.get_task(TaskId(str(tid)))
    if (row := consent_in_force(e.graph, t)[1]) is not None and row.ran is not None:
        row.ran["hands"] = hands
    e.graph.store_setting(perform_key(t.id), json.dumps({"hands": hands, "on": consented_version(t)}))


def make_engine(
    storage: Optional[StoragePort] = None,
    *,
    agents=None,
    llm=None,
    check_interval: float = 10.0,
    validate_signals: bool = True,
    critique_log_path: Optional[str] = None,
    state_timeout: Optional[float] = None,
    clock: Optional[ClockPort] = None,
    runner: Optional[RunnerPort] = None,
) -> Engine:
    """An engine over in-memory storage and a human agent port, unless told otherwise.

    `storage=None` means MemoryStorage and `agents=None` means HumanAgent: each is what a test
    overrides when the test is ABOUT that port — persistence, or an agent that answers by itself —
    and passing them everywhere else only hid which tests those were.
    """
    return Engine(
        storage if storage is not None else MemoryStorage(),
        agents if agents is not None else HumanAgent(),
        llm=llm,
        check_interval=check_interval,
        validate_signals=validate_signals,
        critique_log_path=critique_log_path,
        state_timeout=state_timeout,
        clock=clock,
        runner=runner,
    )


def pinned(name: str) -> tuple:
    """The procedure a criterion of this name pins — the scaffolding twin of a real contract's.

    Every criterion the product accepts must say what will be run to decide it (A1, §2); a test
    fixture whose criteria pin nothing is not a smaller contract, it is the pre-fix one, and it
    would quietly exempt the suite from the rule the suite exists to hold.
    """
    return (Probe(f"{name} holds", f"check {name}", "it holds"),)


#: the `mutation` under which the scaffold's `check` program fails (conftest: over a tree holding `check-broken`): its
#: witness, since over any base it holds before any work, and a check shown nothing to fail is refused at the go (§1.3)
BREAKS = "touch check-broken"


def criterion(name: str, description: str = "", mutation: str = BREAKS, **kw) -> dict:
    """A criterion as a door receives it, procedure and its witness included. For tests that post raw dicts."""
    return {"name": name, "description": description or f"{name} description",
            "check": [{"behaviour": p.behaviour, "command": p.command, "expect": p.expect,
                       **({"mutation": mutation} if mutation else {})} for p in pinned(name)], **kw}


def derivations(*names: str, prints: str = "it holds") -> list[dict]:
    """A writer's `derivations` of the scaffold pins `names` (`engine.blind`): the scaffold's `check` prints «it holds»
    over the base, so a derivation writing down what the pin expects (`prints`) shows it without the work."""
    return [{"criterion": n, "probe": f"check {n}", "derived_by": f"echo '{prints}'"} for n in names]


def derived(e, node: str, *names: str, prints: str = "it holds"):
    """An act re-pinning the scaffold pins `names` on `node` once its work stands, as a party's door carries it."""
    return deriving_at(e, TaskId(node), derivations(*names, prints=prints))


def spec(description: str = "goal", *criteria: str, risks: bool = True) -> Spec:
    """A contract with one decidable criterion per name given, and the standard risk register.

    `risks=False` builds the register-less spec the CHECK-4 tests need — the one shape that must
    stay expressible, since a missing register is a defect the suite has to be able to construct.
    """
    return Spec(
        description=description,
        criteria=tuple(Criteria(c, f"{c} description", check=pinned(c))
                       for c in (criteria or ("c1",))),
        accepted_risks=REGISTER_ITEMS if risks else (),
    )


def reviewer_passes(engine, task_id, reviewer: str = "reviewer") -> None:
    """Record an honest reviewer PASS: one observation line per criterion the node actually has.

    Scaffolding, not a subject — a great many tests need a node past its seam before they can look
    at what they are really about (REOPEN, the FM-1 repair, the D6 gate). They used to reach for
    `record_reviewer_verdict(id, "PASS", [], "reviewer")`, whose empty observation set is precisely
    the evidence-free PASS the engine now refuses (§2.3: a conjunct nobody spoke to is ⊥, and ⊥
    does not carry a pass). Written once and reading the criteria off the node, so the scaffolding
    cannot drift away from a contract a test changes. At a seam the person issues no hand record stands for the
    validator's observation, so there the scaffolding is the validator's record (`instrument_passes`).
    """
    if engine.persons_seam(task_id):
        instrument_passes(engine, TaskId(str(task_id)), validator=reviewer)
        return
    task = engine.graph.get_task(task_id)
    engine.record_reviewer_verdict(
        task_id, "PASS", [], reviewer,
        observed={c.name: {"note": f"checked `{c.name}` by hand against the delivery: it holds",
                           "ran": [p.command for p in procedure_under(engine, task_id, c)]}
                  for c in task.spec.criteria})


def procedure_under(engine, task_id, c) -> list:
    """The pinned probes a validation of the node runs under criterion `c`: its own, and those of the DONE parts
    mapped to it — a part's PASS was on its own delivery, and the whole's may have rewritten it."""
    return list(c.check or ()) + [p for pc in engine.parts_procedure(task_id).get(c.name, ()) for p in pc.check]


def parts_held(engine, task_id, criterion: str) -> list:
    """The DONE parts' pinned probes under `criterion`, reported holding, as the packet hands them — what shows every
    child passing on the delivered result (the q_D pattern a refused re-delivery rests on)."""
    return [{"id": probe_id(pc.name, p), "behaviour": p.behaviour, "command": p.command, "expect": p.expect,
             "held": True}
            for pc in engine.parts_procedure(TaskId(str(task_id))).get(criterion, ()) for p in (pc.check or ())]


def instrument_passes(engine, task_id, validator: str = "validate_result", **kw) -> dict:
    """Record an instrument PASS that speaks to every criterion — the engine-level twin of
    `reviewer_passes`, for the many tests that need a node validated before they can look at what they
    are about. Written once and reading the contract off the node, so it cannot fall behind a test
    that changes the criteria."""
    task = engine.graph.get_task(task_id)
    return engine.record_exec_verdict(
        task_id, "PASS", [], validator,
        per_criterion=[{"criterion": c.name, "verdict": "pass",
                        "evidence": f"ran the check for `{c.name}`: it holds",
                        # …INCLUDING THE PROCEDURE THE CONTRACT PINNED. A PASS that skips it is
                        # demoted to ⊥ by the engine, so scaffolding that omitted it would stop
                        # every test that merely needs a validated node — and would do it for the
                        # right reason, which is why the fixture reports the pinned run instead
                        # of the rule being relaxed for tests.
                        "probe": [{"behaviour": p.behaviour, "command": p.command, "expect": p.expect}
                                  for p in (c.check or ())]
                        # …the parts' under their own ids, as the packet hands them (`unrun_parts`)
                        + parts_held(engine, task_id, c.name)}
                       for c in task.spec.criteria], **kw)


def emptied(engine, task_id, seams: bool = False) -> None:
    """The node's contract emptied in storage of every criterion (`seams` keeps those whose check reads a producer; its
    Dep edges, no criteria, stand) — the node no door makes since the admission held §2.2, standing as one stored
    before it, for the rules downstream that must still meet it — its checks recomputed."""
    t = engine.graph.get_task(TaskId(task_id))
    kept = tuple(c for c in t.spec.criteria if seams and c.depends_on)
    engine._graph.save_task(dataclasses.replace(t, spec=dataclasses.replace(t.spec, criteria=kept)))
    for n in (t.id, t.parent_id):
        if n is not None:
            engine._recompute_checks(n)


def assert_the_graph_can_still_move(engine, root="root"):
    """No node may sit in a state nothing can move while the graph reports itself healthy.

    THE CLASS, not another instance of it. Two locks were found and fixed on 2026-09-07 — a child
    accepted by the clock whose parent's conjunction refused it forever, and a `criteria: []`
    contract nothing could validate — and the author's note on the first was that it had been reported
    and promised closed across about ten sessions. Instances get patched; what was missing every
    time is a rule that fails on the SHAPE, so the eleventh cannot arrive quietly.

    The shape is not "a node is stuck" — a graph waiting for a person is healthy and says so. It is
    the DISAGREEMENT: the run is unfinished, nothing anywhere has an admissible move, and the
    surface still answers `stuck: false` ("the graph is working — poll again in a minute"). That is
    what both locks looked like from outside, and it is decidable from two reads.
    """
    step = first_step(engine, root)
    if step.get("complete") or step.get("stuck"):
        return step
    states = {str(t.id): t.state.name for t in engine.all_tasks()}
    terminal = {"DONE", "ABANDONED", "ESCALATED"}

    # (1) SOMETHING must admit a move. The coarse half.
    movable = {str(t.id): acts for t in engine.all_tasks()
               if (acts := (T.available_actions(engine, str(t.id)) or {}).get("actions"))}
    assert movable, (
        "the graph is neither complete nor stuck, and NO node admits a move from any role — "
        f"the frontier says {step.get('directive', '')!r} over a graph that cannot advance. "
        f"States: {states}")

    # (2) …AND WHAT IT SAYS IT IS WAITING FOR MUST BE ABLE TO ARRIVE. The sharp half, and the one
    # that catches a lock: a node advertising a move it will be refused still counts as "movable"
    # above, so the coarse half stayed green through the very defect it was written for (measured
    # while writing it — eleven cases green with the lock deliberately restored). What no lock can
    # fake is the object of the wait. In the 2026-09-07 case the root waited on two children that
    # were already DONE, under `stuck: false` and the directive "finish those children".
    for wait in (step.get("waiting") or []):
        finished = [w for w in (wait.get("waits_on") or []) if states.get(str(w)) in terminal]
        assert not finished, (
            f"{wait.get('task_id')} is said to be waiting for {finished}, and they are already "
            f"{[states[str(w)] for w in finished]} — nothing further can arrive from them, so this "
            f"is a wait that cannot end. The graph reports `stuck: false` and says "
            f"{wait.get('opens_with', '')!r}. States: {states}")
    return step


#: how long a wait on a condition may take before the condition is said not to come: a machine's bound, no measure of
#: anything — git calls a slow machine takes seconds each outran 10 and 30 s of it
LIMIT = 180


def round_over(dispatcher, task_id: str, ran) -> None:
    """Wait until the dispatcher's round on `task_id` has RUN and ENDED — `ran()` says the runner was called.

    A round still running is skipped by design, so a test that asks for the next round must first let this one end.
    Waiting on `_running` alone is not that: the spawn thread enters it only once scheduled, so on a loaded runner the
    set is empty before the round has begun and the wait passes straight into the race (ubuntu 3.11, 2026-10-18)."""
    assert until(lambda: ran() and task_id not in dispatcher._running, within=LIMIT), \
        f"the round on {task_id} did not run and end"


def dispatch_and_wait(dispatcher, engine, runs) -> None:
    """One `dispatch_once`, each round it started RUN and ENDED (`round_over`) — `runs()` counts the runner's calls.
    A fixed sleep after a dispatch raced the round's thread: under load it ended after the test had counted (validator)."""
    n = runs()
    for tid in dispatcher.dispatch_once():
        round_over(dispatcher, tid, lambda: runs() > n)
    engine.wait_idle()


def quiet(dispatcher) -> bool:
    """Nothing `dispatcher` began still runs — no round, no issuer's question claimed, no thread of its own: what it
    started has had its effect, so "nothing more happened" is read on state, not after a sleep (its loop is not counted)."""
    with dispatcher._claim_lock:
        asked = any(k.startswith("q:") for k in dispatcher._seen)
    return not (asked or dispatcher._running or any(
        getattr(getattr(th, "_target", None), "__self__", None) is dispatcher for th in threading.enumerate()))


def workdir(base, *parts) -> str:
    """A registrable working directory, created — a repository with a commit, as every directory a role is named in.

    The roster refuses a `workdir` that is not an existing directory — a role registered against a
    place that is not there is spawned into nothing, and a validator sent to one validates an empty
    tree. Tests that use directory NAMES as identity tokens ("theirs" vs "mine") still need those
    directories to exist, and this is the one line that says so.
    """
    p = Path(base).joinpath(*parts)
    if not (p / ".git").exists():
        a_repository(p)
    return str(p)


class FakeSpec(SimpleNamespace):
    """A spec stand-in for tests that build nodes by hand."""


class CriticLLM:
    """A one-shot model port answering the critic (`critique`) with `findings`, keeping every prompt it was given."""

    _model = "fake-critic"

    def __init__(self, findings=()):
        self.findings, self.prompts, self.calls, self.agents = list(findings), [], [], []

    def complete(self, prompt: str, context: str = "") -> str:
        self.prompts.append(prompt)
        return "```json\n" + json.dumps({"findings": self.findings}) + "\n```"


class CriticAgent(CriticLLM):
    """…that runs agents: for each, its tools, its directory and the files it found there."""

    def run_agent(self, system: str, user: str, allowed_tools=(), cwd=None, timeout=None, **kw) -> str:
        self.agents.append({"tools": tuple(allowed_tools), "cwd": cwd,
                            "files": sorted(p.name for p in Path(cwd).iterdir()) if cwd else []})
        return self.complete(user, system)


def a_solo_part(delivered: bool = False, said: str = "", result: str = "a.txt", place=None) -> Engine:
    """His solo root split into a part he holds himself — an internal node, its issuer its holder — taken into work and,
    `delivered`, handed in with `result` (and, with a `place`, its commit); `said`: his words heard over the root at its
    go. `place`: the directory his roster entry names — the node's place."""
    if place is not None:
        default_agents().register("user", "external", workdir=str(place))
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    T.create_task(e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]})
    e.wait_idle()
    if said:
        e.hear("root", "go", said)
    T.signal(e, "root", "ACCEPT", "user")
    T.decompose(e, "root", [{"task_id": "root.a", "covers": ["g"], "spec": {"description": "a part",
                                                                         "criteria": [criterion("a", "A holds")]}}],
                accepted_risks=REGISTER, agent="user")
    e.wait_idle()
    made = {"_recorded": committed(place)} if delivered and place is not None else {}
    moves = [("ACCEPT", {})] + ([("DELIVER", {"result": result, "self_validation": "PASS", **made})] if delivered
                                else [])
    for sig, kw in moves:
        assert T.signal(e, "root.a", sig, "user", **kw).get("accepted")
        e.wait_idle()
    return e


def _installed_here() -> bool:
    """Is this checkout's `gfso` console script installed into the interpreter running the suite? A test of the
    installation runs only where it is: in a host copy's own interpreter or a container none is, and the test
    would validate that environment, not the code (aps-1, 2026-11-29)."""
    return any((Path(sysconfig.get_path("scripts")) / n).exists() for n in ("gfso", "gfso.exe"))


#: a test of this installation itself (`_installed_here`)
of_this_installation = pytest.mark.skipif(
    not _installed_here(), reason="this checkout's console script is not installed into the running interpreter")

class HeldStep:
    """One engine step held still, and every sender of `e` giving up its wait once it is — by the condition, never by a
    clock. `which(sd)` is the signal held, before its step; `then="listener"`, right after it landed instead."""

    def __init__(self, e, which, monkeypatch, then=""):
        self.e, self.reached, self.gate = e, threading.Event(), threading.Event()
        real = loop.process_signal

        def _held(*_):
            self.reached.set()
            assert self.gate.wait(60)

        def _process(sd, *a):
            if which(sd) and not self.reached.is_set():
                if then == "listener":
                    e.on_transition(lambda *_: _held() if not self.reached.is_set() else None)
                else:
                    _held()
            return real(sd, *a)
        monkeypatch.setattr(loop, "process_signal", _process)
        monkeypatch.setattr(e, "_answered",
                            lambda act, timeout: self.reached.wait(60) and not self.gate.is_set() and act.ended.is_set()
                            or self.gate.is_set() and act.ended.wait(60))

    def release(self):
        """The step goes on, and everything queued lands."""
        self.gate.set()
        self.e.wait_idle()


def splits_before_the_draft_gate(monkeypatch) -> None:
    """Splits admitted, and roots created, as before a draft's review gated them (`Engine._over_its_review`), whose
    children the ACCEPT-side reader holds: the subject of the tests that call it."""
    monkeypatch.setattr("gfso.engine.Engine._over_its_review", lambda *a, **k: {})


#: what a stand-in session's answer is as arguments of `signal`
_SIGNALS = {"delivered": "DELIVER", "blocked": "BLOCK", "challenge": "CHALLENGE", "accept": "ACCEPT"}
_SAID = {"DELIVER": ("self_validation", "build"), "BLOCK": ("reason", "blocker_task_id", "blocker_task_ids"),
         "CHALLENGE": ("reason",), "ACCEPT": ()}


def signalled(llm, said) -> str:
    """A stand-in session's answer — a report, or its text — made as its model makes it: one `signal` call a node over what
    serves its session (`llm.serves`), each answer kept in `llm.answers`. A run nothing serves says it as it stands."""
    if (serves := getattr(llm, "serves", None)) is None:
        return said if isinstance(said, str) else json.dumps(said)
    if isinstance(said, str):
        said = json.loads(said[said.index("{"):said.rindex("}") + 1]) if "{" in said else {}
    llm.answers = getattr(llm, "answers", [])
    for r in said.get("nodes") or ([said] if said else []):
        word = str(r.get("status") or r.get("decision") or "")
        sig = _SIGNALS.get(word.strip().lower(), word)
        args = {"signal": sig, **{k: r[k] for k in (*_SAID.get(sig, ()), "task_id") if r.get(k)}}
        if sig == "DELIVER":
            args["result"] = r.get("summary") or ""
        llm.answers.append(serves("signal", args))
    if said.get("tech_report"):
        serves("tech_report", {"text": said["tech_report"]})
    serves.over()
    serves.checked = True
    return "done"


def handed_in(e, tid, who, said: dict, workspace=None, observed: bool = False) -> dict:
    """The answer to one session's one move — `said`, as `signalled` takes it — its stream read to its end and settled."""
    place = SessionPlace(e, tid, who, workspace, generation_of_task(e.graph.get_task(TaskId(str(tid)))))
    llm = SimpleNamespace(serves=SessionCalls(place))
    signalled(llm, said)
    llm.serves.settle(lambda s: None, observed)
    RUNNING.discard(llm.serves.session["session"])
    e.wait_idle()
    return llm.answers[0]


class TickedClock:
    """A clock port the test ticks by hand: `wait` blocks until the test releases one tick (`ev.release()`), `waits`
    counts the monitor's arrivals at its wait."""
    def __init__(self):
        self.ev, self.waits = threading.Semaphore(0), 0

    def now(self):
        return time.time()

    def wait(self, _s):
        self.waits += 1
        self.ev.acquire()


#: an answer's outcome, the first field of its first line (`docs/door_answers.md`), as the record's fields it stands for
OUTCOMES = {"refused": {"refused": True, "accepted": False}, "accepted": {"accepted": True},
            "already": {"accepted": True}, "not recorded": {"undecided": True}, "held": {"held": True, "refused": True},
            "writing": {"writing": True}}
#: a field said `<word> <value>` in a line, and the key it reads back as
WORDS = {"you": "name", "kind": "kind", "signs as": "signs_as", "project": "active", "turn": "turn",
         "held by": "assignee"}


def said_back(text: str) -> dict:
    """An answer of the agents' door (`gfso.mcp.text`) read back by its fields: its outcome (`OUTCOMES`) and what it
    says of it (`error`, `why`), a field said `<word> <value>` (`WORDS`), a `key: value` part or line its value — a
    list its words as said, joined by commas. A field with no value is not said, so it reads absent; the whole in `raw`."""
    out, first = {"raw": text}, 0
    for i, ln in enumerate(text.split("\n")):
        if ln == "text:":           # …a plan's text, whole, last
            out["text"] = text.split("\n", i + 1)[i + 1]
            break
        parts = ln.split(" · ")
        if parts[0] == "plan" and len(parts) > 1:
            out["path"] = parts[1]
        if ln.startswith("say: "):      # …the person's lines first, the answer's outcome after them
            first = i + 1
        if i == first and parts[0] in OUTCOMES:
            out.update(OUTCOMES[parts[0]])
            if len(parts) > 1 and parts[0] in ("refused", "not recorded"):
                out["error" if parts[0] == "refused" else "why"] = " · ".join(parts[1:])
                continue
        for p in parts:
            if word := next((w for w in WORDS if p.startswith(w + " ")), None):
                out[WORDS[word]] = p[len(word) + 1:]
            elif ": " in p:
                k, v = p.split(": ", 1)
                out.setdefault(k.replace(" ", "_"), v)
    return out


def numbered_words(prompt: str) -> dict[str, str]:
    """{number: sentence} of the person's words a prompt asks of (`critic.runner._words_round`); {} of any other prompt."""
    if WORDS_MARK not in prompt:
        return {}
    said = prompt.split(WORDS_MARK, 1)[1].split("\n# ", 1)[0]
    cut = re.split(r"\[(\d+)\] ", said)
    return {n: " ".join(t.split("\n## ")[0].split()) for n, t in zip(cut[1::2], cut[2::2])}


def words_asked(prompt: str) -> str:
    """Which of the person's words a prompt asks of: `goal` where it numbers a sentence of the goal's own text — the goal
    read whole —, `added` where only of what he said since, '' for any other prompt."""
    if not numbered_words(prompt):
        return ""
    heads = re.split(r"\n## (?=\S+ — )", prompt.split(WORDS_MARK, 1)[1].split("\n# ", 1)[0])
    return "goal" if any(h.startswith("goal") and re.search(r"\[\d+\] ", h) for h in heads) else "added"


def words_read(prompt: str, gaps=(), **reads) -> dict:
    """The answer of a scripted port to the one question asked of the person's words, {} of any other prompt: each of
    `gaps` on the sentence its `sentence` names by its text — on the first where it names none —, `reads` (demand= /
    background=, {sentence text: why}) his sentences' verdicts, and every sentence neither names a demand where a gap is on
    it, else background."""
    at = numbered_words(prompt)
    if not at:
        return {}
    n_of = {t: n for n, t in at.items()}
    placed = [{**g, "sentence": n_of.get(g["sentence"], g["sentence"]) if "sentence" in g else next(iter(at))} for g in gaps]
    said = {n_of.get(t, t): {"n": n_of.get(t, t), "reads": r, "why": w} for r, v in reads.items() for t, w in v.items()}
    on = {g["sentence"] for g in placed}
    return {"gaps": placed, "sentences": [said.get(n) or {"n": n, "reads": "demand" if n in on else "background", "why": ""}
                                          for n in at]}


def lines_asked(prompt: str) -> list[list[str]]:
    """The deciding call's list as its prompt gives it: the numbers of each obligation's lines, the obligations in order; []
    of any other prompt."""
    _, asked, listed = prompt.partition("AS ITS READING NAMED THEM\n")
    return [[m[1] for m in re.finditer(r"^(\d+)\. ", group, re.M)]
            for group in listed.split("\n\nEach numbered line", 1)[0].split("\n\n")] if asked else []


def obligations_asked(prompt: str) -> list[tuple[str, str]]:
    """(place, words) of each obligation the deciding call's list asks of (`lines_asked`), without its `[part] `."""
    listed = prompt.partition("AS ITS READING NAMED THEM\n")[2].split("\n\nEach numbered line", 1)[0]
    return [(str(k), re.sub(r"^(?:## |\d+\. )(?:\[[\w.-]+\] )?", "", group.splitlines()[0]))
            for k, group in enumerate(listed.split("\n\n"), 1) if group.strip()]


def on_lines(prompt: str, said: dict) -> dict:
    """The answer `said` of a scripted deciding call, told of the OBLIGATIONS by their place, on the lines the prompt lists,
    as a model answers it: one decided on every line of it; one objected to on its last — what no clause of it states —, the
    others decided."""
    at = {str(k): own for k, own in enumerate(lines_asked(prompt), 1)}
    last = {str(o["n"]): at[str(o["n"])][-1] for o in said.get("open") or () if str(o["n"]) in at}
    named = [n for k, own in at.items() if k in (*map(str, said.get("decided") or ()), *last) for n in own if n != last.get(k)]
    return {**said, "decided": named, "open": [{**o, "n": last.get(str(o["n"]), o["n"])} for o in said.get("open") or ()],
            "decided_by": [{**o, "n": n} for o in said.get("decided_by") or () for n in at.get(str(o["n"]), [o["n"]])]}
