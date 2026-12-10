"""The engines the tests build: project `p` with its executors and no mode — who holds a node is its go's and its
holders' (§10.4: autonomy is per task and role) — and the parts, goals and fakes they are read over."""
from __future__ import annotations

import json
import threading

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.config import CALLER, Principal
from gfso import issuer as I
from gfso.core.types import TaskId
from gfso.roster import AgentRegistry
from tests.support import REGISTER, criterion, issuer_sweep, make_engine, signalled

_RISK = REGISTER
#: the name the person's agent works under in its own chat, and its connection
HOLDER = "engineering"
CHAT = Principal(HOLDER, (HOLDER,), "tok-eng", "token")


def _engine(mode=None, boundary=None):
    """Project `p` with two executors of its own and one of another's; `mode`: an old build's record (`old_record`)."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    e.workforce.publish_executor_pool({"exec-1": "p", "exec-2": "p", "elsewhere": "other-project"})
    e.workforce.publish_roster({a: "llm-executor" for a in ("exec-1", "exec-2", "elsewhere")})   # …as a dispatcher does
    if mode is not None:
        old_record(e, str(mode))
    return e


def old_record(e, mode: str, perform: str = "", hands: str = "", by: str = "user", **_):
    """The project's `mode` setting as an earlier build left it — raw, as its `set_mode` wrote it."""
    rec = {"mode": mode, "by": by, "seq": 1, "at": "2026-11-01T00:00:00", "log_at": len(e.audit_log()),
           **({} if mode == "auto" else {"perform": perform or ("dispatch" if hands else "in_chat")}),
           **({"hands": hands} if hands else {})}
    e.graph._storage.store_setting("mode", json.dumps(rec))
    return e


def _chat(name=HOLDER):
    """`_engine()` where `name` works in its own chat: its connection took its name (`Engine.performs_in_chat`)."""
    e = _engine()
    e.performs_in_chat(name)
    return e


def its_plan(e, *a, **kw):
    """`plan` asked by the agent working in its chat (`CHAT`): the file it fills with the person, no model called."""
    token = CALLER.set(CHAT)
    try:
        return TL.plan(e, *a, **kw)
    finally:
        CALLER.reset(token)


def _kid(task_id, covers, *criteria, description=""):
    """A child as `decompose` takes it: its contract and the parent criteria it carries."""
    return {"task_id": task_id, "covers": list(covers),
            "spec": {"description": description or task_id, "criteria": list(criteria)}}


def _admit(e, parent, *kids):
    """The split admitted whole (§11.5), its register written with it by its decomposer (§9.2)."""
    out = T.TOOLS["decompose"](e, parent, list(kids), accepted_risks=_RISK)
    e.wait_idle()
    return out


def _goal(e, kid_holder=None, holder=None):
    """A root `holder` holds (its caller where None) and a part of it held as its go names it (`kid_holder`), else by
    the default: its parent's holder's, or another executor under a machine's (`Engine.del_at`) — never by a record."""
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]},
                           **({"assignee": holder} if holder else {}))
    _admit(e, "root", {**_kid("kid", ["g"], criterion("k", "K holds"), description="a part"),
                       **({"assignee": kid_holder} if kid_holder else {})})
    return e.graph.get_task(TaskId("root")), e.graph.get_task(TaskId("kid"))


#: `h`'s pin (`pinned("h")`) shown without the work.
_DERIVED_H = {"criterion": "h", "probe": "check h", "derived_by": "echo it holds"}


def _uncarried(e, issuer):
    """A plan question the canon's way: the admitted root revised by its plan's issuer to add `h`, which no child
    carries — a hole after admission is a flag on the plan (§12.10), never a refused admission (§11.5). Under AUTO its
    pin is derived without the work (`off_the_goal`)."""
    ok, why = I.apply_move(e, TaskId("root"), "plan", issuer, {"move": "add_criterion", "justification": "goal",
                                                                "criteria": [criterion("h", "H holds")],
                                                                "derivations": [_DERIVED_H]})
    assert ok, why
    e.wait_idle()


class _FakeLLM:
    def __init__(self, payload):
        self._text = "```json\n" + json.dumps(payload) + "\n```"
        self.calls, self.packets = [], []

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        self.packets.append(user)
        self.calls.append({"duration_ms": 1, "output_tokens": 1})
        return signalled(self, self._text)

    def complete(self, prompt, context=""):
        return self.run_agent(context, prompt, ())

    def tag_last(self, stage):
        self.calls[-1]["stage"] = stage


class _Roster:
    """The two registered executors of this project, as the dispatcher's roster answers."""
    _ids = {"exec-1": {"kind": "llm-executor", "project": "p", "workdir": "."},
            "exec-2": {"kind": "llm-executor", "project": "p", "workdir": "."}}

    def get(self, agent_id):
        return self._ids.get(str(agent_id))

    def list(self):
        return dict(self._ids)


def _sweeps(e, agents, settles, monkeypatch):
    """Run one sweep per scripted settle outcome, each past the backoff the last one left; return the ledger."""
    script = iter(settles)
    monkeypatch.setattr(I, "settle", lambda *a, **k: next(script))
    ledger, cap = {}, threading.Semaphore(1)
    for _ in settles:
        issuer_sweep(e, agents, lambda k: True, lambda *a, **k: None, cap, None, ledger)
        e.wait_idle()
        ledger.update({g: (w, 0.0, n) for g, (w, _, n) in ledger.items()})
    return ledger


def _auto_goal(tmp_path):
    """A goal the system holds and accepts, its part another executor's."""
    e = _engine()
    _goal(e, holder="exec-1")
    _uncarried(e, str(e.graph.issuer_of(TaskId("kid"))))
    agents = AgentRegistry(path=str(tmp_path / "agents.json"))
    agents.register("exec-1", "llm-executor", workdir=str(tmp_path))
    return e, agents


def _split(fits: bool, whole: bool = True) -> dict:
    kid = lambda i: {"id": i, "name": i, "description": i, "volume": "~150 lines, 4 checks",
                     "fits_one_session": fits,
                     "criteria": [criterion(f"{i}_ok", f"{i} holds")]}
    return {"name": "g", "root_criteria": [criterion("g", "G holds")], "subtasks": [kid("a"), kid("b")],
            "mappings": [{"criterion": "g", "child_id": "a"}, {"criterion": "g", "child_id": "b"}],
            "deps": [], "accepted_risks": _RISK, "scope": [],
            "whole_volume": "~300 lines, 9 checks", "whole_fits_one_session": whole}
