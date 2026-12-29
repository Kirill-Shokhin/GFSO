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

from typing import Iterable, Mapping, Sequence

from gfso.core.types import SignalData, Signal, Verdict

#: on an entry the report passed and the system's own run of a pin failed: what the report ran under it refuted nothing
OVER_A_PASS = "over_a_pass"
#: an entry's exact pinned checks the system ran that did not finish within their own bound: ⊥ for its criterion,
#: written only by `accounting.with_engine_observations`, read by the engine as under-observation (`Engine.record_verdict`)
PAST_BOUND = "past_bound"
#: …those of them whose bound was the system's default, their issuer having stated none: logged as supplied (§2.5)
UNDER_THE_DEFAULT = "under_the_default"
#: an entry's word the system's own run on the delivery does not stand behind — a pin's run shows neither its `expect`
#: nor the one the report cites, the validator changed its copy where the system's own run decides nothing, or a pin it rests
#: on the system's run did not decide short of its bound (not run, printed nothing, its program not found — N7): ⊥ for
#: its criterion, its reasons read as `PAST_BOUND` is (`accounting.with_engine_observations`)
ON_NO_DELIVERY = "on_no_delivery"
#: …the pins of such an entry the system's run did not decide short of their bound (N7): the system's own fault, which
#: the one re-ask on the same delivery meeting again leaves recorded as ⊥ for its issuer (`validate.after_no_verdict`)
SYSTEM_UNDECIDED = "system_undecided"
#: …and beside such a mark, the word the validator itself gave: overwritten, its «reads two ways» was lost under a check cut
#: by its time, the seconds alone were given, and the next validation passed the person's goal unasked
VALIDATORS_WORD = "validators_word"
#: the marks of an entry whose non-pass word is the system's own, from its run of the pins — not the report's
SYSTEMS_WORD = (OVER_A_PASS, PAST_BOUND, ON_NO_DELIVERY, SYSTEM_UNDECIDED)
#: on a probe citing a pinned check the system's own run on the delivery matched: the system's observation, no command
#: the role had to run (`unrun_probes`); written only by `accounting.with_engine_observations`
SYSTEM_RAN = "system_ran"
#: …on one whose command is a run the system recorded held: that record's outcome, beside the validator's own words
SYSTEM_HELD = "system_held"
#: an entry's behaviours its words state that its reporter says nothing observed — the criterion's ⊥ (§2.3), apart from
#: `divergences`, what was observed differing: filed there, a gap was refused to the person as «it is fail» (12-05)
UNOBSERVED = "unobserved"


def unobserved_of(entry: Mapping) -> list[str]:
    """What a report entry says nothing observed (`UNOBSERVED`), each item said."""
    return [s for x in (entry.get(UNOBSERVED) or ()) if (s := str(x).strip())]


def left_out(criteria: Sequence[str], per_criterion: Sequence[Mapping]) -> list[str]:
    """The criteria a report has no entry on — each a conjunct with no value (§2.3)."""
    spoken = {str(e.get("criterion")) for e in per_criterion or ()}
    return [c for c in criteria if c not in spoken]


def coverage_said(criteria: Sequence[str], missing: Sequence[str]) -> str:
    """How much of the contract a report covered, naming what it left out — one wording for its refusal and its reader."""
    return (f"the report covered {len(criteria) - len(missing)} of {len(criteria)} criteria, no entry on: "
            + ", ".join(f"'{c}'" for c in missing))


def word_normal(text: str) -> str:
    """`text` as words alone — case, ё/е, punctuation, quote and dash forms and spacing dropped — framed by spaces."""
    folded = unicodedata.normalize("NFKC", str(text or "")).casefold().replace("ё", "е")
    return " " + " ".join(_NON_WORD.split(folded)).strip() + " "


_NON_WORD = re.compile(r"[\W_]+")
#: the forms one mark is typed in, and the one stop that closes a text
_QUOTES, _DASHES, _LAST_STOP = re.compile(r"[«»„“”]"), re.compile(r"[‐‑‒–—−]"), re.compile(r"(?<=[\w\"'`)\]}%])[.,;]$")


def as_demanded(text: str) -> str:
    """`text` as what it demands: only a copyist's slips folded — ё/е, the forms of a double quote and of a dash, spacing,
    the stop that closes the whole text. Every word in its case, digit, operator and other mark is kept: by `word_normal`
    «N > 5» would be «N < 5», and `-n` is not `-N`."""
    said = unicodedata.normalize("NFC", str(text or "")).replace("ё", "е").replace("Ё", "Е")
    return _LAST_STOP.sub("", " ".join(_DASHES.sub("-", _QUOTES.sub('"', said)).split()))


def quoted_in(quote, text: str) -> bool:
    """Is `quote` words of `text` — each part between `…` found there as written, by `word_normal`? No model reads it:
    an empty quote is words of nothing."""
    said = word_normal(text)
    parts = [w for x in re.split(r"…|\.\.\.", str(quote or "")) if (w := word_normal(x)).strip()]
    return bool(parts) and all(w in said for w in parts)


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


#: a command's last step, after `;`, `||` or a new line, that exits 0 whatever ran before it
_ENDS_0 = re.compile(r"(?:^|;|\|\||\n)\s*(?:true|/bin/true|:|exit\s+0|(?:echo|printf)\b[^|;&\n]*)\s*;?\s*$", re.I)
#: …unless an earlier step can end the shell first
_ENDS_EARLIER = re.compile(r"\bexit\b(?!\s+0\b)|\breturn\b|\bset\s+-\w*e|errexit|\bexec\b")


def exits_0_always(command: str) -> bool:
    """Can a check decided by its exit code (`Probe.by_exit`) come out false at all? Not where its last step exits 0
    whatever ran before it — `:`, `exit 0`, `true`, `cmd; true`, `cmd || true`, `cmd; echo "exit=$?"` — and nothing
    earlier can end the shell: the exit code's form of `emits_a_constant`, the same literal floor (§9.6)."""
    c = str(command or "")
    return bool(_ENDS_0.search(c)) and not _ENDS_EARLIER.search(_ENDS_0.sub("", c))


#: a command's own word that its pipes exit with their failing stage
_PIPEFAIL = re.compile(r"\bset\s+[-+\w\s]*\bpipefail\b")


def pipes_its_exit(command: str) -> bool:
    """Does a check decided by its exit code (`Probe.by_exit`) end in a pipe's last stage? — a `|` (or `|&`) of the
    command's own shell, outside quotes and substitutions (`$( … )`, backticks), `||` not one, where the command does not
    set `pipefail` itself. Its exit is then the last stage's: `pytest -q | tail -3` exits tail's 0 over a red suite. A
    subshell `( … )` is no shelter: it exits with its own last pipeline (`(false | tail -1)`, 0). Nor can the system set
    `pipefail` for it: a stage a closed pipe ends (`yes | head -1`, 141) would fail correct work — which stage's exit
    decides is the command's meaning, its issuer's to write. A shell the command starts (`bash -c '…'`) is not read."""
    c, opened, q, i = str(command or ""), [], "", 0       # …each open `(`: a substitution's (True) or a subshell's
    while i < len(c):
        ch = c[i]
        if q:
            if ch == "\\" and q == '"':
                i += 1
            elif ch == q:
                q = ""
        elif ch == "\\":
            i += 1
        elif ch in "'\"`":
            q = ch
        elif ch == "(":
            opened.append(c[i - 1:i] == "$")
        elif ch == ")":
            opened = opened[:-1]
        elif ch == "|" and not any(opened):
            if c[i + 1:i + 2] != "|":
                return not _PIPEFAIL.search(c)
            i += 1
        i += 1
    return False


def validate_fail_has_criteria(signal_data: SignalData) -> bool:
    """Invariant 3, the arity half: FAIL must specify failed criteria.

    `fail_names_this_contract` is the other half. They are separate because a caller that named
    nothing and a caller that named the wrong thing need different sentences.
    """
    if signal_data.signal != Signal.FAIL:
        return True
    return len(signal_data.failed_criteria) > 0


def validate_reject_has_justification(signal_data: SignalData) -> bool:
    """REJECT_CHALLENGE(justification) (§11.2): the issuer's feature against ignoring feedback (§16.10) — a rejection
    carrying no words of why is the dismissal it exists to price."""
    return signal_data.signal != Signal.REJECT_CHALLENGE or bool(str(signal_data.justification or "").strip())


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
    whose own setup failed in a later round met its demand with nothing validated (series 2 REF 2, 2026-10-29)."""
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
                           require_probe: bool = False) -> list[str]:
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

    if missing := left_out(names, per_criterion):
        # …SAYING WHAT TO ADD: a criterion spoken to only outside its own entry was refused here as a bare "no verdict"
        # (AUTO coreutils, 2026-10-10) — free text carries no verdict word and no probe, so the refusal names the entry
        defects.append(f"{coverage_said(names, missing)} — V = AND over ALL criteria (§2); an unevaluated criterion is "
                       f"⊥, not pass. Speak to every criterion under its exact name — in a validator's report, its own "
                       f"`per_criterion` entry {{criterion: '{missing[0]}', verdict, evidence, observations, "
                       f"divergences}}")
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
            # …NAMING BOTH places, never «it is fail»: the field cannot tell an observation from a gap filed in it, and
            # «I did not probe …» was told to the person as a fail (12-05) — a FAIL is what was observed (Inv-3)
            defects.append(
                f"criterion '{name}' is marked pass while the report itself records a divergence "
                f"from what it states ({'; '.join(div)}) — no pass stands beside one (Inv-2, §12.8): what was not "
                f"observed is no divergence, it goes under `unobserved` and leaves the criterion undecided (⊥, §2.3); "
                f"what was observed differing refutes it, its word `fail`. No register entry turns either into a pass: "
                f"ACCEPTED_RISKS (§9.2) holds risk factors of the decomposition and retires no "
                f"criterion. If the criterion itself is wrong, the issuer changes it "
                f"(`edit_criteria`) or accepts the gap by his own act — a verdict cannot")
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
                    f"criterion '{name}' carries no reproducible observation — a verdict states what it "
                    f"OBSERVED, so every criterion needs `observations: [{{behaviour, command, printed}}]`: the "
                    f"command to re-run against the delivered artifact, and what it printed. An assessment with no "
                    f"re-runnable observation is not evidence. When the behaviour IS an absence — nothing printed, no "
                    f"file written, no second line — make the absence PRINT: pipe through `wc -l` and quote `0`, "
                    f"`echo \"EXIT=$?\"`, or `test ! -e x && echo ABSENT`. Nothing printed is not an observation of "
                    f"silence, it is the absence of an observation")
            elif not behaviours:
                defects.append(
                    f"criterion '{name}' names no behaviours — one observation per behaviour its words state, "
                    f"keyed by it. A criterion asserted whole and tested in part is the false-PASS this closes")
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
        if any(str(p.get("command", "")).strip() and not (p.get(SYSTEM_RAN) or p.get(SYSTEM_HELD)) for p in probes_of(e)):
            out.append(str(e.get("criterion")))
    return out


def underprobed(per_criterion: Sequence[Mapping]) -> dict[str, list[str]]:
    """Criteria whose named behaviours were not all observed → {criterion: unobserved behaviours}: a behaviour is
    observed by a probe labelled with it, exactly — a validator keys each observation by its behaviour
    (`accounting.as_recorded`) — that names a command and what it printed (`good_probes`).

    NOT a malformed report: the verdict is well-formed, its EVIDENCE is short of what the criterion demands. So this is
    not ⊥ at the report level, it is ⊥ at the CRITERION level — an unobserved conjunct is not decided, so it cannot be
    `pass` (§2.3), and the node goes back naming exactly what was never observed. Measured: a criterion naming three
    behaviours passed on one honest probe of the first, and the delivery closed as done with the second broken. Keyed
    by the behaviour itself, no label is matched to another's paraphrase: the fuzzy matcher that stood here was bought
    by validators listing behaviours in one wording and labelling probes in another. An entry whose probes carry no
    label at all — a record written by a door of the engine's own, not a validator's report — is held to their number,
    the system's rows of its pins not among them: the strict reading of three behaviours probed once."""
    out: dict[str, list[str]] = {}
    for e in per_criterion or ():
        good = good_probes(e)
        behaviours = list(dict.fromkeys(b for b in (str(x).strip() for x in e.get("behaviours") or ()) if b))
        seen = {b for p in good if (b := str(p.get("behaviour", "")).strip())}
        if missing := ([b for b in behaviours if b not in seen] if seen else
                       behaviours[len([p for p in good if not p.get(SYSTEM_RAN)]):]):
            out[str(e.get("criterion"))] = missing
    return out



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


