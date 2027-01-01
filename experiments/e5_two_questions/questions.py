"""Whether a text a repair takes out of a plan may leave it, by two questions the product does not ask: the first goes from the
text to the person's words (`first_question.txt`), the second from a result without it to them (`second_question.txt`). A
demand of his read as not his is an unwritten criterion no check sees again (§8.3, FM-1.f), the plan's own read as his only
holds a go (§8.4): so the text leaves on both answers alone (`settled`), and doubt, silence and a copy that stands nowhere keep it.

What the product already does is asked of it: the parser and the retry (`complete_structured`), the asking once more
(`_answers_on`), his words and his notes (`Said`), a sentence in its place (`marked`, `_stands`), a line of the goal (`shown`),
the admission (`refusal`), the witness (`_witness`)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import gfso.decompose as d
from gfso.config import ROOT_ID
from gfso.core.graph.projection import input_files
from gfso.core.graph.review import DOCUMENTS_NAMED
from gfso.core.protocol.invariants import as_demanded
from gfso.core.types import Stage
from gfso.critic import runner
from gfso.decompose.cuts import Said, parts_by_id, stands_whole
from gfso.decompose.goal_cuts import Line, criterion_of, lines, refusal, shown
from gfso.decompose.planning import scratch

HERE = Path(__file__).resolve().parent
FIRST, SECOND = "first_question.txt", "second_question.txt"
YES, NO, CANNOT_TELL = "yes", "no", "cannot tell"

_TEXT, _ANSWER = {"type": "string"}, {"enum": [YES, NO, CANNOT_TELL]}
_LIST = lambda *keys: {"type": "array", "items": {"type": "object", "required": list(keys), "properties": dict.fromkeys(keys, _TEXT)}}    # noqa: E731
_BOTH = {"otherwise": _LIST("words", "gives_up", "stated_by"), "withdrawn": _LIST("words", "gives_up"), "remains": _LIST("demand", "stated_by")}
_OWN = {FIRST: {"his_words": _TEXT, "asked": _ANSWER}, SECOND: {"result": _TEXT, "undone": _TEXT, "whole": _ANSWER}}
#: the field that says each question's answer, and the one answer that lets a text go
_SAYS = {FIRST: ("asked", NO), SECOND: ("whole", YES)}
_ANSWERED, _LACKS = "answered", "lacks a field"     # …the field `_answers_on` reads, and the mark of an item that is no whole answer

#: why a text stays
HIS, DOUBT, SILENT = "the person's words ask it", "whether the person's words ask it cannot be told", "a question gave no answer on it"
CONTRADICTS, NOWHERE = "an answer on it contradicts itself", "words copied as the person's stand neither in the request nor in a note of theirs"
UNDONE, LEFT_OVER = "a result without it leaves words of theirs undone", "a demand of theirs that is left in it is not restated"
NOT_WHOLE = "an answer that would let it go lacks a field it must fill"
APART, NOT_REFUSED = "the two answers on it do not copy the same", "no check of the criterion named in its place is found to refuse a result that breaks it"


def text_of(question: str, goal: bool) -> str:
    """The question as it is sent: its lines, less those marked as asked only of the other kind of text."""
    rows = [re.fullmatch(r"(?:\[(part|goal)\] )?(.+)", x) for x in (HERE / question).read_text(encoding="utf-8").splitlines()]
    return "\n".join(m[2] for m in rows if m[1] in (None, "goal" if goal else "part"))


def schema_of(question: str, goal: bool) -> dict:
    fields = {"n": {"type": "string", "description": "the sentence's number in the list"}, **_BOTH,
              **({"stands_in": _TEXT} if goal else {}), **_OWN[question]}
    return {"type": "object", "required": ["items"], "properties": {"items": {"type": "array", "items": {
        "type": "object", "required": list(fields), "properties": fields}}}}


def _fits(x, schema: dict) -> bool:
    """Is `x` whole by `schema`: every field it requires, each of its kind?"""
    if "enum" in schema:
        return x in schema["enum"]
    return {"string": lambda: isinstance(x, str), "array": lambda: isinstance(x, list) and all(_fits(y, schema["items"]) for y in x),
            "object": lambda: isinstance(x, dict) and all(k in x and _fits(x[k], schema["properties"][k]) for k in schema["required"])}[schema["type"]]()


@dataclass(frozen=True)
class Taken:
    """A text a repair took out: `said`, its words; `place`, where it stood; `part`, (its part's id, which of that id), or
    `criterion`, the goal's that said it, and its `line`."""
    id: str
    said: str
    place: str
    part: Optional[tuple] = None
    criterion: Optional[dict] = field(default=None, compare=False)
    line: Optional[Line] = None

    @property
    def goal(self) -> bool:
        return self.part is None


@dataclass
class Settled:
    """What the two answers decide of a text: whether it `leaves`, `why` it stays, the `result` the second question named as evidence, and the
    `findings` left open — {open: a demand in his words, in_place_of: the words of the text it changed} of one the plan lacks, {kept, write_anew, gave_up} of a text kept for what is left in it."""
    leaves: bool
    why: str = ""
    result: str = ""
    findings: list = field(default_factory=list)


def says(text: str, words: str) -> bool:
    """Do `words` stand in `text` word for word, as they are compared everywhere (`as_demanded`), and as no piece of a longer word or number?"""
    words = as_demanded(words)
    return bool(words) and re.search(rf"(?:^|(?<=[\s\"'`(\[])){re.escape(words)}(?=[\"'`)\].,;:!?]*(?:\s|$))", as_demanded(text)) is not None


def _same(a: str, b: str) -> bool:
    """Are two copies of the same words: does one hold the other?"""
    return says(a, b) or says(b, a)


class Standing:
    """What an answer is held against: his words as they now stand — the request and the `notes` recorded as his — and the plan as
    the repair leaves it, `left`."""

    def __init__(self, request: str, notes: list, left: dict):
        self.request, self.left, self.said = request, left, Said(notes)
        self._his = [request.partition(DOCUMENTS_NAMED)[0], *self.said.after(Said().over(request), request)]
        self._goal = left.get("root_criteria") or ()

    def his(self, words: str) -> bool:
        return any(says(x, words) for x in self._his)

    def states(self, copy: str) -> bool:
        """Is `copy` a sentence or a check of the plan that asks something: of a part's description, or of a goal's criterion a check decides?"""
        asked = as_demanded(copy).removeprefix("- ")
        return any(stands_whole(copy, str(k.get("description") or "")) for k in self.left.get("subtasks") or ()) or any(
            stands_whole(copy, str(c.get("description") or "")) or any(asked in (as_demanded(x), as_demanded(x).removeprefix("- "))
                                                                        for q in taken for x in (q.get("behaviour"), *_said({**c, "check": [q]})))
            for c in self._goal if (taken := _taken_checks(c)))

    def restates(self, x: Taken, r: dict) -> bool:
        """Does the demand `r`, left in `x`, stand word for word in a sentence of the same part as the repair leaves it?"""
        part = parts_by_id(self.left).get(x.part) or {}
        return says(x.said, r["demand"]) and says(r["stated_by"], r["demand"]) and stands_whole(r["stated_by"], str(part.get("description") or ""))

    def words(self, goal: bool, of: list) -> str:
        """What both questions are asked of: his words, and the plan; for lines of the goal (`of`) with the files the checks read."""
        files = input_files(criterion_of(c) for c in [*(x.criterion for x in of), *self._goal]) if goal else ""
        return "\n\n".join(x for x in (
            self.request, self.said.noted(), "# THE PLAN AS THE REPAIR LEAVES IT\n\n## THE GOAL'S CRITERIA\n" + "\n".join(
                f"«{c.get('name')}»\n" + "\n".join(f"   {s}" for s in shown(c)) for c in self._goal),
            *(f"## THE PART «{k.get('name') or k.get('id')}»\n{k.get('description') or ''}" for k in self.left.get("subtasks") or ()),
            files and f"# THE FILES THEIR CHECKS READ\n{files}") if x)

    def refused(self, llm, name: str, result: str) -> bool:
        """Does the witness find a check the admission takes of the goal's one criterion `name` to refuse `result`?"""
        named = [c for c in self._goal if c.get("name") == name]
        if len(named) != 1 or not (taken := _taken_checks(named[0])):
            return False
        clause = {"clause": result, "admits": result}
        finding = {"obligation": result, "told": [clause]}
        runner._witness(scratch(), None, llm, [finding], {runner._held(finding): [(ROOT_ID, criterion_of({**named[0], "check": taken}))]},
                        Stage.UNDECIDED_OBLIGATIONS)
        return bool(clause.get("_verdict", ((), ""))[0])


def _taken_checks(c: dict) -> list:
    return [q for q in c.get("check") or () if not refusal(c, q)]


def _said(c: dict) -> list[str]:
    return [x.said for x in lines({**c, "description": ""})]


def ask(llm, question: str, texts: list, at: Standing) -> dict:
    """{a text's id: the answers `question` gave on it}, those of a part in one call, those of the goal in another, and what a
    reply leaves out asked once more (`_answers_on`)."""
    got: dict = {}
    for goal in (False, True):
        if rows := {x.id: (x.said, x.place) for x in texts if x.goal is goal}:
            reader = _Whole(llm, rows, question, goal)
            d._answers_on(reader, at.words(goal, [x for x in texts if x.goal is goal]), rows,
                          (text_of(question, goal), d.OF_HIS_WORDS[1], reader.schema, _ANSWERED))
            got |= reader.got
    return got


class _Whole:
    """`llm` as `_answers_on` asks it. An item that says any answer is one on its sentence, whatever else it lacks (`_LACKS`): dropped, a «yes»
    short of one list gave way to the «no» beside it, or to the next call's. Only a sentence no item answers is asked of again."""

    def __init__(self, llm, rows: dict, question: str, goal: bool):
        self.llm, self.rows, self.schema, self.got = llm, rows, schema_of(question, goal), {}
        self.says, self.frees = _SAYS[question]

    def complete_structured(self, prompt: str, user: str, schema: dict) -> dict:
        out, left = self.llm.complete_structured(prompt, user, schema), [k for k in self.rows if k not in self.got]
        for y in (y for y in (out.get("items") if isinstance(out, dict) and isinstance(out.get("items"), list) else ()) if isinstance(y, dict)):
            if y.get(self.says) is None or not str(y[self.says]).strip():
                continue
            n, item = str(y.get("n", "")).strip(), self._item(y)
            of = [k for i, k in enumerate(left, 1) if n in (str(i), self.rows[k][0].strip())]
            # …one that lets go is of the sentence it names alone; one that does not, and names none of them, may be of any
            for k in of or (left if item[self.says] != self.frees else ()):
                self.got.setdefault(k, []).append(item)
        return {"items": [{"n": str(i), _ANSWERED: True} for i, k in enumerate(left, 1) if k in self.got]}

    def _item(self, y: dict) -> dict:
        """The item with every field of its schema: one it lacks empty, and an answer that is none of the three told as no telling."""
        fields = {k: v for k, v in self.schema["properties"]["items"]["items"]["properties"].items() if k != "n"}
        item = {k: y[k] if k in y and _fits(y[k], v) else [] if v.get("type") == "array" else "" for k, v in fields.items()}
        said = str(y[self.says]).strip().lower()
        item[self.says] = said if said in _ANSWER["enum"] else CANNOT_TELL
        return item if all(k in y and item[k] == y[k] for k in fields) else {**item, _LACKS: True}


# ── the rule ──

def _changed(a: dict) -> list:
    """Each place where the answer says his words changed the text or took it back."""
    return [*a["otherwise"], *a["withdrawn"]]


def _loose(x: Taken, answers: list, at: Standing) -> list[str]:
    """The demands left in the text that do not carry over: not copied by each of the `answers`, or standing in no sentence of its
    part — for a line of the goal, where no criterion is named in its place."""
    return [r["demand"] for a in answers for r in a["remains"]
            if not (a["stands_in"].strip() if x.goal else at.restates(x, r)) or not all(any(_same(r["demand"], o["demand"]) for o in b["remains"]) for b in answers)]


def keeps(x: Taken, question: str, answers: list, at: Standing) -> Optional[str]:
    """Why what one question said of the text keeps it; None: on that question it may leave."""
    if not answers:
        return SILENT
    a = answers[0]
    if any(b != a for b in answers):
        return CONTRADICTS
    (says_it, free), against = _SAYS[question], a["his_words" if question == FIRST else "undone"]
    said = a[says_it]
    if said == CANNOT_TELL:
        return DOUBT
    if said != free:
        return UNDONE if question == SECOND else HIS if at.his(against) else NOWHERE
    if a.get(_LACKS):
        return NOT_WHOLE
    if against.strip() or question == SECOND and not a["result"].strip() or a["remains"] and not _changed(a):
        return CONTRADICTS
    return NOWHERE if not all(at.his(c["words"]) for c in _changed(a)) else LEFT_OVER if _loose(x, [a], at) else None


def settled(x: Taken, first: list, second: Optional[list], at: Standing, refused: Callable[[str, str], bool]) -> Settled:
    """The rule: a text leaves only where the `first` question's answer and the `second`'s each let it (`keeps`), and both copy the same
    of what his words now ask otherwise and of what is left in it; a line of the goal whose demand stands elsewhere, only
    where both name one criterion and a check of it is found to refuse the result that breaks the line (`refused`). `second`: None where the first alone kept the text."""
    why = keeps(x, FIRST, first, at) or keeps(x, SECOND, second or [], at)
    one, two = (xs[0] if xs and all(y == xs[0] for y in xs) else None for xs in (first, second))
    answers = [a for a in (one, two) if a]
    if why is None:
        named = {a["stands_in"].strip() for a in answers} if x.goal else {""}
        why = (APART if len(named) > 1 or not _alike(one, two) else LEFT_OVER if _loose(x, answers, at) else
               NOT_REFUSED if named != {""} and not refused(*named, two["result"]) else None)
    return Settled(why is None, why or "", two["result"].strip() if two else "",
                   _open([*first, *(second or ())], at) + (_kept(x, answers, at) if why else []))


def _alike(one: dict, two: dict) -> bool:
    """Does each answer copy, of his words that now ask otherwise, what the other does?"""
    return all(any(_same(c["words"], o["words"]) for o in b["otherwise"]) for a, b in ((one, two), (two, one)) for c in a["otherwise"])


def _open(answers: list, at: Standing) -> list[dict]:
    """Each place where an answer says his words now ask otherwise, in those words, unless every answer names for that same place — his
    words and the text's both the same — what of the plan states it. Each by itself: what states one of two demands of one note states that one alone."""
    def stated(c: dict) -> bool:
        there = [[o for o in a["otherwise"] if _same(o["words"], c["words"]) and _same(o["gives_up"], c["gives_up"])] for a in answers]
        return all(os and all(at.states(o["stated_by"]) for o in os) for os in there)
    new = [{"open": c["words"], "in_place_of": c["gives_up"]} for a in answers for c in a["otherwise"] if at.his(c["words"]) and not stated(c)]
    return [x for i, x in enumerate(new) if x not in new[:i]]


def _kept(x: Taken, answers: list, at: Standing) -> list[dict]:
    """The finding of a text kept for a demand left in it: what must be written anew, and what he gave up."""
    anew = list(dict.fromkeys(_loose(x, answers, at)))
    gave_up = list(dict.fromkeys(c["gives_up"] for a in answers for c in _changed(a)))
    return [{"kept": x.said, "write_anew": anew, "gave_up": gave_up}] if anew and gave_up else []


def in_turn(llm, texts: list, at: Standing) -> dict:
    """{a text's id: what is settled of it}: the first question on every one, the second, in a call that shows no answer of the first,
    on those it does not keep."""
    first = ask(llm, FIRST, texts, at)
    second = ask(llm, SECOND, [x for x in texts if keeps(x, FIRST, first.get(x.id, []), at) is None], at)
    return {x.id: settled(x, first.get(x.id, []), second.get(x.id), at, lambda name, result: at.refused(llm, name, result)) for x in texts}
