"""Whether one stated result passes each of some checks: the reading that ends a finding where what it was held on is no
longer demanded (a goal's criterion cut to the person's words). Not the witness (`runner._witness`): its «cannot tell» names no
failing check, which here would read as «passes». Here every check is answered for itself, and only «passes» is one."""
from __future__ import annotations

from gfso.core.graph.projection import input_files, pinned_lines

PASSES, FAILS, CANNOT_TELL = "passes", "fails", "cannot tell"
#: readings of one question before it is left unanswered (`issuer.NO_VERDICT_RUNS`' number)
READINGS = 3
PROMPT = ("You are given one result, described in words, and numbered checks. For EACH check run the result, in your reading, "
          "through the check exactly as it is written, and answer: `passes`, `fails`, or `cannot tell`. Take the result as right "
          "in everything its description does not speak of. Where the description names several faults, a check passes only where "
          "every one of them would pass it. Where what the check runs does not settle it, answer `cannot tell`.")
SCHEMA = {"type": "object", "required": ["checks"], "properties": {"checks": {"type": "array", "items": {
    "type": "object", "required": ["n", "answer"], "properties": {
        "n": {"type": "string", "description": "the check's number"}, "answer": {"enum": [PASSES, FAILS, CANNOT_TELL]},
        "why": {"type": "string", "description": "the part of the check that decides it"}}}}}}


def passes_each(llm, result: str, criteria: list) -> dict[int, str]:
    """{place in `criteria`: PASSES, FAILS or CANNOT_TELL} of `result` for each criterion, every check of it shown: it passes only
    where each does, and one with no check decides nothing. A check answered in two ways cannot be told; a criterion with one
    still unanswered after READINGS, none failing, is absent."""
    checks = [(i, p) for i, c in enumerate(criteria) for p in c.check]
    by = _each(llm, result, [p for _, p in checks], input_files(criteria))
    out: dict[int, str] = {}
    for i in range(len(criteria)):
        answers = [by.get(n) for n, (at, _) in enumerate(checks) if at == i] or [CANNOT_TELL]
        if said := next((a for a in (FAILS, CANNOT_TELL, None, PASSES) if a in answers), None):
            out[i] = said
    return out


def _each(llm, result: str, checks: list, files: str) -> dict[int, str]:
    """`passes_each` by check."""
    said: dict[int, str] = {}
    for _ in range(READINGS):
        left = [i for i in range(len(checks)) if i not in said]
        if not left or set(said.values()) - {PASSES}:       # …one check not passed settles it
            break
        listed = "\n".join(f"{n}. {pinned_lines([checks[i]], '')[0].removeprefix('- ')}" for n, i in enumerate(left, 1))
        out = llm.complete_structured(PROMPT, f"# THE RESULT\n{result}\n\n# THE CHECKS\n{listed}" + (
            f"\n\n# THE FILES THEY READ\n{files}" if files else ""), SCHEMA)
        got: dict[int, set] = {}
        for x in (out.get("checks") or () if isinstance(out, dict) else ()):
            n = str(x.get("n", "")).strip() if isinstance(x, dict) else ""
            if n.isdigit() and 0 < int(n) <= len(left) and x.get("answer") in (PASSES, FAILS, CANNOT_TELL):
                got.setdefault(left[int(n) - 1], set()).add(x["answer"])
        said |= {i: next(iter(a)) if len(a) == 1 else CANNOT_TELL for i, a in got.items()}
    return said
