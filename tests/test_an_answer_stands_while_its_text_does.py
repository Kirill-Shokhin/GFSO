"""An answered Level-2 finding stays answered while the text it is about is unchanged, and a re-review reads what changed
(§9.7, §11.5: re-admission does not re-check what is settled; §12.16 (ii)). Each finding is about one text — a criterion
with the children that carry it, a conflict's sides, a part's goal and criteria, the node's goal — and its answer is
keyed to it: carried while that text stands, whether the next round names the finding or not; an answer to an obligation
of the node's goal rests on the deciders it names, not on every criterion of the split. No answer settles another
finding: a new one is open.

RED before: an answer went with any round that did not name its finding, and a goal obligation's answer with a repair of
any one child (measured on the dev graph, 2026-12-04: tm_identity_design disputed «build after 0.4.0» twice, back each
round). P1–P3 hold the line a first cut crossed: an answer naming its decider goes with that decider's rewrite, and a new
obligation — over a changed criterion or a wholly new split — is never settled by an old one's answer."""
from gfso.core.graph.review import carried_disputes, finding_about, open_findings

O1, O2 = "Owed: the build after 0.4.0, implementing the design.", "The release notes name the build."


def _read(k1="part 1", k2="part 2", c1="c1 holds", c2="c2 holds", kids=("k1", "k2")) -> dict:
    kid = lambda goal, c, text: {"goal": goal, "criteria": {c: [text, []]}, "prefill": [], "deferral": None}
    goals = {"k1": (k1, "c1", c1), "k2": (k2, "c2", c2)}
    return {"node": "root", "context": {"goal": "G", "register": []}, "criteria": {"g1": ["g1 holds", []]},
            "covers": [["g1", i] for i in kids],
            "children": {i: kid(*goals.get(i, (f"part {i}", f"c{i}", f"c{i} holds"))) for i in kids}, "deps": []}


def _review(read, *obligations, answers=(), why="a fact") -> dict:
    """A measured review over `read` naming `obligations` ((part or None, text)), the keys in `answers` disputed."""
    rec = {"read": read, "measured": True, "semantic_covered": False, "criteria_verdicts": [], "conflicts": [],
           "undecided_obligations": [{"obligation": t, "admits": "x", **({"part": p} if p else {})} for p, t in obligations]}
    rec["disputes"] = {k: {"why": why, "by": "user", **finding_about(rec, k)} for k in answers}
    return rec


def _again(before, read, *obligations) -> tuple:
    """The next round over `read`, its answers carried from `before`: what it leaves open, and its record."""
    rec = _review(read, *obligations)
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


def test_p4_an_answer_naming_no_decider_stands_over_a_rewritten_criterion():
    r1 = _review(_read(), (None, O1), answers=[_u(O1)], why="the build after 0.4.0 is not owed by this goal")
    left, _ = _again(r1, _read(c1="c1 holds, rewritten"), (None, O1))
    assert left == [], "an answer that rests on no criterion went with a criterion's rewrite"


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
    r1 = _review(_read(), (None, O1), ("k1", k1), ("k2", k2), answers=[_u(O1), _u(k1), _u(k2)])
    left, r2 = _again(r1, _read(k2="part 2, repaired", c2="c2 holds, repaired"), (None, O1), ("k1", k1), ("k2", k2))
    assert left == [_u(k2)]
    assert {_u(O1), _u(k1)} <= set(r2["disputes"]) and _u(k2) not in r2["disputes"]
