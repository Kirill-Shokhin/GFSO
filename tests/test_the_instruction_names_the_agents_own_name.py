"""The served instruction says what the code does (docs/notes/MODE_ON_THE_NODE.md step 1: «Инструкция агенту: взять своё
имя»): `user` is the person and signs his acts — the scheme, the go on a goal he accepts, his verdict —, and an agent
doing the work in its chat works under its own name, the go naming it the goal's holder; never the person's name for
its own work. Whole under the client's cut (tests/test_mcp_connect.py), its steps in their order."""
from __future__ import annotations

import gfso.mcp.protocol as P


def test_the_solo_work_runs_under_the_agents_own_name_and_the_pass_as_the_person():
    seen = P.BY_KIND["code"]
    assert len(seen) <= 4080 and len(seen.encode("utf-8")) <= 4080
    step = seen[seen.index("4. **The calls.**"):seen.index("5. **The plan.**")]
    # …the agent takes its own name BEFORE it plans: its chat's plan is its own to fill (`holds_its_work`)
    order = ['act_as("user")', 'A="<project>-agent"', "set_mode(workdir=W)", "`act_as(A)` before `plan(request)`",
             "assignee=A", "DELIVER", "PASS as `user`"]
    at = [step.index(s) for s in order]
    assert at == sorted(at), dict(zip(order, at))
    assert seen.index("# GFSO") == 0


def test_the_reference_says_whose_name_signs_what():
    ref = P.TEXT[P.TEXT.index("<!-- reference -->"):]
    for said in ("Your own work runs under your own name", "never you, its executor", "reassign(<root>, issuer=…)"):
        assert said in ref, said
