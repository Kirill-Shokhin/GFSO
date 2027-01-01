"""The criterion that depended on a part a repair or a note's round took out stands in the plan's file in its own part, its words and its
checks as they were: a file that no longer read back lost it with the whole plan, and dropping it would drop the demand.

CONTROL (each run, each red — `producers.with_producers`, `planning`): the plan written as the rounds left it → every history here and
there; its line not said → «is reported»; the first of several parts that hold the text taken → «in two parts»; a part that waits on the
reader taken → «is no producer of it»; the seams made before it not seen → «each others part»; the plan before the round not read →
«without naming its producer»; a part merged into its reader not seen → «merged into its reader»; the seam not written, or twice → «by one
seam»; an id of the graph kept → «by its id in the graph»; the line not handed on → «shown to the planner»; the line opening the review →
«holds nothing»; the graph not built again → «reads the plan the file holds»."""
import pytest

from tests.test_a_plan_file_reads_back_after_a_part_leaves import ROUNDS, SAYS, drafted, of, plans, unbuilt  # noqa: F401

HOW = pytest.mark.parametrize("how", [{}, {"as_": "kern"}, {"io": {"description": f"opens files and stdin. {SAYS}"}}],
                              ids=["removed", "renamed", "merged into its part"])


@ROUNDS
@HOW
def test_the_criterion_stands_in_its_own_part_as_it_was(plans, round_, how):
    p, _, _ = round_(plans, **how)
    (was,) = (c for k in drafted()["subtasks"] for c in k["criteria"] if c["name"] == "i1")
    less = lambda c: {k: v for k, v in c.items() if k != "depends_on"}                                      # noqa: E731
    probes = lambda c: [{k: q.get(k) for k in ("behaviour", "command", "expect", "inputs")} for q in c["check"]]    # noqa: E731
    now = of(p)
    assert {**less(now), "check": probes(now)} == {**less(was), "check": probes(was)}
    assert [k["id"] for k in p["spec"]["subtasks"] for c in k["criteria"] if c["name"] == "i1"] == ["io"]
