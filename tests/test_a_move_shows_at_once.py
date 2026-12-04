"""After a signal sent from the panel, the panel and the graph show the node's new state with no further input (the author,
2026-12-02: «после нажатия сигнала … сам ui не рефрешится пока не нажмешь»). Measured in Chromium; every read of the
whole (graph, list, frontier, figures) is held back as a large graph's are, so a page that shows the move only behind them is late here too. The
time measured at the delivery is kept beside this file (a_move_shows_at_once.json): a record, not a bound."""
import json
import os
import time
from pathlib import Path

from tests.page_in_chromium import CY, browser, opened, served
from tests.test_a_persons_pass_over_a_failing_part_stands import _delivered

RECORD = Path(__file__).with_name("a_move_shows_at_once.json")
HELD_S = 30          # each whole read held back, far past a loaded machine's own read: shown before it, it came without


def test_the_panel_and_the_graph_show_a_move_with_no_further_click(tmp_path):
    e = _delivered(tmp_path)
    node = next(t for t in e.graph.all_tasks() if t.state.name == "VALIDATING")
    with served(e) as url, browser() as b:
        page = opened(b, f"{url}&task={node.id}")
        cancel = page.locator("#sidebar button.btn:text-is('Cancel')").first
        cancel.wait_for(timeout=30_000)
        page.wait_for_timeout(2500)
        before = page.locator("#sidebar .pn-status").first.inner_text()
        page.evaluate(f"""() => {{ const f = window.fetch.bind(window); window.fetch = async (u, o) => {{
            if (/api\//.test(String(u)) && !/api\/tasks\/|run\/signal/.test(String(u))) await new Promise(go => setTimeout(go, {HELD_S * 1000}));
            return f(u, o); }}; }}""")
        state = f"() => {CY}.getElementById('{node.id}').data('state')"
        was = page.evaluate(state)
        cancel.click()
        page.locator("#inline-form input, #inline-form textarea").first.fill("no longer needed")
        page.locator("#inline-form button[data-action='send-signal']").first.click()
        pressed, panel, graph = time.monotonic(), None, None
        while (panel is None or graph is None) and time.monotonic() - pressed < 2 * HELD_S:
            if panel is None and page.locator("#sidebar .pn-status").first.inner_text() != before:
                panel = time.monotonic() - pressed
            if graph is None and page.evaluate(state) not in (was, None):
                graph = time.monotonic() - pressed
            page.wait_for_timeout(20)
        said = {"whole_reads_held_s": HELD_S, "panel_s": panel and round(panel, 2), "graph_s": graph and round(graph, 2)}
        print(said)
        if os.environ.get("GFSO_RECORD"):
            RECORD.write_text(json.dumps(said) + "\n", encoding="utf-8")
        assert panel is not None and graph is not None and max(panel, graph) < HELD_S, said
