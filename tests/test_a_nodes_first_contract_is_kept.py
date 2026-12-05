"""A node's first contract — the statement it was issued with at its first ASSIGN, before anyone worked on it — is kept
beside the current one, survives a restart, and is read as text. Read 12-05: `Spec.authored` was set at creation only,
read nowhere, stored nowhere (no sqlite column; `_row_to_task` did not restore it) and served by no door, so a restart
lost it and the drift of a node's own statement was visible only by digging the log's first ASSIGN out by hand."""
from gfso import tools as T, tools_llm as TL
from gfso.adapters.storage.sqlite import SqliteStorage
from gfso.core.types import AgentId, TaskId
from tests.support import REGISTER, criterion, make_engine

FIRST = ("the goal as first issued, «his words»", "G holds as first stated")


def _engine(db):
    e = make_engine(storage=SqliteStorage(str(db)), validate_signals=True, state_timeout=0)
    e.start()
    return e


def _revised(db, times: int = 1):
    """root issued with FIRST, then revised `times` times by its issuer — description and criterion each time."""
    e = _engine(db)
    e.record_root_issuer(TaskId("root"), AgentId("user"))
    T.create_task(e, "root", {"description": FIRST[0], "accepted_risks": REGISTER,
                              "criteria": [criterion("g", FIRST[1])]}, assignee="w")
    e.wait_idle()
    for i in range(times):
        out = T.revise(e, "root", {"description": f"revision {i}", "accepted_risks": REGISTER,
                                   "criteria": [criterion("g", f"G holds as revised {i}")]}, agent="user")
        assert not (out or {}).get("refused"), out
        e.wait_idle()
    return e


def _first(e) -> dict:
    t = TL.TOOLS["get_task"](e, "root")
    assert "first_contract" in t, f"get_task serves no first contract: {sorted(t)}"
    return t["first_contract"]


def test_the_first_contract_is_served_as_text_beside_the_current_one(tmp_path):
    e = _revised(tmp_path / "g.db")
    first, now = _first(e), TL.TOOLS["get_task"](e, "root")
    assert first["description"] == FIRST[0] and now["description"] == "revision 0", (first, now["description"])
    assert [(c["name"], c["description"]) for c in first["criteria"]] == [("g", FIRST[1])], first
    e.stop()


def test_no_later_revision_overwrites_it(tmp_path):
    e = _revised(tmp_path / "g.db", times=3)
    first = _first(e)
    assert first["description"] == FIRST[0], first
    assert [c["description"] for c in first["criteria"]] == [FIRST[1]], first
    e.stop()


def test_it_survives_a_restart(tmp_path):
    db = tmp_path / "g.db"
    _revised(db, times=2).stop()
    e = _engine(db)
    first = _first(e)
    assert first["description"] == FIRST[0] and [c["description"] for c in first["criteria"]] == [FIRST[1]], first
    e.stop()
