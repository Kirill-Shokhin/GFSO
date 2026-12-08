"""`usage(summary=true)` and the page's deck are one rule in two languages (`gfso/engine/run_sum.py`, `gfso/web/js/run.js`):
one project's records, read through the doors the page reads them by, go to run.js's `buildRun` under node and to
`usage(summary=true)`, and the two sums must be equal — for the project and for a part, at rest and with a session in
flight, with the latest moment header.js `stalled` reads; and a node's own calls are what its panel's by-model lines
read. The records hold every branch of the rule: a $0-priced row, two runs of one stage on one node, a validation
after its spawn line, two 25-min gaps that split the run's time and a 13-min one that does not, a row on no node and an
attempt moved to the next credential.

CONTROL: 24 of 25 one-at-a-time mutations go red here — in `run_sum` the GAP split, the spawn's share and its window, a
validation's spawn, the chain link and its one-second reach, a $0 row counted as priced, a resumed round as a call, a
moved attempt, the log's moments, `worked_from`, each source of `last_at`; in `usage(task_id=<node>)` a call of another
node or a session that spent nothing. The 25th (the last stretch run to `now`) is equivalent: a session in flight
already reaches `now` as an interval of its own.
"""
import json
import shutil
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from gfso import tools as T, tools_llm as TL
from gfso.api.server import create_app
from gfso.config import DEFAULT_PROJECT
from gfso.core.types import Signal, TaskId
from gfso.engine.audit import AuditEntry
from gfso.inflight import flight
from tests.support import REGISTER, criterion, make_engine

HERE = Path(__file__).resolve().parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="the page's modules run under node")
B = datetime.now().replace(microsecond=0) - timedelta(hours=10)
HAIKU = "claude-haiku-5-5"


def _at(s: float) -> float:
    return (B + timedelta(seconds=s)).timestamp()


def _said(e, s: float, msg: str) -> None:
    e._storage.log_pipeline(str(B + timedelta(seconds=s)), "delegate", msg)


def _logged(e, node: str, s: float) -> None:
    e._audit.record(AuditEntry(timestamp=B + timedelta(seconds=s), task_id=TaskId(node), signal=Signal.DELIVER,
                               old_state=None, new_state=None, effects=(), rejected=True))


@pytest.fixture
def project():
    """a: run 1 (spawn 0, two rounds booked at 60), the log at 65; 25 min of nothing; its validation ($0, spawn 1600,
    booked at 1700); run 2 (spawn 1750, two rounds booked at 1850, one resumed), the log at 1860. b, 13 min later: run 1
    (spawn 2640, two rounds booked at 2800); 25 min later run 2, with no spawn line of its own (two rounds booked
    at 4300) and a round of its own booked 2 s after them, the log at 4310."""
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "root", "criteria": [criterion("g", "G")]}, assignee="user")
    T.decompose(e, "root", [{"task_id": k, "spec": {"description": k, "criteria": [criterion("k" + k, k.upper())]},
                             "assignee": "worker", "covers": ["g"]} for k in ("a", "b")], accepted_risks=REGISTER)
    e.wait_idle()
    _said(e, 0, "a: executor worker spawned in its place")
    e.record_llm_usage("executor", [
        {"at": _at(60), "duration_ms": 30_000, "cost_usd": 0.10, "input_tokens": 100, "output_tokens": 10, "model": HAIKU},
        {"at": _at(60), "duration_ms": 20_000, "cost_usd": 0.20, "input_tokens": 50, "output_tokens": 5, "model": HAIKU}],
        TaskId("a"))
    _logged(e, "a", 65)
    _said(e, 1600, "a: independent validator checking")
    e.record_llm_usage("validator", [{"at": _at(1700), "duration_ms": 40_000, "cost_usd": 0.0, "input_tokens": 7},
                                     # …and a session that spent nothing: no model's work, counted apart (run.js `work`)
                                     {"at": _at(1720), "duration_ms": 1_000, "cost_usd": 0.0, "input_tokens": 0,
                                      "output_tokens": 0, "ended": "refused", "model": HAIKU}], TaskId("a"))
    _said(e, 1750, "a: executor worker spawned in its place")
    e.record_llm_usage("executor", [
        {"at": _at(1850), "duration_ms": 40_000, "cost_usd": 0.05, "model": "claude-sonnet-5"},
        {"at": _at(1850), "duration_ms": 30_000, "cost_usd": 0.07, "resumed": True},
        {"at": _at(1850), "duration_ms": 5_000, "cost_usd": 5.0, "ended": "moved"}], TaskId("a"))
    _logged(e, "a", 1860)
    _said(e, 2640, "b: executor worker spawned in its place")
    e.record_llm_usage("executor", [{"at": _at(2800), "duration_ms": 60_000, "cost_usd": 0.30},
                                    {"at": _at(2800), "duration_ms": 40_000, "cost_usd": 0.10}], TaskId("b"))
    e.record_llm_usage("executor", [{"at": _at(4300), "duration_ms": 30_000, "cost_usd": 0.02, "resumed": True},
                                    {"at": _at(4300), "duration_ms": 20_000, "cost_usd": 0.01}], TaskId("b"))
    # …a round booked 2 s after them is its own session: a chain reaches one second (the ledger keeps whole ones)
    e.record_llm_usage("executor", [{"at": _at(4302), "duration_ms": 10_000, "cost_usd": 0.03}], TaskId("b"))
    e.record_llm_usage("decomposer", [{"at": _at(2000), "duration_ms": 1_000, "cost_usd": 1.0}])
    _logged(e, "b", 4310)
    # …b's last check ends after the log's last entry (the graph made now): the latest moment is a session's
    e.record_llm_usage("validator", [{"at": int(time.time()) + 2, "duration_ms": 5_000, "cost_usd": 0.04,
                                      "model": "claude-sonnet-5"}], TaskId("b"))
    yield e
    e.stop()


def _read(e) -> dict:
    """What the page reads (model.js `loadRun`, state.js `procs`)."""
    with TestClient(create_app(e)) as c:
        return {"audit": c.get("/api/audit").json(), "calls": c.get("/api/usage?detail=true").json()["calls_detail"],
                "pipeline": c.get("/api/pipeline?limit=2000").json(),
                "procs": [w for w in c.get("/api/runtime").json()["in_flight"]
                          if w["project"] == (e.project_name or DEFAULT_PROJECT)]}


def _node(tmp_path, read, body: str):
    """`body` run under node beside run.js, with `r` the page's read; what it `say`s."""
    script = tmp_path / "case.mjs"
    script.write_text(f"""import {{page, say}} from {json.dumps((HERE / 'page_in_node.mjs').as_uri())};
const {{buildRun}} = await import(page('run.js'));
const r = {json.dumps(read)};
{body}""", encoding="utf-8")
    out = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def _page(tmp_path, e, part, now):
    """The deck's sum as run.js builds it (model.js `rebuildRun`, a part's as its `viewRun`), and the latest moment as
    header.js `stalled` takes it."""
    return _node(tmp_path, _read(e), f"""const part = {json.dumps(part)}, mine = id => !part || part.includes(id);
const run = buildRun({{nodes: [], audit: r.audit.filter(a => mine(a.task_id)), pipeline: r.pipeline, now: {now * 1e3},
    calls: r.calls.filter(c => !part || c.node_id && mine(c.node_id)), procs: r.procs.filter(w => !part || w.task_id && mine(w.task_id))}});
say({{spent: run.cost.total, unpriced: run.cost.unpriced, by_kind: run.cost.byKind, worked: run.clock.worked,
     worked_from: run.clock.workedFrom, last: Math.max(...run.audit.map(a => a.t), ...run.sessions.map(s => s.end), 0)}});""")


def _same(tmp_path, monkeypatch, e, root_id=None, part=None, running=False):
    # …one `now` for both sides, a minute ahead: a session in flight ends then, past every record
    now = time.time() + 60
    monkeypatch.setattr(TL, "time", SimpleNamespace(**{**{k: getattr(time, k) for k in dir(time) if not k.startswith("_")},
                                                       "time": lambda: now}))
    ours = TL.TOOLS["usage"](e, summary=True, root_id=root_id)
    monkeypatch.undo()
    page = _page(tmp_path, e, part, now)
    assert ours["spent"] == pytest.approx(page["spent"]) and ours["unpriced"] == page["unpriced"]
    assert ours["booked"] == sum(k["procs"] for k in page["by_kind"].values())
    assert ours["by_kind"].keys() == page["by_kind"].keys()
    for k, o in ours["by_kind"].items():
        assert o == {**page["by_kind"][k], "cost": pytest.approx(page["by_kind"][k]["cost"])}, k
    assert ours["worked_s"] == pytest.approx(page["worked"] / 1e3, abs=0.002)
    assert ours["last_at"] == pytest.approx(page["last"] / 1e3, abs=0.002)
    if running:
        assert ours["worked_from"] == pytest.approx(page["worked_from"] / 1e3, abs=0.002)
    else:
        assert ours["worked_from"] is None and page["worked_from"] is None
    return ours


def test_the_projects_sum_is_the_pages(tmp_path, monkeypatch, project):
    ours = _same(tmp_path, monkeypatch, project)
    assert set(ours["by_kind"]) == {"exec", "val"} and ours["unpriced"] == 2


def test_a_parts_sum_is_the_pages(tmp_path, monkeypatch, project):
    _same(tmp_path, monkeypatch, project, root_id="a", part=["a"])


def test_the_sum_with_a_session_in_flight_is_the_pages(tmp_path, monkeypatch, project):
    with flight("delegated_execution", project, "b"):
        assert _same(tmp_path, monkeypatch, project, running=True)["last_at"] > time.time()
        _same(tmp_path, monkeypatch, project, root_id="a", part=["a"])


def test_a_nodes_calls_are_what_its_panel_reads(tmp_path, project):
    """`usage(task_id=<node>)` answers the calls the node's panel reads its by-model lines from (panel.js `signedBy`:
    run.js `work`'s `byNode` and `unansweredOn` of that node): run.js over them says of the node what it says over the
    whole ledger."""
    read = _read(project)
    with TestClient(create_app(project)) as c:
        own = {n: c.post("/api/run/usage", json={"detail": True, "task_id": n}).json()["calls_detail"] for n in "ab"}
    assert {n: len(cs) for n, cs in own.items()} == {"a": 7, "b": 6}
    page = _node(tmp_path, read, f"""const own = {json.dumps(own)}, of = (run, n) => ({{by: run.work.byNode[n] || null,
    none: run.work.unansweredOn[n] || null}});
const all = buildRun({{nodes: [], audit: r.audit, calls: r.calls, pipeline: r.pipeline}});
say(Object.fromEntries(Object.entries(own).map(([n, cs]) =>
    [n, [of(all, n), of(buildRun({{nodes: [], audit: r.audit, calls: cs, pipeline: r.pipeline}}), n)]])));""")
    for n, (whole, narrowed) in page.items():
        assert narrowed == whole and whole["by"], n
    assert page["a"][0]["none"] == {"val": 1}


def test_a_nodes_calls_and_a_parts_sum_are_asked_apart(project):
    """`root_id` is a part's sum, `task_id` one node's calls: one name, one meaning."""
    for ask in ({"summary": True, "task_id": "a"}, {"summary": True, "root_id": "a", "task_id": "a"}, {"root_id": "a"},
                {"detail": True, "root_id": "a"}, {"task_id": "nowhere"}, {"task_id": ""}):
        assert "error" in TL.TOOLS["usage"](project, **ask), ask
