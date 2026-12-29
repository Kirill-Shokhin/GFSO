"""A validation report read against the pinned procedure: what it accounts for, what it owes, and what it leaves.

`procedure.py` says what the procedure IS — a probe's identity and digest, what a contract must pin to be admitted,
where inputs are laid, what a round's files are, how an output is read against `expect`. This module reads a REPORT
over it: a validator's entry as the record reads it (`as_recorded`), which pinned probes a report accounts for
(`unrun_pinned`, `coverage`), and what the system's own runs and the parts' checks add to it
(`with_engine_observations`, `part_credit`). Every question here starts from a report; nothing in `procedure.py` asks
one back.
"""
from __future__ import annotations

import re
from typing import Iterable, Mapping, Optional, Sequence

from gfso.config import VALIDATOR_PYTHON
from gfso.core.types import INPUTS_TOKEN, Criteria, Probe
from gfso.core.graph.model import is_its_executor
from gfso.core.protocol.invariants import (ON_NO_DELIVERY, OVER_A_PASS, PAST_BOUND, SYSTEM_HELD, SYSTEM_RAN, SYSTEM_UNDECIDED, VALIDATORS_WORD,
                                          UNDER_THE_DEFAULT, UNOBSERVED,
                                          coverage_said, emits_a_constant,
                                          good_probes, left_out, probe_held, probes_of, spoken_verdict, underprobed,
                                          unobserved_of)
from gfso.core.protocol.procedure import (PROBE_S, contains, inputs_token, pinned_probes, probe_id,
                                          lands, probe_key as _norm, procedure_digest, same_probe, tokenized)




def _reported_ids(name: str, probes: Sequence[Mapping], dirs: Iterable[tuple[str, object]] = ()) -> set[str]:
    """The probe ids a report accounts for under criterion `name`: the id a probe carries — the system's row of a pin
    it ran (`with_engine_observations`), a hand record's pin — and, for each probe, the id of the command it ran. One
    owner for the readers (pinned, coverage)."""
    out: set[str] = set()
    for p in probes:
        if (_id := str(p.get("id", "")).strip()):
            out.add(_id)
        # …AND BY THE COMMAND WHEN THE ID IS ABSENT. A report that ran the pinned command and
        # spelled no id has still run it; refusing it would teach the reader to paste ids
        # instead of commands, which is the fabrication this whole module exists against.
        out.add(probe_id(name, p))
        # …over this round's inputs directories too: a pinned probe is stored with its own as `{inputs}`, so the
        # command a validator ran over the directories laid down for it this round is matched in both forms
        # (`tokenized`).
        if dirs := tuple(dirs or ()):
            named = tokenized(str(p.get("command", "")), dirs)
            out.add(probe_id(name, {"command": named}))
            out.add(probe_id(name, {"command": re.sub(r"\{inputs:[^}]*\}", INPUTS_TOKEN, named)}))
    return out


def _read_report(per_criterion: Sequence[Mapping], dirs: Iterable[tuple[str, object]] = ()) -> tuple[dict, dict]:
    """({criterion: its spoken verdict}, {criterion: the probe ids it accounts for}) — what every demand reads."""
    verdicts: dict[str, str] = {}
    reported: dict[str, set[str]] = {}
    for e in per_criterion or ():
        name = _norm(e.get("criterion"))
        verdicts[name] = spoken_verdict(e.get("verdict"))
        reported.setdefault(name, set()).update(_reported_ids(name, probes_of(e), dirs))
    return verdicts, reported


def _every_check(criteria: Iterable[Criteria], parts: Mapping | None) -> list[tuple[str, Probe]]:
    """[(id, check)] of every check the node owes — its own and its parts'."""
    return [(probe_id(c.name, p), p) for cs in [criteria or (), *(parts or {}).values()] for c in cs for p in c.check or ()]


def words_copies(criteria: Iterable[Criteria], parts: Mapping | None = None) -> dict[str, list[str]]:
    """{id of a check in words: the ids of every copy of it the node owes, in the order owed — its own first}: a part's
    check restated at the whole (`same_probe`) is ONE check, shown once under the first id and owed as one, whichever
    copy an observation cites (as `part_credit` reads a command's copies)."""
    by: dict[tuple, list[str]] = {}
    for pid, p in _every_check(criteria, parts):
        if p.in_words and pid not in by.setdefault(same_probe(p), []):
            by[same_probe(p)].append(pid)
    return {pid: ids for ids in by.values() for pid in ids}


def words_named(criteria: Iterable[Criteria], parts: Mapping | None = None):
    """`names(ids, behaviour)` → the ids of every copy (`words_copies`) of the check in words an observation names — ONE
    rule for every door, the validator's (`performed`) and the hand record's (`record_reviewer_verdict`): by its id, case
    aside, else by exactly the behaviour ONE check in words states. An id that names a command pin (the first of `ids`:
    that pin's row, the system's or a hand record's) names no check in words sharing its words; any other id — mistyped,
    or a validator's `PERFORMS` naming a pin — falls back to the behaviour."""
    copies = words_copies(criteria, parts)
    # …keyed by a behaviour ONE check in words states: two that state the same one leave no word on which was performed
    said: dict[str, dict] = {}
    for pid, p in _every_check(criteria, parts):
        if pid in copies:
            said.setdefault(_norm(p.behaviour), {}).setdefault(same_probe(p), set()).add(pid)
    said = {b: next(iter(g.values())) for b, g in said.items() if len(g) == 1}
    words = {i.lower(): i for i in copies}
    pin_ids = {i.lower() for i, p in _every_check(criteria, parts) if _norm(p.command)}

    def _names(ids: Iterable, behaviour) -> set[str]:
        ids = [str(i or "").strip().lower() for i in ids]
        if w := next((words[i] for i in ids if i in words), None):
            return set(copies[w])
        if ids and ids[0] in pin_ids or not (b := _norm(behaviour)):
            return set()
        return {c for i in said.get(b, ()) for c in copies[i]}
    return _names


def performed(criteria: Iterable[Criteria], per_criterion: Sequence[Mapping], parts: Mapping | None = None,
              by_hand: bool = False) -> set[str]:
    """The ids of the checks in words — the node's own and its parts' — this report performed: those an observation
    names (`words_named`) AND says held, on every path — the validator's `held: true` (`SAID_HELD`), a hand record's
    (§10.2: the check is the evaluation whoever performs it; `record_verdict`'s `held`, under an entry with evidence). Performed and
    held is the observer's statement, never the system's guess from a label or an id: «B — not performed» under an id,
    or an exact label over a printed failure, was credited under a pass (critics over 086934d1, 71caa145). `held` absent
    is ⊥ (§2.3); one observation naming it `held: false` — whatever it printed: the statement is the observer's, not the
    output's — leaves it unperformed whatever the others say. A validator's observation names a check by the id the
    packet gives (`PERFORMS`), else by its behaviour exactly; held, it is a command of its own with what it printed, one
    that can come out false, and no run of any command pin of the node or its parts —
    a command pin sharing the behaviour's words, run by the system, decided the check in words with it once (outside
    critic over 6ab2a458). Performed, every copy is (`words_copies`)."""
    held, failed = _words_read(criteria, per_criterion, parts, by_hand)
    return held - failed


def _words_read(criteria: Iterable[Criteria], per_criterion: Sequence[Mapping], parts: Mapping | None,
                by_hand: bool) -> tuple[set[str], set[str]]:
    """(the checks in words an observation names and says held, those one names and says did not) — `performed`'s
    reading, the second kept for the readers of a check shown failing (`_part_reading`, `unaccounted_for`)."""
    pins = [(i, p) for i, p in _every_check(criteria, parts) if _norm(p.command)]
    names = words_named(criteria, parts)
    def _a_pin(q) -> bool:          # …the system's run, or the validator's run, of a command pin
        cmd = re.sub(r"\{inputs:[^}]*\}", INPUTS_TOKEN, str(q.get("command") or ""))
        return bool(q.get(SYSTEM_SAW) or q.get(SYSTEM_RAN)) or any(
            str(q.get("id", "")).strip() == i or _norm(cmd) == _norm(p.command) for i, p in pins)
    out: set[str] = set()
    failed: set[str] = set()
    for e in per_criterion or ():
        # …a person's lists are read as they stand, a FAIL's too; only a PASS he gives needs his reading written beside
        # what he lists held (a note), as a validator's needs what it printed
        noted = str(e.get("evidence") or "").strip() or spoken_verdict(e.get("verdict")) != "pass"
        shown = {id(q) for q in good_probes(e)}
        for q in probes_of(e):
            if not (ids := names((q.get("id"), q.get(PERFORMS)), q.get("behaviour"))):
                continue
            # …a pin's run, sharing a check in words' behaviour, speaks for the pin alone: it neither performs nor vetoes it
            if not by_hand and _a_pin(q):
                continue
            if (held := probe_held(q.get("held" if by_hand else SAID_HELD))) is False:
                failed |= ids
            elif held and (noted if by_hand else id(q) in shown and not emits_a_constant(str(q.get("command") or ""))):
                out |= ids
    return out, failed


def unrun_pinned(criteria: Sequence[Criteria], per_criterion: Sequence[Mapping],
                 dirs: Iterable[tuple[str, object]] = (), by_hand: bool = False,
                 parts: Mapping | None = None) -> dict[str, list[str]]:
    """{criterion: [pinned probe ids the report does not account for]} — over PASSED criteria only: a command run or
    cited, a reader's check performed (`performed`, its labels read beside the `parts` resting on the criterion).

    A criterion the report refutes is not asked to have run the rest of its procedure: a refutation
    is already the verdict, and demanding the full sweep before a FAIL may be spoken would buy
    silence, not coverage. A criterion left `undecidable` is likewise not a claim of execution.
    """
    verdicts, reported = _read_report(per_criterion, dirs)
    done = performed(criteria, per_criterion, parts, by_hand)
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        name = _norm(c.name)
        if verdicts.get(name) != "pass":
            continue
        missing = [pid for p in (c.check or ()) if (pid := probe_id(c.name, p)) and (
            pid not in done if p.in_words else _norm(p.command) and pid not in reported.get(name, set()))]
        if missing:
            out[c.name] = missing
    return out


def coverage(criteria: Sequence[Criteria], per_criterion: Sequence[Mapping],
             dirs: Iterable[tuple[str, object]] = (), by_hand: bool = False) -> dict:
    """What a verdict records about its own reach: the digest, the pinned count, and what was run
    BEYOND the pinned set — the honest half of "checked by P, behaviour outside P unchecked". `by_hand`: a reader's check
    cited with its recorder's words was performed (`performed`), and «never run» would be untrue."""
    pinned = pinned_probes(criteria)
    pinned_ids = {i["id"] for v in pinned.values() for i in v}
    extra = 0
    for e in per_criterion or ():
        name = _norm(e.get("criterion"))
        for p in probes_of(e):      # …a probe citing a check in words is that check's, by its id
            if not (_reported_ids(name, [p], dirs) & pinned_ids) and _norm(p.get("command", "")):
                extra += 1
    # …AND HOW MANY OF THEM THIS REPORT ACTUALLY ACCOUNTED FOR. `pinned_probes` is a property of
    # the CONTRACT; on its own it answers "how much procedure exists", never "how much was run" —
    # and it was being written identically on every door, including the one that records an
    # internal node's self-report, where nothing pinned runs at all (§10.3). A record that says
    # `pinned_probes: 2` over a closure that ran none is the false green this change exists to
    # remove, on the change's own surface. So the count of what RAN is stored beside it, computed
    # from the report, and the two can be compared by anyone reading the record.
    ran = 0
    done = performed(criteria, per_criterion, None, by_hand)
    for c in criteria or ():
        name = _norm(c.name)
        reported = set()
        for e in per_criterion or ():
            if _norm(e.get("criterion")) != name:
                continue
            reported |= _reported_ids(name, probes_of(e), dirs)
        ran += sum(1 for p in (c.check or ()) if (pid := probe_id(c.name, p)) and (
            pid in done if p.in_words else _norm(p.command) and pid in reported))
    return {"procedure_digest": procedure_digest(criteria),
            "pinned_probes": sum(len(v) for v in pinned.values()),
            "pinned_probes_run": ran,
            "criteria_with_procedure": sum(1 for v in pinned.values() if v),
            "criteria_total": len(pinned),
            "probes_beyond_the_procedure": extra}


#: on a probe the system marked `held: false` by running it itself, not by the report's word
SYSTEM_SAW = "system_saw"
#: on a validator's observation: the id of the check in words it says it performs (`as_recorded`, `performed`)
PERFORMS = "performs"
#: on a validator's observation: its `held`, its statement on the check in words it names — read by `performed` alone, never
#: a probe's `held`, which every command check's reader takes for the outcome of a run
SAID_HELD = "said_held"


def as_recorded(e: Mapping) -> dict:
    """A validator's entry (`validate._VALIDATOR_SCHEMA`) as the record reads it: each of its `observations` a probe
    labelled with the behaviour it observes, what it printed its `expect` — so a behaviour is observed by the
    observation keyed by it alone (`invariants.underprobed`), and one with no command or nothing printed is named and
    observed by nothing. The id an observation gives is kept as the check in words it performs (`PERFORMS`), never as
    a probe's `id`: read as one, a validator's own command under a command pin's id would account for that pin. Its
    `held` is kept as its statement (`SAID_HELD`), never as a probe's `held`: read as one, a validator's word overrode
    the system's own run of a command check and credited one by what it never printed."""
    obs = [o for o in e.get("observations") or () if isinstance(o, Mapping)]
    out = {k: e[k] for k in ("criterion", "verdict", "evidence", "divergences", UNOBSERVED) if k in e}
    out["behaviours"] = list(dict.fromkeys(b for o in obs if (b := str(o.get("behaviour") or "").strip())))
    out["probe"] = [{"behaviour": str(o.get("behaviour") or "").strip(), "command": str(o.get("command")),
                     "expect": str(o.get("printed") or "")}
                    | ({PERFORMS: i} if (i := str(o.get("id") or "").strip()) else {})
                    | ({SAID_HELD: o["held"]} if "held" in o else {})
                    for o in obs if str(o.get("command") or "").strip()]
    return out


#: …and whether every one of them had its WHOLE bound (no budget cutting it): then the same tree times out again, and
#: asking the validation again only pays for the same ⊥ (`no_ask_changes`)
PAST_WHOLE = "past_bound_whole"
#: a shell's exit when the command could not be run at all — not found, not executable: no observation of the delivery
NOT_RUN_RC = (126, 127)
#: the gap of a criterion its validator found not decidable as written (`not_decidable_as_written`), and its word
AS_WRITTEN, NOT_DECIDABLE = "not decidable as written", "not_decidable"
#: said first in a ⊥ no re-ask changes (`no_ask_changes`) — read by the one ⊥ rule, which records it at once
NOT_ASKED_AGAIN = "NOT ASKED AGAIN"
#: what each class a re-ask cannot change asks of the issuer — one owner, for the refusal and the issuer's question
PAST_ITS_BOUND = ("its check ran past all it could be given on this delivered tree — its own bound, or the validation's "
                  "whole budget where that is shorter — and would time out again: state the bound it needs (its "
                  f"`bound_s`, the default {PROBE_S} s with its build, at most the validation's own bound), re-pin it to "
                  "finish inside its bound, or cancel")
WRITTEN_AS = ("its words are decidable on no delivery — a defect of the criterion's text (§9.7, §11.2), not of the work: "
              "rewrite it so the delivery can decide it")
SYSTEM_COULD_NOT = ("the system's own run of its pinned check decided nothing on this delivery, twice, for the cause said "
                    "beside it: one of where it ran — repair where the system runs it, or re-pin it to a check the "
                    "system can run there —, or a program not found, which the place or the delivery may lack, "
                    "undecided which — put it where the system runs it, have the delivery provide it and name it by "
                    "its path there, or re-pin the check")


UNREACHED = ("nothing observed decides it on this delivery — the instrument could not reach it: say so; rewrite it "
             "decidable here, or re-present it")
#: …the same, where the validation already read this whole input and left it ⊥ (`Engine.input_spent`): a
#: re-presentation of it buys no run, so it is not offered
UNREACHED_SPENT = ("nothing observed decides it on this delivery — the instrument could not reach it, and the same input "
                   "is not run again: say so; rewrite it decidable here, or state what its check needs")


def refused_why(per_criterion: Sequence[Mapping], criteria: Sequence[Criteria] = (), spent: bool = False) -> list[str]:
    """What a refused report left undecided, a line for each (`_refused`)."""
    return [line for _, line in _refused(per_criterion, criteria, spent)]


def left_undecided(per_criterion: Sequence[Mapping], criteria: Sequence[Criteria]) -> list[str]:
    """The names of the criteria a refused report left undecided (`refused_why` says why of each)."""
    return list(dict.fromkeys(n for names, _ in _refused(per_criterion, criteria) for n in names))


def _refused(per_criterion: Sequence[Mapping], criteria: Sequence[Criteria] = (), spent: bool = False) -> list[tuple]:
    """(the criteria it is about, the line) for each criterion a refused report left undecided — the criterion, its validator's word, its evidence, and what
    that class asks of the node's issuer (`WRITTEN_AS`, `PAST_ITS_BOUND`, `UNREACHED`) — THE one rendering, for the
    machine issuer's question and the person's frontier at the lapse (§12.2: the bound hands the node over; Thm 11: with
    why). Read off the report's own words AND its gaps: a criterion the validator called `pass` with a behaviour it named
    and no labelled probe observed, or a pin it skipped, is undecided too — the class K-b grows, which read off the words
    alone reached the issuer as an empty list (critic over f73c2c2). `spent`: the validation read this whole input and
    its ⊥ is recorded, so no class is told a re-presentation helps."""
    unreached = UNREACHED_SPENT if spent else UNREACHED
    asks = lambda e: (WRITTEN_AS if str(e.get("criterion")) in not_decidable_as_written([e]) else
                      f"its validator's own word is `{NOT_DECIDABLE}`: {WRITTEN_AS}" if e.get(VALIDATORS_WORD) == NOT_DECIDABLE else
                      PAST_ITS_BOUND if e.get(PAST_BOUND) and e.get(PAST_WHOLE) else
                      SYSTEM_COULD_NOT if e.get(SYSTEM_UNDECIDED) else unreached)
    unseen, unrun = underprobed(per_criterion), unrun_pinned(criteria, per_criterion) if criteria else {}
    words = {probe_id(c.name, p) for c in criteria or () for p in c.check or () if p.in_words}
    failed = _words_read(criteria, per_criterion, None, False)[1] if criteria else set()
    out = []
    for e in per_criterion or ():
        c = str(e.get("criterion"))
        if spoken_verdict(e.get("verdict")) != "pass":
            out.append(([c], f"{c} — {spoken_verdict(e.get('verdict')) or 'no word'}: "
                             f"«{str(e.get('evidence') or 'no evidence given').strip()[:400]}» — {asks(e)}"))
        elif gap := [*(f"named and observed by no labelled probe: {b}" for b in unseen.get(c, ())),
                     *(f"the report says nothing observed it: {b}" for b in unobserved_of(e)),
                     *(f"a divergence beside its pass, not observed or refuted — the report does not say which: {d}"
                       for d in (str(x).strip() for x in e.get("divergences") or ()) if d),
                     *(f"pinned procedure in words performed and shown not holding: {p} — its criterion's fail"
                       if p in failed else f"pinned procedure in words not performed: {p}" if p in words else
                       f"pinned check not cited from the system's run: {p}" for p in unrun.get(c, ()))]:
            out.append(([c], f"{c} — pass, undecided: {'; '.join(gap)} — {unreached}"))
    # …and what a report left out: one whose entries all pass was else told as «no reading of this delivery»
    names = [c.name for c in criteria or ()]
    if per_criterion and (missing := left_out(names, per_criterion)):
        out.append((missing, f"{coverage_said(names, missing)} — the instrument's gap, not the criteria's"))
    return out


#: what left a delivery undecided, by its record (`what_left_it`), the first that holds of any criterion
WORDS, PLACE, REPORT, TIME = "words", "place", "report", "time"


def what_left_it(per_criterion: Sequence[Mapping], criteria: Sequence[Criteria]) -> str:
    """Why a refused report left its criteria undecided — THE one reading of the record for whose gap it is: WORDS, the
    validator itself did not say pass, or said what it did not observe or saw differ; PLACE, the system's own run of the
    check decided nothing where it ran; REPORT, the report left the criterion or a behaviour of it out; TIME, the check
    ran past its bound and nothing else stands against it. "" where no criterion is named."""
    said = {str(e.get("criterion")): e for e in per_criterion or ()}

    def kind(e) -> str:
        """The cause of one criterion's entry."""
        if e is None:
            return REPORT
        if (e.get(VALIDATORS_WORD) or spoken_verdict(e.get("verdict"))) != "pass" or unobserved_of(e) or any(
                str(d).strip() for d in e.get("divergences") or ()):
            return WORDS
        return PLACE if e.get(SYSTEM_UNDECIDED) or e.get(ON_NO_DELIVERY) else (
            TIME if e.get(PAST_BOUND) and not underprobed([e]) else REPORT)
    found = {kind(said.get(n)) for n in left_undecided(per_criterion, criteria)}
    return next((k for k in (WORDS, PLACE, REPORT, TIME) if k in found), "")


def bottom_recorded(rec: Optional[Mapping]) -> bool:
    """Does this refused-report record (`Engine.refused_report_for_this_delivery`) leave its ⊥ recorded — two reports
    that decided nothing, the first ask and its one re-ask, or one whose gaps no re-ask changes (`no_ask_changes`)? Read
    by the one ⊥ rule (`validate.after_no_verdict`) and by every surface that must not offer a run it refuses."""
    return int((rec or {}).get("refusals", 0)) >= 2 or NOT_ASKED_AGAIN in str((rec or {}).get("defects") or "")


def no_ask_changes(gaps: Mapping[str, Sequence[str]], per_criterion: Sequence[Mapping]) -> str:
    """What a ⊥ over `gaps` says first where every gap is one no re-ask changes — a check of the system's past its whole
    bound (the same tree times out again), a criterion its validator found not decidable as written (the words must
    change), or a mix of the two — naming which criteria are which, after `NOT_ASKED_AGAIN`; else "". The one ⊥ rule
    reads the mark (`validate.after_no_verdict`): such a ⊥ is recorded at once, with no re-ask (§12.2)."""
    bound = {str(e.get("criterion")) for e in per_criterion or () if e.get(PAST_BOUND) and e.get(PAST_WHOLE)} & set(gaps)
    written = {c for c, b in gaps.items() if c not in bound and len(b) == 1 and str(b[0]).startswith(AS_WRITTEN)}
    if not gaps or set(gaps) != bound | written:
        return ""
    return (f"{NOT_ASKED_AGAIN}: no further validation of this delivered tree changes it — its issuer is asked now "
            f"(§12.13): " + "; ".join(f"{', '.join(sorted(cs))} — {asks}" for cs, asks in
                                                       ((bound, PAST_ITS_BOUND), (written, WRITTEN_AS)) if cs))


def not_decidable_as_written(per_criterion: Sequence[Mapping]) -> dict[str, str]:
    """{criterion: the validator's evidence} for each criterion the report calls `not_decidable` — its words decidable
    on no delivery — none the system marked by its own run (past its bound, observed on no delivery: the system's ⊥).
    `undecidable` is not one: «I observed nothing deciding it» is the instrument's ⊥, which another validation cures —
    read as the text's, a delivery that did not build went to «rewrite the criterion» (critic over cc4da2d)."""
    return {str(e.get("criterion")): str(e.get("evidence") or "no reason given").strip()[:400]
            for e in per_criterion or () if spoken_verdict(e.get("verdict")) == NOT_DECIDABLE
            and not any(e.get(k) for k in (PAST_BOUND, ON_NO_DELIVERY))}


#: how the system's run of a pin stands (`the_systems_run`): it decides the criterion
DECIDED = "decided"


def the_systems_run(p: Probe, o: Mapping | None) -> str | None:
    """How the system's run `o` of pin `p` on the delivery stands — THE one reading, for the record and the packet:
    DECIDED (it matched; or it did not, the delivery's FAIL — a pin not exact too: its `expect` is a part a passing run
    prints, so a run that printed no such part, or nothing, failed it, and no reader guesses (wc4, 12-05: a pin whose
    `expect` said in words what its own `2>/dev/null` threw away went ⊥ twice and the validation gave up; the executor's
    move against a crooked check is CHALLENGE), or None (no run, past its bound, a program not found, a text bash cannot
    parse: nothing decided)."""
    if not o or o.get("matched") not in (True, False) or o.get(UNPARSED):
        return None
    if o["matched"] is True:
        return DECIDED
    if runner_absent(p.command, o):     # …its program never started: nothing it printed is the delivery's
        return None
    if delivery_lacks(o):
        return DECIDED
    # …a program not found (126/127) by no path of the delivery's: the place it runs in or the delivery may lack it —
    # `timeout 5 x`, `env x`, a script of the delivery calling `x` all say so alike —, and which is undecided (§2.3): no
    # FAIL on the work and no PASS. Read as the delivery's, an exact pin over a program the place lacks failed its
    # executor for the place; read off the shell's line, wrappers escaped the reading (critics)
    if o.get("rc") in NOT_RUN_RC:
        return None
    return DECIDED


def undecided_why(o: Mapping, command: str = "") -> str:
    """Why the system's run `o` of a pin (its `command`) decided nothing (`the_systems_run` None over a row) — its
    reason, one wording for the record and the packet."""
    if "matched" not in o:
        return str(o.get("note") or "not run")
    if why := o.get(UNPARSED):
        return (f"not run: bash cannot parse its text ({why}) — no delivery makes it run, a defect of the check as "
                f"written, not of the work; its issuer re-pins it as a command bash reads, or in words as its `procedure`")
    if m := runner_absent(command, o):
        return (f"not run: the interpreter it ran under, one this installation never declared, has no module {m!r}, "
                f"the program it runs — a cause of where it ran, not of the work; `gfso setup` declares the validators' "
                f"interpreter ({VALIDATOR_PYTHON} in data/serve.json)")
    if o.get("rc") not in NOT_RUN_RC:
        return "printed nothing"
    named = [a or b for a, b in _NOT_FOUND.findall(_printed(o))]
    return (f"exited {o.get('rc')}: the shell could not run the program"
            f"{f' `{named[-1]}`' if named else ''} it names — not found, or not runnable; whether the place it runs in "
            f"or the delivery lacks it is undecided")


def _resting_on(criteria: Sequence[Criteria], parts: Mapping | None) -> dict[str, list[str]]:
    """{criterion (normalized): the ids of the pins it rests on} — its own, and a part's read at its parent."""
    rests: dict[str, list[str]] = {}
    for k, cs in [*((c.name, (c,)) for c in criteria or ()), *(parts or {}).items()]:
        rests.setdefault(_norm(k), []).extend(probe_id(c.name, p) for c in cs for p in (c.check or ()) if p.pins)
    return rests



def with_engine_observations(per_criterion: Sequence[Mapping], criteria: Sequence[Criteria],
                             parts: Mapping[str, Sequence[Criteria]] | None, observed: Mapping | None,
                             edited: Sequence[str] = ()) -> list:
    """The report with the system's own run of its pinned probes (`observed`: {probe id: {matched, out, note}},
    `validate._observe_pins`) laid over it by the engine — the validator cites none. Every entry of a criterion resting
    on a pin, or on a copy of it (`same_probe`), the node's own or through a part, carries the system's row of it: a
    probe with its id, `SYSTEM_RAN`, and `held` where the run decided it. A pin it saw print other than its `expect`, or
    exit other than 0 where it pins no text (`the_systems_run` DECIDED, unmatched), did NOT hold: the entry is a `fail`
    on it with what it printed (Inv-2, §12.8: an observed divergence is that criterion's fail; Inv-3). One whose run decided nothing (`the_systems_run`
    None over its row: not run, past its bound, printed nothing, a program the shell did not find) leaves the criterion
    ⊥ with the system's reason (`PAST_BOUND` past its bound, else `ON_NO_DELIVERY`): a run the system could not make
    decides nothing (A1 (i)), and the role's own run of it is another instrument (N7). Only a FAIL the validator showed
    with its own evidence stands over it — not one naming the module the system's run lacked (`_on_the_same_lack`): a
    refutation is the text's, not the pin's. A matched pin is an observation the validator reads — never a PASS by itself: a
    PASS always has its reading of the criterion's words (§8.7 (ii)), so a `held: false` is never raised. A door with
    no system run has no rows here, and the role stays the instrument. `edited`: the delivered files the validator changed
    in its copy beyond what the pinned checks change — a PASS the system's run does not decide is then ⊥."""
    pinned = {probe_id(c.name, p): p for cs in [criteria or ()] + list((parts or {}).values()) for c in cs
              for p in (c.check or ()) if _norm(p.command)}
    seen = {pid: o for pid, o in (observed or {}).items() if pid in pinned}
    rests = _resting_on(criteria, parts)

    def _copies(seen: dict) -> dict:   # every id one observation is of (`same_probe`)
        seen_as = {same_probe(pinned[pid]): o for pid, o in seen.items()}
        return {pid: seen_as[same_probe(p)] for pid, p in pinned.items() if same_probe(p) in seen_as}
    # …an exact pin that printed otherwise, or any pin whose shell said the program it names in the delivery is not there:
    # the delivery's FAIL; one whose run decided nothing — not run, past its bound, printed nothing, a bare-named program
    # the shell did not find — is the system's ⊥, never the role's run (A1 (i), N7)
    off = _copies({pid: o for pid, o in seen.items() if o.get("matched") is False
                   and the_systems_run(pinned[pid], o) == DECIDED})
    held = _held(pinned, seen)
    unseen = {pid: o for pid, o in _copies({pid: o for pid, o in seen.items()
                                            if the_systems_run(pinned[pid], o) is None}).items()
              if pid not in off and pid not in held
              and the_systems_run(pinned[pid], seen.get(pid)) is None}
    # …what the system's run decides alone: a validator that changed its copy read the rest over a tree no longer the delivery
    decided = held | set(off)
    # …what each run the validator may read printed, by its command: a validator's observation is that run only where
    # what it says printed is a part of what the run printed — stamped by the command alone, an invented `printed: ok`
    # over a run that printed `Traceback: 3 failed` read as the system's (critic over B3)
    # …and never by a command some pin of it was not run under: other inputs are another check, its run no run of it
    rowless = {_as_run(pinned[pid]) for pid in pinned.keys() - _copies(seen).keys()}
    ran = {cmd: _printed(seen.get(pid, o)) for pid, o in _copies(seen).items() if pid in held
           and (cmd := _as_run(pinned[pid])) not in rowless}
    by_record = _held_commands(pinned, seen, rowless)
    # …a landing's settled checks its validation's time ran out before (`observe.run_checks`): said once, by number and id
    unreached = {probe_id(c.name, p) for cs in (parts or {}).values() for c in cs if lands(c) for p in c.check or ()
                 if p.pins} & {pid for pid, o in unseen.items() if str(o.get("note", "")).startswith(NOT_REACHED)}
    out = []
    for e in per_criterion or ():
        # …the system's marks are the engine's alone: a report cannot ⊥ its own FAIL nor speak as the system
        e = {k: v for k, v in e.items() if k not in (PAST_BOUND, PAST_WHOLE, UNDER_THE_DEFAULT, OVER_A_PASS,
                                                     ON_NO_DELIVERY, SYSTEM_UNDECIDED, VALIDATORS_WORD, SETTLED_LEFT_OUT,
                                                     NEVER_RUN)}
        on = list(dict.fromkeys(rests.get(_norm(e.get("criterion")), ())))
        # …a command of the validator's that is a pin the system ran and recorded held, or quoted from its row: that run,
        # no shell of its own
        theirs = [{k: v for k, v in q.items() if k not in (SYSTEM_SAW, SYSTEM_RAN, SYSTEM_HELD)} for q in probes_of(e)]
        probes = _as_the_systems(theirs, ran, by_record if spoken_verdict(e.get("verdict")) == "pass" else {})
        have = {str(q.get("id", "")).strip() for q in probes}
        probes += [_pin_row(pid, pinned[pid]) for pid in on if pid in held and pid not in have]
        if hit := [pid for pid in on if pid in off]:
            why = [f"the system ran pinned check {pid} itself and it "
                   + (f"exited {off[pid].get('rc')}, not 0, printing {off[pid].get('out', '')!r}" if pinned[pid].by_exit
                      else f"printed {off[pid].get('out', '')!r}, not "
                           f"{'the whole output' if pinned[pid].exact else 'what'} it pins, {pinned[pid].expect!r}")
                   for pid in hit]
            e = {**e, **({OVER_A_PASS: True} if spoken_verdict(e.get("verdict")) != "fail" else {}), "verdict": "fail",
                 "evidence": " | ".join(why + [str(e["evidence"])] if e.get("evidence") else why),
                 "divergences": [*why, *(e.get("divergences") or ())],
                 "probe": probes + [{"id": pid, "behaviour": pinned[pid].behaviour, "command": pinned[pid].command,
                                     "expect": pinned[pid].outcome, "decided": pinned[pid].decided,
                                     "held": False, SYSTEM_SAW: True} for pid in hit]}
        elif (blind := [pid for pid in on if pid in unseen]) and not (
                spoken_verdict(e.get("verdict")) == "fail" and str(e.get("evidence", "")).strip()
                and not _on_the_same_lack(e, [(pinned[pid].command, unseen[pid]) for pid in blind])):
            # …a check whose system's run decided nothing — past its own bound, not run, printed nothing — leaves its
            # criterion ⊥, and no PASS over it (Inv-2): read as the validator's word, a looping delivery hid from the
            # system's FAIL (security's critic, 2026-10-31). It only LOWERS a pass: a FAIL the validator showed with
            # evidence is a decision this absence does not undo
            late = [pid for pid in blind if unseen[pid].get("timed_out")]
            why = [f"the system ran {'exact ' * pinned[pid].exact}pinned check {pid} itself and it "
                   f"{unseen[pid].get('note')}: undecided" for pid in late if pid not in unreached]
            other = [f"the system's own run of {'exact ' * pinned[pid].exact}pinned check {pid} did not decide it "
                     f"({undecided_why(unseen[pid], pinned[pid].command)}): undecided — "
                     + ("its issuer re-pins it" if unseen[pid].get(UNPARSED) else
                        "the system re-runs it or its issuer re-bounds or re-pins it") for pid in blind if pid not in late]
            # …a text bash cannot parse is the check's own: no run of the system's lifts it, so the report is a reading
            # of the input, never re-presented for a fresh run (`Engine.input_spent`, §12.16 (ii))
            transient = [pid for pid in blind if pid not in late and not unseen[pid].get(UNPARSED)]
            e = {**e, "verdict": "undecidable", VALIDATORS_WORD: spoken_verdict(e.get("verdict")), "probe": probes,
                 **({PAST_BOUND: late, PAST_WHOLE: all(unseen[pid].get("whole") for pid in late)} if late else {}),
                 **({UNDER_THE_DEFAULT: d} if (d := [pid for pid in late if unseen[pid].get("bound_supplied")]) else {}),
                 **({ON_NO_DELIVERY: other} if other else {}), **({SYSTEM_UNDECIDED: transient} if transient else {}),
                 "evidence": " | ".join(why + other + [str(e["evidence"])] if e.get("evidence") else why + other)}
        else:
            e = {**e, "probe": probes} if probes or "probe" in e else e
            if blind := [f"the system's own run of {'exact ' * pinned[pid].exact}pinned check {pid} did not decide it "
                         f"({undecided_why(unseen[pid], pinned[pid].command)}): the FAIL stands on the validator's "
                         f"own evidence"
                         for pid in on if pid in unseen]:
                e = {**e, "evidence": " | ".join([str(e["evidence"])] + blind if e.get("evidence") else blind)}
        # …and where the validator changed a delivered file in its copy, its PASS stands only where the system's own run
        # decided the criterion: what it observed beyond that was observed on no delivered tree
        if edited and spoken_verdict(e.get("verdict")) == "pass" and not (on and set(on) <= decided):
            e = _on_no_delivery(e, [f"the validator changed delivered file(s) in its copy that no pinned check changes "
                                    f"when the system runs it ({', '.join(edited)}), and the system's own run of the "
                                    f"pinned checks does not decide this criterion: the instrument's defect, not the "
                                    f"executor's — undecided"])
        if never := [pid for pid in on if pid in unreached]:
            e = {**e, NEVER_RUN: never, "evidence": " | ".join(filter(None, [never_run_said(never), str(e.get("evidence") or "")]))}
        out.append(said_left_out(e, parts))
    return out


def with_words_performed(per_criterion: Sequence[Mapping], criteria: Sequence[Criteria],
                         parts: Mapping[str, Sequence[Criteria]] | None, observed: Mapping | None) -> list:
    """The report with the checks in words another validator performed, where this one was not handed them (`observed`:
    {probe id: {matched} or {note}}, `validate._performed_there`), laid over it by the engine as its own run of a command is
    (`with_engine_observations`): one that held is an observation of each criterion resting on it, or on a copy of it; one
    that did not is that criterion's `fail` (Inv-2); one nobody performed leaves it ⊥ (§2.3)."""
    every = _every_check(criteria, parts)
    read = {same_probe(p): (p, observed[pid]) for pid, p in every if p.in_words and pid in (observed or {})}
    ids, rests = dict(every), _resting_on(criteria, parts)
    out = []
    for e in per_criterion or ():
        for pid in dict.fromkeys(i for i in rests.get(_norm(e.get("criterion")), ()) if same_probe(ids[i]) in read):
            p, o = read[same_probe(ids[pid])]
            why = f"the check in words {pid}, performed in the project's container over this delivery,"
            if o.get("matched") is True:
                e = {**e, "probe": [*probes_of(e), {"behaviour": p.behaviour, "command": f"perform {pid} in the container",
                                                    "expect": "it held", PERFORMS: pid, SAID_HELD: True}]}
            elif o.get("matched") is False:
                e = {**e, "verdict": "fail", "divergences": [f"{why} did not hold", *(e.get("divergences") or ())],
                     "evidence": " | ".join(filter(None, [f"{why} did not hold", str(e.get("evidence") or "")])),
                     "probe": [*probes_of(e), {"behaviour": p.behaviour, "command": f"perform {pid} in the container",
                                               "expect": "it did not hold", PERFORMS: pid, SAID_HELD: False}]}
            elif spoken_verdict(e.get("verdict")) != "fail":
                e = _on_no_delivery(dict(e), [f"{why} was not performed ({o.get('note') or 'not run'}): undecided"])
        out.append(dict(e))
    return out


#: what a landing's entry says of its settled checks: those left out, each with why; those no run on this delivery reached
SETTLED_LEFT_OUT, NEVER_RUN = "settled_checks_left_out", "settled_checks_never_run"
#: the note of a check the time of the system's run ended before (`observe.run_checks`)
NOT_REACHED = "not run: the observation's time ran out"


def never_run_said(ids: Sequence[str]) -> str:
    """The settled checks no run on this delivery reached, by number and id."""
    return (f"{len(ids)} settled check(s) were never run on this delivery, the time of its validation spent: "
            f"{', '.join(ids)}")


def left_out_checks(parts: Mapping[str, Sequence[Criteria]] | None, criterion) -> list[str]:
    """What is said of each settled check left out under a landing's `criterion` (`procedure.left_out`)."""
    return [p.behaviour for n, cs in (parts or {}).items() if _norm(n) == _norm(criterion) for c in cs if lands(c)
            for p in c.check or () if not p.pins]


def said_left_out(e: Mapping, parts: Mapping[str, Sequence[Criteria]] | None) -> dict:
    """The entry with the settled checks its landing left out, whoever made it: nothing is dropped unsaid."""
    said = left_out_checks(parts, e.get("criterion"))
    return {**e, SETTLED_LEFT_OUT: said} if said else dict(e)


def _as_run(p: Probe | Mapping) -> str:
    """A command as its shell reads it: runs of spaces kept, a quoted one is another command."""
    return str((p.command if isinstance(p, Probe) else p.get("command")) or "").strip()


def near_pins(criterion: str, per_criterion: Sequence[Mapping], criteria: Sequence[Criteria],
              parts: Mapping[str, Sequence[Criteria]] | None) -> str:
    """What a refusal says of the commands reported under `criterion` that are a pinned command but for its spaces or
    line ends (`_as_run`): the pin as recorded, which a citation spells exactly — or ""."""
    pins = {_as_run(p) for _, p in _every_check(criteria, parts) if _as_run(p)}
    near = sorted({pin for e in per_criterion if str(e.get("criterion")) == criterion for q in probes_of(e)
                   if (cmd := _as_run(q)) not in pins for pin in pins if _norm(pin) == _norm(cmd)})
    return "".join(f"; it is the pinned command but for its spaces or line ends, a run of which is cited as recorded: "
                   f"{pin!r}" for pin in near)


def _held(pinned: Mapping[str, Probe], seen: Mapping[str, Mapping]) -> set[str]:
    """The pins the system's run held: by a pin's own row where it has one, else by every row of its copies
    (`same_probe`). Grouped first, the last of two rows spoke for both, and a run past its bound read as held by its copy
    pinned with a longer one."""
    rows: dict = {}
    for pid, o in seen.items():
        rows.setdefault(same_probe(pinned[pid]), []).append(ran_held(o))
    return {pid for pid, p in pinned.items()
            if (ran_held(seen[pid]) if pid in seen else all(rows.get(same_probe(p), [False])))}


def ran_held(o: Mapping) -> bool:
    """Did the system's run `o` hold? Never one whose text bash could not parse: run line by line, a line before the one it
    refused printed what it pins, and the pin's whole text never ran."""
    return o.get("matched") is True and not o.get(UNPARSED)


def _held_commands(pinned: Mapping[str, Probe], seen: Mapping[str, Mapping], rowless: set) -> dict[str, str]:
    """{command the system ran on this delivery, every row of it held and no pin of it without one: the outcome recorded}
    — pinned under two expectations, bounds or inputs, one of them not held or not run, it did not hold."""
    not_held = rowless | {_as_run(pinned[pid]) for pid, o in seen.items() if not ran_held(o)}
    return {cmd: pinned[pid].outcome for pid in seen if (cmd := _as_run(pinned[pid])) not in not_held}


def _as_the_systems(probes: Sequence[Mapping], ran: Mapping[str, str], by_record: Mapping[str, str]) -> list:
    """The validator's `probes`, each that is the system's run marked so: it quotes what that run of its command printed
    (`ran`: `SYSTEM_RAN`), or — under a PASS — its command is one recorded held (`by_record`), whatever words it quotes:
    the recorded outcome stands beside them (`SYSTEM_HELD`), and in their place only where there are none. The packet
    shows no output of a run decided by its exit or whole, so a validator told «never run it again» quoted none and was
    refused for running nothing (measured twice); its own words stay — with a shell of its own they are what it saw."""
    return [{**q, SYSTEM_RAN: True} if contains(ran.get(cmd := _as_run(q), ""), str(q.get("expect") or ""))
            else {**q, SYSTEM_HELD: by_record[cmd], "expect": str(q.get("expect") or "").strip() or by_record[cmd]}
            if cmd in by_record else q for q in probes]


def _pin_row(pid: str, p: Probe) -> dict:
    """The system's row of a pin it ran and saw hold, as a probe of the entry resting on it, with what decided it
    (`Probe.decided`)."""
    return {"id": pid, "behaviour": p.behaviour, "command": p.command, SYSTEM_RAN: True, "decided": p.decided,
            "expect": p.outcome, "held": True}


def _printed(o: Mapping) -> str:
    """All a system's run printed (`observe.run_checks`: its streams), else its tail."""
    return str(o.get("printed") or o.get("out") or "")


def _on_no_delivery(e: dict, why: list) -> dict:
    """`e` as ⊥ for its criterion, `why` its reasons (`ON_NO_DELIVERY`): a pass observed on no delivered tree."""
    return {**e, "verdict": "undecidable", VALIDATORS_WORD: e.get(VALIDATORS_WORD) or spoken_verdict(e.get("verdict")), ON_NO_DELIVERY: [*(e.get(ON_NO_DELIVERY) or ()), *why],
            "evidence": " | ".join(why + [str(e["evidence"])] if e.get("evidence") else why)}


#: a shell's word that a program a check names by a path — in the delivery, not rooted — is not there or will not run
_LACKS = re.compile(r"(?:^|[\s:])(?!/)[^\s:/]*/[^\s:]*: (?:No such file or directory|Permission denied)", re.M)


#: a module a check's own command runs by an interpreter (`python -m pytest`, `py -3 -m pytest`), named after its `-m`
_RUNS_MODULE = re.compile(r"(?:^|[\s/\\;&|(\"'])(?:python[\d.]*|py)(?:\.exe)?[\"']?"
                          r"(?:\s+-[XW]\s+\S+|\s+-[^\sm]\S*)*\s+-m\s*([A-Za-z_][\w.]*)")

#: the interpreter's own line that it found no module to run by `-m` (`runpy`: its exe, then the word) — never a
#: traceback's, where the delivery's own import of its own package says the same name
_NO_MODULE = re.compile(r"^(?:.*[\\/])?(?:python[\w.-]*|py)(?:\.exe)?: (?:No module named (\S+)|Error while finding "
                        r"module specification for '([^']+)' \(ModuleNotFoundError: No module named '([^']+)'\))\r?$",
                        re.M)

#: a run of a check on a host copy whose interpreter the installation never declared (`observe._fresh_run`)
UNDECLARED = "on_an_undeclared_python"
#: a run of a check whose own text bash could not parse, its words (`observe._unparsed`): no delivery makes it run
UNPARSED = "text_bash_cannot_parse"


def runner_absent(command: str, o: Mapping) -> str:
    """The module `command` runs by `-m` that its interpreter said it has none of (`No module named pytest`), or '' —
    only where that interpreter is not one the installation declares (`UNDECLARED`): the check did not run as its pin
    defines it, `python` in a pin being the installation's, and its run observed nothing of the delivery. A validator's
    interpreter came from the console that raised the server, no pytest in it, and a delivery green on its own run was
    FAILed by its validator (2026-11-26). On a declared one the line is an observation, decided as observed: a delivery
    that never made its module FAILs on it (critic)."""
    if not o.get(UNDECLARED):
        return ""
    said = [(spec, missing or bare) for bare, spec, missing in _NO_MODULE.findall(_printed(o))]
    return next((m for m in _RUNS_MODULE.findall(command or "")
                 if any(spec in ("", m) and (x == m or m.startswith(x + ".")) for spec, x in said)), "")


def _on_the_same_lack(e: Mapping, rows: Sequence[tuple[str, Mapping]]) -> bool:
    """Does entry `e`'s evidence name a module one of `rows` [(command, the system's run)] read as its interpreter's
    lack (`runner_absent`)? — then the validator's FAIL is that lack again, a cause of where it ran, not of the work:
    the incident's validator, its FAIL standing over the ⊥ (critic, measured)."""
    said = re.findall(r"No module named '?([\w.]+)", " ".join(map(str, [e.get("evidence"), *(e.get("divergences") or ())])))
    return any(n == m or m.startswith(n + ".") for m in (runner_absent(c, o) for c, o in rows) if m for n in said)


#: the program a not-found line names, best-effort — bash's (`bash: line 1: x: command not found`, `exec: x: not found`),
#: a wrapper's (`timeout: failed to run command 'x': No such file or directory`)
_NOT_FOUND = re.compile(r"([^\s:]+): (?:command )?not found\r?$|failed to run command ['‘`]([^'’`]+)", re.M)


def delivery_lacks(o: Mapping) -> bool:
    """Did a check's 126/127 come from the delivery lacking the program it names by a path (`./prog`)? — its FAIL, as an
    exact pin's. A bare name the shell did not find (`check: command not found`) observed nothing of the delivery."""
    return o.get("rc") in NOT_RUN_RC and bool(_LACKS.search(str(o.get("printed") or "")))




def part_credit(parts: Mapping[str, Sequence[Criteria]], per_criterion: Sequence[Mapping],
                dirs: Iterable[tuple[str, object]] = (), own: Sequence[Criteria] = (),
                by_hand: bool = False) -> tuple[set[str], dict[str, list[str]]]:
    """(the parts' pinned probes this report shows holding, {demanded part probe it cannot credit: why}) — `_part_reading`."""
    return _part_reading(parts, per_criterion, dirs, own, by_hand)[:2]


def _part_reading(parts: Mapping[str, Sequence[Criteria]], per_criterion: Sequence[Mapping],
                  dirs: Iterable[tuple[str, object]] = (), own: Sequence[Criteria] = (),
                  by_hand: bool = False) -> tuple[set, dict, set]:
    """(the parts' pinned probes this report shows holding over the delivery, {demanded part probe it names but cannot
    credit: why}, the ones it shows not holding) — THE one reading of a part probe's credit: "was it run"
    (`unrun_parts`), "was it shown holding" (`parts_not_shown_holding`), the refusal's words (`unaccounted_for`) and
    what an unmap's record says of its part (`parts_read`) all read this.

    ONE OBSERVATION, WHEREVER IT STANDS: a part's probe — its command, its expectation, this delivery — is one fact
    whichever criterion of the whole rests on it, and each copy of it (`same_probe`) is it. A probe names it by its id
    — the system's row of it (`with_engine_observations`), a hand record's — or by its exact command (a run where the
    system had none). Shown `held: true` anywhere, or with no `held` under a criterion the report passes that rests on
    it, and nowhere `held: false`, it was observed holding for every criterion that rests on it. A part's check in words
    reads as its command checks do, by the one rule of a check in words (`performed`): holding where an observation
    naming it says held, not holding where one says it did not — no criterion's pass vouches for it."""
    demanded = {probe_id(c.name, p): (c, p) for cs in (parts or {}).values() for c in cs for p in (c.check or ())
                if _norm(p.command)}
    known = {**{probe_id(c.name, p): (c, p) for c in own or () for p in (c.check or ()) if _norm(p.command)}, **demanded}
    copies: dict[tuple, set[str]] = {}
    by_cmd: dict[str, set[str]] = {}
    for pid, (_, p) in known.items():
        copies.setdefault(same_probe(p), set()).add(pid)
        by_cmd.setdefault(_norm(p.command.replace(INPUTS_TOKEN, inputs_token(pid))), set()).add(pid)
    dirs = tuple(dirs or ())
    # which part probes each criterion of the whole RESTS on: a passed criterion vouches, without `held`, only for those
    rests: dict[str, set[str]] = {}
    for k, cs in [*(parts or {}).items(), *((c.name, (c,)) for c in own or ())]:
        rests.setdefault(_norm(k), set()).update(probe_id(c.name, p) for c in cs for p in (c.check or ()) if _norm(p.command))
    good: set[str] = set()
    bad: set[str] = set()
    why: dict[str, list[str]] = {}
    for e in per_criterion or ():
        name, verdict = _norm(e.get("criterion")), spoken_verdict(e.get("verdict"))
        for p in probes_of(e):
            i = str(p.get("id", "")).strip()
            named = {i} if i in known else set().union(*(by_cmd.get(_norm(c), set()) for c in {
                str(p.get("command", "")), tokenized(str(p.get("command", "")), dirs)})) if not i else set()
            if len({same_probe(known[x][1]) for x in named}) != 1:
                continue
            each = copies[same_probe(known[next(iter(named))][1])] & set(demanded)
            held = probe_held(p.get("held"))
            if held is True or (held is None and verdict == "pass" and each & rests.get(name, set())):
                good |= each
            elif held is False:                                # one observation said failing: no copy of it holds
                bad |= each
            else:
                for pid in each:
                    why.setdefault(pid, []).append(f"shown under '{name}', which the report does not pass or which does "
                                                   "not rest on it, without saying whether it held")
    words = {probe_id(c.name, p) for cs in (parts or {}).values() for c in cs for p in (c.check or ()) if p.in_words}
    held, failed = _words_read(own, per_criterion, parts, by_hand)
    good, bad = good | held & words, bad | failed & words
    credited = good - bad
    return credited, {pid: w for pid, w in why.items() if pid not in credited}, bad


def parts_read(parts: Mapping[str, Sequence[Criteria]], per_criterion: Sequence[Mapping],
               dirs: Iterable[tuple[str, object]] = (), own: Sequence[Criteria] = (),
               by_hand: bool = False) -> dict[str, str]:
    """{part probe the report speaks of: `held` | `failing`} — `part_credit`'s own reading kept with the record: shown
    holding; or reported not holding under any criterion, cited under one it fails without `held: true`, or — a probe
    of `parts`, the demanded procedure — not shown holding under a criterion it fails that rests on it
    (`parts_not_shown_holding`'s reading). `parts`: the procedure the run ran (`ValidationClaim.parts`) — a part
    unmapped while it ran is still among them. Read when the verdict is recorded, over that round's inputs directories,
    which a later reader no longer has."""
    credited, _, bad = _part_reading(parts, per_criterion, dirs, own, by_hand)
    failed = {_norm(e.get("criterion")) for e in per_criterion or () if spoken_verdict(e.get("verdict")) == "fail"}
    unshown = {probe_id(c.name, p) for n, cs in (parts or {}).items() if _norm(n) in failed
               for c in cs for p in (c.check or ()) if p.pins} - credited
    return {**{p: "held" for p in credited}, **{p: "failing" for p in bad | unshown}}


def unrun_parts(parts: Mapping[str, Sequence[Criteria]], per_criterion: Sequence[Mapping],
                dirs: Iterable[tuple[str, object]] = (), own: Sequence[Criteria] = (),
                by_hand: bool = False) -> dict[str, list[str]]:
    """{criterion of the whole: [its parts' pinned probe ids this PASS did not show holding]} — over PASSED criteria only.

    A whole's result is its subtree's artifact as it stands when the WHOLE is delivered (§11.3); a part's PASS
    is a verdict on the part's own, earlier delivery (§10.2) and silent about the part as it stands inside this
    one — which another session may have rewritten since (E3, 2026-09-28: the whole's executor rewrote a passed
    part's module, the whole's check read only the whole's criteria, and the root closed DONE over four held-out
    failures). The parts' criteria are what secure the whole's criteria mapped to them (§2.4, §4.3), so on the
    whole's result the procedure deciding such a criterion includes the part's pinned one, credited once for every
    criterion resting on it (`part_credit`)."""
    verdicts, _ = _read_report(per_criterion, dirs)
    credited, _ = part_credit(parts, per_criterion, dirs, own, by_hand)
    out: dict[str, list[str]] = {}
    for name, crits in (parts or {}).items():
        if verdicts.get(_norm(name)) != "pass":
            continue
        # …a part's reader's check too, performed under any criterion of the whole resting on it
        if missing := [pid for c in crits for p in (c.check or ()) if p.pins and (pid := probe_id(c.name, p)) not in credited]:
            out[name] = missing
    return out


def parts_not_shown_holding(parts: Mapping[str, Sequence[Criteria]], per_criterion: Sequence[Mapping],
                            dirs: Iterable[tuple[str, object]] = (), own: Sequence[Criteria] = (),
                            by_hand: bool = False) -> dict[str, list[str]]:
    """{criterion of the whole the report FAILED: [the direct parts demanded under it that it did not show holding]} —
    and of one it PASSED over parts it shows failing (below).

    "Every mapped child passes while the parent fails" is the pattern a refuted split leaves (§15.4 q_D, §8.5) — and
    since a whole's validation reads its parts on the WHOLE's delivered result, a child passes there only as far as
    the report shows its demanded probes holding (`part_credit`). A part it did not show holding — reported failing,
    or cited under a failing criterion without `held: true` — has no recorded value of
    the delivered work (§8.4): the FAIL may be the whole's delivery breaking it, which its executor repairs, and a
    refusal resting on the pattern would ask him for an untrue revision of a sound split (§12.16 (ii); critic r2,
    2026-10-04). Read when the verdict is recorded, with that round's inputs directories, and stored with it.

    And under a criterion the report PASSES, the parts it shows run and not holding: a PASS standing over them is its
    issuer's own departure from AND, which carries the split's denial to its decomposer as a FAIL does (§11.2 PASS) —
    a PASS anyone else signs over them is no value (`unaccounted_for`) and reaches no record."""
    credited, _, bad = _part_reading(parts, per_criterion, dirs, own, by_hand)
    out: dict[str, list[str]] = {}
    for e in per_criterion or ():
        name, verdict = _norm(e.get("criterion")), spoken_verdict(e.get("verdict"))
        if verdict not in ("fail", "pass"):
            continue
        crits = next((cs for n, cs in (parts or {}).items() if _norm(n) == name), ())
        if left := sorted({c.name.split("/", 1)[0] for c in crits for p in (c.check or ())
                           if p.pins and (pid := probe_id(c.name, p)) not in credited
                           and (verdict == "fail" or pid in bad)}):
            out[name] = left
    return out


def _out_of_time(e: Mapping) -> list[str]:
    """What the entry says of the checks the system's time ran out on: a landing's no run reached (`NEVER_RUN`), and those
    that ran and did not finish (`PAST_BOUND`)."""
    late = [i for i in e.get(PAST_BOUND) or () if i not in (e.get(NEVER_RUN) or ())]
    return ([never_run_said(e[NEVER_RUN])] if e.get(NEVER_RUN) else []) + ([
        f"the system ran its pinned check(s) {', '.join(map(str, late))} and they did not finish within "
        f"the time they were given — undecided"
        + (f"; {', '.join(map(str, d))} under the system's default bound, {PROBE_S} s, their issuer having "
           f"stated none (`bound_s`)" if (d := [i for i in e.get(UNDER_THE_DEFAULT) or () if i in late]) else "")]
        if late else [])


def unaccounted_for(task, per_criterion: Sequence[Mapping], by_hand: bool, validator_id,
                    internal: bool = False, dirs: Iterable[tuple[str, object]] = (),
                    parts: Mapping[str, Sequence[Criteria]] | None = None, departs: bool = False) -> dict[str, list[str]]:
    """{criterion: [what this report did not account for]} — ONE owner for that question.

    Four sources, one answer: the behaviours the report itself named and did not probe
    (`underprobed`), a criterion it gives a word neither pass nor fail, the procedure the CONTRACT
    pinned and the report skipped, and the pinned procedure of every part `parts` names under the
    criterion it is mapped to (`unrun_parts`) — the probes that once REFUTED this node the system runs
    itself, and one it could not run leaves its criterion ⊥ (`with_engine_observations`). They
    are ways of saying the same thing — a conjunct nobody decided has no value (§2.3): no pass, and
    no FAIL either, which names only what was refuted (Inv-3) — and they lived as appended blocks inside a
    verdict recorder that had grown past the size the suite's FORM ratchet holds at zero. That
    ratchet is not decoration: a rule appended to a long function is a rule nobody finds later.

    The one exemption is the canon's own degenerate case: on an INTERNAL node (its Del is its
    parent's) §10.3 has the executor self-verify, and the guarantee is the validation of the
    public result ABOVE it. There is no seam, so there is no independent party whose procedure this
    would be — and demanding it there froze every internal node in VALIDATING, which is the worse
    defect. The demand stands wherever the verdict is somebody else's: every seam, every instrument.
    """
    # …a behaviour named and observed by nothing leaves its criterion ⊥ whether or not a pinned check ran whole (§2.3,
    # §12.8): the pin observes what it was built to observe, and one command observing several behaviours says so by
    # its `behaviour` labels. The exemption that passed such a criterion on its pin (coreutils, 2026-10-10: `\0NNN`, a
    # mid-line `\r`, LANG variants the pin did exercise, unlabelled) was cured by the label, not by a pass
    gaps = underprobed(per_criterion)
    # …and an exact check the SYSTEM ran and left unfinished in the time it was given (`with_engine_observations`): it
    # decided nothing in finite time (A1 (i)), whoever validates — no PASS over it, and no FAIL either: an honest slow
    # check is no defect of the work (the first form landed it in `failed_criteria` and reworked honest work)
    for e in per_criterion or ():
        if late := _out_of_time(e):
            gaps.setdefault(str(e.get("criterion")), []).extend(late)
        # …nor a pass observed on no delivered tree: the same ⊥, the report's to redo; nor what the report itself says
        # nothing observed (`UNOBSERVED`): that conjunct has no value (§2.3), so no pass over it — and no FAIL either,
        # which names only what was observed not holding (Inv-3)
        if gap := [*map(str, e.get(ON_NO_DELIVERY) or ()),
                   *(f"the report says nothing observed it: {b}" for b in unobserved_of(e))]:
            gaps.setdefault(str(e.get("criterion")), []).extend(gap)
    # …and a word neither pass nor fail refutes nothing: its criterion has no value (§2.3), so it is ⊥, never the FAIL
    # payload — that is what the report refuted (Inv-3, Thm 2). Read as a fail, a validator's `undecidable` went to
    # rework charged to the executor, who had nothing to fix
    for e in per_criterion or ():
        if (w := spoken_verdict(e.get("verdict"))) not in ("pass", "fail") and str(e.get("criterion")) not in gaps:
            gaps[str(e.get("criterion"))] = [f"the report leaves it {w or 'without a word'} and refutes nothing in it"]
    # …and one the validator calls `undecidable` itself is a defect of the criterion's TEXT (§11.2 form item (1)): its
    # author repairs it, no label or probe the validator adds does — what it named and did not probe is not asked of it
    gaps.update({c: [f"{AS_WRITTEN} — the validator: «{why}»"] for c, why in not_decidable_as_written(per_criterion).items()})
    # The internal-node exemption (§10.3) is narrowed to the case that HAS it: §10.3 lets an INTERNAL node
    # self-verify; at a seam independence is owed and a self-validation is not a verdict at all. The
    # caller guarantees that upstream today, and the repo's own recurring class is a rule that
    # holds at one door and not at the next — so it is checked here, where the rule lives.
    if task is None or (bool(by_hand) and internal and is_its_executor(task, validator_id)):
        return gaps
    words = {probe_id(c.name, p) for c in task.spec.criteria for p in c.check or () if p.in_words} | {
        probe_id(c.name, p) for cs in (parts or {}).values() for c in cs for p in c.check or () if p.in_words}
    # …said as the door it is said to takes it: a person at the hand door lists ids under `held`, he writes no observation
    # — and one he lists there under an entry with no note lacks the note, not the listing (`performed`)
    noteless = performed(task.spec.criteria, [{**e, "evidence": "-"} for e in per_criterion or ()
                                              if not str(e.get("evidence") or "").strip()], parts, True) if by_hand else set()
    form = "(`{'<criterion>': {'note': 'what you read and saw', 'held': ['<id>']}}`)"
    unlisted = (f" — no entry of this record lists it under `held`: name its id there, under the criterion it is "
                f"performed for {form}" if by_hand else " — no observation of the report's own names it, by its id or "
                "by exactly its behaviour, with `held: true`, a command and what it printed")

    def _unperformed(name: str, head: str, ids: Sequence[str]) -> None:
        for said, why in (([i for i in ids if i in noteless], f" — the entry listing it under `held` has no note: say "
                                                               f"there what you read and saw {form}"),
                          ([i for i in ids if i not in noteless], unlisted)):
            if said:
                gaps.setdefault(name, []).append(head + ", ".join(said) + why)
    # …and one an observation says did not hold is not «unperformed»: the truthful move over it is the criterion's FAIL
    _, failed = _words_read(task.spec.criteria, per_criterion, parts, bool(by_hand))
    for name, ids in unrun_pinned(task.spec.criteria, per_criterion, dirs, bool(by_hand), parts).items():
        if run := [i for i in ids if i not in words]:
            gaps.setdefault(name, []).append(
                "the procedure this criterion PINS was not run: " + ", ".join(run)
                + " — the contract fixed these before the work (Inv-1, §12.3); a pass that skips them "
                  "is a pass on a procedure invented at validation time")
        if seen := [i for i in ids if i in failed]:
            gaps.setdefault(name, []).append(
                "the procedure in words this criterion PINS was performed and shown not holding: " + ", ".join(seen)
                + " — an observed divergence is the criterion's fail (Inv-2): FAIL it")
        _unperformed(name, "the procedure in words this criterion PINS was not performed: ",
                     [i for i in ids if i in words and i not in failed])
    # …SAID AS IT IS: a probe the report shows but cannot be credited with is not a probe "not run" (GB_c_compiler_tmqn88552)
    _, why, bad = _part_reading(parts, per_criterion, dirs, task.spec.criteria, bool(by_hand))
    for name, ids in unrun_parts(parts, per_criterion, dirs, own=task.spec.criteria, by_hand=bool(by_hand)).items():
        # …nor one it shows run and NOT holding under a criterion it passes. Where the PASS is the person's own at a
        # node he checks himself it is his true PASS departing from AND, the split's denial carried to its decomposer
        # (§11.2 PASS, `parts_not_shown_holding`); anyone else's is no value over it (Inv-2)
        if failing := [i for i in ids if i in bad]:
            if not departs:
                gaps.setdefault(name, []).append(
                    "the pinned procedure of a part this criterion rests on ran over this delivery and the report has it "
                    "shown not holding: " + ", ".join(failing) + " — an observed divergence is the criterion's fail "
                    "(Inv-2); a PASS over it is its issuer's own, departing from the split (§11.2)")
            ids = [i for i in ids if i not in bad]
        _unperformed(name, "the procedure in words of a part this criterion rests on was not performed over this "
                           "delivery: ", [i for i in ids if i in words])
        ids = [i for i in ids if i not in words]
        if unseen := [i for i in ids if i not in why]:
            gaps.setdefault(name, []).append(
                "the pinned procedure of a part this criterion rests on was not run over this delivery — nothing of "
                "it (the system's row of it, or its command) appears in the report: " + ", ".join(unseen)
                + " — the part passed on its own earlier delivery; its result as it stands inside this one "
                  "is what this criterion decides (§11.3, §4.3)")
        if cited := [i for i in ids if i in why]:
            gaps.setdefault(name, []).append(
                "the pinned procedure of a part this criterion rests on appears in the report but cannot be credited: "
                + "; ".join(f"{i} — {' and '.join(dict.fromkeys(why[i]))}" for i in cited))
    return gaps
