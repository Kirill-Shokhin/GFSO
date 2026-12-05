"""An agent works under its own name in any project, and `user` is the person in every mode (docs/notes/MODE_ON_THE_NODE.md,
step 1): "Autonomy is a per-task, per-role property, not a global mode" (§10.4), switching being Del(t), who occupies the
role. A project's mode no longer reads the person's name as his agent's: a named connection is served where a mode is
recorded, the person is a `person` party under every mode, and a node an agent in a chat holds gets no move the system
makes for it. The goal it is handed is accepted by its issuer the person's start recorded — himself — never by the agent
that executes it (§10.3: a public node's issuer is never its executor).

CONTROLS (each run, each red): restore `_named_under_a_mode` at the MCP door → the first test; read `user` as `holder`
under a mode in `party_kind` → the second; let `Engine.system_moves_for` read only the person's names as a holder's →
the third; default a moded root's issuer to its caller in `Engine.goal_issuer` → the fourth."""
from __future__ import annotations

import anyio
import pytest

from gfso import issuer as I
from gfso.config import PERSON, STANDING, Principal
from gfso.core.graph.model import party_kind
from gfso.core.types import AgentId, Mode, Signal, TaskId
from tests.support import criterion, REGISTER
from tests.test_a_connection_signs_as_its_principal import HUMAN, _call, door  # noqa: F401  (the door fixture)
from tests.test_a_mode_holds_on_a_subtree import PAGE, _call as _signed
from tests.test_the_mode_decides_who_holds_what import _engine

#: an agent's own console, signing by its own name
AGENT = Principal("engineering", ("engineering",), "tok-eng", "token")


def test_a_named_connection_is_served_in_a_project_with_a_mode(door):
    e, url = door
    e.set_mode(Mode.SOLO, None, AgentId(PERSON))
    err, text = anyio.run(_call, url, None, "create_task",
                          {"task_id": "n1", "spec": {"description": "a stream", "criteria": [HUMAN]},
                           "assignee": "engineering"})
    assert not err and "refused" not in text, text
    err, text = anyio.run(_call, url, "engineering", "signal", {"task_id": "n1", "signal": "ACCEPT"})
    assert not err and text.startswith("accepted: true"), text     # …the door's answer is text (`mcp.text`)
    assert str(e.graph.get_task(TaskId("n1")).assignee) == "engineering", "the agent holds its node under its own name"
    assert str(e.graph.issuer_of(TaskId("n1"))) == PERSON


@pytest.mark.parametrize("mode", [None, Mode.SOLO, Mode.SEMI, Mode.AUTO])
def test_the_person_is_a_person_under_every_mode(mode):
    e = _engine(mode)
    assert party_kind(e.graph, PERSON, e.workforce.roster()) == "person"
    e.stop()


def test_the_system_makes_no_move_for_an_agent_in_a_chat():
    """Its split owed, an agent's node is split by the agent (§11.5), and the verdicts on what it issues are its own
    to sign over any observation (`holder_signs`); a registered executor's node is the system's to split."""
    e = _engine(Mode.SOLO)
    _signed(STANDING, "create_task", e, "root", {"description": "the goal", "criteria": [criterion("g")]},
            assignee="engineering")
    _signed(AGENT, "signal", e, "root", "ACCEPT")
    _signed(AGENT, "decompose", e, "root", [
        {"task_id": n, "spec": {"description": n, "criteria": [criterion(n)]}, "covers": ["g"], "assignee": a}
        for n, a in (("mine", "engineering"), ("theirs", "exec-1"))], accepted_risks=REGISTER)
    e.wait_idle()
    for n in ("mine", "theirs"):
        e.record_session_fit(TaskId(n), "~5000 lines", False)
    assert not I.system_splits(e, e.graph.get_task(TaskId("mine"))), "the system split an agent's node"
    assert I.system_splits(e, e.graph.get_task(TaskId("theirs")))
    assert e.holder_signs(TaskId("mine")), "a verdict on what the agent issues is its own"
    e.stop()


def test_an_agent_carries_the_goal_the_person_accepts():
    """The person starts the goal for the agent under its own name, himself recorded as its acceptor; the agent works it
    whole and delivers it, and its verdict on it is refused while the person's is taken over his observation (§10.3,
    §12.13)."""
    e = _engine(Mode.SOLO)
    _signed(STANDING, "create_task", e, "root", {"description": "the goal", "criteria": [criterion("g")]},
            assignee="engineering")
    assert str(e.graph.get_task(TaskId("root")).assignee) == "engineering"
    assert str(e.graph.issuer_of(TaskId("root"))) == PERSON, "the start records the person as the goal's acceptor"
    for sig in ("ACCEPT", "DELIVER"):
        out = _signed(AGENT, "signal", e, "root", sig, **({"result": "done"} if sig == "DELIVER" else {}))
        e.wait_idle()
        assert not out.get("error") and not out.get("refused"), out
    _signed(AGENT, "signal", e, "root", "PASS")
    e.wait_idle()
    assert e.graph.get_state(TaskId("root")).name == "VALIDATING", "the agent signed its own goal's verdict"
    assert not _signed(PAGE, "set_checker", e, "root", "self").get("refused"), "the person checks it himself"
    seen = _signed(STANDING, "record_verdict", e, "root", "PASS",
                   observed={"g": {"note": "ran the pinned check", "ran": [p["command"] for p in criterion("g")["check"]]}})
    assert not seen.get("error") and not seen.get("refused"), seen
    _signed(STANDING, "signal", e, "root", "PASS")
    e.wait_idle()
    assert e.graph.get_state(TaskId("root")).name == "DONE"
    signed = [(str(a.source), a.rejected) for a in e.audit_log(TaskId("root")) if a.signal == Signal.PASS]
    assert signed == [("engineering", True), (PERSON, False)], signed
    e.stop()
