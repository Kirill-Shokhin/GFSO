"""Consented work is taken until the log shows it ended: a change made in a node's repository while the node holds a
consented version — BLOCKED, CHALLENGED after consent, VALIDATING — is attached to its obligation, not recorded as work
past the system; one made before consent, in ESCALATED, or in CANCELLING still is (`past.taken`, §11.2, §11.3,
§12.11, §16.9 #11). Every boundary is a logged move, the clock's TIMEOUT into ESCALATED among them; none is read from a
clock. The witness's advice names only a move the node's logged state admits to its holder (§12.4). Every state is
reached by the engine's own signals, so its log carries them.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta

import pytest

import gfso.past as P
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import AgentId, Signal, SignalData, TaskId
from gfso.roster import default_agents
from gfso.runtime import ProjectRegistry
from tests.engines import old_record
from tests.support import REGISTER, criterion, make_engine
from tests.test_work_past_the_system_is_counted_from_records import OLD, _commit, _git


@pytest.fixture(autouse=True)
def _a_roster_of_its_own(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path / "data"))


def _repo(at):
    at.mkdir()
    _git(at, "init", "-q", "-b", "main")
    _commit(at, "README", when=OLD)
    return at


@pytest.fixture
def repo(tmp_path):
    return _repo(tmp_path / "repo")


def _held(repo, project="p", storage=None):
    """A root its holder performs in this repository's chat (a role of the system's validates it there), offered to
    them, not yet consented."""
    e = make_engine(storage, validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = project
    assert not TL.TOOLS["register_agent"](e, f"val-{project}", "llm-validator", workdir=str(repo)).get("refused")
    old_record(e, "solo", hands=None)
    T.create_task(e, "root", {"description": "write f", "accepted_risks": REGISTER,
                              "criteria": [criterion("f", "f.txt says v1")]})
    e.wait_idle()
    return e


def _signal(e, name, **kw):
    assert (o := TL.TOOLS["signal"](e, "root", name, "user", **kw)).get("accepted"), o
    e.wait_idle()


def _timeout(e):
    """The clock's TIMEOUT on the root's present wait — a logged move, the state's bound or its deadline spent."""
    t = e.graph.get_task(TaskId("root"))
    e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=t.id, visit=(t.state, t.state_entered_at)))
    e.wait_idle()


def _state(e) -> str:
    return e.graph.get_task(TaskId("root")).state.name


def _written(e, repo, n=[0]) -> dict:
    """A console's write to the repository, as its witness reports it."""
    n[0] += 1
    (repo / f"w{n[0]}.txt").write_text("w")
    return P.witness(e, str(repo), "Write", [f"w{n[0]}.txt"], f"k{n[0]}")


def _attached(e, repo):
    assert _written(e, repo) == {} and e.witnessed_writes() == [], e.witnessed_writes()


def _past(e, repo, *say, unsaid=("ACCEPT",)) -> str:
    out = _written(e, repo)["say"]
    assert len(e.witnessed_writes()) == 1
    assert all(w in out for w in say) and not any(w in out for w in unsaid), out
    return out


def _delivered(e, repo):
    """The root taken and its work delivered in this repository, awaiting its verdict."""
    _signal(e, "ACCEPT")
    _commit(repo, "f.txt", "v1\n")
    _signal(e, "DELIVER", result="f.txt", self_validation="PASS", place=str(repo))
    assert _state(e) == "VALIDATING"


def _counted(e) -> list:
    return TL.TOOLS["metrics"](e)["past_the_system"][0]["commits"]


def test_a_change_while_blocked_is_the_obligations(repo):
    e = _held(repo)
    _signal(e, "ACCEPT")
    _signal(e, "BLOCK", reason="the api it calls is down")
    assert _state(e) == "BLOCKED"
    _attached(e, repo)


def test_a_change_while_challenged_after_consent_is_the_obligations(repo):
    e = _held(repo)
    _signal(e, "ACCEPT")
    _signal(e, "CHALLENGE", reason="criterion f names no file encoding")
    assert _state(e) == "CHALLENGED"
    _attached(e, repo)


def test_a_change_while_its_delivery_is_validated_is_the_obligations_until_the_clock_ends_the_wait(repo):
    """Work its executor continues while a delivery is validated reaches a verdict through a new delivery (§11.3); the
    deadline does not cut VALIDATING (§12.2). Its wait ends by a logged move: the clock's TIMEOUT into ESCALATED."""
    e = _held(repo)
    _delivered(e, repo)
    _attached(e, repo)
    _timeout(e)
    assert _state(e) == "ESCALATED"
    _past(e, repo, "is ESCALATED", "the issuer's", "outside its contract")


def test_a_change_before_consent_is_past_the_system_and_the_advice_is_accept(repo):
    e = _held(repo)
    assert _state(e) == "OFFERED"
    _past(e, repo, "ACCEPT root", unsaid=())


def test_a_change_while_challenged_before_consent_is_past_the_system_and_names_no_accept(repo):
    """A CHALLENGE sent from OFFERED is before consent (§11.3); its row admits the issuer's answers alone (§12.4)."""
    e = _held(repo)
    _signal(e, "CHALLENGE", reason="criterion f names no file encoding")
    assert _state(e) == "CHALLENGED"
    _past(e, repo, "before consent", "issuer's answer", unsaid=("ACCEPT", "ESCALATED"))


def test_a_change_in_escalated_is_past_the_system_and_names_no_executor_move(repo):
    """A work state past its deadline is ended by the clock's TIMEOUT into ESCALATED (§12.2), the decision the issuer's."""
    e = _held(repo)
    _signal(e, "ACCEPT")
    _timeout(e)
    assert _state(e) == "ESCALATED"
    _past(e, repo, "is ESCALATED", "the issuer's", "outside its contract")


def test_a_change_in_cancelling_is_past_the_system_and_names_only_confirm_cancel(repo):
    e = _held(repo)
    _signal(e, "ACCEPT")
    _signal(e, "CANCEL", reason="dropped", user_said="не нужно, отмени")
    assert _state(e) == "CANCELLING"
    _past(e, repo, "being cancelled", "CONFIRM_CANCEL", unsaid=("ACCEPT", "ESCALATED"))


def test_a_commit_while_blocked_stays_the_obligations_after_it_ends_and_one_in_escalated_is_counted(repo):
    """The artifact's catch reads the same predicate over the log replayed: the BLOCKED span closed by the clock still
    holds what was made in it; what was made in ESCALATED is past the system."""
    e = _held(repo)
    _signal(e, "ACCEPT")
    _signal(e, "BLOCK", reason="the api it calls is down")
    time.sleep(1.1)                                               # …git's clock is whole seconds
    blocked = _commit(repo, "blocked.txt")
    time.sleep(1.1)
    _timeout(e)
    assert _state(e) == "ESCALATED"
    time.sleep(1.1)
    escalated = _commit(repo, "escalated.txt")
    got = TL.TOOLS["metrics"](e)["past_the_system"][0]
    assert (got["commits"], got["in_work"]) == ([escalated], []), (got, blocked)


def test_work_made_in_escalated_stays_past_the_system_after_a_re_assign_and_a_re_accept(repo):
    """The issuer's re-ASSIGN out of ESCALATED installs a new version; consent to it starts at its ACCEPT (§11.2) and
    takes in nothing made before. CONTROL: a span opened at the version's start, not at its ACCEPT — the commit is the
    obligation's."""
    e = _held(repo)
    _signal(e, "ACCEPT")
    _timeout(e)
    time.sleep(1.1)
    late = _commit(repo, "late.txt")
    assert _counted(e) == [late]
    assert not TL.TOOLS["revise"](e, "root", agent="user", deadline=(datetime.now() + timedelta(hours=1)).isoformat(),
                                  user_said="дай ещё час").get("refused")
    assert _state(e) == "OFFERED" and _counted(e) == [late]
    time.sleep(1.1)
    _signal(e, "ACCEPT")
    assert _counted(e) == [late]


def test_the_advice_reads_the_writers_node_of_this_project_not_a_namesake_in_another(repo, tmp_path, monkeypatch):
    """CONTROL: the advice read off the nodes taken anywhere by id — p's escalated root reads as q's root, taken."""
    e = _held(repo)
    _signal(e, "ACCEPT")
    _timeout(e)
    q = _held(other := _repo(tmp_path / "other"), project="q")
    _signal(q, "ACCEPT")
    monkeypatch.setattr(P, "OPEN", lambda: [e, q])
    assert P.witness(q, str(other), "Write", ["x"], "kq") == {}
    _past(e, repo, "is ESCALATED")


def test_a_project_read_from_disk_holds_its_delivery_awaiting_its_verdict(repo, tmp_path, monkeypatch):
    """A project the server has not opened is read from its record: its consented node in VALIDATING covers its
    holder's write, and its record is not opened. CONTROL: `peek_work`'s nodes read on the work states alone — the
    write is recorded."""
    e, reg = _beside_a_project_on_disk(repo, tmp_path, monkeypatch, _delivered)
    _attached(e, repo)
    assert set(reg._engines) == {"p"}, "q opened to be read"


def test_a_project_read_from_disk_ends_its_span_where_its_log_does(repo, tmp_path, monkeypatch):
    """The disk's log carries every move out of a consented state: q's delivery lapsed into ESCALATED closes its span
    there, from its ACCEPT, the write after it past the system. CONTROL: `peek_work`'s log read on the work states
    alone — no move out of VALIDATING, no span."""
    def _lapsed(q, repo):
        _delivered(q, repo)
        _timeout(q)
        assert _state(q) == "ESCALATED"
    e, _ = _beside_a_project_on_disk(repo, tmp_path, monkeypatch, _lapsed)
    closed = [s for s in P.spans(e, default_agents()) if s.node == "root" and s.until is not None]
    assert len(closed) == 1 and closed[0].since <= closed[0].until, P.spans(e, default_agents())
    _past(e, repo, "ACCEPT root", unsaid=())


def _beside_a_project_on_disk(repo, tmp_path, monkeypatch, then):
    """(p, open, its root offered; the registry) beside q, read from its record on disk, its root taken in the same
    repository and brought by `then`."""
    (data := tmp_path / "data").mkdir(exist_ok=True)
    q = _held(repo, project="q", storage=SqliteStorage(str(data / "q.db")))
    then(q, repo)
    q.stop()
    e = _held(repo)
    monkeypatch.setenv("GFSO_DB_PATH", str(data / "gfso.db"))
    reg = ProjectRegistry()
    reg._engines["p"] = e
    monkeypatch.setattr(P, "OPEN", reg.projects)
    assert str(data / "q.db") in map(str, reg.projects())
    return e, reg


def test_a_challenge_after_consent_is_taken_in_the_advice_not_before_consent(repo, tmp_path):
    """The advice reads consent off the log: a CHALLENGE after ACCEPT is consented work, and a write in another
    repository is told the node is taken, not that it waits before consent. CONTROL: `_then` reading every CHALLENGED
    as before consent — the advice says «before consent»."""
    e = _held(repo)
    _signal(e, "ACCEPT")
    _signal(e, "CHALLENGE", reason="criterion f names no file encoding")
    _past(e, _repo(tmp_path / "other"), "root is taken", unsaid=("ACCEPT", "before consent", "ESCALATED"))
