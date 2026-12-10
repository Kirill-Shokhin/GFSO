"""A Level-2 record holds each text it read once — in its `read` — and every other part of it that asks "did that text
move" holds the text's digest: a dispute's `about` and a criterion's stamp. A query answers what was asked, and a split
of N children answered K times is a record of O(N), not O(N·K).

RED before: each dispute's `about` and each criterion's stamp copied the children's criteria texts — measured on the dev
graph (2026-12-06), a 69-child split's record was 593k characters, 396k of them such copies, the verdict a few kB.

CONTROL: read a stored `about` without `lean` in `carried_disputes` → the old record's answer that stands; drop
`_lean_stamp` from `_still_entailed` → the old stamp's; drop `about` from `mcp.text.ASKED` → the get_review test."""
import json

from gfso import tools as T
from gfso.core.graph.review import _about, carried_disputes, finding_about, lean, open_findings
from gfso.core.graph.projection import probe_view
from gfso.core.types import TaskId
from gfso.critic.runner import _criterion_stamps, _still_entailed
from gfso.mcp.text import answer_text
from tests.support import REGISTER, criterion, make_engine


def _read(n: int, text=lambda i: f"child {i} criterion text, long enough to be worth copying") -> dict:
    kids = [f"k{i}" for i in range(n)]
    return {"node": "root", "context": {"goal": "G", "register": []},
            "criteria": {f"g{j}": [f"g{j} holds", []] for j in range(3)},
            "covers": [[f"g{j}", i] for j in range(3) for i in kids],
            "children": {i: {"goal": f"part {i}", "criteria": {"c": [text(i), []]}, "prefill": [], "deferral": None}
                         for i in kids}, "deps": []}


def _review(read, answered=True) -> dict:
    rec = {"read": read, "measured": True, "semantic_covered": False, "conflicts": [], "undecided_obligations": [],
           "criteria_verdicts": [{"criterion": c, "verdict": "insufficient"} for c in read["criteria"]]}
    rec["disputes"] = {k: {"why": "a fact", "by": "user", **finding_about(rec, k)} for k in read["criteria"]} \
        if answered else {}
    return rec


def test_a_split_answered_k_times_holds_each_childs_text_once():
    rec = _review(_read(20))
    flat = json.dumps(rec)
    assert flat.count("child k7 criterion text") == 1, "a child's criterion text is copied beside the read it stands in"
    # …an answer holds a digest per child it was read over, which it reads monotonically (`_stands`), never its texts
    big = {k: n for k, d in rec["disputes"].items() if (n := len(json.dumps(d["about"]))) > 40 * (20 + 5)}
    assert not big, f"an answer holds more than a digest per child it read: each copies what the split read ({big})"


def test_an_answer_goes_when_a_childs_criterion_text_moves():
    before = _review(_read(5))
    now = _review(_read(5, lambda i: "rewritten" if i == "k3" else f"child {i} criterion text, long enough to be "
                                                                       "worth copying"), False)
    now["disputes"] = carried_disputes(before, now)
    assert open_findings(now) == ["g0", "g1", "g2"], "an answer stood over a child's criterion rewritten"


def _old(rec: dict) -> dict:
    """`rec` as a record written before: each answer's `about` holding the texts its question read."""
    return {**rec, "disputes": {k: {**d, "about": _about(rec["read"], d["unit"])} for k, d in rec["disputes"].items()}}


def test_an_old_records_answer_stands_while_its_texts_do():
    now = _review(_read(5), False)
    now["disputes"] = carried_disputes(_old(_review(_read(5))), now)
    assert open_findings(now) == [], "an answer recorded with its texts went over texts that did not move"
    assert "criterion text" not in json.dumps(now["disputes"]), "a carried answer kept the copies"


def test_an_old_records_answer_goes_when_a_childs_text_moves():
    now = _review(_read(5, lambda i: f"child {i} rewritten"), False)
    now["disputes"] = carried_disputes(_old(_review(_read(5))), now)
    assert open_findings(now) == ["g0", "g1", "g2"]


def _engine():
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("p", "parse_kv raises on a bad line")]},
                  assignee="user")
    T.decompose(e, "root", [{"task_id": "root.kv", "spec": {"description": "kv", "criteria": [
        criterion("b", "parse_kv raises ValueError on a missing separator")]}, "assignee": "user", "covers": ["p"]}],
        accepted_risks=REGISTER)
    e.wait_idle()
    return e


def _old_stamp(e) -> list:
    """The stamp of `p` as a record written before held it: its texts whole."""
    root, kid = e.graph.get_task(TaskId("root")), e.graph.get_task(TaskId("root.kv"))
    pins = lambda c: json.dumps(sorted(map(probe_view, c.check or ()), key=str))
    return [f"{root.spec.criteria[0].description}\n{pins(root.spec.criteria[0])}", ["root.kv"],
            [["root.kv", [[c.name, c.description, pins(c)] for c in kid.spec.criteria]]]]


def test_a_stamp_holds_no_text():
    e = _engine()
    assert "parse_kv" not in json.dumps(_criterion_stamps(e, e.graph.get_task(TaskId("root"))))
    e.stop()


def test_an_old_stamp_stands_while_its_texts_do_and_goes_when_a_childs_moves():
    e = _engine()
    old = _old_stamp(e)
    assert _still_entailed(old, _criterion_stamps(e, e.graph.get_task(TaskId("root")))["p"]), \
        "a sufficient stamped with its texts was re-litigated over texts that did not move"
    T.edit_criteria(e, "root.kv", [criterion("b", "parse_kv exists")], "user")
    e.wait_idle()
    assert not _still_entailed(old, _criterion_stamps(e, e.graph.get_task(TaskId("root")))["p"]), \
        "a child's criterion was rewritten and a sufficient stamped with the old text stood"
    e.stop()


def test_get_review_answers_an_answers_reason_and_not_what_it_was_read_over():
    rec = _old(_review(_read(20)))
    out = {"task_id": "root", "verified": True, "review": rec}
    said = answer_text("get_review", out)
    assert "criterion text" not in said and lean(rec["disputes"]["g0"]["about"])["criterion"] not in said, \
        "get_review read back the texts an answer was read over, which no move of the caller reads"
    assert "a fact" in answer_text("get_review", out, section="review/disputes/g0/why"), "an answer's reason is unread"
