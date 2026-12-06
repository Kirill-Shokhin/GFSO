"""THE PAGE'S FIRST FRAME READS THREE FACTS PER NODE OFF THE LOG, NOT THE LOG (`/api/audit?digest=1`).

What the first frame takes from the whole audit (gfso/web/js/run.js, state.js): a node's rounds — its non-rejected
DELIVER/PASS/FAIL rows (`rounds`); its last non-rejected state entry (`inWork`'s «since»); whether it was ever offered
again from a state other than IDLE (`stateWord`) — each row with `pos`, its place in the whole log, which a verdict's
`log_at` counts in (`joinHistory`). The digest serves exactly those rows, so the page's derivations over it equal the
same derivations over the full log; its size follows nodes × rounds, never the noise around them."""
import pytest
from fastapi.testclient import TestClient

from gfso.adapters.llm.stub import StubLLM
from gfso.api.server import create_app
from tests.support import criterion, make_engine

FIELDS = ("pos", "timestamp", "task_id", "signal", "source", "failed_criteria", "old_state", "new_state")


def _client() -> TestClient:
    e = make_engine(llm=StubLLM(), validate_signals=False)
    e.start()
    return TestClient(create_app(e))


def _sig(c, tid, signal, **kw):
    return c.post("/api/run/signal", json={"task_id": tid, "signal": signal, "source": "dev", **kw}).json()


@pytest.fixture
def c():
    c = _client()
    spec = lambda d: {"description": d, "criteria": [criterion("c", "C")]}
    c.post("/api/run/create_task", json={"task_id": "goal", "spec": spec("goal"), "assignee": "pm"})
    c.post("/api/run/decompose", json={"parent_id": "goal", "agent": "pm", "children": [
        {"task_id": t, "spec": spec(t), "assignee": "dev"} for t in ("rework", "reoffered", "idle")]})
    assert not _sig(c, "rework", "PASS")["accepted"]                   # a refused verdict: no round
    _sig(c, "rework", "ACCEPT")
    _sig(c, "rework", "DELIVER", result="r1")
    _sig(c, "rework", "FAIL", failed_criteria=["c"], justification="no")
    assert not _sig(c, "rework", "PASS")["accepted"]                   # refused in REWORKING
    _sig(c, "rework", "DELIVER", result="r2")
    _sig(c, "rework", "PASS")
    c.post("/api/run/revise", json={"task_id": "reoffered", "spec": spec("again"), "agent": "pm"})
    return c


def _page(rows):
    """The page's three readings, as run.js/state.js make them, over rows sorted as `buildRun` sorts them."""
    rows = sorted(rows, key=lambda a: (a["timestamp"][:23], a["pos"]))
    rounds = [{k: a[k] for k in FIELDS} for a in rows
              if not a.get("rejected") and a["signal"] in ("DELIVER", "PASS", "FAIL")]
    entered = {a["task_id"]: (a["new_state"], a["timestamp"], a["pos"]) for a in rows if not a.get("rejected") and a["new_state"]}
    again = {a["task_id"] for a in rows if a["new_state"] == "OFFERED" and a["old_state"] and a["old_state"] != "IDLE"}
    return rounds, entered, again


def test_the_digest_reads_on_the_page_as_the_whole_log_does(c):
    full = [{**a, "pos": i} for i, a in enumerate(c.get("/api/audit").json())]
    digest = c.get("/api/audit?digest=1").json()
    assert all(set(a) == set(FIELDS) for a in digest)                  # the fields the page reads, nothing else
    assert _page(digest) == _page(full)
    rounds, entered, again = _page(digest)
    assert [a["signal"] for a in rounds if a["task_id"] == "rework"] == ["DELIVER", "FAIL", "DELIVER", "PASS"]
    assert again == {"reoffered"} and entered["idle"][0] == "OFFERED"
    assert [a for a in digest if a["task_id"] == "rework" and a["signal"] == "FAIL"][0]["failed_criteria"] == ["c"]


def test_the_digest_grows_with_rounds_not_with_the_log(c):
    before, full = len(c.get("/api/audit?digest=1").json()), len(c.get("/api/audit").json())
    for _ in range(30):
        _sig(c, "idle", "PASS")                                        # refused: the log grows, no round does
    assert len(c.get("/api/audit").json()) == full + 30
    assert len(c.get("/api/audit?digest=1").json()) == before
    _sig(c, "idle", "ACCEPT")
    _sig(c, "idle", "DELIVER", result="r")
    _sig(c, "idle", "FAIL", failed_criteria=["c"], justification="no")
    assert len(c.get("/api/audit?digest=1").json()) == before + 1      # a round's two rows; the offer's state row gave way
