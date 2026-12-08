"""A pinned check run on an interpreter the installation never declared — the `python` on the PATH of the console that
raised the server — that says it has no module the command runs (`python -m pytest` → «No module named pytest») did
not run as its pin defines it: the environment a check runs in is part of its definition, and `python` in a pin is the
installation's. Its criterion is ⊥ (§2.3: not decided is V = ⊥, never a value; Inv-2, §12.8), as a bare name the shell
did not find already was, and the same tree is validated again — the one re-ask, and past the recorded ⊥ its issuer's
re-ASSIGN keeping the contract, after which the executor re-delivers it unchanged (no FAIL stands on it to refuse it).
No act rules over the check. Measured 2026-11-26: a validator's python came from the console that raised the server, and a
delivery green on its own run was FAILed by «No module named pytest», the tree then locked against re-delivery. On the
declared interpreter the same line is an observation: decided as observed, for pytest and the work's own module alike.

CONTROL: drop the `runner_absent` line of `accounting.the_systems_run` — the reading tests and the end-to-end test go
red (the row is PRINTED: the validator's PASS stands on an unrun check, and its FAIL locks the tree). `runner_absent`
without its `UNDECLARED` condition — the declared-interpreter test goes red (an observed lack read ⊥); back to «No
module named <top>» anywhere — the traceback test does; `_on_the_same_lack` dropped — the two tests of a validator
FAILing on that lack do (its FAIL stands over the ⊥).
"""
from __future__ import annotations

import sys

import pytest

from gfso import config, tools as T
from gfso.adapters.execution import LocalExecution
from gfso.core.protocol.accounting import (DECIDED, UNDECLARED, the_systems_run, undecided_why,
                                           with_engine_observations)
from gfso.observe import run_checks
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import Criteria, Probe, State, TaskId
import gfso.validate as VAL
from tests.support import REGISTER, committed
from tests.test_the_system_runs_an_exact_check_itself import _Says
from tests.test_validate_result import _eng, _fenced

TOOL = "gfsovalidatortool"
CMD = f"python -m {TOOL} -q"
ABSENT = {"rc": 1, "printed": f"C:\\envs\\lancet\\python.exe: No module named {TOOL}", "out": "", "matched": False,
          UNDECLARED: True}


@pytest.mark.parametrize("exact", [False, True])
def test_an_unrun_check_for_a_cause_outside_the_work_leaves_its_criterion_undecided(exact):
    c = Criteria("c", "the suite passes", check=(Probe("the suite", CMD, "0 failed", exact=exact),))
    pid = probe_id("c", c.check[0])
    assert the_systems_run(c.check[0], ABSENT) is None and TOOL in (why := undecided_why(ABSENT, CMD))
    assert "never declared" in why and config.VALIDATOR_PYTHON in why and "gfso setup" in why, why
    said = [{"criterion": "c", "verdict": "pass", "evidence": "it is green", "probe": [{"id": pid, "held": True}]}]
    (got,) = with_engine_observations(said, [c], None, {pid: ABSENT})
    assert got["verdict"] == "undecidable" and "not of the work" in got["evidence"], got


def test_an_unrun_check_outside_names_only_the_module_its_command_runs():
    """A module the delivery's own code imports and lacks is printed by a run that started: what it shows is read."""
    p = Probe("the suite", CMD, "0 failed")
    assert the_systems_run(p, {**ABSENT, "printed": "E   ModuleNotFoundError: No module named 'yaml'"}) is not None
    assert the_systems_run(Probe("t", "pytest -q -m slow", "0 failed"),
                           {**ABSENT, "printed": "No module named slow"}) is not None     # …a marker, not a program
    for cmd in ("python3 -u -m gfsovalidatortool", "py -3 -m gfsovalidatortool", "cd x && /usr/bin/python -m gfsovalidatortool.cli",
                "python -X utf8 -m gfsovalidatortool", "python -W ignore -m gfsovalidatortool"):
        assert the_systems_run(Probe("t", cmd, "0 failed"), ABSENT) is None, cmd


def test_an_unrun_check_outside_is_read_from_the_interpreter_s_own_line_never_a_traceback():
    """The delivery's own package run by `-m` failing its own import names that package too — in a traceback, or in the
    line the interpreter says it could not find the module's specification by: the work's failure, read (critic,
    measured)."""
    p = Probe("the cli", "python -m mypkg.cli", "ok")
    for said in ("Traceback (most recent call last):\n    import mypkg.helpers\n"
                 "ModuleNotFoundError: No module named 'mypkg.helpers'",
                 "/usr/bin/python3: Error while finding module specification for 'mypkg.cli' "
                 "(ModuleNotFoundError: No module named 'mypkg.helpers')"):
        assert the_systems_run(p, {**ABSENT, "printed": said}) is not None, said
    for said in (r"C:\Program Files\py\python.exe: No module named mypkg.cli",
                 "/usr/bin/python3: Error while finding module specification for 'mypkg.cli' "
                 "(ModuleNotFoundError: No module named 'mypkg')"):
        assert the_systems_run(p, {**ABSENT, "printed": said}) is None, said


def test_on_the_declared_interpreter_a_module_it_cannot_find_is_observed_and_decided(tmp_path, monkeypatch):
    """The check ran as defined: a delivery that never made the module its pin runs — or made it where `-m` does not
    reach it — FAILs on it (critic, measured: `wcmod` never created read ⊥)."""
    monkeypatch.setenv(config.VALIDATOR_PYTHON, sys.executable)
    (tree := tmp_path / "tree").mkdir()
    c = Criteria("c", "it counts words", check=(Probe("counts", "python -m wcmod", "3", exact=True),))
    ((_, o),) = run_checks(LocalExecution(), [("k", c, c.check[0])], str(tree), str(tree), 60)
    assert "No module named wcmod" in o["printed"] and the_systems_run(c.check[0], o) == DECIDED, o


class _Reads(_Says):
    """A validator that answers as its packet hands it the pin: undecided where it is told the system's run decided
    nothing; FAIL on what that run printed where it is handed «No module named …» to decide from (the measured validator);
    else PASS as `_Says`."""
    obeys = True

    def run_agent(self, system, user, allowed_tools, cwd=None, timeout=None):
        if "NOT DECIDED by the system's run" not in user and "No module named" not in user:
            return super().run_agent(system, user, allowed_tools, cwd, timeout)
        self.calls.append({"duration_ms": 1, "input_tokens": 1, "output_tokens": 1})
        undecided = self.obeys and "NOT DECIDED by the system's run" in user
        seen = f"No module named {TOOL}"
        return _fenced({"per_criterion": [
            {"criterion": "c", "divergences": [] if undecided else [seen],
             **({"verdict": "undecidable", "evidence": "the system says its run of the suite decided nothing",
                 "observations": []} if undecided else
                {"verdict": "fail", "evidence": f"the suite does not run: {seen}",
                 "observations": [{"behaviour": "the suite", "command": CMD, "printed": seen}]})}]})


class _Ignores(_Reads):
    """A validator that FAILs on the missing module whatever its packet says of the system's run."""
    obeys = False


def _validate(e, place, validator=_Reads):
    return VAL.validate_result(e, "n", _llm=validator(CMD, "0 failed"), workdir=str(place))


def test_a_validator_s_fail_resting_on_the_same_lack_does_not_decide_over_it():
    """Its FAIL stood over the ⊥ with a note appended: the incident's validator, read as the work's FAIL (critic,
    measured). A FAIL on other evidence still stands."""
    c = Criteria("c", "the suite passes", check=(Probe("the suite", CMD, "0 failed"),))
    pid = probe_id("c", c.check[0])
    for evidence, verdict in ((f"ran {CMD}: No module named {TOOL}", "undecidable"),
                              (f"ran {CMD}: No module named '{TOOL}'", "undecidable"),
                              ("the README says it counts bytes, not words", "fail")):
        said = [{"criterion": "c", "verdict": "fail", "evidence": evidence}]
        (got,) = with_engine_observations(said, [c], None, {pid: ABSENT})
        assert got["verdict"] == verdict, got


def _delivered(tmp_path, monkeypatch):
    """A node `n` delivered, its pin run on no declared interpreter (the incident), the validator's tool absent."""
    place = tmp_path / ".gfso-nodes-p" / "n"
    place.mkdir(parents=True)
    (place / "work.txt").write_text("the work\n")
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.delenv(config.VALIDATOR_PYTHON, raising=False)
    e = _eng()
    # …alice's own part of the goal the person set her (internal, §10.3): a goal of her own would be his to accept
    T.create_task(e, "goal", {"description": "the goal", "criteria": [{"name": "g", "description": "the goal holds",
                                                                      "check": [{"behaviour": "the suite", "command": CMD,
                                                                                 "expect": "0 failed"}]}]}, "alice")
    T.signal(e, "goal", "ACCEPT", "alice")
    T.decompose(e, "goal", [{"task_id": "n", "assignee": "alice", "covers": ["g"], "spec": {
        "description": "the work", "criteria": [{"name": "c", "description": "its suite passes", "check": [
            {"behaviour": "the suite", "command": CMD, "expect": "0 failed"}]}]}}], accepted_risks=REGISTER, agent="alice")
    T.signal(e, "n", "ACCEPT", "alice")
    T.signal(e, "n", "DELIVER", "alice", result="work.txt", _recorded=committed(place))
    return e, place


def test_a_validator_failing_on_the_lack_its_packet_said_decided_nothing_leaves_it_undecided_end_to_end(
        tmp_path, monkeypatch):
    e, place = _delivered(tmp_path, monkeypatch)
    try:
        out = _validate(e, place, _Ignores)
        assert out["verdict"] is None, out
        (entry,) = e.refused_report_for_this_delivery(TaskId("n"))["per_criterion"]
        assert entry["verdict"] == "undecidable", entry
    finally:
        e.stop()


def test_an_unrun_check_outside_the_work_is_validated_again_on_the_same_tree_end_to_end(tmp_path, monkeypatch):
    e, place = _delivered(tmp_path, monkeypatch)
    try:
        tree = committed(place)
        # …the validator's interpreter has no such module: undecided, never FAIL — and asked once again on the same tree
        for n in (1, 2):
            out = _validate(e, place)
            assert out["verdict"] is None and out["refusals_on_this_node"] == n, out
            (entry,) = e.refused_report_for_this_delivery(TaskId("n"))["per_criterion"]
            assert entry["verdict"] == "undecidable" and f"no module '{TOOL}'" in entry["evidence"], entry
            assert e.graph.get_state(TaskId("n")) == State.VALIDATING
        assert VAL.after_no_verdict(e, "n", False) == VAL.BOTTOM
        assert "not validating n again" in _validate(e, place)["error"]
        # …the ⊥ recorded: its issuer re-presents the contract unchanged, the executor re-delivers the SAME tree
        T.reassign(e, "n", "alice", reason="other")
        T.signal(e, "n", "ACCEPT", "alice")
        assert committed(place)[0] == tree[0]
        r = T.signal(e, "n", "DELIVER", "alice", result="work.txt", _recorded=committed(place))
        assert r["state"] == "VALIDATING", r
        # …where it runs now has the module (the installation's declared interpreter): validated, PASS
        (tool := tmp_path / "tool").mkdir()
        (tool / f"{TOOL}.py").write_text("print('3 passed, 0 failed')\n")
        monkeypatch.setenv("PYTHONPATH", str(tool))
        monkeypatch.setenv(config.VALIDATOR_PYTHON, sys.executable)
        out = _validate(e, place)
        assert out["verdict"] == "PASS", out
    finally:
        e.stop()
