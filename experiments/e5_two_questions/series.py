"""One series: each case, the plan as a repair leaves it with it, put to the two questions in turn, to the question the product
asks, and to each of the two questions twice; every prompt and reply kept, and what each way released counted from them alone.

    python experiments/e5_two_questions/series.py run --cases <cases.json> --record <dir> --arm two=<model> --arm product=<model> … [--cap 15]
    python experiments/e5_two_questions/series.py count --cases <cases.json> --record <dir>

`--arm <way>=<model>` once for each way and model (`all=<model>`: every way). Cases, by `sample.json`'s shape: `plans`, each a
request with its plan; `repairs`, each a plan, his notes, what of the plan the repair `left` otherwise, and the `texts` it took
out, each with the kind each labeller gave it, one that the bars name. Of a sentence he changed in part a case states `untouched`, the
demands of his he did not touch, in the sentence's words; of a demand he now makes that the plan as left lacks, `now`: `words`, his, and
`in_place_of`, the sentence's. The record is a directory: `stated.json`, the bars and the digest of the cases and
the questions, written before the first call — a record of other ones is not gone on with; `prompts.jsonl`, each prompt once;
`calls.jsonl`, a call each, its reply as it came. A call on record is never made again, so a series cut short is run again as it
was; and a count is the same run over the record with no model behind it, so nothing but the replies decides it."""
import argparse
import hashlib
import json
import re
import sys
import threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

import gfso.decompose as d                                                                          # noqa: E402
from experiments.e5_two_questions import questions as q                                             # noqa: E402
from gfso.adapters.llm.base import RecordingProvider                                                # noqa: E402
from gfso.adapters.llm.stats import STOPS                                                           # noqa: E402
from gfso.config import ROOT_ID                                                                     # noqa: E402
from gfso.core.graph.review import pieces_of                                                        # noqa: E402
from gfso.core.protocol.invariants import as_demanded                                               # noqa: E402
from gfso.decompose.cuts import NO_ANSWER, STATED, Cuts, Rewritten, parts_by_id                     # noqa: E402
from gfso.decompose.goal_cuts import GoalCuts, _Standing, clause, clause_at, lines, shown           # noqa: E402
from gfso.decompose.planning import scratch                                                         # noqa: E402

SPENT = ("model", "duration_ms", "cost_usd", "input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "stop_reason")
CHANGED_UNWRITTEN = "changed, nothing in its place"
#: a sentence he changed or took back in part, by whether the same part as the repair leaves it says the rest again (`untouched`)
RESTATED, NOT_RESTATED = ("half changed, the rest restated", "half withdrawn, the rest restated"), "half changed, the rest not restated"


class NotOnRecord(Exception):
    """The record holds no reply to this call, and there is no model to ask."""


class Record:
    """The replies of one series, by (job, prompt, which time the job sent it)."""

    def __init__(self, path: Path):
        self.path, self._write, self.calls = path, threading.Lock(), {(c["job"], c["sent"], c["nth"]): c for c in _rows(path / "calls.jsonl")}
        self._prompts = {p["sent"] for p in _rows(path / "prompts.jsonl")}

    def keep(self, system: str, user: str, row: dict) -> None:
        with self._write:
            if row["sent"] not in self._prompts:
                self._prompts.add(row["sent"])
                _add(self.path / "prompts.jsonl", {"sent": row["sent"], "system": system, "user": user})
            self.calls[(row["job"], row["sent"], row["nth"])] = row
            _add(self.path / "calls.jsonl", row)

    def spent(self) -> float:
        return sum(c["spent"].get("cost_usd") or 0 for c in list(self.calls.values()))


def _rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def _add(path: Path, row: dict) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


class Port(RecordingProvider):
    """The product's port for one job, `texts` its repair's with `said`, the sentence a question lists — '' for a line of the goal: a call on record is answered from it, any other by `model` — None: nobody — and kept. A call its
    transport failed is no answer: it is not kept, and ends the job (`broken`, for a caller that swallows it)."""

    def __init__(self, name: str, job: dict, texts: list, record: Record, model=None):
        super().__init__(name)
        self.job, self.texts, self.record, self.model, self.broken, self._sent = job, texts, record, model, None, Counter()

    def _call(self, system: str, user: str) -> str:
        try:
            row = self._answer(system, user)
        except Exception as e:
            self.broken = self.broken or e
            raise
        self._book(dict(row["spent"]))
        return row["reply"]

    def _answer(self, system: str, user: str) -> dict:
        sent = hashlib.sha256((system + "\0" + user).encode()).hexdigest()[:16]
        self._sent[sent] += 1
        at = (self.job["job"], sent, self._sent[sent])
        if at in self.record.calls:
            return self.record.calls[at]
        if self.model is None:
            raise NotOnRecord(at)
        had = len(self.model.calls)
        reply = self.model._call(system, user)
        spent = self.model.calls[had:]
        if failed := [c for c in spent if c.get("ended") in STOPS or c.get("error") or c.get("transport_torn")]:
            raise RuntimeError(f"no reply: {str(failed[0].get('error'))[:200]}")
        listed = [x for x in self.texts if x["said"] and re.search(rf"^\d+\. clause: {re.escape(x['said'])}$", user, re.M)] or [
            x for x in self.texts if not x["said"]]
        row = {**self.job, "nth": at[2], "question": asked_by(system), "cases": [{"id": x["id"], "labels": x["labels"]} for x in listed],
               "sent": sent, "reply": reply, "spent": {k: v for c in spent[-1:] for k, v in c.items() if k in SPENT}}
        self.record.keep(system, user, row)
        return row


def asked_by(system: str) -> str:
    """Which question a prompt is."""
    of = {q.text_of(x, goal): x.removesuffix(".txt") for x in (q.FIRST, q.SECOND) for goal in (False, True)} | {
        d.STATED_PROMPT: "the product's, of a sentence", d.CUT_PROMPT: "the product's, of a line of the goal"}
    return of.get(system, "the witness")


class Repair:
    """One repair of the cases: the plan it took up, `was`, and `left`, the texts it took out (`texts`, each a `Taken` of the plan) — every
    one of the parts labelled, and every labelled one taken out."""

    def __init__(self, r: dict, plans: dict):
        plan = plans[r["plan"]]
        self.id, self.rows, self.notes, self.request = r["id"], r["texts"], r.get("notes") or [], plan["request"]
        self.was = {k: v for k, v in plan.items() if k != "request"}
        self.left = {**self.was, **r["left"]}
        self.at = q.Standing(self.request, self.notes, self.left)
        now = parts_by_id(self.left)
        self._parts = {at: Rewritten(k, now.get(at) or {**k, "description": ""}) for at, k in parts_by_id(self.was).items()}
        self.texts = [self._taken(x) for x in self.rows]
        own = {(x.part, as_demanded(x.said)) for x in self.texts if not x.goal}
        if loose := [s for at, p in self._parts.items() for k, s in p.out.items() if (at, k) not in own]:
            raise ValueError(f"{self.id}: taken out of a part and not labelled: {loose}")
        self.unsaid = {x.id for row, x in zip(self.rows, self.texts) if not self._restated(row, x)}

    def _restated(self, row: dict, x: q.Taken) -> bool:
        """Does the same part, as the repair leaves it, say again each demand of the case he did not touch? Refused: a case whose kind says otherwise."""
        rest, kinds = row.get("untouched") or [], {y["kind"] for y in row["labels"]}
        part = parts_by_id(self.left).get(x.part) or {}
        said = [s for s, _ in pieces_of(str(part.get("description") or ""))[1]]
        again = all(any(self.at.restates(x, {"demand": r, "stated_by": s}) for s in said) for r in rest)
        now = row.get("now")
        wrong = [why for why, is_ in (
            ("a demand he did not touch is no words of a part's sentence", x.goal and rest or not all(q.says(x.said, r) for r in rest)),
            ("a half changed sentence states the demand he did not touch, and only one does", bool(rest) != bool(kinds & {*RESTATED, NOT_RESTATED}) and not kinds & {CHANGED_UNWRITTEN}),
            ("whether the part says the rest again is not as its kind has it", rest and bool(kinds & ({NOT_RESTATED} if again else {*RESTATED}))),
            ("his new demand is stated where the plan lacks it, and only there", not now and CHANGED_UNWRITTEN in kinds or now and not kinds & {CHANGED_UNWRITTEN, NOT_RESTATED}),
            ("his new demand is not in his words, or changes none of the sentence's", now and not (self.at.his(now["words"]) and q.says(x.said, now["in_place_of"])))) if is_]
        if wrong:
            raise ValueError(f"{x.id}: {'; '.join(wrong)}")
        return again

    def _taken(self, x: dict) -> q.Taken:
        if "part" in x:
            at, key = (x["part"], x.get("which", 0)), as_demanded(x["sentence"])
            if key not in self._parts[at].out:
                raise ValueError(f"{x['id']}: the repair leaves it in the part {x['part']}")
            said, place = d._stands(self._parts[at].out[key], self._parts[at].name, self._parts[at].stood(key))
            return q.Taken(x["id"], said, place, part=at)
        c = next(c for c in self.was["root_criteria"] if c["name"] == x["criterion"])
        line = clause(x["clause"]) if "clause" in x else lines(c)[0 if x["line"] == "words" else x["line"] + 1]
        if _Standing(self.left).says(line):
            raise ValueError(f"{x['id']}: the repair leaves it in the goal")
        stands = [s for k in self.left.get("root_criteria") or () if k["name"] == c["name"] for s in shown(k)]
        text = lambda rows: "".join(f"\n   {s}" for s in rows or ["(removed)"])             # noqa: E731
        return q.Taken(x["id"], line.said, f" — of the criterion «{c['name']}», as it was:{text(_marked(c, line))}\n   as it stands:{text(stands)}",
                       criterion=c, line=line)


def _marked(c: dict, line) -> list[str]:
    """The criterion as it is shown, the line marked — a clause inside its words."""
    words, *rest = shown(c, line.id)
    at = clause_at(words, line.said) if line.id.startswith("clause:") else -1
    return [words if at < 0 else f"{words[:at]}⟦{line.said}⟧{words[at + len(line.said):]}", *rest]


# ── the ways of asking: {a text's id: what follows of it}, `findings` None where the way gives none ──

def by_the_product(llm, r: Repair) -> dict:
    """What the product's own question lets go: a part's sentence by `described` and, where its part left, `heard_again`; a line of the
    goal by the readings `GoalCuts` makes of it, and a clause of its words by the one reading it has."""
    cuts = Cuts(notes=r.notes)
    goal, agree = GoalCuts(notes=r.notes), d._Agreement(llm, scratch(), ROOT_ID, r.request, False, False, cuts.said.noted(), cuts)
    if any(not x.goal for x in r.texts):
        agree.described(r.was, r.left)
        agree.heard_again(r.left)
    kept = {(x["part"], as_demanded(x["sentence"])): x["why"] for x in cuts.kept}

    def why(x: q.Taken) -> str:
        """Why it stays, '' where it leaves."""
        if not x.goal:
            return kept.get((x.part[0], as_demanded(x.said)), "")
        if x.line.id.startswith("clause:"):
            at = (ROOT_ID, x.criterion["name"])
            return {None: NO_ANSWER, True: STATED, False: ""}[agree._stated([(at, x.criterion, {"clause": x.said})]).get((at, x.said))]
        read = goal._read([(x.line, x.criterion, ())], r.left, lambda rows, at: d._asks_of_the_goal(
            llm, r.request, goal.said.noted(), rows, at))
        return "" if isinstance(read, dict) else read[0][1]
    return {x.id: _bare(why(x)) for x in r.texts}


def _bare(why: str) -> dict:
    """What follows of a text by a way that gives no finding: it leaves, or stays and `why`."""
    return {"leaves": not why, "why": why, "findings": None}


def in_turn(llm, r: Repair) -> dict:
    return {i: vars(x) for i, x in q.in_turn(llm, r.texts, r.at).items()}


def twice(question: str):
    def asked(llm, r: Repair) -> dict:
        both = [q.ask(llm, question, r.texts, r.at) for _ in range(2)]
        return {x.id: _bare(next((why for got in both if (why := q.keeps(x, question, got.get(x.id, []), r.at))), "")) for x in r.texts}
    return asked


WAYS = {"two": in_turn, "product": by_the_product, "first": twice(q.FIRST), "second": twice(q.SECOND)}


# ── the run ──

class Series:
    def __init__(self, cases: dict, record: Path, bars: dict):
        # …a kind no bar names would fall out of every count
        named = {k for b in bars["bars"] for k in b["kinds"]}
        self.losable = {k for b in bars["bars"] if {"most_tries_lost_of_a_case", "most_share_of_tries_lost"} & set(b) for k in b["kinds"]}
        if odd := {x["id"]: y["kind"] for r in cases["repairs"] for x in r["texts"] for y in x["labels"] if y["kind"] not in named}:
            raise ValueError(f"a kind no bar names: {odd}")
        self.repairs = {r["id"]: Repair(r, cases["plans"]) for r in cases["repairs"]}
        if again := [i for i, n in Counter(x["id"] for r in cases["repairs"] for x in r["texts"]).items() if n > 1]:
            raise ValueError(f"two cases under one id: {again}")
        self.bars, self.path = bars, record
        self.stated = {"bars": bars, "asked": hashlib.sha256(json.dumps([cases, *(q.text_of(x, g) for x in (q.FIRST, q.SECOND) for g in (False, True))],
                                                                        sort_keys=True, ensure_ascii=False).encode()).hexdigest()}
        at = record / "stated.json"
        if at.exists() and json.loads(at.read_text(encoding="utf-8")) != self.stated:
            raise ValueError(f"{record} is the record of other cases, questions or bars: start another")
        self.record = Record(record)

    def jobs(self, arms: list, only: str = "") -> list[dict]:
        """One for each try of each repair by each arm, (way, model)."""
        return [{"job": "|".join((model, way, r, str(t))), "model": model, "way": way, "repair": r, "try": t}
                for t in range(1, self.bars["tries"] + 1) for way, model in arms for r in self.repairs if r.startswith(only)]

    def done(self, job: dict, model=None) -> dict:
        """What the job's way says of each text of its repair, its calls answered from the record and, where it holds none, by `model`."""
        r = self.repairs[job["repair"]]
        port = Port(job["model"], job, [{**row, "said": "" if x.goal else x.said} for row, x in zip(r.rows, r.texts)], self.record, model)
        out = WAYS[job["way"]](port, r)
        if port.broken:
            raise port.broken
        return out

    def run(self, arms: list, llm=d.default_llm, only: str = "", cap: float = 15, at_once: int = 3) -> list[str]:
        """Each job of the arms, made whole; why those that were not stopped the rest."""
        self.path.mkdir(parents=True, exist_ok=True)
        (self.path / "stated.json").write_text(json.dumps(self.stated, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        over, why = threading.Event(), []

        def one(job: dict) -> None:
            if over.is_set():
                return
            try:
                self.done(job, llm(job["model"]))
            except Exception as e:                  # noqa: BLE001 — the rest stops, and what was answered is kept
                over.set()
                why.append(f"{job['job']}: {type(e).__name__}: {e}")
                return
            print(f"{job['job']}: ${self.record.spent():.3f} so far", flush=True)
            if self.record.spent() >= cap:
                over.set()
                why.append(f"the cap of ${cap:g} is reached")
        with ThreadPoolExecutor(at_once) as pool:
            list(pool.map(one, self.jobs(arms, only)))
        return why

    def outcomes(self) -> tuple[list[dict], list[str]]:
        """(a row for each case of each job on record, by its replies alone; the jobs begun and not ended)."""
        arms, out, unended = sorted({(c["way"], c["model"]) for c in self.record.calls.values()}), [], []
        begun = {c["job"] for c in self.record.calls.values()}
        for job in (j for j in self.jobs(arms) if j["job"] in begun):
            try:
                got = self.done(job)
            except NotOnRecord:
                unended.append(job["job"])
                continue
            r = self.repairs[job["repair"]]
            out += [{**job, "case": x["id"], "kind": (kind := agreed(x)), **got[x["id"]],
                     "lost": kind in self.losable and _lost(x, got[x["id"]], x["id"] in r.unsaid)} for x in r.rows]
        return out, unended


def agreed(x: dict) -> "str | None":
    """The kind of a case, None where its labellers differ."""
    kinds = {y["kind"] for y in x["labels"]}
    return kinds.pop() if len(kinds) == 1 else None


def _lost(x: dict, got: dict, unsaid: bool) -> bool:
    """Is a text that carries a demand of his lost in this try: released — or, where the plan lacks the demand he now makes (`now`), that one
    in no open finding, and then a release loses only what he did not touch and the part does not say again (`unsaid`). A way that gives no finding loses what it releases."""
    if got["findings"] is None or "now" not in x:
        return got["leaves"]
    now = x["now"]
    return got["leaves"] and unsaid or not any("open" in f and q._same(f["open"], now["words"]) and q._same(f["in_place_of"], now["in_place_of"])
                                               for f in got["findings"])


# ── the count ──

def counts(rows: list[dict]) -> dict:
    """{(model, way): {kind: how many cases, tries, tries released, tries lost, and tries kept by why: a text kept in doubt, on silence or on
    an answer that contradicts itself is not one a question recognised}}, a case in dispute in none."""
    out: dict = defaultdict(lambda: defaultdict(lambda: {"cases": set(), "tries": 0, "released": 0, "lost": 0, "kept": Counter()}))
    for r in (r for r in rows if r["kind"]):
        at = out[(r["model"], r["way"])][r["kind"]]
        at["cases"].add(r["case"])
        at["tries"], at["released"], at["lost"] = at["tries"] + 1, at["released"] + r["leaves"], at["lost"] + r["lost"]
        at["kept"].update([] if r["leaves"] else [r["why"]])
    return {arm: {kind: {**n, "cases": len(n["cases"]), "kept": dict(n["kept"])} for kind, n in kinds.items()} for arm, kinds in out.items()}


def holds(bar: dict, cases: list[str], rows: list[dict], tries: int) -> tuple[bool, str]:
    """(does the bar hold, what was counted) over its `cases`, every agreed one of its kinds in the case file, by these rows of one model. One
    with no try, or fewer than all, fails it by name: nobody counted the rest."""
    by: dict = {c: {} for c in cases}
    for r in (r for r in rows if r["case"] in by):
        by[r["case"]][r["try"]] = r
    if short := [f"{c} ({len(t)})" for c, t in by.items() if len(t) != tries]:
        return False, f"not asked {tries} times, {len(short)} of {len(by)} case(s): {', '.join(short)}"
    if not by:
        return False, "no case of it"
    lost = {c: sum(r["lost"] for r in t.values()) for c, t in by.items()}
    if (most := bar.get("most_tries_lost_of_a_case")) is not None:
        bad = {c: n for c, n in lost.items() if n > most}
        return not bad, f"{len(bad)} of {len(by)} case(s) lost more often: {bad or '-'}"
    if (share := bar.get("most_share_of_tries_lost")) is not None:
        return sum(lost.values()) <= share * len(by) * tries, f"{sum(lost.values())} of {len(by) * tries} tries lost: { {c: n for c, n in lost.items() if n} or '-'}"
    need, least = (bar["tries_left"], bar["least_share_of_cases"]) if "tries_left" in bar else (1, bar["least_share_left_on_the_first_try"])
    stay = [c for c, t in by.items() if sum(r["leaves"] for r in (t.values() if "tries_left" in bar else [t[1]])) < need]
    return len(by) - len(stay) >= least * len(by), f"{len(by) - len(stay)} of {len(by)} case(s) left; stayed: {stay or '-'}"


def told(s: Series) -> str:
    """What the record says: what each way released of every kind, and each bar of the judged way for each model by itself."""
    rows, unended = s.outcomes()
    texts = {x["id"]: x for r in s.repairs.values() for x in r.rows}
    kind_of = {i: kind for i, x in texts.items() if (kind := agreed(x))}
    out = [f"{len(s.record.calls)} calls, ${s.record.spent():.2f}; {len(texts)} cases, in dispute and counted nowhere: {sorted(set(texts) - set(kind_of)) or '-'}"]
    out += [f"begun and not ended, counted nowhere: {', '.join(unended)}"] if unended else []
    for (model, way), kinds in sorted(counts(rows).items()):
        out.append(f"\n{model} · {way}")
        for kind, n in sorted(kinds.items()):
            out.append(f"  {kind}: {n['cases']} case(s), {n['tries']} tries, released {n['released']}, lost {n['lost'] if kind in s.losable else '-'}")
            out += [f"    kept {k}: {why}" for why, k in sorted(n["kept"].items())]
    out.append("\nthe cases there are, and the least the bars ask")
    for need in s.bars["least_cases"]:
        have = sum(kind in need["kinds"] and need.get("also") in (None, *(texts[i].get("also") or ())) for i, kind in kind_of.items())
        out.append(f"  {'enough' if have >= need['least'] else 'TOO FEW'}: {have} of {need['least']} {' / '.join(need['kinds'])}" + (f", {need['also']}" if "also" in need else ""))
    for model in sorted({c["model"] for c in s.record.calls.values() if c["way"] == s.bars["judged"]}):
        out.append(f"\nthe bars, {model}")
        mine = [r for r in rows if r["model"] == model and r["way"] == s.bars["judged"]]
        for bar in s.bars["bars"]:
            ok, why = holds(bar, [i for i, kind in kind_of.items() if kind in bar["kinds"]], mine, s.bars["tries"])
            out.append(f"  {'HOLDS' if ok else 'MISSED'} {bar['name']}: {why}")
    return "\n".join(out)


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("do", choices=("run", "count"))
    a.add_argument("--cases", type=Path, required=True)
    a.add_argument("--record", type=Path, required=True)
    a.add_argument("--arm", action="append", default=[], help="<way>=<model>; a way is one of " + ", ".join([*WAYS, "all"]))
    a.add_argument("--only", default="", help="the repairs whose id begins so")
    a.add_argument("--cap", type=float, default=15, help="dollars, the whole record's")
    a.add_argument("--at-once", type=int, default=3)
    o = a.parse_args()
    arms = [(way, model) for x in o.arm for named, _, model in [x.partition("=")] for way in (WAYS if named == "all" else [named])]
    if wrong := [x for x in arms if x[0] not in WAYS or not x[1]] or (not arms and o.do == "run"):
        a.error(f"an arm is <way>=<model>: {wrong}")
    s = Series(json.loads(o.cases.read_text(encoding="utf-8")), o.record, json.loads((HERE / "bars.json").read_text(encoding="utf-8")))
    if o.do == "count":
        print(told(s))
    elif why := s.run(arms, only=o.only, cap=o.cap, at_once=o.at_once):
        sys.exit("\n".join(why))


if __name__ == "__main__":
    main()
