"""A delivery its validation left undecided, on a goal the system accepts for the person or a part of it — the validator, the
machine issuer and the pass each scripted, no model — and what a test reads of it."""
from __future__ import annotations

import contextlib
import json
from unittest import mock

import gfso.delegate as D
import gfso.tools as T
import gfso.validate as VAL
from gfso import issuer as I
from gfso.config import SYSTEM
from gfso.core.protocol.procedure import probe_id, probes_from
from gfso.core.types import AgentId, Criteria, Spec, State, TaskId
from tests.disputes import as_the_person
from tests.engines import _admit, _engine, _FakeLLM, _kid
from tests.support import BREAKS, committed, criterion, until
from tests.test_an_undecided_validation_ends_with_an_owner import _ROLES, _deliver, _lapse, _Validator
from tests.test_delegate import _agents

ROOT, PART = TaskId("root"), TaskId("root.a")
#: why its validator could not decide a criterion: nothing observed it; its words read two ways
UNSEEN = "could not observe it: no input here has two equal counts"
OPEN = "«alphabetical» reads two ways on Txt and abc, and the delivery meets one"


def check(n: int, **kw) -> dict:
    """A pinned check whose command prints `n`."""
    return {"behaviour": f"prints {n}", "command": f"test -d . && echo {n}", "expect": str(n), **kw}


def holds(name: str, text: str, n: int = 1) -> dict:
    """A criterion the system's own run of its check holds on any delivery."""
    return {"name": name, "description": text, "check": [check(n, mutation=BREAKS)]}


KA, KB = holds("ka", "A holds"), holds("kb", "B holds", 2)
#: a criterion checked in words alone, which no run of the system's decides
READ = {"name": "ka", "description": "A holds", "check": [{"behaviour": "reads well", "procedure": "read a.py and say whether it holds"}]}


def report(**words) -> str:
    """A validator's report: a word for each criterion — `pass`, `undecidable`, `not_decidable` — or, a list, its `pass` over
    what it says nothing observed."""
    def entry(name, word):
        """One criterion's entry."""
        unseen = word if isinstance(word, list) else []
        ran = [{"behaviour": name, "command": "python -c 'print(1)'", "printed": "1"}]
        return {"criterion": name, "verdict": "pass" if unseen else word, "divergences": [], "unobserved": unseen,
                "evidence": {"undecidable": UNSEEN, "not_decidable": OPEN}.get(str(word), "ran it"),
                "observations": ran if unseen or word == "pass" else []}
    return "```json\n" + json.dumps({"per_criterion": [entry(k, w) for k, w in words.items()]}) + "\n```"


#: the system's own run of a check: cut by its bound; its program not on the place
CUT = {"timed_out": True, "whole": True, "note": "did not finish within 60 s"}
ABSENT = {"matched": False, "rc": 127, "out": "bash: mytool: command not found", "printed": "bash: mytool: command not found"}


def held_by(name: str, kind: str):
    """A goal the system accepts for the person, executed by `name`: a machine, an `external` agent, or a `human` on no roster."""
    def goal(e) -> None:
        """It issued."""
        if kind != "human":
            e.workforce.publish_roster({**dict(_ROLES), name: kind})
        e.assign_task(ROOT, Spec(description="the goal", criteria=(Criteria("ka", "A holds", check=probes_from(KA)),)),
                      AgentId(name), issuer=AgentId(SYSTEM))
        e.wait_idle()
    return goal


class Run:
    """A project whose goal, or whose part `root.a`, stands delivered on one committed tree and is validated by a scripted
    validator; its machine issuer gives its answers in turn, the last for ever. `goal`: what makes the goal, in place of
    `create_task`."""

    def __init__(self, tmp_path, *criteria, part=True, plan_is_his=False, deliver=True, goal=None):
        self.e = e = _engine()
        self.agents = _agents(tmp_path, *_ROLES)
        e.workforce.publish_roster(dict(_ROLES))
        if goal is not None:
            goal(e)
        else:
            T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")] if part
                                               else list(criteria)}, assignee="exec-1")
        self.node = PART if part else ROOT
        if part:
            _admit(e, "root", _kid("root.a", ["g"], *criteria))
        if plan_is_his:
            e.give_users_plan("root")
        (tmp_path / "a.py").write_text("x = 1\n")
        self.tree, self.packets, self.validator = committed(tmp_path), [], _Validator()
        self.verbs = None
        if deliver:
            self.deliver()

    def deliver(self, tree=None) -> None:
        """The same tree delivered by its executor, or `tree`, the contract consented to first."""
        _deliver(self.e, tree or self.tree, tid=self.node)
        self.e.wait_idle()

    def delivered_by_hand(self, who: str) -> None:
        """The goal consented to and delivered by `who`, no commit of it recorded."""
        for s, kw in (("ACCEPT", {}), ("DELIVER", {"result": "done"})):
            assert T.signal(self.e, "root", s, who, **kw)["accepted"]
            self.e.wait_idle()

    def validated(self, *reports: str) -> str:
        """The system's validation until it has no more to ask: a first ask and its one re-ask at most."""
        self.validator.answers, self.validator.calls = reports, []
        while (out := VAL.auto_validate(self.e, self.node, self.agents, _llm=self.validator)) == VAL.ASK_AGAIN:
            continue
        self.e.wait_idle()
        return out

    def cut(self, *names: str, says: str = "", row: "dict | None" = None) -> str:
        """The system's validation where its own run of these criteria's checks does not decide them — cut by its bound, or
        `row` — through the product's own path; the validator passes every criterion, or gives `says` for these."""
        crits, was = self.e.graph.get_task(self.node).spec.criteria, VAL._observe_pins
        mine = {probe_id(c.name, p) for c in crits if c.name in names for p in c.check}

        def observe(*a, **k):
            """The system's rows, these not decided."""
            return {at: (row or CUT) if at[1] in mine else o for at, o in was(*a, **k).items()}
        with mock.patch.object(VAL, "_observe_pins", observe):
            return self.validated(report(**{c.name: says or "pass" if c.name in names else "pass" for c in crits}))

    def passed_in_an_edited_copy(self, monkeypatch) -> str:
        """The validator passes `READ` each time, a delivered file changed in its copy: a reading that decides nothing."""
        (pid,) = (probe_id(c.name, p) for c in self.e.graph.get_task(self.node).spec.criteria for p in c.check)
        monkeypatch.setattr(VAL, "_validated_elsewhere", lambda *_: ["a.py"])
        return self.validated("```json\n" + json.dumps({"per_criterion": [{
            "criterion": "ka", "verdict": "pass", "divergences": [], "unobserved": [], "evidence": "read it", "observations": [
                {"id": pid, "behaviour": "reads well", "command": "cat a.py", "printed": "x = 1", "held": True}]}]}) + "\n```")

    def machine(self, *answers: dict) -> None:
        """What the machine issuer answers from now on."""
        script, last = iter(answers), [None]

        def llm(*_, **__):
            """Its next answer."""
            last[0] = next(script, last[0])
            fake = _FakeLLM(last[0])
            fake.packets = self.packets
            return fake
        self.e.issuer_verbs = self.verbs = I.Verbs(llm=llm, busy=lambda *a: contextlib.nullcontext(), review=None, refine=None)

    def swept(self, times: int = 12) -> int:
        """Every open question of the system's answered as its sweep answers it, until none is left: the model turns taken."""
        before = len(self.packets)
        for _ in range(times):
            asked = [(t, q, by) for t, q in I.open_questions(self.e)
                     if (by := I.system_mover(self.e, self.agents, t, q)) is not None]
            for t, q, by in asked:
                I.settle(self.e, self.agents, t, q, by, self.verbs)
                self.e.wait_idle()
            if not asked:
                break
        return len(self.packets) - before

    def dispatcher(self, monkeypatch) -> D.Dispatcher:
        """The product's own pass over it, its models these."""
        monkeypatch.setattr(D, "ISSUER_VERBS", self.verbs)
        return D.Dispatcher(self.e, self.agents, runner=lambda *a, **k: None, validator_runner=lambda e, tid, agents, **k:
                            VAL.auto_validate(e, tid, agents, _llm=self.validator, **k))

    def passes(self, monkeypatch) -> tuple:
        """The product's own passes, each re-issue delivered again on the same tree, until the question is the person's: the
        machine's turns, the deliveries and the validator's runs they took."""
        d, turns, sent = self.dispatcher(monkeypatch), len(self.packets), self.signals().count("DELIVER")
        self.validator.calls = []

        def his() -> bool:
            """One pass: is the question his?"""
            if self.state() == State.OFFERED:
                self.deliver()
            d.dispatch_once()
            self.e.wait_idle()
            return self.state() == State.VALIDATING and bool(self.e.asked_of_him(ROOT)) and any(
                s["task_id"] == "root" and s["mine"] for s in as_the_person(T.next_steps, self.e)["steps"])    # …no pass still at it
        until(his, every=0.05)
        return len(self.packets) - turns, self.signals().count("DELIVER") - sent, len(self.validator.calls)

    def state(self, node=None) -> State:
        """Where a node stands."""
        return self.e.graph.get_state(node or self.node)

    def ended(self, monkeypatch) -> bool:
        """The tree delivered again under what was installed and passed by its validator, through the product's own pass."""
        if self.state() == State.OFFERED:
            self.deliver()
            self.validator.answers = (report(**{c.name: "pass" for c in self.e.graph.get_task(self.node).spec.criteria}),)
            d = self.dispatcher(monkeypatch)
            until(lambda: (d.dispatch_once(), self.e.current_exec_verdict(self.node))[1], every=0.1)
        return self.e.current_exec_verdict(self.node) is not None

    def lapse(self) -> None:
        """VALIDATING's bound passes."""
        _lapse(self.e, self.node)
        self.e.wait_idle()

    def signals(self, node=None) -> list:
        """The accepted signals of a node, by name."""
        return [r.signal.name for r in self.e.audit_log(node or self.node) if not r.rejected]

    def persons_step(self) -> dict:
        """The one step the goal shows at the person's door."""
        (step,) = [s for s in as_the_person(T.next_steps, self.e)["steps"] if s["task_id"] == "root"]
        return step


def reissue(*criteria: dict, **kw) -> dict:
    """A machine issuer's re-ASSIGN stating `criteria`, every command it pins derived without the work."""
    return {"move": "reassign", "justification": "as asked", "criteria": list(criteria), "derivations": [
        {"criterion": c["name"], "probe": p["command"], "derived_by": f"echo '{p['expect']}'"}
        for c in criteria for p in c["check"]], **kw}


def seconds(c: dict, n: int = 600) -> dict:
    """The criterion as it stands, its check given `n` seconds."""
    return {**c, "description": "", "check": [{**c["check"][0], "bound_s": n}]}


def repin(old: dict, n: int, *beside: dict) -> dict:
    """An answer that puts a check printing `n` in place of the one `old` holds, that one shown wrong; `beside` stand as they
    were."""
    was, out = old["check"][0], reissue({**old, "description": "", "check": [check(n)]}, *beside)
    out["derivations"].append({"criterion": old["name"], "probe": was["command"], "derived_by": f"echo 'not {n}'"})
    return out


def kept(c: dict, *more: dict) -> dict:
    """The criterion with its text kept as it stands and `more` checks beside its own."""
    return {"name": c["name"], "description": "", "check": [*c["check"], *more]}


def held_for_the_person(run: Run, *said: str) -> dict:
    """The goal's step is the person's with `said` in it, and no machine is asked anything more."""
    assert run.swept(1) == 0, run.packets[-1][-1500:]
    step = run.persons_step()
    assert step["mine"] and step.get("persons") and all(s in step["directive"] for s in said), step
    return step
