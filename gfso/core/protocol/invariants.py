"""Protocol invariants. Pure validation functions.

NB Invariant 1 (criteria immutability) has NO named function here BY DESIGN: it is enforced
structurally — every in-place criteria change on a SET_STATE raises InvariantViolation at the
mutation chokepoint (core/graph/mutations.py::refuse_criteria_change), and the only sanctioned change paths
are revision (re-ASSIGN, §12.3 Inv-1) and the pre-acceptance CHALLENGE channel (APPLY_SPEC).
A `validate_criteria_immutable` helper used to live here, defined but never called — dead code
that read as protection; removed (visibility ≠ enforcement)."""
from __future__ import annotations

import re
import unicodedata

from typing import Iterable, Mapping, Optional, Sequence

from gfso.core.types import SignalData, Signal, Verdict

#: on an entry the report passed and the system's own run of a pin failed: what the report ran under it refuted nothing
OVER_A_PASS = "over_a_pass"
#: an entry's exact pinned checks the system ran that did not finish within their own bound: ⊥ for its criterion,
#: written only by `accounting.with_engine_observations`, read by the engine as under-observation (`Engine.record_verdict`)
PAST_BOUND = "past_bound"
#: …those of them whose bound was the system's default, their issuer having stated none: logged as supplied (§2.5)
UNDER_THE_DEFAULT = "under_the_default"
#: an entry's word the system's own run on the delivery does not stand behind — a pin's run shows neither its `expect`
#: nor the one the report cites, the judge changed its copy where the system's own run decides nothing, or a pin it rests
#: on the system's run did not decide short of its bound (not run, printed nothing, its program not found — N7): ⊥ for
#: its criterion, its reasons read as `PAST_BOUND` is (`accounting.with_engine_observations`)
ON_NO_DELIVERY = "on_no_delivery"
#: …the pins of such an entry the system's run did not decide short of their bound (N7): the system's own fault, which
#: a second run on the same delivery meeting again hands to its issuer (`accounting.not_asked_again`)
SYSTEM_UNDECIDED = "system_undecided"
#: the marks of an entry whose non-pass word is the system's own, from its run of the pins — not the report's
SYSTEMS_WORD = (OVER_A_PASS, PAST_BOUND, ON_NO_DELIVERY, SYSTEM_UNDECIDED)
#: on a probe citing a pinned check the system's own run on the delivery matched: the system's observation, no command
#: the role had to run (`unrun_probes`); written only by `accounting.with_engine_observations`
SYSTEM_RAN = "system_ran"

#: The root criterion the system adds where the person holds the root's work (`tools_llm.with_the_intent`): the result
#: answers the person's recorded words. A FAIL on it stands on a span of those words (`verdict_report_defects`).
INTENT = "answers_the_persons_words"


def word_normal(text: str) -> str:
    """`text` as words alone — case, ё/е, punctuation, quote and dash forms and spacing dropped — framed by spaces."""
    folded = unicodedata.normalize("NFKC", str(text or "")).casefold().replace("ё", "е")
    return " " + " ".join(_NON_WORD.split(folded)).strip() + " "


_NON_WORD = re.compile(r"[\W_]+")


def quoted_in(quote, text: str) -> bool:
    """Is `quote` words of `text` — each part between `…` found there as written, by `word_normal`? No model reads it:
    an empty quote is words of nothing."""
    said = word_normal(text)
    parts = [w for x in re.split(r"…|\.\.\.", str(quote or "")) if (w := word_normal(x)).strip()]
    return bool(parts) and all(w in said for w in parts)


#: the fewest words a quote of the person spans — one word ("да", "the") is found in any record and cites nothing
QUOTE_WORDS = 3


def quotes_the_person(quote, said: Sequence[str]) -> bool:
    """Is `quote` ONE contiguous span of one of the person's utterances `said`, found as written by `word_normal`, of
    QUOTE_WORDS words or more — or the whole of an utterance shorter than that ("да, делай")? No `…` parts: scattered
    words ("the … the … the") are found in any record and cite nobody (critic over 89454da)."""
    text = str(quote or "")
    if "…" in text or "..." in text:
        return False
    w = word_normal(text)
    return bool(w.strip()) and any(
        w in (u := word_normal(x)) and (len(w.split()) >= QUOTE_WORDS or w == u) for x in said)


_DEGENERATE = re.compile(r"^\s*(echo|printf|true|/bin/true)\b[^|;&$`\n\r]*$", re.I)   # one line: a second runs work


def emits_a_constant(command: str) -> bool:
    """Can this command come out false at all? A floor, never a verdict on sensitivity.

    `echo ok` observes nothing, so the criterion it pins forbids nothing (§1.3 — a claim with an
    empty fail-extension is empty). Whether a probe that DOES run something is sensitive to a
    real divergence is FM-3, and §15.7 says no structural check guards it: this stays
    deliberately literal — a constant emitter with nothing piped behind it. It NAMES a hollow
    pinned procedure, and stops such a probe standing in for a behaviour nobody observed. One
    definition, because two spellings of "this observes nothing" would drift apart.
    """
    return bool(_DEGENERATE.match(str(command or "")))


def validate_fail_has_criteria(signal_data: SignalData) -> bool:
    """Invariant 3, the arity half: FAIL must specify failed criteria.

    `fail_names_this_contract` is the other half. They are separate because a caller that named
    nothing and a caller that named the wrong thing need different sentences.
    """
    if signal_data.signal != Signal.FAIL:
        return True
    return len(signal_data.failed_criteria) > 0


def fail_names_this_contract(failed_criteria: Sequence[str],
                             criteria: Sequence[str]) -> list[str]:
    """The names in a FAIL payload that are not criteria of this node.

    Inv-3 was `len(failed_criteria) > 0` and nothing else, so ANY string satisfied it: a FAIL naming
    `"the tests"` or a typo was admitted, sent the node to REWORKING, and burnt one of its bounded
    iterations (§12.4) against an obligation that does not exist — while the executor read a list it
    could not act on. The identical rule is already binding one file over for the machine
    validator's report ("'X' is not a criterion of this node — the contract's criteria are the
    entire obligation"), so this was one rule enforced for the instrument and advisory for the
    person: the class this codebase keeps finding in itself.

    Empty when the payload is clean, so an absent contract (no criteria known) refuses nothing here
    — that is the empty-criteria rule's job, and it owns it at the record.
    """
    known = {str(c) for c in criteria}
    return [n for n in (str(f) for f in failed_criteria) if n not in known] if known else []


def probes_of(entry: Mapping) -> list:
    """A report entry's probes, as mappings — THE one reading of its `probe` field (a list, or one probe written bare);
    seven readers spelled it by hand (ortho audit, D-F6). A probe its validator says it did NOT run (`ran: false`) is no
    probe of the entry: it observed nothing (§2.3), so it meets no demand and refutes nothing — counted, a regression line
    whose own setup failed in a later round met its demand with nothing judged (series 2 REF 2, 2026-10-29)."""
    raw = entry.get("probe")
    return [p for p in ([q for q in raw if isinstance(q, Mapping)] if isinstance(raw, (list, tuple))
                        else [raw] if isinstance(raw, Mapping) else [])
            if probe_held(p.get("ran")) is not False]


def good_probes(entry: Mapping) -> list:
    """The entry's probes a reader can re-run: a command, and what it expects — or, under a FAIL with evidence, an
    observed absence, which has no expected line to quote. One rule for the record and for the coverage count."""
    refuting = spoken_verdict(entry.get("verdict")) == "fail" and str(entry.get("evidence", "")).strip()
    return [p for p in probes_of(entry)
            if str(p.get("command", "")).strip() and (str(p.get("expect", "")).strip() or refuting)]


def criterion_meant(label, names: Sequence[str]):
    """The contract's criterion a report's label names: the label itself; else, its markup stripped (`` ` ``, `*`,
    quotes, a leading `1.`, a trailing `.`), the one criterion it then is, or whose exact name it starts with before a
    separator and more (`Name: what it requires`, `Name — …`, `Name (…)`) — compared without case only where exactly one
    criterion matches; else the label as written, so a name the contract lacks is still refused as foreign. Read exactly,
    a haiku validator's thirty root reports labelled "Name: description" were each refused whole as naming a foreign
    criterion, and two deliveries lapsed with no verdict at ~$120 (GB_sql_database_tn03ao788, 2026-10-16); the packet
    itself lists criteria as `**Name**: description`, so a bold or backticked label is the same name."""
    s = str(label)
    if s in names:
        return label
    bare = re.sub(r"^\s*(?:\d+[.)]|[-•])\s+", "", re.sub(r"[`*\"']", "", s)).strip().rstrip(".").strip()
    for fold in (str, str.lower):
        hits = [n for n in names if fold(bare) == fold(n)
                or fold(bare).startswith(fold(n)) and re.match(r"\s*:|\s+[-–—(]", bare[len(n):])]
        longest = max(hits, key=len, default=None)
        if longest is not None and [len(h) for h in hits].count(len(longest)) == 1:
            return longest
    return label


def spoken_verdict(raw) -> str:
    """A per-criterion verdict word, normalized ONCE — `pass` / `fail` / anything else, lower-case.

    The schema declares `enum: ["pass","fail","undecidable"]` and the reply parser does not enforce
    it, while the TOP-LEVEL verdict in the same JSON object is upper-case — an invitation to a model
    to mix them. Five sites read this field and only one lowered it, so the same word decided
    differently depending on which guard looked at it: with `"pass"` the probe-reality check
    (`unrun_probes`) skipped the criterion and a PASS whose probe was never run was RECORDED, and
    with `"FAIL"` a genuine refutation was refused for carrying no reproducible probe and thrown
    away. One rule, one reader.

    `failed` reads as `fail`, and no other tense is read: a word taken as a fail can only cost a round (a false FAIL
    is guarantee-safe, §8.4), one taken as a pass could close a node — so `passed` stays a non-pass. Three readers
    took `failed` as a fail while this one did not, and the battery recorded a FAIL citing the criterion whose
    refuting probe was then never kept (critic, 2026-10-07).
    """
    word = str(raw if raw is not None else "").strip().lower()
    return "fail" if word == "failed" else word


#: said wherever a FAIL's list is not the red set
RED_SET = "the issuer's FAIL payload must be the red set (Inv-3)"


def red_set(entries: Sequence[Mapping], known: Iterable[str] | None = None) -> list[str]:
    """The criteria some entry does not pass, in first-spoken order — what keeps V from pass, one non-pass entry
    however many pass beside it (Inv-2). Not yet the FAIL payload: of these, only what the report REFUTED (`fail`) is;
    any other word is ⊥ (`accounting.unaccounted_for`), and the record refuses a report that refutes nothing (Inv-3).
    `known`: the node's criteria; an entry about anything else is no conjunct of its V."""
    red = dict.fromkeys(str(e.get("criterion")) for e in entries or () if spoken_verdict(e.get("verdict")) != "pass")
    return list(red) if known is None else [n for n in red if n in set(map(str, known))]


def verdict_word(raw, lenient: bool = False) -> "Verdict | None":
    """THE one reading of a verdict word — PASS, FAIL, or None where none was decided (⊥, §2.3). Any casing; `lenient`
    (a model's free report) also reads a leading word with a reason after it (`PASS — all green`), and prose that
    decides nothing is None, never guessed at. It never raises: a door that must refuse a non-verdict says so in its
    own words. Three hand copies disagreed — the human door, the delegated door and the record (ortho audit, D-F5)."""
    word = str(raw if raw is not None else "").strip().upper()
    if lenient and word:
        word = word.replace("—", " ").replace("-", " ").replace(":", " ").split()[0].strip(".,;")
    return Verdict[word] if word in (Verdict.PASS, Verdict.FAIL) else None


def decided_verdict(raw) -> str:
    """The TOP-LEVEL verdict word, coerced to the enum or refused — never passed through as text.

    Typed `str` and compared with `== Verdict.PASS`, a value in any other casing matched NEITHER
    branch: every integrity check below fell through as a no-op, the string was stored verbatim, and
    downstream nothing recognised it — the parent's AND never closed, no signal was ever sent, and
    the node sat in VALIDATING for ever WITH a verdict record on it. A stopped run whose graph shows
    a verdict. The human door has always coerced here (`tools._self_check_verdict`); the record did
    not, and the record is where every door lands.
    """
    if (v := verdict_word(raw)) is not None:
        return v
    raise ValueError(
        f"not a verdict: {raw!r} is neither {Verdict.PASS} nor {Verdict.FAIL}. V is two-valued "
        f"(§7.1) and a third word decides nothing — it would disarm every check that asks which "
        f"of the two this is, and leave the node waiting for a signal nobody can send.")


def probe_held(v) -> bool | None:
    """A probe's reported `held` — True, False, or None where the report does not say."""
    s = str(v).strip().lower() if v is not None else ""
    return True if s in ("true", "yes", "1") else False if s in ("false", "no", "0") else None


def _says_something(entry: Mapping) -> bool:
    """Does a report entry observe anything — a non-pass word, a probe, a behaviour or a divergence?"""
    return (spoken_verdict(entry.get("verdict")) != "pass"
            or bool(entry.get("probe") or entry.get("behaviours") or entry.get("divergences")))


def verdict_report_defects(criteria: Sequence[str], verdict: str,
                           per_criterion: Sequence[Mapping],
                           failed_criteria: Sequence[str],
                           require_probe: bool = False,
                           persons_words: Optional[Sequence[str]] = None) -> list[str]:
    """Is this validation report a VERDICT at all? (§2 V(t) = ⋀ᵢ cᵢ over the node's criteria.)

    A verdict is the conjunction over the WHOLE contract. So a report is not a verdict — it is ⊥,
    an absence of value (§2.3: ⊥ is not a third scale value, and it is not pass) — when it:
      - leaves a criterion unspoken (an unevaluated conjunct is ⊥, never pass);
      - speaks of something that is not a criterion of this node (it answers another contract);
      - disagrees with itself: `verdict` PASS while a conjunct is not pass, or `failed_criteria`
        ≠ the non-pass conjuncts (the issuer's FAIL payload must BE the report's own red set);
      - marks a criterion `pass` while recording a `divergences` entry against it — an observed
        divergence IS that criterion's value, and it is fail (Inv-2, §12.8).

    Measured live (BCB/93, the false-PASS this rule closes): the validator ran the suite correctly,
    reported `test_values: fail` with real failing evidence, and still returned verdict PASS with
    empty failed_criteria — excusing the red conjunct as "ACCEPTED_RISKS-declared, out of scope". A
    node's criteria ARE its obligation (§2); ACCEPTED_RISKS holds risk factors of the DECOMPOSITION
    (§9.2) and can never retire a criterion — that path is CHALLENGE (spec defect → the issuer
    resolves) or revision, both logged. Returns the defect lines (empty = a well-formed verdict).

    `require_probe` adds the EVIDENCE-INSTRUMENT clause — off for a human reviewer, on for the LLM
    validator: every criterion's entry must carry a PROBE, a command to run plus the observation
    expected of it, so the claim can be RE-RUN against the validated artifact instead of believed.
    Measured live (`EVIDENCE_LOG` §13.5): replaying the checkable claims of one run against the
    exact snapshot they validated, **four of seven described behaviour the artifact did not have**
    ("returns two blocks", "the helpers are absent", an IndexError that does not occur). The
    validator's own contract already says executed evidence outranks assessment; nothing checked that
    an execution happened. This is A1's decidability clause one level down: a criterion whose check
    cannot be re-run mechanically is not decided by this report.
    """
    # …AND THE TOP-LEVEL WORD IS NORMALIZED HERE TOO, not trusted from the caller. The battery is
    # what decides whether a report is a verdict at all; making its own comparisons depend on
    # somebody upstream having coerced first is the shape where one guard moves and the other does
    # not. A third word matches neither arm here and is refused at the record (`decided_verdict`).
    verdict = str(verdict if verdict is not None else "").strip().upper()
    names = [str(c) for c in criteria]
    known = set(names)
    spoken = dict.fromkeys(str(e.get("criterion")) for e in per_criterion)
    defects = []

    for missing in [n for n in names if n not in spoken]:
        # …SAYING WHAT TO ADD: a seam criterion covered only in the free-text `seams` note was refused here as
        # "no verdict" (AUTO coreutils, 2026-10-10) — that note carries no verdict word and no probe, so it is read as none
        defects.append(f"criterion '{missing}' has no verdict — V = AND over ALL criteria (§2); "
                       f"an unevaluated criterion is ⊥, not pass. Speak to it under its exact name — in a "
                       f"validator's report, its own `per_criterion` entry {{criterion: '{missing}', verdict, "
                       f"evidence, behaviours, probe, divergences}} — the "
                       f"`seams` note is free text and decides no criterion")
    # …SAVE AN EMPTY PASS: about a non-criterion it observes nothing, no conjunct of V; "every criterion spoken" guards.
    # Refused, one `placeholder` entry voided a root's validation of seven criteria (GB_coreutils_tmsq57348).
    for foreign in [n for n in spoken if n not in known
                    and any(str(e.get("criterion")) == n and _says_something(e) for e in per_criterion)]:
        defects.append(f"'{foreign}' is not a criterion of this node — the contract's criteria are "
                       f"the entire obligation ({', '.join(names) or 'none'})")

    # A DIVERGENCE THE VALIDATOR OBSERVED **IS** THAT CRITERION'S VALUE, AND IT IS FAIL (Inv-2,
    # §12.8). The rule above catches a report that marks a conjunct non-pass and passes anyway; this
    # catches the shape one step earlier, where the divergence is written down and the conjunct is
    # marked `pass` beside it, waived in prose. Measured on `c_compiler` (2026-09-20/21): the
    # closing verdict recorded every criterion "pass" while its own text set aside observed
    # divergences by citing the ACCEPTED_RISKS register — six of them behaviours the contract
    # REQUIRES. A register entry holds a risk factor of the decomposition (§9.2) and cannot empty
    # an observation; only the issuer's own act moves a criterion (edit_criteria / a revision), and
    # a pass is not one of those acts.
    for e in per_criterion:
        name = str(e.get("criterion"))
        div = [str(d).strip() for d in (e.get("divergences") or ()) if str(d).strip()]
        if name in known and div and spoken_verdict(e.get("verdict")) == "pass":
            defects.append(
                f"criterion '{name}' is marked pass while the report itself records a divergence "
                f"from what it states ({'; '.join(div)}) — that divergence IS the criterion's "
                f"value, and it is fail (Inv-2, §12.8). No register entry turns it into a pass: "
                f"ACCEPTED_RISKS (§9.2) holds risk factors of the decomposition and retires no "
                f"criterion. If the criterion itself is wrong, the issuer changes it "
                f"(`edit_criteria`) or accepts the gap by his own act — a verdict cannot")
        # …AND A PROBE THE REPORT ITSELF SAYS DID NOT HOLD: a part's pinned check reported `held: false` is an
        # observation that the criterion resting on it fails on this delivery (Inv-2) — the same shape, one field over
        # (critic r2, 2026-10-04: a PASS over it was recorded and the node closed DONE).
        unheld = [str(p.get("id") or p.get("command") or "").strip()
                  for p in probes_of(e) if probe_held(p.get("held")) is False]
        if name in known and unheld and spoken_verdict(e.get("verdict")) == "pass":
            defects.append(f"criterion '{name}' is marked pass while the report says its probe did not hold "
                           f"({'; '.join(unheld)}) — what the probe showed is the criterion's value, and it is "
                           f"fail (Inv-2, §12.8)")
        # …AND A FAIL ON THE PERSON'S WORDS STANDS ON THEM: its `quote` is a span of what they said (`persons_words`),
        # or it is "they would also want X" with nothing to quote — the validator's requirement, not theirs (§8.3, §2.2).
        # ANY non-pass word the report gives it: red_set counts each red ("undecidable", "not met"); only the system's
        # own word from its run of the pins (SYSTEMS_WORD) is no report's to quote for
        if (name == INTENT and name in known and persons_words is not None
                and spoken_verdict(e.get("verdict")) != "pass" and not any(e.get(k) for k in SYSTEMS_WORD)
                and not quotes_the_person(e.get("quote"), persons_words)):
            defects.append(f"criterion '{INTENT}' is not passed with no `quote` of the person's own words "
                           f"({str(e.get('quote') or '')[:200]!r}) — its fail stands on what they said: quote one "
                           f"unbroken span (no `…`) of {QUOTE_WORDS} words or more of one thing they said (the goal, their words at the go "
                           f"or on a later act — the plan is not theirs to quote), or the whole of a shorter one, as "
                           f"written, then the evidence; with nothing of theirs to quote it does not fail")

    red = set(red_set(per_criterion, known))
    if verdict == Verdict.PASS and red:
        defects.append(f"verdict PASS contradicts the report's own evidence: {', '.join(sorted(red))} "
                       f"did not pass. A criterion is the obligation (§2) — ACCEPTED_RISKS (§9.2) holds "
                       f"risks of the decomposition and never retires one; to change the contract, "
                       f"CHALLENGE it (spec defect) — a verdict cannot excuse it")
    if verdict == Verdict.FAIL and not red:
        defects.append("verdict FAIL but every criterion passed in the report's own evidence")
    if red != set(failed_criteria) & known or (set(failed_criteria) - known):
        defects.append(f"failed_criteria {sorted(set(failed_criteria))} ≠ the report's own non-pass "
                       f"criteria {sorted(red)} — {RED_SET}")

    if require_probe:
        for e in per_criterion:
            name = str(e.get("criterion"))
            if name not in known:
                continue                       # already reported as foreign, above
            # A criterion is routinely a CONJUNCTION, and one probe over one conjunct passes it
            # while another conjunct is broken. Measured: a root closed DONE with a criterion
            # naming three behaviours (N/P/D loops · hold-space accumulation · multi-line address
            # ranges) and one honest, reproducing probe over the first — the second failed against
            # the reference implementation. Reproducibility is not coverage, so the report must
            # enumerate what the criterion demands and carry a probe for each.
            probes = probes_of(e)
            # A REFUTATION'S EXPECTED OUTPUT CAN BE NOTHING. `expect` is what makes a probe
            # re-runnable, and for a criterion the report FAILED the observation is often an
            # absence — "`grep -r flush tests/` prints nothing" — which has no expected line to
            # quote. Measured on the human door 2026-08-21: a garbage delivery was caught exactly
            # right and its FAIL was refused at the report level over empty `expect` fields, so bad
            # work went back looking accepted. A command with a stated verdict of `fail` and
            # evidence behind it is a probe; it is only a PASS that needs the expectation spelled.
            good = good_probes(e)
            behaviours = [b for b in (e.get("behaviours") or []) if str(b).strip()]
            if not good:
                defects.append(
                    f"criterion '{name}' carries no reproducible probe — a verdict states what it "
                    f"OBSERVED, so every criterion needs `probe: [{{command, expect}}]`: the command "
                    f"to re-run against the delivered artifact, and what its output must show. "
                    f"An assessment with no re-runnable observation is not evidence. When the behaviour "
                    f"IS an absence — nothing printed, no file written, no second line — make the "
                    f"absence PRINT: pipe through `wc -l` and expect `0`, `echo \"EXIT=$?\"`, or "
                    f"`test ! -e x && echo ABSENT`. An empty `expect` is not an observation of "
                    f"silence, it is the absence of an observation, and nothing can tell the two "
                    f"apart afterwards")
            elif not behaviours:
                defects.append(
                    f"criterion '{name}' names no behaviours — list what it DEMANDS, one entry per "
                    f"conjunct, so a probe can be shown for each. A criterion asserted whole and "
                    f"tested in part is the false-PASS this field exists to close")
    return defects


def probes_that_expected_nothing(per_criterion: Sequence[Mapping]) -> dict[str, list[str]]:
    """{criterion: commands} whose probe was DISCARDED because its `expect` was empty.

    The discard is right: a command that prints nothing cannot tell "there are no matches" from
    "the command never ran", so a probe expecting no output proves nothing. But from the caller's
    side that is invisible — the report HAS a probe for the behaviour, labelled and run, and the
    refusal said "unobserved", which reads as "you wrote no probe". Three honest reports in a row
    were sent back over it at a paid round each, and the same instrument then passed the identical
    check written to print something (MCP door, wave 23, 2026-09-03). The rule keeps its teeth; what
    it now does is say WHICH of the two gaps a report has, because they need opposite repairs.
    """
    out: dict[str, list[str]] = {}
    for e in per_criterion or ():
        probes = probes_of(e)
        empty = [str(p.get("command", "")).strip() for p in probes
                 if str(p.get("command", "")).strip() and not str(p.get("expect", "")).strip()]
        if empty:
            out[str(e.get("criterion"))] = empty
    return out


def unrun_probes(per_criterion: Sequence[Mapping], tools_used: Mapping | None) -> list[str]:
    """PASSING criteria whose probe names a command, in a run whose ledger shows no shell at all.

    The ledger is written beside every verdict (`tools_used`, from the transport's own event stream)
    and the record has said since it was added that "a FAIL whose evidence cites runs while `Bash` is
    absent is refuted structurally, without parsing a word of its prose". That sentence described
    something nothing did: the field had exactly one reader in the whole tree — a test asserting the
    contradiction is STORED. A promise with no mechanism is the shape this project keeps finding in
    itself, and a test that pins the false belief is part of the defect, not a check on it.

    Two guards, both load-bearing:

    • ONLY A PASS. A rule against false passes that suppresses a true NEGATIVE is worse than the hole
      it guards — this repository has paid for that once already (2026-08-21: a correct FAIL over
      garbage work was thrown away and the work went back looking accepted). A refutation is a
      decision; it is left alone.
    • ONLY WHEN THE LEDGER IS KNOWN. An EMPTY ledger is ⊥ about the ledger, not evidence that nothing
      ran: transports that do not report tool events would otherwise refute every verdict they carry.
      ⊥ ≠ 0 (§2.3) applies to the instrument's own instruments too.
    """
    if not isinstance(tools_used, Mapping) or not tools_used:
        return []
    if any(str(k).split("(")[0].strip() == "Bash" for k in tools_used):
        return []
    out: list[str] = []
    for e in per_criterion or ():
        if spoken_verdict(e.get("verdict")) != "pass":
            continue
        # …a citation of a pinned check the system's run matched is that run, not a command of the role's: told not to
        # run it again, a validator that cited it was refused for running nothing (ui stream, 2026-11-29)
        if any(str(p.get("command", "")).strip() and not p.get(SYSTEM_RAN) for p in probes_of(e)):
            out.append(str(e.get("criterion")))
    return out


def underprobed(per_criterion: Sequence[Mapping]) -> dict[str, list[str]]:
    """Criteria whose named behaviours outnumber their probes → {criterion: untested behaviours}.

    NOT a malformed report: the verdict is well-formed, its EVIDENCE is short of what the criterion
    demands. So this is not ⊥ at the report level (that would stall the node and end the run over an
    incomplete proof), it is ⊥ at the CRITERION level — an unobserved conjunct is not decided, so it
    cannot be `pass` (§2.3: ⊥ is not pass), and the node goes back for rework naming exactly what
    was never observed. Measured: a criterion naming three behaviours passed on one honest probe of
    the first, and the delivery closed as done with the second broken.
    """
    out: dict[str, list[str]] = {}
    for e in per_criterion or ():
        probes = probes_of(e)
        good = good_probes(e)   # an absence has no `expect`
        behaviours = [str(b).strip() for b in (e.get("behaviours") or []) if str(b).strip()]
        if not behaviours:
            continue
        # WHICH behaviours a probe observes, when the report says so. Counting was a proxy for
        # coverage and it is wrong in both directions: one command can honestly observe two
        # behaviours (a single test asserting both), and two commands can observe the same one
        # twice. Measured live on this repository's own graph: five criteria whose evidence was
        # complete — a named test per behaviour, run and passing — were demoted because the
        # validator had enumerated more behaviours than commands. A demotion that fires on complete
        # evidence teaches its reader to route around it, which is how a guard becomes decoration.
        claimed = {str(p.get("behaviour", "")).strip().lower()
                   for p in good if str(p.get("behaviour", "")).strip()}
        if claimed:
            # …AND THE UNLABELLED PROBES STILL COUNT FOR WHAT IS LEFT. The two arms used to be
            # exclusive: one label anywhere in the report switched the whole criterion from
            # counting to matching, so a MIXED report — some probes labelled, some not — had its
            # unlabelled probes drop out of the reckoning entirely and was demoted for behaviours
            # it had in fact observed. That mixture is now the NORMAL shape: a contract pins its
            # probes in the CONTRACT's wording while the validator enumerates behaviours in its own,
            # so the pinned probe arrives labelled beside the validator's unlabelled ones and the mode
            # flipped on its presence. A rule that fires because evidence was ADDED teaches its
            # reader to send less of it. (Found twice, independently, while the suite was brought
            # onto the pinned-procedure contract — before a paid run could pay for it.)
            # …AND THE FORGIVENESS IS BOUNDED BY THE OLD BAR, not by the count of spare probes
            # alone. Truncating the missing list by that count forgives behaviours chosen by list
            # order, so three junk probes bought a clean report on a criterion naming three
            # behaviours and probing one — the very defect the label arm exists to catch, made
            # reachable on purpose (measured by an outside reviewer the day this landed). The
            # unlabelled probes may only cover the remainder where they would have covered it
            # BEFORE any labels existed: the cardinality bar of the unlabelled arm below.
            # …AND A PROBE THAT CANNOT COME OUT FALSE COVERS NOTHING. Cardinality alone could not
            # tell the honest mixed report from the attack on it: three `echo ok` probes bought a
            # clean report on a criterion naming three behaviours and probing one (reproduced by a
            # reviewer through the real door, after the first bound was added). What separates
            # them is not how many probes there are but whether a probe could observe anything at
            # all — a constant emitter forbids nothing (§1.3), so it is not spare capacity.
            _spare = (len([p for p in good
                           if not str(p.get("behaviour", "")).strip()
                           and not emits_a_constant(p.get("command", ""))])
                      if len(good) >= len(behaviours) else 0)
            if missing := _unobserved_by_label(behaviours, claimed)[_spare:]:
                out[str(e.get("criterion"))] = missing
            continue
        # No labels: cardinality stays the only mechanical proxy available, and the strict reading
        # is the safe one — the case it was built for is a criterion of three behaviours probed once.
        if len(good) < len(behaviours):
            out[str(e.get("criterion"))] = behaviours[len(good):]
    return out


def _unobserved_by_label(behaviours: list, claimed: set) -> list:
    """The behaviours no probe LABEL accounts for.

    Its own function, not a closure inside `underprobed`: the FORM ratchet holds
    `F_function_over_size_limit` at zero, and this matching — three ways of linking a behaviour to
    a label, each one bought by a measured false demotion — is a question of its own.
    """
    # Matched by containment either way, because both strings are the validator's own prose
    # and it paraphrases its own list — "it changes no state" against "lapse handling mutates
    # no node state". Requiring them identical made the LINK depend on wording, so complete
    # evidence was demoted over a rewritten label. What must exist is the link; recognising
    # it is the engine's business, not the writer's.
    # …and containment ALONE is still too literal, because one command legitimately observes
    # several behaviours and gets ONE fused label for all of them. Measured 2026-08-20 on a
    # live run: behaviours ["pytest exits 0", "at least 1 test collected and run"] against
    # the label "pytest exits 0 with >=1 test collected and run" — the same command, really
    # observing both. Containment caught the first and missed the second ("at least 1" vs
    # ">=1"), so a complete report was refused, the validation was re-run, and a second
    # refusal parked the node. Four of ten validator runs in that hour were spent on this,
    # and the barrier was the writer's phrasing, never the coverage.
    # So the fallback is overlap of CONTENT words: a behaviour counts as observed when most
    # of what it says appears in a label. This must not become "no matching at all" — an
    # unrelated label still leaves the behaviour unobserved, which is the case the rule
    # exists for — hence a high bar and a floor under how much must overlap.
    _NOISE = {"the", "a", "an", "is", "are", "it", "its", "and", "or", "of", "to", "in",
              "on", "with", "that", "this", "no", "not", "at", "least", "than", "be"}

    def _words(s: str) -> set:
        return {w for w in re.findall(r"[a-z0-9_]+", s.lower()) if w not in _NOISE}

    # …AND THE OVERLAP IS MEASURED AGAINST THE SHORTER SIDE, not always against the
    # behaviour. A behaviour that carries a literal — an absolute path, a command, a number
    # — has a long word set, so a label that names the same fact in ordinary words scores
    # against a denominator inflated by the literal and is refused. Measured on the HTTP
    # door (wave 27, 2026-09-06): behaviour "ratelimit.py exists at exactly
    # C:/…/gfso-wave27/http/ratelimit.py" against the probe label "ratelimit.py exists at
    # exactly the target path" — the SAME fact, the probe present and run, four words shared
    # out of six on the label and thirteen on the behaviour. The report was refused as
    # "names behaviours it never observed", which was false about it, and the caller paid a
    # wasted run plus a three-times-costlier retry.
    # The floor keeps the loosened arm honest: a label of one or two words would otherwise
    # match anything, so it must carry at least three content words to be validated this way.
    def _covered(b: str) -> bool:
        bl = b.strip().lower()
        if any(bl in c or c in bl for c in claimed):
            return True
        bw = _words(bl)
        if len(bw) < 2:              # too little content to validate overlap on
            return False
        for c in claimed:
            cw = _words(c)
            if not cw:
                continue
            shared = len(bw & cw)
            if shared / len(bw) >= 0.6:
                return True
            if len(cw) >= 3 and shared / len(cw) >= 0.6:
                return True
        return False

    return [b for b in behaviours if not _covered(b)]


PURE_ASSENT = frozenset("""
ok okay k fine good great yes yep yeah y true done complete completed pass passed passes passing
correct right works working worked verified checked confirmed confirm reviewed approved
looksgood looksright looksgreen looksfine seemsright seemsfine seemsgood allgood alldone
nochange nochanges na n/a - -- ... . !
nah nope no not wrong disagree bogus spurious irrelevant whatever
entailment entailed entails hold holds held does do did still indeed obviously clearly actually
simply just applicable applies apply applied incorrect invalid mistaken misunderstood misreading
finding findings claim point objection here there case it this that they them so and but
the a an of to in on at is are was were be been am as by or if then than with without
this that it its it's is are was were be i we trust me us just still already anyway
correctly properly successfully expected fine's fully completely entirely perfectly nicely well
everything all both each every any none sure absolutely definitely totally obviously clearly
""".split())


def is_pure_assent(text: str) -> bool:
    """True when an observation records no observation — only another way of saying "pass".

    Compared on letters alone, so "Looks good!", "LGTM.", "ok :)" and "all good" are one answer.
    A real observation names a command, a file, a number or an output, and cannot survive this.

    THE LIMIT, stated rather than papered over. This is a floor on ASSERTION, not a test for
    EVIDENCE: it refuses text that says "it passed" in other words, and it cannot refuse text that
    says something false. "dave says it works" passes, and so does any invented sentence naming a
    command — because separating a short true observation from a short false one means validation
    content, and no decidable rule does that.

    A tester put it precisely (MCP door, 2026-09-02): the check is keyed on whether the text asserts
    rather than on whether it names a command, a file or a number — which is what its own refusal
    message asks for. That gap is real and is not closed here, because the positive form would refuse
    honest observations ("no output, exit 0" names nothing but is a true report of a run). What is
    closed is the case where nothing was written down; what remains is a person choosing to write a
    false sentence, which the record then carries under their name (§11.6).
    """
    words = [w.strip(".-/") for w in "".join(ch if ch.isalnum() or ch in "/-. " else " "
                                              for ch in str(text).lower()).split()]
    words = [w for w in words if w]
    if not words:
        return True
    # …AND LENGTH IS NOT WHAT SEPARATES A REASON FROM A RESTATEMENT. This returned False for
    # anything over six words, so the restatement the refusal message names — "the entailment does
    # hold" — sailed through, as did "this finding does not apply here" and a paragraph of Lorem
    # ipsum. Three independent doors bisected it and all three landed on the same place: `"no"` was
    # refused and `"xy"` accepted, both two characters, because the rule asked whether every WORD is
    # in a list and length only decided whether it bothered to ask (waves 23–25).
    # What replaces it is the same question over the whole text: a sentence built ENTIRELY out of
    # the vocabulary of assent, negation and restatement says nothing about the plan, at any length.
    # An honest short observation survives it — "no output, exit 0" carries `output` and `exit`,
    # which are not in that vocabulary, and that is exactly the case the strict form must not break.
    joined = "".join(words)
    return joined in PURE_ASSENT or all(w in PURE_ASSENT or w == "lgtm" for w in words)


def content_words(text: str) -> set:
    """The words in `text` that are neither assent, negation, nor a restatement of the conclusion.

    The floor `is_pure_assent` cannot supply: that rule asks whether EVERY word is vocabulary, and
    has nothing to say about two characters of noise. Three doors bisected the pair — `"no"` refused,
    `"xy"` accepted, both two characters — and one of them discharged thirteen findings with about
    sixty characters of `"Blue kettle."` and `"zz"` (waves 23-25). Callers set their own floor on the
    size of this set; three is the number measured to keep honest work passing.
    """
    return {w for w in ("".join(ch if ch.isalnum() or ch in "/-._ " else " "
                                for ch in str(text).lower()).split())
            if w.strip("._-/") and w.strip("._-/") not in PURE_ASSENT}


def probe_labels(per_criterion: Sequence[Mapping]) -> dict[str, list[str]]:
    """Per criterion, the behaviour LABELS its probes carried — what a coverage miss was sought in.

    "It names behaviours it never observed" is the right sentence when a probe is absent and the
    wrong one when a probe is present under another wording, and the reader could not tell which
    they had: an integrator lost a run and paid for a three-times-costlier retry over a paraphrase
    (HTTP door, wave 27, 2026-09-06 — "the refusal text is factually wrong about this report").
    So the demotion says what it compared against, and a wording gap is visible as one.
    """
    out: dict[str, list[str]] = {}
    for e in per_criterion or ():
        probes = probes_of(e)
        labels = sorted({str(p.get("behaviour", "")).strip() for p in probes
                         if str(p.get("behaviour", "")).strip()})
        if labels:
            out[str(e.get("criterion"))] = labels
    return out
