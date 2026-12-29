"""The pinned decision procedure: its identity, its digest, what a contract must pin, where its inputs are laid, and how
an output is read against `expect`. What a report of RUNNING it accounts for is read in `accounting.py`.

Why this module exists at all. A criterion is typed as a decidable predicate (§2.2, A1), but a text
like "for ANY accepted program the output matches gcc" decides nothing on its own — the domain is
infinite. What used to close the gap was the VALIDATOR: it invented a probe set at validation time, a
different one each round, and the engine asked only that every behaviour the validator ITSELF had
named carry a probe (`invariants.underprobed`). So a PASS said "the validator checked what the validator
felt like checking", and the one number the canon makes non-negotiable — when the graph says PASS,
the promise was executed — could not be read off the graph at all. Measured on `c_compiler`
(2026-09-19/20): a root closed PASS by an independent validator, and a 205-probe corpus written from
the same contract found 34 real divergences inside that closed tree.

The procedure is therefore part of the criterion, authored with it and before execution
(pre-registration is Inv-1's, §12.14 — criteria are fixed at ASSIGN and no change is silent), and
the residue is stated rather than closed: behaviour outside P is unchecked — the FM-3 boundary
(Ch. 8), which no structural check guards and this one does not pretend to.
"""
from __future__ import annotations

import functools
import hashlib
import os
import re
from dataclasses import dataclass, fields, replace
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath
from typing import Iterable, Mapping, Optional

from gfso import config as _config
from gfso.core.graph.model import MAX_BOUND_S, bound_seconds
from gfso.core.types import INPUTS_TOKEN, Criteria, Probe, files_at
from gfso.core.protocol.bash_grammar import bash_refuses
from gfso.core.protocol.probe_runs import (OFF_THE_WORKDIR, UNITTEST_UNIMPORTABLE, probes_off_the_workdir,
                                           probes_unittest_cannot_import)
from gfso.core.protocol.invariants import emits_a_constant, exits_0_always, pipes_its_exit


def probe_key(command) -> str:
    """A command as a probe's identity reads it: whitespace runs as one, the ends stripped. THE one key — a
    report matched to its pin, a corpus carried to a re-written probe all look a probe up by it,
    and one spelling apart would lose the match silently."""
    return " ".join(str(command or "").split())


_norm = probe_key


def probe_id(criterion_name: str, probe: Probe | Mapping) -> str:
    """The stable name of one pinned probe: `<criterion>#<8 hex over the command it pins>`.

    The identity is the COMMAND, not the position: a procedure that gains a probe must not rename
    the ones already there, or a report naming what it ran would stop matching what was pinned the
    round before.
    """
    probe = Probe.of(probe)
    # THE COMMAND ALONE, deliberately — the inputs move the procedure's DIGEST, not the probe's
    # NAME. A report is matched to a pinned probe by its id AND, when it spells none, by its command
    # (the schema tells the validator so in as many words), and a report carries no `inputs` — so
    # seeding the id with them broke the fallback for exactly the probes that carry a corpus: an
    # honest validator that ran what the packet told it to run had its PASS demoted to `undecidable`,
    # its probe counted as unrun AND counted again as exploration beyond the procedure. Measured by
    # an outside reviewer; the repo's own history says what that bookkeeping costs — 140 of 151
    # useless reports failed on it.
    # …AND NOT THE VALIDATION ROUND: a validator's own file sits in that round's scratch (`<task>_<epoch>`, beside the
    # delivery — `validate._validation_place`), so one probe run in four rounds keeps one name
    seed = _ROUND.sub(r"\1{round}", _norm(probe.command)) or _norm(probe.procedure) or _norm(probe.behaviour)
    return f"{_norm(criterion_name)}#{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:8]}"


#: The round of a validation's scratch in a path: `.gfso-scratch-<delivery>/<task>_<epoch>/`.
_ROUND = re.compile(r"(\.gfso-scratch-[^/\\\s'\"]+[/\\][^/\\\s'\"]*?_)\d+(?=[/\\])")
def inputs_digest(probe: Probe) -> str:
    """'' for a probe that carries no files, so every id and digest pinned before inputs existed stays."""
    if not probe.inputs:
        return ""
    h = hashlib.sha256()
    for path, body in sorted(probe.inputs):
        h.update(b"\x04" + path.encode("utf-8") + b"\x05" + body.encode("utf-8"))
    return h.hexdigest()[:16]


def probes_from(criterion: Mapping) -> tuple[Probe, ...]:
    """The pinned procedure as an authoring door hands it over: `{"check": [{behaviour, command,
    expect}]}`. One reader for every door — the decomposer, the agent door and the HTTP door each
    parse a criterion, and a key one of them silently ignores is a contract that arrives without
    its procedure and gates nothing."""
    raw = (criterion or {}).get("check") or ()
    if isinstance(raw, Mapping):
        raw = [raw]
    return tuple(Probe.of(p) for p in raw if isinstance(p, (Probe, Mapping)))


def pinned_probes(criteria: Iterable[Criteria]) -> dict[str, list[dict]]:
    """{criterion name: [{id, behaviour, command, expect}]} — the procedure as the contract pins it."""
    out: dict[str, list[dict]] = {}
    for c in criteria or ():
        out[c.name] = [dict(p.to_dict(), id=probe_id(c.name, p)) for p in (c.check or ())]
    return out


def procedure_digest(criteria: Iterable[Criteria]) -> str:
    """A 16-hex digest over every pinned probe of a contract, criterion by criterion.

    Recorded with a PASS so the verdict names WHAT was run, not only that something was. It is a
    pure function of the spec, so the audit log's stored spec of every ASSIGN reproduces it — no
    second copy of the contract has to be kept in step with the first.
    """
    h = hashlib.sha256()
    for c in sorted(criteria or (), key=lambda x: _norm(x.name)):
        h.update(b"\x00" + _norm(c.name).encode("utf-8"))
        for p in sorted(c.check or (), key=lambda p: (_norm(p.command), _norm(p.behaviour))):
            h.update(b"\x01" + _norm(p.behaviour).encode("utf-8"))
            h.update(b"\x02" + _norm(p.command).encode("utf-8"))
            h.update(b"\x03" + _norm(p.expect).encode("utf-8"))
            if p.inputs:
                h.update(b"\x06" + inputs_digest(p).encode("utf-8"))
            if p.exact:       # only where set: every digest pinned before the field stays
                h.update(b"\x07")
            if p.bound_s is not None:     # …and the bound it decides within, its issuer's where stated (`Probe.bound_s`)
                h.update(b"\x08" + repr(bound_seconds(p.bound_s)).encode("utf-8"))
            if p.procedure:       # …a reader's check, only where set
                h.update(b"\x09" + _norm(p.procedure).encode("utf-8"))
    return h.hexdigest()[:16]


def decision_digest(spec) -> str:
    """A 16-hex digest over what a validation reads of a contract: the node's description, each criterion's words and
    its pinned procedure (`procedure_digest`) — the contract's part of a validation's whole input
    (`Engine.validation_input`)."""
    h = hashlib.sha256(procedure_digest(spec.criteria).encode("utf-8"))
    h.update(b"\x0a" + _norm(spec.description).encode("utf-8"))
    for c in sorted(spec.criteria or (), key=lambda x: _norm(x.name)):
        for part in (c.name, c.description, c.input, c.expected):
            h.update(b"\x00" + _norm(part).encode("utf-8"))
    return h.hexdigest()[:16]


def claim_digest(spec, register=None) -> str:
    """A digest over the WHOLE claim: the criteria, their pinned procedures, the risk register and
    the declared scope.

    `procedure_digest` answers "did the CHECK move"; that is not the same question as "did the
    CLAIM move", and reading the first as the second is a false green. Measured on `c_compiler`
    (2026-09-20/21): the procedures never changed, so the closure read `procedure_moved_since_
    authoring: false` — while the agent grew the accepted-risk register from seven entries to nine
    after the work had started, and six of the divergences an independent corpus later found in
    that closed tree sat behind exactly those entries. Narrowing by exclusion is the cheapest way
    to make a claim true, which is why it is the one that has to be visible.
    """
    h = hashlib.sha256()
    h.update(procedure_digest(spec.criteria or ()).encode("utf-8"))
    # BOTH carriers, each under its own tag: the packet's pre-fill is its issuer's, the split's register its
    # decomposer's (§9.2) — either narrows the claim, and reading one at authoring and the other now was a false move
    for tag, items in ((b"\x10", spec.accepted_risks), (b"\x12", register.items if register is not None else ())):
        for n in sorted(items or (), key=lambda r: _norm(r.item)):
            h.update(tag + _norm(n.item).encode("utf-8"))
    for x in sorted(spec.scope or ()):
        h.update(b"\x11" + _norm(x).encode("utf-8"))
    return h.hexdigest()[:16]


def criteria_without_procedure(criteria: Iterable[Criteria]) -> list[str]:
    """The criteria that pin no runnable probe — i.e. that decide nothing as written (A1).

    A probe with no command pins nothing: the whole defect being repaired here is a procedure
    supplied later out of someone's head, and a behaviour named with no way to observe it is that
    same defect written one line higher.

    A declared Dep edge is no criterion (§2.7), so nothing here asks it for a probe: the coupling holds by the
    producer's own PASS, and the integration implication is the PARENT's (§6.5, §8.7). A criterion that reads a
    producer's result (`depends_on`, `add_dependency(..., check=[…])`) is a criterion like any other.
    """
    return [c.name for c in (criteria or ()) if not any(p.pins for p in (c.check or ()))]


def misformed_checks(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: why each of its checks is neither form} — a check is a COMMAND the system runs or a PROCEDURE in words a
    reader performs, which its issuer states by the one field he fills: both filled leave who performs it unsaid, neither
    pins anything, and a reader's check carrying `expect`, `inputs`, `exact` or `bound_s` holds a command's fields that
    nothing runs."""
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        for p in c.check or ():
            label = p.behaviour.strip() or "a check"
            if p.command.strip() and p.procedure.strip():
                out.setdefault(c.name, []).append(f"«{label}» carries both a `command` and a `procedure`")
            elif not p.pins:
                out.setdefault(c.name, []).append(f"«{label}» carries neither a `command` nor a `procedure`")
            elif p.in_words and (got := [k for k, v in (("expect", p.expect.strip()), ("inputs", p.inputs),
                                                         ("exact", p.exact), ("bound_s", p.bound_s is not None)) if v]):
                out.setdefault(c.name, []).append(f"«{label}» is a procedure in words and carries {', '.join(got)}")
    return out


def unparsed_commands(criteria: Iterable[Criteria]) -> list[tuple[str, str, str]]:
    """[(criterion, command, bash's words)] for each command check whose text bash cannot parse (`bash_refuses`) — a
    pin no delivery can pass, whoever checks the node (form item (1), §20.10): the field filled says who performs a
    check, and a `command` is run by the system wherever the validator is appointed, now or later. Words written there
    with a parenthesis (`прочитать запись итогов (PM)`) ran and FAILED a held meeting's delivery. Only bash's own
    refusal is read: words bash parses run, and a program it would not find may be one the work puts there
    (`observe.missing_program`) — refused, a truthful sender's one lift would be a misfiled check (§12.16 (ii))."""
    return [(c.name, p.command, why) for c in criteria or () for p in (c.check or ())
            if p.command.strip() and not p.procedure.strip() and (why := bash_refuses(p.command))]


def inputs_unpinned(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: [ids of its probes that read `{inputs}` and pin nothing there]}: such a probe runs over an empty
    directory, so its verdict reads what was never pinned. A machine issuer's re-decomposition restated its children
    from the packet, which shows a probe's inputs only as a count, and would have admitted exactly this
    (GB_c_compiler_tmp5cb096)."""
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        if bad := [probe_id(c.name, p) for p in (c.check or ()) if INPUTS_TOKEN in (p.command or "") and not p.inputs]:
            out[c.name] = bad
    return out


#: what the shell hands a program as written, so a brace inside it is the program's (awk, JSON, a heredoc's C source)
_QUOTED = re.compile(r"""<<-?\s*['"]?(\w+)['"]?[^\n]*\n.*?^\s*\1\s*$|'[^']*'|"(?:\\.|[^"\\])*\"""", re.S | re.M)
#: an unquoted `{name}` no `$` expands and no run fills — the system fills `{inputs}` alone
_PLACEHOLDER = re.compile(r"(?<!\$)\{(?!inputs\})[A-Za-z_]\w*\}")


def unfilled_placeholders(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: the placeholders its pinned commands carry} — `{exec}`, `{workspace}`: run as written, such a command
    runs nothing anyone meant, and no truthful report can cite it as run (§12.16 (ii); `{exec}` ×142 in one AUTO run's
    pins, tmyl10584)."""
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        if found := [m for p in (c.check or ()) for m in _PLACEHOLDER.findall(_QUOTED.sub(" ", p.command or ""))]:
            out[c.name] = list(dict.fromkeys(found))
    return out


#: a file a command names under `{inputs}` — a literal name; a glob or a shell variable names no one file
_NAMED_INPUT = re.compile(re.escape(INPUTS_TOKEN) + r"/([^\s'\";|&<>()]+)")
#: …a file the command itself makes there — a redirect's or an `-o`'s target — which no one has to pin (critic)
_MADE_INPUT = re.compile(r"(?:>>?|-o)\s*" + re.escape(INPUTS_TOKEN) + r"/([^\s'\";|&<>()]+)")
_PATTERN = re.compile(r"[*?\[\]${}`]")


def _segments(path: str) -> str:
    """`path` with its empty and `.` segments dropped: `./fixture//a.txt` is `fixture/a.txt`."""
    return "/".join(x for x in path.split("/") if x not in ("", "."))


def _names_pinned(name: str, have: set) -> bool:
    """Whether `name` under `{inputs}` reaches what the probe pins, read as the path it names: `fixture/.` is the
    directory `fixture` that pinned files under it make (stranger run s17b: the core criterion's `{inputs}/fixture/.`
    was refused twice, then dropped from the plan); one ending in `/` names a directory, never a pinned file
    (`data.csv/.` fails on Linux); a `..` climbs where nothing is pinned, so it is read as written (critic)."""
    k = _segments(name)
    if ".." in k.split("/"):
        return name in have
    return not k or (k in have and not name.endswith(("/", "/."))) or any(h.startswith(k + "/") for h in have)


def inputs_named_not_pinned(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: [`{inputs}/<file>` its probes name that the probe itself does not pin]}: each probe's inputs are laid
    down in its own directory, so a file pinned under a sibling probe, or nowhere, is "cannot open" at validation — a
    false FAIL of every delivery, correct ones included (V3_cc2's `builtins_memory_setjmp_va`, read on the oracle's
    good trees, 2026-10-31)."""
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        for p in c.check or ():
            have = {_segments(input_name(path)) for path, _ in _input_items(p.inputs)}
            made = set(_MADE_INPUT.findall(p.command or ""))
            bad = [n for n in dict.fromkeys(_NAMED_INPUT.findall(p.command or "")) if n not in made
                   and not _PATTERN.search(n) and not _names_pinned(n, have)]
            if bad:
                out.setdefault(c.name, []).extend(f"{INPUTS_TOKEN}/{n}" for n in bad)
    return out


def twin_probes(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: [ids two or more of its probes share]}. A probe's id is its command, so two probes of one
    criterion with one command — `python {inputs}/probe.py` twice over different files — are laid down in one
    directory, the second file over the first, and one report entry accounts for both: one of them is never
    run while the record says it was."""
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        ids = [probe_id(c.name, p) for p in (c.check or ())]
        if twins := sorted({i for i in ids if ids.count(i) > 1}):
            out[c.name] = twins
    return out


def _twins_said(name: str, ids: list[str], criteria: list) -> str:
    """The refusal of `twin_probes`, each repeated id told as its checks are written, all of what lifts it at once: a
    command run twice is laid down over itself and never run; checks in words are named by their `procedure` text, so
    equal texts are one record entry, and one equal to a command's text is one entry with a run. A check pinning nothing
    is `misformed_checks`' to refuse, and not counted here: "" where only such checks repeat."""
    c, said = next(c for c in criteria if c.name == name), []
    for i in ids:
        kinds = [not p.in_words for p in map(Probe.of, c.check or ()) if p.pins and probe_id(name, p) == i]
        runs, words = kinds.count(True), kinds.count(False)
        if runs > 1:
            said.append(f"two probes of one criterion run one command ({i}) — a probe is named by its command, so the "
                        f"second would be laid down over the first and never run; give each its own (its own file name "
                        f"under {{inputs}})")
        if words and runs:
            said.append(f"{'each check' if words > 1 else 'a check'} in words says the very text a command check runs "
                        f"({i}) — one record entry for a statement and a run; reword "
                        f"{'each, each to a text of its own' if words > 1 else 'it'}")
        elif words > 1:
            said.append(f"{words} checks in words say the same `procedure` text ({i}) — a check in words is named by that "
                        f"text, so the record would hold one entry for all; give each its own `procedure` text, or keep "
                        f"one")
    return f"{name}: " + "; ".join(said) if said else ""


def unsafe_input_paths(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: [input paths that cannot be materialized inside the probe's own directory]}.

    An input is written by the system under a directory the validator owns; a path that is absolute
    or climbs out of it would write somewhere else — into the delivery, say — and a procedure that
    cannot be laid down as pinned decides nothing."""
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        bad = [path for p in (c.check or ()) for path, _ in p.inputs
               if not path.strip() or PurePosixPath(path.replace("\\", "/")).is_absolute()
               or ":" in path or ".." in PurePosixPath(path.replace("\\", "/")).parts]
        if bad:
            out[c.name] = bad
    return out


def _input_items(inputs) -> list[tuple[str, str]]:
    """A probe's pinned files as (path, body), whichever shape carries them: a spec's dict or pairs, a `Probe`'s tuple, or
    the answer's own [{path, content}] — read as `body`, every file a model wrote that way came out empty and its move
    was refused as pinning EMPTY inputs (9 refusals in GB_c_compiler_tnl51c552); `Probe` reads `content` the same way."""
    if isinstance(inputs, dict):
        return [(str(k), str(v or "")) for k, v in inputs.items()]
    return [(str(x[0]), str(x[1] or "")) if isinstance(x, (list, tuple))
            else (str(x.get("path")), str(x.get("content") or "")) for x in inputs or ()]


def input_name(path: str) -> str:
    """A pinned file's path inside its probe's inputs directory: the `{inputs}` token is the command's, not the path's."""
    return path.replace("\\", "/").removeprefix(INPUTS_TOKEN + "/")


def pinned_files(criteria: Iterable) -> dict[tuple, str]:
    """The content every probe of these criteria pins, by (criterion, command, file) — and by (criterion, file) only
    where every probe of that criterion pins one content under that name: two probes of one criterion, or two parts'
    criteria of one name, over different files of one name must not lend each other's (critic, 2026-10-22)."""
    by_cmd: dict[tuple, str] = {}
    by_name: dict[tuple, set] = {}
    for c in criteria or ():
        name, check = (c.get("name"), c.get("check")) if isinstance(c, dict) else (c.name, c.check)
        for p in check or ():
            cmd = probe_key(p.get("command") if isinstance(p, dict) else p.command)
            for path, body in _input_items(p.get("inputs") if isinstance(p, dict) else p.inputs):
                if body:
                    by_cmd.setdefault((str(name), cmd, input_name(path)), body)
                    by_name.setdefault((str(name), input_name(path)), set()).add(body)
    return {**{k: next(iter(v)) for k, v in by_name.items() if len(v) == 1}, **by_cmd}


def with_named_files(criterion: dict, files: dict[tuple[str, str], str]) -> dict:
    """The criterion with each probe that NAMES files without their content given the content its plan already pins
    under that criterion (`pinned_files`), every path's `{inputs}` token normalized away. A model writing a probe reads
    a projection that shows its command and never the corpus behind `{inputs}`: re-homing a root's 21 probes into an
    integration node, the machine issuer pinned all 41 files empty under `{inputs}/<name>` paths, the command reworded,
    and every validation read empty inputs for twelve rounds until the ceiling (GB_sql_database_tnajs5800,
    2026-10-22). A body written stands; a probe pinning nothing (`inputs` absent or empty) is not touched."""
    if not isinstance(criterion, dict) or not criterion.get("check"):
        return criterion
    def _probe(p):
        if not isinstance(p, dict) or not p.get("inputs"):
            return p
        name, cmd = str(criterion.get("name")), probe_key(p.get("command"))
        return {**p, "inputs": {input_name(path): body or files.get((name, cmd, input_name(path)))
                                or files.get((name, input_name(path)), "") for path, body in _input_items(p["inputs"])}}
    return {**criterion, "check": [_probe(p) for p in criterion["check"]]}


def unread_inputs(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: [commands that carry inputs and never name `{inputs}`]} — files pinned and not read,
    so the command still observes whatever the working directory holds at validation time."""
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        bad = [p.command for p in (c.check or ()) if p.inputs and INPUTS_TOKEN not in p.command]
        if bad:
            out[c.name] = bad
    return out


#: A scratch path every validation run shares — `/tmp/u1`, `/var/tmp/x` — not one made for this run.
#: A scratch place every validation run shares: `/tmp`, `/var/tmp`, `/dev/shm` as a path — written to, `cd`-ed into
#: or named in a variable (`D=/tmp`). Not one made per run: a path carrying the process id (`/tmp/.cu_$$`) or a
#: `mktemp` template or directory (`mktemp /tmp/u.XXXXXX`, `mktemp -p /tmp`). A loop variable (`/tmp/B$sz`) names
#: the same file in every run, so it is shared.
_SHARED_SCRATCH = re.compile(r"(?<![\w$}/.-])/(?:var/tmp|tmp|dev/shm)(?:/[\w.$-]+|/\$\{?\w+\}?)*")


def _shares_scratch(command: str) -> bool:
    return any(not ("$$" in m.group(0) or "XXX" in m.group(0)
                    or "mktemp" in command[max(0, m.start() - 40):m.start()])
               for m in _SHARED_SCRATCH.finditer(command or ""))


#: The one wording of that refusal, for every door that admits a contract.
SHARED_SCRATCH = ("these pinned probes keep scratch files at a fixed path every validation run shares, so two nodes "
                  "validated at once overwrite each other's files and a verdict depends on who ran alongside "
                  "(measured: `tail` and `uniq` of one plan both wrote `/tmp/u1`) — make the scratch the run's own: "
                  "`T=$(mktemp -d); … $T/u1 …`")


def shared_scratch(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: [pinned commands that write or read scratch at a fixed shared path]}. A procedure is pinned so
    that it decides the same way whoever runs it (Inv-1); one whose files another run can rewrite mid-check
    decides by the schedule instead. `mktemp -d` or the probe's own `{inputs}` is per run."""
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        bad = [p.command for p in (c.check or ()) if _shares_scratch(p.command)]
        if bad:
            out[c.name] = bad
    return out


#: A `cd`/`pushd` into a literal absolute directory — `/…`, `C:\…`, `~` — not a token (`{inputs}`) or a variable (`$T`).
_CD_ABSOLUTE = re.compile(r"(?:^|[;&|(]|\s)(?:cd|pushd)\s+[\"']?(?:/|~|[A-Za-z]:[\\/])")

#: The one wording of that refusal, for every door that admits a contract.
LEAVES_THE_WORKDIR = ("its probe changes into an absolute directory, so it checks whatever stands there rather than the "
                      "work this node delivers — a probe runs in its node's own working directory; name the files by "
                      "relative paths")


def probes_that_leave_the_workdir(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: [pinned commands that `cd` into an absolute directory]}. A plan is written before the work has a
    place, so any absolute directory a probe names is a guess: a plan's author running where the server stands pinned
    `cd <state home> && …` on all 72 probes, the validators ran their own commands instead, and one following a probe
    removed the project's database (GB_sql_database_tmzgc0724, 2026-10-16). Lifted by the decomposer's re-pin
    (§12.16 (ii))."""
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        if bad := [p.command for p in (c.check or ()) if _CD_ABSOLUTE.search(p.command or "")]:
            out[c.name] = bad
    return out


def criterionless(criteria: Iterable[Criteria]) -> Optional[str]:
    """Why a contract with no criterion the node itself decides is no packet — or None when it has one.

    A task's criteria are a finite NONEMPTY set of decidable predicates (§2.2). Over the empty set
    V is the empty AND: every result passes and "every criterion pins its check" holds of nothing —
    the measured shape (spreadsheet_engine, 2026-10-11): an authoring that came back empty built a
    root with `criteria: []`, a system executor took it, and its delivery waited in VALIDATING for a
    verdict over nothing."""
    if criteria:
        return None
    return ("the contract has no criterion the node itself decides — a task's criteria are a finite NONEMPTY set of "
            "decidable predicates (§2.2, A1), and over none every result passes; give it at least one "
            "criterion with its `check: [{behaviour, command, expect}]` (or `[{behaviour, procedure}]`)")


def admission_defects(criteria: Iterable[Criteria]) -> list[str]:
    """Every defect a contract's admission refuses, said once each — the ONE ladder: the issuer's ASSIGN
    (`admission.refuse_a_contract_that_pins_nothing`), an installed revision (`loop._validate_effects`), the plan's author
    before a build (`decompose._refused_probes`) and CHECK `A1:procedure` read it. Written three times, the rungs came
    in three orders with three wordings and one copy lacked the first rung (ortho audit, D-F7)."""
    crit = list(criteria or ())
    if why := criterionless(crit):
        return [why]
    out = [f"{k}: the contract would pin no check on it — nothing would decide it but a probe improvised at "
           f"validation time (A1, §2; pre-registration, Inv-1 §12.3); give it `check: [{{behaviour, command, expect}}]`, "
           f"or `[{{behaviour, procedure}}]` where no command decides it"
           for k in criteria_without_procedure(crit)]
    out += [f"{k}: {'; '.join(v)} — a check is EITHER a `command` the system runs (with its `expect`, `inputs`, `exact`, "
            f"`bound_s`) OR a `procedure` in words for the checker to perform, its issuer's choice by the field filled; "
            f"give each exactly one" for k, v in sorted(misformed_checks(crit).items())]
    out += [f"{k}: its check `{cmd[:200]}` is text bash cannot parse ({why}) — a `command` is what the system runs, "
            f"and no delivery makes this one run; write a command bash reads, or give the check in words as its "
            f"`procedure` for its checker to perform" for k, cmd, why in unparsed_commands(crit)]
    out += [w for k, v in sorted(twin_probes(crit).items()) if (w := _twins_said(k, v, crit))]
    out += [f"{k}: its probe reads {INPUTS_TOKEN} and pins nothing there ({', '.join(v)}) — it would run over an empty "
            f"directory; pin the files it reads in its `inputs`" for k, v in sorted(inputs_unpinned(crit).items())]
    out += [f"{k}: its probe carries {', '.join(v)}, which no run fills — the system fills {INPUTS_TOKEN} alone, so the "
            f"command would run as written; write out what it stands for (quote it if the program reads it literally)"
            for k, v in sorted(unfilled_placeholders(crit).items())]
    out += [f"{k}: its probe names {', '.join(v)} and does not pin it — each probe's inputs are laid down in its own "
            f"directory, so a file pinned under another probe or nowhere cannot be opened; pin it in THIS probe's `inputs`"
            for k, v in sorted(inputs_named_not_pinned(crit).items())]
    out += [f"{k}: pinned input file(s) it feeds or runs are EMPTY ({', '.join(v)}) — the probe would run over nothing "
            f"and decide nothing; write their content (an empty expected output under `diff`/`cmp` is fine, and an empty "
            f"stdin is `< /dev/null`)" for k, v in sorted(empty_inputs(crit).items())]
    out += [f"{k}: pinned inputs would land outside their own probe's directory ({', '.join(v)}) — the system writes "
            f"them at validation time under a directory the validator owns; give each a relative path inside it"
            for k, v in sorted(unsafe_input_paths(crit).items())]
    out += [f"{k}: {OFF_THE_WORKDIR} — {', '.join(v)}" for k, v in sorted(probes_off_the_workdir(crit).items())]
    out += [f"{k}: {UNITTEST_UNIMPORTABLE} — {', '.join(v)}" for k, v in sorted(probes_unittest_cannot_import(crit).items())]
    out += [f"{k}: {SHARED_SCRATCH} — {', '.join(v)}" for k, v in sorted(shared_scratch(crit).items())]
    out += [f"{k}: {LEAVES_THE_WORKDIR} — {', '.join(v)}" for k, v in sorted(probes_that_leave_the_workdir(crit).items())]
    out += [f"{k}: every probe it pins emits a constant ({', '.join(v)}) and cannot come out false, so the criterion "
            f"forbids nothing (§1.3, §9.6) and a PASS on it observes no work; pin a command that runs the delivery"
            for k, v in sorted(hollow_procedures(crit).items())]
    out += [f"{k}: its check decided by its exit code holds a `|` ({', '.join(v)}) — {PIPE_REFUSED}; or write "
            f"`set -o pipefail;` before it yourself (a stage a closed pipe ends, as `| head`, then fails the run too), or "
            f"give the check an `expect`"
            for k, v in sorted(piped_exits(crit).items())]
    out += [f"{k}: {UNBOUNDED_CHECK} — {', '.join(v)}" for k, v in sorted(unrunnable_bounds(crit).items())]
    out += [f"{', '.join(v)}: two checks in words state one behaviour «{b}» — a check in words is performed by the "
            f"observation keyed by its behaviour, so two keyed alike leave no word on which was performed and neither "
            f"can pass; give each its own behaviour" for b, v in sorted(shared_word_behaviours(crit).items())]
    return out


def shared_word_behaviours(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{behaviour: the criteria whose checks in words state it} for each behaviour two DIFFERENT checks in words of
    the contract state (`same_probe`: a copy of one check is that check). `accounting.performed` reads a check in words
    performed by the observation keyed by its behaviour, and two keyed alike were each left unperformed (critic over
    B3)."""
    by: dict[str, dict] = {}
    for c in criteria or ():
        for p in c.check or ():
            if p.in_words:
                by.setdefault(_norm(p.behaviour), {}).setdefault(same_probe(p), set()).add(c.name)
    return {b: sorted(set().union(*g.values())) for b, g in by.items() if len(g) > 1}


def unrunnable_bounds(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: [the stated bound]} of each probe whose `bound_s` no validation can run it under: not seconds above 0,
    or past the validation's own bound (`check_bound_limit`). One bounded past it is cut by the validation every time and
    decides nothing (A1 (i)); one unbounded is no finite procedure (§12.15)."""
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        for p in c.check or ():
            if not p.in_words and p.bound_s is not None and not (
                    (s := bound_seconds(p.bound_s)) and s <= check_bound_limit()):
                out.setdefault(c.name, []).append(f"bound_s {p.bound_s!r}")
    return out


def check_bound_limit() -> float:
    """The longest bound a check may state: the server's own T_validate (§12.2), whose remainder caps every validation's
    run (`validate._validation_cap`); none set, the longest a bound may be at all (`MAX_BOUND_S`)."""
    return _config.state_bound("VALIDATING") or MAX_BOUND_S


#: what an author is told `{inputs}` holds: each check's own files (`inputs_named_not_pinned`), an empty one refused where
#: `empty_inputs` reads it as run or fed
INPUTS_HELD = ("Under `{inputs}` the system lays the files THIS check pins and nothing else: no file of another check, and not "
               "the work, which stands in the working directory, named by a relative path. A pinned file that is empty or only "
               "blanks is refused where the command feeds it as `< {inputs}/name`, runs it as `bash {inputs}/name` (or `sh`, "
               "`python`, `python3`, `source`, `.`) at the command's start or after `;`, `&`, `|` or `(` — either by the bare "
               "`name` too —, or names it, by a `*` or `?` pattern too (`{inputs}/*` covers `d1/e.py`), where it ends in `.py`, "
               "`.sh`, `.bash`, `.c`, `.h` or `.sql`: give it a line that is not blank (an empty stdin is `< /dev/null`)")

#: A pinned file a probe runs, sources, compiles or feeds on stdin — empty, it runs nothing. An empty file passed as an
#: ARGUMENT is a case of its own (`tail -n 1 a e b`, a coreutils plan's probe) and stays admissible.
_RUN_AS_CODE = re.compile(r"\.(?:c|h|sh|bash|py|sql)$")


def empty_inputs(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: the names of its pinned input files that are empty and that its command runs, sources, compiles or
    feeds on stdin}. Measured on build 9155db9: the machine's repair parts pinned 0-byte `.sql`, `.c` and `.sh` inputs on
    their first ASSIGN — 40 in GB_sql_database_tncfrm404, 79 in GB_c_compiler_tne9g0864 — and an issuer then re-pinned
    the expectations to what the build printed over them."""
    def fed(n: str, cmd: str) -> bool:
        """Does `cmd` name file `n` — code by its name, or what it sources, runs or reads on stdin? A file the command
        never names stands in a directory it is given: a fixture, empty or not."""
        at =rf"(?:{re.escape(INPUTS_TOKEN)}/)?{re.escape(n)}(?![\w./-])"
        # …named by a pattern too: `cc {inputs}/*.c` names every .c file laid there, and `{inputs}/$f.c` any a loop fills
        words = (re.sub(r"\$\{?\w+\}?", "*", w) if _RUN_AS_CODE.search(w) else w
                 for w in re.findall(r"[^\s;&|()<>\"']+", cmd))
        globbed = any(fnmatch(n, w) or fnmatch(f"{INPUTS_TOKEN}/{n}", w) for w in words if "*" in w or "?" in w)
        return bool(_RUN_AS_CODE.search(n) and (globbed or re.search(at, cmd))
                    or re.search(rf"(?:<|(?:^|[;&|(]\s*)(?:\.|source|bash|sh|python3?))\s+{at}", cmd))
    out: dict = {}
    for c in criteria or ():
        for p in c.check or ():
            if names := [n for n, body in (p.inputs or ()) if not str(body).strip() and fed(n, p.command)]:
                out.setdefault(c.name, []).extend(names)
    return out


def hollow_procedures(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: its pinned commands} where EVERY one emits a constant — the procedure's fail-extension is empty.

    FORM, not FM-3: whether a probe that runs the work can SEE a divergence is sensitivity, which no structural check
    guards (§9.10), but a procedure that cannot come out false at all is a criterion forbidding nothing on the map —
    decidable for a literal constant emitter (§9.6; its guard is among §20.10's requirements), and lifted by the
    decomposer's own repair, so refusing it conforms (§12.16 (ii)). Named only, an AUTO root on `sql_database` pinned
    `echo 'Complex SELECT test'` on each of four criteria, passed, and read 0.09 held-out (GB_sql_database_tmu9cb784)."""
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        cmds = [p for p in (c.check or ()) if _norm(p.command)]
        # …a reader's check beside them can come out false: the criterion forbids something
        if cmds and all(map(cannot_fail, cmds)) and not any(p.in_words for p in c.check):
            out[c.name] = [p.command for p in cmds]
    return out


#: that rule as an author of a check and its refusal both say it — of `pipes_its_exit` as it runs, wider than its reason
PIPE_REFUSED = ("a pipe exits with its last stage, so an unescaped `|` written anywhere outside quotes, backticks and "
                "`$( … )` (in a subshell, a `<( … )` or a heredoc too, and in double quotes inside double quotes, as "
                "`\"$(… \"…|…\")\"`; `||` is none) is refused in such a check unless the command "
                "writes `set -o pipefail;`: feed a program by `< file`, write its output to a file, and end with the program that "
                "decides")


def piped_exits(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: its exit-decided commands whose exit is a pipe's last stage (`pipes_its_exit`)}."""
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        if bad := [p.command for p in (c.check or ()) if p.by_exit and pipes_its_exit(p.command)]:
            out[c.name] = bad
    return out


def cannot_fail(p: Probe) -> bool:
    """Can this command check come out false at all? Not where it emits a constant, nor — decided by its exit code
    (`Probe.by_exit`) — where its exit is one (`exits_0_always`)."""
    return emits_a_constant(p.command) or p.by_exit and exits_0_always(p.command)


def materialize_inputs(criteria: Iterable[Criteria], base: str | Path, files) -> dict[str, Path]:
    """Write every pinned probe's inputs under `base/<probe id>/`, from the contract, at validation time — where
    `files` (a `FilesPort`) writes, in one operation (`write_files`).

    {probe id: its directory}. Done by the SYSTEM so nothing the executor writes can stand in for
    the corpus the issuer pinned; unsafe paths were refused at admission and are skipped here."""
    # AND IT REFUSES RATHER THAN SKIPS. Skipping the unsafe entries laid down a STRICT SUBSET of
    # the pinned corpus and said nothing: the command then passed over fewer files than the contract
    # pins, while `pinned_probes_run` counted the probe as run and the digest counted every file —
    # the very shape this module exists against, recreated by its own repair. Admission refuses such
    # a path (`admission.refuse_a_contract_that_pins_nothing`), so reaching here means something got
    # past it, and a corpus that cannot be laid down as pinned decides nothing.
    if unsafe := unsafe_input_paths(criteria):
        raise ValueError(
            "these pinned inputs cannot be laid down inside their probe's own directory: "
            + "; ".join(f"{k}: {', '.join(v)}" for k, v in sorted(unsafe.items()))
            + " — a probe over a truncated corpus is not the procedure the contract pins")
    dirs: dict[str, Path] = {}
    laid: dict[str, bytes] = {}
    for c in criteria or ():
        for p in (c.check or ()):
            if not p.inputs:
                continue
            pid = probe_id(c.name, p)
            for path, body in p.inputs:
                # a path naming `{inputs}` is the same file: the token is the command's (an integration node's 41
                # pinned files were stored so, 2026-10-22) — laid down where the command reads it; byte for byte: a
                # text-mode write on Windows made every newline a CRLF, and a check's `diff` against its expected file
                # failed for every program inside a Linux execution (gb-sql-database-tngdkx244)
                laid[(PurePosixPath(inputs_dir_name(pid)) / input_name(path)).as_posix()] = body.encode("utf-8")
            dirs[pid] = Path(base) / inputs_dir_name(pid)
    if laid:
        # …as the system's (`seal_files`): laid as the agent's, the validated code run beside them rewrote an expected file
        # its own output was then compared with — inside the very command that compared them
        files.seal_files(str(base), laid)
    return dirs


#: A command reading a relative path or glob that is not the probe's own `{inputs}` — the shape of
#: the `c_compiler` probes that iterated over `torture_corpus/*.c`. Not every such command is a
#: defect (a probe must name the artefact under test: `./mycc t/hello.c`), which is why this is a
#: NOTE and not a refusal — but the one that moved under a closed node was of exactly this shape and
#: nothing said so.
#: A glob over a PATH — it must carry a separator or an extension. Matching any `*` flagged
#: `python -c "print(2*3)"`, and a note that fires on arithmetic teaches the reader to skip the note
#: that carries the real finding.
_READS_A_SET = re.compile(r"(?<![\w${])(?:\./)?[\w.-]*(?:/[\w.*-]*)*\*(?:\.[\w*]+|/[\w.*-]*)"
                          r"|(?<![\w${])(?:\./)?[\w.-]*/\*")


def reads_an_unpinned_set(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: [commands that iterate over a set of files the contract does not pin]}.

    A fixed command over a set the EXECUTOR owns is a procedure whose object can grow or shrink
    under it while its digest stays put — measured on `c_compiler`, where two central probes ran
    over corpora that went from 60 and 36 files to 79 while the node closed."""
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        bad = [p.command for p in (c.check or ())
               if not p.inputs and _READS_A_SET.search(_norm(p.command) or "")]
        if bad:
            out[c.name] = bad
    return out


def degenerate_procedures(criteria: Iterable[Criteria]) -> dict[str, list[str]]:
    """{criterion: [pinned commands that cannot observe the artefact at all]}.

    A command like `echo ok` satisfies "a criterion carries its check" and decides nothing: it
    cannot come out false, so the criterion it pins forbids nothing (§1.3 — a criterion without a
    non-empty fail-extension is not a criterion). This does NOT refuse: whether a probe is
    SENSITIVE to a real divergence is FM-3, and §9.10 is explicit that no structural check guards
    it — a regex that pretended to would be the false green one level up. What it does is make the
    obvious floor VISIBLE, so a hollow procedure is named on the node and in the closure instead of
    passing as coverage. The list is deliberately short and literal: constant emitters with no
    pipeline behind them.
    """
    out: dict[str, list[str]] = {}
    for c in criteria or ():
        bad = [p.command for p in (c.check or ()) if _norm(p.command) and cannot_fail(p)]
        if bad:
            out[c.name] = bad
    return out


def inputs_dir_name(pid: str) -> str:
    """The directory a pinned probe's inputs are laid down in — named after the probe, one spelling."""
    return re.sub(r"[^A-Za-z0-9_.-]", "_", pid)


def laid_down_dirs(criteria: Iterable[Criteria], base: str | Path | None) -> tuple[tuple[str, Path], ...]:
    """(probe id, directory) for every pinned probe's inputs laid down under `base` this round — in its `probe_inputs`,
    and in each batch's, a directory of its own (`materialize_inputs`): where the system lays them, read where the
    round stands (`files_at`), not wherever a run made a directory of that name."""
    if not base:
        return ()
    fs, names = files_at(base), {inputs_dir_name(probe_id(c.name, p)): probe_id(c.name, p)
                                 for c in criteria or () for p in (c.check or ()) if p.inputs}
    laid = [Path(base, d) for d in fs.subdirs(str(base), 3)              # one walk: [<batch>/]probe_inputs/<probe>
            if d.split("/")[-2:-1] == ["probe_inputs"]]
    return tuple((names[d.name], d) for d in sorted(laid) if d.name in names)


def inputs_token(pid: str) -> str:
    """The name a stored command gives the directory a pinned probe's inputs were laid down in, any round."""
    return "{inputs:" + pid + "}"


def tokenized(command: str, dirs: Iterable[tuple[str, object]] = ()) -> str:
    """`command` with each directory THIS round laid a pinned probe's inputs down in, literally as it was laid,
    named by that probe. The directory is fresh every round: a command stored with it named a path the next
    round does not have, and a span guessed back out of the text swallowed the words around it."""
    for pid, d in dirs or ():
        for form in sorted({str(d), Path(str(d)).as_posix(), str(Path(str(d)))}, key=len, reverse=True):
            command = command.replace(form, inputs_token(pid))
    return command


def laid(command: str, dirs: Mapping[str, object]) -> str:
    """A stored command over THIS round's directories — the inverse of `tokenized`."""
    for pid, d in (dirs or {}).items():
        command = command.replace(inputs_token(pid), Path(str(d)).as_posix())
    return command


def shows(printed: str, expect: str) -> bool:
    """Does `printed` show exactly what a check must, as a check reads a printed output: written `\\t`/`\\n` escapes as
    the characters, whitespace runs as one."""
    return as_read(printed) == as_read(expect)


def contains(printed: str, expect: str) -> bool:
    """Does `printed` show `expect` as a part of it, read as `shows` reads both — a pin that is not `exact`. Nothing
    expected shows nothing."""
    return bool(want := as_read(expect)) and want in as_read(printed)


def as_read(s: str) -> str:
    """A printed text as a check reads it: written `\\t`/`\\n` escapes as the characters, whitespace runs as one."""
    return " ".join(str(s or "").replace("\\t", "\t").replace("\\n", "\n").split())


#: How an exact check's output is compared with its `expect` (`as_read`) — said in these words to its author and to
#: its validator alike: told nothing of it, a validator read `a ok` against `a` and `ok` on two lines as no substring
#: and failed six rounds the system's own runs had matched (gf-cc root.preprocessor.pp-rest, 2026-11-06).
EXACT_READ = "whitespace runs count as one, `\\n` as a newline"

#: Which output of a run is compared (`observe.printed`), said in these words to a check's author and to the readers of its
#: plan: told «that, or that followed by its errors», a reader took a warning beside the right lines as more output, refused.
OUTPUT_READ = ("its standard output alone, and its standard output followed by its errors, are each compared, and the check "
               "holds when either matches: errors beside a standard output that matches do not fail it, and a match holds "
               "whatever the exit code")

#: What an author is told `exact` means — one text for every schema that pins a probe (`Probe.exact`).
EXACT_TEXT = ("true when `expect` is the COMPLETE output the command prints on correct work (" + EXACT_READ
              + "); " + OUTPUT_READ + "; where the two streams "
              "alternate, merge them in the command (`2>&1`). The system then runs the command itself, as written, on "
              "the delivered tree in a fresh copy, and a different output fails the criterion whatever the validator "
              "says. So an exact command builds what it runs (`make -s prog && ./prog …`), creates any state it reads "
              "(starts from a fresh temp file, not one an earlier run may have left), and prints the same every time it "
              "runs; a build that records its own directory (a CMake or autotools build tree) is built afresh in the "
              "command, not reused from the tree; a probe that cannot is left false. false: `expect` is a part of what a passing "
              "run prints, and the system decides it so — a run that prints no such part fails; what only words can "
              "describe goes in `procedure`, never in a command's `expect`")


#: What an author is told a check's `procedure` is — one text for every schema that pins a probe (`Probe.procedure`).
#: what an exit-decided pin is told, at every door that names it (the packet, the pin-inputs door)
EXIT_DECIDES = "must exit 0 (decided by the exit code of its last step alone, whatever it prints)"
EXPECT_TEXT = ("what the command's output must show; left empty (and not `exact`), the check is decided by the "
               "exit code of the command's LAST step alone — it holds exactly when the run exits 0, whatever it prints: make "
               "the program whose exit decides the last step (`O=$(mktemp -d); pytest -q > $O/log 2>&1; cat $O/log` is decided by `cat`); " + PIPE_REFUSED)

#: What a derivation's writer is told of its exit — one text for the refusal and for every author of one. A judge script's
#: refusal, the true proof that its pin is wrong, exits non-zero as a broken step does: `set -e` keeps the two apart.
DERIVED_EXITS_0 = ("a derivation's command itself exits 0, and one that broke is repaired, never masked; where a judge "
                   "script refuses by its exit code, hand it what correct work prints: `set -e; … > out; <judge> || true`, "
                   "or, for a pin its exit code decides, `set -e; … > out; <judge> >/dev/null && echo 0 || echo $?` "
                   "(steps joined by `;`, never `&&`: `set -e` stops at a broken one, and the tail covers the judge alone)")

#: What an author is told of a check's `command` — one text for every schema that pins a probe (`Probe.command`).
COMMAND_TEXT = ("how to observe the behaviour; one that runs only its issuer's own script, using the standard library "
                "alone, starts it `python3 -I -S {inputs}/judge.py` and names its other programs by the system's paths "
                "(`/usr/bin/diff`), since the check runs over what the delivery's build left, and a Python that reads installed "
                "packages runs the hooks left among them")
PROCEDURE_TEXT = ("a procedure in words for the checker to perform — never run by the system; use it where no command "
                  "decides the behaviour, and leave `command`, `expect`, `inputs`, `exact` and `bound_s` empty")
MUTATION_TEXT = ("for a check that already holds before any work (a suite that must stay green, a file that already "
                 "exists): bash that breaks the base so this check FAILS — e.g. `echo 'raise SystemExit(1)' > pkg/core.py`. "
                 "At the go the system runs it in a copy of the base, then the check, and must see the check fail; a "
                 "check that holds over the base with none that does refuses the go: it forbids nothing of the work")


#: a scratch directory and the round under it, anywhere in a path
_SCRATCH_ROUND = re.compile(r"[\\/](\.gfso-scratch-[^\\/]+)[\\/]+([^\\/]+)")


def round_of(path) -> Optional[tuple[str, str]]:
    """(the round's own path, its name in the record — `.gfso-scratch-<place>/<round>`, one spelling whatever separators
    the path came in) of the validation or contact round `path` lies in; None for no round's. The outermost that does not
    hold this installation's own data directory: a delivery that itself runs gfso — this repository, validated — lays its
    tests' installations, their rounds and their temp below the validator's round, which is none of theirs; and to the validator,
    a round its delivery's run left inside its own copy is content of that copy, never a round of its own."""
    s, home = str(path), _home()
    for m in _SCRATCH_ROUND.finditer(s):
        rnd = _spelled(s[:m.end()])
        if not any(h == rnd or h.startswith(rnd + "/") for h in home):
            return s[:m.end()], f"{m.group(1)}/{m.group(2)}"
    return None


def _spelled(p: str) -> str:
    return os.path.normcase(p).replace("\\", "/").rstrip("/")


def _home() -> tuple[str, ...]:
    return _spellings(str(_config.data_dir()))


@functools.lru_cache(maxsize=8)
def _spellings(data: str) -> tuple[str, ...]:
    return tuple({_spelled(os.path.abspath(data)), _spelled(os.path.realpath(data))})


def part_criteria(part_id, criteria: Iterable[Criteria]) -> tuple[Criteria, ...]:
    """A part's criteria as its whole's validation demands them, each named `<part>/<criterion>` — so every
    probe id, inputs directory and `{inputs:<id>}` token is the part's own and never the whole's, whose
    probe may pin the same command under a criterion of the same name."""
    return tuple(replace(_carried_by(part_id, c), name=f"{part_id}/{c.name}") for c in criteria or ()
                 if any(p.pins for p in (c.check or ())))


@dataclass(frozen=True)
class Carried(Criteria):
    """A criterion of another node as a validation holds it: `node`, whose version carries it — a field, for its name is free
    text, and one named `<another part>/…` made that part its carrier —, and `here`, whether that node's work was this
    host's as the validation read it (`claims.begin_validation`)."""
    node: str = ""
    here: bool = False


def _carried_by(node, c: Criteria) -> Carried:
    """`c` with the node that carries it — the deepest: a part's own part's stays that part's."""
    return c if isinstance(c, Carried) else Carried(**{f.name: getattr(c, f.name) for f in fields(Criteria)}, node=str(node))


#: the seconds one pinned check the system runs may take, its build included, where its issuer stated none
#: (`Probe.bound_s`) — the default every reader names, logged as supplied where it is the one a run took
PROBE_S = 60

#: What an author is told a check's `bound_s` is — one text for every schema that pins a probe, the default from its owner.
BOUND_TEXT = (f"the seconds the system's own run of this command may take, its build included; left out, {PROBE_S}. A "
              "command still running then decides nothing and leaves its criterion undecided, so state the bound a slow "
              "check needs (the whole's test suite on the node where pieces come together, a large corpus), at most the validation's own bound")
#: …and what a refusal of one says it must be
UNBOUNDED_CHECK = ("a check's `bound_s` is seconds above 0 and at most the validation's own bound, T_validate (§12.2): "
                   "past it the validation cuts the run every time and it decides nothing, unbounded it is no finite "
                   "procedure (§12.15); state seconds inside it, or leave it out for the default")


#: what its issuer's record says a landing's validation runs besides its own procedure (`Engine.set_runs`), and what any
#: other node's does
EVERY_SETTLED, ITS_OWN = "every settled check", "its own"


@dataclass(frozen=True)
class Settled(Carried):
    """A settled node's criterion as a landing's validation holds it (`validation.landing_procedure`): the commands it
    runs again, or, pinning nothing, what is said of one left out."""


def lands(c: Criteria) -> bool:
    """Is this criterion a settled neighbour's a landing runs again — none of the landing's own nor of its parts'?"""
    return isinstance(c, Settled)


#: how a node settled before its work was in the plan recorded, in a command's place, what had been measured — that one
#: form: every other row with a command is a command, and a check in words is its `procedure`
PAST_MEASUREMENT = "read the evidence: "


def left_out(node: str, name: str, p: Probe, why: str) -> Criteria:
    """The settled check `p` of `node`, its criterion named `name`, as words that pin nothing: which it is and `why` no
    landing runs it, said in the landing's record (`accounting.said_left_out`)."""
    return Settled(name, check=(Probe(f"the settled check {probe_id(name, p)} of {node} {why}: «{p.command.strip()}»"),))


def run_key(p: Probe) -> str:
    """What one run of a check is of (`same_probe`), as a record keeps it."""
    return hashlib.sha256(repr(same_probe(p)).encode("utf-8")).hexdigest()[:16]


def same_probe(p: Probe) -> tuple:
    """What makes two pinned probes ONE observation over a delivery — the same command, expectation and inputs, as
    `integrate` copying `scaffold`'s check or the root's: whatever ids they are pinned under, running one is running
    each. THE one identity: the packet owes such a probe once (`packets.owed_probes`) and a citation of any of its ids
    credits all of them (`part_credit`)."""
    # …NOT `exact`: it says who can decide the output, not what running the command observes — told apart by it, one
    # run of a command pinned twice would be owed twice and credit only the copy it was cited by
    # …a check in words by its behaviour AND its words: one procedure reading under two behaviours is two checks, and
    # merged, a report citing one passed the other (outside critic over a71c876d)
    if p.in_words:
        return p.procedure.strip(), _norm(p.behaviour).lower(), tuple(p.inputs or ())
    # …but BY ITS EXIT, which says what the run is decided by: an exact empty `expect` and none at all over one command
    # decide one run oppositely (`grep TODO *.c`: exit 1, nothing printed), and merged, a sound delivery failed both
    return p.command.strip(), (p.expect or "").strip(), tuple(p.inputs or ()), p.by_exit


