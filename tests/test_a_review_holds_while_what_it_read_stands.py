"""A Level-2 review answers what it READ (§9.1): the goal's obligations, read once per text of the goal and kept (§11.5: a
re-check does not re-read what is settled); the disputes of its findings, which stand while the finding recurs (§9.7);
and its verdict, current until the split it read is re-admitted — a child added, dropped or re-mapped, its register, Dep or
a deferral changed — or the node's own contract revised: a child's revision re-admits nothing (§12.10).

Filed from a hand-built graph (tr-4, 2026-11-23): ~20 review runs to assemble one plan, most re-disputing findings
already answered, the root's review staled within the hour by a child's split and a child's scope."""
import dataclasses
import json
import re

import pytest

from gfso import tools
from gfso.core.graph.review import finding_keys
from gfso.core.types import AcceptedRiskItem, AgentId, CriterionMapping, Register, Signal, SignalData, TaskId
from gfso.critic import runner as R
from tests.support import DENIAL, REGISTER_ITEMS, REGISTER_SPLIT, UNMODELLED_FAULT, declare, make_engine, on_lines, spec


class _LLM:
    """The readers, told apart by their prompts; `conflict` and `why` set what the checker says this round."""
    _model = "fake"

    def __init__(self):
        self.calls, self.conflicts = [], [{"between": ["kid", "kid2"], "why": "clash"}]

    def complete(self, prompt="", context="", **k):
        if "DECOMPOSITION LEVEL UNDER CHECK" in prompt:
            self.calls.append("checker")
            return json.dumps({"criteria": [{"criterion": "c1", "verdict": "insufficient", "why": "thin"},
                                            {"criterion": "c2", "verdict": "sufficient", "why": "ok"}],
                               "conflicts": self.conflicts})
        if "# ITS PARTS" in prompt:
            self.calls.append("parts")
            return json.dumps({"gaps": [{"part": "kid", "obligation": "sorts", "admits": "a"}]})
        if "GOAL DECLARED ATOMIC" in prompt:
            self.calls.append("atomic")
            return json.dumps({"verdict": "atomic", "why": "one unit"})
        if "AS ITS READING NAMED THEM" in prompt:
            self.calls.append("decide")
            return json.dumps({"decided": [], "open": [{"n": "1", "admits": "x"}]})
        if "Name every obligation" in prompt:
            self.calls.append("read")
            return json.dumps({"gaps": [{"obligation": "sorts", "admits": "a"}]})
        self.calls.append("other")
        return "{}"


@pytest.fixture
def e(monkeypatch):
    monkeypatch.setattr(R, "SUFFICIENCY_READINGS", 1)
    monkeypatch.setattr(R, "CHECKER_READINGS", 1)
    eng = make_engine(llm=_LLM(), check_interval=10_000)
    eng.start()
    eng.assign_task(TaskId("root"), spec("goal", "c1", "c2"), AgentId("user"))
    eng.wait_idle()
    eng.decompose_task(TaskId("root"), [(TaskId("kid"), spec("part", "k1"), AgentId("user")),
                                        (TaskId("kid2"), spec("part2", "k2"), AgentId("user"))],
                       [CriterionMapping("c1", TaskId("kid")), CriterionMapping("c2", TaskId("kid2"))],
                       register=REGISTER_SPLIT)
    eng.wait_idle()
    yield eng
    eng.stop()


def _review(e, node="root"):
    e._llm.calls.clear()
    R.review_decomposition(e, TaskId(node))
    e.wait_idle()
    return e.get_critique(TaskId(node))


def _verified(e, node="root") -> bool:
    return e.graph.get_task(TaskId(node)).verified


# (a) a node's own goal's obligations, read once per what the reading reads — where it is posed and as a leaf, never
# again at its split, whose review reads its parts (`runner._parts_undecided`)

def test_an_unchanged_goal_is_read_once(e):
    _review(e)
    assert "read" not in e._llm.calls and e._llm.calls.count("parts") == 1, "a split reads its parts, not its goal"
    first = _review(e, "kid")
    assert first["goal_obligations"] and e._llm.calls.count("read") == 1
    again = _review(e, "kid")
    assert "read" not in e._llm.calls, "the obligations on record are the unchanged goal's"
    assert again["goal_obligations"] == first["goal_obligations"]


def test_what_the_reading_reads_moving_reads_it_again(e):
    """The reading reads the goal's scope exclusions with its text: an exclusion declared is a different question."""
    _review(e, "kid")
    tools.edit_scope(e, "kid", ["no network — offline only"], agent="user")
    e.wait_idle()
    _review(e, "kid")
    assert e._llm.calls.count("read") == 1, "a scope moved: the goal is read again"
    t = e.graph.get_task(TaskId("kid"))
    e.revise(TaskId("kid"), dataclasses.replace(t.spec, description="part, sorted"), AgentId("user"))
    e.wait_idle()
    _review(e, "kid")
    assert e._llm.calls.count("read") == 1, "the text moved: read again"


# (b) a dispute stands while its finding recurs

def test_a_dispute_stands_while_its_finding_recurs(e):
    rec = _review(e)
    keys = finding_keys(rec)
    conflict = next(k for k in keys if k.startswith("conflict:"))
    undecided = next(k for k in keys if k.startswith("undecided:"))
    for k in ("c1", conflict, undecided):
        e.dispute_review_finding(TaskId("root"), k, "answered: why it is wrong", AgentId("user"), draft=True)
    assert finding_keys(e.get_critique(TaskId("root"))) == []
    e._llm.conflicts = [{"between": ["kid2", "kid"], "why": "  Clash "}]     # …its sides turned, its text re-spaced
    rec = _review(e)
    assert finding_keys(rec) == [], "the same criterion, conflict and obligation: each dispute stands"
    carried = rec["disputes"]["conflict: kid2, kid — Clash"]
    assert carried["why"] == "answered: why it is wrong" and carried["was"] == conflict


def test_a_dispute_answers_one_finding_and_leaves_with_it(e):
    rec = _review(e)
    conflict = next(k for k in finding_keys(rec) if k.startswith("conflict:"))
    e.dispute_review_finding(TaskId("root"), conflict, "answered", AgentId("user"), draft=True)
    e._llm.conflicts = [{"between": ["kid", "kid2"], "why": "clash"}, {"between": ["kid", "kid2"], "why": "another"}]
    rec = _review(e)
    assert [k for k in finding_keys(rec) if k.startswith("conflict:")] == ["conflict: kid, kid2 — another"], \
        "one dispute to one finding: a second conflict between the same children is open"
    e._llm.conflicts = []
    rec = _review(e)
    assert not any(k.startswith("conflict:") for k in rec.get("disputes") or {}), "no conflict recurs: its dispute goes"
    e._llm.conflicts = [{"between": ["kid", "kid2"], "why": "back"}]
    assert "conflict: kid, kid2 — back" in finding_keys(_review(e)), "a dispute gone does not come back"


def test_a_dispute_stays_on_its_own_finding_whatever_order_they_come_in(e):
    """Two conflicts between the same children: the one disputed keeps its dispute when the checker lists them the
    other way round — the order traded them, and the argued one came back open (critic over bf9efb4)."""
    e._llm.conflicts = [{"between": ["kid", "kid2"], "why": "formats clash"},
                        {"between": ["kid", "kid2"], "why": "ordering clash"}]
    _review(e)
    e.dispute_review_finding(TaskId("root"), "conflict: kid, kid2 — formats clash", "answered", AgentId("user"), draft=True)
    e._llm.conflicts = list(reversed(e._llm.conflicts))
    rec = _review(e)
    assert [k for k in finding_keys(rec) if k.startswith("conflict:")] == ["conflict: kid, kid2 — ordering clash"]
    assert "conflict: kid, kid2 — formats clash" in (rec.get("disputes") or {})


# (c) a verdict stands while what its review read stands

def test_activity_inside_a_child_leaves_the_parents_review_current(e):
    _review(e)
    assert _verified(e)
    e.decompose_task(TaskId("kid"), [(TaskId("kid.a"), spec("a", "ka"), AgentId("user")),
                                     (TaskId("kid.b"), spec("b", "kb"), AgentId("user"))],
                     [CriterionMapping("k1", TaskId("kid.a")), CriterionMapping("k1", TaskId("kid.b"))],
                     register=REGISTER_SPLIT)
    e.wait_idle()
    assert _verified(e), "the child's split is the child's admission"
    declare(e, "kid.a", "kid.b")
    e.wait_idle()
    assert _verified(e), "a Dep edge inside the child's subtree"
    tools.edit_scope(e, "kid", ["no GUI"], agent="user")
    e.wait_idle()
    assert _verified(e), "the child's own scope"
    t = e.graph.get_task(TaskId("kid.a"))
    e.revise(TaskId("kid.a"), dataclasses.replace(t.spec, description="a, reworded"), AgentId("user"))
    e.wait_idle()
    assert _verified(e), "a grandchild's goal is the child's review's, not the parent's"
    e.reassign(TaskId("kid2"), AgentId("someone"))
    e.wait_idle()
    assert _verified(e), "who executes a child"


def _revised(e, edit):
    """The child `kid` revised, each way a contract's content moves."""
    s = e.graph.get_task(TaskId("kid")).spec
    e.revise(TaskId("kid"), {
        "goal": dataclasses.replace(s, description="part, reworded"),
        "criteria": dataclasses.replace(s, criteria=spec("part", "k1", "k1b").criteria),
        "prefill": dataclasses.replace(s, accepted_risks=REGISTER_ITEMS + (AcceptedRiskItem("no GPU on the runner"),)),
        "reads a sibling": dataclasses.replace(s, criteria=s.criteria + (dataclasses.replace(
            spec("p", "reads").criteria[0], depends_on=TaskId("kid2")),))}[edit], AgentId("user"))
    e.wait_idle()


@pytest.mark.parametrize("edit", ["goal", "criteria", "prefill", "reads a sibling"])
def test_a_childs_revision_stales_its_own_review_and_not_its_parents(e, edit):
    _review(e, "kid")
    _review(e)
    assert _verified(e) and _verified(e, "kid")
    _revised(e, edit)
    assert _verified(e), "its parent's split is not re-admitted (§12.10)"
    assert _verified(e, "kid") is (edit == "prefill"), "its own plan's review read its goal and criteria"
    if edit == "reads a sibling":
        assert [(str(d.from_id), str(d.to_id)) for d in e.get_dependencies()] == [("kid2", "kid")]
    e._recompute_checks(TaskId("root"), stale_review=False)
    assert _verified(e), "nor does a later refresh of the parent's checks"


def test_a_challenge_accepted_is_a_revision_as_any(e):
    _review(e, "kid")
    _review(e)
    for sig, more in ((Signal.CHALLENGE, {"reason": "k1 is not decidable"}),
                      (Signal.ACCEPT_CHALLENGE, {"new_spec": spec("part", "k1", "k1b")})):
        assert not e.send_signal_sync(SignalData(signal=sig, task_id=TaskId("kid"), source=AgentId("user"),
                                                 **more)).rejected
    e.wait_idle()
    assert _verified(e) and not _verified(e, "kid")


@pytest.mark.parametrize("edit", ["added", "dropped", "register", "parent_criteria", "covers", "dep"])
def test_a_re_admission_stales_it(e, edit):
    _review(e)
    assert _verified(e)
    if edit == "added":
        e.decompose_task(TaskId("root"), [(TaskId("kid3"), spec("part3", "k3"), AgentId("user"))],
                         [CriterionMapping("c1", TaskId("kid")), CriterionMapping("c1", TaskId("kid3")),
                          CriterionMapping("c2", TaskId("kid2"))])
    elif edit == "dropped":
        e.decompose_task(TaskId("root"), [], [CriterionMapping("c1", TaskId("kid")), CriterionMapping(
            "c2", TaskId("kid"))], drops=("kid2",))
    elif edit == "register":
        e.admit_register(TaskId("root"), Register((UNMODELLED_FAULT, AcceptedRiskItem.denial_of(0.3, "riskier"))),
                         AgentId("user"))
    elif edit == "parent_criteria":
        e.edit_criteria(TaskId("root"), spec("goal", "c1", "c2", "c3").criteria, AgentId("user"))
    elif edit == "covers":
        r = e.graph.get_task(TaskId("root"))
        e._graph.save_task(dataclasses.replace(r, criterion_mappings=r.criterion_mappings
                                               + (CriterionMapping("c1", TaskId("kid2")),)))
        e._recompute_checks(TaskId("root"), stale_review=False)
    else:
        declare(e, "kid", "kid2")
    e.wait_idle()
    assert not _verified(e)


def _reword(e, node, name, text):
    """`name`'s text rewritten, its pins kept."""
    t = e.graph.get_task(TaskId(node))
    e.edit_criteria(TaskId(node), tuple(dataclasses.replace(c, description=text) if c.name == name else c
                                        for c in t.spec.criteria), AgentId("user"))
    e.wait_idle()


def test_a_dispute_leaves_with_an_edit_to_what_it_argued_about(e):
    """A criterion's finding is about its text and its coverers' criteria; a conflict's, about its children's criteria."""
    rec = _review(e)
    conflict = next(k for k in finding_keys(rec) if k.startswith("conflict:"))
    for k in ("c1", conflict):
        e.dispute_review_finding(TaskId("root"), k, "answered", AgentId("user"), draft=True)
    _reword(e, "root", "c2", "c2, reworded")
    assert "c1" not in finding_keys(_review(e)), "an edit to another criterion: the dispute of c1 stands"
    _reword(e, "root", "c1", "c1, now demanding more")
    rec = _review(e)
    assert "c1" in finding_keys(rec), "c1 itself rewritten: the argument was about the old text"
    assert conflict not in finding_keys(rec), "the conflict's children untouched: its dispute stands"
    _reword(e, "kid", "k1", "k1, thinned")
    assert conflict in finding_keys(_review(e)), "a side's criteria rewritten: the argument was about the old ones"


def test_the_childs_packet_is_read_and_its_own_splits_register_is_not(e):
    """Under each part the parent's review reads the packet's pre-filled ACCEPTED_RISKS — its issuer's word — and not
    the register of the part's own split, which bounds the part's claim, not this split's."""
    _review(e)
    e.decompose_task(TaskId("kid"), [(TaskId("kid.a"), spec("a", "ka"), AgentId("user"))],
                     [CriterionMapping("k1", TaskId("kid.a"))], register=REGISTER_SPLIT)
    e.wait_idle()
    own = AcceptedRiskItem("the part's own split leaves locale formats out", UNMODELLED_FAULT.predictability,
                           "no locale in the fixture", "a locale appears", 0.01, "the part is re-split")
    e.admit_register(TaskId("kid"), Register((own, DENIAL)), AgentId("user"))
    e.wait_idle()
    assert own.item not in e.project(TaskId("root")), "the part's own split's register is not the parent's to read"
    assert _verified(e), "a re-admission of the part's own split"
    t = e.graph.get_task(TaskId("kid"))
    e.revise(TaskId("kid"), dataclasses.replace(t.spec, accepted_risks=REGISTER_ITEMS + (AcceptedRiskItem(
        "no GPU on the runner"),)), AgentId("user"))
    e.wait_idle()
    assert "no GPU on the runner" in e.project(TaskId("root")), "the packet's pre-fill is read"
    assert _verified(e), "its revision re-admits no split (§12.10)"


# what a finding is about is the part of the review's read its question reads — one rule, every kind

def _dispute(e, key):
    e.dispute_review_finding(TaskId("root"), key, "answered", AgentId("user"), draft=True)


def _conflict(rec):
    return next(k for k in finding_keys(rec) if k.startswith("conflict:"))


def test_a_conflict_is_about_its_sides_by_id_the_node_itself_included(e):
    e._llm.conflicts = [{"between": ["root (c1)", "kid (k1: parses)"], "why": "the node against its part"}]
    _dispute(e, _conflict(_review(e)))
    e._llm.conflicts = [{"between": ["kid (k1, glossed anew)", "root"], "why": "the node against its part"}]
    assert not any(k.startswith("conflict:") for k in finding_keys(_review(e))), "the same sides by id: it stands"
    _reword(e, "root", "c1", "c1, now demanding more")
    assert any(k.startswith("conflict:") for k in finding_keys(_review(e))), "the node's side rewritten: it leaves"


def test_a_finding_reads_the_nodes_register(e):
    _review(e)
    _dispute(e, "c1")
    e.admit_register(TaskId("root"), Register((UNMODELLED_FAULT, AcceptedRiskItem.denial_of(0.3, "now riskier"))),
                     AgentId("user"))
    e.wait_idle()
    assert "c1" in finding_keys(_review(e)), "the register the checker takes as law replaced: the dispute leaves"


def test_a_finding_reads_the_nodes_goal_and_scope(e):
    tools.edit_scope(e, "root", ["no network — offline only"], agent="user")
    e.wait_idle()
    _review(e)
    _dispute(e, "undecided: [kid] sorts")
    assert "undecided: [kid] sorts" not in finding_keys(_review(e)), "nothing moved: it stands"
    tools.edit_scope(e, "root", [], agent="user")
    e.wait_idle()
    assert "undecided: [kid] sorts" in finding_keys(_review(e)), "the scope it was argued under cleared: it leaves"


def test_an_obligation_stands_while_what_decided_it_stands(e):
    _review(e)
    _dispute(e, "undecided: [kid] sorts")
    e.edit_criteria(TaskId("kid"), spec("part", "k1", "k1b").criteria, AgentId("user"))
    e.wait_idle()
    assert "undecided: [kid] sorts" not in finding_keys(_review(e)), "a decider added: the argument stands"
    _reword(e, "kid", "k1", "k1, thinned")
    assert "undecided: [kid] sorts" in finding_keys(_review(e)), "a decider it was argued over changed: it leaves"


def test_a_deferral_recorded_stales_the_parents_review(e):
    declare(e, "kid2", "kid")
    e.wait_idle()
    _review(e)
    assert _verified(e)
    e.record_session_fit(TaskId("kid"), "larger than a session", False,
                         after={"producers": ["kid2"], "why": "its split reads kid2's format"})
    assert "split after kid2" in e.project(TaskId("root"))
    assert not _verified(e), "the deferral is the parent's plan, and its review read it"


def test_a_finding_answered_by_a_repair_closes_at_the_review_run_again(e):
    """A repair of the node's own contract stales the review, so the finding is no longer read as open nor as closed; a
    repair of a child's leaves it open (§12.10). The review run again closes either."""
    _review(e)
    root = TaskId("root")
    assert "c1" in e.open_l2_findings(root, draft=True)
    _reword(e, "kid", "k1", "k1, now carrying c1")
    assert "c1" in e.open_l2_findings(root, draft=True), "a child's revision answers nothing by itself"
    _reword(e, "root", "c1", "c1, narrowed")
    assert e.open_l2_findings(root, draft=True) is None, "the review read another criterion: no verdict stands"
    e._llm.complete = lambda prompt="", context="", **k: json.dumps(
        # …and the witness finds the repaired pin refusing its falsifier (`runner._witnessed`)
        {"results": [{"n": n, "fails": re.findall(r"^- ((?:\[[\w.-]+\] )?[\w.-]+):", prompt, re.M)}
                     for n in re.findall(r"^(\d+)\. ", prompt.split(R.WITNESS_MARK, 1)[1], re.M)]} if R.WITNESS_MARK in prompt else
        {"items": [{"n": "1", "clauses": [{"clause": "it", "admits": f"a result without {k}", "of": k}
                                          for k in re.findall(r"\((\d+)\) ", prompt.split(R.CLAUSES_MARK, 1)[1].splitlines()[1])]}]}
        if R.CLAUSES_MARK in prompt else
        {"gaps": []} if "# ITS PARTS" in prompt else
        # …a part's reading stands while its goal does: its list is re-checked, and now decided (`_parts_undecided`)
        on_lines(prompt, {"decided": ["1"]}) if "AS ITS READING NAMED THEM" in prompt else
        {"criteria": [{"criterion": c, "verdict": "sufficient", "why": "ok"} for c in ("c1", "c2")], "conflicts": []})
    _review(e)
    assert e.open_l2_findings(root, draft=True) == []


def test_a_review_an_earlier_rule_marked_stale_is_found_standing(e):
    """Read off what it read, with no write: the mark an earlier rule left on a child's revision is not asked."""
    _review(e)
    _revised(e, "criteria")
    e._graph.update_task(TaskId("root"), verified=False)
    assert e.open_l2_findings(TaskId("root"), draft=True) is not None and tools.get_review(e, "root")["verified"]
    e._graph.update_task(TaskId("root"), verified=False)
    _reword(e, "root", "c1", "c1, changed")
    assert e.open_l2_findings(TaskId("root"), draft=True) is None and not tools.get_review(e, "root")["verified"]
