"""A settled part whose pinned check resolves on no tree is lifted by its decomposer's re-decomposition, never a ruling
(docs/notes/SETTLED_PART_UNRESOLVABLE_CHECK.md): past consumption REOPEN is refused and recovery is the issuer's
re-decomposition (§12.14, :1394), a settled child the re-admission leaves mapped to nothing is admitted (§11.5, :1135).
The `decompose` door merges what it is told with what stands (the 2026-08-21 damage), so it takes the unmap explicitly
(`unmap`). A live child left unmapped is CHECK-1b's orphan as before; a settled one leaves the parent's procedure, stays
DONE and is consumed. An honest lift and the 2026-10-04 escape (later work broke the part, it is unmapped) look the same
to the engine, so each unmap of a settled part is a record where the seam is signed (Thm 11): who, when, and the part's
last re-run on the parent's delivery — read by `checks_no_longer_run`, so `get_verdict`, `claim_drift`, `narrowed` and the
closure record say it.

CONTROLS: drop the `unmap` pruning in `tools.decompose` and the first test goes red; drop `record_unmaps` from
`admission.admit`, the record tests; read the unmap rows out of `validation.checks_no_longer_run`, the record test's
`get_verdict` half; drop `checks_no_longer_run` from `closures.closure_of`, its closure half; drop `record_stands` from
`validation.last_rerun`, the FAIL-and-rework test; read `parts_not_shown_holding` alone there, the other-criterion test;
read the verdict of record alone there instead of `observations`, the earlier-round test; take the newest reading in
place of the failing one among those standing, the any-order test. The re-run is read when the row is read, through the
protocol's own signals: frozen at the unmap, or read off one record, the rows went stale (critics over a7b9480, a27426f).

A validation in flight does not hold the unmap back (§12.16 (ii): a wait is no move of the decomposer's): its run reads
the parts' procedure its claim named when it began (`ValidationClaim.parts`) — the system's run of the pins, the merge
of what it printed and the record alike. Read again at landing, the merge dropped the part's failing observation and the
whole recorded a PASS its own run refuted; dated by the log instead, a run begun after an unmap that wrote no log entry
was held to the part (critic over c4aa9570). The mid-run tests drive `validate_result` itself over a real delivery.
CONTROLS: read `engine.parts_procedure` in the merge (`validate._validation_pass`) — the mid-run FAIL test; in
`record_exec_verdict` — its row; restore the admission's in-flight refusal — both mid-run tests. A FAIL's run answers
for its coverage too: read the coverage it refuted off the log (`validation.coverage_refuted`) — the repaired
re-delivery after a mid-run unmap; keep its record standing on the tree in `standing_check` — the unchanged one."""
import dataclasses as dc
import json
import subprocess
from pathlib import Path

import pytest

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from gfso import tools as T
from gfso import tools_llm as TL
from gfso import validate as VAL
from gfso.adapters.execution import LocalExecution
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import AgentId, CriterionMapping, DoneReason, Signal, SignalData, State, TaskId
from gfso.engine.closures import closure_of
from gfso.engine.verdicts import OBSERVATIONS, ledger_write, observations
from gfso.mcp.server import _bind
from tests.engines import old_record
from tests.support import REGISTER, committed, criterion, derivations, make_engine
from tests.test_validate_result import _fenced

ROOT, A = TaskId("root"), TaskId("root.a")
#: the whole's issuer: a machine, `boss`, whose part of the goal the person set her the whole is — a goal the person
#: sets is his to accept and sign (§10.1, §10.2), and the whole's FAIL here is its issuer's move
ISSUER = "boss"


def _alices_whole(e, criteria):
    """alice's whole `root`: boss's part of the goal the person set her."""
    T.create_task(e, "goal", {"description": "the goal", "criteria": [criterion("top")]}, assignee=ISSUER)
    T.signal(e, "goal", "ACCEPT", ISSUER)
    T.decompose(e, "goal", [{"task_id": "root", "spec": {"description": "goal", "criteria": criteria},
                             "assignee": "alice", "covers": ["top"]}], accepted_risks=REGISTER, agent=ISSUER)
    e.wait_idle()


def _settled(e, tid):
    e._graph.save_task(dc.replace(e.graph.get_task(TaskId(tid)), state=State.DONE, done_reason=DoneReason.PASS))
UNMAP_A = [{"criterion_name": "g", "child_id": "root.a"}]


def _kid(cid, covers, *names):
    return {"task_id": cid, "assignee": "carol", "covers": list(covers),
            "spec": {"description": cid, "criteria": [criterion(n) for n in names or (cid.split(".")[-1],)]}}


def _split(e, *kids, agent="alice", **kw):
    """alice's split of the root; its kids' pins shown without the work, as a split after the whole's delivery needs
    (`engine.blind`)."""
    out = TL.TOOLS["decompose"](e, parent_id="root", agent=agent, accepted_risks=REGISTER, children=list(kids),
                                derivations=derivations(*(c["name"] for k in kids for c in k["spec"]["criteria"])), **kw)
    e.wait_idle()
    return out


def _whole(*crits, settle=True):
    """alice's root; carol's root.a covering g, settled."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    _alices_whole(e, [criterion(c) for c in crits or ("g",)])
    _split(e, _kid("root.a", crits or ("g",)))
    if settle:
        _settled(e, "root.a")
    return e


def _pins(e, crit="g"):
    return {p.command for c in e.parts_procedure(ROOT).get(crit, ()) for p in c.check}


def test_unmap_takes_a_settled_parts_checks_off_its_whole_and_leaves_it_done_and_consumed():
    e = _whole()
    assert _pins(e), "the settled part's check is not demanded of its whole to begin with"
    out = _split(e, _kid("root.b", ["g"]), unmap=UNMAP_A)
    assert not (isinstance(out, dict) and out.get("error")), out
    assert not _pins(e), "the unmapped settled part's check is still run over the whole's delivery"
    a = e.graph.get_task(A)
    assert a.state == State.DONE and e.graph.is_consumed(a) and e.reopen_refusal(A)
    assert ("g", "root.b") in {(m.criterion_name, str(m.child_id)) for m in e.graph.get_task(ROOT).criterion_mappings}
    e.stop()


def test_unmap_of_a_live_child_leaves_an_orphan_and_is_refused():
    e = _whole(settle=False)
    out = _split(e, _kid("root.b", ["g"]), unmap=UNMAP_A)
    assert isinstance(out, dict) and (out.get("refused") or out.get("error")) and "CHECK-1b" in str(out), out
    assert not e.graph.get_task(TaskId("root.b")), "a refused admission issued a child"
    e.stop()


def test_unmap_left_out_a_child_added_merges_with_the_coverage_that_stands():
    e = _whole("g", "h")
    _split(e, _kid("root.b", ["h"]))
    pairs = {(m.criterion_name, str(m.child_id)) for m in e.graph.get_task(ROOT).criterion_mappings}
    assert {("g", "root.a"), ("h", "root.a"), ("h", "root.b")} <= pairs, pairs
    assert _pins(e, "g") and e.claim_drift(ROOT)["checks_no_longer_run"] == []
    e.stop()


def test_unmap_is_the_decomposers_move_alone():
    e = _whole()
    out = _split(e, _kid("root.b", ["g"]), unmap=UNMAP_A, agent="mallory")
    assert (out.get("refused") or out.get("error")) and "alice" in str(out), out
    assert _pins(e), "a foreign unmap took the settled part's check off"
    e.stop()


def test_unmap_of_a_pair_that_does_not_stand_is_refused_not_ignored():
    e = _whole()
    out = _split(e, _kid("root.b", ["g"]), unmap=[{"criterion_name": "g", "child_id": "root.zz"}])
    assert (out.get("refused") or out.get("error")) and "root.zz" in str(out), out
    e.stop()


def _verdict_on_the_whole(e, verdict, per_criterion, by="validator"):
    """The whole's verdict recorded by the engine's own writer, its accounting of the parts' checks with it; each of the
    whole's own pinned checks reported run and holding."""
    own = {c.name: [{"id": probe_id(c.name, p), "behaviour": p.behaviour, "command": p.command, "expect": p.expect,
                     "held": True} for p in c.check] for c in e.graph.get_task(ROOT).spec.criteria}
    per_criterion = [{**x, "probe": own[x["criterion"]] + x.get("probe", [])} for x in per_criterion]
    failed = [x["criterion"] for x in per_criterion if x["verdict"] == "fail"]
    out = e.record_exec_verdict(ROOT, verdict, failed, by, per_criterion=per_criterion)
    assert str(out["verdict"]) == verdict, out
    return out


def _the_parts_check(e, crit="g"):
    (pid,) = [probe_id(c.name, p) for c in e.parts_procedure(ROOT)[crit] for p in c.check]
    return pid


def _cited(pid, held):
    """The part's check cited as the validator's packet asks: its id and whether it held — the record writes out its
    pinned command, expectation and behaviour (`accounting.with_part_observations`)."""
    return {"id": pid, "held": held}


def test_unmap_record_names_the_decomposer_the_time_and_the_parts_last_rerun():
    e = _whole()
    # …the whole delivered and its validation did not show the part's check holding there (the live case's plain FAIL)
    _verdict_on_the_whole(e, "FAIL", [{"criterion": "g", "verdict": "fail", "evidence": "x"}])
    commands = _pins(e)
    _split(e, _kid("root.b", ["g"]), unmap=UNMAP_A)
    rows = T.get_verdict(e, "root")["checks_no_longer_run"]
    assert {r["command"] for r in rows} == commands, rows
    (row,) = rows
    assert row["decided_by"] == "alice" and row["at"] and row["node"] == "root" and row["criterion"] == "g", row
    assert row["part"] == "root.a" and row["rerun"] == "failing" and "while failing" in row["says"], row
    drift = e.claim_drift(ROOT)
    assert drift["checks_no_longer_run"] == rows and drift["narrowed"] is None, drift
    _settled(e, "root")
    assert closure_of(e, ROOT)["checked_by"]["checks_no_longer_run"] == rows
    e.stop()


def test_unmap_record_of_a_part_no_delivery_re_ran_says_so():
    e = _whole()
    _split(e, _kid("root.b", ["g"]), unmap=UNMAP_A)
    (row,) = e.checks_no_longer_run(ROOT)
    assert row["rerun"] == "never re-run" and row["rerun_record"] is None and "never re-run" in row["says"], row
    e.stop()


def _signal(e, sig, **kw):
    """The whole's signal, its executor's or its issuer's verdict."""
    by = ISSUER if sig in (Signal.PASS, Signal.FAIL) else "alice"
    out = e.send_signal(SignalData(signal=sig, task_id=ROOT, source=AgentId(by), **kw))
    e.wait_idle()
    assert out is None or not out.rejected, out
    return out


def _delivered(e):
    """The whole delivered by its executor through the protocol's signals, to VALIDATING."""
    if e.graph.get_task(ROOT).state == State.OFFERED:
        _signal(e, Signal.ACCEPT)
    _signal(e, Signal.DELIVER, result="the whole")
    assert e.graph.get_task(ROOT).state == State.VALIDATING, e.graph.get_task(ROOT).state


def test_unmap_record_of_a_failing_part_survives_the_fail_and_its_rework():
    """The ordinary flow: the whole's FAIL shows the part not holding, the FAIL signal moves the whole to rework (a new
    generation), and its decomposer unmaps the part. Read off the record of record alone, the row said «not re-run» —
    the escape the record exists to name went unnamed (critic over a7b9480)."""
    e = _whole()
    _delivered(e)
    _verdict_on_the_whole(e, "FAIL", [{"criterion": "g", "verdict": "fail", "evidence": "broke",
                                       "probe": [_cited(_the_parts_check(e), False)]}])
    _signal(e, Signal.FAIL, result="g failed", failed_criteria=["g"])
    assert e.graph.get_task(ROOT).state == State.REWORKING
    _split(e, _kid("root.b", ["g"]), unmap=UNMAP_A)
    (row,) = e.checks_no_longer_run(ROOT)
    assert row["rerun"] == "failing" and not row["rerun_on_this_delivery"], row
    assert "last re-run: failing on the whole's delivery of" in row["says"] and "(iteration 0)" in row["says"], row
    assert "not re-run on this delivery" in row["says"] and row["rerun_record"]["verdict"] == "FAIL", row
    e.stop()


def test_unmap_record_of_a_part_held_on_an_earlier_round_is_not_held_on_this_delivery():
    """A PASS of round 0 credits the part, the part is unmapped, the whole is reworked and validated again at round 1 —
    where the part's check is no longer run. Frozen at the unmap, the row went on saying «held on this delivery»."""
    e = _whole()
    _delivered(e)
    _verdict_on_the_whole(e, "PASS", [{"criterion": "g", "verdict": "pass", "evidence": "ran",
                                       "probe": [_cited(_the_parts_check(e), True)]}])
    _split(e, _kid("root.b", ["g"]), unmap=UNMAP_A)
    (row,) = e.checks_no_longer_run(ROOT)
    assert row["rerun"] == "held" and row["rerun_on_this_delivery"] and "holding on this delivery" in row["says"], row
    _verdict_on_the_whole(e, "FAIL", [{"criterion": "g", "verdict": "fail", "evidence": "b's half is missing"}])
    _signal(e, Signal.FAIL, result="g failed", failed_criteria=["g"])
    _delivered(e)
    _verdict_on_the_whole(e, "FAIL", [{"criterion": "g", "verdict": "fail", "evidence": "still"}])
    (row,) = e.checks_no_longer_run(ROOT)
    assert row["rerun"] == "held" and not row["rerun_on_this_delivery"], row
    assert "holding on this delivery" not in row["says"] and "(iteration 0), not re-run on this delivery" in row["says"], row
    assert row["rerun_record"]["iteration"] == 0 and e.graph.get_task(ROOT).iteration == 1, row
    e.stop()


def test_unmap_record_of_a_voided_pass_is_not_held_on_this_delivery():
    e = _whole()
    _delivered(e)
    _verdict_on_the_whole(e, "PASS", [{"criterion": "g", "verdict": "pass", "evidence": "ran",
                                       "probe": [_cited(_the_parts_check(e), True)]}])
    e._graph.void_pending_pass(ROOT, "the delivery no longer stands")
    _split(e, _kid("root.b", ["g"]), unmap=UNMAP_A)
    (row,) = e.checks_no_longer_run(ROOT)
    assert row["rerun"] == "held" and not row["rerun_on_this_delivery"] and "not re-run on this delivery" in row["says"], row
    e.stop()


def test_unmap_record_stands_whichever_door_admits_and_leaves_with_the_pair_mapped_again():
    """The engine's own door installs a full set (the refine path): leaving the settled part out there is the same act,
    on the same record. Mapped again, its check runs again and the row leaves."""
    e = _whole()
    kid = _kid("root.b", ["g"])
    e.decompose_task(ROOT, [(TaskId("root.b"), T._named_spec(e, kid), "carol")], [CriterionMapping("g", TaskId("root.b"))])
    e.wait_idle()
    (row,) = e.checks_no_longer_run(ROOT)
    assert row["decided_by"] == "alice" and row["part"] == "root.a", row
    T.TOOLS["map_criterion"](e, "root", "root.a", "g", agent="alice")
    assert e.checks_no_longer_run(ROOT) == [] and _pins(e)
    e.stop()


def test_unmap_record_of_a_part_shown_holding_says_it_held():
    e = _whole()
    _verdict_on_the_whole(e, "PASS", [{"criterion": "g", "verdict": "pass", "evidence": "ran",
                                       "probe": [_cited(_the_parts_check(e), True)]}])
    _split(e, _kid("root.b", ["g"]), unmap=UNMAP_A)
    (row,) = e.checks_no_longer_run(ROOT)
    assert row["rerun"] == "held" and "holding" in row["says"], row
    assert row["rerun_record"]["verdict"] == "PASS" and row["rerun_record"]["log_at"] is not None, row
    e.stop()


def test_unmap_record_of_a_check_shown_failing_under_another_criterion_reads_failing():
    """`parts_not_shown_holding` names only the criteria a report fails that rest on the part; a check reported not
    holding under another one is failing on this delivery all the same (critic over b1db1bb)."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    _alices_whole(e, [criterion("g"), criterion("h")])
    _split(e, _kid("root.a", ["g"]), _kid("root.c", ["h"]))
    _settled(e, "root.a")
    _verdict_on_the_whole(e, "FAIL", [{"criterion": "g", "verdict": "pass", "evidence": "ran"},
                                      {"criterion": "h", "verdict": "fail", "evidence": "broke",
                                       "probe": [_cited(_the_parts_check(e), False)]}])
    _split(e, _kid("root.b", ["g"]), unmap=UNMAP_A)
    (row,) = e.checks_no_longer_run(ROOT)
    assert row["rerun"] == "failing" and "while failing" in row["says"], row
    e.stop()


def _appointed():
    """A SOLO whole the person appointed ann to check, delivered: ann's record is the verdict of record, a passer-by's
    lands on the ledger beside it."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    old_record(e, "solo")
    e.workforce.publish_roster({"ann": "external"})
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]})
    T.decompose(e, "root", [{"task_id": "root.a", "spec": {"description": "a", "criteria": [criterion("a")]},
                             "assignee": "user", "covers": ["g"]}], accepted_risks=REGISTER)
    e.wait_idle()
    _settled(e, "root.a")
    e.set_checker(ROOT, "ann", AgentId("user"), "ann checks it", on_his_page=True)
    T.signal(e, "root", "ACCEPT", "user")
    e.wait_idle()
    T.signal(e, "root", "DELIVER", "user", result="the whole")
    e.wait_idle()
    return e


def test_unmap_record_reads_a_failing_run_on_this_delivery_whoever_recorded_it_and_in_any_order():
    """Two runs on one delivery — the appointed party's and a passer-by's — one shows the part failing. Read off the
    newest record and «on this delivery» only off the verdict of record, the row said «holding on this delivery» with the
    failing run unmentioned, or «failing … not re-run on this delivery», false (critic over a27426f)."""
    for first, then in ((("validator", "FAIL"), ("ann", "PASS")), (("ann", "PASS"), ("validator", "FAIL"))):
        e = _appointed()
        for who, v in (first, then):
            _verdict_on_the_whole(e, v, [{"criterion": "g", "verdict": v.lower(), "evidence": "ran",
                                          "probe": [_cited(_the_parts_check(e), v == "PASS")]}], by=who)
        T.decompose(e, "root", [{"task_id": "root.b", "spec": {"description": "b", "criteria": [criterion("b")]},
                                 "assignee": "user", "covers": ["g"]}], accepted_risks=REGISTER, unmap=UNMAP_A)
        e.wait_idle()
        (row,) = e.checks_no_longer_run(ROOT)
        assert row["rerun"] == "failing" and row["rerun_on_this_delivery"], (first, row)
        assert "unmapped while failing on this delivery" in row["says"], (first, row)
        e.stop()


#: the whole's own pinned check and its sibling part's, holding on the delivery; the unmapped part's, failing there: the
#: whole's executor broke it
WHOLE = {"behaviour": "the whole says so", "command": "cat whole.txt", "expect": "whole", "exact": True}
SIBLING = {"behaviour": "the sibling holds", "command": "cat b.txt", "expect": "b holds", "exact": True}
PART = {"behaviour": "the part holds", "command": "cat part.txt", "expect": "part holds", "exact": True}


class _Validator:
    """A validator passing `g` on the whole's own check — no part's it cites —, making `during` while it runs: what the
    system's own run of the pins printed is laid over its report by the engine (`with_engine_observations`)."""
    def __init__(self, during=lambda: None):
        self.during, self.calls, self.last_tool_calls, self.on_tick, self.stage_hint = during, [], {"Bash": 1}, None, ""

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        subprocess.run([LocalExecution().shell(), "-c", WHOLE["command"]], cwd=cwd, capture_output=True)
        self.during()
        self.calls.append({"duration_ms": 1, "input_tokens": 1, "output_tokens": 1})
        return _fenced({"per_criterion": [
            {"criterion": "g", "verdict": "pass", "evidence": "it says whole", "divergences": [],
             "observations": [{"behaviour": WHOLE["behaviour"], "command": WHOLE["command"], "printed": "whole"}]}]})

    def tag_last(self, stage):
        self.calls[-1]["stage"] = stage


def _a_whole_over_a_broken_part(tmp_path):
    """alice's root, delivered, its own check holding there; carol's root.a and root.b covering g, settled — root.b's
    check holding on the delivery, root.a's failing."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    _alices_whole(e, [criterion("g", check=[WHOLE])])
    _split(e, *({**_kid(cid, ["g"]), "spec": {"description": cid, "criteria": [criterion(cid[-1], check=[pin])]}}
                for cid, pin in (("root.a", PART), ("root.b", SIBLING))))
    _settled(e, "root.a")
    _settled(e, "root.b")
    place = tmp_path / ".gfso-nodes-p" / "root"
    place.mkdir(parents=True)
    for name, text in (("whole.txt", "whole"), ("b.txt", "b holds"), ("part.txt", "part broken")):
        (place / name).write_text(text + "\n")
    T.signal(e, "root", "ACCEPT", "alice")
    T.signal(e, "root", "DELIVER", "alice", result="the whole, part.txt rewritten", _recorded=committed(place))
    e.wait_idle()
    assert e.graph.get_task(ROOT).state == State.VALIDATING, e.graph.get_task(ROOT).state
    return e, str(place)


def _unmap(e):
    """alice leaves root.a mapped to nothing, root.b standing under g: an act issuing no child."""
    out = _split(e, unmap=UNMAP_A)
    assert not (isinstance(out, dict) and (out.get("refused") or out.get("error"))), out
    assert not _pins(e) - {SIBLING["command"]}, "the unmap was not admitted"


def test_unmap_admitted_mid_validation_keeps_the_runs_failing_observation_of_the_part(tmp_path):
    """The 2026-10-04 escape on the instrument's own path: the system's run of the pins observes the part's check failing,
    the decomposer unmaps the part while the validator runs, and the report lands passing. The unmap is admitted — a wait
    is no move of his (§12.16 (ii)) — and the run's FAIL stands on the record, the row reading it failing on this delivery."""
    e, place = _a_whole_over_a_broken_part(tmp_path)
    pid = probe_id("root.a/a", e.graph.get_task(A).spec.criteria[0].check[0])
    out = VAL.validate_result(e, "root", workdir=place, _llm=_Validator(lambda: _unmap(e)))
    assert e.checks_no_longer_run(ROOT), "the unmap was not made while the validation ran"
    assert out["verdict"] == "FAIL" and out["failed_criteria"] == ["g"], out
    assert json.loads(e._storage.get_exec_verdict(ROOT))["parts_read"].get(pid) == "failing"
    (row,) = e.checks_no_longer_run(ROOT)
    assert row["rerun"] == "failing" and row["rerun_on_this_delivery"] and "while failing" in row["says"], row
    e.stop()


def test_a_validation_begun_after_the_unmap_is_not_held_to_the_unmapped_part(tmp_path):
    """The part unmapped on the delivery in hand, nothing logged between the act and the next run: that run neither runs
    nor demands the part's check, and its PASS is no ⊥ for want of it — dated by the log instead, the act writing no entry
    past its own, the run was held to the part (critic over c4aa9570)."""
    e, place = _a_whole_over_a_broken_part(tmp_path)
    _unmap(e)
    out = VAL.validate_result(e, "root", workdir=place, _llm=_Validator())
    assert out["verdict"] == "PASS", out
    (row,) = e.checks_no_longer_run(ROOT)
    assert row["rerun"] == "never re-run", row
    e.stop()


def _redelivered(e, place, then=lambda: None, repaired=True):
    """The whole's FAIL signed, `then`, and its executor re-delivers — the part's file repaired, or the tree as it was."""
    _signal(e, Signal.FAIL, result="g failed", failed_criteria=["g"])
    assert e.graph.get_task(ROOT).state == State.REWORKING
    then()
    if repaired:
        (Path(place) / "part.txt").write_text("part holds\n")
    return T.signal(e, "root", "DELIVER", "alice", result="the whole again", _recorded=committed(place))


def _logged_then_unmapped(e):
    """An entry logged after the run began — a DELIVER the settled root.b refuses —, then the unmap."""
    T.signal(e, "root.b", "DELIVER", "carol", result="again")
    e.wait_idle()
    _unmap(e)


@pytest.mark.parametrize("repaired", [True, False])
@pytest.mark.parametrize("unmap_mid_run", [True, "after an entry", False])
def test_a_fail_through_a_part_unmapped_mid_run_is_repaired_by_the_wholes_executor(tmp_path, unmap_mid_run, repaired):
    """The run held g to root.a and root.b and showed root.a not holding: the delivery broke the part, and the whole's
    executor repairs it. Read by log position, the coverage that FAIL refuted was the one after the unmap — the run's
    start, the unmap and the FAIL share one place in the log, a re-admission writing no entry — so it read «g covered by
    root.b, untouched» and refused the repaired re-delivery as a refuted decomposition, a refusal no move lifts
    (§12.16 (ii); critic over 651963ab). The coverage a FAIL refuted is what its run held each criterion to. With an
    entry logged between the run's start and the unmap, the split's move dated after the record took the record off the
    tree first and the signed FAIL alone kept the unchanged tree refused (critic over 507965c2). Control: the same unmap
    after the FAIL is signed."""
    e, place = _a_whole_over_a_broken_part(tmp_path)
    during = {True: lambda: _unmap(e), "after an entry": lambda: _logged_then_unmapped(e)}.get(unmap_mid_run, lambda: None)
    out = VAL.validate_result(e, "root", workdir=place, _llm=_Validator(during))
    assert out["verdict"] == "FAIL" and out["failed_criteria"] == ["g"], out
    got = _redelivered(e, place, then=lambda: unmap_mid_run or _unmap(e), repaired=repaired)
    e.wait_idle()
    assert not (isinstance(got, dict) and (got.get("error") or got.get("refused"))), got
    assert e.graph.get_task(ROOT).state == State.VALIDATING, (e.graph.get_task(ROOT).state, got)
    e.stop()


def test_unmap_record_of_a_run_recorded_before_the_reading_existed_says_unknown():
    e = _whole()
    _delivered(e)
    _verdict_on_the_whole(e, "PASS", [{"criterion": "g", "verdict": "pass", "evidence": "ran",
                                       "probe": [_cited(_the_parts_check(e), True)]}])
    ledger_write(e._storage, ROOT, OBSERVATIONS, [{k: v for k, v in r.items() if k != "parts_read"}
                                                  for r in observations(e._storage, ROOT)])
    e._storage.store_exec_verdict(ROOT, json.dumps({k: v for k, v in json.loads(e._storage.get_exec_verdict(ROOT)).items()
                                                    if k != "parts_read"}))
    _split(e, _kid("root.b", ["g"]), unmap=UNMAP_A)
    (row,) = e.checks_no_longer_run(ROOT)
    assert row["rerun"] == "unknown" and "never re-run" not in row["says"] and "predates" in row["says"], row
    # …and the signer reads where that record stands and what it was: the page repeats `says` verbatim
    rec = row["rerun_record"]
    where = "on this delivery" if row["rerun_on_this_delivery"] else "not re-run on this delivery"
    assert where in row["says"] and f"last record: {rec['verdict']} of {rec['ts']}" in row["says"], row
    e.stop()


def test_unmap_reaches_the_agent_over_mcp():
    e = _whole()
    srv = FastMCP("p")
    srv.add_tool(_bind(e, TL.TOOLS["decompose"]), name="decompose")
    got = {}

    async def main():
        async with create_connected_server_and_client_session(srv._mcp_server, raise_exceptions=False) as c:
            got["schema"] = next(t.inputSchema for t in (await c.list_tools()).tools if t.name == "decompose")
    try:
        anyio.run(main)
    finally:
        e.stop()
    assert "unmap" in got["schema"]["properties"], got["schema"]
