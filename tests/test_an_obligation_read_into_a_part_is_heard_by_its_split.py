"""An obligation the review reads into a part is read from the person's words ABOVE the split, so it is the split's to
carry (§2.4, §8.3): its witness runs its falsifiers through the split's criteria — the node's own and its mapped
children's, the part's among them (`review.witness_pool`) —, and a claim naming a sibling's criterion is heard. Heard by
the part's own alone, an obligation a sibling carries was liftable only by copying that criterion into the part (FM-1.e),
no truthful, work-keeping move (§12.16 (ii)): measured on the dev graph, an obligation of dec_l2_every_edit read into
l2_every_door while its sibling's criterion carried it. ONE pool: the deciding call is shown it
(`runner._parts_decided_by`), a part's reading stands while it does (`runner._parts_undecided`), and an answer rests
on it (`review._about`), going with any of its criteria rewritten.

CONTROL: `witness_pool` returning a part's own criteria alone → the sibling test (refused at the door) and the
claim-kept test; the door (`Engine._heard_by_its_witness`) returning at once → the outside-the-split test; the deciding
call shown the part's own alone → the review-decides test; `_about` resting a part's answer on its own criteria alone
→ the rewritten-sibling test; a part's reading stamped with its own criteria alone → the decided-again test.

Where an answer rests is narrower than what hears a claim: a decided_by one on the criteria it names, siblings' among
them; one narrowed by `rests_on` — a part's too, one door with the goal's — on those children; any other to a part's
obligation on the part's own (`review._stands`). CONTROL: a part's answer resting on every decider → the no-criterion
test; `rests_on` refused for a part → the rests_on test; the door admitting rests_on beside decided_by → its refusal
test; a set resolved to nothing read as standing → the resting-on-nothing test."""
import json
import re

import pytest

import gfso.tools as T
from gfso.core.graph.review import _stands, finding_pool
from gfso.engine.validation import DraftUnreviewed
from tests.support import criterion
from tests.test_a_split_is_admitted_over_its_answered_review import _decompose, engine, _gate_on  # noqa: F401
from tests.test_l2_converges import (FIRST, GOAL, PARTS, RECHECK, ROOT, WITNESS, Reader, _kid, _numbered, _record,
                                     _review, still)

KEY = "undecided: [k1] it logs its errors"


@pytest.fixture
def split(engine, monkeypatch):
    """Parts k1 (c1) and k2 (c2) of the root (g1, g2), the person's words above the split read into k1 and open."""
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid(), {**_kid("part 2", "c2"), "task_id": "k2", "covers": ["g2"]})
    _review(engine, monkeypatch, Reader(GOAL, [FIRST]))
    assert engine.open_l2_findings(ROOT, draft=True) == [KEY]
    return engine


def _claim(e, *names) -> dict:
    try:
        return T.dispute_finding(e, "root", KEY, "the sibling's pinned check prints the error it logs", agent="user",
                                 kind="decided_by", decided_by=list(names), draft=True)
    except ValueError as no:
        return {"refused": str(no)}


def _witnessed(e, monkeypatch, fails):
    """The next review, its witness failing `fails` of whatever checks it is shown."""
    _review(e, monkeypatch, Reader(GOAL, [still(("1", "unprobed_condition"))], witness=lambda i: fails))
    return e.open_l2_findings(ROOT, draft=True)


def test_a_claim_naming_the_siblings_criterion_that_refuses_it_is_heard_and_closes(split, monkeypatch):
    out = _claim(split, "c2")
    assert out.get("claimed") == KEY, out
    assert _witnessed(split, monkeypatch, ["c2"]) == [], "the sibling's criterion that refuses it was never run"
    assert [(g["obligation"], g["by"], g["claimed_by"]) for g in _record(split)["closed"]] == \
        [("[k1] it logs its errors", ["c2"], "owner")]


@pytest.mark.parametrize("name", ["c2", "g1", "k2/c2"])
def test_a_claim_naming_a_criterion_of_the_split_that_refuses_nothing_keeps_it_open(split, monkeypatch, name):
    assert _claim(split, name).get("claimed") == KEY
    assert _witnessed(split, monkeypatch, []) == [KEY], "a claim was taken for a decision"
    assert not _record(split).get("closed")


@pytest.mark.parametrize("name", ["zz", "k2/c1", "root/c2", "k9/c2", "[k9] c2", "k1.1/c2"])
def test_a_name_outside_the_split_is_refused_naming_what_it_may_name(split, name):
    out = _claim(split, name)
    assert "It may name: c1, c2, g1, g2" in out.get("refused", ""), out
    assert not split.drafts_review(ROOT).get("claims"), "a claim never heard was recorded"


# — the deciding call and an answer rest on the same pool —

class SiblingDecides(Reader):
    """The deciding call deciding the part's obligations by k2's `c2` where it is shown that criterion, else none."""

    def complete(self, prompt, context=None, **kw):
        if RECHECK in prompt and PARTS not in prompt:
            self.calls.append({"cost_usd": 0.0})
            shown = "c2 description" in prompt
            return json.dumps({"decided": ["1", "2"] if shown else [], "open": [] if shown else [
                {"n": n, "admits": "no pin runs it", "kind": "unprobed_condition"} for n in ("1", "2")],
                "decided_by": [{"n": n, "by": ["c2"]} for n in ("1", "2")] if shown else []})
        return super().complete(prompt, context, **kw)


def test_the_review_decides_a_parts_obligation_by_a_siblings_criterion(engine, monkeypatch):
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid(), {**_kid("part 2", "c2"), "task_id": "k2", "covers": ["g2"]})
    _review(engine, monkeypatch, SiblingDecides(GOAL, witness=lambda i: ["c2"]))
    assert engine.open_l2_findings(ROOT, draft=True) == [], "the deciding call was never shown the sibling's criterion"


def _answered_by_c2(e, monkeypatch):
    """His decided_by answer on k1's obligation naming k2's `c2`: a claim, the witness refusing nothing, then his word."""
    assert _claim(e, "c2").get("claimed") == KEY
    assert _witnessed(e, monkeypatch, []) == [KEY]
    _claim(e, "c2")
    assert KEY in (e.drafts_review(ROOT).get("disputes") or {}) and e.open_l2_findings(ROOT, draft=True) == []


def _resplit(e, monkeypatch, *extra, c2="c2 description"):
    with pytest.raises(DraftUnreviewed):
        _decompose(e, _kid(), {**_kid("part 2"), "task_id": "k2", "covers": ["g2"],
                               "spec": {**_kid("part 2")["spec"], "criteria": [criterion("c2", c2)]}}, *extra)
    return _witnessed(e, monkeypatch, [])


def test_an_answer_over_a_siblings_criterion_goes_with_it_rewritten(split, monkeypatch):
    _answered_by_c2(split, monkeypatch)
    assert KEY in _resplit(split, monkeypatch, c2="c2, its check rewritten")
    assert "a criterion that decides it changed" in split.drafts_review(ROOT)["answers_lapsed"][KEY]["moved"]


def test_an_answer_over_a_siblings_criterion_stands_over_a_node_it_did_not_rest_on(split, monkeypatch):
    """A part joining the split brings criteria the answer was not decided over: a decider added moves nothing (every
    child is mapped — CHECK-1b —, so a node of the split none of the pool's criteria belong to is a new one)."""
    _answered_by_c2(split, monkeypatch)
    k3 = {**_kid("part 3", "c3"), "task_id": "k3", "covers": ["g2"]}
    assert _resplit(split, monkeypatch, k3) == []
    assert KEY in split.drafts_review(ROOT)["disputes"]


def test_what_a_siblings_criterion_decided_is_decided_again_when_it_is_rewritten(engine, monkeypatch):
    """A part's reading stands while what it was decided over does: the split's pool, not the part's own criteria."""
    test_the_review_decides_a_parts_obligation_by_a_siblings_criterion(engine, monkeypatch)
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid(), {**_kid("part 2"), "task_id": "k2", "covers": ["g2"],
                                    "spec": {**_kid("part 2")["spec"], "criteria": [criterion("c2", "c2 rewritten")]}})
    _review(engine, monkeypatch, SiblingDecides(GOAL, witness=[]))
    assert engine.open_l2_findings(ROOT, draft=True) == [KEY, "undecided: [k1] it exits 0"], \
        "an obligation stayed decided by a pin rewritten since"


# — an answer rests on what decided it —

@pytest.fixture
def three(engine, monkeypatch):
    """Parts k1 (c1), k2 (c2) and k3 (c3) of the root, k1's obligation open."""
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _kid(), *_siblings())
    _review(engine, monkeypatch, Reader(GOAL, [FIRST]))
    assert engine.open_l2_findings(ROOT, draft=True) == [KEY]
    return engine


def _siblings(c2="c2 description", c3="c3 description"):
    kid = lambda i, c, text: {**_kid(f"part {i}"), "task_id": f"k{i}", "covers": ["g2"],
                              "spec": {**_kid(f"part {i}")["spec"], "criteria": [criterion(c, text)]}}
    return kid(2, "c2", c2), kid(3, "c3", c3)


def _rewritten(e, monkeypatch, c1="c1 description", **texts) -> list:
    k1 = {**_kid(), "spec": {**_kid()["spec"], "criteria": [criterion("c1", c1)]}}
    with pytest.raises(DraftUnreviewed):
        _decompose(e, k1, *_siblings(**texts))
    _review(e, monkeypatch, Reader(GOAL, [still(("1", "unprobed_condition"))], witness=[]))
    return e.open_l2_findings(ROOT, draft=True)


def _lapsed(e):
    return (e.drafts_review(ROOT).get("answers_lapsed") or {}).get(KEY)


@pytest.mark.parametrize("rewrite, lapses", [({"c3": "c3, rewritten"}, False), ({"c2": "c2, rewritten"}, True)])
def test_a_decided_by_answer_rests_on_the_criteria_it_names(three, monkeypatch, rewrite, lapses):
    """His decided_by answer naming k2's c2 stands over k3's criterion rewritten — in the split, never named — and goes
    with c2's."""
    _answered_by_c2(three, monkeypatch)
    assert (KEY in _rewritten(three, monkeypatch, **rewrite)) is lapses
    assert bool(_lapsed(three)) is lapses and (KEY in (three.drafts_review(ROOT).get("disputes") or {})) is not lapses


def _answer(e, **k) -> dict:
    try:
        return T.dispute_finding(e, "root", KEY, "the person lets contact decide it", agent="user", draft=True, **k)
    except ValueError as no:
        return {"refused": str(no)}


@pytest.mark.parametrize("rewrite, lapses", [({"c3": "c3, rewritten"}, False), ({"c1": "c1, rewritten"}, True)])
def test_an_answer_naming_no_criterion_rests_on_its_parts_own(three, monkeypatch, rewrite, lapses):
    """Only the hearing of a claim widens to the split: an answer naming no criterion rests on its part's own, so a
    sibling's repair re-asks it not (tests/test_an_answer_stands_while_its_text_does.py, the measured pain)."""
    _answer(three)
    assert three.open_l2_findings(ROOT, draft=True) == []
    assert (KEY in _rewritten(three, monkeypatch, **rewrite)) is lapses and bool(_lapsed(three)) is lapses


@pytest.mark.parametrize("rewrite, lapses", [({"c1": "c1, rewritten"}, False), ({"c3": "c3, rewritten"}, True)])
def test_an_answer_to_a_parts_obligation_rests_on_the_children_it_names(three, monkeypatch, rewrite, lapses):
    """`rests_on` takes one door for a part's answer as for the goal's: narrowed to k3, it stands over k1's own
    criterion rewritten and goes with k3's."""
    out = _answer(three, rests_on=["k3"])
    assert out.get("disputed") == KEY, out
    assert (KEY in _rewritten(three, monkeypatch, **rewrite)) is lapses and bool(_lapsed(three)) is lapses


def test_a_decided_by_answer_takes_no_rests_on(split):
    out = _claim_on(split, rests_on=["k2"])
    assert "rests on the criteria it names" in out.get("refused", ""), out
    assert not split.drafts_review(ROOT).get("claims")


def _claim_on(e, **k) -> dict:
    try:
        return T.dispute_finding(e, "root", KEY, "k2's check c2 decides it", agent="user", kind="decided_by",
                                 decided_by=["c2"], draft=True, **k)
    except ValueError as no:
        return {"refused": str(no)}


GOAL_READ = {"node": "root", "context": {"goal": "G"}, "deciders": {"root/g1": "g1 holds", "k1/c1": "c1 holds"}}


@pytest.mark.parametrize("d", [{"kind": "decided_by", "decided_by": ["g1"], "rests_on": ["k1"]},
                               {"rests_on": ["k2"]}], ids=["decided_by-and-rests_on", "rests_on-a-child-deciding-none"])
def test_an_answer_resting_on_nothing_rests_on_every_decider(d):
    """A record whose answer resolves to no decider — its names and its children disjoint, or a child that decides
    none of it — would stand over every rewrite: it rests on all of them."""
    rewritten = {**GOAL_READ, "deciders": {"root/g1": "g1, rewritten", "k1/c1": "c1, rewritten"}}
    assert not _stands(GOAL_READ, rewritten, "goal", d, ("k1", "k2"))


# — criteria named alike on the part and its sibling are two —

def _alike(i, says):
    """Part k`i` with one criterion `tests_pass`, its pin running `check <says>`."""
    pin = {"behaviour": f"it {says}", "command": f"check {says}", "expect": "it holds", "mutation": "touch check-broken"}
    k = {**_kid(f"part {i}"), "task_id": f"k{i}", **({"covers": ["g2"]} if i > 1 else {})}
    return {**k, "spec": {**k["spec"], "criteria": [criterion("tests_pass", check=[pin])]}}


class Refuses(Reader):
    """The witness refusing a result only by the check running `check <pin>`, naming it as it was shown."""

    def __init__(self, pin, *a, **k):
        super().__init__(*a, **k)
        self.pin = pin

    def complete(self, prompt, context=None, **kw):
        if WITNESS not in prompt:
            return super().complete(prompt, context, **kw)
        self.calls.append({"cost_usd": 0.0})
        checks = prompt.split(WITNESS, 1)[0]
        named = re.findall(rf"^- (.+):\n\s+- pinned check — [^`]*`check {self.pin}`", checks, re.M)
        return json.dumps({"results": [{"n": str(i + 1), "fails": named, "clause": "its command"}
                                       for i in range(_numbered(prompt, WITNESS))]})


def test_a_claim_naming_a_siblings_criterion_named_as_the_parts_is_run_by_the_witness(engine, monkeypatch):
    """k1 and k2 each hold a `tests_pass`, only k2's refusing k1's obligation: the claim naming k2's is heard at the door,
    so the witness runs it — keyed by name, k2's was shadowed by k1's and the claim never closed what it promised to."""
    with pytest.raises(DraftUnreviewed):
        _decompose(engine, _alike(1, "logs"), _alike(2, "prints"))
    _review(engine, monkeypatch, Reader(GOAL, [FIRST]))
    assert engine.open_l2_findings(ROOT, draft=True) == [KEY]
    assert "It may name: g1, g2, k1/tests_pass, k2/tests_pass" in _claim(engine, "zz")["refused"]
    assert _claim(engine, "k2/tests_pass").get("claimed") == KEY
    _review(engine, monkeypatch, Refuses("prints", GOAL, [still(("1", "unprobed_condition"))]))
    assert engine.open_l2_findings(ROOT, draft=True) == [], "the sibling's criterion claimed was never run"
    assert [g["by"] for g in _record(engine)["closed"]] == [["k2/tests_pass"]]


def test_a_machines_claim_naming_a_criterion_by_its_node_is_held_to_what_the_witness_ran(split, monkeypatch):
    """The witness ran k1's obligation through k2's c2 and none refused it: a machine's claim naming it `k2/c2` is the
    same claim, refused — read as a string beside the witness's bare `c2`, it was kept for a witness already run."""
    assert _claim(split, "c2").get("claimed") == KEY
    assert _witnessed(split, monkeypatch, []) == [KEY]
    rec = split.drafts_review(ROOT)
    with pytest.raises(ValueError, match="a machine does not hold its claim against it"):
        split._answer_of(ROOT, rec, KEY, "decided_by", ["k2/c2"], None, "exec-1", pool=finding_pool(rec, KEY)[1])
