"""The one exception to «an objection releases nothing»: an obligation asked for the first time, whose every open line the
call files as a further case of what a pin runs, is residue, read at contact (§8.4: the pins' sample). On a split that label
opens a gate — there the demand is the decomposer's to secure (§9.7, §11.5) — so one unvoted call does not release it: a
second, asked those lines alone and told nothing of the first, must file them so too, or call them decided: neither then says
the demand is unprobed. Anything else it says, or no answer, holds the obligation. An atomic goal holds no gate on its words
(§8.3), and pays no call — save for the words of a go or a note, which gate there too, and are asked twice as a split's are; split later, what one call left to
contact there is asked anew by the two, and what no check decided there is held.

CONTROLS (each run, each red): the second call not asked → the split's tests; its plain objection taken as
agreement → theirs, its «decided» taken for none → its own; asked of an atomic goal's own words too → the leaf's count; not
asked of a go's or a note's there → theirs; `_on_one_word` naming nothing → the
split-since tests; what two calls filed not marked `agreed` → the asked-no-more."""
from __future__ import annotations

import json

import pytest

from gfso.core.types import AgentId
from gfso.critic import runner as R
from tests.support import REGISTER_SPLIT, make_engine, spec
from tests.test_a_split_is_admitted_over_its_answered_review import engine  # noqa: F401
from tests.test_an_objection_releases_nothing import DEMANDS, LISTED, _numbers, _open, node  # noqa: F401
from tests.test_an_obligation_is_decided_line_by_line import COUNTS, WHOLE, Port, _list
from tests.test_l2_gate import _BOTH, _KID, _plan as _split_in_one
from tests.test_l2_converges import GOAL, Reader, _kid, _record, _round, still
from tests.test_the_go_only_adds_to_the_plan import _plan
from tests.test_what_is_read_at_contact_reaches_him import CASE, LEAF, ROOT, Reader as Said, _go

FURTHER = {"kind": R.FURTHER}
#: what the second call may say of the lines it is asked, and whether that is agreement
SECOND = {"the same": (lambda ns: {"decided": [], "open": [{"n": n, "admits": "b", **FURTHER} for n in ns]}, True),
          "that they are decided": (lambda ns: {"decided": ns}, True),
          "decided, and objected to": (lambda ns: {"decided": ns, "open": [{"n": n, "admits": "b"} for n in ns]}, False),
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
        assert left[0]["raised"] == (["a", "b"] if second in ("no kind", "a condition no pin sets up", "decided, and objected to") else ["a"])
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


@pytest.mark.parametrize("act", ["go1.1", "note2.1"])
def test_an_atomic_goal_asks_twice_of_the_words_that_gate_it(node, act):  # noqa: F811
    """…a go's and a note's, those lines alone; the goal's own beside them keep their one call."""
    first = lambda p: {"decided": [], "open": [{"n": n, "admits": "a", **FURTHER} for n in _numbers(p)]}
    llm = Port(lambda p, nth: first(p) if nth == 1 else SECOND["no kind"][0](_numbers(p)))
    left = R._still_undecided(*node, llm, ({**WHOLE, "sentence": "goal1.1"}, {"obligation": "sorted", "admits": "x", "sentence": act}))
    assert _open(left) == ["sorted"] and _open(left.residue) == [WHOLE["obligation"]]
    assert _list(llm.asked(LISTED)[1]) == ["2. sorted"] and len(llm.calls) == 2


@pytest.mark.parametrize("shape", [LEAF, _plan()], ids=["leaf", "split"])
def test_a_gos_words_one_call_files_so_hold_it(monkeypatch, shape):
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
    assert e.graph.get_task(ROOT) is None and CASE["obligation"] in out["held_by_the_go"][0], out
    e.stop()


# — what an atomic goal left to contact, its goal split since —

def _split_since(e, gaps_kind, second):
    """A goal reviewed as a leaf, its one obligation left as `gaps_kind` files it; split, and reviewed again with `second`."""
    e.assign_task(ROOT, spec("the goal", "c1", "c2"), AgentId("user"))
    e.wait_idle()
    task = e.graph.get_task(ROOT)
    read = R._Reading()
    read.whole, read.words = (WHOLE,), {"read": [u["id"] for u in R._his(e, task)], "sentences": [], "unplaced": []}
    read.residue = ({**WHOLE, "carried": True, "rechecked": True, "kind": gaps_kind},)
    R.review_decomposition(e, ROOT, llm=Port(), read=lambda *_: R._as_the_roots(ROOT, read))
    e.decompose_task(ROOT, _KID, _BOTH, register=REGISTER_SPLIT)
    e.wait_idle()
    llm = Checker({"gaps": []}, second)
    R.review_decomposition(e, ROOT, llm=llm)
    rec = e.get_critique(ROOT)
    assert rec["measured"], rec.get("cause")
    return rec, [p for p in llm.prompts if LISTED in p]


class Checker(Reader):
    """…every criterion of the node read sufficient."""
    def complete(self, prompt, context=None, **kw):
        return super().complete(prompt, context, **kw) if "Assess EVERY parent criterion" not in prompt else json.dumps(
            {"criteria": [{"criterion": c, "verdict": "sufficient", "why": "read"} for c in ("c1", "c2")], "conflicts": []})


@pytest.fixture
def bare():
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    yield e
    e.stop()


@pytest.mark.parametrize("second, opens", [([still(("1", R.FURTHER))], False), ([still(("1", R.FURTHER)), still(("1", None))], True),
                                           ([still(("1", None))], True), ([still(decided=["1"])], None)],
                         ids=["two calls file it so", "the second does not", "a demand", "decided"])
def test_what_one_call_left_at_a_leaf_is_asked_again_once_the_goal_is_split(bare, second, opens):
    rec, asked = _split_since(bare, R.FURTHER, second)
    assert asked, "the label of one call opened the split's gate"
    assert _open(rec["undecided_obligations"]) == [WHOLE["obligation"]] * bool(opens)
    assert _open(rec["residue"]) == [WHOLE["obligation"]] * (opens is False) and rec["semantic_covered"] is not bool(opens)


def test_what_no_check_decided_at_a_leaf_is_held_once_the_goal_is_split(bare):
    """…left to contact because a leaf gates on none, filed by no call as anything: on a split it is a demand held open."""
    rec, _ = _split_since(bare, "", [still(("1", R.FURTHER))])
    assert _open(rec["undecided_obligations"]) == [WHOLE["obligation"]] and not rec["residue"] and not rec["semantic_covered"]


def test_it_is_held_where_what_decided_the_rest_moved_too(split):
    asked, kept = R._to_recheck(*split, {"goal_obligations": [WHOLE, COUNTS], "deciders": ["gone"],
                                        "goal_reading": {"open": [], "residue": [{**WHOLE, "kind": ""}]}})
    assert [bool(g.get("carried")) for g in asked] == [True, False] and not kept


def test_what_two_calls_filed_so_is_asked_no_more(bare):
    rec, _ = _split_since(bare, R.FURTHER, [still(("1", R.FURTHER))])
    llm = Checker({"gaps": []}, [still(("1", None))])
    R.review_decomposition(bare, ROOT, llm=llm)
    assert not [p for p in llm.prompts if LISTED in p] and _open(bare.get_critique(ROOT)["residue"]) == [WHOLE["obligation"]]
