"""The graph read names who issues the root: nothing else in it maps a root to its issuer (§10.1)."""
import gfso.tools as T
from gfso.core.types import AgentId, CriterionMapping, TaskId
from tests.support import REGISTER_SPLIT, make_engine, spec


def _read(issuer):
    """{id: node}, and the parties' names, of a root held by `pm` — handed to it by `issuer`, or self-assigned at None —
    with one part, as the graph reads whole and as the page draws it."""
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    try:
        if issuer:
            e.record_root_issuer(TaskId("root"), AgentId(issuer))
        e.assign_task(TaskId("root"), spec("goal", "g"), AgentId("pm"))
        e.wait_idle()
        e.decompose_task(TaskId("root"), [(TaskId("root.a"), spec("part", "pa"), AgentId("w"))],
                         criterion_mappings=[CriterionMapping("g", TaskId("root.a"))], register=REGISTER_SPLIT)
        e.wait_idle()
        reads = [T.graph_read(e, drawn=drawn) for drawn in (False, True)]
        return [({n["id"]: n for n in r["nodes"]}, {p["name"] for p in r["parties"]}) for r in reads]
    finally:
        e.stop()


def test_a_root_handed_over_names_the_one_who_issued_it_and_a_part_none():
    for got, parties in _read("boss"):
        assert got["root"]["issuer"] == "boss" and "boss" in parties, (got["root"], parties)
        assert "issuer" not in got["root.a"], got["root.a"]


def test_a_self_assigned_root_names_its_own_holder():
    for got, _ in _read(None):
        assert got["root"]["issuer"] == "pm", got["root"]
