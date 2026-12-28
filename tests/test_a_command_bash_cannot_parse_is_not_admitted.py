"""A check pinned as a `command` whose text bash cannot parse is not admitted — by every reader of the admission's one
ladder: an ASSIGN, a revision, an accepted dispute's new contract, the form a page checks before sending, and CHECK
`A1:procedure` over a contract in force. The field filled says who performs a check, and a `command` is what the system
runs, whoever is appointed to check.

Measured on a live graph: a meeting's node pinned `прочитать запись итогов созвона (фоллоуап PM)` as a command; the
admission took it, the validator ran it, bash refused its text and the held meeting's delivery FAILED. A pin no delivery
can pass is a form defect (item (1), §20.10). The refusal names the requirement, and its lift is the sender's own
truthful move — the words moved to `procedure` (§12.16 (ii)). Only bash's own parse is read: a command bash reads is
admitted, a program no place holds yet included — the work may put it there. Words bash parses (`read the call notes`)
are not caught here: they run.

CONTROL: drop the `unparsed_commands` rung of `procedure.admission_defects` — every refusal test goes red; drop the
ladder's call at `loop._validate_effects` — the accepted dispute's test does."""
from __future__ import annotations

import dataclasses
import subprocess
import sys
from pathlib import Path

import pytest

from gfso import tools as T
from gfso.adapters import children
from gfso.adapters.execution import LocalExecution
from gfso.core.protocol import bash_grammar
from gfso.core.handlers.structural import check_procedure
from gfso.core.types import AgentId, Criteria, Probe, Signal, SignalData, State, TaskId
from tests.test_a_dispute_against_oneself_is_its_holders import _root
from tests.test_an_auto_roots_dispute_is_the_systems import _challenged
from tests.engines import _engine

UNPARSED = "прочитать запись итогов созвона (фоллоуап PM)"
BEHAVIOUR = "созвон прошёл, его итог записан"
#: the criterion `g` pinning it, as a contract carries it
PINNED = (Criteria("g", "G holds", check=(Probe(BEHAVIOUR, UNPARSED, "передача"),)),)

pytestmark = pytest.mark.skipif(LocalExecution().shell() is None, reason="no bash on this host to read a text")


@pytest.fixture
def engine():
    e = _engine()
    yield e
    e.stop()


def _contract(check: dict) -> dict:
    return {"description": "the call with the clinic", "criteria": [
        {"name": "wall_call", "description": "the call held, its outcome written", "check": [check]}]}


def _created(engine, tid: str, check: dict) -> dict:
    return T.create_task(engine, tid, _contract(check), assignee="user")


def test_a_command_bash_cannot_parse_is_refused_and_names_its_lift(engine):
    got = _created(engine, "call", {"behaviour": BEHAVIOUR, "command": UNPARSED, "expect": "передача, замечания"})
    assert T.is_refusal(got), got
    said = str(got.get("error"))
    assert "wall_call" in said and "bash cannot parse" in said and "`procedure`" in said, said
    assert engine.graph.get_task(TaskId("call")) is None


def test_the_same_words_as_a_procedure_are_admitted(engine):
    got = _created(engine, "call", {"behaviour": BEHAVIOUR, "procedure": UNPARSED + ": передача, замечания записаны"})
    assert not T.is_refusal(got), got


@pytest.mark.parametrize("command", ["pytest -q tests/", "the-delivered-cli --check report.pdf",
                                     "set -o pipefail; grep -c x f | head -1"])
def test_a_command_bash_reads_is_admitted_whatever_program_it_names(engine, command):
    assert not T.is_refusal(got := _created(engine, "t", {"behaviour": "it runs", "command": command})), got


def test_a_revision_installing_such_a_command_is_refused_as_the_first_contract_is(engine):
    assert not T.is_refusal(_created(engine, "call", {"behaviour": BEHAVIOUR, "procedure": UNPARSED}))
    with pytest.raises(ValueError, match="bash cannot parse"):
        T.revise(engine, "call", _contract({"behaviour": BEHAVIOUR, "command": UNPARSED}), agent="user",
                 reason="spec_defect")
    assert engine.graph.get_task(TaskId("call")).spec.criteria[0].check[0].in_words


def test_an_accepted_disputes_new_contract_carrying_one_is_refused_on_the_log(engine):
    """ACCEPT_CHALLENGE installs a packet as ASSIGN does (§12.16): its one guard is the loop's, where every installed
    packet lands."""
    _root(engine)
    _challenged(engine, "root")
    t = engine.graph.get_task(TaskId("root"))
    entry = engine.send_signal_sync(SignalData(signal=Signal.ACCEPT_CHALLENGE, task_id=TaskId("root"),
                                               source=AgentId("user"),
                                               new_spec=dataclasses.replace(t.spec, criteria=PINNED)))
    assert entry is not None and entry.rejected and "bash cannot parse" in (entry.error or ""), entry
    assert engine.graph.get_state(TaskId("root")) == State.CHALLENGED


def test_the_form_a_page_checks_and_the_check_over_a_contract_in_force_read_the_same_bar(engine):
    assert any("bash cannot parse" in d for d in T.admission_of(_contract({"behaviour": BEHAVIOUR, "command": UNPARSED})))
    _root(engine)
    t = engine.graph.get_task(TaskId("root"))
    got = check_procedure(dataclasses.replace(t, spec=dataclasses.replace(t.spec, criteria=PINNED)))
    assert not got.passed and "bash cannot parse" in got.details, got


@pytest.mark.parametrize("entry", ["gfso.runtime", "gfso.tools_llm", "gfso.cli"])
def test_each_way_into_the_product_brings_the_read_of_a_text(entry):
    """The core starts no child: its read of a text is handed to it (`bash_grammar.run_here`), and unhanded it says
    nothing — every such command admitted. Read in an interpreter of its own, where nothing but `entry` hands it.
    CONTROL: drop the assignment in `adapters/execution.py` and it is red."""
    r = subprocess.run([sys.executable, "-c", f"import {entry}\nfrom gfso.core.protocol.bash_grammar import bash_refuses\n"
                        "print(bash_refuses('echo (a b)') is not None, bash_refuses('echo a') is None)"],
                       capture_output=True, text=True, timeout=60, cwd=Path(__file__).parents[1])
    assert r.stdout.split() == ["True", "True"], r


def test_a_text_read_while_nothing_reads_is_read_again_once_something_does(monkeypatch):
    """CONTROL: keep the undecided answer too (the cache on `bash_refuses` itself) and it is red."""
    text = "echo (read twice)"
    monkeypatch.setattr(bash_grammar, "run_here", None)
    assert bash_grammar.bash_refuses(text) is None
    monkeypatch.setattr(bash_grammar, "run_here", children.run)
    assert "syntax error" in bash_grammar.bash_refuses(text)
