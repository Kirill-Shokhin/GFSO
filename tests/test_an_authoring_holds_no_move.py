"""An authoring writing a subtree off its call holds no move there: a party's DELIVER, BLOCK, CHALLENGE, an issuer's PASS
or FAIL land while it writes — refused, the sender could lift the refusal only by waiting on someone else's act, and a
deadline lapsing meanwhile escalated a wait he never chose (§12.16 (ii)). The authoring's landing reads the split as it
stands then (§11.5) and keeps what such a move did: its plan, written before the move, does not write over it — a scope
session started on round 1's nodes while round 2 rebuilt them (GB_coreutils_tn5lhw152, 2026-10-19) — and a split or
packet re-issued meanwhile takes nothing of it; what it did not land is said to its author. The landing reads the log
(§11.1, Thm 11), so a move no door made — an executor's run, a validator's verdict — is kept as a door's is.

CONTROL: make `Authorings.landing` read nothing off the log and the landing drops the delivered part over its delivery."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

import gfso.issuer as I
from gfso import tools_llm as TL
from gfso.core.types import Signal, SignalData, TaskId
from gfso.issuer import signal_ok
import gfso.decompose as D
from gfso.decompose import build as B
from gfso.decompose.build import build_graph_live
from gfso.decompose.extract import extract_spec
from tests.support import REGISTER, criterion, instrument_passes, issuer_sweep
from tests.test_every_verb_answers import _engine
from tests.test_no_verb_holds_its_call import _Model, _asked, _settled

PARTS = ("root.a", "root.b", "root.c")


@pytest.fixture
def written(monkeypatch, request):
    """A root split into PARTS — `root.a` split into `root.a.x` too, where the param says `nested`, the param's `taken`
    parts consented to and its `delivered` ones delivered, the root's contract re-authored too where it says `contract` —
    and an authoring of `root` (or the param's `node`) asked at a
    door: the plan it lands is read off the graph when it begins — every
    part's description rewritten, the part ending in `a` dropped — and lands once `gate` is set, or the gate
    `gate.per` names for the node it writes: (engine, handle, gate)."""
    at = getattr(request, "param", {})
    monkeypatch.setattr(TL, "ANSWER_WITHIN_SECONDS", 0.3)
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: _Model())
    gate = threading.Event()
    gate.per = {}

    def lands(engine, request, root_id, assignee=None, **k):
        spec = extract_spec(engine, root_id)
        assert gate.per.get(root_id, gate).wait(30)
        spec["subtasks"] = [{**s, "description": f"{s['description']}, rewritten"} for s in spec["subtasks"]
                            if not str(s["id"]).endswith("a")]
        spec["mappings"] = [m for m in spec["mappings"] if not str(m["child_id"]).endswith("a")]
        if at.get("contract"):      # …and the authored node's own contract re-authored: one criterion more
            spec["root_criteria"] += [criterion("c2", "more")]
            spec["mappings"] += [{"criterion": "c2", "child_id": m["child_id"]} for m in spec["mappings"][:1]]
        _, rid, dropped = build_graph_live(spec, request, engine, root_id=root_id, assignee=assignee)
        return SimpleNamespace(root_id=rid, holes=dropped, stats=[], d_md="", undecided_obligations=(), note=None)
    monkeypatch.setattr(TL, "decompose_into", lands)
    e = _engine()
    TL.TOOLS["create_task"](e, "root", {"name": "root", "description": "the goal",
                                        "criteria": [criterion("c1", "it")]}, "user")
    out = TL.TOOLS["decompose"](e, "root", [{"task_id": p, "assignee": "user", "covers": ["c1"],
                                             "spec": {"description": f"the part {p}", "criteria": [criterion("k", "K")]}}
                                            for p in PARTS], accepted_risks=REGISTER)
    assert isinstance(out, list), out
    if at.get("nested"):
        assert isinstance(TL.TOOLS["decompose"](e, "root.a", [{
            "task_id": "root.a.x", "assignee": "user", "covers": ["k"],
            "spec": {"description": "below it", "criteria": [criterion("kx", "KX")]}}], accepted_risks=REGISTER), list)
    for p in at.get("taken", ()):
        _moves(e, p, "ACCEPT", *(("DELIVER",) if p in at.get("delivered", ()) else ()))
    try:
        h = _asked(e, request="the goal", root_id=at.get("node", "root"))["writing"]
        yield e, h, gate
    finally:
        for g in (gate, *gate.per.values()):
            g.set()
        _settled(lambda: not e.authorings.held())
        e.stop()


def _landed(e, h, gate) -> dict:
    gate.set()
    _settled(lambda: not e.authorings.held())
    return TL.TOOLS["auto_decompose"](e, writing=h)


def _task(e, tid):
    return e.graph.get_task(TaskId(tid))


def _moves(e, tid, *signals):
    for s in signals:
        if s == "PASS":
            instrument_passes(e, TaskId(tid))      # …the check the issuer's PASS reads (§10.3)
        out = TL.TOOLS["signal"](e, tid, s, "user", **({"result": "done", "self_validation": "PASS"} if s == "DELIVER"
                                                         else {"confirm": True} if s == "PASS" else {}))
        assert out.get("accepted"), (tid, s, out)


def test_a_delivery_and_a_pass_land_while_it_writes_and_its_landing_keeps_them(written):
    """`root.a` delivered and `root.b` passed while the authoring writes: both land; the landing then neither drops the
    delivered part nor revises the passed one, says so of each to its author, and lands its plan on `root.c`, which
    nothing moved."""
    e, h, gate = written
    _moves(e, "root.a", "ACCEPT", "DELIVER")
    _moves(e, "root.b", "ACCEPT", "DELIVER", "PASS")
    delivered = _task(e, "root.a")
    assert (delivered.state.name, _task(e, "root.b").state.name) == ("VALIDATING", "DONE")
    out = _landed(e, h, gate)
    a = _task(e, "root.a")
    assert a.state.name == "VALIDATING" and a.spec == delivered.spec and a.parent_id == TaskId("root"), a
    assert _task(e, "root.b").state.name == "DONE" and _task(e, "root.b").spec.description == "the part root.b"
    assert _task(e, "root.c").spec.description == "the part root.c, rewritten", out["holes"]
    said = " | ".join(out["holes"])
    assert "child root.a: `DELIVER` by user" in said and "did NOT drop it" in said, out
    assert "child root.b" in said, out


def test_a_part_re_issued_while_it_writes_is_not_written_over(written):
    """The issuer revises `root.c` while the authoring writes: the landing keeps his contract, not the one it wrote before
    his revision, and names his move to its author."""
    e, h, gate = written
    out = TL.TOOLS["edit_criteria"](e, "root.c", [criterion("k", "K"), criterion("k2", "his own")], "user")
    assert not out.get("error") and "being_rewritten" not in out, out
    mine = _task(e, "root.c").spec
    said = " | ".join(_landed(e, h, gate)["holes"])
    assert _task(e, "root.c").spec == mine
    assert "child root.c: `ASSIGN` by user" in said and "did NOT change it" in said, said
    assert _task(e, "root.b").spec.description == "the part root.b, rewritten"


def test_a_split_re_admitted_while_it_writes_takes_nothing_of_its_landing(written):
    """The split's holder re-admits it by hand while the authoring writes: the authoring's landing, written over the split
    as it stood before, lands nothing, and says whose act it did not land over."""
    e, h, gate = written
    out = TL.TOOLS["map_criterion"](e, "root", "root.a", "c1")
    assert not out.get("error") and "being_rewritten" not in out, out
    said = " | ".join(_landed(e, h, gate)["holes"])
    assert "root: a re-admission of its split" in said and "did not land over it" in said, said
    assert all(_task(e, p).spec.description == f"the part {p}" for p in PARTS)
    assert _task(e, "root.a").state.name == "OFFERED"


@pytest.mark.parametrize("written", [{"nested": True}], indirect=True)
def test_a_move_below_a_part_it_drops_keeps_the_part(written):
    """`root.a.x`, below the part the plan drops, is delivered while the authoring writes: the landing keeps `root.a`,
    and so the delivery, and says which move below it it kept — dropping a part «with its subtree» cancelled it."""
    e, h, gate = written
    _moves(e, "root.a.x", "ACCEPT", "DELIVER")
    said = " | ".join(_landed(e, h, gate)["holes"])
    assert _task(e, "root.a.x").state.name == "VALIDATING" and _task(e, "root.a").state.name == "OFFERED"
    assert "child root.a: `DELIVER` by user on root.a.x" in said and "did NOT drop it" in said, said


@pytest.mark.parametrize("written", [{"node": "root.b"}], indirect=True)
def test_a_re_admission_above_the_authored_node_takes_its_landing(written):
    """The root's split is re-admitted while an authoring writes `root.b`, re-issuing `root.b` with criteria of its
    issuer's: the landing does not write the contract it read before over his, and says whose act it did not land over."""
    e, h, gate = written
    out = TL.TOOLS["decompose"](e, "root", [{"task_id": p, "assignee": "user", "covers": ["c1"], "spec": {
        "description": f"his {p}", "criteria": [criterion("k", "K"), criterion("k2", "his")]}} for p in PARTS],
        accepted_risks=REGISTER)
    assert isinstance(out, list), out
    his = _task(e, "root.b").spec
    said = " | ".join(_landed(e, h, gate)["holes"])
    assert _task(e, "root.b").spec == his
    assert "root.b: `ASSIGN` by user" in said and "did not land over it" in said, said


@pytest.mark.parametrize("written", [{"taken": ("root.a", "root.b")}], indirect=True)
def test_a_delivery_no_door_made_is_kept(written):
    """An executor's run started before the authoring delivers in-process (`signal_ok`, no door) while it writes: the
    landing reads it off the log as a door's, neither dropping `root.a` nor rewriting `root.b` over its delivery."""
    e, h, gate = written
    for p in ("root.a", "root.b"):
        assert signal_ok(e, TaskId(p), Signal.DELIVER, "user", result="done")
    said = " | ".join(_landed(e, h, gate)["holes"])
    for p in ("root.a", "root.b"):
        assert _task(e, p).state.name == "VALIDATING" and _task(e, p).spec.description == f"the part {p}", p
        assert f"child {p}: `DELIVER` by user" in said, said


@pytest.mark.parametrize("written", [{"taken": ("root.a", "root.b"), "delivered": ("root.a", "root.b")}],
                         indirect=True)
def test_a_validators_verdict_while_it_writes_is_kept(written):
    """The validation of `root.a` and `root.b`, under way when the authoring began, signs in-process while it writes —
    PASS on one, FAIL on the other: the landing keeps both verdicts, dropping neither part nor re-offering the failed
    one's rework."""
    e, h, gate = written
    instrument_passes(e, TaskId("root.a"))
    assert signal_ok(e, TaskId("root.a"), Signal.PASS, "user")
    assert signal_ok(e, TaskId("root.b"), Signal.FAIL, "user", failed_criteria=("k",), reason="K does not hold")
    failed = _task(e, "root.b").state.name
    said = " | ".join(_landed(e, h, gate)["holes"])
    assert _task(e, "root.a").state.name == "DONE" and _task(e, "root.b").state.name == failed != "OFFERED", failed
    assert _task(e, "root.b").spec.description == "the part root.b" and "child root.b: `FAIL` by user" in said, said


@pytest.mark.parametrize("written", [{"contract": True}], indirect=True)
def test_a_move_on_the_authored_node_itself_keeps_its_contract(written):
    """The authored node's own executor consents to it while the authoring writes a new contract for it: the landing does
    not revise the contract — a re-ASSIGN would re-offer the node past his ACCEPT (Inv-1) —, says so, and lands the
    split."""
    e, h, gate = written
    _moves(e, "root", "ACCEPT")
    blocked, was = _task(e, "root").state.name, _task(e, "root").spec
    said = " | ".join(_landed(e, h, gate)["holes"])
    assert _task(e, "root").state.name == blocked and _task(e, "root").spec == was, said
    assert "root: `ACCEPT` by user" in said and "did NOT revise it" in said, said
    assert _task(e, "root.c").spec.description == "the part root.c, rewritten", said


def test_the_clocks_timeout_while_it_writes_is_kept(written):
    """`root.c`'s bound lapses while the authoring writes and the clock's TIMEOUT lands (the monitor's route: the queue,
    no sender): the landing keeps the node where the clock left it rather than re-offering it under its plan."""
    e, h, gate = written
    t = _task(e, "root.c")
    e._queue.put(SignalData(signal=Signal.TIMEOUT, task_id=t.id, visit=(t.state, t.state_entered_at or t.created_at)))
    e.wait_idle()
    timed = _task(e, "root.c").state.name
    said = " | ".join(_landed(e, h, gate)["holes"])
    assert timed != "OFFERED" and _task(e, "root.c").state.name == timed, timed
    assert _task(e, "root.c").spec.description == "the part root.c" and "child root.c: `TIMEOUT` by" in said, said


@pytest.mark.parametrize("written", [{"taken": ("root.b",)}], indirect=True)
def test_the_machine_issuers_answer_while_it_writes_is_kept(written):
    """`root.b`'s executor BLOCKs at a door, and the machine issuer's answer (`_resolve_block`, in-process) lands while the
    authoring writes: the landing keeps the node as the answer left it, the plan's rewrite of it named, not landed."""
    e, h, gate = written
    assert TL.TOOLS["signal"](e, "root.b", "BLOCK", "user", reason="a tool is missing").get("accepted")
    ok, why = I._resolve_block(e, _task(e, "root.b"), "user", {"prerequisites": []}, "installed it", None)
    assert ok, why
    said = " | ".join(_landed(e, h, gate)["holes"])
    assert _task(e, "root.b").state.name == "EXECUTING" and _task(e, "root.b").spec.description == "the part root.b"
    assert "child root.b: `RESOLVE_BLOCK` by user" in said, said


def test_a_move_sent_during_a_landing_lands_right_after_it_and_its_sender_is_told(written):
    """A landing is one step of the log (§12.14), not a refusal: a move sent while it runs waits in the log's order and
    lands right after it, its sender told its own entry though the act outlasted his timeout.
    CONTROL: count the sender's timeout through the act and he is told nothing of a move that then lands."""
    e, h, gate = written
    told = {}
    send = lambda: told.update(entry=e.send_signal_sync(
        SignalData(signal=Signal.ACCEPT, task_id=TaskId("root.c"), source="user"), timeout=0.2))
    with e.one_act():
        sender = threading.Thread(target=send)
        sender.start()
        sender.join(0.8)
        assert sender.is_alive() and _task(e, "root.c").state.name == "OFFERED"
    sender.join(60)
    assert told["entry"] is not None and not told["entry"].rejected and _task(e, "root.c").state.name == "EXECUTING"


@pytest.mark.parametrize("written", [{"nested": True, "first": "root.a"}, {"nested": True, "first": "root"}],
                         indirect=True)
def test_an_authoring_above_and_one_below_both_run_and_each_landing_keeps_the_others(written, request):
    """A person's authoring of `root` runs, and the system's refine of `root.a` below it is not refused — two splits,
    whose one overlap, `root.a`'s packet, each landing reads off the log. Whichever lands second keeps what the first
    did: `root`'s, after `root.a`'s re-admission, keeps `root.a` from its drop; `root.a`'s, after `root`'s drop
    cancelled it, lands nothing — and says so to its author.
    CONTROL: refuse an authoring above or below one in flight (2e52aa70's `take`) and the refine is refused."""
    e, h, gate = written
    first = request.node.callspec.params["written"]["first"]
    gate.per["root.a"], below = threading.Event(), {}
    refine = threading.Thread(target=lambda: below.update(TL.SYSTEM_TOOLS["auto_decompose"](e, root_id="root.a")))
    refine.start()
    _settled(lambda: "root.a" in e.authorings.held() or not refine.is_alive())
    assert refine.is_alive() and e.authorings.held().keys() == {"root", "root.a"}, below
    (gate.per["root.a"] if first == "root.a" else gate).set()
    _settled(lambda: first not in e.authorings.held())
    (gate if first == "root.a" else gate.per["root.a"]).set()
    refine.join(30)
    above = _landed(e, h, gate)
    a, x = _task(e, "root.a"), _task(e, "root.a.x")
    if first == "root.a":
        assert x.spec.description == "below it, rewritten" and a.state.name != "ABANDONED", (a, x)
        assert "child root.a: a re-admission of its split" in " | ".join(above["holes"]), above
    else:
        assert a.state.name in ("CANCELLING", "ABANDONED") and x.spec.description == "below it", (a, x)
        assert "root.a: `CANCEL` by user" in " | ".join(below["holes"]) and "did not land" in str(below), below


def test_a_second_authoring_of_the_same_node_is_refused_naming_the_hand_route(written):
    """One node's split has one writer: a second authoring of `root` is refused, naming what its sender can do now — a
    split by hand lands at once and the running authoring's landing keeps it."""
    e, h, gate = written
    again = _asked(e, request="again", root_id="root")
    assert again.get("refused") and again["being_rewritten"] == h and "decompose('root'" in again["error"], again


def test_a_slow_place_start_holds_no_signal_behind_the_landing(written, monkeypatch):
    """The landing's consent to the root makes its place (git, a container) OUTSIDE the act: while that runs, another
    node's move lands at once rather than waiting behind the act.
    CONTROL: make the place inside the act (2e52aa70) and the move waits out the place start."""
    e, h, gate = written
    placing, done = threading.Event(), threading.Event()
    # …the place start held far past a loaded machine's move: a move landed before it ends did not wait behind it
    monkeypatch.setattr(B, "consent_start", lambda *a, **k: placing.set() or done.wait(60) and {} or {})
    gate.set()
    assert placing.wait(60)
    try:
        t0 = time.monotonic()
        _moves(e, "root.c", "ACCEPT")
        assert time.monotonic() - t0 < 60, "the move waited behind the place start"
    finally:
        done.set()
    _settled(lambda: not e.authorings.held())
    assert _task(e, "root").state.name == "EXECUTING"


def test_a_root_re_issued_while_its_place_is_made_is_not_consented_to(written, monkeypatch):
    """The issuer re-issues the root while the landing's consent waits on its place: the builder does not ACCEPT the
    version no landing of it read (Inv-1) — the root stays OFFERED under his contract —, and the authoring says why.
    CONTROL: send the ACCEPT whatever moved meanwhile (40972745's `_consented`) and the root goes EXECUTING on it."""
    e, h, gate = written
    placing, go = threading.Event(), threading.Event()
    monkeypatch.setattr(B, "consent_start", lambda *a, **k: placing.set() and False or go.wait(60) and {} or {})
    gate.set()
    assert placing.wait(60)
    out = TL.TOOLS["edit_criteria"](e, "root", [criterion("c1", "it"), criterion("c9", "his")], "user")
    assert not out.get("error"), out
    his = _task(e, "root").spec
    go.set()
    said = " | ".join(_landed(e, h, gate)["holes"])
    assert _task(e, "root").state.name == "OFFERED" and _task(e, "root").spec == his, said
    assert "root: `ASSIGN` by user" in said and "did NOT consent" in said, said


def test_the_issuer_answers_under_an_authoring_and_waits_only_on_the_node_being_split(written, monkeypatch):
    """The machine issuer's question on a part under an authoring is asked — its answer lands, and the landing keeps it,
    while the executor's clock runs —; only the node whose split is being written waits (gb-coreutils-tnq7tv040).
    CONTROL: skip every node under an authoring (40972745's sweep) and the part's question waits for the refine."""
    e, h, gate = written
    asked = []
    monkeypatch.setattr(I, "open_questions", lambda en: [(TaskId("root"), "plan"), (TaskId("root.b"), "dispute")])
    monkeypatch.setattr(I, "system_mover", lambda *a, **k: "exec-1")
    monkeypatch.setattr(I, "settle", lambda en, ag, t, *a, **k: asked.append(str(t)) or {"status": "noop"})
    issuer_sweep(e, e._agents, lambda k: True, lambda *a, **k: None, threading.Semaphore(2), None, {})
    _settled(lambda: asked)
    assert asked == ["root.b"], asked


@pytest.mark.parametrize("written", [{"node": "root.c"}], indirect=True)
def test_no_round_is_paid_for_once_the_authored_node_is_re_issued(written, monkeypatch):
    """The issuer re-issues `root` while an authoring of it writes: its landing lands nothing, and no repair round after
    it calls the model — none of them could land.
    CONTROL: drop the `superseded` stop and the repair round is paid for."""
    e, h, gate = written
    paid = []
    monkeypatch.setattr(D, "_repaired_before_build", lambda spec, *a, **k: spec)
    monkeypatch.setattr(D, "_no_plan", lambda *a, **k: None)
    monkeypatch.setattr(D, "_problems", lambda *a, **k: ["a hole"])
    monkeypatch.setattr(D, "admission_refusals", lambda *a, **k: [])
    monkeypatch.setattr(D, "audit_fix", lambda *a, **k: paid.append(1))
    spec = extract_spec(e, "root")
    assert e.authorings.take("root") is None
    out = TL.TOOLS["edit_criteria"](e, "root", [criterion("c1", "it, as its issuer says now")], "user")
    assert not out.get("error"), out
    with e.authorings.writing("root"):
        _, _, problems = D._build_verified(spec, "the goal", e, "root", "user", _Model(),
                                           agree=SimpleNamespace(judge=lambda s: None, residue=lambda: []))
    assert paid == [] and e.authorings.held().keys() == {"root.c"}, problems


def test_the_frontier_still_names_the_authoring_in_flight(written):
    """What stays said: the authoring is in flight on the frontier, with its handle."""
    e, h, gate = written
    assert any(w.get("writing") == h for w in TL.next_steps(e).get("in_flight") or ())
