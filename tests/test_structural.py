"""Tests for handlers/structural.py — CHECK-1 through CHECK-6."""
from datetime import datetime, timedelta
from gfso.engine.validation import hole_kind
from gfso.core.types import (Register,
    Task, TaskId, AgentId, Spec, Criteria, CriterionMapping, RiskMapping,
    AcceptedRiskItem, Predictability,
)
from gfso.core.handlers.structural import (check_vertical_deadlines,
                                            
    check_coverage, check_dag, check_deadlines,
    check_accepted_risks, check_risk_nodes, check_delegation,
    check_non_redundancy,
    run_structural,
)
from gfso.core.handlers.constraint import _parse_numeric_bound, check_sufficiency, check_consistency
from gfso.core.protocol.invariants import INTENT
from gfso.engine.validation import _EXEC_GATING_CHECKS
from gfso import tools as T
from tests.support import DENIAL, criterion, make_engine


def _entry(item, pred, why="P<1%, out of budget", **kw) -> AcceptedRiskItem:
    """A register entry with every STD-1 field filled (§9.2)."""
    return AcceptedRiskItem(item, pred, why, kw.get("revisit", "it is seen once"), kw.get("p", 0.01),
                            kw.get("impact", "the release slips a day"), kw.get("component", ""))


def _task(tid: str, desc: str = "", criteria=(), accepted_risks=(), assignee=None, deadline=None, mappings=(), risk_components=(), risks=()) -> Task:
    return Task(
        id=TaskId(tid),
        spec=Spec(desc, tuple(Criteria(c, c) for c in criteria)),
        # the split's register, its decomposer's own carrier (§9.2) — not the packet's pre-fill
        register=Register(tuple(accepted_risks), tuple(risk_components)) if accepted_risks or risk_components else None,
        assignee=AgentId(assignee) if assignee else None,
        deadline=deadline,
        criterion_mappings=tuple(mappings),
        risk_mappings=tuple(RiskMapping(k, TaskId(c)) for k, c in risks),
    )


# === CHECK-1: Coverage (explicit mapping) ===

def test_coverage_pass():
    parent = _task("p", criteria=["perf", "security"], mappings=[
        CriterionMapping("perf", TaskId("c1")),
        CriterionMapping("security", TaskId("c2")),
    ])
    # A COVERER CARRIES CRITERIA. A child with none decides nothing, so it cannot secure a
    # parent criterion (A1, §2) — these fixtures used to assert the opposite by accident.
    c1 = _task("c1", desc="perf optimization", criteria=["p1"])
    c2 = _task("c2", desc="security audit", criteria=["s1"])
    assert check_coverage(parent, [c1, c2]).passed

def test_coverage_fail_uncovered():
    parent = _task("p", criteria=["perf", "security"], mappings=[
        CriterionMapping("perf", TaskId("c1")),
    ])
    c1 = _task("c1", desc="perf optimization", criteria=["p1"])
    result = check_coverage(parent, [c1])
    assert not result.passed
    assert "security" in result.details

def test_coverage_fail_no_mappings():
    parent = _task("p", criteria=["perf"])
    c1 = _task("c1")
    result = check_coverage(parent, [c1])
    assert not result.passed
    assert "no criterion mappings" in result.details

def test_coverage_fail_invalid_child():
    parent = _task("p", criteria=["perf"], mappings=[
        CriterionMapping("perf", TaskId("nonexistent")),
    ])
    c1 = _task("c1")
    result = check_coverage(parent, [c1])
    assert not result.passed
    assert "not found" in result.details

def test_coverage_leaf_skipped():
    parent = _task("p", criteria=["perf"])
    result = check_coverage(parent, [])
    assert result.skipped  # leaf tasks don't need children coverage

def test_coverage_no_criteria():
    parent = _task("p")
    assert check_coverage(parent, []).passed


# === CHECK-2: DAG ===

def test_dag_no_cycle():
    children = [_task("a"), _task("b"), _task("c")]
    edges = [("a", "b"), ("b", "c")]
    assert check_dag(children, edges).passed

def test_dag_cycle():
    children = [_task("a"), _task("b"), _task("c")]
    edges = [("a", "b"), ("b", "c"), ("c", "a")]
    result = check_dag(children, edges)
    assert not result.passed
    # the cycle is NAMED — an anonymous "cycle detected" gives the repair no locus
    for n in ("a", "b", "c"):
        assert n in result.details

def test_dag_empty():
    assert check_dag([], []).passed

def test_dag_checks_D_not_only_dep():
    """§9.5's row is "the graph of D is a DAG" — which this check did not look at at all: it walked
    the Dep edges and reported them under CHECK-2, so §15.3's "a cycle → infinite recursion → an A1
    violation" was verified nowhere. What one split can decide: a node that is its own child, and a
    child repeated in the split."""
    parent = _task("p")
    assert not check_dag([_task("p"), _task("c")], [], parent).passed
    assert not check_dag([_task("c"), _task("c")], [], parent).passed
    assert check_dag([_task("c1"), _task("c2")], [], parent).passed


# === CHECK-3: Deadlines ===

def test_deadlines_consistent():
    now = datetime.now()
    parent = _task("p", deadline=now + timedelta(days=10))
    c1 = _task("c1", deadline=now + timedelta(days=3))
    c2 = _task("c2", deadline=now + timedelta(days=7))
    edges = [("c1", "c2")]
    assert check_deadlines(parent, [c1, c2], edges).passed

def test_deadlines_violated():
    now = datetime.now()
    parent = _task("p", deadline=now + timedelta(days=10))
    c1 = _task("c1", deadline=now + timedelta(days=7))
    c2 = _task("c2", deadline=now + timedelta(days=3))
    edges = [("c1", "c2")]  # c1 depends on c2, but c1.deadline > c2.deadline → violation
    result = check_deadlines(parent, [c1, c2], edges)
    assert not result.passed


# === CHECK-4: ACCEPTED_RISKS (v3.7 §9.2: gates DECOMPOSED nodes only — per-decomposition) ===

def test_accepted_risks_present():
    t = _task("t", accepted_risks=[_entry("api rate limit", Predictability.EXTRAORDINARY), DENIAL])
    assert check_accepted_risks(t, [_task("c1")]).passed

def test_accepted_risks_empty_on_decomposed_fails():
    t = _task("t")
    assert not check_accepted_risks(t, [_task("c1")]).passed

def test_accepted_risks_leaf_skipped():
    """A leaf (D=∅) has no decomposition → ACCEPTED_RISKS vacuous, CHECK-4 does not gate it (§9.2)."""
    assert check_accepted_risks(_task("t"), []).skipped


# === CHECK-5: Risk nodes (STD-3) ===

def test_risk_nodes_covered():
    t = _task("t", risk_components=["drought", "supply_chain"], risks=[("drought", "c1"), ("supply_chain", "c2")])
    c1 = _task("c1", desc="handle drought mitigation")
    c2 = _task("c2", desc="supply_chain backup plan")
    assert check_risk_nodes(t, [c1, c2]).passed
    assert not check_risk_nodes(t, [c1]).passed, "a pair onto a child out of the split covers nothing"

def test_risk_nodes_uncovered():
    t = _task("t", risk_components=["drought", "supply_chain"], risks=[("drought", "c1")])
    c1 = _task("c1", desc="handle drought mitigation")
    result = check_risk_nodes(t, [c1])
    assert not result.passed
    assert "supply_chain" in result.details

def test_a_component_named_in_a_child_s_prose_is_not_a_coverage_claim():
    """The check read `component.lower() in child.description.lower()`, so a node that MENTIONED
    the word covered the risk and a node that mitigated it under another name did not. Coverage is
    recorded by the split's author (`covers_risks`), never inferred from a description."""
    t = _task("t", risk_components=["drought"], risks=[("supply_chain", "c1")])
    mentions = _task("c1", desc="assumes no drought in the trial window")
    result = check_risk_nodes(t, [mentions])
    assert not result.passed, "a word in a description is not a claim that the node covers the risk"
    assert "drought" in result.details

def test_a_component_nothing_records_is_not_met():
    """§9.5 quantifies over every component: with no record for any of them none is covered, and ⊥ is not met (§2.3) —
    the same refusal as one uncovered beside a covered one, naming every component and the field to fill. It was a
    skipped pass, so declaring one mitigation refused a split that declaring none admitted."""
    t = _task("t", risk_components=["drought", "flood"])
    result = check_risk_nodes(t, [_task("c1", desc="handle drought mitigation")])
    assert not result.passed and not result.skipped, result
    assert "uncovered risk components: drought, flood" in result.details and "covers_risks" in result.details

def test_risk_nodes_no_components():
    t = _task("t")
    assert check_risk_nodes(t, []).passed

def test_risk_nodes_no_children():
    t = _task("t", risk_components=["drought"])
    assert not check_risk_nodes(t, []).passed


# === CHECK-6: Delegation ===

def test_delegation_all_assigned():
    children = [_task("c1", assignee="a1"), _task("c2", assignee="a2")]
    assert check_delegation(children).passed

def test_delegation_missing():
    children = [_task("c1", assignee="a1"), _task("c2")]
    result = check_delegation(children)
    assert not result.passed
    assert "c2" in result.details

def test_delegation_quantifies_over_leaves_only():
    """§9.5: "∀ leaf t: Del(t) ≠ ∅". A child that decomposes FURTHER is accountable through its own
    children (§2 Del is per node); demanding an executor for it reads Del as a label. Without the
    caller's leaf information every child is treated as a leaf — the conservative read."""
    children = [_task("leaf", assignee="a1"), _task("branch")]
    assert check_delegation(children, None, {"branch"}).passed
    assert not check_delegation(children, None, set()).passed

def test_delegation_covers_the_node_itself_when_it_is_a_leaf():
    """The literal case §9.5 names, and the one nobody ran: a leaf with no parent to check it."""
    assert not check_delegation([], _task("root")).passed
    assert check_delegation([], _task("root", assignee="a1")).passed


# === CHECK-1b: Non-redundancy (second side of FM-1) ===

def test_non_redundancy_pass():
    parent = _task("p", criteria=["perf"], mappings=[CriterionMapping("perf", TaskId("c1"))])
    c1 = _task("c1", desc="perf work")
    assert check_non_redundancy(parent, [c1]).passed

def test_non_redundancy_fail_superfluous_child():
    parent = _task("p", criteria=["perf"], mappings=[CriterionMapping("perf", TaskId("c1"))])
    c1 = _task("c1", desc="perf work")
    c2 = _task("c2", desc="unrelated extra")  # mapped to nothing
    result = check_non_redundancy(parent, [c1, c2])
    assert not result.passed
    assert "c2" in result.details

def test_a_child_mapped_by_the_intent_criterion_alone_is_an_orphan():
    """The go maps the root's intent criterion to every part (`with_the_intent`), so a mapping to it says nothing about
    what the part does: a child it alone maps addresses no criterion of the split (§9.5, FM-1.e)."""
    parent = _task("p", criteria=["perf", INTENT], mappings=[
        CriterionMapping("perf", TaskId("c1")), CriterionMapping(INTENT, TaskId("c1")), CriterionMapping(INTENT, TaskId("c2"))])
    result = check_non_redundancy(parent, [_task("c1", desc="perf work"), _task("c2", desc="unrelated extra")])
    assert not result.passed and "c2" in result.details and "c1" not in result.details

def test_non_redundancy_leaf_skipped():
    assert check_non_redundancy(_task("p", criteria=["x"]), []).skipped


# === CHECK-4 record form (§9.2: an incomplete record is not an ACCEPTED_RISKS record) ===

def _task_neg(accepted_risks):
    return Task(id=TaskId("t"), spec=Spec("t", ()), register=Register(tuple(accepted_risks)))

_KID = [Task(id=TaskId("k"), spec=Spec("k", ()))]  # decomposed → CHECK-4 gates

def test_accepted_risks_record_unclassified_fails_on_decomposed():
    """The predictability verdict is mandatory per factor (§9.2) — it doubles as the risk-vs-scope
    discriminator: no materialization P → scope boundary (goal criteria/CHECK-1), not ACCEPTED_RISKS."""
    r = check_accepted_risks(_task_neg([AcceptedRiskItem("x"), DENIAL]), _KID)
    assert not r.passed and "predictability" in r.details

def test_accepted_risks_record_ordinary_contradiction_fails():
    """A self-declared ORDINARY factor in ACCEPTED_RISKS is an internal contradiction of the record (§9.3)."""
    r = check_accepted_risks(_task_neg([_entry("drought", Predictability.ORDINARY), DENIAL]), _KID)
    assert not r.passed and "ORDINARY" in r.details

def test_accepted_risks_record_statistical_needs_justification():
    bad = _task_neg([_entry("rare outage", Predictability.STATISTICAL, why=""), DENIAL])
    assert not check_accepted_risks(bad, _KID).passed
    ok = _task_neg([_entry("rare outage", Predictability.STATISTICAL), DENIAL])
    assert check_accepted_risks(ok, _KID).passed

def test_accepted_risks_record_extraordinary_ok():
    t = _task_neg([_entry("meteorite", Predictability.EXTRAORDINARY), DENIAL])
    assert check_accepted_risks(t, _KID).passed


def _naming(entry):
    return Task(id=TaskId("t"), spec=Spec("t", (Criteria("build", "it builds"),)), register=Register((entry, DENIAL)))


def test_an_entry_naming_a_criterion_is_reported_and_its_form_still_checked():
    """K8: a statistical risk to the outcome a criterion states names it (§9.4) — reported, not refused; the canon's
    CHECK-4 row reads form only (§9.5), and that form is checked on THIS entry too: an ORDINARY one, one with no
    predictability or no STD-1 fields stays refused. No entry retires a criterion — the verdict door refuses that."""
    honest = check_accepted_risks(_naming(_entry("mirror outage: the build step cannot fetch", Predictability.STATISTICAL)), _KID)
    assert honest.passed and "build" in honest.details and "retires no criterion" in honest.details
    ordinary = check_accepted_risks(_naming(_entry("build breaks", Predictability.ORDINARY)), _KID)
    assert not ordinary.passed and "ORDINARY" in ordinary.details
    bare = check_accepted_risks(_naming(AcceptedRiskItem("build breaks")), _KID)
    assert not bare.passed and "predictability" in bare.details
    unfilled = check_accepted_risks(_naming(_entry("build breaks", Predictability.STATISTICAL, why="")), _KID)
    assert not unfilled.passed and "justification" in unfilled.details


def test_every_entry_carries_its_estimate():
    """STD-1's four fields, its estimate filled — a P in (0, 1] and an impact (§9.2, CHECK-4 §9.5)."""
    for missing in ({"p": None}, {"p": 0}, {"p": 1.5}, {"impact": ""}, {"revisit": ""}):
        r = check_accepted_risks(_task_neg([_entry("outage", Predictability.STATISTICAL, **missing), DENIAL]), _KID)
        assert not r.passed, missing


def test_a_split_carries_its_own_denial():
    """Every split is a pre-registered hypothesis, so its register states the odds of its own denial by S (§9.5):
    absent, with no P, or grouped into a component, CHECK-4 refuses — the decomposer's own entry lifts it."""
    fault = _entry("outage", Predictability.STATISTICAL)
    r = check_accepted_risks(_task_neg([fault]), _KID)
    assert not r.passed and "own denial by S" in r.details
    assert not check_accepted_risks(_task_neg([fault, AcceptedRiskItem.denial_of(None, "a guess")]), _KID).passed
    grouped = AcceptedRiskItem(**{**DENIAL.__dict__, "component": "vendor"})
    assert not check_accepted_risks(_task_neg([fault, grouped]), _KID).passed
    assert check_accepted_risks(_task_neg([fault, DENIAL]), _KID).passed
    assert check_accepted_risks(_task_neg([DENIAL]), _KID).passed, "the denial alone makes the register nonempty"


def test_a_component_is_met_by_its_grouped_entry():
    """CHECK-5: a risk node, or the component's grouped ACCEPTED_RISKS entry (§9.4)."""
    grouped = _entry("vendor down", Predictability.STATISTICAL, component="vendor")
    t = _task("t", accepted_risks=[grouped, DENIAL], risk_components=["vendor"])
    assert check_risk_nodes(t, [_task("c1")]).passed
    t2 = _task("t", accepted_risks=[DENIAL], risk_components=["vendor"], risks=[("other", "c1")])
    assert not check_risk_nodes(t2, [_task("c1")]).passed
    # …only where STD-2 grades it statistical: a component groups historical problems (critic r4, 2026-10-04)
    for grade in (Predictability.EXTRAORDINARY, None):
        t3 = _task("t", accepted_risks=[_entry("vendor down", grade, component="vendor"), DENIAL],
                   risk_components=["vendor"], risks=[("other", "c1")])
        r = check_risk_nodes(t3, [_task("c1")])
        assert not r.passed and "not graded STATISTICAL" in r.details, (grade, r.details)


def test_accepted_risks_naming_own_criterion_is_a_contract_amendment_not_a_risk():
    """Measured live (BCB/93, 2026-07-17): the agent wrote ACCEPTED_RISKS = "test_values criterion cannot
    pass — canonical test has design flaw" (EXTRAORDINARY, well-formed by every other rule) while
    `test_values` stayed a criterion of the SAME node; the validator then excused the red criterion by
    it → false PASS. A criterion is the obligation (§2.3), not an acceptable risk factor (§9.2) — the
    canon path for a criterion believed defective is CHALLENGE or the issuer's revision."""
    t = _task("t", criteria=["test_values", "shape"],
              accepted_risks=[AcceptedRiskItem("test_values criterion cannot pass - test has a design flaw",
                                       Predictability.EXTRAORDINARY)])
    r = check_accepted_risks(t, _KID)
    assert not r.passed and "test_values" in r.details and "CHALLENGE" in r.details
    # the same excuse hidden in the justification is the same amendment
    t2 = _task("t", criteria=["test_values"],
               accepted_risks=[AcceptedRiskItem("flaky expectations", Predictability.EXTRAORDINARY,
                                        "no implementation can ever satisfy test_values")])
    assert not check_accepted_risks(t2, _KID).passed


def test_accepted_risks_about_a_real_external_factor_still_passes():
    """The guard is word-boundary exact on THIS node's criterion names — a genuine risk record that
    merely shares vocabulary with the domain is not touched (no ritual, no false gate)."""
    t = _task("t", criteria=["docs", "tests_green"],
              accepted_risks=[_entry("the vendor's docs_portal may be down at release",
                                     Predictability.STATISTICAL, "P<5%, mirror available"), DENIAL])
    assert check_accepted_risks(t, _KID).passed


# === Full run ===

def test_run_structural_returns_all_checks():
    # The check set is the CANON's L0 list (§9.5): CHECK-1, 1b, 2–6 — no invented check names.
    parent = _task("p", criteria=["perf"], accepted_risks=["risks"], mappings=[
        CriterionMapping("perf", TaskId("c1")),
    ])
    child = _task("c1", desc="perf work", assignee="a1")
    results = run_structural(parent, [child])
    names = [r.check_name for r in results]
    # Seven canon rows, plus §4.5(6) — a canon RULE with no canon CHECK — plus A1:procedure, a
    # DESIGN DECISION operationalizing A1 on the node's own contract (A1 asks that a decidable
    # predicate exist, "not which one it is" — §4.1; this asks it to be written down, before the
    # work). Each extra is reported under its OWN name and never folded into a CHECK row.
    assert len(results) == 9
    for expected in (
        "CHECK-1:coverage", "CHECK-1b:no_orphan", "CHECK-2:dag",
        "CHECK-3:deadlines", "CHECK-4:accepted_risks",
        "CHECK-5:risk_nodes", "CHECK-6:delegation", "§4.5(6):vertical_deadlines",
        "A1:procedure",
    ):
        assert expected in names


# === CHECK-7/8: the numeric-bound tier must DEGRADE, never crash ===

def test_numeric_bound_ignores_non_numbers():
    r"""`[\d.]+` also matched a run of dots: a markdown criterion ("`> ...` renders as a
    blockquote") reached float('...') and threw, taking a whole auto_decompose down with a 422.
    A tier that cannot machine-check something reports it — it does not raise."""
    assert _parse_numeric_bound("`> ...` renders as a blockquote") is None
    assert _parse_numeric_bound("a line starting with > ... is quoted") is None
    assert _parse_numeric_bound("response_time < 200ms") == ("response_time", "<", 200.0)
    assert _parse_numeric_bound("coverage >= 80.5%") == ("coverage", ">=", 80.5)


def test_check7_survives_markdown_criteria():
    """End to end at the check level: the parent's markdown criterion must come back skipped
    (beyond tier), not blow up the caller."""
    parent = _task("p", criteria=["`> ...` renders as a blockquote"], mappings=[
        CriterionMapping("`> ...` renders as a blockquote", TaskId("c1"))])
    child = _task("c1", criteria=["emits <blockquote> for a quoted line"])
    assert check_sufficiency(parent, [child]).passed
    assert check_consistency([child]).passed


def test_a_child_outliving_its_parent_is_reported_under_its_own_rule():
    """The VERTICAL deadline rule (§4.5 item 6) — a canon RULE with no canon CHECK.

    A child whose deadline is not before its parent's cannot compose into it in time: the plan
    promises a passage the clock denies. It used to be reported inside CHECK-3's own result, tagged
    only in the details — and the execution gate matches on the NAME, so a rule §9.5 does not carry
    refused execution citing §9.5, which `formal/README.md` #6 forbids in prose and the gate's own
    comment forbids in principle. It now has its own name and is not in the gate.
    """
    now = datetime(2026, 1, 1)
    parent = _task("p", criteria=["c1"], deadline=now + timedelta(days=5))
    late = _task("late", criteria=["k"], deadline=now + timedelta(days=9))
    ok = _task("ok", criteria=["k"], deadline=now + timedelta(days=2))

    bad = check_vertical_deadlines(parent, [late])
    assert not bad.passed and "child late" in bad.details
    assert bad.check_name.startswith("§4.5(6)")
    assert check_vertical_deadlines(parent, [ok]).passed
    # …and CHECK-3 keeps to the row it actually is: the horizontal Dep rule.
    assert check_deadlines(parent, [late], []).passed


def test_check3_stays_silent_when_no_deadlines_are_set():
    """A deadline is a design decision, not a mandatory field (§2) — absence is not a violation."""
    parent = _task("p", criteria=["c1"])
    assert check_deadlines(parent, [_task("k", criteria=["k1"])], []).passed


# === The gate IS the canon's Syntactic level (§11.5) ===

def test_the_execution_gate_is_exactly_the_canons_syntactic_level():
    """§9.5/§11.5 lists seven checks at Level 0 and then rules: "a decomposition that fails the Syntactic
    level is not admitted to execution". So the gate is the level — not a selection from it.

    Four of the seven used to gate. CHECK-4/5/6 were called "completeness documentation" and only
    surfaced, which made an empty ACCEPTED_RISKS register admissible where §9.2 says a decomposition
    without one is incomplete by definition. This pins both directions: every canon row gates, and
    CHECK-1c — an engineering addition with no canon row — does not.
    """
    canon_level_0 = {"CHECK-1", "CHECK-1b", "CHECK-2", "CHECK-3", "CHECK-4", "CHECK-5", "CHECK-6"}
    gated = {p.rstrip(":") for p in _EXEC_GATING_CHECKS}
    # …less CHECK-3, which v4.1 gates only at the ADMISSION that sets the deadlines and flags afterwards (§11.5,
    # §12.10) — `admission.deadlines_the_act_sets`
    assert gated == canon_level_0 - {"CHECK-3"}

    # THE BATTERY MAY SAY MORE THAN THE GATE ENFORCES, and what it adds must be NAMED. Two extras,
    # for two different reasons: `CHECK-1c` is an engineering addition with no canon rule behind it,
    # and `§4.5(6)` is a canon RULE the canon gives no CHECK for (`formal/README.md` #6). Neither
    # gates. The vertical deadline rule used to ride inside CHECK-3's own result, tagged only in the
    # details — and since the gate matches on the NAME, it refused execution under a canon check's
    # name, which is the one thing this test exists to forbid (audited 2026-09-05, F4).
    produced = {r.check_name.split(":")[0] for r in run_structural(_task_neg(()), [])}
    assert produced - {"CHECK-1c", "§4.5(6)", "A1"} <= canon_level_0
    assert "§4.5(6)" in produced, "the vertical rule must still be SAID, just not enforced here"
    assert not any(p.startswith("§4.5") for p in _EXEC_GATING_CHECKS)
    assert "CHECK-1c" not in gated                          # …and it stays out of the gate
    # A1:procedure DOES refuse execution — and not through this filter. Stated at its real grade:
    # it is NOT a canon row, and it is not A1 read off the canon either (A1 asserts a decidable
    # predicate exists, not that it is written down — §4.1). It is a product rule with a canon
    # PARENT: the demand that the procedure be fixed before the work is Inv-1's pre-registration
    # (§12.3). The finding this test was written for is a rule acquiring a canon check's authority
    # under that check's NAME; this one refuses under its own name, visible as its own clause in
    # `_accept_rules` / `execution_blocked_by`, and the battery filter stays exactly the seven.
    # Whether a product rule may gate at all is the author's call, and it is flagged to him as one.
    assert "A1" not in gated, "A1 gates as its own named clause, never inside a CHECK row"


def test_the_agent_door_can_declare_a_scope_boundary():
    """`scope` must be readable on input, not only reported on output.

    A scope BOUNDARY (a capability the goal deliberately excludes) has no materialization
    probability, so CHECK-4 refuses it in the risk register by design (§9.2). With the Syntactic
    level gating execution, a door that could not set `scope` left the agent nowhere legal to put
    one: the register the gate demands would have had to hold what the register forbids.
    """
    e = make_engine(llm=None)
    e.start()
    out = T.create_task(e, "goal", {"description": "billing computation",
                                    "criteria": [criterion("c", "totals are right")],
                                    "scope": ["payment gateway — a separate goal"]}, "alice")
    assert out["scope"] == ["payment gateway — a separate goal"]
    assert e.graph.get_task(T.TaskId("goal")).spec.scope == ("payment gateway — a separate goal",)
    e.stop()


def test_a_child_due_after_its_parent_is_a_flag_for_its_issuer_not_advice():
    """§11.5, §12.10: item (6)'s crossing past the admission that set it is FLAGGED to the issuer who can revise, as
    CHECK-3's along Dep is — never shown as optional advice (audit K10, 2026-11-28)."""
    assert hole_kind("§4.5(6):vertical_deadlines") == hole_kind("CHECK-3:deadlines") == "flag"
    assert hole_kind("CHECK-1c:anti_mock") == "advisory"
