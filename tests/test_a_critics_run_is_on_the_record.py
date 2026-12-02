"""Every run of the critic is recorded on its node, all of them, and `get_task` shows them: without the record the
critic stays work beside the system, and a finding its executor ignored is invisible — silence on a spec defect no
verdict reads costs him nothing on the node (§16.9, exception 9). The record sits under its own prefixed key: the
node's bare id holds its Level-2 review, read by the plan's gate and its `verified` (`critic.runner`,
`core.graph.mutations`), which a run of the critic may not overwrite.

Mutations each test turned red: the runs written under the bare id; each run replacing the last; `get_task` not
serving them; the append unserialised (two runs ending together: one lost, both numbered 1)."""
from __future__ import annotations

import json
import threading
import time

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import TaskId
from tests.support import CriticLLM, a_solo_part

L2 = json.dumps({"node_id": "root.a", "criteria_verdicts": [{"criterion": "a", "verdict": "sufficient"}]})


@pytest.fixture
def critic(monkeypatch):
    llm = CriticLLM([{"finding": "the goal asks a log no criterion writes", "channel": "challenge",
                      "probe": "a result with no log passes", "reason": "nothing writes the log"}])
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: llm)
    return llm


def test_every_run_is_kept_and_get_task_shows_them(critic):
    e = a_solo_part()
    TL.SYSTEM_TOOLS["critique"](e, "root.a", agent="user", angle="meaning")
    critic.findings = []
    TL.SYSTEM_TOOLS["critique"](e, "root.a", agent="user")
    runs = T.get_task(e, "root.a")["critiques"]
    assert [r["run"] for r in runs] == [1, 2] and [r["angle"] for r in runs] == ["meaning", ""], runs
    assert runs[0]["findings"][0]["channel"] == "challenge" and runs[1]["findings"] == [], runs
    assert {(r["by"], r["role"], r["state"], r["model"]) for r in runs} == {("user", "executor", "EXECUTING",
                                                                            "fake-critic")}, runs
    assert all(r["at"] and isinstance(r["log_at"], int) for r in runs), runs
    assert "critiques" not in T.get_task(e, "root"), "a run on one node was read on another"
    e.stop()


def test_two_runs_ending_together_both_stay(critic, monkeypatch):
    """Each run reads the list and writes it back longer: two ending in the same instant, unserialised, both read it
    empty — one run lost, the other numbered 1. The read is held before its answer returns, so both land inside it."""
    e = a_solo_part()
    read = e.get_critique
    monkeypatch.setattr(e, "get_critique", lambda k: (got := read(k), time.sleep(0.2))[0])
    ts = [threading.Thread(target=TL.SYSTEM_TOOLS["critique"], args=(e, "root.a"), kwargs={"agent": "user"})
          for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    monkeypatch.setattr(e, "get_critique", read)
    assert sorted(r["run"] for r in T.get_task(e, "root.a")["critiques"]) == [1, 2]
    e.stop()


def test_the_level_2_review_under_the_bare_id_is_untouched(critic):
    e = a_solo_part()
    e._graph._storage.store_critique(TaskId("root.a"), L2)
    TL.SYSTEM_TOOLS["critique"](e, "root.a", agent="user")
    TL.SYSTEM_TOOLS["critique"](e, "root.a", agent="user")
    assert e._graph._storage.get_critique(TaskId("root.a")) == L2, "a critic's run overwrote the Level-2 review"
    assert len(T.get_task(e, "root.a")["critiques"]) == 2
    e.stop()
