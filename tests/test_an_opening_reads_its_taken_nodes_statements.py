"""A session opening under a name reads, at the agents' door, the statement of every node that name holds taken: its
description, where the person's words are quoted, and the text of each criterion with the person's words it carries
(`asked`) — not only the names. Measured 12-05
(research/agent-coherence): 153 of 316 open engineering nodes quote the person in their description, and the frontier
an opening reads gave each taken node's name, its criteria's names and a directive, so an opening went on with the
handoff's process instead of the taken nodes' statements. An offer stays its id and name (the fixed frame of
`test_the_frontier_names_an_offer_and_spells_out_work_in_hand`); a statement is bounded, its cut said with where the
rest is read."""
from gfso import tools as T, tools_llm as TL
from gfso.core.types import AgentId, Criteria, CriterionMapping, Spec, TaskId
from gfso.mcp.digest import frontier_digest
from tests.support import REGISTER_SPLIT, make_engine, pinned

BOUND = 2000     # characters a taken node's statement may add to the opening, whatever its description holds


def _held(descriptions: list[str], taken: int, other: int = 0):
    """A root split into parts held by `w`, each with its own description and one criterion of its own text; the first
    `taken` accepted by `w`, the rest standing offers — save the last `other`, held and taken by `v`."""
    e = make_engine()
    e.start()
    T.create_task(e, "root", {"description": "goal", "criteria": [
        {"name": "c", "description": "the whole holds", "check": [{"behaviour": "b", "command": "x", "expect": "ok"}]}]},
        assignee="me")
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", "me")
    e.wait_idle()
    parts = [(TaskId(f"root.p{i}"), Spec(d, (Criteria(f"k{i}", f"criterion text {i}: the part's result holds",
                                                     check=pinned(f"k{i}"), asked=f"his correction {i}"),),
                                         name=f"part {i}"),
              AgentId("v" if i >= len(descriptions) - other else "w"))
             for i, d in enumerate(descriptions)]
    e.decompose_task(TaskId("root"), parts, [CriterionMapping("c", p[0]) for p in parts], register=REGISTER_SPLIT)
    e.wait_idle()
    for i in range(taken):
        T.signal(e, f"root.p{i}", "ACCEPT", "w")
        e.wait_idle()
    for i in range(len(descriptions) - other, len(descriptions)):
        T.signal(e, f"root.p{i}", "ACCEPT", "v")
        e.wait_idle()
    return e


def _opening(e, who: str = "w") -> str:
    """What an opening under `who` reads: `next_steps` as the agents' door renders it to its caller."""
    return frontier_digest(TL.next_steps(e, actor=who), None, who)


def test_every_taken_node_hands_its_description_and_its_criteria_texts():
    e = _held([f"part {i}: his words «keep the vision {i}» and why" for i in range(3)], taken=2)
    out = _opening(e)
    for i in (0, 1):
        assert f"«keep the vision {i}»" in out, f"taken root.p{i}'s description is not handed to the opening:\n{out}"
        assert f"criterion text {i}: the part's result holds" in out, f"root.p{i}'s criterion text is not handed:\n{out}"
        assert f"his correction {i}" in out, f"the person's words on root.p{i}'s criterion (`asked`) are not handed:\n{out}"
    assert "«keep the vision 2»" not in out, "an offer is its id and name, not its statement"
    e.stop()


def test_a_node_another_name_holds_taken_hands_its_statement_to_that_name_only():
    e = _held([f"part {i}: his words «keep the vision {i}»" for i in range(2)], taken=1, other=1)
    mine, theirs = _opening(e, "w"), _opening(e, "v")
    assert "«keep the vision 0»" in mine and "«keep the vision 1»" not in mine, mine
    assert "«keep the vision 1»" in theirs and "«keep the vision 0»" not in theirs, theirs
    e.stop()


def test_the_statement_is_bounded_and_its_cut_says_where_the_rest_is():
    outs = []
    for n in (10, 20000):
        e = _held([f"«his words» {'w' * n}"], taken=1)
        outs.append(_opening(e))
        e.stop()
    short, long_ = outs
    assert "«his words»" in long_, long_[:3000]
    assert len(long_) - len(short) <= BOUND, f"a long description grew the opening by {len(long_) - len(short)}"
    cut = "get_task('root.p0')"
    assert cut in long_ and cut not in short, "the cut is not said, with where the whole statement is read, where it is made"
