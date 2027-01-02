"""Every answer an agent reads, as text, in the form of its object's type — the agents' door alone (`answer_text`;
the page and every program read the HTTP door's JSON). `docs/door_answers.md` is the regulation: each form, its fields,
its budget and why. Each part the page opens on a click is its own call (`section=`): a node's (`node_section`), the
frontier's (`Digest.section`), a record's by its path (`record_section`, a leaf a line, paged past `BOUND`)."""
from __future__ import annotations

import json
from collections import Counter, defaultdict

from gfso import tools as TOOLS
from gfso.config import ROOT_ID, caller_id
from gfso.core.graph.review import finding_texts
from gfso.decompose.goal_cuts import unchecked
from gfso.engine import frontier as F

#: the reads whose record `whole=true` lists by its sections
ASKED = {"get_review": {}}
#: between the values of a list said on one line
ITEM = ", "
#: what a page of a record's part holds
BOUND = 12_000
#: between the keys of a section's path, before the item a paged section is read from, and before an entry addressed by
#: its place where its key could not be written in a path
SEP, FROM, NTH = "/", ":", "#"
#: what of a line past the bound a page of its text holds — the page's own words beside it within the bound
PIECE = BOUND - 500
#: what of a move's own outcome said as a list (what an act changed, `frontier.listing`) is said whole: the rest of its
#: answer is a few lines; past it the list is counted, read by its own record
OUTCOME = 3_000
#: a text past this length is a part of its record `whole=true` lists, not one of its fields
SAID_ONCE = 80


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
    """A value as it reads: a text unquoted; a truth as true/false; a record by its fields, `<key> <value>`, and a list
    by its members — never as JSON, whose quotes and braces carry nothing (a drift's records said raw, 7,584 characters,
    12-10)."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, F.Said):
        return said_counted(v)
    if isinstance(v, dict):
        return ITEM.join(f"{k} {word(x)}" for k, x in v.items() if not empty(x))
    if isinstance(v, (list, tuple)):
        return ("; " if any(isinstance(x, dict) for x in v) else ITEM).join(word(x) for x in v if not empty(x))
    return v if isinstance(v, str) else str(v)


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


def leaves(v, at: str = "") -> list[str]:
    """`v` a leaf a line, `<path>: <value>` — its path under the part read, a list's entry by its place, a value with
    no content not said."""
    if scalar(v):
        return [] if empty(v) else [f"{at}: {word(v)}" if at else word(v)]
    items = v.items() if isinstance(v, dict) else enumerate(v)
    if all(scalar(x) and "\n" not in word(x) for _, x in items) and isinstance(v, (list, tuple)):
        return [f"{at}: {ITEM.join(word(x) for x in v if not empty(x))}"] if not empty(v) else []
    items = v.items() if isinstance(v, dict) else enumerate(v)
    return [ln for k, x in items for ln in leaves(x, f"{at}{SEP}{k}" if at else str(k))]


def _size(v) -> int:
    return len(json.dumps(v, ensure_ascii=False, default=str))


#: the reads whose record the door answers by its sections (`whole=true` lists them, `section=<path>` answers one)
SECTIONED = frozenset({"get_review", "get_task", "next_steps", "metrics", "claim_drift"})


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


def _reader(verb: str, args: dict) -> str:
    """The read of `verb` with the caller's own arguments, its section's left open: `get_review(task_id=p`."""
    return f"{verb}(" + ", ".join(f"{k}={word(v)}" for k, v in args.items() if scalar(v) and v not in (None, ""))


def record_section(verb: str, out: dict, section: str, args: dict) -> str:
    """The part of `verb`'s record at `section` — `<path>`, `<path>:<from>` — within `BOUND` as it is said: its entries,
    or a text's lines, as far as they fit, the rest named by the read that goes on from there. A step `#<n>` is the entry
    at place n where there is one, so no key hides another's place (`_step`)."""
    path, at, frm = section.rpartition(FROM)
    path, start = (path, int(frm)) if at and frm.isdigit() else (section, 0)
    v, head = out, _reader(verb, args)
    for step in filter(None, path.split(SEP)):
        items = list(v.items()) if isinstance(v, dict) else list(enumerate(v)) if isinstance(v, (list, tuple)) else []
        n = int(step[1:]) if step[:1] == NTH and step[1:].isdigit() else len(items)
        hit = [items[n][1]] if n < len(items) else [x for k, x in items if str(k) == step]
        if not hit:
            return f"no section {section}: {head}, whole=true) lists them"
        v = hit[0]
    if scalar(v) and not isinstance(v, str):
        return word(v)
    # …a text by its lines, one past the bound by its own pieces; a record or list by its entries
    entries = ([(None, ln[j:j + PIECE]) for ln in v.split("\n") for j in range(0, max(len(ln), 1), PIECE)]
               if isinstance(v, str) else list(v.items()) if isinstance(v, dict) else list(enumerate(v)))
    read = lambda at: f"{head}, section={at})"
    more = lambda n: f"\n# on request — {len(entries) - n} more from {n}: {read(f'{path}{FROM}{n}')}"
    said = lambda page: "\n".join(ln for k, x in page for ln in ([x] if isinstance(v, str) else leaves(x, str(k))))
    # …measured as said, never by the record's size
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


def sections_listed(verb: str, out: dict, args: dict) -> str:
    """`whole=true`: the record's scalar fields and each of its parts by its path and size, `section=<path>` the read
    of one."""
    return "\n".join([f"{k}: {word(x)}" for k, x in out.items() if scalar(x) and not empty(x) and len(word(x)) <= SAID_ONCE]
                     + [FIELD.join((r["section"], *([f"{r['entries']} entries"] if r["entries"] else []), f"{r['chars']} chars"))
                        for r in _sections(out)])


# ── the frontier: what its reader moves on, each section its own read ─────────────────────────────────────────────

def siblings(ids) -> str:
    """`ids` with what they share said once, at every level: `p.{a, q.{b, c}}`."""
    tree: dict = {}
    for i in ids:
        node = tree
        for seg in i.split("."):
            node = node.setdefault(seg, {})
        node[None] = {}                     # …an id ends here, whatever goes on below it

    def said(node) -> list[str]:
        """The ids under `node`, each level's shared part once."""
        out = []
        for seg, sub in node.items():
            if seg is None:
                continue
            out += [seg] if None in sub else []
            if below := said(sub):
                out.append(f"{seg}.{below[0]}" if len(below) == 1 else f"{seg}.{{{', '.join(below)}}}")
        return out
    return ", ".join(said(tree))


#: the templates a step on the reader's own node is said by where the mode makes its move without him
HIS_HELD = ("HELD_BY_MODE", "MADE_FOR_HIM")


def _his(s, blocking: set, reader) -> bool:
    """A step the reader reads: his (`mine`); one on his own node the mode moves for him; or another's that his own work
    waits on — a step on a node he holds (its issuer's verdict on his delivery), or on a producer a node of his waits
    for (`blocking`): what blocks him, surfaced (§12.13 — whose move it is stays the holder's)."""
    d = s.get("directive")
    return (bool(s.get("mine")) or any(n in HIS_HELD for n, _ in (d.parts if isinstance(d, F.Said) else ()))
            or reader is not None and str(s.get("assignee")) == str(reader) or str(s.get("task_id")) in blocking)


def _opens(said) -> str:
    """What opens a wait, said once over every wait it opens alike: a wait on producers by its template, its ends
    written as placeholders (`frontier.DEP_WAIT_OPENS`)."""
    if isinstance(said, F.Said) and said.parts and said.parts[0][0] == "DEP_WAIT_OPENS":
        return F.SAYS["DEP_WAIT_OPENS"].format(producers="<producers>") + F.SAYS["DEP_WAIT_DROP"].format(
            p="<producer>", t="<consumer>")
    return said_counted(said or "")


class Digest:
    """One answer of `next_steps` as its reader reads it: his steps, his held acts, his offers, the others' counted;
    ids relative to `base`, each section (`SECTIONS`) by its own read."""

    def __init__(self, out: dict, root_id, reader):
        self.out, self.base, self.quoted, self.entries = out, str(root_id or ROOT_ID), 0, None
        steps = out.get("steps") or ()
        blocking = {str(p) for w in out.get("waiting") or () if str(w.get("assignee")) == str(reader)
                    for p in w.get("waits_on") or ()}
        his = [s for s in steps if _his(s, blocking, reader)]
        self.others = [s for s in steps if s not in his]
        self.offers = [s for s in his if TOOLS.is_offer(s)]
        self.held = [s for s in his if s.get("held") and s.get("mine") and not TOOLS.is_offer(s)]
        self.steps = [s for s in his if not TOOLS.is_offer(s) and s not in self.held]

    def rel(self, i) -> str:
        """`i` under the base without it; any other id whole."""
        i = str(i)
        return "." if i == self.base else i[len(self.base) + 1:] if i.startswith(self.base + ".") else i

    def _step(self, s, said: bool) -> str:
        """A step: its move, node, name, whose where not the reader's, what its check left unmet — its directive where
        it is another's move on the reader's work (`said`), the reader's own moves being the canon's."""
        directive = said_counted(s.get("directive") or "") if said else ""
        self.quoted += len(directive or value(s.get("waits_for_retry"))) + len(value(s.get("serves")))
        return FIELD.join(x for x in (move_of(s), self.rel(on(s)), on(s) != s["task_id"] and f"in {self.rel(s['task_id'])}",
                                      str(s.get("name") or ""),
                                      by(s) and F.persons(by(s)) or not s.get("mine") and f"{s.get('performed_by')}'s",
                                      s.get("unmet_checks") and f"unmet {value(s['unmet_checks'])}",
                                      s.get("serves") and f"serves {value(s['serves'])}",
                                      not directive and s.get("waits_for_retry") and f"waits: {s['waits_for_retry']}", directive) if x)

    def section(self, name: str) -> list[str]:
        """One section of the frontier, by its name, a line an entry: `entries` counts the members it holds — steps,
        acts, nodes, ids — off the record, never off the text said; `quoted` the words it quotes whole."""
        lines = self._section(name)
        self.entries = self.entries if self.entries is not None else len([ln for ln in lines if ln.strip()])
        return lines

    def _section(self, name: str) -> list[str]:
        o, grouped, self.quoted, self.entries = self.out, defaultdict(list), 0, None
        if name in ("steps", "person", "challenge"):
            return [self._step(s, name != "steps") for s in self.steps if name == "steps" or (
                not s.get("mine") or by(s)) and (name == "person" or s.get("state") == "CHALLENGED")]
        if name == "held":
            return [FIELD.join(x for x in (self.rel(s["task_id"]), s.get("held"), awaiting(s.get("awaits") or "review"),
                                           s.get("until") and f"until {day(s['until'])}") if x) for s in self.held]
        if name == "refuted":
            note = o.get("refuted_passes_note") or ""
            self.quoted, self.entries = len(note), len(o.get("refuted_passes") or ())
            return [self.rel(r) for r in o.get("refuted_passes") or ()] + [note]
        if name == "taken":
            return [f"{self.rel(n['task_id'])}{FIELD}{n.get('name')}" for n in o.get("taken") or ()]
        if name == "flags":       # …each its check's finding, quoted whole
            flagged = [s for s in self.steps + self.offers if s.get("flags")]
            self.quoted = sum(len(value(s["flags"])) for s in flagged)
            return [f"{self.rel(s['task_id'])}{FIELD}{value(s['flags'])}" for s in flagged]
        groups = {"offered": [(f"{s.get('performed_by')}'s", self.rel(s["task_id"])) for s in self.offers],
                  "others": [(f"{s.get('performed_by')}'s {move_of(s)}", self.rel(on(s))) for s in self.others],
                  "waiting": [(FIELD.join((str(w.get("kind")), said_counted(w.get("why") or ""),
                                           f"opens with: {_opens(w.get('opens_with'))}")),
                               f"{self.rel(w['task_id'])} ← {', '.join(self.rel(p) for p in w.get('waits_on') or ())}")
                              for w in o.get("waiting") or ()]}[name]
        for k, i in groups:         # …a rule said once over the ids it stands on
            grouped[k].append(i)
        self.quoted, self.entries = sum(len(k) for k in grouped), len(groups)
        return [f"{k} {len(ids)}: {'; '.join(ids) if name == 'waiting' else siblings(ids)}" for k, ids in grouped.items()]


#: the sections of the frontier `next_steps(section=…)` answers, each its own read
SECTIONS = ("steps", "held", "refuted", "taken", "flags", "offered", "others", "waiting", "person", "challenge")


def move_of(s: dict) -> str:
    """A step's move, by the call its directive names (`frontier.call`): its signal, or its verb; with none, a wait."""
    c = s.get("call") or {}
    return str(c.get("signal") or c.get("verb") or "wait")


def by(s: dict) -> str:
    """Whose a step's move is where it is the person's own (`frontier.persons`); "" elsewhere."""
    return str((s.get("call") or {}).get("by") or "")


def on(s: dict) -> str:
    """The node a step's call is made on — a taken whole's move is its part's ACCEPT —, the step's own where none."""
    c = s.get("call") or {}
    return str(c.get("task_id") or c.get("parent_id") or c.get("root_id") or s["task_id"])


#: between the fields of a line
FIELD = " · "
#: a verdict's mark beside its criterion's name, as the page draws it: pass, fail, none (⊥, §2.3)
GLYPH = {"pass": "✓", "fail": "✗"}
NONE = "⊥"


class Answer:
    """An answer as said: the regulation's `form` it takes, its lines of (field, text) parts, and the `units` its budget
    counts (`docs/door_answers.md`)."""

    def __init__(self, form: str, **units):
        self.form, self.lines, self.units = form, [], units

    def line(self, *parts) -> "Answer":
        """A line of `parts` — (field, text) each —, a part with no text left out, a line of none not said."""
        if said := [(f, str(t)) for f, t in parts if t not in (None, "", (), [], {}, 0) and t is not False]:
            self.lines.append(said)
        return self

    def text(self) -> str:
        """The answer as the agent reads it."""
        return "\n".join(FIELD.join(t for _, t in ln) for ln in self.lines)

    def fields(self) -> set:
        """The fields it carries, the regulation's names."""
        return {f for ln in self.lines for f, _ in ln}


def value(v) -> str:
    """A value as it reads: a directive as the engine said it, a list by commas."""
    return "" if v is None else word(v)


def glyph(verdict) -> str:
    """A criterion's verdict as its mark."""
    return GLYPH.get(str(verdict or "").lower(), NONE)


def day(at) -> str:
    """A stamp as a reader needs it: month-day hour:minute."""
    s = str(at or "")
    return f"{s[5:10]} {s[11:16]}".strip() if len(s) >= 16 else s


# ── what is said of a move ────────────────────────────────────────────────────────────────────────────────────────

#: a field of a move's record that says what the move left undone, and its consequence as said (≤ 45 past its values)
CONSEQUENCES = {"cannot_start_yet": lambda v, a: f"cannot start: waits on {value(v)}",
                "coverage_at_stake": lambda v, a: _uncovers(v, a), "coverage_lost": lambda v, a: _uncovers(v, a),
                "signed_beside": lambda v, a: f"over FAIL: {value(list(v) if isinstance(v, dict) else v)}",
                "plan_order_refuted": lambda v, a: f"cycle: {value(v)}",
                "staff": lambda v, a: f"held: no checker · lift: {TOOLS.move_call('set_checker', task_id=a.get('task_id'))}",
                "delivered": lambda v, a: str(v).startswith("commit ") and f"delivered: commit {str(v).split()[1]}"}


def _uncovers(v: dict, args: dict) -> str:
    """The parent's criteria a cancelled child alone carried (`tools._coverage_lost_by`), and the move that covers them again:
    another child mapped to each, or — no child left — the parent split anew."""
    p = v["parent_id"]
    one = {"criterion_name": v["criteria_it_carried"][0]} if len(v["criteria_it_carried"]) == 1 else {}
    lift = (TOOLS.move_call("map_criterion", parent_id=p, **one) if v.get("children_left") else
            TOOLS.move_call("decompose", parent_id=p))
    return f"uncovers: {ITEM.join(f'{p}/{c}' for c in v['criteria_it_carried'])} · lift: {lift}"


#: the opening of a chat's ACCEPT `say` where no start of its work was recorded (`in_chat.at_a_chats_place`)
NO_START = "no start of this work was recorded"


#: the object a move left, by its verb, where it is not a node's state: what it now is
OBJECT = {"set_checker": lambda o, a: f"checker {o.get('checker')}",
          "tech_report": lambda o, a: isinstance(o.get("filed"), dict) and o["filed"].get("id"),
          "register_agent": lambda o, a: value(o.get("registered") or o.get("note")),
          "unregister_agent": lambda o, a: value(o.get("unregistered") or o.get("note")),
          "set_mode": lambda o, a: value(o["mode"].get("mode") if isinstance(o.get("mode"), dict) else o.get("mode")),
          "dispute_finding": lambda o, a: f"review: open {len(o.get('open_findings') or ())}",
          "create_task": lambda o, a: not a.get("task_id") and o.get("id"),
          "record_verdict": lambda o, a: f"recorded {o.get('verdict')}", "delete_project": lambda o, a: "deleted"}


def move(verb: str, out: dict, args: dict, me=None) -> Answer:
    """A move's answer: what became of it — held, not recorded, refused, or accepted with the state it left and, only
    where it left something undone, that consequence; the person's lines (`say`) whole."""
    if out.get("held") is True:
        return held(out)
    if out.get("writing"):
        return Answer("writing").line(("outcome", "writing"), ("handle", out["writing"]))
    if out.get("undecided") or out.get("confirm_needed"):
        why = value(out.get("why") or out.get("reminder"))
        return Answer("not recorded").line(("outcome", "not recorded"), ("why", why))
    if out.get("refused") or out.get("accepted") is False or out.get("error"):
        return refusal(out)
    a = Answer("move", consequence=0, say=0)
    repeat = "already" in out
    a.line(("outcome", "already" if repeat else "accepted"), ("state", out.get("state") if isinstance(
        out.get("state"), str) else None), ("object", OBJECT.get(verb, lambda o, a: "")(out, args)), ("turn", str(out.get("turn") or me) != str(me) and f"turn {out['turn']}"))
    for k, said in CONSEQUENCES.items():
        if not (v := out.get(k)) or not (c := said(v, args)):
            continue
        a.line(("consequence", c))
        a.units["consequence"] += 1
        a.units["text"] = a.units.get("text", 0) + len(value(v)) * (k != "delivered")
    if value(out.get("say")).startswith(NO_START):
        a.line(("consequence", "no start recorded · lift: " + TOOLS.move_call(
            "signal", task_id=args.get("task_id"), signal="ACCEPT", place="<tree>")))
        a.units["consequence"] += 1
        a.units["text"] = a.units.get("text", 0) + len(str(args.get("task_id")))
    return a


def refusal(out: dict) -> Answer:
    """What refuses a move and the one move that lifts it, as its rule says them — nothing about any other check."""
    return Answer("refusal").line(("outcome", "refused"), ("why", value(out.get("error") or out.get("reason")
                                                                     or out.get("note"))))


def awaiting(awaits: str) -> str:
    """What a held act awaits, as it is said: `answered` where nothing is left but its landing."""
    return awaits if awaits == "answered" else f"awaits {awaits}"


def advance(node, awaits: str, lifts: dict = None) -> str:
    """The move that advances an act held for its review — its review, an answer to each finding, its landing — as its
    own lift says it (`tools._lifts`); a group's, `node` written `<id>`."""
    lifts = lifts or {"review": {"verb": "review_decomposition", "task_id": node, "draft": True},
                      "answer": {"verb": "dispute_finding", "task_id": node, "criterion": [], "draft": True},
                      "land": {"verb": "auto_decompose", "root_id": node, "land": True}}
    return TOOLS.lift_call(TOOLS.advancing(lifts, awaits))


def held(out: dict) -> Answer:
    """An act held for its review, one form for its whole life: what it is, what it awaits, what advances it, until
    when it is kept."""
    node, awaits, changed = out.get("node"), out.get("awaits") or "review", value(out.get("changed"))
    return Answer("held", text=len(changed)).line(
        ("outcome", "held"), ("kind", out.get("kind")), ("awaits", awaiting(awaits)),
        ("advance", f"advance: {advance(node, awaits, out.get('lifts'))}"),
        ("until", out.get("until") and f"until {day(out['until'])}")).line(("changed", changed))


# ── a node, as its page shows it before any click, and each part it opens ──────────────────────────────────────────

#: the members of a list a first read names — a node's criteria, the failed first; a drift's items of each kind —, the
#: rest counted, read by its section
NAMED = 12


def _criteria_line(out: dict) -> str:
    """The passed counted, then each criterion by name with its verdict's mark — up to `NAMED`, the failed
    first, the rest counted: names of 79 criteria made a node's first read 3,684 characters (12-10)."""
    crits, v = out.get("criteria") or (), out.get("verdicts") or {}
    marks = [(c["name"], glyph(v.get(c["name"]))) for c in crits]
    shown = marks if len(marks) <= NAMED else sorted(marks, key=lambda m: m[1] != GLYPH["fail"])[:NAMED]
    return crits and (f"criteria {sum(g == GLYPH['pass'] for _, g in marks)}/{len(crits)}: "
                      + FIELD.join(f"{n} {g}" for n, g in shown)
                      + (f"{FIELD}{len(marks) - len(shown)} more" if len(shown) < len(marks) else ""))


def _states(parts) -> str:
    """Parts counted by their state."""
    n = {}
    for p in parts:
        n[p["state"]] = n.get(p["state"], 0) + 1
    return parts and f"parts {len(parts)}: " + FIELD.join(f"{s} {k}" for s, k in n.items())


def node(verb: str, out: dict, args: dict, me=None) -> Answer:
    """A node: its name, state, holder and whose turn it is; its criteria by name with their verdicts; its parts by
    state; who performs it."""
    a = Answer("node", criterion=len(out.get("criteria") or ()))
    a.line(("name", out.get("name") or out.get("id")), ("state", out.get("state")),
           ("holder", out.get("assignee") and f"held by {out['assignee']}"),
           ("turn", out.get("turn") not in (None, out.get("assignee")) and f"turn {out['turn']}"))
    a.line(("criteria", _criteria_line(out))).line(("parts", _states(out.get("parts") or ()))).line(
        ("performed", _performed(out.get("performed"))))
    if verb == "project":   # …what an author or a checker reasons over first: each part on its line
        a.form, a.units["part"] = "projection", len(out.get("parts") or ())
        for p in out.get("parts") or ():
            a.line(*_part_line(p, out.get("id") or args.get("task_id")))
    return a


def _performed(how: dict | None) -> str:
    """Who performs a node's version in force (`tools.performed`), '' before a consent to it."""
    if not how:
        return ""
    return (f"performed {how['mode']} by {how['by']}"
            + (f" {'in ' + how['execution'] if how['execution'] else 'on this host'}" if "execution" in how else "")
            + (f" from {how['from'][:12]}" if "from" in how else "")
            + (f", models {value(how['models'])}" if how.get("models") else ""))


def _part_line(p: dict, whole=None) -> list:
    """A part by its id under the whole read — written without it, as the frontier writes ids under its root."""
    i = str(p["id"])
    return [("part", i[len(str(whole)) + 1:] if whole and i.startswith(f"{whole}.") else i), ("state", p["state"]),
            ("holder", p.get("assignee")),
            ("turn", p.get("turn") not in (None, p.get("assignee")) and f"turn {p['turn']}")]


def _check_text(p: dict) -> int:
    """A pinned check's own words, quoted whole: its command or behaviour, what it expects."""
    return len(value(p.get("command") or p.get("behaviour"))) + len(value(p.get("expect")))


def _check_line(i: int, p: dict) -> list:
    return [("check", f"#{i + 1}"), ("command", p.get("command") or p.get("behaviour")),
            ("expect", p.get("expect") and f"expect {p['expect']}")]


def _history(out: dict, at: str) -> Answer:
    rows = out.get("history") or []
    if at:
        if not at.isdigit() or int(at) >= len(rows):
            return Answer("refusal").line(("outcome", "refused"), ("why", f"no entry {at}: history has {len(rows)}"))
        r = rows[int(at)]
        return Answer("entry", text=len(value(r.get("reason"))) + len(value(r.get("result")))).line(
            ("at", day(r["at"])), ("signal", r["signal"]), ("by", r["by"]), ("to", r.get("to") and f"→ {r['to']}"),
            ("refused", r.get("refused") and "refused")).line(("reason", r.get("reason") and f"reason: {r['reason']}")
                                                              ).line(("result", r.get("result") and f"result: {r['result']}"))
    a = Answer("history", entry=len(rows))
    for i, r in enumerate(rows):
        a.line(("entry", f"#{i}"), ("at", day(r["at"])), ("signal", r["signal"]), ("by", r["by"]),
               ("to", r.get("to") and f"→ {r['to']}"), ("refused", r.get("refused") and "refused"))
    return a


def _spec(out: dict) -> Answer:
    text = value(out.get("description"))
    return Answer("spec", text=len(text) + len(value(out.get("scope")))).line(("description", text)).line(
        ("deadline", out.get("deadline") and f"deadline {day(out['deadline'])}"),
        ("scope", out.get("scope") and f"scope {value(out['scope'])}"))


def _one_criterion(out: dict, name: str, rest: str) -> Answer:
    c = next((c for c in out.get("criteria") or () if c["name"] == name), None)
    if c is None:
        return Answer("refusal").line(("outcome", "refused"), ("why", f"no criterion {name} on {out.get('id')}"))
    if rest == "checks":
        a = Answer("checks", check=len(c.get("check") or ()))
        for i, p in enumerate(c.get("check") or ()):
            a.line(*_check_line(i, p))
        return a
    text = value(c.get("description")) + value(c.get("asked"))
    return Answer("criterion", text=len(text)).line(
        ("criterion", name), ("verdict", glyph((out.get("verdicts") or {}).get(name))),
        ("text", c.get("description"))).line(("asked", c.get("asked") and f"asked: {c['asked']}"))


def _contract(out: dict) -> Answer:
    """Every criterion whole, its pinned checks with it: what `edit_criteria` is sent back."""
    crits = out.get("criteria") or ()
    a = Answer("criteria", criterion=len(crits), text=sum(len(value(c.get("description")) + value(c.get("asked")))
                                                          + sum(map(_check_text, c.get("check") or ())) for c in crits))
    for c in out.get("criteria") or ():
        a.line(("criterion", c["name"]), ("text", c.get("description")), ("asked", c.get("asked") and
                                                                          f"asked: {c['asked']}"))
        for i, p in enumerate(c.get("check") or ()):
            a.line(*_check_line(i, p))
    return a


def _rows(form: str, unit: str, rows: list) -> Answer:
    a = Answer(form, **{unit: len(rows)})
    for r in rows:
        a.line(*r)
    return a


def _block(out: dict, form: str) -> Answer:
    b = out.get("blocked_by") or {}
    text = value(b.get("reason")) + value(b.get("what_now"))
    return Answer(form, text=len(text)).line(("reason", b.get("reason") and f"reason: {b['reason']}")).line(
        ("waits_on", b.get("waits_on") and f"waits on {value(b['waits_on'])}")).line(("what_now", b.get("what_now")))


def _challenge(out: dict) -> Answer:
    """The challenge standing on the node: who raised it, when, its reason, and who answers it with which signals."""
    said = next((r for r in reversed(out.get("history") or ()) if r["signal"] == "CHALLENGE" and not r["refused"]), {})
    if out.get("state") != "CHALLENGED" or not said:
        return Answer("refusal").line(("outcome", "refused"), ("why", f"no challenge stands on {out.get('id')}"))
    return Answer("challenge", text=len(value(said.get("reason"))) + 2 * len(str(out.get("id")))).line(
        ("by", said.get("by")), ("at", day(said.get("at")))).line(("reason", said.get("reason"))).line(
        ("answer", f"answered by {out.get('turn')}: " + " or ".join(TOOLS.move_call(
            "signal", task_id=out.get("id"), signal=s, **{k: v}) for s, k, v in (
            ("ACCEPT_CHALLENGE", "new_spec", F.NEW_SPEC), ("REJECT_CHALLENGE", "justification", F.WHY)))))


def node_section(out: dict, section: str) -> Answer:
    """A part of a node its page opens on a click — `section` names it (`get_task`'s description lists them)."""
    head, _, rest = section.partition("/")
    if head == "spec":
        return _spec(out)
    if head == "criteria":
        name, _, more = rest.partition("/")
        return _one_criterion(out, name, more) if name else _contract(out)
    if head == "parts":
        return _rows("parts", "part", [_part_line(p, out.get("id")) for p in out.get("parts") or ()])
    if head == "deps":
        met = out.get("deps_met") or {}
        a = _rows("deps", "dep", [[("dep", d["from"]), ("met", "met" if met.get(d["from"]) else "not met"),
                                   ("glue", d.get("glue"))] for d in out.get("deps") or ()])
        a.units["text"] = sum(len(value(d.get("glue"))) for d in out.get("deps") or ())    # …its issuer's words, quoted
        return a
    if head == "register":
        return _rows("register", "risk", [[("risk", r.get("item")), ("predictability", r.get("predictability")),
                                           ("p", r.get("p"))] for r in out.get("accepted_risks_recorded") or ()])
    if head == "history":
        return _history(out, rest)
    if head == "challenge":
        return _challenge(out)
    if head == "block":
        return _block(out, "block")
    return Answer("refusal").line(("outcome", "refused"), ("why", f"no section {section} of a node: spec, criteria, "
                                                                  "criteria/<name>, criteria/<name>/checks, parts, deps, "
                                                                  "register, history, history/<n>, challenge, block"))


# ── a review, a verdict, the system's work ────────────────────────────────────────────────────────────────────────

def review(verb: str, out: dict, args: dict, me=None) -> Answer:
    """A review: how many of its findings stand open of all it made, whether it admits execution; an act held on it in
    the held act's form."""
    rec, open_ = out.get("review") or {}, out.get("open_findings")
    total = len(open_ or ()) + len(rec.get("disputes") or ())
    a = Answer("review").line(("review", "review"), ("open", f"open {len(open_ or ())} of {total}" if out.get("review")
                                                     else "none"),
                              ("admitted", out.get("review") and out.get("execution_admitted") and "admits execution"))
    if d := out.get("draft_review"):
        aw = d.get("awaits") or "review"
        a.line(("held", "held"), ("kind", d.get("kind")), ("awaits", awaiting(aw)),
               ("advance", f"advance: {advance(args.get('task_id'), aw, {})}"))
    return a


def _finding_kind(rec: dict, key: str) -> str:
    if key.startswith("undecided:"):
        return "undecided"
    if key.startswith("conflict:"):
        return "conflict"
    return next((str(v.get("verdict")) for v in rec.get("criteria_verdicts") or () if v.get("criterion") == key),
                "finding")


def findings(out: dict) -> Answer:
    """The open findings, each by the key `dispute_finding` takes as it stands and its kind, which decides the answer
    it takes (§9.7) — a held act's own where one is held."""
    d = out.get("draft_review") or {}
    keys, rec = (d.get("open_findings"), d.get("review") or {}) if d.get("open_findings") else (
        out.get("open_findings") or (), out.get("review") or {})
    texts = finding_texts(rec)
    # …the key whole, the call takes it; its kind and its part where the key does not say them already — an undecided
    # finding's key names both, and said again each made a review's findings 4,535 characters (12-10)
    def row(k) -> list:
        """Finding `k`'s line: its key, and what the key does not say of it already."""
        kind, (why, part) = _finding_kind(rec, k), texts.get(k) or (None, None)
        return [("key", k), ("kind", None if k.startswith(f"{kind}:") else kind),
                ("part", None if part and part in k else part), ("why", why)]
    rows = [row(k) for k in keys or ()]
    a = _rows("findings", "finding", rows)
    a.units["text"] = sum(len(value(r[3][1])) + len(r[0][1]) for r in rows)      # …the review's own words, quoted
    a.lines.insert(0, [("count", f"findings open {len(keys or ())}")])
    return a


def verdict(verb: str, out: dict, args: dict, me=None) -> Answer:
    """A verdict: PASS or FAIL, who signed it, when, what failed — or ⊥ with why and the move that lifts it;
    `criterion=` one criterion's."""
    if args.get("criterion"):
        return criterion_verdict(out, args["criterion"])
    failed = out.get("failed_criteria") or []
    if out.get("verdict"):
        return Answer("verdict", failed=len(failed)).line(
            ("verdict", out["verdict"]), ("by", out.get("validator")), ("at", day(out.get("ts"))),
            ("failed", failed and f"failed: {value(failed)}"), ("stale", out.get("stale") and "stale"))
    ref = out.get("refused_report") or {}
    why = ref.get("why_it_is_not_a_verdict")
    return Answer("verdict", failed=0, text=len(value(why)) + len(value(out.get("lift")))).line(
        ("verdict", "⊥"), ("why", f"report refused: {value(why)}" if why else "not validated"),
        ("lift", out.get("lift") and f"lift: {out['lift']}"))


def criterion_verdict(out: dict, name: str) -> Answer:
    """One criterion's verdict: its mark, the check that ran and what it observed."""
    entry = next((p for p in out.get("per_criterion") or () if p.get("criterion") == name), None)
    whole = out.get("criterion_in_full") or {}
    entry = {**(entry or {}), **(whole if isinstance(whole, dict) else {})}
    if not entry:
        return Answer("refusal").line(("outcome", "refused"), ("why", f"no verdict on {name}"))
    probe = entry.get("probe") or {}
    return Answer("criterion verdict", text=len(value(entry.get("evidence"))) + len(value(probe))).line(
        ("criterion", name), ("verdict", glyph(entry.get("verdict"))),
        ("check", value(probe.get("command") if isinstance(probe, dict) else probe))).line(
        ("evidence", entry.get("evidence") and f"evidence: {value(entry['evidence'])}"))


def work(verb: str, out: dict, args: dict, me=None) -> Answer:
    """The system's work, the same move: where it ended in the call, the first line of what it made — a plan's file where
    nothing was built of it."""
    if isinstance(out, list):       # …`decompose`: the parts it made counted, each read by `get_task`; what it left
        said = [f"{r.get('id')} replaces {value(r['replaces'])}" for r in out if r.get("replaces")] + [
            f"{k.replace('_', ' ')}: " + FIELD.join(f"{f} {value(v)}" for f, v in x.items())    # …readers to repoint
            for r in out for k in ("readers_of_dropped", "readers_elsewhere") for x in r.get(k) or ()]
        a = Answer("work", failed=0, say=0, consequence=len(said)).line(
            ("outcome", "accepted"), ("parts", f"parts {sum(1 for r in out if r.get('id'))}"))
        for c in said:
            a.line(("consequence", c))
        return a
    if out.get("writing"):
        return move(verb, out, args, me)
    if out.get("path") and out.get("root_id", "") is None or out.get("yours") and out.get("text"):
        return plan(verb, out, args, me)    # …a plan left to the agent (`yours_to_write`): its text to fill, nothing accepted
    failed = out.get("failed_criteria") or []
    open_n = out.get("open_count", len(out.get("open_findings") or ()))
    parts = out.get("subtasks") if isinstance(out, dict) else out
    a = Answer("work", failed=len(failed), say=0, consequence=len(out.get("ended") or ())).line(
        ("outcome", out.get("landed") and f"landed {out['landed']}" or (out.get("inflight") or out.get("running"))
         and "running" or "accepted"),
        ("verdict", out.get("verdict")), ("failed", failed and f"failed: {value(failed)}"),
        ("review", ("review clean" if not open_n else f"review: open {open_n}")
         if "open_findings" in out or "open_count" in out else None),
        ("parts", parts and f"parts {len(parts)}"))
    for c in out.get("ended") or ():
        a.line(("consequence", c))
    if out.get("draft") and not open_n and verb == "review_decomposition":   # …the caller's own act, answered: it lands
        a.line(("advance", f"advance: {advance(args.get('task_id'), 'answered')}"))
        a.units.update(consequence=1, text=len(str(args.get("task_id"))))
    return a


def plan(verb: str, out: dict, args: dict, me=None) -> Answer:
    """A plan: the one object whose meaning is its whole text — its customer answers for the result. Its handle and
    size, its text whole, then what the go refused and the criteria the person never asked for."""
    if not out.get("text") and not out.get("path"):
        return move(verb, out, args, me)
    text, beyond, n = value(out.get("text")), value(out.get("beyond_the_request")), lambda k: len(v) if isinstance(v := out.get(k), (list, tuple, dict)) else v
    goal = [f"cut from the goal: {e['criterion']}" + (f" · {said}" if (said := unchecked(e)) else "")
            + "\nbefore: " + "\n".join(e["before"]) + "\nafter: " + ("\n".join(e["after"]) or "(removed)")
            + "".join(f"\n«{g['line']}»: {g['said']}" for g in e["gone"]) for e in out.get("goal_cuts") or ()]
    refused = value(out.get("refused_by_the_go"))
    a = Answer("plan", text=len(text) + len(beyond) + len(refused) + sum(map(len, goal))).line(("plan", "plan"), ("path", out.get("path")), ("parts", n("parts") and f"parts {n('parts')}"),
           ("criteria", n("criteria") and f"criteria {n('criteria')}"))
    a.line(("refused_by_the_go", refused and f"refused by the go: {refused}"))
    for cut in goal:
        a.line(("goal_cuts", cut))
    a.line(("how_to_read", not text and out.get("how_to_read")))     # …past what an answer holds: read at its path
    return a.line(("beyond", beyond and f"beyond: {beyond}")).line(("text", text and "text:\n" + text))


# ── a party, a project, the texts ─────────────────────────────────────────────────────────────────────────────────

def party(verb: str, out: dict, args: dict, me=None) -> Answer:
    """Who this connection is and where it stands: its name, the project, the page's link, its next move — and the
    person's lines whole."""
    if out.get("error") or out.get("refused") or out.get("confirm_needed"):
        return move(verb, out, args, me)
    mode = out.get("mode")
    signs = out.get("signs_as")
    a = Answer("party", say=0).line(
        ("you", (out.get("name") or me) and f"you {out.get('name') or me}"),
        ("kind", out.get("kind") and f"kind {out['kind']}"), ("signs_as", signs and f"signs as {value(signs)}"),
        ("how", out.get("how")),
        ("project", out.get("active") and f"project {out['active']}"),
        ("mode", (mode or {}).get("mode") if isinstance(mode, dict) else mode), ("ui", out.get("ui")),
        ("next", out.get("next") and f"next: {value(out['next'])}"))
    a.line(("lift", out.get("lift") and f"lift: {out['lift']}")).line(
        ("projects", out.get("projects") and f"projects: {value(out['projects'])}"))
    a.line(("newer", out.get("newer_gfso") and f"newer gfso: {value(out['newer_gfso'])}"))
    a.line(("advice", out.get("advice") and f"advice: {out['advice']}"))
    a.units["text"] = sum(len(value(out.get(k))) for k in ("lift", "projects", "newer_gfso", "advice", "next"))
    return a


def projects(verb: str, out: dict, args: dict, me=None) -> Answer:
    """The projects of this server: their count, the session's, their names."""
    names = out.get("projects") or []
    return Answer("projects", project=len(names)).line(
        ("projects", f"projects {out.get('total', len(names))}"), ("active", out.get("active") and
                                                                  f"active {out['active']}")).line(
        ("names", ITEM.join(names)))


def agents(verb: str, out: dict, args: dict, me=None) -> Answer:
    """The roster: its count, then each agent with its kind, model and place."""
    rows = out.get("agents") or {}
    a = Answer("agents", agent=len(rows)).line(("agents", f"agents {out.get('total', len(rows))}"),
                                               ("yours", out.get("yours") and f"yours {value(out['yours'])}"))
    for name, r in rows.items():
        a.line(("name", name), ("kind", r.get("kind")), ("model", r.get("model")), ("workdir", r.get("workdir")))
    return a


def usage(verb: str, out: dict, args: dict, me=None) -> Answer:
    """What the project's model calls cost: money, tokens, calls — `detail` by stage."""
    stages = out.get("by_stage") or {}
    tokens = sum(int(out.get(k) or 0) for k in ("input_tokens", "output_tokens", "cache_input_tokens"))
    a = Answer("usage", stage=len(stages) if args.get("detail") else 0).line(
        ("cost", f"${float(out.get('cost_usd') or 0):.2f}"), ("tokens", f"{tokens / 1e6:.1f}M tokens"),
        ("calls", f"{out.get('calls', 0)} calls"))
    for k, r in stages.items() if args.get("detail") else ():
        a.line(("stage", k), ("cost", f"${float(r.get('cost_usd') or 0):.2f}"), ("calls", f"{r.get('calls', 0)} calls"))
    return a


#: the measures of a project's run (§15) said by name
QUALITY = ("q_T", "q_D", "q_V", "q_Dep", "q_Del", "false_fail_share")


def metrics(verb: str, out: dict, args: dict, me=None) -> Answer:
    """The quality vector's values (§15), an alarm where one stands; what each means is `section=means`."""
    vals = [f"{k} {v:.2f}" if isinstance(v, float) else f"{k} {v}" for k in QUALITY if (v := out.get(k)) is not None]
    alarm = [k for k, v in (out.get("alarm") or {}).items() if v]
    return Answer("metrics").line(("metric", FIELD.join(vals)), ("alarm", alarm and f"alarm {value(alarm)}"),
                                  ("calls_person", out.get("calls_person") and "calls the person"))


def text(verb: str, out, args: dict, me=None) -> Answer:
    """A text (the canon, the protocol): its words as they stand."""
    if isinstance(out, dict):
        said = "\n\n".join(value(v) for k, v in out.items() if k not in ("source", "how") and v)
    else:
        said = value(out)
    return Answer("text", text=len(said)).line(("text", said))


# ── collections: a line of counts, then its members in their own type's form ───────────────────────────────────

def graph(verb: str, out: dict, args: dict, me=None) -> Answer:
    """The graph: its nodes in a part's form with what lies beneath each, the Dep edges by their ends."""
    nodes = out.get("nodes") or out.get("tops") or []
    # …the Dep edges alone: a parent edge is its child's `beneath`, said twice, and by keys this form never read (12-10)
    edges = [e for e in out.get("edges") or () if e.get("type", "dependency") == "dependency"]
    a = Answer("graph", node=len(nodes), edge=len(edges)).line(
        ("nodes", f"nodes {len(nodes)}"), ("edges", edges and f"edges {len(edges)}"),
        ("mode", (out.get("mode") or {}).get("mode") if isinstance(out.get("mode"), dict) else out.get("mode")))
    for n in nodes:
        a.line(("part", n.get("id")), ("state", n.get("state")), ("holder", n.get("assignee")),
               ("beneath", n.get("beneath") and f"beneath {n['beneath']}"))
    for e in edges:
        a.line(("dep", f"{e.get('source') or e.get('from')} → {e.get('target') or e.get('to')}"))
    return a


def reports(verb: str, out: dict, args: dict, me=None) -> Answer:
    """The technical reports: counted, each open one with its text."""
    rows = out.get("reports") or []
    a = Answer("reports", report=len(rows), text=sum(len(value(r.get("text"))) for r in rows)).line(
        ("open", f"reports open {out.get('count', len(rows))}"),
        ("resolved", out.get("resolved_count") and f"resolved {out['resolved_count']}"))
    for r in rows:
        a.line(("report", r.get("id")), ("node", r.get("node")), ("by", r.get("actor")), ("text", r.get("text")))
    return a


def flags(verb: str, out, args: dict, me=None) -> Answer:
    """Structural checks: the unmet each with its kind and what it found, the met counted. An empty list is no L2
    verdict."""
    rows = out if isinstance(out, list) else out.get("holes") or []
    unmet = [r for r in rows if r.get("verdict", "unmet") == "unmet"]
    a = Answer("flags", flag=len(unmet), text=sum(len(value(r.get("details") or r.get("why"))) for r in unmet)).line(
        ("count", f"{'checks' if isinstance(out, list) else 'holes'} {len(rows)}"),
        ("unmet", isinstance(out, list) and f"unmet {len(unmet)}"))
    said: set = set()
    for r in unmet:
        a.line(("flag", r.get("check") or r.get("kind") or r.get("node")), ("node", r.get("task_id") or r.get("node")),
               ("details", once(value(r.get("details") or r.get("why") or r.get("hole")), said)))
    return a


def once(text: str, said: set) -> str:
    """`text` without a clause (` — `, `; `) an earlier line of the answer said already: a rule repeated per row is
    said once."""
    kept = []
    for clause in text.replace("; ", " — ").split(" — "):
        if len(clause) < 40 or clause not in said:
            kept.append(clause)
            said.add(clause)
    return " — ".join(kept)


def moves(verb: str, out: dict, args: dict, me=None) -> Answer:
    """The moves on a node, each in a move's form: the signals and verbs open to whom, each one withheld refused with
    what refuses it."""
    by = out.get("performed_by") or {}
    withheld = out.get("withheld") or {}
    a = Answer("moves", text=sum(len(value(w)) for w in withheld.values())).line(
        ("state", out.get("state")), ("signals", ITEM.join(f"{s} {by.get(s, '')}".strip() for s in out.get("actions")
                                                           or ())))
    a.line(("verbs", out.get("moves") and "verbs " + ITEM.join(out["moves"])))
    for s, why in withheld.items():
        a.line(("signal", s), ("outcome", "refused"), ("why", value(why)))
    return a


def probes(verb: str, out: dict, args: dict, me=None) -> Answer:
    """The checks a node pins, each with the command it runs and the inputs it reads, to run by hand."""
    rows = out.get("probes") or []
    a = Answer("checks", check=len(rows)).line(("note", out.get("note")))
    for p in rows:
        a.line(("check", p.get("id") or p.get("probe")), ("command", p.get("command")),
               ("inputs", value(p.get("inputs") or p.get("files"))))
    return a


#: what a node's contract drifted by since it was authored (`claim_drift`), each said where it is not empty
DRIFT = ("added", "dropped", "reworded", "procedure_changed", "risks_added", "risks_dropped", "scope_added",
         "reworded_after_refutation", "checks_no_longer_run")


def _named(x) -> str:
    """An item of a drift by what names it: a criterion's or a node's name, never its record (`section=<kind>` reads it)."""
    return str(x.get("criterion") or x.get("node") or word(x)) if isinstance(x, dict) else word(x)


def drift(verb: str, out: dict, args: dict, me=None) -> Answer:
    """What of a node's contract moved since it was authored: each kind not empty, counted, up to `NAMED` of its items by
    name — a root's checks no longer run at any depth, said as records, were 282,649 characters (12-10)."""
    kinds = [(k, out[k]) for k in DRIFT if out.get(k)]
    said = [(k, f"{k.replace('_', ' ')} {len(v)}: " + ITEM.join(map(_named, v[:NAMED]))
             + (f"{ITEM}{len(v) - NAMED} more" if len(v) > NAMED else "")) for k, v in kinds]
    return Answer("drift", item=sum(min(len(v), NAMED) for _, v in kinds)).line(
        ("versions", f"versions {out.get('versions')}"), ("narrowed", out.get("narrowed") and "narrowed"), *said)


# ── the frontier, as its reader reads it first ────────────────────────────────────────────────────────────────

def _grouped(d: Digest, steps, whose: bool = False) -> list:
    """Steps by their move, each move once over the ids it is owed on — `whose`: written with whose it is; a move that
    is the person's with what every reader is told of it (`frontier.persons`)."""
    groups = defaultdict(list)
    for s in steps:
        groups[(f"{s.get('performed_by')}'s {move_of(s)}" if whose else move_of(s), by(s))].append(d.rel(on(s)))
    d.quoted += sum(len(siblings(ids)) for ids in groups.values())
    return [[("move", f"{m} {len(ids)}: {siblings(ids)}" + (f"{FIELD}{F.persons(p)}" if p else ""))]
            for (m, p), ids in groups.items()]


def _held_groups(d: Digest) -> list:
    """The reader's held acts by what they await — a review, answers to its findings, nothing —, each group once with
    its kinds counted, its earliest bound and the move that advances it (`advance`), said once."""
    by = defaultdict(list)
    for s in d.held:
        # …by the step's own lifts, for what it awaits may be another's to give
        lifts = {k: {**v, "root_id" if "root_id" in v else "task_id": "<id>"} for k, v in (s.get("lifts") or {}).items()}
        by[advance("<id>", s.get("awaits") or "review", lifts)].append(s)
    rows = []
    for how, ss in by.items():
        until = min((s["until"] for s in ss if s.get("until")), default=None)
        kinds = Counter(str(s.get("held")) for s in ss)
        aw = (ss[0].get("awaits") or "review").split()[0]
        rows.append([("held", "held"), ("kind", ", ".join(k if len(kinds) == 1 else f"{k} {n}" for k, n in kinds.items())),
                     ("awaits", f"{awaiting(aw)} {len(ss)}"),
                     ("until", until and f"first until {day(until)}"),
                     ("ids", ids := siblings(d.rel(s["task_id"]) for s in ss)), ("advance", f"advance: {how}")])
        d.quoted += len(ids)
    return rows


def _counts(d: Digest) -> list:
    o, flagged = d.out, sum(bool(s.get("flags")) for s in d.steps + d.offers)
    return [("counts", FIELD.join(f"{k} {n}" for k, n in (
        ("your moves", sum(bool(s.get("mine")) and not by(s) for s in d.steps) + len(d.held)),
        ("the person's", sum(bool(by(s)) for s in d.steps)),
        ("theirs", sum(not s.get("mine") and not by(s) for s in d.steps)),
        ("refuted", len(o.get("refuted_passes") or ())), ("flags", flagged), ("others", len(d.others))) if n)
        or "no move of yours")]


def frontier(verb: str, out: dict, args: dict, me=None) -> Answer:
    """The frontier as its reader reads it first (`docs/door_answers.md`, frontier): a line of counts; each move of his
    once over the ids it is owed on; the moves of others on his own work by whose; his held acts by kind, what each awaits
    and the move that advances them; the rest counted — each section by `next_steps(section=<name>)`."""
    d = Digest(out, args.get("root_id"), me)
    mine = [s for s in d.steps if s.get("mine") and not by(s)]
    theirs = [s for s in d.steps if not s.get("mine") and not by(s)]
    # …the ids it names counted as quoted, as the data they are: a taken whole's move is its part's, by the part's id
    a = Answer("frontier", node=len(d.steps) + len(d.held))
    a.line(*_counts(d), ("base", d.base != ROOT_ID and f"under {d.base}"))
    a.line(("status", "complete" if out.get("complete") else out.get("stuck") and
            f"stuck · {value(out.get('directive'))}"))
    a.line(("plans", out.get("plans") and "plans · " + FIELD.join(f"{k} {value(v)}" for k, v in out["plans"].items())))
    run = out.get("run") or {}
    a.line(("run", run.get("state") not in (None, "running") and f"run {'waits for Start' if run.get('hold') else run['state']}"),
           ("gate", out.get("l2_gate") is False and "plan review off"))
    for ln in _grouped(d, mine):
        a.line(*ln)
    for ln in _grouped(d, [s for s in d.steps if by(s)]):
        a.line(*ln)
    for ln in _grouped(d, theirs, whose=True):
        a.line(*ln)
    for ln in _held_groups(d):
        a.line(*ln)
    also = FIELD.join(f"{k} {n}" for k, n in (
        ("taken", len(out.get("taken") or ())), ("offered", len(d.offers)), ("waiting", len(out.get("waiting") or ())),
        ("lapsed", len(out.get("lapsed") or ())), ("in flight", len(out.get("in_flight") or ()))) if n)
    a.line(("also", also and f"also: {also}"))
    a.units["text"] = d.quoted
    return a


def frontier_section(out: dict, root_id, reader, section: str) -> Answer:
    """One section of the frontier (`SECTIONS`), a line an entry."""
    if section not in SECTIONS:
        return Answer("refusal").line(("outcome", "refused"), ("why", f"no section {section}: {', '.join(SECTIONS)}"))
    d = Digest(out, root_id, reader)
    lines = [ln for ln in d.section(section) if ln.strip()]
    a = Answer("frontier section", entry=d.entries, text=d.quoted)
    for ln in lines:
        a.line(("section", ln))
    return a


# ── each verb by the type of what it answers about ────────────────────────────────────────────────────────────────

#: the moves: one form, whatever the verb (§11–12: a move is a signal with its payload)
MOVES = ("signal", "create_task", "edit_criteria", "edit_scope", "edit_accepted_risks", "revise", "reassign", "reopen",
         "add_dependency", "remove_dependency", "map_criterion", "set_checker", "resolve_report", "tech_report",
         "start_project", "stop_project", "register_agent", "unregister_agent", "set_mode", "record_verdict",
         "dispute_finding", "delete_project")
#: per verb, the form of its type it answers by (`docs/door_answers.md` names each verb's type)
FORMS = {**dict.fromkeys(MOVES, move), **dict.fromkeys(("review_decomposition", "critique", "validate_result",
                                                         "auto_decompose", "decompose"), work),
         "plan": plan, "refine_plan": plan, "get_task": node, "project": node, "claim_drift": drift,
         "probe_inputs": probes, "get_review": review, "get_verdict": verdict, "use_project": party, "act_as": party,
         "list_projects": projects, "list_agents": agents, "usage": usage, "metrics": metrics, "canon": text,
         "protocol": text, "next_steps": frontier, "get_graph": graph, "tech_reports": reports, "get_checks": flags,
         "list_holes": flags, "available_actions": moves}


def _section(verb: str, out, args: dict, section: str, me) -> Answer:
    """A part opened by its own call: a node's (`node_section`), the frontier's, a review's findings, or a record's part
    by its path (`text.record_section`)."""
    if verb == "get_task":
        return node_section(out, section)
    if verb == "next_steps":
        return frontier_section(out, args.get("root_id"), me, section)
    if verb == "get_review" and section == "findings":
        return findings(out)
    return Answer("record section").line(("section", record_section(verb, out, section, args)))


def _refused(out) -> bool:
    return isinstance(out, dict) and bool(out.get("error") or out.get("refused") or out.get("held") is True
                                          or out.get("undecided"))


def answer(verb: str, out, args: dict | None = None, section: str = "", me=None, whole: bool = False) -> Answer:
    """`out`, a verb's answer, in the form of its type — `section` the part a call opened, `whole` a record's parts
    listed (`get_review`); a refusal, an act held and a move not recorded in theirs, whatever the verb."""
    args, form = args or {}, FORMS[verb]      # …a verb the regulation gives no form has no answer, refused or not
    if whole and verb in ASKED and isinstance(out, dict) and not _refused(out):
        a = Answer("record section").line(("section", sections_listed(verb, out, args)))
    else:
        a = (move(verb, out, args, me) if _refused(out) else _section(verb, out, args, section, me) if section
             else form(verb, out, args, me))
    return _for_the_person(a.line(("none", not a.lines and "none")), out if isinstance(out, dict) else {})


def _waits(out: dict) -> str:
    """What waits: for Start, while a server's start holds the project — a move's or a node's own field, a frontier's run —,
    or a node for its round's next try."""
    run = out.get("run")
    start = out.get("waits_for_start") or isinstance(run, dict) and run.get("hold") and run.get("why")
    return " ".join(value(w) for w in (out.get("waits_for_retry"), start) if w)


def _for_the_person(a: Answer, out: dict) -> Answer:
    """The person's lines (`say`) first and a chat client's `news` last, whole, on every answer that carries them —
    data for the person, his to read, the agent's to tell (the protocol); what its run needs of its customer rides any
    answer of a chat client, since nothing wakes it; and what waits for Start while a server's start holds the project
    (`tools_llm._held_said`). A chat's ACCEPT with no place of work is its consequence instead."""
    say, news, waits = value(out.get("say")), value(out.get("news")), _waits(out)
    if say and not say.startswith(NO_START):
        a.lines.insert(0, [("say", f"say: {say}")])
    a.line(("waits", waits))
    a.line(("news", news and f"news: {news}"))
    a.units["say"] = a.units.get("say", 0) + len(say) + len(news) + len(waits)
    return a


def answer_text(verb: str, out, args: dict | None = None, whole: bool = False, section: str = "") -> str:
    """`out`, a verb's answer, as the agent reads it: a text as it is; anything else in the form of its type
    (`answer`), as the caller reads it."""
    return out if isinstance(out, str) else answer(verb, out, args or {}, section, caller_id(), whole).text()
