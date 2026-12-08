"""A part a split creates is validated by the work it carries on, not by what a sibling delivered under its parent.

Its criteria validate its own result and are written before its work — criteria fixed before the work (§12.14) — so a
sibling's delivery on another criterion asks no derivation of it (`Engine._split_unblind`). One that carries a
delivered node's work on — naming it to replace, taking over its coverage, or covering a criterion beside it — is
written with that work in hand and owes its derivation, as a delivered child re-issued with a new pin does. A standing part the act makes carry delivered
work it did not carry has its standing pins, and those of the parts below it, read as written now.
"""
from __future__ import annotations

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso import issuer as I
from gfso.core.types import TaskId
from tests.support import criterion
from tests.test_a_re_pin_is_written_blind_to_the_delivered_work import FITTED, PIN, SIX, _derive, _two_parts
from tests.test_the_mode_decides_who_holds_what import _RISK, _engine, _kid

PINNED_7 = {**SIX, "check": [FITTED]}


def _split(e, kid, **kw):
    return T.decompose(e, "root", [{**kid, "assignee": "engineering"}], accepted_risks=_RISK, agent="engineering", **kw)


def _expects(e, node):
    t = e.graph.get_task(TaskId(node))
    return t and [p.expect for p in t.spec.criteria[0].check]


def test_a_new_part_beside_a_delivered_sibling_lands_with_no_derivation(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    assert e.work_stands("root"), "`a` delivered under the parent"
    _split(e, _kid("c", ["tb"], PINNED_7, description="part c"))
    assert _expects(e, "c") == ["7"]


@pytest.mark.parametrize("how", ["replaces", "takes_over"])
def test_a_new_part_carrying_a_delivered_nodes_work_owes_its_derivation(monkeypatch, how):
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    with pytest.raises(ValueError, match="derived_by"):     # …named to replace `a`, or given `a`'s coverage as it drops
        if how == "replaces":
            _split(e, {**_kid("c", ["tb"], PINNED_7, description="part c"), "replaces": ["a"]}, drops=["a"])
        else:
            _split(e, _kid("c", ["ta"], PINNED_7, description="part c"), drops=["a"])
    assert e.graph.get_task(TaskId("c")) is None


def _covers(e, node):
    return sorted(m.criterion_name for m in e.graph.get_task(TaskId("root")).criterion_mappings
                  if str(m.child_id) == node)


@pytest.mark.parametrize("how", ["named_again", "mappings"])
def test_a_standing_part_given_a_delivered_nodes_coverage_has_its_pins_read_as_new(monkeypatch, how):
    """Two steps (critic's): `c` lands beside the delivered `a`, carrying nothing; then the act dropping `a` gives `c`
    its coverage — `c` named again unchanged, or only mapped. Its pin, written before `a`'s work was its to validate, now
    validates it: read as written now, refused without a derivation."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    _split(e, _kid("c", ["tb"], PINNED_7, description="part c"))
    with pytest.raises(ValueError, match="derived_by"):
        if how == "named_again":
            _split(e, _kid("c", ["ta"], PINNED_7, description="part c"), drops=["a"])
        else:
            T.decompose(e, "root", [], mappings=[{"criterion_name": "ta", "child_id": "c"}], drops=["a"],
                        accepted_risks=_RISK, agent="engineering")
    assert _covers(e, "c") == ["tb"] and _expects(e, "a") == ["6"]


def test_a_new_part_beside_a_delivered_sibling_on_its_criterion_owes_its_derivation(monkeypatch):
    """Critic's finding: `c` covers `ta` beside the delivered `a`, which stays — its check of `ta` validates `a`'s work from
    the moment it covers it, so it is read then; dropping `a` later finds nothing new to read."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    with pytest.raises(ValueError, match="derived_by"):
        _split(e, _kid("c", ["ta"], PINNED_7, description="part c"))
    assert e.graph.get_task(TaskId("c")) is None


def test_a_part_covering_beside_a_sibling_re_pins_blind_once_the_sibling_delivers(monkeypatch):
    """`c` covers `ta` beside `a` before `a`'s work exists — written blind, it lands; once `a` delivers, `c`'s check
    of `ta` validates that work, and `c`'s own re-pin is read though `c` delivered nothing (`Engine._carries`)."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("ta", "A")]},
                           assignee="engineering")
    e.wait_idle()
    assert T.signal(e, "root", "ACCEPT", "engineering").get("accepted")
    T.decompose(e, "root", [{**_kid(k, ["ta"], SIX, description=f"part {k}"), "assignee": "engineering"} for k in "ac"],
                accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    assert _expects(e, "a") == _expects(e, "c") == ["6"]
    for sig, kw in (("ACCEPT", {}), ("DELIVER", {"result": "done"})):
        assert T.signal(e, "a", sig, "engineering", **kw).get("accepted"), sig
        e.wait_idle()
    out = TL.TOOLS["edit_criteria"](e, "c", [PINNED_7], agent="engineering")
    assert "derived_by" in str(out.get("error")), out
    assert _expects(e, "c") == ["6"]


@pytest.mark.parametrize("state", ["validating", "reworking"])
def test_a_part_of_a_delivered_node_validates_that_delivery(monkeypatch, state):
    """Critic's: `a` delivered — awaiting its verdict, or reworked after a FAIL — and split: the part's criterion maps
    down from `a`'s, so `a`'s own delivery is the work it validates (`blind.validated`, the nodes above it)."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    if state == "reworking":
        assert T.signal(e, "a", "FAIL", "engineering", failed_criteria=["g"]).get("accepted")
        e.wait_idle()
    with pytest.raises(ValueError, match="derived_by"):
        T.decompose(e, "a", [{**_kid("a1", ["g"], PINNED_7, description="a's part"), "assignee": "engineering"}],
                    accepted_risks=_RISK, agent="engineering")
    assert e.graph.get_task(TaskId("a1")) is None


def _three_parts(c_covers):
    """`a` on `ta`, `c` on `c_covers`, `b` on `tb`; only `a` delivered. All held by `engineering`, an agent under its own
    name, as `_two_parts` — no machine, whose roles the door locks (§10.4)."""
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("ta", "A"), criterion("tb", "B")]},
                           assignee="engineering")
    e.wait_idle()
    assert T.signal(e, "root", "ACCEPT", "engineering").get("accepted")
    T.decompose(e, "root", [{**_kid(k, cs, SIX, description=f"part {k}"), "assignee": "engineering"}
                            for k, cs in (("a", ["ta"]), ("c", c_covers), ("b", ["tb"]))],
                accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    assert all(_expects(e, k) == ["6"] for k in "acb")
    for sig, kw in (("ACCEPT", {}), ("DELIVER", {"result": "done"})):
        assert T.signal(e, "a", sig, "engineering", **kw).get("accepted"), sig
        e.wait_idle()
    return e


@pytest.mark.parametrize("c_covers", [["ta", "tb"], ["ta"]], ids=["c_on_both", "c_on_ta"])
def test_coverage_beside_is_read_per_criterion_never_followed_to_another(monkeypatch, c_covers):
    """Critic's: `c` covers `ta` beside the delivered `a`, and `tb` beside `b`. `b`'s check validates `tb`, which `a` does
    not cover: `b`'s re-pin and a new `d` on `tb` owe nothing — through `c` or without it."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _three_parts(c_covers)
    assert e.work_stands("c") and not e.work_stands("b")
    out = TL.TOOLS["edit_criteria"](e, "b", [PINNED_7], agent="engineering")
    assert not out.get("error"), out
    _split(e, _kid("d", ["tb"], PINNED_7, description="part d"))
    assert _expects(e, "b") == ["7"] and _expects(e, "d") == ["7"]


def _map(e, *pairs, unmap=(), derive=False):
    """A mapping-only act on the root: `pairs` added, `unmap` taken out — `b`'s 6 derived where `derive`."""
    pin = lambda d: [{"criterion_name": c, "child_id": k} for c, k in d]
    with I.deriving([_derive(PIN, PIN["command"])] if derive else []):
        T.decompose(e, "root", [], mappings=pin(pairs), unmap=pin(unmap), accepted_risks=_RISK, agent="engineering")
    e.wait_idle()


@pytest.mark.parametrize("route", ["one_act", "two_acts"])
def test_a_delivered_part_moved_off_a_criterion_is_still_validated_on_it(monkeypatch, route):
    """Critic's: the delivered `a` moved off `ta` while it stays live — in one act (`a` and `b` swap criteria) or in two
    (`b` given `ta`, then `a` moved to `tb`). `a`'s delivery on `ta` does not stop being the work `ta` validates: a new `c`
    on `ta`, and `b`'s re-pin, are read."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    if route == "one_act":
        _map(e, ("tb", "a"), ("ta", "b"), unmap=[("ta", "a"), ("tb", "b")], derive=True)
    else:
        _map(e, ("ta", "b"), derive=True)
        _map(e, ("tb", "a"), unmap=[("ta", "a")])
    assert _covers(e, "a") == ["tb"] and "ta" in _covers(e, "b")
    with pytest.raises(ValueError, match="derived_by"):
        _split(e, _kid("c", ["ta"], PINNED_7, description="part c"))
    assert e.graph.get_task(TaskId("c")) is None
    out = TL.TOOLS["edit_criteria"](e, "b", [PINNED_7], agent="engineering")
    assert "derived_by" in str(out.get("error")), out
    assert _expects(e, "b") == ["6"]


def test_a_standing_part_a_delivered_node_is_mapped_beside_carries_its_work(monkeypatch):
    """`a`, delivered, is mapped onto `tb` beside `b`, the act naming only the mapping: `b`'s standing pin now validates
    `a`'s work — read as written now; derived, it lands."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    beside = lambda: T.decompose(e, "root", [], mappings=[{"criterion_name": "tb", "child_id": "a"}],
                                 accepted_risks=_RISK, agent="engineering")
    with pytest.raises(ValueError, match="derived_by"):
        beside()
    assert _covers(e, "a") == ["ta"]
    with I.deriving([_derive(PIN, PIN["command"])]):
        beside()
    assert _covers(e, "a") == ["ta", "tb"]


def test_a_cancelled_nodes_coverage_given_to_a_standing_part_reads_its_pins(monkeypatch):
    """The CANCEL route: `c` lands on `tb`; the delivered `a` is cancelled; its `ta` then mapped onto `c` — read."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    _split(e, _kid("c", ["tb"], PINNED_7, description="part c"))
    out = T.signal(e, "a", "CANCEL", str(e.graph.issuer_of(TaskId("a"))), reason="not wanted")
    e.wait_idle()
    assert out.get("accepted"), out
    with pytest.raises(ValueError, match="derived_by"):
        T.decompose(e, "root", [], mappings=[{"criterion_name": "ta", "child_id": "c"}], accepted_risks=_RISK,
                    agent="engineering")
    assert _covers(e, "c") == ["tb"]


def test_a_part_below_a_node_newly_carrying_delivered_work_is_read_as_new(monkeypatch):
    """`b1` was pinned under `b` while `b` carried nothing; `b` then takes over the delivered `a`'s coverage: `b1`'s pin
    validates `a`'s work through its line, and is read as written now."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    assert T.signal(e, "b", "ACCEPT", "engineering").get("accepted")
    e.wait_idle()
    T.decompose(e, "b", [{**_kid("b1", ["g"], PINNED_7, description="b's part"), "assignee": "engineering"}],
                accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    assert _expects(e, "b1") == ["7"]
    with I.deriving([_derive(PIN, PIN["command"])]), pytest.raises(ValueError, match="not the expectation '7'"):
        T.decompose(e, "root", [], mappings=[{"criterion_name": "ta", "child_id": "b"}], drops=["a"],
                    accepted_risks=_RISK, agent="engineering")       # …`b`'s 6 derived and shown, `b1`'s 7 not
    assert _covers(e, "b") == ["tb"]


def test_a_delivered_part_re_issued_with_a_new_pin_owes_its_derivation(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    with pytest.raises(ValueError, match="derived_by"):
        _split(e, _kid("a", ["ta"], PINNED_7, description="part a"))
    assert _expects(e, "a") == ["6"]


def test_a_new_part_on_a_criterion_nobody_ever_delivered_on_owes_nothing(monkeypatch):
    """The honest case at its widest: the parent gains a criterion `tc` nobody covered or delivered on; a new `d` on it
    lands with a pin and no derivation — and so does a new part one level down, under the undelivered `b`."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = _two_parts()
    assert e.work_stands("root"), "`a` delivered under the parent"
    out = TL.TOOLS["edit_criteria"](e, "root", [*[criterion(c.name, c.description) for c in e.graph.get_task(TaskId("root")).spec.criteria],
                                                criterion("tc", "C")], agent="user")
    assert not out.get("error"), out
    _split(e, _kid("d", ["tc"], PINNED_7, description="part d"))
    assert _expects(e, "d") == ["7"]
    assert T.signal(e, "b", "ACCEPT", "engineering").get("accepted")
    e.wait_idle()
    b_crit = e.graph.get_task(TaskId("b")).spec.criteria[0].name
    T.decompose(e, "b", [{**_kid("b1", [b_crit], PINNED_7, description="part b1"), "assignee": "engineering"}],
                accepted_risks=_RISK, agent="engineering")
    e.wait_idle()
    assert _expects(e, "b1") == ["7"]
