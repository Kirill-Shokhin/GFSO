"""A writing's end, as a reader of the server reads it, is whole: what said it ended has its answer behind it. Two reads of
`test_no_verb_holds_its_call` failed once each under `-n 16` (2026-12-02); each race is forced here."""
from __future__ import annotations

import threading
import time

import pytest

from gfso import tools_llm as TL
from gfso.runtime import ProjectRegistry
import tests.test_no_verb_holds_its_call as N
from gfso.roster import default_agents
from tests.support import a_repository


def _staffed(monkeypatch, tmp_path):
    """Project `brand_new` with an executor of its own: the goal its planner writes is the system's to hold."""
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    default_agents().register("exec-1", "llm-executor", workdir=str(a_repository(tmp_path / "w")), project="brand_new")
    return ProjectRegistry().engine("brand_new")


def test_a_subtree_let_go_has_its_authorings_end_read_behind_it(monkeypatch, tmp_path):
    """The subtree is let go and the authoring is read at once, by its handle: its failure, not `{writing}` — the claim
    was let go before the writing's end was recorded, and a reader in between read it still writing."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    gates = N._dying_at(monkeypatch, "root")
    e = _staffed(monkeypatch, tmp_path)
    read, let_go = threading.Event(), e.authorings.let_go

    def held_open(node):
        """The writing paused right after it let the subtree go, until the reader read it (at most a second)."""
        let_go(node)
        read.wait(1)
    monkeypatch.setattr(e.authorings, "let_go", held_open)
    try:
        h = TL.TOOLS["auto_decompose"](e, request="a goal")["writing"]
        gates["root"].set()
        N._settled(lambda: not e.authorings.held())
        said = TL.TOOLS["auto_decompose"](e, writing=h)
        read.set()
        assert "root died" in said.get("error", ""), said
    finally:
        gates["root"].set()
        read.set()
        e.stop()



@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")   # …the store's refusal, raised in its thread
def test_an_authorings_end_the_store_cannot_keep_still_lets_its_subtree_go(monkeypatch, tmp_path):
    """The store refuses the writing's end (a replace Windows refused past its 2 s): the subtree is let go all the same,
    and the authoring read by its handle carries its failure — a claim let go only after the end was kept was held
    until a restart, every authoring of it refused and a switch of mode waiting on it (Inv-8)."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GFSO_PROJECT", raising=False)
    gates = N._dying_at(monkeypatch, "root")
    mark = TL._kept.mark

    def refused(project, handle, **flags):
        if "state" in flags:
            raise PermissionError("the store refused the replace")
        return mark(project, handle, **flags)
    monkeypatch.setattr(TL._kept, "mark", refused)
    e = _staffed(monkeypatch, tmp_path)
    try:
        h = TL.TOOLS["auto_decompose"](e, request="a goal")["writing"]
        gates["root"].set()
        N._settled(lambda: not e.authorings.held())
        said = TL.TOOLS["auto_decompose"](e, writing=h)
        assert "root died" in said.get("error", ""), said
    finally:
        gates["root"].set()
        e.stop()

def test_a_writings_record_read_while_it_is_marked_is_never_missing(monkeypatch, tmp_path):
    """The record of a writing is read while the server marks it, over and over: it is there each time — read past the
    lock the server writes it under, a Windows reader opening it mid-replace read it as no record at all."""
    monkeypatch.setenv("GFSO_DATA_DIR", str(tmp_path))
    with TL._PLANNING_LOCK:
        TL._kept.open_writing("p", "h", "plan")
    stop, missing, reads, state_of = threading.Event(), 0, 0, N._state_of

    def marking():
        while not stop.is_set():
            with TL._PLANNING_LOCK:
                TL._kept.mark("p", "h", error=str(time.time()))
    t = threading.Thread(target=marking, daemon=True)
    t.start()
    try:
        end = time.monotonic() + 3
        while time.monotonic() < end:
            reads += 1
            try:
                missing += state_of("p", "h") != "writing"
            except AttributeError:
                missing += 1
    finally:
        stop.set()
        t.join(10)
    assert not missing, f"{missing} of {reads} reads found no record"
