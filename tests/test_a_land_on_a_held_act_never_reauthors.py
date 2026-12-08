"""`auto_decompose(land=true)` on a node holding its decomposer's act (§11.5: the admission is his act) lands that act
once every finding is answered, and otherwise refuses naming the open ones — it starts no authoring, whatever authoring
the node keeps: a kept authoring older than the act re-authored the plan over it (`Authorings.makes`). An authoring whose
own act is what is held lands as before.

CONTROL: in `tools_llm._lands_a_held_act` drop the clause on the act held → the first two tests are red; keep no landed
split from superseding the authoring (`Engine._landed_held`) → the second and the third; keep an authoring with no act
(`build.authoring`) → the fourth."""
import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import Mode, TaskId
from gfso.engine.validation import DraftUnreviewed, admitted_over_its_review
from tests.support import criterion
from tests.test_a_split_is_admitted_over_its_answered_review import (  # noqa: F401 — `engine`, its fixture
    RISKS, Checker, _decompose, _kid, _review, engine)
from tests.test_every_authoring_lands_through_the_gate import Checker as PlanChecker, _engine
from tests.test_the_go_only_adds_to_the_plan import GOAL, _plan

ROOT = TaskId("root")


@pytest.fixture(autouse=True)
def _gate_on(monkeypatch):
    monkeypatch.setenv("GFSO_L2_GATE", "1")


@pytest.fixture
def authored(monkeypatch):
    """Every authoring started (`decompose.authoring`), and every planner made, by its node."""
    calls, real = [], TL._decompose.authoring
    monkeypatch.setattr(TL._decompose, "authoring", lambda e, request, node, **b: calls.append(str(node)) or real(
        e, request, node, **b))
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: calls.append("planner"))
    return calls


@pytest.fixture
def held_over_an_older_authoring(engine, monkeypatch, authored):
    """The root holds its decomposer's split, its review open on g1 and g2, over an older system authoring kept there."""
    engine.project_name = f"land-{id(engine)}"
    older = {"subtasks": [{"id": "s", "description": "the older plan's part", "accepted_risks": RISKS,
                           "criteria": [criterion("s1")]}],
             "mappings": [{"criterion": "g1", "child_id": "s"}, {"criterion": "g2", "child_id": "s"}],
             "accepted_risks": RISKS}
    engine.authorings.keep("root", older, "the goal", {"assignee": "user", "child_assignee": "bob"}, "system")
    monkeypatch.setenv("GFSO_AGENT_ID", "user")
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid("1", "user"))
    _review(engine, monkeypatch, Checker("insufficient"))
    return engine


def test_land_with_findings_open_refuses_naming_them_and_authors_nothing(held_over_an_older_authoring, authored):
    e = held_over_an_older_authoring
    out = TL.TOOLS["auto_decompose"](e, root_id="root", land=True)
    assert out.get("refused") and set(out["open_findings"]) == {"g1", "g2"}, out
    assert authored == [] and "writing" not in out and not TL.plans_of(e.project_name), (authored, out)
    assert not e.graph.get_active_children(ROOT) and e.draft(ROOT) is not None


def test_land_with_findings_answered_makes_the_held_act_and_the_older_authoring_goes(held_over_an_older_authoring,
                                                                                     authored):
    e = held_over_an_older_authoring
    T.dispute_finding(e, "root", ["g1", "g2"], "the pinned check of the part reads both outputs", draft=True)
    out = TL.TOOLS["auto_decompose"](e, root_id="root", land=True)
    assert out.get("landed") and [str(k.id) for k in e.graph.get_active_children(ROOT)] == ["k1"], out
    assert authored == [] and "writing" not in out and not TL.plans_of(e.project_name), (authored, out)
    assert not e.authorings.kept and e.draft(ROOT) is None, "the superseded authoring lingers to re-author later"


def test_a_split_re_sent_by_its_decomposer_supersedes_the_older_authoring(held_over_an_older_authoring, authored):
    """His own door lands the split (§11.5), and the authoring kept from before it goes with it (`Engine._landed_held`):
    neither a later `land` nor the issuer's sweep (`lands_kept`) has it to make again."""
    e = held_over_an_older_authoring
    T.dispute_finding(e, "root", ["g1", "g2"], "the pinned check of the part reads both outputs", draft=True)
    _decompose(e, _kid("1", "user"))
    assert [str(k.id) for k in e.graph.get_active_children(ROOT)] == ["k1"] and e.draft(ROOT) is None
    assert not e.authorings.kept and e.lands_kept("root") is None
    out = TL.TOOLS["auto_decompose"](e, root_id="root", land=True)
    assert out.get("refused") and authored == [] and "writing" not in out, (authored, out)
    assert [str(k.id) for k in e.graph.get_active_children(ROOT)] == ["k1"]


def test_an_authorings_own_held_act_lands_through_the_authoring(monkeypatch, authored):
    """Its own act held, answered: the authoring lands as it was kept (`build.land`), its split whole."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: PlanChecker("insufficient"))
    e = _engine()
    assert TL.auto_decompose(e, GOAL, spec=_plan(), assignee="user", open_plan=True).get("held")
    for key in e.open_l2_findings(ROOT, draft=True):
        T.dispute_finding(e, "root", key, "contact decides it: the parts are small", agent="user", draft=True)
    authored.clear()
    TL.auto_decompose(e, root_id="root", land=True)
    kids = e.graph.get_active_children(ROOT)
    assert authored == ["root"] and kids and all(admitted_over_its_review(e.graph, k) for k in kids)
    assert not e.authorings.kept
    e.stop()


def test_a_kept_authoring_with_no_act_held_lands_as_before(monkeypatch, authored):
    """Its go refused over a check, nothing held: `land` runs its checks again and the authoring lands."""
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: PlanChecker())
    e, bad = _engine(Mode.AUTO), ["the go is refused: a check of `core` cannot run on any work"]
    monkeypatch.setattr(TL, "checks_over_the_base", lambda *a: (_ for _ in ()).throw(ValueError(bad[0])) if bad else {})
    TL.TOOLS["auto_decompose"](e, GOAL, spec=_plan(), assignee="exec-1", executor="exec-2")
    assert "root" in e.authorings.kept and not e.drafts.ids("root")
    bad.clear()
    authored.clear()
    TL.TOOLS["auto_decompose"](e, root_id="root", land=True)
    assert authored == ["root"] and e.graph.get_active_children(ROOT) and not e.authorings.kept
    e.stop()
