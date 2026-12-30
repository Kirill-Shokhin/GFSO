"""What the repairs of a plan take from its goal's criteria, and what they may not. While the goal is not issued its criteria
are the planner's draft of the person's words (§17.4): a demand beyond what the goal needs lies in them and may be cut
(§6.7), one his words state may not (§8.3, FM-1.f), and only a reading of his words tells the two apart (`GoalCuts.settle`).

A criterion is its LINES — its words, and each check the admission takes — and a line stands where some criterion of the goal
says it, by identity: never by what two texts share, by a label, or by what a reply left blank. A check the admission refuses
is no line: no goal that starts can hold it. An answer that keeps a line is on record by his words and the line, and stands
until he says more; one that lets it go is never used twice; no answer is no answer."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, replace
from typing import Callable, Optional

from gfso.core.graph.projection import pinned_lines, probe_view
from gfso.core.graph.review import digest
from gfso.core.protocol.invariants import as_demanded
from gfso.core.protocol.procedure import admission_defects
from gfso.core.types import Criteria, Probe
from gfso.critic.runner import criterion_digest
from gfso.decompose.cuts import DIFFER, NO_ANSWER, STATED, Said
from gfso.observe import bound_of

#: the review's keys in the plan's file: the cuts he is shown, the goal they are counted from, the lines kept against a
#: repair with the record of each answer that kept one, the findings a change of the goal left open, what was not read
CUTS, BASE, KEPT, FINDINGS, NOT_READ, REFUSED = (
    "goal_cuts", "goal_base", "goal_kept", "goal_findings", "not_read", "goal_refused")
#: …and the clauses read as not asked that stand in the words of its criteria: they hold nothing
UNASKED = "goal_unasked"
READINGS = 3        # …of one question, in one try
CUT = "read twice as not asked by the person's words: cut"
CHANGED = "changed: read twice as not asked by the person's words, and the readings found nothing given up"
NO_RECORD = "changed outside a repair: no reading of it is on record"
UNTIL = ("a note recorded as the person's has it read anew; any other note does not (`act_as(name='user')`, then "
         "`refine_plan(plan=<this file>, note=<what they give up>)`)")
UNTIL_UNREAD = "no reading answered; the next round that tries it asks again"
UNADMITTED = "not read: the admission refuses the plan as it stands"
NOTHING = "decides nothing"


@dataclass(frozen=True)
class Line:
    """One line of a criterion: `id` what it is compared by, `said` as it is shown, `bound` the most seconds its run may take."""
    id: str
    said: str
    bound: float = 0


def criterion_of(c: dict) -> Criteria:
    """A spec's criterion as the admission and the reading of its clauses (`unpinned_clauses`) read it: its name, its
    words, the words it states and its checks."""
    return Criteria(str(c.get("name", "")), str(c.get("description") or ""), asked=c.get("asked"),
                    check=tuple(Probe.of(p) for p in c.get("check") or ()))


def refusal(c: dict, check: dict) -> str:
    """Why the admission refuses `check`, asked of the criterion `c` with that check alone; '' where it takes it."""
    return "; ".join(admission_defects([criterion_of({**c, "check": [check]})]))


def admitted(c: dict) -> bool:
    """Whether the admission takes the criterion `c` whole."""
    return not admission_defects([criterion_of(c)])


def _words(text) -> Line:
    return Line("words:" + digest(as_demanded(str(text or ""))), " ".join(str(text or "").split()))


def _check(check: dict) -> Line:
    """A check by what it runs and what decides it — its behaviour is its author's label, compared by nothing."""
    p = Probe.of(check)
    return Line("check:" + digest(json.dumps([p.command, p.expect, p.exact, p.procedure, probe_view(p)[3]])),
                pinned_lines([p], "")[0] + (f" (within {p.bound_s} s)" if p.bound_s is not None else ""),
                bound_of(p) if p.command and isinstance(p.bound_s, (int, float, type(None))) else 0)


def lines(c: dict) -> list[Line]:
    """The lines of a goal's criterion: its words, then each check the admission takes."""
    return [*([_words(c["description"])] if str(c.get("description") or "").strip() else []),
            *(_check(q) for q in c.get("check") or () if not refusal(c, q))]


def shown(c: dict, mark: str = "") -> list[str]:
    """The criterion as a reader of its goal is shown it: what decides nothing — a refused check, words no check the
    admission takes stands beside — said so, and the line `mark` marked."""
    checks = [(_check(q), refusal(c, q)) for q in c.get("check") or ()]
    words, bare = _words(c.get("description")), all(why for _, why in checks)
    as_ = lambda x: f"⟦{x.said}⟧" if x.id == mark else x.said
    return [*([as_(words) + (f" [{NOTHING}: no check decides it]" if bare else "")] if words.said else []),
            *(as_(x) + (f" [{NOTHING}: the admission refuses it]" if why else "") for x, why in checks)]


def said_of(c: dict) -> list[str]:
    """The criterion's text line by line, every check of it."""
    return [x.said for x in ([_words(c["description"])] if str(c.get("description") or "").strip() else [])
            + [_check(q) for q in c.get("check") or ()]]


def _goal(spec: dict) -> list[dict]:
    return list(spec.get("root_criteria") or ())


def clause_at(text: str, words: str) -> int:
    """Where `words` stand in `text` as a clause of their own — between its ends and marks (`;`, or `,` `.` `:` before a space)
    —, or -1: «exits 1» is no part of «exits 10», and a longer clause does not say what it holds inside."""
    for m in re.finditer(re.escape(words), text) if words.strip() else ():
        if re.search(r"(?:^|;|[,.:](?=\s))\s*$", text[:m.start()]) and re.match(r"\s*(?:$|;|[,.:](?:\s|$))", text[m.end():]):
            return m.start()
    return -1


class _Standing:
    """What the goal of a plan says: each line under its shortest bound, and its words, where a clause may stand in them."""

    def __init__(self, spec: dict):
        self.bounds: dict = {}
        for x in (x for c in _goal(spec) for x in lines(c)):
            self.bounds[x.id] = min(x.bound, self.bounds.get(x.id, x.bound))
        self.texts = [as_demanded(c.get("description")) for c in _goal(spec)]

    def says(self, x: Line) -> bool:
        """Whether the line stands, under no longer bound; a clause (`clause`), whether some criterion's words hold it whole."""
        return any(clause_at(t, as_demanded(x.said)) >= 0 for t in self.texts) if x.id.startswith("clause:") else (
            x.id in self.bounds and self.bounds[x.id] <= x.bound)


def clause(text) -> Line:
    """A clause of a criterion's words, a line of its own once the clause rule or a reading kept it."""
    return replace(_words(text), id="clause:" + digest(as_demanded(text)))


def less(text: str, words: str) -> str:
    """`text` without `words` where they stand in it as a clause of their own (`clause_at`), and without the mark that joined them;
    everything else as written. Words that stand there as none take nothing."""
    words = words.strip().rstrip(" ;,.:")       # …a sentence's own stop is where it ends, not its words
    if (at := clause_at(text, words)) < 0:
        return text
    before, after = text[:at], text[at + len(words):]
    if not (rest := after.lstrip(" ;,.:")).strip():
        return before.rstrip(" ;,") + (after.strip() if after.strip() == "." and not before.rstrip(" ;,").endswith(".") else "")
    return (before + rest if not before.strip() or before.rstrip()[-1:] in ";,.:" else before + after).strip()


def without(words: str, clauses: list[str]) -> tuple[str, list[str]]:
    """(`words` less each of `clauses`, those whose own words do not stand in it)."""
    left = []
    for x in clauses:
        if (rest := less(words, x)) == words:
            left.append(x)
        words = rest
    return words, left


def stood(was: dict, spec: dict, versions=(), taken_up: Optional[dict] = None) -> list[tuple]:
    """What of the plan `was` a step that made it `spec` is compared with, as `GoalCuts.settle` takes it: its goal's criteria. At
    the end of the rounds (`versions`, the goal through them, the latest first) a criterion goes back to its admitted text,
    and what a repair had moved beside its refused check goes with the draft: every admitted line of the goal the round took
    up, and every one on record, is compared, whatever criterion held it; of the draft's other lines, the repair's own, none is."""
    here, back = {c.get("name") for c in _goal(spec)}, bool(versions) and _goal(spec) != _goal(was)
    out = [(c, _maps(was), False) for c in _goal(was) if not versions or admitted(c) or c.get("name") not in here]
    if not back:
        return out
    through = [(c, v) for v in (*versions, taken_up or {}) for c in _goal(v)]
    # …given back is the first here that says the line: one the admission takes, where any does
    return [*out, *((c, _maps(v), False) for c, v in through if admitted(c)),
            *((c, _maps(v), v is not taken_up) for c, v in [*through, *((c, was) for c in _goal(was))] if not admitted(c))]


def _maps(spec: dict) -> list:
    return spec.get("mappings") or []


class GoalCuts:
    """The state of one plan's goal through its repairs, from the `review` its file carries to the next (`into`): `base`, the
    goal the cuts are counted from; `gone`, {line: what decided it}; `kept`, each {criterion, line, why, …} kept against a
    repair; `unasked`, each {criterion, text, clauses, read, words}: the clauses of a criterion read as not asked whose words could
    not be taken out, with the criterion's text and its other clauses as they were read; `findings`, what a review found the parts do not secure, each with the lines it is held on. `notes`: the
    customer's, each with whether it is recorded as his and, where some lines of it were the plan's own, what of it is theirs
    (`theirs`: the product tells its reader to send them, and they are nobody's demand); `goal`, the file's own, where it carries no base."""

    def __init__(self, review: Optional[dict] = None, notes=(), goal: Optional[dict] = None):
        r = review or {}
        self.said = Said(notes)
        #: of this planning: what the next repair is told, the criteria given back, the findings a cut ended
        self.told, self.undone, self.ended = [], set(), []
        self.base = [dict(b) for b in r.get(BASE) or ()] or (goal is not None and self._as_base(goal)) or None
        self.gone = {g["id"]: dict(g) for e in r.get(CUTS) or () for g in e.get("gone") or () if g.get("said") != NO_RECORD}
        self.kept = [dict(k) for k in r.get(KEPT) or ()]
        self.unasked = [dict(u) for u in r.get(UNASKED) or ()]
        self._handed = {(u["criterion"], x) for u in self.unasked for x in u["clauses"]}
        self.findings = [dict(f) for f in r.get(FINDINGS) or ()]
        #: the plan each finding stood on when this planning took it up: whether its parts were repaired since is read against it
        self.since = {(f["criterion"], f["why"]): goal for f in self.findings}

    # ── the record ──

    def recorded(self, x: Line, request: str) -> Optional[dict]:
        """The answer on record that keeps the line under these words of his, or None."""
        return next((k for k in self.kept if k["id"] == x.id and k.get("words") == self.said.over(request)), None)

    def holds_a_record(self, c: dict, request: str) -> bool:
        """Whether the criterion holds a line kept on record: sent for removal, the planner would have no lift left."""
        at = _Standing({"root_criteria": [c]})
        return any(at.says(self._line(k)) for k in self.kept if k.get("words") == self.said.over(request))

    @staticmethod
    def _line(k: dict) -> Line:
        return Line(k["id"], k["line"], k.get("bound", 0))

    @staticmethod
    def _answered(k: Optional[dict]) -> str:
        """Why an answer once kept the line of the entry `k`: its own, or the one before a silence under later words of his."""
        return (k["why"] if "words" in k else k.get("before", "")) if k else ""

    def keep(self, x: Line, criterion: str, why: str, request: str, quote: str = "", left: Optional[list] = None) -> None:
        """The line kept, on record where an answer kept it; `left`, what the repair would have left of its criterion — None
        for a clause no repair took."""
        was = next((k for k in self.kept if k["id"] == x.id), {})
        self.kept = [k for k in self.kept if k["id"] != x.id] + [{
            "id": x.id, "criterion": criterion, "line": x.said, "why": why, **({"bound": x.bound} if x.bound else {}),
            **({"his_words": quote} if quote else {}), **({"words": self.said.over(request)} if why != NO_ANSWER else
                                                        {"before": b} if (b := self._answered(was)) else {}),
            **({"left": left, "until": UNTIL if why != NO_ANSWER else UNTIL_UNREAD} if left is not None else {k: was[k] for k in ("left", "until") if k in was})}]

    # ── a clause his words do not ask, that the rule could not take out ──

    def not_asked(self, criterion: str, text: str, clauses: list, read: list, request: str) -> None:
        """The `clauses` of the criterion, its `text` by digest, are read as not asked and stand in its words; `read`, the others."""
        self.unasked = [u for u in self.unasked if u["criterion"] != criterion] + [
            {"criterion": criterion, "text": text, "clauses": clauses, "read": read, "words": self.said.over(request)}]

    def to_take_out(self) -> list[str]:
        """Those the repair was not yet handed, each as it is told: once."""
        due = [(u["criterion"], x) for u in self.unasked for x in u["clauses"] if (u["criterion"], x) not in self._handed]
        self._handed |= set(due)
        return [f"root / criterion {name}: its description states «{x}», which the person's words do not ask and no check of it "
                f"refuses. Take it out of the words: give the criterion again with everything else as it stands" for name, x in due]

    def unheard(self, request: str) -> list[tuple]:
        """Those read under other words of his than he has said now, each (criterion, clause)."""
        return [(u["criterion"], x) for u in self.unasked if u["words"] != self.said.over(request) for x in u["clauses"]]

    def heard(self, still: set, request: str) -> None:
        """Of those `unheard`, the clauses `still` not asked stand on record under his words now; a criterion with another has none."""
        now = self.said.over(request)
        self.unasked = [{**u, "words": now} for u in self.unasked if u["words"] == now or set(u["clauses"]) <= still]

    def clauses_read(self) -> dict:
        """{the text of a criterion, by digest: its clauses as the review takes them}: those not asked are none of them."""
        return {u["text"]: u["read"] for u in self.unasked}

    # ── the comparison ──

    def begin(self, spec: dict) -> None:
        """The goal of `spec` goes to the admission for the first time: what the cuts are counted from."""
        if self.base is None:
            self.base = self._as_base(spec)

    @staticmethod
    def _as_base(spec: dict) -> list[dict]:
        return [{"criterion": c.get("name"), "lines": [asdict(x) for x in lines(c)]} for c in _goal(spec)]

    def _lines_of(self, c: dict) -> list[Line]:
        """The lines of `c` with each clause of its words that was once kept."""
        at = as_demanded(c.get("description"))
        return [*(self._line(k) for k in self.kept if k["id"].startswith("clause:") and clause_at(at, as_demanded(k["line"])) >= 0), *lines(c)]

    def settle(self, stood: list[tuple], spec: dict, ask: Callable, request: str, progress: Callable) -> dict:
        """`spec`, what a step made of the goal, with each line it took that his words are not twice read not to ask given
        back in its criterion, whole. `stood`: (criterion, the mappings it stood under, are only its lines on record compared), as
        the step found the goal; `ask` (rows, the plan) reads his words once over the goal as it would stand. A criterion given back takes its new text with
        it, and whatever of another's that carried, so the goal is compared and read again until a pass gives none back."""
        placed: dict = {}
        age = {id(c): i for i, (c, *_) in enumerate(stood)}
        while True:
            at = _Standing(spec)
            taken = list({x.id: (x, c, maps) for c, maps, record in reversed(stood) for x in self._lines_of(c)
                          if not at.says(x) and (not record or self.recorded(x, request))}.values())
            if not taken:
                return spec
            on_record = [(t, r["why"], r.get("his_words", "")) for t in taken if (r := self.recorded(t[0], request))]
            keep = on_record or self._read(taken, spec, ask)
            if not isinstance(keep, list):
                for (x, c, _), result in zip(taken, keep.values()):
                    self._leave(x, c, result, request)
                return spec
            for (x, c, maps), why, quote in keep:
                now = [k for k in _goal(spec) if k.get("name") == c.get("name")]
                self.keep(x, str(c.get("name")), why, request, quote, [s for k in now for s in said_of(k)])
                if _Standing(spec).says(x):         # …given back with another line of its criterion
                    continue
                self.told.append(f"root / criterion {c.get('name')} is kept as it stood: a change took «{x.said}» from the goal — "
                                 f"{why}. Answer at the parts, or change what is not asked" + "".join(
                                     f"; the check that would have carried it is refused: {why_not}" for k in now for q in k.get("check") or ()
                                     if (why_not := refusal(k, q))))
                spec = self._given_back(spec, c, maps, placed, age)
                self.undone.add(x.id)
                progress(f"repair: the goal keeps «{c.get('name')}» as it was: {why} — «{x.said[:160]}»")

    def _read(self, taken: list, spec: dict, ask: Callable):
        """What two readings say of the lines `taken`: [(taken, why, his words)] of those kept as soon as one is — the goal
        is another then, and the rest are read over it — or, where every line may leave, {place: the result a reading named}."""
        said = {i: {"no": 0, "result": ""} for i in range(len(taken))}
        for _ in range(READINGS):
            left = [i for i in said if said[i]["no"] < 2]
            got = ask([(i, taken[i][0], taken[i][1]) for i in left], spec)
            keep = []
            for i, (answers, result, quote) in got.items():
                if answers == {False}:
                    said[i] = {"no": said[i]["no"] + 1, "result": said[i]["result"] or result}
                elif answers:
                    keep.append((taken[i], STATED if answers == {True} and not said[i]["no"] else DIFFER, quote))
            if keep:
                return keep
            if all(s["no"] >= 2 for s in said.values()):
                return {i: s["result"] for i, s in said.items()}
        return [(taken[i], NO_ANSWER, "") for i, s in said.items() if s["no"] < 2]

    def _leave(self, x: Line, c: dict, result: str, request: str) -> None:
        """The line leaves the goal, what decided it kept for whoever gives the go."""
        before = self._answered(next((k for k in self.kept if k["id"] == x.id), None))
        self.kept = [k for k in self.kept if k["id"] != x.id]
        if x.id.startswith("clause:"):
            return
        self.gone[x.id] = {"id": x.id, "line": x.said, "said": CUT if result else CHANGED, "result": result,
                           **({"kept_before": f"{before}, under the person's words before their later note"} if before else {})}
        if admitted(c) and self.base is not None and not any(y["id"] == x.id for b in self.base for y in b["lines"]):
            at = next((b for b in self.base if b["criterion"] == c.get("name")), None)
            if at is None:
                self.base.append(at := {"criterion": c.get("name"), "lines": []})
            at["lines"] = [*at["lines"], asdict(x)]

    @staticmethod
    def _given_back(spec: dict, c: dict, maps: list, placed: dict, age: dict) -> dict:
        """`spec` with the criterion `c` whole in the place of its new text, and what was mapped to it where nothing is now. Two
        criteria never stand under one name — verdicts are kept by it: beside the version that stood longest (`age`), which keeps
        the name, a repair's of the same name stands under a free one, mapped as it is."""
        crits, name, was = _goal(spec), c.get("name"), placed.get(c.get("name"))
        at = next((i for i, k in enumerate(crits) if k.get("name") == name), len(crits))
        if was is None:
            crits[at:at + 1] = [c]
        elif age[id(c)] > age[id(was)]:
            crits.insert(at, c)
        else:
            crits.insert(at + 1, c)
        placed[name] = crits[at] if at < len(crits) else c
        parts = {k.get("id") for k in spec.get("subtasks") or ()}
        mappings = list(spec.get("mappings") or ())
        if not any(m.get("criterion") == name for m in mappings):
            mappings += [m for m in maps or () if m.get("criterion") == name and m.get("child_id") in parts]
        for i in [i for i, k in enumerate(crits) if k.get("name") == name and k is not placed[name]]:
            free = next(x for n in range(2, len(crits) + 3) if (x := f"{name} ({n})") not in {k.get("name") for k in crits})
            crits[i] = {**crits[i], "name": free}
            mappings += [{**m, "criterion": free} for m in mappings if m.get("criterion") == name]
        return {**spec, "root_criteria": crits, "mappings": mappings}

    # ── the findings a change of the goal answers ──

    def found(self, verdicts, spec: dict) -> None:
        """A review of `spec` found the parts do not secure these criteria: each is held on the lines it was read from, and on
        every check written into the goal since."""
        crits, known = {c.get("name"): c for c in _goal(spec)}, {(f["criterion"], f["why"]) for f in self.findings}
        then = [x.id for c in crits.values() for x in lines(c)]
        self.since |= {(v.get("criterion"), v.get("why") or ""): spec for v in verdicts if (v.get("criterion"), v.get("why") or "") not in known}
        self.findings += [{"criterion": v["criterion"], "verdict": v["verdict"], "why": v.get("why") or "",
                           "held": [x.id for x in lines(crits[v["criterion"]])], "then": then}
                          for v in verdicts if v.get("verdict") in ("insufficient", "uncertain") and v.get("criterion") in crits
                          and (v["criterion"], v.get("why") or "") not in known]

    @staticmethod
    def on(c: dict, held: list) -> bool:
        """Whether the criterion `c` says one of the lines `held`."""
        return any(x.id in held for x in lines(c))

    def answered(self, spec: dict, repaired: Callable, passes: Callable) -> list[dict]:
        """The findings still open, the `ended` let go, of those a change of the goal was tried on: one ends where a line it is held
        on is gone and its result is read to pass every check left of them and every one written since (`passes`), or none is
        left. One whose parts were `repaired`, or on whose lines nothing was tried, is the review's to say."""
        at, still = _Standing(spec), []
        now = {x.id: {**c, "check": [q]} for c in _goal(spec) for q in c.get("check") or () if not refusal(c, q) for x in [_check(q)]}
        for f in self.findings:
            cut = [i for i in f["held"] if i not in at.bounds]
            left = [i for i in now if i in f["held"] or i not in f["then"]]
            tried = cut or any(k["id"] in f["held"] and "left" in k for k in self.kept)
            if not tried or repaired(f, self.since[(f["criterion"], f["why"])]):
                continue
            if cut and (not left or passes(f["why"], [criterion_of(now[i]) for i in left])):
                self.ended.append(f)
                for i in cut:
                    if i in self.gone and f["why"] not in self.gone[i].get("ended", ()):
                        self.gone[i] = {**self.gone[i], "ended": [*self.gone[i].get("ended", ()), f["why"]]}
            else:
                still.append(f)
        self.findings = still
        return list(still)

    # ── what is shown ──

    def entries(self, spec: dict) -> list[dict]:
        """Each criterion of the base with a line that does not stand in the goal of `spec`, by identity, and what decided it."""
        at, now, out = _Standing(spec), {}, []
        for c in _goal(spec):
            now.setdefault(c.get("name"), []).extend(said_of(c))
        for b in self.base or ():
            was = [Line(**x) for x in b["lines"]]
            if gone := [self._decided(x, at) for x in was if not at.says(x)]:
                results = [r for g in gone for r in [*g.get("ended", ()), g.get("result")] if r]
                # …none named: "" where each line was read and nothing found given up, null where one was read by no one
                named = "; ".join(dict.fromkeys(results)) or (None if any(g["id"] not in self.gone for g in gone) else "")
                out.append({"criterion": b["criterion"], "before": [x.said for x in was], "after": now.get(b["criterion"], []),
                            "no_longer_checked": named, "gone": gone})
        return out

    def _decided(self, x: Line, at: _Standing) -> dict:
        g = self.gone.get(x.id) or {"id": x.id, "line": x.said, "said": NO_RECORD}
        if x.id in at.bounds and "its run may take" not in g["said"]:
            g = {**g, "said": f"its run may take {at.bounds[x.id]:g} s, and it was {x.bound:g} s; {g['said']}"}
        return g

    def kept_lines(self, spec: dict) -> list[dict]:
        """The lines kept against a repair that stand in the goal of `spec`."""
        return [k for k in self._standing_kept(spec) if "left" in k]

    def _standing_kept(self, spec: dict) -> list[dict]:
        """Each line kept that stands in the goal of `spec`, under the criterion that says it now."""
        at = [(c.get("name"), _Standing({"root_criteria": [c]})) for c in _goal(spec)]
        return [{**k, "criterion": where} for k in self.kept
                if (where := next((n for n, s in at if s.says(self._line(k))), None)) is not None]

    def told_of(self, spec: dict) -> dict:
        """What the answer that builds the goal says of its cuts; {} for none."""
        return {k: v for k, v in ((CUTS, self.entries(spec)), (KEPT, self.kept_lines(spec))) if v}

    def into(self, review: dict, spec: dict) -> dict:
        """`review` with what holds of the plan `spec`, for its file: nothing where nothing was taken or kept."""
        cuts, texts = self.entries(spec), {criterion_digest(criterion_of(c)) for c in _goal(spec)}
        return {**review, **{k: v for k, v in (
            (CUTS, cuts), (BASE, self.base if cuts else None), (KEPT, self._standing_kept(spec)),
            (UNASKED, [u for u in self.unasked if u["text"] in texts]), (FINDINGS, self.findings), (REFUSED, self.unadmitted(spec))) if v}}

    def unadmitted(self, spec: dict) -> list[dict]:
        """Each criterion of the goal in `spec` that is kept and that the admission refuses: the checks that were tried, each with
        the admission's reason, and why the criterion is kept."""
        out = []
        for c in (c for c in _goal(spec) if not admitted(c)):
            at = _Standing({"root_criteria": [c]})
            if why := next((k["why"] for k in self.kept if at.says(self._line(k))), ""):
                out.append({"criterion": c.get("name"), "kept": why, "reason": "; ".join(admission_defects([criterion_of(c)])),
                            "checks": [_check(q).said for q in c.get("check") or () if refusal(c, q)]})
        return out


def why_refused(line: str, review: Optional[dict]) -> str:
    """The go's refusal `line` of a plan, where it is of a goal's criterion kept though the admission takes no text of it: with
    why it is kept, and whose move lifts it."""
    r = next((r for r in (review or {}).get(REFUSED) or () if line.startswith((
        f"root / criterion {r['criterion']}:", f"root / {r['criterion']}:"))), None)
    return line if r is None else (f"{line}. It is kept: {r['kept']}. `refine_plan(plan=<this file>, note=<this refusal>)` has the "
                                   f"planner mend its check; or a note recorded as the person's that gives the demand up "
                                   f"(`act_as(name='user')`, then `refine_plan`) has it read anew")


def unchecked(e: dict) -> str:
    """What an entry of the cuts says is no longer checked: what was named, that nobody read it, or nothing where it was read
    and nothing found given up."""
    return ("what is no longer checked was not read" if e["no_longer_checked"] is None else
            f"no longer checked: {e['no_longer_checked']}" if e["no_longer_checked"] else "")


def goal_told(cuts: list, kept: list) -> str:
    """What the answer that hands a plan's file over says of its goal's cuts, each, and of the lines kept, their count; '' for
    nothing."""
    each = "; ".join(f"«{e['criterion']}» {'was changed' if e['after'] else 'was removed'}" + (
        f", {unchecked(e)}" if unchecked(e) else ", the readings named nothing given up") for e in cuts)
    return (f" Tell them what a repair cut from the goal's criteria ({CUTS}): {each}; a note can ask for one back." if each else "") + (
        f" {len(kept)} line(s) of the goal stand kept against a repair ({KEPT})." if kept else "")
