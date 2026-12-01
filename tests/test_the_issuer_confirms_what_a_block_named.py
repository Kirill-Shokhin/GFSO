"""The issuer's answer to a BLOCK confirms the producers it named that are real prerequisites, and retracts the rest.

§11.3: a BLOCK's provisional discovered edge is adopted into Dep only when the issuer's answer confirms it. The machine
issuer answered every block `external`, retracting a real prerequisite on a producer that had passed — q_Dep (§15.5)
then counted a real discovery as false. An id the block did not name is no answer to it: refused, nothing applied.
"""
import json

from gfso import issuer as I
from gfso import tools as T
from gfso.core.types import TaskId
from tests.support import criterion, make_engine, reviewer_passes, REGISTER


class _Answers:
    def __init__(self, answer):
        self.text, self.calls, self.prompts = "```json\n" + json.dumps(answer) + "\n```", [], []

    def complete(self, prompt, context=""):
        self.prompts.append(prompt)
        self.calls.append({"duration_ms": 1, "output_tokens": 1})
        return self.text

    def tag_last(self, stage):
        self.calls[-1]["stage"] = stage


def _blocked(names):
    """root -> {a, b, c}; b reads a (declared), c passed; a BLOCKs naming `names` — b cannot come first, so it is a's
    issuer's question."""
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "root", "criteria": [criterion("g", "G")]}, assignee="user")
    T.decompose(e, "root", [{"task_id": k, "spec": {"description": k, "criteria": [criterion("k" + k, k.upper())]},
                             "assignee": "worker", "covers": ["g"]} for k in ("a", "b", "c")], accepted_risks=REGISTER)
    T.add_dependency(e, "a", "b", glue="b reads a")
    T.signal(e, "c", "ACCEPT", "worker")
    T.signal(e, "c", "DELIVER", "worker", result="c done")
    reviewer_passes(e, TaskId("c"))
    T.signal(e, "c", "PASS", str(e.graph.issuer_of(TaskId("c"))))
    T.signal(e, "a", "ACCEPT", "worker")
    T.signal(e, "a", "BLOCK", "worker", reason="a needs " + ", ".join(names), blocker_task_ids=names)
    e.wait_idle()
    assert (TaskId("a"), "external") in I.open_questions(e)
    return e


def _answer(e, **answer):
    llm = _Answers({"move": "resolve_block", "justification": "read its contract", **answer})
    out = I.issuer_turn(e, TaskId("a"), "external", str(e.graph.issuer_of(TaskId("a"))), _llm=llm)
    e.wait_idle()
    return out, llm


def _edges(e):
    return {(str(x.from_id), str(x.to_id)): x for x in e._graph._storage.get_dep_edges() if str(x.to_id) == "a"}


def _adopted(e):
    return {(str(x.from_id), str(x.to_id)) for x in e._graph.dep_edges(adopted=True)}


def test_a_named_producer_that_passed_is_confirmed_and_the_other_retracts():
    e = _blocked(["c", "b"])
    out, llm = _answer(e, prerequisites=["c"])
    assert out["status"] == "applied", out
    assert ("c", "a") in _adopted(e) and not _edges(e)[("c", "a")].refuted
    assert _edges(e)[("b", "a")].refuted and ("b", "a") not in _adopted(e)
    assert e.graph.get_task(TaskId("a")).state.name == "EXECUTING"
    assert "`c` — DONE" in llm.prompts[0] and "`b` —" in llm.prompts[0]     # the packet shows what the block named
    e.stop()


def test_an_answer_naming_none_retracts_all():
    e = _blocked(["c", "b"])
    out, _ = _answer(e, prerequisites=[])
    assert out["status"] == "applied", out
    assert len(_edges(e)) == 2 and all(x.refuted for x in _edges(e).values())
    assert not {("c", "a"), ("b", "a")} & _adopted(e)
    e.stop()


def test_an_answer_silent_on_what_the_block_named_is_refused():
    """Left out, `prerequisites` would retract every named producer — the wholesale refutation this answer replaces."""
    e = _blocked(["c", "b"])
    out, _ = _answer(e)
    assert out["status"] == "refused" and "prerequisites" in out["why"], out
    assert e.graph.get_task(TaskId("a")).state.name == "BLOCKED"
    assert all(x.provisional for x in _edges(e).values())
    e.stop()


def test_an_answer_naming_what_the_block_did_not_is_refused():
    e = _blocked(["b"])
    out, _ = _answer(e, prerequisites=["c"])
    assert out["status"] == "refused" and "did not name" in out["why"], out
    assert e.graph.get_task(TaskId("a")).state.name == "BLOCKED"
    assert ("c", "a") not in _edges(e) and _edges(e)[("b", "a")].provisional
    e.stop()
