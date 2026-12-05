"""A check in words is performed by an observation naming it — by its id, which the packet asks for, or else by its
behaviour exactly — that SAYS it held (`held: true`), on every path. Measured 2026-12-05: a validator performed every
pinned procedure, the suite passed, and the report was refused because it labelled its observations in its own words —
the id it could have given was dropped by the record. Then the critics over the fix: the system guessed «performed and
held» from a label or an id, so «B — not performed: no tool» under the id, or an exact label over a printed failure,
was credited under a pass. Performed and held is the observer's statement; absent, it is ⊥ (§2.3).

CONTROLS (each breaks its test): `as_recorded` dropping the id — the id test; dropping `held` — the measured test;
`performed` crediting an observation with no `held` — the absent and denial tests; no fallback from a `performs` naming
a command pin — the pin-performs test; the fallback from an `id` naming a command pin — the command-row test; ids with
case — the upper-case test; the veto dropped — the veto test; `PERFORMS` recorded as `id` — the command-pin test;
`_in_words` without the id or `held` — the packet test;
`_listed` iterating a flag — the flag test; the hand door's wording the validator's — the wording test; `_cites` by
exact id alone — the hand-door naming test; `as_recorded` keeping the validator's `held` as a probe's `held` — the
command-checks test; the refusal not reading a note-less entry — the note test; `_words_read` reading only what printed
something — the printed-nothing test."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import gfso.tools as T
from gfso.core.protocol.accounting import (SAID_HELD, as_recorded, part_credit, parts_not_shown_holding, parts_read, performed,
                                           refused_why, unaccounted_for, unrun_pinned, with_engine_observations)
from gfso.core.protocol.invariants import SYSTEM_RAN
from gfso.core.protocol.procedure import probe_id
from gfso.core.types import Criteria, Probe
from gfso.packets import _criteria_text
from tests.support import FakeSpec, make_engine
from tests.test_a_check_in_words import BEH, LABELLED, READ, _entry, _validated

PID = probe_id("c", READ)
OWN_WORDS = {"behaviour": "mutation 4: the table's rows not kept reddens the read", "command": "grep -c '|' table.md",
             "expect": "1"}
BARE = {k: v for k, v in LABELLED.items() if k != SAID_HELD}


def _c(*more):
    return Criteria("c", "d", check=(Probe.of(READ), *more))


def _refused(out, held=()) -> bool:
    """Refused: an observation saying it did not hold names it shown not holding, the criterion's FAIL to make."""
    return out["verdict"] is None and ("shown not holding" if held else "not performed") in str(out.get("verdict_defects"))


def test_its_own_words_with_its_id_and_held_perform_it(tmp_path, monkeypatch):
    out, _, _ = _validated(tmp_path, monkeypatch, [{**OWN_WORDS, "id": PID, "held": True}])
    assert out["verdict"] == "PASS", out


@pytest.mark.parametrize("obs", [
    {"behaviour": f"{BEH} — not performed: no tool", "command": "which valgrind", "expect": "which: no valgrind"},
    {"behaviour": "NOT PERFORMED", "command": "ls", "expect": "table.md"}])
@pytest.mark.parametrize("held", [{}, {"held": False}])
def test_its_id_without_held_true_performs_nothing(tmp_path, monkeypatch, obs, held):
    out, _, _ = _validated(tmp_path, monkeypatch, [{**obs, "id": PID, **held}])
    assert _refused(out, held), out


@pytest.mark.parametrize("held", [{}, {"held": False}])
def test_its_exact_behaviour_without_held_true_performs_nothing(tmp_path, monkeypatch, held):
    """…as the base credited an exact label whatever it printed."""
    out, _, _ = _validated(tmp_path, monkeypatch, [{**BARE, "expect": "0 rows: the table is empty", **held}])
    assert _refused(out, held), out


def test_its_own_words_with_no_id_perform_nothing(tmp_path, monkeypatch):
    out, _, _ = _validated(tmp_path, monkeypatch, [{**OWN_WORDS, "held": True}])
    assert _refused(out), out


def test_a_label_denying_it_under_held_true_is_credited_by_held():
    """A label saying «not performed» beside `held: true` is the validator contradicting itself in one field or the
    other: the record keeps its statement, `held`, and the contradiction stays visible to whoever reads the record."""
    assert unrun_pinned([_c()], [_entry("c", {**LABELLED, "behaviour": f"{BEH} — not performed", "id": PID})]) == {}


def test_a_validator_s_performs_naming_a_command_pin_falls_back_to_the_exact_behaviour():
    pin = Probe("greets", "echo hi", "hi")
    e = as_recorded({"criterion": "c", "verdict": "pass", "evidence": "read it", "divergences": [], "observations": [
        {"behaviour": BEH, "id": probe_id("c", pin), "command": "grep -c '|' table.md", "printed": "1", "held": True},
        {"behaviour": "greets", "id": probe_id("c", pin), "command": "echo hi", "printed": "hi"}]})
    assert unrun_pinned([_c(pin)], [e]) == {}


def test_a_command_pin_s_row_sharing_the_behaviour_s_words_performs_no_check_in_words_by_hand():
    pin = Probe(BEH, "echo hi", "hi")
    row = {"behaviour": BEH, "id": probe_id("c", pin), "command": "echo hi", "expect": "hi", "held": True,
           SYSTEM_RAN: True}
    assert unrun_pinned([_c(pin)], [_entry("c", row)], by_hand=True) == {"c": [PID]}


def test_an_id_naming_no_check_falls_back_to_the_exact_behaviour_and_the_id_is_read_without_case():
    assert unrun_pinned([_c()], [_entry("c", {**LABELLED, "id": "c#0000dead"})]) == {}
    assert unrun_pinned([_c()], [_entry("c", {**OWN_WORDS, SAID_HELD: True, "id": f"  {PID.upper()} "})]) == {}


def test_an_observation_naming_it_that_did_not_hold_vetoes_the_check():
    assert unrun_pinned([_c()], [_entry("c", LABELLED, {**OWN_WORDS, "id": PID, SAID_HELD: False})]) == {"c": [PID]}


def test_a_validator_s_id_on_its_own_command_accounts_for_no_command_pin():
    pin = Probe("greets", "echo hi", "hi")
    c = Criteria("c", "d", check=(pin,))
    e = as_recorded({"criterion": "c", "verdict": "pass", "evidence": "ran it", "divergences": [], "observations": [
        {"behaviour": "greets", "id": probe_id("c", pin), "command": "echo hello", "printed": "hello", "held": True}]})
    assert unrun_pinned([c], [e]) == {"c": [probe_id("c", pin)]}


def test_the_packet_asks_for_the_check_s_id_and_whether_it_held():
    crits = (_c(),)
    eng = SimpleNamespace(parts_procedure=lambda _: {})
    text = _criteria_text(eng, SimpleNamespace(id="n", spec=FakeSpec(criteria=crits)), crits)
    assert all(s in text for s in (f'`id: "{PID}"`', f"«{BEH}»", "`held: true` only if you performed it",
                                   "`held: false` only if you performed it and it did not hold",
                                   "one you could not perform has no `held`")), text


def _hand(observed: dict) -> dict:
    """`record_verdict` by hand over a delivered node whose one criterion carries the check in words."""
    e = make_engine(check_interval=10_000)
    e.start()
    try:
        T.create_task(e, "n", {"description": "a table of the prompt", "criteria": [
            {"name": "c", "description": "the table covers the prompt", "check": [READ]}]}, "alice")
        T.signal(e, "n", "ACCEPT", "alice")
        T.signal(e, "n", "DELIVER", "alice", result="table.md")
        return T.record_verdict(e, "n", "PASS", reviewer="bob", observed={"c": {"note": "read it: both there", **observed}})
    finally:
        e.stop()


def test_held_given_as_a_flag_at_the_hand_door_is_refused_naming_the_list_it_takes():
    out = _hand({"held": True})
    assert out.get("recorded") is False and "`held` is a list of the pinned checks' ids" in str(out), out


def test_the_hand_door_s_refusal_asks_for_the_id_under_held_and_the_validator_s_for_its_observation():
    out = _hand({"ran": [PID]})
    assert out.get("recorded") is False and "lists it under `held`" in str(out), out
    assert "a command and what it printed" not in str(out), out
    task = SimpleNamespace(spec=FakeSpec(criteria=(_c(),)))
    said = unaccounted_for(task, [_entry("c", BARE)], False, "v")["c"]
    assert "`held: true`, a command and what it printed" in said[0] and "under `held`" not in said[0], said


@pytest.mark.parametrize("named, recorded", [(PID.upper(), True), (f"  {BEH} ", True), (f"{BEH} mostly", False)])
def test_the_hand_door_names_a_check_in_words_as_the_validator_s_does(named, recorded):
    """By its id, case aside, or exactly its behaviour (`accounting.words_named`) — one rule at both doors."""
    out = _hand({"held": [named]})
    assert bool(out.get("recorded", True)) is recorded, out


def test_an_entry_listing_it_under_held_with_no_note_is_told_the_note_is_missing():
    """`performed` reads a hand record's `held` under an entry with evidence: the note is what such a record lacks."""
    out = _hand({"note": "", "held": [PID]})
    assert out.get("recorded") is False and "has no note" in str(out) and "no entry" not in str(out), out


def test_held_false_on_an_observation_that_printed_nothing_reads_shown_not_holding(tmp_path, monkeypatch):
    """The statement is the validator's, not its output's."""
    out, _, _ = _validated(tmp_path, monkeypatch, [{**OWN_WORDS, "id": PID, "held": False, "expect": ""},
                                                   {"behaviour": "the table", "command": "cat table.md", "expect": "| a"}])
    assert _refused(out, held=True), out


PARTS_OF = {exact: {"d": [Criteria("pc", "it greets", check=(Probe("greets", "echo hi", "hi", exact=exact),))]}
            for exact in (False, True)}
OWN = [Criteria("d", "the whole greets"), Criteria("u", "the whole is quiet")]


@pytest.mark.parametrize("exact", [False, True], ids=["loose", "exact"])
@pytest.mark.parametrize("ran", [True, False], ids=["system-held", "no-system-run"])
@pytest.mark.parametrize("printed", ["hi", "BYE"])
@pytest.mark.parametrize("held", [{"held": True}, {"held": False}, {}], ids=["held", "not-held", "unsaid"])
@pytest.mark.parametrize("verdict", ["pass", "fail"])
def test_a_validator_s_held_changes_nothing_a_part_s_command_check_reads(exact, ran, printed, held, verdict):
    """A validator's `held` is its statement on a check in words (`SAID_HELD`): over a part's COMMAND check every reader
    reads what it read before the statement was kept (main c63eff60, worked by hand): the system's held run credits it,
    else a passed criterion resting on it vouches for it, else under the failed one it is not shown holding."""
    parts, pid = PARTS_OF[exact], probe_id("pc", PARTS_OF[exact]["d"][0].check[0])
    e = as_recorded({"criterion": "d", "verdict": verdict, "evidence": "ran it", "divergences": [], "observations": [
        {"behaviour": "greets", "command": "echo hi", "printed": printed, **held}]})
    report = with_engine_observations([e], OWN, parts, {pid: {"matched": True, "out": "hi", "rc": 0}} if ran else None)
    credited = ran or verdict == "pass"
    assert (pid in part_credit(parts, report, own=OWN)[0]) is credited
    assert parts_read(parts, report, own=OWN) == {pid: "held" if credited else "failing"}
    assert parts_not_shown_holding(parts, report, own=OWN) == ({} if credited else {"d": ["pc"]})


SUM = Probe("the program prints the sum", "./sum 1 2", "3")
SUM_WORDS = Probe("the program prints the sum", "", "", procedure="read main.c: the sum is a + b")


def _pin_and_words():
    return [Criteria("c1", "it sums", check=(SUM,)), Criteria("c2", "it sums as written", check=(SUM_WORDS,))]


def test_a_pins_run_saying_it_did_not_hold_vetoes_no_check_in_words_sharing_its_behaviour():
    """A validator's FAIL of the pin, its own run of the pin's command saying `held: false`, speaks for the pin: the
    check in words of the same behaviour, performed and held, stays performed."""
    crits = _pin_and_words()
    fail = as_recorded({"criterion": "c1", "verdict": "fail", "evidence": "prints 12", "divergences": ["12"],
                        "observations": [{"behaviour": SUM.behaviour, "command": "./sum 1 2", "printed": "12",
                                          "held": False}]})
    ok = as_recorded({"criterion": "c2", "verdict": "pass", "evidence": "read it", "divergences": [], "observations": [
        {"behaviour": "read", "id": probe_id("c2", SUM_WORDS), "command": "grep -n '+' main.c",
         "printed": "3: return a+b;", "held": True}]})
    assert probe_id("c2", SUM_WORDS) in performed(crits, [fail, ok])


def test_the_issuer_reads_a_check_in_words_shown_not_holding_as_its_fail_not_as_unreached():
    crits = _pin_and_words()[1:]
    e = as_recorded({"criterion": "c2", "verdict": "pass", "evidence": "read it", "divergences": [], "observations": [
        {"behaviour": "read", "id": probe_id("c2", SUM_WORDS), "command": "grep -n '+' main.c",
         "printed": "3: return a.b", "held": False}]})
    why = " ".join(refused_why([e], crits))
    assert "shown not holding" in why and "not performed" not in why, why
