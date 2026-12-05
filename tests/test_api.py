"""Tests for HTTP API endpoints."""
import json
from datetime import datetime

from fastapi.testclient import TestClient
from gfso.adapters.llm.stub import StubLLM
from gfso.api.server import create_app
from gfso.api.models import CheckResultOut
import gfso.tools as T
import gfso.tools_llm as TL
from tests.support import criterion, make_engine, pinned
from gfso import tools as T
from gfso.core.graph.metrics import alarm


def _client() -> TestClient:
    engine = make_engine(llm=StubLLM(), validate_signals=False)
    engine.start()
    app = create_app(engine)
    return TestClient(app)


def test_index_serves_html():
    c = _client()
    r = c.get("/")
    assert r.status_code == 200
    assert "GFSO" in r.text


def test_create_task():
    c = _client()
    r = c.post("/api/run/create_task", json={
        "spec": {"description": "build feature", "criteria": [criterion("works", "it works")]},
        "assignee": "dev",
    })
    assert r.status_code == 200
    d = r.json()
    assert d["description"] == "build feature"
    assert d["state"] == "OFFERED"


def test_list_tasks():
    c = _client()
    # One root, and the second node under it: a project has exactly one parentless node.
    a = c.post("/api/run/create_task", json={"spec": {"description": "a", "criteria": [criterion("c", "C")]}, "assignee": "d1"}).json()
    c.post("/api/run/create_task", json={"spec": {"description": "b", "criteria": [criterion("c", "C")]}, "assignee": "d2",
                                         "parent_id": a["id"], "agent": "d1"})
    r = c.get("/api/tasks")
    assert len(r.json()) == 2


def test_list_tasks_filter_assignee():
    c = _client()
    a = c.post("/api/run/create_task", json={"spec": {"description": "a", "criteria": [criterion("c", "C")]},
                                             "assignee": "alice"}).json()
    c.post("/api/run/create_task", json={"spec": {"description": "b", "criteria": [criterion("c", "C")]}, "assignee": "bob",
                                         "parent_id": a["id"]})
    r = c.get("/api/tasks?assignee=alice")
    tasks = r.json()
    assert len(tasks) == 1
    assert tasks[0]["assignee"] == "alice"


def test_upper_authoring_endpoints():
    """The upper-layer authoring verbs over the generic dispatch (same surface UI + MCP ride): RMW edits — the issuer's,
    the person who set alice's goal and accepts it."""
    c = _client()
    c.post("/api/run/create_task", json={"task_id": "n", "spec": {"description": "node",
           "criteria": [criterion("k", "keep")]}, "assignee": "alice"})

    r = c.post("/api/run/edit_accepted_risks", json={"task_id": "n", "accepted_risks": [{"item": "out of scope", "p": 0.01, "impact": "the run stops and is resumed", "justification": "no precedent in this environment", "invalidation_condition": "one occurs"}], "agent": "user"})
    # on a leaf its issuer's word on risks is the packet's pre-fill, not a split's register (canon v4.1 §9.2)
    assert r.status_code == 200 and [x["item"] for x in r.json()["accepted_risks_recorded"]] == ["out of scope"]
    assert "pre-filled" in r.json()["written_as"] and r.json()["accepted_risks"] == []

    r = c.post("/api/run/edit_criteria",
               json={"task_id": "n", "criteria": [criterion("k2", "tighter")], "agent": "user"})
    assert r.status_code == 200 and [x["name"] for x in r.json()["criteria"]] == ["k2"]

    # `revise` replaces the WHOLE contract, so the register set two calls up has to be passed again
    # to survive — omitting it is now REFUSED rather than performed silently (a person lost a
    # five-criterion contract that way on 2026-08-21).
    gone = c.post("/api/run/revise", json={"task_id": "n", "spec": {"description": "node2",
                  "criteria": [criterion("k3", "d")]}, "agent": "user"})
    assert gone.status_code == 422 and gone.json()["would_delete"] == ["ACCEPTED_RISKS"]

    r = c.post("/api/run/revise", json={"task_id": "n", "spec": {"description": "node2",
               "criteria": [criterion("k3", "d")],
               "accepted_risks": [{"item": "out of scope", "p": 0.01, "impact": "the run stops and is resumed", "justification": "no precedent in this environment", "invalidation_condition": "one occurs"}]}, "agent": "user"})
    assert r.status_code == 200 and r.json()["description"] == "node2"

    r = c.post("/api/run/reassign", json={"task_id": "n", "assignee": "bob", "agent": "user"})
    assert r.status_code == 200 and r.json()["assignee"] == "bob"


def test_get_task_detail():
    c = _client()
    r = c.post("/api/run/create_task", json={
        "task_id": "t1",
        "spec": {"description": "build", "criteria": [criterion("c1", "d1")]},
        "assignee": "dev",
    })
    r = c.get("/api/tasks/t1")
    assert r.status_code == 200
    d = r.json()
    assert d["id"] == "t1"
    assert "checks" in d
    assert "audit" in d


def test_get_task_not_found():
    c = _client()
    r = c.get("/api/tasks/nope")
    assert r.status_code == 404


def test_send_signal():
    c = _client()
    c.post("/api/run/create_task", json={"task_id": "t1", "spec": {"description": "x", "criteria": [criterion("c", "C")]}, "assignee": "dev"})
    # Task is in OFFERED after create. Send ACCEPT.
    r = c.post("/api/run/signal", json={"task_id": "t1", "signal": "ACCEPT", "source": "dev"})
    assert r.status_code == 200
    d = r.json()
    assert d["accepted"] is True and d["state"] == "EXECUTING"
    # read-back via the unchanged read endpoint confirms the transition landed
    assert c.get("/api/tasks/t1").json()["state"] == "EXECUTING"


def test_send_signal_rejected():
    c = _client()
    c.post("/api/run/create_task", json={"task_id": "t1", "spec": {"description": "x", "criteria": [criterion("c", "C")]}, "assignee": "dev"})
    # PASS is not admitted in OFFERED → the FSM answers "no", which is a call this door PROCESSED:
    # HTTP 200 with the answer in the body. The act not happening is what the CLI's exit code says.
    r = c.post("/api/run/signal", json={"task_id": "t1", "signal": "PASS", "source": "dev"})
    assert r.status_code == 200
    assert r.json()["accepted"] is False and "not admitted by state OFFERED" in r.json()["error"]
    assert c.get("/api/tasks/t1").json()["state"] == "OFFERED"  # state unchanged


def test_graph_endpoint():
    c = _client()
    c.post("/api/run/create_task", json={"task_id": "t1", "spec": {"description": "root", "criteria": [criterion("c", "C")]}, "assignee": "dev"})
    r = c.get("/api/graph")
    assert r.status_code == 200
    g = r.json()
    assert len(g["nodes"]) >= 1
    assert g["nodes"][0]["id"] == "t1"


def test_metrics_endpoint():
    c = _client()
    r = c.get("/api/metrics")
    assert r.status_code == 200
    m = r.json()
    assert "q_T" in m and "q_D" in m
    # how far each can be trusted (§15.8) and which call a person, served beside `means` so the page keeps no copy
    assert m["grades"] == {"q_D": "observed", "q_V": "observed", "q_T": "proxy", "q_Dep": "proxy", "q_Del": "weak"}
    assert m["alarm"] == {"q_V": False, "q_D": False} and m["calls_person"] is False


def test_only_an_observed_metric_calls_a_person_and_q_D_is_read_with_the_false_fail_share():
    assert alarm({"q_V": 0.4}) == {"q_V": True, "q_D": False}
    assert alarm({"q_D": 0.4, "false_fail_share": 0.2})["q_D"] and not alarm({"q_D": 0.4, "false_fail_share": 0.6})["q_D"]
    assert alarm({"q_T": 0.0, "q_Dep": 0.0, "q_Del": 0.0, "q_V": None, "q_D": None}) == {"q_V": False, "q_D": False}


def test_audit_endpoint():
    c = _client()
    c.post("/api/run/create_task", json={"task_id": "t1", "spec": {"description": "x", "criteria": [criterion("c", "C")]}, "assignee": "dev"})
    r = c.get("/api/audit?task_id=t1")
    assert r.status_code == 200
    assert len(r.json()) >= 1


def test_full_flow_via_api():
    c = _client()
    c.post("/api/run/create_task", json={"task_id": "t1", "spec": {"description": "x", "criteria": [criterion("c", "C")]}, "assignee": "dev"})
    c.post("/api/run/signal", json={"task_id": "t1", "signal": "ACCEPT", "source": "dev"})
    c.post("/api/run/signal", json={"task_id": "t1", "signal": "DELIVER", "source": "dev", "result": "done"})
    r = c.post("/api/run/signal", json={"task_id": "t1", "signal": "PASS", "source": "dev"})
    assert r.json()["accepted"] is True and r.json()["state"] == "DONE"
    assert c.get("/api/tasks/t1").json()["state"] == "DONE"


def test_decompose():
    c = _client()
    c.post("/api/run/create_task", json={"task_id": "p", "spec": {"description": "parent", "criteria": [criterion("perf", "fast")]}, "assignee": "pm"})
    r = c.post("/api/run/decompose", json={
        "parent_id": "p", "agent": "pm",
        "children": [
            {"task_id": "c1", "spec": {"description": "child 1", "criteria": [criterion("c", "C")]}, "assignee": "dev1"},
            {"task_id": "c2", "spec": {"description": "child 2", "criteria": [criterion("c", "C")]}, "assignee": "dev2"},
        ],
    })
    assert r.status_code == 200
    assert len(r.json()) == 2
    # Graph should show parent-child edges
    g = c.get("/api/graph").json()
    parent_edges = [e for e in g["edges"] if e["source"] == "p"]
    assert len(parent_edges) == 2


def test_unified_app_shares_one_engine_with_mcp_tools():
    """UI (HTTP) and the agent (MCP tool layer) operate ONE Engine: a write through the MCP tools is
    read back via HTTP. `with_mcp=True` degrades gracefully when the MCP SDK is absent (mount skipped,
    no crash) — the /mcp transport mount itself is verified by the MCP suite."""
    engine = make_engine(llm=StubLLM(), validate_signals=True)
    engine.start()
    app = create_app(engine, with_mcp=True)          # SDK absent here → no /mcp mount, must not raise
    assert app.state.engine is engine                # HTTP surface holds the shared engine
    T.create_task(engine, "shared",                  # agent authors on the SAME object
                  {"description": "shared", "criteria": [criterion("a", "A")]}, "alice")
    r = TestClient(app).get("/api/tasks/shared")
    assert r.status_code == 200 and r.json()["id"] == "shared"   # UI reads the agent's write


def test_the_verdict_reads_the_same_through_either_door():
    """`get_verdict` and `/api/tasks/{id}/verdict` answered with two different schemas.

    The verb carries state, currency, the delivery it validated and any refused reports; the endpoint
    returned the raw record. A caller moving from one door to the other crashed on `KeyError:
    'state'` (measured on the human door 2026-08-22: "same fact, two schemas")."""
    c = _client()
    c.post("/api/run/create_task", json={"task_id": "t1", "spec": {"description": "x",
           "criteria": [criterion("c1", "d")]}, "assignee": "user"})      # …the person's own goal, self-assigned
    c.post("/api/run/signal", json={"task_id": "t1", "signal": "ACCEPT", "source": "user"})
    c.post("/api/run/signal", json={"task_id": "t1", "signal": "DELIVER", "source": "user",
                                    "result": "did it"})
    c.post("/api/run/record_verdict", json={"task_id": "t1", "verdict": "PASS",
                                            "reviewer": "alice",
                                            # …naming the procedure the contract pins: a note that
                                            # does not say what was run is ⊥, not a PASS (§2.3).
                                            "observed": {"c1": {
                                                "note": "ran it, it printed what it should",
                                                "ran": [p.command for p in pinned("c1")]}}})
    door = c.get("/api/tasks/t1/verdict").json()
    verb = c.post("/api/run/get_verdict", json={"task_id": "t1"}).json()
    assert door == verb and door["state"] == "VALIDATING" and door["verdict"] == "PASS"
    assert door["current"] is True and door["delivered"] == "did it"


def test_graph_metrics_usage_and_actions_read_the_same_through_either_door():
    """One serializer per object (ortho audit, D-F16): each of these endpoints answered by hand — the holes as a bare
    list where the verb answers {holes, count}, the usage with its call count overwritten by the rows, the metrics with
    what a response model left undeclared dropped, the actions by a filter of their own and no reasons."""
    c = _client()
    c.post("/api/run/create_task", json={"task_id": "t1", "spec": {"description": "x",
           "criteria": [criterion("c1", "d")]}, "assignee": "dev"})
    run = lambda verb, **body: c.post(f"/api/run/{verb}", json=body).json()
    drop = lambda d: {k: v for k, v in d.items() if k != "project"}     # the run door names the scope; so does /usage
    page, verb = c.get("/api/graph").json(), run("get_graph", root_id="t1", whole=True)   # the page's read: the verb's
    # shaping of the root's whole subtree, less the frontier
    assert page["edges"] == verb["edges"] and [n["id"] for n in page["nodes"]] == [n["id"] for n in verb["nodes"]]
    assert "next" not in page
    # …the metrics as the verb's before its node lists are counted (`metrics_named`)
    assert T.metrics_named(None, c.get("/api/metrics").json(), None) == drop(run("metrics"))
    assert drop(c.get("/api/usage?detail=true").json()) == drop(run("usage", detail=True))
    assert drop(c.get("/api/tasks/t1/actions?role=dev").json()) == drop(run("available_actions", task_id="t1",
                                                                             agent="dev"))


def test_the_roster_answers_with_a_map_of_roles_and_nothing_else_in_it():
    """A note added beside the roles put a STRING where every reader expects a role config.

    The measurement arm's preflight iterates the roster and calls `.get("kind")` on each value; with
    the scope note mixed into the same map it died on `'str' object has no attribute 'get'`
    (2026-08-22 — my own change, caught by the arm within the minute). A map of roles is a map of
    roles; anything else about the roster sits beside it."""
    c = _client()
    out = c.get("/api/agents").json()
    assert set(out) == {"agents", "scope"} and isinstance(out["agents"], dict)
    assert all(isinstance(v, dict) for v in out["agents"].values())


def test_a_skipped_check_is_not_reported_passed_on_the_http_door():
    """`passed=True` beside `skipped=True` is fail-open, and the UI reads `passed`.

    The tool door had been fixed to send None there; this one had not, so the same check answered
    differently depending on which door you came in by (register 2026-08-22, finding 7)."""
    class _Skipped:   # a stand-in for CheckResult — it carries the whole record, `vacuous` included
        check_name, details, skipped, passed, vacuous = "CHECK-7", "no composition declared", True, True, False

    row = CheckResultOut.of(_Skipped())
    assert row.passed is None and row.verdict == "skipped"

    class _Unmet:
        check_name, details, skipped, passed, vacuous = "CHECK-1", "criterion c1 uncovered", False, False, False

    assert CheckResultOut.of(_Unmet()).verdict == "unmet"


def test_a_refusal_is_a_refusal_over_both_doors():
    """`record_verdict`'s refusal was exit code 1 over the CLI and HTTP 200 OK over the API.

    The verbs answer in several shapes for good reasons — a signal says `accepted`, a record says
    `recorded` — and each door read that its own way. Whether the act HAPPENED may not depend on
    which door you came in by (register 2026-08-22, finding 2)."""
    assert T.is_refusal({"recorded": False, "error": "a PASS needs what was observed"}) is True
    assert T.is_refusal({"accepted": False, "state": "VALIDATING", "error": "…"}) is True
    assert T.is_refusal({"error": "unknown task x"}) is True
    assert T.is_refusal({"accepted": True, "state": "DONE"}) is False
    assert T.is_refusal({"recorded": True}) is False

    # …and the DOORS answer different questions on purpose: this one is about the call (processed,
    # so 200 with the answer inside), the CLI's exit code is about the act (1, it did not happen).
    r = _client().post("/api/run/record_verdict",
                       json={"task_id": "nope", "verdict": "PASS", "reviewer": "dev"})
    assert r.status_code == 200 and T.is_refusal(r.json())


def test_the_audit_door_answers_with_the_time_it_stored():
    """WHEN a signal happened is the audit's first column (Thm 11), and a reader has no other source
    for it: the entries come back in one array, so order-in-the-array is all that is left if the
    stamp is missing. Reported from a live door as `ts: null` on every event; the stamp is in fact
    carried end to end — `AuditLog._to_row` writes `ts`, `_from_row` parses it back, and
    `audit_to_out` renames it to `timestamp` for the wire — so this pins the property rather than
    repairing it. The field the reporter looked for (`ts`) is the STORAGE spelling; the door's is
    `timestamp`, and nothing on this door has ever been called `ts`."""
    c = _client()
    c.post("/api/run/create_task", json={"task_id": "n", "spec": {"description": "x", "criteria": [criterion("c", "C")]},
                                         "assignee": "dev"})
    c.post("/api/run/signal", json={"task_id": "n", "signal": "ACCEPT", "source": "dev"})
    events = c.get("/api/audit").json()
    assert len(events) >= 2
    assert all(e.get("timestamp") for e in events)                 # not null, not absent
    assert "ts" not in events[0]                                   # one spelling on this door
    stamps = [datetime.fromisoformat(e["timestamp"]) for e in events]
    assert stamps == sorted(stamps)                                # the order is IN the data now


def test_every_act_names_the_project_it_acted_on():
    """A verb's answer that does not name its scope lets a typo mutate a stranger's graph in silence.

    `project` is optional on this door and falls back to the server-wide ACTIVE project — deliberate
    for single-project use, and invisible: measured on the human door, a `next_step` with no project
    returned a node from somebody else's graph, and a refused call answered about that graph too,
    with nothing in either body saying whose. Same defect the money total had (`/api/usage`), same
    owner for the answer (`_scope_name`)."""
    c = _client()
    acted = c.post("/api/run/create_task", json={"task_id": "n", "spec": {"description": "x", "criteria": [criterion("c", "C")]},
                                                 "assignee": "dev"})
    assert acted.json()["project"] == "default"
    # A REFUSAL IS AN ANSWER ABOUT A GRAPH TOO — it is the one a typo produces, so it needs the
    # scope most of all.
    refused = c.post("/api/run/edit_criteria", json={"task_id": "nope", "criteria": [],
                                                     "agent": "dev"})
    assert refused.status_code == 422 and refused.json()["project"] == "default"


def test_the_roster_verbs_name_no_project_because_they_are_about_none():
    """The roster is ONE server-wide file (`PROJECTLESS_VERBS`). Stamping a project onto its answer
    would be a scope claim about a graph the call never touched — the same lie in the other
    direction."""
    c = _client()
    assert "project" not in c.post("/api/run/list_agents", json={}).json()


def test_the_audit_door_carries_the_contract_each_assign_installed():
    """The one field `audit_to_out` DID drop.

    Inv-1/Inv-7: "every re-ASSIGN appends a VERSION to the append-only log … past versions live in
    the log". The entry carries that version (`AuditEntry.spec`, written because one session's
    `create_task` replaced another's live root and nothing anywhere could say what the original
    had been) — and this door's row never listed the field, so the version was reachable only from
    inside the process. A revision is exactly the event a reader comes to the audit for."""
    c = _client()
    c.post("/api/run/create_task", json={"task_id": "n", "spec": {"description": "first", "criteria": [criterion("c", "C")]},
                                         "assignee": "dev"})
    c.post("/api/run/revise", json={"task_id": "n", "spec": {"description": "revised", "criteria": [criterion("c", "C")]},
                                    "agent": "user"})      # …its issuer, the person who set dev's goal
    assigns = [e for e in c.get("/api/audit?task_id=n").json() if e["signal"] == "ASSIGN"]
    assert [json.loads(e["spec"])["description"] for e in assigns] == ["first", "revised"]


def test_the_http_door_lists_the_verbs_it_takes():
    """The door is ONE generated route, so an OpenAPI reader sees an untyped passthrough.

    A person arriving at this port with curl had to guess every verb name and every parameter from
    error strings (HTTP door, 2026-09-02) — the registry knew all of it and served none of it.
    """
    c = _client()
    d = c.get("/api/tools").json()
    assert d["count"] == len(TL.TOOLS)
    sig = next(t for t in d["tools"] if t["tool"] == "signal")
    assert sig["required"] == ["task_id", "signal"]   # …and no signer: the call's credential signs it
    assert sig["post"] == "/api/run/signal" and sig["project"] is True
    roster = next(t for t in d["tools"] if t["tool"] == "list_agents")
    assert roster["project"] is False, "the roster is server-wide and says so"
    # …and the WHOLE contract, because the closed enums a verb takes were otherwise discoverable
    # only by being refused — two round trips per verb (HTTP door, 2026-09-02).
    reg = next(t for t in d["tools"] if t["tool"] == "register_agent")
    assert "llm-validator" in reg["doc"], "the legal `kind` values are in the catalogue"
    assert len(reg["doc"]) > len(reg["what"]), "`what` is the first line; `doc` is the contract"
