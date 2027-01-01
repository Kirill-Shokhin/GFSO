"""No module the product runs reaches the two questions or their series: none imports them, by any path through what it imports, none
names where they lie, and planning, refining and reviewing a plan send neither.

CONTROLS (each run, each red): an import of them added to a module of `gfso/`, lazy or through another; their directory named in one."""
from pathlib import Path

import pytest

import gfso.decompose as d
from experiments.e5_two_questions import questions as Q, series
from tests.support import imports_of, module_reached
from tests.test_his_demand_is_not_cut_from_a_part import COUNTS, LIBRARY, NOT, Model, drafted, filed, folded, plans  # noqa: F401 — the fixture

REPO = Path(Q.__file__).resolve().parents[2]
HOME = Path(Q.__file__).resolve().parent


def module_file(name: str):
    at = REPO / name.replace(".", "/")
    return next((p for p in (at.with_suffix(".py"), at / "__init__.py") if p.exists()), None)


def reached(start: list) -> set:
    """Every file of the repository the files `start` import, and those do, at any depth of a function."""
    seen, todo = set(), list(start)
    while todo:
        if (py := todo.pop()) in seen:
            continue
        seen.add(py)
        for _, module, name in imports_of(py, REPO):
            parts = module_reached(REPO, module, name).split(".")
            todo += [p for n in range(1, len(parts) + 1) if (p := module_file(".".join(parts[:n])))]
    return seen


def test_no_module_of_the_product_reaches_them():
    product = sorted((REPO / "gfso").rglob("*.py"))
    assert len(product) > 50 and not [p for p in reached(product) if HOME in p.parents]
    # …and the walk does see an import: the series reaches the questions, and both the product
    assert {Path(Q.__file__).resolve(), REPO / "gfso" / "decompose" / "cuts.py"} <= reached([Path(series.__file__).resolve()])


def test_no_file_of_the_product_names_where_they_lie():
    """A text read by its path is reached with no import."""
    names = [HOME.name, Q.FIRST, Q.SECOND, Path(Q.FIRST).stem, Path(Q.SECOND).stem]
    texts = {p: p.read_text(encoding="utf-8", errors="ignore") for p in (REPO / "gfso").rglob("*")
             if p.suffix in (".py", ".md", ".txt", ".json", ".js", ".html", ".toml", ".yml", ".yaml")}
    assert texts and not [(p, n) for p, text in texts.items() for n in names if n in text]


def test_planning_refining_and_reviewing_send_neither(plans, monkeypatch):  # noqa: F811
    """A sentence taken out of a part, the case the two questions are for: the product asks its own."""
    plan, sent = drafted(), []
    for name in ("complete", "complete_structured"):
        real = getattr(Model, name)
        monkeypatch.setattr(Model, name, lambda self, *a, _real=real, **k: sent.append("\n".join(map(str, [*a, *k.values()]))) or _real(self, *a, **k))
    plans.author(plan, {LIBRARY: NOT})
    plans.refine(filed(plan), {LIBRARY: NOT}, folded(plan, COUNTS))
    assert any(d.STATED_PROMPT in x and LIBRARY[:-1] in x for x in sent) and any("DECOMPOSITION LEVEL UNDER CHECK" in x for x in sent)
    own = {x for q in (Q.FIRST, Q.SECOND) for goal in (True, False) for x in Q.text_of(q, goal).splitlines()}
    assert not [x for x in own for text in sent if x in text]


@pytest.mark.parametrize("name", ["STATED_PROMPT", "CUT_PROMPT", "NOTE_PROMPT"])
def test_the_products_questions_are_not_these(name):
    assert getattr(d, name) not in [Q.text_of(x, goal) for x in (Q.FIRST, Q.SECOND) for goal in (True, False)]
