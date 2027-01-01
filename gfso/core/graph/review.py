"""The Level-2 review record, and the KEY a finding is named by.

The key is the string a caller passes to `dispute_finding`, and it was built in three independent
places that had to agree byte for byte: the execution gate, the verb that accepts a dispute, and
the delta baseline the next review compares against. Three spellings of one name is three chances
for a dispute to be refused as "not an open finding" while the gate holds the node shut on exactly
that finding (register 2026-08-22, finding 4).

The three kinds of finding — a criterion the children do not carry, a conflict between children,
an obligation of the node's own goal that none of its criteria decides — are all named here.
"""
from __future__ import annotations

import hashlib
import re
import json
import re
from collections import Counter

from gfso.config import SYSTEM
from gfso.core.graph.projection import probe_view
from gfso.core.types import CriticVerdict, register_of


#: the setting a node's session fit is kept under, its id appended (`Engine.record_session_fit`)
SESSION_FIT = "session_fit:"

#: what an undecided obligation's key opens with, its text after it
UNDECIDED = "undecided: "


def undecided_key(g: dict) -> str:
    """The key an undecided obligation of the node's own goal is named by (`dispute_finding` takes it): with the
    sentence of the person it is stated by, so an answer to one saying answers no repetition of it. One carried from
    a record older than the sentences, or onto a sentence reworded, keeps the key it was named by (`key`)."""
    s = f"({g['sentence']}) " if g.get("sentence") else ""
    return g.get("key") or UNDECIDED + s + str(g.get("obligation", ""))


def undecided_text(key: str) -> str:
    """The obligation's own words in its key (`undecided_key`), its sentence apart."""
    return re.sub(r"^\([^\s()]+\.\d+\) ", "", key[len(UNDECIDED):])


#: where a text is cut into sentences: past a stop, or at a line's end
_CUT = re.compile(r"(?<=[.!?])[ \t]+|[ \t]*\n\s*")
_ABBREVIATED = re.compile(r"(?:^|[\s(])(?:e\.g|i\.e|vs|cf|т\. ?е|т\. ?к)\.$")


#: a worked example: a fenced block, or a command at its prompt with every line under it to the next blank one
_EXAMPLE = re.compile(r"^[ \t]*(?P<fence>```|~~~)[^\n`]*\n(?:.*\n)*?[ \t]*(?P=fence)[ \t\r]*$"
                      r"|^[ \t]*(?:\$|>>>|PS [^>\n]*>|[A-Za-z]:\\[^>\n]*>)[ \t]+\S.*(?:\n[ \t]*\S.*)*", re.M)
#: …save where his prose resumes under the output with no blank line between: a capital, three words or more, a stop
_RESUMES = re.compile(r"\n(?=[ \t]*[«\"(]?[^\W\d_a-zа-яё]\S*(?:(?:[ \t]+|\n[ \t]*(?=[a-zа-яё]))\S+){2,}(?<=[.!?])(?:\s|$))")


def sentences_of(text: str) -> list[tuple[int, int, str]]:
    """`text`'s sentences in order, each (start, end, itself whitespace-normalized): a worked example whole — its output
    is what one command shows, and a line of it asks nothing by itself (`_examples`) —, and the prose around it cut by
    stop and line (`_prose`)."""
    text, out, at = str(text or ""), [], 0
    for a, b in [*_examples(text), (len(text), len(text))]:
        out += [(at + x, at + y, s) for x, y, s in _prose(text[at:a])]
        if re.search(r"\w", text[a:b]):
            out.append((a, b, " ".join(text[a:b].split())))
        at = b
    return out


_OPEN = (("(", ")"), ("[", "]"), ("«", "»"), ("“", "”"))


def _whole(piece: str) -> bool:
    """Whether no bracket or quote is left open in `piece`."""
    return all(piece.count(a) == piece.count(b) for a, b in _OPEN) and not any(piece.count(q) % 2 for q in '"`')


def pieces_of(text: str) -> tuple[str, list[tuple[str, str]]]:
    """`text` as what stands before its first sentence and each (sentence, what parts it from the next), nothing lost: cut
    as the person's words are (`sentences_of`), and at a `;`, by which a plan strings its demands into one — save in a worked
    example, which is whole."""
    at, shown = [], set(_examples(text))
    for a, b, _ in sentences_of(text):
        at.append(a)
        if (a, b) not in shown:
            at += (a + m.end() for m in re.finditer(r";\s+", text[a:b]) if _whole(text[a:a + m.start()]))
    return text[:at[0]] if at else text, [re.fullmatch(r"(.*?)([.;]?\s*)", text[x:y], re.S).groups()
                                          for x, y in zip(at, [*at[1:], len(text)])]


def _examples(text: str) -> list[tuple[int, int]]:
    """Where `text`'s worked examples stand, each (start, end) with no space around it."""
    out, at = [], 0
    while m := _EXAMPLE.search(text, at):
        resumed = None if m["fence"] else _RESUMES.search(text, m.start(), m.end())
        a, at = m.start(), resumed.start() if resumed else m.end()
        out.append((at - len(text[a:at].lstrip()), a + len(text[a:at].rstrip())))
    return out


def _prose(text: str) -> list[tuple[int, int, str]]:
    """The sentences of a text with no example in it: cut after `.`, `!` or `?` and at a line's end — save a line wrapped
    inside a sentence, the next beginning in lower case. A piece of a line with no letter — a list's number — is of the
    piece after it, and a line with no word is none."""
    out, start = [], 0
    for m in [*_CUT.finditer(text), None]:
        end, past = (m.start(), m.end()) if m else (len(text), len(text))
        piece = text[start:end]
        if m and ("\n" not in m[0] and (_ABBREVIATED.search(piece) or not re.search(r"[^\W\d_]", piece))
                  or m[0].strip(" \t") == "\n" and re.search(r"\w[^.!?:;]*$", piece) and text[past:past + 1].islower()):
            continue
        if re.search(r"\w", piece):
            start += len(piece) - len(piece.lstrip())
            out.append((start, start + len(piece.strip()), " ".join(piece.split())))
        start = past
    return out


#: what heads the documents a request names, written under it in the goal (`tools_llm._under_the_goal`): from there on the
#: goal's text is a file's, no word of the person's
DOCUMENTS_NAMED = "\n\n# THE DOCUMENTS THIS REQUEST NAMES"


def posed(goal: str, said: list, at: int) -> list[dict]:
    """What is recorded over a goal as it is posed at the log's place `at`: its own text as `goal1`, then what was said
    of it before (`said`), each now in effect. Of a request only the sentences the goal does not hold: the planner's goal
    is the request with the documents it names under it, and a sentence held twice would be read and voted on twice."""
    held, out = {s for *_, s in sentences_of(goal)}, [{"act": "goal", "said": goal, "id": "goal1", "at": at}]
    for h in (h for h in said if h["act"] != "goal"):
        if h["act"] == "request":
            left = [h["said"][a:b] for a, b, s in sentences_of(h["said"]) if s not in held]
            h = {**h, "said": "\n".join(left)}
        if h["said"]:
            out.append({**{k: v for k, v in h.items() if k != "pending"}, **({"at": at} if h.get("pending") else {})})
    return out


#: the states of one sentence of the person's (`sentence_state`)
DEMANDED, SPLIT, SET_ASIDE, REPLACED, ANSWERED, HALF_READ = (
    "demanded", "unsettled", "set aside", "replaced", "answered", "half read")


def sentence_state(s: dict, sentences: dict) -> str:
    """The state of the person's sentence `s` among his `sentences` ({id: sentence}) — a function of its readings' votes,
    his answer to it and his later sentences, never stored beside them. Demanded: every reading voted so, or he
    answered it. Replaced: a later sentence of his stands in its place, and that one is demanded or replaced by a chain
    that ends in a demanded one — «JSON», «CSV, not JSON», «XML, not CSV» leaves XML alone; the chain gone, it is back.
    Withdrawn with nothing in its place, it is his to settle: a machine ends no demand on its reading of a remark. Votes
    that differ, or none, leave it unsettled. Half read: every reading that answered set it aside, and one of its round
    gave no answer (`partly`)."""
    said, votes = (s.get("answered") or {}).get("as"), {v.get("reads") for v in s.get("votes") or ()}
    if said:
        return DEMANDED if said == "demanded" else ANSWERED
    if votes == {"background"}:
        return HALF_READ if s.get("partly") else SET_ASIDE
    if later := s.get("replaced_by"):
        if later.get("as") == "withdrawn":
            return SPLIT
        by = sentences.get(later["by"])
        if by is not None and sentence_state(by, sentences) in (DEMANDED, REPLACED):
            return REPLACED
    return DEMANDED if votes == {"demand"} else SPLIT


def obliges(g: dict, sentences: dict) -> bool:
    """Does the obligation `g` hold by the state of the sentence it is stated by? One of no sentence on record — the text
    of a goal the person does not set, a record older than the sentences, a sentence since reworded — holds as read. An
    unsettled sentence holds as a demanded one, and a half read one what it held."""
    s = sentences.get(g.get("sentence"))
    return s is None or sentence_state(s, sentences) in (DEMANDED, SPLIT, HALF_READ)


def clauses_of(g: dict) -> list:
    """What of `g` the witness runs, each a {clause, admits}: the split made of what it owes (`told`,
    `critic.runner._clauses`), else what it owes (`owed`) where its readings gave clauses; [] where none is, or where the
    witness, reading each `admits` alone, could not tell them apart (`untold`)."""
    cs = said(g, "told") or (owed(g) if said(g) else [])
    return [] if untold(cs) else cs


def owed(g: dict) -> list:
    """What the closing of `g` owes a refused falsifier: its clauses (`said`) and each result it was held on beyond them
    (`raised`), which is its own falsifier. Held on one and closed over the clauses alone, it left undecided."""
    return joined_clauses(said(g), [{"clause": r, "admits": r} for r in g.get("raised") or ()])


def said(g: dict, of: str = "clauses") -> list:
    """`g`'s clauses with both their clause and its falsifier said, told apart or not: every one any reading gave
    (`joined_clauses`), or `of` its split, `told`."""
    return [{"clause": str(c["clause"]), "admits": str(c["admits"])} for c in g.get(of) or ()
            if isinstance(c, dict) and str(c.get("clause", "")).strip() and str(c.get("admits", "")).strip()]


def _flat_said(text: str) -> str:
    """A clause's words for comparing: case, spacing and a closing period aside."""
    return " ".join(text.casefold().strip(" .").split())


def joined_clauses(mine: list, theirs: list) -> list:
    """The clauses `mine` (`said`) with another reading's `theirs`, none replaced: one of the same words is one, and one of
    the same falsifier is one test (§1.3 (i)), shown by both texts. A falsifier `theirs` gives twice told its own two
    clauses apart by nothing: they are kept as they stand, for a split (`untold`)."""
    out, n = [dict(c) for c in mine], Counter(_flat_said(c["admits"]) for c in theirs)
    for c in theirs:
        if any(_flat_said(c["clause"]) in map(_flat_said, (o["clause"], *o["clause"].split(" / "))) for o in out):
            continue
        same = next((o for o in out[:len(mine)] if _flat_said(o["admits"]) == _flat_said(c["admits"])), None)
        if same is not None and n[_flat_said(c["admits"])] == 1:
            same["clause"] += f" / {c['clause']}"
        else:
            out.append(dict(c))
    return out


#: why a split's falsifiers are not told apart (`untold`): one named for two clauses — five read «Not scored» held a
#: finding no truthful pin could close (dir_operational, 2026-12-07) —, or one joining alternative results — «lifted, or
#: refused a lift» names no one result, and the witness could not say which a pin refuses though a test pinned each (§1.3)
TWICE, EITHER = "repeated a falsifier", "joined alternative results"

#: alternatives of outcome as a split writes them: «X, or Y» (`,` `;` `—` ` -` before the «or»), «either X or Y». A set naming
#: one state with no stop before its «or» («the file is missing or empty») is left as one result; what this misses — «is
#: lifted or refused», «and/or», «one of» — the ask itself (`CLAUSES_ASK`) is to keep out
_JOINS = re.compile(r"(?:[,;—]|\s-)\s*(?:or|или|либо)\b|\beither\b.*\bor\b", re.I)


def untold(cs: list) -> dict:
    """{why (`TWICE`, `EITHER`): the falsifiers of `cs` it names, each once as first said}; empty where each names one
    result of its own."""
    flat = _flat_said
    n, out = Counter(flat(c["admits"]) for c in cs), {}
    for a in (c["admits"] for c in cs):
        for why, hit in ((TWICE, n[flat(a)] > 1), (EITHER, _JOINS.search(a))):
            if hit:
                out.setdefault(why, {}).setdefault(flat(a), a)
    return {w: list(v.values()) for w, v in out.items()}


def unrefuted_by(g: dict) -> set:
    """The pins the witness ran the finding `g` through and none refused — none where its stored clauses are not told
    apart (`clauses_of`): a witness over falsifiers not told apart ran nothing a pin could refuse alone, and held against
    a claim, it kept the record made before that guard binding (dir_operational/fx_exts, 2026-12-07)."""
    return set(g.get("unrefuted_by") or ()) if clauses_of(g) else set()


def is_undecided(key) -> bool:
    """Is the finding keyed `key` an undecided obligation of the node's own goal?"""
    return str(key).startswith(UNDECIDED)


def undecided_head(g: dict, by: str = "") -> str:
    """What an undecided obligation's line opens with: that it is undecided — `by`, what leaves it so where the line names
    it (a split's critique) — and the obligation."""
    return f"[undecided{' by ' + by if by else ''}] {g.get('obligation')}"


def undecided_line(g: dict, by: str = "") -> str:
    """An undecided obligation as a review's line says it: what it is (`undecided_head`) and what the criteria still admit."""
    return f"{undecided_head(g, by)} — admits: {g.get('admits')}"


#: the kind of a finding that is one more case of what a pinned check already runs (`critic.runner.KINDS`)
FURTHER = "further_instance"
#: how a finding's `admits` opens the counter-example of this round, and names what the checker left unanswered
STILL_ADMITTED, NO_ANSWER = "Still admitted now: ", "the checker gave no answer for "


def _unanswered(g: dict) -> bool:
    """Is the finding `g` open with no usable answer: its round not read whole, or a line of it unanswered and no
    counter-example given?"""
    admits = str(g.get("admits") or "")
    return g.get("rechecked") is False or NO_ANSWER in admits and STILL_ADMITTED not in admits


def _told(g: dict, room: "int | None" = None) -> str:
    """The finding `g` in the person's sentence, as what the review FOUND — never a fact about every check, nor whose
    clause it is: without a usable answer, a clause of the plan's criterion, a further case of what a check runs, or an
    obligation left undecided. What it `admits` is quoted as the review's words and called nothing: some name a result
    that passes, some only what no check covers. Each text is cut at `room`."""
    cut = lambda s: s if room is None or len(s) <= room else s[:room] + "…"
    words, admits, name = str(g.get("obligation", "")), str(g.get("admits") or ""), g.get("criterion")
    silent = _unanswered(g)
    # …the counter-example alone: what a round says of its re-check is said to whoever repairs the plan
    now = admits.partition(STILL_ADMITTED)[2] or str(g.get("first_reading") or ("" if silent else admits))
    if silent:
        found = f"the review has no usable answer for «{cut(words)}» this round"
    elif name:
        found = (f"the plan's criterion «{name}» states «{cut(words.removeprefix(f'criterion {name}: '))}»; "
                 "the review found no check of that criterion that decides it")
    elif g.get("kind") == FURTHER and words.startswith("criterion "):
        # …recorded with no name beside it: where the name ends in the text is not known
        found = (f"a clause of the plan's criterion, «{cut(words.removeprefix('criterion '))}»; "
                 "the review found no check of that criterion that decides it")
    elif g.get("kind") == FURTHER:
        found = f"the review found a check of «{cut(words)}» and a further case it found no check of"
    else:
        found = f"the review found no check that decides «{cut(words)}»"
    return found + (f"; in the review's words: «{cut(now)}»" if (now := now.strip().rstrip(".")) else "")


def at_contact(rec: "dict | None") -> dict:
    """What a review left that nothing gates on (`residue`) as the person is told it wherever he reads — the plan, its
    page, the go, the end —: `at_contact`, a line for each (`_told`), and `at_contact_note`, their count with the first of
    them; {} for none. He is the reader at contact (§8.3): unsaid, what he would judge passed for checked."""
    if not (left := (rec or {}).get("residue") or ()):
        return {}
    return {"at_contact": [_told(g) for g in left], "at_contact_note":
            f"{len(left)} thing(s) are theirs to judge on the result: " + "; ".join(
                f"({i}) {_told(g, 200)}" for i, g in enumerate(left[:3], 1))
            + (f"; and {len(left) - 3} more (`at_contact`)." if len(left) > 3 else ".")}


def undecided_count(rec: dict) -> str:
    """How many of the goal's obligations the review `rec` left undecided, as the person is told it."""
    left = rec.get("undecided_obligations") or ()
    silent = sum(map(_unanswered, left))
    return (f"the review left {len(left)} thing(s) the goal asks undecided"
            + (f", {silent} of them with no usable answer this round" if silent else ""))


def undecided_named(rec: dict) -> list[str]:
    """Each obligation of the goal the review `rec` left undecided, as the person is told it (`_told`)."""
    return [_told(g) for g in rec.get("undecided_obligations") or ()]


#: the parts of a review's record its findings are named in, in `_findings`' order
_NAMED = ("criteria_verdicts", "conflicts", "undecided_obligations")


def finding_reasons(rec: dict) -> dict[str, str]:
    """Each criterion's and undecided obligation's finding of a stored review, by its key, with its reason."""
    return {**{str(v.get("criterion")): v.get("why", "") for v in rec.get("criteria_verdicts") or ()},
            **{undecided_key(g): "admits: " + str(g.get("admits", "")) for g in rec.get("undecided_obligations") or ()}}


def digest(x) -> str:
    """`x` as a short stable digest — what a review's stamp and a draft's key are compared by."""
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()[:24]


_DIGEST = re.compile(r"[0-9a-f]{24}")


def digested(x) -> str:
    """`x`'s digest, or `x` where it already is one: a stamp written before its texts were digests reads as one written
    after."""
    return x if isinstance(x, str) and _DIGEST.fullmatch(x) else digest(x)


def lean(about: "dict | None") -> "dict | None":
    """What a finding's question read (`_about`) as digests: it is kept to tell whether those texts moved (`_stands`),
    and the texts themselves stand once, in the review's `read` — one digest a part, but the context's (a conflict and
    an obligation read its goal alone) and the deciders' (read monotonically), one an entry. A record holding the texts
    — one written before — reads the same."""
    return None if about is None else {k: {i: digested(x) for i, x in v.items()}
                                       if k in _ENTRIES and isinstance(v, dict) else digested(v) for k, v in about.items()}


#: what a finding's question reads entry by entry: the context, and the deciders and a criterion's mapped children, which
#: an answer reads monotonically (`_stands`)
_ENTRIES = ("context", "deciders", "children")


def _criteria(task) -> dict:
    return {c.name: [c.description, sorted(map(probe_view, c.check or ()), key=str)] for c in task.spec.criteria}


#: the settings key under which a node's recorded words are kept, + its id (`Engine.hear`)
HEARD_ON = "heard_on:"


def goal_key(task, goal=None) -> str:
    """What the reading of a node's goal obligations reads — its id, goal text (`goal`: the person's words where he sets
    it, `critic.runner.goal_of`; else its description) and declared scope exclusions — as one digest: the obligations on
    record are this text's, re-read only when it moves."""
    return digest([str(task.id), task.spec.description if goal is None else goal, list(task.spec.scope)])


def side_id(said) -> str:
    """The node a conflict's side names — `root.wc (wc-counts)`: the id before its criterion's gloss."""
    return str(said).split()[0] if str(said).split() else ""


def review_read(graph, task) -> dict:
    """What a node's Level-2 review READS (`Engine.project`), in parts: the node's context — its goal (`goal_key`: id,
    text, scope) and its split's register, which the checker takes as law; its own criteria with their pins and its
    coverage; each active child's goal text, criteria with their pins, the packet's pre-filled ACCEPTED_RISKS (its
    issuer's word, §10.1) and the deferral of its split the parent's plan wrote (§8.6); the Dep edges between those
    children, as the projection tags them. Nothing else moves its verdict — not who executes a child (§10.1), not a
    child's name, scope or own split's register, nothing inside a child's subtree: its split is a re-admission of the
    child (§11.5), not a part of the plan the parent's review read. Nor the person's words heard over it: whether a go's
    words add an obligation is a completeness reading of them (`critic.runner.read_his_words`), not a move of the
    read. As JSON reads it back, so a stored part compares with a fresh one."""
    kids = sorted(graph.get_active_children(task.id), key=lambda k: str(k.id))
    ids = {str(k.id) for k in kids}
    return json.loads(json.dumps({
        "node": str(task.id),
        "context": {"goal": goal_key(task), "register": [n.to_dict() for n in register_of(task).items]},
        "criteria": _criteria(task),
        "covers": sorted([m.criterion_name, str(m.child_id)] for m in task.criterion_mappings or ()),
        "children": {str(k.id): {"goal": k.spec.description, "criteria": _criteria(k),
                                 "prefill": [n.item for n in k.spec.set_aside],
                                 "deferral": _deferral(graph, k)}
                     for k in kids},
        "deps": sorted([str(e.from_id), str(e.to_id), e.glue or "", bool(e.discovered), bool(e.provisional)]
                       for e in graph.dep_edges() if str(e.from_id) in ids and str(e.to_id) in ids)},
        sort_keys=True, default=str))


def witness_pool(read: dict, part=None) -> list[tuple[str, str]]:
    """(node, criterion) of every criterion a held finding's witness runs its falsifiers through, over the split `read`
    (`review_read`) — the node's own and its mapped children's, `part`'s own with them for a part's finding —: the only
    ones a claim on it may name, since a name outside them is never heard (`critic.runner._pins_for`; §12.16 (ii)).
    A part's obligation is read from the words above the split, so it is the split's to carry (§2.4, §8.3): heard by the
    part's own criteria alone, one a sibling carries was liftable only by copying that criterion into the part (FM-1.e)."""
    mapped = {k for _, k in read.get("covers") or ()} | ({str(part)} if part is not None else set())
    return [(read["node"], c) for c in read.get("criteria") or {}] + [
        (k, c) for k, v in (read.get("children") or {}).items() if k in mapped for c in v.get("criteria") or {}]


def finding_pool(rec: dict, key: str, read=None) -> tuple:
    """(part, pool): the part whose held finding `key` is on the review record `rec` (None for one of the node's goal),
    and its `witness_pool` over the split the review read — `read`, the split as it stands, where the record keeps none."""
    part = next((g.get("part") for g in rec.get("undecided_obligations") or () if undecided_key(g) == key), None)
    return part, witness_pool(rec.get("read") or read or {}, part)


def pool_named(pool, said, paths: bool = False) -> list[tuple[str, str]]:
    """Of the (node, criterion) `pool` (`witness_pool`), those the strings `said` name: one qualified by a node —
    `node/name`, `[node] name`, the node by its id or the last segment of it — names that node's alone, so one naming
    a node outside the pool names nothing; a bare one any of the pool's by that name (`names_in`): read by the name
    alone, a claim naming another part's criterion of the same name was kept on a finding whose witness never runs it.
    With `paths` — a witness's `fails`, never a claim —, a `x/` naming no node of the pool is a path
    (`tests/test_logs.py::test_it - c2`), the string read bare: read as a node, the witness's refusal was lost."""
    out, nodes = set(), {m for n, _ in pool for m in (n, n.rsplit(".", 1)[-1])}
    for x in map(str, said):
        q = re.match(r"\s*(?:\[\s*([^\]]+?)\s*\]\s*|([\w.-]+)/)(.*)", x, re.S)
        q = None if q and paths and q[2] and q[2] not in nodes else q
        at = [(n, c) for n, c in pool if not q or (q[1] or q[2]) in (n, n.rsplit(".", 1)[-1])]
        hit = names_in({c for _, c in at}, [q[3] if q else x])
        out |= {(n, c) for n, c in at if c in hit}
    return sorted(out)


def pool_labels(pool) -> dict:
    """{(node, criterion): its name as a record says it} of the `pool` — bare, `node/name` where another node's is named
    alike: said bare, a sibling's `tests_pass` read back (`pool_named`) as the part's own."""
    n = Counter(c for _, c in pool)
    return {(k, c): c if n[c] < 2 else f"{k}/{c}" for k, c in pool}


def names_in(names, said) -> list:
    """Of the criteria `names`, those the strings `said` name — as `part/name`, `[part] name`, `name: its check …` or
    the bare name, a word of its own: a model names a check its own way, and read as the whole string, every refusal
    the witness gave fell through (measured, the six held findings of the dev graph, 2026-12-05)."""
    return sorted({n for n in names for x in said if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", str(x))})


def _deferral(graph, kid):
    """The deferral of `kid`'s split its parent's plan declared — standing (`after`) or used by the split since made
    (`declared_after`, `Engine.record_session_fit`): one value either way, so a deferred split landing stales no review."""
    fit = json.loads(graph.setting(f"{SESSION_FIT}{kid.id}") or "null") or {}
    return fit.get("after") or fit.get("declared_after")


def read_stamp(graph, task) -> str:
    """`review_read` as one digest — exactly what a review read: an edit landing while the checker runs moves it."""
    return digest(review_read(graph, task))


def split_read(graph, node, children, declared: dict) -> dict:
    """`review_read` of a split as it will stand: `node`, its mappings and register with it, over `children`, the declared
    edges into those `declared` names whole ({child: edges}) and the standing ones into the others. The draft an
    admission names is compared by it, the split that stands read the same way."""
    ids = {str(k.id) for k in children}
    into = {i: declared[i] if i in declared else graph.declared_edges(i) for i in ids}
    edges = [e for es in into.values() for e in es] + [e for e in graph.dep_edges() if e.discovered]
    return {"node": str(node.id),
            "context": {"goal": goal_key(node), "register": [n.to_dict() for n in register_of(node).items]},
            "criteria": _criteria(node),
            "covers": sorted([m.criterion_name, str(m.child_id)] for m in node.criterion_mappings or ()),
            "children": {str(k.id): {"goal": k.spec.description, "criteria": _criteria(k),
                                     "prefill": [n.item for n in k.spec.set_aside], "deferral": _deferral(graph, k)}
                         for k in children},
            "deps": sorted([str(e.from_id), str(e.to_id), e.glue or "", bool(e.discovered), bool(e.provisional)]
                           for e in edges if str(e.from_id) in ids and str(e.to_id) in ids)}


def split_moved(graph, task, was: dict) -> bool:
    """Has the split a review read (`was`, its `review_read`) been re-admitted since — a child added, dropped or
    re-mapped, its register, Dep or a deferral changed — or the node's own contract revised? Then the review is stale. A
    revision of an issued child is neither: it "re-runs no Semantic check over the parent's split, which is not
    re-admitted" (§12.10), so a child's contract, and a Dep its own criterion reads, move nothing here."""
    now = review_read(graph, task)
    split = lambda read: [read[k] for k in ("context", "criteria", "covers")] + [
        {k: c["deferral"] for k, c in read["children"].items()}]
    own = {(str(c.depends_on), str(k.id)) for k in graph.get_active_children(task.id) for c in k.spec.criteria
           if c.depends_on}
    return (split(now) != split(was) or any(d not in now["deps"] for d in was["deps"])
            or any(d not in was["deps"] and tuple(d[:2]) not in own for d in now["deps"]))


def measured(rec: dict) -> bool:
    """Did the round that wrote this review record reach a verdict? One that did not — no checker, an
    unreadable or incomplete plan verdict, a goal that could not be read — is no baseline to count
    progress against: against it an alternating checker reset the unproductive count (critic rounds 9,
    10). The same reading for records older than the flag: a verdict is a `semantic_covered` of True or
    False."""
    return rec.get("measured", rec.get("semantic_covered") is not None)


def progress_baseline(rec: dict) -> "list[str] | None":
    """The findings to count the next review's progress against: this record's, if its round measured;
    else the last measuring round's, carried through (None when there never was one)."""
    return finding_keys(rec) if measured(rec) else rec.get("baseline_findings")


def draft_record_key(draft) -> str:
    """Where the review of the draft `draft` (`Drafts.id`) is recorded — apart from the review of the node's split as it
    stands, which a draft never stales; the node's own record once the draft lands (`admission.took_the_drafts_review`)."""
    return f"draft:{draft}"


#: the key a review that could not be had is answered by — the checker unusable, refused, raised or unreadable, its cause
#: on the record (`cause`): EXPLORE with a reason, or the review run again (§9.9). The model's silence is no veto
#: (§12.16 (ii)), and this is the one place EXPLORE answers: a finding is disputed or repaired
NO_VERDICT = "no verdict"


def open_findings(rec: "dict | None") -> "list[str] | None":
    """What a stored review leaves open: the findings not answered, with `NO_VERDICT` where its last round could not be
    had over findings an earlier one left (`carried_findings`); `[]` discharged; None where no verdict and no answer to
    its absence stands."""
    if not rec:
        return None
    unheard = rec.get("semantic_covered") is None or rec.get("silent")
    unheard = unheard and NO_VERDICT not in (rec.get("disputes") or {})
    if rec.get("semantic_covered") is None:
        return None if unheard else []
    return (finding_keys(rec) if rec["semantic_covered"] is False else []) + [NO_VERDICT] * bool(unheard)


def carried_findings(before: dict, rec: dict, half: bool = False) -> None:
    """The findings of a draft's last review kept on the review of the draft as it was changed (`rec`, in place), by what
    each was read over (`_findings`): one whose own read did not move stands whatever the new round said — an edit
    elsewhere is no answer to it —, and one whose read moved is the new round's to name. A round that could not be had
    (`silent`) answers none: every one stands. One that only one of its readings gave no answer in (`half`) is judged over
    what the others read."""
    if not (before or {}).get("read") or not finding_keys(before, exclude_disputed=False):
        return
    if not measured(rec) and not half:
        rec.update({k: before.get(k) or [] for k in _NAMED}, semantic_covered=False, silent=True)
        return
    # …an undecided obligation is no longer carried here: each reading keeps its own open list while its text stands and
    # moves a finding only by a move of its own (`critic.runner._still_undecided`) — carried back here, one the witness
    # had closed stood again over the round that closed it
    raw = [(k, x) for k in _NAMED[:2] for x in before.get(k) or ()
           if k != "criteria_verdicts" or x.get("verdict") != CriticVerdict.SUFFICIENT]
    named = {what for _, what, _ in _finding_names(rec)}
    for (k, x), (_, what, was, unit), (*_, now, _) in zip(raw, _findings(before), _findings({**before, "read": rec["read"]})):
        # …a FINDING's deciders and children read exactly, never monotonically as an answer's: a pin added is what may
        # decide it, and read as "nothing moved" a part's obligation its repair's new pin decided stood after the round that closed it
        if what in named or not _stands(was, now, unit) or any((was or {}).get(k) != (now or {}).get(k)
                                                                for k in ("deciders", "children")):
            continue
        if k != "criteria_verdicts":
            rec[k] = [*(rec.get(k) or ()), x]
        elif any(v.get("criterion") == x.get("criterion") for v in rec.get(k) or ()):
            rec[k] = [x if v.get("criterion") == x.get("criterion") else v for v in rec[k]]
        else:
            continue
        rec["semantic_covered"] = False


#: on a held act's review: a go on another plan takes its place, every finding of it answered (`Engine._keeps`)
SETTLED = "settled"

#: the record of what each act that landed over a review signed of it — a split's admission, a root's creation, a
#: version — by the node, one entry per landing (`engine.admission.took_the_drafts_review`)
SIGNED = "signed:"


def signs(rec: "dict | None") -> dict:
    """What an act landing over the review `rec` signs of it (§9.7, §11.5: the discharge of a flag is its owner's, and
    the fixing of a split — flags and checks — is its admission): each held finding closed, with what closed it and the
    test bodies its witness read, and each answered by its owner rather than by a pin, with his reason."""
    rec = rec or {}
    return {"closed": [{"key": undecided_key(g), "by": g.get("by") or [],
                        "claimed_by": g.get("claimed_by"), "witness": g.get("witness") or [], "bodies": g.get("bodies")}
                       for g in rec.get("closed") or ()],
            "answered": [{"key": k, "kind": d.get("kind"), "said": _answered_as(d), "by": d.get("by"), "why": d.get("why")}
                         for k, d in (rec.get("disputes") or {}).items() if is_undecided(k)]}


#: the kinds an owner's answer to an undecided obligation takes (`Engine._answer_of`) — one closed set, the doors' too
ANSWER_KINDS = ("decided_by", "not_demanded", "explore")


def _answered_as(d: dict) -> str:
    """An owner's answer as the seam above reads it: what he said, never a word that it was verified — a quote found
    is shown with where it was found, for the reader to weigh."""
    if d.get("kind") == "not_demanded":
        return (f"not demanded — the quote «{d.get('cites')}» is found in "
                + ("the words above its owner (the person's, or its issuer's)" if d.get("quote_in") == "above"
                   else "its owner's own text"))
    if d.get("kind") == "decided_by":
        return (f"held decided by {', '.join(d.get('decided_by') or ())} against the witness, which found "
                f"{', '.join(d.get('against_the_witness') or ())} refusing no falsifier of it")
    return "EXPLORE by the person, contact decides" if d.get("kind") == "explore" else "argued"


def owners_answers(rec: "dict | None", part: "str | None" = None) -> list[str]:
    """What of a node's review its owner answered, not a pin — each undecided obligation answered against the witness,
    by EXPLORE or as not demanded, and each claim no review has yet heard —, said where the node is signed: its issuer's
    verdict step and its validator's packet. The owner's judgment is carried, and its independent reader is at the seam
    above (§10.3, §8.3). `part`: only the findings on that part of the split `rec` reviews."""
    rec, mine = rec or {}, (lambda k: k.startswith(f"{UNDECIDED}[{part}] ") if part else is_undecided(k))
    return ([f"{k} — {_answered_as(d)}; his reason: {d.get('why')} (by {d.get('by')})"
             for k, d in (rec.get("disputes") or {}).items() if mine(k)]
            + [f"{k} — claimed decided by {', '.join(c.get('by') or ())}, not yet heard by a review"
               for k, c in (rec.get("claims") or {}).items() if mine(k)])


def finding_keys(rec: dict, exclude_disputed: bool = True) -> list[str]:
    """Every finding in a stored review, by the name a dispute must use.

    `exclude_disputed` drops the ones already answered in writing (what the GATE asks); pass False
    for "what did this review say at all" (what a delta baseline asks)."""
    disputed = set((rec.get("disputes") or {}).keys()) if exclude_disputed else set()
    return [k for k, *_ in _finding_names(rec) if k not in disputed]


def finding_texts(rec: dict) -> dict:
    """{key: (what the review said of it, the part it sits on)} for every finding of a stored review (`_findings`): a
    criterion's verdict and why, a conflict's text, an obligation's reading — and why a round could not be had."""
    why = {**{f"criterion: {v.get('criterion')}": f"{v.get('verdict')}: {v.get('why')}"
              for v in rec.get("criteria_verdicts") or ()},
           **{undecided_key(g): g.get("admits") for g in rec.get("undecided_obligations") or ()}}
    out = {NO_VERDICT: (rec.get("cause"), None)}
    for k, what, _, unit in _findings({**rec, "read": None}):     # …a key and its text read nothing of what was read
        out[k] = (why.get(unit, why.get(k)) if not unit.startswith("conflict: ") else what.partition(" — ")[2],
                  unit.partition("part: ")[2] or None)
    return out


def carried_disputes(before: dict, rec: dict, half: bool = False) -> dict:
    """The answers of the last review that stand over this one: an answer stands while the text it is about does
    (`_stands`: §9.7, §11.5 — a re-admission does not re-check what is settled) — carried onto a finding of the same kind
    on the same thing whose question reads that text unchanged, one dispute to one finding, so a dispute of one conflict
    between two children answers no second one, nor one obligation's answer another. An answer to a criterion or an
    obligation that no finding of this round names is kept while its text stands: a round silent on it is no change to
    it; a conflict's goes with its finding — two contradictions may share their sides. One whose text moved goes: it
    answered the old text. One carried onto a finding keyed otherwise is the system's carrying (`carried_from`), not its
    author's answer to that key. A round that read nothing names no finding, and carries every dispute as it stood.

    Whether one stands is `_moved`'s, alone. One that goes because what it stood on moved is listed on `rec`
    (`answers_lapsed`, in place) with why, so its owner asked again is told; kept while its finding is open and not
    answered again. One older than its text's stamp takes it from `before`'s own readings (`text_on`): it stood on
    them."""
    disputes = (before or {}).get("disputes") or {}
    if not measured(rec) and not half:
        return {k: d for k, d in disputes.items() if k != NO_VERDICT}     # …the silence answered was that round's
    old = {k: (what, about, unit) for k, what, about, unit in _findings(before)}
    heard = dict(map(tuple, rec.get("answers_read") or ()))
    pool: list = []
    for k, d in disputes.items():
        what, about, unit = ((d["what"], lean(d["about"]), d.get("unit"))
                             if d.get("what") and isinstance(d.get("about"), dict) else old.get(k, (None, None, None)))
        unit = unit or old.get(k, (0, 0, None))[2]
        about = _children_apart(about, before, unit)
        if d.get("kind") == "not_demanded" and not d.get("text") and unit and (text := text_on(before, unit)):
            d = {**d, "text": text}
        if what is not None and about is not None:
            # …an answer recorded before its children were: those of the review it stood over
            pool.append((k, {**d, "children": sorted((before.get("read") or {}).get("children") or ())}
                         if unit == "goal" and "children" not in d else d, what, about, unit))
    out, found, kids = {}, _findings(rec), set((rec.get("read") or {}).get("children") or ())
    moved = lambda k, d, then, now, unit: _moved(heard.get(k), d, then, now, unit, kids, rec.get("texts"))
    # …every finding's own key first, then what is about the same thing: in one greedy pass two conflicts between the
    # same sides traded disputes by the order the checker listed them in (critic over bf9efb4)
    for same_key in (True, False):
        for k, what, about, unit in found:
            if k in out:
                continue
            hit = next((x for x in pool if (x[0] == k or not same_key) and x[2] == what
                        and not moved(x[0], x[1], x[3], about, unit)), None)
            if hit is not None:
                pool.remove(hit)
                was, d = hit[0], _heard_through(hit[1], hit[0], heard, rec)
                out[k] = {**d, "what": what, "about": hit[3], "unit": unit, **({} if was == k else {
                    "was": was, "by": SYSTEM, "carried_from": d.get("carried_from") or {
                        "key": was, "by": d.get("by"), "ts": d.get("ts")}})}
    named, lapsed = {k for k, *_ in found}, {}
    for k, d, what, about, unit in pool:
        if not unit or unit.startswith("conflict: "):
            continue                        # …a conflict's answer goes with its finding, not with a text
        if not (why := moved(k, d, about, lean(_about(rec.get("read"), unit)), unit)):
            if k not in named:
                out[k] = {**_heard_through(d, k, heard, rec), "what": what, "about": about, "unit": unit}
        else:
            lapsed[k] = {"kind": d.get("kind"), "by": d.get("by"), "answered": d.get("ts"), "moved": why}
    lapsed = {**{k: v for k, v in ((before or {}).get("answers_lapsed") or {}).items() if k in named}, **lapsed}
    if lapsed := {k: v for k, v in lapsed.items() if k not in out}:
        rec["answers_lapsed"] = lapsed
    else:
        rec.pop("answers_lapsed", None)
    return out


#: what a finding's question reads (`_about`), and the text a not_demanded answer judged (`text_of`), each part as a
#: change of it is named
_READ_AS = {"context": "the node's goal", "criterion": "the criterion", "children": "its children's criteria",
            "sides": "the sides' criteria", "part": "the part's goal", "deciders": "a criterion that decides it"}
_TEXT_AS = {"goal": {"words": "its goal", "scope": "its scope"},
            "part": {"words": "the person's words above it", "goal": "the part's goal", "scope": "the part's scope"}}


def text_of(texts: "dict | None", unit: str) -> "dict | None":
    """The text a finding on `unit` was read from, of a review's `texts` (`critic.runner.review_decomposition`): for an
    obligation of the node's goal, its words (one digest per utterance) and scope; for a part's, the person's words
    above the split with the part's goal and scope. None where the record keeps none, or the part left the split."""
    if not texts:
        return None
    if unit == "goal":
        return dict(texts["goal"])
    part = str(unit).partition("part: ")[2]
    return {"words": texts["above"], **texts["parts"][part]} if part in (texts.get("parts") or {}) else None


def grown(was, now) -> "list[int] | None":
    """The positions of `now` said since `was` — every utterance of `was` still there, in order —: [] where none were;
    None where one of `was` is gone (rewritten). Words are kept, never rewritten (`Engine.persons_words`), but not only
    appended: at a seam the person issues, his words over it come before his words above it, and one said there since
    lands among them."""
    at, added = 0, []
    for k, h in enumerate(now):
        if at < len(was) and h == was[at]:
            at += 1
        else:
            added.append(k)
    return added if at == len(was) else None


def _moved(heard: "str | None", d: dict, then, now, unit: str, kids, texts) -> list[str]:
    """THE ONE RULE an answer stands by: why the answer `d` no longer stands — [] where it does. A `not_demanded` one is
    its owner's judgment of the text its obligation was read from, never of the criteria: they are written for the goal,
    not what it demands (§2.2, FM-1.f), and a question stands on the fields it concerns (§12.10). So it stands on the
    text it carries (`text`, `text_of` as the review he answered read it) while that text does — over a rewrite of any
    criterion, a re-split, a round silent on it, words that only add (`grown`) — and goes with it rewritten, its part
    gone from the split, or where his words added since it was given are read to state it (`heard`: why, '' where
    they do not — `critic.runner._answers_read`). Any other answer — and one, or a round, older than the texts — rests
    on what its finding was read over (`_stands`): the deciders."""
    if d.get("kind") != "not_demanded" or not d.get("text") or not texts:
        return [] if _stands(then, now, unit, d, kids) else [
            f"{_READ_AS.get(k, k)} changed" for k in sorted({*(then or {}), *(now or {})})
            if (then or {}).get(k) != (now or {}).get(k)] or ["a child it was argued over left the split"]
    was, is_ = d["text"], text_of(texts, unit)
    if is_ is None:
        return ["its part left the split"]
    names = _TEXT_AS["goal" if unit == "goal" else "part"]
    gone = [names[k] for k in names if (grown(was[k], is_[k]) is None if k == "words" else was.get(k) != is_.get(k))]
    return ([f"{' and '.join(gone)} {'were' if len(gone) > 1 else 'was'} rewritten"] if gone
            else [heard] if heard else [])


def text_on(before: dict, unit: str) -> "dict | None":
    """The text `before`'s own readings read for a finding on `unit` (`text_of`'s shape): the goal reading's words and
    scope; a part's entry's words, goal and scope. What an answer recorded before answers carried their text stood on;
    None where the record keeps it not."""
    if unit == "goal":
        words, scope = before.get("goal_words"), before.get("goal_scope")
        return {"words": words, "scope": scope} if isinstance(words, list) and scope is not None else None
    part = str(unit).partition("part: ")[2]
    p = next((p for p in before.get("parts_obligations") or () if part and str(p.get("part")) == part), {})
    return ({"words": p["words"], "goal": digest(p["goal"]), "scope": p["scope"]}
            if isinstance(p.get("words"), list) and p.get("goal") is not None and "scope" in p else None)


def _heard_through(d: dict, key: str, heard: dict, rec: dict) -> dict:
    """The standing answer `d`, its text taken up to the words now said where his words added since it was given were
    read and do not state it (`heard`): read once, they are no longer new to it."""
    if key not in heard or not d.get("text") or (now := text_of(rec.get("texts"), d.get("unit") or "")) is None:
        return d
    return {**d, "text": {**d["text"], "words": now["words"]}}


def asked_again(rec: "dict | None", keys) -> dict:
    """{finding: the line naming why it is asked again} for each of `keys` its owner had answered and whose answer went
    (`answers_lapsed`): wherever his open findings are named, he is told why one is back."""
    gone = (rec or {}).get("answers_lapsed") or {}
    return {k: f"{k} — re-asked because {'; '.join(gone[k].get('moved') or ())}" for k in keys or () if k in gone}


def finding_about(rec: dict, key: str) -> dict:
    """The finding `key` of a stored review as a dispute records it: {what: its kind and the thing it names, about: what
    its question read, unit: the text it is about}, for an obligation the text it was read from (`text`: what a
    not_demanded answer judged, and stands on — `_moved`) — as its reading read it (`text_on`), never words heard since
    that a round reading no goal stamped (`text_of`), which are read for the answer at the next reading —, and for one
    of the node's goal the children it was argued over (`carried_disputes`)."""
    return next(({"what": what, "about": about, "unit": unit,
                  **({"text": text} if (text := text_on(rec, unit) or text_of(rec.get("texts"), unit)) else {}),
                  **({"children": sorted((rec.get("read") or {}).get("children") or ())} if unit == "goal" else {})}
                 for k, what, about, unit in _findings(rec) if k == key), {})


def rests_on(read: "dict | None", names) -> list[str]:
    """The children of the split `read` an answer to an obligation of its node's goal is narrowed to, each named by its
    id or by the last segment of it that names exactly one child; the node is none of them. Raises on a name that
    resolves to no child or to several, and on no name at all: an answer resting on nothing would stand over anything."""
    kids, node = sorted((read or {}).get("children") or ()), (read or {}).get("node")
    if not names:
        raise ValueError("rests_on names the children an answer rests on: it names none — leave it out, and the answer "
                         "rests on every criterion its finding was decided over")
    out = set()
    for n in map(str, names):
        hit = [k for k in kids if k == n] or [k for k in kids if k.rsplit(".", 1)[-1] == n]
        if len(hit) != 1:
            raise ValueError(f"rests_on names a child of {node} by its id or the last segment of it: {n!r} names "
                             + (f"two children or more ({', '.join(hit)})" if hit else
                                f"no child (they are: {', '.join(kids) or 'none'})"))
        out.add(hit[0])
    return sorted(out)


def _children_apart(about: "dict | None", before: dict, unit) -> "dict | None":
    """A criterion answer's `about` recorded when its children were one digest (before they were read one by one,
    `_stands`) with a digest a child: those of the children the review it stood over read, where that one digest is
    theirs; else as it was — moved, it lapses."""
    if not isinstance((about or {}).get("children"), str) or not (was := _about((before or {}).get("read"), unit)):
        return about
    return {**about, "children": lean(was)["children"]} if digest(was.get("children")) == about["children"] else about


def _stands(then, now, unit="", d=None, kids=()) -> bool:
    """Does what a finding's question read (`then`) stand in what it reads now? A criterion's with the node's whole
    context — a register entry may answer a criterion's gap (§9.7), never a conflict or an obligation, which read the goal
    alone —; its deciders and a criterion's children read monotonically: every one it was read over stands unchanged,
    and one added since moves nothing. An answer `d` rests on what its record says, never on its prose: a decided_by one
    on the deciders it names; else on the children its author narrowed it to (`rests_on`), while each is among the split's `kids` with its
    criteria unchanged; else, a part's, on that part's own criteria, and one of the node's goal on every decider — with
    none, a child it was argued over (`children`) still in the split. A set resolved to nothing is every decider."""
    own = lambda a: a if str(unit).startswith("criterion: ") else {**a, "context": (a.get("context") or {}).get("goal")}
    if then is None or now is None:
        return False
    then, now = own(then), own(now)
    grows = lambda k: k in ("deciders", "children") and isinstance(then.get(k), dict) and isinstance(now.get(k), dict)
    if {k: v for k, v in then.items() if not grows(k)} != {k: v for k, v in now.items() if not grows(k)}:
        return False
    # …a criterion's children as its deciders: a child added under it moves nothing it was read over (12-10: three
    # children added under a direction re-opened every answer to its criteria)
    if grows("children") and any(now["children"].get(k) != v for k, v in then["children"].items()):
        return False
    deciders, d, part = then.get("deciders") or {}, d or {}, str(unit).partition("part: ")[2]
    of = lambda ids: {k: v for k, v in deciders.items() if k.split("/", 1)[0] in ids}
    if d.get("rests_on") is not None and not set(d["rests_on"]) <= set(kids):
        return False
    # …a decided_by answer on the criteria it names, what it says decides it: resting on every decider, it went with a
    # rewrite of a sibling it never named
    if d.get("kind") == "decided_by" and (named := pool_named([tuple(k.split("/", 1)) for k in deciders],
                                                              d.get("decided_by") or ())):
        rest = {k: deciders[k] for k in map("/".join, named)}
    elif d.get("rests_on") is not None:
        rest = of(d["rests_on"])
    elif part:          # …a part's on its own: answers on the others went with one child's repair (dev graph, 2026-12-04)
        rest = of({part})
    elif not deciders and d.get("children"):
        return bool(set(d["children"]) & set(kids))
    else:
        rest = deciders
    # …a set resolved to nothing rests on nothing, and would stand over any rewrite: it rests on every decider
    return all(now.get("deciders", {}).get(k) == v for k, v in (rest or deciders).items())


def _about(read, unit: str) -> "dict | None":
    """What a finding on `unit` — `criterion: <name>`, `conflict: <side ids>`, `part: <child id>`, `goal` — reads of a
    review's `read` (`review_read`): the node's context with, for a criterion, its text and pins and each child mapped
    to it, that child's criteria and pre-fill; for a conflict, each side's criteria — the node's own where the side is
    the node; for an obligation, the criteria that can decide it — its witness's pool, the node's own and its mapped
    children's, a part's own with them —, and for a part's its goal. None with no read on record."""
    if read is None:
        return None
    kids = read.get("children") or {}
    mapped = lambda name: sorted({c for n, c in read.get("covers") or () if name is None or n == name})
    criteria_of = lambda i: read["criteria"] if i == read["node"] else (kids.get(i) or {}).get("criteria")
    kind, _, thing = unit.partition(": ")
    if kind == "criterion":
        return {"context": read["context"], "criterion": read["criteria"].get(thing),
                "children": {i: [criteria_of(i), (kids.get(i) or {}).get("prefill")] for i in mapped(thing)}}
    if kind == "conflict":
        return {"context": read["context"], "sides": {i: criteria_of(i) for i in thing.split(", ") if i}}
    # …an obligation's deciders are its witness's pool: what decided it, which its answer rests on
    return {"context": read["context"], **({"part": (kids.get(thing) or {}).get("goal")} if kind == "part" else {}),
            "deciders": deciders(read, thing if kind == "part" else None)}


def deciders(read: dict, part=None) -> dict:
    """{`node/criterion`: its text and pins} of the split `read`'s `witness_pool` for `part` — what an obligation is
    decided over (`critic.runner._decide`), what an answer to it rests on (`_about`) and what its part's reading is
    re-checked over (`critic.runner._parts_undecided`)."""
    of = lambda n: read["criteria"] if n == read["node"] else read["children"][n]["criteria"]
    return {f"{n}/{c}": of(n)[c] for n, c in witness_pool(read, part)}


def _findings(rec: dict) -> list[tuple[str, str, "dict | None", str]]:
    """(key, what, about, unit) for every finding of a stored review (`_finding_names`), with what its question reads of the
    review's read (`_about`)."""
    read = rec.get("read")
    return [(k, what, lean(_about(read, unit)), unit) for k, what, unit in _finding_names(rec)]


def _finding_names(rec: dict) -> list[tuple[str, str, str]]:
    """(key, what, unit) for every finding of a stored review: its key, its kind and the thing it names (a criterion by
    name, a conflict by its sides' ids and its text, an obligation by its text), and the text it is about — the
    criterion, the conflict's sides, the part, or the node's goal. Apart from `_findings`: a key asked at every node a
    frontier walks digested every text the review read to drop it (31k digests, two thirds of a 965-node walk)."""
    out = [(str(v.get("criterion")), f"criterion: {v.get('criterion')}", f"criterion: {v.get('criterion')}")
           for v in rec.get("criteria_verdicts") or () if v.get("verdict") != CriticVerdict.SUFFICIENT]
    # A KEY NAMES ONE FINDING. Keyed on the participants alone, three separately reasoned conflicts
    # between the same two children were one key — and one four-word dispute closed all three at
    # once, with the record able to show only that a key had been answered (adversary, wave 25,
    # 2026-09-05: open findings went 13 → 10 on a single call). What distinguishes them is the
    # REASON, so the reason distinguishes the key; the first words of it are enough to be readable
    # and are handed back verbatim under `dispute_keys`, so nothing has to be typed from memory.
    _seen, conflicts = {}, []
    for c in rec.get("conflicts") or ():
        _base = "conflict: " + ", ".join(c.get("between") or ())
        _n = _seen[_base] = _seen.get(_base, 0) + 1
        _why = " ".join(str(c.get("why") or "").split())[:60]
        sides = "conflict: " + ", ".join(sorted({side_id(x) for x in c.get("between") or ()}))
        # …and what it is, its sides and its text: another conflict between the same sides is another finding
        text = " ".join(str(c.get("why") or "").split()).lower()
        conflicts.append((_base if _n == 1 and not _why else f"{_base} — {_why or _n}",
                          f"{sides} — {text}" if text else sides, sides))
    # …and its key tells apart what its identity does: two that share the readable first words get their text's digest,
    # or an answer to one settled the other by its key (critic over 789fc9bf)
    texts: dict = {}
    for k, what, _ in conflicts:
        texts.setdefault(k, set()).add(what)
    out += [(f"{k} #{digest(what)[:6]}" if len(texts[k]) > 1 else k, what, sides) for k, what, sides in conflicts]
    out += [(undecided_key(g), undecided_key(g), f"part: {g['part']}" if g.get("part") else "goal")
            for g in rec.get("undecided_obligations") or ()]
    return out
