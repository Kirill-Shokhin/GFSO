"""Where a node's issuer chose the validator beforehand (`set_checker`), each delivery of that node is validated with no
further call, under a mode or none; no other node's delivery is validated by that choice (§10.2: the check is whoever
the issuer appoints, the signature his). The author, 2026-12-03: «если ты хочешь чтобы он там все же был то ставишь его
руками заранее. ты написал что после сдачи собрался запускать как то руками - это как вообще?»

Two things stopped it: no validator registered in the project, and the rule that nothing starts outside the scopes of a
project with no mode. That rule stays for every node nobody chose it at: read project-wide, one stream's validator
checked the other streams' deliveries (`outside_the_scopes`)."""
from __future__ import annotations

import threading

import pytest

import gfso.tools as T
import gfso.tools_llm as TL
from gfso.core.types import AgentId, Mode, TaskId
from gfso.delegate import Dispatcher
from gfso.roster import AgentRegistry
from gfso.validate import auto_validate
from tests.support import REGISTER, a_repository, committed, criterion, make_engine
from tests.test_delegate import _AgentLLM, _fenced
from tests.test_a_mode_holds_on_a_subtree import ASK, HOLDER, X, _shared, _split

#: a part of another stream's, under no scope, and its sibling nobody chose the validator at
KID, SIBLING = "root.ui.k", "root.ui.l"


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("GFSO_AGENTS_PATH", str(tmp_path / "agents.json"))
    monkeypatch.setenv("GFSO_L2_GATE", "0")
    monkeypatch.delenv("GFSO_VALIDATE_INTERNAL", raising=False)


def _report(*criteria):
    return _fenced({"verdict": "PASS", "failed_criteria": [], "per_criterion": [
        {"criterion": c, "verdict": "pass", "evidence": f"ran check {c}", "observations": [
            {"behaviour": "the criterion holds", "command": f"check {c}", "printed": "it holds"}]} for c in criteria]})


def _round(e, tmp_path, criterion_name="k"):
    """One dispatcher round and the end of every validation it started; what it started, and what the validator read."""
    llm = _AgentLLM(*[_report(criterion_name)] * 4)
    d = Dispatcher(e, AgentRegistry(path=str(tmp_path / "agents.json")),
                   validator_runner=lambda en, t, a, sign=True: auto_validate(en, t, a, _llm=llm, sign=sign))
    started = d.dispatch_once()
    for th in list(threading.enumerate()):
        if getattr(getattr(th, "_target", None), "__self__", None) is d:
            th.join(60)
            assert not th.is_alive(), "a validation did not end"
    e.wait_idle()
    return started, llm


def _delivers(e, tid, by, repo):
    """`by` delivers `tid` from a commit of `repo`, as a chat's DELIVER records it."""
    T.signal(e, tid, "ACCEPT", by)
    tree, commit, _ = committed(repo)
    out = T.signal(e, tid, "DELIVER", by, result=f"ran the checks of {tid}: they hold", self_validation="PASS", _recorded=(tree, commit, str(repo)))
    assert out.get("accepted"), out
    e.wait_idle()
    return out


def _outside(tmp_path, *, scoped):
    """The shared graph with a part of another stream's and its sibling, both under no mode — beside a stream working in
    its chat with a registered validator where `scoped`, else with no validator anywhere."""
    repo = a_repository(tmp_path / "repo")
    e = _shared(tmp_path, scoped=scoped, workdir=repo)
    T.decompose(e, "root.ui", [{"task_id": n, "spec": {"description": n, "criteria": [criterion(c)]}, "assignee": "ui",
                                "covers": [cr.name for cr in e.graph.get_task(TaskId("root.ui")).spec.criteria]}
                               for n, c in ((KID, "k"), (SIBLING, "l"))], accepted_risks=REGISTER, agent="ui")
    e.wait_idle()
    T.signal(e, "root.ui", "ACCEPT", "ui")
    return e, repo


def _inside(tmp_path):
    """A task of the holder's under a scope's top in a project with no mode and NO validator registered — the state of
    the author's graph when the choice started nothing."""
    e = _shared(tmp_path)
    for a in list(AgentRegistry(path=str(tmp_path / "agents.json")).list()):
        assert not TL.unregister_agent(e, a, str(tmp_path)).get("refused")
    assert not e.workforce.has_an_instrument()
    _split(e, X, ASK, HOLDER, HOLDER)
    T.signal(e, X, "ACCEPT", HOLDER)
    return e, a_repository(tmp_path / "work")


def _choose(e, tid, by, checker="validator"):
    out = TL.set_checker(e, tid, checker, user_said="проверяй", agent=by)
    assert out.get("checker") == checker, out
    return out


# ── the choice is enough ──────────────────────────────────────────────────────

@pytest.mark.parametrize("scoped", [True, False], ids=["a validator registered for a scope", "none registered"])
def test_outside_every_scope_of_a_project_with_no_mode_the_choice_starts_the_check(tmp_path, scoped):
    e, repo = _outside(tmp_path, scoped=scoped)
    _choose(e, KID, "ui")
    assert e.observes_by_itself(TaskId(KID)) and e.checker(TaskId(KID)) == "validator"
    _delivers(e, KID, "ui", repo)
    started, llm = _round(e, tmp_path)
    assert f"validate:{KID}" in started, started
    rec = e.get_exec_verdict(TaskId(KID))
    assert rec and rec["verdict"] == "PASS" and rec["validator"] != "ui", rec
    assert llm.packets, "the validator was never asked"


def test_inside_a_scope_the_choice_starts_the_check_with_no_validator_registered(tmp_path):
    e, repo = _inside(tmp_path)
    _choose(e, ASK, HOLDER)
    _delivers(e, ASK, HOLDER, repo)
    started, _ = _round(e, tmp_path)
    assert f"validate:{ASK}" in started, started
    assert (e.get_exec_verdict(TaskId(ASK)) or {}).get("verdict") == "PASS"


def test_each_delivery_is_checked_not_the_first_one_only(tmp_path):
    e, repo = _inside(tmp_path)
    _choose(e, ASK, HOLDER)
    _delivers(e, ASK, HOLDER, repo)
    assert f"validate:{ASK}" in _round(e, tmp_path)[0]
    assert T.signal(e, ASK, "FAIL", HOLDER, failed_criteria=["k"], reason="another case").get("accepted")
    (repo / "f.txt").write_text("v2\n")
    tree, commit, _ = committed(repo)
    assert T.signal(e, ASK, "DELIVER", HOLDER, result="repaired", _recorded=(tree, commit, str(repo))).get("accepted")
    e.wait_idle()
    started, _ = _round(e, tmp_path)
    assert f"validate:{ASK}" in started, started


def test_under_a_mode_the_choice_starts_the_check(tmp_path):
    repo = a_repository(tmp_path / "repo")
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    e.project_name = "p"
    e.set_mode(Mode.SOLO, None, AgentId("user"))
    T.create_task(e, "root", {"description": "goal", "criteria": [criterion("g")]})
    T.decompose(e, "root", [{"task_id": n, "spec": {"description": n, "criteria": [criterion(c)]}, "assignee": "user",
                             "covers": ["g"]} for n, c in (("kid", "k"), ("sib", "l"))], accepted_risks=REGISTER)
    e.wait_idle()
    T.signal(e, "root", "ACCEPT", "user")
    _choose(e, "kid", "user")
    for n in ("kid", "sib"):
        _delivers(e, n, "user", repo)
    started, _ = _round(e, tmp_path)
    assert "validate:kid" in started and "validate:sib" not in started, started
    e.stop()


# ── and only there ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("scoped", [True, False], ids=["a validator registered for a scope", "none registered"])
def test_no_other_delivery_is_validated_by_that_choice(tmp_path, scoped):
    """The sibling nobody chose it at and the node above: one node's choice, read project-wide, checked other streams."""
    e, repo = _outside(tmp_path, scoped=scoped)
    _choose(e, KID, "ui")
    _delivers(e, SIBLING, "ui", repo)
    _delivers(e, "root.mine", "user", repo)
    started, llm = _round(e, tmp_path, "l")
    assert not started and not llm.packets, started
    if scoped:      # …with none registered nothing starts whatever the rule reads
        assert not e.observes_by_itself(TaskId(SIBLING)) and not e.observes_by_itself(TaskId("root.ui"))
    assert T.signal(e, SIBLING, "PASS", "ui").get("accepted"), "the sibling waits for a check nobody asked for"


def test_the_choice_registers_no_role(tmp_path):
    """A registered validator reaches every node owed one; the choice is one node's, so it makes none."""
    e, _ = _inside(tmp_path)
    _choose(e, ASK, HOLDER)
    assert not AgentRegistry(path=str(tmp_path / "agents.json")).list()


# ── the signature stays the issuer's ──────────────────────────────────────────

def test_the_check_signs_nothing_and_the_issuers_pass_waits_for_it(tmp_path):
    e, repo = _outside(tmp_path, scoped=False)
    _choose(e, KID, "ui")
    said = _delivers(e, KID, "ui", repo)["awaiting_verdict"]
    assert "by itself" in said, said
    assert not T.signal(e, KID, "PASS", "ui").get("accepted"), "signed before the check its issuer appointed"
    _round(e, tmp_path)
    assert e.graph.get_state(TaskId(KID)).name == "VALIDATING", "the check signed it"
    assert T.signal(e, KID, "PASS", "ui").get("accepted"), e.pass_blocked_by(TaskId(KID))


def test_the_choice_is_withdrawn_by_its_issuer(tmp_path):
    e, repo = _outside(tmp_path, scoped=True)
    _choose(e, KID, "ui")
    _choose(e, KID, "ui", "self")
    _delivers(e, KID, "ui", repo)
    started, _ = _round(e, tmp_path)
    assert not started, started
    assert T.signal(e, KID, "PASS", "ui").get("accepted")


# ── what the choice says ──────────────────────────────────────────────────────

def test_the_reply_says_the_check_starts_by_itself_and_who_makes_it(tmp_path):
    e, _ = _inside(tmp_path)
    say = _choose(e, ASK, HOLDER)["say"]
    assert "by itself" in say and "validate_result" not in say and "none being registered" in say, say
    assert not TL.register_agent(e, "p-val", "llm-validator", workdir=str(a_repository(tmp_path / "v"))).get("refused")
    assert "p-val" in _choose(e, ASK, HOLDER)["say"]


@pytest.mark.parametrize("holder", [False, True], ids=["no mode", "the issuer a holder under a mode"])
def test_only_the_issuer_is_told_he_signs(tmp_path, monkeypatch, holder):
    """A part held by another than its issuer: its executor was told «YOU sign it» and his PASS then refused."""
    e, repo = _outside(tmp_path, scoped=False)
    out = T.decompose(e, "root.ui", [{"task_id": KID, "assignee": "bob", "spec": {"description": KID, "criteria": [
        criterion("k")]}}], agent="ui")
    assert "error" not in str(out)[:40], out
    e.wait_idle()
    _choose(e, KID, "ui")
    monkeypatch.setattr(e, "holder_signs", lambda tid: holder)
    said = _delivers(e, KID, "bob", repo)["awaiting_verdict"]
    assert "YOU sign" not in said and "its issuer ui signs it" in said, said
