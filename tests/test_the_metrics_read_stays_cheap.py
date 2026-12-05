"""`/api/metrics` costs what the graph and its log hold: on the development graph (940 nodes, 3903 log entries) it took
6–16 s by the machine's load, because every span and every delivery of the log asked git anew which repository its path stands in — over 200 git
processes for one directory — and each metric read and folded the whole log again. Read here over a generated graph of
that one's shape, its work in two repositories, one named by nearly every leaf and one by a few: what is counted is git processes and
SQL statements at two sizes; the computing time has the contract's bound of a second."""
import json
import math
import os
import subprocess
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import gfso.past as P
from gfso.adapters import git as G
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.api.server import create_app
from gfso.core.graph import metrics as M
from gfso.core.graph.model import root_issuer_key
from gfso.core.types import AgentId, DoneReason, Spec, State, Task, TaskId
from tests.support import make_engine

PERSON = "user"
ROOT = datetime(2026, 11, 20)
#: how many kinds of log the leaves have, by a leaf's number (`_log`)
CASES = 8


def _log(i: int, at: datetime, place: str) -> tuple[list, State]:
    """The log of the node `n{i}` as its case asks: (its signals, the state it stands in)."""
    case = i % CASES
    steps = [("ASSIGN", None, "OFFERED"), ("ACCEPT", "OFFERED", "EXECUTING"), ("DELIVER", "EXECUTING", "VALIDATING")]
    if case == 1:                                # challenged, refused: off q_T's count
        steps = [steps[0], ("CHALLENGE", "OFFERED", "CHALLENGED"), ("REJECT_CHALLENGE", "CHALLENGED", "OFFERED"), *steps[1:]]
    if case == 2:                                # challenged and answered by a revision: counted
        steps = [steps[0], ("CHALLENGE", "OFFERED", "CHALLENGED"), ("ACCEPT_CHALLENGE", "CHALLENGED", "OFFERED"), *steps[1:]]
    if case == 3:                                # failed once
        steps += [("FAIL", "VALIDATING", "REWORKING"), ("DELIVER", "REWORKING", "VALIDATING")]
    if case in (0, 1, 2, 3, 4):
        steps.append(("PASS", "VALIDATING", "DONE"))
    state = State.DONE if case in (0, 1, 2, 3, 4) else State.VALIDATING
    rows = [{"ts": (at + timedelta(seconds=k)).isoformat(), "task_id": f"n{i}", "signal": s, "old_state": o,
             "new_state": n, "source": PERSON,
             **({"repository": place} if s in ("ACCEPT", "DELIVER") else {})}
            for k, (s, o, n) in enumerate(steps)]
    rows.append({**rows[-1], "signal": "PASS", "rejected": True, "error": "refused", "new_state": None})
    return rows, state


@pytest.fixture
def places(tmp_path):
    """Two repositories: the work's and a second one."""
    out = []
    for name in ("one", "two"):
        r = tmp_path / name
        r.mkdir()
        git = lambda *a: subprocess.run(["git", "-C", str(r), "-c", "user.name=u", "-c", "user.email=u@x", *a],
                                        check=True, capture_output=True)
        git("init", "-q", "-b", "main")
        (r / "f").write_text("x\n")
        git("add", "f")
        git("commit", "-q", "-m", "start")
        out.append(str(r))
    return out


@pytest.fixture(autouse=True)
def _its_own_roster(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path / "data"))
    P._READ.clear()


def _engine(tmp_path, places, kids: int):
    """A project of `1 + parents + kids` nodes: a root, one parent for each 9 leaves, its leaves; every leaf's log by
    its case, every parent failed or passed once its leaves had."""
    store = SqliteStorage(str(tmp_path / f"g{kids}.db"))
    node = lambda i, parent, state, **kw: store.save_task(Task(
        TaskId(i), Spec(f"the work of {i}", (), name=i), state=state, parent_id=parent and TaskId(parent),
        assignee=AgentId(PERSON), done_reason=DoneReason.PASS if state is State.DONE else None,
        created_at=ROOT, state_entered_at=ROOT, **kw))
    node("root", None, State.EXECUTING)
    store.append_audit({"ts": ROOT.isoformat(), "task_id": "root", "signal": "ASSIGN", "new_state": "OFFERED",
                        "source": PERSON})
    parents = kids // 9
    for p in range(parents):
        failed = p % 3 == 0
        node(f"p{p}", "root", State.EXECUTING)
        for k in range(9):
            i = p * 9 + k
            rows, state = _log(i, ROOT + timedelta(seconds=10 * i), places[i % 100 == 7])
            node(f"n{i}", f"p{p}", state, was_challenged=i % CASES in (1, 2))
            for r in rows:
                store.append_audit(r)
        # …its own verdict at a moment when only a part of its leaves stood passed: out of q_D's population
        store.append_audit({"ts": (ROOT + timedelta(days=9)).isoformat(), "task_id": f"p{p}",
                            "signal": "FAIL" if failed else "PASS", "old_state": "VALIDATING",
                            "new_state": "REWORKING" if failed else "DONE", "source": PERSON})
    store.store_setting(root_issuer_key(TaskId("root")), PERSON)
    store.store_setting(f"{M.LATER_FAIL}n0", json.dumps([{"at": "2026-11-21"}]))
    e = make_engine(store)
    e.project_name = f"g{kids}"
    return e, parents


def _read(e, monkeypatch):
    """(the answer, the SQL statements, the git calls) of one `/api/metrics` right after a write: nothing kept, the
    cost a person's page pays after each move."""
    e.graph.store_setting("a-write", str(time.time()))
    P._READ.clear()
    ran, gits = [], []
    run = G.run
    with monkeypatch.context() as m:
        m.setattr(G, "run", lambda *a, **k: gits.append(a) or run(*a, **k))
        e.graph._storage._conn.set_trace_callback(ran.append)
        try:
            r = TestClient(create_app(e)).get("/api/metrics")
        finally:
            e.graph._storage._conn.set_trace_callback(None)
    assert r.status_code == 200, r.text
    return r.json(), ran, gits


def test_the_git_processes_and_the_reads_of_the_log_do_not_grow_with_the_graph(tmp_path, places, monkeypatch):
    asked, gits, logs = {}, {}, {}
    for kids in (90, 810):
        e, _ = _engine(tmp_path, places, kids)
        _answer, ran, calls = _read(e, monkeypatch)
        asked[kids], gits[kids] = sum("--git-common-dir" in c for c in calls), len(calls)
        logs[kids] = sum("FROM audit_log" in s for s in ran)
    assert asked == {90: 0, 810: 0}                                 # …which repository a path is in: its own files say
    assert gits[810] <= gits[90], gits
    assert logs[90] == logs[810] <= 2, logs                         # …the metrics' fold, the edges' declarations


def test_the_statements_grow_no_faster_than_the_graph_and_its_log(tmp_path, places, monkeypatch):
    ran = {}
    for kids in (90, 810):
        e, _ = _engine(tmp_path, places, kids)
        ran[kids] = len(_read(e, monkeypatch)[1])
    assert ran[810] <= 10 * ran[90] and ran[810] <= 2 * 810, ran    # …9 times the nodes, and their log with them


def test_the_answer_is_what_the_log_says(tmp_path, places, monkeypatch):
    e, parents = _engine(tmp_path, places, 810)
    got = _read(e, monkeypatch)[0]
    n, total = 810, 1 + parents + 810
    counted = [f"n{i}" for i in range(n) if i % CASES == 2]
    assert got["q_T"] == 1 - len(counted) / total
    assert got["q_T_from"]["counted_against"] == counted
    # …q_V: the nodes with an admitted PASS — leaves of the first five cases, the parents that PASSed
    passed = {f"n{i}" for i in range(n) if i % CASES < 5} | {f"p{p}" for p in range(parents) if p % 3}
    assert math.isclose(got["q_V"], 1 - 1 / len(passed))
    assert got["q_V_from"] == {"passes": len(passed), "later_found_wrong": ["n0"]}
    assert got["q_D"] is None and got["q_Dep"] is None and got["false_fail_share"] is None and got["q_Del"] == 1.0
    assert [x["repository"] for x in got["past_the_system"]]        # …its repositories are read


def test_q_d_reads_the_moment_off_the_one_fold(tmp_path, places, monkeypatch):
    """A whole that failed while all its parts stood passed, and one that passed so: one of two in the population."""
    store = SqliteStorage(str(tmp_path / "d.db"))
    for i, parent, state in (("root", None, State.EXECUTING), ("a", "root", State.EXECUTING), ("a1", "a", State.DONE),
                             ("b", "root", State.DONE), ("b1", "b", State.DONE)):
        store.save_task(Task(TaskId(i), Spec(i, (), name=i), state=state, parent_id=parent and TaskId(parent),
                             assignee=AgentId(PERSON), done_reason=DoneReason.PASS if state is State.DONE else None,
                             created_at=ROOT, state_entered_at=ROOT))
    for k, (i, s, new) in enumerate([("a1", "PASS", "DONE"), ("a", "FAIL", "REWORKING"), ("b1", "PASS", "DONE"),
                                     ("b", "PASS", "DONE")]):
        store.append_audit({"ts": (ROOT + timedelta(seconds=k)).isoformat(), "task_id": i, "signal": s,
                            "old_state": "VALIDATING", "new_state": new, "source": PERSON})
    store.store_setting(root_issuer_key(TaskId("root")), PERSON)
    assert _read(make_engine(store), monkeypatch)[0]["q_D"] == 0.5


def test_what_is_kept_goes_when_a_signal_is_logged(tmp_path, places, monkeypatch):
    """A PASS appended to the log, and nothing else written, between two reads is in the second."""
    e, _ = _engine(tmp_path, places, 90)
    client = TestClient(create_app(e))
    first = client.get("/api/metrics").json()
    assert "n5" not in [t.id for t in M.pass_recorded(e.graph)]      # …a delivery no verdict answered
    e.graph._storage.append_audit({"ts": (ROOT + timedelta(days=10)).isoformat(), "task_id": "n5", "signal": "PASS",
                                   "old_state": "VALIDATING", "new_state": "DONE", "source": PERSON})
    second = client.get("/api/metrics").json()
    assert second["q_V_from"]["passes"] == first["q_V_from"]["passes"] + 1


def test_the_read_of_900_nodes_answers_in_under_a_second(tmp_path, places, monkeypatch):
    """By the processor time of the read: on the clock it waits for whoever else runs, and the suite runs sixteen wide."""
    e, _ = _engine(tmp_path, places, 810)
    client = TestClient(create_app(e))
    best = 99.0
    for i in range(3):
        e.graph.store_setting("a-write", str(i))
        t = time.process_time()
        assert client.get("/api/metrics").status_code == 200
        if (best := min(best, time.process_time() - t)) > 5:
            break                                                    # …a read of seconds says enough once
    assert best < 1, f"{best:.2f} s"


def _unread(e):
    """No reading kept of any repository, in this server's memory or in the store: a reading is made anew."""
    P._READ.clear()
    for k in json.loads(e.graph.setting(P.READ_IN, readings=True)):
        e.graph.store_setting(P.READING + k, "{}", readings=True)


def _gits(monkeypatch):
    """The git calls made from here on, as they are made."""
    ran, run = [], G.run
    monkeypatch.setattr(G, "run", lambda *a, **k: ran.append(a[1:]) or run(*a, **k))
    return ran


def test_a_node_taken_or_delivered_asks_git_for_its_refs_alone(tmp_path, places, monkeypatch):
    """A move of the graph changes no repository: a read of it after the move asks each repository for its refs, once,
    and answers what a server that kept nothing answers. CONTROL: what git says kept under the spans — six processes
    a repository after every ACCEPT."""
    e, _ = _engine(tmp_path, places, 90)
    client = TestClient(create_app(e))
    client.get("/api/metrics")
    client.get("/api/metrics")                  # …the second writes nothing, its record of the places being the first's
    for i, (was, sig, new) in enumerate([("OFFERED", "ACCEPT", "EXECUTING"), ("EXECUTING", "DELIVER", "VALIDATING")]):
        e._audit.record(e._audit._from_row({
            "ts": (datetime.now() + timedelta(seconds=i)).isoformat(), "task_id": "n5", "signal": sig, "old_state": was,
            "new_state": new, "source": PERSON, "repository": places[0]}))
        with monkeypatch.context() as m:
            ran = _gits(m)
            got = client.get("/api/metrics").json()
        assert [a[0] for a in ran] == ["rev-parse"] * 2 and all("--all" in a for a in ran), ran
        P._READ.clear()
        assert client.get("/api/metrics").json()["past_the_system"] == got["past_the_system"]


def test_a_commit_is_read_without_walking_the_history_again(tmp_path, places, monkeypatch):
    """A commit made by hand past the system is in the next read, and one dated before the project, brought in by a
    reset, is carried: the walk over every reflog runs once a server."""
    e, _ = _engine(tmp_path, places, 90)
    client = TestClient(create_app(e))
    git = lambda *a, **env: subprocess.run(["git", "-C", places[0], "-c", "user.name=u", "-c", "user.email=u@x", *a],
                                           check=True, capture_output=True, text=True, env={**os.environ, **env}).stdout.strip()
    client.get("/api/metrics")
    with monkeypatch.context() as m:
        ran = _gits(m)
        for name, when in (("new", None), ("old", "2020-01-01T00:00:00")):
            (Path(places[0]) / name).write_text(name)
            git("add", name)
            git("commit", "-q", "-m", name, **({"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when} if when else {}))
            client.get("/api/metrics")
        walked = [a for a in ran if a[0] == "rev-list"]
        kept = client.get("/api/metrics").json()["past_the_system"]
        P._READ.clear()                              # …and the server after this one goes on from its record
        (Path(places[0]) / "newer").write_text("newer")
        git("add", "newer")
        git("commit", "-q", "-m", "newer")
        kept = client.get("/api/metrics").json()["past_the_system"]
        walked += [a for a in ran if a[0] == "rev-list"]
    _unread(e)
    for k in json.loads(e.graph.setting(P.READ_IN, readings=True)):
        e.graph.store_setting(P.WALKED + k, "null", readings=True)
    assert client.get("/api/metrics").json()["past_the_system"] == kept
    assert walked and not any("--reflog" in a for a in walked), walked


def test_a_server_started_over_the_store_asks_git_for_the_refs_alone(tmp_path, places, monkeypatch):
    """What a reading was made over is the store's, and so is the reading: a server started over it, the refs and the
    records where they were, asks git for each repository's refs alone. Kept in its memory only, a server's first read
    walked every reflog and every carrier again — 3.3 s of the page's first metrics (measured 2026-12-05). A moved ref
    reads anew (`test_a_commit_is_read_without_walking_the_history_again`)."""
    e, _ = _engine(tmp_path, places, 90)
    client = TestClient(create_app(e))
    first = client.get("/api/metrics").json()["past_the_system"]
    P._READ.clear()                                         # …a server started anew
    with monkeypatch.context() as m:
        ran = _gits(m)
        assert client.get("/api/metrics").json()["past_the_system"] == first
    assert first and [a[0] for a in ran] == ["rev-parse"] * len(first), ran


def test_a_reading_reads_the_spans_as_often_whatever_the_commits_it_places(tmp_path, places, monkeypatch):
    """Each commit of the window is placed in time against the nodes taken there: asked of every span per commit, a
    metrics read after each move took 0.23 s on the development graph (measured 2026-12-05). The spans are read as often
    for 30 commits as for 3, each one made while nodes are taken placed in their work."""
    e, _ = _engine(tmp_path, places, 90)
    client = TestClient(create_app(e))
    git = lambda *a: subprocess.run(["git", "-C", places[0], "-c", "user.name=u", "-c", "user.email=u@x", *a],
                                    check=True, capture_output=True)
    read, since = [], P.Span.since
    monkeypatch.setattr(P.Span, "since", property(lambda s: read.append(1) or since.__get__(s)))
    reads = {}
    for n in (3, 30):
        for i in range(n):
            (Path(places[0]) / f"f{n}.{i}").write_text("x")
            git("add", ".")
            git("commit", "-q", "-m", f"{n}.{i}")
        del read[:]
        got = client.get("/api/metrics").json()["past_the_system"]
        reads[n] = len(read)
    assert reads[30] < 2 * reads[3], reads
    assert len(next(x["in_work"] for x in got if x["repository"] == places[0])) == 1 + 3 + 30   # …its first commit too


def test_the_spans_asked_at_once_answer_as_each_span_asked_alone():
    """`_Taken` says of every second what `at_work` says: whether a span held it, and whether one still taken did."""
    spans = [P.Span("k", f"n{i}", a, b, None) for i, (a, b) in enumerate(
        [(10, 20), (15, 30), (30, 40), (42, 42), (50, None), (45, 47), (60, 70), (80, None)])]
    at = P._Taken(spans)
    for t in range(100):
        alone = P.at_work(spans, "k", t)
        assert (at(t), t >= at.still_since) == (bool(alone), any(s.until is None for s in alone)), t


def test_the_reading_stays_true_after_a_commit_and_after_refs_moved_while_no_server_ran(tmp_path, places, monkeypatch):
    """A reading kept — in memory, or in the store for the next server — answers only for the refs and records it was
    made over: a commit made while the server runs, and one made while none ran, between two servers over one store,
    are each in the next read, which answers as a reading made from nothing does."""
    e, _ = _engine(tmp_path, places, 90)
    git = lambda *a: subprocess.run(["git", "-C", places[0], "-c", "user.name=u", "-c", "user.email=u@x", *a],
                                    check=True, capture_output=True, text=True).stdout.strip()
    work = lambda got: next(x["in_work"] for x in got if x["repository"] == places[0])

    def commit(name):
        (Path(places[0]) / name).write_text(name)
        git("add", name)
        git("commit", "-q", "-m", name)
        return git("rev-parse", "HEAD")
    client = TestClient(create_app(e))
    client.get("/api/metrics")
    up = commit("while-up")
    assert up in work(client.get("/api/metrics").json()["past_the_system"])
    P._READ.clear()                                         # …the server stopped; its store stays
    down = commit("while-down")
    second = make_engine(SqliteStorage(str(tmp_path / "g90.db")))
    second.project_name = e.project_name
    got = TestClient(create_app(second)).get("/api/metrics").json()["past_the_system"]
    assert {up, down} <= set(work(got))
    _unread(second)
    assert TestClient(create_app(second)).get("/api/metrics").json()["past_the_system"] == got


def test_readers_at_once_read_git_once(tmp_path, places, monkeypatch):
    """CONTROL: no lock over a reading — every reader that came before the first's answer asked git the whole of it."""
    e, _ = _engine(tmp_path, places, 90)
    alone = _gits(monkeypatch)
    past = lambda: P.past_the_system(e, P.AgentRegistry(P.agents_path()))
    past()
    once = len([a for a in alone if a[:2] == ("log", "-g")])
    _unread(e)
    del alone[:]
    threads = [threading.Thread(target=past) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len([a for a in alone if a[:2] == ("log", "-g")]) == once
