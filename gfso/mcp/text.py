"""Every answer an agent reads, as text: what its move reads, each field named once, nothing that carries no content.

The agent's door is the one place this applies (`server._Door.call_tool`); the page and every program read the JSON of
the HTTP door, untouched. Two rules, one per question the answer puts to each of its parts.

WHAT IS SAID. An answer carries what its caller's move reads: a party's moves come from
the states it owns (§12.13), each fed by its packet, the result as delivered and its check's record (§10.1-10.4). A part
no move reads — the record a check keeps of what it read, its staleness stamps — is ℐ, the log's to read on request
(§16.1), not the move's input: past the bound a bounded reader processes (§17.1) it costs every later request its
reading. Such a part (`ASKED`) is named by its size and the call that answers it whole (`whole=true`); a move's part
about more than its outcome and what it changed, by the read that answers it (`READ`). What is hidden is identified,
never cut by size: a verb whose answer was measured past what a reader reads (`BOUND`) is read by its own digest
(`DIGESTS`); `get_review` read `whole=true` lists its record's sections, `section=<path>` answers one, paged past the
bound (`<path>:<from>`).

HOW IT IS SAID. No structure punctuation: no braces, brackets or quotes; a field's name once per answer — a record list
is a table whose header names its fields, each record a row of values; ids and values as they are; a field with no
value (null, empty, an empty list or record) is not sent. A nested record is a section under its key's heading."""
from __future__ import annotations

import json
from collections import Counter

from gfso.core.graph.review import finding_texts
from gfso.engine import frontier as F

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
#: a row's separator between its fields, and a list's between its values
COL, ITEM = "|", ", "
#: a move's answer carries its outcome and what it changed (the author, 12-05: «только о том, о чем спросили»); a part
#: about more — the whole draft an act was made over, a review's open list, another party's move — is named by its size
#: and the READ that answers it, never the move made again (`whole=true` would make it twice); a part another field of
#: the answer says already, by nothing (None). (part, the record it is named in, the read): measured 2026-12-07, a held
#: `decompose` said its composed split three times (76 KB), each `dispute_finding` every finding still open, an ACCEPT
#: the frontier's paragraph on another node's held review
_HELD = lambda rec: rec.get("held") is True and "draft" in rec          # …an act held for its review, any verb's
_DISPUTED = lambda rec: "disputed" in rec or "claimed" in rec
READ = [("composed", _HELD, "get_review(task_id={node}, section=draft_review/composed)"),
        ("open_findings", _HELD, "get_review(task_id={node})"),
        ("lifts", _HELD, None),                         # …its refusal's line says the lift (`Engine.lift_of`)
        ("open_findings", lambda rec: _DISPUTED(rec) and "draft" in rec,
         "get_review(task_id={task_id}, section=draft_review/open_findings)"),
        ("open_findings", _DISPUTED, "get_review(task_id={task_id}, section=open_findings)"),
        ("next", lambda rec: rec.get("next_is_mine") is False, "next_steps()")]
#: what an answer at this door is read within: a verb that outgrows it gets its own digest, checked over every verb
#: (`tests/test_a_moves_answer_says_its_outcome_and_names_the_rest.py`); a page of a `get_review` section holds as much
BOUND = 12_000
#: between the keys of a section's path, before the item a paged section is read from, and before an entry addressed by
#: its place where its key could not be written in a path
SEP, FROM, NTH = "/", ":", "#"
#: what of a line past the bound a page of its text holds — the page's own words beside it within the bound
PIECE = BOUND - 500
#: what of a move's own outcome said as a list (what an act changed, `frontier.listing`) is said whole: the rest of its
#: answer is a few lines; past it the list is counted, read by its own record
OUTCOME = 3_000
#: a text said already in its record, past this length, is named by the field that said it (a held act's `reason` is
#: its `error`)
SAID_ONCE = 80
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
    if isinstance(v, F.Said):
        return said_counted(v)
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str) if not scalar(v) else str(v)


def counted(items, call, own=None) -> str:
    """`items` by their count and the call that lists them — `<id>` there where it names the line's own node."""
    return f"<{len(items)}, listed by {call.replace(repr(str(own)), '<id>') if own else call}>"


def with_counts(v: dict, own=None) -> dict:
    """A template's variables, a list said by `frontier.listing` counted — a move's own outcome only past `OUTCOME`."""
    if "_listed" not in v or v.get("_outcome") and len(v["listed"]) <= OUTCOME:
        return v
    return {**v, "listed": counted(v["_listed"], v["_call"], own)}


def prose(name, v) -> str:
    """A part of a text said by no mark: its words as they stand, a list said by `frontier.listed` counted."""
    return v if name is None else F.SAYS[name].format(**with_counts(v))


def said_counted(x) -> str:
    """A directive as the engine said it (`frontier.Said`), each list it carries counted; any other text as it is."""
    return "".join(prose(n, v) for n, v in x.parts) if isinstance(x, F.Said) and x.parts else str(x)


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






def _size(v) -> int:
    return len(json.dumps(v, ensure_ascii=False, default=str))


def _named(path: str, v, call: str) -> str:
    n = f"{len(v)} entries, " if isinstance(v, (dict, list, tuple)) else ""
    return f"{path}: <{n}{_size(v)} chars> — {call}"


class _Said:
    def __init__(self, verb: str, args: dict, whole: bool):
        self.verb, self.whole, self.asked = verb, whole, {} if whole else ASKED.get(verb, {})
        self.call = f"{verb}({', '.join(f'{k}={word(v)}' for k, v in args.items() if scalar(v))}, whole=true)"
        self.named: list[str] = []

    def where(self, k, rec: dict) -> str | None:
        """The call that answers `k` of the record `rec` where it is named rather than said (`ASKED`, `READ`);
        "" where another field of the answer says it."""
        if k in self.asked:
            return self.call
        return None if self.whole else next(((read or "").format_map(rec) for part, named, read in READ
                                             if part == k and named(rec)), None)

    def away(self, k, rec: dict, at: str = "") -> bool:
        """Is `k` of the record `rec` left out of the answer — said by another field, or named, its name shorter than it?"""
        call = self.where(k, rec)
        return call is not None and (not call or len(_named(at or str(k), rec[k], call)) < _size(rec[k]))

    def record(self, v: dict, depth: int, path: str = "") -> list[str]:
        """A record: its scalar fields `key: value`, then each nested one under its heading."""
        lines, nested = [], []
        for k, x in v.items():
            if empty(x):
                continue
            at = f"{path}.{k}" if path else str(k)
            if (not scalar(x) or isinstance(x, str) and len(x) > SAID_ONCE) and (
                    same := next((j for j, y in v.items() if j == k or y == x), k)) != k:
                lines.append(f"{k}: = {same}")       # …a value said already in this record is named, not said again
            elif self.away(k, v, at):
                self.named += [_named(at, x, call)] if (call := self.where(k, v)) else []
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
            gone = {k: [(r[k], c) for r in rows if not empty(r.get(k)) and self.away(k, r) and (c := self.where(k, r))]
                    for k in {*self.asked, *(part for part, *_ in READ)}}
            self.named += [_named(f"{path}.{k} of each row", [x for x, _ in xs], xs[0][1]) for k, xs in gone.items()
                           if xs]
            return _table(name, [{k: y for k, y in r.items() if not self.away(k, r)} for r in rows], depth)
        return [f"{'#' * depth} {name} ({len(rows)})"] + [
            line for x in rows for line in (self.block(name, x, depth + 1, path) if not scalar(x) else [word(x)])]

    def said(self, v) -> str:
        """`v` laid out under the rules above, what it names after it."""
        lines = (self.record(v, 1) if isinstance(v, dict) else self.block(self.verb, list(v), 1, "")
                 if isinstance(v, (list, tuple)) else [word(v)])
        return "\n".join(lines + (["# on request — parts no move of yours reads, each by its size and the call that "
                                   "answers it"] + self.named if self.named else []))


def unsaid(verb: str, v):
    """`v` without the parts the door names rather than says — what the answer's text carries the content of."""
    s = _Said(verb, {}, False)
    def strip(x):
        """`x` with the parts no move reads left out, at every depth."""
        if isinstance(x, dict):
            return {k: strip(y) for k, y in x.items() if not s.away(k, x)}
        return [strip(y) for y in x] if isinstance(x, (list, tuple)) else x
    return strip(v)


def _review(rec: dict, keys, what, at, answers: str = "said", tight: int = 0) -> dict:
    """A review record as its reader's move reads it: its outcome; each open finding by its key, what the review said
    of it and the part it sits on where the key does not name it (`review.finding_texts`); each answer to one by its
    key, author and reason, a reason said once with every key it answers — `answers`: "keyed", by key and author, the
    reasons by their section (a held act's answers are its author's own words), "counted", by their count and section;
    every other section by its count. `at`, the read of a section of this record. Past the bound (`tight`), step by
    step: the answers keyed, then counted, then the open findings' reasons said as far as half the bound holds them
    (23 open on the dev graph's `dir_dev_on_gfso`, 12.5 KB of reasons), then none — the rest read by their sections."""
    texts, verdicts = finding_texts(rec), Counter(str(v.get("verdict")) for v in rec.get("criteria_verdicts") or ())
    given, ways = rec.get("disputes") or {}, ("said", "keyed", "counted")
    answers = ways[max(ways.index(answers), min(tight, 2))]
    rows: dict = {}
    for k, d in given.items():      # …one answer's reason given to many findings (11 of 30 on the dev graph) said once
        rows.setdefault(k if answers == "keyed" else json.dumps([d.get("why"), d.get("by")], default=str), []).append(k)
    room, found = (float("inf"), BOUND // 2, 0)[max(tight - 2, 0)], []
    for k in keys or ():
        why, part = texts.get(k, (None, None))
        room -= len(str(why or ""))
        found.append({"key": k, "why": why if room >= 0 else None,
                      "part": part if part and f"[{part}]" not in k else None})
    return {"open_findings": found if what is None else what,
            "reasons_left": ITEM.join(at(x) for x in ("criteria_verdicts", "conflicts", "undecided_obligations")
                                      if rec.get(x)) if room < 0 and what is None else None,
            "answered": f"<{len(given)}> — {at('disputes')}" if answers == "counted" and given else
                        [{"key": RECORD.join(ks), "why": None if answers == "keyed" else given[ks[0]].get("why"),
                          "by": given[ks[0]].get("by")} for ks in rows.values()],
            "reasons": at("disputes") if answers == "keyed" and given else None,
            "outcome": {**{k: rec.get(k) for k in ("gate_passed", "semantic_covered", "model", "ts")},
                        "verdicts": ITEM.join(f"{v} {n}" for v, n in verdicts.items())},
            "sections": ITEM.join(f"{k} {len(v)}" for k, v in rec.items() if isinstance(v, (list, dict)) and v)}


def _whole(task_id, out) -> str:
    return (f"get_review(task_id={task_id}, whole=true) lists the record's sections, {_size(out)} chars in all; "
            f"section=<path> answers one")


def _outcome(items, call: str):
    """A move's own outcome said as a list: whole where it fits (`OUTCOME`), past it counted by the read of its
    record."""
    return items and (ITEM.join(map(str, items)) if len(ITEM.join(map(str, items))) <= OUTCOME else
                      f"<{len(items)}> — {call}")


def _review_read(out: dict, args: dict, tight: int = 0) -> dict:
    """`get_review` as its agent reads it (316-1,013 KB at this door on the development graph, 2026-12-07): whether
    the review stands and admits execution, the open findings each by its key, why and part, each answer given, and on
    a held act its lift and what the act changed of the one held before it; the draft it composed by its section; the
    rest counted, its sections listed by `whole=true`. Where an act is held, its review is the decomposer's to answer:
    the split's as it stands says its answers by count."""
    rec, held, node = out.get("review") or {}, out.get("draft_review") or {}, args.get("task_id")
    at = lambda path: f"get_review(task_id={node}, section={path})"
    # …a list the held act's review keeps is said there, with what that review said of each
    theirs = held and held.get("open_findings") == out.get("open_findings") and bool(out.get("open_findings"))
    said = {k: out.get(k) for k in ("task_id", "verified", "execution_admitted", "open", "dispute_keys_note")}
    said.update(_review(rec, out.get("open_findings"), "the held act's, under draft_review" if theirs else None,
                        lambda x: at(f"review/{x}"), "counted" if held else "said", tight),
                carried_answers=len(out.get("carried_answers") or ()) or None,
                # …each act that left, without the draft it composed: `section=drafts_ended` reads it
                drafts_ended=[{k: x for k, x in r.items() if k != "composed"} for r in out.get("drafts_ended") or ()])
    if held:
        said["draft_review"] = {**{k: held.get(k) for k in ("draft", "kind", "by", "party", "draft_key", "current")},
                                **_review(held.get("review") or {}, held.get("open_findings"), None,
                                          lambda x: at(f"draft_review/review/{x}"), "keyed", tight),
                                "lift": held.get("lift"),
                                "changed": _outcome(held.get("changed"), at("draft_review/changed")),
                                "composed": held.get("composed") and
                                f"<{len(held['composed'])} chars> — {at('draft_review/composed')}"}
    return {**said, "whole": _whole(node, out)}


def _review_run(out: dict, args: dict, tight: int = 0) -> dict:
    """`review_decomposition` as its agent reads it — a check, its answer the outcome (100-742 KB of record at this door
    on the development graph, 2026-12-07): whether execution is admitted and what that means, with the lift where an act
    is held; each open finding by its key, why and part, each answer given; the rest counted, read again free by
    `get_review`."""
    keep = ("draft", "execution_admitted", "open_count", "open_count_note", "what_this_means", "cause", "delta_note",
            "reread_free")
    held = "draft_review/" if out.get("draft") else ""
    return {"task_id": args.get("task_id"), **{k: out.get(k) for k in keep},
            **{k: len(out.get(k) or ()) or None for k in ("new_since_last_review", "closed_since_last_review")},
            **_review(out, out.get("open_findings"), None,
                      lambda x: f"get_review(task_id={args.get('task_id')}, section={held}review/{x})",
                      "keyed" if held else "said", tight),
            "whole": _whole(args.get("task_id"), out)}


#: what a move that made a node says of it: what names it and where it stands
NAMES = ("id", "name", "state", "assignee")
#: the rest of a node's record (`tools.task_out`) — the contract its caller sent, its register, its stamps: the node's
#: own read, `get_task`; a field a move adds of its own (`replaces`, `readers_of_dropped`) is said
NODE = frozenset({"description", "parent_id", "criteria", "deps", "accepted_risks", "accepted_risks_recorded",
                  "prefilled_accepted_risks", "scope", "risk_components", "packet_risk_components", "risk_mappings",
                  "done_reason", "iteration", "max_iterations", "reopens", "deadline", "deadline_moves", "created_at",
                  "state_entered_at", "was_challenged", "criterion_mappings", "plan_verified", "execution_admitted",
                  "l2_open"})


def _made(out, args: dict, tight: int = 0):
    """A move that made nodes as its caller reads it — `decompose`, and `auto_decompose` building or landing a split
    (a split of 90 landing answered 120 KB and 58 KB at this door, 2026-12-09, every child's contract said back): each
    node by `NAMES` and what the move says of it besides, the rest of each named by its size and `get_task`; the built
    root's projection by its size and `project`."""
    nodes = out if isinstance(out, list) else out.get("subtasks") or []
    rows = [{k: x for k, x in r.items() if k in NAMES or k not in NODE} if isinstance(r, dict) else r for r in nodes]
    rest = sum(_size({k: x for k, x in r.items() if k in NODE}) for r in nodes if isinstance(r, dict))
    named = {"rest": rest and f"each node's contract and record, <{rest} chars> — get_task(task_id=<id>)"}
    if isinstance(out, list):
        return {"made": rows, **named}
    root, d_md = out.get("root_id"), out.get("projection")
    return {**out, "subtasks": [r["id"] if isinstance(r, dict) and r.keys() == {"id"} else r for r in rows], **named,
            "projection": d_md and f"<{len(d_md)} chars> — project(task_id={root})"}


#: per verb whose answer was measured past `BOUND`, the answer its agent reads in place of the record — `whole=true`
DIGESTS = {"get_review": _review_read, "review_decomposition": _review_run, "decompose": _made,
           "auto_decompose": _made}
#: the reads whose record the door answers by its sections (`whole=true` lists them, `section=<path>` answers one)
SECTIONED = frozenset({"get_review"})


def _step(k, i: int) -> str:
    """An entry's step in a section's path: its key, or its place (`#<n>`) where the key would not come back as it is
    written — a separator, a backslash, a quote, a line break, space at its ends, a page's or a place's own form."""
    k = str(k)
    plain = k and k == k.strip() and k.isprintable() and not any(c in k for c in (SEP, "\\", '"')) \
        and not k.startswith(NTH) and not (FROM in k and k.rpartition(FROM)[2].isdigit())
    return k if plain else f"{NTH}{i}"


def _sections(v, path: str = "", depth: int = 1) -> list[dict]:
    """A record's parts `section=` answers, each by its path and size: one past the bound by its own parts as well, three
    deep; a list by itself, paged."""
    rows = []
    for i, (k, x) in enumerate(v.items() if isinstance(v, dict) else ()):
        at = f"{path}{SEP}{_step(k, i)}" if path else _step(k, i)
        if not empty(x) and (not scalar(x) or isinstance(x, str) and len(x) > SAID_ONCE):
            rows.append({"section": at, "entries": None if scalar(x) else len(x), "chars": _size(x)})
            if isinstance(x, dict) and _size(x) > BOUND and depth < 3:
                rows += _sections(x, at, depth + 1)
    return rows


def _section(out: dict, section: str, args: dict) -> str:
    """The part of `get_review`'s record at `section` — `<path>`, `<path>:<from>` — within `BOUND` as it is said: its
    entries, or a text's lines, as far as they fit, the rest named by the read that goes on from there. A step `#<n>`
    is the entry at place n where there is one, so no key hides another's place (`_step`)."""
    path, at, frm = section.rpartition(FROM)
    path, start = (path, int(frm)) if at and frm.isdigit() else (section, 0)
    v = out
    for step in filter(None, path.split(SEP)):
        items = list(v.items()) if isinstance(v, dict) else list(enumerate(v)) if isinstance(v, (list, tuple)) else []
        n = int(step[1:]) if step[:1] == NTH and step[1:].isdigit() else len(items)
        hit = [items[n][1]] if n < len(items) else [x for k, x in items if str(k) == step]
        if not hit:
            return f"no section {section}: get_review(task_id={args.get('task_id')}, whole=true) lists them"
        v = hit[0]
    if scalar(v) and not isinstance(v, str):
        return word(v)
    # …a text by its lines, one past the bound by its own pieces; a record or list by its entries
    entries = ([(None, ln[j:j + PIECE]) for ln in v.split("\n") for j in range(0, max(len(ln), 1), PIECE)]
               if isinstance(v, str) else list(v.items()) if isinstance(v, dict) else list(enumerate(v)))
    read = lambda at: f"get_review(task_id={args.get('task_id')}, section={at})"
    more = lambda n: f"\n# on request — {len(entries) - n} more from {n}: {read(f'{path}{FROM}{n}')}"
    said = lambda page: ("\n".join(x for _, x in page) if isinstance(v, str) else _Said("get_review", args, True).said(
        dict(page) if isinstance(v, dict) else [x for _, x in page]))
    # …measured as said, never by the record's size: a page repeats its long keys as headings (16 KB past 12 KB of JSON)
    room, n, page = BOUND - len(more(0)) - len(str(len(entries))), start, []
    while n < len(entries):
        k, x = entries[n]
        # …an entry past a page is never said whole: named by its path and size, read by its own entries
        if not isinstance(v, str) and (_size(x) > 4 * BOUND or len(said([(k, x)])) > room):
            x = f"<{'' if scalar(x) else f'{len(x)} entries, '}{_size(x)} chars> — {read(f'{path}{SEP}{_step(k, n)}')}"
        if page and len(said(page + [(k, x)])) > room:
            break
        page.append((k, x))
        n += 1
    return said(page) + (more(n) if n < len(entries) else "")


def answer_text(verb: str, out, args: dict | None = None, whole: bool = False, section: str = "") -> str:
    """`out`, a verb's answer, as the agent reads it: a text as it is; anything else under the rules above — a verb with a
    digest by it; `get_review`'s `whole` its sections where its record outgrows `BOUND`, `section` one of them."""
    if isinstance(out, str):
        return out
    args = args or {}
    if verb in SECTIONED and isinstance(out, dict) and "error" not in out:
        if section:
            return _section(out, section, args)
        if whole and _size(out) > BOUND:
            out = {**{k: x for k, x in out.items() if scalar(x) and not (isinstance(x, str) and len(x) > SAID_ONCE)},
                   "sections": _sections(out), "read": f"get_review(task_id={args.get('task_id')}, section=<a section>)"
                   f" answers one, paged past {BOUND} chars (<section>{FROM}<from>)"}
    if verb in DIGESTS and (isinstance(out, dict) and "error" not in out or isinstance(out, list) and out) \
            and not whole:
        # …past the bound: the answers keyed, then counted, then the open findings' reasons by their sections
        for tight in range(5):
            if len(said := _Said(verb, args, whole).said(DIGESTS[verb](out, args, tight))) <= BOUND:
                break
        return said
    return _Said(verb, args, whole).said(out)
