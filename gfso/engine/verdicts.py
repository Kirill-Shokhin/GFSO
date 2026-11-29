"""The verdict RECORD — one shape, one writer.

A verdict on a node's current delivery is written from three places (an independent validator's
report, a person's own review, and the self-check an INTERNAL node carries in its DELIVER packet per
§10.3), and every reader — the self-PASS gate, `get_verdict`, q_V, the replay — depends on the
same keys and on the generation stamp being right. The shape is here so those three cannot drift; the
POLICY about what may be recorded stays with each caller, where it belongs.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Optional

from gfso.core.protocol.invariants import verdict_word
from gfso.core.types import TaskId
from gfso.core.types.enums import Verdict
from gfso.core.graph.model import stamp
from gfso.core.protocol.accounting import coverage as procedure_coverage


#: The records kept BESIDE a node's verdict, each under its own key in the critique store — one table of their names and
#: one reader and writer, where seven hand-built keys were each read and written in their own spelling, three readers
#: guarding a corrupt record and three not (ortho audit, D-F11).
(OBSERVATIONS, REFUTED_VERSIONS, CLOSING, OVERRULED, REJECTED_REPORT, REGRESSION, FAILED_THROUGH_PARTS, OUTSIDE_ANSWERED,
 CONTACT_READING) = (
    "observations", "refuted-versions", "closing-verdict", "overruled-verdict", "rejected-report",
    "regression-probes", "failed-through-parts", "outside-answered", "contact-reading")
#: who a row beside the verdict is by, where the contact reading made it (`validate._contact`), not the check
CONTACT_BY = "contact"


def ledger_read(storage, task_id, kind: str, default=None):
    """The `kind` record kept beside this node's verdict, or `default`; one that does not read reads as absent."""
    try:
        raw = storage.get_critique(TaskId(f"{task_id}#{kind}"))
        return json.loads(raw) if raw else default
    except (ValueError, TypeError):
        return default


def ledger_write(storage, task_id, kind: str, rec) -> None:
    """Keep `rec` as this node's `kind` record beside its verdict."""
    storage.store_critique(TaskId(f"{task_id}#{kind}"), json.dumps(rec, default=str))


def store_verdict(storage, task_id: TaskId, task, verdict: str, failed_criteria,
                  validator_id: str, generation: tuple, log_at: int,
                  per_criterion: Optional[list] = None,
                  tools_used: Optional[dict] = None,
                  model: Optional[str] = None, workdir: Optional[str] = None,
                  by_hand: bool = False, validated: Optional[dict] = None,
                  parts_not_shown_holding: Optional[dict] = None, parts_read: Optional[dict] = None,
                  inputs_dirs: tuple = (), outside=(),
                  tree: Optional[str] = None, of_record: bool = True) -> None:
    """Write the record for THIS delivery — `storage` is the port, handed in by the caller that owns it. `generation` = (iteration, reopens, revisions) as it stood
    when the verdict was earned — a rework, a reopen or a revision under it makes the record stale,
    which is what every reader checks before trusting it. `log_at` = the length of the signal log when it was
    recorded: whether anything it is built from moved since is a question about the log's order, never the
    clock's (`validation.record_stands`). Not `of_record` (`validation.of_record`): kept on the ledger alone, beside the
    verdict of record."""
    # EVERY OBSERVATION OF A DELIVERY IS KEPT, not only the latest record. What binds is an appointed
    # observer's record of THIS delivery (C-12, Inv-2), and reading the latest record alone let a later
    # hand record of anyone's — a FAIL by a passer-by, then a PASS — launder the instrument's refutation
    # away (critic, 2026-09-27). The record below stays the CURRENT verdict every reader already reads.
    # …each with its place in the log: a record's currency is read against the log (`validation.record_stands`), and a
    # ledger row with no place stood for a signature after a part below it was delivered again
    ts = datetime.now().isoformat(sep=" ", timespec="microseconds")
    rec = {
        "verdict": verdict, "failed_criteria": list(failed_criteria or ()),
        "validator": validator_id,
        # …and WHICH MODEL it was. The record named the instrument's role and not its tier, so a
        # verdict from a cheap validator and one from an expensive validator were the same row — and the
        # tier of a role has already been wrong twice without anything saying so.
        "validator_model": model,
        # WHAT KIND OF PARTY STOOD BEHIND THIS. The seam gate compares the reviewer's NAME to the
        # executor's, so a name invented in the same breath satisfies it — the canon's named
        # boundary (§15.7: no structural CHECK guards FM-3's false PASS), not something a check can
        # close. What must not happen is laundering: a verdict a person asserted at a door where
        # identity is self-declared read back exactly like an instrument's report (measured on the
        # CLI door 2026-09-02, with the observation "x" against every criterion). Stored at write
        # time, because "is this reviewer a registered role" is a fact about the moment of validation,
        # and the roster is server-wide and mutable.
        "by_hand": bool(by_hand),
        **stamp(generation),
        # …and the tree it judged, where one is known: a seam the person issues admits a DELIVER of a tree only on the
        # validator's latest check of that tree passing (`validation.unchecked_at_his_seam`)
        **({"tree": tree} if tree else {}),
        "per_criterion": list(per_criterion or ()),
        # …and what the run observed that no criterion states: for the issuer, decided by nothing (Inv-2)
        **_outside(outside),

        # The criteria AS THEY STOOD when contact refuted them. Without this snapshot a later
        # revision is unreadable: "the criterion was covered" and "the criterion was lowered to what
        # the children already deliver" have the same shape at the re-delivery, and the second is a
        # false close (corner #5, `formal/README.md`). Records written before this field exist read
        # as "text unknown", which the disposition treats as unchanged — the conservative direction.
        "parts_not_shown_holding": dict(parts_not_shown_holding or {}),
        # …and what it read of each part's probe, held or failing (`accounting.parts_read`), with this round's inputs
        # directories: an unmap's record reads it later, when they no longer name what the report ran
        "parts_read": dict(parts_read or {}),
        "criteria_text": {c.name: c.description for c in task.spec.criteria}
        if task is not None else {},
        # What the validator actually DID, by tool. Its report may claim an execution; this says
        # whether one happened. A FAIL whose evidence cites runs while `Bash` is absent is refuted
        # structurally, without parsing a word of its prose.
        "tools_used": dict(tools_used or {}),
        # WHERE THE PROBES WERE RUN. The record's evidence quotes commands — `cd <dir> && pytest …` —
        # and a rename a minute later made every one of them unreplayable: "a stored verdict I can't
        # re-run is a stored verdict I can't trust later" (measured on the human door 2026-08-22).
        # Naming the tree the verdict was earned in does not make the probes eternal; it makes their
        # staleness diagnosable instead of mysterious.
        "workdir": workdir or "",
        # WHAT THE VERDICT ACTUALLY REACHED. The digest names the procedure the contract pinned at
        # the moment of validating, the counts say how much of the contract carried one and how far
        # the validation went beyond it. This is the honest half of a closure: checked by P — and
        # behaviour outside P unchecked, which is the FM-3 boundary (Ch. 20) stated, never closed.
        # Without it a PASS is a word; with it a later reader can re-run exactly what was run.
        # …counted by the gate's own reader, over the same inputs directories: a probe reported by its laid-down
        # command and no id was ACCEPTED by the gate and recorded "never run" here (GB_c_compiler_tmokgz344, root.vec)
        **(procedure_coverage(task.spec.criteria, per_criterion or (), inputs_dirs, bool(by_hand))
           if task is not None else {}),
        "ts": ts, "log_at": int(log_at)}
    # …with what each criterion read, the record whole: the current record is overwritten by the next round, so a past
    # FAIL's passing criteria could not be told from unchecked ones (the ui stream's verdict history, 2026-10-27), and a
    # record kept beside the verdict of record takes its place whole when its party is appointed (`Engine.set_checker`)
    # …its read and write one step with the system's later write onto its rows (`see_outside`): apart, either lost the other
    with storage.one_write:
        _ledger = observations(storage, task_id)
        _ledger.append(rec)
        ledger_write(storage, task_id, OBSERVATIONS, _ledger)
        # …and what a FAIL refuted, whoever's: one beside the verdict of record refuted that version too (`claim_drift`)
        if verdict_word(verdict) == Verdict.FAIL and task is not None:
            _remember_refuted_versions(storage, task_id, task, failed_criteria, validated)
        if of_record:
            storage.store_exec_verdict(task_id, json.dumps(rec, default=str))


def observations(storage, task_id: TaskId) -> list:
    """Every verdict record ever made on this node, oldest first; an unreadable ledger — or one that reads as no list —
    reads empty, so a corrupt record never stops the node taking its next verdict (critic O2)."""
    rec = ledger_read(storage, task_id, OBSERVATIONS, [])
    return list(rec) if isinstance(rec, list) else []


#: How an issuer is to read what validators saw beyond the criteria (§8.3: FM-1.f is read at contact, by whoever meets it)
OUTSIDE_NOTE = ("observations outside the written criteria, newest first and none yet answered: judge each against the "
                "goal statement; a requirement the goal names that no criterion writes is FM-1.f, which the split's own "
                "moves close (a child's criteria revised, a child added, the split reshaped). None of them is a "
                "verdict: no criterion failed on it.")


#: the criterion name an observation's probe runs under (`validate._observe_outside`): it belongs to none
OUTSIDE = "outside the criteria"
#: what an observation the system's run of its probe saw on the delivery reads as, first (`outside_seen`)
OBSERVED = "observed"
#: …and what an observation the system did not see on the delivery is to its reader
READ_NOT_OBSERVED = "read, not observed"
#: …and of one whose probe the system is still running, after the verdict was recorded: not yet either way (critic
#: over 6b8475ea — shown «read, not observed» meanwhile, a person signed over a find about to be observed)
#: the thread a validation's outside probes run in, named by its top (`validate._validation_pass`)
OUTSIDE_RUN = "gfso-outside-"
BEING_OBSERVED = ("being observed by the system on the delivery — read the verdict again for what it saw; still so "
                  "minutes later, the run ended unfinished (a server stopped): read, not observed")


def outside_seen(probe, row) -> str:
    """What the system's run of an observation's `probe` (`row`, `observe.run_checks`) says of it: observed, where its
    output shows the probe's `expect`; read, not observed, where there was no probe, it could not run, or it ran and
    its output lacks its own `expect` — then with what it printed. The find is its `what`, the probe its finder's offer
    of how to see it: one that missed its own `expect` decided nothing of the find, and «not reproduced»
    there read to the issuer as a refutation — 3 of 4 true finds on the gate's goal-mismatch case so labelled, their
    `expect` written as prose while the output showed the find (VALIDATOR_AS_CRITIC.md, G3)."""
    if not (probe and row and "matched" in row):
        return READ_NOT_OBSERVED + (f": `{probe['command']}` {row['note']}" if probe and row and row.get("note") else "")
    said = f"`{probe['command']}` printed «{' | '.join(str(row.get('out') or '').splitlines())}»"
    return (f"{OBSERVED}: {said}" if row["matched"]
            else f"{READ_NOT_OBSERVED}: {said}, not its expect «{probe['expect']}»")


def see_outside(storage, task_id: TaskId, seen: dict) -> None:
    """What the system's run showed of observations already on the record (`seen`: {row: observed},
    `validate._observe_outside`), written onto each record row carrying that `row` — the ledger's and the current
    verdict's alike, whatever state the node has moved to: data for its issuer, never a verdict's input (Inv-2)."""
    def onto(rec):
        """`rec` with its outside rows given what was seen; whether any was."""
        hit = False
        for o in (rec.get("outside") or ()) if isinstance(rec, dict) else ():
            if isinstance(o, dict) and o.get("row") in seen:
                o["observed"], hit = seen[o["row"]], True
        return hit
    with storage.one_write:      # …one step with a record landing meanwhile (`store_verdict`)
        ledger = observations(storage, task_id)
        if any([onto(r) for r in ledger]):
            ledger_write(storage, task_id, OBSERVATIONS, ledger)
        # …and the REFUSED report's rows: its observations are carried to the next record, and until one comes the
        # person reads them there — left «being observed», a true find read «not observed» for good (r3 attempt 10, P-s2)
        if onto(refused := ledger_read(storage, task_id, REJECTED_REPORT)):
            ledger_write(storage, task_id, REJECTED_REPORT, refused)
        raw = storage.get_exec_verdict(task_id)
        if raw and onto(rec := json.loads(raw)):
            storage.store_exec_verdict(task_id, json.dumps(rec, default=str))


def carried_outside(now: list, refused: Optional[dict]) -> list:
    """`now` — this report's observations outside the criteria — and every one the REFUSED report on the same delivery
    (`refused`, `Engine.refused_report_for_this_delivery`) made that this one does not say again (by `what`), each to be
    seen anew by the system's run of its probe: a refusal is of a report's verdict, and what it saw outside the criteria
    was never a value of V (Inv-2, §8.3)."""
    key = lambda o: " ".join(str(o.get("what") or "").split())
    said, out = {key(o) for o in now}, list(now)
    for o in ((refused or {}).get("outside") or ()):
        if isinstance(o, dict) and (k := key(o)) and k not in said:
            said.add(k)
            out.append({**o, "observed": BEING_OBSERVED if o.get("probe") else READ_NOT_OBSERVED,
                        "carried_from": (refused or {}).get("ts")})
    return out


def _outside(outside) -> dict:
    """The record's `outside` key, written only where the report observed something: a report without one is stored
    as it always was."""
    return {"outside": list(outside)} if outside else {}


def outside_observations(storage, task_id: TaskId) -> list:
    """[{what, evidence, observed, log_at}] — the observations outside the criteria the recorded verdicts on this node kept and its
    issuer has not answered (`answer_outside`), once each by `what`, newest first: the next round's record replaces the
    current one, and a run that saw it once may not again. Oldest first and never retired, the newest fell past the
    packet's cap and an answered one kept asking for its criterion (critic over 5cad9c4)."""
    answered = {str(a.get("what")) for a in ledger_read(storage, task_id, OUTSIDE_ANSWERED, []) if isinstance(a, dict)}
    seen: dict = {}
    for r in reversed(observations(storage, task_id)):
        for o in r.get("outside") or () if isinstance(r, dict) else ():
            if isinstance(o, dict) and (k := " ".join(str(o.get("what") or "").split())) and k not in answered:
                seen.setdefault(k, {"what": k, "evidence": str(o.get("evidence") or ""),
                                    "observed": str(o.get("observed") or READ_NOT_OBSERVED),
                                    "log_at": int(r.get("log_at") or 0)})
    return list(seen.values())


def outside_of_this_delivery(storage, task_id: TaskId, rec) -> list:
    """[{what, key, evidence, observed}] the verdict on the CURRENT delivery (`rec`) saw outside the criteria, its issuer not having
    answered them — what the person weighs before signing that delivery. The node's whole unanswered ledger
    (`outside_observations`) told them, on a second delivery, what the first one's validator saw before the second had
    run (fresh client s23g3)."""
    # …a contact claim on a criterion said as one, with how the check answered it: no criterion failed on it unless the
    # check observed it refuting, and then the FAIL is the verdict's own (`validate._refuted_at_contact`)
    return [{"what": f"contradicts `{o['bears_on']}`: {k}" if o.get("bears_on") else k, "key": k,
             "evidence": str(o.get("evidence") or ""), "observed": str(o.get("observed") or READ_NOT_OBSERVED)}
            for k, o in unanswered_outside(storage, task_id, rec)]


def unanswered_outside(storage, task_id: TaskId, rec) -> list:
    """[(what, row)] of the record `rec`'s observations outside the criteria its node's issuer has not answered
    (`answer_outside`), `what` as an answer names it."""
    answered = {str(a.get("what")) for a in ledger_read(storage, task_id, OUTSIDE_ANSWERED, []) if isinstance(a, dict)}
    return [(k, o) for o in ((rec or {}).get("outside") or ()) if isinstance(o, dict)
            if (k := " ".join(str(o.get("what") or "").split())) and k not in answered]


def answer_outside(storage, task_id: TaskId, whats, by: str, move: str, why: str) -> None:
    """Keep that the node's issuer answered these observations — by `move`, or by declining it with `why` — appended,
    never rewritten: the record of what was seen stays whole, and only the read retires it."""
    rec = ledger_read(storage, task_id, OUTSIDE_ANSWERED, [])
    ts = datetime.now().isoformat(sep=" ", timespec="microseconds")
    ledger_write(storage, task_id, OUTSIDE_ANSWERED, (rec if isinstance(rec, list) else []) + [
        {"what": w, "by": str(by), "move": str(move), "why": str(why), "ts": ts} for w in whats])


def criterion_version(description, probes) -> list:
    """What a criterion promised, as one comparable value: its text, every probe's whole triple
    (loosening an `expect` under an unchanged command is the cheapest way to loosen a check) AND the
    files each probe pins.

    The corpus belongs in the version for the same reason the `expect` does: swapping a sixty-file
    torture set for a two-file one, under the same command, loosens the check completely — and
    `claim_drift`'s `reprobed` and "rewritten after refutation" both read THIS value, so without the
    inputs the one surface built to catch a loosened check was blind to the loosening the pinned
    corpus makes possible. Found by an outside reviewer with a reproduction."""
    # LISTS, not tuples: this value is STORED as JSON and compared against what is read back, and
    # JSON has no tuple — so a version carrying `sorted(dict.items())` never equalled its own stored
    # copy. Every pinned-inputs criterion that had ever been refuted then read as "rewritten after
    # refutation", which drives `narrowed` to ⊥: the surface added to see a swapped corpus was made
    # blind by the shape of the value it compares. Found by an outside reviewer with a reproduction.
    def _inputs(p) -> list:
        raw = p.get("inputs") or []
        pairs = sorted(raw.items()) if isinstance(raw, dict) else raw
        return [[str(a), str(b)] for a, b in (tuple(x) for x in pairs)]

    # …and `exact` where set, never otherwise: dropping it un-checks the output the system itself decides, a loosening
    # like any other, and a version stored before the field existed still equals itself
    return [description or "", [[p.get("behaviour"), p.get("command"), p.get("expect"), _inputs(p),
                                 *(["exact"] if p.get("exact") is True else [])]
                                for p in (probes or ())]]


def _remember_refuted_versions(storage, task_id: TaskId, task, failed_criteria,
                               validated: Optional[dict] = None) -> None:
    """{criterion: [every version of it that a verdict refuted]} — kept at the moment of refuting.

    Whether a criterion was rewritten AFTER it was refuted cannot be read back from positions: a
    verdict alone sends no signal, a reviewer's FAIL may carry no probe, and the issuer may revise
    straight out of VALIDATING. What the refutation validated is known only now, so it is written now.
    """
    have = refuted_versions(storage, task_id)
    for c in task.spec.criteria:
        if c.name in set(failed_criteria or ()):
            # the version the verdict VALIDATED (at the last DELIVER), falling back to the current one
            v = (validated or {}).get(c.name) or criterion_version(
                c.description, [p.to_dict() for p in (c.check or ())])
            if v not in have.setdefault(c.name, []):
                have[c.name].append(v)
    ledger_write(storage, task_id, REFUTED_VERSIONS, have)


def refuted_versions(storage, task_id: TaskId) -> dict:
    """{criterion: [versions a FAIL verdict validated]} as stored; an unreadable record reads empty."""
    return ledger_read(storage, task_id, REFUTED_VERSIONS, {})
