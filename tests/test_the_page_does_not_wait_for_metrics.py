"""The header and an open node's panel are drawn while the metrics read is held back, and one move made on the page costs one
read of the graph and one of the panel (the author, 2026-12-02: «граф грузится стабильно от 5 секунд»). Measured in Chromium;
the figures of the delivery are kept beside this file: a record, not a bound."""
import json
import os
import re
import threading
import time
from pathlib import Path

import pytest

from gfso.core.types import Signal, State, TaskId
from tests.page_in_chromium import browser, opened, served
from gfso.signin import PAGE
from tests.support import REGISTER, a_repository, criterion, make_engine
from tests.test_a_named_party_checks_a_seam import _call
from tests.test_a_persons_pass_over_a_failing_part_stands import _delivered

RECORD = Path(__file__).with_name("the_page_does_not_wait_for_metrics.json")
#: …a bound under the 5 s the page's old load gave up waiting after: at 8 s a page waiting on the metrics passed (critic)
HELD_S, BOUND_S = 12, 3
#: what the page holds of every node against what the server holds now, field by field — of the list the page reads (its summary)
DIFF = """async () => {
  const {S} = await import('/js/state.js');
  const t = await fetch('/api/tasks?summary=1').then(r => r.json()), by = xs => Object.fromEntries(xs.map(x => [x.id, x]));
  const a = by(S.tasks), b = by(t), out = [];
  for (const id of new Set([...Object.keys(a), ...Object.keys(b)]))
    for (const k of new Set([...Object.keys(a[id] || {}), ...Object.keys(b[id] || {})]))
      if (JSON.stringify((a[id] || {})[k]) !== JSON.stringify((b[id] || {})[k])) out.push([id, k]);
  return out; }"""
HOLD = f"""() => {{ const f = window.fetch.bind(window); window.fetch = async (u, o) => {{
    if (/api\/metrics/.test(String(u))) {{ window.held = (window.held || 0) + 1; await new Promise(go => setTimeout(go, {HELD_S * 1000})); }}
    return f(u, o); }}; }}"""


def test_header_and_panel_come_before_the_metrics_and_a_move_reads_once(tmp_path):
    e = _delivered(tmp_path)
    node = next(t for t in e.graph.all_tasks() if t.state.name == "VALIDATING")
    with served(e) as url, browser() as b:
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.add_init_script(f"({HOLD})()")
        began = time.monotonic()
        page.goto(f"{url}&task={node.id}", wait_until="load")
        page.locator("#sidebar .pn-status").first.wait_for(timeout=HELD_S * 2500)
        panel = time.monotonic() - began
        page.wait_for_function("() => document.querySelectorAll('.header .chip, .header .hd-left *').length > 0", timeout=HELD_S * 2500)
        header = time.monotonic() - began
        held = page.evaluate("() => window.held || 0")
        page.wait_for_timeout(16_000)
        seen = []
        page.on("request", lambda q: seen.append(q.url.split("?")[0].split("/api/")[-1]) if "/api/" in q.url else None)
        page.locator("#sidebar button.btn:text-is('Cancel')").first.click()
        page.locator("#inline-form textarea").first.fill("no longer needed")
        page.locator("#inline-form button[data-action='send-signal']").first.click()
        page.wait_for_timeout(9000)
        said = {"metrics_held_s": HELD_S, "panel_s": round(panel, 2), "header_s": round(header, 2), "metrics_reads_held": held,
                "graph_reads": seen.count("graph"), "panel_reads": seen.count(f"tasks/{node.id}")}
        print(said, seen)
        if os.environ.get("GFSO_RECORD"):
            RECORD.write_text(json.dumps(said) + "\n", encoding="utf-8")
        assert held and panel < BOUND_S and header < BOUND_S, said
        assert said["graph_reads"] == 1 and said["panel_reads"] == 1, (said, seen)


@pytest.mark.parametrize("who, act", [("SEAM", "Cancel"), ("SEAM", "Fail"), ("ROOT", "Cancel")])
def test_the_panel_after_a_move_says_what_a_fresh_load_says(tmp_path, who, act):
    """One read is not bought with a stale panel: its step and whom it waits on are the new state's."""
    e = _delivered(tmp_path)
    node = next(t for t in e.graph.all_tasks() if t.state.name == "VALIDATING") if who == "SEAM" else e.graph.get_task(TaskId("root"))
    with served(e) as url, browser() as b:
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.add_init_script(f"({HOLD})()")
        page.goto(f"{url}&task={node.id}", wait_until="load")
        page.locator(f"#sidebar button.btn:text-is('{act}')").first.click(timeout=30_000)
        for box in page.locator("#inline-form input[type=checkbox]").all():
            box.check()
        if page.locator("#inline-form textarea").count():
            page.locator("#inline-form textarea").first.fill("no longer needed")
        page.locator("#inline-form button[data-action='send-signal']").first.click()
        page.wait_for_timeout(9000)
        after = page.locator("#sidebar").inner_text()
        fresh = b.new_page(viewport={"width": 1440, "height": 900})
        fresh.goto(f"{url}&task={node.id}", wait_until="load")
        fresh.locator("#sidebar .pn-status").first.wait_for(timeout=30_000)
        fresh.wait_for_timeout(6000)
        assert after == fresh.locator("#sidebar").inner_text()


def test_a_move_no_transition_is_heard_of_reads_the_panel_once(tmp_path):
    """Recording a check moves no state: the graph and the panel are read once all the same."""
    e = _delivered(tmp_path)
    node = next(t for t in e.graph.all_tasks() if t.state.name == "VALIDATING")
    with served(e) as url, browser() as b:
        page = opened(b, f"{url}&task={node.id}")
        page.wait_for_timeout(6000)
        seen = []
        page.on("request", lambda q: seen.append(q.url.split("?")[0].split("/api/")[-1]) if "/api/" in q.url else None)
        page.route("**/api/run/signal*", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"accepted": True})))
        page.locator("#sidebar button.btn:text-is('Cancel')").first.click()
        page.locator("#inline-form textarea").first.fill("no transition comes")
        page.locator("#inline-form button[data-action='send-signal']").first.click()
        page.wait_for_timeout(8000)
        assert seen.count("graph") == 1 and seen.count(f"tasks/{node.id}") == 1, seen


def test_a_lost_panel_read_is_made_again(tmp_path):
    e = _delivered(tmp_path)
    node = next(t for t in e.graph.all_tasks() if t.state.name == "VALIDATING")
    with served(e) as url, browser() as b:
        page = opened(b, f"{url}&task={node.id}")
        page.wait_for_timeout(6000)
        before, lost = page.locator("#sidebar .pn-status").first.inner_text(), []

        def drop(r):
            if lost:
                return r.continue_()
            lost.append(1)
            r.abort()
        page.locator("#sidebar button.btn:text-is('Cancel')").first.click()
        page.locator("#inline-form textarea").first.fill("no longer needed")
        page.route(re.compile(rf"/api/tasks/{re.escape(node.id)}([?]|$)"), drop)
        page.locator("#inline-form button[data-action='send-signal']").first.click()
        page.wait_for_timeout(9000)
        assert lost and page.locator("#sidebar .pn-status").first.inner_text() != before


def test_the_moves_lost_from_the_panels_read_come_back(tmp_path):
    """Any of the panel's four reads lost is the read lost: without its moves the person had none."""
    e = _delivered(tmp_path)
    node = next(t for t in e.graph.all_tasks() if t.state.name == "VALIDATING")
    with served(e) as url, browser() as b:
        page = opened(b, f"{url}&task={node.id}")
        page.wait_for_timeout(6000)
        lost = []

        def drop(r):
            if lost:
                return r.continue_()
            lost.append(1)
            r.abort()
        page.locator("#sidebar button.btn:text-is('Fail')").first.click()
        page.locator("#inline-form input[type=checkbox]").first.check()
        page.route(re.compile(rf"/api/tasks/{re.escape(node.id)}/actions"), drop)
        page.locator("#inline-form button[data-action='send-signal']").first.click()
        page.wait_for_timeout(9000)
        assert lost and page.locator("#sidebar button.btn:text-is('Edit')").count(), page.locator("#sidebar button.btn").all_inner_texts()


def test_an_edit_reads_the_graph_and_the_panel_once(tmp_path):
    e = _delivered(tmp_path)
    node = next(t for t in e.graph.all_tasks() if t.state.name == "VALIDATING")
    with served(e) as url, browser() as b:
        page = opened(b, f"{url}&task={node.id}")
        page.wait_for_timeout(6000)
        page.locator("#sidebar .pn-foot button:text-is('Edit')").first.click()
        page.locator("#edit-max-iterations").fill("7")
        seen = []
        page.on("request", lambda q: seen.append(q.url.split("?")[0].split("/api/")[-1]) if "/api/" in q.url else None)
        page.locator("#edit-modal button[data-action='submit-edit']").click()
        page.wait_for_timeout(10_000)
        assert "run/revise" in seen and seen.count("graph") == 1 and seen.count(f"tasks/{node.id}") == 1, seen
        after = page.locator("#sidebar").inner_text()
        fresh = opened(b, f"{url}&task={node.id}")
        fresh.wait_for_timeout(6000)
        assert after == fresh.locator("#sidebar").inner_text()


def test_a_split_made_on_the_page_reads_at_most_twice_and_holds_what_the_server_holds(tmp_path, monkeypatch):
    """A split moves no state of its node; its new parts' lines and transitions are the same move. The graph is read at most
    twice (three times before): the server says the split's last «plan changed» after its part's transition, and a read begun
    before that line may miss it (critic, 12-04); so is the panel, which shows that plan. The page holds what the server holds."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    a_repository(tmp_path)
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    _call(PAGE, "create_task", e, "root", {"description": "g", "criteria": [criterion("g"), criterion("h")]}, assignee="user")
    with served(e) as url, browser() as b:
        page = opened(b, f"{url}&task=root")
        page.wait_for_timeout(6000)
        page.locator("#sidebar button:text-is('Decompose')").first.click()
        f = page.locator("#decompose-children .child-form").first
        f.locator(".dc-desc").fill("a part")
        f.locator(".dc-assignee").fill("bob")
        f.locator("button[data-action='child-criterion']").click()
        f.locator(".cr-check").first.click()
        for k, v in {".cr-name": "p", ".cr-desc": "p holds", ".pr-behaviour": "p", ".pr-command": "cat out.txt", ".pr-expect": "done"}.items():
            f.locator(k).first.fill(v)
        for c in ("g", "h"):
            page.locator(f"#decompose-mappings select[data-crit='{c}']").select_option("0")
        page.locator("#dc-denial-p").fill("0.2")
        page.locator("#dc-denial-why").fill("an estimate")
        seen = []
        page.on("request", lambda q: seen.append(q.url.split("?")[0].split("/api/")[-1]) if "/api/" in q.url else None)
        page.locator("#decompose-modal button[data-action='submit-decompose']").click()
        page.wait_for_timeout(10_000)
        assert "run/decompose" in seen and seen.count("graph") <= 2 and seen.count("tasks/root") <= 2, seen
        assert not page.evaluate(DIFF)
        after = page.locator("#sidebar").inner_text()
        fresh = opened(b, f"{url}&task=root")
        fresh.wait_for_timeout(6000)
        assert after == fresh.locator("#sidebar").inner_text()


@pytest.mark.parametrize("delay", [0.05, 0.2])
def test_another_partys_change_beside_a_move_made_here_is_shown(tmp_path, delay):
    """Reading once is not bought by hiding news: another party's change to the moved node, landing just after the move's
    answer, is on the page without a reload (critic, 12-05: it stayed stale until the next move)."""
    e = _delivered(tmp_path)
    node = next(t for t in e.graph.all_tasks() if t.state.name == "VALIDATING")
    with served(e) as url, browser() as b:
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.add_init_script(f"({HOLD})()")
        page.goto(f"{url}&task={node.id}", wait_until="load")
        page.locator("#sidebar .pn-status").first.wait_for(timeout=30_000)
        page.wait_for_timeout(6000)
        change = lambda: e._storage.update_task(TaskId(str(node.id)), max_iterations=9, assignee="intruder")

        def answered(r):
            resp = r.fetch()
            threading.Timer(delay, change).start()
            r.fulfill(response=resp)
        page.route("**/api/run/signal*", answered)
        page.locator("#sidebar button.btn:text-is('Cancel')").first.click()
        page.locator("#inline-form textarea").first.fill("no longer needed")
        page.locator("#inline-form button[data-action='send-signal']").first.click()
        page.wait_for_timeout(9000)
        assert not page.evaluate(DIFF)


def test_a_move_made_here_hides_no_later_news_of_its_node(tmp_path):
    e = _delivered(tmp_path)
    node = next(t for t in e.graph.all_tasks() if t.state.name == "VALIDATING")
    with served(e) as url, browser() as b:
        page = opened(b, f"{url}&task={node.id}")
        page.wait_for_timeout(6000)
        page.locator("#sidebar .pn-foot button:text-is('Edit')").first.click()
        page.locator("#edit-max-iterations").fill("7")
        page.locator("#edit-modal button[data-action='submit-edit']").click()
        page.wait_for_timeout(15_000)
        e._events.emit_transition(TaskId(str(node.id)), State.VALIDATING, State.VALIDATING, list(Signal)[0])
        time.sleep(0.05)
        e._storage.update_task(TaskId(str(node.id)), assignee="intruder")
        page.wait_for_timeout(9000)
        assert not page.evaluate(DIFF)


def test_another_partys_change_right_after_the_moves_panel_read_reaches_the_panel(tmp_path):
    """The panel, like the graph, is read again for news that came after its read began (critic, 12-05: it showed the old
    executor until a reload)."""
    e = _delivered(tmp_path)
    node = next(t for t in e.graph.all_tasks() if t.state.name == "VALIDATING")
    change = lambda: e._storage.update_task(TaskId(str(node.id)), assignee="intruder")
    with served(e) as url, browser() as b:
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.add_init_script(f"({HOLD})()")
        page.goto(f"{url}&task={node.id}", wait_until="load")
        page.locator("#sidebar .pn-status").first.wait_for(timeout=30_000)
        page.wait_for_timeout(6000)
        sent, done = [], []

        def panel(r):
            if not sent or done:
                return r.continue_()
            done.append(1)
            resp = r.fetch()
            change()
            r.fulfill(response=resp)
        page.route(re.compile(rf"/api/tasks/{re.escape(str(node.id))}([?]|$)"), panel)
        page.on("request", lambda q: sent.append(1) if "run/signal" in q.url else None)
        page.locator("#sidebar button.btn:text-is('Cancel')").first.click()
        page.locator("#inline-form textarea").first.fill("no longer needed")
        page.locator("#inline-form button[data-action='send-signal']").first.click()
        page.wait_for_timeout(10_000)
        side = page.locator("#sidebar").inner_text()
        fresh = opened(b, f"{url}&task={node.id}")
        fresh.wait_for_timeout(6000)
        assert done and not page.evaluate(DIFF) and side == fresh.locator("#sidebar").inner_text()
