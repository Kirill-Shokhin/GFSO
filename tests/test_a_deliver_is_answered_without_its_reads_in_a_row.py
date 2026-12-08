"""A signal is answered in under a second (the person: «5 секунд на запись сигнала»), a chat's DELIVER as any: measured
1.6 s on the live server against 0.48 for another signal — its git started one call after another on the answer, each
in a console host of its own, and the frontier's walk that ends every answer digesting each review's texts to read its
findings' keys. Pinned by the work on the answer's path, never by a clock: each git the system runs shares the console
this process has; a delivered commit, the HEAD beside it and its tree are one `rev-parse`; the reads a DELIVER needs
that need nothing of each other — its refusals' and its record's — run together, off the caller's thread; a finding's
key reads no digest."""
from __future__ import annotations

import json
import threading
from types import SimpleNamespace

import pytest

import gfso.past as PA
import gfso.tools_llm as TL
from gfso.adapters import children, git as G, worktrees as W
from gfso.core.graph import review as R
from tests.test_a_chat_delivery_is_the_tree_it_handed_in import _commit, _git, _in_chat, _repo, _take


@pytest.fixture(autouse=True)
def _a_roster_of_its_own(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))


def _calls(monkeypatch) -> list:
    """[(thread, argv)] of every git the system runs from here on."""
    seen, run = [], G.run
    monkeypatch.setattr(G, "run", lambda cwd, *a, **kw: seen.append((threading.current_thread(), a)) or run(cwd, *a, **kw))
    return seen


@pytest.mark.parametrize("name, window, said", [("nt", 7, {"creationflags": 0}), ("nt", 0, {}), ("posix", 7, {})])
def test_a_child_shares_the_console_this_process_has_and_none_is_made_where_it_has_none(monkeypatch, name, window, said):
    monkeypatch.setattr(children, "os", SimpleNamespace(name=name))
    monkeypatch.setattr(children, "ctypes", SimpleNamespace(WinDLL=lambda _: SimpleNamespace(GetConsoleWindow=lambda: window)))
    assert children.on_this_console() == said


def test_every_git_the_system_runs_is_started_on_this_processs_console(monkeypatch, tmp_path):
    got = {}
    monkeypatch.setattr(children, "on_this_console", lambda: {"creationflags": 0x4D})
    monkeypatch.setattr(children, "run", lambda args, **kw: got.update(kw))
    G.run(tmp_path, "status")
    assert got["creationflags"] == 0x4D


def test_a_delivered_commit_its_head_and_its_tree_are_one_read(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    first = _git(repo, "rev-parse", "HEAD")
    (repo / "f.txt").write_text("v1\n")
    head = _commit(repo, "f.txt")
    (repo / "loose.txt").write_text("not committed\n")
    seen = _calls(monkeypatch)
    # …a commit the place does not stand on: one read, no status — its files are not that tree's
    assert W.read_head(repo, first) == (_git(repo, "rev-parse", f"{first}^{{tree}}"), first, [])
    assert [a[0] for _, a in seen] == ["rev-parse"]
    seen.clear()
    assert W.read_head(repo) == (_git(repo, "rev-parse", "HEAD^{tree}"), head, ["loose.txt"])
    assert [a[0] for _, a in seen] == ["rev-parse", "status"]
    with pytest.raises(W.NoCommit):
        W.read_head(repo, "0" * 12)
    # …a place on a branch with no commit yet still reads a commit it holds
    _git(repo, "checkout", "-q", "--orphan", "fresh")
    assert W.read_head(repo, first)[1] == first


def test_no_submodule_declared_is_read_by_its_declaration_alone(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    seen = _calls(monkeypatch)
    assert W.declared_links(repo, "HEAD") == []
    assert [a[0] for _, a in seen] == ["config"]


def test_a_chats_deliver_reads_its_refusals_and_its_record_together_off_the_callers_thread(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    e = _in_chat(tmp_path, repo)
    _take(e, repo)
    (repo / "f.txt").write_text("v1\n")
    head = _commit(repo, "f.txt")
    seen = _calls(monkeypatch)
    out = TL.TOOLS["signal"](e, "root", "DELIVER", "user", result="f.txt written", self_validation="PASS")
    assert out["accepted"], out
    me = threading.current_thread()
    mine = [a for t, a in seen if t is me]
    together = {a[0] for t, a in seen if t is not me and not t.name.startswith("gfso-keep")}
    # …its ancestry, its roots, its boundary and its record's range and changes: none read in a row on the answer
    assert {"merge-base", "patch-id"} <= together, together
    assert not {"patch-id", "ls-tree"} & {a[0] for a in mine}, mine
    # …and what stayed on it read once each: the commit with its HEAD and tree, the admission's own reads
    assert len(mine) <= 14, mine
    assert head in (json.loads(e.graph.setting(PA.DELIVERED, readings=True) or "{}")), "its record was kept"


def test_a_findings_keys_are_read_with_no_digest_of_what_it_read(monkeypatch):
    rec = {"semantic_covered": False, "read": {"node": "n", "context": {"n": "the goal"}, "criteria": {}},
           "criteria_verdicts": [{"criterion": "c", "verdict": "INSUFFICIENT", "why": "w"}],
           "undecided_obligations": [{"obligation": "o", "admits": "a"}]}
    about = []
    monkeypatch.setattr(R, "_about", lambda *a: about.append(a))
    assert R.finding_keys(rec) and R.open_findings(rec)
    assert about == []
