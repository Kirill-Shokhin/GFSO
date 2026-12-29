"""What crosses a session's pipe is whole and its own: each line parses, with the paths in it as its container sees them
and none of the host's; an earlier call that failed changes nothing of a later move; a fault of the system's stays on the
system's record; and a delivery's tree is its commit's.

CONTROLS: map the JSON line instead of its strings (`execution.put`) → a path ends in the escape after it; dump an
answer before its strings are mapped (`_Pipe._decided`) → a doubled path crosses as the host's; keep an act past its call
(`SessionCalls._answer`) → a failed move stays unknown; answer a fault in its own words (`SessionCalls.__call__`) → the
host's file is read; let a place's ValueError out as it is (`SessionPlace.__call__`) → it reads as a refusal; read HEAD
again for the tree or the carry (`W.commit_all`), or for the parts (`W.contains`) → the later commit's."""
from __future__ import annotations

import io
import json
import threading
from datetime import datetime
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pytest

import gfso.adapters.execution as E
import gfso.reports as R
import gfso.sessions as S
import gfso.tools as T
from gfso.adapters import worktrees as W
from gfso.adapters.llm import headless as H
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import PlaceUnavailable, Signal, State, TaskId
from gfso.delegate import Dispatcher
from gfso.engine.audit import AuditEntry, AuditLog
from gfso.workspaces import standing, still_unjoined
from tests.cli_stand import DELIVER, git, moves, project
from tests.support import LIMIT

ROOT = TaskId("root")
HOST = "C:\\Users\\u\\work"
LOST = f"{HOST}\\lost.db"


class _Lines(io.StringIO):
    """A child's stdin, its lines kept past its close."""
    def __init__(self):
        super().__init__()
        self.ended = threading.Event()

    def close(self):
        self.ended.set()


@pytest.fixture
def contained(tmp_path, monkeypatch):
    """(a container's execution over a Windows base, a call in it)."""
    monkeypatch.setattr(E, "_real", PureWindowsPath)
    monkeypatch.setattr(E, "_places", lambda b: PureWindowsPath(r"C:\Users\u\.gfso\data\places\h"))
    x = E.ContainerExecution("e3-linux", "i", None, str(tmp_path / "state"), HOST + "\\base", "p")
    return x, E._Call(SimpleNamespace(stdin=_Lines(), stdout=None, stderr=None, pid=1, text_mode=True), x, "c")


def _read(call) -> list:
    """What the child read, each line as JSON."""
    return [json.loads(line) for line in call.client.stdin.getvalue().splitlines()]


def test_a_path_in_a_line_of_json_ends_where_its_string_says(contained):
    x, call = contained
    p = HOST + "\\base\\a"
    said = {p: f"work in {p}\nthen \"{p}\" and {p}\\n and {json.dumps(p)}", "list": [p, 1, None, True, 1.5], "sibling": HOST + "\\baseé"}
    E.put(x, call, said)
    i = "/gfso-place/base/a"
    assert _read(call) == [{i: f"work in {i}\nthen \"{i}\" and {i}/n and \"{i}\"", "list": [i, 1, None, True, 1.5],
                            "sibling": HOST + "\\baseé"}]
    # …and what is read back parses, its paths the host's
    back = x.to_outside(json.dumps({"cwd": i, "t": f"\n{i}\n\"{i}\""}))
    assert json.loads(back) == {"cwd": "C:/Users/u/work/base/a", "t": "\nC:/Users/u/work/base/a\n\"C:/Users/u/work/base/a\""}


def test_a_sessions_prompt_and_its_answers_hold_no_path_of_the_host(contained):
    x, call = contained
    p = HOST + "\\base\\a"
    out = {"accepted": False, "error": f"{[p]}\nin {p}\n\"{p}\""}
    serves = type("Serves", (), {"distrust": None, "__call__": lambda self, *a: dict(out)})()
    pipe = H._Pipe(x, call, serves, f"Your working directory: {p}\nGo.", lambda: None, lambda: None)
    pipe._decided(lambda o: pipe.send({"response": o}), "signal", {}, ())
    pipe.send(None)
    assert call.client.stdin.ended.wait(LIMIT)
    prompt, answer = _read(call)
    i = "/gfso-place/base/a"
    assert prompt["message"]["content"] == f"Your working directory: {i}\nGo."
    text = json.loads(answer["response"]["content"][0]["text"])["error"]
    assert "Users" not in call.client.stdin.getvalue() and text.endswith(f"\nin {i}\n\"{i}\""), text


def test_a_text_fed_whole_is_mapped_as_text(contained):
    x, call = contained
    H._fed(call, f"in {HOST}\\base\\a now")
    assert call.client.stdin.getvalue() == "in /gfso-place/base/a now"


def _calls(tmp_path, parent=False):
    e, agents, base = project(tmp_path, parent=parent)
    tid = TaskId("root.a" if parent else "root")
    task = e.graph.get_task(tid)
    _, left, ws = S._enter_workspace(e, agents, task, [task])
    return e, tid, ws, R.SessionCalls(R.SessionPlace(e, tid, "exec-1", ws, S.generation_of_task(task),
                                                     left))


def _raising(text, kind=RuntimeError):
    def no(*a, **k):
        raise kind(text)
    return no


@pytest.mark.parametrize("first", ["mistyped", "the place raised"])
@pytest.mark.parametrize("word, ends", [("PASS", State.DONE), ("FAIL", State.VALIDATING)])
def test_a_call_that_moved_nothing_leaves_the_self_check_to_the_move(tmp_path, monkeypatch, first, word, ends):
    e, tid, ws, calls = _calls(tmp_path, parent=True)
    other = "FAIL" if word == "PASS" else "PASS"
    if first == "mistyped":
        assert not calls("signal", {**DELIVER, "self_validation": other, "result": ["no text"]})["accepted"]
    else:
        with monkeypatch.context() as m:
            m.setattr(W, "commit_all", _raising("no"))
            assert not calls("signal", {**DELIVER, "self_validation": other})["accepted"]
    assert all(a.known.is_set() for a, _ in calls._acts), "a call that ended leaves its move unknown"
    assert calls("signal", {**DELIVER, "self_validation": word})["accepted"]
    assert moves(e, str(tid))[0].self_validation == word
    assert calls.over()
    calls.settle(lambda s: None, False)
    e.wait_idle()
    assert e.graph.get_state(tid) == ends and not R.unread.marks(e.graph)
    e.stop()


def test_a_fault_is_told_in_one_sentence_and_kept_whole_on_the_record(tmp_path, monkeypatch):
    e, _, _, calls = _calls(tmp_path)
    for kind in (RuntimeError, ValueError, KeyError, TypeError, OSError):
        with monkeypatch.context() as m:
            m.setattr(W, "commit_all", _raising(f"{LOST} is gone", kind))
            assert calls("signal", dict(DELIVER)) == {"accepted": False, "error": R.FAULT}, kind
        assert "lost.db" in calls.failed and kind.__name__ in calls.failed and calls.refused == R.FAULT
    with monkeypatch.context() as m:
        m.setattr(e, "tech_report", _raising(LOST))
        assert calls("tech_report", {"text": "x"}) == {"accepted": False, "error": R.FAULT}
    with monkeypatch.context() as m:
        m.setattr(W, "commit_all", lambda *a, **k: (_ for _ in ()).throw(PlaceUnavailable("a place", LOST)))
        assert calls("signal", dict(DELIVER)) == {"accepted": False, "error": R.FAULT}
    out = calls("signal", {**DELIVER, "self_validation": "all green"})
    assert not out["accepted"] and "PASS" in out["error"], "a rule's own words still cross"
    e.stop()


def test_a_place_that_could_not_be_taken_back_is_a_fault_unless_it_is_too_large(tmp_path, monkeypatch):
    e, _, _, calls = _calls(tmp_path)
    monkeypatch.setattr(W, "is_clone", lambda *a, **k: True)
    with monkeypatch.context() as m:
        m.setattr(W, "carry", _raising(LOST, OSError))
        assert calls("signal", dict(DELIVER)) == {"accepted": False, "error": R.FAULT}
    monkeypatch.setattr(W, "carry", _raising("it passes 512 MiB: not carried", W.TooLarge))
    assert "passes 512 MiB" in calls("signal", dict(DELIVER))["error"]
    e.stop()


def _moved_on(monkeypatch, place):
    """The session commits once more in `place` right after the system first read what stands there."""
    place, real, done = Path(place), W.git, []

    def git_(at, *a, **k):
        r = real(at, *a, **k)
        if a[0] == "rev-parse" and a[1] in ("HEAD", "HEAD^{tree}") and str(at) == str(place) and not done:
            done.append(1)
            (place / "later.txt").write_text("later\n")
            git(place, "add", "-A")
            git(place, "commit", "-q", "-m", "later")
        return r
    monkeypatch.setattr(W, "git", git_)
    return done


def _tree(at, commit):
    return git(at, "rev-parse", f"{commit}^{{tree}}")


def test_a_delivery_records_one_commit_and_its_tree(tmp_path, monkeypatch):
    e, _, ws, calls = _calls(tmp_path)
    done = _moved_on(monkeypatch, ws[1])
    assert calls("signal", dict(DELIVER))["accepted"] and done
    row = moves(e)[0]
    assert row.artifact == _tree(ws[1], row.commit)
    assert "later.txt" not in git(ws[1], "ls-tree", "--name-only", row.commit)
    e.stop()


def test_a_carried_delivery_is_the_commit_that_was_recorded(tmp_path, monkeypatch):
    e, _, ws, _ = _calls(tmp_path)
    carried = []
    monkeypatch.setattr(W, "is_clone", lambda *a, **k: True)
    monkeypatch.setattr(W, "carry", lambda base, src, dst, rev, ex: carried.append(rev) or rev)
    monkeypatch.setattr(W, "_name", lambda *a: None)
    _moved_on(monkeypatch, ws[1])
    tree, commit = W.commit_all(ws[0], ws[1], "m", "exec-1", branch=ws[2])
    assert carried == [commit] and tree == _tree(ws[1], commit)
    e.stop()


@pytest.mark.parametrize("stands", ["committed", "uncommitted"])
def test_a_reader_of_a_place_as_it_stands_reads_one_commit(tmp_path, monkeypatch, stands):
    e, _, ws, _ = _calls(tmp_path)
    if stands == "uncommitted":
        (Path(ws[1]) / "left.txt").write_text("left\n")
    done = _moved_on(monkeypatch, ws[1])
    tree, commit, _ = standing(e, "root", str(ws[1]))
    assert done and tree == _tree(ws[1], commit)
    e.stop()


def test_the_parts_are_looked_for_in_the_commit_that_is_delivered(tmp_path, monkeypatch):
    """The later commit merges the part; the one delivered does not."""
    e, _, ws, _ = _calls(tmp_path)
    git(ws[1], "commit", "-q", "--allow-empty", "-m", "a part's")
    part = git(ws[1], "rev-parse", "HEAD")
    before = git(ws[1], "rev-parse", "HEAD~1")
    task = e.graph.get_task(ROOT)
    monkeypatch.setattr("gfso.workspaces.parts_of", lambda *a: ({"root.b": SimpleNamespace(state=State.DONE)}, set()))
    left = [("root.b", "gfso/p/b", "conflict", part)]
    assert still_unjoined(e, ws, task.id, left, before, None) == ["root.b"]
    assert still_unjoined(e, ws, task.id, left, part, None) == []
    e.stop()


def test_what_a_delivery_says_of_itself_is_on_its_row_after_a_restart(tmp_path):
    db = str(tmp_path / "p.db")
    AuditLog(SqliteStorage(db)).record(AuditEntry(timestamp=datetime.now(), task_id=ROOT, signal=Signal.DELIVER,
                                                  old_state=State.EXECUTING, new_state=State.VALIDATING, effects=(),
                                                  self_validation="FAIL"))
    assert AuditLog(SqliteStorage(db)).get_entries()[0].self_validation == "FAIL"


HALF = "half \ud800"


@pytest.mark.parametrize("verb, args", [("signal", {**DELIVER, HALF: "x"}), ("signal", {**DELIVER, "result": HALF}),
                                        ("tech_report", {"text": HALF}), ("tech_report", {"text": "t", HALF: "x"})])
def test_half_of_a_surrogate_pair_is_refused_at_the_pipe_and_no_reader_of_the_project_breaks(tmp_path, verb, args):
    """A field's name held it: the park it ended in made every read of the graph answer 500, for everyone."""
    e, agents, _ = project(tmp_path)

    def runner(en, t, ex, ag):
        task = en.graph.get_task(t)
        _, left, ws = S._enter_workspace(en, ag, task, [task])
        calls = R.SessionCalls(R.SessionPlace(en, t, ex, ws, S.generation_of_task(task), left))
        out = calls(verb, args)
        assert out["accepted"] is False and "must be text" in out["error"] and "ud800" not in json.dumps(out), out
        return {"status": "unmoved", "refused": out["error"]}
    d = Dispatcher(e, agents, poll=30, runner=runner)
    d._run_guarded(ROOT, "exec-1", tuple(S.generation_of_task(e.graph.get_task(ROOT))))
    assert e.parking.is_execution_parked(e.graph.get_task(ROOT)) and not moves(e) and not e.tech_reports()
    _readable(e)
    d.stop()
    e.stop()


def _readable(e):
    json.dumps([T.next_steps(e, actor="user"), e.pipeline_log(), e.tech_reports(), e.next_steps()], ensure_ascii=False,
               default=str).encode("utf-8")


def test_half_of_a_surrogate_pair_in_a_running_command_or_a_report_breaks_no_reader(tmp_path):
    e, agents, _ = project(tmp_path)

    def runner(en, t, ex, ag):
        task = en.graph.get_task(t)
        _, left, ws = S._enter_workspace(en, ag, task, [task])
        out = R.SessionCalls(R.SessionPlace(en, t, ex, ws, S.generation_of_task(task), left))(
            "signal", dict(DELIVER), running=(HALF,))
        return {"status": "unmoved", "refused": out["error"]}
    d = Dispatcher(e, agents, poll=30, runner=runner)
    d._run_guarded(ROOT, "exec-1", tuple(S.generation_of_task(e.graph.get_task(ROOT))))
    e.tech_report(HALF, "validator", "val-1", "root")
    task = e.graph.get_task(ROOT)
    assert not R.SessionCalls(R.SessionPlace(e, ROOT, "exec-1", None, S.generation_of_task(task)))(
        "signal", {"signal": "BLOCK", "reason": HALF})["accepted"]
    assert e.parking.is_execution_parked(task) and e.tech_reports()
    _readable(e)
    d.stop()
    e.stop()
