"""A go on a plan held for its review is an obligation with an owner (§12.13): the goal it poses stays its poser's. Another
party's go there — on the same plan, on a clean one, with any party named, by hand — is refused before anything is written,
the holder named with the moves that end it and the refused party's own (§12.16 (ii)).

A project has one root, so the go is refused whatever id it names (§15.2); and whoever accepts the goal may take back a go he did
not give, nothing else of it his (§10.1, §12.5) — else an agent's held go left the person no move over his own goal.

CONTROLS (each run, each red): ask over the named id alone (`drafts.ids(node)`) → the other id's; leave the acceptor out of
`takes_back` → his withdrawals; let any caller through it → the stranger's; drop `or_taken_back` from a refusal → its own; drop `held_by_another` from `_a_new_roots_go` → the acceptor and the words kept for the held go
are written over; from `_root_over_its_review` → the goal posed by hand lands."""
from __future__ import annotations

import copy
import json

import pytest

from gfso import tools_llm as TL
from gfso.config import STANDING
from gfso.core.graph.model import root_issuer_key
from gfso.decompose import planning as P
from gfso.engine.validation import IN_CHAT
from tests.engines import _engine
from tests.support import criterion
from tests.test_an_agents_go_starts_a_plan_with_parts import (AGENT, CLEAN, GOAL, OPEN, ROOT, SPLIT, door, gate_on, mcp,  # noqa: F401
                                                              parts, served, the_file)
from tests.test_every_authoring_lands_through_the_gate import Checker


@pytest.fixture
def held(monkeypatch):
    """(the engine, the plan file the person's go on it is held on a finding of)."""
    e, text = _engine(), the_file(OPEN)
    out = door(STANDING, "auto_decompose", e, plan=text)
    assert out.get("held") and out["open_findings"] == ["g"], out
    yield e, text
    e.stop()


def what_is_kept(e) -> tuple:
    """Everything the held go keeps."""
    return (e.drafts._all(), e.drafts_review(ROOT), e.authorings.kept_record(ROOT), e.graph.setting(root_issuer_key(ROOT)),
            e.graph.setting(f"heard_on:{ROOT}"), e.drafts.ended())


GOES = {"the system accepts": dict(issuer="system"), "the agent holds it": dict(issuer="system", assignee="engineering"),
        "no acceptor named": {}}


@pytest.mark.parametrize("named", GOES.values(), ids=GOES)
@pytest.mark.parametrize("review", [OPEN, CLEAN], ids=["the same plan", "a clean one"])
def test_an_agents_go_is_refused_naming_the_holder_and_the_held_one_stands(held, named, review):
    e, text = held
    was = what_is_kept(e)
    out = door(AGENT, "auto_decompose", e, plan=the_file(review), **named)
    assert out["refused"] and not out.get("held"), out
    assert "the goal on root is user's" in out["error"] and str(P.kept(text)) in out["error"], out["error"]
    assert what_is_kept(e) == was and e.graph.get_task(ROOT) is None


def test_the_refusal_names_a_move_of_the_refused_partys_own(held, monkeypatch):
    """The agent's own move is the note: it writes the file the person's next go is given on."""
    e, text = held
    said = door(AGENT, "auto_decompose", e, plan=text, issuer="system")["error"]
    assert f"refine_plan(plan={P.kept(text)}, note=" in said and "You answer for him" not in said, said
    monkeypatch.setattr(P._decompose, "refine_with", lambda *a, **k: (True, None, []))
    monkeypatch.setattr(P, "_review", lambda *a, **k: dict(CLEAN))
    new = door(AGENT, "refine_plan", e, str(P.kept(text)), "pin how a and b meet")
    assert "path" in new, new
    assert not door(STANDING, "auto_decompose", e, plan=new["path"]).get("error") and e.graph.get_task(ROOT) is not None


@pytest.mark.parametrize("verb", ["auto_decompose", "create_task"])
def test_a_goal_posed_with_no_plan_file_is_refused_alike(held, verb):
    e, _ = held
    was = what_is_kept(e)
    out = (door(AGENT, verb, e, request=GOAL, spec=copy.deepcopy(SPLIT), open_plan=True, assignee="exec-1")
           if verb == "auto_decompose" else
           door(AGENT, verb, e, task_id="root", assignee="exec-1", spec={"description": GOAL, "criteria": [criterion("g")]}))
    assert "the goal on root is user's" in str(out.get("error")), out
    assert what_is_kept(e) == was and e.graph.get_task(ROOT) is None


def test_who_answers_for_the_holder_is_told_he_may_take_it_back():
    """An agent working in the person's chat is his (`answers_for`): its held go is no more dropped unsaid, and the move that
    frees the goal is the person's own."""
    e = _engine()
    e._storage.store_setting(IN_CHAT, json.dumps({"engineering": {"since": 0}}))
    first = door(AGENT, "auto_decompose", e, plan=the_file(OPEN), issuer="system", assignee="engineering")
    assert first.get("held"), first
    out = door(STANDING, "auto_decompose", e, plan=the_file(CLEAN))
    assert out["refused"] and "You answer for him" in out["error"] and e.graph.get_task(ROOT) is None, out
    assert door(STANDING, "auto_decompose", e, root_id="root", withdraw=True).get("withdrawn")
    assert not door(STANDING, "auto_decompose", e, plan=the_file(CLEAN)).get("error") and e.graph.get_task(ROOT) is not None
    e.stop()


def test_the_persons_go_drops_no_agents_held_one_either():
    e = _engine()
    first = door(AGENT, "auto_decompose", e, plan=the_file(OPEN), issuer="system", assignee="engineering")
    assert first.get("held"), first
    was = what_is_kept(e)
    out = door(STANDING, "auto_decompose", e, plan=the_file(CLEAN))
    assert out["refused"] and "the goal on root is engineering's" in out["error"] and what_is_kept(e) == was, out
    # …taken back by who gave it, the goal is free
    assert door(AGENT, "auto_decompose", e, root_id="root", withdraw=True).get("withdrawn")
    assert not door(STANDING, "auto_decompose", e, plan=the_file(CLEAN)).get("error") and e.graph.get_task(ROOT) is not None
    e.stop()


WHY = "the parts a and b carry exactly this behaviour between them"


@pytest.mark.parametrize("review", [OPEN, CLEAN], ids=["the same plan", "a clean one"])
def test_another_root_id_is_the_same_goal(served, review):
    """Over the door: under another id the go was held beside the person's, or landed, and his could never land — a project
    has one root."""
    e, call = served
    text = the_file(OPEN)
    call(None, "auto_decompose", plan=text)
    said = call("engineering", "auto_decompose", plan=the_file(review), root_id="root2", issuer="system", assignee="engineering")
    assert said.startswith("refused") and "the goal on root is user's" in said and str(P.kept(text)) in said, said
    assert e.drafts.ids() == ["root#packet#user"] and not e.all_tasks()
    call(None, "dispute_finding", task_id="root", criterion="g", why=WHY, draft=True)
    call(None, "auto_decompose", root_id="root", land=True)
    assert [str(k.id) for k in parts(e)] == ["root.a", "root.b"]


def _by_an_agent_alone(e, monkeypatch):
    """An agent that never moved over MCP holds the goal itself."""
    return door(AGENT, "auto_decompose", e, plan=the_file(OPEN), issuer="system", assignee="engineering")


def _for_the_systems_executor(e, monkeypatch):
    monkeypatch.setattr(TL, "llm_factory", lambda *a, **k: Checker("insufficient", names=("g",)))
    return door(AGENT, "auto_decompose", e, request=GOAL, spec=copy.deepcopy(SPLIT), open_plan=True, assignee="exec-1")


def _by_hand(e, monkeypatch):
    return door(AGENT, "create_task", e, task_id="root", assignee="exec-1", spec={"description": GOAL, "criteria": [criterion("g")]})


@pytest.mark.parametrize("gave", [_by_an_agent_alone, _for_the_systems_executor, _by_hand])
def test_who_accepts_the_goal_takes_a_held_go_back_and_his_own_lands(monkeypatch, gave):
    e = _engine()
    first = gave(e, monkeypatch)
    assert first.get("held"), first
    back = "auto_decompose(root_id='root', withdraw=true)"
    was = what_is_kept(e)
    for out in (door(STANDING, "auto_decompose", e, plan=the_file(CLEAN)), door(STANDING, "auto_decompose", e, root_id="root", land=True)):
        assert out["refused"] and "ou accept this goal" in out["error"] and back in out["error"], out
    assert what_is_kept(e) == was, "the go is the agent's still: refused, he changed nothing of it"

    assert door(STANDING, "auto_decompose", e, root_id="root", withdraw=True).get("withdrawn")
    left = e.drafts.ended(ROOT)[-1]
    assert (left["ended_by"], left["party"]) == ("user", "engineering") and not e.authorings.kept, left
    assert left["ended"] == "withdrawn by user, who accepts the goal: the go was engineering's; nothing of it was issued", left
    assert not e.graph.setting(root_issuer_key(ROOT)), "the acceptor its go recorded goes with it"
    out = door(STANDING, "auto_decompose", e, plan=the_file(CLEAN))
    assert not out.get("error") and len(parts(e)) == 2, out
    e.stop()


def test_the_answers_stay_the_givers_and_their_refusal_names_the_withdrawal(monkeypatch):
    e = _engine()
    _by_an_agent_alone(e, monkeypatch)
    out = door(STANDING, "dispute_finding", e, "root", "g", WHY, draft=True)
    assert out["refused"] and "'user' is neither. You accept this goal:" in out["error"] and "withdraw=true" in out["error"], out
    assert e.open_l2_findings(ROOT, draft=True) == ["g"]
    e.stop()


def test_an_agent_that_accepts_no_goal_takes_back_no_go_but_its_own(held, monkeypatch):
    e, _ = held
    was = what_is_kept(e)
    out = door(AGENT, "auto_decompose", e, root_id="root", withdraw=True)
    assert out["refused"] and what_is_kept(e) == was, out
    for verb, a, k in (("dispute_finding", ("root", "g", WHY), {"draft": True}), ("auto_decompose", (), {"root_id": "root", "land": True})):
        out = door(AGENT, verb, e, *a, **k)
        assert out["refused"] and "accept this goal" not in out["error"] and what_is_kept(e)[0] == was[0], out
