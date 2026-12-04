"""What contact shows about the plan reaches the one whose move repairs it (docs/notes/OWN_PLAN_REPLANNING_MOVES.md).

Row GB_sql_database_tnkid4876: 0 CHALLENGE — the first-round packet never offered it and TECH_REPORT sent "a pinned check
contradicts the contract" to the system's maker, so a pin missing `-lm` travelled 24 min as BLOCK + 4 tech reports
(§11.3). What the validator might see beyond the written criteria is no part of its report: V is the AND of the written
ones (§2.3), and FM-1.f is read at contact by the executor's CHALLENGE and the issuer at his seam (§8.3) — so a report
naming such a find decides, records and asks exactly what one without it does.

CONTROLS (each breaks exactly its test): drop `CHALLENGE_WHEN` from `executor_packet` — the packet test; put "a pinned
check contradicts the contract" back into TECH_REPORT — the tech-report test; record a report's `outside` again — the
last test."""
from gfso import issuer as I
from gfso import tools as T
from gfso.core.types import TaskId
from gfso.issuer import issuer_context
from gfso.packets import TECH_REPORT, executor_packet
from tests.test_validate_result import _ValidatorLLM, _delivered_node, _eng, _fenced
import gfso.validate as VAL

SEEN = "a subquery in NOT IN (SELECT …) gives NULL"


def _entry(name: str) -> dict:
    return {"criterion": name, "verdict": "pass", "evidence": "ran it", "divergences": [],
            "observations": [{"behaviour": "the criterion holds", "command": f"check {name}", "printed": "it holds"}]}


def _validated(outside=None) -> tuple:
    e = _eng()
    _delivered_node(e, extra_dep=True)
    report = {"per_criterion": [_entry("flush"), _entry("holds")]}
    if outside is not None:
        report["outside"] = outside
    return e, VAL.validate_result(e, "n1", _llm=_ValidatorLLM(_fenced(report)))


def test_the_first_round_packet_offers_challenge_and_says_what_it_buys():
    e = _eng()
    T.create_task(e, "n", {"description": "link it", "criteria": [{"name": "c", "description": "links", "check": [
        {"behaviour": "links", "command": "cc main.c -o m", "expect": "ok"}]}]}, "alice")
    packet = executor_packet(e, e.graph.get_task(TaskId("n")), None)
    e.stop()
    assert "REWORKING" not in packet
    assert "Call `signal` with CHALLENGE, its `reason` naming the criterion" in packet
    assert "does not build or link as written" in packet and "reads an input that is empty or absent" in packet
    assert "installs a corrected contract" in packet and "returns the work unchanged" in packet
    assert "A BLOCK leaves the pin as it is" in packet


def test_a_defect_of_the_tasks_contract_is_a_challenge_not_a_tech_report():
    said = TECH_REPORT["description"]
    assert "pinned check contradicts the contract" not in said
    assert "is no tech report: it is the executor's CHALLENGE" in said


def test_a_find_beyond_the_criteria_is_no_part_of_the_verdict_nor_of_anyones_question():
    e, out = _validated([{"what": SEEN, "evidence": "SELECT 1 WHERE 1 NOT IN (SELECT 2) printed NULL"}])
    e0, out0 = _validated()
    try:
        assert (out["verdict"], out["failed_criteria"]) == (out0["verdict"], out0["failed_criteria"]) == ("PASS", [])
        assert "outside" not in out
        rec = e.get_exec_verdict(TaskId("n1"))
        assert "outside" not in rec and rec["per_criterion"] == e0.get_exec_verdict(TaskId("n1"))["per_criterion"]
        assert SEEN not in issuer_context(e, TaskId("goal"), "repair") and SEEN not in str(T.get_task(e, "goal"))
        assert [q for _, q in I.open_questions(e)] == [q for _, q in I.open_questions(e0)]
    finally:
        e.stop()
        e0.stop()
