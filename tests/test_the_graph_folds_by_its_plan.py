"""Whether a plan's parts stand folded is decided by the plan alone — how many nodes it holds — never by the canvas nor by
which of its parts are settled, so one plan reads the same on every screen, after every move and as its work closes (the
author, 2026-12-02: «перестали сворачиваться ноды и весь граф вываливается целиком … спускаюсь вниз поднимаюсь наверх и
опять»). The page's fold
module runs under node (tests/page_in_node.mjs); the drawing on a real canvas is the seam's browser check."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="the page's modules run under node")


def plan(parts, each):
    """A goal with `parts` parts of `each` parts apiece: 1 + parts·(1 + each) nodes, three levels."""
    nodes = [{"id": "root", "parent_id": None}]
    for i in range(parts):
        nodes.append({"id": f"p{i}", "parent_id": "root"})
        nodes += [{"id": f"p{i}.{j}", "parent_id": f"p{i}"} for j in range(each)]
    return nodes


def folded(tmp_path, nodes):
    script = tmp_path / "case.mjs"
    script.write_text(f"""import {{page, say}} from {json.dumps((HERE / 'page_in_node.mjs').as_uri())};
const {{planChanged, decide, foldInto}} = await import(page('fold.js'));
const nodes = {json.dumps(nodes)};
planChanged(nodes); decide(nodes);
const rep = foldInto(nodes);
say(Object.keys(rep).filter(id => rep[id] !== id).sort());""", encoding="utf-8")
    out = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_a_plan_of_more_than_twenty_nodes_folds_its_parts_parts(tmp_path):
    nodes = plan(5, 8)                                    # 46 nodes, rdl's size
    assert folded(tmp_path, nodes) == sorted(n["id"] for n in nodes if n["id"].count("."))


def test_a_plan_of_twenty_or_fewer_stands_whole(tmp_path):
    assert folded(tmp_path, plan(4, 3)) == []             # 17 nodes


def test_a_plan_whose_work_closes_keeps_its_fold(tmp_path):
    """States do not enter: the same 46 nodes all settled fold as they did at work."""
    nodes = [{**n, "state": "DONE"} for n in plan(5, 8)]
    assert len(folded(tmp_path, nodes)) == 40


def test_a_part_counts_its_own_nodes_not_those_drawn_from_outside(tmp_path):
    nodes = plan(4, 3) + [{"id": f"x{i}", "parent_id": None, "outside": True} for i in range(10)]   # 17 + 10 stubs
    assert folded(tmp_path, nodes) == []


def test_two_levels_never_fold(tmp_path):
    assert folded(tmp_path, plan(40, 0)) == []


def test_the_decision_takes_no_canvas(tmp_path):
    """The old rule's inputs are gone: `decide` reads the plan alone, and nothing is kept per viewer and canvas."""
    src = (HERE.parent / "gfso" / "web" / "js" / "fold.js").read_text(encoding="utf-8")
    graph = (HERE.parent / "gfso" / "web" / "js" / "graph.js").read_text(encoding="utf-8")
    assert "decidedBefore" not in src + graph and "localStorage" not in src
    assert "decide(g.nodes);" in graph
