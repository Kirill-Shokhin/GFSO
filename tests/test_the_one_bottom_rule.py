"""The one ⊥ rule, row by row (§12.2: ⊥ is no event of the machine; the bound ends VALIDATING's wait).

| outcome of the validator's call | the system does |
| not started (limit, place down, refused before running) | waits for the stop's end, then asks; counts nothing |
| started, no value (cut, unparsed, refused, undecided)   | ONE re-ask on the same delivery, told why |
| a second no value                                       | ⊥ recorded: no further ask, from any door |
| an answer with a fail entry                             | FAIL recorded |
| an answer, every entry pass                             | PASS recorded |
| only `not_decidable` / a check past its whole bound     | ⊥ recorded at once, no re-ask |

One predicate decides the three moves (`validate.after_no_verdict`); the dispatcher routes on its word alone.

CONTROLS: `>= 2` → `>= 3` in `after_no_verdict` — the second-no-value row goes red; drop the `NOT_ASKED_AGAIN` read
there — the at-once row does; `ASK_AGAIN if started and rec` → `ASK_AGAIN` — the not-started row does.
"""
from __future__ import annotations

import pytest

import gfso.tools as T
import gfso.validate as VAL
from gfso.core.protocol.invariants import PAST_BOUND, red_set
from gfso.core.types import TaskId, Verdict
from gfso.delegate import Dispatcher
from gfso.packets import validator_packet
from tests.support import criterion, make_engine


def _node():
    e = make_engine(check_interval=10_000)
    e.start()
    T.create_task(e, "n", {"description": "leaf", "criteria": [criterion(c, c.upper()) for c in "ab"]},
                  assignee="worker")
    T.signal(e, "n", "ACCEPT", "worker")
    T.signal(e, "n", "DELIVER", "worker", result="did it")
    return e


def _entry(name, word, evidence="it holds", **marks):
    return {"criterion": name, "verdict": word, "evidence": evidence, "behaviours": ["holds"],
            "probe": [{"behaviour": "holds", "command": f"check {name}", "expect": "it holds"}], "divergences": [],
            **marks}


def _record(e, *entries):
    """The record of one answer, kept as `validate._record_node` keeps a refused one; the recorded verdict or None."""
    failed = red_set(list(entries), ["a", "b"])        # …the engine's AND, as `validate._record_node` computes it
    try:
        return e.record_exec_verdict("n", "FAIL" if failed else "PASS", failed, "val-1", require_probe=True,
                                     per_criterion=list(entries))["verdict"]
    except ValueError as bottom:
        e.record_rejected_report(TaskId("n"), str(bottom), list(entries))
        return None


_UNDECIDED = (_entry("a", "pass"), _entry("b", "undecidable", "nothing observed decides it"))


def test_not_started_waits_and_counts_nothing():
    e = _node()
    assert VAL.after_no_verdict(e, "n", False) == VAL.NOT_STARTED
    assert VAL.after_no_verdict(e, "n", True) == VAL.NOT_STARTED       # …a run that kept no ⊥ is not a re-ask
    assert _record(e, *_UNDECIDED) is None
    assert VAL.after_no_verdict(e, "n", False) == VAL.NOT_STARTED and e.refusals_on_this_delivery(TaskId("n")) == 1
    e.stop()


def test_a_first_no_value_takes_the_one_re_ask_told_why():
    e = _node()
    assert _record(e, *_UNDECIDED) is None
    assert VAL.after_no_verdict(e, "n", True) == VAL.ASK_AGAIN
    packet = validator_packet(e, e.graph.get_task(TaskId("n")), "did it", None)
    assert "The last report on this delivery was not admitted:" in packet and "'b'" in packet, packet
    e.stop()


def test_a_second_no_value_is_recorded_and_no_door_asks_again(tmp_path):
    e = _node()
    _record(e, *_UNDECIDED), _record(e, *_UNDECIDED)
    assert VAL.after_no_verdict(e, "n", True) == VAL.BOTTOM
    ran = []
    llm = type("L", (), {"calls": [], "last_tool_calls": {}, "on_tick": None, "stage_hint": "",
                         "run_agent": lambda self, *a, **k: ran.append(1) or ""})()
    (tmp_path / "f").write_text("x")
    out = VAL.validate_result(e, "n", _llm=llm, workdir=str(tmp_path), deliverable="did it")
    assert out["verdict"] is None and not ran and "edit_criteria" in out["error"], out
    e.stop()


def test_an_answer_with_a_fail_is_recorded_fail():
    e = _node()
    assert _record(e, _entry("a", "pass"), _entry("b", "fail", "it printed 3, not 2")) == Verdict.FAIL
    e.stop()


def test_an_answer_all_pass_is_recorded_pass():
    e = _node()
    assert _record(e, _entry("a", "pass"), _entry("b", "pass")) == Verdict.PASS
    e.stop()


@pytest.mark.parametrize("spent", [
    _entry("b", "not_decidable", "'feels fast' names nothing to observe"),
    _entry("b", "undecidable", "the system's run of b#1 did not finish", **{PAST_BOUND: ["b#1"], "past_bound_whole": True}),
], ids=["not_decidable", "past_its_whole_bound"])
def test_a_bottom_no_re_ask_changes_is_recorded_at_once(spent):
    e = _node()
    assert _record(e, _entry("a", "pass"), spent) is None
    assert e.refusals_on_this_delivery(TaskId("n")) == 1 and VAL.after_no_verdict(e, "n", True) == VAL.BOTTOM
    e.stop()


class _Routes:
    """What the dispatcher's one route reaches, per word."""
    def __init__(self):
        self.did, self._seen, self._engine = [], {"k"}, type("E", (), {"emit_info": lambda s, *a: None})()
        self._dirty = type("D", (), {"set": lambda s: None})()

    def _wait_out_limit(self, *a):
        self.did.append("wait")

    def _wait_for_the_issuer(self, *a):
        self.did.append("recorded")


@pytest.mark.parametrize("word,move", [(VAL.NOT_STARTED, "wait"), (VAL.ASK_AGAIN, "re-ask"), (VAL.BOTTOM, "recorded")])
def test_the_dispatcher_routes_on_the_rules_word_alone(word, move):
    r = _Routes()
    Dispatcher._after_no_verdict(r, "n", "k", word, "the validator's")
    assert (r.did or ["re-ask" if "k" not in r._seen else "?"]) == [move]
