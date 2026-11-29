"""A validation report read against the pinned procedure: what it accounts for, what it owes, and what it leaves.

`procedure.py` says what the procedure IS — a probe's identity and digest, what a contract must pin to be admitted,
where inputs are laid, what a round's files are, how an output is read against `expect`. This module reads a REPORT
over it: which pinned probes a report ran and cited (`canonical_citations`, `unrun_pinned`, `coverage`), which probes
refuted a criterion and stand as findings to re-run (`refuting_probes`, `merge_regression`, `unrun_regression`,
`unrerunnable`), what the system's own runs and the parts' checks add to it (`with_engine_observations`,
`with_part_observations`, `part_credit`), and what a ruling takes off (`pins_ruled_out`). Every question here starts
from a report or a regression set; nothing in `procedure.py` asks one back.
"""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from gfso.core.types import HOST, INPUTS_TOKEN, Criteria, Probe, unprojected
from gfso.core.graph.model import is_its_executor
from gfso.core.protocol.invariants import (ON_NO_DELIVERY, OVER_A_PASS, PAST_BOUND, SYSTEM_RAN, SYSTEM_UNDECIDED,
                                          UNDER_THE_DEFAULT,
                                          emits_a_constant,
                                          good_probes, probe_held, probes_of, spoken_verdict, underprobed)
from gfso.core.protocol.procedure import (PROBE_S, contains, finding_id, inputs_dir_name, inputs_token, layable_over,
                                          pinned_probes, probe_id, probe_key as _norm, procedure_digest, round_of,
                                          runs_a_past_build, same_probe, tokenized)


def canonical_citations(per_criterion: Sequence[Mapping], criteria: Sequence[Criteria],
                        parts: Mapping[str, Sequence[Criteria]] | None = None) -> list:
    """The report with each probe it cites by a spelling the system gave a pinned probe — the name of the directory its
    inputs were laid down in (`inputs_dir_name`), whichever separators the citation kept — cited by that probe's id, the
    node's own or a part's; a spelling two probes share is left as it came. Read once, where a report is recorded, so no
    reader spells it again: a validator citing the directory it ran from had 65 truthful PASS reports refused, part
    probes at a root among them, and its FAILs' runs of pinned probes filed as findings to re-run (E3, 2026-10-22)."""
    ids = {probe_id(c.name, p) for cs in [criteria or ()] + list((parts or {}).values()) for c in cs
           for p in (c.check or ()) if _norm(p.command)}
    by: dict[str, set[str]] = {}
    for pid in ids:
        by.setdefault(inputs_dir_name(pid), set()).add(pid)
    one = {d: next(iter(s)) for d, s in by.items() if len(s) == 1}

    def _cite(q):
        i = str(q.get("id", "")).strip()
        to = one.get(inputs_dir_name(i)) if i and i not in ids else None
        return {**q, "id": to} if to else q
    return [{**e, "probe": [_cite(q) for q in probes_of(e)]} if probes_of(e) else e for e in per_criterion or ()]


def _cited(name: str, cited: str) -> str:
    """The probe id a citation under criterion `name` names: `criterion#hash` as written, a bare hash read inside `name`,
    and the spellings the system itself gave the probe — the directory its inputs were laid down in
    (`inputs_dir_name`), or that name's `#` kept. A validator cited the directory it ran from, `Statements_and_control_flow
    _79bd1260`, and 65 truthful PASS reports over 7 rows were refused as not having run their pinned checks (E3, 2026-10-22)."""
    crit, sep, h = cited.rpartition("#")
    if sep:
        return f"{name}#{h}" if inputs_dir_name(crit) == inputs_dir_name(name) else cited
    pre = inputs_dir_name(name) + "_"
    return f"{name}#{cited[len(pre):]}" if cited.startswith(pre) and len(cited) > len(pre) else f"{name}#{cited}"


def _reported_ids(name: str, probes: Sequence[Mapping], dirs: Iterable[tuple[str, object]] = ()) -> set[str]:
    """The probe ids a report accounts for under criterion `name`: its cited ids — a bare hash read
    inside the criterion it is reported under — and, for each probe, the id of the command it ran.

    One owner for the three readers (pinned, regression, coverage): measured 2026-09-27, a validator
    cited pinned probes as `568a2aaa` and the pinned rule alone learned to read it, while the regression
    rule and the coverage count kept demanding `criterion#hash`."""
    out: set[str] = set()
    for p in probes:
        if (_id := str(p.get("id", "")).strip()):
            out.add(_cited(name, _id))
        # …AND BY THE COMMAND WHEN THE ID IS ABSENT. A report that ran the pinned command and
        # spelled no id has still run it; refusing it would teach the reader to paste ids
        # instead of commands, which is the fabrication this whole module exists against.
        out.add(probe_id(name, p))
        # …AND BY THE FINDING IT RE-RAN: a finding over a validator's own scratch file is named by that file's content
        # too (`finding_id`), read now, where the report's files stand
        out.add(finding_id(name, str(p.get("command", ""))))
        # …over this round's inputs directories too: a regression line is stored with them NAMED, and a pinned
        # probe with its own as `{inputs}`, so the command a validator ran over the directories laid down for it
        # this round is matched in both forms (`tokenized`).
        if dirs := tuple(dirs or ()):
            named = tokenized(str(p.get("command", "")), dirs)
            out.add(probe_id(name, {"command": named}))
            out.add(finding_id(name, named))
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


def performed(criteria: Iterable[Criteria], per_criterion: Sequence[Mapping], parts: Mapping | None = None,
              by_hand: bool = False) -> set[str]:
    """The ids of the checks in words — the node's own and its parts' — this report performed: ONLY by an observation
    bound to one by its own id. A model's entry cites the id on a probe of the validator's own — a command with what it
    must show, one that can come out false, and no run or citation of any command pin of the node or its parts; a hand
    record (§10.2: the check is the evaluation whoever performs it; `record_verdict`) cites the id under an entry with
    evidence. Never by a label: a command pin sharing the behaviour's words, cited from the system's run as the packet
    asks, decided the check in words with it (outside critic over 6ab2a458). Performed, every copy is (`words_copies`)."""
    copies, pins = words_copies(criteria, parts), [(i, p) for i, p in _every_check(criteria, parts) if _norm(p.command)]
    hashes: dict[str, set[str]] = {}
    for pid in copies:
        hashes.setdefault(pid.split("#")[-1], set()).add(pid)
    def _names(q) -> set[str]:
        i = str(q.get("id", "")).strip()
        return {i} if i in copies else hashes.get(i, set()) if len(hashes.get(i, ())) == 1 else set()
    def _a_pin(q) -> bool:          # …the system's run, or the validator's run or citation, of a command pin
        cmd = re.sub(r"\{inputs:[^}]*\}", INPUTS_TOKEN, str(q.get("command") or ""))
        return bool(q.get(SYSTEM_SAW)) or any(str(q.get("id", "")).strip() in (i, i.split("#")[-1])
                                               or _norm(cmd) == _norm(p.command) for i, p in pins)
    out: set[str] = set()
    for e in per_criterion or ():
        hand = by_hand and str(e.get("evidence") or "").strip()
        for q in (probes_of(e) if hand else good_probes(e)):
            # …never one its own report says did not hold
            if probe_held(q.get("held")) is not False and (hand or not (
                    emits_a_constant(str(q.get("command") or "")) or _a_pin(q))) and (ids := _names(q)):
                out |= {c for i in ids for c in copies[i]}
    return out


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


def orphaned_regression(criteria: Iterable[Criteria], regression: Mapping) -> dict[str, list[str]]:
    """{criterion name no longer in the contract: [the probes that once refuted it]}.

    The regression set is keyed by criterion NAME, and a plan repair may rename or replace the
    criterion — which is a NORMAL path here, not a corner: a FAIL that indicts the decomposition is
    answered by repairing it. The obligation then evaporates silently: nothing matches the new
    name, nothing is demanded, and the node passes over a repair that was never re-observed.

    It cannot be fixed by demanding the probe against a criterion that no longer exists — the
    contract legitimately moved. So it is SAID instead: an orphaned refutation is residue, named in
    the closure, exactly like the behaviour outside the pinned set. Found by an outside reviewer
    the day this landed; the silent version is the one this whole change exists against.
    """
    have = {_norm(c.name) for c in (criteria or ())}
    return {name: [p.get("id") for p in probes]
            for name, probes in (regression or {}).items() if _norm(name) not in have}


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


def without_past_builds(regression: Mapping) -> dict[str, list[dict]]:
    """The regression set less the findings that run a past round's build (`runs_a_past_build`) — read so wherever the
    set is demanded, so one filed before this rule stops failing the node too."""
    return {c: kept for c, ps in (regression or {}).items()
            if (kept := [p for p in ps if not runs_a_past_build(str(p.get("as_run") or p.get("command") or ""))])}


#: what marks a probe that records an act of the SYSTEM's own over the delivery — its build, its copy — failed: the
#: delivery's FAIL with its cause, never a finding that stands (`refuting_probes`). The next delivery's own build and
#: copy are its re-check: kept, a failed `make` was demanded of a redelivery whose tree had no Makefile any more, and
#: only an issuer lifted it (critic over 909e417)
SYSTEMS_ACT = "systems_act"
#: on a probe the system marked `held: false` by running it itself, not by the report's word
SYSTEM_SAW = "system_saw"


def refuting_probes(per_criterion: Sequence[Mapping], dirs: Iterable[tuple[str, object]] = (),
                    texts: Mapping[str, str] | None = None) -> dict[str, list[dict]]:
    """{criterion: [the probes that REFUTED it this round]} — the regression set's new members, each with the text of
    the criterion it refuted as the run validated it (`texts`), which the issuer reads when he rules on it.

    What contact found is bought with the run (§9.9 verify-vs-explore), and dropping it after
    paying is what makes the next round pay again: the executor fixes what was named, the next
    validator writes its own probes, and the same defect walks back in unobserved.

    It is kept as the NODE's history, deliberately not folded into the criterion. The pinned
    procedure is the ISSUER's pre-registered claim (Inv-1, §12.14) and growing it silently at
    validation time would be the contract moving under the executor — the very thing pre-registration
    forbids; an issuer who wants a finding made permanent promotes it with `edit_criteria`, and
    `claim_drift` then shows the promotion. Only refuting probes enter: a passing exploration tells
    a later round nothing it must re-run.
    """
    out: dict[str, list[dict]] = {}
    for e in per_criterion or ():
        if spoken_verdict(e.get("verdict")) != "fail":
            continue
        name = _norm(e.get("criterion"))
        probes = probes_of(e)
        # …nor, beside a probe the entry says did not hold, one it says nothing of: the entry named its refutation, and its
        # own run that matched was filed as one, a shorthand of it standing six rounds (`cat-integrated#2bd5e0d5`,
        # GB_coreutils_tnyzqh948: the run printed vT-same, the report wrote a line that creates no file)
        # …the report's own word: the system's mark on a pin it ran (`with_engine_observations`) names nothing of the rest
        named = any(probe_held(p.get("held")) is False and not p.get(SYSTEM_SAW) for p in probes)
        # …never one the report says HELD (a part's pinned check), nor one of a split run that passed its share
        # (`share`, `validate._fold`); unmarked, a root FAIL with 1 refuting probe of 1,336 grew the store by hundreds a
        # round to 1,414 findings (GB_sql_database_tmxu0n436, 2026-10-15). An unsaid probe of the failing entry is
        # kept: the validator says `held` only of a part's pinned check, never of its own probes
        for p in probes:
            if (not _norm(p.get("command", "")) or probe_held(p.get("held")) is True or p.get("share") == "pass"
                    or p.get(SYSTEMS_ACT) or p.get(NOT_REFUTING) or (named and probe_held(p.get("held")) is None)
                    or (e.get(OVER_A_PASS) and not p.get(SYSTEM_SAW))):
                continue
            # …AS RUN, with this round's inputs directories NAMED rather than spelled: normalizing a multi-line
            # program onto one line left a command no shell runs, and the round's directory is gone the next round
            # — shown that way, the next validator ran its own version and nothing matched (automatic json_parser,
            # 2026-09-28: one pass refused three times). The id is over the named form, so a later round that runs
            # the line over its own directory matches it by command as well as by id.
            run = tokenized(str(p.get("command", "")), dirs)
            if runs_a_past_build(run):     # this round's inputs directories are named by now, never this
                continue
            cited = str(p.get("id", "")).strip()
            out.setdefault(name, []).append(
                {"id": finding_id(name, run), "behaviour": _norm(p.get("behaviour", "")) or "found by contact",
                 "command": _norm(run), "as_run": run, "seen": str(p.get("command", "")),
                 "cited": (cited if "#" in cited else f"{name}#{cited}") if cited else "",
                 "expect": _norm(p.get("expect", "")),
                 **({"refuted_text": texts[name]} if name in (texts or {}) else {})})
    return out


#: what a report's probe says of a standing finding it re-ran as filed: why it refutes no criterion, beside what it printed
NOT_REFUTING = "not_refuting"
#: …run as filed: from the directory it was asked to run in, and nothing else around it
_IN_A_DIRECTORY = re.compile(r"""^(?:cd (?:"[^"]*"|'[^']*'|\S+) && )+""")


def _in_any_directory(command) -> str:
    return _IN_A_DIRECTORY.sub("", _norm(command))


def plan_pins(plan: Mapping[str, Sequence[Criteria]]) -> list[tuple[str, Probe]]:
    """[(id, check)] of every check the plan runs ({criterion: criteria}; a check a ruling lifted is no longer in it)."""
    return [(probe_id(c.name, p), p) for cs in (plan or {}).values() for c in cs for p in c.check or () if _norm(p.command)]


def findings_not_reproduced(per_criterion: Sequence[Mapping], regression: Mapping, plan: Mapping[str, Sequence[Criteria]],
                            dirs: Iterable[tuple[str, object]] = ()) -> list[tuple[str, str, dict]]:
    """[(criterion, finding id, what the report said)] — each standing finding of a validator's own this report re-ran AS
    FILED, showed what it printed and said why it refutes no criterion. A finding is his claim about the work, not a
    criterion (§2.2, §12.8): it stands while the next independent run reproduces it. A check of the plan (`plan`:
    {criterion: criteria}), and a run the report says did not hold or did not run, is not such a finding."""
    pins = plan_pins(plan)
    out = []
    for e in per_criterion or ():
        name = _norm(e.get("criterion"))
        for f in (regression or {}).get(name, ()):
            if any(runs_pin(f, i, p) for i, p in pins):
                continue
            filed = _in_any_directory(f.get("as_run") or f.get("command"))
            for p in probes_of(e):
                if (p.get(NOT_REFUTING) and _norm(p.get("printed")) and p.get("ran") is not False
                        and probe_held(p.get("held")) is not False and f.get("id") in _reported_ids(name, [p], dirs)
                        and filed and filed == _in_any_directory(tokenized(str(p.get("command", "")), dirs))):
                    out.append((name, f["id"], {"why": str(p[NOT_REFUTING]), "printed": str(p["printed"])}))
                    break
    return out


def merge_regression(stored: Mapping, found: Mapping) -> dict[str, list[dict]]:
    """The node's regression set, grown by this round and never shrunk (dedup by probe id)."""
    out = {k: list(v) for k, v in (stored or {}).items()}
    for name, probes in (found or {}).items():
        have = {p.get("id") for p in out.get(name, ())}
        # …and a re-run of a standing finding — the report cites its id — under a reworded command is that finding,
        # standing already: filed under a fresh id, 605 of 1,467 entries were such re-runs, chains six deep
        # (GB_sql_database_tmxu0n436, 2026-10-15)
        held_ids = have | {str(i).split("#")[-1] for i in have}
        out.setdefault(name, []).extend(p for p in probes if p.get("id") not in have and not (
            p.get("cited") and (p["cited"] in held_ids or str(p["cited"]).split("#")[-1] in held_ids)))
    return out


def without_retired(regression: Mapping, retired: Iterable[Mapping]) -> dict[str, list[dict]]:
    """The regression set less the findings an issuer's ruling retired, each named by its criterion and id.

    A finding speaks to its CRITERION, and only the issuer's signature decides that criterion (§10.2: the check is the
    validator's, the signature the issuer's) — so only his ruling, naming it, retires it (`engine.findings`).
    Every proxy for that ruling misfired: keyed by node, root.pp carried 271 findings across rewrites of what they
    refuted (GB_c_compiler_tmp5cb096); keyed by the packet's version, a deadline extension erased them all; keyed by the
    criterion's text, an accepted challenge leaving the text as it was kept the disputed finding demanded and the node
    stuck, while one retyped full stop wiped an undisputed criterion's every finding (critics over f0584f3, ca228e0)."""
    gone = {(_norm(r.get("criterion")), r.get("id")) for r in retired or ()}
    return {k: kept for k, v in (regression or {}).items()
            if (kept := [p for p in v if (_norm(k), p.get("id")) not in gone])}


def without_pinned_runs(regression: Mapping, pinned: Mapping[str, str]) -> dict[str, list[dict]]:
    """The regression set less the RUNS OF PINNED PROBES — any the node's contract has carried, in force or since
    withdrawn. It holds the validator's OWN findings: a pinned probe in force is demanded every round anyway
    (`unrun_pinned`), and a run of it under a second id was a second demand no report could meet — one probe
    entry carries one id (automatic json_parser, 2026-09-28: one pass refused three times). A withdrawn one's
    refutation was, by the issuer's revision, of the probe and not of the artifact; kept, it failed the node on
    every later round and the accepted challenge came back in a loop."""
    return {k: [p for p in v if pinned_run(p, pinned or {}, k) is None] for k, v in (regression or {}).items()}


def pinned_run(p: Mapping, pinned: Mapping[str, str], criterion: str = "") -> str | None:
    """The id of the pinned probe `p` is a run of — its id, or its command with the probe's own directory named
    `{inputs}` — else None. Only a probe of the same criterion: another criterion's pinned probe with the same
    command is a different obligation, and its withdrawal says nothing about this one's finding."""
    mine = {w: c for w, c in pinned.items() if not criterion or w.split("#")[0] == _norm(criterion)}
    for key in ("id", "cited"):
        if p.get(key) in mine:
            return str(p[key])
    cmd = str(p.get("as_run") or p.get("command", ""))
    return next((w for w, c in mine.items()
                 if inputs_token(w) in cmd and _norm(cmd.replace(inputs_token(w), INPUTS_TOKEN)) == _norm(c)), None)


def same_expectation(said: str, pinned: str) -> bool:
    """Is `said` what `pinned` expects, whole or one whole line of it? A substring is not: `rc=1` in `rc=10`, `ok` in
    `not ok` (critic over 9c51566). A finding's expectation is stored on one line (`refuting_probes`), so several lines
    of a pin are compared only as all of them."""
    said = _norm(said)
    return bool(said) and (said == _norm(pinned) or said in {_norm(line) for line in str(pinned or "").splitlines()})


def runs_pin(finding: Mapping, pid: str, pin: Probe) -> bool:
    """Does this finding say only what pinned check `pin` (id `pid`) says — its command, over its own inputs directory,
    and the pin's expectation? The same command with an expectation of the validator's own, or none said, is his
    reading of the work, not the pin's."""
    return same_expectation(finding.get("expect"), pin.expect) and _norm(pin.command) == _norm(
        str(finding.get("as_run") or finding.get("command") or "").replace(inputs_token(pid), INPUTS_TOKEN))


def _pins_lifted(crits: Sequence[Criteria], ruled: Iterable[Mapping], keeps_own: bool) -> set[str]:
    """The ids of the pinned checks in `crits` that `ruled` run (each within what it says stood then, `then`, where said)
    and their copies — or none where the criterion, with no pin of its own (`keeps_own`), would keep no check at all."""
    # …a reader's check among them: no ruling runs it (`runs_pin`), and it is a check the criterion keeps
    pins = [(probe_id(c.name, p), p) for c in crits for p in c.check or () if p.pins]
    gone = {same_probe(p) for i, p in pins for r in ruled
            if runs_pin(r, i, p) and ("then" not in r or same_probe(p) in r["then"])}
    return {i for i, p in pins if same_probe(p) in gone} if keeps_own or any(same_probe(p) not in gone for _, p in pins) else set()


def _pinned_criteria(criteria: Iterable[Criteria]) -> set[str]:
    return {_norm(c.name) for c in criteria or () if any(p.pins for p in c.check or ())}


def pins_ruled_out(parts: Mapping[str, Sequence[Criteria]], rulings: Iterable[Mapping], own: Iterable[Criteria]) -> dict[str, set[str]]:
    """{criterion of the whole: the ids of its parts' pinned checks these rulings take off it} — ONE decision of what a
    ruling lifts: under the criterion it names only, and never a criterion's last check."""
    pinned = _pinned_criteria(own)
    out = {}
    for name, crits in (parts or {}).items():
        mine = [r for r in rulings or () if _norm(r.get("criterion")) == _norm(name)]
        if mine and (ids := _pins_lifted(crits, mine, _norm(name) in pinned)):
            out[name] = ids
    return out


def without_pins(parts: Mapping[str, Sequence[Criteria]], gone: Mapping[str, set]) -> dict:
    """`parts` less `gone` (`pins_ruled_out`). The part's own contract stays as it settled."""
    out = {}
    for name, crits in (parts or {}).items():
        kept = (replace(c, check=tuple(p for p in c.check or () if probe_id(c.name, p) not in gone.get(name, ()))) for c in crits)
        if left := tuple(c for c in kept if c.check):
            out[name] = left
    return out


def findings_a_ruling_could_lift(regression: Mapping, parts: Mapping[str, Sequence[Criteria]], own: Sequence[Criteria]) -> list[str]:
    """The ids of the findings in `regression` that only say a pinned check of a part THEIR criterion rests on does not
    hold, a check none of `own` pins, and whose ruling that criterion's last check would not hold back."""
    mine = [(probe_id(c.name, p), p) for c in own or () for p in c.check or () if _norm(p.command)]
    named = [{**f, "criterion": k} for k, fs in (regression or {}).items() for f in fs
             if not any(runs_pin(f, i, p) for i, p in mine)]
    lifted = pins_ruled_out(parts, named, own)
    pins = {name: [(i, p) for c in crits for p in c.check or () if (i := probe_id(c.name, p)) in lifted.get(name, ())]
            for name, crits in (parts or {}).items()}
    return [f["id"] for f in named for name, ps in pins.items()
            if _norm(name) == _norm(f["criterion"]) and any(runs_pin(f, i, p) for i, p in ps)]


def unrun_regression(regression: Mapping, per_criterion: Sequence[Mapping],
                     dirs: Iterable[tuple[str, object]] = (), layable: Iterable[str] | None = None,
                     delivery: str | Path | None = None, *, standing) -> dict[str, list[str]]:
    """{criterion: [ids of once-refuting probes this PASS did not re-run]}.

    A criterion that failed here before passes now only if the observation that refuted it was
    made again. Anything else is a pass over an untested repair.
    """
    verdicts, ran = _read_report(per_criterion, dirs)
    out: dict[str, list[str]] = {}
    for name, probes in (regression or {}).items():
        if verdicts.get(_norm(name)) != "pass":
            continue
        missing = [p["id"] for p in probes if p.get("id") not in ran.get(_norm(name), set())
                   and not unrerunnable(p, layable, delivery, standing=standing)]
        if missing:
            out[name] = missing
    return out


#: A word of a command that names a file by an absolute path — POSIX, or a Windows drive. A bare backslash begins no
#: path: `\n#endif` in a printf is an escape, and read as a rooted path it was "gone" on a Windows engine.
_ABSOLUTE = re.compile(r"^(?:/|[A-Za-z]:[\\/])")
#: The system tree every container of an execution carries (FHS): what a command reads there is the environment's.
_ENVIRONMENT = re.compile(r"^/(?:dev|proc|sys|usr|bin|sbin|lib|lib32|lib64|libx32|etc)(?:/|$)")


def unrerunnable(p: Mapping, layable: Iterable[str] | None, delivery: str | Path | None = None, *, standing) -> str:
    """Why a stored finding cannot be re-run as recorded — '' where it can. Such a finding is SHOWN, not demanded: a
    probe that cannot run decides nothing (A1 (i)), and demanding it holds the node `undecidable` whatever is repaired.

    Two ways. It reads the inputs of a probe the contract no longer pins: they are not laid down any more, as a finding
    orphaned by a rename. Or it names a file by an absolute path that is GONE here, now — neither it nor the directory
    it would sit in exists — outside the delivery's own tree, where a missing file is what the finding may be about:
    an earlier validation's pruned scratch (`root.pp_1791646628/dt/hh3.c`, GB_c_compiler_tmp5cb096). Read where the
    place holding it stands (`files_at`), when it is asked. A marker for "some validation's scratch" in its place made
    198 of that node's 271 findings advisory, most of them programs the validator wrote there that still stood and still
    ran (critic over f0584f3): a finding is demanded while it can run."""
    cmd = str(p.get("as_run") or p.get("command") or "")
    if layable is not None and set(re.findall(r"\{inputs:([^}]*)\}", cmd)) - set(layable):
        return "it reads the inputs of a probe the contract no longer pins"
    home = Path(str(delivery)).as_posix().rstrip("/") + "/" if delivery else None
    # a path under a pinned probe's inputs is laid down every round: never gone — cut whole, `{inputs:X}/tests/a.c`
    # left `/tests/a.c` behind, an absolute path that never existed
    gone = [w for w in re.split(r"[\s'\"=<>|;&()`]+", re.sub(r"\{inputs:[^}]*\}[^\s'\"=<>|;&()`]*", "", cmd))
            if _ABSOLUTE.match(w) and not (home and (Path(w).as_posix() + "/").startswith(home)) and _gone(w, standing)]
    return f"it names {', '.join(gone)}, which no longer exist here" if gone else ""


def _gone(path: str, standing) -> bool:
    """Is what `path` names gone? In a round, the round no longer standing and its content not in the system's record
    either (`standing`, asked of (the round's path, its name, `path`)) — kept as it makes and removes rounds and files
    findings, asked of no container; else neither it nor its directory there on this host: the
    base and what lies outside every place are this host's until the places and the base move into volumes. Under a
    system directory of the layout before each named its project, gone: no container mounts it, a re-run would not
    find it (`unprojected`)."""
    if unprojected(path):
        return True
    if (r := round_of(path)) is not None:
        return not standing((*r, path))
    # …the system tree of the environment a command runs in is never gone: asked of a Windows engine, `/dev/stdin` and
    # `/dev/null` did not exist, and a finding kept and laid whole went out raw to judge and executor alike — 429 of
    # one day's findings, c_compiler rows looping on lines no one could run (2026-10-30)
    if _ENVIRONMENT.match(Path(path).as_posix()):
        return False
    return not HOST.exists(path) and not HOST.exists(str(Path(path).parent))


def _cmd_key(command: str) -> str:
    """A command's identity whichever criterion it is reported under — the hash `probe_id` gives it."""
    return probe_id("", {"command": command}).split("#")[1]


def _cited_as(p: Mapping) -> str:
    return f"`{i}`" if (i := str(p.get("id", "")).strip()) else "its command"


def with_part_observations(parts: Mapping[str, Sequence[Criteria]], per_criterion: Sequence[Mapping],
                           criteria: Sequence[Criteria] = ()) -> list:
    """The report's entries, each pinned probe it cites written out in full — the node's own (`criteria`) and its parts':
    a citation `{id, held}` — the form the validator's packet asks for — given the pinned command, expectation and
    behaviour it names, and a criterion resting on a part probe another entry of the report observed given that
    observation. A criterion whose only procedure was a part probe carried by another run was refused for "no
    reproducible probe", and a validator invented one whose expectation then disagreed with the pinned one (finder over
    190f4db; GB_sql_database_tn03ao788); an own pin cited as the packet asks observed nothing once a pin no longer carried
    a criterion by having run (critic over 2b6c6e2). An entry with nothing to write out is returned as it came."""
    pinned = {probe_id(c.name, p): p for cs in (parts or {}).values() for c in cs for p in (c.check or ()) if _norm(p.command)}
    own = {probe_id(c.name, p): p for c in criteria or () for p in (c.check or ()) if _norm(p.command)}
    if not (pinned or own):
        return list(per_criterion or ())
    every = {**own, **pinned}
    # …an own pin's `expect` the report gave kept: where the system's run printed what its pinned `expect` — a substring
    # proxy — missed, the packet asks for one that is part of that output, and the pinned one written over it stored a
    # held pin over a line the system saw NOT printed (critic over b4129a7). A part's is the pinned one (GB_sql above)
    full = lambda q, pid: {**q, "command": every[pid].command, "behaviour": q.get("behaviour") or every[pid].behaviour,
                           "expect": q["expect"] if pid in own and str(q.get("expect") or "").strip() else every[pid].expect}
    cited = lambda q: str(q.get("id", "")).strip() in every and not _norm(q.get("command", ""))
    out = [{**e, "probe": [full(q, str(q["id"]).strip()) if cited(q) else q for q in probes_of(e)]}
           if any(cited(q) for q in probes_of(e)) else e for e in per_criterion or ()]
    if not pinned:
        return out
    # …never one the report says, anywhere and however cited, did not hold (one observation: `part_credit`)
    failed = {pid for e in out for q in probes_of(e) if probe_held(q.get("held")) is False
              for pid in pinned if str(q.get("id", "")).strip() in (pid, pid.split("#")[-1])}
    failed |= {pid for pid in pinned if same_probe(pinned[pid]) in {same_probe(pinned[x]) for x in failed}}
    seen = {str(q.get("id")): q for e in out for q in probes_of(e) if str(q.get("id", "")) in pinned
            and str(q.get("id")) not in failed and _norm(q.get("command", "")) and probe_held(q.get("held")) is True}
    lent = []
    for e in out:
        rests = [probe_id(c.name, p) for c in (parts or {}).get(str(e.get("criterion")), ()) for p in (c.check or ())]
        got = [seen[i] for i in rests if i in seen]
        if got and not probes_of(e):     # lent only to an entry that cites nothing itself
            e = {**e, "probe": got}
        # …and what such a probe observes is the behaviour the entry names, where it named none
        if not [b for b in (e.get("behaviours") or ()) if str(b).strip()] and                 (named := [q["behaviour"] for q in probes_of(e) if str(q.get("id", "")) in pinned and q.get("behaviour")]):
            e = {**e, "behaviours": named}
        lent.append(e)
    return lent


#: …and whether every one of them had its WHOLE bound (no budget cutting it): then the same tree times out again, and
#: asking the validation again only pays for the same ⊥ (`not_asked_again`)
PAST_WHOLE = "past_bound_whole"
#: a shell's exit when the command could not be run at all — not found, not executable: no observation of the delivery
NOT_RUN_RC = (126, 127)
#: the gap of a criterion its validator found not decidable as written (`not_decidable_as_written`), and its word
AS_WRITTEN, NOT_DECIDABLE = "not decidable as written", "not_decidable"
#: said first in a refusal no re-asked validation changes (`not_asked_again`) — read by the dispatcher, which stops asking
NOT_ASKED_AGAIN = "NOT ASKED AGAIN"
#: what each class a re-ask cannot change asks of the issuer — one owner, for the refusal and the issuer's question
PAST_ITS_BOUND = ("its check ran past all it could be given on this delivered tree — its own bound, or the validation's "
                  "whole budget where that is shorter — and would time out again: state the bound it needs (its "
                  f"`bound_s`, the default {PROBE_S} s with its build, at most the validation's own bound), re-pin it to "
                  "finish inside its bound, or cancel")
WRITTEN_AS = ("its words are decidable on no delivery — a defect of the criterion's text (§9.7, §11.2), not of the work: "
              "rewrite it so the delivery can decide it")
SYSTEM_COULD_NOT = ("the system's own run of its pinned check decided nothing on this delivery, twice, for a cause of "
                    "the system's (said beside it), not of the work: repair where the system runs it, or re-pin it to a "
                    "check the system can run there")


UNREACHED = ("nothing observed decides it on this delivery — the instrument could not reach it: say so; rewrite it "
             "decidable here, or re-present it")


def refused_why(per_criterion: Sequence[Mapping], criteria: Sequence[Criteria] = ()) -> list[str]:
    """For each criterion a refused report left undecided — the criterion, its validator's word, its evidence, and what
    that class asks of the node's issuer (`WRITTEN_AS`, `PAST_ITS_BOUND`, `UNREACHED`) — THE one rendering, for the
    machine issuer's question and the person's frontier at the lapse (§12.2: the bound hands the node over; Thm 11: with
    why). Read off the report's own words AND its gaps: a criterion the validator called `pass` with a behaviour it named
    and no labelled probe observed, or a pin it skipped, is undecided too — the class K-b grows, which read off the words
    alone reached the issuer as an empty list (critic over f73c2c2)."""
    asks = lambda e: (WRITTEN_AS if str(e.get("criterion")) in not_decidable_as_written([e]) else
                      PAST_ITS_BOUND if e.get(PAST_BOUND) and e.get(PAST_WHOLE) else
                      SYSTEM_COULD_NOT if e.get(SYSTEM_UNDECIDED) else UNREACHED)
    unseen, unrun = underprobed(per_criterion), unrun_pinned(criteria, per_criterion) if criteria else {}
    words = {probe_id(c.name, p) for c in criteria or () for p in c.check or () if p.in_words}
    out = []
    for e in per_criterion or ():
        c = str(e.get("criterion"))
        if spoken_verdict(e.get("verdict")) != "pass":
            out.append(f"{c} — {spoken_verdict(e.get('verdict')) or 'no word'}: "
                       f"«{str(e.get('evidence') or 'no evidence given').strip()[:400]}» — {asks(e)}")
        elif gap := [*(f"named and observed by no labelled probe: {b}" for b in unseen.get(c, ())),
                     *(f"pinned procedure in words not performed: {p}" if p in words else
                       f"pinned check not cited from the system's run: {p}" for p in unrun.get(c, ()))]:
            out.append(f"{c} — pass, undecided: {'; '.join(gap)} — {UNREACHED}")
    return out


def with_owed_behaviours(per_criterion: Sequence[Mapping], refused: Mapping | None) -> list:
    """The report's entries, each owing too the behaviours the refused report on THIS delivery named under its criterion
    — unless it refutes the criterion. Judged report by report, a retry that simply stopped naming the behaviour it was
    refused over passed (critic over f73c2c2: «sorts ascending and is stable under ties», the second named and dropped):
    which behaviours a criterion's words state does not shrink between two readings of one delivery (§2.3)."""
    named: dict[str, list[str]] = {}
    for e in (refused or {}).get("per_criterion") or ():
        if isinstance(e, Mapping):
            named.setdefault(_norm(e.get("criterion")), []).extend(
                str(b) for b in (e.get("behaviours") or ()) if str(b).strip())
    out = []
    for e in per_criterion or ():
        have = [str(b) for b in (e.get("behaviours") or ())]
        add = [b for b in dict.fromkeys(named.get(_norm(e.get("criterion")), ())) if b not in have]
        out.append({**e, "behaviours": have + add} if add and spoken_verdict(e.get("verdict")) != "fail" else e)
    return out


def not_asked_again(gaps: Mapping[str, Sequence[str]], per_criterion: Sequence[Mapping], refused_before: int = 0) -> str:
    """What a refusal over `gaps` says first where re-asking the validation cannot change it — every gap of a class no
    re-ask changes: a check past its whole bound, a criterion not decidable as written, or any mix of the two (§12.2: ⊥
    is no event; the bound hands the node to its issuer) — naming which criteria are which; else "". A check past its
    whole bound is MEASURED (the same tree times out again); «not decidable as written» is one validator's READING of the
    text, so it is spent only once a second run on this delivery read it so too (`refused_before`): one wrong reading
    stopped an auto run for its person with no second look (critic over f73c2c2)."""
    bound = {str(e.get("criterion")) for e in per_criterion or () if e.get(PAST_BOUND) and e.get(PAST_WHOLE)} & set(gaps)
    written = {c for c, b in gaps.items() if c not in bound and len(b) == 1 and str(b[0]).startswith(AS_WRITTEN)}
    # …and a pin the system's own run did not decide (N7): its cause is the system's — no shell, a copy not made, a
    # program missing where it runs —, the same on the next run, spent once a second run on this delivery met it too
    # (`refused_before`): re-asked to the end of VALIDATING's bound, auto paid a whole validation each round for it
    # (critic over N7). Only where the system's run is all that leaves it undecided: a gap the report left is its own
    system = {str(e.get("criterion")) for e in per_criterion or () if e.get(SYSTEM_UNDECIDED)
              and set(map(str, gaps.get(str(e.get("criterion")), ()))) <= set(map(str, e.get(ON_NO_DELIVERY) or ()))
              } & set(gaps) - bound - written
    if (written or system) and refused_before < 1:
        return ""
    if not gaps or set(gaps) != bound | written | system:
        return ""
    return (f"{NOT_ASKED_AGAIN}: no further validation of this delivered tree changes it — VALIDATING's bound hands the "
            f"node to its issuer (§12.2): " + "; ".join(f"{', '.join(sorted(cs))} — {asks}" for cs, asks in
                                                       ((bound, PAST_ITS_BOUND), (written, WRITTEN_AS),
                                                        (system, SYSTEM_COULD_NOT)) if cs))


def not_decidable_as_written(per_criterion: Sequence[Mapping]) -> dict[str, str]:
    """{criterion: the validator's evidence} for each criterion the report calls `not_decidable` — its words decidable
    on no delivery — none the system marked by its own run (past its bound, observed on no delivery: the system's ⊥).
    `undecidable` is not one: «I observed nothing deciding it» is the instrument's ⊥, which another validation cures —
    read as the text's, a delivery that did not build went to «rewrite the criterion» (critic over cc4da2d)."""
    return {str(e.get("criterion")): str(e.get("evidence") or "no reason given").strip()[:400]
            for e in per_criterion or () if spoken_verdict(e.get("verdict")) == NOT_DECIDABLE
            and not any(e.get(k) for k in (PAST_BOUND, ON_NO_DELIVERY))}


#: how the system's run of a pin stands (`the_systems_run`): it decides the criterion, or it printed text its `expect`
#: — a substring proxy — does not match, which the validator reads
DECIDED, PRINTED = "decided", "printed"


def the_systems_run(p: Probe, o: Mapping | None) -> str | None:
    """How the system's run `o` of pin `p` on the delivery stands — THE one reading, for the record and the packet:
    DECIDED (it matched; or it printed otherwise where that is the delivery's FAIL — an exact pin, a program the
    delivery lacks), PRINTED (not exact, printed some text with no part of its `expect`: the proxy missed, and the
    output is the observation the validator decides from, §10.2), or None (no run, past its bound, printed nothing, a
    program the shell did not find: nothing a reader decides from)."""
    if not o or o.get("matched") not in (True, False):
        return None
    if o["matched"] is True or p.exact or delivery_lacks(o):
        return DECIDED
    return PRINTED if o.get("rc") not in NOT_RUN_RC and str(o.get("printed") or "").strip() else None


def undecided_why(o: Mapping) -> str:
    """Why the system's run `o` of a pin decided nothing (`the_systems_run` None over a row) — its reason, one wording
    for the record and the packet."""
    if "matched" not in o:
        return str(o.get("note") or "not run")
    return (f"exited {o.get('rc')}: the shell could not run the program it names" if o.get("rc") in NOT_RUN_RC
            else "printed nothing")


def _resting_on(criteria: Sequence[Criteria], parts: Mapping | None) -> dict[str, list[str]]:
    """{criterion (normalized): the ids of the pins it rests on} — its own, and a part's read at its parent."""
    rests: dict[str, list[str]] = {}
    for k, cs in [*((c.name, (c,)) for c in criteria or ()), *(parts or {}).items()]:
        rests.setdefault(_norm(k), []).extend(probe_id(c.name, p) for c in cs for p in (c.check or ()))
    return rests


def _as_reported(e: Mapping, rests: Mapping, held: set, pinned: Mapping) -> dict:
    """Entry `e` with the system's marks alone: a report cannot ⊥ its own FAIL nor speak as the system — and a citation
    of a pin the system's run matched (`held`) is that run (`SYSTEM_RAN`), no command the role ran: a pin resting on THIS
    entry's criterion, cited as itself — another criterion's id under a command of the role's own carried a PASS nobody
    ran (critic over N7)."""
    e = {k: v for k, v in e.items() if k not in (PAST_BOUND, PAST_WHOLE, UNDER_THE_DEFAULT, OVER_A_PASS, ON_NO_DELIVERY,
                                                 SYSTEM_UNDECIDED)}
    if not probes_of(e):
        return e
    mine = [pid for pid in rests.get(_norm(e.get("criterion")), ()) if pid in held]
    own = lambda q, pid: cites(q, pid, pinned[pid]) and _norm(q.get("command")) in ("", _norm(pinned[pid].command))
    return {**e, "probe": [{**{k: v for k, v in q.items() if k not in (SYSTEM_SAW, SYSTEM_RAN)},
                            **({SYSTEM_RAN: True} if any(own(q, pid) for pid in mine) else {})} for q in probes_of(e)]}


def with_engine_observations(per_criterion: Sequence[Mapping], criteria: Sequence[Criteria],
                             parts: Mapping[str, Sequence[Criteria]] | None, observed: Mapping | None,
                             edited: Sequence[str] = ()) -> list:
    """The report with what the system itself observed of its pinned probes (`observed`: {probe id: {matched,
    out, note}}, `validate._observe_pins`) put where every reader of `held` reads it: a probe it saw print other than
    its `expect` did NOT hold — each citation of it, by id or bare hash, says `held: false`, and every entry of a
    criterion resting on it or on a copy of it (`same_probe`), the node's own or through a part, is a `fail` citing it
    with what it printed (Inv-2, §12.8: an observed divergence is that criterion's fail; Inv-3). Matched, the report
    stands as it came. One whose run decided nothing (`the_systems_run` None over its row: not run, past its bound,
    printed nothing, a program the shell did not find) leaves every criterion resting on it ⊥ with the system's reason
    (`PAST_BOUND` past its bound, else `ON_NO_DELIVERY`): a run the system could not make decides nothing (A1 (i)), and
    the role's own run of it is another instrument than the one the record names — its citation or `held` there counts
    for nothing (N7). Only a FAIL the validator showed with its own evidence stands: a refutation is the text's, not
    the pin's. A `held: false` is never raised. A door with no system run has no rows here, and the role stays the
    instrument. A pin not `exact` the system saw print no part of its `expect`: `_reproduced`. `edited`: the delivered
    files the judge changed in its copy beyond what the pinned checks change — a PASS the system's run does not decide
    is then ⊥."""
    pinned = {probe_id(c.name, p): p for cs in [criteria or ()] + list((parts or {}).values()) for c in cs
              for p in (c.check or ()) if _norm(p.command)}
    seen = {pid: o for pid, o in (observed or {}).items() if pid in pinned}
    rests = _resting_on(criteria, parts)
    _the_reports = lambda e: _as_reported(e, rests, held, pinned)

    def _copies(seen: dict) -> dict:   # every id one observation is of (`same_probe`)
        seen_as = {same_probe(pinned[pid]): o for pid, o in seen.items()}
        return {pid: seen_as[same_probe(p)] for pid, p in pinned.items() if same_probe(p) in seen_as}
    # …an exact pin that printed otherwise, or any pin whose shell said the program it names in the delivery is not there:
    # the delivery's FAIL. A pin not exact that printed some text but no part of what it pins holds a pass only on what
    # the report cites it printing (`_reproduced`); one whose run decided nothing — not run, past its bound, printed
    # nothing, a bare-named program the shell did not find — is the system's ⊥, never the role's run (A1 (i), N7)
    off = _copies({pid: o for pid, o in seen.items() if o.get("matched") is False
                   and the_systems_run(pinned[pid], o) == DECIDED})
    unshown = {pid: o for pid, o in _copies({pid: o for pid, o in seen.items()
                                              if the_systems_run(pinned[pid], o) == PRINTED}).items() if pid not in off}
    held = {pid for pid, o in _copies(seen).items() if o.get("matched") is True}
    unseen = {pid: o for pid, o in _copies({pid: o for pid, o in seen.items()
                                            if the_systems_run(pinned[pid], o) is None}).items()
              if pid not in off and pid not in unshown and pid not in held
              and the_systems_run(pinned[pid], seen.get(pid)) is None}
    if not (off or unshown or unseen or edited):
        return [_the_reports(e) for e in per_criterion or ()]
    decided = held | set(off) | set(unshown)
    named = lambda q: next((pid for pid in off if str(q.get("id", "")).strip() in (pid, pid.split("#")[-1])), None)
    out = []
    for e in per_criterion or ():
        e = _the_reports(e)
        probes = [{**q, "held": False, SYSTEM_SAW: True} if named(q) else q for q in probes_of(e)]
        on = list(dict.fromkeys(rests.get(_norm(e.get("criterion")), ())))
        if hit := [pid for pid in on if pid in off]:
            why = [f"the system ran pinned check {pid} itself and it printed {off[pid].get('out', '')!r}, not "
                   f"{'the whole output' if pinned[pid].exact else 'what'} it pins, {pinned[pid].expect!r}" for pid in hit]
            cited = {named(q) for q in probes}
            e = {**e, **({OVER_A_PASS: True} if spoken_verdict(e.get("verdict")) != "fail" else {}), "verdict": "fail", "evidence": " | ".join(why + [str(e["evidence"])] if e.get("evidence") else why),
                 "divergences": [*why, *(e.get("divergences") or ())],
                 "probe": probes + [{"id": pid, "behaviour": pinned[pid].behaviour, "command": pinned[pid].command,
                                     "expect": pinned[pid].expect, "held": False, SYSTEM_SAW: True} for pid in hit if pid not in cited]}
        elif (blind := [pid for pid in on if pid in unseen]) and not (
                spoken_verdict(e.get("verdict")) == "fail" and str(e.get("evidence", "")).strip()):
            # …a check whose system's run decided nothing — past its own bound, not run, printed nothing — leaves its
            # criterion ⊥, and no PASS over it (Inv-2): read as the validator's word, a looping delivery hid from the
            # system's FAIL (security's critic, 2026-10-31), and the role re-ran a suite the system had not decided (N7,
            # traced r1). It only LOWERS a pass: a FAIL the validator showed with evidence is a decision this absence
            # does not undo
            late = [pid for pid in blind if unseen[pid].get("timed_out")]
            why = [f"the system ran {'exact ' * pinned[pid].exact}pinned check {pid} itself and it "
                   f"{unseen[pid].get('note')}: undecided" for pid in late]
            other = [f"the system's own run of {'exact ' * pinned[pid].exact}pinned check {pid} did not decide it "
                     f"({undecided_why(unseen[pid])}): undecided — the system re-runs it or its issuer re-bounds or "
                     f"re-pins it; the validator's run of it is not the system's" for pid in blind if pid not in late]
            e = {**e, "verdict": "undecidable", "probe": probes,
                 **({PAST_BOUND: late, PAST_WHOLE: all(unseen[pid].get("whole") for pid in late)} if late else {}),
                 **({UNDER_THE_DEFAULT: d} if (d := [pid for pid in late if unseen[pid].get("bound_supplied")]) else {}),
                 **({ON_NO_DELIVERY: other, SYSTEM_UNDECIDED: [pid for pid in blind if pid not in late]} if other else {}),
                 "evidence": " | ".join(why + other + [str(e["evidence"])] if e.get("evidence") else why + other)}
        else:
            if probes:
                e = {**e, "probe": probes}
            if blind := [f"the system's own run of {'exact ' * pinned[pid].exact}pinned check {pid} did not decide it "
                         f"({undecided_why(unseen[pid])}): the FAIL stands on the validator's own evidence"
                         for pid in on if pid in unseen]:
                e = {**e, "evidence": " | ".join([str(e["evidence"])] + blind if e.get("evidence") else blind)}
        e = _reproduced(e, [pid for pid in on if pid in unshown], unshown, pinned)
        # …and where the judge changed a delivered file in its copy, its PASS stands only where the system's own run
        # decided the criterion: what it observed beyond that was observed on no delivered tree
        if edited and spoken_verdict(e.get("verdict")) == "pass" and not (on and set(on) <= decided):
            e = _on_no_delivery(e, [f"the validator changed delivered file(s) in its copy that no pinned check changes "
                                    f"when the system runs it ({', '.join(edited)}), and the system's own run of the "
                                    f"pinned checks does not decide this criterion: the instrument's defect, not the "
                                    f"executor's — undecided"])
        out.append(e)
    return out


def _reproduced(e: dict, unshown: list, seen: Mapping, pinned: Mapping) -> dict:
    """`e`, or — where it passes over pins (`unshown`, not `exact`) the system's run on the delivery printed no part of
    (`seen`) — ⊥ for its criterion (`ON_NO_DELIVERY`): a pass whose cited `expect` that same run does not show either was
    observed on no delivered tree — a judge's copy it changed, state an earlier probe of its left. Not a FAIL: an
    `expect` in words shows in no output, and the judge reads it over the system's run."""
    if spoken_verdict(e.get("verdict")) != "pass":
        return e
    gone = [pid for pid in unshown if not any(cites(q, pid, pinned[pid]) and contains(seen[pid].get("printed", ""),
                                                                                      q.get("expect"))
                                              for q in probes_of(e))]
    return e if not gone else _on_no_delivery(e, [
        f"the system ran pinned check {pid} on the delivery and it printed {seen[pid].get('out', '')!r}, which shows "
        f"neither {pinned[pid].expect!r} nor what the report cites it printing: undecided" for pid in gone])


def cites(q: Mapping, pid: str, p: Probe) -> bool:
    """Does report probe `q` cite pinned check `pid` (`p`) — by its id, its bare hash, or its command?"""
    return str(q.get("id", "")).strip() in (pid, pid.split("#")[-1]) or _norm(q.get("command")) == _norm(p.command)


def _on_no_delivery(e: dict, why: list) -> dict:
    """`e` as ⊥ for its criterion, `why` its reasons (`ON_NO_DELIVERY`): a pass observed on no delivered tree."""
    return {**e, "verdict": "undecidable", ON_NO_DELIVERY: why,
            "evidence": " | ".join(why + [str(e["evidence"])] if e.get("evidence") else why)}


#: a shell's word that a program a check names by a path — in the delivery, not rooted — is not there or will not run
_LACKS = re.compile(r"(?:^|[\s:])(?!/)[^\s:/]*/[^\s:]*: (?:No such file or directory|Permission denied)", re.M)


def delivery_lacks(o: Mapping) -> bool:
    """Did a check's 126/127 come from the delivery lacking the program it names by a path (`./prog`)? — its FAIL, as an
    exact pin's. A bare name the shell did not find (`check: command not found`) observed nothing of the delivery."""
    return o.get("rc") in NOT_RUN_RC and bool(_LACKS.search(str(o.get("printed") or "")))


def _citable(known: Mapping) -> tuple[dict, dict, dict]:
    """The ways a citation names a pinned probe — by bare hash, by command over its own inputs directory — and each
    probe's copies (`same_probe`), over every probe a report may cite."""
    by_hash: dict[str, set[str]] = {}
    by_cmd: dict[str, set[str]] = {}
    copies: dict[tuple, set[str]] = {}
    for pid, (c, p) in known.items():
        copies.setdefault(same_probe(p), set()).add(pid)
        by_hash.setdefault(pid.split("#")[-1], set()).add(pid)
        by_cmd.setdefault(_cmd_key(p.command.replace(INPUTS_TOKEN, inputs_token(pid))), set()).add(pid)
    return by_hash, by_cmd, copies


def _named_by(p: Mapping, known: Mapping, by_hash: Mapping, by_cmd: Mapping, dirs: tuple) -> tuple[set, set]:
    """(every probe a citation could mean, the ones it names): its full id names one; else hash and command together."""
    i, cmd = str(p.get("id", "")).strip(), str(p.get("command", ""))
    h = set() if "#" in i else by_hash.get(i, set())
    m = {x for k in {_cmd_key(cmd), _cmd_key(tokenized(cmd, dirs))} for x in by_cmd.get(k, ())} if _norm(cmd) else set()
    return h | m, {i} if i in known else (h & m) or (h | m)


def part_credit(parts: Mapping[str, Sequence[Criteria]], per_criterion: Sequence[Mapping],
                dirs: Iterable[tuple[str, object]] = (), own: Sequence[Criteria] = ()) -> tuple[set[str], dict[str, list[str]]]:
    """(the parts' pinned probes this report shows holding, {demanded part probe it cannot credit: why}) — `_part_reading`."""
    return _part_reading(parts, per_criterion, dirs, own)[:2]


def _part_reading(parts: Mapping[str, Sequence[Criteria]], per_criterion: Sequence[Mapping],
                  dirs: Iterable[tuple[str, object]] = (), own: Sequence[Criteria] = ()) -> tuple[set, dict, set]:
    """(the parts' pinned probes this report shows holding over the delivery, {demanded part probe it names but cannot
    credit: why}, the ones it shows not holding) — THE one reading of a part probe's credit: "was it run"
    (`unrun_parts`), "was it shown holding" (`parts_not_shown_holding`), the refusal's words (`unaccounted_for`) and
    what an unmap's record says of its part (`parts_read`) all read this.

    ONE OBSERVATION, HOWEVER IT IS CITED: a part's probe — its command, its expectation, this delivery — is one fact
    whichever criterion of the whole rests on it. A citation names it by its full id, by a bare hash only it has, or by
    its exact command (over its own inputs directory); one naming two demanded probes — two parts', or the whole's own
    and a part's — names neither. Named with `held: true` anywhere, or with no `held` under a criterion the report
    passes that rests on it, and nowhere reported `held: false` nor cited without `held: true` under a criterion it does not pass, it was
    observed holding for every criterion that rests on it. Credited across criteria only by full id with `held: true`,
    the c_compiler root (GB_c_compiler_tmqn88552) had 17 reports refused, four of which ran every part probe and cited
    each once by bare hash or command — and the refusal said they "were not run"."""
    demanded = {probe_id(c.name, p): (c, p) for cs in (parts or {}).values() for c in cs for p in (c.check or ())
                if _norm(p.command)}
    known = {**{probe_id(c.name, p): (c, p) for c in own or () for p in (c.check or ()) if _norm(p.command)}, **demanded}
    by_hash, by_cmd, copies = _citable(known)
    dirs = tuple(dirs or ())
    # which part probes each criterion of the whole RESTS on: a passed criterion vouches, without `held`, only for those —
    # a command met under an unrelated criterion that passes (its own exploration, "3 failed") is no observation of it
    # …and on its OWN pinned probes: cited there it is their run (`unrun_pinned`), so of every copy of them a part carries
    # — which the packet no longer lists again (critic over the probe identity, 2026-10-27)
    rests: dict[str, set[str]] = {}
    for k, cs in [*(parts or {}).items(), *((c.name, (c,)) for c in own or ())]:
        rests.setdefault(_norm(k), set()).update(probe_id(c.name, p) for c in cs for p in (c.check or ()) if _norm(p.command))
    good: set[str] = set()
    bad: set[str] = set()
    why: dict[str, list[str]] = {}
    for e in per_criterion or ():
        name, verdict = _norm(e.get("criterion")), spoken_verdict(e.get("verdict"))
        for p in probes_of(e):
            cand, named = _named_by(p, known, by_hash, by_cmd, dirs)
            if len({same_probe(known[x][1]) for x in named}) > 1:
                for pid in named & set(demanded):
                    why.setdefault(pid, []).append(f"cited by {_cited_as(p)} under '{name}', which names {len(named)} "
                                                   f"demanded probes ({', '.join(sorted(named))}) — cite it by its full id")
                continue
            # …one observation, cited by any of its ids, is each copy's: SHOWN HOLDING it holds for each (the sql root,
            # 2026-10-27: six of seven validations ⊥ on one sound delivery, a twin cited by its copy's full id read as
            # "not run"), reported NOT holding it voids each (a contradiction errs to a false FAIL — replay mutation,
            # 2026-10-27); cited short of either it speaks only of the id it names (critic r3, 2026-10-26)
            each = set().union(*(copies[same_probe(known[x][1])] for x in named))
            for pid in (cand - each) & set(demanded):
                why.setdefault(pid, []).append(f"its hash or command, cited under '{name}', was read as {', '.join(named)} "
                                               "— cite this one by its own full id")
            if not each & set(demanded):
                continue
            held = probe_held(p.get("held"))
            if held is True or (held is None and verdict == "pass" and each & rests.get(name, set())):
                good |= each & set(demanded)
                continue
            if held is False:                                # one observation said failing: no copy of it holds
                named = each
            for pid in named & set(demanded):
                if held is None and verdict == "pass":
                    why.setdefault(pid, []).append(f"cited by {_cited_as(p)} under '{name}', which does not rest on it, "
                                                   "without `held: true` — say whether it held")
                    continue
                bad.add(pid)
                why.setdefault(pid, []).append(
                    f"reported `held: false` under '{name}' — it did not hold, and every criterion resting on it fails"
                    if held is False else f"cited by {_cited_as(p)} under '{name}', which the report does not pass, "
                                          "without `held: true` — say whether it held")
    credited = good - bad
    return credited, {pid: w for pid, w in why.items() if pid not in credited}, bad


def parts_read(parts: Mapping[str, Sequence[Criteria]], per_criterion: Sequence[Mapping],
               dirs: Iterable[tuple[str, object]] = (), own: Sequence[Criteria] = (),
               beside: Mapping[str, Sequence[Criteria]] | None = None) -> dict[str, str]:
    """{part probe the report speaks of: `held` | `failing`} — `part_credit`'s own reading kept with the record: shown
    holding; or reported not holding under any criterion, cited under one it fails without `held: true`, or — a probe
    of `parts`, the demanded procedure — not shown holding under a criterion it fails that rests on it
    (`parts_not_shown_holding`'s reading). `beside`: probes no longer demanded (an unmapped settled part's) read only as
    the report cites them: a run that began before their unmap may still speak of them. Read when the verdict is
    recorded, over that round's inputs directories, which a later reader no longer has."""
    # …under a key no criterion bears: a criterion's pass vouches only for the probes resting on it
    read = {**(parts or {}), **{f"(no longer demanded under {n})": cs for n, cs in (beside or {}).items()}}
    credited, _, bad = _part_reading(read, per_criterion, dirs, own)
    failed = {_norm(e.get("criterion")) for e in per_criterion or () if spoken_verdict(e.get("verdict")) == "fail"}
    unshown = {probe_id(c.name, p) for n, cs in (parts or {}).items() if _norm(n) in failed
               for c in cs for p in (c.check or ()) if _norm(p.command)} - credited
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
    credited, _ = part_credit(parts, per_criterion, dirs, own)
    done = performed(own, per_criterion, parts, by_hand)
    out: dict[str, list[str]] = {}
    for name, crits in (parts or {}).items():
        if verdicts.get(_norm(name)) != "pass":
            continue
        # …a part's reader's check, performed under any criterion of the whole resting on it
        if missing := [pid for c in crits for p in (c.check or ()) if (pid := probe_id(c.name, p)) and (
                pid not in done if p.in_words else _norm(p.command) and pid not in credited)]:
            out[name] = missing
    return out


def parts_not_shown_holding(parts: Mapping[str, Sequence[Criteria]], per_criterion: Sequence[Mapping],
                            dirs: Iterable[tuple[str, object]] = (), own: Sequence[Criteria] = ()) -> dict[str, list[str]]:
    """{criterion of the whole the report FAILED: [the direct parts demanded under it that it did not show holding]}.

    "Every mapped child passes while the parent fails" is the pattern a refuted split leaves (§15.4 q_D, §8.5) — and
    since a whole's validation reads its parts on the WHOLE's delivered result, a child passes there only as far as
    the report shows its demanded probes holding (`part_credit`). A part it did not show holding — reported failing,
    or cited under a failing criterion without `held: true`, as a hand record cannot say it — has no recorded value of
    the delivered work (§8.4): the FAIL may be the whole's delivery breaking it, which its executor repairs, and a
    refusal resting on the pattern would ask him for an untrue revision of a sound split (§12.16 (ii); critic r2,
    2026-10-04). Read when the verdict is recorded, with that round's inputs directories, and stored with it."""
    credited, _ = part_credit(parts, per_criterion, dirs, own)
    out: dict[str, list[str]] = {}
    for e in per_criterion or ():
        name = _norm(e.get("criterion"))
        if spoken_verdict(e.get("verdict")) != "fail":
            continue
        crits = next((cs for n, cs in (parts or {}).items() if _norm(n) == name), ())
        if left := sorted({c.name.split("/", 1)[0] for c in crits for p in (c.check or ())
                           if _norm(p.command) and probe_id(c.name, p) not in credited}):
            out[name] = left
    return out


def unaccounted_for(task, per_criterion: Sequence[Mapping], by_hand: bool, validator_id,
                    regression: Mapping, internal: bool = False,
                    dirs: Iterable[tuple[str, object]] = (),
                    parts: Mapping[str, Sequence[Criteria]] | None = None,
                    delivery: str | Path | None = None, *, standing) -> dict[str, list[str]]:
    """{criterion: [what this report did not account for]} — ONE owner for that question.

    Five sources, one answer: the behaviours the report itself named and did not probe
    (`underprobed`), a criterion it gives a word neither pass nor fail, the procedure the CONTRACT
    pinned and the report skipped, the probes that already REFUTED this node once, and the pinned
    procedure of every part `parts` names under the criterion it is mapped to (`unrun_parts`). They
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
        if e.get(PAST_BOUND):
            gaps.setdefault(str(e.get("criterion")), []).append(
                f"the system ran its pinned check(s) {', '.join(map(str, e[PAST_BOUND]))} and they did not finish within "
                f"the time they were given — undecided"
                + (f"; {', '.join(map(str, d))} under the system's default bound, {PROBE_S} s, their issuer having "
                   f"stated none (`bound_s`)" if (d := e.get(UNDER_THE_DEFAULT)) else ""))
        if e.get(ON_NO_DELIVERY):     # …nor a pass observed on no delivered tree: the same ⊥, the report's to redo
            gaps.setdefault(str(e.get("criterion")), []).extend(map(str, e[ON_NO_DELIVERY]))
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
    for name, ids in unrun_pinned(task.spec.criteria, per_criterion, dirs, bool(by_hand), parts).items():
        if run := [i for i in ids if i not in words]:
            gaps.setdefault(name, []).append(
                "the procedure this criterion PINS was not run: " + ", ".join(run)
                + " — the contract fixed these before the work (Inv-1, §12.3); a pass that skips them "
                  "is a pass on a procedure invented at validation time")
        if read := [i for i in ids if i in words]:
            gaps.setdefault(name, []).append(
                "the procedure in words this criterion PINS was not performed: " + ", ".join(read)
                + " — no probe of the report's own cites its id with a command and what it must show")
    # What contact already found here was paid for with a round (§9.9). Re-running it is what makes
    # a repair CHECKED rather than asserted: the loop this closes is the executor fixing what was
    # named while the next validator writes fresh probes and never looks there again.
    layable = layable_over(task.spec.criteria, parts)
    for name, ids in unrun_regression(regression, per_criterion, dirs, layable, delivery, standing=standing).items():
        gaps.setdefault(name, []).append(
            "a probe that REFUTED this criterion in an earlier round was not re-run: "
            + ", ".join(ids)
            + " — a pass over a repair nobody re-observed is not a verdict on the repair")
    # …SAID AS IT IS: a probe the report names but cannot be credited with is not a probe "not run" — told so, the
    # validator re-read every probe and dropped a different subset each round (GB_c_compiler_tmqn88552)
    _, why = part_credit(parts, per_criterion, dirs, task.spec.criteria)
    for name, ids in unrun_parts(parts, per_criterion, dirs, own=task.spec.criteria, by_hand=bool(by_hand)).items():
        if read := [i for i in ids if i in words]:
            gaps.setdefault(name, []).append(
                "the procedure in words of a part this criterion rests on was not performed over this delivery: "
                + ", ".join(read) + " — no probe of the report's own cites its id with a command and what it must "
                  "show")
            ids = [i for i in ids if i not in words]
        if unseen := [i for i in ids if i not in why]:
            gaps.setdefault(name, []).append(
                "the pinned procedure of a part this criterion rests on was not run over this delivery — nothing of "
                "it (its id, its hash or its command) appears in the report: " + ", ".join(unseen)
                + " — the part passed on its own earlier delivery; its result as it stands inside this one "
                  "is what this criterion decides (§11.3, §4.3)")
        if cited := [i for i in ids if i in why]:
            gaps.setdefault(name, []).append(
                "the pinned procedure of a part this criterion rests on appears in the report but cannot be credited: "
                + "; ".join(f"{i} — {' and '.join(dict.fromkeys(why[i]))}" for i in cited)
                + " — one citation serves every criterion resting on it when it names that probe alone (its full "
                  "id, a hash or a command no other demanded probe has) with `held: true`, or without `held` under a "
                  "criterion the report passes")
    return gaps
