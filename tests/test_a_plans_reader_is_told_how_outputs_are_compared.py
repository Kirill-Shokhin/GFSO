"""Each reading of a plan's review that judges what a pinned command check refuses — whether the parts secure the goal,
what the criteria decide of an obligation (a part's and the goal's), and the witness — is told of each check whether its
whole output or a part of it is compared, and the comparison rule in the words the plan's author gets (`OUTPUT_READ`,
`EXACT_READ`), each statement of it what the system decides (`observe.holds`). Untold, a finding on it cannot be decided;
told a rule the system does not follow, a witness closes a finding over a result the check lets through (§2.4, §9.6 CHECK-7
at its informal end).

CONTROLS (each run, each red): `COMPARED` left out of the checker's prompt, of `PINS_DECIDE` or of the witness's;
`Probe.compared` left out of `pinned_lines`, or its two modes swapped; the readings' keys taken from the text shown; the rule
saying that anything beside the expected output fails the check, on its errors too; a statement of it with no run."""
import dataclasses
import hashlib
import re

import pytest

import gfso.critic.runner as R
from gfso import observe
from gfso.core.graph.review import digest
from gfso.core.protocol.procedure import EXACT_READ, EXACT_TEXT, OUTPUT_READ
from gfso.core.types import Criteria, CriterionMapping, Probe, Spec, Task, TaskId
from tests.test_a_split_is_admitted_over_its_answered_review import engine, _gate_on  # noqa: F401
from tests.test_l2_converges import FIRST, GOAL, RECHECK, WITNESS, Reader, _kid, _round, still

CHECKER = "Assess EVERY parent criterion"
MODES = {"run-whole": ("the whole output", {"expect": "3 5 4", "exact": True}),
         "run-part": ("a part of the output", {"expect": "3 5"}),
         "run-empty": ("the whole output", {"expect": "", "exact": True}),
         "run-exit": ("its exit code alone", {"expect": ""})}
CHECKS = [{"behaviour": f"it does {cmd}", "command": cmd, **kw} for cmd, (_, kw) in MODES.items()]


def _part(*crit):
    kid = _kid("part 1", *crit)
    kid["spec"]["criteria"][0]["check"] = [dict(c) for c in CHECKS]
    return kid


def _put(e, node: str, c: Criteria):
    """`node` as the graph holds it with `c` its one criterion."""
    t = e.graph.get_task(TaskId(node))
    e._graph.save_task(t := dataclasses.replace(t, spec=dataclasses.replace(t.spec, criteria=(c,))))
    return t


def _told(prompt: str) -> None:
    assert R.COMPARED in prompt, "the comparison rule is not said"
    for cmd, (mode, _) in MODES.items():
        lines = re.findall(rf"^ *- pinned check .*`{cmd}`.*$", prompt, re.M)
        assert lines and all(f"({mode})" in line for line in lines), f"{cmd}: {lines}"


@pytest.fixture
def prompts(engine, monkeypatch):  # noqa: F811
    """What every reading of a review was asked, its finding open and then read decided, so that a witness runs."""
    first = Reader(GOAL, [FIRST])
    assert _round(engine, monkeypatch, _part(), first) == ["undecided: [k1] it logs its errors"]
    second = Reader(GOAL, [still(decided=["1"])])
    assert _round(engine, monkeypatch, _part("c1", "c1b"), second) == []
    return first.prompts + second.prompts


@pytest.mark.parametrize("mark", [CHECKER, RECHECK, WITNESS], ids=["parts secure the goal", "deciding", "witness"])
def test_a_reading_is_told_of_each_check_how_its_output_is_compared(prompts, mark):
    asked = [p for p in prompts if mark in p]
    assert asked, "the reading was not made"
    for p in asked:
        _told(p)


def test_the_goals_own_obligations_are_decided_with_it_told(engine):  # noqa: F811
    root = _put(engine, "root", Criteria("g1", "it counts", check=tuple(Probe(**c) for c in CHECKS)))
    R._decide(engine, root, r := Reader(decide=[still(decided=["1"])]), ({"obligation": "it counts", "admits": "a"},))
    assert r.prompts
    for p in r.prompts:
        _told(p)


#: each statement of the rule the readers are told, with the runs that show it: (the check, the run, whether it holds)
_run = lambda out="", err="", rc=0: {"stdout": out, "stderr": err, "rc": rc}
WHOLE, PART, EMPTY, EXIT = (Probe("b", "cmd", **MODES[k][1]) for k in ("run-whole", "run-part", "run-empty", "run-exit"))
RULE = {
    "The whole output: an output that is the `expect`, nothing more, less or other, matches.": [
        (WHOLE, _run("3 5 4"), True), (WHOLE, _run("3 5 4 9"), False), (WHOLE, _run("3 5"), False),
        (WHOLE, _run("3 5 7"), False), (EMPTY, _run(), True), (EMPTY, _run("x"), False)],
    "A part of the output: an output that shows the `expect` anywhere matches, whatever else it shows.": [
        (PART, _run("a 3 5 4"), True), (PART, _run("3 4"), False)],
    "its standard output alone, and its standard output followed by its errors, are each compared, and the check holds when "
    "either matches": [
        (WHOLE, _run("3 5", "4"), True), (WHOLE, _run("", "3 5 4"), True), (WHOLE, _run("3 5", "9"), False),
        (WHOLE, _run("9", "3 5 4"), False), (PART, _run("", "3 5"), True)],
    "errors beside a standard output that matches do not fail it": [
        (WHOLE, _run("3 5 4", "DeprecationWarning: noise"), True), (EMPTY, _run("", "Traceback"), True),
        (PART, _run("3 5", "noise"), True)],
    "a match holds whatever the exit code": [(WHOLE, _run("3 5 4", rc=1), True), (PART, _run("3 5", rc=1), True)],
    "whitespace runs count as one, `\\n` as a newline": [
        (WHOLE, _run("3  5\n4\n"), True), (Probe("b", "cmd", "3\\n5", exact=True), _run("3\n5\n"), True)],
    "Its exit code alone: the check holds when the run exits 0, whatever it prints.": [
        (EXIT, _run("anything", "at all"), True), (EXIT, _run(rc=1), False)],
}


@pytest.mark.parametrize("says", RULE)
def test_each_statement_of_the_rule_is_what_the_system_decides(says):
    assert says in R.COMPARED
    for p, run, held in RULE[says]:
        assert observe.holds(run, p) is held, f"told «{says}», the system decides {p.expect!r} over {run} otherwise"


def test_the_rule_states_nothing_no_run_shows():
    """A statement added or reworded stands in `RULE`, with its runs, or the rule is not told."""
    left = R.COMPARED
    for says in RULE:
        left = left.replace(says, "", 1)
    assert re.sub(r"[\s:;,.]+", " ", left).strip() == (
        "What of a pinned command's run is compared stands beside its `expect` Of a run compared in either way and")


def test_the_streams_and_the_whitespace_are_the_authors_own_words():
    for one in (OUTPUT_READ, EXACT_READ):
        assert EXACT_TEXT.count(one) == R.COMPARED.count(one) == 1


@pytest.mark.parametrize("exact", [True, False])
def test_a_stored_reading_stands_over_a_criterion_nobody_changed(engine, exact):  # noqa: F811
    """What a criterion's readings and a goal's deciders are keyed by is the text they were keyed by before a reader was
    told more: saying more re-reads no stored review."""
    c, text = Criteria("n", "d", check=(Probe("b", "cmd", "x", exact=exact),)), "n: d\n    - pinned check — b: `cmd` → expect: x"
    assert R.criterion_digest(c) == digest(f"- {text}")
    root = dataclasses.replace(_put(engine, "root", c), criterion_mappings=(CriterionMapping("n", TaskId("kid")),))
    engine._graph.save_task(Task(TaskId("kid"), Spec("part", (c,)), parent_id=TaskId("root")))
    assert R._deciders(engine, root) == sorted(
        hashlib.sha256(f"- {tag}{text}".encode()).hexdigest()[:16] for tag in ("", "[kid] "))
