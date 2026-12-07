"""The frontier as an agent reads it: a text digest rendered from the steps' fields, at the agent's door only.

`next_steps` answered an agent with its JSON: 66 KB for the development graph's opening read, where the handoff that
read replaces was 12 KB (2026-12-02). The page and every programmatic client keep the JSON. This is a projection
computed at the read, never a second record (§15.1), and it narrows nothing (§16.1–16.2): each step stands on its own
line with its action, id, name and criteria; a directive part the engine said by one of its templates (`frontier.SAYS`,
read off the variables it was said with, never off its text) is stated once and marked on the step, only where every
variable it takes stands in the line; any other text verbatim, save a list said by `frontier.listed` (a review's
findings, a plan's holes), named by its count and the call that lists it; what is counted rather than listed — offers,
waits, a flag repeated over steps — is named with the one call that lists it, and the move it leaves with whose it is.
Its size follows the steps, never the waits or what a step's review found: waits on producers are counted per party
whose move their retraction is, any other wait grouped by its kind and what it waits on, a kind past `LISTED` counted
per direction; a flag is said once over the ids it stands on, and a structure it does not know is named with its size
and the door that answers it whole."""
from __future__ import annotations

from collections import Counter, defaultdict

from gfso import tools as T
from gfso.config import ROOT_ID
from gfso.engine import frontier as F
from gfso.mcp.text import (counted as _counted, empty, inline, lines_of, prose as _prose, said_counted as _text,
                           with_counts as _listing)

#: the templates a step is marked by, and the step's field each variable the line already carries stands in
MARKS = {"EXECUTE_LEAF": "X", "CARRY_ON": "C", "TAKE_SPLIT": "T", "TAKE_LEAF": "L", "NOT_YOURS_HUMAN": "N",
         "NOT_YOURS_MACHINE": "M", "HELD_BY_MODE": "H", "MADE_FOR_HIM": "P", "CLOSE_GAPS": "G", "UNDECIDED_NOTE": "U",
         "HELD_ON": "R", "KEPT": "K", "REVIEW_UNANSWERED": "A", "REVIEW_UNREAD": "V", "LANDS_SENT": "D",
         "LANDS_KEPT": "E", "UNTIL": "W", "CHECK_PLAN": "Q"}
_NODE = {"id": "task_id", "name": "name", "criteria": "criteria"}
_ID = {"id": "task_id"}
STANDS = {"EXECUTE_LEAF": _NODE, "CARRY_ON": _NODE, "TAKE_SPLIT": _NODE, "TAKE_LEAF": _NODE, "CLOSE_GAPS": _NODE,
          "CHECK_PLAN": _NODE, "HELD_ON": {"id": "task_id", "kind": "held"}, "UNTIL": {},
          "NOT_YOURS_HUMAN": {"holder": "assignee"}, "NOT_YOURS_MACHINE": {"holder": "assignee"},
          "HELD_BY_MODE": {"held": "performed_by"}, "MADE_FOR_HIM": {"held": "performed_by"},
          **dict.fromkeys(("UNDECIDED_NOTE", "KEPT", "REVIEW_UNANSWERED", "REVIEW_UNREAD", "LANDS_SENT", "LANDS_KEPT"),
                          _ID)}
#: a template's variable said in capitals of the field it stands in
CAPITALS = {("HELD_ON", "kind")}
#: a step's fields the line says (or the legend, or `get_task`); any other field is printed as it stands
STEP_SAID = {"complete", "task_id", "name", "state", "action", "assignee", "unmet_checks", "flags", "signed_by", "role",
             "criteria", "directive", "parallel_ok", "performed_by", "mine", "lifts"}
#: the answer's keys the sections below render; any other is printed as it stands
ANSWER_SAID = {"complete", "steps", "waiting", "refuted_passes", "refuted_passes_note", "say", "taken"}
#: what a taken node's statement may add to the read, its cut said with where the whole is read
STATEMENT = 2000
#: what an unknown structure is printed within; past it, named with the door that answers it whole
SHOWN = 240
WHOLE = "POST /api/run/next_steps answers it whole"
CALLS = ("one call away: a node's contract, state, assignee, deadline — get_task(<id>); a flag's text — "
         "get_checks(<id>); a verdict — get_verdict(<id>); the Dep edges at a node, producer → consumer, passed or not — "
         "get_graph(<id>, deps=true); every plan hole — list_holes; the offers and the waits of a direction — "
         f"next_steps(root_id=<its id>); a structure named by its size, <…, N B> — {WHOLE}")
#: how long a party's waiting nodes, or a kind's waits, are listed; past it, counted per direction, each by its own read
LISTED = 1024
#: a step's field that is a list `frontier.listed` says, and the call that lists it
LISTS = {"open_findings": "get_review('{}')"}


def _js(v) -> str:
    return v if isinstance(v, str) else inline(v)


def _shown(k, v, sep=": ") -> str:
    """A key the digest does not render, as it stands — or, past `SHOWN`, its shape and the door that answers it."""
    said = _js(v)
    if len(said) <= SHOWN:
        return f"{k}{sep}{said}"
    n = f"{len(v)} entries, " if isinstance(v, (dict, list, tuple)) else ""
    return f"{k}{sep}<{type(v).__name__}, {n}{len(said.encode())} B>"


def _opens(w):
    """The variables a wait on producers was opened with, where its words are no more than the engine's own — else None."""
    parts = o.parts if isinstance(o := w.get("opens_with"), F.Said) else ()
    return parts[0][1] if parts and parts[0][0] == "DEP_WAIT_OPENS" and parts[0][1]["_plain"] else None


def _run(said: str) -> list[str]:
    return [said.strip().removeprefix("| ")] if said.strip() else []


def _siblings(ids) -> str:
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


#: the templates that head a held act's directive — what is held, said by the line's kind
HELD_HEADS = ("HELD_ON", "KEPT")


def _held_state(s) -> str:
    """What step `s`'s held act awaits and how it is lifted: its directive past its head, in the words it was said by
    (`tools._held_step`) — its calls as they stand, `draft=true` with them, its bound kept — the node written `<id>`
    and the list it carries named by its read, so acts awaiting the same move read as one line."""
    node, d = str(s["task_id"]), s.get("directive")
    parts = d.parts if isinstance(d, F.Said) and d.parts else ((None, str(d or "")),)
    listed = f"<its list: get_review('{node}')>"
    text = "".join(F.SAYS[n].format(**{**v, **({"listed": listed} if "_listed" in v else {})}) if n else v
                   for n, v in parts if n not in HELD_HEADS)
    return text.replace(f"'{node}'", "'<id>'").strip()


#: the templates a step on the reader's own node is said by where the mode makes its move without him
HIS_HELD = ("HELD_BY_MODE", "MADE_FOR_HIM")


def _his(s, blocking: set, reader) -> bool:
    """A step the reader reads whole: his (`mine`); one on his own node the mode moves for him; or another's that his
    own work waits on — a step on a node he holds (its issuer's verdict on his delivery), or on a producer a node of his
    waits for (`blocking`): what blocks him, surfaced (§12.13 — whose move it is stays the holder's)."""
    d = s.get("directive")
    return (bool(s.get("mine")) or any(n in HIS_HELD for n, _ in (d.parts if isinstance(d, F.Said) else ()))
            or reader is not None and str(s.get("assignee")) == str(reader) or str(s.get("task_id")) in blocking)


class _Digest:
    """One answer of `next_steps` rendered: ids relative to `base`, each section from its own fields."""

    #: the reader's own held acts counted by kind (`render`), each read by its review
    counts_held = True

    def __init__(self, out: dict, root_id, reader, taken_said=True):
        self.out, self.used, self.base, self.reader = out, {}, str(root_id or ROOT_ID), reader
        self.taken_said = taken_said
        # …the taken nodes whose statements this session was said already: their criteria stand there, not on each step
        self.told = {str(n["task_id"]) for n in out.get("taken") or ()
                     if taken_said is not True and n["task_id"] not in taken_said}
        self.flagged = defaultdict(list)    # …the steps a flag stands on, by its kinds
        self.runs: dict = {}                # …a directive's prose said on a step already, by the step it was said on
        steps = out.get("steps") or ()
        # …another party's step is no move of the reader's: counted per holder, each holder's read names them
        # …what the reader's own waiting nodes wait on, once for the read (the waits are the read's root's)
        blocking = {str(p) for w in out.get("waiting") or () if str(w.get("assignee")) == str(reader)
                    for p in w.get("waits_on") or ()}
        his = [s for s in steps if _his(s, blocking, reader)]
        self.others = [s for s in steps if s not in his]
        self.offers = [s for s in his if T.is_offer(s)]
        self.steps = [s for s in his if not T.is_offer(s)]
        # …an act of the reader's own held for its review: counted per kind, each said by its review (the dev graph's
        # 37 of 52 own steps, 12 KB of a read, 2026-12-07)
        self.held = [s for s in self.steps if s.get("held") and s.get("mine") and self.counts_held]
        self.steps = [s for s in self.steps if s not in self.held]
        # …one holder of every step, none the reader's: said once over them
        whose = {(s.get("mine"), s.get("performed_by")) for s in self.steps}
        self.theirs = next(iter(whose))[1] if len(whose) == 1 and not next(iter(whose))[0] else None

    def rel(self, i, under=None) -> str:
        """`i` under `under` (the base by default) without it; any other id whole."""
        i, b = str(i), under or self.base
        return "." if i == b else i[len(b) + 1:] if i.startswith(b + ".") else i

    def said(self, s, name, v) -> "tuple[str, list[str]] | None":
        """One part of a step's directive, from the variables it was said with: a mark's own variables or a flag's
        kinds, and the mark it gives — or None where a variable does not stand in the line: prose (`_prose`)."""
        if name == "DEADLINE_FLAG" and v["flags"] == s.get("flags"):
            self.flagged[", ".join(k + (f"×{n}" if n > 1 else "") for k, n in Counter(v["_kinds"]).items())].append(
                self.rel(s["task_id"]))
            return "", []
        stands = STANDS.get(name)
        if stands is not None and all(v[k] == (str(s.get(f)).upper() if (name, k) in CAPITALS else s.get(f))
                                      for k, f in stands.items() if k in v):
            self.used[name] = MARKS[name]
            shown = {k: x for k, x in _listing(v, s["task_id"]).items() if k not in stands and not k.startswith("_")}
            if name == "CARRY_ON":
                shown["parts"] = ", ".join(self.rel(p, v["id"]) for p in v["_parts"]) + (" …" if v["_more"] else "")
            if name == "TAKE_SPLIT" and v["parts"] == F.PARTS_TAKEN:
                del shown["parts"]
            return MARKS[name], [f"{k} {_js(x).strip()}" for k, x in shown.items()]
        return None

    def once(self, s, run: str) -> list[str]:
        """A run of a step's directive, each of its parts said once a node: one past `SHOWN` said on an earlier step of
        the same node is named by that step (two steps on one node said its plan holes' paragraph twice, 2026-12-07)."""
        here = (s["task_id"], s.get("action"))
        parts = [p if len(p) <= SHOWN or (on := self.runs.setdefault((here[0], p), here)) == here
                 else f"= as said on its {on[1]} step" for p in "".join(_run(run)).split(" | ")]
        return [" | ".join(parts)] if any(parts) else []

    def step(self, s) -> str:
        """A step's line: its action, the templates its directive was said by, id, name, criteria, whose, and what
        its directive adds."""
        d = s.get("directive") or ""
        mark, tail, run, verbatim = "", [], "", ""
        parts = (d.parts if isinstance(d, F.Said) else ()) or ((None, d),)
        counted = [v["_listed"] for name, v in parts if name and "_listed" in v]     # …a field they count: said there
        for name, v in parts:
            verbatim += v if name is None else ""
            if name is not None and (got := self.said(s, name, v)) is not None:
                mark, tail, run = mark + got[0], tail + self.once(s, run) + got[1], ""
            else:                           # …prose runs on as the directive says it, a mark between its runs
                run += _prose(name, v)
        tail += self.once(s, run)
        if (unmet := s.get("unmet_checks")) and not all(u in verbatim for u in unmet) and list(unmet) not in counted:
            tail.append(f"unmet {_js(unmet)}")
        tail += [f"{k}={_counted(v, LISTS[k].format(s['task_id']), s['task_id'])}" if k in LISTS and v else _shown(k, v, "=")
                 for k, v in s.items() if k not in STEP_SAID and not empty(v) and not (k in LISTS and v in counted)]
        who = "" if s.get("mine") or s.get("performed_by") == self.theirs else f" [{s.get('performed_by')}'s]"
        if s.get("signed_by") and s.get("signed_by") != s.get("performed_by"):
            who += f" signs as {s['signed_by']}"
        return (f"{s.get('action')}{f'[{mark}]' if mark else ''}{' ∥' if s.get('parallel_ok') else ''} "
                f"{self.rel(s['task_id'])}  {s.get('name')}"
                f"{'  ' + ', '.join(c) if (c := s.get('criteria')) and str(s['task_id']) not in self.told else ''}{who}"
                + (" — " + " | ".join(tail) if tail else ""))

    def theirs_counted(self) -> list[str]:
        """Other parties' steps by their holders' counts, and the read that lists each holder's."""
        if not self.others:
            return []
        by = Counter(str(s.get("performed_by")) for s in self.others)
        return [f"\n# others' steps ({len(self.others)}), no move of yours: "
                + ", ".join(f"{h} {n}" for h, n in by.items()) + " — a holder's listed by next_steps(actor=<holder>)"]

    def offered(self) -> list[str]:
        """Offers under what each is told (its holder, its directive — the same words for every offer of one holder),
        counted by direction; a direction with one offer names it."""
        by = defaultdict(lambda: defaultdict(list))
        for s in self.offers:
            r = self.rel(s["task_id"])
            by[(s.get("performed_by"), s.get("directive"), bool(s.get("optional")))][r.split(".")[0]].append(
                (r, s.get("name")))
        out = []
        for (holder, directive, optional), dirs in by.items():
            out.append(f"\n# offers ({sum(map(len, dirs.values()))}), {holder}'s{', optional' if optional else ''}: "
                       f"{directive}")
            out += [f"{rows[0][0]}  {rows[0][1]}" if len(rows) == 1 else f"{d} ({len(rows)})" for d, rows in dirs.items()]
        return out

    def waited(self) -> list[str]:
        """Waits on producers counted per party whose move their retraction is, with that move named: the section
        grows with those parties, not with the waits or their producers; any other wait by its kind (`_kind`)."""
        waits = self.out.get("waiting") or []
        if not waits:
            return []
        dep = [w for w in waits if w.get("kind") == "dependency" and w.get("why") == F.DEP_WAIT_WHY and _opens(w)]
        # …per issuer: waits, producers, edges, edges of their own, the waiting nodes (↑: on a whole's edge)
        by = defaultdict(lambda: [0, set(), 0, 0, []])
        for w in dep:
            v, on = _opens(w), [str(p) for p in w.get("waits_on") or ()]
            c = by[v["_issuer"]]
            own = sum(p in v["_free"] for p in on)
            c[0], c[2], c[3] = c[0] + 1, c[2] + len(on), c[3] + own
            c[1].update(on)
            c[4].append(str(w["task_id"]) + ("↑" if own < len(on) else ""))
        other = defaultdict(list)
        for w in waits:
            if w not in dep:
                other[w.get("kind")].append(w)
        out = [f"\n# waiting ({len(waits)})" + (
            f"; a wait's own parts written under its id; waits alike counted, their ids under them; a kind of several past "
            f"{LISTED} B counted per direction, a direction's listed by next_steps(root_id=<its id>)" if other else "")]
        if dep:
            drop = F.SAYS["DEP_WAIT_DROP"].format(p="<producer>", t="<consumer>")
            out += [f"{len(dep)} on producers not passed, because {F.DEP_WAIT_WHY}; each opens as they pass, or as {drop} "
                    "— on an edge of the consumer's own; an edge it takes from its whole is retracted on the whole's. "
                    "<n> wait on <producers> over <edges>, <own> their own — whose retraction; under it the waiting "
                    f"nodes, ↑ where one waits on its whole's edge — past {LISTED} B counted per direction, a "
                    "direction's listed by next_steps(root_id=<its id>)"]
            for who, (n, ps, e, own, ids) in sorted(by.items()):
                out += [f"{n} wait on {len(ps)} over {e}, {own} their own — {who}'s"
                        + (" (yours)" if who == self.reader else "")] + self._listed(ids)
        return out + [ln for kind, ws in other.items() for ln in self._kind(kind, ws)]

    def _kind(self, kind, waits) -> list[str]:
        """Waits of one kind no producer's PASS ends — a whole on children that may never pass, a plan, a check
        running — each with its own why and its own way out: one alone as it stands, waits alike (on one thing, for one
        why, opened by one move) once over their ids; a kind of several such past `LISTED` counted per direction, so a
        direction's read ends at one."""
        alike = defaultdict(list)
        for w in waits:
            alike[(tuple(map(str, w.get("waits_on") or ())), _text(w.get("why")), _text(w.get("opens_with")))].append(w)
        lines = []
        for (on, why, opens), ws in alike.items():
            if len(ws) == 1:
                t = ws[0]["task_id"]
                lines.append(f"{self.rel(t)} [{kind}] ← {', '.join(self.rel(p, self._under(p, t)) for p in on)}: {why}"
                             f" — opens with: {opens}")
            else:
                lines += [f"{len(ws)} [{kind}] ← {', '.join(map(self.rel, on))}: {why} — opens with: {opens}"
                          ] + self._listed([str(w["task_id"]) for w in ws])
        if len(alike) == 1 or len("\n".join(lines).encode()) <= LISTED:      # …one move opens them all: said once
            return lines
        return [f"{len(waits)} [{kind}]"] + [
            "  " + self._directions(part) for part in self._apart([str(w["task_id"]) for w in waits]) if part]

    def _listed(self, ids) -> list[str]:
        """Waiting nodes by id, what they share said once — those under the base and those outside it apart, each past
        `LISTED` counted per direction: under the base by the base's child a node is under, outside by its ancestor as
        deep as the base; a direction of one named. The frontier's waits are the whole graph's, so a direction's read
        lists the waits under it within its own bound, whatever waits outside it."""
        return ["  " + self._within(part) for part in self._apart(ids) if part]

    def _apart(self, ids) -> tuple[list, list]:
        """`ids` under the base, and those outside it."""
        inner = [i for i in ids if (i.rstrip("↑") + ".").startswith(self.base + ".")]
        return inner, [i for i in ids if i not in inner]

    def _within(self, ids) -> str:
        said = _siblings([self.rel(i) for i in ids])
        return said if len(said.encode()) <= LISTED else self._directions(ids)

    def _directions(self, ids) -> str:
        """`ids` counted under the base by the base's child a node is under, outside by its ancestor as deep as the
        base; a direction of one named."""
        depth, dirs = self.base.count(".") + 1, defaultdict(list)
        for i in ids:
            node = i.rstrip("↑")
            d = (self.base + "." + node[len(self.base) + 1:].split(".")[0] if node.startswith(self.base + ".")
                 else ".".join(node.split(".")[:depth]))
            dirs[d].append(i)
        return "by direction, each listed by next_steps(root_id=<its id>): " + ", ".join(
            f"{self.rel(d)} ({len(rs)})" if len(rs) > 1 else self.rel(rs[0]) for d, rs in dirs.items())

    def taken(self) -> list[str]:
        """The statement of every node the reader holds taken — what his work answers to (Inv-1) — each within
        `STATEMENT`, its cut said with the call that reads it whole."""
        nodes = self.out.get("taken") or []
        whole = [n for n in nodes if self.taken_said is True or n["task_id"] in self.taken_said]
        told = [n for n in nodes if n not in whole]
        out = [f"\n# taken ({len(told)}): {_siblings(self.rel(n['task_id']) for n in told)} — their statements, their "
               f"criteria with them, were said on this connection; next_steps(whole=true) says them again, get_task(<id>) one"] if told else []
        if not whole:
            return out
        out += [f"\n# taken ({len(whole)}): the statement of each node you hold taken — <id>  <name>: <description>, "
                f"then a line per criterion, · <criterion>: <its text> ⟵ <the person's words on it>; a line of a text "
                f"that begins with # or \\ is written with one \\ more"]
        for n in whole:
            said = "\n".join([lines_of(f"{self.rel(n['task_id'])}  {n.get('name')}: {n.get('description') or ''}"
                                    .rstrip(": "))] + [
                "· " + lines_of(f"{c['name']}: {c.get('description') or ''}"
                             + (f" ⟵ {c['asked']}" if c.get("asked") else "")).replace("\n", " ⏎ ")
                for c in n.get("criteria") or ()])
            if len(said) > STATEMENT:
                cut = lambda k: f" … cut at {k} of {len(said)} chars: the whole by get_task('{n['task_id']}')"
                keep = STATEMENT - len(cut(STATEMENT))
                said = said[:keep] + cut(keep)
            out.append(said)
        return out

    def flags(self) -> list[str]:
        """A flag said once over the steps it stands on, by its kinds."""
        if not self.flagged:
            return []
        return [f"\n# flags ({sum(map(len, self.flagged.values()))} steps; their text: get_checks(<id>)): each such "
                f"step's directive ends with{F.SAYS['DEADLINE_FLAG']}"] + [
            f"{k}: {_siblings(ids)}" for k, ids in self.flagged.items()]

    def _under(self, i, waiter) -> str:
        """What a wait's subject is written under: the waiting node where it is its own part, else the base."""
        return waiter if str(i).startswith(str(waiter) + ".") else self.base

    def render(self) -> str:
        """The digest: the head, the legend of the templates used, the calls one step away, then each section."""
        o = self.out
        head = ([f"say: {o['say']}"] if "say" in o else []) + [
            f"next_steps complete={_js(o.get('complete'))} · ids under {self.base}. are written without it, "
            f"'.' is {self.base}, any other id whole"]
        head += [_shown(k, v) for k, v in o.items() if k not in ANSWER_SAID and not (k == "offers" and v == T.OFFERS_SAID)]
        body = []
        if self.steps:
            body = [f"\n# steps ({len(self.steps)}): <action>[its directive's templates, in order] ∥=parallel_ok <id>  "
                    f"<name>  <criteria> "
                    + (f"— every one {self.theirs}'s, none yours" if self.theirs else "[whose, when not yours]")
                    + " — what its directive adds"] + [
                self.step(s) for s in self.steps]
        if self.held:
            kinds = defaultdict(list)
            for s in self.held:
                kinds[(_held_state(s), s["held"])].append(self.rel(s["task_id"]))
            body += [f"\n# held acts of yours ({len(self.held)}), by what each awaits and its kind — get_review(<id>) "
                     f"reads one, its findings and how it is lifted"] + [
                f"{state}, {kind} ({len(ids)}): {_siblings(ids)}" for (state, kind), ids in kinds.items()]
        if o.get("refuted_passes"):
            body += [f"\n# refuted PASS ({len(o['refuted_passes'])}): "
                     + ", ".join(self.rel(r) for r in o["refuted_passes"]), o.get("refuted_passes_note") or ""]
        body += self.taken() + self.flags() + self.offered() + self.theirs_counted() + self.waited()
        legend = [f"[{mark}] says: {F.SAYS[m]}"
                  + (" ({parts} written under the step's id)" if m == "CARRY_ON" else "")
                  for m, mark in self.used.items()]
        return "\n".join(head + legend + [CALLS] + body) + "\n"


def frontier_digest(out, root_id=None, reader=None, taken_said=True):
    """`next_steps`'s answer as the digest `reader` (the party it was read as, `mine`'s) reads; anything not a frontier
    (a refusal) as it is. `taken_said`: the taken nodes whose statements are said whole — every one (True), or the ids
    the session has not been said yet (`server._an_opening`) —, any other counted with the calls that say them."""
    if not isinstance(out, dict) or T.is_refusal(out):
        return out
    return _Digest(out, root_id, reader, taken_said).render()
