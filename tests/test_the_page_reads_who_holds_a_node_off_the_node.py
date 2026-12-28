"""Who holds a node is the node's (§10.4): the page reads it off its holder's kind and its issuer, as the engine answers
them, and no project mode. What waits on a machine issuer is no call on the person; what waits on him is.

The graphs are a real engine's, read as `/api/graph`, `/api/tasks?summary=1` and `next_steps` serve them; the header is
the page's own, drawn under node."""
import json

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.config import SYSTEM, caller_id
from gfso.core.graph.model import consented_version, perform_key
from gfso.core.types import TaskId
from tests.engines import _admit, _chat, _engine, _goal, _kid, old_record
from tests.support import criterion
from tests.test_the_pages_moves_as_the_canon_has_them import pytestmark, run  # noqa: F401


@pytest.fixture(autouse=True)
def _no_l2(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")


def told(e, tid, sig, who):
    """`who`'s dispute or block on `tid`, the sweep that would answer a machine issuer's not run."""
    out = T.TOOLS["signal"](e, tid, sig, who, reason="its contract cannot hold")
    assert out.get("accepted"), out
    e.wait_idle()


def blocked(e, tid, who):
    assert T.TOOLS["signal"](e, tid, "ACCEPT", who).get("accepted")
    told(e, tid, "BLOCK", who)


def drawn(tmp_path, e, steps=False, names=("user",)):
    """The header over `e`'s graph as `user`, signing as `names`: its calls, whom each node waits on, whether each is a person's."""
    graph = T.graph_read(e, drawn=True)
    assert graph["mode"] is None
    front = T.TOOLS["next_steps"](e) if steps else {}
    dump = lambda x: json.dumps(x, default=str)
    return run(tmp_path, f"""const els = {{}}, sink = document;
globalThis.document = new Proxy({{}}, {{get: (t, k) => k === 'getElementById' ? id => els[id] ??= {{dataset: {{}}, innerHTML: ''}} : sink[k]}});
const {{S, issuerIsPerson, personHolds, whoOwes}} = await import(page('state.js')), {{drawHeader, startAsks}} = await import(page('header.js'));
S.tasks = {dump(T.tasks_read(e, e.all_tasks(), summary=True))}; S.graph = {dump(graph)};
S.me = {{name: 'user', signs_as: {dump(names)}}}; S.project = 'p'; S.runState = {dump(TL.run_state(e))};
const front = {dump(front)};
if (front.steps) S.steps = new Map(front.steps.map(x => [x.task_id, x]));
await drawHeader();
say({{person: S.tasks.filter(issuerIsPerson).map(t => t.id), held: S.tasks.filter(personHolds).map(t => t.id),
     on: Object.fromEntries(S.tasks.map(t => [t.id, whoOwes(t, 'issuer')])),
     calls: [...els['hd-needs'].innerHTML.matchAll(/class="need[^>]*data-id="([^"]+)"/g)].map(m => m[1]),
     goal: els['hd-goal'].innerHTML, asks: startAsks({{state: 'stopped'}})}});""")


@pytest.mark.parametrize("wait", ["CHALLENGE", "BLOCK"])
@pytest.mark.parametrize("holder, calls", [("exec-1", []), ("user", ["kid"]), ("engineering", [])])
def test_a_part_calls_him_only_where_its_answer_is_his(tmp_path, holder, calls, wait):
    e = _engine()
    _goal(e, kid_holder="exec-2", holder=holder)
    (told(e, "kid", "CHALLENGE", "exec-2") if wait == "CHALLENGE" else blocked(e, "kid", "exec-2"))
    said = drawn(tmp_path, e)
    assert said["calls"] == calls and ("kid" in said["person"]) == (holder != "exec-1"), said
    assert said["on"]["kid"] == holder and "kid" not in said["held"]


def test_a_graph_of_both_is_read_node_by_node(tmp_path):
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G"), criterion("h", "H")]},
                           assignee="user")
    _admit(e, "root", {**_kid("m", ["g"], criterion("k", "K")), "assignee": "exec-1"},
           {**_kid("p", ["h"], criterion("k", "K")), "assignee": "engineering"})
    for top, who in (("m", "exec-1"), ("p", "engineering")):
        assert T.TOOLS["signal"](e, top, "ACCEPT", who).get("accepted")
        _admit(e, top, {**_kid(f"{top}1", ["k"], criterion("x", "X")), "assignee": "exec-2"})
        told(e, f"{top}1", "CHALLENGE", "exec-2")
    said = drawn(tmp_path, e)
    assert said["calls"] == [], "p1 is its agent's to answer: nothing he could press"
    assert drawn(tmp_path, e, names=("user", "engineering"))["calls"] == [], "…nor where he owns the name, looking as himself"
    assert said["held"] == ["root", "p"] and sorted(said["person"]) == ["m", "p", "p1", "root"]
    assert "run-stop" in said["goal"] and "on what it holds" in said["asks"], "the system works a part of it"


def test_a_goal_the_system_accepts_is_read_by_the_engines_word_never_by_its_holder(tmp_path):
    e = _engine()
    _goal(e, kid_holder="exec-2", holder="exec-1")
    assert str(e.graph.issuer_of(TaskId("root"))) == SYSTEM
    told(e, "root", "CHALLENGE", "exec-1")
    assert drawn(tmp_path, e)["calls"] == [] and drawn(tmp_path, e, steps=True)["calls"] == []


def test_a_goal_a_person_issues_to_an_executor_is_his_to_answer(tmp_path):
    e = _engine()
    e.record_root_issuer(TaskId("root"), "user")
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]}, assignee="exec-1")
    told(e, "root", "CHALLENGE", "exec-1")
    for steps in (False, True):
        assert drawn(tmp_path, e, steps)["calls"] == ["root"]


def test_a_graph_people_hold_offers_no_stop_and_no_mode(tmp_path):
    e = _chat()
    _goal(e, kid_holder="user", holder="user")
    said = drawn(tmp_path, e)
    assert "run-stop" not in said["goal"] and "on what it holds" not in said["asks"]
    assert "mode" not in said["goal"], said["goal"]


@pytest.mark.parametrize("record, holder, calls", [("auto", "exec-1", []), ("semi", "user", ["kid"]), ("solo", "user", ["kid"])])
def test_a_project_an_earlier_build_recorded_a_mode_on_reads_by_its_nodes(tmp_path, record, holder, calls):
    e = _engine(record)
    _goal(e, kid_holder="exec-2", holder=holder)
    e.read_the_old_mode_record()
    told(e, "kid", "CHALLENGE", "exec-2")
    assert drawn(tmp_path, e)["calls"] == calls


def test_a_goal_stated_with_no_holder_named_is_held_as_the_form_says(tmp_path):
    """Nothing typed, nothing sent: created as written it is its caller's; planned by the system, an executor's."""
    sent = run(tmp_path, """const els = {}, sink = document;
globalThis.document = new Proxy({}, {get: (t, k) => k === 'getElementById' ? id => els[id] ??= {value: '', querySelectorAll: () => [], focus() {}} : sink[k]});
let sent; globalThis.fetch = async (url, o) => { sent ??= [String(url), JSON.parse(o.body)]; throw 0; };
const {createGoal} = await import(page('goal.js'));
document.getElementById('gp-title').value = 'a sorter'; document.getElementById('gp-desc').value = 'sort a file';
await createGoal(); say(sent);""")
    assert "create_task" in sent[0] and "assignee" not in sent[1], sent
    e = _engine()
    t = T.TOOLS["create_task"](e, "root", {**sent[1]["spec"], "criteria": [criterion("g", "G holds")]})
    assert t["assignee"] == caller_id(), t
    assert TL._the_goals_holder(_engine(), None, True) == "exec-1"


@pytest.mark.parametrize("hands", [None, "exec-1"])
def test_work_a_consent_gave_to_a_session_is_not_offered_to_its_holder(tmp_path, hands):
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]}, assignee="user")
    assert T.TOOLS["signal"](e, "root", "ACCEPT", "user").get("accepted")
    t = e.graph.get_task(TaskId("root"))
    e.graph.store_setting(perform_key("root"), json.dumps({"hands": hands, "on": consented_version(t)}))
    steps = TL.TOOLS["next_steps"](e)["steps"]
    html = run(tmp_path, f"""const {{S}} = await import(page('state.js')), {{actions}} = await import(page('panel.js'));
S.me = {{name: 'user', signs_as: ['user']}}; S.mySteps = new Map([['root', {json.dumps(steps, default=str)}]]);
say(actions({{d: {{id: 'root', state: 'EXECUTING'}}, acts: {json.dumps(T.available_actions(e, "root", "*"), default=str)}, vr: null}}));""")
    assert ('data-sig="DELIVER"' in html, 'data-sig="CANCEL"' in html) == (hands is None, True), (steps, html)


def test_a_move_the_system_makes_that_he_may_make_himself_is_offered_him(tmp_path):
    """On a goal the system accepts for him the page offered no CANCEL, though the door took it from him."""
    e = _engine()
    _goal(e, kid_holder="exec-2", holder="exec-1")
    acts = T.available_actions(e, "root", "*")
    assert (acts["performed_by"]["CANCEL"], acts["may"]["CANCEL"]) == (SYSTEM, "user"), acts
    html = lambda me: run(tmp_path, f"""const {{S}} = await import(page('state.js')), {{actions}} = await import(page('panel.js'));
S.me = {{name: '{me}', signs_as: ['{me}']}};
say(actions({{d: {{id: 'root', state: '{e.graph.get_state(TaskId("root")).name}'}}, acts: {json.dumps(acts, default=str)}, vr: null}}));""")
    assert 'data-sig="CANCEL"' in html("user") and 'data-sig="CANCEL"' not in html("engineering")
