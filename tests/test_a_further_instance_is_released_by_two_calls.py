"""The one exception to «an objection releases nothing»: an obligation asked for the first time, whose every open line the
call files as a further case of what a pin runs, is residue, read at contact (§8.4: the pins' sample). On a split that label
opens a gate — there the demand is the decomposer's to secure (§9.7, §11.5) — so one unvoted call does not release it: a
second, asked those lines alone and told nothing of the first, must file them so too. Anything else it says, or no answer,
holds the obligation. An atomic goal holds no gate on its words (§8.3), and pays no call.

CONTROLS (each run, each red): the second call not asked → the split's tests; its «decided» or its plain objection taken as
agreement → theirs; asked at an atomic goal too → the leaf's count."""
from __future__ import annotations

import pytest

from gfso.critic import runner as R
from tests.support import make_engine
from tests.test_a_split_is_admitted_over_its_answered_review import engine  # noqa: F401
from tests.test_an_objection_releases_nothing import DEMANDS, LISTED, _numbers, _open, node  # noqa: F401
from tests.test_an_obligation_is_decided_line_by_line import COUNTS, WHOLE, Port, _list
from tests.test_l2_gate import _plan as _split_in_one
from tests.test_l2_converges import GOAL, Reader, _kid, _record, _round, still
from tests.test_the_go_only_adds_to_the_plan import _plan
from tests.test_what_is_read_at_contact_reaches_him import CASE, LEAF, ROOT, Reader as Said, _go

FURTHER = {"kind": R.FURTHER}
#: what the second call may say of the lines it is asked, and whether that is agreement
SECOND = {"the same": (lambda ns: {"decided": [], "open": [{"n": n, "admits": "b", **FURTHER} for n in ns]}, True),
          "that they are decided": (lambda ns: {"decided": ns}, False),
          "no kind": (lambda ns: {"decided": [], "open": [{"n": n, "admits": "b"} for n in ns]}, False),
          "a condition no pin sets up": (lambda ns: {"decided": [], "open": [{"n": n, "admits": "b", "kind": R.KINDS[0]} for n in ns]}, False),
          "nothing of them": (lambda ns: {"decided": []}, False),
          "no line's name": (lambda ns: {"decided": [], "open": [{"n": "his words", "admits": "b", **FURTHER}]}, False)}


@pytest.fixture
def gate(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")


@pytest.fixture
def split():
    """A node split into one child."""
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    _split_in_one(e)
    assert e.graph.get_active_children(ROOT)
    yield e, e.graph.get_task(ROOT)
    e.stop()


def _labelled(second=None, n="1"):
    """The first call decides all but line `n`, filed as a further case; the second, where asked, says `second`."""
    first = lambda p: {"decided": [k for k in _numbers(p) if k != n], "open": [{"n": n, "admits": "a", **FURTHER}]}
    return Port(lambda p, nth: first(p) if nth == 1 or second is None else second(_numbers(p)))


def test_an_atomic_goals_is_released_by_its_one_call(node):  # noqa: F811
    llm = _labelled()
    left = R._still_undecided(*node, llm, (WHOLE, COUNTS))
    assert not left and _open(left.residue) == [WHOLE["obligation"]] and len(llm.calls) == 1


@pytest.mark.parametrize("second", SECOND)
def test_a_splits_is_released_where_a_second_call_files_it_so(split, second):
    says, agrees = SECOND[second]
    llm = _labelled(says, n="4")
    left = R._still_undecided(*split, llm, (WHOLE, COUNTS))
    asked = llm.asked(LISTED)
    assert _list(asked[1]) == [f"## {COUNTS['obligation']}", f"4. {R.REST}"], "the second was asked more than the label"
    assert _open(left) == ([] if agrees else [COUNTS["obligation"]]) and _open(left.residue) == ([COUNTS["obligation"]] if agrees else [])
    if not agrees:
        assert left[0]["raised"] == (["a", "b"] if second in ("no kind", "a condition no pin sets up") else ["a"])
        assert "a second" in left[0]["admits"]


def test_a_split_pays_nothing_where_no_label_appears(split):
    llm = Port()
    assert not R._still_undecided(*split, llm, (WHOLE, COUNTS)) and len(llm.calls) == 1
    held = _labelled()
    assert _open(R._still_undecided(*split, held, ({**WHOLE, "carried": True},))) and len(held.asked(LISTED)) == 1, "a held one never leaves so"


@pytest.mark.parametrize("demand", DEMANDS)
def test_a_real_demand_one_call_misfiled_holds_a_splits_gate(split, demand):
    said = DEMANDS[demand]
    g = {"obligation": demand, "admits": said[2], "clauses": [{"clause": said[0], "admits": said[2]}]}
    left = R._still_undecided(*split, _labelled(SECOND["no kind"][0]), (g,))
    assert _open(left) == [demand] and not left.residue


def test_a_parts_obligation_holds_the_split_where_the_second_call_differs(gate, engine, monkeypatch):  # noqa: F811
    labelled = still(("1", R.FURTHER), decided=["2"])
    key = "undecided: [k1] it logs its errors"
    assert _round(engine, monkeypatch, _kid(), Reader(GOAL, [labelled, still(("1", None))])) == [key]


def test_a_parts_obligation_both_calls_file_so_is_residue(gate, engine, monkeypatch):  # noqa: F811
    labelled = still(("1", R.FURTHER), decided=["2"])
    assert _round(engine, monkeypatch, _kid(), Reader(GOAL, [labelled])) == []
    assert _open(_record(engine)["residue"]) == ["[k1] it logs its errors"]


@pytest.mark.parametrize("shape, lands", [(LEAF, True), (_plan(), False)], ids=["leaf", "split"])
def test_a_gos_words_one_call_files_so_land_on_a_leaf_alone(monkeypatch, shape, lands):
    class Once(Said):
        """…filed as a further case by the first call, a plain demand by every later one."""
        def __init__(self):
            super().__init__()
            self.kind = R.FURTHER

        def complete(self, prompt, context=None, **kw):
            out = super().complete(prompt, context, **kw)
            if LISTED in prompt:
                self.kind = None
            return out
    e, out = _go(monkeypatch, shape, said="Sort stably.", llm=Once())
    assert (e.graph.get_task(ROOT) is not None) == lands and bool(out.get("held_by_the_go")) != lands, out
    assert not lands or _open(e.get_critique(ROOT)["residue"]) == [CASE["obligation"]]
    e.stop()
