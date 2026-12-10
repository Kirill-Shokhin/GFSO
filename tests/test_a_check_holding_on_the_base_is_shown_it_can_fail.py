"""A criterion's check must be able to fail: decidability (A1 (i)) constrains the verdict's codomain, not its attained
image, so a check whose fail is never attained "satisfies it and forbids nothing" (§1.3); no built CHECK reads that
(§9.6), and the canon closes it by "a guard beside the battery" that each criterion's negation is satisfiable (§20.10),
which may refuse only where the sender's own truthful repair lifts it (§12.16 (ii)). At the go, before any work, each new
command check — the system decides each alone — runs over the base: failing there, the base is its witness; holding there, its issuer
names a `mutation`, and the system's run over the base it broke must see the check fail. Whether that fail is the fault
the goal guards (FM-3's discrimination) is not this guard's: it is read at contact.

CONTROL: in `PinsOnTheBase.refusal` drop `self._unshown(...)[0]` and the refusals here pass the go; run the mutation
inside the check's own shell (no `"$BASH" -c`) and a mutation defining a shell function passes as a witness."""
from __future__ import annotations

import dataclasses
import json
import subprocess
from types import SimpleNamespace

import pytest

import gfso.decompose as D
import gfso.tools as T
import gfso.tools_llm as TL
from gfso import delegate, issuer as I
from gfso.adapters import execution as E
from gfso.core.protocol.procedure import probe_id, procedure_digest
from gfso.core.types import Criteria, Probe, TaskId
from gfso.decompose import artifact as A
from tests.support import REGISTER, criterion
from tests.test_an_auto_roots_dispute_is_the_systems import _challenged
from tests.test_the_issuer_answers_a_dispute import ISSUER, _IssuerLLM, _disputed
from tests.test_a_solo_chat_writes_its_own_plan_and_the_person_gives_the_go import ASKED, _filled, _gone, no_model  # noqa: F401
from tests.engines import _chat, _engine, _kid, its_plan

APART = SimpleNamespace(files=object())
GREEN = {"rc": 0, "stdout": "", "stderr": ""}
RED = {"rc": 1, "stdout": "", "stderr": "boom"}


def _plan(**probe):
    return {"name": "p", "root_criteria": [{"name": "kept", "description": "kept", "check": [
        {"behaviour": "b", "command": "pytest -q", "expect": "", **probe}]}], "subtasks": [], "mappings": [], "deps": [],
            "accepted_risks": []}


@pytest.fixture
def base(monkeypatch):
    """The fake place: `rows[command]` over the base, `rows["broken"]` over the base a mutation broke."""
    rows, ran = {}, []

    def on_the_base(ex, probes, *_):
        out = {}
        for _, p in probes:
            mutated = p.command.startswith("_gfso_tree")
            ran.append("broken" if mutated else p.command)
            row = rows["broken" if mutated else p.command]
            # …the wrapper's own line once the check is reached, as the real run prints it
            out[(p.command, p.inputs)] = ({**row, "stderr": D._REACHED + "\n" + row["stderr"]}
                                          if mutated and "stderr" in row else row)
        return out
    monkeypatch.setattr(D, "on_the_base", on_the_base)
    monkeypatch.setattr(D, "parsed", lambda ex, probes: {(p.command, p.inputs): {"bash_n": 0, "stderr": ""} for _, p in probes})
    return SimpleNamespace(rows=rows, ran=ran)


def test_a_check_holding_on_the_base_with_no_mutation_refuses_the_go_naming_it(base):
    base.rows["pytest -q"] = GREEN
    why = D.PinsOnTheBase(APART, "/b").refusal(_plan())
    assert why and "root / criterion kept" in why and "nothing shows it can fail" in why and "`mutation`" in why, why


def test_a_mutation_under_which_it_fails_is_its_witness_and_the_go_lands(base):
    base.rows.update({"pytest -q": GREEN, "broken": RED})
    pins = D.PinsOnTheBase(APART, "/b")
    spec = _plan(mutation="rm -rf pkg")
    assert pins.refusal(spec) is None
    (shown,) = pins.review(spec)["shown_to_fail"]
    assert "fails under its mutation `rm -rf pkg`" in shown and "boom" in shown, shown
    assert base.ran.count("broken") == 1, "a mutation run once is not run again"


def test_a_mutation_it_survives_refuses_with_the_run_over_the_broken_base(base):
    base.rows.update({"pytest -q": GREEN, "broken": {"rc": 0, "stdout": "3 passed", "stderr": ""}})
    why = D.PinsOnTheBase(APART, "/b").refusal(_plan(mutation="touch x"))
    assert why and "still holds over the base its mutation `touch x` broke (3 passed)" in why, why


def test_a_check_failing_on_the_base_is_its_own_witness(base):
    base.rows["pytest -q"] = RED
    pins = D.PinsOnTheBase(APART, "/b")
    assert pins.refusal(_plan()) is None and pins.review(_plan())["shown_to_fail"] == ["root / criterion kept: fails over the base itself"]
    assert "broken" not in base.ran


def test_a_check_not_exact_holding_on_the_base_is_refused_as_any_other(base):
    """The system decides it as a part of what a passing run prints (`accounting.the_systems_run`), so it too must be
    shown it can fail."""
    base.rows["pytest -q"] = {"rc": 0, "stdout": "3 passed", "stderr": ""}
    why = D.PinsOnTheBase(APART, "/b").refusal(_plan(expect="passed", exact=False))
    assert why and "prints what it expects before any work" in why, why


def test_a_check_the_place_did_not_run_is_not_refused(base):
    base.rows["pytest -q"] = {"note": "not run: the time for the plan's pins ran out"}
    assert D.PinsOnTheBase(APART, "/b").refusal(_plan()) is None


@pytest.mark.parametrize("probe", [{}, {"expect": "ok", "exact": True}])
def test_a_mutation_the_place_did_not_run_is_said_never_a_witness_nor_refused(base, probe):
    """No move of the namer's lifts the round's time or the place: said. A run with no exit and no output is no
    witness — a by-exit check read it as failing, a text check raised past the go's own refusal (critic, round 1)."""
    cut = "not run: the time for the plan's pins ran out"
    base.rows.update({"pytest -q": {"rc": 0, "stdout": "ok", "stderr": ""}, "broken": {"note": cut}})
    pins = D.PinsOnTheBase(APART, "/b")
    assert pins.refusal(_plan(mutation="rm -rf pkg", **probe)) is None
    review = pins.review(_plan(mutation="rm -rf pkg", **probe))
    assert "shown_to_fail" not in review and cut in review["not_shown_to_fail"][0], review


@pytest.mark.parametrize("probe", [{}, {"expect": "ok", "exact": True}])
def test_a_mutation_cut_at_the_checks_own_bound_is_refused_naming_it(base, probe):
    """`sleep 25` lifted the refusal of any check that holds (critic, round 2): a cut at a check's own bound, which its
    run over the base kept, is the mutation's — a faster one the namer's lift."""
    base.rows.update({"pytest -q": {"rc": 0, "stdout": "ok", "stderr": ""}, "broken": {"note": "did not finish in 20 s"}})
    why = D.PinsOnTheBase(APART, "/b").refusal(_plan(mutation="sleep 25", **probe))
    assert why and "did not finish in 20 s — the bound of one check at the go" in why and "fails sooner" in why, why


def test_before_the_go_nothing_is_refused_for_it(base):
    base.rows["pytest -q"] = GREEN
    assert D.PinsOnTheBase(APART).flags(_plan()) == []


def test_the_mutation_is_carried_and_moves_no_identity_of_the_check():
    p, q = Probe("b", "pytest -q"), Probe("b", "pytest -q", mutation="rm -rf pkg")
    assert Probe.of(q.to_dict()) == q and "mutation" not in p.to_dict()
    assert probe_id("c", p) == probe_id("c", q)
    assert procedure_digest([Criteria("c", check=(p,))]) == procedure_digest([Criteria("c", check=(q,))])
    assert A._slip("x", "probe", {"command": "pytest -q", "mutation": "rm -rf pkg"}) == [], "a plan file may write it"


# --- on this host, through the person's go on a plan file --------------------------------------------------------

needs_bash = pytest.mark.skipif(not E.LocalExecution().shell(), reason="no bash on this host")


def _over(monkeypatch, at, chat=True):
    """A project whose committed base holds `kept.txt`; `chat`: its agent works in its own chat."""
    at.mkdir()
    (at / "kept.txt").write_text("x")
    for a in (["init", "-q"], ["add", "."], ["-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "-m", "s"]):
        subprocess.run(["git", "-C", str(at), *a], check=True, capture_output=True)
    monkeypatch.setattr(TL, "execution_of", lambda *a, **k: E.LocalExecution())
    monkeypatch.setattr(TL, "_work_places", lambda *a: [at])
    return _chat() if chat else _engine()


def _file(e, mutation=None):
    text = _filled(its_plan(e, ASKED)["text"]).replace("command = 'seq 2 | ./wc2'", "command = 'test -e kept.txt'", 1)
    text = text.replace('expect = "2"\nexact = true', 'expect = ""\nexact = false', 1)
    assert "test -e kept.txt" in text and 'expect = ""' in text
    return text.replace("command = 'test -e kept.txt'", "command = 'test -e kept.txt'\nmutation = " + repr(mutation), 1) \
        if mutation else text


@needs_bash
def test_on_this_host_a_guard_already_holding_is_refused_until_a_mutation_fails_it(no_model, monkeypatch, tmp_path):
    e = _over(monkeypatch, tmp_path / "w")
    with pytest.raises(ValueError, match="the go is refused: .*counts.*nothing shows it can fail"):
        _gone(e, _file(e))
    assert e.graph.get_task(TaskId("root")) is None
    root, out = _gone(e, _file(e, "rm kept.txt"))
    assert root.spec.criteria[0].check[0].mutation == "rm kept.txt", "the witness is kept with the check"
    assert "fails under its mutation `rm kept.txt`" in out[TL._planning.PINS]["shown_to_fail"][0], out


@needs_bash
def test_on_this_host_a_mutation_reaching_only_the_checks_shell_is_no_witness(no_model, monkeypatch, tmp_path):
    """Only what the mutation leaves in the tree is a state of the work; a function it defines is not."""
    e = _over(monkeypatch, tmp_path / "w")
    with pytest.raises(ValueError, match="still holds over the base its mutation"):
        _gone(e, _file(e, "touch junk; test() { return 1; }; export -f test"))


@needs_bash
def test_on_this_host_a_mutation_ending_the_run_before_the_check_is_no_witness(no_model, monkeypatch, tmp_path):
    """What failed was the run, not the check (critic: `touch junk; kill -9 $PPID` passed as a witness)."""
    e = _over(monkeypatch, tmp_path / "w")
    with pytest.raises(ValueError, match="ended before the check ran"):
        _gone(e, _file(e, "touch junk; kill -9 $PPID"))


@needs_bash
def test_on_this_host_a_mutation_changing_nothing_in_the_tree_is_no_witness(no_model, monkeypatch, tmp_path):
    """What lies outside the tree is no state of the work: a check reading it fails under a mutation there, and is
    refused (critic over the first cut: `touch $HOME/m` passed as a witness)."""
    e = _over(monkeypatch, tmp_path / "w")
    out = (tmp_path / "outside").as_posix()
    text = _file(e, f"touch '{out}'").replace("command = 'test -e kept.txt'", f"command = 'test ! -e {out}'", 1)
    with pytest.raises(ValueError, match="changed nothing in the base's tree"):
        _gone(e, text)


@needs_bash
def test_on_this_host_a_revision_meets_the_same_guard(no_model, monkeypatch, tmp_path):
    """What an implementation requires of a packet it requires of new_spec (§12.16): `edit_criteria` and `revise`
    carrying a check that holds over the base with nothing shown to fail it are refused, nothing changed. (ACCEPT_CHALLENGE's
    `new_spec` passes the same wrapper, `_its_new_contracts_checks_first`; no challenge is staged here.)"""
    e = _over(monkeypatch, tmp_path / "w")
    root, _ = _gone(e, _file(e, "rm kept.txt"))
    held = [{"name": "kept", "description": "kept", "check": [{"behaviour": "b", "command": "test -s kept.txt", "expect": ""}]}]
    for name, kw in (("edit_criteria", {"criteria": held}), ("revise", {"spec": {"description": "d", "criteria": held}})):
        out = TL.TOOLS[name](e, str(root.id), **kw)
        assert out.get("refused") and "nothing shows it can fail" in out["error"], (name, out)
    assert [p.command for p in e.graph.get_task(root.id).spec.criteria[0].check] == ["test -e kept.txt"]


@needs_bash
def test_on_this_host_an_accepted_challenges_new_spec_meets_the_same_guard(no_model, monkeypatch, tmp_path):
    """ACCEPT_CHALLENGE installs a packet as ASSIGN does, so what is required of a packet is required of its new_spec,
    else the dispute's answer bypasses the gate (§12.16). CONTROL: the same answer with a witness is accepted."""
    e = _over(monkeypatch, tmp_path / "w")
    root, _ = _gone(e, _file(e, "rm kept.txt"))
    _challenged(e, str(root.id))
    check = {"behaviour": "b", "command": "test -s kept.txt", "expect": ""}
    spec = lambda **m: {"description": "the goal", "criteria": [
        {"name": "counts", "description": "prints the line count", "check": [{**check, **m}]}]}
    out = TL.TOOLS["signal"](e, str(root.id), "ACCEPT_CHALLENGE", "user", new_spec=spec())
    assert out.get("refused") and "nothing shows it can fail" in out["error"], out
    assert e.graph.get_state(root.id).name == "CHALLENGED"
    out = TL.TOOLS["signal"](e, str(root.id), "ACCEPT_CHALLENGE", "user", new_spec=spec(mutation="rm kept.txt"))
    e.wait_idle()
    assert out.get("accepted"), out


class _Planner:
    """The system's planner at the go: writes `mutation` for each check it is asked about, each ask kept."""

    def __init__(self, mutation):
        self.mutation, self.asks, self.calls = mutation, [], []

    def complete_structured(self, prompt, user, schema):
        asked = json.loads(user.split("```json\n", 1)[1].rsplit("\n```", 1)[0])
        self.asks.append(asked)
        return {"mutations": [{k: a[k] for k in ("node", "criterion", "command")} | {"mutation": self.mutation}
                              for a in asked]}


@needs_bash
@pytest.mark.parametrize("mutation, lands", [("rm kept.txt", True), ("true", False)])
def test_a_plan_the_system_wrote_gets_its_witnesses_from_its_own_planner_at_the_go(no_model, monkeypatch, tmp_path,
                                                                                    mutation, lands):
    """No owner without a move (§12.16 (ii)): the system's own plan, its check holding over the base, is never left
    refused for a human to lift — its planner writes the witness at the go, and the go passes with no person's act.
    A witness it cannot find leaves the refusal naming the check, after its rounds."""
    planner = _Planner(mutation)
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: planner)
    monkeypatch.setattr(TL, "reviewed", lambda plan: True)          # …the file the system's planner wrote
    e = _over(monkeypatch, tmp_path / "w")
    if lands:
        out = TL.auto_decompose(e, plan=_file(e))
        root = e.graph.get_task(TaskId(out["root_id"]))
        assert root.spec.criteria[0].check[0].mutation == "rm kept.txt" and len(planner.asks) == 1
    else:
        with pytest.raises(ValueError, match="still holds over the base its mutation `true`|changed nothing"):
            TL.auto_decompose(e, plan=_file(e))
        assert len(planner.asks) == TL.MUTATION_ROUNDS, "asked again with what its witness did; a repeat ends the rounds"


@needs_bash
def test_a_plan_handed_in_is_refused_and_its_planner_never_asked(no_model, monkeypatch, tmp_path):
    planner = _Planner("rm kept.txt")
    monkeypatch.setattr(TL._decompose, "default_llm", lambda *a, **k: planner)
    e = _over(monkeypatch, tmp_path / "w")
    with pytest.raises(ValueError, match="nothing shows it can fail"):
        _gone(e, _file(e))
    assert planner.asks == []


@needs_bash
@pytest.mark.parametrize("mutation, accepted", [("rm kept.txt", True), ("true", False)])
def test_the_machine_issuers_answer_to_a_dispute_meets_the_bar_with_its_own_witness_step(monkeypatch, tmp_path,
                                                                                        mutation, accepted):
    """Two doors to one effect meet one bar (§12.16): the system issuer's ACCEPT_CHALLENGE carries a check that holds
    over the base; its own model writes the witness first, as the planner's does at a go, so it is never left without a
    move. A witness that fails nothing leaves the dispute standing, the refusal its next turn reads."""

    class Issuer(_IssuerLLM):
        def complete_structured(self, prompt, user, schema):
            return _Planner(mutation).complete_structured(prompt, user, schema)

    e = _over(monkeypatch, tmp_path / "w", chat=False)
    _disputed(e)
    fixed = {"name": "c", "description": "C, stated so it can be met",
             "check": [{"behaviour": "the file is kept", "command": "test -e kept.txt", "expect": ""}]}
    out = I.answer_the_challenge(e, TaskId("leaf"), ISSUER, _llm=Issuer({
        "decision": "accept", "justification": "c was undecidable as written", "criteria": [fixed]}),
        verbs=delegate.ISSUER_VERBS)
    e.wait_idle()
    t = e.graph.get_task(TaskId("leaf"))
    if accepted:
        assert out["status"] == "accepted" and t.spec.criteria[0].check[0].mutation == "rm kept.txt", out
    else:
        assert out["status"] == "refused" and "its mutation `true` changed nothing" in out["why"], out
        assert t.state.name == "CHALLENGED"


@needs_bash
def test_on_this_host_a_revision_of_a_leaf_meets_the_bar_with_the_level_2_gate_on(monkeypatch, tmp_path):
    """The gate on (the default), a leaf with no review read as owing one, and a plain revision of it never held for
    it: the bar was skipped and the check installed with nothing shown to fail it (critic over 45d85e8c)."""
    e = _over(monkeypatch, tmp_path / "w", chat=False)
    T.create_task(e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]})
    e.wait_idle()
    out = T.decompose(e, "root", [_kid("root.a", ["g"], criterion("k", "K holds"))], accepted_risks=REGISTER)
    e.wait_idle()
    assert e.graph.get_task(TaskId("root.a")) is not None, out
    e.graph.store_setting("l2_gate", "1")
    held = [{"name": "k", "description": "K holds", "check": [{"behaviour": "b", "command": "test -s kept.txt", "expect": ""}]}]
    out = TL.TOOLS["edit_criteria"](e, "root.a", criteria=held)
    assert out.get("refused") and "nothing shows it can fail" in out["error"], out
    assert [p.command for p in e.graph.get_task(TaskId("root.a")).spec.criteria[0].check] != ["test -s kept.txt"]


def test_a_check_cut_over_the_base_at_the_gos_bound_is_said_and_a_mutation_still_witnesses_it(base):
    """Longer over the base than one check's bound at the go: not known to hold, so not refused — but said, never
    silent (critic over 45d85e8c: `sleep 21; test -e kept.txt` passed with no word); a mutation failing it sooner is
    its witness."""
    base.rows["pytest -q"] = {"note": "did not finish in 20 s"}
    pins = D.PinsOnTheBase(APART, "/b")
    assert pins.refusal(_plan()) is None
    assert "did not finish in 20 s over the base" in pins.review(_plan())["not_shown_to_fail"][0]
    base.rows["broken"] = RED
    pins = D.PinsOnTheBase(APART, "/b")
    assert pins.refusal(_plan(mutation="rm -rf pkg")) is None
    assert "fails under its mutation" in pins.review(_plan(mutation="rm -rf pkg"))["shown_to_fail"][0]


@needs_bash
@pytest.mark.parametrize("mutation, admitted", [("rm kept.txt", True), ("true", False)])
def test_a_child_the_machine_issuer_adds_meets_the_bar_with_its_own_witness_step(monkeypatch, tmp_path,
                                                                                 mutation, admitted):
    """One bar for every new contract (§12.16): a child the issuer adds itself (`add_child`; a reshape and
    `split_off`'s sibling take the same `_decompose_errors`) carrying a check that holds over the base gets its witness
    from the issuer's own model first, or the move is refused, the refusal its next turn reads."""
    e = _over(monkeypatch, tmp_path / "w", chat=False)
    T.create_task(e, "root", {"description": "the goal", "criteria": [criterion("g", "G holds")]}, assignee="me")
    T.decompose(e, "root", [_kid("root.a", ["g"], criterion("k", "K holds"))], accepted_risks=REGISTER)
    e.wait_idle()
    verbs = dataclasses.replace(delegate.ISSUER_VERBS, llm=lambda *a, **k: _Planner(mutation))
    ok, why = I.apply_move(e, TaskId("root"), "plan", str(e.graph.issuer_of(TaskId("root.a"))), {
        "move": "add_child", "justification": "the kept file is a part of its own", "child": {
            "name": "keeps", "description": "the file is kept", "covers": ["g"], "criteria": [{
                "name": "kept", "description": "the file is kept",
                "check": [{"behaviour": "the file is kept", "command": "test -e kept.txt", "expect": ""}]}]}}, verbs)
    added = e.graph.get_task(TaskId("root.keeps"))
    if admitted:
        assert ok and added.spec.criteria[0].check[0].mutation == "rm kept.txt", why
    else:
        assert not ok and "changed nothing in the base's tree" in why and added is None, why
