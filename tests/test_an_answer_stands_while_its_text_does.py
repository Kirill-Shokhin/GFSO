"""An answered Level-2 finding stays answered while the text it is about is unchanged, and a re-review reads what changed
(§9.7, §11.5: re-admission does not re-check what is settled; §12.16 (ii)). Each finding is about one text — a criterion
with the children that carry it, a conflict's sides, a part's goal and criteria, the node's goal — and its answer is
keyed to it: carried while that text stands, whether the next round re-raises the finding in the same words, in others,
or not at all; a finding re-raised on a text whose every earlier finding was answered is kept answered, as a note.

RED before: an answer was carried only onto a finding the next round named in the same words, over the same deciders —
every criterion of the node and of each child mapped to it, for an obligation of the node's goal — so a model re-wording
an obligation, or a repair of any one child, re-opened what had been answered (measured on the dev graph, 2026-12-04:
tm_identity_design disputed «build after 0.4.0» twice, back each round)."""
from gfso.core.graph.review import carried_disputes, finding_about, open_findings

GOAL = "undecided: Owed: the build after 0.4.0, implementing the design."


def _read(k1="part 1", k2="part 2", g1="g1 holds") -> dict:
    kid = lambda goal, c: {"goal": goal, "criteria": {c: [f"{c} holds", []]}, "prefill": [], "deferral": None}
    return {"node": "root", "context": {"goal": "G", "register": []}, "criteria": {"g1": [g1, []]},
            "covers": [["g1", "k1"], ["g1", "k2"]], "children": {"k1": kid(k1, "c1"), "k2": kid(k2, "c2")}, "deps": []}


def _review(read, *obligations, answers=()) -> dict:
    """A measured review over `read` naming `obligations` ((part or None, text)), the keys in `answers` disputed."""
    rec = {"read": read, "measured": True, "semantic_covered": False, "criteria_verdicts": [], "conflicts": [],
           "undecided_obligations": [{"obligation": t, "admits": "x", **({"part": p} if p else {})} for p, t in obligations]}
    rec["disputes"] = {k: {"why": "a fact", "by": "user", **finding_about(rec, k)} for k in answers}
    return rec


def _again(before, read, *obligations) -> list:
    """The next round over `read`, its answers carried from `before`: what it leaves open."""
    rec = _review(read, *obligations)
    rec["disputes"] = carried_disputes(before, rec)
    return open_findings(rec), rec


def test_a_dispute_survives_a_re_review_of_an_unchanged_draft():
    r1 = _review(_read(), (None, GOAL[11:]), answers=[GOAL])
    left, r2 = _again(r1, _read())                      # …the next round does not name it
    assert left == [] and GOAL in r2["disputes"], "an answer was dropped with a round that did not re-raise its finding"
    left, _ = _again(r2, _read(), (None, GOAL[11:]))
    assert left == [], "the finding answered two rounds ago came back open over an unchanged draft"


def test_a_finding_re_raised_on_unchanged_text_after_an_answered_review_is_not_open():
    k1 = "[k1] the stronger prompt is what runs, for toccc3884 specifically"
    r1 = _review(_read(), ("k1", k1), answers=["undecided: " + k1])
    left, r2 = _again(r1, _read(), ("k1", "[k1] the stronger prompt runs in general, not only for toccc3884"))
    assert left == [], "a re-worded finding on an unchanged, answered part was re-opened"
    note = r2["disputes"]["undecided: [k1] the stronger prompt runs in general, not only for toccc3884"]
    assert note["settled"] == ["undecided: " + k1]


def test_a_finding_on_changed_text_is_open_again():
    k1 = "[k1] the stronger prompt is what runs"
    r1 = _review(_read(), ("k1", k1), answers=["undecided: " + k1])
    left, r2 = _again(r1, _read(k1="part 1, repaired"), ("k1", k1))
    assert left == ["undecided: " + k1] and not r2["disputes"], "an answer to the old text answered the new one"


def test_a_repair_of_one_child_keeps_the_answers_on_the_others():
    k1, k2 = "[k1] one", "[k2] two"
    keys = [GOAL, "undecided: " + k1, "undecided: " + k2]
    r1 = _review(_read(), (None, GOAL[11:]), ("k1", k1), ("k2", k2), answers=keys)
    left, r2 = _again(r1, _read(k2="part 2, repaired"), (None, GOAL[11:]), ("k1", "[k1] one, re-worded"), ("k2", k2))
    assert left == ["undecided: " + k2]
    assert {GOAL, "undecided: " + k1} <= set(r2["disputes"]) and "undecided: " + k2 not in r2["disputes"]


def test_a_text_with_an_unanswered_finding_is_not_settled():
    r1 = _review(_read(), ("k1", "[k1] one"), ("k1", "[k1] two"), answers=["undecided: [k1] one"])
    left, _ = _again(r1, _read(), ("k1", "[k1] three"))
    assert left == ["undecided: [k1] three"], "a part with an open finding was read as settled"
