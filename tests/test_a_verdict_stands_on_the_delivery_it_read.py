"""A verdict stands on the delivery its run read — its commit and its report — and on no other (§10.2, §11.3).

Measured 2026-12-03: `validate_result` called on a node in REWORKING validated the commit that had already failed; the new
DELIVER came while it ran, and its FAIL was recorded as current for that delivery, the frontier telling the issuer to
sign it. A node's generation moves at the FAIL, not at the DELIVER after it, so the run and the new delivery shared one.

CONTROLS: `delivered_since` → False (`engine/validation.py`) — the late-verdict tests go red; `delivery` without the
DELIVER's place (`engine/claims.py`) — the slot test; drop the `awaits_its_verdict` refusal (`validate.py`) — the
rework tests; drop the tree clause of `of_this_delivery` — the before-delivery test; drop `not superseded and` before
`_of_record_by` — the kept-verdict test; drop the `delivered_since` check before `record_rejected_report`, or the one in
`_keep_a_report_that_decided_nothing` — the ⊥ tests; drop the `stale` arm of `auto_validate_scope`, or of `_record_node` — the scope tests; read the
generation alone in `standing_check` — the seam that records no tree; drop `not superseded` before
`displaces_a_refutation` — the kept PASS; drop the `claim.key != read` refusal — the race; drop the refusal of another
report — the typed one; `_an_earlier_round_of_his` → False in `read_an_earlier`, or `StaleRun` for a run naming its tree
— the late check at his seam; DELIVER named in ESCALATED — the rework used up; drop the states of
`awaits_its_verdict` — the delivery that waits no more; read `delivery` before the log's place — the claim."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import gfso.tools as T
import gfso.validate as VAL
from gfso.core.types import Signal, SignalData, TaskId
from gfso.engine import validation as V
from gfso.engine.verdicts import observations
from tests.support import REGISTER, criterion
from tests.test_a_seam_he_issues_is_checked_by_the_validator import (  # noqa: F401 — `_home` is the fixture
    SEAM, _checked, _delivers, _fails as _seam_fails, _home, _issued)
from tests.test_validate_result import _delivered_node, _eng, _fenced

N = TaskId("n1")


def _entries(verdict="pass"):
    return [{"criterion": c, "verdict": verdict if c == "flush" else "pass", "evidence": "ran it", "divergences": [],
             "observations": [{"behaviour": "the criterion holds", "command": f"check {c}", "printed": "it holds"}]}
            for c in ("flush", "holds")]


class _Validator:
    """A validator during whose run `meanwhile` happens."""
    def __init__(self, entries=None, meanwhile=lambda: None, text=None):
        self.text, self.meanwhile = text or _fenced({"per_criterion": entries or _entries()}), meanwhile
        self.calls, self.last_tool_calls, self.on_tick, self.stage_hint = [], {"Bash": 1}, None, ""

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        self.calls.append({"duration_ms": 1, "input_tokens": 1, "output_tokens": 1})
        self.meanwhile()
        return self.text

    def tag_last(self, stage):
        self.calls[-1]["stage"] = stage


def _again(e, result="the repaired nail at wall.md:9"):
    assert T.signal(e, "n1", "DELIVER", "alice", result=result)["accepted"]
    e.wait_idle()


def _fails(e):
    assert T.signal(e, "n1", "FAIL", "alice", failed_criteria=["flush"], reason="not flush")["accepted"]
    e.wait_idle()


def _reworked():
    e = _eng()
    _delivered_node(e)
    _fails(e)
    return e


def _lands(e, claim, entries=None):
    """The run `claim` began, recorded now."""
    return VAL._record_node(e, e.graph.get_task(N), [VAL.as_recorded(x) for x in entries or _entries("fail")], "val-1",
                            SimpleNamespace(last_tool_calls={"Bash": 1}, _model="m"), claim, None, "", None)


@pytest.mark.parametrize("word", ["fail", "pass"])
def test_a_verdict_of_a_run_begun_in_rework_answers_no_delivery_made_while_it_ran(word):
    e = _reworked()
    claim = e.claims.begin_validation(N)
    _again(e)
    out = _lands(e, claim, _entries(word))
    assert out["verdict"] is None and out["stale"], out
    assert e.current_exec_verdict(N) is None, "offered for signature on a delivery it did not read"
    step = next(s for s in T.next_steps(e)["steps"] if s["task_id"] == "n1")
    assert "SIGN THE VERDICT" not in step["directive"], step
    (kept,) = observations(e._storage, N)
    assert kept["verdict"] == word.upper(), "the earlier delivery's verdict is gone from the record"
    e.stop()


def test_the_delivery_made_meanwhile_gets_its_own_run():
    e = _reworked()
    claim = e.claims.begin_validation(N)
    _again(e)
    assert not e.claims.validation_in_flight(N), "the earlier delivery's run holds the new delivery's slot"
    mine = e.claims.begin_validation(N)
    assert mine is not None
    e.claims.end_validation(claim)
    assert e.claims.validation_in_flight(N), "the earlier run's end let the new delivery's slot go"
    e.claims.end_validation(mine)
    e.stop()


def test_the_new_deliverys_verdict_is_not_overwritten_by_the_earlier_ones():
    e = _reworked()
    claim = e.claims.begin_validation(N)
    _again(e)
    assert VAL.validate_result(e, "n1", _llm=_Validator())["verdict"] == "PASS"
    _lands(e, claim)
    assert e.current_exec_verdict(N)["verdict"] == "PASS"
    assert e.overruled_verdict(N) is None, "a disagreement no two records of one delivery have"
    assert T.signal(e, "n1", "PASS", "alice")["accepted"]
    e.stop()


def test_an_earlier_deliverys_record_is_not_the_one_the_new_verdict_overruled():
    """A record of the same generation from before the DELIVER, seated by an earlier version of the engine."""
    e = _reworked()
    e.record_exec_verdict(N, "FAIL", ["flush"], "val-1", per_criterion=[VAL.as_recorded(x) for x in _entries("fail")])
    _again(e)
    assert VAL.validate_result(e, "n1", _llm=_Validator())["verdict"] == "PASS"
    assert e.overruled_verdict(N) is None
    e.stop()


def _signed(monkeypatch) -> list:
    """What the dispatcher signs, whoever issues the node."""
    out: list = []
    monkeypatch.setattr(VAL, "_signal", lambda e, t, sig, *a, **k: out.append(sig.name) or True)
    return out


def test_the_dispatchers_validation_signs_nothing_on_a_delivery_it_did_not_read(monkeypatch):
    """Its run validated the first delivery; the issuer FAILed it and the repair came while it ran. The old FAIL signed on
    the repair sent good work back."""
    e = _eng()
    _delivered_node(e)
    signed = _signed(monkeypatch)
    monkeypatch.setattr(VAL, "_which_instrument_validates", lambda *a: "val-1")
    agents = SimpleNamespace(get=lambda *a: {}, validator_for=lambda *a, **k: "val-1")
    monkeypatch.setattr(VAL, "validator_workdir", lambda *a, **k: None)
    said = VAL.auto_validate(e, N, agents, _llm=_Validator(_entries("fail"), lambda: (_fails(e), _again(e))))
    assert said == "rejected" and not signed, (said, signed)
    assert e.current_exec_verdict(N) is None
    e.stop()


def _scope(e, monkeypatch, llm):
    monkeypatch.setattr(e, "scope_members", lambda top: [e.graph.get_task(N)])
    monkeypatch.setattr(VAL, "_which_instrument_validates", lambda *a: "val-1")
    monkeypatch.setattr(VAL, "validator_workdir", lambda *a, **k: None)
    return VAL.auto_validate_scope(e, N, SimpleNamespace(get=lambda *a: {}), _llm=llm)


def test_a_scopes_validation_signs_nothing_on_a_delivery_it_did_not_read(monkeypatch):
    e = _eng()
    _delivered_node(e)
    signed = _signed(monkeypatch)
    llm = _Validator([{**x, "task_id": "n1"} for x in _entries("fail")], lambda: (_fails(e), _again(e)))
    assert _scope(e, monkeypatch, llm) == "rejected"
    assert not signed and e.current_exec_verdict(N) is None
    e.stop()


def test_a_scopes_unread_report_of_an_earlier_delivery_waits_out_no_limit(monkeypatch):
    e = _eng()
    _delivered_node(e)
    assert _scope(e, monkeypatch, _Validator(meanwhile=lambda: (_fails(e), _again(e)), text="no report")) == "rejected"
    assert e.refusals_on_this_delivery(N) == 0
    e.stop()


def test_an_earlier_deliverys_pass_is_kept_beside_a_fail_of_the_new_one():
    e = _reworked()
    claim = e.claims.begin_validation(N)
    _again(e)
    assert VAL.validate_result(e, "n1", _llm=_Validator(_entries("fail")))["verdict"] == "FAIL"
    assert _lands(e, claim, _entries())["stale"]
    assert e.current_exec_verdict(N)["verdict"] == "FAIL"
    assert [r["verdict"] for r in observations(e._storage, N)] == ["FAIL", "PASS"]
    e.stop()


def test_at_his_seam_that_records_no_tree_an_earlier_deliverys_record_is_no_check(tmp_path):
    e, _ = _issued(tmp_path, staffed=False)
    t = e.graph.get_task(TaskId(SEAM))
    _seam_fails(e)
    assert V.standing_check(e.graph, e._audit, t, None) is not None
    _delivers(e)
    t = e.graph.get_task(TaskId(SEAM))
    assert V.standing_check(e.graph, e._audit, t, None) is None
    assert not V.observation_standing(e.graph, t, e._audit)["fails"]
    e.stop()


@pytest.mark.parametrize("text", [None, "no report"])
def test_a_bottom_of_an_earlier_delivery_counts_nothing_against_the_new_one(monkeypatch, text):
    """A report that decided nothing, or did not parse, is the earlier delivery's: the new one keeps its first ask."""
    e = _eng()
    _delivered_node(e)
    nothing = [{**x, "observations": []} for x in _entries()]
    out = VAL.validate_result(e, "n1", _llm=_Validator(nothing, lambda: (_fails(e), _again(e)), text))
    assert out["verdict"] is None and out.get("stale"), out
    assert e.refusals_on_this_delivery(N) == 0
    e.stop()


def test_a_validation_in_rework_is_refused_naming_what_it_would_validate_and_what_is_missing():
    e = _reworked()
    llm = _Validator()
    out = VAL.validate_result(e, "n1", _llm=llm)
    assert not llm.calls, "a run was bought over a delivery already validated"
    assert out["verdict"] is None and out["missing"] == "DELIVER", out
    assert "wall.md:3" in out["would_validate"]["report"] and "DELIVER" in out["error"], out
    # …nor with a report typed in: it is no delivery
    assert VAL.validate_result(e, "n1", deliverable="it is fixed", _llm=llm)["missing"] == "DELIVER" and not llm.calls
    _again(e)
    assert VAL.validate_result(e, "n1", _llm=llm)["verdict"] == "PASS"
    e.stop()


def test_a_voided_delivery_is_not_validated_again_before_the_next():
    """A revision voids the delivery (§12.10): until it is delivered again nothing awaits a verdict."""
    e = _eng()
    _delivered_node(e)
    assert T.revise(e, "n1", {"name": "Nail it", "description": "hammer two nails", "criteria": [
        criterion("flush"), criterion("holds")]}, agent="alice").get("refused") is None
    e.wait_idle()
    assert e.graph.get_state(N).name == "OFFERED"
    llm = _Validator()
    assert VAL.validate_result(e, "n1", _llm=llm)["missing"] == "DELIVER" and not llm.calls
    e.stop()


def test_a_run_begun_before_any_delivery_answers_none_made_while_it_ran():
    """No DELIVER on the log: the report is the caller's to name, and its verdict is no verdict on the one made meanwhile."""
    e = _eng()
    T.create_task(e, "goal", {"description": "the goal", "criteria": [criterion("hung")]}, "alice")
    T.decompose(e, "goal", [{"task_id": "n1", "spec": {"description": "x", "criteria": [criterion("flush"), criterion("holds")]},
                             "assignee": "alice", "covers": ["hung"]}], accepted_risks=REGISTER, agent="alice")
    T.signal(e, "n1", "ACCEPT", "alice")
    out = VAL.validate_result(e, "n1", deliverable="see out.txt", _llm=_Validator(meanwhile=lambda: _again(e)))
    assert out["verdict"] is None and out["stale"] and "missing" not in out, out
    assert e.current_exec_verdict(N) is None
    e.stop()


def test_a_delivery_made_while_the_run_is_prepared_is_not_answered_over_the_earlier_report(monkeypatch):
    """What was read is what is claimed: FAIL and DELIVER between them left a claim on the new delivery and a run over
    the old report."""
    e = _eng()
    _delivered_node(e)
    real, once = VAL.runs_agents, []

    def _moves(llm):
        if not once:
            once.append(1)
            _fails(e)
            _again(e)
        return real(llm)
    monkeypatch.setattr(VAL, "runs_agents", _moves)
    out = VAL.validate_result(e, "n1", _llm=_Validator(_entries("fail")))
    assert out["verdict"] is None and out["stale"] and e.current_exec_verdict(N) is None, out
    assert not e.claims.validation_in_flight(N), "the refused run holds the new delivery's slot"
    e.stop()


def test_a_refused_validation_holds_no_slot():
    e = _reworked()
    assert VAL.validate_result(e, "n1", _llm=_Validator())["missing"] == "DELIVER"
    assert not e.claims.validation_in_flight(N)
    _again(e)
    assert "agents" in VAL.validate_result(e, "n1", _llm=object())["error"]
    assert not e.claims.validation_in_flight(N)
    e.stop()


@pytest.mark.parametrize("accepted", [False, True])
def test_a_report_typed_in_beside_a_recorded_delivery_is_refused(accepted):
    e = _eng()
    _delivered_node(e)
    if accepted:
        VAL.validate_result(e, "n1", _llm=_Validator())
        assert T.signal(e, "n1", "PASS", "alice")["accepted"]
    llm, before = _Validator(), e.get_exec_verdict(N)
    out = VAL.validate_result(e, "n1", deliverable="SOMETHING ELSE", _llm=llm)
    assert out["verdict"] is None and not llm.calls and "wall.md:3" in out["error"], out
    assert e.get_exec_verdict(N) == before
    assert VAL.validate_result(e, "n1", deliverable=out["recorded_report"], _llm=llm)["verdict"] == "PASS"
    e.stop()


@pytest.mark.parametrize("word", ["FAIL", "PASS"])
@pytest.mark.parametrize("again", [False, True])
def test_at_his_seam_a_run_landing_after_his_fail_is_kept_as_the_earlier_deliverys(tmp_path, word, again):
    e, _ = _issued(tmp_path)
    tid = TaskId(SEAM)
    _checked(e, "tree-1")
    _delivers(e, "tree-1")
    claim = VAL._claimed(e, SEAM)
    assert T.signal(e, SEAM, "FAIL", "user", failed_criteria=["d"], reason="no")["accepted"]
    e.wait_idle()
    if again:
        _checked(e, "tree-2")
        assert _delivers(e, "tree-2")["accepted"]
    before, n = e.get_exec_verdict(tid), len(observations(e._storage, tid))
    entries = [{"criterion": c.name, "verdict": word.lower(), "evidence": "ran it", "behaviours": [p.behaviour for p in c.check],
                "probe": [{"behaviour": p.behaviour, "command": p.command, "expect": p.expect} for p in c.check]}
               for c in e.graph.get_task(tid).spec.criteria]
    out = VAL._record_node(e, e.graph.get_task(tid), entries, "p-val", SimpleNamespace(
        last_tool_calls={"Bash": 1}, _model="m"), claim, None, str(tmp_path), None)
    assert out["verdict"] is None and out["stale"], out
    assert e.get_exec_verdict(tid) == before, "it took another record's place"
    *_, kept = observations(e._storage, tid)
    assert len(observations(e._storage, tid)) == n + 1 and kept["verdict"] == word and kept["tree"] == "tree-1", kept
    if again:
        t = e.graph.get_task(tid)
        assert V.observation_standing(e.graph, t, e._audit) == {"pass": True, "fails": []}
    else:
        assert not _delivers(e, "tree-1")["accepted"]
        assert "has not checked this tree" in _delivers(e, "tree-2")["error"]
    e.stop()


def test_with_rework_used_up_what_is_missing_is_the_issuers_re_assign():
    e = _reworked()
    for _ in range(30):
        if e.graph.get_state(N).name != "ESCALATED":
            _again(e)
            _fails(e)
    assert e.graph.get_state(N).name == "ESCALATED"
    out = VAL.validate_result(e, "n1", _llm=(llm := _Validator()))
    assert not llm.calls and out["missing"] == "ASSIGN" and "alice's re-ASSIGN" in out["error"], out
    e.stop()


@pytest.mark.parametrize("how, state, missing, said", [
    ("lapsed", "ESCALATED", "ASSIGN", "alice's re-ASSIGN"), ("cancelled", "CANCELLING", None, "it is closed"),
    ("closed", "ABANDONED", None, "it is closed")])
def test_a_delivery_whose_node_awaits_no_verdict_buys_no_run(how, state, missing, said):
    e = _eng()
    _delivered_node(e)
    if how == "lapsed":
        e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=N))
    else:
        assert T.signal(e, "n1", "CANCEL", "alice", reason="no")["accepted"]
        if how == "closed":
            T.signal(e, "n1", "CONFIRM_CANCEL", "alice", in_flight="none")
    e.wait_idle()
    assert e.graph.get_state(N).name == state
    out = VAL.validate_result(e, "n1", _llm=(llm := _Validator()))
    assert not llm.calls and out["verdict"] is None and out["missing"] == missing and said in out["error"], out
    e.stop()


def test_a_claim_taken_while_the_node_is_delivered_again_is_no_claim_on_the_new_delivery(monkeypatch):
    """The log's place is read first: read after the key, a FAIL and a DELIVER between left it past the DELIVER."""
    e = _eng()
    _delivered_node(e)
    real = e.claims.delivery

    def _moves(task_id):
        key = real(task_id)
        monkeypatch.setattr(e.claims, "delivery", real)
        _fails(e)
        _again(e)
        return key
    monkeypatch.setattr(e.claims, "delivery", _moves)
    claim = e.claims.begin_validation(N)
    assert claim.generation == claim.key[1:4] and e.delivered_since(N, claim.log_at), claim
    assert _lands(e, claim)["stale"] and e.current_exec_verdict(N) is None
    e.stop()


def test_a_post_hoc_check_of_accepted_work_still_runs():
    e = _eng()
    _delivered_node(e)
    VAL.validate_result(e, "n1", _llm=_Validator())
    assert T.signal(e, "n1", "PASS", "alice")["accepted"]
    assert VAL.validate_result(e, "n1", _llm=_Validator())["verdict"] == "PASS"
    e.stop()


def test_a_check_of_the_committed_tree_before_its_delivery_stands_for_that_tree_alone(tmp_path):
    """At a seam the person issued the check comes first, and the DELIVER of that very tree stands on it."""
    e, _ = _issued(tmp_path)
    _checked(e, "tree-1")
    assert _delivers(e, "tree-1")["accepted"]
    assert e.current_exec_verdict(TaskId(SEAM))["verdict"] == "PASS"
    rec, t = e.get_exec_verdict(TaskId(SEAM)), e.graph.get_task(TaskId(SEAM))
    assert V.record_stands(e.graph, e._audit, t, rec)
    assert not V.record_stands(e.graph, e._audit, t, {**rec, "tree": "tree-2"})
    e.stop()


def test_a_check_before_the_delivery_still_runs_in_rework(tmp_path, monkeypatch):
    e, _ = _issued(tmp_path)
    _checked(e, "tree-1")
    _delivers(e, "tree-1")
    assert T.signal(e, SEAM, "FAIL", "user", failed_criteria=["d"], reason="no")["accepted"]
    e.wait_idle()
    ran = []
    monkeypatch.setattr(VAL, "committed_head", lambda place: ("tree-2", "c" * 40))
    monkeypatch.setattr(VAL, "_validation_pass", lambda *a, **k: ran.append(1) or ({"error": "stop here"}, ""))
    VAL.validate_result(e, SEAM, workdir=str(tmp_path), _llm=_Validator())
    assert ran, "the holder's check before his delivery is refused"
    e.stop()
