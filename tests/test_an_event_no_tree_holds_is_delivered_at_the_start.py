"""An event no tree holds is delivered at the start: a node whose every check is in words — «a call with the client was
held», observed at contact (§3.5) — has no commit of its own, and its DELIVER naming the start was refused, its only
lift a commit made for the bar (§12.16 (ii)). It is delivered on its sender's report, `serves=[]` — its change serves
none —, named or not; the system never suggests that report where it sees what may be work past the start, and says
what it sees beside the delivery it admits. A node a command decides anywhere keeps the s21 refusal."""
from __future__ import annotations

import pytest

import gfso.past as PA
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import AgentId, TaskId
from tests.engines import old_record
from tests.support import REGISTER, criterion, make_engine
from tests.test_a_chat_delivery_is_the_tree_it_handed_in import _commit, _git, _repo, _take

HELD = {"name": "held", "description": "the call with the client was held",
        "check": [{"behaviour": "the call was held", "procedure": "ask the person whether the call with the client "
                                                                  "was held and what was agreed"}]}


@pytest.fixture(autouse=True)
def _a_roster_of_its_own(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))


COMMAND = criterion("f", "f.txt says v1")


def _taken(tmp_path, *crit):
    repo = _repo(tmp_path)
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    assert not TL.TOOLS["register_agent"](e, "val-1", "llm-validator", workdir=str(repo)).get("refused")
    old_record(e, "solo", hands=None)
    T.create_task(e, "root", {"description": "hold the call", "accepted_risks": REGISTER, "criteria": list(crit)})
    e.wait_idle()
    _take(e, repo)
    return repo, e


def _deliver(e, **kw) -> dict:
    return TL.TOOLS["signal"](e, "root", "DELIVER", "user", result="the call was held on Monday", self_validation="PASS",
                              **kw)


@pytest.mark.parametrize("by", ["nothing", "path"])
def test_a_clean_event_is_delivered_at_the_start_on_its_senders_report(tmp_path, by):
    """CONTROL: `serves` left out, the start is refused as before — its lift, `serves=[]`, suggested."""
    repo, e = _taken(tmp_path, HELD)
    start = PA.start_of(e, "root")
    named = {"place": str(repo)} if by == "path" else {}
    no = _deliver(e, **named)
    assert not no["accepted"] and "`serves=[]`" in no["error"], no
    out = _deliver(e, serves=[], **named)
    assert out["accepted"] and e.delivered(TaskId("root"))[1] == start == _git(repo, "rev-parse", "HEAD"), out
    assert "may be work" not in out.get("notice", ""), out
    e.stop()


@pytest.mark.parametrize("crit", [
    pytest.param([COMMAND], id="a command decides it"),
    pytest.param([HELD, COMMAND], id="a command decides another criterion"),
    pytest.param([{**HELD, "check": HELD["check"] + COMMAND["check"]}], id="a command checks the same criterion")])
def test_a_command_anywhere_among_the_checks_keeps_the_start_refused(tmp_path, crit):
    """s21: the start validated by a command over the unchanged tree FAILed true work done elsewhere."""
    repo, e = _taken(tmp_path, *crit)
    out = _deliver(e, serves=[], place=str(repo))
    assert not out["accepted"] and "is the commit the work started from" in out["error"], out
    assert "`serves=[]`" not in out["error"] and e.delivered(TaskId("root")) is None, out
    e.stop()


def test_a_words_node_naming_a_change_is_not_read_as_an_event(tmp_path):
    """`serves` naming a criterion says a change serves it: the start is then no report of it."""
    repo, e = _taken(tmp_path, HELD)
    out = _deliver(e, serves=["held"])
    assert not out["accepted"] and e.delivered(TaskId("root")) is None, out
    e.stop()


def test_a_sideways_commit_is_no_event_delivery(tmp_path):
    """A commit that does not descend from the start — an orphan branch's — is another tree, not the start."""
    repo, e = _taken(tmp_path, HELD)
    _git(repo, "switch", "-q", "--orphan", "side")
    (repo / "g.txt").write_text("other\n")
    side = _commit(repo, "g.txt")
    out = _deliver(e, serves=[], place=side)
    assert not out["accepted"] and "does not descend from" in out["error"], out
    out = _deliver(e, place=side)       # …he named his work: the start is never suggested over it (critic, 12-09)
    assert not out["accepted"] and "serves=[]" not in out["error"], out
    e.stop()


def _tracked_edit(repo, tmp_path, start):
    """The person's edit or the sender's — the system cannot tell."""
    (repo / "README").write_text("changed\n")
    return "README", {}


def _a_linked_tree(repo, tmp_path, start, named=True):
    _git(repo, "worktree", "add", "-q", "-b", "side", str(wt := tmp_path / "wt"))
    (wt / "f.txt").write_text("v1\n")
    _commit(wt, "f.txt")
    return f"place={wt}", {"place": str(repo)} if named else {}


def _the_works_branch(repo, tmp_path, start):
    (repo / "f.txt").write_text("v1\n")
    return _commit(repo, "f.txt")[:12], {"place": start}


def _head_on(where):
    def made(repo, tmp_path, start):
        _git(repo, "switch", "-q", *(("--detach", start) if where == "detached" else ("-c", where)))
        (repo / "f.txt").write_text("v1\n")
        return _commit(repo, "f.txt")[:12], {}
    made.head = True
    return made


def _a_stash(repo, tmp_path, start):
    (repo / "README").write_text("changed\n")
    _git(repo, "-c", "user.name=u", "-c", "user.email=u@x", "stash", "-q")
    return "a stash", {}


@pytest.mark.parametrize("work", [
    pytest.param(_tracked_edit, id="tracked files changed"),
    pytest.param(_a_linked_tree, id="a linked tree past the start, the repository named"),
    pytest.param(lambda *a: _a_linked_tree(*a, named=False), id="a linked tree past the start, nothing named"),
    pytest.param(_the_works_branch, id="the work's branch past the start, the start named"),
    pytest.param(_head_on("feature"), id="the HEAD past the start on another branch"),
    pytest.param(_head_on("detached"), id="the HEAD past the start detached"),
    pytest.param(_a_stash, id="a stash")])
def test_work_seen_past_the_start_is_named_never_answered_with_the_event_report(tmp_path, work):
    """No scan sees every work, so none bars the report (§16.9, 8): where the system sees what may be work past the
    start, its plain refusal names it and suggests no `serves=[]`; the report given, the start is delivered and what it
    sees is said beside it. A HEAD past the start withholds the suggestion unnamed: the person's main tree at his commit
    is never offered as the work (p9)."""
    repo, e = _taken(tmp_path, HELD)
    start = PA.start_of(e, "root")
    seen, place = work(repo, tmp_path, start)
    no = _deliver(e, **place)
    assert not no["accepted"] and "`serves=[]`" not in no["error"], no
    assert (seen not in no["error"]) if getattr(work, "head", False) else (seen in no["error"]), no
    out = _deliver(e, serves=[], **place)
    assert out["accepted"] and e.delivered(TaskId("root"))[1] == start, out
    assert "may be work past it" in out["notice"] and seen in out["notice"], out
    e.stop()
