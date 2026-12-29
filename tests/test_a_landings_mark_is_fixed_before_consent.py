"""Whether a node is a landing decides what its delivery is judged by, so its issuer says it before the executor consents to
the version in force, as every field of the packet is fixed there (Inv-1, §12.3): once that consent stands the choice is
refused in every state, naming the revision that opens it. A landing that failed is not unmarked over its FAIL, and no node
becomes a landing under work already consented.

CONTROLS: drop the consent read in `Engine.set_runs` → every consented state takes the choice; read it as a list of states →
the disputes, one before the consent and one after; read any ACCEPT of the node rather than the version's → the revision
lifts nothing; take the store's lock off it → the ACCEPT that lands meanwhile."""
import threading

import pytest

import gfso.engine as E
import gfso.tools as T
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import Signal, SignalData, State, TaskId
from tests.engines import _kid
from tests.landings import LANDING, MARK, Plan, landing, shows
from tests.support import criterion, make_engine

OWN = "its own"


def _plan(tmp_path, mark: str) -> Plan:
    """`root.a` settled, and `LANDING` offered over it with `mark`; its tree broken since."""
    p = Plan(tmp_path, _kid("root.a", ["g"], shows("ka", "a.txt", "alpha")), landing(), mark=mark, a="alpha", l="landed")
    p.settle("root.a")
    p.start = p.commit
    p.tree(a="broken")
    return p


def _sent(p: Plan, signal: str, by: str = "", **said) -> None:
    """`signal` on the landing, by its executor or `by`, taken."""
    out = T.signal(p.e, str(LANDING), signal, by or str(p.e.graph.get_task(LANDING).assignee), **said)
    p.e.wait_idle()
    assert not out.get("error") and not out.get("refused"), out


def _issuer(p: Plan) -> str:
    return str(p.e.graph.issuer_of(LANDING))


def _taken(p):
    _sent(p, "ACCEPT")


def _blocked(p):
    _taken(p)
    _sent(p, "BLOCK", reason="the settled check of root.a stands in the way")


def _disputed(p):
    _taken(p)
    _sent(p, "CHALLENGE", reason="l.txt is not this node's to write")


def _dispute_rejected(p):
    _disputed(p)
    _sent(p, "REJECT_CHALLENGE", _issuer(p), justification="it is: the criterion names it")


def _delivered(p):
    _taken(p)
    _sent(p, "DELIVER", result="done", _recorded=p.commit)


def _failed(p):
    _delivered(p)
    _sent(p, "FAIL", _issuer(p), failed_criteria=["lands"])


def _blocked_after_the_fail(p):
    _failed(p)
    _sent(p, "BLOCK", reason="the settled check of root.a stands in the way")


def _lapsed(p):
    _taken(p)
    t = p.e.graph.get_task(LANDING)
    p.e.send_signal_sync(SignalData(signal=Signal.TIMEOUT, task_id=LANDING, visit=(t.state, t.state_entered_at)))


def _settled(p):
    p.tree(a="alpha")
    p.settle(str(LANDING))


CONSENTED = {State.EXECUTING: (_taken, _dispute_rejected), State.BLOCKED: (_blocked, _blocked_after_the_fail),
             State.CHALLENGED: (_disputed,), State.VALIDATING: (_delivered,), State.REWORKING: (_failed,),
             State.ESCALATED: (_lapsed,), State.DONE: (_settled,)}


@pytest.mark.parametrize("mark", [MARK, ""], ids=["a landing", "no landing"])
@pytest.mark.parametrize("state, way", [(s, w) for s, ways in CONSENTED.items() for w in ways],
                         ids=lambda x: getattr(x, "__name__", getattr(x, "name", "")).strip("_"))
def test_once_the_version_is_consented_the_choice_waits_for_its_revision(tmp_path, state, way, mark):
    p, other = _plan(tmp_path, mark), OWN if mark else MARK
    way(p)
    assert p.e.graph.get_state(LANDING) == state
    before = p.e.lands(LANDING)
    out = p.mark(other)
    assert out.get("refused") and "consented" in out["error"] and "`revise`" in out["error"], out
    assert p.e.lands(LANDING) is before is bool(mark)
    T.TOOLS["revise"](p.e, str(LANDING), {"description": "the landing", "criteria": [shows("lands", "l.txt", "landed")],
                                          "accepted_risks": [], "scope": []}, agent=_issuer(p))
    p.e.wait_idle()
    assert p.e.graph.get_state(LANDING) == State.OFFERED, "the lift the refusal names does not re-offer the node"
    assert p.e.lands(LANDING) is before, "a revision alone moved the mark"
    assert not p.mark(other).get("refused")
    assert p.e.lands(LANDING) is not before
    _sent(p, "ACCEPT")
    assert p.mark(MARK if mark else OWN).get("refused"), "the new version's consent fixes nothing"


def test_before_the_consent_the_choice_is_the_issuers_and_a_dispute_does_not_close_it(tmp_path):
    p = _plan(tmp_path, "")
    assert not p.mark().get("refused") and not p.mark(OWN).get("refused")
    _sent(p, "CHALLENGE", reason="l.txt is not this node's to write")
    assert p.e.graph.get_state(LANDING) == State.CHALLENGED and not p.mark().get("refused")
    _sent(p, "REJECT_CHALLENGE", _issuer(p), justification="it is: the criterion names it")
    assert p.e.graph.get_state(LANDING) == State.OFFERED and not p.mark(OWN).get("refused")
    assert not p.mark().get("refused") and p.validated(LANDING) == "fail"


def test_a_landing_that_failed_is_not_unmarked_on_its_way_through_a_block(tmp_path):
    p = _plan(tmp_path, MARK)
    assert p.validated(LANDING) == "fail" and p.mark(OWN).get("refused")
    _sent(p, "BLOCK", reason="the settled check of root.a stands in the way")
    assert p.mark(OWN).get("refused")
    _sent(p, "RESOLVE_BLOCK", _issuer(p), reason="go on")
    assert p.mark(OWN).get("refused")
    assert p.validated(LANDING) == "fail" and "root.a/ka#" in p.entry()["evidence"]


def test_no_consent_lands_between_the_reading_of_the_log_and_the_choice(tmp_path, monkeypatch):
    e, was, free = make_engine(SqliteStorage(str(tmp_path / "t.db"))), E.consented_on_current_version, []
    e.start()
    T.create_task(e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]})
    e.wait_idle()

    def read(entries):
        """The reading, and whether another thread could write to the store right after it."""
        def tries():
            """One try at the store's lock."""
            if (got := e._storage.one_write._lock.acquire(False)):
                e._storage.one_write._lock.release()
            free.append(got)
        (t := threading.Thread(target=tries)).start()
        t.join()
        return was(entries)
    monkeypatch.setattr(E, "consented_on_current_version", read)
    e.set_runs(TaskId("root"), MARK, e.graph.issuer_of(TaskId("root")))
    assert e.lands(TaskId("root")) and free == [False]
    e.stop()
