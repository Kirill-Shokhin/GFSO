"""A check re-pinned once the work it validates stands is written blind to that work.

Pre-registration is carried by Inv-1 (§12.14): criteria are fixed before the work and change only by a logged, re-consented
version — "before settlement with the delivery in hand", which leaves who writes the new expectation free to read it off
the delivery: the work under test answering its own check, verifier = executor in substance (§10.3), the
criteria-lowering before settlement the canon names a residue (§16.15). So a pin owes a derivation exactly for the
delivered work its criterion validates (`validated`): its node's own and below it, each ancestor's own delivery, a sibling's on
a parent criterion it covers, what it or an ancestor carries on. An expectation a new version pins on a node whose
validated work was delivered — a re-pinned probe, a probe the version adds, the probe it replaces, every probe of a child
created to validate that work (a new child validating none owes nothing: its criteria validate its own result, written before its
work), every standing probe of a node an act newly makes validate it and of the parts below that node, a probe its exit code
decides as any other (its command states what holds) — is shown by its writer's derivation, a command run where only
the probe's pinned inputs stand. Not the test runner over named test files, its exit deciding (`runs_tests`): a
derivation of «they pass» could only print the constant `0`, which computes nothing and shows nothing. One
rule, read where every act that installs a packet passes (`Engine._refuse_before_the_queue`, §12.16: what is required of
a packet is required of `new_spec`) and where a split is written (`Engine._split_unblind`), for every node, mode and
writer but the person, whose goal and issues are his own word (§2.2); every door that carries a writer's act carries his
`derivations` (`gfso.derivations`), and lifting a refusal is his own move: a derivation, or the pin kept (§12.16 (ii)).

What it does NOT gate: a criterion dropped whole. Descoping drops a check that may be right, and no derivation shows a
right check wrong, so a refusal would be liftable by no truthful move (§12.16 (ii)); dropping stays the issuer's
revision, re-consented and on the log, where the residue the canon names (§16.15) stands.

Nor does it close: a value written down instead of computed (`echo …`) passes — it puts a second, independent
statement on the log, catching the one who computes a value wrongly believed, not one who asserts it; and a re-pin that
changes only a pinned input file (an expected `.out` behind `diff`) changes no (command, expect) pair and is not seen."""
from __future__ import annotations

import re
from contextvars import ContextVar
from typing import Callable, Optional

from gfso.core.protocol.procedure import DERIVED_EXITS_0, shows
from gfso.core.types import PlaceUnavailable, Signal

#: How this act's writer shows an expectation without the work: (criterion, probe) → (what it printed, "") or (None, why
#: not). Set by the door that carries his `derivations` (`derivations.deriving`); unset, the act carries none.
DERIVE: ContextVar[Optional[Callable]] = ContextVar("derive", default=None)

#: Is a spec being landed here (`build_graph_live`)? Its writer is not on the act — a planner's or anyone's —, so it is no
#: one's own word and is held to the rule whatever the roles of the node it lands on.
LANDING_A_SPEC: ContextVar[bool] = ContextVar("landing_a_spec", default=False)

#: What lifts a re-pin whose derivation could not run, the place the project's work runs in down: a door that answers the
#: writer says it beside the project's stop, while a writer inside (a planner's landing, the issuer's answer) meets the
#: outage itself and answers nothing otherwise for it.
PLACE_DOWN_LIFTS = ("a new pin is shown by a derivation run where the project's work runs, and that place is down: keep "
                    "the pin — send the act again without the new pin — now, or the same act once the place is back, "
                    "which is the person's to bring back")

#: What the refusal of a pin no derivation shows (`unshown`) says of a replaced probe its own derivation shows right.
WAS_RIGHT = "the probe it replaces was right"

#: Where a writer at a door with no `derivations` re-pins instead.
_NO_DOOR = ("this act carries no `derivations`: send it again with them, or keep the pin")


def validated(tasks, node_id, carries: Callable = lambda n: (), beside: Callable = lambda n: (), parent=None) -> set:
    """The nodes whose own delivery this node's criteria validate, by id — a pin owes a derivation for exactly that work:
    - it and every node ever below it (a dropped one included: a part's delivery dropped from the split stays in the
      work its parent validates);
    - each node above it, its own delivery only: the chain's criteria map down to it, its siblings' parts never do;
    - the siblings covering a parent criterion it covers (`beside`), with every node below them — per criterion, never
      followed on to the criteria those siblings cover besides;
    - what it or a node above it carries on (`carries`, read off the log and followed to the end of the chain: a copy,
      or a node that took over a dropped one's coverage, carries its work), with every node below.
    `parent`: the parent of a node not yet created, whose id the graph does not hold."""
    by_id = {str(t.id): t for t in tasks}
    kids: dict = {}
    for t in tasks:
        kids.setdefault(str(t.parent_id), []).append(str(t.id))
    me = str(node_id)
    up, at = [], str(parent) if parent is not None else str(by_id[me].parent_id or "") if me in by_id else ""
    while at in by_id:
        up.append(at)
        at = str(by_id[at].parent_id or "")

    def _below(start, follow) -> set:
        seen, todo = set(), [str(n) for n in start]
        while todo:
            if (n := todo.pop()) not in seen:
                seen.add(n)
                todo += kids.get(n, []) + [str(r) for r in follow(n)]
        return seen
    return (_below([me, *(r for a in (me, *up) for r in carries(a))], carries) | _below(beside(me), lambda n: ())
            | set(up))


def delivered(tasks, audit, nodes, upto: Optional[int] = None) -> bool:
    """Did one of `nodes` deliver — before the log's place `upto`, where one is named?"""
    by_id = {str(t.id): t for t in tasks}
    return any(0 <= (i := audit.first_at(by_id[n].id, signal=Signal.DELIVER)) and (upto is None or i < upto)
               for n in map(str, nodes) if n in by_id)


#: What an exit-decided probe expects (`Probe.by_exit`): its command carries the claim, and its run holds on exit 0.
EXITS_0 = "0"
#: A last step echoing the exit status before it, `…; echo "pytest exit=$?"`: what it prints, `$?` read as 0.
_ECHOED_EXIT = re.compile(r"(?:;|\n)\s*echo\s+(\"?)([^\"$`;&|\n]*)\$\?([^\"$`;&|\n]*)\1\s*;?\s*$")
#: A test file or node id of the repository's own, and the runner's options that select or say nothing (`-k`, `--deselect`
#: or a suite's own `--rows=3` can carry a value)…
_TEST_FILE = r"[\"']?[\w./-]*test[\w./-]*\.py(?:::[\w\[\].-]+)?[\"']?"
_QUIET = r"-[qxsv]+|-r[a-zA-Z]+|-p[ \t]+no:cacheprovider|--tb=\w+"
#: …the test runner over them alone, on one line: no pipe, list, substitution, redirection or `{inputs}`
_RUNNER = re.compile(rf"[ \t]*(?:python3?[ \t]+-m[ \t]+)?pytest(?:[ \t]+(?:{_QUIET}|{_TEST_FILE}))*[ \t]*")
_NAMES_A_TEST = re.compile(rf"[ \t]{_TEST_FILE}(?=[ \t]|$)")


def _pair(p) -> tuple:
    """What a pinned probe states: its command, its expectation, and what decides it — its exit, or its output, which
    the system matches whole (`exact`) or as a part of what a passing run prints (an exact pin turned loose is a
    re-pin: the whole output it held to becomes any output carrying the expectation)."""
    return p.command, p.expect, p.by_exit, p.exact


def _expects(p) -> str:
    """What a derivation of `p` prints where `p` holds: its `expect`, or for one its exit decides, its exit status 0."""
    return EXITS_0 if p.by_exit else p.expect


def _pinned(probes) -> list:
    """The probes that pin an expectation — every command check, one its exit code decides included (its command states
    what holds: `test "$(expr 2 \\* 3)" = 6`); not a check in words, which pins no command."""
    return [p for p in probes or () if not p.in_words]


def runs_tests(p) -> bool:
    """Is `p` the test runner over named test files, with no option but a quiet one and no pinned input, decided by its
    exit status — `Probe.by_exit`, or that status echoed by its last step and its loose `expect` the echo of 0? A
    derivation of «these tests pass» can only print a constant; a value written into the command (`test "$(prog)" = 7`,
    `| grep -qx rows=3`, `--rows=3`) or a pinned file it reads, one still computes."""
    if p.inputs:
        return False
    if p.by_exit:
        run = p.command
    elif not p.exact and (m := _ECHOED_EXIT.search(p.command)) and (
            " ".join(p.expect.split()) == " ".join(f"{m[2]}0{m[3]}".split())):
        run = p.command[:m.start()]
    else:
        return False
    return bool(_RUNNER.fullmatch(run) and _NAMES_A_TEST.search(run))


def repins(old: tuple, new_spec) -> bool:
    """Does `new_spec` pin, over the criteria `old`, an expectation they do not — or replace one they do?"""
    was = {c.name: {_pair(p) for p in c.check or ()} for c in old}
    now = {c.name: {_pair(p) for p in c.check or ()} for c in new_spec.criteria}
    return any(_pair(p) not in was.get(c.name, ()) for c in new_spec.criteria for p in _pinned(c.check)) or any(
        _pair(q) not in now[c.name] for c in old if c.name in now for q in _pinned(c.check))


def unshown(old: tuple, new_spec, derive: Optional[Callable] = None) -> Optional[str]:
    """Why `new_spec` pins over the criteria `old` an expectation its writer's derivation does not show — or None. A
    pinned probe new to its criterion must print its `expect`; one it replaces must not print its old one (a new command
    can be honestly derived and still check a narrower thing: `WHERE salary > 55000.0` after a raise, the Alice row out). A
    probe its exit decides pins its command, its derivation printing the exit status it truly has: `0` where it holds —
    or it is restated as command + expect, or kept; the test runner over named test files (`runs_tests`) owes none, new
    or replaced. A check in words pins no command (`Probe.in_words`)."""
    had, wrong = {c.name: c for c in old}, []
    owing = lambda ps: [p for p in _pinned(ps) if not runs_tests(p)]

    def derived(c, p, owed: str) -> Optional[str]:
        """What the probe's derivation printed, or None with why said into `wrong`."""
        try:
            out, why = derive(c, p) if derive is not None else (None, _NO_DOOR)
        except PlaceUnavailable as down:   # …an outage, no verdict on the act: raised on, its writer's lifts carried
            down.lifts = PLACE_DOWN_LIFTS
            raise
        if out is None:
            wrong.append(f"«{c.name}» `{p.command[:120]}`: {why} — {owed}")
        return out

    for c in new_spec.criteria:
        now, before = {_pair(p) for p in c.check or ()}, had.get(c.name)
        was = (before.check if before else None) or ()
        for p in (p for p in owing(c.check) if _pair(p) not in {_pair(q) for q in was}):
            if (out := derived(c, p, "the expectation it pins")) is not None and not shows(out, _expects(p)):
                wrong.append(f"«{c.name}» `{p.command[:80]}`: its derivation prints {out.strip()[:200]!r}, not the "
                             f"expectation {_expects(p)[:200]!r}")
        for q in (q for q in owing(was) if _pair(q) not in now):
            # …under the criterion that pinned it, whose inputs are the ones it runs over (the new one may lay none)
            if (out := derived(before, q, "the probe it replaces must be shown wrong")) is not None and shows(out, _expects(q)):
                wrong.append(f"«{c.name}» `{q.command[:80]}`: {WAS_RIGHT} — its derivation "
                             f"prints its expectation {_expects(q)[:200]!r}")
    return ("an expectation pinned once the work it validates stands, or on the user's goal under AUTO, is written blind to "
            "that work: shown by a derivation that does not run it (`derivations`: the criterion, the probe's command, "
            "and `derived_by` — e.g. python3 with its standard library, sqlite3 included; " + DERIVED_EXITS_0 + "); the "
            "system runs it with only the pinned inputs and finds: " + "; ".join(wrong)) if wrong else None
