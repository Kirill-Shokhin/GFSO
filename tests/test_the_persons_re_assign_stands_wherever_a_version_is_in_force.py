"""The person's re-ASSIGN of a node he issues — the goal under every mode, or wherever a BLOCK climbing issuer by issuer
stops at him — is offered him and admitted at his page and his agent's door in every state where a version is in force
(§12.3: every non-terminal state but IDLE and CANCELLING; §12.4's catch-all, §12.13's issuer moves), into OFFERED, to
the holder the mode names. CANCELLING takes none, and its page offers no move of any kind there: a closing admits no
issuer move and no split (§12.6, §12.7, §12.13). A settled goal takes it as R′'s REOPEN while not final, never once its
reopens are spent (§12.14).

IDLE is not here: no act of the engine leaves a node in it — the goal is issued at its creation, an admitted part at its
admission — and its ASSIGN is a first one, no re-ASSIGN (`test_canon_fsm_table` holds its row).

CONTROLS, each red here: `REASSIGNABLE_STATES` narrowed to ESCALATED, or one state dropped from it; CANCELLING added to
it; the FSM's reopen counter dropped (`ctx.reopens >= ctx.max_reopens`); `moves` or `registers` offering anything on a
closing."""
import pytest

import gfso.tools_llm as TL
from gfso.core.types import AgentId, Mode, Signal, SignalData, State, TaskId
from tests.support import instrument_passes
from tests.test_a_blocks_answer_comes_down import ASKED, _as_the_person, _goal_in, _lapse, _task
from tests.test_a_block_climbs_issuer_by_issuer import _moded
from tests.test_nothing_is_paid_while_a_node_stands_blocked import a_run


@pytest.fixture(autouse=True)
def _no_l2(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def _move(e, tid, sig, by=None, **kw):
    """`sig` on `tid` by its holder, or by its issuer (`by="issuer"`) — a PASS over the observation its seam asks."""
    if sig == Signal.PASS:
        instrument_passes(e, TaskId(tid), validator=str(e.checker(TaskId(tid))))
    src = e.graph.issuer_of(TaskId(tid)) if by == "issuer" else _task(e, tid).assignee
    e.send_signal_sync(SignalData(signal=sig, task_id=TaskId(tid), source=AgentId(str(src)), **kw))
    e.wait_idle()


def _the_part_passed(e):
    """The goal's one part passed: under SEMI the goal is handed in only as the aggregate of what passed below it."""
    for sig, by, kw in ((Signal.ACCEPT, None, {}), (Signal.DELIVER, None, {"result": "k done"}), (Signal.PASS, "issuer", {})):
        _move(e, "kid", sig, by, **kw)
    assert _task(e, "kid").state == State.DONE


_DELIVERED = [(Signal.ACCEPT, None, {}), (Signal.DELIVER, None, {"result": "g done"})]
_CANCEL_SENT = [(Signal.ACCEPT, None, {}), (Signal.CANCEL, "issuer", {"reason": "not wanted"})]
#: the goal's state and the acts that reach it from OFFERED — each the engine's own, the root's holder's or issuer's
PATHS = {
    "OFFERED": [],
    "CHALLENGED-before-consent": [(Signal.CHALLENGE, None, {"justification": "g is undecidable"})],
    "EXECUTING": [(Signal.ACCEPT, None, {})],
    "CHALLENGED-after-consent": [(Signal.ACCEPT, None, {}), (Signal.CHALLENGE, None, {"justification": "g is undecidable"})],
    "BLOCKED": [(Signal.ACCEPT, None, {}), (Signal.BLOCK, None, {"reason": ASKED, "external": True})],
    "VALIDATING": _DELIVERED,
    "REWORKING": [*_DELIVERED, (Signal.FAIL, "issuer", {"failed_criteria": ("g",)})],
    "ESCALATED": [(Signal.ACCEPT, None, {}), "lapse"],
    "CANCELLING": _CANCEL_SENT,
    "DONE": [*_DELIVERED, (Signal.PASS, "issuer", {})],
    "ABANDONED": [*_CANCEL_SENT, (Signal.CONFIRM_CANCEL, None, {})],
}


def _goal_at(path, mode):
    e = _goal_in(State.OFFERED, mode)
    if path in ("VALIDATING", "REWORKING", "DONE"):
        _the_part_passed(e)
    for step in PATHS[path]:
        _lapse(e, "root") if step == "lapse" else _move(e, "root", step[0], step[1], **step[2])
    assert _task(e, "root").state.name == path.split("-")[0], (path, _task(e, "root").state)
    return e


def _named(e, tid):
    """The holder the mode names for `tid` now (`Engine.del_for` its parent)."""
    return str(e.del_for(_task(e, tid).parent_id))


def _re_assign(e, tid, page):
    """His re-ASSIGN of `tid` to the holder the mode names, at his page or his agent's door."""
    with _as_the_person(page):
        out = TL.TOOLS["reassign"](e, tid, _named(e, tid), agent="user")
    e.wait_idle()
    return out


MODES = pytest.mark.parametrize("mode", [Mode.AUTO, Mode.SEMI, Mode.SOLO], ids=str)
DOORS = pytest.mark.parametrize("page", [True, False], ids=["page", "agent"])


@DOORS
@MODES
@pytest.mark.parametrize("path", [p for p in PATHS if p not in ("CANCELLING", "DONE", "ABANDONED")])
def test_where_a_version_is_in_force_his_re_assign_is_offered_and_admitted(path, mode, page):
    e = _goal_at(path, mode)
    assert TL.TOOLS["available_actions"](e, "root", "*")["moves"].get("reassign") == "user"
    out = _re_assign(e, "root", page)
    assert not TL.is_refusal(out), out
    assert _task(e, "root").state == State.OFFERED and str(_task(e, "root").assignee) == _named(e, "root")
    e.stop()


@DOORS
@MODES
def test_a_closing_takes_no_re_assign_and_offers_none(mode, page):
    e = _goal_at("CANCELLING", mode)
    offered = TL.TOOLS["available_actions"](e, "root", "*")
    assert "ASSIGN" not in offered["actions"] and not offered["moves"] and not offered["registers"], offered
    out = _re_assign(e, "root", page)
    assert TL.is_refusal(out) and _task(e, "root").state == State.CANCELLING, out
    e.stop()


@DOORS
@MODES
@pytest.mark.parametrize("settled", ["DONE", "ABANDONED"])
def test_a_settled_goal_takes_it_as_its_reopen_while_not_final(settled, mode, page):
    e = _goal_at(settled, mode)
    assert TL.TOOLS["available_actions"](e, "root", "*")["moves"].get("reopen") == "user"
    out = _re_assign(e, "root", page)
    assert not TL.is_refusal(out) and _task(e, "root").state == State.OFFERED, out
    again = [(Signal.ACCEPT, None, {}), (Signal.DELIVER, None, {"result": "g again"}), (Signal.PASS, "issuer", {})] \
        if settled == "DONE" else PATHS["ABANDONED"][1:]
    for sig, by, kw in again:
        _move(e, "root", sig, by, **kw)
    assert _task(e, "root").state.name == settled and _task(e, "root").reopens == _task(e, "root").max_reopens
    out = _re_assign(e, "root", page)
    assert TL.is_refusal(out) and _task(e, "root").state.name == settled, out
    e.stop()


# --- where the climb stops at him: the goal under AUTO, the node he issues under SEMI, his own part under SOLO

CLIMB = {Mode.AUTO: (3, "root"), Mode.SEMI: (1, "mid"), Mode.SOLO: (0, "n")}


@DOORS
@MODES
def test_where_the_climb_stops_at_him_his_re_assign_ends_the_block(tmp_path, monkeypatch, mode, page):
    levels, his = CLIMB[mode]
    for run in _moded(a_run, tmp_path, monkeypatch, mode):
        run.move("n", Signal.BLOCK, reason=ASKED)
        assert len(run.sweep(levels)) == levels and run.sweep(20) == [], "it climbs no further than him"
        assert run.task(his).state == State.BLOCKED
        assert TL.TOOLS["available_actions"](run.e, his, "*")["moves"].get("reassign") == "user"
        out = _re_assign(run.e, his, page)
        assert not TL.is_refusal(out) and run.task(his).state == State.OFFERED, out
        assert str(run.task(his).assignee) == _named(run.e, his)
