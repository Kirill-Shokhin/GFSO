"""A report over several nodes is validated WHOLE before it is read per node; each node's failed list is its own entries'.

Critic V1 over the one validation pass (D-F2): reading a scope report node by node, a report that said FAIL while every
entry passed — naming nothing, or naming what is no criterion — gave every node a PASS claim, and the project closed
DONE on a report that decided nothing (Inv-3: a FAIL names its failed criteria; §2.3: ⊥ is not pass). And taking a
node's failed list from the report's bare names refused a correct PASS wherever two nodes share a criterion name —
two consumers of one producer both carried `dep__<producer>` while a Dep edge was one.
"""
from __future__ import annotations



import gfso.tools as T
import tests.test_one_session_carries_a_scope as S
from gfso.core.types import AgentId, Mode, State, TaskId
from gfso.decompose.build import build_graph_live
from gfso.roster import AgentRegistry
from tests.support import REGISTER, criterion, make_engine
from gfso.roster import publish_the_workforce
import gfso.validate as VAL


class _Says(S._LLM):
    """A scope validator answering with `report()` over whatever waits in VALIDATING."""

    def __init__(self, report):
        super().__init__()
        self._report = report

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        self.packets.append(user)
        self.calls.append({"duration_ms": 1, "output_tokens": 1})
        return self._report()



def _two_consumers_of_one_producer(tmp_path):
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    agents = AgentRegistry(path=str(tmp_path / "agents.json"))
    for aid, kind in (("exec-1", "llm-executor"), ("exec-2", "llm-executor"), ("val-1", "llm-validator")):
        agents.register(aid, kind, workdir=str(tmp_path), project="p")
    publish_the_workforce(e, agents.list())
    e.set_mode(Mode.AUTO, None, AgentId("user"))
    T.create_task(e, "root", {"description": "the goal", "accepted_risks": REGISTER, "criteria": [criterion("g", "G holds")]})
    e.wait_idle()
    kid = lambda i: {"id": i, "name": i, "description": f"part {i}", "volume": "~40 lines, 2 checks",
                     "fits_one_session": True, "criteria": [criterion(f"{i}_ok", f"{i} holds")]}
    build_graph_live({"name": "g", "root_criteria": [criterion("g", "G holds")], "subtasks": [kid("a"), kid("b"), kid("c")],
                      "mappings": [{"criterion": "g", "child_id": x} for x in "abc"],
                      "deps": [{"from": "a", "to": "b", "glue": "b reads a"}, {"from": "a", "to": "c", "glue": "c reads a"}],
                      "accepted_risks": REGISTER, "scope": [], "whole_volume": "~120 lines", "whole_fits_one_session": True},
                     "the goal", e, assignee=str(e.graph.get_task(TaskId("root")).assignee))
    e.wait_idle()
    return e, agents


def test_a_glue_failed_by_reading_it_fails_neither_consumer(tmp_path):
    """Two consumers of one producer each carried a bare `dep__a` entry. It was a shared criterion NAME, and a
    validator's fail of its glue sentence failed the consumer it was placed under (critic V1 kept it from failing the
    other). The edge is no criterion now (§2.7): neither consumer's contract lists it, so no report can fail it there, and
    a report over their own criteria passes each."""
    e, agents = _two_consumers_of_one_producer(tmp_path)
    assert {t: [c.name for c in e.graph.get_task(TaskId(t)).spec.criteria] for t in ("root.b", "root.c")} == {
        "root.b": ["b_ok"], "root.c": ["c_ok"]}
    S._drive(e, S._dispatcher(e, agents, S._LLM(S._delivered("root.a", "root.b", "root.c", "root")), S._NeverAnswers(), []),
             lambda: e.graph.get_state(TaskId("root")) == State.VALIDATING, rounds=60)
    for tid in ("root", "root.a", "root.b", "root.c"):
        e.claims.end_validation(S._free_claim(e, tid))

    def report():
        ents = [x for t in e.all_tasks() if t.state == State.VALIDATING for x in S._entries(e, t)]
        return S._fenced({"verdict": "PASS", "per_criterion": ents, "failed_criteria": []})
    out = VAL.validate_scope(e, "root", None, "val-1", _llm=_Says(report))
    assert (out["verdicts"]["root.b"]["verdict"], out["verdicts"]["root.c"]["verdict"]) == ("PASS", "PASS")
    e.stop()




