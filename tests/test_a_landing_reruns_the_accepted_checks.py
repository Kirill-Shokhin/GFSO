"""A landing's validation runs again the command checks of every settled node of the plan, whatever direction it stands
under. A landing consumes main, and a defect that arose in an accepted behaviour because the world moved is read in its
consumer's own phases (§8.6): seven tests went red on main in one day, each landed piece having passed its own checks.

A node is a landing by its issuer's word on what its validation runs (`set_checker`'s `runs`), and each command it does not
run is said in its record by node and check, with why.

CONTROLS: walk every node rather than the active children in `validation._settled_under` → the abandoned branch; drop
`PAST_MEASUREMENT` from `landing_procedure` → the past measurement; walk on only under settled nodes → the undelivered
direction; drop its one bound → the check run twice; drop `off`, or `past` → the retired check, the unmapped part comes back."""
import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import State, TaskId
from tests.engines import _engine, _kid
from tests.landings import LANDING, MARK, Plan, landing, pins, shows
from tests.support import BREAKS, criterion

#: what a landing's entry says of each settled command it did not run
LEFT_OUT = "settled_checks_left_out"


def test_the_landing_holds_the_command_checks_of_every_settled_node_and_of_nothing_else(tmp_path):
    p = Plan(tmp_path, _kid("root.a", ["g"], shows("ka", "a.txt", "alpha"), pins("reads well", procedure="read a.txt")),
             _kid("root.dir", ["g"], shows("kd", "d.txt", "delta")), _kid("root.gone", ["g"], shows("kx", "x.txt", "ex")),
             _kid("root.open", ["g"], shows("ko", "o.txt", "omega")), landing(),
             a="alpha", d="delta", x="ex", o="omega", n="nu", l="landed")
    p.split("root.dir", _kid("root.dir.n", ["kd"], shows("kn", "n.txt", "nu")))
    p.split("root.gone", _kid("root.gone.c", ["kx"], shows("kc", "x.txt", "ex")))
    p.settle("root.dir.n", "root.gone.c")
    _pass_by_hand(p, "root.a", "ka", "reads well")
    T.signal(p.e, "root.gone", "CANCEL", str(p.e.graph.issuer_of(TaskId("root.gone"))), reason="another way was taken")
    p.e.wait_idle()
    if p.e.graph.get_state(TaskId("root.gone")) == State.CANCELLING:
        T.signal(p.e, "root.gone", "CONFIRM_CANCEL", str(p.e.graph.get_task(TaskId("root.gone")).assignee))
        p.e.wait_idle()
    assert p.e.graph.get_state(TaskId("root.gone")) == State.ABANDONED
    assert p.e.graph.get_state(TaskId("root.gone.c")) == State.DONE and p.e.graph.get_state(TaskId("root.dir")) != State.DONE
    assert p.rerun() == {("root.a", "cat a.txt"), ("root.dir.n", "cat n.txt")}
    assert p.validated(LANDING) == "pass"
    assert {c for c in p.ran if c.startswith("cat")} == {"cat l.txt", "cat a.txt", "cat n.txt"}


def _pass_by_hand(p: Plan, node: str, *names: str) -> None:
    """`node` delivered and settled on its issuer's own reading of it, each check of `names` said held."""
    t = p.e.graph.get_task(TaskId(node))
    T.signal(p.e, node, "ACCEPT", str(t.assignee))
    T.signal(p.e, node, "DELIVER", str(t.assignee), result="done", _recorded=p.commit)
    crits = {c["name"]: c["probe_ids"] for c in T.get_task(p.e, node)["criteria"]}
    p.e.record_reviewer_verdict(TaskId(node), "PASS", [], str(p.e.graph.issuer_of(TaskId(node))), observed={
        n: {"note": "read it, it holds", "held": crits[n]} for n in names})
    T.signal(p.e, node, "PASS", str(p.e.graph.issuer_of(TaskId(node))))
    p.e.wait_idle()
    assert p.e.graph.get_state(TaskId(node)) == State.DONE


def test_a_command_that_begins_by_reading_is_a_command(tmp_path):
    p = Plan(tmp_path, _kid("root.a", ["g"], pins("ka", "read -t 1 _; cat a.txt", expect="alpha", mutation=BREAKS)), landing(),
             a="alpha", l="landed")
    p.settle("root.a")
    p.start = p.commit
    p.tree(a="broken")
    assert p.rerun() == {("root.a", "read -t 1 _; cat a.txt")} and p.validated(LANDING) == "fail"
    assert "root.a/ka#" in p.entry()["evidence"]


def test_a_record_of_a_past_measurement_is_no_check_of_a_later_tree(tmp_path):
    p = Plan(tmp_path, _kid("root.a", ["g"], pins("measured", "read the evidence: 4 clients of 4, 2f13db3"),
                            pins("by a command", "read x < a.txt; echo $x", expect="alpha")), landing(), a="alpha", l="landed")
    _pass_by_hand(p, "root.a", "measured", "by a command")
    assert p.rerun() == {("root.a", "read x < a.txt; echo $x")}
    assert p.validated(LANDING) == "pass"
    (said,) = p.entry()[LEFT_OUT]
    assert "root.a/measured#" in said and "the record of a past measurement: «read the evidence: 4 clients" in said


def test_only_a_landing_runs_them_and_no_whole_over_it_does(tmp_path):
    p = Plan(tmp_path, _kid("root.a", ["g"], shows("ka", "a.txt", "alpha")), _kid("root.dir", ["g"], shows("kd", "d.txt", "d")),
             landing(), mark="", a="alpha", d="d", l="landed")
    p.settle("root.a")
    assert p.rerun() == set()
    assert not p.mark().get("refused") and T.get_task(p.e, str(LANDING))["runs"] == MARK
    assert p.rerun() == {("root.a", "cat a.txt")}
    assert not p.mark("its own").get("refused") and p.rerun() == set()
    p.mark()
    p.settle(str(LANDING))
    mine = [c.name for cs in p.e.parts_procedure(TaskId("root")).values() for c in cs]
    assert sorted(mine) == ["root.a/ka", "root.land/lands"], "the whole ran what its landing ran of the neighbours"
    assert p.rerun() == {("root.a", "cat a.txt")}, "a landing settled is its own neighbour"


def test_what_a_validation_runs_is_its_issuers_known_word_given_before_the_delivery(tmp_path):
    p = Plan(tmp_path, _kid("root.a", ["g"], shows("ka", "a.txt", "alpha")), landing(), mark="", a="alpha", l="broken")
    p.settle("root.a")
    typo, stranger = p.mark("every settled checks"), p.mark(by="exec-2")
    assert typo["refused"] and "every settled check" in typo["error"], "a word nothing reads was taken"
    assert stranger["refused"] and "not the issuer" in stranger["error"], stranger
    assert p.rerun() == set() and not p.mark().get("refused")
    assert p.validated(LANDING, lands="pass") == "fail" and p.e.graph.get_state(LANDING) == State.REWORKING
    late = p.mark("its own")
    assert late["refused"] and "Inv-1" in late["error"] and p.rerun(), "a red landing was unmarked over its FAIL"


def test_the_issuer_says_it_at_his_door_who_checks_left_as_it_is(tmp_path):
    e = _engine()
    T.TOOLS["create_task"](e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]})
    e.wait_idle()
    by, was = str(e.graph.issuer_of(TaskId("root"))), T.get_task(e, "root")["checker"]
    out = TL.TOOLS["set_checker"](e, "root", runs="every settled checks", agent=by)
    assert out.get("refused") and "names nothing a validation runs" in out["error"], out
    out = TL.TOOLS["set_checker"](e, "root", runs=MARK, agent=by)
    read = T.get_task(e, "root")
    assert out.get("runs") == MARK and read["runs"] == MARK and read["checker"] == was and not read.get("checker_chosen"), (out, read)


def test_one_command_pinned_by_many_nodes_runs_once(tmp_path):
    p = Plan(tmp_path, _kid("root.a", ["g"], shows("ka", "a.txt", "alpha")),
             _kid("root.b", ["g"], shows("kb", "a.txt", "alpha", bound_s=120)),
             _kid("root.c", ["g"], shows("kc", "a.txt", "alp", bound_s=90)), landing(), a="alpha", l="landed")
    p.settle("root.a", "root.b", "root.c")
    claim = p.e.claims.begin_validation(LANDING)
    p.e.claims.end_validation(claim)
    assert {q.bound_s for cs in claim.parts.values() for c in cs for q in c.check} == {120}
    assert p.validated(LANDING) == "pass"
    assert p.ran.count("cat a.txt") == 1, p.ran
    ids = {str(q.get("id")).split("/")[0] for q in p.entry()["probe"] if q.get("system_ran")}
    assert {"root.a", "root.b", "root.c"} <= ids, "the one run is not read for every node pinning it"


def test_a_check_its_decomposer_retired_does_not_come_back(tmp_path):
    two = shows("ka", "a.txt", "alpha")
    two["check"] += shows("ka", "b.txt", "beta")["check"]
    p = Plan(tmp_path, _kid("root.a", ["g", "h"], two), landing(), goal=("g", "h"), a="alpha", b="beta", l="landed")
    p.settle("root.a")
    retired = T.get_task(p.e, "root.a")["criteria"][0]["probe_ids"][1]
    p.unmapped("root.a", check=retired, reason="b.txt is the goal's own check now")
    assert p.rerun() == {("root.a", "cat a.txt"), ("root.a", "cat b.txt")}, "retired under one criterion, it still runs under another"
    p.unmapped("root.a", "h", check=retired, reason="b.txt is the goal's own check now")
    assert p.rerun() == {("root.a", "cat a.txt")} and p.validated(LANDING) == "pass"
    (said,) = p.entry()[LEFT_OUT]
    assert retired in said and "b.txt is the goal's own check now" in said


def test_a_settled_part_the_plan_moved_past_is_run_by_no_landing(tmp_path):
    p = Plan(tmp_path, _kid("root.a", ["g"], shows("ka", "a.txt", "alpha")), landing(), a="alpha", n="nu", l="landed")
    p.split("root.a", _kid("root.a.n", ["ka"], shows("kn", "n.txt", "nu")))
    p.settle("root.a.n", "root.a")
    p.unmapped("root.a")
    p.start = p.commit
    p.tree(a="other")
    assert p.rerun() == {("root.a.n", "cat n.txt")}, "a node still mapped to its own whole went with it"
    assert p.validated(LANDING) == "pass"
    (said,) = p.entry()[LEFT_OUT]
    assert "root.a/ka#" in said and "root.a being mapped to no criterion of root" in said
