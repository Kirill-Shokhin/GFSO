"""What the repairs took out of the parts' descriptions, and what they may not take. The plan's own words in a part's text
secure nothing (§2.4) and are its planner's to cut; the person's are not (§8.3, FM-1.f), and only a reading of his words
tells the two apart: a sentence leaves on two readings of them as not stating it (`_Agreement.described`), and any other
answer keeps it where it stood, a finding on it holding the go. Texts are compared by identity (`as_demanded`), never by
the words they share: «code 1» and «code 0» share all but one. A part that left is asked of the same way, once, over the plan
the rounds leave (`_Agreement.heard_again`)."""
from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher

from gfso.core.graph.review import STILL_ADMITTED, UNDECIDED, digest, finding_reasons, pieces_of, undecided_head, undecided_line, undecided_named
from gfso.core.protocol.invariants import as_demanded
from gfso.critic.runner import OWN_WORDS

#: the review's keys: the sentences cut from the parts, those kept against a repair, those whose finding a check ended, those whose
#: finding the person's note ended though they stand, those an earlier build listed unread with their part, and the parts that
#: left, as they last stood: one given again is compared with that
CUT, KEPT, ENDED, GIVEN_UP, LEFT, GONE = ("cut_from_parts", "kept_in_parts", "ended_by_a_check", "given_up_by_a_note",
                                          "left_with_its_part", "parts_that_left")
#: why a sentence is kept: the first two are answers, and stand; the last is none (⊥, §2.3), and is asked again
STATED, DIFFER, NO_ANSWER = ("the person's words state or plainly imply it", "the readings of the person's words differ on it",
                             "a reading of the person's words gave no answer on it")
UNSIGNED = ("a note not recorded as yours does not withdraw it: a change asked through an agent not signed in as you stands "
            "beside it until you sign that note")


def _keys(text) -> list:
    """The sentences of `text` as they are compared."""
    return [as_demanded(s) for s, _ in pieces_of(str(text or ""))[1]]


def stands_whole(text: str, within: str) -> bool:
    """Whether every sentence of `text`, and it has one, is a sentence of `within`."""
    had = _keys(text)
    return bool(had) and set(had) <= set(_keys(within))


def parts_by_id(spec: dict) -> dict:
    """{(id, which of that id): part} of a spec, in order."""
    seen, out = Counter(), {}
    for k in spec.get("subtasks") or ():
        out[(i := str(k.get("id")), seen[i])] = k
        seen[i] += 1
    return out


def _surplus(of: list, over: list) -> list[int]:
    """The places in `of` of what stands there more times than in `over`: where a sentence repeats, first the places the
    two texts do not hold in one order."""
    more = Counter(of) - Counter(over)
    held = {m.a + i for m in SequenceMatcher(None, of, over, autojunk=False).get_matching_blocks() for i in range(m.size)}
    out = []
    for i in sorted(range(len(of)), key=lambda i: (i in held, i)):
        if more[of[i]] > 0:
            more[of[i]] -= 1
            out.append(i)
    return sorted(out)


def _text(lead: str, sentences: list) -> str:
    """The text of `sentences`, each with what parts it from the next, that reads back as those sentences: a blank line parts
    two its reader would take for one — a line with no stop, the next beginning in lower case."""
    want, out = [as_demanded(s) for s, _ in sentences], lead
    for i, (s, sep) in enumerate(sentences):
        read = i + 1 == len(want) or _keys(s + sep + sentences[i + 1][0]) == want[i:i + 2]
        out += s + (sep if read else sep.rstrip() + "\n\n")
    return (out if _keys(out) == want else lead + "\n\n".join(s for s, _ in sentences)).strip()


def _without(sentences: list, out) -> list:
    """`sentences` less those at the places `out`, what the last of a line or of a `;` string ended in ending the one before it."""
    kept: list = []
    for i, (s, sep) in enumerate(sentences):
        if i not in out:
            kept.append([s, sep])
        elif kept and not sep.startswith(";") and (kept[-1][1].startswith(";") or "\n" in sep):
            kept[-1][1] = sep
    return kept


def marked(text: str, key: str) -> str:
    """`text`, the sentence marked wherever it stands."""
    lead, sentences = pieces_of(text)
    return lead + "".join((f"⟦{s}⟧" if as_demanded(s) == key else s) + sep for s, sep in sentences)


class Rewritten:
    """The description of a part as a repair or a fold wrote it, `now`, over the one that stood, `was`: `out`, {as compared: as
    written} of each sentence that stands fewer times than it did, and `wrote`, those that stand more."""

    def __init__(self, was: dict, now: dict):
        self.was, self.now, self.id = str(was.get("description") or ""), str(now.get("description") or ""), str(now.get("id"))
        self.name = str(now.get("name") or self.id)
        self._old, self._new = pieces_of(self.was)[1], pieces_of(self.now)[1]
        self._had, self._has = _keys(self.was), _keys(self.now)
        self._gone, self._came = _surplus(self._had, self._has), _surplus(self._has, self._had)
        self.out = {self._had[i]: " ".join(self._old[i][0].split()) for i in self._gone}
        self.wrote = [" ".join(self._new[i][0].split()) for i in self._came]

    def still(self, key: str) -> int:
        """How many times the sentence stands in the text the repair wrote."""
        return self._has.count(key)

    def stood(self, key: str) -> str:
        """The text before the repair, the sentence marked at every place it stood: which of two alike the repair took out, no rule tells."""
        return marked(self.was, key)

    def description(self, cut, held: bool) -> str:
        """The repair's text, byte for byte — or, where the part holds a kept sentence (`held`), the text before the repair less
        the sentences `cut`, then what the repair wrote, in its order: no sentence takes a kept one's place, no heading stands over it."""
        if not held:
            return self.now if self.now.strip() or not self.out else self.name
        out, wrote = {i for i in self._gone if self._had[i] in cut}, [self._new[i] for i in self._came]
        if not out and not wrote:
            return self.was
        stay = _without(self._old, out)
        if stay and wrote:
            stay[-1] = [stay[-1][0], stay[-1][1].rstrip() + "\n\n"]
        return _text(pieces_of(self.was)[0], [*stay, *wrote])


class Said:
    """What the person said of a plan: the request, and the file's `notes` recorded as his; another's note is no word of his."""

    def __init__(self, notes=()):
        # …a note that only repeats the plan's findings says nothing (`own_words`)
        self._his = [x for n in notes if n.get("his") and (x := str(n.get("words", n["note"])).strip())]
        self._others = [n["note"] for n in notes if not n.get("his")]

    def over(self, request: str) -> str:
        """The words a reading is of: the request and his notes, in order."""
        return digest([request, self._his])

    def after(self, words: str | None, request: str) -> list:
        """His notes since a reading of `words`; none where they are not the words as they stand, less some notes."""
        at = next((i for i in range(len(self._his), -1, -1) if digest([request, self._his[:i]]) == words), len(self._his))
        return self._his[at:]

    def noted(self) -> str:
        """The notes as the reader of his words is shown them, another's apart: it may add a demand and withdraws none."""
        return "\n\n".join(f"## {head}\n" + "\n".join(f"- {x}" for x in xs) for head, xs in (
            ("THEIR LATER NOTES, in order: a later one overrides an earlier word of theirs", self._his),
            ("NOTES NOT RECORDED AS THEIRS: one may add a demand; none withdraws, changes or overrides a word of theirs above",
             self._others)) if xs)


class Cuts:
    """What the repairs of one plan did to its parts' sentences, from the `review` its file carries to the next (`into`):
    `cut`, each {part, sentence, forbade}; `kept`, each an open finding (`held`): {part, sentence, why, forbade, written,
    until, words, stood}, `words` what of the person's was read, `stood` the text it stood in, marked; `ended`, those a check was
    found to refuse, with the criteria that did, as they stood (`over`); `given_up`, those his note ended that still stand; and
    `left`, those of a part that went before its sentences were read. A kept one's answer is its record, its finding open or ended: it stands until a note of his
    is read to withdraw or change the demand. A «not stated» is recorded nowhere, each taking out needing its own, nor is a silence.
    `gone`: the parts that left, as they last stood, with which one given again is compared; `said`: his words; `findings`, what a review last
    found open."""

    def __init__(self, review: dict | None = None, notes=()):
        self.cut, self.kept, self.ended, self.given_up, self.left, self.findings = (
            [dict(x) for x in (review or {}).get(k) or ()] for k in (CUT, KEPT, ENDED, GIVEN_UP, LEFT, "undecided_obligations"))
        self.said = Said(notes)
        self._let_go: tuple[list, list] = [], []        # …what of `kept` and `ended` a cut ended: back where the plan is not as cut
        self.gone = self._shown((review or {}).get(GONE) or ())
        # …of them, each (part, as compared) since cut: that taking out had its two readings, and the text it is shown in stays whole
        self.settled_of_gone = {(x["part"], k) for x in self.cut if not x.get("still_stands") and not self._of(x["part"], k := as_demanded(x["sentence"]))}
        self.ended_by_him: list = []                    # …(part, sentence) whose finding his notes ended in these rounds
        self._asked: set = set()                        # …the kept sentences these rounds put to his words,
        self._stands: set = set()                       # …and those whose record stands on a silence about his note
        self.began: dict | None = None                  # …the plan these rounds first took a step from

    def since(self, part: str, key: str, request: str) -> list:
        """The notes of his that came after the answer that keeps the sentence."""
        return self.said.after(self._of(part, key).get("words"), request)

    def _of(self, part: str, key: str) -> dict:
        """The entry of a sentence kept in `part`, its finding open or ended; {} for none."""
        return next((x for x in (*self.kept, *self.ended) if _is(x, part, key)), {})

    def awaits_his_note(self, part: str, key: str, request: str) -> bool:
        """Whether an answer keeps the sentence and his notes since have not been asked of it."""
        return self._of(part, key).get("why", NO_ANSWER) != NO_ANSWER and bool(self.since(part, key, request))

    def recorded(self, part: str, key: str, words: str) -> str | None:
        """Why the sentence was kept in `part` on an answer over these `words`; None: no answer on record keeps it."""
        x = self._of(part, key)
        return x["why"] if x and x["why"] != NO_ANSWER and (x["words"] == words or (part, key) in self._stands) else None

    def answered(self, part: str, key: str, words: str | None) -> None:
        """His notes since the sentence was kept were read not to touch it: its record stands, over his `words` as they are now —
        None, the reading gave no answer: it stands for these rounds, and the notes are asked about again."""
        if words is None:
            self._stands.add((part, key))
        else:
            self._of(part, key)["words"] = words

    def holds(self, part: str, text: str) -> bool:
        """Whether a sentence of `text`, the description of `part`, is one kept there."""
        return any(self._of(part, k) for k in _keys(text))

    def keep(self, part: Rewritten, key: str, why: str, words: str, node: str) -> None:
        """The sentence stays in `part` against its repair, an open finding. A silence changes no answer it had of earlier words."""
        was, stood = self._of(part.id, key), part.stood(key)
        why, words = (was["why"], was["words"]) if was and (why == NO_ANSWER or (part.id, key) in self._stands) else (why, words)
        if was and (part.was.count(was["sentence"]) < 2 or stood in was["stood"]):
            stood = was["stood"]
        elif was:           # …one more of its places in the text: the finding is of each
            stood = f"{was['stood']}\n\n{stood}"
        self.given_up = [x for x in self.given_up if not _is(x, part.id, key)]
        self._drop(part.id, key)
        self._asked.add((part.id, key))
        self.kept.append({"part": part.id, "sentence": part.out[key], "why": why,
                          "forbade": was.get("forbade") or self._forbade(node, part.id, key),
                          "written": list(dict.fromkeys([*was.get("written", ()), *part.wrote])), "until": UNSIGNED, "words": words, "stood": stood,
                          **({"told": was["told"]} if was.get("told") and stood == was["stood"] else {})})

    def take(self, part: Rewritten, key: str, node: str, request: str) -> str:
        """The sentence is cut from `part`, listed with the result it forbade — and with the note of his that gave it up, where it was kept."""
        forbade, still = self._forbade(node, part.id, key), part.still(key)
        notes = self.since(part.id, key, request)
        self._cut(part.id, part.out[key], forbade, still, notes)
        self.ended_by_him += [(part.id, part.out[key])] * bool(notes)
        self._asked.add((part.id, key))
        if not still:
            for rows, gone in zip((self.kept, self.ended), self._let_go):
                gone += [x for x in rows if _is(x, part.id, key)]
            self._drop(part.id, key)
        return forbade

    def _cut(self, part: str, sentence: str, forbade: str, still: int = 0, notes=()) -> None:
        self.cut, self.given_up = ([x for x in xs if not _is(x, part, as_demanded(sentence))] for xs in (self.cut, self.given_up))
        self.cut.append({"part": part, "sentence": sentence, "forbade": forbade, **({"still_stands": still} if still else {}),
                         **({"given_up_by": "\n".join(notes)} if notes else {})})

    def _drop(self, part: str, key: str) -> None:
        for rows in (self.kept, self.ended):
            rows[:] = [x for x in rows if not _is(x, part, key)]

    def _forbade(self, node: str, part: str, key: str) -> str:
        """The result the sentence forbade: a finding's that names it, the one listed of it before, else that it states none."""
        return next((_result(g) for g in self.findings if _names(g, node, key)), None) or next(
            (x["forbade"] for x in (*self.kept, *self.ended, *self.cut) if _is(x, part, key)), OWN_WORDS)

    def _shown(self, gone) -> dict:
        """{(id, which of that id): the part} of those the file says left. Of a part whose sentences an earlier build listed unread, those are all
        the file has."""
        unread: dict = {}
        for x in self.left:
            unread.setdefault(x["part"], []).append((x["sentence"], ".\n\n"))
        return {(p, 0): {"id": p, "name": p, "description": _text("", xs)} for p, xs in unread.items()} | {(g["id"], g.get("which", 0)): g for g in gone}

    def went(self, was: dict, now: dict) -> None:
        """The parts of the plan `was` that `now` has not are gone, as they last stood: what left with them is asked once, over
        the plan the rounds leave (`left_with`). `now` is what one step made of `was`: a repair, a fold, or the build — a split the
        admission refuses is not built, and no repair took its parts out."""
        self.began, there = self.began or was, parts_by_id(now)
        for at, k in parts_by_id(was).items():
            if at not in there:
                self.gone[at] = {"id": at[0], "name": str(k.get("name") or at[0]), "description": str(k.get("description") or ""),
                                 **({"which": at[1]} if at[1] else {})}
                self.settled_of_gone = {x for x in self.settled_of_gone if x[0] != at[0]}

    def left_with(self, spec: dict) -> list:
        """The parts that left and are not in the plan `spec` the rounds leave, whichever round took them out — a sentence that stood in another part then
        may stand in none now — each with its sentences that stand word for word in no part of it, were not cut since and no record keeps (`out`)."""
        stand, there, gone = _stand(spec), parts_by_id(spec), []
        for part in (g for at, g in self.gone.items() if at not in there):
            p = Rewritten(part, {**part, "description": ""})
            p.out = {k: s for k, s in p.out.items() if (p.id, k) not in self.settled_of_gone}
            # …a cut of what the part said again before it left is no cut
            self.cut = [x for x in self.cut if x["part"] != p.id or x.get("still_stands") or as_demanded(x["sentence"]) not in p.out]
            p.out = {k: s for k, s in p.out.items() if not any(k in n for n in stand.values()) and not self._of(p.id, k)}
            gone.append(p)
        return gone

    def pins_one(self, node: str, criterion: dict, spec: dict) -> bool:
        """Whether `criterion` of the part `node` is asked by a sentence kept there, its finding open or ended — or kept in a
        part since gone from `spec`: sent away, what a repair may not cut it could not pin (§12.16 (ii))."""
        return _quotes((*self.kept, *self.ended), node, criterion, spec)

    def pinned_what_left(self, node: str, criterion: dict, spec: dict) -> bool:
        """Whether `criterion` of `node` is asked by a sentence since cut from it."""
        return _quotes(self.cut, node, criterion, spec)

    def settled(self, spec: dict) -> "Cuts":
        """These cuts over the plan as it is written, `spec`: a sentence that stands there after all — its cut's round built no
        plan — is kept as it was."""
        stand = _stand(spec)
        for rows, gone in zip((self.kept, self.ended), self._let_go):
            rows += [x for x in gone if stand.get(x["part"], {}).get(k := as_demanded(x["sentence"])) and not self._of(x["part"], k)]
        return self

    def reopen(self, root: str, moved) -> None:
        """The ended findings of which `moved` — given them, each with the criteria that refused it — says one is gone or changed are open again."""
        at = {(g["part"], as_demanded(g["stated_by"])) for g in moved([{**self._finding(root, x), "over": x["over"]} for x in self.ended])}
        back = [x for x in self.ended if (f"{root}.{x['part']}", as_demanded(x["sentence"])) in at]
        self.ended = [x for x in self.ended if x not in back]
        self.kept += [{k: v for k, v in x.items() if k != "over"} for x in back]

    def unheard(self, request: str, spec: dict) -> tuple[list, list]:
        """The kept sentences to be asked of again though no repair took them out, not asked in these rounds, each (part, as compared):
        (those his later notes may have touched, those kept on no answer that stand in no part of `spec`)."""
        stand, open_ = _stand(spec), [(x["part"], as_demanded(x["sentence"])) for x in self.kept]
        silent = [(p, k) for p, k in open_ if self._of(p, k)["why"] == NO_ANSWER and not any(k in n for n in stand.values())]
        fresh = lambda at: at not in self._asked and at not in self._stands                    # noqa: E731
        return ([at for at in open_ if fresh(at) and at not in silent and self.since(*at, request)], list(filter(fresh, silent)))

    def place(self, part: str, key: str) -> tuple:
        """(as written, its part, the text it stood in, marked) of a kept sentence, as a reader is shown it."""
        x = self._of(part, key)
        return x["sentence"], part, x["stood"]

    def heard(self, part: str, key: str, why: str | None, request: str, spec: dict) -> None:
        """The kept sentence was read again: `why` it is kept, None where his words twice do not state it — its finding ends, listed as given
        up by his note where the sentence stands, and as cut where it stands in no part."""
        x = self._of(part, key)
        if why is None:
            notes, row = self.since(part, key, request), {"part": part, "sentence": x["sentence"], "forbade": x["forbade"]}
            self._drop(part, key)
            self.ended_by_him += [(part, x["sentence"])] * bool(notes)
            if any(key in n for n in _stand(spec).values()):
                self.given_up = [y for y in self.given_up if not _is(y, part, key)] + [{**row, "given_up_by": "\n".join(notes)}]
            else:
                self._cut(*row.values(), notes=notes)
        elif why != NO_ANSWER:
            x |= {"why": why, "words": self.said.over(request)}

    def _finding(self, root: str, x: dict) -> dict:
        """The entry `x` as a finding on its part."""
        node = f"{root}.{x['part']}"
        return {"part": node, "obligation": f"[{node}] {x['sentence']}", "admits": x["forbade"], "stated_by": x["sentence"], "kept": True,
                "stood": x["stood"],
                **({"told": x["told"]} if x.get("told") else {})}

    def held(self, root: str) -> list:
        """The kept sentences as findings on the parts of `root`, each with the clauses it was split into before."""
        return [self._finding(root, x) for x in self.kept]

    def with_kept(self, root: str, still: list, closed: list, found: list) -> list:
        """The findings `found` of a review with the kept sentences no check was found to refuse (`still`, of `held`) before them,
        each once; those one was (`closed`) are ended, with what ended them. One listed with no result of its own takes that of a finding that names it."""
        at = lambda gs: {(g["part"], as_demanded(g["stated_by"])): g for g in gs}               # noqa: E731
        of = lambda x: (f"{root}.{x['part']}", as_demanded(x["sentence"]))                      # noqa: E731
        now, shut = at(still), at(closed)
        self.ended += [{**x, "over": shut[of(x)]["over"]} for x in self.kept if of(x) in shut]
        self.kept = [{**x, **({"told": g["told"]} if (g := now[of(x)]).get("told") else {})} for x in self.kept if of(x) in now]
        for x in (x for x in self.kept if x["forbade"] == OWN_WORDS):
            x["forbade"] = next((_result(g) for g in found if _names(g, *of(x))), OWN_WORDS)
        same = lambda g: (g.get("part"), as_demanded(str(g.get("obligation", "")).removeprefix(f"[{g.get('part')}] "))) in now
        return [*self.held(root), *(g for g in found if not same(g))]

    def to_answer(self) -> str:
        """The kept sentences as a round is handed them; '' for none."""
        return ("\n\n# SENTENCES OF THE PARTS KEPT AGAINST A REPAIR: the person's words ask each, or may. A pinned check that refuses "
                "its result closes each: on a criterion of THAT part whose `asked` is the sentence word for word; at the root pin "
                "only what quotes the request, the one place for it where the plan has no parts. A sentence you wrote that "
                "contradicts one is yours to take out.\n"
                + "\n".join(f"- {x['part']}: «{x['sentence']}» — breaks if: {x['forbade']}; the sentence between ⟦ and ⟧ of: {' '.join(x['stood'].split())}"
                            for x in self.kept)) if self.kept else ""

    def into(self, review: dict, spec: dict) -> dict:
        """`review` with what holds of the plan `spec`: a sentence a later round wrote again is cut no more."""
        stand = _stand(spec)
        times = lambda part, s: stand.get(part, {}).get(as_demanded(s), 0)                     # noqa: E731
        as_now = lambda xs: [{**x, "written": [s for s in x["written"] if times(x["part"], s)]} for x in xs]
        here = lambda x: any(times(p, x["sentence"]) for p in stand)                            # noqa: E731
        # …one he gave up that stands no more is cut: it was read twice as not asked
        lists = {CUT: [x for x in self.cut if times(x["part"], x["sentence"]) <= x.get("still_stands", 0)]
                 + [x for x in self.given_up if not here(x)],
                 KEPT: as_now(self.kept), ENDED: as_now(self.ended), GIVEN_UP: list(filter(here, self.given_up))}
        named = {(x["part"], as_demanded(x["sentence"])) for xs in lists.values() for x in xs}
        lists[LEFT] = [x for x in self.left if not here(x) and (x["part"], as_demanded(x["sentence"])) not in named]
        lists[GONE] = [g for at, g in self.gone.items() if at not in parts_by_id(spec)]
        return {**review, **{k: v for k, v in lists.items() if v}}


def _stand(spec: dict) -> dict:
    """{part: how many times each sentence stands in its description} of a spec."""
    return {str(k.get("id")): Counter(_keys(k.get("description"))) for k in spec.get("subtasks") or ()}


def _quotes(rows, node: str, criterion: dict, spec: dict) -> bool:
    """Whether the `asked` of a part's `criterion` is, word for word, a sentence of `rows` — of that part, or of one gone from `spec`."""
    parts, asked = {str(k.get("id")) for k in spec.get("subtasks") or ()}, as_demanded(criterion.get("asked"))
    return node in parts and any(as_demanded(x["sentence"]) == asked and (x["part"] == node or x["part"] not in parts) for x in rows)


def _is(x: dict, part: str, key: str) -> bool:
    """Whether the entry `x` is of that sentence of that part."""
    return x["part"] == part and as_demanded(x["sentence"]) == key


def _names(g: dict, node: str, key: str) -> bool:
    """Whether the finding `g` is one of `node` and names the sentence: as the one it was read from, or as its own words."""
    own = str(g.get("obligation", "")).removeprefix(f"[{node}] ")
    return g.get("part") == node and bool(g.get("admits")) and key in (as_demanded(g.get("stated_by")), as_demanded(own))


def _result(g: dict) -> str:
    """The result a finding names, without what a round said of its re-check."""
    return str(g["admits"]).partition(STILL_ADMITTED)[2] or str(g.get("first_reading") or g["admits"])


def own_words(note: str, review: dict, more=()) -> str:
    """What `note` says of its own: less what of it repeats, word for word, a finding of the plan's `review`, which the answer over a held
    plan tells its reader to send back as the note, or a line of `more`, what else of the plan is so sent. Nothing repeated: the note as it is; words of his around one: it stays among them,
    marked as the plan's, for what he says of it is said of nothing without it."""
    gs, why = review.get("undecided_obligations") or (), finding_reasons(review)
    said = {*str(review.get("semantic_findings") or "").splitlines(), *(f"{k} — {w}" for k, w in why.items() if w), *undecided_named(review),
            *map(undecided_line, gs), *(k for k in why if k.startswith(UNDECIDED)),
            *(x for g in gs if g.get("part") for x in (undecided_head(g), str(g["obligation"]))), *more}
    whole, said = " ".join(note.split()), sorted((" ".join(x.split()) for x in said if x.strip()), key=len, reverse=True)
    # …a dash in any of its forms, as texts are compared everywhere (`as_demanded`): a copyist types a plain one
    repeated = "|".join(re.sub(r"\\?[‐‑‒–—−-]", "[‐‑‒–—−-]", re.escape(x)) for x in said) or r"(?!)"
    if not re.search(repeated, whole):
        return note
    return re.sub(repeated, lambda m: f"[quoted from the plan, no word of theirs: {m[0]}]", whole) if re.search(
        r"\w", re.sub(repeated, " ", whole)) else ""


def without_the_plans(words: str) -> str:
    """What `own_words` left of a note, less what it marked as the plan's: what a criterion may quote as asked."""
    return re.sub(r"\[quoted from the plan, no word of theirs: (?:[^\[\]]|\[[^\[\]]*\])*\]", "", words)


def cuts_told(review: dict, parts, held: bool) -> str:
    """What the repairs did to the parts' sentences, as the answer that hands the plan's file over says it; '' for nothing.
    `held`: the kept ones hold its go; `parts`, those of the plan."""
    n, given = {k: len(review.get(k) or ()) for k in (CUT, KEPT, LEFT)}, len(review.get(GIVEN_UP) or ())
    return (f" Of the parts' descriptions, repairs cut {n[CUT]} sentence(s) read twice as not asked (review.{CUT}), {n[KEPT]} "
            f"stand(s) kept against a repair (review.{KEPT}), and {n[LEFT]} left with a part that went, not "
            f"read against their words (review.{LEFT}): name each to them."
            + (f" {given} more stand(s) in the text and hold(s) nothing, given up by a note of theirs (review.{GIVEN_UP})." if given else "")
            + (lifts_told(review, parts) if held else "")
            ) if given or any(n.values()) else ""


def lifts_told(review: dict, parts) -> str:
    """What lifts the hold of the sentences the plan file's `review` keeps, by the plan's `parts`; '' where it keeps none."""
    kept = review.get(KEPT) or ()
    asked = [x for x in kept if not parts and x["why"] == STATED]
    said = ((kept if parts else (), "a check that refuses its result, on a criterion of its part — of any, where its own has gone — whose "
                                    "`asked` is that sentence, ends it, or the person's own go over it, their reason recorded"),
            (asked, "a check of the goal that quotes their words and refuses its result ends it, or the person's own go over it, their reason recorded"),
            ([x for x in kept if not parts and x not in asked],
             "whether their words ask it is in doubt, and the person's own go over it, their reason recorded, lifts it, or a note of theirs that settles it"))
    return "".join(f" The go is held by {', '.join('«' + x['sentence'] + '»' for x in xs)}: {how}." for xs, how in said if xs)
