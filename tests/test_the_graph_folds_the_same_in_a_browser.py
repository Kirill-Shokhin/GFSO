"""One plan folds the same at four window sizes, at the top and after going down into a part and back up, and a plan of at
most 20 nodes is drawn whole (the author, 2026-12-02: «спускаюсь вниз поднимаюсь наверх и опять»). Measured in Chromium on
a plan of the shape of the project he read (`rdl`, 45 nodes: each node's parent and state, no names); what it drew at the
delivery is kept beside this file (the_graph_folds_the_same.json)."""
import json
import os
from datetime import datetime
from pathlib import Path

from gfso.adapters.storage.memory import MemoryStorage
from gfso.core.graph.model import root_issuer_key
from gfso.core.types import AgentId, Criteria, DoneReason, Probe, Spec, State, Task, TaskId
from tests.page_in_chromium import CY, browser, opened, served
from tests.support import make_engine

RECORD = Path(__file__).with_name("the_graph_folds_the_same.json")
SIZES = ((1280, 720), (1500, 950), (1920, 1080), (2560, 1440))
A, E, O, D = State.ABANDONED, State.EXECUTING, State.OFFERED, State.DONE
#: (parent's name, the states of its parts) — rdl's shape on 2026-12-03
SHAPE = (("root", (A, A, E, E, E, E)), ("root.2", (O,) * 4 + (E,) * 4), ("root.3", (E, E, A, O, O, O, A, E, E)),
         ("root.4", (E, D, E, O)), ("root.5", (O,) * 3 + (E,) * 4), ("root.3.7", (A,) * 8 + (E,) * 2))
#: …and a small one, none of its nodes cancelled: a cancelled part is gathered into «N closed» on any plan
SMALL = (("root", (E,) * 6), ("root.3", (E, E, E, O, O, O, E, E, E)), ("root.3.7", (E, E, E)))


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


def _drawn(page):
    return page.evaluate(f"() => {CY}.nodes().map(n => n.id()).sort()")


def _seen(b, url, size, part):
    """The drawn nodes at the top, inside `part`, and at the top again — by the page's own double-click and Up."""
    page = opened(b, url, *size)
    page.wait_for_timeout(2500)
    top = _drawn(page)
    x, y = page.evaluate(f"""() => {{ const q = {CY}.getElementById('{part}').renderedPosition(),
        r = document.getElementById('cy').getBoundingClientRect(); return [r.left + q.x, r.top + q.y]; }}""")
    page.mouse.dblclick(x, y)
    page.wait_for_function(f"() => location.search.includes('focus={part}')", timeout=10_000)
    page.wait_for_timeout(2000)
    down = _drawn(page)
    page.locator(".cy-path .cy-up").click()
    page.wait_for_function("() => !location.search.includes('focus=')", timeout=10_000)
    page.wait_for_timeout(2000)
    up = _drawn(page)
    page.close()
    return {"top": top, "down": down, "up": up}


def test_a_plan_folds_the_same_on_every_screen_and_after_a_move(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    (big, n), (small, m) = _engine(SHAPE), _engine(SMALL)
    assert n == 45 and m <= 20
    with browser() as b:
        with served(big) as url:
            large = {f"{w}x{h}": _seen(b, url, (w, h), "root.3") for w, h in SIZES}
        with served(small) as url:
            little = {f"{w}x{h}": _seen(b, url, (w, h), "root.3") for w, h in SIZES}
    said = {"nodes": n, "drawn": {k: {p: len(x) for p, x in v.items()} for k, v in large.items()},
            "small_nodes": m, "small_drawn": {k: {p: len(x) for p, x in v.items()} for k, v in little.items()}}
    print(said)
    if os.environ.get("GFSO_RECORD"):
        RECORD.write_text(json.dumps(said, indent=1) + "\n", encoding="utf-8")
    assert all(v["top"] == v["up"] == large["1280x720"]["top"] for v in large.values()), said
    assert all(v["down"] == large["1280x720"]["down"] for v in large.values()), said
    # …folded: no part's part stands at the top; whole: the small plan's do
    assert not [i for i in large["1280x720"]["top"] if i.count(".") > 1], said
    standing = {"root"} | {f"{p}.{k}" for p, xs in SMALL for k, x in enumerate(xs) if x is not A}   # cancelled ones gather
    for v in little.values():
        assert v["top"] == v["up"] and standing <= set(v["top"]), said
