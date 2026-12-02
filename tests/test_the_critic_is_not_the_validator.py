"""The critic is no validator. V is the AND of the written criteria (§2.3), and a requirement found beyond them is
the issuer's revision with re-consent (§12.10), never a FAIL; the check that may stand for an internal node's own word
is another party's per-criterion record (§10.3), which the critic does not give. So a run writes no verdict of the
execution, does not lift the reminder before a self-signed PASS (`unchecked_self_pass`, lifted only by an external
check on the current delivery), turns no finding into a FAIL or a criterion, and the executor's protocol says where a
finding goes instead.

The run here is the real one: an agent in a copy of the delivered commit. Each mutation turned the test red on the
assert named for it — a `challenge` finding added to the criteria (`edit_criteria`): «a finding became a criterion»; a
`not-holding` finding signed as FAIL: «a finding became a move»; the run storing its findings as the delivery's
verdict: «the critic wrote a verdict»; the protocol line removed: its own test."""
from __future__ import annotations

import pytest

import gfso.tools_llm as TL
from gfso.core.types import TaskId
from gfso.mcp.protocol import TEXT
from tests.support import CriticAgent, a_repository, a_solo_part


@pytest.fixture
def critic(monkeypatch):
    llm = CriticAgent([{"finding": "a fails as written", "channel": "not-holding", "probe": "run check a"},
                     {"finding": "the goal needs a log", "channel": "challenge", "probe": "no log passes",
                      "reason": "nothing writes the log"}])
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: llm)
    return llm


def test_a_run_is_no_verdict_and_lifts_no_reminder(critic, tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    e = a_solo_part(delivered=True, place=a_repository(tmp_path / "place"))
    tid = TaskId("root.a")
    reminder = TL.unchecked_self_pass(e, tid, "user")
    verdict, current = e.get_exec_verdict(tid), e.current_exec_verdict(tid)
    criteria, log = [c.name for c in e.graph.get_task(tid).spec.criteria], len(e._audit)
    assert reminder, "the probe never stood where the reminder is due"
    assert TL.SYSTEM_TOOLS["critique"](e, "root.a", agent="user")["tree"] and critic.agents, "no agent opened the delivery"
    e.wait_idle()
    assert [c.name for c in e.graph.get_task(tid).spec.criteria] == criteria, "a finding became a criterion"
    assert len(e._audit) == log and e.graph.get_task(tid).state.name == "VALIDATING", "a finding became a move"
    assert e.get_exec_verdict(tid) == verdict and e.current_exec_verdict(tid) == current, "the critic wrote a verdict"
    assert TL.unchecked_self_pass(e, tid, "user") == reminder, "the critic stood for an external check"
    e.stop()


def test_the_executors_protocol_says_where_a_finding_goes():
    line = TEXT[TEXT.index("`critique(task, angle?)`"):].split("\n4. ", 1)[0]     # …the critic's paragraph, to step 4
    for said in ("`challenge` → CHALLENGE", "`block` → BLOCK", "`not-holding` → rework before DELIVER",
                 "`split` → re-admit your split", "`none` → nothing", "`get_task` → `critiques`",
                 "it does not stand for `validate_result`"):
        assert said in line, said
