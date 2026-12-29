"""A project whose accepted pieces stand under directions of their own, and a landing validated over the tree that becomes
main — the validator scripted, the system's own runs of the checks real."""
from __future__ import annotations

from unittest import mock

import gfso.observe as O
import gfso.tools as T
import gfso.validate as VAL
from gfso.core.types import State, TaskId
from tests.engines import _RISK, _admit, _engine, _kid
from tests.support import BREAKS, committed, criterion
from tests.test_an_undecided_validation_ends_with_an_owner import _ROLES, _Validator
from tests.test_delegate import _agents
from tests.undecided import report

LANDING = TaskId("root.land")
#: what a landing's validation runs, as its issuer says it (`set_checker`'s `runs`)
MARK = "every settled check"


def shows(name: str, file: str, says: str, **kw) -> dict:
    """A criterion whose check prints `file` of the delivered tree."""
    return {"name": name, "description": f"{file} says {says}", "check": [
        {"behaviour": f"{file} says {says}", "command": f"cat {file}", "expect": says, "mutation": BREAKS, **kw}]}


def pins(name: str, command: str = "", **kw) -> dict:
    """A criterion with one check: `command`, or the words `kw` give."""
    return {"name": name, "description": name, "check": [{"behaviour": name, "command": command, **kw}]}


class Plan:
    """The goal `root`, held by a machine; its `parts` as `decompose` takes them; `files` its tree."""

    def __init__(self, tmp_path, *parts: dict, mark: str = MARK, goal=("g",), **files: str):
        self.at, self.e, self.agents = tmp_path, _engine(), _agents(tmp_path, *_ROLES)
        self.e.workforce.publish_roster(dict(_ROLES))
        T.TOOLS["create_task"](self.e, "root", {"description": "the goal", "criteria": [criterion(g, f"{g} holds") for g in goal]},
                               assignee="exec-1")
        self.split("root", *parts)
        if mark and self.e.graph.get_task(LANDING):
            out = self.mark(mark)
            assert not out.get("refused"), out
        self.packets, self.ran, self.commit, self.start = [], [], None, None
        self.tree(**files)

    def split(self, parent: str, *kids: dict) -> None:
        """`parent`'s split admitted."""
        out = _admit(self.e, parent, *kids)
        assert not any(isinstance(o, dict) and o.get("error") for o in out), out

    def mark(self, runs: str = MARK, by: str = "", node: str = LANDING) -> dict:
        """Its issuer's word on what `node`'s validation runs."""
        try:
            self.e.set_runs(TaskId(node), runs, by or self.e.graph.issuer_of(TaskId(node)))
        except ValueError as e:
            return {"refused": True, "error": str(e)}
        return {}

    def unmapped(self, part: str, criterion: str = "g", **one) -> None:
        """The decomposer's act taking `part` off `criterion`, or one check of it (`check`, `reason`)."""
        out = T.TOOLS["decompose"](self.e, "root", [], accepted_risks=_RISK, agent="exec-1",
                                   unmap=[{"criterion_name": criterion, "child_id": part, **one}])
        self.e.wait_idle()
        assert not any(isinstance(o, dict) and o.get("error") for o in (out if isinstance(out, list) else [out])), out

    def tree(self, *gone: str, **files: str) -> None:
        """The work's tree with `files` (`a`: a.txt) written and `gone` removed, committed."""
        for name, text in files.items():
            (self.at / f"{name}.txt").write_text(text + "\n")
        for name in gone:
            (self.at / f"{name}.txt").unlink()
        self.commit = committed(self.at)

    def validated(self, node, **words) -> str:
        """`node`, its work taken at `start` (else at the tree as it stands), delivered on the tree as it stands and validated; its validator passes every criterion but as `words` say."""
        node, plan = TaskId(node), self
        t = self.e.graph.get_task(node)
        if t.state == State.OFFERED:
            T.signal(self.e, str(node), "ACCEPT", str(t.assignee), _recorded=(None, (self.start or self.commit)[1], None))
        out = T.signal(self.e, str(node), "DELIVER", str(t.assignee), result="done", _recorded=self.commit)
        assert out["state"] == "VALIDATING", out
        self.e.wait_idle()

        class Reads(_Validator):
            """The scripted validator, its packets kept."""

            def run_agent(self, system, text, *a, **k):
                """One report."""
                plan.packets.append(text)
                return super().run_agent(system, text, *a, **k)
        names = [c.name for c in self.e.graph.get_task(node).spec.criteria]
        validator, was = Reads(report(**{n: words.get(n, "pass") for n in names})), O._run

        def run(ex, bash, cmd, *a):
            """The system's run of one check, its text kept."""
            self.ran.append(cmd)
            return was(ex, bash, cmd, *a)
        self.ran.clear()
        with mock.patch.object(O, "_run", run):
            while (out := VAL.auto_validate(self.e, node, self.agents, _llm=validator, sign=False)) == VAL.ASK_AGAIN:
                continue
        if out == "recorded":          # …signed by its issuer as the record says it
            rec = self.e.get_exec_verdict(node)
            out = str(rec["verdict"]).lower()
            T.signal(self.e, str(node), str(rec["verdict"]), str(self.e.graph.issuer_of(node)),
                     **({"failed_criteria": rec["failed_criteria"]} if rec["failed_criteria"] else {}))
        self.e.wait_idle()
        return out

    def settle(self, *nodes: str) -> None:
        """Each of `nodes` delivered and passed on the tree as it stands."""
        for n in nodes:
            assert self.validated(n) == "pass" and self.e.graph.get_state(TaskId(n)) == State.DONE, n

    def entry(self, criterion: str = "lands") -> dict:
        """What the landing's record says of its marked criterion."""
        rec = self.e.get_exec_verdict(LANDING)
        return next(c for c in rec["per_criterion"] if c["criterion"] == criterion)

    def rerun(self) -> set:
        """{(node, command)} of the settled checks the landing's validation holds, as its claim names them."""
        claim = self.e.claims.begin_validation(LANDING)
        self.e.claims.end_validation(claim)
        return {(c.name.split("/")[0], p.command) for cs in claim.parts.values() for c in cs for p in c.check if p.pins}


def landing(*more: dict) -> dict:
    """The landing's node: its first criterion holds over l.txt; `more` criteria of its own."""
    return _kid(str(LANDING), ["g"], shows("lands", "l.txt", "landed"), *more)
