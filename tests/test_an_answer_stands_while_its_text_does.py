"""An answered Level-2 finding stays answered while the text it is about is unchanged, and a re-review reads what changed
(§9.7, §11.5: re-admission does not re-check what is settled; §12.16 (ii)). Each finding is about one text — a criterion
with the children that carry it, a conflict's sides, a part's goal and criteria, the node's goal — and its answer is
keyed to it: carried while that text stands, whether the next round names the finding or not. What an answer to an
obligation of the node's goal rests on is structure, never its prose: every decider its finding carried, unless its
author narrowed it to children (`rests_on`); one over no decider stands while a child it was argued over does. No
answer settles another finding: a new one — a different conflict on the same sides included — is open.

RED before: an answer went with any round that did not name its finding, and a goal obligation's answer with a repair of
any one child (measured on the dev graph, 2026-12-04: tm_identity_design disputed «build after 0.4.0» twice, back each
round). P1–P3 hold the line a first cut crossed: an answer naming its decider goes with that decider's rewrite, and a new
obligation — over a changed criterion or a wholly new split — is never settled by an old one's answer. B1–B3, M9: reading
the deciders out of the answer's words missed a child named by its short name (B1) and rested an answer naming the node
on the node's own criteria, through a whole re-split (B2); a conflict keyed by its sides alone took a different
conflict's answer (B3).

CONTROL: read the prose again in `_stands` → B1/B2; drop the text from a conflict's `what` (`_findings`) → B3; call
`_stands(was, now)` without its unit in `carried_findings` → M9; drop the refusals of `rests_on` → its engine test; drop
the digest from colliding conflict keys (`_findings`) → the shared-first-words test; drop `rests_on` from the list path
of `dispute_finding`, from the machine issuer's `_dispute` or from `issuer.carry_back` (or `carried_from.by` there) →
the test of that door; drop `_stands` from the second loop of `carried_disputes` → M3; drop `by: SYSTEM` or
`carried_from` from a carrying → M15."""
import json
from types import SimpleNamespace

import pytest

from gfso.core.graph.review import carried_disputes, carried_findings, finding_about, open_findings, review_read
import gfso.tools as T
from gfso import issuer as I
from gfso.config import SYSTEM
from gfso.core.types import AgentId, CriterionMapping, TaskId
from tests.support import REGISTER_SPLIT, make_engine, spec

O1, O2 = "Owed: the build after 0.4.0, implementing the design.", "The release notes name the build."


def _read(k1="part 1", k2="part 2", c1="c1 holds", c2="c2 holds", kids=("k1", "k2")) -> dict:
    kid = lambda goal, c, text: {"goal": goal, "criteria": {c: [text, []]}, "prefill": [], "deferral": None}
    goals = {"k1": (k1, "c1", c1), "k2": (k2, "c2", c2)}
    return {"node": "root", "context": {"goal": "G", "register": []}, "criteria": {"g1": ["g1 holds", []]},
            "covers": [["g1", i] for i in kids],
            "children": {i: kid(*goals.get(i, (f"part {i}", f"c{i}", f"c{i} holds"))) for i in kids}, "deps": []}


def _review(read, *obligations, answers=(), why="a fact", rests_on=None, conflicts=()) -> dict:
    """A measured review over `read` naming `obligations` ((part or None, text)) and `conflicts`, the keys in `answers`
    disputed — narrowed to the children `rests_on` where given."""
    rec = {"read": read, "measured": True, "semantic_covered": False, "criteria_verdicts": [], "conflicts": list(conflicts),
           "undecided_obligations": [{"obligation": t, "admits": "x", **({"part": p} if p else {})} for p, t in obligations]}
    rec["disputes"] = {k: {"why": why, "by": "user", **finding_about(rec, k),
                           **({} if rests_on is None else {"rests_on": rests_on})} for k in answers}
    return rec


def _again(before, read, *obligations, conflicts=()) -> tuple:
    """The next round over `read`, its answers carried from `before`: what it leaves open, and its record."""
    rec = _review(read, *obligations, conflicts=conflicts)
    rec["disputes"] = carried_disputes(before, rec)
    return open_findings(rec), rec


def _u(text: str) -> str:
    return "undecided: " + text


def test_a_dispute_survives_a_re_review_of_an_unchanged_draft():
    r1 = _review(_read(), (None, O1), answers=[_u(O1)])
    left, r2 = _again(r1, _read())                      # …the next round does not name it
    assert left == [] and _u(O1) in r2["disputes"], "an answer was dropped with a round that did not re-raise its finding"
    left, _ = _again(r2, _read(), (None, O1))
    assert left == [], "the finding answered two rounds ago came back open over an unchanged draft"


def test_p1_an_answer_resting_on_a_rewritten_decider_goes():
    r1 = _review(_read(), (None, O1), answers=[_u(O1)], why="c1 of k1 decides it")
    left, _ = _again(r1, _read(c1="c1 holds, rewritten"), (None, O1))
    assert left == [_u(O1)], "an answer that c1 decides it stood over c1 rewritten"


def test_p2_a_new_obligation_is_not_settled_by_an_old_answer():
    r1 = _review(_read(), (None, O1), answers=[_u(O1)], why="c1 of k1 decides it")
    left, _ = _again(r1, _read(c1="c1 holds, rewritten"), (None, O2))
    assert left == [_u(O2)]


def test_p3_a_new_obligation_over_a_new_split_is_open():
    r1 = _review(_read(), (None, O1), answers=[_u(O1)])
    left, _ = _again(r1, _read(kids=("k3", "k4")), (None, O2))
    assert left == [_u(O2)], "a re-split's new obligation was settled by the old split's answer"


def test_p6_a_part_obligation_reopens_when_its_criterion_is_rewritten():
    k1 = "[k1] the stronger prompt is what runs"
    r1 = _review(_read(), ("k1", k1), answers=[_u(k1)])
    left, r2 = _again(r1, _read(c1="c1 holds, rewritten"), ("k1", k1))
    assert left == [_u(k1)] and not r2["disputes"], "an answer to the old text answered the new one"


def test_a_re_worded_finding_is_a_new_finding():
    r1 = _review(_read(), ("k1", "[k1] for toccc3884 specifically"), answers=[_u("[k1] for toccc3884 specifically")])
    left, _ = _again(r1, _read(), ("k1", "[k1] in general, not only toccc3884"))
    assert left == [_u("[k1] in general, not only toccc3884")]


def test_a_repair_of_one_child_keeps_the_answers_on_the_others():
    k1, k2 = "[k1] one", "[k2] two"
    r1 = _review(_read(), (None, O1), ("k1", k1), ("k2", k2), answers=[_u(O1), _u(k1), _u(k2)], rests_on=["k1"])
    left, r2 = _again(r1, _read(k2="part 2, repaired", c2="c2 holds, repaired"), (None, O1), ("k1", k1), ("k2", k2))
    assert left == [_u(k2)]
    assert {_u(O1), _u(k1)} <= set(r2["disputes"]) and _u(k2) not in r2["disputes"]


def test_an_answer_naming_no_decider_goes_with_a_whole_re_split():
    r1 = _review(_read(), (None, O1), answers=[_u(O1)], why="the build after 0.4.0 is not owed by this goal")
    left, _ = _again(r1, _read(kids=("k3", "k4")), (None, O1))
    assert left == [_u(O1)], "an answer argued over k1, k2 stood over a split with neither"


def test_an_answer_rests_on_every_decider_its_finding_carried():
    r1 = _review(_read(), (None, O1), answers=[_u(O1)], why="the build after 0.4.0 is not owed by this goal")
    left, _ = _again(r1, _read(c2="c2 holds, rewritten"), (None, O1))
    assert left == [_u(O1)], "an answer narrowed by nobody stood over a rewrite of a decider its finding carried"


def test_an_answer_narrowed_to_a_child_stands_over_a_rewrite_of_another_and_goes_with_its_own():
    r1 = _review(_read(), (None, O1), answers=[_u(O1)], rests_on=["k2"])
    assert _again(r1, _read(c1="c1 holds, rewritten"), (None, O1))[0] == []
    assert _again(r1, _read(c2="c2 holds, rewritten"), (None, O1))[0] == [_u(O1)]
    assert _again(r1, _read(kids=("k1", "k3")), (None, O1))[0] == [_u(O1)], "it stood with the child it rests on gone"


def _bare(kids) -> dict:
    """A split whose node and children carry no criterion: its goal's obligation has no decider at all."""
    return {"node": "root", "context": {"goal": "G", "register": []}, "criteria": {}, "covers": [],
            "children": {i: {"goal": i, "criteria": {}, "prefill": [], "deferral": None} for i in kids}, "deps": []}


def test_an_answer_over_no_decider_stands_while_a_child_it_was_argued_over_does():
    r1 = _review(_bare(("k1", "k2")), (None, O1), answers=[_u(O1)])
    assert _again(r1, _bare(("k1", "k3")), (None, O1))[0] == []
    assert _again(r1, _bare(("k3", "k4")), (None, O1))[0] == [_u(O1)]
    narrowed = _review(_bare(("k1", "k2")), (None, O1), answers=[_u(O1)], rests_on=["k2"])
    assert _again(narrowed, _bare(("k1", "k3")), (None, O1))[0] == [_u(O1)], "it stood with the child it rests on gone"


def test_an_answer_recorded_before_its_children_were_goes_with_a_whole_re_split():
    r1 = _review(_bare(("k1", "k2")), (None, O1), answers=[_u(O1)])
    r1["disputes"][_u(O1)].pop("children")              # …the shape the live graph holds: the children of its review
    assert _again(r1, _bare(("k3", "k4")), (None, O1))[0] == [_u(O1)]


# === dotted ids, as a real graph names its children ===

NODE, COUNTER, STORE = "root.a", "root.a.counter", "root.a.store"


def _dotted(counter="counts words", kids=(COUNTER, STORE)) -> dict:
    texts = {COUNTER: counter, STORE: "stores them"}
    return {"node": NODE, "context": {"goal": "G", "register": []}, "criteria": {"g1": ["g1 holds", []]},
            "covers": [["g1", i] for i in kids],
            "children": {i: {"goal": i, "criteria": {"c": [texts.get(i, "new"), []]}, "prefill": [], "deferral": None}
                         for i in kids}, "deps": []}


def test_b1_an_answer_naming_a_child_by_its_short_name_goes_with_that_childs_rewrite():
    r1 = _review(_dotted(), (None, O1), answers=[_u(O1)], why="counter decides it")
    left, _ = _again(r1, _dotted(counter="counts lines"), (None, O1))
    assert left == [_u(O1)], "an answer resting on the counter stood over the counter's criterion rewritten"


def test_b2_an_answer_naming_the_node_goes_with_a_whole_re_split():
    r1 = _review(_dotted(), (None, O1), answers=[_u(O1)], why="root.a decides it by its own g1")
    left, _ = _again(r1, _dotted(kids=("root.a.x", "root.a.y")), (None, O1))
    assert left == [_u(O1)], "an answer naming the node stood over a split with none of its children"


def test_b3_a_different_conflict_on_the_same_sides_is_open():
    one = {"between": [COUNTER, STORE], "why": "the counter writes what the store forbids"}
    two = {"between": [COUNTER, STORE], "why": "the store reads a format the counter never emits"}
    r1 = _review(_dotted(), conflicts=[one])
    r1["disputes"] = {k: {"why": "a fact", "by": "user", **finding_about(r1, k)} for k in open_findings(r1)}
    left, _ = _again(r1, _dotted(), conflicts=[two])
    assert left and left == open_findings(_review(_dotted(), conflicts=[two])), "another conflict took the first's answer"
    same = {**one, "why": "  The counter WRITES what the store   forbids "}
    assert _again(r1, _dotted(), conflicts=[same])[0] == [], "the same conflict, re-spaced, lost its answer"


def test_m9_a_register_entry_moves_a_criterions_finding():
    read = _dotted()
    before = {**_review(read), "criteria_verdicts": [{"criterion": "g1", "verdict": "insufficient", "why": "gap"}]}
    entry = {"item": "the gap is accepted", "justification": "named in the register"}
    rec = {**_review({**read, "context": {**read["context"], "register": [entry]}}),
           "criteria_verdicts": [{"criterion": "g1", "verdict": "sufficient", "why": "the register answers it"}]}
    carried_findings(before, rec)
    assert open_findings(rec) == [], "a register entry over the criterion's gap left its finding standing"


def test_m3_an_answer_whose_text_moved_goes_though_the_round_is_silent_on_it():
    k1 = "[k1] the stronger prompt is what runs"
    r1 = _review(_read(), ("k1", k1), answers=[_u(k1)])
    _, r2 = _again(r1, _read(c1="c1 holds, rewritten"))
    assert _u(k1) not in r2["disputes"], "an answer to the old text stood over the new one through a silent round"


def test_m15_an_answer_carried_onto_another_key_is_the_systems_carrying():
    clash = {"between": [COUNTER, STORE], "why": "clash"}
    r1 = _review(_dotted(), conflicts=[clash])
    (key,) = open_findings(r1)
    r1["disputes"] = {key: {"why": "a fact", "by": "user", "ts": "t", **finding_about(r1, key)}}
    left, r2 = _again(r1, _dotted(), conflicts=[{**clash, "between": [STORE, COUNTER]}])
    (now,) = r2["disputes"]
    assert left == [] and now != key
    assert r2["disputes"][now]["by"] == SYSTEM and r2["disputes"][now]["carried_from"] == {"key": key, "by": "user", "ts": "t"}


def test_two_conflicts_sharing_their_first_words_are_answered_apart():
    head = "the counter writes a format that the store rejects on every r"      # …past the key's readable sixty
    a, b = ({"between": [COUNTER, STORE], "why": head + end} for end in ("ead it makes", "estart"))
    r1 = _review(_dotted(), conflicts=[a, b])
    keys = open_findings(r1)
    assert len(set(keys)) == 2, keys
    r1["disputes"] = {keys[0]: {"why": "a fact", "by": "user", **finding_about(r1, keys[0])}}
    assert open_findings(r1) == [keys[1]], "the answer to one settled the other"
    left, r2 = _again(r1, _dotted(), conflicts=[a, b])
    assert left == [keys[1]]
    r2["disputes"][keys[1]] = {"why": "a fact", "by": "user", **finding_about(r2, keys[1])}
    assert open_findings(r2) == []
    # …an answer stored under the key the first words alone made re-matches its own conflict, never the other
    old = _review(_dotted(), conflicts=[a])
    (plain,) = open_findings(old)
    old["disputes"] = {plain: {"why": "a fact", "by": "user", **finding_about(old, plain)}}
    assert _again(old, _dotted(), conflicts=[a, b])[0] == [k for k in keys if k != keys[0]]


# === the door: what an answer is narrowed to is a child of the node, resolved once ===

@pytest.fixture
def engine():
    e = make_engine(llm=None, check_interval=10_000)
    e.start()
    yield e
    e.stop()


@pytest.fixture
def held(engine):
    """root over three children, two sharing a last segment, its current review naming two goal obligations O and P."""
    e, kids = engine, ("root.a.counter", "root.b.counter", "root.store")
    e.assign_task(TaskId("root"), spec("goal", "c1"), AgentId("user"))
    e.wait_idle()
    e.decompose_task(TaskId("root"), [(TaskId(k), spec(k, "k"), AgentId("user")) for k in kids],
                     [CriterionMapping("c1", TaskId(k)) for k in kids], register=REGISTER_SPLIT)
    e.wait_idle()
    node = e.graph.get_task(TaskId("root"))
    rec = {"node_id": "root", "gate_passed": True, "semantic_covered": False, "criteria_verdicts": [], "conflicts": [],
           "undecided_obligations": [{"obligation": o, "admits": "x"} for o in "OP"], "read": review_read(e._graph, node)}
    e._graph._storage.store_critique(TaskId("root"), json.dumps(rec))
    node.verified = True
    e._graph.save_task(node)
    return e


def _answer(e, key="undecided: O") -> dict:
    return json.loads(e._graph._storage.get_critique(TaskId("root")))["disputes"][key]


WHY3 = "the store's criteria carry it"


def test_rests_on_resolves_to_children_and_refuses_what_is_none(held):
    e = held
    say = lambda names: e.dispute_review_finding(TaskId("root"), "undecided: O", WHY3, AgentId("user"), rests_on=names, draft=True)
    for bad, why in ((["counter"], "two children"), (["nothing"], "no child"), (["root"], "no child"), ([], "names none")):
        with pytest.raises(ValueError, match=why):
            say(bad)
    out = T.dispute_finding(e, "root", "undecided: O", WHY3, agent="user",
                            rests_on=["store", "root.a.counter"])     # …the door MCP and HTTP bind
    assert not out.get("refused"), out
    d = _answer(e)
    assert d["rests_on"] == ["root.a.counter", "root.store"] and set(d["children"]) == {
        "root.a.counter", "root.b.counter", "root.store"}


def test_one_reason_for_several_findings_rests_each_on_its_children(held):
    out = T.dispute_finding(held, "root", ["undecided: O", "undecided: P"], WHY3, agent="user", rests_on=["store"])
    assert not out.get("refused"), out
    assert _answer(held)["rests_on"] == _answer(held, "undecided: P")["rests_on"] == ["root.store"]


def test_the_machine_issuers_answer_to_an_obligation_is_a_claim_its_witness_hears(held, monkeypatch):
    """An undecided obligation is answered by the machine as a claim of the checks it names, which the next review's
    witness hears — never a discharge on its word (docs/notes/L2_CLOSING_DESIGN.md)."""
    ok, why = I._dispute(held, held.graph.get_task(TaskId("root")), "user", {"criterion": "undecided: O"}, WHY3, None)
    assert not ok and "naming the pinned check" in why
    monkeypatch.setattr(I, "_checks_named", lambda *_: ["k"])     # …a criterion its witness runs (`review.finding_pool`)
    ok, why = I._dispute(held, held.graph.get_task(TaskId("root")), "user",
                         {"criterion": "undecided: O", "rests_on": ["store"]}, WHY3, None)
    assert ok, why
    rec = json.loads(held._graph._storage.get_critique(TaskId("root")))
    assert "undecided: O" not in (rec.get("disputes") or {}) and rec["claims"]["undecided: O"]["by"] == ["k"]


def test_an_answer_carried_back_from_the_scratch_engine_keeps_its_author_and_what_it_rests_on():
    said = []
    s = SimpleNamespace(get_critique=lambda _: {"disputes": {
        "k": {"why": "w", "by": SYSTEM, "carried_from": {"key": "j", "by": "alice"}, "rests_on": ["root.store"]}}})
    engine = SimpleNamespace(open_l2_findings=lambda _: ["k"], dispute_review_finding=lambda *a: said.append(a),
                             heard_in_a_scratch=lambda *a: None)
    I.carry_back(s, engine, "root")
    assert said == [("root", "k", "w", "alice", ["root.store"], None, None, None)]
