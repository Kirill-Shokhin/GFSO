"""A claim that criteria decide an undecided obligation (`dispute_finding(kind="decided_by")`) names only criteria its
finding's witness runs (`review.witness_pool`, the one pool `critic.runner._pins_for` reads): the split's — the node's
own and its mapped children's —, a part's own among them for a part's finding (its obligation is the split's:
tests/test_an_obligation_read_into_a_part_is_heard_by_its_split.py). Kept naming another, it was answered "the next review
runs its falsifiers through the criteria named" and never was — no truthful lift (§12.16 (ii)); it is refused before
anything is recorded, the refusal naming what it may name.

CONTROL: `Engine._heard_by_its_witness` returning at once → the refusal tests are red; a name read bare whatever node
qualifies it (`review.pool_named`) → the qualified refusals (3); the machine issuer naming every criterion its reason's
words name (`issuer._dispute`) → the outside-its-split test, its claim refused whole. Over a fresh split every criterion
the issuer can name (the node's and its active children's) is in its pool; one outside it is an active child's mapped to
nothing, a settled part its decomposer unmapped."""
import json

import pytest

import gfso.issuer as I
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.graph.review import draft_record_key, review_read
from gfso.core.types import AgentId, CriterionMapping, TaskId
from gfso.engine.validation import DraftUnreviewed
import tests.test_every_authoring_lands_through_the_gate as EW
from tests.support import REGISTER_SPLIT, make_engine, spec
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


@pytest.mark.parametrize("names", [("zz",), ("c1", "zz")])
def test_a_claim_on_a_parts_finding_naming_one_outside_the_split_is_refused_naming_the_splits(split, names):
    with pytest.raises(ValueError, match=r"the criteria of its split.* It may name: c1, c2, g1, g2$"):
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
    """A bare name is any of the split's by that name; one qualified by a node names that node's criterion alone."""
    with pytest.raises(ValueError, match=r"the criteria of its split.* It may name: c1, c2, g1, g2$"):
        _claim(split, PART, name)
    assert _claims(split) == {}
    assert _claim(split, PART, "[k1] c1").get("claimed") == PART


class NamesAStrayCheck(EW.NamesItsCheck):
    """The system's issuer answering a part's gap by its check `c1`, its reason naming besides the root's `errors` —
    a criterion of the split, which its witness runs."""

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
    """The machine's claim is read off its reason's words: of them it names the finding's pool alone — the split's —, so
    a part's gap a sibling or the node's own criterion carries closes by them and holds no landing."""
    e = EW._with_the_machine(monkeypatch, issuer())
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: EW.CoreGapWitnessed())
    out = TL.auto_decompose(e, EW.GOAL, spec=EW._plan(), open_plan=True, assignee="exec-1")   # …the machine's own split
    assert EW._kids(e) and not out.get("held"), out
    closed = {g["obligation"]: g for g in e.get_critique(ROOT)["closed"]}["[root.core] it counts empty input"]
    assert closed["claimed_by"] == "owner" and closed["by"] == ["c1", "counts", "errors", "i1"], closed
    e.stop()


@pytest.fixture
def unmapped(monkeypatch):
    """root (c1) over root.a (a1) and root.b (b1), root.b mapped to nothing — as a settled part its decomposer unmapped
    stands: active, its pins never run (`critic.runner._mapped_kids`) —, its current review naming an obligation of
    root.a. The split is stood up under no gate: the review is the one written here."""
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    e.assign_task(TaskId("root"), spec("goal", "c1"), AgentId("user"))
    e.wait_idle()
    e.decompose_task(TaskId("root"), [(TaskId(k), spec(k, c), AgentId("user")) for k, c in (("root.a", "a1"),
                                                                                             ("root.b", "b1"))],
                     [CriterionMapping("c1", TaskId(k)) for k in ("root.a", "root.b")], register=REGISTER_SPLIT)
    e.wait_idle()
    node = e.graph.get_task(ROOT)
    node.criterion_mappings = [m for m in node.criterion_mappings if str(m.child_id) != "root.b"]
    node.verified = True
    e._graph.save_task(node)
    e._graph._storage.store_critique(ROOT, json.dumps({
        "node_id": "root", "gate_passed": True, "semantic_covered": False, "criteria_verdicts": [], "conflicts": [],
        "undecided_obligations": [{"part": "root.a", "obligation": "[root.a] it logs", "admits": "x"}],
        "read": review_read(e._graph, node)}))
    yield e
    e.stop()


def test_the_machines_claim_leaves_out_a_criterion_outside_its_split(unmapped):
    """Its reason names root.b's b1 beside root.a's a1: b1 is a criterion of a child its witness never runs, so the
    claim names a1 alone — naming b1 too, the door refused the whole claim."""
    ok, why = I._dispute(unmapped, unmapped.graph.get_task(ROOT), "user", {"criterion": "undecided: [root.a] it logs"},
                         "root.a's pinned check a1 decides it, as b1 does", None)
    assert ok, why
    assert json.loads(unmapped._graph._storage.get_critique(ROOT))["claims"]["undecided: [root.a] it logs"]["by"] == ["a1"]
