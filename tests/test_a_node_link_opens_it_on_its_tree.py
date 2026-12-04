"""The address names the chosen node, and a link to a node opens it on its tree, not at the top (the author, 2026-12-04:
«переход по ссылке на ноду должен открывать ее сразу на дереве а не корень … переслать сославшись на ноду»). Measured in
Chromium on a 45-node plan of the shape of `rdl`: a node folded away at the top, one gathered into «N closed», one standing
at the top; what it drew at the delivery is kept beside this file (a_node_link_opens_it_on_its_tree.json)."""
import json
import os
from pathlib import Path

from datetime import datetime

from gfso.adapters.storage.memory import MemoryStorage
from gfso.core.graph.model import root_issuer_key
from gfso.core.types import AgentId, Criteria, DoneReason, Probe, Spec, State, Task, TaskId
from tests.page_in_chromium import CY, browser, opened, served
from tests.support import make_engine

A, E, O, D = State.ABANDONED, State.EXECUTING, State.OFFERED, State.DONE
#: (parent's name, the states of its parts) — rdl's shape on 2026-12-03
SHAPE = (("root", (A, A, E, E, E, E)), ("root.2", (O,) * 4 + (E,) * 4), ("root.3", (E, E, A, O, O, O, A, E, E)),
         ("root.4", (E, D, E, O)), ("root.5", (O,) * 3 + (E,) * 4), ("root.3.7", (A,) * 8 + (E,) * 2))

RECORD = Path(__file__).with_name("a_node_link_opens_it_on_its_tree.json")
#: (the node linked, the view it must open in) — a deep part folded at the top, a cancelled one gathered, a top part
LINKS = (("root.3.7.9", "root.3.7"), ("root.3.7.0", "closed:root.3.7"), ("root.2", ""),
         ("focus=root.2&task=root.3.7.9", "root.3.7"))   # …a link sent from another part: the node's own part


def _engine(shape):
    store, at = MemoryStorage(), datetime(2026, 12, 2)

    def node(i, parent, state):
        store.save_task(Task(TaskId(i), Spec(i, (Criteria("c", "c", check=(Probe("c", "true"),)),), name=f"a part named {i}"),
                             state=state, parent_id=TaskId(parent) if parent else None, assignee=AgentId("user"),
                             done_reason=DoneReason.PASS if state is D else DoneReason.CANCELLED if state is A else None,
                             created_at=at, state_entered_at=at))
    node("root", None, E)
    for parent, states in shape:
        for k, state in enumerate(states):
            node(f"{parent}.{k}", parent, state)
    store.store_setting(root_issuer_key(TaskId("root")), "user")
    return make_engine(storage=store), 1 + sum(len(s) for _, s in shape)


def _opened_at(b, url, link):
    node = link.split("task=")[-1]
    page = opened(b, f"{url}&{link}" if "task=" in link else f"{url}&task={link}")
    page.wait_for_function(f"() => {CY}.$(':selected').map(n => n.id()).includes('{node}')", timeout=15_000)
    page.wait_for_timeout(1000)
    seen = page.evaluate(f"""() => {{ const cy = {CY}, n = cy.getElementById('{node}'), p = n.renderedPosition(),
        q = new URLSearchParams(location.search);
        return {{focus: q.get('focus') || '', task: q.get('task'), drawn: n.length > 0,
                 in_sight: p.x > 0 && p.y > 0 && p.x < cy.width() && p.y < cy.height(),
                 panel: document.getElementById('sidebar')?.textContent.includes('a part named {node}') || false}}; }}""")
    page.close()
    return seen


def test_the_address_names_the_chosen_node_and_a_link_opens_it_on_its_tree(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    engine, n = _engine(SHAPE)
    with browser() as b, served(engine) as url:
        links = {node: _opened_at(b, url, node) for node, _ in LINKS}
        page = opened(b, url)
        page.wait_for_timeout(2500)
        x, y = page.evaluate(f"""() => {{ const q = {CY}.getElementById('root.4').renderedPosition(),
            r = document.getElementById('cy').getBoundingClientRect(); return [r.left + q.x, r.top + q.y]; }}""")
        page.mouse.click(x, y)
        page.wait_for_function("() => location.search.includes('task=root.4')", timeout=10_000)
        chosen = page.evaluate("() => location.search")
        page.locator("#sidebar button.pn-down[data-id='root.4']").first.click()
        page.wait_for_function("() => location.search.includes('focus=root.4')", timeout=10_000)
        page.go_back()
        page.wait_for_function("() => !location.search.includes('focus=')", timeout=10_000)
        page.wait_for_timeout(1000)
        back = page.evaluate(f"() => [location.search, {CY}.$(':selected').map(n => n.id())]")
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)
        let_go = page.evaluate("() => location.search")
        page.close()
    said = {"nodes": n, "links": links, "chosen": chosen, "back": back, "let_go": let_go}
    print(said)
    if os.environ.get("GFSO_RECORD"):
        RECORD.write_text(json.dumps(said, indent=1) + "\n", encoding="utf-8")
    for link, view in LINKS:
        s = links[link]
        assert s["focus"] == view and s["task"] == link.split("task=")[-1] and s["drawn"] and s["in_sight"] and s["panel"], said
    assert "task=root.4" in chosen and "task=" not in let_go, said
    # …an entry stepped back to names what is chosen there, or nothing
    assert ("task=" in back[0]) == bool(back[1]), said


def test_a_node_chosen_while_the_page_still_reads_is_named_at_once(tmp_path, monkeypatch):
    """The header's and the metrics' reads can take seconds on a large project; a node chosen meanwhile is in the address."""
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    engine, _ = _engine(SHAPE)
    with browser() as b, served(engine) as url:
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.add_init_script("""(() => { const f = window.fetch.bind(window); window.fetch = async (u, o) => {
            if (/api\/metrics/.test(String(u))) await new Promise(go => setTimeout(go, 6000)); return f(u, o); }; })()""")
        page.goto(url, wait_until="load")
        page.wait_for_function(f"() => {CY}?.getElementById('root.4').length > 0", timeout=15_000)
        page.wait_for_timeout(800)
        x, y = page.evaluate(f"""() => {{ const q = {CY}.getElementById('root.4').renderedPosition(),
            r = document.getElementById('cy').getBoundingClientRect(); return [r.left + q.x, r.top + q.y]; }}""")
        page.mouse.click(x, y)
        page.wait_for_timeout(500)
        at = page.evaluate("() => location.search")
        page.close()
    assert "task=root.4" in at, at
