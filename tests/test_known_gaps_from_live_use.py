"""Gaps found by driving the product as a user, pinned as executable facts rather than prose.

Four agents ran real tasks through the doors on 2026-08-20 and hit these; each was then confirmed
against the code. They are recorded here as `xfail(strict=True)` so the suite stays honest in both
directions: today they document what the product actually does, and the day one is repaired its test
turns RED as an XPASS, which is the signal to delete the marker and keep the assertion. A defect
written only in a plan is a defect nobody is holding.

Not included: gaps that need an LLM to reproduce (the rework-descent gate refusing a parent whose
validator returned ⊥ — it reads a RECORDED verdict, and a hand-signalled FAIL writes none).
"""
from __future__ import annotations

import inspect
import json
import sqlite3
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.support import splits_before_the_draft_gate

import gfso.tools as T
import gfso.tools_llm as TL
from gfso import driver, runtime as _rt, serverctl
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import (DoneReason, Signal, SignalData, State, TaskId, passed,
                             settled_positive)
from gfso.critic import runner as _runner
from gfso.decompose.build import build_graph_live
from gfso.delegate import Dispatcher
from gfso.roster import AgentRegistry
from gfso.driver import _as_list, _wants_list, run, run as _cli_run
from gfso.config import state_bound
from gfso.runtime import ProjectRegistry
from tests.support import REGISTER, criterion, make_engine, parts_held, round_over, workdir, DENIAL_ENTRY, instrument_passes, until, dep_edges, first_step
from gfso.engine.verdicts import observations
from tests.test_validate_result import _ValidatorLLM, _delivered_node, _eng, _fenced
import gfso.validate as VAL


def _engine(storage=None):
    e = make_engine(storage, llm=None,
                     validate_signals=True, state_timeout=0)
    e.start()
    return e


def _root(e, extra_criteria=(), holder="user"):
    T.create_task(e, "root", {
        "name": "root", "description": "a goal",
        "criteria": [criterion("c1", "the thing"), *extra_criteria],
        "accepted_risks": [{"item": "fixture", "predictability": "extraordinary", "justification": "accepted here", "invalidation_condition": "never", "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY]},
        holder)


def _split(e, covers: dict, assignee="worker", agent="user"):
    """`root`'s split admitted whole (§11.5): each child with the root criterion it carries, and the register
    written at the split, its decomposer's (§9.2) — the root's own pre-filled one is task data."""
    return T.decompose(e, "root", [{"task_id": kid, "assignee": assignee, "covers": [c],
                                    "spec": {"description": kid, "criteria": [criterion("k", "K")]}}
                                   for kid, c in covers.items()], accepted_risks=REGISTER, agent=agent)


#: a seam's issuer who is no person: the seam rule these tests pin holds there as written; at a seam the person
#: issues the validator is owed besides (`test_a_seam_he_issues_is_checked_by_the_validator`)
BOSS = "boss"


def _boss_seam(e, kid="kid", crit=("k", "K")):
    """`root` held by BOSS, split into `kid` held by `worker`: a seam whose issuer is BOSS."""
    _root(e, holder=BOSS)
    T.decompose(e, "root", [{"task_id": kid, "spec": {"description": "leaf", "criteria": [criterion(*crit)]},
                             "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER, agent=BOSS)


def test_a_revised_contract_can_be_read_back_from_the_log():
    """§12.11 Inv-7: 'every re-ASSIGN appends a version to the append-only log … past versions live
    in the log'; Thm 11: every decision has a record. Measured: `audit_log` carries the EVENT
    (signal, states, effects) and no spec, and `tasks.revisions` is a COUNTER, so a contract
    overwritten by a revision is unrecoverable. One agent overwrote another's root this way and the
    original was gone."""
    db = str(Path(tempfile.mkdtemp()) / "r.db")     # Windows will not unlink an open sqlite file
    e = _engine(SqliteStorage(db))
    _root(e)
    T.edit_criteria(e, "root", [criterion("c1", "MATERIALLY DIFFERENT")], "user")
    e.stop()

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    blob = " ".join(json.dumps(dict(zip([d[0] for d in cur.description], row)))
                    for cur in [con.execute("select * from audit_log")] for row in cur)
    assert "the thing" in blob, "the pre-revision contract is not readable from the log"


def test_create_task_refuses_an_id_that_already_exists():
    """`create_task` desugars to ASSIGN, so on a live node it is a revision (canon-legal). But the
    door is named CREATE: an agent certain it is creating silently replaces someone's contract —
    exactly how a running project's root was destroyed. Creating and revising should not be the
    same call."""
    e = _engine()
    _root(e)
    out = T.create_task(e, "root", {"name": "other", "description": "other",
                                    "criteria": [criterion("z", "z")],
                                    "accepted_risks": []}, "user")
    kept = e.graph.get_task("root")
    e.stop()
    assert out and out.get("error"), f"the existing node was overwritten: {out}"
    assert "revise" in out["error"] and "edit_criteria" in out["error"], (
        "the refusal does not say how to change a node on purpose")
    assert kept.spec.name == "root", "the contract was replaced despite the refusal"


def test_editing_criteria_keeps_the_dependency_edges():
    """While Dep seams were stored AS criteria (`dep__{producer}` carrying `depends_on`), replacing the
    whole set deleted the graph's edges without a word — and restoring a staled plan gate forces the
    caller through this very verb, putting the trap on the recovery path. Editing what a node must
    ACHIEVE is not a request to sever what it WAITS FOR; the edge is a record of its own now (§2.7),
    and removal stays explicit (`remove_dependency`)."""
    e = _engine()
    _root(e, [criterion("c2", "the other thing")])
    _split(e, {"prod": "c2", "cons": "c1"}, "user")
    T.add_dependency(e, "prod", "cons")
    before = dep_edges(e)
    assert before, "precondition: the dependency was declared"

    T.edit_criteria(e, "cons", [criterion("k", "d")], "user")
    after = dep_edges(e)
    e.stop()
    assert after == before, f"the edge vanished with the criteria: {before} → {after}"


def test_a_human_verdict_must_carry_evidence_like_a_machine_one():
    """The two acceptance doors are held to opposite standards.

    A validator's report is REFUSED unless every criterion carries a re-runnable probe ("a verdict
    states what it OBSERVED … an assessment with no re-runnable observation is not evidence" —
    `core/protocol/invariants.py`). The human door asks for nothing: `record_reviewer_verdict`
    checks only that the reviewer's NAME differs from the executor's (`engine/__init__.py:588`),
    and records a PASS with an empty per-criterion list. A person alone therefore closes a root by
    typing any string that is not their own name — measured live: `reviewer=STAND-IN-not-a-real-
    reviewer` was accepted, the root went DONE/PASS, and every metric read 1.0.

    The canon's own answer is narrower than "a solo user must be blocked": §10.3's degenerate case
    says a graph with no seam has no IC guarantee at all, only making-explicit. What does NOT
    follow is that the same door should accept a verdict carrying ZERO observations while the
    machine door is refused one. That asymmetry is what this pins.
    """
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "leaf", "spec": {"name": "leaf", "description": "part",
                              "criteria": [criterion("k", "d")]}, "assignee": "kirill", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "leaf", "ACCEPT", "kirill")
    T.signal(e, "leaf", "DELIVER", "kirill", result="done")

    out = T.record_verdict(e, "leaf", "PASS", reviewer="STAND-IN-not-a-real-reviewer")
    assert not out.get("recorded"), f"a PASS was recorded with no observation at all: {out}"
    assert "OBSERVED" in out["error"] and "k" in out["error"], out["error"]

    # …and it is a demand for EVIDENCE, not a ban: a reviewer who says what they checked is recorded,
    # and what they said is what the log carries (§10.3 — with no seam, the explicit record IS the
    # guarantee; refusing the solo user outright would be a different claim than the canon makes).
    ok = T.record_verdict(e, "leaf", "PASS", reviewer="a-colleague",
                          observed={"k": {"note": "ran it on the sample and read the output", "ran": ["check k"]}})
    # …on the ledger: at a seam the person issues his default checker is the validator (`his_check`), so a
    # colleague's record stands beside the verdict of record, not on its place
    rec = observations(e._storage, TaskId("leaf"))[-1]
    e.stop()
    assert ok.get("recorded"), ok
    assert any("read the output" in str(x.get("evidence")) for x in rec["per_criterion"]), rec


def test_the_frontier_names_the_node_that_blocks_the_root():
    """`next_steps` is THE driver — the protocol says loop it until `complete=True`. When a child
    escalates the root can never complete, and the frontier must say WHICH node did it.

    Correcting my own first reading of this: the frontier was never silent — it already returned
    `stuck: true` with a directive. What it did not do is NAME the node, and "inspect node states"
    is true and useless to a caller in a loop. Measured live: two escalated leaves blocked a root
    while the driving agent hunted the cause through the raw graph and tried four recovery verbs
    against a node that admitted none of them.

    Under §12.5 the answer is no longer "stuck": ESCALATED is the issuer's waiting state, so the
    graph CAN move — by his decision — and what the caller needs is the node named, the owner named,
    and the acts named. "Stuck" over a node one revision away from running is the older half of the
    same defect: a true sentence that leaves the reader with nothing to do."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "leaf", "spec": {"name": "leaf", "description": "part",
                              "criteria": [criterion("k", "d")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "leaf", "ACCEPT", "user")
    # the bound this test means, stated: the default now budgets an agent's rework loop (12),
    # and the subject here is the frontier's answer about an ESCALATED node, not the count
    e.graph.get_task("leaf").max_iterations = 3
    for i in range(6):
        if e.graph.get_task("leaf").state.name == "ESCALATED":
            break
        T.signal(e, "leaf", "DELIVER", "user", result=f"v{i}")
        T.signal(e, "leaf", "FAIL", "user", failed_criteria=["k"])
    assert e.graph.get_task("leaf").state.name == "ESCALATED", "precondition: the leaf escalated"

    steps = T.next_steps(e, "root")
    e.stop()
    assert not steps.get("stuck"), (
        "the graph is not stuck: an ESCALATED node is waiting for its issuer, who has three moves")
    named = {x["task_id"]: x for x in (steps.get("stranded") or [])}
    assert "leaf" in named, f"the blocking node is not named: {steps}"
    opens = named["leaf"]["opens_with"]
    for act in ("revise", "CANCEL"):
        assert act in opens, f"the issuer's act '{act}' is not named: {opens}"
    step_on_leaf = [x for x in (steps.get("steps") or []) if x["task_id"] == "leaf"]
    assert step_on_leaf and "ISSUER" in step_on_leaf[0]["directive"], steps


def test_a_delegated_node_is_visibly_executing_while_its_executor_works():
    """§11.2 gives ACCEPT one job: 'fixes the START of the obligation'. Under delegation the
    dispatcher spawns the executor and only wraps its finished report into signals
    (`delegate.py:294-296`), so ACCEPT and DELIVER land together at the END: the node sits in
    OFFERED for the whole working life and crosses EXECUTING in an instant. Measured live on three
    leaves — ACCEPT and DELIVER carried the IDENTICAL timestamp on every first delivery, and files
    were on disk 25-53 s before the graph admitted the node had started.

    This is what 'trust, but see' costs: no view, UI included, can ever show work in progress,
    because there is no interval in which the graph holds that fact.
    """
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "leaf", "spec": {"name": "leaf", "description": "part",
                              "criteria": [criterion("k", "d")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "root", "ACCEPT", "user")

    with tempfile.TemporaryDirectory() as td:
        reg = AgentRegistry(path=str(Path(td) / "agents.json"))
        reg.register("worker", "llm-executor", workdir=td)
        seen: list[str] = []

        def runner(engine, task_id, executor_id, _agents):
            # what the graph says WHILE the executor is working
            seen.append(engine.graph.get_task(task_id).state.name)
            T.signal(engine, str(task_id), "DELIVER", executor_id, result="done")

        d = Dispatcher(e, reg, runner=runner)
        d.dispatch_once()
        until(lambda: seen)
    e.stop()
    assert seen and seen[0] == "EXECUTING", (
        f"while the executor worked the graph showed {seen or ['nothing']}, not EXECUTING")


def test_the_time_a_node_entered_its_state_survives_a_restart():
    """`state_entered_at` is written on every transition and stored NOWHERE — it is re-created by
    `default_factory=datetime.now` at load. After a restart every node claims to have just entered
    its state, which (a) resets Inv-5's per-state age and (b) makes the rework gate's
    `child.state_entered_at <= task.state_entered_at` a comparison of near-equal values, so a
    freshly added child that PASSED reads as 'untouched'. Caught live by an agent it blocked."""
    # NOT a TemporaryDirectory: Windows refuses to unlink an open sqlite file, and the teardown
    # then fails a test whose assertion passed.
    db = str(Path(tempfile.mkdtemp()) / "r.db")
    e = _engine(SqliteStorage(db))
    _root(e)
    T.signal(e, "root", "ACCEPT", "user")
    before = e.graph.get_task("root").state_entered_at
    e.stop()

    e2 = _engine(SqliteStorage(db))
    after = e2.graph.get_task("root").state_entered_at
    e2.stop()
    assert after == before, f"the clock restarted with the process: {before} → {after}"


def test_the_verdict_directive_is_read_against_the_current_state():
    """A `next` built from the verdict alone told agents to act on a graph that had moved.

    Measured live: `validate_result` on a node already DONE/PASS answered `signal('n','FAIL', …)`,
    and on another `signal('n','PASS')` — which the FSM refused outright. Under delegation this is
    the normal case, not an edge: the dispatcher's validator signs on delivery, so a caller reading
    the verdict afterwards is reading a record of something already settled. Obeying it drops
    accepted work.
    """
    e = _eng()
    _delivered_node(e)
    honest = _fenced({
        "verdict": "PASS",
        "per_criterion": [
            {"criterion": "flush", "verdict": "pass", "evidence": "ok",
             "observations": [{"behaviour": "nail head is flush", "command": "check flush", "printed": "it holds"}]},
            {"criterion": "holds", "verdict": "pass", "evidence": "hung a 2kg frame",
             "observations": [{"behaviour": "it holds a 2kg frame", "command": "check holds", "printed": "it holds"}]}],
        "failed_criteria": []})
    VAL.validate_result(e, "n1", _llm=_ValidatorLLM(honest))
    T.signal(e, "n1", "PASS", "alice")                       # the ISSUER settles it
    assert e.graph.get_task(T.TaskId("n1")).state.name == "DONE"

    again = VAL.validate_result(e, "n1", _llm=_ValidatorLLM(honest))
    e.stop()
    assert "Nothing to sign" in again["next"] and "DONE" in again["next"], (
        f"the directive still instructs against a settled node: {again['next']}")
    assert "signal(" not in again["next"], "it still hands the caller a signal to send"


def test_a_wrong_predictability_names_the_three_categories():
    """`Predictability[p.upper()]` raised a bare KeyError whose entire message was the offending
    word: `'HIGH'`. Three agents reached for high/medium/low on the same day — the parameter is
    described as a "materialization probability", which points straight at that ladder — and each
    had to grep `core/types/enums.py` to continue. STD-2's scale is about the burden of proof for
    OMITTING a factor, not about magnitude, so the refusal has to say that much."""
    e = _engine()
    with pytest.raises(Exception) as ex:
        T.create_task(e, "n", {"name": "n", "description": "d",
                               "criteria": [criterion("k", "d")],
                               "accepted_risks": [{"item": "vendor outage", "predictability": "high", "justification": "j", "invalidation_condition": "i", "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY]}, "user")
    e.stop()
    msg = str(ex.value)
    assert "ORDINARY" in msg and "STATISTICAL" in msg and "EXTRAORDINARY" in msg, (
        f"the refusal does not name the admissible values: {msg}")
    assert "§9.3" in msg, "it does not say where the scale comes from"


def test_a_bare_word_where_a_list_is_expected_is_one_item():
    """`failed_criteria=exact_duplicate_grouping` from the CLI arrived as a string, the engine
    iterated it, and the node came back failed on 24 one-letter "criteria". A person driving from
    the human door could not fail a node by its criterion name at all."""
    sig = inspect.signature(T.signal).parameters
    assert _wants_list(sig.get("failed_criteria")), "the parameter is not seen as a list"
    assert _as_list("exact_duplicate_grouping") == ["exact_duplicate_grouping"]
    assert _as_list("a, b") == ["a", "b"], "a comma-separated pair is two items"
    assert _as_list('["x","y"]') == ["x", "y"], "JSON must keep working for scripts"
    assert not _wants_list(sig.get("source")), "a plain string parameter must stay a string"


def test_delegating_a_child_does_not_stale_the_plan_verdict():
    """Delegation IS a re-ASSIGN, and a re-ASSIGN staled the parent's Level-2 verdict — so naming
    executors destroyed the very gate that had to pass before they could start.

    Measured 2026-08-20: a run spent 50 minutes and $2.71 in `review_decomposition → assign
    executors → verdict stale → review_decomposition`, and an executor that had already worked 157 seconds had its ACCEPT refused
    ("its parent's plan has no CURRENT Level-2 verdict") with the work discarded. The Level-2
    question is whether the mapped children's criteria carry the parent's; who executes a child is
    not part of that claim. Nor does its revision stale it, re-admitting no split (§12.10); re-mapping it does.
    """
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "leaf", "spec": {"name": "leaf", "description": "part",
                              "criteria": [criterion("k", "d")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)

    root = e.graph.get_task("root")
    root.verified = True                       # a Level-2 verdict has just been obtained
    e._graph.save_task(root)

    T.reassign(e, "leaf", "worker-7")          # delegation: same contract, new owner
    assert e.graph.get_task("root").verified, "naming an executor threw away the plan verdict"

    T.edit_criteria(e, "leaf", [criterion("k", "MATERIALLY DIFFERENT")], "user")
    assert e.graph.get_task("root").verified, "a child's revision re-admits no split"
    T.edit_criteria(e, "root", [criterion("c1", "one"), criterion("c2", "two")], "user")
    e.stop()
    assert not e.graph.get_task("root").verified, "the node's own contract change must still stale the verdict"


def test_a_validator_in_the_same_workspace_beats_a_stranger_registered_earlier():
    """The roster is server-wide; the work is not.

    "The first registered llm-validator" meant the oldest entry on a shared server, so one run's
    node was validated by another run's validator pointed at another run's workspace. Measured twice on
    2026-08-20 — once by a validator whose `workdir` was an experiment's scratch directory. Naming
    `validator=` at registration still wins; this only fixes the DEFAULT.
    """
    box = Path(tempfile.mkdtemp())
    reg = AgentRegistry(path=str(box / "agents.json"))
    # Two REAL directories: the roster refuses one that is not there, and the point of the test is
    # that the two workspaces are different, not that either is fictional.
    theirs, mine = workdir(box, "somebody-elses-run"), workdir(box, "my-project")
    reg.register("old-val", "llm-validator", workdir=theirs)
    reg.register("mine-exec", "llm-executor", workdir=mine)
    reg.register("mine-val", "llm-validator", workdir=mine)

    assert reg.validator_for("mine-exec") == "mine-val", (
        f"a stranger's validator was chosen: {reg.validator_for('mine-exec')}")

    reg.register("pinned-exec", "llm-executor", workdir=mine, validator="old-val")
    assert reg.validator_for("pinned-exec") == "old-val", "an explicit override must still win"


def test_a_typo_in_a_parameter_name_is_refused_not_swallowed(capsys):
    """`key=value` whose key is not a parameter fell through as a POSITIONAL argument, so a typo
    silently filled the next slot with the literal text. Measured: three typos in a row, no warning
    of any kind, and no way to tell "no such parameter" from "the parameter did not work"."""
    run(["get_task", "assigne=kirill"])
    out = capsys.readouterr().out
    assert "has no parameter 'assigne'" in out, f"the typo was swallowed: {out}"
    assert "task_id" in out, "the refusal does not name the parameters that do exist"


def test_the_observation_log_carries_the_humans_own_signals():
    """`gfso log` and the UI panel read the pipeline log, which only ever carried AI-side progress.
    A person who drove a whole graph by hand saw two lines about a model and none of their own
    fourteen signals — the panel showed the one thing they did not do."""
    db = str(Path(tempfile.mkdtemp()) / "r.db")
    e = _engine(SqliteStorage(db))
    T.create_task(e, "root", {"name": "root", "description": "a goal",
                              "criteria": [criterion("c1", "the thing")],
                              "accepted_risks": []}, "kirill")     # the human owns it
    T.signal(e, "root", "ACCEPT", "kirill")
    e.wait_idle()
    lines = [r["message"] for r in e.pipeline_log()]
    e.stop()
    assert any("ACCEPT" in m and "kirill" in m for m in lines), (
        f"the human's signal is absent from the observation log: {lines}")


def test_the_human_door_hands_out_the_ui_link_too(capsys, monkeypatch, tmp_path):
    """The agent door attaches `ui` to its entry verbs and repeats it; the CLI/HTTP door never did,
    so the person the UI exists for was the one never told its address (measured: fourteen calls,
    no link anywhere). One list of verbs now serves both doors.

    In process, in its own data dir: through a live server this test created `ui-link-probe` in the
    person's own project list on every run of the suite (found three times, 2026-10-24/25)."""
    monkeypatch.setattr(driver, "_through_server", lambda *a, **k: None)
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    assert "use_project" in serverctl.UI_LINK_VERBS and "create_task" in serverctl.UI_LINK_VERBS
    assert "?project=demo" in serverctl.ui_link("demo"), serverctl.ui_link("demo")

    run(["create_task", "ui-probe-node",
         '{"name":"p","description":"d","criteria":[{"name":"k","description":"d"}]}',
         "user", "project=ui-link-probe"])
    out = capsys.readouterr().out
    assert '"ui"' in out and "project=ui-link-probe" in out, f"no link on the human door: {out}"


def test_a_hand_resolved_block_puts_the_executor_back_in_the_queue(tmp_path):
    """RESOLVE_BLOCK sent BY HAND must re-queue the delegate, exactly as the auto-sweep does.

    Measured live 2026-08-20: `root.tests` was BLOCKED, the issuer sent RESOLVE_BLOCK, the transition
    was accepted (BLOCKED → EXECUTING) — and the node then sat in EXECUTING for THIRTEEN MINUTES with
    nothing inside it, not one `executor spawned` line; only a `reassign` moved it. The auto path
    re-queued because it dropped the node's dedup key itself (`producers DONE — RESOLVE_BLOCK
    (auto), executor re-queued`); the hand path goes through the FSM, where the key is untouched, and
    the round was already spent. A cleared block does not move the node's generation (no iteration,
    no reopen, no revision), so its key stays spent forever and the dispatcher never looks at it
    again — a graph that stops in a state which reads as running.

    Second half, same sweep: a node that blocks TWICE under one contract was auto-resolved only the
    first time — the sweep's guard key was `rb:<id>#<iteration>`, and the second episode found it
    spent. The guard exists to stop a double signal inside ONE blocked episode, so it is keyed on the
    episode, not on the round.
    """
    e = _engine()
    # …the children's issuer `lead` a registered machine: the sweep resolves a block only for a machine's node, never
    # a person's (§10.1); the hand half is the same issuer's move sent through the FSM
    _root(e, holder="lead")
    T.decompose(e, "root", [{"task_id": "prod", "spec": {"description": "producer", "criteria": [criterion("p", "P")]}, "assignee": "exec-1", "covers": ["c1"]},
        {"task_id": "cons", "spec": {"description": "consumer", "criteria": [criterion("c", "C")]}, "assignee": "exec-1", "covers": ["c1"]}], accepted_risks=REGISTER)

    agents = AgentRegistry(path=str(tmp_path / "agents.json"))
    agents.register("exec-1", "llm-executor", workdir=str(tmp_path))
    agents.register("lead", "llm-executor", workdir=str(tmp_path))
    ran: list = []
    # …and the root's consent stubbed too: `lead` holds a parent, so its consent round runs in a thread of its own, and a
    # real one finds no credential and pauses the project at a moment the scheduler picks — the last round then started
    # nothing (measured: 3 of 96 under -n 16, the pause "consent's call: no credential")
    d = Dispatcher(e, agents, runner=lambda *a: ran.append(str(a[1])),
                   consent_runner=lambda *a: {"status": "not_offered"})
    d.dispatch_once()                                   # both children claim their first round
    for tid in ("prod", "cons"):                        # …and consent in it: a BLOCK sent before is refused in OFFERED
        round_over(d, tid, lambda tid=tid: tid in ran)
    e.wait_idle()

    T.signal(e, "cons", "BLOCK", "exec-1", reason="need prod", blocker_task_id="prod")
    e.wait_idle()
    assert e.graph.get_state(TaskId("cons")).name == "BLOCKED"

    # The issuer clears it by hand, retracting the edge (`external` — it worked around the blocker).
    # A payload-free RESOLVE_BLOCK instead CONFIRMS the discovered Dep, and then the node waiting for
    # its producer is correct, not a defect — which is why this half uses the retracting form.
    T.signal(e, "cons", "RESOLVE_BLOCK", "lead", external=True)
    e.wait_idle()
    assert e.graph.get_state(TaskId("cons")).name == "EXECUTING"
    assert "cons" in d.dispatch_once()                  # …and the delegate is back in the queue
    round_over(d, "cons", lambda: ran.count("cons") == 2)

    # A SECOND block episode under the same contract still auto-resolves once the producer is DONE.
    T.signal(e, "cons", "BLOCK", "exec-1", reason="need prod after all", blocker_task_id="prod")
    T.signal(e, "prod", "DELIVER", "exec-1", result="prod out")
    # a SEAM node needs a verdict for THIS delivery whoever signs it (§10.3): the issuer's signature
    # is not the validation — pinned by `test_a_seam_pass_needs_a_verdict_whoever_signs_it`
    # …and the observation names the PINNED run: a criterion now carries the procedure that decides
    # it (A1/§2), so a PASS that skips it is a pass on a probe invented at validation time.
    T.record_verdict(e, "prod", "PASS", reviewer="lead",
                     observed={"p": {"note": "ran it, printed the output", "ran": ["check p"]}})
    T.signal(e, "prod", "PASS", "lead")
    e.wait_idle()
    assert e.graph.get_state(TaskId("prod")).name == "DONE"
    started = d.dispatch_once()
    assert e.graph.get_state(TaskId("cons")).name == "EXECUTING"
    assert "cons" in started
    e.stop()


def test_the_recorded_verdict_can_be_read_back():
    """There was no verb for "show me what the validator said".

    `validate_result` hands its report to whoever called it, once. Everyone else — the issuer who
    must sign PASS or FAIL, a person returning to the graph, a second agent picking the node up —
    had the verdict sitting in the database with no way to reach it, and `get_review` reads the
    Level-2 verdict on the PLAN, not on the work (measured live: an agent signed on its own summary
    of a report it could not re-read). `get_verdict` is that door: the per-criterion probes, what
    they printed, the validator and its tier, and — the part a summary always loses — which criteria
    were UNDECIDABLE rather than failed.
    """
    e = _engine()
    _root(e)
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "root", "DELIVER", "user", result="built it")
    assert T.get_verdict(e, "root")["verdict"] is None            # nothing validated it yet
    assert "not been validated" in T.get_verdict(e, "root")["note"]

    e.record_exec_verdict(
        TaskId("root"), "FAIL", ["c1"], "val-1",
        per_criterion=[{"criterion": "c1", "verdict": "fail", "evidence": "ran it, printed 3",
                        "probe": "python -c 'print(2)'", "expect": "2"}])
    got = T.get_verdict(e, "root")
    assert got["verdict"] == "FAIL" and got["failed_criteria"] == ["c1"]
    assert got["validator"] == "val-1"
    assert got["per_criterion"][0]["probe"] == "python -c 'print(2)'"   # the probe, not a paraphrase
    assert got["undecidable"] == []
    assert T.get_verdict(e, "nope")["error"]
    e.stop()


def test_a_refused_reopen_says_which_gate_refused_it():
    """`reopen` refused with the wrong verb's name and a disjunction of three possible reasons.

    Measured live on the human door: the refusal came back as JSON quoted inside JSON with a 422,
    told the person to use `revise` (a different verb, which would not have worked either) and left
    them to guess which of consumed / exhausted / wrong-state was true of THEIR node. The two gates
    are cheap to ask directly, and each has a different recovery — a consumed terminal is locked for
    good and re-decomposition is the only way past it, while a spent counter is about this node
    alone."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "kid", "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)

    assert "is OFFERED" in T.reopen(e, "kid", "user")["error"]        # not finished at all

    T.signal(e, "kid", "ACCEPT", "user")
    T.signal(e, "kid", "DELIVER", "user", result="wrote kid.py; ran its check, it printed OK", self_validation="PASS")
    T.signal(e, "kid", "PASS", "user")
    assert e.graph.get_state(TaskId("kid")).name == "DONE"
    assert T.reopen(e, "kid", "user")["state"] == "OFFERED"           # first reopen is granted
    T.signal(e, "kid", "ACCEPT", "user")
    T.signal(e, "kid", "DELIVER", "user", result="done it again", self_validation="PASS")
    T.signal(e, "kid", "PASS", "user")
    out = T.reopen(e, "kid", "user")                                   # …the second is not
    assert out.get("max_reopens") == 1 and "spent its reopens" in out["error"]
    assert "revise" not in out["error"]                                 # never the wrong verb again
    e.stop()


def test_the_human_door_prints_prose_as_prose(capsys):
    """The CLI printed its directives as one long line of escaped newlines.

    Every directive this door hands out is prose, and JSON escapes it — so the field a person is
    meant to ACT on arrived as `\n`-separated text to decode by eye. A pipe still gets exact JSON
    (scripts and `jq` keep working); only an interactive terminal gets the rendering, which is why
    the renderer is tested directly here rather than through a fake tty."""
    text = driver._render({"task_id": "root", "state": "EXECUTING",
                           "directive": "EXECUTE leaf 'root':\ndo the work, then DELIVER.",
                           "steps": [{"task_id": "kid", "action": "accept"}]})
    assert chr(92) + "n" not in text                      # no escapes left for the reader to decode
    assert "    do the work, then DELIVER." in text   # the second line is a line
    assert "task_id: \"kid\"" in text                 # nested structure survives

    driver._emit({"a": 1})                        # not a tty under pytest → exact JSON
    assert json.loads(capsys.readouterr().out) == {"a": 1}


def test_a_person_can_ask_the_frontier_as_themselves():
    """`next_step` was written for the agent and pushed a person off their own work.

    The verb had no actor: it always asked as the standing agent identity, so a human driving their
    own graph from the CLI got `NOT YOURS (Del=kirill) — do NOT execute or signal for it` on every
    node of it, with the real instruction glued on after a `|` as "contract was: …". Measured live:
    the person read it literally and stopped at the first node. Identity stays transport-derived —
    `actor` is the human door naming itself, exactly as the UI has always done."""
    e = _engine()
    T.create_task(e, "mine", {"description": "the human's own node",
                              "criteria": [criterion("c", "C")]}, assignee="kirill")

    as_agent = first_step(e)
    assert as_agent["mine"] is False and "NOT YOURS" in as_agent["directive"]

    as_person = first_step(e, actor="kirill")
    assert as_person["mine"] is True
    assert "NOT YOURS" not in as_person["directive"]
    assert as_person["directive"].startswith("TAKE it")          # the real instruction, not a suffix
    assert T.next_for(e, "kirill")["next"].startswith("'mine': TAKE it"), "…and the reply names the node it is about"
    assert T.next_steps(e, actor="kirill")["steps"][0]["mine"] is True
    e.stop()


def test_a_spec_that_is_a_sentence_is_refused_in_the_verbs_own_terms():
    """`create_task(spec="build me a parser")` crashed inside the parser and came back over HTTP as
    a 500 with an empty body. The caller learnt nothing — least of all the thing that matters: a
    node is defined by its CRITERIA, and a bare sentence names none."""
    e = _engine()
    out = T.create_task(e, "x", spec="build me a parser")
    assert "criteria" in out["error"] and "not str" in out["error"]
    assert e.graph.get_task(TaskId("x")) is None                        # …and nothing was created
    e.stop()


def test_a_frontier_held_by_the_dependency_order_names_the_pair():
    """When nothing is actionable because everything waits on a producer, say which waits on which.

    The frontier gates OFFERED and REWORKING on their producers now (handing out a leaf whose input
    does not exist yet can only end in a BLOCK), so "no steps" is reachable with every node simply
    waiting its turn. The old fallback said "check the nodes' Dep producers" and left the reader to
    work out which — the same defect the ESCALATED case had, in a second place. A producer that does
    not exist YET is the sharpest form of it: the consumer waits on a name, and the name is the
    whole answer."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "cons", "spec": {"description": "consumer", "criteria": [criterion("c", "C")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.add_dependency(e, "not-built-yet", "cons")
    T.signal(e, "root", "ACCEPT", "user")

    out = e.next_steps()
    assert out.get("stuck") is True
    assert not out.get("steps")
    assert "'cons' waits on 'not-built-yet'" in out["directive"]
    assert "remove_dependency" in out["directive"]      # …and how to undo a mis-declared edge
    e.stop()


def test_no_available_action_says_why_not():
    """`available_actions` answered a person with a bare `[]`.

    Measured live: someone delivered their own root, asked what they could do with it, and got
    nothing — while `signal` on the same node explained in full that a node's own executor cannot
    sign its verdict (§10.3). The empty list was TRUE; the silence around it was the defect. It is
    also the ordinary SOLO case: one person is both executor and issuer, the role resolves as
    executor first, and every signal open in VALIDATING belongs to the issuer."""
    e = _engine()
    _root(e)                                   # root's Del is `agent`
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "root", "DELIVER", "user", result="did it")

    out = T.available_actions(e, "root", agent="user")
    assert out["state"] == "VALIDATING"
    assert "PASS" not in out["actions"]                  # the seam gate would refuse it…
    assert "verifier ≠ executor" in out["gate"]          # …and it says so, with the way through
    # …naming the door that opens it for THIS caller: the instrument. The surface used to send the executor to
    # `record_verdict`, which refuses an executor's own verdict at a seam by the same rule (ortho audit, D-F1).
    assert "validate_result" in out["gate"]

    # And the genuinely empty case still explains itself: a stranger holds no role on a child.
    _split(e, {"kid": "c1"}, "someone")
    none = T.available_actions(e, "kid", agent="a-stranger")
    assert none["actions"] == []
    assert "holds no role" in none["why_none"] and "someone" in none["why_none"]
    e.stop()


def test_the_rework_directive_does_not_ask_for_a_delivery_the_gate_refuses():
    """The step said "fix exactly what failed, then DELIVER again" where the engine refuses exactly
    that.

    When a parent criterion fails while every mapped child passes its own, contact refuted the
    DECOMPOSITION (§15.4 q_D, FM-1.d/f): the repair is a revision of the parent, and a re-DELIVER
    over an untouched subtree is rejected on arrival. The frontier did not know, so it kept issuing
    the rework directive. Measured 2026-08-20 on a measurement run: three full rounds against that
    wall — an executor call each, ~13 minutes — and the run ended `redelivery_refused` with the
    graph exactly where it had started. The engine already computes the repair; the directive now
    carries it, before the work rather than after."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "the covering child",
                             "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "user")
    T.signal(e, "kid", "DELIVER", "user", result="the child's own criterion holds",
             self_validation="PASS")
    T.signal(e, "kid", "PASS", "user")

    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "root", "DELIVER", "user", result="integrated")
    # the recorded verdict is what the gate reads — a hand FAIL writes none
    e.record_exec_verdict(TaskId("root"), "FAIL", ["c1"], "val-1",
                          per_criterion=[{"criterion": "c1", "verdict": "fail",
                                          "evidence": "ran the whole, c1 does not hold",
                                          "probe": parts_held(e, "root", "c1")}])
    T.signal(e, "root", "FAIL", "user", failed_criteria=["c1"])
    assert e.graph.get_state(TaskId("root")).name == "REWORKING"

    step = first_step(e)
    assert step["task_id"] == "root"
    assert step["action"] == "revise"                       # not "rework"
    assert "REFUSED" in step["directive"]
    assert "kid" in step["directive"]                       # …and which child covers the criterion
    assert "map_criterion" in step["directive"] or "covering child" in step["directive"]
    e.stop()


def test_the_affordance_surface_agrees_with_the_machine_in_both_directions():
    """`available_actions` said `[]` where `signal` said yes, and explained the refusal with a rule
    that does not apply.

    Measured 2026-08-20, a person driving their own graph: on their INTERNAL node (its Del is its
    parent's Del) the verb answered "no actions — a node's own executor cannot sign its verdict",
    while `signal PASS` on that same node was accepted, correctly — §10.3 licenses exactly that
    self-verification, and the seam gate bites only on PUBLIC nodes. Two failures in one answer: the
    roles were resolved to the FIRST match (one person is routinely both executor and issuer), and
    the explanation named a rule the node is not under.

    The other direction has to hold too: on a PUBLIC node PASS must NOT be listed, because the gate
    would refuse it. An affordance surface that disagrees with the machine either way is worse than
    none — the person believes it."""
    e = _engine()
    T.create_task(e, "root", {
        "name": "root", "description": "a goal",
        "criteria": [criterion("c1", "the thing")],
        "accepted_risks": [{"item": "fixture", "predictability": "extraordinary", "justification": "accepted here", "invalidation_condition": "never", "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY]},
        "kirill")
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "internal child",
                             "criteria": [criterion("k", "K")]}, "assignee": "kirill", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "kirill")
    T.signal(e, "kid", "DELIVER", "kirill", result="did it")

    # An internal node whose delivery said nothing about what was checked: PASS is NOT offered, and
    # the machine refuses it too (§10.3 self-verification is through the check, and ⊥ is not a
    # pass, §2.3). The surface names the two ways to say what was checked.
    unchecked = T.available_actions(e, "kid", agent="kirill")
    assert "PASS" not in unchecked["actions"] and "self_validation" in unchecked["gate"]
    assert T.signal(e, "kid", "PASS", "kirill")["accepted"] is False

    T.record_verdict(e, "kid", "PASS", reviewer="kirill", observed={"k": {"note": "ran it, read the output", "ran": ["check k"]}})
    internal = T.available_actions(e, "kid", agent="kirill")
    assert "PASS" in internal["actions"]                    # D6: an internal node self-verifies
    assert T.signal(e, "kid", "PASS", "kirill")["accepted"] is True     # …and the FSM agrees

    T.signal(e, "root", "ACCEPT", "kirill")
    T.signal(e, "root", "DELIVER", "kirill", result="integrated")
    # …the goal the person set for kirill is a seam he issues (§10.3: its issuer is never its executor)
    executor = T.available_actions(e, "root", agent="kirill")
    assert not executor["actions"] and "other side of the seam" in executor["why_none"]
    public = T.available_actions(e, "root", agent="user")
    assert "PASS" not in public["actions"]                  # the seam gate would refuse it: nothing observed yet
    assert "FAIL" in public["actions"]                      # …refusing the work needs no second
    assert "PASS is refused here" in public["gate"]
    assert T.signal(e, "root", "PASS", "kirill")["accepted"] is False
    e.stop()


def test_reopen_says_what_it_destroyed():
    """`reopen` on a finished root put it back to OFFERED and answered with a plain task dump.

    Measured 2026-08-20: a person ran it to SEE whether it would be refused, and found their
    DONE/PASS root reopened, one of its reopens spent, with nothing in the reply saying so — they
    read `"state": "OFFERED"` out of the middle of a node dump. Dropping the verdict is correct
    (§12.14: it is re-earned by fresh contact); saying nothing about it is not."""
    e = _engine()
    _root(e)
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "root", "DELIVER", "user", result="did it")
    # the report accounts for the procedure the criterion PINS (A1/§2) — a PASS that skips it is
    # demoted to ⊥, so this node would never reach DONE to be reopened
    e.record_exec_verdict(TaskId("root"), "PASS", [], "val-1",
                          per_criterion=[{"criterion": "c1", "verdict": "pass",
                                          "evidence": "ran it", "expect": "y",
                                          "probe": criterion("c1")["check"]}])
    T.signal(e, "root", "PASS", "user")
    assert e.graph.get_state(TaskId("root")).name == "DONE"

    out = T.reopen(e, "root", "user")
    assert out["state"] == "OFFERED"
    assert "was DONE" in out["reopened"] and "GONE" in out["reopened"]
    assert "1/1" in out["reopened"]                          # the reopen it spent, and of how many
    e.stop()


def test_a_signals_reply_names_the_node_its_next_step_is_about():
    """The step returned with a signal is often on ANOTHER node, and read as a claim about this one.

    Measured 2026-08-20: accepting one leaf answered with `EXECUTE leaf 'other-leaf'`, and the
    person read it as the tool losing track of what they had just done. It was the honest next move
    on the frontier — it simply never said whose."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "a", "spec": {"description": "a", "criteria": [criterion("x", "X")]}, "assignee": "user", "covers": ["c1"]},
        {"task_id": "b", "spec": {"description": "b", "criteria": [criterion("y", "Y")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.add_dependency(e, "a", "b")                 # b waits for a
    out = T.signal(e, "b", "ACCEPT", "user")
    if out.get("next"):
        assert ("'b'" in out["next"]) or ("not b" in out["next"])
    e.stop()


def test_an_observation_that_is_not_a_mapping_is_refused_not_crashed():
    """`record_verdict(observed="ran the tests, exit 0")` died with `'str' object has no attribute
    'items'`. The verb needs one line PER CRITERION — a single sentence settles none of them — and
    the help never said so. (The registry wrapper stopped it reaching the door as a traceback; that
    is the floor, not the answer.)"""
    e = _engine()
    _root(e)
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "root", "DELIVER", "user", result="did it")
    out = T.record_verdict(e, "root", "PASS", reviewer="someone-else",
                           observed="ran the tests, exit 0")
    assert out["recorded"] is False
    assert "mapping from CRITERION NAME" in out["error"]
    assert "not str" in out["error"]
    e.stop()


def test_the_validate_directive_names_the_instrument_on_a_seam():
    """"Signal PASS if every criterion holds" was said to everyone — including the executor whose
    PASS the seam gate refuses (§10.3). A person following it literally walked into the refusal.
    On an INTERNAL node the sentence is true as it stands (D6: it self-verifies), so the addition is
    conditional, like the rule it reports."""
    e = _engine()
    _root(e, holder=BOSS)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "delegated child",
                             "criteria": [criterion("k", "K")]}, "assignee": "someone-else", "covers": ["c1"]}],
                accepted_risks=REGISTER, agent=BOSS)
    T.signal(e, "kid", "ACCEPT", "someone-else")
    T.signal(e, "kid", "DELIVER", "someone-else", result="did it")

    seam = next(s for s in T.next_steps(e)["steps"] if s["task_id"] == "kid")
    assert seam["action"] == "validate"
    assert "SEAM" in seam["directive"] and "validate_result" in seam["directive"]
    assert "someone-else" in seam["directive"]           # …and who cannot sign it
    e.stop()


def test_a_refused_revision_names_the_branch_that_refused_it():
    """The refusal printed the node's state and then asserted it was in three OTHER states.

    Verbatim, measured 2026-08-20: `revise rejected at re-ASSIGN (state=State.OFFERED): the node is
    in OVERDUE/CANCELLING/ESCALATED …, a quasi-terminal that is FINAL …, or the agent is not its
    issuer.` — a disjunction the reader has to solve, over a node that was in none of the states
    named, with a Python repr leaked into it. Each branch is one cheap question, and each has a
    different answer."""
    e = _engine()
    T.create_task(e, "root", {
        "name": "root", "description": "a goal",
        "criteria": [criterion("c1", "the thing")],
        "accepted_risks": [{"item": "fixture", "predictability": "extraordinary", "justification": "accepted here", "invalidation_condition": "never", "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY]},
        "owner")
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "kid", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)

    # Through the DOOR surface (the registry), where a refusal is data rather than an exception.
    out = TL.TOOLS["edit_criteria"](e, "kid", [criterion("k", "K, sharper")],
                                    agent="stranger")
    err = out["error"]
    assert "'stranger' is not the issuer" in err and "'owner'" in err
    assert "OVERDUE/CANCELLING" not in err          # no disjunction to solve
    assert "State." not in err                      # …and no interpreter repr
    e.stop()


def test_the_frontier_says_what_is_waiting_even_when_something_else_can_run():
    """A dep-blocked node is absent from the steps — correct, and unreadable.

    Measured 2026-08-20 through the MCP door: two of three children were held by the dependency
    order and appeared NOWHERE in `next_steps`, so the caller saw one step and no reason for the
    rest of the graph's silence. `get_dependencies` had every edge and glue note; the frontier
    surfaced none of it. (The stuck branch names the pairs when NOTHING can run — this is the same
    fact when something can.)"""
    e = _engine()
    _root(e)
    _split(e, {"a": "c1", "b": "c1", "c": "c1"}, "user")
    T.add_dependency(e, "a", "b", glue="b consumes a's output")
    T.add_dependency(e, "b", "c", glue="c consumes b's output")

    out = T.next_steps(e)
    shown = {s["task_id"] for s in out["steps"]}
    assert "b" not in shown and "c" not in shown         # held by the dependency order
    waiting = {w["task_id"]: w["waits_on"] for w in out["waiting"]}
    assert waiting["b"] == ["a"] and waiting["c"] == ["b"]
    e.stop()


def test_the_plan_review_says_whether_the_children_may_start(monkeypatch):
    """`gate_passed: true` was read as "the plan is good" while the checker was saying otherwise.

    The field is about Level 0/1 alone; execution is gated on the Level-2 findings being discharged
    as well (§9.5). Measured 2026-08-20: two review rounds came back `gate_passed: true` with
    `semantic_covered: false`, and the caller took the plan as passed. The question anyone actually
    has is whether the children may start, so the answer carries it — in words, not in a field name
    the reader has to already understand."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")      # the suite runs with the gate off by default
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "kid", "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)

    # The checker itself is an LLM; what is under test is the REPLY the verb builds around it.

    @dataclass
    class _Out:
        gate_passed: bool = True
        semantic_covered: bool = False
        findings: tuple = ()

    monkeypatch.setattr(_rt, "llm_factory", lambda m: type("L", (), {"calls": [], "on_tick": None,
                                                                     "stage_hint": None})())
    monkeypatch.setattr(_runner, "review_decomposition", lambda *a, **k: _Out())
    out = TL.review_decomposition(e, "root")
    assert out["gate_passed"] is True and out["semantic_covered"] is False
    assert out["execution_admitted"] is False
    assert "may NOT start" in out["what_this_means"]
    e.stop()


def test_declaring_a_dependency_keeps_the_nodes_declared_scope():
    """Drawing a Dep edge silently emptied the consumer's `scope`.

    A dependency desugars to a re-author of the CONSUMER (§2: Dep is criteria-content), and that
    rebuild constructed the Spec positionally without the scope field — so the node's declared
    boundary, the thing that tells a user what the goal deliberately does NOT include (§9.2),
    vanished the moment anyone drew an edge into it. Nothing failed; the field just defaulted to
    empty. Found by the code-orthogonality sweep as D-23 and confirmed here."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "prod", "spec": {"description": "producer", "criteria": [criterion("p", "P")]}, "assignee": "user", "covers": ["c1"]},
        {"task_id": "cons", "spec": {"description": "consumer",
                              "criteria": [criterion("c", "C")],
                              "scope": ["no retries", "no caching"]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    assert T.get_task(e, "cons")["scope"] == ["no retries", "no caching"]

    T.add_dependency(e, "prod", "cons", glue="cons reads prod's output")
    assert T.get_task(e, "cons")["scope"] == ["no retries", "no caching"]
    T.remove_dependency(e, "prod", "cons")
    assert T.get_task(e, "cons")["scope"] == ["no retries", "no caching"]
    e.stop()


def test_a_step_that_is_not_yours_names_the_side_it_actually_waits_on():
    """The explanation named the wrong actor — the reader's own name.

    Measured 2026-08-21 by a person cleaning up a mistyped node: `available_actions` on a CANCELLING
    node told dana "dana is the issuer of k1, and in CANCELLING the open signals (CONFIRM_CANCEL)
    belong to the other side of the seam. Drive your own nodes; this one moves on dana's signal."
    The other side was `agent`. The sentence was built from the issuer regardless of which role the
    asker held, so an issuer was always told the node waits on themselves."""
    e = _engine()
    _root(e)                                        # root's Del is `agent`; issuer of a root is itself
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "kid", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "worker")

    # The issuer asking about a node whose turn belongs to its EXECUTOR. Its own signals (CANCEL,
    # ASSIGN) stay open — the sentence under test is the one about the side that has to move.
    out = T.available_actions(e, "kid", agent="user")
    assert "DELIVER" not in out["actions"] and "BLOCK" not in out["actions"]
    T.signal(e, "kid", "BLOCK", "worker", reason="stuck")
    T.signal(e, "kid", "CANCEL", "user", reason="dropping it")
    settle = T.available_actions(e, "kid", agent="user")   # CANCELLING: only CONFIRM_CANCEL is open
    assert settle["actions"] == []
    assert "moves on worker's signal" in settle["why_none"]   # the other side, not the asker
    assert "moves on agent's signal" not in settle["why_none"]
    e.stop()


def test_a_cancellation_nobody_confirms_still_settles():
    """CANCELLING had no bottom with the age clock off, which is its default.

    §12.6 gives the state exactly two exits — the executor's CONFIRM_CANCEL, or the timeout — and
    Inv-5 requires every non-terminal state to be finite. The per-state age clock is opt-in and off
    by default, so a node whose executor never answers stayed in CANCELLING for good. Measured
    2026-08-21: a person cancelled a mistyped node assigned to nobody, could not confirm it (not
    their role), could not revise it ("a node in CANCELLING takes no revision"), and escaped only by
    signing as the executor — impersonation as the documented way out of a stuck graph.

    The handshake keeps its window; what it may not have is no bottom."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "junk", "covers": ["c1"],    # no assignee → `agent`, whom nobody drives
                             "spec": {"description": "a mistyped node", "criteria": [criterion("j", "J")]}}],
                accepted_risks=REGISTER)
    T.signal(e, "junk", "CANCEL", "user", reason="mistyped")
    assert e.graph.get_state(TaskId("junk")).name == "CANCELLING"

    t = e.graph.get_task(TaskId("junk"))                     # age it past the grace, as the clock would
    t.state_entered_at = datetime.now() - timedelta(seconds=state_bound("CANCELLING") + 1)
    e._graph.save_task(t)
    e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=TaskId("junk")))
    e.wait_idle()
    assert e.graph.get_state(TaskId("junk")).name == "ABANDONED"
    e.stop()


def test_the_frontier_does_not_offer_a_validation_already_under_way():
    """"VALIDATE this" was said while an instrument was already validating it.

    Measured 2026-08-21 through the MCP door: a root sat in VALIDATING for four minutes with the
    registered validator working on it, while `next_step` kept telling the caller the verdict was
    theirs to produce. Obeying that either spends a second instrument on the same delivery — which
    the in-flight guard then refuses, after the model has been paid — or leaves the caller unable to
    tell silence from nobody coming. The claim is keyed by generation, so a run against an EARLIER
    delivery never masks a node that needs validation again."""
    e = _engine()
    _root(e)
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "root", "DELIVER", "user", result="built it")
    assert any(s["action"] == "validate" for s in T.next_steps(e)["steps"])

    key = e.claims.begin_validation(TaskId("root"))                  # an instrument takes it
    assert e.claims.validation_in_flight(TaskId("root")) is True
    assert not any(s["action"] == "validate" for s in T.next_steps(e)["steps"])

    e.claims.end_validation(key)
    assert any(s["action"] == "validate" for s in T.next_steps(e)["steps"])   # …and back on offer
    e.stop()


def test_the_metrics_say_what_they_are_about():
    """Two readers took a TRUE number for a defect, and both readings were reasonable.

    One drove the plan gate to convergence, honestly recording each criteria fix as `spec_defect`,
    and read `q_T = 0.0` as the system punishing obedience. It is not: §15.4 counts a criteria
    change for a spec defect against the contracts AS ISSUED — fixing bad criteria is exactly what
    lowers it, and the score is about the authoring, never about the fixer. Another read `q_V = 1.0`
    on a graph holding one unverified node as a false all-clear; q_V counts passes later reversed,
    and there had been none.

    Both numbers were right. A right number read as a wrong one is a defect of the surface, so the
    surface now carries what each one is about."""
    e = _engine()
    _root(e)
    out = T.metrics(e)
    assert "means" in out
    assert "AS ISSUED" in out["means"]["q_T"] and "never about the fixer" in out["means"]["q_T"]
    assert "NOT that everything was independently verified" in out["means"]["q_V"]
    assert set(out["means"]) <= set(out)                 # …one line per number actually reported
    e.stop()


def test_a_missing_payload_key_is_named_as_missing_not_as_unknown():
    """"unknown key 'task_id'" was said to someone who had never written `task_id`.

    A KeyError from inside a verb means the caller's payload is missing a key the verb needs — the
    opposite of passing one it does not know. Measured 2026-08-21: a person reverse-engineered three
    payload shapes by feeding wrong ones and reading which key the error named next, and called it
    ~40% of their session."""
    e = _engine()
    out = TL.TOOLS["decompose"](e, "root", [{"id": "kid"}], accepted_risks=REGISTER)
    assert "missing a required key" in out["error"] and "task_id" in out["error"]
    assert "unknown key" not in out["error"]
    assert "--help" in out["error"]                      # …and where the shape is written down
    e.stop()


def test_the_ledger_keeps_the_label_the_caller_put_on_the_call():
    """`tag_last` existed so a caller could say which stage a particular call belonged to, and the
    ledger threw every one of them away — writing the argument `record_llm_usage` was given instead.

    Two sides of one accounting said different words for the same spend (`tag_last("validate_result")`
    against `record_llm_usage("validator", …)`), and a stage nobody passed as the argument — the
    undecided-obligations check, which shares the reviewer's client — never appeared in the ledger at
    all. That is how a check that HAD run looked like one that had not."""
    e = _engine()
    _root(e)

    class _LLM:
        def __init__(self):
            self.calls = [{"model": "sonnet", "output_tokens": 10, "cost_usd": 0.01},
                          {"model": "opus", "output_tokens": 20, "cost_usd": 0.02,
                           "stage": "its-own"}]

    e.record_llm_usage("the-argument", _LLM(), TaskId("root"))
    stages = sorted(r["stage"] for r in e._graph._storage.get_usage())
    assert stages == ["its-own", "the-argument"], stages
    e.stop()


def test_did_this_node_pass_has_one_owner_and_two_honest_answers():
    """The question was written in nine places and three spellings, and they disagreed.

    An enum compare, a `.name` string compare, a `getattr(…, "name", "")` compare — and some of
    them counted AUTO_PASS while others did not, which is a difference in MEANING carried by an
    accident of style. §15.6 records the timeout close apart from a pass precisely because it is not
    one, so there are two predicates and a caller says which question it is asking."""
    e = _engine()
    _root(e)
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "root", "DELIVER", "user", result="did it")
    t = e.graph.get_task(TaskId("root"))
    assert passed(t) is False and settled_positive(t) is False      # VALIDATING is neither

    t.state, t.done_reason = State.DONE, DoneReason.AUTO_PASS       # the timeout's close
    assert passed(t) is False                                       # …nobody gave that verdict
    assert settled_positive(t) is True                              # …and nobody refused it either

    t.done_reason = DoneReason.PASS
    assert passed(t) is True and settled_positive(t) is True
    assert passed(None) is False and settled_positive(None) is False
    e.stop()


def test_a_parent_with_an_escalated_child_does_not_buy_a_validator_run():
    """The pre-check and the gate spelled one rule two ways, and the looser one spent the money.

    `validate_result` refuses to run a model on a parent whose children have not settled — because
    the PASS gate would refuse the verdict anyway (Thm 1: the parent is the AND over its children).
    But it counted an ESCALATED child as settled, while the gate counts only a PASSED one. So a
    parent with an escalated child bought the full validator run and had the verdict refused after
    it was paid for: exactly the waste the pre-check exists to prevent, in the one case it let
    through."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "kid", "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "user")
    T.signal(e, "kid", "DELIVER", "user", result="tried")
    e.graph.get_task("kid").max_iterations = 3     # the budget this test means, stated: the default now sizes an agent's rework loop (12), and the subject here is the escalated child
    for _ in range(4):                                  # exhaust the rework bound → ESCALATED
        T.signal(e, "kid", "FAIL", "user", failed_criteria=["k"])
        if e.graph.get_state(TaskId("kid")).name == "ESCALATED":
            break
        T.signal(e, "kid", "DELIVER", "user", result="again")
    assert e.graph.get_state(TaskId("kid")).name == "ESCALATED"

    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "root", "DELIVER", "user", result="aggregated")
    out = VAL.validate_result(e, "root")
    assert out["waiting_on"] == ["kid"]                  # refused BEFORE any model is spawned
    assert "would be refused at the gate" in out["error"]
    e.stop()


def test_a_revision_that_would_delete_the_contract_is_refused():
    """`revise` with a partial spec silently destroyed the rest of the node.

    Measured 2026-08-21 on the human door: passing `{description: …}` alone wiped the name, all five
    criteria, the ACCEPTED_RISKS, the scope and every criterion→child mapping — and the reply looked
    like an ordinary success. The loss surfaced minutes later as two failing checks, and the contract
    had to be reconstructed from scrollback. `edit_criteria` is documented as carrying the rest,
    which is exactly what lures you in.

    Whole means whole; what changes is that an omission which would DESTROY something is refused and
    named, instead of being performed silently."""
    e = _engine()
    _root(e)
    out = T.revise(e, "root", {"description": "a new description"}, agent="user")
    assert out["would_delete"] == ["criteria", "ACCEPTED_RISKS"]
    assert "edit_criteria" in out["error"]
    assert e.graph.get_task(TaskId("root")).spec.criteria                # …and nothing was lost

    ok = T.revise(e, "root", {"description": "a new description",
                              "criteria": [criterion("c1", "the thing, sharper")],
                              "accepted_risks": [{"item": "fixture", "predictability": "extraordinary", "justification": "accepted", "invalidation_condition": "never", "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY]},
                  agent="user")
    assert ok["description"] == "a new description"                # …and meaning it works
    e.stop()


def test_an_internal_node_can_carry_its_own_recorded_verdict():
    """The two doors disagreed about one act, and the honest one was the closed one.

    `record_verdict` refused the executor's own verdict everywhere, while `signal PASS` accepted it
    on an INTERNAL node — correctly, since §10.3 says such a node self-verifies and the FSM
    applies the seam gate to PUBLIC nodes only. Measured 2026-08-21 on the human door: a lone
    person's node reached DONE/PASS with no evidence anywhere, because the door that would have LEFT
    A RECORD was the one that said no.

    On a seam this still refuses. On an internal node the self-verdict is recorded WITH what was
    observed — which is exactly what the canon asks a self-verifying node to carry."""
    e = _engine()
    T.create_task(e, "root", {
        "name": "root", "description": "a goal",
        "criteria": [criterion("c1", "the thing")],
        "accepted_risks": [{"item": "fixture", "predictability": "extraordinary", "justification": "accepted here", "invalidation_condition": "never", "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY]},
        "sam")
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "internal child",
                             "criteria": [criterion("k", "K")]}, "assignee": "sam", "covers": ["c1"]}], accepted_risks=REGISTER)            # same Del as its parent → INTERNAL
    T.signal(e, "kid", "ACCEPT", "sam")
    T.signal(e, "kid", "DELIVER", "sam", result="wrote kid.py; ran its check, it printed OK", self_validation="PASS")

    rec = T.record_verdict(e, "kid", "PASS", reviewer="sam",
                           observed={"k": {"note": "ran it and read the output: K holds", "ran": ["check k"]}})
    assert rec["recorded"] is True
    assert T.get_verdict(e, "kid")["per_criterion"][0]["evidence"].startswith("ran it")

    T.signal(e, "root", "ACCEPT", "sam")
    T.signal(e, "root", "DELIVER", "sam", result="integrated")
    seam = T.record_verdict(e, "root", "PASS", reviewer="sam", observed={"c1": {"note": "looked at it", "ran": ["check c1"]}})
    assert seam["recorded"] is False and "SEAM" in seam["error"]   # …the seam still refuses
    e.stop()


def test_a_mapping_call_says_what_it_bound_and_what_is_still_uncovered():
    """`map_criterion` echoed the whole parent, so eleven successive calls looked like eleven no-ops.

    Measured 2026-08-21 on the human door: the person could not tell a mapping that landed from one
    that did nothing, and fell back to reading `get_checks` to infer that the coverage check had
    moved. A verb whose whole job is to bind one criterion to one child should say which two."""
    e = _engine()
    _root(e)
    _split(e, {"kid": "c1"}, "user")
    # …the canon's way to an uncovered criterion: a revision of the admitted parent, flagged (§12.10)
    T.edit_criteria(e, "root", [criterion("c1", "one"), criterion("c2", "two"),
                                criterion("c3", "three")], agent="user")
    # …one hole bound while another stands is a re-admission short of the Syntactic level, refused whole (§11.5) and
    # told the one act that lifts both; with the other covered too, the binding says which two it bound
    refused = T.map_criterion(e, "root", "kid", "c2")
    assert refused.get("refused") and "mappings=" in refused["error"]
    T.decompose(e, "root", [], mappings=[{"criterion_name": "c3", "child_id": "kid"}, {"criterion_name": "c2", "child_id": "kid"}])
    T.edit_criteria(e, "root", [criterion("c1", "one"), criterion("c2", "two"), criterion("c3", "three"),
                                criterion("c4", "four")], agent="user")
    out = T.map_criterion(e, "root", "kid", "c4")
    assert out["mapped"] == "root.c4 is covered by kid"
    assert out["covers_now"] == ["c1", "c2", "c3", "c4"] and out["still_uncovered"] == []
    e.stop()


def test_the_graph_read_names_who_holds_each_node():
    """`get_graph` answered `assignee: null` for every node while `get_task` named the executor.

    Measured 2026-08-21: the bird's-eye view is where you look to see who is holding what, and it
    was the one view that would not say."""
    e = _engine()
    _root(e)
    node = [n for n in T.get_graph(e, "root", whole=True)["nodes"] if n["id"] == "root"][0]
    assert node["assignee"] == "user"
    e.stop()


def test_the_review_hands_back_the_exact_string_a_dispute_takes():
    """The dispute key is not always the finding's own text, and no reader could see the difference.

    A conflict is disputed as "conflict: <a>, <b>" and an undecided obligation as
    "undecided: <obligation>" — neither prefix appeared in the findings list or in the help, so the
    first dispute of each kind was REJECTED and the error message was what taught the form
    (measured 2026-08-21). `get_review` now hands back the exact strings that are open."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "child", "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    e._graph._storage.store_critique(TaskId("root"), json.dumps({
        "node_id": "root", "gate_passed": True, "semantic_covered": False,
        "criteria_verdicts": [{"criterion": "c1", "verdict": "insufficient",
                               "why": "the children do not carry it"}],
        "undecided_obligations": [{"obligation": "the package is importable", "why": "no criterion says so"}],
        "conflicts": [], "iteration": 0, "reopens": 0, "revisions": 0,
    }))
    root = e.graph.get_task(TaskId("root")); root.verified = True; e._graph.save_task(root)
    keys = T.get_review(e, "root")["dispute_keys"]
    assert "undecided: the package is importable" in keys and "c1" in keys
    T.dispute_finding(e, "root", "undecided: the package is importable", why="the criterion c1 carries it")
    assert "undecided: the package is importable" not in T.get_review(e, "root")["dispute_keys"]
    e.stop()


def test_a_second_refused_report_says_not_to_run_it_again():
    """Three ⊥ in a row on one node cost four paid runs and nothing anywhere said that was abnormal.

    Measured 2026-08-21 on the human door: ~3 minutes and ~$0.5, each refusal naming a DIFFERENT
    undecided criterion, with no cap, no count and no line about how many attempts is reasonable. A
    ⊥ is not a transient error: the second one on a node is evidence about the CONTRACT, and the
    move at that point is a stronger model or your own verdict, not a third run."""
    e = _engine()
    _root(e)
    e.record_rejected_report(TaskId("root"), "criterion c1 was never decided")
    assert T.get_verdict(e, "root")["refused_report"]["refusals_on_this_node"] == 1
    e.record_rejected_report(TaskId("root"), "criterion c2 was never decided")
    rej = T.get_verdict(e, "root")["refused_report"]
    assert rej["refusals_on_this_node"] == 2
    assert rej["why_it_is_not_a_verdict"] == "criterion c2 was never decided"   # the last one stands
    e.stop()


def test_a_signal_reply_does_not_tell_you_to_do_someone_elses_work():
    """The `next` a signal hands back skipped the ownership filter the frontier applies.

    Measured on the MCP door 2026-08-21: signalling on the parent answered "EXECUTE leaf 'X' … do
    the actual work", where X's Del was a running executor — while `next_steps` on the same node
    said "NOT YOURS (Del=…) — do NOT execute or signal for it". The tester nearly duplicated an
    executor's work on it. Del is load-bearing in every surface that speaks about a node, or in
    none."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "child", "criteria": [criterion("k", "K")]}, "assignee": "someone-else", "covers": ["c1"]}], accepted_risks=REGISTER)
    out = T.signal(e, "root", "ACCEPT", "user")
    assert out["accepted"] is True
    assert "'kid'" in out["next"] and "NOT YOURS" in out["next"] and "someone-else" in out["next"]
    assert out["next_is_mine"] is False
    e.stop()


def test_the_frontier_does_not_offer_an_accept_the_plan_gate_refuses(monkeypatch):
    """`next_steps` listed a child as takeable, `mine: true`, while the engine refused its ACCEPT.

    Measured on the MCP door 2026-08-21: step 1 said the children could not start and step 2 told
    the caller to TAKE one; `signal(ACCEPT)` answered "cannot execute … its parent's plan has no
    CURRENT Level-2 verdict". The parent's plan step is the real one. The child is not silently
    dropped either — it moves to `waiting`, with what it waits on and what opens it."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e = _engine()
    _root(e)
    T.signal(e, "root", "ACCEPT", "user")
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "child", "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    steps = T.next_steps(e)
    assert not [s for s in steps["steps"] if s["task_id"] == "kid" and s["action"] == "accept"]
    held = [w for w in steps.get("waiting", []) if w["task_id"] == "kid"]
    assert held and "review_decomposition('root')" in held[0]["opens_with"]
    # …and the engine agrees in the other direction: the offer would have been refused
    refused = T.signal(e, "kid", "ACCEPT", "user")
    assert refused["accepted"] is False and "Level-2" in refused["error"]
    e.stop()


def test_the_verdict_record_names_the_validator_role_not_the_verb():
    """`register_agent` promised `will_be_validated_by: w5-val-1`, and nothing could confirm it after.

    Measured on the MCP door 2026-08-21: every verdict in the run read `validator:
    "validate_result"` — the verb — and the role's id appeared nowhere in the record or the log, so
    the tester could not tell whether their own instrument or an inherited stale one had validated.
    When a registered role drives the validation, its id is what goes on the record."""
    e = _engine()
    _root(e)
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "root", "DELIVER", "user", result="did it")
    e.record_exec_verdict(TaskId("root"), "PASS", [], "w5-val-1",
                          per_criterion=[{"criterion": "c1", "verdict": "pass",
                                          "evidence": "ran it",
                                          "probe": criterion("c1")["check"]}],
                          generation=e.graph.generation_of(TaskId("root")))
    assert T.get_verdict(e, "root")["validator"] == "w5-val-1"
    e.stop()


def test_auto_decompose_can_delegate_the_work_without_handing_over_the_plan():
    """Passing an executor's id as `assignee` handed them the whole graph, issuer rights included.

    Measured 2026-08-21: a caller who meant "delegate this to X" spent fifteen minutes locked out of
    their own plan — their `edit_criteria`, `map_criterion` and PASS on the children were refused,
    because the root's Del is the children's ISSUER (§10.1) — and got out by reassigning the root
    back. The parameter was right about what it does; what was missing was a name for the other
    thing, which is what a caller almost always means: the children go to them, the root stays
    with you."""
    e = _engine()
    spec = {"name": "goal", "root_criteria": [criterion("c1", "one")],
            "accepted_risks": [{"item": "fixture", "predictability": "EXTRAORDINARY", "justification": "accepted", "invalidation": "never", "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY],
            "subtasks": [{"id": "kid", "description": "the work",
                          "criteria": [criterion("k", "K")]}],
            "mappings": [{"criterion": "c1", "child_id": "kid"}], "deps": []}
    build_graph_live(spec, "a goal", e, root_id="root", assignee="coordinator",
                     child_assignee="worker-1")
    assert e.graph.get_task(TaskId("root")).assignee == "coordinator"     # …the plan stays with its author
    assert e.graph.get_task(TaskId("root.kid")).assignee == "worker-1"    # …and the work is delegated
    e.stop()


def test_a_self_executed_leaf_cannot_close_on_nothing():
    """DELIVER → PASS eight seconds apart, DONE, and no evidence anywhere.

    Measured on the human door 2026-08-21, and it is the product's headline claim failing: a leaf
    whose Del equals its parent's went `DELIVER` then its own `PASS`, reached DONE, and `get_verdict`
    answered "no execution verdict recorded — it has not been validated" about that same node. The
    canon does say such a node self-verifies rather than being validated independently (§10.3) — but
    it self-verifies THROUGH the check its DELIVER carries, and a verdict with nothing behind it is
    ⊥, not a pass (§2.3). Either door leaves a record; neither may be skipped."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "internal child",
                             "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "user")
    T.signal(e, "kid", "DELIVER", "user", result="wrote the code")     # …and checked nothing
    refused = T.signal(e, "kid", "PASS", "user")
    assert refused["accepted"] is False and "self-check" in refused["error"]
    assert e.graph.get_state(TaskId("kid")).name == "VALIDATING"

    # …and the two ways to say it. From VALIDATING the node is past delivering, so the record is the
    # door: `record_verdict` with what was observed.
    T.record_verdict(e, "kid", "PASS", reviewer="user", observed={"k": {"note": "ran it: K holds", "ran": ["check k"]}})
    assert T.signal(e, "kid", "PASS", "user")["accepted"] is True
    rec = T.get_verdict(e, "kid")
    assert rec["verdict"] == "PASS" and rec["validator"] == "user"      # …and DONE has a record now
    assert "ran it" in rec["per_criterion"][0]["evidence"]

    # The other door: a DELIVER that carries its self-check needs nothing else afterwards.
    T.decompose(e, "root", [{"task_id": "kid2", "spec": {"description": "another internal child",
                              "criteria": [criterion("k2", "K2")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid2", "ACCEPT", "user")
    T.signal(e, "kid2", "DELIVER", "user", result="ran it: K2 holds", self_validation="PASS")
    assert T.signal(e, "kid2", "PASS", "user")["accepted"] is True
    assert T.get_verdict(e, "kid2")["verdict"] == "PASS"
    e.stop()


def test_the_roster_verbs_are_on_every_door(tmp_path, monkeypatch):
    """`register_agent` lived on the AGENT door alone, so a person could not delegate at all.

    Measured on the human door 2026-08-21: the log repeatedly told the tester to `reassign` the node
    to a registered role, `gfso run` had no such verb, and `POST /api/run/register_agent` answered
    `unknown tool 'register_agent'`. Delegation, parallel execution and an independent validator were
    all unreachable from the CLI and the HTTP API — the whole half of the product that the graph is
    for. One roster, one implementation, every door."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path))
    assert "register_agent" in TL.TOOLS and "list_agents" in TL.TOOLS
    e = _engine()
    out = TL.TOOLS["register_agent"](e, "w-exec-1", "llm-executor", workdir=workdir(tmp_path))   # …a repository, as every directory a role is named in
    assert out["will_be_validated_by"]                      # …and it says who would validate its work
    assert "w-exec-1" in TL.TOOLS["list_agents"](e)["agents"]
    e.stop()


def test_the_signal_that_finishes_a_node_still_answers_with_a_next():
    """The one signal in the protocol whose reply carried nothing.

    Measured on the human door 2026-08-21: `PASS` on a leaf came back as
    `{"accepted": true, "state": "DONE"}` — every other signal hands back the next step — and the
    person had to call `next_steps` to find out where they were. A node finishing is exactly the
    moment to say where the work goes on."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "internal child",
                             "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "user")
    T.signal(e, "kid", "DELIVER", "user", result="ran it: K holds", self_validation="PASS")
    done = T.signal(e, "kid", "PASS", "user")
    assert done["state"] == "DONE" and done["next"]          # …it says something
    assert "next_steps" in done["next"] or "root" in done["next"]
    e.stop()


def test_an_edit_that_sends_the_node_back_to_offered_says_so():
    """`edit_criteria` moved a node from EXECUTING to OFFERED with nothing in the reply about it.

    Measured on the human door 2026-08-21. Both effects are canon — a contract change is a REVISION
    and the executor consents again (Inv-1 §12.3), and the edit stales the plan's Level-2 verdict
    (§9.5) — and both were silent, so the node looked like it had moved on its own."""
    e = _engine()
    _root(e)
    T.signal(e, "root", "ACCEPT", "user")
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "child", "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    out = T.edit_criteria(e, "root", [criterion("c1", "the thing, sharper")],
                          agent="user")
    assert out["state"] == "OFFERED"
    assert "EXECUTING → OFFERED" in out["state_changed"] and "ACCEPT" in out["state_changed"]
    assert "review_decomposition" in out["state_changed"]      # …it has children, so the plan stales
    e.stop()


def test_the_log_names_a_reopen_as_a_reopen():
    """The log said `ASSIGN … DONE → OFFERED` to a person who had called `reopen`.

    Protocol-correct — R′ is restoration through a re-ASSIGN under the standing contract, not a 13th
    signal (§12.14) — and it showed a verb they never used (measured 2026-08-21). The signal keeps its
    name; the line says what it was."""
    e = _engine()
    T.create_task(e, "solo", {"name": "solo", "description": "a goal",
                              "criteria": [criterion("c1", "the thing")]}, "user")
    T.signal(e, "solo", "ACCEPT", "user")
    T.signal(e, "solo", "DELIVER", "user", result="did it")
    # a ROOT is a seam, so its PASS needs a verdict from someone else (§10.3) — that is not what this
    # test is about, so an independent reviewer records one
    T.record_verdict(e, "solo", "PASS", reviewer="someone-else", observed={"c1": {"note": "ran it", "ran": ["check c1"]}})
    T.signal(e, "solo", "PASS", "user")
    T.reopen(e, "solo", "user")
    line = e._graph._storage.get_pipeline()[-1]["message"]
    assert "DONE → OFFERED" in line and "reopen" in line
    e.stop()


def test_a_parent_in_validating_whose_children_wait_on_its_plan_still_has_a_step(monkeypatch):
    """The frontier went EMPTY on a live run, for fifty-one minutes, and said nothing.

    Measured on the E3 arm 2026-08-21: the root was FAILed, repaired its plan from REWORKING (which
    stales the Level-2 verdict, §9.5) and re-DELIVERED, so it sat in VALIDATING with its children
    re-opened to OFFERED. The children could not start — the gate correctly holds them until the
    repaired plan is checked — the root's own validation is skipped while its children are unsettled
    (Thm 1), and the step that would have opened everything was written to fire only on an EXECUTING
    parent. Nothing was actionable anywhere in the graph. The plan step is about the PLAN, not about
    where the parent happens to stand."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e = _engine()
    _root(e)
    T.signal(e, "root", "ACCEPT", "user")
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "child", "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "root", "DELIVER", "user", result="aggregated")     # …parent now VALIDATING
    assert e.graph.get_state(TaskId("root")).name == "VALIDATING"

    steps = T.next_steps(e)
    plan = [s for s in steps["steps"] if s["action"] == "review"]
    assert plan and plan[0]["task_id"] == "root"                      # …there IS a step
    assert "review_decomposition" in plan[0]["directive"]
    e.stop()


def test_the_plan_gate_holds_every_door_into_execution(monkeypatch):
    """A child got into EXECUTING by disputing its contract and being told no.

    Walking the protocol on 2026-08-21: CHALLENGE before consent, then REJECT_CHALLENGE, landed the node in EXECUTING.
    §12.4 returns a challenge rejected before consent to the OFFER — consent is the executor's ACCEPT alone (Inv-1) —,
    so the way into work stays the ACCEPT. The issuer's answer itself is not refused for a review only the decomposer
    runs (§12.16 (ii); audit K1, 2026-11-28): refused, a false challenge on another executor's child was a free veto."""
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "the work", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "CHALLENGE", "worker", justification="the criterion names a missing file")
    answered = T.signal(e, "kid", "REJECT_CHALLENGE", "user", justification="the file is created by the build")
    assert answered["accepted"] is True, answered
    assert e.graph.get_state(TaskId("kid")).name == "OFFERED"        # …back to the offer, not executing
    e.stop()


def test_the_step_for_a_blocked_node_belongs_to_the_side_that_can_send_it():
    """The frontier offered `resolve` to the BLOCKED node's own executor, who was then refused.

    RESOLVE_BLOCK is the ISSUER's signal (§11.2 role table) — "worker is not issuer for kid" is what
    the FSM said to whoever took the step. The affordance and the machine disagreeing about one act
    is the defect this surface exists to prevent (found by walking the protocol 2026-08-21)."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "the work", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "worker")
    T.signal(e, "kid", "BLOCK", "worker", reason="waiting on a decision")
    steps = T.next_steps(e, actor="worker")
    mine = [s for s in steps["steps"] if s["task_id"] == "kid"]
    assert mine and mine[0]["action"] == "resolve" and mine[0]["mine"] is False   # …not the worker's
    theirs = T.next_steps(e, actor="user")
    assert [s for s in theirs["steps"] if s["task_id"] == "kid"][0]["mine"] is True
    e.stop()


def test_a_cancelled_child_says_which_parent_criteria_it_was_carrying():
    """The plan quietly became a different plan and every surface read clean.

    Walked by hand 2026-08-21: the only child covering a root criterion was cancelled, and with no
    children left the parent reads as a LEAF — so the coverage checks stop applying, `list_holes`
    comes back empty, and the graph looks exactly as it does when nothing happened. Structurally
    correct, and indistinguishable from "nothing changed" to the person who just cancelled. They are
    the one who has to decide what carries those criteria now."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "the work", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "CANCEL", "user", reason="the goal changed")
    gone = T.signal(e, "kid", "CONFIRM_CANCEL", "worker")
    assert gone["state"] == "ABANDONED"
    lost = gone["coverage_lost"]
    assert lost["parent_id"] == "root" and lost["criteria_it_carried"] == ["c1"]
    assert lost["children_left"] == [] and "leaf" in lost["what_now"]
    e.stop()


def test_both_kinds_of_waiting_explain_themselves_the_same_way():
    """One answer carried two waits and only one of them said anything.

    Measured on the human door 2026-08-21: the plan-gated entry carried `assignee`, `why` and
    `opens_with`; the dependency-gated ones carried a bare list of producer ids. Same list, same
    reader, same question — why is this node not moving."""
    e = _engine()
    _root(e)
    T.edit_criteria(e, "root", [criterion("c1", "one"),
                                criterion("c2", "two")], agent="user")
    _split(e, {"parser": "c1", "cli": "c2"}, "user")
    T.add_dependency(e, "parser", "cli", glue="cli imports parse()")
    waiting = {w["task_id"]: w for w in T.next_steps(e).get("waiting", [])}
    assert waiting["cli"]["waits_on"] == ["parser"]
    assert waiting["cli"]["why"] and waiting["cli"]["opens_with"] and waiting["cli"]["assignee"]
    e.stop()


def test_a_refused_cycle_names_the_path_and_the_two_ways_out():
    """"would create a cycle" left the person guessing which end they had backwards.

    A Dep says the CONSUMER waits for its PRODUCER (§2), and the path that already exists is right
    there to be named — along with the honest second possibility: two nodes that really need each
    other are one node."""
    e = _engine()
    _root(e)
    T.edit_criteria(e, "root", [criterion("c1", "one"),
                                criterion("c2", "two")], agent="user")
    _split(e, {"a": "c1", "b": "c2"}, "user")
    T.add_dependency(e, "a", "b", glue="b uses a")
    out = TL.TOOLS["add_dependency"](e, "b", "a", glue="circular")
    assert out["refused"] is True
    assert "remove_dependency" in out["error"] and "one node" in out["error"]


def test_a_node_the_graph_cannot_move_past_is_named_even_when_something_else_is_actionable(
        monkeypatch):
    """An escalated child was invisible while a sibling step existed.

    The frontier names stranded nodes only when NOTHING is actionable — so a root with one escalated
    child and one takeable sibling reported the sibling and said nothing about the child that had
    already made the root impossible (walked by hand 2026-08-21). A parent's PASS is the AND over its
    children: an ESCALATED child below and nothing above it can complete until its issuer moves.

    And on the node itself, "the state is terminal" sent a person hunting through four verbs for one
    that was not refused. ESCALATED is not terminal: it is the ISSUER's waiting state, symmetric to
    OFFERED, and it admits three acts (§12.5) — re-ASSIGN through a revision (which may carry only a
    raised `max_iterations`), the universal CANCEL that cascades the live subtree, and its own
    TIMEOUT, which closes the task and never auto-passes. So the frontier names the issuer and those
    acts rather than prescribing a re-decomposition around a node one revision away from running,
    and the door offers the acts instead of an empty list with a recovery note beside it."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")   # this walk is about the terminal, not the plan gate
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "the work", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "worker")
    e.graph.get_task("kid").max_iterations = 3     # the budget this test means, stated: the default now sizes an agent's rework loop (12), and the subject here is the escalated child
    for _ in range(4):     # the default rework budget, spent to its end (§12.4)
        T.signal(e, "kid", "DELIVER", "worker", result="attempt")
        T.signal(e, "kid", "FAIL", "user", failed_criteria=["k"])
    assert e.graph.get_state(TaskId("kid")).name == "ESCALATED"

    out = T.next_steps(e)
    assert out.get("steps")                                        # …something else IS actionable
    stranded = {s["task_id"]: s for s in out.get("stranded", [])}
    assert "kid" in stranded, out
    opens = stranded["kid"]["opens_with"]
    assert opens == e.issuer_moves_on(TaskId("kid")), opens
    for act in ("revise", "max_iterations", "CANCEL"):
        assert act in opens, f"the issuer's act '{act}' is not named: {opens}"

    acts = T.available_actions(e, "kid", agent="user")
    assert set(acts["actions"]) == {"CANCEL", "ASSIGN"}, acts
    assert "revise(" in acts["gate"], acts["gate"]
    e.stop()


def test_a_read_does_not_bring_a_project_into_existence(tmp_path, monkeypatch):
    """`get_task root project=beta` answered "unknown task" and left a beta.db behind.

    Measured 2026-08-21 on the CLI: every typo in a `project=` became a permanent project, and the
    installation had accumulated 315 of them — one per mistake, indistinguishable in the list from
    the ones that hold real work. Only the verbs that AUTHOR create; everything else says there is no
    such project and names the two that do."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    reg = ProjectRegistry()
    with pytest.raises(KeyError):
        reg.engine("beta", create=False)
    assert not list(tmp_path.glob("beta.db"))               # …and nothing was left behind
    reg.engine("beta")                                      # the authoring path still creates
    assert reg.engine("beta", create=False) is not None      # …and afterwards a read finds it


def test_a_locked_terminal_does_not_offer_the_signal_that_would_reopen_it():
    """`reopen` explained itself perfectly and the affordance list beside it still said ASSIGN.

    A terminal node lists ASSIGN because §12.14's R′ edge rides on it — but that edge is double-gated
    (not consumed, reopens left), and with the gate shut the FSM answers "its transition GUARD
    refused it — the precondition does not hold", which names nothing. Walked by hand 2026-08-21 on a
    consumed child. One owner for the gate's reason: the verb refuses in those words and the
    affordance surface removes the act and gives the same sentence."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "the work", "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "user")
    T.signal(e, "kid", "DELIVER", "user", result="wrote kid.py; ran its check, it printed OK", self_validation="PASS")
    T.signal(e, "kid", "PASS", "user")
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "root", "DELIVER", "user", result="integrated")      # …the parent stakes on it

    assert T.reopen(e, "kid", "user")["consumed"] is True
    acts = T.available_actions(e, "kid", agent="user")
    assert "ASSIGN" not in acts["actions"] and "CONSUMED" in acts["gate"]
    assert acts["why_none"] == acts["gate"]              # …and not a general lecture about roles
    e.stop()


def test_the_risk_register_answers_with_what_it_recorded():
    """A classified risk came back as its bare sentence.

    CHECK-4 demands a predictability verdict per factor, with a justification and an invalidation
    condition (§9.2) — and the node projection carries each risk's `item` alone, so a person who
    typed all four fields got the first one back and no way to see whether the rest landed (walked by
    hand 2026-08-21)."""
    e = _engine()
    _root(e)
    out = T.edit_accepted_risks(e, "root", [
        {"item": "the terminal may not support colour", "predictability": "STATISTICAL",
         "justification": "common, and the fallback is plain text",
         "invalidation_condition": "a user reports garbled output"}], agent="user")
    rec = out["accepted_risks_recorded"][0]
    assert rec["predictability"] == "STATISTICAL" and rec["justification"].startswith("common")
    assert rec["invalidation_condition"] == "a user reports garbled output"
    e.stop()


def test_a_dispute_key_that_differs_only_in_mangled_punctuation_still_lands(monkeypatch):
    """The refusal said the key was not open and listed that same key as open.

    A finding's text carries the em-dashes a model writes; copied back through a console with a
    legacy code page it becomes a string that looks identical and is not ("—" arrives as "вЂ”").
    Measured on the human door 2026-08-21: twenty minutes lost, and the caller was locked out of the
    only exit from the plan gate, because `dispute_finding` is what discharges a finding you believe
    is wrong. One unambiguous near-match is accepted; the answer says which key it landed on."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "child", "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    e._graph._storage.store_critique(TaskId("root"), json.dumps({
        "node_id": "root", "gate_passed": True, "semantic_covered": False,
        "criteria_verdicts": [], "conflicts": [],
        "undecided_obligations": [{"obligation": "the package is importable — as a module",
                                   "why": "no criterion says so"}],
        "iteration": 0, "reopens": 0, "revisions": 0}))
    root = e.graph.get_task(TaskId("root")); root.verified = True; e._graph.save_task(root)

    mangled = "undecided: the package is importable вЂ” as a module"
    out = T.dispute_finding(e, "root", mangled, why="the criterion c1 carries it")
    assert out["disputed"] == "undecided: the package is importable — as a module"
    assert T.get_review(e, "root")["dispute_keys"] == []
    e.stop()


def test_a_parent_delivered_too_early_is_not_offered_and_not_hidden():
    """Offered by one surface, accepted by the FSM, then invisible for an hour.

    Measured on the human door 2026-08-21: `available_actions` listed DELIVER on a root whose five
    children were unfinished; the FSM took it; no validator could validate it (a verdict would be
    refused at the gate, Thm 1); its own PASS was refused; and the node then appeared in NEITHER
    `steps` nor `waiting` — the frontier that exists to say what to do never mentioned it again. The
    signal stays admissible where §12.4 admits it; what stops is recommending it, and what starts is
    saying where the node went."""
    e = _engine()
    _root(e)
    T.signal(e, "root", "ACCEPT", "user")
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "child", "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)

    acts = T.available_actions(e, "root", agent="user")
    assert "DELIVER" not in acts["actions"] and "Thm 1" in acts["gate"]

    T.signal(e, "root", "DELIVER", "user", result="probe")           # …still admissible by hand
    assert e.graph.get_state(TaskId("root")).name == "VALIDATING"
    out = T.next_steps(e)
    assert not [s for s in out["steps"] if s["task_id"] == "root"]
    parked = [w for w in out.get("waiting", []) if w["task_id"] == "root"]
    assert parked and "kid" in parked[0]["waits_on"] and "Thm 1" in parked[0]["why"]
    e.stop()


def test_what_the_run_cost_is_answerable_from_the_graphs_own_doors():
    """The money lived on one door, so delegated execution cost was invisible.

    Measured on the agent door 2026-08-21, in the tester's own words: "for a system whose whole pitch
    is that the graph is the truth, the graph cannot tell me what the run cost". `/api/usage` existed;
    an agent or a person at the shell had no verb for it, and `metrics` speaks only of quality."""
    e = _engine()
    _root(e)
    e.record_llm_usage("executor", [{"cost_usd": 0.25, "output_tokens": 100, "duration_ms": 900,
                                     "model": "sonnet"}], TaskId("root"))
    out = TL.TOOLS["usage"](e)
    assert out["cost_usd"] == 0.25 and out["by_stage"]["executor"]["calls"] == 1
    assert out["costed_calls"] == 1        # …"free" and "not reported" stay distinguishable
    assert TL.TOOLS["usage"](e, detail=True)["calls_detail"][0]["stage"] == "executor"
    e.stop()


def test_the_roster_verbs_do_not_ask_for_a_project_that_has_no_graph_yet(tmp_path, monkeypatch):
    """A newcomer's first command was refused for a project that did not exist yet.

    `register_agent`'s own help says the roster is one server-wide fact — and the call was gated on a
    graph existing, so registering a role before authoring anything answered "no such project"
    (measured on a cold start 2026-08-21). The roster verbs are about the roster."""
    monkeypatch.setenv("GFSO_HOME", str(tmp_path))
    assert {"register_agent", "unregister_agent", "list_agents"} <= set(T.PROJECTLESS_VERBS)
    e = _engine()
    out = TL.TOOLS["register_agent"](e, "w-val-1", "llm-validator", workdir=workdir(tmp_path))   # …a repository, as every directory a role is named in
    assert out["registered"] == "w-val-1"
    e.stop()


def test_an_edit_does_not_demand_a_name_the_door_never_asked_for():
    """"edit_criteria needs agent" — and nothing anywhere names a default.

    There is no `whoami` on this door; a person guessed a name that happened to work, and had no
    second guess if it had not (measured on a cold start 2026-08-21). The caller's standing identity
    is what the agent door has always used, and naming yourself still overrides it."""
    e = _engine()
    _root(e)
    out = T.edit_criteria(e, "root", [criterion("c1", "the thing, sharper")])
    assert out["criteria"][0]["description"] == "the thing, sharper"
    risks = T.edit_accepted_risks(e, "root", [{"item": "x", "predictability": "EXTRAORDINARY",
                                               "justification": "j", "invalidation_condition": "i"}])
    assert risks["accepted_risks_recorded"][0]["predictability"] == "EXTRAORDINARY"
    e.stop()


def test_a_cancelled_childs_coverage_mapping_does_not_lock_the_parent_forever():
    """One refusal in the whole run had no way forward, and it was this one.

    Cancel a child and the parent still points at it, so CHECK-1 reads an invalid mapping — correctly,
    and permanently: measured on the human door 2026-08-21, `map_criterion` could only add a second
    mapping beside the dead one, `edit_criteria` did not touch it, `revise` and `create_task` refused,
    and the person escaped by guessing an undocumented rebuild that wiped every other mapping in the
    graph. A re-author is the node's own act on its own coverage, so it prunes what no longer exists —
    the criterion becomes an honest CHECK-1 hole a person can actually close. Since the checks read the split
    as it stands (§12.6), the mapping onto the cancelled child covers nothing from the cancellation on: the hole
    is the honest one at once, and the re-author keeps it so."""
    e = _engine()
    _root(e)
    T.edit_criteria(e, "root", [criterion("c1", "one"),
                                criterion("c2", "two")])
    _split(e, {"kid": "c1", "other": "c2"})
    T.signal(e, "kid", "CANCEL", "user", reason="the goal changed")
    T.signal(e, "kid", "CONFIRM_CANCEL", "worker")
    assert [h for h in T.list_holes(e, "root")["holes"] if "uncovered criteria" in h["details"]]   # …an honest hole

    T.edit_criteria(e, "root", [criterion("c1", "one, restated"),
                                criterion("c2", "two")])
    assert not [h for h in T.list_holes(e, "root")["holes"]
                if "invalid mappings" in h["details"]]              # …and a re-author clears it
    assert [h for h in T.list_holes(e, "root")["holes"] if "uncovered criteria" in h["details"]]
    e.stop()


def test_a_mapping_call_does_not_throw_away_a_delivery_in_flight():
    """A coverage repair re-opened a node mid-validation and said nothing.

    Measured on the human door 2026-08-21: a node in VALIDATING with a validator running was re-opened by a
    `map_criterion` call, the delivery and the validation were both lost, and the reply mentioned no state change.
    The mapping is the split's (§2.4), not the child's packet (§10.1): binding it re-admits the split and the child
    keeps its delivery (critic r15)."""
    e = _engine()
    _root(e)
    T.edit_criteria(e, "root", [criterion("c1", "one"),
                                criterion("c2", "two")])
    _split(e, {"kid": "c1", "other": "c2"})
    T.signal(e, "kid", "ACCEPT", "worker")
    T.signal(e, "kid", "DELIVER", "worker", result="did it")       # …now VALIDATING

    out = T.map_criterion(e, "root", "kid", "c2")
    assert out["mapped"] == "root.c2 is covered by kid"
    assert e.graph.get_state(TaskId("kid")).name == "VALIDATING"          # …nothing was thrown away
    e.stop()


def test_a_cancel_says_what_is_at_stake_before_the_point_of_no_return():
    """The coverage loss was reported one step too late.

    CANCELLING admits only CONFIRM_CANCEL, so by the time the answer named what the node was
    carrying, the decision had been made (measured on the human door 2026-08-21: "that is exactly the
    information I needed one step earlier")."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "the work", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)
    out = T.signal(e, "kid", "CANCEL", "user", reason="the goal changed")
    assert out["state"] == "CANCELLING"
    assert out["coverage_at_stake"]["criteria_it_carried"] == ["c1"]
    e.stop()


def test_editing_a_finished_node_says_the_verdict_is_gone():
    """An edit dropped a PASSED child back to OFFERED and the reply read like any other edit.

    Editing the contract of a settled node is a reopen with a new one (R′, §12.14): it spends a reopen
    and the verdict is gone, re-earned by fresh contact. `reopen` says exactly that; the edit that
    does the same thing said only that the executor consents again. Measured on the human door
    2026-08-21: recovering cost a plan review, seven disputes, a re-delivery and two validations."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "the work", "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "user")
    T.signal(e, "kid", "DELIVER", "user", result="ran it: K holds", self_validation="PASS")
    T.signal(e, "kid", "PASS", "user")
    assert e.graph.get_state(TaskId("kid")).name == "DONE"

    out = T.edit_criteria(e, "kid", [criterion("k", "K, sharper")])
    assert out["state"] == "OFFERED"
    assert "verdict is GONE" in out["state_changed"] and "reopen is spent" in out["state_changed"]
    e.stop()


def test_a_self_report_is_recorded_once_not_copied_per_criterion():
    """Eight criteria, eight identical blobs, in the field a reader trusts for per-criterion evidence.

    A DELIVER carrying `self_validation` records the executor's own verdict (§10.3) — and it was
    written into a slot for EVERY criterion, so the record read like a per-criterion attestation
    nobody had made. The tester's words on 2026-08-22: "that is the shape of a false green". What is
    true is what is stored: one self-report, marked as self-reported, with the delivery beside it."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "internal child",
                             "criteria": [criterion("k1", "K1"),
                                          criterion("k2", "K2")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "user")
    T.signal(e, "kid", "DELIVER", "user", result="built it; ran the suite", self_validation="PASS")
    rec = T.get_verdict(e, "kid")
    assert len(rec["per_criterion"]) == 1                      # …one report, not one per criterion
    assert "SELF-REPORTED by user" in rec["per_criterion"][0]["evidence"]
    assert rec["delivered"] == "built it; ran the suite"
    e.stop()


def test_assign_on_a_finished_node_says_it_is_a_reopen():
    """The only action offered on a finished root was the word ASSIGN, and taking it destroyed DONE.

    Measured on the human door 2026-08-22: a self-assignment that changed nothing — `agent` → `agent`
    — reverted DONE to OFFERED, dropped the verdict and spent a reopen; recovering cost a re-delivery
    and a $0.60 opus re-validation. The signal IS legitimately open there (R′ rides on it, §12.14);
    what its name does not say is what it does to a node that has finished."""
    e = _engine()
    T.create_task(e, "solo", {"name": "solo", "description": "a goal",
                              "criteria": [criterion("c1", "the thing")]}, "user")
    T.signal(e, "solo", "ACCEPT", "user")
    T.signal(e, "solo", "DELIVER", "user", result="did it")
    T.record_verdict(e, "solo", "PASS", reviewer="someone-else", observed={"c1": {"note": "ran it", "ran": ["check c1"]}})
    T.signal(e, "solo", "PASS", "user")
    assert e.graph.get_state(TaskId("solo")).name == "DONE"

    acts = T.available_actions(e, "solo", agent="user")
    assert "ASSIGN" in acts["actions"]                       # …still open, and now explained
    assert "REOPEN" in acts["gate"] and "verdict is GONE" in acts["gate"]
    e.stop()


def test_a_rebuild_leaves_one_criterion_per_name():
    """A refine left two criteria with one name and contradictory text.

    Measured on the human door 2026-08-22: `dep__D1_scaffold` appeared twice on a child — one naming
    a package the decomposer had invented and since renamed away, one naming the real one. Worse than
    confusing: `record_verdict` takes its evidence as a mapping keyed BY CRITERION NAME, so two
    criteria of one name cannot be validated separately at all — one silently overwrites the other."""
    e = _engine()
    spec = {"name": "goal", "root_criteria": [criterion("c1", "one")],
            "accepted_risks": [{"item": "fixture", "predictability": "EXTRAORDINARY", "justification": "accepted", "invalidation": "never", "p": 0.01, "impact": "the run stops and is resumed"}, DENIAL_ENTRY],
            "subtasks": [{"id": "kid", "description": "the work",
                          "criteria": [criterion("k", "the first statement"),
                                       criterion("k", "the restatement")]}],
            "mappings": [{"criterion": "c1", "child_id": "kid"}], "deps": []}
    build_graph_live(spec, "a goal", e, root_id="root", assignee="user")
    crits = e.graph.get_task(TaskId("root.kid")).spec.criteria
    assert [c.name for c in crits] == ["k"]                  # …one per name
    assert crits[0].description == "the restatement"          # …the current statement wins
    e.stop()


def test_the_directive_lists_every_criterion_the_record_will_demand():
    """A person validated exactly the criteria the directive printed and was refused for missing one.

    V is the conjunction over ALL criteria (§2) — one whose check reads the producer's result included —
    and `record_verdict` enforces exactly that. The directive listed only the node's own, dropping the
    seams, so following the instruction was an error (measured on the human door 2026-08-22, two
    round-trips)."""
    e = _engine()
    _root(e)
    T.edit_criteria(e, "root", [criterion("c1", "one"),
                                criterion("c2", "two")])
    T.decompose(e, "root", [{"task_id": "producer", "spec": {"description": "producer",
                                  "criteria": [criterion("k", "K")]}, "assignee": "user", "covers": ["c1"]},
        {"task_id": "consumer", "spec": {"description": "consumer",
                                  "criteria": [criterion("own", "its own work"),
                                               dict(criterion("dep__producer",
                                                               "uses the real producer output"),
                                                    depends_on="producer")]}, "assignee": "user", "covers": ["c2"]}], accepted_risks=REGISTER)
    T.signal(e, "producer", "ACCEPT", "user")
    T.signal(e, "producer", "DELIVER", "user", result="made it", self_validation="PASS")
    T.signal(e, "producer", "PASS", "user")
    T.signal(e, "consumer", "ACCEPT", "user")
    T.signal(e, "consumer", "DELIVER", "user", result="used it")
    step = [s for s in T.next_steps(e)["steps"] if s["task_id"] == "consumer"]
    assert step and set(step[0]["criteria"]) == {"own", "dep__producer"}
    e.stop()


def test_a_blocked_node_says_what_it_is_blocked_on():
    """"Clear the blocker, then RESOLVE_BLOCK" — which blocker?

    Measured on the human door 2026-08-22: `get_task` carried no reason and no blocker,
    `available_actions` listed the signal, and the only full text lived in a discovered Dep edge
    nobody had been pointed at (the log had it, truncated mid-word). BLOCK records both — the reason
    the executor gave and the nodes it named (§11.2) — so the node's own answer carries them."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "producer", "spec": {"description": "producer",
                                  "criteria": [criterion("p", "P")]}, "assignee": "worker", "covers": ["c1"]},
        {"task_id": "kid", "spec": {"description": "the work", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)
    assert T.signal(e, "kid", "ACCEPT", "worker")["accepted"] is True
    T.signal(e, "kid", "BLOCK", "worker", reason="needs the parser that producer is writing",
             blocker_task_ids=["producer"])
    out = T.get_task(e, "kid")
    assert out["state"] == "BLOCKED"
    assert out["blocked_by"]["waits_on"] == ["producer"]
    assert "parser" in out["blocked_by"]["reason"] and "producer" in out["blocked_by"]["what_now"]
    e.stop()


def test_a_block_is_not_cleared_by_saying_so():
    """RESOLVE_BLOCK returned a node to EXECUTING with nothing able to run, for eleven minutes.

    The node waited on producers that had not passed; the dispatcher then correctly refused to spawn
    against an input that does not exist, and the frontier filed the node under `waiting` while its
    own state said EXECUTING (measured on the human door 2026-08-22). "EXECUTING" has to mean someone
    can execute."""
    e = _engine()
    _root(e, holder=BOSS)
    T.edit_criteria(e, "root", [criterion("c1", "one"),
                                criterion("c2", "two")], "user")      # …the goal's issuer, the person who set it
    _split(e, {"producer": "c1", "consumer": "c2"}, agent=BOSS)
    T.add_dependency(e, "producer", "consumer", glue="consumer uses it", agent=BOSS)
    T.signal(e, "consumer", "ACCEPT", "worker")
    T.signal(e, "consumer", "BLOCK", "worker", reason="needs the producer",
             blocker_task_ids=["producer"])

    refused = T.signal(e, "consumer", "RESOLVE_BLOCK", BOSS, reason="I think it is fine now")
    assert refused["accepted"] is False and "producer" in refused["error"]
    assert e.graph.get_state(TaskId("consumer")).name == "BLOCKED"

    T.signal(e, "producer", "ACCEPT", "worker")
    T.signal(e, "producer", "DELIVER", "worker", result="made it")
    T.record_verdict(e, "producer", "PASS", reviewer=BOSS, observed={"k": {"note": "ran it", "ran": ["check k"]}})
    T.signal(e, "producer", "PASS", BOSS)                    # the issuer signs across the seam
    assert e.graph.get_state(TaskId("producer")).name == "DONE"
    assert T.signal(e, "consumer", "RESOLVE_BLOCK", BOSS)["accepted"] is True
    e.stop()


def test_the_step_asks_for_a_signature_when_the_validation_is_done():
    """The frontier told an issuer to VALIDATE a node whose verdict was already on the record.

    A validator had reported on THIS delivery; the directive still read "check the deliverable
    against criteria …", so the reader either paid for a second validation over the same artifact or
    waited for a report that had already arrived (measured on the human door 2026-08-22). What is
    owed at that point is the signal, not the validation."""
    e = _engine()
    _boss_seam(e)
    T.signal(e, "kid", "ACCEPT", "worker")
    T.signal(e, "kid", "DELIVER", "worker", result="made it")

    step = [s for s in T.next_steps(e)["steps"] if s["task_id"] == "kid"][0]
    assert "VALIDATE" in step["directive"]

    T.record_verdict(e, "kid", "FAIL", reviewer=BOSS, failed_criteria=["k"],
                     observed={"k": "ran it, wrong output"})
    step = [s for s in T.next_steps(e)["steps"] if s["task_id"] == "kid"][0]
    assert "SIGN THE VERDICT" in step["directive"], step["directive"]
    assert "FAIL on k" in step["directive"] and "get_verdict" in step["directive"]
    assert "check the deliverable" not in step["directive"]
    e.stop()


def test_the_delivery_says_what_becomes_of_it():
    """DELIVER answered with a directive about another node, and said nothing about the delivery.

    The executor could not tell whether a verdict was already coming or whether it had to ask for
    one: one tester waited, another ran a second instrument over the artifact an in-flight validator
    was already validating (measured on the human door 2026-08-22)."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "leaf", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "worker")
    out = T.signal(e, "kid", "DELIVER", "worker", result="made it")
    assert "validate_result kid" in out["awaiting_verdict"]

    T.record_verdict(e, "kid", "PASS", reviewer="user", observed={"k": {"note": "ran it", "ran": ["check k"]}})
    T.signal(e, "kid", "FAIL", "user", failed_criteria=["k"])       # back to REWORKING…
    out = T.signal(e, "kid", "DELIVER", "worker", result="fixed it")  # …and delivered again
    # …its issuer a person, who signs his own under any record (step 6): who observes it, and that he signs
    said = out["awaiting_verdict"]
    assert "validate_result kid" in said and "signs it: you cannot sign your own" in said, said
    e.stop()


def test_a_verb_that_lives_on_another_door_says_which_one(capsys):
    """`gfso run delete_project` answered "unknown command" with thirty others to search.

    The project-lifecycle verbs are on the MCP door (they say WHICH graph a session stands in, not
    anything about a graph), and a person who learnt them there was told the verb does not exist —
    measured on the human door 2026-08-22."""
    assert _cli_run(["delete_project", "x"]) == 1
    said = json.loads(capsys.readouterr().out)
    assert "gfso projects --delete" in said["use"] and "unknown command" not in said["error"]

    assert _cli_run(["no_such_verb"]) == 1                       # …and a real unknown is still unknown
    assert "unknown command" in json.loads(capsys.readouterr().out)["error"]


def test_a_root_validate_step_is_not_everybodys():
    """`next_steps` told every caller that a root's VALIDATE step was theirs.

    Ownership of that step was read off the PARENT alone, and a root has none — so the surface said
    `mine: true` to whoever asked while the gate refuses any source but the root's own assignee
    (§10.1: the issuer forms the task and validates the result). Measured on the human door
    2026-08-22."""
    e = _engine()
    _root(e)                                    # …a root whose Del is `agent`
    T.signal(e, "root", "ACCEPT", "user")
    T.signal(e, "root", "DELIVER", "user", result="built it")
    step = [s for s in T.next_steps(e, actor="somebody-else")["steps"]
            if s["task_id"] == "root"][0]
    assert step["mine"] is False, step
    mine = [s for s in T.next_steps(e, actor="user")["steps"] if s["task_id"] == "root"][0]
    assert mine["mine"] is True
    e.stop()


def test_a_seam_pass_needs_a_verdict_whoever_signs_it():
    """The seam gate fired only against a SELF-stamp, so an ISSUER could pass on nothing.

    §10.3 asks for an independent verdict on THIS delivery at a seam — the condition read
    `source == task.assignee` as well, so the identity check passed vacuously whenever the signer
    was not the executor and nothing else was consulted. Measured on the agent door 2026-08-22 (a
    delegated child PASSed while a STALE FAIL stood on it and its validator was still running), then
    reproduced with nothing on the record at all: accepted, DONE. A false PASS reachable in one call
    from the ordinary door, in the product whose claim is that nothing completes by impression."""
    e = _engine()
    _boss_seam(e)                                               # …Del ≠ its parent's ⟹ a SEAM
    T.signal(e, "kid", "ACCEPT", "worker")
    T.signal(e, "kid", "DELIVER", "worker", result="built it")

    blocked = T.signal(e, "kid", "PASS", BOSS)                  # the ISSUER, not the executor
    assert blocked["accepted"] is False and "independent verdict" in blocked["error"]
    assert "record_verdict" in blocked["error"] and "validate_result" in blocked["error"]
    assert e.graph.get_state(TaskId("kid")).name == "VALIDATING"

    # …and a STALE verdict does not open it either (the wave's own case)
    T.record_verdict(e, "kid", "FAIL", reviewer=BOSS, failed_criteria=["k"],
                     observed={"k": "ran it, wrong output"})
    T.signal(e, "kid", "FAIL", BOSS, failed_criteria=["k"])     # → REWORKING, verdict now stale
    T.signal(e, "kid", "DELIVER", "worker", result="fixed it")
    stale = T.signal(e, "kid", "PASS", BOSS)
    assert stale["accepted"] is False and "STALE" in stale["error"]

    # An issuer validating by hand is still free to: the record is what is required, not the instrument — save at a
    # seam the person issues, where the validator is owed (`test_a_seam_he_issues_is_checked_by_the_validator`).
    T.record_verdict(e, "kid", "PASS", reviewer=BOSS, observed={"k": {"note": "re-ran it, printed 42", "ran": ["check k"]}})
    assert T.signal(e, "kid", "PASS", BOSS)["accepted"] is True
    assert e.graph.get_state(TaskId("kid")).name == "DONE"
    e.stop()


def test_a_criterion_that_keeps_failing_is_named_to_both_sides():
    """An executor obeyed "fix exactly what failed" five times against a criterion nobody could meet.

    `unicode_and_surrogate_policy` asked for a round-trip of lone surrogates — unsatisfiable with
    strict UTF-8. The executor re-delivered five times, then reached for CHALLENGE — refused, because
    under v4.0 that was the pre-consent channel — and the run stalled with the artifact scoring 0.972
    on the held-out suite. Nothing on either door said "this has failed three rounds running", though
    the count is a fact in the log.

    CANON v4.1 ANSWERED THE OTHER HALF: §12.4 now admits CHALLENGE from EXECUTING and REWORKING, so
    the executor's reach was right and the machine was wrong. This test therefore pins the route the
    directive now names — and it pinned `BLOCK(` until 2026-09-23, which is how a test comes to hold
    a rule the canon has since replaced: the FSM rows moved with v4.1 and the prose an executor READS
    did not, so the suite was guarding the stale sentence."""
    e = _engine()
    _boss_seam(e, crit=("imp", "I"))
    T.signal(e, "kid", "ACCEPT", "worker")
    for _ in range(3):
        T.signal(e, "kid", "DELIVER", "worker", result="tried again")
        T.record_verdict(e, "kid", "FAIL", reviewer=BOSS, failed_criteria=["imp"],
                         observed={"imp": "ran it; the criterion cannot hold"})
        T.signal(e, "kid", "FAIL", BOSS, failed_criteria=["imp"])
    assert e.stuck_on(TaskId("kid")) == ["imp"]

    step = [s for s in T.next_steps(e)["steps"] if s["task_id"] == "kid"][0]
    assert "failed 3 rounds running" in step["directive"], step["directive"]
    # …the route, named where they are — and it is the DISPUTE's channel, not the blocker's (§12.4).
    assert "CHALLENGE(" in step["directive"], step["directive"]
    # …with both of its closures named, which is exactly what routing this through BLOCK would lose.
    assert "ACCEPT_CHALLENGE" in step["directive"] and "REJECT_CHALLENGE" in step["directive"]

    # …and the same fact reaches the ISSUER, whose repair is the contract
    T.signal(e, "kid", "DELIVER", "worker", result="tried once more")
    step = [s for s in T.next_steps(e)["steps"] if s["task_id"] == "kid"][0]
    assert "the repair is the CONTRACT" in step["directive"] and "edit_criteria" in step["directive"]
    e.stop()


def test_a_refused_signal_says_where_the_intent_goes():
    """The FSM's own refusal was logged with no reason at all, and the executor was left guessing.

    Measured 2026-08-22: the rejected CHALLENGE row in a live run carried `error: None`, so the log —
    the one thing that carries provenance (Inv-7) — recorded that something was refused and not a
    word about what is admissible instead."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "leaf", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "worker")
    T.signal(e, "kid", "DELIVER", "worker", result="v1")
    # …from VALIDATING, which is where the signal is still not admitted: the delivery is already
    # with its issuer, so the objection travels with the FAIL the executor expects. (EXECUTING and
    # REWORKING admit CHALLENGE since v4.1 — the dispute met in the work is carried by the protocol.)
    out = T.signal(e, "kid", "CHALLENGE", "worker", reason="the criterion cannot hold")
    assert out["accepted"] is False
    assert "CHALLENGE from REWORKING" in out["error"] and "§12.4" in out["error"]
    logged = [a for a in e.audit_log(TaskId("kid")) if a.rejected][-1]
    assert logged.error and "CHALLENGE from REWORKING" in logged.error, "the refusal reached the log without its reason"
    e.stop()


def test_a_working_graph_is_not_reported_stuck():
    """`stuck: true` on a healthy graph, four times in one run, prescribing `remove_dependency`.

    A node being validated and an executor working are the graph doing exactly what it should — the
    frontier had no name for that state, so an empty step list read as a dead graph and the
    directive blamed the dependency order, whose remedy on a correct edge is destructive. Measured
    on both doors 2026-08-22; on the human door it cost ten minutes of polling while the verdict was
    already on the record."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "leaf", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "root", "ACCEPT", "user")           # the parent is in hand, its child is the work
    T.signal(e, "kid", "ACCEPT", "worker")
    T.signal(e, "kid", "DELIVER", "worker", result="built it")
    e.claims.begin_validation(TaskId("kid"))                # …an instrument is validating it right now

    out = T.next_steps(e)
    assert out.get("stuck") is not True, out.get("directive")
    assert out["steps"] == [] and any(w["task_id"] == "kid" for w in out.get("in_flight", []))
    assert "remove_dependency" not in str(out.get("directive"))
    assert "is being validated" in str(out["directive"]) and "arrive by themselves" in str(out["directive"])
    e.stop()


def test_one_delivery_leaves_one_self_report():
    """The same self-check was written twice, and which record survived depended on the route.

    A DELIVER carrying `self_validation` is recorded by the engine as ONE self-report — one word
    about the delivery as a whole, which is what the executor actually said. The dispatcher's
    internal-node path then re-recorded it as a row per criterion, a stronger claim than the
    evidence, over the truthful one (register 2026-08-22, finding 3)."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "leaf",
                             "criteria": [criterion("a", "A"),
                                          criterion("b", "B")]}, "assignee": "user", "covers": ["c1"]}], accepted_risks=REGISTER)          # same Del as its parent ⟹ INTERNAL
    T.signal(e, "kid", "ACCEPT", "user")
    T.signal(e, "kid", "DELIVER", "user", result="built it", self_validation="PASS")

    rec = T.get_verdict(e, "kid")
    assert rec["verdict"] == "PASS"
    assert len(rec["per_criterion"]) == 1, "one word said once, not fanned out over the criteria"
    assert "SELF-REPORTED" in rec["per_criterion"][0]["evidence"]
    e.stop()


def test_replacing_a_contract_says_what_it_replaced():
    """Five authored criteria vanished in one call whose reply said nothing about them.

    `edit_criteria` REPLACES the set — that is its contract — but the answer showed only the new
    one, and with no history verb the caller had to invent the old criteria back from the node's
    description (measured on the human door 2026-08-22)."""
    e = _engine()
    _root(e)
    T.edit_criteria(e, "root", [criterion("a", "A"),
                                criterion("b", "B")], agent="user")
    out = T.edit_criteria(e, "root", [criterion("a", "A")], agent="user")
    assert out["removed"] == ["b: B"] and "REPLACES the set" in out["removed_note"]

    same = T.edit_criteria(e, "root", [criterion("a", "A (sharpened)")], agent="user")
    assert "removed" not in same, "editing a description is not a removal"
    e.stop()


def test_the_node_says_whether_its_children_may_start(monkeypatch):
    """`plan_verified: true` was read as "the plan is admitted" while the checker said otherwise.

    The two facts are different — the structural levels being current, and the Level-2 findings
    being discharged — and only `review_decomposition`'s own payload carried the disclaimer. A
    reader had `plan_verified: true` from `get_task` and `execution_admitted: false` from the review
    in the same minute (measured on the human door 2026-08-22).

    WITH THE GATE ON, because that is when the question has an answer. The suite runs the canon's
    EXPLORE branch by default (conftest: `GFSO_L2_GATE=0`), where children may start whatever the
    review said — a true answer to a different question, and `review_decomposition` has always given
    it. This test is about a node reporting the GATE's verdict, so it names the deployment it means.
    """
    monkeypatch.setenv("GFSO_L2_GATE", "1")
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "leaf", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)
    e._graph._storage.store_critique(TaskId("root"), json.dumps({
        "node_id": "root", "gate_passed": True, "semantic_covered": False,
        "criteria_verdicts": [{"criterion": "c1", "verdict": "insufficient",
                               "why": "the child does not carry it"}],
        "conflicts": [], "undecided_obligations": [], "iteration": 0, "reopens": 0, "revisions": 0,
    }))
    root = e.graph.get_task(TaskId("root")); root.verified = True; e._graph.save_task(root)
    out = T.get_task(e, "root")
    assert out["execution_admitted"] is False and out["l2_open"] == ["c1"]
    e.stop()


def test_the_graph_says_who_it_waits_for_on_a_validating_node():
    """Ten minutes of polling on a node whose verdict was already on the record.

    "Being validated" and "validated, waiting for your signature" are one state name and opposite
    situations — one costs nothing to wait out, the other waits for YOU — and only `next_steps` told
    them apart (measured on the human door 2026-08-22)."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "leaf", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "worker")
    T.signal(e, "kid", "DELIVER", "worker", result="built it")

    node = {n["id"]: n for n in T.get_graph(e, "root", whole=True)["nodes"]}["kid"]
    assert node["awaiting"] == "verdict"                     # …nobody is validating it yet

    _key = e.claims.begin_validation(TaskId("kid"))          # …the key is what releases it
    assert {n["id"]: n for n in T.get_graph(e, "root", whole=True)["nodes"]}["kid"]["awaiting"] == "validator"
    e.claims.end_validation(_key)
    # …a hand PASS is no check of the validator his seam defaults to (`his_check`): the gate and the graph wait on
    T.record_verdict(e, "kid", "PASS", reviewer="user", observed={"k": {"note": "ran it", "ran": ["check k"]}})
    assert {n["id"]: n for n in T.get_graph(e, "root", whole=True)["nodes"]}["kid"]["awaiting"] == "verdict"
    instrument_passes(e, TaskId("kid"))
    assert {n["id"]: n for n in T.get_graph(e, "root", whole=True)["nodes"]}["kid"]["awaiting"] == "issuer"
    e.stop()


def test_a_pass_on_an_undelivered_node_is_refused_for_the_real_reason():
    """The seam rule answered before the FSM had said the signal moves nothing here.

    A PASS on a node that had delivered NOTHING came back "no independent verdict is recorded …
    `record_verdict(…)` and then signal PASS" — advice that records a verdict about work which does
    not exist, or fails again for the reason nobody named. Measured on the human door 2026-08-22, on
    a rule I had added the same day; outside VALIDATING the FSM's own answer is the true one."""
    e = _engine()
    _boss_seam(e)

    early = T.signal(e, "kid", "PASS", BOSS)                 # nothing delivered yet
    assert early["accepted"] is False
    assert "not admitted by state OFFERED" in early["error"] and early["refused_by"] == "state"
    assert "record_verdict" not in early["error"]             # …no invitation to a false close

    T.signal(e, "kid", "ACCEPT", "worker")
    T.signal(e, "kid", "DELIVER", "worker", result="built it")
    late = T.signal(e, "kid", "PASS", BOSS)                  # …and there the seam rule speaks
    assert late["accepted"] is False and late["refused_by"] == "rule"
    assert "independent verdict" in late["error"]
    e.stop()


def test_a_block_that_closes_a_cycle_says_the_plans_order_is_refuted():
    """A BLOCK recorded a dependency that closed a cycle, froze six children, and said nothing.

    The edge is recorded on purpose — the cycle IS the finding (§15.5: the world's verdict on the
    declared seams) — but the consequence was silent: the parent's plan fails the Syntactic level,
    no child is admitted to execution, and the only surface that said so was the frontier. The same
    shape had been REFUSED by hand minutes earlier through `add_dependency` (measured on the human
    door 2026-08-22)."""
    e = _engine()
    _root(e)
    T.edit_criteria(e, "root", [criterion("c1", "one"),
                                criterion("c2", "two")])
    _split(e, {"a": "c1", "b": "c2"})
    T.add_dependency(e, "a", "b", glue="b consumes a")        # …declared: b waits for a
    T.signal(e, "b", "ACCEPT", "worker")
    T.signal(e, "a", "ACCEPT", "worker")
    out = T.signal(e, "a", "BLOCK", "worker", reason="I need b first", blocker_task_ids=["b"])

    assert out["accepted"] is True                            # the edge is recorded, not refused
    assert "cannot finish before it" in out["plan_order_refuted"]
    assert "remove_dependency" in out["plan_order_refuted"]
    # …and it is a provisional record, not an edge of E_Dep: the plan is not frozen over it (§15.5)
    assert not [h for h in T.list_holes(e)["holes"] if h["check"].startswith("CHECK-2")]
    e.stop()


def test_removing_a_dependency_claims_no_hold_it_does_not_make():
    """The answer said the plan's verdict was staled and its children stopped: the edge's act lands over the split's
    review, or waits for it, and nothing is held after it (§11.5, §12.10)."""
    e = _engine()
    _root(e)
    T.edit_criteria(e, "root", [criterion("c1", "one"),
                                criterion("c2", "two")])
    _split(e, {"a": "c1", "b": "c2"})
    T.add_dependency(e, "a", "b", glue="b consumes a")
    out = T.remove_dependency(e, "a", "b")
    assert out["removed"] == "a -> b" and "plan_verdict_staled" not in out
    e.stop()


def test_the_state_answers_before_the_identity_does():
    """A signal the state does not admit came back "X is not issuer for Y".

    The caller fixed their identity, sent it again, and only then learnt the state had been wrong all
    along — one wasted call to find the real reason (measured on the human door 2026-08-22). Where a
    signal moves nothing whoever sends it, that is the honest answer, and it carries the route."""
    e = _engine()
    _root(e)
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "leaf", "criteria": [criterion("k", "K")]}, "assignee": "worker", "covers": ["c1"]}], accepted_risks=REGISTER)

    wrong_both = T.signal(e, "kid", "RESOLVE_BLOCK", "worker")   # not the issuer AND not admitted
    assert "not admitted by state OFFERED" in wrong_both["error"]
    assert "is not issuer" not in wrong_both["error"]
    e.stop()


@pytest.fixture(autouse=True)
def _splits_before_the_draft_gate(monkeypatch):
    """This file reads the hold over a split admitted before its draft's review gated the admission."""
    splits_before_the_draft_gate(monkeypatch)
