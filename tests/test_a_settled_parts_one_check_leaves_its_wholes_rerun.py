"""A re-admission of a whole by its decomposer can retire ONE check of a settled mapped part from the whole's re-run: the
`unmap` entry naming that check (`{criterion_name, child_id, check, reason}`, the id as the part's `probe_ids` spell it).
Unmapping the pair took every check of the part off and consumed it (§12.14); retiring one keeps the pair, so the part
stays mapped, DONE and as reopenable as before, and its other checks keep running under the same criterion. The act is
the decomposer's (§11.5), recorded with its reason and signer and carried by every PASS over the whole as a check no
longer run (Thm 11). Refused, naming why, for a check the part does not pin, a part not settled, a caller who is not the
whole's decomposer, or no reason (§12.16 (ii)).

CONTROLS: drop `without` from `validation.parts_procedure` → the first test is red; drop `retired_checks` from
`validation.checks_no_longer_run` → the record test; drop the settlement condition from `validation.retired` → the
re-settlement test; drop `settled_retired`'s refusals → the refusal tests.

Most settled parts sit under wholes already DONE, so the act is usually made higher up: the nearest live ancestor's
decomposer retires a nested check through its settled child, named as that ancestor's `get_task` lists it under
`part_probes` (`root/root.a/a#…`)."""
from gfso import tools as T
from gfso import tools_llm as TL
from gfso.core.types import AgentId, Signal, SignalData, State, TaskId
from gfso.engine.closures import closure_of
from tests.support import BREAKS, REGISTER, criterion, derivations, make_engine
from tests.test_a_settled_part_is_unmapped_by_its_decomposer import (ROOT, A, ISSUER, _alices_whole, _cited, _kid,
                                                                     _pins, _settled, _verdict_on_the_whole)

WHY = "the lexer's corpus check moved to the whole's own pin"


def _two_checks():
    """root.a's criterion `a`, pinning two checks."""
    return {"name": "a", "description": "a description",
            "check": [{"behaviour": f"{n} holds", "command": f"check {n}", "expect": "it holds", "mutation": BREAKS}
                      for n in ("a", "a2")]}


def _whole(settle=True):
    """alice's root over g; carol's root.a covering g with one criterion of two checks, settled."""
    e = make_engine(validate_signals=True, state_timeout=0)
    e.start()
    _alices_whole(e, [criterion("g")])
    kid = {**_kid("root.a", ["g"]), "spec": {"description": "root.a", "criteria": [_two_checks()]}}
    _split(e, kid)
    if settle:
        _settled(e, "root.a")
    return e


def _split(e, *kids, agent="alice", parent="root", **kw):
    """alice's act on the root's split (or `agent`'s on `parent`'s); its kids' pins shown without the work."""
    out = TL.TOOLS["decompose"](e, parent_id=parent, agent=agent, accepted_risks=REGISTER, children=list(kids),
                                derivations=[*derivations("a"), {**derivations("a")[0], "probe": "check a2"}], **kw)
    e.wait_idle()
    return out


def _id(e, command):
    """The part's own id of its check `command`, as `get_task` shows it."""
    return {p["command"]: i for c in T.get_task(e, "root.a")["criteria"] for p, i in zip(c["check"], c["probe_ids"])}[command]


def _retire(e, check, *, why=WHY, agent="alice", criterion="g"):
    """alice's re-admission retiring root.a's `check` from g, naming no child."""
    return _split(e, unmap=[{"criterion_name": criterion, "child_id": "root.a", "check": check, "reason": why}],
                  agent=agent)


def _signal(e, sig, by, **kw):
    out = e.send_signal(SignalData(signal=sig, task_id=A, source=AgentId(by), **kw))
    e.wait_idle()
    assert out is None or not out.rejected, out


def _refused(out, *words):
    assert isinstance(out, dict) and (out.get("refused") or out.get("error")), out
    assert all(w in str(out) for w in words), out


def test_one_retired_check_leaves_the_wholes_procedure_and_the_part_stays_mapped_done_and_reopenable():
    e = _whole()
    a2 = _id(e, "check a2")
    assert _pins(e) == {"check a", "check a2"}, "the part's two checks are not both run over its whole to begin with"
    a = e.graph.get_task(A)
    was = (e.graph.is_consumed(a), e.reopen_refusal(A))
    out = _retire(e, a2)
    assert not (isinstance(out, dict) and out.get("error")), out
    assert _pins(e) == {"check a"}, "the retired check still runs over the whole, or the other one stopped"
    a = e.graph.get_task(A)
    assert a.state == State.DONE and (e.graph.is_consumed(a), e.reopen_refusal(A)) == was
    assert ("g", "root.a") in {(m.criterion_name, str(m.child_id)) for m in e.graph.get_task(ROOT).criterion_mappings}
    e.stop()


def test_the_retirement_is_recorded_signed_and_carried_by_every_pass_over_the_whole():
    e = _whole()
    _retire(e, _id(e, "check a2"))
    (row,) = T.get_verdict(e, "root")["checks_no_longer_run"]
    assert row["source"] == "retire" and row["command"] == "check a2" and row["why"] == WHY, row
    assert row["decided_by"] == "alice" and row["at"] and row["part"] == "root.a" and row["criterion"] == "g", row
    assert row["check"] == f"root.a/{_id(e, 'check a2')}" and "retired" in row["says"] and WHY in row["says"], row
    assert T.get_verdict(e, "goal")["checks_no_longer_run"] == [row], "a PASS above the whole does not carry it"
    assert e.claim_drift(ROOT)["checks_no_longer_run"] == [row]
    # …the whole's PASS, its run citing the part's check still demanded and not the retired one
    _verdict_on_the_whole(e, "PASS", [{"criterion": "g", "verdict": "pass", "evidence": "ran",
                                       "probe": [_cited(f"root.a/{_id(e, 'check a')}", True)]}])
    assert T.get_verdict(e, "root")["checks_no_longer_run"] == [row]
    _settled(e, "root")
    assert closure_of(e, ROOT)["checked_by"]["checks_no_longer_run"] == [row]
    e.stop()


def test_a_check_the_part_does_not_pin_is_refused_naming_its_checks():
    e = _whole()
    _refused(_retire(e, "a#00000000"), "pins no such check", _id(e, "check a2"))
    assert _pins(e) == {"check a", "check a2"} and e.checks_no_longer_run(ROOT) == []
    e.stop()


def test_a_part_not_settled_is_refused():
    e = _whole(settle=False)
    _refused(_retire(e, _id(e, "check a2")), "not settled")
    assert e.checks_no_longer_run(ROOT) == []
    e.stop()


def test_a_caller_not_the_wholes_decomposer_is_refused():
    e = _whole()
    _refused(_retire(e, _id(e, "check a2"), agent="mallory"), "alice")
    assert _pins(e) == {"check a", "check a2"} and e.checks_no_longer_run(ROOT) == []
    e.stop()


def test_a_retirement_with_no_reason_is_refused():
    e = _whole()
    _refused(_retire(e, _id(e, "check a2"), why=""), "reason")
    assert _pins(e) == {"check a", "check a2"}
    e.stop()


def test_a_retirement_lapses_once_the_part_is_reopened_and_settled_again():
    e = _whole()
    _retire(e, _id(e, "check a2"))
    assert _pins(e) == {"check a"}
    T.reopen(e, "root.a", agent="alice")
    e.wait_idle()
    _signal(e, Signal.ACCEPT, "carol")
    _signal(e, Signal.DELIVER, "carol", result="the part again")
    ran = [{"id": _id(e, c), "behaviour": f"{c[6:]} holds", "command": c, "expect": "it holds", "held": True}
           for c in ("check a", "check a2")]
    e.record_exec_verdict(A, "PASS", [], "validator", per_criterion=[{"criterion": "a", "verdict": "pass",
                                                                       "evidence": "ran", "probe": ran}])
    _signal(e, Signal.PASS, "alice")
    assert e.graph.get_task(A).state == State.DONE
    assert _pins(e) == {"check a", "check a2"}, "a retirement made over the earlier settlement holds the new one"
    assert e.checks_no_longer_run(ROOT) == []
    e.stop()


def test_the_nearest_live_ancestors_decomposer_retires_a_nested_check_through_its_settled_child():
    e = _whole()
    _settled(e, "root")
    goal = TaskId("goal")
    ids = lambda: {i for c in T.get_task(e, "goal")["criteria"] for i in c.get("part_probes", ())}
    nested = f"root/root.a/{_id(e, 'check a2')}"
    before = ids()
    assert nested in before and f"root/root.a/{_id(e, 'check a')}" in before, before
    out = _split(e, parent="goal", agent=ISSUER,
                 unmap=[{"criterion_name": "top", "child_id": "root", "check": nested, "reason": WHY}])
    assert not (isinstance(out, dict) and out.get("error")), out
    assert ids() == before - {nested}, "the ancestor's procedure lost more, or other, than the probe named"
    assert _pins(e) == {"check a", "check a2"}, "the whole's own procedure moved under its ancestor's act"
    (row,) = e.checks_no_longer_run(goal)
    assert row["node"] == "goal" and row["part"] == "root" and row["decided_by"] == ISSUER and row["check"] == nested, row
    e.stop()


def test_a_pair_the_split_does_not_map_is_refused():
    e = _whole()
    _refused(_retire(e, _id(e, "check a2"), criterion="nope"), "does not map root.a to nope")
    assert _pins(e) == {"check a", "check a2"} and e.checks_no_longer_run(ROOT) == []
    e.stop()
