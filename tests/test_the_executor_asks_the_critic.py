"""The critic at the executor's point of §17.4 (OFFERED, EXECUTING, REWORKING — «help understand the spec; suggest a
CHALLENGE»): the executor asks `critique` over its node, and the system, not the executor, writes the brief — the goals
up to the root, the person's recorded words, the criteria with their pins, the Dep producers — never the executor's
report. The work itself the critic opens and runs as a validator would: a read-only agent in a copy of the node's tree,
its place's HEAD before the delivery and the delivered commit after, and the record names the commit it was given.
Each finding names the channel through which, confirmed, it becomes the executor's own move, and says it in one line;
the node does not move (§11.3).

Mutations each test turned red: the person's words left out of the brief; the goal chain left out; the Dep producers
left out; the DELIVER's result put into it; every channel read as `none`; `says` left unwritten; a `challenge` finding
sent as CHALLENGE by the verb; the critic run as a one-shot where an agent can run; the copy taken of the place's HEAD
after the delivery; the last delivery copied in rework; the agent stood at the copy's top for a place below it; the
tree left off the record; `current` not read against the delivery."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import TaskId
from tests.support import REGISTER, CriticAgent, CriticLLM, a_repository, a_solo_part, committed, criterion, \
    make_engine

SAID = "keep every line of the log it reads, the person said"
FOUND = [{"finding": "the log's lines are no criterion", "channel": "challenge", "probe": "a result dropping them passes",
          "reason": "criterion a does not write the person's 'keep every line'"},
         {"finding": "it reads a file root.b makes", "channel": "BLOCK", "probe": "no root.b", "reason": "needs root.b"},
         {"finding": "a fails as written", "channel": "not-holding", "probe": "run a", "reason": "dropped: no signal"},
         {"finding": "its parts miss g", "channel": "split", "probe": "-"},
         {"finding": "the name reads oddly", "channel": "none", "probe": "-"}]


def _critic(monkeypatch, kind=CriticLLM):
    llm = kind(FOUND)
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: llm)
    return llm


@pytest.fixture
def critic(monkeypatch):
    return _critic(monkeypatch)


@pytest.fixture
def place(tmp_path, monkeypatch):
    """The node's place: a repository with its work committed, named by its holder's roster entry."""
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    p = a_repository(tmp_path / "place")
    (p / "work.py").write_text("print('before')\n")
    committed(p)
    return p


def _asked(e, critic, **kw):
    log, state = len(e._audit), e.graph.get_task(TaskId("root.a")).state
    out = TL.SYSTEM_TOOLS["critique"](e, "root.a", agent="user", **kw)
    e.wait_idle()
    assert len(e._audit) == log and e.graph.get_task(TaskId("root.a")).state == state, "the critic moved the node"
    return out, critic.prompts[-1]


def test_its_findings_carry_their_channels_and_the_node_stays(critic):
    e = a_solo_part(said=SAID)
    out, _ = _asked(e, critic, angle="behavior")
    assert [f["channel"] for f in out["findings"]] == ["challenge", "block", "not-holding", "split", "none"], out
    assert out["findings"][0]["reason"] == FOUND[0]["reason"] and "reason" not in out["findings"][2], out
    assert out["findings"][0]["says"] == "spec defect — CHALLENGE: the log's lines are no criterion", out
    assert out["findings"][4]["says"] == "no move: the name reads oddly", out
    assert out["role"] == "executor" and out["state"] == "EXECUTING" and out["angle"] == "behavior" and out["read"]
    e.stop()


def test_the_brief_is_the_graphs_and_not_the_executors_report(critic):
    """The chain of goals to the root, his words, the criterion; the DELIVER's result nowhere."""
    e = a_solo_part(delivered=True, said=SAID, result="EXECUTOR-REPORT: all criteria met, trust me")
    _, brief = _asked(e, critic)
    assert "a part" in brief and "- root: " in brief and "the goal" in brief, brief
    assert SAID in brief and "- a: A holds" in brief, brief
    assert "EXECUTOR-REPORT" not in brief and "trust me" not in brief, "the executor's report reached the critic"
    assert "state VALIDATING" in brief, brief
    e.stop()


def test_the_brief_names_what_the_node_reads_and_its_producer(critic):
    """The `block` channel names a producer: the brief names each one the node reads along Dep, with its state."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    T.create_task(e, "r", {"description": "the goal", "criteria": [criterion("g", "G holds")]}, assignee="me")
    e.wait_idle()
    T.signal(e, "r", "ACCEPT", "me")
    T.decompose(e, "r", [{"task_id": "w", "covers": ["g"], "spec": {"description": "writes the log",
                                                                   "criteria": [criterion("w1", "W holds")]}},
                         {"task_id": "y", "covers": ["g"], "deps": [{"from": "w", "glue": "the log file"}],
                          "spec": {"description": "reads the log", "criteria": [criterion("y1", "Y holds")]}}],
                accepted_risks=REGISTER, agent="me")
    e.wait_idle()
    TL.SYSTEM_TOOLS["critique"](e, "y", agent="me")
    assert "- w (OFFERED: writes the log) — the log file" in critic.prompts[-1], critic.prompts[-1]
    e.stop()


def test_it_opens_the_tree_before_and_after_the_delivery(place, monkeypatch):
    """Before DELIVER, a copy of the place's HEAD; after, of the delivered commit — each run in a read-only agent's
    directory of its own, never the place, and named on the record; `current` read against the delivery."""
    critic = _critic(monkeypatch, CriticAgent)
    e = a_solo_part(place=place)
    head = committed(place)[1]          # …the place's HEAD as the critic will find it
    before = TL.SYSTEM_TOOLS["critique"](e, "root.a", agent="user")
    ran = critic.agents[-1]
    assert set(ran["tools"]) == {"Read", "Bash", "Glob", "Grep"} and "work.py" in ran["files"], ran
    assert Path(ran["cwd"]).resolve() != place.resolve() and before["tree"]["commit"] == head, before
    assert before["tree"]["place"] == str(place) and "Open the result and run" in critic.prompts[-1]
    (place / "work.py").write_text("print('delivered')\n")
    made = committed(place)
    commit = made[1]
    assert T.signal(e, "root.a", "DELIVER", "user", result="done", self_validation="PASS", _recorded=made).get("accepted")
    e.wait_idle()
    (place / "after.py").write_text("x = 1\n")
    committed(place)                    # …the place moved on past the delivery
    after = TL.SYSTEM_TOOLS["critique"](e, "root.a", agent="user")
    assert after["tree"]["commit"] == commit and "after.py" not in critic.agents[-1]["files"], after
    assert [r["current"] for r in T.get_task(e, "root.a")["critiques"]] == [False, True]
    e.stop()


def test_in_rework_it_opens_the_work_as_it_now_stands(place, monkeypatch):
    """REWORKING is the executor's again: the critic opens the place's HEAD — the fix —, not the delivery that failed,
    and the run is not current: nothing of it is delivered yet."""
    critic = _critic(monkeypatch, CriticAgent)
    e = a_solo_part(delivered=True, place=place)
    assert T.signal(e, "root.a", "FAIL", "user", failed_criteria=["a"]).get("accepted")
    e.wait_idle()
    assert e.graph.get_task(TaskId("root.a")).state.name == "REWORKING"
    (place / "fix.py").write_text("print('fixed')\n")
    head = committed(place)[1]
    out = TL.SYSTEM_TOOLS["critique"](e, "root.a", agent="user")
    assert out["tree"]["commit"] == head and "fix.py" in critic.agents[-1]["files"], out
    assert [r["current"] for r in T.get_task(e, "root.a")["critiques"]] == [False]
    e.stop()


def test_a_place_below_its_repositorys_top(tmp_path, monkeypatch):
    """A place in `repo/pkg`: at work no HEAD of its own to copy, and said so; delivered, the agent stands in `pkg` of the
    copy, as a validator does (`judged_at`)."""
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    repo = a_repository(tmp_path / "repo")
    (pkg := repo / "pkg").mkdir()
    (pkg / "mod.py").write_text("x = 1\n")
    committed(repo)
    critic = _critic(monkeypatch, CriticAgent)
    e = a_solo_part(place=pkg)
    out = TL.SYSTEM_TOOLS["critique"](e, "root.a", agent="user")
    assert out["tree"] is None and out["unseen"] == f"{pkg} is not the top of a git repository with a commit", out
    assert T.signal(e, "root.a", "DELIVER", "user", result="done", self_validation="PASS",
                    _recorded=committed(repo)).get("accepted")
    e.wait_idle()
    out = TL.SYSTEM_TOOLS["critique"](e, "root.a", agent="user")
    ran = critic.agents[-1]
    assert out["tree"] and Path(ran["cwd"]).name == "pkg" and "mod.py" in ran["files"], (out, ran)
    e.stop()


def test_a_run_that_opened_no_tree_says_so(place, monkeypatch):
    """A provider of one-shots opens nothing: the run judges the statement, and its record says the tree went unseen."""
    critic = _critic(monkeypatch, CriticLLM)
    e = a_solo_part(place=place)
    out = TL.SYSTEM_TOOLS["critique"](e, "root.a", agent="user")
    assert out["tree"] is None and out["unseen"] == "its provider runs no agents" and not critic.agents, out
    assert "no tree to open" in critic.prompts[-1]
    e.stop()


def test_at_a_door_a_run_past_its_answer_lands_on_the_record(place, monkeypatch):
    """A door answers within ANSWER_WITHIN_SECONDS: a longer run — a copy taken, an agent run — answers that it runs and
    where it lands, and lands there. The tests above read the run itself, so they call the verb in process
    (`SYSTEM_TOOLS`); through a door their answer turned on the machine's speed."""
    _critic(monkeypatch, CriticAgent)
    monkeypatch.setattr(TL, "ANSWER_WITHIN_SECONDS", 0.0)
    e = a_solo_part(place=place)
    head = committed(place)[1]          # …the place's HEAD as the critic will find it
    out = TL.TOOLS["critique"](e, "root.a", agent="user")
    assert out.get("running") == "critique" and "`get_task('root.a')` → `critiques`" in out["lands"], out
    for _ in range(500):
        if (runs := T.get_task(e, "root.a").get("critiques")):
            break
        time.sleep(0.02)
    assert runs and runs[0]["tree"]["commit"] == head, runs
    e.stop()


def test_an_unreadable_answer_is_said_apart_from_finding_nothing(monkeypatch):
    llm = CriticLLM()
    llm.complete = lambda prompt, context="": "I could not decide."
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: llm)
    e = a_solo_part()
    out = TL.SYSTEM_TOOLS["critique"](e, "root.a", agent="user")
    assert out["read"] is False and out["findings"] == [], out
    e.stop()
