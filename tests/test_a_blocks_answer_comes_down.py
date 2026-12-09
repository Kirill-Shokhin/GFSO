"""The words that answer a BLOCK reach each party that stood blocked when they were said, and nobody else.

They are read off the log (Inv-7): a RESOLVE_BLOCK's action, the reason of a re-ASSIGN that ended the block (§11.3). They
were logged, or dropped, and no prompt showed them, so the work resumed without what it had asked for.

CONTROLS, each red here: the packet, the scope's, the issuer's two prompts or `get_task` without `answered_blocks` /
`block_answers`; an answer above heard by whoever is below; by the node alone; the lapse into ESCALATED ending a block; a
later block not marked, whether the reader's, the answered node's or one's between; a later one above or beside marked; a
re-ASSIGN's words said as an answer; a CANCEL, or a refused answer, read as one; the bare `confirm` dropped always, or
never; `_answered_in_words` without the person's, or the issuer's, words, over the sender's own reason, or on any re-ASSIGN; `decompose` without
`user_said`; a PASS asking it; a machine's `CLIMBING_STATES` bound to a day; `_criteria_kept` unsaid."""
import contextlib

import pytest

import gfso.config as C
import gfso.issuer as I
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.graph.model import project_now
from gfso.core.types import AgentId, Mode, Signal, SignalData, State, TaskId
from gfso.delegate import Dispatcher
from gfso.issuer import issuer_context
from gfso.packets import executor_packet, scope_packet
from gfso.roster import AgentRegistry
from gfso.engine.validation import users_criteria
from tests.support import DENIAL_ENTRY, REGISTER, UNMODELLED_FAULT, criterion, make_engine, reviewer_passes
from tests.test_a_cycle_closed_by_checks_keeps_the_work import _BLOCKED, _cycle, _move
from tests.test_the_issuer_confirms_what_a_block_named import _Answers
from tests import test_nothing_is_paid_while_a_node_stands_blocked as CHAIN
from tests.test_the_clock_holds_only_where_every_wait_is_a_machines import _Gate, _shift, tick
from tests.test_the_mode_decides_who_holds_what import _auto_goal, _engine, _goal

W = "worker"
ASKED = "which database does the service write to?"
ANSWER = "Postgres 15, the schema `orders`; the key is in the vault.\nNever the replica."


@pytest.fixture(autouse=True)
def _no_l2(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


@contextlib.contextmanager
def _door():
    """A call served by a door, its credential the one that signs as W."""
    token = C.CALLER.set(C.Principal(W, (W,), "tok", "token"))
    try:
        yield
    finally:
        C.CALLER.reset(token)


def _by_hand(e, verb, *a, **kw):
    with _door():
        out = TL.TOOLS[verb](e, *a, **kw)
    e.wait_idle()
    assert "error" not in out and (verb != "signal" or out["accepted"]), out
    return out


def _part(tid, cov, crit):
    return {"task_id": tid, "covers": [cov], "assignee": W,
            "spec": {"description": tid, "criteria": [criterion(crit, crit.upper())]}}


def _grown(e):
    """root → mid → {leaf, side}, every node in work: the goal set by the person for W, his to accept — never W's, its
    executor (§10.3) —, W issuing every part below it."""
    TL.TOOLS["create_task"](e, "root", {"description": "a goal", "criteria": [criterion("c", "C")],
                                        "accepted_risks": REGISTER}, assignee=W)
    for tid, kids in (("root", [_part("mid", "c", "m")]), ("mid", [_part("leaf", "m", "l"), _part("side", "m", "s")]),
                      ("leaf", []), ("side", [])):
        _by_hand(e, "signal", tid, "ACCEPT", W)
        if kids:
            _by_hand(e, "decompose", tid, kids, accepted_risks=REGISTER, agent=W)
    assert {str(t.id): t.state for t in e.all_tasks()} == dict.fromkeys(("root", "mid", "leaf", "side"), State.EXECUTING)


@pytest.fixture
def e():
    eng = make_engine()
    eng.start()
    _grown(eng)
    yield eng
    eng.stop()


def _task(e, tid):
    return e.graph.get_task(TaskId(tid))


def _block(e, tid, asked=ASKED):
    _by_hand(e, "signal", tid, "BLOCK", W, reason=asked)


def _lift(e, tid, said=None, **kw):
    """The block lifted by its node's issuer: W below the goal, the person on the goal he accepts."""
    if (who := str(e.graph.issuer_of(TaskId(tid)))) == W:
        return _by_hand(e, "signal", tid, "RESOLVE_BLOCK", W, **({"action": said} if said else {}), **kw)
    out = TL.TOOLS["signal"](e, tid, "RESOLVE_BLOCK", who, **({"action": said} if said else {}), **kw)
    e.wait_idle()
    assert out["accepted"], out
    return out


def _lapse(e, tid):
    t = _task(e, tid)
    e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=t.id, visit=(t.state, t.state_entered_at)))
    e.wait_idle()
    assert e.graph.get_state(t.id) == State.ESCALATED


def _entries(e, tid, sig):
    return [a for a in e.audit_log(TaskId(tid)) if a.signal == sig and not a.rejected]


def _heard(e, tid):
    return [(a["task_id"], a["answer"]) for a in TL.TOOLS["get_task"](e, tid).get("blocks_answered", [])]


def _read_by(e, tid):
    """Everything that reads the node: its packet, its scope's, its issuer's prompts, the hand read."""
    t = _task(e, tid)
    return {"packet": executor_packet(e, t, None), "scope": scope_packet(e, t, [t], None),
            **{q: issuer_context(e, t.id, q) for q in ("external", "escalation", "dispute", "repair", "parked", "plan")},
            "get_task": str(TL.TOOLS["get_task"](e, tid).get("blocks_answered", ""))}


def _told(e, tid, words=ANSWER):
    words = words.splitlines()[0]
    got = {k: words in v for k, v in _read_by(e, tid).items()}
    assert len(set(got.values())) == 1, got
    return got["packet"]


@pytest.mark.parametrize("tid", ["root", "mid", "leaf"])
def test_whoever_asked_reads_his_answer_wherever_he_looks(e, tid):
    _block(e, tid)
    assert not _told(e, tid)
    _lift(e, tid, ANSWER)
    assert _told(e, tid) and _heard(e, tid) == [(tid, ANSWER)]
    packet = executor_packet(e, _task(e, tid), None)
    assert packet.count(ANSWER) == 1 and packet.count(ASKED) == 1 and "blocked again" not in packet


@pytest.mark.parametrize("state", ["BLOCKED", "ESCALATED", "OFFERED", "EXECUTING", "CHALLENGED", "VALIDATING"])
def test_one_below_who_stood_blocked_reads_it_in_every_state(e, state):
    _block(e, "leaf", "no table")
    if state == "ESCALATED":
        _lapse(e, "leaf")
    _block(e, "root")
    _lift(e, "root", ANSWER)
    if state == "OFFERED":
        _by_hand(e, "revise", "leaf", max_iterations=30)
    elif state not in ("BLOCKED", "ESCALATED"):
        _lift(e, "leaf", "as the goal's issuer says")
        for sig, kw in {"CHALLENGED": [("CHALLENGE", {"reason": "two meanings"})],
                        "VALIDATING": [("DELIVER", {"result": "done"})]}.get(state, []):
            _by_hand(e, "signal", "leaf", sig, W, **kw)
    assert e.graph.get_state(TaskId("leaf")).name == state
    assert _told(e, "leaf") and ("root", ANSWER) in _heard(e, "leaf")


def test_the_nearest_answer_comes_first(e):
    for tid in ("leaf", "mid", "root"):
        _block(e, tid)
    for tid in ("root", "mid", "leaf"):
        _lift(e, tid, f"from {tid}")
    assert _heard(e, "leaf") == [("leaf", "from leaf"), ("mid", "from mid"), ("root", "from root")]
    assert _heard(e, "mid") == [("mid", "from mid"), ("root", "from root")] and _heard(e, "root") == [("root", "from root")]


# ── nobody else ──
def test_a_part_never_blocked_there_reads_nothing(e):
    _block(e, "leaf")
    _block(e, "mid")
    _lift(e, "mid", ANSWER)
    assert _told(e, "leaf") and not _told(e, "side")
    _block(e, "side")                               # …nor once it blocks, after the answer
    assert not _told(e, "side")


def test_a_part_added_later_reads_nothing(e):
    _block(e, "mid")
    _lift(e, "mid", ANSWER)
    _by_hand(e, "decompose", "mid", [_part("late", "m", "t")], accepted_risks=REGISTER, agent=W)
    _by_hand(e, "signal", "late", "ACCEPT", W)
    _block(e, "late")
    assert not _told(e, "late")


def test_a_part_whose_own_block_had_ended_reads_nothing(e):
    _block(e, "leaf")
    _block(e, "mid")
    _lift(e, "leaf", "its own answer")
    _lift(e, "mid", ANSWER)
    assert not _told(e, "leaf") and _heard(e, "leaf") == [("leaf", "its own answer")]


def test_an_answer_below_is_not_its_wholes(e):
    _block(e, "mid")
    _block(e, "leaf")
    _lift(e, "leaf", ANSWER)
    assert not _told(e, "mid")


def test_the_words_of_an_act_are_logged_only_where_they_end_a_block(e):
    """A person's words on a re-ASSIGN of a node nobody blocked stay off the log its issuer's prompt shows."""
    _by_hand(e, "revise", "side", max_iterations=30, user_said=ANSWER)
    assert _entries(e, "side", Signal.ASSIGN)[-1].reason is None and not _told(e, "side")


def test_a_cancel_and_a_refused_answer_are_no_answer(e):
    _block(e, "leaf")
    _by_hand(e, "signal", "leaf", "CANCEL", W, reason=ANSWER)
    assert not _heard(e, "leaf")
    _by_hand(e, "signal", "mid", "BLOCK", W, reason="side is late", blocker_task_ids=["side"])
    with _door():
        assert not TL.TOOLS["signal"](e, "mid", "RESOLVE_BLOCK", W, action=ANSWER).get("accepted")
    e.wait_idle()
    assert e.graph.get_state(TaskId("mid")) == State.BLOCKED and not _heard(e, "mid")


# ── one answer, one block ──
def test_the_latest_answer_is_the_one_shown(e):
    for said in ("the old answer", "the new answer"):
        _block(e, "leaf")
        _lift(e, "leaf", said)
    assert _heard(e, "leaf") == [("leaf", "the new answer")]


@pytest.mark.parametrize("ended", ["standing", "lifted", "re-issued"])
def test_an_answer_to_an_earlier_block_is_never_the_later_ones(e, ended):
    _block(e, "leaf")
    _lift(e, "leaf", ANSWER)
    _block(e, "leaf", "the producer is late")
    if ended == "lifted":
        _lift(e, "leaf", external=True)
    elif ended == "re-issued":
        _by_hand(e, "revise", "leaf", max_iterations=30)
    (got,) = TL.TOOLS["get_task"](e, "leaf")["blocks_answered"]
    assert (got["blocked"], got["blocked_since"], got["reissued_since"]) == (ASKED, ["leaf"], ended == "re-issued")
    packet = executor_packet(e, _task(e, "leaf"), None)
    assert "before a later block of `leaf`, and it is no answer to that one" in packet and "the producer is late" not in packet


def test_one_below_keeps_the_answer_it_heard_marked_once_a_later_one_passed_it_by(e):
    _block(e, "leaf")
    _block(e, "mid")
    _lift(e, "mid", "the first answer")
    _lift(e, "leaf")
    _block(e, "mid", "a second question")
    _lift(e, "mid", ANSWER)
    (got,) = TL.TOOLS["get_task"](e, "leaf")["blocks_answered"]
    assert (got["answer"], got["blocked_since"]) == ("the first answer", ["mid"]) and not _told(e, "leaf")


@pytest.mark.parametrize("wordless", [False, True], ids=["standing", "lifted"])
@pytest.mark.parametrize("again", ["leaf", "mid", "root"])
def test_an_answer_above_is_never_a_later_blocks_whose_ever(e, again, wordless):
    """The reader's later block, one between it and the answered node, and the answered node's own: each is named."""
    _block(e, "leaf")
    _block(e, "root")
    _lift(e, "root", ANSWER)
    _lift(e, "leaf")
    assert TL.TOOLS["get_task"](e, "leaf")["blocks_answered"][0]["blocked_since"] == []
    _block(e, again, "another question")
    if wordless:
        _lift(e, again)
    (got,) = TL.TOOLS["get_task"](e, "leaf")["blocks_answered"]
    assert (got["task_id"], got["blocked_since"]) == ("root", [again])
    assert all(f"before a later block of `{again}`" in v for k, v in _read_by(e, "leaf").items() if k != "get_task")


@pytest.mark.parametrize("other", ["root", "side"])
def test_a_later_block_above_or_beside_leaves_an_answer_current(e, other):
    _block(e, "mid")
    _block(e, "leaf")
    _lift(e, "mid", ANSWER)
    _block(e, other)
    assert TL.TOOLS["get_task"](e, "leaf")["blocks_answered"][0]["blocked_since"] == []


def test_a_scope_names_every_later_block_once(e):
    """The same answer heard by two nodes of a scope, one of which blocked again, is one line that says so."""
    for tid in ("leaf", "side", "root"):
        _block(e, tid)
    _lift(e, "root", ANSWER)
    _lift(e, "side")
    _block(e, "side", "another question")
    packet = scope_packet(e, _task(e, "mid"), [_task(e, "leaf"), _task(e, "side")], None)
    assert packet.count(ANSWER) == 1 and packet.count("before a later block of `side`") == 1


@pytest.mark.parametrize("lifted", [True, False], ids=["RESOLVE_BLOCK", "re-ASSIGN"])
def test_a_re_issue_is_said_as_one_and_only_a_lift_as_an_answer(e, lifted):
    """A re-ASSIGN adjudicates a BLOCK only as far as its reason states it (§11.3)."""
    for tid in ("leaf", "mid"):
        _block(e, tid)
    _lift(e, "mid", ANSWER) if lifted else _by_hand(e, "revise", "mid", max_iterations=30, user_said=ANSWER)
    how, other = ("answered", "re-issued it with the words")[::1 if lifted else -1]
    for tid in ("mid", "leaf"):
        assert TL.TOOLS["get_task"](e, tid)["blocks_answered"][0]["how"] == how
        for k, v in _read_by(e, tid).items():
            assert k == "get_task" or f"its issuer {W} {how}" in v and f"its issuer {W} {other}" not in v, k


def test_a_later_version_of_the_contract_is_said(e):
    _block(e, "leaf")
    _lift(e, "leaf", ANSWER)
    _by_hand(e, "revise", "leaf", max_iterations=30)
    assert TL.TOOLS["get_task"](e, "leaf")["blocks_answered"][0]["reissued_since"]
    assert "its contract was re-issued since" in executor_packet(e, _task(e, "leaf"), None)


def test_a_scopes_session_reads_each_answer_once(e):
    for tid in ("leaf", "mid"):
        _block(e, tid)
    _lift(e, "mid", ANSWER)
    packet = scope_packet(e, _task(e, "mid"), [_task(e, "leaf"), _task(e, "mid")], None)
    assert packet.count(ANSWER) == 1


# ── whose words ──
@pytest.mark.parametrize("lapsed", [False, True], ids=["BLOCKED", "ESCALATED"])
@pytest.mark.parametrize("verb, kw", [
    ("revise", {"max_iterations": 30, "reason": "other"}), ("reassign", {"assignee": "other", "reason": "other"}),
    ("edit_criteria", {"criteria": [criterion("m", "M, on Postgres")], "reason": "other"})])
def test_the_persons_words_on_a_reassign_come_down(e, verb, kw, lapsed):
    for tid in ("mid", "leaf"):
        _block(e, tid)
        if lapsed:
            _lapse(e, tid)
    _by_hand(e, verb, "mid", user_said=ANSWER, **kw)
    entry = _entries(e, "mid", Signal.ASSIGN)[-1]
    assert (entry.revision_reason, entry.reason) == ("OTHER", ANSWER), "the cause stays typed, the words beside it"
    assert _told(e, "mid") and _told(e, "leaf") and not _told(e, "side")


def test_a_reassign_without_words_answers_nothing(e):
    _block(e, "mid")
    _by_hand(e, "revise", "mid", max_iterations=30, reason="other")
    assert _entries(e, "mid", Signal.ASSIGN)[-1].reason is None and _heard(e, "mid") == []


def test_the_persons_words_on_a_re_admission_come_down(e):
    """`decompose` re-issuing a blocked child, and no word of it in a child that was not blocked or is made by it."""
    _block(e, "leaf")
    _by_hand(e, "decompose", "mid", [_part("leaf", "m", "l2"), _part("side", "m", "s2"), _part("late", "m", "t")],
             accepted_risks=REGISTER, agent=W, user_said=ANSWER)
    assert _told(e, "leaf") and _heard(e, "leaf") == [("leaf", ANSWER)]
    assert not _told(e, "side") and not _told(e, "late")


@pytest.mark.parametrize("kw, shown", [
    ({}, ANSWER), ({"action": "confirm"}, f"confirm\n{ANSWER}"), ({"action": ANSWER}, ANSWER),
    ({"reason": "the agent's note"}, f"the agent's note\n{ANSWER}")])
def test_the_persons_words_on_a_lift_come_down(e, kw, shown):
    _block(e, "leaf")
    _lift(e, "leaf", user_said=ANSWER, **kw)
    assert _heard(e, "leaf") == [("leaf", shown)]


def test_a_partys_own_confirm_is_his_answer_and_the_dispatchers_is_none(tmp_path):
    """The dispatcher lifts with the bare `confirm` once the producers passed; the same word through a door is a party's."""
    e = make_engine()
    e.start()
    try:
        _grown(e)
        _block(e, "leaf", "may the old table be dropped?")
        _lift(e, "leaf", "confirm")
        assert _heard(e, "leaf") == [("leaf", "confirm")]
        _by_hand(e, "signal", "leaf", "BLOCK", W, reason="side is late", blocker_task_ids=["side"])
        _by_hand(e, "signal", "side", "DELIVER", W, result="done")
        reviewer_passes(e, TaskId("side"))
        _by_hand(e, "signal", "side", "PASS", W)
        agents = AgentRegistry(path=str(tmp_path / "agents.json"))
        agents.register(W, "llm-executor", workdir=str(tmp_path))
        Dispatcher(e, agents, poll=30, runner=lambda *a, **k: None, validator_runner=lambda *a, **k: None,
                   consent_runner=lambda *a, **k: None)._resolve_ready_blocks()
        e.wait_idle()
        last = _entries(e, "leaf", Signal.RESOLVE_BLOCK)[-1]
        assert (last.action, last.via, e.graph.get_state(TaskId("leaf"))) == ("confirm", None, State.EXECUTING)
        (got,) = TL.TOOLS["get_task"](e, "leaf")["blocks_answered"]
        assert got["blocked"] == "may the old table be dropped?" and got["blocked_since"] == ["leaf"]
    finally:
        e.stop()


def test_the_machine_issuers_confirm_carries_its_words(tmp_path):
    e, _ = _auto_goal(tmp_path)
    try:
        _machine_blocked(e)
        llm = _Answers({"move": "resolve_block", "action": "confirm", "justification": ANSWER})
        out = I.issuer_turn(e, TaskId("kid"), "external", str(e.graph.issuer_of(TaskId("kid"))), _llm=llm)
        e.wait_idle()
        assert out["status"] == "applied", out
        assert _told(e, "kid")
    finally:
        e.stop()


def _machine_blocked(e):
    """AUTO's part, in work and then blocked by the executor the system gave it."""
    for sig, kw in (("ACCEPT", {}), ("BLOCK", {"reason": ASKED})):
        assert T.signal(e, "kid", sig, str(_task(e, "kid").assignee), **kw)["accepted"]
    e.wait_idle()


@pytest.mark.parametrize("lapsed", [False, True], ids=["BLOCKED", "ESCALATED"])
def test_the_machine_issuers_own_turn_sends_its_words_down(tmp_path, lapsed):
    """The whole turn: asked, its answer checked and carried out — the `justification` is the re-ASSIGN's reason."""
    e, _ = _auto_goal(tmp_path)
    try:
        _machine_blocked(e)
        if lapsed:
            _lapse(e, "kid")
        llm = _Answers({"move": "reassign", "justification": ANSWER, "extend_hours": 1})
        out = I.issuer_turn(e, TaskId("kid"), "escalation" if lapsed else "external",
                            str(e.graph.issuer_of(TaskId("kid"))), _llm=llm)
        e.wait_idle()
        assert out["status"] == "applied", out
        assert _entries(e, "kid", Signal.ASSIGN)[-1].revision_reason == "OTHER"
        assert _heard(e, "kid") == [("kid", ANSWER)]
    finally:
        e.stop()


def test_the_machines_revision_of_a_blocked_part_sends_its_words_down(tmp_path):
    e, _ = _auto_goal(tmp_path)
    try:
        _machine_blocked(e)
        llm = _Answers({"move": "revise_child", "child_id": "kid", "justification": ANSWER,
                        "criteria": [criterion("k", "K holds"), criterion("k2", "K2 holds")], "covers": ["h"]})
        out = I.issuer_turn(e, TaskId("root"), "plan", str(e.graph.issuer_of(TaskId("kid"))), _llm=llm)
        e.wait_idle()
        assert out["status"] == "applied", out
        assert _heard(e, "kid") == [("kid", ANSWER)]
    finally:
        e.stop()


def test_the_machines_promotion_for_a_block_sends_its_words_down():
    e = _engine(Mode.AUTO)
    _goal(e)
    try:
        _machine_blocked(e)
        llm = _Answers({"move": "promote", "justification": ANSWER, "child": {
            "name": "db", "description": "the database", "criteria": [criterion("d", "D holds")]}})
        out = I.issuer_turn(e, TaskId("kid"), "external", str(e.graph.issuer_of(TaskId("kid"))), _llm=llm)
        e.wait_idle()
        assert out["status"] == "applied", out
        # …read off the answer itself: the packet also shows the words as the promoted edge's glue
        assert T.get_task(e, "kid")["blocks_answered"][0]["answer"] == ANSWER
    finally:
        e.stop()


def test_the_machines_added_criterion_on_a_blocked_node_sends_its_words_down(tmp_path):
    e, _ = _auto_goal(tmp_path)
    try:
        for sig, kw in (("ACCEPT", {}), ("BLOCK", {"reason": ASKED})):
            assert T.signal(e, "root", sig, str(_task(e, "root").assignee), **kw)["accepted"]
        _add = {"criterion": "n", "probe": "check n", "derived_by": "echo it holds"}
        ok, why = I.apply_move(e, TaskId("root"), "plan", str(e.graph.issuer_of(TaskId("root"))), {
            "move": "add_criterion", "justification": ANSWER, "criteria": [criterion("n", "N holds")],
            "derivations": [_add]})
        e.wait_idle()
        assert ok, why
        assert _heard(e, "root") == [("root", ANSWER)]
    finally:
        e.stop()


def test_the_machines_split_off_from_a_blocked_part_sends_its_words_down():
    e, root = _cycle()
    try:
        for sig, kw in (("ACCEPT", {}), ("BLOCK", {"reason": _BLOCKED})):
            assert T.signal(e, "root.a", sig, str(_task(e, "root.a").assignee), **kw)["accepted"]
        out = I.issuer_turn(e, root.id, "repair", str(root.assignee), _llm=_Answers(_move(justification=ANSWER)))
        e.wait_idle()
        assert out["status"] == "applied", out
        assert _heard(e, "root.a") == [("root.a", ANSWER)]
    finally:
        e.stop()


def test_the_machines_reshape_re_issuing_a_blocked_consumer_sends_its_words_down(tmp_path):
    """A re-admission replacing the producer hands its blocked consumer on in the same act: that re-ASSIGN ends the block."""
    e = _engine(Mode.AUTO)
    try:
        T.TOOLS["create_task"](e, "root", {"description": "g", "criteria": [criterion("g", "G"), criterion("h", "H")]})
        T.TOOLS["decompose"](e, "root", [
            {"task_id": "root.part", "covers": ["g"], "spec": {"description": "p", "criteria": [criterion("k", "K")]}},
            {"task_id": "root.other", "covers": ["h"], "spec": {"description": "o", "criteria": [
                criterion("o", "O"), {**criterion("d", "reads its table"), "depends_on": "root.part"}]}}], accepted_risks=REGISTER)
        e.wait_idle()
        for sig, kw in (("ACCEPT", {}), ("BLOCK", {"reason": ASKED})):
            assert T.signal(e, "root.other", sig, str(_task(e, "root.other").assignee), **kw)["accepted"]
        _lapse(e, "root.part")
        out = I.issuer_turn(e, TaskId("root.part"), "escalation", str(e.graph.issuer_of(TaskId("root.part"))), _llm=_Answers(
            {"move": "redecompose", "justification": ANSWER, "children": [
                {"name": "lexer", "covers": ["g"], "replaces": ["root.part"], "criteria": [criterion("kl", "it lexes")]}]}))
        e.wait_idle()
        assert out["status"] == "applied", out
        assert _heard(e, "root.other") == [("root.other", ANSWER)] and not _heard(e, "root.lexer")
        assert _entries(e, "root.lexer", Signal.ASSIGN)[-1].reason is None
    finally:
        e.stop()


def test_it_is_read_from_the_log_after_a_restart(tmp_path):
    path = str(tmp_path / "p.db")
    first = make_engine(storage=SqliteStorage(path))
    first.start()
    _grown(first)
    _block(first, "leaf")
    _block(first, "root")
    TL.TOOLS["revise"](first, "root", agent="user", max_iterations=30, user_said=ANSWER)    # …the goal's issuer, the person
    first.wait_idle()
    first.stop()
    again = make_engine(storage=SqliteStorage(path))
    again.start()
    try:
        assert _told(again, "leaf") and _told(again, "root") and not _told(again, "side")
    finally:
        again.stop()


# --- the person's door at the goal, in every mode (§10.4, §12.16 (ii))

@contextlib.contextmanager
def _as_the_person(page: bool):
    """His page, or his agent's connection signing as his name."""
    token = C.CALLER.set(C.Principal("user", ("user",), *(("session", "a page") if page else ("tok", "token")), "local"))
    try:
        yield
    finally:
        C.CALLER.reset(token)


def _goal_in(state, mode=Mode.AUTO):
    """The goal in `state`: under AUTO held by the system's executor, its issuer the system party; under SEMI and
    SOLO held by the person, who issues it."""
    e = _engine(mode)
    _goal(e)
    e.workforce.publish_roster({"exec-1": "llm-executor", "exec-2": "llm-executor"})
    move = lambda s, **k: (e.send_signal_sync(SignalData(signal=s, task_id=TaskId("root"),
                                                         source=_task(e, "root").assignee, **k)), e.wait_idle())
    if state != State.OFFERED:
        move(Signal.ACCEPT)
    if state in (State.BLOCKED, State.ESCALATED):
        move(Signal.BLOCK, reason=ASKED, external=True)
    if state == State.CHALLENGED:
        move(Signal.CHALLENGE, justification="g is undecidable")
    if state == State.ESCALATED:
        _lapse(e, "root")
    assert _task(e, "root").state == state, _task(e, "root").state
    return e


HIS = [(State.EXECUTING, "signal", ("root", "CANCEL", "user"), {"reason": "not wanted"}, State.CANCELLING),
       (State.OFFERED, "signal", ("root", "CANCEL", "user"), {"reason": "not wanted"}, State.CANCELLING),
       (State.BLOCKED, "signal", ("root", "RESOLVE_BLOCK", "user"), {"external": True, "action": ANSWER}, State.EXECUTING),
       (State.CHALLENGED, "signal", ("root", "REJECT_CHALLENGE", "user"), {"justification": "it stands"}, State.EXECUTING),
       (State.ESCALATED, "revise", ("root",), {"agent": "user", "deadline": "2099-01-01T00:00:00"}, State.OFFERED),
       (State.ESCALATED, "reassign", ("root", None), {"agent": "user"}, State.OFFERED)]   # None: its holder


@pytest.mark.parametrize("page", [True, False], ids=["page", "agent"])
@pytest.mark.parametrize("state,verb,a,kw,then", HIS, ids=lambda x: str(x)[:30])
@pytest.mark.parametrize("mode", [Mode.AUTO, Mode.SEMI, Mode.SOLO], ids=str)
def test_in_every_mode_the_goals_every_issuer_move_is_the_persons_at_his_own_door(mode, state, verb, a, kw, then, page):
    """§12.4's issuer moves at the goal: offered him (`may`, or the structural `moves`) and admitted at his page and
    his agent's door alike — the mode decides who holds the goal (a re-ASSIGN goes to its holder), never his door."""
    e = _goal_in(state, mode)
    a = tuple(str(_task(e, "root").assignee) if x is None else x for x in a)
    offered = TL.TOOLS["available_actions"](e, "root", "*")
    assert (offered["may"].get(a[1]) if verb == "signal" else offered["moves"].get(verb)) == "user", offered
    with _as_the_person(page):
        out = TL.TOOLS[verb](e, *a, **kw)
    e.wait_idle()
    assert not TL.is_refusal(out) and _task(e, "root").state == then, out
    e.stop()


def test_who_may_move_is_said_beside_who_moves_unasked():
    e = _goal_in(State.CHALLENGED)
    acts = TL.TOOLS["available_actions"](e, "root", "*")
    assert acts["performed_by"]["REJECT_CHALLENGE"] == "system" and acts["may"]["REJECT_CHALLENGE"] == "user", acts
    e.stop()
    e = _goal_in(State.EXECUTING)
    acts = TL.TOOLS["available_actions"](e, "root", "*")
    assert acts["may"]["CANCEL"] == "user" and set(acts["may"]) == set(acts["actions"]), acts
    e.stop()


@pytest.mark.parametrize("page", [True, False], ids=["page", "agent"])
def test_the_goals_pass_under_auto_asks_nobodys_words(page):
    """The issuer accepts by the criteria, who signs is the login: his page and his agent alike answer by the state."""
    e = _goal_in(State.EXECUTING)
    with _as_the_person(page):
        out = TL.TOOLS["signal"](e, "root", "PASS", "user")
    assert out.get("refused_by") == "state" and "user_said" not in str(out.get("error")), out
    e.stop()


def test_the_systems_own_move_there_asks_nobodys_words():
    """A move no door served is the system's, in process."""
    e = _goal_in(State.BLOCKED)
    assert TL._the_persons_move(e, TaskId("root"), "RESOLVE_BLOCK") is None
    e.stop()


def test_the_door_taking_his_move_does_not_make_it_owed_by_him():
    """`gfso wait` is not woken by a move the system makes: the door open is one reading, whose move it is another."""
    e = _goal_in(State.CHALLENGED)
    with _as_the_person(page=False):
        out = TL.TOOLS["next_steps"](e, actor="user")
    step = next(s for s in out["steps"] if s["task_id"] == "root")
    assert not step["mine"] and step["performed_by"] == "system" and not step.get("persons"), step
    assert "signed in as him" in step["directive"] and "refuses" not in step["directive"].split("contract was")[0], step
    assert TL.needs_its_customer(out) is None, out
    e.stop()


@pytest.mark.parametrize("roster", [True, False], ids=["roster", "no-roster"])
@pytest.mark.parametrize("who,open_", [("ann", True), ("exec-1", False)])
def test_a_role_is_locked_only_where_the_system_makes_its_moves(who, open_, roster):
    """A person in the middle of the chain under AUTO keeps his door: the system makes no move of his (Inv-8)."""
    e = _engine(Mode.AUTO)
    _goal(e)
    if roster:
        e.workforce.publish_roster({"exec-1": "llm-executor", "exec-2": "llm-executor"})
    kid = next(t for t in e.all_tasks() if t.parent_id)
    root = _task(e, "root")
    root.assignee = who
    e._graph.save_task(root)
    assert (e.mode_holder(str(kid.id), "issuer") is None) is open_
    e.stop()


# --- the person's corrected plan on a goal that stands

def _crit(name, says="holds"):
    return criterion(name, f"{name} {says}")


def _spec_of(*parts, root=("g",)):
    return {"name": "c", "root_criteria": [_crit(g) for g in root], "deps": [],
            "accepted_risks": [DENIAL_ENTRY, UNMODELLED_FAULT.to_dict()],
            "subtasks": [{"id": i, "name": i, "description": i, "criteria": [c]} for i, c in parts],
            "mappings": [{"criterion": root[0], "child_id": i} for i, _ in parts]}


@pytest.fixture
def planned(monkeypatch):
    """AUTO on the person's plan: root → {p, q}, p split further by its holder, the goal BLOCKED."""
    e = _engine(Mode.AUTO)
    e.workforce.publish_roster({"exec-1": "llm-executor", "exec-2": "llm-executor"})
    with _as_the_person(page=False):
        out = TL.TOOLS["auto_decompose"](e, "the goal", spec=_spec_of(("p", _crit("cp")), ("q", _crit("cq"))))
    e.wait_idle()
    assert "error" not in out, out
    mine = lambda tid, sig, **k: (e.send_signal_sync(SignalData(signal=sig, task_id=TaskId(tid),
                                                                source=_task(e, tid).assignee, **k)), e.wait_idle())
    for tid in ("root", "root.p", "root.q"):
        if _task(e, tid).state == State.OFFERED:
            mine(tid, Signal.ACCEPT)
    T.decompose(e, "root.p", [{"task_id": "root.p.n", "covers": ["cp"],
                               "spec": {"description": "n", "criteria": [_crit("cn")]}}],
                accepted_risks=REGISTER, agent=str(_task(e, "root.p").assignee))
    e.wait_idle()
    mine("root.p.n", Signal.ACCEPT)
    mine("root", Signal.BLOCK, reason=ASKED)
    assert _task(e, "root").state == State.BLOCKED
    yield e
    e.stop()


def test_his_corrected_plan_re_issues_the_parts_it_changes_and_nothing_else(planned):
    e, corrected = planned, _spec_of(("p", _crit("cp", "holds, by the vault's key")), ("q", _crit("cq")))
    before = {t: len(e.audit_log(TaskId(t))) for t in ("root", "root.q")}
    with _as_the_person(page=True):
        out = TL.TOOLS["auto_decompose"](e, spec=corrected)
    e.wait_idle()
    assert "error" not in out and _task(e, "root.p").spec.criteria[0].description == "cp holds, by the vault's key", out
    assert _task(e, "root.p").state == State.OFFERED
    assert _task(e, "root").state == State.BLOCKED, "the plan alone does not answer the block"
    assert {t: len(e.audit_log(TaskId(t))) for t in before} == before, "what he did not change stands untouched"
    with _as_the_person(page=True):
        assert TL.TOOLS["signal"](e, "root", "RESOLVE_BLOCK", "user", external=True, action=ANSWER)["accepted"]
    e.wait_idle()
    assert _task(e, "root").state == State.EXECUTING


def test_the_goals_own_criteria_are_his_re_assign_not_the_plans(planned):
    was = _task(planned, "root").spec
    with _as_the_person(page=True):
        TL.TOOLS["auto_decompose"](planned, spec={**_spec_of(("p", _crit("cp")), ("q", _crit("cq"))),
                                                  "root_criteria": [_crit("g", "holds, weaker")]})
    planned.wait_idle()
    assert _task(planned, "root").spec == was


@pytest.mark.parametrize("root,kept", [([_crit("g", "holds, weaker")], ["g"]), ([_crit("g"), _crit("g2")], ["g2"]),
                                       ([_crit("g2")], ["g", "g2"]), ([_crit("g")], None)])
def test_the_reply_says_which_of_the_goals_criteria_were_not_taken(planned, root, kept):
    corrected = {**_spec_of(("p", _crit("cp", "holds, by the key")), ("q", _crit("cq"))), "root_criteria": root}
    with _as_the_person(page=True):
        out = TL.TOOLS["auto_decompose"](planned, spec=corrected)
    planned.wait_idle()
    assert "error" not in out and out.get("goal_criteria_kept") == kept, out
    assert ("edit_criteria(task_id=root" in str(out.get("note"))) is (kept is not None)
    assert _task(planned, "root.p").spec.criteria[0].description == "cp holds, by the key", "the part is re-issued"


def test_a_changed_part_is_carried_further_down_by_its_holder(planned):
    """R → M → n: the plan holds M alone; M's holder sees the hole it leaves and may re-issue n (§10.1)."""
    e = planned
    two = {**_spec_of(("p", _crit("cp")), ("q", _crit("cq")))}
    two["subtasks"][0]["criteria"].append(_crit("cp2"))
    with _as_the_person(page=True):
        assert "error" not in TL.TOOLS["auto_decompose"](e, spec=two)
    e.wait_idle()
    e.send_signal_sync(SignalData(signal=Signal.ACCEPT, task_id=TaskId("root.p"), source=_task(e, "root.p").assignee))
    e.wait_idle()
    assert (TaskId("root.p"), "plan") in I.open_questions(e) and "revise_child" in I.moves_for(e, _task(e, "root.p"), "plan")
    assert I.system_mover(e, {"exec-1": 1, "exec-2": 1}, TaskId("root.p"), "plan") == str(_task(e, "root.p").assignee)
    assert "root.p.n" not in {str(t.id) for t in e.all_tasks() if users_criteria(e.graph, t)}


def test_only_the_goals_person_hands_it_in(planned):
    token = C.CALLER.set(C.Principal("exec-9", ("exec-9",), "tok", "token"))
    try:
        out = TL.TOOLS["auto_decompose"](planned, spec=_spec_of(("p", _crit("other")), ("q", _crit("cq"))))
    finally:
        C.CALLER.reset(token)
    assert TL.is_refusal(out) and _task(planned, "root.p").spec.criteria[0].name == "cp", out


# --- an answer later than the deadline

def test_an_answer_after_a_day_finds_the_node_alive(tmp_path, monkeypatch):
    """AUTO, the deadlines a day: the waits lapse into the issuer's decision, and that waits 30 days for the person."""
    gate = _Gate()
    monkeypatch.setattr(CHAIN, "_engine", lambda m: _on_a_gate(gate, m))
    for run in CHAIN.a_run(tmp_path, monkeypatch):
        run.e.gate = gate
        run.move("n", Signal.BLOCK, reason=ASKED)
        run.sweep(5)
        assert run.task("root").state == State.BLOCKED
        for days in (2, 20):
            _shift(run.e, days * 86_400)
            tick(run.e)
            run.sweep(5)
            assert {run.task(t).state for t in ("root", "mid", "n")} == {State.ESCALATED}, run.states()
        paid = len(run.model.asked)
        with _as_the_person(page=True):
            out = TL.TOOLS["revise"](run.e, "root", agent="user", deadline="2099-01-01T00:00:00", user_said=ANSWER)
        run.e.wait_idle()
        assert not TL.is_refusal(out), out
        run.model.says = dict.fromkeys(("mid", "n"), {"move": "reassign", "justification": ANSWER, "extend_hours": 48})
        run.move("root", Signal.ACCEPT)
        for _ in range(5):
            run.sweep()
            for t in ("mid", "n"):
                if run.task(t).state == State.OFFERED:
                    run.move(t, Signal.ACCEPT)
        assert run.states()["n"] == State.EXECUTING and run.task("n").deadline > project_now(run.e.graph), run.states()
        assert ANSWER in "".join(run.model.prompts[paid:]), "his words reach the issuer who re-issues it"


def _on_a_gate(gate, mode):
    e = make_engine(validate_signals=True, state_timeout=0, clock=gate)
    e.start()
    e.project_name = "p"
    e.workforce.publish_executor_pool({"exec-1": "p", "exec-2": "p"})
    e.set_mode(mode, None, AgentId("user"))
    return e
