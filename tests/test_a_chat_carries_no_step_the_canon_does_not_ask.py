"""A solo chat's work, measured against a bare agent on one small task (inchat_vs_bare_1205: ~95 s and 25–27 model
requests against ~22 s and 3–4): what the implementation added beside the canon's acts is cut where the canon does not
ask it, and what the canon asks stays.

- An unchanged tree is delivered only where the node's checks can hold over it: a pin the go ran over that very tree and
  saw fail refuses it, its sender's lift the work (§12.16 (ii)); the refusal no longer offers an empty commit (L5: one
  walked a client past «checks fixed before the work»). Work committed before the go entered as the start, where every
  check holds: admitted. Validated on this host, a pin red at the go runs again at the DELIVER — what the person
  installed since lifts it.
- The person's checkout is moved onto the work's branch by the system at the go and back at the root's PASS, so no chat
  spends a turn on it; where git refuses (his files in the way), the move is said as before.
- A verdict shows each pin's run once: the validator's row of a run the system made stands beside the system's own, and
  an `output` nobody printed is not invented (L3: 1.2–19.5 KB answers of a five-pin verdict)."""
from __future__ import annotations

import json
import subprocess

import pytest

from gfso import decompose as DEC, tools as T, tools_llm as TL, validate as VAL
from gfso.core.types import HOST, Mode, TaskId
from gfso.observe import pin_key
from tests.test_a_solo_chat_writes_its_own_plan_and_the_person_gives_the_go import ASKED, _filled, _gone, no_model  # noqa: F401
from tests.test_a_solo_chat_third_round import IDENT, _repo, _started
from tests.test_the_mode_decides_who_holds_what import _engine
from tests.test_a_small_task_takes_the_canons_acts import _set_up, chat  # noqa: F401
import gfso.in_chat as IC


def _root_at_work(tmp_path):
    """A solo in_chat root gone, its repository started on `main` and its work's branch made with an empty commit."""
    e = _engine(Mode.SOLO)
    root, _ = _gone(e, _filled(TL.plan(e, ASKED)["text"]))
    git, start = _repo(tmp_path)
    _started(e, start)
    git("switch", "-q", "-c", "gfso/p/work")
    git(*IDENT, "commit", "-q", "--allow-empty", "-m", "nothing changed")
    return e, root, git, start


def test_an_empty_delivery_is_refused_where_a_check_failed_over_that_tree(no_model, tmp_path):
    """CONTROL: `_red_over_the_start` returning [] admits the empty commit — the red of this test."""
    e, root, git, start = _root_at_work(tmp_path)
    e.graph.store_setting(IC.RED_ON_THE_BASE, json.dumps(
        {"tree": git("rev-parse", f"{start}^{{tree}}"), "pins": [pin_key(root.spec.criteria[0].check[0])]}))
    no, _ = IC.a_chats_delivery(e, TaskId("root"), str(tmp_path), None)
    assert no and no["refused"] and "changes nothing" in no["error"] and "counts" in no["error"], no
    assert "empty commit" not in no["error"], "the refusal walks no one to an empty commit"


def test_an_empty_delivery_is_admitted_where_its_checks_can_hold_over_that_tree(no_model, tmp_path):
    """The start already holds the work (committed before the go): no check failed there, so its tree is a delivery."""
    e, root, git, start = _root_at_work(tmp_path)
    no, got = IC.a_chats_delivery(e, TaskId("root"), str(tmp_path), None)
    assert no is None and "keep" in got, no
    e.graph.store_setting(IC.RED_ON_THE_BASE, json.dumps({"tree": "another tree", "pins": [
        pin_key(root.spec.criteria[0].check[0])]}))
    assert IC.a_chats_delivery(e, TaskId("root"), str(tmp_path), None)[0] is None, "a red over another tree says nothing"


def test_the_start_refused_names_the_empty_commit_only_where_the_go_saw_its_checks_hold_there(no_model, tmp_path):
    """Work committed before the go: the start is refused (s21: the start delivered FAILed true work), and its lift is
    the empty commit only where the go ran the checks over that tree and none failed. CONTROL: drop the condition and
    the first refusal offers it."""
    e = _engine(Mode.SOLO)
    root, _ = _gone(e, _filled(TL.plan(e, ASKED)["text"]))
    git, start = _repo(tmp_path)
    _started(e, start)
    refused = lambda: IC.a_chats_delivery(e, TaskId("root"), str(tmp_path), start)[0]["error"]
    assert "is the commit the work started from" in refused() and "empty commit" not in refused(), "nothing ran over it"
    tree = git("rev-parse", f"{start}^{{tree}}")
    e.graph.store_setting(IC.RED_ON_THE_BASE, json.dumps({"tree": tree, "pins": [pin_key(root.spec.criteria[0].check[0])]}))
    assert "empty commit" not in refused(), "a check failed over it: no empty commit passes"
    e.graph.store_setting(IC.RED_ON_THE_BASE, json.dumps({"tree": tree, "pins": []}))
    assert "an empty commit on `gfso/p/work` delivers it" in refused(), refused()


def test_the_go_keeps_the_checks_that_failed_over_the_base(monkeypatch):
    """What `red` keeps: a pin decided alone (exact) that printed otherwise over the base; not one that held — read
    from the go's own runs, none run again (critic: a pin past its time ran a third time)."""
    rows = {"seq 2 | ./wc2": {"rc": 2, "stdout": "", "stderr": "./wc2: not found", "out": ""},
            "wc -l": {"rc": 0, "stdout": "2\n", "stderr": "", "out": "2\n"}}
    monkeypatch.setattr(DEC, "on_the_base", lambda ex, todo, *_: {(p.command, p.inputs): rows[p.command] for _, p in todo})
    spec = DEC.artifact.parse(_filled(TL.YOURS.format(goal='"x"')))["spec"]
    spec["root_criteria"][0]["check"][0]["exact"] = True
    held = json.loads(json.dumps(spec).replace("seq 2 | ./wc2", "wc -l"))
    pins = DEC.PinsOnTheBase(type("Place", (), {"files": "volume"})(), "/b")
    pins.refusal(spec), pins.refusal(held)      # …the go's runs, which `red` reads and never repeats
    assert pins.red(spec) == [json.dumps(["seq 2 | ./wc2", []])] and pins.red(held) == []


def test_the_go_moves_the_checkout_onto_the_works_branch_and_the_pass_moves_it_back(tmp_path, monkeypatch):
    git, _ = _repo(tmp_path)
    e = _engine(Mode.SOLO)
    said = IC.onto_the_work(e, str(tmp_path))
    assert git("symbolic-ref", "--short", "HEAD") == "gfso/p/work" and "stands on `gfso/p/work` now" in said, said
    assert IC.onto_the_work(e, str(tmp_path)) == "", "standing there already: nothing to say"
    e.graph.store_setting("chat_start:root", json.dumps({"branch": "main", "head": ""}))
    monkeypatch.setattr(IC, "validator_workdir", lambda *a, **k: str(tmp_path))
    back = IC.back_to_their_branch(e, TaskId("root"))
    assert git("symbolic-ref", "--short", "HEAD") == "main" and "stands on `main` again" in back, back


def test_a_work_branch_an_earlier_goal_left_is_made_anew_at_his_head_only_where_nothing_is_lost(tmp_path):
    """The branch's tip in his history: made anew at HEAD, his files as they stand. Its tip holding work nowhere else:
    untouched, the move said. CONTROL: switch to the branch as it stands and file `a` reads v1."""
    git, _ = _repo(tmp_path)
    (tmp_path / "a").write_text("v1\n")
    git("add", "a")
    git(*IDENT, "commit", "-q", "-m", "v1")
    git("branch", "gfso/p/work")
    (tmp_path / "a").write_text("v2\n")
    git(*IDENT, "commit", "-q", "-am", "v2")
    e = _engine(Mode.SOLO)
    assert "stands on `gfso/p/work` now" in IC.onto_the_work(e, str(tmp_path))
    assert (tmp_path / "a").read_text() == "v2\n" and git("rev-parse", "gfso/p/work") == git("rev-parse", "main")
    git(*IDENT, "commit", "-q", "--allow-empty", "-m", "work of its own")
    git("switch", "-q", "main")
    said = IC.onto_the_work(e, str(tmp_path))
    assert "holds work no goal accepted" in said and "git switch" not in said, said
    assert git("symbolic-ref", "--short", "HEAD") == "main"


def test_a_branch_holding_unaccepted_work_moves_none_of_his_files(tmp_path):
    """The work's branch holds a file the person's tree has uncommitted otherwise: nothing is switched, his file
    untouched, and the choice is said as his."""
    git, _ = _repo(tmp_path)
    git("switch", "-q", "-c", "gfso/p/work")
    (tmp_path / "f").write_text("work\n")
    git("add", "f")
    git(*IDENT, "commit", "-q", "-m", "work")
    git("switch", "-q", "main")
    (tmp_path / "f").write_text("theirs\n")
    said = IC.onto_the_work(_engine(Mode.SOLO), str(tmp_path))
    assert "holds work no goal accepted" in said and (tmp_path / "f").read_text() == "theirs\n", said
    assert subprocess.run(["git", "-C", str(tmp_path), "symbolic-ref", "--short", "HEAD"], capture_output=True,
                          text=True).stdout.strip() == "main"


def test_a_verdict_shows_each_pins_run_once():
    """CONTROL: keep the validator's row of a run the system made and two rows of `wc -l` come back."""
    entry = {"criterion": "counts", "verdict": "pass", "probe": [
        {"behaviour": "two lines", "command": "wc -l ", "expect": "2", "system_ran": True, "output": ""},
        {"id": "counts#1", "behaviour": "two lines", "command": "wc -l", "system_ran": True, "decided": "text",
         "expect": "2", "held": True},
        {"behaviour": "its own look", "command": "cat f", "expect": "x", "output": "x\n"}]}
    (shown,), _ = T._trim_per_criterion([entry])
    assert [p.get("id") or p["command"] for p in shown["probe"]] == ["counts#1", "cat f"], shown
    assert "output" not in shown["probe"][0] and shown["probe"][1]["output"] == "x\n", shown


def test_the_go_records_its_red_with_the_tree_it_ran_over(monkeypatch, tmp_path):
    """CONTROL: drop the record in `_the_checks_over_the_base` and nothing is kept for the delivery to read."""
    git, start = _repo(tmp_path)
    e = _engine(Mode.SOLO)
    monkeypatch.setattr(TL, "_work_places", lambda engine, ex: [str(tmp_path)])
    monkeypatch.setattr(TL._decompose, "PinsOnTheBase", lambda *a, **k: type("Pins", (), {
        "refusal": lambda self, spec: None, "red": lambda self, spec: ["k"], "review": lambda self, spec: {}})())
    TL._the_checks_over_the_base(e, {}, "root")
    assert json.loads(e.graph.setting(IC.RED_ON_THE_BASE)) == {"tree": git("rev-parse", f"{start}^{{tree}}"), "pins": ["k"]}


def test_in_chats_validator_runs_on_this_host_with_a_default_execution_declared(chat, monkeypatch):
    """What doctor says of where `in_chat`'s validators run (inchat_vs_bare_1205 L9): `set_mode(perform="in_chat")`
    registers its validator and no executor, so no role of the project declares the default, and its validation runs on
    this host — a declared default moves executors only."""
    e, repo, call, _ = chat
    monkeypatch.setattr(TL, "executions", lambda: {"default": {"image": "gfso-agent:x"}})
    monkeypatch.setattr(TL._config_module, "local_agents", lambda: False)
    _set_up(call, repo)
    assert VAL.validation_execution(e).files is HOST


def test_on_this_host_a_red_pin_runs_again_and_the_persons_install_lifts_it(no_model, tmp_path, monkeypatch):
    """What the pin lacked at the go lies outside the tree (a program, a service): installed since, its run now holds and
    the empty delivery goes. Still failing, the refusal names his install as the lift. CONTROL: skip the run on this
    host and the first DELIVER is refused."""
    e, root, git, start = _root_at_work(tmp_path)
    pin = root.spec.criteria[0].check[0]
    e.graph.store_setting(IC.RED_ON_THE_BASE, json.dumps({"tree": git("rev-parse", f"{start}^{{tree}}"), "pins": [pin_key(pin)]}))
    monkeypatch.setattr(IC, "on_the_base", lambda ex, todo, base: {
        (p.command, p.inputs): {"rc": 0, "stdout": "2\n", "stderr": "", "out": "2\n"} for _, p in todo})
    assert IC.a_chats_delivery(e, TaskId("root"), str(tmp_path), None)[0] is None
    monkeypatch.setattr(IC, "on_the_base", lambda ex, todo, base: {
        (p.command, p.inputs): {"rc": 127, "stdout": "", "stderr": "wc2: not found", "out": ""} for _, p in todo})
    no = IC.a_chats_delivery(e, TaskId("root"), str(tmp_path), None)[0]
    assert no and "on this host now" in no["error"] and "person's own install lifts it" in no["error"], no


def test_the_empty_commit_is_offered_on_the_gos_record_not_on_a_rerun(no_model, tmp_path, monkeypatch):
    """The go saw a check fail over the start: a host where it passes now does not make the start's refusal offer the
    empty commit — that lift rests on what the go saw, and nothing runs to word a refusal. CONTROL: let the start's
    refusal rerun the pins and it offers it."""
    e = _engine(Mode.SOLO)
    root, _ = _gone(e, _filled(TL.plan(e, ASKED)["text"]))
    git, start = _repo(tmp_path)
    _started(e, start)
    e.graph.store_setting(IC.RED_ON_THE_BASE, json.dumps({"tree": git("rev-parse", f"{start}^{{tree}}"), "pins": [
        pin_key(root.spec.criteria[0].check[0])]}))
    monkeypatch.setattr(IC, "on_the_base", lambda *a: pytest.fail("a refusal's wording ran the pins"))
    assert "empty commit" not in IC.a_chats_delivery(e, TaskId("root"), str(tmp_path), start)[0]["error"]
