"""Every answer an agent reads, as text: what its move reads, each field named once, nothing that carries no content.

The agent's door is the one place this applies (`server._Door.call_tool`); the page and every program read the JSON of
the HTTP door, untouched. Two rules, one per question the answer puts to each of its parts.

WHAT IS SAID. An answer carries what its caller's move reads: a party's moves come from
the states it owns (§12.13), each fed by its packet, the result as delivered and its check's record (§10.1-10.4). A part
no move reads — the record a check keeps of what it read, its staleness stamps — is ℐ, the log's to read on request
(§16.1), not the move's input: past the bound a bounded reader processes (§17.1) it costs every later request its
reading. Such a part (`ASKED`) is named by its size and the call that answers it whole (`whole=true`).

HOW IT IS SAID. No structure punctuation: no braces, brackets or quotes; a field's name once per answer — a record list
is a table whose header names its fields, each record a row of values; ids and values as they are; a field with no
value (null, empty, an empty list or record) is not sent. A nested record is a section under its key's heading."""
from __future__ import annotations

import json

#: per verb, the parts (by key, at any depth) no move of the caller's reads — ℐ on request (§16.1)
ASKED = {
    # …the split as its reviewer read it and the stamps that decide whether the review is current: the system's
    # record of the check's input (§9.1), read by the system; the decomposer's move reads the findings and the verdicts
    "get_review": {"read": "the split as the review read it", "criteria_stamps": "what each criterion's verdict was "
                   "read over, the system's test of currency", "plan_generation": "the plan's authorship rounds",
                   "about": "the digests of the texts each answer was read over, the system's test that it stands"},
    # …said at the session's opening read, what a fresh agent works from (E4); a later read counts them (`digest`)
    "next_steps": {"taken": "the statements of the nodes you hold taken"},
    # …the commits made while a node of the project stood taken: its holder's work, delivered by its holder's move; the
    # count of those made past the system is what the metric reads (§15.4)
    "metrics": {"in_work": "the commits made while a node stood taken, its holder's work"},
}
#: a part ASKED only where the record holding it says so — the rest of the time a move reads it: a review the split has
#: outgrown answers no dispute (`dispute_finding` takes a current review's keys) and no move reads its findings;
#: `review_decomposition` re-runs it
WHERE = {("get_review", "review"): lambda rec: (rec.get("verified") is False or rec.get("current") is False)
                                             and (rec.get("review") or {}).get("gate_passed") is not False}
ASKED["get_review"]["review"] = "a review the split has outgrown: no finding of it can be disputed"
#: a row's separator between its fields, and a list's between its values
COL, ITEM = "|", ", "
#: between the records of a list said inside one field; a record with no value of its own above its sub-rows
RECORD, EMPTY = "; ", "·"
#: the first column of a record of records made a table: the key each record stood under
KEY = "<key>"


def empty(v) -> bool:
    """A value that carries nothing: null, an empty text, list or record — or a record or list of nothing but those."""
    if v is None or v == "" or v == [] or v == {} or v == ():
        return True
    if isinstance(v, dict):
        return all(empty(x) for x in v.values())
    if isinstance(v, (list, tuple)):
        return all(empty(x) for x in v)
    return False


def scalar(v) -> bool:
    """Is `v` said as it is — no dict, list or tuple to lay out?"""
    return not isinstance(v, (dict, list, tuple))


def word(v) -> str:
    """A scalar as it is: a text unquoted, its lines kept apart by ⏎ where it stands in a row; a truth as true/false."""
    if isinstance(v, bool):
        return "true" if v else "false"
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str) if not scalar(v) else str(v)


def lines_of(text: str) -> str:
    """A text of several lines said under its heading: a line of its own that begins with `#` or `\\` begins with one
    `\\` more, so none of its lines reads as a heading of the answer."""
    return "\n".join("\\" + ln if ln[:1] in ("#", "\\") else ln for ln in text.split("\n"))


def _flat(v) -> bool:
    """A list said on one line: its values scalars of one line each."""
    return all(scalar(x) and "\n" not in word(x) and ITEM not in word(x) for x in v)


def _columns(rows: list) -> list:
    """The fields of a record list, in the order first met, each kept where some record has a value for it."""
    cols: dict = {}
    for r in rows:
        for k, x in r.items():
            if not empty(x):
                cols.setdefault(k, None)
    return list(cols)


def _cell(v) -> str:
    """A field's value inside a row: a scalar as it is, its lines joined by ⏎, a `\\` and a `|` of its own written `\\\\`
    and `\\|`, so a column ends only where a field does; a list of scalars by commas; a record as `key value` pairs."""
    if scalar(v):
        return word(v).replace("\\", "\\\\").replace("\n", " ⏎ ").replace(COL, "\\" + COL)
    if isinstance(v, dict):
        return ITEM.join(f"{k} {_cell(x)}" for k, x in v.items() if not empty(x))
    return (RECORD if _records(v) else ITEM).join(_cell(x) for x in v if not empty(x))


def inline(v) -> str:
    """A value on one line of prose: a scalar as it is, a record as `key value` pairs, a list by commas — no quotes,
    braces or brackets."""
    if scalar(v):
        return word(v)
    if isinstance(v, dict):
        return ITEM.join(f"{k} {inline(x)}" for k, x in v.items() if not empty(x))
    return ITEM.join(inline(x) for x in v if not empty(x))


def _records(v) -> bool:
    return isinstance(v, (list, tuple)) and bool(v) and all(isinstance(x, dict) for x in v)


def _row(r: dict, cols: list) -> str:
    """A record's values in the order of `cols`, a field it has no value for an empty cell, the trailing ones dropped."""
    cells = [_cell(r.get(c)) if not empty(r.get(c)) else "" for c in cols]
    while cells and not cells[-1]:
        cells.pop()
    return COL.join(cells)


def _table(name: str, rows: list, depth: int) -> list[str]:
    """A record list: a heading naming its fields once, a row of values per record. A field whose values are records
    in turn is a sub-table: its fields named once in the heading after `↳`, each of a row's records on a line of its
    own under the row, `↳` and its values laid out against those fields."""
    cols = _columns(rows)
    subs = {c: _columns([x for r in rows if _records(r.get(c)) for x in r[c]]) for c in cols
            if all(_records(r.get(c)) or empty(r.get(c)) for r in rows)
            and any(_records(r.get(c)) for r in rows)}
    flat = [c for c in cols if c not in subs]
    tag = (lambda c: f"↳{c} ") if len(subs) > 1 else (lambda c: "↳")
    out = [f"{'#' * depth} {name} ({len(rows)}): {COL.join(map(str, flat))}".replace("#  ", "# ")
           + "".join(f" {tag(c)}{COL.join(map(str, sc))}" for c, sc in subs.items())]
    for r in rows:
        under = [tag(c) + said for c, sc in subs.items() for x in (r.get(c) if _records(r.get(c)) else ())
                 if (said := _row(x, sc))]
        out += [_row(r, flat) or (EMPTY if under else ""), *under]
    return out


def _named(path: str, v, call: str) -> str:
    n = f"{len(v)} entries, " if isinstance(v, (dict, list, tuple)) else ""
    return f"{path}: <{n}{len(json.dumps(v, ensure_ascii=False, default=str))} chars> — {call}"


class _Said:
    def __init__(self, verb: str, args: dict, whole: bool):
        self.verb, self.asked = verb, {} if whole else ASKED.get(verb, {})
        self.call = f"{verb}({', '.join(f'{k}={word(v)}' for k, v in args.items() if scalar(v))}, whole=true)"
        self.named: list[str] = []

    def away(self, k, rec: dict) -> bool:
        """Is `k` of the record `rec` named rather than said (`ASKED`, `WHERE`)?"""
        return k in self.asked and WHERE.get((self.verb, k), lambda _: True)(rec)

    def record(self, v: dict, depth: int, path: str = "") -> list[str]:
        """A record: its scalar fields `key: value`, then each nested one under its heading."""
        lines, nested = [], []
        for k, x in v.items():
            if empty(x):
                continue
            at = f"{path}.{k}" if path else str(k)
            if not scalar(x) and (same := next((j for j, y in v.items() if j == k or y == x), k)) != k:
                lines.append(f"{k}: = {same}")       # …a value said already in this record is named, not said again
            elif self.away(k, v):
                self.named.append(_named(at, x, self.call))
            elif scalar(x) and "\n" not in word(x):
                lines.append(f"{k}: {word(x)}")
            elif scalar(x):
                nested += [f"{'#' * depth} {k}", lines_of(word(x))]
            elif isinstance(x, (list, tuple)) and _flat(x):
                lines.append(f"{k}: {ITEM.join(word(y) for y in x if not empty(y))}")
            else:
                nested += self.block(str(k), x, depth, at)
        return lines + nested

    def block(self, name: str, v, depth: int, path: str) -> list[str]:
        """A nested part under its heading: a record of records — keyed alike — and a list of records as a table, its
        key the first column; any other record as fields; any other list a value per line."""
        if isinstance(v, dict) and len(rows := {k: x for k, x in v.items() if not empty(x)}) > 1 \
                and all(isinstance(x, dict) for x in rows.values()):
            return self.block(name, [{KEY: k, **x} for k, x in rows.items()], depth, path)
        if isinstance(v, dict):
            return [f"{'#' * depth} {name}"] + self.record(v, depth + 1, path)
        rows = [x for x in v if not empty(x)]
        if all(isinstance(x, dict) for x in rows):
            gone = {k: [r[k] for r in rows if not empty(r.get(k)) and self.away(k, r)] for k in self.asked}
            self.named += [_named(f"{path}.{k} of each row", xs, self.call) for k, xs in gone.items() if xs]
            return _table(name, [{k: y for k, y in r.items() if not self.away(k, r)} for r in rows], depth)
        return [f"{'#' * depth} {name} ({len(rows)})"] + [
            line for x in rows for line in (self.block(name, x, depth + 1, path) if not scalar(x) else [word(x)])]


def unsaid(verb: str, v):
    """`v` without the parts the door names rather than says — what the answer's text carries the content of."""
    s = _Said(verb, {}, False)
    def strip(x):
        """`x` with the parts no move reads left out, at every depth."""
        if isinstance(x, dict):
            return {k: strip(y) for k, y in x.items() if not s.away(k, x)}
        return [strip(y) for y in x] if isinstance(x, (list, tuple)) else x
    return strip(v)


def answer_text(verb: str, out, args: dict | None = None, whole: bool = False) -> str:
    """`out`, a verb's answer, as the agent reads it: a text as it is; anything else under the two rules above."""
    if isinstance(out, str):
        return out
    s = _Said(verb, args or {}, whole)
    if isinstance(out, dict):
        lines = s.record(out, 1)
    elif isinstance(out, (list, tuple)):
        lines = s.block(verb, list(out), 1, "")
    else:
        lines = [word(out)]
    if s.named:
        lines += ["# on request — parts no move of yours reads, each by its size and the call that answers it whole"
                  ] + s.named
    return "\n".join(lines)
