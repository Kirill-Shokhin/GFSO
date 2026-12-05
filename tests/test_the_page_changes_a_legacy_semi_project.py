"""The page keeps working over a project an earlier build set to SEMI with a depth boundary (docs/notes/MODE_ON_THE_NODE.md
step 2: no depth decides who holds a node). The page sends the recorded `boundary` back on a change that stays SEMI
(web/js/header.js `setMode`): it is taken and let go, never a rule and never recorded again. The graph read serves no
legacy `boundary`, and serves `holds_above` — read by run.js `heldByPerson` until the page reads each node's holder —
derived from who holds: one past the deepest node the system makes no moves for.

CONTROLS (each run, each red): refuse a `boundary` in `Engine.set_mode` → the first; drop `holds_above` from
`tools._mode_read` → the second."""
from __future__ import annotations

import json

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import Mode, TaskId
from tests.support import REGISTER, a_repository, criterion
from tests.test_a_mode_holds_on_a_subtree import PAGE, _call as _signed
from tests.test_the_mode_decides_who_holds_what import _engine


def _legacy_semi():
    """A SEMI project with work, its record carrying the boundary an earlier build wrote: the person's goal, its parts —
    one his, one an executor's."""
    e = _engine(Mode.SEMI)
    T.create_task(e, "root", {"description": "the goal", "criteria": [criterion("g"), criterion("h")]})
    T.decompose(e, "root", [{"task_id": n, "spec": {"description": n, "criteria": [criterion(n)]}, "covers": [c],
                             "assignee": a} for n, c, a in (("mine", "g", "user"), ("theirs", "h", "exec-1"))],
                accepted_risks=REGISTER)
    e.wait_idle()
    e._storage.store_setting("mode", json.dumps({**json.loads(e._storage.get_setting("mode")), "boundary": 2}))
    return e


def test_the_pages_semi_change_with_the_recorded_boundary_is_taken(tmp_path):
    e = _legacy_semi()
    w = a_repository(tmp_path / "w")
    for a, k in (("p-val", "llm-validator"), ("p-exec-1", "llm-executor")):
        assert not TL.register_agent(e, a, k, workdir=str(w)).get("refused")
    out = _signed(PAGE, "set_mode", e, mode="semi", perform="in_chat", boundary=2)
    assert not out.get("refused") and not out.get("error"), out
    assert e.mode()["perform"] == "in_chat" and "boundary" not in e.mode(), e.mode()
    e.stop()


def test_the_graph_read_serves_who_holds_by_depth_and_no_boundary():
    e = _legacy_semi()
    m = T.get_graph(e)["mode"]
    assert "boundary" not in m and m["holds_above"] == 2, m
    T.reassign(e, "mine", "exec-2")
    assert T.get_graph(e)["mode"]["holds_above"] == 1
    assert str(e.graph.get_task(TaskId("theirs")).assignee) == "exec-1"
    e.stop()
