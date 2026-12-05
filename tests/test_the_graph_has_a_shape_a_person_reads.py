"""`gfso status` — the graph as a tree, which no door had.

`get_graph` answers with the whole object, unindented. A tester asking the plainest question there is
— "which nodes are done and which are still validating" — ended up regexing ids and states out of the
raw text with a throwaway one-liner, and said it was the one moment in the whole run where they came
closest to opening the source (CLI door, 2026-09-02). The data was there; the shape was not.
"""
from gfso import driver
from gfso import tools as T
from tests.support import criterion, make_engine, REGISTER


def test_the_tree_shows_state_and_holder_per_node_and_what_the_frontier_holds(monkeypatch, capsys):
    e = make_engine(check_interval=10_000)
    e.start()
    T.create_task(e, "root", {"description": "r", "criteria": [criterion("c", "C")]}, assignee="user")
    T.decompose(e, "root", [{"task_id": "kid", "spec": {"description": "k", "criteria": [criterion("k1", "K")]},
                             "assignee": "worker", "covers": ["c"]}], accepted_risks=REGISTER)
    T.signal(e, "kid", "ACCEPT", "worker")

    monkeypatch.setattr(driver, "_through_server", lambda *a, **k: None)
    monkeypatch.setattr(driver, "build_engine_from_env", lambda **k: e)
    assert driver.status([]) == 0
    out = capsys.readouterr().out

    assert "root" in out and "kid" in out
    assert "EXECUTING" in out and "(worker)" in out          # state and holder, per node
    assert out.index("root") < out.index("kid"), "the child is printed under its parent"
    assert "  [>] kid" in out, "…and indented by depth"
    assert "nodes total" in out and "frontier:" in out
    e.stop()


def test_the_tree_reads_every_level_and_a_hand_closure_below_the_first_is_marked(monkeypatch, capsys):
    """`status` reads each tree whole (`get_graph(root_id, whole=true)`): a node two levels down is printed, and one closed
    on a person's word there is marked as such, never a bare `[x]` — the read of a node and its children alone would
    print neither."""
    e = make_engine(check_interval=10_000)
    e.start()
    T.create_task(e, "top", {"description": "t", "criteria": [criterion("c", "C"), criterion("d", "D")]},
                  assignee="exec-1")
    T.decompose(e, "top", [{"task_id": "mid", "assignee": "exec-1", "covers": ["c", "d"],
                            "spec": {"description": "m", "criteria": [criterion("c", "C"), criterion("d", "D")]}}],
                accepted_risks=REGISTER)
    e.wait_idle()
    T.signal(e, "mid", "ACCEPT", "exec-1")
    T.decompose(e, "mid", [
        {"task_id": "signed", "spec": {"description": "signed off", "criteria": [criterion("c", "C")]},
         "assignee": "exec-1", "covers": ["c"]},
        {"task_id": "live", "spec": {"description": "still going", "criteria": [criterion("d", "D")]},
         "assignee": "somebody-else", "covers": ["d"]}], accepted_risks=REGISTER)
    e.wait_idle()
    T.signal(e, "signed", "ACCEPT", "exec-1")
    T.signal(e, "signed", "DELIVER", "exec-1", result="claimed done")
    T.record_verdict(e, "signed", "PASS", reviewer="inspector",
                     observed={"c": {"note": "I ran it myself and read OK", "ran": ["check c"]}})
    T.signal(e, "signed", "PASS", "exec-1")
    e.wait_idle()
    assert e.graph.get_task(T.TaskId("signed")).state.name == "DONE", "precondition: the leaf closed"

    monkeypatch.setattr(driver, "_through_server", lambda *a, **k: None)
    monkeypatch.setattr(driver, "build_engine_from_env", lambda **k: e)
    assert driver.status([]) == 0
    out = capsys.readouterr().out
    line = next((ln for ln in out.splitlines() if " signed " in ln), "")
    assert line.startswith("    ") and "ASSERTED BY HAND" in line, out
    assert " live " in out and "4 nodes total" in out, out
    e.stop()
