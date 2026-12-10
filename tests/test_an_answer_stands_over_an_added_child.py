"""An answer to a criterion finding reads the children mapped to it monotonically, as an obligation's answer reads its
deciders (§11.5: a re-admission does not re-check what is settled; §12.16 (ii)): every child it was read over unchanged,
it stands — a child added under the criterion moves nothing it was read over —, and a rewrite of a child it was read over
still lapses it.

RED before: `_stands` compared the children by strict equality, so adding a child under a direction re-opened every
answer to its criteria (measured 12-10: three children added cost about an hour of Level-2 rounds).

CONTROL: compare the children strictly in `_stands` → its first assertion; drop the children's check there → its
second; read them monotonically in `carried_findings` → its last. Read an answer recorded with its children as one
digest without `_children_apart` → the old-record test.

An answer recorded before (c25979dc) holds its children as one digest: where it is the digest of the children the
review it stood over read, it reads as one with a digest a child; else it lapses."""
from gfso.core.graph.review import _about, carried_disputes, carried_findings, digest, finding_about, open_findings

KEY = "g1"


def _read(kids=("k1", "k2"), c1="c1 holds") -> dict:
    kid = lambda i: {"goal": f"part {i}", "criteria": {f"c{i}": [c1 if i == "k1" else f"c{i} holds", []]},
                     "prefill": [], "deferral": None}
    return {"node": "root", "context": {"goal": "G", "register": []}, "criteria": {KEY: ["g1 holds", []]},
            "covers": [[KEY, i] for i in kids], "children": {i: kid(i) for i in kids}, "deps": []}


def _review(read, insufficient=True, answered=False) -> dict:
    rec = {"read": read, "measured": True, "semantic_covered": False, "conflicts": [], "undecided_obligations": [],
           "criteria_verdicts": [{"criterion": KEY, "verdict": "insufficient" if insufficient else "sufficient"}]}
    rec["disputes"] = {KEY: {"why": "the register covers it", "by": "user", **finding_about(rec, KEY)}} if answered else {}
    return rec


def _again(before, read) -> tuple:
    rec = _review(read)
    rec["disputes"] = carried_disputes(before, rec)
    return open_findings(rec), rec


def test_an_answer_stands_over_a_child_added_under_its_criterion_and_goes_with_a_rewritten_one():
    left, rec = _again(_review(_read(), answered=True), _read(kids=("k1", "k2", "k3")))
    assert left == [] and KEY in rec["disputes"], (
        f"an answer to {KEY} lapsed when a child was only added under it: {rec.get('answers_lapsed')}")
    left, rec = _again(_review(_read(), answered=True), _read(kids=("k1", "k2", "k3"), c1="c1 holds, rewritten"))
    assert left == [KEY] and "its children's criteria changed" in rec["answers_lapsed"][KEY]["moved"], (
        "an answer stood over a rewrite of a child it was read over")
    # …while the finding itself reads its children exactly: a round over the added child no longer naming it is not
    # overruled by the round before
    now = _review(_read(kids=("k1", "k2", "k3")), insufficient=False)
    carried_findings(_review(_read()), now)
    assert open_findings(now) == [], "a finding the new round no longer names was carried over an added child"



def _old(rec: dict) -> dict:
    """`rec` as a record written before the children were read one by one: each answer's children one digest."""
    one = lambda d: {**d, "about": {**d["about"], "children": digest(_about(rec["read"], d["unit"])["children"])}}
    return {**rec, "disputes": {k: one(d) for k, d in rec["disputes"].items()}}


def test_an_answer_recorded_with_its_children_as_one_digest_reads_as_one_read_child_by_child():
    left, rec = _again(_old(_review(_read(), answered=True)), _read())
    assert left == [] and KEY in rec["disputes"], (
        f"an old answer lapsed over a read that did not move: {rec.get('answers_lapsed')}")
    left, rec = _again(_old(_review(_read(), answered=True)), _read(kids=("k1", "k2", "k3")))
    assert left == [] and KEY in rec["disputes"], "an old answer lapsed when a child was only added"
    # …one whose digest is not of the children its review read lapses, saying why
    stale = _old(_review(_read(c1="c1 as it was answered"), answered=True))
    left, rec = _again({**stale, "read": _read()}, _read(kids=("k1", "k2", "k3")))
    assert left == [KEY] and "its children's criteria changed" in rec["answers_lapsed"][KEY]["moved"]
