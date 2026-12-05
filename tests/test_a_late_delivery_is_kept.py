"""A chat's DELIVER that lands after its caller was answered undecided is kept and settled as one answered in time (§11.3):
its commit in the project's store, its range on the record. One that does not land leaves nothing behind.

A repeat is known by what its sender says, never by what the system reads again of a branch or a place that moved on.

CONTROL: put the commit the system reads into the move's id, and the repeat after one more commit is refused. CONTROL: call the keep from the sender's own thread, on its answer, and the late delivery is never kept."""
from __future__ import annotations

import threading
from pathlib import Path

import pytest

import gfso.adapters.worktrees as W
import gfso.engine as engine
import gfso.store as store
import gfso.tools_llm as TL
from gfso import past
from gfso.core.types import AgentId, Signal, SignalData, TaskId
from tests.support import HeldStep
from tests.test_a_chat_delivery_is_the_tree_it_handed_in import _commit, _git, _in_chat, _repo, _take

ROOT = TaskId("root")


@pytest.fixture
def chat(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    repo = _repo(tmp_path)
    e = _in_chat(tmp_path, repo)
    _take(e, repo)
    (repo / "f.txt").write_text("v1\n")
    head, kept, packs = _commit(repo, "f.txt"), [], []
    keep, admit = store.keep, store.admit
    monkeypatch.setattr(store, "keep", lambda *a, **k: kept.append(keep(*a, **k)) or kept[-1])
    monkeypatch.setattr(store, "admit", lambda *a, **k: packs.append(admit(*a, **k)) or packs[-1])
    yield e, repo, head, kept, packs
    e.stop()


def _deliver(e, **kw):
    return TL.TOOLS["signal"](e, "root", "DELIVER", "user", result="f.txt written", self_validation="PASS", **kw)


def _one_more(repo, said="v2\n"):
    (repo / "f.txt").write_text(said)
    return _commit(repo, "f.txt")


def _the_branch_gone(repo):
    _git(repo, "switch", "-q", "--detach")
    _git(repo, "branch", "-q", "-D", "gfso/p/work")


def _stands(out, head):
    assert out["accepted"] is True and out.get("already") and head[:12] in out["delivered"], out
    assert "committed after" in out["delivered"] and "not_delivered" not in out and "notice" not in out, out


def _settled(e, head, kept, packs):
    assert len(kept) == 1, kept
    kept[0].join(60)
    at, ex = store._where(e, TL.execution_of(e), make=False)
    assert at and store._whole(at, ex, head), "its commit is not whole in the project's store"
    assert head in (e.graph.setting(past.DELIVERED, readings=True) or ""), "its range is not on the record"
    assert e.delivered(ROOT)[1] == head
    assert not any(p and Path(p).exists() for p in packs), "an admission's pack left behind"


def test_the_one_answered_in_time_is_kept_once_and_its_repeat_keeps_nothing_more(chat):
    e, repo, head, kept, packs = chat
    assert _deliver(e)["accepted"]
    assert _deliver(e).get("already")
    _settled(e, head, kept, packs)


def test_the_one_that_lands_late_is_kept_when_it_lands(chat, monkeypatch):
    e, repo, head, kept, packs = chat
    held = HeldStep(e, lambda sd: sd.signal == Signal.DELIVER, monkeypatch)
    out = _deliver(e)
    assert out["undecided"] and out["sent"] and not kept, out
    assert _deliver(e)["sent"] is True, "its repeat joins it, its commit read again"
    held.release()
    _settled(e, head, kept, packs)
    assert _deliver(e).get("already") and len(kept) == 1


def test_the_one_withdrawn_keeps_nothing_and_leaves_no_pack(chat, monkeypatch):
    e, repo, head, kept, packs = chat
    held = HeldStep(e, lambda sd: sd.task_id == "another", monkeypatch)
    e.send_signal(SignalData(signal=Signal.CANCEL, task_id=TaskId("another"), source=AgentId("user")))
    out = _deliver(e)
    assert out["undecided"] and out["sent"] is False, out
    held.release()
    assert packs and not kept and not any(p and Path(p).exists() for p in packs)
    assert _deliver(e)["accepted"]
    _settled(e, head, kept, packs)


def test_another_commit_its_sender_names_is_another_move(chat):
    e, repo, head, kept, packs = chat
    assert _deliver(e)["accepted"]
    for named in (_one_more(repo), str(repo)):
        out = _deliver(e, place=named)
        assert out["accepted"] is False and "VALIDATING" in out["error"], out
    _stands(_deliver(e, place=head), head)
    assert _deliver(e, place=head[:10]).get("already"), "the standing commit by another of its names"
    _settled(e, head, kept, packs)


@pytest.mark.parametrize("moved", [_one_more, _the_branch_gone])
def test_a_repeat_naming_no_commit_is_told_which_one_stands(chat, moved):
    e, repo, head, kept, packs = chat
    assert _deliver(e)["accepted"]
    log = len(e.audit_log())
    moved(repo)
    _stands(_deliver(e), head)
    assert len(e.audit_log()) == log
    _settled(e, head, kept, packs)


@pytest.mark.parametrize("gone", [False, True])
def test_a_repeat_naming_the_same_place_is_the_same_whatever_became_of_it(chat, tmp_path, gone):
    e, repo, head, kept, packs = chat
    _git(repo, "worktree", "add", "-q", "--detach", str(tmp_path / "wt"), head)
    at = str(tmp_path / "wt")
    assert _deliver(e, place=at)["accepted"]
    _git(repo, "worktree", "remove", at) if gone else _one_more(tmp_path / "wt")
    _stands(_deliver(e, place=at), head)
    _settled(e, head, kept, packs)


@pytest.mark.parametrize("moved", [_one_more, _the_branch_gone])
def test_a_repeat_of_an_undecided_one_joins_it_whatever_became_of_its_branch(chat, monkeypatch, moved):
    e, repo, head, kept, packs = chat
    held = HeldStep(e, lambda sd: sd.signal == Signal.DELIVER, monkeypatch)
    assert _deliver(e)["sent"] is True
    moved(repo)
    out = _deliver(e)
    assert out.get("undecided") and out["sent"] is True, out
    held.release()
    _settled(e, head, kept, packs)
    assert [a.rejected for a in e.audit_log(ROOT) if a.signal == Signal.DELIVER] == [False]


def test_a_delivery_after_a_fail_hands_in_the_branch_as_it_stands_then(chat):
    e, repo, head, kept, packs = chat
    assert _deliver(e)["accepted"]
    e.send_signal_sync(SignalData(signal=Signal.FAIL, task_id=ROOT, source=AgentId("user"), failed_criteria=("f",),
                                  reason="no"))
    e.wait_idle()
    new = _one_more(repo)
    out = _deliver(e)
    assert out["accepted"] and "already" not in out and e.delivered(ROOT)[1] == new, out


def test_nothing_is_sent_of_work_that_cannot_be_read(chat):
    e, repo, *_ = chat
    log = len(e.audit_log())
    _the_branch_gone(repo)
    out = _deliver(e)
    assert out["accepted"] is False and out["refused"] and "NOT delivered" in out["error"] and "undecided" not in out, out
    assert len(e.audit_log()) == log and e.graph.get_state(ROOT).name == "EXECUTING"


def _nowhere(repo, tmp_path):
    return str(tmp_path / "never" / "was")


def _no_git(repo, tmp_path):
    (tmp_path / "plain").mkdir()
    return str(tmp_path / "plain")


def _a_file(repo, tmp_path):
    return str(repo / "f.txt")


def _no_commit(repo, tmp_path):
    return "0123456789abcdef"


UNREADABLE = pytest.mark.parametrize("named", [_nowhere, _no_git, _a_file, _no_commit])


@UNREADABLE
def test_a_place_that_cannot_be_read_is_a_refusal_in_work_and_past_it(chat, tmp_path, named):
    e, repo, head, kept, packs = chat
    at = named(repo, tmp_path)
    log = len(e.audit_log())
    out = _deliver(e, place=at)
    assert out["accepted"] is False and out["refused"] and "NOT delivered" in out["error"], out
    assert len(e.audit_log()) == log and e.graph.get_state(ROOT).name == "EXECUTING"
    assert _deliver(e)["accepted"]
    out = _deliver(e, place=at)
    assert out["accepted"] is False and "VALIDATING" in out["error"], out
    _settled(e, head, kept, packs)


@UNREADABLE
def test_a_place_that_cannot_be_read_while_one_is_undecided_is_told_of_that_one(chat, tmp_path, monkeypatch, named):
    e, repo, head, kept, packs = chat
    held = HeldStep(e, lambda sd: sd.signal == Signal.DELIVER, monkeypatch)
    assert _deliver(e)["sent"] is True
    out = _deliver(e, place=named(repo, tmp_path))
    assert out["undecided"] and out["sent"] is False and "DELIVER on this node" in out["why"], out
    held.release()
    _settled(e, head, kept, packs)


def test_a_place_gone_is_the_same_place_after_a_restart_too(chat, tmp_path, monkeypatch):
    e, repo, head, kept, packs = chat
    at = str(tmp_path / "wt")
    _git(repo, "worktree", "add", "-q", "--detach", at, head)
    assert _deliver(e, place=at)["accepted"]
    _git(repo, "worktree", "remove", at)
    monkeypatch.setattr(W, "_TOPS", {})               # …asked afresh, as a restarted server asks
    _stands(_deliver(e, place=at), head)
    _settled(e, head, kept, packs)


def test_a_place_gone_before_its_delivery_is_refused(chat, tmp_path):
    e, repo, head, *_ = chat
    at = str(tmp_path / "wt")
    _git(repo, "worktree", "add", "-q", "--detach", at, head)
    assert W.is_repo_top(at)                          # …this process has asked it already
    _git(repo, "worktree", "remove", at)
    out = _deliver(e, place=at)
    assert out["accepted"] is False and "NOT delivered" in out["error"], out


@pytest.mark.parametrize("stands", [True, False])
def test_the_projects_own_folder_gone_is_no_crash(chat, stands):
    e, repo, head, kept, _ = chat
    if stands:
        assert _deliver(e)["accepted"]
        kept[0].join(60)
    repo.rename(repo.with_name("moved"))
    out = _deliver(e)
    if stands:
        _stands(out, head)
    else:
        assert out["accepted"] is False and "NOT delivered" in out["error"], out


def test_work_unread_past_a_delivery_is_never_sent_with_no_commit(chat, monkeypatch):
    """A FAIL landing between the read and the send admits a DELIVER again: one that read no commit must not land."""
    e, repo, head, *_ = chat
    assert _deliver(e)["accepted"]
    _the_branch_gone(repo)
    real = e.signalled

    def failed_meanwhile(sd, act=None):
        e.send_signal_sync(SignalData(signal=Signal.FAIL, task_id=ROOT, source=AgentId("user"), failed_criteria=("f",),
                                      reason="no"))
        return real(sd, act)
    monkeypatch.setattr(e, "signalled", failed_meanwhile)
    assert _deliver(e)["accepted"] is False
    assert [a.commit for a in e.audit_log(ROOT) if a.signal == Signal.DELIVER and not a.rejected] == [head]


def _opened(e, state):
    """The node taken to `state`, and the move that opens the work from there."""
    sig = lambda s, **kw: TL.TOOLS["signal"](e, "root", s, "user", user_said="their words", **kw)
    if state == "OFFERED":
        e.revise(ROOT, e.graph.get_task(ROOT).spec, AgentId("user"))
        return Signal.ACCEPT, lambda: sig("ACCEPT")
    if state == "BLOCKED":
        assert sig("BLOCK", reason="r")["accepted"]
        return Signal.RESOLVE_BLOCK, lambda: sig("RESOLVE_BLOCK", external=True)
    if state == "CHALLENGED":
        assert sig("CHALLENGE", reason="f is vague")["accepted"]
        return Signal.REJECT_CHALLENGE, lambda: sig("REJECT_CHALLENGE", justification="it stands")
    assert _deliver(e)["accepted"]
    return Signal.FAIL, lambda: sig("FAIL", failed_criteria=["f"], reason="no")


@pytest.mark.parametrize("late", [True, False])
@pytest.mark.parametrize("state", ["OFFERED", "BLOCKED", "CHALLENGED", "VALIDATING"])
def test_work_not_read_is_never_sent_whatever_opens_it_meanwhile(chat, monkeypatch, state, late):
    """The move that opens the work is undecided when the chat DELIVERs: answered "not sent" if it stays so (`late`), or
    read once it lands — never a delivery of no commit."""
    e, repo, head, kept, packs = chat
    opens, send = _opened(e, state)
    assert e.graph.get_state(ROOT).name == state
    if state in ("OFFERED", "VALIDATING"):      # …work past where this taking of it starts
        head = _one_more(repo)
    held, got, waiting = HeldStep(e, lambda sd: sd.signal == opens, monkeypatch), [], threading.Event()
    out = send()
    assert out.get("undecided") and out["sent"], out
    if late:
        out = TL.TOOLS["signal"](
            e, "root", "DELIVER", "user", result="another report", self_validation="PASS")
        assert out["undecided"] and out["sent"] is False and opens.name in out["why"], out
        held.release()
    else:
        monkeypatch.setattr(e, "_answered", lambda act, timeout: waiting.set() or act.ended.wait(60))
        t = threading.Thread(target=lambda: got.append(TL.TOOLS["signal"](
            e, "root", "DELIVER", "user", result="another report", self_validation="PASS")))
        t.start()
        assert waiting.wait(60)

        held.release()
        t.join(60)
        assert not t.is_alive()
    sent = [a for a in e.audit_log(ROOT) if a.signal == Signal.DELIVER and not a.rejected and a.result == "another report"]
    assert all(a.commit for a in sent), "a delivery of no commit"
    if late:
        assert not sent
    else:
        assert got[0]["accepted"] is True and [a.commit for a in sent] == [head], got


@pytest.mark.parametrize("state", ["OFFERED", "BLOCKED", "CHALLENGED"])
def test_a_delivery_out_of_the_work_is_refused_on_the_log(chat, state):
    e, *_ = chat
    _opened(e, state)
    log = len(e.audit_log())
    out = _deliver(e)
    assert out["accepted"] is False and state in out["error"] and out["refused_by"] == "state", out
    assert [(a.signal, a.rejected) for a in e.audit_log()[log:]] == [(Signal.DELIVER, True)]


def test_a_call_that_can_send_nothing_answers_no_other(chat, tmp_path, monkeypatch):
    """A (a place never there) is paused in its own checks; B, good, comes meanwhile."""
    e, repo, head, kept, packs = chat
    real, at_checks, go, entered, got = engine.standing, threading.Event(), threading.Event(), threading.Event(), {}

    def paused(audit, sd):
        if sd.act.barred is not None and not at_checks.is_set():
            at_checks.set()
            assert go.wait(60)
        return real(audit, sd)
    monkeypatch.setattr(engine, "standing", paused)
    call = lambda k, **kw: threading.Thread(target=lambda: got.update({k: _deliver(e, **kw)}))
    a = call("a", place=_nowhere(repo, tmp_path))
    a.start()
    assert at_checks.wait(60)
    enter = e._undecided.enter
    monkeypatch.setattr(e._undecided, "enter", lambda *x: (enter(*x), entered.set())[0])
    b = call("b")
    b.start()
    entered.wait(1)                                   # …B in the list where it could be answered by A, or held at its lock
    go.set()
    a.join(60), b.join(60)
    assert got["a"]["accepted"] is False and "NOT delivered" in got["a"]["error"], got
    assert got["b"]["accepted"] is True, got
    _settled(e, head, kept, packs)


def test_a_row_the_storage_refused_is_no_delivery(chat, monkeypatch):
    e, repo, head, kept, packs = chat
    with monkeypatch.context() as m:
        m.setattr(e._audit._storage, "append_audit", lambda row: 1 / 0)
        out = _deliver(e)
    assert out["undecided"] and "not on the log" in out["why"] and "ACCEPT" in out["why"], out
    again = _deliver(e)
    assert again["accepted"] is False and "already" not in again and "stands on no row" in again["error"], again
    assert not kept and e.delivered(ROOT) is None


def test_an_accept_repeated_once_work_is_committed_is_the_same_accept(chat):
    e = chat[0]
    assert TL.TOOLS["signal"](e, "root", "ACCEPT", "user").get("already"), "its commit is the system's reading, not its word"
