"""A validation is the system's run of the pinned checks and ONE validator call over the written criteria (§2.3: V is one
conjunction, nothing split), whatever the contract's size — on every route into it: a node validated at a door, a
scope's one validation, the dispatcher's. Batched, a contract owing more than 16 probes was cut into runs, each a call
of its own (`GFSO_VALIDATION_BATCH`, removed). And ONE build of the delivery (§11.3): the system's checks and the
validator work on copies of it; the validator built it again in its own copy. CONTROL: give `_validator_text` a
`snapshot` of its own in place of `copy_of` — every route counts 2 builds, red."""
import json

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
import gfso.validate as VAL
from gfso.adapters import snapshots as S
from gfso.core.types import TaskId
from gfso.roster import AgentRegistry
from tests.support import REGISTER, committed, criterion, make_engine

PINS = 40


@pytest.fixture(autouse=True)
def builds(monkeypatch):
    """Every build of a delivery the validation makes (`snapshots._build`, run once per checkout `snapshot` builds)."""
    made, real = [], S._build
    monkeypatch.setattr(S, "_build", lambda at, declared, ex: made.append(str(at)) or real(at, declared, ex))
    return made


def _check(i: int) -> dict:
    return {"behaviour": f"case {i} holds", "command": f"python check.py {i}", "expect": f"case {i} ok"}


class _Counts:
    """A validator that passes every criterion its packet lists, each behaviour observed, and counts its calls."""
    def __init__(self, engine):
        self.e, self.calls, self.last_tool_calls = engine, [], {"Bash": 1}

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        self.calls.append({"duration_ms": 1, "input_tokens": 1, "output_tokens": 1})
        ents = [{"criterion": c.name, "task_id": str(t.id), "verdict": "pass", "evidence": "ran it", "divergences": [],
                 "observations": [{"behaviour": p.behaviour, "command": p.command, "printed": p.expect}
                                  for p in c.check]}
                for t in self.e.all_tasks() if f"**{t.spec.criteria[0].name}**" in user for c in t.spec.criteria]
        return "```json\n" + json.dumps({"per_criterion": ents}) + "\n```"

    def tag_last(self, stage):
        self.calls[-1]["stage"] = stage


def _rich(e, tid: str, work, issuer: str = "user"):
    """`tid` delivered from `work`, its contract 4 criteria pinning PINS checks in all: the person's own goal, the one that
    is self-assigned (§10.1) — one held by another name is his seam, its tree checked before it is delivered."""
    T.create_task(e, tid, {"description": "a rich contract", "criteria": [
        criterion(f"{tid}_c{k}", f"part {k} holds", check=[_check(i) for i in range(k * 10, k * 10 + 10)])
        for k in range(PINS // 10)]}, issuer)
    T.signal(e, tid, "ACCEPT", issuer)
    return T.signal(e, tid, "DELIVER", issuer, result="built it", _recorded=committed(work))


def _place(tmp_path):
    (work := tmp_path / "work").mkdir()
    (work / "check.py").write_text("import sys\nprint(f'case {sys.argv[1]} ok')\n")
    return work


def test_a_node_validated_at_its_door_makes_one_call_over_forty_pins(tmp_path, builds):
    e = make_engine(validate_signals=True)
    e.start()
    work = _place(tmp_path)
    assert _rich(e, "n", work)["state"] == "VALIDATING"
    llm = _Counts(e)
    out = VAL.validate_result(e, "n", _llm=llm, workdir=str(work))
    assert len(llm.calls) == 1 and out["verdict"] == "PASS", out
    assert len(builds) == 1, builds
    rec = e.get_exec_verdict(TaskId("n"))
    assert sum(len(p.get("probe") or ()) for p in rec["per_criterion"]) >= PINS     # …the system's rows laid over it
    e.stop()


def test_a_scope_validated_once_makes_one_call_over_its_members(tmp_path, monkeypatch, builds):
    e = make_engine(validate_signals=True)
    e.start()
    work = _place(tmp_path)
    T.create_task(e, "s", {"description": "the whole", "criteria": [criterion("whole", "it holds")]}, "boss")
    T.decompose(e, "s", [{"task_id": t, "assignee": "alice", "covers": ["whole"], "spec": {
        "description": "a rich part", "criteria": [criterion(f"{t}_c{k}", f"part {k} holds",
                                                             check=[_check(i) for i in range(k * 10, k * 10 + 10)])
                                                   for k in range(PINS // 10)]}} for t in ("s1", "s2")],
                accepted_risks=REGISTER)
    for t in ("s1", "s2"):
        T.signal(e, t, "ACCEPT", "alice")
        assert T.signal(e, t, "DELIVER", "alice", result="built it", _recorded=committed(work))["state"] == "VALIDATING"
    nodes = [e.graph.get_task(TaskId(t)) for t in ("s1", "s2")]
    monkeypatch.setattr(e, "scope_members", lambda top: nodes)
    llm = _Counts(e)
    out = VAL.validate_scope(e, "s1", str(work), "val-1", _llm=llm)
    assert len(llm.calls) == 1 and len(builds) == 1, (llm.calls, builds)
    assert {t: v["verdict"] for t, v in out["verdicts"].items()} == {"s1": "PASS", "s2": "PASS"}, out
    e.stop()


def test_the_dispatchers_validation_makes_one_call(tmp_path, builds):
    e = make_engine(validate_signals=True)
    e.start()
    e.project_name = "p"
    work = _place(tmp_path)
    agents = AgentRegistry(path=str(tmp_path / "agents.json"))
    agents.register("val-1", "llm-validator", workdir=str(work), project="p")
    T.create_task(e, "root", {"description": "the goal", "accepted_risks": REGISTER,
                              "criteria": [criterion("g", "G holds", check=[_check(i) for i in range(PINS)])]}, "alice")
    T.signal(e, "root", "ACCEPT", "alice")
    T.signal(e, "root", "DELIVER", "alice", result="built it", _recorded=committed(work))
    llm = _Counts(e)
    VAL.auto_validate(e, TaskId("root"), agents, _llm=llm, sign=False)
    assert len(llm.calls) == 1 and len(builds) == 1, (llm.calls, builds)
    assert (e.get_exec_verdict(TaskId("root")) or {}).get("verdict") == "PASS"
    e.stop()


def test_a_check_asked_by_hand_through_the_verb_builds_once(tmp_path, builds):
    """The hand door, as a person's agent asks it (`tools_llm.validate_result`): the same one build."""
    e = make_engine(validate_signals=True)
    e.start()
    work = _place(tmp_path)
    _rich(e, "h", work)
    llm = _Counts(e)
    TL._RAW_TOOLS["validate_result"](e, "h", workdir=str(work), _llm=llm)
    e.wait_idle()
    assert len(llm.calls) == 1 and len(builds) == 1, (llm.calls, builds)
    e.stop()
