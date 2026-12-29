"""A settled node's check that does not hold on the tree a landing delivers is that landing's FAIL, its entry naming the
node and the check — also where the file the check names is gone, whoever removed it and whenever; one not finished in time
leaves it undecided. The landing is main's consumer: what broke in main by it is read in its own validation (§8.6). A check
that no longer applies leaves by its decomposer's own act (§12.14), never by its file's absence.

CONTROLS: leave the settled checks out of `validation.parts_procedure` → the FAIL; drop the node from the names
`landing_procedure` gives → the naming; leave out a red check whose file is absent → the deletions; drop the last condition
of `_contact_reading`'s unrepaired → the repair is refused as the plan's; sort without `lands` in `_observe_pins` → the
order; run `_held_before`'s checks again → no round reaches the last; read `matched` alone in `_held_now` → the unparsed
row held."""
import json
import time
from pathlib import Path
from unittest import mock

import pytest

import gfso.engine.validation as V
import gfso.observe as O
import gfso.tools as T
import gfso.validate as VAL
from gfso.adapters.llm.stub import StubLLM
from gfso.core.protocol.accounting import UNPARSED
from gfso.core.types import State, TaskId
from gfso.roster import AgentRegistry
from tests import test_a_node_works_in_its_own_place as NP
from tests.engines import _RISK, _kid
from tests.landings import LANDING, MARK, Plan, landing, pins, shows
from tests.support import BREAKS, criterion, declare, make_engine

#: what the landing's entry says of the settled checks it left out, and of those no run reached
LEFT_OUT, NEVER_RUN = "settled_checks_left_out", "settled_checks_never_run"


def _plan(tmp_path, *own):
    """Two directions' settled pieces, `root.a` and `root.b` pinning a.txt alike, and a landing over them."""
    p = Plan(tmp_path, _kid("root.a", ["g"], shows("ka", "a.txt", "alpha")),
             _kid("root.dir", ["g"], shows("kd", "d.txt", "delta")), landing(*own), a="alpha", d="delta", b="beta", l="landed")
    p.split("root.dir", _kid("root.dir.b", ["kd"], shows("kb", "b.txt", "beta"), shows("kb2", "a.txt", "alpha")))
    p.settle("root.a", "root.dir.b")
    p.start = p.commit
    return p


def test_a_settled_check_red_on_the_delivered_tree_fails_the_landing_by_its_node_and_check(tmp_path):
    p = _plan(tmp_path)
    p.tree(a="broken")
    assert p.validated(LANDING) == "fail"
    rec = p.e.get_exec_verdict(LANDING)
    assert rec["verdict"] == "FAIL" and rec["failed_criteria"] == ["lands"]
    said = p.entry()["evidence"]
    assert "root.a/ka#" in said and "root.dir.b/kb2#" in said and "broken" in said, said
    assert "root.dir.b/kb#" not in said, "a check that held is named as failing"
    assert p.ran.count("cat a.txt") == 1
    assert p.e.graph.get_state(TaskId("root.a")) == State.DONE, "the settled node's own verdict stands"


def test_with_every_settled_check_holding_the_verdict_is_its_own_criterias(tmp_path):
    p = _plan(tmp_path, shows("own", "o.txt", "omega"))
    p.tree(o="wrong")
    assert p.validated(LANDING) == "fail"
    assert p.e.get_exec_verdict(LANDING)["failed_criteria"] == ["own"]
    p.tree(o="omega")
    assert p.validated(LANDING) == "pass" and p.e.graph.get_state(LANDING) == State.DONE
    assert p.ran[:2] == ["cat l.txt", "cat o.txt"], "the neighbours' checks took the landing's own ones' time"
    assert "ran 2 more check(s) settled nodes" in p.packets[-1], "each held check is a paid row again"
    assert "PINNED CHECK [root.a/ka#" not in p.packets[-1]


def test_a_settled_check_past_its_time_leaves_the_landing_undecided(tmp_path):
    p, was = _plan(tmp_path), VAL._observe_pins

    def cut(*a, **k):
        """The system's rows, root.a's own cut by its bound."""
        return {at: {"timed_out": True, "whole": True, "note": "did not finish in 60 s"} if at[1].startswith("root.a/")
                else o for at, o in was(*a, **k).items()}
    with mock.patch.object(VAL, "_observe_pins", cut):
        out = p.validated(LANDING)
    assert out == VAL.BOTTOM and p.e.graph.get_state(LANDING) == State.VALIDATING
    kept = p.e.refused_report_for_this_delivery(LANDING)
    assert "root.a/ka#" in str(kept["defects"]) and "did not finish" in str(kept["defects"]), kept
    assert p.e.current_exec_verdict(LANDING) is None


#: a settled check that runs its own test file, and the tree it settled on
TESTED = {"t": "print(open('prod.txt').read())", "prod": "good"}


def _tested(tmp_path, command: str = "python t.txt", expect: str = "good", **settled) -> Plan:
    """`root.a` settled on `command` over `settled` (else `TESTED`), and a landing over it."""
    p = Plan(tmp_path, _kid("root.a", ["g"], pins("ka", command, expect=expect, mutation=BREAKS)), landing(), l="landed",
             **(settled or TESTED))
    p.settle("root.a")
    p.start = p.commit
    return p


@pytest.mark.parametrize("command, expect, settled, gone, broken", [
    ("python t.txt", "good", TESTED, "t", {"prod": "broken"}),
    ("python app.txt", "ok", {"app": "print('ok')"}, "app", {}),
    ("cat old.txt 2>/dev/null; cat prod.txt", "good", {"old": "x", "prod": "good"}, "old", {"prod": "broken"})],
    ids=["its red test", "the product", "a file beside the broken one"])
@pytest.mark.parametrize("when", ["by the delivery", "before the start", "the start named on the finished work"])
def test_no_absent_file_excuses_a_settled_check(tmp_path, command, expect, settled, gone, broken, when):
    p = _tested(tmp_path, command, expect, **settled)
    p.tree(gone)
    if when == "before the start":
        p.start = p.commit
    p.tree(**broken)
    if when == "the start named on the finished work":
        p.start = p.commit
    assert p.validated(LANDING) == "fail" and p.e.graph.get_state(LANDING) == State.REWORKING
    assert "root.a/ka#" in p.entry()["evidence"] and LEFT_OUT not in p.entry(), p.entry()


@pytest.mark.parametrize("gone", [("t.txt",), ()], ids=["it deleted the red test too", "it broke the product"])
def test_a_piece_that_broke_main_is_the_fail_of_the_landing_that_takes_it_in(tmp_path, gone):
    """In the system's own flow: the landing's place takes its producer's work in before its own work begins."""
    base = NP._repo(tmp_path / "ws")
    for name, text in TESTED.items():
        (base / f"{name}.txt").write_text(text + "\n")
    NP._git(base, "add", "-A"), NP._git(base, "commit", "-qm", "main")
    e = make_engine(llm=StubLLM(), validate_signals=True)
    e.start()
    e.project_name = "p"
    agents = AgentRegistry(path=str(tmp_path / "agents.json"))
    for aid in ("exec-1", "exec-2", "exec-3", "val-1"):
        agents.register(aid, "llm-validator" if aid == "val-1" else "llm-executor", workdir=str(base), project="p")
    NP._the_system_accepts(e, agents)
    T.create_task(e, "par", {"description": "w", "criteria": [criterion("g", "G holds")]}, assignee="exec-1")
    T.decompose(e, "par", [{**_kid(n, ["g"], c), "assignee": who} for n, who, c in (
        ("z", "exec-2", pins("kz", "python t.txt", expect="good", mutation=BREAKS)),
        ("a", "exec-2", criterion("a_ok")), ("b", "exec-3", criterion("b_ok")))], accepted_risks=_RISK)
    T.signal(e, "par", "ACCEPT", "exec-1")
    declare(e, "z", "a", glue="a stands on z")
    declare(e, "a", "b", glue="b lands a")
    e.set_runs(TaskId("b"), MARK, e.graph.issuer_of(TaskId("b")))

    class Deletes(NP._Executor):
        """The producer's session: it removes `gone` from its place, then works."""

        def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
            """One session."""
            for name in gone:
                (Path(cwd) / name).unlink()
            return super().run_agent(system, user, allowed_tools, cwd=cwd, timeout=timeout)
    sessions = {"z": NP._Executor("z", {"z.c": "z"}), "a": Deletes("a", {"prod.txt": "broken\n"}),
                "b": NP._Executor("b", {"b.c": "b"}), "par": NP._Executor("par", {})}
    state = lambda n: e.graph.get_state(TaskId(n))
    NP._run(e, agents, sessions, lambda: state("b") in (State.DONE, State.REWORKING) or len(sessions["b"].calls) > 1)
    rec = e.get_exec_verdict(TaskId("b"))
    e.stop()
    assert state("a") == state("z") == State.DONE and state("b") != State.DONE
    assert rec["verdict"] == "FAIL" and "z/kz#" in rec["per_criterion"][0]["evidence"], rec
    assert LEFT_OUT not in rec["per_criterion"][0]


def test_an_intended_removal_is_the_decomposers_act_and_lifts_the_fail(tmp_path):
    p = _tested(tmp_path)
    p.tree("t")
    assert p.validated(LANDING) == "fail"
    p.unmapped("root.a", check=T.get_task(p.e, "root.a")["criteria"][0]["probe_ids"][0], reason="the test left with its feature")
    assert p.validated(LANDING) == "pass"
    (said,) = p.entry()[LEFT_OUT]
    assert "root.a/ka#" in said and "the test left with its feature" in said


def test_a_check_bash_could_not_parse_is_not_held_for_the_re_ask(tmp_path):
    """Run line by line, a line before the one bash refused printed what the check pins: its whole text never ran."""
    p, was = _tested(tmp_path, "cat prod.txt"), VAL.run_checks

    def unparsed(*a, **k):
        """The system's rows, root.a's own matched and not parsed whole."""
        return [(at, {**row, UNPARSED: "syntax error"} if at[1].startswith("root.a/") else row) for at, row in was(*a, **k)]
    with mock.patch.object(VAL, "run_checks", unparsed):
        assert p.validated(LANDING) == VAL.BOTTOM and p.e.graph.get_state(LANDING) == State.VALIDATING
    assert "settled_held" not in p.e.refused_report_for_this_delivery(LANDING)


def test_what_a_landing_left_out_is_read_whole_in_one_place_and_counted_elsewhere(tmp_path):
    p = _tested(tmp_path)
    p.unmapped("root.a", check=T.get_task(p.e, "root.a")["criteria"][0]["probe_ids"][0], reason="gone with its feature")
    assert p.validated(LANDING) == "pass"
    whole = p.entry()[LEFT_OUT]
    assert "1 more settled check(s) are left out" in p.packets[-1], "the validator is not told"
    short = T.get_verdict(p.e, str(LANDING))["per_criterion"][0][LEFT_OUT]
    assert short == T.get_task(p.e, str(LANDING))["criteria"][0][LEFT_OUT]
    assert short.startswith("1 — ") and "criterion='lands'" in short and "gone with its feature" not in short
    assert T.get_verdict(p.e, str(LANDING), criterion="lands")["criterion_in_full"][0][LEFT_OUT] == whole
    assert T.get_verdict(p.e, str(LANDING), _trim=False)["per_criterion"][0][LEFT_OUT] == whole


def _in_little_time(p, *broken: int, n: int = 12) -> str:
    """A landing over `n` settled checks validated in rounds with time for some five, those of `broken` red."""
    p.tree(**{f"f{i}": "broken" for i in broken})
    was = O._run

    def slow(ex, bash, cmd, *a):
        """A neighbour's check that takes its time."""
        time.sleep(1.2 if cmd.startswith("cat f") else 0)
        return was(ex, bash, cmd, *a)
    with mock.patch.object(O, "_run", slow), mock.patch.object(VAL, "_pins_budget", lambda *a: 6):
        return p.validated(LANDING)


def _many(tmp_path, n: int = 12) -> Plan:
    """`n` settled pieces, each with a check of its own file, and a landing taken over them."""
    p = Plan(tmp_path, *[_kid(f"root.k{i}", ["g"], shows(f"k{i}", f"f{i}.txt", "v", bound_s=60)) for i in range(n)], landing(),
             l="landed", **{f"f{i}": "v" for i in range(n)})
    p.settle(*[f"root.k{i}" for i in range(n)])
    p.start = p.commit
    return p


def test_a_re_ask_goes_on_from_the_checks_not_run_yet_and_the_rest_are_said(tmp_path):
    p = _many(tmp_path)
    assert _in_little_time(p) == VAL.BOTTOM
    ran = [c for c in p.ran if c.startswith("cat f")]
    assert len(ran) == len(set(ran)) and 5 < len(ran) < 12, ran
    kept = p.e.refused_report_for_this_delivery(LANDING)
    never = kept["per_criterion"][0][NEVER_RUN]
    assert len(never) == 12 - len(ran) and f"{len(never)} settled check(s) were never run" in kept["defects"], kept["defects"]


def test_a_red_check_past_the_first_rounds_time_is_reached_by_the_next(tmp_path):
    p = _many(tmp_path)
    assert _in_little_time(p, 7) == "fail"
    assert "root.k7/k7#" in p.entry()["evidence"] and p.entry()[NEVER_RUN], "what no round ran is not said beside the FAIL"


def test_what_an_earlier_round_held_is_kept_where_its_validator_gave_no_report(tmp_path):
    p = _many(tmp_path)
    with mock.patch("tests.landings.report", lambda **_: "nothing that reads as a report"):
        assert _in_little_time(p) == VAL.BOTTOM
    ran = [c for c in p.ran if c.startswith("cat f")]
    assert len(ran) == len(set(ran)) > 5, ran


def test_the_landing_that_broke_a_settled_check_is_repaired_by_its_own_delivery(tmp_path):
    p = _plan(tmp_path)
    p.split(str(LANDING), _kid("root.land.p", ["lands"], shows("kp", "l.txt", "landed")))
    p.settle("root.land.p")
    p.tree(a="broken")
    assert p.validated(LANDING) == "fail"
    assert p.e.redelivery_refusal(p.e.graph.get_task(LANDING)) is None, "the work's own repair is refused as the plan's"
    p.tree(a="alpha")
    assert p.validated(LANDING) == "pass"


def test_a_landing_failed_on_its_own_over_parts_that_hold_is_refused_as_any_whole_is(tmp_path):
    p = _plan(tmp_path)
    p.split(str(LANDING), _kid("root.land.p", ["lands"], shows("kp", "l.txt", "landed")))
    p.settle("root.land.p")
    refuted = "```json\n" + json.dumps({"per_criterion": [{
        "criterion": "lands", "verdict": "fail", "divergences": ["l.txt ends in no newline"], "unobserved": [], "evidence": "read it",
        "observations": [{"behaviour": "ends in a newline", "command": "tail -c1 l.txt", "printed": "d", "held": False}]}]}) + "\n```"
    with mock.patch("tests.landings.report", lambda **_: refuted):
        assert p.validated(LANDING) == "fail"
    why = p.e.redelivery_refusal(p.e.graph.get_task(LANDING))
    assert why and "contact refuted the DECOMPOSITION" in why, "its neighbours were read as covering its criterion"


def test_a_whole_that_is_no_landing_is_refused_as_before(tmp_path):
    """Its coverage history unknown — an old ledger — and the failing part unmapped since."""
    p = Plan(tmp_path, _kid("root.w", ["g"], shows("w1", "w.txt", "v")), w="v", a="v", b="v")
    p.split("root.w", _kid("root.w.a", ["w1"], shows("ka", "a.txt", "v")), _kid("root.w.b", ["w1"], shows("kb", "b.txt", "v")))
    p.settle("root.w.a", "root.w.b")
    p.tree(a="broken")
    assert p.validated("root.w") == "fail"
    T.TOOLS["decompose"](p.e, "root.w", [], accepted_risks=_RISK, unmap=[{"criterion_name": "w1", "child_id": "root.w.a"}],
                         agent=str(p.e.graph.get_task(TaskId("root.w")).assignee))
    p.e.wait_idle()
    with mock.patch.object(V, "coverage_refuted", lambda *a: None):
        assert p.e.redelivery_refusal(p.e.graph.get_task(TaskId("root.w")))
