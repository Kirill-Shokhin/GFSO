"""A claim that criteria decide an undecided obligation (`dispute_finding(kind="decided_by")`) names only criteria its
finding's witness runs (`review.witness_pool`, the one pool `critic.runner._pins_for` reads): a part's own criteria for a
part's finding, the node's own and its mapped children's for one of the node's goal. Kept naming another, it was answered
"the next review runs its falsifiers through the criteria named" and never was — no truthful lift (§12.16 (ii)); it is
refused before anything is recorded, the refusal naming what it may name.

CONTROL: `Engine._heard_by_its_witness` returning at once → the refusal tests are red (4); a part's pool read as the goal's
(`witness_pool`) → the part refusals (3); a name read bare whatever node qualifies it (`review.pool_named`) → the qualified
refusals (3); the machine issuer naming every criterion its reason's words name (`issuer._dispute`) → its landing held."""
import json

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.graph.review import draft_record_key
from gfso.core.types import TaskId
from gfso.engine.validation import DraftUnreviewed
import tests.test_every_authoring_lands_through_the_gate as EW
from tests.test_a_split_is_admitted_over_its_answered_review import _decompose, engine, _gate_on  # noqa: F401
from tests.test_l2_converges import FIRST, GOAL, ROOT, Reader, _kid, _review

PART, OWN = "undecided: [k1] it logs its errors", "undecided: it holds"


@pytest.fixture
def split(engine, monkeypatch):
    """Parts k1 (c1) and k2 (c2) of the root (g1, g2) drafted and reviewed: k1's finding open, and one of the root's own
    goal beside it."""
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid(), {**_kid("part 2", "c2"), "task_id": "k2", "covers": ["g2"]})
    _review(engine, monkeypatch, Reader(GOAL, [FIRST]))
    at = TaskId(draft_record_key(engine.drafts.held(ROOT)))
    rec = json.loads(engine._storage.get_critique(at))
    rec["undecided_obligations"].append({"obligation": "it holds", "admits": "it breaks"})
    engine._storage.store_critique(at, json.dumps(rec))
    assert engine.open_l2_findings(ROOT, draft=True) == [PART, OWN]
    return engine


def _claim(e, key, *names):
    return T.dispute_finding(e, "root", key, "the pinned check prints the error it logs", agent="user",
                             kind="decided_by", decided_by=list(names), draft=True)


def _claims(e):
    return e.drafts_review(ROOT).get("claims") or {}


@pytest.mark.parametrize("names", [("c2",), ("g1",), ("c1", "c2")])
def test_a_claim_on_a_parts_finding_naming_another_is_refused_naming_its_own(split, names):
    with pytest.raises(ValueError, match=r"k1's own criteria .* It may name: c1$"):
        _claim(split, PART, *names)
    assert _claims(split) == {}, "a claim never heard was recorded"


def test_a_claim_on_a_parts_finding_naming_its_own_is_kept(split):
    assert _claim(split, PART, "c1").get("claimed") == PART and _claims(split)[PART]["by"] == ["c1"]


def test_a_claim_on_the_goals_finding_names_the_node_and_its_mapped_parts(split):
    with pytest.raises(ValueError, match="It may name: c1, c2, g1, g2$"):
        _claim(split, OWN, "zz")
    assert _claims(split) == {}
    for names in (["g1"], ["c2"], ["g2", "k1/c1"]):
        assert _claim(split, OWN, *names).get("claimed") == OWN
    assert _claims(split)[OWN]["by"] == ["g2", "k1/c1"]
@pytest.mark.parametrize("name", ["k2/c1", "[k2] c1", "root/c1"])
def test_a_name_qualified_by_another_node_is_refused_on_a_parts_finding(split, name):
    """A bare name is the finding's own part's; one qualified by another node names that node's criterion, never run."""
    with pytest.raises(ValueError, match=r"k1's own criteria .* It may name: c1$"):
        _claim(split, PART, name)
    assert _claims(split) == {}
    assert _claim(split, PART, "[k1] c1").get("claimed") == PART


class NamesAStrayCheck(EW.NamesItsCheck):
    """The system's issuer answering a part's gap by its check `c1`, its reason naming besides the root's `errors` —
    a criterion of the split its witness never runs."""

    def complete(self, prompt, context=None, **kw):
        out = super().complete(prompt, context, **kw)
        return out.replace("c1 decides", "c1 decides, as errors does the root's") if "# The question:" in prompt else out


class NamesAStrayCheckByANearKey(NamesAStrayCheck):
    """The same answer, its finding's key typed with a space more: the door resolves it to the one near-match."""

    def complete(self, prompt, context=None, **kw):
        out = super().complete(prompt, context, **kw)
        return out.replace("undecided: [root.core]", "undecided:  [root.core]") if "# The question:" in prompt else out


@pytest.mark.parametrize("issuer", [NamesAStrayCheck, NamesAStrayCheckByANearKey])
def test_the_machines_claim_names_only_what_its_witness_runs(monkeypatch, issuer):
    """The machine's claim is read off its reason's words, which name criteria of every node of the split: of them it
    names the finding's pool alone, so a stray word holds no landing."""
    e = EW._with_the_machine(monkeypatch, issuer())
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: EW.CoreGapWitnessed())
    out = TL.auto_decompose(e, EW.GOAL, spec=EW._plan(), open_plan=True)
    assert EW._kids(e) and not out.get("held"), out
    closed = {g["obligation"]: g for g in e.get_critique(ROOT)["closed"]}["[root.core] it counts empty input"]
    assert closed["by"] == ["c1"], closed
    e.stop()
