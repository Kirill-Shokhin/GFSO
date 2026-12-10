"""A criteria-only round re-asks a decided obligation only where what decided it moved (§11.5: a re-admission does not
re-check what is settled; §12.16 (ii): what decides is what a pin refuses). What decided it is what the witness upheld
(`over`: each criterion it ran through, as the re-check's trigger reads it — its text, its words `asked`, its pins),
never the deciding call's `decided_by`: that is a claim, and one naming the wrong criterion kept a pass over a rewrite of
the one that held it. One decided by the call's word alone carries none and is re-asked as before: on any decider moved.

RED before: a part's whole reading was asked again when any sibling's criterion changed (`_parts_standing`) — measured
12-10, adding children under a direction cost about an hour of rounds re-asking what nothing had touched.

CONTROL: stamp no `over` on a closed finding in `_witnessed` → the first test (O1 re-asked over c2's rewrite); read the
blocks without `asked` (`_blocks` over `review._criteria`) → every one, the stamp and the trigger read apart; let every
decided goal obligation through `_to_recheck` (drop `_rests_moved`) → both goal tests; drop the stored residue where a
stamped one is asked again (`keep_residue = grew and not again`, as 17b24513 did) → the residue test."""
import json
import re

import pytest

import gfso.critic.runner as R
from gfso.core.types import TaskId
from gfso.critic.runner import FURTHER
from gfso.engine.validation import DraftUnreviewed
from tests.support import criterion
import gfso.tools as T
from tests.support import make_engine
from tests.test_a_split_is_admitted_over_its_answered_review import (RISKS, _decompose, _gate_on, _review,  # noqa: F401
                                                                     engine)
from tests.test_l2_converges import RECHECK, WITNESS, Reader, _numbered, ob

O1, O2, O3 = "it logs its errors", "it exits 0", "it prints its version"
O4, G1 = "it reads its config", "it answers on its port"
DECIDES = {O1: "c1", O2: "c2", O3: "c2", G1: "c1"}
GOAL = "Name every obligation of the GOAL"
SPLIT = "DECOMPOSITION LEVEL UNDER CHECK"


def _read(o, part=None):
    return {**ob(o, part=part), "clauses": [{"clause": "the whole", "admits": o}]}


class Decider(Reader):
    """Every deciding call decides each obligation listed, by the criterion `DECIDES` names for it — but those in `hold`,
    left open, and those in `further`, left as further instances; the witness upholds each by that criterion's pin
    alone. The parts carry O1 (k1), O2 and O3 (k2), and O4 (k1) with `further`; the root's goal G1 with `goal`."""

    def __init__(self, hold=(), further=(), goal=False):
        super().__init__({"gaps": [_read(o, p) for o, p in ((O1, "k1"), (O2, "k2"), (O3, "k2"), (O4, "k1"))
                                   if o != O4 or further]})
        self.hold, self.further, self.goal = set(hold), set(further), goal

    def complete(self, prompt, context=None, **kw):
        if GOAL in prompt and self.goal:
            self.calls.append({"cost_usd": 0.0})
            return json.dumps({"gaps": [{k: v for k, v in _read(G1).items() if k != "part"}]})
        if WITNESS in prompt:
            self.prompts.append(prompt)
            self.calls.append({"cost_usd": 0.0})
            head, listed = prompt.split(WITNESS, 1)
            label = {m[2]: m[1] for m in re.finditer(r"^- (P\d+):\n.*?`check (\w+)`", head, re.M)}
            said = dict(re.findall(r"^(\d+)\. (.*)$", listed, re.M))
            return json.dumps({"results": [{"n": n, "fails": [label[DECIDES[o]]], "clause": "its command"}
                                           for n, o in said.items()]})
        if RECHECK not in prompt:
            return super().complete(prompt, context, **kw)
        self.prompts.append(prompt)
        self.calls.append({"cost_usd": 0.0})
        listed = re.findall(r"^(\d+)\. (?:\[[\w.-]+\] )?(.*)$", prompt.split(RECHECK, 1)[1], re.M)
        left = self.hold | self.further
        return json.dumps({"decided": [n for n, o in listed if o not in left],
                           "open": [{"n": n, "admits": "no pin runs it", **({"kind": FURTHER} if o in self.further else {})}
                                    for n, o in listed if o in left],
                           "decided_by": [{"n": n, "by": [DECIDES[o]]} for n, o in listed if o not in left]})


def _kid(i, text, asked=None):
    """Part `i` with its criterion; with `asked`, those words asked of it and a criterion added beside it — the words
    alone are no new draft (`review._criteria` reads none), the criterion added is one, and only grows the pool."""
    more = [criterion(f"c{i}{i}")] if asked else []
    return {"task_id": f"k{i}", "assignee": "bob", "covers": ["g1", "g2"],
            "spec": {"description": f"part {i}", "accepted_risks": RISKS,
                     "criteria": [criterion(f"c{i}", text, **({"asked": asked} if asked else {})), *more]}}


def _round(e, monkeypatch, c1="c1 holds", c2="c2 holds", asked=None, **kw) -> list[str]:
    """One review of the split k1 (c1) and k2 (c2): every prompt but the split's own, which lists every part."""
    with pytest.raises(DraftUnreviewed):
        _decompose(e, _kid(1, c1, asked), _kid(2, c2))
    _review(e, monkeypatch, r := Decider(**kw))
    return [p for p in r.prompts if SPLIT not in p]


def _over(e):
    return {g["obligation"]: set(g.get("over") or ())
            for p in e.drafts_review(TaskId("root"))["parts_obligations"] for g in p["obligations"]}


@pytest.fixture
def witnessed(engine, monkeypatch):
    """O1 and O2 held open, then decided and upheld by the witness — O1 by k1/c1, O2 by k2/c2; O3 decided by the
    deciding call's word alone."""
    _round(engine, monkeypatch, hold=(O1, O2))
    _round(engine, monkeypatch, "c1 holds, pinned", "c2 holds, pinned")
    assert _over(engine) == {O1: {"k1/c1"}, O2: {"k2/c2"}, O3: set()}, _over(engine)
    return engine


def _asked(prompts, o):
    return any(o in p for p in prompts if RECHECK in p)


def test_a_rewrite_of_one_parts_criterion_re_asks_only_what_it_decided(witnessed, monkeypatch):
    seen = _round(witnessed, monkeypatch, "c1 holds, pinned", "c2 holds, rewritten")
    assert _asked(seen, O2), "the obligation the rewritten criterion decided was not re-asked"
    assert not any(O1 in p for p in seen), "part k1's reading, decided by its own unchanged criterion, was asked again"


def test_one_decided_by_the_calls_word_alone_is_re_asked_on_any_decider_moved(witnessed, monkeypatch):
    seen = _round(witnessed, monkeypatch, "c1 holds, rewritten", "c2 holds, pinned")
    assert _asked(seen, O1) and _asked(seen, O3), "a criterion its deciding named did not decide O3, yet it stood"
    assert not _asked(seen, O2)


def test_a_rewrite_of_a_criterions_asked_alone_re_asks_what_it_decided(witnessed, monkeypatch):
    seen = _round(witnessed, monkeypatch, "c1 holds, pinned", "c2 holds, pinned", asked="part 1")
    assert _asked(seen, O1), "a rewrite of the words asked of the criterion that decided it re-asked nothing"
    assert not _asked(seen, O2)


def test_a_goal_obligation_is_re_asked_only_where_what_upheld_it_moved(monkeypatch):
    """The node's own goal reading by the same rule (`_to_recheck`): one decided by the call's word alone on any move."""
    monkeypatch.setattr(R, "review_read", lambda graph, task: {})
    monkeypatch.setattr(R, "_blocks", lambda engine, task, read, part=None: {"k1/c1": "c1", "k2/c2": "c2, rewritten"})
    monkeypatch.setattr(R, "_deciders", lambda engine, task: ["after"])
    whole = [{"obligation": O1, "over": {"k1/c1": "c1"}}, {"obligation": O2, "over": {"k2/c2": "c2"}}, {"obligation": O3}]
    asked, _ = R._to_recheck(type("E", (), {"graph": None})(), None,
                             {"goal_obligations": whole, "deciders": ["before"], "goal_reading": {"open": []}})
    assert [g["obligation"] for g in asked] == [O2, O3]


def test_a_round_that_re_asks_a_stamped_one_keeps_the_residue_it_did_not_ask(engine, monkeypatch):
    """Criteria that only grew keep the residue on record: what is asked again is what a decider of its own moved — a
    stamped obligation, never residue (it was decided). Dropped with it, O4 left the residue until a later rewrite."""
    _round(engine, monkeypatch, hold=(O1, O2), further=(O4,))
    _round(engine, monkeypatch, "c1 holds, pinned", "c2 holds, pinned", further=(O4,))
    assert _over(engine)[O1] == {"k1/c1"}
    seen = _round(engine, monkeypatch, "c1 holds, pinned", "c2 holds, pinned", asked="part 1", further=(O4,))
    assert _asked(seen, O1) and not _asked(seen, O4)
    assert f"[k1] {O4}" in [g["obligation"] for g in engine.drafts_review(TaskId("root"))["residue"]], (
        "a residue nothing asked again left the record")


def _goal_over(e):
    return {g["obligation"]: set(g.get("over") or ()) for g in e.drafts_review(TaskId("root"))["goal_obligations"]}


@pytest.fixture
def bare(monkeypatch):
    e = make_engine(llm=None, check_interval=10_000, state_timeout=0)
    e.start()
    yield e
    e.stop()


def _goal_round(e, monkeypatch, c1="c1 holds", c2="c2 holds", **kw) -> bool:
    """One review of the root's own draft, its criteria c1 and c2: whether its deciding call asked G1."""
    out = T.create_task(e, "root", {"description": "the goal", "accepted_risks": RISKS,
                                    "criteria": [criterion("c1", c1), criterion("c2", c2)]}, "user")
    e.wait_idle()
    assert "review_decomposition(task_id=root)" in out["error"]
    _review(e, monkeypatch, r := Decider(goal=True, **kw))
    return any(re.search(rf"^\d+\. {G1}$", p.split(RECHECK, 1)[1], re.M) for p in r.prompts if RECHECK in p)


def test_a_goal_obligation_upheld_by_the_witness_is_re_asked_only_over_its_own_deciders_move(bare, monkeypatch):
    """A real round of the root's own goal (no patched pool): G1, held open, then decided and upheld by c1."""
    _goal_round(bare, monkeypatch, hold=(G1,))
    _goal_round(bare, monkeypatch, "c1 holds, pinned", "c2 holds, pinned")
    over = {g["obligation"]: set(g.get("over") or ()) for g in bare.drafts_review(TaskId("root"))["goal_obligations"]}
    assert over == {G1: {"root/c1"}}, over
    assert not _goal_round(bare, monkeypatch, "c1 holds, pinned", "c2 holds, rewritten"), (
        "a goal obligation was re-asked over a rewrite of a criterion that did not decide it")
    assert _goal_round(bare, monkeypatch, "c1 holds, rewritten", "c2 holds, rewritten"), (
        "a rewrite of the criterion that decided it re-asked nothing")
